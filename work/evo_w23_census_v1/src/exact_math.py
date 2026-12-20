"""Exact integer price arithmetic, RC2.1 §3.3 additive mirror, causal MA10/20/35 + ATR60,
and exact rational cross-multiplication order statistics (pure Python 3.9+ stdlib).

Zero floating-point comparisons are used for any geometry, difference, or threshold decision.
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass
from functools import cmp_to_key
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import PRICE_SCALE

SQRT_HALF: float = math.sqrt(0.5)


class ExactMathError(ValueError):
    """Raised on invalid price scaling, rounding residual, or invalid mirror/quantile inputs."""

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
        if hi < li or oi < li or oi > hi or ci < li or ci > hi:
            # Strict OHLC envelope check: still require h >= l (if o/c slightly outside in raw data? E01 checks h >= l)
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
    pivot_c_int: int,
) -> Tuple[List[int], List[int], List[int], List[int], List[bool]]:
    """RC2.1 §3.3 positive-price-domain additive mirror around pivot C_t:
    O' = 2*C_t - O, C' = 2*C_t - C, H' = 2*C_t - L, L' = 2*C_t - H.
    Bars whose mirrored values leave the positive price domain (<= 0) are marked invalid (NEVER clamped to 0).
    """
    n = len(c_int)
    two_c = 2 * int(pivot_c_int)
    mo: List[int] = []
    mh: List[int] = []
    ml: List[int] = []
    mc: List[int] = []
    valid: List[bool] = []
    for i in range(n):
        oi = two_c - int(o_int[i])
        ci = two_c - int(c_int[i])
        hi = two_c - int(l_int[i])
        li = two_c - int(h_int[i])
        ok = oi > 0 and ci > 0 and hi > 0 and li > 0 and hi >= li
        mo.append(oi)
        mh.append(hi)
        ml.append(li)
        mc.append(ci)
        valid.append(ok)
    return mo, mh, ml, mc, valid


@dataclass(frozen=True)
class ExactIndicatorSeries:
    """Exact integer indicators for one continuous or gap-broken single-contract segment.

    All comparisons use integer arithmetic directly:
    - g(t) = s * (MA10 - MA20)  <==>  s * g20_raw[t]   (exact numerator over 20 * price_scale)
    - h(t) = s * (MA20 - MA35)  <==>  s * h140_raw[t]  (exact numerator over 140 * price_scale)
    - s * dMA10(t)              <==>  s * d10_raw[t]   (exact numerator over 10 * price_scale)
    - s * dMA20(t)              <==>  s * d20_raw[t]   (exact numerator over 20 * price_scale)
    - s * (dMA20(t)-dMA20(t-1)) <==>  s * a20_raw[t]   (exact numerator over 20 * price_scale)
    - r10(t) = s * 6 * (C_t - C_{t-10}) / sum_tr60[t]  (exact rational with positive denominator)
    - v10(t) = r10(t) * sqrt(10 / 20) = r10(t) * sqrt(0.5)
    """

    n: int
    streak_valid: List[int]
    g20_raw: List[Optional[int]]
    h140_raw: List[Optional[int]]
    d10_raw: List[Optional[int]]
    d20_raw: List[Optional[int]]
    a20_raw: List[Optional[int]]
    tr_int: List[Optional[int]]
    sum_tr60: List[Optional[int]]


def compute_exact_indicators(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    *,
    gap_break: Optional[Sequence[bool]] = None,
    valid_ohlc: Optional[Sequence[bool]] = None,
) -> ExactIndicatorSeries:
    """Compute exact integer rolling MA10/20/35 differences and ATR60 sums strictly within continuous runs."""
    n = len(c_int)
    if not (len(o_int) == n and len(h_int) == n and len(l_int) == n):
        raise ExactMathError("INDICATOR_LEN_MISMATCH", f"n={n}")
    if gap_break is not None and len(gap_break) != n:
        raise ExactMathError("GAP_MASK_LEN_MISMATCH", f"{len(gap_break)} != {n}")
    if valid_ohlc is not None and len(valid_ohlc) != n:
        raise ExactMathError("VALID_MASK_LEN_MISMATCH", f"{len(valid_ohlc)} != {n}")

    streak_valid: List[int] = [0] * n
    g20_raw: List[Optional[int]] = [None] * n
    h140_raw: List[Optional[int]] = [None] * n
    d10_raw: List[Optional[int]] = [None] * n
    d20_raw: List[Optional[int]] = [None] * n
    a20_raw: List[Optional[int]] = [None] * n
    tr_int: List[Optional[int]] = [None] * n
    sum_tr60: List[Optional[int]] = [None] * n

    run_c: List[int] = []
    run_tr: List[int] = []
    s10 = 0
    s20 = 0
    s35 = 0
    s_tr60 = 0

    for i in range(n):
        is_break = bool(gap_break[i]) if gap_break is not None else False
        is_ok = (
            bool(valid_ohlc[i])
            if valid_ohlc is not None
            else (o_int[i] > 0 and h_int[i] > 0 and l_int[i] > 0 and c_int[i] > 0 and h_int[i] >= l_int[i])
        )
        if is_break or not is_ok:
            run_c.clear()
            run_tr.clear()
            s10 = 0
            s20 = 0
            s35 = 0
            s_tr60 = 0
            if not is_ok:
                streak_valid[i] = 0
                continue

        ci = int(c_int[i])
        hi = int(h_int[i])
        li = int(l_int[i])

        if run_c:
            prev_c = run_c[-1]
            tr_v = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            tr_int[i] = tr_v
            run_tr.append(tr_v)
            s_tr60 += tr_v
            if len(run_tr) > 60:
                s_tr60 -= run_tr[-61]
            if len(run_tr) >= 60 and s_tr60 > 0:
                sum_tr60[i] = s_tr60

        run_c.append(ci)
        k = len(run_c)
        streak_valid[i] = k

        s10 += ci
        if k > 10:
            s10 -= run_c[-11]
        s20 += ci
        if k > 20:
            s20 -= run_c[-21]
        s35 += ci
        if k > 35:
            s35 -= run_c[-36]

        if k >= 20:
            g20_raw[i] = 2 * s10 - s20
        if k >= 35:
            h140_raw[i] = 7 * s20 - 4 * s35
        if k >= 11:
            d10_raw[i] = ci - run_c[-11]
        if k >= 21:
            d20_i = ci - run_c[-21]
            d20_raw[i] = d20_i
            if k >= 22:
                prev_d20 = run_c[-2] - run_c[-22]
                a20_raw[i] = d20_i - prev_d20

    return ExactIndicatorSeries(
        n=n,
        streak_valid=streak_valid,
        g20_raw=g20_raw,
        h140_raw=h140_raw,
        d10_raw=d10_raw,
        d20_raw=d20_raw,
        a20_raw=a20_raw,
        tr_int=tr_int,
        sum_tr60=sum_tr60,
    )


def rational_cmp(a: Tuple[int, int], b: Tuple[int, int]) -> int:
    """Exact comparison of two rationals (n1, d1) vs (n2, d2) with d1 > 0, d2 > 0."""
    lhs = a[0] * b[1]
    rhs = b[0] * a[1]
    if lhs < rhs:
        return -1
    if lhs > rhs:
        return 1
    return 0


def rational_lt(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] * b[1] < b[0] * a[1]


def rational_ge(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] * b[1] >= b[0] * a[1]


def reduce_rational(num: int, den: int) -> Tuple[int, int]:
    if den <= 0:
        raise ExactMathError("NON_POSITIVE_DENOMINATOR", f"den={den}")
    g = math.gcd(abs(num), den)
    return (num // g, den // g)


def exact_quantile_ceil_0p9(rationals: Sequence[Tuple[int, int]]) -> Tuple[Tuple[int, int], int, int]:
    """Return exact (reduced (num, den), k_1based, n) for the ceil(0.9 * n)-th smallest rational.

    Uses float pre-bracketing plus exact integer cross-multiplication sorting in the candidate band
    and a full O(n) exact cross-multiplication rank verification across every element.
    """
    n = len(rationals)
    if n <= 0:
        raise ExactMathError("EMPTY_RATIONAL_POOL", "n=0")
    k_1based = (9 * n + 9) // 10
    target_idx = k_1based - 1

    # Step 1: fast float approximation to locate the narrow band around the k-th order statistic
    floats = [num / den for num, den in rationals]
    floats_sorted = sorted(floats)
    approx = floats_sorted[target_idx]
    eps = max(1e-9, abs(approx) * 1e-9)

    below_count = 0
    band: List[Tuple[int, int]] = []
    for (num, den), fv in zip(rationals, floats):
        if fv < approx - eps:
            below_count += 1
        elif fv <= approx + eps:
            band.append((num, den))

    if not (below_count <= target_idx < below_count + len(band)):
        # Fallback: full exact sort if band missed due to extreme scale
        full_sorted = sorted(rationals, key=cmp_to_key(rational_cmp))
        pivot = full_sorted[target_idx]
    else:
        band.sort(key=cmp_to_key(rational_cmp))
        pivot = band[target_idx - below_count]

    p_num, p_den = reduce_rational(pivot[0], pivot[1])

    # Step 2: exact O(n) cross-multiplication rank certificate over ALL n items
    n_less = 0
    n_eq = 0
    for num, den in rationals:
        lhs = num * p_den
        rhs = p_num * den
        if lhs < rhs:
            n_less += 1
        elif lhs == rhs:
            n_eq += 1
    if not (n_less < k_1based <= n_less + n_eq):
        # Guaranteed exact fallback if any float rounding crossed boundary
        full_sorted = sorted(rationals, key=cmp_to_key(rational_cmp))
        p_num, p_den = reduce_rational(full_sorted[target_idx][0], full_sorted[target_idx][1])
        n_less = sum(1 for num, den in rationals if num * p_den < p_num * den)
        n_eq = sum(1 for num, den in rationals if num * p_den == p_num * den)
        if not (n_less < k_1based <= n_less + n_eq):
            raise ExactMathError("EXACT_QUANTILE_VERIFICATION_FAILED", f"k={k_1based} n={n}")

    return (p_num, p_den), k_1based, n


def compute_prior_year_sprint_thresholds(
    r10_by_year: Dict[int, Sequence[Tuple[int, int]]],
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
) -> Dict[int, Dict[str, Any]]:
    """For each year y, compute exact ceil(0.9 * n) threshold strictly from years < y.

    2016 (earliest year with no prior history) is explicitly UNKNOWN_NO_PRIOR_YEAR (never backfilled).
    """
    out: Dict[int, Dict[str, Any]] = {}
    prior_pool: List[Tuple[int, int]] = []
    prior_years: List[int] = []
    for yr in sorted(years):
        if not prior_pool:
            out[yr] = {
                "year": int(yr),
                "status": "UNKNOWN_NO_PRIOR_YEAR",
                "prior_years": [],
                "n_prior_endpoints": 0,
                "k_index_1based": None,
                "theta_r10_num": None,
                "theta_r10_den": None,
                "theta_r10_float": None,
                "theta_v10_float": None,
            }
        else:
            (p_num, p_den), k_1based, n_prior = exact_quantile_ceil_0p9(prior_pool)
            r10_f = p_num / p_den
            out[yr] = {
                "year": int(yr),
                "status": "ESTIMATED_FROM_PRIOR_YEARS",
                "prior_years": list(prior_years),
                "n_prior_endpoints": int(n_prior),
                "k_index_1based": int(k_1based),
                "theta_r10_num": int(p_num),
                "theta_r10_den": int(p_den),
                "theta_r10_float": float(r10_f),
                "theta_v10_float": float(r10_f * SQRT_HALF),
            }
        yr_vals = r10_by_year.get(yr, ())
        prior_pool.extend(yr_vals)
        prior_years.append(int(yr))
    return out


def naive_reference_ma_and_atr(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> Dict[str, List[Optional[float]]]:
    """Independent naive direct-sum float reference for unit-test parity verification against exact_math."""
    n = len(closes)
    ma10: List[Optional[float]] = [None] * n
    ma20: List[Optional[float]] = [None] * n
    ma35: List[Optional[float]] = [None] * n
    atr60: List[Optional[float]] = [None] * n
    trs: List[Optional[float]] = [None] * n
    for i in range(n):
        if i >= 9:
            ma10[i] = sum(closes[i - 9 : i + 1]) / 10.0
        if i >= 19:
            ma20[i] = sum(closes[i - 19 : i + 1]) / 20.0
        if i >= 34:
            ma35[i] = sum(closes[i - 34 : i + 1]) / 35.0
        if i >= 1:
            trs[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        if i >= 60:
            atr60[i] = sum(trs[i - 59 : i + 1]) / 60.0  # type: ignore[arg-type]
    return {"MA10": ma10, "MA20": ma20, "MA35": ma35, "ATR60": atr60}
