"""E1_kinematics -- entry scores (run 20, entry group, kinematics view).

Phenomenon: "回调盖板被掀开" -- in a trend pullback the fast MAs bend against the trend; the deeper the pullback
(the slower the MA its counter-trend extreme pierced), the slower the MA that bends and acts as a lid.
The entry K is the bar after which that lid MA is (by flat-price projection) turning back with the trend.

Kinematic objects (all in u = kit unit, per bar; s = +1 long / -1 short):
  v_p[t]      = s * (MA_p[t] - MA_p[t-1]) / u[t]                     MA velocity
  vhat_p[t]   = s * (C[t] - C[t-(p-h)]) / (p * u[t])                 velocity MA_p will have h bars later IF price just
                                                                     stays at C[t]. Exact SMA arithmetic: the closes
                                                                     that will drop out are already printed, so this
                                                                     uses only bars <= t.
Scores (continuous, bars <= t only):
  lid_lift   盖板掀开度  in (-1, 1)
  sync_turn  同步拐头强度 in [-4, 4]
  lid_kick   影响力K掀盖量 = lid_lift[t] - lid_lift[t-1]  in (-2, 2)

Free parameters (fixed a priori, not grid-searched; see REPORT.md):
  L = 20   pullback lookback (bars) for the trend-side swing extreme
  H = 2    projection horizon (bars) -- "the eye sees the turn within ~2 bars"
  EPS = 0.05  u/bar floor so a lid that barely bent does not divide by ~0
  BASE3 = 0.1  base weight on MA3 so a pullback that pierced nothing still has a (fast) lid
  C_SYNC = 0.05 u/bar  tanh scale of velocity in sync_turn;  K_SYNC = 3 bars lookback for the prior velocity
Only numpy + kit.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import kit  # noqa: E402,F401

L = 20
H = 2
EPS = 0.05
BASE3 = 0.1
C_SYNC = 0.05
K_SYNC = 3
LADDER = (3, 5, 10, 20, 35, 60)   # lid p is paired with the next slower MA q it protects
SYNC_MAS = (3, 5, 10, 20)


def _lag(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 0:
        return x.copy()
    if k >= len(x):
        return np.full(len(x), np.nan)
    return np.r_[np.full(k, np.nan), x[:-k]]


def _vel(d, s, p):
    m = d["ma"][p]
    return s * (m - _lag(m, 1)) / d["u"]


def _vhat(d, s, p):
    C = d["C"]
    return s * (C - _lag(C, p - H)) / (p * d["u"])


def lid_lift(d: dict, s: int) -> np.ndarray:
    n = d["n"]
    ext = s * (d["H"] if s > 0 else d["L"])    # trend-side extreme (bigger = further with trend)
    anti = s * (d["L"] if s > 0 else d["H"])   # counter-trend extreme of each bar
    stack = np.vstack([_lag(ext, k) for k in range(L)])
    age = np.argmax(np.where(np.isnan(stack), -np.inf, stack), axis=0)   # bars since swing extreme (0 = now)
    mask = np.arange(L)[:, None] <= age[None, :]                          # bars of the current pullback
    pierce, vmin = {}, {}
    for q in LADDER:
        diff = (s * d["ma"][q] - anti) / d["u"]          # > 0: that bar's counter extreme went through MA_q
        st = np.vstack([_lag(diff, k) for k in range(L)])
        st = np.where(mask & ~np.isnan(st), st, -np.inf)
        pierce[q] = np.clip(st.max(axis=0), 0, None)
        vq = np.vstack([_lag(_vel(d, s, q), k) for k in range(L)])
        vq = np.where(mask & ~np.isnan(vq), vq, np.inf)
        vmin[q] = np.minimum(vq.min(axis=0), 0)           # how hard MA_q bent against trend in this pullback
    num = np.zeros(n); den = np.zeros(n)
    for a, p in enumerate(LADDER[:-1]):
        q = LADDER[a + 1]
        W = pierce[q] + (BASE3 if p == 3 else 0.0)        # lid weight = how deep the next slower MA was pierced
        vh = _vhat(d, s, p)
        rho = vh / (np.abs(vmin[p]) + np.abs(vh) + EPS)   # lid recovery = re-turn share of its (bend + re-turn) swing
                                                          # (v1 used tanh(vh/(|vmin|+EPS)): same AUC, 88% of samples
                                                          #  saturated at 1.0 under +-3 -> replaced, trial 18)
        ok = ~np.isnan(rho)
        num += np.where(ok, W * rho, 0.0); den += np.where(ok, W, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return num / np.where(den > 0, den, np.nan)


def sync_turn(d: dict, s: int) -> np.ndarray:
    out = np.zeros(d["n"])
    for p in SYNC_MAS:
        v = _vel(d, s, p)
        prior = np.vstack([_lag(v, k) for k in range(1, K_SYNC + 1)])
        with np.errstate(all="ignore"):
            pmin = np.nanmin(np.where(np.isnan(prior), np.inf, prior), axis=0)
        pmin[np.isinf(pmin)] = np.nan
        out = out + (np.tanh(_vhat(d, s, p) / C_SYNC) - np.tanh(pmin / C_SYNC)) / 2
    return out


def scores(d: dict, s: int) -> dict:
    lid = lid_lift(d, s)
    return {"lid_lift": lid, "sync_turn": sync_turn(d, s), "lid_kick": lid - _lag(lid, 1)}
