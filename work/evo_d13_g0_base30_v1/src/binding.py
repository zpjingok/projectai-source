"""Frozen contract constants, D10 whitelist, parameters, and protocol bindings for D13-G0-BASE30-01.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

WORK_ORDER_ID: str = "D13-G0-BASE30-01"
CARD_ID: str = WORK_ORDER_ID
VERSION: str = "V1"
STAGE: str = "D1.3_STEP_1A"
SCOPE_TAG: str = "G0_BLIND_SHARED_FOUNDATION"
PROTOCOL_VERSION: str = "LC5-EVO-D1.3-D13-G0-BASE30-01-V1"
SANDBOX_REL: str = "work/evo_d13_g0_base30_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"
REQUIRED_PARENT_SHA: str = "33cc5e0680829b9f6b587690ad78e023f7e94f4e"

# Verbatim contract copies and their frozen SHA-256 digests
CLOSE_REL: str = "contract/D1_2_1_CLOSE.md"
ANTIGRAVITY_REL: str = "contract/D1_2_1_ANTIGRAVITY.md"
ADDENDUM_D13_REL: str = "contract/EVOLUTION_ADDENDUM_D1_3.md"

CLOSE_SHA256: str = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
ANTIGRAVITY_SHA256: str = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"
ADDENDUM_D13_SHA256: str = "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447"

# Protected governance baselines
NOW_MD_LINES: int = 34
NOW_MD_BYTES: int = 6130
NOW_MD_SHA256: str = "8d82b599ba2bef546769d877805d100c3862c73cb693ac73592aa5018c9907fd"
LEDGER_REL: str = "runs/evolution_ledger.jsonl"
LEDGER_FROZEN_LINES: int = 345
LEDGER_FROZEN_SHA256: str = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
HANDOFF_README_SHA256: str = "fe6a0fb22a63b0b3ce6f47b21e468e839e7d2fd1108ad8d21dc8846d2cf5dc0a"
DESIGN_CONV_SHA256: str = "af3d4e791be5d48575a11b9eccaccc5c34d5098686c80720d855b527482bcb9b"

# Frozen 01c reconciliation anchors
EXPECTED_D10_SYMBOL_COUNT: int = 10
EXPECTED_MAIN_SEGMENTS_COUNT: int = 331
EXPECTED_60M_ACTIVE_BARS: int = 107685
EXPECTED_60M_UNIQUE_ACTIVE_KEYS: int = 107685
EXPECTED_60M_DUPLICATE_ACTIVE_KEYS: int = 0
EXPECTED_60M_UNEXPLAINED_DIFFS: int = 0

# Frozen 01c per-symbol anchors (from read-only work/evo_ev01_01c_d10_v1)
EXPECTED_01C_SEGMENTS_BY_SYMBOL: Dict[str, int] = {
    "CZCE.OI": 25,
    "CZCE.SA": 13,
    "DCE.jm": 25,
    "DCE.lh": 13,
    "DCE.p": 25,
    "INE.sc": 63,
    "SHFE.ni": 62,
    "SHFE.ru": 25,
    "SHFE.sn": 57,
    "SHFE.sp": 23,
}
EXPECTED_01C_60M_ACTIVE_BY_SYMBOL: Dict[str, int] = {
    "CZCE.OI": 12375,
    "CZCE.SA": 5754,
    "DCE.jm": 12208,
    "DCE.lh": 2892,
    "DCE.p": 12208,
    "INE.sc": 13382,
    "SHFE.ni": 15096,
    "SHFE.ru": 11441,
    "SHFE.sn": 15092,
    "SHFE.sp": 7237,
}
FOLD_CALENDAR_DAYS: Dict[str, int] = {
    "train_2016_2019": 1461,
    "val_2020": 366,
    "val_2021": 365,
    "val_2022": 365,
    "val_2023": 365,
}
MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "C01_SEGMENTS_331",
    "C02_60M_REAGG_107685",
    "C03_60M_UNIQUE_KEYS_0_DUP",
    "C04_60M_ZERO_UNEXPLAINED_DIFF",
    "C05_01C_PER_SYMBOL_PARITY",
    "C06_30M_DECISION_0_DUP",
    "C07_EXPECTED_SLOTS_CONSERVATION",
    "C08_OBSERVED_BARS_CONSERVATION",
    "C09_ME_PULLBACK_QUIET_100PCT_DEFERRED",
    "C10_ZERO_POST_2023_EXPOSURE",
    "C11_10_PRIVATE_TABLES_COMMITTED",
    "C12_PROTECTED_OBJECTS_UNCHANGED",
    "C13_TIER_L_BUDGET_OK",
    "C14_GUARD_ZERO_UNEXPECTED_DENIALS",
)
SCOPE_REQUIRED_PERMISSION_KEYS: FrozenSet[str] = frozenset(
    {
        "allow_2024_a24",
        "allow_2025_2026",
        "allow_t5",
        "allow_gold_silver",
        "allow_mt4",
        "allow_handdrawn_strategy_v2",
        "allow_outcomes_y",
        "allow_volume_oi",
        "allow_index_splice",
        "allow_gpu",
        "allow_ledger_write",
        "allow_step_1b",
        "allow_step_2",
        "allow_w23_p2",
        "allow_outside_card_writes",
    }
)
REQUIRED_PUBLIC_PACKAGE_FILES: FrozenSet[str] = frozenset(
    {
        "REPORT.md",
        "SCOPE.json",
        "commands.txt",
        "verify.py",
        "contract/D1_2_1_ANTIGRAVITY.md",
        "contract/D1_2_1_CLOSE.md",
        "contract/EVOLUTION_ADDENDUM_D1_3.md",
        "evidence/audit.json",
        "evidence/checks.json",
        "evidence/summary.json",
        "src/__init__.py",
        "src/binding.py",
        "src/canonical.py",
        "src/d10_loader.py",
        "src/exact_math.py",
        "src/guard.py",
        "src/maturity_index.py",
        "src/me_engine.py",
        "src/package_bundle.py",
        "src/parquet_io.py",
        "src/protected_snapshot.py",
        "src/protocol_init.py",
        "src/render_report.py",
        "src/run_d13_base30.py",
        "src/session_agg.py",
        "src/time_blocks.py",
        "tests/__init__.py",
        "tests/test_d13_base30.py",
    }
)

# Time boundaries (project Shanghai wall-clock seconds & raw UTC seconds)
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_START_2016_SHANGHAI_SEC: int = 1451606400  # 2016-01-01 00:00:00 Shanghai wall-clock
D_CUTOFF_SHANGHAI_SEC: int = 1704067200      # 2024-01-01 00:00:00 Shanghai wall-clock
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
P_TRAIN_END_SHANGHAI_SEC: int = 1577836800   # 2020-01-01 00:00:00 Shanghai wall-clock
SYNC_30D_ORIGIN_SHANGHAI_SEC: int = 1451606400
SYNC_30D_WINDOW_SEC: int = 30 * 86400        # 2592000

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

# Frozen D10 market scope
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
FORBIDDEN_SYMBOLS_T5: FrozenSet[str] = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
FORBIDDEN_SYMBOLS_GOLD_SILVER: FrozenSet[str] = frozenset({"SHFE.au", "SHFE.ag"})

NIGHT_CLOSE_MINUTES_D10: Dict[str, Any] = {
    "CZCE.OI": 1380,
    "CZCE.SA": 1380,
    "DCE.jm": 1380,
    "DCE.lh": None,
    "DCE.p": 1380,
    "INE.sc": 150,
    "SHFE.ni": 60,
    "SHFE.ru": 1380,
    "SHFE.sn": 60,
    "SHFE.sp": 1380,
}

# Exact integer scaling
PRICE_SCALE: int = 10000
FEE_BUFFER_MULT: float = 1.03

# Decision years and folds
YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
YEAR_STRS: Tuple[str, ...] = tuple(str(y) for y in YEARS)
FOLD_NAMES: Tuple[str, ...] = ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)

# Complete 11-MA spectrum and 4-level readiness offsets
MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
MA_READINESS_OFFSETS: Dict[str, int] = {
    "ma_value_ready": 0,           # streak >= N
    "ma_history32_ready": 31,      # streak >= N + 31
    "ma_d1_history32_ready": 32,   # streak >= N + 32
    "ma_d2_history32_ready": 33,   # streak >= N + 33
}
MA_COVERAGE_HOLD_THRESHOLD: float = 0.60

MA_LAYERS: Dict[str, Tuple[int, ...]] = {
    "L1_FAST": (3, 5, 10),
    "L2_CORE": (20, 35, 50, 60),
    "L3_STRUCT": (120, 168),
    "L4_RIVER": (300, 600),
}
MA_PAIRS: Dict[str, Tuple[int, ...]] = {
    "P_3_5_10": (3, 5, 10),
    "P_20_35": (20, 35),
    "P_50_60": (50, 60),
    "P_120_168": (120, 168),
    "P_300_600": (300, 600),
}
# Relay ladder (highest -> lowest): MA300+MA600 -> MA120+MA168 -> MA50+MA60 -> MA20+MA35 -> MA3/5/10 -> UNKNOWN
RELAY_TIERS_DESC: Tuple[Tuple[str, Tuple[int, ...], int], ...] = (
    ("MA300_600", (300, 600), 5),
    ("MA120_168", (120, 168), 4),
    ("MA50_60", (50, 60), 3),
    ("MA20_35", (20, 35), 2),
    ("MA3_5_10", (3, 5, 10), 1),
)
RELAY_TIER_NAMES: Tuple[str, ...] = ("MA300_600", "MA120_168", "MA50_60", "MA20_35", "MA3_5_10", "UNKNOWN")
RELAY_TIER_RANK: Dict[str, int] = {
    "UNKNOWN": 0,
    "MA3_5_10": 1,
    "MA20_35": 2,
    "MA50_60": 3,
    "MA120_168": 4,
    "MA300_600": 5,
}

# Frozen ME public profile & ATR_safe parameters (Section 7.1 & Section 8)
ME_LOCAL_K: int = 5
ME_BG_B: int = 80
ME_ACTIVE_TICK_MIN: int = 2                # r >= 2
ME_DORMANT_NARROW_TICK_MAX: int = 2        # 0 <= r <= 2
ME_DORMANT_NARROW_RATIO_MIN_NUM: int = 9   # >= 0.90 (exact rational 9/10)
ME_DORMANT_NARROW_RATIO_MIN_DEN: int = 10
ME_DORMANT_NET_DISP_TICKS_MAX: int = 4     # <= 4 tick
ME_ACTIVE_BG_RATIO_MIN_NUM: int = 3        # >= 0.60 (exact rational 3/5)
ME_ACTIVE_BG_RATIO_MIN_DEN: int = 5
ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM: int = 1  # <= 0.50 (exact rational 1/2)
ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN: int = 2
ATR_SAFE_FLOOR_A_TICKS: int = 2            # a = 2
ATR_SAFE_FLOOR_B_NUM: int = 1              # b = 0.25 (exact rational 1/4)
ATR_SAFE_FLOOR_B_DEN: int = 4
ME_PULLBACK_QUIET_DEFERRED_VALUE: str = "UNKNOWN_DEFERRED_TO_STEP_1B"

# Pure-OHLC suspected limit-lock heuristic constants (100% additive-mirror & tick-scale invariant)
LOCK_RANGE_TICKS_MAX: int = 2
LOCK_ONSET_1BAR_ATR14_MULT: int = 3        # |C[t] - C[t-1]| >= max(3 * ATR14[t-1], 10 * tick)
LOCK_ONSET_1BAR_MIN_TICKS: int = 10
LOCK_ONSET_3BAR_ATR14_MULT: int = 4        # |C[t] - C[t-3]| >= max(4 * ATR14[t-1], 15 * tick)
LOCK_ONSET_3BAR_MIN_TICKS: int = 15
LOCK_ONSET_NO_ATR_MIN_TICKS: int = 20      # fallback during first 14 bars if r_t == 0
LOCK_CONT_BAND_TICKS: int = 2              # continuation band within 2 ticks of lock extreme

# Dual-calendar sync time block windows (Section 9.1)
TIME_BLOCK_WINDOWS: Tuple[int, ...] = (3, 5, 10, 20, 30)
TIME_BLOCK_CALENDARS: Tuple[str, ...] = ("calendar_day", "trading_day")
CONCENTRATION_TAG: str = "DESCRIPTIVE_CONCENTRATION_ONLY"
CONCENTRATION_DISCLAIMER: str = "NOT_EFFECTIVE_INDEPENDENT_SAMPLE_SIZE"

# Index-only maturity bounds (Section 9.3)
MATURITY_PRIMARY_HORIZONS: Tuple[int, ...] = (4, 8, 16, 32)
MATURITY_PURGE_BUFFER_BARS: int = 4
MATURITY_ALL_HORIZONS: Tuple[int, ...] = (4, 8, 12, 16, 20, 32, 36)

# Exact 10 private Parquet tables (Section 10)
PRIVATE_PARQUET_TABLES: Tuple[str, ...] = (
    "expected_slots",
    "observed_bars",
    "decision_base",
    "contract_segments",
    "ma_availability",
    "relay_events",
    "me_raw_metrics",
    "me_state_evidence",
    "time_block_skeleton",
    "maturity_index",
)

# Pinned exact schemas (schema_version, ordered columns, ordered dtypes, primary_key) for all 10 private Parquet tables
PRIVATE_TABLE_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "contract_segments": {
        "schema_version": "D13_CONTRACT_SEGMENTS_V1",
        "columns": (
            "d10_segment_seq", "symbol", "contract_id", "segment_id", "dom_start_date", "dom_end_date",
            "sub_minutes", "n_raw_rows_materialized", "n_observed_30m_bars", "n_own_pre_main_30m_bars",
            "n_own_pre_main_lt2016_30m_bars", "n_decision_30m_bars", "n_post_main_30m_bars",
            "n_active_60m_native", "n_active_60m_reagg", "n_active_60m_tail_1child",
            "n_unexplained_60m_diffs", "n_missing_td_gaps", "entry_relay_tier", "exit_relay_tier",
            "relay_upgrades", "relay_downgrades", "relay_re_ready", "contract_truncated_at_2024",
        ),
        "dtypes": (
            "int64", "string", "string", "string", "string", "string",
            "int64", "int64", "int64", "int64",
            "int64", "int64", "int64",
            "int64", "int64", "int64",
            "int64", "int64", "string", "string",
            "int64", "int64", "int64", "bool",
        ),
        "primary_key": ("d10_segment_seq",),
    },
    "decision_base": {
        "schema_version": "D13_DECISION_BASE_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "d10_segment_seq", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at", "year", "fold",
            "open", "high", "low", "close",
            "session_id", "intra_bucket_30m", "sub_bar_count", "streak_valid",
            "own_pre_main_bars_before_seg", "relay_tier", "me_pullback_quiet",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64",
            "int64", "int64", "int64", "int64", "string",
            "float64", "float64", "float64", "float64",
            "int64", "int64", "int64", "int64",
            "int64", "string", "string",
        ),
        "primary_key": ("symbol", "close_ts"),
    },
    "expected_slots": {
        "schema_version": "D13_EXPECTED_SLOTS_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "slot_id", "calendar_date", "session_kind",
            "slot_status", "reason_code", "is_observed", "bar_idx_in_segment",
            "open_ts", "close_ts", "session_id", "intra_bucket_30m",
        ),
        "dtypes": (
            "string", "string", "string", "string", "string", "string",
            "string", "string", "bool", "int64",
            "int64", "int64", "int64", "int64",
        ),
        "primary_key": ("symbol", "segment_id", "slot_id"),
    },
    "ma_availability": {
        "schema_version": "D13_MA_AVAILABILITY_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts",
            "year", "fold", "streak_valid", "ma300_solo_without_ma600", "relay_tier", "relay_tier_d2",
            "all_11_ma_value_ready", "all_11_ma_history32_ready", "all_11_ma_d1_history32_ready", "all_11_ma_d2_history32_ready",
            "ma3_ma_value_ready", "ma3_ma_history32_ready", "ma3_ma_d1_history32_ready", "ma3_ma_d2_history32_ready",
            "ma5_ma_value_ready", "ma5_ma_history32_ready", "ma5_ma_d1_history32_ready", "ma5_ma_d2_history32_ready",
            "ma10_ma_value_ready", "ma10_ma_history32_ready", "ma10_ma_d1_history32_ready", "ma10_ma_d2_history32_ready",
            "ma20_ma_value_ready", "ma20_ma_history32_ready", "ma20_ma_d1_history32_ready", "ma20_ma_d2_history32_ready",
            "ma35_ma_value_ready", "ma35_ma_history32_ready", "ma35_ma_d1_history32_ready", "ma35_ma_d2_history32_ready",
            "ma50_ma_value_ready", "ma50_ma_history32_ready", "ma50_ma_d1_history32_ready", "ma50_ma_d2_history32_ready",
            "ma60_ma_value_ready", "ma60_ma_history32_ready", "ma60_ma_d1_history32_ready", "ma60_ma_d2_history32_ready",
            "ma120_ma_value_ready", "ma120_ma_history32_ready", "ma120_ma_d1_history32_ready", "ma120_ma_d2_history32_ready",
            "ma168_ma_value_ready", "ma168_ma_history32_ready", "ma168_ma_d1_history32_ready", "ma168_ma_d2_history32_ready",
            "ma300_ma_value_ready", "ma300_ma_history32_ready", "ma300_ma_d1_history32_ready", "ma300_ma_d2_history32_ready",
            "ma600_ma_value_ready", "ma600_ma_history32_ready", "ma600_ma_d1_history32_ready", "ma600_ma_d2_history32_ready",
            "pair_P_3_5_10_val", "pair_P_3_5_10_d2", "pair_P_20_35_val", "pair_P_20_35_d2",
            "pair_P_50_60_val", "pair_P_50_60_d2", "pair_P_120_168_val", "pair_P_120_168_d2",
            "pair_P_300_600_val", "pair_P_300_600_d2",
            "layer_L1_FAST_val", "layer_L1_FAST_d2", "layer_L2_CORE_val", "layer_L2_CORE_d2",
            "layer_L3_STRUCT_val", "layer_L3_STRUCT_d2", "layer_L4_RIVER_val", "layer_L4_RIVER_d2",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64", "int64",
            "int64", "string", "int64", "bool", "string", "string",
        ) + ("bool",) * 66,
        "primary_key": ("symbol", "close_ts"),
    },
    "maturity_index": {
        "schema_version": "D13_MATURITY_INDEX_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_index", "open_ts", "close_ts",
            "available_at", "fold_id", "valid_slot_id",
            "rem_bars_same_contract_lt2024", "rem_bars_within_dom_window",
            "h4_same_contract_ok", "h4_same_contract_status", "h4_dom_window_ok", "h4_dom_window_status",
            "h8_same_contract_ok", "h8_same_contract_status", "h8_dom_window_ok", "h8_dom_window_status",
            "h12_same_contract_ok", "h12_same_contract_status", "h12_dom_window_ok", "h12_dom_window_status",
            "h16_same_contract_ok", "h16_same_contract_status", "h16_dom_window_ok", "h16_dom_window_status",
            "h20_same_contract_ok", "h20_same_contract_status", "h20_dom_window_ok", "h20_dom_window_status",
            "h32_same_contract_ok", "h32_same_contract_status", "h32_dom_window_ok", "h32_dom_window_status",
            "h36_same_contract_ok", "h36_same_contract_status", "h36_dom_window_ok", "h36_dom_window_status",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64", "int64",
            "int64", "string", "string", "int64", "int64",
        ) + ("bool", "string") * 14,
        "primary_key": ("symbol", "close_ts"),
    },
    "me_raw_metrics": {
        "schema_version": "D13_ME_RAW_METRICS_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts",
            "year", "fold", "r_ticks", "tr_raw", "atr14_raw", "atr60_raw",
            "cost_1t_over_atr14_raw", "cost_2t_over_atr14_raw",
            "me_local", "me_bg", "me_local_over_bg",
            "median_range_local_ticks", "median_range_bg_ticks", "median_range_ratio",
            "bg_r0_ratio", "bg_r1_ratio", "bg_r2_ratio", "bg_r_ge2_ratio", "bg_r0_to_2_ratio",
            "bg_net_disp_ticks", "bg_net_disp_atr60", "bg_lock_suspect_ratio", "local_lock_suspect_ratio",
            "consec_flat_or_quiet_bars", "atr14_pre_lock_ref", "atr14_safe_floor_f",
            "atr14_safe", "atr14_safe_floor_hit", "atr14_safe_status", "atr14_safe_floor_hit_streak",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64", "int64",
            "int64", "string",
        ) + ("float64",) * 21 + ("int64", "float64", "float64", "float64", "bool", "string", "int64"),
        "primary_key": ("symbol", "close_ts"),
    },
    "me_state_evidence": {
        "schema_version": "D13_ME_STATE_EVIDENCE_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts",
            "year", "fold", "data_quality_status", "data_missing_flag", "halt_flag",
            "me_limit_lock_status", "me_limit_lock_direction", "me_limit_lock_evidence_avail_ts",
            "me_bg_dormant", "me_bg_dormant_reason",
            "me_local_quiet_in_active_bg", "me_local_quiet_reason", "me_local_quiet_raw_numeric",
            "me_pullback_quiet", "conflict_code",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64", "int64",
            "int64", "string", "string", "bool", "bool",
            "string", "string", "int64",
            "string", "string",
            "string", "string", "bool",
            "string", "string",
        ),
        "primary_key": ("symbol", "close_ts"),
    },
    "observed_bars": {
        "schema_version": "D13_OBSERVED_BARS_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "d10_segment_seq", "bar_idx_in_segment",
            "open_ts", "close_ts", "available_at",
            "open", "high", "low", "close",
            "session_id", "intra_bucket_30m", "sub_bar_count",
            "is_partial_30m_tail", "valid_ohlc", "gap_break", "active_mask", "decision_eligible", "bar_role",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64",
            "int64", "int64", "int64",
            "float64", "float64", "float64", "float64",
            "int64", "int64", "int64",
            "bool", "bool", "bool", "bool", "bool", "string",
        ),
        "primary_key": ("d10_segment_seq", "bar_idx_in_segment"),
    },
    "relay_events": {
        "schema_version": "D13_RELAY_EVENTS_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "active_bar_offset",
            "open_ts", "close_ts", "event_type", "from_tier", "to_tier",
            "from_rank", "to_rank", "is_re_ready", "caused_by_gap_break",
            "caused_by_rollover", "ma300_solo_without_ma600",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64",
            "int64", "int64", "string", "string", "string",
            "int64", "int64", "bool", "bool",
            "bool", "bool",
        ),
        "primary_key": ("symbol", "segment_id", "bar_idx_in_segment", "event_type"),
    },
    "time_block_skeleton": {
        "schema_version": "D13_TIME_BLOCK_SKELETON_V1",
        "columns": (
            "symbol", "contract_id", "segment_id", "bar_idx_in_segment", "open_ts", "close_ts",
            "year", "fold", "cal_day_idx", "trading_date", "trading_day_idx", "trading_day_rule",
            "cal_3d", "cal_5d", "cal_10d", "cal_20d", "cal_30d",
            "td_3d", "td_5d", "td_10d", "td_20d", "td_30d", "sync_30d_compat",
        ),
        "dtypes": (
            "string", "string", "string", "int64", "int64", "int64",
            "int64", "string", "int64", "string", "int64", "string",
        ) + ("int64",) * 11,
        "primary_key": ("symbol", "close_ts"),
    },
}

REQUIRED_COMMANDS_LINES: Tuple[str, ...] = (
    "/usr/bin/python3 -I -B verify.py --public",
    "/usr/bin/python3 -I -B verify.py --tamper-test",
    "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
    "python3 scripts/check_d121_public_whitelist.py",
)

# Section 10 exact public file whitelist (forward-compatible with D1.2.1 + D1.3 contract)
PUBLIC_EXACT_FILES: FrozenSet[str] = frozenset(
    {
        "contract/D1_2_1_CLOSE.md",
        "contract/D1_2_1_ANTIGRAVITY.md",
        "contract/EVOLUTION_ADDENDUM_D1_3.md",
        "SCOPE.json",
        "REPORT.md",
        "commands.txt",
        "verify.py",
        "ARTIFACT_MANIFEST.json",
        "evidence/summary.json",
        "evidence/audit.json",
        "evidence/checks.json",
    }
)
EXTERNAL_REVIEW_NAMES: FrozenSet[str] = frozenset(
    {
        "REDTEAM_PRIOR_SEAL.json",
        "INDEPENDENT_REVIEW_LOCAL.md",
        "DELIVERY.json",
        f"{WORK_ORDER_ID}_REVIEW.zip",
    }
)
PRIVATE_LOCAL_DIR_NAME: str = "private_local"
LOCAL_ONLY_NAMES: FrozenSet[str] = frozenset(
    {
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "BUDGET.json",
        "ATTEMPT_LEDGER.jsonl",
        "INPUT_MANIFEST.json",
        "EXPOSURE.json",
        "FOLD_PROOF.json",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "PROTECTED_RECONCILE.json",
        "INCIDENT.md",
    }
)

# Compute tier L hard caps (Section 12)
BUDGET_CAPS_L: Dict[str, Any] = {
    "tier": "L",
    "wall_hours_max": 12.0,
    "cpu_parallel_max": 6,
    "cpu_core_hours_max": 72.0,
    "ram_peak_gib_max": 16.0,
    "temp_disk_peak_gib_max": 30.0,
    "private_retained_gib_max": 4.0,
    "gpu_devices": 0,
    "real_y": 0,
    "scientific_tickets": 0,
    "strategy_candidates": 0,
}

# DCE.p historical footnote (Section 4.1)
DCE_P_HISTORICAL_FOOTNOTE: Dict[str, Any] = {
    "incident_id": "INC-E01-S2-01",
    "symbol": "DCE.p",
    "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
    "source_ref": "shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md#L48",
    "dce_p_d_domain_eligible": True,
    "d13_g0_base30_new_post_2023_exposure": 0,
}

NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_labels",
    "real_class_counts",
    "real_base_rate",
    "real_power",
    "real_auc",
    "real_p_value",
    "real_pnl",
    "real_win_rate",
    "real_mfe",
    "real_mae",
)

FORBIDDEN_MARKET_COLUMNS: FrozenSet[str] = frozenset(
    {"volume", "open_interest", "close_oi", "oi", "amount", "turnover"}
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


def ts_to_shanghai_year(ts_shanghai: int) -> int:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(ts_shanghai), tz=_dt.timezone.utc).year


def ts_to_fold_name(ts_shanghai: int) -> str:
    yr = ts_to_shanghai_year(ts_shanghai)
    if 2016 <= yr <= 2019:
        return "train_2016_2019"
    if 2020 <= yr <= 2023:
        return f"val_{yr}"
    raise ValueError(f"OUT_OF_D_FOLD_YEAR:{yr}")
