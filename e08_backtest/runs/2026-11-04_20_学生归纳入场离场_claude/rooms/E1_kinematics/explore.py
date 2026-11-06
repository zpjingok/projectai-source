"""Exploration on the ODD half only (design half). Every variant tried is listed in TRIALS and logged to explore_log.txt.
No forward return / PnL anywhere."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import build, collect, auc_table, show, kit  # noqa: E402

P4 = (3, 5, 10, 20)


def lag(x, k):
    if k <= 0:
        return x.copy()
    return np.r_[np.full(k, np.nan), x[:-k]]


def roll_min(x, w):
    """min over [t-w+1, t] (NaN-aware, NaN if all NaN)."""
    cols = np.vstack([lag(x, k) for k in range(w)])
    with np.errstate(all="ignore"):
        m = np.nanmin(np.where(np.isnan(cols), np.inf, cols), axis=0)
    m[np.isinf(m)] = np.nan
    return m


def roll_max(x, w):
    return -roll_min(-x, w)


def base(d, s):
    u = d["u"]; C = d["C"]
    v = {p: s * (d["ma"][p] - lag(d["ma"][p], 1)) / u for p in d["ma"]}
    return u, C, v


def f_baselines(d, s):
    u, C, v = base(d, s)
    body = s * (C - d["O"]) / u
    cnt = np.zeros(d["n"])
    for p in P4:
        prior = roll_min(lag(v[p], 1), 3)
        cnt += ((v[p] > 0) & (prior <= 0)).astype(float)
    return {"B_body": body, "B_sync_count": cnt}


def f_lid(d, s, W=12, eps=0.02):
    """Lid lift: recovery of the bent MAs, weighted toward the slowest bent one."""
    u, C, v = base(d, s)
    num = np.zeros(d["n"]); den = np.zeros(d["n"])
    for p in (3, 5, 10, 20, 35):
        neg = np.fmax(0.0, -roll_min(v[p], W))
        rho = np.clip(v[p] / (neg + eps), -1, 1)
        w = neg * p
        num += np.nan_to_num(w * rho); den += np.nan_to_num(w)
    out = num / np.where(den > 0, den, np.nan)
    return {"K_lid": out}


def f_lid_min(d, s, W=12, th=0.03):
    """Bottleneck lid: velocity now of the slowest MA that was bent against trend (> th u/bar) in the last W bars."""
    u, C, v = base(d, s)
    out = np.full(d["n"], np.nan)
    for p in (3, 5, 10, 20, 35):  # ascending: slower overwrites
        bent = (-roll_min(v[p], W)) > th
        out = np.where(bent, v[p] / np.fmax(-roll_min(v[p], W), th), out)
    return {"K_lidmin": np.clip(out, -1, 1)}


def f_locked(d, s, h=2):
    """Flat-price projection: velocity MA_p would have h bars ahead if price just stayed at C_t (known at t:
    the bars that drop out are already printed). Score = sum over P4 of (projected v - min v over last 6 bars)."""
    u, C, v = base(d, s)
    tot = np.zeros(d["n"]); turn = np.zeros(d["n"])
    for p in P4:
        vh = s * (C - lag(C, p - h)) / (p * u)
        mn = roll_min(v[p], 6)
        tot += np.clip(vh, -1, 1)
        turn += np.clip(vh - np.fmin(mn, 0), 0, 2) * (mn <= 0)
    return {"K_locked_v": tot, "K_locked_turn": turn}


def f_ttc(d, s, fast=3, slow=20):
    u, C, v = base(d, s)
    g = s * (d["ma"][fast] - d["ma"][slow]) / u
    c = v[fast] - v[slow]
    # closing intensity: positive when fast below slow and approaching, or above and separating
    return {f"K_chase{fast}_{slow}": np.where(g < 0, c / (np.abs(g) + 0.25), c)}


def f_accel(d, s):
    u, C, v = base(d, s)
    out = {}
    for p in (3, 5, 10):
        out[f"K_a{p}"] = v[p] - lag(v[p], 1)
    out["K_jerk5"] = out["K_a5"] - lag(out["K_a5"], 1)
    return out


TRIALS = [
    ("B_body/B_sync_count", f_baselines),
    ("K_lid W=12 eps=0.02", f_lid),
    ("K_lidmin W=12 th=0.03", f_lid_min),
    ("K_locked h=2", f_locked),
    ("K_chase 3/20", f_ttc),
    ("K_accel a3 a5 a10 jerk5", f_accel),
]


def allf(d, s):
    out = {}
    for _, f in TRIALS:
        out.update(f(d, s))
    return out


if __name__ == "__main__":
    samples, bg = build()
    print("samples", len(samples), "bg sets", len(bg), "bg bars", sum(len(x) for x in bg.values()))
    for w in (3, 0):
        pos, neg, _ = collect(allf, samples, bg, w=w)
        tab = auc_table(pos, neg)
        print(f"--- window +-{w}, ODD half")
        show(tab)
