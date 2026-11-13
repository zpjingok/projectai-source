#!/usr/bin/env python3
"""Run 86 (Claude): ZPJ's idea (2026-11-12) that the S trend looks like x^3. Not a backtest, no outcomes.
x^3 alone only flattens in the middle (no real pullback); the family  y = x^3 - a*x  has a real dip whose length and
depth both grow with a, and a = 0 is "flat, not a fold". So: fit a cubic to the fast MA (MA5) from the start of the
opening leg to the entry bar, and read off  (1) how S-like it is = 1 - residual/variation,  (2) the pullback length
between the two turning points, (3) the dip depth, (4) the sign (direction). Compare his fit / no-fit labels."""
from __future__ import annotations

import importlib.util
import json
import math
import statistics as S
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude" / "run.py")
rows = [json.loads(x) for x in (ROOT / "knowledge" / "s_trend_eye_labels.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
rows = [r for r in rows if r["pair"] == "5/10"]
cache = {}


def cubic_fit(y):
    """least-squares cubic on t = 0..n-1; returns coefficients (c0,c1,c2,c3), residual rms, total variation"""
    t = np.arange(len(y), dtype=float)
    X = np.vstack([np.ones_like(t), t, t ** 2, t ** 3]).T
    c, *_ = np.linalg.lstsq(X, np.asarray(y, float), rcond=None)
    fit = X @ c
    rms = float(np.sqrt(np.mean((np.asarray(y) - fit) ** 2)))
    return c, fit, rms


for r in rows:
    key = (r["symbol"], r["tf"])
    if key not in cache:
        cache[key] = r81.r56.prepare_series(r81.load_series(f"KQ.i@{r['symbol']}", r["tf"]))
    P = cache[key]
    M, A = P["M"], P["A"]
    i, side, a = r["idx"], r["side"], A[r["idx"]]
    d = lambda k: side * (M[5][k] - M[5][k - 1]) / a
    k = i
    while k > 14 and side * (M[5][k] - M[10][k]) > 0:
        k -= 1
    j = k + 1
    while j > 14 and d(j) > 0.02:
        j -= 1
    start = max(j + 1, i - 16)
    y = [side * M[5][x] / a for x in range(start, i + 1)]       # fast line in ATR units, trend direction up
    y = [v - y[0] for v in y]
    c, fit, rms = cubic_fit(y)
    span = max(y) - min(y) or 1e-9
    r["n_win"] = len(y)
    r["s_like"] = 1 - rms / span                              # 1 = the line IS a cubic; lower = wiggles the cubic cannot follow
    # turning points of the fitted cubic: derivative c1 + 2 c2 t + 3 c3 t^2 = 0
    disc = (2 * c[2]) ** 2 - 4 * (3 * c[3]) * c[1]
    if c[3] != 0 and disc > 0:
        t1, t2 = sorted(((-2 * c[2] - math.sqrt(disc)) / (6 * c[3]), (-2 * c[2] + math.sqrt(disc)) / (6 * c[3])))
        r["pb_len_fit"] = t2 - t1
        yt = lambda t: c[0] + c[1] * t + c[2] * t * t + c[3] * t ** 3
        r["dip_fit"] = abs(yt(t1) - yt(t2))
        r["pb_inside"] = bool(0 <= t1 <= len(y) - 1 and 0 <= t2 <= len(y) - 1)
        r["pb_center"] = (t1 + t2) / 2 / (len(y) - 1)        # 0 = at window start, 1 = at entry
    else:
        r["pb_len_fit"], r["dip_fit"], r["pb_inside"], r["pb_center"] = 0.0, 0.0, False, None   # no real dip: x^3-like or monotone
    r["c3_sign_ok"] = bool(c[3] > 0)                          # S that ends by turning back with the trend

G = {"符合": [r for r in rows if r["verdict"] == "fit"], "不确定/没选": [r for r in rows if r["verdict"] in ("unsure", None)],
     "弧度不连贯": [r for r in rows if r["verdict"] == "nofit" and "弧度不连贯" in r["reasons"]], "其他不符合": [r for r in rows if r["verdict"] == "nofit" and "弧度不连贯" not in r["reasons"]]}
out = {"n": {g: len(v) for g, v in G.items()}, "median": {}, "share": {}}
for f in ("s_like", "pb_len_fit", "dip_fit", "pb_center", "n_win"):
    out["median"][f] = {g: round(S.median([r[f] for r in v if r[f] is not None]), 3) for g, v in G.items()}
out["share"]["has_real_dip_inside_window_%"] = {g: round(100 * sum(r["pb_inside"] for r in v) / len(v), 0) for g, v in G.items()}
out["share"]["s_like>=0.9_%"] = {g: round(100 * sum(r["s_like"] >= 0.9 for r in v) / len(v), 0) for g, v in G.items()}
for name, cond in (("s_like<0.85", lambda r: r["s_like"] < 0.85), ("0.85-0.92", lambda r: 0.85 <= r["s_like"] < 0.92), (">=0.92", lambda r: r["s_like"] >= 0.92)):
    sel = [r for r in rows if cond(r) and r["verdict"] in ("fit", "nofit")]
    out["share"][f"fit rate by s_like {name}"] = {"judged": len(sel), "fit": sum(r["verdict"] == "fit" for r in sel), "tagged_not_smooth": sum("弧度不连贯" in r["reasons"] for r in sel)}
for name, cond in (("pb_len<2", lambda r: r["pb_len_fit"] < 2), ("2-4", lambda r: 2 <= r["pb_len_fit"] < 4), ("4-6", lambda r: 4 <= r["pb_len_fit"] < 6), (">=6", lambda r: r["pb_len_fit"] >= 6)):
    sel = [r for r in rows if cond(r) and r["verdict"] in ("fit", "nofit")]
    out["share"][f"fit rate by fitted pullback length {name}"] = {"judged": len(sel), "fit": sum(r["verdict"] == "fit" for r in sel)}
out["items"] = [{"tag": r["tag"], "verdict": r["verdict"], "s_like": round(r["s_like"], 3), "pb_len_fit": round(r["pb_len_fit"], 2), "dip_fit": round(r["dip_fit"], 2)} for r in rows]
(HERE / "cubic_probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k != "items"}, ensure_ascii=False, indent=1))
