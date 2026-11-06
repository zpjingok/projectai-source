"""2026-11-05_32 — 棕榈油P 多周期穿透对撞矩阵修正版（修复K线未完成出场与时间对齐偷价）

背景与修复重点：
1. 修复 Bug 1（未完成 K 线出场）：过滤 is_complete=False 的最后一根 bar，防止数据末尾持仓空单在 price=0 出场产生虚假暴利。
2. 修复 Bug 2（K 线时间语义对齐）：data_adapter 的 time 为 K 线开始时间（非收盘时间）。
   原脚本将 micro bar 映射至下一个 macro 导致在当前 macro 尚未收盘时即读取其收盘指标。
   本脚本采用包含映射：每根 micro 柱映射到包含它的 macro 柱 K（即 t_macro[K] <= tm < t_macro[K+1]）。
   当遍历已收盘宏观柱 T 时，小周期仅在 K = T + 1（即 T 收盘后的下一根宏观周期内）执行，杜绝偷看未来指标。
3. 统计口径增加：
   - 包含全历史（Full History）与同窗口（Common Window，统一自 2026-08-19 起）两套对比；
   - 每组单独输出：交易笔数、胜率、盈亏比、PF、平均R、总点数、单笔平均点数、多空分布、末尾持仓数；
   - 严禁情绪化用词，用客观事实说话。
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
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "120m": 120,
    "240m": 240,
    "1d": 240,
}

CANDIDATE_PAIRS = [
    # 超短日内对 (5:1 ~ 10:1)
    ("5m", "1m"),
    ("10m", "1m"),
    ("10m", "3m"),
    ("15m", "1m"),
    ("15m", "3m"),
    ("15m", "5m"),
    # 日内波段对 (3:1 ~ 12:1)
    ("30m", "3m"),
    ("30m", "5m"),
    ("30m", "10m"),
    ("60m", "5m"),
    ("60m", "10m"),
    ("60m", "15m"),
    # 大波段跨日对 (4:1 ~ 16:1)
    ("120m", "10m"),
    ("120m", "15m"),
    ("120m", "30m"),
    ("240m", "15m"),
    ("240m", "30m"),
    ("240m", "60m"),
    ("1d", "30m"),
    ("1d", "60m"),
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

    # 1. 过滤未完成或无效 bar (Bug 1 根治)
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

    # 2. 严格因果映射 (Bug 2 根治)：
    # 将 micro bar idx_m 映射到包含它的 macro bar K (t_macro[K] <= tm < t_macro[K+1])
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
            # 时间窗口过滤（若启用统一对比窗口）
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

        # 数据末尾未完结检查
        if not stopped_out and (e_idx + hold_bars_max + 1 >= n_micro):
            exit_reason = "data_end"
            open_at_end_count += 1

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "side": side,
            "entry_time": tr["entry_time_str"],
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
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

    # 多空分拆统计
    longs = [r for r in results if r["side"] == +1]
    shorts = [r for r in results if r["side"] == -1]

    def _calc_sub(sub_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not sub_list:
            return {"count": 0, "win_rate": 0, "pf": 0, "total_pnl": 0, "avg_pts": 0}
        s_cnt = len(sub_list)
        s_wins = [r for r in sub_list if r["pnl"] > 0]
        s_loss = [r for r in sub_list if r["pnl"] < 0]
        s_w_pts = sum(r["pnl"] for r in s_wins)
        s_l_pts = sum(abs(r["pnl"]) for r in s_loss)
        s_pf = (s_w_pts / s_l_pts) if s_l_pts > 0 else (99.9 if s_w_pts > 0 else 0)
        s_tot = sum(r["pnl"] for r in sub_list)
        return {
            "count": s_cnt,
            "win_rate": len(s_wins) / s_cnt,
            "pf": s_pf,
            "total_pnl": s_tot,
            "avg_pts": s_tot / s_cnt,
        }

    sub_long = _calc_sub(longs)
    sub_short = _calc_sub(shorts)

    ratio = TF_MINUTES[macro_tf] / TF_MINUTES[micro_tf]

    first_entry = results[0]["entry_time"] if results else ""
    last_entry = results[-1]["entry_time"] if results else ""
    data_start = ds_micro[0].get("source_time", "")
    data_end = ds_micro[-1].get("source_time", "")

    return {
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
        "data_start": data_start,
        "data_end": data_end,
        "first_entry": first_entry,
        "last_entry": last_entry,
        "open_at_end": open_at_end_count,
        "long_stats": sub_long,
        "short_stats": sub_short,
    }


def analyze_matrix(matrix_res: list[dict[str, Any]], title: str):
    print(f"\n=======================================================")
    print(f"=== {title} ===")
    print(f"=======================================================")
    print("宏微对       | 比例(Ratio) | 交易笔数 | 胜率   | 单笔平均R | 盈亏比(R) | 获利因子(PF) | 单笔均点 | 累计总点数 | 多单(笔/PF/点数) | 空单(笔/PF/点数) | 末尾持仓 | 数据起止")
    print("-" * 155)
    for r in matrix_res:
        pair_str = f"{r['macro_tf']:>4s}->{r['micro_tf']:<4s}"
        l_str = f"{r['long_stats']['count']}笔/{r['long_stats']['pf']:.2f}/{r['long_stats']['total_pnl']:+6.0f}"
        s_str = f"{r['short_stats']['count']}笔/{r['short_stats']['pf']:.2f}/{r['short_stats']['total_pnl']:+6.0f}"
        start_d = r['data_start'][:10]
        end_d = r['data_end'][:10]
        date_span = f"{start_d}~{end_d}"
        print(
            f"{pair_str:12s} | {r['ratio']:9.1f}:1 | {r['count']:8d} | {r['win_rate']*100:5.1f}% | "
            f"{r['avg_r']:+8.2f}R | {r['payoff_r']:8.2f} | {r['pf']:11.2f} | {r['avg_pnl_pts']:+7.2f}点 | {r['total_pnl_pts']:+9.1f}点 | "
            f"{l_str:16s} | {s_str:16s} | {r['open_at_end']:8d} | {date_span}"
        )

    # 比例尺(Ratio)区间聚合分析
    buckets = {
        "超低比例 (<= 3:1)": [r for r in matrix_res if r["ratio"] <= 3.1],
        "黄金适中 (4:1 ~ 6:1)": [r for r in matrix_res if 3.5 <= r["ratio"] <= 6.5],
        "黄金较高 (8:1 ~ 10:1)": [r for r in matrix_res if 7.5 <= r["ratio"] <= 10.5],
        "超高比例 (>= 12:1)": [r for r in matrix_res if r["ratio"] >= 11.5],
    }

    print(f"\n--- 比例尺(Ratio)区间加权聚合 ({title}) ---")
    for b_name, r_list in buckets.items():
        if not r_list:
            continue
        tot_c = sum(r["count"] for r in r_list)
        avg_pf = sum(r["pf"] * r["count"] for r in r_list) / tot_c if tot_c > 0 else 0
        avg_payoff = sum(r["payoff_r"] * r["count"] for r in r_list) / tot_c if tot_c > 0 else 0
        tot_pts = sum(r["total_pnl_pts"] for r in r_list)
        avg_pts_per_trade = tot_pts / tot_c if tot_c > 0 else 0
        print(f"• {b_name:20s}: {len(r_list):2d} 组 | 总笔数={tot_c:5d} | 加权PF={avg_pf:5.2f} | 加权盈亏比={avg_payoff:5.2f} | 均笔点数={avg_pts_per_trade:+6.2f}点 | 累计总点数={tot_pts:+10.1f}点")


def main():
    print("=== 开始运行棕榈油P 全周期穿透对撞矩阵回测（修正版）===")
    symbol = "KQ.i@DCE.p"
    contract_id = f"tianqin:{symbol}"

    # 1. 全历史版本测试 (Full History)
    full_results: list[dict[str, Any]] = []
    for macro_tf, micro_tf in CANDIDATE_PAIRS:
        r = run_pair_penetration(symbol, contract_id, macro_tf, micro_tf, hold_bars_max=48, min_timestamp=None)
        if r["count"] > 0:
            full_results.append(r)
    full_results.sort(key=lambda x: x["pf"], reverse=True)
    analyze_matrix(full_results, "表1：修正版全历史表现（各组合使用自身可用全部数据）")

    # 2. 同窗口版本测试 (Common Time Window: 2026-08-19 ~ 2026-11-06)
    # 取 1m 的起始时间作为统一门槛
    ds_1m = data_adapter.bars(PROJECT_ROOT, symbol, "1m", contract_id=contract_id, copy_result=False)["bars"]
    common_start_t = ds_1m[0]["time"]
    common_start_str = ds_1m[0].get("source_time")
    print(f"\n统一基准时间窗口起点: {common_start_str} (timestamp={common_start_t})")

    common_results: list[dict[str, Any]] = []
    for macro_tf, micro_tf in CANDIDATE_PAIRS:
        r = run_pair_penetration(symbol, contract_id, macro_tf, micro_tf, hold_bars_max=48, min_timestamp=common_start_t)
        if r["count"] > 0:
            common_results.append(r)
    common_results.sort(key=lambda x: x["pf"], reverse=True)
    analyze_matrix(common_results, "表2：修正版同窗口表现（统一截取 2026-08-19 ~ 2026-11-06，~79 天）")

    # 保存 JSON
    out_full = RUN_DIR / "matrix_full_results.json"
    out_full.write_text(json.dumps(full_results, indent=2, ensure_ascii=False))

    out_common = RUN_DIR / "matrix_common_window_results.json"
    out_common.write_text(json.dumps(common_results, indent=2, ensure_ascii=False))

    print(f"\n全历史结果已保存至: {out_full}")
    print(f"同窗口结果已保存至: {out_common}")


if __name__ == "__main__":
    main()
