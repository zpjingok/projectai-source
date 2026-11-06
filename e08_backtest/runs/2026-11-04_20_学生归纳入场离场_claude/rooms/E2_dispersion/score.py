"""E2_dispersion — entry scores from MULTI-MA DISPERSION DYNAMICS (numpy + kit only; bars <= t only).

Phenomenon: "扇子收拢、长扇撑住、再张开" — a young MA fan (born out of a tangle) pulls back mostly by the
short MAs bunching up while the long gap holds (time correction), then the short fan re-opens with
positive acceleration at the decision bar.

Quantities (s = +1 long / -1 short, all in units of d["u"]):
  S(t) = s*(MA3 - MA20)/u                        short-fan signed spread
  F(t) = s*(mean(MA5,MA10,MA20) - mean(MA35,MA50,MA60))/u   long gap (short bundle vs long bundle)
  order(t) = Spearman corr of MA ranks (3,5,10,20,35,60) vs ideal trend order, in [-1,1]

Scores:
  refan_accel    = S(t) - 2 S(t-1) + S(t-2)                          (2nd difference of the short spread)
  gap_retention  = [F(j) - F(k)] / [S(k) - S(j) + C0]                (k = peak of S in t-20..t-1,
                                                                      j = trough of S in k..t)
  pullback_story = tanh(Y) + tanh(gap_retention) + tanh(refan_accel / A0),
                   Y = order(t) - min(order over t-39..t)            (fan born out of a tangle)
Free parameters (fixed a priori / from background spread, NOT tuned on outcomes):
  L = 20 (pullback look-back), C0 = 0.5 u (shrink when the short fan barely closed),
  N = 40 (fan-birth look-back), A0 = 0.25 u (~ background IQR/2 of refan_accel).
"""
from __future__ import annotations

import numpy as np

L, C0, N, A0 = 20, 0.5, 40, 0.25
ORDER_P = (3, 5, 10, 20, 35, 60)


def _lag(x, k):
    return np.r_[np.full(k, np.nan), x[:-k]]


def _rollmin(x, w):
    n = len(x)
    out = np.full(n, np.nan)
    if n >= w:
        from numpy.lib.stride_tricks import sliding_window_view
        v = sliding_window_view(x, w)
        ok = ~np.all(np.isnan(v), axis=1)
        mins = np.full(v.shape[0], np.nan)
        with np.errstate(invalid="ignore"):
            mins[ok] = np.nanmin(v[ok], axis=1)
        out[w - 1:] = mins
    return out


def components(d: dict, s: int) -> dict:
    m, u = d["ma"], d["u"]
    S = s * (m[3] - m[20]) / u
    F = s * (np.vstack([m[5], m[10], m[20]]).mean(0) - np.vstack([m[35], m[50], m[60]]).mean(0)) / u
    V = np.vstack([s * m[p] for p in ORDER_P])
    bad = np.isnan(V).any(0)
    rk = V.argsort(0).argsort(0).astype(float)
    ideal = np.arange(len(ORDER_P))[::-1].astype(float)
    rc = rk - rk.mean(0); ic = ideal - ideal.mean()
    order = (rc * ic[:, None]).sum(0) / np.sqrt((rc ** 2).sum(0) * (ic ** 2).sum())
    order[bad] = np.nan
    Y = order - _rollmin(order, N)
    acc = S - 2 * _lag(S, 1) + _lag(S, 2)
    n = d["n"]
    rho = np.full(n, np.nan)
    for t in range(L, n):
        seg = S[t - L:t]
        if np.isnan(seg).any():
            continue
        k = t - L + int(np.argmax(seg))
        tail = S[k:t + 1]
        j = k + int(np.nanargmin(tail))
        rho[t] = (F[j] - F[k]) / (S[k] - S[j] + C0)
    return {"S": S, "F": F, "order": order, "Y": Y, "acc": acc, "rho": rho}


def scores(d: dict, s: int) -> dict:
    c = components(d, s)
    story = np.tanh(c["Y"]) + np.tanh(c["rho"]) + np.tanh(c["acc"] / A0)
    return {"refan_accel": c["acc"], "gap_retention": c["rho"], "pullback_story": story}
