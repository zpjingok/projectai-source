"""Run 95 (Claude): compare good-K sample boxes with unchosen windows on the same chart.

Reads features.json (from extract.py) and writes results.json.
u = percentile of the sample among its own-series controls (0.5 = no different from controls).
Two control sets:
  ALL   = every same-length window on the same chart (+-600 bars), direction = sample direction
  MATCH = the subset whose window net move (ATR units) is about as strong as the sample's
          (|net - x| <= max(0.3, 0.25*|x|)); answers "same-strength K, what else differs?"
Event dedupe: same underlying + same direction + overlapping box time (any timeframe) = one
event; z is computed on event means (each event counts once).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TF_SEC = {"m": 60, "d": 86400}


def tf_seconds(tf: str) -> int:
    tf = tf.lstrip("s")
    n, u = int(tf[:-1]), tf[-1]
    return n * TF_SEC[u] * (2 if u == "d" else 1)  # daily bars: allow weekend slack


def events(recs):
    parent = list(range(len(recs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(recs):
        for j in range(i + 1, len(recs)):
            b = recs[j]
            if a["underlying"] != b["underlying"] or a["direction"] != b["direction"]:
                continue
            a0, a1 = a["start"], a["end"] + tf_seconds(a["tf"])
            b0, b1 = b["start"], b["end"] + tf_seconds(b["tf"])
            if a0 <= b1 and b0 <= a1:
                parent[find(i)] = find(j)
    return [find(i) for i in range(len(recs))]


def pct(x, arr):
    arr = np.asarray(arr, float)
    arr = arr[np.isfinite(arr)]
    if not np.isfinite(x) or len(arr) < 20:
        return np.nan
    return (np.sum(arr < x) + 0.5 * np.sum(arr == x)) / len(arr)


def summarize(us, ev):
    us = np.asarray(us, float)
    ev = np.asarray(ev)
    ok = np.isfinite(us)
    if ok.sum() < 5:
        return None
    us, ev = us[ok], ev[ok]
    em = np.array([us[ev == k].mean() for k in np.unique(ev)])
    se = em.std(ddof=1) / math.sqrt(len(em)) if len(em) > 1 else np.nan
    return {"n": int(len(us)), "events": int(len(em)), "u_mean": float(us.mean()),
            "u_event_mean": float(em.mean()), "z_event": float((em.mean() - 0.5) / se) if se > 0 else None}


def tf_bucket(tf):
    t = tf.lstrip("s")
    if t.endswith("d"):
        return "1d+"
    m = int(t[:-1])
    return "1-15m" if m <= 15 else "30-240m"


def main():
    recs = [r for r in json.loads((HERE / "features.json").read_text()) if not r.get("skip")]
    ev = events(recs)
    for r, e in zip(recs, ev):
        r["event"] = e
    feats = [k for k in recs[0]["features"] if k != "n"]
    groups = {
        "all": lambda r: True,
        "single": lambda r: r["features"]["n"] == 1,
        "multi": lambda r: r["features"]["n"] >= 2,
        "single|1-15m": lambda r: r["features"]["n"] == 1 and tf_bucket(r["tf"]) == "1-15m",
        "single|30-240m": lambda r: r["features"]["n"] == 1 and tf_bucket(r["tf"]) == "30-240m",
        "single|1d+": lambda r: r["features"]["n"] == 1 and tf_bucket(r["tf"]) == "1d+",
        "multi|1-15m": lambda r: r["features"]["n"] >= 2 and tf_bucket(r["tf"]) == "1-15m",
        "multi|30-240m": lambda r: r["features"]["n"] >= 2 and tf_bucket(r["tf"]) == "30-240m",
        "multi|1d+": lambda r: r["features"]["n"] >= 2 and tf_bucket(r["tf"]) == "1d+",
        "long": lambda r: r["direction"] == "long",
        "short": lambda r: r["direction"] == "short",
    }
    # per-sample percentiles
    for r in recs:
        c = r["ctrl"]
        x = r["features"]["net_atr"]
        net = np.asarray(c["net_atr"], float)
        m = np.abs(net - x) <= max(0.3, 0.25 * abs(x))
        r["n_match"] = int(m.sum())
        r["u_all"] = {k: pct(r["features"][k], c[k]) for k in feats}
        r["u_match"] = {k: pct(r["features"][k], np.asarray(c[k], float)[m]) for k in feats}
        # base rates among controls for binary features (for plain-language report)
        r["ctrl_rate_all"] = {k: float(np.nanmean(np.asarray(c[k], float))) for k in feats
                              if k.startswith(("cross", "break")) or k == "n_cross"}
        r["ctrl_rate_match"] = {k: float(np.nanmean(np.asarray(c[k], float)[m])) if m.sum() else None
                                for k in feats if k.startswith(("cross", "break")) or k == "n_cross"}
    res = {"n_samples_used": len(recs), "n_events": len(set(ev)), "groups": {}}
    for g, fn in groups.items():
        sub = [r for r in recs if fn(r)]
        if not sub:
            continue
        evs = [r["event"] for r in sub]
        G = {"n": len(sub), "events": len(set(evs)),
             "tf": {}, "dir": {}, "nbar": {}, "feat_median": {}, "ctrl_median_all": {}, "ctrl_median_match": {},
             "vs_all": {}, "vs_match": {}, "binary": {}}
        for r in sub:
            G["tf"][r["tf"]] = G["tf"].get(r["tf"], 0) + 1
            G["dir"][r["direction"]] = G["dir"].get(r["direction"], 0) + 1
            G["nbar"][str(r["features"]["n"])] = G["nbar"].get(str(r["features"]["n"]), 0) + 1
        for k in feats:
            vals = np.array([r["features"][k] for r in sub], float)
            G["feat_median"][k] = float(np.nanmedian(vals)) if np.isfinite(vals).any() else None
            G["ctrl_median_all"][k] = float(np.nanmedian([np.nanmedian(np.asarray(r["ctrl"][k], float)) for r in sub]))
            G["vs_all"][k] = summarize([r["u_all"][k] for r in sub], evs)
            G["vs_match"][k] = summarize([r["u_match"][k] for r in sub], evs)
        for k in recs[0]["ctrl_rate_all"]:
            G["binary"][k] = {
                "sample_rate": float(np.mean([r["features"][k] for r in sub])),
                "ctrl_rate_all": float(np.mean([r["ctrl_rate_all"][k] for r in sub])),
                "ctrl_rate_match": float(np.nanmean([r["ctrl_rate_match"][k] if r["ctrl_rate_match"][k] is not None else np.nan for r in sub])),
            }
        G["median_n_match"] = float(np.median([r["n_match"] for r in sub]))
        res["groups"][g] = G
    # per-sample table (compact) for the report
    res["samples"] = [{
        "full_id": r["full_id"], "tf": r["tf"], "contract": r["contract"], "direction": r["direction"],
        "outcome": r["outcome"], "event": r["event"], "n": r["features"]["n"], "n_ctrl": r["n_ctrl"], "n_match": r["n_match"],
        "f": {k: r["features"][k] for k in r["features"]},
    } for r in recs]
    (HERE / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    print("used", len(recs), "events", len(set(ev)))


if __name__ == "__main__":
    main()
