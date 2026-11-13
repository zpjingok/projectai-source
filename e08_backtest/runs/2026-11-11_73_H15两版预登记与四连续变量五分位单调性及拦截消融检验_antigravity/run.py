#!/usr/bin/env python3
"""Run 73: H-15 两版预登记（Version 1 原式 5 子版 + Version 2 四个连续变量）
五分位单调性、逐笔配对簇检验、TC×Room_R 交叉表、H-06/H-08 查重及剔除 SA/lc/IM 未见品种检验。

严格遵循 knowledge/H15_review_2026-11-11.md（第 1~9 节）与用户指令：
1. 治理：先登记 RUN_REGISTRY（Run 73）；钉死数据截点 DATA_CUTOFF = "2026-11-10T15:00:00+08:00"
   （正反例卡片复核单独加载至 2026-11-11T15:00:00+08:00 以覆盖 11-11 09:30 IM 10m 反例）；
   调用冻结核心 e08_backtest.core_v1 (core_v1.0.0)；同时报告扣 1 tick 与扣 2 tick（及 Gross）。
2. 零自由度均线配对：
   - 三档齿轮（P-G120、Single:10m）：G1 -> (MA5, MA10)，G2 -> (MA10, MA20)，G3 -> (MA20, MA35)。
   - Run 48（D3_Minimal_Combo）：按入场前 4 根回踩窗口 [t-3, t] 在小周期上实际触碰的最深支撑线归档：
     触碰 MA35 (0.2 ATR 容差) -> (MA20, MA35)；触碰 MA20 (0.2 ATR 容差) -> (MA10, MA20)；其余 -> (MA5, MA10)。
3. 版本 1（antigravity 原式，共 5 个子版本 = 4 条单测 + 4 条合用）：
   - V1_1: 载体单根斜率 s_car(t) >= 0.10 ATR/根
   - V1_2: 回踩窗口 [t-5, t-1] 快线最低斜率 s_fast(k*) >= -0.06 ATR/根 且触底后二阶导 > 0
           (s_fast(k*+1) - s_fast(k*) > 0 且 s_fast(t) - s_fast(t-1) > 0)
   - V1_3: 快慢线间距 sp(t) = side*(MA_fast[t] - MA_carrier[t])/ATR[t] >= 0.50 ATR
   - V1_4: 拦截入场 K 实体 |C[t]-O[t]|/ATR[t] >= 1.8 且逆向影线比 < 0.08
   - V1_5: 四条合用（V1_1 & V1_2 & V1_3 & V1_4）
4. 版本 2（Claude 四个连续变量，一次只改一个变量）：
   - a. TC (拐头集中度) = side*dC_t / sum_{j=t-4..t} max(0, side*dC_j)
   - b. Room_R (阻力空间) = 头顶最近一条逆向倾斜大均线 (MA120/168/300/600) 到入场价距离 / 止损距离(1R)；
        无头顶逆向大均线单独记为 "unrestricted"（不受限）组。同时计算 Room_ATR = 距离 / ATR_t。
   - c. Stiffness (载体刚度) = side*(MA_carrier[t] - MA_carrier[t-5]) / ATR[t]
   - d. Buffer_Change (缓冲变化) = sp(t) - sp(t-5)
5. 8 步检验流程：
   - Step 1: 在 Run 48 全部入场、P-G120 全部入场（Single:10m 作参考）上算版本 2 四个变量五分位表，
     同一笔分别按 ATR 单位和按 R 单位报告。
   - Step 2 & 3: 单调性门禁（单调且最差一组明显差才往下，不单调即停，门槛事先定死为最差的五分之一 20%）。
   - Step 4: 逐笔配对簇检验（簇 = 品种×周，z >= 2.0），单独报误杀 >=3R 赢家笔数与少赚 R，组合层同等回撤下净 R 对比。
   - Step 5: TC × Room_R 二维交叉表。
   - Step 6: 与 H-06 (E-H06)、H-08 (E-H08) 标签重合度与特征相关性。
   - Step 7: 未见品种去掉 SA、lc、IM（设计样本与反例品种）。
   - Step 8: 完整登记版本数（版本 1 共 5 个×2 主池、版本 2 共 4 个变量×2 主池）与锚定截断/负向变异零前视自检。
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import e08_backtest.core_v1 as core

OUT_DIR = Path(__file__).resolve().parent
DATA_CUTOFF = "2026-11-10T15:00:00+08:00"
CARD_CUTOFF = "2026-11-11T15:00:00+08:00"

DESIGN_SYMBOLS = {"CZCE.SA", "GFEX.lc", "CFFEX.IM"}
RUN46_SEEN = set(core.RUN46_SEEN_SYMBOLS)
CLEAN_UNSEEN_8 = {code for code, _, _ in core.UNIVERSE_INSTRUMENTS} - RUN46_SEEN - DESIGN_SYMBOLS
ALL_12_EX_DESIGN = {code for code, _, _ in core.UNIVERSE_INSTRUMENTS} - DESIGN_SYMBOLS


# ==============================================================================
# 1. 单图三档齿轮信号生成器与因果 X-CH3 离场模拟（与 Run 64/66/69 完全一致）
# ==============================================================================
def _check_gear_turn_sync(
    M: dict[int, list[float | None]],
    idx: int,
    side: int,
    pb_periods: tuple[int, ...],
    min_depth: float = 0.25,
) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_periods:
        b = core.true_local_bend(M[p], idx, side, lookback=6)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for i_a in range(len(agos)):
        synced = sum(1 for i_b in range(len(agos)) if abs(agos[i_a] - agos[i_b]) <= 3)
        if synced >= 2:
            m3_now, m3_prev = M[3][idx], M[3][idx - 1]
            m5_now, m5_prev = M[5][idx], M[5][idx - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def _compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
    M = prep["M"]
    A = prep["A"]
    at = A[idx]
    if at is None or at <= 0 or idx < 40:
        return "inside_river_tangle"
    m20, m35 = M[20][idx], M[35][idx]
    m120, m168, m300 = M[120][idx], M[168][idx], M[300][idx]
    if m20 is None or m35 is None or m120 is None or m168 is None or m300 is None:
        return "inside_river_tangle"
    s120 = side * (m120 - M[120][idx - 3]) / at if (idx >= 3 and M[120][idx - 3] is not None) else 0.0
    pro_order = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con_order = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above_river = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below_river = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def _eval_single_chart_gear(prep: dict[str, Any], idx: int, side: int, gear: int) -> tuple[bool, dict[str, Any]]:
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if idx < 42 or idx >= prep["n"] or not prep["valid"][idx]:
        return False, {"reason": "idx<42"}
    at = A[idx]
    if at is None or at <= 0:
        return False, {"reason": "no_atr"}

    if gear == 1:
        pb_ps = (3, 5, 10)
        pb_core = (3, 5)
        ctx_ps = (10, 20, 35)
    elif gear == 2:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10)
        ctx_ps = (20, 35, 60)
    else:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10, 20)
        ctx_ps = (35, 60, 120)

    c0, c1, c2 = ctx_ps[0], ctx_ps[1], ctx_ps[2]
    for p in (3, 5, 10, 20, 35):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False, {"reason": f"no_ma_{p}"}

    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False, {"reason": "no_carrier_ma"}
    m_c2 = M[c2][idx] if (M[c2][idx] is not None and M[c2][idx - 5] is not None) else None

    slp3_c0 = side * (m_c0 - M[c0][idx - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][idx - 5]) / at
    d_c0_c1_now = side * (m_c0 - m_c1) / at
    d_c0_c1_prev3 = side * (M[c0][idx - 3] - M[c1][idx - 3]) / at

    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_c0_c1_now <= 0.12):
        d_20_35 = side * (M[20][idx] - M[35][idx]) / at
        slp3_35 = side * (M[35][idx] - M[35][idx - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_c0_c1_now = d_20_35
            d_c0_c1_prev3 = d_20_35
            slp5_c1 = slp3_35

    if d_c0_c1_now <= 0.12:
        return False, {"reason": "C1_order_c0_c1"}

    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True

    if not c2_aligned and not (slp3_c0 >= 0.45 and slp5_c1 >= 0.25):
        return False, {"reason": "C1_c2_nor_steep"}

    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False, {"reason": "C1_slope"}

    if d_c0_c1_now < d_c0_c1_prev3 - 0.05:
        return False, {"reason": "C1_contracting"}

    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False, {"reason": "C1_chop"}

    rv_state = _compute_single_chart_river_state(prep, idx, side)
    if rv_state == "counter_river_headwind":
        return False, {"reason": "C1_counter_river"}

    om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
    open_dist_c0 = side * (om - m_c0) / at
    close_dist_c0 = side * (cm - m_c0) / at
    ext_adv = lm if side > 0 else hm

    touch_ok = any(
        side * ((L[k] if side > 0 else H[k]) - M[c0][k]) <= 1.40 * at
        for k in range(max(0, idx - 3), idx + 1)
    )
    floor_ok = (side * (cm - M[floor_ma_p][idx]) >= 0.0) and (side * (ext_adv - M[floor_ma_p][idx]) >= -0.35 * at)
    dist_ok = (-0.35 <= open_dist_c0 <= 1.65) and (0.05 <= close_dist_c0 <= 3.00)
    if not (touch_ok and floor_ok and dist_ok):
        return False, {"reason": "C2_dist_touch"}

    pb_vals = [M[p][idx] for p in pb_core]
    pb_spread = (max(pb_vals) - min(pb_vals)) / at
    slp1_m3 = side * (M[3][idx] - M[3][idx - 1]) / at
    slp1_m5 = side * (M[5][idx] - M[5][idx - 1]) / at
    body = side * (cm - om) / at
    candle_dir = (cm > om and cm >= max(pb_vals)) if side > 0 else (cm < om and cm <= min(pb_vals))

    trig_sync = (pb_spread <= 1.00) and _check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

    pb_slow = pb_core[-1]
    dipped_to_slow = any(
        side * (M[pb_slow][k] - M[3][k]) >= -0.10 * at
        for k in range(idx - 4, idx)
    )
    held_above_c0 = all(
        side * (C[k] - M[c0][k]) >= -0.25 * at
        for k in range(idx - 3, idx + 1)
    )
    trig_min3 = (
        dipped_to_slow
        and held_above_c0
        and (slp1_m3 > 0.05)
        and (slp1_m5 > 0.0)
        and candle_dir
        and (body >= 0.20)
    )

    if not (trig_sync or trig_min3):
        return False, {"reason": "C3_no_trig"}

    return True, {
        "gear": gear,
        "branch": f"G{gear}_{'Sync' if trig_sync else 'Min3'}",
        "river_state": rv_state,
    }


def generate_single_chart_gear_signals(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    cn_name: str,
    tick_size: float,
) -> list[dict[str, Any]]:
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    tf_sec = core.TF_SECONDS[tf]
    out: list[dict[str, Any]] = []
    last_idx = -999
    for idx in range(65, n):
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0:
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm or (idx - last_idx < 6):
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue
        matched_info = None
        for g in (2, 3, 1):
            ok, info = _eval_single_chart_gear(prep, idx, side, g)
            if ok:
                matched_info = info
                break
        if matched_info is not None:
            last_idx = idx
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = cm
            sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * at)
            stop_ticks = max(risk / tick_size, 1.0)
            e_open_ts = int(bars[idx]["time"])
            out.append({
                "sym": sym,
                "symbol": sym,
                "name": cn_name,
                "sector": core.get_symbol_sector(sym),
                "side": side,
                "entry_idx": idx,
                "entry_ts": e_open_ts,
                "entry_close_ts": e_open_ts + tf_sec,
                "entry_time": bars[idx].get("source_time", ""),
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": stop_ticks,
                "cost_1t_r": 1.0 / stop_ticks,
                "tick_size": tick_size,
                "pair": f"Single:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
                "river_state": matched_info["river_state"],
            })
    return out


def simulate_exit_mode(
    sig: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    exit_mode: str,
) -> dict[str, Any]:
    """Simulate either `X-0` (via `core.simulate_exit_x2`) or strict causal `X-CH3`."""
    if exit_mode == "X-0":
        return core.simulate_exit_x2(sig, prep_micro, ds_micro, hold_bars_max=48)

    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = int(sig["side"])
    entry_idx = int(sig["entry_idx"])
    entry_p = float(sig["entry_p"])
    risk = float(sig["risk"])
    tick_size = float(sig.get("tick_size") or 0.0)
    utf = sig.get("micro_tf") or "15m"
    tf_sec = core.TF_SECONDS[utf]

    sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    breakeven_idx: int | None = None
    best_fav = 0.0
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    entry_open_ts = int(sig.get("entry_ts", ds_micro[entry_idx]["time"]))
    entry_close_ts = entry_open_ts + tf_sec
    eod_cum_r: dict[str, float] = {
        dt.datetime.fromtimestamp(entry_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d"): 0.0
    }

    start_bar_idx = int(sig.get("sim_start_idx", entry_idx + 1))
    end_idx = min(entry_idx + 9999, n_micro - 1)

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        cur_close_ts = int(ds_micro[cur_i]["time"]) + tf_sec

        if (side == -1 and om >= sl_p) or (side == 1 and om <= sl_p):
            final_exit_p = om
            final_exit_idx = cur_i
            exit_reason = "sl_gap"
            break
        if (side == -1 and hm >= sl_p) or (side == 1 and lm <= sl_p):
            final_exit_p = sl_p
            final_exit_idx = cur_i
            exit_reason = "sl_normal"
            break

        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        bars_held = cur_i - entry_idx

        final_exit_p = cm
        final_exit_idx = cur_i

        if best_fav < 2.0 * risk and bars_held >= 48:
            exit_reason = "stagnant_no2r_48"
            break

        at_cur = A_m[cur_i]
        if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
            best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
            cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
            new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
            if new_sl != sl_p:
                if breakeven_idx is None:
                    if (side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p):
                        breakeven_idx = cur_i
                sl_p = new_sl

        day_str = dt.datetime.fromtimestamp(cur_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

    pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    raw_ret_r = pnl / risk
    stop_ticks = max(risk / tick_size, 1.0) if tick_size > 0 else float(sig.get("stop_ticks", 999.0))
    cost_1t_r = 1.0 / stop_ticks
    net_1tick_r = (pnl - 1.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - cost_1t_r)
    net_2tick_r = (pnl - 2.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - 2.0 * cost_1t_r)

    exit_open_ts = int(ds_micro[final_exit_idx]["time"])
    exit_close_ts = exit_open_ts + tf_sec
    be_open_ts = int(ds_micro[breakeven_idx]["time"]) if breakeven_idx is not None else None
    be_close_ts = (be_open_ts + tf_sec) if be_open_ts is not None else None

    exit_day = dt.datetime.fromtimestamp(exit_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    eod_cum_r[exit_day] = raw_ret_r
    sorted_days = sorted(eod_cum_r.keys())
    daily_net2t_delta: dict[str, float] = {}
    prev_val = 0.0
    for idx_d, d_str in enumerate(sorted_days):
        cur_val = eod_cum_r[d_str]
        dn2 = cur_val - prev_val
        if idx_d == 0:
            dn2 -= 1.0 * cost_1t_r
        if idx_d == len(sorted_days) - 1:
            dn2 -= 1.0 * cost_1t_r
        daily_net2t_delta[d_str] = round(dn2, 6)
        prev_val = cur_val

    out = dict(sig)
    out.update({
        "entry_open_ts": entry_open_ts,
        "entry_ts": entry_open_ts,
        "entry_close_ts": entry_close_ts,
        "exit_idx": final_exit_idx,
        "exit_open_ts": exit_open_ts,
        "exit_ts": exit_open_ts,
        "exit_close_ts": exit_close_ts,
        "exit_time": ds_micro[final_exit_idx].get("source_time", ""),
        "exit_p": round(final_exit_p, 4),
        "exit_reason": exit_reason,
        "breakeven_idx": breakeven_idx,
        "breakeven_open_ts": be_open_ts,
        "breakeven_ts": be_open_ts,
        "breakeven_close_ts": be_close_ts,
        "bars_held": final_exit_idx - entry_idx,
        "mfe_r": round(best_fav / risk, 4),
        "ret_r": raw_ret_r,
        "ret_r_rounded4": round(raw_ret_r, 4),
        "raw_ret_r": round(raw_ret_r, 4),
        "cost_1t_r": round(cost_1t_r, 4),
        "net_1tick_r": net_1tick_r,
        "net_2tick_r": net_2tick_r,
        "stop_ticks": round(stop_ticks, 2),
        "_daily_mtm": daily_net2t_delta,
        "daily_net2t_delta": daily_net2t_delta,
        "exit_mode": exit_mode,
    })
    return out


# ==============================================================================
# 2. H-15 版本 1 & 版本 2 算子与 H-06 / H-08 算子（100% 因果，支持锚定截断与负向变异）
# ==============================================================================
def resolve_fast_and_carrier_ma(
    prep_micro: dict[str, Any],
    idx_m: int,
    side: int,
    gear: int | None = None,
) -> tuple[int, int]:
    """零自由度确定唯一一对 (p_fast, p_carrier)：
    - 三档齿轮（gear in {1, 2, 3}）：G1 -> (5, 10), G2 -> (10, 20), G3 -> (20, 35)。
    - Run 48（gear is None）：按 [idx_m-3, idx_m] 回踩实际触碰的最深支撑线归入 (20, 35) / (10, 20) / (5, 10)。
    """
    if gear == 1:
        return 5, 10
    if gear == 2:
        return 10, 20
    if gear == 3:
        return 20, 35

    M_m = prep_micro["M"]
    A_m = prep_micro["A"]
    L_m, H_m = prep_micro["L"], prep_micro["H"]
    at_m = A_m[idx_m] if (idx_m < len(A_m) and A_m[idx_m]) else 1.0
    k_start = max(0, idx_m - 3)
    t35 = any(
        (L_m[k] <= M_m[35][k] + 0.2 * at_m if side == 1 else H_m[k] >= M_m[35][k] - 0.2 * at_m)
        for k in range(k_start, idx_m + 1)
        if M_m[35][k] is not None
    )
    if t35:
        return 20, 35
    t20 = any(
        (L_m[k] <= M_m[20][k] + 0.2 * at_m if side == 1 else H_m[k] >= M_m[20][k] - 0.2 * at_m)
        for k in range(k_start, idx_m + 1)
        if M_m[20][k] is not None
    )
    if t20:
        return 10, 20
    return 5, 10


def compute_h15_and_h06_h08_features(
    prep_micro: dict[str, Any],
    idx_m: int,
    side: int,
    risk: float,
    gear: int | None = None,
    shift_lookahead: int = 0,
    explicit_pair: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """在决策柱 i = min(n-1, idx_m + shift_lookahead) 因果计算：
    - 版本 1（antigravity 原式 5 子版：V1_1, V1_2, V1_3, V1_4, V1_5_All）
    - 版本 2（Claude 四个连续变量：TC, Room_R, Room_ATR, Stiffness, Buffer_Change）
    - H-06 (E-H06) 与 H-08 (E-H08) 标签及连续底层变量
    """
    core.ensure_long_mas(prep_micro, (120, 168, 300, 600))
    n = prep_micro["n"]
    i = min(n - 1, idx_m + shift_lookahead)
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m, A_m = prep_micro["M"], prep_micro["A"]

    if explicit_pair is not None:
        p_fast, p_car = explicit_pair
    else:
        p_fast, p_car = resolve_fast_and_carrier_ma(prep_micro, i, side, gear=gear)

    at_i = float(A_m[i]) if (A_m[i] is not None and A_m[i] > 0) else 1.0
    stop_atr = float(risk) / at_i if at_i > 0 else 1.0

    # --- 1. 载体单根斜率 (V1_1) 与 5 根载体刚度 (V2_c Stiffness) ---
    m_car_now = M_m[p_car][i]
    m_car_prev1 = M_m[p_car][i - 1] if i >= 1 else None
    m_car_prev5 = M_m[p_car][i - 5] if i >= 5 else None
    s_car_1 = (
        side * (float(m_car_now) - float(m_car_prev1)) / at_i
        if (m_car_now is not None and m_car_prev1 is not None)
        else 0.0
    )
    stiffness_5 = (
        side * (float(m_car_now) - float(m_car_prev5)) / at_i
        if (m_car_now is not None and m_car_prev5 is not None)
        else (5.0 * s_car_1)
    )
    stiffness_per_bar = stiffness_5 / 5.0

    # --- 2. 快线回调最低斜率与触底后二阶导 (V1_2) ---
    # 序列 j in [i-5 .. i] 的单根斜率 s_fast(j)
    s_fast_seq: list[float] = []
    for j in range(max(1, i - 5), i + 1):
        at_j = float(A_m[j]) if (A_m[j] is not None and A_m[j] > 0) else at_i
        mf_now, mf_prev = M_m[p_fast][j], M_m[p_fast][j - 1]
        if mf_now is not None and mf_prev is not None:
            s_fast_seq.append(side * (float(mf_now) - float(mf_prev)) / at_j)
        else:
            s_fast_seq.append(0.0)

    if len(s_fast_seq) >= 2:
        pb_slopes = s_fast_seq[:-1]  # [i-5 .. i-1]
        k_rel = int(np.argmin(pb_slopes))
        min_pb_slope = float(pb_slopes[k_rel])
        # 触底后二阶导 > 0：谷底下一根斜率回升 (s_fast[k*+1] - s_fast[k*] > 0) 且入场柱斜率加速 (s_fast[t] - s_fast[t-1] > 0)
        d2_after_trough = float(s_fast_seq[k_rel + 1] - s_fast_seq[k_rel])
        d2_at_entry = float(s_fast_seq[-1] - s_fast_seq[-2])
        post_trough_d2_pos = bool(d2_after_trough > 0.0 and d2_at_entry > 0.0)
        # 对照：原笔误“触底前二阶导 > 0”
        d2_before_trough = float(pb_slopes[k_rel] - pb_slopes[k_rel - 1]) if k_rel >= 1 else -1.0
        pre_trough_d2_pos_typo = bool(d2_before_trough > 0.0)
    else:
        min_pb_slope = 0.0
        d2_after_trough = 0.0
        d2_at_entry = 0.0
        post_trough_d2_pos = False
        pre_trough_d2_pos_typo = False

    # --- 3. 快慢线间距 sp(t) (V1_3) 与 5 根缓冲变化 (V2_d Buffer_Change) ---
    m_fast_now = M_m[p_fast][i]
    sp_now = (
        side * (float(m_fast_now) - float(m_car_now)) / at_i
        if (m_fast_now is not None and m_car_now is not None)
        else 0.0
    )
    if i >= 5 and M_m[p_fast][i - 5] is not None and M_m[p_car][i - 5] is not None and A_m[i - 5] and A_m[i - 5] > 0:
        sp_prev5 = side * (float(M_m[p_fast][i - 5]) - float(M_m[p_car][i - 5])) / float(A_m[i - 5])
    else:
        sp_prev5 = sp_now
    buffer_change = sp_now - sp_prev5

    # --- 4. 入场 K 线实体与逆向影线比 (V1_4) ---
    om, hm, lm, cm = float(O_m[i]), float(H_m[i]), float(L_m[i]), float(C_m[i])
    rng = max(hm - lm, 1e-9)
    body_atr = abs(cm - om) / at_i
    adv_wick_ratio = ((min(om, cm) - lm) / rng) if side == 1 else ((hm - max(om, cm)) / rng)

    # 版本 1 拦截标记（True = 被拦截剔除）
    v1_1_veto = bool(s_car_1 < 0.10)
    v1_2_veto = bool((min_pb_slope < -0.06) or (not post_trough_d2_pos))
    v1_3_veto = bool(sp_now < 0.50)
    v1_4_veto = bool((body_atr >= 1.80) and (adv_wick_ratio < 0.08))
    v1_5_all_veto = bool(v1_1_veto or v1_2_veto or v1_3_veto or v1_4_veto)

    # --- 5. 版本 2a: 拐头集中度 TC (k=5 固定) ---
    dc_t = side * (C_m[i] - C_m[i - 1]) if i >= 1 else 0.0
    denom_tc = 0.0
    for j in range(max(1, i - 4), i + 1):
        denom_tc += max(0.0, float(side * (C_m[j] - C_m[j - 1])))
    if denom_tc > 1e-12:
        tc_val = max(0.0, float(dc_t)) / denom_tc
    else:
        tc_val = 0.0

    # --- 6. 版本 2b: 阻力空间 Room_R 与 Room_ATR (MA120/168/300/600) ---
    opposing_dists_price: list[tuple[int, float]] = []
    for p_big in (120, 168, 300, 600):
        mb_now = M_m[p_big][i]
        mb_prev = M_m[p_big][i - 1] if i >= 1 else None
        if mb_now is not None and mb_prev is not None:
            dist_p = side * (float(mb_now) - cm)
            slope_b = side * (float(mb_now) - float(mb_prev))
            # 头顶（顺势前方 dist_p > 0）且大均线逆向倾斜（slope_b < 0）
            if dist_p > 0.0 and slope_b < 0.0:
                opposing_dists_price.append((p_big, dist_p))

    if opposing_dists_price:
        nearest_p, min_dist_p = min(opposing_dists_price, key=lambda x: x[1])
        room_r: float | None = float(min_dist_p / risk) if risk > 0 else None
        room_atr: float | None = float(min_dist_p / at_i) if at_i > 0 else None
        room_unrestricted = False
    else:
        nearest_p = 0
        room_r = None
        room_atr = None
        room_unrestricted = True

    # --- 7. H-06 (E-H06) 与 H-08 (E-H08) 标签及底层连续量 ---
    eh06_veto = False
    g5_10 = 0.0
    recent_peak_g5_10 = 0.0
    if i >= 4 and all(M_m[p][i] is not None for p in (5, 10, 20)) and M_m[10][i - 1] is not None and M_m[20][i - 1] is not None and M_m[20][i - 3] is not None and M_m[20][i - 4] is not None:
        g5_10 = side * (float(M_m[5][i]) - float(M_m[10][i])) / at_i
        g5_20 = side * (float(M_m[5][i]) - float(M_m[20][i])) / at_i
        s10 = side * (float(M_m[10][i]) - float(M_m[10][i - 1])) / at_i
        s20_now = side * (float(M_m[20][i]) - float(M_m[20][i - 1])) / at_i
        s20_prev3 = side * (float(M_m[20][i - 3]) - float(M_m[20][i - 4])) / at_i
        for k in range(max(1, i - 15), i + 1):
            ak = A_m[k]
            if ak and ak > 0 and M_m[5][k] is not None and M_m[10][k] is not None:
                gk = side * (float(M_m[5][k]) - float(M_m[10][k])) / float(ak)
                if gk > recent_peak_g5_10:
                    recent_peak_g5_10 = gk
        m20_sec_ok = (
            (g5_20 >= 0.15)
            and (recent_peak_g5_10 < 1.40)
            and (s20_now > 0.0)
            and (s20_prev3 > 0.0)
            and (s20_now < 0.85 * s20_prev3)
            and (s10 >= -0.05)
        )
        eh06_veto = bool((recent_peak_g5_10 >= 1.20) and (g5_10 < -0.10) and (not m20_sec_ok))

    eh08_veto = False
    micro_d20_35 = 0.0
    micro_s20_5 = 0.0
    micro_s35_5 = 0.0
    if i >= 5 and M_m[20][i] is not None and M_m[35][i] is not None and M_m[20][i - 5] is not None and M_m[35][i - 5] is not None:
        micro_d20_35 = side * (float(M_m[20][i]) - float(M_m[35][i])) / at_i
        micro_s20_5 = side * (float(M_m[20][i]) - float(M_m[20][i - 5])) / at_i
        micro_s35_5 = side * (float(M_m[35][i]) - float(M_m[35][i - 5])) / at_i
        eh08_veto = bool((micro_d20_35 < -0.20) and (micro_s20_5 < -0.20) and (micro_s35_5 < -0.05))

    return {
        "p_fast": p_fast,
        "p_carrier": p_car,
        "pair_label": f"MA{p_fast}/MA{p_car}",
        "atr_entry": round(at_i, 6),
        "stop_atr": round(stop_atr, 4),
        # Version 1 underlying & flags
        "s_carrier_1": round(s_car_1, 4),
        "min_pb_slope_fast": round(min_pb_slope, 4),
        "d2_after_trough": round(d2_after_trough, 4),
        "d2_at_entry": round(d2_at_entry, 4),
        "post_trough_d2_pos": post_trough_d2_pos,
        "pre_trough_d2_pos_typo": pre_trough_d2_pos_typo,
        "spread_now_atr": round(sp_now, 4),
        "spread_prev5_atr": round(sp_prev5, 4),
        "body_atr": round(body_atr, 4),
        "adv_wick_ratio": round(adv_wick_ratio, 4),
        "v1_1_veto": v1_1_veto,
        "v1_2_veto": v1_2_veto,
        "v1_3_veto": v1_3_veto,
        "v1_4_veto": v1_4_veto,
        "v1_5_all_veto": v1_5_all_veto,
        # Version 2 continuous variables
        "tc": round(tc_val, 4),
        "room_r": round(room_r, 4) if room_r is not None else None,
        "room_atr": round(room_atr, 4) if room_atr is not None else None,
        "room_unrestricted": room_unrestricted,
        "room_nearest_ma": nearest_p,
        "stiffness_5": round(stiffness_5, 4),
        "stiffness_per_bar": round(stiffness_per_bar, 4),
        "buffer_change": round(buffer_change, 4),
        # H-06 & H-08
        "eh06_veto": eh06_veto,
        "eh08_veto": eh08_veto,
        "g5_10": round(g5_10, 4),
        "recent_peak_g5_10": round(recent_peak_g5_10, 4),
        "micro_d20_35": round(micro_d20_35, 4),
        "micro_s20_5": round(micro_s20_5, 4),
        "micro_s35_5": round(micro_s35_5, 4),
    }


def attach_atr_returns(tr: dict[str, Any]) -> None:
    """为同一笔交易补充按 ATR 单位计量的 Gross / Net-1t / Net-2t 收益：
    ret_atr = ret_r * (risk / atr_entry) = pnl_price / atr_entry。
    """
    stop_atr = float(tr.get("stop_atr", 1.0))
    raw_r = float(tr.get("ret_r", tr.get("raw_ret_r", 0.0)))
    tr["gross_r"] = round(raw_r, 4)
    tr["net1_r"] = round(float(tr["net_1tick_r"]), 4)
    tr["net2_r"] = round(float(tr["net_2tick_r"]), 4)
    tr["gross_atr"] = round(raw_r * stop_atr, 4)
    tr["net1_atr"] = round(float(tr["net_1tick_r"]) * stop_atr, 4)
    tr["net2_atr"] = round(float(tr["net_2tick_r"]) * stop_atr, 4)


# ==============================================================================
# 3. 统计工具：五分位分组、单调性检验、配对簇 z 检验、相关性与重叠度
# ==============================================================================
def _spearman_corr(x: list[float], y: list[float]) -> float:
    if len(x) < 3 or len(x) != len(y):
        return 0.0
    xa = np.asarray(x, dtype=float)
    ya = np.asarray(y, dtype=float)
    if np.std(xa) < 1e-12 or np.std(ya) < 1e-12:
        return 0.0
    rx = np.argsort(np.argsort(xa)).astype(float)
    ry = np.argsort(np.argsort(ya)).astype(float)
    c = np.corrcoef(rx, ry)[0, 1]
    return float(c) if not np.isnan(c) else 0.0


def summarize_trade_bucket(trades: list[dict[str, Any]], label: str, val_list: list[float] | None = None) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "group": label,
            "n": 0,
            "val_min": None,
            "val_max": None,
            "val_mean": None,
            "avg_stop_atr": 0.0,
            "avg_stop_ticks": 0.0,
            "gross_r_per_tr": 0.0,
            "net1_r_per_tr": 0.0,
            "net2_r_per_tr": 0.0,
            "tot_net1_r": 0.0,
            "tot_net2_r": 0.0,
            "gross_atr_per_tr": 0.0,
            "net1_atr_per_tr": 0.0,
            "net2_atr_per_tr": 0.0,
            "tot_net1_atr": 0.0,
            "tot_net2_atr": 0.0,
            "win_rate_net2_pct": 0.0,
            "ge3r_gross_cnt": 0,
            "ge3r_gross_pct": 0.0,
            "ge3r_net2_cnt": 0,
            "ge3r_net2_pct": 0.0,
        }
    gr = [float(t["gross_r"]) for t in trades]
    n1r = [float(t["net1_r"]) for t in trades]
    n2r = [float(t["net2_r"]) for t in trades]
    ga = [float(t["gross_atr"]) for t in trades]
    n1a = [float(t["net1_atr"]) for t in trades]
    n2a = [float(t["net2_atr"]) for t in trades]
    st_atr = [float(t["stop_atr"]) for t in trades]
    st_tks = [float(t["stop_ticks"]) for t in trades]
    ge3_g = sum(1 for v in gr if v >= 3.0)
    ge3_n2 = sum(1 for v in n2r if v >= 3.0)
    win_n2 = sum(1 for v in n2r if v > 0.0)

    return {
        "group": label,
        "n": n,
        "val_min": round(float(min(val_list)), 4) if val_list else None,
        "val_max": round(float(max(val_list)), 4) if val_list else None,
        "val_mean": round(float(np.mean(val_list)), 4) if val_list else None,
        "avg_stop_atr": round(float(np.mean(st_atr)), 3),
        "avg_stop_ticks": round(float(np.mean(st_tks)), 1),
        "gross_r_per_tr": round(float(np.mean(gr)), 4),
        "net1_r_per_tr": round(float(np.mean(n1r)), 4),
        "net2_r_per_tr": round(float(np.mean(n2r)), 4),
        "tot_net1_r": round(float(np.sum(n1r)), 2),
        "tot_net2_r": round(float(np.sum(n2r)), 2),
        "gross_atr_per_tr": round(float(np.mean(ga)), 4),
        "net1_atr_per_tr": round(float(np.mean(n1a)), 4),
        "net2_atr_per_tr": round(float(np.mean(n2a)), 4),
        "tot_net1_atr": round(float(np.sum(n1a)), 2),
        "tot_net2_atr": round(float(np.sum(n2a)), 2),
        "win_rate_net2_pct": round(100.0 * win_n2 / n, 2),
        "ge3r_gross_cnt": ge3_g,
        "ge3r_gross_pct": round(100.0 * ge3_g / n, 2),
        "ge3r_net2_cnt": ge3_n2,
        "ge3r_net2_pct": round(100.0 * ge3_n2 / n, 2),
    }


def compute_quintile_analysis(
    trades: list[dict[str, Any]],
    var_key: str,
    worst_side: str,
    has_unrestricted: bool = False,
) -> dict[str, Any]:
    """对连续变量 var_key 按五分位 Q1~Q5 分组（若 has_unrestricted=True，则 None 单独归入 'unrestricted' 组），
    同时检验 Q1..Q5 单调性与最差五分位（worst_side='Q5' 或 'Q1'）表现。
    """
    if has_unrestricted:
        unrest = [t for t in trades if t.get(var_key) is None]
        valid_pairs = [(float(t[var_key]), idx, t) for idx, t in enumerate(trades) if t.get(var_key) is not None]
    else:
        unrest = []
        valid_pairs = [(float(t[var_key]), idx, t) for idx, t in enumerate(trades) if t.get(var_key) is not None]

    valid_pairs.sort(key=lambda x: (x[0], x[1]))
    m = len(valid_pairs)
    quintiles: list[dict[str, Any]] = []
    q_trades_map: dict[str, list[dict[str, Any]]] = {}

    for q_idx in range(5):
        lo = (q_idx * m) // 5
        hi = ((q_idx + 1) * m) // 5
        chunk = valid_pairs[lo:hi]
        q_label = f"Q{q_idx + 1}"
        t_list = [x[2] for x in chunk]
        v_list = [x[0] for x in chunk]
        q_trades_map[q_label] = t_list
        quintiles.append(summarize_trade_bucket(t_list, q_label, v_list))

    unrest_summary = summarize_trade_bucket(unrest, "Unrestricted", None) if has_unrestricted else None

    # 单调性检验：Q1..Q5 的 net2_r_per_tr 与 net2_atr_per_tr
    q_net2_r = [q["net2_r_per_tr"] for q in quintiles]
    q_net2_atr = [q["net2_atr_per_tr"] for q in quintiles]
    q_ranks = [1.0, 2.0, 3.0, 4.0, 5.0]
    rho_q_r = _spearman_corr(q_ranks, q_net2_r)
    rho_q_atr = _spearman_corr(q_ranks, q_net2_atr)

    all_v = [x[0] for x in valid_pairs]
    all_r = [float(x[2]["net2_r"]) for x in valid_pairs]
    all_a = [float(x[2]["net2_atr"]) for x in valid_pairs]
    rho_tr_r = _spearman_corr(all_v, all_r)
    rho_tr_atr = _spearman_corr(all_v, all_a)

    # 判断是否严格单调或近似单调（|rho_q| >= 0.80 且最差组确系 5 组中最差）
    if worst_side == "Q5":
        worst_q = quintiles[4]
        rest_r = [quintiles[k]["net2_r_per_tr"] for k in range(4)]
        rest_a = [quintiles[k]["net2_atr_per_tr"] for k in range(4)]
        is_worst_extreme_r = worst_q["net2_r_per_tr"] < min(rest_r)
        is_worst_extreme_a = worst_q["net2_atr_per_tr"] < min(rest_a)
        strictly_mono_r = all(q_net2_r[k] >= q_net2_r[k + 1] for k in range(4))
        strictly_mono_a = all(q_net2_atr[k] >= q_net2_atr[k + 1] for k in range(4))
        mono_dir_ok = (rho_q_r <= -0.80) and is_worst_extreme_r
        cutoff_val = worst_q["val_min"]
    else:
        worst_q = quintiles[0]
        rest_r = [quintiles[k]["net2_r_per_tr"] for k in range(1, 5)]
        rest_a = [quintiles[k]["net2_atr_per_tr"] for k in range(1, 5)]
        is_worst_extreme_r = worst_q["net2_r_per_tr"] < min(rest_r)
        is_worst_extreme_a = worst_q["net2_atr_per_tr"] < min(rest_a)
        strictly_mono_r = all(q_net2_r[k] <= q_net2_r[k + 1] for k in range(4))
        strictly_mono_a = all(q_net2_atr[k] <= q_net2_atr[k + 1] for k in range(4))
        mono_dir_ok = (rho_q_r >= 0.80) and is_worst_extreme_r
        cutoff_val = worst_q["val_max"]

    rest_avg_r = float(np.mean(rest_r)) if rest_r else 0.0
    rest_avg_a = float(np.mean(rest_a)) if rest_a else 0.0
    worst_gap_r = round(worst_q["net2_r_per_tr"] - rest_avg_r, 4)
    worst_gap_a = round(worst_q["net2_atr_per_tr"] - rest_avg_a, 4)

    return {
        "var_key": var_key,
        "worst_side_pre_registered": worst_side,
        "valid_n": m,
        "unrestricted_n": len(unrest),
        "quintiles": quintiles,
        "unrestricted": unrest_summary,
        "q_net2_r_series": q_net2_r,
        "q_net2_atr_series": q_net2_atr,
        "spearman_quintile_r": round(rho_q_r, 4),
        "spearman_quintile_atr": round(rho_q_atr, 4),
        "spearman_trade_r": round(rho_tr_r, 4),
        "spearman_trade_atr": round(rho_tr_atr, 4),
        "strictly_monotonic_r": strictly_mono_r,
        "strictly_monotonic_atr": strictly_mono_a,
        "is_worst_quintile_lowest_r": is_worst_extreme_r,
        "is_worst_quintile_lowest_atr": is_worst_extreme_a,
        "worst_vs_rest_gap_net2_r": worst_gap_r,
        "worst_gap_net2_atr": worst_gap_a,
        "pass_step2_monotonicity_gate": bool(mono_dir_ok and worst_gap_r <= -0.05),
        "step2_decision": "ADVANCE_TO_STEP3" if (mono_dir_ok and worst_gap_r <= -0.05) else "STOP_NON_MONOTONIC",
        "pre_fixed_20pct_cutoff": cutoff_val,
    }


def _iso_week_cluster(tr: dict[str, Any]) -> tuple[str, int, int]:
    ts = int(tr.get("entry_open_ts") or tr.get("entry_ts") or 0)
    dt_obj = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
    iso_y, iso_w, _ = dt_obj.isocalendar()
    return (str(tr.get("sym") or tr.get("symbol") or ""), int(iso_y), int(iso_w))


def _cluster_z_stat(clusters: dict[Any, list[float]]) -> tuple[float, float, int]:
    """计算按簇 (symbol, year, week) 聚合的配对差总和、标准误与 z 值。"""
    c_sums = [sum(v) for v in clusters.values() if v]
    m = len(c_sums)
    if m < 2:
        return (float(sum(c_sums)) if c_sums else 0.0, 0.0, m)
    arr = np.asarray(c_sums, dtype=float)
    tot = float(np.sum(arr))
    mean_c = float(np.mean(arr))
    var_c = float(np.sum((arr - mean_c) ** 2)) / float(m - 1)
    se_tot = math.sqrt(float(m) * var_c)
    z = tot / se_tot if se_tot > 1e-12 else 0.0
    return round(tot, 2), round(z, 3), m


def evaluate_paired_veto_and_portfolio(
    base_k1_trades: list[dict[str, Any]],
    all_candidate_signals: list[dict[str, Any]],
    veto_fn,
    variant_id: str,
    variant_desc: str,
    is_single_tf_pool: bool = False,
    base_metrics_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行 Step 4 逐笔配对簇检验（簇 = 品种×周）+ 误杀 >=3R 赢家统计 + 组合层动态重排 Equal-DD 对比 + Step 7 未见品种拆解。"""
    n_base = len(base_k1_trades)
    if base_metrics_cache is None:
        base_metrics_cache = core.compute_comprehensive_metrics(base_k1_trades)

    base_mtm_dd = float(base_metrics_cache["mtm_dd_net2"])
    base_net2_r = float(base_metrics_cache["net2t_sum_r"])
    base_net1_r = sum(float(t["net1_r"]) for t in base_k1_trades)

    clusters_n1_r: dict[Any, list[float]] = defaultdict(list)
    clusters_n2_r: dict[Any, list[float]] = defaultdict(list)
    clusters_n2_atr: dict[Any, list[float]] = defaultdict(list)

    vetoed_trades: list[dict[str, Any]] = []
    kept_static_trades: list[dict[str, Any]] = []

    for tr in base_k1_trades:
        is_vetoed = bool(veto_fn(tr))
        ck = _iso_week_cluster(tr)
        # 配对差 d_i = 新策略收益 - 原策略收益 = -I(veto) * r_i
        if is_vetoed:
            vetoed_trades.append(tr)
            clusters_n1_r[ck].append(-float(tr["net1_r"]))
            clusters_n2_r[ck].append(-float(tr["net2_r"]))
            clusters_n2_atr[ck].append(-float(tr["net2_atr"]))
        else:
            kept_static_trades.append(tr)
            clusters_n1_r[ck].append(0.0)
            clusters_n2_r[ck].append(0.0)
            clusters_n2_atr[ck].append(0.0)

    diff_n1_r, z_n1_r, n_clusters = _cluster_z_stat(clusters_n1_r)
    diff_n2_r, z_n2_r, _ = _cluster_z_stat(clusters_n2_r)
    diff_n2_atr, z_n2_atr, _ = _cluster_z_stat(clusters_n2_atr)

    # 误杀 >=3R 赢家统计（分别按 Gross >=3R 和 Net-2t >=3R 报）
    killed_ge3r_gross = [t for t in vetoed_trades if float(t["gross_r"]) >= 3.0]
    killed_ge3r_net2 = [t for t in vetoed_trades if float(t["net2_r"]) >= 3.0]
    lost_r_ge3r_gross_net2 = round(sum(float(t["net2_r"]) for t in killed_ge3r_gross), 2)
    lost_r_ge3r_net2_net2 = round(sum(float(t["net2_r"]) for t in killed_ge3r_net2), 2)
    lost_r_ge3r_gross_net1 = round(sum(float(t["net1_r"]) for t in killed_ge3r_gross), 2)

    veto_n = len(vetoed_trades)
    veto_avg_n1_r = round(float(np.mean([t["net1_r"] for t in vetoed_trades])), 4) if veto_n > 0 else 0.0
    veto_avg_n2_r = round(float(np.mean([t["net2_r"] for t in vetoed_trades])), 4) if veto_n > 0 else 0.0
    veto_avg_n2_atr = round(float(np.mean([t["net2_atr"] for t in vetoed_trades])), 4) if veto_n > 0 else 0.0

    # 动态组合层 K=1 重排（被拦截单释放槽位给后续同品种信号）
    surviving_candidates = [t for t in all_candidate_signals if not bool(veto_fn(t))]
    if is_single_tf_pool:
        dyn_k1, _ = core.filter_risk_budget_portfolio(
            surviving_candidates, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
        )
    else:
        dyn_k1, _ = core.filter_risk_budget_portfolio(
            surviving_candidates, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
        )

    dyn_metrics = core.compute_comprehensive_metrics(dyn_k1, ref_mtm_dd=base_mtm_dd)
    dyn_mtm_dd = float(dyn_metrics["mtm_dd_net2"])
    dyn_net2_r = float(dyn_metrics["net2t_sum_r"])
    dyn_net1_r = sum(float(t["net1_r"]) for t in dyn_k1)
    equal_dd_net2_r = float(dyn_metrics["equal_dd_net2t"])
    equal_dd_delta_r = round(equal_dd_net2_r - base_net2_r, 2)

    # Step 7: 子集拆解（剔除 SA、lc、IM 的 8 个纯未见品种 Clean_Unseen_8、12 个非样本品种 All_12_Ex_SA_lc_IM、3 个样本品种 SA_lc_IM、以及 2026-07 后 OOS）
    def _subset_paired_delta(sub_filter) -> dict[str, Any]:
        sub_base = [t for t in base_k1_trades if sub_filter(t)]
        sub_veto = [t for t in vetoed_trades if sub_filter(t)]
        sub_clusters: dict[Any, list[float]] = defaultdict(list)
        for t in sub_base:
            ck = _iso_week_cluster(t)
            sub_clusters[ck].append(-float(t["net2_r"]) if bool(veto_fn(t)) else 0.0)
        d_n2, z_sub, _ = _cluster_z_stat(sub_clusters)
        d_n1 = round(sum(-float(t["net1_r"]) for t in sub_veto), 2)
        d_a2 = round(sum(-float(t["net2_atr"]) for t in sub_veto), 2)
        return {
            "base_n": len(sub_base),
            "vetoed_n": len(sub_veto),
            "paired_delta_net1_r": d_n1,
            "paired_delta_net2_r": d_n2,
            "paired_delta_net2_atr": d_a2,
            "cluster_z_net2": z_sub,
        }

    sub_clean_unseen_8 = _subset_paired_delta(lambda t: t["sym"] in CLEAN_UNSEEN_8)
    sub_all_12_ex_design = _subset_paired_delta(lambda t: t["sym"] in ALL_12_EX_DESIGN)
    sub_design_3 = _subset_paired_delta(lambda t: t["sym"] in DESIGN_SYMBOLS)
    sub_oos_2026_07 = _subset_paired_delta(lambda t: int(t["entry_ts"]) >= core.CUT_2026_07)

    pass_gate = bool(
        (z_n2_r >= 2.0)
        and (equal_dd_net2_r >= base_net2_r)
        and (sub_clean_unseen_8["paired_delta_net2_r"] > 0.0)
        and (sub_oos_2026_07["paired_delta_net2_r"] > 0.0)
    )

    return {
        "variant_id": variant_id,
        "variant_desc": variant_desc,
        "base_n": n_base,
        "vetoed_n": veto_n,
        "vetoed_pct": round(100.0 * veto_n / n_base, 2) if n_base > 0 else 0.0,
        "kept_static_n": len(kept_static_trades),
        "vetoed_avg_net1_r": veto_avg_n1_r,
        "vetoed_avg_net2_r": veto_avg_n2_r,
        "vetoed_avg_net2_atr": veto_avg_n2_atr,
        "paired_delta_net1_r": diff_n1_r,
        "paired_delta_net2_r": diff_n2_r,
        "paired_delta_net2_atr": diff_n2_atr,
        "cluster_count": n_clusters,
        "cluster_z_net1_r": z_n1_r,
        "cluster_z_net2_r": z_n2_r,
        "cluster_z_net2_atr": z_n2_atr,
        "killed_ge3r_gross_cnt": len(killed_ge3r_gross),
        "killed_ge3r_gross_lost_net1_r": lost_r_ge3r_gross_net1,
        "killed_ge3r_gross_lost_net2_r": lost_r_ge3r_gross_net2,
        "killed_ge3r_net2_cnt": len(killed_ge3r_net2),
        "killed_ge3r_net2_lost_net2_r": lost_r_ge3r_net2_net2,
        "portfolio_dyn_k1": {
            "base_n": n_base,
            "dyn_n": len(dyn_k1),
            "base_net1_r": round(base_net1_r, 2),
            "dyn_net1_r": round(dyn_net1_r, 2),
            "base_net2_r": round(base_net2_r, 2),
            "dyn_net2_r": round(dyn_net2_r, 2),
            "base_mtm_dd_r": round(base_mtm_dd, 2),
            "dyn_mtm_dd_r": round(dyn_mtm_dd, 2),
            "equal_dd_net2_r": round(equal_dd_net2_r, 2),
            "equal_dd_delta_r": equal_dd_delta_r,
        },
        "subsets": {
            "clean_unseen_8_ex_SA_lc_IM": sub_clean_unseen_8,
            "all_12_ex_SA_lc_IM": sub_all_12_ex_design,
            "design_3_SA_lc_IM": sub_design_3,
            "oos_post_2026_07": sub_oos_2026_07,
        },
        "pass_all_gates": pass_gate,
    }


def compute_tc_x_room_cross_table(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Step 5: TC（形态好/差）× Room_R（空间大/小/不受限）二维交叉表。
    - TC 维度按三分位/五分位切为：
      1) Low_TC_GoodArc (TC <= Q2, 前 40% 圆弧拐头)
      2) Mid_TC (Q3~Q4, 中间 40%)
      3) High_TC_SharpJump (Q5, 最差 20% 折角/单根脉冲)
      同时提供二分类：Good_TC (前 80%, Q1~Q4) vs Bad_TC (最差 20%, Q5)。
    - Room_R 维度切为：
      1) Small_Room (受限且 Room_R <= 受限组中位数, 头顶近距离逆向大均线压制)
      2) Large_Room (受限且 Room_R > 受限组中位数, 头顶大均线距离较远)
      3) Unrestricted (头顶无逆向大均线)
    """
    tc_vals = sorted(float(t["tc"]) for t in trades)
    n = len(tc_vals)
    tc_q40 = tc_vals[int(0.40 * n)] if n > 0 else 0.5
    tc_q80 = tc_vals[int(0.80 * n)] if n > 0 else 0.8

    rest_rooms = sorted(float(t["room_r"]) for t in trades if t.get("room_r") is not None)
    room_med = rest_rooms[len(rest_rooms) // 2] if rest_rooms else 1.5
    room_q20 = rest_rooms[len(rest_rooms) // 5] if rest_rooms else 1.0

    def _tc_3tier(t: dict[str, Any]) -> str:
        v = float(t["tc"])
        if v <= tc_q40:
            return "1_Low_TC_Arc(<=Q2)"
        if v <= tc_q80:
            return "2_Mid_TC(Q3_Q4)"
        return "3_High_TC_Jump(Q5)"

    def _tc_2tier(t: dict[str, Any]) -> str:
        return "Good_TC(Q1_Q4)" if float(t["tc"]) <= tc_q80 else "Bad_TC(Q5)"

    def _room_3tier(t: dict[str, Any]) -> str:
        r = t.get("room_r")
        if r is None:
            return "3_Unrestricted"
        if float(r) <= room_med:
            return "1_Small_Room(<=Med)"
        return "2_Large_Room(>Med)"

    grid_3x3: dict[str, dict[str, Any]] = {}
    for tc_g in ("1_Low_TC_Arc(<=Q2)", "2_Mid_TC(Q3_Q4)", "3_High_TC_Jump(Q5)", "ALL_TC"):
        grid_3x3[tc_g] = {}
        for rm_g in ("1_Small_Room(<=Med)", "2_Large_Room(>Med)", "3_Unrestricted", "ALL_Room"):
            sub = [
                t for t in trades
                if (tc_g == "ALL_TC" or _tc_3tier(t) == tc_g)
                and (rm_g == "ALL_Room" or _room_3tier(t) == rm_g)
            ]
            grid_3x3[tc_g][rm_g] = summarize_trade_bucket(sub, f"{tc_g}__x__{rm_g}")

    grid_2x3: dict[str, dict[str, Any]] = {}
    for tc_g in ("Good_TC(Q1_Q4)", "Bad_TC(Q5)"):
        grid_2x3[tc_g] = {}
        for rm_g in ("1_Small_Room(<=Med)", "2_Large_Room(>Med)", "3_Unrestricted", "Worst20_Room(<=Q1)"):
            if rm_g == "Worst20_Room(<=Q1)":
                sub = [
                    t for t in trades
                    if _tc_2tier(t) == tc_g and (t.get("room_r") is not None and float(t["room_r"]) <= room_q20)
                ]
            else:
                sub = [
                    t for t in trades
                    if _tc_2tier(t) == tc_g and _room_3tier(t) == rm_g
                ]
            grid_2x3[tc_g][rm_g] = summarize_trade_bucket(sub, f"{tc_g}__x__{rm_g}")

    return {
        "tc_q40_threshold": round(tc_q40, 4),
        "tc_q80_threshold": round(tc_q80, 4),
        "room_restricted_median_r": round(room_med, 4),
        "room_restricted_q20_r": round(room_q20, 4),
        "grid_3x3": grid_3x3,
        "grid_2x3": grid_2x3,
    }


def compute_h06_h08_overlap(
    trades: list[dict[str, Any]],
    veto_map: dict[str, Any],
) -> dict[str, Any]:
    """Step 6: 与 H-06 (E-H06)、H-08 (E-H08) 的标签重合度与连续特征相关性。"""
    n = len(trades)
    eh06_flags = [bool(t["eh06_veto"]) for t in trades]
    eh08_flags = [bool(t["eh08_veto"]) for t in trades]
    n_eh06 = sum(eh06_flags)
    n_eh08 = sum(eh08_flags)

    overlap_rows: dict[str, Any] = {}
    for v_name, v_fn in veto_map.items():
        v_flags = [bool(v_fn(t)) for t in trades]
        n_v = sum(v_flags)
        both_06 = sum(1 for a, b in zip(v_flags, eh06_flags) if a and b)
        union_06 = sum(1 for a, b in zip(v_flags, eh06_flags) if a or b)
        both_08 = sum(1 for a, b in zip(v_flags, eh08_flags) if a and b)
        union_08 = sum(1 for a, b in zip(v_flags, eh08_flags) if a or b)

        va = np.asarray(v_flags, dtype=float)
        a06 = np.asarray(eh06_flags, dtype=float)
        a08 = np.asarray(eh08_flags, dtype=float)
        phi_06 = float(np.corrcoef(va, a06)[0, 1]) if (np.std(va) > 1e-12 and np.std(a06) > 1e-12) else 0.0
        phi_08 = float(np.corrcoef(va, a08)[0, 1]) if (np.std(va) > 1e-12 and np.std(a08) > 1e-12) else 0.0

        overlap_rows[v_name] = {
            "veto_n": n_v,
            "eh06_n": n_eh06,
            "both_with_eh06": both_06,
            "jaccard_eh06_pct": round(100.0 * both_06 / union_06, 2) if union_06 > 0 else 0.0,
            "p_new_given_eh06_pct": round(100.0 * both_06 / n_eh06, 2) if n_eh06 > 0 else 0.0,
            "p_eh06_given_new_pct": round(100.0 * both_06 / n_v, 2) if n_v > 0 else 0.0,
            "phi_corr_eh06": round(phi_06, 4),
            "eh08_n": n_eh08,
            "both_with_eh08": both_08,
            "jaccard_eh08_pct": round(100.0 * both_08 / union_08, 2) if union_08 > 0 else 0.0,
            "p_new_given_eh08_pct": round(100.0 * both_08 / n_eh08, 2) if n_eh08 > 0 else 0.0,
            "p_eh08_given_new_pct": round(100.0 * both_08 / n_v, 2) if n_v > 0 else 0.0,
            "phi_corr_eh08": round(phi_08, 4),
        }

    # 连续变量 Spearman 相关性矩阵：TC, Room_R(受限子集), Stiffness, Buffer_Change vs g5_10, recent_peak_g5_10, micro_d20_35, micro_s20_5, micro_s35_5
    cont_corrs: dict[str, dict[str, float]] = {}
    h06_h08_keys = ["g5_10", "recent_peak_g5_10", "micro_d20_35", "micro_s20_5", "micro_s35_5"]
    for v2_k in ("tc", "room_r", "stiffness_5", "buffer_change"):
        sub = [t for t in trades if t.get(v2_k) is not None]
        x = [float(t[v2_k]) for t in sub]
        cont_corrs[v2_k] = {}
        for hk in h06_h08_keys:
            y = [float(t[hk]) for t in sub]
            cont_corrs[v2_k][hk] = round(_spearman_corr(x, y), 4)
        # 与布尔标签的秩相关
        cont_corrs[v2_k]["eh06_veto_flag"] = round(_spearman_corr(x, [1.0 if t["eh06_veto"] else 0.0 for t in sub]), 4)
        cont_corrs[v2_k]["eh08_veto_flag"] = round(_spearman_corr(x, [1.0 if t["eh08_veto"] else 0.0 for t in sub]), 4)

    return {
        "total_n": n,
        "eh06_total_n": n_eh06,
        "eh08_total_n": n_eh08,
        "label_overlap": overlap_rows,
        "continuous_spearman_corr": cont_corrs,
    }


# ==============================================================================
# 4. 5 个正反例样本精确核验表（S-0030, S-0374, S-0375, S-0376, IM 10m 反例）
# ==============================================================================
def evaluate_five_reference_cases() -> list[dict[str, Any]]:
    """计算 4 个正例样本与 1 个实盘反例卡片在版本 1 与版本 2 下的精确数值。"""
    ref_specs = [
        {
            "sample_id": "STR-V2-0012/S-0030",
            "role": "positive_sample",
            "sym": "CZCE.SA",
            "tf": "120m",
            "ts": 1788508800,
            "side": 1,
            "gear": 3,
            "explicit_pair": (20, 35),
            "note": "SA 120m 多头 nice 弧度 (MA20/MA35)",
        },
        {
            "sample_id": "STR-V2-0012/S-0374",
            "role": "positive_sample",
            "sym": "GFEX.lc",
            "tf": "30m",
            "ts": 1761139800,
            "side": 1,
            "gear": 3,
            "explicit_pair": (20, 35),
            "note": "lc 30m ma20 nice 弧度 (MA20/MA35)",
        },
        {
            "sample_id": "STR-V2-0012/S-0375",
            "role": "positive_sample",
            "sym": "GFEX.lc",
            "tf": "15m",
            "ts": 1761130800,
            "side": 1,
            "gear": 3,
            "explicit_pair": (20, 35),
            "alt_pair_35_60": (35, 60),
            "note": "lc 15m ma35 nice 弧度 (G3 标准对 MA20/MA35 及标注对 MA35/MA60)",
        },
        {
            "sample_id": "STR-V2-0012/S-0376",
            "role": "positive_sample",
            "sym": "GFEX.lc",
            "tf": "120m",
            "ts": 1761127200,
            "side": 1,
            "gear": 2,
            "explicit_pair": (10, 20),
            "note": "lc 120m ma10 nice 弧度 (G2 MA10/MA20)",
        },
        {
            "sample_id": "live_KQ_i_CFFEX_IM_10m_1794389400_long",
            "role": "counter_example",
            "sym": "CFFEX.IM",
            "tf": "10m",
            "ts": 1794389400,
            "side": 1,
            "gear": 3,
            "explicit_pair": (20, 35),
            "note": "IM 10m G3_Sync 反例 (-1.0R 止损，单根阳线硬拔+头顶 MA600 下行压制)",
        },
    ]

    out_cases: list[dict[str, Any]] = []
    for sp in ref_specs:
        sym = sp["sym"]
        tf = sp["tf"]
        ts = int(sp["ts"])
        side = int(sp["side"])
        tick_size = core.get_symbol_tick(sym)
        bars = core.load_bars(sym, tf, data_cutoff=CARD_CUTOFF)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ts_list = [int(b["time"]) for b in bars]
        idx = int(np.searchsorted(ts_list, ts))
        O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
        entry_p = float(C[idx])
        prev_hm, prev_lm = float(H[idx - 1]), float(L[idx - 1])
        sl_p = (max(float(H[idx]), prev_hm) + tick_size) if side == -1 else (min(float(L[idx]), prev_lm) - tick_size)
        risk = max(abs(entry_p - sl_p), 0.5 * float(A[idx]))

        feats = compute_h15_and_h06_h08_features(
            prep, idx, side, risk, gear=sp["gear"], explicit_pair=sp["explicit_pair"]
        )
        sim_x0 = simulate_exit_mode(
            {
                "sym": sym,
                "symbol": sym,
                "side": side,
                "entry_idx": idx,
                "entry_ts": ts,
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "tick_size": tick_size,
                "micro_tf": tf,
            },
            prep,
            bars,
            "X-0",
        )
        row = {
            "sample_id": sp["sample_id"],
            "role": sp["role"],
            "sym": sym,
            "tf": tf,
            "bar_open_ts": ts,
            "bar_time": bars[idx].get("source_time", ""),
            "side": side,
            "entry_p": round(entry_p, 2),
            "sl_p": round(sl_p, 2),
            "risk": round(risk, 2),
            "sim_x0_net2_r": sim_x0["net_2tick_r"],
            "note": sp["note"],
            **feats,
        }
        if "alt_pair_35_60" in sp:
            alt_f = compute_h15_and_h06_h08_features(
                prep, idx, side, risk, gear=sp["gear"], explicit_pair=sp["alt_pair_35_60"]
            )
            row["alt_pair_MA35_MA60"] = {
                "s_carrier_1": alt_f["s_carrier_1"],
                "min_pb_slope_fast": alt_f["min_pb_slope_fast"],
                "post_trough_d2_pos": alt_f["post_trough_d2_pos"],
                "spread_now_atr": alt_f["spread_now_atr"],
                "stiffness_5": alt_f["stiffness_5"],
                "buffer_change": alt_f["buffer_change"],
                "v1_5_all_veto": alt_f["v1_5_all_veto"],
            }
        out_cases.append(row)
    return out_cases


# ==============================================================================
# 5. 全套池评估流水线（Step 1 ~ Step 8）
# ==============================================================================
def run_full_pool_analysis(
    pool_name: str,
    k1_trades: list[dict[str, Any]],
    all_signals: list[dict[str, Any]],
    is_single_tf_pool: bool,
) -> dict[str, Any]:
    """对单个评估池（Run 48 / P-G120 / Single:10m）完整运行 Step 1 ~ Step 7。"""
    base_metrics = core.compute_comprehensive_metrics(k1_trades)
    base_bucket = summarize_trade_bucket(k1_trades, f"{pool_name}_Baseline")

    # Step 1 & Step 2 & Step 3: 四个连续变量的五分位表与单调性门禁
    q_tc = compute_quintile_analysis(k1_trades, "tc", worst_side="Q5", has_unrestricted=False)
    q_room_r = compute_quintile_analysis(k1_trades, "room_r", worst_side="Q1", has_unrestricted=True)
    q_room_atr = compute_quintile_analysis(k1_trades, "room_atr", worst_side="Q1", has_unrestricted=True)
    q_stiff = compute_quintile_analysis(k1_trades, "stiffness_5", worst_side="Q1", has_unrestricted=False)
    q_buf_q1 = compute_quintile_analysis(k1_trades, "buffer_change", worst_side="Q1", has_unrestricted=False)
    q_buf_q5 = compute_quintile_analysis(k1_trades, "buffer_change", worst_side="Q5", has_unrestricted=False)

    # 事先定死的最差 20% 门槛
    tc_cut_q5 = float(q_tc["pre_fixed_20pct_cutoff"])
    room_r_cut_q1_rest = float(q_room_r["pre_fixed_20pct_cutoff"])
    # 同时计算在全样本（含不受限视为 +inf）中排最差 20% 的 Room_R 门槛
    all_rooms_sorted = sorted(float(t["room_r"]) if t["room_r"] is not None else 1e9 for t in k1_trades)
    room_r_cut_all20 = float(all_rooms_sorted[len(all_rooms_sorted) // 5 - 1]) if len(all_rooms_sorted) >= 5 else room_r_cut_q1_rest
    stiff_cut_q1 = float(q_stiff["pre_fixed_20pct_cutoff"])
    buf_cut_q1 = float(q_buf_q1["pre_fixed_20pct_cutoff"])
    buf_cut_q5 = float(q_buf_q5["pre_fixed_20pct_cutoff"])

    # Step 4: 版本 1（5 个子版本）与版本 2（4 个连续变量最差五分位门槛）逐笔配对与组合重排检验
    veto_defs = [
        ("V1_1_CarrierSlope", "版本1-①: 载体单根斜率 < 0.10 ATR/根", lambda t: bool(t["v1_1_veto"])),
        ("V1_2_PullbackBend", "版本1-②: 快线回调最低斜率 < -0.06 或触底后二阶导 <= 0", lambda t: bool(t["v1_2_veto"])),
        ("V1_3_Spread050", "版本1-③: 快慢线间距 < 0.50 ATR", lambda t: bool(t["v1_3_veto"])),
        ("V1_4_ExhaustBar", "版本1-④: 入场 K 实体 >= 1.8 ATR 且逆向影线比 < 0.08", lambda t: bool(t["v1_4_veto"])),
        ("V1_5_CombinedAll", "版本1-⑤: ①+②+③+④ 四条合用", lambda t: bool(t["v1_5_all_veto"])),
        ("V2_a_TC_Worst20_Q5", f"版本2-a: TC 最差五分位 Q5 (TC >= {tc_cut_q5:.4f})", lambda t, c=tc_cut_q5: float(t["tc"]) >= c),
        (
            "V2_b_RoomR_RestQ1",
            f"版本2-b: Room_R 受限组最差五分位 Q1 (Room_R <= {room_r_cut_q1_rest:.4f})",
            lambda t, c=room_r_cut_q1_rest: (t["room_r"] is not None) and (float(t["room_r"]) <= c),
        ),
        (
            "V2_b_RoomR_All20",
            f"版本2-b(全池20%): Room_R 全池最差五分之一 (Room_R <= {room_r_cut_all20:.4f})",
            lambda t, c=room_r_cut_all20: (t["room_r"] is not None) and (float(t["room_r"]) <= c),
        ),
        ("V2_c_Stiff_Worst20_Q1", f"版本2-c: 载体刚度最差五分位 Q1 (Stiffness <= {stiff_cut_q1:.4f})", lambda t, c=stiff_cut_q1: float(t["stiffness_5"]) <= c),
        ("V2_d_BufChg_Worst20_Q1", f"版本2-d(Q1缩口): 缓冲变化 Q1 (Buffer_Change <= {buf_cut_q1:.4f})", lambda t, c=buf_cut_q1: float(t["buffer_change"]) <= c),
        ("V2_d_BufChg_Worst20_Q5", f"版本2-d(Q5张口): 缓冲变化 Q5 (Buffer_Change >= {buf_cut_q5:.4f})", lambda t, c=buf_cut_q5: float(t["buffer_change"]) >= c),
    ]

    veto_results: dict[str, Any] = {}
    veto_fn_map: dict[str, Any] = {}
    for vid, vdesc, vfn in veto_defs:
        veto_fn_map[vid] = vfn
        veto_results[vid] = evaluate_paired_veto_and_portfolio(
            k1_trades,
            all_signals,
            vfn,
            vid,
            vdesc,
            is_single_tf_pool=is_single_tf_pool,
            base_metrics_cache=base_metrics,
        )

    # Step 5: TC × Room_R 二维交叉表
    cross_tab = compute_tc_x_room_cross_table(k1_trades)

    # Step 6: 与 H-06 / H-08 重合度与相关性
    h06_h08_overlap = compute_h06_h08_overlap(k1_trades, veto_fn_map)

    # 配对分布统计 (MA5/10 vs MA10/20 vs MA20/35)
    pair_dist: dict[str, Any] = {}
    for pl in ("MA5/MA10", "MA10/MA20", "MA20/MA35"):
        sub_p = [t for t in k1_trades if t.get("pair_label") == pl]
        pair_dist[pl] = summarize_trade_bucket(sub_p, pl)

    return {
        "pool_name": pool_name,
        "baseline_summary": base_bucket,
        "baseline_portfolio_metrics": {
            "n": base_metrics["n"],
            "net_1tick_tot_r": round(sum(float(t["net1_r"]) for t in k1_trades), 2),
            "net_2tick_tot_r": round(float(base_metrics["net2t_sum_r"]), 2),
            "daily_mtm_dd_net2t_r": round(float(base_metrics["mtm_dd_net2"]), 2),
        },
        "ma_pair_distribution": pair_dist,
        "step1_to_3_quintiles": {
            "TC": q_tc,
            "Room_R": q_room_r,
            "Room_ATR": q_room_atr,
            "Stiffness": q_stiff,
            "Buffer_Change_Q1": q_buf_q1,
            "Buffer_Change_Q5": q_buf_q5,
        },
        "step4_veto_tests": veto_results,
        "step5_tc_x_room_cross_tab": cross_tab,
        "step6_h06_h08_overlap": h06_h08_overlap,
    }


# ==============================================================================
# 6. 零前视自检（锚定截断 + 负向变异 shift_lookahead=+2）
# ==============================================================================
def run_causality_audit(
    sample_trades: list[dict[str, Any]],
    micro_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]],
) -> dict[str, Any]:
    """对前 60 笔交易运行锚定截断检验（截断 bars[:entry_idx+1] 重算全部 H-15 版本 1 & 版本 2 特征）
    与负向变异检验（shift_lookahead=+2）。
    """
    keys_to_check = (
        "p_fast",
        "p_carrier",
        "s_carrier_1",
        "min_pb_slope_fast",
        "post_trough_d2_pos",
        "spread_now_atr",
        "body_atr",
        "adv_wick_ratio",
        "v1_1_veto",
        "v1_2_veto",
        "v1_3_veto",
        "v1_4_veto",
        "v1_5_all_veto",
        "tc",
        "room_r",
        "stiffness_5",
        "buffer_change",
        "eh06_veto",
        "eh08_veto",
    )
    anchor_diffs = 0
    mutation_diffs = 0
    checked = 0

    for tr in sample_trades[:60]:
        sym = tr["sym"]
        mic_tf = tr["micro_tf"]
        idx_m = int(tr["entry_idx"])
        side = int(tr["side"])
        risk = float(tr["risk"])
        gear = tr.get("gear")
        bars_full, prep_full = micro_cache[(sym, mic_tf)]

        # 1. 锚定截断：仅保留 bars_full[:idx_m + 1]
        bars_trunc = bars_full[: idx_m + 1]
        prep_trunc = core.prepare_series(bars_trunc, include_long_mas=True)
        core.ensure_long_mas(prep_trunc, (120, 168, 300, 600))
        f_trunc = compute_h15_and_h06_h08_features(prep_trunc, idx_m, side, risk, gear=gear, shift_lookahead=0)

        for k in keys_to_check:
            if tr.get(k) != f_trunc.get(k):
                anchor_diffs += 1
                break

        # 2. 负向变异：偷看未来 2 根 K 线 (shift_lookahead = +2)
        f_mut = compute_h15_and_h06_h08_features(prep_full, idx_m, side, risk, gear=gear, shift_lookahead=2)
        if any(tr.get(k) != f_mut.get(k) for k in keys_to_check):
            mutation_diffs += 1

        checked += 1

    return {
        "checked_trades": checked,
        "anchored_truncation_diffs": anchor_diffs,
        "negative_mutation_shift2_diffs": mutation_diffs,
        "status": "PASS" if (anchor_diffs == 0 and mutation_diffs > 0) else "FAIL",
    }


def main() -> None:
    t0 = time.time()
    print(f"[Run 73] Starting H-15 Version 1 & Version 2 full evaluation (DATA_CUTOFF={DATA_CUTOFF})...")

    # ------------------------------------------------------------------
    # A. 5 个正反例样本精确核验
    # ------------------------------------------------------------------
    five_cases = evaluate_five_reference_cases()
    print("[Run 73] 5 reference cases evaluated.")

    # ------------------------------------------------------------------
    # B. 构建 Run 48 主干信号池 (1,791 K=1 笔 & 2,907 全信号池)
    # ------------------------------------------------------------------
    run48_all_x0: list[dict[str, Any]] = []
    run48_all_xch3: list[dict[str, Any]] = []
    micro_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]] = {}

    for sym, cn_name, tick_size in core.UNIVERSE_INSTRUMENTS:
        for mac_tf, mic_tf in core.LIVE_5_FRACTAL_PAIRS:
            exec_mac, ds_mic, p_mac, p_mic, m_map, _ = core.load_pair_data(
                sym, mac_tf, mic_tf, data_cutoff=DATA_CUTOFF
            )
            core.ensure_long_mas(p_mic, (120, 168, 300, 600))
            if (sym, mic_tf) not in micro_cache:
                micro_cache[(sym, mic_tf)] = (ds_mic, p_mic)

            sigs, _ = core.generate_d3_minimal_combo_signals(
                p_mac,
                p_mic,
                exec_mac,
                ds_mic,
                m_map,
                mac_tf,
                mic_tf,
                symbol=sym,
                exclude_counter_river=True,
                small_min_stop_ticks=14.0,
            )
            batch_x0: list[dict[str, Any]] = []
            batch_xch3: list[dict[str, Any]] = []
            for s in sigs:
                feats = compute_h15_and_h06_h08_features(
                    p_mic, int(s["entry_idx"]), int(s["side"]), float(s["risk"]), gear=None
                )
                s_enriched = dict(s)
                s_enriched.update(feats)

                tr_x0 = simulate_exit_mode(s_enriched, p_mic, ds_mic, "X-0")
                attach_atr_returns(tr_x0)
                batch_x0.append(tr_x0)

                tr_xch3 = simulate_exit_mode(s_enriched, p_mic, ds_mic, "X-CH3")
                attach_atr_returns(tr_xch3)
                batch_xch3.append(tr_xch3)

            run48_all_x0.extend(batch_x0)
            run48_all_xch3.extend(batch_xch3)

    run48_k1_x0, _ = core.filter_risk_budget_portfolio(
        run48_all_x0, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    run48_k1_xch3, _ = core.filter_risk_budget_portfolio(
        run48_all_xch3, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    print(f"[Run 73] Run 48 loaded: all_sigs={len(run48_all_x0)}, K1_X0={len(run48_k1_x0)}, K1_XCH3={len(run48_k1_xch3)}")

    # ------------------------------------------------------------------
    # C. 构建 P-G120 (120m 单图三档齿轮, 3,163 K=1 笔) 与 Single:10m (Stop>=14t, 1,829 K=1 笔)
    # ------------------------------------------------------------------
    pg120_all_x0: list[dict[str, Any]] = []
    pg120_all_xch3: list[dict[str, Any]] = []
    s10m_all_xch3: list[dict[str, Any]] = []
    s10m_all_x0: list[dict[str, Any]] = []

    for sym, cn_name, tick_size in core.UNIVERSE_INSTRUMENTS:
        # 1) 120m
        bars_120 = core.load_bars(sym, "120m", data_cutoff=DATA_CUTOFF)
        prep_120 = core.prepare_series(bars_120, include_long_mas=True)
        core.ensure_long_mas(prep_120, (120, 168, 300, 600))
        micro_cache[(sym, "120m")] = (bars_120, prep_120)
        sigs_120 = generate_single_chart_gear_signals(prep_120, bars_120, "120m", sym, cn_name, tick_size)
        for s in sigs_120:
            feats = compute_h15_and_h06_h08_features(
                prep_120, int(s["entry_idx"]), int(s["side"]), float(s["risk"]), gear=int(s["gear"])
            )
            s_en = dict(s)
            s_en.update(feats)

            tr_x0 = simulate_exit_mode(s_en, prep_120, bars_120, "X-0")
            attach_atr_returns(tr_x0)
            pg120_all_x0.append(tr_x0)

            tr_xch3 = simulate_exit_mode(s_en, prep_120, bars_120, "X-CH3")
            attach_atr_returns(tr_xch3)
            pg120_all_xch3.append(tr_xch3)

        # 2) 10m (Stop >= 14t, 参考池)
        bars_10 = core.load_bars(sym, "10m", data_cutoff=DATA_CUTOFF)
        prep_10 = core.prepare_series(bars_10, include_long_mas=True)
        core.ensure_long_mas(prep_10, (120, 168, 300, 600))
        micro_cache[(sym, "10m")] = (bars_10, prep_10)
        sigs_10 = generate_single_chart_gear_signals(prep_10, bars_10, "10m", sym, cn_name, tick_size)
        for s in sigs_10:
            if float(s["stop_ticks"]) < 14.0 - 1e-9:
                continue
            feats = compute_h15_and_h06_h08_features(
                prep_10, int(s["entry_idx"]), int(s["side"]), float(s["risk"]), gear=int(s["gear"])
            )
            s_en = dict(s)
            s_en.update(feats)

            tr_xch3 = simulate_exit_mode(s_en, prep_10, bars_10, "X-CH3")
            attach_atr_returns(tr_xch3)
            s10m_all_xch3.append(tr_xch3)

            tr_x0 = simulate_exit_mode(s_en, prep_10, bars_10, "X-0")
            attach_atr_returns(tr_x0)
            s10m_all_x0.append(tr_x0)

    pg120_k1_x0, _ = core.filter_risk_budget_portfolio(
        pg120_all_x0, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
    )
    pg120_k1_xch3, _ = core.filter_risk_budget_portfolio(
        pg120_all_xch3, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
    )
    s10m_k1_xch3, _ = core.filter_risk_budget_portfolio(
        s10m_all_xch3, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
    )
    s10m_k1_x0, _ = core.filter_risk_budget_portfolio(
        s10m_all_x0, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
    )
    print(
        f"[Run 73] P-G120 loaded: K1_X0={len(pg120_k1_x0)}, K1_XCH3={len(pg120_k1_xch3)} | "
        f"Single:10m (Stop>=14t) loaded: K1_XCH3={len(s10m_k1_xch3)}, K1_X0={len(s10m_k1_x0)}"
    )

    # ------------------------------------------------------------------
    # D. 对各池执行 Step 1 ~ Step 7 全套分析
    # ------------------------------------------------------------------
    res_run48_k1_x0 = run_full_pool_analysis("Run48_K1_X0", run48_k1_x0, run48_all_x0, is_single_tf_pool=False)
    res_run48_allsigs_x0 = run_full_pool_analysis("Run48_AllSigs_X0", run48_all_x0, run48_all_x0, is_single_tf_pool=False)
    res_pg120_k1_x0 = run_full_pool_analysis("PG120_K1_X0", pg120_k1_x0, pg120_all_x0, is_single_tf_pool=True)
    res_pg120_k1_xch3 = run_full_pool_analysis("PG120_K1_XCH3", pg120_k1_xch3, pg120_all_xch3, is_single_tf_pool=True)
    res_s10m_k1_xch3 = run_full_pool_analysis("Single10m_Stop14t_K1_XCH3_Ref", s10m_k1_xch3, s10m_all_xch3, is_single_tf_pool=True)
    res_s10m_k1_x0 = run_full_pool_analysis("Single10m_Stop14t_K1_X0_Ref", s10m_k1_x0, s10m_all_x0, is_single_tf_pool=True)

    # ------------------------------------------------------------------
    # E. Step 8: 零前视自检与版本总数登记
    # ------------------------------------------------------------------
    causality_check = run_causality_audit(run48_k1_x0[:30] + pg120_k1_x0[:30], micro_cache)

    version_accounting = {
        "version_1_variants_count": 5,
        "version_1_variants": [
            "V1_1_CarrierSlope (s_car >= 0.10)",
            "V1_2_PullbackBend (min_pb_slope >= -0.06 & post-trough d2 > 0)",
            "V1_3_Spread050 (spread >= 0.50 ATR)",
            "V1_4_ExhaustBar (veto body >= 1.8 ATR & wick < 0.08)",
            "V1_5_CombinedAll (①+②+③+④ combined)",
        ],
        "version_2_variables_count": 4,
        "version_2_variables": [
            "a. TC (拐头集中度, k=5 fixed)",
            "b. Room_R (头顶最近逆向大均线距离 / 止损距离, 不受限单列)",
            "c. Stiffness (载体 5 根斜率 / ATR)",
            "d. Buffer_Change (快慢线间距 / ATR 入场减 5 根前)",
        ],
        "main_pools_count": 2,
        "main_pools": ["Run 48 (K=1 1,791 trades / AllSigs 2,907)", "P-G120 (K=1 3,163 trades under X-0 & X-CH3)"],
        "reference_pools": ["Single:10m (Stop>=14t, K=1 1,829 trades under X-CH3 & X-0)"],
        "total_main_tests": 5 * 2 + 4 * 2,
        "holm_bonferroni_alpha005_z_threshold_18tests": round(float(2.89), 2),
    }

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": 73,
        "run_name": "2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity",
        "data_cutoff": DATA_CUTOFF,
        "card_cutoff": CARD_CUTOFF,
        "core_manifest": core.build_core_manifest(),
        "elapsed_sec": elapsed,
        "version_accounting": version_accounting,
        "causality_audit": causality_check,
        "five_reference_cases": five_cases,
        "pools": {
            "Run48_K1_X0": res_run48_k1_x0,
            "Run48_AllSigs_X0": res_run48_allsigs_x0,
            "PG120_K1_X0": res_pg120_k1_x0,
            "PG120_K1_XCH3": res_pg120_k1_xch3,
            "Single10m_Stop14t_K1_XCH3_Ref": res_s10m_k1_xch3,
            "Single10m_Stop14t_K1_X0_Ref": res_s10m_k1_x0,
        },
    }

    out_json = OUT_DIR / "results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 73] Saved {out_json} in {elapsed}s.")


if __name__ == "__main__":
    main()
