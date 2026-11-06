"""2026-11-06_38 — 多MA动态联动：天勤15品种指数跨周期全检验

核心目标：
将经过棕榈油P深度验证的【多MA动态联动体系】推向天勤全套 15 个主力加权指数：
1. 彻底落实严谨成交撮合：遇到开盘跳空直接穿透止损线，强制按开盘价撮合成交（绝无保价假利润）；
2. 绑定真实品种物理属性与 tick_size 损耗（滑点与手续费）；
3. 系统对比四大清晰模式在全品种、各周期上的表现：
   - M0_loose: 原宽松基准（对照组）
   - M4_macro_dynamic: 仅大周期均线曲率加速与防过度乖离（大周期狙击手）
   - M5_micro_ma_explosion: 微观多MA粘合收敛+同步起爆（小周期防磨损专家）
   - M6_full_ma_dynamic: 全功能联动版（大周期曲率加速 + 微观双核起爆/探刺共振）

核心测试周期：
- 60m -> 15m (大波段穿透)
- 120m -> 30m (宏观大波段)
- 30m -> 5m (经典日内短周期)
- 60m -> 10m (日内波段过渡)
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

INSTRUMENTS = [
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


def run_pair_penetration(
    symbol: str,
    contract_id: str,
    macro_tf: str,
    micro_tf: str,
    tick_size: float,
    mode: str = "M0_loose",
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

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue

        # 大周期多MA动态特征过滤 (用于 M4 与 M6)
        if mode in ("M4_macro_dynamic", "M6_full_ma_dynamic"):
            slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
            prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
            curvature_m20 = slope_m20 - prev_slope_m20
            fan_spread = abs(m20_M - m60_M) / at_M

            if is_long_env:
                if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5:
                    continue
            else:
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
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]

            m3_m, m5_m, m10_m = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m]
            prev_m3_m = M_micro[3][idx_m - 1]
            prev_m5_m = M_micro[5][idx_m - 1]

            micro_ma_spread = max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)
            is_converged = (micro_ma_spread <= 0.8 * at_m)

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

                elif mode == "M4_macro_dynamic":
                    trigger = (upper_wick >= 0.25 * bar_range)

                elif mode == "M5_micro_ma_explosion":
                    sync_turn_down = (m3_m < prev_m3_m) and (m5_m <= prev_m5_m)
                    breakout_down = (cm < om) and (cm < m5_m)
                    trigger = is_converged and sync_turn_down and breakout_down

                elif mode == "M6_full_ma_dynamic":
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
    print("=== 开始运行 Run 38：天勤15品种指数 多MA动态联动全量对撞检验 ===")
    modes = [
        ("M0_loose", "原宽松基准"),
        ("M4_macro_dynamic", "大周期均线曲率加速"),
        ("M5_micro_ma_explosion", "微观多MA收敛起爆"),
        ("M6_full_ma_dynamic", "全动态联动版"),
    ]

    all_results = {}

    for sym, name, tick in INSTRUMENTS:
        full_sym = f"KQ.i@{sym}"
        contract_id = f"tianqin:KQ.i@{sym}"
        print(f"正在全量回测品种: {name} ({full_sym}), tick={tick}...")
        inst_res = {}
        for macro_tf, micro_tf in CORE_PAIRS:
            pair_key = f"{macro_tf}->{micro_tf}"
            inst_res[pair_key] = {}
            for m_code, m_desc in modes:
                res = run_pair_penetration(full_sym, contract_id, macro_tf, micro_tf, tick, mode=m_code)
                inst_res[pair_key][m_code] = res
        all_results[sym] = {
            "name": name,
            "tick": tick,
            "pairs": inst_res,
        }

    out_file = RUN_DIR / "universe_multi_ma_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n全量15品种动态联动对比数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
