"""Run 38: the PROCESS of MA20 closing in on MA35 (ZPJ 2026-11-06: "要研究收拢的过程，有的时候收拢是 ok 的，有的时候是劣性的").

Gap g = MA20 - MA35, direction-adjusted, in u of the drawn bar t. Bars <= t only. Brainstorm -> chosen descriptors:
  kinematics of the gap      gap_now g(t); gap_speed g(t)-g(t-5); gap_brake = (g(t)-g(t-5)) - (g(t-5)-g(t-10))
                             (> 0 = the closing-in is slowing down)
  who is moving              ma35_push = MA35 slope over the last 10 bars (MA35 still advancing with the trade = the slow
                             line catching up); ma20_low = lowest MA20 3-bar slope in the last 10 bars (did MA20 turn against?)
  hold-still arithmetic      gap_hold5 = change of g over the next 5 bars IF price just holds at this close; the closes that
                             drop out of MA20/MA35 are already known, so this is arithmetic at t (> 0 = gap re-opens)
  price vs MA35              p35_min = lowest (pullback extreme - MA35) over the last 10 bars (did price break MA35?)
  how close it came          gap_min = smallest g over the last 20 bars
Design on the 25 marks already in (labels_check.json), exploratory.
Claude's first guess (benign = slowing, re-opens if price holds) was WRONG on the design set: good entries close in FASTER,
not braking (gap_speed AUC 0.32, gap_brake 0.24, gap_hold5 0.28), from a WIDE gap that never got thin (gap_now 0.77,
gap_min 0.76), with MA35 still advancing (ma35_push 0.69). Doubtful/bad = the gap was already thin (MA20 lying on MA35).
PREDICTION for batch 2, fixed from the design set BEFORE ZPJ's batch-2 marks (sign = direction for 'good'):
  SIGNED below; benign = mean signed rank of those within batch 2.
Proposed reading (Claude's): a descriptor 'holds' if AUC >= 0.65 in the predicted direction on batch 2.
Writes convergence.json + prints."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("run38", HERE / "study.py")
R38 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R38)
kit = R38.kit
DESC = ["gap_now", "gap_speed", "gap_brake", "ma35_push", "ma20_low", "gap_hold5", "p35_min", "gap_min"]
SIGNED = {"gap_now": +1, "gap_min": +1, "ma35_push": +1, "gap_speed": -1, "gap_brake": -1}


def hold_ma(Cs, i, p, k):
    """MA_p at bar i+k if the next k closes all equal Cs[i] (s-signed closes)."""
    kept = Cs[i - p + 1 + k:i + 1]
    return (kept.sum() + k * Cs[i]) / p


def desc(d, s, i):
    u = d["u"][i]
    Cs = s * d["C"]
    m20, m35 = s * d["ma"][20], s * d["ma"][35]
    g = (m20 - m35) / u
    sl3 = lambda m, t: (m[t] - m[t - 3]) / 3 / u
    adv = d["L"] if s > 0 else -d["H"]
    g_hold = (hold_ma(Cs, i, 20, 5) - hold_ma(Cs, i, 35, 5)) / u
    return {"gap_now": g[i], "gap_speed": g[i] - g[i - 5], "gap_brake": (g[i] - g[i - 5]) - (g[i - 5] - g[i - 10]),
            "ma35_push": (m35[i] - m35[i - 10]) / 10 / u, "ma20_low": min(sl3(m20, t) for t in range(i - 9, i + 1)),
            "gap_hold5": g_hold - g[i], "p35_min": float(np.min(adv[i - 9:i + 1] - m35[i - 9:i + 1]) / u),
            "gap_min": float(np.min(g[i - 19:i + 1]))}


def auc(g, o):
    g, o = np.asarray(g, float), np.asarray(o, float)
    return float(np.mean([(x > y) + 0.5 * (x == y) for x in g for y in o])) if len(g) and len(o) else float("nan")


def main():
    res = {(r["id"], r["cid"]): r for r in json.loads((HERE / "results.json").read_text(encoding="utf-8"))["rows"]}
    marked = json.loads((HERE / "labels_check.json").read_text(encoding="utf-8"))["rows"]
    by_id = {}
    for r in res.values():
        by_id.setdefault(r["id"], []).append(r)
    out = {"design_25": [], "batch2": []}
    for x in marked:
        r = next(rr for rr in by_id[x["id"]] if rr["tf"] == x["tf"])
        d = kit.load(r["cid"], r["tf"])
        out["design_25"].append({"id": x["id"], "tf": x["tf"], "v": x["v"], **desc(d, r["s"], r["i"])})
    b2 = json.loads((HERE / "batch2_set.json").read_text(encoding="utf-8"))["set"]
    for x in b2:
        r = res[(x["id"], x["cid"])]
        d = kit.load(r["cid"], r["tf"])
        out["batch2"].append({"key": x["key"], "type": x["type"], **desc(d, r["s"], r["i"])})
    out["prediction"] = {"direction_for_good": SIGNED, "benign_score": "mean signed rank of " + ", ".join(SIGNED) + " within batch 2",
                         "holds_if": "AUC >= 0.65 in the predicted direction on batch 2 (Claude's proposal)",
                         "first_guess_wrong_on_design": "good = closing-in slowing / re-opens if price holds (gap_brake, gap_hold5 higher)"}
    rows = out["design_25"]
    print("design set (25 marks, exploratory):")
    for k in DESC:
        g = [r[k] for r in rows if r["v"] == "good"]
        o = [r[k] for r in rows if r["v"] == "not"]
        print(f"  {k:10s} AUC {auc(g, o):.2f} | good median {np.median(g):+.3f}  not {np.median(o):+.3f}")
    ranks = np.mean([np.argsort(np.argsort([sg * r[k] for r in rows])) for k, sg in SIGNED.items()], 0)
    print(f"  benign score AUC {auc(ranks[[r['v'] == 'good' for r in rows]], ranks[[r['v'] != 'good' for r in rows]]):.2f}")
    (HERE / "convergence.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
