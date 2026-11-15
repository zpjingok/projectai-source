"""Run 96 route B: danger K / exit K (STR-V2-0013). Mirrored to the POSITION direction (all read as holding a long),
so a danger bar is a bearish ("counter") bar. Most boxes = a run of with-position bars + the first counter bar.
Features are measured at the box's last bar (the decision bar) and on the run before it, plus MA dynamics.
Comparison windows: same chart, same box length, last bar a counter bar whose body/ATR is within +-25%.
Two comparisons: all such windows, and only those "in trend" (bar before above MA20 and MA20 rising) — the second
answers "which counter bars inside a trend does ZPJ call dangerous".
Also checks ZPJ's two written notes: (1) a danger K is a good K of the opposite direction; (2) one big counter bar,
then 3~4 bars to give it back. Recognition only, no P&L. Writes route_exit.json.
"""
import json

import numpy as np

import induce
import lib
import records

FLAGS = {"opp_shape", "x_below_prev_low", "below5", "below10", "at_high20", "fan", "first_counter", "box_is_leg"}
FEATS = ["x_R1", "x_R4", "opp_shape", "run", "leg_gain", "giveback", "max_body_run", "last_run_body", "x_vs_run",
         "ext5", "ext20", "hi_ext20", "x_below_prev_low", "x_close_ma5", "below5", "below10", "close_above_ma",
         "at_high20", "prev_upper_wick", "fan", "slope5", "slope10", "slope20", "acc5", "gap510", "dgap510",
         "gap1020", "dgap1020"]
BOX = ["b_net", "first_counter", "up_share", "box_is_leg"]


def xfeats(a, e, O, H, L, C, atr, ma):
    if e < 45 or a < 25:
        return None
    A = atr[e - 1]
    r = H[e] - L[e]
    if not (np.isfinite(A) and A > 0 and r > 0) or C[e] >= O[e]:
        return None
    f = {"x_body": (O[e] - C[e]) / A, "x_R1": (H[e] - O[e]) / r, "x_R4": (C[e] - L[e]) / r}
    f["opp_shape"] = float(0.1 <= f["x_R1"] <= 0.5 and 0 < f["x_R4"] <= 0.10)   # H-19 shape, opposite direction
    run = 0
    while e - 1 - run >= 0 and C[e - 1 - run] > O[e - 1 - run]:
        run += 1
    i0 = e - run
    hmax, lmin = H[i0:e + 1].max(), L[i0:e + 1].min()
    bodies = (C[i0:e] - O[i0:e]) / A if run else np.array([0.0])
    f.update({"run": float(run), "leg_gain": (hmax - O[i0]) / A, "giveback": (hmax - C[e]) / max(hmax - lmin, 1e-9),
              "max_body_run": float(bodies.max()), "last_run_body": (C[e - 1] - O[e - 1]) / A,
              "x_vs_run": f["x_body"] / max(float(bodies.mean()), 0.05) if run else np.nan,
              "ext5": (C[e - 1] - ma[5][e - 1]) / A, "ext20": (C[e - 1] - ma[20][e - 1]) / A,
              "hi_ext20": (hmax - ma[20][e]) / A, "x_below_prev_low": float(C[e] < L[e - 1]),
              "x_close_ma5": (C[e] - ma[5][e]) / A, "below5": float(C[e] < ma[5][e]), "below10": float(C[e] < ma[10][e]),
              "close_above_ma": float(sum(C[e] > ma[p][e] for p in (5, 10, 20))),
              "at_high20": float(hmax >= H[e - 20:e + 1].max()),
              "prev_upper_wick": (H[e - 1] - max(O[e - 1], C[e - 1])) / max(H[e - 1] - L[e - 1], 1e-9),
              "fan": float(ma[5][e] > ma[10][e] > ma[20][e])})
    f.update({k: v for k, v in lib.ma_dynamics(a, e, ma, A).items() if k != "slope5_pre"})
    f["slope20"] = (ma[20][e] - ma[20][e - 3]) / A
    if e > a:
        f.update({"b_net": (C[e] - O[a]) / A, "first_counter": float(C[a] < O[a]),
                  "up_share": float(np.mean(C[a:e] > O[a:e])), "box_is_leg": float(a in (i0, i0 - 1))})
    return {k: float(v) for k, v in f.items() if np.isfinite(v)}


def main():
    S = lib.load_study("STR-V2-0013", "exit_candles")
    recs, skipped = records.build(S, xfeats, "x_body")
    used = {r["full_id"] for r in recs}
    not_counter = []
    for s in S:
        O, H, L, C, M = lib.mirrored(s["_ch"], s["d"])
        if C[s["e"]] >= O[s["e"]]:
            not_counter.append(s["full_id"])
    # ZPJ note 2: big counter bar first, then several bars to give it back (box net about flat)
    slow = []
    for s in S:
        O, H, L, C, M = lib.mirrored(s["_ch"], s["d"])
        A = s["_ch"]["atr"][s["a"] - 1]
        if s["n"] >= 3 and (O[s["a"]] - C[s["a"]]) / A >= 0.7 and abs(C[s["e"]] - O[s["a"]]) / A <= 0.6:
            slow.append(s["full_id"])
    in_trend = lambda c: (c["ext20"] > 0) & (c["slope20"] > 0)
    classes = {
        "全部（最后一根是逆向 K）· 对照 = 所有同大小逆向 K": (lambda r: True, None, FEATS),
        "全部 · 对照只取趋势里的（前一根在 MA20 顺势侧且 MA20 顺势）": (lambda r: True, in_trend, FEATS),
        "K>3 · 对照 = 所有": (lambda r: r["n"] >= 4, None, FEATS + BOX),
        "K>3 · 对照只取趋势里的": (lambda r: r["n"] >= 4, in_trend, FEATS + BOX),
    }
    out = {"study": "STR-V2-0013", "samples": len(S), "used": len(recs), "skipped": skipped,
           "last_bar_not_counter": not_counter, "note2_big_counter_then_slow_giveback": slow,
           "ctrl_source": {k: sum(r["ctrl_source"] == k for r in recs) for k in ("chart", "continuous")},
           "tag_counts_all": {}, "classes": {}}
    for s in S:
        out["tag_counts_all"][lib.kgroup(s["n"])] = out["tag_counts_all"].get(lib.kgroup(s["n"]), 0) + 1
    for name, (sel, flt, feats) in classes.items():
        rs = records.restrict([r for r in recs if sel(r)], flt)
        res = induce.run_class(rs, feats, FLAGS)
        res["table"] = records.table(rs, feats)
        res["fixed"] = {}
        for label, conds in {
            "note 1: counter bar has the opposite good-K shape": [("opp_shape", ">=", 1.0)],
            "first counter bar after >=3 with-position bars": [("run", ">=", 3.0)],
            "run >=3 and leg high = 20-bar high": [("run", ">=", 3.0), ("at_high20", ">=", 1.0)],
            "counter bar closes below the previous bar's low": [("x_below_prev_low", ">=", 1.0)],
            "counter bar closes below MA5": [("below5", ">=", 1.0)],
        }.items():
            s_, c_ = induce.rates(rs, conds)
            res["fixed"][label] = {"sample": s_, "ctrl": c_}
        out["classes"][name] = res
    out["records"] = [records.public(r) for r in recs]
    (lib.HERE / "route_exit.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("used", out["used"], "of", out["samples"], skipped, out["ctrl_source"])
    print("last bar not counter:", not_counter)
    print("note 2 (big counter first, flat box):", slow)
    for name, res in out["classes"].items():
        print(f"\n== {name}: n {res['n']} events {res.get('events')}")
        for p in res.get("path", []):
            print(f"   + {p['cond'][0]} {p['cond'][1]} {p['cond'][2]}  -> sample {p['sample']:.0%} vs ctrl {p['ctrl']:.1%}")
        cv = res.get("left_one_underlying_out")
        if cv:
            print(f"   left-out: sample {cv['sample']:.0%} vs ctrl {cv['ctrl']:.1%}  picked {cv['picked']}")
        for k, v in res.get("fixed", {}).items():
            print(f"   [fixed] {k}: {v['sample']:.0%} vs {v['ctrl']:.1%}")
        for q, v in res["table"].items():
            z = (v["u"] or {}).get("z_event")
            if z is not None and abs(z) >= 2.5:
                print(f"   {q:18s} med {v['sample_med']:.2f} vs {v['ctrl_med']:.2f}  mean {v['sample_mean']:.2f} vs {v['ctrl_mean']:.2f}  z {z:+.1f}")


if __name__ == "__main__":
    main()
