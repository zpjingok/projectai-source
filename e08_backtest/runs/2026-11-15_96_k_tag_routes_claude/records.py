"""Run 96: build one record per sample (its features + features of its comparison windows) and summarise."""
from collections import Counter

import numpy as np

import lib


def build(samples, feat_fn, size_key):
    recs, skipped = [], Counter()
    for s in samples:
        O, H, L, C, M = lib.mirrored(s["_ch"], s["d"])
        f = feat_fn(s["a"], s["e"], O, H, L, C, s["_ch"]["atr"], M)
        if f is None:
            skipped["no features (short history or last bar not the expected side)"] += 1
            continue
        ctrl, src = lib.controls(s, f, feat_fn, size_key, samples)
        if len(ctrl) < 20:
            skipped["<20 comparison windows"] += 1
            continue
        keys = sorted(set(f).union(*[set(x) for x in ctrl]))   # a feature can be missing on the sample but present on windows
        recs.append({**{k: s[k] for k in ("full_id", "tf", "direction", "underlying", "start", "end", "n", "tags", "struct", "revision")},
                     "f": f, "n_ctrl": len(ctrl), "ctrl_source": src,
                     "ctrl": {q: np.array([x.get(q, np.nan) if x.get(q) is not None else np.nan for x in ctrl], float) for q in keys}})
    ev = lib.events(recs)
    for r, e in zip(recs, ev):
        r["event"] = e
    return recs, dict(skipped)


def table(recs, feats):
    """Per feature: sample median / mean, comparison median / mean (mean over samples), percentile u and event z."""
    out = {}
    for q in feats:
        have = [r for r in recs if r["f"].get(q) is not None and np.isfinite(r["f"][q])]
        if len(have) < 5:
            continue
        us = [lib.pct(r["f"][q], r["ctrl"][q]) for r in have]
        out[q] = {"n": len(have), "sample_med": float(np.median([r["f"][q] for r in have])),
                  "sample_mean": float(np.mean([r["f"][q] for r in have])),
                  "ctrl_med": float(np.median([np.nanmedian(r["ctrl"][q]) for r in have])),
                  "ctrl_mean": float(np.mean([np.nanmean(r["ctrl"][q]) for r in have])),
                  "u": lib.summarize(us, [r["event"] for r in have])}
    return out


def public(r):
    return {k: r[k] for k in ("full_id", "tf", "direction", "n", "tags", "revision", "n_ctrl", "ctrl_source", "event", "f")}


def restrict(recs, mask_fn, min_n=15):
    """Keep only comparison windows passing mask_fn (class-definition filter); drop samples left with < min_n."""
    if mask_fn is None:
        return recs
    out = []
    for r in recs:
        m = mask_fn(r["ctrl"])
        if m.sum() >= min_n:
            out.append({**r, "ctrl": {q: v[m] for q, v in r["ctrl"].items()}, "n_ctrl": int(m.sum())})
    return out
