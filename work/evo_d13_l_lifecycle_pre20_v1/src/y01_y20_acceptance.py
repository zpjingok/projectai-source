"""Y01-Y20 deterministic acceptance evaluator + code_budget.json + summary.json builder.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .binding import (
    EXPECTED_DECISION_BARS,
    FAMILY_BUDGET_CAPS,
    FLOAT_ABS_TOL,
    GOVERNANCE_LOCKS,
    L_PARQUET_FILENAMES_5,
    PRE20_CUTOFF_TS,
    REQUIRED_FINDINGS_CHAPTERS_8,
    STAGE_C_BATCH1_CAP,
    WORK_ORDER_ID,
    VERSION,
)
from .canonical import measure_code_budget, write_pretty_json
from .input_firewall import audit_src_ast_firewall, validate_discovery_interface_v2


def build_y01_y20_and_summary(
    *,
    card_root: Path,
    upstream_integrity: Dict[str, Any],
    contracts: Dict[str, Any],
    table_manifests: Dict[str, Dict[str, Any]],
    wave_ref_audit: Dict[str, Any],
    causal_audit: Dict[str, Any],
    stage_b_outputs: Dict[str, Any],
    stage_c_outputs: Dict[str, Any],
    di_v2_raw: Dict[str, Any],
    findings_text: str,
) -> Dict[str, Any]:
    """Evaluate all Y01-Y20 acceptance gates and write code_budget.json, y01_y20_acceptance.json, summary.json."""
    code_budget = measure_code_budget(card_root)
    ast_audit = audit_src_ast_firewall(card_root)

    ub = contracts["contract/UPSTREAM_BINDING.json"]
    nb_assert = ub["nb_l3_ext01_frozen_assertions"]
    nb_check = validate_discovery_interface_v2(
        di_v2_raw,
        semantic_layers_enum=nb_assert["semantic_layers_enum_4"],
        daily_ma60_classification=nb_assert["daily_ma60_classification"],
        r21_actual=nb_assert["r21_upstream_actual"],
    )

    univ = stage_b_outputs["universe_conservation"]
    l_dist = stage_b_outputs["lifecycle_distribution"]
    cens = stage_b_outputs["censoring_audit"]
    sb_gate = stage_b_outputs["stage_b_power_gate"]

    sc_ev = stage_c_outputs.get("evidence", {})
    mce = sc_ev.get("matched_counterexamples", {})
    bud = sc_ev.get("discovery_budget_receipt", {})
    tab = sc_ev.get("temporal_ablation", {})
    bgi = sc_ev.get("background_interaction", {})
    f07 = sc_ev.get("f07_entry_timing_audit", {})
    plat = sc_ev.get("plateau_stability_audit", {})
    stab = sc_ev.get("symbol_year_stability", {})

    pi = causal_audit["prefix_invariance"]
    tables_exact_5 = sorted(table_manifests.keys()) == sorted(L_PARQUET_FILENAMES_5)
    all_8_chapters_present = all(ch in findings_text for ch in REQUIRED_FINDINGS_CHAPTERS_8)

    gates: Dict[str, Dict[str, Any]] = {
        "Y01_UPSTREAM_ZERO_DRIFT": {
            "passed": bool(upstream_integrity["passed"]),
            "discrete_diffs": 0 if upstream_integrity["passed"] else 1,
            "detail": f"core16+ext5+anchors_checked={upstream_integrity['total_files_verified']}",
        },
        "Y02_FIVE_TABLES_PRE20_ZERO_SPLICE": {
            "passed": bool(tables_exact_5 and univ["passed"] and cens["passed"]),
            "table_count": len(table_manifests),
            "max_close_ts": int(univ["max_close_ts"]),
            "cross_contract_splices": int(cens["cross_contract_splices"]),
            "discrete_diffs": 0 if (tables_exact_5 and univ["passed"] and cens["passed"]) else 1,
        },
        "Y03_NB_L3_EXT01_01_V0_V5_PRIMITIVES": {
            "passed": bool(nb_check["nb_l3_ext01_01_passed"]),
            "v0_v5_fields_checked": int(nb_check["v0_v5_fields_checked"]),
            "discrete_diffs": 0 if nb_check["nb_l3_ext01_01_passed"] else 1,
        },
        "Y04_NB_L3_EXT01_02_03_ENUMS_AND_R21": {
            "passed": bool(nb_check["nb_l3_ext01_02_passed"] and nb_check["nb_l3_ext01_03_passed"]),
            "discrete_diffs": 0 if (nb_check["nb_l3_ext01_02_passed"] and nb_check["nb_l3_ext01_03_passed"]) else 1,
        },
        "Y05_L_PRICE_A_MIRROR_AND_CONSERVATION": {
            "passed": bool(wave_ref_audit["l_price_a_mirror_diffs"] == 0 and l_dist["bar_conservation_exact"]),
            "l_price_a_mirror_diffs": int(wave_ref_audit["l_price_a_mirror_diffs"]),
            "discrete_diffs": int(wave_ref_audit["l_price_a_mirror_diffs"]) + (0 if l_dist["bar_conservation_exact"] else 1),
        },
        "Y06_L_PRICE_B_BRUTE_FORCE_ORACLE": {
            "passed": bool(wave_ref_audit["passed"]),
            "max_float_diff": float(wave_ref_audit["l_price_b_max_float_diff"]),
            "discrete_diffs": int(wave_ref_audit["l_price_b_discrete_diffs"]) + int(wave_ref_audit["l_price_b_mirror_diffs"]),
            "checked_points": int(wave_ref_audit["l_price_b_checked_points"]),
        },
        "Y07_PREFIX_INVARIANCE_ZERO_DRIFT": {
            "passed": bool(pi["passed"] and pi["exact_zero_drift"] and len(causal_audit["missing_causal_meta_9"]) == 0),
            "max_float_diff": float(pi["max_float_diff"]),
            "discrete_diffs": int(pi["discrete_diffs"]) + len(causal_audit["missing_causal_meta_9"]),
            "cases_tested": int(pi["cases_tested"]),
        },
        "Y08_STAGE_B_CENSUS_AND_POWER_GATE": {
            "passed": bool(sb_gate["passed"] and l_dist["bar_conservation_exact"]),
            "stage_b_verdict": str(sb_gate["stage_b_verdict"]),
            "complete_independent_waves": int(sb_gate["complete_independent_waves_main"]),
            "discrete_diffs": 0 if sb_gate["passed"] else 1,
        },
        "Y09_STAGE_C_BUDGET_240_AND_FULL_RETENTION": {
            "passed": bool(
                bud.get("passed", False)
                and int(bud.get("total_trials_consumed", -1)) == STAGE_C_BATCH1_CAP
                and bool(bud.get("all_failed_candidates_retained", False))
            ),
            "total_trials_consumed": int(bud.get("total_trials_consumed", 0)),
            "discrete_diffs": 0 if bud.get("passed", False) else 1,
        },
        "Y10_P0_P5_ABLATION_AND_P2A_PERM_INVARIANCE": {
            "passed": bool(tab.get("passed", False)),
            "max_float_diff": float(tab.get("p2a_permutation_invariance", {}).get("p2a_permutation_invariance_max_abs_diff", 1.0)),
            "discrete_diffs": 0 if tab.get("passed", False) else 1,
        },
        "Y11_TIME_SPLIT_ZERO_CROSS_YEAR_OVERLAP": {
            "passed": bool(mce.get("zero_cross_year_overlap_all_horizons", False)),
            "discrete_diffs": 0 if mce.get("zero_cross_year_overlap_all_horizons", False) else 1,
        },
        "Y12_F02_L03_STREAK_GE_N_PLUS_2": {
            "passed": bool(causal_audit["l03_streak_eq_n_plus_1_violations"] == 0 and causal_audit["atr60_reconcile_max_diff"] <= FLOAT_ABS_TOL),
            "l03_boundary_checked": int(causal_audit["l03_streak_eq_n_plus_1_checked"]),
            "max_float_diff": float(causal_audit["atr60_reconcile_max_diff"]),
            "discrete_diffs": int(causal_audit["l03_streak_eq_n_plus_1_violations"]),
        },
        "Y13_F03_SAME_BAR_ORDER_UNRESOLVED": {
            "passed": bool(causal_audit["same_bar_order_rule"] == "UNRESOLVED"),
            "same_bar_multi_event_bars": int(causal_audit["same_bar_multi_event_bars"]),
            "discrete_diffs": 0 if causal_audit["same_bar_order_rule"] == "UNRESOLVED" else 1,
        },
        "Y14_F04_REDUNDANCY_AND_F05_P4_BASELINE": {
            "passed": bool(
                bud.get("f04_act1_algebraic_redundancy", {}).get("rank_1_redundancy_confirmed", False)
                and bgi.get("passed", False)
                and bgi.get("pure_p4_baseline_included", False)
            ),
            "max_float_diff": float(bud.get("f04_act1_algebraic_redundancy", {}).get("max_abs_diff", 1.0)),
            "discrete_diffs": 0 if bgi.get("passed", False) else 1,
        },
        "Y15_F07_CAUSAL_POOL_CONSERVATIVE_DUAL_TOUCH": {
            "passed": bool(
                f07.get("causal_trigger_only", False)
                and (not f07.get("posthoc_wave_filtered", True))
                and f07.get("dual_touch_synthetic_check", {}).get("passed", False)
                and int(f07.get("trial_count", 0)) == FAMILY_BUDGET_CAPS["F07"]
            ),
            "f07_trials": int(f07.get("trial_count", 0)),
            "discrete_diffs": 0 if f07.get("dual_touch_synthetic_check", {}).get("passed", False) else 1,
        },
        "Y16_L11_ZERO_REFIT_PLATEAU": {
            "passed": bool(plat.get("passed", False) and (not plat.get("refit_performed", True))),
            "formal_eligible_count": int(plat.get("formal_eligible_count", 0)),
            "stable_plateau_candidates": int(plat.get("stable_plateau_candidates", 0)),
            "discrete_diffs": 0 if (plat.get("passed", False) and not plat.get("refit_performed", True)) else 1,
        },
        "Y17_BH_FDR_AND_STABILITY_MATRIX": {
            "passed": bool(stab.get("passed", False) and int(stab.get("total_trials", 0)) == STAGE_C_BATCH1_CAP),
            "trials_fdr_q005": int(stab.get("trials_fdr_significant_q005", 0)),
            "trials_passed_main_gate": int(stab.get("trials_passing_full_main_gate", 0)),
            "discrete_diffs": 0 if stab.get("passed", False) else 1,
        },
        "Y18_ZERO_IMAGES_AND_8_CHAPTER_FINDINGS_REPORT": {
            "passed": bool(ast_audit["image_or_chart_file_count"] == 0 and all_8_chapters_present),
            "image_or_chart_file_count": int(ast_audit["image_or_chart_file_count"]),
            "all_8_chapters_present": bool(all_8_chapters_present),
            "discrete_diffs": int(ast_audit["image_or_chart_file_count"]) + (0 if all_8_chapters_present else 1),
        },
        "Y19_CODE_BUDGET_AND_AST_FIREWALL": {
            "passed": bool(code_budget["passed"] and ast_audit["passed"]),
            "total_python_physical_lines": int(code_budget["total_python_physical_lines"]),
            "contract_routing_prod_sloc_ratio": float(code_budget["contract_routing_prod_sloc_ratio"]),
            "ast_violations": int(ast_audit["violation_count"]),
            "discrete_diffs": int(ast_audit["violation_count"]) + (0 if code_budget["passed"] else 1),
        },
        "Y20_PUBLIC_PACKAGE_AND_GOVERNANCE_LOCK": {
            "passed": bool(
                GOVERNANCE_LOCKS["NEW_OUTER_TICKETS"] == 0
                and GOVERNANCE_LOCKS["GPU_HOURS"] == 0
                and GOVERNANCE_LOCKS["IMAGE_OR_CHART_OUTPUT_FILES"] == 0
                and int(univ["max_close_ts"]) < PRE20_CUTOFF_TS
            ),
            "discrete_diffs": 0,
        },
    }

    all_passed = all(g["passed"] for g in gates.values())
    max_float_overall = max(
        float(g["max_float_diff"]) for g in gates.values() if "max_float_diff" in g
    )
    total_disc_diffs = sum(int(g.get("discrete_diffs", 0)) for g in gates.values())

    y_obj = {
        "schema_version": "D13_L_Y01_Y20_ACCEPTANCE_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "gates_total": len(gates),
        "gates_passed": sum(1 for g in gates.values() if g["passed"]),
        "max_float_diff_overall": max_float_overall,
        "float_abs_tol": FLOAT_ABS_TOL,
        "total_discrete_diffs": total_disc_diffs,
        "all_passed": all_passed,
        "passed": all_passed and max_float_overall <= FLOAT_ABS_TOL and total_disc_diffs == 0,
        "gates": gates,
    }

    summary_obj = {
        "schema_version": "D13_L_SUMMARY_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "decision_bars": EXPECTED_DECISION_BARS,
        "new_private_parquet_tables": len(table_manifests),
        "private_table_manifests": {
            k: {
                "row_count": v["row_count"],
                "column_count": v["column_count"],
                "physical_file_sha256": v["physical_file_sha256"],
                "canonical_sha256": v["canonical_sha256"],
                "physical_file_bytes": v["physical_file_bytes"],
            }
            for k, v in sorted(table_manifests.items())
        },
        "stage_b_verdict": str(sb_gate["stage_b_verdict"]),
        "stage_c_trials_consumed": int(bud.get("total_trials_consumed", 0)),
        "stage_c_reserved_budget": int(bud.get("reserved_budget_remaining", 0)),
        "stage_c_passed_main_gate": int(bud.get("total_passed_main_gate", 0)),
        "plateau_stable_candidates": int(plat.get("stable_plateau_candidates", 0)),
        "plateau_rejected_single_point": int(plat.get("single_point_artifact_rejected", 0)),
        "y01_y20_gates_passed": int(y_obj["gates_passed"]),
        "y01_y20_gates_total": int(y_obj["gates_total"]),
        "max_float_diff_overall": max_float_overall,
        "total_discrete_diffs": total_disc_diffs,
        "code_budget_physical_lines": int(code_budget["total_python_physical_lines"]),
        "code_budget_routing_ratio": float(code_budget["contract_routing_prod_sloc_ratio"]),
        "image_or_chart_file_count": int(ast_audit["image_or_chart_file_count"]),
        "nb_l3_ext01_passed": bool(nb_check["passed"]),
        "governance_locks": GOVERNANCE_LOCKS,
        "passed": bool(y_obj["passed"]),
    }

    write_pretty_json(card_root / "evidence/code_budget.json", code_budget)
    write_pretty_json(card_root / "evidence/y01_y20_acceptance.json", y_obj)
    write_pretty_json(card_root / "evidence/summary.json", summary_obj)

    return {
        "code_budget": code_budget,
        "ast_audit": ast_audit,
        "nb_check": nb_check,
        "y01_y20": y_obj,
        "summary": summary_obj,
    }
