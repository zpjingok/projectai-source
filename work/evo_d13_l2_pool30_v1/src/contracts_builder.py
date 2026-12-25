"""Frozen contract builders (6 public contract/*.json + SCOPE.json + commands.txt + PROTOCOL.json).

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .binding import (
    A_PUSH_D_MIN,
    A_PUSH_ER8_MIN,
    ALARM_BUDGET_Q,
    ALL_ORDER_COLUMNS_8,
    BASE30_ACTIVE_SEGMENTS,
    BASE30_DECISION_BASE_ROWS,
    BASE30_ME_PULLBACK_QUIET_DEFERRED,
    BASE30_NATIVE_60M_BARS,
    BASE30_OBSERVED_BARS_ROWS,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CAL_IF_A,
    CAL_IF_COVERAGE_PASS_MIN,
    CAL_IF_D,
    CAL_IF_DELTA,
    CAL_IF_FALLBACK_SYNC,
    CAL_IF_FORMAL_BASE_REPLICATES,
    CAL_IF_FORMAL_ENV_COUNT,
    CAL_IF_FWER_PASS_MAX,
    CAL_IF_H,
    CAL_IF_M,
    CAL_IF_N05_DUAL_TRACK,
    CAL_IF_N_FORMAL,
    CAL_IF_PARENT_G1_REF,
    CAL_IF_POWER_PASS_MIN,
    CAL_IF_PRIMARY_SYNC,
    CAL_IF_PRIMARY_TRIPLET,
    CAL_IF_Q,
    CAL_IF_SE_MAX_PLANNING,
    CAL_IF_SE_MAX_SIMULTANEOUS,
    CAL_IF_STRESS_SYNC,
    CAL_IF_U,
    CAL_IF_WILSON_REF,
    CAL_IF_WILSON_Z,
    CANDIDATE_FAMILY_SIZE,
    CAP_MAX_MARKET_EMPTY_GAP_TD,
    CAP_MAX_SYM_SHARE_GREEN,
    CAP_MAX_SYM_SHARE_HOLD,
    CAP_MIN_CONTRIB_SYMBOLS,
    CAP_MIN_CORE_FEATURE_COVERAGE,
    CAP_OUTER_SUBOPPS_GREEN,
    CAP_OUTER_SUBOPPS_REVIEW,
    CAP_OUTER_WAVES_GREEN,
    CAP_OUTER_WAVES_REVIEW,
    CAP_PARENT_MIN_EVENTS_PER_FOLD,
    CAP_PARENT_MIN_INDEP_GROUPS,
    CAP_PER_FOLD_WAVES_GREEN,
    CAP_PER_FOLD_WAVES_REVIEW,
    CHANNEL_STAT_SUFFIXES_6,
    COMMON_ANCHOR_AGE,
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_START_2016_SHANGHAI_SEC,
    DIAGNOSTIC_HORIZONS,
    FOLD_NAMES,
    IDENT_MIN_NONCONST_RESIDUAL_COLS,
    IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD,
    IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    KINEMATIC_CHANNELS_8,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    MA_PERIODS,
    ME_BG_MIN,
    ME_PUSH_R_GE_2_SHARE_MIN,
    ME_Q_PB_MAX,
    NOT_MEASURED_FIELDS,
    OUTER_FOLDS,
    PRICE_SCALE,
    PRIMARY_HORIZON,
    PRIVATE_PARQUET_TABLES,
    PROTOCOL_VERSION,
    PULLBACK_MAX_BARS,
    PURGE_BUFFER,
    PUSH_WINDOW,
    QUIET_MIN_BARS,
    REQUIRED_PARENT_PARENT_SHA,
    REQUIRED_PARENT_SHA,
    SANDBOX_REL,
    SCOPE_TAG,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    STAGE,
    SUBOPP_L4_STATUSES,
    SUPPORT_STATES_5,
    SYNC_30D_ORIGIN_SHANGHAI_SEC,
    SYNC_30D_WINDOW_SEC,
    TIME_BLOCK_SCHEMES,
    UPSTREAM_AUDIT_SHA256,
    UPSTREAM_CARD_ID,
    UPSTREAM_DELIVERY_SHA256,
    UPSTREAM_MANIFEST_SHA256,
    UPSTREAM_REVIEW_ZIP_SHA256,
    UPSTREAM_SEALED_COMMIT,
    UPSTREAM_STATUS,
    UPSTREAM_SUMMARY_SHA256,
    VERSION,
    WORK_ORDER_ID,
    YEARS,
)
from .canonical import PARQUET_CANONICALIZATION_SPEC, canonical_sha256, write_canonical_json


def build_pool_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_POOL_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "domain": "D10",
        "symbols": list(D10_SYMBOLS),
        "timeframe": "30m",
        "decision_start_date": "2016-01-01",
        "decision_cutoff_exclusive_date": "2024-01-01",
        "decision_start_shanghai_sec": D_START_2016_SHANGHAI_SEC,
        "decision_cutoff_shanghai_sec": D_CUTOFF_SHANGHAI_SEC,
        "years": list(YEARS),
        "folds": list(FOLD_NAMES),
        "outer_folds": list(OUTER_FOLDS),
        "upstream_foundation": {
            "card_id": UPSTREAM_CARD_ID,
            "sealed_commit": UPSTREAM_SEALED_COMMIT,
            "status": UPSTREAM_STATUS,
            "delivery_sha256": UPSTREAM_DELIVERY_SHA256,
            "manifest_sha256": UPSTREAM_MANIFEST_SHA256,
            "review_zip_sha256": UPSTREAM_REVIEW_ZIP_SHA256,
            "summary_sha256": UPSTREAM_SUMMARY_SHA256,
            "audit_sha256": UPSTREAM_AUDIT_SHA256,
            "decision_base_rows": BASE30_DECISION_BASE_ROWS,
            "observed_bars_rows": BASE30_OBSERVED_BARS_ROWS,
            "active_segments": BASE30_ACTIVE_SEGMENTS,
            "native_60m_bars": BASE30_NATIVE_60M_BARS,
            "direct_market_data_reads_allowed": False,
        },
        "horizons": {
            "primary_horizon": PRIMARY_HORIZON,
            "purge_buffer": PURGE_BUFFER,
            "primary_with_buffer": PRIMARY_HORIZON + PURGE_BUFFER,
            "diagnostic_horizons": list(DIAGNOSTIC_HORIZONS),
        },
        "wave_and_pullback_rules": {
            "push_window": PUSH_WINDOW,
            "pullback_max_bars": PULLBACK_MAX_BARS,
            "quiet_min_bars": QUIET_MIN_BARS,
            "common_anchor_age": COMMON_ANCHOR_AGE,
            "common_cooldown_bars": PRIMARY_HORIZON,
            "common_cooldown_shared_long_short_per_symbol": True,
            "common_cooldown_no_carryover_to_age5": True,
            "b_push_confirmation": "M20(t) > M35(t) > M50(t) > M60(t) AND (V20(t) + V35(t) > 0) AND (V50(t) + V60(t) > 0)",
            "a_price_push_control": {
                "d_push_min": A_PUSH_D_MIN,
                "er8_min": A_PUSH_ER8_MIN,
                "candidate_slots": 0,
                "forbid_post_hoc_intersection_filter_on_b": True,
            },
            "sep_core": "(G20_35(t) <= 0) OR (V20(t) <= 0 AND V35(t) <= 0)",
            "sep_deep": "(G50_60(t) <= 0) OR (V50(t) <= 0 AND V60(t) <= 0)",
            "support_states_5": list(SUPPORT_STATES_5),
            "subopp_l4_statuses": list(SUBOPP_L4_STATUSES),
            "same_bar_transition_priority": [
                "1_SEGMENT_CLOCK_VALIDITY",
                "2_SEP_CORE_OR_SEP_DEEP_TERMINATE_WAVE",
                "3_COMPUTE_PULLBACK_AGE_1_TO_8",
                "4_EMIT_BLIND_FEATURES_AND_L1_OBSERVATION",
                "5_IF_AGE_EQ_4_EVAL_L4_COMMON_AND_H8_COOLDOWN",
                "6_IF_CLOSE_GT_REF_CLOSE_REARM_NEXT_BAR",
                "7_IF_AGE_EQ_8_AND_UNRECOVERED_TIMEOUT_WAIT_REARM",
            ],
            "cross_fold_wave_policy": "NEVER_SPLIT_MACRO_WAVE_RECORD_IN_FOLD_PURGE_INDEX",
        },
        "me_pullback_quiet_l2_v1": {
            "base30_me_pullback_quiet_preserved": BASE30_ME_PULLBACK_QUIET_DEFERRED,
            "derived_field_name": "me_pullback_quiet_l2_v1",
            "me_bg_min": ME_BG_MIN,
            "push_r_ge_2_share_min": ME_PUSH_R_GE_2_SHARE_MIN,
            "q_pb_max": ME_Q_PB_MAX,
            "min_pullback_age": QUIET_MIN_BARS,
            "stratification_only_zero_filter_slots": True,
            "l3_l4_background_stratification_only": True,
        },
        "capacity_gates": {
            "parent_min_events_per_fold": CAP_PARENT_MIN_EVENTS_PER_FOLD,
            "parent_min_independent_groups": CAP_PARENT_MIN_INDEP_GROUPS,
            "outer_waves_green": CAP_OUTER_WAVES_GREEN,
            "outer_waves_review": CAP_OUTER_WAVES_REVIEW,
            "per_fold_waves_green": CAP_PER_FOLD_WAVES_GREEN,
            "per_fold_waves_review": CAP_PER_FOLD_WAVES_REVIEW,
            "outer_subopps_green": CAP_OUTER_SUBOPPS_GREEN,
            "outer_subopps_review": CAP_OUTER_SUBOPPS_REVIEW,
            "min_contributing_symbols": CAP_MIN_CONTRIB_SYMBOLS,
            "max_single_symbol_share_green": CAP_MAX_SYM_SHARE_GREEN,
            "max_single_symbol_share_hold": CAP_MAX_SYM_SHARE_HOLD,
            "min_core_feature_coverage": CAP_MIN_CORE_FEATURE_COVERAGE,
            "max_market_empty_gap_trading_days": CAP_MAX_MARKET_EMPTY_GAP_TD,
        },
        "scientific_isolation": {
            "real_y": 0,
            "scientific_tickets": 0,
            "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
            "evolution_ledger_lines": LEDGER_FROZEN_LINES,
            "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
            "step_2": "NOT_ISSUED",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
        },
    }


def build_feature_schema() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_FEATURE_SCHEMA_V1",
        "work_order": WORK_ORDER_ID,
        "price_scale_int": PRICE_SCALE,
        "ma_periods_11": list(MA_PERIODS),
        "nested_column_counts": {
            "M0": len(M0_COLUMNS),
            "M1_unordered": len(M1_UNORDERED_COLUMNS),
            "M1_L2_01": len(M1_L2_01_COLUMNS),
            "M1_L2_02": len(M1_L2_02_COLUMNS),
        },
        "m0_columns": list(M0_COLUMNS),
        "m0_definitions": {
            "push_net_atr": "(P[p] - P[p-8]) / ATR60[p-8]",
            "push_er_signed": "(P[p] - P[p-8]) / sum_{j=p-7..p} |C[j] - C[j-1]| (UNKNOWN if denom==0)",
            "push_mae_atr": "max_{u in [p-8,p]} (max_{v in [p-8,u]} P[v] - L_star[u]) / ATR60[p-8]",
            "pullback_depth_atr": "(P[p] - min_{j in [s0,t]} L_star[j]) / ATR60[p]",
            "pullback_age": "t - s0 + 1 in {1..8} (structural constant 4 on L4_COMMON_AGE4; zeroed/dropped cleanly during L4_COMMON fitting, non-constant on L1 & L4_ARM)",
            "close_rebound_atr": "(P[t] - min_{j in [s0,t]} L_star[j]) / ATR60[p]",
            "last_close_change_atr": "(P[t] - P[t-1]) / ATR60[p]",
            "atr14_over_atr60": "ATR14_raw[t] / ATR60[t]",
        },
        "m1_unordered_channels_8": list(KINEMATIC_CHANNELS_8),
        "m1_unordered_channel_stats_6": list(CHANNEL_STAT_SUFFIXES_6),
        "m1_unordered_prev7_window": "J_t = {t-7, t-6, t-5, t-4, t-3, t-2, t-1}; mean_prev7 & std_prev7(ddof=0) summed over ascending-sorted values for exact bit-level permutation invariance over J_pb subset J_t",
        "m1_unordered_columns": list(M1_UNORDERED_COLUMNS),
        "m1_unordered_static_composite_formula": "1[V3_had_nonpos_now_pos==1 & V5_had_nonpos_now_pos==1 & V20_had_nonpos_prev7==0 & V35_had_nonpos_prev7==0 & V20(t)>0 & V35(t)>0]",
        "bounded_penetration_formula": "pi_tilde = pi / (1 + abs(pi)); small_denom_guard = ((denom / A_p) < 1e-6); zero arbitrary empirical clipping",
        "conditional_permutation_centering": {
            "permuted_index_set": "J_pb(t) = [s0, t-1], cardinality m = age(t) - 1 in {0..7}; terminal bar t fixed",
            "m_le_1_policy": "T01..T08 = 0.0 with explicit status NO_PERMUTATION_DEGREE (distinct from UNKNOWN)",
            "ols_trend_bar_index_scale": "x_j = (j - s0) / 7.0 (shared identically by T02 and T06; exact permutation expectation = 0.0)",
            "right_censored_recovery_bound": "tau_tilde = t + 1 when weak set non-empty and no recovery in (u_min, t]; R_(a,b) = 0.0 when either weak set is empty",
            "exact_m_factorial_parity_tol": 1e-12,
        },
        "slot_l2_01_columns": list(SLOT_L2_01_COLUMNS),
        "slot_l2_02_columns": list(SLOT_L2_02_COLUMNS),
        "all_order_columns_8": list(ALL_ORDER_COLUMNS_8),
        "m1_l2_01_columns": list(M1_L2_01_COLUMNS),
        "m1_l2_02_columns": list(M1_L2_02_COLUMNS),
        "forbid_combined_t01_t08_third_model": True,
        "forbid_static_existence_inside_t_columns": True,
        "forbid_me_l3_l4_maturity_subopp_len_in_feature_matrix": True,
        "identifiability_hard_gates": {
            "svd_relative_tolerance": IDENT_SVD_REL_TOL,
            "minimum_residual_rank_per_slot": IDENT_MIN_RESIDUAL_RANK,
            "minimum_nonconstant_residual_columns": IDENT_MIN_NONCONST_RESIDUAL_COLS,
            "minimum_order_active_share_age4": IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4,
            "minimum_order_active_endpoints_fold": IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD,
        },
    }


def build_candidate_registry() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CANDIDATE_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "candidate_family_size": CANDIDATE_FAMILY_SIZE,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "real_y": 0,
        "scientific_tickets": 0,
        "baselines": [
            {
                "arm_id": "M0",
                "role": "PURE_PRICE_VOLATILITY_BASELINE",
                "column_count": len(M0_COLUMNS),
                "columns": list(M0_COLUMNS),
                "competes_in_m": False,
            },
            {
                "arm_id": "M1_unordered",
                "role": "UNORDERED_AMPLITUDE_AND_STATIC_EXISTENCE_CONTROL",
                "column_count": len(M1_UNORDERED_COLUMNS),
                "columns": list(M1_UNORDERED_COLUMNS),
                "competes_in_m": False,
            },
        ],
        "competing_slots": [
            {
                "slot_id": "L2-01",
                "arm_id": "M1_L2_01",
                "description": "MA3/5 slope recovery temporal ordering (T01-T04)",
                "order_columns": list(SLOT_L2_01_COLUMNS),
                "column_count": len(M1_L2_01_COLUMNS),
                "competes_in_m": True,
            },
            {
                "slot_id": "L2-02",
                "arm_id": "M1_L2_02",
                "description": "MA3/5 gap contraction-to-expansion temporal ordering (T05-T08)",
                "order_columns": list(SLOT_L2_02_COLUMNS),
                "column_count": len(M1_L2_02_COLUMNS),
                "competes_in_m": True,
            },
        ],
        "zero_slot_stratifiers": [
            "A_PRICE_PUSH",
            "me_pullback_quiet_l2_v1",
            "base30_me_local_quiet_in_active_bg",
            "base30_me_bg_dormant",
            "base30_me_limit_lock_status",
            "friction_1t_2t_over_atr14_raw",
            "L3_MA120_168",
            "L4_MA300_600",
        ],
        "forbid_combined_slot": True,
    }


def build_alarm_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_ALARM_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "alarm_budget_q": ALARM_BUDGET_Q,
        "same_arm_cooldown_bars": PRIMARY_HORIZON,
        "common_scoring_set": {
            "table": "l4_common_age4",
            "anchor_rule": "pullback_age == 4 (model-independent)",
            "common_anchor_age": COMMON_ANCHOR_AGE,
            "cooldown_clock": "per-symbol consecutive active 30m decision bars (long+short shared), >= last_accepted + 8",
            "no_carryover_on_cooldown_reject": True,
            "equal_weight_control_table": "l1_equal_weight",
            "equal_weight_rule": "w_ij = 1 / |E_j| per subopportunity j (never exposed as model feature)",
        },
        "arm_replay_interface": {
            "table": "arm_replay_index",
            "separate_from_l4_common": True,
            "threshold_estimation_scope": "IN_TRAINING_FOLD_ONLY_FROZEN_OUT_OF_FOLD",
            "tie_breaking": "STRICT_GE_THRESHOLD_DETERMINISTIC",
            "lead_definition": "Lead(M1, B) = t_s(B) - t_s(M1) on shared subopportunity_id where both trigger (positive means M1 fires earlier)",
            "one_sided_trigger_policy": "EXPLICIT_SEPARATE_BUCKETS_NEVER_FABRICATE_ZERO_LEAD",
            "pair_buckets": [
                "BOTH_TRIGGERED",
                "M1_ONLY_TRIGGERED",
                "BASE_ONLY_TRIGGERED",
                "NEITHER_TRIGGERED",
            ],
            "metrics_per_subopportunity": [
                "first_crossing_bar",
                "first_actionable_bar",
                "cooldown_suppressed_crossings",
            ],
        },
    }


def build_cluster_contract() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CLUSTER_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "unified_origin_shanghai_sec": D_START_2016_SHANGHAI_SEC,
        "compat_sync_30d_origin_shanghai_sec": SYNC_30D_ORIGIN_SHANGHAI_SEC,
        "compat_sync_30d_window_sec": SYNC_30D_WINDOW_SEC,
        "never_reset_origin_per_symbol": True,
        "wave_assignment_primary": "FIRST_CAUSAL_CONFIRMATION_TIMESTAMP",
        "endpoint_assignment_sensitivity": "OBSERVATION_CLOSE_TIMESTAMP",
        "schemes": [
            {
                "scheme_key": sk,
                "calendar_kind": ck,
                "window_days": wd,
                "base30_col": col,
            }
            for sk, ck, wd, col in TIME_BLOCK_SCHEMES
        ],
        "concentration_metric": {
            "formula": "(sum n_b)^2 / sum(n_b^2)",
            "tag": CONCENTRATION_TAG,
            "disclaimer": CONCENTRATION_DISCLAIMER,
        },
        "primary_sync_for_step2": CAL_IF_PRIMARY_SYNC,
        "primary_internal_variance_triplet": list(CAL_IF_PRIMARY_TRIPLET),
        "forbid_sync_30d_inside_5d_max_k": True,
        "fallback_sync_for_step2": CAL_IF_FALLBACK_SYNC,
        "stress_sync_for_step2": CAL_IF_STRESS_SYNC,
    }


def build_calibration_interface() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CALIBRATION_INTERFACE_V1",
        "work_order": WORK_ORDER_ID,
        "downstream_target_card": "D13-L2-CAL30-01",
        "downstream_status": "NOT_ISSUED",
        "H": CAL_IF_H,
        "u": CAL_IF_U,
        "d": CAL_IF_D,
        "A": CAL_IF_A,
        "delta": CAL_IF_DELTA,
        "m": CAL_IF_M,
        "q": CAL_IF_Q,
        "SE_max_planning": CAL_IF_SE_MAX_PLANNING,
        "SE_max_simultaneous": CAL_IF_SE_MAX_SIMULTANEOUS,
        "N_formal": CAL_IF_N_FORMAL,
        "wilson_z": CAL_IF_WILSON_Z,
        "fwer_pass_max": CAL_IF_FWER_PASS_MAX,
        "coverage_pass_min": CAL_IF_COVERAGE_PASS_MIN,
        "power_pass_min": CAL_IF_POWER_PASS_MIN,
        "wilson_decision_ref": CAL_IF_WILSON_REF,
        "primary_sync": CAL_IF_PRIMARY_SYNC,
        "primary_internal_variance_triplet": list(CAL_IF_PRIMARY_TRIPLET),
        "forbid_sync_30d_inside_5d_max_k": True,
        "fallback_sync": CAL_IF_FALLBACK_SYNC,
        "stress_sync": CAL_IF_STRESS_SYNC,
        "formal_environment_count": CAL_IF_FORMAL_ENV_COUNT,
        "dual_track_n05": list(CAL_IF_N05_DUAL_TRACK),
        "formal_base_replicates": CAL_IF_FORMAL_BASE_REPLICATES,
        "parent_g1_clause_ref": CAL_IF_PARENT_G1_REF,
        "parent_g1_subgates": {
            "delta_auc_min": 0.010,
            "brier_non_worsening": True,
            "min_outer_folds_same_direction": 3,
            "outer_folds_total": 4,
            "within_stratum_and_loso_retention_min": 0.60,
        },
    }


def build_all_contracts() -> Dict[str, Dict[str, Any]]:
    return {
        "contract/POOL_CONTRACT.json": build_pool_contract(),
        "contract/FEATURE_SCHEMA.json": build_feature_schema(),
        "contract/CANDIDATE_REGISTRY.json": build_candidate_registry(),
        "contract/ALARM_CONTRACT.json": build_alarm_contract(),
        "contract/CLUSTER_CONTRACT.json": build_cluster_contract(),
        "contract/CALIBRATION_INTERFACE.json": build_calibration_interface(),
    }


def build_scope_dict(protocol_sha256: str) -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_POOL30_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "authorization_scope": SCOPE_TAG,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "required_parent_parent_sha": REQUIRED_PARENT_PARENT_SHA,
        "workspace": SANDBOX_REL + "/",
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_sha256,
        "upstream_card": UPSTREAM_CARD_ID,
        "upstream_sealed_commit": UPSTREAM_SEALED_COMMIT,
        "upstream_status": UPSTREAM_STATUS,
        "domain": "D10",
        "timeframe": "30m",
        "decision_years": list(YEARS),
        "primary_horizon": PRIMARY_HORIZON,
        "purge_buffer": PURGE_BUFFER,
        "diagnostic_horizons": list(DIAGNOSTIC_HORIZONS),
        "candidate_family_size": CANDIDATE_FAMILY_SIZE,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "alarm_budget_q": ALARM_BUDGET_Q,
        "real_y": 0,
        "scientific_tickets": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "permissions": {
            "allow_direct_market_data_reads": False,
            "allow_2024_a24": False,
            "allow_2025_2026": False,
            "allow_t5": False,
            "allow_gold_silver": False,
            "allow_mt4": False,
            "allow_handdrawn_strategy_v2": False,
            "allow_real_outcomes_y": False,
            "allow_volume_oi": False,
            "allow_gpu": False,
            "allow_ledger_write": False,
            "allow_step_2": False,
            "allow_w23_p2": False,
            "allow_outside_card_writes": False,
        },
        "budget_caps": BUDGET_CAPS_L,
        "not_measured_fields": list(NOT_MEASURED_FIELDS),
        "downstream_gates": {
            "step_2": "NOT_ISSUED",
            "w23_p1": "CALIBRATION_FAIL",
            "w23_p2": "HARD_BLOCKED",
            "next": "NONE",
        },
    }


def build_protocol_dict() -> Dict[str, Any]:
    contracts = build_all_contracts()
    return {
        "schema_version": "D13_L2_POOL30_PROTOCOL_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "contracts_canonical_hashes": {k: canonical_sha256(v) for k, v in sorted(contracts.items())},
        "contracts": contracts,
        "parquet_canonicalization_spec": PARQUET_CANONICALIZATION_SPEC,
        "private_parquet_tables": list(PRIVATE_PARQUET_TABLES),
        "numeric_tolerances": {
            "continuous_float_abs_tol": 1e-12,
            "mirror_and_scale_abs_tol": 1e-12,
            "permutation_mean_abs_tol": 1e-12,
            "discrete_states_keys_counts_tol": 0,
        },
    }


def build_commands_txt() -> str:
    lines = [
        "# D13-L2-POOL30-01 deterministic offline replay & verification commands",
        "/usr/bin/python3 -I -B verify.py --public",
        "/usr/bin/python3 -I -B verify.py --tamper-test",
        "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
        "# Repository root whitelist check (run from repo root):",
        "/usr/bin/python3 -B scripts/check_d121_public_whitelist.py",
        "# Local full blind rebuild from sealed read-only BASE30 (requires local private_local/tables of BASE30):",
        ".venv/bin/python3 -B work/evo_d13_l2_pool30_v1/src/run_d13_l2_pool30.py",
    ]
    return "\n".join(lines) + "\n"


def write_frozen_contracts_and_scope(card_root: Path) -> Dict[str, Any]:
    proto = build_protocol_dict()
    proto_path = card_root / "private_local/PROTOCOL.json"
    p_bytes, p_sha = write_canonical_json(proto_path, proto)

    contracts = build_all_contracts()
    written_contracts: Dict[str, Dict[str, Any]] = {}
    for rel, payload in sorted(contracts.items()):
        sz, sha = write_canonical_json(card_root / rel, payload)
        written_contracts[rel] = {"bytes": sz, "sha256": sha}

    scope = build_scope_dict(p_sha)
    s_bytes, s_sha = write_canonical_json(card_root / "SCOPE.json", scope)

    cmd_path = card_root / "commands.txt"
    cmd_text = build_commands_txt()
    cmd_path.write_text(cmd_text, encoding="utf-8")

    return {
        "protocol_bytes": p_bytes,
        "protocol_sha256": p_sha,
        "scope_bytes": s_bytes,
        "scope_sha256": s_sha,
        "contracts": written_contracts,
    }
