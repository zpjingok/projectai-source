#!/usr/bin/env python3
"""Run 84 (Claude): what does ZPJ mean by "bulge"? Not a backtest, no outcomes.
For every labelled chart whose machine pair is MA5/MA10 (rounds 1 and 2), measure the lens between the two
lines in several ways, at the entry bar and from data up to it, and compare charts he said fit with charts he
tagged "no bulge" and with the other no-fit charts. Reads knowledge/s_trend_eye_labels.jsonl; writes bulge_probe.json."""
from __future__ import annotations

import importlib.util
import json
import statistics as S
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude" / "run.py")
r56 = r81.r56
rows = [json.loads(x) for x in (ROOT / "knowledge" / "s_trend_eye_labels.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
rows = [r for r in rows if r["pair"] == "5/10"]
cache = {}
for r in rows:
    key = (r["symbol"], r["tf"])
    if key not in cache:
        cache[key] = r56.prepare_series(r81.load_series(f"KQ.i@{r['symbol']}", r["tf"]))
    P = cache[key]
    M, A, C, H, L = P["M"], P["A"], P["C"], P["H"], P["L"]
    i, side, a = r["idx"], r["side"], A[r["idx"]]
    gap = lambda k: side * (M[5][k] - M[10][k]) / a           # all in entry-bar ATR so sizes are comparable along the lens
    vf = lambda k: side * (M[5][k] - M[5][k - 1]) / a
    k = i
    while k > 1 and gap(k) > 0:
        k -= 1
    cross = k + 1                                              # first bar of the lens
    lens = [gap(j) for j in range(cross, i + 1)]
    pk = max(range(len(lens)), key=lambda j: lens[j])
    r["lens_bars"] = len(lens)
    r["lens_peak"] = lens[pk]
    r["lens_area"] = sum(lens)
    r["bars_to_peak"] = pk + 1
    r["bars_since_peak"] = len(lens) - 1 - pk
    r["closure"] = lens[-1] / lens[pk] if lens[pk] > 0 else None
    # the leg that opened the lens: how far the fast line and the price travelled from the cross to the lens peak
    r["leg_fast"] = side * (M[5][cross + pk] - M[5][cross - 1]) / a
    r["leg_price"] = (max(H[cross - 1:cross + pk + 1]) - min(L[cross - 1:cross + pk + 1])) / a
    # the pullback of the fast line after the peak: how far it came back, and for how many bars it pointed against
    seg = [M[5][j] for j in range(cross + pk, i + 1)]
    r["fast_dip"] = (max(side * x for x in seg) - min(side * x for x in seg)) / a
    r["fast_against_bars"] = sum(1 for j in range(cross + pk + 1, i + 1) if vf(j) <= 0)
    # price pullback depth from the extreme since the cross
    ext = max(H[cross:i + 1]) if side == 1 else min(L[cross:i + 1])
    worst = min(L[cross + pk:i + 1]) if side == 1 else max(H[cross + pk:i + 1])
    r["price_pullback"] = side * (ext - worst) / a
    r["chase_dist"] = side * (C[i] - M[5][i]) / a              # how far the entry close is beyond the fast line
    # does the lens stand out from what the two lines were doing before it?
    before = [abs(gap(j)) for j in range(max(11, cross - 30), cross)]
    r["prominence"] = r["lens_peak"] / S.median(before) if before and S.median(before) > 0 else None
    sg = [gap(j) > 0 for j in range(max(11, cross - 30), cross)]
    r["crossings_before"] = sum(1 for x, y in zip(sg, sg[1:]) if x != y)
    # did the slow line lag while the lens opened? (ZPJ: the bulge exists only if the slow line did not follow at first)
    r["leg_slow"] = side * (M[10][cross + pk] - M[10][cross - 1]) / a
    r["rho_leg"] = r["leg_slow"] / r["leg_fast"] if r["leg_fast"] > 0 else None
    # the same lens but against MA20 (ZPJ on R2-39: the bulge he sees may be between MA5 and MA20)
    g20 = lambda k: side * (M[5][k] - M[20][k]) / a
    k2 = i
    while k2 > 21 and g20(k2) > 0:
        k2 -= 1
    l20 = [g20(j) for j in range(k2 + 1, i + 1)]
    r["lens20_bars"] = len(l20)
    r["lens20_peak"] = max(l20) if l20 else 0.0
    r["lens20_closure"] = (l20[-1] / max(l20)) if l20 and max(l20) > 0 else None
    r["ma10_vs_ma20"] = side * (M[10][i] - M[20][i]) / a
    r["ma20_speed"] = side * (M[20][i] - M[20][i - 1]) / a
    # smoothness of the fast line: how much of its path over the last 12 bars is back-and-forth
    d = [M[5][j] - M[5][j - 1] for j in range(i - 11, i + 1)]
    r["fast_path_waste"] = 1 - abs(sum(d)) / sum(abs(x) for x in d) if sum(abs(x) for x in d) > 0 else None

FEATS = ("lens_bars", "lens_peak", "lens_area", "bars_to_peak", "bars_since_peak", "closure", "leg_fast", "leg_price", "fast_dip", "fast_against_bars", "price_pullback", "chase_dist", "age", "K", "vf",
         "prominence", "crossings_before", "rho_leg", "lens20_bars", "lens20_peak", "lens20_closure", "ma10_vs_ma20", "ma20_speed", "fast_path_waste")
groups = {"fit 符合": [r for r in rows if r["verdict"] == "fit"],
          "no bulge 没有鼓包": [r for r in rows if r["verdict"] == "nofit" and "没有鼓包" in r["reasons"]],
          "other no-fit 其他不符合": [r for r in rows if r["verdict"] == "nofit" and "没有鼓包" not in r["reasons"]],
          "unsure 不确定": [r for r in rows if r["verdict"] in ("unsure", None)]}
out = {"n": {g: len(v) for g, v in groups.items()}, "medians": {}, "quartiles": {}}
for f in FEATS:
    out["medians"][f] = {}
    out["quartiles"][f] = {}
    for g, v in groups.items():
        x = sorted(r[f] for r in v if r.get(f) is not None)
        out["medians"][f][g] = round(S.median(x), 2) if x else None
        out["quartiles"][f][g] = [round(x[len(x) // 4], 2), round(x[(3 * len(x)) // 4], 2)] if len(x) >= 4 else None
out["items"] = [{"tag": r["tag"], "verdict": r["verdict"], "reasons": r["reasons"], "rule": r["rule_says"], **{f: (round(r[f], 2) if r.get(f) is not None else None) for f in FEATS}} for r in rows]
(HERE / "bulge_probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("n:", out["n"])
print(f"{'feature':<18}" + "".join(f"{g:<26}" for g in groups))
for f in FEATS:
    print(f"{f:<18}" + "".join(f"{str(out['medians'][f][g]):<8}{str(out['quartiles'][f][g]):<18}" for g in groups))
