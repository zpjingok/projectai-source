#!/usr/bin/env python3
"""排查：Run 48 在 X-M20 下按新离场重新做 K=1，为什么 Claude 的探针一笔没少（Run 66 少了 368 笔）。只看 2 个品种。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.argv = ["x"]
src = (HERE / "probe_combo.py").read_text(encoding="utf-8")
head = src.split("# ---------- 1.")[0]
exec(compile(head, "probe_head", "exec"))

for code, _n, tick in core.UNIVERSE_INSTRUMENTS[:2]:
    sym = f"KQ.i@{code}"
    rows = {"X-0": [], "X-M20": []}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        times = [int(b["time"]) for b in ds_m]
        msec = core.TF_SECONDS[utf]
        mct = [int(b["time"]) + core.TF_SECONDS[mtf] for b in ds_M]
        sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))
        for s in sigs:
            x0 = core.simulate_exit_x2(s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
            c1 = float(x0["cost_1t_r"])
            rows["X-0"].append(x0)
            rows["X-M20"].append(restamp(x0, my_exit(s, "X-M20", pm, times, msec, pM, mct), c1))
    for ex in rows:
        acc, _ = core.filter_risk_budget_portfolio(rows[ex], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
        print(code, ex, "cands", len(rows[ex]), "acc", len(acc))
    a = rows["X-M20"][:5]
    for t, t0 in zip(a, rows["X-0"][:5]):
        print(t0["entry_close_ts"], t0["exit_close_ts"], t0.get("breakeven_close_ts"), "| M20", t["exit_close_ts"], t["breakeven_close_ts"], t.get("weight_r"))
