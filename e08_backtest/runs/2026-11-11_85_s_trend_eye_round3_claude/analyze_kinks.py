#!/usr/bin/env python3
"""Run 85 (Claude): ZPJ's words for "smooth" (2026-11-11): "a moving average should not have many folds; the rise that
opens the gap should be continuous, and the pullback should be continuous". Not a backtest, no outcomes.
On every labelled MA5/MA10 chart (rounds 1-3) count the folds of the fast and the slow line from the start of the
opening leg to the entry bar, and compare charts tagged "not smooth" with the rest. Writes kinks_probe.json."""
from __future__ import annotations

import importlib.util
import json
import statistics as S
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEAD = 0.02   # a one-bar move smaller than this (in ATR) does not count as a change of direction


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude" / "run.py")
rows = [json.loads(x) for x in (ROOT / "knowledge" / "s_trend_eye_labels.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
rows = [r for r in rows if r["pair"] == "5/10"]
cache = {}


def folds(d):
    """number of direction changes in a list of one-bar moves, ignoring moves inside the dead band"""
    sg = [1 if x > DEAD else -1 if x < -DEAD else 0 for x in d]
    sg = [x for x in sg if x != 0]
    return sum(1 for x, y in zip(sg, sg[1:]) if x != y)


for r in rows:
    key = (r["symbol"], r["tf"])
    if key not in cache:
        cache[key] = r81.r56.prepare_series(r81.load_series(f"KQ.i@{r['symbol']}", r["tf"]))
    P = cache[key]
    M, A = P["M"], P["A"]
    i, side, a = r["idx"], r["side"], A[r["idx"]]
    d = lambda p, k: side * (M[p][k] - M[p][k - 1]) / a
    k = i
    while k > 12 and side * (M[5][k] - M[10][k]) > 0:
        k -= 1
    cross = k + 1
    j = cross
    while j > 12 and d(5, j) > DEAD:      # walk back to where the fast line started the leg that opened the gap
        j -= 1
    start = j + 1
    lens = [side * (M[5][x] - M[10][x]) / a for x in range(cross, i + 1)]
    pk = cross + max(range(len(lens)), key=lambda x: lens[x])
    d5 = [d(5, x) for x in range(start, i + 1)]
    d10 = [d(10, x) for x in range(start, i + 1)]
    r["window_bars"] = len(d5)
    r["folds5"] = folds(d5)                     # a clean S has 2: one at the top of the leg, one at the end of the pullback
    r["folds10"] = folds(d10)                   # a clean slow line has 0
    r["folds3"] = folds([d(3, x) for x in range(start, i + 1)])
    r["leg_folds5"] = folds([d(5, x) for x in range(start, pk + 1)])        # folds inside the opening leg (should be 0)
    r["pb_folds5"] = folds([d(5, x) for x in range(pk + 1, i)])             # folds inside the pullback, before the entry bar (should be 0)
    r["extra_folds"] = max(0, r["folds5"] - 2) + r["folds10"]
    r["leg_bars"] = pk - start + 1
    r["pb_bars"] = i - pk
    leg = [d(5, x) for x in range(start, pk + 1)]
    r["leg_evenness"] = (min(leg) / max(leg)) if leg and max(leg) > 0 else None   # 1 = same speed every bar, low = one jump

FE = ("folds5", "folds10", "folds3", "leg_folds5", "pb_folds5", "extra_folds", "window_bars", "leg_bars", "pb_bars", "leg_evenness")
G = {"fit 符合": [r for r in rows if r["verdict"] == "fit"],
     "unsure 不确定/没选": [r for r in rows if r["verdict"] in ("unsure", None)],
     "not smooth 弧度不连贯": [r for r in rows if r["verdict"] == "nofit" and "弧度不连贯" in r["reasons"]],
     "other no-fit 其他不符合": [r for r in rows if r["verdict"] == "nofit" and "弧度不连贯" not in r["reasons"]]}
out = {"dead_band_atr": DEAD, "n": {g: len(v) for g, v in G.items()}, "mean": {}, "share_clean": {}}
for f in FE:
    out["mean"][f] = {g: round(S.mean([r[f] for r in v if r[f] is not None]), 2) for g, v in G.items() if v}
out["share_clean"] = {g: round(100 * sum(r["extra_folds"] == 0 for r in v) / len(v), 1) for g, v in G.items() if v}
out["share_fit_by_extra_folds"] = {}
for name, cond in (("0 extra folds", lambda r: r["extra_folds"] == 0), ("1 extra fold", lambda r: r["extra_folds"] == 1), ("2+ extra folds", lambda r: r["extra_folds"] >= 2)):
    sel = [r for r in rows if cond(r) and r["verdict"] in ("fit", "nofit")]
    out["share_fit_by_extra_folds"][name] = {"judged": len(sel), "fit": sum(r["verdict"] == "fit" for r in sel), "tagged_not_smooth": sum("弧度不连贯" in r["reasons"] for r in sel)}
out["items"] = [{"tag": r["tag"], "verdict": r["verdict"], "not_smooth": "弧度不连贯" in r["reasons"], **{f: (round(r[f], 2) if isinstance(r[f], float) else r[f]) for f in FE}} for r in rows]
(HERE / "kinks_probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("n", out["n"])
for f in FE:
    print(f"{f:<14}", out["mean"][f])
print("share with 0 extra folds %:", out["share_clean"])
print(out["share_fit_by_extra_folds"])
