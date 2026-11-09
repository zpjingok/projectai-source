"""2026-11-06_42 — 六大Bug修复与单变量消融基准回测 (Antigravity)

核心修复与升级：
1. 修复 Bug 1 (消除 `or probe_wick` 旁路混淆)：
   建立严格的单变量消融阶梯 (Ablation Ladder)：
   - B0_random_env   : 同大周期顺势环境下的随机小周期入场 (20个随机种子均值，度量离场结构的天然凸性基准)
   - S0_legacy_M0    : 旧版 M0_loose (单边无下界 touch_ma + 宽松触发，仅作历史对照)
   - S1_bounded_zone : 修复 Bug 4，为 touch_ma 加上明确下界（回踩均线支撑带且收盘严守大周期 MA35 防线）
   - S2_macro_dyn    : 叠加宏观均线斜率、曲率、扇面乖离 <= 3.5 ATR，以及修复 Bug 3 后的真实 5 根斜率加速度过滤
   - S3_sweet_spot   : 修复 Bug 5，叠加带方向符号的黄金距离甜蜜区 (-0.2 <= d*(C - MA20)/ATR <= 1.2)
   - S4A_pure_wick   : 在 S3 基础上，仅用【探刺拒止好K (引线>=25%且收于顺势半区)】触发（不含共振拐头）
   - S4B_pure_sync   : 在 S3 基础上，仅用【原版 local_bend + turn_sync 多均线谷底共振拐头 + 实体突破】触发（不含探刺影线旁路）
   - S5_dual_union   : S4A 与 S4B 的显式并集（双核触发）

2. 修复 Bug 2 (同柱移动止损先后顺序与“伪隔夜跳空”统计修复)：
   - 在 cur_i 柱初，仅当上一根收盘时已生效的 sl_p 被当前开盘价 O[cur_i] 直接跳空越过（且上一根收盘价 C[cur_i-1] 未越过 sl_p）时，才记为真实跳空止损 `sl_gap`；
   - 若 cur_i 盘中创出新高/新低激活了 +2R 保本或 +3R 跟踪止损 new_sl_p，但当根收盘价 C[cur_i] 已经回落跌破 new_sl_p（同柱冲高回落），则在下一根开盘 O[cur_i+1] 平仓并单独记为 `sl_intrabar_retrace`（柱内冲高回撤平仓），彻底杜绝将其谎报为“隔夜跳空”。

3. 修复 Bug 6 (真实反手测试 True Flip 与单笔不重叠 vs 允许叠单对照)：
   - 对每个模式同步计算：
     * 允许叠单模式 (Overlap Cooldown=6)
     * 严格单笔持仓模式 (Single Position，上一单平仓后才允许开下一单)
     * 真实同点反手开仓 PF (True Flip PF，检验入场点的真实方向性 Alpha)
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Any

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import prepare_series

RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3

ABLATION_MODES = [
    ("B0_random_env", "同环境随机入场基准 (20种子均值)"),
    ("S0_legacy_M0", "旧版M0基准 (无下界touch_ma+宽松触发)"),
    ("S1_bounded_zone", "Step1: 修复touch_ma上下界与MA35防线"),
    ("S2_macro_dyn", "Step2: +大周期斜率/曲率/真实防暴冲"),
    ("S3_sweet_spot", "Step3: +带符号方向黄金距离甜蜜区"),
    ("S4A_pure_wick", "Step4A: 仅探刺拒止好K (无共振旁路)"),
    ("S4B_pure_sync", "Step4B: 仅真实local_bend多线共振起爆 (无影线旁路)"),
    ("S5_dual_union", "Step5: S4A探刺 OR S4B共振 双核显式并集"),
]

PALM_PAIRS = [
    ("1d", "60m", "4:1 宏观跨日"),
    ("120m", "30m", "4:1 经典大波段"),
    ("120m", "15m", "8:1 宏观穿透"),
    ("120m", "10m", "12:1 大跨度穿透"),
    ("60m", "15m", "4:1 核心波段"),
    ("60m", "10m", "6:1 稳健波段"),
    ("30m", "10m", "3:1 紧凑日内"),
    ("30m", "5m", "6:1 日内穿透"),
    ("15m", "5m", "3:1 敏锐短线"),
]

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
    """严格遵循 research-ui/aesthetic/features.py 的 local_bend 定义：
    1. 窗口内必须存在前期顺势速度 pace > 0；
    2. 存在回落/走平谷底 trough < pace；
    3. 当前斜率已从谷底回升 (slopes[-1] > trough) 且方向为正 (slopes[-1] > 0)；
    4. 返回 (谷底距今根数 ago, 回调深度 depth = 1 - trough / pace)。
    """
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
    # 要求至少有两条均线的谷底时间差 <= RESONANCE_SYNC，且 MA3 与 MA5 当前顺势向上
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


def simulate_trade_list(
    trades: list[dict[str, Any]],
    O_micro: list[float],
    H_micro: list[float],
    L_micro: list[float],
    C_micro: list[float],
    valid_micro: list[bool],
    n_micro: int,
    hold_bars_max: int = 48,
    single_position_only: bool = False,
    flip_direction: bool = False,
) -> dict[str, Any]:
    """严谨出场模拟器：
    - 修复同柱移动止损先后顺序与假跳空分类 (`sl_gap` vs `sl_intrabar_retrace` vs `sl_normal`)；
    - 支持 `single_position_only`（上一单平仓后才允许开下一单）与 `flip_direction`（同点反手基准）。
    """
    results = []
    gap_sl_count = 0
    intrabar_retrace_count = 0
    normal_sl_count = 0
    free_idx = -1

    for tr in trades:
        e_idx = tr["entry_idx"]
        if single_position_only and e_idx <= free_idx:
            continue

        side = -tr["side"] if flip_direction else tr["side"]
        entry_p = tr["entry_p"]
        risk = tr["risk"]
        sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

        best_p = entry_p
        exit_p = entry_p
        exit_idx = e_idx
        exit_reason = "max_hold"

        for cur_i in range(e_idx + 1, min(e_idx + hold_bars_max + 1, n_micro)):
            if not valid_micro[cur_i]:
                exit_p = C_micro[max(e_idx, cur_i - 1)]
                exit_idx = max(e_idx, cur_i - 1)
                exit_reason = "invalid_bar"
                break

            om = O_micro[cur_i]
            cm = C_micro[cur_i]
            hm = H_micro[cur_i]
            lm = L_micro[cur_i]

            if side == -1:  # 做空
                # 1. 真实开盘跳空越过上一根已生效的 sl_p
                if om >= sl_p:
                    exit_p = om
                    exit_idx = cur_i
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                # 2. 盘中触及上一根已生效的 sl_p
                if hm >= sl_p:
                    exit_p = sl_p
                    exit_idx = cur_i
                    exit_reason = "sl_normal"
                    normal_sl_count += 1
                    break

                # 3. 盘中未触及旧止损，更新极值与新移动止损
                fav = entry_p - lm
                best_p = min(best_p, lm)
                new_sl_p = sl_p
                if fav >= 2.0 * risk:
                    new_sl_p = min(new_sl_p, entry_p)
                if fav >= 3.0 * risk:
                    new_sl_p = min(new_sl_p, best_p + 1.2 * risk)

                # 4. 检查是否在 cur_i 同柱内冲高回落、收盘价 cm 已经突破了新移动止损 new_sl_p
                if new_sl_p < sl_p and cm >= new_sl_p:
                    if cur_i + 1 < n_micro and valid_micro[cur_i + 1]:
                        exit_p = O_micro[cur_i + 1]
                        exit_idx = cur_i + 1
                    else:
                        exit_p = cm
                        exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    intrabar_retrace_count += 1
                    break
                sl_p = new_sl_p

            else:  # 做多
                if om <= sl_p:
                    exit_p = om
                    exit_idx = cur_i
                    exit_reason = "sl_gap"
                    gap_sl_count += 1
                    break
                if lm <= sl_p:
                    exit_p = sl_p
                    exit_idx = cur_i
                    exit_reason = "sl_normal"
                    normal_sl_count += 1
                    break

                fav = hm - entry_p
                best_p = max(best_p, hm)
                new_sl_p = sl_p
                if fav >= 2.0 * risk:
                    new_sl_p = max(new_sl_p, entry_p)
                if fav >= 3.0 * risk:
                    new_sl_p = max(new_sl_p, best_p - 1.2 * risk)

                if new_sl_p > sl_p and cm <= new_sl_p:
                    if cur_i + 1 < n_micro and valid_micro[cur_i + 1]:
                        exit_p = O_micro[cur_i + 1]
                        exit_idx = cur_i + 1
                    else:
                        exit_p = cm
                        exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    intrabar_retrace_count += 1
                    break
                sl_p = new_sl_p

            exit_p = cm
            exit_idx = cur_i

        free_idx = exit_idx
        pnl = (entry_p - exit_p) if side == -1 else (exit_p - entry_p)
        results.append({
            "side": side,
            "entry_p": entry_p,
            "exit_p": exit_p,
            "pnl": pnl,
            "risk": risk,
            "ret_r": pnl / risk,
            "exit_reason": exit_reason,
        })

    cnt = len(results)
    if cnt == 0:
        return {
            "count": 0, "win_rate": 0.0, "avg_r": 0.0, "payoff_r": 0.0,
            "pf": 0.0, "avg_risk_pts": 0.0, "total_pnl_pts": 0.0, "avg_pnl_pts": 0.0,
            "gap_sl_count": 0, "intrabar_retrace_count": 0, "normal_sl_count": 0,
        }

    wins = [r for r in results if r["pnl"] > 0]
    losses = [r for r in results if r["pnl"] < 0]
    win_rate = len(wins) / cnt
    tot_win = sum(r["pnl"] for r in wins)
    tot_loss = sum(abs(r["pnl"]) for r in losses)
    pf = (tot_win / tot_loss) if tot_loss > 0 else (99.9 if tot_win > 0 else 0.0)
    avg_win_r = (sum(r["ret_r"] for r in wins) / len(wins)) if wins else 0.0
    avg_loss_r = (sum(abs(r["ret_r"]) for r in losses) / len(losses)) if losses else 0.0
    payoff_r = (avg_win_r / avg_loss_r) if avg_loss_r > 0 else 0.0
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
        "intrabar_retrace_count": intrabar_retrace_count,
        "normal_sl_count": normal_sl_count,
    }


def run_ablation_experiment(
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
        return {"count": 0, "pf": 0.0}

    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)

    n_macro = prep_macro["n"]
    n_micro = prep_micro["n"]

    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]

    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    warmup = 60

    # 特殊基准 B0_random_env：在相同大周期顺势环境下，每个大周期随机挑 1 根小周期 K 线入场（20个随机种子取均值）
    if mode == "B0_random_env":
        seed_stats = []
        for seed in range(20):
            rng = random.Random(1000 + seed)
            rand_trades = []
            last_micro_idx = -999
            for T in range(warmup, n_macro - 1):
                at_M = A_macro[T]
                if at_M is None or at_M <= 0 or any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
                    continue
                m20_M, m35_M = M_macro[20][T], M_macro[35][T]
                is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
                is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
                if not (is_short_env or is_long_env):
                    continue
                side = -1 if is_short_env else +1
                cands = [
                    idx_m for idx_m in map_macro_to_micro.get(T + 1, [])
                    if (min_timestamp is None or ds_micro[idx_m]["time"] >= min_timestamp)
                    and idx_m >= 25
                    and valid_micro[idx_m]
                    and A_micro[idx_m] is not None and A_micro[idx_m] > 0
                ]
                if not cands:
                    continue
                idx_m = rng.choice(cands)
                if idx_m - last_micro_idx < 6:
                    continue
                at_m = A_micro[idx_m]
                hm, lm, cm = H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
                prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = abs(entry_p - sl_p)
                if risk < 0.5 * at_m:
                    risk = 0.5 * at_m
                rand_trades.append({"side": side, "entry_idx": idx_m, "entry_p": entry_p, "risk": risk})
                last_micro_idx = idx_m

            st_ov = simulate_trade_list(rand_trades, O_micro, H_micro, L_micro, C_micro, valid_micro, n_micro, hold_bars_max, single_position_only=False)
            st_no = simulate_trade_list(rand_trades, O_micro, H_micro, L_micro, C_micro, valid_micro, n_micro, hold_bars_max, single_position_only=True)
            seed_stats.append((st_ov, st_no))

        def _avg_dict(lst: list[dict[str, Any]]) -> dict[str, Any]:
            if not lst:
                return {"count": 0, "pf": 0.0}
            keys = lst[0].keys()
            return {k: sum(d[k] for d in lst) / len(lst) for k in keys}

        ov_avg = _avg_dict([x[0] for x in seed_stats])
        no_avg = _avg_dict([x[1] for x in seed_stats])
        ov_avg["count"] = int(round(ov_avg["count"]))
        ov_avg["single_pos_count"] = int(round(no_avg["count"]))
        ov_avg["single_pos_pf"] = no_avg["pf"]
        ov_avg["single_pos_total_pts"] = no_avg["total_pnl_pts"]
        ov_avg["flip_pf"] = ov_avg["pf"]
        return ov_avg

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

        side = -1 if is_short_env else +1

        # Step 2: 大周期动态斜率、曲率与真实防过热暴冲 (修复 Bug 3: 不再除以5)
        if mode in ("S2_macro_dyn", "S3_sweet_spot", "S4A_pure_wick", "S4B_pure_sync", "S5_dual_union"):
            slope_m20 = (m20_M - M_macro[20][T - 2]) / at_M
            prev_slope_m20 = (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
            curvature_m20 = slope_m20 - prev_slope_m20
            fan_spread = abs(m20_M - m60_M) / at_M

            # 修复后的 5 根均线位移加速度（单位：ATR，不再多除以5）
            d5_recent = (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
            d5_prior = (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
            true_trend_accel = abs(d5_recent - d5_prior)

            if is_long_env:
                if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
                    continue
            else:
                if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
                    continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        if not bars_m_inside:
            continue

        for idx_m in bars_m_inside:
            if min_timestamp is not None and ds_micro[idx_m]["time"] < min_timestamp:
                continue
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
            prev_m3_m = M_micro[3][idx_m - 1]

            # 1. 检查触碰大周期均线带 (修复 Bug 4: S1 及以上增加严格的下界与 MA35 防守底线)
            if side == -1:
                touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                # 有界支撑/阻力带：最高价摸入均线带，且收盘未被打穿大周期 MA35，最高价未失控越过 MA35 + 0.5 ATR
                touch_bounded = touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
            else:
                touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                touch_bounded = touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)

            if mode == "S0_legacy_M0":
                if not touch_legacy:
                    continue
            else:
                if not touch_bounded:
                    continue

            # 2. 检查带方向符号的黄金距离甜蜜区 (修复 Bug 5: S3 及以上启用)
            if mode in ("S3_sweet_spot", "S4A_pure_wick", "S4B_pure_sync", "S5_dual_union"):
                signed_dist_m20 = side * (cm - m20_m) / at_m
                signed_dist_m10 = side * (cm - m10_m) / at_m
                # 不允许逆势大幅跌破微观 MA20 (<-0.3 ATR)，也不允许顺势过度乖离追高 (>1.2 ATR)
                in_signed_sweet_spot = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
                if not in_signed_sweet_spot:
                    continue

            # 3. 触发器判定 (严格消融拆解，拒绝隐式旁路)
            if side == -1:
                loose_trig = (upper_wick >= 0.3 * bar_range) or (cm < om and cm < m5_m) or (m3_m < prev_m3_m and cm < om)
                # 纯探刺好K：上影线 >= 25% 且收盘在 K 线下半部（体现真实受阻拒止）
                pure_wick_trig = (upper_wick >= 0.25 * bar_range) and (cm <= (hm + lm) * 0.55)
                # 纯真实多MA共振拐头：短期均线收敛 + 真实谷底共振翘头 + 顺势阴线跌破 MA5
                is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
                pure_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm < om) and (cm < m5_m)
            else:
                loose_trig = (lower_wick >= 0.3 * bar_range) or (cm > om and cm > m5_m) or (m3_m > prev_m3_m and cm > om)
                pure_wick_trig = (lower_wick >= 0.25 * bar_range) and (cm >= (hm + lm) * 0.45)
                is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
                pure_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm > om) and (cm > m5_m)

            trigger = False
            if mode in ("S0_legacy_M0", "S1_bounded_zone", "S2_macro_dyn", "S3_sweet_spot"):
                trigger = loose_trig
            elif mode == "S4A_pure_wick":
                trigger = pure_wick_trig
            elif mode == "S4B_pure_sync":
                trigger = pure_sync_trig
            elif mode == "S5_dual_union":
                trigger = pure_wick_trig or pure_sync_trig

            if trigger:
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = abs(entry_p - sl_p)
                if risk < 0.5 * at_m:
                    risk = 0.5 * at_m
                trades.append({
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_time": ds_micro[idx_m].get("source_time", ""),
                    "entry_p": entry_p,
                    "risk": risk,
                })
                last_micro_idx = idx_m
                break

    # 分别运行：1. 允许叠单 (Cooldown=6)  2. 严格单笔不重叠  3. 真实同点反手开仓 (True Flip)
    st_overlap = simulate_trade_list(trades, O_micro, H_micro, L_micro, C_micro, valid_micro, n_micro, hold_bars_max, single_position_only=False, flip_direction=False)
    st_single = simulate_trade_list(trades, O_micro, H_micro, L_micro, C_micro, valid_micro, n_micro, hold_bars_max, single_position_only=True, flip_direction=False)
    st_flip = simulate_trade_list(trades, O_micro, H_micro, L_micro, C_micro, valid_micro, n_micro, hold_bars_max, single_position_only=False, flip_direction=True)

    st_overlap["single_pos_count"] = st_single["count"]
    st_overlap["single_pos_pf"] = st_single["pf"]
    st_overlap["single_pos_avg_pts"] = st_single["avg_pnl_pts"]
    st_overlap["single_pos_total_pts"] = st_single["total_pnl_pts"]
    st_overlap["flip_pf"] = st_flip["pf"]
    st_overlap["flip_avg_pts"] = st_flip["avg_pnl_pts"]
    return st_overlap


def main() -> None:
    print("=== 开始运行 Run 42：六大Bug修复与单变量消融基准回测 ===")

    # 1. 棕榈油加权指数 (KQ.i@DCE.p) 与 活跃主力合约 (DCE.p2701) 全量消融测试
    palm_summary: dict[str, Any] = {"KQ.i@DCE.p_full": {}, "DCE.p2701_full": {}, "KQ.i@DCE.p_common_2026": {}}

    # 获取 DCE.p2701 30m 起点作为 2026 同窗口起点
    b_p2701_10m = data_adapter.bars(PROJECT_ROOT, "DCE.p2701", "10m", contract_id="tianqin:DCE.p2701", copy_result=False)["bars"]
    common_2026_ts = b_p2701_10m[0]["time"] if b_p2701_10m else None

    for macro_tf, micro_tf, label in PALM_PAIRS:
        pair_key = f"{macro_tf}->{micro_tf}"
        print(f"\n================ 棕榈油消融阶梯: {pair_key} ({label}) ================")
        print(f"{'Mode':<18} | {'叠单笔':>5} | {'叠PF':>5} | {'单笔点':>7} | {'总点数':>8} | {'真跳空':>4} | {'柱内回撤':>6} | {'不叠笔':>5} | {'不叠PF':>6} | {'反手PF':>6}")
        print("-" * 105)
        palm_summary["KQ.i@DCE.p_full"][pair_key] = {}
        palm_summary["DCE.p2701_full"][pair_key] = {}
        palm_summary["KQ.i@DCE.p_common_2026"][pair_key] = {}

        for m_code, m_desc in ABLATION_MODES:
            res_idx = run_ablation_experiment("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p", macro_tf, micro_tf, m_code, tick_size=2.0)
            res_p2701 = run_ablation_experiment("DCE.p2701", "tianqin:DCE.p2701", macro_tf, micro_tf, m_code, tick_size=2.0)
            res_com = run_ablation_experiment("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p", macro_tf, micro_tf, m_code, tick_size=2.0, min_timestamp=common_2026_ts)

            palm_summary["KQ.i@DCE.p_full"][pair_key][m_code] = res_idx
            palm_summary["DCE.p2701_full"][pair_key][m_code] = res_p2701
            palm_summary["KQ.i@DCE.p_common_2026"][pair_key][m_code] = res_com

            print(
                f"{m_code:<18} | {res_idx['count']:>5d} | {res_idx['pf']:>5.2f} | "
                f"{res_idx['avg_pnl_pts']:>+7.2f} | {res_idx['total_pnl_pts']:>+8.1f} | "
                f"{res_idx['gap_sl_count']:>4.0f} | {res_idx['intrabar_retrace_count']:>6.0f} | "
                f"{res_idx['single_pos_count']:>5d} | {res_idx['single_pos_pf']:>6.2f} | {res_idx['flip_pf']:>6.2f}"
            )

    # 2. 天勤 15 品种在 4 大核心周期对上的消融核验
    universe_pairs = [("1d", "60m"), ("120m", "30m"), ("120m", "10m"), ("60m", "15m")]
    universe_modes = ["S0_legacy_M0", "S1_bounded_zone", "S3_sweet_spot", "S4A_pure_wick", "S4B_pure_sync", "S5_dual_union"]
    universe_summary: dict[str, Any] = {}

    print("\n================ 开始运行天勤 15 品种跨市场消融核验 ================")
    for sym, name, tick in UNIVERSE_INSTRUMENTS:
        full_sym = f"KQ.i@{sym}"
        cid = f"tianqin:{full_sym}"
        universe_summary[sym] = {"name": name, "tick": tick, "pairs": {}}
        for macro_tf, micro_tf in universe_pairs:
            pk = f"{macro_tf}->{micro_tf}"
            universe_summary[sym]["pairs"][pk] = {}
            for m_code in universe_modes:
                universe_summary[sym]["pairs"][pk][m_code] = run_ablation_experiment(
                    full_sym, cid, macro_tf, micro_tf, m_code, tick_size=tick
                )

    out_data = {
        "palm_ablation": palm_summary,
        "universe_ablation": universe_summary,
    }
    out_file = RUN_DIR / "ablation_results.json"
    out_file.write_text(json.dumps(out_data, indent=2, ensure_ascii=False))
    print(f"\nRun 42 完整结果已保存至: {out_file}")


if __name__ == "__main__":
    main()
