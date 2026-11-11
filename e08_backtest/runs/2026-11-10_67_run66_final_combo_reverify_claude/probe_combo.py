#!/usr/bin/env python3
"""
Run 67（Claude）独立核对 Run 66 最终组合检验。
不用 Run 66 的离场 / 组合代码：
  - Run 48 入场：core_v1；P-G120 入场：Run 57 里复验过的 run56_copy.py；
  - P-H05 入场：只能借用 run66_copy 的生成函数（没有别的独立实现，199 笔，影响小，报告里注明）；
  - 离场 X-CH3 / X-M20：Run 61 里 Claude 自己照方案原文写的 my_exit（加记保本时刻）；
  - 各策略单品种 K=1：Run 48 / P-H05 用 core.filter_risk_budget_portfolio，P-G120 用 run56 的分品种 Safe_Pyramiding（Run 65 同口径）；
  - 封顶：Run 65 的 capped()。
另外补 Run 66 没报的"改已有策略"门槛：同一批入场逐笔配对，X-CH3 / X-M20 相对 X-0 的差（每个策略分开），簇 = (品种, ISO 周)。
"""

from __future__ import annotations

import bisect
import datetime as dt
import importlib.util
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

CUT = "2026-11-10T15:00:00+08:00"
CUT_TS = 1794322800
P1_END = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
P2_END = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())
UNSEEN3 = {"DCE.lh", "SHFE.ao", "SHFE.br"}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


r56 = _load("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r66 = _load("r66", HERE / "run66_copy.py")


def my_exit(tr, scheme, pm, times, micro_sec, pM, macro_close_times):
    """Run 61 my_exit 原样逻辑，多返回保本下标（X-CH3 吊灯止损第一次到入场价有利一侧）。"""
    O, H, L, C, A, V = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"], pm["valid"]
    n = pm["n"]
    side, e, ep, risk = int(tr["side"]), int(tr["entry_idx"]), float(tr["entry_p"]), float(tr["risk"])
    sl = ep - side * risk
    best = 0.0
    be_i = None
    exit_p, exit_i, reason = ep, e, "open_at_data_end"
    for i in range(e + 1, n):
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
        held = i - e
        if best < 2 * risk and held >= 48:
            reason = "stagnant48"
            break
        if scheme == "X-CH3" and best >= 3 * risk and A[i]:
            best_p = ep + side * best
            cand = best_p - side * 3 * A[i]
            new = max(sl, cand) if side == 1 else min(sl, cand)
            if new != sl:
                if be_i is None and side * (new - ep) >= 0:
                    be_i = i
                adv = (L[i] if C[i] < O[i] else C[i]) if side == 1 else (H[i] if C[i] > O[i] else C[i])
                if side * (adv - new) <= 0:
                    exit_p, exit_i, reason = new, i, "chand_intrabar"
                    break
                sl = new
        if scheme == "X-M20" and best >= 2 * risk:
            T = bisect.bisect_right(macro_close_times, int(times[i]) + micro_sec) - 1
            if 0 <= T < pM["n"] and pM["M"][20][T] is not None and side * (pM["C"][T] - pM["M"][20][T]) < 0:
                reason = "macro_m20"
                break
    r = side * (exit_p - ep) / risk
    return {
        "r": r,
        "exit_close_ts": int(times[exit_i]) + micro_sec,
        "breakeven_close_ts": (int(times[be_i]) + micro_sec) if be_i is not None else None,
        "open": reason == "open_at_data_end",
    }


def restamp(t, ex, cost1):
    """把 X-0 的交易字典换成新离场结果（只改离场相关字段）。"""
    u = dict(t)
    u["exit_close_ts"] = ex["exit_close_ts"]
    u["breakeven_close_ts"] = ex["breakeven_close_ts"]
    # core.filter_risk_budget_portfolio 在 breakeven_close_ts 为空时会回退读 breakeven_ts（X-0 的保本时刻），必须一起清掉
    for k in ("breakeven_ts", "breakeven_idx", "exit_ts", "exit_idx"):
        u.pop(k, None)
    u["ret_r_rounded4"] = round(ex["r"], 4)
    u["net"] = round(ex["r"], 4) - 2 * cost1
    u["open"] = ex["open"]
    return u


# ---------- 1. 生成三策略候选（每个候选同时算三种离场） ----------
R48 = {"X-0": [], "X-CH3": [], "X-M20": []}
H05 = {"X-0": [], "X-CH3": [], "X-M20": []}
G = {"X-0": [], "X-CH3": [], "X-M20": []}
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    sector = core.get_symbol_sector(sym)
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        times = [int(b["time"]) for b in ds_m]
        msec = core.TF_SECONDS[utf]
        mct = [int(b["time"]) + core.TF_SECONDS[mtf] for b in ds_M]
        sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))
        for s in sigs:
            x0 = core.simulate_exit_x2(s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
            c1 = float(x0["cost_1t_r"])
            x0 = {**x0, "src": "R48", "code": code, "net": float(x0["ret_r_rounded4"]) - 2 * c1, "open": False}
            R48["X-0"].append(x0)
            for sch in ("X-CH3", "X-M20"):
                R48[sch].append(restamp(x0, my_exit(s, sch, pm, times, msec, pM, mct), c1))
        hs = r66.generate_eh05_deep_fan_only_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, sym, code, sector, float(tick))
        for s in hs:
            x0 = core.simulate_exit_x2(s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
            c1 = float(x0["cost_1t_r"])
            x0 = {**x0, "src": "H05", "code": code, "net": float(x0["ret_r_rounded4"]) - 2 * c1, "open": False}
            H05["X-0"].append(x0)
            for sch in ("X-CH3", "X-M20"):
                H05[sch].append(restamp(x0, my_exit(s, sch, pm, times, msec, pM, mct), c1))

    sec = r56.TF_SECONDS["120m"]
    raw = data_adapter.bars(ROOT, sym, "120m", contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    bars = [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUT_TS]
    prep = r56.prepare_series(bars)
    cprep = core.prepare_series(bars, include_long_mas=True)
    times = [int(b["time"]) for b in bars]
    selfc = [t + sec for t in times]
    for s in r56.generate_single_chart_signals(prep, bars, "120m", float(tick), enabled_gears=(2, 3, 1)):
        sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
        c1 = float(tick) / s["risk"]
        base = {"src": "G120", "code": code, "sym": sym, "micro_tf": "120m", "gear": s["gear"],
                "entry_close_ts": int(s["entry_ts"]) + sec}
        G["X-0"].append({**base, "exit_close_ts": int(sim["exit_ts"]) + sec,
                         "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
                         "net": sim["ret_r"] - 2 * c1, "open": False})
        tr = {"side": s["side"], "entry_idx": s["entry_idx"], "entry_p": s["entry_p"], "risk": s["risk"]}
        for sch in ("X-CH3", "X-M20"):
            ex = my_exit(tr, sch, cprep, times, sec, cprep, selfc)
            G[sch].append({**base, "exit_close_ts": ex["exit_close_ts"], "breakeven_close_ts": ex["breakeven_close_ts"],
                           "net": round(ex["r"], 4) - 2 * c1, "open": ex["open"]})
    print("scanned", code, len(R48["X-0"]), len(G["X-0"]), len(H05["X-0"]), flush=True)


def k1_core(cands):
    acc, _ = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
    return acc


def to_row(t):
    return {"src": t["src"], "code": t["code"], "e": int(t["entry_close_ts"]), "x": int(t["exit_close_ts"]),
            "be": t["breakeven_close_ts"], "net": float(t["net"]), "open": bool(t.get("open"))}


ORDER = {"R48": 0, "G120": 1, "H05": 2}


def dd(tr):
    eq = pk = m = 0.0
    for t in sorted(tr, key=lambda t: (t["x"], t["e"])):
        eq += t["net"]
        pk = max(pk, eq)
        m = max(m, pk - eq)
    return m


def peak_unbe(tr):
    ev = []
    for t in tr:
        ev += [(t["e"], 1), (t["be"] if t["be"] is not None else t["x"], -1)]
    cur = mx = 0
    for _ts, d in sorted(ev):
        cur += d
        mx = max(mx, cur)
    return mx


def capped(tr, cap):
    out, active = [], []
    for t in sorted(tr, key=lambda t: (t["e"], ORDER[t["src"]])):
        active = [o for o in active if (o["be"] if o["be"] is not None else o["x"]) > t["e"]]
        if len(active) < cap:
            out.append(t)
            active.append(t)
    return out


def summ(tr, dd0):
    s = sum(t["net"] for t in tr)
    d = dd(tr)
    per = defaultdict(float)
    for t in tr:
        per["P1" if t["e"] < P1_END else ("P2" if t["e"] < P2_END else "P3")] += t["net"]
    yr = defaultdict(float)
    for t in tr:
        yr[str(dt.datetime.fromtimestamp(t["e"], tz=dt.timezone.utc).year)] += t["net"]
    by = defaultdict(lambda: [0, 0.0])
    for t in tr:
        by[t["src"]][0] += 1
        by[t["src"]][1] += t["net"]
    return {"n": len(tr), "net2t": round(s, 2), "closed_dd": round(d, 2),
            "equal_dd_net2t": round(s * dd0 / d, 2) if d else None, "peak_unbreakeven": peak_unbe(tr),
            "open_at_end": sum(t["open"] for t in tr),
            "net2t_closed_only": round(sum(t["net"] for t in tr if not t["open"]), 2),
            "by_period": {k: round(v, 2) for k, v in sorted(per.items())},
            "by_year": {k: round(v, 2) for k, v in sorted(yr.items())},
            "unseen3": round(sum(t["net"] for t in tr if t["code"] in UNSEEN3), 2),
            "by_strategy": {k: [v[0], round(v[1], 2)] for k, v in by.items()}}


def cluster_z(pairs):
    """pairs: [(key, diff)]，按簇求和后算总和的 z。"""
    cl = defaultdict(float)
    for k, d in pairs:
        cl[k] += d
    v = list(cl.values())
    Gn = len(v)
    if Gn < 2:
        return 0.0, 0.0
    mu = sum(v) / Gn
    se = math.sqrt(Gn / (Gn - 1) * sum((x - mu) ** 2 for x in v))
    return round(sum(v), 2), round(sum(v) / se, 2) if se else 0.0


def wkey(code, ts):
    y, w, _ = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isocalendar()
    return (code, y, w)


out = {"cut": CUT, "note_h05_generator": "P-H05 入场借用 run66_copy.generate_eh05_deep_fan_only_signals"}

# ---------- 2. 各策略 K=1：主口径（按新离场重新占仓）与对照口径（固定 X-0 入场） ----------
k1 = {}
for ex in ("X-0", "X-CH3", "X-M20"):
    k1[("R48", ex)] = [to_row(t) for t in k1_core(R48[ex])]
    k1[("H05", ex)] = [to_row(t) for t in k1_core(H05[ex])]
    k1[("G120", ex)] = [to_row(t) for t in r56.filter_safe_pyramiding_per_symbol(G[ex])]

# 固定 X-0 入场：用 (src, code, entry_close_ts, 下标) 对齐
fixed = {}
for src, pool in (("R48", R48), ("H05", H05)):
    acc0 = k1_core(pool["X-0"])
    idx = {id(t): i for i, t in enumerate(pool["X-0"])}
    ids = [idx[id(t)] for t in acc0] if all(id(t) in idx for t in acc0) else None
    if ids is None:  # core 可能复制了字典：退回按键对齐
        keymap = {(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"])): i for i, t in enumerate(pool["X-0"])}
        ids = [keymap[(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))] for t in acc0]
    for ex in ("X-0", "X-CH3", "X-M20"):
        fixed[(src, ex)] = [to_row(pool[ex][i]) for i in ids]
gacc0 = r56.filter_safe_pyramiding_per_symbol(G["X-0"])
gid = {id(t): i for i, t in enumerate(G["X-0"])}
gids = [gid[id(t)] for t in gacc0]
for ex in ("X-0", "X-CH3", "X-M20"):
    fixed[("G120", ex)] = [to_row(G[ex][i]) for i in gids]

ref = k1[("R48", "X-0")]
dd0 = dd(ref)
out["REF_R48_X0"] = summ(ref, dd0)
groups = {}
for ex, gname in (("X-0", "G1/G2"), ("X-CH3", "G3/G4"), ("X-M20", "G5/G6")):
    rg = k1[("R48", ex)] + k1[("G120", ex)] + k1[("H05", ex)]
    fx = fixed[("R48", ex)] + fixed[("G120", ex)] + fixed[("H05", ex)]
    groups[ex] = {"regated_uncapped": rg, "regated_cap7": capped(rg, 7), "fixed_uncapped": fx, "fixed_cap7": capped(fx, 7)}
    out[ex] = {k: summ(v, dd0) for k, v in groups[ex].items()}
    print(ex, {k: (v["n"], v["net2t"], v["closed_dd"], v["equal_dd_net2t"], v["peak_unbreakeven"]) for k, v in out[ex].items()}, flush=True)

# ---------- 3. 改已有策略门槛：同一批入场逐笔配对（每个策略分开 + 三策略合计） ----------
paired = {}
for ex in ("X-CH3", "X-M20"):
    paired[ex] = {}
    allp = []
    for src in ("R48", "G120", "H05"):
        a, b = fixed[(src, "X-0")], fixed[(src, ex)]
        pr = [(wkey(t0["code"], t0["e"]), t1["net"] - t0["net"]) for t0, t1 in zip(a, b)]
        prc = [(wkey(t0["code"], t0["e"]), t1["net"] - t0["net"]) for t0, t1 in zip(a, b) if not t1["open"]]
        s, z = cluster_z(pr)
        sc, zc = cluster_z(prc)
        paired[ex][src] = {"n": len(pr), "delta": s, "z": z, "delta_excl_open": sc, "z_excl_open": zc,
                           "n_open": sum(t["open"] for t in b),
                           "delta_unseen3": round(sum(d for (k, d) in pr if k[0] in UNSEEN3), 2)}
        allp += pr
    s, z = cluster_z(allp)
    paired[ex]["all3"] = {"n": len(allp), "delta": s, "z": z}
    # 组合层：主口径封顶 7 笔 新离场 vs X-0（不是逐笔配对，按 (品种, 周) 簇比差）
    for acct in ("regated_cap7", "regated_uncapped"):
        A0, A1 = groups["X-0"][acct], groups[ex][acct]
        cl = [(wkey(t["code"], t["e"]), t["net"]) for t in A1] + [(wkey(t["code"], t["e"]), -t["net"]) for t in A0]
        s, z = cluster_z(cl)
        paired[ex][f"portfolio_{acct}_vs_X0"] = {"delta": s, "z": z}
out["paired_exit_change"] = paired
print(json.dumps(paired, ensure_ascii=False), flush=True)

(HERE / "probe_combo_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("saved")
