"""Strict causal <= t0 five-axis machine confrontation & feature extractor (pure Python 3.9+ stdlib).

Architecture guarantee:
- `extract_causal_event_record` accepts ONLY `CausalPrefixSlice` (`bars[:t0 + 1]`).
  Any bar with index > t0 is physically absent from memory before indicator/feature computation begins.
- Zero future outcomes Y, zero future prices, zero handdrawn data, zero validation leakage.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    LOOKBACK_WINDOW_BARS,
    OUTER_VAL_YEARS,
    PRICE_SCALE,
    W23_G0_FROZEN_DENOMINATORS,
    W23_G0_SPRINT_THETA_EXACT,
)
from .exact_math import (
    SQRT_10_20,
    SQRT_20_20,
    SQRT_20_35,
    SQRT_35_20,
    CausalPrefixSlice,
    compute_exact_causal_indicators,
    exact_ceil_quantile_order_stat,
    quantile_summary,
    rational_ge,
    rational_lt,
)
from .features_p0 import (
    AXIS2_CROSS_SECTION_FEATURES,
    AXIS5_DISTANCE_FEATURES,
    M0_ALL_FEATURES,
    M1_ALL_FEATURES,
    M1_UNORDERED_ALL_FEATURES,
    apply_v1_fold_standardizer,
    fit_v1_fold_standardizer,
)

ORDER_CLASS_KEYS: Tuple[str, ...] = (
    "full_aligned",
    "partial_inner_only",
    "partial_outer_only",
    "full_reversed",
    "uncomputable",
)

CHRONOLOGY_EVENT_KEYS: Tuple[str, ...] = (
    "spread_expand",
    "pullback_touch_fast_mid",
    "pullback_touch_mid_slow",
    "fast_turn_pos",
    "a20_pos_streak_start",
)

CHRONOLOGY_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("pair_expand_vs_touch_fm", "spread_expand", "pullback_touch_fast_mid"),
    ("pair_touch_fm_vs_fast_turn", "pullback_touch_fast_mid", "fast_turn_pos"),
    ("pair_touch_ms_vs_a20_start", "pullback_touch_mid_slow", "a20_pos_streak_start"),
    ("pair_fast_turn_vs_a20_start", "fast_turn_pos", "a20_pos_streak_start"),
)

PAIR_STATES: Tuple[str, ...] = ("A_BEFORE_B", "SAME_BAR", "B_BEFORE_A", "EITHER_MISSING")


def _sorted_mean_std_min_max(vals: Sequence[float]) -> Tuple[float, float, float, float]:
    """Order-invariant mean, population std, min, max (sorts first for 0.0 permutation error)."""
    n = len(vals)
    if n == 0:
        return 0.0, 0.0, 0.0, 0.0
    sv = sorted(float(x) for x in vals)
    mu = math.fsum(sv) / float(n)
    if n == 1:
        return float(mu), 0.0, float(sv[0]), float(sv[-1])
    var = math.fsum((x - mu) * (x - mu) for x in sv) / float(n)
    return float(mu), float(math.sqrt(max(0.0, var))), float(sv[0]), float(sv[-1])


def _pair_order_code(age_a: Optional[int], age_b: Optional[int]) -> Tuple[str, float]:
    """Compare two causal event ages (age = t0 - idx; larger age means strictly earlier bar).

    Zero intra-bar order fabrication: identical bar index yields SAME_BAR (score 0.0).
    """
    if age_a is None or age_b is None:
        return "EITHER_MISSING", 0.0
    if age_a > age_b:
        return "A_BEFORE_B", 1.0
    if age_a < age_b:
        return "B_BEFORE_A", -1.0
    return "SAME_BAR", 0.0


def compute_window_summaries_from_states(
    win_states: Sequence[Dict[str, Any]],
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Compute unordered (permutation-invariant) and half-window ordered summaries from window bar states.

    Exposed separately so tests can permute `win_states[:-1]` ([t0-31..t0-1]) and verify exact 0.0 diff
    in all M1_unordered window features while M1 half-window ordered features change.
    """
    n_win = len(win_states)
    ord_bars = [st for st in win_states if st["ord_valid"]]
    n_ord = len(ord_bars)
    if n_ord > 0:
        w_full = sum(1 for st in ord_bars if st["ord_class"] == "full_aligned") / float(n_ord)
        w_pin = sum(1 for st in ord_bars if st["ord_class"] == "partial_inner_only") / float(n_ord)
        w_pout = sum(1 for st in ord_bars if st["ord_class"] == "partial_outer_only") / float(n_ord)
        w_rev = sum(1 for st in ord_bars if st["ord_class"] == "full_reversed") / float(n_ord)
        w_zero = sum(1 for st in ord_bars if st["boundary_zero"]) / float(n_ord)
    else:
        w_full = w_pin = w_pout = w_rev = w_zero = 0.0

    g_vals = [float(st["g_norm_a0"]) for st in win_states if st["g_norm_a0"] is not None]
    v10_vals = [float(st["v10_a0"]) for st in win_states if st["v10_a0"] is not None]
    v20_vals = [float(st["v20_a0"]) for st in win_states if st["v20_a0"] is not None]
    ret_vals = [float(st["bar_ret_a0"]) for st in win_states if st["bar_ret_a0"] is not None]
    rng_vals = [float(st["bar_range_a0"]) for st in win_states if st["bar_range_a0"] is not None]

    g_mu, g_sd, g_min, g_max = _sorted_mean_std_min_max(g_vals)
    v10_mu, v10_sd, _, _ = _sorted_mean_std_min_max(v10_vals)
    v20_mu, v20_sd, _, _ = _sorted_mean_std_min_max(v20_vals)
    ret_mu, ret_sd, _, _ = _sorted_mean_std_min_max(ret_vals)
    rng_mu, _, _, rng_max = _sorted_mean_std_min_max(rng_vals)

    inv_n = 1.0 / float(n_win) if n_win > 0 else 0.0
    touch_fm_rate = sum(1 for st in win_states if st["touch_fm"]) * inv_n
    touch_ms_rate = sum(1 for st in win_states if st["touch_ms"]) * inv_n
    expand_rate = sum(1 for st in win_states if st["spread_expand"]) * inv_n

    unordered = {
        "win32_full_aligned_rate": float(w_full),
        "win32_partial_inner_only_rate": float(w_pin),
        "win32_partial_outer_only_rate": float(w_pout),
        "win32_full_reversed_rate": float(w_rev),
        "win32_boundary_zero_rate": float(w_zero),
        "win32_g_norm_mean": float(g_mu),
        "win32_g_norm_std": float(g_sd),
        "win32_g_norm_min": float(g_min),
        "win32_g_norm_max": float(g_max),
        "win32_v10_mean": float(v10_mu),
        "win32_v10_std": float(v10_sd),
        "win32_v20_mean": float(v20_mu),
        "win32_v20_std": float(v20_sd),
        "win32_touch_fast_mid_count": float(touch_fm_rate),
        "win32_touch_mid_slow_count": float(touch_ms_rate),
        "win32_spread_expand_count": float(expand_rate),
        "win32_bar_ret_mean": float(ret_mu),
        "win32_bar_ret_std": float(ret_sd),
        "win32_bar_range_mean": float(rng_mu),
        "win32_bar_range_max": float(rng_max),
    }

    # Early half [t0-31..t0-16] vs Late half [t0-15..t0] (last 16 bars vs preceding bars in window)
    split_k = max(0, n_win - 16)
    early = win_states[:split_k]
    late = win_states[split_k:]

    def _half_diff(key: str, *, is_bool: bool = False) -> float:
        if is_bool:
            e_v = [1.0 if st[key] == "full_aligned" else 0.0 for st in early if st["ord_valid"]]
            l_v = [1.0 if st[key] == "full_aligned" else 0.0 for st in late if st["ord_valid"]]
        else:
            e_v = [float(st[key]) for st in early if st[key] is not None]
            l_v = [float(st[key]) for st in late if st[key] is not None]
        if not e_v or not l_v:
            return 0.0
        return float((math.fsum(sorted(l_v)) / len(l_v)) - (math.fsum(sorted(e_v)) / len(e_v)))

    ordered_half = {
        "half_diff_g_norm": _half_diff("g_norm_a0"),
        "half_diff_v10": _half_diff("v10_a0"),
        "half_diff_v20": _half_diff("v20_a0"),
        "half_diff_aligned_rate": _half_diff("ord_class", is_bool=True),
        "half_diff_bar_range_norm": _half_diff("bar_range_a0"),
    }
    return unordered, ordered_half


def extract_causal_event_record(
    prefix: CausalPrefixSlice,
    *,
    side: int,
    pool_name: str,
    theta_exact: Optional[Tuple[int, int]] = None,
    event_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Extract complete strict-causal (<= t0) five-axis audit record + M0/M1_unordered/M1 raw features.

    PHYSICAL CAUSAL BARRIER: `prefix` contains ONLY bars[0..t0]. Bars > t0 do not exist here.
    """
    if side not in (1, -1):
        raise ValueError(f"INVALID_SIDE: {side}")
    if pool_name not in ("arc_observe", "sprint_observe"):
        raise ValueError(f"INVALID_POOL: {pool_name}")

    inds = compute_exact_causal_indicators(prefix)
    t = prefix.n - 1
    run_start = inds.run_start_idx
    s = int(side)

    o_int = prefix.o_int
    h_int = prefix.h_int
    l_int = prefix.l_int
    c_int = prefix.c_int

    str60_t = inds.sum_tr60[t]
    has_atr60 = bool(str60_t is not None and str60_t > 0)
    atr60_t = (float(str60_t) / (60.0 * PRICE_SCALE)) if has_atr60 else 0.0  # type: ignore[arg-type]

    str14_t = inds.sum_tr14[t]
    has_atr14 = bool(str14_t is not None and str14_t > 0)
    atr14_t = (float(str14_t) / (14.0 * PRICE_SCALE)) if has_atr14 else 0.0  # type: ignore[arg-type]

    str240_t = inds.sum_tr240[t]
    has_atr240 = bool(str240_t is not None and str240_t > 0)
    atr240_t = (float(str240_t) / (240.0 * PRICE_SCALE)) if has_atr240 else 0.0  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # Protocol Invariant Assertion at t0 (Exact Integer / Rational)
    # ------------------------------------------------------------------
    if pool_name == "arc_observe":
        protocol_ok = bool(
            t - run_start >= 23
            and inds.d20_raw[t] is not None
            and inds.d20_raw[t - 1] is not None
            and inds.d20_raw[t - 2] is not None
            and inds.a20_raw[t] is not None
            and inds.a20_raw[t - 1] is not None
            and inds.a20_raw[t - 2] is not None
            and (s * inds.d20_raw[t] <= 0)  # type: ignore[operator]
            and (s * inds.d20_raw[t - 1] <= 0)  # type: ignore[operator]
            and (s * inds.d20_raw[t - 2] <= 0)  # type: ignore[operator]
            and (s * inds.a20_raw[t] > 0)  # type: ignore[operator]
            and (s * inds.a20_raw[t - 1] > 0)  # type: ignore[operator]
            and (s * inds.a20_raw[t - 2] > 0)  # type: ignore[operator]
        )
    else:
        # sprint_observe
        if theta_exact is None:
            protocol_ok = False
        else:
            ok_prev = (
                t > run_start
                and inds.d10_raw[t] is not None
                and inds.d10_raw[t - 1] is not None
                and inds.sum_tr60[t] is not None
                and inds.sum_tr60[t - 1] is not None
                and inds.g20_raw[t] is not None
                and inds.g20_raw[t - 1] is not None
            )
            if ok_prev:
                r10_prev = (s * 6 * int(inds.d10_raw[t - 1]), int(inds.sum_tr60[t - 1]))  # type: ignore[arg-type]
                r10_cur = (s * 6 * int(inds.d10_raw[t]), int(inds.sum_tr60[t]))  # type: ignore[arg-type]
                dg_pos = (s * int(inds.g20_raw[t])) > (s * int(inds.g20_raw[t - 1]))  # type: ignore[arg-type]
                protocol_ok = bool(rational_lt(r10_prev, theta_exact) and rational_ge(r10_cur, theta_exact) and dg_pos)
            else:
                protocol_ok = False

    # ------------------------------------------------------------------
    # Axis 1: Line Order Alignment / Misorder at t0 (Exact Integer)
    # ------------------------------------------------------------------
    g_raw_t = inds.g20_raw[t]
    h_raw_t = inds.h140_raw[t]
    if g_raw_t is not None and h_raw_t is not None:
        gs_t = s * g_raw_t
        hs_t = s * h_raw_t
        if gs_t > 0 and hs_t > 0:
            ord_t0 = "full_aligned"
        elif gs_t > 0 and hs_t <= 0:
            ord_t0 = "partial_inner_only"
        elif gs_t <= 0 and hs_t > 0:
            ord_t0 = "partial_outer_only"
        else:
            ord_t0 = "full_reversed"
        boundary_zero_t0 = bool(gs_t == 0 or hs_t == 0)
    else:
        ord_t0 = "uncomputable"
        boundary_zero_t0 = False

    # ------------------------------------------------------------------
    # Axis 2: Dimensionless Fan Spread, Deviation, Velocity & Accel at t0
    # ------------------------------------------------------------------
    def _norm_div(num_price_units: Optional[float], scale_factor: float) -> float:
        if not has_atr60 or num_price_units is None or atr60_t <= 0.0:
            return 0.0
        return float(num_price_units / (atr60_t * scale_factor))

    def _vel_mul(num_price_units: Optional[float], scale_factor: float) -> float:
        if not has_atr60 or num_price_units is None or atr60_t <= 0.0:
            return 0.0
        return float((num_price_units / atr60_t) * scale_factor)

    g_px_t = (s * g_raw_t) / (20.0 * PRICE_SCALE) if g_raw_t is not None else None
    h_px_t = (s * h_raw_t) / (140.0 * PRICE_SCALE) if h_raw_t is not None else None
    c_ma10_px = (s * (10 * c_int[t] - inds.s10[t])) / (10.0 * PRICE_SCALE) if inds.s10[t] is not None else None  # type: ignore[operator]
    c_ma20_px = (s * (20 * c_int[t] - inds.s20[t])) / (20.0 * PRICE_SCALE) if inds.s20[t] is not None else None  # type: ignore[operator]
    c_ma35_px = (s * (35 * c_int[t] - inds.s35[t])) / (35.0 * PRICE_SCALE) if inds.s35[t] is not None else None  # type: ignore[operator]

    d10_px = (s * inds.d10_raw[t]) / (10.0 * PRICE_SCALE) if inds.d10_raw[t] is not None else None
    d20_px = (s * inds.d20_raw[t]) / (20.0 * PRICE_SCALE) if inds.d20_raw[t] is not None else None
    d35_px = (s * inds.d35_raw[t]) / (35.0 * PRICE_SCALE) if inds.d35_raw[t] is not None else None

    a10_px = (s * inds.a10_raw[t]) / (10.0 * PRICE_SCALE) if inds.a10_raw[t] is not None else None
    a20_px = (s * inds.a20_raw[t]) / (20.0 * PRICE_SCALE) if inds.a20_raw[t] is not None else None
    a35_px = (s * inds.a35_raw[t]) / (35.0 * PRICE_SCALE) if inds.a35_raw[t] is not None else None

    axis2_t0 = {
        "g_norm": _norm_div(g_px_t, SQRT_10_20),
        "h_norm": _norm_div(h_px_t, SQRT_20_35),
        "dev_c_ma10": _norm_div(c_ma10_px, SQRT_10_20),
        "dev_c_ma20": _norm_div(c_ma20_px, SQRT_20_20),
        "dev_c_ma35": _norm_div(c_ma35_px, SQRT_35_20),
        "v10": _vel_mul(d10_px, SQRT_10_20),
        "v20": _vel_mul(d20_px, SQRT_20_20),
        "v35": _vel_mul(d35_px, SQRT_35_20),
        "a10": _vel_mul(a10_px, SQRT_10_20),
        "a20": _vel_mul(a20_px, SQRT_20_20),
        "a35": _vel_mul(a35_px, SQRT_35_20),
    }

    # ------------------------------------------------------------------
    # Axis 3: Aligned Persistence Streak & Pool-Specific Residence Span
    # ------------------------------------------------------------------
    aligned_streak = 0
    aligned_left_censored = False
    j = t
    while j >= run_start:
        gj = inds.g20_raw[j]
        hj = inds.h140_raw[j]
        if gj is not None and hj is not None and (s * gj > 0) and (s * hj > 0):
            aligned_streak += 1
            if inds.streak_valid[j] == 35:
                aligned_left_censored = True
                break
            j -= 1
        else:
            break

    neg_v20_span = 0
    neg_v20_left_censored = False
    j = t
    while j >= run_start:
        d20j = inds.d20_raw[j]
        if d20j is not None and (s * d20j <= 0):
            neg_v20_span += 1
            if inds.streak_valid[j] == 21:
                neg_v20_left_censored = True
                break
            j -= 1
        else:
            break

    pre_buildup_span = 0
    pre_buildup_left_censored = False
    if pool_name == "sprint_observe" and theta_exact is not None:
        j = t - 1
        while j >= run_start:
            d10j = inds.d10_raw[j]
            strj = inds.sum_tr60[j]
            if d10j is not None and strj is not None and strj > 0:
                if rational_lt((s * 6 * d10j, strj), theta_exact):
                    pre_buildup_span += 1
                    # Left-censored if reached the very first ATR60-valid bar of the continuous run
                    if j == run_start or inds.sum_tr60[j - 1] is None:
                        pre_buildup_left_censored = True
                        break
                    j -= 1
                else:
                    break
            else:
                break

    if pool_name == "arc_observe":
        pool_res_span = neg_v20_span
        pool_res_cens = neg_v20_left_censored
    else:
        pool_res_span = pre_buildup_span
        pool_res_cens = pre_buildup_left_censored

    # ------------------------------------------------------------------
    # 32-Bar Lookback Window [win_start..t] (Same Continuous Run)
    # ------------------------------------------------------------------
    win_start = max(run_start, t - (LOOKBACK_WINDOW_BARS - 1))
    win_states: List[Dict[str, Any]] = []

    last_idx_expand: Optional[int] = None
    last_idx_touch_fm: Optional[int] = None
    last_idx_touch_ms: Optional[int] = None
    last_idx_fast_turn: Optional[int] = None

    # Peak / trough tracking (mirror-invariant directed extremes)
    fav_peak_val: Optional[int] = None
    fav_peak_idx: int = t
    adv_trough_val: Optional[int] = None
    adv_trough_idx: int = t

    for j in range(win_start, t + 1):
        gj = inds.g20_raw[j]
        hj = inds.h140_raw[j]
        if gj is not None and hj is not None:
            gsj = s * gj
            hsj = s * hj
            if gsj > 0 and hsj > 0:
                oc = "full_aligned"
            elif gsj > 0 and hsj <= 0:
                oc = "partial_inner_only"
            elif gsj <= 0 and hsj > 0:
                oc = "partial_outer_only"
            else:
                oc = "full_reversed"
            bz = bool(gsj == 0 or hsj == 0)
            ov = True
        else:
            oc = "uncomputable"
            bz = False
            ov = False

        # Exact integer pullback touch checks:
        # [L_j, H_j] intersects [min(MA10_j, MA20_j), max(MA10_j, MA20_j)]
        touch_fm = False
        if inds.s10[j] is not None and inds.s20[j] is not None:
            m10_20 = 2 * inds.s10[j]  # type: ignore[operator]
            m20_20 = inds.s20[j]
            lo_band = min(m10_20, m20_20)  # type: ignore[type-var]
            hi_band = max(m10_20, m20_20)  # type: ignore[type-var]
            if 20 * l_int[j] <= hi_band and 20 * h_int[j] >= lo_band:
                touch_fm = True
                last_idx_touch_fm = j

        touch_ms = False
        if inds.s20[j] is not None and inds.s35[j] is not None:
            m20_140 = 7 * inds.s20[j]  # type: ignore[operator]
            m35_140 = 4 * inds.s35[j]  # type: ignore[operator]
            lo_band = min(m20_140, m35_140)
            hi_band = max(m20_140, m35_140)
            if 140 * l_int[j] <= hi_band and 140 * h_int[j] >= lo_band:
                touch_ms = True
                last_idx_touch_ms = j

        spread_exp = False
        if j > run_start and gj is not None and inds.g20_raw[j - 1] is not None:
            if (s * gj > 0) and (s * gj > s * inds.g20_raw[j - 1]):  # type: ignore[operator]
                spread_exp = True
                last_idx_expand = j

        if j > run_start and inds.d10_raw[j] is not None and inds.d10_raw[j - 1] is not None:
            if (s * inds.d10_raw[j - 1] <= 0) and (s * inds.d10_raw[j] > 0):  # type: ignore[operator]
                last_idx_fast_turn = j

        # Mirror-invariant favorable/adverse extremes
        fav_j = h_int[j] if s == 1 else -l_int[j]
        adv_j = l_int[j] if s == 1 else -h_int[j]
        if fav_peak_val is None or fav_j >= fav_peak_val:
            fav_peak_val = fav_j
            fav_peak_idx = j
        if adv_trough_val is None or adv_j <= adv_trough_val:
            adv_trough_val = adv_j
            adv_trough_idx = j

        if has_atr60 and atr60_t > 0.0:
            g_a0 = ((s * gj) / (20.0 * PRICE_SCALE)) / (atr60_t * SQRT_10_20) if gj is not None else None
            v10_a0 = (((s * inds.d10_raw[j]) / (10.0 * PRICE_SCALE)) / atr60_t) * SQRT_10_20 if inds.d10_raw[j] is not None else None
            v20_a0 = (((s * inds.d20_raw[j]) / (20.0 * PRICE_SCALE)) / atr60_t) * SQRT_20_20 if inds.d20_raw[j] is not None else None
            ret_a0 = (s * (c_int[j] - o_int[j]) / float(PRICE_SCALE)) / atr60_t
            rng_a0 = ((h_int[j] - l_int[j]) / float(PRICE_SCALE)) / atr60_t
        else:
            g_a0 = v10_a0 = v20_a0 = ret_a0 = rng_a0 = None

        win_states.append(
            {
                "ord_valid": ov,
                "ord_class": oc,
                "boundary_zero": bz,
                "touch_fm": touch_fm,
                "touch_ms": touch_ms,
                "spread_expand": spread_exp,
                "g_norm_a0": g_a0,
                "v10_a0": v10_a0,
                "v20_a0": v20_a0,
                "bar_ret_a0": ret_a0,
                "bar_range_a0": rng_a0,
            }
        )

    # Start index of consecutive a20_s > 0 streak ending at t (inside [win_start..t])
    a20_start_idx: Optional[int] = None
    if inds.a20_raw[t] is not None and (s * inds.a20_raw[t] > 0):  # type: ignore[operator]
        k_idx = t
        while k_idx > win_start and inds.a20_raw[k_idx - 1] is not None and (s * inds.a20_raw[k_idx - 1] > 0):  # type: ignore[operator]
            k_idx -= 1
        a20_start_idx = k_idx

    event_ages: Dict[str, Optional[int]] = {
        "spread_expand": (t - last_idx_expand) if last_idx_expand is not None else None,
        "pullback_touch_fast_mid": (t - last_idx_touch_fm) if last_idx_touch_fm is not None else None,
        "pullback_touch_mid_slow": (t - last_idx_touch_ms) if last_idx_touch_ms is not None else None,
        "fast_turn_pos": (t - last_idx_fast_turn) if last_idx_fast_turn is not None else None,
        "a20_pos_streak_start": (t - a20_start_idx) if a20_start_idx is not None else None,
    }

    pair_labels: Dict[str, str] = {}
    pair_scores: Dict[str, float] = {}
    for pname, ea, eb in CHRONOLOGY_PAIRS:
        lbl, sc = _pair_order_code(event_ages[ea], event_ages[eb])
        pair_labels[pname] = lbl
        pair_scores[pname] = sc

    win_unordered, win_ordered_half = compute_window_summaries_from_states(win_states)

    # 32-bar causal drawdown & rebound (mirror-invariant)
    sc_t = s * c_int[t]
    if has_atr60 and atr60_t > 0.0 and fav_peak_val is not None and adv_trough_val is not None:
        dd_peak = max(0.0, ((fav_peak_val - sc_t) / float(PRICE_SCALE)) / atr60_t)
        reb_trough = max(0.0, ((sc_t - adv_trough_val) / float(PRICE_SCALE)) / atr60_t)
    else:
        dd_peak = 0.0
        reb_trough = 0.0

    # ------------------------------------------------------------------
    # M0 Raw Causal Features (V1 + Directed Displacements)
    # ------------------------------------------------------------------
    v1_q_valid = 1.0 if (has_atr14 and has_atr60) else 0.0
    v1_q = math.log(atr14_t / atr60_t) if v1_q_valid > 0.5 else 0.0
    v1_b_valid = 1.0 if (has_atr60 and has_atr240) else 0.0
    v1_b = math.log(atr60_t / atr240_t) if v1_b_valid > 0.5 else 0.0

    def _disp(lag: int) -> Tuple[float, float]:
        if has_atr60 and (t - run_start) >= lag and atr60_t > 0.0:
            return float((s * (c_int[t] - c_int[t - lag]) / float(PRICE_SCALE)) / atr60_t), 1.0
        return 0.0, 0.0

    disp_1, disp_1_valid = _disp(1)
    disp_4, disp_4_valid = _disp(4)
    disp_16, disp_16_valid = _disp(16)

    features: Dict[str, float] = {
        "v1_q": float(v1_q),
        "v1_q_valid": float(v1_q_valid),
        "v1_b": float(v1_b),
        "v1_b_valid": float(v1_b_valid),
        "disp_1": float(disp_1),
        "disp_1_valid": float(disp_1_valid),
        "disp_4": float(disp_4),
        "disp_4_valid": float(disp_4_valid),
        "disp_16": float(disp_16),
        "disp_16_valid": float(disp_16_valid),
        **axis2_t0,
        **win_unordered,
        "aligned_streak_norm": float(min(aligned_streak, 64) / 32.0),
        "aligned_streak_left_censored": 1.0 if aligned_left_censored else 0.0,
        "pool_residence_span_norm": float(min(pool_res_span, 64) / 32.0),
        "pool_residence_left_censored": 1.0 if pool_res_cens else 0.0,
        "win32_drawdown_from_fav_peak": float(dd_peak),
        "win32_rebound_from_adv_trough": float(reb_trough),
        "win32_fav_peak_age_norm": float((t - fav_peak_idx) / 32.0),
        "win32_adv_trough_age_norm": float((t - adv_trough_idx) / 32.0),
        **{
            f"ev_{ek}_occurred": 1.0 if event_ages[ek] is not None else 0.0
            for ek in CHRONOLOGY_EVENT_KEYS
        },
        **{
            f"ev_{ek}_age_norm": float(event_ages[ek] / 32.0) if event_ages[ek] is not None else 1.0
            for ek in CHRONOLOGY_EVENT_KEYS
        },
        **pair_scores,
        **win_ordered_half,
    }

    # Verify zero NaN/Inf right at extraction time
    for fk, fv in features.items():
        if not math.isfinite(fv):
            raise ValueError(f"NON_FINITE_FEATURE:{fk}={fv}")

    rec: Dict[str, Any] = {
        "pool": pool_name,
        "side": s,
        "t0_bar_idx": int(t),
        "prefix_len": int(prefix.n),
        "has_atr60": has_atr60,
        "has_atr14": has_atr14,
        "has_atr240": has_atr240,
        "protocol_invariant_ok": protocol_ok,
        "axis1_t0_order_class": ord_t0,
        "axis1_t0_boundary_zero": boundary_zero_t0,
        "axis3_aligned_streak_bars": int(aligned_streak),
        "axis3_aligned_streak_left_censored": bool(aligned_left_censored),
        "axis3_neg_v20_span_bars": int(neg_v20_span),
        "axis3_neg_v20_left_censored": bool(neg_v20_left_censored),
        "axis3_pre_buildup_span_bars": int(pre_buildup_span),
        "axis3_pre_buildup_left_censored": bool(pre_buildup_left_censored),
        "axis3_pool_residence_span_bars": int(pool_res_span),
        "axis3_pool_residence_left_censored": bool(pool_res_cens),
        "axis4_event_ages": {ek: event_ages[ek] for ek in CHRONOLOGY_EVENT_KEYS},
        "axis4_pair_labels": pair_labels,
        "features": features,
    }
    if event_meta is not None:
        rec["event_id"] = str(event_meta["event_id"])
        rec["market_event_id"] = str(event_meta["market_event_id"])
        rec["symbol"] = str(event_meta["symbol"])
        rec["contract"] = str(event_meta["contract"])
        rec["segment_key"] = str(event_meta["segment_key"])
        rec["year"] = int(event_meta["year"])
        rec["t_observe"] = int(event_meta["t_observe"])
    return rec


def fit_fold_distance_model(
    train_records: Sequence[Dict[str, Any]],
    proto_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fit robust median/IQR standardization & exact ceil(0.95*n_train) distance gate STRICTLY on train.

    Zero-IQR fields are explicitly recorded and excluded from distance (NEVER touches val data!).
    """
    n_train = len(train_records)
    if n_train == 0:
        raise ValueError("EMPTY_TRAIN_RECORDS")

    medians: Dict[str, float] = {}
    iqrs: Dict[str, float] = {}
    active_fields: List[str] = []
    zero_iqr_fields: List[str] = []

    for fname in AXIS5_DISTANCE_FEATURES:
        qs = quantile_summary([float(r["features"][fname]) for r in train_records])
        medians[fname] = float(qs["median"])
        iqrs[fname] = float(qs["iqr"])
        if qs["is_zero_or_degenerate_iqr"]:
            zero_iqr_fields.append(fname)
        else:
            active_fields.append(fname)

    if not active_fields:
        raise ValueError("ALL_AXIS5_FIELDS_ZERO_IQR")

    def _std_vec(rec: Dict[str, Any]) -> Tuple[float, ...]:
        ft = rec["features"]
        return tuple((float(ft[k]) - medians[k]) / iqrs[k] for k in active_fields)

    proto_vecs = [_std_vec(p) for p in proto_records]
    inv_k = 1.0 / float(len(active_fields))

    def _nearest_dist(vec: Tuple[float, ...], target_vecs: Sequence[Tuple[float, ...]]) -> float:
        best = math.inf
        for pv in target_vecs:
            d = math.fsum(abs(a - b) for a, b in zip(vec, pv)) * inv_k
            if d < best:
                best = d
        return float(best)

    train_dists = [_nearest_dist(_std_vec(r), proto_vecs) for r in train_records]
    train_sorted = sorted(train_dists)
    tau_95, k_95 = exact_ceil_quantile_order_stat(train_sorted, 95, 100)

    train_rej = sum(1 for d in train_dists if d > tau_95)
    train_acc = n_train - train_rej

    # Honest leave-one-pair-out distance for synthetic prototypes (pair_id = idx // 2 so mirrored twin is also excluded!)
    proto_loo_dists: List[float] = []
    n_proto = len(proto_vecs)
    for idx, pv in enumerate(proto_vecs):
        pair_id = idx // 2
        others = [proto_vecs[j] for j in range(n_proto) if (j // 2) != pair_id]
        proto_loo_dists.append(_nearest_dist(pv, others))

    return {
        "medians": medians,
        "iqrs": iqrs,
        "active_distance_features": active_fields,
        "zero_iqr_excluded_fields": zero_iqr_fields,
        "proto_vecs": proto_vecs,
        "tau_95": float(tau_95),
        "k_95_1based": int(k_95),
        "n_train": int(n_train),
        "train_dists": train_dists,
        "train_accepted": int(train_acc),
        "train_rejected": int(train_rej),
        "proto_loo_dists": proto_loo_dists,
    }


def score_distance_against_fold_model(
    records: Sequence[Dict[str, Any]],
    model: Dict[str, Any],
) -> Dict[str, Any]:
    """Apply frozen train-fitted scaler & tau_95 to evaluation records (val or decoys)."""
    medians = model["medians"]
    iqrs = model["iqrs"]
    active_fields = model["active_distance_features"]
    proto_vecs = model["proto_vecs"]
    tau_95 = float(model["tau_95"])
    inv_k = 1.0 / float(len(active_fields))

    dists: List[float] = []
    for r in records:
        ft = r["features"]
        vec = tuple((float(ft[k]) - medians[k]) / iqrs[k] for k in active_fields)
        best = math.inf
        for pv in proto_vecs:
            d = math.fsum(abs(a - b) for a, b in zip(vec, pv)) * inv_k
            if d < best:
                best = d
        dists.append(float(best))

    n = len(dists)
    rej = sum(1 for d in dists if d > tau_95)
    acc = n - rej
    return {
        "n": int(n),
        "accepted_count": int(acc),
        "rejected_count": int(rej),
        "acceptance_rate": float(acc / float(n)) if n > 0 else 0.0,
        "rejection_rate": float(rej / float(n)) if n > 0 else 0.0,
        "dist_quantiles": quantile_summary(dists),
        "min_dist": float(min(dists)) if dists else 0.0,
        "max_dist": float(max(dists)) if dists else 0.0,
    }


def summarize_fold_axes_1_to_4(records: Sequence[Dict[str, Any]], pool_name: str) -> Dict[str, Any]:
    """Build exact verifiable Axes 1-4 summary for one fold split (train or val)."""
    n = len(records)
    if n == 0:
        raise ValueError("EMPTY_FOLD_SPLIT")

    # Axis 1: exact order class counts & win32 rate summaries & protocol invariant check
    ord_counts = {k: 0 for k in ORDER_CLASS_KEYS}
    boundary_zero_count = 0
    proto_ok_count = 0
    for r in records:
        ord_counts[r["axis1_t0_order_class"]] += 1
        if r["axis1_t0_boundary_zero"]:
            boundary_zero_count += 1
        if r["protocol_invariant_ok"]:
            proto_ok_count += 1

    win32_rate_means = {
        k: float(math.fsum(sorted(float(r["features"][k]) for r in records)) / float(n))
        for k in (
            "win32_full_aligned_rate",
            "win32_partial_inner_only_rate",
            "win32_partial_outer_only_rate",
            "win32_full_reversed_rate",
            "win32_boundary_zero_rate",
        )
    }

    axis1 = {
        "n": int(n),
        "t0_order_counts": ord_counts,
        "t0_order_rates": {k: float(ord_counts[k] / float(n)) for k in ORDER_CLASS_KEYS},
        "t0_boundary_zero_count": int(boundary_zero_count),
        "t0_boundary_zero_rate": float(boundary_zero_count / float(n)),
        "win32_mean_rates": win32_rate_means,
        "protocol_invariant_ok_count": int(proto_ok_count),
        "protocol_invariant_fail_count": int(n - proto_ok_count),
        "protocol_invariant_rate": float(proto_ok_count / float(n)),
    }

    # Axis 2: 11 dimensionless fan-spread / dev / velocity / accel fields
    axis2_fields: Dict[str, Dict[str, Any]] = {}
    zero_iqr_axis2: List[str] = []
    tot_nan = 0
    tot_inf = 0
    for fname in AXIS2_CROSS_SECTION_FEATURES:
        qs = quantile_summary([float(r["features"][fname]) for r in records])
        axis2_fields[fname] = qs
        tot_nan += int(qs["nan_count"])
        tot_inf += int(qs["inf_count"])
        if qs["is_zero_or_degenerate_iqr"]:
            zero_iqr_axis2.append(fname)
    axis2 = {
        "n": int(n),
        "fields": axis2_fields,
        "zero_iqr_fields": zero_iqr_axis2,
        "total_nan_count": int(tot_nan),
        "total_inf_count": int(tot_inf),
        "all_finite": bool(tot_nan == 0 and tot_inf == 0),
    }

    # Axis 3: aligned streak + pool-specific residence span with explicit left-censoring accounting
    al_vals = [float(r["axis3_aligned_streak_bars"]) for r in records]
    al_cens = sum(1 for r in records if r["axis3_aligned_streak_left_censored"])
    res_vals = [float(r["axis3_pool_residence_span_bars"]) for r in records]
    res_cens = sum(1 for r in records if r["axis3_pool_residence_left_censored"])
    pool_span_name = "arc_neg_v20_span_bars" if pool_name == "arc_observe" else "sprint_pre_buildup_span_bars"
    axis3 = {
        "n": int(n),
        "aligned_streak": {
            "quantiles": quantile_summary(al_vals),
            "left_censored_count": int(al_cens),
            "non_censored_count": int(n - al_cens),
            "left_censored_rate": float(al_cens / float(n)),
        },
        "pool_residence_span_name": pool_span_name,
        "pool_residence_span": {
            "quantiles": quantile_summary(res_vals),
            "left_censored_count": int(res_cens),
            "non_censored_count": int(n - res_cens),
            "left_censored_rate": float(res_cens / float(n)),
        },
    }

    # Axis 4: causal event occurrences/ages, pairwise chronological ordering, and early-vs-late half diffs
    events_summary: Dict[str, Dict[str, Any]] = {}
    for ek in CHRONOLOGY_EVENT_KEYS:
        occ_ages = [float(r["axis4_event_ages"][ek]) for r in records if r["axis4_event_ages"][ek] is not None]
        n_occ = len(occ_ages)
        n_miss = n - n_occ
        events_summary[ek] = {
            "occurred_count": int(n_occ),
            "missing_count": int(n_miss),
            "occurred_rate": float(n_occ / float(n)),
            "age_quantiles_when_occurred": quantile_summary(occ_ages) if n_occ > 0 else None,
        }

    pair_summary: Dict[str, Dict[str, Any]] = {}
    for pname, ea, eb in CHRONOLOGY_PAIRS:
        cnts = {st: 0 for st in PAIR_STATES}
        for r in records:
            cnts[r["axis4_pair_labels"][pname]] += 1
        pair_summary[pname] = {
            "event_a": ea,
            "event_b": eb,
            "counts": cnts,
            "rates": {st: float(cnts[st] / float(n)) for st in PAIR_STATES},
        }

    half_diffs = {
        hk: quantile_summary([float(r["features"][hk]) for r in records])
        for hk in (
            "half_diff_g_norm",
            "half_diff_v10",
            "half_diff_v20",
            "half_diff_aligned_rate",
            "half_diff_bar_range_norm",
        )
    }

    axis4 = {
        "n": int(n),
        "zero_intrabars_order_fabrication": True,
        "events": events_summary,
        "pairwise_chronology": pair_summary,
        "half_window_diffs": half_diffs,
    }
    return {"axis1": axis1, "axis2": axis2, "axis3": axis3, "axis4": axis4}


def build_pool_p0_report_block(
    *,
    pool_name: str,
    all_records_by_eid: Dict[str, Dict[str, Any]],
    eligible_eids_by_fold: Dict[str, List[str]],
    proto_records: Sequence[Dict[str, Any]],
    decoy_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate complete per-pool five-axis confrontation, Axis-5 distance/rejection, and M0/M1 checks."""
    frozen = W23_G0_FROZEN_DENOMINATORS[pool_name]
    all_recs = list(all_records_by_eid.values())
    n_opp = len(all_recs)
    n_a = sum(1 for r in all_recs if r["has_atr60"])
    n_long = sum(1 for r in all_recs if r["side"] == 1)
    n_short = sum(1 for r in all_recs if r["side"] == -1)
    n_proto_ok_all = sum(1 for r in all_recs if r["protocol_invariant_ok"])

    if n_opp != frozen["N_opp"] or n_a != frozen["N_A"] or n_long != frozen["N_opp_long"] or n_short != frozen["N_opp_short"]:
        raise RuntimeError(f"POOL_DENOM_MISMATCH:{pool_name}: opp={n_opp} A={n_a} long={n_long} short={n_short}")
    if n_proto_ok_all != n_opp:
        raise RuntimeError(f"PROTOCOL_INVARIANT_FAIL:{pool_name}: {n_proto_ok_all}/{n_opp}")

    outer_folds_out: Dict[str, Any] = {}
    for yr in OUTER_VAL_YEARS:
        tr_fid = f"outer_{yr}_train"
        va_fid = f"outer_{yr}_val"
        tr_recs = [all_records_by_eid[eid] for eid in eligible_eids_by_fold[tr_fid]]
        va_recs = [all_records_by_eid[eid] for eid in eligible_eids_by_fold[va_fid]]

        exp_tr = frozen["outer_folds"][tr_fid]
        exp_va = frozen["outer_folds"][va_fid]
        if len(tr_recs) != exp_tr["N_fold"] or len(va_recs) != exp_va["N_fold"]:
            raise RuntimeError(f"FOLD_DENOM_MISMATCH:{pool_name}:{yr}: tr={len(tr_recs)} va={len(va_recs)}")

        tr_14 = summarize_fold_axes_1_to_4(tr_recs, pool_name)
        va_14 = summarize_fold_axes_1_to_4(va_recs, pool_name)

        # Axis 5: fit strictly on train, evaluate on train, val, synthetic proto (LOO), synthetic decoys
        dmod = fit_fold_distance_model(tr_recs, proto_records)
        va_dist = score_distance_against_fold_model(va_recs, dmod)
        decoy_dist = score_distance_against_fold_model(decoy_records, dmod)

        proto_loo = dmod["proto_loo_dists"]
        proto_rej = sum(1 for d in proto_loo if d > dmod["tau_95"])
        proto_acc = len(proto_loo) - proto_rej
        proto_eval = {
            "n": len(proto_loo),
            "evaluation_mode": "LEAVE_ONE_MIRROR_PAIR_OUT",
            "accepted_count": int(proto_acc),
            "rejected_count": int(proto_rej),
            "acceptance_rate": float(proto_acc / float(len(proto_loo))),
            "rejection_rate": float(proto_rej / float(len(proto_loo))),
            "dist_quantiles": quantile_summary(proto_loo),
            "min_dist": float(min(proto_loo)),
            "max_dist": float(max(proto_loo)),
        }

        axis5_fold = {
            "distance_metric": "MEAN_L1_MANHATTAN_TO_NEAREST_SYNTHETIC_PROTOTYPE",
            "train_fit_only": True,
            "n_train": int(dmod["n_train"]),
            "n_val": int(va_dist["n"]),
            "active_distance_features": list(dmod["active_distance_features"]),
            "zero_iqr_excluded_fields": list(dmod["zero_iqr_excluded_fields"]),
            "train_medians": dict(dmod["medians"]),
            "train_iqrs": dict(dmod["iqrs"]),
            "k_95_1based": int(dmod["k_95_1based"]),
            "tau_95": float(dmod["tau_95"]),
            "train_dist_quantiles": quantile_summary(dmod["train_dists"]),
            "train_accepted_count": int(dmod["train_accepted"]),
            "train_rejected_count": int(dmod["train_rejected"]),
            "train_rejection_rate": float(dmod["train_rejected"] / float(dmod["n_train"])),
            "val_evaluation": va_dist,
            "synthetic_prototype_evaluation": proto_eval,
            "synthetic_decoy_evaluation": decoy_dist,
            "strict_proto_decoy_separation": bool(proto_eval["max_dist"] < decoy_dist["min_dist"]),
        }

        # M0/M1 fold-isolated V1 standardization & matrix completeness check
        tr_feats = [r["features"] for r in tr_recs]
        va_feats = [r["features"] for r in va_recs]
        v1_fit = fit_v1_fold_standardizer(tr_feats)
        tr_m_chk = apply_v1_fold_standardizer(tr_feats, v1_fit)
        va_m_chk = apply_v1_fold_standardizer(va_feats, v1_fit)

        outer_folds_out[f"outer_{yr}"] = {
            "val_year": int(yr),
            "train_fold_id": tr_fid,
            "val_fold_id": va_fid,
            "denominator_check": {
                "train_n_fold": int(len(tr_recs)),
                "train_nonoverlap_t32": int(exp_tr["nonoverlap_t32"]),
                "train_meets_min_500_and_100": bool(len(tr_recs) >= 500 and exp_tr["nonoverlap_t32"] >= 100),
                "val_n_fold": int(len(va_recs)),
                "val_nonoverlap_t32": int(exp_va["nonoverlap_t32"]),
                "val_meets_min_500_and_100": bool(len(va_recs) >= 500 and exp_va["nonoverlap_t32"] >= 100),
                "zero_events_dropped_from_w23_g0": True,
            },
            "train_axes_1_to_4": tr_14,
            "val_axes_1_to_4": va_14,
            "axis5_distance_and_rejection": axis5_fold,
            "feature_matrix_audit": {
                "m0_dim": len(M0_ALL_FEATURES),
                "m1_unordered_dim": len(M1_UNORDERED_ALL_FEATURES),
                "m1_dim": len(M1_ALL_FEATURES),
                "v1_train_fit_params": v1_fit,
                "train_completeness": tr_m_chk,
                "val_completeness": va_m_chk,
            },
        }

    return {
        "pool": pool_name,
        "family": frozen["family"],
        "independent_pool_no_or_merge": True,
        "inherited_w23_g0_denominators": {
            "N_opp": int(n_opp),
            "N_A": int(n_a),
            "N_A_missing": int(n_opp - n_a),
            "N_H32": int(frozen["N_H32"]),
            "N_opp_long": int(n_long),
            "N_opp_short": int(n_short),
            "binding_fold": frozen["binding_fold"],
            "binding_fold_n_fold": int(frozen["binding_fold_n_fold"]),
            "binding_fold_nonoverlap_t32": int(frozen["binding_fold_nonoverlap_t32"]),
            "all_events_protocol_invariant_ok": int(n_proto_ok_all),
            "zero_events_dropped": True,
        },
        "outer_folds": outer_folds_out,
        "not_measured_fields": {
            "real_labels": "NOT_MEASURED",
            "real_class_counts": "NOT_MEASURED",
            "real_base_rate": "NOT_MEASURED",
            "real_power": "NOT_MEASURED",
            "real_auc": "NOT_MEASURED",
            "real_p_value": "NOT_MEASURED",
            "real_pnl": "NOT_MEASURED",
            "real_win_rate": "NOT_MEASURED",
            "real_mfe": "NOT_MEASURED",
        },
    }
