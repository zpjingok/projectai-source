#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 117 analysis: reads trades_run117.pkl, writes results_run117.json. All report numbers come from that JSON."""
from __future__ import annotations

import datetime as dt
import json
import math
import pickle
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
D = pickle.load(open(OUT / "trades_run117.pkl", "rb"))
T = D["trades"]
EXP3 = {"CZCE.SH", "DCE.p", "CZCE.SA"}
A116 = json.load(open(OUT.parent / "2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore/results_all15_design_verify.json"))
MAP116 = {"E0": "E0_H25_Base", "S2": "E3b_Step2_StrongBulge_1x2x", "E4": "E4_Step2_DualTier_1x2x"}

idx = defaultdict(list)
for t in T:
    idx[(t["var"], t["exit"], t["split"])].append(t)


def week_key(t):
    d = dt.datetime.utcfromtimestamp(t["t"])
    y, w, _ = d.isocalendar()
    return (t["root"], y, w)


def cluster_se(vals, keys):
    vals = np.asarray(vals, float)
    n = len(vals)
    if n < 3:
        return float("nan")
    mu = vals.mean()
    g = defaultdict(float)
    for v, k in zip(vals, keys):
        g[k] += v - mu
    G = len(g)
    s = sum(x * x for x in g.values())
    return math.sqrt(s * G / max(G - 1, 1)) / n


def stats(tr, label=""):
    if not tr:
        return dict(n=0)
    r = np.array([t["r2"] for t in tr])
    w = np.array([t["w"] for t in tr])
    wn = w / w.mean()
    rw = r * wn
    keys = [week_key(t) for t in tr]
    se_iid = float(np.std(rw, ddof=1) / math.sqrt(len(rw))) if len(rw) > 1 else float("nan")
    se_u = float(np.std(r, ddof=1) / math.sqrt(len(r))) if len(r) > 1 else float("nan")
    # weighting increment: mean(rw) - mean(r) = mean((wn-1) r)
    dlt = (wn - 1.0) * r
    se_d = cluster_se(dlt, keys)
    # trims
    k1 = max(1, int(round(0.01 * len(r))))
    order = np.argsort(r)
    r_trim = r[order[:-k1]] if len(r) > k1 else r
    rw_trim = rw[np.argsort(rw)[:-k1]] if len(rw) > k1 else rw
    # randoms
    ro_tr = [np.mean(t["ro"]) for t in tr if t["ro"]]
    rs_tr = np.array([np.mean(t["rs"]) if t["rs"] else np.nan for t in tr])
    ok = np.isfinite(rs_tr)
    # Run116-style rand_p50: median over draw-rounds of the cross-trade mean
    kmax = min(len(t["ro"]) for t in tr) if all(t["ro"] for t in tr) else 0
    ro_p50 = float(np.median([np.mean([t["ro"][k] for t in tr]) for k in range(kmax)])) if kmax else float("nan")
    kmin_rs = min((len(t["rs"]) for t in tr if t["rs"]), default=0)
    rs_p50 = float(np.median([np.mean([t["rs"][k] for t in tr if len(t["rs"]) > k]) for k in range(kmin_rs)])) if kmin_rs else float("nan")
    d_rs_u = r[ok] - rs_tr[ok]
    d_rs_w = rw[ok] - rs_tr[ok]
    keys_ok = [k for k, o in zip(keys, ok) if o]
    out = dict(
        n=len(tr), wr=round(float(np.mean(r > 0)), 4), share_2x=round(float(np.mean(w == 2.0)), 4),
        mean_w=round(float(rw.mean()), 4), mean_u=round(float(r.mean()), 4),
        sum_w_norm=round(float(rw.sum()), 1), sum_real_1x_units=round(float((w * r).sum()), 1), sum_u=round(float(r.sum()), 1),
        weight_increment=round(float(dlt.mean()), 4), weight_increment_z_cluster=round(float(dlt.mean() / se_d), 2) if se_d and se_d > 0 else None,
        mean_2x_trades=round(float(r[w == 2.0].mean()), 4) if np.any(w == 2.0) else None,
        mean_1x_trades=round(float(r[w == 1.0].mean()), 4) if np.any(w == 1.0) else None,
        se_iid_w=round(se_iid, 4), se_cluster_w=round(cluster_se(rw, keys), 4), se_cluster_u=round(cluster_se(r, keys), 4),
        n_clusters=len(set(keys)),
        trim1_mean_u=round(float(r_trim.mean()), 4), trim1_mean_w=round(float(rw_trim.mean()), 4),
        opp_mean_u=round(float(np.mean([t["opp2"] for t in tr])), 4),
        RO_p50=round(ro_p50, 4), z_RO_run116_formula=round((rw.mean() - ro_p50) / se_iid, 2) if se_iid > 0 else None,
        RS_mean=round(float(np.nanmean(rs_tr)), 4), RS_p50=round(rs_p50, 4), RS_cover=round(float(ok.mean()), 3),
        z_RS_run116_formula_w=round((rw.mean() - rs_p50) / se_iid, 2) if se_iid > 0 else None,
        z_RS_paired_cluster_u=round(float(d_rs_u.mean() / cluster_se(d_rs_u, keys_ok)), 2) if ok.sum() > 3 else None,
        z_RS_paired_cluster_w=round(float(d_rs_w.mean() / cluster_se(d_rs_w, keys_ok)), 2) if ok.sum() > 3 else None,
        median_stop_atr=round(float(np.median([t["stop_atr"] for t in tr])), 3),
        median_risk_atr=round(float(np.median([t["risk_atr"] for t in tr])), 3),
        median_tgt_r=round(float(np.median([t["tgt_r"] for t in tr])), 3),
        share_tgt_below_1p8R=round(float(np.mean([t["tgt_r"] < 1.8 - 1e-9 for t in tr])), 3),
    )
    return out


def subset(tr, uni):
    if uni == "All15":
        return tr
    if uni == "Exp3":
        return [t for t in tr if t["root"] in EXP3]
    return [t for t in tr if t["root"] not in EXP3]


res = dict(n_rows=len(T), repro=[], main={}, ablation={}, paired_exits={}, by_tf={}, by_sym={}, tgt_dist={})

# 1) reproduction vs Run 116 JSON
for row in A116["rows"]:
    inv = {v: k for k, v in MAP116.items()}
    if row["entry"] not in inv:
        continue
    sp = "Design" if row["split"] == "Design_30m_4d" else "Small"
    tr = idx[(inv[row["entry"]], row["exit"], sp)]
    s = stats(tr)
    res["repro"].append(dict(split=sp, entry=row["entry"], exit=row["exit"], n116=row["n"], n117=s["n"],
                             mean116=row["net_2t_r"], mean117_w=s["mean_w"], rand116=row["rand_p50"], RO117=s["RO_p50"],
                             z116=row["z"], z117_RO=s["z_RO_run116_formula"],
                             held116=row["heldout12_mean_2t_r"], exp116=row["explore3_mean_2t_r"]))

# 2) main table
for var in ("S0", "S1", "S2", "E4", "E0"):
    for x in ("X0_Clock48_XCH3", "DX_DynTrend_NoClock", "DX_Track1_PulsePocket"):
        for sp in ("Design", "Small"):
            for uni in ("All15", "Exp3", "Held12"):
                res["main"][f"{var}|{x}|{sp}|{uni}"] = stats(subset(idx[(var, x, sp)], uni))

# 3) paired exit comparison on identical entries (Rule 4): use the entry set of the X0 slot of each variant,
#    and also the Dyn slot set; compare all_r2 across exits on the very same trades.
for var in ("S2", "E4", "E0"):
    for base_x in ("X0_Clock48_XCH3", "DX_DynTrend_NoClock"):
        for sp in ("Design", "Small"):
            for uni in ("All15", "Held12"):
                tr = subset(idx[(var, base_x, sp)], uni)
                if not tr:
                    continue
                keys = [week_key(t) for t in tr]
                a = {x: np.array([t["all_r2"][x] for t in tr]) for x in ("X0_Clock48_XCH3", "DX_DynTrend_NoClock", "DX_Track1_PulsePocket")}
                o = dict(n=len(tr))
                for x, v in a.items():
                    o[f"mean_{x}"] = round(float(v.mean()), 4)
                for x1, x2 in (("DX_DynTrend_NoClock", "X0_Clock48_XCH3"), ("DX_Track1_PulsePocket", "DX_DynTrend_NoClock"), ("DX_Track1_PulsePocket", "X0_Clock48_XCH3")):
                    dd = a[x1] - a[x2]
                    o[f"{x1}-minus-{x2}"] = round(float(dd.mean()), 4)
                    o[f"z_cluster_{x1}-minus-{x2}"] = round(float(dd.mean() / cluster_se(dd, keys)), 2)
                res["paired_exits"][f"{var}|entryset={base_x}|{sp}|{uni}"] = o

# 4) per-TF for headline pairs (unweighted & weighted & RS)
for var, x in (("S2", "DX_DynTrend_NoClock"), ("E4", "DX_Track1_PulsePocket"), ("S2", "X0_Clock48_XCH3")):
    for sp in ("Design", "Small"):
        tr_all = idx[(var, x, sp)]
        for tf in sorted(set(t["tf"] for t in tr_all)):
            for uni in ("All15", "Held12"):
                sub = [t for t in subset(tr_all, uni) if t["tf"] == tf]
                if sub:
                    s = stats(sub)
                    res["by_tf"][f"{var}|{x}|{tf}|{uni}"] = {k: s[k] for k in ("n", "wr", "mean_w", "mean_u", "RS_mean", "RO_p50", "z_RS_paired_cluster_u", "trim1_mean_u", "median_stop_atr")}
        for sym in sorted(set(t["root"] for t in tr_all)):
            sub = [t for t in tr_all if t["root"] == sym]
            r = np.array([t["r2"] for t in sub])
            rs = np.array([np.mean(t["rs"]) for t in sub if t["rs"]])
            res["by_sym"][f"{var}|{x}|{sp}|{sym}"] = dict(n=len(sub), mean_u=round(float(r.mean()), 4), RS_mean=round(float(rs.mean()), 4) if len(rs) else None)

json.dump(res, open(OUT / "results_run117.json", "w"), indent=1, ensure_ascii=False)
print("rows", len(T))
for r in res["repro"]:
    print(r)
