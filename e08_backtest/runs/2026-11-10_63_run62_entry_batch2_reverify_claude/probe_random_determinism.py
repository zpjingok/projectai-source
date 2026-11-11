#!/usr/bin/env python3
"""core_v1 的同环境随机基准，换 PYTHONHASHSEED 跑两次结果是否相同（120m->10m，全部品种）。只打印一个指纹。"""
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import e08_backtest.core_v1 as core  # noqa: E402

CUT = "2026-11-10T15:00:00+08:00"
res = []
for code, _n, tick in core.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, "120m", "10m", data_cutoff=CUT, enable_live_tail=False)
    sigs, env = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, "120m", "10m", symbol=sym, tick_size=float(tick))
    sims = [core.simulate_exit_x2(t, pm, ds_m) for t in sigs]
    acc = core.filter_portfolio_mode(sims, "Safe_Pyramiding")
    if not acc:
        continue
    r = core.run_same_env_random_baseline(env, pm, ds_m, len(acc), 0.0, 0.0, n_seeds=20, tick_size=float(tick))
    res.append([code, len(env), hashlib.sha256(json.dumps(env).encode()).hexdigest()[:8], r["p50_sumR"]])
print(json.dumps(res))
