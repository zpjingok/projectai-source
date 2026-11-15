"""Run 95 part 4 (Claude, 2026-11-14): ZPJ idea — a single good K that is also the N-bar extreme.
Short: the bar's low (or close) is the lowest of the last N bars including itself (N = 3, 4, 5, 8).
Long mirrored (high / close is the highest). Single-bar samples vs same-chart same-size with-trend bars
(body/ATR within +-25%, +-600 bars, sample boxes +-3 excluded). Also: how many of those extremes are
ALSO the H-19 shape (open-side wick 0.1~0.5 of range, close-side wick > 0 and <= 0.10).
Writes nbar_extreme.json. Descriptive only.
"""
import json
from pathlib import Path

import numpy as np

import extract as X
from analyze import events

HERE = Path(__file__).resolve().parent
NS = (3, 4, 5, 8)
SPAN = 600


def feats(k, d, o, h, l, c, atr):
    A = atr[k - 1]
    r = h[k] - l[k]
    if not (np.isfinite(A) and A > 0 and r > 0) or k < 10:
        return None
    body = d * (c[k] - o[k])
    if d < 0:
        open_wick, close_wick = h[k] - o[k], c[k] - l[k]
    else:
        open_wick, close_wick = o[k] - l[k], h[k] - c[k]
    f = {"body_atr": body / A, "h19_shape": float(0.1 <= open_wick / r <= 0.5 and 0 < close_wick / r <= 0.10)}
    for n in NS:
        if d < 0:
            f[f"low_ext{n}"] = float(l[k] <= l[k - n + 1:k + 1].min())
            f[f"close_ext{n}"] = float(c[k] <= l[k - n + 1:k].min())   # close below every earlier low
        else:
            f[f"low_ext{n}"] = float(h[k] >= h[k - n + 1:k + 1].max())
            f[f"close_ext{n}"] = float(c[k] >= h[k - n + 1:k].max())
    return f


def main():
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    samples = [json.loads((X.STRAT / r["sample_path"]).read_text()) for r in idx["samples"]]
    cache, boxes = {}, {}
    for s in samples:
        k = s["snapshot_path"]
        if k not in cache:
            cache[k] = X.load_bars(s)
        t = cache[k][1]
        a = int(np.searchsorted(t, s["entry_candles"]["start_time"]))
        b = int(np.searchsorted(t, s["entry_candles"]["end_time"]))
        s["_se"] = (a, b)
        boxes.setdefault(k, []).append((a, b))
    recs = []
    for s in samples:
        a, e = s["_se"]
        if a != e:
            continue
        key = s["snapshot_path"]
        _, t, o, h, l, c = cache[key]
        atr, _ = X.series_arrays(o, h, l, c)
        d = 1 if s["direction"] == "long" else -1
        f = feats(e, d, o, h, l, c, atr)
        if f is None or f["body_atr"] <= 0:
            continue
        ctrl = []
        for k in range(max(10, e - SPAN), min(len(c), e + SPAN)):
            if any(x - 3 <= k <= y + 3 for x, y in boxes[key]) or d * (c[k] - o[k]) <= 0:
                continue
            cf = feats(k, d, o, h, l, c, atr)
            if cf and abs(cf["body_atr"] - f["body_atr"]) <= 0.25 * f["body_atr"]:
                ctrl.append(cf)
        if len(ctrl) < 20:
            continue
        recs.append({"full_id": f"STR-V2-0010/{s['id']}", "tf": s["timeframe"], "direction": s["direction"],
                     "underlying": X.underlying(s["contract_id"]), "start": int(t[a]), "end": int(t[e]),
                     "f": f, "ctrl_rate": {q: float(np.mean([x[q] for x in ctrl])) for q in f if q != "body_atr"},
                     "ctrl_both": {n: float(np.mean([x[f"low_ext{n}"] * x["h19_shape"] for x in ctrl])) for n in NS}})
    ev = events(recs)
    out = {"n": len(recs), "events": len(set(ev)), "rows": {}}
    for q in ["h19_shape"] + [f"{p}_ext{n}" for p in ("low", "close") for n in NS]:
        out["rows"][q] = {"sample": float(np.mean([r["f"][q] for r in recs])),
                          "same_size": float(np.mean([r["ctrl_rate"][q] for r in recs]))}
    for n in NS:
        out["rows"][f"low_ext{n}+h19_shape"] = {
            "sample": float(np.mean([r["f"][f"low_ext{n}"] * r["f"]["h19_shape"] for r in recs])),
            "same_size": float(np.mean([r["ctrl_both"][n] for r in recs]))}
    out["samples"] = [{k: r[k] for k in ("full_id", "tf", "direction", "f")} for r in recs]
    (HERE / "nbar_extreme.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k, v in out["rows"].items():
        print(f"{k:22s} sample {v['sample']:.0%}  same-size {v['same_size']:.0%}")
    print("n", out["n"], "events", out["events"])


if __name__ == "__main__":
    main()
