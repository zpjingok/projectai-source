#!/usr/bin/env python3
"""Run 119 analysis: trades_run119.pkl -> results_run119_market.json (all report numbers come from here)."""
import json
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
R118 = ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"
sys.path.insert(0, str(R118))
import run118_part2_r1_r4_ablation as p2  # noqa: E402

r118 = p2.r118
D = pickle.load(open(OUT / "trades_run119.pkl", "rb"))
T, HOLD, ROOTS = D["trades"], D["hold"], D["roots"]
EXP3 = p2.EXPLORE_3
SCR6 = p2.SCRATCH_6
SAMPLE9 = {"CZCE.SH", "SHFE.br", "DCE.p", "SHFE.ni", "CZCE.SA", "INE.sc", "CFFEX.IM", "GFEX.lc", "DCE.lh"}
ALL = set(ROOTS)
UNI = {
    "All15": ALL, "Held12": ALL - EXP3, "PureUnseen9_run118": ALL - SCR6,
    "TrueUnseen6": ALL - SCR6 - SAMPLE9, "SampleSym9": SAMPLE9, "Scratch6": SCR6,
    "SampleOnlyNotScratch3": SAMPLE9 - SCR6,
}
LAYERS = p2.LAYERS
idx = defaultdict(list)
for t in T:
    idx[(t["layer"], t["exit"], t["split"])].append(t)


def z_paired(tr, key):
    r = np.array([t["r2"] for t in tr])
    rs = np.array([np.mean(t[key]) if t.get(key) else np.nan for t in tr])
    ok = np.isfinite(rs)
    if ok.sum() < 4:
        return None, None
    d = r[ok] - rs[ok]
    keys = [r118.week_key(t) for t, o in zip(tr, ok) if o]
    se = r118.cluster_se(d, keys)
    return round(float(np.nanmean(rs)), 4), (round(float(d.mean() / se), 2) if se and se > 0 else None)


def st(tr):
    if not tr:
        return dict(n=0)
    r = np.array([t["r2"] for t in tr])
    k1 = max(1, int(round(0.01 * len(r))))
    trim = r[np.argsort(r)[:-k1]] if len(r) > k1 else r
    keys = [r118.week_key(t) for t in tr]
    se = r118.cluster_se(r, keys)
    o = dict(n=len(tr), mean=round(float(r.mean()), 4), sum=round(float(r.sum()), 1), trim1=round(float(trim.mean()), 4),
             z_zero=round(float(r.mean() / se), 2) if se and se > 0 else None)
    for k, lab in (("rs_base", "base"), ("rs_env", "env"), ("rs_match", "match")):
        m, z = z_paired(tr, k)
        o[f"RS_{lab}"], o[f"z_{lab}"] = m, z
    return o


res = dict(repro=[], uni={}, by_tf={}, selection={}, halves={}, hold={}, notes={})

# 1) reproduction vs Run 118 JSON using Run 118's own stat function
A = json.load(open(R118 / "results_run118_part2_r1_r5.json"))
for row in A["rows"]:
    tr = idx[(row["layer"], row["exit"], row["split"])]
    for uname, uset in (("All15", ALL), ("Held12", ALL - EXP3), ("PureUnseen9", ALL - SCR6)):
        mine = p2.compute_layer_stats([t for t in tr if t["root"] in uset])
        theirs = row[uname]
        same = all(mine.get(k) == theirs.get(k) for k in theirs)
        res["repro"].append(dict(split=row["split"], exit=row["exit"], layer=row["layer"], uni=uname, identical=same,
                                 n=theirs["n"], mean=theirs["mean_2t_u"], z_base=theirs["z_RS_base_u"], z_env=theirs["z_RS_env_u"]))

# 2) universes
for (ly, x, sp), tr in idx.items():
    for un, us in UNI.items():
        res["uni"][f"{sp}|{x}|{ly}|{un}"] = st([t for t in tr if t["root"] in us])

# 3) by TF x layer (NC and X0) for All15 / TrueUnseen6 / Scratch6
for (ly, x, sp), tr in idx.items():
    for tf in sorted(set(t["tf"] for t in tr)):
        for un in ("All15", "TrueUnseen6", "Scratch6", "SampleSym9"):
            sub = [t for t in tr if t["tf"] == tf and t["root"] in UNI[un]]
            if sub:
                res["by_tf"][f"{x}|{tf}|{ly}|{un}"] = st(sub)

# 4) selection test: per-TF layer choice
TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")
RULE_118 = {tf: "L4_Plus_R4_SlowMAAdvancing" for tf in ("3m", "5m", "10m", "15m", "30m")}
RULE_118.update({tf: "L1_Plus_R1_M6OrBulge10" for tf in ("60m", "120m", "240m", "1d", "2d")})
for x in ("DX_PureNoClock_XCH3", "X0_Clock48_XCH3"):
    allt = [t for t in T if t["exit"] == x]
    bykey = defaultdict(list)
    for t in allt:
        bykey[(t["tf"], t["layer"])].append(t)
    # (a) data-driven: best mean on Scratch6 per TF
    pick = {}
    for tf in TFS:
        best = None
        for ly in LAYERS:
            sub = [t for t in bykey[(tf, ly)] if t["root"] in SCR6]
            if len(sub) >= 20:
                m = np.mean([t["r2"] for t in sub])
                if best is None or m > best[1]:
                    best = (ly, m)
        if best:
            pick[tf] = best[0]
    for rname, rule in (("Run118_rule", RULE_118), ("BestOnScratch6", pick),
                        ("AllL0", {tf: "L0_Base_U2" for tf in TFS if tf != "4d"}),
                        ("AllL1", {tf: "L1_Plus_R1_M6OrBulge10" for tf in TFS if tf != "4d"}),
                        ("AllL4", {tf: "L4_Plus_R4_SlowMAAdvancing" for tf in TFS if tf != "4d"})):
        for un in ("All15", "TrueUnseen6", "Scratch6", "PureUnseen9_run118"):
            for grp, tfset in (("Intraday_3m_30m", ("3m", "5m", "10m", "15m", "30m")), ("Big_60m_2d", ("60m", "120m", "240m", "1d", "2d"))):
                sub = [t for tf in tfset if tf in rule for t in bykey[(tf, rule[tf])] if t["root"] in UNI[un]]
                res["selection"][f"{x}|{rname}|{grp}|{un}"] = st(sub)
        res["selection"][f"{x}|{rname}|picks"] = rule

# 5) time halves (median entry time within split) for key cells
for (ly, x, sp), tr in idx.items():
    if ly not in ("L0_Base_U2", "L1_Plus_R1_M6OrBulge10", "L4_Plus_R4_SlowMAAdvancing", "L5_Plus_R5_RetraceLe76"):
        continue
    allsp = [t["t"] for t in T if t["split"] == sp]
    med = float(np.median(allsp))
    for un in ("All15", "TrueUnseen6"):
        sub = [t for t in tr if t["root"] in UNI[un]]
        res["halves"][f"{sp}|{x}|{ly}|{un}|early"] = st([t for t in sub if t["t"] < med])
        res["halves"][f"{sp}|{x}|{ly}|{un}|late"] = st([t for t in sub if t["t"] >= med])
res["notes"]["median_split_time"] = {sp: float(np.median([t["t"] for t in T if t["split"] == sp])) for sp in ("Design_30m_4d", "SmallTF_3m_15m")}

# 6) holding-time / end-of-data reliance (L0 = U2 X0-slot entries; same entries as Run 118 Part 1 U2 paired rows)
for sp in ("Design_30m_4d", "SmallTF_3m_15m"):
    for un in ("All15", "Held12"):
        h = [x for x in HOLD if x["split"] == sp and x["root"] in UNI[un]]
        if not h:
            continue
        keys = [r118.week_key(x) for x in h]
        d = np.array([x["nc_r2"] - x["x0_r2"] for x in h])
        se = r118.cluster_se(d, keys)
        diff_mask = np.array([x["x0_reason"] == "stagnant_no2r_48" for x in h])
        endh = np.array([x["nc_reason"] == "end_horizon" for x in h])
        d_noend = d[~endh]
        keys_noend = [k for k, e in zip(keys, endh) if not e]
        se2 = r118.cluster_se(d_noend, keys_noend)
        res["hold"][f"{sp}|{un}"] = dict(
            n=len(h), check_r2_all=bool(all(x["check_r2"] for x in h)),
            mean_x0=round(float(np.mean([x["x0_r2"] for x in h])), 4), mean_nc=round(float(np.mean([x["nc_r2"] for x in h])), 4),
            diff=round(float(d.mean()), 4), z=round(float(d.mean() / se), 2),
            share_x0_timeout=round(float(diff_mask.mean()), 4),
            mean_diff_on_timeout_trades=round(float(d[diff_mask].mean()), 4) if diff_mask.any() else None,
            share_nc_end_horizon=round(float(endh.mean()), 4),
            diff_excl_nc_end_horizon=round(float(d_noend.mean()), 4), z_excl_end=round(float(d_noend.mean() / se2), 2) if se2 else None,
            median_bars_x0=float(np.median([x["x0_bars"] for x in h])), median_bars_nc=float(np.median([x["nc_bars"] for x in h])),
            mean_bars_x0=round(float(np.mean([x["x0_bars"] for x in h])), 1), mean_bars_nc=round(float(np.mean([x["nc_bars"] for x in h])), 1),
            r_per_100bars_x0=round(100 * float(np.sum([x["x0_r2"] for x in h]) / max(1, np.sum([x["x0_bars"] for x in h]))), 4),
            r_per_100bars_nc=round(100 * float(np.sum([x["nc_r2"] for x in h]) / max(1, np.sum([x["nc_bars"] for x in h]))), 4),
        )

# 7) multiplicity bookkeeping
res["notes"]["cells_reported_part2"] = dict(layers=len(LAYERS), exits=2, splits=2, universes_main=3, tf_cells=11 * len(LAYERS), comment="z of best cell among ~66 TF x layer cells per exit")
res["notes"]["candidate_filters_in_scratch_script"] = 25
(OUT / "results_run119_market.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
print("repro identical:", sum(r["identical"] for r in res["repro"]), "/", len(res["repro"]))
