"""Frozen contract constants, upstream SHA-256 anchors, 6-prefix & 67-column specs,
seed derivation with zero-collision audit, and SCOPE/contract builders for D13-L2-STEP3A-ENTRY30-01 V1.0.

Pure Python 3.9+ standard library ONLY. Zero host paths.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, FrozenSet, List, Set, Tuple

from .canonical import canonical_sha256

# §0 Work order identity & Git anchors
WORK_ORDER_ID: str = "D13-L2-STEP3A-ENTRY30-01"
VERSION: str = "V1.0"
STAGE: str = "LC5-EVO-D1.3_STEP_3A"
PROTOCOL_VERSION: str = "LC5-EVO-D1.3-D13-L2-STEP3A-ENTRY30-01-V1.0"
STATUS_TAG: str = "ISSUED_UPON_ZPJ_DISPATCH"
ISSUANCE_AUTHORITY: str = "ZPJ_DISPATCH_TO_LOCAL_ANTIGRAVITY"
RESEARCH_SCOPE: str = "STEP_3A_G1_ENTRY_RANKING"
HYPOTHESIS_FAMILY: str = "L_STAGE2_ORDERED_RECOVERY"
PRIMARY_ENDPOINT: str = "WORLD_CLOSE_H8_CLEAN_ADVANCE"
WORKSPACE_REL: str = "work/evo_d13_l2_step3a_entry30_v1/"

BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"
REQUIRED_PARENT_SHA: str = "47ca702526c544ab4f2bb36a32afcf687ad6def9"
UPSTREAM_CAL30_V3_SHA: str = "47ca702526c544ab4f2bb36a32afcf687ad6def9"
UPSTREAM_CLOSEOUT_SHA: str = "cfaf055de8765e09481fe5cf651ba0bee134f782"
UPSTREAM_CAL30_V2_SHA: str = "dc19c278fe41f8d9b4de9c7c15e788ff904e8710"
UPSTREAM_CAL30_V1_SHA: str = "b680affc439be91589f14c59332125cd77e6ca86"
UPSTREAM_POOL30_SHA: str = "62f38b71a84b923383ae3490d700ceeaf7048885"
UPSTREAM_BASE30_SHA: str = "793570cac9fa92edc8080dc7888913a70034a4e0"
GOVERNANCE_D13_SHA: str = "33cc5e0680829b9f6b587690ad78e023f7e94f4e"

SCIENTIFIC_TRIAL_UID: str = "D13-L2-STEP3A-ENTRY30-01-TKT01"
RESERVED_LEDGER_TRIAL_IDS: Tuple[int, int] = (437, 438)
LEDGER_FROZEN_LINES: int = 345
LEDGER_FROZEN_MAX_TRIAL_ID: int = 436
LEDGER_FROZEN_SHA256: str = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
NOW_MD_LINES: int = 21
NOW_MD_BYTES: int = 4716
NOW_MD_SHA256: str = "c3c0d527c6026aa6c784c1dc9ed1a8e19bad73a89b78417ced4edacddf4cfc31"

# Seed namespaces & historical protocol hashes (§4 A06)
SEED_NAMESPACE: str = "D13-L2-STEP3A-ENTRY30-01"
CAL30_V3_SEED_NAMESPACE: str = "LC5-D13-L2-CAL30-V3-SCOPE"
CAL30_V2_SEED_NAMESPACE: str = "LC5-D13-L2-CAL30-V2"
CAL30_V1_SEED_NAMESPACE: str = "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"
W23_P1_SEED_NAMESPACE: str = "LC5-EVO-D1.2.1-W23-P1-V1"
UPSTREAM_V3_PROTOCOL_HASH: str = "a32b9e7c2c1478083d4f7a549ca3e1c0a0293ac27f6108d6513b3432f83f6b07"
UPSTREAM_V2_PROTOCOL_HASH: str = "0b651312f94c6a2dba56da1618b43b7cc9a2787b347c30a3adfec2ecbc5b79a4"
UPSTREAM_V1_PROTOCOL_HASH: str = "43be045cff1efc751d5e1767eba02ed6bf62ccf803e48a1cf14cc63374ab338f"
GENESIS_PREV_SHA256: str = "0" * 64

# Domain, timeframe, horizon, and model constants (§0, §1, §2.3, §5, §7, §8)
UNIVERSE: str = "D10"
D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p",
    "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
TIMEFRAME_MINUTES: int = 30
BAR_SECONDS_30M: int = 1800
HORIZON_BARS: int = 8
PURGE_BUFFER_BARS: int = 4
MATURITY_BARS: int = 12
CANDIDATE_AGE: int = 4
U_MULT: float = 1.0
D_MULT: float = 1.0
PRICE_SCALE: int = 10000
ATR60_PERIOD: int = 60
ATR60_INT_SCALE: int = PRICE_SCALE * ATR60_PERIOD  # 600,000
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_START_2016_SHANGHAI_SEC: int = 1451606400
D_CUTOFF_SHANGHAI_SEC: int = 1704067200
D_CUTOFF_UTC_SEC: int = 1704038400

YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
INNER_VAL_YEARS: Tuple[int, ...] = (2018, 2019)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
ALL_VAL_YEARS: Tuple[int, ...] = (2018, 2019, 2020, 2021, 2022, 2023)
YEAR_START_SHANGHAI: Dict[int, int] = {
    2016: 1451606400, 2017: 1483228800, 2018: 1514764800, 2019: 1546300800,
    2020: 1577836800, 2021: 1609459200, 2022: 1640995200, 2023: 1672531200,
    2024: 1704067200,
}

# Frozen upstream empirical anchors (§4 A02)
UPSTREAM_ACTIVE_SEGMENTS: int = 331
UPSTREAM_BASE30_ACTIVE_BARS: int = 211602
UPSTREAM_AGE4_ALL_EVENTS: int = 6558
UPSTREAM_OUTER_AGE4_RAW: int = 3807
UPSTREAM_OUTER_H8_CLEAN: int = 3781
UPSTREAM_OUTER_H12_CLEAN: int = 3776
UPSTREAM_OUTER_UNIQUE_WAVES: int = 2086
UPSTREAM_V3_FORMAL_CELLS: int = 5
UPSTREAM_V3_FORMAL_REPLICATES: int = 14000
INNER_BAR12_DIFF_MAX_ALLOWED: int = 25

EXPECTED_SIX_FOLD_ANCHORS: Dict[str, Dict[str, int]] = {
    "val_2018": {"train_n": 1191, "val_n": 719, "val_unique_waves": 412, "val_sym_5d_G": 333, "val_sync_5d_G": 70},
    "val_2019": {"train_n": 1915, "val_n": 830, "val_unique_waves": 470, "val_sym_5d_G": 393, "val_sync_5d_G": 71},
    "val_2020": {"train_n": 2745, "val_n": 840, "val_unique_waves": 465, "val_sym_5d_G": 384, "val_sync_5d_G": 71},
    "val_2021": {"train_n": 3589, "val_n": 995, "val_unique_waves": 537, "val_sym_5d_G": 440, "val_sync_5d_G": 70},
    "val_2022": {"train_n": 4587, "val_n": 961, "val_unique_waves": 548, "val_sym_5d_G": 443, "val_sync_5d_G": 70},
    "val_2023": {"train_n": 5557, "val_n": 980, "val_unique_waves": 536, "val_sym_5d_G": 438, "val_sync_5d_G": 70},
}

# Candidate arms & frozen 67 feature columns (§1.2, §4 A04)
CANDIDATE_SLOTS: Tuple[str, ...] = ("S1", "S2")
CANDIDATE_FAMILY_SIZE_M: int = 2
MODEL_ARM_NAMES: Tuple[str, ...] = ("M0", "M1_unordered", "M1_L2_01", "M1_L2_02")
FOUR_COMP_NAMES: Tuple[str, ...] = ("s1_X", "s1_Y", "s2_X", "s2_Y")
COMP_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("M1_L2_01", "M0"),
    ("M1_L2_01", "M1_unordered"),
    ("M1_L2_02", "M0"),
    ("M1_L2_02", "M1_unordered"),
)

M0_COLUMNS: Tuple[str, ...] = (
    "push_net_atr", "push_er_signed", "push_mae_atr", "pullback_depth_atr",
    "pullback_age", "close_rebound_atr", "last_close_change_atr", "atr14_over_atr60",
)
KINEMATIC_CHANNELS_8: Tuple[str, ...] = ("V3", "V5", "V10", "V20", "V35", "G3_5", "O3_5", "G20_35")
CHANNEL_STAT_SUFFIXES_6: Tuple[str, ...] = (
    "now", "mean_prev7", "std_prev7", "nonpos_share_prev7", "had_nonpos_prev7", "had_nonpos_now_pos",
)
M1_UNORDERED_COLUMNS: Tuple[str, ...] = (
    M0_COLUMNS
    + tuple(f"{ch}_{sfx}" for ch in KINEMATIC_CHANNELS_8 for sfx in CHANNEL_STAT_SUFFIXES_6)
    + ("pi_core_bounded", "pi_fan_bounded", "fast_recovered_core_intact_static")
)
SLOT_L2_01_COLUMNS: Tuple[str, ...] = (
    "lag35_order_excess", "fast_slope_trend_excess", "fast_core_lead_excess", "fast_positive_run_excess",
)
SLOT_L2_02_COLUMNS: Tuple[str, ...] = (
    "contraction_expansion_excess", "gap_velocity_trend_excess", "gap_vs_ma5_lag_excess", "gap_positive_run_excess",
)
ALL_ORDER_COLUMNS_8: Tuple[str, ...] = SLOT_L2_01_COLUMNS + SLOT_L2_02_COLUMNS
M1_L2_01_COLUMNS: Tuple[str, ...] = M1_UNORDERED_COLUMNS + SLOT_L2_01_COLUMNS
M1_L2_02_COLUMNS: Tuple[str, ...] = M1_UNORDERED_COLUMNS + SLOT_L2_02_COLUMNS
ALL_MATRIX_FEATURE_COLUMNS_67: Tuple[str, ...] = M1_UNORDERED_COLUMNS + ALL_ORDER_COLUMNS_8
assert len(M0_COLUMNS) == 8 and len(M1_UNORDERED_COLUMNS) == 59 and len(ALL_MATRIX_FEATURE_COLUMNS_67) == 67

# Model, alarm budgets, resampling & G0..G7 thresholds (§7, §8)
C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
PRIMARY_ALARM_BUDGET: float = 0.20
AUX_ALARM_BUDGETS: Tuple[float, ...] = (0.10, 0.30)
ALL_ALARM_BUDGETS: Tuple[float, ...] = (0.10, 0.20, 0.30)

DELTA_AUC: float = 0.010
BOOTSTRAP_B: int = 20000
RESAMPLE_MIN_VALID_SHARE: float = 0.95
HOLM_ALPHA: float = 0.05
HOLM_STEP1_ALPHA: float = 0.025
SLOT_SIM_ALPHA: float = 0.025
V1_LEGACY_BONF_ALPHA: float = 0.0125

PRIMARY_SYNC: str = "calendar_5d"
STRESS_SYNCS: Tuple[str, ...] = ("calendar_10d", "calendar_30d")
ALL_SYNC_SCHEMES: Tuple[str, ...] = ("calendar_5d", "calendar_10d", "calendar_30d")
CLUSTER_TRIPLETS: Dict[str, Tuple[str, str, str]] = {
    "calendar_5d": ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d"),
    "calendar_10d": ("causal_wave", "symbol_calendar_10d", "sync_calendar_10d"),
    "calendar_30d": ("causal_wave", "symbol_calendar_30d", "sync_calendar_30d"),
}
ALL_CLUSTER_SCHEMES: Tuple[str, ...] = (
    "causal_wave",
    "symbol_calendar_5d", "sync_calendar_5d",
    "symbol_calendar_10d", "sync_calendar_10d",
    "symbol_calendar_30d", "sync_calendar_30d",
)

G0_MIN_EVENTS_PER_FOLD: int = 500
G0_MIN_CLASS_PER_FOLD: int = 100
G0_MIN_WAVES_PER_OUTER_FOLD: int = 400
G0_MIN_SYM5D_GROUPS_PER_FOLD: int = 100
G4_BRIER_TOL: float = 0.0
G5_MIN_POS_YEARS: int = 3
G6_STRATUM_MIN_CLASS: int = 5
G6_WITHIN_RETENTION_MIN: float = 0.60
G6_MIN_POS_SYMBOLS: int = 6
G7_LOSO_RETENTION_MIN: float = 0.60
GATE_NAMES: Tuple[str, ...] = (
    "G0_SUPPORT",
    "G1_NOMINAL_HOLM",
    "G2_EFFECT_DELTA",
    "G3_SLOT_SIM_LCB025",
    "G4_BRIER",
    "G5_YEARLY",
    "G6_WITHIN",
    "G7_LOSO",
)

# Outcome states & sensitivity views (§5.5, §9)
OUTCOME_STATES: Tuple[str, ...] = (
    "CLEAN_ADVANCE",
    "EARLY_BREAKDOWN",
    "AMBIGUOUS_SAME_BAR",
    "UNRESOLVED_DRIFT",
    "CENSORED",
)
AMBIGUITY_VIEWS: Tuple[str, ...] = (
    "PRIMARY",
    "AMBIG_ALL_ZERO",
    "AMBIG_ALL_ONE",
    "EXCLUDE_AMBIG",
    "DECIDED_ONLY",
)
AMBIGUITY_FLIP_VIEWS: Tuple[str, ...] = ("AMBIG_ALL_ONE", "EXCLUDE_AMBIG", "DECIDED_ONLY")
CALIBRATION_BASE_RATE_ANCHORS: Tuple[float, ...] = (0.20, 0.35, 0.50)

# §10 fixed negative wording & §15.3 terminal enums & mandatory tail lock
STANDARD_NOT_ESTABLISHED_STATEMENT: str = (
    "在当前冻结 D10 × 30m × H8 × AGE4 母池、对称 1.0 ATR60 首达标尺与预登记正式检验条件下，"
    "未能建立达到预登记要求的 L-Stage2 有序均线恢复入场排序增量证据。"
)
VALID_ENGINEERING_VERDICTS: Tuple[str, ...] = (
    "ENGINEERING_PASS_PENDING_L3",
    "ENGINEERING_HOLD",
    "ENGINEERING_INVALID",
)
VALID_SCIENTIFIC_VERDICTS: Tuple[str, ...] = (
    "PRE_UNBLIND_HOLD",
    "PRE_UNBLIND_HOLD_H12_MISMATCH",
    "PRE_UNBLIND_HOLD_ENGINE_PARITY",
    "REAL_SUPPORT_INSUFFICIENT_HOLD",
    "G1_ENTRY_RANKING_PASS_S1_ONLY",
    "G1_ENTRY_RANKING_PASS_S2_ONLY",
    "G1_ENTRY_RANKING_PASS_BOTH",
    "G1_ENTRY_RANKING_NOT_ESTABLISHED",
    "LONG_BLOCK_REVERSAL_HOLD",
    "AMBIGUITY_DIRECTION_REVERSAL_HOLD",
    "INNER_H12_BOUNDARY_REVERSAL_HOLD",
    "POST_UNBLIND_ENGINEERING_HOLD",
    "INVALID",
)

FROZEN_UPSTREAM_STATUS: Dict[str, str] = {
    "cal30_v1": "CALIBRATION_FAIL",
    "cal30_v2": "CALIBRATION_FAIL",
    "cal30_02_closeout": "VERIFIED_PASS",
    "cal30_03_scope": "CALIBRATION_PASS",
    "cal30_03_scope_domain": "STEP_3A_G1_ENTRY_RANKING",
    "w23_p1": "CALIBRATION_FAIL",
    "w23_p2": "BLOCKED",
}

MANDATORY_TAIL_LOCK: Dict[str, str] = {
    "STEP_3B": "DEFERRED",
    "G2_FORMAL_PROMOTION": "NOT_AUTHORIZED",
    "X20_SHORT_WINDOW": "NOT_ISSUED",
    "EV03": "NOT_ISSUED",
    "EV21": "NOT_ISSUED",
    "EV30": "NOT_ISSUED",
    "NEXT": "NONE",
}

BUDGET_CAPS: Dict[str, Any] = {
    "compute_class": "L",
    "cpu_workers_max": 10,
    "blas_threads_per_worker": 1,
    "wall_hours_max": 12.0,
    "gpu_devices": 0,
    "bootstrap_B": BOOTSTRAP_B,
    "planned_scientific_tickets": 1,
    "planned_real_unblind_runs": 1,
    "max_subagent_count": 1,
    "max_subagent_rounds": 1,
}

# Frozen upstream & governance file SHA-256 locks (§2.1, §2.2, §4 A01)
UPSTREAM_FILE_ANCHORS: Dict[str, str] = {
    "NOW.md": NOW_MD_SHA256,
    "runs/evolution_ledger.jsonl": LEDGER_FROZEN_SHA256,
    "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md": "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447",
    "scripts/check_d121_public_whitelist.py": "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69",
    "e08_backtest/core_v1/FROZEN.sha256": "d38c22d0c89a88e6bd9775afae8cf9d06427c605ac5de89caa0c0868bb4b633b",
    "work/evo_d13_g0_base30_v1/DELIVERY.json": "75bddac2a191a7da8b4797de00dad4993883afd6f1a7df735bc37ac24a70ab87",
    "work/evo_d13_g0_base30_v1/ARTIFACT_MANIFEST.json": "2840640713d2c422a12ebd491a8c4e38e15adf5da25c55e968a3464bae94b527",
    "work/evo_d13_g0_base30_v1/evidence/audit.json": "ee9dadcc3ac408656622756b7328957445f17335b515e2d84dc6fbf0fb4e08e7",
    "work/evo_d13_g0_base30_v1/evidence/summary.json": "f099d87da851b3b94eadea915ef4b11bd2acb5710ebb810719344bdd5f487c97",
    "work/evo_d13_l2_pool30_v1/DELIVERY.json": "5caadd6bfcca453e296c7ea22f363085fa757b300904573d0c5644ecdd4b43f3",
    "work/evo_d13_l2_pool30_v1/ARTIFACT_MANIFEST.json": "a93ac24cc6577fe244f83b42843d37cc47ebd067c564c426f2a49baa0d8e08a5",
    "work/evo_d13_l2_pool30_v1/evidence/audit.json": "f439fa66c49c973238f66fe870fef5214527c75e580f9e65908ea8b2a9ea9ad0",
    "work/evo_d13_l2_pool30_v1/evidence/summary.json": "dacb18378de20a418ead5f6f2a435e83f1dd15688a223e27caf89706d42d52d9",
    "work/evo_d13_l2_cal30_v1/DELIVERY.json": "39c17b698facddfc7638778cfe174ab6f77383068a52edf78a5b77d988ffdacf",
    "work/evo_d13_l2_cal30_v1/ARTIFACT_MANIFEST.json": "3b7e567e830ef1e0a655dcbd63bbe8f5e003381772195c07f4e934c41f47dede",
    "work/evo_d13_l2_cal30_v2/DELIVERY.json": "8d8af538068155e7e9ce33a33270fb92066cd17f86eaced9667c2c7eb415add7",
    "work/evo_d13_l2_cal30_v2/ARTIFACT_MANIFEST.json": "e0888ec4588ab5c49b78948fd57c9ac1a385a5e9ae0e6cca8907fa7e213d3c5e",
    "work/evo_d13_l2_cal30_v2/src/cal_engine.py": "f6c9e6b8d77a3afc3fe81283520a35d910a7cb53ef9fcd75fd35579c9755921a",
    "work/evo_d13_l2_cal30_v2/src/binding.py": "a54a37581343061db83ac51a00b1923d9fe4501457ac0f7b7c3be7fb48cfd776",
    "work/evo_d13_l2_cal30_v2/src/stage_a_closeout.py": "58b4b70ce48540971ada47871c5d46a287980567035513894401c44c89b5b71a",
    "work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json": "08d886e1b2c9279b564adbccc2765538c860ab90f3408736c9889198e17d49fc",
    "work/evo_d13_l2_cal30_closeout_v1/ARTIFACT_MANIFEST.json": "7f84967d8bf749d1e192cd1ae3340fe834ef3ae3588593729167e4b2d78e50fb",
    "work/evo_d13_l2_cal30_scope_v3/DELIVERY.json": "d944ceef529b5d4409580adbccb307d88e07a962214575df8333f314f8f56811",
    "work/evo_d13_l2_cal30_scope_v3/ARTIFACT_MANIFEST.json": "a1f1bdf4718652c7314ddcd8f28fce381187605789e8ac0288542397b6820d1c",
    "work/evo_d13_l2_cal30_scope_v3/SCOPE.json": "3c8de4f65ee3a21af7a38df8f6682943c72a4c732054f57aa04d75bf3850d30b",
    "work/evo_d13_l2_cal30_scope_v3/evidence/summary.json": "7fab1238c13168138a953fd8d816f3f5ec006ee90217d1b0956e56544fa203f9",
}

E08_CORE_V1_FROZEN_FILES: Dict[str, str] = {
    "README.md": "f1d3f2bf9e7b48b3d5e8ec33218746af9c8f3b8bed78df5a027a5c7e771f68cf",
    "__init__.py": "6841054e96d54210dfc01d26ea92ffdf51cc8c73850986fe48de45dc69127434",
    "baselines.py": "f093621b609695ce982c9e8199e0cdc92234c134888cd4f7aff34470c24ba7a8",
    "data.py": "c94209a73d19e88ea0f29118f0377a22a89b864cf7e81a9c6c9c007072db4241",
    "features.py": "cfed0c0662bec2f387ee870376d1f98e38b886ed7b8583c888d4d4209dc77e61",
    "portfolio.py": "2a36cfa7fdba6f640435c4e65f315ef5f22c895ccc14c02e94fe7441c83f863e",
    "report.py": "73a71a2cdda895f87dff934167d2e75f8cff0e7bb6869706903e853b9e53042d",
    "sim.py": "3f14436bfb279290cc683a5c435bfd5f610cbb7b6f0cdfcd05ce1ce77e31461d",
    "tests/__init__.py": "f8f4d24b1886ee48256af08b2bb295d23446183ba85d6652fae9088e16c3ffff",
    "tests/test_core_v1.py": "0a80af54272fec0cd0f92759c240fd0a42a709cf0163b2fa3cc5d77b0abfb904",
    "timeline.py": "10ebfef0647d82477d13fa120c4ebca4ac8efb4cb889bc4175804e4635d3a42a",
}

BASE30_INPUT_MANIFEST_SHA256: str = "4a0e95f707d1d52105ac8857ef38988bf5da81988a0c3ce27d2fcbf7cc3faaf2"

# Frozen 10 POOL30 private Parquet commitments (§3.1)
UPSTREAM_POOL30_PARQUETS: Dict[str, Dict[str, Any]] = {
    "l4_common_age4": {
        "relative_path": "private_local/tables/l4_common_age4.parquet",
        "row_count": 6558, "column_count": 35,
        "physical_file_sha256": "88d5eba00010e2e4ab7ad7c740b04693432fdb4602687fe221755953a4a33731",
        "canonical_sha256": "b2bb305d75a171c98fc8a99c4ec0dedd5258bcad81791b7afebf909e8d2b175e",
        "schema_sha256": "8e9e63778da62ece0b1b2feb282b8f97734a7114b3d36b5ec77ff40ee8597dbe",
    },
    "blind_feature_matrix": {
        "relative_path": "private_local/tables/blind_feature_matrix.parquet",
        "row_count": 64510, "column_count": 74,
        "physical_file_sha256": "59d9d0f96a23c62219b67886f2d527ac3eabc4c39557e65dda54670dd66ba6bd",
        "canonical_sha256": "1ff3ef76321e4d56b65415eb3cb896391f0fac613fdacd5cef1ed4c7b0ebdf16",
        "schema_sha256": "af2ac85f7e395cee9ec9818cf0bdc9b27e4725e616847b22f463fa8827ae3c29",
    },
    "l1_equal_weight": {
        "relative_path": "private_local/tables/l1_equal_weight.parquet",
        "row_count": 64442, "column_count": 23,
        "physical_file_sha256": "447c3e74f503f5c34325ac084d3a0b68f5c423a184f8c92ec47bad8126430d61",
        "canonical_sha256": "5047758641a6db1b251f2751621851f932699dfcd442bb6187d0141cfe2a1ded",
        "schema_sha256": "11d8cad4d0fb55f546ea3d805bf0f0162a39f47ed72695b67e27c5780291f2e8",
    },
    "arm_replay_index": {
        "relative_path": "private_local/tables/arm_replay_index.parquet",
        "row_count": 64442, "column_count": 24,
        "physical_file_sha256": "7bd8f8160c97f70f39324f7976d37c7349501a15672448b33a2753fbce0cf904",
        "canonical_sha256": "12897cebce878aff0274898ec516ec9cd4b97b896ec9d144021525ed09fc0fa2",
        "schema_sha256": "40a8dfd4e5b5cfd3c6924d7a32e1c00205b13dd0ad5f3c595462def7ad5d6a7f",
    },
    "fold_purge_index": {
        "relative_path": "private_local/tables/fold_purge_index.parquet",
        "row_count": 64510, "column_count": 29,
        "physical_file_sha256": "62dcda12c08611558e3f69cd9fa7961c41aeb68bea806f628b30b9eaab08426f",
        "canonical_sha256": "e6a5b9f9a65a91508f1fca66b308b0ba826841308ef10f9ad4117dd986de0749",
        "schema_sha256": "60fe02d329767866702369a1b26d7204113f8f84d6923b375e36b96da87d9129",
    },
    "cluster_index": {
        "relative_path": "private_local/tables/cluster_index.parquet",
        "row_count": 64510, "column_count": 32,
        "physical_file_sha256": "18c3f10d351a506f150eecefe29874c22e45384a9b5e040752e57096db877420",
        "canonical_sha256": "854f3baf0a8ece32fe52fce24c7f0ada086e7206b8c19d63e725a3b3246445b0",
        "schema_sha256": "7d89a4ef40325ae19f86de2015ee21c0392b0a172423973c29763ab3c1e9990f",
    },
    "me_l2_evidence": {
        "relative_path": "private_local/tables/me_l2_evidence.parquet",
        "row_count": 64510, "column_count": 40,
        "physical_file_sha256": "c8011f150b1a92e5b7d5fd6ff382aa2eb8a7efc044d9a11c0a986fbdc6387144",
        "canonical_sha256": "494f407eba6381d5a5c8d70cd3f0b4de0f2544fd8d6714b35881a8414c96e091",
        "schema_sha256": "b0f1710c19d913b3dd31a7356dbff590da81993e5703a984d867bb7b1100cbcc",
    },
    "observation_trace": {
        "relative_path": "private_local/tables/observation_trace.parquet",
        "row_count": 64510, "column_count": 34,
        "physical_file_sha256": "fcc7afdfdcae8d7e01b22581e038e4d49f184e9d30e541203bf27de78ab60567",
        "canonical_sha256": "c2a59429b2dd024ab7ed58e3df1a70ba831c4a054ca4131e887bd3d27c6d24ce",
        "schema_sha256": "95f3e1b9467bc8efb857d960cfd88a5ac2507e2dca09706efdbc82ae8673aa80",
    },
    "subopportunity_index": {
        "relative_path": "private_local/tables/subopportunity_index.parquet",
        "row_count": 13203, "column_count": 27,
        "physical_file_sha256": "081a8de34859d204db439a9f836d1af7d2329f3e7a4b29855fcd5f375c755edd",
        "canonical_sha256": "15db2daaf9c0846a96ce1b20f2342ea95770e2ae1e592ee7a8e125e419667420",
        "schema_sha256": "b6fa68a098f41179bbb420931ddfb2c9899d17521c6b1fec26f1734bff332017",
    },
    "wave_index": {
        "relative_path": "private_local/tables/wave_index.parquet",
        "row_count": 4780, "column_count": 37,
        "physical_file_sha256": "a6669b12bed1097870d2fa560fb93d47a8b0299dc4515716861199c3a36ffd8a",
        "canonical_sha256": "48b12086cc52a48d5d905637538b029567d82e3c5337e21bcb040cb4e5284603",
        "schema_sha256": "3a42c9876b4bc477f6cef9b1cc9366021c77ad68e8c1ba39537b0f518f3b859b",
    },
}

# Frozen 10 BASE30 private Parquet commitments (§3.2)
UPSTREAM_BASE30_PARQUETS: Dict[str, Dict[str, Any]] = {
    "contract_segments": {
        "relative_path": "private_local/tables/contract_segments.parquet",
        "row_count": 331, "column_count": 24,
        "physical_file_sha256": "29cd932d2d3951c83b36d982e1592edd212a06a53c9659e34a5c4eb3034205ca",
        "canonical_sha256": "e28ad5e334894b63ef2848f2b826f296af63c9bab3dcb695b648df3a998d9149",
    },
    "decision_base": {
        "relative_path": "private_local/tables/decision_base.parquet",
        "row_count": 211602, "column_count": 21,
        "physical_file_sha256": "83ca4e738bff308b7ee8defbfa66db6fb7bc44dda840870a5cddafd3ba0c95d7",
        "canonical_sha256": "5e2cfe9e0b0afe3a90aed0e1aa0d4092bd39639ced723bae33870d3d24222989",
    },
    "expected_slots": {
        "relative_path": "private_local/tables/expected_slots.parquet",
        "row_count": 213444, "column_count": 14,
        "physical_file_sha256": "5e35f0b9ad039c0c35b7549a6df6daecd8681401a4b6a9bbf12158fe93ca1b11",
        "canonical_sha256": "f03717bb0c7059b5db026b939ebc040512ed6287e69853f996df5af8fdda4aa5",
    },
    "ma_availability": {
        "relative_path": "private_local/tables/ma_availability.parquet",
        "row_count": 211602, "column_count": 78,
        "physical_file_sha256": "d1dc7fdc709a1121dc1ef9d5831d6eaca35a13d059b8b50733ab1de61da84700",
        "canonical_sha256": "f68575456ea5b94467e702953c7850c5bc22cf669d466ea49c731da94d26abe0",
    },
    "maturity_index": {
        "relative_path": "private_local/tables/maturity_index.parquet",
        "row_count": 211602, "column_count": 39,
        "physical_file_sha256": "45e9d04127a1f36e89c62a421980a0713ba1653f0cc5db2f0cbe5ac15cba135e",
        "canonical_sha256": "7709441622dfd792ed937706899c8c0c67fd5f36e5f372bf371713a99822907d",
    },
    "me_raw_metrics": {
        "relative_path": "private_local/tables/me_raw_metrics.parquet",
        "row_count": 211602, "column_count": 36,
        "physical_file_sha256": "340459867af35f7f4bb8ad1f1dd70d057e4adfd6cd8e3e453c059b19a0c82872",
        "canonical_sha256": "07c280b695701949265543bb741cc6bc06343133bf6aae6932b59184f6b0f869",
    },
    "me_state_evidence": {
        "relative_path": "private_local/tables/me_state_evidence.parquet",
        "row_count": 211602, "column_count": 21,
        "physical_file_sha256": "c3ed7d3fd98386d3f6eb6d2d7c1707c28c6f22abd4b18c74a4c8a2f643403de1",
        "canonical_sha256": "ef8ac0bc9628bb3eff2b4887ea0058fd4c6c0b09ad207cac5ce2735bee84ed1e",
    },
    "observed_bars": {
        "relative_path": "private_local/tables/observed_bars.parquet",
        "row_count": 526968, "column_count": 21,
        "physical_file_sha256": "b443bdacad6068520eebf98eb6e560ee45c10be3068d80320592ba6d26d1772e",
        "canonical_sha256": "3040c839ac8d063812b39ed305d7e3e3d74c2384b3c02bbcebe35918909caefc",
    },
    "relay_events": {
        "relative_path": "private_local/tables/relay_events.parquet",
        "row_count": 403, "column_count": 16,
        "physical_file_sha256": "8aa16494c7dadec470c8aef2c3abff28fe253fed8c4768fd6abd264a4fd73c42",
        "canonical_sha256": "6504cce15e393f219a30f45018f0bb0ab262a5a712caf6f9890a39c9d4097b70",
    },
    "time_block_skeleton": {
        "relative_path": "private_local/tables/time_block_skeleton.parquet",
        "row_count": 211602, "column_count": 23,
        "physical_file_sha256": "d0ab72781e30769a0ec40f80159b24f17f31e0926e08489383904b0a53871b52",
        "canonical_sha256": "42b7a65984566bcc96737ceb955de7608d131e67d670df178d4f7654ce956bd0",
    },
}

# Exact public file layout (§4 A06, §15.1)
STATIC_CONTRACT_FILES: Tuple[str, ...] = (
    "contract/PREREGISTRATION.json",
    "contract/AUTHORIZATION.json",
    "contract/ENGINE_BINDING.json",
    "contract/FOLD_MEMBERSHIP_SEAL.json",
    "contract/LABEL_CONTRACT.json",
    "contract/DIAGNOSTIC_CONTRACT.json",
    "contract/SEED_REGISTRY.json",
)
CONTRACT_PUBLIC_FILES: Tuple[str, ...] = STATIC_CONTRACT_FILES + ("contract/STAGE_A_CLOSEOUT.json",)

EVIDENCE_PUBLIC_FILES: Tuple[str, ...] = (
    "evidence/stage_a_closeout.json",
    "evidence/upstream_binding.json",
    "evidence/engine_parity.json",
    "evidence/fold_capacity.json",
    "evidence/h12_maturity_audit.json",
    "evidence/prediction_seal_chain.json",
    "evidence/exposure_summary.json",
    "evidence/scientific_trial_receipt.json",
    "evidence/label_conservation.json",
    "evidence/child_ordering_summary.json",
    "evidence/g0_support.json",
    "evidence/auc_by_fold.json",
    "evidence/comparison_effects.json",
    "evidence/cluster_inference.json",
    "evidence/iut_holm.json",
    "evidence/gate_waterfall.json",
    "evidence/within_stratum.json",
    "evidence/loso.json",
    "evidence/long_block_sensitivity.json",
    "evidence/ambiguity_sensitivity.json",
    "evidence/inner_h12_strict_check.json",
    "evidence/calibration_diagnostic.json",
    "evidence/alarm_budget_diagnostic.json",
    "evidence/ignition_time_diagnostic.json",
    "evidence/initial_mae_diagnostic.json",
    "evidence/ordered_disagreement.json",
    "evidence/base_rate_interpretation.json",
    "evidence/nb_l3_cal30_03_01_closeout.json",
    "evidence/counterexamples.json",
    "evidence/resource_usage.json",
    "evidence/protected_snapshot.json",
    "evidence/tamper_test_summary.json",
    "evidence/checks.json",
    "evidence/audit.json",
    "evidence/summary.json",
)

SRC_PUBLIC_FILES: Tuple[str, ...] = (
    "src/__init__.py",
    "src/bundle.py",
    "src/canonical.py",
    "src/constants.py",
    "src/first_passage.py",
    "src/gates.py",
    "src/guard.py",
    "src/inference_adapter.py",
    "src/protected_snapshot.py",
    "src/render.py",
    "src/run_d13_l2_step3a_entry30_v1.py",
    "src/stage_a.py",
    "src/stage_b.py",
)

TESTS_PUBLIC_FILES: Tuple[str, ...] = (
    "tests/__init__.py",
    "tests/test_d13_l2_step3a_entry30_v1.py",
)

ROOT_MANIFEST_FILES: Tuple[str, ...] = (
    ".gitignore",
    "REPORT.md",
    "SCOPE.json",
    "commands.txt",
    "verify.py",
)

EXTERNAL_REVIEW_FILES: Tuple[str, ...] = (
    "ARTIFACT_MANIFEST.json",
    "DELIVERY.json",
    "REDTEAM_PRIOR_SEAL.json",
    "INDEPENDENT_REVIEW_LOCAL.md",
    f"{WORK_ORDER_ID}_REVIEW.zip",
)

MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "CHK01_STAGE_A_A01_A06_ZERO_Y_PASS",
    "CHK02_UPSTREAM_20_PARQUETS_AND_E08_CORE_LOCKED",
    "CHK03_H12_REAL_BAR_ISOLATION_VERIFIED",
    "CHK04_ENGINE_PARITY_LE_1E12",
    "CHK05_COUNTEREXAMPLES_T01_T30_AND_BOUNDS_PASS",
    "CHK06_PREDICTION_SEAL_CHAIN_BEFORE_LABEL_RELEASE",
    "CHK07_LABEL_CONSERVATION_AND_CHILD_ORDERING_INTACT",
    "CHK08_ONE_SHOT_TICKET_AND_LEDGER_FROZEN",
    "CHK09_NB_L3_CAL30_03_01_STRICT_MIRRORS_CLOSED",
    "CHK10_PROTECTED_ZERO_DRIFT",
    "CHK11_OFFLINE_PUBLIC_VERIFY_PASS",
    "CHK12_TAMPER_SUITE_PASS",
)


def derive_step3a_seed_payload(*, protocol_hash: str, stream_group: str, scheme_name: str, sub_id: str = "0") -> str:
    return "|".join([
        SEED_NAMESPACE,
        str(protocol_hash),
        SCIENTIFIC_TRIAL_UID,
        str(stream_group),
        str(scheme_name),
        str(sub_id),
    ])


def derive_step3a_seed_u64(*, protocol_hash: str, stream_group: str, scheme_name: str, sub_id: str = "0") -> int:
    raw = derive_step3a_seed_payload(
        protocol_hash=protocol_hash, stream_group=stream_group, scheme_name=scheme_name, sub_id=sub_id
    )
    return int.from_bytes(hashlib.sha256(raw.encode("utf-8")).digest()[:8], "big", signed=False)


def derive_step3a_seed_hex(*, protocol_hash: str, stream_group: str, scheme_name: str, sub_id: str = "0") -> str:
    raw = derive_step3a_seed_payload(
        protocol_hash=protocol_hash, stream_group=stream_group, scheme_name=scheme_name, sub_id=sub_id
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_all_step3a_seed_streams(protocol_hash: str) -> Dict[str, Dict[str, Any]]:
    streams: Dict[str, Dict[str, Any]] = {}
    groups = (
        ("STAGE_A_PARITY", ("PARITY_R0", "PARITY_R1", "PARITY_R2") + ALL_CLUSTER_SCHEMES),
        ("PRIMARY_FORMAL", ALL_CLUSTER_SCHEMES),
        ("INNER_BAR12_STRICT", ALL_CLUSTER_SCHEMES),
        ("AMBIG_ALL_ZERO", ALL_CLUSTER_SCHEMES),
        ("AMBIG_ALL_ONE", ALL_CLUSTER_SCHEMES),
        ("EXCLUDE_AMBIG", ALL_CLUSTER_SCHEMES),
        ("DECIDED_ONLY", ALL_CLUSTER_SCHEMES),
    )
    for grp, names in groups:
        for nm in names:
            key = f"{grp}::{nm}"
            streams[key] = {
                "stream_group": grp,
                "scheme_name": nm,
                "seed_u64": derive_step3a_seed_u64(protocol_hash=protocol_hash, stream_group=grp, scheme_name=nm),
                "seed_hex": derive_step3a_seed_hex(protocol_hash=protocol_hash, stream_group=grp, scheme_name=nm),
            }
    return streams


def verify_seed_zero_collision_vs_history(protocol_hash: str) -> Dict[str, Any]:
    """Verify all Step 3A seed u64s have 0 internal collisions and 0 collisions vs CAL30-V1/V2/V3/W23-P1."""
    streams = build_all_step3a_seed_streams(protocol_hash)
    s_u64: Set[int] = {int(v["seed_u64"]) for v in streams.values()}
    internal_coll = len(streams) - len(s_u64)

    def _h64(txt: str) -> int:
        return int.from_bytes(hashlib.sha256(txt.encode("utf-8")).digest()[:8], "big", signed=False)

    # Reconstruct representative historical DGP & bootstrap seed sets from public formulas
    v1_set: Set[int] = set()
    for dom in ("FORMAL", "CONFIRM_PRIMARY"):
        for env in ("N01", "N04", "N05B", "N10", "N13", "P01", "P05", "P06"):
            for r in range(2000):
                v1_set.add(_h64(f"{CAL30_V1_SEED_NAMESPACE}|{UPSTREAM_V1_PROTOCOL_HASH}|{dom}|{env}|{r}|DGP|NONE"))

    v2_set: Set[int] = set()
    for dom in ("FORMAL", "CONFIRM_5D"):
        for env in ("N01", "N04", "N05B", "N10", "N13", "P01", "P05", "P06"):
            for r in range(2000):
                v2_set.add(_h64("|".join([CAL30_V2_SEED_NAMESPACE, UPSTREAM_V2_PROTOCOL_HASH, dom, env, "0.3500", str(r), "DGP", "NONE", "0"])))

    v3_set: Set[int] = set()
    for cid, br, nrep in (
        ("SCOPE035:P01", "0.3500", 6000),
        ("SCOPE020:N10", "0.2000", 2000),
        ("SCOPE020:N13", "0.2000", 2000),
        ("SCOPE020:P05", "0.2000", 2000),
        ("SCOPE020:P06", "0.2000", 2000),
    ):
        for r in range(nrep):
            v3_set.add(_h64("|".join([CAL30_V3_SEED_NAMESPACE, UPSTREAM_V3_PROTOCOL_HASH, cid, br, str(r), "DGP", "NONE", "0"])))
        for sc in ALL_CLUSTER_SCHEMES:
            for b0 in range(0, nrep, 50):
                v3_set.add(_h64("|".join([CAL30_V3_SEED_NAMESPACE, UPSTREAM_V3_PROTOCOL_HASH, cid, br, str(b0), "BOOTSTRAP", sc, "0"])))

    w23_set: Set[int] = set()
    for dom in ("FORMAL", "CONFIRM_PRIMARY"):
        for env in ("N0", "N1", "N2", "N3", "P1", "P01"):
            for r in range(2000):
                w23_set.add(_h64(f"{W23_P1_SEED_NAMESPACE}|{dom}|{env}|B0|{r}"))

    distinct_ns = len({
        SEED_NAMESPACE, CAL30_V3_SEED_NAMESPACE, CAL30_V2_SEED_NAMESPACE,
        CAL30_V1_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE,
    }) == 5
    inter_v1 = len(s_u64.intersection(v1_set))
    inter_v2 = len(s_u64.intersection(v2_set))
    inter_v3 = len(s_u64.intersection(v3_set))
    inter_w23 = len(s_u64.intersection(w23_set))
    ok = distinct_ns and internal_coll == 0 and inter_v1 == 0 and inter_v2 == 0 and inter_v3 == 0 and inter_w23 == 0
    return {
        "seed_namespace": SEED_NAMESPACE,
        "protocol_hash": protocol_hash,
        "namespaces_distinct": distinct_ns,
        "total_streams": len(streams),
        "unique_u64_streams": len(s_u64),
        "internal_collision_count": internal_coll,
        "intersection_vs_cal30_v1": inter_v1,
        "intersection_vs_cal30_v2": inter_v2,
        "intersection_vs_cal30_v3": inter_v3,
        "intersection_vs_w23_p1": inter_w23,
        "zero_collision_verified": ok,
    }


def _build_base_contracts_without_seed_hash() -> Dict[str, Dict[str, Any]]:
    prereg = {
        "schema_version": "D13_L2_STEP3A_PREREGISTRATION_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
        "frozen_main_ledger_path": "runs/evolution_ledger.jsonl",
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "frozen_main_ledger_max_trial_id": LEDGER_FROZEN_MAX_TRIAL_ID,
        "frozen_main_ledger_sha256": LEDGER_FROZEN_SHA256,
        "reserved_preregistration_ledger_record_437": {
            "trial_id": 437,
            "source_run": "evo_d13_l2_step3a_entry30_v1",
            "protocol_id": PROTOCOL_VERSION,
            "git_base_sha": REQUIRED_PARENT_SHA,
            "family": "lc5_evo_d1_3_step3a_entry30",
            "track": "step3a_g1_entry_ranking_preregister",
            "revision": 0,
            "kind": "STEP3A_PREREGISTERED",
            "status": "PRE_REGISTERED_RESERVED_PENDING_GOVERNANCE_SYNC",
            "detail": {
                "work_order": WORK_ORDER_ID,
                "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
                "research_scope": RESEARCH_SCOPE,
                "primary_endpoint": PRIMARY_ENDPOINT,
                "universe": UNIVERSE,
                "timeframe_minutes": TIMEFRAME_MINUTES,
                "horizon_bars": HORIZON_BARS,
                "purge_buffer_bars": PURGE_BUFFER_BARS,
                "candidate_slots": list(CANDIDATE_SLOTS),
                "delta_auc": DELTA_AUC,
                "outer_scoring_folds": list(OUTER_VAL_YEARS),
                "planned_scientific_tickets": 1,
                "planned_real_unblind_runs": 1,
                "g2_formal_promotion": "NOT_AUTHORIZED",
                "step_3b": "DEFERRED",
            },
        },
        "reserved_terminal_ledger_id_438_note": (
            "Paired terminal ledger ID 438 is reserved for post-L3 governance sync only; "
            "runs/evolution_ledger.jsonl MUST remain untouched at 345 lines during this card."
        ),
        "unique_primary_question": (
            "On the frozen D10 x 30m x H8 x AGE4 common event pool (l4_common_age4.parquet), "
            "controlling for identical static MA geometry, historical magnitudes, and unordered statistics, "
            "does adding L-Stage2 ordered MA recovery features simultaneously improve outer-fold ranking "
            "(WORLD_CLOSE_H8_CLEAN_ADVANCE) over both M0 (8 cols) and M1_unordered (59 cols)?"
        ),
        "candidate_slots": {
            "S1": {"arm": "M1_L2_01", "feature_slices": ["[0,59)", "[59,63)"], "column_count": 63, "baselines": ["M0", "M1_unordered"]},
            "S2": {"arm": "M1_L2_02", "feature_slices": ["[0,59)", "[63,67)"], "column_count": 63, "baselines": ["M0", "M1_unordered"]},
        },
        "iut_null_hypothesis": "H_{0,s}: X_s <= 0 OR Y_s <= 0, where X_s=DeltaAUC(M1_s - M0), Y_s=DeltaAUC(M1_s - M1_unordered)",
        "non_rescue_clauses": [
            "NO_ADD_OR_DROP_CANDIDATE_SLOTS",
            "NO_RELAX_DELTA_0010",
            "NO_DROP_HARD_YEARS_OR_SYMBOLS",
            "NO_CHANGE_H8_U1_D1_AGE4",
            "NO_G2_OR_ALARM_HITRATE_SUBSTITUTION_FOR_G1",
            "NO_POST_UNBLIND_RESEED_OR_RETRAIN",
        ],
    }

    auth = {
        "schema_version": "D13_L2_STEP3A_AUTHORIZATION_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "status": STATUS_TAG,
        "issuance_authority": ISSUANCE_AUTHORITY,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "allowed_directory": WORKSPACE_REL,
        "real_y_authorized_after_stage_a_pass": True,
        "authorized_real_y_domain": "D10_L4_COMMON_AGE4_2016_2023_ONLY",
        "forbidden_domains": [
            "2024_A24", "T5_TRANSFER_SYMBOLS", "2025_OOT", "2026_VAULT",
            "MT4_EXTERNAL", "HAND_DRAWN_SAMPLES", "L1_EQUAL_WEIGHT_FULL_REAL_Y",
            "SHFE_AU_AG", "VOLUME_OI_TURNOVER",
        ],
        "upstream_commits": {
            "governance_d13": GOVERNANCE_D13_SHA,
            "base30": UPSTREAM_BASE30_SHA,
            "pool30": UPSTREAM_POOL30_SHA,
            "cal30_v1": UPSTREAM_CAL30_V1_SHA,
            "cal30_v2": UPSTREAM_CAL30_V2_SHA,
            "closeout": UPSTREAM_CLOSEOUT_SHA,
            "cal30_v3_scope": UPSTREAM_CAL30_V3_SHA,
        },
        "upstream_status_locks": dict(FROZEN_UPSTREAM_STATUS),
        "mandatory_tail_lock": dict(MANDATORY_TAIL_LOCK),
        "external_signature_fabricated": False,
        "authorization_provenance_note": (
            "Records exact ZPJ V1.0 dispatch work order protocol hash and parent commit anchor; "
            "no unissued external cryptographic signature text is fabricated."
        ),
    }

    engine_binding = {
        "schema_version": "D13_L2_STEP3A_ENGINE_BINDING_V1",
        "work_order": WORK_ORDER_ID,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v3_sha": UPSTREAM_CAL30_V3_SHA,
        "frozen_v2_engine_file": "work/evo_d13_l2_cal30_v2/src/cal_engine.py",
        "frozen_v2_engine_sha256": UPSTREAM_FILE_ANCHORS["work/evo_d13_l2_cal30_v2/src/cal_engine.py"],
        "frozen_v2_binding_sha256": UPSTREAM_FILE_ANCHORS["work/evo_d13_l2_cal30_v2/src/binding.py"],
        "frozen_v2_stage_a_sha256": UPSTREAM_FILE_ANCHORS["work/evo_d13_l2_cal30_v2/src/stage_a_closeout.py"],
        "e08_core_v1_frozen_sha256": UPSTREAM_FILE_ANCHORS["e08_backtest/core_v1/FROZEN.sha256"],
        "e08_core_v1_file_count": len(E08_CORE_V1_FROZEN_FILES),
        "v2_source_bytes_modified": 0,
        "formal_l4_path_eval_l1_and_arm": False,
        "c_grid": list(C_GRID),
        "selection_metric": "INNER_OOF_WAVE_WEIGHTED_BRIER",
        "selection_tol": 1e-15,
        "tie_break": "SMALLEST_C",
        "ordered_warm_start_from_m1_unordered": True,
        "calibration": "INNER_OOF_1D_PLATT_WITH_TBR_FALLBACK",
        "primary_alarm_budget": PRIMARY_ALARM_BUDGET,
        "auxiliary_alarm_budgets": list(AUX_ALARM_BUDGETS),
        "bootstrap_B": BOOTSTRAP_B,
        "resample_min_valid_share": RESAMPLE_MIN_VALID_SHARE,
        "primary_sync": PRIMARY_SYNC,
        "stress_syncs": list(STRESS_SYNCS),
        "cluster_triplets": {k: list(v) for k, v in CLUSTER_TRIPLETS.items()},
        "parity_fixture_count_min": 3,
        "parity_max_abs_tol": 1e-12,
        "parity_discrete_diff_max": 0,
    }

    fold_seal = {
        "schema_version": "D13_L2_STEP3A_FOLD_MEMBERSHIP_SEAL_V1",
        "work_order": WORK_ORDER_ID,
        "universe": list(D10_SYMBOLS),
        "l4_common_age4_total": UPSTREAM_AGE4_ALL_EVENTS,
        "outer_age4_raw": UPSTREAM_OUTER_AGE4_RAW,
        "outer_h8_clean": UPSTREAM_OUTER_H8_CLEAN,
        "outer_h12_clean": UPSTREAM_OUTER_H12_CLEAN,
        "outer_unique_waves": UPSTREAM_OUTER_UNIQUE_WAVES,
        "six_prefix_anchors": EXPECTED_SIX_FOLD_ANCHORS,
        "feature_columns": {
            "M0": list(M0_COLUMNS),
            "M1_unordered": list(M1_UNORDERED_COLUMNS),
            "M1_L2_01_increment": list(SLOT_L2_01_COLUMNS),
            "M1_L2_02_increment": list(SLOT_L2_02_COLUMNS),
            "total_frozen_columns": len(ALL_MATRIX_FEATURE_COLUMNS_67),
            "blind_tunable_geometry_slots": 0,
            "new_feature_columns": 0,
            "feature_reselection": 0,
        },
        "join_contract": {
            "pool30_primary_key": "sample_id",
            "pool30_consistency_keys": [
                "causal_wave_key", "subopportunity_id", "symbol", "contract_id",
                "segment_id", "d10_segment_seq", "bar_idx_in_segment",
                "symbol_decision_bar_idx", "direction_sign", "open_ts",
                "close_ts", "available_at", "year", "fold", "pullback_age",
            ],
            "base30_primary_key": ["symbol", "contract_id", "segment_id", "bar_idx_in_segment"],
            "l1_and_arm_replay_scoring_forbidden": True,
        },
        "h12_isolation_contract": {
            "outer_val_h12_bar_mismatch_max": 0,
            "outer_train_to_val_h12_bar_leak_max": 0,
            "cross_fold_wave_leak_max": 0,
            "cross_contract_stitching_max": 0,
            "inner_wallclock_vs_bar12_diff_max": INNER_BAR12_DIFF_MAX_ALLOWED,
            "inner_strict_check_name": "INNER_BAR12_STRICT_CHECK",
        },
    }

    label_contract = {
        "schema_version": "D13_L2_STEP3A_LABEL_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "endpoint": PRIMARY_ENDPOINT,
        "reference_price": "BASE30_DECISION_BASE_CLOSE_T0",
        "volatility_scale": "BASE30_ATR60_RAW_T0_CROSSCHECKED_WITH_POOL30_ME_L2",
        "atr14_safe_substitution_forbidden": True,
        "u": U_MULT,
        "d": D_MULT,
        "horizon_bars": HORIZON_BARS,
        "purge_buffer_bars": PURGE_BUFFER_BARS,
        "zero_slippage_zero_fee_world_close": True,
        "integer_precision": {
            "price_scale": PRICE_SCALE,
            "atr60_period": ATR60_PERIOD,
            "sum_tr60_int_formula": "round(atr60_raw * 600000)",
            "atr60_rel_tol": 1e-11,
            "favorable_touch_inequality": "60 * s * (F_int - P_int) >= sum_tr60_int",
            "adverse_touch_inequality": "60 * s * (P_int - D_int) >= sum_tr60_int",
            "open_gap_checked_first": True,
            "equality_counts_as_touch": True,
            "t0_own_high_low_excluded": True,
        },
        "rollover_continuity": {
            "same_contract_post_main_rolled_out_allowed": True,
            "cross_contract_stitching_forbidden": True,
            "no_h8_dom_window_extra_filter": True,
            "missing_bar_or_short_window_status": "CENSORED",
        },
        "child_ordering_contract": {
            "trigger": "FIRST_TOUCH_PARENT_BAR_OPEN_UNHIT_AND_BOTH_WALLS_HIT_ONLY",
            "source_manifest": "work/evo_d13_g0_base30_v1/private_local/INPUT_MANIFEST.json",
            "source_manifest_sha256": BASE30_INPUT_MANIFEST_SHA256,
            "allowed_columns": ["datetime", "open", "high", "low", "close"],
            "pushdown_utc_lt": D_CUTOFF_UTC_SEC,
            "reagg_ohlc_exact_int_match_required": True,
            "reagg_mismatch_action": "DATA_INTEGRITY_INVALID_HALT",
            "subbar_same_bar_double_touch_status": "AMBIGUOUS_SAME_BAR",
            "subsequent_bars_cannot_override_first_touch": True,
        },
        "states": list(OUTCOME_STATES),
        "primary_binary_mapping": {
            "CLEAN_ADVANCE": 1,
            "EARLY_BREAKDOWN": 0,
            "AMBIGUOUS_SAME_BAR": 0,
            "UNRESOLVED_DRIFT": 0,
            "CENSORED": None,
        },
        "ambiguity_views": list(AMBIGUITY_VIEWS),
        "ambiguity_direction_flip_views": list(AMBIGUITY_FLIP_VIEWS),
    }

    diag_contract = {
        "schema_version": "D13_L2_STEP3A_DIAGNOSTIC_CONTRACT_V1",
        "work_order": WORK_ORDER_ID,
        "all_diagnostics_tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "zero_model_retrain": True,
        "profiles": [
            "PROFILE_1_CALIBRATION_BRIER_BSS_DECILE_READONLY_COX",
            "PROFILE_2_EQUAL_ALARM_BUDGET_Q20_Q10_Q30_H8_COOLDOWN",
            "PROFILE_3_IGNITION_TIME_DUAL_DENOMINATOR_T1_TO_T8",
            "PROFILE_4_PREHIT_MAE_INTERVAL_AND_FULL_ALARM_PATH_MAE",
            "PROFILE_5_ORDERED_VS_UNORDERED_DISAGREEMENT_2X2_Q20",
        ],
        "cox_clip_eps": 1e-6,
        "cox_readonly_scorer_only": True,
        "base_rate_anchors": list(CALIBRATION_BASE_RATE_ANCHORS),
        "base_rate_linear_interpolation_forbidden": True,
    }

    return {
        "contract/PREREGISTRATION.json": prereg,
        "contract/AUTHORIZATION.json": auth,
        "contract/ENGINE_BINDING.json": engine_binding,
        "contract/FOLD_MEMBERSHIP_SEAL.json": fold_seal,
        "contract/LABEL_CONTRACT.json": label_contract,
        "contract/DIAGNOSTIC_CONTRACT.json": diag_contract,
    }


def compute_protocol_hash() -> str:
    return canonical_sha256(_build_base_contracts_without_seed_hash())


def build_static_contracts() -> Dict[str, Dict[str, Any]]:
    contracts = _build_base_contracts_without_seed_hash()
    proto = canonical_sha256(contracts)
    seed_audit = verify_seed_zero_collision_vs_history(proto)
    streams = build_all_step3a_seed_streams(proto)
    contracts["contract/SEED_REGISTRY.json"] = {
        "schema_version": "D13_L2_STEP3A_SEED_REGISTRY_V1",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": proto,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "seed_namespace": SEED_NAMESPACE,
        "payload_format": "SEED_NAMESPACE|protocol_hash|scientific_trial_uid|stream_group|scheme_name|sub_id",
        "post_run_reseed_forbidden": True,
        "zero_collision_audit": seed_audit,
        "streams": streams,
    }
    return contracts


def build_scope_dict(protocol_hash: str) -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_STEP3A_SCOPE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "stage": STAGE,
        "protocol_version": PROTOCOL_VERSION,
        "protocol_hash": protocol_hash,
        "status": STATUS_TAG,
        "issuance_authority": ISSUANCE_AUTHORITY,
        "branch": BRANCH_NAME,
        "parent_commit": REQUIRED_PARENT_SHA,
        "allowed_directory": WORKSPACE_REL,
        "research_scope": RESEARCH_SCOPE,
        "hypothesis_family": HYPOTHESIS_FAMILY,
        "primary_endpoint": PRIMARY_ENDPOINT,
        "universe": UNIVERSE,
        "timeframe_minutes": TIMEFRAME_MINUTES,
        "horizon_bars": HORIZON_BARS,
        "purge_buffer_bars": PURGE_BUFFER_BARS,
        "maturity_bars": MATURITY_BARS,
        "age": CANDIDATE_AGE,
        "u": U_MULT,
        "d": D_MULT,
        "delta_auc": DELTA_AUC,
        "candidate_slots": CANDIDATE_FAMILY_SIZE_M,
        "model_arms": len(MODEL_ARM_NAMES),
        "primary_alarm_budget": PRIMARY_ALARM_BUDGET,
        "auxiliary_alarm_budgets": list(AUX_ALARM_BUDGETS),
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "frozen_main_ledger_sha256": LEDGER_FROZEN_SHA256,
        "real_y_authorized_after_stage_a_pass": True,
        "authorized_real_y_domain": "D10_L4_COMMON_AGE4_2016_2023_ONLY",
        "formal_scoring_folds": list(OUTER_VAL_YEARS),
        "planned_scientific_tickets": 1,
        "planned_real_unblind_runs": 1,
        "upstream_status": dict(FROZEN_UPSTREAM_STATUS),
        "mandatory_tail_lock": dict(MANDATORY_TAIL_LOCK),
        "compute_budget": dict(BUDGET_CAPS),
    }
