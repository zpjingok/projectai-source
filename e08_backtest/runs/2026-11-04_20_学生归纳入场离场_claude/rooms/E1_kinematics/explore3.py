"""Round 3, ODD half only: two candidate companions for the lid score.
T13 carrier acceleration (slow MA35/60 velocity change over 10 bars) -- 'young / accelerating trend carrier'.
T14 projected chase: fast MA5 closing on MA20 using flat-price projected velocities (time-to-contact style)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import build, collect, auc_table, show, kit  # noqa: E402
from explore import lag, base, f_baselines  # noqa: E402
from explore2 import f_lid_proj, cond_auc  # noqa: E402


def f_carrier(d, s, k=10):
    u, C, v = base(d, s)
    a = {}
    for p in (35, 60):
        a[p] = (v[p] - lag(v[p], k))
    return {"K_carrier_acc": np.nanmean(np.vstack([a[35], a[60]]), axis=0) * 10}


def f_pchase(d, s, h=2):
    u, C, v = base(d, s)
    g = s * (d["ma"][5] - d["ma"][20]) / u
    v5 = s * (C - lag(C, 5 - h)) / (5 * u)
    v20 = s * (C - lag(C, 20 - h)) / (20 * u)
    c = v5 - v20
    return {"K_pchase": c / (np.abs(g) + 0.5)}


def allf(d, s):
    o = {}
    o.update(f_baselines(d, s)); o.update(f_lid_proj(d, s)); o.update(f_carrier(d, s)); o.update(f_pchase(d, s))
    return o


if __name__ == "__main__":
    samples, bg = build()
    odd = [r for r in samples if r["half"] == "odd"]
    for w in (0, 3):
        pos, neg, _ = collect(allf, odd, bg, w=w)
        print(f"--- window +-{w}, ODD half")
        show(auc_table(pos, neg))
        print("within body quintiles:", cond_auc(pos, neg))
        print("within lid quintiles:", cond_auc(pos, neg, ref="K_lidproj"))
