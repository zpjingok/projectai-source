"""E4_path entry scores — phenomenon: "磨平的回调 + 噪声尺度的突破" (drift-dead pullback, then a noise-scale release).

All scores at bar t use bars <= t only. Direction s = +1 long / -1 short. numpy + kit only.

Shared anchor (per bar t):
  hi = trend-side extreme (H for long, -L for short); c = s*C
  p  = argmax hi over the last W bars before t  ([t-W, t-1])  -> the pullback starts at the swing extreme p
Quantities:
  sigma_pb = max(mean true range over the pullback bars [min(p+1, t-K), t-1], F*u[t-1])   (>= K bars; excludes t)
  thrust   = c[t] - c[t-1]                                                  (signed close-to-close move)
  drift_t  = (c[t-1] - c[b]) / (sd(dc) * sqrt(N)),  b = min(p, t-1-K), dc = closes' diffs on [b, t-1], N = len(dc)

Scores:
  E4_release_z   = thrust / sigma_pb                      "第一根顺势 K 有回调自身噪声的几倍"
  E4_drift_dead  = -|drift_t|                             "回调没有方向：时间换空间，横着磨"
  E4_grind_break = E4_release_z - BETA * |drift_t|         two parts of one phenomenon, same sd-units

Params (fixed, see REPORT.md): W=20 (MA20 horizon, not tuned), K=5 (min bars for a noise / drift estimate; picked over K=3 on odd ids),
BETA=0.5 (half weight on the drift part; chosen from {0.5, 1} on odd ids only),
F=0.25 (noise floor; added after flat limit-locked bars gave release_z ~1000; sd in drift_t is floored the same way).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import kit  # noqa: E402,F401

W = 20
K = 5
BETA = 0.5
F = 0.25   # noise floor, in u[t-1]: sigma_pb and sd are floored at F*u[t-1] (hygiene vs flat / limit-locked bars)


def _core(d: dict, s: int, W: int = W, K: int = K, F: float = F):
    n = d["n"]
    H, L, C = d["H"], d["L"], d["C"]
    hi = H if s > 0 else -L
    c = s * C
    pc = np.r_[C[0], C[:-1]]
    tr = np.fmax(H - L, np.fmax(np.abs(H - pc), np.abs(L - pc)))
    t = np.arange(n)
    ok = t >= W + K + 1
    p = np.full(n, -1)
    if n > W:
        win = sliding_window_view(hi[:-1], W)            # row r covers hi[r : r+W] -> decision bar t = r+W
        p[W:] = np.arange(n - W) + np.argmax(win, axis=1)
    p = np.where(ok, p, 0)
    # sigma_pb: mean TR on [a, t-1], a = min(p+1, t-K)
    cs_tr = np.r_[0.0, np.cumsum(tr)]
    a = np.minimum(p + 1, t - K)
    a = np.clip(a, 0, None)
    cnt = np.maximum(t - a, 1)
    sigma = (cs_tr[t] - cs_tr[a]) / cnt
    u_prev = np.r_[np.nan, d["u"][:-1]]
    sigma = np.fmax(sigma, F * u_prev)                    # NaN u_prev -> keeps sigma
    thrust = c - np.r_[np.nan, c[:-1]]
    # drift t on closes [b, t-1], b = min(p, t-1-K)
    b = np.clip(np.minimum(p, t - 1 - K), 0, None)
    dc = np.r_[0.0, np.diff(c)]                           # dc[k] = c[k]-c[k-1]
    cs1 = np.r_[0.0, np.cumsum(dc)]
    cs2 = np.r_[0.0, np.cumsum(dc * dc)]
    tm1 = np.clip(t - 1, 0, None)
    N = np.maximum(tm1 - b, 1)
    s1 = cs1[tm1 + 1] - cs1[b + 1]                         # sum dc[b+1 .. t-1] = c[t-1]-c[b]
    s2 = cs2[tm1 + 1] - cs2[b + 1]
    var = np.maximum(s2 / N - (s1 / N) ** 2, 0.0)
    sd = np.fmax(np.sqrt(var), F * u_prev)
    with np.errstate(invalid="ignore", divide="ignore"):
        release = np.where(sigma > 0, thrust / sigma, np.nan)
        drift = np.where(sd > 0, s1 / (sd * np.sqrt(N)), np.nan)
    release[~ok] = np.nan
    drift[~ok] = np.nan
    return release, drift


def scores(d: dict, s: int) -> dict:
    release, drift = _core(d, s)
    return {
        "E4_release_z": release,
        "E4_drift_dead": -np.abs(drift),
        "E4_grind_break": release - BETA * np.abs(drift),
    }


def scores_param(d: dict, s: int, W: int, K: int, beta: float, F: float = F) -> dict:
    """Same as scores() with explicit params (used only by recognition.py to log the tried combos)."""
    release, drift = _core(d, s, W, K, F)
    return {"E4_release_z": release, "E4_drift_dead": -np.abs(drift),
            "E4_grind_break": release - beta * np.abs(drift)}
