"""Round 2 exploration, ODD design half only. Bars <= t only. No forward returns.
Platform (= bars between last swing extreme within W and t-1) + MA damping variants."""
import sys
import warnings

import numpy as np

sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E3_kbar")
from common import kit, sample_table, background  # noqa: E402
from lab_features import sspace, lag  # noqa: E402

warnings.filterwarnings("ignore")


def swing_index(h, W):
    n = len(h); jj = np.full(n, -1)
    for t in range(W, n):
        seg = h[t - W:t]
        if not np.isnan(seg).all():
            jj[t] = t - W + int(np.nanargmax(seg))
    return jj


def feats(d, s):
    o, h, l, c, m, u = sspace(d, s)
    n = d["n"]; F = {}
    F["body"] = (c - o) / u
    rng = h - l
    F["clv"] = np.where(rng > 0, (c - l) / np.where(rng > 0, rng, 1), 0.5)
    for W in (10, 15, 20):
        jj = swing_index(h, W)
        plat = np.full(n, np.nan); base = {p: np.full(n, np.nan) for p in (10, 20, 35)}
        nearest = np.full(n, np.nan); held20 = np.full(n, np.nan); held10 = np.full(n, np.nan)
        height = np.full(n, np.nan); thrust = np.full(n, np.nan); launch = np.full(n, np.nan)
        for t in range(W + 40, n):
            j = jj[t]
            if j < 0:
                continue
            seg = slice(j + 1, t)              # platform bars (may be empty)
            segc = slice(j + 1, t + 1)         # platform + current bar
            if t - 1 - j >= 1:
                plat[t] = (c[t] - np.nanmax(h[seg])) / u[t]
                height[t] = (np.nanmax(h[seg]) - np.nanmin(l[seg])) / u[t]
                held20[t] = np.nanmean(c[seg] > m[20][seg])
                held10[t] = np.nanmean(c[seg] > m[10][seg])
            else:
                plat[t] = (c[t] - h[t - 1]) / u[t]  # no pullback: continuation bar
                height[t] = 0.0
            lo_seg = slice(j, t + 1)
            for p in base:
                base[p][t] = np.nanmin(l[lo_seg] - m[p][lo_seg]) / u[t]
            nearest[t] = np.nanmin([abs(base[p][t]) for p in (10, 20, 35)])
            thrust[t] = (h[j] - np.nanmin(l[max(0, j - 20):j + 1])) / u[t]
            launch[t] = (np.nanmin(l[lo_seg]) - m[20][t]) / u[t]
        F[f"plat_W{W}"] = plat
        F[f"base20_W{W}"] = base[20]; F[f"abs20_W{W}"] = -np.abs(base[20])
        F[f"abs10_W{W}"] = -np.abs(base[10]); F[f"abs35_W{W}"] = -np.abs(base[35])
        F[f"nearest_W{W}"] = -nearest
        F[f"held20_W{W}"] = held20; F[f"held10_W{W}"] = held10
        F[f"height_W{W}"] = height; F[f"h_over_thr_W{W}"] = height / thrust
        F[f"launch_W{W}"] = -np.abs(launch)
    # prior MA20 touches in last 60 bars (episodes where low crosses MA20), before last 5 bars
    touch = (l <= m[20]).astype(float)
    starts = (touch > 0) & (lag(touch, 1) == 0)
    cs = np.cumsum(np.nan_to_num(starts.astype(float)))
    F["touch20_60"] = lag(cs, 5) - lag(cs, 60)
    return F


def main():
    S = sample_table(); BG = background(S)
    rows = {}
    for (cid, tf, s), idx in BG.items():
        d = kit.load(cid, tf); F = feats(d, s)
        bidx = idx[idx % 2 == 1]
        look = (F["body"][bidx] >= 0.5) & (F["clv"][bidx] >= 0.7)
        sidx = np.array([r["idx"] for r in S if r["contract_id"] == cid and r["tf"] == tf and r["s"] == s and r["half"] == "odd"], int)
        for k, v in F.items():
            R = rows.setdefault(k, {"S": [], "B": [], "L": [], "SL": []})
            R["B"].append(v[bidx]); R["L"].append(v[bidx][look])
            if len(sidx):
                R["S"].append(v[sidx]); sl = (F["body"][sidx] >= 0.5) & (F["clv"][sidx] >= 0.7); R["SL"].append(v[sidx][sl])
    print(f"{'feature':16s} {'AUC_trend':>9s} {'AUC_look':>9s}  med_S  med_B  med_SL med_L")
    for k, R in rows.items():
        Sv, Bv, Lv, SLv = (np.concatenate(R[x]) for x in ("S", "B", "L", "SL"))
        print(f"{k:16s} {kit.auc(Sv, Bv):9.3f} {kit.auc(SLv, Lv):9.3f}  {np.nanmedian(Sv):5.2f}  {np.nanmedian(Bv):5.2f}  {np.nanmedian(SLv):5.2f} {np.nanmedian(Lv):5.2f}")


if __name__ == "__main__":
    main()
