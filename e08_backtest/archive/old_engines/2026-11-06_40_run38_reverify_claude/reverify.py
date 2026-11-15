"""2026-11-06_40 — re-check of run 38 (多MA动态联动_15品种指数全检验). Read-only.

Part A: import run 38's run.py read-only and call its run_pair_penetration unchanged
        for all 15 symbols x 4 pairs x 4 modes; compare with its stored JSON.
Part B: a line-by-line twin of the same entry/exit logic that also returns trades,
        checked to match Part A exactly, then used for diagnostics:
          - data window per TF, bar-time labelling, invalid bars inside exit windows
          - exit-reason mix, overlapping positions, one-position-at-a-time version
          - M5 "convergence" gate: how often it actually binds
          - baselines (attribution / bug check, not kill):
              flip side, random micro bar inside the same env macro bar,
              random thinning of M0 to M5's trade count
          - ablation: M0 trigger + M4 macro filter (README's M4 changes two things)
Nothing in run 38's folder or the shared code is written. Output lands in this folder.
"""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
RUN38 = HERE.parent / "2026-11-06_38_多MA动态联动_15品种指数全检验"

spec = importlib.util.spec_from_file_location("run38", RUN38 / "run.py")
run38 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run38)  # main() is not called, so nothing is written to RUN38

data_adapter = run38.data_adapter
prepare_series = run38.prepare_series
PROJECT_ROOT = run38.PROJECT_ROOT
from engine import _is_valid  # read-only use

PAIRS = run38.CORE_PAIRS
INSTRUMENTS = run38.INSTRUMENTS
MODES = ["M0_loose", "M4_macro_dynamic", "M5_micro_ma_explosion", "M6_full_ma_dynamic"]
TF_SEC = {"5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200}


# ---------------------------------------------------------------- data
def load(symbol: str, tf: str):
    raw = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=f"tianqin:{symbol}", copy_result=False)
    ds = [b for b in raw["bars"] if b.get("is_complete", True)]
    return raw, ds


def build_ctx(symbol: str, macro_tf: str, micro_tf: str):
    raw_M, ds_M = load(symbol, macro_tf)
    raw_m, ds_m = load(symbol, micro_tf)
    pM, pm = prepare_series(ds_M), prepare_series(ds_m)
    mp = {i: [] for i in range(pM["n"])}
    k = 0
    for j in range(pm["n"]):
        tm = ds_m[j]["time"]
        while k + 1 < pM["n"] and ds_M[k + 1]["time"] <= tm:
            k += 1
        if ds_M[k]["time"] <= tm:
            mp[k].append(j)
    return {"ds_M": ds_M, "ds_m": ds_m, "pM": pM, "pm": pm, "map": mp,
            "src_M": raw_M.get("source"), "src_m": raw_m.get("source")}


# ---------------------------------------------------------------- entries (twin of run.py)
def macro_env(ctx, T, mode, use_macro_filter=None):
    pM = ctx["pM"]
    M, A = pM["M"], pM["A"]
    at = A[T]
    if at is None or at <= 0:
        return 0
    if any(M[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
        return 0
    m20, m35, m60 = M[20][T], M[35][T], M[60][T]
    short = (m20 < m35) and (m35 <= M[35][T - 3])
    long_ = (m20 > m35) and (m35 >= M[35][T - 3])
    if not (short or long_):
        return 0
    filt = use_macro_filter if use_macro_filter is not None else mode in ("M4_macro_dynamic", "M6_full_ma_dynamic")
    if filt:
        slope = (m20 - M[20][T - 2]) / at
        prev_slope = (M[20][T - 2] - M[20][T - 4]) / at
        curv = slope - prev_slope
        fan = abs(m20 - m60) / at
        if long_:
            if slope <= 0.05 or curv < -0.15 or fan > 3.5:
                return 0
        else:
            if slope >= -0.05 or curv > 0.15 or fan > 3.5:
                return 0
    return -1 if short else 1


def micro_trigger(ctx, T, idx, side, trig_mode, diag):
    pM, pm = ctx["pM"], ctx["pm"]
    MM, AM = pM["M"], pM["A"]
    O, H, L, C, Mm = pm["O"], pm["H"], pm["L"], pm["C"], pm["M"]
    at_M = AM[T]
    at_m = pm["A"][idx]
    om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
    rng = hm - lm
    uw = hm - max(om, cm)
    lw = min(om, cm) - lm
    m3, m5, m10 = Mm[3][idx], Mm[5][idx], Mm[10][idx]
    p3, p5 = Mm[3][idx - 1], Mm[5][idx - 1]
    conv = (max(m3, m5, m10) - min(m3, m5, m10)) <= 0.8 * at_m
    m5M, m10M, m20M = MM[5][T], MM[10][T], MM[20][T]
    if side == -1:
        touch = (hm >= m5M - 0.2 * at_M) or (hm >= m10M - 0.2 * at_M) or (hm >= m20M - 0.4 * at_M)
        if not touch:
            return None
        sync = (m3 < p3) and (m5 <= p5)
        brk = (cm < om) and (cm < m5)
        wick = uw
        m0 = (uw >= 0.3 * rng) or (cm < om and cm < m5) or (m3 < p3 and cm < om)
    else:
        touch = (lm <= m5M + 0.2 * at_M) or (lm <= m10M + 0.2 * at_M) or (lm <= m20M + 0.4 * at_M)
        if not touch:
            return None
        sync = (m3 > p3) and (m5 >= p5)
        brk = (cm > om) and (cm > m5)
        wick = lw
        m0 = (lw >= 0.3 * rng) or (cm > om and cm > m5) or (m3 > p3 and cm > om)
    if trig_mode in ("M5_micro_ma_explosion", "M6_full_ma_dynamic") and sync and brk:
        diag["m5_cand"] += 1
        diag["m5_cand_conv"] += int(conv)
    if trig_mode == "M0_loose":
        return m0
    if trig_mode == "M4_macro_dynamic":
        return wick >= 0.25 * rng
    if trig_mode == "M5_micro_ma_explosion":
        return conv and sync and brk
    if trig_mode == "M6_full_ma_dynamic":
        return (conv and sync and brk) or (wick >= 0.25 * rng)
    raise ValueError(trig_mode)


def gen_entries(ctx, mode, *, trig_mode=None, use_macro_filter=None, rand: random.Random | None = None):
    """rand given -> random micro bar inside env macro bar T+1 (no touch / no trigger)."""
    trig_mode = trig_mode or mode
    pM, pm = ctx["pM"], ctx["pm"]
    H, L = pm["H"], pm["L"]
    diag = {"m5_cand": 0, "m5_cand_conv": 0, "env_bars": 0}
    entries = []
    last = -999
    for T in range(60, pM["n"] - 1):
        side = macro_env(ctx, T, mode, use_macro_filter)
        if side == 0:
            continue
        inside = ctx["map"].get(T + 1, [])
        if not inside:
            continue
        diag["env_bars"] += 1
        if rand is not None:
            ok = [j for j in inside if j - last >= 6 and pm["A"][j] is not None and pm["A"][j] > 0
                  and j >= 5 and H[j] - L[j] > 0]
            cands = [rand.choice(ok)] if ok else []
        else:
            cands = inside
        for idx in cands:
            if idx - last < 6:
                continue
            at_m = pm["A"][idx]
            if at_m is None or at_m <= 0 or idx < 5:
                continue
            if H[idx] - L[idx] <= 0:
                continue
            if rand is None:
                trig = micro_trigger(ctx, T, idx, side, trig_mode, diag)
                if trig is None:
                    continue  # no touch
                if not trig:
                    continue
            entries.append((idx, side))
            last = idx
            break
    return entries, diag


# ---------------------------------------------------------------- exits (twin of run.py)
def simulate(ctx, entries, tick, *, flip=False, hold_max=48):
    pm = ctx["pm"]
    O, H, L, C, A = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"]
    valid = pm["valid"]
    n = pm["n"]
    out = []
    for idx, side0 in entries:
        side = -side0 if flip else side0
        e = C[idx]
        at_m = A[idx]
        if side == -1:
            sl = max(H[idx], H[idx - 1]) + tick
            risk = sl - e
            if risk < 0.5 * at_m:
                risk = 0.5 * at_m
                sl = e + risk
        else:
            sl = min(L[idx], L[idx - 1]) - tick
            risk = e - sl
            if risk < 0.5 * at_m:
                risk = 0.5 * at_m
                sl = e - risk
        best = e
        xp = e
        reason = "max_hold"
        x_i = idx
        bad_bars = 0
        for i in range(idx + 1, min(idx + hold_max + 1, n)):
            if not valid[i]:
                bad_bars += 1
            om, hm, lm, cm = O[i], H[i], L[i], C[i]
            x_i = i
            if side == -1:
                if om >= sl:
                    xp, reason = om, "sl_gap"
                    break
                if hm >= sl:
                    xp, reason = sl, "sl"
                    break
                fav = e - lm
                best = min(best, lm)
                if fav >= 2.0 * risk:
                    sl = min(sl, e)
                if fav >= 3.0 * risk:
                    sl = min(sl, best + 1.2 * risk)
            else:
                if om <= sl:
                    xp, reason = om, "sl_gap"
                    break
                if lm <= sl:
                    xp, reason = sl, "sl"
                    break
                fav = hm - e
                best = max(best, hm)
                if fav >= 2.0 * risk:
                    sl = max(sl, e)
                if fav >= 3.0 * risk:
                    sl = max(sl, best - 1.2 * risk)
            xp = cm
        pnl = (e - xp) if side == -1 else (xp - e)
        out.append({"i": idx, "x": x_i, "side": side, "pnl": pnl, "risk": risk, "r": pnl / risk,
                    "reason": reason, "bad": bad_bars, "risk_atr": risk / at_m})
    return out


# ---------------------------------------------------------------- stats
def pf_of(trs, key="pnl"):
    w = sum(t[key] for t in trs if t[key] > 0)
    l = sum(-t[key] for t in trs if t[key] < 0)
    return (w / l) if l > 0 else (99.9 if w > 0 else 0)


def agg(trs):
    """Same aggregate fields as run.py."""
    cnt = len(trs)
    if not cnt:
        return {"count": 0, "pf": 0, "total_pnl_pts": 0, "gap_sl_count": 0, "win_rate": 0, "avg_r": 0}
    return {"count": cnt, "pf": pf_of(trs), "total_pnl_pts": sum(t["pnl"] for t in trs),
            "gap_sl_count": sum(t["reason"] == "sl_gap" for t in trs),
            "win_rate": sum(t["pnl"] > 0 for t in trs) / cnt,
            "avg_r": sum(t["r"] for t in trs) / cnt}


def extra(trs):
    if not trs:
        return {}
    reasons = {}
    for t in trs:
        reasons[t["reason"]] = reasons.get(t["reason"], 0) + 1
    # max concurrent open positions
    ev = sorted([(t["i"], 1) for t in trs] + [(t["x"], -1) for t in trs], key=lambda z: (z[0], z[1]))
    cur = mx = 0
    for _, d in ev:
        cur += d
        mx = max(mx, cur)
    # one position at a time: take a trade only if previous taken one has exited
    solo, free_at = [], -1
    for t in sorted(trs, key=lambda z: z["i"]):
        if t["i"] > free_at:
            solo.append(t)
            free_at = t["x"]
    return {"reasons": reasons, "max_concurrent": mx, "pf_R": pf_of(trs, "r"),
            "solo": {"count": len(solo), "pf": pf_of(solo), "avg_r": sum(t["r"] for t in solo) / len(solo)},
            "bad_bar_trades": sum(t["bad"] > 0 for t in trs),
            "avg_risk_atr": sum(t["risk_atr"] for t in trs) / len(trs)}


def boot_pf_ci(trs, rng, it=400):
    if len(trs) < 20:
        return None
    vals = sorted(pf_of(rng.choices(trs, k=len(trs))) for _ in range(it))
    return [vals[int(0.025 * it)], vals[int(0.975 * it) - 1]]


def ts(v):
    return datetime.utcfromtimestamp(v).strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- main
def main():
    stored = json.load(open(RUN38 / "universe_multi_ma_results.json", encoding="utf-8"))
    rng = random.Random(20261106)
    out = {"part_a": {}, "part_b": {}, "data": {}, "alignment": {}}
    mism_a, mism_twin = [], []

    for sym, name, tick in INSTRUMENTS:
        full = f"KQ.i@{sym}"
        print(f"{name} {full}", flush=True)
        out["part_a"][sym], out["part_b"][sym] = {}, {}
        for macro_tf, micro_tf in PAIRS:
            pk = f"{macro_tf}->{micro_tf}"
            out["part_a"][sym][pk] = {}
            ctx = build_ctx(full, macro_tf, micro_tf)
            # data window + labelling
            for tf, ds, src in ((macro_tf, ctx["ds_M"], ctx["src_M"]), (micro_tf, ctx["ds_m"], ctx["src_m"])):
                key = f"{sym}:{tf}"
                if key not in out["data"]:
                    out["data"][key] = {"n": len(ds), "first": ds[0].get("source_time") if ds else None,
                                        "last": ds[-1].get("source_time") if ds else None, "source": src,
                                        "invalid_rows": sum(not _is_valid(b) for b in ds)}
            # alignment: micro bar mapped to macro k must start >= macro k start and end <= macro k+1 start
            dsM, dsm = ctx["ds_M"], ctx["ds_m"]
            straddle = 0
            for k, js in ctx["map"].items():
                if k + 1 < len(dsM):
                    for j in js:
                        if dsm[j]["time"] + TF_SEC[micro_tf] > dsM[k + 1]["time"]:
                            straddle += 1
            out["alignment"][f"{sym}:{pk}"] = {"straddling_micro_bars": straddle,
                                               "mapped": sum(len(v) for v in ctx["map"].values()),
                                               "unmapped": len(dsm) - sum(len(v) for v in ctx["map"].values())}
            res_b = {}
            trades_by_mode = {}
            for mode in MODES:
                # Part A: original function, unchanged
                ra = run38.run_pair_penetration(full, f"tianqin:{full}", macro_tf, micro_tf, tick, mode=mode)
                out["part_a"][sym][pk][mode] = ra
                so = stored[sym]["pairs"][pk][mode]
                if ra["count"] != so["count"] or abs(ra["pf"] - so["pf"]) > 1e-9:
                    mism_a.append((sym, pk, mode, so["count"], ra["count"], so["pf"], ra["pf"]))
                # Part B twin
                ents, d = gen_entries(ctx, mode)
                trs = simulate(ctx, ents, tick)
                tb = agg(trs)
                if tb["count"] != ra["count"] or abs(tb["pf"] - ra["pf"]) > 1e-9 or tb["gap_sl_count"] != ra["gap_sl_count"]:
                    mism_twin.append((sym, pk, mode, ra["count"], tb["count"], ra["pf"], tb["pf"]))
                trades_by_mode[mode] = trs
                res_b[mode] = {**tb, **extra(trs), "diag": d, "pf_ci95": boot_pf_ci(trs, rng)}
                if mode in ("M0_loose", "M5_micro_ma_explosion"):
                    fl = simulate(ctx, ents, tick, flip=True)
                    res_b[mode]["flip"] = {**agg(fl), "pf_R": pf_of(fl, "r")}
            # baseline: random micro bar inside env macro bar (no macro filter / with macro filter)
            for label, filt in (("RAND_env", False), ("RAND_env_macrofilter", True)):
                runs = []
                for s in range(5):
                    ents, _ = gen_entries(ctx, "M0_loose", use_macro_filter=filt, rand=random.Random(1000 + s))
                    runs.append(agg(simulate(ctx, ents, tick)))
                res_b[label] = {"seeds": runs,
                                "pf_mean": sum(r["pf"] for r in runs) / len(runs),
                                "avg_r_mean": sum(r["avg_r"] for r in runs) / len(runs)}
            # ablation: M0 trigger + macro filter
            ents, _ = gen_entries(ctx, "M0_loose", trig_mode="M0_loose", use_macro_filter=True)
            res_b["ABL_M0trig_macrofilter"] = agg(simulate(ctx, ents, tick))
            # random thinning of M0 to each mode's count
            m0 = trades_by_mode["M0_loose"]
            for mode in MODES[1:]:
                k = len(trades_by_mode[mode])
                if k and len(m0) >= k:
                    sims = sorted(pf_of(rng.sample(m0, k)) for _ in range(400))
                    pfv = res_b[mode]["pf"]
                    res_b[mode]["thin_M0"] = {"p5": sims[20], "p50": sims[200], "p95": sims[379],
                                              "pct_of_mode": sum(x < pfv for x in sims) / len(sims)}
            out["part_b"][sym][pk] = res_b
            # keep R lists for pooled thinning test
            out["part_b"][sym][pk]["_r"] = {m: [t["r"] for t in trades_by_mode[m]] for m in MODES}
            out["part_b"][sym][pk]["_pnl"] = {m: [t["pnl"] for t in trades_by_mode[m]] for m in MODES}

    out["mismatch_vs_stored"] = mism_a
    out["mismatch_twin_vs_original"] = mism_twin
    out["run_at"] = datetime.now().isoformat(timespec="seconds")
    with open(HERE / "reverify_results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("stored-vs-rerun mismatches:", len(mism_a))
    for m in mism_a:
        print("  ", m)
    print("twin-vs-original mismatches:", len(mism_twin))
    for m in mism_twin[:20]:
        print("  ", m)


if __name__ == "__main__":
    main()
