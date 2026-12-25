"""E02 Step 1 Pure-Stdlib Governance Contracts, Feature Schema & Parent-Graph Metadata,
AST Anti-Imputation / Anti-Legacy-Import Scanners, Wilson Gate, OBS-02 Cross-Arch Comparator,
and OBS-03 Deterministic Sorted Donor Auditor.

ZERO third-party dependencies (pure Python standard library only) so cloud Linux x86_64
can run all contract, AST, Wilson, OBS-02, OBS-03, and bundle-verification checks cleanly.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

WORK_ORDER_ID = "E02"
WORK_ORDER_SUBTITLE = "WO-R2-ATR60-02_A_DENOMINATOR_ATTRIBUTION_PATH_1A"
AUTHORIZED_STAGE = "STEP_1_ONLY"
STEP2_CALIBRATION_STATUS = "CALIBRATION_NOT_RUN"
STEP3_SCIENCE_STATUS = "NOT_RUN_BLIND_Y_LOCKED"
FILL_BRIDGE_G0_STATUS = "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED"
HISTORICAL_INCIDENT_ID = "INC-E01-S2-01"

D_CUTOFF_SHANGHAI_SEC: int = 1704067200  # 2024-01-01 00:00:00 Shanghai wall-clock
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS: int = D_CUTOFF_UTC_SEC * 1_000_000_000  # 1704038400000000000

SEED_ROOT: int = 20261216
STEP1_PREFLIGHT_NAMESPACE: str = "E02_STEP1_PREFLIGHT_N20"
STEP1_P1_DESIGN_NAMESPACE: str = "E02_P1_BETA_DESIGN_SET"
STEP1_DETERMINISM_NAMESPACE: str = "E02_STEP1_CROSS_PROC_N5"
STEP2_FORMAL_RESERVED_NAMESPACE: str = "E02_STEP2_FORMAL_N2000"

WILSON_Z_95: float = 1.95996398454
FORMAL_CALIBRATION_N: int = 2000
FPR_TOLERANCE_UPPER: float = 0.075
POWER_FLOOR_LOWER: float = 0.80

# L-tier budget limits (BLUEPRINT_RC2.md §11 & E02_ANTIGRAVITY.md §1)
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

# Window + derived prewarm + 4-bar buffer constants (BLUEPRINT_RC2.md §4.1 & E02_ANTIGRAVITY.md §3.1)
INPUT_WINDOW_BARS: int = 128
DERIVED_MA120_PREWARM_BARS: int = 120
EMBARGO_BUFFER_BARS: int = 4
EMBARGO_BEFORE_WIN_START_BARS: int = 128  # 128 >= 120 (MA120 prewarm) + 4 (buffer) = 124 bars

TF_SECONDS_PURE: Dict[str, int] = {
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

FORBIDDEN_TRANSFER_5_SET: frozenset[str] = frozenset(
    {"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"}
)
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
    "SimpleImputer",
    "KNNImputer",
    "IterativeImputer",
)

# Forbidden outcome / legacy score columns that MUST NEVER be projected in Step 1 (blind-Y lock)
STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS: frozenset[str] = frozenset(
    {
        "y_primary",
        "Y14",
        "Y60",
        "net_advance_h32",
        "net_advance_atr_H8",
        "net_advance_atr_H16",
        "net_advance_atr_H32",
        "net_advance_atr_H48",
        "is_l1_l2_strict",
        "l1_l2_eval_valid",
        "forensic_class_strict",
        "forensic_class_strict_le23",
        "fp_strict_world_close",
        "fp_strict_world_close_bar",
        "fp_strict_r2_1t",
        "fp_strict_r2_1t_bar",
        "fp_strict_r2_2t",
        "fp_legacy_world_close",
        "fp_legacy_r2_1t",
        "post_exit_world_class",
        "obs01b_narrow_band_hit",
    }
)

# Sealed upstream SHA-256 registry
SEALED_PROTECTED_SHA256: Dict[str, str] = {
    "runs/evolution_ledger.jsonl": "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563",
    "work/dual_route_sandbox_v1/E00_REVIEW.zip": "e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77",
    "work/e01_data_bridge_v1/E01_STEP1_REVIEW.zip": "5c1b7bb956d8f21799b4ab9ba682550207fc0b80b618a23df62239f27f2bc090",
    "work/e01_data_bridge_v1/E01_STEP2_REVIEW.zip": "53e04bf3e5dca769dab2440979d87c0858e0d08489c40c7d0a9dd4fce7bb8e08",
    "work/e01_data_bridge_v1/E01_STEP2_REV2_REVIEW.zip": "6228dbbcf63c31db8988dd923d9d3468096acdaff107c19dcd631cca45e47b17",
    "work/e01_data_bridge_v1/E01_REVIEW.zip": "30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111",
    "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md": "d550ceddf4dfe9e66d6812708dd8f359fbe2f1856a2d50b295f58e55c3a8c9bf",
    "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md": "8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd",
    "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE.md": "8aef24437998da0235f53424318ff211dc2801e9539a8f2297de388e115bd658",
    "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md": "8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6",
    "handoff/lifecycle_to_batch5_20261216/E01_ANTIGRAVITY.md": "6456f73c79dd93e77ebccb4a02fe523f40e961ea8604473b9a3a8a0f6a2812dd",
    "handoff/lifecycle_to_batch5_20261216/E01_GEMINI.md": "a169b65f16974c8578283b3c88a2aefbf3ecb88b88cd1e8262177b380296861f",
    "handoff/lifecycle_to_batch5_20261216/E02_ANTIGRAVITY.md": "2d2da82d91edc9e05230efdb01a7b36b63af38a64c7fd5a0a39b4314d124ec76",
    "handoff/lifecycle_to_batch5_20261216/E02_GEMINI.md": "dd61d62fc10c3db586c94de0a7ff655a4c764764e31990d647d99f0760b4c8cc",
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

# Exact 18 Layer-2 (< 60% valid) HOLD slots from E01 Step 3 (E02-G1)
LAYER2_18_HOLD_SLOTS: Tuple[Dict[str, Any], ...] = (
    {"slot_id": "L2_HOLD_01", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "60m", "coverage_pct": 24.5891, "disposition": "HOLD_PARTIAL_CACHE_24P59PCT_DIAGNOSTIC_ONLY"},
    {"slot_id": "L2_HOLD_02", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "240m", "coverage_pct": 0.0, "disposition": "HOLD_ZERO_W128_CACHE_EXCLUDED"},
    {"slot_id": "L2_HOLD_03", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "60m", "coverage_pct": 21.659, "disposition": "HOLD_B2_NOT_IN_E02_SELECTION"},
    {"slot_id": "L2_HOLD_04", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "120m", "coverage_pct": 2.1053, "disposition": "HOLD_B2_NOT_IN_E02_SELECTION"},
    {"slot_id": "L2_HOLD_05", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "LEGACY_W128_CACHE_TF", "timeframe": "240m", "coverage_pct": 0.0, "disposition": "HOLD_B2_NOT_IN_E02_SELECTION"},
    {"slot_id": "L2_HOLD_06", "cohort": "Cohort_W2_A1_SB1_ShortTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 58.7429, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_07", "cohort": "Cohort_W2_A1_SB1_ShortTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 56, "col_name": "rail_35_60_damping_ratio", "valid_pct": 58.7515, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_08", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 59.1992, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_09", "cohort": "Cohort_W2_A2_SB1_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 56, "col_name": "rail_35_60_damping_ratio", "valid_pct": 58.9112, "disposition": "HOLD_LT60PCT_EXCLUDED"},
    {"slot_id": "L2_HOLD_10", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 30, "col_name": "rail_10_20_damping_ratio", "valid_pct": 54.0659, "disposition": "HOLD_B2_NOT_IN_E02_SELECTION"},
    {"slot_id": "L2_HOLD_11", "cohort": "Cohort_W2_B2_Evo2A_MainTF", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 43, "col_name": "rail_20_35_damping_ratio", "valid_pct": 42.4176, "disposition": "HOLD_B2_NOT_IN_E02_SELECTION"},
    {"slot_id": "L2_HOLD_12", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 30, "col_name": "rail_10_20_damping_ratio", "valid_pct": 30.1946, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_13", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 174, "col_name": "a_onset_age_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_14", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 175, "col_name": "a_confirm_age_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_15", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 176, "col_name": "a_impulse_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_16", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 177, "col_name": "a_pre_slope_120", "valid_pct": 56.0578, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_17", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 188, "col_name": "b_dtau_60_120", "valid_pct": 50.6591, "disposition": "HOLD_D1_NOT_IN_E02"},
    {"slot_id": "L2_HOLD_18", "cohort": "d1", "slot_type": "NPZ_FEATURE_COL", "key": "W", "col_idx": 189, "col_name": "b_order_sign_60_120", "valid_pct": 50.6591, "disposition": "HOLD_D1_NOT_IN_E02"},
)

# E02-G2 Layer-1 STRICT long-MA HOLD indicators (forbidden as hard gates)
LAYER1_STRICT_LONG_MA_HOLDS: Tuple[Dict[str, Any], ...] = (
    {"timeframe": "60m", "indicators": ["MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
    {"timeframe": "120m", "indicators": ["MA300", "dMA300", "MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
    {"timeframe": "240m", "indicators": ["ATR240", "dATR240", "MA300", "dMA300", "MA600", "dMA600"], "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", "status": "HOLD_LT60PCT_FORBIDDEN_AS_HARD_GATE"},
)

# Pure constant feature schemas (ZERO quant_lib imports!)
MA_POOL_W1: Tuple[int, ...] = (5, 10, 20, 35, 50, 60, 120)
CASCADE_PAIRS_W1: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 60), (20, 60), (60, 120))
RAIL_PAIRS_W1: Tuple[Tuple[int, int], ...] = ((10, 20), (20, 35), (35, 60))
BLOCK_F_HORIZONS_W1: Tuple[int, ...] = (1, 3, 5)

POOL_TF_VOCABS_PURE: Dict[str, Tuple[str, ...]] = {
    "Cohort_W2_A2_SB1_MainTF": ("30m", "60m", "240m"),
    "Cohort_W2_B2_Evo2A_MainTF": ("30m", "60m", "120m", "240m"),
    "Cohort_W2_A1_SB1_ShortTF": ("10m", "15m"),
}

S_COMPACT_INDICES_PURE: Tuple[int, ...] = (
    8, 11, 14, 17, 20, 23, 26,
    9, 12, 15, 18, 21, 24, 27,
    1, 4,
)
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

# OBS-E02-01 Algebraic V1-homologous / unsigned volatility-scale proxy exclusion registry
OBS_E02_01_PROXY_EXCLUSIONS: Dict[str, Dict[str, Any]] = {
    "K_phys__atr_ratio_14_60": {
        "block": "K_phys",
        "raw_col": "atr_ratio_14_60",
        "formula": "ATR14_t / mean(TR_{t-59..t}) = exp(q)",
        "uses_side_direction": False,
        "exclusion_code": "EXACT_V1_HOMOLOGOUS_VOL_RATIO_EXP_Q",
        "reason": "Exact exponential of V0/V1 control q = log(ATR14 / ATR60); banned by BLUEPRINT_RC2 §3.3.7 & §05 E02.",
    },
    "K_phys__range_compression_5_20": {
        "block": "K_phys",
        "raw_col": "range_compression_5_20",
        "formula": "mean(H - L, 5) / mean(H - L, 20)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_VOL_TERM_RATIO_OBS_E02_01",
        "reason": "Unsigned 5-vs-20 bar amplitude/volatility term-structure ratio (zero side direction); excluded per OBS-E02-01 & §05 E02.",
    },
    "K_phys__gap_abs_mean5": {
        "block": "K_phys",
        "raw_col": "gap_abs_mean5",
        "formula": "mean(|O_j - C_{j-1}| / ATR14_j, j in t-4..t)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_GAP_VOL_RATIO_OBS_E02_01",
        "reason": "Unsigned 5-bar inter-bar jump amplitude relative to ATR14 (zero side direction); excluded per OBS-E02-01 & §05 E02.",
    },
    "S_compact_16D__range_atr": {
        "block": "S_compact_16D",
        "raw_col": "range_atr",
        "formula": "arcsinh((H_t - L_t) / ATR14_t)",
        "uses_side_direction": False,
        "exclusion_code": "SECONDARY_UNSIGNED_BAR_RANGE_ATR_RATIO_OBS_E02_01",
        "reason": "Unsigned 1-bar high-low amplitude to ATR14 volatility ratio (r4 channel 4 parity=+1, zero side direction); excluded per OBS-E02-01 & §05 E02.",
    },
}

EMPIRICAL_V1_SPLINE_COLLINEARITY_R2_MAX: float = 0.50


class E02ContractError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class ForbiddenCutoffError(E02ContractError):
    pass


class ForbiddenSymbolError(E02ContractError):
    pass


class BlindYViolationError(E02ContractError):
    pass


class ImputationForbiddenError(E02ContractError):
    pass


class HomologousProxyLeakError(E02ContractError):
    pass


class FormalNamespaceLockedError(E02ContractError):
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


def hash16_str(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def assert_d_allowed_symbol(symbol: str, context: str = "e02") -> str:
    s = str(symbol).strip()
    if s in FORBIDDEN_TRANSFER_5_SET:
        raise ForbiddenSymbolError("FORBIDDEN_T5_SYMBOL", f"[{context}] T5 transfer symbol '{s}' forbidden in D.")
    if s in FORBIDDEN_PRECIOUS_METALS_SET:
        raise ForbiddenSymbolError("FORBIDDEN_PRECIOUS_METAL", f"[{context}] '{s}' outside 15-symbol universe.")
    if s not in DOMESTIC_ALLOWED_10_SET:
        raise ForbiddenSymbolError("SYMBOL_NOT_IN_D_WHITELIST_10", f"[{context}] '{s}' not in DOMESTIC_ALLOWED_10.")
    return s


def assert_d_cutoff_shanghai(ts_sec: int, field_name: str = "ts", context: str = "e02") -> int:
    t = int(ts_sec)
    if t >= D_CUTOFF_SHANGHAI_SEC:
        raise ForbiddenCutoffError(
            "POST_2023_SHANGHAI_CUTOFF_BREACH",
            f"[{context}] {field_name}={t} >= {D_CUTOFF_SHANGHAI_SEC} (2024-01-01 00:00:00 Shanghai).",
        )
    return t


def assert_step1_blind_columns(columns: Sequence[str], context: str = "step1_projection") -> Tuple[str, ...]:
    cols = tuple(str(c) for c in columns)
    bad = [c for c in cols if c in STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS or c.startswith("prob_")]
    if bad:
        raise BlindYViolationError(
            "STEP1_BLIND_Y_OUTCOME_OR_SCORE_PROJECTION_FORBIDDEN",
            f"[{context}] attempted to project forbidden outcome/score columns in Step 1: {bad}",
        )
    return cols


def assert_oof_pushdown_filters_strict(filters: Optional[Sequence[Tuple[Any, ...]]], context: str = "r2p_oof") -> None:
    if not filters:
        raise ForbiddenCutoffError("MISSING_OOF_PRE2024_PUSHDOWN", f"[{context}] empty pushdown filters forbidden.")
    has_fold_lt_2024 = False
    for flt in filters:
        if len(flt) == 3 and str(flt[0]) in ("fold", "val_year") and str(flt[1]) in ("<", "<="):
            bound = int(flt[2])
            if (str(flt[1]) == "<" and bound <= 2024) or (str(flt[1]) == "<=" and bound <= 2023):
                has_fold_lt_2024 = True
    if not has_fold_lt_2024:
        raise ForbiddenCutoffError(
            "OOF_PUSHDOWN_DOES_NOT_EXCLUDE_2024",
            f"[{context}] filters={filters} fail to enforce fold < 2024.",
        )


def assert_zero_forbidden_modules_loaded(
    modules_map: Optional[Mapping[str, Any]] = None,
    context: str = "e02_runtime",
) -> Dict[str, Any]:
    import sys

    mod_keys = list((sys.modules if modules_map is None else modules_map).keys())
    loaded_bad: List[str] = []
    for mk in sorted(mod_keys):
        root_pkg = mk.split(".")[0]
        if root_pkg in FORBIDDEN_LEGACY_IMPORT_ROOTS or mk in FORBIDDEN_LEGACY_IMPORT_ROOTS:
            loaded_bad.append(mk)
    if loaded_bad:
        raise E02ContractError(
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


def scan_python_sources_ast_strict(py_paths: Sequence[Path]) -> Dict[str, Any]:
    """AST static scanner proving:
    1. ZERO imports of `e08_backtest`, `quant_lib`, `data_adapter`, `test_core_v1`, `live_monitor`, `research_ui`;
    2. ZERO calls/references to silent NaN imputation (`nanmedian`, `nanmean`, `nan_to_num`, `fillna`, `*Imputer`).
    """
    import_violations: List[Dict[str, Any]] = []
    imputation_violations: List[Dict[str, Any]] = []
    scanned_files: List[str] = []

    for p in sorted(py_paths, key=lambda x: str(x)):
        rel = p.name
        scanned_files.append(str(p))
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(p))
        # Do not flag string constants in contracts/tests that list forbidden names; only flag actual Import & Call/Attribute usage!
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

    return {
        "n_files_scanned": len(scanned_files),
        "import_violations": import_violations,
        "imputation_violations": imputation_violations,
        "zero_forbidden_imports": len(import_violations) == 0,
        "zero_imputation_calls": len(imputation_violations) == 0,
        "passed": len(import_violations) == 0 and len(imputation_violations) == 0,
    }


def derive_e02_seed(
    scenario: str,
    rep_idx: int,
    *,
    seed_root: int = SEED_ROOT,
    namespace: str = STEP1_PREFLIGHT_NAMESPACE,
    allow_step2_formal: bool = False,
) -> Tuple[str, int]:
    """Deterministic 64-bit integer seed derivation; physically locks Step 2 formal N=2000 namespace in Step 1."""
    ns = str(namespace).strip()
    if not allow_step2_formal and ("FORMAL" in ns.upper() or ns == STEP2_FORMAL_RESERVED_NAMESPACE):
        raise FormalNamespaceLockedError(
            "STEP2_FORMAL_SEED_NAMESPACE_LOCKED_IN_STEP1",
            f"Namespace '{ns}' is locked in Step 1 (only Step 1 preflight/design/determinism namespaces permitted).",
        )
    if int(rep_idx) <= 0:
        raise E02ContractError("INVALID_REP_IDX", f"rep_idx must be >= 1, got {rep_idx}")
    run_id = f"{ns}__{scenario}__R{int(rep_idx):04d}"
    digest = hashlib.sha256(f"{int(seed_root)}|{ns}|{scenario}|{int(rep_idx)}".encode("utf-8")).digest()
    seed_64 = int.from_bytes(digest[:8], "big")
    return run_id, seed_64


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Tuple[float, float]:
    if n <= 0 or k < 0 or k > n:
        raise E02ContractError("INVALID_WILSON_COUNTS", f"Invalid k={k}, n={n}")
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = p + z2 / (2.0 * float(n))
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return (center - half) / denom, (center + half) / denom


def exact_binomial_prob(n: int, low: int, high: int, p_str: str) -> float:
    if low > high or low < 0 or high > n:
        raise E02ContractError("INVALID_BINOM_RANGE", f"Invalid [{low},{high}] for n={n}")
    a, b = Fraction(p_str).as_integer_ratio()
    num = sum(math.comb(n, i) * (a**i) * ((b - a) ** (n - i)) for i in range(low, high + 1))
    return float(Fraction(num, b**n))


def evaluate_wilson_formal_gate_n2000(mode: str, k: int, n: int = FORMAL_CALIBRATION_N, *, is_preflight_only: bool = False) -> Dict[str, Any]:
    """Exact LC5-RC2 §4.3 Wilson count gate:
    - FPR (N=2000): 0..126 PASS, 127..173 HOLD, >=174 FAIL
    - POWER (N=2000): >=1636 PASS, 1565..1635 HOLD, <=1564 FAIL
    Never grants empirical CALIBRATION_PASS when n != 2000 or is_preflight_only=True.
    """
    if mode not in ("FPR", "POWER"):
        raise E02ContractError("INVALID_WILSON_MODE", f"Invalid mode={mode}")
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
    donor_trace: Sequence[Mapping[str, Any]],
    allowed_cutoff_ts: int,
    expected_event_ids: Set[str],
    expected_group_lengths: Mapping[str, int],
) -> Dict[str, Any]:
    """OBS-03 deterministic donor trace auditor: replaces unordered `next(iter(don_gids))` with `sorted(don_gids)[0]`."""
    errors: List[Dict[str, Any]] = []
    rec_ids = [str(t["recipient_event_id"]) for t in donor_trace]
    don_ids = [str(t["donor_event_id"]) for t in donor_trace]
    if len(set(rec_ids)) != len(rec_ids):
        errors.append({"code": "DUPLICATE_RECIPIENT_EVENT"})
    if len(set(don_ids)) != len(don_ids):
        errors.append({"code": "DUPLICATE_DONOR_EVENT"})
    if set(rec_ids) != expected_event_ids:
        errors.append({"code": "EVENT_SET_MISMATCH"})

    by_rec_group: Dict[str, List[Mapping[str, Any]]] = {}
    for row in donor_trace:
        by_rec_group.setdefault(str(row["recipient_group_id"]), []).append(row)
        if int(row["donor_maturity_at_ts"]) >= int(allowed_cutoff_ts):
            errors.append({"code": "FUTURE_OR_POST_CUTOFF_DONOR", "recipient_event_id": row["recipient_event_id"]})
        if str(row["recipient_stratum"]) != str(row["donor_stratum"]):
            errors.append({"code": "WRONG_STRATUM_OR_YEAR_DONOR", "recipient_event_id": row["recipient_event_id"]})

    for rec_gid in sorted(by_rec_group.keys()):
        members = by_rec_group[rec_gid]
        don_gids_sorted = sorted({str(m["donor_group_id"]) for m in members})
        if len(don_gids_sorted) != 1:
            errors.append({"code": "RIBBON_RESLICE_DETECTED", "recipient_group_id": rec_gid, "mixed_donor_groups": don_gids_sorted})
        # OBS-03 deterministic lexicographic pick: sorted(don_gids)[0]
        don_gid = don_gids_sorted[0]
        exp_rec_len = expected_group_lengths.get(rec_gid)
        exp_don_len = expected_group_lengths.get(don_gid)
        if exp_rec_len != len(members) or exp_don_len != exp_rec_len:
            errors.append({"code": "UNEQUAL_GROUP_LENGTH_DETECTED", "recipient_group_id": rec_gid, "donor_group_id": don_gid})
        for m in members:
            if int(m["row_pos_in_group"]) != int(m["donor_row_pos_in_group"]):
                errors.append({"code": "INTERNAL_ORDER_BROKEN", "recipient_event_id": m["recipient_event_id"]})

    return {
        "obs03_sorted_tiebreak_enforced": True,
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors[:20],
    }


DEFAULT_NONDETERMINISTIC_KEYS: frozenset[str] = frozenset(
    {
        "generated_at_utc",
        "started_at_utc",
        "finished_at_utc",
        "elapsed_wall_sec",
        "elapsed_wall_min",
        "cpu_user_sec",
        "cpu_sys_sec",
        "cpu_core_hours",
        "peak_rss_mib",
        "platform",
        "python_version",
        "pid",
    }
)


def compare_cross_arch(
    obj_a: Any,
    obj_b: Any,
    *,
    atol: float = 1e-10,
    ignore_keys: frozenset[str] = DEFAULT_NONDETERMINISTIC_KEYS,
    path: str = "$",
) -> Dict[str, Any]:
    """OBS-02 cross-architecture comparator:
    - Excludes non-deterministic timing/platform fields;
    - Discrete keys/types/bools/ints/strings 100% exact match (rejects bool-vs-int and int-vs-float spoofing);
    - Continuous floats finite & within `atol=1e-10` (rejects NaN/Inf).
    """
    diffs: List[Dict[str, Any]] = []
    max_float_diff = 0.0
    discrete_checked = 0
    float_checked = 0

    def _walk(a: Any, b: Any, cur: str) -> None:
        nonlocal max_float_diff, discrete_checked, float_checked
        if isinstance(a, bool) or isinstance(b, bool):
            discrete_checked += 1
            if type(a) is not type(b) or a != b:
                diffs.append({"path": cur, "reason": "BOOL_MISMATCH", "a": repr(a), "b": repr(b)})
            return
        if isinstance(a, int) and not isinstance(a, bool) or isinstance(b, int) and not isinstance(b, bool):
            discrete_checked += 1
            if type(a) is not int or type(b) is not int or a != b:
                diffs.append({"path": cur, "reason": "INT_OR_TYPE_MISMATCH", "a": repr(a), "b": repr(b)})
            return
        if isinstance(a, float) or isinstance(b, float):
            float_checked += 1
            if type(a) is not float or type(b) is not float:
                diffs.append({"path": cur, "reason": "FLOAT_TYPE_SPOOF", "a": repr(a), "b": repr(b)})
                return
            if not (math.isfinite(a) and math.isfinite(b)):
                diffs.append({"path": cur, "reason": "NON_FINITE_FLOAT", "a": repr(a), "b": repr(b)})
                return
            d = abs(a - b)
            if d > max_float_diff:
                max_float_diff = d
            if d > atol:
                diffs.append({"path": cur, "reason": "FLOAT_ATOL_EXCEEDED", "diff": d, "atol": atol})
            return
        if isinstance(a, str) or isinstance(b, str) or a is None or b is None:
            discrete_checked += 1
            if type(a) is not type(b) or a != b:
                diffs.append({"path": cur, "reason": "DISCRETE_VALUE_MISMATCH", "a": repr(a), "b": repr(b)})
            return
        if isinstance(a, list) and isinstance(b, list):
            discrete_checked += 1
            if len(a) != len(b):
                diffs.append({"path": cur, "reason": "LIST_LEN_MISMATCH", "len_a": len(a), "len_b": len(b)})
                return
            for idx, (xa, xb) in enumerate(zip(a, b)):
                _walk(xa, xb, f"{cur}[{idx}]")
            return
        if isinstance(a, dict) and isinstance(b, dict):
            ka = {k for k in a.keys() if k not in ignore_keys and not str(k).endswith("_hash")}
            kb = {k for k in b.keys() if k not in ignore_keys and not str(k).endswith("_hash")}
            discrete_checked += 1
            if ka != kb:
                diffs.append({"path": cur, "reason": "DICT_KEYS_MISMATCH", "only_a": sorted(ka - kb), "only_b": sorted(kb - ka)})
                return
            for k in sorted(ka):
                _walk(a[k], b[k], f"{cur}.{k}")
            return
        diffs.append({"path": cur, "reason": "UNSUPPORTED_OR_MISMATCHED_CONTAINER", "type_a": type(a).__name__, "type_b": type(b).__name__})

    _walk(obj_a, obj_b, path)
    return {
        "passed": len(diffs) == 0,
        "atol": atol,
        "discrete_items_checked": discrete_checked,
        "float_items_checked": float_checked,
        "max_float_abs_diff": max_float_diff,
        "diff_count": len(diffs),
        "diffs": diffs[:25],
    }
