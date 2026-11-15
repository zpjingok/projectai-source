"""Run 96: greedy rule induction used by both routes (recognition only, no P&L).
A record = {"f": sample features, "ctrl": {feature: np.array over its comparison windows}, "event", "underlying"}.
A condition = (feature, ">=" or "<=", threshold). Thresholds are sample quantiles (10/25/50/75/90%); 0/1 flags use >= 1.
Greedy: add the condition that most raises J = (share of samples that satisfy all) - (share of comparison windows
that satisfy all); stop at 3 conditions or when J gains < 0.03. Shares are averaged per event (overlapping boxes /
other timeframes of the same move count once).
Check: leave one underlying out, induce on the rest, apply to the left-out one; pooled left-out shares are reported
next to the in-sample ones. If the left-out numbers collapse, the rule was fitted to noise.
"""
import numpy as np

QS = (10, 25, 50, 75, 90)


def _mask_s(r, c):
    v = r["f"].get(c[0])
    if v is None or not np.isfinite(v):
        return False
    return v >= c[2] if c[1] == ">=" else v <= c[2]


def _mask_c(r, c):
    v = r["ctrl"][c[0]]
    with np.errstate(invalid="ignore"):
        return (v >= c[2]) if c[1] == ">=" else (v <= c[2])


def rates(recs, conds):
    """(sample share, comparison share), each averaged per event."""
    ev = {}
    for r in recs:
        s = all(_mask_s(r, c) for c in conds)
        m = np.ones(len(next(iter(r["ctrl"].values()))), bool)
        for c in conds:
            m &= _mask_c(r, c)
        ev.setdefault(r["event"], []).append((float(s), float(m.mean()) if len(m) else np.nan))
    s = np.mean([np.mean([x[0] for x in v]) for v in ev.values()])
    c = np.nanmean([np.nanmean([x[1] for x in v]) for v in ev.values()])
    return float(s), float(c)


def candidates(recs, feats, flags):
    out = []
    for q in feats:
        if q in flags:
            out.append((q, ">=", 1.0))
            continue
        vals = np.array([r["f"][q] for r in recs if r["f"].get(q) is not None and np.isfinite(r["f"][q])], float)
        if len(vals) < 5:
            continue
        for p in QS:
            t = float(np.percentile(vals, p))
            if p <= 50:
                out.append((q, ">=", round(t, 3)))
            if p >= 50:
                out.append((q, "<=", round(t, 3)))
    return list(dict.fromkeys(out))


def greedy(recs, feats, flags, max_k=3, min_gain=0.03):
    cands, chosen, best_j, path = candidates(recs, feats, flags), [], 0.0, []
    for _ in range(max_k):
        top = None
        for c in cands:
            if any(c[0] == x[0] and c[1] == x[1] for x in chosen):
                continue
            s, cr = rates(recs, chosen + [c])
            j = s - cr
            if top is None or j > top[0]:
                top = (j, c, s, cr)
        if top is None or top[0] - best_j < min_gain:
            break
        best_j = top[0]
        chosen.append(top[1])
        path.append({"cond": list(top[1]), "sample": top[2], "ctrl": top[3]})
    return chosen, path


def cross_check(recs, feats, flags, key="underlying"):
    """Leave one group out. Returns pooled left-out (sample share, comparison share) and how often each
    condition's feature was picked."""
    groups = sorted({r[key] for r in recs})
    if len(groups) < 3:
        return None
    hits, picked = [], {}
    for g in groups:
        train = [r for r in recs if r[key] != g]
        test = [r for r in recs if r[key] == g]
        if len(train) < 8:
            continue
        chosen, _ = greedy(train, feats, flags)
        for c in chosen:
            picked[f"{c[0]} {c[1]}"] = picked.get(f"{c[0]} {c[1]}", 0) + 1
        for r in test:
            m = np.ones(len(next(iter(r["ctrl"].values()))), bool)
            for c in chosen:
                m &= _mask_c(r, c)
            hits.append((r["event"], float(all(_mask_s(r, c) for c in chosen)), float(m.mean())))
    ev = {}
    for e, s, c in hits:
        ev.setdefault(e, []).append((s, c))
    return {"folds": len(groups), "sample": float(np.mean([np.mean([x[0] for x in v]) for v in ev.values()])),
            "ctrl": float(np.mean([np.mean([x[1] for x in v]) for v in ev.values()])),
            "picked": dict(sorted(picked.items(), key=lambda x: -x[1]))}


def run_class(recs, feats, flags):
    if len(recs) < 10:
        return {"n": len(recs), "note": "too few to induce"}
    chosen, path = greedy(recs, feats, flags)
    return {"n": len(recs), "events": len({r["event"] for r in recs}), "path": path,
            "left_one_underlying_out": cross_check(recs, feats, flags)}
