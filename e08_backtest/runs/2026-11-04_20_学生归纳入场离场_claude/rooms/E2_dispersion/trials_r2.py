"""Round 2 (ODD only): (a) left-only window [-3,0] so the +1..+3 post-drawn bars cannot help;
(b) decompose time-pullback into A (MA advance) and R (price retrace) — diagnostics, not new combos."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trials as tr  # noqa: E402


def comps(d, s, L=20, P=20):
    n = d["n"]; C = s * d["C"]; M = s * d["ma"][P]; u = d["u"]
    A = np.full(n, np.nan); R = np.full(n, np.nan); age = np.full(n, np.nan)
    for t in range(L, n):
        seg = C[t - L:t]
        if np.isnan(seg).any() or np.isnan(M[t]) or np.isnan(u[t]):
            continue
        k = t - L + int(np.argmax(seg))
        R[t] = (C[k] - np.min(C[k:t + 1])) / u[t]
        A[t] = (M[t] - M[k]) / u[t]
        age[t] = t - k
    return A, R, age


def cand2(d, s):
    out = tr.cand(d, s)
    A, R, age = comps(d, s)
    out["dx_A_MA20adv"] = A
    out["dx_negR_retrace"] = -R
    out["dx_age_pullback"] = age
    return out


if __name__ == "__main__":
    print("== window [-3,+3] diagnostics")
    tr.main(cand2, tag="round2_pm3")
    print("== window [-3,0] (left-only)")
    tr.main(cand2, tag="round2_left", lo=-3, hi=0)
