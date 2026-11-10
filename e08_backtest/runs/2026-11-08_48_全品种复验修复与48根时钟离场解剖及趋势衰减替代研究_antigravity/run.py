#!/usr/bin/env python3
"""
Run 48: 全品种复验修复 (StrictD1 + 真实Tick + 收盘时间戳 + 无偏随机) 与 48 根时钟离场解剖及无时钟趋势跟随研究
========================================================================================================================
本脚本 100% 独立自包含 (零外部 Run 脚本依赖)，完整闭环解决 Run 47 (Claude 全库复验) 与对话 7c04d14a (独立化审查) 指出的全部问题：

1. 策略与离场核心发现闭环：
   - 【解剖 hold_bars_max=48 (time 离场) 假象】：
     对 hold_bars_max ∈ {24, 36, 48, 72, 96, 144, 192, 9999(无时钟)} 做全量 14 品种 × 6 周期对敏感性扫描，
     并对第 48 根触发 time 强平的订单按“是否已触及 +2.0R (hit2R vs no2R)”做逐笔归宿追踪。
     证实：完全取消 48 根时钟 (hmax=9999) 后，原先被 48 根截断的 171 笔 hit2R 趋势单自然转化为 leg2_ma20_cross (+1145.5R)，
     其总收益反而比 48 根强平高出 +8.15R (+726.88R -> +735.03R)；而 43 笔满 48 根仍未触及 +2R 的滞涨单 (no2R) 若不平仓，
     有 79% (34/43) 最终滑向初始止损 (-12.73R)。
   - 【分离“未达 +2R 滞涨超时”与“二仓无时钟趋势跟随” (X2_stag48_unlim_runner / X2_stag36_unlim_runner)】：
     未达 +2R 的滞涨单在 48 根 (或 36 根) 超时离场 (stagnant_no2r)；一旦触及 +2.0R 完成半仓锁利与 +0.3R 保本提档，
     彻底废除二仓的时间上限，纯粹依靠 MA20 宽轨 (leg2_ma20_cross) 与 +4R (55%) 移动止损跟随到底。
   - 【修复 D1 (check_minimal_3param_5ma) 在 <=1.2 ATR 浅回调区的旁路漏单 (StrictD1)】：
     严格限定 D1 仅在深扇面区 (1.2 < signed_dist_m20 <= 1.75) 解锁触发，防止 signed_dist_m20 <= 1.2 内未通过
     check_true_turn_sync 的低质量信号从 D1 漏入 (剔除 207 笔低效漏单，提升单笔均值与多头净收益)。

2. 工程与统计严谨性修复：
   - 补齐 X2 离场下的单步消融阶梯 (L0_Base_X2 -> D1_Strict_X2 -> D2_M35_X2 -> D3_Strict_X2)；
   - 全量 14 个 curated 主力连续指数 + 1 个 tianqin_live 附录品种 (sn) + 真实合约 DCE.p2701，逐品种匹配真实 tick_size；
   - 跨级别共享账户 (Unified_MultiTF_Safe_Pyramiding) 统一按 K 线收盘时间戳 (time + tf_sec) 排序；
   - 修复 200-Seed 随机基准的时间排序偏差 (先在随机洗牌序列上按冷却 >=6 贪心抽满 target_n 笔，再按时间排序)；
   - 增加全周期对 1-Tick 实盘滑点/冲击成本压力测试，量化 60m/30m/15m 与 10m 周期的真实抗成本厚度；
   - 修复 _infer_tf_label 在商品期货 240m 周期因日夜盘休市间隔推断为 480m 的问题，以及 X0/X1 legacy 分支与 Run 43 的逐字对齐。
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
# Live Monitor 适配器标准接口 (修复 240m 推断 Bug、支持 StrictD1 与 sideways_filter 映射)
# ==============================================================================
def _infer_tf_label(ds: list[dict[str, Any]]) -> str:
    """
    修复 7c04d14a 审查指出的商品期货 240m 休市间隔偏差：
    商品期货 240m 相邻 K 线日内间隔为 14400s (240m)，跨日/夜盘间隔为 28800s+，
    因此取正时间差的 10% 分位数 (最小常规间隔) 映射到标准周期桶，避免中位数落入 28800s ("480m")。
    """
    if len(ds) < 3:
        return "60m"
    diffs = sorted(
        int(ds[i]["time"]) - int(ds[i - 1]["time"])
        for i in range(1, min(len(ds), 80))
        if int(ds[i]["time"]) > int(ds[i - 1]["time"])
    )
    if not diffs:
        return "60m"
    sec = diffs[max(0, len(diffs) // 10)]
    standard_buckets = [
        (60, "1m"), (180, "3m"), (300, "5m"), (600, "10m"),
        (900, "15m"), (1800, "30m"), (3600, "60m"), (7200, "120m"),
        (14400, "240m"), (86400, "1d"),
    ]
    best_sec, best_label = min(standard_buckets, key=lambda b: abs(sec - b[0]))
    if abs(sec - best_sec) <= best_sec * 0.25:
        return best_label
    return f"{max(1, sec // 60)}m"


def generate_clean_signals(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    entry_mode: str = "D3_Minimal_Combo",
    sideways_filter: str = "F2_anti_chop",
    tick_size: float = 2.0,
) -> list[dict[str, Any]]:
    """
    Live Monitor 标准信号生成入口：
    - 默认 ("D3_Minimal_Combo" / "D3_Strict_Combo" / "S4B_pure_sync") 执行修复后的 D3_Strict_Combo：
      即 L0_Run43_Base + D1_Minimal_3Param_5MA (strict_min3_deep_fan=True) + D2_Minimal_M35_ClearM20
    - 若传入 "D3_Orig_Run46" 则使用 strict_min3_deep_fan=False；
    - 若传入 "L0_Run43_Base" 则仅运行 L0 基准。
    """
    macro_tf = _infer_tf_label(ds_macro)
    micro_tf = _infer_tf_label(ds_micro)
    is_l0_only = entry_mode == "L0_Run43_Base"
    use_strict_d1 = entry_mode != "D3_Orig_Run46"
    disable_f2 = sideways_filter in ("none", "F0_none", "off", False)
    cfg = {
        "use_e2_cond_s3": False,
        "use_e3_12param_knot": False,
        "use_minimal_3param_5ma": not is_l0_only,
        "strict_min3_deep_fan": use_strict_d1,
        "use_m35_unlock": False,
        "use_minimal_m35_unlock": not is_l0_only,
        "use_trumpet_20_35": False,
        "disable_f2_chop": disable_f2,
    }
    sigs, _ = generate_signals_v46(
        prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, macro_tf, micro_tf, cfg, tick_size
    )
    return sigs


def simulate_single_exit_trajectory(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    hold_bars_max: int = 48,
    exit_mode: str = "X2_stag48_unlim_runner",
) -> dict[str, Any]:
    """Live Monitor 标准离场轨迹模拟入口。"""
    return simulate_exit_v46(tr, prep_micro, prep_micro.get("_bars"), hold_bars_max, exit_mode, "causal_ohlc")


def evaluate_portfolio_modes(
    simulated_trades: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> dict[str, Any]:
    acc = filter_portfolio_mode(simulated_trades, mode)
    m = compute_r_metrics(acc)
    m["count"] = m["n"]
    return m


# ==============================================================================
# 仓位门控、跨级别共享账户 (按收盘时间戳排序) 与 R 统计指标
# ==============================================================================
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


def shift_sims_to_bar_close(sims: list[dict[str, Any]], micro_tf: str) -> list[dict[str, Any]]:
    """
    修复 Run 47 指出的跨级别账户时间戳偏差：
    天勤 K 线 time 字段为该 bar 的开盘时间，而入场、保本提档与平仓均发生在该 bar 收盘 (time + tf_sec)。
    """
    tf_sec = TF_SECONDS.get(micro_tf, 3600)
    out: list[dict[str, Any]] = []
    for s in sims:
        be_ts = s.get("breakeven_ts")
        out.append({
            **s,
            "entry_ts": int(s["entry_ts"]) + tf_sec,
            "exit_ts": int(s["exit_ts"]) + tf_sec,
            "breakeven_ts": (int(be_ts) + tf_sec) if be_ts is not None else None,
        })
    return out


def filter_unified_multitf_account(
    all_pair_sims: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> dict[str, Any]:
    pair_prio = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "60m->15m": 3, "120m->10m": 4, "60m->10m": 5}
    sorted_sims = sorted(all_pair_sims, key=lambda x: (x["entry_ts"], pair_prio.get(x.get("pair", ""), 9)))

    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    max_unprotected = 0
    max_concurrent = 0

    for st in sorted_sims:
        e_ts = st["entry_ts"]
        active = [o for o in active if o["exit_ts"] >= e_ts]
        if mode == "Single_Pos":
            if len(active) == 0:
                accepted.append(st)
                active.append(st)
        elif mode == "Safe_Pyramiding":
            all_be = all(o["breakeven_ts"] is not None and o["breakeven_ts"] < e_ts for o in active)
            if all_be:
                accepted.append(st)
                active.append(st)
        unprot = sum(1 for o in active if o["breakeven_ts"] is None or o["breakeven_ts"] > e_ts)
        if unprot > max_unprotected:
            max_unprotected = unprot
        if len(active) > max_concurrent:
            max_concurrent = len(active)

    metrics = compute_r_metrics(accepted)
    metrics["max_unprotected_pos"] = max_unprotected
    metrics["max_concurrent_pos"] = max_concurrent
    return metrics


def compute_r_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {
            "n": 0, "sumR": 0.0, "avgR": 0.0, "pfR": 0.0, "win": 0.0, "maxDD_R": 0.0,
            "pre2607_n": 0, "pre2607_sumR": 0.0, "post2607_n": 0, "post2607_sumR": 0.0,
            "long_n": 0, "long_sumR": 0.0, "short_n": 0, "short_sumR": 0.0,
        }
    n = len(trades)
    rs = [t["ret_r"] for t in trades]
    sum_r = sum(rs)
    avg_r = sum_r / n
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf_r = (gw / gl) if gl > 0 else (99.9 if gw > 0 else 0.0)
    win = sum(1 for r in rs if r > 0) / n

    by_exit = sorted(trades, key=lambda x: (x.get("exit_ts", 0), x.get("entry_ts", 0)))
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in by_exit:
        eq += t["ret_r"]
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    pre_trades = [t for t in trades if t["entry_ts"] < CUT_2026_07]
    post_trades = [t for t in trades if t["entry_ts"] >= CUT_2026_07]
    long_trades = [t for t in trades if t["side"] == 1]
    short_trades = [t for t in trades if t["side"] == -1]

    return {
        "n": n,
        "sumR": round(sum_r, 2),
        "avgR": round(avg_r, 3),
        "pfR": round(min(pf_r, 99.9), 2),
        "win": round(win * 100, 1),
        "maxDD_R": round(max_dd, 2),
        "pre2607_n": len(pre_trades),
        "pre2607_sumR": round(sum(t["ret_r"] for t in pre_trades), 2),
        "post2607_n": len(post_trades),
        "post2607_sumR": round(sum(t["ret_r"] for t in post_trades), 2),
        "long_n": len(long_trades),
        "long_sumR": round(sum(t["ret_r"] for t in long_trades), 2),
        "short_n": len(short_trades),
        "short_sumR": round(sum(t["ret_r"] for t in short_trades), 2),
    }


# ==============================================================================
# 修复 Run 47 指出的随机抽样时间排序偏差: 先在洗牌序列上贪心抽满 target_n 再按时间排序
# ==============================================================================
def run_random_baseline_200seeds(
    env_pool: list[tuple[int, int]],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    target_n: int,
    strat_sumR: float,
    strat_avgR: float,
    portfolio_mode: str = "Safe_Pyramiding",
    exit_mode: str = "X2_dual_scale_ma20",
    n_seeds: int = 200,
    tick_size: float = 2.0,
) -> dict[str, Any]:
    """
    无时间偏差的 200-Seed 同宏观门控随机基准：
    - 在随机打乱的 env_pool 上按冷却 >= 6 贪心抽取恰好 target_n 个非重叠候选点，
      随后再按时间排序送入 filter_portfolio_mode，彻底消除旧版“抽 2*target_n 排序后截取前 target_n 导致偏向前半段历史”的偏差。
    """
    if not env_pool or target_n <= 0:
        return {
            "p5_sumR": 0.0, "p50_sumR": 0.0, "p95_sumR": 0.0,
            "p50_avgR": 0.0, "p95_avgR": 0.0, "pval_sumR": 1.0, "pval_avgR": 1.0,
        }

    H_m, L_m, C_m, A_m = prep_micro["H"], prep_micro["L"], prep_micro["C"], prep_micro["A"]

    sim_cache: dict[tuple[int, int], dict[str, Any]] = {}
    for idx_m, side in env_pool:
        if (idx_m, side) in sim_cache:
            continue
        at_m = A_m[idx_m] or 1.0
        ep = C_m[idx_m]
        sl = (max(H_m[idx_m], H_m[idx_m - 1]) + tick_size) if side == -1 else (min(L_m[idx_m], L_m[idx_m - 1]) - tick_size)
        rk = max(abs(ep - sl), 0.5 * at_m)
        tr = {
            "side": side,
            "entry_idx": idx_m,
            "entry_ts": ds_micro[idx_m]["time"],
            "entry_p": ep,
            "risk": rk,
        }
        sim_cache[(idx_m, side)] = simulate_exit_v46(tr, prep_micro, ds_micro, 48, exit_mode, "causal_ohlc")

    sum_rs: list[float] = []
    avg_rs: list[float] = []

    for seed in range(n_seeds):
        rng = random.Random(1000 + seed)
        shuffled = list(env_pool)
        rng.shuffle(shuffled)
        picked: list[tuple[int, int]] = []
        for cand in shuffled:
            if all(abs(cand[0] - p[0]) >= 6 for p in picked):
                picked.append(cand)
                if len(picked) >= target_n:
                    break
        picked.sort(key=lambda x: x[0])
        sims = [sim_cache[cand] for cand in picked]
        acc = filter_portfolio_mode(sims, portfolio_mode)
        sr = sum(t["ret_r"] for t in acc)
        ar = (sr / len(acc)) if acc else 0.0
        sum_rs.append(sr)
        avg_rs.append(ar)

    sum_rs.sort()
    avg_rs.sort()
    p5_idx = int(0.05 * n_seeds)
    p50_idx = int(0.50 * n_seeds)
    p95_idx = int(0.95 * n_seeds)
    pval_sum = sum(1 for x in sum_rs if x >= strat_sumR) / n_seeds
    pval_avg = sum(1 for x in avg_rs if x >= strat_avgR) / n_seeds

    return {
        "p5_sumR": round(sum_rs[p5_idx], 2),
        "p50_sumR": round(sum_rs[p50_idx], 2),
        "p95_sumR": round(sum_rs[p95_idx], 2),
        "p50_avgR": round(avg_rs[p50_idx], 3),
        "p95_avgR": round(avg_rs[p95_idx], 3),
        "pval_sumR": round(pval_sum, 3),
        "pval_avgR": round(pval_avg, 3),
    }


# ==============================================================================
# Run 48 主实验流水线
# ==============================================================================
def get_stage_configs() -> dict[str, dict[str, Any]]:
    off = {
        "use_e2_cond_s3": False,
        "use_e3_12param_knot": False,
        "use_minimal_3param_5ma": False,
        "strict_min3_deep_fan": False,
        "use_m35_unlock": False,
        "use_minimal_m35_unlock": False,
        "use_trumpet_20_35": False,
    }
    def c(exit_mode: str, **on: Any) -> dict[str, Any]:
        return {**off, **on, "exit": exit_mode}

    x4 = "X4_limit2r_decel"
    x2 = "X2_dual_scale_ma20"
    x2_unlim = "X2_unlim_9999"
    x2_stag48 = "X2_stag48_unlim_runner"
    x2_stag36 = "X2_stag36_unlim_runner"
    x2_post48_m10 = "X2_post48_ma10"

    return {
        # 1. X4 离场下的单变量对比
        "L0_Base_X4": c(x4),
        "D1_Orig_X4": c(x4, use_minimal_3param_5ma=True, strict_min3_deep_fan=False),
        "D1_Strict_X4": c(x4, use_minimal_3param_5ma=True, strict_min3_deep_fan=True),
        "D2_M35_X4": c(x4, use_minimal_m35_unlock=True),
        # 2. X2 离场下的完整单步消融阶梯 (补齐 Run 47 指出的 D1+X2, D2+X2 空缺)
        "L0_Base_X2": c(x2),
        "D1_Orig_X2": c(x2, use_minimal_3param_5ma=True, strict_min3_deep_fan=False),
        "D1_Strict_X2": c(x2, use_minimal_3param_5ma=True, strict_min3_deep_fan=True),
        "D2_M35_X2": c(x2, use_minimal_m35_unlock=True),
        "D3_Orig_X2": c(x2, use_minimal_3param_5ma=True, strict_min3_deep_fan=False, use_minimal_m35_unlock=True),
        "D3_Strict_X2": c(x2, use_minimal_3param_5ma=True, strict_min3_deep_fan=True, use_minimal_m35_unlock=True),
        # 3. 解除 48 根硬时钟后的无时钟/滞涨超时二仓跟随系列 (均基于 D3_Strict 入场)
        "D3_Strict_X2_Unlim9999": c(x2_unlim, use_minimal_3param_5ma=True, strict_min3_deep_fan=True, use_minimal_m35_unlock=True),
        "D3_Strict_X2_Stag48_UnlimRunner": c(x2_stag48, use_minimal_3param_5ma=True, strict_min3_deep_fan=True, use_minimal_m35_unlock=True),
        "D3_Strict_X2_Stag36_UnlimRunner": c(x2_stag36, use_minimal_3param_5ma=True, strict_min3_deep_fan=True, use_minimal_m35_unlock=True),
        "D3_Strict_X2_Post48_MA10": c(x2_post48_m10, use_minimal_3param_5ma=True, strict_min3_deep_fan=True, use_minimal_m35_unlock=True),
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    curated_dir = ROOT / "market-data" / "curated" / "tianqin"
    main_symbols = sorted(d.name for d in curated_dir.iterdir() if d.name.startswith("KQ.i@"))
    appendix_symbols = ["KQ.i@SHFE.sn"]
    all_symbols = main_symbols + appendix_symbols

    wave_pairs = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m")]
    thick_pairs = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m")]
    all_pairs = wave_pairs + [("60m", "15m"), ("60m", "10m")]

    cfgs = get_stage_configs()
    hold_grid = [24, 36, 48, 72, 96, 144, 192, 9999]

    print(f"=== Run 48: Full Universe ({len(main_symbols)}+1 symbols × {len(all_pairs)} pairs) ===")

    # 缓存全部 (symbol, pair) 数据集
    loaded_data: dict[tuple[str, str], tuple[Any, ...]] = {}
    for sym in all_symbols:
        cid = f"tianqin:{sym}"
        for mtf, utf in all_pairs:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp = load_pair_data(sym, cid, mtf, utf)
            loaded_data[(sym, pk)] = (ds_M, ds_m, pM, pm, mp, mtf, utf, get_symbol_tick(sym))

    # 1. 全宇宙 14 品种 × 6 周期对 × 14 阶梯评估
    stage_pair_trades_safe: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    stage_pair_trades_single: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    stage_seen_trades_safe: dict[str, list[dict[str, Any]]] = defaultdict(list)
    stage_unseen_trades_safe: dict[str, list[dict[str, Any]]] = defaultdict(list)
    per_symbol_pair_summary: dict[str, dict[str, Any]] = defaultdict(dict)

    # 跨级别共享账户池 (按收盘时间戳 shift_sims_to_bar_close)
    unified_wave_close: dict[str, dict[str, list[dict[str, Any]]]] = {s: defaultdict(list) for s in main_symbols}
    unified_thick_close: dict[str, dict[str, list[dict[str, Any]]]] = {s: defaultdict(list) for s in main_symbols}

    # D3_Strict_X2 与 D3_Strict_X2_Stag48_UnlimRunner 深度探针容器
    cost_stress_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    flip_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    next_open_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    random_pvals_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    branch_trades_orig: list[dict[str, Any]] = []
    branch_trades_strict: list[dict[str, Any]] = []

    for sym in all_symbols:
        is_main = sym in main_symbols
        is_seen = sym in RUN46_SEEN_SYMBOLS
        for mtf, utf in all_pairs:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp, _mtf, _utf, tick = loaded_data[(sym, pk)]
            cell_res: dict[str, Any] = {}

            for stg, cfg in cfgs.items():
                sigs, env_pool = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg, tick)
                sims = [simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                safe = filter_portfolio_mode(sims, "Safe_Pyramiding")
                single = filter_portfolio_mode(sims, "Single_Pos")
                ms = compute_r_metrics(safe)
                mg = compute_r_metrics(single)
                cell_res[stg] = {"Safe_Pyramiding": ms, "Single_Pos": mg}

                if is_main:
                    stage_pair_trades_safe[stg][pk].extend(safe)
                    stage_pair_trades_single[stg][pk].extend(single)
                    if is_seen:
                        stage_seen_trades_safe[stg].extend(safe)
                    else:
                        stage_unseen_trades_safe[stg].extend(safe)

                    shifted = shift_sims_to_bar_close(sims, utf)
                    if (mtf, utf) in wave_pairs:
                        unified_wave_close[sym][stg].extend(shifted)
                    if (mtf, utf) in thick_pairs:
                        unified_thick_close[sym][stg].extend(shifted)

                if is_main and stg == "D3_Orig_X2":
                    for s in safe:
                        branch_trades_orig.append(s)

                if is_main and stg == "D3_Strict_X2":
                    for s in safe:
                        branch_trades_strict.append(s)
                        cost_stress_by_pair[pk].append({
                            **s,
                            "tick": tick,
                            "risk_ticks": s["risk"] / tick,
                            "gross_ticks": s["pnl"] / tick,
                            "net_1tick_r": (s["pnl"] - 1.0 * tick) / s["risk"],
                            "net_2tick_r": (s["pnl"] - 2.0 * tick) / s["risk"],
                        })
                    # True Flip
                    flips = [simulate_exit_v46({**t, "side": -t["side"]}, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                    flip_by_pair[pk].extend(filter_portfolio_mode(flips, "Safe_Pyramiding"))
                    # Next-Bar Open
                    nxt = []
                    for t in sigs:
                        j = t["entry_idx"] + 1
                        if j >= pm["n"] or not pm["valid"][j]:
                            continue
                        ep = pm["O"][j]
                        sl = (t["entry_p"] + t["risk"]) if t["side"] == -1 else (t["entry_p"] - t["risk"])
                        rr = (sl - ep) if t["side"] == -1 else (ep - sl)
                        if rr > 0:
                            nxt.append({**t, "entry_p": ep, "risk": rr, "sim_start_idx": j})
                    nxt_sims = [simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in nxt]
                    next_open_by_pair[pk].extend(filter_portfolio_mode(nxt_sims, "Safe_Pyramiding"))
                    # Unbiased 200-Seed Random Baseline
                    rnd = run_random_baseline_200seeds(
                        env_pool, pm, ds_m, ms["n"], ms["sumR"], ms["avgR"], "Safe_Pyramiding", cfg["exit"], 200, tick
                    )
                    random_pvals_by_pair[pk].append({
                        "symbol": sym,
                        "n": ms["n"],
                        "strat_sumR": ms["sumR"],
                        "strat_avgR": ms["avgR"],
                        **rnd,
                    })

            per_symbol_pair_summary[sym][pk] = cell_res
        print(f"  Completed symbol {sym}", flush=True)

    # 2. hold_bars_max 敏感性扫描 (24, 36, 48, 72, 96, 144, 192, 9999) 与第 48 根 time 离场逐笔归宿拆解
    cfg_strict = cfgs["D3_Strict_X2"]
    hold_sensitivity: dict[str, Any] = {}
    hit2r_48_fate: dict[str, list[tuple[float, float, int]]] = defaultdict(list)
    no2r_48_fate: dict[str, list[tuple[float, float, int]]] = defaultdict(list)

    for hmax in hold_grid:
        all_safe_h: list[dict[str, Any]] = []
        all_single_h: list[dict[str, Any]] = []
        by_reason: dict[str, list[float]] = defaultdict(list)
        t_hit2r: list[float] = []
        t_no2r: list[float] = []

        for sym in main_symbols:
            for mtf, utf in all_pairs:
                pk = f"{mtf}->{utf}"
                ds_M, ds_m, pM, pm, mp, _mtf, _utf, tick = loaded_data[(sym, pk)]
                sigs, _ = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg_strict, tick)
                sims = [simulate_exit_v46(t, pm, ds_m, hmax, "X2_dual_scale_ma20", "causal_ohlc") for t in sigs]
                safe = filter_portfolio_mode(sims, "Safe_Pyramiding")
                single = filter_portfolio_mode(sims, "Single_Pos")
                all_safe_h.extend(safe)
                all_single_h.extend(single)
                for s in safe:
                    by_reason[s["exit_reason"]].append(s["ret_r"])
                    if s["exit_reason"] == "time":
                        if s["best_fav_r"] >= 2.0:
                            t_hit2r.append(s["ret_r"])
                        else:
                            t_no2r.append(s["ret_r"])

                if hmax == 48:
                    sims_inf = [simulate_exit_v46(t, pm, ds_m, 9999, "X2_dual_scale_ma20", "causal_ohlc") for t in sigs]
                    map_inf = {s["entry_idx"]: s for s in sims_inf}
                    for s48 in safe:
                        if s48["exit_reason"] == "time" and (s48["exit_idx"] - s48["entry_idx"]) == 48:
                            sinf = map_inf[s48["entry_idx"]]
                            held_inf = sinf["exit_idx"] - sinf["entry_idx"]
                            if s48["best_fav_r"] >= 2.0:
                                hit2r_48_fate[sinf["exit_reason"]].append((s48["ret_r"], sinf["ret_r"], held_inf))
                            else:
                                no2r_48_fate[sinf["exit_reason"]].append((s48["ret_r"], sinf["ret_r"], held_inf))

        ms_h = compute_r_metrics(all_safe_h)
        mg_h = compute_r_metrics(all_single_h)
        hold_sensitivity[str(hmax)] = {
            "Safe_Pyramiding": ms_h,
            "Single_Pos": mg_h,
            "time_hit2R_n": len(t_hit2r),
            "time_hit2R_sumR": round(sum(t_hit2r), 2),
            "time_no2R_n": len(t_no2r),
            "time_no2R_sumR": round(sum(t_no2r), 2),
            "exit_reasons": {
                k: {"n": len(v), "sumR": round(sum(v), 2), "avgR": round(sum(v) / len(v), 3)}
                for k, v in sorted(by_reason.items())
            },
        }

    # 3. 真实合约 DCE.p2701 对照核验
    real_contract_summary: dict[str, Any] = {}
    for mtf, utf in [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m"), ("60m", "15m")]:
        pk = f"{mtf}->{utf}"
        try:
            ds_M, ds_m, pM, pm, mp = load_pair_data("DCE.p2701", "tianqin:DCE.p2701", mtf, utf)
            real_contract_summary[pk] = {}
            for stg in ("L0_Base_X2", "D3_Strict_X2", "D3_Strict_X2_Stag48_UnlimRunner"):
                cfg = cfgs[stg]
                sigs, _ = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg, 2.0)
                sims = [simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                real_contract_summary[pk][stg] = compute_r_metrics(filter_portfolio_mode(sims, "Safe_Pyramiding"))
        except Exception as e:
            real_contract_summary[pk] = {"error": repr(e)}

    # 4. 汇总全宇宙 14 品种阶梯大表
    ablation_summary: dict[str, Any] = {}
    for stg in cfgs:
        all_safe_trades: list[dict[str, Any]] = []
        all_single_trades: list[dict[str, Any]] = []
        per_pair_metrics: dict[str, Any] = {}
        for mtf, utf in all_pairs:
            pk = f"{mtf}->{utf}"
            t_safe = stage_pair_trades_safe[stg][pk]
            t_single = stage_pair_trades_single[stg][pk]
            all_safe_trades.extend(t_safe)
            all_single_trades.extend(t_single)
            per_pair_metrics[pk] = {
                "Safe_Pyramiding": compute_r_metrics(t_safe),
                "Single_Pos": compute_r_metrics(t_single),
            }
        ablation_summary[stg] = {
            "total_14sym_Safe": compute_r_metrics(all_safe_trades),
            "total_14sym_Single": compute_r_metrics(all_single_trades),
            "seen_7sym_Safe": compute_r_metrics(stage_seen_trades_safe[stg]),
            "unseen_7sym_Safe": compute_r_metrics(stage_unseen_trades_safe[stg]),
            "by_pair": per_pair_metrics,
        }

    # 5. 跨级别共享账户汇总 (4 波段对 vs 4 หนา Tick 周期对)
    unified_summary: dict[str, Any] = {"wave_4pairs": {}, "thick_4pairs": {}}
    for stg in ("L0_Base_X2", "D3_Orig_X2", "D3_Strict_X2", "D3_Strict_X2_Stag48_UnlimRunner", "D3_Strict_X2_Stag36_UnlimRunner"):
        w_safe_all, w_single_all = [], []
        t_safe_all, t_single_all = [], []
        max_unprot_w, max_unprot_t = 0, 0
        for sym in main_symbols:
            uw_s = filter_unified_multitf_account(unified_wave_close[sym][stg], "Safe_Pyramiding")
            uw_g = filter_unified_multitf_account(unified_wave_close[sym][stg], "Single_Pos")
            ut_s = filter_unified_multitf_account(unified_thick_close[sym][stg], "Safe_Pyramiding")
            ut_g = filter_unified_multitf_account(unified_thick_close[sym][stg], "Single_Pos")
            w_safe_all.append(uw_s)
            w_single_all.append(uw_g)
            t_safe_all.append(ut_s)
            t_single_all.append(ut_g)
            max_unprot_w = max(max_unprot_w, uw_s["max_unprotected_pos"])
            max_unprot_t = max(max_unprot_t, ut_s["max_unprotected_pos"])

        unified_summary["wave_4pairs"][stg] = {
            "Safe_n": sum(x["n"] for x in w_safe_all),
            "Safe_sumR": round(sum(x["sumR"] for x in w_safe_all), 2),
            "Safe_avgR": round(sum(x["sumR"] for x in w_safe_all) / max(1, sum(x["n"] for x in w_safe_all)), 3),
            "Single_n": sum(x["n"] for x in w_single_all),
            "Single_sumR": round(sum(x["sumR"] for x in w_single_all), 2),
            "Single_avgR": round(sum(x["sumR"] for x in w_single_all) / max(1, sum(x["n"] for x in w_single_all)), 3),
            "max_unprotected_pos": max_unprot_w,
        }
        unified_summary["thick_4pairs"][stg] = {
            "Safe_n": sum(x["n"] for x in t_safe_all),
            "Safe_sumR": round(sum(x["sumR"] for x in t_safe_all), 2),
            "Safe_avgR": round(sum(x["sumR"] for x in t_safe_all) / max(1, sum(x["n"] for x in t_safe_all)), 3),
            "Single_n": sum(x["n"] for x in t_single_all),
            "Single_sumR": round(sum(x["sumR"] for x in t_single_all), 2),
            "Single_avgR": round(sum(x["sumR"] for x in t_single_all) / max(1, sum(x["n"] for x in t_single_all)), 3),
            "max_unprotected_pos": max_unprot_t,
        }

    # 6. 成本厚度、反手、次根开盘与无偏随机探针汇总
    probes_by_pair: dict[str, Any] = {}
    for mtf, utf in all_pairs:
        pk = f"{mtf}->{utf}"
        c_list = cost_stress_by_pair[pk]
        n_c = len(c_list)
        r_ticks = sorted(x["risk_ticks"] for x in c_list)
        rnd_list = random_pvals_by_pair[pk]
        diff_avg_rs = sorted(x["strat_avgR"] - x["p50_avgR"] for x in rnd_list if x["n"] > 0)
        probes_by_pair[pk] = {
            "n": n_c,
            "gross_sumR": round(sum(x["ret_r"] for x in c_list), 2),
            "gross_avgR": round(sum(x["ret_r"] for x in c_list) / max(1, n_c), 3),
            "net_1tick_sumR": round(sum(x["net_1tick_r"] for x in c_list), 2),
            "net_1tick_avgR": round(sum(x["net_1tick_r"] for x in c_list) / max(1, n_c), 3),
            "net_2tick_sumR": round(sum(x["net_2tick_r"] for x in c_list), 2),
            "net_2tick_avgR": round(sum(x["net_2tick_r"] for x in c_list) / max(1, n_c), 3),
            "median_stop_ticks": round(r_ticks[n_c // 2], 1) if n_c else 0.0,
            "avg_gross_ticks": round(sum(x["gross_ticks"] for x in c_list) / max(1, n_c), 2),
            "flip_Safe": compute_r_metrics(flip_by_pair[pk]),
            "next_open_Safe": compute_r_metrics(next_open_by_pair[pk]),
            "unbiased_random200_p_lt_005_count": sum(1 for x in rnd_list if x["pval_avgR"] < 0.05),
            "unbiased_random200_median_edge_avgR": round(diff_avg_rs[len(diff_avg_rs) // 2], 3) if diff_avg_rs else 0.0,
            "unbiased_random200_sum_p50_sumR": round(sum(x["p50_sumR"] for x in rnd_list), 2),
        }

    # 7. 分支归因对比 (D3_Orig_X2 vs D3_Strict_X2)
    branch_attribution: dict[str, Any] = {"D3_Orig_X2": {}, "D3_Strict_X2": {}}
    for label, b_list in [("D3_Orig_X2", branch_trades_orig), ("D3_Strict_X2", branch_trades_strict)]:
        by_b: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for t in b_list:
            by_b[t["branch"]].append(t)
        for b_name, trs in by_b.items():
            branch_attribution[label][b_name] = compute_r_metrics(trs)

    fate_summary = {
        "hit2R_at_48": {
            r: {
                "n": len(v),
                "sumR_at_48": round(sum(x[0] for x in v), 2),
                "sumR_at_9999": round(sum(x[1] for x in v), 2),
                "delta_R": round(sum(x[1] - x[0] for x in v), 2),
                "avg_bars_at_9999": round(sum(x[2] for x in v) / len(v), 1),
            }
            for r, v in sorted(hit2r_48_fate.items())
        },
        "no2R_at_48": {
            r: {
                "n": len(v),
                "sumR_at_48": round(sum(x[0] for x in v), 2),
                "sumR_at_9999": round(sum(x[1] for x in v), 2),
                "delta_R": round(sum(x[1] - x[0] for x in v), 2),
                "avg_bars_at_9999": round(sum(x[2] for x in v) / len(v), 1),
            }
            for r, v in sorted(no2r_48_fate.items())
        },
    }

    full_results = {
        "ablation_summary": ablation_summary,
        "hold_bars_max_sensitivity": hold_sensitivity,
        "bar48_time_exit_fate_at_9999": fate_summary,
        "unified_multitf_close_ts": unified_summary,
        "probes_by_pair": probes_by_pair,
        "branch_attribution": branch_attribution,
        "real_contract_p2701": real_contract_summary,
    }

    res_path = out_dir / "run48_results.json"
    res_path.write_text(json.dumps(full_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {res_path}")


# ==============================================================================
# Run 49 ~ Run 51 核心有效功能整合模块 (不影响 live_monitor 原接口，供 1/3/6 个月后一键复验对比)
# ==============================================================================
# 整合清单：
# 1. [Run 49] compute_macro_river_state_v49: 大周期 MA120/168/300 河道顺逆势背景分类
# 2. [Run 50] QUALITY_PRIO_V50: 同刻收盘跨周期质量优先级 (240->60 > 120->60 > 1d->60 > 120->30 > 60->15 > 120->10 > 60->10)
# 3. [Run 51] filter_risk_budget_portfolio_v51: 小周期止损厚度准入 (stop_ticks >= 14, 即成本占比 <= 15%)
#             + 小周期 0.35R 探路 / 大周期 0.65R 主力 + 三层风险预算 (单品种 <= 1R / 同板块 <= 2R / 全账户 <= 5R)
# 4. [Run 51] simulate_exit_with_daily_mtm_v51 & compute_comprehensive_metrics_v51:
#             日度盯市 (Daily MtM) 权益曲线、最大回撤、Sharpe、等回撤净收益与 Liang-Zeger 聚类标准误 (Cluster-SE)
# 5. [1/3/6m 复验入口] run_forward_recheck_1_3_6m(): 运行 `python run.py --recheck` 即可在最新数据上
#             对比 [现役实盘基准 K=1] vs [S2d 三层风险预算升级版] 在全历史、最近6个月、最近3个月、最近1个月的表现。

SECTOR_MAP_V51: dict[str, str] = {
    "DCE.p": "Oils_Agri",
    "CZCE.OI": "Oils_Agri",
    "DCE.lh": "Oils_Agri",
    "CZCE.SA": "Energy_Chem",
    "CZCE.SH": "Energy_Chem",
    "INE.sc": "Energy_Chem",
    "SHFE.br": "Energy_Chem",
    "SHFE.ru": "Energy_Chem",
    "SHFE.sp": "Energy_Chem",
    "DCE.jm": "Ferrous",
    "GFEX.lc": "Metals_NewEnergy",
    "SHFE.ao": "Metals_NewEnergy",
    "SHFE.ni": "Metals_NewEnergy",
    "SHFE.sn": "Metals_NewEnergy",
    "CFFEX.IM": "Equity_Index",
}

QUALITY_PRIO_V50: dict[str, int] = {
    "240m->60m": 0,
    "120m->60m": 1,
    "1d->60m": 2,
    "120m->30m": 3,
    "60m->15m": 4,
    "120m->10m": 5,
    "60m->10m": 6,
}


def get_symbol_sector_v51(symbol: str) -> str:
    clean = symbol.replace("KQ.i@", "").replace("KQ.m@", "").replace("tianqin:", "")
    if clean in SECTOR_MAP_V51:
        return SECTOR_MAP_V51[clean]
    for code, sec in SECTOR_MAP_V51.items():
        if clean.startswith(code):
            return sec
    return "Other"


def compute_macro_river_state_v49(prep_macro: dict[str, Any], T_closed: int, side: int) -> dict[str, Any]:
    """[Run 49 整合] 计算大周期 MA120/168/300 河道状态与推动斜率指纹。"""
    ensure_long_mas_v46(prep_macro, (120, 168, 300))
    M_mac = prep_macro["M"]
    river_state = "inside_river_tangle"
    dist_to_m120 = None
    macro_m20_slope5 = 0.0
    macro_sp20_35 = 0.0
    is_surge = False
    if 60 <= T_closed < prep_macro["n"] and prep_macro["A"][T_closed]:
        at_T = float(prep_macro["A"][T_closed])
        m20_T, m35_T = M_mac[20][T_closed], M_mac[35][T_closed]
        if m20_T is not None and m35_T is not None and at_T > 0:
            if T_closed >= 5 and M_mac[20][T_closed - 5] is not None:
                macro_m20_slope5 = round(side * (m20_T - M_mac[20][T_closed - 5]) / at_T, 3)
            macro_sp20_35 = round(side * (m20_T - m35_T) / at_T, 3)
            is_surge = bool(macro_m20_slope5 >= 0.45 and macro_sp20_35 >= 0.35)
        m120_T = M_mac[120][T_closed]
        m168_T = M_mac[168][T_closed]
        m300_T = M_mac[300][T_closed]
        if m120_T is not None and m168_T is not None and m300_T is not None and at_T > 0:
            s120 = side * (m120_T - M_mac[120][T_closed - 3]) / at_T if (T_closed >= 3 and M_mac[120][T_closed - 3] is not None) else 0.0
            pro_order = (m120_T > m168_T > m300_T) if side > 0 else (m120_T < m168_T < m300_T)
            con_order = (m120_T < m168_T < m300_T) if side > 0 else (m120_T > m168_T > m300_T)
            above_river = (m20_T > m120_T and m35_T > m168_T) if side > 0 else (m20_T < m120_T and m35_T < m168_T)
            below_river = (m20_T < m120_T or m35_T < m168_T) if side > 0 else (m20_T > m120_T or m35_T > m168_T)
            if pro_order and above_river and s120 >= -0.02:
                river_state = "all_aligned_with_river"
            elif con_order and below_river and s120 <= 0.02:
                river_state = "counter_river_headwind"
            dist_to_m120 = round(side * (prep_macro["C"][T_closed] - m120_T) / at_T, 3)
    return {
        "river_state": river_state,
        "dist_to_m120": dist_to_m120,
        "macro_m20_slope5": macro_m20_slope5,
        "macro_sp20_35": macro_sp20_35,
        "is_surge": is_surge,
    }


def simulate_exit_with_daily_mtm_v51(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    max_bars: int = 48,
    lock3r_mode: str = "none",
) -> dict[str, Any]:
    """
    [Run 51 整合 · 与 simulate_exit_v46 (X2_stag48_unlim_runner) 100% 逐笔等价]
    X2 离场模拟 + 逐日盯市 (Daily MtM) 增量盈亏记录。
    可选 lock3r_mode:
      - "none": 原版 X2_stag48_unlim_runner (+2R 提至 +0.3R, +4R 提至 0.55*MFE)
      - "all": 在 +3.0R 处补一档二仓锁利 +1.2R，堵住 +2R~+4R 回吐断档
      - "non_aligned": 仅非顺大河信号在 +3.0R 锁利 +1.2R，顺大河信号保持原宽轨
    """
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m = prep_micro["M"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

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

    micro_tf = tr.get("micro_tf") or _infer_tf_label(ds_micro)
    tf_sec = TF_SECONDS.get(micro_tf, 3600)
    eod_cum_r: dict[str, float] = {}
    entry_day = dt.datetime.fromtimestamp(ds_micro[entry_idx]["time"] + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    eod_cum_r[entry_day] = 0.0

    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        day_str = dt.datetime.fromtimestamp(ds_micro[cur_i]["time"] + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")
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

        brk_ma20 = (
            (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
            if side == -1
            else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
        )

        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        bars_held = cur_i - entry_idx
        if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
            final_exit_p = cm
            final_exit_idx = cur_i
            exit_reason = "leg2_ma20_cross"
            break

        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 3.0 * risk and (
            lock3r_mode == "all"
            or (lock3r_mode == "non_aligned" and tr.get("river_state") != "all_aligned_with_river")
        ):
            t3 = (entry_p - 1.2 * risk) if side == -1 else (entry_p + 1.2 * risk)
            new_leg2_sl = min(new_leg2_sl, t3) if side == -1 else max(new_leg2_sl, t3)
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
            if bars_held >= max_bars:
                exit_reason = f"stagnant_no2r_{max_bars}"
                break

        if leg1_closed:
            r1 = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
            r2 = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            eod_cum_r[day_str] = 0.5 * r1 + 0.5 * r2
        else:
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

    r1 = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
    r2 = ((entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)) / risk
    total_r = 0.5 * r1 + 0.5 * r2
    exit_day = dt.datetime.fromtimestamp(ds_micro[final_exit_idx]["time"] + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    eod_cum_r[exit_day] = total_r

    tick_size = float(tr.get("tick_size", 1.0))
    stop_ticks = max(risk / tick_size, 1.0)
    cost_1t_r = 1.0 / stop_ticks

    entry_close_ts = int(ds_micro[entry_idx]["time"]) + tf_sec
    exit_close_ts = int(ds_micro[final_exit_idx]["time"]) + tf_sec
    breakeven_close_ts = (int(ds_micro[breakeven_idx]["time"]) + tf_sec) if breakeven_idx is not None else None

    sorted_days = sorted(eod_cum_r.keys())
    daily_net2t_delta: dict[str, float] = {}
    prev_val = 0.0
    for idx_d, d_str in enumerate(sorted_days):
        cur_val = eod_cum_r[d_str]
        dn2 = cur_val - prev_val
        if idx_d == 0:
            dn2 -= cost_1t_r
        if idx_d == len(sorted_days) - 1:
            dn2 -= cost_1t_r
        daily_net2t_delta[d_str] = round(dn2, 6)
        prev_val = cur_val

    return {
        **tr,
        "ret_r": round(total_r, 4),
        "stop_ticks": round(stop_ticks, 2),
        "cost_1t_r": round(cost_1t_r, 4),
        "exit_idx": final_exit_idx,
        "exit_ts": ds_micro[final_exit_idx]["time"],
        "entry_close_ts": entry_close_ts,
        "exit_close_ts": exit_close_ts,
        "breakeven_idx": breakeven_idx,
        "breakeven_close_ts": breakeven_close_ts,
        "exit_reason": exit_reason,
        "daily_net2t_delta": daily_net2t_delta,
    }


def filter_risk_budget_portfolio_v51(
    trades: list[dict[str, Any]],
    scheme: str = "A0_K1_1R",
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """
    [Run 49 + Run 50 + Run 51 整合] 跨周期占仓优先级、止损跳数准入、逆大河过滤与三层风险预算：
      - "A0_K1_1R": 现役实盘基准 (单品种 K=1 未保本槽位，每单 1.0R)
      - "A4_ProbeScale_035_065": 小周期 (<=30m) 0.35R 探路 + 大周期 (60m) 0.65R 主力，单品种未保本 <= 1.0R
      - "A5_3Tier_RiskBudget" (即 S2d): 小周期 0.35R + 大周期 0.65R + 单品种 <= 1.0R + 同板块 <= 2.0R + 全账户 <= 5.0R
      - skip_counter_river: "none" (不剔除) / "surge" (剔除逆大河急涨撞盖板) / "all" (剔除全部逆大河)
    """
    filtered_cands = [
        t for t in trades
        if not (t.get("micro_tf") in ("30m", "15m", "10m", "5m") and float(t.get("stop_ticks", 999.0)) < small_min_stop_ticks)
        and (
            skip_counter_river == "none"
            or (skip_counter_river == "surge" and not (t.get("river_state") == "counter_river_headwind" and bool(t.get("is_surge"))))
            or (skip_counter_river == "all" and t.get("river_state") != "counter_river_headwind")
        )
    ]
    ordered = [
        st
        for _, st in sorted(
            enumerate(filtered_cands),
            key=lambda x: (x[1]["entry_close_ts"], QUALITY_PRIO_V50.get(x[1].get("pair", ""), 99), x[0]),
        )
    ]

    accepted: list[dict[str, Any]] = []
    active_all: list[dict[str, Any]] = []
    peak_sym = peak_sec = peak_port = 0.0

    for st in ordered:
        e_ts = st["entry_close_ts"]
        sym = st["sym"]
        sec = st.get("sector") or get_symbol_sector_v51(sym)
        is_small = st.get("micro_tf") in ("30m", "15m", "10m", "5m")

        w = (0.35 if is_small else 0.65) if scheme in ("A4_ProbeScale_035_065", "A5_3Tier_RiskBudget") else 1.0

        active_all = [o for o in active_all if o["exit_close_ts"] >= e_ts]
        unbe_all = [o for o in active_all if not (o.get("breakeven_close_ts") is not None and o["breakeven_close_ts"] < e_ts)]
        unbe_sym = [o for o in unbe_all if o["sym"] == sym]
        unbe_sec = [o for o in unbe_all if o.get("sector") == sec]

        cur_sym_r = sum(float(o["weight_r"]) for o in unbe_sym)
        cur_sec_r = sum(float(o["weight_r"]) for o in unbe_sec)
        cur_port_r = sum(float(o["weight_r"]) for o in unbe_all)

        admit = False
        if scheme == "A0_K1_1R":
            admit = len(unbe_sym) < 1
        elif scheme == "A4_ProbeScale_035_065":
            admit = (cur_sym_r + w) <= 1.001
        elif scheme == "A5_3Tier_RiskBudget":
            admit = ((cur_sym_r + w) <= 1.001) and ((cur_sec_r + w) <= 2.001) and ((cur_port_r + w) <= 5.001)

        if admit:
            tr_copy = {**st, "sector": sec, "weight_r": w}
            accepted.append(tr_copy)
            active_all.append(tr_copy)
            peak_sym = max(peak_sym, cur_sym_r + w)
            peak_sec = max(peak_sec, cur_sec_r + w)
            peak_port = max(peak_port, cur_port_r + w)

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
    }


def compute_comprehensive_metrics_v51(
    trades: list[dict[str, Any]],
    heat_stats: dict[str, float] | None = None,
    ref_mtm_dd: float | None = None,
    min_entry_ts: int | None = None,
) -> dict[str, Any]:
    """[Run 51 整合] 计算指定时间窗口内的加权净收益、日度盯市 MaxDD/Sharpe 与聚类标准误 Cluster-SE。"""
    sub = [t for t in trades if (min_entry_ts is None or int(t["entry_close_ts"]) >= min_entry_ts)]
    if not sub:
        return {"n": 0, "net2t_sum_r": 0.0, "mtm_dd_net2": 0.0, "mtm_sharpe": 0.0, "net2t_avg_r": 0.0, "cluster_se_net2": 0.0}

    n = len(sub)
    raw_rs = [float(t["ret_r"]) for t in sub]
    c1s = [float(t["cost_1t_r"]) for t in sub]
    ws = [float(t.get("weight_r", 1.0)) for t in sub]

    w_net2 = [(r - 2.0 * c) * w for r, c, w in zip(raw_rs, c1s, ws)]
    unw_net2 = [r - 2.0 * c for r, c in zip(raw_rs, c1s)]
    net2t_sum_r = sum(w_net2)
    net2t_avg_r = sum(unw_net2) / n

    clusters_n2: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t, n2_val in zip(sub, unw_net2):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        clusters_n2[(t["sym"], f"{iso_y}-W{iso_w:02d}")].append(n2_val)
    G = len(clusters_n2)
    if G > 1:
        sum_sq = sum((sum(vals) - len(vals) * net2t_avg_r) ** 2 for vals in clusters_n2.values())
        cluster_se_net2 = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
    else:
        cluster_se_net2 = 0.0

    min_day_str = dt.datetime.fromtimestamp(min_entry_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d") if min_entry_ts else ""
    daily_pnl: dict[str, float] = defaultdict(float)
    for t in sub:
        w = float(t.get("weight_r", 1.0))
        for d_str, d_val in t["daily_net2t_delta"].items():
            if d_str >= min_day_str:
                daily_pnl[d_str] += d_val * w

    eq_m = pk_m = mtm_dd = 0.0
    d_rets = []
    for d_str in sorted(daily_pnl.keys()):
        dr = daily_pnl[d_str]
        d_rets.append(dr)
        eq_m += dr
        pk_m = max(pk_m, eq_m)
        mtm_dd = max(mtm_dd, pk_m - eq_m)

    if len(d_rets) > 1:
        md = sum(d_rets) / len(d_rets)
        sd = math.sqrt(sum((x - md) ** 2 for x in d_rets) / (len(d_rets) - 1))
        mtm_sharpe = (md / sd) * math.sqrt(250.0) if sd > 1e-9 else 0.0
    else:
        mtm_sharpe = 0.0

    target_dd = ref_mtm_dd if ref_mtm_dd is not None else mtm_dd
    eq_dd_net2 = net2t_sum_r * (target_dd / max(mtm_dd, 1e-9)) if mtm_dd > 1e-9 else net2t_sum_r

    return {
        "n": n,
        "net2t_avg_r": round(net2t_avg_r, 3),
        "cluster_se_net2": round(cluster_se_net2, 3),
        "net2t_sum_r": round(net2t_sum_r, 2),
        "mtm_dd_net2": round(mtm_dd, 2),
        "mtm_sharpe": round(mtm_sharpe, 2),
        "equal_dd_net2t": round(eq_dd_net2, 2),
        **(heat_stats or {}),
    }


def run_forward_recheck_1_3_6m() -> None:
    """
    一键复验入口 (`python run.py --recheck`)：
    在当前最新 market-data 上，按正交单变量阶梯同步对比：
      0. `B0_Live_K1_NoStopGate`: 现役实盘基准 (K=1, 无止损跳数门槛, 不剔逆大河)
      1. `S1_K1_StopGe14t`: 单变量加小级别 stop_ticks >= 14 门槛
      2. `S2_K1_Stop14t_NoCRSurge`: stop_ticks >= 14 + 剔除逆大河急涨撞盖板 (CR + is_surge)
      3. `S3_K1_Stop14t_NoCRAll`: stop_ticks >= 14 + 剔除全部逆大河 (counter_river_headwind)
      4. `S4_K1_Stop14t_NoCRSurge_Lock3R`: 在 S2 基础上，+3.0R 处补一档二仓 +1.2R 锁利 (堵住 +2R~+4R 回吐断档)
      5. `S5_3Tier_StopGe14t`: 三层风险预算 (小0.35R/大0.65R + 1R/2R/5R) + stop_ticks >= 14
      6. `S6_3Tier_Stop14t_NoCRSurge`: 三层风险预算 + stop_ticks >= 14 + 剔除逆大河急涨撞盖板
      7. `S7_3Tier_Stop14t_NoCRAll`: 三层风险预算 + stop_ticks >= 14 + 剔除全部逆大河
    自动按全历史、最近 6 个月、最近 3 个月、最近 1 个月输出对照表。
    """
    import bisect

    out_dir = Path(__file__).resolve().parent
    all_pairs = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m"), ("120m", "10m"), ("60m", "10m")]
    print("=" * 115)
    print("Run 48 整合主干复验 (含止损跳数准入、逆大河过滤、+3R断档锁利与三层风控)：全历史与最近 6M / 3M / 1M 滚动对比")
    print("=" * 115)

    cands_base: list[dict[str, Any]] = []
    cands_lock3r: list[dict[str, Any]] = []
    max_bar_ts = 0

    for code, _name, tick in UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        sec = get_symbol_sector_v51(sym)
        for mtf, utf in all_pairs:
            try:
                ds_M, ds_m, pM, pm, mp = load_pair_data(sym, cid, mtf, utf)
            except Exception:
                continue
            if not ds_m:
                continue
            max_bar_ts = max(max_bar_ts, int(ds_m[-1]["time"]))
            ensure_long_mas_v46(pM, (120, 168, 300))
            T_of_micro: dict[int, int] = {}
            for T_idx, idxs in mp.items():
                for m_idx in idxs:
                    T_of_micro[m_idx] = T_idx - 1
            raw_sigs = generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick))
            for tr in raw_sigs:
                e_idx = tr["entry_idx"]
                T_closed = T_of_micro.get(e_idx, -1)
                rv_info = compute_macro_river_state_v49(pM, T_closed, tr["side"])
                tr_ext = {
                    **tr,
                    **rv_info,
                    "sym": sym,
                    "symbol": sym,
                    "sector": sec,
                    "micro_tf": utf,
                    "pair": f"{mtf}->{utf}",
                    "tick_size": float(tick),
                }
                cands_base.append(simulate_exit_with_daily_mtm_v51(tr_ext, pm, ds_m, 48, "none"))
                cands_lock3r.append(simulate_exit_with_daily_mtm_v51(tr_ext, pm, ds_m, 48, "all"))

    schemes = [
        ("B0_Live_K1_NoStopGate (现役监控基线)", cands_base, "A0_K1_1R", 0.0, "none"),
        ("S1_K1_StopGe14t (仅加 >=14跳门槛)", cands_base, "A0_K1_1R", 14.0, "none"),
        ("S2_K1_Stop14t_NoCRSurge (14跳+剔逆大河撞板)", cands_base, "A0_K1_1R", 14.0, "surge"),
        ("S3_K1_Stop14t_NoCRAll (14跳+剔全部逆大河)", cands_base, "A0_K1_1R", 14.0, "all"),
        ("S4_K1_Stop14t_NoCRSurge_Lock3R (+3R锁1.2R)", cands_lock3r, "A0_K1_1R", 14.0, "surge"),
        ("S5_3Tier_StopGe14t (三层风控+14跳)", cands_base, "A5_3Tier_RiskBudget", 14.0, "none"),
        ("S6_3Tier_Stop14t_NoCRSurge (三层+14跳+剔撞板)", cands_base, "A5_3Tier_RiskBudget", 14.0, "surge"),
        ("S7_3Tier_Stop14t_NoCRAll (三层+14跳+剔全逆河)", cands_base, "A5_3Tier_RiskBudget", 14.0, "all"),
    ]

    accepted_by_sch: dict[str, tuple[list[dict[str, Any]], dict[str, float]]] = {}
    for label, cands, sch_code, min_st, skip_cr in schemes:
        accepted_by_sch[label] = filter_risk_budget_portfolio_v51(
            cands, scheme=sch_code, small_min_stop_ticks=min_st, skip_counter_river=skip_cr
        )

    windows = [
        ("Full_History (全历史)", None),
        ("Last_6_Months (最近6个月)", max_bar_ts - 180 * 86400),
        ("Last_3_Months (最近3个月)", max_bar_ts - 90 * 86400),
        ("Last_1_Month  (最近1个月)", max_bar_ts - 30 * 86400),
    ]

    recheck_json: dict[str, Any] = {"max_bar_ts": max_bar_ts, "windows": {}}
    for w_name, min_ts in windows:
        print(f"\n--- {w_name} ---")
        recheck_json["windows"][w_name] = {}
        ref_tr, ref_h = accepted_by_sch[schemes[0][0]]
        ref_m = compute_comprehensive_metrics_v51(ref_tr, ref_h, min_entry_ts=min_ts)
        ref_dd = ref_m["mtm_dd_net2"]
        for label, *_ in schemes:
            acc_tr, h_st = accepted_by_sch[label]
            m = compute_comprehensive_metrics_v51(acc_tr, h_st, ref_mtm_dd=ref_dd, min_entry_ts=min_ts)
            recheck_json["windows"][w_name][label] = m
            print(
                f"  {label:46s} | N={m['n']:4d} | AvgN2={m['net2t_avg_r']:+.3f}±{m['cluster_se_net2']:.3f}(cSE) | "
                f"Net2t={m['net2t_sum_r']:+7.2f}R | MtM_DD={m['mtm_dd_net2']:5.1f}R | Sharpe={m['mtm_sharpe']:5.2f} | "
                f"EqDD_Net2t={m['equal_dd_net2t']:+7.2f}R"
            )

    out_path = out_dir / "run48_consolidated_recheck.json"
    out_path.write_text(json.dumps(recheck_json, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved consolidated recheck results to: {out_path}")


if __name__ == "__main__":
    if "--recheck" in sys.argv or "--forward-check" in sys.argv:
        run_forward_recheck_1_3_6m()
    else:
        main()
