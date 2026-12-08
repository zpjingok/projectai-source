#!/usr/bin/env python3
"""v5.9.1 Phase 2 Surgical Closure: Post-2R Profit-Floor Ratchet, Zero Cold-Start Prior & 5-Gate OOF Audit.

HARD VAULT LOCKS:
- `DATA_CUTOFF = "2024-12-31 23:59:59"` (`close_ts <= 1735689600 == DESIGN_2025_START_TS`).
- ZERO contact with `>= 2025-01-01` (`OOT_2025` & `Vault_2026` 100% untouched; 0 cartridge burn).
- Phase 1 entry base locked strictly to `step_a_120m_clean_15_075_hgb_manifest.json` (`eb538654...`),
  reading ONLY its 5 annual expanding `oof_fold_windows` (`2020..2024` pure-OOF entry stream).
- Fold 0 (`2020`, `n_train = 0`) strictly executes zero-parameter `NoOpStopRatchet()` (zero cold-start prior!).
- Primary 5-Gate evaluation on `2021-2024` (100% pure learned OOF, 813 index / contract trades) + transparent
  dual-window verification on full `2020-2024` (`2020 = NoOp`).
- Single-process serial execution with lazy per-symbol `5m` sub-bar loading (< 500 MB peak RSS).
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
from quant_lib.self_learner.archive_audit import run_contract_execution_audit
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
    simulate_dynamic_ratchet_trade,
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
OUT_DIR = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-08_v591_phase2_oof_g0_g1_g2"


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 2)


def _evaluate_five_gates_for_window(
    *,
    window_label: str,
    g0_idx: Mapping[str, Any],
    g1_idx: Mapping[str, Any],
    g2_idx: Mapping[str, Any],
    g0_con: Mapping[str, Any],
    g1_con: Mapping[str, Any],
    g2_con: Mapping[str, Any],
    cmp_idx: Mapping[str, Any],
    cmp_con: Mapping[str, Any],
    rt_idx: Mapping[str, Any],
    rt_con: Mapping[str, Any],
    nxt_ret_g2: float,
    nxt_ret_by_arm: Mapping[str, float],
    con_synth_cov: float,
    seg_stats: Mapping[str, Any],
    paired_boot_idx: Mapping[str, Any],
    paired_boot_con: Mapping[str, Any],
) -> dict[str, Any]:
    """Evaluate all 5 v5.9.1 pre-registered hard gates without any post-hoc waiver."""
    cal_g0_con = float(g0_con["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_g1_con = float(g1_con["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_g2_con = float(g2_con["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_g0_idx = float(g0_idx["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_g1_idx = float(g1_idx["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_g2_idx = float(g2_idx["account_metrics_7"]["calmar_mar"] or 0.0)

    cal_lift_vs_g0_con = float(cmp_con["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g1_con = float(cmp_con["g2_minus_g1_pure_ratchet_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g0_idx = float(cmp_idx["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    cal_lift_vs_g1_idx = float(cmp_idx["g2_minus_g1_pure_ratchet_effect"]["calmar_relative_lift"] or 0.0)

    dd_comp_vs_g0_con = float(cmp_con["g2_minus_g0_combined_phase2_effect"]["max_dd_compression_ratio"])
    dd_comp_vs_g0_idx = float(cmp_idx["g2_minus_g0_combined_phase2_effect"]["max_dd_compression_ratio"])

    peak_unprot_idx = float(g2_idx["execution_counts"]["peak_concurrent_unprotected_units"])
    peak_unprot_con = float(g2_con["execution_counts"]["peak_concurrent_unprotected_units"])

    # Gate 1: Real Main Contracts Calmar lift >= +50% vs BOTH G0 and G1+, Contracts Calmar >= 1.35,
    #         Contracts MaxDD% compression vs G0 >= 15%, and account unprotected peak <= 5.0 units!
    gate1_pass = bool(
        cal_lift_vs_g0_con >= 0.50
        and cal_lift_vs_g1_con >= 0.50
        and cal_g2_con >= 1.35
        and dd_comp_vs_g0_con >= 0.15
        and peak_unprot_con <= 5.0 + 1e-9
        and peak_unprot_idx <= 5.0 + 1e-9
    )

    # Gate 2: Max single sector risk share <= 26.0% AND Precious Metals risk share <= 20.0%
    max_sec_idx = float(g2_idx["account_metrics_7"]["max_sector_risk_share"])
    max_sec_con = float(g2_con["account_metrics_7"]["max_sector_risk_share"])
    pm_sec_idx = float(g2_idx["account_metrics_7"]["precious_metals_risk_share"])
    pm_sec_con = float(g2_con["account_metrics_7"]["precious_metals_risk_share"])
    gate2_pass = bool(
        max_sec_con <= 0.26 + 1e-9
        and pm_sec_con <= 0.20 + 1e-9
        and max_sec_idx <= 0.26 + 1e-9
        and pm_sec_idx <= 0.20 + 1e-9
    )

    # Gate 3: Anti-lottery guardrail + Right-tail retention:
    #         Top 10% big-trend winner profit retention >= 95.0%,
    #         Real Main Contracts Ex-Top 5% trades net R >= max(G0, G1+) (not inferior to G0 or G1+!),
    #         and Real Main Contracts cluster win rate >= 37.5%!
    top10_ret_idx = float(rt_idx["top10pct_realized_net_1t_r_retention"])
    top10_ret_con = float(rt_con["top10pct_realized_net_1t_r_retention"])
    ex5_g0_con = float(g0_con["constitution_metrics_7"]["ex_top5pct_trades_net_1t_r"])
    ex5_g1_con = float(g1_con["constitution_metrics_7"]["ex_top5pct_trades_net_1t_r"])
    ex5_g2_con = float(g2_con["constitution_metrics_7"]["ex_top5pct_trades_net_1t_r"])
    ex5_unw_g0_con = float(g0_con["constitution_metrics_7"]["ex_top5pct_unweighted_trades_net_1t_r"])
    ex5_unw_g1_con = float(g1_con["constitution_metrics_7"]["ex_top5pct_unweighted_trades_net_1t_r"])
    ex5_unw_g2_con = float(g2_con["constitution_metrics_7"]["ex_top5pct_unweighted_trades_net_1t_r"])
    cl_wr_g2_con = float(g2_con["constitution_metrics_7"]["cluster_win_rate_1t"])
    gate3_pass = bool(
        top10_ret_con >= 0.95
        and top10_ret_idx >= 0.95
        and ex5_g2_con >= max(ex5_g0_con, ex5_g1_con) - 1e-9
        and cl_wr_g2_con >= 0.375
    )

    # Gate 4: 100% Real Main Contracts same-arm cluster expectancy retention >= 75.0% & next_open >= 88.0%
    g2_con_cl_sig = float(g2_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"])
    g2_idx_cl_sig = float(g2_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"])
    con_ret_g2 = g2_con_cl_sig / max(1e-12, g2_idx_cl_sig) if g2_idx_cl_sig > 1e-12 else 0.0
    gate4_pass = bool(
        abs(con_synth_cov - 1.0) <= 1e-9
        and con_ret_g2 >= 0.75
        and nxt_ret_g2 >= 0.88
    )

    # Gate 5: Unconfounded same-entry paired 2-tick cluster mean delta > 0 AND block bootstrap one-sided p < 0.05
    d2_con = float(paired_boot_con["paired_cluster_mean_delta_2t_r"])
    p2_con = float(paired_boot_con["block_bootstrap_p_one_sided_2t"])
    d2_idx = float(paired_boot_idx["paired_cluster_mean_delta_2t_r"])
    p2_idx = float(paired_boot_idx["block_bootstrap_p_one_sided_2t"])
    gate5_pass = bool(
        d2_con > 0.0
        and p2_con < 0.05
        and d2_idx > 0.0
        and p2_idx < 0.05
    )

    return {
        "window": window_label,
        "all_5_gates_pass": bool(gate1_pass and gate2_pass and gate3_pass and gate4_pass and gate5_pass),
        "gate1_contracts_calmar_dd_and_unprotected_cap": {
            "pass": gate1_pass,
            "min_calmar_lift_vs_g0_and_g1": 0.50,
            "min_contracts_calmar": 1.35,
            "min_contracts_max_dd_compression_vs_g0": 0.15,
            "max_allowed_unprotected_concurrent_units": 5.0,
            "contracts_calmar_g0": cal_g0_con,
            "contracts_calmar_g1_plus": cal_g1_con,
            "contracts_calmar_g2": cal_g2_con,
            "contracts_calmar_lift_vs_g0": cal_lift_vs_g0_con,
            "contracts_calmar_lift_vs_g1_plus": cal_lift_vs_g1_con,
            "contracts_max_dd_g0": g0_con["account_metrics_7"]["max_dd_pct"],
            "contracts_max_dd_g1_plus": g1_con["account_metrics_7"]["max_dd_pct"],
            "contracts_max_dd_g2": g2_con["account_metrics_7"]["max_dd_pct"],
            "contracts_max_dd_compression_vs_g0": dd_comp_vs_g0_con,
            "contracts_peak_unprotected_units": peak_unprot_con,
            "index_calmar_g0": cal_g0_idx,
            "index_calmar_g1_plus": cal_g1_idx,
            "index_calmar_g2": cal_g2_idx,
            "index_calmar_lift_vs_g0": cal_lift_vs_g0_idx,
            "index_calmar_lift_vs_g1_plus": cal_lift_vs_g1_idx,
            "index_max_dd_g0": g0_idx["account_metrics_7"]["max_dd_pct"],
            "index_max_dd_g2": g2_idx["account_metrics_7"]["max_dd_pct"],
            "index_max_dd_compression_vs_g0": dd_comp_vs_g0_idx,
            "index_peak_unprotected_units": peak_unprot_idx,
        },
        "gate2_dual_dimension_sector_crowding_cap": {
            "pass": gate2_pass,
            "max_allowed_single_sector_share": 0.26,
            "max_allowed_precious_metals_share": 0.20,
            "contracts_max_sector_risk_share": max_sec_con,
            "contracts_max_sector_name": g2_con["account_metrics_7"]["max_sector_name"],
            "contracts_precious_metals_risk_share": pm_sec_con,
            "index_max_sector_risk_share": max_sec_idx,
            "index_max_sector_name": g2_idx["account_metrics_7"]["max_sector_name"],
            "index_precious_metals_risk_share": pm_sec_idx,
        },
        "gate3_anti_lottery_and_right_tail_retention": {
            "pass": gate3_pass,
            "min_top10pct_profit_retention": 0.95,
            "min_contracts_cluster_win_rate": 0.375,
            "contracts_top10pct_profit_retention": top10_ret_con,
            "index_top10pct_profit_retention": top10_ret_idx,
            "contracts_ex_top5pct_weighted_net_1t_r_g0": ex5_g0_con,
            "contracts_ex_top5pct_weighted_net_1t_r_g1_plus": ex5_g1_con,
            "contracts_ex_top5pct_weighted_net_1t_r_g2": ex5_g2_con,
            "contracts_ex_top5pct_unweighted_net_1t_r_g0": ex5_unw_g0_con,
            "contracts_ex_top5pct_unweighted_net_1t_r_g1_plus": ex5_unw_g1_con,
            "contracts_ex_top5pct_unweighted_net_1t_r_g2": ex5_unw_g2_con,
            "contracts_cluster_win_rate_1t_g2": cl_wr_g2_con,
            "index_right_tail_audit": rt_idx,
            "contracts_right_tail_audit": rt_con,
        },
        "gate4_100pct_contracts_same_arm_and_next_open_fidelity": {
            "pass": gate4_pass,
            "contract_segment_synthesis_coverage": con_synth_cov,
            "synthesized_segments": seg_stats["session_synthesized_segments"],
            "total_segments": seg_stats["total_segments"],
            "min_required_contract_retention": 0.75,
            "g2_contract_same_arm_cluster_expectancy_retention": con_ret_g2,
            "min_required_next_open_retention": 0.88,
            "g2_next_open_cluster_expectancy_retention": nxt_ret_g2,
            "next_open_retention_by_arm": dict(nxt_ret_by_arm),
        },
        "gate5_paired_same_trade_ratchet_significance": {
            "pass": gate5_pass,
            "max_allowed_one_sided_p": 0.05,
            "contracts_paired_cluster_mean_delta_2t_r": d2_con,
            "contracts_block_bootstrap_p_one_sided_2t": p2_con,
            "contracts_calendar_10d_p_one_sided_2t": paired_boot_con["calendar_10d_block_p_one_sided_2t"],
            "index_paired_cluster_mean_delta_2t_r": d2_idx,
            "index_block_bootstrap_p_one_sided_2t": p2_idx,
            "index_calendar_10d_p_one_sided_2t": paired_boot_idx["calendar_10d_block_p_one_sided_2t"],
            "contracts_paired_bootstrap_detail": dict(paired_boot_con),
            "index_paired_bootstrap_detail": dict(paired_boot_idx),
        },
    }


def _build_window_quadrant_bundle(
    *,
    eval_start: str,
    eval_end: str,
    cal_days: Sequence[str],
    cl_win_sec: int,
    codes: Sequence[str],
    idx_base_sims: Sequence[Phase2TradeSimulation],
    idx_param_sims: Sequence[Phase2TradeSimulation],
    idx_haz_sims: Sequence[Phase2TradeSimulation],
    idx_cap_sims: Sequence[Phase2TradeSimulation],
    idx_nxt_base_sims: Sequence[Phase2TradeSimulation],
    idx_nxt_param_sims: Sequence[Phase2TradeSimulation],
    idx_nxt_haz_sims: Sequence[Phase2TradeSimulation],
    con_base_sims: Sequence[Phase2TradeSimulation],
    con_param_sims: Sequence[Phase2TradeSimulation],
    con_haz_sims: Sequence[Phase2TradeSimulation],
    con_cap_sims: Sequence[Phase2TradeSimulation],
    wide_ref_sims: Sequence[Phase2TradeSimulation],
    selected_family: str,
    seg_stats: Mapping[str, Any],
) -> dict[str, Any]:
    """Run G0 vs G1+ vs G2 across Index & 100% Real Main Contracts on `[eval_start, eval_end]`."""
    kw_common = dict(
        trading_calendar_days=cal_days,
        eval_start_date=eval_start,
        eval_end_date=eval_end,
        cluster_window_sec=cl_win_sec,
        universe_symbols=codes,
        include_accepted_ledger=True,
    )
    g0_i = run_portfolio_simulation(idx_base_sims, config=UNCONSTRAINED_G0_RISK_CONFIG, **kw_common)
    g1_i = run_portfolio_simulation(idx_base_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2p_i = run_portfolio_simulation(idx_param_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2h_i = run_portfolio_simulation(idx_haz_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2cap_i = run_portfolio_simulation(idx_cap_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g0p_uncon_i = run_portfolio_simulation(idx_param_sims, config=UNCONSTRAINED_G0_RISK_CONFIG, **kw_common)
    g0h_uncon_i = run_portfolio_simulation(idx_haz_sims, config=UNCONSTRAINED_G0_RISK_CONFIG, **kw_common)

    g0_nxt_i = run_portfolio_simulation(idx_nxt_base_sims, config=UNCONSTRAINED_G0_RISK_CONFIG, **kw_common)
    g1_nxt_i = run_portfolio_simulation(idx_nxt_base_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2p_nxt_i = run_portfolio_simulation(idx_nxt_param_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2h_nxt_i = run_portfolio_simulation(idx_nxt_haz_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)

    g0_c = run_portfolio_simulation(con_base_sims, config=UNCONSTRAINED_G0_RISK_CONFIG, **kw_common)
    g1_c = run_portfolio_simulation(con_base_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2p_c = run_portfolio_simulation(con_param_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2h_c = run_portfolio_simulation(con_haz_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)
    g2cap_c = run_portfolio_simulation(con_cap_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, **kw_common)

    is_haz = selected_family == "hazard_logistic"
    g2s_i = g2h_i if is_haz else g2p_i
    g2s_nxt_i = g2h_nxt_i if is_haz else g2p_nxt_i
    g2s_c = g2h_c if is_haz else g2p_c
    idx_sel_sims = idx_haz_sims if is_haz else idx_param_sims
    con_sel_sims = con_haz_sims if is_haz else con_param_sims

    nxt_ret_by_arm = {
        "G0": g0_nxt_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g0_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G1_plus": g1_nxt_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g1_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_parametric": g2p_nxt_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2p_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_hazard_logistic": g2h_nxt_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2h_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_selected": g2s_nxt_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2s_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
    }

    rt_p_i = compute_paired_right_tail_retention(
        idx_base_sims, idx_param_sims, reference_wide_sims=wide_ref_sims, eval_start_date=eval_start, eval_end_date=eval_end
    )
    rt_h_i = compute_paired_right_tail_retention(
        idx_base_sims, idx_haz_sims, reference_wide_sims=wide_ref_sims, eval_start_date=eval_start, eval_end_date=eval_end
    )
    rt_p_c = compute_paired_right_tail_retention(
        con_base_sims, con_param_sims, eval_start_date=eval_start, eval_end_date=eval_end
    )
    rt_h_c = compute_paired_right_tail_retention(
        con_base_sims, con_haz_sims, eval_start_date=eval_start, eval_end_date=eval_end
    )
    rt_cap_c = compute_paired_right_tail_retention(
        con_base_sims, con_cap_sims, eval_start_date=eval_start, eval_end_date=eval_end
    )
    rt_sel_i = rt_h_i if is_haz else rt_p_i
    rt_sel_c = rt_h_c if is_haz else rt_p_c

    cmp_sel_i = compare_portfolio_arms(
        g0_i, g1_i, g2s_i, raw_baseline_sims=idx_base_sims, raw_g2_sims=idx_sel_sims, cluster_window_sec=cl_win_sec
    )
    cmp_param_i = compare_portfolio_arms(
        g0_i, g1_i, g2p_i, raw_baseline_sims=idx_base_sims, raw_g2_sims=idx_param_sims, cluster_window_sec=cl_win_sec
    )
    cmp_haz_i = compare_portfolio_arms(
        g0_i, g1_i, g2h_i, raw_baseline_sims=idx_base_sims, raw_g2_sims=idx_haz_sims, cluster_window_sec=cl_win_sec
    )
    cmp_sel_c = compare_portfolio_arms(
        g0_c, g1_c, g2s_c, raw_baseline_sims=con_base_sims, raw_g2_sims=con_sel_sims, cluster_window_sec=cl_win_sec
    )
    cmp_param_c = compare_portfolio_arms(
        g0_c, g1_c, g2p_c, raw_baseline_sims=con_base_sims, raw_g2_sims=con_param_sims, cluster_window_sec=cl_win_sec
    )
    cmp_haz_c = compare_portfolio_arms(
        g0_c, g1_c, g2h_c, raw_baseline_sims=con_base_sims, raw_g2_sims=con_haz_sims, cluster_window_sec=cl_win_sec
    )

    def _ret_vs_idx(arm_c: Mapping[str, Any], arm_i: Mapping[str, Any]) -> dict[str, float]:
        ci_c = arm_c["constitution_metrics_7"]
        ci_i = arm_i["constitution_metrics_7"]
        ac_c = arm_c["account_metrics_7"]
        ac_i = arm_i["account_metrics_7"]
        return {
            "cluster_exp_retention": float(ci_c["cluster_expectancy_net_1t_sigma"])
            / max(1e-12, float(ci_i["cluster_expectancy_net_1t_sigma"])),
            "cluster_exp_2t_retention": float(ci_c["cluster_expectancy_net_2t_sigma"])
            / max(1e-12, float(ci_i["cluster_expectancy_net_2t_sigma"])),
            "cluster_wr_decay": float(ci_i["cluster_win_rate_1t"] - ci_c["cluster_win_rate_1t"]),
            "cagr_retention": float(ac_c["cagr"]) / max(1e-12, float(ac_i["cagr"])),
        }

    ret_vs_index = {
        "G0": _ret_vs_idx(g0_c, g0_i),
        "G1_plus": _ret_vs_idx(g1_c, g1_i),
        "G2_selected": _ret_vs_idx(g2s_c, g2s_i),
        "G2_parametric": _ret_vs_idx(g2p_c, g2p_i),
        "G2_hazard_logistic": _ret_vs_idx(g2h_c, g2h_i),
        "G2_capped_2r_8b_control": _ret_vs_idx(g2cap_c, g2cap_i),
    }

    con_synth_cov = float(seg_stats["session_synthesized_segments"]) / float(max(1, seg_stats["total_segments"]))
    paired_boot_i = cmp_sel_i["unconfounded_paired_exit_bootstrap"]
    paired_boot_c = cmp_sel_c["unconfounded_paired_exit_bootstrap"]

    five_gates = _evaluate_five_gates_for_window(
        window_label=f"{eval_start[:4]}_{eval_end[:4]}",
        g0_idx=g0_i,
        g1_idx=g1_i,
        g2_idx=g2s_i,
        g0_con=g0_c,
        g1_con=g1_c,
        g2_con=g2s_c,
        cmp_idx=cmp_sel_i,
        cmp_con=cmp_sel_c,
        rt_idx=rt_sel_i,
        rt_con=rt_sel_c,
        nxt_ret_g2=float(nxt_ret_by_arm["G2_selected"]),
        nxt_ret_by_arm=nxt_ret_by_arm,
        con_synth_cov=con_synth_cov,
        seg_stats=seg_stats,
        paired_boot_idx=paired_boot_i,
        paired_boot_con=paired_boot_c,
    )

    return {
        "five_gate_audit": five_gates,
        "index": {
            "G0_unconstrained_phase1": strip_internal_portfolio_ledger(g0_i),
            "G1_plus_risk_governed_phase1": strip_internal_portfolio_ledger(g1_i),
            "G2_selected": strip_internal_portfolio_ledger(g2s_i),
            "G2_parametric": strip_internal_portfolio_ledger(g2p_i),
            "G2_hazard_logistic": strip_internal_portfolio_ledger(g2h_i),
            "G2_capped_2r_8b_control": strip_internal_portfolio_ledger(g2cap_i),
            "G0_parametric_unconstrained": strip_internal_portfolio_ledger(g0p_uncon_i),
            "G0_hazard_unconstrained": strip_internal_portfolio_ledger(g0h_uncon_i),
            "next_open_retention_by_arm": nxt_ret_by_arm,
            "right_tail_audit_parametric": rt_p_i,
            "right_tail_audit_hazard": rt_h_i,
            "comparisons_selected": cmp_sel_i,
            "comparisons_parametric": cmp_param_i,
            "comparisons_hazard": cmp_haz_i,
        },
        "contracts": {
            "G0_unconstrained_phase1": strip_internal_portfolio_ledger(g0_c),
            "G1_plus_risk_governed_phase1": strip_internal_portfolio_ledger(g1_c),
            "G2_selected": strip_internal_portfolio_ledger(g2s_c),
            "G2_parametric": strip_internal_portfolio_ledger(g2p_c),
            "G2_hazard_logistic": strip_internal_portfolio_ledger(g2h_c),
            "G2_capped_2r_8b_control": strip_internal_portfolio_ledger(g2cap_c),
            "right_tail_audit_parametric": rt_p_c,
            "right_tail_audit_hazard": rt_h_c,
            "right_tail_audit_capped_control": rt_cap_c,
            "comparisons_selected": cmp_sel_c,
            "comparisons_parametric": cmp_param_c,
            "comparisons_hazard": cmp_haz_c,
            "retention_vs_index_by_arm": ret_vs_index,
        },
    }


def main() -> int:
    t0_all = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] Loading & cryptographically verifying Phase 1 frozen bundle (v{__version__})...", flush=True)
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

    print("[2/5] Extracting exact 2020-2024 Pure-OOF entry episodes & auditing bit-for-bit parity vs Step A report...", flush=True)
    cost_specs = load_cost_specs()
    eval_h = int(bundle.eval_horizon)
    cl_win_sec = max(int(TF_SECONDS[bundle.timeframe]) * 4, 3600)

    episodes: list[PrecomputedEntryEpisode] = []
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
                entry_mode=bundle.entry_mode,
                sub_series=sub,
                fold_val_year=int(oof_val_year[i_bar]),
                entry_edge_score=float(oof_edge[i_bar]),
            )
            r1_lbl = float(tbl.net_ret_1t_by_h[eval_h][i_bar])
            r2_lbl = float(tbl.net_ret_2t_by_h[eval_h][i_bar])
            if abs(ep_obj.baseline_sim.net_1t_sigma - r1_lbl) > 1e-11 or abs(ep_obj.baseline_sim.net_2t_sigma - r2_lbl) > 1e-11:
                raise AssertionError(
                    f"Bit-for-bit parity mismatch on {code} bar {i_bar}: "
                    f"sim=({ep_obj.baseline_sim.net_1t_sigma}, {ep_obj.baseline_sim.net_2t_sigma}) vs labels=({r1_lbl}, {r2_lbl})"
                )
            episodes.append(ep_obj)

        del sub, ff, lo, so, ser

    p1_rep = json.loads(PHASE1_REPORT.read_text(encoding="utf-8"))
    ref_events = [
        e for e in p1_rep["candidate_scorecard"]["event_audit_digest"] if e.get("status") == "matured_filled"
    ]
    assert len(episodes) == len(ref_events), f"Pure-OOF trade count mismatch: {len(episodes)} vs {len(ref_events)}"
    ep_map = {(e.symbol, e.decision_close_ts, e.direction): e.baseline_sim for e in episodes}
    max_diff_1t = 0.0
    max_diff_2t = 0.0
    for re_ev in ref_events:
        k_ev = (str(re_ev["symbol"]), int(re_ev["decision_close_ts"]), int(re_ev["direction"]))
        assert k_ev in ep_map, f"Missing pure-OOF event {k_ev}"
        max_diff_1t = max(max_diff_1t, abs(ep_map[k_ev].net_1t_sigma - float(re_ev["net_1t_sigma"])))
        max_diff_2t = max(max_diff_2t, abs(ep_map[k_ev].net_2t_sigma - float(re_ev["net_2t_sigma"])))
    assert max_diff_1t < 1e-12 and max_diff_2t < 1e-12
    subbar_penalized_base_cnt = sum(1 for e in episodes if e.baseline_sim.subbar_incomplete_penalized)
    print(
        f"  -> Reconciled {len(episodes)}/{len(ref_events)} Pure-OOF episodes with max_abs_diff=({max_diff_1t:.2e}, {max_diff_2t:.2e}), "
        f"subbar_incomplete={subbar_penalized_base_cnt}! RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    cal_days_20_24 = extract_trading_calendar_days(
        close_ts_for_calendar, start_date="2020-01-01", end_date="2024-12-31", codes=bundle.codes
    )
    cal_days_21_24 = [d for d in cal_days_20_24 if d >= "2021-01-01"]

    print("[3/5] Running v5.9.1 Nested Expanding Pure-OOF Exit Learning (2020=NoOp, Post-2R Profit Floor, Unbiased Hazard)...", flush=True)
    nested = run_nested_expanding_oof_exit_learning(episodes, bundle.oof_fold_windows, min_right_tail_retention=0.95)
    assert nested["parametric_policy_by_year"][2020].policy_name == "noop_fixed_barrier"
    assert nested["hazard_policy_by_year"][2020].policy_name == "noop_fixed_barrier"

    # Pre-select winning family strictly on 2021-2024 Pure Learned Index OOF (Constitution Research Loop Rule 3:
    # Logistic Hazard must beat simpler 5-param Parametric by >2% relative Calmar while passing Top 10% RT >= 95%)
    g0_idx_21_24_sel = run_portfolio_simulation(
        nested["baseline_sims"],
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2p_idx_21_24_sel = run_portfolio_simulation(
        nested["parametric_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2h_idx_21_24_sel = run_portfolio_simulation(
        nested["hazard_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    wide_ref_sims = [ep.extended_sim_20b for ep in episodes if ep.extended_sim_20b is not None]
    rt_p_21_24 = compute_paired_right_tail_retention(
        nested["baseline_sims"], nested["parametric_oof_sims"],
        reference_wide_sims=wide_ref_sims, eval_start_date="2021-01-01", eval_end_date="2024-12-31",
    )
    rt_h_21_24 = compute_paired_right_tail_retention(
        nested["baseline_sims"], nested["hazard_oof_sims"],
        reference_wide_sims=wide_ref_sims, eval_start_date="2021-01-01", eval_end_date="2024-12-31",
    )
    cal_p = float(g2p_idx_21_24_sel["account_metrics_7"]["calmar_mar"] or 0.0)
    cal_h = float(g2h_idx_21_24_sel["account_metrics_7"]["calmar_mar"] or 0.0)
    rt_p = float(rt_p_21_24["top10pct_realized_net_1t_r_retention"])
    rt_h = float(rt_h_21_24["top10pct_realized_net_1t_r_retention"])
    dd_ok_h = g2h_idx_21_24_sel["account_metrics_7"]["max_dd_pct"] < g0_idx_21_24_sel["account_metrics_7"]["max_dd_pct"]
    if (rt_h >= 0.95) and dd_ok_h and (cal_h > cal_p * 1.02):
        selected_family = "hazard_logistic"
        selected_policy_by_year = nested["hazard_policy_by_year"]
        selected_full_policy = nested["full_2020_2024_hazard_policy"]
    else:
        selected_family = "parametric"
        selected_policy_by_year = nested["parametric_policy_by_year"]
        selected_full_policy = nested["full_2020_2024_parametric_policy"]

    def _replay_nested_next_open(pol_by_year: dict[int, Any] | None, fixed_pol: Any | None = None) -> list[Phase2TradeSimulation]:
        out_n: list[Phase2TradeSimulation] = []
        for ep in episodes:
            if ep.entry_idx + 1 >= ep.series.n:
                continue
            pol_use = (
                pol_by_year[int(ep.fold_val_year)]
                if (pol_by_year is not None and ep.fold_val_year in pol_by_year)
                else (fixed_pol or NoOpStopRatchet())
            )
            out_n.append(
                simulate_dynamic_ratchet_trade(
                    ep.series,
                    ep.entry_idx,
                    ep.direction,
                    ep.sigma_log_entry,
                    policy=pol_use,
                    barrier=ep.barrier,
                    eval_horizon=ep.eval_horizon,
                    entry_mode="next_open",
                    sub_series=ep.sub_series,
                    fold_val_year=ep.fold_val_year,
                    entry_edge_score=ep.entry_edge_score,
                )
            )
        return out_n

    nxt_base_sims = _replay_nested_next_open(None, NoOpStopRatchet())
    nxt_param_sims = _replay_nested_next_open(nested["parametric_policy_by_year"])
    nxt_haz_sims = _replay_nested_next_open(nested["hazard_policy_by_year"])

    # Falsified Capped-TP (+2.0R, 8-bar) + Early Breakeven Ablation Control (transparently retained per Iron Rule 9)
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
    capped_be_idx_sims = evaluate_policy_on_episodes(episodes, capped_be_pol)

    print(
        f"  -> Selected Family = '{selected_family}' (2021-2024 Index Calmar: parametric={cal_p:.3f} [Top10RT={rt_p:.1%}] "
        f"vs hazard={cal_h:.3f} [Top10RT={rt_h:.1%}]). RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    print("[4/5] Running 781/781 (100%) Specific Main-Contract Replay across G0 / G1+ / G2 in a single pass...", flush=True)
    con_base = run_contract_execution_audit(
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
        extra_phase2_policy_arms={
            "parametric": nested["parametric_policy_by_year"],
            "hazard": nested["hazard_policy_by_year"],
            "capped_ctrl": capped_be_pol,
        },
    )
    con_extra = con_base.pop("extra_phase2_simulations")
    con_param_sims = con_extra["parametric"]
    con_haz_sims = con_extra["hazard"]
    con_capped_sims = con_extra["capped_ctrl"]

    seg_stats = con_base["segment_stats"]
    win_2021_2024 = _build_window_quadrant_bundle(
        eval_start="2021-01-01",
        eval_end="2024-12-31",
        cal_days=cal_days_21_24,
        cl_win_sec=cl_win_sec,
        codes=bundle.codes,
        idx_base_sims=nested["baseline_sims"],
        idx_param_sims=nested["parametric_oof_sims"],
        idx_haz_sims=nested["hazard_oof_sims"],
        idx_cap_sims=capped_be_idx_sims,
        idx_nxt_base_sims=nxt_base_sims,
        idx_nxt_param_sims=nxt_param_sims,
        idx_nxt_haz_sims=nxt_haz_sims,
        con_base_sims=con_base["phase2_simulations"],
        con_param_sims=con_param_sims,
        con_haz_sims=con_haz_sims,
        con_cap_sims=con_capped_sims,
        wide_ref_sims=wide_ref_sims,
        selected_family=selected_family,
        seg_stats=seg_stats,
    )
    win_2020_2024 = _build_window_quadrant_bundle(
        eval_start="2020-01-01",
        eval_end="2024-12-31",
        cal_days=cal_days_20_24,
        cl_win_sec=cl_win_sec,
        codes=bundle.codes,
        idx_base_sims=nested["baseline_sims"],
        idx_param_sims=nested["parametric_oof_sims"],
        idx_haz_sims=nested["hazard_oof_sims"],
        idx_cap_sims=capped_be_idx_sims,
        idx_nxt_base_sims=nxt_base_sims,
        idx_nxt_param_sims=nxt_param_sims,
        idx_nxt_haz_sims=nxt_haz_sims,
        con_base_sims=con_base["phase2_simulations"],
        con_param_sims=con_param_sims,
        con_haz_sims=con_haz_sims,
        con_cap_sims=con_capped_sims,
        wide_ref_sims=wide_ref_sims,
        selected_family=selected_family,
        seg_stats=seg_stats,
    )

    print("[5/5] Exporting & verifying SHA-256 FrozenPhase2Bundle (max_train_close_ts <= 1735658100, ZERO 2025/2026 contact)...", flush=True)
    con_primary_sims = con_haz_sims if selected_family == "hazard_logistic" else con_param_sims
    max_oof_exit_ts = max(
        max(int(ep.baseline_sim.actual_exit_ts) for ep in episodes),
        max(int(s.actual_exit_ts) for s in nested["parametric_oof_sims"]),
        max(int(s.actual_exit_ts) for s in nested["hazard_oof_sims"]),
        max(int(s.actual_exit_ts) for s in con_primary_sims),
    )
    assert max_oof_exit_ts <= DESIGN_2025_START_TS, f"OOF exit timestamp {max_oof_exit_ts} > {DESIGN_2025_START_TS}!"
    max_train_ts = int(bundle.max_train_close_ts)
    assert max_train_ts <= 1735658100 < DESIGN_2025_START_TS, f"Phase 2 train timestamp {max_train_ts} > 1735658100!"

    frozen_p2 = FrozenPhase2Bundle(
        schema="self_learner_v5_9_1_frozen_phase2_bundle",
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
        selected_family=selected_family,
        exit_policy=selected_full_policy,
        portfolio_risk_config=win_2021_2024["index"]["G2_selected"]["config"],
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

    con_base_clean = {k: v for k, v in con_base.items() if k != "phase2_simulations"}

    elapsed_sec = round(time.time() - t0_all, 2)
    payload: dict[str, Any] = {
        "schema": "self_learner_v5_9_1_phase2_oof_g0_g1_g2_summary",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "version": __version__,
        "data_cutoff": DATA_CUTOFF,
        "zero_2025_contact": True,
        "zero_2026_contact": True,
        "zero_cold_start_prior_leakage": True,
        "fold0_2020_policy": "noop_fixed_barrier",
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
            "pure_oof_reconciled_trades_2020_2024": len(episodes),
            "pure_learned_oof_trades_2021_2024": sum(1 for e in episodes if (e.fold_val_year or 0) >= 2021),
            "step_a_parity_max_abs_diff_1t": max_diff_1t,
            "step_a_parity_max_abs_diff_2t": max_diff_2t,
            "subbar_incomplete_penalized_index_trades": subbar_penalized_base_cnt,
            "subbar_incomplete_penalized_contract_trades": sum(
                1 for s in con_primary_sims if s.subbar_incomplete_penalized
            ),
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
            "selected_family": selected_family,
            "selected_full_2020_2024_policy_spec": selected_full_policy.to_spec_dict(),
        },
        "cartridge2_five_gate_audit_primary_2021_2024": win_2021_2024["five_gate_audit"],
        "cartridge2_five_gate_audit_full_2020_2024_noop2020": win_2020_2024["five_gate_audit"],
        "nested_oof_exit_learning": {
            "fold_diagnostics": nested["fold_diagnostics"],
            "full_2020_2024_parametric_fit": nested["full_2020_2024_parametric_fit"],
            "full_2020_2024_hazard_fit": nested["full_2020_2024_hazard_fit"],
        },
        "primary_2021_2024_pure_learned_oof": {
            "index": win_2021_2024["index"],
            "contracts": win_2021_2024["contracts"],
        },
        "full_2020_2024_oof_with_noop_2020": {
            "index": win_2020_2024["index"],
            "contracts": win_2020_2024["contracts"],
        },
        "contracts_segment_audit_2020_2024": {
            "segment_stats": seg_stats,
            "audit_G0_raw": con_base_clean,
        },
    }

    summary_json_text = json.dumps(payload, indent=2, ensure_ascii=False)
    v591_summary_path = OUT_DIR / "v591_phase2_oof_summary.json"
    v591_summary_path.write_text(summary_json_text, encoding="utf-8")

    g_2124 = win_2021_2024["five_gate_audit"]
    g_2024 = win_2020_2024["five_gate_audit"]
    print(f"\nCOMPLETE in {elapsed_sec}s! Summary written to {v591_summary_path}", flush=True)
    print(f"Primary 2021-2024 All-5-Gates Pass = {g_2124['all_5_gates_pass']}", flush=True)
    print(f"Full 2020-2024 (2020=NoOp) All-5-Gates Pass = {g_2024['all_5_gates_pass']}", flush=True)
    print(f"Frozen Phase 2 Manifest: {p2_manifest_path} (SHA={p2_msha[:16]}...)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
