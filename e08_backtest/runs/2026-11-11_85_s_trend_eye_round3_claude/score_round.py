#!/usr/bin/env python3
"""Run 84 (Claude; same as Run 83 score_round.py but reports the fit rate per rule group): score one round of ZPJ's eye labels against the hidden key. Not a backtest.
Usage: score_round.py <round number>. Reads roundN_labels.txt (his pasted text) + roundN_key.json, adds the bulge
numbers from Run 81 trades.csv, writes roundN_score.json and appends to knowledge/s_trend_eye_labels.jsonl (once per tag)."""
from __future__ import annotations

import csv
import json
import statistics as S
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1
V = {"符合": "fit", "不符合": "nofit", "不确定": "unsure", "（没选）": None}

labels = {}
for line in (HERE / f"round{N}_labels.txt").read_text(encoding="utf-8").splitlines():
    p = [x.strip() for x in line.split("|")]
    if len(p) < 4 or not p[0].startswith(f"R{N}-"):
        continue
    lab = {"verdict": V.get(p[1]), "reasons": [] if p[2] in ("-", "") else [x.strip() for x in p[2].split("、")], "note": "" if p[-1] == "-" else p[-1]}
    if len(p) >= 6:   # round 3 on: the bulge pair and the marked bulge range (bar offsets from the entry bar)
        bp, bd = p[3].replace("鼓包线对", "").strip(), p[4].replace("鼓包范围", "").strip()
        lab["bulge_pair"] = None if bp == "-" else bp
        lab["bulge_band"] = None if bd == "-" else [int(x) for x in bd.split("~")]
    labels[p[0]] = lab

key = json.loads((HERE / f"round{N}_key.json").read_text(encoding="utf-8"))["items"]
extra = {}
for r in csv.DictReader((HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude" / "trades.csv").open(encoding="utf-8")):
    if r["src"] == "N":
        extra[(r["symbol"], r["tf"], int(float(r["idx"])))] = {k: (float(r[k]) if r[k] not in ("", "None") else None) for k in ("peak_gap", "gap_now", "pb_len", "body", "stop_atr")} | {"trig": r["trig"]}
rows = []
for k in key:
    lab = labels.get(k["tag"])
    if lab:
        rows.append({**extra.get((k["symbol"], k["tf"], k["idx"]), {}), **k, **lab})

fit = [r for r in rows if r["verdict"] == "fit"]; nof = [r for r in rows if r["verdict"] == "nofit"]


def rate(sel):
    j = [r for r in sel if r["verdict"] in ("fit", "nofit")]
    return {"judged": len(j), "fit": sum(r["verdict"] == "fit" for r in j), "fit_pct": round(100 * sum(r["verdict"] == "fit" for r in j) / len(j), 1) if j else None}


def med(sel, f):
    v = [r[f] for r in sel if r.get(f) is not None]
    return round(S.median(v), 3) if v else None


def share(sel, f, val="True"):
    v = [r for r in sel if r.get(f) not in (None, "", "None")]
    return round(100 * sum(str(r[f]) == val for r in v) / len(v), 1) if v else None


score = {"round": N, "labelled": len(rows), "verdicts": dict(Counter(str(r["verdict"]) for r in rows)),
         "by_rule": {g: rate([r for r in rows if r["rule_says"] == g]) for g in sorted({r["rule_says"] for r in rows})},
         "by_pair": {p: rate([r for r in rows if r["pair"] == p]) for p in sorted({r["pair"] for r in rows})},
         "by_tf": {t: rate([r for r in rows if r["tf"] == t]) for t in sorted({r["tf"] for r in rows})},
         "reasons": dict(Counter(x for r in rows for x in r["reasons"]).most_common()),
         "feature_medians": {f: {"fit": med(fit, f), "nofit": med(nof, f)} for f in ("age", "K", "vf", "flips", "peak_gap", "gap_now", "pb_len", "body", "stop_atr")},
         "feature_shares_pct": {f: {"fit": share(fit, f), "nofit": share(nof, f)} for f in ("shorter_with", "longer_with", "chase")},
         "by_reason_features": {}, "outcome_hidden_until_now": {}}
for reason, f in (("没有鼓包", "peak_gap"), ("没有鼓包", "gap_now"), ("回调时慢线减缓", "K"), ("快线走平没拐头", "vf"), ("走了太久", "age"), ("弧度不连贯", "flips"), ("追大 K", "body")):
    a = [r for r in rows if reason in r["reasons"]]; b = [r for r in rows if reason not in r["reasons"]]
    score["by_reason_features"][f"{reason} → {f}"] = {"n_with_reason": len(a), "median_with": med(a, f), "median_without": med(b, f), "values_with": sorted(round(r[f], 2) for r in a if r.get(f) is not None)}
for name, sel in (("fit", fit), ("nofit", nof)):
    v = [r["hidden_net_R_chandelier"] for r in sel if r["hidden_net_R_chandelier"] is not None]
    score["outcome_hidden_until_now"][name] = {"n": len(v), "mean_net_R": round(sum(v) / len(v), 3) if v else None, "median": round(S.median(v), 3) if v else None, "win": sum(x > 0 for x in v)}
score["fit_items"] = [{k: r.get(k) for k in ("tag", "tf", "pair", "rule_says", "age", "K", "vf", "flips", "peak_gap", "gap_now", "pb_len", "body", "shorter_with", "longer_with", "chase", "reasons", "note")} for r in fit]
(HERE / f"round{N}_score.json").write_text(json.dumps(score, ensure_ascii=False, indent=1), encoding="utf-8")

cum = ROOT / "knowledge" / "s_trend_eye_labels.jsonl"
seen = {json.loads(x)["tag"] for x in cum.read_text(encoding="utf-8").splitlines() if x.strip()} if cum.exists() else set()
with cum.open("a", encoding="utf-8") as fh:
    for r in rows:
        if r["tag"] not in seen:
            fh.write(json.dumps({"round": N, **r}, ensure_ascii=False) + "\n")
print(json.dumps({k: v for k, v in score.items() if k != "fit_items"}, ensure_ascii=False, indent=1))
for r in score["fit_items"]:
    print(r)
