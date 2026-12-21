"""Pure-stdlib nested feature computation (M0=8, M1_unordered=59, L2-01/L2-02=63/63) & ME_pullback_quiet_l2_v1 (§6, §7).

Features:
- M1_unordered uses sorted-sum aggregation over J_t = [t-7, t-1] so every column is bit-for-bit
  invariant under arbitrary permutations of J_pb subset J_t.
- T01..T08 implement exact conditional permutation centering over Pi(J_pb(t)) with terminal bar t fixed.
- Provides BOTH exact O(m^2) closed-form computation AND brute-force m! permutation reference for C07 verification.
"""

from __future__ import annotations

import itertools
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALL_ORDER_COLUMNS_8,
    KINEMATIC_CHANNELS_8,
    M0_COLUMNS,
    M1_UNORDERED_COLUMNS,
    PRICE_SCALE,
    QUIET_MIN_BARS,
)
from .l2_kinematics import SegmentBaseSeries

# Indices inside 8-tuple Z_j = (V3, V5, V10, V20, V35, G3_5, O3_5, G20_35)
IDX_V3 = 0
IDX_V5 = 1
IDX_V10 = 2
IDX_V20 = 3
IDX_V35 = 4
IDX_G3_5 = 5
IDX_O3_5 = 6
IDX_G20_35 = 7


def _median_2x_int(vals: Sequence[int]) -> int:
    sv = sorted(int(v) for v in vals)
    m = len(sv)
    if m == 0:
        raise ValueError("EMPTY_MEDIAN")
    mid = m // 2
    if m % 2 == 1:
        return 2 * sv[mid]
    return sv[mid - 1] + sv[mid]


def compute_me_pullback_quiet_l2_v1(
    *,
    base: SegmentBaseSeries,
    p: int,
    s0: int,
    t: int,
    tick_int: int,
    base30_me_bg: Optional[float],
    base30_data_quality_status: str,
    base30_limit_lock_status: str,
    base30_conflict_code: str,
) -> Dict[str, Any]:
    """Compute derived L-Stage2 pullback quiet evidence me_pullback_quiet_l2_v1 (§6).

    Strictly disjoint intervals I_push = [p-7, p] (8 bars) and I_pb(t) = [s0, t] (age bars).
    Exact integer comparisons for mirror & tick-scale invariance.
    """
    age = t - s0 + 1
    tk = int(tick_int)
    if tk <= 0:
        raise ValueError(f"NONPOSITIVE_TICK_INT:{tk}")

    # Compute push & pullback range statistics whenever bars exist
    r_push_med_ticks: Optional[float] = None
    r_pb_med_ticks: Optional[float] = None
    q_pb_ratio: Optional[float] = None
    push_r_ge_2_share: Optional[float] = None
    med2x_push: Optional[int] = None
    med2x_pb: Optional[int] = None
    push_ge2_cnt = 0

    if p >= 7 and base.streak_valid[p] >= 8:
        push_ranges = [base.h_int[i] - base.l_int[i] for i in range(p - 7, p + 1)]
        med2x_push = _median_2x_int(push_ranges)
        r_push_med_ticks = float(med2x_push) / float(2 * tk)
        push_ge2_cnt = sum(1 for r in push_ranges if r >= 2 * tk)
        push_r_ge_2_share = float(push_ge2_cnt) / 8.0

    if s0 <= t and base.streak_valid[t] >= age:
        pb_ranges = [base.h_int[i] - base.l_int[i] for i in range(s0, t + 1)]
        med2x_pb = _median_2x_int(pb_ranges)
        r_pb_med_ticks = float(med2x_pb) / float(2 * tk)

    if med2x_push is not None and med2x_push > 0 and med2x_pb is not None:
        q_pb_ratio = float(med2x_pb) / float(med2x_push)

    no_unresolved_limit_conflict = (
        base30_limit_lock_status == "EXCLUDED"
        and base30_conflict_code not in ("LIMIT_LOCK_CURRENT_SUPERSEDES_ME", "LIMIT_LOCK_IN_WINDOW_CONFLICT")
    )

    if base30_data_quality_status != "VALID":
        state, reason = "UNKNOWN_DATA_INVALID", f"DATA_QUALITY_{base30_data_quality_status}"
    elif not no_unresolved_limit_conflict:
        state, reason = "UNKNOWN_LIMIT_CONFLICT", f"LIMIT_CONFLICT_{base30_limit_lock_status}_{base30_conflict_code}"
    elif age < QUIET_MIN_BARS:
        state, reason = "UNKNOWN_AGE_LT_2", "PULLBACK_AGE_LT_2"
    elif base30_me_bg is None or med2x_push is None or med2x_pb is None:
        state, reason = "UNKNOWN_INSUFFICIENT_HISTORY", "MISSING_ME_BG_OR_PUSH_WINDOW"
    elif med2x_push <= 0:
        state, reason = "UNKNOWN_ZERO_PUSH_MEDIAN_RANGE", "R_PUSH_LE_0"
    else:
        # Exact rational checks:
        # ME_bg >= 0.60 (ME_bg is k/80; k >= 48 <=> 48/80 = 0.60 exact in IEEE-754)
        # push_r_ge_2_share >= 0.60 <=> 5 * push_ge2_cnt >= 3 * 8 = 24 <=> push_ge2_cnt >= 5
        # Q_pb <= 0.50 <=> 2 * med2x_pb <= med2x_push
        me_bg_ok = base30_me_bg >= 0.60 - 1e-12
        push_act_ok = (5 * push_ge2_cnt) >= 24
        q_ok = (2 * med2x_pb) <= med2x_push
        if me_bg_ok and push_act_ok and q_ok:
            state, reason = "TRUE", "ALL_CRITERIA_MET"
        else:
            fails: List[str] = []
            if not me_bg_ok:
                fails.append("ME_BG_LT_060")
            if not push_act_ok:
                fails.append("PUSH_ACT_LT_060")
            if not q_ok:
                fails.append("Q_PB_GT_050")
            state, reason = "FALSE", "|".join(fails)

    return {
        "me_pullback_quiet_l2_v1": state,
        "me_pullback_quiet_l2_reason": reason,
        "r_push_median_ticks": r_push_med_ticks,
        "r_pb_median_ticks": r_pb_med_ticks,
        "q_pb_ratio": q_pb_ratio,
        "push_r_ge_2_share": push_r_ge_2_share,
    }


# ---------------------------------------------------------------------------
# Exact Conditional Permutation Centering for T01..T08 (§7.3)
# ---------------------------------------------------------------------------

def _is_weak(z: Tuple[float, ...], pred_kind: str) -> bool:
    if pred_kind == "V3":
        return z[IDX_V3] <= 0.0
    if pred_kind == "V5":
        return z[IDX_V5] <= 0.0
    if pred_kind == "O3_5":
        return z[IDX_O3_5] <= 0.0
    if pred_kind == "fast":
        return (z[IDX_V3] <= 0.0) or (z[IDX_V5] <= 0.0)
    if pred_kind == "core":
        return (z[IDX_V20] <= 0.0) or (z[IDX_V35] <= 0.0)
    raise ValueError(f"UNKNOWN_PRED_KIND:{pred_kind}")


def _obs_tau_for_pred(seq: Sequence[Tuple[float, ...]], pred_kind: str) -> Optional[int]:
    """Return local recovery index tau_tilde in {1..m+1} if weak set is non-empty, else None."""
    age = len(seq)  # m + 1
    u_min: Optional[int] = None
    for idx, z in enumerate(seq):
        if _is_weak(z, pred_kind):
            u_min = idx
            break
    if u_min is None:
        return None
    for idx in range(u_min + 1, age):
        if not _is_weak(seq[idx], pred_kind):
            return idx
    return age  # right-censored bound t + 1 in local coords (terminal is m = age - 1)


def _exact_expected_tau_binary(w: int, m: int, term_is_rec: bool) -> float:
    """Exact expectation of tau_tilde over all m! permutations of J_pb with w weak and r=m-w rec bars.

    Precondition: weak set over [0..m] is non-empty (so w >= 1 or not term_is_rec).
    """
    r = m - w
    tau_end = float(m if term_is_rec else (m + 1))
    if w == 0:
        # Only terminal bar m is weak -> u_min = m, no bar after m -> tau = m + 1
        return float(m + 1)
    if r == 0:
        # All m bars in J_pb are weak -> u_min = 0 -> first rec can only be at m (if term_is_rec) else m+1
        return tau_end

    total = math.comb(m, w)
    # k = r case: all r R's before first W -> 1 string -> tau_end
    acc = tau_end
    for k in range(r):
        for j in range(w):
            # k R's, then (1+j) W's, then 1 R at index (k + 1 + j), remaining (m - k - j - 2) slots have (w - 1 - j) W's
            cnt = math.comb(m - k - j - 2, w - 1 - j)
            acc += float(cnt * (k + 1 + j))
    return acc / float(total)


def _dual_recovery_excess_analytical(
    pb_prev: Sequence[Tuple[float, ...]],
    z_term: Tuple[float, ...],
    pred_a: str,
    pred_b: str,
) -> float:
    m = len(pb_prev)
    seq = list(pb_prev) + [z_term]
    tau_a = _obs_tau_for_pred(seq, pred_a)
    tau_b = _obs_tau_for_pred(seq, pred_b)
    if tau_a is None or tau_b is None:
        return 0.0
    r_obs = float(tau_b - tau_a) / 8.0

    wa = sum(1 for z in pb_prev if _is_weak(z, pred_a))
    wb = sum(1 for z in pb_prev if _is_weak(z, pred_b))
    term_rec_a = not _is_weak(z_term, pred_a)
    term_rec_b = not _is_weak(z_term, pred_b)

    e_tau_a = _exact_expected_tau_binary(wa, m, term_rec_a)
    e_tau_b = _exact_expected_tau_binary(wb, m, term_rec_b)
    e_r = (e_tau_b - e_tau_a) / 8.0
    return r_obs - e_r


def _ols_trend_slope_j_pb(vals: Sequence[float]) -> float:
    """OLS slope of vals over x_u = u / 7.0 (u = 0..m-1, m >= 2). Exact permutation expectation = 0.0."""
    m = len(vals)
    if m < 2:
        return 0.0
    half_m1 = 0.5 * float(m - 1)
    num = 0.0
    for u, y in enumerate(vals):
        num += (float(u) - half_m1) * float(y)
    # sum_u (u - (m-1)/2)^2 = m*(m^2 - 1)/12; x_u = u / 7.0 => slope_x = 7.0 * slope_u
    denom_u = float(m * (m * m - 1)) / 12.0
    return (7.0 * num) / denom_u


def _terminal_pos_run_excess_analytical(
    pb_prev_flags: Sequence[bool],
    term_flag: bool,
) -> float:
    """Exact conditional permutation centering of terminal positive run / 8.0."""
    if not term_flag:
        return 0.0
    m = len(pb_prev_flags)
    k = sum(1 for f in pb_prev_flags if f)
    if k == 0 or k == m:
        return 0.0
    obs_prev_run = 0
    for f in reversed(pb_prev_flags):
        if f:
            obs_prev_run += 1
        else:
            break
    exp_prev_run = float(k) / float(m - k + 1)
    return (float(obs_prev_run) - exp_prev_run) / 8.0


def _contraction_expansion_excess_analytical(o35_prev: Sequence[float]) -> float:
    """Exact conditional permutation centering of ordered (O35_i < 0 & O35_j > 0) pair ratio."""
    m = len(o35_prev)
    if m < 2:
        return 0.0
    pairs_total = (m * (m - 1)) // 2
    n_neg = 0
    n_pos = 0
    c_neg_pos = 0
    for val in o35_prev:
        if val < 0.0:
            n_neg += 1
        elif val > 0.0:
            n_pos += 1
            c_neg_pos += n_neg
    r_obs = float(c_neg_pos) / float(pairs_total)
    e_r = float(n_neg * n_pos) / float(2 * pairs_total)
    return r_obs - e_r


def compute_order_features_t01_t08(
    pb_prev: Sequence[Tuple[float, ...]],
    z_term: Tuple[float, ...],
) -> Tuple[Dict[str, float], str]:
    """Compute exact conditional-permutation-centered T01..T08 (§7.3).

    Args:
        pb_prev: Z vectors on J_pb(t) = [s0, t-1], length m = age - 1 in {0..7}.
        z_term: Z vector at fixed terminal bar t.
    Returns:
        (dict mapping ALL_ORDER_COLUMNS_8 -> float, order_perm_status).
    """
    m = len(pb_prev)
    if m <= 1:
        return {col: 0.0 for col in ALL_ORDER_COLUMNS_8}, "NO_PERMUTATION_DEGREE"

    t01 = _dual_recovery_excess_analytical(pb_prev, z_term, "V3", "V5")
    t02 = _ols_trend_slope_j_pb([z[IDX_V3] - z[IDX_V5] for z in pb_prev])
    t03 = _dual_recovery_excess_analytical(pb_prev, z_term, "fast", "core")
    t04 = _terminal_pos_run_excess_analytical(
        [(z[IDX_V3] > 0.0 and z[IDX_V5] > 0.0) for z in pb_prev],
        (z_term[IDX_V3] > 0.0 and z_term[IDX_V5] > 0.0),
    )

    o35_prev = [z[IDX_O3_5] for z in pb_prev]
    t05 = _contraction_expansion_excess_analytical(o35_prev)
    t06 = _ols_trend_slope_j_pb(o35_prev)
    t07 = _dual_recovery_excess_analytical(pb_prev, z_term, "O3_5", "V5")
    t08 = _terminal_pos_run_excess_analytical(
        [v > 0.0 for v in o35_prev],
        z_term[IDX_O3_5] > 0.0,
    )

    out = {
        "lag35_order_excess": t01,
        "fast_slope_trend_excess": t02,
        "fast_core_lead_excess": t03,
        "fast_positive_run_excess": t04,
        "contraction_expansion_excess": t05,
        "gap_velocity_trend_excess": t06,
        "gap_vs_ma5_lag_excess": t07,
        "gap_positive_run_excess": t08,
    }
    return out, "EXACT_CONDITIONAL_PERMUTATION_CENTERED"


def raw_order_stats_r1_r8(
    pb_prev: Sequence[Tuple[float, ...]],
    z_term: Tuple[float, ...],
) -> Dict[str, float]:
    """Raw (uncentered) R_1..R_8 on a single sequence S(pi) = pb_prev + [z_term] (for brute-force C07 test)."""
    m = len(pb_prev)
    seq = list(pb_prev) + [z_term]

    def _r_pair(pa: str, pb: str) -> float:
        ta = _obs_tau_for_pred(seq, pa)
        tb = _obs_tau_for_pred(seq, pb)
        if ta is None or tb is None:
            return 0.0
        return float(tb - ta) / 8.0

    def _r_run(pred: Callable[[Tuple[float, ...]], bool]) -> float:
        r = 0
        for z in reversed(seq):
            if pred(z):
                r += 1
            else:
                break
        return float(r) / 8.0

    o35_prev = [z[IDX_O3_5] for z in pb_prev]
    pairs_total = (m * (m - 1)) // 2
    c_np = 0
    for i in range(m):
        if o35_prev[i] < 0.0:
            for j in range(i + 1, m):
                if o35_prev[j] > 0.0:
                    c_np += 1

    return {
        "lag35_order_excess": _r_pair("V3", "V5"),
        "fast_slope_trend_excess": _ols_trend_slope_j_pb([z[IDX_V3] - z[IDX_V5] for z in pb_prev]),
        "fast_core_lead_excess": _r_pair("fast", "core"),
        "fast_positive_run_excess": _r_run(lambda z: z[IDX_V3] > 0.0 and z[IDX_V5] > 0.0),
        "contraction_expansion_excess": float(c_np) / float(pairs_total) if pairs_total > 0 else 0.0,
        "gap_velocity_trend_excess": _ols_trend_slope_j_pb(o35_prev),
        "gap_vs_ma5_lag_excess": _r_pair("O3_5", "V5"),
        "gap_positive_run_excess": _r_run(lambda z: z[IDX_O3_5] > 0.0),
    }


def compute_order_features_bruteforce_m_factorial(
    pb_prev: Sequence[Tuple[float, ...]],
    z_term: Tuple[float, ...],
) -> Dict[str, float]:
    """Reference brute-force m! enumeration over Pi(J_pb) for unit test C07 (supports m in {2..7})."""
    m = len(pb_prev)
    if m <= 1:
        return {col: 0.0 for col in ALL_ORDER_COLUMNS_8}
    r_id = raw_order_stats_r1_r8(pb_prev, z_term)
    sums = {col: 0.0 for col in ALL_ORDER_COLUMNS_8}
    count = 0
    for perm in itertools.permutations(pb_prev):
        r_p = raw_order_stats_r1_r8(perm, z_term)
        for col in ALL_ORDER_COLUMNS_8:
            sums[col] += r_p[col]
        count += 1
    return {col: r_id[col] - (sums[col] / float(count)) for col in ALL_ORDER_COLUMNS_8}


def compute_m1_unordered_from_z_window(
    *,
    m0_vals: Dict[str, Optional[float]],
    z_prev7: Sequence[Optional[Tuple[float, ...]]],
    z_now: Optional[Tuple[float, ...]],
    pi_core_bounded: Optional[float],
    pi_fan_bounded: Optional[float],
) -> Tuple[Dict[str, Optional[float]], bool, str]:
    """Compute M1_unordered (59 columns) from M0 + Z_{t-7..t-1} + Z_t + bounded penetrations.

    Uses ascending-sorted channel lists before mean/std summation so EVERY column is bit-for-bit
    identical under arbitrary permutations of J_pb subset J_t.
    """
    feats: Dict[str, Optional[float]] = dict(m0_vals)
    missing_reasons: List[str] = []

    for col in M0_COLUMNS:
        v = feats.get(col)
        if v is None or not math.isfinite(v):
            missing_reasons.append(f"M0_MISSING_{col}")

    z_ok = (len(z_prev7) == 7) and (z_now is not None) and all(z is not None for z in z_prev7)
    if not z_ok:
        missing_reasons.append("Z_WINDOW_INCOMPLETE")
        for ch in KINEMATIC_CHANNELS_8:
            for sfx in ("now", "mean_prev7", "std_prev7", "nonpos_share_prev7", "had_nonpos_prev7", "had_nonpos_now_pos"):
                feats[f"{ch}_{sfx}"] = None
        feats["pi_core_bounded"] = pi_core_bounded
        feats["pi_fan_bounded"] = pi_fan_bounded
        feats["fast_recovered_core_intact_static"] = None
        if pi_core_bounded is None:
            missing_reasons.append("PI_CORE_MISSING")
        if pi_fan_bounded is None:
            missing_reasons.append("PI_FAN_MISSING")
        return feats, False, "|".join(missing_reasons)

    assert z_now is not None
    z7: List[Tuple[float, ...]] = [z for z in z_prev7 if z is not None]

    for ch_idx, ch_name in enumerate(KINEMATIC_CHANNELS_8):
        now_v = float(z_now[ch_idx])
        # Sort ascending for exact bit-level permutation invariance!
        sorted_vals = sorted(float(z[ch_idx]) for z in z7)
        mean_v = math.fsum(sorted_vals) / 7.0
        sq_diffs = sorted((v - mean_v) * (v - mean_v) for v in sorted_vals)
        std_v = math.sqrt(math.fsum(sq_diffs) / 7.0)
        nonpos_cnt = sum(1 for v in sorted_vals if v <= 0.0)
        nonpos_share = float(nonpos_cnt) / 7.0
        had_nonpos = 1.0 if nonpos_cnt > 0 else 0.0
        had_nonpos_now_pos = 1.0 if (nonpos_cnt > 0 and now_v > 0.0) else 0.0

        feats[f"{ch_name}_now"] = now_v
        feats[f"{ch_name}_mean_prev7"] = mean_v
        feats[f"{ch_name}_std_prev7"] = std_v
        feats[f"{ch_name}_nonpos_share_prev7"] = nonpos_share
        feats[f"{ch_name}_had_nonpos_prev7"] = had_nonpos
        feats[f"{ch_name}_had_nonpos_now_pos"] = had_nonpos_now_pos

    feats["pi_core_bounded"] = pi_core_bounded
    feats["pi_fan_bounded"] = pi_fan_bounded
    if pi_core_bounded is None or not math.isfinite(pi_core_bounded):
        missing_reasons.append("PI_CORE_MISSING")
    if pi_fan_bounded is None or not math.isfinite(pi_fan_bounded):
        missing_reasons.append("PI_FAN_MISSING")

    static_comp = (
        1.0
        if (
            feats["V3_had_nonpos_now_pos"] == 1.0
            and feats["V5_had_nonpos_now_pos"] == 1.0
            and feats["V20_had_nonpos_prev7"] == 0.0
            and feats["V35_had_nonpos_prev7"] == 0.0
            and float(z_now[IDX_V20]) > 0.0
            and float(z_now[IDX_V35]) > 0.0
        )
        else 0.0
    )
    feats["fast_recovered_core_intact_static"] = static_comp

    all_valid = len(missing_reasons) == 0
    return feats, all_valid, ("NONE" if all_valid else "|".join(missing_reasons))


def compute_all_67_features_at_bar(
    *,
    base: SegmentBaseSeries,
    z_series: Sequence[Optional[Tuple[float, ...]]],
    s: int,
    p: int,
    s0: int,
    t: int,
    l_pb_dir_int: int,
) -> Dict[str, Any]:
    """Compute M0 (8), M1_unordered (59), and T01..T08 (total 67 features) at pullback bar t (§5.2, §7).

    Args:
        l_pb_dir_int: min_{j in [s0, t]} L_j^* in exact integer units:
                      min(l_int[s0..t]) for s=+1; -max(h_int[s0..t]) for s=-1.
    """
    age = t - s0 + 1
    c = base.c_int
    h = base.h_int
    l = base.l_int

    # Frozen push-end snapshot denominators
    st60_p = base.sum_tr60[p]
    st60_p8 = base.sum_tr60[p - 8] if (p >= 8 and base.streak_valid[p] >= 69) else None
    st14_t = base.sum_tr14[t]
    st60_t = base.sum_tr60[t]

    # M0 (8 columns)
    p01: Optional[float] = None
    p02: Optional[float] = None
    p03: Optional[float] = None
    if p >= 8 and base.streak_valid[p] >= 69 and st60_p8 is not None and st60_p8 > 0:
        net_int = s * (c[p] - c[p - 8])
        p01 = (60.0 * float(net_int)) / float(st60_p8)
        path_len = 0
        for j in range(p - 7, p + 1):
            path_len += abs(c[j] - c[j - 1])
        if path_len > 0:
            p02 = float(net_int) / float(path_len)
        # P03: push_mae_atr = max_{u in [p-8,p]} (max_{v in [p-8,u]} P_v - L_u^*) / ATR60(p-8)
        run_peak = s * c[p - 8]
        max_dd = 0
        for u in range(p - 8, p + 1):
            pu = s * c[u]
            if pu > run_peak:
                run_peak = pu
            lu_star = l[u] if s == 1 else -h[u]
            dd = run_peak - lu_star
            if dd > max_dd:
                max_dd = dd
        p03 = (60.0 * float(max_dd)) / float(st60_p8)

    p04: Optional[float] = None
    p06: Optional[float] = None
    p07: Optional[float] = None
    if st60_p is not None and st60_p > 0:
        pp_dir = s * c[p]
        pt_dir = s * c[t]
        pt1_dir = s * c[t - 1]
        p04 = (60.0 * float(pp_dir - l_pb_dir_int)) / float(st60_p)
        p06 = (60.0 * float(pt_dir - l_pb_dir_int)) / float(st60_p)
        p07 = (60.0 * float(pt_dir - pt1_dir)) / float(st60_p)

    p05 = float(age)
    p08: Optional[float] = None
    if st14_t is not None and st60_t is not None and st60_t > 0:
        p08 = (60.0 * float(st14_t)) / (14.0 * float(st60_t))

    m0_vals: Dict[str, Optional[float]] = {
        "push_net_atr": p01,
        "push_er_signed": p02,
        "push_mae_atr": p03,
        "pullback_depth_atr": p04,
        "pullback_age": p05,
        "close_rebound_atr": p06,
        "last_close_change_atr": p07,
        "atr14_over_atr60": p08,
    }

    # Bounded penetrations (§5.2) with exact integer additive-mirror cancellation
    pi_core_raw: Optional[float] = None
    pi_fan_raw: Optional[float] = None
    pi_core_bounded: Optional[float] = None
    pi_fan_bounded: Optional[float] = None
    pi_core_small_denom = False
    pi_fan_small_denom = False

    s20_p = base.ma_sums[20][p]
    s35_p = base.ma_sums[35][p]
    s60_p = base.ma_sums[60][p]
    if s20_p is not None and s35_p is not None and st60_p is not None and st60_p > 0:
        num_b20_lpb = s * s20_p - 20 * l_pb_dir_int  # 20 * (B20 - L_pb)
        den_core = s * (35 * s20_p - 20 * s35_p)     # 700 * (B20 - B35)
        if den_core > 0:
            core_gap_atr = (60.0 * float(den_core)) / float(700 * st60_p)
            pi_core_small_denom = core_gap_atr < 1e-6
            pi_core_raw = (35.0 * float(num_b20_lpb)) / float(den_core)
            pi_core_bounded = pi_core_raw / (1.0 + abs(pi_core_raw))
        if s60_p is not None:
            den_fan = s * (3 * s20_p - s60_p)        # 60 * (B20 - B60)
            if den_fan > 0:
                fan_gap_atr = float(den_fan) / float(st60_p)
                pi_fan_small_denom = fan_gap_atr < 1e-6
                pi_fan_raw = (3.0 * float(num_b20_lpb)) / float(den_fan)
                pi_fan_bounded = pi_fan_raw / (1.0 + abs(pi_fan_raw))

    z_prev7 = [z_series[j] if j >= 0 else None for j in range(t - 7, t)]
    z_now = z_series[t]
    feats_59, valid_59, miss_reason = compute_m1_unordered_from_z_window(
        m0_vals=m0_vals,
        z_prev7=z_prev7,
        z_now=z_now,
        pi_core_bounded=pi_core_bounded,
        pi_fan_bounded=pi_fan_bounded,
    )

    # Order features T01..T08 (§7.3)
    pb_prev_z = [z_series[j] for j in range(s0, t)]
    pb_z_complete = (z_now is not None) and all(z is not None for z in pb_prev_z)
    if pb_z_complete:
        assert z_now is not None
        t_dict, perm_status = compute_order_features_t01_t08(
            [z for z in pb_prev_z if z is not None], z_now
        )
    else:
        t_dict = {col: None for col in ALL_ORDER_COLUMNS_8}
        perm_status = "UNKNOWN_MISSING_Z_HISTORY"
        if valid_59:
            valid_59 = False
            miss_reason = "PB_Z_HISTORY_INCOMPLETE"

    all_feats: Dict[str, Optional[float]] = dict(feats_59)
    all_feats.update(t_dict)
    return {
        "features": all_feats,
        "all_core_features_valid": valid_59 and pb_z_complete,
        "missing_core_feature_reason": miss_reason,
        "order_perm_status": perm_status,
        "pi_core_raw": pi_core_raw,
        "pi_fan_raw": pi_fan_raw,
        "pi_core_small_denom": pi_core_small_denom,
        "pi_fan_small_denom": pi_fan_small_denom,
    }
