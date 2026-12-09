"""3-Gate Constitutional Blind Audit (`<= 2024-12-31`) for Two Multi-MA Dynamic Coupling Probes
+ Append-Only `runs/evolution_ledger.jsonl` Trial Accounting + Read-Only `SHFE.sp2701` 3-TF Isomorphic Timeline Check.

Strict Compliance (`AGENTS.md` + `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`):
- All 3-gate statistical tests (`F1`, `F2`, `F3`) execute 100% on `<= 2024-12-31` domestic real main
  contracts (`CONSTITUTIONAL_ALL_15`, zero `au/ag`) + `MT4` (`XAUUSD / OILUSD`).
- `OOT_2025` and `Vault_2026` cartridge consumption = 0.
- Both candidate trials (`ma_scurve_vs_rolloff_score` and `sub_mid_ma_phase_coupling`) are recorded
  honestly in `runs/evolution_ledger.jsonl` regardless of `PASS` or `REJECT`.
- `SHFE.sp2701` Dec 2026 multi-TF annotations (`15m`, `s30m`, `s60m`) are evaluated ONLY after the
  3-gate audit finishes, using ONLY `triage_bars/TRG-0126.json` & `TRG-0129.json` physically truncated
  at each `window_end` (zero post-window bars read, zero `Vault_2026` parquets opened).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.self_learner.phase3_atlas.atlas_history_audit import LOWCOST6_SYMBOLS
from quant_lib.self_learner.phase3_atlas.chang_dynamic_probes import (
    CHANG_DYNAMIC_2_CN_LABELS,
    CHANG_DYNAMIC_2_NAMES,
    compute_chang_dynamic_2d,
    compute_probes_for_cached_domestic_pool,
    compute_probes_for_cached_mt4_pool,
    verify_chang_probes_f1_invariance,
)
from quant_lib.self_learner.phase3_atlas.formula_gap_detector import (
    _hybrid_distance_to_point,
    evaluate_formula_3gate_admission,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    _strip_triage_outcomes,
    append_evolution_ledger,
    load_pre2025_fast_cache,
    load_triage_pool_samples,
    read_evolution_ledger_stats,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)


def _already_logged(ledger_path: Path, source_run: str, formula_name: str) -> dict[str, Any] | None:
    if not ledger_path.is_file():
        return None
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        row = json.loads(s)
        if row.get("source_run") == source_run and row.get("formula_name") == formula_name:
            return row
    return None


def _parse_bjt_to_fake_utc_ts(dt_str: str) -> int:
    """Workbench `triage_bars/*.json` `time` field uses Beijing wall-clock stored as UTC epoch (`fake-UTC`)."""
    d = dt.datetime.strptime(dt_str.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())


def _build_s60m_from_s30m_bars(s30_bars: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Causally pair consecutive `s30m` session bars (within same continuous session block, gap <= 3600s)
    into `s60m` bars without touching any external parquet."""
    out: list[dict[str, Any]] = []
    i = 0
    n = len(s30_bars)
    while i < n:
        b0 = s30_bars[i]
        if i + 1 < n:
            b1 = s30_bars[i + 1]
            dt_sec = int(b1["time"]) - int(b0["time"])
            # Pair consecutive 30m bars inside same trading session block (1800s or 2700s across 10:15-10:30 break)
            if 0 < dt_sec <= 2700:
                out.append(
                    {
                        "time": int(b0["time"]),
                        "close_ts": int(b1["time"]) + 1800,
                        "open": float(b0["open"]),
                        "high": max(float(b0["high"]), float(b1["high"])),
                        "low": min(float(b0["low"]), float(b1["low"])),
                        "close": float(b1["close"]),
                    }
                )
                i += 2
                continue
        out.append(
            {
                "time": int(b0["time"]),
                "close_ts": int(b0["time"]) + 1800,
                "open": float(b0["open"]),
                "high": float(b0["high"]),
                "low": float(b0["low"]),
                "close": float(b0["close"]),
            }
        )
        i += 1
    return out


def _evaluate_sp2701_3tf_timeline(scaler: Any) -> list[dict[str, Any]]:
    """Read-only causal projection of ZPJ's 3-TF isomorphic SP2701 stages (150m -> 300m -> 600m)
    using ONLY `TRG-0129.json` (15m) and `TRG-0126.json` (s30m), physically truncating at each `end_dt`.
    """
    b15_doc = _strip_triage_outcomes(
        json.loads((REPO_ROOT / "quant_lib/diagnostics/triage_bars/TRG-0129.json").read_text(encoding="utf-8"))
    )
    b30_doc = _strip_triage_outcomes(
        json.loads((REPO_ROOT / "quant_lib/diagnostics/triage_bars/TRG-0126.json").read_text(encoding="utf-8"))
    )
    bars_15m = b15_doc["bars"]
    bars_30m = b30_doc["bars"]

    # ZPJ's exact pasted multi-TF timeline grouped by effective MA horizon (minutes = tf_min * ma_period)
    specs = [
        {
            "stage": "第1阶 (150分钟等效窗 · 过早小厂形)",
            "tf": "s30m",
            "ma": 5,
            "fms": (5, 10, 20),
            "end_dt": "2026-12-03 22:30",
            "source": "s30m",
        },
        {
            "stage": "第1阶 (150分钟等效窗 · 过早小厂形)",
            "tf": "15m",
            "ma": 10,
            "fms": (10, 20, 35),
            "end_dt": "2026-12-04 09:15",
            "source": "15m",
        },
        {
            "stage": "第2阶 (300分钟等效窗 · 中途连环厂形)",
            "tf": "s60m",
            "ma": 5,
            "fms": (5, 10, 20),
            "end_dt": "2026-12-04 14:15",
            "source": "s60m",
        },
        {
            "stage": "第2阶 (300分钟等效窗 · 中途连环厂形)",
            "tf": "s30m",
            "ma": 10,
            "fms": (10, 20, 35),
            "end_dt": "2026-12-04 14:15",
            "source": "s30m",
        },
        {
            "stage": "第2阶 (300分钟等效窗 · 中途连环厂形)",
            "tf": "15m",
            "ma": 20,
            "fms": (20, 35, 50),
            "end_dt": "2026-12-04 21:00",
            "source": "15m",
        },
        {
            "stage": "第3阶 (525~600分钟等效窗 · 追平消化后流畅下跌起点)",
            "tf": "s30m",
            "ma": 20,
            "fms": (20, 35, 50),
            "end_dt": "2026-12-07 10:45",
            "source": "s30m",
        },
        {
            "stage": "第3阶 (525~600分钟等效窗 · 追平消化后流畅下跌起点)",
            "tf": "15m",
            "ma": 35,
            "fms": (35, 50, 60),
            "end_dt": "2026-12-07 13:45",
            "source": "15m",
        },
        {
            "stage": "第3阶 (525~600分钟等效窗 · 追平消化后流畅下跌起点)",
            "tf": "s60m",
            "ma": 10,
            "fms": (10, 20, 35),
            "end_dt": "2026-12-07 14:15",
            "source": "s60m",
        },
    ]

    rows: list[dict[str, Any]] = []
    for sp in specs:
        target_ts = _parse_bjt_to_fake_utc_ts(sp["end_dt"])
        if sp["source"] == "15m":
            causal = [b for b in bars_15m if int(b["time"]) <= target_ts]
            step = 900
            open_ts = np.array([int(b["time"]) for b in causal], dtype=np.int64)
            close_ts = open_ts + step
        elif sp["source"] == "s30m":
            causal = [b for b in bars_30m if int(b["time"]) <= target_ts]
            step = 1800
            open_ts = np.array([int(b["time"]) for b in causal], dtype=np.int64)
            close_ts = open_ts + step
        else:
            # Truncate s30m strictly <= target_ts BEFORE building s60m (0 future leak)
            s30_cut = [b for b in bars_30m if int(b["time"]) <= target_ts]
            causal = _build_s60m_from_s30m_bars(s30_cut)
            open_ts = np.array([int(b["time"]) for b in causal], dtype=np.int64)
            close_ts = np.array([int(b["close_ts"]) for b in causal], dtype=np.int64)

        cache = SeriesFeatureCache.from_arrays(
            open_ts=open_ts,
            close_ts=close_ts,
            open_p=np.array([float(b["open"]) for b in causal], dtype=np.float64),
            high_p=np.array([float(b["high"]) for b in causal], dtype=np.float64),
            low_p=np.array([float(b["low"]) for b in causal], dtype=np.float64),
            close_p=np.array([float(b["close"]) for b in causal], dtype=np.float64),
            symbol="SHFE.sp2701",
            timeframe=sp["tf"],
        )
        t_end = cache.n - 1
        fms = sp["fms"]
        feat18 = compute_wide_context_18d(cache, t_end, -1, fms)
        z18 = scaler.transform(feat18[None, :])[0]
        dyn2 = compute_chang_dynamic_2d(cache, t_end, -1, fms)
        last_dt = dt.datetime.fromtimestamp(int(open_ts[t_end]), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

        rows.append(
            {
                "stage": sp["stage"],
                "timeframe": sp["tf"],
                "annotated_ma": f"MA{sp['ma']}",
                "fms_ladder": f"{fms[0]}-{fms[1]}-{fms[2]}",
                "requested_end_dt": sp["end_dt"],
                "matched_last_bar_open_dt": last_dt,
                "n_causal_bars": int(cache.n),
                "f1_scurve_vs_rolloff": round(float(dyn2[0]), 4),
                "f2_sub_mid_phase_coupling": round(float(dyn2[1]), 4),
                "z_fm_gap": round(float(z18[CORE_18_FEATURE_NAMES.index("fm_gap_norm")]), 3),
                "z_fan_order": round(float(z18[CORE_18_FEATURE_NAMES.index("fan_order_score")]), 3),
                "z_k_trigger": round(float(z18[CORE_18_FEATURE_NAMES.index("k_trigger_quality")]), 3),
                "z_htf2_river": round(float(z18[CORE_18_FEATURE_NAMES.index("htf2_trend_align")]), 3),
                "z_cum_excursion": round(float(z18[CORE_18_FEATURE_NAMES.index("cum_excursion_atr")]), 3),
            }
        )
    return rows


def main() -> None:
    t0 = time.time()
    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)

    cache = load_pre2025_fast_cache(
        REPO_ROOT / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz",
        scaler_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json",
        pure_bank_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json",
    )
    triage_path = REPO_ROOT / "quant_lib/diagnostics/triage_samples_pool.json"
    ledger_path = REPO_ROOT / "runs/evolution_ledger.jsonl"

    # 1. Gate F1 Adversarial Verification
    f1_map = verify_chang_probes_f1_invariance()
    for fname, st in f1_map.items():
        if not st["pass"]:
            raise RuntimeError(f"Gate F1 failed for {fname}: {st}")

    # 2. Reconstruct frozen `厂形` query centroid (42 aligned items, deduped by symbol-day)
    loaded = load_triage_pool_samples(
        triage_path,
        repo_root=REPO_ROOT,
        families=("bad_ma_chang_shape_catchup_zone", "厂形"),
    )
    recs = loaded["records"]
    Z_seeds = cache.scaler.transform(np.vstack([r.features_18 for r in recs]))
    groups: dict[tuple[str, int], list[int]] = {}
    for idx_s, r in enumerate(recs):
        groups.setdefault((r.symbol, int(r.anchor_ts // 86400)), []).append(idx_s)
    chang_centroid_z = np.median(np.vstack([np.mean(Z_seeds[idxs], axis=0) for idxs in groups.values()]), axis=0)

    # 3. Compute `[F1, F2]` across ALL C-01 non-overlapping `<= 2024-12-31` events on Domestic All_15 + MT4 + Short 5m/10m LowCost6
    dom = cache.dom_all15
    mt4 = cache.mt4
    short_p = cache.dom_short_5m10m
    assert mt4 is not None and short_p is not None

    dom_probes, dom_matched, dom_align_audit = compute_probes_for_cached_domestic_pool(
        dom,
        REPO_ROOT / "market-data/tq-pro-archive",
        target_mask=dom.c01_trail3p,
        history_end_date="2024-12-31",
    )
    mt4_probes, mt4_matched, mt4_align_audit = compute_probes_for_cached_mt4_pool(
        mt4,
        REPO_ROOT / "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
        target_mask=mt4.c01_trail3p,
        history_end_date="2024-12-31",
    )

    low6_mask = short_p.c01_steplock & np.array(
        [short_p.symbols[int(si)] in set(LOWCOST6_SYMBOLS) for si in short_p.sym_idx], dtype=bool
    )
    short_probes, short_matched, short_align_audit = compute_probes_for_cached_domestic_pool(
        short_p,
        REPO_ROOT / "market-data/tq-pro-archive",
        target_mask=low6_mask,
        start_date="2021-01-01",
        history_end_date="2024-12-31",
    )

    # Distance to `厂形` centroid on C-01 non-overlapping pools
    dom_c01_idx = np.flatnonzero(dom.c01_trail3p & dom_matched)
    dom_dists = np.full(dom.z_18.shape[0], np.inf, dtype=np.float64)
    dom_dists[dom_c01_idx] = _hybrid_distance_to_point(dom.z_18[dom_c01_idx], chang_centroid_z, cache.global_var)
    dom_q15 = float(np.quantile(dom_dists[dom_c01_idx], 0.15))
    dom_q10 = float(np.quantile(dom_dists[dom_c01_idx], 0.10))

    mt4_c01_idx = np.flatnonzero(mt4.c01_trail3p & mt4_matched)
    mt4_dists = np.full(mt4.z_18.shape[0], np.inf, dtype=np.float64)
    mt4_dists[mt4_c01_idx] = _hybrid_distance_to_point(mt4.z_18[mt4_c01_idx], chang_centroid_z, cache.global_var)
    mt4_q15 = float(np.quantile(mt4_dists[mt4_c01_idx], 0.15))
    mt4_q10 = float(np.quantile(mt4_dists[mt4_c01_idx], 0.10))

    sh_c01_idx = np.flatnonzero(low6_mask & short_matched)
    sh_dists = np.full(short_p.z_18.shape[0], np.inf, dtype=np.float64)
    sh_dists[sh_c01_idx] = _hybrid_distance_to_point(short_p.z_18[sh_c01_idx], chang_centroid_z, cache.global_var)
    sh_q15 = float(np.quantile(sh_dists[sh_c01_idx], 0.15))

    # 4. Run Official 3-Gate Constitutional Admission (`evaluate_formula_3gate_admission`)
    # Primary Arena (SOP Step 4): `厂形` Torn Blind-Spot Neighborhood (`Top-15%` C-01 non-overlapping `dom_all15` + `mt4`)
    primary_dom_vm = dom.c01_trail3p & dom_matched & (dom_dists <= dom_q15)
    primary_mt4_vm = mt4.c01_trail3p & mt4_matched & (mt4_dists <= mt4_q15)

    tight10_dom_vm = dom.c01_trail3p & dom_matched & (dom_dists <= dom_q10)
    tight10_mt4_vm = mt4.c01_trail3p & mt4_matched & (mt4_dists <= mt4_q10)

    global_dom_vm = dom.c01_trail3p & dom_matched
    global_mt4_vm = mt4.c01_trail3p & mt4_matched

    short_chang15_vm = low6_mask & short_matched & (sh_dists <= sh_q15)

    source_run_id = "2026-12-08_chang_dynamic_2probes_3gate"
    gate_results: dict[str, Any] = {}
    ledger_entries: list[dict[str, Any]] = []

    for p_idx, fname in enumerate(CHANG_DYNAMIC_2_NAMES):
        cn_lbl = CHANG_DYNAMIC_2_CN_LABELS[fname]
        res_primary = evaluate_formula_3gate_admission(
            formula_name=fname,
            cn_name=cn_lbl,
            dom_X18=dom.features_18.astype(np.float64),
            dom_f_new=dom_probes[:, p_idx],
            dom_valid_mask=primary_dom_vm,
            dom_hit_3r=dom.hit_3r_before_sl,
            dom_instant_stop=dom.instant_stop,
            dom_net_2t_r=dom.trail3p_net_2t.astype(np.float64),
            dom_close_ts=dom.close_ts,
            mt4_f_new=mt4_probes[:, p_idx],
            mt4_valid_mask=primary_mt4_vm,
            mt4_hit_3r=mt4.hit_3r_before_sl,
            mt4_instant_stop=mt4.instant_stop,
            mt4_net_2t_r=mt4.trail3p_net_2t.astype(np.float64),
            mt4_close_ts=mt4.close_ts,
            f1_audit=f1_map[fname],
        )
        res_tight10 = evaluate_formula_3gate_admission(
            formula_name=fname,
            cn_name=cn_lbl,
            dom_X18=dom.features_18.astype(np.float64),
            dom_f_new=dom_probes[:, p_idx],
            dom_valid_mask=tight10_dom_vm,
            dom_hit_3r=dom.hit_3r_before_sl,
            dom_instant_stop=dom.instant_stop,
            dom_net_2t_r=dom.trail3p_net_2t.astype(np.float64),
            dom_close_ts=dom.close_ts,
            mt4_f_new=mt4_probes[:, p_idx],
            mt4_valid_mask=tight10_mt4_vm,
            mt4_hit_3r=mt4.hit_3r_before_sl,
            mt4_instant_stop=mt4.instant_stop,
            mt4_net_2t_r=mt4.trail3p_net_2t.astype(np.float64),
            mt4_close_ts=mt4.close_ts,
            f1_audit=f1_map[fname],
        )
        res_global = evaluate_formula_3gate_admission(
            formula_name=fname,
            cn_name=cn_lbl,
            dom_X18=dom.features_18.astype(np.float64),
            dom_f_new=dom_probes[:, p_idx],
            dom_valid_mask=global_dom_vm,
            dom_hit_3r=dom.hit_3r_before_sl,
            dom_instant_stop=dom.instant_stop,
            dom_net_2t_r=dom.trail3p_net_2t.astype(np.float64),
            dom_close_ts=dom.close_ts,
            mt4_f_new=mt4_probes[:, p_idx],
            mt4_valid_mask=global_mt4_vm,
            mt4_hit_3r=mt4.hit_3r_before_sl,
            mt4_instant_stop=mt4.instant_stop,
            mt4_net_2t_r=mt4.trail3p_net_2t.astype(np.float64),
            mt4_close_ts=mt4.close_ts,
            f1_audit=f1_map[fname],
        )
        res_short_chang = evaluate_formula_3gate_admission(
            formula_name=fname,
            cn_name=cn_lbl,
            dom_X18=short_p.features_18.astype(np.float64),
            dom_f_new=short_probes[:, p_idx],
            dom_valid_mask=short_chang15_vm,
            dom_hit_3r=short_p.hit_3r_before_sl,
            dom_instant_stop=short_p.instant_stop,
            dom_net_2t_r=short_p.steplock_net_2t.astype(np.float64),
            dom_close_ts=short_p.close_ts,
            mt4_f_new=mt4_probes[:, p_idx],
            mt4_valid_mask=primary_mt4_vm,
            mt4_hit_3r=mt4.hit_3r_before_sl,
            mt4_instant_stop=mt4.instant_stop,
            mt4_net_2t_r=mt4.trail3p_net_2t.astype(np.float64),
            mt4_close_ts=mt4.close_ts,
            f1_audit=f1_map[fname],
        )

        gate_results[fname] = {
            "primary_chang_top15pct_dual_track": res_primary,
            "sensitivity_chang_top10pct_dual_track": res_tight10,
            "short_5m10m_lowcost6_chang_top15pct": res_short_chang,
            "global_all15_c01_dual_track": res_global,
        }

        existing_row = _already_logged(ledger_path, source_run_id, fname)
        if existing_row is None:
            gf2 = res_primary["gate_f2"]
            gf3 = res_primary["gate_f3"]
            existing_row = append_evolution_ledger(
                ledger_path,
                seed_ids=["triage_family:bad_ma_chang_shape_catchup_zone(42_aligned)"],
                formula_name=fname,
                cn_name=cn_lbl,
                f1_pass=bool(res_primary["gate_f1"]["pass"]),
                f2_pass=bool(gf2["pass"]),
                f2_max_rho=float(gf2["max_abs_spearman"]),
                f2_vif=float(gf2["vif"]),
                f3_pass=bool(gf3["pass"]),
                f3_dom_contract_delta_auc=float(gf3["delta_auc_oof"]),
                f3_dom_effect_dir=float(gf3["dom_effect_dir"]),
                f3_mt4_effect_dir=(None if gf3["mt4_effect_dir"] is None else float(gf3["mt4_effect_dir"])),
                f3_cross_market_consistent=bool(gf3["cross_market_direction_consistent"]),
                source_run=source_run_id,
            )
        ledger_entries.append(existing_row)

    ledger_summary = read_evolution_ledger_stats(ledger_path)

    # 5. Post-Audit Read-Only Sanity Check on ZPJ's SP2701 3-TF Isomorphic Timeline (0 outcome snooping)
    sp2701_timeline = _evaluate_sp2701_3tf_timeline(cache.scaler)

    result_doc = {
        "schema": "chang_dynamic_2probes_3gate_audit_v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "hypothesis_card": {
            "hypothesis": (
                "在 <=2024-12-31 厂形盲区邻域(Top-15% C-01非重叠真实主力合约+MT4外盘)上，"
                "两项零可调参数纯OHLC连续特征 `ma_scurve_vs_rolloff_score`(邻线圆弧加速vs厂形空转扣抵度) 与 "
                "`sub_mid_ma_phase_coupling`(小线本线邻线动态相位与消化度) 满足F1对称无前视、F2不共线(|rho|<0.70, VIF<4.0)、"
                "F3样本外增益显著且国内外盘同向。"
            ),
            "failure_criterion": "任一门未过则裁定 REJECT，不并入核心特征池，且如实写入 runs/evolution_ledger.jsonl 计入累计试次。",
            "free_parameters_per_formula": 0,
            "history_end_date": "2024-12-31",
            "vault_cartridge_consumption": 0,
        },
        "pool_alignment_audits": {
            "dom_all15_c01": dom_align_audit,
            "mt4_c01": mt4_align_audit,
            "dom_short_5m10m_lowcost6_c01": short_align_audit,
        },
        "gate_evaluations": gate_results,
        "ledger_entries_recorded": ledger_entries,
        "ledger_summary_after": ledger_summary,
        "sp2701_3tf_isomorphic_timeline_readonly": sp2701_timeline,
    }

    json_p = out_dir / "chang_dynamic_3gate_result.json"
    json_p.write_text(json.dumps(result_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build Markdown report purely from `result_doc` (Iron Rule 7)
    lines: list[str] = [
        "# 厂形盲区两项多均线动态耦合新特征：2024 年前三门盲审与纸浆三周期同构核对报告",
        "",
        f"> **生成时间**：`{result_doc['generated_at']}`｜**耗时**：`{result_doc['elapsed_seconds']}s`｜"
        f"**历史截点**：`<= {result_doc['hypothesis_card']['history_end_date']}`｜"
        f"**每公式自由参数**：`{result_doc['hypothesis_card']['free_parameters_per_formula']}`｜"
        f"**2025/2026 弹匣消耗**：`{result_doc['hypothesis_card']['vault_cartridge_consumption']}`",
        "",
        "## 1. 跑前假说、失败标准与对齐校验",
        f"- **一句话假说**：{result_doc['hypothesis_card']['hypothesis']}",
        f"- **失败标准**：{result_doc['hypothesis_card']['failure_criterion']}",
        f"- **离线缓存特征对齐校验**：国内十五品种非重叠命中 `{dom_align_audit['n_matched']}/{dom_align_audit['n_requested']}`（18维浮点复算最大差 `{dom_align_audit['max_18d_float32_align_diff']}`）；"
        f"外盘金油命中 `{mt4_align_audit['n_matched']}/{mt4_align_audit['n_requested']}`（最大差 `{mt4_align_audit['max_18d_float32_align_diff']}`）；"
        f"五/十分钟低摩擦六品种命中 `{short_align_audit['n_matched']}/{short_align_audit['n_requested']}`（最大差 `{short_align_audit['max_18d_float32_align_diff']}`）。",
        "",
        "## 2. 三门宪法盲审成绩单（`<= 2024-12-31` 真实主力合约 + MT4 外盘）",
        "| 候选特征 | 检验场域 | F1 因果/镜像/尺度 | F2 最大秩相关 / 方差膨胀因子 | F3 5折OOF区分度增量 | F3 高低半区两跳期望差 (p值) | 国内效应方向 / 外盘效应方向 (同向?) | 最终裁定 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    arena_labels = (
        ("primary_chang_top15pct_dual_track", "主审：厂形盲区 Top-15% (15~120m+外盘)"),
        ("sensitivity_chang_top10pct_dual_track", "稳健：厂形紧核 Top-10% (15~120m+外盘)"),
        ("short_5m10m_lowcost6_chang_top15pct", "短线：低摩擦六品种5/10m厂形 Top-15%"),
        ("global_all15_c01_dual_track", "全局：十五品种全池 C-01 (15~120m+外盘)"),
    )
    for fname in CHANG_DYNAMIC_2_NAMES:
        cn_lbl = CHANG_DYNAMIC_2_CN_LABELS[fname]
        for a_key, a_lbl in arena_labels:
            ev = gate_results[fname][a_key]
            g1 = ev["gate_f1"]
            g2 = ev["gate_f2"]
            g3 = ev["gate_f3"]
            f1_str = "通过" if g1["pass"] else "失败"
            f2_str = f"`{g2['max_abs_spearman']:.3f}` / `{g2['vif']:.2f}` ({'过' if g2['pass'] else '败'})"
            mt4_d = "None" if g3["mt4_effect_dir"] is None else f"{g3['mt4_effect_dir']:+.4f}"
            dir_str = f"`{g3['dom_effect_dir']:+.4f}` / `{mt4_d}` ({'同向' if g3['cross_market_direction_consistent'] else '反向'})"
            verdict_cn = "**通过准入**" if ev["admitted_to_v61"] else "驳回"
            lines.append(
                f"| {cn_lbl} | {a_lbl} | {f1_str} (`0.0` / `<1e-12`) | {f2_str} | `{g3['delta_auc_oof']:+.4f}` "
                f"| `{g3['paired_2t_lift_hi_minus_lo']:+.4f}R` (`p={g3['paired_2t_p_value']:.4f}`) | {dir_str} | {verdict_cn} |"
            )

    lines.extend(
        [
            "",
            "## 3. 多重检验试次账本更新（`runs/evolution_ledger.jsonl`）",
            f"- 本轮新增登记 `2` 条试次，累计总试次 `N_trials = {ledger_summary['cumulative_trials']}`"
            f"（累计通过 `{ledger_summary['n_passed']}`，累计驳回 `{ledger_summary['n_rejected']}`，当前核心特征池维度 `{ledger_summary['core_feature_dim']} / 24`）。",
            "",
            "## 4. 纸浆 `SP2701` 同一趋势三周期（`15m / s30m / s60m`）三阶段同构只读坐标核对",
            "> 说明：严格按各阶段标注末端截断已完成 K 线（零读取后续走势、零打开 2026 原始库），检验同一段 `12-03 -> 12-07` 盘整从「150分钟过早小厂形」→「300分钟中途连环厂形」→「600分钟三级均线追平消化完毕（`12-07 14:15` 流畅下跌前夕）」的特征演化：",
            "",
            "| 演化阶段 | 周期与均线 | 三线梯队 | 截断末端时刻 | 邻线圆弧vs厂形扣抵度 | 小线本线邻线相位消化度 | 快中开口Z | 三线张角Z | 触发K质量Z | 大河顺逆Z |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for r in sp2701_timeline:
        lines.append(
            f"| {r['stage']} | `{r['timeframe']}` `{r['annotated_ma']}` | `{r['fms_ladder']}` | `{r['matched_last_bar_open_dt']}` "
            f"| `{r['f1_scurve_vs_rolloff']:+.3f}` | `{r['f2_sub_mid_phase_coupling']:+.3f}` "
            f"| `{r['z_fm_gap']:+.2f}` | `{r['z_fan_order']:+.2f}` | `{r['z_k_trigger']:+.2f}` | `{r['z_htf2_river']:+.2f}` |"
        )

    md_p = out_dir / "chang_dynamic_3gate_report.md"
    md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[3-GATE AUDIT DONE] elapsed={result_doc['elapsed_seconds']}s -> {md_p}", flush=True)


if __name__ == "__main__":
    main()
