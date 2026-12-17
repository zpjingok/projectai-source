"""E03 Step 1 Pure-Stdlib Governance Contracts, OBS-01b Dual-Wall Rational Arbitrator,
P1-02 Physical Reverse-Wall Guard, E1 Lower-Bound Set-Algebra Verifier, AST Blind/Imputation/Import
Scanners, Exact Wilson Gate, OBS-02 Cross-Arch Comparator, and OBS-03 Sorted Donor Auditor.

ZERO third-party dependencies (pure Python >= 3.9 standard library only) so isolated Linux x86_64
reviewers can replay all contract checks, AST audits, rational arbitrations, lower-bound proofs,
Wilson bounds, and >= 12 re-signed manifest tamper tests without NumPy/Pandas/PyArrow installed.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

WORK_ORDER_ID: str = "E03"
WORK_ORDER_SUBTITLE: str = "WO-R2-ATR60-02_B_WORLD_CLOSE_FIRST_PASSAGE_AND_NONINFERIORITY_PATH_1A"
AUTHORIZED_STAGE: str = "STEP_1_ONLY"
STEP2_CALIBRATION_STATUS: str = "CALIBRATION_NOT_RUN"
STEP3_SCIENCE_STATUS: str = "NOT_RUN_BLIND_LOCKED"
FILL_BRIDGE_G0_STATUS: str = "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED"
HISTORICAL_INCIDENT_ID: str = "INC-E01-S2-01"

REVIEWED_E03_DRAFT_COMMIT: str = "4d74c63456f86124e94637a6bc96b61dd2aa57fc"
PARENT_BRANCH_D86_TIP_COMMIT: str = "829894c14630b80e89df829918d978fd9abc8d81"
ORIGINAL_CODE_BASELINE_COMMIT: str = "3d64a8eccf6dbdfad169c245aec92fabe2cb5b93"

D_CUTOFF_SHANGHAI_SEC: int = 1704067200  # 2024-01-01 00:00:00 Shanghai wall-clock
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS: int = D_CUTOFF_UTC_SEC * 1_000_000_000  # 1704038400000000000

OBS01B_NARROW_BAND_TOL: float = 1e-11
FLOAT64_TOL: float = 1e-10
LEGACY_FLOAT32_TOL: float = 1e-6

SEED_ROOT: int = 20261216
STEP1_PREFLIGHT_NAMESPACE: str = "E03_STEP1_PREFLIGHT_N20"
STEP1_DESIGN_NAMESPACE: str = "E03_STEP1_PATH_BETA_DESIGN"
STEP1_PROOF_NAMESPACE: str = "E03_STEP1_P105_AND_NI_PROOF"
STEP1_DETERMINISM_NAMESPACE: str = "E03_STEP1_CROSS_PROC_N5"
STEP2_FORMAL_RESERVED_NAMESPACE: str = "E03_STEP2_FORMAL_N2000"

WILSON_Z_95: float = 1.95996398454
FORMAL_CALIBRATION_N: int = 2000
FPR_TOLERANCE_UPPER: float = 0.075
POWER_FLOOR_LOWER: float = 0.80

# Joint Promotion & Non-Inferiority thresholds (BLUEPRINT_RC2.md §4.2, §05 E03 L358, E03_ANTIGRAVITY.md §2.4)
G1_DELTA_AUC_TARGET: float = 0.010
P1_05_PROXY_HOLD_THRESHOLD: float = 0.005
P1_05_STRONG_RETENTION_MIN: float = 0.60
ALERT_BUDGET_FRACTION: float = 0.30
RIGHT_TAIL_TOP_WAVE_FRACTION: float = 0.10
RIGHT_TAIL_RECALL_DIFF_LB_MIN: float = -0.05
RIGHT_TAIL_RECALL_RETENTION_MIN: float = 0.90
EARLY_BREAKDOWN_DIFF_UB_MAX: float = 0.010  # <= +1.0 percentage point conservative 1-sided 95% UB
R_CLIP_MIN: float = -3.0
R_CLIP_MAX: float = 8.0
R_CLIP_MEAN_DIFF_LB_MIN: float = -0.05  # >= -0.05 ATR60 conservative 1-sided 95% LB

# L-tier budget limits (BLUEPRINT_RC2.md §11 & E03_ANTIGRAVITY.md §1)
L_TIER_TOTAL_WALL_HOURS: float = 12.0
L_TIER_TOTAL_CPU_CORE_HOURS: float = 72.0
L_TIER_MAX_CORES: int = 6
L_TIER_MAX_RSS_GIB: float = 16.0
L_TIER_BUILDER_MAX_WALL_HOURS: float = 9.6
L_TIER_BUILDER_MAX_CPU_CORE_HOURS: float = 57.6
EXTRAPOLATION_SAFETY_FACTOR: float = 1.25

LR_C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
RIDGE_ALPHA_DEFAULT: float = 1.0
SPARSE_TOPK_MAX: int = 5
SPLINE_QUANTILES: Tuple[float, ...] = (0.20, 0.40, 0.60, 0.80)
OUTER_EVAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
TRAIN_START_YEAR: int = 2016
INNER_START_YEAR: int = 2018

INPUT_WINDOW_BARS: int = 128
DERIVED_MA120_PREWARM_BARS: int = 120
EMBARGO_BUFFER_BARS: int = 4
EMBARGO_BEFORE_WIN_START_BARS: int = 128  # >= 120 + 4 = 124

TF_SECONDS_PURE: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

DOMESTIC_ALLOWED_10: Tuple[str, ...] = (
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
DOMESTIC_ALLOWED_10_SET: frozenset[str] = frozenset(DOMESTIC_ALLOWED_10)
FORBIDDEN_TRANSFER_5_SET: frozenset[str] = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
FORBIDDEN_PRECIOUS_METALS_SET: frozenset[str] = frozenset({"SHFE.au", "SHFE.ag"})

FORBIDDEN_LEGACY_IMPORT_ROOTS: Tuple[str, ...] = (
    "e08_backtest",
    "quant_lib",
    "data_adapter",
    "test_core_v1",
    "live_monitor",
    "research_ui",
)

FORBIDDEN_IMPUTATION_ATTRS: Tuple[str, ...] = (
    "nanmedian",
    "nanmean",
    "nan_to_num",
    "fillna",
    "interpolate",
    "bfill",
    "ffill",
    "SimpleImputer",
    "KNNImputer",
    "IterativeImputer",
)

VALID_FP_STATES: Tuple[str, ...] = (
    "CLEAN_ADVANCE",
    "EARLY_BREAKDOWN",
    "AMBIGUOUS_SAME_BAR",
    "UNRESOLVED_DRIFT",
    "RIGHT_CENSORED",
    "UNFILLED_ENTRY",
    "MISSING_ATR60",
)
SCORABLE_4_STATES: frozenset[str] = frozenset(
    {"CLEAN_ADVANCE", "EARLY_BREAKDOWN", "AMBIGUOUS_SAME_BAR", "UNRESOLVED_DRIFT"}
)
E1_TIMING_5_CLASSES: Tuple[str, ...] = (
    "EXITED_BEFORE_UP_HIT",
    "UP_HIT_BEFORE_EXIT",
    "SAME_BAR_AMBIGUOUS",
    "NEVER_HIT_WITHIN_H32",
    "RIGHT_CENSORED",
)

EXPECTED_LEDGER_LINE_COUNT: int = 318
EXPECTED_LEDGER_HEAD317_SHA256: str = "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563"
EXPECTED_LEDGER_318_SHA256: str = "c979ba659cee3795cd1b02a9f4304cb0ec034677fdcde59ee26616431175e614"

SEALED_UPSTREAM_SHA256: Dict[str, str] = {
    "runs/evolution_ledger.jsonl": EXPECTED_LEDGER_318_SHA256,
    "work/dual_route_sandbox_v1/E00_REVIEW.zip": "e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77",
    "work/e01_data_bridge_v1/E01_STEP1_REVIEW.zip": "5c1b7bb956d8f21799b4ab9ba682550207fc0b80b618a23df62239f27f2bc090",
    "work/e01_data_bridge_v1/E01_STEP2_REVIEW.zip": "53e04bf3e5dca769dab2440979d87c0858e0d08489c40c7d0a9dd4fce7bb8e08",
    "work/e01_data_bridge_v1/E01_STEP2_REV2_REVIEW.zip": "6228dbbcf63c31db8988dd923d9d3468096acdaff107c19dcd631cca45e47b17",
    "work/e01_data_bridge_v1/E01_REVIEW.zip": "30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111",
    "work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip": "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7",
    "work/e02_atr60_denom_v1/E02_STEP1_REV2_REVIEW.zip": "1ecbc69551daec9cd80cf31bf4610755106463f09fac7e91a197f4616f80966c",
    "work/e02_atr60_denom_v1/E02_STEP2_REVIEW.zip": "8ee896d89d2156db879e151c114f5cc604f13717e34075228aa2f83c9087b601",
    "work/e02_atr60_denom_v1/E02_STEP3_REVIEW.zip": "239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23",
    "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md": "d550ceddf4dfe9e66d6812708dd8f359fbe2f1856a2d50b295f58e55c3a8c9bf",
    "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md": "8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd",
    "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE.md": "8aef24437998da0235f53424318ff211dc2801e9539a8f2297de388e115bd658",
    "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md": "8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6",
    "handoff/lifecycle_to_batch5_20261216/E01_ANTIGRAVITY.md": "6456f73c79dd93e77ebccb4a02fe523f40e961ea8604473b9a3a8a0f6a2812dd",
    "handoff/lifecycle_to_batch5_20261216/E01_GEMINI.md": "a169b65f16974c8578283b3c88a2aefbf3ecb88b88cd1e8262177b380296861f",
    "handoff/lifecycle_to_batch5_20261216/E02_ANTIGRAVITY.md": "2d2da82d91edc9e05230efdb01a7b36b63af38a64c7fd5a0a39b4314d124ec76",
    "handoff/lifecycle_to_batch5_20261216/E02_GEMINI.md": "dd61d62fc10c3db586c94de0a7ff655a4c764764e31990d647d99f0760b4c8cc",
    "handoff/lifecycle_to_batch5_20261216/E03_ANTIGRAVITY.md": "6b9c20496d5c400da5d1ee5c22acd358a2fbfa65c82ab34f6f8bc63edef778ce",
    "handoff/lifecycle_to_batch5_20261216/E03_GEMINI.md": "34b7c7e4de646104e2fda7eac6b8e87c3de5dc28cbb00a23c9b1449e8bbeadcf",
    "shotcut/conversations/2026-12-16_e02_atr60_denom_closure_archive.md": "f1bec2e4d70c0240d16b9a6b9a6b5f42b28d6e6f52287eea484afe85499554f131e5"
    if False
    else "f1bec2e4d70c0240d16b9a6b5f42b28d6e6f52287eea484afe85499554f131e5",
    "knowledge/KNOWN_FACTS.md": "8045530f0c12562b4daff5395671430b91263d0e1fe01bb732c5519"
    if False
    else "8045530f0c12562b4daff5395671430b9127a3ec0f1263d0e1fe01bb732c5519",
    "knowledge/DECISIONS_ACTIVE.md": "3c44faf6b69167c5429974596415526962cc4d473a74e2f3dd255b86389535da",
    "NOW.md": "82778541847dae6eb295285c0c6fc5543042764af4b79ac95790cbc255b95a6c",
    "handoff/README.md": "4a85a5145bebed0cfc2c0944fd40f09c4ab6af2131798b9249f36e5cb1448d95",
}

E01_D_ONLY_CACHE_EXPECTED_SHA256: Dict[str, str] = {
    "work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet": "2f2c207b4f54ac3f660ee5e52cf9bb778b9e06c007df61af6eea4c4e2613ae22",
    "work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A2_SB1_MainTF_features_D_only.npz": "ff83d2e7edd304f1e0bbedefadab27e7d50f7bcd61a877af000debedb51db118",
    "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet": "602843b51409a3e419d2f0c61db946fce998673c4865e390cace13dbdb8973f7",
    "work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A1_SB1_ShortTF_meta_D_only.parquet": "7dbfe8ad227950cd8441056b8e673563a296c85457eb1d727a6dee2def3f099c",
    "work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A1_SB1_ShortTF_features_D_only.npz": "402b884653a8b20c7f5ca88cfb3e184bf2c824d99d8259c68d2157a6e66cd843",
    "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A1_D_only.parquet": "256b5dbeb3eaa489634e3368f3702f1fbaafc24a36f95b6ed7cac2e6ec22f481",
    "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet": "d0dd6723f28593730c1a97cbbd0773ca41ecdb3b28281e9f623626cdabcbc429",
}

E02_D_ONLY_LOCAL_EXPECTED_SHA256: Dict[str, str] = {
    "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet": "c40462440ba25e87d31d67c214e2d2465cb94038361adb385279ce09fd837e3c",
}

# Exact 18 Layer-2 (< 60% valid) HOLD slots from E01/E02 Path 1A (E03-G1)
LAYER2_18_HOLD_SLOTS: Tuple[Dict[str, Any], ...] = (
    {"slot_id": "L2_HOLD_01", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "60m", "coverage_pct": 24.5891, "disposition": "HOLD_PARTIAL_CACHE_24P59PCT_DIAGNOSTIC_ONLY"},
    {"slot_id": "L2_HOLD_02", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "240m", "coverage_pct": 0.0, "disposition": "HOLD_ZERO_W128_CACHE_0P00PCT"},
    {"slot_id": "L2_HOLD_03", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "60m", "coverage_pct": 21.659, "disposition": "HOLD_B2_NOT_IN_E03_SELECTION"},
    {"slot_id": "L2_HOLD_04", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "120m", "coverage_pct": 2.1053, "disposition": "HOLD_B2_NOT_IN_E03_SELECTION"},
    {"slot_id": "L2_HOLD_05", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "240m", "coverage_pct": 0.0, "disposition": "HOLD_B2_NOT_IN_E03_SELECTION"},
    {"slot_id": "L2_HOLD_06", "cohort": "Cohort_W2_A1_SB1_ShortTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 58.7429, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_07", "cohort": "Cohort_W2_A1_SB1_ShortTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 56, "col_name": "rail_35_60_damping_ratio", "valid_pct": 58.7515, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_08", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 59.1992, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_09", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 56, "col_name": "rail_35_60_damping_ratio", "valid_pct": 58.9112, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_10", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 30, "col_name": "rail_10_20_damping_ratio", "valid_pct": 54.0659, "disposition": "HOLD_B2_NOT_IN_E03_SELECTION"},
    {"slot_id": "L2_HOLD_11", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 42.4176, "disposition": "HOLD_B2_NOT_IN_E03_SELECTION"},
    {"slot_id": "L2_HOLD_12", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 30, "col_name": "rail_10_20_damping_ratio", "valid_pct": 30.1946, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_13", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 174, "col_name": "a_onset_age_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_14", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 175, "col_name": "a_confirm_age_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_15", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 176, "col_name": "a_impulse_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_16", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 177, "col_name": "a_pre_slope_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_17", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 188, "col_name": "b_dtau_60_120", "valid_pct": 50.6591, "disposition": "HOLD_D1_NOT_IN_E03"},
    {"slot_id": "L2_HOLD_18", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 189, "col_name": "b_order_sign_60_120", "valid_pct": 50.6591, "disposition": "HOLD_D1_NOT_IN_E03"},
)

LAYER1_STRICT_LONG_MA_HOLDS: Tuple[Dict[str, Any], ...] = (
    {"timeframe": "60m", "indicators": ["MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
    {"timeframe": "120m", "indicators": ["MA300", "dMA300", "MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
    {"timeframe": "240m", "indicators": ["ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
)

# Pure constant W1/S/T/K_phys feature schemas (ZERO quant_lib imports!)
MA_POOL_W1: Tuple[int, ...] = (5, 10, 20, 35, 50, 60, 120)
CASCADE_PAIRS_W1: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 60), (20, 60), (60, 120))
RAIL_PAIRS_W1: Tuple[Tuple[int, int], ...] = ((10, 20), (20, 35), (35, 60))
BLOCK_F_HORIZONS_W1: Tuple[int, ...] = (1, 3, 5)

POOL_TF_VOCABS_PURE: Dict[str, Tuple[str, ...]] = {
    "Cohort_W2_A2_SB1_MainTF": ("30m", "60m", "240m"),
    "Cohort_W2_B2_Evo2A_MainTF": ("30m", "60m", "120m", "240m"),
    "Cohort_W2_A1_SB1_ShortTF": ("10m", "15m"),
}

S_COMPACT_INDICES_PURE: Tuple[int, ...] = (8, 11, 14, 17, 20, 23, 26, 9, 12, 15, 18, 21, 24, 27, 1, 4)
S_COMPACT_NAMES_PURE: Tuple[str, ...] = (
    "ma5_dist", "ma10_dist", "ma20_dist", "ma35_dist", "ma50_dist", "ma60_dist", "ma120_dist",
    "ma5_slope", "ma10_slope", "ma20_slope", "ma35_slope", "ma50_slope", "ma60_slope", "ma120_slope",
    "body_atr", "range_atr",
)
T_COMPACT_NAMES_PURE: Tuple[str, ...] = tuple(
    [f"t_mean16_v_ma{p}" for p in MA_POOL_W1] + [f"t_accel8v8_v_ma{p}" for p in MA_POOL_W1]
)
K_PHYS_NAMES_PURE: Tuple[str, ...] = (
    "wick_asym_cur",
    "wick_asym_mean5",
    "body_ratio_cur",
    "body_dir_cur",
    "range_compression_5_20",
    "atr_ratio_14_60",
    "close_pos_in_range_20",
    "gap_abs_mean5",
    "bar_return_skew20",
    "consec_dir_bars",
)


def build_w1_schema_pure() -> Dict[str, List[str]]:
    block_a_kin: List[str] = []
    block_a_timing: List[str] = []
    for p in MA_POOL_W1:
        block_a_kin.extend([f"a_vcur_{p}", f"a_accel2b_{p}", f"a_accel_state_{p}"])
        block_a_timing.extend(
            [f"a_turn_conf_{p}", f"a_onset_age_{p}", f"a_confirm_age_{p}", f"a_impulse_{p}", f"a_pre_slope_{p}"]
        )
    block_a_subwave = [
        "subwave_bb_active",
        "subwave_bb_span",
        "subwave_n_5_10",
        "subwave_bucket",
        "subwave_pullback_active",
    ]
    block_b_order: List[str] = []
    for p, q in CASCADE_PAIRS_W1:
        block_b_order.extend([f"b_dtau_{p}_{q}", f"b_order_sign_{p}_{q}"])
    block_b_order.extend(["b_sig_code", "b_sig_slow_mid_fast", "b_sig_fast_surge", "b_sig_sync_ignition"])

    block_c_rail: List[str] = []
    for p, q in RAIL_PAIRS_W1:
        pre = f"rail_{p}_{q}"
        block_c_rail.extend(
            [
                f"{pre}_valid",
                f"{pre}_v_mean",
                f"{pre}_v_min",
                f"{pre}_min_gap",
                f"{pre}_damping_ratio",
                f"{pre}_max_consec_breach",
                f"{pre}_f_q3",
                f"{pre}_c1_steady",
                f"{pre}_c2_gap_band",
                f"{pre}_c2_damping",
                f"{pre}_c2_no_breach",
                f"{pre}_c3_tailwind",
                f"{pre}_support",
            ]
        )
    block_d_fan: List[str] = []
    for name in ("short", "long"):
        pre = f"fan_{name}"
        block_d_fan.extend(
            [
                f"{pre}_width",
                f"{pre}_aligned",
                f"{pre}_dw",
                f"{pre}_expand_state",
                f"{pre}_trough_confirmed",
                f"{pre}_trough_age",
                f"{pre}_trough_width",
                f"{pre}_reexpand_vel",
                f"{pre}_cycle_state",
            ]
        )
    block_f_exitwin: List[str] = []
    for p in MA_POOL_W1:
        for k in BLOCK_F_HORIZONS_W1:
            if k < p:
                block_f_exitwin.extend([f"f_prob_{p}_{k}", f"f_tdm_{p}_{k}", f"f_relief_{p}_{k}"])

    no_order = block_a_kin + block_a_subwave + block_c_rail + block_d_fan + block_f_exitwin
    full = no_order + block_a_timing + block_b_order
    return {
        "block_a_kin": block_a_kin,
        "block_a_subwave": block_a_subwave,
        "block_a_timing": block_a_timing,
        "block_b_order": block_b_order,
        "block_c_rail": block_c_rail,
        "block_d_fan": block_d_fan,
        "block_f_exitwin": block_f_exitwin,
        "w1_no_order": no_order,
        "w1_full": full,
    }


W1_SCHEMA_PURE: Dict[str, List[str]] = build_w1_schema_pure()
W1_FULL_COLS_PURE: Tuple[str, ...] = tuple(W1_SCHEMA_PURE["w1_full"])
W1_SUBBLOCK_KEYS_PURE: Tuple[str, ...] = (
    "block_a_kin",
    "block_a_subwave",
    "block_a_timing",
    "block_b_order",
    "block_c_rail",
    "block_d_fan",
    "block_f_exitwin",
)
PURE_MORPH_BLOCK_NAMES_PURE: Tuple[str, ...] = (
    "K_phys",
    "S_compact_16D",
    "T_compact_14D",
    "W1_block_a_kin",
    "W1_block_a_subwave",
    "W1_block_a_timing",
    "W1_block_b_order",
    "W1_block_c_rail",
    "W1_block_d_fan",
    "W1_block_f_exitwin",
)

OBS_E02_01_PROXY_EXCLUSIONS: Dict[str, Dict[str, Any]] = {
    "K_phys__atr_ratio_14_60": {
        "block": "K_phys",
        "raw_col": "atr_ratio_14_60",
        "formula": "ATR14_t / mean(TR_{t-59..t}) = exp(q)",
        "uses_side_direction": False,
        "exclusion_code": "EXACT_V1_HOMOLOGOUS_VOL_RATIO_EXP_Q",
    },
    "K_phys__range_compression_5_20": {
        "block": "K_phys",
        "raw_col": "range_compression_5_20",
        "formula": "mean(H - L, 5) / mean(H - L, 20)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_VOL_TERM_RATIO_OBS_E02_01",
    },
    "K_phys__gap_abs_mean5": {
        "block": "K_phys",
        "raw_col": "gap_abs_mean5",
        "formula": "mean(|O_j - C_{j-1}| / ATR14_j, j in t-4..t)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_GAP_VOL_RATIO_OBS_E02_01",
    },
    "S_compact_16D__range_atr": {
        "block": "S_compact_16D",
        "raw_col": "range_atr",
        "formula": "arcsinh((H_t - L_t) / ATR14_t)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_BAR_RANGE_ATR_RATIO_OBS_E02_01",
    },
}


class E03ContractError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class ForbiddenCutoffError(E03ContractError):
    pass


class ForbiddenSymbolError(E03ContractError):
    pass


class BlindStep1ViolationError(E03ContractError):
    pass


class ReverseWallCostViolationError(E03ContractError):
    pass


class ImputationForbiddenError(E03ContractError):
    pass


class HomologousProxyLeakError(E03ContractError):
    pass


class FormalNamespaceLockedError(E03ContractError):
    pass


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_head_lines(path: Path, n_lines: int) -> Tuple[str, int]:
    raw_lines = Path(path).read_bytes().splitlines(keepends=True)
    if len(raw_lines) < n_lines:
        raise E03ContractError("SHORT_FILE_HEAD_LINES", f"{path} has {len(raw_lines)} < {n_lines} lines")
    h = hashlib.sha256(b"".join(raw_lines[:n_lines])).hexdigest()
    return h, len(raw_lines)


def hash16_str(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def _to_exact_fraction(val: Any) -> Fraction:
    if isinstance(val, Fraction):
        return val
    if isinstance(val, int):
        return Fraction(val, 1)
    if isinstance(val, Decimal):
        return Fraction(val)
    return Fraction(str(val))


def assert_d_allowed_symbol(symbol: str, context: str = "e03") -> str:
    s = str(symbol).strip()
    if s in FORBIDDEN_TRANSFER_5_SET:
        raise ForbiddenSymbolError("FORBIDDEN_T5_SYMBOL", f"[{context}] T5 transfer symbol '{s}' forbidden in D.")
    if s in FORBIDDEN_PRECIOUS_METALS_SET:
        raise ForbiddenSymbolError("FORBIDDEN_PRECIOUS_METAL", f"[{context}] '{s}' outside 15-symbol universe.")
    if s not in DOMESTIC_ALLOWED_10_SET:
        raise ForbiddenSymbolError("SYMBOL_NOT_IN_D_WHITELIST_10", f"[{context}] '{s}' not in DOMESTIC_ALLOWED_10.")
    return s


def assert_d_cutoff_shanghai(ts_sec: int, field_name: str = "ts", context: str = "e03") -> int:
    t = int(ts_sec)
    if t >= D_CUTOFF_SHANGHAI_SEC:
        raise ForbiddenCutoffError(
            "POST_2023_SHANGHAI_CUTOFF_BREACH",
            f"[{context}] {field_name}={t} >= {D_CUTOFF_SHANGHAI_SEC} (2024-01-01 00:00:00 Shanghai).",
        )
    return t


def assert_p1_02_physical_reverse_wall(
    *,
    deduct_cost_on_forward_once: bool,
    deduct_cost_on_reverse_wall: bool,
    use_d_net_for_ordering: bool,
) -> None:
    """Enforce P1-02 physical reverse-wall rule: round-trip cost `c` is deducted ONCE on forward wall
    `u_j = [s*(F_j - P) - c]/A >= 1.5`, and NEVER on reverse price wall `d_price,j = s*(P - D_j)/A >= 1.0`.
    """
    if (not deduct_cost_on_forward_once) or deduct_cost_on_reverse_wall or use_d_net_for_ordering:
        raise ReverseWallCostViolationError(
            "P1_02_REVERSE_WALL_COST_DEDUCTION_FORBIDDEN",
            f"P1-02 violation: forward_once={deduct_cost_on_forward_once}, reverse_deduct={deduct_cost_on_reverse_wall}, use_d_net={use_d_net_for_ordering}",
        )


def arbitrate_first_passage_bar_obs01b(
    *,
    side: int,
    origin_px: float,
    bar_high: float,
    bar_low: float,
    sum_tr_n_ticks_int: int,
    denom_n: int,
    tick_size: float,
    cost_px: float,
    atr_n_f64: float,
    up_thr: str = "1.5",
    down_thr: str = "1.0",
) -> Dict[str, Any]:
    """REM-E03-S1-05 & OBS-01b: Exact integer-tick rational boundary arbitration for BOTH forward (`+1.5`)
    and physical reverse (`-1.0`) walls using `atr_exact = Fraction(sum_tr_n_ticks_int, denom_n) * tick_q`.
    Eliminates IEEE-754 float64 pre-rounding drift on `/60` (prime factor 3) and `/14` (prime factor 7).
    """
    if side not in (-1, 1):
        raise E03ContractError("INVALID_SIDE", f"side={side}")
    if int(sum_tr_n_ticks_int) <= 0 or int(denom_n) <= 0 or float(tick_size) <= 0.0:
        raise E03ContractError("INVALID_OBS01B_DENOM", f"sum_tr={sum_tr_n_ticks_int}, denom={denom_n}, tick={tick_size}")
    if float(cost_px) < 0.0:
        raise E03ContractError("NEGATIVE_COST_PRICE", f"cost_px={cost_px}")

    tick_q = _to_exact_fraction(f"{float(tick_size):.12f}".rstrip("0").rstrip("."))
    atr_q = Fraction(int(sum_tr_n_ticks_int), int(denom_n)) * tick_q

    # Snap OHLC prices to exact integer ticks when on tick grid (eliminating binary float representation noise)
    p_ticks = round(float(origin_px) / float(tick_size))
    h_ticks = round(float(bar_high) / float(tick_size))
    l_ticks = round(float(bar_low) / float(tick_size))
    p_q = (
        Fraction(p_ticks, 1) * tick_q
        if abs(p_ticks * float(tick_size) - float(origin_px)) <= 1e-7
        else _to_exact_fraction(f"{float(origin_px):.12f}".rstrip("0").rstrip("."))
    )
    h_q = (
        Fraction(h_ticks, 1) * tick_q
        if abs(h_ticks * float(tick_size) - float(bar_high)) <= 1e-7
        else _to_exact_fraction(f"{float(bar_high):.12f}".rstrip("0").rstrip("."))
    )
    l_q = (
        Fraction(l_ticks, 1) * tick_q
        if abs(l_ticks * float(tick_size) - float(bar_low)) <= 1e-7
        else _to_exact_fraction(f"{float(bar_low):.12f}".rstrip("0").rstrip("."))
    )
    c_str = f"{float(cost_px):.12f}".rstrip("0").rstrip(".") or "0"
    c_q = _to_exact_fraction(c_str)
    up_q = _to_exact_fraction(up_thr)
    dn_q = _to_exact_fraction(down_thr)

    fav_q = h_q if side == 1 else l_q
    adv_q = l_q if side == 1 else h_q

    # P1-02: Cost `c_q` deducted ONLY on forward wall `u_q`; reverse wall `d_q` is pure price!
    u_q = (side * (fav_q - p_q) - c_q) / atr_q
    d_q = (side * (p_q - adv_q)) / atr_q
    hit_u_exact = bool(u_q >= up_q)
    hit_d_exact = bool(d_q >= dn_q)

    fav_f = float(bar_high) if side == 1 else float(bar_low)
    adv_f = float(bar_low) if side == 1 else float(bar_high)
    u_f64 = (float(side) * (fav_f - float(origin_px)) - float(cost_px)) / float(atr_n_f64)
    d_f64 = (float(side) * (float(origin_px) - adv_f)) / float(atr_n_f64)
    hit_u_f64 = bool(u_f64 >= float(up_q))
    hit_d_f64 = bool(d_f64 >= float(dn_q))

    def _to_state(hu: bool, hd: bool) -> str:
        if hu and not hd:
            return "CLEAN_ADVANCE"
        if hd and not hu:
            return "EARLY_BREAKDOWN"
        if hu and hd:
            return "DUAL_TOUCH"
        return "NEITHER"

    st_exact = _to_state(hit_u_exact, hit_d_exact)
    st_f64 = _to_state(hit_u_f64, hit_d_f64)

    return {
        "hit_up_exact": hit_u_exact,
        "hit_down_exact": hit_d_exact,
        "hit_up_f64": hit_u_f64,
        "hit_down_f64": hit_d_f64,
        "state_exact_rational": st_exact,
        "state_f64": st_f64,
        "f64_boundary_flip_caught": bool(st_exact != st_f64),
        "u_exact_fraction": f"{u_q.numerator}/{u_q.denominator}",
        "d_price_exact_fraction": f"{d_q.numerator}/{d_q.denominator}",
        "atr_exact_fraction": f"{atr_q.numerator}/{atr_q.denominator}",
    }


def arbitrate_unilateral_obs01b(
    *,
    mfe_ticks_int: int,
    sum_tr_n_ticks_int: int,
    denom_n: int,
    tick_size: float,
    cost_px: float,
    atr_n_f64: float,
    up_thr: str = "1.5",
) -> Dict[str, Any]:
    """Exact integer-tick rational unilateral threshold check `(MFE - cost) / ATR_n >= 1.5`."""
    tick_q = _to_exact_fraction(f"{float(tick_size):.12f}".rstrip("0").rstrip("."))
    atr_q = Fraction(int(sum_tr_n_ticks_int), int(denom_n)) * tick_q
    mfe_q = Fraction(int(mfe_ticks_int), 1) * tick_q
    c_str = f"{float(cost_px):.12f}".rstrip("0").rstrip(".") or "0"
    c_q = _to_exact_fraction(c_str)
    up_q = _to_exact_fraction(up_thr)

    ratio_q = (mfe_q - c_q) / atr_q
    hit_exact = bool(ratio_q >= up_q)
    ratio_f64 = (float(mfe_ticks_int) * float(tick_size) - float(cost_px)) / float(atr_n_f64)
    hit_f64 = bool(ratio_f64 >= float(up_q))
    return {
        "hit_exact": hit_exact,
        "hit_f64": hit_f64,
        "f64_boundary_flipped": bool(hit_exact != hit_f64),
        "ratio_exact_fraction": f"{ratio_q.numerator}/{ratio_q.denominator}",
    }


def validate_e1_lowerbound_and_5class_partition(rec: Mapping[str, Any], context: str = "e1_lb") -> Dict[str, Any]:
    """Verify E03-G3 item 3 mathematical lower-bound inequalities & 5-class partition closure:
    - 5 classes (`EXITED_BEFORE_UP_HIT`, `UP_HIT_BEFORE_EXIT`, `SAME_BAR_AMBIGUOUS`, `NEVER_HIT_WITHIN_H32`, `RIGHT_CENSORED`)
      must sum to `n_total_subset`;
    - Cumulative cross-sectional lower bounds `E_8 <= E_{8 U 16} <= EXITED_BEFORE_UP_HIT` AND individual
      `E_8 <= EXITED_BEFORE_UP_HIT`, `E_{16} <= EXITED_BEFORE_UP_HIT`, plus Venn identity
      `E_{8 U 16} == E_8 + E_{16} - E_{8 & 16}` must hold identically!
    """
    n_tot = int(rec["n_subset_total"])
    c5 = rec["timing_5class_counts"]
    missing_keys = [k for k in E1_TIMING_5_CLASSES if k not in c5]
    if missing_keys:
        raise E03ContractError("E1_5CLASS_MISSING_KEYS", f"[{context}] missing {missing_keys}")
    s5 = sum(int(c5[k]) for k in E1_TIMING_5_CLASSES)
    if s5 != n_tot or any(int(c5[k]) < 0 for k in E1_TIMING_5_CLASSES):
        raise E03ContractError("E1_5CLASS_PARTITION_MISMATCH", f"[{context}] sum={s5} != total={n_tot}")

    ex_before = int(c5["EXITED_BEFORE_UP_HIT"])
    lb_h8 = int(rec["lower_bound_H8"])
    lb_h16_single = int(rec["single_snapshot_lower_bound_H16"])
    lb_h8_and_h16 = int(rec["both_H8_and_H16_snapshot_count"])
    lb_cum_h8_h16 = int(rec["cumulative_lower_bound_H8_or_H16"])
    unobserved_gap = int(rec["same_window_exited_before_up_gap"])

    if lb_cum_h8_h16 != lb_h8 + lb_h16_single - lb_h8_and_h16:
        raise E03ContractError("E1_VENN_IDENTITY_BROKEN", f"[{context}] {lb_cum_h8_h16} != {lb_h8}+{lb_h16_single}-{lb_h8_and_h16}")
    if not (0 <= lb_h8 <= lb_cum_h8_h16 <= ex_before):
        raise E03ContractError(
            "E1_LOWER_BOUND_INEQUALITY_VIOLATION",
            f"[{context}] Violated 0 <= lb_H8({lb_h8}) <= lb_H8_or_H16({lb_cum_h8_h16}) <= EXITED_BEFORE_UP_HIT({ex_before})",
        )
    if not (0 <= lb_h16_single <= ex_before):
        raise E03ContractError(
            "E1_SINGLE_H16_LOWER_BOUND_VIOLATION",
            f"[{context}] Violated lb_H16_single({lb_h16_single}) <= EXITED_BEFORE_UP_HIT({ex_before})",
        )
    if lb_cum_h8_h16 + unobserved_gap != ex_before:
        raise E03ContractError("E1_GAP_CLOSURE_MISMATCH", f"[{context}] {lb_cum_h8_h16} + {unobserved_gap} != {ex_before}")

    return {
        "context": context,
        "partition_closed_100pct": True,
        "monotonic_cumulative_inequality_holds": True,
        "single_snapshot_bounds_hold": True,
    }


def assert_zero_forbidden_modules_loaded(
    modules_map: Optional[Mapping[str, Any]] = None,
    context: str = "e03_runtime",
) -> Dict[str, Any]:
    import sys

    mod_keys = list((sys.modules if modules_map is None else modules_map).keys())
    loaded_bad: List[str] = []
    for mk in sorted(mod_keys):
        root_pkg = mk.split(".")[0]
        if root_pkg in FORBIDDEN_LEGACY_IMPORT_ROOTS or mk in FORBIDDEN_LEGACY_IMPORT_ROOTS:
            loaded_bad.append(mk)
    if loaded_bad:
        raise E03ContractError(
            "FORBIDDEN_LEGACY_MODULE_IN_SYS_MODULES",
            f"[{context}] forbidden modules loaded in sys.modules: {loaded_bad}",
        )
    return {
        "context": context,
        "forbidden_roots_checked": list(FORBIDDEN_LEGACY_IMPORT_ROOTS),
        "loaded_forbidden_modules": [],
        "data_adapter_in_sys_modules": False,
        "passed": True,
    }


def scan_e03_step1_sources_ast_strict(py_paths: Sequence[Path]) -> Dict[str, Any]:
    """AST static scanner proving:
    1. ZERO imports of `e08_backtest`, `quant_lib`, `data_adapter`, `test_core_v1`, `live_monitor`, `research_ui`;
    2. ZERO calls/attributes to silent NaN imputation (`nanmedian`, `nanmean`, `nan_to_num`, `fillna`, `interpolate`, `bfill`, `ffill`, `*Imputer`);
    3. `REM-E03-S1-04`: ZERO references to legacy `r2p_oof_predictions` or `prob_R_` / `prob_GBDT_` / `prob_TrainOnly_` / `prob_ElasticNet_`
       anywhere in Step 1 functional runner/math modules (excluding verifier/test rule constants).
    """
    import_violations: List[Dict[str, Any]] = []
    imputation_violations: List[Dict[str, Any]] = []
    legacy_prob_violations: List[Dict[str, Any]] = []
    scanned_files: List[str] = []

    forbidden_prob_substrings = (
        "r2p_oof_predictions",
        "prob_R_full",
        "prob_R_pure",
        "prob_R_vol",
        "prob_TrainOnly_",
        "prob_ElasticNet_",
        "prob_TwoStage_",
        "prob_GBDT_",
    )

    for p in sorted(py_paths, key=lambda x: str(x)):
        rel = p.name
        scanned_files.append(rel)
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(p))
        check_prob_strings = rel not in ("e03_contracts.py", "e03_step1_verify.py", "test_e03_step1.py")

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_name = alias.name.split(".")[0]
                    if root_name in FORBIDDEN_LEGACY_IMPORT_ROOTS:
                        import_violations.append({"file": rel, "lineno": node.lineno, "import": alias.name})
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root_name = mod.split(".")[0] if mod else ""
                if root_name in FORBIDDEN_LEGACY_IMPORT_ROOTS:
                    import_violations.append({"file": rel, "lineno": node.lineno, "import": mod})
            elif isinstance(node, ast.Attribute):
                if node.attr in FORBIDDEN_IMPUTATION_ATTRS:
                    imputation_violations.append({"file": rel, "lineno": node.lineno, "attr": node.attr})
            elif isinstance(node, ast.Name):
                if node.id in FORBIDDEN_IMPUTATION_ATTRS:
                    imputation_violations.append({"file": rel, "lineno": node.lineno, "name": node.id})
            elif check_prob_strings and isinstance(node, ast.Constant) and isinstance(node.value, str):
                for sub_s in forbidden_prob_substrings:
                    if sub_s in node.value:
                        legacy_prob_violations.append({"file": rel, "lineno": node.lineno, "token": sub_s})

    passed = (len(import_violations) == 0) and (len(imputation_violations) == 0) and (len(legacy_prob_violations) == 0)
    return {
        "n_files_scanned": len(scanned_files),
        "scanned_files": scanned_files,
        "import_violations": import_violations,
        "imputation_violations": imputation_violations,
        "legacy_prob_violations": legacy_prob_violations,
        "zero_forbidden_imports": len(import_violations) == 0,
        "zero_imputation_calls": len(imputation_violations) == 0,
        "zero_legacy_oof_prob_references": len(legacy_prob_violations) == 0,
        "passed": passed,
    }


def derive_e03_seed(
    scenario: str,
    rep_idx: int,
    *,
    seed_root: int = SEED_ROOT,
    namespace: str = STEP1_PREFLIGHT_NAMESPACE,
    allow_step2_formal: bool = False,
) -> Tuple[str, int]:
    """Deterministic 64-bit integer seed derivation; physically locks `E03_STEP2_FORMAL_N2000` in Step 1."""
    ns = str(namespace).strip()
    if not allow_step2_formal and ("FORMAL" in ns.upper() or ns == STEP2_FORMAL_RESERVED_NAMESPACE):
        raise FormalNamespaceLockedError(
            "STEP2_FORMAL_SEED_NAMESPACE_LOCKED_IN_STEP1",
            f"Namespace '{ns}' is locked in Step 1 (only Step 1 preflight/design/proof/determinism namespaces permitted).",
        )
    if int(rep_idx) <= 0:
        raise E03ContractError("INVALID_REP_IDX", f"rep_idx must be >= 1, got {rep_idx}")
    run_id = f"{ns}__{scenario}__R{int(rep_idx):04d}"
    digest = hashlib.sha256(f"{int(seed_root)}|{ns}|{scenario}|{int(rep_idx)}".encode("utf-8")).digest()
    seed_64 = int.from_bytes(digest[:8], "big")
    return run_id, seed_64


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Tuple[float, float]:
    if n <= 0 or k < 0 or k > n:
        raise E03ContractError("INVALID_WILSON_COUNTS", f"Invalid k={k}, n={n}")
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = p + z2 / (2.0 * float(n))
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return (center - half) / denom, (center + half) / denom


def evaluate_wilson_formal_gate_n2000(
    mode: str,
    k: int,
    n: int = FORMAL_CALIBRATION_N,
    *,
    is_preflight_only: bool = False,
) -> Dict[str, Any]:
    """Exact LC5-RC2 §4.3 Wilson count gate (`z = 1.95996398454`):
    - FPR (`N=2000`): `0..126` PASS, `127..173` HOLD, `>=174` FAIL
    - POWER (`N=2000`): `>=1636` PASS, `1565..1635` HOLD, `<=1564` FAIL
    Never grants `CALIBRATION_PASS` when `n != 2000` or `is_preflight_only=True`.
    """
    if mode not in ("FPR", "POWER"):
        raise E03ContractError("INVALID_WILSON_MODE", f"Invalid mode={mode}")
    lo, hi = wilson_ci_95(k, n)
    if mode == "FPR":
        math_verdict = "PASS" if hi <= FPR_TOLERANCE_UPPER else ("FAIL" if lo > FPR_TOLERANCE_UPPER else "HOLD")
    else:
        math_verdict = "PASS" if lo >= POWER_FLOOR_LOWER else ("FAIL" if hi < POWER_FLOOR_LOWER else "HOLD")
    formal_allowed = (n == FORMAL_CALIBRATION_N) and (not is_preflight_only) and (math_verdict == "PASS")
    status = (
        "PREFLIGHT_N20_NOT_FORMAL_CALIBRATION"
        if is_preflight_only or n != FORMAL_CALIBRATION_N
        else (f"CALIBRATION_{math_verdict}" if math_verdict == "PASS" else math_verdict)
    )
    return {
        "mode": mode,
        "k": int(k),
        "n": int(n),
        "rate": float(k) / float(n),
        "wilson_low": lo,
        "wilson_high": hi,
        "math_boundary_verdict": math_verdict,
        "formal_status": status,
        "formal_pass_allowed": formal_allowed,
    }


def audit_v3a_donor_trace_sorted(
    buckets: Mapping[str, Sequence[Tuple[str, Sequence[int], Sequence[float]]]],
    perm_map: Mapping[str, Sequence[str]],
) -> Dict[str, Any]:
    """OBS-03 deterministic donor map auditor (`sorted(don_gids)[0]`, zero arbitrary `next(iter(set))`)."""
    n_groups = 0
    n_swapped = 0
    n_singletons = 0
    trace_entries: List[str] = []

    for bkey in sorted(buckets.keys()):
        grp_list = sorted(buckets[bkey], key=lambda x: str(x[0]))
        gids = [str(g[0]) for g in grp_list]
        n_b = len(gids)
        n_groups += n_b
        if n_b == 1:
            n_singletons += 1
            trace_entries.append(f"{bkey}:{gids[0]}->{gids[0]}")
            continue
        donors = [str(x) for x in perm_map[bkey]]
        if sorted(donors) != gids:
            raise E03ContractError("OBS03_INVALID_BIJECTION", f"Bucket {bkey} donors not a bijection")
        for rec_id, don_id in zip(gids, donors):
            if rec_id != don_id:
                n_swapped += 1
            trace_entries.append(f"{bkey}:{rec_id}->{don_id}")

    return {
        "n_buckets": len(buckets),
        "n_groups_total": n_groups,
        "n_singleton_buckets": n_singletons,
        "n_groups_swapped": n_swapped,
        "uses_sorted_deterministic_tiebreak": True,
        "trace_sha256": hashlib.sha256("\n".join(trace_entries).encode("utf-8")).hexdigest(),
        "passed": True,
    }


def compare_cross_arch(
    a: Any,
    b: Any,
    *,
    float_tol: float = FLOAT64_TOL,
    ignore_keys: Iterable[str] = (),
) -> Dict[str, Any]:
    """OBS-02 Cross-OS / Cross-Process comparator (`0` discrete diffs, continuous diff `<= float_tol`)."""
    ign = set(ignore_keys)
    discrete_diffs: List[str] = []
    max_float_diff = 0.0
    float_violations: List[str] = []

    def _rec(x: Any, y: Any, pth: str) -> None:
        nonlocal max_float_diff
        if type(x) is bool or type(y) is bool:
            if type(x) is not type(y) or x != y:
                discrete_diffs.append(f"{pth}: {x!r} != {y!r}")
            return
        if isinstance(x, int) and isinstance(y, int):
            if x != y:
                discrete_diffs.append(f"{pth}: {x} != {y}")
            return
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            fx, fy = float(x), float(y)
            if math.isnan(fx) and math.isnan(fy):
                return
            if math.isfinite(fx) != math.isfinite(fy):
                float_violations.append(f"{pth}: non-finite mismatch {fx} vs {fy}")
                return
            d = abs(fx - fy)
            if d > max_float_diff:
                max_float_diff = d
            if d > float_tol:
                float_violations.append(f"{pth}: |{fx} - {fy}| = {d:.3e} > {float_tol:.1e}")
            return
        if type(x) is not type(y):
            discrete_diffs.append(f"{pth}: type {type(x).__name__} != {type(y).__name__}")
            return
        if isinstance(x, Mapping):
            kx = sorted(k for k in x.keys() if k not in ign)
            ky = sorted(k for k in y.keys() if k not in ign)
            if kx != ky:
                discrete_diffs.append(f"{pth}: keys {kx} != {ky}")
                return
            for k in kx:
                _rec(x[k], y[k], f"{pth}.{k}")
            return
        if isinstance(x, (list, tuple)):
            if len(x) != len(y):
                discrete_diffs.append(f"{pth}: len {len(x)} != {len(y)}")
                return
            for idx, (xi, yi) in enumerate(zip(x, y)):
                _rec(xi, yi, f"{pth}[{idx}]")
            return
        if x != y:
            discrete_diffs.append(f"{pth}: {x!r} != {y!r}")

    _rec(a, b, "$")
    return {
        "discrete_diff_count": len(discrete_diffs),
        "discrete_diffs": discrete_diffs[:20],
        "float_violation_count": len(float_violations),
        "float_violations": float_violations[:20],
        "max_abs_float_diff": max_float_diff,
        "float_tol": float_tol,
        "passed": len(discrete_diffs) == 0 and len(float_violations) == 0,
    }
