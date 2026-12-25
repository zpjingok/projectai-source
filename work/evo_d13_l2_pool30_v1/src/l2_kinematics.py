"""Pure-stdlib exact-integer OHLC scaling, 11-MA, raw ATR14/ATR60, and directional kinematics (§4).

Zero third-party dependencies. Bit-exact under RC2.1 additive mirror (O'=2P-O, H'=2P-L, L'=2P-H, C'=2P-C)
with direction flip (+1 <-> -1) and under exact positive rational tick/OHLC scaling.
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import A_PUSH_D_MIN, A_PUSH_ER8_MIN, MA_PERIODS, PRICE_SCALE


class KinematicsError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def scale_price_exact(val: float, price_scale: int = PRICE_SCALE, _cache: Optional[Dict[float, int]] = None) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise KinematicsError("INVALID_PRICE_TYPE", type(val).__name__)
    fv = float(val)
    if _cache is not None and fv in _cache:
        return _cache[fv]
    if not math.isfinite(fv) or fv <= 0.0:
        raise KinematicsError("NON_POSITIVE_OR_NON_FINITE_PRICE", repr(val))
    dec = decimal.Decimal(str(fv))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise KinematicsError("NONZERO_ROUNDING_RESIDUAL", f"val={val!r} scale={price_scale}")
    if _cache is not None:
        _cache[fv] = iv
    return iv


def scale_ohlc_exact(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    price_scale: int = PRICE_SCALE,
) -> Tuple[List[int], List[int], List[int], List[int]]:
    n = len(closes)
    if not (len(opens) == len(highs) == len(lows) == n):
        raise KinematicsError("OHLC_LEN_MISMATCH", str(n))
    cache: Dict[float, int] = {}
    oi = [scale_price_exact(opens[i], price_scale, cache) for i in range(n)]
    hi = [scale_price_exact(highs[i], price_scale, cache) for i in range(n)]
    li = [scale_price_exact(lows[i], price_scale, cache) for i in range(n)]
    ci = [scale_price_exact(closes[i], price_scale, cache) for i in range(n)]
    return oi, hi, li, ci


def additive_mirror_ohlc_int(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    pivot_int: int,
) -> Tuple[List[int], List[int], List[int], List[int]]:
    two_p = 2 * int(pivot_int)
    mo = [two_p - int(x) for x in o_int]
    mh = [two_p - int(x) for x in l_int]
    ml = [two_p - int(x) for x in h_int]
    mc = [two_p - int(x) for x in c_int]
    for i in range(len(mc)):
        if mo[i] <= 0 or mh[i] <= 0 or ml[i] <= 0 or mc[i] <= 0 or mh[i] < ml[i]:
            raise KinematicsError("MIRROR_NON_POSITIVE_OR_INVERTED", f"idx={i}")
    return mo, mh, ml, mc


def scale_ohlc_and_tick_int(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    tick_int: int,
    factor_num: int,
    factor_den: int = 1,
) -> Tuple[List[int], List[int], List[int], List[int], int]:
    if factor_num <= 0 or factor_den <= 0:
        raise KinematicsError("INVALID_SCALE_FACTOR", f"{factor_num}/{factor_den}")

    def _s(v: int) -> int:
        prod = int(v) * factor_num
        if prod % factor_den != 0:
            raise KinematicsError("NON_EXACT_SCALING", f"{v}*{factor_num}/{factor_den}")
        return prod // factor_den

    return (
        [_s(x) for x in o_int],
        [_s(x) for x in h_int],
        [_s(x) for x in l_int],
        [_s(x) for x in c_int],
        _s(tick_int),
    )


@dataclass
class SegmentBaseSeries:
    """Exact integer causal 11-MA sums and raw TR/ATR14/ATR60 sums over a single contract segment."""

    n: int
    o_int: List[int]
    h_int: List[int]
    l_int: List[int]
    c_int: List[int]
    valid_ohlc: List[bool]
    gap_break: List[bool]
    streak_valid: List[int]
    ma_sums: Dict[int, List[Optional[int]]]
    sum_tr14: List[Optional[int]]
    sum_tr60: List[Optional[int]]
    tr_int: List[Optional[int]]


def compute_segment_base_series(
    *,
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    valid_ohlc: Sequence[bool],
    gap_break: Sequence[bool],
) -> SegmentBaseSeries:
    """Compute exact causal 11-MA sums and TR/ATR14/ATR60 sums matching BASE30 bit-for-bit."""
    n = len(c_int)
    if not (len(o_int) == len(h_int) == len(l_int) == len(valid_ohlc) == len(gap_break) == n):
        raise KinematicsError("BASE_SERIES_LEN_MISMATCH", str(n))

    streak_valid: List[int] = [0] * n
    ma_sums: Dict[int, List[Optional[int]]] = {p: [None] * n for p in MA_PERIODS}
    sum_tr14_out: List[Optional[int]] = [None] * n
    sum_tr60_out: List[Optional[int]] = [None] * n
    tr_out: List[Optional[int]] = [None] * n

    run_c: List[int] = []
    run_tr: List[int] = []
    running_ma: Dict[int, int] = {p: 0 for p in MA_PERIODS}
    s_tr14 = 0
    s_tr60 = 0

    for i in range(n):
        is_brk = bool(gap_break[i])
        is_ok = bool(valid_ohlc[i]) and (int(h_int[i]) >= int(l_int[i]))
        if is_brk or not is_ok:
            run_c.clear()
            run_tr.clear()
            for p in MA_PERIODS:
                running_ma[p] = 0
            s_tr14 = 0
            s_tr60 = 0
            if not is_ok:
                streak_valid[i] = 0
                continue

        hi = int(h_int[i])
        li = int(l_int[i])
        ci = int(c_int[i])
        if run_c:
            prev_c = run_c[-1]
            tr_i = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            tr_out[i] = tr_i
            run_tr.append(tr_i)
            s_tr14 += tr_i
            if len(run_tr) > 14:
                s_tr14 -= run_tr[-15]
            if len(run_tr) >= 14:
                sum_tr14_out[i] = s_tr14
            s_tr60 += tr_i
            if len(run_tr) > 60:
                s_tr60 -= run_tr[-61]
            if len(run_tr) >= 60:
                sum_tr60_out[i] = s_tr60

        run_c.append(ci)
        st = len(run_c)
        streak_valid[i] = st
        for p in MA_PERIODS:
            running_ma[p] += ci
            if st > p:
                running_ma[p] -= run_c[st - 1 - p]
            if st >= p:
                ma_sums[p][i] = running_ma[p]

    return SegmentBaseSeries(
        n=n,
        o_int=[int(x) for x in o_int],
        h_int=[int(x) for x in h_int],
        l_int=[int(x) for x in l_int],
        c_int=[int(x) for x in c_int],
        valid_ohlc=[bool(x) for x in valid_ohlc],
        gap_break=[bool(x) for x in gap_break],
        streak_valid=streak_valid,
        ma_sums=ma_sums,
        sum_tr14=sum_tr14_out,
        sum_tr60=sum_tr60_out,
        tr_int=tr_out,
    )


def compute_v_n(base: SegmentBaseSeries, i: int, n_per: int, s: int) -> Optional[float]:
    """V_n(t) = n * (M_n(t) - M_n(t-1)) / ATR60(t) = 60 * s * (C[t] - C[t-n]) / sum_tr60[t]."""
    st = base.streak_valid[i]
    if st < n_per + 1 or st < 61:
        return None
    st60 = base.sum_tr60[i]
    if st60 is None or st60 <= 0:
        return None
    diff_int = s * (base.c_int[i] - base.c_int[i - n_per])
    return (60.0 * float(diff_int)) / float(st60)


def compute_g_ab(base: SegmentBaseSeries, i: int, a: int, b: int, s: int) -> Optional[float]:
    """G_{a,b}(t) = (M_a(t) - M_b(t)) / ATR60(t) = 60 * s * (b*sum_a - a*sum_b) / (a*b*sum_tr60)."""
    st = base.streak_valid[i]
    if st < max(a, b) or st < 61:
        return None
    st60 = base.sum_tr60[i]
    if st60 is None or st60 <= 0:
        return None
    sa = base.ma_sums[a][i]
    sb = base.ma_sums[b][i]
    if sa is None or sb is None:
        return None
    num_int = s * (b * sa - a * sb)
    return (60.0 * float(num_int)) / float(a * b * st60)


def compute_o_ab(base: SegmentBaseSeries, i: int, a: int, b: int, s: int) -> Optional[float]:
    """O_{a,b}(t) = a * [(M_a(t)-M_b(t)) - (M_a(t-1)-M_b(t-1))] / ATR60(t), a < b."""
    st = base.streak_valid[i]
    if st < max(a, b) + 1 or st < 61:
        return None
    st60 = base.sum_tr60[i]
    if st60 is None or st60 <= 0:
        return None
    num_int = s * (b * (base.c_int[i] - base.c_int[i - a]) - a * (base.c_int[i] - base.c_int[i - b]))
    return (60.0 * float(num_int)) / float(b * st60)


def compute_z_vector(base: SegmentBaseSeries, i: int, s: int) -> Optional[Tuple[float, ...]]:
    """8-channel kinematic state vector Z_j = (V3, V5, V10, V20, V35, G3_5, O3_5, G20_35)."""
    st = base.streak_valid[i]
    if st < 61:
        return None
    st60 = base.sum_tr60[i]
    if st60 is None or st60 <= 0:
        return None
    c = base.c_int
    inv_st60 = 60.0 / float(st60)
    ci = c[i]
    v3 = float(s * (ci - c[i - 3])) * inv_st60
    v5 = float(s * (ci - c[i - 5])) * inv_st60
    v10 = float(s * (ci - c[i - 10])) * inv_st60
    v20 = float(s * (ci - c[i - 20])) * inv_st60
    v35 = float(s * (ci - c[i - 35])) * inv_st60
    s3 = base.ma_sums[3][i]
    s5 = base.ma_sums[5][i]
    s20 = base.ma_sums[20][i]
    s35 = base.ma_sums[35][i]
    if s3 is None or s5 is None or s20 is None or s35 is None:
        return None
    g3_5 = float(s * (5 * s3 - 3 * s5)) * (60.0 / float(15 * st60))
    o3_5 = float(s * (5 * (ci - c[i - 3]) - 3 * (ci - c[i - 5]))) * (60.0 / float(5 * st60))
    g20_35 = float(s * (35 * s20 - 20 * s35)) * (60.0 / float(700 * st60))
    return (v3, v5, v10, v20, v35, g3_5, o3_5, g20_35)


def eval_b_fan_and_separation(base: SegmentBaseSeries, i: int, s: int) -> Dict[str, Any]:
    """Exact integer evaluation of B-push confirmation (§4.1), 5-item score F(t), and SEP_CORE/SEP_DEEP (§5.3)."""
    st = base.streak_valid[i]
    st60 = base.sum_tr60[i]
    if st < 61 or st60 is None or st60 <= 0:
        return {
            "valid": False,
            "b_fan_ok": False,
            "fan_score_f": 0,
            "sep_core": True,
            "sep_deep": True,
            "v20_pos": False,
            "v35_pos": False,
            "v50_pos": False,
            "v60_pos": False,
            "g20_35_pos": False,
            "g50_60_pos": False,
        }
    s20 = base.ma_sums[20][i]
    s35 = base.ma_sums[35][i]
    s50 = base.ma_sums[50][i]
    s60 = base.ma_sums[60][i]
    assert s20 is not None and s35 is not None and s50 is not None and s60 is not None

    c = base.c_int
    ci = c[i]
    # Exact integer comparisons (100% additive-mirror invariant!)
    m20_gt_m35 = (s * (35 * s20 - 20 * s35)) > 0
    m35_gt_m50 = (s * (50 * s35 - 35 * s50)) > 0
    m50_gt_m60 = (s * (60 * s50 - 50 * s60)) > 0
    dv20 = s * (ci - c[i - 20])
    dv35 = s * (ci - c[i - 35])
    dv50 = s * (ci - c[i - 50])
    dv60 = s * (ci - c[i - 60])
    v20_plus_v35_pos = (dv20 + dv35) > 0
    v50_plus_v60_pos = (dv50 + dv60) > 0

    fan_score = (
        int(m20_gt_m35)
        + int(m35_gt_m50)
        + int(m50_gt_m60)
        + int(v20_plus_v35_pos)
        + int(v50_plus_v60_pos)
    )
    b_fan_ok = fan_score == 5
    sep_core = (not m20_gt_m35) or (dv20 <= 0 and dv35 <= 0)
    sep_deep = (not m50_gt_m60) or (dv50 <= 0 and dv60 <= 0)

    return {
        "valid": True,
        "b_fan_ok": b_fan_ok,
        "fan_score_f": fan_score,
        "sep_core": sep_core,
        "sep_deep": sep_deep,
        "v20_pos": dv20 > 0,
        "v35_pos": dv35 > 0,
        "v50_pos": dv50 > 0,
        "v60_pos": dv60 > 0,
        "g20_35_pos": m20_gt_m35,
        "g50_60_pos": m50_gt_m60,
    }


def eval_a_price_push(base: SegmentBaseSeries, p: int, s: int) -> Tuple[str, Optional[float], Optional[float]]:
    """Evaluate A pure-price push control at bar p (§4.2): D_push(p) >= 1.0 AND ER_8(p) >= 0.50.

    Returns (state in {'TRUE', 'FALSE', 'UNKNOWN'}, d_push, er_8).
    """
    if p < 8 or base.streak_valid[p] < 69:
        return "UNKNOWN", None, None
    st60_p8 = base.sum_tr60[p - 8]
    if st60_p8 is None or st60_p8 <= 0:
        return "UNKNOWN", None, None
    c = base.c_int
    net_int = s * (c[p] - c[p - 8])
    d_push = (60.0 * float(net_int)) / float(st60_p8)
    path_len = 0
    for j in range(p - 7, p + 1):
        path_len += abs(c[j] - c[j - 1])
    if path_len <= 0:
        return "UNKNOWN", d_push, None
    er_8 = float(net_int) / float(path_len)
    # Exact integer thresholds for mirror & scale determinism:
    # d_push >= 1.0  <=> 60 * net_int >= st60_p8
    # er_8 >= 0.50   <=> 2 * net_int >= path_len
    d_ok = (60 * net_int) >= st60_p8 if A_PUSH_D_MIN == 1.0 else (d_push >= A_PUSH_D_MIN)
    er_ok = (2 * net_int) >= path_len if A_PUSH_ER8_MIN == 0.50 else (er_8 >= A_PUSH_ER8_MIN)
    return ("TRUE" if (d_ok and er_ok) else "FALSE"), d_push, er_8


def eval_l3_l4_background(base: SegmentBaseSeries, i: int, s: int) -> Dict[str, Any]:
    """Compute L3 (MA120/168) and L4 (MA300/600) background stratification metrics (§4.3).
    Strictly zero-slot stratification; never filters candidates; never equates solo MA300 to MA300+600.
    """
    st = base.streak_valid[i]
    st60 = base.sum_tr60[i]
    atr_ok = st60 is not None and st60 > 0

    l3_ready = st >= 169 and atr_ok
    l4_300_ready = st >= 301 and atr_ok
    l4_600_ready = st >= 601 and atr_ok
    l4_pair_ready = l4_300_ready and l4_600_ready

    v120 = compute_v_n(base, i, 120, s) if l3_ready else None
    v168 = compute_v_n(base, i, 168, s) if l3_ready else None
    g120_168 = compute_g_ab(base, i, 120, 168, s) if l3_ready else None
    if l3_ready:
        s120 = base.ma_sums[120][i]
        s168 = base.ma_sums[168][i]
        assert s120 is not None and s168 is not None
        l3_ord = (s * (168 * s120 - 120 * s168)) > 0
        dv120 = s * (base.c_int[i] - base.c_int[i - 120])
        dv168 = s * (base.c_int[i] - base.c_int[i - 168])
        l3_aligned = "ALIGNED" if (l3_ord and (dv120 + dv168) > 0) else "NOT_ALIGNED"
    else:
        l3_aligned = "UNKNOWN"

    v300 = compute_v_n(base, i, 300, s) if l4_300_ready else None
    v600 = compute_v_n(base, i, 600, s) if l4_pair_ready else None
    g300_600 = compute_g_ab(base, i, 300, 600, s) if l4_pair_ready else None
    if l4_pair_ready:
        s300 = base.ma_sums[300][i]
        s600 = base.ma_sums[600][i]
        assert s300 is not None and s600 is not None
        l4_ord = (s * (600 * s300 - 300 * s600)) > 0
        dv300 = s * (base.c_int[i] - base.c_int[i - 300])
        dv600 = s * (base.c_int[i] - base.c_int[i - 600])
        l4_aligned = "ALIGNED" if (l4_ord and (dv300 + dv600) > 0) else "NOT_ALIGNED"
    elif l4_300_ready:
        l4_aligned = "UNKNOWN_MA300_SOLO_NOT_PAIR"
    else:
        l4_aligned = "UNKNOWN"

    if not atr_ok:
        miss_rsn = "ATR60_UNAVAILABLE"
    elif not l3_ready:
        miss_rsn = "INSUFFICIENT_HISTORY_LT_169"
    elif not l4_300_ready:
        miss_rsn = "INSUFFICIENT_HISTORY_LT_301"
    elif not l4_600_ready:
        miss_rsn = "MA300_SOLO_MA600_WARMUP_PENDING"
    else:
        miss_rsn = "NONE"

    return {
        "l3_ma120_168_ready": l3_ready,
        "l3_aligned_with_dir": l3_aligned,
        "l3_v120": v120,
        "l3_v168": v168,
        "l3_g120_168": g120_168,
        "l4_ma300_ready": l4_300_ready,
        "l4_ma600_ready": l4_600_ready,
        "l4_ma300_600_ready": l4_pair_ready,
        "l4_aligned_with_dir": l4_aligned,
        "l4_v300": v300,
        "l4_v600": v600,
        "l4_g300_600": g300_600,
        "l3_l4_missing_reason": miss_rsn,
    }
