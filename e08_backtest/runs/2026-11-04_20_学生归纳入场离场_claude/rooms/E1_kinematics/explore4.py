"""Round 4, ODD half only.
T15 lid lift rate: K_lidproj[t] - K_lidproj[t-1]  (how much THIS bar opened the lid).
T16 continuous sync turn (actual velocity): sum_p (tanh(v_p[t]/c) - tanh(min_{k=1..3} v_p[t-k]/c))/2, c=0.05.
T17 same with flat-price projected velocity v_hat_p(t+2) in place of v_p[t]."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import build, collect, auc_table, show, kit  # noqa: E402
from explore import lag, roll_min, base, f_baselines, P4  # noqa: E402
from explore2 import f_lid_proj, cond_auc  # noqa: E402


def f_r4(d, s, c=0.05, h=2):
    u, C, v = base(d, s)
    lid = f_lid_proj(d, s)["K_lidproj"]
    o = {"K_lidproj": lid, "K_lidrate": lid - lag(lid, 1)}
    a = np.zeros(d["n"]); b = np.zeros(d["n"])
    for p in P4:
        prior = roll_min(lag(v[p], 1), 3)
        vh = s * (C - lag(C, p - h)) / (p * u)
        a += (np.tanh(v[p] / c) - np.tanh(prior / c)) / 2
        b += (np.tanh(vh / c) - np.tanh(prior / c)) / 2
    o["K_sync_cont"] = a; o["K_sync_proj"] = b
    return o


def allf(d, s):
    o = f_baselines(d, s); o.update(f_r4(d, s)); return o


if __name__ == "__main__":
    samples, bg = build()
    odd = [r for r in samples if r["half"] == "odd"]
    for w in (0, 3):
        pos, neg, _ = collect(allf, odd, bg, w=w)
        print(f"--- window +-{w}, ODD half")
        show(auc_table(pos, neg))
        print("within body quintiles:", cond_auc(pos, neg))
        print("within lid quintiles:", cond_auc(pos, neg, ref="K_lidproj"))
        nbv = {nm: np.concatenate(list(neg[nm].values())) for nm in pos}
        for st in ("0012", "0010"):
            print(st, {nm: round(kit.auc([v for r, v in pos[nm] if r["study"] == st], nbv[nm]), 3) for nm in pos})
