"""Round 3 (ODD only). Finding of round 2 / check_offsets: nearly all MA-shape separation in the +-3 window
comes from bars +1..+3 (post-drawn). So round 3 is judged at offset 0 and left-only [-3,0].
New variants T09..T13 (total tried so far: 13)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trials as tr  # noqa: E402

PAIRS = ((3, 5), (5, 10), (10, 20))


def cand3(d, s):
    m = d["ma"]; u = d["u"]
    b = tr.base(d, s)
    S, F, order = b["S"], b["F"], b["order"]
    out = {}
    out["T09_S_acc"] = S - 2 * tr.lag(S, 1) + tr.lag(S, 2)
    sp = [s * (m[a] - m[c]) / u for a, c in PAIRS]
    dsp = [x - tr.lag(x, 1) for x in sp]
    out["T10_sync_reopen_min"] = np.vstack(dsp).min(0)          # every adjacent pair opens together
    # T11 catch-up retention: since short-spread peak k (last 20 bars), how much of the short-spread
    # closure was NOT matched by long-gap loss: rho = (dF + dS_close)/(dS_close + c) - 1 = dF/(dS+c)
    n = d["n"]; L = 20; c = 0.5
    rho = np.full(n, np.nan)
    for t in range(L, n):
        seg = S[t - L:t]
        if np.isnan(seg).any() or np.isnan(F[t]):
            continue
        k = t - L + int(np.argmax(seg))
        j = k + int(np.nanargmin(S[k:t + 1]))
        dS = S[k] - S[j]
        rho[t] = (F[j] - F[k]) / (dS + c)
    out["T11_long_gap_retention"] = rho
    Y = order - tr.rmin(order, 40)
    tp = tr.time_pullback(d, s, 20, 20, 0.5)
    V = out["T10_sync_reopen_min"]
    out["T12_story_sum_ranks"] = np.tanh(Y) + tp + np.tanh(4 * V)   # 3 bounded parts, equal weight
    out["T13_story_birth_x_reopen"] = np.tanh(Y) + np.tanh(4 * V)
    return out


if __name__ == "__main__":
    for lo, hi, tag in ((0, 0, "r3_off0"), (-3, 0, "r3_left"), (-3, 3, "r3_pm3")):
        print("== window", lo, hi)
        tr.main(cand3, tag=tag, lo=lo, hi=hi)
