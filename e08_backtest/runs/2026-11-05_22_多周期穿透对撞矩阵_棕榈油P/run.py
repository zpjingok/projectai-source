"""2026-11-05_22 — 棕榈油P 多周期穿透对撞分形矩阵回测

核心目标：
探索全周期宏微观组合（Macro TF 5m~1d 对 Micro TF 1m~30m），
验证“黄金比例尺（Ratio 4:1 ~ 10:1）”假说，找出全市场最佳跨周期扣扳机组合。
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
    "1d": 240,  # 统一折合国内商品日盘约240~300分钟
}

# 候选对撞组合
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
    ("30m", "5m"),    # 基准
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
    symbol: str, contract_id: str, macro_tf: str, micro_tf: str, hold_bars_max: int = 48
) -> dict[str, Any]:
    ds_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    ds_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]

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

    # 映射 micro 到 macro
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M < n_macro and ds_macro[idx_M]["time"] < tm:
            idx_M += 1
        if idx_M < n_macro:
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

        # 冷却：至少 6 根 micro
        for step_i, idx_m in enumerate(bars_m_inside):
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
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                        "at_m": at_m,
                    })
                    last_micro_idx = idx_m
                    break

    # 微观逐根模拟跟踪
    results = []
    for tr in trades:
        e_idx = tr["entry_idx"]
        side = tr["side"]
        entry_p = tr["entry_p"]
        sl_p = tr["sl_p"]
        risk = tr["risk"]

        best_p = entry_p
        exit_p = entry_p

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:
                fav = entry_p - lm
                best_p = min(best_p, lm)
                if hm >= sl_p:
                    exit_p = sl_p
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
                    break
                if fav >= 2.0 * risk:
                    sl_p = max(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = max(sl_p, best_p - 1.2 * risk)
            exit_p = cm

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
        })

    if not results:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0}

    cnt = len(results)
    wins = [r for r in results if r["pnl"] > 0]
    losses = [r for r in results if r["pnl"] < 0]
    win_rate = len(wins) / cnt
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0)
    avg_win_r = (sum(r["ret_r"] for r in wins) / len(wins)) if wins else 0
    avg_loss_r = (sum(abs(r["ret_r"]) for r in losses) / len(losses)) if losses else 0
    payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0
    avg_r = sum(r["ret_r"] for r in results) / cnt
    avg_risk = sum(r["risk"] for r in results) / cnt
    tot_pnl = sum(r["pnl"] for r in results)

    ratio = TF_MINUTES[macro_tf] / TF_MINUTES[micro_tf]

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
    }


def main():
    print("=== 开始运行棕榈油P 全周期穿透对撞矩阵回测 ===")
    
    symbol = "KQ.i@DCE.p"
    contract_id = f"tianqin:{symbol}"

    matrix_res: list[dict[str, Any]] = []

    for macro_tf, micro_tf in CANDIDATE_PAIRS:
        r = run_pair_penetration(symbol, contract_id, macro_tf, micro_tf)
        if r["count"] > 0:
            matrix_res.append(r)

    # 排序：按获利因子 PF 从大到小排列
    matrix_res.sort(key=lambda x: x["pf"], reverse=True)

    print("\n=== 1. 棕榈油P 跨周期穿透排位表 (按获利因子 PF 降序) ===")
    print("宏观\\微观     | 比例(Ratio) | 交易笔数 | 胜率   | 单笔平均R | 盈亏比(R) | 获利因子(PF) | 平均止损点数 | 累计总点数")
    print("-" * 105)
    for r in matrix_res:
        pair_str = f"{r['macro_tf']:>4s} -> {r['micro_tf']:<4s}"
        print(
            f"{pair_str:13s} | {r['ratio']:9.1f}:1 | {r['count']:8d} | {r['win_rate']*100:5.1f}% | "
            f"{r['avg_r']:+8.2f}R | {r['payoff_r']:8.2f} | {r['pf']:11.2f} | {r['avg_risk_pts']:11.1f}点 | {r['total_pnl_pts']:+10.1f}点"
        )

    # 二维热力矩阵输出
    macro_cols = ["5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"]
    micro_rows = ["1m", "3m", "5m", "10m", "15m", "30m", "60m"]

    grid = {m_row: {M_col: "-" for M_col in macro_cols} for m_row in micro_rows}
    for r in matrix_res:
        m_row = r["micro_tf"]
        M_col = r["macro_tf"]
        if m_row in grid and M_col in grid[m_row]:
            grid[m_row][M_col] = f"{r['pf']:.2f}({r['count']})"

    print("\n=== 2. 二维跨周期对撞热力矩阵 (单元格: PF值(笔数)) ===")
    header = f"{'Micro \\ Macro':<12s} | " + " | ".join(f"{c:>10s}" for c in macro_cols)
    print(header)
    print("-" * len(header))
    for m_row in micro_rows:
        row_str = f"{m_row:<12s} | " + " | ".join(f"{grid[m_row][c]:>10s}" for c in macro_cols)
        print(row_str)

    # 黄金比例区间统计
    print("\n=== 3. 比例尺(Ratio)区间聚合分析 ===")
    buckets = {
        "超低比例 (<= 3:1)": [r for r in matrix_res if r["ratio"] <= 3.1],
        "黄金适中 (4:1 ~ 6:1)": [r for r in matrix_res if 3.5 <= r["ratio"] <= 6.5],
        "黄金较高 (8:1 ~ 10:1)": [r for r in matrix_res if 7.5 <= r["ratio"] <= 10.5],
        "超高比例 (>= 12:1)": [r for r in matrix_res if r["ratio"] >= 11.5],
    }

    for b_name, r_list in buckets.items():
        if not r_list:
            continue
        tot_c = sum(r["count"] for r in r_list)
        avg_pf = sum(r["pf"] * r["count"] for r in r_list) / tot_c if tot_c > 0 else 0
        avg_payoff = sum(r["payoff_r"] * r["count"] for r in r_list) / tot_c if tot_c > 0 else 0
        tot_pts = sum(r["total_pnl_pts"] for r in r_list)
        print(f"• {b_name:20s}: 包含 {len(r_list)} 组, 总笔数={tot_c:5d}, 加权PF={avg_pf:5.2f}, 加权盈亏比={avg_payoff:5.2f}, 累计总点数={tot_pts:+10.1f}点")

    # 保存 JSON
    out_file = RUN_DIR / "matrix_results.json"
    out_file.write_text(json.dumps(matrix_res, indent=2))
    print(f"\n对撞矩阵数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
