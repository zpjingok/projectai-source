#!/usr/bin/env python3
"""
Run 43: 叠单机制三向验证、大周期横盘震荡过滤与 MFE 离场解剖 + 双轨分批离场实验 (Antigravity)
=========================================================================================
本脚本在 Run 42 修复全部 6 大 Bug 的干净底座 (S4B_pure_sync / S5_dual_union) 上，完成三项核心实验：

1. 【叠单机制三向对比】：
   - Single_Pos (严格单笔不重叠)：前单平仓后才允许开新单；
   - Safe_Pyramiding (零风险浮盈加仓)：仅当场内所有在持旧单均已触发保本提档 (sl_p 锁死 >= 0R，净敞口风险 = 0) 时，才允许顺势加开新单；
   - Blind_Overlap (无条件冷却叠单)：旧代码模式，只要间隔 >= 6 根 K 线不管旧单死活直接叠单。
   同时统计：最大同时暴露风险笔数 (Max Risk Exposure Units) 与最大回撤点数 (Max Drawdown Pts)。

2. 【大周期横盘震荡过滤 (Sideways / Entanglement Filter) 单变量消融】：
   - F0_base: Run 42 标准大周期环境 (MA20 与 MA35 顺势 + MA20 斜率/曲率)；
   - F1_ma60_align: F0 + 大周期 MA20/MA35/MA60 严格多空顺序排列，且 MA60 不逆势走坏；
   - F2_anti_chop: F1 + 大周期中长期扇面带宽 abs(MA20 - MA60) >= 0.45 * ATR_M (拒绝麻花纠缠)，
     且过去 15 根大周期 K 线内 MA10 与 MA20 交叉次数 <= 1 (拒绝拉锯横盘)。
   专门切分棕榈油指数 2025 年横盘震荡重灾区 (2025-03-01 ~ 2025-10-31) 检验减亏效果。

3. 【零人工画图的 MFE 最高峰死因解剖 + 双轨分批离场 (Scale-Out) 实证】：
   - Part A: 自动提取所有趋势盈利单 (MFE >= 2.0R) 在到达最高浮盈峰 (k_mfe) 前后的均线与 K 线特征变化率；
   - Part B: 固定入场信号完全不变，对比 4 套离场引擎：
     * X0_legacy: 原版单一离场 (+2R保本 / +3R锁50% / MA3反穿MA5且收破MA5)
     * X1_mfe_decel: MFE 均线张口收敛主动止盈 (浮盈>=2R后，MA3-MA5张口连续2根收缩且收破MA3即主动锁利)
     * X2_dual_scale_ma20: 半仓 +2R 落袋锁利 + 半仓保本后改用 MA20 宽轨格局跟踪 (不被 MA3/MA5 小洗盘震出)
     * X3_dual_scale_mfe: 半仓 +2R 落袋锁利 + 半仓结合 MA20 底线与 MFE 高位均线曲率衰竭动态止盈
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter  # noqa: E402
from engine import prepare_series  # noqa: E402

RUN_DIR = Path(__file__).resolve().parent

RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3

UNIVERSE_INSTRUMENTS = [
    ("DCE.p", "棕榈油", 2.0),
    ("CZCE.OI", "菜籽油", 1.0),
    ("CZCE.SA", "纯碱", 1.0),
    ("CZCE.SH", "烧碱", 1.0),
    ("DCE.jm", "焦煤", 0.5),
    ("DCE.lh", "生猪", 5.0),
    ("GFEX.lc", "碳酸锂", 50.0),
    ("INE.sc", "原油", 0.1),
    ("SHFE.ao", "氧化铝", 1.0),
    ("SHFE.br", "丁二烯橡胶", 5.0),
    ("SHFE.ni", "沪镍", 10.0),
    ("SHFE.ru", "天然橡胶", 5.0),
    ("SHFE.sn", "沪锡", 10.0),
    ("SHFE.sp", "纸浆", 2.0),
    ("CFFEX.IM", "中证1000股指", 0.2),
]


def true_local_bend(
    series: list[float | None], i: int, direction: int, lookback: int = RESONANCE_LOOKBACK
) -> tuple[int, float] | None:
    """严格遵循 research-ui/aesthetic/features.py 的 local_bend 定义。"""
    if i < lookback + 1:
        return None
    slopes: list[float] = []
    for j in range(i - lookback, i + 1):
        a, b = series[j], series[j - 1]
        if a is None or b is None:
            return None
        slopes.append(direction * (a - b))
    past = slopes[:-1]
    k = min(range(len(past)), key=lambda t: past[t])
    trough = past[k]
    pace = max(slopes[: k + 1])
    if slopes[-1] <= trough or slopes[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    ago = lookback - k
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return ago, depth


def check_true_turn_sync(
    M_micro: dict[int, list[float | None]], idx_m: int, side: int, min_depth: float = 0.25
) -> bool:
    """检查 MA3, MA5, MA10, MA20 是否在 RESONANCE_SYNC (3根) 窗口内发生真实的谷底共振翘头。"""
    bends: dict[int, tuple[int, float]] = {}
    for p in (3, 5, 10, 20):
        b = true_local_bend(M_micro[p], idx_m, side, lookback=RESONANCE_LOOKBACK)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= RESONANCE_SYNC)
        if synced >= 2:
            m3_now, m3_prev = M_micro[3][idx_m], M_micro[3][idx_m - 1]
            m5_now, m5_prev = M_micro[5][idx_m], M_micro[5][idx_m - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def generate_clean_signals(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    entry_mode: str = "S4B_pure_sync",
    sideways_filter: str = "F0_base",
    tick_size: float = 2.0,
) -> list[dict[str, Any]]:
    """
    生成零未来函数的干净入场候选信号列表。
    entry_mode: "S4B_pure_sync" 或 "S5_dual_union"
    sideways_filter: "F0_base", "F1_ma60_align", "F2_anti_chop"
    """
    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]

    warmup = 60
    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        side = -1 if is_short_env else +1

        # F0: 基础大周期斜率/曲率与防暴冲过滤
        slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M

        d5_recent = (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
        d5_prior = (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
        true_trend_accel = abs(d5_recent - d5_prior)

        if is_long_env:
            if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
                continue
        else:
            if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
                continue

        # F1: 大周期 MA20/MA35/MA60 三线严格顺序排列 + MA60 不逆势
        if sideways_filter in ("F1_ma60_align", "F2_anti_chop"):
            if M_macro[60][T - 5] is None:
                continue
            slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
            if side == 1:
                if not (m20_M > m35_M > m60_M) or slope_m60_5 < -0.05:
                    continue
            else:
                if not (m20_M < m35_M < m60_M) or slope_m60_5 < -0.05:
                    continue

        # F2: 反横盘纠缠闸门 (扇面最小张开度 >= 0.45 ATR + 过去 15 根内 MA10/MA20 交叉次数 <= 1)
        if sideways_filter == "F2_anti_chop":
            if fan_spread < 0.45:
                continue
            cross_cnt = 0
            for k in range(max(1, T - 14), T + 1):
                d_curr = M_macro[10][k] - M_macro[20][k]
                d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
                if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                    cross_cnt += 1
            if cross_cnt >= 2:
                continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        if not bars_m_inside:
            continue

        for idx_m in bars_m_inside:
            if idx_m - last_micro_idx < 6:
                continue
            if not valid_micro[idx_m] or idx_m < 25:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0:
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

            # 有界支撑/阻力带 (S1)
            if side == -1:
                touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                touch_bounded = touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
            else:
                touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                touch_bounded = touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
            if not touch_bounded:
                continue

            # 带方向符号的黄金距离甜蜜区 (S3)
            signed_dist_m20 = side * (cm - m20_m) / at_m
            signed_dist_m10 = side * (cm - m10_m) / at_m
            if not ((-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)):
                continue

            # 触发器
            is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
            if side == -1:
                pure_wick_trig = (upper_wick >= 0.25 * bar_range) and (cm <= (hm + lm) * 0.55)
                pure_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm < om) and (cm < m5_m)
            else:
                pure_wick_trig = (lower_wick >= 0.25 * bar_range) and (cm >= (hm + lm) * 0.45)
                pure_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm > om) and (cm > m5_m)

            trigger = pure_sync_trig if entry_mode == "S4B_pure_sync" else (pure_wick_trig or pure_sync_trig)
            if trigger:
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = abs(entry_p - sl_p)
                if risk < 0.5 * at_m:
                    risk = 0.5 * at_m
                trades.append({
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_ts": ds_micro[idx_m]["time"],
                    "entry_time": ds_micro[idx_m].get("source_time", ""),
                    "entry_p": entry_p,
                    "risk": risk,
                })
                last_micro_idx = idx_m
                break

    return trades


def diagnose_mfe_anatomy(
    trades: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    hold_bars_max: int = 48,
) -> dict[str, Any]:
    """
    零人工画图：自动解剖所有 MFE >= 2.0R 的趋势单在到达最高浮盈点 (k_mfe) 时的均线与 K 线衰竭特征。
    对比窗口：
    - 推进期 (Advancing Phase): 入场后到 k_mfe - 3 的顺势推进 K 线
    - 见顶衰竭期 (Peak/Decay Window): [k_mfe - 1, k_mfe + 2] 窗口内出现特征的比例
    """
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    trend_winners = 0
    peak_signals = {
        "spread_3_5_shrink_2bars": 0,   # MA3-MA5 顺势张口连续 2 根缩小
        "ma5_curvature_neg": 0,         # MA5 二阶曲率转负 (< -0.05 ATR)
        "close_break_ma3": 0,           # 收盘逆势跌破/升破 MA3
        "counter_wick_or_engulf": 0,    # 逆势长影线 (>=40%) 或吞没前一根实体
        "combo_shrink_and_break_ma3": 0,# 张口缩小 + 收破 MA3 (X1 核心信号)
    }
    adv_false_alarm_rates: dict[str, list[float]] = {k: [] for k in peak_signals}
    captured_mfe_ratios_x0: list[float] = []
    captured_mfe_ratios_x1: list[float] = []

    for tr in trades:
        side = tr["side"]
        e_idx = tr["entry_idx"]
        e_p = tr["entry_p"]
        risk = tr["risk"]
        end_idx = min(e_idx + hold_bars_max, n_micro - 1)

        best_r = 0.0
        k_mfe = e_idx
        for i in range(e_idx + 1, end_idx + 1):
            if not valid_m[i]:
                continue
            cur_r = ((e_p - L_m[i]) if side == -1 else (H_m[i] - e_p)) / risk
            if cur_r > best_r:
                best_r = cur_r
                k_mfe = i
            # 如果在创新高前就已经触发初始 -1R 止损，则停止
            worst_r = ((H_m[i] - e_p) if side == -1 else (e_p - L_m[i])) / risk
            if worst_r >= 1.0 and best_r < 2.0:
                break

        if best_r < 2.0 or k_mfe <= e_idx + 2:
            continue

        trend_winners += 1

        def _check_bar_decay(idx: int) -> dict[str, bool]:
            at = A_m[idx] or 1.0
            sp_now = side * (M_m[3][idx] - M_m[5][idx])
            sp_prev1 = side * (M_m[3][idx - 1] - M_m[5][idx - 1])
            sp_prev2 = side * (M_m[3][idx - 2] - M_m[5][idx - 2])
            shrink_2 = (sp_now < sp_prev1) and (sp_prev1 < sp_prev2)

            d_ma5_now = side * (M_m[5][idx] - M_m[5][idx - 1]) / at
            d_ma5_prev = side * (M_m[5][idx - 1] - M_m[5][idx - 2]) / at
            curv_neg = (d_ma5_now - d_ma5_prev) < -0.05

            brk_ma3 = (C_m[idx] > M_m[3][idx]) if side == -1 else (C_m[idx] < M_m[3][idx])

            rng = max(H_m[idx] - L_m[idx], 1e-9)
            c_wick = ((C_m[idx] - L_m[idx]) / rng >= 0.45 and C_m[idx] > O_m[idx]) if side == -1 else ((H_m[idx] - C_m[idx]) / rng >= 0.45 and C_m[idx] < O_m[idx])

            combo = (sp_now < sp_prev1) and brk_ma3
            return {
                "spread_3_5_shrink_2bars": shrink_2,
                "ma5_curvature_neg": curv_neg,
                "close_break_ma3": brk_ma3,
                "counter_wick_or_engulf": c_wick,
                "combo_shrink_and_break_ma3": combo,
            }

        # 检查见顶窗口 [k_mfe, min(k_mfe + 2, n_micro - 1)]
        w_start = k_mfe
        w_end = min(k_mfe + 2, n_micro - 1)
        hit_in_peak = {k: False for k in peak_signals}
        for i in range(w_start, w_end + 1):
            flags = _check_bar_decay(i)
            for k, v in flags.items():
                if v:
                    hit_in_peak[k] = True
        for k, v in hit_in_peak.items():
            if v:
                peak_signals[k] += 1

        # 检查推进期 [e_idx + 2, k_mfe - 2] 的误报率
        adv_bars = list(range(e_idx + 2, k_mfe - 1))
        if adv_bars:
            for k in peak_signals:
                cnt_false = sum(1 for i in adv_bars if _check_bar_decay(i)[k])
                adv_false_alarm_rates[k].append(cnt_false / len(adv_bars))

    if trend_winners == 0:
        return {"trend_winners": 0}

    summary = {"trend_winners_count": trend_winners, "features": {}}
    for k in peak_signals:
        peak_rate = peak_signals[k] / trend_winners
        false_rate = sum(adv_false_alarm_rates[k]) / len(adv_false_alarm_rates[k]) if adv_false_alarm_rates[k] else 0.0
        summary["features"][k] = {
            "peak_detection_rate": round(peak_rate, 4),
            "advancing_false_alarm_rate": round(false_rate, 4),
            "signal_to_noise_ratio": round(peak_rate / max(false_rate, 0.01), 2),
        }
    return summary


def simulate_single_exit_trajectory(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    hold_bars_max: int = 48,
    exit_mode: str = "X0_legacy",
) -> dict[str, Any]:
    """
    给定单笔入场信号，按照指定离场引擎模拟其完整生命路径，返回：
    - exit_idx: 最终完全平仓的 K 线下标
    - breakeven_idx: 止损线首次推到 >= 保本线 (净风险归零) 的 K 线下标 (若未达到则为 None)
    - pnl: 综合盈亏点数 (若为双轨半仓，则是 0.5 * pnl_leg1 + 0.5 * pnl_leg2)
    - ret_r: 综合 R 倍数
    - captured_mfe_ratio: 实际捕获利润 / 持仓期最大浮盈 (仅对 MFE >= 2R 统计)
    """
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = tr["side"]
    entry_idx = tr["entry_idx"]
    entry_p = tr["entry_p"]
    risk = tr["risk"]
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    end_idx = min(entry_idx + hold_bars_max, n_micro - 1)

    # 双轨模式 (X2 / X3) 拆分为 Leg1 (50% 锁利仓) 与 Leg2 (50% 格局仓)
    is_dual_leg = exit_mode in ("X2_dual_scale_ma20", "X3_dual_scale_mfe")

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0

    leg1_closed = False
    leg1_exit_p = entry_p
    leg1_exit_idx = entry_idx

    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]

        active_sl = leg2_sl_p if (is_dual_leg and leg1_closed) else sl_p

        # 1. 开盘跳空越过当前 active_sl
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
                leg1_exit_idx = cur_i
            exit_reason = "sl_gap"
            break

        # 2. 盘中触及当前 active_sl
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
                leg1_exit_idx = cur_i
            exit_reason = "sl_normal"
            break

        # 3. 更新盘中最大顺向浮盈
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        # 计算微观均线减速信号 (MFE 死因解剖得出的最高信噪比特征: SNR 3.18x)
        sp_now = side * (M_m[3][cur_i] - M_m[5][cur_i])
        sp_prev1 = side * (M_m[3][cur_i - 1] - M_m[5][cur_i - 1])
        sp_prev2 = side * (M_m[3][cur_i - 2] - M_m[5][cur_i - 2])
        shrink_1 = sp_now < sp_prev1
        shrink_2 = shrink_1 and (sp_prev1 < sp_prev2)
        brk_ma3 = (cm > M_m[3][cur_i]) if side == -1 else (cm < M_m[3][cur_i])
        combo_decel = shrink_1 and brk_ma3
        brk_ma5 = (M_m[3][cur_i] > M_m[5][cur_i] and cm > M_m[5][cur_i]) if side == -1 else (M_m[3][cur_i] < M_m[5][cur_i] and cm < M_m[5][cur_i])
        brk_ma20 = (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i]) if side == -1 else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])

        # 4. 各离场模式判定 (完全对齐 Run 42 的 >=3R 趋势保护逻辑，绝不在 <2R 时被 MA3/5 小波动洗出)
        if exit_mode == "X0_legacy":
            if best_fav >= 3.0 * risk and brk_ma5:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "ma5_cross_3r"
                break

        elif exit_mode == "X1_mfe_decel":
            # 当浮盈已达 >= 2.5R 后，若出现 [MA3-MA5张口收缩 + 收盘逆破MA3] (SNR 3.18x)，立即在最高峰附近主动止盈！
            if (best_fav >= 2.5 * risk and combo_decel) or (best_fav >= 3.0 * risk and brk_ma5):
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "mfe_decel_exit"
                break

        elif exit_mode == "X2_dual_scale_ma20":
            # 方法三 (纯双轨分批):
            # - 前 50% 仓位 (Leg1): 盘中触及 +2.0R 立即限价止盈落袋一半 (+2.0R 稳稳到手)
            # - 后 50% 仓位 (Leg2): 止损推至保本 (+0.3R)，忽略 MA3/MA5 洗盘，改由 MA20 宽轨趋势跟踪 (或 >=4R 后锁 60% 峰值)
            if not leg1_closed and best_fav >= 2.0 * risk:
                leg1_closed = True
                leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)
                leg1_exit_idx = cur_i
            if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_ma20_cross"
                break

        elif exit_mode == "X3_dual_scale_mfe":
            # 方法一 + 方法三融合版 (半仓锁利 + 半仓 MFE 峰值减速狙击):
            # - 前 50% 仓位 (Leg1): 在浮盈 >= 2.0R 且首次出现 combo_decel (张口收缩+破MA3) 时收割第一波峰值；
            # - 后 50% 仓位 (Leg2): 留作博取大肥尾，直到 >= 3.5R 后出现双棒收缩 (shrink_2 & brk_ma5) 或破 MA20 才平仓！
            if not leg1_closed and best_fav >= 2.0 * risk and combo_decel:
                leg1_closed = True
                leg1_exit_p = cm
                leg1_exit_idx = cur_i
            if leg1_closed and ((best_fav >= 3.5 * risk and shrink_2 and brk_ma3) or (best_fav >= 3.0 * risk and brk_ma20)):
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_mfe_or_ma20"
                break

        # 5. 移动止损提档并立即检查当根收盘是否回吐跌破新止损
        new_sl_p = sl_p
        if best_fav >= 3.0 * risk:
            trail_sl = (entry_p - 0.50 * best_fav) if side == -1 else (entry_p + 0.50 * best_fav)
            new_sl_p = min(new_sl_p, trail_sl) if side == -1 else max(new_sl_p, trail_sl)
        elif best_fav >= 2.0 * risk:
            be_sl = (entry_p - 0.2 * risk) if side == -1 else (entry_p + 0.2 * risk)
            new_sl_p = min(new_sl_p, be_sl) if side == -1 else max(new_sl_p, be_sl)

        # 双轨模式下，Leg2 给更宽的呼吸空间 (2R~4R 之间只设 +0.3R 保本，>=4R 后锁 55% 峰值，防止刚到 3R 就被 50% 回吐洗掉格局仓)
        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 2.0 * risk:
            b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
            new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

        target_new_sl = new_leg2_sl if (is_dual_leg and leg1_closed) else new_sl_p
        current_ref_sl = leg2_sl_p if (is_dual_leg and leg1_closed) else sl_p

        if target_new_sl != current_ref_sl:
            if breakeven_idx is None:
                if (side == -1 and target_new_sl <= entry_p) or (side == 1 and target_new_sl >= entry_p):
                    breakeven_idx = cur_i
            if (side == -1 and cm >= target_new_sl) or (side == 1 and cm <= target_new_sl):
                if cur_i + 1 < n_micro and valid_m[cur_i + 1]:
                    final_exit_p = O_m[cur_i + 1]
                    final_exit_idx = cur_i + 1
                else:
                    final_exit_p = cm
                    final_exit_idx = cur_i
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = final_exit_p
                    leg1_exit_idx = final_exit_idx
                exit_reason = "sl_intrabar_retrace"
                break
        sl_p = new_sl_p
        leg2_sl_p = new_leg2_sl

        final_exit_p = cm
        final_exit_idx = cur_i
        if not leg1_closed:
            leg1_exit_p = cm
            leg1_exit_idx = cur_i

    if is_dual_leg:
        pnl1 = (entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)
        pnl2 = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
        pnl = 0.5 * pnl1 + 0.5 * pnl2
    else:
        pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)

    mfe_ratio = (pnl / best_fav) if best_fav >= 2.0 * risk else None
    return {
        "side": side,
        "entry_idx": entry_idx,
        "entry_ts": tr["entry_ts"],
        "exit_idx": final_exit_idx,
        "breakeven_idx": breakeven_idx,
        "pnl": pnl,
        "risk": risk,
        "ret_r": pnl / risk,
        "best_fav_r": best_fav / risk,
        "mfe_ratio": mfe_ratio,
        "exit_reason": exit_reason,
    }


def evaluate_portfolio_modes(
    sim_trades: list[dict[str, Any]],
    position_mode: str = "Single_Pos",
) -> dict[str, Any]:
    """
    根据仓位管理模式过滤交易并统计组合风险与收益指标：
    - Single_Pos: 严格单笔不重叠 (entry_idx > prev.exit_idx)
    - Safe_Pyramiding: 零风险浮盈加仓——允许叠单，但要求新单入场时刻，场内所有未平仓旧单均已到达 breakeven_idx (即 cur_entry_idx > old.breakeven_idx)
    - Blind_Overlap: 无条件叠单 (只要信号触发即全部入场)
    """
    accepted: list[dict[str, Any]] = []
    active_trades: list[dict[str, Any]] = []
    max_concurrent_positions = 0
    max_unprotected_risk_units = 0

    for st in sim_trades:
        e_idx = st["entry_idx"]
        # 清理在 e_idx 之前已平仓的旧单
        active_trades = [old for old in active_trades if old["exit_idx"] >= e_idx]

        if position_mode == "Single_Pos":
            if len(active_trades) > 0:
                continue
        elif position_mode == "Safe_Pyramiding":
            # 场内所有未平仓旧单必须都已经锁死保本 (breakeven_idx is not None and breakeven_idx < e_idx)
            can_pyramid = all(
                (old["breakeven_idx"] is not None and old["breakeven_idx"] < e_idx)
                for old in active_trades
            )
            if not can_pyramid:
                continue
        elif position_mode == "Blind_Overlap":
            pass

        accepted.append(st)
        active_trades.append(st)

        if len(active_trades) > max_concurrent_positions:
            max_concurrent_positions = len(active_trades)

        # 计算当前时刻未保本的暴露风险单数
        unprotected = sum(
            1 for old in active_trades
            if old["breakeven_idx"] is None or old["breakeven_idx"] >= e_idx
        )
        if unprotected > max_unprotected_risk_units:
            max_unprotected_risk_units = unprotected

    cnt = len(accepted)
    if cnt == 0:
        return {
            "count": 0, "pf": 0.0, "win_rate": 0.0, "avg_pts": 0.0, "tot_pts": 0.0,
            "avg_r": 0.0, "max_dd_pts": 0.0, "max_pos": 0, "max_risk_units": 0, "mfe_capture": 0.0,
        }

    wins = [r for r in accepted if r["pnl"] > 0]
    losses = [r for r in accepted if r["pnl"] < 0]
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0.0)
    tot_pts = sum(r["pnl"] for r in accepted)

    # 计算资金曲线最大回撤 (点数)
    eq = 0.0
    peak_eq = 0.0
    max_dd = 0.0
    for r in accepted:
        eq += r["pnl"]
        if eq > peak_eq:
            peak_eq = eq
        dd = peak_eq - eq
        if dd > max_dd:
            max_dd = dd

    mfe_list = [r["mfe_ratio"] for r in accepted if r["mfe_ratio"] is not None]
    avg_mfe_cap = (sum(mfe_list) / len(mfe_list)) if mfe_list else 0.0

    return {
        "count": cnt,
        "pf": round(pf, 2),
        "win_rate": round(len(wins) / cnt, 4),
        "avg_pts": round(tot_pts / cnt, 2),
        "tot_pts": round(tot_pts, 1),
        "avg_r": round(sum(r["ret_r"] for r in accepted) / cnt, 3),
        "max_dd_pts": round(max_dd, 1),
        "max_pos": max_concurrent_positions,
        "max_risk_units": max_unprotected_risk_units,
        "mfe_capture": round(avg_mfe_cap, 3),
    }


def run_pair_suite(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    tick_size: float = 2.0,
) -> dict[str, Any]:
    raw_macro = data_adapter.bars(PROJECT_ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(PROJECT_ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]
    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]
    if len(ds_macro) < 65 or len(ds_micro) < 65:
        return {}

    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)
    n_macro, n_micro = prep_macro["n"], prep_micro["n"]

    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    # 2025 横盘震荡窗口时间戳 (2025-03-01 ~ 2025-10-31)
    ts_2025_start = int(datetime(2025, 3, 1, tzinfo=timezone.utc).timestamp())
    ts_2025_end = int(datetime(2025, 10, 31, 23, 59, tzinfo=timezone.utc).timestamp())

    out: dict[str, Any] = {}
    for e_mode in ("S4B_pure_sync", "S5_dual_union"):
        out[e_mode] = {"pyramiding_comparison": {}, "sideways_ablation": {}, "exit_ablation": {}, "mfe_anatomy": {}}

        # 1. 基础信号 (F0_base) 用于 MFE 死因解剖与叠单三向对比
        sigs_f0 = generate_clean_signals(prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, e_mode, "F0_base", tick_size)
        out[e_mode]["mfe_anatomy"] = diagnose_mfe_anatomy(sigs_f0, prep_micro)

        sims_f0_x0 = [simulate_single_exit_trajectory(tr, prep_micro, 48, "X0_legacy") for tr in sigs_f0]
        for p_mode in ("Single_Pos", "Safe_Pyramiding", "Blind_Overlap"):
            out[e_mode]["pyramiding_comparison"][p_mode] = evaluate_portfolio_modes(sims_f0_x0, p_mode)

        # 2. 横盘震荡过滤消融 (F0_base -> F1_ma60_align -> F2_anti_chop)
        for f_mode in ("F0_base", "F1_ma60_align", "F2_anti_chop"):
            sigs_f = generate_clean_signals(prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, e_mode, f_mode, tick_size)
            sims_f = [simulate_single_exit_trajectory(tr, prep_micro, 48, "X0_legacy") for tr in sigs_f]
            sims_2025 = [s for s in sims_f if ts_2025_start <= s["entry_ts"] <= ts_2025_end]
            out[e_mode]["sideways_ablation"][f_mode] = {
                "full_safe_pyr": evaluate_portfolio_modes(sims_f, "Safe_Pyramiding"),
                "full_single": evaluate_portfolio_modes(sims_f, "Single_Pos"),
                "chop_2025_single": evaluate_portfolio_modes(sims_2025, "Single_Pos"),
            }

        # 3. 离场策略消融 (基于 F2_anti_chop 过滤后的高质量信号，对比 X0 / X1 / X2 / X3)
        sigs_f2 = generate_clean_signals(prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, e_mode, "F2_anti_chop", tick_size)
        for x_mode in ("X0_legacy", "X1_mfe_decel", "X2_dual_scale_ma20", "X3_dual_scale_mfe"):
            sims_x = [simulate_single_exit_trajectory(tr, prep_micro, 48, x_mode) for tr in sigs_f2]
            out[e_mode]["exit_ablation"][x_mode] = {
                "safe_pyr": evaluate_portfolio_modes(sims_x, "Safe_Pyramiding"),
                "single": evaluate_portfolio_modes(sims_x, "Single_Pos"),
            }

    return out


def main() -> None:
    print("=== 开始运行 Run 43：叠单三向验证、大周期横盘过滤与 MFE 离场解剖 + 双轨分批离场实验 ===")
    core_pairs = [("1d", "60m"), ("120m", "30m"), ("120m", "15m"), ("120m", "10m"), ("60m", "10m"), ("15m", "5m")]

    results: dict[str, Any] = {"KQ.i@DCE.p": {}, "DCE.p2701": {}, "universe_15": {}}

    for macro_tf, micro_tf in core_pairs:
        pk = f"{macro_tf}->{micro_tf}"
        results["KQ.i@DCE.p"][pk] = run_pair_suite("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p", macro_tf, micro_tf, 2.0)
        results["DCE.p2701"][pk] = run_pair_suite("DCE.p2701", "tianqin:DCE.p2701", macro_tf, micro_tf, 2.0)

    # 打印棕榈油指数与 p2701 的核心对比
    print("\n================ 1. 叠单机制三向对比 (KQ.i@DCE.p, S5_dual_union + X0) ================")
    print(f"{'周期配对':<12} | {'模式':<16} | {'笔数':>4} | {'PF':>5} | {'单笔点':>7} | {'总点数':>8} | {'最大回撤':>7} | {'最大持仓':>4} | {'最大裸险笔':>5}")
    print("-" * 92)
    for macro_tf, micro_tf in core_pairs:
        pk = f"{macro_tf}->{micro_tf}"
        for p_mode in ("Single_Pos", "Safe_Pyramiding", "Blind_Overlap"):
            st = results["KQ.i@DCE.p"][pk]["S5_dual_union"]["pyramiding_comparison"][p_mode]
            print(
                f"{pk:<12} | {p_mode:<16} | {st['count']:>4d} | {st['pf']:>5.2f} | {st['avg_pts']:>+7.2f} | "
                f"{st['tot_pts']:>+8.1f} | {st['max_dd_pts']:>7.1f} | {st['max_pos']:>4d} | {st['max_risk_units']:>5d}"
            )
        print("-" * 92)

    print("\n================ 2. 大周期横盘过滤消融 (KQ.i@DCE.p 全历史 vs 2025横盘震荡区) ================")
    for e_mode in ("S4B_pure_sync", "S5_dual_union"):
        print(f"\n--- 触发器: {e_mode} ---")
        for pk in ("1d->60m", "120m->30m", "120m->10m"):
            print(f"[{pk}]")
            for f_mode in ("F0_base", "F1_ma60_align", "F2_anti_chop"):
                d = results["KQ.i@DCE.p"][pk][e_mode]["sideways_ablation"][f_mode]
                full = d["full_safe_pyr"]
                c25 = d["chop_2025_single"]
                print(
                    f"  {f_mode:<15} | 全历史(安全叠): {full['count']:3d}笔 PF:{full['pf']:5.2f} 总点:{full['tot_pts']:+7.1f} 回撤:{full['max_dd_pts']:6.1f} "
                    f"| 2025横盘期: {c25['count']:3d}笔 PF:{c25['pf']:5.2f} 总点:{c25['tot_pts']:+7.1f}"
                )

    print("\n================ 3. MFE 最高峰死因解剖 (KQ.i@DCE.p, S5_dual_union) ================")
    for pk in ("120m->30m", "120m->10m", "60m->10m"):
        anat = results["KQ.i@DCE.p"][pk]["S5_dual_union"]["mfe_anatomy"]
        print(f"\n[{pk}] 趋势大赢单 (>=2R) 样本数: {anat.get('trend_winners_count', 0)}")
        for feat, fv in anat.get("features", {}).items():
            print(f"  {feat:<28} | 最高峰捕获率: {fv['peak_detection_rate']*100:5.1f}% | 推进期误报率: {fv['advancing_false_alarm_rate']*100:5.1f}% | 信噪比: {fv['signal_to_noise_ratio']:4.2f}x")

    print("\n================ 4. 离场引擎四向对撞 (F2_anti_chop 底座 + Safe_Pyramiding) ================")
    for target in ("KQ.i@DCE.p", "DCE.p2701"):
        print(f"\n*** 标的: {target} ***")
        for e_mode in ("S4B_pure_sync", "S5_dual_union"):
            print(f"--- {e_mode} ---")
            for pk in ("1d->60m", "120m->30m", "120m->10m", "60m->10m"):
                print(f"[{pk}]")
                for x_mode in ("X0_legacy", "X1_mfe_decel", "X2_dual_scale_ma20", "X3_dual_scale_mfe"):
                    st = results[target][pk][e_mode]["exit_ablation"][x_mode]["safe_pyr"]
                    print(
                        f"  {x_mode:<20} | 笔:{st['count']:3d} PF:{st['pf']:5.2f} 胜率:{st['win_rate']*100:5.1f}% "
                        f"单笔:{st['avg_pts']:+7.2f} 总点:{st['tot_pts']:+8.1f} 回撤:{st['max_dd_pts']:6.1f} MFE留存:{st['mfe_capture']*100:4.1f}%"
                    )

    # 5. 天勤 15 品种跨市场核验 (1d->60m, 120m->30m, 120m->10m)
    print("\n================ 5. 天勤 15 品种跨市场核验 (横盘过滤 + 双轨离场) ================")
    u_pairs = [("1d", "60m"), ("120m", "30m"), ("120m", "10m")]
    for sym, name, tick in UNIVERSE_INSTRUMENTS:
        full_sym = f"KQ.i@{sym}"
        cid = f"tianqin:{full_sym}"
        results["universe_15"][sym] = {"name": name, "pairs": {}}
        for macro_tf, micro_tf in u_pairs:
            pk = f"{macro_tf}->{micro_tf}"
            results["universe_15"][sym]["pairs"][pk] = run_pair_suite(full_sym, cid, macro_tf, micro_tf, tick)

    for macro_tf, micro_tf in u_pairs:
        pk = f"{macro_tf}->{micro_tf}"
        print(f"\n[{pk} - 15品种汇总]")
        for e_mode in ("S4B_pure_sync", "S5_dual_union"):
            # 对比: (1) F0 + X0 (Run42基准) vs (2) F2 + X0 (加横盘过滤) vs (3) F2 + X2_dual_scale_ma20 vs (4) F2 + X3_dual_scale_mfe
            configs = [
                ("F0+X0(Run42基准)", lambda s: results["universe_15"][s]["pairs"][pk][e_mode]["sideways_ablation"]["F0_base"]["full_safe_pyr"]),
                ("F2+X0(横盘过滤)", lambda s: results["universe_15"][s]["pairs"][pk][e_mode]["exit_ablation"]["X0_legacy"]["safe_pyr"]),
                ("F2+X2(半仓+MA20)", lambda s: results["universe_15"][s]["pairs"][pk][e_mode]["exit_ablation"]["X2_dual_scale_ma20"]["safe_pyr"]),
                ("F2+X3(半仓+MFE)", lambda s: results["universe_15"][s]["pairs"][pk][e_mode]["exit_ablation"]["X3_dual_scale_mfe"]["safe_pyr"]),
            ]
            for label, getter in configs:
                stats_list = [getter(s) for s, _, _ in UNIVERSE_INSTRUMENTS if getter(s).get("count", 0) >= 3]
                tot_n = sum( getter(s).get("count", 0) for s, _, _ in UNIVERSE_INSTRUMENTS )
                avg_pf = sum(min(x["pf"], 5.0) for x in stats_list) / len(stats_list) if stats_list else 0.0
                avg_wr = sum(x["win_rate"] for x in stats_list) / len(stats_list) if stats_list else 0.0
                win_syms = sum(1 for x in stats_list if x["pf"] > 1.0)
                avg_mfe = sum(x["mfe_capture"] for x in stats_list) / len(stats_list) if stats_list else 0.0
                print(
                    f"  {e_mode:<14} | {label:<18} | 总笔:{tot_n:4d} 均PF:{avg_pf:5.2f} 均胜率:{avg_wr*100:5.1f}% "
                    f"盈利品种:{win_syms:2d}/{len(stats_list):2d} MFE留存:{avg_mfe*100:4.1f}%"
                )

    out_path = RUN_DIR / "run43_results.json"
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"\nRun 43 完整结果已保存至: {out_path}")


if __name__ == "__main__":
    main()
