"""X3_path (离场组 / 价格路径视角) — exit scores for a position in direction s (+1 long / -1 short).

Phenomenon: 「冲过头后的第一记反扑」 (overshoot, then the first strike-back bar).
A position has been carried by a stretched, still-steep run; then a bar pulls back hard from its own
favourable extreme. ZPJ's drawn danger-K / MA-exit bars sit HIGH above structure (far from the last
pullback extreme), not at a structure break.

All scores are continuous, signed by s, in units of u (= kit's max(ATR14, 0.5*ATR100)), use bars <= t only,
and do not use an entry price: "floating profit" is replaced by the N-bar favourable extreme.

Scores (higher = more reason to leave):
  stretch  = s*(favourable extreme of last N_PEAK bars - MA10_t) / u_t                         params: N_PEAK=5, MA=10
  strike   = (favourable extreme of last K_STRIKE bars - s*C_t) / u_{t-1}                      params: K_STRIKE=1 (= this bar's own giveback)
  exhaust  = sqrt(max(perch,0) * max(strike,0)),  perch = (favourable extreme of last N_PEAK bars - last pullback extreme)/u_t
             joint: the strike-back happens while price is perched far above structure          params: PIVOT_K=2 (+ shared N_PEAK)

Descriptor (not a score, kept for the teacher's structure-stop lead):
  cushion  = (s*C_t - last confirmed pullback extreme) / u_t   pivot = fractal with PIVOT_K bars each side, confirmed PIVOT_K bars later
  cushion_R= cushion / leg, leg = (N-bar favourable extreme - pullback extreme)/u  -> fraction of the last leg still held
"""
import numpy as np

N_PEAK = 5
MA = 10
K_STRIKE = 1
PIVOT_K = 2


def _roll_max(x, w):
    n = len(x); out = np.full(n, np.nan)
    if n >= w:
        from numpy.lib.stride_tricks import sliding_window_view
        v = sliding_window_view(x, w)
        with np.errstate(invalid="ignore"):
            ok = np.isfinite(v).any(axis=1)
            m = np.where(ok, np.nanmax(np.where(np.isfinite(v), v, -np.inf), axis=1), np.nan)
        out[w - 1:] = m
    return out


def _fav_adv(d, s):
    """favourable / adverse bar extreme in s-signed price space."""
    if s > 0:
        return d["H"].astype(float), d["L"].astype(float)
    return -d["L"].astype(float), -d["H"].astype(float)


def pullback_extreme(d, s, k=PIVOT_K):
    """Latest confirmed pullback extreme (long: swing low; short: swing high), s-signed. Causal:
    pivot at j is known at bar j+k."""
    _, adv = _fav_adv(d, s)
    n = len(adv); P = np.full(n, np.nan); last = np.nan
    for t in range(n):
        j = t - k
        if j - k >= 0:
            seg = adv[j - k:j + k + 1]
            if np.isfinite(seg).all() and adv[j] == seg.min():
                last = adv[j]
        P[t] = last
    return P


def scores(d, s):
    C, u = d["C"].astype(float), d["u"].astype(float)
    sC = s * C
    fav, _ = _fav_adv(d, s)
    u_prev = np.r_[np.nan, u[:-1]]
    with np.errstate(invalid="ignore", divide="ignore"):
        stretch = (_roll_max(fav, N_PEAK) - s * d["ma"][MA]) / u
        strike = (_roll_max(fav, K_STRIKE) - sC) / u_prev
        perch = (_roll_max(fav, N_PEAK) - pullback_extreme(d, s)) / u
        exhaust = np.sqrt(np.fmax(perch, 0) * np.fmax(strike, 0))
        exhaust[np.isnan(perch) | np.isnan(strike)] = np.nan
    return {"stretch": stretch, "strike": strike, "exhaust": exhaust}


def descriptors(d, s, n_leg=20):
    C, u = d["C"].astype(float), d["u"].astype(float)
    fav, _ = _fav_adv(d, s)
    P = pullback_extreme(d, s)
    with np.errstate(invalid="ignore", divide="ignore"):
        cushion = (s * C - P) / u
        leg = (_roll_max(fav, n_leg) - P) / u
        cushion_R = cushion / np.where(leg > 0, leg, np.nan)
        ext20 = s * (C - d["ma"][20]) / u
    return {"cushion": cushion, "leg": leg, "cushion_R": cushion_R, "ext20_close": ext20}
