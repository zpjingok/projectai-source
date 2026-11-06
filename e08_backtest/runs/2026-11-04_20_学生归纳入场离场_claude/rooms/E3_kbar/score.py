"""E3_kbar entry scores — "均线吻底的回调小平台被突破" (MA20-kissed pullback platform breakout).

scores(d, s) -> {name: np.ndarray (len d["n"])}. numpy + kit only. Value at t uses bars <= t only.
Work in s-space (direction s = +1 long / -1 short; for shorts prices are mirrored so 'up' = trend side).

Shared geometry at bar t (W = 15):
    j        = bar of the highest high (trend-side extreme) in h[t-W .. t-1]  -> the last swing extreme
    platform = bars j+1 .. t-1 (the pullback / small platform after that extreme; may be empty)
    top      = max high of the platform (if empty: high of t-1, i.e. a straight continuation bar)
    deepest  = bar k in [j, t] where (low - MA20)/u is smallest (the pullback's deepest point vs MA20)
    base     = (low_k - MA20_k) / u_t   (0 = the pullback bottom sat exactly on MA20; >0 floated above; <0 pierced)
    rej      = (close_k - low_k) / (high_k - low_k)  (close location of that deepest bar: 1 = closed at its top)

Scores (higher = more like the bar ZPJ draws):
    plat_break            = (C_t - top) / u_t
                            how far the bar closes beyond the pullback platform's high (平台突破幅度)
    ma20_kiss             = exp(-(base / TAU)^2) * rej
                            did the pullback bottom land on MA20 and get pushed back (K<->MA 阻尼)
    kissed_platform_break = sigmoid(plat_break / B) * ma20_kiss
                            joint: a platform breakout whose base was a damped kiss of MA20;
                            a big K far from MA20 (冲顶大K) gets ma20_kiss ~ 0 even if plat_break is large.
Parameters: W = 15 bars, TAU = 1.0 u, B = 0.25 u (3 total). See REPORT.md for how they were set.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import kit  # noqa: E402,F401  (teacher contract: depend only on numpy + kit)

W = 15
TAU = 1.0
B = 0.25


def _geometry(d: dict, s: int):
    n = d["n"]
    c = s * d["C"]
    h = d["H"] if s > 0 else -d["L"]
    l = d["L"] if s > 0 else -d["H"]
    m20 = s * d["ma"][20]
    u = d["u"]
    plat = np.full(n, np.nan); base = np.full(n, np.nan); rej = np.full(n, np.nan)
    for t in range(W, n):
        seg = h[t - W:t]
        j = t - W + int(np.argmax(seg))
        top = np.max(h[j + 1:t]) if t - 1 - j >= 1 else h[t - 1]
        plat[t] = (c[t] - top) / u[t]
        dd = l[j:t + 1] - m20[j:t + 1]
        if np.isnan(dd).all():
            continue
        k = int(np.nanargmin(dd))
        base[t] = dd[k] / u[t]
        kk = j + k
        r = h[kk] - l[kk]
        rej[t] = (c[kk] - l[kk]) / r if r > 0 else 0.5
    return plat, base, rej


def scores(d: dict, s: int) -> dict:
    plat, base, rej = _geometry(d, s)
    kiss = np.exp(-(base / TAU) ** 2) * rej
    joint = kiss / (1.0 + np.exp(-plat / B))
    return {"plat_break": plat, "ma20_kiss": kiss, "kissed_platform_break": joint}


def components(d: dict, s: int) -> dict:
    """Diagnostics only (not scores): raw base / rej."""
    plat, base, rej = _geometry(d, s)
    return {"base": base, "rej": rej, "plat": plat}
