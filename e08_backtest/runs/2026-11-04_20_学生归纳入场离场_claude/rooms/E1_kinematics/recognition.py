"""E1_kinematics recognition diagnostic (re-runnable). Writes recognition.json next to this file.
Samples vs trend background (same datasets, same s, >10 bars from any sample, kit.in_trend). No forward returns.
  .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E1_kinematics/recognition.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM))
from common import build, collect, auc_table, winmax, kit  # noqa: E402
import score as SC  # noqa: E402

CN = timezone(timedelta(hours=8))
NAMES = ["lid_lift", "sync_turn", "lid_kick"]


def baselines(d, s):
    u = d["u"]
    body = s * (d["C"] - d["O"]) / u
    cnt = np.zeros(d["n"])
    for p in (3, 5, 10, 20):
        v = SC._vel(d, s, p)
        prior = np.vstack([SC._lag(v, k) for k in (1, 2, 3)])
        with np.errstate(all="ignore"):
            pm = np.nanmin(np.where(np.isnan(prior), np.inf, prior), axis=0)
        cnt += ((v > 0) & (pm <= 0)).astype(float)
    return {"base_body": body, "base_sync_count": cnt}


def allf(d, s):
    o = SC.scores(d, s); o.update(baselines(d, s)); return o


def ts(t):
    return datetime.fromtimestamp(int(t), CN).strftime("%Y-%m-%d %H:%M")


def cond_auc(pos, neg, name, ref, nb=5):
    rp = np.array([v for _, v in pos[ref]]); rn = np.concatenate(list(neg[ref].values()))
    xp = np.array([v for _, v in pos[name]]); xn = np.concatenate(list(neg[name].values()))
    edges = np.unique(np.nanquantile(rn, np.linspace(0, 1, nb + 1))[1:-1])
    bp = np.digitize(rp, edges); bn = np.digitize(rn, edges)
    acc = wt = 0.0
    for b in np.unique(bp):
        a = kit.auc(xp[bp == b], xn[bn == b])
        if not np.isnan(a):
            k = (bp == b).sum(); acc += a * k; wt += k
    return round(acc / wt, 3) if wt else None


def examples(pos, negidx, name, w):
    rows = sorted([(v, r) for r, v in pos[name] if not np.isnan(v)], key=lambda x: -x[0])
    fmt = lambda v, r: {"id": r["id"], "study": r["study"], "contract": r["contract_id"], "tf": r["tf"],
                        "dir": "long" if r["s"] > 0 else "short", "time": ts(r["t"]), "score": round(v, 3)}
    hits = [fmt(v, r) for v, r in rows[:5]]
    miss = [fmt(v, r) for v, r in rows[-5:][::-1]]
    cand = []
    for g, lst in negidx[name].items():
        for (cid, tf, s, bi) in lst:
            d = kit.load(cid, tf)
            arr = allf(d, s)[name]
            vals = winmax(arr, bi, w)
            k = np.argsort(-np.nan_to_num(vals, nan=-np.inf))[:3]
            for j in k:
                cand.append((float(vals[j]), cid, tf, s, int(d["T"][bi[j]])))
    cand.sort(key=lambda x: -x[0])
    seen, look = set(), []
    for v, cid, tf, s, t in cand:  # one per dataset for variety
        if (cid, tf) in seen:
            continue
        seen.add((cid, tf))
        look.append({"contract": cid, "tf": tf, "dir": "long" if s > 0 else "short", "time": ts(t), "score": round(v, 3)})
        if len(look) == 5:
            break
    return {"true_hits": hits, "lookalike_bg_top": look, "missed": miss}


def main():
    out = {"params": {"L": SC.L, "H": SC.H, "EPS": SC.EPS, "BASE3": SC.BASE3, "C_SYNC": SC.C_SYNC, "K_SYNC": SC.K_SYNC},
           "lookahead": {}}
    # 1) lookahead check on a spread of datasets / directions
    ok_all = True
    # one real sample dataset per tf (covers all 4 groups), both directions
    pick = {}
    for r in kit.entry_samples():
        pick.setdefault(r["tf"], (r["contract_id"], r["tf"]))
    for cid, tf in sorted(pick.values(), key=lambda x: x[1]):
        try:
            d = kit.load(cid, tf)
        except Exception as e:  # noqa: BLE001
            out["lookahead"][f"{cid}:{tf}"] = f"skip {e}"; ok_all = False; continue
        if d["n"] < 400:
            out["lookahead"][f"{cid}:{tf}"] = f"skip n={d['n']}"; continue
        for s in (1, -1):
            ok = kit.check_no_lookahead(SC.scores, d, s)
            out["lookahead"][f"{cid}:{tf}:{s}"] = ok; ok_all &= ok
    out["lookahead_pass"] = bool(ok_all)
    print("lookahead pass:", ok_all)

    samples, bg = build()
    out["n_samples"] = len(samples)
    out["n_bg"] = int(sum(len(x) for x in bg.values()))
    for w in (3, 0):
        pos, neg, negidx = collect(allf, samples, bg, w=w)
        key = f"win{w}"
        out[key] = {"auc": auc_table(pos, neg)}
        nbv = {nm: np.concatenate(list(neg[nm].values())) for nm in pos}
        out[key]["auc_by_study"] = {nm: {st: {h: round(kit.auc([v for r, v in pos[nm] if r["study"] == st and (h == "all" or r["half"] == h)], nbv[nm]), 3)
                                              for h in ("odd", "even", "all")} for st in ("0012", "0010")} for nm in pos}
        out[key]["auc_within_body_quintiles"] = {nm: cond_auc(pos, neg, nm, "base_body") for nm in NAMES}
        out[key]["auc_within_synccount_bins"] = {nm: cond_auc(pos, neg, nm, "base_sync_count") for nm in NAMES}
        out[key]["auc_within_lid_quintiles"] = {nm: cond_auc(pos, neg, nm, "lid_lift") for nm in NAMES + ["base_body"]}
        # rank correlation among scores on background
        X = np.vstack([nbv[nm] for nm in NAMES + ["base_body"]])
        okc = ~np.isnan(X).any(axis=0)
        R = np.argsort(np.argsort(X[:, okc], axis=1), axis=1)
        out[key]["spearman_bg"] = {"order": NAMES + ["base_body"], "matrix": np.round(np.corrcoef(R), 3).tolist()}
        if w == 3:
            out[key]["examples"] = {nm: examples(pos, negidx, nm, w) for nm in NAMES}
        print(f"=== window +-{w}")
        for nm in pos:
            t = out[key]["auc"][nm]
            print(f"{nm:16s}", "  ".join(f"{g}:{t[g]['odd']}/{t[g]['even']}" for g in kit.GROUPS + ["ALL"]))
        print("within body quintiles", out[key]["auc_within_body_quintiles"])
        print("within sync-count bins", out[key]["auc_within_synccount_bins"])
        print("within lid quintiles", out[key]["auc_within_lid_quintiles"])
    (ROOM / "recognition.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
