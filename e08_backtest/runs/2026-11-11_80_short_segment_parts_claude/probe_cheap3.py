#!/usr/bin/env python3
"""Run 80 (Claude): parts for the short-segment account, one at a time, on single-chart gear signals (3m-15m).
Pre-registration: prereg.md in this folder (written before the first run). Not mainline, no live config touched.
Outputs: results.json, trades.csv, report.md (report numbers come from results.json only).
Usage: run.py [--symbols a,b] [--tfs 5m,10m]"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r56)

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF = int(dt.datetime(2026, 11, 11, 15, 0, tzinfo=dt.timezone.utc).timestamp())  # bar epochs = Beijing wall clock stored as UTC
TFS = ("3m", "5m", "10m", "15m")
PAIR = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
FEE_MULT = 1.03
SEED = 20261111
BOOT = 500
COST = {r["code"]: r for r in json.loads((HERE.parent / "2026-11-11_77_cost_table_claude" / "cost_table.json").read_text(encoding="utf-8"))}


def load(sym: str, tf: str):
    sec = core.TF_SECONDS[tf]
    raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    return [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUTOFF]


def fast_exit(side, e, ep, risk, P):
    """Stop = structural stop; exit at the close where MA3 crosses back through MA5 against the trade; 48-bar cap."""
    O, H, L, C, M, V, n = P["O"], P["H"], P["L"], P["C"], P["M"], P["valid"], P["n"]
    sl = ep - side * risk
    armed = M[3][e] is not None and M[5][e] is not None and side * (M[3][e] - M[5][e]) >= 0
    for i in range(e + 1, n):
        if not V[i]:
            continue
        if side * (O[i] - sl) <= 0:
            return side * (O[i] - ep) / risk, i, "gap"
        if (side == 1 and L[i] <= sl) or (side == -1 and H[i] >= sl):
            return -1.0, i, "sl"
        d = side * (M[3][i] - M[5][i])
        if armed and d < 0:
            return side * (C[i] - ep) / risk, i, "x35"
        if d >= 0:
            armed = True
        if i - e >= 48:
            return side * (C[i] - ep) / risk, i, "t48"
    return None, n - 1, "open"


def seg(side, e, ep, atr, s, P):
    """1 if price reaches +U before -U within 2s bars, U = 0.5*ATR*sqrt(s); None if the future is too short."""
    H, L, n = P["H"], P["L"], P["n"]
    if e + 2 * s > n - 1:
        return None
    U = 0.5 * atr * math.sqrt(s)
    for i in range(e + 1, e + 2 * s + 1):
        up = (H[i] - ep) if side == 1 else (ep - L[i])
        dn = (ep - L[i]) if side == 1 else (H[i] - ep)
        if dn >= U:
            return 0
        if up >= U:
            return 1
    return 0


def features(side, e, gear, risk, tick, fee_ticks, P):
    M, A = P["M"], P["A"]
    pf, ps = PAIR[gear]
    a = A[e]

    def v(p, i):
        if i < 1 or M[p][i] is None or M[p][i - 1] is None or not A[i]:
            return None
        return side * (M[p][i] - M[p][i - 1]) / A[i]

    out = {"rainbow": None, "cost_share": (fee_ticks * FEE_MULT + 1.0) / (a / tick), "K": None, "rho": None, "pb_len": None}
    if all(M[p][e] is not None for p in (35, 60, 120)):
        out["rainbow"] = bool(side * (M[35][e] - M[60][e]) > 0 and side * (M[60][e] - M[120][e]) > 0)
    j, skipped = e, 0
    while skipped < 3 and j > 1 and (v(pf, j) or 0) > 0:
        j -= 1; skipped += 1
    vf = v(pf, j)
    if vf is None or vf > 0:
        return out
    end = j
    while j > 4 and end - j < 30 and (v(pf, j) is not None and v(pf, j) <= 0):
        j -= 1
    start = j + 1
    pb = [v(ps, i) for i in range(start, end + 1)]
    pre_s = [v(ps, i) for i in range(start - 3, start)]
    pre_f = [v(pf, i) for i in range(start - 3, start)]
    if not pb or any(x is None for x in pb + pre_s + pre_f):
        return out
    out["pb_len"] = len(pb)
    ms, mf = sum(pre_s) / 3, sum(pre_f) / 3
    if ms > 0:
        out["K"] = (sum(pb) / len(pb)) / ms
    if mf > 0:
        out["rho"] = ms / mf
    return out


def cluster_of(sym, ts):
    y, w, _ = dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).isocalendar()
    return f"{sym}|{y}-{w:02d}"


def boot_mean(vals, clusters, rng):
    """mean and cluster-bootstrap z vs 0."""
    vals = np.asarray(vals, float)
    if len(vals) < 30:
        return {"n": int(len(vals)), "mean": float(vals.mean()) if len(vals) else None, "z": None}
    ids = {c: k for k, c in enumerate(dict.fromkeys(clusters))}
    ci = np.array([ids[c] for c in clusters])
    S = np.bincount(ci, weights=vals, minlength=len(ids)); N = np.bincount(ci, minlength=len(ids)).astype(float)
    pick = rng.integers(0, len(ids), size=(BOOT, len(ids)))
    bm = S[pick].sum(1) / N[pick].sum(1)
    sd = bm.std(ddof=1)
    return {"n": int(len(vals)), "mean": float(vals.mean()), "z": float(vals.mean() / sd) if sd > 0 else None}


def boot_diff(va, ca, vb, cb, rng):
    """mean(A) - mean(B) and its cluster-bootstrap z (clusters shared between the two groups)."""
    va, vb = np.asarray(va, float), np.asarray(vb, float)
    if len(va) < 30 or len(vb) < 30:
        return {"diff": None, "z": None}
    ids = {c: k for k, c in enumerate(dict.fromkeys(list(ca) + list(cb)))}
    ia, ib = np.array([ids[c] for c in ca]), np.array([ids[c] for c in cb])
    m = len(ids)
    SA, NA = np.bincount(ia, weights=va, minlength=m), np.bincount(ia, minlength=m).astype(float)
    SB, NB = np.bincount(ib, weights=vb, minlength=m), np.bincount(ib, minlength=m).astype(float)
    pick = rng.integers(0, m, size=(BOOT, m))
    na, nb = NA[pick].sum(1), NB[pick].sum(1)
    ok = (na > 0) & (nb > 0)
    d = SA[pick].sum(1)[ok] / na[ok] - SB[pick].sum(1)[ok] / nb[ok]
    point = va.mean() - vb.mean()
    sd = d.std(ddof=1)
    return {"diff": float(point), "z": float(point / sd) if sd > 0 else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="")
    ap.add_argument("--tfs", default="")
    args = ap.parse_args()
    t0 = time.time()
    codes = [c for c in COST if not args.symbols or c in args.symbols.split(",")]
    tfs = [t for t in TFS if not args.tfs or t in args.tfs.split(",")]
    rng_np = np.random.default_rng(SEED)
    T, RND, inv = [], [], []
    for code in codes:
        sym = f"KQ.i@{code}"
        tick = COST[code]["tick"]; fee_ticks = COST[code]["fee_intraday_ticks"]
        for tf in tfs:
            bb = load(sym, tf)
            if len(bb) < 400:
                continue
            P = r56.prepare_series(bb)
            sigs = r56.generate_single_chart_signals(P, bb, tf, tick, enabled_gears=(2, 3, 1))
            inv.append({"symbol": code, "tf": tf, "bars": len(bb), "first": bb[0]["time"], "last": bb[-1]["time"], "signals": len(sigs)})
            ks = []
            for s in sigs:
                side, e, ep, risk, gear = int(s["side"]), int(s["entry_idx"]), float(s["entry_p"]), float(s["risk"]), int(s["gear"])
                a = P["A"][e]
                r, xi, why = fast_exit(side, e, ep, risk, P)
                x0 = r56.simulate_exit_x2(s, P, bb, max_bars=48)
                f = features(side, e, gear, risk, tick, fee_ticks, P)
                c1 = (fee_ticks * FEE_MULT + 1.0) * tick / risk
                c2 = (fee_ticks * FEE_MULT + 2.0) * tick / risk
                ks.append(risk / a)
                T.append({"symbol": code, "tf": tf, "ts": int(s["entry_ts"]), "side": side, "gear": gear, "stop_ticks": risk / tick, "stop_atr": risk / a,
                          "fast_r": r, "fast_why": why, "fast_bars": xi - e, "x0_r": float(x0["ret_r"]), "c1": c1, "c2": c2,
                          "seg": seg(side, e, ep, a, PAIR[gear][1], P), "cluster": cluster_of(code, s["entry_ts"]), **f})
            if not sigs:
                continue
            kmed = float(np.median(ks)); gears = [int(s["gear"]) for s in sigs]
            M35, A, C, n = P["M"][35], P["A"], P["C"], P["n"]
            cand = [i for i in range(130, n - 2) if P["valid"][i] and A[i] and M35[i] is not None and M35[i - 1] is not None and M35[i] != M35[i - 1]]
            if not cand:
                continue
            for i in rng_np.choice(cand, size=min(len(cand), 3 * len(sigs)), replace=False):
                i = int(i); side = 1 if M35[i] > M35[i - 1] else -1
                risk = max(kmed * A[i], 0.5 * A[i]); gear = gears[int(rng_np.integers(0, len(gears)))]
                r, xi, why = fast_exit(side, i, C[i], risk, P)
                RND.append({"symbol": code, "tf": tf, "ts": int(bb[i]["time"]), "fast_r": r, "c1": (fee_ticks * FEE_MULT + 1.0) * tick / risk,
                            "c2": (fee_ticks * FEE_MULT + 2.0) * tick / risk, "seg": seg(side, i, C[i], A[i], PAIR[gear][1], P), "cluster": cluster_of(code, bb[i]["time"])})
            print(f"{code} {tf}: bars {len(bb)} signals {len(sigs)}  ({time.time() - t0:.0f}s)", flush=True)

    closed = [t for t in T if t["fast_r"] is not None]
    for t in closed:
        t["fast_n1"], t["fast_n2"] = t["fast_r"] - t["c1"], t["fast_r"] - t["c2"]
        t["x0_n1"], t["x0_n2"] = t["x0_r"] - t["c1"], t["x0_r"] - t["c2"]
    rclosed = [t for t in RND if t["fast_r"] is not None]
    for t in rclosed:
        t["fast_n1"], t["fast_n2"] = t["fast_r"] - t["c1"], t["fast_r"] - t["c2"]
    med_cost = float(np.median([t["cost_share"] for t in closed]))
    for t in closed:
        t["g_rainbow"] = None if t["rainbow"] is None else ("有彩虹" if t["rainbow"] else "没有彩虹")
        t["g_cost"] = "便宜" if t["cost_share"] <= med_cost else "贵"
        t["g_K"] = None if t["K"] is None else ("没被拖慢(K≥1)" if t["K"] >= 1 else "被拖慢(K<1)")
        t["g_rho"] = None if t["rho"] is None else ("行情还新(ρ<0.5)" if t["rho"] < 0.5 else "接近平行(ρ≥0.5)")

    rng = np.random.default_rng(SEED + 1)

    def block(rows, with_x0=True):
        cl = [t["cluster"] for t in rows]
        sg = [t for t in rows if t["seg"] is not None]
        b = {"n": len(rows), "win_pct_fast_n1": 100 * float(np.mean([t["fast_n1"] > 0 for t in rows])) if rows else None,
             "fast_n1": boot_mean([t["fast_n1"] for t in rows], cl, rng), "fast_n2": boot_mean([t["fast_n2"] for t in rows], cl, rng),
             "seg": {"n": len(sg), "share": float(np.mean([t["seg"] for t in sg])) if sg else None}}
        if with_x0:
            b["x0_n1"] = boot_mean([t["x0_n1"] for t in rows], cl, rng)
            b["x0_n2"] = boot_mean([t["x0_n2"] for t in rows], cl, rng)
            b["fast_minus_x0_n1"] = boot_mean([t["fast_n1"] - t["x0_n1"] for t in rows], cl, rng)
            b["win_pct_x0_n1"] = 100 * float(np.mean([t["x0_n1"] > 0 for t in rows])) if rows else None
            b["median_bars_fast"] = float(np.median([t["fast_bars"] for t in rows])) if rows else None
        return b

    res = {"run": 80, "data_cutoff": DATA_CUTOFF, "seed": SEED, "boot": BOOT, "fee_mult": FEE_MULT, "inventory": inv,
           "counts": {"signals": len(T), "closed": len(closed), "still_open_at_cutoff": len(T) - len(closed), "random_closed": len(rclosed)},
           "median_cost_share": med_cost, "overall": {}, "vs_random": {}, "factors": {}}
    for tf in list(tfs) + ["all"]:
        rows = [t for t in closed if tf == "all" or t["tf"] == tf]
        rr = [t for t in rclosed if tf == "all" or t["tf"] == tf]
        res["overall"][tf] = {"signals": block(rows), "random": block(rr, with_x0=False)}
        d = boot_diff([t["fast_n1"] for t in rows], [t["cluster"] for t in rows], [t["fast_n1"] for t in rr], [t["cluster"] for t in rr], rng)
        sa, sb = [t for t in rows if t["seg"] is not None], [t for t in rr if t["seg"] is not None]
        ds = boot_diff([t["seg"] for t in sa], [t["cluster"] for t in sa], [t["seg"] for t in sb], [t["cluster"] for t in sb], rng)
        res["vs_random"][tf] = {"fast_n1": d, "seg": ds}
    for key, good, bad in (("g_rainbow", "有彩虹", "没有彩虹"), ("g_cost", "便宜", "贵"), ("g_K", "没被拖慢(K≥1)", "被拖慢(K<1)"), ("g_rho", "行情还新(ρ<0.5)", "接近平行(ρ≥0.5)")):
        fac = {"good": good, "bad": bad, "na": sum(t[key] is None for t in closed), "by_tf": {}}
        for tf in list(tfs) + ["all"]:
            rows = [t for t in closed if tf == "all" or t["tf"] == tf]
            A_, B_ = [t for t in rows if t[key] == good], [t for t in rows if t[key] == bad]
            sa, sb = [t for t in A_ if t["seg"] is not None], [t for t in B_ if t["seg"] is not None]
            fac["by_tf"][tf] = {"good": block(A_), "bad": block(B_),
                                "diff_fast_n1": boot_diff([t["fast_n1"] for t in A_], [t["cluster"] for t in A_], [t["fast_n1"] for t in B_], [t["cluster"] for t in B_], rng),
                                "diff_fast_n2": boot_diff([t["fast_n2"] for t in A_], [t["cluster"] for t in A_], [t["fast_n2"] for t in B_], [t["cluster"] for t in B_], rng),
                                "diff_seg": boot_diff([t["seg"] for t in sa], [t["cluster"] for t in sa], [t["seg"] for t in sb], [t["cluster"] for t in sb], rng)}
        signs = [fac["by_tf"][tf]["diff_fast_n1"]["diff"] for tf in tfs]
        fac["tf_same_sign_as_pooled"] = sum(1 for x in signs if x is not None and fac["by_tf"]["all"]["diff_fast_n1"]["diff"] is not None and (x > 0) == (fac["by_tf"]["all"]["diff_fast_n1"]["diff"] > 0))
        a = fac["by_tf"]["all"]
        fac["verdict_useful"] = bool(a["diff_fast_n1"]["z"] is not None and a["diff_fast_n1"]["z"] >= 2 and a["diff_seg"]["diff"] is not None and a["diff_seg"]["diff"] > 0 and fac["tf_same_sign_as_pooled"] >= 3)
        res["factors"][key] = fac
    # by symbol (pooled TFs), fast exit
    res["by_symbol"] = {}
    for code in codes:
        rows = [t for t in closed if t["symbol"] == code]
        if rows:
            res["by_symbol"][code] = {"n": len(rows), "fast_n1_sum": float(sum(t["fast_n1"] for t in rows)), "fast_n1_mean": float(np.mean([t["fast_n1"] for t in rows])),
                                      "fast_n2_mean": float(np.mean([t["fast_n2"] for t in rows])), "x0_n1_mean": float(np.mean([t["x0_n1"] for t in rows])),
                                      "median_cost_share": float(np.median([t["cost_share"] for t in rows]))}
    res["elapsed_sec"] = round(time.time() - t0, 1)
    (HERE / "probe_cheap3_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cols = ["symbol", "tf", "ts", "side", "gear", "stop_ticks", "stop_atr", "fast_r", "fast_why", "fast_bars", "x0_r", "c1", "c2", "seg", "rainbow", "cost_share", "K", "rho", "pb_len", "cluster"]
    with (HERE / "probe_cheap3_trades.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(T)
    print(f"done: signals {len(T)}, closed {len(closed)}, random {len(rclosed)}, {res['elapsed_sec']}s")


if __name__ == "__main__":
    main()
