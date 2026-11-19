#!/usr/bin/env python3
"""MT4-002 review: (1) tautology check of layer_2l; (2) per-trade, entry-location attribution vs Rand_XCH3_Seed0. Read-only."""
import collections, gzip, json
from pathlib import Path
d = next(Path("/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs").glob("2026-11-18_MT4-002*"))
rows = [json.loads(l) for l in gzip.open(d / "trades_all.jsonl.gz", "rt")]
for lab in ("BigTrend", "SWave", "Chop"):
    x = [r["net_2t_r"] for r in rows if r["layer_2l"] == lab and not r["strat"].startswith("Rand")]
    print(lab, len(x), "losers", sum(v < 0 for v in x), "sumR", round(sum(x), 1), "min", round(min(x), 2))
TF = {"30m", "60m", "240m", "1d"}; SY = {"XAUUSD", "OILUSD"}
for zk in ("t1_zone", "t3_zone"):
    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        if r["tf"] in TF and r["sym"] in SY:
            agg[r["strat"]][r[zk]].append(r["net_2t_r"])
    def st(s):
        a = agg[s]; n = sum(len(v) for v in a.values())
        return n, {z: (len(a[z]), sum(a[z]) / len(a[z]) if a[z] else 0.0) for z in ("with", "outside", "counter")}
    rn, ro = st("Rand_XCH3_Seed0")
    print("==", zk, "Rand", rn, ro)
    for s in ("U3_Wave_Tiered", "PG_Orig_XCH3", "M_Fan_Onset", "ZP_SubV_StepBE", "NR_P1_B3B_StepBE", "M_Chan_Turn"):
        n, o = st(s)
        print(s, n, {z: (k, round(v, 3), round(v - ro[z][1], 3), round(k / n, 2)) for z, (k, v) in o.items()})
