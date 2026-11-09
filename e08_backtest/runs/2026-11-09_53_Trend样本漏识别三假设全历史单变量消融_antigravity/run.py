#!/usr/bin/env python3
"""
Run 53: Run52 漏识别三假设 (H52-1/2/3) 的全品种全历史单变量消融
====================================================================
基线 B0 = 现役 run48 D3_Minimal_Combo + F2_anti_chop + X2_stag48_unlim_runner (live_monitor 5 周期对 × 15 品种)。
单变量阶梯 (每条只改一处，其余与 B0 逐行一致)：
  H1_micro_touch   : G6 回踩触碰放宽 —— 允许仅回踩小周期 MA10 (+0.2ATR)，大周期 MA35 防守底线不变
  H2a/H2b_deepfan  : G7 深扇区 D1 距离上限 1.75 → 2.5 / 3.0，新增区间严格隔离 (1.75, upper]
  H3_turn_m3m5     : G7 L0 中 turn_sync 未通过时允许 MA3/5 双线拐头替代
  H_all_info_only  : 三者叠加，仅作信息参考，不作并入依据
评价：全历史机械执行，扣 1 跳双边；新增信号净R (多空分侧/分时段/分周期对/分品种)、被挤掉信号、
      每周期对 Safe_Pyramiding 账户与每品种跨周期去重共享账户 (Cross-TF Unified) 的增量；附 Run52 口径的用户样本召回 (k=5)。
自包含：Run 48 HEAD(4c1ac10) 第 30~915 行与 1009~1131 行原文内联 + Run 52 工具函数内联；零跨 Run 导入。
B0 自检：generate_signals_v53(B0) 与 Run48 generate_signals_v46(D3) 逐信号比对。
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT))

import data_adapter
from e08_backtest.engine import prepare_series as _engine_prepare_series

CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())

# 全市场 15 个监控合约池 (供 live_monitor 与跨品种回测直接加载，零外部脚本依赖)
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

TICK_MAP: dict[str, float] = {code: float(tick) for code, _name, tick in UNIVERSE_INSTRUMENTS}

TF_SECONDS: dict[str, int] = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900,
    "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}

RUN46_SEEN_SYMBOLS = {
    "KQ.i@DCE.p", "KQ.i@CZCE.OI", "KQ.i@DCE.jm", "KQ.i@CZCE.SA",
    "KQ.i@SHFE.rb", "KQ.i@SHFE.ni", "KQ.i@SHFE.sn", "KQ.i@SHFE.ru", "KQ.i@SHFE.sp",
}


def get_symbol_tick(symbol: str) -> float:
    clean = symbol.replace("KQ.i@", "").replace("tianqin:", "")
    if clean in TICK_MAP:
        return TICK_MAP[clean]
    for code, tick in TICK_MAP.items():
        if clean.startswith(code):
            return tick
    return 2.0


# ==============================================================================
# Bug 3 修复: ensure_long_mas_v46 严格在 gap / invalid 处清零重置
# ==============================================================================
def ensure_long_mas_v46(prep: dict[str, Any], periods: tuple[int, ...] = (120, 168, 300)) -> None:
    """Compute causal SMA{120,168,300} resetting on invalid rows or gaps, identical to engine.prepare_series."""
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        if p in M and len(M[p]) == n and prep.get(f"_v46_clean_{p}"):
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
        prep[f"_v46_clean_{p}"] = True


def prepare_series(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Standalone series preparation with gap-reset causal MAs (3..300) and ATR14."""
    prep = _engine_prepare_series(bars)
    ensure_long_mas_v46(prep)
    prep["_bars"] = bars
    return prep


def load_pair_data(symbol: str, contract_id: str, macro_tf: str, micro_tf: str) -> tuple[Any, ...]:
    raw_macro = data_adapter.bars(ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]
    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]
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
    return ds_macro, ds_micro, prep_macro, prep_micro, map_macro_to_micro


# ==============================================================================
# 内联基础与历史阶梯算子 (100% 原文内联，完全独立无外部引用)
# ==============================================================================
RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3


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


def check_cond_sync_flip(
    M_micro: dict[int, list[float | None]],
    H_micro: list[float],
    L_micro: list[float],
    O_micro: list[float],
    C_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
) -> bool:
    if idx_m < 3:
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    m3, m5, m10, m20 = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
    if any(x is None for x in (m3, m5, m10, m20, M_micro[3][idx_m - 2], M_micro[5][idx_m - 2])):
        return False

    d3_prev = side * (M_micro[3][idx_m - 1] - M_micro[3][idx_m - 2])
    d5_prev = side * (M_micro[5][idx_m - 1] - M_micro[5][idx_m - 2])
    d3_now = side * (m3 - M_micro[3][idx_m - 1])
    d5_now = side * (m5 - M_micro[5][idx_m - 1])
    if not (d3_prev < 0 and d5_prev < 0 and d3_now > 0 and d5_now > 0):
        return False

    conv = (max(m3, m5, m10) - min(m3, m5, m10)) / at
    if conv > 0.20:
        return False

    om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
    rng = max(hm - lm, 1e-9)
    if side == -1:
        hm_3 = max(H_micro[idx_m - 2 : idx_m + 1])
        dist_ext_m20 = (m20 - hm_3) / at
        dist_ext_m10 = (hm_3 - m10) / at
        wick = (hm - max(om, cm)) / rng
        close_break_all = cm < min(m3, m5, m10)
    else:
        lm_3 = min(L_micro[idx_m - 2 : idx_m + 1])
        dist_ext_m20 = (lm_3 - m20) / at
        dist_ext_m10 = (m10 - lm_3) / at
        wick = (min(om, cm) - lm) / rng
        close_break_all = cm > max(m3, m5, m10)

    return (-0.15 <= dist_ext_m20 <= 0.55) and (dist_ext_m10 >= 0.50) and (wick >= 0.30) and close_break_all


def check_macro_river_120_168(
    M_macro: dict[int, list[float | None]],
    A_macro: list[float | None],
    T: int,
    side: int,
) -> bool:
    if T < 175:
        return False
    at_M = A_macro[T]
    if at_M is None or at_M <= 0:
        return False
    m20_M, m35_M, m120_M, m168_M = (
        M_macro[20][T], M_macro[35][T], M_macro[120][T], M_macro[168][T]
    )
    if any(x is None for x in (m20_M, m35_M, m120_M, m168_M, M_macro[120][T - 5], M_macro[168][T - 5])):
        return False
    slope_m120_5 = side * (m120_M - M_macro[120][T - 5]) / at_M
    slope_m168_5 = side * (m168_M - M_macro[168][T - 5]) / at_M
    if side == 1:
        if not (m20_M > m35_M > m120_M > m168_M) or slope_m120_5 < -0.02 or slope_m168_5 < -0.02:
            return False
    else:
        if not (m20_M < m35_M < m120_M < m168_M) or slope_m120_5 < -0.02 or slope_m168_5 < -0.02:
            return False
    if abs(m20_M - m120_M) / at_M < 0.60:
        return False
    for k in range(max(1, T - 14), T + 1):
        d_curr = M_macro[20][k] - M_macro[35][k]
        d_prev = M_macro[20][k - 1] - M_macro[35][k - 1]
        if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
            return False
    return True


def check_5ma_trumpet_knot(
    M_micro: dict[int, list[float | None]],
    H_micro: list[float],
    L_micro: list[float],
    O_micro: list[float],
    C_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
) -> bool:
    if idx_m < 4:
        return False
    at = A_micro[idx_m]
    if not at or at <= 0:
        return False
    m3, m5, m10, m20, m35 = [M_micro[p][idx_m] for p in (3, 5, 10, 20, 35)]
    if any(
        x is None
        for x in (m3, m5, m10, m20, m35, M_micro[35][idx_m - 3], M_micro[20][idx_m - 3], A_micro[idx_m - 2], A_micro[idx_m - 1])
    ):
        return False

    d20_now = side * (m20 - M_micro[20][idx_m - 1]) / at
    d35_now = side * (m35 - M_micro[35][idx_m - 1]) / at
    sp_35_20_now = side * (m20 - m35)
    sp_35_20_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if not (sp_35_20_now > 0 and d20_now >= 0.05 and d35_now >= 0.02 and sp_35_20_now > sp_35_20_prev3):
        return False

    if side == -1:
        bulged_m10 = max(M_micro[3][idx_m - 1], M_micro[5][idx_m - 1]) >= M_micro[10][idx_m - 1] + 0.04 * at
        contained_m20 = all(max(M_micro[3][k], M_micro[5][k]) <= M_micro[20][k] - 0.20 * A_micro[k] for k in range(idx_m - 2, idx_m + 1))
    else:
        bulged_m10 = min(M_micro[3][idx_m - 1], M_micro[5][idx_m - 1]) <= M_micro[10][idx_m - 1] - 0.04 * at
        contained_m20 = all(min(M_micro[3][k], M_micro[5][k]) >= M_micro[20][k] + 0.20 * A_micro[k] for k in range(idx_m - 2, idx_m + 1))
    if not (bulged_m10 and contained_m20):
        return False

    d3_now = side * (m3 - M_micro[3][idx_m - 1]) / at
    d5_now = side * (m5 - M_micro[5][idx_m - 1]) / at
    if not (d3_now > d5_now and d5_now >= 0.06):
        return False

    conv10 = (max(m3, m5, m10) - min(m3, m5, m10)) / at
    if conv10 > 0.25:
        return False

    om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
    rng = max(hm - lm, 1e-9)
    if side == -1:
        hm_3 = max(H_micro[idx_m - 2 : idx_m + 1])
        probed = (hm_3 >= m20 - 0.45 * at) and (hm_3 <= m35 + 0.20 * at) and ((hm_3 - m10) / at >= 0.45)
        wick_or_body = ((hm - max(om, cm)) / rng >= 0.30) or ((om - cm) / at >= 0.45)
        brk_all = cm < min(m3, m5, m10)
    else:
        lm_3 = min(L_micro[idx_m - 2 : idx_m + 1])
        probed = (lm_3 <= m20 + 0.45 * at) and (lm_3 >= m35 - 0.20 * at) and ((m10 - lm_3) / at >= 0.45)
        wick_or_body = ((min(om, cm) - lm) / rng >= 0.30) or ((cm - om) / at >= 0.45)
        brk_all = cm > max(m3, m5, m10)

    return probed and wick_or_body and brk_all


# ==============================================================================
# 降维版 3 参数五线耦合结构 (支持 strict_deep_fan=True 堵住 <=1.2 ATR 旁路漏单)
# ==============================================================================
def check_minimal_3param_5ma(
    M_micro: dict[int, list[float | None]],
    C_micro: list[float],
    O_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
    strict_deep_fan: bool = False,
) -> bool:
    """
    去拟合化 3 参数五线耦合结构 (Minimal 3-Param 5MA Coupling):
    1. 外层 (MA20, MA35) 顺势排列且张口未收缩: d_20_35(t) > 0 且 d_20_35(t) >= d_20_35(t-3)
    2. 回调走廊不破 MA20: 过去 4 根收盘全程守在 MA20 顺势侧，且前 3 根内 MA3 曾越过或触及 MA10
    3. 内层扳机: 当根 MA3 与 MA5 同步顺势倾斜 (dM3 > 0, dM5 > 0)，且当根顺势实体收盘越过 MA3/5/10 三线
    - 当 strict_deep_fan=True (Run 48 默认修复) 时，严格限定 1.2 < signed_dist_m20 <= 1.75，
      防止 signed_dist_m20 <= 1.2 内未通过 check_true_turn_sync 的浅区信号从 D1 旁路漏入。
    """
    if idx_m < 40:
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    for k in range(idx_m - 4, idx_m + 1):
        if any(M_micro[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False

    d20_35_now = side * (M_micro[20][idx_m] - M_micro[35][idx_m])
    d20_35_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if d20_35_now <= 0 or d20_35_now < d20_35_prev3:
        return False

    for k in range(idx_m - 3, idx_m + 1):
        if side * (C_micro[k] - M_micro[20][k]) < 0.0:
            return False
    touched_m10 = any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m))
    if not touched_m10:
        return False

    dm3 = side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1])
    dm5 = side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1])
    if dm3 <= 0 or dm5 <= 0:
        return False

    cm, om = C_micro[idx_m], O_micro[idx_m]
    if side == -1:
        if not (cm < om and cm <= min(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    else:
        if not (cm > om and cm >= max(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False

    signed_dist_m20 = side * (cm - M_micro[20][idx_m]) / at
    low_bound = 1.200001 if strict_deep_fan else 0.0
    return low_bound <= signed_dist_m20 <= 1.75


# ==============================================================================
# 离场模拟器 v48: 支持 X2_dual_scale_ma20, X2_stag48_unlim_runner, X2_stag36_unlim_runner, X2_post48_ma10
# 以及与 Run 43 100% 逐字对齐的 X0_legacy / X1_mfe_decel 分支
# ==============================================================================
def simulate_exit_v46(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]] | None = None,
    hold_bars_max: int = 48,
    exit_mode: str = "X2_dual_scale_ma20",
    intrabar_mode: str = "causal_ohlc",
) -> dict[str, Any]:
    """
    离场模拟器 (同时兼容 v46 与 v48 新增的无时钟二仓跟随模式)：
    - "X2_dual_scale_ma20": 半仓 +2R 限价落袋，二仓保本提至 +0.3R (+4R 提至 0.55*MFE)，>=3R 破 MA20 止盈，受 hold_bars_max 约束；
    - "X2_unlim_9999": 完全移除 48 根时钟 (上限 9999 根)，纯靠均线与移动止损离场；
    - "X2_stag48_unlim_runner": 若 48 根内未触及 +2.0R (滞涨单) 则在第 48 根超时离场 (stagnant_no2r_48)；
                               一旦触及 +2.0R 完成半仓锁利，二仓彻底取消时间上限 (无限期跟随 MA20 与移动止损)！
    - "X2_stag36_unlim_runner": 若 36 根内未触及 +2.0R 则在第 36 根超时离场；一旦触及 +2.0R 二仓取消时间上限！
    - "X2_post48_ma10": 未达 +2.0R 在第 48 根超时离场；已达 +2.0R 在第 48 根后将宽轨从 MA20 收紧为 MA10 (cm 与 MA3 破 MA10)！
    - "X0_legacy" / "X1_mfe_decel": 100% 还原 Run 43 原始单仓逻辑 (同柱回吐按 cm 结算)。
    """
    if ds_micro is None:
        ds_micro = prep_micro.get("_bars")

    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m = prep_micro["M"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]
    times_m = prep_micro.get("times")

    side = tr["side"]
    entry_idx = tr["entry_idx"]
    entry_p = tr["entry_p"]
    risk = tr["risk"]
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

    is_unlim_runner_mode = exit_mode in (
        "X2_unlim_9999",
        "X2_stag48_unlim_runner",
        "X2_stag36_unlim_runner",
        "X2_post48_ma10",
    )
    effective_max_bars = 9999 if is_unlim_runner_mode else hold_bars_max
    end_idx = min(entry_idx + effective_max_bars, n_micro - 1)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0

    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    start_bar_idx = tr.get("sim_start_idx", entry_idx + 1)

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = leg2_sl_p if leg1_closed else sl_p

        # 1. 开盘跳空越过当前已生效止损
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        # 2. 盘中触及当前已生效止损
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        # 3. 更新盘中最大顺向浮盈
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        sp_now = side * (M_m[3][cur_i] - M_m[5][cur_i])
        sp_prev1 = side * (M_m[3][cur_i - 1] - M_m[5][cur_i - 1])
        shrink_1 = sp_now < sp_prev1
        brk_ma3 = (cm > M_m[3][cur_i]) if side == -1 else (cm < M_m[3][cur_i])
        combo_decel = shrink_1 and brk_ma3
        brk_ma5 = (
            (M_m[3][cur_i] > M_m[5][cur_i] and cm > M_m[5][cur_i])
            if side == -1
            else (M_m[3][cur_i] < M_m[5][cur_i] and cm < M_m[5][cur_i])
        )
        brk_ma10 = (
            (cm > M_m[10][cur_i] and M_m[3][cur_i] > M_m[10][cur_i])
            if side == -1
            else (cm < M_m[10][cur_i] and M_m[3][cur_i] < M_m[10][cur_i])
        )
        brk_ma20 = (
            (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
            if side == -1
            else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
        )

        # 100% 逐字对齐 Run 43 的 X0_legacy / X1_mfe_decel 分支 (修复 7c04d14a 审查指出的 cm 结算差异)
        if exit_mode in ("X0_legacy", "X1_mfe_decel"):
            if exit_mode == "X0_legacy" and best_fav >= 3.0 * risk and brk_ma5:
                final_exit_p = cm
                final_exit_idx = cur_i
                leg1_closed = True
                leg1_exit_p = cm
                exit_reason = "ma5_cross_3r"
                break
            if exit_mode == "X1_mfe_decel" and ((best_fav >= 2.5 * risk and combo_decel) or (best_fav >= 3.0 * risk and brk_ma5)):
                final_exit_p = cm
                final_exit_idx = cur_i
                leg1_closed = True
                leg1_exit_p = cm
                exit_reason = "mfe_decel_exit"
                break
            new_sl = sl_p
            if best_fav >= 3.0 * risk:
                t1 = (entry_p - 0.50 * best_fav) if side == -1 else (entry_p + 0.50 * best_fav)
                new_sl = min(new_sl, t1) if side == -1 else max(new_sl, t1)
            elif best_fav >= 2.0 * risk:
                b1 = (entry_p - 0.20 * risk) if side == -1 else (entry_p + 0.20 * risk)
                new_sl = min(new_sl, b1) if side == -1 else max(new_sl, b1)
            if new_sl != sl_p:
                if breakeven_idx is None and ((side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p)):
                    breakeven_idx = cur_i
                if (side == -1 and cm >= new_sl) or (side == 1 and cm <= new_sl):
                    final_exit_p = cm
                    final_exit_idx = cur_i
                    leg1_closed = True
                    leg1_exit_p = cm
                    exit_reason = "sl_intrabar_retrace"
                    break
            sl_p = new_sl
            final_exit_p = cm
            final_exit_idx = cur_i
            leg1_exit_p = cm
            continue

        # Leg 1: 盘中触及 +2.0R 立即限价落袋一半
        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        bars_held = cur_i - entry_idx
        cur_close_r = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

        # Leg 2 主动止盈
        if exit_mode in ("X2_dual_scale_ma20", "X2_unlim_9999", "X2_stag48_unlim_runner", "X2_stag36_unlim_runner", "X2_post48_ma10"):
            if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_ma20_cross"
                break
            if exit_mode == "X2_post48_ma10" and leg1_closed and bars_held >= 48 and brk_ma10:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_ma10_cross_post48"
                break
        else:
            if leg1_closed and ((best_fav >= 2.0 * risk and combo_decel and cur_close_r >= 0.5) or (best_fav >= 3.0 * risk and brk_ma20)):
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_decel_or_ma20"
                break

        # 5. 移动止损提档
        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 2.0 * risk:
            b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
            new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

        if leg1_closed and new_leg2_sl != leg2_sl_p:
            if breakeven_idx is None:
                if (side == -1 and new_leg2_sl <= entry_p) or (side == 1 and new_leg2_sl >= entry_p):
                    breakeven_idx = cur_i

            if intrabar_mode == "legacy_run44":
                if (side == -1 and cm >= new_leg2_sl) or (side == 1 and cm <= new_leg2_sl):
                    if cur_i + 1 < n_micro and valid_m[cur_i + 1]:
                        final_exit_p = O_m[cur_i + 1]
                        final_exit_idx = cur_i + 1
                    else:
                        final_exit_p = cm
                        final_exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    break
            elif intrabar_mode == "worst_hl":
                if (side == -1 and hm >= new_leg2_sl) or (side == 1 and lm <= new_leg2_sl):
                    final_exit_p = new_leg2_sl
                    final_exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    break
            else:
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

        # 6. 未达 +2.0R 的滞涨单超时离场检查 (已达 +2.0R 的二仓趋势单不受此时钟限制)
        if exit_mode in ("X2_stag48_unlim_runner", "X2_post48_ma10") and (not leg1_closed) and bars_held >= 48:
            exit_reason = "stagnant_no2r_48"
            break
        if exit_mode == "X2_stag36_unlim_runner" and (not leg1_closed) and bars_held >= 36:
            exit_reason = "stagnant_no2r_36"
            break

    pnl1 = (entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)
    pnl2 = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    pnl = 0.5 * pnl1 + 0.5 * pnl2
    mfe_ratio = (pnl / best_fav) if best_fav >= 2.0 * risk else None
    exit_ts = ds_micro[final_exit_idx]["time"] if ds_micro is not None else (times_m[final_exit_idx] if times_m else 0)
    exit_time = ds_micro[final_exit_idx].get("source_time", "") if ds_micro is not None else ""
    be_ts = (ds_micro[breakeven_idx]["time"] if ds_micro is not None else (times_m[breakeven_idx] if times_m else None)) if breakeven_idx is not None else None
    return {
        "side": side,
        "entry_idx": entry_idx,
        "entry_ts": tr["entry_ts"],
        "entry_time": tr.get("entry_time", ""),
        "exit_idx": final_exit_idx,
        "exit_ts": exit_ts,
        "exit_time": exit_time,
        "breakeven_idx": breakeven_idx,
        "breakeven_ts": be_ts,
        "pnl": pnl,
        "risk": risk,
        "ret_r": pnl / risk,
        "best_fav_r": best_fav / risk,
        "mfe_ratio": mfe_ratio,
        "captured_mfe_ratio": mfe_ratio,
        "exit_reason": exit_reason,
        "pair": tr.get("pair", ""),
        "branch": tr.get("branch", ""),
        "leg1_closed": leg1_closed,
    }


# ==============================================================================
# 信号生成器 v48: 支持 StrictD1 (1.2 < dist_m20 <= 1.75) 与原版对照
# ==============================================================================
def generate_signals_v46(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    macro_tf: str,
    micro_tf: str,
    config: dict[str, bool],
    tick_size: float = 2.0,
) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    """
    通过模块化布尔开关 config 支持任意累加消融：
    config keys:
      - use_e2_cond_s3: 是否开启 Run 44 的 E2_Cond_SyncFlip
      - use_e3_12param_knot: 是否开启 Run 45 的 12 参数 E3_5MA_Knot
      - use_minimal_3param_5ma: 是否开启去拟合 3 参数 5MA 耦合结构
      - strict_min3_deep_fan: 若为 True，则 D1 严格限制在 1.2 < signed_dist_m20 <= 1.75 (修复 <=1.2 漏单)
      - use_m35_unlock: 是否开启 Run 45 的 M35 解锁
      - use_minimal_m35_unlock: 是否开启去拟合 M35 载体解锁 (内置防夹心)
      - use_trumpet_20_35: 是否开启大周期 MA20/MA35 喇叭口顺势发散解锁
      - disable_f2_chop: 若为 True，则关闭 F2_anti_chop 横盘过滤 (仅用于消融对比)
    """
    ensure_long_mas_v46(prep_macro)
    ensure_long_mas_v46(prep_micro)

    use_macro_river = (macro_tf, micro_tf) in (("15m", "3m"), ("15m", "5m"))
    warmup = 175 if use_macro_river else 65

    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]

    use_e2 = config.get("use_e2_cond_s3", False)
    use_e3 = config.get("use_e3_12param_knot", False)
    use_min3 = config.get("use_minimal_3param_5ma", False)
    strict_min3 = config.get("strict_min3_deep_fan", False)
    use_m35 = config.get("use_m35_unlock", False)
    use_min_m35 = config.get("use_minimal_m35_unlock", False)
    use_trumpet = config.get("use_trumpet_20_35", False)
    disable_f2 = config.get("disable_f2_chop", False)

    trades: list[dict[str, Any]] = []
    env_pool: list[tuple[int, int]] = []
    last_micro_idx = -999

    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[3][T], M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue
        side = -1 if is_short_env else +1

        slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M

        d5_recent = side * (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
        d5_prior = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
        true_trend_accel = abs(d5_recent - d5_prior)

        std_m20_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)

        m35_carrier_ok = False
        if use_m35:
            slope_m35_2 = side * (m35_M - M_macro[35][T - 2]) / at_M
            dm3_M = side * (m3_M - M_macro[3][T - 1]) / at_M
            dm5_M = side * (m5_M - M_macro[5][T - 1]) / at_M
            dm10_M = side * (m10_M - M_macro[10][T - 1]) / at_M
            fast_order = (m3_M < m5_M < m10_M) if side == -1 else (m3_M > m5_M > m10_M)
            if slope_m35_2 >= 0.18 and fast_order and dm3_M > 0.0 and dm5_M > 0.0 and dm10_M > 0.0 and fan_spread <= 3.5:
                m35_carrier_ok = True
        elif use_min_m35:
            slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
            spread_20_35_now = side * (m20_M - m35_M) / at_M
            if (slope_m35_5 >= 0.25) and (spread_20_35_now >= 0.35) and (slope_m20 > -0.10) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2):
                m35_carrier_ok = True

        is_m35_unlock_branch = (not std_m20_ok) and m35_carrier_ok

        if not (std_m20_ok or m35_carrier_ok):
            continue

        if use_macro_river:
            if not check_macro_river_120_168(M_macro, A_macro, T, side):
                continue
        elif not disable_f2:
            slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
            std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)

            trumpet_20_35_ok = False
            if use_trumpet:
                sp35_20_now = side * (m20_M - m35_M) / at_M
                sp35_20_prev3 = side * (M_macro[20][T - 3] - M_macro[35][T - 3]) / at_M
                m20_past_m60 = side * (m20_M - m60_M) / at_M >= 0.45
                s35_2 = side * (m35_M - M_macro[35][T - 2]) / at_M
                if m20_past_m60 and sp35_20_now > sp35_20_prev3 and sp35_20_now >= 0.45 and s35_2 >= 0.10 and slope_m60_5 >= 0.0:
                    trumpet_20_35_ok = True

            if not (std_f2_order or trumpet_20_35_ok) or slope_m60_5 < -0.05:
                continue
            if fan_spread < 0.45:
                continue

            cross_cnt = 0
            for k in range(max(1, T - 14), T + 1):
                d_curr = M_macro[10][k] - M_macro[20][k]
                d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
                if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                    cross_cnt += 1
            max_cross = 2 if (use_min_m35 and is_m35_unlock_branch) else 1
            if cross_cnt > max_cross:
                continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        if not bars_m_inside:
            continue

        for idx_m in bars_m_inside:
            if valid_micro[idx_m] and idx_m >= 35 and A_micro[idx_m] is not None and A_micro[idx_m] > 0:
                if not any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                    env_pool.append((idx_m, side))

        for idx_m in bars_m_inside:
            if idx_m - last_micro_idx < 6:
                continue
            if not valid_micro[idx_m] or idx_m < 35:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0:
                continue
            if any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
            m3_m, m5_m, m10_m, m20_m, m35_m = (
                M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m], M_micro[35][idx_m]
            )

            if is_m35_unlock_branch:
                clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                if not clear_macro_m20:
                    continue
                if use_min_m35:
                    macro_m10_turn = side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M
                    if macro_m10_turn < -0.03:
                        continue

            if side == -1:
                touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                touch_bounded = touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
            else:
                touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                touch_bounded = touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
            if not touch_bounded:
                continue

            if use_macro_river:
                hm_win = max(H_micro[idx_m - 2 : idx_m + 1])
                lm_win = min(L_micro[idx_m - 2 : idx_m + 1])
                if side == -1 and not (hm_win >= m10_m - 0.2 * at_m and hm_win <= m35_m + 0.2 * at_m):
                    continue
                if side == 1 and not (lm_win <= m10_m + 0.2 * at_m and lm_win >= m35_m - 0.2 * at_m):
                    continue

            signed_dist_m20 = side * (cm - m20_m) / at_m
            signed_dist_m10 = side * (cm - m10_m) / at_m
            is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
            if side == -1:
                std_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm < om) and (cm < m5_m)
            else:
                std_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and (cm > om) and (cm > m5_m)

            s3_base_ok = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
            trig_base = s3_base_ok and std_sync_trig

            trig_e2 = False
            if use_e2 and (not use_e3) and not trig_base:
                s3_cond = (
                    (-0.3 <= signed_dist_m20 <= 1.75)
                    and (0.0 <= signed_dist_m10 <= 0.70)
                    and check_cond_sync_flip(M_micro, H_micro, L_micro, O_micro, C_micro, A_micro, idx_m, side)
                )
                trig_e2 = s3_cond and std_sync_trig

            trig_e3 = False
            if use_e3 and not trig_base:
                s3_knot = (
                    (-0.10 <= signed_dist_m20 <= 1.85)
                    and (-0.10 <= signed_dist_m10 <= 0.85)
                    and check_5ma_trumpet_knot(M_micro, H_micro, L_micro, O_micro, C_micro, A_micro, idx_m, side)
                )
                trig_e3 = s3_knot

            trig_min3 = False
            if use_min3 and not (trig_base or trig_e2 or trig_e3):
                trig_min3 = check_minimal_3param_5ma(
                    M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=strict_min3
                )

            if trig_base or trig_e2 or trig_e3 or trig_min3:
                branch_tag = (
                    "M35_Unlock" if is_m35_unlock_branch
                    else ("Trumpet20_35" if (not use_macro_river and not disable_f2 and not std_f2_order and trumpet_20_35_ok)
                          else ("E3_12Param" if trig_e3 else ("Min3_5MA" if trig_min3 else ("E2_CondS3" if trig_e2 else "L0_Base"))))
                )
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = max(abs(entry_p - sl_p), 0.5 * at_m)
                trades.append({
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_ts": ds_micro[idx_m]["time"],
                    "entry_time": ds_micro[idx_m].get("source_time", ""),
                    "entry_p": entry_p,
                    "risk": risk,
                    "pair": f"{macro_tf}->{micro_tf}",
                    "branch": branch_tag,
                    "dist_m20": round(signed_dist_m20, 3),
                })
                last_micro_idx = idx_m
                break

    return trades, env_pool


# ==============================================================================
# ======================  Run 52 新增部分 (以上为 Run 48 原文内联)  ======================
# ==============================================================================
import bisect
import csv
import re

RUN_DIR = Path(__file__).resolve().parent
SAMPLE_DIR_0012 = ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
SAMPLE_DIR_0015 = ROOT / "strategy-research-v2" / "STR-V2-0015_行情演变研究_NiceTrend" / "系统记录" / "samples"
LIVE_CONFIG = ROOT / "live_monitor" / "config.json"

K_LIST = (3, 5, 7, 10)
DISSECT_K = 5  # 门控归因主口径
HOLD_MAX = 48
EXIT_MODE = "X2_stag48_unlim_runner"
D3_CFG = {
    "use_e2_cond_s3": False,
    "use_e3_12param_knot": False,
    "use_minimal_3param_5ma": True,
    "strict_min3_deep_fan": True,
    "use_m35_unlock": False,
    "use_minimal_m35_unlock": True,
    "use_trumpet_20_35": False,
    "disable_f2_chop": False,
}
TF_SEC_EXT = dict(TF_SECONDS)
TF_SEC_EXT.update({"2d": 2 * 86400, "4d": 4 * 86400, "5d": 5 * 86400, "8d": 8 * 86400})
TF_ORDER = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"]

STAGES = [
    "G0_data_warmup",
    "G1_no_macro_env",
    "G1b_macro_dir_conflict",
    "G2_macro_trend_quality",
    "G3a_f2_order_or_m60_slope",
    "G3b_f2_fan_narrow",
    "G3c_f2_chop_cross",
    "G4_cooldown",
    "G5_m35_branch_micro",
    "G6_touch_bounded",
    "G7_trigger",
    "PASS",
]
STAGE_IDX = {s: i for i, s in enumerate(STAGES)}
GATE_SELFCHECK: dict[str, dict[str, int]] = {}


# ------------------------------------------------------------------------------
# 数据缓存
# ------------------------------------------------------------------------------
_PREP_CACHE: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]] = {}


def load_tf(code: str, tf: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = (code, tf)
    if key not in _PREP_CACHE:
        sym = f"KQ.i@{code}"
        raw = data_adapter.bars(ROOT, sym, tf, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
        ds = [b for b in raw if b.get("is_complete", True)]
        _PREP_CACHE[key] = (ds, prepare_series(ds))
    return _PREP_CACHE[key]


def build_pair(code: str, macro_tf: str, micro_tf: str) -> dict[str, Any]:
    """与 Run 48 load_pair_data 等价 (同一 prepare_series 与映射逻辑)，增加缓存与逆映射。"""
    ds_macro, prep_macro = load_tf(code, macro_tf)
    ds_micro, prep_micro = load_tf(code, micro_tf)
    n_macro, n_micro = prep_macro["n"], prep_micro["n"]
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    micro_to_macro = [-1] * n_micro
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)
            micro_to_macro[idx_m] = idx_M
    return {
        "code": code, "macro_tf": macro_tf, "micro_tf": micro_tf,
        "ds_macro": ds_macro, "ds_micro": ds_micro, "prep_macro": prep_macro, "prep_micro": prep_micro,
        "map": map_macro_to_micro, "m2M": micro_to_macro,
        "micro_open": [b["time"] for b in ds_micro],
    }


# ------------------------------------------------------------------------------
# 样本加载与合约映射
# ------------------------------------------------------------------------------
def map_contract(cid: str) -> tuple[str | None, str]:
    s = cid.replace("tianqin:", "")
    if s.startswith("KQ.i@"):
        code = s[5:]
        return (code if code in TICK_MAP else None), "index"
    if s == "SSE.000852":
        return "CFFEX.IM", "spot_index_mapped_to_IM"
    m = re.match(r"^([A-Z]+)\.([A-Za-z]+)(\d{3,4})$", s)
    if m:
        code = f"{m.group(1)}.{m.group(2)}"
        return (code if code in TICK_MAP else None), "real_contract_mapped_to_index"
    return None, "unsupported_contract(option_or_other)"


def load_samples_0012() -> list[dict[str, Any]]:
    out = []
    for f in sorted(SAMPLE_DIR_0012.glob("S-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted") or d.get("purpose") != "entry":
            continue
        t = d.get("entry_time") or d.get("main_judgment_time")
        if not t or d.get("direction") not in ("long", "short"):
            continue
        code, mapping = map_contract(d["contract_id"])
        out.append({
            "id": d["id"], "contract_id": d["contract_id"], "code": code, "mapping": mapping,
            "tf": d["timeframe"], "side": 1 if d["direction"] == "long" else -1,
            "anchor_open": int(t), "outcome": d.get("outcome"), "category": d.get("category"),
        })
    return out


def tf_days(tf: str) -> int:
    return max(1, TF_SEC_EXT[tf] // 86400)


def decision_cutoff(sample: dict[str, Any]) -> int | None:
    """样本判断 K 线收盘时刻 (墙钟坐标)；入场仅能使用 open < cutoff 的 K 线 (无未来函数)。"""
    tf = sample["tf"]
    if TF_SEC_EXT.get(tf) is None:
        return None
    if TF_SEC_EXT[tf] >= 86400:
        # 日线及以上：交易日 D 的日K 于 D 15:00 收盘 (夜盘属于下一交易日)
        return sample["anchor_open"] + (tf_days(tf) - 1) * 86400 + 15 * 3600 + 1
    if sample["code"] is None:
        return None
    if TF_SEC_EXT[tf] < 600:
        return sample["anchor_open"] + TF_SEC_EXT[tf]
    try:
        ds, _ = load_tf(sample["code"], tf)
    except Exception:
        return sample["anchor_open"] + TF_SEC_EXT[tf]
    times = [b["time"] for b in ds]
    j = bisect.bisect_right(times, sample["anchor_open"])
    if j < len(times):
        return times[j]
    return sample["anchor_open"] + TF_SEC_EXT[tf]


def ruler_for(sample_tf: str, micro_tf: str) -> tuple[str, int]:
    """返回 (标尺周期, 每个 k 对应的标尺根数倍率)。标尺取样本周期与小周期中较粗者，>1d 用 1d×天数。"""
    if TF_SEC_EXT[sample_tf] > 86400:
        return "1d", tf_days(sample_tf)
    a, b = TF_ORDER.index(sample_tf) if sample_tf in TF_ORDER else 0, TF_ORDER.index(micro_tf)
    return (sample_tf if a >= b else micro_tf), 1


# ------------------------------------------------------------------------------
# 门控逐级解剖 (与 generate_signals_v46 在 D3_CFG 下逐行等价)
# ------------------------------------------------------------------------------
def eval_gates(P: dict[str, Any], idx_m: int, tside: int, sig_idx_sorted: list[int]) -> tuple[str, str]:
    pM, pm = P["prep_macro"], P["prep_micro"]
    M_macro, A_macro = pM["M"], pM["A"]
    M_micro, A_micro = pm["M"], pm["A"]
    O_micro, H_micro, L_micro, C_micro = pm["O"], pm["H"], pm["L"], pm["C"]
    idx_M = P["m2M"][idx_m]
    T = idx_M - 1
    if idx_M < 0 or T < 65 or T >= pM["n"] - 1:
        return "G0_data_warmup", "macro_warmup"
    at_M = A_macro[T]
    if at_M is None or at_M <= 0:
        return "G0_data_warmup", "macro_atr"
    if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)) or any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
        return "G0_data_warmup", "macro_ma"
    m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (M_macro[p][T] for p in (3, 5, 10, 20, 35, 60))
    is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
    is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
    if not (is_short_env or is_long_env):
        return "G1_no_macro_env", "m20_m35_order_vs_m35_slope_disagree"
    side = -1 if is_short_env else 1
    if side != tside:
        return "G1b_macro_dir_conflict", "macro_env_opposite"
    slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
    prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
    curvature_m20 = slope_m20 - prev_slope_m20
    fan_spread = abs(m20_M - m60_M) / at_M
    d5_recent = side * (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
    d5_prior = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
    accel = abs(d5_recent - d5_prior)
    std_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (accel <= 1.2)
    slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
    sp2035 = side * (m20_M - m35_M) / at_M
    carrier = (slope_m35_5 >= 0.25) and (sp2035 >= 0.35) and (slope_m20 > -0.10) and (fan_spread <= 3.5) and (accel <= 1.2)
    is_m35 = (not std_ok) and carrier
    if not (std_ok or carrier):
        fails = []
        if slope_m20 <= 0.05:
            fails.append("m20_slope_flat")
        if curvature_m20 < -0.15:
            fails.append("m20_decel")
        if fan_spread > 3.5:
            fails.append("fan_overextended")
        if accel > 1.2:
            fails.append("m20_accel_jump")
        return "G2_macro_trend_quality", "+".join(fails) or "other"
    slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
    order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
    if not order:
        return "G3a_f2_order_or_m60_slope", "m20_m35_m60_not_ordered"
    if slope_m60_5 < -0.05:
        return "G3a_f2_order_or_m60_slope", "m60_slope_against"
    if fan_spread < 0.45:
        return "G3b_f2_fan_narrow", "fan_lt_0.45"
    cross_cnt = 0
    for k in range(max(1, T - 14), T + 1):
        d_curr = M_macro[10][k] - M_macro[20][k]
        d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
        if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
            cross_cnt += 1
    if cross_cnt > (2 if is_m35 else 1):
        return "G3c_f2_chop_cross", f"m10_m20_cross={cross_cnt}"
    # ---- 小周期 ----
    if not pm["valid"][idx_m] or idx_m < 35 or A_micro[idx_m] is None or A_micro[idx_m] <= 0:
        return "G0_data_warmup", "micro_invalid"
    if any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
        return "G0_data_warmup", "micro_ma"
    j = bisect.bisect_left(sig_idx_sorted, idx_m - 5)
    if j < len(sig_idx_sorted) and sig_idx_sorted[j] < idx_m:
        return "G4_cooldown", "prior_signal_within_6"
    at_m = A_micro[idx_m]
    om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
    if hm - lm <= 0:
        return "G0_data_warmup", "zero_range"
    prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
    m3_m, m5_m, m10_m, m20_m, m35_m = (M_micro[p][idx_m] for p in (3, 5, 10, 20, 35))
    if is_m35:
        if not (side * (cm - m20_M) >= -0.05 * at_M):
            return "G5_m35_branch_micro", "close_not_clear_macro_m20"
        if side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M < -0.03:
            return "G5_m35_branch_micro", "macro_m10_turning_against"
    if side == -1:
        touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
        floor_ok = (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
    else:
        touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
        floor_ok = (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
    if not touch_legacy:
        return "G6_touch_bounded", "no_pullback_to_macro_ma5_10_20"
    if not floor_ok:
        return "G6_touch_bounded", "breached_macro_m35_floor"
    sd20 = side * (cm - m20_m) / at_m
    sd10 = side * (cm - m10_m) / at_m
    conv = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
    turn = check_true_turn_sync(M_micro, idx_m, side)
    candle = ((cm < om) and (cm < m5_m)) if side == -1 else ((cm > om) and (cm > m5_m))
    l0 = (-0.3 <= sd20 <= 1.2) and (sd10 <= 1.0) and conv and turn and candle
    d1 = check_minimal_3param_5ma(M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=True)
    if l0 or d1:
        return "PASS", "L0" if l0 else "D1"
    if sd20 < -0.3:
        return "G7_trigger", "close_below_micro_m20"
    if sd20 > 1.75:
        return "G7_trigger", "too_far_from_micro_m20"
    if sd20 > 1.2:
        return "G7_trigger", "deep_fan_D1_structure_fail"
    parts = []
    if sd10 > 1.0:
        parts.append("dist_m10")
    if not conv:
        parts.append("not_converged")
    if not turn:
        parts.append("no_turn_sync")
    if not candle:
        parts.append("candle")
    return "G7_trigger", "L0:" + "+".join(parts)


# ------------------------------------------------------------------------------
# 样本当刻特征 (纯因果，供后续假设生成)
# ------------------------------------------------------------------------------
def sample_features(P: dict[str, Any], idx_m: int, side: int) -> dict[str, float] | None:
    pM, pm = P["prep_macro"], P["prep_micro"]
    idx_M = P["m2M"][idx_m]
    T = idx_M - 1
    if T < 12:
        return None
    MM, AM, Mm, Am, Cm = pM["M"], pM["A"], pm["M"], pm["A"], pm["C"]
    at_M, at_m = AM[T], Am[idx_m]
    need_M = [MM[p][T] for p in (10, 20, 35, 60)] + [MM[20][T - 4], MM[35][T - 5], MM[60][T - 5], MM[20][T - 2]]
    need_m = [Mm[p][idx_m] for p in (3, 5, 10, 20, 35)] + [Mm[20][idx_m - 5]]
    if not at_M or not at_m or any(x is None for x in need_M + need_m):
        return None
    cM = pM["C"][T]
    f = {
        "M_slope_m20_2": side * (MM[20][T] - MM[20][T - 2]) / at_M,
        "M_curv_m20": side * ((MM[20][T] - MM[20][T - 2]) - (MM[20][T - 2] - MM[20][T - 4])) / at_M,
        "M_slope_m35_5": side * (MM[35][T] - MM[35][T - 5]) / at_M,
        "M_slope_m60_5": side * (MM[60][T] - MM[60][T - 5]) / at_M,
        "M_spread_20_35": side * (MM[20][T] - MM[35][T]) / at_M,
        "M_spread_20_60": side * (MM[20][T] - MM[60][T]) / at_M,
        "M_close_vs_m20": side * (cM - MM[20][T]) / at_M,
        "M_close_vs_m35": side * (cM - MM[35][T]) / at_M,
        "m_dist_m10": side * (Cm[idx_m] - Mm[10][idx_m]) / at_m,
        "m_dist_m20": side * (Cm[idx_m] - Mm[20][idx_m]) / at_m,
        "m_dist_m35": side * (Cm[idx_m] - Mm[35][idx_m]) / at_m,
        "m_conv_3_5_10": (max(Mm[3][idx_m], Mm[5][idx_m], Mm[10][idx_m]) - min(Mm[3][idx_m], Mm[5][idx_m], Mm[10][idx_m])) / at_m,
        "m_slope_m20_5": side * (Mm[20][idx_m] - Mm[20][idx_m - 5]) / at_m,
        "m_spread_20_35": side * (Mm[20][idx_m] - Mm[35][idx_m]) / at_m,
    }
    m120, m168, m300 = (MM.get(p, [None] * (T + 1))[T] for p in (120, 168, 300))
    if None not in (m120, m168, m300):
        f["M_river_close_vs_m120"] = side * (cM - m120) / at_M
        f["M_river_aligned"] = 1.0 if (side * (m120 - m168) > 0 and side * (m168 - m300) > 0) else 0.0
    return f


# ------------------------------------------------------------------------------
# 统计工具
# ------------------------------------------------------------------------------
def stats(rs: list[float]) -> dict[str, Any]:
    n = len(rs)
    if n == 0:
        return {"n": 0}
    mu = sum(rs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
    return {
        "n": n, "sum_r": round(sum(rs), 2), "avg_r": round(mu, 3), "se": round(sd / math.sqrt(n), 3) if n > 1 else None,
        "win_rate": round(sum(1 for x in rs if x > 0) / n, 3), "median_r": round(sorted(rs)[n // 2], 3),
    }


def cart(rows: list[dict[str, Any]], feats: list[str], depth: int = 0, max_depth: int = 3, min_leaf: int = 8) -> dict[str, Any]:
    ys = [r["y"] for r in rows]
    node: dict[str, Any] = {"n": len(rows), "avg_r": round(sum(ys) / len(ys), 3), "win": round(sum(1 for y in ys if y > 0) / len(ys), 3)}
    if depth >= max_depth or len(rows) < 2 * min_leaf:
        return node
    base_sse = sum((y - node["avg_r"]) ** 2 for y in ys)
    best = None
    for ft in feats:
        vals = sorted((r["x"][ft], r["y"]) for r in rows if ft in r["x"])
        if len(vals) < 2 * min_leaf or len(vals) < len(rows):
            continue
        tot = sum(v[1] for v in vals)
        tot2 = sum(v[1] ** 2 for v in vals)
        s = s2 = 0.0
        for i in range(len(vals) - 1):
            s += vals[i][1]
            s2 += vals[i][1] ** 2
            nl = i + 1
            nr = len(vals) - nl
            if nl < min_leaf or nr < min_leaf or vals[i][0] == vals[i + 1][0]:
                continue
            sse = (s2 - s * s / nl) + ((tot2 - s2) - (tot - s) ** 2 / nr)
            if best is None or sse < best[0]:
                best = (sse, ft, (vals[i][0] + vals[i + 1][0]) / 2)
    if best is None or best[0] >= base_sse * 0.97:
        return node
    _, ft, thr = best
    node["split"] = f"{ft} <= {thr:.3f}"
    node["left"] = cart([r for r in rows if r["x"][ft] <= thr], feats, depth + 1, max_depth, min_leaf)
    node["right"] = cart([r for r in rows if r["x"][ft] > thr], feats, depth + 1, max_depth, min_leaf)
    return node


def tree_lines(node: dict[str, Any], indent: str = "") -> list[str]:
    head = f"n={node['n']} avgR={node['avg_r']:+.3f} win={node['win']:.0%}"
    if "split" not in node:
        return [indent + "叶: " + head]
    out = [indent + f"[{node['split']}]  ({head})"]
    out += [indent + "  是 →"] + tree_lines(node["left"], indent + "    ")
    out += [indent + "  否 →"] + tree_lines(node["right"], indent + "    ")
    return out


# ------------------------------------------------------------------------------
# 主流程
# ------------------------------------------------------------------------------
def main52() -> None:
    cfg = json.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
    pairs = [(p["macro"], p["micro"]) for p in cfg["fractal_pairs"]]
    codes = [s["symbol"].replace("KQ.i@", "") for s in cfg["symbols"]]
    print(f"[Run52] live pairs={pairs} symbols={len(codes)}", flush=True)

    # 1) 全历史 run48 D3+F2 信号 + X2_stag48 离场
    PAIRS: dict[tuple[str, str, str], dict[str, Any]] = {}
    all_sigs: list[dict[str, Any]] = []
    for code in codes:
        tick = TICK_MAP[code]
        for mac, mic in pairs:
            try:
                P = build_pair(code, mac, mic)
            except Exception as e:  # noqa: BLE001
                print(f"  ! load fail {code} {mac}->{mic}: {e}", flush=True)
                continue
            sigs, _ = generate_signals_v46(P["prep_macro"], P["prep_micro"], P["ds_macro"], P["ds_micro"], P["map"], mac, mic, D3_CFG, tick)
            P["sig_idx"] = sorted(s["entry_idx"] for s in sigs)
            bad = sum(1 for s in sigs if eval_gates(P, s["entry_idx"], s["side"], P["sig_idx"])[0] != "PASS")
            GATE_SELFCHECK[f"{code}|{mac}->{mic}"] = {"signals": len(sigs), "gate_mismatch": bad}
            P["sigs"] = []
            for s in sigs:
                sim = simulate_exit_v46(s, P["prep_micro"], P["ds_micro"], HOLD_MAX, EXIT_MODE, "causal_ohlc")
                rec = {
                    "code": code, "pair": f"{mac}->{mic}", "micro_tf": mic, "side": s["side"], "entry_idx": s["entry_idx"],
                    "entry_ts": s["entry_ts"], "branch": s["branch"], "ret_r": sim["ret_r"],
                    "net_r_1tick": sim["ret_r"] - 2 * tick / s["risk"], "best_fav_r": sim["best_fav_r"],
                }
                P["sigs"].append(rec)
                all_sigs.append(rec)
            PAIRS[(code, mac, mic)] = P
            print(f"  {code:9s} {mac:>4s}->{mic:<4s} micro_bars={P['prep_micro']['n']:6d} signals={len(sigs)}", flush=True)

    # 2) 样本
    samples = load_samples_0012()
    print(f"[Run52] 0012 entry samples (non-deleted) = {len(samples)}", flush=True)

    rows: list[dict[str, Any]] = []
    for smp in samples:
        r: dict[str, Any] = {k: smp[k] for k in ("id", "contract_id", "code", "mapping", "tf", "side", "anchor_open", "outcome")}
        rows.append(r)
        if smp["code"] is None:
            r["status"] = "out_of_universe"
            continue
        if smp["tf"] not in TF_SEC_EXT:
            r["status"] = "unsupported_tf"
            continue
        cutoff = decision_cutoff(smp)
        r["cutoff"] = cutoff
        per_pair = []
        for mac, mic in pairs:
            P = PAIRS.get((smp["code"], mac, mic))
            if P is None:
                continue
            mo = P["micro_open"]
            e_idx = bisect.bisect_left(mo, cutoff) - 1  # 判断K线收盘前最后一根已收盘小周期K线
            if e_idx < 300 or e_idx >= len(mo) - 1 or cutoff - mo[e_idx] > 3 * 86400:
                continue  # 小周期数据不覆盖该样本
            rtf, mult = ruler_for(smp["tf"], mic)
            try:
                rds, _ = load_tf(smp["code"], rtf)
            except Exception:
                continue
            ro = [b["time"] for b in rds]
            a_pos = bisect.bisect_right(ro, cutoff - 1) - 1
            per_pair.append({"pair": f"{mac}->{mic}", "P": P, "e_idx": e_idx, "ruler": rtf, "mult": mult, "ro": ro, "a_pos": a_pos})
        if not per_pair:
            r["status"] = "no_data_coverage"
            continue
        r["status"] = "evaluable"
        r["pairs_covered"] = [pp["pair"] for pp in per_pair]

        # 2a) 匹配
        for k in K_LIST:
            best_same = None
            best_opp = None
            for pp in per_pair:
                kk = k * pp["mult"]
                for s in pp["P"]["sigs"]:
                    pos = bisect.bisect_right(pp["ro"], s["entry_ts"]) - 1
                    off = pos - pp["a_pos"]
                    if abs(off) > kk:
                        continue
                    cand = (abs(off), off, pp["pair"], s)
                    if s["side"] == smp["side"]:
                        if best_same is None or cand[0] < best_same[0]:
                            best_same = cand
                    elif best_opp is None or cand[0] < best_opp[0]:
                        best_opp = cand
            if best_same:
                r[f"k{k}"] = "hit"
                r[f"k{k}_off"] = best_same[1]
                r[f"k{k}_pair"] = best_same[2]
                r[f"k{k}_sig_r"] = round(best_same[3]["ret_r"], 3)
                r[f"k{k}_sig_net"] = round(best_same[3]["net_r_1tick"], 3)
            elif best_opp:
                r[f"k{k}"] = "dir_conflict"
                r[f"k{k}_pair"] = best_opp[2]
            else:
                r[f"k{k}"] = "miss"

        # 2b) 门控解剖 (各 k 下窗口内最深到达层)
        for k in K_LIST:
            deepest = (-1, "", "", None)
            for pp in per_pair:
                kk = k * pp["mult"]
                P = pp["P"]
                lo_t = pp["ro"][max(0, pp["a_pos"] - kk)]
                hi_pos = pp["a_pos"] + kk + 1
                hi_t = pp["ro"][hi_pos] if hi_pos < len(pp["ro"]) else 10 ** 12
                i0 = bisect.bisect_left(P["micro_open"], lo_t)
                i1 = bisect.bisect_left(P["micro_open"], hi_t)
                for idx_m in range(max(i0, 1), min(i1, P["prep_micro"]["n"] - 1)):
                    st, why = eval_gates(P, idx_m, smp["side"], P["sig_idx"])
                    si = STAGE_IDX[st]
                    if si > deepest[0]:
                        deepest = (si, st, why, pp["pair"])
            r[f"k{k}_deepest"] = deepest[1]
            r[f"k{k}_deepest_why"] = deepest[2]
            r[f"k{k}_deepest_pair"] = deepest[3]

        # 2c) 当刻门控 + 假想入场结果 (按样本周期选小周期)
        tfs = TF_SEC_EXT[smp["tf"]]
        want = "60m" if tfs >= 3600 else ("30m" if tfs >= 1800 else ("15m" if tfs >= 900 else "10m"))
        cands = [pp for pp in per_pair if pp["P"]["micro_tf"] == want] or per_pair
        pp = cands[0]
        P, e_idx = pp["P"], pp["e_idx"]
        st, why = eval_gates(P, e_idx, smp["side"], P["sig_idx"])
        r["anchor_pair"] = pp["pair"]
        r["anchor_gate"] = st
        r["anchor_gate_why"] = why
        pm = P["prep_micro"]
        side = smp["side"]
        H, L, C, A = pm["H"], pm["L"], pm["C"], pm["A"]
        if A[e_idx]:
            tick = TICK_MAP[smp["code"]]
            entry_p = C[e_idx]
            sl_p = (max(H[e_idx], H[e_idx - 1]) + tick) if side == -1 else (min(L[e_idx], L[e_idx - 1]) - tick)
            risk = max(abs(entry_p - sl_p), 0.5 * A[e_idx])
            tr = {"side": side, "entry_idx": e_idx, "entry_ts": P["micro_open"][e_idx], "entry_p": entry_p, "risk": risk, "pair": pp["pair"]}
            sim = simulate_exit_v46(tr, pm, P["ds_micro"], HOLD_MAX, EXIT_MODE, "causal_ohlc")
            r["hyp_r"] = round(sim["ret_r"], 3)
            r["hyp_net_r"] = round(sim["ret_r"] - 2 * tick / risk, 3)
            r["hyp_mfe_r"] = round(sim["best_fav_r"], 3)
            r["hyp_exit"] = sim["exit_reason"]
            r["hyp_stop_ticks"] = round(risk / tick, 1)
            r["feat"] = sample_features(P, e_idx, side)

    ev = [r for r in rows if r.get("status") == "evaluable"]

    # 3) 汇总
    res: dict[str, Any] = {
        "meta": {
            "run": 52, "strategy": "run48 D3_Minimal_Combo + F2_anti_chop + X2_stag48_unlim_runner (raw signals, no portfolio filter)",
            "pairs": [f"{a}->{b}" for a, b in pairs], "symbols": codes, "k_list": list(K_LIST),
            "samples_total": len(rows), "samples_evaluable": len(ev),
            "status_counts": dict(sorted(defaultdict(int, {}).items())),
        },
    }
    sc: dict[str, int] = defaultdict(int)
    for r in rows:
        sc[r.get("status", "?")] += 1
    res["meta"]["status_counts"] = dict(sc)
    res["meta"]["gate_selfcheck_total_mismatch"] = sum(v["gate_mismatch"] for v in GATE_SELFCHECK.values())
    res["meta"]["gate_selfcheck"] = GATE_SELFCHECK
    res["meta"]["mapping_counts"] = dict(_count(r["mapping"] for r in rows))
    res["signals_all"] = {"gross": stats([s["ret_r"] for s in all_sigs]), "net_1tick": stats([s["net_r_1tick"] for s in all_sigs])}
    res["signals_by_pair"] = {
        p: {"gross": stats([s["ret_r"] for s in all_sigs if s["pair"] == p]), "net_1tick": stats([s["net_r_1tick"] for s in all_sigs if s["pair"] == p])}
        for p in res["meta"]["pairs"]
    }

    match: dict[str, Any] = {}
    for k in K_LIST:
        cnt = _count(r[f"k{k}"] for r in ev)
        hits = [r for r in ev if r[f"k{k}"] == "hit"]
        misses = [r for r in ev if r[f"k{k}"] == "miss"]
        conf = [r for r in ev if r[f"k{k}"] == "dir_conflict"]
        match[f"k{k}"] = {
            "counts": dict(cnt),
            "recall": round(len(hits) / len(ev), 3) if ev else None,
            "offset_dist": dict(sorted(_count(r[f"k{k}_off"] for r in hits).items())),
            "hit_pair_dist": dict(_count(r[f"k{k}_pair"] for r in hits)),
            "matched_signal_r": stats([r[f"k{k}_sig_net"] for r in hits]),
            "hyp_net_r_hit": stats([r["hyp_net_r"] for r in hits if "hyp_net_r" in r]),
            "hyp_net_r_miss": stats([r["hyp_net_r"] for r in misses if "hyp_net_r" in r]),
            "hyp_net_r_conflict": stats([r["hyp_net_r"] for r in conf if "hyp_net_r" in r]),
            "deepest_stage_of_misses": dict(sorted(_count(r[f"k{k}_deepest"] for r in misses).items(), key=lambda kv: STAGE_IDX.get(kv[0], 99))),
            "deepest_reason_of_misses": dict(_count(f"{r[f'k{k}_deepest']}|{r[f'k{k}_deepest_why']}" for r in misses).most_common(25)),
            "by_sample_tf": {tf: {"n": sum(1 for r in ev if r["tf"] == tf), "hit": sum(1 for r in hits if r["tf"] == tf)} for tf in sorted({r["tf"] for r in ev}, key=lambda t: TF_SEC_EXT[t])},
            "by_side": {sd: {"n": sum(1 for r in ev if r["side"] == v), "hit": sum(1 for r in hits if r["side"] == v)} for sd, v in (("long", 1), ("short", -1))},
        }
        # 各最深门控层的漏样本假想收益
        per_stage = defaultdict(list)
        for r in misses:
            if "hyp_net_r" in r:
                per_stage[r[f"k{k}_deepest"]].append(r["hyp_net_r"])
        match[f"k{k}"]["miss_hyp_net_r_by_deepest_stage"] = {s: stats(v) for s, v in sorted(per_stage.items(), key=lambda kv: STAGE_IDX.get(kv[0], 99))}
    res["match"] = match

    # 当刻门控 (不加窗口)
    res["anchor_gate"] = {
        "stage_counts": dict(sorted(_count(r["anchor_gate"] for r in ev).items(), key=lambda kv: STAGE_IDX.get(kv[0], 99))),
        "reason_counts": dict(_count(f"{r['anchor_gate']}|{r['anchor_gate_why']}" for r in ev).most_common(30)),
        "hyp_net_r_by_stage": {
            s: stats([r["hyp_net_r"] for r in ev if r["anchor_gate"] == s and "hyp_net_r" in r])
            for s in STAGES if any(r["anchor_gate"] == s for r in ev)
        },
        "hyp_net_r_all_evaluable": stats([r["hyp_net_r"] for r in ev if "hyp_net_r" in r]),
        "hyp_gross_r_all_evaluable": stats([r["hyp_r"] for r in ev if "hyp_r" in r]),
    }

    # 4) 假设生成：k=DISSECT_K 下漏样本 → 回归树 (目标=假想净R)
    misses = [r for r in ev if r[f"k{DISSECT_K}"] in ("miss", "dir_conflict") and r.get("feat") and "hyp_net_r" in r]
    feats = sorted({f for r in misses for f in r["feat"]} - {"M_river_close_vs_m120", "M_river_aligned"})
    feats = [f for f in feats if all(f in r["feat"] for r in misses)]
    tree = cart([{"x": r["feat"], "y": max(-1.5, min(6.0, r["hyp_net_r"]))} for r in misses], feats) if len(misses) >= 20 else None
    uni = []
    for ft in feats:
        vals = sorted((r["feat"][ft], r["hyp_net_r"]) for r in misses)
        bestu = None
        for i in range(12, len(vals) - 12):
            lo = [v[1] for v in vals[: i + 1]]
            hi = [v[1] for v in vals[i + 1 :]]
            gap = abs(sum(lo) / len(lo) - sum(hi) / len(hi))
            if bestu is None or gap > bestu[0]:
                bestu = (gap, vals[i][0], stats(lo), stats(hi))
        if bestu:
            uni.append({"feature": ft, "threshold": round(bestu[1], 3), "le": bestu[2], "gt": bestu[3], "gap": round(bestu[0], 3)})
    uni.sort(key=lambda u: -u["gap"])
    res["hypothesis_mining"] = {
        "population": f"k={DISSECT_K} 下 miss + dir_conflict 且可计算假想结果的样本",
        "n": len(misses), "target": "hyp_net_r (X2_stag48, 扣1跳双边), 树训练时截尾到 [-1.5, 6]",
        "tree": tree, "tree_text": tree_lines(tree) if tree else [], "univariate_top": uni[:10],
        "caveat": "仅用于生成候选规则假设；样本为人工后视挑选，树结果不得直接并入主干。",
    }

    # 5) 0015 NiceTrend 附录
    app = []
    for f in sorted(SAMPLE_DIR_0015.glob("S-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted"):
            continue
        code, mapping = map_contract(d["contract_id"])
        segs = d.get("ma_segments") or []
        if not segs or code is None:
            app.append({"id": d["id"], "tf": d["timeframe"], "status": "no_span_or_out_of_universe"})
            continue
        t0 = min(s["start_time"] for s in segs)
        t1 = max(s["end_time"] for s in segs)
        side = 1 if d.get("evolution_direction") == "long" else -1
        same = [s for s in all_sigs if s["code"] == code and t0 <= s["entry_ts"] <= t1 and s["side"] == side]
        opp = [s for s in all_sigs if s["code"] == code and t0 <= s["entry_ts"] <= t1 and s["side"] != side]
        app.append({
            "id": d["id"], "code": code, "tf": d["timeframe"], "side": side, "span": [t0, t1],
            "span_text": [dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d %H:%M"), dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d %H:%M")],
            "same_dir_signals": len(same), "opp_dir_signals": len(opp),
            "same_dir_pairs": dict(_count(s["pair"] for s in same)),
            "same_dir_net_r": stats([s["net_r_1tick"] for s in same]),
        })
    res["appendix_0015"] = app

    # 输出
    out_rows = []
    for r in rows:
        rr = {k: v for k, v in r.items() if k != "feat"}
        rr["anchor_text"] = dt.datetime.utcfromtimestamp(r["anchor_open"]).strftime("%Y-%m-%d %H:%M")
        if r.get("feat"):
            rr.update({f"f_{k}": round(v, 4) for k, v in r["feat"].items()})
        out_rows.append(rr)
    res["samples"] = out_rows
    (RUN_DIR / "run52_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    cols: list[str] = []
    for rr in out_rows:
        for k in rr:
            if k not in cols:
                cols.append(k)
    with open(RUN_DIR / "run52_samples.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for rr in out_rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in rr.items()})
    print("[Run52] done ->", RUN_DIR / "run52_results.json", flush=True)


def _count(it) -> "Counter":
    from collections import Counter
    return Counter(it)




# ==============================================================================
# ======================  Run 53 新增部分  ======================
# ==============================================================================
# 以下 4 个函数为 Run 48 run.py (HEAD 4c1ac10) 第 1009~1131 行原文内联
def filter_portfolio_mode(simulated_trades: list[dict[str, Any]], mode: str = "Safe_Pyramiding") -> list[dict[str, Any]]:
    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for st in simulated_trades:
        e_idx = st["entry_idx"]
        active = [o for o in active if o["exit_idx"] >= e_idx]
        if mode == "Single_Pos":
            if len(active) == 0:
                accepted.append(st)
                active.append(st)
        elif mode == "Safe_Pyramiding":
            if all(o["breakeven_idx"] is not None and o["breakeven_idx"] < e_idx for o in active):
                accepted.append(st)
                active.append(st)
        else:
            accepted.append(st)
            active.append(st)
    return accepted


def filter_unified_multitf_account_list(all_pair_sims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """与 Run 48 filter_unified_multitf_account (Safe_Pyramiding) 逻辑一致，返回入选单列表。输入须已平移到收盘时间戳。"""
    pair_prio = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "60m->15m": 3, "120m->10m": 4, "60m->10m": 5}
    sorted_sims = sorted(all_pair_sims, key=lambda x: (x["entry_ts"], pair_prio.get(x.get("pair", ""), 9)))
    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for st in sorted_sims:
        e_ts = st["entry_ts"]
        active = [o for o in active if o["exit_ts"] >= e_ts]
        if all(o["breakeven_ts"] is not None and o["breakeven_ts"] < e_ts for o in active):
            accepted.append(st)
            active.append(st)
    return accepted


def check_minimal_3param_5ma_ub(M_micro, C_micro, O_micro, A_micro, idx_m, side, upper: float) -> bool:
    """H2: 与 check_minimal_3param_5ma(strict_deep_fan=True) 完全相同，仅距离上限 1.75 → upper (新增区间 1.75 < d <= upper)。"""
    if idx_m < 40:
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    for k in range(idx_m - 4, idx_m + 1):
        if any(M_micro[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False
    d20_35_now = side * (M_micro[20][idx_m] - M_micro[35][idx_m])
    d20_35_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if d20_35_now <= 0 or d20_35_now < d20_35_prev3:
        return False
    for k in range(idx_m - 3, idx_m + 1):
        if side * (C_micro[k] - M_micro[20][k]) < 0.0:
            return False
    if not any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m)):
        return False
    if side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1]) <= 0 or side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1]) <= 0:
        return False
    cm, om = C_micro[idx_m], O_micro[idx_m]
    if side == -1:
        if not (cm < om and cm <= min(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    else:
        if not (cm > om and cm >= max(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    d = side * (cm - M_micro[20][idx_m]) / at
    return 1.75 < d <= upper


def turn_m3m5(M_micro, idx_m: int, side: int) -> bool:
    """H3: MA3/MA5 双线拐头 —— 当根 MA3、MA5 同步顺势 (>0)，且前 3 根内 MA3 曾逆势 (有回踩)。"""
    if idx_m < 5:
        return False
    vals = [M_micro[3][k] for k in range(idx_m - 4, idx_m + 1)] + [M_micro[5][idx_m], M_micro[5][idx_m - 1]]
    if any(v is None for v in vals):
        return False
    if side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1]) <= 0 or side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1]) <= 0:
        return False
    return any(side * (M_micro[3][k] - M_micro[3][k - 1]) < 0 for k in range(idx_m - 3, idx_m))


def generate_signals_v53(P: dict[str, Any], tick_size: float, var: dict[str, Any]) -> list[dict[str, Any]]:
    """
    D3_Minimal_Combo + F2_anti_chop 的逐行复刻 (仅保留 D3 实际启用路径)，加 3 个单变量开关：
      var["h1_micro_touch"]: G6 触碰 = 原大周期 MA5/10/20 触碰 OR 小周期近3根极值回踩到小 MA10 (+0.2ATR)；大周期 MA35 防守底线不变
      var["h2_upper"]:       D1 深扇区上限 1.75 → upper，新增区间严格隔离为 (1.75, upper]
      var["h3_turn35"]:      L0 中 check_true_turn_sync 未通过时，允许 MA3/5 双线拐头替代 (L0 其余条件不变)
    """
    prep_macro, prep_micro, ds_micro = P["prep_macro"], P["prep_micro"], P["ds_micro"]
    map_macro_to_micro = P["map"]
    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]
    h1, h2u, h3 = var.get("h1_micro_touch", False), var.get("h2_upper"), var.get("h3_turn35", False)
    trades: list[dict[str, Any]] = []
    last_micro_idx = -999
    for T in range(65, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue
        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (M_macro[p][T] for p in (3, 5, 10, 20, 35, 60))
        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue
        side = -1 if is_short_env else +1
        slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M
        d5_recent = side * (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
        d5_prior = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
        true_trend_accel = abs(d5_recent - d5_prior)
        std_m20_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)
        slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
        spread_20_35_now = side * (m20_M - m35_M) / at_M
        m35_carrier_ok = (slope_m35_5 >= 0.25) and (spread_20_35_now >= 0.35) and (slope_m20 > -0.10) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)
        is_m35_unlock_branch = (not std_m20_ok) and m35_carrier_ok
        if not (std_m20_ok or m35_carrier_ok):
            continue
        slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
        std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
        if not std_f2_order or slope_m60_5 < -0.05:
            continue
        if fan_spread < 0.45:
            continue
        cross_cnt = 0
        for k in range(max(1, T - 14), T + 1):
            d_curr = M_macro[10][k] - M_macro[20][k]
            d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
        if cross_cnt > (2 if is_m35_unlock_branch else 1):
            continue
        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        for idx_m in bars_m_inside:
            if idx_m - last_micro_idx < 6:
                continue
            if not valid_micro[idx_m] or idx_m < 35:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0:
                continue
            if any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                continue
            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            if hm - lm <= 0:
                continue
            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
            m3_m, m5_m, m10_m, m20_m, m35_m = (M_micro[p][idx_m] for p in (3, 5, 10, 20, 35))
            if is_m35_unlock_branch:
                if not (side * (cm - m20_M) >= -0.05 * at_M):
                    continue
                if side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M < -0.03:
                    continue
            if side == -1:
                touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                floor_ok = (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
                micro_touch = max(H_micro[idx_m - 2: idx_m + 1]) >= m10_m - 0.2 * at_m
            else:
                touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                floor_ok = (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
                micro_touch = min(L_micro[idx_m - 2: idx_m + 1]) <= m10_m + 0.2 * at_m
            via_h1 = False
            if not (touch_legacy and floor_ok):
                if h1 and floor_ok and micro_touch:
                    via_h1 = True
                else:
                    continue
            signed_dist_m20 = side * (cm - m20_m) / at_m
            signed_dist_m10 = side * (cm - m10_m) / at_m
            is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
            candle = ((cm < om) and (cm < m5_m)) if side == -1 else ((cm > om) and (cm > m5_m))
            s3_base_ok = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
            std_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and candle
            trig_base = s3_base_ok and std_sync_trig
            trig_min3 = (not trig_base) and check_minimal_3param_5ma(M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=True)
            trig_h3 = False
            if h3 and not (trig_base or trig_min3):
                trig_h3 = s3_base_ok and is_converged and candle and turn_m3m5(M_micro, idx_m, side)
            trig_h2 = False
            if h2u and not (trig_base or trig_min3 or trig_h3):
                trig_h2 = check_minimal_3param_5ma_ub(M_micro, C_micro, O_micro, A_micro, idx_m, side, h2u)
            if trig_base or trig_min3 or trig_h3 or trig_h2:
                if is_m35_unlock_branch:
                    br = "M35_Unlock"
                elif trig_base:
                    br = "L0_Base"
                elif trig_min3:
                    br = "Min3_5MA"
                elif trig_h3:
                    br = "H3_Turn35"
                else:
                    br = "H2_DeepFanExt"
                if via_h1:
                    br += "+H1_MicroTouch"
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = max(abs(entry_p - sl_p), 0.5 * at_m)
                trades.append({
                    "side": side, "entry_idx": idx_m, "entry_ts": ds_micro[idx_m]["time"],
                    "entry_time": ds_micro[idx_m].get("source_time", ""), "entry_p": entry_p, "risk": risk,
                    "pair": f"{P['macro_tf']}->{P['micro_tf']}", "branch": br, "dist_m20": round(signed_dist_m20, 3),
                })
                last_micro_idx = idx_m
                break
    return trades


VARIANTS53: dict[str, dict[str, Any]] = {
    "B0_run48_D3": {},
    "H1_micro_touch": {"h1_micro_touch": True},
    "H2a_deepfan_2.5": {"h2_upper": 2.5},
    "H2b_deepfan_3.0": {"h2_upper": 3.0},
    "H3_turn_m3m5": {"h3_turn35": True},
    "H_all_info_only": {"h1_micro_touch": True, "h2_upper": 3.0, "h3_turn35": True},
}
CUT_2025_06_53 = CUT_2025_06
CUT_2026_07_53 = CUT_2026_07


def period_of(ts: int) -> str:
    return "P1_pre2025-06" if ts < CUT_2025_06_53 else ("P2_2025-06~2026-07" if ts < CUT_2026_07_53 else "P3_post2026-07(OOS)")


def acct_metrics(trades: list[dict[str, Any]], key: str) -> dict[str, Any]:
    rs = [t[key] for t in trades]
    s = stats(rs)
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda x: (x["exit_ts"], x["entry_ts"])):
        eq += t[key]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    s["maxDD_R"] = round(dd, 2)
    return s


def main53() -> None:
    cfg = json.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
    pairs = [(p["macro"], p["micro"]) for p in cfg["fractal_pairs"]]
    codes = [s["symbol"].replace("KQ.i@", "") for s in cfg["symbols"]]
    print(f"[Run53] pairs={pairs} symbols={len(codes)} variants={list(VARIANTS53)}", flush=True)
    sims: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS53}
    PAIRS: dict[tuple[str, str, str], dict[str, Any]] = {}
    b0_equal_check = {"pairs": 0, "mismatch_pairs": 0}
    for code in codes:
        tick = TICK_MAP[code]
        for mac, mic in pairs:
            try:
                P = build_pair(code, mac, mic)
            except Exception as e:  # noqa: BLE001
                print(f"  ! load fail {code} {mac}->{mic}: {e}", flush=True)
                continue
            PAIRS[(code, mac, mic)] = P
            ref, _ = generate_signals_v46(P["prep_macro"], P["prep_micro"], P["ds_macro"], P["ds_micro"], P["map"], mac, mic, D3_CFG, tick)
            line = []
            for vname, var in VARIANTS53.items():
                sigs = generate_signals_v53(P, tick, var)
                if vname == "B0_run48_D3":
                    b0_equal_check["pairs"] += 1
                    if [(s["entry_idx"], s["side"], round(s["risk"], 9)) for s in sigs] != [(s["entry_idx"], s["side"], round(s["risk"], 9)) for s in ref]:
                        b0_equal_check["mismatch_pairs"] += 1
                for s in sigs:
                    sim = simulate_exit_v46(s, P["prep_micro"], P["ds_micro"], HOLD_MAX, EXIT_MODE, "causal_ohlc")
                    sec = TF_SECONDS[mic]
                    net = sim["ret_r"] - 2 * tick / s["risk"]
                    sims[vname].append({
                        "code": code, "pair": f"{mac}->{mic}", "side": s["side"], "branch": s["branch"],
                        "entry_idx": s["entry_idx"], "exit_idx": sim["exit_idx"], "breakeven_idx": sim["breakeven_idx"],
                        "entry_ts": int(s["entry_ts"]) + sec, "exit_ts": int(sim["exit_ts"]) + sec,
                        "breakeven_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
                        "open_ts": int(s["entry_ts"]),
                        "gross_r": sim["ret_r"], "net_r": net, "stop_ticks": s["risk"] / tick,
                    })
                line.append(f"{vname.split('_')[0]}={len(sigs)}")
            print(f"  {code:9s} {mac:>4s}->{mic:<4s} " + " ".join(line), flush=True)

    res: dict[str, Any] = {"meta": {
        "run": 53, "pairs": [f"{a}->{b}" for a, b in pairs], "symbols": codes, "variants": VARIANTS53,
        "exit": EXIT_MODE, "cost": "1 tick per side (net_r = gross_r - 2*tick/risk)",
        "periods": {"P1": "< 2025-06-01", "P2": "2025-06-01 ~ 2026-07-01", "P3_OOS": ">= 2026-07-01 (live_monitor 上线前后新数据)"},
        "b0_equals_run48_generate_signals_v46": b0_equal_check,
    }}
    keyf = lambda t: (t["code"], t["pair"], t["entry_idx"], t["side"])  # noqa: E731
    b0_keys = {keyf(t) for t in sims["B0_run48_D3"]}
    b0_unified_keys: set = set()
    b0_unified_by_key: dict = {}
    for code in codes:
        for t in filter_unified_multitf_account_list([x for x in sims["B0_run48_D3"] if x["code"] == code]):
            b0_unified_keys.add(keyf(t))
            b0_unified_by_key[keyf(t)] = t
    summary: dict[str, Any] = {}
    for vname, lst in sims.items():
        keys = {keyf(t) for t in lst}
        added = [t for t in lst if keyf(t) not in b0_keys]
        lost = [t for t in sims["B0_run48_D3"] if keyf(t) not in keys]
        # 账户：每品种跨周期去重 Safe_Pyramiding、每周期对 Safe_Pyramiding
        acc_unified: list[dict[str, Any]] = []
        acc_pair: list[dict[str, Any]] = []
        for code in codes:
            per_code = [t for t in lst if t["code"] == code]
            acc_unified += filter_unified_multitf_account_list(per_code)
            for p in res["meta"]["pairs"]:
                acc_pair += filter_portfolio_mode(sorted([t for t in per_code if t["pair"] == p], key=lambda x: x["entry_idx"]), "Safe_Pyramiding")
        added_by_code = defaultdict(list)
        for t in added:
            added_by_code[t["code"]].append(t["net_r"])
        u_keys = {keyf(t) for t in acc_unified}
        u_in = [t["net_r"] for t in acc_unified if keyf(t) not in b0_unified_keys]
        u_out = [b0_unified_by_key[k]["net_r"] for k in b0_unified_keys - u_keys]

        def _var(x: list[float]) -> float:
            if len(x) < 2:
                return 0.0
            mu = sum(x) / len(x)
            return sum((v - mu) ** 2 for v in x) / (len(x) - 1)

        paired = {
            "entered_acct_n": len(u_in), "entered_acct_sum": round(sum(u_in), 2),
            "displaced_from_acct_n": len(u_out), "displaced_from_acct_sum": round(sum(u_out), 2),
            "delta_sum_net": round(sum(u_in) - sum(u_out), 2),
            "delta_se": round(math.sqrt(len(u_in) * _var(u_in) + len(u_out) * _var(u_out)), 2),
        }
        summary[vname] = {
            "raw": {"gross": stats([t["gross_r"] for t in lst]), "net": stats([t["net_r"] for t in lst])},
            "added_vs_B0": {
                "net": stats([t["net_r"] for t in added]),
                "gross": stats([t["gross_r"] for t in added]),
                "by_side": {sd: stats([t["net_r"] for t in added if t["side"] == v]) for sd, v in (("long", 1), ("short", -1))},
                "by_period": {pp: stats([t["net_r"] for t in added if period_of(t["open_ts"]) == pp]) for pp in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07(OOS)")},
                "by_pair": {p: stats([t["net_r"] for t in added if t["pair"] == p]) for p in res["meta"]["pairs"]},
                "by_branch": {b: stats([t["net_r"] for t in added if t["branch"] == b]) for b in sorted({t["branch"] for t in added})},
                "symbols_positive": sum(1 for v in added_by_code.values() if sum(v) > 0),
                "symbols_with_added": len(added_by_code),
                "by_symbol_sum_net": {c: round(sum(v), 2) for c, v in sorted(added_by_code.items())},
                "median_stop_ticks": round(sorted(t["stop_ticks"] for t in added)[len(added) // 2], 1) if added else None,
            },
            "lost_vs_B0": {"net": stats([t["net_r"] for t in lost])},
            "acct_pair_safe_pyr": {"net": acct_metrics(acc_pair, "net_r"), "gross": acct_metrics(acc_pair, "gross_r")},
            "acct_crossTF_unified": {"paired_vs_B0": paired, "net": acct_metrics(acc_unified, "net_r"), "gross": acct_metrics(acc_unified, "gross_r"),
                                     "by_period_net": {pp: stats([t["net_r"] for t in acc_unified if period_of(t["open_ts"]) == pp]) for pp in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07(OOS)")},
                                     "by_side_net": {sd: stats([t["net_r"] for t in acc_unified if t["side"] == v]) for sd, v in (("long", 1), ("short", -1))}},
        }
    res["summary"] = summary

    # 用户样本召回 (k=5，日内 ≤240m)，复用 Run52 匹配口径
    samples = [s for s in load_samples_0012() if s["code"] is not None and s["tf"] in TF_SEC_EXT and TF_SEC_EXT[s["tf"]] <= 14400]
    recall: dict[str, Any] = {}
    for vname, lst in sims.items():
        by_cp = defaultdict(list)
        for t in lst:
            by_cp[(t["code"], t["pair"])].append(t)
        hit = tot = 0
        for smp in samples:
            cutoff = decision_cutoff(smp)
            ok_any = False
            matched = False
            for mac, mic in pairs:
                P = PAIRS.get((smp["code"], mac, mic))
                if P is None:
                    continue
                mo = P["micro_open"]
                e_idx = bisect.bisect_left(mo, cutoff) - 1
                if e_idx < 300 or e_idx >= len(mo) - 1 or cutoff - mo[e_idx] > 3 * 86400:
                    continue
                rtf, mult = ruler_for(smp["tf"], mic)
                ro = [b["time"] for b in load_tf(smp["code"], rtf)[0]]
                a_pos = bisect.bisect_right(ro, cutoff - 1) - 1
                ok_any = True
                for t in by_cp[(smp["code"], f"{mac}->{mic}")]:
                    if t["side"] != smp["side"]:
                        continue
                    pos = bisect.bisect_right(ro, t["open_ts"]) - 1
                    if abs(pos - a_pos) <= 5 * mult:
                        matched = True
                        break
                if matched:
                    break
            if ok_any:
                tot += 1
                hit += matched
        recall[vname] = {"intraday_samples": tot, "hit_k5": hit, "recall": round(hit / tot, 3) if tot else None}
    res["sample_recall_k5_intraday"] = recall
    (RUN_DIR / "run53_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("[Run53] done", flush=True)


if __name__ == "__main__":
    main53()
