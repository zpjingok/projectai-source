"""Run 96 part 1: how ZPJ's K boxes overlap.
(1) inside one study, same chart (same contract + timeframe): identical / nested / partial, and where the smaller
    box sits in the bigger one; (2) inside one study, other timeframes of the same move; (3) between the good-K
    study (entry) and the danger-K study (exit): same underlying, overlapping time, and whether the directions are
    opposite (a danger K against a short = bullish bars = could be a long good K).
Writes overlaps.json. Counting only.
"""
import json
from collections import Counter

import lib

GOOD = lib.load_study("STR-V2-0010", "entry_candles")
DANG = lib.load_study("STR-V2-0013", "exit_candles")


def span(s):
    return s["start"], s["end"] + lib.tf_seconds(s["tf"]) - 1


def overlap(a, b):
    (a0, a1), (b0, b1) = span(a), span(b)
    return a0 <= b1 and b0 <= a1


def same_chart_pairs(S):
    rows = []
    for i, a in enumerate(S):
        for b in S[i + 1:]:
            if a["contract"] != b["contract"] or a["tf"] != b["tf"] or not (a["start"] <= b["end"] and b["start"] <= a["end"]):
                continue
            small, big = (a, b) if a["n"] <= b["n"] else (b, a)
            if a["start"] == b["start"] and a["end"] == b["end"]:
                kind = "identical"
            elif small["start"] >= big["start"] and small["end"] <= big["end"]:
                pos = "ends on the last bar" if small["end"] == big["end"] else \
                      "starts on the first bar" if small["start"] == big["start"] else "in the middle"
                kind = f"nested: small box {pos} of the big box"
            else:
                kind = "partial"
            rows.append({"a": small["full_id"], "b": big["full_id"], "tf": a["tf"], "n_small": small["n"], "n_big": big["n"],
                         "same_direction": a["direction"] == b["direction"], "kind": kind,
                         "tags_small": small["tags"], "tags_big": big["tags"]})
    return rows


def cross_tf_pairs(S):
    rows = []
    for i, a in enumerate(S):
        for b in S[i + 1:]:
            if a["underlying"] == b["underlying"] and a["tf"] != b["tf"] and overlap(a, b):
                rows.append({"a": a["full_id"], "b": b["full_id"], "tfs": f"{a['tf']}+{b['tf']}",
                             "same_direction": a["direction"] == b["direction"]})
    return rows


def cross_study():
    rows = []
    for g in GOOD:
        for x in DANG:
            if g["underlying"] != x["underlying"] or not overlap(g, x):
                continue
            # danger K against a short position = bullish bars; a long good K = bullish bars
            same_side = g["direction"] != x["direction"]
            rows.append({"good": g["full_id"], "danger": x["full_id"], "good_tf": g["tf"], "danger_tf": x["tf"],
                         "same_tf": g["tf"] == x["tf"], "same_contract": g["contract"] == x["contract"],
                         "good_dir": g["direction"], "danger_position_dir": x["direction"],
                         "bars_point_same_way": same_side, "good_tags": g["tags"], "danger_tags": x["tags"],
                         "good_inside_danger": g["start"] >= x["start"] and span(g)[1] <= span(x)[1]})
    return rows


def main():
    out = {}
    for name, S in (("good_k", GOOD), ("danger_k", DANG)):
        sc, ct = same_chart_pairs(S), cross_tf_pairs(S)
        inv = {s["full_id"] for r in sc for s in S if s["full_id"] in (r["a"], r["b"])}
        inv_tf = {x for r in ct for x in (r["a"], r["b"])}
        ev = lib.events(S)
        out[name] = {"samples": len(S), "events": len(set(ev)),
                     "same_chart_pairs": len(sc), "same_chart_kinds": dict(Counter(r["kind"] for r in sc)),
                     "same_chart_opposite_direction": sum(not r["same_direction"] for r in sc),
                     "samples_in_same_chart_overlap": len(inv),
                     "cross_tf_pairs": len(ct), "samples_in_cross_tf_overlap": len(inv_tf),
                     "samples_in_any_overlap": len(inv | inv_tf), "pairs_same_chart": sc, "pairs_cross_tf": ct}
    cs = cross_study()
    out["good_vs_danger"] = {
        "pairs": len(cs), "good_samples": len({r["good"] for r in cs}), "danger_samples": len({r["danger"] for r in cs}),
        "bars_point_same_way": sum(r["bars_point_same_way"] for r in cs),
        "bars_point_opposite": sum(not r["bars_point_same_way"] for r in cs),
        "same_tf": sum(r["same_tf"] for r in cs), "good_inside_danger": sum(r["good_inside_danger"] for r in cs),
        "pairs_list": cs}
    (lib.HERE / "overlaps.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k, v in out.items():
        print(k, {a: b for a, b in v.items() if not isinstance(b, list)})
    for r in out["good_k"]["pairs_same_chart"]:
        print("  good same-chart:", r["a"], r["b"], r["tf"], r["n_small"], r["n_big"], r["kind"], "same dir" if r["same_direction"] else "OPPOSITE")
    for r in out["danger_k"]["pairs_same_chart"]:
        print("  danger same-chart:", r["a"], r["b"], r["tf"], r["n_small"], r["n_big"], r["kind"])
    for r in cs:
        print("  cross:", r["good"], r["good_tf"], r["good_dir"], "|", r["danger"], r["danger_tf"], "pos", r["danger_position_dir"],
              "| same way" if r["bars_point_same_way"] else "| opposite", "| good inside danger" if r["good_inside_danger"] else "")


if __name__ == "__main__":
    main()
