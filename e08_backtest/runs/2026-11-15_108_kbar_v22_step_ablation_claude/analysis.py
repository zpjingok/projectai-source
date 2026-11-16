"""Run 108 analysis on step_ablation.json (no recomputation of recognizers):
- event-cluster bootstrap (B=2000) of M6 lift per variant and of the paired lift / coverage difference vs v2.2;
- where the judgment points lost by Step 5 fired (offsets J-2..J+2) under v2.2-minus-Step-5.
Output: analysis.json
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "step_ablation.json").read_text(encoding="utf-8"))
B = d["partB_STR-V2-0012"]
pp, meta = B["per_point"], B["point_meta"]
ids = sorted(pp)
ev = sorted({meta[i]["event"] for i in ids})
ev_idx = {e: k for k, e in enumerate(ev)}
by_ev = defaultdict(list)
for k, i in enumerate(ids):
    by_ev[ev_idx[meta[i]["event"]]].append(k)
REF = "S6_v2.2_fast_ma_up"
variants = [v for v in pp[ids[0]] if v != "Base_Skeleton_5Pairs"]
H = {v: np.array([pp[i][v][0] for i in ids], float) for v in pp[ids[0]]}
R = {v: np.array([pp[i][v][1] for i in ids], float) for v in pp[ids[0]]}
rng = np.random.default_rng(108)
NB = 2000
draws = []
for _ in range(NB):
    pick = rng.integers(0, len(ev), len(ev))
    w = np.zeros(len(ids))
    for e in pick:
        w[by_ev[e]] += 1
    draws.append(w)
draws = np.array(draws)


def lift(v, w):
    return (w @ H[v]) / (w @ R[v])


out = {"n_points": len(ids), "n_events": len(ev), "B": NB, "lift": {}}
for v in pp[ids[0]]:
    pt = float(H[v].mean() / R[v].mean())
    bs = np.array([lift(v, w) for w in draws])
    row = {"hit": int(H[v].sum()), "lift": round(pt, 3), "lift_ci95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)]}
    ref = "Konly_" + REF if v.startswith("Konly_") else REF
    if v != ref and v != "Base_Skeleton_5Pairs":
        bref = np.array([lift(ref, w) for w in draws])
        dl = bs - bref
        dc = np.array([(w @ H[v] - w @ H[ref]) / w.sum() for w in draws])
        row.update({"vs": ref, "d_lift": round(pt - float(H[ref].mean() / R[ref].mean()), 3),
                    "d_lift_ci95": [round(float(np.percentile(dl, 2.5)), 3), round(float(np.percentile(dl, 97.5)), 3)],
                    "d_lift_z": round(float((pt - H[ref].mean() / R[ref].mean()) / np.std(dl, ddof=1)), 2),
                    "d_hits": int(H[v].sum() - H[ref].sum()),
                    "d_coverage_ci95": [round(float(np.percentile(dc, 2.5)), 4), round(float(np.percentile(dc, 97.5)), 4)]})
    out["lift"][v] = row

# where did the Step-5 losses fire?
for pre, a, b in (("", "v2.2_minus_S5", REF), ("", "S4_no_ma5_cap", "S5_no_climax"), ("Konly_", "Konly_S4_no_ma5_cap", "Konly_S5_no_climax")):
    lost = [i for i in ids if pp[i][a][0] and not pp[i][b][0]]
    kinds = Counter()
    rows = []
    for i in lost:
        offs = pp[i][a][2]
        kind = "fires_at_J" if 0 in offs else ("only_after_J" if all(o > 0 for o in offs) else ("only_before_J" if all(o < 0 for o in offs) else "before_and_after_J"))
        kinds[kind] += 1
        rows.append({"id": i, "tf": meta[i]["tf"], "offsets": offs, "kind": kind})
    out[f"lost_{a}_to_{b}"] = {"n": len(lost), "n_events": len({meta[i]["event"] for i in lost}), "kinds": dict(kinds),
                                "tf": dict(Counter(meta[i]["tf"] for i in lost)), "rows": rows}
# for reference: offset mix of all v2.2 hits and of all v2.2-minus-S5 hits
for v in (REF, "v2.2_minus_S5", "S0_v1"):
    hits = [i for i in ids if pp[i][v][0]]
    out[f"offset_mix_{v}"] = dict(Counter("at_J" if 0 in pp[i][v][2] else ("after_only" if all(o > 0 for o in pp[i][v][2]) else "before_or_mixed") for i in hits))
(HERE / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
for v, r in out["lift"].items():
    print(v, r)
for k, v in out.items():
    if k.startswith("lost_") or k.startswith("offset_mix"):
        print(k, {kk: vv for kk, vv in v.items() if kk != "rows"} if isinstance(v, dict) and "rows" in v else v)
