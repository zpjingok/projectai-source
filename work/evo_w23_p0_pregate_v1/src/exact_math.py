"""Exact integer price arithmetic, RC2.1 §3.3 positive-domain additive mirror, physical causal prefix slicing,
and exact integer rolling MA10/20/35 + ATR14/60/240 indicators (pure Python 3.9+ stdlib).

Hard architectural boundary:
- `CausalPrefixSlice` physically slices bars[:t0 + 1] at entry so no extractor function ever receives
  or can inspect any bar with index > t0.
- All order-relation comparisons, MA diffs, and sprint rational comparisons use exact integer arithmetic.
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .binding import PRICE_SCALE

SQRT_10_20: float = math.sqrt(10.0 / 20.0)
SQRT_20_20: float = 1.0
SQRT_20_35: float = math.sqrt(20.0 / 35.0)
SQRT_35_20: float = math.sqrt(35.0 / 20.0)


class ExactMathError(ValueError):
    """Raised on invalid price scaling, rounding residual, or invalid causal slice inputs."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def scale_price_exact(val: float, price_scale: int = PRICE_SCALE) -> int:
    """Convert finite positive price to exact integer units and assert zero rounding residual."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ExactMathError("INVALID_PRICE_TYPE", type(val).__name__)
    fv = float(val)
    if not math.isfinite(fv) or fv <= 0.0:
        raise ExactMathError("NON_POSITIVE_OR_NON_FINITE_PRICE", repr(val))
    dec = decimal.Decimal(str(val))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise ExactMathError("NONZERO_ROUNDING_RESIDUAL", f"val={val!r} scale={price_scale}")
    if float(decimal.Decimal(iv) / decimal.Decimal(price_scale)) != fv:
        raise ExactMathError("BINARY64_ROUNDTRIP_MISMATCH", f"val={val!r} iv={iv}")
    return iv


def scale_ohlc_series_exact(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    price_scale: int = PRICE_SCALE,
) -> Tuple[List[int], List[int], List[int], List[int], int]:
    """Scale OHLC arrays to exact ints; returns (O, H, L, C, invalid_count=0) or raises on residual."""
    n = len(closes)
    if not (len(opens) == n and len(highs) == n and len(lows) == n):
        raise ExactMathError("OHLC_LENGTH_MISMATCH", f"n={n}")
    o_int: List[int] = []
    h_int: List[int] = []
    l_int: List[int] = []
    c_int: List[int] = []
    for i in range(n):
        oi = scale_price_exact(opens[i], price_scale)
        hi = scale_price_exact(highs[i], price_scale)
        li = scale_price_exact(lows[i], price_scale)
        ci = scale_price_exact(closes[i], price_scale)
        if hi < li:
            raise ExactMathError("HIGH_LT_LOW", f"idx={i} h={hi} l={li}")
        o_int.append(oi)
        h_int.append(hi)
        l_int.append(li)
        c_int.append(ci)
    return o_int, h_int, l_int, c_int, 0


def additive_mirror_ohlc_int(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    mirror_sum_m: int,
) -> Tuple[List[int], List[int], List[int], List[int], List[bool]]:
    """RC2.1 §3.3 positive-price-domain additive mirror:
    O' = M - O, C' = M - C, H' = M - L, L' = M - H (with M = 2*C_t or M > max(H) so L' > 0).
    Bars leaving the positive price domain (<= 0) are marked invalid (NEVER clamped to 0).
    """
    n = len(c_int)
    m_val = int(mirror_sum_m)
    mo: List[int] = []
    mh: List[int] = []
    ml: List[int] = []
    mc: List[int] = []
    valid: List[bool] = []
    for i in range(n):
        oi = m_val - int(o_int[i])
        ci = m_val - int(c_int[i])
        hi = m_val - int(l_int[i])
        li = m_val - int(h_int[i])
        ok = oi > 0 and ci > 0 and hi > 0 and li > 0 and hi >= li
        mo.append(oi)
        mh.append(hi)
        ml.append(li)
        mc.append(ci)
        valid.append(ok)
    return mo, mh, ml, mc, valid


@dataclass(frozen=True)
class CausalPrefixSlice:
    """Physically truncated OHLC prefix bars[:t0 + 1] (zero access to any bar > t0)."""

    o_int: Tuple[int, ...]
    h_int: Tuple[int, ...]
    l_int: Tuple[int, ...]
    c_int: Tuple[int, ...]
    gap_break: Tuple[bool, ...]
    t0_idx: int

    @property
    def n(self) -> int:
        return len(self.c_int)


def make_causal_prefix_slice(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    gap_break: Optional[Sequence[bool]],
    t0_idx: int,
) -> CausalPrefixSlice:
    """Enforce physical causal barrier: slice bars[:t0_idx + 1] immediately and discard all bars > t0_idx."""
    n_full = len(c_int)
    if t0_idx < 0 or t0_idx >= n_full:
        raise ExactMathError("INVALID_T0_INDEX", f"t0={t0_idx} n={n_full}")
    if not (len(o_int) == n_full and len(h_int) == n_full and len(l_int) == n_full):
        raise ExactMathError("OHLC_LENGTH_MISMATCH", f"n={n_full}")
    end = int(t0_idx) + 1
    gb = tuple(bool(gap_break[i]) for i in range(end)) if gap_break is not None else (False,) * end
    return CausalPrefixSlice(
        o_int=tuple(int(o_int[i]) for i in range(end)),
        h_int=tuple(int(h_int[i]) for i in range(end)),
        l_int=tuple(int(l_int[i]) for i in range(end)),
        c_int=tuple(int(c_int[i]) for i in range(end)),
        gap_break=gb,
        t0_idx=int(t0_idx),
    )


@dataclass(frozen=True)
class ExactCausalIndicators:
    """Exact integer causal rolling MA10/20/35 and TR14/60/240 sums computed strictly on bars[:t0 + 1].

    Exact rational identities (all denominators positive):
    - MA10(i) = s10[i] / (10 * SCALE), MA20(i) = s20[i] / (20 * SCALE), MA35(i) = s35[i] / (35 * SCALE)
    - MA10 - MA20 = g20_raw[i] / (20 * SCALE), where g20_raw = 2 * s10 - s20
    - MA20 - MA35 = h140_raw[i] / (140 * SCALE), where h140_raw = 7 * s20 - 4 * s35
    - dMA10(i) = d10_raw[i] / (10 * SCALE), dMA20(i) = d20_raw[i] / (20 * SCALE), dMA35(i) = d35_raw[i] / (35 * SCALE)
    - aMA_p(i) = (d_p_raw[i] - d_p_raw[i-1]) / (p * SCALE)
    - ATR14(i) = sum_tr14[i] / (14 * SCALE), ATR60(i) = sum_tr60[i] / (60 * SCALE), ATR240(i) = sum_tr240[i] / (240 * SCALE)
    """

    n: int
    run_start_idx: int
    streak_valid: List[int]
    s10: List[Optional[int]]
    s20: List[Optional[int]]
    s35: List[Optional[int]]
    g20_raw: List[Optional[int]]
    h140_raw: List[Optional[int]]
    d10_raw: List[Optional[int]]
    d20_raw: List[Optional[int]]
    d35_raw: List[Optional[int]]
    a10_raw: List[Optional[int]]
    a20_raw: List[Optional[int]]
    a35_raw: List[Optional[int]]
    tr_int: List[Optional[int]]
    sum_tr14: List[Optional[int]]
    sum_tr60: List[Optional[int]]
    sum_tr240: List[Optional[int]]


def compute_exact_causal_indicators(prefix: CausalPrefixSlice) -> ExactCausalIndicators:
    """Compute exact integer indicators strictly on the physically truncated prefix bars[:t0 + 1].

    Only bars in the continuous run ending at t0 are needed for causal rolling state; we still
    start at the continuous run start `run_start_idx` so every rolling sum and left-censoring check
    is 100% exact while remaining O(run_len) fast.
    """
    n = prefix.n
    o_int = prefix.o_int
    h_int = prefix.h_int
    l_int = prefix.l_int
    c_int = prefix.c_int
    gap_break = prefix.gap_break

    # Locate the start of the continuous run containing t0 = n - 1
    run_start = 0
    for idx in range(n - 1, -1, -1):
        ok = o_int[idx] > 0 and h_int[idx] > 0 and l_int[idx] > 0 and c_int[idx] > 0 and h_int[idx] >= l_int[idx]
        if not ok:
            run_start = idx + 1
            break
        if gap_break[idx]:
            run_start = idx
            break

    streak_valid: List[int] = [0] * n
    s10_arr: List[Optional[int]] = [None] * n
    s20_arr: List[Optional[int]] = [None] * n
    s35_arr: List[Optional[int]] = [None] * n
    g20_raw: List[Optional[int]] = [None] * n
    h140_raw: List[Optional[int]] = [None] * n
    d10_raw: List[Optional[int]] = [None] * n
    d20_raw: List[Optional[int]] = [None] * n
    d35_raw: List[Optional[int]] = [None] * n
    a10_raw: List[Optional[int]] = [None] * n
    a20_raw: List[Optional[int]] = [None] * n
    a35_raw: List[Optional[int]] = [None] * n
    tr_int: List[Optional[int]] = [None] * n
    sum_tr14: List[Optional[int]] = [None] * n
    sum_tr60: List[Optional[int]] = [None] * n
    sum_tr240: List[Optional[int]] = [None] * n

    run_c: List[int] = []
    run_tr: List[int] = []
    acc10 = 0
    acc20 = 0
    acc35 = 0
    acc_tr14 = 0
    acc_tr60 = 0
    acc_tr240 = 0

    for i in range(run_start, n):
        ci = c_int[i]
        hi = h_int[i]
        li = l_int[i]

        if run_c:
            prev_c = run_c[-1]
            tr_v = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            tr_int[i] = tr_v
            run_tr.append(tr_v)
            nt = len(run_tr)
            acc_tr14 += tr_v
            if nt > 14:
                acc_tr14 -= run_tr[-15]
            if nt >= 14 and acc_tr14 > 0:
                sum_tr14[i] = acc_tr14

            acc_tr60 += tr_v
            if nt > 60:
                acc_tr60 -= run_tr[-61]
            if nt >= 60 and acc_tr60 > 0:
                sum_tr60[i] = acc_tr60

            acc_tr240 += tr_v
            if nt > 240:
                acc_tr240 -= run_tr[-241]
            if nt >= 240 and acc_tr240 > 0:
                sum_tr240[i] = acc_tr240

        run_c.append(ci)
        k = len(run_c)
        streak_valid[i] = k

        acc10 += ci
        if k > 10:
            acc10 -= run_c[-11]
        acc20 += ci
        if k > 20:
            acc20 -= run_c[-21]
        acc35 += ci
        if k > 35:
            acc35 -= run_c[-36]

        if k >= 10:
            s10_arr[i] = acc10
        if k >= 20:
            s20_arr[i] = acc20
            g20_raw[i] = 2 * acc10 - acc20
        if k >= 35:
            s35_arr[i] = acc35
            h140_raw[i] = 7 * acc20 - 4 * acc35

        if k >= 11:
            d10_i = ci - run_c[-11]
            d10_raw[i] = d10_i
            if k >= 12:
                prev_d10 = run_c[-2] - run_c[-12]
                a10_raw[i] = d10_i - prev_d10

        if k >= 21:
            d20_i = ci - run_c[-21]
            d20_raw[i] = d20_i
            if k >= 22:
                prev_d20 = run_c[-2] - run_c[-22]
                a20_raw[i] = d20_i - prev_d20

        if k >= 36:
            d35_i = ci - run_c[-36]
            d35_raw[i] = d35_i
            if k >= 37:
                prev_d35 = run_c[-2] - run_c[-37]
                a35_raw[i] = d35_i - prev_d35

    return ExactCausalIndicators(
        n=n,
        run_start_idx=run_start,
        streak_valid=streak_valid,
        s10=s10_arr,
        s20=s20_arr,
        s35=s35_arr,
        g20_raw=g20_raw,
        h140_raw=h140_raw,
        d10_raw=d10_raw,
        d20_raw=d20_raw,
        d35_raw=d35_raw,
        a10_raw=a10_raw,
        a20_raw=a20_raw,
        a35_raw=a35_raw,
        tr_int=tr_int,
        sum_tr14=sum_tr14,
        sum_tr60=sum_tr60,
        sum_tr240=sum_tr240,
    )


def rational_lt(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] * b[1] < b[0] * a[1]


def rational_ge(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] * b[1] >= b[0] * a[1]


def linear_quantile(sorted_vals: Sequence[float], q: float) -> float:
    """Deterministic linear-interpolation quantile on pre-sorted finite floats (q in [0, 1])."""
    n = len(sorted_vals)
    if n == 0:
        raise ExactMathError("EMPTY_QUANTILE_INPUT", f"q={q}")
    if n == 1:
        return float(sorted_vals[0])
    pos = float(q) * float(n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - float(lo)
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def quantile_summary(vals: Sequence[float]) -> Dict[str, Any]:
    """Return finite completeness check + p05, p25, p50, p75, p95, median, iqr, and zero_iqr flag."""
    n_total = len(vals)
    nan_count = 0
    inf_count = 0
    finite_vals: List[float] = []
    for v in vals:
        fv = float(v)
        if math.isnan(fv):
            nan_count += 1
        elif math.isinf(fv):
            inf_count += 1
        else:
            finite_vals.append(fv)
    finite_vals.sort()
    if not finite_vals:
        raise ExactMathError("NO_FINITE_VALUES", f"n_total={n_total}")
    p05 = linear_quantile(finite_vals, 0.05)
    p25 = linear_quantile(finite_vals, 0.25)
    p50 = linear_quantile(finite_vals, 0.50)
    p75 = linear_quantile(finite_vals, 0.75)
    p95 = linear_quantile(finite_vals, 0.95)
    iqr = float(p75 - p25)
    return {
        "n": int(n_total),
        "nan_count": int(nan_count),
        "inf_count": int(inf_count),
        "finite_rate": float(len(finite_vals) / float(n_total)) if n_total > 0 else 0.0,
        "p05": float(p05),
        "p25": float(p25),
        "p50": float(p50),
        "p75": float(p75),
        "p95": float(p95),
        "median": float(p50),
        "iqr": float(iqr),
        "is_zero_or_degenerate_iqr": bool(iqr <= 1e-12),
    }


def exact_ceil_quantile_order_stat(sorted_vals: Sequence[float], num: int, den: int) -> Tuple[float, int]:
    """Exact ceil((num / den) * n)-th 1-based order statistic on pre-sorted finite values."""
    n = len(sorted_vals)
    if n <= 0:
        raise ExactMathError("EMPTY_ORDER_STAT", "n=0")
    k_1based = (num * n + den - 1) // den
    k_1based = max(1, min(n, k_1based))
    return float(sorted_vals[k_1based - 1]), int(k_1based)


def std_normal_ppf(p: float) -> float:
    """High-precision pure-stdlib inverse standard normal CDF via bisection on math.erf (<1e-13 error)."""
    if not (0.0 < p < 1.0):
        raise ExactMathError("INVALID_PROBABILITY", repr(p))
    lo, hi = -10.0, 10.0
    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    for _ in range(96):
        mid = 0.5 * (lo + hi)
        cdf = 0.5 * (1.0 + math.erf(mid * inv_sqrt2))
        if cdf < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
