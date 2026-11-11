#!/usr/bin/env python3
"""
Run 61（Claude）独立复验 Run 60 第 1 批离场。不 import run60_copy，只用冻结的 core_v1 + 自己从方案原文重写的 3 条离场：
  X-T48  只保留初始止损，第 48 根收盘平仓
  X-CH3  不平半仓；浮盈到过 ≥3R 后止损 = 最有利价 ∓ 3×ATR（只朝有利方向移动）；没到过 2R 且持仓满 48 根就平（沿用 X-0 的滞涨规则）
  X-M20  不平半仓；浮盈到过 ≥2R 后，最近一根已收盘的大周期 K 收在大周期 MA20 反向一侧就平；没到过 2R 且满 48 根就平
入场 = 现役 S3 账户（core_v1，X-0 离场）接受的全部交易；逐笔配对。
另外统计：数据末尾还没平仓、按最后收盘价计的单（会虚高长持仓方案）；按品种 / 年份拆分；剔除未平仓单后的差值；
同等回撤（把方案的仓位缩到和 X-0 回撤一样）后的收益。
"""

from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
import e08_backtest.core_v1 as core  # noqa: E402

CUT = "2026-11-10T15:00:00+08:00"


def my_exit(tr, scheme, pm, pM, macro_close_times, micro_sec):
    O, H, L, C, A, V = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"], pm["valid"]
    n = pm["n"]
    side, e, ep, risk = int(tr["side"]), int(tr["entry_idx"]), float(tr["entry_p"]), float(tr["risk"])
    sl = ep - side * risk
    best = 0.0
    exit_p, exit_i, reason = ep, e, "open_at_data_end"
    last = min(n - 1, e + 48) if scheme == "X-T48" else n - 1
    for i in range(e + 1, last + 1):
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
        if scheme == "X-T48":
            if held >= 48:
                reason = "time48"
                break
            continue
        if best < 2 * risk and held >= 48:
            reason = "stagnant48"
            break
        if scheme == "X-CH3" and best >= 3 * risk and A[i]:
            best_p = ep + side * best
            cand = best_p - side * 3 * A[i]
            new = max(sl, cand) if side == 1 else min(sl, cand)
            if new != sl:
                # 本根收盘前是否已回到新止损（与 core_v1 的同 K 回吐同口径）
                adv = (L[i] if C[i] < O[i] else C[i]) if side == 1 else (H[i] if C[i] > O[i] else C[i])
                if side * (adv - new) <= 0:
                    exit_p, exit_i, reason = new, i, "chand_intrabar"
                    break
                sl = new
        if scheme == "X-M20" and best >= 2 * risk:
            T = bisect.bisect_right(macro_close_times, int(pm_times[i]) + micro_sec) - 1
            if 0 <= T < pM["n"] and pM["M"][20][T] is not None and side * (pM["C"][T] - pM["M"][20][T]) < 0:
                reason = "macro_m20"
                break
    r = side * (exit_p - ep) / risk
    return r, exit_i, reason


def cluster_z(rows):
    n = len(rows)
    if n < 2:
        return 0.0, 0.0
    mu = sum(d for _k, d in rows) / n
    cl = defaultdict(float)
    cnt = defaultdict(int)
    for k, d in rows:
        cl[k] += d
        cnt[k] += 1
    G = len(cl)
    se = math.sqrt(G / (G - 1) * sum((cl[k] - cnt[k] * mu) ** 2 for k in cl) / (n * n))
    return round(sum(d for _k, d in rows), 2), round(mu / se, 2) if se else 0.0


def dd(seq):
    eq = pk = m = 0.0
    for x in seq:
        eq += x
        pk = max(pk, eq)
        m = max(m, pk - eq)
    return m


cands, ctx = [], {}
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))
        ctx[(sym, f"{mtf}->{utf}")] = (pm, pM, [int(b["time"]) + core.TF_SECONDS[mtf] for b in ds_M], core.TF_SECONDS[utf], [int(b["time"]) for b in ds_m])
        for t in sigs:
            cands.append(core.simulate_exit_x2(t, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"))
acc, heat = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
base_m = core.compute_comprehensive_metrics(acc, heat)

out = {"cut": CUT, "n_fixed_entries": len(acc), "x0_net2t_sum": base_m.get("net2t_sum_r"), "schemes": {}}
x0_net = [float(t["ret_r_rounded4"]) - 2 * float(t["cost_1t_r"]) for t in acc]
order = sorted(range(len(acc)), key=lambda k: (acc[k]["exit_close_ts"], acc[k]["entry_close_ts"]))
dd0 = dd([x0_net[k] for k in order])
for sch in ("X-T48", "X-CH3", "X-M20"):
    rows, rows_closed, nets, opens, by_sym, by_year, exits = [], [], [], 0, defaultdict(float), defaultdict(float), []
    for k, t in enumerate(acc):
        pm, pM, mct, msec, pm_times = ctx[(t["sym"], t["pair"])]
        globals()["pm_times"] = pm_times
        r, ei, reason = my_exit(t, sch, pm, pM, mct, msec)
        net = round(r, 4) - 2 * float(t["cost_1t_r"])
        d = net - x0_net[k]
        wk = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc).isocalendar()
        key = (t["sym"], f"{wk[0]}-{wk[1]}")
        rows.append((key, d))
        if reason != "open_at_data_end":
            rows_closed.append((key, d))
        else:
            opens += 1
        nets.append(net)
        exits.append(int(pm_times[ei]) + msec)
        by_sym[t["sym"].split("@")[1]] += d
        by_year[str(dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc).year)] += d
    s, z = cluster_z(rows)
    sc, zc = cluster_z(rows_closed)
    ord2 = sorted(range(len(acc)), key=lambda k: (exits[k], acc[k]["entry_close_ts"]))
    dd1 = dd([nets[k] for k in ord2])
    tot = sum(nets)
    syms = sorted(by_sym.items(), key=lambda x: -x[1])
    out["schemes"][sch] = {
        "net2t_sum": round(tot, 2), "delta_vs_x0": s, "z_paired_cluster": z,
        "open_at_data_end": opens, "delta_excluding_open": sc, "z_excluding_open": zc,
        "closed_equity_dd_x0": round(dd0, 2), "closed_equity_dd": round(dd1, 2), "dd_ratio": round(dd1 / dd0, 3),
        "equal_dd_net2t": round(tot * dd0 / dd1, 2) if dd1 else None,
        "delta_by_symbol": {k: round(v, 1) for k, v in syms},
        "symbols_improved": sum(1 for _k, v in syms if v > 0),
        "delta_top3_symbols_share": round(sum(v for _k, v in syms[:3]) / s, 3) if s else None,
        "delta_by_year": {k: round(v, 1) for k, v in sorted(by_year.items())},
    }
    print(sch, json.dumps({k: v for k, v in out["schemes"][sch].items() if k not in ("delta_by_symbol",)}, ensure_ascii=False), flush=True)
(HERE / "probe_exits_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("saved")
