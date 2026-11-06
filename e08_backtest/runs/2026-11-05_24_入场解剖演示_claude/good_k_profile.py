"""ZPJ 2026-11-05: the 8 'high score, not drawn' examples have MA paths that fit his experience; a good K on top could
make it better; big body alone is useless. What does a 'good K' look like in his own 0010 (K-好K) picks?
For every 0010 decision bar: candidate K features at bar t (bars <= t only), as percentiles among in-trend bars of the
same dataset and direction. 50 = typical in-trend bar. Not a backtest."""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402


def k_features(d, s):
    O, H, L, C, u, m = d["O"], d["H"], d["L"], d["C"], d["u"], d["ma"]
    rng = H - L
    with np.errstate(invalid="ignore", divide="ignore"):
        hi_s, lo_s = (H, L) if s > 0 else (-L, -H)
        oS, cS = s * O, s * C
        f = {
            "body (u)": (cS - oS) / u,
            "close location in bar (1 = at trend-side end)": (cS - lo_s) / rng,
            "wick against trend / range": (hi_s - np.maximum(oS, cS)) / rng,
            "tail on pullback side / range": (np.minimum(oS, cS) - lo_s) / rng,
            "range (u)": rng / u,
            "close beyond prior 3-bar extreme (u)": (cS - np.r_[np.full(3, np.nan), np.maximum.reduce([hi_s[2:-1], hi_s[1:-2], hi_s[:-3]])]) / u,
            "body engulfs previous body (u)": (cS - np.r_[np.nan, np.maximum(oS, cS)[:-1]]) / u,
            "close vs MA5 (u)": (cS - s * m[5]) / u,
            "MA5 speed change at t (u)": np.r_[np.nan, np.nan, np.diff(s * m[5], 2)] / u,
        }
    return f


samples = [x for x in kit.entry_samples() if x["study"] == "0010"]
by_ds = defaultdict(list)
for x in samples:
    by_ds[(x["contract_id"], x["tf"])].append(x)
pcts = defaultdict(list)
n_used = 0
for (cid, tf), xs in by_ds.items():
    try:
        d = kit.load(cid, tf)
    except Exception:
        continue
    for s in (1, -1):
        rows = [x for x in xs if x["s"] == s]
        if not rows:
            continue
        F = k_features(d, s)
        trend = kit.in_trend(d, s)
        trend[:170] = False
        for x in rows:
            t = kit.bar_index(d, x["t"])
            if t is None or t < 170 or t >= d["n"]:
                continue
            n_used += 1
            for k, v in F.items():
                ref = v[trend & np.isfinite(v)]
                if np.isfinite(v[t]) and len(ref) > 100:
                    pcts[k].append(np.mean(ref < v[t]) * 100)
print(f"0010 good-K decision bars used: {n_used} (of {len(samples)})")
print(f"{'K feature at the decision bar':48s} {'median pct':>10s} {'25%':>6s} {'75%':>6s} {'share >= 80th':>14s}")
for k, v in pcts.items():
    a = np.array(v)
    print(f"{k:48s} {np.median(a):10.0f} {np.percentile(a, 25):6.0f} {np.percentile(a, 75):6.0f} {np.mean(a >= 80):14.0%}")
