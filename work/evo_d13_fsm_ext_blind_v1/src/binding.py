"""Frozen constants, upstream SHA-256 bindings, enums, and governance locks for D13-FSM-EXT-BLIND-01 (V1.1).

Pure Python 3.9+ standard library only. Zero host paths, zero credentials, zero third-party deps.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Tuple

# ---------------------------------------------------------------------------
# Work Order Identity & Upstream Anchors (V1.1 FINAL_ISSUED, L01-L04)
# ---------------------------------------------------------------------------

WORK_ORDER_ID: str = "D13-FSM-EXT-BLIND-01"
VERSION: str = "V1.1"
ARCHITECTURE: str = "A_PLUS_C"
STATUS: str = "FINAL_ISSUED"
COMPUTE_TIER: str = "L"

EXPECTED_BRANCH: str = "codex/stop-r2p1-closure-archive"
EXPECTED_PARENT_COMMIT: str = "fe436f6d64bb4cd817c84c5d089afaa5862a76fe"
UPSTREAM_CORE_PROTOCOL_HASH: str = "09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d"
UPSTREAM_INVENTORY_PROTOCOL_HASH: str = "7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842"
UPSTREAM_CORE_MANIFEST_SHA256: str = "4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe"
UPSTREAM_CORE_DISCOVERY_INTERFACE_SHA256: str = "c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04"
STATIC_COST_TABLE_SHA256: str = "8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc"
UPSTREAM_CORE_PRIOR_SEAL_SHA256: str = "f306c8a0c30c25e02b3c91efb131c2049a988f98be7e5cf07c95dd0a330dbcc1"

WORK_DIR_REL: str = "work/evo_d13_fsm_ext_blind_v1"
UPSTREAM_CORE_REL: str = "work/evo_d13_fsm_core_s_blind_v1"

EXPECTED_MAIN_LEDGER_LINES: int = 347
EXPECTED_MAIN_LEDGER_BYTES: int = 247712
EXPECTED_MAIN_LEDGER_SHA256: str = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
EXPECTED_RESEARCH_AUDIT_RECORDS: int = 34

PROTECTED_TRIAGE_FILES: Tuple[str, ...] = (
    "quant_lib/diagnostics/triage_samples_pool.json",
    "quant_lib/diagnostics/triage_bars/TRG-0130.json",
)

# ---------------------------------------------------------------------------
# Code Budget & Structural Caps (L01 & §3.1)
# ---------------------------------------------------------------------------

MAX_NEW_PYTHON_PHYSICAL_LINES: int = 11842
MAX_REGISTRY_PROD_CODE_RATIO: float = 0.25
MAX_REGISTRY_MODULE_FIELDS: int = 20
SEMANTIC_LAYERS_4: Tuple[str, ...] = (
    "FOUNDATION_PRIMITIVE",
    "REFERENCE_AGGREGATION",
    "ANCHOR_DEPENDENT_VIEW",
    "COMPOSITE_PATTERN",
)
MODULE_LIFECYCLE_STATUSES_4: Tuple[str, ...] = (
    "ACTIVE",
    "DEPRECATED",
    "SUPERSEDED_BY_V2",
    "OPTIONAL_CHANNEL_RESERVED",
)
X17_X21_SYNTHETIC_PATH_MAX_BARS: int = 100
X17_X21_TOTAL_WALLCLOCK_MAX_SEC: float = 60.0
NEW_PHYSICAL_TABLES_EXACT: int = 5
SUBAGENT_MAX: int = 1

# ---------------------------------------------------------------------------
# Upstream 16 Parquet Fingerprints & Frozen Cardinalities (§4.1 & §4.2)
# ---------------------------------------------------------------------------

UPSTREAM_PARQUET_BINDINGS_16: Dict[str, Dict[str, object]] = {
    "pre20_snapshot/observed_bars.parquet": {
        "sha256": "e713ffacac54140674a9e6b4cd4e6084895daeab19878fb06564840149736d13",
        "rows": 173439,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "symbol", "contract_id", "segment_id", "d10_segment_seq", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at", "open", "high", "low", "close",
            "valid_ohlc", "gap_break", "active_mask", "decision_eligible", "bar_role",
        ],
    },
    "pre20_snapshot/decision_base.parquet": {
        "sha256": "6530481af0c4a70c81be971f264ed7368c9d0f847aa7701b429612bafbc02ea0",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "symbol", "contract_id", "segment_id", "d10_segment_seq", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at", "year", "session_id", "intra_bucket_30m", "streak_valid",
        ],
    },
    "pre20_snapshot/me_raw_metrics.parquet": {
        "sha256": "9686c163ad8b0dcc208e71568552c600b2d924a463950d5030170250d3013eb9",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "close_ts",
            "r_ticks", "tr_raw", "atr14_raw", "atr60_raw",
            "cost_1t_over_atr14_raw", "cost_2t_over_atr14_raw",
        ],
    },
    "pre20_snapshot/expected_slots.parquet": {
        "sha256": "184ee13935710a0ca4a74e50dafe481d3a6047498306cf684d4af1e0a4c13d5e",
        "rows": 91265,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "symbol", "contract_id", "segment_id", "slot_id", "calendar_date",
            "session_kind", "slot_status", "reason_code", "is_observed",
            "bar_idx_in_segment", "open_ts", "close_ts", "session_id", "intra_bucket_30m",
        ],
    },
    "pre20_snapshot/time_block_skeleton.parquet": {
        "sha256": "64ee284dc6f7145ddc87365ff2a421dda6536b61524faddb1cb9d53fe4ccc876",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "close_ts",
            "year", "trading_date", "trading_day_idx", "trading_day_rule",
        ],
    },
    "pre20_snapshot/contract_segments.parquet": {
        "sha256": "ccd28264105d4ed537b1af54df737c99f68f847f59366f342f6b9d192390514c",
        "rows": 106,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "d10_segment_seq", "symbol", "contract_id", "segment_id",
            "dom_start_date", "dom_end_date", "pre20_clamped",
            "pre20_n_observed_30m_bars", "pre20_n_own_pre_main_30m_bars", "pre20_n_decision_30m_bars",
        ],
    },
    "core_tables/bar_index.parquet": {
        "sha256": "57656feb2d86f18c13b8d4c55a40125bf92d8c8a82291377c233513b1765701d",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "bar_id", "symbol", "symbol_group", "contract_id", "segment_id",
            "d10_segment_seq", "bar_idx_in_segment", "timeframe_minutes",
            "open_ts", "close_ts", "available_at", "decision_at", "year",
            "open_int", "high_int", "low_int", "close_int", "price_scale",
            "tick_size", "valid_ohlc", "gap_break", "streak_valid", "atr14_raw", "atr60_raw",
        ],
    },
    "core_tables/continuous_features.parquet": {
        "sha256": "00d17d89c3a8d82d6ddd7bb0a704cf8b50e3f426ac88960025a1191429749161",
        "rows": 91024,
        "role": "AUTHORIZED_RECONCILIATION_INPUT",
        "allowed_columns": [
            "bar_id", "symbol", "close_ts", "year",
            "signed_close_increment", "range_atr",
            "disp_w3", "plen_w3", "er_w3", "mae_w3", "dd_w3", "rec_w3", "ret_dur_w3",
            "disp_w5", "plen_w5", "er_w5", "mae_w5", "dd_w5", "rec_w5", "ret_dur_w5",
            "disp_w10", "plen_w10", "er_w10", "mae_w10", "dd_w10", "rec_w10", "ret_dur_w10",
            "disp_w20", "plen_w20", "er_w20", "mae_w20", "dd_w20", "rec_w20", "ret_dur_w20",
            "disp_w35", "plen_w35", "er_w35", "mae_w35", "dd_w35", "rec_w35", "ret_dur_w35",
            "disp_w60", "plen_w60", "er_w60", "mae_w60", "dd_w60", "rec_w60", "ret_dur_w60",
            "gap_3_5", "openv_3_5", "gap_5_10", "openv_5_10",
            "gap_10_20", "openv_10_20", "gap_20_35", "openv_20_35",
            "gap_35_50", "openv_35_50", "gap_50_60", "openv_50_60",
            "gap_60_120", "openv_60_120", "gap_120_168", "openv_120_168",
            "gap_168_300", "openv_168_300", "gap_300_600", "openv_300_600",
        ],
    },
    "core_tables/discrete_states.parquet": {
        "sha256": "c8146def8b7211eff679cd1a8ff3d9c0cfb8910f301649431a00ddc7573d1a1f",
        "rows": 91024,
        "role": "AUTHORIZED_RECONCILIATION_INPUT",
        "allowed_columns": ["bar_id", "symbol", "close_ts", "year"],
    },
    "core_tables/temporal_events.parquet": {
        "sha256": "6d610065d6a0a7a36dcd610a7356bb23d8be30945edeffe4ff89ea64baf49031",
        "rows": 239498,
        "role": "AUTHORIZED_COMPUTE_INPUT",
        "allowed_columns": [
            "event_uid", "symbol", "contract_id", "segment_id", "bar_idx_in_segment",
            "event_seq_id", "emitter_module", "event_type", "subject_id", "direction_s",
            "event_time", "observed_at", "confirmed_at", "available_at",
            "roundtrip_cycle_index", "previous_nonzero_side", "touch_duration_before_event",
        ],
    },
    "pre20_snapshot/ma_availability.parquet": {
        "sha256": "6b61cfb344dd5403e903bb1610cc9c5d018958cc599ce967c801920432c1b02d",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY_NOT_READ_FOR_COMPUTE",
        "allowed_columns": [],
    },
    "pre20_snapshot/me_state_evidence.parquet": {
        "sha256": "457824d3f1137559529e2407fd96d814af3ff62494398444a8062bc445c48b76",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY_NOT_READ_FOR_COMPUTE",
        "allowed_columns": [],
    },
    "pre20_snapshot/pre20_e09_compat_ref.parquet": {
        "sha256": "7f219b6ffe9c6bcc4b7c614985095c7e369f88f38a18498b6e833928f87a5c56",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY_NOT_READ_FOR_COMPUTE",
        "allowed_columns": [],
    },
    "pre20_snapshot/pre20_e09_pb_quiet_ref.parquet": {
        "sha256": "e6389afb5be9a429e8ce88cc2407a0e9668c39bce0bae4a6e19579f567062807",
        "rows": 27032,
        "role": "FINGERPRINT_ONLY_NOT_READ_FOR_COMPUTE",
        "allowed_columns": [],
    },
    "pre20_snapshot/relay_events.parquet": {
        "sha256": "a527941876e1e846489fba5a927e91cb44da4a8459b5665f8c8abbe78e65b87e",
        "rows": 150,
        "role": "FINGERPRINT_ONLY_NOT_READ_FOR_COMPUTE",
        "allowed_columns": [],
    },
    "census_tables/opportunity_index.parquet": {
        "sha256": "5c07bf4a7e738f622282c34ff2e3fa00d2a78a96e287e6e9fb1c992c21a91e29",
        "rows": 5450,
        "role": "FINGERPRINT_ONLY_FORBIDDEN_AS_REALTIME_LEARNING_INPUT",
        "allowed_columns": [],
    },
}

# Frozen cardinalities (§4.2, §7.2, §9.2)
EXPECTED_DECISION_BARS: int = 91024
EXPECTED_OBSERVED_BARS: int = 173439
EXPECTED_SEGMENTS: int = 106
EXPECTED_MATURE_8_BARS: int = 90812
EXPECTED_CZCE_SA_BARS: int = 212
EXPECTED_DCE_LH_BARS: int = 0
EXPECTED_SLOTS_TOTAL: int = 91265
EXPECTED_SLOTS_NULL_TS: int = 241
EXPECTED_UPSTREAM_EVENTS: int = 239498
EXPECTED_MAX_CLOSE_TS: int = 1577804400
PRE20_CUTOFF_SHANGHAI_SEC: int = 1577836800
EXPECTED_VALID_COST_BARS: int = 90908

R21_EXPECTED_COUNTS: Dict[str, int] = {
    "single_seg_day_and_night": 6290,
    "single_seg_day_only": 183,
    "two_seg_day_night_split": 58,
    "two_seg_night_split": 37,
    "total_trading_days": 6568,
    "rollover_trading_days": 95,
}

# ---------------------------------------------------------------------------
# Mathematical Constants & Spectrum
# ---------------------------------------------------------------------------

PRICE_SCALE: int = 10000
FLOAT_ABS_TOL: float = 1e-12
FLOAT_REL_TOL: float = 1e-12

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
AUTHORIZED_ADJACENT_PAIRS_10: Tuple[Tuple[int, int], ...] = (
    (3, 5), (5, 10), (10, 20), (20, 35), (35, 50),
    (50, 60), (60, 120), (120, 168), (168, 300), (300, 600),
)
DEDUCTION_HORIZONS_3: Tuple[int, ...] = (1, 3, 5)
VOL_REFERENCE_WINDOWS_2: Tuple[int, ...] = (240, 600)
PRICE_PATH_LEGACY_HORIZONS_6: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
PRICE_PATH_EXT_HORIZONS_4: Tuple[int, ...] = (120, 168, 300, 600)
HTF_DAILY_MA_PERIODS_4: Tuple[int, ...] = (5, 10, 20, 60)
HTF_DAILY_ATR_PERIOD: int = 14

FAN_LAYERS_5: Tuple[Tuple[str, Tuple[int, ...]], ...] = (
    ("L0", (3, 5, 10)),
    ("L1", (20, 35)),
    ("L2", (50, 60)),
    ("L3", (120, 168)),
    ("L4", (300, 600)),
)
FAN_LAYER_NAMES_5: Tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4")

D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p",
    "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
D10_MATURE_8: Tuple[str, ...] = (
    "CZCE.OI", "DCE.jm", "DCE.p", "INE.sc",
    "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
D10_SHORT_HISTORY: Tuple[str, ...] = ("CZCE.SA",)
D10_NOT_LISTED_PRE20: Tuple[str, ...] = ("DCE.lh",)

# ---------------------------------------------------------------------------
# Enums & Module Registry Lists
# ---------------------------------------------------------------------------

CORE_MODULES_7: Tuple[str, ...] = (
    "CORE.MA_KINEMATICS",
    "CORE.MA_CONTRIBUTION",
    "CORE.MA_RELATION",
    "CORE.TEMPORAL_EVENTS",
    "CORE.PRICE_PATH_MINIMAL",
    "CORE.FAN_STRUCTURE",
    "CORE.MARKET_ACTIVITY",
)
EXT_MODULES_5: Tuple[str, ...] = (
    "CORE.MA_DEDUCTION_PROJECTION",
    "CORE.FLUID_MICRO_DERIVED",
    "CORE.PRICE_PATH_EXTENDED",
    "CORE.HTF_DAILY_ALIGNMENT",
    "CORE.UNIFIED_EVENT_STREAM_EXT",
)
RESERVED_OPTIONAL_CHANNELS_5: Tuple[str, ...] = (
    "MULTITF_5M",
    "MULTITF_10M",
    "MULTITF_15M",
    "MULTITF_60M",
    "VOL_OI",
)
EXT_PARQUET_FILENAMES_5: Tuple[str, ...] = (
    "ma_deduction_projection_v1.parquet",
    "fluid_micro_derived_v1.parquet",
    "price_path_extended_v1.parquet",
    "htf_daily_alignment_v1.parquet",
    "unified_event_stream_ext_v1.parquet",
)

DEDUCTION_STATUS_ENUM: Tuple[str, ...] = (
    "VALID_PARTIAL_ROLLOUT",
    "VALID_FULL_REPLACEMENT_BOUNDARY",
    "UNKNOWN_K_GT_P",
    "UNKNOWN_ZERO_ATR_DENOMINATOR",
    "UNKNOWN_INSUFFICIENT_WARMUP",
)

PROJECTED_CROSS_STATES_10: Tuple[str, ...] = (
    "ORDERED_STAY_ORDERED",
    "ORDERED_TO_TOUCH",
    "ORDERED_CROSS_INVERTED",
    "INVERTED_STAY_INVERTED",
    "INVERTED_TO_TOUCH",
    "INVERTED_CROSS_ORDERED",
    "TOUCH_TO_ORDERED",
    "TOUCH_TO_INVERTED",
    "TOUCH_STAY_TOUCH",
    "UNKNOWN",
)

HTF_DAILY_STATUS_ENUM_7: Tuple[str, ...] = (
    "VALID",
    "VALID_WITH_SCHEDULED_CLOSURE",
    "UNKNOWN_ROLLOVER_DAY",
    "UNKNOWN_INCOMPLETE_DAY",
    "UNKNOWN_SESSION_COMPLETENESS",
    "UNKNOWN_DAILY_WARMUP",
    "NOT_YET_CONFIRMED",
)

EVENT_SUBJECT_TYPES_5: Tuple[str, ...] = (
    "MA_LINE",
    "MA_PAIR",
    "FAN_LAYER",
    "HTF_DAILY",
    "DATA_VALIDITY",
)

TRANSITION_ORIGINS_4: Tuple[str, ...] = (
    "INITIAL_OBSERVATION",
    "OBSERVED_TRANSITION",
    "POST_GAP_INITIALIZATION",
    "UNKNOWN_TRANSITION_ORIGIN",
)

DISCOVERY_VIEWS_V2_9: Tuple[str, ...] = (
    "V0_RAW_OHLC",
    "V1_MA_KINEMATICS",
    "V2_MA_CONTRIBUTION",
    "V3_ATOMIC_RELATIONS",
    "V4_ATOMIC_EVENTS",
    "V5_MARKET_PRIMITIVES",
    "V6_REFERENCE_VIEWS",
    "V7_PATTERN_VIEWS",
    "V8_AUDIT_ONLY",
)
DISCOVERY_DEFAULT_AUTONOMOUS_VIEWS_6: Tuple[str, ...] = (
    "V0_RAW_OHLC",
    "V1_MA_KINEMATICS",
    "V2_MA_CONTRIBUTION",
    "V3_ATOMIC_RELATIONS",
    "V4_ATOMIC_EVENTS",
    "V5_MARKET_PRIMITIVES",
)

CHANNELS_X21_3: Tuple[str, ...] = ("VIEW_PRICE", "VIEW_MA_CONTINUOUS", "VIEW_ATOMIC_EVENT")

P2_FORBIDDEN_SEQUENTIAL_FIELDS: FrozenSet[str] = frozenset(
    {
        "first_event_position",
        "recovery_age",
        "running_trough_age",
        "ordered_transition_count",
        "time_since_last_recovery",
        "directional_event_sequence",
    }
)

X20_FORBIDDEN_LEAK_FIELDS: FrozenSet[str] = frozenset(
    {
        "future_return",
        "real_y",
        "entry_signal",
        "exit_signal",
        "winning_pattern",
        "trend_success",
        "future_wave_length",
        "optimal_entry",
        "optimal_exit",
        "final_end_reason",
        "future_recovery_time",
        "first_passage",
        "pnl",
        "volume",
        "open_interest",
        "order_flow",
        "option_surface",
    }
)

FORBIDDEN_IMPORT_PREFIXES: Tuple[str, ...] = (
    "quant_lib",
    "strategy_research_v2",
    "work.evo_d13_g0_base30_v1",
    "work.evo_d13_l2_pool30_v1",
    "work.evo_d13_l2_step3a_entry30_v1",
)
CR14_RETIRED_BASENAMES_8: Tuple[str, ...] = (
    "gate12_dacb_audit",
    "gate12_evo12_audit",
    "gate12_evo_step_a_audit",
    "gate12_v3_audit",
    "gate1_samples_check",
    "gate2_bigstage_audit",
    "gate12_funnel_and_slotc_audit",
    "run_agent_benchmark",
)
DUP09_FORBIDDEN_TOKENS: Tuple[str, ...] = ("ema5", "echo_uf", "Design_2025_2026")

REQUIRED_CONTRACTS_7: Tuple[str, ...] = (
    "contract/FOUNDATION_REGISTRY.json",
    "contract/UPSTREAM_BINDING.json",
    "contract/EXT_TABLE_SCHEMAS.json",
    "contract/CLOCK_AND_ALIGNMENT.json",
    "contract/PARAMETER_REGISTRY.json",
    "contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json",
    "contract/DISCOVERY_INTERFACE_V2.json",
)

REQUIRED_EVIDENCE_19: Tuple[str, ...] = (
    "evidence/upstream_integrity.json",
    "evidence/input_projection_audit.json",
    "evidence/primary_key_reconciliation.json",
    "evidence/deduction_projection_audit.json",
    "evidence/fluid_micro_identity_checks.json",
    "evidence/tick_cost_reconciliation.json",
    "evidence/price_path_extended_audit.json",
    "evidence/session_clock_audit.json",
    "evidence/daily_alignment_audit.json",
    "evidence/daily_rollover_isolation.json",
    "evidence/event_stream_conservation.json",
    "evidence/atomic_event_clock_audit.json",
    "evidence/registry_replay.json",
    "evidence/discovery_budget_audit.json",
    "evidence/anti_collapse.json",
    "evidence/hypothesis_decoupling.json",
    "evidence/code_budget.json",
    "evidence/x01_x21_acceptance.json",
    "evidence/summary.json",
)

HARD_QUOTAS: Dict[str, object] = {
    "new_physical_tables": 5,
    "new_real_y": 0,
    "new_scientific_tickets": 0,
    "gpu_hours": 0,
    "model_training": "FORBIDDEN",
    "outer_fold_access": "FORBIDDEN",
    "external_upload": "FORBIDDEN",
    "h20_payload_access": "FORBIDDEN",
    "zero_human_chart_review": "LOCKED",
    "subagent_max": 1,
    "compute_tier": "L",
}

DOWNSTREAM_LOCKS: Dict[str, str] = {
    "core_v1": "FROZEN",
    "step_3b": "DEFERRED",
    "g2_formal_promotion": "NOT_AUTHORIZED",
    "w23_p2": "BLOCKED",
    "l_discovery": "NOT_ISSUED",
    "next": "NONE",
}
