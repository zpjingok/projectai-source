#!/usr/bin/env python3
"""
Run 65（Claude）独立核对 Run 64 最关键的组合 P-ACC-2（现役 Run 48 + 120m 单图齿轮 P-G120，各自分仓）。
不 import run64_copy：Run 48 一侧用 core_v1；P-G120 一侧用 Run 57 里已复验过的 run56_copy.py（Run 56 逐字节拷贝）。
算：各自与合并的净 R、已平仓权益回撤、同等回撤下的净 R、同时未保本风险峰值；
再加一个"总风险封顶"版本：全账户同时未保本 ≤ CAP 笔（每笔 1R），超过就不开新单（按收盘时间先到先得）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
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
_spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r56)

# Run 48 S3
cands = []
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))
        cands += [core.simulate_exit_x2(t, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner") for t in sigs]
acc48, _ = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
A = [{"src": "R48", "code": t["sym"], "e": int(t["entry_close_ts"]), "x": int(t["exit_close_ts"]),
      "be": t.get("breakeven_close_ts"), "net": float(t["ret_r_rounded4"]) - 2 * float(t["cost_1t_r"])} for t in acc48]

# P-G120：120m 单图齿轮，分品种 Safe_Pyramiding（本策略内 K=1），与 Run 56 表三 120m 同口径
g = []
sec = r56.TF_SECONDS["120m"]
for code, _n, tick in r56.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    raw = data_adapter.bars(ROOT, sym, "120m", contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    bars = [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUT_TS]
    prep = r56.prepare_series(bars)
    for s in r56.generate_single_chart_signals(prep, bars, "120m", float(tick), enabled_gears=(2, 3, 1)):
        sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
        g.append({"code": code, "micro_tf": "120m", "gear": s["gear"], "entry_close_ts": int(s["entry_ts"]) + sec,
                  "exit_close_ts": int(sim["exit_ts"]) + sec,
                  "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
                  "net_r": sim["ret_r"] - 2.0 * float(tick) / s["risk"]})
gacc = r56.filter_safe_pyramiding_per_symbol(g)
B = [{"src": "G120", "code": t["code"], "e": t["entry_close_ts"], "x": t["exit_close_ts"], "be": t["breakeven_close_ts"], "net": t["net_r"]} for t in gacc]


def dd(trades):
    eq = pk = m = 0.0
    for t in sorted(trades, key=lambda t: (t["x"], t["e"])):
        eq += t["net"]
        pk = max(pk, eq)
        m = max(m, pk - eq)
    return m


def peak_unbe(trades):
    ev = []
    for t in trades:
        end = t["be"] if t["be"] is not None else t["x"]
        ev += [(t["e"], 1), (end, -1)]
    cur = mx = 0
    for _ts, d in sorted(ev, key=lambda z: (z[0], z[1])):
        cur += d
        mx = max(mx, cur)
    return mx


def capped(trades, cap):
    out, active = [], []
    for t in sorted(trades, key=lambda t: (t["e"], t["src"])):
        active = [o for o in active if (o["be"] if o["be"] is not None else o["x"]) > t["e"]]
        if len(active) < cap:
            out.append(t)
            active.append(t)
    return out


def summ(tr, dd0):
    s = sum(t["net"] for t in tr)
    d = dd(tr)
    return {"n": len(tr), "net2t": round(s, 2), "closed_dd": round(d, 2), "equal_dd_net2t": round(s * dd0 / d, 2) if d else None, "peak_unbreakeven": peak_unbe(tr)}


dd0 = dd(A)
out = {"cut": CUT, "R48_only": summ(A, dd0), "P_G120_only": summ(B, dd0), "P_ACC_2_uncapped": summ(A + B, dd0)}
for cap in (3, 5, 7):
    out[f"P_ACC_2_cap{cap}"] = summ(capped(A + B, cap), dd0)
    out[f"R48_only_cap{cap}"] = summ(capped(A, cap), dd0)
(HERE / "probe_portfolio_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
for k, v in out.items():
    print(k, v)
