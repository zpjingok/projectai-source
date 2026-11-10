#!/usr/bin/env python3
"""
Run 56: 单图 10 均线三档齿轮 (Gear 1 MA10 / Gear 2 MA20 / Gear 3 MA35) 全周期 (1m ~ 20d) 单变量消融与跨级下钻验证
====================================================================================================================
严格遵循 AGENTS.md 工程与科学铁律：
1. 100% 物理自包含：内联全部均线计算、信号生成、X2_stag48_unlim_runner 离场模拟与 Safe_Pyramiding 账户引擎，零跨 Run 动态导入。
2. 17 个漏识别样本 (STR-V2-0012 / S-0321 ~ S-0338，不含 S-0327) 逐笔召回与病因核验：
   - 对比现役 Run 48 基线 vs 单图三档齿轮阶梯 (G2 -> G2+G3 -> G1+G2+G3 -> Loose_17of17)。
3. 单变量递进消融阶梯 (Single-Variable Ablation Ladder，锁死完全相同的 X2 离场规则、stop_ticks>=14 与逆大河过滤)：
   - SC_G2_MA20       : 仅开启二档 (pb=[3,5,10] -> ctx=[20,35,60] + 顺/非逆大河 MA120/168/300/600)，放宽起跳前 open_dist <= 1.65 ATR
   - SC_G23_MA20_35   : 二档 + 三档 (新增 pb=[3,5,10,20] -> ctx=[35,60,120]，捕获 MA10/20 弯曲回踩 MA35 的深载体图形)
   - SC_G123_All3Gears: 一档 + 二档 + 三档 (新增 pb=[3,5] -> ctx=[10,20,35,60]，捕获极强快趋势回踩 MA10 图形)
   - SC_G123_Loose17  : [反过拟合对照] 为强行迁就 S-0322/S-0326 两个边界样本而放宽 open_dist<=1.80 与首浪斜率门槛，检验是否引入噪声
4. 全周期无边界分形扫描 (5m / 10m / 15m / 30m / 60m / 120m / 240m / 1d / 2d / 4d / 5d / 8d / 20d) 与双模执行对比：
   - 模式 A (中小周期 10m~120m 本图直入，配小周期 stop_ticks >= 14)
   - 模式 B (超大周期 240m / 1d / 2d / 4d / 5d / 8d / 20d 本图直入 vs 作为战略触发提示下钻至 15m/30m/60m 同构齿轮入场)
   - 模式 C (与现役 Run 48 S3 实盘基线的独立增量对比、剔除标注样本涉及品种后的样本外检验、P1/P2/P3 时间切分与 Cluster-SE)
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT))

import data_adapter  # noqa: E402
from e08_backtest.engine import prepare_series as _engine_prepare_series  # noqa: E402

CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())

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

# S-0321..S-0338 涉及的 7 个期货品种，其余 8 个品种作为 100% 跨品种盲测样本外 (OOS_Unseen_8Syms)
SAMPLE_TRAIN_CODES = {"CFFEX.IM", "DCE.p", "SHFE.sn", "GFEX.lc", "CZCE.SH", "SHFE.ni", "CZCE.SA", "INE.sc"}

TF_SECONDS: dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
    "4d": 345600,
    "5d": 432000,
    "8d": 691200,
    "20d": 1728000,
}

ALL_SCAN_TFS = ["5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "5d", "8d", "20d"]
DIRECT_SWING_TFS = ["120m", "60m", "30m", "15m", "10m"]
ULTRA_MACRO_TFS = ["240m", "1d", "2d", "4d", "5d", "8d", "20d"]

SAMPLES_DIR = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
SAMPLE_IDS = [
    "S-0321", "S-0322", "S-0323", "S-0324", "S-0325", "S-0326",
    "S-0328", "S-0329", "S-0330", "S-0331", "S-0332", "S-0333",
    "S-0334", "S-0335", "S-0336", "S-0337", "S-0338",
]


def period_of(ts: int) -> str:
    return "P1_pre2025-06" if ts < CUT_2025_06 else ("P2_2025-06~2026-07" if ts < CUT_2026_07 else "P3_post2026-07")


def ensure_10mas(prep: dict[str, Any], periods: tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)) -> None:
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        if p in M and len(M[p]) == n and prep.get(f"_v56_clean_{p}"):
            continue
        arr: list[float | None] = [None] * n
        w: list[float] = []
        s = 0.0
        for i in range(n):
            if not valid[i] or resets[i]:
                w.clear()
                s = 0.0
                if not valid[i]:
                    continue
            c = C[i]
            w.append(c)
            s += c
            if len(w) > p:
                s -= w.pop(0)
            if len(w) == p:
                arr[i] = s / p
        M[p] = arr
        prep[f"_v56_clean_{p}"] = True


def prepare_series(bars: list[dict[str, Any]]) -> dict[str, Any]:
    prep = _engine_prepare_series(bars)
    ensure_10mas(prep)
    prep["_bars"] = bars
    return prep


def true_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 6) -> tuple[int, float] | None:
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


def check_gear_turn_sync(M: dict[int, list[float | None]], idx: int, side: int, pb_ps: tuple[int, ...], min_depth: float = 0.22) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_ps:
        b = true_local_bend(M[p], idx, side, lookback=6)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= 3)
        if synced >= 2:
            m3_now, m3_prev = M[3][idx], M[3][idx - 1]
            m5_now, m5_prev = M[5][idx], M[5][idx - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
    """单图内实时计算超宏观大河 (MA120 / MA168 / MA300 / MA600) 状态，零跨周期延迟。"""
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


def eval_single_chart_gear(
    prep: dict[str, Any],
    idx: int,
    side: int,
    gear: int,
    loose_mode: bool = False,
) -> tuple[bool, dict[str, Any]]:
    """
    单图 10 均线三档齿轮算子 (Gear 1 MA10 / Gear 2 MA20 / Gear 3 MA35)：
      - Gear 1 (快趋势档): pb_core=(3, 5), ctx=(10, 20, 35)
      - Gear 2 (标准波段档): pb_core=(3, 5, 10), ctx=(20, 35, 60)
      - Gear 3 (深回踩载体档): pb_core=(3, 5, 10, 20), ctx=(35, 60, 120)
    """
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if idx < 42 or not prep["valid"][idx]:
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

    # Gear 3 兼容：当超大均线 MA60/120 尚未跟上或数据不足（如多日线/节后跳空），但 MA20 > MA35 且 MA35 强斜率托底，而 MA10/20 回踩向 MA35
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

    c2_aligned = False
    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True

    steep_c0_thr = 0.38 if loose_mode else 0.45
    steep_c1_thr = 0.18 if loose_mode else 0.25
    if not c2_aligned and not (slp3_c0 >= steep_c0_thr and slp5_c1 >= steep_c1_thr):
        return False, {"reason": "C1_c2_nor_steep"}

    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False, {"reason": "C1_slope"}

    max_contract = 0.20 if loose_mode else 0.05
    if d_c0_c1_now < d_c0_c1_prev3 - max_contract:
        return False, {"reason": "C1_contracting"}

    # 横盘防震荡：过去 14 根内 c0 与 floor_ma_p 交叉次数 <= 1
    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False, {"reason": "C1_chop"}

    # 单图大河逆风硬过滤 (MA120/168/300)
    rv_state = compute_single_chart_river_state(prep, idx, side)
    if rv_state == "counter_river_headwind":
        return False, {"reason": "C1_counter_river"}

    # 2. C2 & C3: 回踩触碰有界 + 起跳前距离 + 快线共振拐头/压缩突破
    om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
    open_dist_c0 = side * (om - m_c0) / at
    close_dist_c0 = side * (cm - m_c0) / at
    ext_adv = lm if side > 0 else hm

    max_touch = 1.60 if loose_mode else 1.40
    max_open = 1.80 if loose_mode else 1.65
    max_close = 3.20 if loose_mode else 3.00

    touch_ok = any(
        side * ((L[k] if side > 0 else H[k]) - M[c0][k]) <= max_touch * at
        for k in range(max(0, idx - 3), idx + 1)
    )
    floor_ok = (side * (cm - M[floor_ma_p][idx]) >= 0.0) and (side * (ext_adv - M[floor_ma_p][idx]) >= -0.35 * at)
    dist_ok = (-0.35 <= open_dist_c0 <= max_open) and (0.05 <= close_dist_c0 <= max_close)
    if not (touch_ok and floor_ok and dist_ok):
        return False, {"reason": "C2_dist_touch"}

    pb_vals = [M[p][idx] for p in pb_core]
    pb_spread = (max(pb_vals) - min(pb_vals)) / at
    slp1_m3 = side * (M[3][idx] - M[3][idx - 1]) / at
    slp1_m5 = side * (M[5][idx] - M[5][idx - 1]) / at
    body = side * (cm - om) / at
    candle_dir = (cm > om and cm >= max(pb_vals)) if side > 0 else (cm < om and cm <= min(pb_vals))

    trig_sync = (pb_spread <= 1.00) and check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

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
        "open_dist_c0": round(open_dist_c0, 3),
        "close_dist_c0": round(close_dist_c0, 3),
        "body_atr": round(body, 3),
        "river_state": rv_state,
    }


def generate_single_chart_signals(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    tick_size: float,
    enabled_gears: tuple[int, ...] = (2, 3, 1),
    loose_mode: bool = False,
) -> list[dict[str, Any]]:
    """在单张图上扫描三档均线齿轮信号（含 6 根 K 线同图冷却期，零前瞻）。"""
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    trades: list[dict[str, Any]] = []
    last_idx = -999

    for idx in range(65, n - 1):
        if idx - last_idx < 6:
            continue
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0:
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm:
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue

        matched_info = None
        # 优先匹配标准二档 (MA20)，其次三档 (MA35)，最后快趋势一档 (MA10)
        for g in enabled_gears:
            ok, info = eval_single_chart_gear(prep, idx, side, g, loose_mode=loose_mode)
            if ok:
                matched_info = info
                break

        if matched_info is not None:
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = cm
            sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * at)
            last_idx = idx
            trades.append({
                "side": side,
                "entry_idx": idx,
                "entry_ts": bars[idx]["time"],
                "entry_time": bars[idx].get("source_time", ""),
                "entry_p": entry_p,
                "risk": risk,
                "pair": f"Single:{tf}",
                "micro_tf": tf,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
                "open_dist_c0": matched_info["open_dist_c0"],
                "close_dist_c0": matched_info["close_dist_c0"],
                "river_state": matched_info["river_state"],
            })

    return trades


def simulate_exit_x2(
    tr: dict[str, Any],
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    max_bars: int = 48,
) -> dict[str, Any]:
    """与 Run 48 simulate_exit_v46 (X2_stag48_unlim_runner, causal_ohlc) 100% 逐行一致。"""
    O_m, H_m, L_m, C_m = prep["O"], prep["H"], prep["L"], prep["C"]
    M_m = prep["M"]
    valid_m = prep["valid"]
    n_micro = prep["n"]

    side = tr["side"]
    entry_idx = tr["entry_idx"]
    entry_p = tr["entry_p"]
    risk = tr["risk"]
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    end_idx = min(entry_idx + 9999, n_micro - 1)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0
    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = leg2_sl_p if leg1_closed else sl_p

        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        m5_c, m20_c = M_m[5][cur_i], M_m[20][cur_i]
        brk_ma20 = False
        if m5_c is not None and m20_c is not None:
            brk_ma20 = (cm > m20_c and m5_c > m20_c) if side == -1 else (cm < m20_c and m5_c < m20_c)

        if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
            final_exit_p = cm
            final_exit_idx = cur_i
            exit_reason = "leg2_ma20_cross"
            break

        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 2.0 * risk:
            b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
            new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

        if new_leg2_sl != leg2_sl_p:
            if breakeven_idx is None and ((side == -1 and new_leg2_sl <= entry_p) or (side == 1 and new_leg2_sl >= entry_p)):
                breakeven_idx = cur_i
            post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
            if (side == -1 and post_peak_adv >= new_leg2_sl) or (side == 1 and post_peak_adv <= new_leg2_sl):
                final_exit_p = new_leg2_sl
                final_exit_idx = cur_i
                exit_reason = "sl_intrabar_retrace"
                break
        leg2_sl_p = new_leg2_sl

        final_exit_p = cm
        final_exit_idx = cur_i
        if not leg1_closed:
            leg1_exit_p = cm
            if (cur_i - entry_idx) >= max_bars:
                exit_reason = f"stagnant_no2r_{max_bars}"
                break

    r1 = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
    r2 = ((entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)) / risk
    total_r = 0.5 * r1 + 0.5 * r2

    return {
        **tr,
        "ret_r": round(total_r, 4),
        "best_fav_r": round(best_fav / risk, 3),
        "exit_idx": final_exit_idx,
        "exit_ts": bars[final_exit_idx]["time"],
        "exit_time": bars[final_exit_idx].get("source_time", ""),
        "breakeven_idx": breakeven_idx,
        "breakeven_ts": bars[breakeven_idx]["time"] if breakeven_idx is not None else None,
        "exit_reason": exit_reason,
    }


def stats(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "sum": 0.0, "mean": 0.0, "se": 0.0, "median": 0.0, "win_rate": 0.0}
    s = sum(vals)
    m = s / n
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else 0.0
    sv = sorted(vals)
    med = sv[n // 2] if n % 2 == 1 else 0.5 * (sv[n // 2 - 1] + sv[n // 2])
    wr = sum(1 for v in vals if v > 0) / n
    return {
        "n": n,
        "sum": round(s, 2),
        "mean": round(m, 3),
        "se": round(se, 3),
        "median": round(med, 3),
        "win_rate": round(wr, 3),
    }


def filter_safe_pyramiding_per_symbol(sims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按品种独立执行 Safe_Pyramiding（所有在途旧单完成 +2R 保本提档后才允许开新单，按收盘时间戳排序）。"""
    tf_prio = {"240m": 0, "120m": 1, "60m": 2, "30m": 3, "15m": 4, "10m": 5, "5m": 6}
    acc: list[dict[str, Any]] = []
    for code in sorted({t["code"] for t in sims}):
        sub = sorted(
            [t for t in sims if t["code"] == code],
            key=lambda x: (x["entry_close_ts"], tf_prio.get(x["micro_tf"], 9), x.get("gear", 2)),
        )
        active: list[dict[str, Any]] = []
        for st in sub:
            e_ts = st["entry_close_ts"]
            active = [o for o in active if o["exit_close_ts"] >= e_ts]
            if all(o["breakeven_close_ts"] is not None and o["breakeven_close_ts"] < e_ts for o in active):
                acc.append(st)
                active.append(st)
    return acc


def acct_metrics_with_cluster_se(trades: list[dict[str, Any]], key: str = "net_r") -> dict[str, Any]:
    rs = [float(t[key]) for t in trades]
    st = stats(rs)
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda x: (x["exit_close_ts"], x["entry_close_ts"])):
        eq += float(t[key])
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    st["maxDD_R"] = round(dd, 2)

    n = len(trades)
    if n > 1:
        clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
        for t in trades:
            dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
            iso_y, iso_w, _ = dt_obj.isocalendar()
            clusters[(t["code"], f"{iso_y}-W{iso_w:02d}")].append(float(t[key]))
        G = len(clusters)
        if G > 1:
            mu = st["mean"]
            sum_sq = sum((sum(vals) - len(vals) * mu) ** 2 for vals in clusters.values())
            st["cluster_se"] = round(math.sqrt((G / (G - 1)) * sum_sq / (n * n)), 3)
            st["cluster_sum_se"] = round(math.sqrt((G / (G - 1)) * sum_sq), 2)
        else:
            st["cluster_se"] = st["se"]
            st["cluster_sum_se"] = round(st["se"] * n, 2)
    else:
        st["cluster_se"] = 0.0
        st["cluster_sum_se"] = 0.0
    return st


def evaluate_17_samples() -> dict[str, Any]:
    """逐个核验 STR-V2-0012 的 17 个漏识别样本 (S-0321..S-0338) 在各阶梯下的精确召回情况。"""
    sample_rows: list[dict[str, Any]] = []
    ladders = [
        ("G2_MA20_Only", (2,), False),
        ("G23_MA20_35", (2, 3), False),
        ("G123_Strict_3Gears", (2, 3, 1), False),
        ("G123_Loose_17of17", (2, 3, 1), True),
    ]
    recall_counts = {name: 0 for name, _, _ in ladders}

    for sid in SAMPLE_IDS:
        s_doc = json.loads((SAMPLES_DIR / f"{sid}.json").read_text())
        sp = s_doc.get("snapshot_path")
        raw_b = None
        if sp and (ROOT / sp).exists():
            d_snap = json.loads((ROOT / sp).read_text())
            if d_snap.get("bars"):
                raw_b = d_snap["bars"]
        if raw_b is None:
            cid = s_doc["contract_id"]
            sym = cid.split(":", 1)[-1]
            raw_b = data_adapter.bars(ROOT, sym, s_doc["timeframe"], contract_id=cid, copy_result=False)["bars"]
        bars = [b for b in raw_b if b.get("is_complete", True)]

        prep = prepare_series(bars)
        side = 1 if s_doc.get("direction") == "long" else -1
        segs = s_doc.get("ma_segments", [])
        min_p = min(s["period"] for s in segs)
        short_segs = [s for s in segs if s["period"] in (min_p, min_p + 2, 3, 5, 10)]
        st = min(s["start_time"] for s in short_segs)
        et = max(s["end_time"] for s in short_segs)
        idxs = [i for i, b in enumerate(bars) if st <= b["time"] <= et]

        row: dict[str, Any] = {
            "sample_id": sid,
            "symbol": s_doc["contract_id"].split(":", 1)[-1],
            "timeframe": s_doc["timeframe"],
            "direction": s_doc["direction"],
            "drawn_mas": sorted({s["period"] for s in segs}),
            "hits_by_ladder": {},
        }
        for lname, gears, loose in ladders:
            hits = []
            for i in idxs:
                for g in gears:
                    ok, info = eval_single_chart_gear(prep, i, side, g, loose_mode=loose)
                    if ok:
                        hits.append({
                            "time": bars[i].get("source_time", "")[:16],
                            "branch": info["branch"],
                            "open_dist": info["open_dist_c0"],
                            "close_dist": info["close_dist_c0"],
                        })
                        break
            row["hits_by_ladder"][lname] = hits
            if hits:
                recall_counts[lname] += 1
        sample_rows.append(row)

    return {
        "total_samples": len(SAMPLE_IDS),
        "recall_counts": recall_counts,
        "samples": sample_rows,
    }


def main() -> None:
    print("=" * 118)
    print("Run 56: 单图 10 均线三档齿轮 (G1 MA10 / G2 MA20 / G3 MA35) 全周期 (5m~20d) 单变量消融与下钻验证")
    print("=" * 118, flush=True)

    # 1. 核验 17 个用户样本的召回率
    sample_eval = evaluate_17_samples()
    print("\n【一、STR-V2-0012 17 个漏识别样本 (S-0321 ~ S-0338) 递进阶梯召回率】")
    for lname, cnt in sample_eval["recall_counts"].items():
        print(f"  - {lname:22s}: {cnt:2d} / {sample_eval['total_samples']} ({100.0 * cnt / sample_eval['total_samples']:.1f}%)")
    for r in sample_eval["samples"]:
        h_strict = r["hits_by_ladder"]["G123_Strict_3Gears"]
        h_loose = r["hits_by_ladder"]["G123_Loose_17of17"]
        first_hit = h_strict[0] if h_strict else (h_loose[0] if h_loose else None)
        status = f"Strict命中 ({first_hit['time']} {first_hit['branch']})" if h_strict else (f"Loose命中 ({first_hit['time']} {first_hit['branch']})" if h_loose else "未命中")
        print(f"    {r['sample_id']} | {r['symbol']:18s} | {r['timeframe']:4s} | {r['direction']:5s} | MA={str(r['drawn_mas']):34s} -> {status}")

    # 2. 加载 15 品种 × 全周期 (5m ~ 20d) 数据并运行单图三档齿轮阶梯
    print("\n【二、加载 15 品种 × 13 个周期 (5m ~ 20d) 并扫描单图三档齿轮信号】", flush=True)
    ablation_configs = [
        ("SC_G2_MA20_Only", (2,), False, False),
        ("SC_G23_MA20_35", (2, 3), False, False),
        ("SC_G123_Strict_3Gears", (2, 3, 1), False, False),
        ("SC_G123_Full10MA_RiverPro", (2, 3, 1), False, True),
        ("SC_G123_Loose_17of17", (2, 3, 1), True, False),
    ]

    sims_by_cfg_tf: dict[str, dict[str, list[dict[str, Any]]]] = {
        cname: defaultdict(list) for cname, _, _, _ in ablation_configs
    }
    # 缓存超大周期 (240m/1d/2d/4d/5d/8d/20d) 的趋势激活区间，用于检验“超大周期触发 -> 小级别下钻入场”
    ultra_macro_triggers: dict[str, dict[str, list[tuple[int, int, int]]]] = defaultdict(lambda: defaultdict(list))

    for code, _name, tick in UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        for tf in ALL_SCAN_TFS:
            try:
                raw_bars = data_adapter.bars(ROOT, sym, tf, contract_id=cid, copy_result=False)["bars"]
                bars = [b for b in raw_bars if b.get("is_complete", True)]
                if len(bars) < 70:
                    continue
                prep = prepare_series(bars)
            except Exception:
                continue

            sec = TF_SECONDS[tf]
            for cname, gears, loose, req_pro_river in ablation_configs:
                sigs = generate_single_chart_signals(prep, bars, tf, float(tick), enabled_gears=gears, loose_mode=loose)
                for s in sigs:
                    # 对 SC_G123_Full10MA_RiverPro：在 <=60m 周期上要求单图 MA120/168/300 顺大河排列 (all_aligned_with_river)
                    if req_pro_river and tf in ("5m", "10m", "15m", "30m", "60m") and s["river_state"] != "all_aligned_with_river":
                        continue
                    sim = simulate_exit_x2(s, prep, bars, max_bars=48)
                    net_r = sim["ret_r"] - 2.0 * float(tick) / s["risk"]
                    stop_ticks = round(s["risk"] / float(tick), 2)
                    rec = {
                        "code": code,
                        "pair": f"Single:{tf}",
                        "micro_tf": tf,
                        "side": s["side"],
                        "gear": s["gear"],
                        "branch": s["branch"],
                        "entry_idx": s["entry_idx"],
                        "exit_idx": sim["exit_idx"],
                        "open_ts": int(s["entry_ts"]),
                        "entry_close_ts": int(s["entry_ts"]) + sec,
                        "exit_close_ts": int(sim["exit_ts"]) + sec,
                        "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
                        "entry_time": s["entry_time"],
                        "exit_time": sim["exit_time"],
                        "exit_reason": sim["exit_reason"],
                        "gross_r": sim["ret_r"],
                        "net_r": round(net_r, 4),
                        "stop_ticks": stop_ticks,
                        "river_state": s["river_state"],
                    }
                    sims_by_cfg_tf[cname][tf].append(rec)

                    # 若为 SC_G123_Strict_3Gears 且在超大周期 (240m/1d/2d/4d/5d/8d/20d) 触发，记录其后 5 根大周期窗口供小周期下钻
                    if cname == "SC_G123_Strict_3Gears" and tf in ULTRA_MACRO_TFS:
                        e_close = int(s["entry_ts"]) + sec
                        window_end = e_close + 5 * sec
                        ultra_macro_triggers[code][tf].append((e_close, window_end, s["side"]))

        n_g123 = sum(len(sims_by_cfg_tf["SC_G123_Strict_3Gears"][tf]) for tf in ALL_SCAN_TFS)
        print(f"  Scanned {code:9s} across {len(ALL_SCAN_TFS)} TFs | SC_G123_Strict signals = {n_g123:4d}", flush=True)

    # 3. 汇总表 A：单变量消融阶梯在波段多周期池 (10m~120m，小周期配 stop_ticks >= 14) 的表现
    print("\n" + "=" * 120)
    print("【表 1：单图三档齿轮单变量递进消融阶梯 (10m~120m 共享账户 Safe_Pyramiding · 小周期 stop_ticks>=14 · 扣往返2跳净R)】")
    ablation_summary: dict[str, Any] = {}
    for cname, gears, loose, req_pro_river in ablation_configs:
        pool: list[dict[str, Any]] = []
        for tf in DIRECT_SWING_TFS:
            for t in sims_by_cfg_tf[cname][tf]:
                if tf in ("30m", "15m", "10m", "5m") and t["stop_ticks"] < 14.0:
                    continue
                pool.append(t)
        acct_all15 = filter_safe_pyramiding_per_symbol(pool)
        acct_unseen8 = [t for t in acct_all15 if t["code"] not in SAMPLE_TRAIN_CODES]
        m_all = acct_metrics_with_cluster_se(acct_all15, "net_r")
        m_uns = acct_metrics_with_cluster_se(acct_unseen8, "net_r")
        by_p = {
            pp: stats([t["net_r"] for t in acct_all15 if period_of(t["open_ts"]) == pp])
            for pp in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07")
        }
        by_gear = {
            f"Gear{g}": stats([t["net_r"] for t in acct_all15 if t["gear"] == g])
            for g in (1, 2, 3)
        }
        ablation_summary[cname] = {
            "acct_all15": m_all,
            "acct_unseen8_oos_syms": m_uns,
            "by_period": by_p,
            "by_gear": by_gear,
        }
        p_str = " / ".join(f"{k[:2]}:{v['sum']:+6.1f}R(m={v['mean']:+.2f})" for k, v in by_p.items())
        g_str = " | ".join(f"{gk}:n={gv['n']},m={gv['mean']:+.2f}R,sum={gv['sum']:+.1f}R" for gk, gv in by_gear.items() if gv["n"] > 0)
        print(
            f"  {cname:22s} | [全15品种] N={m_all['n']:4d}, Win={100*m_all['win_rate']:4.1f}%, Mean={m_all['mean']:+.3f}±{m_all['cluster_se']:.3f}R, "
            f"Net={m_all['sum']:+7.2f}R, DD={m_all['maxDD_R']:5.1f}R | "
            f"[盲测8品种OOS] N={m_uns['n']:4d}, Mean={m_uns['mean']:+.3f}R, Net={m_uns['sum']:+6.2f}R | {p_str}"
        )
        print(f"    └── 分档拆解: {g_str}")

    # 4. 汇总表 B：全周期无边界扫描 (5m ~ 20d) 各单周期独立表现 (本图直入 vs 顺大河增强 vs 止损厚度核验)
    print("\n" + "=" * 120)
    print("【表 2：全周期无边界分形同构扫描 (5m ~ 20d 共 13 个周期 · Strict_3Gears vs Full10MA_RiverPro · 扣往返2跳净R)】")
    tf_spectrum_summary: dict[str, Any] = {}
    for tf in ALL_SCAN_TFS:
        raw_t = sims_by_cfg_tf["SC_G123_Strict_3Gears"][tf]
        filt_t = [t for t in raw_t if not (tf in ("30m", "15m", "10m", "5m") and t["stop_ticks"] < 14.0)]
        acct_t = filter_safe_pyramiding_per_symbol(filt_t)
        m_t = acct_metrics_with_cluster_se(acct_t, "net_r")
        stops = sorted(t["stop_ticks"] for t in acct_t)
        med_stop = stops[len(stops) // 2] if stops else 0.0

        pro_t = [t for t in filt_t if t["river_state"] == "all_aligned_with_river"]
        acct_pro = filter_safe_pyramiding_per_symbol(pro_t)
        m_pro = acct_metrics_with_cluster_se(acct_pro, "net_r")

        tf_spectrum_summary[tf] = {
            "raw_n": len(raw_t),
            "filtered_acct": m_t,
            "pro_river_acct": m_pro,
            "median_stop_ticks": round(med_stop, 1),
        }
        print(
            f"  TF={tf:4s} | [非逆大河] N={m_t['n']:4d}, Win={100*m_t['win_rate']:4.1f}%, Mean={m_t['mean']:+.3f}±{m_t['cluster_se']:.3f}R, Net={m_t['sum']:+7.2f}R, DD={m_t['maxDD_R']:5.1f}R | "
            f"[顺大河120/168/300] N={m_pro['n']:4d}, Mean={m_pro['mean']:+.3f}±{m_pro['cluster_se']:.3f}R, Net={m_pro['sum']:+7.2f}R, DD={m_pro['maxDD_R']:5.1f}R | MedStop={med_stop:5.1f}t"
        )

    # 5. 汇总表 C：超大级别 (240m / 1d / 2d / 4d / 5d / 8d / 20d) “战略触发提示 -> 小级别 (15m/30m/60m) 下钻入场”验证
    print("\n" + "=" * 120)
    print("【表 3：超大级别 (240m ~ 20d) 出现同构图形后，本图直入 vs 下沉到小级别 (15m/30m/60m) 等待同构买点入场】")
    drilldown_summary: dict[str, Any] = {}
    micro_pool_clean: list[dict[str, Any]] = []
    for mtf in ("60m", "30m", "15m"):
        for t in sims_by_cfg_tf["SC_G123_Strict_3Gears"][mtf]:
            if mtf in ("30m", "15m") and t["stop_ticks"] < 14.0:
                continue
            micro_pool_clean.append(t)

    for utfs_label, utfs in [
        ("Ultra_240m", ["240m"]),
        ("Ultra_1d_2d", ["1d", "2d"]),
        ("Ultra_4d_5d_8d_20d", ["4d", "5d", "8d", "20d"]),
        ("Ultra_All_240m_to_20d", ULTRA_MACRO_TFS),
    ]:
        # (a) 本图直入
        direct_u = []
        for utf in utfs:
            direct_u.extend(sims_by_cfg_tf["SC_G123_Strict_3Gears"][utf])
        acct_direct_u = filter_safe_pyramiding_per_symbol(direct_u)
        m_direct = acct_metrics_with_cluster_se(acct_direct_u, "net_r")
        stops_dir = sorted(t["stop_ticks"] for t in acct_direct_u)
        med_stop_dir = stops_dir[len(stops_dir) // 2] if stops_dir else 0.0

        # (b) 下钻至 15m/30m/60m：仅当小级别信号落在超大级别同向触发后的 5 根大周期战略窗口内时入场
        drill_candidates = []
        for mt in micro_pool_clean:
            code = mt["code"]
            e_ts = mt["entry_close_ts"]
            side = mt["side"]
            in_win = False
            for utf in utfs:
                for w_start, w_end, w_side in ultra_macro_triggers[code][utf]:
                    if w_side == side and w_start <= e_ts <= w_end:
                        in_win = True
                        break
                if in_win:
                    break
            if in_win:
                drill_candidates.append(mt)
        acct_drill = filter_safe_pyramiding_per_symbol(drill_candidates)
        m_drill = acct_metrics_with_cluster_se(acct_drill, "net_r")
        stops_dr = sorted(t["stop_ticks"] for t in acct_drill)
        med_stop_dr = stops_dr[len(stops_dr) // 2] if stops_dr else 0.0

        drilldown_summary[utfs_label] = {
            "direct_on_ultra": {**m_direct, "median_stop_ticks": round(med_stop_dir, 1)},
            "drilldown_to_15m_30m_60m": {**m_drill, "median_stop_ticks": round(med_stop_dr, 1)},
        }
        print(
            f"  {utfs_label:24s} | "
            f"[本图直入] N={m_direct['n']:4d}, Mean={m_direct['mean']:+.3f}R, Net={m_direct['sum']:+7.2f}R, DD={m_direct['maxDD_R']:5.1f}R, MedStop={med_stop_dir:5.1f}t | "
            f"[下钻15m~60m入场] N={m_drill['n']:4d}, Mean={m_drill['mean']:+.3f}±{m_drill['cluster_se']:.3f}R, Net={m_drill['sum']:+7.2f}R, DD={m_drill['maxDD_R']:5.1f}R, MedStop={med_stop_dr:5.1f}t"
        )

    out = {
        "meta": {
            "run": 56,
            "date": "2026-11-09",
            "timeframes_scanned": ALL_SCAN_TFS,
            "cost": "1 tick per side (2 ticks round-trip)",
        },
        "sample_17_recall": sample_eval,
        "ablation_ladder_10m_120m": ablation_summary,
        "tf_spectrum_5m_to_20d": tf_spectrum_summary,
        "ultra_macro_direct_vs_drilldown": drilldown_summary,
    }
    out_path = RUN_DIR / "run56_results.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved full results to: {out_path}", flush=True)


if __name__ == "__main__":
    main()
