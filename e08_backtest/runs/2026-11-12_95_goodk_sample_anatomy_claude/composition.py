"""Run 95 (Claude): (1) how multi-bar boxes are built; (2) where the box sits against MA5/10/20;
(3) layered recognition check of a draft trigger-bar description (version d1): at each layer,
how many samples it still covers (recall) and how often it fires on the same charts (per 1000 bars).
Not a backtest: no P&L. Layers add one condition at a time. Thresholds come from the sample medians
in results.json (in-sample).
Writes composition.json.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X

HERE = Path(__file__).resolve().parent
LOOK = 5  # pullback lookback for the trigger bar (covers multi boxes of up to 5 bars)
LAYERS = ["L0 body>=0.6ATR", "L1 +close in end 25%", "L2 +pullback touched MA5 (last 5 bars)",
          "L3 +MA20 slope with trend", "L4 +MA order >=3/4", "L5 +pullback closes held MA20"]


def bodies(s, e, d, o, c, A):
    return [round(float(d * (c[k] - o[k]) / A), 2) for k in range(s, e + 1)]


def shape_class(b):
    n = len(b)
    if n == 1:
        return "single"
    last, early = b[-1], b[:-1]
    if last >= 0.6 and max(abs(x) for x in early) < 0.5:
        return "small bars then big last"
    if early[0] < -0.5 and last > 0.5:
        return "counter bar first then big last"
    if early[0] > 0.5 and min(early) < 0 and last >= 0.6:
        return "push, dip, big last"
    if last >= 0.6:
        return "mixed then big last"
    return "other (last bar < 0.6 ATR)"


def counter_gap(s, e, d, h, l, ma, A):
    """Counter-side extreme of the box vs MA (ATR). <=0 = touched or crossed the MA."""
    out = {}
    for m in (5, 10, 20):
        if d < 0:
            gap = min(ma[m][k] - h[k] for k in range(s, e + 1))
        else:
            gap = min(l[k] - ma[m][k] for k in range(s, e + 1))
        out[m] = float(gap / A)
    return out


def layers(e, d, o, h, l, c, atr, ma):
    """Return how many layers the trigger bar e passes (0..6)."""
    A = atr[e - 1]
    if not np.isfinite(A) or A <= 0 or e < 64:
        return -1
    passed = 0
    body = d * (c[e] - o[e]) / A
    if not body >= 0.6:
        return passed
    passed = 1
    r = h[e] - l[e]
    cl = ((c[e] - l[e]) / r if d > 0 else (h[e] - c[e]) / r) if r > 0 else 0
    if not cl >= 0.75:
        return passed
    passed = 2
    ks = range(e - LOOK + 1, e + 1)
    touched = any((h[k] >= ma[5][k]) if d < 0 else (l[k] <= ma[5][k]) for k in ks)
    if not touched:
        return passed
    passed = 3
    if not d * (ma[20][e] - ma[20][e - 3]) > 0:
        return passed
    passed = 4
    order = np.mean([d * (ma[a][e] - ma[b][e]) > 0 for a, b in ((5, 10), (10, 20), (20, 35), (35, 60))])
    if not order >= 0.75:
        return passed
    passed = 5
    if not all(d * (c[k] - ma[20][k]) > 0 for k in range(e - LOOK + 1, e)):
        return passed
    return 6


def tfb(tf):
    t = tf.lstrip("s")
    if t.endswith("d"):
        return "1d+"
    return "1-15m" if int(t[:-1]) <= 15 else "30-240m"


def main():
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    samples = [json.loads((X.STRAT / r["sample_path"]).read_text()) for r in idx["samples"]]
    cache, boxes, out = {}, {}, []
    for smp in samples:
        if smp["snapshot_path"] not in cache:
            cache[smp["snapshot_path"]] = X.load_bars(smp)
        t = cache[smp["snapshot_path"]][1]
        s = int(np.searchsorted(t, smp["entry_candles"]["start_time"]))
        e = int(np.searchsorted(t, smp["entry_candles"]["end_time"]))
        smp["_se"] = (s, e)
        boxes.setdefault(smp["snapshot_path"], []).append((s, e))
    done = set()
    fire = Counter()      # (tf bucket, layer) -> count of bars passing >= layer
    scanned = Counter()   # tf bucket -> bars scanned
    arrays = {}
    for smp in samples:
        key = smp["snapshot_path"]
        if key not in arrays:
            sha, t, o, h, l, c = cache[key]
            arrays[key] = (o, h, l, c) + X.series_arrays(o, h, l, c)
        o, h, l, c, atr, ma = arrays[key]
        s, e = smp["_se"]
        d = 1 if smp["direction"] == "long" else -1
        if s < 64 or not np.isfinite(atr[s - 1]):
            continue
        A = atr[s - 1]
        b = bodies(s, e, d, o, c, A)
        out.append({"full_id": f"STR-V2-0010/{smp['id']}", "tf": smp["timeframe"], "tfb": tfb(smp["timeframe"]),
                    "direction": smp["direction"], "n": e - s + 1, "bodies_atr": b, "shape": shape_class(b),
                    "counter_gap_atr": counter_gap(s, e, d, h, l, ma, A),
                    "layers_passed": layers(e, d, o, h, l, c, atr, ma)})
        if (key, d) in done:
            continue
        done.add((key, d))
        excl = boxes[key]
        for ee in range(70, len(c)):
            if any(a - 3 <= ee <= bb + 3 for a, bb in excl):
                continue
            p = layers(ee, d, o, h, l, c, atr, ma)
            if p < 0:
                continue
            scanned[tfb(smp["timeframe"])] += 1
            for k in range(1, p + 1):
                fire[(tfb(smp["timeframe"]), k)] += 1
    res = {"layers": LAYERS, "lookback": LOOK, "samples": out,
           "shape_counts": dict(Counter(r["shape"] for r in out if r["n"] > 1))}
    tot = sum(scanned.values())
    res["bars_scanned"] = dict(scanned)
    table = {}
    for grp, fn in (("all", lambda r: True), ("single", lambda r: r["n"] == 1), ("multi", lambda r: r["n"] > 1),
                    ("1-15m", lambda r: r["tfb"] == "1-15m"), ("30-240m", lambda r: r["tfb"] == "30-240m"),
                    ("1d+", lambda r: r["tfb"] == "1d+")):
        sub = [r for r in out if fn(r)]
        row = []
        for k in range(1, 7):
            rec = sum(r["layers_passed"] >= k for r in sub)
            if grp in ("1-15m", "30-240m", "1d+"):
                fr = 1000 * fire[(grp, k)] / max(1, scanned[grp])
            else:
                fr = 1000 * sum(fire[(g, k)] for g in scanned) / tot
            row.append({"layer": LAYERS[k - 1], "recall": rec, "n": len(sub), "fire_per_1000": round(fr, 2)})
        table[grp] = row
    res["layer_table"] = table
    for kind in ("single", "multi"):
        sub = [r for r in out if (r["n"] == 1) == (kind == "single")]
        res[f"counter_gap_{kind}"] = {str(m): {
            "median": round(float(np.median([r["counter_gap_atr"][m] for r in sub])), 2),
            "share_touched": round(float(np.mean([r["counter_gap_atr"][m] <= 0 for r in sub])), 3)}
            for m in (5, 10, 20)}
    (HERE / "composition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "samples"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
