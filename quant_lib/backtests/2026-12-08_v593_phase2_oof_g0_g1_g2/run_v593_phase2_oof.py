#!/usr/bin/env python3
"""v5.9.3 Phase 2 Last-Call Stage B Single Blind Run: Dedicated Role Pools, Equal-Scale 6-Gate & Binary Finale Tree.

HARD VAULT & CONSTITUTION 3-ROUND CAP LOCKS (ZERO v5.9.4!):
- Stage A (F-01..F-04 + UT-9..UT-10 + 79/79 unit tests + independent read-only subagent SIGN-OFF: PASS)
  completed and frozen prior to executing this script.
- `DATA_CUTOFF = "2024-12-31 23:59:59"` (`close_ts <= 1735689600 == DESIGN_2025_START_TS`).
- ZERO contact with `>= 2025-01-01` (`OOT_2025` remains `1/3` used, `Vault_2026` remains `0/1`; 0 cartridges burned).
- Phase 1 entry base locked strictly to `step_a_120m_clean_15_075_hgb_manifest.json` (`eb538654...`).
- Canonical 133 candidate parameter values (`{3.5,4.5,5.5} x {12,16} x {1.5,1.8,2.2} x {0.85,1.25,1.60} x {0,2}`)
  100% UNCHANGED (zero peeking, zero post-hoc grid shrinking).
- F-01: Strict dedicated role pool isolation (`G1+ [0p]` / `G1_wide_fixed [6 cands, 2p]` / `G1_wide_trail [18 cands, 3p]` /
  `G2_parametric [108 cands, 4p/5p, fl>0]` / `G2_hazard [54 cands]`), zero cross-role `NoOp` impersonation on `2021..2024`;
  Fold 0 (`2020`, `n_train = 0`) strictly executes `NoOpStopRatchet()` across all arms.
- F-02: Relative in-fold win-rate concession (`wr_cand >= wr_base - 0.045`), 3 physical guardrails + positive winsorized
  preference, and harsh `2t`-led objective (`0.55*d_2t + 0.30*d_win + 0.15*dd_red + 0.05*d_mar - 0.015*k`).
- F-03: Two-tier 20-day rolling sector share throttle (`min_total_units = 4.0`, `>22% -> 0.50u`, `>25% -> 0.25u`).
- F-04: Equal-scale Gate 3 Winsorized (`> 0.0R` & `>= 0.55 * Winsorized_95pct(G1+)`), `G0`-anchored Gate 4 single-contract
  `next_open` (`>= min(0.88, 0.95 * G0)` & `2020-2024 >= 0.88`), and Multi-Level Occam's Razor Ladder Gate 6.
"""
from __future__ import annotations

import datetime as dt
import json
import resource
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

REPO_ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from e08_backtest.core_v1.timeline import TF_SECONDS

from quant_lib.self_learner import __version__
from quant_lib.self_learner.archive_audit import (
    audit_phase2_contract_arms_fidelity,
    run_contract_execution_audit,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    DataBoundaryViolation,
    build_annual_walk_forward_folds,
    build_fold_masks,
    compute_decision_cost_1t_sigma,
    load_cost_specs,
    load_tq_archive_series,
)
from quant_lib.self_learner.exit_learner import (
    FrozenPhase2Bundle,
    NoOpStopRatchet,
    ParametricStopRatchet,
    Phase2TradeSimulation,
    PrecomputedEntryEpisode,
    build_precomputed_entry_episode,
    evaluate_policy_on_episodes,
    load_verified_frozen_phase2_bundle,
    run_nested_expanding_oof_exit_learning,
    save_frozen_phase2_bundle,
)
from quant_lib.self_learner.features import compute_feature_frame
from quant_lib.self_learner.labels import MAX_HORIZON, compute_barrier_outcomes, select_first_trigger_mask
from quant_lib.self_learner.models import apply_symmetric_double_gate
from quant_lib.self_learner.pipeline import _build_decision_elig_mask, load_verified_frozen_bundle
from quant_lib.self_learner.portfolio_sim import (
    CONSTRAINED_PORTFOLIO_RISK_CONFIG,
    UNCONSTRAINED_G0_RISK_CONFIG,
    compare_portfolio_arms,
    compute_paired_exit_bootstrap_test,
    compute_paired_right_tail_retention,
    evaluate_multi_level_occam_ladder,
    extract_trading_calendar_days,
    run_portfolio_simulation,
    strip_internal_portfolio_ledger,
)

DATA_CUTOFF = "2024-12-31 23:59:59"
ARCHIVE_DIR = REPO_ROOT / "market-data" / "tq-pro-archive"
W2_STEP_A_DIR = (
    REPO_ROOT
    / "quant_lib"
    / "backtests"
    / "2026-12-07_v586_wave2_and_recal"
    / "domestic"
    / "core28"
    / "step_a_main"
    / "120m"
    / "clean_15_075"
)
PHASE1_MANIFEST = W2_STEP_A_DIR / "step_a_120m_clean_15_075_hgb_manifest.json"
PHASE1_REPORT = W2_STEP_A_DIR / "step_a_120m_clean_15_075_hgb_report.json"
OUT_DIR = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-08_v593_phase2_oof_g0_g1_g2"

OCCAM_LADDER_ORDER: tuple[str, ...] = (
    "G1_wide_fixed",
    "G1_wide_trail",
    "G2_parametric",
    "G2_hazard_logistic",
)


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 2)


def _evaluate_gates_1_to_5_for_arm(
    *,
    arm_key: str,
    window_label: str,
    eval_years: Sequence[str],
    min_positive_years: int,
    g0_idx: Mapping[str, Any],
    g1_idx: Mapping[str, Any],
    arm_idx: Mapping[str, Any],
    g0_con: Mapping[str, Any],
    g1_con: Mapping[str, Any],
    arm_con: Mapping[str, Any],
    cmp_idx: Mapping[str, Any],
    cmp_con: Mapping[str, Any],
    rt_idx: Mapping[str, Any],
    rt_con: Mapping[str, Any],
    fid_arm: Mapping[str, Any],
    fid_root: Mapping[str, Any],
    full_2020_2024_fid_arm: Mapping[str, Any],
    seg_stats: Mapping[str, Any],
    paired_boot_vs_g1_idx: Mapping[str, Any],
    paired_boot_vs_g1_con: Mapping[str, Any],
) -> dict[str, Any]:
    """Evaluate equal-scale calibrated Gates 1..5 (`F-04` ①–②, zero post-hoc waivers) for a candidate arm."""
    am_g0_c = g0_con["account_metrics_7"]
    am_g1_c = g1_con["account_metrics_7"]
    am_c = arm_con["account_metrics_7"]
    am_g0_i = g0_idx["account_metrics_7"]
    am_g1_i = g1_idx["account_metrics_7"]
    am_i = arm_idx["account_metrics_7"]

    cm_g0_c = g0_con["constitution_metrics_7"]
    cm_g1_c = g1_con["constitution_metrics_7"]
    cm_c = arm_con["constitution_metrics_7"]

    ec_c = arm_con["execution_counts"]
    ec_i = arm_idx["execution_counts"]

    cal_g0_con = float(am_g0_c["calmar_mar"] or 0.0)
    cal_g1_con = float(am_g1_c["calmar_mar"] or 0.0)
    cal_con = float(am_c["calmar_mar"] or 0.0)
    cal_g0_idx = float(am_g0_i["calmar_mar"] or 0.0)
    cal_g1_idx = float(am_g1_i["calmar_mar"] or 0.0)
    cal_idx = float(am_i["calmar_mar"] or 0.0)

    cal_lift_vs_g0_con = float(cmp_con["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g1_con = float(cmp_con["g2_minus_g1_pure_ratchet_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g0_idx = float(cmp_idx["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g1_idx = float(cmp_idx["g2_minus_g1_pure_ratchet_effect"]["calmar_relative_lift"] or 0.0)

    dd_comp_vs_g0_con = float(cmp_con["g2_minus_g0_combined_phase2_effect"]["max_dd_compression_ratio"])
    ulcer_comp_vs_g0_con = float(cmp_con["g2_minus_g0_combined_phase2_effect"]["ulcer_compression_ratio"])
    dd_hwm_con = float(am_c["max_dd_hwm_pct"])
    dd_closed_con = float(am_c["max_dd_closed_pct"])
    ulcer_g0_con = float(am_g0_c["ulcer_index"])
    ulcer_con = float(am_c["ulcer_index"])

    peak_unprot_con = float(ec_c["peak_concurrent_unprotected_units"])
    peak_gross_con = float(ec_c["peak_concurrent_total_units"])
    peak_unprot_idx = float(ec_i["peak_concurrent_unprotected_units"])
    peak_gross_idx = float(ec_i["peak_concurrent_total_units"])

    # Gate 1: Contracts Calmar >= 1.25, relative lift vs G0 & G1+ both >= +60%,
    #         Ulcer compression vs G0 >= 18%, MaxDD_HWM compression vs G0 >= 12% & MaxDD_HWM <= 17.5%,
    #         unprotected concurrent <= 5.0u & gross concurrent <= 8.0u.
    gate1_pass = bool(
        cal_con >= 1.25 - 1e-9
        and cal_lift_vs_g0_con >= 0.60 - 1e-9
        and cal_lift_vs_g1_con >= 0.60 - 1e-9
        and ulcer_comp_vs_g0_con >= 0.18 - 1e-9
        and dd_comp_vs_g0_con >= 0.12 - 1e-9
        and dd_hwm_con <= 0.175 + 1e-9
        and peak_unprot_con <= 5.0 + 1e-9
        and peak_gross_con <= 8.0 + 1e-9
        and peak_unprot_idx <= 5.0 + 1e-9
        and peak_gross_idx <= 8.0 + 1e-9
    )

    # Gate 2: Max single-sector physical peak concurrent < 3.5u, any single sector deployed risk share <= 26.0%,
    #         Precious Metals deployed risk share <= 20.0%.
    sec_peaks_con = {k: float(v) for k, v in ec_c["peak_concurrent_by_sector"].items()}
    max_sec_peak_phys_con = max(sec_peaks_con.values()) if sec_peaks_con else 0.0
    max_sec_peak_name_con = max(sec_peaks_con, key=sec_peaks_con.get) if sec_peaks_con else ""
    sec_peaks_idx = {k: float(v) for k, v in ec_i["peak_concurrent_by_sector"].items()}
    max_sec_peak_phys_idx = max(sec_peaks_idx.values()) if sec_peaks_idx else 0.0

    max_sec_share_con = float(am_c["max_sector_risk_share"])
    pm_sec_share_con = float(am_c["precious_metals_risk_share"])
    max_sec_share_idx = float(am_i["max_sector_risk_share"])
    pm_sec_share_idx = float(am_i["precious_metals_risk_share"])

    gate2_pass = bool(
        max_sec_peak_phys_con < 3.5 - 1e-9
        and max_sec_share_con <= 0.26 + 1e-9
        and pm_sec_share_con <= 0.20 + 1e-9
        and max_sec_peak_phys_idx < 3.5 - 1e-9
        and max_sec_share_idx <= 0.26 + 1e-9
        and pm_sec_share_idx <= 0.20 + 1e-9
    )

    # Gate 3 (F-04 ①): Top 10% realized profit retention >= 95.0%,
    #         Equal-scale Winsorized_95pct_Weighted_Net_1t_R(arm) > 0.0R AND >= 0.55 * Winsorized_95pct_Weighted_Net_1t_R(G1+),
    #         profitable symbols >= 18/28, Ex_Top2_Symbols_Net_1t_R >= 1.25 * Ex_Top2_Symbols_Net_1t_R(G1+),
    #         positive years >= 3/4 (and worst year net R not worse than G1+), cluster win rate >= 37.5%.
    top10_ret_con = float(rt_con["top10pct_realized_net_1t_r_retention"])
    top10_ret_idx = float(rt_idx["top10pct_realized_net_1t_r_retention"])
    win95_con = float(cm_c["winsorized_top5pct_trades_net_1t_r"])
    win95_unw_con = float(cm_c["winsorized_top5pct_unweighted_trades_net_1t_r"])
    win95_g1_con = float(cm_g1_c["winsorized_top5pct_trades_net_1t_r"])
    tot_w_g1_con = float(cm_g1_c["total_weighted_net_1t_r"])
    win95_ratio_vs_g1_win95 = win95_con / max(1e-12, win95_g1_con) if win95_g1_con > 1e-12 else 0.0
    win95_ratio_vs_g1_tot = win95_con / max(1e-12, tot_w_g1_con) if tot_w_g1_con > 1e-12 else 0.0

    ex5_g0_con = float(cm_g0_c["ex_top5pct_trades_net_1t_r"])
    ex5_g1_con = float(cm_g1_c["ex_top5pct_trades_net_1t_r"])
    ex5_con = float(cm_c["ex_top5pct_trades_net_1t_r"])
    ex5_unw_con = float(cm_c["ex_top5pct_unweighted_trades_net_1t_r"])

    n_pos_sym_con = int(cm_c["n_positive_symbols"])
    ex_top2_g1_con = float(cm_g1_c["ex_top2_symbols_net_1t_r"])
    ex_top2_con = float(cm_c["ex_top2_symbols_net_1t_r"])
    ex_top2_ratio_vs_g1 = ex_top2_con / max(1e-12, ex_top2_g1_con) if ex_top2_g1_con > 1e-12 else 0.0

    yr_nets_con = [float(arm_con["by_year"][y]["total_weighted_net_1t_r"]) for y in eval_years if y in arm_con["by_year"]]
    yr_nets_g1_con = [float(g1_con["by_year"][y]["total_weighted_net_1t_r"]) for y in eval_years if y in g1_con["by_year"]]
    n_pos_yrs_con = sum(1 for v in yr_nets_con if v > 0.0)
    worst_yr_con = min(yr_nets_con) if yr_nets_con else 0.0
    worst_yr_g1_con = min(yr_nets_g1_con) if yr_nets_g1_con else 0.0

    cl_wr_con = float(cm_c["cluster_win_rate_1t"])

    gate3_pass = bool(
        top10_ret_con >= 0.95 - 1e-9
        and win95_con > 0.0
        and win95_con >= 0.55 * win95_g1_con - 1e-9
        and n_pos_sym_con >= 18
        and ex_top2_con >= 1.25 * ex_top2_g1_con - 1e-9
        and n_pos_yrs_con >= int(min_positive_years)
        and worst_yr_con >= worst_yr_g1_con - 1e-9
        and cl_wr_con >= 0.375 - 1e-9
    )

    # Gate 4 (F-04 ②): 781/781 (100%) contract segments synthesized & subbar_incomplete == 0;
    #         Ret_contract/index >= 0.95 * Ret_contract/index(G0);
    #         real contract 2t cluster exp lift vs G0 contract >= +25%;
    #         real contract 1t cluster exp lift vs G0 index >= +10%;
    #         contract_next_open_retention(arm) >= min(0.88, 0.95 * contract_next_open_retention(G0))
    #         AND full 5-fold 2020-2024 contract_next_open_retention >= 88.0%.
    con_synth_cov = float(seg_stats["session_synthesized_segments"]) / float(max(1, seg_stats["total_segments"]))
    subbar_inc_cnt = int(fid_arm["contract_subbar_incomplete_count"])
    g0_native_basis = float(fid_root["g0_native_contract_vs_index_basis_ratio"] or 0.0)
    same_arm_basis = float(fid_arm["same_arm_contract_vs_index_retention"] or 0.0)
    rel_basis_vs_g0 = float(fid_arm["relative_basis_retention_vs_g0"] or 0.0)
    uncon_rel_basis_vs_g0 = float(fid_arm["unconstrained_relative_basis_retention_vs_g0"] or 0.0)
    lift_2t_vs_g0_con = float(fid_arm["contract_2t_lift_vs_g0_contract"])
    lift_1t_vs_g0_idx = float(fid_arm["contract_1t_lift_vs_g0_index"] or 0.0)
    con_nxt_ret = float(fid_arm["contract_next_open_retention"])
    idx_nxt_ret = float(fid_arm["index_next_open_retention"] or 0.0)
    g0_con_nxt_ret = float(fid_root["arms"]["G0"]["contract_next_open_retention"])
    req_win_nxt_ret = min(0.88, 0.95 * g0_con_nxt_ret)
    full_2020_2024_con_nxt_ret = float(full_2020_2024_fid_arm["contract_next_open_retention"])
    rel_nxt_open_vs_g0 = (con_nxt_ret / g0_con_nxt_ret) if g0_con_nxt_ret > 1e-12 else 0.0

    gate4_pass = bool(
        abs(con_synth_cov - 1.0) <= 1e-9
        and subbar_inc_cnt == 0
        and rel_basis_vs_g0 >= 0.95 - 1e-9
        and lift_2t_vs_g0_con >= 0.25 - 1e-9
        and lift_1t_vs_g0_idx >= 0.10 - 1e-9
        and con_nxt_ret >= req_win_nxt_ret - 1e-9
        and full_2020_2024_con_nxt_ret >= 0.88 - 1e-9
    )

    # Gate 5: Non-overlapping paired 2t cluster mean delta (arm - G1+) > 0,
    #         stationary cluster block bootstrap one-sided p < 0.05 AND 10-day calendar block one-sided p < 0.05.
    d2_con = float(paired_boot_vs_g1_con["paired_cluster_mean_delta_2t_r"])
    p2_blk_con = float(paired_boot_vs_g1_con["block_bootstrap_p_one_sided_2t"])
    p2_cal_con = float(paired_boot_vs_g1_con["calendar_10d_block_p_one_sided_2t"])
    d2_idx = float(paired_boot_vs_g1_idx["paired_cluster_mean_delta_2t_r"])
    p2_blk_idx = float(paired_boot_vs_g1_idx["block_bootstrap_p_one_sided_2t"])
    p2_cal_idx = float(paired_boot_vs_g1_idx["calendar_10d_block_p_one_sided_2t"])

    gate5_pass = bool(
        d2_con > 0.0
        and p2_blk_con < 0.05
        and p2_cal_con < 0.05
    )

    n_gates_1_to_5 = sum(int(x) for x in (gate1_pass, gate2_pass, gate3_pass, gate4_pass, gate5_pass))
    return {
        "arm_key": arm_key,
        "window": window_label,
        "gates_1_to_5_pass_count": n_gates_1_to_5,
        "all_gates_1_to_5_pass": bool(n_gates_1_to_5 == 5),
        "gate1_contracts_calmar_ulcer_dd_and_dual_caps": {
            "pass": gate1_pass,
            "min_contracts_calmar": 1.25,
            "min_calmar_lift_vs_g0_and_g1": 0.60,
            "min_ulcer_compression_vs_g0": 0.18,
            "min_max_dd_hwm_compression_vs_g0": 0.12,
            "max_allowed_dd_hwm_pct": 0.175,
            "max_allowed_unprotected_units": 5.0,
            "max_allowed_gross_units": 8.0,
            "contracts_calmar_g0": cal_g0_con,
            "contracts_calmar_g1_plus": cal_g1_con,
            "contracts_calmar_arm": cal_con,
            "contracts_calmar_lift_vs_g0": cal_lift_vs_g0_con,
            "contracts_calmar_lift_vs_g1_plus": cal_lift_vs_g1_con,
            "contracts_ulcer_g0": ulcer_g0_con,
            "contracts_ulcer_arm": ulcer_con,
            "contracts_ulcer_compression_vs_g0": ulcer_comp_vs_g0_con,
            "contracts_max_dd_hwm_g0": float(am_g0_c["max_dd_hwm_pct"]),
            "contracts_max_dd_hwm_g1_plus": float(am_g1_c["max_dd_hwm_pct"]),
            "contracts_max_dd_hwm_arm": dd_hwm_con,
            "contracts_max_dd_closed_arm": dd_closed_con,
            "contracts_max_dd_hwm_compression_vs_g0": dd_comp_vs_g0_con,
            "contracts_peak_unprotected_units": peak_unprot_con,
            "contracts_peak_gross_units": peak_gross_con,
            "index_calmar_g0": cal_g0_idx,
            "index_calmar_g1_plus": cal_g1_idx,
            "index_calmar_arm": cal_idx,
            "index_calmar_lift_vs_g0": cal_lift_vs_g0_idx,
            "index_calmar_lift_vs_g1_plus": cal_lift_vs_g1_idx,
            "index_peak_unprotected_units": peak_unprot_idx,
            "index_peak_gross_units": peak_gross_idx,
        },
        "gate2_residual_weighted_and_online_20d_anti_crowding": {
            "pass": gate2_pass,
            "max_allowed_sector_physical_peak_units_exclusive": 3.5,
            "max_allowed_single_sector_share": 0.26,
            "max_allowed_precious_metals_share": 0.20,
            "contracts_max_sector_physical_peak_units": max_sec_peak_phys_con,
            "contracts_max_sector_physical_peak_name": max_sec_peak_name_con,
            "contracts_sector_physical_peaks": sec_peaks_con,
            "contracts_sector_residual_peaks": {
                k: float(v) for k, v in ec_c["peak_concurrent_residual_by_sector"].items()
            },
            "contracts_max_sector_risk_share": max_sec_share_con,
            "contracts_max_sector_name": am_c["max_sector_name"],
            "contracts_precious_metals_risk_share": pm_sec_share_con,
            "index_max_sector_physical_peak_units": max_sec_peak_phys_idx,
            "index_max_sector_risk_share": max_sec_share_idx,
            "index_max_sector_name": am_i["max_sector_name"],
            "index_precious_metals_risk_share": pm_sec_share_idx,
        },
        "gate3_winsorized_convexity_right_tail_and_breadth": {
            "pass": gate3_pass,
            "min_top10pct_profit_retention": 0.95,
            "min_winsorized95_positive_floor_r": 0.0,
            "min_winsorized95_vs_g1_winsorized95_ratio": 0.55,
            "min_positive_symbols": 18,
            "min_ex_top2_symbols_vs_g1_ratio": 1.25,
            "min_positive_years": int(min_positive_years),
            "min_cluster_win_rate": 0.375,
            "contracts_top10pct_profit_retention": top10_ret_con,
            "index_top10pct_profit_retention": top10_ret_idx,
            "contracts_winsorized95_weighted_net_1t_r": win95_con,
            "contracts_winsorized95_unweighted_net_1t_r": win95_unw_con,
            "contracts_g1_plus_winsorized95_weighted_net_1t_r": win95_g1_con,
            "contracts_g1_plus_total_weighted_net_1t_r": tot_w_g1_con,
            "contracts_winsorized95_vs_g1_winsorized95_ratio": win95_ratio_vs_g1_win95,
            "contracts_winsorized95_vs_g1_total_ratio": win95_ratio_vs_g1_tot,
            "contracts_raw_ex_top5pct_weighted_net_1t_r_g0": ex5_g0_con,
            "contracts_raw_ex_top5pct_weighted_net_1t_r_g1_plus": ex5_g1_con,
            "contracts_raw_ex_top5pct_weighted_net_1t_r_arm": ex5_con,
            "contracts_raw_ex_top5pct_unweighted_net_1t_r_arm": ex5_unw_con,
            "contracts_positive_symbols": n_pos_sym_con,
            "contracts_universe_symbols": int(cm_c["n_universe_symbols"]),
            "contracts_ex_top2_symbols_net_1t_r_g1_plus": ex_top2_g1_con,
            "contracts_ex_top2_symbols_net_1t_r_arm": ex_top2_con,
            "contracts_ex_top2_vs_g1_ratio": ex_top2_ratio_vs_g1,
            "contracts_positive_years": n_pos_yrs_con,
            "contracts_total_eval_years": len(yr_nets_con),
            "contracts_worst_year_net_1t_r_arm": worst_yr_con,
            "contracts_worst_year_net_1t_r_g1_plus": worst_yr_g1_con,
            "contracts_cluster_win_rate_1t": cl_wr_con,
            "contracts_right_tail_audit": dict(rt_con),
            "index_right_tail_audit": dict(rt_idx),
        },
        "gate4_contract_native_basis_and_limit_filtered_next_open": {
            "pass": gate4_pass,
            "contract_segment_synthesis_coverage": con_synth_cov,
            "synthesized_segments": int(seg_stats["session_synthesized_segments"]),
            "total_segments": int(seg_stats["total_segments"]),
            "contract_subbar_incomplete_count": subbar_inc_cnt,
            "min_relative_basis_retention_vs_g0": 0.95,
            "min_contract_2t_lift_vs_g0_contract": 0.25,
            "min_contract_1t_lift_vs_g0_index": 0.10,
            "min_window_next_open_retention_anchored": req_win_nxt_ret,
            "min_full_2020_2024_next_open_retention": 0.88,
            "g0_window_contract_next_open_retention": g0_con_nxt_ret,
            "g0_native_contract_vs_index_basis_ratio": g0_native_basis,
            "same_arm_contract_vs_index_retention": same_arm_basis,
            "relative_basis_retention_vs_g0": rel_basis_vs_g0,
            "unconstrained_relative_basis_retention_vs_g0": uncon_rel_basis_vs_g0,
            "contract_2t_lift_vs_g0_contract": lift_2t_vs_g0_con,
            "contract_1t_lift_vs_g0_index": lift_1t_vs_g0_idx,
            "contract_next_open_retention": con_nxt_ret,
            "relative_next_open_retention_vs_g0": rel_nxt_open_vs_g0,
            "full_2020_2024_contract_next_open_retention": full_2020_2024_con_nxt_ret,
            "contract_next_open_blocked_limit_lock": int(fid_arm["contract_next_open_blocked_limit_lock"]),
            "index_next_open_retention": idx_nxt_ret,
            "index_next_open_blocked_limit_lock": int(fid_arm["index_next_open_blocked_limit_lock"]),
        },
        "gate5_non_overlapping_paired_2t_significance": {
            "pass": gate5_pass,
            "max_allowed_one_sided_p": 0.05,
            "contracts_paired_cluster_mean_delta_2t_r": d2_con,
            "contracts_block_bootstrap_p_one_sided_2t": p2_blk_con,
            "contracts_calendar_10d_p_one_sided_2t": p2_cal_con,
            "contracts_n_candidate_overlap_blocked": int(paired_boot_vs_g1_con["n_candidate_overlap_blocked"]),
            "index_paired_cluster_mean_delta_2t_r": d2_idx,
            "index_block_bootstrap_p_one_sided_2t": p2_blk_idx,
            "index_calendar_10d_p_one_sided_2t": p2_cal_idx,
            "contracts_paired_bootstrap_detail": dict(paired_boot_vs_g1_con),
            "index_paired_bootstrap_detail": dict(paired_boot_vs_g1_idx),
        },
    }


def _build_window_evaluation_bundle(
    *,
    eval_start: str,
    eval_end: str,
    eval_years: Sequence[str],
    min_positive_years: int,
    cal_days: Sequence[str],
    cl_win_sec: int,
    codes: Sequence[str],
    contract_episodes: Sequence[PrecomputedEntryEpisode],
    index_episodes: Sequence[PrecomputedEntryEpisode],
    policy_arms_map: Mapping[str, Any],
    idx_sims_by_arm: Mapping[str, Sequence[Phase2TradeSimulation]],
    con_sims_by_arm: Mapping[str, Sequence[Phase2TradeSimulation]],
    wide_ref_idx_sims: Sequence[Phase2TradeSimulation],
    wide_ref_con_sims: Sequence[Phase2TradeSimulation],
    seg_stats: Mapping[str, Any],
    precomputed_fid: Mapping[str, Any] | None = None,
    full_2020_2024_fid_by_arm: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run G0 / G1+ / G1_wide_fixed / G1_wide_trail / G2_parametric / G2_hazard + Multi-Level Occam 6-Gate Audit."""
    kw_common = dict(
        trading_calendar_days=cal_days,
        eval_start_date=eval_start,
        eval_end_date=eval_end,
        cluster_window_sec=cl_win_sec,
        universe_symbols=codes,
        include_accepted_ledger=True,
    )

    idx_rep: dict[str, dict[str, Any]] = {}
    con_rep: dict[str, dict[str, Any]] = {}
    for arm_k in (
        "G0",
        "G1_plus",
        "G1_wide_fixed",
        "G1_wide_trail",
        "G2_parametric",
        "G2_hazard_logistic",
        "G2_capped_2r_8b_control",
    ):
        rcfg = UNCONSTRAINED_G0_RISK_CONFIG if arm_k == "G0" else CONSTRAINED_PORTFOLIO_RISK_CONFIG
        idx_rep[arm_k] = run_portfolio_simulation(idx_sims_by_arm[arm_k], config=rcfg, **kw_common)
        con_rep[arm_k] = run_portfolio_simulation(con_sims_by_arm[arm_k], config=rcfg, **kw_common)

    fid = (
        dict(precomputed_fid)
        if precomputed_fid is not None
        else audit_phase2_contract_arms_fidelity(
            contract_episodes,
            policy_arms={
                "G0": policy_arms_map["G0"],
                "G1_plus": policy_arms_map["G1_plus"],
                "G1_wide_fixed": policy_arms_map["G1_wide_fixed"],
                "G1_wide_trail": policy_arms_map["G1_wide_trail"],
                "G2_parametric": policy_arms_map["G2_parametric"],
                "G2_hazard_logistic": policy_arms_map["G2_hazard_logistic"],
            },
            index_episodes=index_episodes,
            eval_start_date=eval_start,
            eval_end_date=eval_end,
            trading_calendar_days=cal_days,
            cluster_window_sec=cl_win_sec,
            universe_symbols=codes,
            g0_arm_key="G0",
        )
    )
    eff_full_fid_arms = full_2020_2024_fid_by_arm if full_2020_2024_fid_by_arm is not None else fid["arms"]

    rt_idx: dict[str, dict[str, Any]] = {}
    rt_con: dict[str, dict[str, Any]] = {}
    cmp_idx: dict[str, dict[str, Any]] = {}
    cmp_con: dict[str, dict[str, Any]] = {}
    for cand_k in ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic", "G2_capped_2r_8b_control"):
        rt_idx[cand_k] = compute_paired_right_tail_retention(
            idx_sims_by_arm["G0"],
            idx_sims_by_arm[cand_k],
            reference_wide_sims=wide_ref_idx_sims,
            eval_start_date=eval_start,
            eval_end_date=eval_end,
        )
        rt_con[cand_k] = compute_paired_right_tail_retention(
            con_sims_by_arm["G0"],
            con_sims_by_arm[cand_k],
            reference_wide_sims=wide_ref_con_sims,
            eval_start_date=eval_start,
            eval_end_date=eval_end,
        )
        cmp_idx[cand_k] = compare_portfolio_arms(
            idx_rep["G0"],
            idx_rep["G1_plus"],
            idx_rep[cand_k],
            raw_baseline_sims=idx_sims_by_arm["G0"],
            raw_g2_sims=idx_sims_by_arm[cand_k],
            cluster_window_sec=cl_win_sec,
        )
        cmp_con[cand_k] = compare_portfolio_arms(
            con_rep["G0"],
            con_rep["G1_plus"],
            con_rep[cand_k],
            raw_baseline_sims=con_sims_by_arm["G0"],
            raw_g2_sims=con_sims_by_arm[cand_k],
            cluster_window_sec=cl_win_sec,
        )

    win_lbl = f"{eval_start[:4]}_{eval_end[:4]}"
    gates_by_arm: dict[str, dict[str, Any]] = {}
    for eval_k in OCCAM_LADDER_ORDER:
        gates_by_arm[eval_k] = _evaluate_gates_1_to_5_for_arm(
            arm_key=eval_k,
            window_label=win_lbl,
            eval_years=eval_years,
            min_positive_years=min_positive_years,
            g0_idx=idx_rep["G0"],
            g1_idx=idx_rep["G1_plus"],
            arm_idx=idx_rep[eval_k],
            g0_con=con_rep["G0"],
            g1_con=con_rep["G1_plus"],
            arm_con=con_rep[eval_k],
            cmp_idx=cmp_idx[eval_k],
            cmp_con=cmp_con[eval_k],
            rt_idx=rt_idx[eval_k],
            rt_con=rt_con[eval_k],
            fid_arm=fid["arms"][eval_k],
            fid_root=fid,
            full_2020_2024_fid_arm=eff_full_fid_arms[eval_k],
            seg_stats=seg_stats,
            paired_boot_vs_g1_idx=cmp_idx[eval_k]["unconfounded_paired_exit_bootstrap"],
            paired_boot_vs_g1_con=cmp_con[eval_k]["unconfounded_paired_exit_bootstrap"],
        )

    # Gate 6 (F-04 ③): Multi-Level Occam's Razor Ladder (`G1_wide_fixed [2p] -> G1_wide_trail [3p] -> G2_parametric [4p/5p] -> G2_hazard`)
    paired_cache_con: dict[tuple[str, str], dict[str, Any]] = {}

    def _paired_con_fn(arm_a: str, arm_b: str) -> dict[str, Any]:
        key = (arm_a, arm_b)
        if key not in paired_cache_con:
            paired_cache_con[key] = compute_paired_exit_bootstrap_test(
                con_sims_by_arm[arm_a],
                con_sims_by_arm[arm_b],
                eval_start_date=eval_start,
                eval_end_date=eval_end,
                cluster_window_sec=cl_win_sec,
            )
        return paired_cache_con[key]

    calmar_by_arm_con = {
        ak: float(con_rep[ak]["account_metrics_7"]["calmar_mar"] or 0.0) for ak in OCCAM_LADDER_ORDER
    }
    occam_res = evaluate_multi_level_occam_ladder(
        ladder_order=OCCAM_LADDER_ORDER,
        gates_1_to_5_by_arm=gates_by_arm,
        calmar_by_arm=calmar_by_arm_con,
        paired_bootstrap_fn=_paired_con_fn,
        min_calmar_lift=0.10,
        max_paired_2t_p=0.10,
    )

    # Always record key reference pairwise steps for forensic transparency
    pw_wt_vs_wf = _paired_con_fn("G1_wide_fixed", "G1_wide_trail")
    pw_g2p_vs_wf = _paired_con_fn("G1_wide_fixed", "G2_parametric")
    pw_g2p_vs_wt = _paired_con_fn("G1_wide_trail", "G2_parametric")
    pw_g2h_vs_g2p = _paired_con_fn("G2_parametric", "G2_hazard_logistic")

    cal_wf = calmar_by_arm_con["G1_wide_fixed"]
    cal_wt = calmar_by_arm_con["G1_wide_trail"]
    cal_g2p = calmar_by_arm_con["G2_parametric"]
    cal_g2h = calmar_by_arm_con["G2_hazard_logistic"]

    def _rel_lift(c_new: float, c_old: float) -> float:
        return (c_new - c_old) / max(1e-12, abs(c_old)) if abs(c_old) > 1e-12 else 0.0

    winner_arm_key = str(occam_res["occam_selected_winner_arm"])
    winner_gates_1_to_5 = gates_by_arm[winner_arm_key]
    gate6_pass = bool(occam_res["pass"])

    gate6_block = {
        **occam_res,
        "contracts_calmar_by_arm": calmar_by_arm_con,
        "contracts_calmar_lift_g1_wide_trail_vs_g1_wide_fixed": _rel_lift(cal_wt, cal_wf),
        "contracts_calmar_lift_g2_parametric_vs_g1_wide_fixed": _rel_lift(cal_g2p, cal_wf),
        "contracts_calmar_lift_g2_parametric_vs_g1_wide_trail": _rel_lift(cal_g2p, cal_wt),
        "contracts_calmar_lift_g2_hazard_vs_g2_parametric": _rel_lift(cal_g2h, cal_g2p),
        "pairwise_2t_g1_wide_trail_vs_g1_wide_fixed": {
            "delta_2t_r": float(pw_wt_vs_wf["paired_cluster_mean_delta_2t_r"]),
            "p_block_2t": float(pw_wt_vs_wf["block_bootstrap_p_one_sided_2t"]),
            "p_cal10d_2t": float(pw_wt_vs_wf["calendar_10d_block_p_one_sided_2t"]),
        },
        "pairwise_2t_g2_parametric_vs_g1_wide_fixed": {
            "delta_2t_r": float(pw_g2p_vs_wf["paired_cluster_mean_delta_2t_r"]),
            "p_block_2t": float(pw_g2p_vs_wf["block_bootstrap_p_one_sided_2t"]),
            "p_cal10d_2t": float(pw_g2p_vs_wf["calendar_10d_block_p_one_sided_2t"]),
        },
        "pairwise_2t_g2_parametric_vs_g1_wide_trail": {
            "delta_2t_r": float(pw_g2p_vs_wt["paired_cluster_mean_delta_2t_r"]),
            "p_block_2t": float(pw_g2p_vs_wt["block_bootstrap_p_one_sided_2t"]),
            "p_cal10d_2t": float(pw_g2p_vs_wt["calendar_10d_block_p_one_sided_2t"]),
        },
        "pairwise_2t_g2_hazard_vs_g2_parametric": {
            "delta_2t_r": float(pw_g2h_vs_g2p["paired_cluster_mean_delta_2t_r"]),
            "p_block_2t": float(pw_g2h_vs_g2p["block_bootstrap_p_one_sided_2t"]),
            "p_cal10d_2t": float(pw_g2h_vs_g2p["calendar_10d_block_p_one_sided_2t"]),
        },
        "gates_1_to_5_pass_count_by_arm": {
            ak: int(gates_by_arm[ak]["gates_1_to_5_pass_count"]) for ak in OCCAM_LADDER_ORDER
        },
    }

    total_6_pass_cnt = int(winner_gates_1_to_5["gates_1_to_5_pass_count"]) + int(gate6_pass)
    six_gate_audit = {
        "window": win_lbl,
        "occam_selected_winner_arm": winner_arm_key,
        "occam_dimensionality_reduction_triggered": bool(occam_res["occam_dimensionality_reduction_triggered"]),
        "gates_passed_count": total_6_pass_cnt,
        "all_6_gates_pass": bool(winner_gates_1_to_5["all_gates_1_to_5_pass"] and gate6_pass),
        "winner_gates_1_to_5": winner_gates_1_to_5,
        "gate6_multi_level_occam_razor_ladder": gate6_block,
        "per_arm_gates_1_to_5": gates_by_arm,
    }

    return {
        "six_gate_audit": six_gate_audit,
        "contract_arms_fidelity_audit": fid,
        "index": {
            "G0_unconstrained_phase1": strip_internal_portfolio_ledger(idx_rep["G0"]),
            "G1_plus_risk_governed_phase1": strip_internal_portfolio_ledger(idx_rep["G1_plus"]),
            "G1_wide_fixed": strip_internal_portfolio_ledger(idx_rep["G1_wide_fixed"]),
            "G1_wide_trail": strip_internal_portfolio_ledger(idx_rep["G1_wide_trail"]),
            "G2_parametric": strip_internal_portfolio_ledger(idx_rep["G2_parametric"]),
            "G2_hazard_logistic": strip_internal_portfolio_ledger(idx_rep["G2_hazard_logistic"]),
            "G2_winner": strip_internal_portfolio_ledger(idx_rep[winner_arm_key]),
            "G2_capped_2r_8b_control": strip_internal_portfolio_ledger(idx_rep["G2_capped_2r_8b_control"]),
            "right_tail_by_arm": rt_idx,
            "comparisons_by_arm": cmp_idx,
            "comparisons_winner": cmp_idx[winner_arm_key],
        },
        "contracts": {
            "G0_unconstrained_phase1": strip_internal_portfolio_ledger(con_rep["G0"]),
            "G1_plus_risk_governed_phase1": strip_internal_portfolio_ledger(con_rep["G1_plus"]),
            "G1_wide_fixed": strip_internal_portfolio_ledger(con_rep["G1_wide_fixed"]),
            "G1_wide_trail": strip_internal_portfolio_ledger(con_rep["G1_wide_trail"]),
            "G2_parametric": strip_internal_portfolio_ledger(con_rep["G2_parametric"]),
            "G2_hazard_logistic": strip_internal_portfolio_ledger(con_rep["G2_hazard_logistic"]),
            "G2_winner": strip_internal_portfolio_ledger(con_rep[winner_arm_key]),
            "G2_capped_2r_8b_control": strip_internal_portfolio_ledger(con_rep["G2_capped_2r_8b_control"]),
            "right_tail_by_arm": rt_con,
            "comparisons_by_arm": cmp_con,
            "comparisons_winner": cmp_con[winner_arm_key],
        },
    }


def main() -> int:
    t0_all = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] Loading & cryptographically verifying Phase 1 frozen bundle (v{__version__})...", flush=True)
    assert __version__ == "5.9.3", f"Expected self_learner v5.9.3, got {__version__}"
    bundle, msha = load_verified_frozen_bundle(PHASE1_MANIFEST)
    p1_raw_manifest = json.loads(PHASE1_MANIFEST.read_text(encoding="utf-8"))
    bsha = str(p1_raw_manifest["manifest"]["bundle_sha256"])
    assert msha == "eb5386544066a97a4c4b8cdf0a7a1bf744a0a811204c2fcb39b68f0fc0ccf72e", f"Unexpected manifest SHA: {msha}"
    assert bsha == "fc7983437aea2cc2b9b0a621afb1d2b80f2c282c0b42c6b9bca58fbfd2f02b80", f"Unexpected bundle SHA: {bsha}"
    assert int(bundle.max_train_close_ts) < DESIGN_2025_START_TS
    assert bundle.oof_fold_windows is not None and len(bundle.oof_fold_windows) == 5

    folds = build_annual_walk_forward_folds(2016, 2024, first_val_year=2020, is_shanghai_wall_clock=True)
    fold_by_year = {int(fw["val_year"]): fw for fw in bundle.oof_fold_windows}
    for vy, fw in fold_by_year.items():
        fb = fw["bundle"]
        assert int(fb.max_train_close_ts) < int(fw["val_start_ts"]) < DESIGN_2025_START_TS, f"Fold {vy} boundary leak!"

    print("[2/5] Extracting 2020-2024 Pure-OOF Index episodes & verifying bit-for-bit parity vs Step A report...", flush=True)
    cost_specs = load_cost_specs()
    eval_h = int(bundle.eval_horizon)
    cl_win_sec = max(int(TF_SECONDS[bundle.timeframe]) * 4, 3600)

    index_episodes: list[PrecomputedEntryEpisode] = []
    close_ts_for_calendar: list[np.ndarray] = []

    for code in sorted(bundle.codes):
        ser = load_tq_archive_series(
            ARCHIVE_DIR,
            code,
            bundle.timeframe,
            source="auto",
            allow_2026=False,
            data_cutoff=DATA_CUTOFF,
            cost_specs=cost_specs,
            train_start_year=2016,
            eval_end_year=2024,
            allow_pre2025_train=True,
        )
        if int(ser.close_ts[-1]) > DESIGN_2025_START_TS:
            raise DataBoundaryViolation(f"{code} leaked past 2024 cutoff: {int(ser.close_ts[-1])}")
        close_ts_for_calendar.append(ser.close_ts.copy())

        sub = load_tq_archive_series(
            ARCHIVE_DIR,
            code,
            "5m",
            source="raw_tq",
            allow_2026=False,
            data_cutoff=DATA_CUTOFF,
            cost_specs=cost_specs,
            train_start_year=2016,
            eval_end_year=2024,
            allow_pre2025_train=True,
        )
        if int(sub.close_ts[-1]) > DESIGN_2025_START_TS:
            raise DataBoundaryViolation(f"{code} 5m leaked past 2024 cutoff: {int(sub.close_ts[-1])}")

        ff = compute_feature_frame(ser, include_families=bundle.include_families)
        lo = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=1,
            barrier=bundle.barrier,
            max_horizon=MAX_HORIZON,
            horizons=bundle.horizons,
            entry_mode=bundle.entry_mode,
            sub_series=sub,
        )
        so = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=-1,
            barrier=bundle.barrier,
            max_horizon=MAX_HORIZON,
            horizons=bundle.horizons,
            entry_mode=bundle.entry_mode,
            sub_series=sub,
        )
        dec_elig = _build_decision_elig_mask(ser, ff, entry_mode=bundle.entry_mode)
        out_end = np.maximum(ser.close_ts, np.maximum(lo.outcome_end_ts, so.outcome_end_ts))
        c1_all = compute_decision_cost_1t_sigma(ser, ff.robust_vol_log, slippage_ticks=1.0)

        oof_raw_sig = np.zeros(ser.n, dtype=np.int8)
        oof_edge = np.zeros(ser.n, dtype=np.float64)
        oof_val_year = np.zeros(ser.n, dtype=np.int32)
        oof_elig_union = np.zeros(ser.n, dtype=bool)

        for fold in folds:
            _, vm = build_fold_masks(ser.close_ts, out_end, fold)
            va_m = vm & dec_elig
            if not bool(np.any(va_m)):
                continue
            oof_elig_union |= va_m
            vy = dt.datetime.fromtimestamp(int(fold.val_start_ts), tz=dt.timezone.utc).year
            fb = fold_by_year[vy]["bundle"]
            idx_v = np.where(va_m)[0]
            X_v = fb.preprocessor.transform(ff.values[idx_v])
            X_v_ref = X_v * fb.preprocessor.keep_parity.astype(np.float64)
            gl, _, gs, _ = fb.track_a_model.predict_mirrored_net_edge(
                X_v,
                X_v_ref,
                horizon=eval_h,
                tp_mult=fb.barrier.tp_mult,
                sl_mult=fb.barrier.sl_mult,
                cost_long=c1_all[idx_v],
                cost_short=c1_all[idx_v],
            )
            dec = apply_symmetric_double_gate(gl, gs, tau_abs=fb.tau_abs_a, tau_diff=fb.tau_diff_a)
            oof_raw_sig[idx_v] = dec.signal
            oof_edge[idx_v] = np.abs(gl - gs)
            oof_val_year[idx_v] = vy

        raw_in_elig = np.where(oof_elig_union, oof_raw_sig, 0).astype(np.int8)
        exec_sig = np.zeros(ser.n, dtype=np.int8)
        exec_sig[(raw_in_elig == 1) & lo.order_filled & lo.fillable_by_h[eval_h]] = 1
        exec_sig[(raw_in_elig == -1) & so.order_filled & so.fillable_by_h[eval_h]] = -1
        hb = np.where(exec_sig == 1, lo.hold_bars_by_h[eval_h], so.hold_bars_by_h[eval_h])
        ft_mask = select_first_trigger_mask(exec_sig, hb)

        for i_bar in np.where(ft_mask)[0].tolist():
            d_val = int(exec_sig[i_bar])
            tbl = lo if d_val == 1 else so
            if not bool(tbl.outcome_matured_by_h[eval_h][i_bar]):
                continue
            ep_obj = build_precomputed_entry_episode(
                ser,
                i_bar,
                d_val,
                float(ff.robust_vol_log[i_bar]),
                barrier=bundle.barrier,
                eval_horizon=eval_h,
                max_extended_horizon=32,
                entry_mode=bundle.entry_mode,
                sub_series=sub,
                fold_val_year=int(oof_val_year[i_bar]),
                entry_edge_score=float(oof_edge[i_bar]),
                signal_bar_idx=i_bar,
            )
            r1_lbl = float(tbl.net_ret_1t_by_h[eval_h][i_bar])
            r2_lbl = float(tbl.net_ret_2t_by_h[eval_h][i_bar])
            if abs(ep_obj.baseline_sim.net_1t_sigma - r1_lbl) > 1e-11 or abs(ep_obj.baseline_sim.net_2t_sigma - r2_lbl) > 1e-11:
                raise AssertionError(
                    f"Bit-for-bit parity mismatch on {code} bar {i_bar}: "
                    f"sim=({ep_obj.baseline_sim.net_1t_sigma}, {ep_obj.baseline_sim.net_2t_sigma}) vs labels=({r1_lbl}, {r2_lbl})"
                )
            index_episodes.append(ep_obj)

        del sub, ff, lo, so, ser

    p1_rep = json.loads(PHASE1_REPORT.read_text(encoding="utf-8"))
    ref_events = [
        e for e in p1_rep["candidate_scorecard"]["event_audit_digest"] if e.get("status") == "matured_filled"
    ]
    assert len(index_episodes) == len(ref_events), f"Pure-OOF trade count mismatch: {len(index_episodes)} vs {len(ref_events)}"
    ep_map = {(e.symbol, e.decision_close_ts, e.direction): e.baseline_sim for e in index_episodes}
    max_diff_1t = 0.0
    max_diff_2t = 0.0
    for re_ev in ref_events:
        k_ev = (str(re_ev["symbol"]), int(re_ev["decision_close_ts"]), int(re_ev["direction"]))
        assert k_ev in ep_map, f"Missing pure-OOF event {k_ev}"
        max_diff_1t = max(max_diff_1t, abs(ep_map[k_ev].net_1t_sigma - float(re_ev["net_1t_sigma"])))
        max_diff_2t = max(max_diff_2t, abs(ep_map[k_ev].net_2t_sigma - float(re_ev["net_2t_sigma"])))
    assert max_diff_1t < 1e-12 and max_diff_2t < 1e-12
    subbar_penalized_idx_base = sum(1 for e in index_episodes if e.baseline_sim.subbar_incomplete_penalized)
    print(
        f"  -> Reconciled {len(index_episodes)}/{len(ref_events)} Pure-OOF index episodes with max_abs_diff="
        f"({max_diff_1t:.2e}, {max_diff_2t:.2e}), subbar_incomplete={subbar_penalized_idx_base}! RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    print("[3/5] Synthesizing 781/781 (100%) Specific Main-Contract Pure-OOF Episodes (<= 2024-12-31)...", flush=True)
    con_raw = run_contract_execution_audit(
        bundle,
        ARCHIVE_DIR,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        data_cutoff=DATA_CUTOFF,
        allow_2025_2026=False,
        cost_specs=cost_specs,
        use_oof_fold_bundles=True,
        phase2_exit_policy=NoOpStopRatchet(),
        return_phase2_simulations=True,
        return_precomputed_episodes=True,
        enforce_causal_non_overlap=True,
    )
    contract_episodes: list[PrecomputedEntryEpisode] = con_raw.pop("precomputed_episodes")
    _ = con_raw.pop("phase2_simulations")
    seg_stats = con_raw["segment_stats"]
    assert int(seg_stats["session_synthesized_segments"]) == int(seg_stats["total_segments"]) == 781, f"Segment synthesis != 781: {seg_stats}"
    subbar_penalized_con_base = sum(1 for e in contract_episodes if e.baseline_sim.subbar_incomplete_penalized)
    print(
        f"  -> Synthesized {seg_stats['session_synthesized_segments']}/{seg_stats['total_segments']} (100.0%) real main-contract segments, "
        f"{len(contract_episodes)} raw first-trigger contract episodes (subbar_incomplete={subbar_penalized_con_base})! RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    cal_days_20_24 = extract_trading_calendar_days(
        close_ts_for_calendar, start_date="2020-01-01", end_date="2024-12-31", codes=bundle.codes
    )
    cal_days_21_24 = [d for d in cal_days_20_24 if d >= "2021-01-01"]

    print(
        "[4/5] Running v5.9.3 Dedicated-Pool Contract-Native Purged Nested-OOF Learning (F-01..F-02, 2020=NoOp, 0 grid value tweaks)...",
        flush=True,
    )
    nested_con = run_nested_expanding_oof_exit_learning(
        contract_episodes, bundle.oof_fold_windows, min_right_tail_retention=0.95
    )
    assert nested_con["wide_fixed_policy_by_year"][2020].policy_name == "noop_fixed_barrier"
    assert nested_con["wide_trail_policy_by_year"][2020].policy_name == "noop_fixed_barrier"
    assert nested_con["parametric_policy_by_year"][2020].policy_name == "noop_fixed_barrier"
    assert nested_con["hazard_policy_by_year"][2020].policy_name == "noop_fixed_barrier"

    # Assert F-01 dedicated pool non-degeneracy on all learned folds (2021..2024): ZERO cross-role NoOp fallback!
    for vy_chk in (2021, 2022, 2023, 2024):
        assert nested_con["wide_fixed_policy_by_year"][vy_chk].policy_name != "noop_fixed_barrier", f"wide_fixed collapsed on {vy_chk}!"
        assert nested_con["wide_trail_policy_by_year"][vy_chk].policy_name != "noop_fixed_barrier", f"wide_trail collapsed on {vy_chk}!"
        assert nested_con["parametric_policy_by_year"][vy_chk].policy_name != "noop_fixed_barrier", f"G2_parametric collapsed on {vy_chk}!"
        assert nested_con["hazard_policy_by_year"][vy_chk].policy_name != "noop_fixed_barrier", f"G2_hazard collapsed on {vy_chk}!"
        assert float(nested_con["parametric_policy_by_year"][vy_chk].post_2r_floor_r) > 0.0, f"G2_parametric fl<=0 on {vy_chk}!"

    # Secondary diagnostic: index-trained fold diagnostics for forensic domain-shift transparency ONLY
    nested_idx_diag = run_nested_expanding_oof_exit_learning(
        index_episodes, bundle.oof_fold_windows, min_right_tail_retention=0.95
    )

    # Falsified Capped-TP (+2.0R, 8b) + Early Breakeven Ablation Control (retained per Constitution Rule 9)
    capped_be_pol = ParametricStopRatchet(
        stall_min_step=0,
        stall_mfe_cap_r=0.35,
        stall_sl_r=-1.0,
        be_trigger_mfe_r=1.15,
        be_lock_offset_r=0.10,
        post_2r_floor_r=0.0,
        tp_cap_r=2.0,
        trail_drawback_r=0.0,
        max_hold_bars=8,
    )

    policy_arms_map: dict[str, Any] = {
        "G0": NoOpStopRatchet(),
        "G1_plus": NoOpStopRatchet(),
        "G1_wide_fixed": nested_con["wide_fixed_policy_by_year"],
        "G1_wide_trail": nested_con["wide_trail_policy_by_year"],
        "G2_parametric": nested_con["parametric_policy_by_year"],
        "G2_hazard_logistic": nested_con["hazard_policy_by_year"],
        "G2_capped_2r_8b_control": capped_be_pol,
    }

    con_sims_by_arm: dict[str, list[Phase2TradeSimulation]] = {
        "G0": nested_con["baseline_sims"],
        "G1_plus": nested_con["baseline_sims"],
        "G1_wide_fixed": nested_con["wide_fixed_oof_sims"],
        "G1_wide_trail": nested_con["wide_trail_oof_sims"],
        "G2_parametric": nested_con["parametric_oof_sims"],
        "G2_hazard_logistic": nested_con["hazard_oof_sims"],
        "G2_capped_2r_8b_control": evaluate_policy_on_episodes(
            contract_episodes, capped_be_pol, enforce_causal_non_overlap=True
        ),
    }

    # Replay the EXACT SAME Contract-Native OOF policies onto Continuous Index under causal non-overlap
    idx_base_non_ov = evaluate_policy_on_episodes(index_episodes, NoOpStopRatchet(), enforce_causal_non_overlap=True)
    idx_sims_by_arm: dict[str, list[Phase2TradeSimulation]] = {
        "G0": idx_base_non_ov,
        "G1_plus": idx_base_non_ov,
        "G1_wide_fixed": evaluate_policy_on_episodes(
            index_episodes, nested_con["wide_fixed_policy_by_year"], enforce_causal_non_overlap=True
        ),
        "G1_wide_trail": evaluate_policy_on_episodes(
            index_episodes, nested_con["wide_trail_policy_by_year"], enforce_causal_non_overlap=True
        ),
        "G2_parametric": evaluate_policy_on_episodes(
            index_episodes, nested_con["parametric_policy_by_year"], enforce_causal_non_overlap=True
        ),
        "G2_hazard_logistic": evaluate_policy_on_episodes(
            index_episodes, nested_con["hazard_policy_by_year"], enforce_causal_non_overlap=True
        ),
        "G2_capped_2r_8b_control": evaluate_policy_on_episodes(
            index_episodes, capped_be_pol, enforce_causal_non_overlap=True
        ),
    }

    wide_ref_idx_sims = [ep.extended_sim_20b for ep in index_episodes if ep.extended_sim_20b is not None]
    wide_ref_con_sims = [ep.extended_sim_20b for ep in contract_episodes if ep.extended_sim_20b is not None]

    # Precompute full 5-fold 2020-2024 fidelity audit first so Gate 4 (`F-04` ②) checks BOTH window G0-anchored
    # `next_open` retention AND full 2020-2024 `contract_next_open_retention >= 0.88`!
    fid_2020_2024 = audit_phase2_contract_arms_fidelity(
        contract_episodes,
        policy_arms={
            "G0": policy_arms_map["G0"],
            "G1_plus": policy_arms_map["G1_plus"],
            "G1_wide_fixed": policy_arms_map["G1_wide_fixed"],
            "G1_wide_trail": policy_arms_map["G1_wide_trail"],
            "G2_parametric": policy_arms_map["G2_parametric"],
            "G2_hazard_logistic": policy_arms_map["G2_hazard_logistic"],
        },
        index_episodes=index_episodes,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        trading_calendar_days=cal_days_20_24,
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
        g0_arm_key="G0",
    )

    win_2020_2024 = _build_window_evaluation_bundle(
        eval_start="2020-01-01",
        eval_end="2024-12-31",
        eval_years=("2020", "2021", "2022", "2023", "2024"),
        min_positive_years=4,
        cal_days=cal_days_20_24,
        cl_win_sec=cl_win_sec,
        codes=bundle.codes,
        contract_episodes=contract_episodes,
        index_episodes=index_episodes,
        policy_arms_map=policy_arms_map,
        idx_sims_by_arm=idx_sims_by_arm,
        con_sims_by_arm=con_sims_by_arm,
        wide_ref_idx_sims=wide_ref_idx_sims,
        wide_ref_con_sims=wide_ref_con_sims,
        seg_stats=seg_stats,
        precomputed_fid=fid_2020_2024,
        full_2020_2024_fid_by_arm=fid_2020_2024["arms"],
    )
    win_2021_2024 = _build_window_evaluation_bundle(
        eval_start="2021-01-01",
        eval_end="2024-12-31",
        eval_years=("2021", "2022", "2023", "2024"),
        min_positive_years=3,
        cal_days=cal_days_21_24,
        cl_win_sec=cl_win_sec,
        codes=bundle.codes,
        contract_episodes=contract_episodes,
        index_episodes=index_episodes,
        policy_arms_map=policy_arms_map,
        idx_sims_by_arm=idx_sims_by_arm,
        con_sims_by_arm=con_sims_by_arm,
        wide_ref_idx_sims=wide_ref_idx_sims,
        wide_ref_con_sims=wide_ref_con_sims,
        seg_stats=seg_stats,
        full_2020_2024_fid_by_arm=fid_2020_2024["arms"],
    )

    print(
        "[5/5] Exporting & verifying SHA-256 FrozenPhase2Bundle + Binary Finale Decision Tree (ZERO 2025/2026 contact)...",
        flush=True,
    )
    primary_winner_arm = str(win_2021_2024["six_gate_audit"]["occam_selected_winner_arm"])
    if primary_winner_arm == "G1_wide_fixed":
        selected_family_out = "g1_wide_fixed"
        selected_policy_by_year = nested_con["wide_fixed_policy_by_year"]
        selected_full_policy = nested_con["full_2020_2024_wide_fixed_policy"]
    elif primary_winner_arm == "G1_wide_trail":
        selected_family_out = "g1_wide_trail"
        selected_policy_by_year = nested_con["wide_trail_policy_by_year"]
        selected_full_policy = nested_con["full_2020_2024_wide_trail_policy"]
    elif primary_winner_arm == "G2_hazard_logistic":
        selected_family_out = "hazard_logistic"
        selected_policy_by_year = nested_con["hazard_policy_by_year"]
        selected_full_policy = nested_con["full_2020_2024_hazard_policy"]
    else:
        selected_family_out = "g2_post2r_ratchet"
        selected_policy_by_year = nested_con["parametric_policy_by_year"]
        selected_full_policy = nested_con["full_2020_2024_parametric_policy"]

    max_oof_exit_ts = max(
        max(int(ep.baseline_sim.actual_exit_ts) for ep in index_episodes),
        max(int(ep.baseline_sim.actual_exit_ts) for ep in contract_episodes),
        max(int(s.actual_exit_ts) for s in con_sims_by_arm["G1_wide_fixed"]),
        max(int(s.actual_exit_ts) for s in con_sims_by_arm["G1_wide_trail"]),
        max(int(s.actual_exit_ts) for s in con_sims_by_arm["G2_parametric"]),
        max(int(s.actual_exit_ts) for s in con_sims_by_arm["G2_hazard_logistic"]),
    )
    assert max_oof_exit_ts <= DESIGN_2025_START_TS, f"OOF exit timestamp {max_oof_exit_ts} > {DESIGN_2025_START_TS}!"
    max_train_ts = int(bundle.max_train_close_ts)
    assert max_train_ts <= 1735658100 < DESIGN_2025_START_TS, f"Phase 2 train timestamp {max_train_ts} > 1735658100!"

    # Verify Fold 0 (2020) exact zero-cold-start identity across ALL arms!
    r2020_g1 = float(win_2020_2024["contracts"]["G1_plus_risk_governed_phase1"]["by_year"]["2020"]["total_weighted_net_1t_r"])
    for ak_chk in ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic"):
        r2020_a = float(win_2020_2024["contracts"][ak_chk]["by_year"]["2020"]["total_weighted_net_1t_r"])
        assert abs(r2020_a - r2020_g1) < 1e-12, f"2020 cold-start leak on {ak_chk}: {r2020_a} != {r2020_g1}"

    frozen_p2 = FrozenPhase2Bundle(
        schema="self_learner_v5_9_3_frozen_phase2_bundle",
        version=__version__,
        parent_entry_manifest_sha256=msha,
        phase1_manifest_sha256=msha,
        phase1_bundle_sha256=bsha,
        timeframe=bundle.timeframe,
        barrier=bundle.barrier,
        eval_horizon=eval_h,
        entry_mode=bundle.entry_mode,
        train_oof_start_year=2020,
        train_oof_end_year=2024,
        max_train_close_ts=max_train_ts,
        data_cutoff=DATA_CUTOFF,
        selected_family=selected_family_out,
        exit_policy=selected_full_policy,
        portfolio_risk_config=win_2021_2024["contracts"]["G2_winner"]["config"],
        nested_oof_policies_by_year={int(k): v for k, v in selected_policy_by_year.items()},
    )
    p2_manifest_path = save_frozen_phase2_bundle(
        frozen_p2,
        OUT_DIR / "frozen_phase2",
        prefix="phase2_120m_clean_15_075_hgb",
    )
    loaded_p2, p2_msha = load_verified_frozen_phase2_bundle(p2_manifest_path)
    p2_raw = json.loads(p2_manifest_path.read_text(encoding="utf-8"))
    assert loaded_p2.max_train_close_ts == max_train_ts <= 1735658100 < DESIGN_2025_START_TS
    assert loaded_p2.parent_entry_manifest_sha256 == msha

    elapsed_sec = round(time.time() - t0_all, 2)
    con_winner_sims = con_sims_by_arm[primary_winner_arm]
    idx_winner_sims = idx_sims_by_arm[primary_winner_arm]
    all_6_pass = bool(win_2021_2024["six_gate_audit"]["all_6_gates_pass"])

    binary_finale_verdict = {
        "constitution_3_round_cap_enforced": True,
        "zero_v594_iron_rule": True,
        "triggered_branch": (
            "BRANCH_A_ALL_6_GATES_PASS_NOMINATE_FOR_ZERO_TRUST_AUDIT_AND_CARTRIDGE_2"
            if all_6_pass
            else "BRANCH_B_FALSIFY_AND_SEAL_1LOT_DYNAMIC_RATCHET_PRESERVE_G1_PLUS_RISK_LAYER"
        ),
        "primary_2021_2024_all_6_gates_pass": all_6_pass,
        "primary_2021_2024_gates_passed_count": int(win_2021_2024["six_gate_audit"]["gates_passed_count"]),
        "occam_selected_winner_arm": primary_winner_arm,
    }

    payload: dict[str, Any] = {
        "schema": "self_learner_v5_9_3_phase2_last_call_oof_summary",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "version": __version__,
        "data_cutoff": DATA_CUTOFF,
        "training_domain": "contract_native_781_segments_purged_oof_dedicated_role_pools",
        "zero_2025_contact": True,
        "zero_2026_contact": True,
        "zero_cold_start_prior_leakage": True,
        "fold0_2020_policy": "noop_fixed_barrier",
        "binary_finale_verdict": binary_finale_verdict,
        "stage_a_verification": {
            "core_v1_unit_tests": "17/17 PASS",
            "self_learner_unit_tests": "62/62 PASS (total 79/79 incl. UT-1..UT-10 & F-01..F-04 regressions)",
            "independent_readonly_subagent_signoff": "PASS (64f77f8d-aa05-487a-83f7-2e6b90d43aea)",
            "canonical_prior_grid_candidates": 133,
            "dedicated_role_pool_sizes": {
                "noop_g1_plus": 1,
                "wide_fixed_2p": 6,
                "wide_trail_3p": 18,
                "post2r_floor_ratchet_4p_5p": 108,
                "hazard_logistic": 54,
            },
            "occam_free_param_penalty_r": 0.015,
            "stop_side_clamp_buffer_r": 0.20,
            "rolling_20d_min_total_units": 4.0,
            "rolling_20d_tier1_share": 0.22,
            "rolling_20d_tier2_share": 0.25,
        },
        "cartridge_ledger": {
            "this_run_2025_cartridges_burned": 0,
            "domestic_oot_2025_used_cumulative": 1,
            "domestic_oot_2025_budget": 3,
            "domestic_vault_2026_used_cumulative": 0,
            "domestic_vault_2026_budget": 1,
            "mt4_oot_2025_used_cumulative": 0,
            "mt4_oot_2025_budget": 2,
            "mt4_vault_2026_used_cumulative": 0,
            "mt4_vault_2026_budget": 1,
        },
        "runtime_audit": {
            "elapsed_sec": elapsed_sec,
            "peak_rss_mb": _peak_rss_mb(),
            "pure_oof_reconciled_index_trades_2020_2024": len(index_episodes),
            "pure_learned_oof_index_trades_2021_2024": sum(1 for e in index_episodes if (e.fold_val_year or 0) >= 2021),
            "raw_first_trigger_contract_trades_2020_2024": len(contract_episodes),
            "raw_first_trigger_contract_trades_2021_2024": sum(1 for e in contract_episodes if (e.fold_val_year or 0) >= 2021),
            "non_overlapping_contract_trades_g0_2020_2024": len(con_sims_by_arm["G0"]),
            "non_overlapping_contract_trades_winner_2020_2024": len(con_winner_sims),
            "step_a_parity_max_abs_diff_1t": max_diff_1t,
            "step_a_parity_max_abs_diff_2t": max_diff_2t,
            "subbar_incomplete_penalized_index_trades": sum(1 for s in idx_winner_sims if s.subbar_incomplete_penalized),
            "subbar_incomplete_penalized_contract_trades": sum(1 for s in con_winner_sims if s.subbar_incomplete_penalized),
            "max_oof_exit_ts": max_oof_exit_ts,
            "design_2025_start_ts": DESIGN_2025_START_TS,
        },
        "frozen_phase2_artifact": {
            "manifest_path": str(p2_manifest_path),
            "manifest_sha256": p2_msha,
            "bundle_sha256": p2_raw["manifest"]["bundle_sha256"],
            "parent_entry_manifest_sha256": msha,
            "phase1_manifest_sha256": msha,
            "phase1_bundle_sha256": bsha,
            "max_train_close_ts": max_train_ts,
            "occam_selected_winner_arm": primary_winner_arm,
            "selected_family": selected_family_out,
            "selected_full_2020_2024_policy_spec": selected_full_policy.to_spec_dict(),
        },
        "cartridge2_six_gate_audit_primary_2021_2024": win_2021_2024["six_gate_audit"],
        "cartridge2_six_gate_audit_full_2020_2024_noop2020": win_2020_2024["six_gate_audit"],
        "contract_native_nested_oof_exit_learning": {
            "fold_diagnostics": nested_con["fold_diagnostics"],
            "full_2020_2024_wide_fixed_fit": nested_con["full_2020_2024_wide_fixed_fit"],
            "full_2020_2024_wide_trail_fit": nested_con["full_2020_2024_wide_trail_fit"],
            "full_2020_2024_parametric_fit": nested_con["full_2020_2024_parametric_fit"],
            "full_2020_2024_hazard_fit": nested_con["full_2020_2024_hazard_fit"],
        },
        "index_trained_diagnostic_fold_diagnostics": nested_idx_diag["fold_diagnostics"],
        "primary_2021_2024_pure_learned_oof": {
            "contract_arms_fidelity_audit": win_2021_2024["contract_arms_fidelity_audit"],
            "index": win_2021_2024["index"],
            "contracts": win_2021_2024["contracts"],
        },
        "full_2020_2024_oof_with_noop_2020": {
            "contract_arms_fidelity_audit": win_2020_2024["contract_arms_fidelity_audit"],
            "index": win_2020_2024["index"],
            "contracts": win_2020_2024["contracts"],
        },
        "contracts_segment_audit_2020_2024": {
            "segment_stats": seg_stats,
            "audit_G0_raw": con_raw,
        },
    }

    summary_path = OUT_DIR / "v593_phase2_oof_summary.json"
    summary_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    g_2124 = win_2021_2024["six_gate_audit"]
    g_2024 = win_2020_2024["six_gate_audit"]
    print(f"\nCOMPLETE in {elapsed_sec}s! Summary written to {summary_path}", flush=True)
    print(f"Binary Finale Branch = {binary_finale_verdict['triggered_branch']}", flush=True)
    print(
        f"Primary 2021-2024 Winner = {g_2124['occam_selected_winner_arm']} | "
        f"Gates Passed = {g_2124['gates_passed_count']}/6 | All-6-Gates Pass = {g_2124['all_6_gates_pass']}",
        flush=True,
    )
    print(
        f"Full 2020-2024 (2020=NoOp) Winner = {g_2024['occam_selected_winner_arm']} | "
        f"Gates Passed = {g_2024['gates_passed_count']}/6 | All-6-Gates Pass = {g_2024['all_6_gates_pass']}",
        flush=True,
    )
    print(f"Frozen Phase 2 Manifest: {p2_manifest_path} (SHA={p2_msha[:16]}...)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
