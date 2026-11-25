"""MA50 / MA60 动态拖底状态识别器 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  设原点偏移价 c0[t] = c[t] - c[0], h0[t] = h[t] - c[0], l0[t] = l[t] - c[0]；
  均线 MA50 = SMA(c0, 50), MA60 = SMA(c0, 60), 波幅 ATR14 = ATR(h0, l0, c0, 14)。
  方向投影符号 s = +1 (做多) 或 -1 (做空):
    - 慢线开口 g[t] = s * (MA50[t] - MA60[t])   (>0 表示当前顺向多头/空头拖底排列)
    - 慢线速度 v50[t] = s * (MA50[t] - MA50[t-1]) / ATR14[t], v60[t] = s * (MA60[t] - MA60[t-1]) / ATR14[t]
  在形态窗 [t0, j] 内的 4 类互斥动态拖底状态:
    1. R1_TurnUp      (走平拐头托底): g_0 <= 0.15*ATR_j 且 g_j > g_0 且 v50_j > v50_0 且 v50_j > 0
       白话：S 弯启动前慢线刚从走平/略逆势转向拐头托举，正在金叉/死叉发散初期。
    2. R2_TrendSupport (顺势发散托底): g_j > 0 且 v50_j > 0 且 v60_j > 0 且 g_j >= g_0 (且非 R1)
       白话：MA50/MA60 已顺势走开，窗口内两条慢线同向向上且开口继续放大，趋势托底最稳。
    3. R3_LateFade    (高位钝化收口): g_j > 0 但不满足 R1/R2 (开口在缩小或慢线已失速走平)
       白话：静态看似仍是顺势排列，但窗口内其实在收口或慢线已拖不动。
    4. R4_CounterCap  (逆势压顶无托): g_j <= 0 (且非 R1)
       白话：MA50 仍压在 MA60 反侧，属于逆慢线大方向操作。
  叠加回踩空间位置（以入场回踩极值 pb_ext_raw 与慢线上沿距 ATR 比值衡量）:
    - NearFloor (贴底起跳): dist_pb_atr <= 1.0
    - Suspended (远轨悬空): dist_pb_atr >  1.0（价位与慢线之间真空大，回踩洗盘易穿浅止损）
"""
from __future__ import annotations

import math
from typing import Any, Dict, Tuple

import numpy as np

from quant_lib.exits.parabolic_danger_k.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-ma5060"

SUPPORT_STATES: Tuple[str, ...] = (
    "R1_TurnUp",
    "R2_TrendSupport",
    "R3_LateFade",
    "R4_CounterCap",
    "R0_Warmup",
)
SPATIAL_STATES: Tuple[str, ...] = ("NearFloor", "Suspended", "Warmup")


def precompute_ma5060_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> Dict[str, Any]:
    """Precompute drift-free mirror-invariant MA50 / MA60 slopes, gap, and ATR14."""
    _ = o
    n = len(c)
    if n == 0:
        empty = np.zeros(0, dtype=np.float64)
        return {
            "p0": 0.0,
            "n": 0,
            "ma50_0": empty,
            "ma60_0": empty,
            "g50_60": empty,
            "atr14": empty,
            "v50": empty,
            "v60": empty,
        }

    p0 = float(c[0])
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0

    ma50_0 = compute_sma(c0, 50)
    ma60_0 = compute_sma(c0, 60)
    atr14 = compute_atr14(h0, l0, c0)
    g50_60 = ma50_0 - ma60_0

    v50 = np.full(n, np.nan, dtype=np.float64)
    v60 = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        with np.errstate(divide="ignore", invalid="ignore"):
            atr_safe = np.where(atr14[1:] > 0.0, atr14[1:], np.nan)
            v50[1:] = (ma50_0[1:] - ma50_0[:-1]) / atr_safe
            v60[1:] = (ma60_0[1:] - ma60_0[:-1]) / atr_safe

    return {
        "p0": p0,
        "n": int(n),
        "ma50_0": ma50_0,
        "ma60_0": ma60_0,
        "g50_60": g50_60,
        "atr14": atr14,
        "v50": v50,
        "v60": v60,
    }


def classify_ma5060_state(
    ctx: Dict[str, Any],
    t0: int,
    j: int,
    side: int,
    pb_ext_raw: float,
) -> Dict[str, Any]:
    """Classify the dynamic MA50/60 support evolution over `[t0, j]` and spatial cushion."""
    n = int(ctx["n"])
    if side not in (1, -1) or not (0 <= t0 <= j < n):
        return {
            "state": "R0_Warmup",
            "spatial": "Warmup",
            "dist_pb_atr": None,
            "g_0_atr": None,
            "g_j_atr": None,
            "v50_0": None,
            "v50_j": None,
            "v60_j": None,
        }

    s = float(side)
    atr_j = float(ctx["atr14"][j])
    g_j = s * float(ctx["g50_60"][j])
    g_0 = s * float(ctx["g50_60"][t0])
    v50_j = s * float(ctx["v50"][j])
    v50_0 = s * float(ctx["v50"][t0])
    v60_j = s * float(ctx["v60"][j])
    m50_j = s * float(ctx["ma50_0"][j])
    m60_j = s * float(ctx["ma60_0"][j])

    if (
        not (
            math.isfinite(atr_j)
            and atr_j > 0.0
            and math.isfinite(g_j)
            and math.isfinite(g_0)
            and math.isfinite(v50_j)
            and math.isfinite(v50_0)
            and math.isfinite(v60_j)
            and math.isfinite(m50_j)
            and math.isfinite(m60_j)
        )
    ):
        return {
            "state": "R0_Warmup",
            "spatial": "Warmup",
            "dist_pb_atr": None,
            "g_0_atr": None,
            "g_j_atr": None,
            "v50_0": None,
            "v50_j": None,
            "v60_j": None,
        }

    if g_0 <= 0.15 * atr_j and g_j > g_0 and v50_j > v50_0 and v50_j > 0.0:
        state = "R1_TurnUp"
    elif g_j > 0.0 and v50_j > 0.0 and v60_j > 0.0 and g_j >= g_0:
        state = "R2_TrendSupport"
    elif g_j > 0.0:
        state = "R3_LateFade"
    else:
        state = "R4_CounterCap"

    pb_0 = s * (float(pb_ext_raw) - float(ctx["p0"]))
    slow_top = max(m50_j, m60_j)
    dist_pb_atr = (pb_0 - slow_top) / atr_j
    spatial = "NearFloor" if dist_pb_atr <= 1.0 else "Suspended"

    return {
        "state": state,
        "spatial": spatial,
        "dist_pb_atr": round(dist_pb_atr, 4),
        "g_0_atr": round(g_0 / atr_j, 4),
        "g_j_atr": round(g_j / atr_j, 4),
        "v50_0": round(v50_0, 4),
        "v50_j": round(v50_j, 4),
        "v60_j": round(v60_j, 4),
    }
