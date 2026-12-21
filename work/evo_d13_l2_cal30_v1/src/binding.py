"""Frozen contract constants, SHA-256 locks, 25-environment matrix, and whitelists for D13-L2-CAL30-01.

Pure Python 3.9+ standard library ONLY. Zero host paths.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

# Work order identity & Git/Governance anchors (§1)
WORK_ORDER_ID: str = "D13-L2-CAL30-01"
CARD_ID: str = WORK_ORDER_ID
VERSION: str = "V1"
STAGE: str = "LC5-EVO-D1.3_STEP_2"
PROTOCOL_VERSION: str = "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"
SANDBOX_REL: str = "work/evo_d13_l2_cal30_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"

REQUIRED_PARENT_SHA: str = "62f38b71a84b923383ae3490d700ceeaf7048885"
REQUIRED_PARENT_PARENT_SHA: str = "db26f24605f7cb939ec2063bb3884e1c5697c144"
UPSTREAM_BASE30_SHA: str = "793570cac9fa92edc8080dc7888913a70034a4e0"

# Protected governance & upstream public file SHA-256 locks (§1.1)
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

# Frozen upstream POOL30 10 private Parquet commitments (§1.2)
UPSTREAM_POOL30_PARQUETS: Dict[str, Dict[str, Any]] = {
    "l4_common_age4": {
        "rows": 6558, "cols": 35,
        "canonical_sha256": "b2bb305d75a171c98fc8a99c4ec0dedd5258bcad81791b7afebf909e8d2b175e",
        "physical_file_sha256": "88d5eba00010e2e4ab7ad7c740b04693432fdb4602687fe221755953a4a33731",
    },
    "blind_feature_matrix": {
        "rows": 64510, "cols": 74,
        "canonical_sha256": "1ff3ef76321e4d56b65415eb3cb896391f0fac613fdacd5cef1ed4c7b0ebdf16",
        "physical_file_sha256": "59d9d0f96a23c62219b67886f2d527ac3eabc4c39557e65dda54670dd66ba6bd",
    },
    "l1_equal_weight": {
        "rows": 64442, "cols": 23,
        "canonical_sha256": "5047758641a6db1b251f2751621851f932699dfcd442bb6187d0141cfe2a1ded",
        "physical_file_sha256": "447c3e74f503f5c34325ac084d3a0b68f5c423a184f8c92ec47bad8126430d61",
    },
    "arm_replay_index": {
        "rows": 64442, "cols": 24,
        "canonical_sha256": "12897cebce878aff0274898ec516ec9cd4b97b896ec9d144021525ed09fc0fa2",
        "physical_file_sha256": "7bd8f8160c97f70f39324f7976d37c7349501a15672448b33a2753fbce0cf904",
    },
    "fold_purge_index": {
        "rows": 64510, "cols": 29,
        "canonical_sha256": "e6a5b9f9a65a91508f1fca66b308b0ba826841308ef10f9ad4117dd986de0749",
        "physical_file_sha256": "62dcda12c08611558e3f69cd9fa7961c41aeb68bea806f628b30b9eaab08426f",
    },
    "cluster_index": {
        "rows": 64510, "cols": 32,
        "canonical_sha256": "854f3baf0a8ece32fe52fce24c7f0ada086e7206b8c19d63e725a3b3246445b0",
        "physical_file_sha256": "18c3f10d351a506f150eecefe29874c22e45384a9b5e040752e57096db877420",
    },
    "me_l2_evidence": {
        "rows": 64510, "cols": 40,
        "canonical_sha256": "494f407eba6381d5a5c8d70cd3f0b4de0f2544fd8d6714b35881a8414c96e091",
        "physical_file_sha256": "c8011f150b1a92e5b7d5fd6ff382aa2eb8a7efc044d9a11c0a986fbdc6387144",
    },
    "observation_trace": {
        "rows": 64510, "cols": 34,
        "canonical_sha256": "c2a59429b2dd024ab7ed58e3df1a70ba831c4a054ca4131e887bd3d27c6d24ce",
        "physical_file_sha256": "fcc7afdfdcae8d7e01b22581e038e4d49f184e9d30e541203bf27de78ab60567",
    },
    "subopportunity_index": {
        "rows": 13203, "cols": 27,
        "canonical_sha256": "15db2daaf9c0846a96ce1b20f2342ea95770e2ae1e592ee7a8e125e419667420",
        "physical_file_sha256": "081a8de34859d204db439a9f836d1af7d2329f3e7a4b29855fcd5f375c755edd",
    },
    "wave_index": {
        "rows": 4780, "cols": 37,
        "canonical_sha256": "48b12086cc52a48d5d905637538b029567d82e3c5337e21bcb040cb4e5284603",
        "physical_file_sha256": "a6669b12bed1097870d2fa560fb93d47a8b0299dc4515716861199c3a36ffd8a",
    },
}

# Domain, horizons, & model family constants (§1, §3, §4)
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
INJECTION_MAX_ABS_ERR: float = 0.001  # 0.1 * delta
ZERO_ARM_MAX_ABS_BIAS: float = 0.003
EFF_MAX_UPPER_BIAS: float = 0.003
ALARM_BUDGET_Q: float = 0.20
COMMON_ANCHOR_AGE: int = 4
R2_RECOVERY_SPEC_NAME: str = "RIGHT_CENSORED_CAUSAL_RECOVERY_LEAD_V1"

# L2 Logistic Regression & Resampling frozen parameters (§3)
C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
IRLS_TOL: float = 1e-8
IRLS_MAX_ITERS: int = 40
RESAMPLE_B: int = 20000
RESAMPLE_MIN_VALID_SHARE: float = 0.95
HOLM_ALPHA: float = 0.05
BONF_SIM_ALPHA: float = 0.05 / 4.0  # 0.0125 across 4 paired comparisons (2 slots x 2 baselines)
SE_MAX_PLANNING: float = 0.00357
SE_MAX_SIMULTANEOUS: float = 0.00324

# Exact Wilson thresholds for N = 2,000 (RC2_DECISIONS.md:58 P1-01)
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

# Cluster policy triplets (§3.3)
PRIMARY_SYNC: str = "calendar_5d"
FALLBACK_SYNC: str = "calendar_10d"
STRESS_SYNC: str = "calendar_30d"
CLUSTER_TRIPLETS: Dict[str, Tuple[str, ...]] = {
    "calendar_5d": ("causal_wave", "symbol_calendar_5d", "sync_calendar_5d"),
    "calendar_10d": ("causal_wave", "symbol_calendar_10d", "sync_calendar_10d"),
    "calendar_30d": ("causal_wave", "symbol_calendar_30d", "sync_calendar_30d"),
}

# Complete G1 promotion gate constants (§4)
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

# Stage A identifiability hard gates (§2 Stage A)
IDENT_SVD_REL_TOL: float = 1e-10
IDENT_MIN_RESIDUAL_RANK: int = 2
IDENT_MIN_NONCONST_COLS: int = 2
IDENT_MIN_ACTIVE_ENDPOINTS: int = 100
IDENT_MIN_ACTIVE_SHARE: float = 0.10

# Stage B bootstrap parity hard gates (§2 Stage B)
PARITY_DEV_REPS: int = 200
PARITY_BF_B: int = 2000
PARITY_MAX_MEDIAN_P_DIFF: float = 0.005
PARITY_MAX_MEDIAN_LCB_DIFF: float = 0.0005
PARITY_MIN_DECISION_AGREEMENT: float = 0.985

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

# 25 Formal Environment Matrix (§5)
# Fields: (env_id, env_name, category, is_e2e, target_delta_s1, target_delta_s2, check_fwer, check_coverage, check_power_mode, check_bias_mode)
# power_mode: "NONE" | "NOMINAL_BOTH" | "FULL_G1_BOTH" | "ASYM_S1_FULL_S2_NOM" | "ASYM_S1_NOM_S2_FULL"
# fwer_mode:  "FAMILY" | "SLOT2_ONLY" | "NONE"
# bias_mode:  "DOUBLE_ZERO" | "Y_ZERO_ONLY" | "X_ZERO_ONLY" | "SLOT2_Y_ZERO" | "NONE"
FORMAL_ENV_SPECS: Tuple[Dict[str, Any], ...] = (
    {"env_id": "N01", "name": "NULL_IID", "parent_ref": "N0", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N02", "name": "NULL_V3A_EXCHANGEABLE", "parent_ref": "Control-N3_v3A", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N03", "name": "NULL_UNORDERED_SMOOTH_NONLIN", "parent_ref": "N2", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N04", "name": "LFN_M0_ONLY", "parent_ref": "LFN_(2d,0)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N05A", "name": "E2E_U_NUISANCE_DRAG", "parent_ref": "E2E_NUISANCE_DRAG", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N05B", "name": "EXACT_PAIRED_MARGIN_0_2DELTA", "parent_ref": "ENGINE_BOUNDARY_(0,2d)", "category": "ENGINE_BOUNDARY_ONLY", "is_e2e": False, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "X_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N06", "name": "NULL_NEGATIVE_X", "parent_ref": "NEG_X_(-d,+d)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "NONE", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N07", "name": "NULL_NEGATIVE_Y", "parent_ref": "NEG_Y_(+d,-d)", "category": "BOUNDARY_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "NONE", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N08", "name": "NULL_HETEROSKEDASTIC", "parent_ref": "HETEROSKEDASTIC", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N09", "name": "NULL_COMMON_SHOCK_10TD", "parent_ref": "N3_10TD", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N10", "name": "NULL_COMMON_SHOCK_20TD", "parent_ref": "N3_20TD", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N11", "name": "NULL_SAME_WAVE_R03", "parent_ref": "N1_R03", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N12", "name": "NULL_SAME_WAVE_R06", "parent_ref": "N1_R06", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N13", "name": "NULL_JOINT_STRESS", "parent_ref": "JOINT_STRESS", "category": "DEPENDENCE_NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N14", "name": "NULL_PARTIAL_FAMILY", "parent_ref": "PARTIAL_NULL_ORTHO", "category": "PARTIAL_NULL", "is_e2e": True, "fwer_mode": "SLOT2_ONLY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "SLOT2_Y_ZERO", "target_s1": TWO_DELTA, "target_s2": 0.0},
    {"env_id": "N15", "name": "NULL_V3B_CONDITIONAL_BASELINE", "parent_ref": "Control-N3_v3B", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N16", "name": "NULL_N2_STEP_UNORDERED_PROXY", "parent_ref": "N2_step", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N17", "name": "NULL_N4_ANNUAL_REGIME_DRIFT", "parent_ref": "N4_DRIFT", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": True, "power_mode": "NONE", "bias_mode": "DOUBLE_ZERO", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "N18", "name": "NULL_P2_BASERATE_SCALE_ONLY", "parent_ref": "P2_SCALE", "category": "NULL", "is_e2e": True, "fwer_mode": "FAMILY", "check_coverage": False, "power_mode": "NONE", "bias_mode": "Y_ZERO_ONLY", "target_s1": 0.0, "target_s2": 0.0},
    {"env_id": "P01", "name": "P1_DELTA", "parent_ref": "P1(delta)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "NOMINAL_BOTH", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": DELTA},
    {"env_id": "P02", "name": "P1_2DELTA", "parent_ref": "P1(2delta)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "FULL_G1_BOTH", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": TWO_DELTA},
    {"env_id": "P03", "name": "P1_ASYM_SLOT1", "parent_ref": "ASYM_(2d,d)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "ASYM_S1_FULL_S2_NOM", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": DELTA},
    {"env_id": "P04", "name": "P1_ASYM_SLOT2", "parent_ref": "ASYM_(d,2d)", "category": "POSITIVE", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "ASYM_S1_NOM_S2_FULL", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": TWO_DELTA},
    {"env_id": "P05", "name": "P1_DELTA_JOINT_STRESS", "parent_ref": "P1(d)_STRESS", "category": "POSITIVE_STRESS", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "NOMINAL_BOTH", "bias_mode": "NONE", "target_s1": DELTA, "target_s2": DELTA},
    {"env_id": "P06", "name": "P1_2DELTA_JOINT_STRESS", "parent_ref": "P1(2d)_STRESS", "category": "POSITIVE_STRESS", "is_e2e": True, "fwer_mode": "NONE", "check_coverage": True, "power_mode": "FULL_G1_BOTH", "bias_mode": "NONE", "target_s1": TWO_DELTA, "target_s2": TWO_DELTA},
)
FORMAL_ENV_IDS: Tuple[str, ...] = tuple(e["env_id"] for e in FORMAL_ENV_SPECS)
FORMAL_ENV_MAP: Dict[str, Dict[str, Any]] = {e["env_id"]: e for e in FORMAL_ENV_SPECS}
assert len(FORMAL_ENV_SPECS) == 25

BASE_RATE_STRESS_ENV_IDS: Tuple[str, ...] = (
    "N04", "N05A", "N09", "N10", "N11", "N12", "N13", "P01", "P02", "P05", "P06",
)
assert len(BASE_RATE_STRESS_ENV_IDS) == 11

DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS: Tuple[str, ...] = ("N09", "N10", "N11", "N12", "N13", "P05", "P06")

# Base execution replicate budget (§5.1)
FORMAL_BASE_REPLICATES: int = 25 * FORMAL_N_PER_ENV          # 50,000
CONFIRM_PRIMARY_REPLICATES: int = 25 * FORMAL_N_PER_ENV      # 50,000
BASE_RATE_020_REPLICATES: int = 11 * FORMAL_N_PER_ENV        # 22,000
BASE_RATE_050_REPLICATES: int = 11 * FORMAL_N_PER_ENV        # 22,000
BASE_TOTAL_REPLICATES: int = 144000

# Orthogonal seed domains (§2)
SEED_DOMAINS: Tuple[str, ...] = (
    "DEV", "DGP_FIT", "DGP_VALIDATE", "FORMAL",
    "CONFIRM_PRIMARY", "CONFIRM_FALLBACK", "BASE_RATE_STRESS", "REDTEAM",
)

# Budget Tier L & Stage D safety caps (§1, §2 Stage D)
BUDGET_CAPS_L: Dict[str, Any] = {
    "tier": "L",
    "wall_hours_max": 12.0,
    "stage_d_wall_hours_safe_max": 9.6,
    "cpu_parallel_max": 6,
    "cpu_core_hours_max": 72.0,
    "stage_d_cpu_core_hours_safe_max": 57.6,
    "ram_peak_gib_max": 16.0,
    "gpu_devices": 0,
    "max_subagent_count": 1,
    "max_subagent_rounds": 1,
}

# Real-Y unmeasured fields
NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_binary_class_counts", "real_base_rate", "real_auc", "real_power", "real_pnl",
    "real_labels", "real_p_value", "real_win_rate", "real_mfe", "real_mae",
)

# Public file whitelists (§6.1)
PRIVATE_LOCAL_DIR_NAME: str = "private_local"
LOCAL_ONLY_NAMES: FrozenSet[str] = frozenset({
    "AUTHORIZATION.md", "PROTOCOL.json", "ATTEMPT_LEDGER.jsonl", "INPUT_MANIFEST.json",
    "EXPOSURE.json", "BUDGET.json", "PROTECTED_BEFORE.json", "PROTECTED_AFTER.json", "INCIDENT.md",
})
CONTRACT_PUBLIC_FILES: FrozenSet[str] = frozenset({
    "contract/GATE_DEFINITION.json",
    "contract/DGP_MATRIX.json",
    "contract/MODEL_SELECTION.json",
    "contract/CLUSTER_POLICY.json",
    "contract/RESAMPLING_CONTRACT.json",
    "contract/FORMAL_SLOT_REGISTRY.json",
    "contract/SEED_CONTRACT.json",
})
EVIDENCE_PUBLIC_FILES: FrozenSet[str] = frozenset({
    "evidence/summary.json",
    "evidence/checks.json",
    "evidence/audit.json",
    "evidence/step1b_r1_r6_closeout.json",
    "evidence/timing_preflight.json",
    "evidence/injection_validation.json",
    "evidence/wilson_results.json",
    "evidence/cluster_attribution.json",
    "evidence/gate_waterfall.json",
    "evidence/confirmation.json",
    "evidence/exposure_summary.json",
})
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
    "ENGINEERING_PASS_PENDING_L3", "HOLD_IDENTIFIABILITY", "HOLD_CAPACITY",
    "HOLD_INJECTION_DRIFT", "HOLD_DGP_UNREALIZABLE", "HOLD_RESOURCE", "REVISE_LOCAL", "INVALID",
})
ALLOWED_CALIBRATION_VERDICTS: FrozenSet[str] = frozenset({
    "CALIBRATION_PASS_5D_PRIMARY",
    "CALIBRATION_PASS_10D_FALLBACK",
    "CALIBRATION_HOLD",
    "HOLD_DEPENDENCE",
    "CALIBRATION_FAIL",
    "NOT_RUN_BLOCKED_PREFLIGHT",
})
ALLOWED_STAGE_A_VERDICTS: FrozenSet[str] = frozenset({
    "STAGE_A_PASS", "HOLD_IDENTIFIABILITY", "HOLD_CAPACITY",
})

MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "C01_UPSTREAM_SHA_AND_10_PARQUETS_VERIFIED",
    "C02_STAGE_A_R1_R6_CLOSEOUT_PASS",
    "C03_STAGE_B_BOOTSTRAP_PARITY_PASS",
    "C04_STAGE_C_DGP_INJECTION_TOL_PASS",
    "C05_STAGE_D_TIMING_BUDGET_SAFE",
    "C06_SEED_ORTHOGONALITY_ZERO_COLLISION",
    "C07_FORMAL_LOCK_STORE_SINGLE_RUN_CHAIN",
    "C08_ZERO_REAL_Y_AND_FORBIDDEN_DOMAINS",
    "C09_CAL_5D_TRIPLET_NO_SYNC30D",
    "C10_PROTECTED_OBJECTS_ZERO_DRIFT",
    "C11_TIER_L_BUDGET_WITHIN_CAPS",
    "C12_SUBAGENT_CAP_1X1_DECLARED",
)
