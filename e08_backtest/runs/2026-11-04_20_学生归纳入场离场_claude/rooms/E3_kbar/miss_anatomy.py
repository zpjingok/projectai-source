"""Descriptive (not a score trial): for samples whose pullback bottom pierced MA20 by > 1u (the main miss type),
which MA did the deepest bar sit nearest to, and which MAs did ZPJ tag as pullback_end_evidence? Bars <= t only."""
import collections
import sys
import warnings

import numpy as np

sys.path.insert(0, "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E3_kbar")
from common import kit, sample_table  # noqa: E402
import score  # noqa: E402

warnings.filterwarnings("ignore")
near = collections.Counter(); tag = collections.Counter(); n = 0; tot = 0
for r in sample_table():
    d = kit.load(r["contract_id"], r["tf"]); s = r["s"]; t = r["idx"]
    comp = score.components(d, s)
    tot += 1
    if not (comp["base"][t] < -1.0):
        continue
    n += 1
    h = d["H"] if s > 0 else -d["L"]; l = d["L"] if s > 0 else -d["H"]
    j = t - score.W + int(np.argmax(h[t - score.W:t]))
    k = j + int(np.nanargmin(l[j:t + 1] - s * d["ma"][20][j:t + 1]))
    dist = {p: abs(l[k] - s * d["ma"][p][k]) / d["u"][t] for p in (35, 50, 60, 120, 168) if not np.isnan(d["ma"][p][k])}
    if dist:
        p = min(dist, key=dist.get); near[(p, dist[p] < 0.5)] += 1
    for m in r["raw"].get("ma_segments") or []:
        if m.get("semantic_role") == "pullback_end_evidence":
            tag[m["period"]] += 1
print(f"samples with MA20 pierced >1u: {n}/{tot}")
print("nearest slower MA at deepest bar (period, within 0.5u):", sorted(near.items()))
print("ZPJ pullback_end_evidence tags among them:", sorted(tag.items()))
