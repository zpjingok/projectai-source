#!/usr/bin/env python3
"""
Run 67 防偷看补查：X-CH3 的吊灯止损用"本根 K 的 ATR"（含本根收盘）定新止损，又允许在同一根 K 里按新止损离场。
严格因果版 X-CH3c：本根收盘后才用本根 ATR 算新止损，从下一根才生效；同一根不再按新止损离场。
固定 X-0 入场（Run 48 1791 + P-G120 3163 + P-H05 199），逐笔比 X-CH3 与 X-CH3c，并各自对 X-0 配对。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
src = (HERE / "probe_combo.py").read_text(encoding="utf-8")
exec(compile(src.split("# ---------- 1.")[0], "probe_head", "exec"))
_tail = src.split("def cluster_z(pairs):")[1].split("out = {")[0]
exec(compile("def cluster_z(pairs):" + _tail, "probe_tail", "exec"))  # cluster_z 与 wkey


def ch3_causal(tr, pm, times, micro_sec):
    O, H, L, C, A, V = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"], pm["valid"]
    side, e, ep, risk = int(tr["side"]), int(tr["entry_idx"]), float(tr["entry_p"]), float(tr["risk"])
    sl = ep - side * risk
    best = 0.0
    exit_p, exit_i, reason = ep, e, "open_at_data_end"
    for i in range(e + 1, pm["n"]):
        if not V[i]:
            continue
        if side * (O[i] - sl) <= 0:
            exit_p, exit_i, reason = O[i], i, "sl_gap"
            break
        if (side == 1 and L[i] <= sl) or (side == -1 and H[i] >= sl):
            exit_p, exit_i, reason = sl, i, "sl"
            break
        best = max(best, (H[i] - ep) if side == 1 else (ep - L[i]))
        exit_p, exit_i = C[i], i
        if best < 2 * risk and i - e >= 48:
            reason = "stagnant48"
            break
        if best >= 3 * risk and A[i]:
            cand = ep + side * best - side * 3 * A[i]
            sl = max(sl, cand) if side == 1 else min(sl, cand)
            if side * (C[i] - sl) <= 0:  # 收盘已经在新止损外：按收盘价走
                exit_p, exit_i, reason = C[i], i, "chand_close"
                break
    return side * (exit_p - ep) / risk, reason


rows = []
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        times = [int(b["time"]) for b in ds_m]
        msec = core.TF_SECONDS[utf]
        mct = [int(b["time"]) + core.TF_SECONDS[mtf] for b in ds_M]
        sec_ = core.get_symbol_sector(sym)
        cands = []
        for s in core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))[0]:
            cands.append(("R48", s))
        for s in r66.generate_eh05_deep_fan_only_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, sym, code, sec_, float(tick)):
            cands.append(("H05", s))
        for srcn, s in cands:
            x0 = core.simulate_exit_x2(s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
            rows.append({"src": srcn, "code": code, "x0": x0, "c1": float(x0["cost_1t_r"]),
                         "ch3": my_exit(s, "X-CH3", pm, times, msec, pM, mct)["r"], "ch3c": ch3_causal(s, pm, times, msec)[0]})
    sec = r56.TF_SECONDS["120m"]
    raw = data_adapter.bars(ROOT, sym, "120m", contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    bars = [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUT_TS]
    prep = r56.prepare_series(bars)
    cprep = core.prepare_series(bars, include_long_mas=True)
    times = [int(b["time"]) for b in bars]
    selfc = [t + sec for t in times]
    for s in r56.generate_single_chart_signals(prep, bars, "120m", float(tick), enabled_gears=(2, 3, 1)):
        sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
        tr = {"side": s["side"], "entry_idx": s["entry_idx"], "entry_p": s["entry_p"], "risk": s["risk"]}
        rows.append({"src": "G120", "code": code, "g": (s, sim), "c1": float(tick) / s["risk"],
                     "ch3": my_exit(tr, "X-CH3", cprep, times, sec, cprep, selfc)["r"], "ch3c": ch3_causal(tr, cprep, times, sec)[0]})
    print("scanned", code, flush=True)

# 只保留 X-0 的 K=1 入场（与 probe_combo 同法）
keep = []
for srcn in ("R48", "H05"):
    pool = [r for r in rows if r["src"] == srcn]
    acc = core.filter_risk_budget_portfolio([r["x0"] for r in pool], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")[0]
    km = {(r["x0"]["sym"], r["x0"]["pair"], int(r["x0"]["entry_idx"]), int(r["x0"]["side"])): r for r in pool}
    for t in acc:
        r = km[(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))]
        keep.append({"src": srcn, "key": wkey(r["code"], int(t["entry_close_ts"])), "x0": float(t["ret_r_rounded4"]) - 2 * r["c1"],
                     "ch3": round(r["ch3"], 4) - 2 * r["c1"], "ch3c": round(r["ch3c"], 4) - 2 * r["c1"]})
gpool = [r for r in rows if r["src"] == "G120"]
gd = []
for r in gpool:
    s, sim = r["g"]
    sec = r56.TF_SECONDS["120m"]
    gd.append({"code": r["code"], "micro_tf": "120m", "gear": s["gear"], "entry_close_ts": int(s["entry_ts"]) + sec,
               "exit_close_ts": int(sim["exit_ts"]) + sec,
               "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None, "_r": r, "_x0": sim["ret_r"]})
for t in r56.filter_safe_pyramiding_per_symbol(gd):
    r = t["_r"]
    keep.append({"src": "G120", "key": wkey(r["code"], t["entry_close_ts"]), "x0": t["_x0"] - 2 * r["c1"],
                 "ch3": round(r["ch3"], 4) - 2 * r["c1"], "ch3c": round(r["ch3c"], 4) - 2 * r["c1"]})

out = {"cut": CUT}
for srcn in ("R48", "G120", "H05", "all"):
    sub = [k for k in keep if srcn == "all" or k["src"] == srcn]
    d1, z1 = cluster_z([(k["key"], k["ch3"] - k["x0"]) for k in sub])
    d2, z2 = cluster_z([(k["key"], k["ch3c"] - k["x0"]) for k in sub])
    d3, z3 = cluster_z([(k["key"], k["ch3c"] - k["ch3"]) for k in sub])
    out[srcn] = {"n": len(sub), "ch3_net2t": round(sum(k["ch3"] for k in sub), 2), "ch3c_net2t": round(sum(k["ch3c"] for k in sub), 2),
                 "ch3_vs_x0": [d1, z1], "ch3c_vs_x0": [d2, z2], "ch3c_minus_ch3": [d3, z3],
                 "n_changed": sum(1 for k in sub if abs(k["ch3c"] - k["ch3"]) > 1e-9)}
    print(srcn, out[srcn], flush=True)
(HERE / "probe_ch3_causal_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("saved")
