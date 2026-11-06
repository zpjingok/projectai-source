"""Step-1 exploration (design half = ODD sample ids, ODD-index background bars).
Only bars <= t. No forward returns. Prints AUC of candidate K-structure / K<->MA features
(a) vs trend background, (b) vs the "lookalike" background (big trend body + close at trend end)."""
import sys
import warnings

import numpy as np

sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E3_kbar")
from common import kit, sample_table, background  # noqa: E402

warnings.filterwarnings("ignore")


def lag(x, k):
    return np.r_[np.full(k, np.nan), x[:-k]] if k > 0 else x


def roll_max(x, w):  # max of x[t-w+1..t]
    out = np.full(len(x), np.nan)
    for k in range(w):
        out = np.fmax(out, lag(x, k))
    return out


def roll_min(x, w):
    return -roll_max(-x, w)


def sspace(d, s):
    o, c = s * d["O"], s * d["C"]
    h = np.where(s > 0, d["H"], -d["L"]); l = np.where(s > 0, d["L"], -d["H"])
    m = {p: s * v for p, v in d["ma"].items()}
    return o, h, l, c, m, d["u"]


def feats(d, s):
    o, h, l, c, m, u = sspace(d, s)
    n = d["n"]
    F = {}
    rng = h - l
    F["body"] = (c - o) / u
    F["clv"] = np.where(rng > 0, (c - l) / np.where(rng > 0, rng, 1), 0.5)
    F["body_prev"] = lag(F["body"], 1)
    for k in (1, 3, 5, 8):
        F[f"brk{k}"] = (c - lag(roll_max(h, k), 1)) / u
    # swing high in last W bars before t; pullback = bars after it
    W = 15
    hh = np.full(n, np.nan); jj = np.full(n, -1)
    for t in range(W + 1, n):
        seg = h[t - W:t]
        if np.isnan(seg).all():
            continue
        j = t - W + int(np.nanargmax(seg)); jj[t] = j
    pbl = np.full(n, np.nan); plat = np.full(n, np.nan); depth = np.full(n, np.nan)
    run = np.full(n, np.nan); tchmin = {p: np.full(n, np.nan) for p in (5, 10, 20, 35, 60)}
    lwick = np.full(n, np.nan); pbrng = np.full(n, np.nan); eff = np.full(n, np.nan)
    for t in range(W + 31, n):
        j = jj[t]
        if j < 0:
            continue
        pbl[t] = t - 1 - j
        lo = np.nanmin(l[j:t + 1])
        depth[t] = (h[j] - lo) / u[t]
        run[t] = (h[j] - np.nanmin(l[j - 30:j + 1])) / u[t]
        if t - 1 - j >= 1:
            plat[t] = (c[t] - np.nanmax(h[j + 1:t])) / u[t]
            seg = slice(j + 1, t)
            body_lo = np.minimum(o[seg], c[seg])
            r = (h[seg] - l[seg]).sum()
            lwick[t] = (body_lo - l[seg]).sum() / r if r > 0 else np.nan
            pbrng[t] = np.nanmean(h[seg] - l[seg]) / u[t]
            dc = np.abs(np.diff(c[j:t]))
            eff[t] = abs(c[t - 1] - c[j]) / dc.sum() if dc.sum() > 0 else np.nan
        for p in tchmin:
            mm = m[p][max(j, 0):t + 1]
            tchmin[p][t] = np.nanmin(l[max(j, 0):t + 1] - mm) / u[t]
    F["pb_len"] = pbl; F["plat_brk"] = plat; F["pb_depth"] = depth; F["prior_run"] = run
    F["depth_over_run"] = depth / run
    F["swing_brk"] = (c - np.array([h[j] if j >= 0 else np.nan for j in jj])) / u
    F["pb_lwick"] = lwick; F["pb_rng"] = pbrng; F["pb_eff"] = eff
    for p, v in tchmin.items():
        F[f"pb_touch{p}"] = v
        F[f"pb_abstouch{p}"] = -np.abs(v)
    for p in (5, 10, 20, 35, 60):
        F[f"ext{p}"] = (c - m[p]) / u
        F[f"open_ext{p}"] = (o - m[p]) / u
        F[f"low_ext{p}"] = (l - m[p]) / u
    # consecutive trend-colored bars ending at t
    up = (c > o).astype(float); cnt = np.zeros(n)
    for t in range(n):
        cnt[t] = (cnt[t - 1] + 1) if (up[t] and t > 0) else up[t]
    F["n_same_color"] = cnt
    F["body3"] = (c - lag(o, 2)) / u                # 3-bar combo net
    F["body_rel_pb"] = F["body"] / pbrng
    F["vol_ratio"] = d["atr"] / u
    F["ma20_slope"] = (m[20] - lag(m[20], 3)) / u
    F["fan"] = (m[5] - m[60]) / u
    return F


def main():
    S = [r for r in sample_table()]
    BG = background(S)
    rows = {}
    for (cid, tf, s), idx in BG.items():
        d = kit.load(cid, tf); F = feats(d, s)
        o, h, l, c, m, u = sspace(d, s)
        bidx = idx[idx % 2 == 1]
        look = (F["body"][bidx] >= 0.5) & (F["clv"][bidx] >= 0.7)
        sm = [r for r in S if r["contract_id"] == cid and r["tf"] == tf and r["s"] == s and r["half"] == "odd"]
        sidx = np.array([r["idx"] for r in sm], int)
        g = kit.tf_group(tf)
        for k, v in F.items():
            R = rows.setdefault(k, {"S": [], "B": [], "L": [], "SL": []})
            R["B"].append(v[bidx]); R["L"].append(v[bidx][look])
            if len(sidx):
                R["S"].append(v[sidx])
                sl = (F["body"][sidx] >= 0.5) & (F["clv"][sidx] >= 0.7)
                R["SL"].append(v[sidx][sl])
    print(f"{'feature':16s} {'AUC_trend':>9s} {'AUC_look':>9s}  med_S  med_B  med_SL med_L   nS nSL nL")
    for k, R in rows.items():
        Sv, Bv, Lv, SLv = (np.concatenate(R[x]) for x in ("S", "B", "L", "SL"))
        print(f"{k:16s} {kit.auc(Sv, Bv):9.3f} {kit.auc(SLv, Lv):9.3f}  {np.nanmedian(Sv):5.2f}  {np.nanmedian(Bv):5.2f}  {np.nanmedian(SLv):5.2f} {np.nanmedian(Lv):5.2f} {len(Sv):4d} {len(SLv):3d} {len(Lv)}")


if __name__ == "__main__":
    main()
