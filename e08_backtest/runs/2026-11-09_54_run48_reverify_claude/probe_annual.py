#!/usr/bin/env python3
"""现役 live 配置（扣 2 tick）的逐年净 R、最近 12 个月净 R、同时未保本风险峰值 —— 用来换算年化 %。只调用 Run 48 原函数。"""

from __future__ import annotations

import bisect
import datetime as dt
import json
from collections import defaultdict

from probe_live_config import LIVE_PAIRS
from probe_run48 import HERE, r48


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
    out = {}
    for label, mst in (("live_as_configured", 0.0), ("live_plus_stop_ge14t", 14.0)):
        acc, heat = r48.filter_risk_budget_portfolio_v51(cands, scheme="A0_K1_1R", small_min_stop_ticks=mst, skip_counter_river="all")
        by_year: dict[str, dict[str, float]] = defaultdict(lambda: {"net_R": 0.0, "n": 0, "pairs": set()})
        for t in acc:
            for d, v in t["daily_net2t_delta"].items():
                by_year[d[:4]]["net_R"] += v
            y = dt.datetime.fromtimestamp(t["entry_close_ts"], dt.timezone.utc).strftime("%Y")
            by_year[y]["n"] += 1
            by_year[y]["pairs"].add(t["pair"])
        last12 = r48.compute_comprehensive_metrics_v51(acc, heat, min_entry_ts=max_bar_ts - 365 * 86400)
        full = r48.compute_comprehensive_metrics_v51(acc, heat)
        first_day = min(d for t in acc for d in t["daily_net2t_delta"])
        out[label] = {
            "first_day": first_day,
            "by_year": {y: {"net_R": round(v["net_R"], 1), "n": v["n"], "pairs": sorted(v["pairs"])} for y, v in sorted(by_year.items())},
            "last12m": {k: last12[k] for k in ("n", "net2t_sum_r", "mtm_dd_net2", "mtm_sharpe")},
            "full": {k: full[k] for k in ("n", "net2t_sum_r", "mtm_dd_net2", "mtm_sharpe")},
            "peak_port_unprotected_R": heat["peak_port_unbe_r"],
        }
    (HERE / "annual_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
