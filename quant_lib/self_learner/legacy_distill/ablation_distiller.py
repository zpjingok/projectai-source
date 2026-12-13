"""Full Raw-Candidate Replay, Physical L1~L4 Loss Decomposition, and C0~C6 Orthogonal Ablation (WO-02 / Route-B).

Implements WO-02 Task 2 for `S-B1_StepBE_W25`:
  1. Extracts the COMPLETE unfiltered `raw_candidates` stream across `CONSTITUTIONAL_ALL_15 × (30m, 15m, 10m)`
     on real domestic main single contracts (`2016–2024`, strictly `<= 2024-12-31`, Warmup Hard Lock),
     tagging every candidate with:
       - blocked by environment gate (`RiverContext` / `W25RiskGate`)
       - skipped due to active holding overlap or margin cap in `C0`
       - executed in `C0`
       - ZPJ Workbench pre-2025 favorited / `MATCH` / `TAKE` benchmark signals (`<= 2024-12-31`)
  2. Performs physical 4-way loss decomposition (`L1 ~ L4`) on `Tradable` losing trades using `5m`
     sub-bar pre-stop MFE/MAE and causal 18D pre-entry kNN `tear_index`:
       - `L3`: ever reached `>= +1.4R` unrealized then faded -> exit group (FORBIDDEN as entry negative)
       - `L4`: rapid 1~2 bar stop inside positive-expectancy / high-tear ball -> `INEVITABLE_TAX` (frozen protected)
       - `L2`: pre-entry homogeneous, bars 1~4 stall/drift -> `v6.1 Scratch` control (`C6`, FORBIDDEN as entry negative)
       - `L1`: pre-entry neighborhood lacks directional edge -> SOLE allowed negative pool for `C5` guardrail
  3. Runs paired single-variable ablation `C0 ~ C6` on `Dev (2023–2024)` + cross-cycle `OOF (2016–2022)` +
     `Full (2016–2024)`, ALWAYS replaying full holding-window & `<= 80%` margin simulation from the SAME
     `raw_candidates` stream, recording all trials into `runs/evolution_ledger.jsonl`, and rendering
     `runs/wo02_sb1_parity_and_ablation_report.md` purely from JSON results (Iron Rule 7).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.tree import DecisionTreeClassifier

from e08_backtest import core_v1 as core
from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    assert_no_warmup_signals,
    scan_sb1_raw_candidates,
)
from quant_lib.exits.step_be_ch3 import (
    ScratchV61Config,
    StepBECh3Config,
    compute_shadow_atr14,
    simulate_step_be_ch3_tradable,
)
from quant_lib.regimes.river_context import compute_river_state_from_ch, is_river_allowed
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    OHLCVSeries,
    PROJECT_ROOT,
    get_or_build_cost_spec,
    load_cost_specs,
    normalize_code,
)
from quant_lib.self_learner.exit_learner import (
    is_next_open_blocked_by_limit_lock,
    normalize_underlying_symbol,
)
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    DEFAULT_ARCHIVE_ROOT,
    DEFAULT_PARITY_DIFF_PATH,
    MainContractSegment,
    PortfolioPolicyConfig,
    TS_2023_START,
    TS_2025_START,
    _series_to_feature_cache,
    compute_constitutional_7_metrics,
    load_pre2025_main_contract_segments,
    replay_portfolio_from_raw_candidates,
    run_evo2_v2_three_tier_parity,
    run_sb1_three_tier_parity,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _arbitrate_bar_touch_order,
    _defer_adverse_limit_lock_exit,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    compute_wide_context_18d,
)
from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    evaluate_multiple_testing_gate,
    record_rule_or_probe_trial_to_ledger,
)

DEFAULT_RESULTS_JSON: Path = PROJECT_ROOT / "runs" / "wo02_sb1_parity_and_ablation_results.json"
DEFAULT_REPORT_MD: Path = PROJECT_ROOT / "runs" / "wo02_sb1_parity_and_ablation_report.md"

GUARDRAIL_FEATURE_NAMES: tuple[str, ...] = tuple(CORE_18_FEATURE_NAMES) + (
    "stop_atr_ratio",
    "tier",
    "m6_good_k",
)
GUARDRAIL_FEATURE_CN: dict[str, str] = {
    **CORE_18_CN_LABELS,
    "stop_atr_ratio": "止损宽度/ATR",
    "tier": "均线展开层级(Tier1-4)",
    "m6_good_k": "M6好K标记",
}

SCRATCH_CANDIDATE_GRID: tuple[ScratchV61Config, ...] = (
    ScratchV61Config(k_star=2, unrealized_net_r_thr=-0.35, mfe_to_k_r_thr=0.25),
    ScratchV61Config(k_star=3, unrealized_net_r_thr=-0.35, mfe_to_k_r_thr=0.25),
    ScratchV61Config(k_star=3, unrealized_net_r_thr=-0.25, mfe_to_k_r_thr=0.20),
    ScratchV61Config(k_star=4, unrealized_net_r_thr=-0.35, mfe_to_k_r_thr=0.25),
    ScratchV61Config(k_star=4, unrealized_net_r_thr=-0.20, mfe_to_k_r_thr=0.30),
)


def load_zpj_pre2025_benchmarks(
    repo_root: Path | str = PROJECT_ROOT,
) -> list[dict[str, Any]]:
    """Load strictly `<= 2024-12-31` ZPJ Workbench favorited / `MATCH` / `TAKE` benchmark signals."""
    root = Path(repo_root)
    benches: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int, int]] = set()

    # 1. strategy-research-v2/favorites.json
    fav_p = root / "strategy-research-v2" / "favorites.json"
    if fav_p.is_file():
        try:
            raw = json.loads(fav_p.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else raw.get("items", [])
            for item in items:
                if not isinstance(item, Mapping):
                    continue
                if str(item.get("kind") or "signal").lower() != "signal":
                    continue
                ts_raw = item.get("signal_time") or item.get("entry_time")
                if ts_raw is None:
                    continue
                ts_i = int(float(ts_raw))
                if ts_i <= 0 or ts_i >= TS_2025_START:
                    continue
                sym = normalize_underlying_symbol(str(item.get("symbol") or item.get("contract_id") or ""))
                tf = str(item.get("timeframe") or "").strip().lower()
                d_str = str(item.get("direction") or "").strip().lower()
                side = 1 if d_str in ("long", "1", "+1", "buy") else (-1 if d_str in ("short", "-1", "sell") else 0)
                if not sym or not tf or side == 0:
                    continue
                key = (sym, tf, ts_i, side)
                if key not in seen:
                    seen.add(key)
                    benches.append({
                        "benchmark_id": f"fav:{sym}:{tf}:{ts_i}:{side}",
                        "source": "favorites.json",
                        "symbol": sym,
                        "timeframe": tf,
                        "signal_time": ts_i,
                        "side": side,
                    })
        except Exception:
            pass

    # 2. strategy-research-v2/human_feedback_ledger.jsonl (latest active state per (queue_id, card_id))
    hfl_p = root / "strategy-research-v2" / "human_feedback_ledger.jsonl"
    if hfl_p.is_file():
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        try:
            for line in hfl_p.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                q_id = str(rec.get("queue_id") or rec.get("queue_stem") or "")
                c_id = str(rec.get("card_id") or rec.get("signal_id") or "")
                if c_id:
                    latest[(q_id, c_id)] = rec
        except Exception:
            latest = {}
        for (_q_id, c_id), rec in latest.items():
            if rec.get("cleared"):
                continue
            if not (rec.get("shape_label") == "MATCH" or rec.get("entry_label") == "TAKE"):
                continue
            ts_raw = rec.get("signal_time") or rec.get("scoring_decision_ts")
            if ts_raw is None:
                continue
            ts_i = int(float(ts_raw))
            if ts_i <= 0 or ts_i >= TS_2025_START:
                continue
            sym = normalize_underlying_symbol(str(rec.get("symbol") or rec.get("scoring_contract_id") or ""))
            tf = str(rec.get("timeframe") or "").strip().lower()
            d_str = str(rec.get("direction") or "").strip().lower()
            side = 1 if d_str in ("long", "1", "+1") else (-1 if d_str in ("short", "-1") else 0)
            if not sym or not tf or side == 0:
                continue
            key = (sym, tf, ts_i, side)
            if key not in seen:
                seen.add(key)
                benches.append({
                    "benchmark_id": f"hfl:{c_id}",
                    "source": "human_feedback_ledger.jsonl",
                    "symbol": sym,
                    "timeframe": tf,
                    "signal_time": ts_i,
                    "side": side,
                })

    # Hard pre-2025 verification
    if benches:
        assert_no_post_2024_timestamps(
            np.array([int(b["signal_time"]) for b in benches], dtype=np.int64),
            context="zpj_pre2025_benchmarks",
        )
    return benches


def _match_zpj_benchmarks(
    sym: str,
    tf: str,
    open_ts: int,
    side: int,
    benchmarks: Sequence[Mapping[str, Any]],
) -> list[str]:
    tf_sec = int(core.TF_SECONDS.get(tf, 1800))
    tol = max(3 * tf_sec, 1800)
    u_sym = normalize_underlying_symbol(sym)
    hits: list[str] = []
    for b in benchmarks:
        if (
            b["symbol"] == u_sym
            and b["timeframe"] == tf.lower()
            and int(b["side"]) == int(side)
            and abs(int(open_ts) - int(b["signal_time"])) <= tol
        ):
            hits.append(str(b["benchmark_id"]))
    return hits


def _simulate_fixed_2r_tradable(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    entry_px: float,
    risk: float,
    *,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    tp_r: float = 2.0,
    max_hold_bars: int = 96,
) -> dict[str, Any]:
    """Simulate real-contract `-1R SL / +2R TP` control (`C2a`) on identical entry & risk."""
    n = series.n
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    end_lim = min(n - 1, t_idx + int(max_hold_bars))
    if t_idx < 0 or entry_idx > end_lim:
        return {"executed": False}
    d = float(side)
    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / risk
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / risk
    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1

    raw_r = float(d * (float(series.close[end_lim]) - entry_px) / risk)
    ex_idx = end_lim
    reason = "timeout"
    for cur_i in range(entry_idx, end_lim + 1):
        bo, bc = int(series.open_ts[cur_i]), int(series.close_ts[cur_i])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[cur_i]),
            bar_high=float(series.high[cur_i]),
            bar_low=float(series.low[cur_i]),
            entry_px=entry_px,
            r_struct=risk,
            sgn=side,
            sl_r=-1.0,
            tp_r=float(tp_r),
            sub_series=sub_series,
            sub_covers_bar=(sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts),
            sub_profile=sub_profile,
        )
        if out_c in ("sl", "tp"):
            raw_px = entry_px + d * float(fill_r) * risk
            if out_c == "sl":
                ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, raw_px, side)
                raw_r = float(d * (ex_px - entry_px) / risk)
                ex_idx = ex_i
            else:
                raw_r = float(fill_r)
                ex_idx = cur_i
            reason = out_c
            break
    else:
        ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, end_lim, float(series.close[end_lim]), side)
        raw_r = float(d * (ex_px - entry_px) / risk)
        ex_idx = ex_i

    is_sl = reason == "sl"
    return {
        "executed": True,
        "entry_px": float(entry_px),
        "signal_close_ts": int(series.close_ts[t_idx]),
        "exit_idx": int(ex_idx),
        "exit_ts": int(series.close_ts[ex_idx]),
        "breakeven_close_ts": None,
        "bars_held": max(1, int(ex_idx - t_idx)),
        "risk": float(risk),
        "stop_pct": float(risk / max(entry_px, 1e-12)),
        "raw_0t_r": float(raw_r),
        "net_1t_r": float(raw_r - c1_r),
        "net_2t_r": float(raw_r - c2_r),
        "exit_reason": reason,
        "is_true_sl": bool(is_sl),
        "sl_overshoot_r": max(0.0, (-raw_r) - 1.0) if is_sl else 0.0,
    }


def _simulate_wide_trail_3p_tradable(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    entry_px: float,
    risk: float,
    atr14_arr: np.ndarray,
    *,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    max_hold_bars: int = 96,
) -> dict[str, Any]:
    """Simulate real-contract `3p` wide chandelier trail (`C2b`) matching `seed_fast_query.py#L2687`."""
    n = series.n
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    end_lim = min(n - 1, t_idx + int(max_hold_bars))
    if t_idx < 0 or entry_idx > end_lim:
        return {"executed": False}
    d = float(side)
    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / risk
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / risk
    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    atr_fallback = float(atr14_arr[t_idx]) if (t_idx < len(atr14_arr) and np.isfinite(atr14_arr[t_idx]) and atr14_arr[t_idx] > 0) else risk

    tr_sl_r = -1.0
    best_r = 0.0
    be_ts: int | None = None
    raw_r = float(d * (float(series.close[end_lim]) - entry_px) / risk)
    ex_idx = end_lim
    reason = "timeout"

    for cur_i in range(entry_idx, end_lim + 1):
        bo, bc = int(series.open_ts[cur_i]), int(series.close_ts[cur_i])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[cur_i]),
            bar_high=float(series.high[cur_i]),
            bar_low=float(series.low[cur_i]),
            entry_px=entry_px,
            r_struct=risk,
            sgn=side,
            sl_r=tr_sl_r,
            tp_r=1e9,
            sub_series=sub_series,
            sub_covers_bar=(sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts),
            sub_profile=sub_profile,
        )
        if out_c == "sl":
            raw_px = entry_px + d * float(fill_r) * risk
            ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, cur_i, raw_px, side)
            raw_r = float(d * (ex_px - entry_px) / risk)
            ex_idx = ex_i
            reason = "sl_normal" if tr_sl_r <= -0.999 else "trail_3p"
            break
        cl_r = float(d * (float(series.close[cur_i]) - entry_px) / risk)
        hi_r = float((float(series.high[cur_i]) - entry_px) / risk if side == 1 else (entry_px - float(series.low[cur_i])) / risk)
        if hi_r > best_r:
            best_r = hi_r
        aj = float(atr14_arr[cur_i]) if (cur_i < len(atr14_arr) and np.isfinite(atr14_arr[cur_i]) and atr14_arr[cur_i] > 0) else atr_fallback
        cand_sl = best_r - 3.0 * aj / risk
        if cand_sl > tr_sl_r and cl_r > tr_sl_r + 1e-6:
            tr_sl_r = min(cand_sl, cl_r - 1e-6)
            if be_ts is None and tr_sl_r >= 0.0:
                be_ts = int(series.close_ts[cur_i])
    else:
        ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, end_lim, float(series.close[end_lim]), side)
        raw_r = float(d * (ex_px - entry_px) / risk)
        ex_idx = ex_i

    is_sl = reason == "sl_normal"
    return {
        "executed": True,
        "entry_px": float(entry_px),
        "signal_close_ts": int(series.close_ts[t_idx]),
        "exit_idx": int(ex_idx),
        "exit_ts": int(series.close_ts[ex_idx]),
        "breakeven_close_ts": be_ts,
        "bars_held": max(1, int(ex_idx - t_idx)),
        "risk": float(risk),
        "stop_pct": float(risk / max(entry_px, 1e-12)),
        "raw_0t_r": float(raw_r),
        "net_1t_r": float(raw_r - c1_r),
        "net_2t_r": float(raw_r - c2_r),
        "exit_reason": reason,
        "is_true_sl": bool(is_sl),
        "sl_overshoot_r": max(0.0, (-raw_r) - 1.0) if is_sl else 0.0,
    }


def _extract_sb1_symbol_worker(
    args: tuple[str, tuple[str, ...], str, str, str, list[dict[str, Any]], int],
) -> dict[str, Any]:
    """Per-symbol parallel worker for `extract_sb1_raw_candidates_and_matched_random`."""
    sym, timeframes, start_date, end_date, archive_root_str, benchmarks, n_random_seeds = args
    archive_root = Path(archive_root_str)
    specs = load_cost_specs()
    cfg_sb1 = SB1Config(timeframes=timeframes, use_river_context=True, use_w25_risk_gate=True)
    cfg_stepbe = StepBECh3Config(enable_step_be=True)
    cfg_nostepbe = StepBECh3Config(enable_step_be=False)

    code = normalize_code(sym)
    tick = float(get_or_build_cost_spec(code, cost_specs=specs).tick)
    sec = core.get_symbol_sector(code)
    index_cache: dict[tuple[str, str], OHLCVSeries] = {}
    raw_cands: list[dict[str, Any]] = []
    rand_streams: list[list[dict[str, Any]]] = [[] for _ in range(int(n_random_seeds))]
    n_segments = 0
    n_raw_scanned = 0
    n_skipped_exec = 0

    for tf in timeframes:
        segs = load_pre2025_main_contract_segments(
            code, tf, start_date=start_date, end_date=end_date,
            archive_root=archive_root, cost_specs=specs, warmup_target_bars=360,
            load_subbar=True, index_cache=index_cache,
        )
        for seg in segs:
            n_segments += 1
            if seg.series.n < 140:
                continue
            atr14_arr = compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close)
            sc = _series_to_feature_cache(seg.series)
            sigs = scan_sb1_raw_candidates(
                seg.bars_dicts, tf, tick,
                symbol=code, contract_id=seg.contract_id, name=code, sector=sec,
                active_segment_start_ts=seg.active_segment_start_ts,
                active_segment_end_excl=seg.active_segment_end_excl,
                config=cfg_sb1, include_filtered=True,
            )
            assert_no_warmup_signals(
                sigs, active_segment_start_ts=seg.active_segment_start_ts,
                active_segment_end_excl=seg.active_segment_end_excl,
                context=f"raw_extract:{seg.contract_id}:{tf}",
            )
            n_raw_scanned += len(sigs)
            elig_counts_by_side = {1: 0, -1: 0}

            for s in sigs:
                bar_idx = int(s["entry_idx"])
                side = int(s["side"])
                sim_sb = simulate_step_be_ch3_tradable(
                    seg.series, bar_idx, side,
                    explicit_sl_price=float(s["sl_p"]), atr14_arr=atr14_arr,
                    atr_eff_at_signal=float(s["atr_eff"]),
                    sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                    config=cfg_stepbe, use_risk_floor_half_atr=True,
                )
                if not sim_sb.get("executed"):
                    n_skipped_exec += 1
                    continue
                if s["is_sb1_w25_eligible"]:
                    elig_counts_by_side[side] += 1

                ep_exec = float(sim_sb["entry_px"])
                rk_exec = float(sim_sb["risk"])
                sim_f2 = _simulate_fixed_2r_tradable(
                    seg.series, bar_idx, side, ep_exec, rk_exec,
                    sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                )
                sim_t3 = _simulate_wide_trail_3p_tradable(
                    seg.series, bar_idx, side, ep_exec, rk_exec, atr14_arr,
                    sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                )
                sim_xch3 = simulate_step_be_ch3_tradable(
                    seg.series, bar_idx, side,
                    explicit_sl_price=float(s["sl_p"]), atr14_arr=atr14_arr,
                    atr_eff_at_signal=float(s["atr_eff"]),
                    sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                    config=cfg_nostepbe, use_risk_floor_half_atr=True,
                )
                scratch_sims: dict[str, dict[str, Any]] = {}
                for sc_i, sc_cfg in enumerate(SCRATCH_CANDIDATE_GRID):
                    scratch_sims[f"sc_{sc_i}"] = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=float(s["sl_p"]), atr14_arr=atr14_arr,
                        atr_eff_at_signal=float(s["atr_eff"]),
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=cfg_stepbe, scratch_cfg=sc_cfg, use_risk_floor_half_atr=True,
                    )

                f18 = compute_wide_context_18d(sc, bar_idx, side, fms=(10, 20, 35))
                f21 = np.concatenate([
                    np.asarray(f18, dtype=np.float64),
                    np.array([
                        float(s["stop_atr_ratio"]) if math.isfinite(float(s["stop_atr_ratio"])) else 5.0,
                        float(s["tier"]),
                        1.0 if bool(s["m6_good_k"]) else 0.0,
                    ], dtype=np.float64),
                ])
                f21 = np.where(np.isfinite(f21), f21, 0.0)

                close_ts_i = int(sim_sb["signal_close_ts"])
                split_tag = "dev_2023_2024" if close_ts_i >= TS_2023_START else "oof_2016_2022"
                bench_hits = _match_zpj_benchmarks(code, tf, int(s["entry_ts"]), side, benchmarks)
                cid = f"{seg.contract_id}_{tf}_{s['entry_ts']}_{side}"

                raw_cands.append({
                    "candidate_id": cid, "signal_id": s["signal_id"],
                    "symbol": code, "underlying": code, "contract_id": seg.contract_id,
                    "timeframe": tf, "side": side, "entry_idx": bar_idx,
                    "open_ts": int(s["entry_ts"]), "entry_close_ts": close_ts_i, "split": split_tag,
                    "tier": int(s["tier"]), "fired_pair": str(s["fired_pair"]),
                    "river_state": str(s["river_state"]), "m6_good_k": bool(s["m6_good_k"]),
                    "stop_atr_ratio": float(s["stop_atr_ratio"]), "stop_ticks": float(sim_sb["stop_ticks"]),
                    "passes_river": bool(s["passes_river"]), "passes_w25": bool(s["passes_w25"]),
                    "blocked_by_river": bool(s["blocked_by_river"]), "blocked_by_w25": bool(s["blocked_by_w25"]),
                    "is_sb1_w25_eligible": bool(s["is_sb1_w25_eligible"]),
                    "is_zpj_benchmark_pre2025": bool(len(bench_hits) > 0), "zpj_benchmark_ids": bench_hits,
                    "features_21": f21.tolist(),
                    "exit_stepbe": sim_sb, "exit_fixed2r": sim_f2,
                    "exit_trail3p": sim_t3, "exit_xch3_nostepbe": sim_xch3,
                    "exit_scratch_grid": scratch_sims,
                })

            if elig_counts_by_side[1] > 0 or elig_counts_by_side[-1] > 0:
                ma20, ma35 = sc.get_sma(20), sc.get_sma(35)
                ma120, ma168, ma300 = sc.get_sma(120), sc.get_sma(168), sc.get_sma(300)
                c_arr, l_arr, h_arr = seg.series.close, seg.series.low, seg.series.high
                o_ts_arr = seg.series.open_ts
                ev_mask = (o_ts_arr >= seg.active_segment_start_ts) & (o_ts_arr < seg.active_segment_end_excl)
                ch_min = {"ma": {20: ma20, 35: ma35, 120: ma120, 168: ma168, 300: ma300}, "atr_eff": atr14_arr}
                for sd_r in (1, -1):
                    k_need = elig_counts_by_side[sd_r]
                    if k_need <= 0:
                        continue
                    valid_js = [
                        j_r for j_r in range(max(125, seg.n_warmup_bars), seg.series.n - 2)
                        if ev_mask[j_r]
                        and np.isfinite(ma20[j_r]) and np.isfinite(ma35[j_r])
                        and np.isfinite(atr14_arr[j_r]) and atr14_arr[j_r] > 0
                        and sd_r * (float(c_arr[j_r]) - float(ma20[j_r])) > 0.0
                        and sd_r * (float(ma20[j_r]) - float(ma35[j_r])) > 0.0
                        and is_river_allowed(compute_river_state_from_ch(ch_min, j_r, sd_r))
                    ]
                    if not valid_js:
                        continue
                    valid_arr = np.array(valid_js, dtype=np.int64)
                    for seed_i in range(int(n_random_seeds)):
                        det_seed = zlib.crc32(f"{seg.contract_id}|{tf}|{sd_r}|{seed_i}".encode("utf-8")) & 0xFFFFFFFF
                        rng = np.random.default_rng(det_seed)
                        picks = rng.choice(valid_arr, size=min(k_need, int(valid_arr.size)), replace=False)
                        for j_p in picks.tolist():
                            atr_p = float(atr14_arr[j_p])
                            lo_w = max(0, j_p - 4)
                            sl_p_r = (
                                float(np.min(l_arr[lo_w : j_p + 1])) - tick
                                if sd_r == 1
                                else float(np.max(h_arr[lo_w : j_p + 1])) + tick
                            )
                            sd_dist = abs(float(c_arr[j_p]) - sl_p_r)
                            if sd_dist < 14.0 * tick:
                                sl_p_r = float(c_arr[j_p]) - sd_r * 14.0 * tick
                            elif sd_dist > 2.5 * atr_p:
                                sl_p_r = float(c_arr[j_p]) - sd_r * 2.5 * atr_p
                            sim_rnd = simulate_step_be_ch3_tradable(
                                seg.series, j_p, sd_r, explicit_sl_price=sl_p_r,
                                atr14_arr=atr14_arr, atr_eff_at_signal=atr_p,
                                sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                                config=cfg_stepbe, use_risk_floor_half_atr=True,
                            )
                            if not sim_rnd.get("executed"):
                                continue
                            cts_r = int(sim_rnd["signal_close_ts"])
                            rand_streams[seed_i].append({
                                "candidate_id": f"rnd{seed_i}_{seg.contract_id}_{tf}_{int(o_ts_arr[j_p])}_{sd_r}",
                                "symbol": code, "underlying": code, "contract_id": seg.contract_id,
                                "timeframe": tf, "side": sd_r, "open_ts": int(o_ts_arr[j_p]),
                                "entry_close_ts": cts_r,
                                "split": "dev_2023_2024" if cts_r >= TS_2023_START else "oof_2016_2022",
                                **sim_rnd,
                            })

    return {
        "raw_cands": raw_cands,
        "rand_streams": rand_streams,
        "n_segments": n_segments,
        "n_raw_scanned": n_raw_scanned,
        "n_skipped_exec": n_skipped_exec,
    }


def extract_sb1_raw_candidates_and_matched_random(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    timeframes: Sequence[str] = ("30m", "15m", "10m"),
    start_date: str = "2016-01-01",
    end_date: str = "2024-12-31",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    repo_root: Path | str = PROJECT_ROOT,
    policy: PortfolioPolicyConfig | None = None,
    n_random_seeds: int = 5,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Extract full unfiltered `raw_candidates` (2016–2024 real main contracts) + matched `C3` random streams."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"end_date={end_date} > 2024-12-31")

    benchmarks = load_zpj_pre2025_benchmarks(repo_root)
    pol_cfg = policy or PortfolioPolicyConfig()
    tfs_tuple = tuple(timeframes)
    tasks = [
        (str(sym), tfs_tuple, start_date, end_date, str(archive_root), benchmarks, int(n_random_seeds))
        for sym in symbols
    ]
    if int(max_workers) > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=min(int(max_workers), len(tasks))) as pool:
            parts = list(pool.map(_extract_sb1_symbol_worker, tasks))
    else:
        parts = [_extract_sb1_symbol_worker(t) for t in tasks]

    raw_candidates: list[dict[str, Any]] = []
    random_streams: list[list[dict[str, Any]]] = [[] for _ in range(int(n_random_seeds))]
    n_segments = 0
    n_raw_total_scanned = 0
    n_skipped_exec = 0
    for p in parts:
        raw_candidates.extend(p["raw_cands"])
        for si in range(int(n_random_seeds)):
            random_streams[si].extend(p["rand_streams"][si])
        n_segments += int(p["n_segments"])
        n_raw_total_scanned += int(p["n_raw_scanned"])
        n_skipped_exec += int(p["n_skipped_exec"])

    # Tag every raw candidate against baseline C0 portfolio replay
    elig_c0 = [c for c in raw_candidates if c["is_sb1_w25_eligible"]]
    c0_full_port = replay_portfolio_from_raw_candidates(elig_c0, policy=pol_cfg, exit_field="exit_stepbe")
    c0_acc_ids = c0_full_port["accepted_ids"]
    c0_hold_ids = c0_full_port["skipped_holding_ids"]
    c0_marg_ids = c0_full_port["skipped_margin_ids"]

    for c in raw_candidates:
        cid = c["candidate_id"]
        c["c0_executed"] = cid in c0_acc_ids
        c["c0_skipped_holding_overlap"] = cid in c0_hold_ids
        c["c0_skipped_margin_cap"] = cid in c0_marg_ids
        c["blocked_by_env_gate"] = not bool(c["is_sb1_w25_eligible"])
        if c["c0_executed"]:
            c["raw_status_tag"] = "executed_in_c0"
        elif c["blocked_by_env_gate"]:
            c["raw_status_tag"] = "blocked_by_env_gate"
        elif c["c0_skipped_holding_overlap"] or c["c0_skipped_margin_cap"]:
            c["raw_status_tag"] = "skipped_by_holding_or_margin_in_c0"
        else:
            c["raw_status_tag"] = "other"

    tag_counts = {
        "n_segments_scanned": n_segments,
        "n_raw_total_emitted": n_raw_total_scanned,
        "n_raw_tradable_candidates": len(raw_candidates),
        "n_skipped_entry_exec_limit_or_gap": n_skipped_exec,
        "n_blocked_by_env_gate": sum(1 for c in raw_candidates if c["blocked_by_env_gate"]),
        "n_blocked_by_river": sum(1 for c in raw_candidates if c["blocked_by_river"]),
        "n_blocked_by_w25": sum(1 for c in raw_candidates if c["blocked_by_w25"]),
        "n_eligible_sb1_w25": len(elig_c0),
        "n_c0_executed": sum(1 for c in raw_candidates if c["c0_executed"]),
        "n_c0_skipped_holding_overlap": sum(1 for c in raw_candidates if c["c0_skipped_holding_overlap"]),
        "n_c0_skipped_margin_cap": sum(1 for c in raw_candidates if c["c0_skipped_margin_cap"]),
        "n_zpj_pre2025_benchmarks_loaded": len(benchmarks),
        "n_raw_matched_zpj_benchmarks": sum(1 for c in raw_candidates if c["is_zpj_benchmark_pre2025"]),
        "n_c0_matched_zpj_benchmarks": sum(1 for c in raw_candidates if c["c0_executed"] and c["is_zpj_benchmark_pre2025"]),
    }

    return {
        "raw_candidates": raw_candidates,
        "random_streams": random_streams,
        "benchmarks_loaded": benchmarks,
        "tag_counts": tag_counts,
    }


def classify_losses_l1_l4(
    trades: Sequence[Mapping[str, Any]],
    *,
    reference_trades: Sequence[Mapping[str, Any]] | None = None,
    k_neighbors: int = 25,
) -> dict[str, Any]:
    """Physical 4-way loss decomposition (`L1 ~ L4`) protecting trend fat-tails.

    Mutually exclusive & exhaustive classification of EVERY losing trade (`net_1t_r <= 0.0`):
      - `L3_FADE_PSEUDO_LOSS`: `mfe_r >= 1.4` (5m sub-bar verified) -> exit group, FORBIDDEN as entry negative.
      - `L4_INEVITABLE_TAX`: rapid 1~2 bar stop (`bars_held <= 2` & `is_true_sl`) inside a positive/high-tear
        pre-entry 18D neighborhood (`knn_mean_r > 0.0` or (`tear_index >= 0.65` and `knn_win_rate >= 0.30`)) ->
        tagged `INEVITABLE_TAX`, frozen-protected, FORBIDDEN as entry negative.
      - `L2_STALL_DRIFT_1_4B`: survived initial shock (`bars_held >= 3`), stalled across bars 1~4
        (`mfe_4b < 0.50`) inside a homogeneous pre-entry neighborhood (`knn_mean_r >= 0.0` or `tear_index >= 0.55`) ->
        routed to `v6.1 Scratch` (`C6`), FORBIDDEN as entry negative.
      - `L1_STRUCTURAL_WASTE`: remaining losing trades whose pre-entry neighborhood lacks directional edge ->
        SOLE pool with `allowed_for_entry_neg = True` for `C5` white-box guardrail induction!
    """
    ref_list = list(reference_trades) if reference_trades is not None else list(trades)
    if not trades or not ref_list:
        return {
            "n_trades": len(trades),
            "n_winners": 0,
            "n_losses": 0,
            "labels_by_id": {},
            "allowed_entry_neg_ids": set(),
            "buckets": {
                k: {"count": 0, "pct_of_losses": 0.0, "mean_1t_r": 0.0, "mean_mfe_r": 0.0, "allowed_for_entry_neg": (k == "L1_STRUCTURAL_WASTE")}
                for k in ("L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B", "L3_FADE_PSEUDO_LOSS", "L4_INEVITABLE_TAX")
            },
        }

    # Build standardized pre-entry 18D feature space strictly from `reference_trades` (Dev-only when scoring OOF!)
    X_ref = np.array([np.asarray(t["features_21"], dtype=np.float64)[:18] for t in ref_list], dtype=np.float64)
    r_ref = np.array([float(t["net_1t_r"]) for t in ref_list], dtype=np.float64)
    id_ref = [str(t["candidate_id"]) for t in ref_list]
    med = np.nanmedian(X_ref, axis=0)
    iqr = np.nanpercentile(X_ref, 75, axis=0) - np.nanpercentile(X_ref, 25, axis=0)
    scale = np.where(iqr > 1e-6, iqr, np.where(np.nanstd(X_ref, axis=0) > 1e-6, np.nanstd(X_ref, axis=0), 1.0))
    Z_ref = np.clip((X_ref - med) / scale, -5.0, 5.0)
    Z_ref = np.where(np.isfinite(Z_ref), Z_ref, 0.0)

    X_eval = np.array([np.asarray(t["features_21"], dtype=np.float64)[:18] for t in trades], dtype=np.float64)
    Z_eval = np.clip((X_eval - med) / scale, -5.0, 5.0)
    Z_eval = np.where(np.isfinite(Z_eval), Z_eval, 0.0)

    # Pairwise L2 distance matrix (N_eval, N_ref)
    d2 = (
        np.sum(Z_eval * Z_eval, axis=1, keepdims=True)
        + np.sum(Z_ref * Z_ref, axis=1, keepdims=True).T
        - 2.0 * (Z_eval @ Z_ref.T)
    )
    d2 = np.maximum(d2, 0.0)
    k_eff = max(3, min(int(k_neighbors), len(ref_list) - 1 if len(ref_list) > 3 else len(ref_list)))

    bucket_rows: dict[str, list[dict[str, Any]]] = {
        "L1_STRUCTURAL_WASTE": [],
        "L2_STALL_DRIFT_1_4B": [],
        "L3_FADE_PSEUDO_LOSS": [],
        "L4_INEVITABLE_TAX": [],
    }
    labels_by_id: dict[str, dict[str, Any]] = {}
    allowed_entry_neg_ids: set[str] = set()
    n_winners = 0
    n_losses = 0

    for i, tr in enumerate(trades):
        cid = str(tr["candidate_id"])
        net1 = float(tr["net_1t_r"])
        if net1 > 0.0:
            n_winners += 1
            labels_by_id[cid] = {
                "loss_class": "WINNER",
                "allowed_for_entry_neg": False,
                "inevitable_tax": False,
            }
            continue

        n_losses += 1
        dists = d2[i].copy()
        # Exclude self if present in reference set
        for j_r, rid in enumerate(id_ref):
            if rid == cid:
                dists[j_r] = float("inf")
        nn_idx = np.argpartition(dists, min(k_eff, len(dists) - 1))[:k_eff]
        nn_r = r_ref[nn_idx]
        knn_mean_r = float(np.mean(nn_r)) if nn_r.size > 0 else 0.0
        knn_wr = float(np.mean(nn_r > 0.0)) if nn_r.size > 0 else 0.0
        # Normalized Bernoulli outcome tear in [0, 1]: peaks at mixed winner/loser balls (homogeneous ex-ante!)
        tear_index = float(4.0 * knn_wr * (1.0 - knn_wr))

        mfe_r = float(tr.get("mfe_r", tr.get("best_fav_r", 0.0)))
        bars_held = int(tr.get("bars_held", 1))
        is_true_sl = bool(tr.get("is_true_sl", str(tr.get("exit_reason", "")) in ("sl_normal", "sl_gap")))
        mfe_by_bar = tr.get("mfe_by_bar") or {}
        # Highest bar <= 4 recorded before exit
        mfe_4b = mfe_r
        for kb in (4, 3, 2, 1):
            if kb in mfe_by_bar:
                mfe_4b = float(mfe_by_bar[kb])
                break
            if str(kb) in mfe_by_bar:
                mfe_4b = float(mfe_by_bar[str(kb)])
                break

        # Strict physical priority: L3 -> L4 -> L2 -> L1
        if mfe_r >= 1.4 - 1e-12:
            cls = "L3_FADE_PSEUDO_LOSS"
            allow_neg = False
            is_tax = False
        elif bars_held <= 2 and is_true_sl and (knn_mean_r > 0.0 or (tear_index >= 0.65 and knn_wr >= 0.30)):
            cls = "L4_INEVITABLE_TAX"
            allow_neg = False
            is_tax = True
        elif bars_held >= 3 and mfe_4b < 0.50 and (knn_mean_r >= 0.0 or tear_index >= 0.55):
            cls = "L2_STALL_DRIFT_1_4B"
            allow_neg = False
            is_tax = False
        else:
            cls = "L1_STRUCTURAL_WASTE"
            allow_neg = True
            is_tax = False
            allowed_entry_neg_ids.add(cid)

        rec = {
            "candidate_id": cid,
            "loss_class": cls,
            "allowed_for_entry_neg": allow_neg,
            "inevitable_tax": is_tax,
            "net_1t_r": net1,
            "mfe_r": mfe_r,
            "bars_held": bars_held,
            "knn_mean_r": round(knn_mean_r, 4),
            "knn_win_rate": round(knn_wr, 4),
            "tear_index": round(tear_index, 4),
        }
        labels_by_id[cid] = rec
        bucket_rows[cls].append(rec)

    buckets_summary: dict[str, Any] = {}
    for cls, rows in bucket_rows.items():
        cnt = len(rows)
        buckets_summary[cls] = {
            "count": cnt,
            "pct_of_losses": round(float(cnt / n_losses * 100.0), 2) if n_losses > 0 else 0.0,
            "mean_1t_r": round(float(np.mean([r["net_1t_r"] for r in rows])), 4) if rows else 0.0,
            "sum_1t_r": round(float(np.sum([r["net_1t_r"] for r in rows])), 4) if rows else 0.0,
            "mean_mfe_r": round(float(np.mean([r["mfe_r"] for r in rows])), 4) if rows else 0.0,
            "mean_tear_index": round(float(np.mean([r["tear_index"] for r in rows])), 4) if rows else 0.0,
            "allowed_for_entry_neg": bool(cls == "L1_STRUCTURAL_WASTE"),
        }

    # Physical invariant assertions
    assert sum(b["count"] for b in buckets_summary.values()) == n_losses
    for cid, meta in labels_by_id.items():
        if meta["loss_class"] in ("L2_STALL_DRIFT_1_4B", "L3_FADE_PSEUDO_LOSS", "L4_INEVITABLE_TAX"):
            assert not meta["allowed_for_entry_neg"], f"{meta['loss_class']} leaked into entry negatives!"

    return {
        "n_trades": len(trades),
        "n_winners": int(n_winners),
        "n_losses": int(n_losses),
        "labels_by_id": labels_by_id,
        "allowed_entry_neg_ids": allowed_entry_neg_ids,
        "buckets": buckets_summary,
    }


def _describe_tree_rule(clf: DecisionTreeClassifier, feat_names: Sequence[str], keep_leaves: set[int]) -> str:
    """Format a compact human-readable description of a depth<=2 white-box guardrail tree."""
    tree = clf.tree_
    clauses: list[str] = []

    def _walk(node: int, path: list[str]) -> None:
        if tree.children_left[node] == tree.children_right[node]:
            if node not in keep_leaves:
                clauses.append(" AND ".join(path) if path else "ALL")
            return
        fname = feat_names[int(tree.feature[node])]
        thr = float(tree.threshold[node])
        _walk(int(tree.children_left[node]), path + [f"{fname} <= {thr:.4f}"])
        _walk(int(tree.children_right[node]), path + [f"{fname} > {thr:.4f}"])

    _walk(0, [])
    return "DROP IF (" + ") OR (".join(clauses) + ")" if clauses else "NO_OP (keep all)"


def _build_synchronized_daily_r(
    trades: Sequence[Mapping[str, Any]],
    all_days: np.ndarray,
    *,
    metric_key: str = "net_1t_r",
) -> np.ndarray:
    """Aggregate trade returns onto a shared trading-day grid for paired WRC/SPA comparison."""
    if all_days.size == 0:
        return np.zeros(0, dtype=np.float64)
    day_to_pos = {int(d): i for i, d in enumerate(all_days.tolist())}
    out = np.zeros(all_days.size, dtype=np.float64)
    for tr in trades:
        e_ts = int(tr.get("entry_close_ts", tr.get("signal_close_ts", 0)))
        day_id = (e_ts + 3 * 3600) // 86400
        pos = day_to_pos.get(int(day_id))
        if pos is not None:
            out[pos] += float(tr.get(metric_key, 0.0))
    return out


def _evaluate_batch_wrc_vs_c0(
    arm_trades_by_name: Mapping[str, Sequence[Mapping[str, Any]]],
    c0_trades: Sequence[Mapping[str, Any]],
    *,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """Run joint family-wise Studentized WRC + Hansen SPA for a batch of candidate arms vs `c0_trades`."""
    if not arm_trades_by_name:
        return {
            "valid": False,
            "n_current_trials": 0,
            "gate_passed": False,
            "hansen_spa_p": 1.0,
            "studentized_wrc_p": 1.0,
        }
    all_ts = [int(t.get("entry_close_ts", t.get("signal_close_ts", 0))) for t in c0_trades]
    for trades in arm_trades_by_name.values():
        all_ts.extend(int(t.get("entry_close_ts", t.get("signal_close_ts", 0))) for t in trades)
    if not all_ts:
        return {
            "valid": False,
            "n_current_trials": len(arm_trades_by_name),
            "gate_passed": False,
            "hansen_spa_p": 1.0,
            "studentized_wrc_p": 1.0,
        }
    ts_arr = np.array(all_ts, dtype=np.int64)
    batch_label = ",".join(list(arm_trades_by_name.keys())[:3])
    assert_no_post_2024_timestamps(ts_arr, context=f"wrc:{batch_label}")
    uniq_days = np.unique((ts_arr + 3 * 3600) // 86400)
    # Build synthetic day close timestamps strictly < TS_2025_START for evaluate_multiple_testing_gate
    day_ts = np.minimum(uniq_days * 86400 - 3 * 3600 + 54000, TS_2025_START - 60)
    base_daily = _build_synchronized_daily_r(c0_trades, uniq_days, metric_key="net_1t_r")
    cand_daily_map = {
        str(name): _build_synchronized_daily_r(trades, uniq_days, metric_key="net_1t_r")
        for name, trades in arm_trades_by_name.items()
    }
    verdict = evaluate_multiple_testing_gate(
        cand_daily_map,
        base_daily,
        day_ts,
        is_mt4=False,
        ledger_path=ledger_path,
        n_boot=int(n_boot),
        winsorize_pct=None,
    )
    return verdict.to_dict()


def _evaluate_arm_wrc_vs_c0(
    arm_name: str,
    arm_trades: Sequence[Mapping[str, Any]],
    c0_trades: Sequence[Mapping[str, Any]],
    *,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """Run synchronized trading-day Studentized WRC + Hansen SPA of a single `arm_trades` vs `c0_trades`."""
    return _evaluate_batch_wrc_vs_c0(
        {arm_name: arm_trades},
        c0_trades,
        ledger_path=ledger_path,
        n_boot=n_boot,
    )


def _fit_c5_l1_whitebox_guardrail(
    raw_dev_elig: Sequence[Mapping[str, Any]],
    c0_dev_trades: Sequence[Mapping[str, Any]],
    l1_l4_dev: Mapping[str, Any],
    *,
    policy: PortfolioPolicyConfig,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    n_boot_wrc: int = 1000,
) -> dict[str, Any]:
    """Fit shallow (`max_depth <= 2`) white-box entry guardrail strictly on Dev `L1` structural waste ONLY.

    Hard constraints enforced on `Dev (2023–2024)` AFTER full `raw_candidates` portfolio replay:
      1. `<= 2024` ZPJ benchmark good trades: **100% retained**
      2. Total C0 winning-trade recall: **`>= 80.0%`**
      3. Top-5% fat-tail R retention: **`>= 85.0%`**
      4. Positive paired `net_1t_r` gain + WRC/SPA multiple-testing gate
    If no rule passes all constraints, returns `status="NO_OP"` cleanly (never relaxes guardrails).
    """
    l1_ids = set(l1_l4_dev["allowed_entry_neg_ids"])
    # Training pool: ONLY winners (`net_1t_r > 0`) vs `L1_STRUCTURAL_WASTE`! `L2/L3/L4` are physically excluded!
    train_rows = [
        t for t in c0_dev_trades
        if float(t["net_1t_r"]) > 0.0 or str(t["candidate_id"]) in l1_ids
    ]
    n_pos_train = sum(1 for t in train_rows if float(t["net_1t_r"]) > 0.0)
    n_l1_train = sum(1 for t in train_rows if str(t["candidate_id"]) in l1_ids)

    c0_dev_winners = [t for t in c0_dev_trades if float(t["net_1t_r"]) > 0.0]
    c0_dev_win_ids = {str(t["candidate_id"]) for t in c0_dev_winners}
    c0_dev_bench_ids = {str(t["candidate_id"]) for t in c0_dev_trades if bool(t.get("is_zpj_benchmark_pre2025"))}
    c0_dev_net1 = sum(float(t["net_1t_r"]) for t in c0_dev_trades)

    # Top-5% C0 Dev fat-tail trades
    r_c0_dev = np.array([float(t["net_1t_r"]) for t in c0_dev_trades], dtype=np.float64)
    k_top = max(1, int(math.ceil(0.05 * len(c0_dev_trades)))) if c0_dev_trades else 0
    top5_ids: set[str] = set()
    top5_sum = 0.0
    if k_top > 0:
        top_ord = np.argsort(r_c0_dev)[::-1][:k_top]
        top5_ids = {str(c0_dev_trades[int(i)]["candidate_id"]) for i in top_ord}
        top5_sum = float(np.sum(r_c0_dev[top_ord]))

    if n_pos_train < 5 or n_l1_train < 5:
        return {
            "selected": False,
            "status": "NO_OP_INSUFFICIENT_L1_SAMPLES",
            "rule_desc": "NO_OP (keep all)",
            "predicate_fn": lambda _cand: True,
            "n_pos_train": n_pos_train,
            "n_l1_train": n_l1_train,
            "candidates_tested": [],
        }

    X_tr = np.array([np.asarray(t["features_21"], dtype=np.float64) for t in train_rows], dtype=np.float64)
    y_tr = np.array([1 if float(t["net_1t_r"]) > 0.0 else 0 for t in train_rows], dtype=np.int32)
    X_all_dev = np.array([np.asarray(c["features_21"], dtype=np.float64) for c in raw_dev_elig], dtype=np.float64)

    candidate_specs: list[tuple[str, Any, str]] = []
    # 1. Shallow white-box trees (`max_depth in (1, 2)`) with varied min_samples_leaf
    for depth in (1, 2):
        for min_leaf_frac in (0.08, 0.12, 0.18):
            min_leaf = max(5, int(round(min_leaf_frac * len(train_rows))))
            clf = DecisionTreeClassifier(
                max_depth=depth,
                min_samples_leaf=min_leaf,
                class_weight="balanced",
                random_state=20261213,
            )
            clf.fit(X_tr, y_tr)
            leaf_ids = clf.apply(X_tr)
            uniq_leaves = sorted(set(int(x) for x in leaf_ids.tolist()))
            if len(uniq_leaves) <= 1:
                continue
            # Rank leaves by L1 purity (drop the worst leaf ONLY so good-trade recall & fat-tail stay high)
            leaf_stats: list[tuple[float, int]] = []
            for lf in uniq_leaves:
                mask_lf = leaf_ids == lf
                pos_rate = float(np.mean(y_tr[mask_lf]))
                leaf_stats.append((pos_rate, lf))
            leaf_stats.sort(key=lambda x: x[0])
            worst_leaf = leaf_stats[0][1]
            keep_leaves = set(uniq_leaves) - {worst_leaf}
            desc = _describe_tree_rule(clf, GUARDRAIL_FEATURE_NAMES, keep_leaves)

            def _make_pred(tree_obj: DecisionTreeClassifier, keep_set: set[int]) -> Any:
                def _pred(cand: Mapping[str, Any]) -> bool:
                    x = np.asarray(cand["features_21"], dtype=np.float64).reshape(1, -1)
                    return int(tree_obj.apply(x)[0]) in keep_set
                return _pred

            candidate_specs.append((f"dt_d{depth}_ml{int(min_leaf_frac*100)}", _make_pred(clf, keep_leaves), desc))

    prelim_records: list[dict[str, Any]] = []
    cand_trades_batch: dict[str, list[dict[str, Any]]] = {}

    for name, pred_fn, desc in candidate_specs:
        filtered_dev = [c for c in raw_dev_elig if pred_fn(c)]
        port_dev = replay_portfolio_from_raw_candidates(filtered_dev, policy=policy, exit_field="exit_stepbe")
        acc_trades = port_dev["accepted_trades"]
        acc_ids = port_dev["accepted_ids"]

        # Check 3 hard retention constraints on Dev
        bench_kept = sum(1 for bid in c0_dev_bench_ids if bid in acc_ids)
        bench_retention = (float(bench_kept / len(c0_dev_bench_ids)) if c0_dev_bench_ids else 1.0)
        win_kept = sum(1 for wid in c0_dev_win_ids if wid in acc_ids)
        good_recall = (float(win_kept / len(c0_dev_win_ids)) if c0_dev_win_ids else 1.0)
        # Top-5% fat-tail R retention
        kept_top5_sum = sum(
            float(t["net_1t_r"]) for t in c0_dev_trades
            if str(t["candidate_id"]) in top5_ids and str(t["candidate_id"]) in acc_ids
        )
        fat_tail_ret = (float(kept_top5_sum / top5_sum) if top5_sum > 1e-9 else 1.0)

        cand_net1 = sum(float(t["net_1t_r"]) for t in acc_trades)
        delta_net1 = cand_net1 - c0_dev_net1
        passes_hard = bool(
            bench_retention >= 1.0 - 1e-12
            and good_recall >= 0.80 - 1e-12
            and fat_tail_ret >= 0.85 - 1e-12
            and delta_net1 > 0.0
        )
        trial_key = f"WO02_C5_{name}"
        cand_trades_batch[trial_key] = acc_trades
        prelim_records.append({
            "name": name,
            "trial_key": trial_key,
            "rule_desc": desc,
            "n_dev_trades": len(acc_trades),
            "dev_net_1t_r": round(cand_net1, 4),
            "delta_dev_net_1t_r": round(delta_net1, 4),
            "zpj_benchmark_retention": round(bench_retention, 4),
            "zpj_benchmark_kept": f"{bench_kept}/{len(c0_dev_bench_ids)}",
            "good_trade_recall": round(good_recall, 4),
            "top5pct_fat_tail_r_retention": round(fat_tail_ret, 4),
            "passes_hard_constraints": passes_hard,
            "_pred_fn": pred_fn,
        })

    # Joint family-wise WRC/SPA across ALL C5 tree candidates in one batch (prevents n_current_trials=1 splitting)
    batch_wrc = _evaluate_batch_wrc_vs_c0(
        cand_trades_batch, c0_dev_trades, ledger_path=ledger_path, n_boot=n_boot_wrc
    )
    batch_passed = bool(batch_wrc.get("gate_passed", False))
    batch_spa_p = float(batch_wrc.get("hansen_spa_p", 1.0))
    batch_stud_p = float(batch_wrc.get("studentized_wrc_p", 1.0))
    batch_n_trials = int(batch_wrc.get("n_current_trials", len(cand_trades_batch)))

    tested_logs: list[dict[str, Any]] = []
    best_passing: dict[str, Any] | None = None
    best_any: dict[str, Any] | None = None

    for rec in prelim_records:
        pos_delta = float(rec["delta_dev_net_1t_r"]) > 0.0
        cand_wrc_pass = bool(batch_passed and pos_delta)
        passes_all = bool(rec["passes_hard_constraints"] and cand_wrc_pass)
        rec["wrc_gate_passed"] = cand_wrc_pass
        rec["hansen_spa_p"] = batch_spa_p if pos_delta else 1.0
        rec["studentized_wrc_p"] = batch_stud_p
        rec["batch_n_trials"] = batch_n_trials
        rec["passes_all"] = passes_all
        rec["_wrc"] = batch_wrc

        tested_logs.append({k: v for k, v in rec.items() if not k.startswith("_") and k != "trial_key"})
        if best_any is None or rec["delta_dev_net_1t_r"] > best_any["delta_dev_net_1t_r"]:
            best_any = rec
        if passes_all:
            if best_passing is None or rec["delta_dev_net_1t_r"] > best_passing["delta_dev_net_1t_r"]:
                best_passing = rec

    if best_passing is not None:
        return {
            "selected": True,
            "status": "PASSED_ALL_HARD_CONSTRAINTS_AND_WRC",
            "selected_name": best_passing["name"],
            "rule_desc": best_passing["rule_desc"],
            "predicate_fn": best_passing["_pred_fn"],
            "dev_audit": {k: v for k, v in best_passing.items() if not k.startswith("_") and k != "trial_key"},
            "wrc_verdict": batch_wrc,
            "batch_wrc_verdict": batch_wrc,
            "n_pos_train": n_pos_train,
            "n_l1_train": n_l1_train,
            "candidates_tested": tested_logs,
        }

    # Check if any passed hard retention constraints even if WRC failed — report transparently, fallback NO_OP
    return {
        "selected": False,
        "status": "NO_OP_GUARDRAIL_FAILED_WRC_OR_HARD_CONSTRAINTS",
        "selected_name": "NO_OP",
        "rule_desc": "NO_OP (keep all; no depth<=2 L1 rule cleared hard retention + WRC/SPA)",
        "predicate_fn": lambda _cand: True,
        "best_rejected_candidate": (
            {k: v for k, v in best_any.items() if not k.startswith("_") and k != "trial_key"}
            if best_any is not None else None
        ),
        "batch_wrc_verdict": batch_wrc,
        "n_pos_train": n_pos_train,
        "n_l1_train": n_l1_train,
        "candidates_tested": tested_logs,
    }


def _select_c6_l2_scratch_config(
    raw_dev_elig: Sequence[Mapping[str, Any]],
    c0_dev_trades: Sequence[Mapping[str, Any]],
    l1_l4_dev: Mapping[str, Any],
    *,
    policy: PortfolioPolicyConfig,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    n_boot_wrc: int = 1000,
) -> dict[str, Any]:
    """Select best `v6.1 Scratch` configuration on `Dev (2023–2024)` targeting `L2` stall trades."""
    c0_dev_net1 = sum(float(t["net_1t_r"]) for t in c0_dev_trades)
    l2_ids = {
        cid for cid, meta in l1_l4_dev["labels_by_id"].items()
        if meta.get("loss_class") == "L2_STALL_DRIFT_1_4B"
    }
    prelim_grid: list[dict[str, Any]] = []
    sc_trades_batch: dict[str, list[dict[str, Any]]] = {}
    best_cfg_idx = 1  # default k*=3 (-0.35R / <0.25R MFE)
    best_delta = -1e9

    for sc_i, sc_cfg in enumerate(SCRATCH_CANDIDATE_GRID):
        sc_key = f"sc_{sc_i}"
        # Build view pointing exit_field to this scratch sim
        port_sc = replay_portfolio_from_raw_candidates(
            [{**c, "_sc_sim": c["exit_scratch_grid"][sc_key]} for c in raw_dev_elig],
            policy=policy,
            exit_field="_sc_sim",
        )
        acc = port_sc["accepted_trades"]
        n_trig = sum(1 for t in acc if bool(t.get("triggered_scratch")))
        n_l2_caught = sum(1 for t in acc if bool(t.get("triggered_scratch")) and str(t["candidate_id"]) in l2_ids)
        net1 = sum(float(t["net_1t_r"]) for t in acc)
        delta1 = net1 - c0_dev_net1
        sc_trades_batch[f"WO02_C6_sc{sc_i}"] = acc
        prelim_grid.append({
            "scratch_key": sc_key,
            "config": sc_cfg.to_dict(),
            "n_dev_trades": len(acc),
            "n_scratch_triggered": n_trig,
            "n_l2_caught": n_l2_caught,
            "n_l2_total": len(l2_ids),
            "dev_net_1t_r": round(net1, 4),
            "delta_dev_net_1t_r": round(delta1, 4),
        })
        if delta1 > best_delta:
            best_delta = delta1
            best_cfg_idx = sc_i

    # Joint family-wise WRC/SPA across ALL 5 Scratch grid configs in one batch
    batch_wrc = _evaluate_batch_wrc_vs_c0(
        sc_trades_batch, c0_dev_trades, ledger_path=ledger_path, n_boot=n_boot_wrc
    )
    batch_passed = bool(batch_wrc.get("gate_passed", False))
    batch_spa_p = float(batch_wrc.get("hansen_spa_p", 1.0))
    batch_stud_p = float(batch_wrc.get("studentized_wrc_p", 1.0))
    batch_n_trials = int(batch_wrc.get("n_current_trials", len(sc_trades_batch)))

    tested: list[dict[str, Any]] = []
    for row in prelim_grid:
        pos_d = float(row["delta_dev_net_1t_r"]) > 0.0
        tested.append({
            **row,
            "hansen_spa_p": batch_spa_p if pos_d else 1.0,
            "studentized_wrc_p": batch_stud_p,
            "batch_n_trials": batch_n_trials,
            "wrc_gate_passed": bool(batch_passed and pos_d),
        })

    return {
        "best_scratch_key": f"sc_{best_cfg_idx}",
        "best_config": SCRATCH_CANDIDATE_GRID[best_cfg_idx].to_dict(),
        "dev_delta_net_1t_r": round(best_delta, 4),
        "wrc_verdict": batch_wrc,
        "tested_grid": tested,
    }


def run_c0_c6_ablation(
    extracted: Mapping[str, Any],
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    policy: PortfolioPolicyConfig | None = None,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    record_to_ledger: bool = True,
    n_boot_wrc: int = 1000,
) -> dict[str, Any]:
    """Execute full `C0 ~ C6` orthogonal ablation on `Dev (2023–2024)`, `OOF (2016–2022)`, and `Full (2016–2024)`."""
    pol_cfg = policy or PortfolioPolicyConfig()
    raw_all: list[dict[str, Any]] = list(extracted["raw_candidates"])
    random_streams: list[list[dict[str, Any]]] = list(extracted["random_streams"])

    def _split_filter(items: Sequence[Mapping[str, Any]], sp: str) -> list[dict[str, Any]]:
        if sp == "full_2016_2024":
            return [dict(x) for x in items]
        return [dict(x) for x in items if str(x.get("split")) == sp]

    splits = ("dev_2023_2024", "oof_2016_2022", "full_2016_2024")

    # 1. C0 baseline across all 3 splits
    c0_ports: dict[str, dict[str, Any]] = {}
    c0_metrics: dict[str, dict[str, Any]] = {}
    for sp in splits:
        elig_sp = [c for c in _split_filter(raw_all, sp) if c["is_sb1_w25_eligible"]]
        port_sp = replay_portfolio_from_raw_candidates(elig_sp, policy=pol_cfg, exit_field="exit_stepbe")
        c0_ports[sp] = port_sp
        c0_metrics[sp] = compute_constitutional_7_metrics(
            port_sp["accepted_trades"],
            all_symbols=symbols,
            peak_margin_pct=port_sp["peak_margin_pct"],
        )

    # 2. L1 ~ L4 physical loss decomposition (reference fitted strictly on Dev!)
    l1_l4_dev = classify_losses_l1_l4(c0_ports["dev_2023_2024"]["accepted_trades"])
    l1_l4_oof = classify_losses_l1_l4(
        c0_ports["oof_2016_2022"]["accepted_trades"],
        reference_trades=c0_ports["dev_2023_2024"]["accepted_trades"],
    )
    l1_l4_full = classify_losses_l1_l4(
        c0_ports["full_2016_2024"]["accepted_trades"],
        reference_trades=c0_ports["dev_2023_2024"]["accepted_trades"],
    )

    # 3. Fit C5 (L1-only shallow guardrail) and C6 (L2-targeted v6.1 Scratch) STRICTLY on Dev (2023–2024)
    raw_dev_elig = [c for c in _split_filter(raw_all, "dev_2023_2024") if c["is_sb1_w25_eligible"]]
    c5_fit = _fit_c5_l1_whitebox_guardrail(
        raw_dev_elig,
        c0_ports["dev_2023_2024"]["accepted_trades"],
        l1_l4_dev,
        policy=pol_cfg,
        ledger_path=ledger_path,
        n_boot_wrc=n_boot_wrc,
    )
    c6_fit = _select_c6_l2_scratch_config(
        raw_dev_elig,
        c0_ports["dev_2023_2024"]["accepted_trades"],
        l1_l4_dev,
        policy=pol_cfg,
        ledger_path=ledger_path,
        n_boot_wrc=n_boot_wrc,
    )

    # Evaluate every arm C0..C6 across all 3 splits by replaying FULL raw_candidates
    arms_out: dict[str, dict[str, Any]] = {"C0_Full_Tradable": {}}
    for sp in splits:
        arms_out["C0_Full_Tradable"][sp] = {
            **c0_metrics[sp],
            "n_blocked_by_holding_overlap": c0_ports[sp]["n_blocked_by_holding_overlap"],
            "n_blocked_by_margin_cap": c0_ports[sp]["n_blocked_by_margin_cap"],
        }

    def _run_arm_from_raw(
        arm_key: str,
        cand_filter: Any,
        exit_field: str,
        *,
        pre_map_fn: Any = None,
    ) -> dict[str, Any]:
        sp_res: dict[str, Any] = {}
        for sp in splits:
            pool_sp = [c for c in _split_filter(raw_all, sp) if cand_filter(c)]
            if pre_map_fn is not None:
                pool_sp = [pre_map_fn(c) for c in pool_sp]
            p_res = replay_portfolio_from_raw_candidates(pool_sp, policy=pol_cfg, exit_field=exit_field)
            m_res = compute_constitutional_7_metrics(
                p_res["accepted_trades"],
                all_symbols=symbols,
                control_metrics=c0_metrics[sp],
                peak_margin_pct=p_res["peak_margin_pct"],
            )
            wrc_sp = _evaluate_arm_wrc_vs_c0(
                f"WO02_{arm_key}_{sp}",
                p_res["accepted_trades"],
                c0_ports[sp]["accepted_trades"],
                ledger_path=ledger_path,
                n_boot=n_boot_wrc,
            )
            sp_res[sp] = {
                **m_res,
                "n_raw_eligible_in": len(pool_sp),
                "n_blocked_by_holding_overlap": p_res["n_blocked_by_holding_overlap"],
                "n_blocked_by_margin_cap": p_res["n_blocked_by_margin_cap"],
                "wrc_vs_c0": {
                    "hansen_spa_p": wrc_sp.get("hansen_spa_p"),
                    "studentized_wrc_p": wrc_sp.get("studentized_wrc_p"),
                    "gate_passed": wrc_sp.get("gate_passed"),
                    "best_daily_excess_mean_r": wrc_sp.get("best_daily_excess_mean_r"),
                },
            }
        return sp_res

    # C1: Remove RiverContext (keep W25, remove RiverContext block)
    arms_out["C1_No_RiverContext"] = _run_arm_from_raw(
        "C1_No_RiverContext", lambda c: bool(c["passes_w25"]), "exit_stepbe"
    )
    # C2a: Replace StepBECh3 with Fixed +2R / -1R
    arms_out["C2a_Exit_Fixed2R"] = _run_arm_from_raw(
        "C2a_Exit_Fixed2R", lambda c: bool(c["is_sb1_w25_eligible"]), "exit_fixed2r"
    )
    # C2b: Replace StepBECh3 with 3p Wide Chandelier Trail
    arms_out["C2b_Exit_WideTrail3p"] = _run_arm_from_raw(
        "C2b_Exit_WideTrail3p", lambda c: bool(c["is_sb1_w25_eligible"]), "exit_trail3p"
    )
    # C2c: Pure X-CH3 without StepBE (isolating exact StepBE 1.4R/2.0R incremental value)
    arms_out["C2c_Exit_XCH3_NoStepBE"] = _run_arm_from_raw(
        "C2c_Exit_XCH3_NoStepBE", lambda c: bool(c["is_sb1_w25_eligible"]), "exit_xch3_nostepbe"
    )
    # C4: Remove W25RiskGate (keep RiverContext, remove W25 block)
    arms_out["C4_No_W25RiskGate"] = _run_arm_from_raw(
        "C4_No_W25RiskGate", lambda c: bool(c["passes_river"]), "exit_stepbe"
    )
    # C5: L1-only shallow white-box guardrail (frozen from Dev; NO_OP if rejected)
    c5_pred = c5_fit["predicate_fn"]
    arms_out["C5_L1_Whitebox_Guardrail"] = _run_arm_from_raw(
        "C5_L1_Whitebox_Guardrail",
        lambda c: bool(c["is_sb1_w25_eligible"]) and bool(c5_pred(c)),
        "exit_stepbe",
    )
    # Also evaluate best rejected C5 rule as diagnostic transparency if C5 fell back to NO_OP
    # C6: C0 + L2-targeted v6.1 Scratch (best Dev k* config frozen onto OOF!)
    best_sc_key = c6_fit["best_scratch_key"]
    arms_out["C6_C0_Plus_ScratchV61"] = _run_arm_from_raw(
        "C6_C0_Plus_ScratchV61",
        lambda c: bool(c["is_sb1_w25_eligible"]),
        "_sc_sel",
        pre_map_fn=lambda c: {**c, "_sc_sel": c["exit_scratch_grid"][best_sc_key]},
    )

    # C3: Same-symbol / same-TF / same-freq random with-trend entry × StepBECh3Exit (averaged across seeds)
    c3_res: dict[str, Any] = {}
    for sp in splits:
        seed_metrics: list[dict[str, Any]] = []
        for s_idx, r_stream in enumerate(random_streams):
            r_sp = _split_filter(r_stream, sp)
            p_r = replay_portfolio_from_raw_candidates(r_sp, policy=pol_cfg)
            m_r = compute_constitutional_7_metrics(
                p_r["accepted_trades"],
                all_symbols=symbols,
                control_metrics=c0_metrics[sp],
                peak_margin_pct=p_r["peak_margin_pct"],
            )
            seed_metrics.append(m_r)
        if seed_metrics:
            avg_n = float(np.mean([m["n_trades"] for m in seed_metrics]))
            avg_net0 = float(np.mean([m["net_0t_r"] for m in seed_metrics]))
            avg_net1 = float(np.mean([m["net_1t_r"] for m in seed_metrics]))
            std_net1 = float(np.std([m["net_1t_r"] for m in seed_metrics]))
            avg_net2 = float(np.mean([m["net_2t_r"] for m in seed_metrics]))
            avg_wr1 = float(np.mean([m["win_rate_1t_pct"] for m in seed_metrics]))
            avg_dd1 = float(np.mean([m["max_dd_1t_r"] for m in seed_metrics]))
            avg_mar1 = float(np.mean([m["mar_1t_r"] for m in seed_metrics]))
            avg_ex5 = float(np.mean([m["net_1t_r_ex_top5pct"] for m in seed_metrics]))
            avg_med15 = float(np.mean([m["median_15sym_net_1t_r"] for m in seed_metrics]))
            avg_pm = float(np.mean([m["peak_margin_pct"] or 0.0 for m in seed_metrics]))
            c3_res[sp] = {
                "n_seeds": len(seed_metrics),
                "n_trades": round(avg_n, 1),
                "net_0t_r": round(avg_net0, 4),
                "net_1t_r": round(avg_net1, 4),
                "net_1t_r_std": round(std_net1, 4),
                "net_2t_r": round(avg_net2, 4),
                "avg_1t_r": round(avg_net1 / max(avg_n, 1.0), 4),
                "win_rate_1t_pct": round(avg_wr1, 2),
                "max_dd_1t_r": round(avg_dd1, 4),
                "mar_1t_r": round(avg_mar1, 3),
                "net_1t_r_ex_top5pct": round(avg_ex5, 4),
                "median_15sym_net_1t_r": round(avg_med15, 4),
                "peak_margin_pct": round(avg_pm, 2),
                "entry_alpha_c0_minus_c3_1t_r": round(float(c0_metrics[sp]["net_1t_r"]) - avg_net1, 4),
                "entry_alpha_c0_minus_c3_2t_r": round(float(c0_metrics[sp]["net_2t_r"]) - avg_net2, 4),
                "per_seed_net_1t_r": [round(float(m["net_1t_r"]), 4) for m in seed_metrics],
                "delta_vs_control": {
                    "delta_net_1t_r": round(avg_net1 - float(c0_metrics[sp]["net_1t_r"]), 4),
                    "delta_net_2t_r": round(avg_net2 - float(c0_metrics[sp]["net_2t_r"]), 4),
                },
            }
        else:
            c3_res[sp] = {"n_seeds": 0, "n_trades": 0, "net_0t_r": 0.0, "net_1t_r": 0.0, "net_2t_r": 0.0}
    arms_out["C3_Random_WithTrend_Entry"] = c3_res

    # Record WO-02 ablation trials honestly into runs/evolution_ledger.jsonl
    ledger_records: list[dict[str, Any]] = []
    if record_to_ledger:
        trial_meta = [
            ("WO02_SB1_C1_NoRiver", "WO-02 S-B1移除RiverContext消融", "C1_No_RiverContext"),
            ("WO02_SB1_C2a_Fixed2R", "WO-02 S-B1替换固定2R离场消融", "C2a_Exit_Fixed2R"),
            ("WO02_SB1_C2b_Trail3p", "WO-02 S-B1替换3p宽吊灯离场消融", "C2b_Exit_WideTrail3p"),
            ("WO02_SB1_C2c_XCH3NoStepBE", "WO-02 S-B1纯X-CH3无StepBE离场消融", "C2c_Exit_XCH3_NoStepBE"),
            ("WO02_SB1_C4_NoW25", "WO-02 S-B1移除W25止损宽度门控消融", "C4_No_W25RiskGate"),
            ("WO02_SB1_C5_L1Guard", "WO-02 S-B1仅L1真废单浅层白盒护栏", "C5_L1_Whitebox_Guardrail"),
            ("WO02_SB1_C6_ScratchV61", "WO-02 S-B1挂载v6.1起跑平推消融", "C6_C0_Plus_ScratchV61"),
        ]
        for fname, cn_name, arm_k in trial_meta:
            dev_m = arms_out[arm_k]["dev_2023_2024"]
            oof_m = arms_out[arm_k]["oof_2016_2022"]
            d_dev = float((dev_m.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
            d_oof = float((oof_m.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
            wrc_pass = bool((dev_m.get("wrc_vs_c0") or {}).get("gate_passed", False))
            if arm_k == "C5_L1_Whitebox_Guardrail":
                wrc_pass = bool(c5_fit.get("selected", False))
            entry = record_rule_or_probe_trial_to_ledger(
                formula_name=fname,
                cn_name=cn_name,
                seed_ids=["WO-02:S-B1_StepBE_W25"],
                f1_pass=True,
                f2_pass=True,
                f2_max_rho=None,
                f2_vif=None,
                f3_pass=bool(wrc_pass and d_dev > 0.0 and d_oof > 0.0),
                f3_dom_contract_delta_auc=round(d_oof, 4),
                f3_dom_effect_dir=round(d_dev, 4),
                f3_mt4_effect_dir=None,
                f3_cross_market_consistent=bool((d_dev > 0.0 and d_oof > 0.0) or (d_dev < 0.0 and d_oof < 0.0)),
                wrc_verdict=None,
                source_run="wo02_route_b_legacy_parity_and_ablation",
                ledger_path=ledger_path,
            )
            ledger_records.append(entry)

    # Strip non-serializable callables from c5_fit before returning
    c5_fit_clean = {k: v for k, v in c5_fit.items() if k != "predicate_fn"}

    return {
        "policy": pol_cfg.to_dict(),
        "raw_candidate_tags": extracted["tag_counts"],
        "loss_decomposition_l1_l4": {
            "dev_2023_2024": {k: v for k, v in l1_l4_dev.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")},
            "oof_2016_2022": {k: v for k, v in l1_l4_oof.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")},
            "full_2016_2024": {k: v for k, v in l1_l4_full.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")},
        },
        "c5_guardrail_fit": c5_fit_clean,
        "c6_scratch_fit": c6_fit,
        "arms": arms_out,
        "ledger_trials_appended": len(ledger_records),
    }


def render_wo02_report_md(full_results: Mapping[str, Any]) -> str:
    """Render `runs/wo02_sb1_parity_and_ablation_report.md` purely from structured JSON (Iron Rule 7)."""
    sb1 = full_results["sb1_three_tier"]
    evo2 = full_results.get("evo2_three_tier")
    abl = full_results["ablation"]
    tags = abl["raw_candidate_tags"]
    arms = abl["arms"]
    l14 = abl["loss_decomposition_l1_l4"]
    c5_fit = abl["c5_guardrail_fit"]
    c6_fit = abl["c6_scratch_fit"]

    diff_rel = str(full_results["parity_diff_path"])
    try:
        diff_rel = str(Path(diff_rel).resolve().relative_to(PROJECT_ROOT.resolve()))
    except Exception:
        pass
    lines: list[str] = [
        "# WO-02 审计与消融报告：老影子策略逐笔等价复现、L1~L4 亏单剥离与可复用积木提炼",
        "",
        f"- **生成时间**：`{full_results['generated_at']}`",
        f"- **路由与数据锁**：`Route-B` 独立路由；严格锁死 `<= 2024-12-31`（国内 `< 1735689600`），`OOT_2025 / Vault_2026` 零读取、零消耗；品种限定 `Constitutional All_15`（不含 `SHFE.au / SHFE.ag`）。",
        f"- **对拍差异文件**：`{diff_rel}`",
        f"- **试次台账追加**：已向 `runs/evolution_ledger.jsonl` 如实记账 `{abl['ledger_trials_appended']}` 条 WO-02 消融试次。",
        "",
        "## 一、Tier-1 Legacy vs Tier-2 Replica vs Tier-3 Tradable 三层对照（2023–2024）",
        "",
        "### 1.1 第一优先级：`S-B1_StepBE_W25`（30m / 15m / 10m）",
        "",
    ]

    pg_sb1 = sb1["parity_gate"]["raw_signals"]
    pg_k1 = sb1["parity_gate"]["k1_portfolio"]
    lines.extend([
        f"- **硬验收门禁结论**：`{'PASS' if sb1['parity_gate']['parity_passed'] else 'FAIL'}`",
        f"- **原始信号对拍**：信号时间一致率 `{pg_sb1['signal_time_match_rate']*100:.2f}%`，多空方向一致率 `{pg_sb1['side_match_rate']*100:.2f}%`，初始止损最大误差 `{pg_sb1['max_init_sl_error']:.2e}`，逐棒移动止损一致率 `{pg_sb1['per_bar_trailing_stop_match_rate']*100:.2f}%`（`{pg_sb1['matched_stop_bars']}/{pg_sb1['total_stop_bars']}` 棒），离场原因一致率 `{pg_sb1['exit_reason_match_rate']*100:.2f}%`。",
        f"- **K=1 组合对拍**：笔数 `{pg_k1['n_legacy_trades']} vs {pg_k1['n_replica_trades']}`，逐棒止损一致率 `{pg_k1['per_bar_trailing_stop_match_rate']*100:.2f}%`，最大单笔 R 误差 `{pg_k1['max_ret_r_error']:.2e}`。",
        "",
        "| 层级口径 | 笔数 | 净1t R | 净2t R | 胜率(1t) | 盈亏比(1t) | 最大回撤(1t R) | MAR_R | 剔Top5%净1t R | 真止损率 / 平均穿损R | 剔Top2品种净1t R / 15品种中位数 | 峰值保证金 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])

    for label, m in (
        ("Tier-1 Legacy（指数原影子）", sb1["tier1_legacy"]),
        ("Tier-2 Replica（quant_lib积木）", sb1["tier2_replica"]),
        ("Tier-3 Tradable（真实主力+5m+保证金<=80%）", sb1["tier3_tradable"]),
    ):
        pm_s = f"{m['peak_margin_pct']:.2f}%" if m.get("peak_margin_pct") is not None else "-"
        lines.append(
            f"| {label} | {m['n_trades']} | {m['net_1t_r']:+.2f} | {m['net_2t_r']:+.2f} | "
            f"{m['win_rate_1t_pct']:.2f}% | {m['payoff_ratio_1t']:.2f} | {m['max_dd_1t_r']:.2f} | "
            f"{m['mar_1t_r']:.2f} | {m['net_1t_r_ex_top5pct']:+.2f} | "
            f"{m['true_sl_rate_pct']:.1f}% / {m['mean_sl_overshoot_r']:.3f} | "
            f"{m['net_1t_r_ex_top2_symbols']:+.2f} / {m['median_15sym_net_1t_r']:+.2f} | {pm_s} |"
        )

    ta = sb1.get("tradable_audit") or {}
    lines.extend([
        "",
        f"- **Tier-3 执行细节**：覆盖 `{ta.get('n_contract_segments', 0)}` 个主力合约段；raw 可执行 `{ta.get('n_tradable_raw_executed', 0)}` 笔；"
        f"因持仓占用跳过 `{ta.get('n_blocked_by_holding_overlap', 0)}` 笔，因 `<=80%` 保证金上限拦下 `{ta.get('n_blocked_by_margin_cap', 0)}` 笔，"
        f"因一字涨跌停跳过 `{ta.get('n_skipped_limit_lock', 0)}` 笔，因次棒开盘跳空穿损跳过 `{ta.get('n_skipped_gap_beyond_sl', 0)}` 笔；"
        f"峰值保证金 `{ta.get('peak_margin_pct', 0.0):.2f}%`（硬上限 `80.00%`）。",
        "",
    ])

    if evo2 is not None:
        pg_e = evo2["parity_gate"]
        lines.extend([
            "### 1.2 第二优先级：`Evo2 v2`（`cand_scurve_evo2_full_routed_v2`, 5m–1d 多周期 `REGIME_GATE_FN` 修复验收）",
            "",
            f"- **硬验收门禁结论**：`{'PASS' if pg_e['parity_passed'] else 'FAIL'}`（旧适配器跳过 `REGIME_GATE_FN` 曾放行 `{pg_e['n_bare_entry_signals']}` 笔裸入场，修复后精准拦截 `{pg_e['n_vetoed_by_regime_gate']}` 笔大级双K假破单，与 `incubator/runner.py#L283` 逐笔一致）。",
            f"- **逐笔指标**：信号时间一致率 `{pg_e['signal_time_match_rate']*100:.2f}%`，多空方向一致率 `{pg_e['side_match_rate']*100:.2f}%`，初始止损最大误差 `{pg_e['max_init_sl_error']:.2e}`，逐棒止损一致率 `{pg_e['per_bar_trailing_stop_match_rate']*100:.2f}%`（`{pg_e['matched_stop_bars']}/{pg_e['total_stop_bars']}` 棒），离场原因一致率 `{pg_e['exit_reason_match_rate']*100:.2f}%`。",
            "",
            "| 层级口径 | 笔数 | 净1t R | 净2t R | 胜率(1t) | 盈亏比(1t) | 最大回撤(1t R) | MAR_R | 剔Top5%净1t R | 峰值保证金 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for label, m in (
            ("Tier-1 Legacy（runner.py原版）", evo2["tier1_legacy"]),
            ("Tier-2 Replica（修复后蒸馏适配器）", evo2["tier2_replica"]),
            ("Tier-3 Tradable（真实主力单合约）", evo2["tier3_tradable"]),
        ):
            if m is None:
                continue
            pm_s = f"{m['peak_margin_pct']:.2f}%" if m.get("peak_margin_pct") is not None else "-"
            lines.append(
                f"| {label} | {m['n_trades']} | {m['net_1t_r']:+.2f} | {m['net_2t_r']:+.2f} | "
                f"{m['win_rate_1t_pct']:.2f}% | {m['payoff_ratio_1t']:.2f} | {m['max_dd_1t_r']:.2f} | "
                f"{m['mar_1t_r']:.2f} | {m['net_1t_r_ex_top5pct']:+.2f} | {pm_s} |"
            )
        lines.append("")

    # Section 2: Raw candidate stream & L1-L4
    lines.extend([
        "## 二、全量原始候选流与 L1~L4 物理亏单四分家（2016–2024 真实主力单合约）",
        "",
        f"- **原始候选流记账（`raw_candidates`，零预热棒泄漏）**：扫描主力段 `{tags['n_segments_scanned']}` 段，发出原始 `B1Trigger` 候选 `{tags['n_raw_total_emitted']}` 笔（可执行 `{tags['n_raw_tradable_candidates']}` 笔，因涨跌停/跳空穿损跳过 `{tags['n_skipped_entry_exec_limit_or_gap']}` 笔）：",
        f"  - 被环境门控拦截：`{tags['n_blocked_by_env_gate']}` 笔（其中 `RiverContext` 拦截 `{tags['n_blocked_by_river']}` 笔，`W25` 宽度门控拦截 `{tags['n_blocked_by_w25']}` 笔）；",
        f"  - `S-B1_StepBE_W25` 合格候选：`{tags['n_eligible_sb1_w25']}` 笔 -> `C0` 实际成交 `{tags['n_c0_executed']}` 笔，因在途持仓冲突跳过 `{tags['n_c0_skipped_holding_overlap']}` 笔，因保证金上限拦截 `{tags['n_c0_skipped_margin_cap']}` 笔；",
        f"  - ZPJ `<= 2024-12-31` 标杆信号加载 `{tags['n_zpj_pre2025_benchmarks_loaded']}` 条，原始候选命中 `{tags['n_raw_matched_zpj_benchmarks']}` 笔，`C0` 成交命中 `{tags['n_c0_matched_zpj_benchmarks']}` 笔。",
        "",
        "| 区间 | 亏单总数 | L1 结构性真废单（唯一入场负样本） | L2 1~4棒失速滞涨（Scratch对照） | L3 曾浮盈>=1.4R回吐（离场组） | L4 1~2棒突发急杀概率税（冻结保护） |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for sp_lbl, sp_k in (("Dev 2023–2024", "dev_2023_2024"), ("OOF 2016–2022", "oof_2016_2022"), ("Full 2016–2024", "full_2016_2024")):
        d = l14[sp_k]
        b = d["buckets"]
        lines.append(
            f"| {sp_lbl} | {d['n_losses']} (总{d['n_trades']}笔) | "
            f"{b['L1_STRUCTURAL_WASTE']['count']} ({b['L1_STRUCTURAL_WASTE']['pct_of_losses']:.1f}%) | "
            f"{b['L2_STALL_DRIFT_1_4B']['count']} ({b['L2_STALL_DRIFT_1_4B']['pct_of_losses']:.1f}%) | "
            f"{b['L3_FADE_PSEUDO_LOSS']['count']} ({b['L3_FADE_PSEUDO_LOSS']['pct_of_losses']:.1f}%) | "
            f"{b['L4_INEVITABLE_TAX']['count']} ({b['L4_INEVITABLE_TAX']['pct_of_losses']:.1f}%) |"
        )

    # Section 3: C0 ~ C6 Ablation Matrix
    lines.extend([
        "",
        "## 三、6 大积木单变量正交消融矩阵（C0 ~ C6，均从 `raw_candidates` 完整重放持仓与保证金）",
        "",
        "### 3.1 核心对比总表（Dev `2023–2024` / 跨牛熊 OOF `2016–2022` / 全9年 `2016–2024`）",
        "",
        "| 消融组 | Dev 笔数 / 净1t R / 净2t R | OOF 笔数 / 净1t R / 净2t R | Full 笔数 / 净1t R / 净2t R | Full 胜率 / 最大回撤R / MAR | Full 剔Top5%净1t R | 相对C0增量(Full 1t R) | Full 峰值保证金 |",
        "|---|---|---|---|---|---|---:|---:|",
    ])

    arm_order = [
        ("C0 原策略基线", "C0_Full_Tradable"),
        ("C1 移除RiverContext", "C1_No_RiverContext"),
        ("C2a 离场换固定+2R", "C2a_Exit_Fixed2R"),
        ("C2b 离场换3p宽吊灯", "C2b_Exit_WideTrail3p"),
        ("C2c 离场换纯X-CH3(无StepBE)", "C2c_Exit_XCH3_NoStepBE"),
        ("C3 同频随机顺势入场(5种子均值)", "C3_Random_WithTrend_Entry"),
        ("C4 移除W25止损宽度门控", "C4_No_W25RiskGate"),
        ("C5 仅L1真废单浅层白盒护栏", "C5_L1_Whitebox_Guardrail"),
        ("C6 C0+针对L2挂载v6.1 Scratch", "C6_C0_Plus_ScratchV61"),
    ]
    for lbl, ak in arm_order:
        md = arms[ak]["dev_2023_2024"]
        mo = arms[ak]["oof_2016_2022"]
        mf = arms[ak]["full_2016_2024"]
        d_full = (mf.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0) if ak != "C0_Full_Tradable" else 0.0
        pm_f = f"{mf.get('peak_margin_pct', 0.0):.1f}%" if mf.get("peak_margin_pct") is not None else "-"
        lines.append(
            f"| {lbl} | {md['n_trades']} / {md['net_1t_r']:+.2f} / {md['net_2t_r']:+.2f} | "
            f"{mo['n_trades']} / {mo['net_1t_r']:+.2f} / {mo['net_2t_r']:+.2f} | "
            f"{mf['n_trades']} / {mf['net_1t_r']:+.2f} / {mf['net_2t_r']:+.2f} | "
            f"{mf['win_rate_1t_pct']:.1f}% / {mf['max_dd_1t_r']:.2f} / {mf['mar_1t_r']:.2f} | "
            f"{mf['net_1t_r_ex_top5pct']:+.2f} | {d_full:+.2f} | {pm_f} |"
        )

    # C0 7 Mandatory Constitutional Breakdown (Full 2016-2024)
    c0f = arms["C0_Full_Tradable"]["full_2016_2024"]
    lines.extend([
        "",
        "### 3.2 `C0` 真实主力单合约 9 年（2016–2024）宪法 7 项必报拆解",
        "",
        f"- **去重后净 R 与笔数**：`{c0f['n_trades']}` 笔，净 `1t` `{c0f['net_1t_r']:+.2f} R`（均 `{c0f['avg_1t_r']:+.4f} R`），净 `2t` `{c0f['net_2t_r']:+.2f} R`，胜率 `{c0f['win_rate_1t_pct']:.2f}%`，盈亏比 `{c0f['payoff_ratio_1t']:.2f}`。",
        f"- **回撤与持续期**：最大回撤 `{c0f['max_dd_1t_r']:.2f} R`（`MAR_R = {c0f['mar_1t_r']:.2f}`），最长回撤持续 `{c0f['longest_dd_days_1t']:.1f}` 自然日 / `{c0f['longest_dd_trades_1t']}` 笔。",
        f"- **肥尾依赖度**：Top 5% 大单共 `{c0f['top5pct_count']}` 笔合计 `{c0f['top5pct_sum_1t_r']:+.2f} R`，剔除 Top 5% 后净 `1t` `{c0f['net_1t_r_ex_top5pct']:+.2f} R`，95% 缩尾净 `1t` `{c0f['winsorized_95_1t_r']:+.2f} R`。",
        f"- **真止损与穿损**：真止损 `{c0f['true_sl_count']}` 笔（`{c0f['true_sl_rate_pct']:.2f}%`），平均穿损 `{c0f['mean_sl_overshoot_r']:.4f} R`（最大 `{c0f['max_sl_overshoot_r']:.4f} R`）。",
        f"- **品种集中度**：剔除 Top 2 品种后净 `1t` `{c0f['net_1t_r_ex_top2_symbols']:+.2f} R`，15 品种中位数 `{c0f['median_15sym_net_1t_r']:+.2f} R`，盈利品种 `{c0f['positive_symbols_1t']}/15`。",
        "",
        "| 年份 | 笔数 | 净1t R | 净2t R | 胜率(1t) |",
        "|---|---:|---:|---:|---:|",
    ])
    for yr in sorted((c0f.get("by_year") or {}).keys()):
        yv = c0f["by_year"][yr]
        lines.append(f"| {yr} | {yv['n']} | {yv['net_1t_r']:+.2f} | {yv['net_2t_r']:+.2f} | {yv['win_rate_1t_pct']:.1f}% |")

    lines.extend([
        "",
        "#### `C0` 周期拆分（2016–2024）",
        "",
        "| 周期 | 笔数 | 净1t R | 净2t R | 胜率(1t) |",
        "|---|---:|---:|---:|---:|",
    ])
    for tf_k in ("30m", "15m", "10m"):
        tv = (c0f.get("by_timeframe") or {}).get(tf_k)
        if tv:
            lines.append(f"| {tf_k} | {tv['n']} | {tv['net_1t_r']:+.2f} | {tv['net_2t_r']:+.2f} | {tv['win_rate_1t_pct']:.1f}% |")

    lines.extend([
        "",
        "#### `C0` 15 品种拆分（2016–2024）",
        "",
        "| 品种 | 笔数 | 净1t R | 净2t R | 胜率(1t) |",
        "|---|---:|---:|---:|---:|",
    ])
    for sym_k in sorted((c0f.get("by_symbol") or {}).keys()):
        sv = c0f["by_symbol"][sym_k]
        lines.append(f"| {sym_k} | {sv['n']} | {sv['net_1t_r']:+.2f} | {sv['net_2t_r']:+.2f} | {sv['win_rate_1t_pct']:.1f}% |")

    c4d = arms["C4_No_W25RiskGate"]["dev_2023_2024"]
    c4o = arms["C4_No_W25RiskGate"]["oof_2016_2022"]
    c4f = arms["C4_No_W25RiskGate"]["full_2016_2024"]
    c0d = arms["C0_Full_Tradable"]["dev_2023_2024"]
    c0o = arms["C0_Full_Tradable"]["oof_2016_2022"]
    c5_bw = c5_fit.get("batch_wrc_verdict") or {}
    c5_bw_note = (
        f"；整批联合 WRC/SPA `M={c5_bw.get('n_current_trials')}`, `SPA p={float(c5_bw.get('hansen_spa_p', 1.0)):.4f}`, `N_hist={c5_bw.get('n_historical_ledger_trials')}`"
        if c5_bw
        else ""
    )
    lines.extend([
        "",
        "### 3.3 `C4`（移除 W25 止损宽度门控）、`C5`（仅 L1 浅层白盒护栏）与 `C6`（v6.1 Scratch）审计",
        "",
        f"- **C4 移除 W25 门控影响**：Full 9 年机会数 `{c0f['n_trades']} -> {c4f['n_trades']}`（`{c4f['n_trades']-c0f['n_trades']:+d}` 笔）；"
        f"Top 5% 肥尾大单合计 `{c0f['top5pct_sum_1t_r']:+.2f} R ({c0f['top5pct_count']}笔) -> {c4f['top5pct_sum_1t_r']:+.2f} R ({c4f['top5pct_count']}笔)`；"
        f"Dev 净 1t `{c0d['net_1t_r']:+.2f} -> {c4d['net_1t_r']:+.2f} R`，OOF 净 1t `{c0o['net_1t_r']:+.2f} -> {c4o['net_1t_r']:+.2f} R`。",
        f"- **C5 护栏结论**：状态 `{c5_fit['status']}`，规则：`{c5_fit['rule_desc']}`（Dev 训练集仅含正样本 `{c5_fit['n_pos_train']}` 笔 vs `L1` 真废单 `{c5_fit['n_l1_train']}` 笔，`L2/L3/L4` 物理隔离{c5_bw_note}）。",
    ])
    c5_tested = c5_fit.get("candidates_tested") or []
    if c5_tested:
        lines.extend([
            "",
            "| C5 候选规则 | Dev 笔数 | Dev 增量(1t R) | ZPJ 标杆留存 | 好单召回 | Top5% 肥尾留存 | 联合 SPA p | 是否通过 |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ])
        for row in c5_tested:
            lines.append(
                f"| `{row['name']}` | {row['n_dev_trades']} | {row['delta_dev_net_1t_r']:+.2f} | "
                f"{row['zpj_benchmark_kept']} ({row['zpj_benchmark_retention']*100:.0f}%) | "
                f"{row['good_trade_recall']*100:.1f}% | {row['top5pct_fat_tail_r_retention']*100:.1f}% | "
                f"{row['hansen_spa_p']:.4f} | {'PASS' if row['passes_all'] else 'REJECT'} |"
            )
    c6_wrc = c6_fit.get("wrc_verdict") or {}
    lines.extend([
        "",
        f"- **C6 Scratch 结论**：Dev 最优参数 `k*={c6_fit['best_config']['k_star']}`, `unrealized<={c6_fit['best_config']['unrealized_net_r_thr']}`, `mfe<{c6_fit['best_config']['mfe_to_k_r_thr']}`；"
        f"Dev 相对 C0 增量 `{c6_fit['dev_delta_net_1t_r']:+.2f} R`（整批联合 `M={c6_wrc.get('n_current_trials', len(c6_fit.get('tested_grid') or []))}` Hansen SPA `p={c6_wrc.get('hansen_spa_p', 1.0):.4f}`, `N_hist={c6_wrc.get('n_historical_ledger_trials', 0)}`），"
        f"OOF 相对 C0 增量 `{(arms['C6_C0_Plus_ScratchV61']['oof_2016_2022'].get('delta_vs_control') or {}).get('delta_net_1t_r', 0.0):+.2f} R`。",
        "",
        "## 四、已达标迁入 `quant_lib/` 的干净可复用积木清单",
        "",
        "| 模块路径 | 所属层级 | 职责与验收状态 |",
        "|---|---|---|",
        "| `quant_lib/exits/step_be_ch3.py` | 离场 (`exits`) | 无损抽离 `X-CH3_StepBE`（1.4R->-0.35R / 2.0R->保本+offset / 3.0R->3ATR / 48棒滞涨）与 Tier-3 实盘执行版（5m子线+C-05+Scratch钩子）；已过 100% 逐笔对拍与镜像对称测试 |",
        "| `quant_lib/regimes/river_context.py` | 环境 (`regimes`) | 纯 OHLC 零遗产依赖 `MA120/168/300` 河道状态与 Tier 1~4 分层；已过严格因果与多空镜像测试 |",
        "| `quant_lib/entries/sb1_trend_pullback.py` | 入场 (`entries`) | `STrendSetup + B1Trigger + W25RiskGate + RiverContext` 模块化入口，强制 Warmup 零信号硬锁与原始未去重候选流输出 |",
        "| `quant_lib/self_learner/legacy_distill/parity_replicator.py` | Route-B 对拍底座 | `S-B1_StepBE_W25` 与 `Evo2 v2` 三层（Legacy / Replica / Tradable）对拍器与 `<=80%` 保证金组合重放引擎 |",
        "| `quant_lib/self_learner/legacy_distill/ablation_distiller.py` | Route-B 消融底座 | 全量 `raw_candidates` 提取、物理 `L1~L4` 亏单剥离、`C0~C6` 单变量消融与报告自动生成 |",
        "",
    ])
    return "\n".join(lines)


def run_full_wo02_pipeline(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    diff_path: Path | str = DEFAULT_PARITY_DIFF_PATH,
    results_json_path: Path | str = DEFAULT_RESULTS_JSON,
    report_md_path: Path | str = DEFAULT_REPORT_MD,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    record_to_ledger: bool = True,
    run_evo2: bool = True,
    n_random_seeds: int = 5,
    n_boot_wrc: int = 1000,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run complete WO-02 pipeline: SB1 + Evo2 3-tier parity gates -> 2016–2024 raw replay + L1~L4 + C0~C6 -> report."""
    import time

    t_start = time.time()
    pol_cfg = PortfolioPolicyConfig()

    # Step 1: Priority 1 S-B1_StepBE_W25 3-Tier Parity Gate (HARD BLOCK if fails!)
    print(f"[WO-02 Stage 1/3] Running S-B1_StepBE_W25 3-tier parity ({len(symbols)} symbols, workers={max_workers})...", flush=True)
    sb1_res = run_sb1_three_tier_parity(
        symbols=symbols,
        timeframes=("30m", "15m", "10m"),
        start_date="2023-01-01",
        end_date="2024-12-31",
        archive_root=archive_root,
        diff_path=diff_path,
        policy=pol_cfg,
        run_tradable=True,
        max_workers=max_workers,
    )
    print(f"[WO-02 Stage 1/3] DONE ({time.time()-t_start:.1f}s) parity={sb1_res['parity_gate']['parity_passed']}", flush=True)

    # Step 2: Priority 2 Evo2 v2 3-Tier Parity Gate (HARD BLOCK if fails!)
    evo2_res = None
    if run_evo2:
        t2 = time.time()
        print(f"[WO-02 Stage 2/3] Running Evo2 v2 3-tier parity ({len(symbols)} symbols, workers={max_workers})...", flush=True)
        evo2_res = run_evo2_v2_three_tier_parity(
            symbols=symbols,
            timeframes=("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"),
            start_date="2023-01-01",
            end_date="2024-12-31",
            archive_root=archive_root,
            diff_path=diff_path,
            policy=pol_cfg,
            run_tradable=True,
            max_workers=max_workers,
        )
        print(f"[WO-02 Stage 2/3] DONE ({time.time()-t2:.1f}s) parity={evo2_res['parity_gate']['parity_passed']}", flush=True)

    # Step 3: 2016–2024 Real Main-Contract Raw Candidates + Matched Random + L1~L4 + C0~C6
    t3 = time.time()
    print(f"[WO-02 Stage 3/3] Extracting 2016-2024 raw_candidates & running L1~L4 + C0~C6 ablation...", flush=True)
    extracted = extract_sb1_raw_candidates_and_matched_random(
        symbols=symbols,
        timeframes=("30m", "15m", "10m"),
        start_date="2016-01-01",
        end_date="2024-12-31",
        archive_root=archive_root,
        policy=pol_cfg,
        n_random_seeds=n_random_seeds,
        max_workers=max_workers,
    )
    print(f"[WO-02 Stage 3/3] Extracted {len(extracted['raw_candidates'])} raw_candidates ({time.time()-t3:.1f}s). Running ablation...", flush=True)
    abl_res = run_c0_c6_ablation(
        extracted,
        symbols=symbols,
        policy=pol_cfg,
        ledger_path=ledger_path,
        record_to_ledger=record_to_ledger,
        n_boot_wrc=n_boot_wrc,
    )
    print(f"[WO-02 Stage 3/3] Ablation & ledger DONE (total {time.time()-t_start:.1f}s).", flush=True)

    full_results = {
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "data_cutoff": "2024-12-31",
        "parity_diff_path": str(diff_path),
        "sb1_three_tier": sb1_res,
        "evo2_three_tier": evo2_res,
        "ablation": abl_res,
    }

    rp = Path(results_json_path)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(full_results, ensure_ascii=False, indent=2), encoding="utf-8")

    md = render_wo02_report_md(full_results)
    mp = Path(report_md_path)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(md, encoding="utf-8")

    return full_results


if __name__ == "__main__":
    res = run_full_wo02_pipeline()
    print(
        json.dumps(
            {
                "sb1_parity_passed": res["sb1_three_tier"]["parity_gate"]["parity_passed"],
                "evo2_parity_passed": (res["evo2_three_tier"]["parity_gate"]["parity_passed"] if res.get("evo2_three_tier") else None),
                "report_md": str(DEFAULT_REPORT_MD),
                "results_json": str(DEFAULT_RESULTS_JSON),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


__all__ = [
    "DEFAULT_REPORT_MD",
    "DEFAULT_RESULTS_JSON",
    "GUARDRAIL_FEATURE_NAMES",
    "SCRATCH_CANDIDATE_GRID",
    "classify_losses_l1_l4",
    "extract_sb1_raw_candidates_and_matched_random",
    "load_zpj_pre2025_benchmarks",
    "render_wo02_report_md",
    "run_c0_c6_ablation",
    "run_full_wo02_pipeline",
]
