"""Frozen M0, M1_unordered, and M1 feature registry inherited verbatim from W23-P0 (pure Python 3.9+ stdlib)."""

from __future__ import annotations

from typing import FrozenSet, Tuple

M0_BASE_FEATURES: Tuple[str, ...] = (
    "v1_q",
    "v1_q_valid",
    "v1_b",
    "v1_b_valid",
    "disp_1",
    "disp_1_valid",
    "disp_4",
    "disp_4_valid",
    "disp_16",
    "disp_16_valid",
)

M0_FOLD_DERIVED_FEATURES: Tuple[str, ...] = (
    "v1_b_z2",
    "v1_q_z2",
    "v1_bz_qz",
)

M0_ALL_FEATURES: Tuple[str, ...] = M0_BASE_FEATURES + M0_FOLD_DERIVED_FEATURES

AXIS2_CROSS_SECTION_FEATURES: Tuple[str, ...] = (
    "g_norm",
    "h_norm",
    "dev_c_ma10",
    "dev_c_ma20",
    "dev_c_ma35",
    "v10",
    "v20",
    "v35",
    "a10",
    "a20",
    "a35",
)

WIN32_UNORDERED_FEATURES: Tuple[str, ...] = (
    "win32_full_aligned_rate",
    "win32_partial_inner_only_rate",
    "win32_partial_outer_only_rate",
    "win32_full_reversed_rate",
    "win32_boundary_zero_rate",
    "win32_g_norm_mean",
    "win32_g_norm_std",
    "win32_g_norm_min",
    "win32_g_norm_max",
    "win32_v10_mean",
    "win32_v10_std",
    "win32_v20_mean",
    "win32_v20_std",
    "win32_touch_fast_mid_count",
    "win32_touch_mid_slow_count",
    "win32_spread_expand_count",
    "win32_bar_ret_mean",
    "win32_bar_ret_std",
    "win32_bar_range_mean",
    "win32_bar_range_max",
)

M1_UNORDERED_EXTRA_FEATURES: Tuple[str, ...] = AXIS2_CROSS_SECTION_FEATURES + WIN32_UNORDERED_FEATURES
M1_UNORDERED_ALL_FEATURES: Tuple[str, ...] = M0_ALL_FEATURES + M1_UNORDERED_EXTRA_FEATURES

M1_ORDERED_EXTRA_FEATURES: Tuple[str, ...] = (
    "aligned_streak_norm",
    "aligned_streak_left_censored",
    "pool_residence_span_norm",
    "pool_residence_left_censored",
    "win32_drawdown_from_fav_peak",
    "win32_rebound_from_adv_trough",
    "win32_fav_peak_age_norm",
    "win32_adv_trough_age_norm",
    "ev_spread_expand_occurred",
    "ev_spread_expand_age_norm",
    "ev_pullback_touch_fast_mid_occurred",
    "ev_pullback_touch_fast_mid_age_norm",
    "ev_pullback_touch_mid_slow_occurred",
    "ev_pullback_touch_mid_slow_age_norm",
    "ev_fast_turn_pos_occurred",
    "ev_fast_turn_pos_age_norm",
    "ev_a20_pos_streak_start_occurred",
    "ev_a20_pos_streak_start_age_norm",
    "pair_expand_vs_touch_fm",
    "pair_touch_fm_vs_fast_turn",
    "pair_touch_ms_vs_a20_start",
    "pair_fast_turn_vs_a20_start",
    "half_diff_g_norm",
    "half_diff_v10",
    "half_diff_v20",
    "half_diff_aligned_rate",
    "half_diff_bar_range_norm",
)

M1_ALL_FEATURES: Tuple[str, ...] = M1_UNORDERED_ALL_FEATURES + M1_ORDERED_EXTRA_FEATURES

RAW_CAUSAL_FEATURE_NAMES: Tuple[str, ...] = (
    M0_BASE_FEATURES + M1_UNORDERED_EXTRA_FEATURES + M1_ORDERED_EXTRA_FEATURES
)

# Binary indicator / validity mask flags excluded from P2_neg_ctrl continuous feature scaling
BINARY_INDICATOR_FEATURES: FrozenSet[str] = frozenset(
    {
        "v1_q_valid",
        "v1_b_valid",
        "disp_1_valid",
        "disp_4_valid",
        "disp_16_valid",
        "aligned_streak_left_censored",
        "pool_residence_left_censored",
        "ev_spread_expand_occurred",
        "ev_pullback_touch_fast_mid_occurred",
        "ev_pullback_touch_mid_slow_occurred",
        "ev_fast_turn_pos_occurred",
        "ev_a20_pos_streak_start_occurred",
    }
)

CONTINUOUS_RAW_FEATURES: Tuple[str, ...] = tuple(
    name for name in RAW_CAUSAL_FEATURE_NAMES if name not in BINARY_INDICATOR_FEATURES
)

# Column indices into the 71-dim M1 matrix (M0 = 0..12, M1_unordered = 0..43, M1 = 0..70)
M0_DIM: int = len(M0_ALL_FEATURES)                  # 13
M1_UNORDERED_DIM: int = len(M1_UNORDERED_ALL_FEATURES)  # 44
M1_DIM: int = len(M1_ALL_FEATURES)                  # 71
M1_ORDERED_EXTRA_DIM: int = len(M1_ORDERED_EXTRA_FEATURES)  # 27
M1_UNORDERED_EXTRA_DIM: int = len(M1_UNORDERED_EXTRA_FEATURES)  # 31
RAW_DIM: int = len(RAW_CAUSAL_FEATURE_NAMES)        # 68

assert M0_DIM == 13
assert M1_UNORDERED_DIM == 44
assert M1_DIM == 71
assert M1_ORDERED_EXTRA_DIM == 27
assert M1_UNORDERED_EXTRA_DIM == 31
assert RAW_DIM == 68
