"""2026-11-06_39 — 每日审美复核规则赋能多MA动态联动（棕榈油P）

核心目标：
将 Opus 5.5 在“每日审美复核”中根据用户真实标注学习出的核心高权重审美规则，
正式注入并赋能到我们的多MA联动穿透引擎中，检验策略进化能力：

三大核心审美进化注入：
1. 黄金距离甜蜜区 (close_sweet_spot & 惩罚 overextended)：
   - 价格收盘离防守均线的距离必须处于 0.1 ~ 1.2 ATR 的“黄金甜蜜区”。
   - 超过 1.5 ATR 严禁入场（杜绝行情拉太远、止损过大的追单假起爆）。
2. 多均线共振拐头 (turn_sync_count >= 2)：
   - 移植审美复核 features.py 的 local_bend 算法：微观 MA3/MA5/MA10 在近 3~5 根 Bar 内同时从谷底顺势回升翘头。
3. 剔除末端过热暴冲 (trend1_accel 惩罚)：
   - 大周期均线稳定推升 (trend1_slope3 > 0)，但拒绝短期的过度脉冲 (accel <= 0.35 ATR)。

对比矩阵：
- M0_loose: 原宽松基准
- M5_run38: Run 38 的简版微观起爆 (粗糙MA3/5翘头)
- M6_run38: Run 38 的全动态联动版
- E1_sweet_spot: 叠加“黄金距离甜蜜区”过滤
- E2_sync_turn: 升级“多均线共振拐头 (local_bend)”起爆
- E3_aesthetic_evolved: 【审美完全进化版】(黄金甜蜜区 + 共振拐头 + 剔除末端过热)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import prepare_series

CORE_PAIRS = [
    ("60m", "15m"),
    ("120m", "30m"),
    ("30m", "5m"),
    ("60m", "10m"),
]


def check_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 5) -> bool:
    """移植审美复核 features.py 的 local_bend 思想：
    检查均线在最近 lookback 根内是否走出了由回落/走平到重新顺势翘头的谷底结构。
    """
    if i < lookback + 1:
        return False
    # 获取近 lookback+1 根的差分 (斜率)
    slopes = []
    for k in range(i - lookback, i + 1):
        if series[k] is None or series[k - 1] is None:
            return False
        slopes.append((series[k] - series[k - 1]) * direction)

    # 之前有过走弱/下凹 (斜率低谷)，且最新一根斜率明显回升
    past = slopes[:-1]
    trough = min(past)
    latest = slopes[-1]
    return latest > trough and latest > 0


def run_experiment(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    mode: str,
    tick_size: float = 2.0,
    hold_bars_max: int = 48,
    min_timestamp: int | None = None,
) -> dict[str, Any]:
    raw_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]

    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

    if not ds_macro or not ds_micro or len(ds_macro) < 60 or len(ds_micro) < 60:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0, "gap_sl_count": 0}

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

    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    warmup = 60
    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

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

        # 大周期动态特征
        slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M

        # 审美特征 3：剔除末端过热暴冲 (trend1_accel)
        recent_slope_5 = (m20_M - M_macro[20][T - 5]) / (5 * at_M) if T >= 10 else slope_m20
        prior_slope_5 = (M_macro[20][T - 5] - M_macro[20][T - 10]) / (5 * at_M) if T >= 10 else slope_m20
        trend_accel = abs(recent_slope_5 - prior_slope_5)

        if mode in ("M6_run38", "E1_sweet_spot", "E2_sync_turn", "E3_aesthetic_evolved"):
            if is_long_env:
                if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5:
                    continue
            else:
                if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5:
                    continue

        if mode == "E3_aesthetic_evolved":
            # 审美复核规则：过热暴冲加速惩罚
            if trend_accel > 0.35:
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
            if at_m is None or at_m <= 0 or idx_m < 25:
                continue

            if any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20)):
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            upper_wick = hm - max(om, cm)
            lower_wick = min(om, cm) - lm
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]

            m3_m, m5_m, m10_m, m20_m = (
                M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
            )
            prev_m3_m = M_micro[3][idx_m - 1]
            prev_m5_m = M_micro[5][idx_m - 1]

            micro_ma_spread = max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)
            is_converged = (micro_ma_spread <= 0.8 * at_m)

            # 审美特征 1：收盘离慢线的距离 (close_minus_slow_atr)
            dist_to_m10 = abs(cm - m10_m) / at_m
            dist_to_m20 = abs(cm - m20_m) / at_m
            in_sweet_spot = (dist_to_m10 <= 1.2 and dist_to_m20 <= 1.5)  # 黄金距离甜蜜区，拒绝过度发散追单

            # 审美特征 2：微观多均线共振拐头 (turn_sync_count)
            bend_3 = check_local_bend(M_micro[3], idx_m, side, lookback=4)
            bend_5 = check_local_bend(M_micro[5], idx_m, side, lookback=5)
            bend_10 = check_local_bend(M_micro[10], idx_m, side, lookback=6)
            sync_count = int(bend_3) + int(bend_5) + int(bend_10)
            is_multi_sync_bend = (sync_count >= 2)

            trigger = False
            if side == -1:  # 做空
                touch_ma = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                if not touch_ma:
                    continue

                probe_wick = (upper_wick >= 0.25 * bar_range)
                sync_turn_down = (m3_m < prev_m3_m) and (m5_m <= prev_m5_m)
                breakout_down = (cm < om) and (cm < m5_m)
                ma_explosion_legacy = is_converged and sync_turn_down and breakout_down

                if mode == "M0_loose":
                    trigger = (upper_wick >= 0.3 * bar_range) or (cm < om and cm < m5_m) or (m3_m < prev_m3_m and cm < om)
                elif mode == "M5_run38":
                    trigger = ma_explosion_legacy
                elif mode == "M6_run38":
                    trigger = ma_explosion_legacy or probe_wick
                elif mode == "E1_sweet_spot":
                    # M6 叠加黄金距离过滤 (杜绝拉得太远追单)
                    trigger = (ma_explosion_legacy or probe_wick) and in_sweet_spot
                elif mode == "E2_sync_turn":
                    # 升级起爆条件为审美复核的共振拐头
                    sync_explosion = is_converged and is_multi_sync_bend and breakout_down
                    trigger = sync_explosion or probe_wick
                elif mode == "E3_aesthetic_evolved":
                    # 审美复核完全融合版：黄金距离 + 共振拐头 + 防暴冲
                    sync_explosion = is_converged and is_multi_sync_bend and breakout_down
                    trigger = (sync_explosion or probe_wick) and in_sweet_spot

                if trigger:
                    entry_p = cm
                    sl_p = max(hm, prev_hm) + 1.0 * tick_size
                    risk = sl_p - entry_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p + risk
                    trades.append({
                        "side": -1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

            else:  # 做多
                touch_ma = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                if not touch_ma:
                    continue

                probe_wick = (lower_wick >= 0.25 * bar_range)
                sync_turn_up = (m3_m > prev_m3_m) and (m5_m >= prev_m5_m)
                breakout_up = (cm > om) and (cm > m5_m)
                ma_explosion_legacy = is_converged and sync_turn_up and breakout_up

                if mode == "M0_loose":
                    trigger = (lower_wick >= 0.3 * bar_range) or (cm > om and cm > m5_m) or (m3_m > prev_m3_m and cm > om)
                elif mode == "M5_run38":
                    trigger = ma_explosion_legacy
                elif mode == "M6_run38":
                    trigger = ma_explosion_legacy or probe_wick
                elif mode == "E1_sweet_spot":
                    trigger = (ma_explosion_legacy or probe_wick) and in_sweet_spot
                elif mode == "E2_sync_turn":
                    sync_explosion = is_converged and is_multi_sync_bend and breakout_up
                    trigger = sync_explosion or probe_wick
                elif mode == "E3_aesthetic_evolved":
                    sync_explosion = is_converged and is_multi_sync_bend and breakout_up
                    trigger = (sync_explosion or probe_wick) and in_sweet_spot

                if trigger:
                    entry_p = cm
                    sl_p = min(lm, prev_lm) - 1.0 * tick_size
                    risk = entry_p - sl_p
                    if risk < 0.5 * at_m:
                        risk = 0.5 * at_m
                        sl_p = entry_p - risk
                    trades.append({
                        "side": +1,
                        "entry_idx": idx_m,
                        "entry_time": ds_micro[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                    })
                    last_micro_idx = idx_m
                    break

    # 严谨跳空穿透成交撮合与逐笔出场模拟
    results = []
    gap_sl_count = 0
    normal_sl_count = 0

    for tr in trades:
        e_idx = tr["entry_idx"]
        side = tr["side"]
        entry_p = tr["entry_p"]
        sl_p = tr["sl_p"]
        risk = tr["risk"]

        best_p = entry_p
        exit_p = entry_p
        exit_reason = "max_hold"

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            om = O_micro[cur_i]
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:  # 做空
                if om >= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                if hm >= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = entry_p - lm
                best_p = min(best_p, lm)
                if fav >= 2.0 * risk:
                    sl_p = min(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = min(sl_p, best_p + 1.2 * risk)

            else:  # 做多
                if om <= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                if lm <= sl_p:
                    exit_p = sl_p
                    exit_reason = "sl"
                    normal_sl_count += 1
                    break

                fav = hm - entry_p
                best_p = max(best_p, hm)
                if fav >= 2.0 * risk:
                    sl_p = max(sl_p, entry_p)
                if fav >= 3.0 * risk:
                    sl_p = max(sl_p, best_p - 1.2 * risk)

            exit_p = cm

        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "side": side,
            "entry_time": tr["entry_time"],
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
            "exit_reason": exit_reason,
        })

    cnt = len(results)
    if cnt == 0:
        return {"count": 0, "win_rate": 0, "avg_r": 0, "payoff_r": 0, "pf": 0, "avg_risk_pts": 0, "total_pnl_pts": 0, "gap_sl_count": 0}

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
    avg_pts = tot_pnl / cnt

    return {
        "count": cnt,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "payoff_r": payoff_r,
        "pf": pf,
        "avg_risk_pts": avg_risk,
        "total_pnl_pts": tot_pnl,
        "avg_pnl_pts": avg_pts,
        "gap_sl_count": gap_sl_count,
        "normal_sl_count": normal_sl_count,
    }


def main() -> None:
    print("=== 开始运行 Run 39：审美复核规则赋能多MA联动检验（棕榈油P）===")
    modes = [
        ("M0_loose", "原版宽松基准"),
        ("M5_run38", "Run 38微观起爆版"),
        ("M6_run38", "Run 38全联动版"),
        ("E1_sweet_spot", "进化1: 叠加黄金距离甜蜜区"),
        ("E2_sync_turn", "进化2: 升级多均线共振拐头"),
        ("E3_aesthetic_evolved", "进化3: 审美完全进化版"),
    ]

    all_results = []
    symbol = "KQ.i@DCE.p"
    contract_id = "tianqin:KQ.i@DCE.p"

    for macro_tf, micro_tf in CORE_PAIRS:
        pair_key = f"{macro_tf}->{micro_tf}"
        print(f"\n================ 周期组合: {pair_key} ================")
        for m_code, m_desc in modes:
            res = run_experiment(symbol, contract_id, macro_tf, micro_tf, mode=m_code)
            res["macro_tf"] = macro_tf
            res["micro_tf"] = micro_tf
            res["mode"] = m_code
            res["mode_desc"] = m_desc
            all_results.append(res)
            print(
                f"{m_code:<22} | 交易: {res['count']:>4} | 胜率: {res['win_rate']*100:>4.1f}% | "
                f"均R: {res['avg_r']:>+5.2f}R | 盈亏比: {res['payoff_r']:>4.2f} | PF: {res['pf']:>4.2f} | "
                f"单笔: {res['avg_pnl_pts']:>+5.2f}点 | 总点数: {res['total_pnl_pts']:>8.1f}点 | 跳空: {res['gap_sl_count']:>3}笔"
            )

    out_file = RUN_DIR / "comparison_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n全量对比数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
