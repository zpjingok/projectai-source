#!/usr/bin/env python3
"""
自检 decompose.py 的 naive_exit：每 6 根同时做多和做空（同一止损规则），看
  1) 不带止损纯持有 48 根：多+空 的价格盈亏之和必须恰好为 0（检查实现）
  2) 带止损持有 48 根：多+空 平均 R 是否为正（为正 = 被止损后价格继续往原方向走，即趋势惯性）
  3) 用 ATR 归一（不按各自 risk）是否仍为正（排除"多空 risk 不对称造成的 R 归一偏差"）
  4) 同一批信号上 XT48 vs XS 的逐笔配对差（按 品种×周 聚类）
"""

from __future__ import annotations

import math
from collections import defaultdict

from decompose import CFG, MAIN, PAIRS, make_trade, naive_exit, r48
import datetime as dt


def main() -> None:
    agg = defaultdict(lambda: defaultdict(float))
    paired = defaultdict(float)
    paired_n = 0
    for sym in MAIN:
        tick = r48.get_symbol_tick(sym)
        for mtf, utf in PAIRS:
            pk = f"{mtf}->{utf}"
            grp = "thick" if utf == "60m" else "thin"
            ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            for i in range(70, pm["n"] - 1, 6):
                trL = make_trade(pm, ds_m, i, 1, tick)
                trS = make_trade(pm, ds_m, i, -1, tick)
                if trL is None or trS is None:
                    continue
                atr = pm["A"][i]
                nostopL = naive_exit({**trL, "risk": 1e12}, pm, 48, None)
                nostopS = naive_exit({**trS, "risk": 1e12}, pm, 48, None)
                pL = naive_exit(trL, pm, 48, None)
                pS = naive_exit(trS, pm, 48, None)
                a = agg[grp]
                a["n"] += 1
                a["nostop_sum_abs"] += abs(nostopL + nostopS)
                a["R_long"] += pL / trL["risk"]
                a["R_short"] += pS / trS["risk"]
                a["ATR_both"] += (pL + pS) / atr
            sigs, _ = r48.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, CFG, tick)
            for t in sigs:
                tr = make_trade(pm, ds_m, t["entry_idx"], t["side"], tick)
                if tr is None:
                    continue
                xt = naive_exit(tr, pm, 48, None) / tr["risk"]
                xs = r48.simulate_exit_v46(tr, pm, ds_m, 48, "X2_stag48_unlim_runner", "causal_ohlc")["ret_r"]
                y, w, _ = dt.datetime.fromtimestamp(int(tr["entry_ts"]), dt.timezone.utc).isocalendar()
                paired[(sym, f"{y}-W{w:02d}", grp)] += xt - xs
                paired_n += 1
    for grp, a in agg.items():
        n = a["n"]
        print(f"[{grp}] bars={int(n)}  |no-stop long+short| sum={a['nostop_sum_abs']:.6f}  "
              f"avg R long={a['R_long']/n:+.3f} short={a['R_short']/n:+.3f}  avg (long+short)/ATR={a['ATR_both']/n:+.3f}")
    for grp in ("thick", "thin", None):
        vals = [v for k, v in paired.items() if grp is None or k[2] == grp]
        tot = sum(vals)
        G = len(vals)
        mean_c = tot / G
        se = math.sqrt(G / (G - 1) * sum((v - mean_c) ** 2 for v in vals))
        print(f"paired XT48 - XS on D3 signals [{grp or 'all'}]: sum diff = {tot:+.1f}R, cluster SE = {se:.1f}R, z = {tot/se:.2f}")


if __name__ == "__main__":
    main()
