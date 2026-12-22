"""Build SCOPE.json and all 6 frozen contract JSONs for D13-L-LIFECYCLE-PRE20-01 V1.0.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .binding import (
    ATR_SCALES_2,
    BH_FDR_Q_MAX,
    CAUSAL_SNAPSHOT_META_9,
    CENSUS_CLASSES_8,
    COMPUTE_TIER,
    CORE_INTERFACE_V1_SHA256,
    CORE_MANIFEST_SHA256,
    CORE_PROTOCOL_HASH,
    D10_MATURE_8,
    D10_NOT_LISTED_PRE20,
    D10_SHORT_HISTORY,
    D10_SYMBOLS,
    DISCOVERY_DEFAULT_VIEWS_V0_V5,
    DISCOVERY_EXPLICIT_REF_VIEWS,
    DISCOVERY_FORBIDDEN_VIEWS,
    EVENT_LAG_BUCKETS_5,
    EXECUTOR,
    EXPECTED_BRANCH,
    EXPECTED_DAILY_MA60_CLASSIFICATION,
    EXPECTED_DECISION_BARS,
    EXPECTED_EVENT_RECORDS,
    EXPECTED_LEGACY_S_OPPORTUNITIES,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    EXPECTED_MAX_CLOSE_TS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_PARENT_COMMIT,
    EXPECTED_RESEARCH_AUDIT_RECORDS,
    EXPECTED_SEGMENTS,
    EXT_ARTIFACT_MANIFEST_SHA256,
    EXT_DELIVERY_SHA256,
    EXT_DISCOVERY_INTERFACE_V2_SHA256,
    EXT_FOUNDATION_REGISTRY_SHA256,
    EXT_PRIOR_SEAL_SHA256,
    EXT_PROTOCOL_HASH,
    EXT_REVIEW_ZIP_SHA256,
    F07_CONSERVATIVE_DUAL_TOUCH_RULE,
    F07_K_SL_GRID,
    F07_MK_RATIO_GRID,
    F07_TMAX_GRID,
    FAMILY_BUDGET_CAPS,
    GOVERNANCE_LOCKS,
    HORIZONS_3,
    INVENTORY_PROTOCOL_HASH,
    L09_CROSS_TF_GATE,
    L_PARQUET_FILENAMES_5,
    MA_PERIODS_11,
    MAX_NEW_PYTHON_PHYSICAL_LINES,
    MAX_ROUTING_PROD_SLOC_RATIO,
    MIN_DELTA_AUC_INTEREST,
    MIN_INDEPENDENT_WAVES,
    MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN,
    MIN_MATURE_SYMBOL_SUPPORT,
    MIN_TEMPORAL_ORDER_GAIN,
    MIN_YEAR_SUPPORT,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS_6,
    PHASE,
    POSTHOC_ONLY_COLUMNS,
    PRE20_CUTOFF_TS,
    PRE20_YEARS_4,
    R21_EXPECTED_BASELINE,
    R28_NON_ADJACENT_PAIRS,
    REQUIRED_CONTRACTS_6,
    REQUIRED_EVIDENCE_16,
    SEMANTIC_LAYERS_ENUM_4,
    SHARED_DISCOVERY_BUDGET_POOL,
    SHUFFLE_SEEDS_5,
    STAGE_C_BATCH1_CAP,
    STAGE_C_RESERVED_BUDGET,
    STATIC_COST_D10_SHA256,
    UPSTREAM_CORE_COMMIT,
    UPSTREAM_CORE_PARQUET_16,
    UPSTREAM_CORE_REL,
    UPSTREAM_EXT_PARQUET_5,
    UPSTREAM_EXT_REL,
    VERSION,
    VERSION_TAG,
    WAVE_THETA_GRID_3,
    WORK_DIR_REL,
    WORK_ORDER_ID,
    Y2018_START_TS,
    Y2019_START_TS,
)
from .canonical import strict_json_loads, write_pretty_json


def _derived_causal_feature_names() -> List[str]:
    names: List[str] = [
        "causal_price_dir_w10",
        "causal_price_dir_w20",
        "causal_regime_code",
        "causal_is_advancing",
        "s1_any_count",
        "s2_any_count",
        "s3_any_count",
        "s4_any_count",
        "s5_any_count",
        "s6_any_count",
        "s7_any_count",
        "s8_multi_sync_count",
        "q_act_pos_rol_pos_share",
        "q_act_pos_rol_neg_share",
        "q_act_neg_rol_pos_share",
        "q_act_neg_rol_neg_share",
        "ev_count_lag0",
        "ev_count_lag1_3",
        "ev_count_lag4_8",
        "ev_count_lag9_20",
        "ev_count_lag21_60",
        "ev_vel_pos_lag1_3",
        "ev_vel_neg_lag1_3",
        "ev_pair_cross_lag1_3",
        "ev_flat_exit_lag1_3",
        "ev_htf_dir_lag1_3",
        "ev_accel_pos_lag1_3",
        "ev_relay_accel_to_vel_1_3",
        "ev_relay_vel_to_pair_1_3",
        "ev_relay_flat_to_vel_1_3",
        "ev_relay_fast_to_slow_1_8",
        "ev_relay_htf_to_30m_1_8",
        "p2a_bag_close_inc_mean",
        "p2a_bag_close_inc_std",
        "p2a_bag_close_inc_min",
        "p2a_bag_close_inc_max",
        "p2a_bag_range_mean",
        "p2a_bag_range_std",
        "p2a_bag_vel20_mean",
        "p2a_bag_vel20_std",
        "p2a_bag_vel60_mean",
        "p2a_bag_vel60_std",
        "p2a_bag_accel20_mean",
        "p2a_bag_accel20_std",
        "p2a_bag_dist20_mean",
        "p2a_bag_dist20_std",
        "p2a_bag_ev_total_sum",
        "p3_vel20_lag1",
        "p3_vel20_lag2",
        "p3_vel20_lag4",
        "p3_vel20_lag8",
        "p3_accel20_lag1",
        "p3_accel20_lag2",
        "p3_dist20_lag1",
        "p3_dist20_lag4",
        "p3_close_inc_lag1",
        "p3_close_inc_lag2",
        "p3_close_inc_lag4",
    ]
    for p in MA_PERIODS_11:
        names.extend(
            [
                f"l03_b_sign_{p}",
                f"l03_b_norm_{p}",
                f"l03_b_ready_{p}",
                f"s1_zero_cross_{p}",
                f"s2_decel_reaccel_{p}",
                f"s5_sustained_accel_{p}",
                f"s6_decel_onset_{p}",
            ]
        )
    for a, b in R28_NON_ADJACENT_PAIRS:
        names.extend([f"r28_gap_{a}_{b}", f"r28_opening_raw_{a}_{b}"])
    return sorted(set(names))


def build_all_contracts(card_root: Path, repo_root: Path) -> Dict[str, Any]:
    """Generate SCOPE.json and all 6 contract/*.json files deterministically."""
    ext_di_path = repo_root / UPSTREAM_EXT_REL / "contract/DISCOVERY_INTERFACE_V2.json"
    ext_reg_path = repo_root / UPSTREAM_EXT_REL / "contract/FOUNDATION_REGISTRY.json"
    ext_anti_path = repo_root / UPSTREAM_EXT_REL / "evidence/anti_collapse.json"
    ext_r21_path = repo_root / UPSTREAM_EXT_REL / "evidence/daily_rollover_isolation.json"

    di_v2 = strict_json_loads(ext_di_path.read_bytes(), "DISCOVERY_INTERFACE_V2")
    _ = strict_json_loads(ext_reg_path.read_bytes(), "FOUNDATION_REGISTRY")
    anti = strict_json_loads(ext_anti_path.read_bytes(), "anti_collapse")
    r21_ev = strict_json_loads(ext_r21_path.read_bytes(), "daily_rollover_isolation")

    field_reg = di_v2["field_registry"]
    v0_v5_fields = sorted(k for k, m in field_reg.items() if m["view"] in DISCOVERY_DEFAULT_VIEWS_V0_V5)
    v6_v7_fields = sorted(k for k, m in field_reg.items() if m["view"] in DISCOVERY_EXPLICIT_REF_VIEWS)
    v8_fields = sorted(k for k, m in field_reg.items() if m["view"] in DISCOVERY_FORBIDDEN_VIEWS)

    # Full field metadata projection for V0..V5 so verify.py --public can run offline NB-L3-EXT01-01
    v0_v5_field_audit_snapshot = {
        k: {
            "view": field_reg[k]["view"],
            "semantic_layer": field_reg[k]["semantic_layer"],
            "learning_permission": field_reg[k]["learning_permission"],
            "source_table": field_reg[k]["source_table"],
        }
        for k in v0_v5_fields
    }

    daily_ma60_cls = str(anti["structural_warmup_limits"]["daily_ma60"]["classification"])
    r21_actual = {k: int(r21_ev["r21_actual"][k]) for k in R21_EXPECTED_BASELINE}

    scope_obj = {
        "schema_version": "D13_L_SCOPE_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "version_tag": VERSION_TAG,
        "phase": PHASE,
        "executor": EXECUTOR,
        "compute_tier": COMPUTE_TIER,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_commit": UPSTREAM_CORE_COMMIT,
        "work_directory": WORK_DIR_REL,
        "governance_locks": GOVERNANCE_LOCKS,
        "new_private_parquet_tables": list(L_PARQUET_FILENAMES_5),
        "required_contracts": list(REQUIRED_CONTRACTS_6),
        "required_evidence": list(REQUIRED_EVIDENCE_16),
        "code_budget_caps": {
            "max_new_python_physical_lines": MAX_NEW_PYTHON_PHYSICAL_LINES,
            "max_contract_routing_prod_sloc_ratio": MAX_ROUTING_PROD_SLOC_RATIO,
        },
        "universe": {
            "symbols_all_10": list(D10_SYMBOLS),
            "mature_8": list(D10_MATURE_8),
            "short_history": list(D10_SHORT_HISTORY),
            "not_listed_pre20": list(D10_NOT_LISTED_PRE20),
            "years_4": list(PRE20_YEARS_4),
            "decision_bars": EXPECTED_DECISION_BARS,
            "observed_bars": EXPECTED_OBSERVED_BARS,
            "segments": EXPECTED_SEGMENTS,
            "event_records": EXPECTED_EVENT_RECORDS,
            "legacy_s_opportunities_ref": EXPECTED_LEGACY_S_OPPORTUNITIES,
            "max_close_ts": EXPECTED_MAX_CLOSE_TS,
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
        },
    }

    upstream_binding_obj = {
        "schema_version": "D13_L_UPSTREAM_BINDING_V1",
        "work_order_id": WORK_ORDER_ID,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_commit": UPSTREAM_CORE_COMMIT,
        "upstream_ext_dir": UPSTREAM_EXT_REL,
        "upstream_core_dir": UPSTREAM_CORE_REL,
        "verified_sha256_anchors": {
            "EXT_PROTOCOL_HASH": EXT_PROTOCOL_HASH,
            "EXT_ARTIFACT_MANIFEST_SHA256": EXT_ARTIFACT_MANIFEST_SHA256,
            "EXT_DELIVERY_SHA256": EXT_DELIVERY_SHA256,
            "EXT_REVIEW_ZIP_SHA256": EXT_REVIEW_ZIP_SHA256,
            "EXT_PRIOR_SEAL_SHA256": EXT_PRIOR_SEAL_SHA256,
            "EXT_DISCOVERY_INTERFACE_V2_SHA256": EXT_DISCOVERY_INTERFACE_V2_SHA256,
            "EXT_FOUNDATION_REGISTRY_SHA256": EXT_FOUNDATION_REGISTRY_SHA256,
            "CORE_PROTOCOL_HASH": CORE_PROTOCOL_HASH,
            "CORE_MANIFEST_SHA256": CORE_MANIFEST_SHA256,
            "CORE_INTERFACE_V1_SHA256": CORE_INTERFACE_V1_SHA256,
            "INVENTORY_PROTOCOL_HASH": INVENTORY_PROTOCOL_HASH,
            "STATIC_COST_D10_SHA256": STATIC_COST_D10_SHA256,
            "LEDGER_SHA256": EXPECTED_MAIN_LEDGER_SHA256,
        },
        "ledger_baseline": {
            "lines": EXPECTED_MAIN_LEDGER_LINES,
            "bytes": EXPECTED_MAIN_LEDGER_BYTES,
            "sha256": EXPECTED_MAIN_LEDGER_SHA256,
            "research_audit_records": EXPECTED_RESEARCH_AUDIT_RECORDS,
        },
        "upstream_core_parquet_16": UPSTREAM_CORE_PARQUET_16,
        "upstream_ext_parquet_5": UPSTREAM_EXT_PARQUET_5,
        "nb_l3_ext01_frozen_assertions": {
            "semantic_layers_enum_4": list(SEMANTIC_LAYERS_ENUM_4),
            "p2_forbidden_sequential_fields": list(di_v2["p2_forbidden_sequential_fields"]),
            "daily_ma60_classification": daily_ma60_cls,
            "expected_daily_ma60_classification": EXPECTED_DAILY_MA60_CLASSIFICATION,
            "r21_expected_baseline": R21_EXPECTED_BASELINE,
            "r21_upstream_actual": r21_actual,
            "v0_v5_total_fields": len(v0_v5_fields),
            "v6_v7_total_fields": len(v6_v7_fields),
            "v8_total_fields": len(v8_fields),
            "total_registered_fields": len(field_reg),
        },
    }

    prereg_obj = {
        "schema_version": "D13_L_PREREGISTRATION_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "stage_b_hard_gate_l13": {
            "min_complete_independent_waves_main": MIN_INDEPENDENT_WAVES,
            "min_mature_symbol_coverage": MIN_MATURE_SYMBOL_SUPPORT,
            "min_year_coverage": MIN_YEAR_SUPPORT,
            "min_horizons_with_estimable_power_and_neff_100": 2,
            "halt_verdict_if_failed": "STAGE_B_POWER_HOLD",
            "stage_c_budget_if_failed": 0,
        },
        "time_split_purging": {
            "train_years": [2016, 2017],
            "dev_oos_1_year": 2018,
            "dev_oos_2_year": 2019,
            "y2018_start_ts": Y2018_START_TS,
            "y2019_start_ts": Y2019_START_TS,
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "purge_rule": "t_maturity < next_split_start_ts",
        },
        "model_families_locked": {
            "backend": "scikit-learn 1.9.1",
            "lightgbm_forbidden": True,
            "hyperparameter_grid_search_forbidden": True,
            "M_LIN": "StandardScaler + LogisticRegression(C=1.0, max_iter=300, random_state=20200101)",
            "M_TREE": "HistGradientBoostingClassifier(max_depth=3, max_iter=100, min_samples_leaf=50, random_state=20200101)",
        },
        "ablation_protocol_l08": {
            "models_8": ["P0", "P1", "P2a", "P2b", "P3", "P3_SHUFFLED_HISTORY", "P4", "P5"],
            "shuffle_seeds_5": list(SHUFFLE_SEEDS_5),
            "min_temporal_gain_over_max_p2a_p2b": MIN_TEMPORAL_ORDER_GAIN,
            "min_temporal_gain_over_p3_shuffled": MIN_TEMPORAL_ORDER_GAIN,
            "bh_fdr_q_max": BH_FDR_Q_MAX,
            "min_delta_auc_interest": MIN_DELTA_AUC_INTEREST,
            "min_independent_waves": MIN_INDEPENDENT_WAVES,
            "min_mature_symbols_support": MIN_MATURE_SYMBOL_SUPPORT,
            "min_mature_symbols_formal_same_sign": MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN,
            "min_years_support": MIN_YEAR_SUPPORT,
        },
        "f07_causal_entry_timing_l12": {
            "causal_trigger_only": True,
            "posthoc_wave_filtering_forbidden": True,
            "k_sl_grid": list(F07_K_SL_GRID),
            "mk_ratio_grid": list(F07_MK_RATIO_GRID),
            "t_max_grid": list(F07_TMAX_GRID),
            "same_bar_dual_touch_rule": F07_CONSERVATIVE_DUAL_TOUCH_RULE,
            "cost_levels_reported": ["gross", "1t", "2t"],
            "miss_rate_and_opp_adj_required": True,
        },
        "plateau_stability_l11": {
            "zero_refit_projection_required": True,
            "refit_across_grid_forbidden": True,
            "max_top_candidates_per_family": 3,
            "atr_scales": list(ATR_SCALES_2),
            "dc_thresholds_atr": list(WAVE_THETA_GRID_3),
            "horizons": list(HORIZONS_3),
            "grid_cells_total": len(ATR_SCALES_2) * len(WAVE_THETA_GRID_3) * len(HORIZONS_3),
            "min_plateau_pass_rate": 0.60,
        },
    }

    wave_def_obj = {
        "schema_version": "D13_L_PRICE_WAVE_DEFINITION_V1",
        "pure_price_only": True,
        "ma_s_topology_me_age4_forbidden": True,
        "same_contract_contiguous_segment_only": True,
        "cross_contract_or_gap_splicing_forbidden": True,
        "l_price_a_posthoc_waves": {
            "role": "POSTHOC_CENSUS_AND_ANATOMY_ONLY",
            "live_prediction_target_allowed": False,
            "price_input": "close_only",
            "main_atr_scale": "atr60_raw",
            "main_theta_atr": 1.0,
            "plateau_atr_scales": list(ATR_SCALES_2),
            "plateau_theta_grid": list(WAVE_THETA_GRID_3),
            "extreme_atr_freezing": "causal ATR at candidate extreme bar p*",
            "right_censoring_rule": "unconfirmed tail at segment end / gap / PRE20 cutoff -> RIGHT_CENSORED",
            "wave_classes": ["SUSTAINED_TREND", "FAILED_LAUNCH", "CHOP_RANGE", "RIGHT_CENSORED"],
            "census_classes_8": list(CENSUS_CLASSES_8),
        },
        "l_price_b_causal_forward_targets": {
            "role": "SOLE_LEGAL_LIVE_PREDICTION_TARGET",
            "horizons": list(HORIZONS_3),
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "boundary_crossing_label": "RIGHT_CENSORED",
            "missing_atr_label": "UNKNOWN_MISSING_ATR",
            "tasks": {
                "TASK_CONT_H{H}": "fwd_net_atr_h{H} >= 1.0 AND fwd_mae_atr_h{H} < 1.0",
                "TASK_DIR_H{H}": "fwd_net_atr_h{H} > 0 AND (fwd_net_atr_h{H} - cost_2t_atr60) > 0",
                "TASK_EXHAUST_H{H}": "on causally-advancing bars: fwd_net_atr_h{H} <= -0.5 OR fwd_mae_atr_h{H} >= 1.5",
            },
        },
        "dual_view_isolation_l06_l07": {
            "posthoc_table": "lifecycle_annotation.parquet",
            "posthoc_view_tag": "AUDIT_AND_POSTHOC_ONLY",
            "posthoc_prediction_input_allowed": False,
            "causal_table": "causal_state_snapshot.parquet",
            "causal_mandatory_meta_9": list(CAUSAL_SNAPSHOT_META_9),
            "prefix_invariance_required": True,
        },
    }

    allowlist_obj = {
        "schema_version": "D13_L_CAUSAL_FEATURE_ALLOWLIST_V1",
        "unregistered_field_policy": "REJECT",
        "default_autonomous_views": list(DISCOVERY_DEFAULT_VIEWS_V0_V5),
        "explicit_reference_views": list(DISCOVERY_EXPLICIT_REF_VIEWS),
        "permanent_forbidden_views": list(DISCOVERY_FORBIDDEN_VIEWS),
        "v0_v5_allowed_fields": v0_v5_fields,
        "v0_v5_field_audit_snapshot": v0_v5_field_audit_snapshot,
        "v6_v7_explicit_reference_fields": v6_v7_fields,
        "v8_forbidden_audit_fields": v8_fields,
        "posthoc_forbidden_fields": sorted(POSTHOC_ONLY_COLUMNS),
        "p2_forbidden_sequential_fields": list(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6),
        "causal_derived_allowed_fields": _derived_causal_feature_names(),
        "on_demand_operators": {
            "L03_B_n_t": {
                "formula": "B_n(t) = D_n(t) - D_n(t-1)",
                "min_streak_valid": "n + 2",
                "streak_eq_n_plus_1_status": "UNKNOWN_INSUFFICIENT_WARMUP",
                "periods_11": list(MA_PERIODS_11),
            },
            "R28_arbitrary_ma_pairs": {
                "formula_gap": "s*(MA_a - MA_b)/ATR60_raw",
                "formula_opening_raw": "s*Delta(MA_a - MA_b)/ATR60_raw",
                "non_adjacent_pairs": [list(p) for p in R28_NON_ADJACENT_PAIRS],
            },
        },
    }

    search_budget_obj = {
        "schema_version": "D13_L_SEARCH_BUDGET_V1",
        "work_order_id": WORK_ORDER_ID,
        "shared_discovery_budget_pool": SHARED_DISCOVERY_BUDGET_POOL,
        "batch_1_total_cap": STAGE_C_BATCH1_CAP,
        "reserved_budget_remaining": STAGE_C_RESERVED_BUDGET,
        "family_caps": dict(FAMILY_BUDGET_CAPS),
        "sum_of_family_caps": sum(FAMILY_BUDGET_CAPS.values()),
        "accounting_unit": "(family x target x channel_combo x fixed_model_family)",
        "hyperparameter_grid_escape_forbidden": True,
        "retain_all_failed_candidates": True,
        "event_lag_buckets_5": [
            {"bucket_id": bid, "min_lag": lo, "max_lag": hi} for bid, lo, hi in EVENT_LAG_BUCKETS_5
        ],
        "same_bar_order_rule": "UNRESOLVED",
    }

    cross_tf_obj = {
        "schema_version": "D13_L_CROSS_TF_DECISION_GATE_V1",
        "work_order_id": WORK_ORDER_ID,
        **L09_CROSS_TF_GATE,
    }

    outputs = {
        "SCOPE.json": scope_obj,
        "contract/UPSTREAM_BINDING.json": upstream_binding_obj,
        "contract/PREREGISTRATION.json": prereg_obj,
        "contract/PRICE_WAVE_DEFINITION.json": wave_def_obj,
        "contract/CAUSAL_FEATURE_ALLOWLIST.json": allowlist_obj,
        "contract/SEARCH_BUDGET.json": search_budget_obj,
        "contract/CROSS_TF_DECISION_GATE.json": cross_tf_obj,
    }
    written: Dict[str, Dict[str, Any]] = {}
    for rel, obj in outputs.items():
        nbytes, digest = write_pretty_json(card_root / rel, obj)
        written[rel] = {"bytes": nbytes, "sha256": digest}
    return {"written": written, "contracts": outputs}
