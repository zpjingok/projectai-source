"""Scratch: shape of 0010 highlighted entry_candles (ODD ids only). Bars <= entry bar only."""
import sys
import numpy as np
sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E3_kbar")
from common import kit, sample_table

for r in sample_table():
    if r["study"] != "0010" or r["half"] != "odd" or not r.get("candles"):
        continue
    d = kit.load(r["contract_id"], r["tf"]); s = r["s"]
    a = kit.bar_index(d, r["candles"]["start_time"]); b = r["idx"]
    u = d["u"][b]
    body = [round(float(s * (d["C"][k] - d["O"][k]) / u), 2) for k in range(a - 2, b + 1)]
    m20 = [round(float(s * (min(d["L"][k], d["H"][k]) if s < 0 else d["L"][k]) - s * d["ma"][20][k]) / u, 2) if s > 0
           else round(float((s * d["H"][k] - s * d["ma"][20][k]) / u), 2) for k in range(a - 2, b + 1)]
    m10 = [round(float((d["L"][k] - d["ma"][10][k]) / u) if s > 0 else float((d["ma"][10][k] - d["H"][k]) / u), 2) for k in range(a - 2, b + 1)]
    print(r["id"], r["tf"], "s", s, "len", b - a + 1, "bodies(2 pre + combo)", body, "| low-MA20", m20, "| low-MA10", m10)
