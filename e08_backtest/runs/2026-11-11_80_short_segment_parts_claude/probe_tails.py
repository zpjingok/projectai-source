#!/usr/bin/env python3
"""Run 80 (Claude), after-the-fact probe (NOT pre-registered): where does the profit of the three cheapest
symbols come from? Reads trades.csv, writes probe_tails.json. Fast exit, net of fee x1.03 + 1 tick."""
import csv
import json
import statistics as S
from pathlib import Path

HERE = Path(__file__).resolve().parent
rows = [r for r in csv.DictReader((HERE / "trades.csv").open(encoding="utf-8")) if r["fast_r"] not in ("", "None")]
for r in rows:
    r["n1"] = float(r["fast_r"]) - float(r["c1"])
    r["gross"] = float(r["fast_r"])
CHEAP = ("SHFE.sn", "GFEX.lc", "INE.sc")


def rep(sel):
    v = sorted(r["n1"] for r in sel); n = len(v); k = max(1, n // 100)
    gap = [r for r in sel if r["fast_why"] == "gap"]
    mid = v[k:-k]
    return {"n": n, "sum": round(sum(v), 1), "mean": round(sum(v) / n, 3), "median": round(S.median(v), 3),
            "win_pct": round(100 * sum(x > 0 for x in v) / n, 1),
            "top1pct_n": k, "top1pct_sum": round(sum(v[-k:]), 1), "bottom1pct_sum": round(sum(v[:k]), 1),
            "max": round(v[-1], 1), "min": round(v[0], 1), "mean_without_top_bottom_1pct": round(sum(mid) / len(mid), 3),
            "adverse_gap_exits": len(gap), "adverse_gap_sum": round(sum(r["n1"] for r in gap), 1),
            "gross_mean": round(sum(r["gross"] for r in sel) / n, 3), "cost_mean": round(sum(float(r["c1"]) for r in sel) / n, 3)}


out = {"cheap3_all": rep([r for r in rows if r["symbol"] in CHEAP]), "other_12": rep([r for r in rows if r["symbol"] not in CHEAP])}
for c in sorted({r["symbol"] for r in rows}):
    out[c] = rep([r for r in rows if r["symbol"] == c])
for tf in ("3m", "5m", "10m", "15m"):
    out[f"cheap3_{tf}"] = rep([r for r in rows if r["symbol"] in CHEAP and r["tf"] == tf])
(HERE / "probe_tails.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
for k, v in out.items():
    print(k, v)
