#!/usr/bin/env python3
"""D3 离场原因分布：48 根时间到期截断了多少 MA20 宽轨的二仓（只调用 Run 46 原版函数）。"""

from __future__ import annotations

import json
from collections import defaultdict

from reverify_full_universe import ALL_PAIRS, D3, MAIN_SYMBOLS, r46, stage_configs

cfg = stage_configs()[D3]
agg: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
for sym in MAIN_SYMBOLS:
    for mtf, utf in ALL_PAIRS:
        ds_M, ds_m, pM, pm, mp = r46.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
        r46.ensure_long_mas_v46(pM)
        r46.ensure_long_mas_v46(pm)
        sigs, _ = r46.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg)
        sims = r46.filter_portfolio_mode([r46.simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs], "Safe_Pyramiding")
        for s in sims:
            agg[f"{mtf}->{utf}"][s["exit_reason"]].append(s["ret_r"])
            agg["ALL"][s["exit_reason"]].append(s["ret_r"])

out = {}
for pk, d in agg.items():
    tot = sum(len(v) for v in d.values())
    out[pk] = {k: {"n": len(v), "pct": round(100 * len(v) / tot, 1), "sumR": round(sum(v), 1), "avgR": round(sum(v) / len(v), 3)} for k, v in sorted(d.items())}
    print(pk, json.dumps(out[pk], ensure_ascii=False))
(r46.Path(__file__).resolve().parent / "exit_reasons.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
