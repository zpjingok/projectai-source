"""Frozen contract builders (7 public contract/*.json + SCOPE.json + commands.txt + PROTOCOL.json).

Pure Python 3.9+ standard library ONLY.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .binding import (
    ALARM_BUDGET_Q,
    ALL_ORDER_COLUMNS_8,
    BASE_RATE_020_REPLICATES,
    BASE_RATE_050_REPLICATES,
    BASE_RATE_STRESS_ENV_IDS,
    BASE_TOTAL_REPLICATES,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BONF_SIM_ALPHA,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    C_GRID,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    COMMON_ANCHOR_AGE,
    CONFIRM_PRIMARY_REPLICATES,
    COVERAGE_FAIL_MAX,
    COVERAGE_HOLD_MIN,
    COVERAGE_PASS_MIN,
    D10_SYMBOLS,
    D_MULT,
    DELTA,
    DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS,
    EFF_MAX_UPPER_BIAS,
    FALLBACK_SYNC,
    FORMAL_BASE_REPLICATES,
    FORMAL_ENV_SPECS,
    FORMAL_N_PER_ENV,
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
    NOT_MEASURED_FIELDS,
    OUTER_VAL_YEARS,
    PARITY_BF_B,
    PARITY_DEV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    POWER_FAIL_MAX,
    POWER_HOLD_MIN,
    POWER_PASS_MIN,
    PRIMARY_HORIZON,
    PRIMARY_SYNC,
    PROTOCOL_VERSION,
    PURGE_BUFFER,
    R2_RECOVERY_SPEC_NAME,
    REFERENCE_SCALE,
    REQUIRED_PARENT_PARENT_SHA,
    REQUIRED_PARENT_SHA,
    RESAMPLE_B,
    RESAMPLE_MIN_VALID_SHARE,
    SANDBOX_REL,
    SE_MAX_PLANNING,
    SE_MAX_SIMULTANEOUS,
    SEED_DOMAINS,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    STAGE,
    STRESS_SYNC,
    TWO_DELTA,
    U_MULT,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_POOL30_CAL_IF_SHA256,
    UPSTREAM_POOL30_CARD_ID,
    UPSTREAM_POOL30_DELIVERY_SHA256,
    UPSTREAM_POOL30_MANIFEST_SHA256,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SUMMARY_SHA256,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    VERSION,
    WILSON_Z,
    WORK_ORDER_ID,
    YEARS,
    ZERO_ARM_MAX_ABS_BIAS,
)
from .canonical import canonical_sha256, write_canonical_json
from .seed_audit import CAL30_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE


def build_gate_definition() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_GATE_DEFINITION_V1",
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
            "bonf_sim_alpha": BONF_SIM_ALPHA,
            "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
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
            "zero_arm_max_abs_bias": ZERO_ARM_MAX_ABS_BIAS,
            "eff_max_upper_bias": EFF_MAX_UPPER_BIAS,
            "v3a_min_exchangeable_weight_share": V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
        },
        "verdict_precedence": "FAIL_STRICTLY_OVERRIDES_HOLD_OVERRIDES_PASS",
    }


def build_dgp_matrix() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_DGP_MATRIX_V1",
        "work_order": WORK_ORDER_ID,
        "primary_horizon": PRIMARY_HORIZON,
        "purge_buffer": PURGE_BUFFER,
        "u": U_MULT,
        "d": D_MULT,
        "reference_scale": REFERENCE_SCALE,
        "default_base_rate": 0.35,
        "base_rate_stress_levels": [0.20, 0.50],
        "four_state_mapping": {
            "CLEAN_ADVANCE": 1,
            "EARLY_BREAKDOWN": 0,
            "AMBIGUOUS_SAME_BAR": 0,
            "UNRESOLVED_DRIFT": 0,
            "ambiguous_retained_in_primary_denominator": True,
        },
        "formal_environment_count": len(FORMAL_ENV_SPECS),
        "formal_N_per_environment": FORMAL_N_PER_ENV,
        "formal_base_replicates": FORMAL_BASE_REPLICATES,
        "confirm_primary_replicates": CONFIRM_PRIMARY_REPLICATES,
        "base_rate_stress_env_ids": list(BASE_RATE_STRESS_ENV_IDS),
        "base_rate_020_replicates": BASE_RATE_020_REPLICATES,
        "base_rate_050_replicates": BASE_RATE_050_REPLICATES,
        "base_total_replicates": BASE_TOTAL_REPLICATES,
        "n05b_explicit_tag": "ENGINE_BOUNDARY_ONLY",
        "n05b_counted_as_e2e_training": False,
        "environments": [dict(e) for e in FORMAL_ENV_SPECS],
    }


def build_model_selection() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_MODEL_SELECTION_V1",
        "work_order": WORK_ORDER_ID,
        "blueprint_ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:231",
        "solver": "PREFIX_CACHED_WARM_START_NEWTON_CHOLESKY_L2_LOGREG",
        "c_grid": list(C_GRID),
        "irls_tol": IRLS_TOL,
        "irls_max_iters": IRLS_MAX_ITERS,
        "intercept_penalized": False,
        "inner_oof_years_start": INNER_VAL_YEARS[0],
        "inner_val_years": list(INNER_VAL_YEARS),
        "outer_val_years": list(OUTER_VAL_YEARS),
        "c_selection_criterion": "MIN_WAVE_WEIGHTED_INNER_OOF_BRIER_TIE_SMALLER_C",
        "calibration_method": "1D_MONOTONIC_PLATT_LOGISTIC_ON_SELECTED_INNER_OOF",
        "calibration_fallback": "WEIGHTED_TRAIN_BASE_RATE_IF_SLOPE_LE_0_OR_NONCONVERGENT",
        "alarm_budget_q": ALARM_BUDGET_Q,
        "common_anchor_age": COMMON_ANCHOR_AGE,
        "l1_equal_weight_and_l4_arm_zero_retrain_reuse": True,
        "arms": {
            "M0": {"column_count": len(M0_COLUMNS), "columns": list(M0_COLUMNS)},
            "M1_unordered": {"column_count": len(M1_UNORDERED_COLUMNS), "columns": list(M1_UNORDERED_COLUMNS)},
            "M1_L2_01": {"column_count": len(M1_L2_01_COLUMNS), "columns": list(M1_L2_01_COLUMNS)},
            "M1_L2_02": {"column_count": len(M1_L2_02_COLUMNS), "columns": list(M1_L2_02_COLUMNS)},
        },
        "order_slots": {
            "L2-01": list(SLOT_L2_01_COLUMNS),
            "L2-02": list(SLOT_L2_02_COLUMNS),
            "all_8_order_cols": list(ALL_ORDER_COLUMNS_8),
        },
    }


def build_cluster_policy() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_CLUSTER_POLICY_V1",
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
        "fallback_10d_rule": "ONLY_IF_5D_FAILS_DEPENDENCE_ENVS_ONLY_AND_10D_PASSES_ALL_25_FORMAL",
        "se_max_planning": SE_MAX_PLANNING,
        "se_max_simultaneous": SE_MAX_SIMULTANEOUS,
    }


def build_resampling_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_RESAMPLING_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "blueprint_ref": "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md:250",
        "B_shared_paired_resamples": RESAMPLE_B,
        "min_valid_resample_share": RESAMPLE_MIN_VALID_SHARE,
        "method": "WEIGHTED_DELONG_FIRST_ORDER_INFLUENCE_CLUSTER_MULTINOMIAL_WITH_CR1_SCALE",
        "batch_independent_multipliers_required": True,
        "forbid_single_static_matrix_across_all_replicates": True,
        "one_sided_centered_p_formula": "(1 + count(E_star >= delta_hat)) / (1 + B_valid)",
        "bonferroni_sim_lcb_formula": "delta_hat - Q_{1 - 0.05/4}(E_star)",
        "two_sided_95_ci_formula": "[delta_hat - Q_0.975(E_star), delta_hat - Q_0.025(E_star)]",
        "cr1_student_t_dual_track_logged": True,
        "stage_b_parity_gate": {
            "dev_reps": PARITY_DEV_REPS,
            "bruteforce_B": PARITY_BF_B,
            "max_median_abs_p_diff": PARITY_MAX_MEDIAN_P_DIFF,
            "max_median_abs_lcb_diff": PARITY_MAX_MEDIAN_LCB_DIFF,
            "min_decision_agreement": PARITY_MIN_DECISION_AGREEMENT,
        },
    }


def build_formal_slot_registry() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_FORMAL_SLOT_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "competing_slots": [
            {"slot_id": "L2-01", "arm_id": "M1_L2_01", "order_columns": list(SLOT_L2_01_COLUMNS)},
            {"slot_id": "L2-02", "arm_id": "M1_L2_02", "order_columns": list(SLOT_L2_02_COLUMNS)},
        ],
        "formal_lock_store_policy": "APPEND_ONLY_HASH_CHAINED_SINGLE_RUN_NO_SILENT_REROLL",
        "registered_formal_slots": [f"FORMAL:{e['env_id']}" for e in FORMAL_ENV_SPECS],
        "registered_confirm_primary_slots": [f"CONFIRM_PRIMARY:{e['env_id']}" for e in FORMAL_ENV_SPECS],
        "registered_base_rate_020_slots": [f"BASE_RATE_020:{eid}" for eid in BASE_RATE_STRESS_ENV_IDS],
        "registered_base_rate_050_slots": [f"BASE_RATE_050:{eid}" for eid in BASE_RATE_STRESS_ENV_IDS],
        "conditional_confirm_fallback_10d_slots": [f"CONFIRM_FALLBACK_10D:{e['env_id']}" for e in FORMAL_ENV_SPECS],
    }


def build_seed_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_SEED_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "seed_namespace": CAL30_SEED_NAMESPACE,
        "w23_p1_excluded_namespace": W23_P1_SEED_NAMESPACE,
        "derivation_formula": "SHA-256(namespace || '|' || protocol_hash || '|' || domain_tag || '|' || env_id || '|' || batch_id || '|' || replicate_id || '|' || stream_tag)",
        "orthogonal_domains": list(SEED_DOMAINS),
        "zero_collision_required": True,
    }


def build_all_contracts() -> Dict[str, Dict[str, Any]]:
    return {
        "contract/GATE_DEFINITION.json": build_gate_definition(),
        "contract/DGP_MATRIX.json": build_dgp_matrix(),
        "contract/MODEL_SELECTION.json": build_model_selection(),
        "contract/CLUSTER_POLICY.json": build_cluster_policy(),
        "contract/RESAMPLING_CONTRACT.json": build_resampling_contract(),
        "contract/FORMAL_SLOT_REGISTRY.json": build_formal_slot_registry(),
        "contract/SEED_CONTRACT.json": build_seed_contract(),
    }


def build_protocol_dict() -> Dict[str, Any]:
    contracts = build_all_contracts()
    return {
        "schema_version": "D13_L2_CAL30_PROTOCOL_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "required_parent_parent_sha": REQUIRED_PARENT_PARENT_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "upstream_pool30_hashes": {
            "delivery_sha256": UPSTREAM_POOL30_DELIVERY_SHA256,
            "manifest_sha256": UPSTREAM_POOL30_MANIFEST_SHA256,
            "summary_sha256": UPSTREAM_POOL30_SUMMARY_SHA256,
            "cal_if_sha256": UPSTREAM_POOL30_CAL_IF_SHA256,
        },
        "upstream_pool30_parquets": UPSTREAM_POOL30_PARQUETS,
        "contracts_canonical_hashes": {k: canonical_sha256(v) for k, v in sorted(contracts.items())},
        "contracts": contracts,
    }


def build_scope_dict(protocol_sha256: str) -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "required_parent_parent_sha": REQUIRED_PARENT_PARENT_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "upstream_pool30_card": UPSTREAM_POOL30_CARD_ID,
        "workspace": SANDBOX_REL + "/",
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_sha256,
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
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "delta": DELTA,
        "two_delta": TWO_DELTA,
        "alarm_budget_q": ALARM_BUDGET_Q,
        "formal_N_per_environment": FORMAL_N_PER_ENV,
        "formal_base_environment_count": len(FORMAL_ENV_SPECS),
        "formal_base_replicates": FORMAL_BASE_REPLICATES,
        "real_y": 0,
        "scientific_tickets": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "permissions": {
            "allow_direct_market_data_reads": False,
            "allow_base30_private_ohlc_reads": False,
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
        "budget_caps": BUDGET_CAPS_L,
        "not_measured_fields": list(NOT_MEASURED_FIELDS),
        "downstream_gates": {
            "step_3": "NOT_ISSUED",
            "w23_p1": "CALIBRATION_FAIL",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
        },
    }


def build_commands_txt() -> str:
    return "\n".join([
        "# D13-L2-CAL30-01 deterministic offline verification & replay commands",
        "/usr/bin/python3 -I -B verify.py --public",
        "/usr/bin/python3 -I -B verify.py --tamper-test",
        "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
        "# Repository root whitelist check (run from repo root):",
        "/usr/bin/python3 -B scripts/check_d121_public_whitelist.py",
        "# Local full calibration run (reads ONLY sealed read-only POOL30 private_local/tables):",
        ".venv/bin/python3 -B work/evo_d13_l2_cal30_v1/src/run_d13_l2_cal30.py --all",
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
