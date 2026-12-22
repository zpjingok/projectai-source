"""Frozen contract constants, SHA-256 locks, 27-environment matrix, Stage B/C/D/E-F registries,
and public whitelists for D13-L2-CAL30-02 V1.0.

Pure Python 3.9+ standard library ONLY. Zero host paths.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

# Work order identity & Git/Governance anchors (§0.1)
WORK_ORDER_ID: str = "D13-L2-CAL30-02"
CARD_ID: str = WORK_ORDER_ID
TITLE: str = "LC5-EVO-D1.3_STEP_2_REV1"
VERSION: str = "V1.0"
STAGE: str = "LC5-EVO-D1.3_STEP_2_REV1"
PROTOCOL_VERSION: str = "LC5-EVO-D1.3-D13-L2-CAL30-02-V1.0"
SANDBOX_REL: str = "work/evo_d13_l2_cal30_v2"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"
SEED_NAMESPACE: str = "LC5-D13-L2-CAL30-V2"

REQUIRED_PARENT_SHA: str = "b680affc439be91589f14c59332125cd77e6ca86"
PREVIOUS_CAL30_SHA: str = "b680affc439be91589f14c59332125cd77e6ca86"
UPSTREAM_POOL30_SHA: str = "62f38b71a84b923383ae3490d700ceeaf7048885"
UPSTREAM_BASE30_SHA: str = "793570cac9fa92edc8080dc7888913a70034a4e0"
GOVERNANCE_D13_SHA: str = "33cc5e0680829b9f6b587690ad78e023f7e94f4e"

# Protected governance & upstream public file SHA-256 locks (§1.1, §1.3)
NOW_MD_LINES: int = 21
NOW_MD_BYTES: int = 4716
NOW_MD_SHA256: str = "c3c0d527c6026aa6c784c1dc9ed1a8e19bad73a89b78417ced4edacddf4cfc31"
LEDGER_REL: str = "runs/evolution_ledger.jsonl"
LEDGER_FROZEN_LINES: int = 345
LEDGER_FROZEN_SHA256: str = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
ADDENDUM_D13_REL: str = "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md"
ADDENDUM_D13_SHA256: str = "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447"
PUBLIC_WHITELIST_SCRIPT_REL: str = "scripts/check_d121_public_whitelist.py"
PUBLIC_WHITELIST_SCRIPT_SHA256: str = "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69"

UPSTREAM_POOL30_CARD_ID: str = "D13-L2-POOL30-01"
UPSTREAM_POOL30_REL: str = "work/evo_d13_l2_pool30_v1"
UPSTREAM_POOL30_DELIVERY_SHA256: str = "5caadd6bfcca453e296c7ea22f363085fa757b300904573d0c5644ecdd4b43f3"
UPSTREAM_POOL30_MANIFEST_SHA256: str = "a93ac24cc6577fe244f83b42843d37cc47ebd067c564c426f2a49baa0d8e08a5"
UPSTREAM_POOL30_SUMMARY_SHA256: str = "dacb18378de20a418ead5f6f2a435e83f1dd15688a223e27caf89706d42d52d9"
UPSTREAM_POOL30_CAL_IF_SHA256: str = "ca7740ce41c335f391047e9407bc0f12af5ef15038f8e52947f468b0e0bd21c3"
UPSTREAM_POOL30_AUDIT_SHA256: str = "f439fa66c49c973238f66fe870fef5214527c75e580f9e65908ea8b2a9ea9ad0"

UPSTREAM_CAL30_V1_CARD_ID: str = "D13-L2-CAL30-01"
UPSTREAM_CAL30_V1_REL: str = "work/evo_d13_l2_cal30_v1"
UPSTREAM_CAL30_V1_DELIVERY_SHA256: str = "39c17b698facddfc7638778cfe174ab6f77383068a52edf78a5b77d988ffdacf"
UPSTREAM_CAL30_V1_SCOPE_SHA256: str = "d3e47aad6eab1d6083b43f9ee4f4019f7a01b510e0f5a221ab2880f247aca858"
UPSTREAM_CAL30_V1_MANIFEST_SHA256: str = "3b7e567e830ef1e0a655dcbd63bbe8f5e003381772195c07f4e934c41f47dede"
UPSTREAM_CAL30_V1_SUMMARY_SHA256: str = "d55ed525e745432f8f26c818e90d565fdd4d0409bd648327d7be95d693b47609"
UPSTREAM_CAL30_V1_PROTOCOL_HASH: str = "43be045cff1efc751d5e1767eba02ed6bf62ccf803e48a1cf14cc63374ab338f"

# Frozen upstream POOL30 10 private Parquet commitments + schema hashes (§1.4, §10.3)
UPSTREAM_POOL30_PARQUETS: Dict[str, Dict[str, Any]] = {
    "arm_replay_index": {
        "relative_path": "private_local/tables/arm_replay_index.parquet",
        "row_count": 64442,
        "column_count": 24,
        "canonical_sha256": "12897cebce878aff0274898ec516ec9cd4b97b896ec9d144021525ed09fc0fa2",
        "physical_file_sha256": "7bd8f8160c97f70f39324f7976d37c7349501a15672448b33a2753fbce0cf904",
        "schema_sha256": "40a8dfd4e5b5cfd3c6924d7a32e1c00205b13dd0ad5f3c595462def7ad5d6a7f",
    },
    "blind_feature_matrix": {
        "relative_path": "private_local/tables/blind_feature_matrix.parquet",
        "row_count": 64510,
        "column_count": 74,
        "canonical_sha256": "1ff3ef76321e4d56b65415eb3cb896391f0fac613fdacd5cef1ed4c7b0ebdf16",
        "physical_file_sha256": "59d9d0f96a23c62219b67886f2d527ac3eabc4c39557e65dda54670dd66ba6bd",
        "schema_sha256": "af2ac85f7e395cee9ec9818cf0bdc9b27e4725e616847b22f463fa8827ae3c29",
    },
    "cluster_index": {
        "relative_path": "private_local/tables/cluster_index.parquet",
        "row_count": 64510,
        "column_count": 32,
        "canonical_sha256": "854f3baf0a8ece32fe52fce24c7f0ada086e7206b8c19d63e725a3b3246445b0",
        "physical_file_sha256": "18c3f10d351a506f150eecefe29874c22e45384a9b5e040752e57096db877420",
        "schema_sha256": "7d89a4ef40325ae19f86de2015ee21c0392b0a172423973c29763ab3c1e9990f",
    },
    "fold_purge_index": {
        "relative_path": "private_local/tables/fold_purge_index.parquet",
        "row_count": 64510,
        "column_count": 29,
        "canonical_sha256": "e6a5b9f9a65a91508f1fca66b308b0ba826841308ef10f9ad4117dd986de0749",
        "physical_file_sha256": "62dcda12c08611558e3f69cd9fa7961c41aeb68bea806f628b30b9eaab08426f",
        "schema_sha256": "60fe02d329767866702369a1b26d7204113f8f84d6923b375e36b96da87d9129",
    },
    "l1_equal_weight": {
        "relative_path": "private_local/tables/l1_equal_weight.parquet",
        "row_count": 64442,
        "column_count": 23,
        "canonical_sha256": "5047758641a6db1b251f2751621851f932699dfcd442bb6187d0141cfe2a1ded",
        "physical_file_sha256": "447c3e74f503f5c34325ac084d3a0b68f5c423a184f8c92ec47bad8126430d61",
        "schema_sha256": "11d8cad4d0fb55f546ea3d805bf0f0162a39f47ed72695b67e27c5780291f2e8",
    },
    "l4_common_age4": {
        "relative_path": "private_local/tables/l4_common_age4.parquet",
        "row_count": 6558,
        "column_count": 35,
        "canonical_sha256": "b2bb305d75a171c98fc8a99c4ec0dedd5258bcad81791b7afebf909e8d2b175e",
        "physical_file_sha256": "88d5eba00010e2e4ab7ad7c740b04693432fdb4602687fe221755953a4a33731",
        "schema_sha256": "8e9e63778da62ece0b1b2feb282b8f97734a7114b3d36b5ec77ff40ee8597dbe",
    },
    "me_l2_evidence": {
        "relative_path": "private_local/tables/me_l2_evidence.parquet",
        "row_count": 64510,
        "column_count": 40,
        "canonical_sha256": "494f407eba6381d5a5c8d70cd3f0b4de0f2544fd8d6714b35881a8414c96e091",
        "physical_file_sha256": "c8011f150b1a92e5b7d5fd6ff382aa2eb8a7efc044d9a11c0a986fbdc6387144",
        "schema_sha256": "b0f1710c19d913b3dd31a7356dbff590da81993e5703a984d867bb7b1100cbcc",
    },
    "observation_trace": {
        "relative_path": "private_local/tables/observation_trace.parquet",
        "row_count": 64510,
        "column_count": 34,
        "canonical_sha256": "c2a59429b2dd024ab7ed58e3df1a70ba831c4a054ca4131e887bd3d27c6d24ce",
        "physical_file_sha256": "fcc7afdfdcae8d7e01b22581e038e4d49f184e9d30e541203bf27de78ab60567",
        "schema_sha256": "95f3e1b9467bc8efb857d960cfd88a5ac2507e2dca09706efdbc82ae8673aa80",
    },
    "subopportunity_index": {
        "relative_path": "private_local/tables/subopportunity_index.parquet",
        "row_count": 13203,
        "column_count": 27,
        "canonical_sha256": "15db2daaf9c0846a96ce1b20f2342ea95770e2ae1e592ee7a8e125e419667420",
        "physical_file_sha256": "081a8de34859d204db439a9f836d1af7d2329f3e7a4b29855fcd5f375c755edd",
        "schema_sha256": "b6fa68a098f41179bbb420931ddfb2c9899d17521c6b1fec26f1734bff332017",
    },
    "wave_index": {
        "relative_path": "private_local/tables/wave_index.parquet",
        "row_count": 4780,
        "column_count": 37,
        "canonical_sha256": "48b12086cc52a48d5d905637538b029567d82e3c5337e21bcb040cb4e5284603",
        "physical_file_sha256": "a6669b12bed1097870d2fa560fb93d47a8b0299dc4515716861199c3a36ffd8a",
        "schema_sha256": "3a42c9876b4bc477f6cef9b1cc9366021c77ad68e8c1ba39537b0f518f3b859b",
    },
}

# Domain, horizons, & model family constants (§2, §3)
D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p",
    "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
INNER_VAL_YEARS: Tuple[int, ...] = (2018, 2019)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
ALL_VAL_YEARS: Tuple[int, ...] = (2018, 2019, 2020, 2021, 2022, 2023)
YEAR_START_SHANGHAI: Dict[int, int] = {
    2016: 1451606400, 2017: 1483228800, 2018: 1514764800, 2019: 1546300800,
    2020: 1577836800, 2021: 1609459200, 2022: 1640995200, 2023: 1672531200,
    2024: 1704067200,
}

# Upstream empirical anchors (§2.1, §2.2, §4.1)
UPSTREAM_ACTIVE_SEGMENTS: int = 331
UPSTREAM_BASE30_ACTIVE_BARS: int = 211602
UPSTREAM_AGE4_ALL_EVENTS: int = 6558
UPSTREAM_OUTER_AGE4_RAW: int = 3807
UPSTREAM_OUTER_H8_CLEAN: int = 3781
UPSTREAM_OUTER_H12_CLEAN: int = 3776
UPSTREAM_OUTER_FOLD_WAVE_SUM: int = 2086
UPSTREAM_R6_ANCHOR: Dict[str, Any] = {
    "joint_residual_rank": 8,
    "rank_l2_01_given_l2_02": 4,
    "rank_l2_02_given_l2_01": 4,
    "outer_corr_t02_t06_resid": 0.99878721,
    "outer_canonical_correlations": [0.99879766, 0.73186509, 0.10638045, 0.06021421],
}
EXPECTED_SIX_FOLD_ANCHORS: Dict[str, Dict[str, int]] = {
    "val_2018": {"val_n": 719, "val_unique_waves": 412, "val_sym_5d_G": 333, "val_sync_5d_G": 70},
    "val_2019": {"val_n": 830, "val_unique_waves": 470, "val_sym_5d_G": 393, "val_sync_5d_G": 71},
    "val_2020": {"val_n": 840, "val_unique_waves": 465, "val_sym_5d_G": 384, "val_sync_5d_G": 71},
    "val_2021": {"val_n": 995, "val_unique_waves": 537, "val_sym_5d_G": 440, "val_sync_5d_G": 70},
    "val_2022": {"val_n": 961, "val_unique_waves": 548, "val_sym_5d_G": 443, "val_sync_5d_G": 70},
    "val_2023": {"val_n": 980, "val_unique_waves": 536, "val_sym_5d_G": 438, "val_sync_5d_G": 70},
}

PRIMARY_HORIZON: int = 8
PURGE_BUFFER: int = 4
BAR_SECONDS_30M: int = 1800
U_MULT: float = 1.0
D_MULT: float = 1.0
REFERENCE_SCALE: str = "ATR60_T0"
CANDIDATE_FAMILY_SIZE_M: int = 2
BLIND_TUNABLE_GEOMETRY_SLOTS: int = 0
DELTA: float = 0.010
TWO_DELTA: float = 0.020
DIAGNOSTIC_MDE_LEVELS: Tuple[float, ...] = (0.0125, 0.0150)
INJECTION_MAX_ABS_ERR: float = 0.001  # 0.1 * delta
BASE_RATE_MAX_ABS_ERR: float = 0.015  # pre-registered base-rate realization tolerance (§6.2)
ZERO_ARM_MAX_ABS_BIAS: float = 0.003
EFF_MAX_UPPER_BIAS: float = 0.003
ALARM_BUDGET_Q: float = 0.20
COMMON_ANCHOR_AGE: int = 4
R2_RECOVERY_SPEC_NAME: str = "RIGHT_CENSORED_CAUSAL_RECOVERY_LEAD_V1"

# Comparison arms fixed order (§3.1)
FOUR_ARM_NAMES: Tuple[str, ...] = ("s1_X", "s1_Y", "s2_X", "s2_Y")

# L2 Logistic Regression & Revised Multiplicity parameters (§2.4, §3.4, §3.5)
C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
IRLS_TOL: float = 1e-8
IRLS_MAX_ITERS: int = 40
RESAMPLE_B: int = 20000
RESAMPLE_MIN_VALID_SHARE: float = 0.95
HOLM_ALPHA: float = 0.05
SLOT_SIM_ALPHA: float = 0.025           # Revised §3.5: SLOT_MIN_INCREMENT_SIMULTANEOUS_95_LCB (0.05 / m, m=2)
V1_LEGACY_BONF_ALPHA: float = 0.0125    # Parallel V1 diagnostic ONLY (0.05 / 4)
SLOT_SIM_LCB_NAME: str = "SLOT_MIN_INCREMENT_SIMULTANEOUS_95_LCB"
SE_MAX_PLANNING: float = 0.00357
SE_MAX_SIMULTANEOUS: float = 0.00324

# Exact Wilson thresholds for N = 2,000 (§8.3, RC2_DECISIONS.md:58 P1-01)
FORMAL_N_PER_ENV: int = 2000
WILSON_Z: float = 1.95996398454
FWER_PASS_MAX: int = 126
FWER_HOLD_MAX: int = 173
FWER_FAIL_MIN: int = 174
COVERAGE_PASS_MIN: int = 1874
COVERAGE_HOLD_MIN: int = 1827
COVERAGE_FAIL_MAX: int = 1826
POWER_PASS_MIN: int = 1636
POWER_HOLD_MIN: int = 1565
POWER_FAIL_MAX: int = 1564

# Conditional Oracle contract (§6.7)
ORACLE_M: int = 1000
ORACLE_M_REF: int = 10000
ORACLE_RMSE_MAX_TOL: float = 0.00025
ORACLE_VALIDATION_REPS_PER_ENV: int = 20
ORACLE_VALIDATION_ENVS: Tuple[str, ...] = ("N01", "N02", "N08", "N08B", "N10", "N12", "N13", "P01", "P05", "P06", "BR020-P05")

# Base-rate stress contract (§6.2)
BASE_RATE_LEVELS: Dict[str, float] = {"BR020": 0.20, "BR035": 0.35, "BR050": 0.50}
DEFAULT_BASE_RATE: float = 0.35
STAGE_C_VAL_REPS: int = 1500
EQUAL_PARAM_DRIFT_REPS: int = 500

# Stage B Hard-Environment Bootstrap Parity (§5, §16.3)
PARITY_BF_B: int = 2000
PARITY_MAX_MEDIAN_P_DIFF: float = 0.005
PARITY_MAX_MEDIAN_LCB_DIFF: float = 0.0005
PARITY_MIN_DECISION_AGREEMENT: float = 0.985
PARITY_ENV_REPS: Tuple[Tuple[str, float, int], ...] = (
    ("N01", 0.35, 100),
    ("P01", 0.35, 100),
    ("N04", 0.35, 40),
    ("N05B", 0.35, 40),
    ("N08", 0.35, 40),
    ("N13", 0.35, 40),
    ("N14", 0.35, 40),
    ("P05", 0.35, 40),
    ("P06", 0.35, 40),
    ("P05", 0.20, 40),
    ("P06", 0.20, 40),
)
PARITY_TOTAL_REPS: int = sum(x[2] for x in PARITY_ENV_REPS)  # 560

# Cluster policy triplets (§3.3)
PRIMARY_SYNC: str = "calendar_5d"
FALLBACK_SYNC: str = "calendar_10d"
STRESS_SYNC: str = "calendar_30d"
CLUSTER_TRIPLETS: Dict[str, Tuple[str, ...]] = {
    "calendar_5d": ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d"),
    "calendar_10d": ("causal_wave", "symbol_calendar_10d", "sync_calendar_10d"),
    "calendar_30d": ("causal_wave", "symbol_calendar_30d", "sync_calendar_30d"),
}

# Complete G1 promotion gate constants (§3.6)
G1_MIN_EVENTS_PER_FOLD: int = 500
G1_MIN_WAVES_PER_OUTER_FOLD: int = 400
G1_MIN_GROUPS_PER_FOLD: int = 100
G1_MIN_CLASS_COUNT_PER_FOLD: int = 100
G1_BRIER_TOL: float = 0.0
G1_MIN_POS_YEARS: int = 3
G1_WITHIN_STRATUM_MIN_CLASS: int = 5
G1_WITHIN_RETENTION_MIN: float = 0.60
G1_MIN_POS_SYMBOLS: int = 6
G1_LOSO_RETENTION_MIN: float = 0.60
V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE: float = 0.80

# Stage A identifiability hard gates (§4.1)
IDENT_SVD_REL_TOL: float = 1e-10
IDENT_MIN_RESIDUAL_RANK: int = 2
IDENT_MIN_NONCONST_COLS: int = 2
IDENT_MIN_ACTIVE_ENDPOINTS: int = 100
IDENT_MIN_ACTIVE_SHARE: float = 0.10

# Stage D Zero-Discretion Feasibility Gates (§7)
DEV_N_PER_CELL: int = 1000
STAGE_D_NEW_CELLS_COUNT: int = 17
STAGE_D_NEW_REPLICATES: int = 17000
STAGE_D_REPORTED_CELLS_COUNT: int = 19
STAGE_D_COND_COV_MIN: int = 925    # out of 1,000, every arm independently
STAGE_D_NOM_POWER_MIN: int = 780   # out of 1,000, all 8 items independently (779 FAIL, 780 PASS)

# Feature column definitions (exact match to POOL30: 8 / 59 / 63 / 63)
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

assert len(M0_COLUMNS) == 8
assert len(M1_UNORDERED_COLUMNS) == 59
assert len(M1_L2_01_COLUMNS) == 63
assert len(M1_L2_02_COLUMNS) == 63

# 27 Formal Environment Matrix (§6.1: 25 preserved from V1 + N08B + N14B)
# All 27 environments have well-defined conditional truth (exact boundary for N05B, B2-A oracle for 26 E2E envs).
FORMAL_ENV_SPECS: Tuple[Dict[str, Any], ...] = (
    {"env_id": "N01", "name": "NULL_IID", "parent_ref": "N0", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N02", "name": "NULL_V3A_EXCHANGEABLE", "parent_ref": "Control-N3_v3A", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N03", "name": "NULL_UNORDERED_SMOOTH_NONLIN", "parent_ref": "N2", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N04", "name": "LFN_M0_ONLY", "parent_ref": "LFN_(2d,0)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N05A", "name": "E2E_U_NUISANCE_DRAG", "parent_ref": "E2E_NUISANCE_DRAG", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N05B", "name": "EXACT_PAIRED_MARGIN_0_2DELTA", "parent_ref": "ENGINE_BOUNDARY_(0,2d)", "category": "ENGINE_BOUNDARY_ONLY", "is_e2e": False, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "X_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N06", "name": "NULL_NEGATIVE_X", "parent_ref": "NEG_X_(-d,+d)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "NONE", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N07", "name": "NULL_NEGATIVE_Y", "parent_ref": "NEG_Y_(+d,-d)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "NONE", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N08", "name": "NULL_HETEROSKEDASTIC", "parent_ref": "HETEROSKEDASTIC", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N08B", "name": "NULL_EXACT_BINARY_CONDITIONAL", "parent_ref": "R8A_EXACT_BINARY_NULL", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N09", "name": "NULL_COMMON_SHOCK_10TD", "parent_ref": "N3_10TD", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N10", "name": "NULL_COMMON_SHOCK_20TD", "parent_ref": "N3_20TD", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N11", "name": "NULL_SAME_WAVE_R03", "parent_ref": "N1_R03", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N12", "name": "NULL_SAME_WAVE_R06", "parent_ref": "N1_R06", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N13", "name": "NULL_JOINT_STRESS", "parent_ref": "JOINT_STRESS", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N14", "name": "NULL_PARTIAL_FAMILY_S1_STRONG", "parent_ref": "PARTIAL_NULL_ORTHO_S1", "category": "PARTIAL_NULL", "is_e2e": True, "fwer_mode": "SLOT2_ONLY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "SLOT2_Y_ZERO", "target_s1": TWO_DELTA, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N14B", "name": "NULL_PARTIAL_FAMILY_S2_STRONG", "parent_ref": "R8B_PARTIAL_NULL_ORTHO_S2", "category": "PARTIAL_NULL", "is_e2e": True, "fwer_mode": "SLOT1_ONLY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "SLOT1_Y_ZERO", "target_s1": 0.0, "target_s2": TWO_DELTA, "has_dependence": False},
    {"env_id": "N15", "name": "NULL_V3B_CONDITIONAL_BASELINE", "parent_ref": "Control-N3_v3B", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": True},
    {"env_id": "N16", "name": "NULL_N2_STEP_UNORDERED_PROXY", "parent_ref": "N2_step", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N17", "name": "NULL_N4_ANNUAL_REGIME_DRIFT", "parent_ref": "N4_DRIFT", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "N18", "name": "NULL_P2_BASERATE_SCALE_ONLY", "parent_ref": "P2_SCALE", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0, "has_dependence": False},
    {"env_id": "P01", "name": "P1_DELTA", "parent_ref": "P1(delta)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NOMINAL_BOTH", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": DELTA, "has_dependence": False},
    {"env_id": "P02", "name": "P1_2DELTA", "parent_ref": "P1(2delta)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "FULL_G1_BOTH", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": TWO_DELTA, "has_dependence": False},
    {"env_id": "P03", "name": "P1_ASYM_SLOT1", "parent_ref": "ASYM_(2d,d)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "ASYM_S1_FULL_S2_NOM", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": DELTA, "has_dependence": False},
    {"env_id": "P04", "name": "P1_ASYM_SLOT2", "parent_ref": "ASYM_(d,2d)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "ASYM_S1_NOM_S2_FULL", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": TWO_DELTA, "has_dependence": False},
    {"env_id": "P05", "name": "P1_DELTA_JOINT_STRESS", "parent_ref": "P1(d)_STRESS", "category": "POSITIVE_STRESS", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "NOMINAL_BOTH", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": DELTA, "has_dependence": True},
    {"env_id": "P06", "name": "P1_2DELTA_JOINT_STRESS", "parent_ref": "P1(2d)_STRESS", "category": "POSITIVE_STRESS", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "coverage_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "power_mode": "FULL_G1_BOTH", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": TWO_DELTA, "has_dependence": True},
)
FORMAL_ENV_IDS: Tuple[str, ...] = tuple(e["env_id"] for e in FORMAL_ENV_SPECS)
FORMAL_ENV_MAP: Dict[str, Dict[str, Any]] = {e["env_id"]: e for e in FORMAL_ENV_SPECS}
assert len(FORMAL_ENV_SPECS) == 27

# MDE non-voting diagnostic environments (§3.2, §7.1, §7.6)
MDE_ENV_SPECS: Tuple[Dict[str, Any], ...] = (
    {"env_id": "P01_MDE0125", "base_env_id": "P01", "target_base_rate": 0.35, "target_s1": 0.0125, "target_s2": 0.0125, "is_voting": False, "execution_source": "STAGE_D_NEW_DEV_MDE"},
    {"env_id": "P05_MDE0125", "base_env_id": "P05", "target_base_rate": 0.35, "target_s1": 0.0125, "target_s2": 0.0125, "is_voting": False, "execution_source": "STAGE_D_NEW_DEV_MDE"},
    {"env_id": "P01_MDE0150", "base_env_id": "P01", "target_base_rate": 0.35, "target_s1": 0.0150, "target_s2": 0.0150, "is_voting": False, "execution_source": "STAGE_C_PREREGISTERED_REUSE_FIRST_1000"},
    {"env_id": "P05_MDE0150", "base_env_id": "P05", "target_base_rate": 0.35, "target_s1": 0.0150, "target_s2": 0.0150, "is_voting": False, "execution_source": "STAGE_C_PREREGISTERED_REUSE_FIRST_1000"},
)
MDE_ENV_IDS: Tuple[str, ...] = tuple(e["env_id"] for e in MDE_ENV_SPECS)
MDE_ENV_MAP: Dict[str, Dict[str, Any]] = {e["env_id"]: e for e in MDE_ENV_SPECS}

BASE_RATE_STRESS_ENV_IDS: Tuple[str, ...] = (
    "N04", "N05A", "N09", "N10", "N11", "N12", "N13", "P01", "P02", "P05", "P06",
)
assert len(BASE_RATE_STRESS_ENV_IDS) == 11

DEPENDENCE_AUDIT_ENV_IDS: Tuple[str, ...] = ("N09", "N10", "N11", "N12", "N13", "N15", "P05", "P06")
DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS: Tuple[str, ...] = ("N09", "N10", "N11", "N12", "N13", "P05", "P06")

# Stage D 19 reported cells (17 new DEV + 2 pre-registered Stage C reuse, §7.1)
STAGE_D_CELLS: Tuple[Dict[str, Any], ...] = (
    # 7 null & hard coverage (voting for D-GATE-1)
    {"cell_id": "N04", "env_id": "N04", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N05B", "env_id": "N05B", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N08", "env_id": "N08", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N08B", "env_id": "N08B", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N13", "env_id": "N13", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N14", "env_id": "N14", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "N14B", "env_id": "N14B", "target_base_rate": 0.35, "group": "NULL_AND_HARD_COVERAGE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    # 6 primary BR035 positive
    {"cell_id": "P01", "env_id": "P01", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": True},
    {"cell_id": "P02", "env_id": "P02", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    {"cell_id": "P03", "env_id": "P03", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": True},
    {"cell_id": "P04", "env_id": "P04", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": True},
    {"cell_id": "P05", "env_id": "P05", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": True},
    {"cell_id": "P06", "env_id": "P06", "target_base_rate": 0.35, "group": "PRIMARY_POSITIVE", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    # 2 low base-rate stress
    {"cell_id": "BR020-P05", "env_id": "P05", "target_base_rate": 0.20, "group": "LOW_BASERATE_STRESS", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": True},
    {"cell_id": "BR020-P06", "env_id": "P06", "target_base_rate": 0.20, "group": "LOW_BASERATE_STRESS", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV", "voting_coverage": True, "voting_power": False},
    # 2 MDE tier 1 (new DEV_MDE, non-voting)
    {"cell_id": "P01_MDE0125", "env_id": "P01_MDE0125", "target_base_rate": 0.35, "group": "MDE_TIER_1_NON_VOTING", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV_MDE", "voting_coverage": False, "voting_power": False},
    {"cell_id": "P05_MDE0125", "env_id": "P05_MDE0125", "target_base_rate": 0.35, "group": "MDE_TIER_1_NON_VOTING", "execution_mode": "STAGE_D_NEW_DEV", "seed_domain": "DEV_MDE", "voting_coverage": False, "voting_power": False},
    # 2 MDE tier 2 (pre-registered Stage C DGP_VALIDATE reuse, non-voting)
    {"cell_id": "P01_MDE0150", "env_id": "P01_MDE0150", "target_base_rate": 0.35, "group": "MDE_TIER_2_NON_VOTING", "execution_mode": "STAGE_C_PREREGISTERED_REUSE", "seed_domain": "DGP_VALIDATE", "voting_coverage": False, "voting_power": False},
    {"cell_id": "P05_MDE0150", "env_id": "P05_MDE0150", "target_base_rate": 0.35, "group": "MDE_TIER_2_NON_VOTING", "execution_mode": "STAGE_C_PREREGISTERED_REUSE", "seed_domain": "DGP_VALIDATE", "voting_coverage": False, "voting_power": False},
)
assert len(STAGE_D_CELLS) == 19
assert sum(1 for c in STAGE_D_CELLS if c["execution_mode"] == "STAGE_D_NEW_DEV") == 17
assert sum(1 for c in STAGE_D_CELLS if c["execution_mode"] == "STAGE_C_PREREGISTERED_REUSE") == 2

STAGE_D_POWER_GATE_ITEMS: Tuple[Tuple[str, str], ...] = (
    ("P01", "slot1"),
    ("P01", "slot2"),
    ("P03", "slot2"),
    ("P04", "slot1"),
    ("P05", "slot1"),
    ("P05", "slot2"),
    ("BR020-P05", "slot1"),
    ("BR020-P05", "slot2"),
)
assert len(STAGE_D_POWER_GATE_ITEMS) == 8

# Formal locked matrix (§8.1: 76 slots x 2,000 = 152,000 reps)
FORMAL_BASE_REPLICATES: int = 27 * FORMAL_N_PER_ENV      # 54,000
CONFIRM_REPLICATES: int = 27 * FORMAL_N_PER_ENV          # 54,000
BASE_RATE_020_REPLICATES: int = 11 * FORMAL_N_PER_ENV    # 22,000
BASE_RATE_050_REPLICATES: int = 11 * FORMAL_N_PER_ENV    # 22,000
FORMAL_TOTAL_SLOTS: int = 76
FORMAL_TOTAL_REPLICATES: int = 152000

# 14 Orthogonal Seed Domains (§9.1)
SEED_DOMAINS: Tuple[str, ...] = (
    "PARITY",
    "DGP_FIT",
    "DGP_VALIDATE",
    "EQUAL_PARAMETER_DRIFT",
    "CONDITIONAL_ORACLE",
    "CONDITIONAL_ORACLE_REF",
    "DEV",
    "DEV_MDE",
    "TIMING",
    "FORMAL",
    "CONFIRM_5D",
    "CONFIRM_10D",
    "BR020",
    "BR050",
)

# Budget Tier L & Stage D safety caps (§11.1)
BUDGET_CAPS_L: Dict[str, Any] = {
    "tier": "L",
    "wall_hours_max": 12.0,
    "stage_d_projected_wall_hours_max": 9.6,
    "cpu_parallel_max": 6,
    "cpu_core_hours_max": 72.0,
    "stage_d_projected_cpu_core_hours_max": 57.6,
    "ram_peak_gib_max": 16.0,
    "temporary_storage_gib_max": 30.0,
    "retained_private_storage_gib_max": 4.0,
    "gpu_devices": 0,
    "max_subagent_count": 1,
    "max_subagent_rounds": 1,
}

# Real-Y unmeasured fields (§1.5)
NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_labels",
    "real_binary_class_counts",
    "real_base_rate",
    "real_auc",
    "real_power",
    "real_p_value",
    "real_win_rate",
    "real_pnl",
    "real_mfe",
    "real_mae",
)

# Historical & downstream gates (§0.1)
FROZEN_DOWNSTREAM_GATES: Dict[str, str] = {
    "w23_p1": "CALIBRATION_FAIL",
    "w23_p2": "HARD_BLOCKED",
    "cal30_v1": "CALIBRATION_FAIL",
    "step_3": "NOT_ISSUED",
    "next": "NONE",
}

# Public file whitelists (§12: 14 contracts + 28 evidence)
PRIVATE_LOCAL_DIR_NAME: str = "private_local"
LOCAL_ONLY_NAMES: FrozenSet[str] = frozenset({
    "AUTHORIZATION.md", "PROTOCOL.json", "ATTEMPT_LEDGER.jsonl", "INPUT_MANIFEST.json",
    "EXPOSURE.json", "BUDGET.json", "PROTECTED_BEFORE.json", "PROTECTED_AFTER.json",
    "INCIDENT.md", "runtime_profile.json",
})
CONTRACT_PUBLIC_FILES: FrozenSet[str] = frozenset({
    "contract/MODEL_SELECTION.json",
    "contract/ESTIMAND_CONTRACT.json",
    "contract/MULTIPLICITY_CONTRACT.json",
    "contract/DGP_MATRIX.json",
    "contract/BASE_RATE_CONTRACT.json",
    "contract/CLUSTER_POLICY.json",
    "contract/RESAMPLING_CONTRACT.json",
    "contract/CONDITIONAL_ORACLE_CONTRACT.json",
    "contract/GATE_DEFINITION.json",
    "contract/DEV_SLOT_REGISTRY.json",
    "contract/FORMAL_SLOT_REGISTRY.json",
    "contract/EARLY_HOLD_CONTRACT.json",
    "contract/SEED_CONTRACT.json",
    "contract/UPSTREAM_HASH_CONTRACT.json",
})
EVIDENCE_PUBLIC_FILES: FrozenSet[str] = frozenset({
    "evidence/summary.json",
    "evidence/audit.json",
    "evidence/checks.json",
    "evidence/exposure_summary.json",
    "evidence/protected_snapshot.json",
    "evidence/parent_contract_traceability.json",
    "evidence/step1b_r1_r6_closeout.json",
    "evidence/upstream_pool30_hashes.json",
    "evidence/bootstrap_parity_stress.json",
    "evidence/injection_validation.json",
    "evidence/injection_by_base_rate.json",
    "evidence/conditional_oracle_validation.json",
    "evidence/conditional_coverage.json",
    "evidence/unconditional_coverage.json",
    "evidence/arm_variance_decomposition.json",
    "evidence/realized_dependence.json",
    "evidence/v3a_exchangeability.json",
    "evidence/multiplicity_audit.json",
    "evidence/nominal_power_decomposition.json",
    "evidence/mde_diagnostics.json",
    "evidence/dev_feasibility.json",
    "evidence/resource_feasibility.json",
    "evidence/seed_set_intersection.json",
    "evidence/cluster_attribution.json",
    "evidence/gate_waterfall.json",
    "evidence/wilson_results.json",
    "evidence/confirmation.json",
    "evidence/tamper_test_summary.json",
})
assert len(CONTRACT_PUBLIC_FILES) == 14
assert len(EVIDENCE_PUBLIC_FILES) == 28

PUBLIC_EXACT_FILES: FrozenSet[str] = (
    frozenset({".gitignore", "SCOPE.json", "REPORT.md", "commands.txt", "verify.py", "ARTIFACT_MANIFEST.json"})
    | CONTRACT_PUBLIC_FILES
    | EVIDENCE_PUBLIC_FILES
)
EXTERNAL_REVIEW_NAMES: FrozenSet[str] = frozenset({
    "REDTEAM_PRIOR_SEAL.json",
    "INDEPENDENT_REVIEW_LOCAL.md",
    "DELIVERY.json",
    f"{WORK_ORDER_ID}_REVIEW.zip",
})

ALLOWED_ENGINEERING_VERDICTS: FrozenSet[str] = frozenset({
    "ENGINEERING_PASS_PENDING_L3",
    "ENGINEERING_BLOCKED",
    "HOLD_IDENTIFIABILITY",
    "HOLD_CAPACITY",
    "HOLD_INJECTION_DRIFT",
    "HOLD_DGP_UNREALIZABLE",
    "V3A_EXCHANGEABILITY_HOLD",
    "HOLD_RESOURCE",
    "REVISE_LOCAL",
    "INVALID",
})
ALLOWED_CALIBRATION_VERDICTS: FrozenSet[str] = frozenset({
    "POWER_FEASIBILITY_HOLD",
    "COVERAGE_FEASIBILITY_HOLD",
    "RESOURCE_FEASIBILITY_HOLD",
    "CALIBRATION_PASS_5D_PRIMARY",
    "CALIBRATION_PASS_10D_FALLBACK",
    "CALIBRATION_HOLD",
    "FALLBACK_CONFIRMATION_HOLD",
    "HOLD_DEPENDENCE",
    "CALIBRATION_FAIL",
    "NOT_RUN_BLOCKED_PREFLIGHT",
})
ALLOWED_STAGE_D_VERDICTS: FrozenSet[str] = frozenset({
    "ENGINEERING_BLOCKED",
    "POWER_FEASIBILITY_HOLD",
    "COVERAGE_FEASIBILITY_HOLD",
    "RESOURCE_FEASIBILITY_HOLD",
    "GO_FORMAL",
})
ALLOWED_STAGE_A_VERDICTS: FrozenSet[str] = frozenset({
    "STAGE_A_PASS", "HOLD_IDENTIFIABILITY", "HOLD_CAPACITY",
})

MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "C01_UPSTREAM_SHA_AND_10_PARQUETS_VERIFIED",
    "C02_STAGE_A_R1_R6_CLOSEOUT_PASS",
    "C03_STAGE_B_BOOTSTRAP_PARITY_STRESS_PASS",
    "C04_STAGE_C_EQUAL_EFFECT_BASE_RATE_INJECTION_PASS",
    "C05_STAGE_C_V3A_EXCHANGEABILITY_PASS",
    "C06_STAGE_C_CONDITIONAL_ORACLE_VALIDATION_PASS",
    "C07_STAGE_D_FEASIBILITY_DECISION_DETERMINISTIC",
    "C08_SEED_SET_INTERSECTION_ZERO_COLLISION",
    "C09_FORMAL_LOCK_STORE_CONSISTENT_WITH_MODE",
    "C10_ZERO_REAL_Y_AND_FORBIDDEN_DOMAINS",
    "C11_PROTECTED_OBJECTS_ZERO_DRIFT",
    "C12_TIER_L_BUDGET_AND_1X1_SUBAGENT_CAP",
)
