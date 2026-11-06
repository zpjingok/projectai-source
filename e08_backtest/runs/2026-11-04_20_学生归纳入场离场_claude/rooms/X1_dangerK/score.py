"""Room X1 (exit group, danger-K view) -- phenomenon: 冲刺失速反扑 (momentum snap at stretch).

A position in direction s (+1 long / -1 short) has been pushed hard with the trend; the fast MA is still steep and
price is stretched far from MA20 relative to its *own* recent history; then bar t's velocity flips against the
position. Higher score = more reason for the s-position to leave at the close of bar t.

All quantities are signed by s and measured in d["u"] (= max(ATR14, 0.5*ATR100)). Bars <= t only. numpy + kit only.

Scores (free parameters, fixed a priori, not grid-searched):
  snap        = s*(C[t-1]-C[t-1-K]) / (K*u[t])  -  s*(C[t]-C[t-1]) / u[t]                       K = 5
                (mean with-trend velocity of the K bars before t  minus  bar t's own velocity;
                 the first term is exactly s*dMA5[t-1]/u, so this is "K velocity vs. still-steep MA5")
  stretch_pct = percentile of X[t] within X[t-W..t-1],  X = (best favourable extreme of last P bars - s*MA20[t]) / u[t]
                                                                                               P = 3, W = 120
  danger      = snap * stretch_pct     (no extra parameter: the same snap counts fully at the extreme of the trend's
                own stretch distribution and is discounted toward 0 inside the normal breathing band)
"""
import numpy as np

K_VEL = 5      # velocity horizon = ZPJ's MA5 fast line (dMA5 = 5-bar mean close velocity)
P_PROBE = 3    # probe combo length (key-reversal / 1-3 bar climax combos)
W_HIST = 120   # own-history window for the stretch distribution (~ the MA120 horizon on ZPJ's chart)


def lag(x, k):
    x = np.asarray(x, float)
    if k <= 0:
        return x.copy()
    out = np.full(len(x), np.nan)
    if len(x) > k:
        out[k:] = x[:-k]
    return out


def rmax(x, w):
    """Trailing max over x[t-w+1..t], NaN-ignoring; NaN if the window is all NaN or t < w-1."""
    x = np.asarray(x, float)
    n = len(x)
    out = np.full(n, np.nan)
    if n < w:
        return out
    v = np.lib.stride_tricks.sliding_window_view(np.where(np.isnan(x), -np.inf, x), w).max(axis=1)
    v[np.isneginf(v)] = np.nan
    out[w - 1:] = v
    return out


def rmin(x, w):
    return -rmax(-np.asarray(x, float), w)


def rank_in_past(x, W):
    """Fraction of x[t-W..t-1] below x[t] (ties count 1/2), NaNs ignored; NaN if < W/2 valid past values."""
    x = np.asarray(x, float)
    n = len(x)
    out = np.full(n, np.nan)
    if n <= W:
        return out
    win = np.lib.stride_tricks.sliding_window_view(x, W)[:-1]   # row j = x[j..j+W-1] = past of t = j+W
    cur = x[W:]
    with np.errstate(invalid="ignore", divide="ignore"):
        valid = (~np.isnan(win)).sum(1)
        below = (win < cur[:, None]).sum(1) + 0.5 * (win == cur[:, None]).sum(1)
        r = below / valid
    r[(valid < W // 2) | np.isnan(cur)] = np.nan
    out[W:] = r
    return out


def components(d, s):
    """Intermediate series (for diagnostics)."""
    C, u, m20 = d["C"], d["u"], d["ma"][20]
    fav = s * (d["H"] if s > 0 else d["L"])
    with np.errstate(invalid="ignore", divide="ignore"):
        v_prior = s * (lag(C, 1) - lag(C, 1 + K_VEL)) / (K_VEL * u)
        v_now = s * (C - lag(C, 1)) / u
        X = (rmax(fav, P_PROBE) - s * m20) / u
    return {"v_prior": v_prior, "v_now": v_now, "X": X}


def scores(d, s):
    c = components(d, s)
    snap = c["v_prior"] - c["v_now"]
    pct = rank_in_past(c["X"], W_HIST)
    return {"snap": snap, "stretch_pct": pct, "danger": snap * pct}
