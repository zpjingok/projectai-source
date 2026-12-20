"""Frozen M0, M1_unordered, and M1 feature registry & fold-isolated V1 standardization (pure Python 3.9+ stdlib).

Feature hierarchy (all strictly causal <= t0, all additive-mirror invariant):
- M0 (13 features): Pure World V1 (v1_q, v1_q_valid, v1_b, v1_b_valid + train-fold standardized v1_b_z2,
  v1_q_z2, v1_bz_qz) + historical directed displacements (disp_1, disp_4, disp_16 + valid masks).
- M1_unordered (44 features): M0 + 11 t0 cross-sectional dimensionless geometry features +
  20 order-invariant 32-bar window summaries (exact permutation-invariant over [t0-31..t0-1]).
- M1 (71 features): M1_unordered + 27 order-sensitive causal features (residence spans & left-censor flags,
  32-bar causal drawdown/rebound & extremum ages, Axis-4 event ages/flags, pairwise chronologies,
  and early-vs-late half-window differences).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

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

# Fixed 12D five-axis distance descriptor vector (Axes 1-4, strictly <= t0, additive-mirror invariant)
AXIS5_DISTANCE_FEATURES: Tuple[str, ...] = (
    "win32_full_aligned_rate",
    "win32_full_reversed_rate",
    "g_norm",
    "h_norm",
    "dev_c_ma10",
    "dev_c_ma20",
    "v10",
    "v20",
    "a20",
    "aligned_streak_norm",
    "half_diff_g_norm",
    "half_diff_v10",
)

RAW_CAUSAL_FEATURE_NAMES: Tuple[str, ...] = (
    M0_BASE_FEATURES + M1_UNORDERED_EXTRA_FEATURES + M1_ORDERED_EXTRA_FEATURES
)


def build_feature_registry() -> List[Dict[str, Any]]:
    """Return complete frozen metadata dictionary for every feature across M0, M1_unordered, and M1."""
    specs: Dict[str, Tuple[str, str, str, str, str, bool]] = {
        # name: (group, axis, formula, earliest_dep, missing_encoding, fold_standardized)
        "v1_q": ("M0", "M0_V1", "log(ATR14(t0) / ATR60(t0))", "t0-60", "0.0 with v1_q_valid=0.0 when ATR14 or ATR60 missing", False),
        "v1_q_valid": ("M0", "M0_V1", "1{ATR14(t0)>0 and ATR60(t0)>0}", "t0-60", "binary 0.0/1.0", False),
        "v1_b": ("M0", "M0_V1", "log(ATR60(t0) / ATR240(t0))", "t0-240", "0.0 with v1_b_valid=0.0 when ATR240 missing", False),
        "v1_b_valid": ("M0", "M0_V1", "1{ATR60(t0)>0 and ATR240(t0)>0}", "t0-240", "binary 0.0/1.0", False),
        "v1_b_z2": ("M0", "M0_V1", "((v1_b - mu_b_train) / sd_b_train)^2 * v1_b_valid", "t0-240", "0.0 when v1_b_valid=0.0", True),
        "v1_q_z2": ("M0", "M0_V1", "((v1_q - mu_q_train) / sd_q_train)^2 * v1_q_valid", "t0-60", "0.0 when v1_q_valid=0.0", True),
        "v1_bz_qz": ("M0", "M0_V1", "b_z * q_z * v1_b_valid * v1_q_valid", "t0-240", "0.0 when v1_b_valid=0.0 or v1_q_valid=0.0", True),
        "disp_1": ("M0", "M0_DISP", "s * (C(t0) - C(t0-1)) / ATR60(t0)", "t0-60", "0.0 with disp_1_valid=0.0", False),
        "disp_1_valid": ("M0", "M0_DISP", "1{streak>=2 and ATR60(t0)>0}", "t0-60", "binary 0.0/1.0", False),
        "disp_4": ("M0", "M0_DISP", "s * (C(t0) - C(t0-4)) / ATR60(t0)", "t0-60", "0.0 with disp_4_valid=0.0", False),
        "disp_4_valid": ("M0", "M0_DISP", "1{streak>=5 and ATR60(t0)>0}", "t0-60", "binary 0.0/1.0", False),
        "disp_16": ("M0", "M0_DISP", "s * (C(t0) - C(t0-16)) / ATR60(t0)", "t0-60", "0.0 with disp_16_valid=0.0", False),
        "disp_16_valid": ("M0", "M0_DISP", "1{streak>=17 and ATR60(t0)>0}", "t0-60", "binary 0.0/1.0", False),
        "g_norm": ("M1_unordered_extra", "AXIS_2", "s * (MA10 - MA20) / (ATR60 * sqrt(10/20))", "t0-60", "0.0 when ATR60 or MA20 missing", False),
        "h_norm": ("M1_unordered_extra", "AXIS_2", "s * (MA20 - MA35) / (ATR60 * sqrt(20/35))", "t0-60", "0.0 when ATR60 or MA35 missing", False),
        "dev_c_ma10": ("M1_unordered_extra", "AXIS_2", "s * (C - MA10) / (ATR60 * sqrt(10/20))", "t0-60", "0.0 when ATR60 or MA10 missing", False),
        "dev_c_ma20": ("M1_unordered_extra", "AXIS_2", "s * (C - MA20) / (ATR60 * sqrt(20/20))", "t0-60", "0.0 when ATR60 or MA20 missing", False),
        "dev_c_ma35": ("M1_unordered_extra", "AXIS_2", "s * (C - MA35) / (ATR60 * sqrt(35/20))", "t0-60", "0.0 when ATR60 or MA35 missing", False),
        "v10": ("M1_unordered_extra", "AXIS_2", "(s * dMA10 / ATR60) * sqrt(10/20)", "t0-60", "0.0 when ATR60 or dMA10 missing", False),
        "v20": ("M1_unordered_extra", "AXIS_2", "(s * dMA20 / ATR60) * sqrt(20/20)", "t0-60", "0.0 when ATR60 or dMA20 missing", False),
        "v35": ("M1_unordered_extra", "AXIS_2", "(s * dMA35 / ATR60) * sqrt(35/20)", "t0-60", "0.0 when ATR60 or dMA35 missing", False),
        "a10": ("M1_unordered_extra", "AXIS_2", "(s * (dMA10(t0)-dMA10(t0-1)) / ATR60) * sqrt(10/20)", "t0-60", "0.0 when ATR60 or aMA10 missing", False),
        "a20": ("M1_unordered_extra", "AXIS_2", "(s * (dMA20(t0)-dMA20(t0-1)) / ATR60) * sqrt(20/20)", "t0-60", "0.0 when ATR60 or aMA20 missing", False),
        "a35": ("M1_unordered_extra", "AXIS_2", "(s * (dMA35(t0)-dMA35(t0-1)) / ATR60) * sqrt(35/20)", "t0-60", "0.0 when ATR60 or aMA35 missing", False),
        "win32_full_aligned_rate": ("M1_unordered_extra", "AXIS_1", "mean_{j in [t0-31..t0]} 1{g_s(j)>0 and h_s(j)>0}", "t0-66", "0.0 if no MA35-valid bar in window", False),
        "win32_partial_inner_only_rate": ("M1_unordered_extra", "AXIS_1", "mean_{j in [t0-31..t0]} 1{g_s(j)>0 and h_s(j)<=0}", "t0-66", "0.0 if no MA35-valid bar in window", False),
        "win32_partial_outer_only_rate": ("M1_unordered_extra", "AXIS_1", "mean_{j in [t0-31..t0]} 1{g_s(j)<=0 and h_s(j)>0}", "t0-66", "0.0 if no MA35-valid bar in window", False),
        "win32_full_reversed_rate": ("M1_unordered_extra", "AXIS_1", "mean_{j in [t0-31..t0]} 1{g_s(j)<=0 and h_s(j)<=0}", "t0-66", "0.0 if no MA35-valid bar in window", False),
        "win32_boundary_zero_rate": ("M1_unordered_extra", "AXIS_1", "mean_{j in [t0-31..t0]} 1{g_s(j)==0 or h_s(j)==0}", "t0-66", "0.0 if no MA35-valid bar in window", False),
        "win32_g_norm_mean": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_mean_{j in [t0-31..t0]} g_norm_at_A0(j)", "t0-60", "0.0 if no valid bar", False),
        "win32_g_norm_std": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_std_{j in [t0-31..t0]} g_norm_at_A0(j)", "t0-60", "0.0 if <2 valid bars", False),
        "win32_g_norm_min": ("M1_unordered_extra", "AXIS_2_WIN", "min_{j in [t0-31..t0]} g_norm_at_A0(j)", "t0-60", "0.0 if no valid bar", False),
        "win32_g_norm_max": ("M1_unordered_extra", "AXIS_2_WIN", "max_{j in [t0-31..t0]} g_norm_at_A0(j)", "t0-60", "0.0 if no valid bar", False),
        "win32_v10_mean": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_mean_{j in [t0-31..t0]} v10_at_A0(j)", "t0-60", "0.0 if no valid bar", False),
        "win32_v10_std": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_std_{j in [t0-31..t0]} v10_at_A0(j)", "t0-60", "0.0 if <2 valid bars", False),
        "win32_v20_mean": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_mean_{j in [t0-31..t0]} v20_at_A0(j)", "t0-60", "0.0 if no valid bar", False),
        "win32_v20_std": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_std_{j in [t0-31..t0]} v20_at_A0(j)", "t0-60", "0.0 if <2 valid bars", False),
        "win32_touch_fast_mid_count": ("M1_unordered_extra", "AXIS_4_UNORDERED", "count_{j in [t0-31..t0]} 1{[L_j,H_j] intersects [MA10_j,MA20_j]} / n_win", "t0-51", "0.0 if n_win=0", False),
        "win32_touch_mid_slow_count": ("M1_unordered_extra", "AXIS_4_UNORDERED", "count_{j in [t0-31..t0]} 1{[L_j,H_j] intersects [MA20_j,MA35_j]} / n_win", "t0-66", "0.0 if n_win=0", False),
        "win32_spread_expand_count": ("M1_unordered_extra", "AXIS_4_UNORDERED", "count_{j in [t0-31..t0]} 1{g_s(j)>0 and dg_s(j)>0} / n_win", "t0-52", "0.0 if n_win=0", False),
        "win32_bar_ret_mean": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_mean_{j in [t0-31..t0]} s*(C_j-O_j)/ATR60(t0)", "t0-60", "0.0 if ATR60 missing", False),
        "win32_bar_ret_std": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_std_{j in [t0-31..t0]} s*(C_j-O_j)/ATR60(t0)", "t0-60", "0.0 if ATR60 missing", False),
        "win32_bar_range_mean": ("M1_unordered_extra", "AXIS_2_WIN", "sorted_mean_{j in [t0-31..t0]} (H_j-L_j)/ATR60(t0)", "t0-60", "0.0 if ATR60 missing", False),
        "win32_bar_range_max": ("M1_unordered_extra", "AXIS_2_WIN", "max_{j in [t0-31..t0]} (H_j-L_j)/ATR60(t0)", "t0-60", "0.0 if ATR60 missing", False),
        "aligned_streak_norm": ("M1_ordered_extra", "AXIS_3", "min(aligned_streak_bars, 64) / 32.0", "run_start", "0.0 when not aligned at t0", False),
        "aligned_streak_left_censored": ("M1_ordered_extra", "AXIS_3", "1{aligned streak hits first MA35-valid bar of continuous run}", "run_start", "binary 0.0/1.0", False),
        "pool_residence_span_norm": ("M1_ordered_extra", "AXIS_3", "min(arc_neg_v20_span or sprint_pre_buildup_span, 64) / 32.0", "run_start", "0.0 if span=0", False),
        "pool_residence_left_censored": ("M1_ordered_extra", "AXIS_3", "1{pool residence span hits earliest computable bar of continuous run}", "run_start", "binary 0.0/1.0", False),
        "win32_drawdown_from_fav_peak": ("M1_ordered_extra", "AXIS_4_PATH", "max(0, (max_{j in win} s*F_j - s*C_t0) / ATR60(t0))", "t0-60", "0.0 if ATR60 missing", False),
        "win32_rebound_from_adv_trough": ("M1_ordered_extra", "AXIS_4_PATH", "max(0, (s*C_t0 - min_{j in win} s*D_j) / ATR60(t0))", "t0-60", "0.0 if ATR60 missing", False),
        "win32_fav_peak_age_norm": ("M1_ordered_extra", "AXIS_4_PATH", "(t0 - latest_argmax_{j in win}(s*F_j)) / 32.0", "t0-31", "0.0 at t0", False),
        "win32_adv_trough_age_norm": ("M1_ordered_extra", "AXIS_4_PATH", "(t0 - latest_argmin_{j in win}(s*D_j)) / 32.0", "t0-31", "0.0 at t0", False),
        "ev_spread_expand_occurred": ("M1_ordered_extra", "AXIS_4", "1{g_s>0 and dg_s>0 occurred in [t0-31..t0]}", "t0-52", "binary 0.0/1.0", False),
        "ev_spread_expand_age_norm": ("M1_ordered_extra", "AXIS_4", "(t0 - last_idx(spread_expand)) / 32.0", "t0-52", "1.0 when occurred=0", False),
        "ev_pullback_touch_fast_mid_occurred": ("M1_ordered_extra", "AXIS_4", "1{[L,H] hit [MA10,MA20] in [t0-31..t0]}", "t0-51", "binary 0.0/1.0", False),
        "ev_pullback_touch_fast_mid_age_norm": ("M1_ordered_extra", "AXIS_4", "(t0 - last_idx(touch_fm)) / 32.0", "t0-51", "1.0 when occurred=0", False),
        "ev_pullback_touch_mid_slow_occurred": ("M1_ordered_extra", "AXIS_4", "1{[L,H] hit [MA20,MA35] in [t0-31..t0]}", "t0-66", "binary 0.0/1.0", False),
        "ev_pullback_touch_mid_slow_age_norm": ("M1_ordered_extra", "AXIS_4", "(t0 - last_idx(touch_ms)) / 32.0", "t0-66", "1.0 when occurred=0", False),
        "ev_fast_turn_pos_occurred": ("M1_ordered_extra", "AXIS_4", "1{d10_s(j-1)<=0 and d10_s(j)>0 in [t0-31..t0]}", "t0-43", "binary 0.0/1.0", False),
        "ev_fast_turn_pos_age_norm": ("M1_ordered_extra", "AXIS_4", "(t0 - last_idx(fast_turn_pos)) / 32.0", "t0-43", "1.0 when occurred=0", False),
        "ev_a20_pos_streak_start_occurred": ("M1_ordered_extra", "AXIS_4", "1{a20_s(t0)>0 streak start in [t0-31..t0]}", "t0-53", "binary 0.0/1.0", False),
        "ev_a20_pos_streak_start_age_norm": ("M1_ordered_extra", "AXIS_4", "(t0 - streak_start_idx(a20_s>0)) / 32.0", "t0-53", "1.0 when occurred=0", False),
        "pair_expand_vs_touch_fm": ("M1_ordered_extra", "AXIS_4", "+1 A_BEFORE_B, 0 SAME_BAR/MISSING, -1 B_BEFORE_A", "t0-52", "0.0 if either missing or same bar", False),
        "pair_touch_fm_vs_fast_turn": ("M1_ordered_extra", "AXIS_4", "+1 A_BEFORE_B, 0 SAME_BAR/MISSING, -1 B_BEFORE_A", "t0-51", "0.0 if either missing or same bar", False),
        "pair_touch_ms_vs_a20_start": ("M1_ordered_extra", "AXIS_4", "+1 A_BEFORE_B, 0 SAME_BAR/MISSING, -1 B_BEFORE_A", "t0-66", "0.0 if either missing or same bar", False),
        "pair_fast_turn_vs_a20_start": ("M1_ordered_extra", "AXIS_4", "+1 A_BEFORE_B, 0 SAME_BAR/MISSING, -1 B_BEFORE_A", "t0-53", "0.0 if either missing or same bar", False),
        "half_diff_g_norm": ("M1_ordered_extra", "AXIS_4", "mean_late([t0-15..t0]) g_norm - mean_early([t0-31..t0-16]) g_norm", "t0-60", "0.0 if either half empty", False),
        "half_diff_v10": ("M1_ordered_extra", "AXIS_4", "mean_late v10 - mean_early v10", "t0-60", "0.0 if either half empty", False),
        "half_diff_v20": ("M1_ordered_extra", "AXIS_4", "mean_late v20 - mean_early v20", "t0-60", "0.0 if either half empty", False),
        "half_diff_aligned_rate": ("M1_ordered_extra", "AXIS_4", "mean_late full_aligned - mean_early full_aligned", "t0-66", "0.0 if either half empty", False),
        "half_diff_bar_range_norm": ("M1_ordered_extra", "AXIS_4", "mean_late (H-L)/A - mean_early (H-L)/A", "t0-60", "0.0 if either half empty", False),
    }

    registry: List[Dict[str, Any]] = []
    for idx, name in enumerate(M1_ALL_FEATURES):
        grp, axis, formula, dep, miss, fstd = specs[name]
        registry.append(
            {
                "index": idx,
                "name": name,
                "group": grp,
                "axis": axis,
                "formula": formula,
                "earliest_bar_dependency": dep,
                "missing_or_censor_encoding": miss,
                "mirror_property": "ADDITIVE_MIRROR_INVARIANT",
                "fold_standardized": fstd,
            }
        )
    return registry


def fit_v1_fold_standardizer(train_features: Sequence[Dict[str, float]]) -> Dict[str, Any]:
    """Fit mean & population std of v1_b and v1_q STRICTLY on train valid values (ZERO val leakage)."""
    b_vals = [float(f["v1_b"]) for f in train_features if float(f["v1_b_valid"]) > 0.5]
    q_vals = [float(f["v1_q"]) for f in train_features if float(f["v1_q_valid"]) > 0.5]

    def _mean_sd(vals: List[float]) -> Tuple[float, float, int]:
        n = len(vals)
        if n == 0:
            return 0.0, 1.0, 0
        s_vals = sorted(vals)
        mu = math.fsum(s_vals) / float(n)
        var = math.fsum((x - mu) * (x - mu) for x in s_vals) / float(n)
        sd = math.sqrt(var)
        if sd <= 1e-12:
            sd = 1.0
        return float(mu), float(sd), int(n)

    mu_b, sd_b, n_b = _mean_sd(b_vals)
    mu_q, sd_q, n_q = _mean_sd(q_vals)
    n_tot = len(train_features)
    return {
        "n_train": int(n_tot),
        "n_train_atr240_valid": int(n_b),
        "n_train_atr240_missing": int(n_tot - n_b),
        "train_atr240_coverage_rate": float(n_b / float(n_tot)) if n_tot > 0 else 0.0,
        "n_train_atr14_valid": int(n_q),
        "mu_b_train": float(mu_b),
        "sd_b_train": float(sd_b),
        "mu_q_train": float(mu_q),
        "sd_q_train": float(sd_q),
    }


def apply_v1_fold_standardizer(
    features_list: Sequence[Dict[str, float]],
    fit_params: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute fold-standardized v1_b_z2, v1_q_z2, v1_bz_qz and verify 100% finite completeness across M0/M1."""
    mu_b = float(fit_params["mu_b_train"])
    sd_b = float(fit_params["sd_b_train"])
    mu_q = float(fit_params["mu_q_train"])
    sd_q = float(fit_params["sd_q_train"])

    n_tot = len(features_list)
    n_b_valid = 0
    n_q_valid = 0
    nan_count = 0
    inf_count = 0

    for feat in features_list:
        bv = float(feat["v1_b_valid"]) > 0.5
        qv = float(feat["v1_q_valid"]) > 0.5
        if bv:
            n_b_valid += 1
            bz = (float(feat["v1_b"]) - mu_b) / sd_b
        else:
            bz = 0.0
        if qv:
            n_q_valid += 1
            qz = (float(feat["v1_q"]) - mu_q) / sd_q
        else:
            qz = 0.0

        derived = {
            "v1_b_z2": bz * bz if bv else 0.0,
            "v1_q_z2": qz * qz if qv else 0.0,
            "v1_bz_qz": (bz * qz) if (bv and qv) else 0.0,
        }

        for k in RAW_CAUSAL_FEATURE_NAMES:
            v = float(feat[k])
            if math.isnan(v):
                nan_count += 1
            elif math.isinf(v):
                inf_count += 1
        for k in M0_FOLD_DERIVED_FEATURES:
            v = float(derived[k])
            if math.isnan(v):
                nan_count += 1
            elif math.isinf(v):
                inf_count += 1

    return {
        "n_rows": int(n_tot),
        "n_atr240_valid": int(n_b_valid),
        "n_atr240_missing": int(n_tot - n_b_valid),
        "atr240_coverage_rate": float(n_b_valid / float(n_tot)) if n_tot > 0 else 0.0,
        "n_atr14_valid": int(n_q_valid),
        "total_matrix_cells_m1": int(n_tot * len(M1_ALL_FEATURES)),
        "nan_count": int(nan_count),
        "inf_count": int(inf_count),
        "finite_rate": 1.0 if (nan_count == 0 and inf_count == 0 and n_tot > 0) else 0.0,
    }
