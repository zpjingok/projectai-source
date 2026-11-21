"""Run 38 follow-up: ZPJ's good / doubtful / bad marks on 25 Type-B entries (6 from run 37 + 19 from label_b.html).

Test (stated in chat BEFORE the 19 new marks came back, from the first 6): good entries have
  H1 MA10 not far ahead of MA20 (lead10_20 lower)   H2 a longer counter-side wick (wick higher)
  H3 close not yet far past MA20 (dist20 lower).
These are checked on the 19 new marks only (the 6 that suggested them are excluded).
Exploratory (taken from his words on these same charts, so not a test): MA10 and MA20 sloping the same way,
MA5 turned, push-bar body size, trade-side wick, how far price already ran off the pullback extreme, pullback depth.
AUC = P(a good entry has the higher value); 0.5 = no difference. Writes labels_check.json + prints a table."""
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

HYP = {"lead10_20": -1, "wick": +1, "dist20": -1}          # expected sign for 'good'
EXTRA = ["agree10_20", "ma5_slope", "ma5_turned", "body", "trend_wick", "released", "pull_depth", "pull_vs60"]
LAB = {**R38.LAB, "agree10_20": "MA10 和 MA20 都顺势（取小的斜率）", "ma5_slope": "MA5 斜率（顺势 +）",
       "ma5_turned": "MA5 近 5 根刚拐向顺势（是=1）", "body": "推力 K 实体（u）", "trend_wick": "推力 K 顺势那头的影线占整根",
       "released": "已经从回调极点走出多远（u，动能释放）", "pull_depth": "回调最深处离 MA20（u）", "pull_vs60": "回调最深处离 MA60（u）"}


def extra(d, s, i):
    u = d["u"][i]
    M = {p: s * d["ma"][p] for p in (5, 10, 20, 60)}
    sl3 = lambda p, t: (M[p][t] - M[p][t - 3]) / 3
    fav = d["H"] if s > 0 else -d["L"]
    adv = d["L"] if s > 0 else -d["H"]
    C, O = s * d["C"][i], s * d["O"][i]
    rng = d["H"][i] - d["L"][i]
    tw = (d["H"][i] - max(d["O"][i], d["C"][i])) if s > 0 else (min(d["O"][i], d["C"][i]) - d["L"][i])
    v5 = [M[5][t] - M[5][t - 1] for t in range(i - 5, i + 1)]
    return {"agree10_20": min(sl3(10, i), sl3(20, i)) / u, "ma5_slope": v5[-1] / u,
            "ma5_turned": float(v5[-1] > 0 and min(v5[:-1]) <= 0), "body": (C - O) / u,
            "trend_wick": tw / rng if rng > 0 else np.nan,
            "released": (C - np.min(adv[i - 9:i + 1])) / u,
            "pull_depth": float(np.min(adv[i - 15:i] - M[20][i - 15:i]) / u),
            "pull_vs60": float(np.min(adv[i - 15:i] - M[60][i - 15:i]) / u)}


def auc(good, other):
    g, o = np.asarray(good, float), np.asarray(other, float)
    g, o = g[np.isfinite(g)], o[np.isfinite(o)]
    if not len(g) or not len(o):
        return float("nan")
    return float(np.mean([(x > y) + 0.5 * (x == y) for x in g for y in o]))


def main():
    res = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    rows = {(r["id"], r["cid"]): r for r in res["rows"]}
    old = json.loads((HERE.parent / "2026-11-06_37_sample_process_types_claude" / "zpj_feedback_20261106.json").read_text(encoding="utf-8"))
    new = json.loads((HERE / "zpj_labels_20261106.json").read_text(encoding="utf-8"))
    lab = []
    for x in old["labels"]:
        lab.append((x["id"], x["contract_id"], "good" if x["verdict"] == "good" else "not", "old"))
    for x in new["labels"]:
        sid, sym = x["key"].split()[:2]
        lab.append((sid, "tianqin:" + sym, "good" if x["verdict"] == "good" else "not", "new"))
    data = []
    for sid, cid, v, src in lab:
        r = rows[(sid, cid)]
        d = kit.load(cid, r["tf"])
        row = {"id": sid, "tf": r["tf"], "v": v, "src": src, **{k: r[k] for k in R38.FEATS}, **extra(d, r["s"], r["i"])}
        data.append(row)
    out = {"n": {s: {v: sum(1 for x in data if x["src"] == s and x["v"] == v) for v in ("good", "not")} for s in ("old", "new")}, "hyp": {}, "all": {}}
    print("labels:", out["n"])
    print("\n== Pre-stated hints, checked on the 19 NEW marks only ==")
    for k, sign in HYP.items():
        g = [x[k] for x in data if x["src"] == "new" and x["v"] == "good"]
        o = [x[k] for x in data if x["src"] == "new" and x["v"] == "not"]
        a = auc(g, o)
        held = (a > 0.5) if sign > 0 else (a < 0.5)
        out["hyp"][k] = {"auc": a, "good_med": float(np.nanmedian(g)), "not_med": float(np.nanmedian(o)), "held": bool(held)}
        print(f"{LAB[k]:40s} AUC {a:.2f} | good median {np.nanmedian(g):+.2f}  not-good median {np.nanmedian(o):+.2f}  -> {'holds' if held else 'does NOT hold'}")
    print("\n== All 25 marks, every quantity (exploratory) ==")
    for k in R38.FEATS + EXTRA:
        g = [x[k] for x in data if x["v"] == "good"]
        o = [x[k] for x in data if x["v"] == "not"]
        a = auc(g, o)
        out["all"][k] = {"auc": a, "good_med": float(np.nanmedian(g)), "not_med": float(np.nanmedian(o))}
    for k, v in sorted(out["all"].items(), key=lambda kv: -abs(kv[1]["auc"] - 0.5)):
        print(f"{LAB[k]:40s} AUC {v['auc']:.2f} | good {v['good_med']:+.2f}  not {v['not_med']:+.2f}")
    print("\n== per chart ==")
    for x in sorted(data, key=lambda x: (x["v"], x["tf"])):
        print(f"{x['id']} {x['tf']:>4s} {x['v']:4s} {x['src']} | lead10_20 {x['lead10_20']:+.2f} agree {x['agree10_20']:+.2f} "
              f"wick {x['wick']:.2f} twick {x['trend_wick']:.2f} dist20 {x['dist20']:+.2f} body {x['body']:+.2f} "
              f"released {x['released']:.2f} pull20 {x['pull_depth']:+.2f} pull60 {x['pull_vs60']:+.2f} ma5 {x['ma5_slope']:+.2f}")
    out["rows"] = data
    (HERE / "labels_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
