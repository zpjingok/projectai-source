"""Print group tables from results.json. Usage: show.py group1,group2 [feat1,feat2]"""
import json
import sys
from pathlib import Path

R = json.loads((Path(__file__).resolve().parent / "results.json").read_text())
keys = sys.argv[2].split(",") if len(sys.argv) > 2 else None


def f(v):
    return "NA" if v is None else f"{v:.2f}"


for g in sys.argv[1].split(","):
    G = R["groups"].get(g)
    if not G:
        continue
    print("==", g, G["n"], "events", G["events"], "nbar", G["nbar"], "dir", G["dir"], "match", G["median_n_match"])
    for k in G["vs_all"]:
        if keys and k not in keys:
            continue
        a, m = G["vs_all"][k], G["vs_match"][k]
        if a is None:
            continue
        print(f'  {k:22s} med {f(G["feat_median"][k]):>6} ctrl {f(G["ctrl_median_all"][k]):>6} | '
              f'uAll {f(a["u_event_mean"])} z {f(a["z_event"]):>6} | '
              f'uMatch {f(m and m["u_event_mean"])} z {f(m and m["z_event"]):>6}')
    for k, v in G["binary"].items():
        if keys and k not in keys:
            continue
        print("   bin", k, {a: round(b, 2) for a, b in v.items()})
