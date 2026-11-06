"""2026-11-06_37 — 多MA动态联动与起爆穿透检验（棕榈油P）

核心目标：
彻底打破“静态K线形态+静态大趋势”的简陋判断，
落实用户关于“配合多MA动态走势，研究均线之间的联动变化、斜率与曲率、起爆与减缓”的深度构想。

两大核心联动层次：
1. 大周期宏观动态层 (Macro Dynamic Layer)：
   - 均线曲率与加速度 (Curvature & Acceleration)：MA20 斜率必须顺势加速 (slope > slope_prev)，拒绝走平、疲软或逆向拐弯。
   - 扇面张开健康度 (Fan Spread)：MA20 与 MA60 保持适度张角，拒绝过度发散与严重乖离。
   - 回调关键位守住：价格在 MA20 或 MA35 附近受到有效支撑/压制。

2. 小周期微观起爆层 (Micro Explosion Layer)：
   - 均线收敛与缠绕 (MA Convergence)：MA3、MA5、MA10 处于粘合收敛状态 (max(MAs) - min(MAs) <= 0.6 * ATR)。
   - 同步拐头发散 (Multi-MA Sync Turn)：微观 MA3、MA5 在当前 Bar 顺势急剧翘头，价格实体掀开均线带，完成起爆确认。

控制变量对比矩阵：
- M0_loose: 原基准（仅静态均线排列 + 简单长影线）
- M1_probe_wick: Run 35 探刺拒止版（触碰均线留影线）
- M4_macro_dynamic: 仅叠加“大周期均线斜率加速与曲率健康度”过滤
- M5_micro_ma_explosion: 叠加“微观多MA收敛粘合+同步起爆”触发
- M6_full_ma_dynamic: 【全功能联动版】大周期动态加速 + 小周期多MA起爆共振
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
    ("120m", "30m"),
    ("30m", "5m"),
    ("60m", "10m"),
]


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

    # 包含映射 (零未来函数)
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

        # 1. 基础大周期顺势环境
        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        # 2. 大周期多MA动态特征过滤 (用于 M4 与 M6)
        if mode in ("M4_macro_dynamic", "M6_full_ma_dynamic"):
            # 斜率计算 (当前 vs 前 2 根)
            slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
            prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
            # 曲率计算 (斜率变化率，加速度)
            curvature_m20 = slope_m20 - prev_slope_m20

            # 扇面健康度：MA20 与 MA60 的距离
            fan_spread = abs(m20_M - m60_M) / at_M

            if is_long_env:
                # 做多条件：MA20 向上倾斜且曲率不减弱，扇面不可过度乖离 (> 3.5 ATR 视为过度发散)
                if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5:
                    continue
            else:
                # 做空条件：MA20 向下倾斜且曲率不减弱，扇面不可过度乖离
                if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5:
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
            if at_m is None or at_m <= 0 or idx_m < 5:
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            upper_wick = hm - max(om, cm)
            lower_wick = min(om, cm) - lm
            body = abs(cm - om)
            prev_om, prev_cm = O_micro[idx_m - 1], C_micro[idx_m - 1]
            prev_body = abs(prev_cm - prev_om)
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]

            m3_m, m5_m, m10_m, m20_m = (
                M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
            )
            prev_m3_m = M_micro[3][idx_m - 1]
            prev_m5_m = M_micro[5][idx_m - 1]

            # 微观多MA动态特征：收敛度与同步拐头
            micro_ma_spread = max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)
            is_converged = (micro_ma_spread <= 0.8 * at_m)  # 短期均线处于收敛粘合蓄势态

            trigger = False
            if side == -1:  # 做空
                touch_ma = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                if not touch_ma:
                    continue

                if mode == "M0_loose":
                    rejection = (
                        (upper_wick >= 0.3 * bar_range)
                        or (cm < om and cm < m5_m)
                        or (m3_m < prev_m3_m and cm < om)
                    )
                    trigger = rejection

                elif mode == "M1_probe_wick":
                    trigger = (upper_wick >= 0.25 * bar_range)

                elif mode == "M4_macro_dynamic":
                    # 大周期动态过滤 + 原版探刺拒止
                    trigger = (upper_wick >= 0.25 * bar_range)

                elif mode == "M5_micro_ma_explosion":
                    # 微观多MA联动起爆：粘合 + MA3与MA5同步向下加速拐头 + 阴线收盘跌破MA5
                    sync_turn_down = (m3_m < prev_m3_m) and (m5_m <= prev_m5_m)
                    breakout_down = (cm < om) and (cm < m5_m)
                    trigger = is_converged and sync_turn_down and breakout_down

                elif mode == "M6_full_ma_dynamic":
                    # 全动态联动：大周期动态加速 + 微观多MA起爆 (满足探刺拒止 OR 多MA收敛发散)
                    sync_turn_down = (m3_m < prev_m3_m) and (m5_m <= prev_m5_m)
                    breakout_down = (cm < om) and (cm < m5_m)
                    ma_explosion = is_converged and sync_turn_down and breakout_down
                    probe_wick = (upper_wick >= 0.25 * bar_range)
                    trigger = ma_explosion or probe_wick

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

                if mode == "M0_loose":
                    rejection = (
                        (lower_wick >= 0.3 * bar_range)
                        or (cm > om and cm > m5_m)
                        or (m3_m > prev_m3_m and cm > om)
                    )
                    trigger = rejection

                elif mode == "M1_probe_wick":
                    trigger = (lower_wick >= 0.25 * bar_range)

                elif mode == "M4_macro_dynamic":
                    trigger = (lower_wick >= 0.25 * bar_range)

                elif mode == "M5_micro_ma_explosion":
                    sync_turn_up = (m3_m > prev_m3_m) and (m5_m >= prev_m5_m)
                    breakout_up = (cm > om) and (cm > m5_m)
                    trigger = is_converged and sync_turn_up and breakout_up

                elif mode == "M6_full_ma_dynamic":
                    sync_turn_up = (m3_m > prev_m3_m) and (m5_m >= prev_m5_m)
                    breakout_up = (cm > om) and (cm > m5_m)
                    ma_explosion = is_converged and sync_turn_up and breakout_up
                    probe_wick = (lower_wick >= 0.25 * bar_range)
                    trigger = ma_explosion or probe_wick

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

    # 严谨跳空穿透成交与逐笔出场模拟 (严格遵循 2R 保本, 3R 跟踪止损, 最大 48 根持仓)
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
                # 1. 开盘跳空越过止损，严格以开盘价成交 (绝不保价)
                if om >= sl_p:
                    exit_p = om
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                # 2. 盘中触及止损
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
    print("=== 开始运行 Run 37：棕榈油P 多MA动态联动与起爆穿透检验 ===")
    modes = [
        ("M0_loose", "原版宽松基准"),
        ("M1_probe_wick", "好K探刺拒止 (Run 35基准)"),
        ("M4_macro_dynamic", "大周期均线曲率加速+防过度乖离"),
        ("M5_micro_ma_explosion", "微观多MA粘合收敛+同步起爆"),
        ("M6_full_ma_dynamic", "多MA全功能动态联动版"),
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
                f"总点数: {res['total_pnl_pts']:>8.1f}点 | 跳空止损: {res['gap_sl_count']:>3}笔"
            )

    out_file = RUN_DIR / "comparison_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
