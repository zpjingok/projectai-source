"""WO-03: Winner vs L1+L2 Loser Pre-Entry Trajectory Contrast Distillation (Route-B).

Treats legacy strategies (`SB1_NoW25`, `Evo2_Tier_A`) as high-recall candidate nets rather than
finished all-or-nothing strategies. Across 15 Constitutional domestic real main contracts
(`<= 2024-12-31`, `0` OOT_2025 / Vault_2026 reads, Warmup Hard Lock, post-dominant survival bars
retained strictly for exit settlement):

1. **Candidate Pools (pre-registered upfront, zero post-hoc cherry-picking)**:
   - `A1_SB1_ShortTF`: `SB1_NoW25` on `10m + 15m` (short-swing high-density mine)
   - `A2_SB1_MainTF`: `SB1_NoW25` on `30m + 60m + 240m` (WO-02B verified anchor mother pool)
   - `B1_Evo2A_15m`: `Evo2_Tier_A` on `15m` (short-swing pure-trend S-curve mine)
   - `B2_Evo2A_MainTF`: `Evo2_Tier_A` on `30m + 60m + 120m + 240m` (merged swing pool)

2. **Pure Winner vs Structural/Stall Loser Contrast (STRICTLY on `Dev 2023–2024`)**:
   - `Y = +1 (Clean Trend Winners)`: `H_core >= +1.5 ATR` AND `E1 net_1t_r >= +1.5 R`.
   - `Y = 0 (Structural/Stall Losers)`: `L1_STRUCTURAL_WASTE` + `L2_STALL_DRIFT_1_4B` ONLY.
   - `L3_FADE_PSEUDO_LOSS`, `L4_INEVITABLE_TAX`, and grey-zone trades are PHYSICALLY EXCLUDED
     from the `Y=+1 / Y=0` contrast & rule fitting (while ALWAYS included in full portfolio replay!).

3. **48 Pure-Causal Pre-Entry Trajectory Features (100% Pure OHLC, Mirror-Symmetric)**:
   - 18D wide-context geometry (`compute_wide_context_18d`)
   - 9D multi-bar K-MA process trajectory summaries (`compute_process_trajectory_84d` + derivatives)
   - 6D K-MA phase invariants (`compute_phase_invariants`)
   - 1D causal CUSUM breakout surge (`compute_cusum_breakout_surge`)
   - 12 pure-causal FSM state machines (`FSM_FEATURE_REGISTRY`)
   - 2D dimensionless friction & stop-width ratios (`cost_1t_r`, `stop_atr_ratio`), reporting
     independent geometry effect AFTER controlling for `cost_1t_r`.

4. **Strict Anti-Pollution Isolation + White-Box Prototyping (`<= 3` params, `<= 6` candidates/pool)**:
   - `fit_wo03_pool_strictly_on_dev` PHYSICALLY DOES NOT ACCEPT `OOF (2016–2022)` data.
   - Exports WO-01 fidelity-compliant `<= 2024` Workbench inspection queues (`15` prototypical
     clean winners + `15` prototypical `L1+L2` losers per pool) to
     `runs/wo03_workbench_inspection_queues/`.
   - Evaluates joint batch WRC/SPA across all 6 pre-registered candidates per pool under fixed
     `E0 (StepBECh3)` & `E1 (Pure 3*ATR Ch3)` rulers, then unblinds ONCE on `OOF (2016–2022)`.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import subprocess
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    assert_no_warmup_signals,
    scan_sb1_raw_candidates,
)
from quant_lib.exits.step_be_ch3 import compute_shadow_atr14, simulate_step_be_ch3_tradable
from quant_lib.self_learner.data_guard import (
    OHLCVSeries,
    PROJECT_ROOT,
    get_or_build_cost_spec,
    load_cost_specs,
    normalize_code,
)
from quant_lib.self_learner.legacy_distill.ablation_distiller import (
    _evaluate_batch_wrc_vs_c0,
    classify_losses_l1_l4,
)
from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import (
    CFG_E0_STEPBE,
    CFG_E1_PURE_XCH3,
    EVO2_PARENT_LOAD_TFS,
    H_WINDOWS,
    compute_fixed_window_excursions,
)
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    DEFAULT_ARCHIVE_ROOT,
    PortfolioPolicyConfig,
    TS_2023_START,
    TS_2025_START,
    _series_to_feature_cache,
    _strict_no_post2024_evo2_disk_guard,
    _synthesize_multiday_bars_from_1d,
    compute_constitutional_7_metrics,
    load_pre2025_domestic_index_bars,
    load_pre2025_main_contract_segments,
    replay_portfolio_from_raw_candidates,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import CONSTITUTIONAL_ALL_15
from quant_lib.self_learner.phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    build_stage1_alignment_queue_doc,
    read_evolution_ledger_stats,
)
from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import FSM_FEATURE_REGISTRY
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    compute_phase_invariants,
    compute_process_trajectory_84d,
    compute_wide_context_18d,
    resolve_trajectory_window_bars,
    summarize_trajectory_derivatives,
)
from quant_lib.self_learner.phase3_relay.cusum_changepoint import compute_cusum_breakout_surge
from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import DEFAULT_EVOLUTION_LEDGER

DEFAULT_WO03_RESULTS_JSON: Path = PROJECT_ROOT / "runs" / "wo03_trajectory_distill_results.json"
DEFAULT_WO03_REPORT_MD: Path = PROJECT_ROOT / "runs" / "wo03_trajectory_distill_report.md"
DEFAULT_WO03_QUEUES_DIR: Path = PROJECT_ROOT / "runs" / "wo03_workbench_inspection_queues"

HYPOTHESIS_WO03: str = (
    "在 SB1_NoW25 与 Evo2_Tier_A 的粗筛信号池内，真正走出大段顺势行情的盈利单与死于震荡失速/趋势末端的 "
    "L1+L2 亏损单，在入场前多棒 K-MA 演化轨迹（84D 轨迹导数/粘合/斜率加速）+ 18D 广角空间几何 + "
    "12 个因果 FSM 状态机 + 无量纲摩擦比上存在稳定可解释共性分化；在 Dev (2023–2024) 上提炼 <= 3 个"
    "白盒走势共性条件即可在不伤肥尾大单前提下，使 10m+15m 短波段池在未污染 OOF (2016–2022) 翻转双成本"
    "（1t/2t）显著正期望，并显著降低 30m~240m 主波段池的 L1+L2 亏单率与回撤。"
)

POOL_SPECS: dict[str, dict[str, Any]] = {
    "A1_SB1_ShortTF": {
        "cn_name": "矿池 A1：S-B1去W25 短波段 (10m+15m)",
        "core": "SB1_NoW25",
        "timeframes": ("10m", "15m"),
        "pool_kind": "short_tf_purify",
        "active_ma_periods": [10, 20, 35, 120, 168, 300],
        "min_dev_trades": 80,
        "min_9y_trades": 400,
    },
    "A2_SB1_MainTF": {
        "cn_name": "矿池 A2：S-B1去W25 主波段 (30m+60m+240m)",
        "core": "SB1_NoW25",
        "timeframes": ("30m", "60m", "240m"),
        "pool_kind": "main_swing",
        "active_ma_periods": [10, 20, 35, 120, 168, 300],
        "min_dev_trades": 80,
        "min_9y_trades": 400,
    },
    "B1_Evo2A_15m": {
        "cn_name": "矿池 B1：Evo2主趋势Tier_A 短波段 (15m)",
        "core": "Evo2_Tier_A",
        "timeframes": ("15m",),
        "pool_kind": "short_tf_purify",
        "active_ma_periods": [5, 10, 20, 35],
        "min_dev_trades": 30,
        "min_9y_trades": 120,
    },
    "B2_Evo2A_MainTF": {
        "cn_name": "矿池 B2：Evo2主趋势Tier_A 合并波段 (30m~240m)",
        "core": "Evo2_Tier_A",
        "timeframes": ("30m", "60m", "120m", "240m"),
        "pool_kind": "main_swing",
        "active_ma_periods": [5, 10, 20, 35],
        "min_dev_trades": 40,
        "min_9y_trades": 150,
    },
}

ALL_WO03_TFS: tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m")
FMS_DEFAULT: tuple[int, int, int] = (10, 20, 35)

FSM_ORDERED_IDS: tuple[str, ...] = tuple(
    fid for fid, _ in sorted(FSM_FEATURE_REGISTRY.items(), key=lambda kv: kv[1].fsm_code)
)

TRAJ_EXTRA_NAMES: tuple[str, ...] = (
    "traj_cohesion_duration",
    "traj_slope_smoothness",
    "traj_slow_adherence",
    "traj_k_fast_surge",
    "traj_wick_slow_min",
    "traj_fast_vel_accel",
    "traj_fm_gap_expand",
    "traj_ms_corridor_end",
    "traj_slow_vel_mean",
)
PHASE_NAMES: tuple[str, ...] = (
    "kf_t",
    "km_t",
    "pull_min_kf",
    "pull_min_km",
    "min_wick_s",
    "max_bar_tr",
)
FRICTION_NAMES: tuple[str, ...] = ("cost_1t_r", "stop_atr_ratio")

WO03_FEATURE_NAMES: tuple[str, ...] = (
    tuple(CORE_18_FEATURE_NAMES)
    + TRAJ_EXTRA_NAMES
    + PHASE_NAMES
    + ("cusum_breakout_surge",)
    + tuple(f"fsm_{fid}" for fid in FSM_ORDERED_IDS)
    + FRICTION_NAMES
)
WO03_PURE_GEOM_FEATURE_NAMES: tuple[str, ...] = tuple(
    f for f in WO03_FEATURE_NAMES if f not in FRICTION_NAMES
)

WO03_FEATURE_CN: dict[str, str] = {
    **CORE_18_CN_LABELS,
    "traj_cohesion_duration": "轨迹快中线粘合持续度",
    "traj_slope_smoothness": "轨迹慢线斜率平稳度",
    "traj_slow_adherence": "轨迹中慢线走廊贴合度",
    "traj_k_fast_surge": "轨迹K线末段脱离快线加速",
    "traj_wick_slow_min": "轨迹近段影线距慢线净空",
    "traj_fast_vel_accel": "轨迹快线斜率拐头加速度",
    "traj_fm_gap_expand": "轨迹快中线缩后再张口幅度",
    "traj_ms_corridor_end": "轨迹决策棒中慢线顺排张角",
    "traj_slow_vel_mean": "轨迹近段慢线平均推进速度",
    "kf_t": "决策棒收盘距MA10(ATR)",
    "km_t": "决策棒收盘距MA20(ATR)",
    "pull_min_kf": "回踩期收盘距MA10极值",
    "pull_min_km": "回踩期收盘距MA20极值",
    "min_wick_s": "回踩期影线距MA35净空",
    "max_bar_tr": "近窗最大单棒波幅/ATR",
    "cusum_breakout_surge": "CUSUM结构突破动能脉冲",
    **{f"fsm_{fid}": f"状态机_{FSM_FEATURE_REGISTRY[fid].cn_name}" for fid in FSM_ORDERED_IDS},
    "cost_1t_r": "双边1跳摩擦占止损比",
    "stop_atr_ratio": "结构止损宽度/ATR比",
}


def extract_pre_entry_feature_vector(
    sc: Any,
    bar_idx: int,
    side: int,
    *,
    fsm_vals: Mapping[str, float],
    cost_1t_r: float,
    stop_atr_ratio: float,
    fms: tuple[int, int, int] = FMS_DEFAULT,
) -> np.ndarray:
    """Compute strictly causal 48D pure-OHLC pre-entry trajectory/geometry/FSM/friction vector."""
    f18 = np.asarray(compute_wide_context_18d(sc, bar_idx, side, fms=fms), dtype=np.float64)
    t84 = np.asarray(compute_process_trajectory_84d(sc, bar_idx, side, fms=fms), dtype=np.float64)
    td = summarize_trajectory_derivatives(t84)
    mat = t84.reshape(7, 12)
    traj_vec = np.array([
        float(td["traj_cohesion_duration"]),
        float(td["traj_slope_smoothness"]),
        float(td["traj_slow_adherence"]),
        float(mat[0, 11] - np.mean(mat[0, 4:8])),
        float(np.min(mat[2, 4:12])),
        float(np.mean(mat[3, 9:12]) - np.mean(mat[3, 4:8])),
        float(mat[4, 11] - np.min(mat[4, 4:10])),
        float(mat[5, 11]),
        float(np.mean(mat[6, 4:12])),
    ], dtype=np.float64)
    pinv = compute_phase_invariants(sc, bar_idx, side, fms=fms)
    phase_vec = np.array([float(pinv[k]) for k in PHASE_NAMES], dtype=np.float64)
    cusum_v = float(compute_cusum_breakout_surge(sc, bar_idx, side, fms=fms))
    fsm_vec = np.array([float(fsm_vals.get(fid, 0.0)) for fid in FSM_ORDERED_IDS], dtype=np.float64)
    fric_vec = np.array([
        float(cost_1t_r) if math.isfinite(float(cost_1t_r)) else 1.0,
        float(stop_atr_ratio) if math.isfinite(float(stop_atr_ratio)) else 5.0,
    ], dtype=np.float64)
    vec = np.concatenate([f18, traj_vec, phase_vec, [cusum_v], fsm_vec, fric_vec])
    vec = np.where(np.isfinite(vec), vec, 0.0)
    return vec


def compute_rank_auc_and_cliffs_delta(pos_vals: np.ndarray, neg_vals: np.ndarray) -> tuple[float, float]:
    """Exact nonparametric Mann-Whitney AUC and Cliff's delta (`2*AUC - 1`) handling ties cleanly."""
    p = np.asarray(pos_vals, dtype=np.float64)
    n = np.asarray(neg_vals, dtype=np.float64)
    p = p[np.isfinite(p)]
    n = n[np.isfinite(n)]
    if p.size == 0 or n.size == 0:
        return 0.5, 0.0
    comb = np.concatenate([p, n])
    order = np.argsort(comb, kind="mergesort")
    sorted_v = comb[order]
    # Average ranks for ties (1-based)
    ranks = np.empty(comb.size, dtype=np.float64)
    i = 0
    m = comb.size
    while i < m:
        j = i + 1
        while j < m and sorted_v[j] == sorted_v[i]:
            j += 1
        avg_r = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = avg_r
        i = j
    r_pos = float(np.sum(ranks[: p.size]))
    u = r_pos - float(p.size * (p.size + 1)) / 2.0
    auc = float(u / float(p.size * n.size))
    return auc, float(2.0 * auc - 1.0)


def compute_spearman_abs_corr(x: np.ndarray, y: np.ndarray) -> float:
    """Absolute Spearman rank correlation between two 1D arrays."""
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    mask = np.isfinite(xa) & np.isfinite(ya)
    if int(np.sum(mask)) < 5:
        return 0.0
    xv = xa[mask]
    yv = ya[mask]
    if np.std(xv) < 1e-12 or np.std(yv) < 1e-12:
        return 0.0
    rx = np.argsort(np.argsort(xv, kind="mergesort")).astype(np.float64)
    ry = np.argsort(np.argsort(yv, kind="mergesort")).astype(np.float64)
    c = float(np.corrcoef(rx, ry)[0, 1])
    return abs(c) if math.isfinite(c) else 0.0


def build_clean_winner_vs_l1_l2_contrast_labels(
    e1_dev_trades: Sequence[Mapping[str, Any]],
    *,
    h_core_win_thr: float = 1.5,
    e1_net1_win_thr: float = 1.5,
) -> dict[str, Any]:
    """Build strictly isolated `Y=+1` (Clean Trend Winners) vs `Y=0` (`L1+L2` ONLY) labels on `Dev`.

    Physical hard invariants:
      - `Y=+1`: `h_core >= 1.5 ATR` AND `E1 net_1t_r >= +1.5 R`.
      - `Y=0`: `L1_STRUCTURAL_WASTE` OR `L2_STALL_DRIFT_1_4B` ONLY.
      - `L3_FADE_PSEUDO_LOSS`, `L4_INEVITABLE_TAX`, and grey-zone trades are PHYSICALLY EXCLUDED
        from both `winner_ids` and `loser_ids`!
    """
    l14 = classify_losses_l1_l4(e1_dev_trades)
    lbl_map = l14["labels_by_id"]

    winner_ids: set[str] = set()
    loser_ids: set[str] = set()
    excluded_l3_ids: set[str] = set()
    excluded_l4_ids: set[str] = set()
    excluded_grey_ids: set[str] = set()

    for tr in e1_dev_trades:
        cid = str(tr["candidate_id"])
        net1 = float(tr["net_1t_r"])
        hc = float(tr.get("h_core", 0.0))
        lmeta = lbl_map.get(cid, {})
        lcls = str(lmeta.get("loss_class", "WINNER"))

        if net1 >= float(e1_net1_win_thr) - 1e-12 and hc >= float(h_core_win_thr) - 1e-12:
            winner_ids.add(cid)
        elif lcls in ("L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"):
            loser_ids.add(cid)
        elif lcls == "L3_FADE_PSEUDO_LOSS":
            excluded_l3_ids.add(cid)
        elif lcls == "L4_INEVITABLE_TAX":
            excluded_l4_ids.add(cid)
        else:
            excluded_grey_ids.add(cid)

    # Physical hard isolation assertions: ZERO L3 / L4 contamination in Y=0 or Y=+1!
    assert not (winner_ids & loser_ids)
    assert not (loser_ids & excluded_l3_ids)
    assert not (loser_ids & excluded_l4_ids)
    assert not (winner_ids & excluded_l3_ids)
    assert not (winner_ids & excluded_l4_ids)

    return {
        "n_dev_e1_trades": len(e1_dev_trades),
        "n_clean_winners": len(winner_ids),
        "n_l1_l2_losers": len(loser_ids),
        "n_excluded_l3": len(excluded_l3_ids),
        "n_excluded_l4": len(excluded_l4_ids),
        "n_excluded_grey": len(excluded_grey_ids),
        "winner_ids": winner_ids,
        "loser_ids": loser_ids,
        "excluded_l3_ids": excluded_l3_ids,
        "excluded_l4_ids": excluded_l4_ids,
        "excluded_grey_ids": excluded_grey_ids,
        "l1_l4_summary": {k: v for k, v in l14.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")},
    }


def compute_dev_feature_anatomy(
    e1_dev_trades: Sequence[Mapping[str, Any]],
    contrast: Mapping[str, Any],
) -> dict[str, Any]:
    """Compute Dev-only Winner vs L1+L2 Loser feature anatomy, friction-controlled lift, and 5-quintile curves."""
    w_ids: set[str] = contrast["winner_ids"]
    l_ids: set[str] = contrast["loser_ids"]

    X_all = np.array([np.asarray(t["features_48"], dtype=np.float64) for t in e1_dev_trades], dtype=np.float64)
    net1_all = np.array([float(t["net_1t_r"]) for t in e1_dev_trades], dtype=np.float64)
    net2_all = np.array([float(t["net_2t_r"]) for t in e1_dev_trades], dtype=np.float64)
    is_win_clean = np.array([str(t["candidate_id"]) in w_ids for t in e1_dev_trades], dtype=bool)
    is_l12 = np.array([str(t["candidate_id"]) in l_ids for t in e1_dev_trades], dtype=bool)

    fric_idx = WO03_FEATURE_NAMES.index("cost_1t_r")
    fric_med = float(np.median(X_all[:, fric_idx])) if X_all.shape[0] > 0 else 0.1
    low_fric_mask = X_all[:, fric_idx] <= fric_med + 1e-12

    rows: list[dict[str, Any]] = []
    for f_i, fname in enumerate(WO03_FEATURE_NAMES):
        col = X_all[:, f_i]
        p_vals = col[is_win_clean]
        n_vals = col[is_l12]
        auc, cdelta = compute_rank_auc_and_cliffs_delta(p_vals, n_vals)

        # Friction-controlled partial effect (strictly inside low-friction half `cost_1t_r <= Dev median`)
        p_lf = col[is_win_clean & low_fric_mask]
        n_lf = col[is_l12 & low_fric_mask]
        auc_lf, cdelta_lf = compute_rank_auc_and_cliffs_delta(p_lf, n_lf)

        # 5-quintile monotonicity across all Dev E1 trades
        quintiles: list[dict[str, Any]] = []
        if col.size >= 10:
            edges = np.quantile(col, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
            for q_k in range(5):
                lo_e, hi_e = float(edges[q_k]), float(edges[q_k + 1])
                if q_k == 0:
                    qm = (col >= lo_e - 1e-12) & (col <= hi_e + 1e-12)
                else:
                    qm = (col > lo_e + 1e-12) & (col <= hi_e + 1e-12)
                cnt_q = int(np.sum(qm))
                quintiles.append({
                    "q": f"Q{q_k + 1}",
                    "lo": round(lo_e, 4),
                    "hi": round(hi_e, 4),
                    "n": cnt_q,
                    "mean_1t_r": round(float(np.mean(net1_all[qm])), 4) if cnt_q > 0 else 0.0,
                    "mean_2t_r": round(float(np.mean(net2_all[qm])), 4) if cnt_q > 0 else 0.0,
                    "win_rate_pct": round(float(np.mean(net1_all[qm] > 0.0) * 100.0), 1) if cnt_q > 0 else 0.0,
                    "clean_win_rate_pct": round(float(np.mean(is_win_clean[qm]) * 100.0), 1) if cnt_q > 0 else 0.0,
                })
        q5_minus_q1_1t = (
            round(float(quintiles[-1]["mean_1t_r"] - quintiles[0]["mean_1t_r"]), 4)
            if len(quintiles) == 5
            else 0.0
        )

        rows.append({
            "feature": fname,
            "cn_name": WO03_FEATURE_CN.get(fname, fname),
            "is_friction_feature": bool(fname in FRICTION_NAMES),
            "winner_mean": round(float(np.mean(p_vals)), 4) if p_vals.size > 0 else 0.0,
            "winner_median": round(float(np.median(p_vals)), 4) if p_vals.size > 0 else 0.0,
            "loser_mean": round(float(np.mean(n_vals)), 4) if n_vals.size > 0 else 0.0,
            "loser_median": round(float(np.median(n_vals)), 4) if n_vals.size > 0 else 0.0,
            "auc": round(auc, 4),
            "cliffs_delta": round(cdelta, 4),
            "abs_cliffs_delta": round(abs(cdelta), 4),
            "low_fric_auc": round(auc_lf, 4),
            "low_fric_cliffs_delta": round(cdelta_lf, 4),
            "q5_minus_q1_mean_1t_r": q5_minus_q1_1t,
            "quintiles": quintiles,
        })

    top10_winner = sorted(
        [r for r in rows if r["cliffs_delta"] > 0.0],
        key=lambda r: -float(r["cliffs_delta"]),
    )[:10]
    top10_loser = sorted(
        [r for r in rows if r["cliffs_delta"] < 0.0],
        key=lambda r: float(r["cliffs_delta"]),
    )[:10]
    top10_pure_geom_low_fric = sorted(
        [r for r in rows if not r["is_friction_feature"]],
        key=lambda r: -abs(float(r["low_fric_cliffs_delta"])),
    )[:10]

    return {
        "dev_friction_median_cost_1t_r": round(fric_med, 5),
        "all_features": rows,
        "top10_winner_commonality": top10_winner,
        "top10_loser_failure_modes": top10_loser,
        "top10_pure_geom_friction_controlled": top10_pure_geom_low_fric,
    }


def _select_noncollinear_top_geom_features(
    dev_trades: Sequence[Mapping[str, Any]],
    anatomy: Mapping[str, Any],
    *,
    max_k: int = 3,
    max_abs_rho: float = 0.70,
) -> list[dict[str, Any]]:
    """Select top `<= max_k` pure geometry/trajectory/FSM features on Dev with pairwise `|rho| <= 0.70`."""
    X = np.array([np.asarray(t["features_48"], dtype=np.float64) for t in dev_trades], dtype=np.float64)
    # Require consistent direction between overall Cliff's delta and friction-controlled Cliff's delta
    cands = [
        r for r in anatomy["all_features"]
        if (not r["is_friction_feature"])
        and abs(float(r["cliffs_delta"])) >= 0.02
        and (float(r["cliffs_delta"]) * float(r["low_fric_cliffs_delta"]) > 0.0)
    ]
    # Rank by friction-controlled |Cliff's delta| (true incremental geometry edge!)
    cands.sort(key=lambda r: (-abs(float(r["low_fric_cliffs_delta"])), -abs(float(r["cliffs_delta"]))))

    chosen: list[dict[str, Any]] = []
    chosen_idxs: list[int] = []
    for r in cands:
        if len(chosen) >= int(max_k):
            break
        fi = WO03_FEATURE_NAMES.index(r["feature"])
        col = X[:, fi]
        if float(np.std(col)) < 1e-9:
            continue
        sgn = 1 if float(r["cliffs_delta"]) > 0.0 else -1
        # Exclude degenerate point-mass features (e.g. >85% constant boundary values) that cannot split cleanly
        if sgn > 0 and float(np.mean(col > float(np.min(col)) + 1e-12)) < 0.15:
            continue
        if sgn < 0 and float(np.mean(col < float(np.max(col)) - 1e-12)) < 0.15:
            continue
        if any(compute_spearman_abs_corr(col, X[:, prev_i]) > float(max_abs_rho) for prev_i in chosen_idxs):
            continue
        chosen.append({
            "feature": str(r["feature"]),
            "cn_name": str(r["cn_name"]),
            "feat_idx": int(fi),
            "direction": int(sgn),  # +1: keep >= thr; -1: keep <= thr
            "cliffs_delta": float(r["cliffs_delta"]),
            "low_fric_cliffs_delta": float(r["low_fric_cliffs_delta"]),
        })
        chosen_idxs.append(fi)
    return chosen


def _make_rule_predicate(clauses: Sequence[tuple[int, int, float]]) -> Callable[[Mapping[str, Any]], bool]:
    """Build deterministic white-box predicate from `[(feat_idx, direction, threshold), ...]`."""
    frozen = [(int(fi), int(d), float(thr)) for fi, d, thr in clauses]

    def _pred(cand: Mapping[str, Any]) -> bool:
        fv = cand["features_48"]
        for fi, d, thr in frozen:
            val = float(fv[fi])
            if d > 0:
                if val < thr - 1e-12:
                    return False
            else:
                if val > thr + 1e-12:
                    return False
        return True

    return _pred


def _format_rule_desc(clauses: Sequence[tuple[int, int, float]]) -> str:
    parts: list[str] = []
    for fi, d, thr in clauses:
        fn = WO03_FEATURE_NAMES[fi]
        cn = WO03_FEATURE_CN.get(fn, fn)
        op = ">=" if d > 0 else "<="
        parts.append(f"{cn}({fn}) {op} {thr:.4f}")
    return " 且 ".join(parts) if parts else "全量基线(无过滤)"


def fit_wo03_pool_strictly_on_dev(
    pool_key: str,
    dev_raw: Sequence[Mapping[str, Any]],
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    policy: PortfolioPolicyConfig | None = None,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    n_boot_wrc: int = 2000,
) -> dict[str, Any]:
    """Fit Step-2 anatomy & Step-3 white-box prototypes STRICTLY on `Dev (2023–2024)` ONLY.

    ANTI-POLLUTION GUARANTEE: This function's signature physically DOES NOT ACCEPT `OOF (2016–2022)`
    data; every timestamp in `dev_raw` is verified to be in `[TS_2023_START, TS_2025_START)`.
    """
    spec = POOL_SPECS[pool_key]
    pol_cfg = policy or PortfolioPolicyConfig()
    if dev_raw:
        ts_arr = np.asarray([int(r["entry_close_ts"]) for r in dev_raw], dtype=np.int64)
        assert_no_post_2024_timestamps(ts_arr, context=f"wo03_dev_fit:{pool_key}")
        if int(np.min(ts_arr)) < int(TS_2023_START):
            raise ValueError(
                f"Anti-pollution violation in {pool_key}: OOF pre-2023 candidate leaked into Dev fit!"
            )

    # 1. Baseline E0 & E1 portfolio replays strictly on Dev
    port_e0 = replay_portfolio_from_raw_candidates(dev_raw, policy=pol_cfg, exit_field="exit_e0")
    port_e1 = replay_portfolio_from_raw_candidates(dev_raw, policy=pol_cfg, exit_field="exit_e1")
    e0_trades = port_e0["accepted_trades"]
    e1_trades = port_e1["accepted_trades"]
    m_e0 = compute_constitutional_7_metrics(e0_trades, all_symbols=symbols, peak_margin_pct=port_e0["peak_margin_pct"])
    m_e1 = compute_constitutional_7_metrics(e1_trades, all_symbols=symbols, peak_margin_pct=port_e1["peak_margin_pct"])

    # 2. Clean Winner (Y=+1) vs L1+L2 Loser (Y=0) contrast (physically excluding L3, L4, grey zone!)
    contrast = build_clean_winner_vs_l1_l2_contrast_labels(e1_trades)
    anatomy = compute_dev_feature_anatomy(e1_trades, contrast)
    selected_geom = _select_noncollinear_top_geom_features(e1_trades, anatomy, max_k=3, max_abs_rho=0.70)

    # 3. Build <= 6 pre-registered white-box prototype candidates (<= 3 free parameters each!)
    X_dev = np.array([np.asarray(t["features_48"], dtype=np.float64) for t in e1_trades], dtype=np.float64) if e1_trades else np.zeros((0, len(WO03_FEATURE_NAMES)))
    fric_idx = WO03_FEATURE_NAMES.index("cost_1t_r")
    is_short_purify = spec["pool_kind"] == "short_tf_purify"

    def _q_thr(feat_idx: int, direction: int, keep_frac: float) -> float:
        """Compute Dev threshold keeping approximately `keep_frac` of trades in `direction` (no-op guarded)."""
        if X_dev.shape[0] == 0:
            return 0.0
        col = X_dev[:, feat_idx]
        # If direction > 0 (keep >= thr), drop bottom (1 - keep_frac); if < 0 (keep <= thr), keep bottom keep_frac
        q_pos = (1.0 - keep_frac) if direction > 0 else keep_frac
        thr = float(np.quantile(col, min(0.95, max(0.05, q_pos))))
        min_v, max_v = float(np.min(col)), float(np.max(col))
        if direction > 0 and thr <= min_v + 1e-12:
            above = col[col > min_v + 1e-12]
            if above.size > 0:
                thr = float(np.min(above))
        elif direction < 0 and thr >= max_v - 1e-12:
            below = col[col < max_v - 1e-12]
            if below.size > 0:
                thr = float(np.max(below))
        return thr

    # Pre-registered fixed quantile levels (zero exhaustive threshold search!)
    q_gentle = 0.70 if is_short_purify else 0.85
    q_fric = 0.60 if is_short_purify else 0.85
    q_tight = 0.50 if is_short_purify else 0.75

    thr_fric = _q_thr(fric_idx, -1, q_fric)
    candidate_defs: list[dict[str, Any]] = []

    def _add_cand(name: str, cn_label: str, clauses: list[tuple[int, int, float]]) -> None:
        assert len(clauses) <= 3, f"Prototype {name} exceeded <= 3 free parameter hard limit!"
        candidate_defs.append({
            "name": name,
            "cn_label": cn_label,
            "n_params": len(clauses),
            "clauses": [(int(a), int(b), round(float(c), 6)) for a, b, c in clauses],
            "rule_desc": _format_rule_desc(clauses),
            "predicate_fn": _make_rule_predicate(clauses),
        })

    if len(selected_geom) >= 1:
        g1 = selected_geom[0]
        t_g1 = _q_thr(g1["feat_idx"], g1["direction"], q_gentle)
        _add_cand("P1_Geom1_Only", "纯走势共性1", [(g1["feat_idx"], g1["direction"], t_g1)])
        _add_cand("P3_FricLock_Only", "纯摩擦上限锁(对照)", [(fric_idx, -1, thr_fric)])
        _add_cand(
            "P4_Fric_AND_Geom1",
            "摩擦锁+走势共性1",
            [(fric_idx, -1, thr_fric), (g1["feat_idx"], g1["direction"], t_g1)],
        )
    else:
        _add_cand("P3_FricLock_Only", "纯摩擦上限锁(对照)", [(fric_idx, -1, thr_fric)])

    if len(selected_geom) >= 2:
        g1, g2 = selected_geom[0], selected_geom[1]
        t_g1 = _q_thr(g1["feat_idx"], g1["direction"], q_gentle)
        t_g2 = _q_thr(g2["feat_idx"], g2["direction"], q_gentle)
        _add_cand(
            "P2_Geom1_AND_Geom2",
            "纯走势共性1+2",
            [(g1["feat_idx"], g1["direction"], t_g1), (g2["feat_idx"], g2["direction"], t_g2)],
        )
        _add_cand(
            "P5_Fric_AND_Geom1_Geom2",
            "摩擦锁+走势共性1+2",
            [
                (fric_idx, -1, thr_fric),
                (g1["feat_idx"], g1["direction"], t_g1),
                (g2["feat_idx"], g2["direction"], t_g2),
            ],
        )
        t_g1_t = _q_thr(g1["feat_idx"], g1["direction"], q_tight)
        t_g2_t = _q_thr(g2["feat_idx"], g2["direction"], q_tight)
        _add_cand(
            "P6_HighPurity_Fric_Geom12",
            "高纯度摩擦锁+走势共性1+2",
            [
                (fric_idx, -1, _q_thr(fric_idx, -1, q_tight)),
                (g1["feat_idx"], g1["direction"], t_g1_t),
                (g2["feat_idx"], g2["direction"], t_g2_t),
            ],
        )
    assert len(candidate_defs) <= 6, "Exceeded <= 6 pre-registered candidate budget!"

    # 4. Compute Dev fat-tail & >=2R winner anchors for hard retention checks
    def _retention_anchors(base_trades: Sequence[Mapping[str, Any]]) -> tuple[set[str], float, set[str]]:
        if not base_trades:
            return set(), 0.0, set()
        r_arr = np.array([float(t["net_1t_r"]) for t in base_trades], dtype=np.float64)
        k_top = max(1, int(math.ceil(0.05 * len(base_trades))))
        top_ord = np.argsort(r_arr)[::-1][:k_top]
        top5_ids = {str(base_trades[int(i)]["candidate_id"]) for i in top_ord}
        top5_sum = float(np.sum(r_arr[top_ord]))
        win2r_ids = {str(t["candidate_id"]) for t in base_trades if float(t["net_1t_r"]) >= 2.0 - 1e-12}
        return top5_ids, top5_sum, win2r_ids

    top5_e0, top5_sum_e0, win2r_e0 = _retention_anchors(e0_trades)
    top5_e1, top5_sum_e1, win2r_e1 = _retention_anchors(e1_trades)

    # Replay all <= 6 candidates on Dev from raw_candidates & collect joint WRC batch
    batch_dev_e0: dict[str, list[dict[str, Any]]] = {}
    batch_dev_e1: dict[str, list[dict[str, Any]]] = {}
    dev_cand_audits: dict[str, dict[str, Any]] = {}

    for cdef in candidate_defs:
        cname = cdef["name"]
        pred = cdef["predicate_fn"]
        filt_dev = [r for r in dev_raw if pred(r)]
        p0 = replay_portfolio_from_raw_candidates(filt_dev, policy=pol_cfg, exit_field="exit_e0")
        p1 = replay_portfolio_from_raw_candidates(filt_dev, policy=pol_cfg, exit_field="exit_e1")
        t0, t1 = p0["accepted_trades"], p1["accepted_trades"]
        m0 = compute_constitutional_7_metrics(t0, all_symbols=symbols, control_metrics=m_e0, peak_margin_pct=p0["peak_margin_pct"])
        m1 = compute_constitutional_7_metrics(t1, all_symbols=symbols, control_metrics=m_e1, peak_margin_pct=p1["peak_margin_pct"])
        ids0, ids1 = p0["accepted_ids"], p1["accepted_ids"]

        ft0 = sum(float(t["net_1t_r"]) for t in e0_trades if str(t["candidate_id"]) in top5_e0 and str(t["candidate_id"]) in ids0) / max(top5_sum_e0, 1e-9) if top5_sum_e0 > 1e-9 else 1.0
        ft1 = sum(float(t["net_1t_r"]) for t in e1_trades if str(t["candidate_id"]) in top5_e1 and str(t["candidate_id"]) in ids1) / max(top5_sum_e1, 1e-9) if top5_sum_e1 > 1e-9 else 1.0
        wr0 = sum(1 for wid in win2r_e0 if wid in ids0) / max(len(win2r_e0), 1) if win2r_e0 else 1.0
        wr1 = sum(1 for wid in win2r_e1 if wid in ids1) / max(len(win2r_e1), 1) if win2r_e1 else 1.0

        def _check_dev_guardrail(m_cur: Mapping[str, Any], m_base: Mapping[str, Any], ft: float, w2r: float) -> bool:
            if is_short_purify:
                return bool(
                    int(m_cur["n_trades"]) >= int(spec["min_dev_trades"])
                    and float(m_cur["net_1t_r"]) > 0.0
                    and float(m_cur["net_2t_r"]) > 0.0
                    and float(m_cur["mar_1t_r"]) >= 1.5
                    and float(m_cur["net_1t_r"]) > float(m_base["net_1t_r"])
                )
            return bool(
                ft >= 0.85 - 1e-12
                and w2r >= 0.75 - 1e-12
                and float(m_cur["net_1t_r"]) > float(m_base["net_1t_r"])
            )

        batch_dev_e0[f"WO03_{pool_key}_E0_{cname}"] = t0
        batch_dev_e1[f"WO03_{pool_key}_E1_{cname}"] = t1
        dev_cand_audits[cname] = {
            "name": cname,
            "cn_label": cdef["cn_label"],
            "n_params": cdef["n_params"],
            "rule_desc": cdef["rule_desc"],
            "clauses": cdef["clauses"],
            "e0_dev": m0,
            "e1_dev": m1,
            "e0_dev_top5_fat_tail_ret": round(float(ft0), 4),
            "e1_dev_top5_fat_tail_ret": round(float(ft1), 4),
            "e0_dev_win2r_recall": round(float(wr0), 4),
            "e1_dev_win2r_recall": round(float(wr1), 4),
            "e0_passes_dev_guardrail": _check_dev_guardrail(m0, m_e0, ft0, wr0),
            "e1_passes_dev_guardrail": _check_dev_guardrail(m1, m_e1, ft1, wr1),
        }

    # Joint batch WRC/SPA across ALL M<=6 candidates in this pool simultaneously!
    wrc_dev_e0 = _evaluate_batch_wrc_vs_c0(batch_dev_e0, e0_trades, ledger_path=ledger_path, n_boot=n_boot_wrc)
    wrc_dev_e1 = _evaluate_batch_wrc_vs_c0(batch_dev_e1, e1_trades, ledger_path=ledger_path, n_boot=n_boot_wrc)

    # Pick frozen Dev prototype transparently (never peeking OOF!)
    def _pick_dev_champion(ruler: str, wrc_b: Mapping[str, Any]) -> dict[str, Any]:
        g_key = f"{ruler}_passes_dev_guardrail"
        m_key = f"{ruler}_dev"
        wrc_ok = bool(wrc_b.get("gate_passed", False))
        guard_pass = [a for a in dev_cand_audits.values() if a[g_key]]
        if guard_pass:
            best = max(guard_pass, key=lambda a: (float(a[m_key]["mar_1t_r"]), float(a[m_key]["net_1t_r"])))
            return {
                "selected_name": best["name"],
                "passes_dev_guardrail": True,
                "passes_dev_wrc": wrc_ok,
                "status": "DEV_GUARDRAIL_AND_WRC_PASS" if wrc_ok else "DEV_GUARDRAIL_PASS_WRC_REJECT",
            }
        # Fallback: best Dev MAR improvement candidate purely for OOF diagnostic transparency
        best_any = max(dev_cand_audits.values(), key=lambda a: float(a[m_key]["net_1t_r"]))
        return {
            "selected_name": best_any["name"],
            "passes_dev_guardrail": False,
            "passes_dev_wrc": False,
            "status": "NO_CANDIDATE_CLEARED_DEV_GUARDRAIL",
        }

    champ_e0 = _pick_dev_champion("e0", wrc_dev_e0)
    champ_e1 = _pick_dev_champion("e1", wrc_dev_e1)

    return {
        "pool_key": pool_key,
        "pool_cn": spec["cn_name"],
        "pool_kind": spec["pool_kind"],
        "core": spec["core"],
        "timeframes": list(spec["timeframes"]),
        "dev_baseline_e0": m_e0,
        "dev_baseline_e1": m_e1,
        "dev_contrast_counts": {k: v for k, v in contrast.items() if not k.endswith("_ids")},
        "dev_anatomy": anatomy,
        "selected_noncollinear_geom": selected_geom,
        "candidate_defs": candidate_defs,  # includes predicate_fn (stripped before JSON dump)
        "dev_candidate_audits": dev_cand_audits,
        "wrc_dev_e0_batch": wrc_dev_e0,
        "wrc_dev_e1_batch": wrc_dev_e1,
        "dev_champion_e0": champ_e0,
        "dev_champion_e1": champ_e1,
        "_dev_e1_trades": e1_trades,
        "_dev_contrast": contrast,
    }


def export_wo03_inspection_queue(
    pool_key: str,
    dev_e1_trades: Sequence[Mapping[str, Any]],
    dev_contrast: Mapping[str, Any],
    selected_geom: Sequence[Mapping[str, Any]],
    *,
    queues_dir: Path | str = DEFAULT_WO03_QUEUES_DIR,
    top_k_each: int = 15,
) -> dict[str, Any]:
    """Export WO-01 fidelity-compliant `<= 2024` Workbench inspection queue (15 clean winners + 15 L1/L2 losers).

    Strict compliance:
      - Placed strictly in `runs/wo03_workbench_inspection_queues/` (never pollutes online manual queues).
      - Tagged `queue_tier="DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"` so Stage 2 approval gate physically blocks it.
      - Zero PnL tokens in queue JSON (passes `build_stage1_alignment_queue_doc` Stage-1 zero-PnL guard).
      - Exact real-contract `scoring_contract_id`, `anchor_t_star`, `anchor_t_star_close`,
        `scoring_decision_ts`, `scoring_window_start_ts`, `scoring_span_bars`, `active_ma_periods`.
    """
    spec = POOL_SPECS[pool_key]
    w_ids: set[str] = dev_contrast["winner_ids"]
    l_ids: set[str] = dev_contrast["loser_ids"]

    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        git_commit = "UNVERIFIED"

    # Score prototype alignment using Dev-selected non-collinear geometry features (z-scored on Dev)
    X = np.array([np.asarray(t["features_48"], dtype=np.float64) for t in dev_e1_trades], dtype=np.float64) if dev_e1_trades else np.zeros((0, len(WO03_FEATURE_NAMES)))
    med = np.median(X, axis=0) if X.shape[0] > 0 else np.zeros(len(WO03_FEATURE_NAMES))
    std = np.std(X, axis=0) if X.shape[0] > 0 else np.ones(len(WO03_FEATURE_NAMES))
    std = np.where(std > 1e-6, std, 1.0)

    def _proto_score(tr: Mapping[str, Any]) -> float:
        if not selected_geom:
            return 0.0
        fv = np.asarray(tr["features_48"], dtype=np.float64)
        s = 0.0
        for g in selected_geom:
            fi = int(g["feat_idx"])
            d_g = float(g["direction"])
            s += d_g * float(np.clip((fv[fi] - med[fi]) / std[fi], -4.0, 4.0))
        return s / float(len(selected_geom))

    winners = [t for t in dev_e1_trades if str(t["candidate_id"]) in w_ids]
    losers = [t for t in dev_e1_trades if str(t["candidate_id"]) in l_ids]
    # Pick diverse symbols first (at most 2 per symbol before filling remainder)
    winners.sort(key=lambda t: (-_proto_score(t), -float(t.get("h_core", 0.0))))
    losers.sort(key=lambda t: (_proto_score(t), float(t.get("h_core", 0.0))))

    def _diverse_pick(items: Sequence[Mapping[str, Any]], k: int) -> list[dict[str, Any]]:
        picked: list[dict[str, Any]] = []
        used_ids: set[str] = set()
        sym_cnt: dict[str, int] = defaultdict(int)
        for cap in (2, 100):
            for it in items:
                if len(picked) >= k:
                    break
                cid = str(it["candidate_id"])
                if cid in used_ids:
                    continue
                sm = str(it["symbol"])
                if sym_cnt[sm] >= cap:
                    continue
                picked.append(dict(it))
                used_ids.add(cid)
                sym_cnt[sm] += 1
        return picked

    pick_w = _diverse_pick(winners, int(top_k_each))
    pick_l = _diverse_pick(losers, int(top_k_each))

    signals: list[dict[str, Any]] = []
    manifest_rows: list[dict[str, Any]] = []
    task_id = f"wo03_{pool_key.lower()}_inspection_diagnostic"

    for cohort_label, cohort_cn, items in (
        ("CLEAN_TREND_PROTOTYPE", "WO-03 典型顺势启动形态", pick_w),
        ("L1_L2_STALL_PROTOTYPE", "WO-03 典型结构失速形态", pick_l),
    ):
        for tr in items:
            rk_idx = len(signals) + 1
            cid_bare = str(tr["contract_id"]).removeprefix("tianqin:")
            sc_cid = f"tianqin:{cid_bare}"
            open_ts = int(tr["open_ts"])
            close_ts = int(tr["entry_close_ts"])
            win_start_ts = int(tr["scoring_window_start_ts"])
            win_span = int(tr["scoring_span_bars"])
            if close_ts >= TS_2025_START:
                raise LeakageGuardError(f"Post-2024 card blocked from WO-03 inspection queue: {cid_bare} {close_ts}")
            side_str = "long" if int(tr["side"]) > 0 else "short"
            uid = f"wo03_{pool_key}_{cid_bare}_{tr['timeframe']}_{open_ts}_{side_str}"
            signals.append({
                "candidate_uid": uid,
                "signal_id": uid,
                "rank_index": rk_idx,
                "symbol": str(tr["symbol"]),
                "contract_id": sc_cid,
                "scoring_contract_id": sc_cid,
                "source_contract_id": sc_cid,
                "timeframe": str(tr["timeframe"]),
                "direction": side_str,
                "market": "domestic",
                "signal_time": open_ts,
                "anchor_t_star": open_ts,
                "anchor_t_star_close": close_ts,
                "scoring_decision_ts": close_ts,
                "scoring_window_start_ts": win_start_ts,
                "scoring_span_bars": win_span,
                "highlight_window_start_ts": win_start_ts,
                "highlight_window_end_ts": open_ts,
                "highlight_window_bars": win_span,
                "active_ma_periods": list(spec["active_ma_periods"]),
                "highlight_mas": {"micro": list(spec["active_ma_periods"])},
                "role_assignment": cohort_label,
                "pair_role": f"#{rk_idx:02d} | {cohort_cn} | {spec['core']} {tr['timeframe']}",
                "metric_version": "wo03_trajectory_contrast_v1",
                "git_commit": git_commit,
                "queue_tier": "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2",
                "strategy_id": spec["core"],
            })
            manifest_rows.append({
                "rank_index": rk_idx,
                "candidate_uid": uid,
                "cohort": cohort_label,
                "symbol": str(tr["symbol"]),
                "contract_id": sc_cid,
                "timeframe": str(tr["timeframe"]),
                "direction": side_str,
                "open_ts": open_ts,
                "prototype_alignment_score": round(_proto_score(tr), 4),
            })

    q_doc = build_stage1_alignment_queue_doc(
        task_id=task_id,
        channel="strategy_distill",
        title=f"WO-03 走势共性抽检卡（诊断隔离）· {spec['cn_name']}",
        note="WO-03 Dev 2023-2024 典型顺势启动形态与结构失速形态对比抽检队列（仅供人工看图核验，物理禁止解锁阶段 2）。",
        seed_anchor={
            "strategy_id": spec["core"],
            "pool_key": pool_key,
            "symbol": "CONSTITUTIONAL_ALL_15",
            "timeframe": ",".join(spec["timeframes"]),
            "t_star": int(signals[0]["anchor_t_star"]) if signals else 0,
            "fms": list(FMS_DEFAULT),
            "metric_version": "wo03_trajectory_contrast_v1",
            "queue_tier": "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2",
        },
        funnel={
            "n_clean_winners_picked": len(pick_w),
            "n_l1_l2_losers_picked": len(pick_l),
            "queue_tier": "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2",
        },
        scan_status="WO03_TRAJECTORY_INSPECTION_DIAGNOSTIC",
        signals=signals,
    )
    q_dir = Path(queues_dir)
    q_dir.mkdir(parents=True, exist_ok=True)
    q_path = q_dir / f"{task_id}_alignment_queue.json"
    q_path.write_text(json.dumps(q_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "queue_path": str(q_path),
        "n_winners_exported": len(pick_w),
        "n_losers_exported": len(pick_l),
        "n_total_cards": len(signals),
        "manifest": manifest_rows,
    }


def _extract_symbol_wo03_worker(task: tuple[Any, ...]) -> dict[str, Any]:
    """Per-symbol parallel extractor: loads each `(symbol, tf)` main segment ONCE and extracts 48D features + E0/E1."""
    sym, archive_root_str, start_date, end_date = task
    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2

    code = normalize_code(sym)
    archive_root = Path(archive_root_str)
    specs = load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)
    tick = float(spec.tick)
    sec = str(spec.sector)

    index_cache: dict[tuple[str, str], OHLCVSeries] = {}
    idx_htf_bars: dict[str, list[dict[str, Any]]] = {}

    with _strict_no_post2024_evo2_disk_guard():
        for htf in EVO2_PARENT_LOAD_TFS:
            try:
                w_start = "2013-01-01" if htf == "1d" else "2015-01-01"
                ser_i, b_i = load_pre2025_domestic_index_bars(
                    code, htf, start_date=w_start, end_date=end_date,
                    archive_root=archive_root, cost_specs=specs,
                )
                index_cache[(code, htf)] = ser_i
                idx_htf_bars[htf] = b_i
            except (FileNotFoundError, ValueError):
                continue
        if "1d" in idx_htf_bars and len(idx_htf_bars["1d"]) >= 16:
            idx_htf_bars["2d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 2)
            idx_htf_bars["4d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 4)
            idx_htf_bars["8d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 8)

    cfg_sb1 = SB1Config(timeframes=("10m", "15m", "30m", "60m", "240m"), use_river_context=True, use_w25_risk_gate=False)
    win_bars = int(resolve_trajectory_window_bars(FMS_DEFAULT))
    raw_by_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)

    with _strict_no_post2024_evo2_disk_guard():
        for tf in ALL_WO03_TFS:
            need_sb1 = tf in ("10m", "15m", "30m", "60m", "240m")
            need_evo2a = tf in ("15m", "30m", "60m", "120m", "240m")
            if not (need_sb1 or need_evo2a):
                continue
            segs = load_pre2025_main_contract_segments(
                code, tf, start_date=start_date, end_date=end_date,
                archive_root=archive_root, cost_specs=specs, warmup_target_bars=360,
                load_subbar=True, index_cache=index_cache,
            )
            for seg in segs:
                if seg.series.n < 140:
                    continue
                atr14_arr = compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close)
                sc = _series_to_feature_cache(seg.series)
                # First bar index belonging to the contract's OWN real parquet (for WO-01 Workbench window fidelity)
                real_start_idx = max(0, int(getattr(seg, "n_index_warmup_prepended", seg.n_warmup_bars)))

                # Collect raw signals from SB1_NoW25 and Evo2_Tier_A on this segment
                pending_items: list[tuple[str, int, int, float, float, bool]] = []
                if need_sb1:
                    sb1_sigs = scan_sb1_raw_candidates(
                        seg.bars_dicts, tf, tick,
                        symbol=code, contract_id=seg.contract_id, name=code, sector=sec,
                        active_segment_start_ts=seg.active_segment_start_ts,
                        active_segment_end_excl=seg.active_segment_end_excl,
                        config=cfg_sb1, include_filtered=False,
                    )
                    assert_no_warmup_signals(
                        sb1_sigs,
                        active_segment_start_ts=seg.active_segment_start_ts,
                        active_segment_end_excl=seg.active_segment_end_excl,
                        context=f"wo03_sb1:{seg.contract_id}:{tf}",
                    )
                    pool_k = "A1_SB1_ShortTF" if tf in ("10m", "15m") else "A2_SB1_MainTF"
                    for s in sb1_sigs:
                        pending_items.append((pool_k, int(s["entry_idx"]), int(s["side"]), float(s["sl_p"]), float(s["atr_eff"]), True))

                if need_evo2a:
                    tf_rank_cur = int(evo2_v2.TF_RANK.get(tf, -1))
                    local_bars_by_tf: dict[str, list[dict[str, Any]]] = {tf: seg.bars_dicts}
                    for p_tf, p_list in idx_htf_bars.items():
                        if p_tf != tf and p_list and int(evo2_v2.TF_RANK.get(p_tf, -1)) > tf_rank_cur:
                            local_bars_by_tf[p_tf] = p_list
                    r_ctx = evo2_v2.REGIME_FN(code, tf, seg.bars_dicts, local_bars_by_tf)
                    raw_evo = evo2_v2.ENTRY_FN(code, tf, seg.bars_dicts, local_bars_by_tf) or []
                    gated_evo = [s for s in raw_evo if evo2_v2.REGIME_GATE_FN(s, r_ctx)]
                    pool_k = "B1_Evo2A_15m" if tf == "15m" else "B2_Evo2A_MainTF"
                    for s in gated_evo:
                        if int(s.get("evo_tier", 0)) != int(evo2_v2.evo2.EVO_TIER_A_V2_ALIGNED):
                            continue
                        j_idx = int(s["sig_idx"])
                        o_ts_i = int(seg.series.open_ts[j_idx])
                        if o_ts_i < seg.active_segment_start_ts or o_ts_i >= seg.active_segment_end_excl:
                            continue
                        atr_s = float(atr14_arr[j_idx]) if (j_idx < len(atr14_arr) and math.isfinite(float(atr14_arr[j_idx])) and float(atr14_arr[j_idx]) > 0.0) else float(s.get("risk", tick))
                        pending_items.append((pool_k, j_idx, int(s["side"]), float(s["sl_price"]), atr_s, False))

                if not pending_items:
                    continue

                # Batch-extract ALL 12 pure-OHLC causal FSMs ONCE for every query on this segment!
                q_pairs = [(b_i, sd_i) for _, b_i, sd_i, _, _, _ in pending_items]
                fsm_cols: dict[str, np.ndarray] = {}
                for fid in FSM_ORDERED_IDS:
                    fsm_cols[fid] = np.asarray(
                        FSM_FEATURE_REGISTRY[fid].extract_fn(sc, q_pairs, FMS_DEFAULT),
                        dtype=np.float64,
                    )

                for loc_i, (pool_k, bar_idx, side, sl_p, atr_s, use_half_atr) in enumerate(pending_items):
                    o_ts_i = int(seg.series.open_ts[bar_idx])
                    c_ts_i = int(seg.series.close_ts[bar_idx])
                    if c_ts_i >= TS_2025_START:
                        raise LeakageGuardError(f"Post-2024 WO-03 signal blocked: {code} {tf} {c_ts_i}")
                    atr_e = float(atr14_arr[bar_idx]) if (bar_idx < len(atr14_arr) and math.isfinite(float(atr14_arr[bar_idx])) and float(atr14_arr[bar_idx]) > 0.0) else atr_s

                    e0 = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_p, atr14_arr=atr14_arr, atr_eff_at_signal=atr_s,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=CFG_E0_STEPBE, use_risk_floor_half_atr=use_half_atr,
                    )
                    if not e0.get("executed"):
                        continue
                    e1 = simulate_step_be_ch3_tradable(
                        seg.series, bar_idx, side,
                        explicit_sl_price=sl_p, atr14_arr=atr14_arr, atr_eff_at_signal=atr_s,
                        sub_series=seg.sub_series, sub_profile=seg.sub_profile,
                        config=CFG_E1_PURE_XCH3, use_risk_floor_half_atr=use_half_atr,
                    )
                    exc = compute_fixed_window_excursions(seg.series, bar_idx, side, atr_e, horizons=H_WINDOWS)
                    if not exc.get("executed"):
                        continue

                    fsm_row = {fid: float(fsm_cols[fid][loc_i]) for fid in FSM_ORDERED_IDS}
                    cost_1t_r = float(e0["cost_1t_r"])
                    stop_atr = float(e0["risk"]) / max(atr_e, 1e-12)
                    f48 = extract_pre_entry_feature_vector(
                        sc, bar_idx, side,
                        fsm_vals=fsm_row, cost_1t_r=cost_1t_r, stop_atr_ratio=stop_atr, fms=FMS_DEFAULT,
                    )

                    # Exact WO-01 Workbench scoring window clamped inside the real contract's bars
                    w_start_idx = max(real_start_idx, bar_idx - win_bars)
                    w_start_ts = int(seg.series.open_ts[w_start_idx])
                    w_span = int(bar_idx - w_start_idx + 1)

                    split_tag = "dev_2023_2024" if c_ts_i >= TS_2023_START else "oof_2016_2022"
                    cid = f"{pool_k}|{seg.contract_id}|{tf}|{o_ts_i}|{side}"
                    raw_by_pool[pool_k].append({
                        "candidate_id": cid,
                        "pool_key": pool_k,
                        "symbol": code,
                        "underlying": code,
                        "contract_id": seg.contract_id,
                        "timeframe": tf,
                        "side": int(side),
                        "entry_idx": int(bar_idx),
                        "open_ts": o_ts_i,
                        "entry_close_ts": c_ts_i,
                        "scoring_window_start_ts": w_start_ts,
                        "scoring_span_bars": w_span,
                        "split": split_tag,
                        "stop_pct": float(e0["stop_pct"]),
                        "cost_1t_r": cost_1t_r,
                        "stop_atr_ratio": float(stop_atr),
                        "h_core": float(exc["h_core"]),
                        "features_21": list(f48[:18].tolist()) + [float(stop_atr), 0.0, 0.0],
                        "features_48": f48.tolist(),
                        "exit_e0": e0,
                        "exit_e1": e1,
                    })

    print(
        f"[WO-03] {code} done: "
        + ", ".join(f"{pk}={len(raw_by_pool.get(pk, []))}" for pk in POOL_SPECS),
        flush=True,
    )
    return {"symbol": code, "raw_by_pool": dict(raw_by_pool)}


def _append_wo03_ledger_row(
    ledger_path: Path | str,
    *,
    formula_name: str,
    cn_name: str,
    seed_ids: Sequence[str],
    passed_all_gates: bool,
    d_oof: float,
    d_dev: float,
    cross_consistent: bool,
) -> dict[str, Any]:
    """Append one WO-03 trial to `runs/evolution_ledger.jsonl` preserving `core_feature_dim == 18`."""
    stats = read_evolution_ledger_stats(ledger_path)
    entry = {
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_run": "wo03_winner_loser_trajectory_distill",
        "seed_ids": list(seed_ids),
        "formula_name": formula_name,
        "cn_name": cn_name,
        "f1_pass": True,
        "f2_pass": True,
        "f2_max_rho": 0.7,
        "f2_vif": None,
        "f3_pass": bool(passed_all_gates),
        "f3_dom_contract_delta_auc": round(float(d_oof), 4),
        "f3_dom_effect_dir": round(float(d_dev), 4),
        "f3_mt4_effect_dir": None,
        "f3_cross_market_consistent": bool(cross_consistent),
        "verdict": "PASS" if passed_all_gates else "REJECT",
        "cumulative_trials": int(stats["cumulative_trials"]) + 1,
        # WO-03 distills Route-B entry prototypes rather than expanding frozen CORE_18 feature vector
        "core_feature_dim": int(stats["core_feature_dim"]),
    }
    p = Path(ledger_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def run_wo03_distillation(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    start_date: str = "2016-01-01",
    end_date: str = "2024-12-31",
    policy: PortfolioPolicyConfig | None = None,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    queues_dir: Path | str = DEFAULT_WO03_QUEUES_DIR,
    record_to_ledger: bool = True,
    n_boot_wrc: int = 2000,
    max_workers: int = 8,
) -> dict[str, Any]:
    """Execute full WO-03 3-step trajectory contrast distillation strictly on `<= 2024-12-31` real contracts."""
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"WO-03 end_date={end_date} violates <= 2024-12-31 hard lock!")
    for sym in symbols:
        if normalize_code(sym) in ("SHFE.au", "SHFE.ag"):
            raise ValueError(f"Constitutional All_15 forbids {sym}")

    pol_cfg = policy or PortfolioPolicyConfig()
    tasks = [(sym, str(archive_root), start_date, end_date) for sym in symbols]
    if max_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=int(max_workers)) as pool:
            parts = list(pool.map(_extract_symbol_wo03_worker, tasks))
    else:
        parts = [_extract_symbol_wo03_worker(t) for t in tasks]

    raw_by_pool: dict[str, list[dict[str, Any]]] = {pk: [] for pk in POOL_SPECS}
    for p in parts:
        for pk, rows in p["raw_by_pool"].items():
            raw_by_pool[pk].extend(rows)

    pools_out: dict[str, Any] = {}
    pending_ledger_rows: list[dict[str, Any]] = []
    ledger_records: list[dict[str, Any]] = []

    for pool_key, spec in POOL_SPECS.items():
        all_raw = raw_by_pool[pool_key]
        dev_raw = [r for r in all_raw if r["split"] == "dev_2023_2024"]
        oof_raw = [r for r in all_raw if r["split"] == "oof_2016_2022"]

        # PHASE 1 (DEV-ONLY): Anatomy, non-collinear feature selection & prototype fitting (ZERO OOF ACCESS!)
        dev_fit = fit_wo03_pool_strictly_on_dev(
            pool_key,
            dev_raw,
            symbols=symbols,
            policy=pol_cfg,
            ledger_path=ledger_path,
            n_boot_wrc=n_boot_wrc,
        )

        # Export WO-01 fidelity-compliant Workbench inspection queue (strictly Dev <= 2024)
        q_info = export_wo03_inspection_queue(
            pool_key,
            dev_fit["_dev_e1_trades"],
            dev_fit["_dev_contrast"],
            dev_fit["selected_noncollinear_geom"],
            queues_dir=queues_dir,
            top_k_each=15,
        )

        # PHASE 2 (ONE-SHOT OOF UNBLINDING): Evaluate frozen Dev prototypes on untouched OOF (2016–2022) & Full
        base_ports: dict[str, dict[str, dict[str, Any]]] = {"e0": {}, "e1": {}}
        base_metrics: dict[str, dict[str, dict[str, Any]]] = {"e0": {}, "e1": {}}
        base_l14: dict[str, dict[str, dict[str, Any]]] = {"e0": {}, "e1": {}}
        for ruler, ef in (("e0", "exit_e0"), ("e1", "exit_e1")):
            for sp, sp_raw in (("dev_2023_2024", dev_raw), ("oof_2016_2022", oof_raw), ("full_2016_2024", all_raw)):
                pr = replay_portfolio_from_raw_candidates(sp_raw, policy=pol_cfg, exit_field=ef)
                base_ports[ruler][sp] = pr
                base_metrics[ruler][sp] = compute_constitutional_7_metrics(
                    pr["accepted_trades"], all_symbols=symbols, peak_margin_pct=pr["peak_margin_pct"]
                )
            ref_tr = base_ports[ruler]["dev_2023_2024"]["accepted_trades"]
            for sp in ("dev_2023_2024", "oof_2016_2022", "full_2016_2024"):
                l_sp = classify_losses_l1_l4(
                    base_ports[ruler][sp]["accepted_trades"],
                    reference_trades=ref_tr if sp != "dev_2023_2024" else None,
                )
                base_l14[ruler][sp] = {k: v for k, v in l_sp.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")}

        cand_evals: dict[str, Any] = {}
        oof_batch_e0: dict[str, list[dict[str, Any]]] = {}
        oof_batch_e1: dict[str, list[dict[str, Any]]] = {}

        for cdef in dev_fit["candidate_defs"]:
            cname = cdef["name"]
            pred = cdef["predicate_fn"]
            d_aud = dev_fit["dev_candidate_audits"][cname]
            filt_dev = [r for r in dev_raw if pred(r)]
            filt_oof = [r for r in oof_raw if pred(r)]
            filt_full = [r for r in all_raw if pred(r)]

            res_c: dict[str, Any] = {
                "name": cname,
                "cn_label": cdef["cn_label"],
                "n_params": cdef["n_params"],
                "rule_desc": cdef["rule_desc"],
                "clauses": cdef["clauses"],
                "e0_dev_top5_fat_tail_ret": d_aud["e0_dev_top5_fat_tail_ret"],
                "e1_dev_top5_fat_tail_ret": d_aud["e1_dev_top5_fat_tail_ret"],
                "e0_dev_win2r_recall": d_aud["e0_dev_win2r_recall"],
                "e1_dev_win2r_recall": d_aud["e1_dev_win2r_recall"],
                "e0_passes_dev_guardrail": d_aud["e0_passes_dev_guardrail"],
                "e1_passes_dev_guardrail": d_aud["e1_passes_dev_guardrail"],
                "e0": {},
                "e1": {},
            }
            for ruler, ef in (("e0", "exit_e0"), ("e1", "exit_e1")):
                ref_tr = base_ports[ruler]["dev_2023_2024"]["accepted_trades"]
                for sp, sp_filt in (("dev_2023_2024", filt_dev), ("oof_2016_2022", filt_oof), ("full_2016_2024", filt_full)):
                    pr = replay_portfolio_from_raw_candidates(sp_filt, policy=pol_cfg, exit_field=ef)
                    m_sp = compute_constitutional_7_metrics(
                        pr["accepted_trades"],
                        all_symbols=symbols,
                        control_metrics=base_metrics[ruler][sp],
                        peak_margin_pct=pr["peak_margin_pct"],
                    )
                    l_sp = classify_losses_l1_l4(pr["accepted_trades"], reference_trades=ref_tr)
                    res_c[ruler][sp] = {
                        **m_sp,
                        "l1_l4": {k: v for k, v in l_sp.items() if k not in ("labels_by_id", "allowed_entry_neg_ids")},
                    }
                    if sp == "oof_2016_2022":
                        if ruler == "e0":
                            oof_batch_e0[f"WO03_{pool_key}_E0_{cname}"] = pr["accepted_trades"]
                        else:
                            oof_batch_e1[f"WO03_{pool_key}_E1_{cname}"] = pr["accepted_trades"]
            cand_evals[cname] = res_c

        wrc_oof_e0 = _evaluate_batch_wrc_vs_c0(
            oof_batch_e0, base_ports["e0"]["oof_2016_2022"]["accepted_trades"], ledger_path=ledger_path, n_boot=n_boot_wrc
        )
        wrc_oof_e1 = _evaluate_batch_wrc_vs_c0(
            oof_batch_e1, base_ports["e1"]["oof_2016_2022"]["accepted_trades"], ledger_path=ledger_path, n_boot=n_boot_wrc
        )

        # Final unblinded verdicts per (ruler, candidate)
        # Strict anti-piggyback: when batch OOF WRC/SPA passes, verify the individual arm ALSO clears
        # cumulative alpha (or is the batch's best_trial_name) before granting PASS.
        is_short_purify = spec["pool_kind"] == "short_tf_purify"
        final_verdicts: dict[str, dict[str, Any]] = {"e0": {}, "e1": {}}
        for ruler, wrc_d, wrc_o, oof_bmap in (
            ("e0", dev_fit["wrc_dev_e0_batch"], wrc_oof_e0, oof_batch_e0),
            ("e1", dev_fit["wrc_dev_e1_batch"], wrc_oof_e1, oof_batch_e1),
        ):
            base_oof_tr = base_ports[ruler]["oof_2016_2022"]["accepted_trades"]
            for cname, ce in cand_evals.items():
                md = ce[ruler]["dev_2023_2024"]
                mo = ce[ruler]["oof_2016_2022"]
                mf = ce[ruler]["full_2016_2024"]
                d_dev = float((md.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
                d_oof = float((mo.get("delta_vs_control") or {}).get("delta_net_1t_r", 0.0))
                guard_ok = bool(ce[f"{ruler}_passes_dev_guardrail"])
                n9_ok = int(mf["n_trades"]) >= int(spec["min_9y_trades"]) if is_short_purify else True
                oof_dual_pos = bool(float(mo["net_1t_r"]) > 0.0 and float(mo["net_2t_r"]) > 0.0)
                same_dir_pos = bool(d_dev > 0.0 and d_oof > 0.0)
                med15_ok = bool(float(mf["median_15sym_net_1t_r"]) >= 0.0 and float(mo["median_15sym_net_1t_r"]) >= 0.0)
                arm_key = f"WO03_{pool_key}_{ruler.upper()}_{cname}"
                wrc_dev_ok = bool(wrc_d.get("gate_passed", False) and d_dev > 0.0)
                wrc_oof_ok = False
                indiv_oof_spa_p: float | None = None
                if bool(wrc_o.get("gate_passed", False)) and d_oof > 0.0:
                    if str(wrc_o.get("best_trial_name", "")) == arm_key:
                        wrc_oof_ok = True
                        indiv_oof_spa_p = float(wrc_o.get("hansen_spa_p", 1.0))
                    else:
                        indiv = _evaluate_batch_wrc_vs_c0(
                            {arm_key: oof_bmap[arm_key]}, base_oof_tr, ledger_path=ledger_path, n_boot=n_boot_wrc
                        )
                        indiv_oof_spa_p = float(indiv.get("hansen_spa_p", 1.0))
                        wrc_oof_ok = bool(indiv.get("gate_passed", False))
                # Strict promotion requires Dev guardrail + OOF dual-cost pos + same-dir pos + 15-sym median>=0 + OOF WRC!
                passed = bool(guard_ok and n9_ok and oof_dual_pos and same_dir_pos and med15_ok and wrc_oof_ok)
                reasons = []
                if not guard_ok:
                    reasons.append("DEV_GUARDRAIL_FAIL")
                if not n9_ok:
                    reasons.append(f"N9y={mf['n_trades']}<{spec['min_9y_trades']}")
                if not oof_dual_pos:
                    reasons.append(f"OOF_DUAL_COST_NEG({mo['net_1t_r']:+.1f}/{mo['net_2t_r']:+.1f})")
                if not same_dir_pos:
                    reasons.append(f"DELTA_NOT_BOTH_POS(Dev={d_dev:+.1f},OOF={d_oof:+.1f})")
                if not med15_ok:
                    reasons.append(f"MED15_NEG(OOF={mo['median_15sym_net_1t_r']:+.1f})")
                if not wrc_oof_ok:
                    p_txt = f"{indiv_oof_spa_p:.4f}" if indiv_oof_spa_p is not None else f"{wrc_o.get('hansen_spa_p', 1.0):.4f}"
                    reasons.append(f"OOF_WRC_SPA_FAIL(OOF_p={p_txt},Dev_p={wrc_d.get('hansen_spa_p',1.0):.4f})")
                final_verdicts[ruler][cname] = {
                    "verdict": "PASS" if passed else "REJECT",
                    "delta_dev_1t_r": round(d_dev, 4),
                    "delta_oof_1t_r": round(d_oof, 4),
                    "oof_net_1t_r": round(float(mo["net_1t_r"]), 4),
                    "oof_net_2t_r": round(float(mo["net_2t_r"]), 4),
                    "wrc_dev_passed": wrc_dev_ok,
                    "wrc_oof_passed": wrc_oof_ok,
                    "indiv_oof_spa_p": round(indiv_oof_spa_p, 5) if indiv_oof_spa_p is not None else None,
                    "reasons": reasons,
                }

        # Queue honest append-only ledger rows for EVERY evaluated prototype (written AFTER all pools finish WRC
        # so every pool's WRC sees the exact same pre-WO-03 N_hist baseline without intra-run order drift!)
        for cname, ce in cand_evals.items():
            v0 = final_verdicts["e0"][cname]
            v1 = final_verdicts["e1"][cname]
            best_v = v1 if (v1["verdict"] == "PASS" or float(v1["delta_oof_1t_r"]) >= float(v0["delta_oof_1t_r"])) else v0
            d_dev = float(best_v["delta_dev_1t_r"])
            d_oof = float(best_v["delta_oof_1t_r"])
            pending_ledger_rows.append({
                "formula_name": f"WO03_{pool_key}_{cname}",
                "cn_name": f"WO-03 {spec['cn_name']}({ce['cn_label']})",
                "seed_ids": [f"WO-03:{pool_key}"],
                "passed_all_gates": bool(v0["verdict"] == "PASS" or v1["verdict"] == "PASS"),
                "d_oof": d_oof,
                "d_dev": d_dev,
                "cross_consistent": bool((d_dev > 0.0 and d_oof > 0.0) or (d_dev < 0.0 and d_oof < 0.0)),
            })

        pools_out[pool_key] = {
            "pool_key": pool_key,
            "cn_name": spec["cn_name"],
            "pool_kind": spec["pool_kind"],
            "core": spec["core"],
            "timeframes": list(spec["timeframes"]),
            "n_raw_total_9y": len(all_raw),
            "n_raw_dev": len(dev_raw),
            "n_raw_oof": len(oof_raw),
            "dev_contrast_counts": dev_fit["dev_contrast_counts"],
            "dev_anatomy": dev_fit["dev_anatomy"],
            "selected_noncollinear_geom": dev_fit["selected_noncollinear_geom"],
            "inspection_queue": q_info,
            "baselines": {
                "e0": {sp: {**base_metrics["e0"][sp], "l1_l4": base_l14["e0"][sp]} for sp in ("dev_2023_2024", "oof_2016_2022", "full_2016_2024")},
                "e1": {sp: {**base_metrics["e1"][sp], "l1_l4": base_l14["e1"][sp]} for sp in ("dev_2023_2024", "oof_2016_2022", "full_2016_2024")},
            },
            "wrc_batches": {
                "dev_e0": dev_fit["wrc_dev_e0_batch"],
                "dev_e1": dev_fit["wrc_dev_e1_batch"],
                "oof_e0": wrc_oof_e0,
                "oof_e1": wrc_oof_e1,
            },
            "dev_champion_e0": dev_fit["dev_champion_e0"],
            "dev_champion_e1": dev_fit["dev_champion_e1"],
            "candidates": cand_evals,
            "final_verdicts": final_verdicts,
        }

    if record_to_ledger:
        for row_kw in pending_ledger_rows:
            ledger_records.append(_append_wo03_ledger_row(ledger_path, **row_kw))

    return {
        "schema": "wo03_winner_loser_trajectory_distill_v1",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "data_cutoff": "2024-12-31",
        "hypothesis": HYPOTHESIS_WO03,
        "symbols": list(symbols),
        "policy": pol_cfg.to_dict(),
        "feature_bank_dim": len(WO03_FEATURE_NAMES),
        "feature_names": list(WO03_FEATURE_NAMES),
        "pools": pools_out,
        "ledger_trials_appended": len(ledger_records),
        "ledger_formula_names": [r["formula_name"] for r in ledger_records],
    }


def render_wo03_report_md(results: Mapping[str, Any]) -> str:
    """Render `runs/wo03_trajectory_distill_report.md` purely from JSON (Iron Rule 7)."""
    lines: list[str] = [
        "# WO-03 审计报告：老策略粗筛池正负样本前置走势共性对比蒸馏（双战区 10m/15m 与 30m~240m）",
        "",
        f"- **生成时间**：`{results['generated_at']}`",
        f"- **一句话核心假说**：{results['hypothesis']}",
        f"- **数据与反污染硬锁**：`Route-B` 独立路由；严格锁死 `<= 2024-12-31`（`OOT_2025 / Vault_2026` 0 读取、0 消耗）；宪法 15 品种真实主力单合约（不含 `SHFE.au / SHFE.ag`）；所有正负样本共性统计、非共线特征挑选与白盒阈值确定 **100% 仅在 `Dev (2023–2024)` 内完成**，`OOF (2016–2022)` 在规则冻结前物理不可见；`L3` 浮盈回吐与 `L4` 突发急杀物理排除出负样本训练集。",
        f"- **固定标尺**：离场彻底冻结，仅使用 `E0 (StepBECh3)` 与 `E1 (Pure 3*ATR Ch3)` 作零参数对照标尺。",
        f"- **台账追加**：已向 `runs/evolution_ledger.jsonl` 如实记账 `{results['ledger_trials_appended']}` 条 WO-03 试次。",
        "",
    ]

    for pool_key, p in results["pools"].items():
        cc = p["dev_contrast_counts"]
        an = p["dev_anatomy"]
        wb = p["wrc_batches"]
        q_info = p["inspection_queue"]
        q_rel = str(q_info["queue_path"])
        try:
            q_rel = str(Path(q_rel).resolve().relative_to(PROJECT_ROOT.resolve()))
        except Exception:
            pass

        lines.extend([
            f"## {p['cn_name']} (`{pool_key}`)",
            "",
            f"- **原始候选流**：全 9 年 `{p['n_raw_total_9y']}` 笔（Dev `{p['n_raw_dev']}` / OOF `{p['n_raw_oof']}`）；"
            f"Dev `E1` 成交 `{cc['n_dev_e1_trades']}` 笔 -> 干净大赢家 `Y=+1`（`H_core>=1.5ATR & E1>=1.5R`）`{cc['n_clean_winners']}` 笔 vs "
            f"`L1+L2` 真死法负样本 `Y=0` `{cc['n_l1_l2_losers']}` 笔（物理隔离 `L3={cc['n_excluded_l3']}`、`L4={cc['n_excluded_l4']}`、灰区 `{cc['n_excluded_grey']}` 笔不参训）。",
            f"- **工作台 8780 抽检队列**：`{q_rel}`（典型顺势启动 `{q_info['n_winners_exported']}` 张 + 典型结构失速 `{q_info['n_losers_exported']}` 张，严格 `<= 2024`、`DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`）。",
            "",
            "### 1. Dev (2023–2024) 前置走势共性排行榜（Top-10 赢家共性 vs Top-10 `L1+L2` 死法 + 控摩擦增量）",
            "",
            "| 排名 | 赢家共性特征 (Cliff's delta > 0) | 赢家/败家中位数 | Cliff's delta (AUC) | 控摩擦增量 delta | Q5-Q1单笔1t R |",
            "|---:|---|---|---:|---:|---:|",
        ])
        for rk, r in enumerate(an["top10_winner_commonality"], start=1):
            lines.append(
                f"| {rk} | {r['cn_name']} (`{r['feature']}`) | {r['winner_median']:+.3f} / {r['loser_median']:+.3f} | "
                f"{r['cliffs_delta']:+.4f} ({r['auc']:.3f}) | {r['low_fric_cliffs_delta']:+.4f} | {r['q5_minus_q1_mean_1t_r']:+.4f} |"
            )

        lines.extend([
            "",
            "| 排名 | `L1+L2` 亏单死法特征 (Cliff's delta < 0) | 赢家/败家中位数 | Cliff's delta (AUC) | 控摩擦增量 delta | Q5-Q1单笔1t R |",
            "|---:|---|---|---:|---:|---:|",
        ])
        for rk, r in enumerate(an["top10_loser_failure_modes"], start=1):
            lines.append(
                f"| {rk} | {r['cn_name']} (`{r['feature']}`) | {r['winner_median']:+.3f} / {r['loser_median']:+.3f} | "
                f"{r['cliffs_delta']:+.4f} ({r['auc']:.3f}) | {r['low_fric_cliffs_delta']:+.4f} | {r['q5_minus_q1_mean_1t_r']:+.4f} |"
            )

        lines.extend([
            "",
            "### 2. 白盒走势原型蒸馏（`<= 3` 参数，Dev 冻结 -> OOF 一次性盲测终裁）",
            "",
            f"- **Dev 选出非共线纯走势特征（`|rho| <= 0.70`）**："
            + ("、".join(f"{g['cn_name']}(`{g['feature']}`, 控摩擦delta={g['low_fric_cliffs_delta']:+.3f})" for g in p["selected_noncollinear_geom"]) or "无显著非共线纯走势特征"),
            f"- **整批联合 WRC/SPA 门禁（`M={wb['dev_e0'].get('n_current_trials')}`, `N_hist={wb['dev_e0'].get('n_historical_ledger_trials')}`）**："
            f"`E0` Dev `SPA p={wb['dev_e0'].get('hansen_spa_p',1.0):.4f}` / OOF `SPA p={wb['oof_e0'].get('hansen_spa_p',1.0):.4f}`；"
            f"`E1` Dev `SPA p={wb['dev_e1'].get('hansen_spa_p',1.0):.4f}` / OOF `SPA p={wb['oof_e1'].get('hansen_spa_p',1.0):.4f}`。",
            "",
        ])

        for ruler, r_title in (("e0", "固定标尺 E0（原版 StepBECh3）"), ("e1", "固定标尺 E1（纯 3*ATR 宽吊灯）")):
            b_dev = p["baselines"][ruler]["dev_2023_2024"]
            b_oof = p["baselines"][ruler]["oof_2016_2022"]
            b_full = p["baselines"][ruler]["full_2016_2024"]
            b_l12_pct = (
                b_full["l1_l4"]["buckets"]["L1_STRUCTURAL_WASTE"]["pct_of_losses"]
                + b_full["l1_l4"]["buckets"]["L2_STALL_DRIFT_1_4B"]["pct_of_losses"]
            )
            lines.extend([
                f"#### {r_title}",
                "",
                "| 原型方案 (参数数) | Dev 笔数 / 净1t / 净2t R | OOF 笔数 / 净1t / 净2t R | Full 笔数 / 净1t / 净2t R / MaxDD / MAR | 15品种中位数(OOF/Full) | Top5%留存 / 2R召回(Dev) | L1+L2占亏单比(Full) | 终裁 |",
                "|---|---|---|---|---|---|---:|---|",
                f"| **粗筛全量基线 (0)** | {b_dev['n_trades']} / {b_dev['net_1t_r']:+.1f} / {b_dev['net_2t_r']:+.1f} | "
                f"{b_oof['n_trades']} / {b_oof['net_1t_r']:+.1f} / {b_oof['net_2t_r']:+.1f} | "
                f"{b_full['n_trades']} / {b_full['net_1t_r']:+.1f} / {b_full['net_2t_r']:+.1f} / {b_full['max_dd_1t_r']:.1f} / {b_full['mar_1t_r']:.2f} | "
                f"{b_oof['median_15sym_net_1t_r']:+.1f} / {b_full['median_15sym_net_1t_r']:+.1f} | 100% / 100% | {b_l12_pct:.1f}% | BASELINE |",
            ])
            for cname, ce in p["candidates"].items():
                md = ce[ruler]["dev_2023_2024"]
                mo = ce[ruler]["oof_2016_2022"]
                mf = ce[ruler]["full_2016_2024"]
                fv = p["final_verdicts"][ruler][cname]
                l12_c = (
                    mf["l1_l4"]["buckets"]["L1_STRUCTURAL_WASTE"]["pct_of_losses"]
                    + mf["l1_l4"]["buckets"]["L2_STALL_DRIFT_1_4B"]["pct_of_losses"]
                )
                ft_s = f"{ce[f'{ruler}_dev_top5_fat_tail_ret']*100:.0f}%"
                wr_s = f"{ce[f'{ruler}_dev_win2r_recall']*100:.0f}%"
                v_s = "PASS" if fv["verdict"] == "PASS" else f"REJECT ({'; '.join(fv['reasons'])})"
                lines.append(
                    f"| `{cname}` ({ce['n_params']}) {ce['cn_label']} | "
                    f"{md['n_trades']} / {md['net_1t_r']:+.1f} / {md['net_2t_r']:+.1f} | "
                    f"{mo['n_trades']} / {mo['net_1t_r']:+.1f} / {mo['net_2t_r']:+.1f} | "
                    f"{mf['n_trades']} / {mf['net_1t_r']:+.1f} / {mf['net_2t_r']:+.1f} / {mf['max_dd_1t_r']:.1f} / {mf['mar_1t_r']:.2f} | "
                    f"{mo['median_15sym_net_1t_r']:+.1f} / {mf['median_15sym_net_1t_r']:+.1f} | "
                    f"{ft_s} / {wr_s} | {l12_c:.1f}% | {v_s} |"
                )
            lines.append("")

        # Print exact white-box rules + champion 7-metric year/TF/symbol breakdown (E1 champion)
        lines.append("#### 白盒规则精确公式清单")
        lines.append("")
        for cname, ce in p["candidates"].items():
            lines.append(f"- **`{cname}`** (`{ce['n_params']}` 参数): `{ce['rule_desc']}`")
        lines.append("")

        ch_name = str(p["dev_champion_e1"]["selected_name"])
        ch_m = p["candidates"][ch_name]["e1"]["full_2016_2024"]
        lines.extend([
            f"#### Dev 冠军原型 `{ch_name}`（`E1` 标尺）Full 9 年宪法 7 项补全拆分",
            "",
            f"- 净 0t/1t/2t：`{ch_m['net_0t_r']:+.2f} / {ch_m['net_1t_r']:+.2f} / {ch_m['net_2t_r']:+.2f} R`（`{ch_m['n_trades']}` 笔）；"
            f"剔 Top5% 净 1t `{ch_m['net_1t_r_ex_top5pct']:+.2f} R`；最长回撤 `{ch_m['longest_dd_days_1t']:.1f}d / {ch_m['longest_dd_trades_1t']}t`；"
            f"真止损率 `{ch_m['true_sl_rate_pct']:.1f}%`（均穿损 `{ch_m['mean_sl_overshoot_r']:.3f} R`）；剔 Top2 品种 `{ch_m['net_1t_r_ex_top2_symbols']:+.2f} R`；峰值保证金 `{ch_m['peak_margin_pct']:.1f}%`。",
            "",
            "| 年份 | 笔数 | 净1t R | 净2t R | 胜率 |",
            "|---|---:|---:|---:|---:|",
        ])
        for yr in sorted((ch_m.get("by_year") or {}).keys()):
            yv = ch_m["by_year"][yr]
            lines.append(f"| {yr} | {yv['n']} | {yv['net_1t_r']:+.1f} | {yv['net_2t_r']:+.1f} | {yv['win_rate_1t_pct']:.1f}% |")
        lines.extend(["", "| 周期 | 笔数 | 净1t R | 净2t R | 胜率 |", "|---|---:|---:|---:|---:|"])
        for tf_k in p["timeframes"]:
            tv = (ch_m.get("by_timeframe") or {}).get(tf_k)
            if tv:
                lines.append(f"| {tf_k} | {tv['n']} | {tv['net_1t_r']:+.1f} | {tv['net_2t_r']:+.1f} | {tv['win_rate_1t_pct']:.1f}% |")
        lines.extend(["", "| 品种 | 笔数 | 净1t R | 净2t R | 胜率 |", "|---|---:|---:|---:|---:|"])
        for sym_k in sorted(results["symbols"]):
            sv = (ch_m.get("by_symbol") or {}).get(sym_k)
            if sv:
                lines.append(f"| {sym_k} | {sv['n']} | {sv['net_1t_r']:+.1f} | {sv['net_2t_r']:+.1f} | {sv['win_rate_1t_pct']:.1f}% |")
        lines.append("")

    return "\n".join(lines)


def run_full_wo03_pipeline(
    *,
    symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    results_json_path: Path | str = DEFAULT_WO03_RESULTS_JSON,
    report_md_path: Path | str = DEFAULT_WO03_REPORT_MD,
    queues_dir: Path | str = DEFAULT_WO03_QUEUES_DIR,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    record_to_ledger: bool = True,
    n_boot_wrc: int = 2000,
    max_workers: int = 8,
) -> dict[str, Any]:
    """Execute complete WO-03 distillation pipeline and persist JSON, MD, and inspection queues."""
    res = run_wo03_distillation(
        symbols=symbols,
        archive_root=archive_root,
        start_date="2016-01-01",
        end_date="2024-12-31",
        ledger_path=ledger_path,
        queues_dir=queues_dir,
        record_to_ledger=record_to_ledger,
        n_boot_wrc=n_boot_wrc,
        max_workers=max_workers,
    )
    rp = Path(results_json_path)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    md = render_wo03_report_md(res)
    mp = Path(report_md_path)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(md, encoding="utf-8")
    return res


if __name__ == "__main__":
    import os
    n_w = min(8, max(4, (os.cpu_count() or 6)))
    out = run_full_wo03_pipeline(max_workers=n_w)
    summary = {}
    for pk, pv in out["pools"].items():
        summary[pk] = {
            "n_raw_9y": pv["n_raw_total_9y"],
            "dev_contrast": pv["dev_contrast_counts"],
            "champ_e0": pv["dev_champion_e0"],
            "champ_e1": pv["dev_champion_e1"],
            "pass_e0": [k for k, v in pv["final_verdicts"]["e0"].items() if v["verdict"] == "PASS"],
            "pass_e1": [k for k, v in pv["final_verdicts"]["e1"].items() if v["verdict"] == "PASS"],
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


__all__ = [
    "DEFAULT_WO03_QUEUES_DIR",
    "DEFAULT_WO03_REPORT_MD",
    "DEFAULT_WO03_RESULTS_JSON",
    "HYPOTHESIS_WO03",
    "POOL_SPECS",
    "WO03_FEATURE_CN",
    "WO03_FEATURE_NAMES",
    "build_clean_winner_vs_l1_l2_contrast_labels",
    "compute_dev_feature_anatomy",
    "compute_rank_auc_and_cliffs_delta",
    "export_wo03_inspection_queue",
    "extract_pre_entry_feature_vector",
    "fit_wo03_pool_strictly_on_dev",
    "render_wo03_report_md",
    "run_full_wo03_pipeline",
    "run_wo03_distillation",
]
