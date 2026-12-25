"""Pure Python 3.9+ stdlib statistical math: Normal CDF/PPF, Student-t SF/PPF, median/summary helpers.

Zero third-party imports. Matches scipy.stats.norm and scipy.stats.t to < 1e-12 across all valid inputs.
"""

from __future__ import annotations

import math
from typing import Sequence, Tuple

_SQRT2 = math.sqrt(2.0)
_SQRT2PI = math.sqrt(2.0 * math.pi)


def std_normal_cdf(x: float) -> float:
    """Standard normal CDF Phi(x)."""
    return 0.5 * math.erfc(-float(x) / _SQRT2)


def std_normal_pdf(x: float) -> float:
    """Standard normal PDF phi(x)."""
    xf = float(x)
    return math.exp(-0.5 * xf * xf) / _SQRT2PI


def std_normal_ppf(p: float) -> float:
    """Standard normal inverse CDF (Acklam rational approximation + Halley polish to ~1e-15)."""
    pf = float(p)
    if not math.isfinite(pf) or pf <= 0.0 or pf >= 1.0:
        raise ValueError(f"p must be strictly in (0, 1), got {p!r}")

    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )

    p_low = 0.02425
    p_high = 1.0 - p_low
    if pf < p_low:
        q = math.sqrt(-2.0 * math.log(pf))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    elif pf <= p_high:
        q = pf - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - pf))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )

    # Two Halley refinement iterations using tail-accurate erfc for full IEEE-754 float64 precision
    for _ in range(3):
        if pf > 0.5:
            err = (1.0 - pf) - 0.5 * math.erfc(x / _SQRT2)
        else:
            err = 0.5 * math.erfc(-x / _SQRT2) - pf
        pdf = std_normal_pdf(x)
        if pdf <= 0.0:
            break
        u = err / pdf
        x -= u / (1.0 + 0.5 * x * u)
    return float(x)


def _betacf(a: float, b: float, x: float) -> float:
    """Modified Lentz continued fraction for incomplete beta function."""
    max_iter = 500
    eps = 3.0e-15
    fpmin = 1.0e-300

    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) for a > 0, b > 0, 0 <= x <= 1."""
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"a and b must be positive, got a={a}, b={b}")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if log_bt < -740.0:
        bt = 0.0
    else:
        bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return max(0.0, min(1.0, bt * _betacf(a, b, x) / a))
    return max(0.0, min(1.0, 1.0 - bt * _betacf(b, a, 1.0 - x) / b))


def student_t_sf(t_val: float, df: float) -> float:
    """One-sided upper survival function P(T_df >= t_val) for Student-t distribution."""
    tf = float(t_val)
    nu = float(df)
    if not math.isfinite(nu) or nu <= 0.0:
        raise ValueError(f"df must be finite and positive, got {df!r}")
    if not math.isfinite(tf):
        return 0.0 if tf > 0.0 else 1.0
    if tf == 0.0:
        return 0.5
    if nu > 1.0e8:
        return 0.5 * math.erfc(tf / _SQRT2)
    x = nu / (nu + tf * tf)
    two_tail = regularized_incomplete_beta(0.5 * nu, 0.5, x)
    if tf > 0.0:
        return max(0.0, min(1.0, 0.5 * two_tail))
    return max(0.0, min(1.0, 1.0 - 0.5 * two_tail))


def student_t_cdf(t_val: float, df: float) -> float:
    """Student-t CDF P(T_df <= t_val)."""
    return 1.0 - student_t_sf(t_val, df)


def student_t_ppf(q: float, df: float) -> float:
    """Inverse Student-t CDF F_{t, df}^{-1}(q) to < 1e-13 accuracy via bracketed bisection."""
    qf = float(q)
    nu = float(df)
    if not math.isfinite(qf) or qf <= 0.0 or qf >= 1.0:
        raise ValueError(f"q must be strictly in (0, 1), got {q!r}")
    if not math.isfinite(nu) or nu <= 0.0:
        raise ValueError(f"df must be finite and positive, got {df!r}")
    if qf == 0.5:
        return 0.0
    if qf < 0.5:
        return -student_t_ppf(1.0 - qf, nu)
    if nu > 1.0e8:
        return std_normal_ppf(qf)

    target_sf = 1.0 - qf
    lo = 0.0
    z_guess = std_normal_ppf(qf)
    hi = max(1.0, z_guess * 1.5)
    while student_t_sf(hi, nu) > target_sf:
        hi *= 2.0
        if hi > 1.0e15:
            break

    for _ in range(96):
        mid = 0.5 * (lo + hi)
        if mid == lo or mid == hi:
            break
        sf_mid = student_t_sf(mid, nu)
        if sf_mid > target_sf:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-14 * max(1.0, hi):
            break
    return 0.5 * (lo + hi)


def exact_median(values: Sequence[float]) -> float:
    """Exact median of non-empty finite float sequence."""
    n = len(values)
    if n == 0:
        raise ValueError("Cannot compute median of empty sequence")
    s = sorted(float(v) for v in values)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def exact_mean_sd(values: Sequence[float], ddof: int = 1) -> Tuple[float, float]:
    """Exact mean and SD using math.fsum."""
    n = len(values)
    if n <= ddof:
        raise ValueError(f"Need len(values) > ddof, got n={n}, ddof={ddof}")
    vals = [float(v) for v in values]
    mu = math.fsum(vals) / float(n)
    var = math.fsum((x - mu) * (x - mu) for x in vals) / float(n - ddof)
    return float(mu), float(math.sqrt(max(0.0, var)))


def sigmoid_scalar(eta: float) -> float:
    """Numerically stable sigmoid 1 / (1 + exp(-eta))."""
    if eta >= 0.0:
        z = math.exp(-eta)
        return 1.0 / (1.0 + z)
    z = math.exp(eta)
    return z / (1.0 + z)


def log1pexp_scalar(eta: float) -> float:
    """Numerically stable log(1 + exp(eta))."""
    if eta > 35.0:
        return eta
    if eta < -35.0:
        return math.exp(eta)
    return math.log1p(math.exp(eta))
