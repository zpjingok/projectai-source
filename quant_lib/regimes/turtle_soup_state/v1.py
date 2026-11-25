"""Turtle Soup（流动性假突破收回）状态识别器 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  设原点偏移价 h0[t] = h[t] - c[0], l0[t] = l[t] - c[0], c0[t] = c[t] - c[0]，回看窗 L = 20 根，前低/前高最小间隔 min_age = 3 根。
  1. 假破扫盘（以多头 Turtle Soup / 假破前低收回为例，空头严格镜像）：
     - 前置区间 [t - L, t - 1] 最低价 prev_min = min(l0[t - L : t])，其最近一次出现距今 age_low >= min_age；
     - 第 t 根向下刺破 prev_min (l0[t] < prev_min) 但收盘重新站回其上方 (c0[t] > prev_min)。
     白话：把前一波低点止损盘扫干净后当根拉回，说明下方流动性被吃、原有空头动量易衰竭反转。
  2. 状态持续（默认有效窗 hold_bars = 12 根）：
     - 自假破发生 bar 起连续持效 hold_bars 根；一旦后续任一根收盘再度跌破该假破最低点 l0[t_sweep]，状态立刻作废。
  3. 相对入场方向标签 classify_turtle_soup_for_side(ts_ctx, j, side):
     - TS_Against : 与计划入场方向相反的假破状态仍在持续（例如底部多头扫盘刚发生，仍尝试按旧空头进场）
     - TS_With    : 同向扫盘收回保护中
     - TS_Both    : 多空双向扫盘同时激活
     - TS_Neutral : 无活跃 Turtle Soup 状态
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

VERSION = "1.0.0-tsoup"

TURTLE_SOUP_CLASSES: Tuple[str, ...] = (
    "TS_Against",
    "TS_With",
    "TS_Both",
    "TS_Neutral",
)

_EPS = 1e-11


def precompute_turtle_soup_masks(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    lookback: int = 20,
    min_age: int = 3,
    hold_bars: int = 12,
) -> Dict[str, Any]:
    """Precompute causal, affine-mirror-invariant Turtle Soup sweep & active state masks."""
    _ = o
    n = len(c)
    bull_sweep = np.zeros(n, dtype=bool)
    bear_sweep = np.zeros(n, dtype=bool)
    bull_active = np.zeros(n, dtype=bool)
    bear_active = np.zeros(n, dtype=bool)
    if n <= lookback:
        return {
            "n": int(n),
            "bull_sweep": bull_sweep,
            "bear_sweep": bear_sweep,
            "bull_active": bull_active,
            "bear_active": bear_active,
        }

    p0 = float(c[0])
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0

    last_bull_t = -1
    last_bull_ext = 0.0
    last_bear_t = -1
    last_bear_ext = 0.0

    for t in range(lookback, n):
        w_l = l0[t - lookback : t]
        w_h = h0[t - lookback : t]
        prev_min = float(np.min(w_l))
        prev_max = float(np.max(w_h))
        age_low = lookback - int(np.where(w_l <= prev_min + _EPS)[0][-1])
        age_high = lookback - int(np.where(w_h >= prev_max - _EPS)[0][-1])

        if (age_low >= min_age) and (l0[t] < prev_min - _EPS) and (c0[t] > prev_min + _EPS):
            bull_sweep[t] = True
            last_bull_t = t
            last_bull_ext = float(l0[t])

        if (age_high >= min_age) and (h0[t] > prev_max + _EPS) and (c0[t] < prev_max - _EPS):
            bear_sweep[t] = True
            last_bear_t = t
            last_bear_ext = float(h0[t])

        if last_bull_t >= 0:
            if (t - last_bull_t <= hold_bars) and (c0[t] >= last_bull_ext - _EPS):
                bull_active[t] = True
            else:
                last_bull_t = -1

        if last_bear_t >= 0:
            if (t - last_bear_t <= hold_bars) and (c0[t] <= last_bear_ext + _EPS):
                bear_active[t] = True
            else:
                last_bear_t = -1

    return {
        "n": int(n),
        "bull_sweep": bull_sweep,
        "bear_sweep": bear_sweep,
        "bull_active": bull_active,
        "bear_active": bear_active,
    }


def classify_turtle_soup_for_side(ts_ctx: Dict[str, Any], j: int, side: int) -> str:
    """Return directional Turtle Soup state relative to candidate entry `side` at bar `j`."""
    n = int(ts_ctx["n"])
    if side not in (1, -1) or not (0 <= j < n):
        return "TS_Neutral"
    b_act = bool(ts_ctx["bull_active"][j])
    s_act = bool(ts_ctx["bear_active"][j])
    with_act = b_act if side == 1 else s_act
    against_act = s_act if side == 1 else b_act
    if with_act and against_act:
        return "TS_Both"
    if against_act:
        return "TS_Against"
    if with_act:
        return "TS_With"
    return "TS_Neutral"
