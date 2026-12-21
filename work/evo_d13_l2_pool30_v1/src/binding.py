"""Frozen contract constants, upstream BASE30 anchors, schemas, and whitelists for D13-L2-POOL30-01.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

# Work order identity & Git/Governance anchors (§0)
WORK_ORDER_ID: str = "D13-L2-POOL30-01"
CARD_ID: str = WORK_ORDER_ID
VERSION: str = "V1"
STAGE: str = "LC5-EVO-D1.3_STEP_1B"
SCOPE_TAG: str = "STEP_1B_ONLY"
PROTOCOL_VERSION: str = "LC5-EVO-D1.3-D13-L2-POOL30-01-V1"
SANDBOX_REL: str = "work/evo_d13_l2_pool30_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"

REQUIRED_PARENT_SHA: str = "db26f24605f7cb939ec2063bb3884e1c5697c144"
REQUIRED_PARENT_PARENT_SHA: str = "793570cac9fa92edc8080dc7888913a70034a4e0"

# Protected governance baselines (§0 & §3.2)
NOW_MD_LINES: int = 21
NOW_MD_BYTES: int = 4716
NOW_MD_SHA256: str = "c3c0d527c6026aa6c784c1dc9ed1a8e19bad73a89b78417ced4edacddf4cfc31"
NOW_ARCHIVE_20261220_REL: str = "shotcut/conversations/2026-12-20_now_md_hygiene_archive.md"
NOW_ARCHIVE_20261220_SHA256: str = "d9e4f857e326f0c401e6d928b7a50b441b864ae4ba8b959928482731141149c7"
LEDGER_REL: str = "runs/evolution_ledger.jsonl"
LEDGER_FROZEN_LINES: int = 345
LEDGER_FROZEN_SHA256: str = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
ADDENDUM_D13_REL_REPO: str = "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md"
ADDENDUM_D13_SHA256: str = "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447"
PUBLIC_WHITELIST_SCRIPT_REL: str = "scripts/check_d121_public_whitelist.py"
PUBLIC_WHITELIST_SCRIPT_SHA256: str = "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69"

# Upstream sealed foundation D13-G0-BASE30-01 (§0 & §2)
UPSTREAM_CARD_ID: str = "D13-G0-BASE30-01"
UPSTREAM_CARD_REL: str = "work/evo_d13_g0_base30_v1"
UPSTREAM_SEALED_COMMIT: str = "793570cac9fa92edc8080dc7888913a70034a4e0"
UPSTREAM_STATUS: str = "VERIFIED_PASS"
UPSTREAM_DELIVERY_SHA256: str = "75bddac2a191a7da8b4797de00dad4993883afd6f1a7df735bc37ac24a70ab87"
UPSTREAM_MANIFEST_SHA256: str = "2840640713d2c422a12ebd491a8c4e38e15adf5da25c55e968a3464bae94b527"
UPSTREAM_REVIEW_ZIP_SHA256: str = "e69b6208471062a0f9f53cd778e4ab758b1dfed3e07c8856678b1f476a3cc9fa"
UPSTREAM_SUMMARY_SHA256: str = "f099d87da851b3b94eadea915ef4b11bd2acb5710ebb810719344bdd5f487c97"
UPSTREAM_AUDIT_SHA256: str = "ee9dadcc3ac408656622756b7328957445f17335b515e2d84dc6fbf0fb4e08e7"

# Frozen BASE30 denominator anchors (§3.2)
BASE30_DECISION_BASE_ROWS: int = 211602
BASE30_OBSERVED_BARS_ROWS: int = 526968
BASE30_OWN_PRE_MAIN_ROWS: int = 272316
BASE30_POST_MAIN_ROWS: int = 43050
BASE30_ACTIVE_SEGMENTS: int = 331
BASE30_NATIVE_60M_BARS: int = 107685
BASE30_UNIFIED_TRADING_DATES: int = 1945
BASE30_CALENDAR_SPAN_DAYS: int = 2922
BASE30_ME_PULLBACK_QUIET_DEFERRED: str = "UNKNOWN_DEFERRED_TO_STEP_1B"

# Domain, timeframe & clock boundaries (§0)
D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_SYMBOLS_SET: FrozenSet[str] = frozenset(D10_SYMBOLS)
PRICE_SCALE: int = 10000
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_START_2016_SHANGHAI_SEC: int = 1451606400
D_CUTOFF_SHANGHAI_SEC: int = 1704067200
SYNC_30D_ORIGIN_SHANGHAI_SEC: int = 1451606400
SYNC_30D_WINDOW_SEC: int = 30 * 86400

YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
FOLD_NAMES: Tuple[str, ...] = ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
OUTER_FOLDS: Tuple[str, ...] = ("val_2020", "val_2021", "val_2022", "val_2023")
EXPANDING_TRAIN_FOLDS: Tuple[Tuple[str, Tuple[int, ...]], ...] = (
    ("train_2016_2019", (2016, 2017, 2018, 2019)),
    ("train_2016_2020", (2016, 2017, 2018, 2019, 2020)),
    ("train_2016_2021", (2016, 2017, 2018, 2019, 2020, 2021)),
    ("train_2016_2022", (2016, 2017, 2018, 2019, 2020, 2021, 2022)),
)
YEAR_START_SHANGHAI: Dict[int, int] = {
    2016: 1451606400,
    2017: 1483228800,
    2018: 1514764800,
    2019: 1546300800,
    2020: 1577836800,
    2021: 1609459200,
    2022: 1640995200,
    2023: 1672531200,
    2024: 1704067200,
}

# Frozen Step 1B pool & feature constants (§0, §4, §5, §6, §7, §8)
PRIMARY_HORIZON: int = 8
PURGE_BUFFER: int = 4
DIAGNOSTIC_HORIZONS: Tuple[int, ...] = (4, 16)
PUSH_WINDOW: int = 8
PULLBACK_MAX_BARS: int = 8
QUIET_MIN_BARS: int = 2
COMMON_ANCHOR_AGE: int = 4
CANDIDATE_FAMILY_SIZE: int = 2
BLIND_TUNABLE_GEOMETRY_SLOTS: int = 0
ALARM_BUDGET_Q: float = 0.20

# Pure-price A control thresholds (§4.2)
A_PUSH_D_MIN: float = 1.0
A_PUSH_ER8_MIN: float = 0.50

# ME pullback quiet thresholds (§6)
ME_BG_MIN: float = 0.60
ME_PUSH_R_GE_2_SHARE_MIN: float = 0.60
ME_Q_PB_MAX: float = 0.50

# Complete 11-MA spectrum (same as BASE30)
MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)

# Exact Feature Schema (8 / 59 / 63 / 63) (§7)
M0_COLUMNS: Tuple[str, ...] = (
    "push_net_atr",
    "push_er_signed",
    "push_mae_atr",
    "pullback_depth_atr",
    "pullback_age",
    "close_rebound_atr",
    "last_close_change_atr",
    "atr14_over_atr60",
)

KINEMATIC_CHANNELS_8: Tuple[str, ...] = (
    "V3",
    "V5",
    "V10",
    "V20",
    "V35",
    "G3_5",
    "O3_5",
    "G20_35",
)

CHANNEL_STAT_SUFFIXES_6: Tuple[str, ...] = (
    "now",
    "mean_prev7",
    "std_prev7",
    "nonpos_share_prev7",
    "had_nonpos_prev7",
    "had_nonpos_now_pos",
)

M1_UNORDERED_CHANNEL_COLUMNS: Tuple[str, ...] = tuple(
    f"{ch}_{sfx}" for ch in KINEMATIC_CHANNELS_8 for sfx in CHANNEL_STAT_SUFFIXES_6
)

M1_UNORDERED_EXTRA_COLUMNS: Tuple[str, ...] = (
    "pi_core_bounded",
    "pi_fan_bounded",
    "fast_recovered_core_intact_static",
)

M1_UNORDERED_COLUMNS: Tuple[str, ...] = (
    M0_COLUMNS + M1_UNORDERED_CHANNEL_COLUMNS + M1_UNORDERED_EXTRA_COLUMNS
)

SLOT_L2_01_COLUMNS: Tuple[str, ...] = (
    "lag35_order_excess",
    "fast_slope_trend_excess",
    "fast_core_lead_excess",
    "fast_positive_run_excess",
)

SLOT_L2_02_COLUMNS: Tuple[str, ...] = (
    "contraction_expansion_excess",
    "gap_velocity_trend_excess",
    "gap_vs_ma5_lag_excess",
    "gap_positive_run_excess",
)

ALL_ORDER_COLUMNS_8: Tuple[str, ...] = SLOT_L2_01_COLUMNS + SLOT_L2_02_COLUMNS
M1_L2_01_COLUMNS: Tuple[str, ...] = M1_UNORDERED_COLUMNS + SLOT_L2_01_COLUMNS
M1_L2_02_COLUMNS: Tuple[str, ...] = M1_UNORDERED_COLUMNS + SLOT_L2_02_COLUMNS
ALL_MATRIX_FEATURE_COLUMNS_67: Tuple[str, ...] = M1_UNORDERED_COLUMNS + ALL_ORDER_COLUMNS_8

assert len(M0_COLUMNS) == 8
assert len(M1_UNORDERED_COLUMNS) == 59
assert len(M1_L2_01_COLUMNS) == 63
assert len(M1_L2_02_COLUMNS) == 63
assert len(ALL_MATRIX_FEATURE_COLUMNS_67) == 67

# Support / separation 5-level taxonomy (§5.3)
SUPPORT_STATES_5: Tuple[str, ...] = (
    "SURFACE_ONLY",
    "CORE_TOUCH",
    "CORE_WEAKENING",
    "CORE_SEPARATED",
    "DEEP_SEPARATED",
)

# Subopportunity L4_COMMON_AGE4 mutually exclusive conservation statuses (§8.4)
SUBOPP_L4_STATUSES: Tuple[str, ...] = (
    "ACCEPTED_L4_COMMON_AGE4",
    "REJECT_PRE_AGE4_REARMED",
    "REJECT_PRE_AGE4_SEPARATED",
    "REJECT_PRE_AGE4_SEGMENT_END",
    "REJECT_AGE4_MISSING_CORE_FEATURE",
    "COMMON_COOLDOWN_REJECT",
)

# Identifiability hard thresholds (§9.1)
IDENT_SVD_REL_TOL: float = 1e-10
IDENT_MIN_RESIDUAL_RANK: int = 2
IDENT_MIN_NONCONST_RESIDUAL_COLS: int = 2
IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4: float = 0.10
IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD: int = 100

# Capacity thresholds (§9.2)
CAP_PARENT_MIN_EVENTS_PER_FOLD: int = 500
CAP_PARENT_MIN_INDEP_GROUPS: int = 100
CAP_OUTER_WAVES_GREEN: int = 2000
CAP_OUTER_WAVES_REVIEW: int = 1200
CAP_PER_FOLD_WAVES_GREEN: int = 400
CAP_PER_FOLD_WAVES_REVIEW: int = 250
CAP_OUTER_SUBOPPS_GREEN: int = 3000
CAP_OUTER_SUBOPPS_REVIEW: int = 2000
CAP_MIN_CONTRIB_SYMBOLS: int = 8
CAP_MAX_SYM_SHARE_GREEN: float = 0.30
CAP_MAX_SYM_SHARE_HOLD: float = 0.40
CAP_MIN_CORE_FEATURE_COVERAGE: float = 0.60
CAP_MAX_MARKET_EMPTY_GAP_TD: int = 30

# Time block schemes (§9.3)
TIME_BLOCK_WINDOWS: Tuple[int, ...] = (3, 5, 10, 20, 30)
TIME_BLOCK_SCHEMES: Tuple[Tuple[str, str, int, str], ...] = (
    ("calendar_3d", "calendar_day", 3, "cal_3d"),
    ("calendar_5d", "calendar_day", 5, "cal_5d"),
    ("calendar_10d", "calendar_day", 10, "cal_10d"),
    ("calendar_20d", "calendar_day", 20, "cal_20d"),
    ("calendar_30d", "calendar_day", 30, "cal_30d"),
    ("trading_3d", "trading_day", 3, "td_3d"),
    ("trading_5d", "trading_day", 5, "td_5d"),
    ("trading_10d", "trading_day", 10, "td_10d"),
    ("trading_20d", "trading_day", 20, "td_20d"),
    ("trading_30d", "trading_day", 30, "td_30d"),
    ("sync_30d_compat", "calendar_day_compat", 30, "sync_30d_compat"),
)
CONCENTRATION_TAG: str = "DESCRIPTIVE_CONCENTRATION_ONLY"
CONCENTRATION_DISCLAIMER: str = "NOT_EFFECTIVE_INDEPENDENT_SAMPLE_SIZE"

# Step 2 Calibration Interface frozen constants (§9.3)
CAL_IF_H: int = 8
CAL_IF_U: int = 1
CAL_IF_D: int = 1
CAL_IF_A: str = "ATR60(t0)"
CAL_IF_DELTA: float = 0.010
CAL_IF_M: int = 2
CAL_IF_Q: float = 0.20
CAL_IF_SE_MAX_PLANNING: float = 0.00357
CAL_IF_SE_MAX_SIMULTANEOUS: float = 0.00324
CAL_IF_N_FORMAL: int = 2000
CAL_IF_WILSON_Z: float = 1.95996398454
CAL_IF_FWER_PASS_MAX: int = 126
CAL_IF_COVERAGE_PASS_MIN: int = 1874
CAL_IF_POWER_PASS_MIN: int = 1636
CAL_IF_PRIMARY_SYNC: str = "calendar_5d"
CAL_IF_PRIMARY_TRIPLET: Tuple[str, ...] = ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d")
CAL_IF_FALLBACK_SYNC: str = "calendar_10d"
CAL_IF_STRESS_SYNC: str = "calendar_30d"
CAL_IF_FORMAL_ENV_COUNT: int = 21
CAL_IF_FORMAL_BASE_REPLICATES: int = 42000
CAL_IF_N05_DUAL_TRACK: Tuple[str, ...] = ("N05A_E2E_U_NUISANCE_DRAG", "N05B_EXACT_PAIRED_MARGIN_0_2DELTA")
CAL_IF_PARENT_G1_REF: str = "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md:182"
CAL_IF_WILSON_REF: str = "handoff/lifecycle_to_batch5_20261216/RC2_DECISIONS.md:58 (P1-01)"

# Scientific isolation & real-Y unmeasured fields (§9.2)
NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_binary_class_counts",
    "real_base_rate",
    "real_auc",
    "real_power",
    "real_pnl",
    "real_labels",
    "real_p_value",
    "real_win_rate",
    "real_mfe",
    "real_mae",
)

# Budget Tier L caps (§13)
BUDGET_CAPS_L: Dict[str, Any] = {
    "tier": "L",
    "wall_hours_max": 12.0,
    "cpu_parallel_max": 6,
    "cpu_core_hours_max": 72.0,
    "ram_peak_gib_max": 16.0,
    "gpu_devices": 0,
    "max_subagent_count": 1,
    "max_subagent_rounds": 1,
}

# Exact 10 private Parquet tables (§10)
PRIVATE_PARQUET_TABLES: Tuple[str, ...] = (
    "observation_trace",
    "wave_index",
    "subopportunity_index",
    "l4_common_age4",
    "l1_equal_weight",
    "arm_replay_index",
    "blind_feature_matrix",
    "me_l2_evidence",
    "fold_purge_index",
    "cluster_index",
)

PRIVATE_LOCAL_DIR_NAME: str = "private_local"
LOCAL_ONLY_NAMES: FrozenSet[str] = frozenset(
    {
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "ATTEMPT_LEDGER.jsonl",
        "INPUT_MANIFEST.json",
        "EXPOSURE.json",
        "BUDGET.json",
        "FOLD_PROOF.json",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "INCIDENT.md",
    }
)

CONTRACT_PUBLIC_FILES: FrozenSet[str] = frozenset(
    {
        "contract/POOL_CONTRACT.json",
        "contract/FEATURE_SCHEMA.json",
        "contract/CANDIDATE_REGISTRY.json",
        "contract/ALARM_CONTRACT.json",
        "contract/CLUSTER_CONTRACT.json",
        "contract/CALIBRATION_INTERFACE.json",
    }
)

EVIDENCE_PUBLIC_FILES: FrozenSet[str] = frozenset(
    {
        "evidence/summary.json",
        "evidence/audit.json",
        "evidence/checks.json",
        "evidence/capacity_summary.json",
        "evidence/identifiability.json",
        "evidence/conservation.json",
        "evidence/exposure_summary.json",
        "evidence/me_l2_profile.json",
        "evidence/wave_summary.json",
        "evidence/cluster_summary.json",
    }
)

PUBLIC_EXACT_FILES: FrozenSet[str] = (
    frozenset(
        {
            ".gitignore",
            "SCOPE.json",
            "REPORT.md",
            "commands.txt",
            "verify.py",
            "ARTIFACT_MANIFEST.json",
        }
    )
    | CONTRACT_PUBLIC_FILES
    | EVIDENCE_PUBLIC_FILES
)

EXTERNAL_REVIEW_NAMES: FrozenSet[str] = frozenset(
    {
        "REDTEAM_PRIOR_SEAL.json",
        "INDEPENDENT_REVIEW_LOCAL.md",
        "DELIVERY.json",
        f"{WORK_ORDER_ID}_REVIEW.zip",
    }
)

ALLOWED_ENGINEERING_VERDICTS: FrozenSet[str] = frozenset(
    {
        "ENGINEERING_PASS_PENDING_L3",
        "HOLD_DATA_QUALITY",
        "HOLD_RESOURCE",
        "REVISE_LOCAL",
        "INVALID",
    }
)

ALLOWED_CAPACITY_VERDICTS: FrozenSet[str] = frozenset(
    {"PASS_CAPACITY_GREEN", "PASS_CAPACITY_REVIEW", "HOLD_CAPACITY"}
)

ALLOWED_IDENTIFIABILITY_VERDICTS: FrozenSet[str] = frozenset(
    {"PASS_IDENTIFIABILITY", "HOLD_IDENTIFIABILITY"}
)

MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "C01_UPSTREAM_BASE30_INTEGRITY",
    "C02_BASE30_MA_ATR_PARITY",
    "C03_ZERO_DIRECT_MARKET_DATA_READS",
    "C04_ZERO_REAL_Y_AND_POST_2023",
    "C05_LAYER1_TO_4_CONSERVATION",
    "C06_FOUR_ARM_PAIRED_HASH_PARITY",
    "C07_L1_SUBOPP_EQUAL_WEIGHT_SUM",
    "C08_AGE4_NO_CARRYOVER_COOLDOWN",
    "C09_ME_L2_ZERO_CANDIDATE_POLLUTION",
    "C10_BASE30_ME_PULLBACK_QUIET_UNTOUCHED",
    "C11_10_PRIVATE_TABLES_COMMITTED",
    "C12_PROTECTED_OBJECTS_UNCHANGED",
    "C13_TIER_L_BUDGET_OK",
    "C14_CALIBRATION_INTERFACE_FROZEN",
)

# Exact pinned schemas for all 10 private_local/tables/*.parquet tables (§10)
PRIVATE_TABLE_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "observation_trace": {
        "schema_version": "D13_L2_OBSERVATION_TRACE_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id", "pullback_seq",
            "symbol", "contract_id", "segment_id", "d10_segment_seq",
            "direction", "direction_sign", "bar_idx_in_segment", "symbol_decision_bar_idx",
            "open_ts", "close_ts", "available_at", "year", "fold",
            "push_start_bar_idx", "push_end_bar_idx", "pullback_start_bar_idx", "pullback_age",
            "support_state", "wick_pierce_ma20", "wick_pierce_ma35",
            "recovered_push_close_on_bar", "timeout_on_bar",
            "a_price_push_at_p", "all_core_features_valid", "missing_core_feature_reason",
            "pi_core_small_denom", "pi_fan_small_denom", "order_perm_status",
            "l4_common_age4_eligible", "l4_common_age4_status",
        ),
        "dtypes": (
            "string", "string", "string", "int64",
            "string", "string", "string", "int64",
            "string", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "string",
            "int64", "int64", "int64", "int64",
            "string", "bool", "bool",
            "bool", "bool",
            "string", "bool", "string",
            "bool", "bool", "string",
            "bool", "string",
        ),
        "primary_key": ("sample_id",),
    },
    "wave_index": {
        "schema_version": "D13_L2_WAVE_INDEX_V1",
        "columns": (
            "causal_wave_key", "source_snapshot", "symbol", "contract_id", "segment_id", "d10_segment_seq",
            "direction", "direction_sign", "first_confirmed_push_bar_idx", "first_confirmed_push_bar_id",
            "first_confirmed_open_ts", "first_confirmed_close_ts", "first_confirmed_year", "first_confirmed_fold",
            "first_obs_close_ts", "first_obs_fold", "last_obs_close_ts", "last_obs_fold",
            "spans_multiple_folds", "wave_end_bar_idx", "wave_end_close_ts", "termination_reason",
            "n_subopportunities", "n_observations", "n_valid_observations", "n_l4_common_age4",
            "wave_cal_3d", "wave_cal_5d", "wave_cal_10d", "wave_cal_20d", "wave_cal_30d",
            "wave_td_3d", "wave_td_5d", "wave_td_10d", "wave_td_20d", "wave_td_30d",
            "wave_sync_30d_compat",
        ),
        "dtypes": (
            "string", "string", "string", "string", "string", "int64",
            "string", "int64", "int64", "string",
            "int64", "int64", "int64", "string",
            "int64", "string", "int64", "string",
            "bool", "int64", "int64", "string",
            "int64", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "int64",
            "int64",
        ),
        "primary_key": ("causal_wave_key",),
    },
    "subopportunity_index": {
        "schema_version": "D13_L2_SUBOPPORTUNITY_INDEX_V1",
        "columns": (
            "subopportunity_id", "causal_wave_key", "pullback_seq",
            "symbol", "contract_id", "segment_id", "d10_segment_seq",
            "direction", "direction_sign",
            "push_start_bar_idx", "push_end_bar_idx", "pullback_start_bar_idx",
            "s0_close_ts", "s0_year", "s0_fold",
            "push_fan_score_mean_w8", "push_b_fan_ok_share_w8",
            "push_o20_35_mean_w8", "push_o50_60_mean_w8",
            "a_price_push_at_p", "n_obs_bars", "n_valid_obs_bars",
            "max_age_reached", "end_reason", "reached_age4",
            "l4_common_status", "l4_common_sample_id",
        ),
        "dtypes": (
            "string", "string", "int64",
            "string", "string", "string", "int64",
            "string", "int64",
            "int64", "int64", "int64",
            "int64", "int64", "string",
            "float64", "float64",
            "float64", "float64",
            "string", "int64", "int64",
            "int64", "string", "bool",
            "string", "string",
        ),
        "primary_key": ("subopportunity_id",),
    },
    "l4_common_age4": {
        "schema_version": "D13_L2_L4_COMMON_AGE4_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id",
            "symbol", "contract_id", "segment_id", "d10_segment_seq",
            "direction", "direction_sign", "bar_idx_in_segment", "symbol_decision_bar_idx",
            "open_ts", "close_ts", "available_at", "year", "fold",
            "pullback_age", "weight_uniform", "weight_wave_equal",
            "m0_valid", "m1_unordered_valid", "m1_l2_01_valid", "m1_l2_02_valid",
            "l2_01_order_active", "l2_02_order_active",
            "h4_same_contract_ok", "h8_same_contract_ok", "h12_same_contract_ok",
            "h16_same_contract_ok", "h20_same_contract_ok",
            "h4_dom_window_ok", "h8_dom_window_ok", "h12_dom_window_ok",
            "h16_dom_window_ok", "h20_dom_window_ok",
        ),
        "dtypes": (
            "string", "string", "string",
            "string", "string", "string", "int64",
            "string", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "string",
            "int64", "float64", "float64",
            "bool", "bool", "bool", "bool",
            "bool", "bool",
            "bool", "bool", "bool",
            "bool", "bool",
            "bool", "bool", "bool",
            "bool", "bool",
        ),
        "primary_key": ("sample_id",),
    },
    "l1_equal_weight": {
        "schema_version": "D13_L2_L1_EQUAL_WEIGHT_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id",
            "symbol", "contract_id", "segment_id", "direction", "direction_sign",
            "symbol_decision_bar_idx", "close_ts", "year", "fold", "pullback_age",
            "subopp_valid_endpoint_count", "subopp_equal_weight",
            "m0_valid", "m1_unordered_valid", "m1_l2_01_valid", "m1_l2_02_valid",
            "h8_same_contract_ok", "h12_same_contract_ok",
            "h8_dom_window_ok", "h12_dom_window_ok",
        ),
        "dtypes": (
            "string", "string", "string",
            "string", "string", "string", "string", "int64",
            "int64", "int64", "int64", "string", "int64",
            "int64", "float64",
            "bool", "bool", "bool", "bool",
            "bool", "bool",
            "bool", "bool",
        ),
        "primary_key": ("sample_id",),
    },
    "arm_replay_index": {
        "schema_version": "D13_L2_ARM_REPLAY_INDEX_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id",
            "symbol", "contract_id", "segment_id", "direction", "direction_sign",
            "bar_idx_in_segment", "symbol_decision_bar_idx",
            "open_ts", "close_ts", "available_at", "year", "fold", "pullback_age",
            "in_l4_common_age4",
            "h4_same_contract_ok", "h8_same_contract_ok", "h12_same_contract_ok",
            "h16_same_contract_ok", "h20_same_contract_ok",
            "h8_dom_window_ok", "h12_dom_window_ok",
        ),
        "dtypes": (
            "string", "string", "string",
            "string", "string", "string", "string", "int64",
            "int64", "int64",
            "int64", "int64", "int64", "int64", "string", "int64",
            "bool",
            "bool", "bool", "bool",
            "bool", "bool",
            "bool", "bool",
        ),
        "primary_key": ("sample_id",),
    },
    "blind_feature_matrix": {
        "schema_version": "D13_L2_BLIND_FEATURE_MATRIX_V1",
        "columns": (
            "sample_id", "symbol", "close_ts", "fold", "pullback_age_int",
            "all_core_features_valid", "order_perm_status",
        ) + ALL_MATRIX_FEATURE_COLUMNS_67,
        "dtypes": (
            "string", "string", "int64", "string", "int64",
            "bool", "string",
        ) + tuple("float64" for _ in ALL_MATRIX_FEATURE_COLUMNS_67),
        "primary_key": ("sample_id",),
    },
    "me_l2_evidence": {
        "schema_version": "D13_L2_ME_EVIDENCE_V1",
        "columns": (
            "sample_id", "symbol", "close_ts", "fold", "pullback_age",
            "me_pullback_quiet_l2_v1", "me_pullback_quiet_l2_reason",
            "r_push_median_ticks", "r_pb_median_ticks", "q_pb_ratio", "push_r_ge_2_share",
            "base30_me_bg", "base30_me_local", "base30_me_local_quiet_in_active_bg",
            "base30_me_bg_dormant", "base30_me_limit_lock_status", "base30_me_limit_lock_direction",
            "base30_conflict_code", "base30_me_pullback_quiet_preserved",
            "atr14_raw", "atr14_safe", "atr14_safe_floor_hit", "atr60_raw",
            "cost_1t_over_atr14_raw", "cost_2t_over_atr14_raw",
            "relay_tier", "ma300_solo_without_ma600",
            "l3_ma120_168_ready", "l3_aligned_with_dir", "l3_v120", "l3_v168", "l3_g120_168",
            "l4_ma300_ready", "l4_ma600_ready", "l4_ma300_600_ready", "l4_aligned_with_dir",
            "l4_v300", "l4_v600", "l4_g300_600", "l3_l4_missing_reason",
        ),
        "dtypes": (
            "string", "string", "int64", "string", "int64",
            "string", "string",
            "float64", "float64", "float64", "float64",
            "float64", "float64", "string",
            "string", "string", "string",
            "string", "string",
            "float64", "float64", "bool", "float64",
            "float64", "float64",
            "string", "bool",
            "bool", "string", "float64", "float64", "float64",
            "bool", "bool", "bool", "string",
            "float64", "float64", "float64", "string",
        ),
        "primary_key": ("sample_id",),
    },
    "fold_purge_index": {
        "schema_version": "D13_L2_FOLD_PURGE_INDEX_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id",
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at", "fold_id",
            "wave_first_confirmed_fold", "wave_spans_folds",
            "in_l4_common_age4",
            "h4_same_contract_ok", "h4_same_contract_status",
            "h8_same_contract_ok", "h8_same_contract_status",
            "h12_same_contract_ok", "h12_same_contract_status",
            "h16_same_contract_ok", "h16_same_contract_status",
            "h20_same_contract_ok", "h20_same_contract_status",
            "h8_dom_window_ok", "h8_dom_window_status",
            "h12_dom_window_ok", "h12_dom_window_status",
            "purge_boundary_status_h12",
        ),
        "dtypes": (
            "string", "string", "string",
            "string", "string", "string", "int64",
            "int64", "int64", "int64", "string",
            "string", "bool",
            "bool",
            "bool", "string",
            "bool", "string",
            "bool", "string",
            "bool", "string",
            "bool", "string",
            "bool", "string",
            "bool", "string",
            "string",
        ),
        "primary_key": ("sample_id",),
    },
    "cluster_index": {
        "schema_version": "D13_L2_CLUSTER_INDEX_V1",
        "columns": (
            "sample_id", "causal_wave_key", "subopportunity_id",
            "symbol", "close_ts", "fold", "in_l4_common_age4",
            "obs_cal_day_idx", "obs_trading_day_idx", "obs_trading_date",
            "wave_cal_3d", "wave_cal_5d", "wave_cal_10d", "wave_cal_20d", "wave_cal_30d",
            "wave_td_3d", "wave_td_5d", "wave_td_10d", "wave_td_20d", "wave_td_30d",
            "wave_sync_30d_compat",
            "obs_cal_3d", "obs_cal_5d", "obs_cal_10d", "obs_cal_20d", "obs_cal_30d",
            "obs_td_3d", "obs_td_5d", "obs_td_10d", "obs_td_20d", "obs_td_30d",
            "obs_sync_30d_compat",
        ),
        "dtypes": (
            "string", "string", "string",
            "string", "int64", "string", "bool",
            "int64", "int64", "string",
            "int64", "int64", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "int64",
            "int64",
            "int64", "int64", "int64", "int64", "int64",
            "int64", "int64", "int64", "int64", "int64",
            "int64",
        ),
        "primary_key": ("sample_id",),
    },
}
