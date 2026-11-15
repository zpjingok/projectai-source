"""Run 96 route A: entry K (good K, STR-V2-0010) by ZPJ's tags as saved on disk (K count; 顶分型 / 底分型 / 顺势K).
Mirrored to the trade direction (all read as longs). Comparison windows: same chart, same box length, last bar a
with-trend bar whose body/ATR is within +-25% (so size itself is not a finding). For each class: feature table,
then a greedy 1~3 condition rule with a leave-one-underlying-out check (induce.py). Recognition only, no P&L.
Writes route_entry.json.
"""
import json

import numpy as np

import induce
import lib
import records
from kgroup_geometry import feats as kfeats

FLAGS = {"fan", "new_high3", "new_high5", "chan_now", "chan_box", "chan_inside", "break_box", "close_above_1", "h19"}
MA_DYN = ["slope5", "slope10", "acc5", "gap510", "dgap510", "gap1020", "dgap1020", "slope5_pre"]   # ZPJ 11-15: K goes with MA dynamics
BASE = MA_DYN + ["t_R1", "t_R4", "fan", "close_above_ma", "slope20", "pre20", "probe", "probe_gap20", "depth20",
        "new_high3", "new_high5", "rebound", "up_run", "close_above_1"]
MULTI = BASE + ["b_body", "b_R1", "b_R4", "dom", "t_share", "counter_share", "break_box"]


def efeats(a, e, O, H, L, C, atr, ma):
    f = kfeats(a, e, O, H, L, C, atr, ma)
    if f is None or f["t_body"] <= 0 or a < 21:
        return None
    A = atr[e - 1]
    f["slope20"] = (ma[20][e] - ma[20][e - 3]) / A                      # MA20 3-bar slope, with trend > 0
    f["pre20"] = (C[a - 1] - ma[20][a - 1]) / A                          # bar before the box vs MA20
    f.update(lib.ma_dynamics(a, e, ma, A))
    gaps = {p: min(L[k] - ma[p][k] for k in range(a, e + 1)) for p in (5, 10, 20)}
    f["probe"] = float(sum(g <= 0 for g in gaps.values()))               # how many of MA5/10/20 the box's counter side reached
    f["probe_gap20"] = gaps[20] / A                                      # counter extreme vs MA20 (<=0 reached it)
    f["depth20"] = (H[a - 20:a].max() - L[a:e + 1].min()) / A            # pullback depth from the 20-bar high before the box
    f["new_high5"] = float(H[e] >= H[e - 4:e + 1].max())
    run = 0
    while e - run >= 0 and C[e - run] > O[e - run]:
        run += 1
    f["up_run"] = float(run)                                             # consecutive with-trend bars ending on the last bar
    m = lib.chan_merge(H, L, e - 30, e)
    f["chan_inside"] = float(any(m[j - 1][2] >= a and m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1]
                                 for j in range(1, len(m) - 1)))         # complete 3-bar fractal inside the box
    return {k: float(v) for k, v in f.items() if np.isfinite(v)}


# Within a structure tag, compare only with windows of the same structure (otherwise the tag's own definition is "found").
CTRL_FILTER = {
    "K1 · 顺势K": lambda c: (c["chan_box"] == 0) & (c["trough_lag"] >= 4),
    "K1 · 无结构标签（回踩后）": lambda c: ~((c["chan_box"] == 0) & (c["trough_lag"] >= 4)),
    "K≥3 · 顶/底分型": lambda c: c["chan_inside"] == 1,
    "K≥2 · 顺势K": lambda c: (c["chan_box"] == 0) & (c["trough_lag"] >= 4),
}
CTRL_NOTE = {"K1 · 顺势K": "对照也只取顺势（框内无分型、10 根内逆向极点在 4 根以前）", "K1 · 无结构标签（回踩后）": "对照也只取非顺势",
             "K≥3 · 顶/底分型": "对照也只取框内有完整分型的", "K≥2 · 顺势K": "对照也只取顺势"}


def main():
    S = lib.load_study("STR-V2-0010", "entry_candles")
    recs, skipped = records.build(S, efeats, "t_body")
    frac = lambda r: any(t in r["struct"] for t in ("顶分型", "底分型"))
    classes = {
        "K1 全部": (lambda r: r["n"] == 1, BASE),
        "K1 · 顺势K": (lambda r: r["n"] == 1 and "顺势K" in r["struct"], BASE),
        "K1 · 无结构标签（回踩后）": (lambda r: r["n"] == 1 and not r["struct"], BASE),
        "K≥3 · 顶/底分型": (lambda r: r["n"] >= 3 and frac(r), MULTI),
        "K≥2 · 顺势K": (lambda r: r["n"] >= 2 and "顺势K" in r["struct"], MULTI),
        "K≥2 全部": (lambda r: r["n"] >= 2, MULTI),
    }
    out = {"study": "STR-V2-0010", "samples": len(S), "used": len(recs), "skipped": skipped,
           "ctrl_source": {k: sum(r["ctrl_source"] == k for r in recs) for k in ("chart", "continuous")},
           "tag_counts_all": {}, "classes": {}}
    for s in S:
        key = f"{lib.kgroup(s['n'])} | {'/'.join(s['struct']) or '(none)'}"
        out["tag_counts_all"][key] = out["tag_counts_all"].get(key, 0) + 1
    for name, (sel, feats) in classes.items():
        rs = [r for r in recs if sel(r)]
        rs = records.restrict(rs, CTRL_FILTER.get(name))
        res = induce.run_class(rs, feats, FLAGS)
        res["ctrl_filter"] = CTRL_NOTE.get(name, "")
        res["table"] = records.table(rs, feats + ["h19"]) if len(rs) >= 5 else {}
        res["fixed"] = {}
        if len(rs) >= 5:
            for label, conds in {"shape (H-19)": [("h19", ">=", 1.0)], "shape + fan": [("h19", ">=", 1.0), ("fan", ">=", 1.0)],
                                 "fan + close beyond MA5/10/20": [("fan", ">=", 1.0), ("close_above_ma", ">=", 3.0)]}.items():
                s, c = induce.rates(rs, conds)
                res["fixed"][label] = {"sample": s, "ctrl": c}
        out["classes"][name] = res
    out["records"] = [records.public(r) for r in recs]
    (lib.HERE / "route_entry.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("used", out["used"], "of", out["samples"], skipped, out["ctrl_source"])
    for name, res in out["classes"].items():
        print(f"\n== {name}: n {res['n']} events {res.get('events')}")
        for p in res.get("path", []):
            print(f"   + {p['cond'][0]} {p['cond'][1]} {p['cond'][2]}  -> sample {p['sample']:.0%} vs ctrl {p['ctrl']:.1%}")
        cv = res.get("left_one_underlying_out")
        if cv:
            print(f"   left-out: sample {cv['sample']:.0%} vs ctrl {cv['ctrl']:.1%}  picked {cv['picked']}")
        for k, v in res.get("fixed", {}).items():
            print(f"   [fixed] {k}: {v['sample']:.0%} vs {v['ctrl']:.1%}")


if __name__ == "__main__":
    main()
