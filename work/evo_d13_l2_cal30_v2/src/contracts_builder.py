"""Frozen contract builders for D13-L2-CAL30-02 V1.0 (14 public contracts + SCOPE.json + PROTOCOL.json + commands.txt).

Pure Python 3.9+ standard library ONLY.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .binding import (
    ADDENDUM_D13_SHA256,
    ALARM_BUDGET_Q,
    ALL_ORDER_COLUMNS_8,
    BASE_RATE_020_REPLICATES,
    BASE_RATE_050_REPLICATES,
    BASE_RATE_LEVELS,
    BASE_RATE_MAX_ABS_ERR,
    BASE_RATE_STRESS_ENV_IDS,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    C_GRID,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    COMMON_ANCHOR_AGE,
    CONFIRM_REPLICATES,
    COVERAGE_FAIL_MAX,
    COVERAGE_HOLD_MIN,
    COVERAGE_PASS_MIN,
    D10_SYMBOLS,
    D_MULT,
    DEFAULT_BASE_RATE,
    DELTA,
    DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS,
    DEV_N_PER_CELL,
    DIAGNOSTIC_MDE_LEVELS,
    EFF_MAX_UPPER_BIAS,
    EQUAL_PARAM_DRIFT_REPS,
    FALLBACK_SYNC,
    FORMAL_BASE_REPLICATES,
    FORMAL_ENV_SPECS,
    FORMAL_N_PER_ENV,
    FORMAL_TOTAL_REPLICATES,
    FORMAL_TOTAL_SLOTS,
    FOUR_ARM_NAMES,
    FROZEN_DOWNSTREAM_GATES,
    FWER_FAIL_MIN,
    FWER_HOLD_MAX,
    FWER_PASS_MAX,
    G1_BRIER_TOL,
    G1_LOSO_RETENTION_MIN,
    G1_MIN_CLASS_COUNT_PER_FOLD,
    G1_MIN_EVENTS_PER_FOLD,
    G1_MIN_GROUPS_PER_FOLD,
    G1_MIN_POS_SYMBOLS,
    G1_MIN_POS_YEARS,
    G1_MIN_WAVES_PER_OUTER_FOLD,
    G1_WITHIN_RETENTION_MIN,
    G1_WITHIN_STRATUM_MIN_CLASS,
    GOVERNANCE_D13_SHA,
    HOLM_ALPHA,
    IDENT_MIN_ACTIVE_ENDPOINTS,
    IDENT_MIN_ACTIVE_SHARE,
    IDENT_MIN_NONCONST_COLS,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    INJECTION_MAX_ABS_ERR,
    INNER_VAL_YEARS,
    IRLS_MAX_ITERS,
    IRLS_TOL,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    MDE_ENV_SPECS,
    NOT_MEASURED_FIELDS,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    ORACLE_M,
    ORACLE_M_REF,
    ORACLE_RMSE_MAX_TOL,
    ORACLE_VALIDATION_ENVS,
    ORACLE_VALIDATION_REPS_PER_ENV,
    OUTER_VAL_YEARS,
    PARITY_BF_B,
    PARITY_ENV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    PARITY_TOTAL_REPS,
    POWER_FAIL_MAX,
    POWER_HOLD_MIN,
    POWER_PASS_MIN,
    PREVIOUS_CAL30_SHA,
    PRIMARY_HORIZON,
    PRIMARY_SYNC,
    PROTOCOL_VERSION,
    PURGE_BUFFER,
    R2_RECOVERY_SPEC_NAME,
    REFERENCE_SCALE,
    REQUIRED_PARENT_SHA,
    RESAMPLE_B,
    RESAMPLE_MIN_VALID_SHARE,
    SANDBOX_REL,
    SE_MAX_PLANNING,
    SE_MAX_SIMULTANEOUS,
    SEED_DOMAINS,
    SEED_NAMESPACE,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    SLOT_SIM_ALPHA,
    SLOT_SIM_LCB_NAME,
    STAGE,
    STAGE_C_VAL_REPS,
    STAGE_D_CELLS,
    STAGE_D_COND_COV_MIN,
    STAGE_D_NEW_CELLS_COUNT,
    STAGE_D_NEW_REPLICATES,
    STAGE_D_NOM_POWER_MIN,
    STAGE_D_POWER_GATE_ITEMS,
    STAGE_D_REPORTED_CELLS_COUNT,
    STRESS_SYNC,
    TITLE,
    TWO_DELTA,
    U_MULT,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_CARD_ID,
    UPSTREAM_CAL30_V1_DELIVERY_SHA256,
    UPSTREAM_CAL30_V1_MANIFEST_SHA256,
    UPSTREAM_CAL30_V1_PROTOCOL_HASH,
    UPSTREAM_CAL30_V1_SCOPE_SHA256,
    UPSTREAM_CAL30_V1_SUMMARY_SHA256,
    UPSTREAM_POOL30_AUDIT_SHA256,
    UPSTREAM_POOL30_CAL_IF_SHA256,
    UPSTREAM_POOL30_CARD_ID,
    UPSTREAM_POOL30_DELIVERY_SHA256,
    UPSTREAM_POOL30_MANIFEST_SHA256,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_POOL30_SUMMARY_SHA256,
    V1_LEGACY_BONF_ALPHA,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    VERSION,
    WILSON_Z,
    WORK_ORDER_ID,
    YEARS,
    ZERO_ARM_MAX_ABS_BIAS,
)
from .canonical import canonical_sha256, write_canonical_json
from .seed_audit import CAL30_V1_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE


def build_model_selection() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_MODEL_SELECTION_V1",
        "work_order": WORK_ORDER_ID,
        "blueprint_ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:231",
        "estimator": "L2_LOGISTIC",
        "solver": "PREFIX_CACHED_WARM_START_NEWTON_CHOLESKY_L2_LOGREG",
        "c_grid": list(C_GRID),
        "irls_tol": IRLS_TOL,
        "irls_max_iters": IRLS_MAX_ITERS,
        "intercept_penalized": False,
        "selection_metric": "INNER_OOF_WAVE_WEIGHTED_BRIER",
        "tie_break": "SMALLEST_C",
        "scaling": "TRAIN_ONLY",
        "calibration": "INNER_OOF_LOGISTIC",
        "calibration_fallback": "WEIGHTED_TRAIN_BASE_RATE_IF_SLOPE_LE_0_OR_NONCONVERGENT",
        "inner_val_years": list(INNER_VAL_YEARS),
        "validation_years": list(OUTER_VAL_YEARS),
        "year_weighting": "EQUAL",
        "wave_weighting": "WITHIN_FOLD_INVERSE_WAVE_SIZE",
        "alarm_budget_q": ALARM_BUDGET_Q,
        "common_anchor_age": COMMON_ANCHOR_AGE,
        "recovery_definition": R2_RECOVERY_SPEC_NAME,
        "long_short_counting": "ONE_MIRRORED_SLOT_PER_CANDIDATE",
        "l1_equal_weight_and_l4_arm_zero_retrain_reuse": True,
        "arms": {
            "M0": {"feature_count": len(M0_COLUMNS), "columns": list(M0_COLUMNS)},
            "M1_unordered": {"feature_count": len(M1_UNORDERED_COLUMNS), "columns": list(M1_UNORDERED_COLUMNS)},
            "M1_L2_01": {"feature_count": len(M1_L2_01_COLUMNS), "columns": list(M1_L2_01_COLUMNS)},
            "M1_L2_02": {"feature_count": len(M1_L2_02_COLUMNS), "columns": list(M1_L2_02_COLUMNS)},
        },
        "order_slots": {
            "L2-01": list(SLOT_L2_01_COLUMNS),
            "L2-02": list(SLOT_L2_02_COLUMNS),
            "all_8_order_cols": list(ALL_ORDER_COLUMNS_8),
        },
    }


def build_estimand_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_ESTIMAND_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "synthetic_label_name": "Y_syn",
        "comparison_arms_order": list(FOUR_ARM_NAMES),
        "arm_X_definition": "AUC(M1_s) - AUC(M0)",
        "arm_Y_definition": "AUC(M1_s) - AUC(M1_unordered)",
        "slot_estimand_theta_s": "min(X_s, Y_s)",
        "delta_min": DELTA,
        "delta_nominal": DELTA,
        "delta_full_g1": TWO_DELTA,
        "diagnostic_mde": list(DIAGNOSTIC_MDE_LEVELS),
        "diagnostic_mde_is_voting": False,
        "conditional_estimand": "E[delta_hat_{r,y,a}(Y*) | H_{r,y}, X_y] averaged equally across y in 2020..2023",
        "unconditional_diagnostic_tag": "UNCONDITIONAL_TARGET_DIAGNOSTIC",
        "variance_decomposition_method": "ZERO_EXTRA_FIT_B2B_PER_YEAR_AND_POOLED_WITH_CLOSURE_RESIDUAL",
        "real_y": 0,
    }


def build_multiplicity_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_MULTIPLICITY_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "family_alpha": HOLM_ALPHA,
        "slot_iut_formula": "p_s = max(p_{s,X}^rob, p_{s,Y}^rob) (NO intra-slot division by 2)",
        "holm_step_down_thresholds": [0.025, 0.050],
        "holm_tie_break": "FIXED_SLOT_ORDER_L2_01_BEFORE_L2_02",
        "nominal_reject_formula": "min(delta_X_s, delta_Y_s) > 0 AND holm_reject_s (NO simultaneous LCB inside nominal_reject)",
        "slot_simultaneous_lcb_name": SLOT_SIM_LCB_NAME,
        "slot_simultaneous_alpha": SLOT_SIM_ALPHA,
        "slot_simultaneous_lcb_formula": "min(L_{s,X}^rob(0.025), L_{s,Y}^rob(0.025))",
        "v1_legacy_diagnostic_alpha": V1_LEGACY_BONF_ALPHA,
        "v1_legacy_participates_in_voting": False,
    }


def build_dgp_matrix() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_DGP_MATRIX_V1",
        "work_order": WORK_ORDER_ID,
        "primary_horizon": PRIMARY_HORIZON,
        "purge_buffer": PURGE_BUFFER,
        "u": U_MULT,
        "d": D_MULT,
        "reference_scale": REFERENCE_SCALE,
        "default_base_rate": DEFAULT_BASE_RATE,
        "four_state_mapping": {
            "CLEAN_ADVANCE": 1,
            "EARLY_BREAKDOWN": 0,
            "AMBIGUOUS_SAME_BAR": 0,
            "UNRESOLVED_DRIFT": 0,
            "ambiguous_retained_in_primary_denominator": True,
        },
        "formal_environment_count": len(FORMAL_ENV_SPECS),
        "new_v2_environments": ["N08B", "N14B"],
        "v1_preserved_environments": 25,
        "n05b_explicit_tag": "ENGINE_BOUNDARY_ONLY",
        "n05b_counted_as_e2e_training": False,
        "n08b_mathematical_note": (
            "Latent Z = sigma(X)*eps is heteroskedastic; exact PIT U=Phi(Z/sigma(X)) gives P(Y_syn=1|X)=p0 "
            "with fixed Bernoulli conditional variance p0*(1-p0) and exact population zero AUC increment."
        ),
        "v3a_exchangeability_policy": (
            "Within-year wave-closed sync_calendar_5d superblocks exact-length permutation if weight share >= 0.80; "
            "else within-year whole-wave exact-length fallback (zero wave cuts, zero cross-year, zero train-val cross, §16.1)."
        ),
        "environments": [dict(e) for e in FORMAL_ENV_SPECS],
        "diagnostic_mde_environments": [dict(e) for e in MDE_ENV_SPECS],
    }


def build_base_rate_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_BASE_RATE_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "mode": "EQUAL_EFFECT_BASE_RATE_STRESS",
        "base_rates": dict(BASE_RATE_LEVELS),
        "stress_environment_ids": list(BASE_RATE_STRESS_ENV_IDS),
        "stress_environment_count": len(BASE_RATE_STRESS_ENV_IDS),
        "independent_calibration_key": ["env_id", "target_base_rate", "slot_id", "arm_id"],
        "forbid_br035_target_or_gamma_reuse": True,
        "stage_c_validation_replicates_per_env": STAGE_C_VAL_REPS,
        "injection_max_abs_err": INJECTION_MAX_ABS_ERR,
        "realized_base_rate_max_abs_err": BASE_RATE_MAX_ABS_ERR,
        "zero_arm_max_abs_bias": ZERO_ARM_MAX_ABS_BIAS,
        "equal_parameter_drift_domain": "EQUAL_PARAMETER_DRIFT",
        "equal_parameter_drift_reps": EQUAL_PARAM_DRIFT_REPS,
        "equal_parameter_drift_is_voting": False,
    }


def build_cluster_policy() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_CLUSTER_POLICY_V1",
        "work_order": WORK_ORDER_ID,
        "primary_sync": PRIMARY_SYNC,
        "fallback_sync": FALLBACK_SYNC,
        "stress_sync": STRESS_SYNC,
        "triplets": {k: list(v) for k, v in CLUSTER_TRIPLETS.items()},
        "primary_internal_variance_triplet": list(CLUSTER_TRIPLETS[PRIMARY_SYNC]),
        "forbid_sync_30d_inside_5d_max_k": True,
        "anchor_primary": "WAVE_FIRST_CAUSAL_CONFIRMATION_TIMESTAMP",
        "anchor_sensitivity": "ENDPOINT_CLOSE_TIMESTAMP",
        "fallback_10d_trigger_env_ids": list(DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS),
        "confirm_scheme_freeze_rule": "FREEZE_ONCE_BEFORE_CONFIRM_FROM_COMPLETED_FORMAL_WITHIN_76_SLOT_CAP",
        "se_max_planning": SE_MAX_PLANNING,
        "se_max_simultaneous": SE_MAX_SIMULTANEOUS,
    }


def build_resampling_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_RESAMPLING_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "blueprint_ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:250",
        "B_fast": RESAMPLE_B,
        "B_reference_min": PARITY_BF_B,
        "min_valid_resample_share": RESAMPLE_MIN_VALID_SHARE,
        "shared_multiplier_indices": True,
        "weighted_auc_tie_handling": "EXACT_MIDRANK",
        "method": "HAJEK_DENOMINATOR_WEIGHTED_DELONG_FIRST_ORDER_INFLUENCE_CLUSTER_MULTINOMIAL_WITH_CR1_SCALE",
        "reference_exact_method": "PRESORTED_EXACT_TIE_GROUP_MATRIX_MIDRANK_AUC_100PCT_EQUIVALENT_TO_RESORT",
        "batch_independent_multipliers_required": True,
        "forbid_single_static_matrix_across_all_replicates": True,
        "one_sided_centered_p_formula": "(1 + count(E_star >= delta_hat)) / (1 + B_valid)",
        "slot_sim_lcb_025_formula": "delta_hat - Q_{0.975}(E_star)",
        "v1_legacy_lcb_0125_formula": "delta_hat - Q_{0.9875}(E_star)",
        "two_sided_95_ci_formula": "[delta_hat - Q_0.975(E_star), delta_hat - Q_0.025(E_star)]",
        "stage_b_parity_gate": {
            "seed_domain": "PARITY",
            "total_reps": PARITY_TOTAL_REPS,
            "schemes": list(CLUSTER_TRIPLETS[PRIMARY_SYNC]),
            "env_rep_allocation": [
                {"env_id": e, "target_base_rate": br, "reps": n} for e, br, n in PARITY_ENV_REPS
            ],
            "max_median_abs_p_diff": PARITY_MAX_MEDIAN_P_DIFF,
            "max_median_abs_lcb_diff": PARITY_MAX_MEDIAN_LCB_DIFF,
            "min_decision_agreement": PARITY_MIN_DECISION_AGREEMENT,
        },
    }


def build_conditional_oracle_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_CONDITIONAL_ORACLE_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "M_oracle": ORACLE_M,
        "M_ref": ORACLE_M_REF,
        "oracle_tolerance_rmse": ORACLE_RMSE_MAX_TOL,
        "validation_metric_frozen": "PER_ENV_PER_ARM_RMSE_LE_0.00025",
        "oracle_seed_domain": "CONDITIONAL_ORACLE",
        "oracle_reference_domain": "CONDITIONAL_ORACLE_REF",
        "validation_envs": list(ORACLE_VALIDATION_ENVS),
        "validation_reps_per_env": ORACLE_VALIDATION_REPS_PER_ENV,
        "exact_midrank_ties": True,
        "per_replica_random_denominator": True,
        "shared_labels_across_4_arms": True,
        "difference_before_averaging": True,
        "causal_ar1_boundary_conditioning": True,
        "forbid_expectation_ratio_approximation": True,
        "sensitivity_bounds_formula": "C_strict (theta +- 2*SE_oracle inside [L,U]) <= C_main <= C_loose",
    }


def build_gate_definition() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_GATE_DEFINITION_V1",
        "work_order": WORK_ORDER_ID,
        "parent_g1_clause_ref": "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md:181-183",
        "wilson_decision_ref": "handoff/lifecycle_to_batch5_20261216/RC2_DECISIONS.md:58 (P1-01)",
        "r2_recovery_lead_spec": R2_RECOVERY_SPEC_NAME,
        "stage_a_identifiability_gates": {
            "svd_relative_tolerance": IDENT_SVD_REL_TOL,
            "minimum_residual_rank_per_slot": IDENT_MIN_RESIDUAL_RANK,
            "minimum_nonconstant_residual_columns": IDENT_MIN_NONCONST_COLS,
            "minimum_order_active_endpoints": IDENT_MIN_ACTIVE_ENDPOINTS,
            "minimum_order_active_share": IDENT_MIN_ACTIVE_SHARE,
            "frozen_train_to_val_projection_required": True,
        },
        "stage_a_capacity_gates": {
            "min_events_per_fold": G1_MIN_EVENTS_PER_FOLD,
            "min_unique_age4_waves_per_outer_fold": G1_MIN_WAVES_PER_OUTER_FOLD,
            "min_independent_groups_per_fold": G1_MIN_GROUPS_PER_FOLD,
            "per_fold_independent_wave_weights_required": True,
        },
        "g1_complete_promotion_gate": {
            "support_min_events_per_fold": G1_MIN_EVENTS_PER_FOLD,
            "support_min_waves_per_outer_fold": G1_MIN_WAVES_PER_OUTER_FOLD,
            "support_min_groups_per_fold": G1_MIN_GROUPS_PER_FOLD,
            "support_min_pos_per_fold": G1_MIN_CLASS_COUNT_PER_FOLD,
            "support_min_neg_per_fold": G1_MIN_CLASS_COUNT_PER_FOLD,
            "delta_min": DELTA,
            "two_delta": TWO_DELTA,
            "brier_non_worsening_tol": G1_BRIER_TOL,
            "min_positive_outer_years": G1_MIN_POS_YEARS,
            "outer_years_total": len(OUTER_VAL_YEARS),
            "within_stratum_min_class_count": G1_WITHIN_STRATUM_MIN_CLASS,
            "within_stratum_retention_min": G1_WITHIN_RETENTION_MIN,
            "within_stratum_min_positive_symbols": G1_MIN_POS_SYMBOLS,
            "loso_retention_min": G1_LOSO_RETENTION_MIN,
            "holm_alpha": HOLM_ALPHA,
            "slot_simultaneous_alpha": SLOT_SIM_ALPHA,
            "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        },
        "stage_d_feasibility_gates": {
            "N_dev_per_cell": DEV_N_PER_CELL,
            "d_gate_1_cond_coverage_min": STAGE_D_COND_COV_MIN,
            "d_gate_2_nom_power_min": STAGE_D_NOM_POWER_MIN,
            "d_gate_2_items": [f"{c}_{s.upper()}_NOM" for c, s in STAGE_D_POWER_GATE_ITEMS],
            "d_gate_3_wall_hours_max": BUDGET_CAPS_L["stage_d_projected_wall_hours_max"],
            "d_gate_3_cpu_core_hours_max": BUDGET_CAPS_L["stage_d_projected_cpu_core_hours_max"],
            "d_gate_3_ram_peak_gib_max": BUDGET_CAPS_L["ram_peak_gib_max"],
        },
        "wilson_n2000_thresholds": {
            "N_formal": FORMAL_N_PER_ENV,
            "wilson_z": WILSON_Z,
            "fwer_pass_max": FWER_PASS_MAX,
            "fwer_hold_max": FWER_HOLD_MAX,
            "fwer_fail_min": FWER_FAIL_MIN,
            "coverage_pass_min": COVERAGE_PASS_MIN,
            "coverage_hold_min": COVERAGE_HOLD_MIN,
            "coverage_fail_max": COVERAGE_FAIL_MAX,
            "power_pass_min": POWER_PASS_MIN,
            "power_hold_min": POWER_HOLD_MIN,
            "power_fail_max": POWER_FAIL_MAX,
        },
        "injection_and_bias_gates": {
            "injection_max_abs_err": INJECTION_MAX_ABS_ERR,
            "realized_base_rate_max_abs_err": BASE_RATE_MAX_ABS_ERR,
            "zero_arm_max_abs_bias": ZERO_ARM_MAX_ABS_BIAS,
            "eff_max_upper_bias": EFF_MAX_UPPER_BIAS,
            "v3a_min_exchangeable_weight_share": V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
        },
        "verdict_precedence": "FAIL_STRICTLY_OVERRIDES_HOLD_OVERRIDES_PASS",
    }


def build_dev_slot_registry() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_DEV_SLOT_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "N_dev_per_cell": DEV_N_PER_CELL,
        "stage_d_new_cells": STAGE_D_NEW_CELLS_COUNT,
        "stage_d_new_replicates": STAGE_D_NEW_REPLICATES,
        "stage_d_reported_cells": STAGE_D_REPORTED_CELLS_COUNT,
        "formal_lock_access": "FORBIDDEN",
        "cells": [dict(c) for c in STAGE_D_CELLS],
        "d_gate_2_power_items": [
            {"cell_id": cid, "slot": sk, "min_pass_count": STAGE_D_NOM_POWER_MIN}
            for cid, sk in STAGE_D_POWER_GATE_ITEMS
        ],
    }


def build_formal_slot_registry() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_FORMAL_SLOT_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "formal_total_slots": FORMAL_TOTAL_SLOTS,
        "formal_total_replicates": FORMAL_TOTAL_REPLICATES,
        "conditional_unlock_requirement": "STAGE_A_B_C_PASS_AND_STAGE_D_GO_FORMAL",
        "competing_slots": [
            {"slot_id": "L2-01", "arm_id": "M1_L2_01", "order_columns": list(SLOT_L2_01_COLUMNS)},
            {"slot_id": "L2-02", "arm_id": "M1_L2_02", "order_columns": list(SLOT_L2_02_COLUMNS)},
        ],
        "formal_lock_store_policy": "APPEND_ONLY_HASH_CHAINED_SINGLE_RUN_UNTOUCHED_ON_EARLY_HOLD",
        "registered_formal_slots": [f"FORMAL:{e['env_id']}" for e in FORMAL_ENV_SPECS],
        "registered_confirm_slots": [f"CONFIRM:{e['env_id']}" for e in FORMAL_ENV_SPECS],
        "registered_br020_slots": [f"BR020:{eid}" for eid in BASE_RATE_STRESS_ENV_IDS],
        "registered_br050_slots": [f"BR050:{eid}" for eid in BASE_RATE_STRESS_ENV_IDS],
    }


def build_early_hold_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_EARLY_HOLD_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "completion_mode": "CONDITIONAL_EARLY_HOLD_OR_FULL_FORMAL",
        "precedence": [
            "ENGINEERING_BLOCKED",
            "POWER_FEASIBILITY_HOLD",
            "COVERAGE_FEASIBILITY_HOLD",
            "RESOURCE_FEASIBILITY_HOLD",
            "GO_FORMAL",
        ],
        "early_hold_invariants": {
            "engineering_result": "ENGINEERING_PASS_PENDING_L3",
            "formal_lock_consumed": False,
            "formal_slots_consumed": 0,
            "formal_replicates": 0,
            "confirm_replicates": 0,
            "base_rate_stress_replicates": 0,
            "real_y": 0,
            "scientific_tickets": 0,
            "step_3": "NOT_ISSUED",
            "next": "NONE",
            "exit_code": 0,
            "unrun_stage_marker": "NOT_RUN_EARLY_HOLD",
        },
        "forbidden_post_hoc_rescue_actions": [
            "LOWER_DELTA", "RAISE_NOMINAL_POWER_DELTA", "SHRINK_M", "DROP_FAILED_ENV",
            "LOWER_CONFIDENCE_LEVEL", "DISABLE_CONDITIONAL_COVERAGE_GATE", "EXPAND_AGE_OR_SYMBOLS",
            "SWITCH_TO_15M", "REROLL_DEV_SEEDS", "CONSUME_FORMAL_LOCK_AFTER_HOLD",
        ],
    }


def build_seed_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_SEED_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "seed_namespace": SEED_NAMESPACE,
        "excluded_historical_namespaces": [CAL30_V1_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE],
        "derivation_formula": (
            "SHA-256(namespace || '|' || protocol_hash || '|' || domain || '|' || environment_id || '|' || "
            "target_base_rate_tag || '|' || replicate_id || '|' || stream_type || '|' || cluster_scheme || '|' || substream)"
        ),
        "orthogonal_domains": list(SEED_DOMAINS),
        "zero_collision_required": True,
        "historical_reconstruction_rule": "IN_MEMORY_PUBLIC_FORMULA_ONLY_ZERO_PRIVATE_OR_W23_READS",
    }


def build_upstream_hash_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_UPSTREAM_HASH_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "previous_cal30_sha": PREVIOUS_CAL30_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "protected_governance_hashes": {
            "NOW.md": {"lines": NOW_MD_LINES, "bytes": NOW_MD_BYTES, "sha256": NOW_MD_SHA256},
            "runs/evolution_ledger.jsonl": {"lines": LEDGER_FROZEN_LINES, "sha256": LEDGER_FROZEN_SHA256},
            "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md": {"sha256": ADDENDUM_D13_SHA256},
        },
        "upstream_pool30_public_hashes": {
            "DELIVERY.json": UPSTREAM_POOL30_DELIVERY_SHA256,
            "ARTIFACT_MANIFEST.json": UPSTREAM_POOL30_MANIFEST_SHA256,
            "evidence/summary.json": UPSTREAM_POOL30_SUMMARY_SHA256,
            "evidence/audit.json": UPSTREAM_POOL30_AUDIT_SHA256,
            "contract/CALIBRATION_INTERFACE.json": UPSTREAM_POOL30_CAL_IF_SHA256,
        },
        "upstream_cal30_v1_public_hashes": {
            "DELIVERY.json": UPSTREAM_CAL30_V1_DELIVERY_SHA256,
            "SCOPE.json": UPSTREAM_CAL30_V1_SCOPE_SHA256,
            "ARTIFACT_MANIFEST.json": UPSTREAM_CAL30_V1_MANIFEST_SHA256,
            "evidence/summary.json": UPSTREAM_CAL30_V1_SUMMARY_SHA256,
            "protocol_hash": UPSTREAM_CAL30_V1_PROTOCOL_HASH,
        },
        "upstream_pool30_table_count": len(UPSTREAM_POOL30_PARQUETS),
        "upstream_pool30_parquets": {k: dict(v) for k, v in sorted(UPSTREAM_POOL30_PARQUETS.items())},
    }


def build_all_contracts() -> Dict[str, Dict[str, Any]]:
    return {
        "contract/MODEL_SELECTION.json": build_model_selection(),
        "contract/ESTIMAND_CONTRACT.json": build_estimand_contract(),
        "contract/MULTIPLICITY_CONTRACT.json": build_multiplicity_contract(),
        "contract/DGP_MATRIX.json": build_dgp_matrix(),
        "contract/BASE_RATE_CONTRACT.json": build_base_rate_contract(),
        "contract/CLUSTER_POLICY.json": build_cluster_policy(),
        "contract/RESAMPLING_CONTRACT.json": build_resampling_contract(),
        "contract/CONDITIONAL_ORACLE_CONTRACT.json": build_conditional_oracle_contract(),
        "contract/GATE_DEFINITION.json": build_gate_definition(),
        "contract/DEV_SLOT_REGISTRY.json": build_dev_slot_registry(),
        "contract/FORMAL_SLOT_REGISTRY.json": build_formal_slot_registry(),
        "contract/EARLY_HOLD_CONTRACT.json": build_early_hold_contract(),
        "contract/SEED_CONTRACT.json": build_seed_contract(),
        "contract/UPSTREAM_HASH_CONTRACT.json": build_upstream_hash_contract(),
    }


def build_protocol_dict() -> Dict[str, Any]:
    contracts = build_all_contracts()
    return {
        "schema_version": "D13_L2_CAL30_V2_PROTOCOL_V1",
        "work_order": WORK_ORDER_ID,
        "title": TITLE,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "branch": BRANCH_NAME,
        "seed_namespace": SEED_NAMESPACE,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "previous_cal30_sha": PREVIOUS_CAL30_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "contracts_canonical_hashes": {k: canonical_sha256(v) for k, v in sorted(contracts.items())},
        "contracts": contracts,
    }


def build_scope_dict(protocol_sha256: str) -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "title": TITLE,
        "version": VERSION,
        "stage": STAGE,
        "authorization": "AUTHORIZED_SINGLE_CARD_EXECUTION",
        "execution_mode": "SYNTHETIC_CALIBRATION_ONLY",
        "completion_mode": "CONDITIONAL_EARLY_HOLD_OR_FULL_FORMAL",
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "previous_cal30_sha": PREVIOUS_CAL30_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "upstream_pool30_card": UPSTREAM_POOL30_CARD_ID,
        "previous_cal30_card": UPSTREAM_CAL30_V1_CARD_ID,
        "workspace": SANDBOX_REL + "/",
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_sha256,
        "seed_namespace": SEED_NAMESPACE,
        "domain": "D10",
        "symbols": list(D10_SYMBOLS),
        "timeframe": "30m",
        "years": list(YEARS),
        "primary_horizon": PRIMARY_HORIZON,
        "purge_buffer": PURGE_BUFFER,
        "u": U_MULT,
        "d": D_MULT,
        "reference_scale": REFERENCE_SCALE,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "candidate_slots": ["L2-01", "L2-02"],
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "delta": DELTA,
        "two_delta": TWO_DELTA,
        "diagnostic_mde": list(DIAGNOSTIC_MDE_LEVELS),
        "diagnostic_mde_is_voting": False,
        "slot_simultaneous_alpha": SLOT_SIM_ALPHA,
        "slot_simultaneous_lcb_name": SLOT_SIM_LCB_NAME,
        "alarm_budget_q": ALARM_BUDGET_Q,
        "stage_d_new_cells": STAGE_D_NEW_CELLS_COUNT,
        "stage_d_new_replicates": STAGE_D_NEW_REPLICATES,
        "stage_d_reported_cells": STAGE_D_REPORTED_CELLS_COUNT,
        "formal_N_per_environment": FORMAL_N_PER_ENV,
        "formal_environment_count": len(FORMAL_ENV_SPECS),
        "formal_total_slots": FORMAL_TOTAL_SLOTS,
        "formal_total_replicates": FORMAL_TOTAL_REPLICATES,
        "formal_base_replicates": FORMAL_BASE_REPLICATES,
        "confirm_replicates": CONFIRM_REPLICATES,
        "base_rate_020_replicates": BASE_RATE_020_REPLICATES,
        "base_rate_050_replicates": BASE_RATE_050_REPLICATES,
        "real_y": 0,
        "scientific_tickets": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "permissions": {
            "pool30_rebuild": False,
            "pool30_revision": False,
            "upstream_private_mutation": False,
            "allow_direct_market_data_reads": False,
            "allow_base30_private_ohlc_reads": False,
            "allow_cal30_v1_private_reads": False,
            "allow_w23_private_reads": False,
            "allow_2024_a24": False,
            "allow_2025_2026": False,
            "allow_t5": False,
            "allow_gold_silver": False,
            "allow_mt4": False,
            "allow_handdrawn_strategy_v2": False,
            "allow_real_outcomes_y": False,
            "allow_gpu": False,
            "allow_ledger_write": False,
            "allow_step_3": False,
            "allow_w23_p2": False,
            "allow_outside_card_writes": False,
        },
        "budget_caps": dict(BUDGET_CAPS_L),
        "not_measured_fields": list(NOT_MEASURED_FIELDS),
        "downstream_gates": dict(FROZEN_DOWNSTREAM_GATES),
    }


def build_parent_contract_traceability() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V2_PARENT_TRACEABILITY_V1",
        "work_order": WORK_ORDER_ID,
        "inherited_unchanged_clauses": [
            {"clause": "Model & C-grid (L2 logistic, C in {0.003..1.0}, inner OOF Brier + 1D Platt)", "ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:231"},
            {"clause": "B=20,000 shared paired cluster resampling & centered one-sided p-value", "ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:250"},
            {"clause": "Wilson 95% exact count gates at N=2,000 (z=1.95996398454: 126/173/174, 1874/1827/1826, 1636/1565/1564)", "ref": "handoff/lifecycle_to_batch5_20261216/RC2_DECISIONS.md:58"},
            {"clause": "G1 complete promotion subgates (delta>=0.010, Brier<=0, >=3/4 yrs, within-stratum & LOSO >=60%) & 0.1*delta injection tolerance", "ref": "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md:181-186"},
            {"clause": "v3A wave-preserving >=80% exchangeable block null & v3B conditional baseline", "ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:264-275"},
            {"clause": "Fixed candidate family m=2 (L2-01, L2-02), delta=0.010, 2*delta=0.020, H8+4, D10x30m AGE4, zero real Y", "ref": "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md:59-99"},
            {"clause": "Historical failures preserved: W23-P1=CALIBRATION_FAIL, W23-P2=HARD_BLOCKED, CAL30-V1=CALIBRATION_FAIL", "ref": "work/evo_d13_l2_cal30_v1/DELIVERY.json"},
        ],
        "explicit_v2_revisions": [
            {"id": "REV-1", "section": "§3.4-§3.5", "change": "Remove intra-slot double Bonferroni: nominal_reject_s = (min(X,Y)>0) AND holm_reject_s; SLOT_MIN_INCREMENT_SIMULTANEOUS_95_LCB at alpha=0.025 (retaining V1 0.0125 as parallel non-voting diagnostic)."},
            {"id": "REV-2", "section": "§6.7-§6.9", "change": "Separate B2-A fixed-predictor conditional coverage (M=1,000 vectorized oracle verified vs M_ref=10,000 <= 0.00025 RMSE) from B2-B zero-extra-fit training variance attribution & unconditional diagnostic."},
            {"id": "REV-3", "section": "§6.2", "change": "R7 Equal-effect base-rate stress: independent intercept & gamma calibration + N=1,500 validation for BR020, BR035, BR050, plus 500-rep equal-parameter drift attribution."},
            {"id": "REV-4", "section": "§6.1, §6.3-§6.6, §16.1", "change": "R8 additions: N08B exact binary conditional null, N14B symmetric partial null (S1=0, S2=2*delta), N02 wave-closed sync_5d superblock exact-length permutation (zero wave cuts), N02/N05B full 4-arm coverage, realized dependence audit."},
            {"id": "REV-5", "section": "§5, §16.3", "change": "Stage B hard-environment bootstrap parity across 11 environments (560 reps x 3 primary schemes) with exact shared first-2000 multiplier indices and presorted exact midrank reference."},
            {"id": "REV-6", "section": "§7", "change": "Stage D zero-discretion feasibility gate (17 new DEV cells + 2 pre-registered Stage C reused MDE cells = 19 reported cells) enabling clean POWER/COVERAGE/RESOURCE_FEASIBILITY_HOLD with zero formal lock consumption."},
            {"id": "REV-7", "section": "§9-§10, §16.2", "change": "New seed namespace LC5-D13-L2-CAL30-V2 with full in-memory V1/W23-P1 intersection proof; verifier hardened with V01-V12, NB-L3-CAL30-01, and 30-vector dual-mode tamper suite."},
        ],
    }


def build_commands_txt() -> str:
    return "\n".join([
        "# D13-L2-CAL30-02 V1.0 deterministic offline verification & replay commands",
        "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
        "/usr/bin/python3 -I -B verify.py --public",
        "/usr/bin/python3 -I -B verify.py --tamper-test",
        "# Repository root governance & whitelist checks (run from repo root):",
        "/usr/bin/python3 -B -m unittest discover -s work/evo_d13_l2_cal30_v2/tests -v",
        "/usr/bin/python3 -B work/evo_d13_l2_cal30_v2/verify.py --public",
        "/usr/bin/python3 -B work/evo_d13_l2_cal30_v2/verify.py --tamper-test",
        "/usr/bin/python3 -B scripts/check_d121_public_whitelist.py",
        "/usr/bin/python3 -B research_audit/audit.py check",
        "git diff --check",
        "# Local full calibration run (Stages A -> B -> C -> D -> conditional E/F; reads ONLY sealed POOL30 private_local/tables):",
        ".venv/bin/python3 -B work/evo_d13_l2_cal30_v2/src/run_d13_l2_cal30_v2.py --stage ALL",
    ]) + "\n"


def write_frozen_contracts_and_scope(card_root: Path) -> Dict[str, Any]:
    proto = build_protocol_dict()
    p_bytes, p_sha = write_canonical_json(card_root / "private_local/PROTOCOL.json", proto)

    contracts = build_all_contracts()
    written: Dict[str, Dict[str, Any]] = {}
    for rel, payload in sorted(contracts.items()):
        sz, sha = write_canonical_json(card_root / rel, payload)
        written[rel] = {"bytes": sz, "sha256": sha}

    scope = build_scope_dict(p_sha)
    s_bytes, s_sha = write_canonical_json(card_root / "SCOPE.json", scope)
    (card_root / "commands.txt").write_text(build_commands_txt(), encoding="utf-8")

    return {
        "protocol_bytes": p_bytes,
        "protocol_sha256": p_sha,
        "scope_bytes": s_bytes,
        "scope_sha256": s_sha,
        "contracts": written,
    }
