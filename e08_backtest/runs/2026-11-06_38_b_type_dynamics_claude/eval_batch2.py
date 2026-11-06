"""Run 38: score the predictions fixed BEFORE ZPJ's batch-2 marks (batch2_set.json, convergence.json) on those marks.

Predictions: P1 good has the larger MA20-MA35 gap (gap20_35, the 'wide/narrow' halves); P2 pullback low vs MA60 higher;
P3 convergence descriptors in the signed directions of convergence.json and their mean-rank 'benign' score.
Proposed reading (Claude's): holds if AUC >= 0.65 in the predicted direction. good vs (doubtful + bad).
Writes eval_batch2.json + prints."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def auc(g, o):
    g, o = np.asarray(g, float), np.asarray(o, float)
    return float(np.mean([(x > y) + 0.5 * (x == y) for x in g for y in o])) if len(g) and len(o) else float("nan")


def main():
    lab = {x["key"]: x["verdict"] for x in json.loads((HERE / "zpj_labels_batch2_20261106.json").read_text(encoding="utf-8"))["labels"]}
    s2 = {x["key"]: x for x in json.loads((HERE / "batch2_set.json").read_text(encoding="utf-8"))["set"]}
    cv = json.loads((HERE / "convergence.json").read_text(encoding="utf-8"))
    signed = cv["prediction"]["direction_for_good"]
    conv = {x["key"]: x for x in cv["batch2"]}
    keys = [k for k in s2 if k in lab]
    good = np.array([lab[k] == "good" for k in keys])
    out = {"n_good": int(good.sum()), "n_not": int((~good).sum()), "tests": {}}
    print(f"batch 2: {good.sum()} good / {(~good).sum()} doubtful-or-bad")

    def test(name, vals, sign):
        v = np.array(vals, float) * sign
        a = auc(v[good], v[~good])
        out["tests"][name] = {"auc": a, "holds": bool(a >= 0.65)}
        print(f"  {name:34s} AUC {a:.2f}  -> {'holds' if a >= 0.65 else 'does not hold'}")

    test("P1 MA20-MA35 gap (static)", [s2[k]["gap20_35"] for k in keys], +1)
    half = np.array([s2[k]["half"] == "wide" for k in keys])
    print(f"     wide half: {good[half].sum()}/{half.sum()} good · narrow half: {good[~half].sum()}/{(~half).sum()} good")
    out["halves"] = {"wide_good": int(good[half].sum()), "wide_n": int(half.sum()), "narrow_good": int(good[~half].sum()), "narrow_n": int((~half).sum())}
    test("P2 pullback low vs MA60", [s2[k]["pull_vs60"] for k in keys], +1)
    for d, sg in signed.items():
        test(f"P3 {d}", [conv[k][d] for k in keys], sg)
    ranks = np.mean([np.argsort(np.argsort([sg * conv[k][d] for k in keys])) for d, sg in signed.items()], 0)
    test("P3 benign score (5 combined)", ranks, +1)
    print("  per type (good / n):", {t: f"{int(sum(good[i] for i, k in enumerate(keys) if s2[k]['type'] == t))}/"
                                       f"{sum(1 for k in keys if s2[k]['type'] == t)}" for t in "ABC"})
    out["per_chart"] = [{"key": k, "verdict": lab[k], "type": s2[k]["type"], "half": s2[k]["half"], "gap20_35": s2[k]["gap20_35"],
                         **{d: conv[k][d] for d in signed}} for k in keys]
    for r in sorted(out["per_chart"], key=lambda r: -r["gap20_35"]):
        print(f"   {r['key'][:40]:40s} {r['type']} {r['verdict']:8s} gap {r['gap20_35']:+.2f} min {r['gap_min']:+.2f} "
              f"speed {r['gap_speed']:+.2f} ma35 {r['ma35_push']:+.3f}")
    (HERE / "eval_batch2.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
