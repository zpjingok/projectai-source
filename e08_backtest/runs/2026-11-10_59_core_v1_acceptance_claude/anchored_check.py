#!/usr/bin/env python3
"""锚在信号 / 离场上的截断检验（core_v1 原样，不改任何东西）。
对 15 品种 × 5 周期对，每对随机抽 N 个信号：
- 入场锚：把数据截在该信号自己的收盘时刻（enable_live_tail=True，模拟实盘那一刻），该信号必须照样出现、字段相同；
- 离场锚：把数据截在该笔交易自己的离场收盘时刻再模拟，离场时间 / 原因 / R 必须相同（数据末尾仍持仓的跳过）。
这种截法能抓到"全历史都在偷看"的错误（mutation_check3：错一位映射的偷看版 75/75 被抓到）。
输出 anchored_results.json。
"""

from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
import e08_backtest.core_v1 as core  # noqa: E402

CUT_FULL = "2026-11-09T15:00:00+08:00"
N = int(os.environ.get("N_PER_PAIR", "4"))
FIELDS = ("entry_p", "risk", "river_state", "branch")


def run(sym, tick, mtf, utf, cut, live_tail):
    ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=cut, enable_live_tail=live_tail)
    sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
    return sigs, pm, ds_m


def key(t):
    return (int(t["entry_ts"]), int(t["side"]))


def main():
    t0 = time.time()
    rng = random.Random(59)
    res = {"entry_checked": 0, "entry_mismatch": 0, "exit_checked": 0, "exit_mismatch": 0, "examples": []}
    for code, _name, tick in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        tick = float(tick)
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            full, pm, ds_m = run(sym, tick, mtf, utf, CUT_FULL, False)
            if not full:
                continue
            sec = core.TF_SECONDS[utf]
            last_ts = int(ds_m[-1]["time"])
            for s in rng.sample(full, min(N, len(full))):
                # 入场锚
                tr, pm_t, ds_t = run(sym, tick, mtf, utf, int(s["entry_ts"]) + sec, True)
                m = {key(x): x for x in tr}
                res["entry_checked"] += 1
                t = m.get(key(s))
                if t is None or any(t[f] != s[f] for f in FIELDS):
                    res["entry_mismatch"] += 1
                    if len(res["examples"]) < 6:
                        res["examples"].append({"kind": "entry", "sym": sym, "pair": f"{mtf}->{utf}", "entry_ts": s["entry_ts"]})
                # 离场锚
                sim_full = core.simulate_exit_x2(s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                if int(sim_full["exit_ts"]) >= last_ts:
                    continue
                tr2, pm2, ds2 = run(sym, tick, mtf, utf, int(sim_full["exit_ts"]) + sec, True)
                m2 = {key(x): x for x in tr2}
                if key(s) not in m2:
                    res["exit_checked"] += 1
                    res["exit_mismatch"] += 1
                    continue
                sim_cut = core.simulate_exit_x2(m2[key(s)], pm2, ds2, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                res["exit_checked"] += 1
                if any(sim_cut[f] != sim_full[f] for f in ("exit_ts", "exit_reason", "ret_r")):
                    res["exit_mismatch"] += 1
                    if len(res["examples"]) < 6:
                        res["examples"].append({"kind": "exit", "sym": sym, "pair": f"{mtf}->{utf}", "entry_ts": s["entry_ts"],
                                                "full": [sim_full["exit_ts"], sim_full["exit_reason"], sim_full["ret_r"]],
                                                "cut": [sim_cut["exit_ts"], sim_cut["exit_reason"], sim_cut["ret_r"]]})
        print(f"[{time.time() - t0:5.0f}s] {code} entry {res['entry_checked']}/{res['entry_mismatch']} exit {res['exit_checked']}/{res['exit_mismatch']}", flush=True)
    res["n_per_pair"] = N
    res["seconds"] = round(time.time() - t0, 1)
    (HERE / "anchored_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "examples"}), res["examples"][:3])


if __name__ == "__main__":
    main()
