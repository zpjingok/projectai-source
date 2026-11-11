#!/usr/bin/env python3
"""
Run 63（Claude）独立核对 Run 62 的 E-H06 / E-H08 拦截：不 import run62_copy，
用实盘程序里现成的指纹函数 live_monitor/run_strategy_adapter._compute_micro_pouch_fingerprint
（它在入场那根 K 上算 is_climax_non_pouch = H-06、is_micro_ma20_35_counter = H-08）
去标记现役 S3 账户（core_v1，X-0 离场）的 1791 笔入场，统计被拦掉的单原来赚多少，并按 (品种, 周) 聚类算 z。
"""

from __future__ import annotations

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
sys.path.insert(0, str(ROOT / "live_monitor"))
import e08_backtest.core_v1 as core  # noqa: E402
from run_strategy_adapter import _compute_micro_pouch_fingerprint as fp  # noqa: E402

CUT = "2026-11-10T15:00:00+08:00"
acc_in, preps = [], {}
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT, enable_live_tail=False)
        preps[(sym, f"{mtf}->{utf}")] = pm
        sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick))
        acc_in += [core.simulate_exit_x2(t, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner") for t in sigs]
acc, _ = core.filter_risk_budget_portfolio(acc_in, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")

out = {"cut": CUT, "n_fixed": len(acc)}
for label, field in (("E-H06", "is_climax_non_pouch"), ("E-H08", "is_micro_ma20_35_counter")):
    vet = []
    for t in acc:
        f = fp(preps[(t["sym"], t["pair"])], int(t["entry_idx"]), int(t["side"]))
        if f[field]:
            vet.append(t)
    nets = [float(t["ret_r_rounded4"]) - 2 * float(t["cost_1t_r"]) for t in vet]
    cl = defaultdict(float)
    cnt = defaultdict(int)
    for t, x in zip(vet, nets):
        w = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc).isocalendar()
        k = (t["sym"], w[0], w[1])
        cl[k] += x
        cnt[k] += 1
    n = len(nets)
    mu = sum(nets) / n if n else 0.0
    G = len(cl)
    se = math.sqrt(G / (G - 1) * sum((cl[k] - cnt[k] * mu) ** 2 for k in cl) / (n * n)) if G > 1 else 0.0
    out[label] = {"vetoed_n": n, "vetoed_net2t_sum": round(sum(nets), 2), "vetoed_avg": round(mu, 3), "cluster_se": round(se, 3),
                  "z_saving": round(-mu / se, 2) if se else None, "winners_killed": sum(1 for x in nets if x > 0),
                  "killed_ge3R": sum(1 for x in nets if x >= 3)}
    print(label, out[label], flush=True)
(HERE / "probe_vetoes_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
