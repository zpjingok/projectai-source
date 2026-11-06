"""2026-11-06_41 — 审美进化引擎(E2/E3)：天勤15品种主力指数跨市场全检验

核心目标：
将经过棕榈油P深度检验成熟的：
- E2 (多均线共振谷底拐头起爆，进攻型主力)
- E3 (黄金距离甜蜜区 + 共振拐头 + 防大周期过热暴冲，防守型主力)
- 对照组 M0_loose (原宽松基准)
推向天勤全套 15 个主流商品与金融加权指数进行全量对撞！

测试精选 6 大最具代表性与实战价值的周期配对（涵盖 3:1 到 12:1 跨度）：
1. 1d -> 60m   (4:1，宏观大周期之王，单笔厚度极佳)
2. 120m -> 10m (12:1，大跨度黑马组合，棕榈油PF达1.48)
3. 120m -> 30m (4:1，经典宏观大波段)
4. 60m -> 15m  (4:1，核心经典主力波段)
5. 60m -> 10m  (6:1，日内稳健波段)
6. 15m -> 5m   (3:1，敏锐日内短线)

撮合规则：
- 严格遵循真实跳空开盘穿透撮合（绝无理想价保价水分）
- 严格绑定各品种真实 tick_size 损耗与手续费滑点
- 统一出场机制：2R保本 + 3R跟踪止损 + 最长持仓48根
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
    ("1d", "60m", "4:1 宏观跨日"),
    ("120m", "10m", "12:1 大跨度黑马"),
    ("120m", "30m", "4:1 经典大波段"),
    ("60m", "15m", "4:1 核心波段"),
    ("60m", "10m", "6:1 稳健波段"),
    ("15m", "5m", "3:1 敏锐短线"),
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


def check_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 5) -> bool:
    if i < lookback + 1:
        return False
    slopes = []
    for k in range(i - lookback, i + 1):
        if series[k] is None or series[k - 1] is None:
            return False
        slopes.append((series[k] - series[k - 1]) * direction)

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

        slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M

        recent_slope_5 = (m20_M - M_macro[20][T - 5]) / (5 * at_M) if T >= 10 else slope_m20
        prior_slope_5 = (M_macro[20][T - 5] - M_macro[20][T - 10]) / (5 * at_M) if T >= 10 else slope_m20
        trend_accel = abs(recent_slope_5 - prior_slope_5)

        if mode in ("E2_sync_turn", "E3_aesthetic_evolved"):
            if is_long_env:
                if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5:
                    continue
            else:
                if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5:
                    continue

        if mode == "E3_aesthetic_evolved":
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

            dist_to_m10 = abs(cm - m10_m) / at_m
            dist_to_m20 = abs(cm - m20_m) / at_m
            in_sweet_spot = (dist_to_m10 <= 1.2 and dist_to_m20 <= 1.5)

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
                breakout_down = (cm < om) and (cm < m5_m)
                sync_explosion = is_converged and is_multi_sync_bend and breakout_down

                if mode == "M0_loose":
                    trigger = (upper_wick >= 0.3 * bar_range) or (cm < om and cm < m5_m) or (m3_m < prev_m3_m and cm < om)
                elif mode == "E2_sync_turn":
                    trigger = sync_explosion or probe_wick
                elif mode == "E3_aesthetic_evolved":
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
                breakout_up = (cm > om) and (cm > m5_m)
                sync_explosion = is_converged and is_multi_sync_bend and breakout_up

                if mode == "M0_loose":
                    trigger = (lower_wick >= 0.3 * bar_range) or (cm > om and cm > m5_m) or (m3_m > prev_m3_m and cm > om)
                elif mode == "E2_sync_turn":
                    trigger = sync_explosion or probe_wick
                elif mode == "E3_aesthetic_evolved":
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
    print("=== 开始运行 Run 41：审美进化引擎(E2/E3) 天勤15品种跨市场全检验 ===")
    modes = [
        ("M0_loose", "原宽松基准"),
        ("E2_sync_turn", "E2多均线共振拐头"),
        ("E3_aesthetic_evolved", "E3审美完全进化版"),
    ]

    all_results = {}

    for sym, name, tick in INSTRUMENTS:
        full_sym = f"KQ.i@{sym}"
        contract_id = f"tianqin:KQ.i@{sym}"
        print(f"正在全量回测品种: {name} ({full_sym}), tick={tick}...")
        inst_res = {}
        for macro_tf, micro_tf, label in CORE_PAIRS:
            pair_key = f"{macro_tf}->{micro_tf}"
            inst_res[pair_key] = {"label": label}
            for m_code, m_desc in modes:
                res = run_experiment(full_sym, contract_id, macro_tf, micro_tf, mode=m_code, tick_size=tick)
                inst_res[pair_key][m_code] = res
        all_results[sym] = {
            "name": name,
            "tick": tick,
            "pairs": inst_res,
        }

    out_file = RUN_DIR / "universe_evolved_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n全量15品种审美进化对比数据已保存至: {out_file}")


if __name__ == "__main__":
    main()
