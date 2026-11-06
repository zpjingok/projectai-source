"""Round 5 (trial 18), ODD half only: lid recovery without tanh saturation.
rho = vhat / (|vmin| + |vhat| + EPS)  -- 'share of the lid's swing (bend + re-turn) that is re-turn'. No new parameter."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import build, collect, auc_table, show, kit  # noqa: E402
import score as SC  # noqa: E402


def lid_ratio(d, s):
    n = d["n"]
    ext = s * (d["H"] if s > 0 else d["L"]); anti = s * (d["L"] if s > 0 else d["H"])
    stack = np.vstack([SC._lag(ext, k) for k in range(SC.L)])
    age = np.argmax(np.where(np.isnan(stack), -np.inf, stack), axis=0)
    mask = np.arange(SC.L)[:, None] <= age[None, :]
    pierce, vmin = {}, {}
    for q in SC.LADDER:
        st = np.vstack([SC._lag((s * d["ma"][q] - anti) / d["u"], k) for k in range(SC.L)])
        pierce[q] = np.clip(np.where(mask & ~np.isnan(st), st, -np.inf).max(axis=0), 0, None)
        vq = np.vstack([SC._lag(SC._vel(d, s, q), k) for k in range(SC.L)])
        vmin[q] = np.minimum(np.where(mask & ~np.isnan(vq), vq, np.inf).min(axis=0), 0)
    num = np.zeros(n); den = np.zeros(n)
    for a, p in enumerate(SC.LADDER[:-1]):
        W = pierce[SC.LADDER[a + 1]] + (SC.BASE3 if p == 3 else 0.0)
        vh = SC._vhat(d, s, p)
        rho = vh / (np.abs(vmin[p]) + np.abs(vh) + SC.EPS)
        ok = ~np.isnan(rho)
        num += np.where(ok, W * rho, 0.0); den += np.where(ok, W, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return num / np.where(den > 0, den, np.nan)


def allf(d, s):
    o = SC.scores(d, s)
    r = lid_ratio(d, s)
    o["lid_ratio"] = r
    o["lid_ratio_kick"] = r - SC._lag(r, 1)
    return o


if __name__ == "__main__":
    samples, bg = build()
    odd = [r for r in samples if r["half"] == "odd"]
    for w in (0, 3):
        pos, neg, _ = collect(allf, odd, bg, w=w)
        print(f"--- window +-{w}, ODD half"); show(auc_table(pos, neg))
        for nm in ("lid_lift", "lid_ratio"):
            xp = np.array([v for _, v in pos[nm]]); xn = np.concatenate(list(neg[nm].values()))
            top = np.nanmax(xn)
            print(nm, "share at >=0.99*max: pos", round(float((xp >= 0.99 * top).mean()), 3), "bg", round(float((xn >= 0.99 * top).mean()), 3))
