#!/usr/bin/env python3
"""Run 81 (Claude): "bulge + impulse K" entry in ZPJ's words, four exits, all native timeframes 3m-1d.
Pre-registration: prereg.md in this folder (written before the first run). Not mainline, no live config touched.
Outputs: results.json, trades.csv, coverage.json. Report: make_report.py. Gallery: make_gallery.py.
Usage: run.py [--symbols a,b] [--tfs 5m,60m] [--skip-coverage]"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import json
import re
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


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r56 = _load("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r80 = _load("r80", HERE.parent / "2026-11-11_80_short_segment_parts_claude" / "run.py")   # boot_mean, boot_diff, cluster_of, fast-exit helpers

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF = int(dt.datetime(2026, 11, 11, 15, 0, tzinfo=dt.timezone.utc).timestamp())  # bar epochs = Beijing wall clock stored as UTC
TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
INTRADAY_FEE_TFS = ("3m", "5m", "10m", "15m")
PAIRS = ((10, 20), (20, 35), (5, 10))
FEE_MULT = 1.03
SEED = 20261111
CAP = 96
EXITS = ("E1", "E2", "E3", "E4", "X0")
COST = {r["code"]: r for r in json.loads((HERE.parent / "2026-11-11_77_cost_table_claude" / "cost_table.json").read_text(encoding="utf-8"))}
PROD = {c.split(".")[1].upper(): c for c in COST}


def bulge_state(P, i, side, pf, ps):
    """Conditions 1-4 of prereg.md at bar i for one pair; returns descriptive numbers or None."""
    M, A = P["M"], P["A"]
    Mf, Ms = M[pf], M[ps]

    def ok(k):
        return k >= 1 and A[k] and Mf[k] is not None and Ms[k] is not None and Mf[k - 1] is not None and Ms[k - 1] is not None

    def vf(k):
        return side * (Mf[k] - Mf[k - 1]) / A[k]

    def vs(k):
        return side * (Ms[k] - Ms[k - 1]) / A[k]

    def gap(k):
        return side * (Mf[k] - Ms[k]) / A[k]

    if not ok(i) or gap(i) <= 0 or vs(i) <= 0 or vf(i) <= 0:
        return None
    j, skipped = i, 0
    while skipped < 3 and ok(j) and vf(j) > 0:
        j -= 1; skipped += 1
    if not ok(j) or vf(j) > 0:
        return None
    end = j
    while ok(j) and vf(j) <= 0 and end - j < 30:
        j -= 1
    start = j + 1
    if not all(ok(k) for k in range(start - 3, i + 1)):
        return None
    if any(vs(k) <= 0 for k in range(start, i + 1)) or any(gap(k) <= 0 for k in range(start, i + 1)):
        return None
    if gap(start - 1) <= gap(i):
        return None
    pre = [vs(k) for k in range(start - 3, start)]
    pb = [vs(k) for k in range(start, end + 1)]
    peak = max(gap(k) for k in range(max(1, start - 12), start) if ok(k))
    mpre = sum(pre) / 3
    return {"pb_len": end - start + 1, "peak_gap": peak, "gap_now": gap(i), "K": (sum(pb) / len(pb)) / mpre if mpre > 0 else None}


def new_signals(P, bb, tick):
    """The N entry: bulge state + impulse K + MA3 turning with the trade (prereg.md)."""
    O, H, L, C, M, A, V, n = P["O"], P["H"], P["L"], P["C"], P["M"], P["A"], P["valid"], P["n"]
    out, last = [], -999
    for i in range(130, n - 1):
        if i - last < 6 or not V[i] or not A[i] or M[3][i] is None or M[3][i - 1] is None:
            continue
        a = A[i]; rng = H[i] - L[i]
        if rng <= 0:
            continue
        for side in (1, -1):
            body = side * (C[i] - O[i]) / a
            wick = ((min(O[i], C[i]) - L[i]) if side == 1 else (H[i] - max(O[i], C[i]))) / rng
            trig = "body" if body >= 1.0 else ("wick" if (wick >= 0.5 and rng / a >= 1.0) else None)
            if trig is None or side * (M[3][i] - M[3][i - 1]) <= 0:
                continue
            hit = None
            for pf, ps in PAIRS:
                st = bulge_state(P, i, side, pf, ps)
                if st:
                    hit = (pf, ps, st); break
            if hit is None:
                continue
            ep = C[i]
            sl = (min(L[i], L[i - 1]) - tick) if side == 1 else (max(H[i], H[i - 1]) + tick)
            risk = max(abs(ep - sl), 0.5 * a)
            out.append({"side": side, "entry_idx": i, "entry_ts": int(bb[i]["time"]), "entry_p": ep, "risk": risk, "pair": f"{hit[0]}/{hit[1]}",
                        "trig": trig, "body": body, **hit[2]})
            last = i
            break
    return out


def sim_exits(side, e, ep, risk, P):
    """R for E1 (MA3 x MA5), E2 (reverse good K), E3 (chandelier X-CH3), E4 (E1 or E2). None = still open at data end."""
    O, H, L, C, M, A, V, n = P["O"], P["H"], P["L"], P["C"], P["M"], P["A"], P["valid"], P["n"]
    sl0 = ep - side * risk
    res = {"E1": None, "E2": None, "E3": None, "E4": None}
    bars = {}
    armed = M[3][e] is not None and M[5][e] is not None and side * (M[3][e] - M[5][e]) >= 0
    best, sl3 = 0.0, sl0
    for i in range(e + 1, n):
        if not V[i]:
            continue
        gap_out = side * (O[i] - sl0) <= 0
        hit = (side == 1 and L[i] <= sl0) or (side == -1 and H[i] >= sl0)
        d = side * (M[3][i] - M[5][i]) if (M[3][i] is not None and M[5][i] is not None) else 0.0
        x35 = armed and d < 0
        rev = bool(A[i]) and (-side * (C[i] - O[i]) / A[i] >= 1.0)
        for k, rule in (("E1", x35), ("E2", rev), ("E4", x35 or rev)):
            if res[k] is not None:
                continue
            if gap_out:
                res[k] = side * (O[i] - ep) / risk
            elif hit:
                res[k] = -1.0
            elif rule or i - e >= CAP:
                res[k] = side * (C[i] - ep) / risk
            if res[k] is not None:
                bars[k] = i - e
        if d >= 0:
            armed = True
        if res["E3"] is None:
            if side * (O[i] - sl3) <= 0:
                res["E3"] = side * (O[i] - ep) / risk
            elif (side == 1 and L[i] <= sl3) or (side == -1 and H[i] >= sl3):
                res["E3"] = side * (sl3 - ep) / risk
            else:
                best = max(best, (H[i] - ep) if side == 1 else (ep - L[i]))
                if best < 2 * risk and i - e >= 48:
                    res["E3"] = side * (C[i] - ep) / risk
                elif best >= 3 * risk and A[i]:
                    sl3 = max(sl3, ep + best - 3 * A[i]) if side == 1 else min(sl3, ep - best + 3 * A[i])
                    if side * (C[i] - sl3) <= 0:
                        res["E3"] = side * (C[i] - ep) / risk
            if res["E3"] is not None:
                bars["E3"] = i - e
        if all(v is not None for v in res.values()):
            break
    return res, bars


def load_series(sym, tf, contract_id=None):
    raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=contract_id or f"tianqin:{sym}", copy_result=False)["bars"]
    sec = core.TF_SECONDS.get(tf)
    return [b for b in raw if b.get("is_complete", True) and (int(b["time"]) + sec <= CUTOFF if sec else int(b["time"]) <= CUTOFF)]


def tick_of(sym):
    m = re.search(r"\.([A-Za-z]+)\d*$", sym)
    code = PROD.get(m.group(1).upper()) if m else None
    return COST[code]["tick"] if code else 1.0


def coverage():
    """Do the N / G entries fire within +-2 bars of ZPJ's marked points, on the sample's own contract and timeframe?"""
    pts = []
    for st, key in (("0012", "main_judgment_time"), ("0015", "pullback_end_points")):
        for fp in sorted((ROOT / "strategy-research-v2").glob(f"STR-V2-{st}*/系统记录/samples/S-*.json")):
            d = json.loads(fp.read_text(encoding="utf-8"))
            if d.get("deleted"):
                continue
            direction = d.get("direction") or d.get("evolution_direction")
            if direction not in ("long", "short"):
                continue
            ts = [int(d[key])] if (st == "0012" and d.get(key) is not None) else [int(p["time"]) for p in (d.get(key) or [])] if st == "0015" else []
            for t in ts:
                pts.append({"sample": f"STR-V2-{st}/{d['id']}", "cid": d["contract_id"], "tf": d["timeframe"], "side": 1 if direction == "long" else -1, "t": t})
    cache, rows = {}, []
    for p in pts:
        key = (p["cid"], p["tf"])
        if key not in cache:
            try:
                sym = p["cid"].split(":", 1)[1]
                bb = load_series(sym, p["tf"], p["cid"])
                if len(bb) < 200:
                    cache[key] = None
                else:
                    P = r56.prepare_series(bb); tick = tick_of(sym)
                    cache[key] = ({int(b["time"]): i for i, b in enumerate(bb)},
                                  {(s["entry_idx"], s["side"]) for s in new_signals(P, bb, tick)},
                                  {(int(s["entry_idx"]), int(s["side"])) for s in r56.generate_single_chart_signals(P, bb, "60m", tick, enabled_gears=(2, 3, 1))})
            except Exception as exc:  # unknown period / missing data: report, don't hide
                cache[key] = None; print("coverage skip", key, repr(exc)[:80])
        c = cache[key]
        if c is None or p["t"] not in c[0]:
            rows.append({**p, "usable": False}); continue
        i = c[0][p["t"]]
        offN = [k for k in range(-2, 3) if (i + k, p["side"]) in c[1]]
        offG = [k for k in range(-2, 3) if (i + k, p["side"]) in c[2]]
        rows.append({**p, "usable": True, "N": bool(offN), "G": bool(offG), "N_off": min(offN, key=abs) if offN else None, "G_off": min(offG, key=abs) if offG else None})
    use = [r for r in rows if r["usable"]]
    by_tf = {}
    for r in use:
        b = by_tf.setdefault(r["tf"], {"n": 0, "N": 0, "G": 0}); b["n"] += 1; b["N"] += r["N"]; b["G"] += r["G"]
    summ = {"points": len(rows), "usable": len(use), "N_hit": sum(r["N"] for r in use), "G_hit": sum(r["G"] for r in use),
            "both": sum(r["N"] and r["G"] for r in use), "neither": sum((not r["N"]) and (not r["G"]) for r in use),
            "N_offsets": {str(k): sum(r["N_off"] == k for r in use) for k in range(-2, 3)},
            "G_offsets": {str(k): sum(r["G_off"] == k for r in use) for k in range(-2, 3)}, "by_tf": by_tf}
    (HERE / "coverage.json").write_text(json.dumps({"summary": summ, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return summ


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=""); ap.add_argument("--tfs", default=""); ap.add_argument("--skip-coverage", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    codes = [c for c in COST if not args.symbols or c in args.symbols.split(",")]
    tfs = [t for t in TFS if not args.tfs or t in args.tfs.split(",")]
    rng_np = np.random.default_rng(SEED)
    T, inv = [], []
    for code in codes:
        sym = f"KQ.i@{code}"; tick = COST[code]["tick"]
        for tf in tfs:
            bb = load_series(sym, tf)
            if len(bb) < 400:
                continue
            fee = COST[code]["fee_intraday_ticks" if tf in INTRADAY_FEE_TFS else "fee_overnight_ticks"] * FEE_MULT
            P = r56.prepare_series(bb)
            A, C, M35, n = P["A"], P["C"], P["M"][35], P["n"]
            N = new_signals(P, bb, tick)
            G = r56.generate_single_chart_signals(P, bb, tf, tick, enabled_gears=(2, 3, 1))
            Nset = {s["entry_idx"] for s in N}
            near_g = sum(any((int(g["entry_idx"]) + k) in Nset for k in range(-3, 4)) for g in G)
            inv.append({"symbol": code, "tf": tf, "bars": len(bb), "first": int(bb[0]["time"]), "last": int(bb[-1]["time"]), "N": len(N), "G": len(G), "G_within3_of_N": near_g})
            R = []
            if N:
                kmed = float(np.median([s["risk"] / A[s["entry_idx"]] for s in N]))
                cand = [i for i in range(130, n - 2) if P["valid"][i] and A[i] and M35[i] is not None and M35[i - 1] is not None and M35[i] != M35[i - 1]]
                if cand:
                    for i in rng_np.choice(cand, size=min(len(cand), 3 * len(N)), replace=False):
                        i = int(i)
                        R.append({"side": 1 if M35[i] > M35[i - 1] else -1, "entry_idx": i, "entry_ts": int(bb[i]["time"]), "entry_p": C[i], "risk": max(kmed * A[i], 0.5 * A[i])})
            for src, sigs in (("N", N), ("G", G), ("R", R)):
                for s in sigs:
                    side, e, ep, risk = int(s["side"]), int(s["entry_idx"]), float(s["entry_p"]), float(s["risk"])
                    ex, bars = sim_exits(side, e, ep, risk, P)
                    x0 = r56.simulate_exit_x2({"side": side, "entry_idx": e, "entry_p": ep, "risk": risk}, P, bb, max_bars=48)
                    row = {"src": src, "symbol": code, "tf": tf, "ts": int(s["entry_ts"]), "idx": e, "side": side, "entry_p": ep, "risk": risk, "stop_atr": risk / A[e],
                           "c1": (fee + 1.0) * tick / risk, "c2": (fee + 2.0) * tick / risk, "cluster": r80.cluster_of(code, s["entry_ts"]),
                           "E1": ex["E1"], "E2": ex["E2"], "E3": ex["E3"], "E4": ex["E4"], "X0": float(x0["ret_r"]),
                           "E1_bars": bars.get("E1"), "E3_bars": bars.get("E3")}
                    if src == "N":
                        row.update({k: s[k] for k in ("pair", "trig", "body", "pb_len", "peak_gap", "gap_now", "K")})
                    T.append(row)
            print(f"{code} {tf}: bars {len(bb)} N {len(N)} G {len(G)} R {len(R)}  ({time.time() - t0:.0f}s)", flush=True)

    rng = np.random.default_rng(SEED + 1)

    def stat(rows, ex):
        v = [(t[ex] - t["c1"], t[ex] - t["c2"], t["cluster"]) for t in rows if t[ex] is not None]
        if not v:
            return {"n": 0}
        n1 = np.array([x[0] for x in v]); n2 = np.array([x[1] for x in v]); cl = [x[2] for x in v]
        s = np.sort(n1); k = max(1, len(s) // 100)
        b1 = r80.boot_mean(n1, cl, rng)
        return {"n": len(v), "mean_n1": float(n1.mean()), "z_n1": b1["z"], "mean_n2": float(n2.mean()), "sum_n1": float(n1.sum()), "median_n1": float(np.median(n1)),
                "win_pct": float(100 * (n1 > 0).mean()), "top1pct_sum": float(s[-k:].sum()), "bottom1pct_sum": float(s[:k].sum()),
                "mean_trim1pct": float(s[k:-k].mean()) if len(s) > 2 * k + 5 else None}

    def diff(ra, rb, ex):
        a = [(t[ex] - t["c1"], t["cluster"]) for t in ra if t[ex] is not None]; b = [(t[ex] - t["c1"], t["cluster"]) for t in rb if t[ex] is not None]
        return r80.boot_diff([x[0] for x in a], [x[1] for x in a], [x[0] for x in b], [x[1] for x in b], rng)

    def paired(rows, ea, eb):
        v = [(t[ea] - t[eb], t["cluster"]) for t in rows if t[ea] is not None and t[eb] is not None]
        return r80.boot_mean([x[0] for x in v], [x[1] for x in v], rng)

    res = {"run": 81, "data_cutoff": DATA_CUTOFF, "seed": SEED, "boot": r80.BOOT, "fee_mult": FEE_MULT, "cap_bars": CAP, "inventory": inv,
           "counts": {s: sum(t["src"] == s for t in T) for s in ("N", "G", "R")}, "by_tf": {}, "by_symbol_N": {}, "N_by_trigger": {}, "N_by_pair": {}}
    for tf in list(tfs) + ["all"]:
        sel = {s: [t for t in T if t["src"] == s and (tf == "all" or t["tf"] == tf)] for s in ("N", "G", "R")}
        res["by_tf"][tf] = {"stats": {s: {ex: stat(sel[s], ex) for ex in EXITS} for s in ("N", "G", "R")},
                            "N_minus_G": {ex: diff(sel["N"], sel["G"], ex) for ex in EXITS}, "N_minus_R": {ex: diff(sel["N"], sel["R"], ex) for ex in ("E1", "E2", "E3", "E4")},
                            "G_minus_R_E3": diff(sel["G"], sel["R"], "E3"),
                            "N_exit_vs_E3": {ex: paired(sel["N"], ex, "E3") for ex in ("E1", "E2", "E4", "X0")},
                            "G_exit_vs_E3": {ex: paired(sel["G"], ex, "E3") for ex in ("E1", "E2", "E4", "X0")},
                            "median_bars": {"N_E1": float(np.median([t["E1_bars"] for t in sel["N"] if t["E1_bars"] is not None])) if sel["N"] else None,
                                            "N_E3": float(np.median([t["E3_bars"] for t in sel["N"] if t["E3_bars"] is not None])) if sel["N"] else None}}
    same = [tf for tf in tfs if res["by_tf"][tf]["N_minus_G"]["E3"]["diff"] is not None and res["by_tf"]["all"]["N_minus_G"]["E3"]["diff"] is not None
            and (res["by_tf"][tf]["N_minus_G"]["E3"]["diff"] > 0) == (res["by_tf"]["all"]["N_minus_G"]["E3"]["diff"] > 0)]
    res["N_minus_G_E3_tfs_same_sign"] = len(same)
    Nall = [t for t in T if t["src"] == "N"]
    for code in codes:
        res["by_symbol_N"][code] = {ex: stat([t for t in Nall if t["symbol"] == code], ex) for ex in ("E1", "E3")}
    for trig in ("body", "wick"):
        res["N_by_trigger"][trig] = {ex: stat([t for t in Nall if t["trig"] == trig], ex) for ex in ("E1", "E3")}
    for pr in ("10/20", "20/35", "5/10"):
        res["N_by_pair"][pr] = {ex: stat([t for t in Nall if t["pair"] == pr], ex) for ex in ("E1", "E3")}
    if not args.skip_coverage:
        res["coverage"] = coverage()
    res["elapsed_sec"] = round(time.time() - t0, 1)
    (HERE / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cols = ["src", "symbol", "tf", "ts", "idx", "side", "entry_p", "risk", "stop_atr", "c1", "c2", "E1", "E2", "E3", "E4", "X0", "E1_bars", "E3_bars", "pair", "trig", "body", "pb_len", "peak_gap", "gap_now", "K", "cluster"]
    with (HERE / "trades.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(T)
    print(f"done: {res['counts']}, {res['elapsed_sec']}s")


if __name__ == "__main__":
    main()
