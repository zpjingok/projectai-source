"""Deterministic generator for the 7 frozen contract JSON files and SCOPE.json (D13-FSM-EXT-BLIND-01 V1.1).

Pure Python 3.9+ standard library only. Enforces:
- L02: FOUNDATION_REGISTRY.json has strictly 4 semantic_layers and <= 20 (exact 17) top-level fields/module;
  DISCOVERY_INTERFACE_V2.json is the 7th contract with V0..V8 field-level routing & default-deny policy.
- L03: Acceleration events & same-direction accel phase registered as DERIVED_ON_DEMAND with streak >= n+2 lock.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .binding import (
    ARCHITECTURE,
    AUTHORIZED_ADJACENT_PAIRS_10,
    COMPUTE_TIER,
    CORE_MODULES_7,
    DEDUCTION_HORIZONS_3,
    DISCOVERY_DEFAULT_AUTONOMOUS_VIEWS_6,
    DISCOVERY_VIEWS_V2_9,
    DOWNSTREAM_LOCKS,
    EXPECTED_BRANCH,
    EXPECTED_CZCE_SA_BARS,
    EXPECTED_DCE_LH_BARS,
    EXPECTED_DECISION_BARS,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    EXPECTED_MATURE_8_BARS,
    EXPECTED_MAX_CLOSE_TS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_PARENT_COMMIT,
    EXPECTED_RESEARCH_AUDIT_RECORDS,
    EXPECTED_SEGMENTS,
    EXPECTED_SLOTS_NULL_TS,
    EXPECTED_SLOTS_TOTAL,
    EXPECTED_UPSTREAM_EVENTS,
    EXPECTED_VALID_COST_BARS,
    FAN_LAYERS_5,
    HARD_QUOTAS,
    HTF_DAILY_ATR_PERIOD,
    HTF_DAILY_MA_PERIODS_4,
    MA_PERIODS_11,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS,
    PRE20_CUTOFF_SHANGHAI_SEC,
    PRICE_PATH_EXT_HORIZONS_4,
    PRICE_PATH_LEGACY_HORIZONS_6,
    R21_EXPECTED_COUNTS,
    RESERVED_OPTIONAL_CHANNELS_5,
    SEMANTIC_LAYERS_4,
    STATIC_COST_TABLE_SHA256,
    STATUS,
    TRANSITION_ORIGINS_4,
    UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256,
    UPSTREAM_CORE_MANIFEST_SHA256,
    UPSTREAM_CORE_PRIOR_SEAL_SHA256,
    UPSTREAM_CORE_PROTOCOL_HASH,
    UPSTREAM_CORE_REL,
    UPSTREAM_INVENTORY_PROTOCOL_HASH,
    UPSTREAM_PARQUET_BINDINGS_16,
    VERSION,
    VOL_REFERENCE_WINDOWS_2,
    WORK_DIR_REL,
    WORK_ORDER_ID,
)
from .canonical import canonical_sha256, sha256_file, write_pretty_json
from .fluid_micro_derived import fluid_micro_table_col_specs
from .htf_daily_alignment import htf_daily_table_col_specs
from .ma_deduction_projection import deduction_table_col_specs
from .price_path_extended import price_path_ext_table_col_specs
from .unified_event_stream_ext import unified_event_table_col_specs

_UPSTREAM_CORE_IMPL_HASHES: Dict[str, str] = {
    "CORE.MA_KINEMATICS": "315d36d6bb39b5587c2b3f922762f27f26ca125ff047b116da1672d02ffaddf9",
    "CORE.MA_CONTRIBUTION": "151b1e2d2cc3df4a71fd0011500e30094954917168602637885931cbe01f19e1",
    "CORE.MA_RELATION": "6df9ec922b7321884cca300ecda6a5567250bee3a260edebe0524f44ab70e9a9",
    "CORE.TEMPORAL_EVENTS": "7930c64e6244f799b08668c1b098d978f3a5b87f9c3ab08ab54eaa19594a77af",
    "CORE.PRICE_PATH_MINIMAL": "f992eb29fbe5a4c3d83aafe725e99b6a632066e2214674042d3ba8b344639b50",
    "CORE.FAN_STRUCTURE": "0a791057eb8e9cc7fb51e46a38fbb300558c0853a8ddaf75e6c3b6e6cbf27100",
    "CORE.MARKET_ACTIVITY": "f7ea7c87f30f2b504e2344b0b0f1ae7d08b4659b1b9778b25c603af8344a2c87",
}

_IDENTITY_COLS = frozenset(
    {"bar_id", "symbol", "symbol_group", "contract_id", "segment_id", "bar_idx_in_segment", "close_ts", "available_at", "decision_at", "year"}
)


def _mod_rec(
    *,
    module_id: str,
    version: str,
    status: str,
    semantic_layer: str,
    source_commit: str,
    definition_obj: Any,
    implementation_sha256: str,
    schema_obj: Any,
    table_sha256: Optional[str],
    dependencies: List[str],
    primary_key: List[str],
    foreign_key: List[str],
    availability_rule: str,
    parameter_ref: str,
    flags: Dict[str, Any],
    supersedes: Optional[str] = None,
    superseded_by: Optional[str] = None,
) -> Dict[str, Any]:
    rec = {
        "module_id": module_id,
        "version": version,
        "status": status,
        "semantic_layer": semantic_layer,
        "source_commit": source_commit,
        "definition_sha256": canonical_sha256(definition_obj),
        "implementation_sha256": implementation_sha256,
        "schema_sha256": canonical_sha256(schema_obj),
        "table_sha256": table_sha256,
        "dependencies": dependencies,
        "primary_key": primary_key,
        "foreign_key": foreign_key,
        "availability_rule": availability_rule,
        "parameter_ref": parameter_ref,
        "flags": flags,
        "supersedes": supersedes,
        "superseded_by": superseded_by,
    }
    assert len(rec) == 17 and semantic_layer in SEMANTIC_LAYERS_4
    return rec


def build_upstream_binding_doc() -> Dict[str, Any]:
    return {
        "schema_version": "D13_FSM_EXT_UPSTREAM_BINDING_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_dir": UPSTREAM_CORE_REL,
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
        "upstream_core_manifest_sha256": UPSTREAM_CORE_MANIFEST_SHA256,
        "upstream_core_discovery_interface_sha256": UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256,
        "upstream_core_prior_seal_sha256": UPSTREAM_CORE_PRIOR_SEAL_SHA256,
        "static_cost_table_sha256": STATIC_COST_TABLE_SHA256,
        "upstream_parquet_bindings_16": UPSTREAM_PARQUET_BINDINGS_16,
        "frozen_cardinalities": {
            "pre20_decision_bars": EXPECTED_DECISION_BARS,
            "observed_and_warmup_bars": EXPECTED_OBSERVED_BARS,
            "contract_segments": EXPECTED_SEGMENTS,
            "mature_8_bars": EXPECTED_MATURE_8_BARS,
            "czce_sa_bars": EXPECTED_CZCE_SA_BARS,
            "dce_lh_bars": EXPECTED_DCE_LH_BARS,
            "expected_slots": EXPECTED_SLOTS_TOTAL,
            "expected_slots_null_ts": EXPECTED_SLOTS_NULL_TS,
            "upstream_events": EXPECTED_UPSTREAM_EVENTS,
            "max_close_ts": EXPECTED_MAX_CLOSE_TS,
            "cutoff_exclusive_ts": PRE20_CUTOFF_SHANGHAI_SEC,
            "valid_cost_reconciliation_bars": EXPECTED_VALID_COST_BARS,
        },
        "r21_daily_conservation_anchors": R21_EXPECTED_COUNTS,
    }


def build_clock_and_alignment_doc() -> Dict[str, Any]:
    return {
        "schema_version": "D13_FSM_EXT_CLOCK_AND_ALIGNMENT_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "primary_key_bars": ["symbol", "contract_id", "bar_idx_in_segment"],
        "alignment_check_columns": ["bar_id", "segment_id", "close_ts", "available_at", "decision_at"],
        "pre20_cutoff_rule": "strict close_ts < 1577836800 (2020-01-01 00:00:00 Asia/Shanghai)",
        "event_four_clock_inequality": "event_time <= observed_at <= confirmed_at <= available_at",
        "event_asof_query": "confirmed_at <= tau AND available_at <= tau",
        "same_bar_order": "UNRESOLVED",
        "same_bar_order_rule": "event_seq_id is serialization-only; never interpreted as true intra-bar order without finer-timeframe proof",
        "htf_daily_alignment": {
            "aggregation_key": ["symbol", "contract_id", "segment_id", "trading_date"],
            "trading_date_source": "time_block_skeleton.trading_date",
            "calendar_day_grouping_forbidden": True,
            "causal_confirmation_rule": "closed_trading_date < current_trading_date; confirmed on first valid completed 30m bar of next trading day",
            "rollover_day_policy": "95 cross-segment trading days isolated as UNKNOWN_ROLLOVER_DAY; zero price splicing",
            "completeness_isolation_codes": [
                "NO_NIGHT_BARS_RECORDED_SCHEDULE_OR_ILLIQUID",
                "FIRST_LISTED_OR_YEAR_START_NO_NIGHT",
            ],
            "scheduled_closure_valid_code": "POST_HOLIDAY_NO_NIGHT_SESSION",
        },
        "d75_session_clock_metadata": {
            "fields": [
                "is_night_session",
                "bars_since_session_open",
                "bars_since_trading_day_open",
                "is_session_open_bar",
                "session_clock_status",
            ],
            "learning_permission": "CLOCK_METADATA_ONLY",
            "view_v2": "V8_AUDIT_ONLY",
            "partial_start_status": "PARTIAL_SESSION_START",
        },
    }


def build_parameter_registry_doc() -> Dict[str, Any]:
    return {
        "schema_version": "D13_FSM_EXT_PARAMETER_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "parameters": {
            "ma_periods_11": {"values": list(MA_PERIODS_11), "version": "CORE_V1", "equal_rights": True, "fixed_roles_forbidden": True},
            "authorized_adjacent_pairs_10": {
                "values": [list(p) for p in AUTHORIZED_ADJACENT_PAIRS_10],
                "version": "CORE_V1",
                "physical_materialization_only": True,
                "arbitrary_pair_on_demand_supported": True,
                "forbid_55_pair_materialization": True,
            },
            "opening_velocity_scale_conversion": {
                "core_formula": "O_CORE_{a,b} = s * a * Delta(MA_a - MA_b) / ATR60_raw",
                "ext_formula": "O_raw_{a,b} = s * Delta(MA_a - MA_b) / ATR60_raw",
                "exact_relation": "O_CORE_{a,b} = a * O_raw_{a,b}",
            },
            "fan_layers_5": {
                "values": {k: list(v) for k, v in FAN_LAYERS_5},
                "semantic_layer": "REFERENCE_AGGREGATION",
                "exclusive_grouping": False,
                "raw_11_ma_access": True,
            },
            "deduction_horizons_3": {"values": list(DEDUCTION_HORIZONS_3), "version": "EXT_V1", "arbitrary_horizon_on_demand": True},
            "vol_reference_windows_2": {"values": list(VOL_REFERENCE_WINDOWS_2), "version": "EXT_V1", "exclusive_market_scale": False},
            "price_path_legacy_horizons_6": {"values": list(PRICE_PATH_LEGACY_HORIZONS_6), "version": "CORE_V1"},
            "price_path_ext_horizons_4": {"values": list(PRICE_PATH_EXT_HORIZONS_4), "version": "EXT_V1"},
            "htf_daily_ma_periods_4": {"values": list(HTF_DAILY_MA_PERIODS_4), "version": "EXT_V1", "all_11_on_demand": True},
            "htf_daily_atr_period": {"value": HTF_DAILY_ATR_PERIOD, "version": "EXT_V1", "isolated_from_30m_atr60": True},
            "acceleration_streak_lock_l03": {
                "d_n_min_streak": "n + 1",
                "b_n_min_streak": "n + 2",
                "materialization": "DERIVED_ON_DEMAND",
            },
        },
    }


def build_discovery_budget_doc() -> Dict[str, Any]:
    return {
        "schema_version": "D13_FSM_EXT_DISCOVERY_BUDGET_AND_MDE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "APPLIES_TO": "FUTURE_DISCOVERY_AND_VALIDATION",
        "APPLIES_TO_FOUNDATION_RETENTION": False,
        "MINIMUM_EFFECT_OF_INTEREST": "LOCKED",
        "ACTUAL_STATISTICAL_MDE": "NOT_YET_ESTIMATED",
        "POWER_CALIBRATION": "REQUIRED_AT_APPLICABLE_STAGE",
        "cpu_event_relay_discovery": {
            "preregistered_lag_bins": [[0, 0], [1, 3], [4, 8], [9, 20], [21, 60]],
            "SUPPORT_MIN": 100,
            "MATURE_SYMBOL_SUPPORT_MIN": "5/8",
            "YEAR_SUPPORT_MIN": "3/4",
            "unordered_cooccurrence_control_required": True,
            "independent_support_basis": "mother_wave_subopportunity_frozen_dedup",
        },
        "search_budget": {
            "M_DISC_MAX": 2000,
            "DISCOVERY_BH_FDR_Q_MAX": 0.05,
            "K_FORMAL_MAX_PER_BATCH": 10,
            "FORMAL_FWER_METHOD": "HOLM_OR_ROMANO_WOLF",
            "all_post_outcome_revisions_counted": True,
            "adaptive_search_requires_post_selection_inference": True,
        },
        "approved_minimum_effects_of_interest": {
            "delta_auc_vs_m0_min": 0.025,
            "ordered_delta_auc_vs_p2_min": 0.010,
            "ordered_delta_er_vs_p2_min": 0.03,
            "high_score_bucket_independent_waves_min": 200,
            "same_rr_winrate_lift_pp_min": 4.0,
            "net_er_after_2t_min": 0.04,
            "net_pf_after_2t_min": 1.15,
            "same_sign_years_min": "3/4",
            "same_sign_mature_symbols_min": "6/8",
            "note_scope_separation": "AUC applies to future predictive discovery; R/winrate/PF apply to separately authorized fixed-risk action evaluation.",
        },
        "gpu_governance": {
            "GPU_EXECUTION": "LOCKED",
            "GPU_HOURS": 0,
            "ZERO_MARKET_STAGE0": "REQUIRED",
            "ZPJ_EXPLICIT_APPROVAL": "REQUIRED",
        },
        "h20_governance": {
            "ZERO_HUMAN_CHART_REVIEW": "LOCKED",
            "H20_SUPERVISED_GROUND_TRUTH": False,
        },
    }


def build_ext_table_schemas_doc() -> Dict[str, Any]:
    tables: Dict[str, Any] = {
        "ma_deduction_projection_v1": {
            "module_id": "CORE.MA_DEDUCTION_PROJECTION",
            "version": "v1",
            "primary_key": ["symbol", "contract_id", "bar_idx_in_segment"],
            "columns": [{"name": c, "dtype": dt} for c, dt in deduction_table_col_specs()],
            "historical_alias_mappings": {
                "deduct_tailwind_share": "rollout_directional_share_k{k}",
                "deduct_pinch_risk": "projected_absolute_gap_contraction_{a}_{b}_k{k}",
            },
            "on_demand_operators": {
                "gaussian_deduction_ref": {
                    "formula": "Phi(-D_{p,k}/sqrt(k))",
                    "materialization": "DERIVED_ON_DEMAND",
                    "RAW_INFORMATION_INCREMENT": 0,
                    "DETERMINISTIC_TRANSFORM": True,
                    "MODEL_COMPLEXITY_INCREMENT": "MODEL_DEPENDENT",
                    "MARKET_PROBABILITY_CALIBRATED": False,
                },
                "arbitrary_pair_gap_opening": ["gap_atr(a,b)", "opening_raw_atr(a,b)", "opening_period_scaled_atr(a,b)"],
            },
        },
        "fluid_micro_derived_v1": {
            "module_id": "CORE.FLUID_MICRO_DERIVED",
            "version": "v1",
            "primary_key": ["symbol", "contract_id", "bar_idx_in_segment"],
            "columns": [{"name": c, "dtype": dt} for c, dt in fluid_micro_table_col_specs()],
            "field_level_exceptions": {
                "fan_kendall_tau_11": {"semantic_layer": "REFERENCE_AGGREGATION", "view_v2": "V6_REFERENCE_VIEWS"},
                "is_night_session": {"learning_permission": "CLOCK_METADATA_ONLY", "view_v2": "V8_AUDIT_ONLY"},
                "bars_since_session_open": {"learning_permission": "CLOCK_METADATA_ONLY", "view_v2": "V8_AUDIT_ONLY"},
                "bars_since_trading_day_open": {"learning_permission": "CLOCK_METADATA_ONLY", "view_v2": "V8_AUDIT_ONLY"},
                "is_session_open_bar": {"learning_permission": "CLOCK_METADATA_ONLY", "view_v2": "V8_AUDIT_ONLY"},
                "session_clock_status": {"learning_permission": "CLOCK_METADATA_ONLY", "view_v2": "V8_AUDIT_ONLY"},
            },
            "on_demand_operators": {
                "kendall(ma_set, direction)": "arbitrary subset S <= P",
                "rolling_dispersion(x, W)": "full-window population std, DERIVED_ON_DEMAND only",
            },
        },
        "price_path_extended_v1": {
            "module_id": "CORE.PRICE_PATH_EXTENDED",
            "version": "v1",
            "primary_key": ["symbol", "contract_id", "bar_idx_in_segment"],
            "zero_ma_dependency": True,
            "columns": [{"name": c, "dtype": dt} for c, dt in price_path_ext_table_col_specs()],
        },
        "htf_daily_alignment_v1": {
            "module_id": "CORE.HTF_DAILY_ALIGNMENT",
            "version": "v1",
            "primary_key": ["symbol", "contract_id", "bar_idx_in_segment"],
            "columns": [{"name": c, "dtype": dt} for c, dt in htf_daily_table_col_specs()],
            "field_level_exceptions": {
                f"htf_alignment_L{j}": {"semantic_layer": "REFERENCE_AGGREGATION", "view_v2": "V6_REFERENCE_VIEWS"}
                for j in range(5)
            },
            "on_demand_operators": {
                "htf_ma_acceleration(period)": "DERIVED_ON_DEMAND for all 11 periods in P; not materialized",
                "alignment(source_tf, source_ma_set, target_tf, target_ma_set)": "arbitrary legal MA sets",
            },
        },
        "unified_event_stream_ext_v1": {
            "module_id": "CORE.UNIFIED_EVENT_STREAM_EXT",
            "version": "v1",
            "primary_key": ["event_uid"],
            "foreign_key": ["symbol", "contract_id", "bar_idx_in_segment"],
            "columns": [{"name": c, "dtype": dt} for c, dt in unified_event_table_col_specs()],
            "on_demand_operators": {
                "ACCELERATION_SIGN_CHANGE": {
                    "materialization": "DERIVED_ON_DEMAND",
                    "streak_lock": "streak >= n + 2 for B_n(t); streak == n + 1 yields UNKNOWN_INSUFFICIENT_WARMUP",
                    "forbid_table5_materialization": True,
                },
                "rebuild_anchor_window": ["FIXED_CAUSAL_K", "RUNNING_TROUGH_ASOF", "EXPLICIT_CAUSAL_WINDOW"],
                "compute_p2_unordered_v2": "whole-bar joint permutation with sequential-leak field rejection",
            },
        },
    }
    return {
        "schema_version": "D13_FSM_EXT_TABLE_SCHEMAS_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "physical_table_count": 5,
        "tables": tables,
    }


def build_discovery_interface_v2_doc() -> Dict[str, Any]:
    """Build 7th contract: DISCOVERY_INTERFACE_V2.json with V0..V8 field-level routing (L02 & V1.1 §2)."""
    freg: Dict[str, Dict[str, Any]] = {}

    def _add(name: str, view: str, source_table: str, physical_col: str, *, semantic_layer: str = "FOUNDATION_PRIMITIVE", perm: str = "ALLOWED", anchor_dep: Optional[str] = None) -> None:
        freg[name] = {
            "view": view,
            "source_table": source_table,
            "physical_column": physical_col,
            "semantic_layer": semantic_layer,
            "learning_permission": perm,
            "anchor_dependency": anchor_dep,
        }

    # V0_RAW_OHLC: lossless OHLC + CORE.PRICE_PATH_MINIMAL + CORE.PRICE_PATH_EXTENDED + bar geometry/gap
    for col in ("open_int", "high_int", "low_int", "close_int"):
        _add(col, "V0_RAW_OHLC", "core_tables/bar_index.parquet", col)
    for col in ("signed_close_increment", "range_atr", "impulse_duration"):
        _add(col, "V0_RAW_OHLC", "core_tables/continuous_features.parquet", col)
    for w in PRICE_PATH_LEGACY_HORIZONS_6:
        for k in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
            _add(f"{k}_w{w}", "V0_RAW_OHLC", "core_tables/continuous_features.parquet", f"{k}_w{w}")
    for w in PRICE_PATH_EXT_HORIZONS_4:
        for k in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
            _add(f"{k}_w{w}", "V0_RAW_OHLC", "ext_tables/price_path_extended_v1.parquet", f"{k}_w{w}")
    for col in ("gap_open_atr", "bar_body_atr", "bar_body_to_range", "bar_close_pos_clv", "bar_upper_wick_ratio", "bar_lower_wick_ratio", "bar_geometry_status"):
        _add(col, "V0_RAW_OHLC", "ext_tables/fluid_micro_derived_v1.parquet", col)

    # V1_MA_KINEMATICS: 11-MA positions, velocity, acceleration, sign states, daily MA directions/slopes
    for p in MA_PERIODS_11:
        for col in (f"slope_raw_{p}", f"vel_p30_{p}", f"accel_raw_{p}", f"accel_scaled_{p}"):
            _add(col, "V1_MA_KINEMATICS", "core_tables/continuous_features.parquet", col)
        _add(f"kin_state_{p}", "V1_MA_KINEMATICS", "core_tables/discrete_states.parquet", f"kin_state_{p}")
        for col in (f"dist_close_ma{p}_atr60", f"dist_extreme_ma{p}_atr60", f"dist_adverse_ma{p}_atr60"):
            _add(col, "V1_MA_KINEMATICS", "ext_tables/fluid_micro_derived_v1.parquet", col)
    for p in HTF_DAILY_MA_PERIODS_4:
        _add(f"daily_ma{p}_direction", "V1_MA_KINEMATICS", "ext_tables/htf_daily_alignment_v1.parquet", f"daily_ma{p}_direction")
        _add(f"daily_ma{p}_slope_atr14", "V1_MA_KINEMATICS", "ext_tables/htf_daily_alignment_v1.parquet", f"daily_ma{p}_slope_atr14")
        _add(f"daily_ma{p}_ready", "V1_MA_KINEMATICS", "ext_tables/htf_daily_alignment_v1.parquet", f"daily_ma{p}_ready")
        _add(f"daily_ma{p}_slope_ready", "V1_MA_KINEMATICS", "ext_tables/htf_daily_alignment_v1.parquet", f"daily_ma{p}_slope_ready")

    # V2_MA_CONTRIBUTION: 1-bar active/rolloff primitives + known deduction rollout thresholds
    for p in MA_PERIODS_11:
        for col in (f"act1_{p}", f"rol1_{p}", f"tot1_{p}"):
            _add(col, "V2_MA_CONTRIBUTION", "core_tables/continuous_features.parquet", col)
        _add(f"contrib_state_{p}", "V2_MA_CONTRIBUTION", "core_tables/discrete_states.parquet", f"contrib_state_{p}")
        for k in DEDUCTION_HORIZONS_3:
            _add(f"deduct_threshold_atr60_ma{p}_k{k}", "V2_MA_CONTRIBUTION", "ext_tables/ma_deduction_projection_v1.parquet", f"deduct_threshold_atr60_ma{p}_k{k}")
            _add(f"deduct_status_ma{p}_k{k}", "V2_MA_CONTRIBUTION", "ext_tables/ma_deduction_projection_v1.parquet", f"deduct_status_ma{p}_k{k}")
    for k in DEDUCTION_HORIZONS_3:
        for col in (f"rollout_directional_share_k{k}", f"rollout_eligible_count_k{k}", f"rollout_directional_count_k{k}", f"rollout_equal_count_k{k}"):
            _add(col, "V2_MA_CONTRIBUTION", "ext_tables/ma_deduction_projection_v1.parquet", col)

    # V3_ATOMIC_RELATIONS: 10 adjacent pairs gap, opening, relation states, flat-price contractions
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        _add(f"gap_{a}_{b}", "V3_ATOMIC_RELATIONS", "core_tables/continuous_features.parquet", f"gap_{a}_{b}")
        _add(f"openv_{a}_{b}", "V3_ATOMIC_RELATIONS", "core_tables/continuous_features.parquet", f"openv_{a}_{b}")
        _add(f"rel_state_{a}_{b}", "V3_ATOMIC_RELATIONS", "core_tables/discrete_states.parquet", f"rel_state_{a}_{b}")
        _add(f"prev_nz_side_{a}_{b}", "V3_ATOMIC_RELATIONS", "core_tables/discrete_states.parquet", f"prev_nz_side_{a}_{b}")
        _add(f"touch_dur_{a}_{b}", "V3_ATOMIC_RELATIONS", "core_tables/discrete_states.parquet", f"touch_dur_{a}_{b}")
        for k in DEDUCTION_HORIZONS_3:
            _add(f"projected_absolute_gap_contraction_{a}_{b}_k{k}", "V3_ATOMIC_RELATIONS", "ext_tables/ma_deduction_projection_v1.parquet", f"projected_absolute_gap_contraction_{a}_{b}_k{k}")
            _add(f"projected_cross_state_{a}_{b}_k{k}", "V3_ATOMIC_RELATIONS", "ext_tables/ma_deduction_projection_v1.parquet", f"projected_cross_state_{a}_{b}_k{k}")

    # V4_ATOMIC_EVENTS: unified event stream atomic primitives
    for col in ("event_type", "subject_type", "subject_id", "direction_s", "transition_origin", "timeframe", "payload", "unknown_reason"):
        _add(f"event_{col}", "V4_ATOMIC_EVENTS", "ext_tables/unified_event_stream_ext_v1.parquet", col)

    # V5_MARKET_PRIMITIVES: objective volatility, TR, ATR14/60, tick granularity, HTF daily ATR14
    for col in ("r_ticks", "tr_raw", "atr14_raw", "atr60_raw"):
        _add(col, "V5_MARKET_PRIMITIVES", "pre20_snapshot/me_raw_metrics.parquet", col)
    for col in ("nu_fric_atr60", "vol_ratio_14_60", "atr60_pct_rank_w240", "atr60_pct_rank_w600", "atr60_over_median_w600"):
        _add(col, "V5_MARKET_PRIMITIVES", "ext_tables/fluid_micro_derived_v1.parquet", col)
    _add("htf_daily_atr14_raw", "V5_MARKET_PRIMITIVES", "ext_tables/htf_daily_alignment_v1.parquet", "htf_daily_atr14_raw")
    _add("htf_daily_valid_count", "V5_MARKET_PRIMITIVES", "ext_tables/htf_daily_alignment_v1.parquet", "htf_daily_valid_count")
    _add("htf_daily_status", "V5_MARKET_PRIMITIVES", "ext_tables/htf_daily_alignment_v1.parquet", "htf_daily_status")

    # V6_REFERENCE_VIEWS: explicit opt-in reference aggregations & anchor-dependent running-trough/5-state views
    for col in ("me_local", "me_bg", "atr14_safe", "fan_layer_ready_count", "fan_ordered_pair_share"):
        _add(col, "V6_REFERENCE_VIEWS", "core_tables/continuous_features.parquet", col, semantic_layer="REFERENCE_AGGREGATION")
    for col in ("me_activity_state", "me_limit_lock_status", "me_bg_dormant", "me_local_quiet_in_active_bg", "atr14_safe_status"):
        _add(col, "V6_REFERENCE_VIEWS", "core_tables/discrete_states.parquet", col, semantic_layer="REFERENCE_AGGREGATION")
    for lname, _ in FAN_LAYERS_5:
        _add(f"fan_cov_{lname}", "V6_REFERENCE_VIEWS", "core_tables/discrete_states.parquet", f"fan_cov_{lname}", semantic_layer="REFERENCE_AGGREGATION")
        _add(f"htf_alignment_{lname}", "V6_REFERENCE_VIEWS", "ext_tables/htf_daily_alignment_v1.parquet", f"htf_alignment_{lname}", semantic_layer="REFERENCE_AGGREGATION")
        _add(f"htf_alignment_valid_count_{lname}", "V6_REFERENCE_VIEWS", "ext_tables/htf_daily_alignment_v1.parquet", f"htf_alignment_valid_count_{lname}", semantic_layer="REFERENCE_AGGREGATION")
    for col in ("fan_kendall_tau_11", "valid_ma_count", "valid_ma_mask", "valid_pair_count", "tied_pair_count", "full_11_ready"):
        _add(col, "V6_REFERENCE_VIEWS", "ext_tables/fluid_micro_derived_v1.parquet", col, semantic_layer="REFERENCE_AGGREGATION")
    for p in MA_PERIODS_11:
        for col in (f"actk_{p}", f"rolk_{p}", f"totk_{p}", f"wlen_{p}"):
            _add(col, "V6_REFERENCE_VIEWS", "core_tables/continuous_features.parquet", col, semantic_layer="ANCHOR_DEPENDENT_VIEW", anchor_dep="SEGMENT_RUNNING_TROUGH_V1")
        for col in (f"contrib_k_state_{p}", f"rwin_state_{p}", f"temp_state_{p}"):
            _add(col, "V6_REFERENCE_VIEWS", "core_tables/discrete_states.parquet", col, semantic_layer="ANCHOR_DEPENDENT_VIEW", anchor_dep="SEGMENT_RUNNING_TROUGH_OR_LIFECYCLE_V1")

    # V7_PATTERN_VIEWS: special-authorization S-specific views
    _add("me_pullback_quiet_l2_v1", "V7_PATTERN_VIEWS", "pre20_snapshot/pre20_e09_pb_quiet_ref.parquet", "me_pullback_quiet_l2_v1", semantic_layer="ANCHOR_DEPENDENT_VIEW", anchor_dep="POOL30_L2_V1")
    _add("s_propagation_topology_ref", "V7_PATTERN_VIEWS", "census_tables/opportunity_index.parquet", "primary_topology", semantic_layer="COMPOSITE_PATTERN", anchor_dep="S_SUBOPPORTUNITY_PREFIX_REBUILD_ONLY")

    # V8_AUDIT_ONLY: permanently banned from prediction inputs (identities, clocks, session metadata, post-hoc summaries)
    for col in sorted(_IDENTITY_COLS) + ["open_ts", "release_seq", "closed_trading_date", "htf_confirmed_at", "htf_available_at", "htf_source_segment_id", "event_uid", "source_event_uid", "event_seq_id", "event_time", "observed_at", "confirmed_at"]:
        _add(col, "V8_AUDIT_ONLY", "AUDIT_IDENTITY_OR_CLOCK", col, perm="AUDIT_ONLY_FORBIDDEN_IN_PREDICTION")
    for col in ("is_night_session", "bars_since_session_open", "bars_since_trading_day_open", "is_session_open_bar", "session_clock_status"):
        _add(col, "V8_AUDIT_ONLY", "ext_tables/fluid_micro_derived_v1.parquet", col, perm="CLOCK_METADATA_ONLY")
    for col in ("end_reason", "last_observed_bar_idx", "last_observed_close_ts", "n_obs_bars", "reached_age4", "age4_close_ts", "t03_age4_value"):
        _add(col, "V8_AUDIT_ONLY", "census_tables/opportunity_index.parquet", col, perm="POST_HOC_SUMMARY_FORBIDDEN_IN_PREDICTION")

    view_counts = {v: sum(1 for m in freg.values() if m["view"] == v) for v in DISCOVERY_VIEWS_V2_9}
    return {
        "schema_version": "D13_FSM_DISCOVERY_INTERFACE_V2",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "upstream_discovery_interface_v1_sha256": UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256,
        "upstream_v1_unmodified": True,
        "unregistered_field_policy": "REJECT",
        "logical_vs_physical_distinction": "EXPLICIT_PER_FIELD_PHYSICAL_COLUMN_MAPPING",
        "views": {
            "V0_RAW_OHLC": {"default_autonomous": True, "field_count": view_counts["V0_RAW_OHLC"]},
            "V1_MA_KINEMATICS": {"default_autonomous": True, "field_count": view_counts["V1_MA_KINEMATICS"]},
            "V2_MA_CONTRIBUTION": {"default_autonomous": True, "field_count": view_counts["V2_MA_CONTRIBUTION"]},
            "V3_ATOMIC_RELATIONS": {"default_autonomous": True, "field_count": view_counts["V3_ATOMIC_RELATIONS"]},
            "V4_ATOMIC_EVENTS": {"default_autonomous": True, "field_count": view_counts["V4_ATOMIC_EVENTS"]},
            "V5_MARKET_PRIMITIVES": {"default_autonomous": True, "field_count": view_counts["V5_MARKET_PRIMITIVES"]},
            "V6_REFERENCE_VIEWS": {"default_autonomous": False, "activation": "EXPLICIT_OPT_IN", "field_count": view_counts["V6_REFERENCE_VIEWS"]},
            "V7_PATTERN_VIEWS": {"default_autonomous": False, "activation": "SPECIAL_AUTHORIZATION_CAUSAL_PREFIX_ONLY", "field_count": view_counts["V7_PATTERN_VIEWS"]},
            "V8_AUDIT_ONLY": {"default_autonomous": False, "prediction_input_allowed": False, "field_count": view_counts["V8_AUDIT_ONLY"]},
        },
        "default_autonomous_views": list(DISCOVERY_DEFAULT_AUTONOMOUS_VIEWS_6),
        "x21_orthogonal_channels": {
            "VIEW_PRICE": ["V0_RAW_OHLC"],
            "VIEW_MA_CONTINUOUS": ["V1_MA_KINEMATICS", "V2_MA_CONTRIBUTION", "V3_ATOMIC_RELATIONS"],
            "VIEW_ATOMIC_EVENT": ["V4_ATOMIC_EVENTS"],
        },
        "lifecycle_never_weak_exact_definition": "Directed first-difference D_n(j) strictly > 0 across all bars from specified valid observation origin s0 through t; does NOT imply zero deceleration, absence of pullback, support role, or trend health.",
        "transition_origins_enum": list(TRANSITION_ORIGINS_4),
        "anchor_rebuild_modes": ["FIXED_CAUSAL_K", "RUNNING_TROUGH_ASOF", "EXPLICIT_CAUSAL_WINDOW"],
        "p2_forbidden_sequential_fields": sorted(P2_FORBIDDEN_SEQUENTIAL_FIELDS),
        "gaussian_transform_disclosure": {
            "RAW_INFORMATION_INCREMENT": 0,
            "DETERMINISTIC_TRANSFORM": True,
            "MODEL_COMPLEXITY_INCREMENT": "MODEL_DEPENDENT",
            "MARKET_PROBABILITY_CALIBRATED": False,
            "MATERIALIZATION": "DERIVED_ON_DEMAND",
        },
        "total_registered_fields": len(freg),
        "field_registry": freg,
    }


def build_foundation_registry_doc(
    card_root: Path,
    ext_table_meta: Dict[str, Dict[str, Any]],
    schemas_doc: Dict[str, Any],
) -> Dict[str, Any]:
    """Build immutable FOUNDATION_REGISTRY.json (12 active modules + 5 reserved channels; exact 17 fields each)."""
    pk_bar = ["symbol", "contract_id", "bar_idx_in_segment"]
    fk_bar = ["bar_index.bar_id"]
    cont_sha = str(UPSTREAM_PARQUET_BINDINGS_16["core_tables/continuous_features.parquet"]["sha256"])
    disc_sha = str(UPSTREAM_PARQUET_BINDINGS_16["core_tables/discrete_states.parquet"]["sha256"])
    ev_sha = str(UPSTREAM_PARQUET_BINDINGS_16["core_tables/temporal_events.parquet"]["sha256"])
    me_sha = str(UPSTREAM_PARQUET_BINDINGS_16["pre20_snapshot/me_raw_metrics.parquet"]["sha256"])

    modules: List[Dict[str, Any]] = [
        # 7 Frozen CORE_V1 modules
        _mod_rec(
            module_id="CORE.MA_KINEMATICS", version="v1", status="ACTIVE", semantic_layer="FOUNDATION_PRIMITIVE",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "MA_KINEMATICS_V1"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.MA_KINEMATICS"],
            schema_obj={"projection": ["slope_raw_*", "vel_p30_*", "accel_*", "kin_state_*"]},
            table_sha256=cont_sha, dependencies=["observed_bars@pre20"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; streak >= n+1 (vel), n+2 (accel)", parameter_ref="PARAMETER_REGISTRY.json#ma_periods_11",
            flags={"raw_11_ma_access": True, "requires_specific_ma_role": False, "learning_permission": "ALLOWED"},
        ),
        _mod_rec(
            module_id="CORE.MA_CONTRIBUTION", version="v1", status="ACTIVE", semantic_layer="FOUNDATION_PRIMITIVE",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "MA_CONTRIBUTION_V1"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.MA_CONTRIBUTION"],
            schema_obj={"projection": ["act1_*", "rol1_*", "tot1_*", "contrib_state_*", "actk_*", "rolk_*", "totk_*", "wlen_*"]},
            table_sha256=cont_sha, dependencies=["CORE.MA_KINEMATICS@v1"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; 1-bar primitive, k-bar anchor-dependent", parameter_ref="PARAMETER_REGISTRY.json#ma_periods_11",
            flags={"single_bar_active_dof": 1, "k_bar_anchor_dependent": True, "learning_permission": "ALLOWED"},
        ),
        _mod_rec(
            module_id="CORE.MA_RELATION", version="v1", status="ACTIVE", semantic_layer="FOUNDATION_PRIMITIVE",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "MA_RELATION_V1", "scale": "O_CORE = a * O_raw"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.MA_RELATION"],
            schema_obj={"projection": ["gap_*", "openv_*", "rel_state_*"]},
            table_sha256=cont_sha, dependencies=["observed_bars@pre20"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; 10 adjacent pairs materialized", parameter_ref="PARAMETER_REGISTRY.json#authorized_adjacent_pairs_10",
            flags={"physical_pairs": 10, "arbitrary_pair_on_demand": True, "opening_scale": "PERIOD_SCALED_BY_A"},
        ),
        _mod_rec(
            module_id="CORE.TEMPORAL_EVENTS", version="v1", status="ACTIVE", semantic_layer="ANCHOR_DEPENDENT_VIEW",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "TEMPORAL_EVENTS_V1"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.TEMPORAL_EVENTS"],
            schema_obj={"projection": ["temp_state_*", "temporal_events"]},
            table_sha256=ev_sha, dependencies=["CORE.MA_KINEMATICS@v1"], primary_key=["event_uid"], foreign_key=pk_bar,
            availability_rule="confirmed_at <= tau AND available_at <= tau", parameter_ref="PARAMETER_REGISTRY.json#ma_periods_11",
            flags={"reference_lifecycle": True, "topology_dictionary_role": "REFERENCE_ONLY", "topology_coverage_assumption": "OPEN_SET", "raw_event_sequence_required": True},
        ),
        _mod_rec(
            module_id="CORE.PRICE_PATH_MINIMAL", version="v1", status="ACTIVE", semantic_layer="FOUNDATION_PRIMITIVE",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "PRICE_PATH_MINIMAL_V1"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.PRICE_PATH_MINIMAL"],
            schema_obj={"projection": ["signed_close_increment", "range_atr", "disp_w3..60"]},
            table_sha256=cont_sha, dependencies=["observed_bars@pre20"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; zero MA dependency", parameter_ref="PARAMETER_REGISTRY.json#price_path_legacy_horizons_6",
            flags={"zero_ma_dependency": True, "learning_permission": "ALLOWED"},
        ),
        _mod_rec(
            module_id="CORE.FAN_STRUCTURE", version="v1", status="ACTIVE", semantic_layer="REFERENCE_AGGREGATION",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "FAN_STRUCTURE_V1"},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.FAN_STRUCTURE"],
            schema_obj={"projection": ["fan_layer_ready_count", "fan_ordered_pair_share", "fan_cov_L0..L4"]},
            table_sha256=disc_sha, dependencies=["CORE.MA_KINEMATICS@v1", "CORE.MA_RELATION@v1"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; non-gating reference view", parameter_ref="PARAMETER_REGISTRY.json#fan_layers_5",
            flags={"semantic_role": "REFERENCE_GROUP_VIEW", "exclusive_grouping": False, "raw_11_ma_access": True, "requires_specific_ma_role": False, "materialization": "PHYSICAL_DEFAULT_VIEW", "learning_permission": "ALLOWED"},
        ),
        _mod_rec(
            module_id="CORE.MARKET_ACTIVITY", version="v1", status="ACTIVE", semantic_layer="REFERENCE_AGGREGATION",
            source_commit=EXPECTED_PARENT_COMMIT, definition_obj={"core": "MARKET_ACTIVITY_V1", "r36_split": True},
            implementation_sha256=_UPSTREAM_CORE_IMPL_HASHES["CORE.MARKET_ACTIVITY"],
            schema_obj={"projection": ["r_ticks", "tr_raw", "atr14_raw", "atr60_raw", "me_local", "me_bg", "me_activity_state", "me_pullback_quiet_l2_v1"]},
            table_sha256=me_sha, dependencies=["observed_bars@pre20"], primary_key=pk_bar, foreign_key=fk_bar,
            availability_rule="close_ts <= decision_at; R36 stratified into primitive / reference / anchor-dependent", parameter_ref="PARAMETER_REGISTRY.json#vol_reference_windows_2",
            flags={"primitives": ["r_ticks", "tr_raw", "atr14_raw", "atr60_raw"], "reference_states": ["me_bg_dormant", "me_limit_lock_status", "me_local_quiet_in_active_bg"], "anchor_dependent_view": "me_pullback_quiet_l2_v1", "anchor_dependency": "POOL30_L2_V1", "universal_market_state": False},
        ),
    ]

    # 5 New EXT_V1 modules
    ext_specs = [
        (
            "CORE.MA_DEDUCTION_PROJECTION", "FOUNDATION_PRIMITIVE", "src/ma_deduction_projection.py",
            "ma_deduction_projection_v1", ["CORE.MA_KINEMATICS@v1"], pk_bar, fk_bar,
            "close_ts <= decision_at; k<=p & streak>=p & ATR60>0", "PARAMETER_REGISTRY.json#deduction_horizons_3",
            {"raw_11_ma_access": True, "requires_specific_ma_role": False, "gaussian_ref_materialization": "DERIVED_ON_DEMAND", "raw_information_increment_gaussian": 0, "model_complexity_increment_gaussian": "MODEL_DEPENDENT"},
        ),
        (
            "CORE.FLUID_MICRO_DERIVED", "FOUNDATION_PRIMITIVE", "src/fluid_micro_derived.py",
            "fluid_micro_derived_v1", ["CORE.MA_KINEMATICS@v1", "CORE.MARKET_ACTIVITY@v1"], pk_bar, fk_bar,
            "close_ts <= decision_at; clock metadata restricted to V8_AUDIT_ONLY", "PARAMETER_REGISTRY.json#vol_reference_windows_2",
            {"raw_11_ma_access": True, "requires_specific_ma_role": False, "rolling_dispersion_materialization": "DERIVED_ON_DEMAND", "clock_metadata_permission": "CLOCK_METADATA_ONLY", "exclusive_market_scale": False},
        ),
        (
            "CORE.PRICE_PATH_EXTENDED", "FOUNDATION_PRIMITIVE", "src/price_path_extended.py",
            "price_path_extended_v1", ["CORE.PRICE_PATH_MINIMAL@v1"], pk_bar, fk_bar,
            "close_ts <= decision_at; streak >= W+1; zero MA dependency", "PARAMETER_REGISTRY.json#price_path_ext_horizons_4",
            {"zero_ma_dependency": True, "learning_permission": "ALLOWED"},
        ),
        (
            "CORE.HTF_DAILY_ALIGNMENT", "FOUNDATION_PRIMITIVE", "src/htf_daily_alignment.py",
            "htf_daily_alignment_v1", ["CORE.MA_KINEMATICS@v1"], pk_bar, fk_bar,
            "closed_trading_date < D AND htf_confirmed_at <= decision_at AND htf_available_at <= decision_at",
            "PARAMETER_REGISTRY.json#htf_daily_ma_periods_4",
            {"daily_ma_all_11_on_demand": True, "daily_accel_materialization": "DERIVED_ON_DEMAND", "htf_alignment_L0_L4_layer": "REFERENCE_AGGREGATION", "rollover_days_isolated": 95},
        ),
        (
            "CORE.UNIFIED_EVENT_STREAM_EXT", "FOUNDATION_PRIMITIVE", "src/unified_event_stream_ext.py",
            "unified_event_stream_ext_v1", ["CORE.TEMPORAL_EVENTS@v1", "CORE.MA_KINEMATICS@v1", "CORE.MA_RELATION@v1", "CORE.HTF_DAILY_ALIGNMENT@v1"],
            ["event_uid"], pk_bar,
            "event_time <= observed_at <= confirmed_at <= available_at; as-of confirmed_at <= tau AND available_at <= tau",
            "PARAMETER_REGISTRY.json#acceleration_streak_lock_l03",
            {"same_bar_order": "UNRESOLVED", "acceleration_events_materialization": "DERIVED_ON_DEMAND", "acceleration_streak_min": "n+2", "upstream_events_conserved": EXPECTED_UPSTREAM_EVENTS},
        ),
    ]
    for mid, sem, impl_rel, tname, deps, pk, fk, avail, pref, flags in ext_specs:
        modules.append(
            _mod_rec(
                module_id=mid, version="v1", status="ACTIVE", semantic_layer=sem,
                source_commit=EXPECTED_PARENT_COMMIT,
                definition_obj={"module": mid, "version": "v1", "work_order": WORK_ORDER_ID},
                implementation_sha256=sha256_file(card_root / impl_rel),
                schema_obj=schemas_doc["tables"][tname],
                table_sha256=ext_table_meta[tname]["physical_file_sha256"],
                dependencies=deps, primary_key=pk, foreign_key=fk,
                availability_rule=avail, parameter_ref=pref, flags=flags,
            )
        )

    # 5 Reserved optional channels (interface registered only, unmaterialized)
    for ch in RESERVED_OPTIONAL_CHANNELS_5:
        modules.append(
            _mod_rec(
                module_id=f"OPTIONAL.{ch}", version="v0", status="OPTIONAL_CHANNEL_RESERVED",
                semantic_layer="FOUNDATION_PRIMITIVE", source_commit=EXPECTED_PARENT_COMMIT,
                definition_obj={"reserved_channel": ch}, implementation_sha256="0" * 64,
                schema_obj={"reserved": True, "channel": ch}, table_sha256=None,
                dependencies=[], primary_key=pk_bar, foreign_key=fk_bar,
                availability_rule="RESERVED_UNMATERIALIZED_REQUIRES_FUTURE_WORK_ORDER",
                parameter_ref="RESERVED", flags={"materialized": False, "reserved_only": True},
            )
        )

    return {
        "schema_version": "D13_FSM_EXT_FOUNDATION_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "semantic_layers_enum_4": list(SEMANTIC_LAYERS_4),
        "max_fields_per_module": 20,
        "discovery_layer_reserved_names": ["DISCOVERY.PRICE_EXCURSION_PATTERN"],
        "modules": modules,
    }


def write_all_contracts_and_scope(
    card_root: Path,
    ext_table_meta: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, str], str]:
    """Write all 7 contract files + SCOPE.json and return (contract_hashes, card_protocol_hash)."""
    cdir = card_root / "contract"
    cdir.mkdir(parents=True, exist_ok=True)

    upstream_doc = build_upstream_binding_doc()
    clock_doc = build_clock_and_alignment_doc()
    param_doc = build_parameter_registry_doc()
    budget_doc = build_discovery_budget_doc()
    schemas_doc = build_ext_table_schemas_doc()
    iv2_doc = build_discovery_interface_v2_doc()
    reg_doc = build_foundation_registry_doc(card_root, ext_table_meta, schemas_doc)

    docs = {
        "contract/UPSTREAM_BINDING.json": upstream_doc,
        "contract/CLOCK_AND_ALIGNMENT.json": clock_doc,
        "contract/PARAMETER_REGISTRY.json": param_doc,
        "contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json": budget_doc,
        "contract/EXT_TABLE_SCHEMAS.json": schemas_doc,
        "contract/DISCOVERY_INTERFACE_V2.json": iv2_doc,
        "contract/FOUNDATION_REGISTRY.json": reg_doc,
    }
    contract_hashes: Dict[str, str] = {}
    for rel, obj in sorted(docs.items()):
        _, h = write_pretty_json(card_root / rel, obj)
        contract_hashes[rel] = h

    card_protocol_hash = canonical_sha256(
        {
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "parent_commit": EXPECTED_PARENT_COMMIT,
            "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
            "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
            "contract_hashes": contract_hashes,
        }
    )

    scope_obj = {
        "schema_version": "D13_FSM_EXT_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "architecture": ARCHITECTURE,
        "status": STATUS,
        "compute_tier": COMPUTE_TIER,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "work_directory": f"{WORK_DIR_REL}/",
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
        "upstream_core_manifest_sha256": UPSTREAM_CORE_MANIFEST_SHA256,
        "upstream_core_discovery_interface_sha256": UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256,
        "card_protocol_hash": card_protocol_hash,
        "contract_hashes": contract_hashes,
        "hard_quotas": HARD_QUOTAS,
        "downstream_locks": DOWNSTREAM_LOCKS,
        "protected_baselines": {
            "main_ledger_lines": EXPECTED_MAIN_LEDGER_LINES,
            "main_ledger_bytes": EXPECTED_MAIN_LEDGER_BYTES,
            "main_ledger_sha256": EXPECTED_MAIN_LEDGER_SHA256,
            "research_audit_records": EXPECTED_RESEARCH_AUDIT_RECORDS,
            "protected_triage_files_untouched": True,
        },
    }
    write_pretty_json(card_root / "SCOPE.json", scope_obj)
    return contract_hashes, card_protocol_hash
