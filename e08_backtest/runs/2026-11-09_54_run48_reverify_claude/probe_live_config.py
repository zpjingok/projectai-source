#!/usr/bin/env python3
"""
现役实盘监控配置（live_monitor/config.json：5 个周期对、exclude_counter_river、X2_stag48_unlim_runner、单品种 K=1 未保本）
在全历史上的成本后成绩。只调用 run48_current_copy.py 的原函数；大河状态用已收盘大周期 K（= 实盘适配器 T_idx - 1 口径）。
可选 CUT_WALL 截断（同 probe_run48.py）。
"""

from __future__ import annotations

import bisect
import json
from collections import defaultdict

from probe_run48 import HERE, r48

LIVE_PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m"), ("120m", "10m")]


def main() -> None:
    cands = []
    max_bar_ts = 0
    for code, _name, tick in r48.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        sec = r48.get_symbol_sector_v51(sym)
        for mtf, utf in LIVE_PAIRS:
            ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            max_bar_ts = max(max_bar_ts, int(ds_m[-1]["time"]))
            r48.ensure_long_mas_v46(pM, (120, 168, 300))
            mac_times = [b["time"] for b in ds_M]
            for tr in r48.generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick)):
                T_closed = bisect.bisect_right(mac_times, ds_m[tr["entry_idx"]]["time"]) - 2
                rv = r48.compute_macro_river_state_v49(pM, T_closed, tr["side"])
                base = {**tr, **rv, "sym": sym, "symbol": sym, "sector": sec, "micro_tf": utf, "pair": f"{mtf}->{utf}", "tick_size": float(tick)}
                cands.append(r48.simulate_exit_with_daily_mtm_v51(base, pm, ds_m, 48, "none"))
    out = {"max_bar_ts": max_bar_ts, "n_cands": len(cands)}
    for label, mst, cr in (("live_as_configured", 0.0, "all"), ("live_plus_stop_ge14t", 14.0, "all"), ("live_no_river_filter", 0.0, "none")):
        acc, heat = r48.filter_risk_budget_portfolio_v51(cands, scheme="A0_K1_1R", small_min_stop_ticks=mst, skip_counter_river=cr)
        res = {"full": r48.compute_comprehensive_metrics_v51(acc, heat),
               "last6m": r48.compute_comprehensive_metrics_v51(acc, heat, min_entry_ts=max_bar_ts - 180 * 86400),
               "by_pair": {}}
        by = defaultdict(list)
        for t in acc:
            by[t["pair"]].append(t)
        for pk, ts in by.items():
            gross = sum(t["ret_r"] for t in ts)
            net2 = sum(t["ret_r"] - 2 * t["cost_1t_r"] for t in ts)
            res["by_pair"][pk] = {"n": len(ts), "gross_R": round(gross, 1), "net_2tick_R": round(net2, 1)}
        out[label] = res
    (HERE / "live_config_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
