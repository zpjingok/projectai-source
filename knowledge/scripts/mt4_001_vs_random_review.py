#!/usr/bin/env python3
"""MT4-001 secondary review: strategy vs gated-random per (symbol, tf) cell. Read-only on results_mt4_001.json."""
import json
from pathlib import Path

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs")
J = next(ROOT.glob("2026-11-18_MT4-001*")) / "results_mt4_001.json"
d = json.loads(J.read_text())
e, r = d["eval_table"], d["rand_table"]
main = sorted({k.split("|")[0] for k in e if not k.startswith("Ctrl")})
tfs = ["5m", "15m", "30m", "60m", "240m", "1d"]
xs, ys, cells = [], [], []
for u in ["XAUUSD", "OILUSD", "USDCNH"]:
    for tf in tfs:
        ra = r.get(f"{u}|{tf}", {}).get("net2t_avg_med")
        vals = [e[f"{s}|{u}|{tf}"]["Full"]["net2t"]["avg_r"] for s in main
                if e.get(f"{s}|{u}|{tf}", {}).get("Full", {}).get("n_trades", 0) >= 20]
        if ra is None or not vals:
            continue
        m = float(np.median(vals))
        xs.append(ra); ys.append(m)
        cells.append({"sym": u, "tf": tf, "rand_avg": ra, "median_strat_avg": m,
                      "beat_rand": sum(v > ra for v in vals), "n": len(vals)})
out = {"source_sha_hint": d.get("script_sha256"), "corr": float(np.corrcoef(xs, ys)[0, 1]), "cells": cells,
       "beat_total": sum(c["beat_rand"] for c in cells), "n_total": sum(c["n"] for c in cells)}
for k in ["ZP_SubV_Skip510|XAUUSD|30m", "ZP_SubV_Skip510|OILUSD|30m", "M_Fan_Onset|XAUUSD|60m",
          "M_Fan_Onset|OILUSD|60m", "U3_Wave_Tiered|XAUUSD|60m", "U3_Wave_Tiered|OILUSD|60m"]:
    out[k] = {p: (e[k][p].get("n_trades"), e[k][p].get("net2t", {}).get("sum_r"), e[k][p].get("net2t", {}).get("profit_factor"))
              for p in ("Full", "H3", "C1")}
print(json.dumps(out, ensure_ascii=False, indent=1))
