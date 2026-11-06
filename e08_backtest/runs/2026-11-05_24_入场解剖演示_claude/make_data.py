"""Run 24 — not a backtest. Builds the data for the 入场解剖台 demo page (palm oil only).

ZPJ 2026-11-05: 先把入场点想明白，用几位学生的研究画个演示图一起看。
For each palm-oil example bar it exports a window of K lines + MAs, the five entry parts as percentiles
(same parts and ranking as run 23), and each student's geometry at the drawn bar (left-of-bar data only).
Bars after the drawn bar are exported too, but only for display; no score uses them.
Writes 入场解剖台.html (template.html with the data inlined).
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUN20 = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"
sys.path.insert(0, str(RUN20))
sys.dont_write_bytecode = True
import kit  # noqa: E402

HERE = Path(__file__).resolve().parent
BEFORE, AFTER = 70, 20
SHOW_AFTER = 40                      # bars drawn after t (veiled), so ZPJ can click a later entry he would have waited for
MAS = (3, 5, 10, 20, 35, 60)
PARTS = ["body", "E1", "E3", "E2", "E4"]
UTC = dt.timezone.utc


def room(name):
    spec = importlib.util.spec_from_file_location("score_" + name, RUN20 / "rooms" / name / "score.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E1, E2, E3, E4 = (room(r) for r in ("E1_kinematics", "E2_dispersion", "E3_kbar", "E4_path"))


def parts(d, s):
    return {"body": s * (d["C"] - d["O"]) / d["u"],
            "E1": E1.scores(d, s)["lid_lift"],
            "E3": E3.scores(d, s)["ma20_kiss"],
            "E2": E2.scores(d, s)["gap_retention"],
            "E4": E4.scores(d, s)["E4_drift_dead"]}


def pools(d):
    """In-trend reference distribution per part, both directions pooled (run 23 ranking)."""
    O, H, L, C, u = d["O"], d["H"], d["L"], d["C"], d["u"]
    prevC, prevu = np.r_[np.nan, C[:-1]], np.r_[np.nan, u[:-1]]
    with np.errstate(invalid="ignore"):
        bad = (H == L) | (np.abs(O - prevC) > 10 * prevu)
    acc = {k: [] for k in PARTS}
    cache = {}
    for s in (1, -1):
        P = parts(d, s); cache[s] = P
        ok = kit.in_trend(d, s) & ~bad
        for k in PARTS:
            ok &= np.isfinite(P[k])
        ok[:170] = False
        for k in PARTS:
            acc[k].append(P[k][ok])
    return {k: np.sort(np.concatenate(v)) for k, v in acc.items()}, cache


def pct(pool, x):
    out = np.full(len(x), np.nan)
    f = np.isfinite(x)
    out[f] = np.searchsorted(pool, x[f], side="right") / max(1, len(pool))
    return out


def geometry(d, s, t):
    """Each student's picture of bar t, from bars <= t only. Prices are real prices."""
    C, H, L, O, u, ma = d["C"], d["H"], d["L"], d["O"], d["u"], d["ma"]
    fav = H if s > 0 else -L
    adv = L if s > 0 else -H
    g = {}
    # E3: swing high j in the previous 15 bars, platform top, deepest point vs MA20, stop
    j = t - 15 + int(np.argmax(fav[t - 15:t]))
    top = fav[j + 1:t].max() if t - 1 - j >= 1 else fav[t - 1]
    dd = adv[j:t + 1] - s * ma[20][j:t + 1]
    k = j + int(np.nanargmin(dd))
    rng = H[k] - L[k]
    rej = ((C[k] - L[k]) / rng if s > 0 else (H[k] - C[k]) / rng) if rng > 0 else 0.5
    g["E3"] = {"swing": int(j - t), "top": float(s * top), "deep": int(k - t), "deep_px": float(s * adv[k]),
               "ma20_at_deep": float(ma[20][k]), "base_u": float(dd[k - j] / u[t]), "rej": float(rej),
               "stop": float(s * adv[j:t + 1].min()), "break_u": float((s * C[t] - top) / u[t])}
    # E1: pullback since the trend-side extreme of the last 20 bars; lid = MA paired with the deepest-pierced slower MA
    win = fav[t - 19:t + 1]
    age = int(np.argmax(win[::-1]))                 # bars since the trend-side extreme (ties -> most recent, as E1)
    a = t - age
    ladder = (3, 5, 10, 20, 35, 60)
    pierce = {}
    for q in ladder[1:]:
        pierce[q] = float(max(0.0, np.nanmax((s * ma[q][a:t + 1] - adv[a:t + 1]) / u[t])))
    weights = {p: pierce[ladder[i + 1]] + (0.1 if p == 3 else 0.0) for i, p in enumerate(ladder[:-1])}
    lid = max(weights, key=weights.get)
    vel = s * np.diff(ma[lid][a - 1:t + 1]) / u[t]
    vmin = float(min(0.0, np.nanmin(vel)))
    vhat = float(s * (C[t] - C[t - (lid - 2)]) / (lid * u[t]))
    # frozen-price extension of the lid MA for 3 bars: MA(t+h) if every new close equals C[t]
    ext, m = [], float(ma[lid][t])
    for h in range(1, 4):
        m += (C[t] - C[t + h - lid]) / lid
        ext.append(m)
    g["E1"] = {"pullback_start": int(a - t), "lid": int(lid), "pierce": {str(q): round(v, 2) for q, v in pierce.items()},
               "vmin": vmin, "vhat": vhat, "lift": float(vhat / (abs(vmin) + abs(vhat) + 0.05)), "ext": ext}
    # E4: pullback window [b, t-1] and its drift t
    p = t - 20 + int(np.argmax(fav[t - 20:t]))
    b = max(0, min(p, t - 1 - 5))
    seg = s * C[b:t]
    dc = np.diff(seg)
    n = max(len(dc), 1)
    sd = max(float(np.std(dc)) if len(dc) else 0.0, 0.25 * u[t - 1])
    drift = float((seg[-1] - seg[0]) / (sd * np.sqrt(n)))
    g["E4"] = {"start": int(b - t), "end": -1, "c_start": float(C[b]), "c_end": float(C[t - 1]), "drift_t": drift, "bars": int(n)}
    # E2: short fan S and long gap F; k = S peak in the last 20 bars, j = S trough after it
    c2 = E2.components(d, s)
    S, F = c2["S"], c2["F"]
    kk = t - 20 + int(np.nanargmax(S[t - 20:t]))
    jj = kk + int(np.nanargmin(S[kk:t + 1]))
    g["E2"] = {"k": int(kk - t), "j": int(jj - t), "S_k": float(S[kk]), "S_j": float(S[jj]), "F_k": float(F[kk]),
               "F_j": float(F[jj]), "rho": float((F[jj] - F[kk]) / (S[kk] - S[jj] + 0.5))}
    g["body"] = {"body_u": float(s * (C[t] - O[t]) / u[t]), "u": float(u[t])}
    return g, S, F


STALL_PER_DS = 5
SOLID_PER_DIR = 2


def _run28():
    path = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-05_28_good_k_score_claude" / "run.py"
    spec = importlib.util.spec_from_file_location("run28", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def stall(d, s, t):
    """Like p2701 60m 04-23 21:00 (tangle_where.py), bars <= t only:
    - over t-10..t-1 the pullback side never came within 0.8u of MA20 (stalled high, pullback still owed);
    - MA3 and MA5 crossed at least twice in that window (tangled);
    - bar t is a with-trend bar closing beyond the window's extreme (the tempting breakout);
    - MA20 moving with the trend at t, and fewer than 3 flat bars (H=L) in the last 20 (ZPJ skips inactive markets)."""
    m, u0, O, H, L, C = d["ma"], d["u"][t], d["O"], d["H"], d["L"], d["C"]
    if not np.isfinite(u0) or u0 <= 0:
        return False
    w = slice(t - 10, t)
    ext = L[w] if s > 0 else H[w]
    if np.min(s * (ext - m[20][w])) / u0 < 0.8:
        return False
    g = np.sign(s * (m[3][t - 11:t] - m[5][t - 11:t]))
    if np.sum(g[1:] != g[:-1]) < 2:
        return False
    top = H[w].max() if s > 0 else L[w].min()
    if s * (C[t] - O[t]) <= 0 or s * (C[t] - top) <= 0:
        return False
    return s * (m[20][t] - m[20][t - 1]) > 0 and np.sum(H[t - 19:t + 1] == L[t - 19:t + 1]) < 3


def r(x, nd=1):
    return [None if not np.isfinite(v) else round(float(v), nd) for v in x]


def example(d, pool, cache, s, t, kind, label, ids):
    lo, hi = max(0, t - BEFORE), min(d["n"], t + SHOW_AFTER + 1)
    P = cache[s]
    pc = {k: pct(pool[k], P[k][lo:hi]) for k in PARTS}
    comp = np.nanmean(np.vstack([pc[k] for k in PARTS]), axis=0)
    g, S, F = geometry(d, s, t)
    tm = [dt.datetime.fromtimestamp(int(x), UTC).strftime("%m-%d %H:%M") for x in d["T"][lo:hi]]
    return {"kind": kind, "label": label, "ids": ids, "contract": d["contract_id"].split(":")[1], "tf": d["tf"],
            "dir": int(s), "time": dt.datetime.fromtimestamp(int(d["T"][t]), UTC).strftime("%Y-%m-%d %H:%M"),
            "at": int(t - lo), "t": tm,
            "o": r(d["O"][lo:hi]), "h": r(d["H"][lo:hi]), "l": r(d["L"][lo:hi]), "c": r(d["C"][lo:hi]),
            "ma": {str(p): r(d["ma"][p][lo:hi], 2) for p in MAS},
            "pct": {k: r(pc[k], 3) for k in PARTS}, "comp": r(comp, 3),
            "S": r(S[lo:hi], 3), "F": r(F[lo:hi], 3), "geo": g,
            "score_at": {k: round(float(pc[k][t - lo]), 3) if np.isfinite(pc[k][t - lo]) else None for k in PARTS},
            "comp_at": round(float(comp[t - lo]), 3)}


def main():
    samples = [x for x in kit.entry_samples() if "DCE.p" in x["contract_id"]]
    data, seen = [], {}
    cache_ds = {}

    def ds(cid, tf):
        if (cid, tf) not in cache_ds:
            d = kit.load(cid, tf)
            pool, cache = pools(d)
            cache_ds[(cid, tf)] = (d, pool, cache)
        return cache_ds[(cid, tf)]

    for x in samples:
        d, pool, cache = ds(x["contract_id"], x["tf"])
        t = kit.bar_index(d, x["t"])
        if t < 200 or t >= d["n"]:
            continue
        key = (x["contract_id"], x["tf"], t, x["s"])
        tag = f"{x['study']} {x['id']}"
        if key in seen:
            seen[key]["ids"].append(tag)
            continue
        e = example(d, pool, cache, x["s"], t, "drawn", "你画的", [tag])
        seen[key] = e
        data.append(e)
    # background examples on the busiest palm datasets: high composite but never drawn, and big body but low story
    drawn_idx = {}
    for (cid, tf, t, s) in seen:
        drawn_idx.setdefault((cid, tf), []).append(t)
    for cid, tf in [("tianqin:KQ.i@DCE.p", "15m"), ("tianqin:KQ.i@DCE.p", "10m"), ("tianqin:DCE.p2701", "15m"), ("tianqin:DCE.p2701", "60m")]:
        d, pool, cache = ds(cid, tf)
        near = np.array(drawn_idx.get((cid, tf), [-10 ** 6]))
        for kind, label in (("high", "分高但你没画"), ("bodyonly", "实体大但其他分低")):
            cands = []
            for s in (1, -1):
                P = cache[s]
                pc = {k: pct(pool[k], P[k]) for k in PARTS}
                trend = kit.in_trend(d, s)
                comp = np.nanmean(np.vstack([pc[k] for k in PARTS]), axis=0)
                story = np.nanmean(np.vstack([pc[k] for k in PARTS[1:]]), axis=0)
                for t in range(220, d["n"] - AFTER - 1):
                    if not trend[t] or np.min(np.abs(near - t)) < 40:
                        continue
                    if kind == "high" and np.isfinite(comp[t]):
                        cands.append((comp[t], s, t))
                    if kind == "bodyonly" and np.isfinite(story[t]) and pc["body"][t] >= 0.95:
                        cands.append((-story[t], s, t))
            cands.sort(reverse=True)
            picked = []
            for _, s, t in cands:
                if all(abs(t - u) > 80 for _, u in picked):
                    picked.append((s, t))
                if len(picked) == 2:
                    break
            for s, t in picked:
                data.append(example(d, pool, cache, s, t, kind, label, []))
                drawn_idx.setdefault((cid, tf), []).append(t)       # keep the stall batch away from these too
    stall_T = []                                                     # one stall per market moment across palm series
    # ZPJ 2026-11-05 go: bars like 04-23 (tangle stalled far above MA20, then a bar breaks the tangle). He marks
    # whether a later fan-out he would wait for shows up (click it) or not (no entry). Labeling set, not a backtest.
    for cid, tf in [("tianqin:KQ.i@DCE.p", "15m"), ("tianqin:KQ.i@DCE.p", "10m"), ("tianqin:DCE.p2701", "15m"), ("tianqin:DCE.p2701", "60m")]:
        d, pool, cache = ds(cid, tf)
        near = np.array(drawn_idx.get((cid, tf), [-10 ** 6]))
        cands = []
        for s in (1, -1):
            trend = kit.in_trend(d, s)
            for t in range(220, d["n"] - SHOW_AFTER - 1):
                if trend[t] and np.min(np.abs(near - t)) >= 40 and stall(d, s, t):
                    cands.append((s, t))
        rng = np.random.default_rng(24)
        picked = []
        for i in rng.permutation(len(cands)):
            s, t = cands[i]
            if all(abs(t - q) > 80 for _, q in picked) and all(abs(int(d["T"][t]) - x) > 86400 for x in stall_T):
                picked.append((s, t))
                stall_T.append(int(d["T"][t]))
            if len(picked) == STALL_PER_DS:
                break
        print(f"stall {cid.split(':')[1]} {tf}: {len(cands)} candidate bars, showing {len(picked)}")
        for s, t in picked:
            data.append(example(d, pool, cache, s, t, "stall", "高处缠绕", []))
            drawn_idx.setdefault((cid, tf), []).append(t)
    # ZPJ 2026-11-05 go (run 28): his good K and the solid K he never drew look the same as K bars (AUC 0.50).
    # Show solid K he did not draw (good-K score top 10% of in-trend bars, run 28 definition); he says good / not good
    # and why, which tells what he reads outside the K. Labeling set, not a backtest.
    R28 = _run28()
    solid_T = []
    for cid, tf in [("tianqin:KQ.i@DCE.p", "15m"), ("tianqin:KQ.i@DCE.p", "60m"), ("tianqin:KQ.i@DCE.p", "1d"), ("tianqin:DCE.p2701", "15m")]:
        d, pool, cache = ds(cid, tf)
        near = np.array(drawn_idx.get((cid, tf), [-10 ** 6]))
        K = {s: R28.kparts(d, s) for s in (1, -1)}
        ok = {}
        for s in (1, -1):
            o = kit.in_trend(d, s) & np.all([np.isfinite(K[s][k]) for k in R28.KPARTS], axis=0)
            o[:220] = False
            o[d["n"] - SHOW_AFTER - 1:] = False
            ok[s] = o
        kp = {k: np.sort(np.concatenate([K[s][k][ok[s]] for s in (1, -1)])) for k in R28.KPARTS}
        sc = {s: np.mean([R28.pct_in(kp[k], K[s][k]) for k in R28.KPARTS], axis=0) for s in (1, -1)}
        q90 = np.quantile(np.concatenate([sc[s][ok[s]] for s in (1, -1)]), 0.9)
        rng = np.random.default_rng(28)
        picked = []
        for s in (1, -1):
            cands = [t for t in np.where(ok[s] & (sc[s] >= q90))[0] if np.min(np.abs(near - t)) >= 40]
            took = 0
            for i in rng.permutation(len(cands)):
                t = int(cands[i])
                if all(abs(t - q) > 80 for _, q in picked) and all(abs(int(d["T"][t]) - x) > 86400 for x in solid_T):
                    picked.append((s, t)); solid_T.append(int(d["T"][t])); took += 1
                if took == SOLID_PER_DIR:
                    break
        print(f"solid K {cid.split(':')[1]} {tf}: showing {len(picked)}")
        for s, t in picked:
            data.append(example(d, pool, cache, s, t, "solidk", "结实K没画", []))
    order = {"drawn": 0, "high": 1, "bodyonly": 2, "stall": 3, "solidk": 4}
    tf_rank = {tf: i for i, tf in enumerate(["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"])}
    data.sort(key=lambda e: (order[e["kind"]], tf_rank.get(e["tf"], 99), e["time"]))
    def clean(x):
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, list):
            return [clean(v) for v in x]
        if isinstance(x, float) and not np.isfinite(x):
            return None
        return x

    prior = {}
    rev_path = HERE / "zpj_review.json"
    if rev_path.exists():
        for r in json.loads(rev_path.read_text(encoding="utf-8"))["reviews"]:
            prior[f"{r['contract_id'].split(':')[1]}|{r['tf']}|{r['dir']}|{r['time']}"] = {"verdict": r["verdict"], "note": r["note"]}
    # labels ZPJ exported from the page (newest file wins), so they survive a cleared browser
    for f in sorted(HERE.glob("zpj_labels_*.json")):
        for lab in json.loads(f.read_text(encoding="utf-8"))["labels"]:
            prior[lab["key"]] = {k: v for k, v in lab.items() if k in ("verdict", "note", "pick", "pick_offset") and v is not None}
    payload = json.dumps(clean({"generated": dt.datetime.now(UTC).strftime("%Y-%m-%d"), "examples": data, "prior_labels": prior}),
                         ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "template.html").read_text(encoding="utf-8").replace("__DATA__", payload)
    (HERE / "入场解剖台.html").write_text(html, encoding="utf-8")
    # offline English copy (ZPJ 2026-11-05): system fonts, no network
    html_en = (HERE / "template_en.html").read_text(encoding="utf-8").replace("__DATA__", payload)
    (HERE / "entry_anatomy.html").write_text(html_en, encoding="utf-8")
    print(len(data), "examples;", sum(e["kind"] == "drawn" for e in data), "drawn;", f"{len(payload) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
