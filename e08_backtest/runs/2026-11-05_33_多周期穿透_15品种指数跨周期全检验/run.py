"""2026-11-05_33 — 多周期穿透：15品种指数跨周期普适性全检验

核心目标：
将已修复两大 Bug（未完成K线出场与时间前瞻偏差）的跨周期穿透引擎，
推向天勤 15 个品种主力加权指数（覆盖油脂、化工、黑色、农产、新能源、有色、能化及股指），
检验跨周期穿透在棕榈油之外的普适性与鲁棒性。

测试组合（精选 6 大核心日内与波段搭配）：
1. 60m -> 15m (全场最佳大波段，4:1)
2. 30m -> 5m  (日内经典基准，6:1)
3. 60m -> 10m (稳健日内波段，6:1)
4. 120m -> 15m (大波段穿透，8:1)
5. 120m -> 30m (大波段穿透，4:1)
6. 15m -> 5m  (短线波段，3:1)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

# 路径定位
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import prepare_series

TF_MINUTES = {
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "120m": 120,
    "240m": 240,
    "1d": 240,
}

CORE_PAIRS = [
    ("60m", "15m"),
    ("30m", "5m"),
    ("60m", "10m"),
    ("120m", "15m"),
    ("120m", "30m"),
    ("15m", "5m"),
]

INSTRUMENTS = [
    ("DCE.p", "棕榈油", 2.0),       # tick=2.0
    ("CZCE.OI", "菜籽油", 1.0),     # tick=1.0
    ("CZCE.SA", "纯碱", 1.0),       # tick=1.0
    ("CZCE.SH", "烧碱", 1.0),       # tick=1.0
    ("DCE.jm", "焦煤", 0.5),        # tick=0.5
    ("DCE.lh", "生猪", 5.0),        # tick=5.0
    ("GFEX.lc", "碳酸锂", 50.0),    # tick=50.0
    ("INE.sc", "原油", 0.1),        # tick=0.1
    ("SHFE.ao", "氧化铝", 1.0),     # tick=1.0
    ("SHFE.br", "丁二烯橡胶", 5.0), # tick=5.0
    ("SHFE.ni", "沪镍", 10.0),      # tick=10.0
    ("SHFE.ru", "天然橡胶", 5.0),   # tick=5.0
    ("SHFE.sn", "沪锡", 10.0),      # tick=10.0
    ("SHFE.sp", "纸浆", 2.0),       # tick=2.0
    ("CFFEX.IM", "中证1000股指", 0.2), # tick=0.2
]


def run_pair_penetration(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    hold_bars_max: int = 48,
    min_timestamp: int | None = None,
) -> dict[str, Any]:
    raw_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]

    # 1. 严格过滤未完成或无效 bar
    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

    if not ds_macro or not ds_micro or len(ds_macro) < 60 or len(ds_micro) < 60:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0}

    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)

    n_macro = prep_macro["n"]
    n_micro = prep_micro["n"]

    M_macro = prep_macro["M"]
    A_macro = prep_macro["A"]
    C_macro = prep_macro["C"]
    O_macro = prep_macro["O"]
    H_macro = prep_macro["H"]
    L_macro = prep_macro["L"]

    M_micro = prep_micro["M"]
    A_micro = prep_micro["A"]
    C_micro = prep_micro["C"]
    O_micro = prep_micro["O"]
    H_micro = prep_micro["H"]
    L_micro = prep_micro["L"]

    # 2. 严格因果包含映射 (零未来函数)
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

    warmup = 60
    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[3][T], M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        side = -1 if is_short_env else +1
        next_M = T + 1
        bars_m_inside = map_macro_to_micro.get(next_M, [])
        if not bars_m_inside:
            continue

        for step_i, idx_m in enumerate(bars_m_inside):
            if min_timestamp is not None and ds_micro[idx_m]["time"] < min_timestamp:
                continue

            if idx_m - last_micro_idx < 6:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0:
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            m3_m, m5_m = M_micro[3][idx_m], M_micro[5][idx_m]
            prev_m3_m = M_micro[3][idx_m - 1] if idx_m > 0 else m3_m

            if side == -1:  # 做空
                touch_ma = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                upper_wick = hm - max(om, cm)
                bar_range = hm - lm
                rejection = (
                    (upper_wick >= 0.3 * bar_range and bar_range > 0)
                    or (cm < om and cm < m5_m)
                    or (m3_m < prev_m3_m and cm < om)
                )
                if touch_ma and rejection:
                    entry_p = cm
                    sl_p = max(hm, H_micro[idx_m - 1] if idx_m > 0 else hm) + 1.0
                    risk = sl_p - entry_p
                    if risk < 0.2 * at_m:
                        risk = 0.5 * at_m
                    trades.append({
                        "side": -1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m]["time"],
                        "entry_time_str": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                        "at_m": at_m,
                    })
                    last_micro_idx = idx_m
                    break
            else:  # 做多
                touch_ma = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                lower_wick = min(om, cm) - lm
                bar_range = hm - lm
                rejection = (
                    (lower_wick >= 0.3 * bar_range and bar_range > 0)
                    or (cm > om and cm > m5_m)
                    or (m3_m > prev_m3_m and cm > om)
                )
                if touch_ma and rejection:
                    entry_p = cm
                    sl_p = min(lm, L_micro[idx_m - 1] if idx_m > 0 else lm) - 1.0
                    risk = entry_p - sl_p
                    if risk < 0.2 * at_m:
                        risk = 0.5 * at_m
                    trades.append({
                        "side": +1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m]["time"],
                        "entry_time_str": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                        "at_m": at_m,
                    })
                    last_micro_idx = idx_m
                    break

    # 微观逐根模拟跟踪
    results = []
    open_at_end_count = 0
    for tr in trades:
        e_idx = tr["entry_idx"]
        side = tr["side"]
        entry_p = tr["entry_p"]
        sl_p = tr["sl_p"]
        risk = tr["risk"]

        best_p = entry_p
        exit_p = entry_p
        exit_reason = "max_hold"
        stopped_out = False

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:
                fav = entry_p - lm
                best_p = min(best_p, lm)
                if hm >= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    stopped_out = True
                    break
                if fav >= 2.0 * risk:
                    sl_p = min(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = min(sl_p, best_p + 1.2 * risk)
            else:
                fav = hm - entry_p
                best_p = max(best_p, hm)
                if lm <= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    stopped_out = True
                    break
                if fav >= 2.0 * risk:
                    sl_p = max(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = max(sl_p, best_p - 1.2 * risk)
            exit_p = cm

        if not stopped_out and (e_idx + hold_bars_max + 1 >= n_micro):
            exit_reason = "data_end"
            open_at_end_count += 1

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        ret_pct = pnl / entry_p if entry_p > 0 else 0
        results.append({
            "side": side,
            "entry_time": tr["entry_time_str"],
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
            "ret_pct": ret_pct,
            "exit_reason": exit_reason,
        })

    if not results:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0}

    cnt = len(results)
    wins = [r for r in results if r["pnl"] > 0]
    losses = [r for r in results if r["pnl"] < 0]
    win_rate = len(wins) / cnt if cnt > 0 else 0
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0)
    avg_win_r = (sum(r["ret_r"] for r in wins) / len(wins)) if wins else 0
    avg_loss_r = (sum(abs(r["ret_r"]) for r in losses) / len(losses)) if losses else 0
    payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0
    avg_r = sum(r["ret_r"] for r in results) / cnt if cnt > 0 else 0
    avg_risk = sum(r["risk"] for r in results) / cnt if cnt > 0 else 0
    tot_pnl = sum(r["pnl"] for r in results)
    avg_pts = tot_pnl / cnt if cnt > 0 else 0

    sum_pct = sum(r["ret_pct"] for r in results) * 100
    avg_pct = (sum_pct / cnt) if cnt > 0 else 0

    longs = [r for r in results if r["side"] == +1]
    shorts = [r for r in results if r["side"] == -1]

    def _calc_sub(sub_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not sub_list:
            return {"count": 0, "win_rate": 0, "pf": 0, "total_pnl": 0}
        s_cnt = len(sub_list)
        s_wins = [r for r in sub_list if r["pnl"] > 0]
        s_loss = [r for r in sub_list if r["pnl"] < 0]
        s_w_pts = sum(r["pnl"] for r in s_wins)
        s_l_pts = sum(abs(r["pnl"]) for r in s_loss)
        s_pf = (s_w_pts / s_l_pts) if s_l_pts > 0 else (99.9 if s_w_pts > 0 else 0)
        return {
            "count": s_cnt,
            "win_rate": len(s_wins) / s_cnt,
            "pf": s_pf,
            "total_pnl": sum(r["pnl"] for r in sub_list),
        }

    sub_long = _calc_sub(longs)
    sub_short = _calc_sub(shorts)

    ratio = TF_MINUTES[macro_tf] / TF_MINUTES[micro_tf]

    return {
        "symbol": symbol,
        "macro_tf": macro_tf,
        "micro_tf": micro_tf,
        "ratio": ratio,
        "count": cnt,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "payoff_r": payoff_r,
        "pf": pf,
        "avg_risk_pts": avg_risk,
        "total_pnl_pts": tot_pnl,
        "avg_pnl_pts": avg_pts,
        "sum_pct": sum_pct,
        "avg_pct": avg_pct,
        "data_start": ds_micro[0].get("source_time", "")[:10],
        "data_end": ds_micro[-1].get("source_time", "")[:10],
        "open_at_end": open_at_end_count,
        "long_stats": sub_long,
        "short_stats": sub_short,
    }


def main():
    print("=== 开始运行天勤 15 品种加权指数跨周期全检验 ===")
    
    all_results: list[dict[str, Any]] = []

    for sym, name, tick_sz in INSTRUMENTS:
        cid = f"tianqin:KQ.i@{sym}"
        full_sym = f"KQ.i@{sym}"
        print(f"\n>>> 正在检验品种: {name:8s} ({sym}) ...")
        for macro_tf, micro_tf in CORE_PAIRS:
            r = run_pair_penetration(full_sym, cid, macro_tf, micro_tf)
            if r["count"] > 0:
                r["name"] = name
                r["tick_size"] = tick_sz
                all_results.append(r)
                print(
                    f"   {macro_tf:>4s}->{micro_tf:<4s}: n={r['count']:4d} | 胜率={r['win_rate']*100:4.1f}% | "
                    f"PF={r['pf']:5.2f} | 盈亏比={r['payoff_r']:4.2f} | 单笔均点={r['avg_pnl_pts']:+7.2f} | "
                    f"无杠杆总收益={r['sum_pct']:+6.1f}%"
                )

    # 1. 按品种汇总表现 (各品种在 6 大核心周期的综合表现)
    print("\n" + "=" * 110)
    print("=== 表1：天勤 15 品种指数跨周期表现总榜（按品种综合加权 PF 降序）===")
    print("=" * 110)
    print("品种名称   | 代码           | 总测试笔数 | 平均胜率 | 加权PF | 加权盈亏比 | 无杠杆累计收益率 | 盈利组合数/测试数 | 最优组合 (PF)")
    print("-" * 110)

    by_sym: dict[str, list[dict[str, Any]]] = {}
    for r in all_results:
        by_sym.setdefault(r["name"], []).append(r)

    sym_summaries = []
    for name, r_list in by_sym.items():
        tot_cnt = sum(r["count"] for r in r_list)
        if tot_cnt == 0:
            continue
        avg_win = sum(r["win_rate"] * r["count"] for r in r_list) / tot_cnt
        w_pf = sum(r["pf"] * r["count"] for r in r_list) / tot_cnt
        w_payoff = sum(r["payoff_r"] * r["count"] for r in r_list) / tot_cnt
        tot_pct = sum(r["sum_pct"] for r in r_list)
        win_combos = sum(1 for r in r_list if r["pf"] > 1.0)
        best_r = max(r_list, key=lambda x: x["pf"])
        best_str = f"{best_r['macro_tf']}->{best_r['micro_tf']} ({best_r['pf']:.2f})"
        code_str = r_list[0]["symbol"].replace("KQ.i@", "")
        sym_summaries.append({
            "name": name,
            "code": code_str,
            "count": tot_cnt,
            "win_rate": avg_win,
            "pf": w_pf,
            "payoff_r": w_payoff,
            "tot_pct": tot_pct,
            "win_combos": win_combos,
            "total_combos": len(r_list),
            "best_str": best_str,
        })

    sym_summaries.sort(key=lambda x: x["pf"], reverse=True)

    for s in sym_summaries:
        print(
            f"{s['name']:10s} | {s['code']:14s} | {s['count']:10d} | {s['win_rate']*100:7.1f}% | {s['pf']:6.2f} | "
            f"{s['payoff_r']:10.2f} | {s['tot_pct']:+15.1f}% | {s['win_combos']:2d} / {s['total_combos']:2d}       | {s['best_str']}"
        )

    # 2. 按周期组合汇总 (哪种周期搭配在全市场最普适)
    print("\n" + "=" * 105)
    print("=== 表2：6 大核心跨周期搭配在全市场的普适性排位表 (按全品种加权 PF 降序) ===")
    print("=" * 105)
    print("周期组合     | 比例  | 全市场总笔数 | 平均胜率 | 加权PF | 加权盈亏比 | 盈利品种数/总品种 | 全市场单笔平均收益率")
    print("-" * 105)

    by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in all_results:
        k = (r["macro_tf"], r["micro_tf"])
        by_pair.setdefault(k, []).append(r)

    pair_summaries = []
    for (M, m), r_list in by_pair.items():
        tot_cnt = sum(r["count"] for r in r_list)
        if tot_cnt == 0:
            continue
        avg_win = sum(r["win_rate"] * r["count"] for r in r_list) / tot_cnt
        w_pf = sum(r["pf"] * r["count"] for r in r_list) / tot_cnt
        w_payoff = sum(r["payoff_r"] * r["count"] for r in r_list) / tot_cnt
        win_insts = sum(1 for r in r_list if r["pf"] > 1.0)
        avg_pct_all = sum(r["sum_pct"] for r in r_list) / tot_cnt
        ratio = TF_MINUTES[M] / TF_MINUTES[m]
        pair_summaries.append({
            "pair": f"{M}->{m}",
            "ratio": ratio,
            "count": tot_cnt,
            "win_rate": avg_win,
            "pf": w_pf,
            "payoff_r": w_payoff,
            "win_insts": win_insts,
            "total_insts": len(r_list),
            "avg_pct": avg_pct_all,
        })

    pair_summaries.sort(key=lambda x: x["pf"], reverse=True)

    for p in pair_summaries:
        print(
            f"{p['pair']:12s} | {p['ratio']:4.1f}:1 | {p['count']:12d} | {p['win_rate']*100:7.1f}% | {p['pf']:6.2f} | "
            f"{p['payoff_r']:10.2f} | {p['win_insts']:2d} / {p['total_insts']:2d}           | {p['avg_pct']:+6.3f}%"
        )

    # 保存 JSON
    out_file = RUN_DIR / "universe_indices_results.json"
    out_file.write_text(json.dumps(all_results, indent=2, ensure_ascii=False))
    print(f"\n所有品种详细结果已保存至: {out_file}")


if __name__ == "__main__":
    main()
