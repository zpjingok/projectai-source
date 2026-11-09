#!/usr/bin/env python3
"""
Run 46: 回测引擎 5 大 Bug 清洗、stress45 压测失真拆解、跨级别共享账户 Safe_Pyramiding 与 8 品种全历史形态事件研究
====================================================================================================================
本脚本严格执行独立审计 (03d412ab) 后的全套新标准：
1. 修复 5 大回测工程与统计口径 Bug：
   - B1: 随机基准 (B0_random_env) 100% 共享当阶完整宏观门控 (含 F2_anti_chop 及当阶解锁分支)，并运行 200 个随机种子 (seed 0..199) 输出 p5/p50/p95 与经验 p 值；
   - B2: 修复二仓移动止损柱内回吐漏判 (按 OHLC 因果路径判断峰值后回吐并按新止损价 new_leg2_sl 当根结算)，同时单变量拆解 stress45.py 中将 "entry_idx=j 漏掉首根持仓 K 线" 与 "用突破前开盘极值误杀移动止损" 混为一谈的压测失真；
   - B3: ensure_long_mas_v46 严格对齐 engine.prepare_series，在 gap 或 invalid 行同步清零重置 MA120/168/300；
   - B4: 全表统一采用标准化 R 倍数 (sumR, avgR, PF_R, maxDD_R)，最大回撤按平仓时间 (exit_ts) 排序计算，并强制拆分：
         * 样本外 (Pre-2025-06 / Pre-2026-07) vs 样本内 (Post-2026-07)
         * 多头 (Long) vs 空头 (Short) 镜像分侧独立统计
         * Single_Pos (研究信号纯度) vs Safe_Pyramiding (实盘合法叠单)
   - B5: 实现跨级别共享账户 (Unified_MultiTF_Safe_Pyramiding & Unified_MultiTF_Single_Pos)，将 240m->60m, 120m->60m, 120m->30m, 120m->10m 汇入单一账户统一执行保本后加仓门控 (总裸露风险 <= 1R)，废除跨周期简单算术相加。
2. 双向消融 (递进累加 L0..L4 + Leave-One-Out 反向剔除 LOO) 与 8 品种跨市场泛化检验。
3. 8 品种全历史形态事件研究 (Pattern Event Study, N>=30 准入检验)：
   - 对比 P0_Base_TurnSync、P1_Overfit_12Param_5MA、P2_Minimal_3Param_5MA (降维去拟合版)、P3_M35_InSandwich_Early (S-0311 类夹心早产)、P4_M35_ClearedSandwich (S-0313 类出夹心确认)、P5_Trumpet20_35_LaggingMA60 (S-0300 类)。
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
import sys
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
# 内联基础与历史阶梯算子 (100% 原文内联自 Run 43 / 44 / 45，完全独立无外部引用)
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
    """
    S-0235 (60m) 与 S-0309 (3m) 共同满足的【深扇面真回调同步翻向】严苛条件分支：
    只有同时满足全部 5 项条件，才允许在 MA20-MA10 扇面张开期将 signed_dist_m20 从 1.2 放宽至 1.75。
    """
    if idx_m < 3:
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    m3, m5, m10, m20 = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
    if any(x is None for x in (m3, m5, m10, m20, M_micro[3][idx_m - 2], M_micro[5][idx_m - 2])):
        return False

    # 1 & 2: 前一根 MA3 与 MA5 均处于逆势反弹 (d_prev < 0)，且当根同步翻为顺势 (d_now > 0)
    d3_prev = side * (M_micro[3][idx_m - 1] - M_micro[3][idx_m - 2])
    d5_prev = side * (M_micro[5][idx_m - 1] - M_micro[5][idx_m - 2])
    d3_now = side * (m3 - M_micro[3][idx_m - 1])
    d5_now = side * (m5 - M_micro[5][idx_m - 1])
    if not (d3_prev < 0 and d5_prev < 0 and d3_now > 0 and d5_now > 0):
        return False

    # 3: 微观 MA3/MA5/MA10 三线极度粘合 (带宽 <= 0.20 ATR)
    conv = (max(m3, m5, m10) - min(m3, m5, m10)) / at
    if conv > 0.20:
        return False

    # 4 & 5: 近 3 根反弹极值刺穿 MA10 >= 0.50 ATR 且摸到 MA20 附近，当根逆势长影线 >= 30% 且收破三线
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
    """
    检查大周期是否具备 MA20 / MA35 / MA120 / MA168 四级顺势大河排列 + 过去 15 根内 MA20 与 MA35 零交叉。
    """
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
    """
    S-0235 (60m), S-0309 (3m), S-0300 (240m), S-0313 (240m) 四样本大一统的
    【外层 MA20-MA35 喇叭口逆势张开 + 内层 MA3/5 在 MA10-MA20 间拱形受阻 + 三线极窄结破位】公式。
    """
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

    # 1. 外层 (MA20, MA35) 顺排、同向顺势倾斜，且喇叭口 (|MA35 - MA20|) 较 3 根前逆势张开
    d20_now = side * (m20 - M_micro[20][idx_m - 1]) / at
    d35_now = side * (m35 - M_micro[35][idx_m - 1]) / at
    sp_35_20_now = side * (m20 - m35)
    sp_35_20_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if not (sp_35_20_now > 0 and d20_now >= 0.05 and d35_now >= 0.02 and sp_35_20_now > sp_35_20_prev3):
        return False

    # 2. 内层 (MA3, MA5) 在 idx-1 已越过 MA10 形成反弹拱形，但近 3 根全程被压制在 MA20 顺势侧 (>=0.20 ATR)
    if side == -1:
        bulged_m10 = max(M_micro[3][idx_m - 1], M_micro[5][idx_m - 1]) >= M_micro[10][idx_m - 1] + 0.04 * at
        contained_m20 = all(max(M_micro[3][k], M_micro[5][k]) <= M_micro[20][k] - 0.20 * A_micro[k] for k in range(idx_m - 2, idx_m + 1))
    else:
        bulged_m10 = min(M_micro[3][idx_m - 1], M_micro[5][idx_m - 1]) <= M_micro[10][idx_m - 1] - 0.04 * at
        contained_m20 = all(min(M_micro[3][k], M_micro[5][k]) >= M_micro[20][k] + 0.20 * A_micro[k] for k in range(idx_m - 2, idx_m + 1))
    if not (bulged_m10 and contained_m20):
        return False

    # 3. 当根 MA3 与 MA5 同步顺势发散，且 MA3 顺势斜率快于 MA5 (d3_now > d5_now >= 0.06 ATR)
    d3_now = side * (m3 - M_micro[3][idx_m - 1]) / at
    d5_now = side * (m5 - M_micro[5][idx_m - 1]) / at
    if not (d3_now > d5_now and d5_now >= 0.06):
        return False

    # 4. MA3, MA5, MA10 三线极窄粘合结 (带宽 <= 0.25 ATR)
    conv10 = (max(m3, m5, m10) - min(m3, m5, m10)) / at
    if conv10 > 0.25:
        return False

    # 5. 近 3 根 K 线极值探入 [MA20 - 0.45*ATR, MA35 + 0.20*ATR] 阻力带且刺穿 MA10 >= 0.45 ATR，当根收破三线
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
# 降维版 3 参数五线耦合结构 (对比 12 参数过拟合版 E3_5MA_Knot)
# ==============================================================================
def check_minimal_3param_5ma(
    M_micro: dict[int, list[float | None]],
    C_micro: list[float],
    O_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
) -> bool:
    """
    去拟合化 3 参数五线耦合结构 (Minimal 3-Param 5MA Coupling):
    只保留 3 条核心几何关系，剔除 12 个针对单样本卡出来的魔法常数：
    1. 外层 (MA20, MA35) 顺势排列且张口未收缩: d_20_35(t) > 0 且 d_20_35(t) >= d_20_35(t-3)
    2. 回调走廊不破 MA20: 过去 4 根收盘全程守在 MA20 顺势侧，且前 3 根内 MA3 曾越过或触及 MA10 (经历真实次级反弹/回调)
    3. 内层扳机: 当根 MA3 与 MA5 同步顺势倾斜 (dM3 > 0, dM5 > 0)，且当根顺势实体收盘越过 MA3/5/10 三线 (signed_dist_m20 <= 1.75)
    """
    if idx_m < 40:
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    for k in range(idx_m - 4, idx_m + 1):
        if any(M_micro[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False

    # 1. 外层 MA20-MA35 顺势且不收缩
    d20_35_now = side * (M_micro[20][idx_m] - M_micro[35][idx_m])
    d20_35_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if d20_35_now <= 0 or d20_35_now < d20_35_prev3:
        return False

    # 2. 过去 4 根收盘不破 MA20，且前 3 根内 MA3 曾逆势触及/越过 MA10
    for k in range(idx_m - 3, idx_m + 1):
        if side * (C_micro[k] - M_micro[20][k]) < 0.0:
            return False
    touched_m10 = any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m))
    if not touched_m10:
        return False

    # 3. 当根 MA3 与 MA5 同步顺势倾斜，且顺势阴/阳线收盘越过 MA3/5/10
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
    return 0.0 <= signed_dist_m20 <= 1.75


# ==============================================================================
# Bug 2 修复: simulate_exit_v46 因果柱内移动止损结算 + 多种执行口径对照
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
    修复后的离场模拟器：
    - intrabar_mode:
      * "causal_ohlc" (默认标准修复版):
        当根 K 线创新高触发移动止损提档 (new_leg2_sl) 后，根据 K 线阴阳线因果路径判断峰值后回吐极值：
        若当根为顺势 K 线 (空头 c<=o 或多头 c>=o)，OHLC 路径先出现逆势端再创顺势极值，峰值后的最大回吐点为收盘价 c；
        若当根为逆势反抽 K 线 (空头 c>o 或多头 c<o)，OHLC 路径先创顺势极值再反抽至逆势极值 h/l，峰值后的最大回吐点为 h (空) / l (多)；
        一旦峰值后回吐触及 new_leg2_sl，立即在当根 K 线按止损价 new_leg2_sl 成交平仓 (不再拖到下一根开盘 O[cur_i+1])。
      * "worst_hl" (极端保守假设):
        忽略阴阳线顺序，只要当根 h/l 触及 new_leg2_sl 一律按当根止损成交。
      * "legacy_run44" (旧版复现对照):
        仅比较 c 与 new_leg2_sl 且在 O[cur_i+1] 成交。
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
    end_idx = min(entry_idx + hold_bars_max, n_micro - 1)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0

    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    # 若是 next_open 模式，start_bar_idx 由调用方指定为 entry_idx (已在开盘入场)，否则从 entry_idx + 1 开始
    start_bar_idx = tr.get("sim_start_idx", entry_idx + 1)

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = leg2_sl_p if leg1_closed else sl_p

        # 1. 开盘跳空越过当前已生效止损 (仅在 cur_i > start_bar_idx 或开盘即越界时检查)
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
        brk_ma20 = (
            (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
            if side == -1
            else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
        )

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
                post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                if (side == -1 and post_peak_adv >= new_sl) or (side == 1 and post_peak_adv <= new_sl):
                    final_exit_p = new_sl
                    final_exit_idx = cur_i
                    leg1_closed = True
                    leg1_exit_p = new_sl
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

        # Leg 2 主动止盈: X2 仅看 >=3.0R 破 MA20；X4 增加 >=2.0R combo_decel (且当前收盘 >=0.5R)
        cur_close_r = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
        if exit_mode == "X2_dual_scale_ma20":
            if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_ma20_cross"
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
                # causal_ohlc: 顺势 K 线峰值在尾段，峰值后回吐看 cm；逆势反抽 K 线峰值在初段，峰值后回吐看 hm/lm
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
    }


# ==============================================================================
# 信号生成器 v46: 支持递进累加、Leave-One-Out (LOO)、Minimal_3Param_5MA，并同步输出完全同门控的随机池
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
    通过模块化布尔开关 config 支持任意累加消融与 Leave-One-Out (LOO) 反向剔除：
    config keys:
      - use_e2_cond_s3: 是否开启 Run 44 的 E2_Cond_SyncFlip
      - use_e3_12param_knot: 是否开启 Run 45 的 12 参数 E3_5MA_Knot
      - use_minimal_3param_5ma: 是否开启去拟合 3 参数 5MA 耦合结构
      - use_m35_unlock: 是否开启大周期 MA35 深回调载体解锁 (内置防夹心)
      - use_trumpet_20_35: 是否开启大周期 MA20/MA35 喇叭口顺势发散解锁
    同时返回:
      - trades: 触发信号列表
      - env_pool: 100% 通过当阶完整宏观门控的微观候选池 [(idx_m, side), ...] 供 200-seed 随机基准使用 (修复 Bug 1)
    """
    ensure_long_mas_v46(prep_macro)
    ensure_long_mas_v46(prep_micro)

    use_macro_river = (macro_tf, micro_tf) in (("15m", "3m"), ("15m", "5m"))
    warmup = 175 if use_macro_river else 65

    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    C_macro = prep_macro["C"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]

    use_e2 = config.get("use_e2_cond_s3", False)
    use_e3 = config.get("use_e3_12param_knot", False)
    use_min3 = config.get("use_minimal_3param_5ma", False)
    use_m35 = config.get("use_m35_unlock", False)
    use_min_m35 = config.get("use_minimal_m35_unlock", False)
    use_trumpet = config.get("use_trumpet_20_35", False)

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

        # 精确对齐 Run 45 的 m35_carrier_ok 与降维版 min_m35_carrier_ok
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
        else:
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

        # Bug 1 修复: 凡通过当阶完整宏观门控的微观有效 K 线，全部记录到 env_pool 供随机基准抽样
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

            # M35 深回调解锁分支内置防夹心门控
            if is_m35_unlock_branch:
                clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                if not clear_macro_m20:
                    continue
                if use_min_m35:
                    macro_m10_turn = side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M
                    if macro_m10_turn < -0.03:
                        continue

            # S1: 有界支撑/阻力带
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

            # S3 + S4B 触发判定 (严格复刻 Run 45 逻辑 + 支持 D1/D2 降维版)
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
                trig_min3 = check_minimal_3param_5ma(M_micro, C_micro, O_micro, A_micro, idx_m, side)

            if trig_base or trig_e2 or trig_e3 or trig_min3:
                branch_tag = (
                    "M35_Unlock" if is_m35_unlock_branch
                    else ("Trumpet20_35" if (not use_macro_river and not std_f2_order and trumpet_20_35_ok)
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
                })
                last_micro_idx = idx_m
                break

    return trades, env_pool


# ==============================================================================
# Live Monitor 适配器标准接口 (与 run_strategy_adapter.py 100% 兼容，默认执行 D3_Minimal_Combo_X2Exit)
# ==============================================================================
def _infer_tf_label(ds: list[dict[str, Any]]) -> str:
    if len(ds) < 3:
        return "60m"
    diffs = sorted(
        int(ds[i]["time"]) - int(ds[i - 1]["time"])
        for i in range(1, min(len(ds), 60))
        if int(ds[i]["time"]) > int(ds[i - 1]["time"])
    )
    if not diffs:
        return "60m"
    sec = diffs[len(diffs) // 2]
    mapping = {60: "1m", 180: "3m", 300: "5m", 600: "10m", 900: "15m", 1800: "30m", 3600: "60m", 7200: "120m", 14400: "240m"}
    return mapping.get(sec, f"{max(1, sec // 60)}m")


def generate_clean_signals(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    entry_mode: str = "S4B_pure_sync",
    sideways_filter: str = "F2_anti_chop",
    tick_size: float = 2.0,
) -> list[dict[str, Any]]:
    """
    Live Monitor 标准信号生成入口：
    - 默认 (entry_mode="S4B_pure_sync" 或 "D3_Minimal_Combo") 执行 Run 46 胜出主干 D3_Minimal_Combo:
      即 L0_Run43_Base + D1_Minimal_3Param_5MA + D2_Minimal_M35_ClearM20
    - 若显式传入 entry_mode="L0_Run43_Base"，则退化为纯 Run 43 基准入场。
    """
    macro_tf = _infer_tf_label(ds_macro)
    micro_tf = _infer_tf_label(ds_micro)
    is_l0_only = entry_mode == "L0_Run43_Base"
    cfg = {
        "use_e2_cond_s3": False,
        "use_e3_12param_knot": False,
        "use_minimal_3param_5ma": not is_l0_only,
        "use_m35_unlock": False,
        "use_minimal_m35_unlock": not is_l0_only,
        "use_trumpet_20_35": False,
    }
    sigs, _ = generate_signals_v46(
        prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, macro_tf, micro_tf, cfg, tick_size
    )
    return sigs


def simulate_single_exit_trajectory(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    hold_bars_max: int = 48,
    exit_mode: str = "X2_dual_scale_ma20",
) -> dict[str, Any]:
    """
    Live Monitor 标准离场轨迹模拟入口：
    使用修复后的因果柱内移动止损引擎 (causal_ohlc)，默认采用 X2_dual_scale_ma20 双轨半仓锁利+宽轨跟随。
    """
    return simulate_exit_v46(tr, prep_micro, prep_micro.get("_bars"), hold_bars_max, exit_mode, "causal_ohlc")


def evaluate_portfolio_modes(
    simulated_trades: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> dict[str, Any]:
    """供测试与研究脚本统一调用的仓位门控评估接口。"""
    acc = filter_portfolio_mode(simulated_trades, mode)
    m = compute_r_metrics(acc)
    m["count"] = m["n"]
    return m


# ==============================================================================
# Bug 4 & Bug 5 修复: R 倍数统计、按平仓时间计算回撤、Single_Pos vs Safe_Pyramiding、跨周期共享账户
# ==============================================================================
def filter_portfolio_mode(simulated_trades: list[dict[str, Any]], mode: str = "Safe_Pyramiding") -> list[dict[str, Any]]:
    """
    在单一周期对内部执行仓位门控：
    - Single_Pos: 前一笔平仓后 (exit_idx < new_entry_idx) 才允许开下一笔
    - Safe_Pyramiding: 场内所有未平仓旧单均已触发 +2R 保本提档 (breakeven_idx < new_entry_idx) 才允许开新单
    """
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


def filter_unified_multitf_account(
    all_pair_sims: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> dict[str, Any]:
    """
    Bug 5 根治: 跨级别共享账户 (Unified Multi-Timeframe Account)
    将来自 240m->60m, 120m->60m, 120m->30m, 120m->10m 的所有交易按真实时间戳 entry_ts 排序，
    投入同一个共享账户：
    - Unified_Single_Pos: 任意时刻全账户跨所有周期最多持有 1 笔仓位 (前单 exit_ts < 新单 entry_ts)
    - Unified_Safe_Pyramiding: 任意时刻，只有当全账户内（无论哪个级别开的）所有在途旧单都已到达 +2.0R 保本时间戳
      (o["breakeven_ts"] < st["entry_ts"])，且当前时间戳尚未开过同向单时，才允许新级别叠加开仓！
      确保全账户跨级别裸露风险永远 <= 1.0R！
    """
    pair_prio = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "120m->10m": 3}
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
            # 同一秒不重复开两笔未保本单，且所有在途旧单必须已在 e_ts 之前完成保本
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
    """
    以标准化 R 倍数为核心计算全套统计指标，最大回撤按平仓时间 (exit_ts) 排序计算 (修复 Bug 4 & Bug 7)。
    """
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

    # 按 exit_ts 顺序计算权益曲线与最大回撤 (R)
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
# Bug 1 修复: 200-Seed 完全同宏观门控随机入场基准
# ==============================================================================
def run_random_baseline_200seeds(
    env_pool: list[tuple[int, int]],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    target_n: int,
    strat_sumR: float,
    strat_avgR: float,
    portfolio_mode: str = "Safe_Pyramiding",
    exit_mode: str = "X4_limit2r_decel",
    n_seeds: int = 200,
    tick_size: float = 2.0,
) -> dict[str, Any]:
    """
    在 100% 相同的当阶宏观门控候选池 env_pool 中，使用 200 个独立随机种子抽样，
    缓存每个候选点的离场模拟结果以加速 200 次蒙特卡洛评估。
    """
    if not env_pool or target_n <= 0:
        return {"p5_sumR": 0.0, "p50_sumR": 0.0, "p95_sumR": 0.0, "p50_avgR": 0.0, "p95_avgR": 0.0, "pval_sumR": 1.0}

    H_m, L_m, C_m, A_m = prep_micro["H"], prep_micro["L"], prep_micro["C"], prep_micro["A"]

    # 预先模拟候选池中每个点的离场轨迹 (大幅提速 200 次随机抽样)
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
        # 贪心按冷却 >=6 与目标笔数抽取
        picked: list[tuple[int, int]] = []
        for cand in shuffled:
            if all(abs(cand[0] - p[0]) >= 6 for p in picked):
                picked.append(cand)
                if len(picked) >= target_n * 2:
                    break
        picked.sort(key=lambda x: x[0])
        sims: list[dict[str, Any]] = []
        last_i = -999
        for cand in picked:
            if cand[0] - last_i >= 6:
                sims.append(sim_cache[cand])
                last_i = cand[0]
                if len(sims) >= target_n:
                    break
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
# 任务四: 8 品种全历史形态事件研究 (Pattern Event Study, N >= 30 检验)
# ==============================================================================
def run_pattern_event_study_across_universe(
    symbols: list[str],
    pairs: list[tuple[str, str]],
) -> dict[str, Any]:
    """
    在 8 大品种 × 指定周期对上，无偏扫描 6 类结构形态的全部历史触发位置，
    测量前向 10 / 20 / 48 根 K 线的 MFE_R, MAE_R 及 X4 策略下的真实 R 分布 (区分样本外 Pre-2026-07、多头、空头)：
    - P0_Base_TurnSync: Run 43 基准浅回调共振拐头
    - P1_Overfit_12Param_5MA: Run 45 的 12 参数 E3_5MA_Knot (仅测 >1.2 ATR 增量部分)
    - P2_Minimal_3Param_5MA: 降维 3 参数五线耦合结构 (仅测 >1.2 ATR 增量部分)
    - P3_M35_InSandwich_Early: S-0311 类大周期深回调触及 MA20~MA35，但在夹心层内 (未收破大周期 MA20 或大周期 MA10 逆势) 提前入场
    - P4_M35_ClearedSandwich: S-0313 类大周期深回调触及 MA20~MA35，等收破大周期 MA20 且 MA10 走平/顺势后入场
    - P5_Trumpet20_35_LaggingMA60: S-0300 类大周期 MA60 滞后但 MA20/35 顺势喇叭口发散入场
    """
    pattern_events: dict[str, list[dict[str, Any]]] = {
        "P0_Base_TurnSync": [],
        "P1_Overfit_12Param_5MA": [],
        "P2_Minimal_3Param_5MA": [],
        "P3_M35_InSandwich_Early": [],
        "P4_M35_ClearedSandwich": [],
        "P5_Trumpet20_35_LaggingMA60": [],
    }

    for sym in symbols:
        cid = f"tianqin:{sym}"
        for mtf, utf in pairs:
            ds_M, ds_m, pM, pm, mp = load_pair_data(sym, cid, mtf, utf)
            ensure_long_mas_v46(pM)
            ensure_long_mas_v46(pm)

            n_M = pM["n"]
            M_M, A_M, C_M = pM["M"], pM["A"], pM["C"]
            M_m, A_m = pm["M"], pm["A"]
            O_m, H_m, L_m, C_m, V_m = pm["O"], pm["H"], pm["L"], pm["C"], pm["valid"]
            n_m = pm["n"]

            last_idx_by_pat = {k: -999 for k in pattern_events}

            for T in range(65, n_M - 1):
                at_M = A_M[T]
                if at_M is None or at_M <= 0:
                    continue
                if any(M_M[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
                    continue
                if any(M_M[p][T - 5] is None for p in (10, 20, 35, 60)):
                    continue

                m5_M, m10_M, m20_M, m35_M, m60_M = M_M[5][T], M_M[10][T], M_M[20][T], M_M[35][T], M_M[60][T]
                is_short = (m20_M < m35_M) and (m35_M <= M_M[35][T - 3])
                is_long = (m20_M > m35_M) and (m35_M >= M_M[35][T - 3])
                if not (is_short or is_long):
                    continue
                side = -1 if is_short else +1

                slope_m20 = side * (m20_M - M_M[20][T - 2]) / at_M
                prev_slope_m20 = side * (M_M[20][T - 2] - M_M[20][T - 4]) / at_M
                curv_m20 = slope_m20 - prev_slope_m20
                fan_spread = abs(m20_M - m60_M) / at_M
                d5_rec = side * (m20_M - M_M[20][T - 5]) / at_M if T >= 10 and M_M[20][T - 5] is not None else slope_m20
                d5_pri = side * (M_M[20][T - 5] - M_M[20][T - 10]) / at_M if T >= 10 and M_M[20][T - 10] is not None else slope_m20
                accel = abs(d5_rec - d5_pri)

                std_m20_ok = (slope_m20 > 0.05) and (curv_m20 >= -0.15) and (fan_spread <= 3.5) and (accel <= 1.2)
                slope_m35_5 = side * (m35_M - M_M[35][T - 5]) / at_M
                sp_20_35_now = side * (m20_M - m35_M) / at_M
                sp_20_35_prev3 = side * (M_M[20][T - 3] - M_M[35][T - 3]) / at_M
                m35_carrier_only = (not std_m20_ok) and (slope_m35_5 >= 0.25) and (sp_20_35_now >= 0.35) and (slope_m20 > -0.10) and (fan_spread <= 3.5) and (accel <= 1.2)

                slope_m60_5 = side * (m60_M - M_M[60][T - 5]) / at_M
                std_m60_order = ((m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)) and (slope_m60_5 >= -0.05) and (fan_spread >= 0.45)
                trumpet_only = (
                    (not std_m60_order)
                    and std_m20_ok
                    and (sp_20_35_now >= 0.40)
                    and (sp_20_35_now > sp_20_35_prev3)
                    and (slope_m20 >= 0.20)
                    and (slope_m35_5 >= 0.15)
                    and (side * (C_M[T] - m60_M) > 0)
                )

                cross_cnt = 0
                for k in range(max(1, T - 14), T + 1):
                    dc = M_M[10][k] - M_M[20][k]
                    dp = M_M[10][k - 1] - M_M[20][k - 1]
                    if dc * dp <= 0 and (abs(dc) > 1e-9 or abs(dp) > 1e-9):
                        cross_cnt += 1

                bars_m = mp.get(T + 1, [])
                if not bars_m:
                    continue

                for idx_m in bars_m:
                    if not V_m[idx_m] or idx_m < 40 or idx_m + 10 >= n_m:
                        continue
                    at_m = A_m[idx_m]
                    if at_m is None or at_m <= 0:
                        continue
                    if any(M_m[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                        continue

                    om, hm, lm, cm = O_m[idx_m], H_m[idx_m], L_m[idx_m], C_m[idx_m]
                    if hm - lm <= 0:
                        continue
                    m3_m, m5_m, m10_m, m20_m = M_m[3][idx_m], M_m[5][idx_m], M_m[10][idx_m], M_m[20][idx_m]

                    if side == -1:
                        touch_leg = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                        touch_ok = touch_leg and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
                    else:
                        touch_leg = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                        touch_ok = touch_leg and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
                    if not touch_ok:
                        continue

                    dist_m20 = side * (cm - m20_m) / at_m
                    dist_m10 = side * (cm - m10_m) / at_m
                    is_conv = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
                    std_sync = is_conv and check_true_turn_sync(M_m, idx_m, side) and ((cm < om and cm < m5_m) if side == -1 else (cm > om and cm > m5_m))
                    s3_base = (-0.3 <= dist_m20 <= 1.2) and (dist_m10 <= 1.0)

                    def _record_event(pat_name: str) -> None:
                        if idx_m - last_idx_by_pat[pat_name] < 6:
                            return
                        sl_p = (max(hm, H_m[idx_m - 1]) + 2.0) if side == -1 else (min(lm, L_m[idx_m - 1]) - 2.0)
                        rk = max(abs(cm - sl_p), 0.5 * at_m)
                        tr = {"side": side, "entry_idx": idx_m, "entry_ts": ds_m[idx_m]["time"], "entry_p": cm, "risk": rk}
                        sim = simulate_exit_v46(tr, pm, ds_m, 48, "X4_limit2r_decel", "causal_ohlc")
                        # 计算前向 10 / 20 根 K 线纯 MFE / MAE (R)
                        mfe10, mae10, mfe20, mae20 = 0.0, 0.0, 0.0, 0.0
                        for w_i in range(idx_m + 1, min(idx_m + 20, n_m - 1) + 1):
                            if not V_m[w_i]:
                                continue
                            fv = ((cm - L_m[w_i]) if side == -1 else (H_m[w_i] - cm)) / rk
                            ad = ((H_m[w_i] - cm) if side == -1 else (cm - L_m[w_i])) / rk
                            if w_i <= idx_m + 10:
                                mfe10 = max(mfe10, fv)
                                mae10 = max(mae10, ad)
                            mfe20 = max(mfe20, fv)
                            mae20 = max(mae20, ad)
                        pattern_events[pat_name].append({
                            "symbol": sym,
                            "pair": f"{mtf}->{utf}",
                            "side": side,
                            "entry_ts": ds_m[idx_m]["time"],
                            "ret_r": sim["ret_r"],
                            "mfe10_r": mfe10,
                            "mae10_r": mae10,
                            "mfe20_r": mfe20,
                            "mae20_r": mae20,
                            "mfe48_r": sim["best_fav_r"],
                        })
                        last_idx_by_pat[pat_name] = idx_m

                    # 1. P0_Base_TurnSync
                    if std_m20_ok and std_m60_order and cross_cnt <= 1 and s3_base and std_sync:
                        _record_event("P0_Base_TurnSync")

                    # 2. P1_Overfit_12Param_5MA (仅看 >1.2 ATR 脱离区间的增量触发)
                    if std_m20_ok and std_m60_order and cross_cnt <= 1 and (not s3_base):
                        if check_5ma_trumpet_knot(M_m, H_m, L_m, O_m, C_m, A_m, idx_m, side):
                            _record_event("P1_Overfit_12Param_5MA")

                    # 3. P2_Minimal_3Param_5MA (仅看 >1.2 ATR 脱离区间的增量触发)
                    if std_m20_ok and std_m60_order and cross_cnt <= 1 and (not s3_base):
                        if check_minimal_3param_5ma(M_m, C_m, O_m, A_m, idx_m, side):
                            _record_event("P2_Minimal_3Param_5MA")

                    # 4 & 5. P3_M35_InSandwich_Early vs P4_M35_ClearedSandwich
                    if m35_carrier_only and std_m60_order and cross_cnt <= 2 and s3_base and std_sync:
                        macro_m10_turn = side * (M_M[10][T] - M_M[10][T - 1]) / at_M
                        clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                        if clear_macro_m20 and macro_m10_turn >= -0.03:
                            _record_event("P4_M35_ClearedSandwich")
                        else:
                            _record_event("P3_M35_InSandwich_Early")

                    # 6. P5_Trumpet20_35_LaggingMA60
                    if trumpet_only and cross_cnt <= 2 and s3_base and std_sync:
                        _record_event("P5_Trumpet20_35_LaggingMA60")

    summary: dict[str, Any] = {}
    for pat, evs in pattern_events.items():
        if not evs:
            summary[pat] = {"N": 0, "symbols_covered": 0, "pass_N30": False}
            continue
        n_ev = len(evs)
        syms_cov = len(set(e["symbol"] for e in evs))
        pre_evs = [e for e in evs if e["entry_ts"] < CUT_2026_07]
        long_evs = [e for e in evs if e["side"] == 1]
        short_evs = [e for e in evs if e["side"] == -1]
        summary[pat] = {
            "N": n_ev,
            "symbols_covered": syms_cov,
            "pass_N30_and_3syms": (n_ev >= 30 and syms_cov >= 3),
            "sumR": round(sum(e["ret_r"] for e in evs), 2),
            "avgR": round(sum(e["ret_r"] for e in evs) / n_ev, 3),
            "win_pct": round(sum(1 for e in evs if e["ret_r"] > 0) / n_ev * 100, 1),
            "avg_mfe10_r": round(sum(e["mfe10_r"] for e in evs) / n_ev, 2),
            "avg_mae10_r": round(sum(e["mae10_r"] for e in evs) / n_ev, 2),
            "avg_mfe20_r": round(sum(e["mfe20_r"] for e in evs) / n_ev, 2),
            "avg_mae20_r": round(sum(e["mae20_r"] for e in evs) / n_ev, 2),
            "pre2607_N": len(pre_evs),
            "pre2607_avgR": round(sum(e["ret_r"] for e in pre_evs) / len(pre_evs), 3) if pre_evs else 0.0,
            "long_N": len(long_evs),
            "long_avgR": round(sum(e["ret_r"] for e in long_evs) / len(long_evs), 3) if long_evs else 0.0,
            "short_N": len(short_evs),
            "short_avgR": round(sum(e["ret_r"] for e in short_evs) / len(short_evs), 3) if short_evs else 0.0,
        }
    return summary


def main() -> None:
    out_dir = Path(__file__).resolve().parent

    # 定义递进累加阶梯 (Cumulative) 与 Leave-One-Out (LOO) 反向剔除阶梯
    STAGE_CONFIGS: dict[str, dict[str, Any]] = {
        "L0_Run43_Base": {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "L0_Run43_X2Exit": {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X2_dual_scale_ma20"},
        "L1_Run44_CondS3": {"use_e2_cond_s3": True, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "L2_E3_12Param_Knot": {"use_e2_cond_s3": True, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "L3_Add_M35_Unlock": {"use_e2_cond_s3": True, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": True, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "L4_Full_Run45": {"use_e2_cond_s3": True, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": True, "use_minimal_m35_unlock": False, "use_trumpet_20_35": True, "exit": "X4_limit2r_decel"},
        # Leave-One-Out (从 L4 中每次单独拔掉一个模块)
        "LOO_Drop_E2": {"use_e2_cond_s3": False, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": True, "use_minimal_m35_unlock": False, "use_trumpet_20_35": True, "exit": "X4_limit2r_decel"},
        "LOO_Drop_E3": {"use_e2_cond_s3": True, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False, "use_m35_unlock": True, "use_minimal_m35_unlock": False, "use_trumpet_20_35": True, "exit": "X4_limit2r_decel"},
        "LOO_Drop_M35": {"use_e2_cond_s3": True, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": True, "exit": "X4_limit2r_decel"},
        "LOO_Drop_Trumpet": {"use_e2_cond_s3": True, "use_e3_12param_knot": True, "use_minimal_3param_5ma": False, "use_m35_unlock": True, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        # 降维去拟合版 (De-overfitted 3-Param Modules)
        "D1_Minimal_3Param_5MA": {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": True, "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "D2_Minimal_M35_ClearM20": {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False, "use_m35_unlock": False, "use_minimal_m35_unlock": True, "use_trumpet_20_35": False, "exit": "X4_limit2r_decel"},
        "D3_Minimal_Combo_X2Exit": {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": True, "use_m35_unlock": False, "use_minimal_m35_unlock": True, "use_trumpet_20_35": False, "exit": "X2_dual_scale_ma20"},
    }

    WAVE_PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m")]
    ALL_PAIRS = WAVE_PAIRS + [("60m", "15m"), ("60m", "10m")]

    results: dict[str, Any] = {
        "stress45_bug_decomposition": {},
        "per_pair_ablation": {},
        "unified_multitf_account": {},
        "multi_commodity_oos": {},
        "pattern_event_study": {},
    }

    # ------------------------------------------------------------------
    # 1. 拆解 stress45.py 压测失真 + 单周期对完整消融 + 跨级别共享账户
    # ------------------------------------------------------------------
    for symbol, cid in [("DCE.p2701", "tianqin:DCE.p2701"), ("KQ.i@DCE.p", "tianqin:KQ.i@DCE.p")]:
        results["per_pair_ablation"][symbol] = {}
        results["stress45_bug_decomposition"][symbol] = {}
        unified_pool_by_stage: dict[str, list[dict[str, Any]]] = {stg: [] for stg in STAGE_CONFIGS}

        for mtf, utf in ALL_PAIRS:
            pair_key = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp = load_pair_data(symbol, cid, mtf, utf)
            ensure_long_mas_v46(pM)
            ensure_long_mas_v46(pm)

            results["per_pair_ablation"][symbol][pair_key] = {
                "data_start": ds_m[0].get("source_time", ""),
                "data_end": ds_m[-1].get("source_time", ""),
                "stages": {},
            }

            # 拆解 stress45 在 L0_Run43_Base 上的四步真实归因
            sigs_l0, _ = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, STAGE_CONFIGS["L0_Run43_Base"])
            sims_legacy = filter_portfolio_mode([simulate_exit_v46(t, pm, ds_m, 48, "X4_limit2r_decel", "legacy_run44") for t in sigs_l0], "Safe_Pyramiding")
            sims_causal = filter_portfolio_mode([simulate_exit_v46(t, pm, ds_m, 48, "X4_limit2r_decel", "causal_ohlc") for t in sigs_l0], "Safe_Pyramiding")
            sims_worst_hl = filter_portfolio_mode([simulate_exit_v46(t, pm, ds_m, 48, "X4_limit2r_decel", "worst_hl") for t in sigs_l0], "Safe_Pyramiding")

            # 正确 Next-Bar Open 入场 (包含 bar idx+1 作为第一根持仓 K 线，cost=0)
            sigs_next_open_correct = []
            sigs_next_open_buggy_skip = []
            for t in sigs_l0:
                j = t["entry_idx"] + 1
                if j >= pm["n"] or not pm["valid"][j]:
                    continue
                ep = pm["O"][j]
                sl = (t["entry_p"] + t["risk"]) if t["side"] == -1 else (t["entry_p"] - t["risk"])
                r = (sl - ep) if t["side"] == -1 else (ep - sl)
                if r <= 0:
                    continue
                sigs_next_open_correct.append({**t, "entry_p": ep, "risk": r, "sim_start_idx": j})
                sigs_next_open_buggy_skip.append({**t, "entry_idx": j, "entry_p": ep, "risk": r, "sim_start_idx": j + 1})

            sims_next_open_ok = filter_portfolio_mode([simulate_exit_v46(t, pm, ds_m, 48, "X4_limit2r_decel", "causal_ohlc") for t in sigs_next_open_correct], "Safe_Pyramiding")
            sims_next_open_buggy = filter_portfolio_mode([simulate_exit_v46(t, pm, ds_m, 48, "X4_limit2r_decel", "worst_hl") for t in sigs_next_open_buggy_skip], "Safe_Pyramiding")

            results["stress45_bug_decomposition"][symbol][pair_key] = {
                "1_orig_run44_close": round(sum(x["ret_r"] for x in sims_legacy), 2),
                "2_fixed_causal_intrabar": round(sum(x["ret_r"] for x in sims_causal), 2),
                "3_over_pessimistic_prebreakout_hl": round(sum(x["ret_r"] for x in sims_worst_hl), 2),
                "4_correct_next_open_cost0": round(sum(x["ret_r"] for x in sims_next_open_ok), 2),
                "5_stress45_buggy_skip_bar1_no_cost": round(sum(x["ret_r"] for x in sims_next_open_buggy), 2),
            }

            for stg_name, cfg in STAGE_CONFIGS.items():
                sigs, env_pool = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg)
                ex_mode = cfg["exit"]
                sims = [simulate_exit_v46(t, pm, ds_m, 48, ex_mode, "causal_ohlc") for t in sigs]

                if (mtf, utf) in WAVE_PAIRS:
                    unified_pool_by_stage[stg_name].extend(sims)

                acc_safe = filter_portfolio_mode(sims, "Safe_Pyramiding")
                acc_single = filter_portfolio_mode(sims, "Single_Pos")
                m_safe = compute_r_metrics(acc_safe)
                m_single = compute_r_metrics(acc_single)

                # 对 L0 和 L4 跑 200-seed 同门控随机基准
                rand_info = {}
                if stg_name in ("L0_Run43_Base", "L4_Full_Run45"):
                    rand_info = run_random_baseline_200seeds(
                        env_pool, pm, ds_m, m_safe["n"], m_safe["sumR"], m_safe["avgR"], "Safe_Pyramiding", ex_mode, 200
                    )

                results["per_pair_ablation"][symbol][pair_key]["stages"][stg_name] = {
                    "Safe_Pyramiding": m_safe,
                    "Single_Pos": m_single,
                    "Random200": rand_info,
                }

        # 汇总跨级别共享账户 (Unified Multi-TF Account)
        results["unified_multitf_account"][symbol] = {}
        for stg_name in STAGE_CONFIGS:
            pool = unified_pool_by_stage[stg_name]
            u_safe = filter_unified_multitf_account(pool, "Safe_Pyramiding")
            u_single = filter_unified_multitf_account(pool, "Single_Pos")
            # 对比错误的“四周期简单算术相加”
            naive_sum_r = sum(
                results["per_pair_ablation"][symbol][ f"{m}->{u}" ]["stages"][stg_name]["Safe_Pyramiding"]["sumR"]
                for m, u in WAVE_PAIRS
            )
            naive_sum_n = sum(
                results["per_pair_ablation"][symbol][ f"{m}->{u}" ]["stages"][stg_name]["Safe_Pyramiding"]["n"]
                for m, u in WAVE_PAIRS
            )
            results["unified_multitf_account"][symbol][stg_name] = {
                "Unified_Safe_Pyramiding": u_safe,
                "Unified_Single_Pos": u_single,
                "Naive_Sum_Across_4Pairs": {"n": naive_sum_n, "sumR": round(naive_sum_r, 2)},
            }

    # ------------------------------------------------------------------
    # 2. 8 大品种跨市场样本外泛化检验 (120m->60m & 120m->30m)
    # ------------------------------------------------------------------
    MULTI_SYMBOLS = [
        "KQ.i@DCE.p",    # 棕榈油
        "KQ.i@CZCE.OI",  # 菜籽油
        "KQ.i@CZCE.SA",  # 纯碱
        "KQ.i@DCE.jm",   # 焦煤
        "KQ.i@SHFE.ni",  # 沪镍
        "KQ.i@SHFE.ru",  # 橡胶
        "KQ.i@SHFE.sn",  # 沪锡
        "KQ.i@SHFE.sp",  # 纸浆
    ]
    OOS_STAGES = (
        "L0_Run43_Base",
        "L0_Run43_X2Exit",
        "L1_Run44_CondS3",
        "L2_E3_12Param_Knot",
        "L3_Add_M35_Unlock",
        "L4_Full_Run45",
        "D1_Minimal_3Param_5MA",
        "D2_Minimal_M35_ClearM20",
        "D3_Minimal_Combo_X2Exit",
    )
    for mtf, utf in [("120m", "60m"), ("120m", "30m")]:
        pk = f"{mtf}->{utf}"
        results["multi_commodity_oos"][pk] = {"by_symbol": {}, "portfolio_totals": {}}
        agg_by_stage: dict[str, list[dict[str, Any]]] = {s: [] for s in OOS_STAGES}
        for sym in MULTI_SYMBOLS:
            ds_M, ds_m, pM, pm, mp = load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            ensure_long_mas_v46(pM)
            ensure_long_mas_v46(pm)
            results["multi_commodity_oos"][pk]["by_symbol"][sym] = {}
            for stg_name in OOS_STAGES:
                cfg = STAGE_CONFIGS[stg_name]
                sigs, _ = generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg)
                sims = [simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                acc = filter_portfolio_mode(sims, "Safe_Pyramiding")
                agg_by_stage[stg_name].extend(acc)
                results["multi_commodity_oos"][pk]["by_symbol"][sym][stg_name] = compute_r_metrics(acc)

        for stg_name, all_tr in agg_by_stage.items():
            results["multi_commodity_oos"][pk]["portfolio_totals"][stg_name] = compute_r_metrics(all_tr)

    # 补充计算剔除 KQ.i@DCE.p 后的 7 个非棕榈油品种合计
    for pk in ("120m->60m", "120m->30m"):
        non_palm_totals: dict[str, Any] = {}
        for stg_name in OOS_STAGES:
            sub_list = [results["multi_commodity_oos"][pk]["by_symbol"][s][stg_name] for s in MULTI_SYMBOLS if s != "KQ.i@DCE.p"]
            tot_n = sum(x["n"] for x in sub_list)
            tot_r = sum(x["sumR"] for x in sub_list)
            pos_syms = sum(1 for x in sub_list if x["sumR"] > 0)
            non_palm_totals[stg_name] = {
                "n": tot_n,
                "sumR": round(tot_r, 2),
                "avgR": round(tot_r / tot_n, 3) if tot_n > 0 else 0.0,
                "positive_symbols_of_7": f"{pos_syms}/7",
            }
        results["multi_commodity_oos"][pk]["non_palm_7symbols"] = non_palm_totals

    # ------------------------------------------------------------------
    # 3. 8 大品种全历史形态事件研究 (Pattern Event Study, N >= 30 检验)
    # ------------------------------------------------------------------
    results["pattern_event_study"] = run_pattern_event_study_across_universe(
        MULTI_SYMBOLS, [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m")]
    )

    json_path = out_dir / "run46_results.json"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run 46 complete. Saved to {json_path}")


if __name__ == "__main__":
    main()
