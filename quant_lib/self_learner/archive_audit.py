"""Read-only `tq-pro-archive` downstream validation audits (v5.8.5):

1. `run_contract_execution_audit`:
   Replays a frozen `FrozenStepABundle` across real specific main-month contracts in
   `raw_tq/futures_contracts/<SYM>/<CONTRACT>/` guided by `manifests/cont_quotes/<SYM>.json`.
   - Zero cross-contract price stitching: each main residency `[dom_start, dom_end]` runs
     strictly inside its own contract prices (entering only inside `[dom_start, dom_end]` and
     settling naturally inside the same contract's 15-day post-main buffer).
   - For timeframes in `SESSION_BAR_TFS`, synthesizes isomorphic equal-trading-minute bars
     from the contract's own `1m.parquet` (falling back to contract `<tf>.parquet` only if an
     early contract lacks `1m.parquet`).
   - When a contract's own pre-main history has `< 650` bars (e.g. `60m / 120m / 240m`),
     backfills ONLY the missing read-only warmup prefix (`eval_window_mask = False`) from
     `KQ.i@` strictly prior to the contract's first bar (`idx_close_ts <= contract_open_ts[0]`),
     multiplicatively ratio-anchored at `contract.open[0]` so log-space MAs are continuous with
     zero look-ahead and zero alteration of real contract prices.

2. `run_etf_t1_long_transfer_probe`:
   Zero-shot cross-asset probe applying ONLY `signal == +1` (long) predictions of a frozen
   futures bundle to the 6 flagship broad A-share ETFs (`raw_tq/broad_etfs/<ETF>/adj_B/`),
   enforcing strict China A-share `T+1` lock (entries on calendar day `T` CANNOT exit until
   first bar of trading day `T+1`), with `0.001` RMB tick slippage mapped through same-bar
   unadjusted `adj_None` close prices plus bilateral ETF commission.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from e08_backtest.core_v1.timeline import TF_SECONDS, epoch_shanghai_wall_clock

from .data_guard import (
    ARCHIVE_BROAD_ETFS_6,
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    InstrumentCostSpec,
    OHLCVSeries,
    _parse_domestic_cutoff_close_ts,
    aggregate_1m_df_to_session_bars,
    aggregate_intraday_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    compute_decision_cost_1t_sigma,
    get_or_build_cost_spec,
    load_cost_specs,
    load_tq_archive_series,
    normalize_code,
    slice_ohlc_series_to_close_cutoff,
)
from .exit_learner import (
    NoOpStopRatchet,
    Phase2TradeSimulation,
    PrecomputedEntryEpisode,
    build_precomputed_entry_episode,
    evaluate_policy_on_episodes,
    filter_causal_non_overlapping_episodes,
    normalize_underlying_symbol,
    simulate_dynamic_ratchet_trade,
)
from .features import compute_feature_frame
from .labels import MAX_HORIZON, compute_barrier_outcomes, deduplicate_event_clusters, select_first_trigger_mask
from .models import apply_symmetric_double_gate


def _wilson_ci_95(k_wins: int, n_tot: int) -> tuple[float, float]:
    if n_tot <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = float(k_wins) / float(n_tot)
    z2 = z * z
    denom = 1.0 + z2 / float(n_tot)
    center = (p + z2 / (2.0 * float(n_tot))) / denom
    half = (z * float(np.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n_tot))) / float(n_tot)))) / denom
    return max(0.0, center - half), min(1.0, center + half)

_WARMUP_TARGET_BARS: int = 650


def _tf_to_minutes(tf: str) -> int:
    if tf.endswith("m") and tf[:-1].isdigit():
        return int(tf[:-1])
    raise ValueError(f"Expected minute timeframe for session_bar synthesis, got '{tf}'")


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(epoch_shanghai_wall_clock(f"{d.isoformat()} 00:00:00"))


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(epoch_shanghai_wall_clock(f"{d.isoformat()} 00:00:00"))


def load_cont_quote_segments(
    archive_root: Path | str,
    symbol: str,
    *,
    start_date: str = "2016-01-01",
    end_date: str = "2024-12-31",
) -> list[tuple[str, str, str]]:
    """Return contiguous `(contract_code, dom_start_date, dom_end_date)` segments overlapping `[start_date, end_date]`."""
    root = Path(archive_root)
    dir_name = archive_symbol_dir_name(symbol)
    jf = root / "manifests" / "cont_quotes" / f"{dir_name}.json"
    if not jf.is_file():
        raise FileNotFoundError(f"cont_quotes manifest not found: {jf}")
    rows = json.loads(jf.read_text(encoding="utf-8"))
    if not rows:
        return []
    val_key = next((k for k in rows[0].keys() if k != "date"), None)
    if val_key is None:
        return []
    segs: list[list[str]] = []
    for r in rows:
        ds = str(r["date"])[:10]
        if ds < start_date or ds > end_date:
            continue
        c_code = str(r.get(val_key) or "").strip()
        if not c_code:
            continue
        if not segs or segs[-1][0] != c_code:
            segs.append([c_code, ds, ds])
        else:
            segs[-1][2] = ds
    return [(a, b, c) for a, b, c in segs]


def resolve_contract_dir(
    contracts_sym_root: Path,
    contract_code: str,
    seg_start_date: str,
    seg_end_date: str,
) -> Path | None:
    """Resolve contract directory supporting both plain names (`SHFE_rb2405`) and CZCE year-suffixed (`CZCE_OI605__2016`)."""
    base = contract_code.replace(".", "_")
    direct = contracts_sym_root / base
    if direct.is_dir():
        return direct
    cands = sorted(p for p in contracts_sym_root.glob(f"{base}__*") if p.is_dir())
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    # Match by `_done.json` dom/win range overlap first, then closest year suffix
    best: Path | None = None
    best_dist = 10**9
    target_year = int(seg_start_date[:4])
    for cand in cands:
        done_p = cand / "_done.json"
        if done_p.is_file():
            try:
                meta = json.loads(done_p.read_text(encoding="utf-8"))
                w0 = str(meta.get("win_start") or meta.get("dom_start") or "")[:10]
                w1 = str(meta.get("win_end") or meta.get("dom_end") or "")[:10]
                if w0 and w1 and not (seg_end_date < w0 or seg_start_date > w1):
                    return cand
            except (ValueError, OSError):
                pass
        suf = cand.name.split("__")[-1]
        if suf.isdigit():
            dist = abs(int(suf) - target_year)
            if dist < best_dist:
                best_dist = dist
                best = cand
    return best or cands[0]


def _load_contract_bar_arrays(
    contract_dir: Path,
    timeframe: str,
    code: str,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray, np.ndarray, np.ndarray, np.ndarray, str]:
    """Load `(open_ts, close_ts_or_None, o, h, l, c, synthesis_source)` in Shanghai wall-clock seconds.

    `synthesis_source` is `"1m"` (synthesized from 1m), `"5m"` (synthesized from 5m), or `""` (raw `<tf>.parquet`).
    Note `"1m"` and `"5m"` are truthy while `""` is falsy, keeping `if used_sb:` 100% backward-compatible.
    """
    use_session = timeframe in SESSION_BAR_TFS
    if use_session:
        tf_min = _tf_to_minutes(timeframe)
        f_1m = contract_dir / "1m.parquet"
        if f_1m.is_file():
            df_1m = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
            if not df_1m.empty:
                agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                if not agg.empty:
                    o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg["open"].to_numpy(dtype=np.float64),
                        agg["high"].to_numpy(dtype=np.float64),
                        agg["low"].to_numpy(dtype=np.float64),
                        agg["close"].to_numpy(dtype=np.float64),
                        "1m",
                    )
        f_5m = contract_dir / "5m.parquet"
        if (tf_min > 5) and (tf_min % 5 == 0) and f_5m.is_file():
            df_5m = pd.read_parquet(f_5m, columns=["datetime", "open", "high", "low", "close"])
            if not df_5m.empty:
                agg5 = aggregate_intraday_df_to_session_bars(df_5m, tf_min, sub_minutes=5)
                if not agg5.empty:
                    o_ts = agg5["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg5["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg5["open"].to_numpy(dtype=np.float64),
                        agg5["high"].to_numpy(dtype=np.float64),
                        agg5["low"].to_numpy(dtype=np.float64),
                        agg5["close"].to_numpy(dtype=np.float64),
                        "5m",
                    )
        f_15m = contract_dir / "15m.parquet"
        if (tf_min >= 15) and (tf_min % 15 == 0) and f_15m.is_file():
            df_15m = pd.read_parquet(f_15m, columns=["datetime", "open", "high", "low", "close"])
            if not df_15m.empty:
                agg15 = aggregate_intraday_df_to_session_bars(df_15m, tf_min, sub_minutes=15)
                if not agg15.empty:
                    o_ts = agg15["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg15["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg15["open"].to_numpy(dtype=np.float64),
                        agg15["high"].to_numpy(dtype=np.float64),
                        agg15["low"].to_numpy(dtype=np.float64),
                        agg15["close"].to_numpy(dtype=np.float64),
                        "15m",
                    )

    f_tf = contract_dir / f"{timeframe}.parquet"
    if not f_tf.is_file():
        raise FileNotFoundError(f"Contract parquet missing for {contract_dir.name} {timeframe}")
    df = pd.read_parquet(f_tf, columns=["datetime", "open", "high", "low", "close"])
    if df.empty:
        raise ValueError(f"Empty contract parquet: {f_tf}")
    dt_v = df["datetime"].to_numpy(dtype=np.int64)
    o_ts = (dt_v // 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else dt_v) + SHANGHAI_UTC_OFFSET_SEC
    order = np.argsort(o_ts, kind="mergesort")
    o_ts = o_ts[order]
    o = df["open"].to_numpy(dtype=np.float64)[order]
    h = df["high"].to_numpy(dtype=np.float64)[order]
    l = df["low"].to_numpy(dtype=np.float64)[order]
    c = df["close"].to_numpy(dtype=np.float64)[order]
    if o_ts.size > 1:
        keep_u = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, o, h, l, c = o_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]
    return o_ts, None, o, h, l, c, ""


def _prepend_ratio_anchored_index_warmup(
    contract_ser: OHLCVSeries,
    index_ser: OHLCVSeries | None,
    *,
    target_pre_bars: int = _WARMUP_TARGET_BARS,
) -> tuple[OHLCVSeries, int]:
    """If contract has fewer than `target_pre_bars` pre-main warmup bars, prepend ratio-scaled
    `KQ.i@` bars strictly BEFORE `contract_ser.open_ts[0]` (`idx.close_ts <= contract.open_ts[0]`)
    with `eval_window_mask = False` so `MA600` warms cleanly without altering real contract prices."""
    ew = np.asarray(contract_ser.eval_window_mask, dtype=bool)
    ev_pos = np.where(ew)[0]
    if ev_pos.size == 0:
        return contract_ser, 0
    own_pre = int(ev_pos[0])
    need = int(target_pre_bars) - own_pre
    if need <= 0 or index_ser is None:
        return contract_ser, 0

    first_c_open = int(contract_ser.open_ts[0])
    pre_idx = np.where(index_ser.close_ts <= first_c_open)[0]
    if pre_idx.size == 0:
        return contract_ser, 0
    pre_idx = pre_idx[-need:]
    anchor_idx_c = float(index_ser.close[int(pre_idx[-1])])
    if not np.isfinite(anchor_idx_c) or anchor_idx_c <= 0.0:
        return contract_ser, 0
    ratio = float(contract_ser.open[0]) / anchor_idx_c

    o_ts = np.concatenate([index_ser.open_ts[pre_idx], contract_ser.open_ts])
    c_ts = np.concatenate([index_ser.close_ts[pre_idx], contract_ser.close_ts])
    o_p = np.concatenate([index_ser.open[pre_idx] * ratio, contract_ser.open])
    h_p = np.concatenate([index_ser.high[pre_idx] * ratio, contract_ser.high])
    l_p = np.concatenate([index_ser.low[pre_idx] * ratio, contract_ser.low])
    c_p = np.concatenate([index_ser.close[pre_idx] * ratio, contract_ser.close])
    ew_new = np.concatenate([np.zeros(pre_idx.size, dtype=bool), ew])

    merged = build_ohlc_series_from_arrays(
        symbol=contract_ser.symbol,
        timeframe=contract_ser.timeframe,
        open_ts=o_ts,
        open_p=o_p,
        high_p=h_p,
        low_p=l_p,
        close_p=c_p,
        cost_spec=contract_ser.cost_spec,
        close_ts=c_ts,
        is_24x7=False,
        has_price_limits=True,
        eval_window_mask=ew_new,
    )
    return merged, int(pre_idx.size)


def _summarize_trade_events(
    events: list[dict[str, Any]],
    *,
    cluster_window_sec: int,
) -> dict[str, Any]:
    """Compute cluster-equal-weighted primary metrics & per-symbol / per-year breakdown."""
    matured = [e for e in events if e.get("matured", True)]
    if not matured:
        return {
            "n_events": len(events),
            "n_matured": 0,
            "n_clusters": 0,
            "cluster_net_win_rate_1t": 0.0,
            "cluster_win_rate_ci95": [0.0, 0.0],
            "cluster_expectancy_net_1t_sigma": 0.0,
            "cluster_expectancy_net_2t_sigma": 0.0,
            "cluster_ex_top5pct_expectancy_1t_sigma": None,
            "event_expectancy_net_1t_sigma": 0.0,
            "event_net_win_rate_1t": 0.0,
            "by_symbol": {},
            "by_year": {},
        }
    ts_arr = np.array([int(e["decision_close_ts"]) for e in matured], dtype=np.int64)
    dir_arr = np.array([int(e["direction"]) for e in matured], dtype=np.int8)
    r1_arr = np.array([float(e["net_1t"]) for e in matured], dtype=np.float64)
    r2_arr = np.array([float(e["net_2t"]) for e in matured], dtype=np.float64)
    cids = deduplicate_event_clusters(ts_arr, dir_arr, cluster_window_sec=int(cluster_window_sec))
    u_cids = np.unique(cids)
    cl_r1 = np.array([float(np.mean(r1_arr[cids == cid])) for cid in u_cids], dtype=np.float64)
    cl_r2 = np.array([float(np.mean(r2_arr[cids == cid])) for cid in u_cids], dtype=np.float64)
    n_cl = int(u_cids.size)
    cl_wins = int(np.sum(cl_r1 > 0.0))
    cl_wr = float(cl_wins / n_cl) if n_cl > 0 else 0.0
    ci_lo, ci_hi = _wilson_ci_95(cl_wins, n_cl)

    ex_top5: float | None = None
    if n_cl >= 5:
        k_drop = max(1, int(np.ceil(0.05 * n_cl)))
        if n_cl > k_drop:
            s_r1 = np.sort(cl_r1)
            ex_top5 = float(np.mean(s_r1[:-k_drop]))

    by_sym: dict[str, dict[str, Any]] = {}
    for sym in sorted({str(e["symbol"]) for e in matured}):
        sub = [float(e["net_1t"]) for e in matured if str(e["symbol"]) == sym]
        a = np.asarray(sub, dtype=np.float64)
        by_sym[sym] = {
            "n_matured": int(a.size),
            "win_rate_1t": float(np.mean(a > 0.0)),
            "expectancy_net_1t_sigma": float(np.mean(a)),
        }

    by_year: dict[str, dict[str, Any]] = {}
    for e in matured:
        yy = str(dt.datetime.fromtimestamp(int(e["decision_close_ts"]), tz=dt.timezone.utc).year)
        by_year.setdefault(yy, []).append(float(e["net_1t"]))
    by_year_out = {
        yy: {
            "n_matured": len(vals),
            "win_rate_1t": float(np.mean(np.asarray(vals) > 0.0)),
            "expectancy_net_1t_sigma": float(np.mean(vals)),
        }
        for yy, vals in sorted(by_year.items())
    }

    return {
        "n_events": len(events),
        "n_matured": len(matured),
        "n_clusters": n_cl,
        "cluster_net_win_rate_1t": cl_wr,
        "cluster_win_rate_ci95": [float(ci_lo), float(ci_hi)],
        "cluster_expectancy_net_1t_sigma": float(np.mean(cl_r1)),
        "cluster_expectancy_net_2t_sigma": float(np.mean(cl_r2)),
        "cluster_ex_top5pct_expectancy_1t_sigma": ex_top5,
        "event_expectancy_net_1t_sigma": float(np.mean(r1_arr)),
        "event_net_win_rate_1t": float(np.mean(r1_arr > 0.0)),
        "by_symbol": by_sym,
        "by_year": by_year_out,
    }


def run_contract_execution_audit(
    bundle: Any,
    archive_root: Path | str,
    *,
    symbols: Sequence[str] | None = None,
    eval_start_date: str = "2016-01-01",
    eval_end_date: str = "2024-12-31",
    data_cutoff: str | None = None,
    allow_2025_2026: bool = False,
    index_reference_cluster_exp_1t: float | None = None,
    index_reference_cluster_wr_1t: float | None = None,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
    use_oof_fold_bundles: bool = False,
    phase2_exit_policy: Any | None = None,
    phase2_exit_policy_by_year: Mapping[int, Any] | None = None,
    return_phase2_simulations: bool = False,
    extra_phase2_policy_arms: Mapping[str, Any] | None = None,
    return_precomputed_episodes: bool = False,
    enforce_causal_non_overlap: bool = True,
) -> dict[str, Any]:
    """Zero-stitching real specific-contract replay gate (`Contract_Execution_Audit`, v5.8.6).

    When `use_oof_fold_bundles=True`, scores every contract bar strictly using the out-of-sample
    walk-forward fold bundle whose validation window `[val_start_ts, val_end_ts)` covers that bar
    (enforcing `fold_bundle.max_train_close_ts < bar.close_ts`), skipping initial train-only years
    so specific-contract retention is 100% out-of-sample (zero in-sample weight inflation).

    Hard gates (Split v2 master plan):
    - `cluster_expectancy_retention >= 0.75` vs index reference (when reference > 0)
    - `cluster_win_rate_decay <= 0.03` vs index reference
    """
    root = Path(archive_root)
    if (not allow_2025_2026) and str(eval_end_date)[:10] > "2024-12-31":
        raise DataBoundaryViolation(
            f"Contract execution audit eval_end_date={eval_end_date} touches >=2025 vault; "
            "pass allow_2025_2026=True explicitly only for authorized OOT exam."
        )

    oof_windows: list[dict[str, Any]] | None = None
    if use_oof_fold_bundles:
        raw_win = getattr(bundle, "oof_fold_windows", None)
        if raw_win:
            oof_windows = sorted(list(raw_win), key=lambda w: int(w["val_start_ts"]))
        else:
            raw_by_y = getattr(bundle, "oof_fold_bundles", None)
            if raw_by_y:
                oof_windows = []
                for vy in sorted(int(k) for k in raw_by_y.keys()):
                    fb = raw_by_y[vy] if vy in raw_by_y else raw_by_y[str(vy)]
                    oof_windows.append(
                        {
                            "fold_id": vy,
                            "val_year": vy,
                            "val_start_ts": int(epoch_shanghai_wall_clock(f"{vy}-01-01 00:00:00")),
                            "val_end_ts": int(epoch_shanghai_wall_clock(f"{vy + 1}-01-01 00:00:00")),
                            "train_end_ts": int(getattr(fb, "max_train_close_ts", 0)),
                            "bundle": fb,
                        }
                    )
        if not oof_windows:
            raise DataBoundaryViolation(
                "use_oof_fold_bundles=True requested, but FrozenStepABundle has no oof_fold_windows/oof_fold_bundles!"
            )

    cutoff_ts: int | None = None
    if data_cutoff and str(data_cutoff).strip():
        cutoff_ts = _parse_domestic_cutoff_close_ts(data_cutoff)
    if not allow_2025_2026:
        cutoff_ts = DESIGN_2025_START_TS if cutoff_ts is None else min(cutoff_ts, DESIGN_2025_START_TS)

    specs = cost_specs if cost_specs is not None else load_cost_specs()
    target_codes = sorted({normalize_code(c) for c in (symbols if symbols is not None else bundle.codes)})
    tf = str(bundle.timeframe)
    eval_h = int(bundle.eval_horizon)
    sub_tf = "5m" if tf in ("240m", "120m", "60m", "30m") else ("1m" if tf in ("15m", "10m") else None)

    events_primary: list[dict[str, Any]] = []
    phase2_sims: list[Phase2TradeSimulation] = []
    contract_episodes: list[PrecomputedEntryEpisode] = []
    extra_p2_sims: dict[str, list[Phase2TradeSimulation]] = (
        {str(k): [] for k in extra_phase2_policy_arms.keys()} if extra_phase2_policy_arms else {}
    )
    use_p2_sim = bool(
        phase2_exit_policy is not None
        or phase2_exit_policy_by_year is not None
        or return_phase2_simulations
        or return_precomputed_episodes
        or bool(extra_phase2_policy_arms)
    )
    seg_stats = {
        "total_segments": 0,
        "evaluated_segments": 0,
        "missing_contract_dirs": 0,
        "session_synthesized_segments": 0,
        "session_1m_synthesized_segments": 0,
        "session_5m_synthesized_segments": 0,
        "session_15m_synthesized_segments": 0,
        "fallback_raw_segments": 0,
        "segments_with_index_warmup_backfill": 0,
        "total_index_backfill_bars": 0,
    }
    oof_audit_stats = {
        "evaluation_mode": "strict_oof_fold_bundles" if use_oof_fold_bundles else "single_frozen_bundle",
        "n_oof_folds_available": len(oof_windows) if oof_windows is not None else 0,
        "oof_bars_scored": 0,
        "oof_bars_skipped_outside_val_folds": 0,
        "oof_bars_by_fold": {},
    }
    by_sym_audit: dict[str, dict[str, Any]] = {}

    for code in target_codes:
        dir_name = archive_symbol_dir_name(code)
        c_sym_root = root / "raw_tq" / "futures_contracts" / dir_name
        spec = get_or_build_cost_spec(code, cost_specs=specs)
        segs = load_cont_quote_segments(root, code, start_date=eval_start_date, end_date=eval_end_date)

        # Load index series strictly up to `eval_end_date` WITH read-only warmup prefix for pre-listing backfill ONLY
        idx_ser: OHLCVSeries | None = None
        try:
            end_y = min(2025, int(eval_end_date[:4]))
            idx_ser = load_tq_archive_series(
                root,
                code,
                tf,
                allow_2026=bool(allow_2025_2026 and int(eval_end_date[:4]) >= 2026),
                frozen_manifest_sha="contract_audit_backfill" if allow_2025_2026 else None,
                data_cutoff=data_cutoff,
                cost_specs=specs,
                warmup_bars=700,
                train_start_year=2015,
                eval_end_year=end_y,
                allow_pre2025_train=True,
            )
        except (FileNotFoundError, DataBoundaryViolation):
            idx_ser = None

        sym_segs_ok = 0
        sym_trades = 0
        for contract_code, d0, d1 in segs:
            seg_stats["total_segments"] += 1
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                seg_stats["missing_contract_dirs"] += 1
                continue
            try:
                o_ts, c_ts, o, h, l, c, used_sb = _load_contract_bar_arrays(cdir, tf, code)
            except (FileNotFoundError, ValueError):
                seg_stats["missing_contract_dirs"] += 1
                continue

            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = _parse_date_wall_end_excl(d1)
            if cutoff_ts is not None:
                seg_end_ts = min(seg_end_ts, cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            ser_c = build_ohlc_series_from_arrays(
                symbol=contract_code,
                timeframe=tf,
                open_ts=o_ts,
                open_p=o,
                high_p=h,
                low_p=l,
                close_p=c,
                cost_spec=spec,
                close_ts=c_ts,
                is_24x7=False,
                has_price_limits=True,
            )
            if cutoff_ts is not None:
                try:
                    ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
                except DataBoundaryViolation:
                    continue

            ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
            if not bool(np.any(ew_seg)):
                continue
            ser_c = OHLCVSeries(
                symbol=ser_c.symbol,
                code=code,
                timeframe=ser_c.timeframe,
                tf_seconds=ser_c.tf_seconds,
                open_ts=ser_c.open_ts,
                close_ts=ser_c.close_ts,
                open=ser_c.open,
                high=ser_c.high,
                low=ser_c.low,
                close=ser_c.close,
                is_limit_lock=ser_c.is_limit_lock,
                cost_spec=ser_c.cost_spec,
                limit_lock_dir=ser_c.limit_lock_dir,
                eval_window_mask=ew_seg,
            )
            ser_c, n_bf = _prepend_ratio_anchored_index_warmup(ser_c, idx_ser, target_pre_bars=_WARMUP_TARGET_BARS)
            if used_sb:
                seg_stats["session_synthesized_segments"] += 1
                if used_sb == "1m":
                    seg_stats["session_1m_synthesized_segments"] += 1
                elif used_sb == "5m":
                    seg_stats["session_5m_synthesized_segments"] += 1
                elif used_sb == "15m":
                    seg_stats["session_15m_synthesized_segments"] += 1
            else:
                seg_stats["fallback_raw_segments"] += 1
            if n_bf > 0:
                seg_stats["segments_with_index_warmup_backfill"] += 1
                seg_stats["total_index_backfill_bars"] += n_bf

            sub_ser: OHLCVSeries | None = None
            sub_candidates = [sub_tf] if sub_tf is not None else []
            if sub_tf == "5m" and tf in ("240m", "120m", "60m", "30m"):
                sub_candidates = ["5m", "15m"]
            for stf_try in sub_candidates:
                if (cdir / f"{stf_try}.parquet").is_file():
                    try:
                        so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, stf_try, code)
                        sub_ser = build_ohlc_series_from_arrays(
                            symbol=contract_code,
                            timeframe=stf_try,
                            open_ts=so_ts,
                            open_p=so_p,
                            high_p=sh_p,
                            low_p=sl_p,
                            close_p=sc_p,
                            cost_spec=spec,
                            close_ts=sc_ts,
                            is_24x7=False,
                            has_price_limits=True,
                        )
                        if cutoff_ts is not None:
                            sub_ser = slice_ohlc_series_to_close_cutoff(sub_ser, cutoff_ts)
                        break
                    except (FileNotFoundError, ValueError, DataBoundaryViolation):
                        sub_ser = None

            ff = compute_feature_frame(ser_c, include_families=bundle.include_families)
            if tuple(ff.names) != tuple(bundle.ref_feature_names):
                raise DataBoundaryViolation("Contract audit feature schema mismatch against frozen bundle!")
            lo = compute_barrier_outcomes(
                ser_c,
                ff.robust_vol_log,
                direction=1,
                barrier=bundle.barrier,
                max_horizon=MAX_HORIZON,
                horizons=bundle.horizons,
                entry_mode=bundle.entry_mode,
                sub_series=sub_ser,
            )
            so = compute_barrier_outcomes(
                ser_c,
                ff.robust_vol_log,
                direction=-1,
                barrier=bundle.barrier,
                max_horizon=MAX_HORIZON,
                horizons=bundle.horizons,
                entry_mode=bundle.entry_mode,
                sub_series=sub_ser,
            )

            ew_m = np.asarray(ser_c.eval_window_mask, dtype=bool)
            elig = ew_m & ff.valid_mask & np.isfinite(ff.robust_vol_log) & (ff.robust_vol_log > 1e-10)
            if bundle.entry_mode == "signal_close":
                elig = elig & (~ser_c.is_limit_lock)
            if not bool(np.any(elig)):
                continue

            idx_e = np.where(elig)[0]
            c1_all = compute_decision_cost_1t_sigma(ser_c, ff.robust_vol_log, slippage_ticks=1.0)
            raw_sig = np.zeros(ser_c.n, dtype=np.int8)
            bar_edge_score = np.zeros(ser_c.n, dtype=np.float64)
            bar_fold_year = np.zeros(ser_c.n, dtype=np.int32)
            if oof_windows is not None:
                bar_c_ts_e = ser_c.close_ts[idx_e]
                matched_any = np.zeros(idx_e.size, dtype=bool)
                for fw in oof_windows:
                    v0 = int(fw["val_start_ts"])
                    v1 = int(fw["val_end_ts"])
                    in_f = (bar_c_ts_e >= v0) & (bar_c_ts_e < v1)
                    if not bool(np.any(in_f)):
                        continue
                    matched_any |= in_f
                    fb = fw["bundle"]
                    max_tr = int(getattr(fb, "max_train_close_ts", 0))
                    sub_idx = idx_e[in_f]
                    if max_tr > 0 and int(np.min(ser_c.close_ts[sub_idx])) <= max_tr:
                        raise DataBoundaryViolation(
                            f"OOF contract audit leakage detected: fold max_train_close_ts={max_tr} "
                            f">= min contract bar close_ts={int(np.min(ser_c.close_ts[sub_idx]))}!"
                        )
                    X_f = fb.preprocessor.transform(ff.values[sub_idx])
                    X_f_ref = X_f * fb.preprocessor.keep_parity.astype(np.float64)
                    c1_f = c1_all[sub_idx]
                    ga_l, _, ga_s, _ = fb.track_a_model.predict_mirrored_net_edge(
                        X_f,
                        X_f_ref,
                        horizon=eval_h,
                        tp_mult=fb.barrier.tp_mult,
                        sl_mult=fb.barrier.sl_mult,
                        cost_long=c1_f,
                        cost_short=c1_f,
                    )
                    dec_f = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=fb.tau_abs_a, tau_diff=fb.tau_diff_a)
                    raw_sig[sub_idx] = dec_f.signal
                    bar_edge_score[sub_idx] = np.abs(ga_l - ga_s)
                    vy_int = int(fw["val_year"]) if fw.get("val_year") is not None else 0
                    bar_fold_year[sub_idx] = vy_int
                    fkey = str(fw.get("val_year") if fw.get("val_year") is not None else f"fold_{fw.get('fold_id')}")
                    oof_audit_stats["oof_bars_scored"] += int(sub_idx.size)
                    oof_audit_stats["oof_bars_by_fold"][fkey] = oof_audit_stats["oof_bars_by_fold"].get(fkey, 0) + int(sub_idx.size)
                oof_audit_stats["oof_bars_skipped_outside_val_folds"] += int(np.sum(~matched_any))
                if not bool(np.any(matched_any)):
                    continue
            else:
                X_e = bundle.preprocessor.transform(ff.values[idx_e])
                X_e_ref = X_e * bundle.preprocessor.keep_parity.astype(np.float64)
                c1_e = c1_all[idx_e]
                ga_l, _, ga_s, _ = bundle.track_a_model.predict_mirrored_net_edge(
                    X_e,
                    X_e_ref,
                    horizon=eval_h,
                    tp_mult=bundle.barrier.tp_mult,
                    sl_mult=bundle.barrier.sl_mult,
                    cost_long=c1_e,
                    cost_short=c1_e,
                )
                sig_e = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=bundle.tau_abs_a, tau_diff=bundle.tau_diff_a).signal
                raw_sig[idx_e] = sig_e
                bar_edge_score[idx_e] = np.abs(ga_l - ga_s)

            exec_sig = np.zeros(ser_c.n, dtype=np.int8)
            long_ok = (raw_sig == 1) & lo.order_filled & lo.fillable_by_h[eval_h]
            short_ok = (raw_sig == -1) & so.order_filled & so.fillable_by_h[eval_h]
            exec_sig[long_ok] = 1
            exec_sig[short_ok] = -1
            hb_eff = np.where(exec_sig == 1, lo.hold_bars_by_h[eval_h], so.hold_bars_by_h[eval_h])
            ft_mask = select_first_trigger_mask(exec_sig, hb_eff)

            seg_stats["evaluated_segments"] += 1
            sym_segs_ok += 1
            for i_bar in np.where(ft_mask)[0].tolist():
                d_val = int(exec_sig[i_bar])
                tbl = lo if d_val == 1 else so
                matured = bool(tbl.outcome_matured_by_h[eval_h][i_bar])
                r1_base = float(tbl.net_ret_1t_by_h[eval_h][i_bar])
                r2_base = float(tbl.net_ret_2t_by_h[eval_h][i_bar])
                if not np.isfinite(r1_base):
                    continue
                if use_p2_sim:
                    vy_b = int(bar_fold_year[i_bar]) if int(bar_fold_year[i_bar]) > 0 else None
                    # If contract segment's post-main archive window ends BEFORE global cutoff, settle at post-main rollover close!
                    is_contract_roll_eof = bool(cutoff_ts is not None and int(ser_c.close_ts[-1]) < int(cutoff_ts) - 86400)
                    ep_c = build_precomputed_entry_episode(
                        ser_c,
                        i_bar,
                        d_val,
                        float(ff.robust_vol_log[i_bar]),
                        barrier=bundle.barrier,
                        eval_horizon=eval_h,
                        max_extended_horizon=32,
                        entry_mode=bundle.entry_mode,
                        sub_series=sub_ser,
                        fold_val_year=vy_b,
                        entry_edge_score=float(bar_edge_score[i_bar]),
                        signal_bar_idx=i_bar,
                        contract_code=contract_code,
                        settle_on_series_end_default=is_contract_roll_eof,
                    )
                    contract_episodes.append(ep_c)
                    sym_trades += 1
                else:
                    r1 = r1_base
                    r2 = r2_base if np.isfinite(r2_base) else r1_base
                    events_primary.append(
                        {
                            "symbol": code,
                            "contract": contract_code,
                            "decision_close_ts": int(ser_c.close_ts[i_bar]),
                            "direction": d_val,
                            "matured": matured,
                            "net_1t": r1,
                            "net_2t": r2,
                        }
                    )
                    sym_trades += 1

        by_sym_audit[code] = {"segments_evaluated": sym_segs_ok, "first_trigger_trades": sym_trades}

    n_causal_overlap_blocked = 0
    extra_p2_overlap_blocked: dict[str, int] = {}
    if use_p2_sim:
        pol_primary: Any = (
            phase2_exit_policy_by_year
            if phase2_exit_policy_by_year is not None
            else (phase2_exit_policy if phase2_exit_policy is not None else NoOpStopRatchet())
        )
        phase2_sims = evaluate_policy_on_episodes(
            contract_episodes,
            pol_primary,
            enforce_causal_non_overlap=bool(enforce_causal_non_overlap),
        )
        n_causal_overlap_blocked = max(0, len(contract_episodes) - len(phase2_sims))
        for sim_c in phase2_sims:
            if sim_c.blocked_limit_lock or sim_c.exit_reason == "blocked_limit_lock":
                continue
            events_primary.append(
                {
                    "symbol": normalize_underlying_symbol(sim_c.contract_code or sim_c.symbol),
                    "contract": sim_c.contract_code or sim_c.symbol,
                    "decision_close_ts": int(sim_c.decision_close_ts),
                    "direction": int(sim_c.direction),
                    "matured": not bool(sim_c.unsettled_at_cutoff),
                    "net_1t": float(sim_c.net_1t_sigma),
                    "net_2t": float(sim_c.net_2t_sigma),
                }
            )
        if extra_phase2_policy_arms:
            for arm_k, arm_spec in extra_phase2_policy_arms.items():
                sims_x = evaluate_policy_on_episodes(
                    contract_episodes,
                    arm_spec,
                    enforce_causal_non_overlap=bool(enforce_causal_non_overlap),
                )
                extra_p2_sims[str(arm_k)] = sims_x
                extra_p2_overlap_blocked[str(arm_k)] = max(0, len(contract_episodes) - len(sims_x))

    cl_win_sec = max(int(TF_SECONDS[tf]) * 4, 3600)
    scorecard = _summarize_trade_events(events_primary, cluster_window_sec=cl_win_sec)
    exp_ret: float | None = None
    wr_decay: float | None = None
    pass_retention: bool | None = None
    if index_reference_cluster_exp_1t is not None and abs(float(index_reference_cluster_exp_1t)) > 1e-12:
        exp_ret = float(scorecard["cluster_expectancy_net_1t_sigma"] / float(index_reference_cluster_exp_1t))
    if index_reference_cluster_wr_1t is not None:
        wr_decay = float(float(index_reference_cluster_wr_1t) - scorecard["cluster_net_win_rate_1t"])
    if exp_ret is not None and wr_decay is not None:
        pass_retention = bool(exp_ret >= 0.75 and wr_decay <= 0.03)
    elif exp_ret is not None:
        pass_retention = bool(exp_ret >= 0.75)

    out_dict: dict[str, Any] = {
        "schema": "self_learner_v5_9_2_contract_execution_audit" if use_p2_sim else ("self_learner_v5_8_6_contract_execution_audit" if use_oof_fold_bundles else "self_learner_v5_8_5_contract_execution_audit"),
        "evaluation_mode": oof_audit_stats["evaluation_mode"],
        "oof_fold_audit": oof_audit_stats,
        "timeframe": tf,
        "barrier": asdict(bundle.barrier),
        "entry_mode": bundle.entry_mode,
        "eval_horizon": eval_h,
        "backend": bundle.backend,
        "eval_start_date": eval_start_date,
        "eval_end_date": eval_end_date,
        "data_cutoff": data_cutoff,
        "symbols": target_codes,
        "segment_stats": seg_stats,
        "by_symbol_segments": by_sym_audit,
        "n_raw_contract_episodes": len(contract_episodes) if use_p2_sim else len(events_primary),
        "n_causal_overlap_blocked": int(n_causal_overlap_blocked),
        "cluster_equal_weighted": scorecard,
        "index_reference_cluster_exp_1t": index_reference_cluster_exp_1t,
        "index_reference_cluster_wr_1t": index_reference_cluster_wr_1t,
        "cluster_expectancy_retention_vs_index": exp_ret,
        "cluster_win_rate_decay_vs_index": wr_decay,
        "passes_contract_gate": pass_retention,
    }
    if return_phase2_simulations:
        out_dict["phase2_simulations"] = phase2_sims
    if extra_phase2_policy_arms:
        out_dict["extra_phase2_simulations"] = extra_p2_sims
        out_dict["extra_phase2_overlap_blocked"] = extra_p2_overlap_blocked
    if return_precomputed_episodes:
        out_dict["precomputed_episodes"] = contract_episodes
    return out_dict


def audit_phase2_contract_arms_fidelity(
    contract_episodes: Sequence[PrecomputedEntryEpisode],
    *,
    policy_arms: Mapping[str, Any],
    index_episodes: Sequence[PrecomputedEntryEpisode] | None = None,
    arm_risk_configs: Mapping[str, Any] | None = None,
    eval_start_date: str = "2021-01-01",
    eval_end_date: str = "2024-12-31",
    trading_calendar_days: Sequence[str] | None = None,
    cluster_window_sec: int = 28800,
    universe_symbols: Sequence[str] | None = None,
    g0_arm_key: str = "G0",
) -> dict[str, Any]:
    """Automated multi-arm Phase 2 contract fidelity, relative basis retention vs G0 & `next_open` audit (`C-10`).

    Evaluates `G0`, `G1+`, `G1_wide_fixed`, `G2`, etc. under unified single-underlying causal non-overlap
    (`C-01`) and `next_open` one-word limit-lock rejection (`C-05`), outputting:
    - Real contract cluster expectancy (`1t` & `2t`), win rate, and sub-bar incomplete count (`== 0`);
    - Same-arm contract/index basis ratio and relative basis retention vs `G0` (`>= 95.0%`, Gate 4);
    - Real contract `2t` lift vs `G0` contract (`>= +25%`) and `1t` lift vs `G0` index (`>= +10%`);
    - Limit-lock-filtered `next_open` cluster expectancy retention (`>= 88.0%`) on both contracts and index.
    """
    from .portfolio_sim import (
        CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        UNCONSTRAINED_G0_RISK_CONFIG,
        run_portfolio_simulation,
    )

    syms = list(universe_symbols) if universe_symbols is not None else sorted({ep.underlying_symbol for ep in contract_episodes})
    per_arm_raw: dict[str, dict[str, Any]] = {}

    for arm_name, pol_spec in policy_arms.items():
        if arm_risk_configs is not None and arm_name in arm_risk_configs:
            rcfg = arm_risk_configs[arm_name]
        else:
            rcfg = UNCONSTRAINED_G0_RISK_CONFIG if arm_name == g0_arm_key else CONSTRAINED_PORTFOLIO_RISK_CONFIG

        con_close_sims = evaluate_policy_on_episodes(contract_episodes, pol_spec, enforce_causal_non_overlap=True)
        con_next_sims = evaluate_policy_on_episodes(
            contract_episodes,
            pol_spec,
            entry_mode_override="next_open",
            enforce_causal_non_overlap=True,
        )
        rep_con_close = run_portfolio_simulation(
            con_close_sims,
            config=rcfg,
            trading_calendar_days=trading_calendar_days,
            eval_start_date=eval_start_date,
            eval_end_date=eval_end_date,
            cluster_window_sec=cluster_window_sec,
            universe_symbols=syms,
        )
        rep_con_next = run_portfolio_simulation(
            con_next_sims,
            config=rcfg,
            trading_calendar_days=trading_calendar_days,
            eval_start_date=eval_start_date,
            eval_end_date=eval_end_date,
            cluster_window_sec=cluster_window_sec,
            universe_symbols=syms,
        )

        rep_idx_close: dict[str, Any] | None = None
        rep_idx_next: dict[str, Any] | None = None
        idx_close_sims: list[Phase2TradeSimulation] = []
        idx_next_sims: list[Phase2TradeSimulation] = []
        if index_episodes is not None:
            idx_close_sims = evaluate_policy_on_episodes(index_episodes, pol_spec, enforce_causal_non_overlap=True)
            idx_next_sims = evaluate_policy_on_episodes(
                index_episodes,
                pol_spec,
                entry_mode_override="next_open",
                enforce_causal_non_overlap=True,
            )
            rep_idx_close = run_portfolio_simulation(
                idx_close_sims,
                config=rcfg,
                trading_calendar_days=trading_calendar_days,
                eval_start_date=eval_start_date,
                eval_end_date=eval_end_date,
                cluster_window_sec=cluster_window_sec,
                universe_symbols=syms,
            )
            rep_idx_next = run_portfolio_simulation(
                idx_next_sims,
                config=rcfg,
                trading_calendar_days=trading_calendar_days,
                eval_start_date=eval_start_date,
                eval_end_date=eval_end_date,
                cluster_window_sec=cluster_window_sec,
                universe_symbols=syms,
            )

        rep_con_uncon = (
            rep_con_close
            if rcfg == UNCONSTRAINED_G0_RISK_CONFIG
            else run_portfolio_simulation(
                con_close_sims,
                config=UNCONSTRAINED_G0_RISK_CONFIG,
                trading_calendar_days=trading_calendar_days,
                eval_start_date=eval_start_date,
                eval_end_date=eval_end_date,
                cluster_window_sec=cluster_window_sec,
                universe_symbols=syms,
            )
        )
        rep_idx_uncon: dict[str, Any] | None = None
        if index_episodes is not None:
            rep_idx_uncon = (
                rep_idx_close
                if rcfg == UNCONSTRAINED_G0_RISK_CONFIG
                else run_portfolio_simulation(
                    idx_close_sims,
                    config=UNCONSTRAINED_G0_RISK_CONFIG,
                    trading_calendar_days=trading_calendar_days,
                    eval_start_date=eval_start_date,
                    eval_end_date=eval_end_date,
                    cluster_window_sec=cluster_window_sec,
                    universe_symbols=syms,
                )
            )

        per_arm_raw[str(arm_name)] = {
            "con_close_sims": con_close_sims,
            "con_next_sims": con_next_sims,
            "rep_con_close": rep_con_close,
            "rep_con_next": rep_con_next,
            "rep_con_uncon": rep_con_uncon,
            "idx_close_sims": idx_close_sims,
            "idx_next_sims": idx_next_sims,
            "rep_idx_close": rep_idx_close,
            "rep_idx_next": rep_idx_next,
            "rep_idx_uncon": rep_idx_uncon,
        }

    g0_key = g0_arm_key if g0_arm_key in per_arm_raw else next(iter(per_arm_raw.keys()))
    g0_blk = per_arm_raw[g0_key]
    g0_con_c = g0_blk["rep_con_close"]["constitution_metrics_7"]
    g0_con_exp_1t = float(g0_con_c["cluster_expectancy_net_1t_sigma"])
    g0_con_exp_2t = float(g0_con_c["cluster_expectancy_net_2t_sigma"])
    g0_idx_exp_1t = (
        float(g0_blk["rep_idx_close"]["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"])
        if g0_blk["rep_idx_close"] is not None
        else None
    )
    g0_native_basis_ratio = (
        g0_con_exp_1t / max(1e-12, g0_idx_exp_1t)
        if (g0_idx_exp_1t is not None and g0_idx_exp_1t > 1e-12)
        else None
    )

    arms_summary: dict[str, dict[str, Any]] = {}
    for arm_name, blk in per_arm_raw.items():
        cc = blk["rep_con_close"]["constitution_metrics_7"]
        cn = blk["rep_con_next"]["constitution_metrics_7"]
        ec_c = blk["rep_con_close"]["execution_counts"]
        ec_n = blk["rep_con_next"]["execution_counts"]

        con_1t = float(cc["cluster_expectancy_net_1t_sigma"])
        con_2t = float(cc["cluster_expectancy_net_2t_sigma"])
        con_nxt_1t = float(cn["cluster_expectancy_net_1t_sigma"])
        con_nxt_ret = con_nxt_1t / max(1e-12, con_1t) if con_1t > 1e-12 else 0.0

        idx_1t: float | None = None
        idx_2t: float | None = None
        idx_nxt_1t: float | None = None
        idx_nxt_ret: float | None = None
        same_arm_basis: float | None = None
        rel_basis_vs_g0: float | None = None
        lift_1t_vs_g0_idx: float | None = None

        if blk["rep_idx_close"] is not None and blk["rep_idx_next"] is not None:
            ic = blk["rep_idx_close"]["constitution_metrics_7"]
            inxt = blk["rep_idx_next"]["constitution_metrics_7"]
            idx_1t = float(ic["cluster_expectancy_net_1t_sigma"])
            idx_2t = float(ic["cluster_expectancy_net_2t_sigma"])
            idx_nxt_1t = float(inxt["cluster_expectancy_net_1t_sigma"])
            idx_nxt_ret = idx_nxt_1t / max(1e-12, idx_1t) if idx_1t > 1e-12 else 0.0
            same_arm_basis = con_1t / max(1e-12, idx_1t) if idx_1t > 1e-12 else 0.0
            if g0_native_basis_ratio is not None and g0_native_basis_ratio > 1e-12:
                rel_basis_vs_g0 = same_arm_basis / g0_native_basis_ratio
            if g0_idx_exp_1t is not None and abs(g0_idx_exp_1t) > 1e-12:
                lift_1t_vs_g0_idx = (con_1t - g0_idx_exp_1t) / abs(g0_idx_exp_1t)

        lift_2t_vs_g0_con = (con_2t - g0_con_exp_2t) / max(1e-12, abs(g0_con_exp_2t)) if abs(g0_con_exp_2t) > 1e-12 else 0.0
        shift_con = int(blk["rep_con_close"]["config"].get("effective_day_shift_seconds", -14400))
        subbar_inc_con = sum(
            1
            for s in blk["con_close_sims"]
            if s.subbar_incomplete_penalized
            and eval_start_date
            <= (dt.date(1970, 1, 1) + dt.timedelta(days=int((int(s.entry_ts) + shift_con) // 86400))).isoformat()
            <= eval_end_date
        )

        uncon_con_1t = float(blk["rep_con_uncon"]["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"])
        uncon_idx_1t: float | None = None
        uncon_same_basis: float | None = None
        uncon_rel_basis_vs_g0: float | None = None
        if blk["rep_idx_uncon"] is not None:
            uncon_idx_1t = float(blk["rep_idx_uncon"]["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"])
            uncon_same_basis = uncon_con_1t / max(1e-12, uncon_idx_1t) if uncon_idx_1t > 1e-12 else 0.0
            if g0_native_basis_ratio is not None and g0_native_basis_ratio > 1e-12:
                uncon_rel_basis_vs_g0 = uncon_same_basis / g0_native_basis_ratio

        arms_summary[arm_name] = {
            "n_accepted_contract_trades": int(ec_c["n_accepted_trades"]),
            "n_causal_overlap_blocked_all_years": max(0, len(contract_episodes) - len(blk["con_close_sims"])),
            "contract_subbar_incomplete_count": int(subbar_inc_con),
            "contract_cluster_win_rate_1t": float(cc["cluster_win_rate_1t"]),
            "contract_cluster_exp_1t_sigma": con_1t,
            "contract_cluster_exp_2t_sigma": con_2t,
            "contract_cluster_exp_1t_r": float(cc["cluster_expectancy_net_1t_r"]),
            "contract_cluster_exp_2t_r": float(cc["cluster_expectancy_net_2t_r"]),
            "index_cluster_exp_1t_sigma": idx_1t,
            "index_cluster_exp_2t_sigma": idx_2t,
            "same_arm_contract_vs_index_retention": same_arm_basis,
            "relative_basis_retention_vs_g0": rel_basis_vs_g0,
            "unconstrained_contract_cluster_exp_1t_sigma": uncon_con_1t,
            "unconstrained_index_cluster_exp_1t_sigma": uncon_idx_1t,
            "unconstrained_same_arm_contract_vs_index_retention": uncon_same_basis,
            "unconstrained_relative_basis_retention_vs_g0": uncon_rel_basis_vs_g0,
            "contract_2t_lift_vs_g0_contract": float(lift_2t_vs_g0_con),
            "contract_1t_lift_vs_g0_index": lift_1t_vs_g0_idx,
            "contract_next_open_cluster_exp_1t_sigma": con_nxt_1t,
            "contract_next_open_retention": float(con_nxt_ret),
            "contract_next_open_blocked_limit_lock": int(ec_n["blocked_breakdown"].get("blocked_limit_lock", 0)),
            "index_next_open_cluster_exp_1t_sigma": idx_nxt_1t,
            "index_next_open_retention": idx_nxt_ret,
            "index_next_open_blocked_limit_lock": (
                int(blk["rep_idx_next"]["execution_counts"]["blocked_breakdown"].get("blocked_limit_lock", 0))
                if blk["rep_idx_next"] is not None
                else 0
            ),
        }

    return {
        "schema": "self_learner_v5_9_2_phase2_contract_arms_fidelity_audit",
        "eval_start_date": eval_start_date,
        "eval_end_date": eval_end_date,
        "g0_reference_arm": g0_key,
        "g0_native_contract_vs_index_basis_ratio": g0_native_basis_ratio,
        "g0_contract_cluster_exp_1t_sigma": g0_con_exp_1t,
        "g0_contract_cluster_exp_2t_sigma": g0_con_exp_2t,
        "g0_index_cluster_exp_1t_sigma": g0_idx_exp_1t,
        "arms": arms_summary,
    }


def _load_etf_dual_series(
    archive_root: Path,
    etf_code: str,
    timeframe: str,
    *,
    eval_start_ts: int,
    eval_end_ts: int,
    warmup_bars: int = 700,
    commission_roundtrip_bps: float = 1.0,
) -> tuple[OHLCVSeries, np.ndarray]:
    """Load A-share ETF `(adj_B_series, adj_None_close_array)` in Shanghai wall-clock seconds.

    For `60m / 120m / 240m`, aggregates `adj_B/1m.parquet` and `adj_None/1m.parquet` into exact
    equal-minute A-share bars (4 / 2 / 1 bars per trading day) so there are zero fake clock bars.
    """
    dir_name = archive_symbol_dir_name(etf_code)
    base = archive_root / "raw_tq" / "broad_etfs" / dir_name
    if timeframe in ("10m", "30m", "60m", "120m", "240m") and (base / "adj_B" / "1m.parquet").is_file():
        m = _tf_to_minutes(timeframe)
        df_b = aggregate_1m_df_to_session_bars(
            pd.read_parquet(base / "adj_B" / "1m.parquet", columns=["datetime", "open", "high", "low", "close"]), m
        )
        df_n = aggregate_1m_df_to_session_bars(
            pd.read_parquet(base / "adj_None" / "1m.parquet", columns=["datetime", "open", "high", "low", "close"]), m
        )
        # Align strictly on matching `open_ts`
        merged = df_b.merge(df_n[["open_ts", "close"]].rename(columns={"close": "close_none"}), on="open_ts", how="inner")
        o_ts = merged["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
        c_ts = merged["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
        o_p = merged["open"].to_numpy(dtype=np.float64)
        h_p = merged["high"].to_numpy(dtype=np.float64)
        l_p = merged["low"].to_numpy(dtype=np.float64)
        c_p = merged["close"].to_numpy(dtype=np.float64)
        c_none = merged["close_none"].to_numpy(dtype=np.float64)
    else:
        df_b = pd.read_parquet(base / "adj_B" / f"{timeframe}.parquet", columns=["datetime", "open", "high", "low", "close"])
        df_n = pd.read_parquet(base / "adj_None" / f"{timeframe}.parquet", columns=["datetime", "close"]).rename(columns={"close": "close_none"})
        merged = df_b.merge(df_n, on="datetime", how="inner").sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last")
        dt_v = merged["datetime"].to_numpy(dtype=np.int64)
        o_ts = (dt_v // 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else dt_v) + SHANGHAI_UTC_OFFSET_SEC
        c_ts = o_ts + int(TF_SECONDS[timeframe])
        if o_ts.size > 1:
            c_ts[:-1] = np.minimum(c_ts[:-1], o_ts[1:])
        o_p = merged["open"].to_numpy(dtype=np.float64)
        h_p = merged["high"].to_numpy(dtype=np.float64)
        l_p = merged["low"].to_numpy(dtype=np.float64)
        c_p = merged["close"].to_numpy(dtype=np.float64)
        c_none = merged["close_none"].to_numpy(dtype=np.float64)

    ev_idx = np.where((o_ts >= eval_start_ts) & (c_ts <= eval_end_ts))[0]
    if ev_idx.size == 0:
        raise DataBoundaryViolation(f"No ETF bars for {etf_code} {timeframe} in [{eval_start_ts}, {eval_end_ts}]")
    start_i = max(0, int(ev_idx[0]) - int(warmup_bars))
    end_i = int(ev_idx[-1]) + 1
    ew = np.zeros(end_i - start_i, dtype=bool)
    ew[int(ev_idx[0]) - start_i :] = True

    # Conservative placeholder spec for initial screening; exact bar-by-bar adj_None cost applied in T+1 sim
    init_none = float(np.nanmedian(c_none[start_i : max(start_i + 1, int(ev_idx[0]))]))
    init_adjb = float(np.nanmedian(c_p[start_i : max(start_i + 1, int(ev_idx[0]))]))
    rel_1t = (0.001 / max(init_none, 0.1)) + (float(commission_roundtrip_bps) / 10000.0)
    spec = InstrumentCostSpec(
        code=normalize_code(etf_code),
        name=etf_code,
        tick=0.001,
        sector="China_Broad_ETF",
        fee_intraday_ticks=0.0,
        fee_overnight_ticks=0.0,
        primary_roundtrip_price=rel_1t * init_adjb,
        stress_roundtrip_price=(rel_1t + 0.001 / max(init_none, 0.1)) * init_adjb,
        is_heuristic_cost=True,
    )
    ser = build_ohlc_series_from_arrays(
        symbol=etf_code,
        timeframe=timeframe,
        open_ts=o_ts[start_i:end_i],
        open_p=o_p[start_i:end_i],
        high_p=h_p[start_i:end_i],
        low_p=l_p[start_i:end_i],
        close_p=c_p[start_i:end_i],
        cost_spec=spec,
        close_ts=c_ts[start_i:end_i],
        is_24x7=False,
        has_price_limits=False,
        eval_window_mask=ew,
    )
    return ser, c_none[start_i:end_i].copy()


def run_etf_t1_long_transfer_probe(
    bundle: Any,
    archive_root: Path | str,
    *,
    etf_symbols: Sequence[str] = ARCHIVE_BROAD_ETFS_6,
    eval_start_date: str = "2018-01-01",
    eval_end_date: str = "2024-12-31",
    data_cutoff: str | None = None,
    allow_2025_2026: bool = False,
    commission_roundtrip_bps: float = 1.0,
) -> dict[str, Any]:
    """Zero-shot A-share ETF `T+1` long-only cross-asset transfer probe (`ETF_T1_Long_Transfer_Probe`, v5.8.5).

    - Evaluates ONLY `signal == +1` (long) signals from a frozen futures bundle.
    - Enforces strict China A-share `T+1` settlement lock: a buy executed on trading day `D`
      cannot exit on any bar whose Shanghai calendar date is still `D`; exit monitoring starts
      strictly on the first bar with `date(bar) > D` (opening gap past TP/SL fills at open).
    - Exact slippage cost: `slip_ticks * 0.001 / adj_None_close[i] + commission_roundtrip_bps / 10000`
      normalized by `sigma_log[i]`.
    """
    root = Path(archive_root)
    if (not allow_2025_2026) and str(eval_end_date)[:10] > "2024-12-31":
        raise DataBoundaryViolation(
            f"ETF T+1 probe eval_end_date={eval_end_date} touches >=2025 vault; pass allow_2025_2026=True explicitly."
        )
    ev_start_ts = _parse_date_wall_start(eval_start_date)
    ev_end_ts = _parse_date_wall_end_excl(eval_end_date)
    if not allow_2025_2026:
        ev_end_ts = min(ev_end_ts, DESIGN_2025_START_TS)
    if data_cutoff and str(data_cutoff).strip():
        ev_end_ts = min(ev_end_ts, _parse_domestic_cutoff_close_ts(data_cutoff))

    tf = str(bundle.timeframe)
    eval_h = int(bundle.eval_horizon)
    tp_mult = float(bundle.barrier.tp_mult)
    sl_mult = float(bundle.barrier.sl_mult)
    comm_frac = float(commission_roundtrip_bps) / 10000.0

    events: list[dict[str, Any]] = []
    by_etf_diag: dict[str, dict[str, Any]] = {}

    for etf in [normalize_code(x) for x in etf_symbols]:
        try:
            ser, c_none = _load_etf_dual_series(
                root,
                etf,
                tf,
                eval_start_ts=ev_start_ts,
                eval_end_ts=ev_end_ts,
                commission_roundtrip_bps=commission_roundtrip_bps,
            )
        except (FileNotFoundError, DataBoundaryViolation):
            continue

        ff = compute_feature_frame(ser, include_families=bundle.include_families)
        if tuple(ff.names) != tuple(bundle.ref_feature_names):
            raise DataBoundaryViolation("ETF probe feature schema mismatch against frozen bundle!")

        ew = np.asarray(ser.eval_window_mask, dtype=bool)
        sig_log = ff.robust_vol_log
        elig = ew & ff.valid_mask & np.isfinite(sig_log) & (sig_log > 1e-10)
        idx_e = np.where(elig)[0]
        if idx_e.size == 0:
            continue

        # Exact bar-t ex-ante 1-tick (`0.001` RMB on real unadjusted price) + ETF commission in sigma units
        c1_all = ((0.001 / np.maximum(c_none, 0.05)) + comm_frac) / np.maximum(sig_log, 1e-10)
        c2_all = ((0.002 / np.maximum(c_none, 0.05)) + comm_frac) / np.maximum(sig_log, 1e-10)

        X_e = bundle.preprocessor.transform(ff.values[idx_e])
        X_e_ref = X_e * bundle.preprocessor.keep_parity.astype(np.float64)
        c1_e = c1_all[idx_e]
        ga_l, _, ga_s, _ = bundle.track_a_model.predict_mirrored_net_edge(
            X_e,
            X_e_ref,
            horizon=eval_h,
            tp_mult=tp_mult,
            sl_mult=sl_mult,
            cost_long=c1_e,
            cost_short=c1_e,
        )
        raw_dir = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=bundle.tau_abs_a, tau_diff=bundle.tau_diff_a).signal
        long_sig = np.zeros(ser.n, dtype=np.int8)
        long_sig[idx_e[raw_dir == 1]] = 1

        # Calendar day integer (Shanghai wall-clock days since epoch)
        bar_days = ser.open_ts // 86400
        n = ser.n
        busy_until = -1
        etf_trades = 0
        t1_blocked_same_day_hits = 0

        for i in range(n):
            if i <= busy_until or long_sig[i] != 1:
                continue
            if bundle.entry_mode == "next_open":
                if i + 1 >= n:
                    continue
                entry_bar = i + 1
                ep = float(ser.open[entry_bar])
                entry_day = int(bar_days[entry_bar])
                first_mon = entry_bar
            else:
                entry_bar = i
                ep = float(ser.close[i])
                entry_day = int(bar_days[i])
                first_mon = i + 1

            end_h_bar = (first_mon + eval_h - 1) if bundle.entry_mode == "next_open" else (i + eval_h)
            if end_h_bar >= n:
                continue

            s_l = float(sig_log[i])
            le = float(np.log(ep))
            tp_p = float(np.exp(le + tp_mult * s_l))
            sl_p = float(np.exp(le - sl_mult * s_l))

            # T+1 lock: find earliest bar `j >= first_mon` with `bar_days[j] > entry_day`
            exit_bar = -1
            exit_p = float(ser.close[end_h_bar])
            for j in range(first_mon, end_h_bar + 1):
                if int(bar_days[j]) <= entry_day:
                    # Same trading day as buy -> strictly locked under T+1!
                    if float(ser.high[j]) >= tp_p or float(ser.low[j]) <= sl_p:
                        t1_blocked_same_day_hits += 1
                    continue
                oj, hj, lj = float(ser.open[j]), float(ser.high[j]), float(ser.low[j])
                if oj >= tp_p:
                    exit_bar, exit_p = j, oj
                    break
                if oj <= sl_p:
                    exit_bar, exit_p = j, oj
                    break
                hit_tp = hj >= tp_p
                hit_sl = lj <= sl_p
                if hit_tp and not hit_sl:
                    exit_bar, exit_p = j, tp_p
                    break
                if hit_sl:
                    # Conservative worst-case on dual touch
                    exit_bar, exit_p = j, sl_p
                    break

            if exit_bar < 0:
                # Timeout exit: also must obey T+1! If end_h_bar is still on entry_day, extend to first T+1 bar open.
                if int(bar_days[end_h_bar]) <= entry_day:
                    next_day_idx = np.where(bar_days[end_h_bar + 1 :] > entry_day)[0]
                    if next_day_idx.size == 0:
                        continue
                    exit_bar = end_h_bar + 1 + int(next_day_idx[0])
                    exit_p = float(ser.open[exit_bar])
                else:
                    exit_bar = end_h_bar
                    exit_p = float(ser.close[exit_bar])

            g_ret = float(np.log(exit_p / ep)) / s_l
            r1 = g_ret - float(c1_all[i])
            r2 = g_ret - float(c2_all[i])
            events.append(
                {
                    "symbol": etf,
                    "decision_close_ts": int(ser.close_ts[i]),
                    "direction": 1,
                    "matured": True,
                    "net_1t": r1,
                    "net_2t": r2,
                }
            )
            busy_until = exit_bar
            etf_trades += 1

        by_etf_diag[etf] = {
            "n_eligible_bars": int(idx_e.size),
            "n_raw_long_signals": int(np.sum(long_sig == 1)),
            "n_first_trigger_t1_trades": etf_trades,
            "t1_locked_same_day_barrier_touches": t1_blocked_same_day_hits,
        }

    cl_win_sec = max(int(TF_SECONDS[tf]) * 4, 3600)
    scorecard = _summarize_trade_events(events, cluster_window_sec=cl_win_sec)
    return {
        "schema": "self_learner_v5_8_5_etf_t1_long_probe",
        "timeframe": tf,
        "barrier": asdict(bundle.barrier),
        "entry_mode": bundle.entry_mode,
        "eval_horizon": eval_h,
        "backend": bundle.backend,
        "eval_start_date": eval_start_date,
        "eval_end_date": eval_end_date,
        "data_cutoff": data_cutoff,
        "commission_roundtrip_bps": float(commission_roundtrip_bps),
        "by_etf_diagnostics": by_etf_diag,
        "cluster_equal_weighted": scorecard,
    }
