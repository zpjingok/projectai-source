"""MA35 / MA50 / MA60 动态多空传导状态机 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  设原点偏移价 c0[t] = c[t] - c[0], h0[t] = h[t] - c[0], l0[t] = l[t] - c[0]；
  均线 MA_p = SMA(c0, p) (p ∈ {35, 50, 60})，波幅 ATR14 = ATR(h0, l0, c0, 14)，统计窗 W = 10 根 ([t-W, t])。
  1. 窗口速度（按 ATR14 归一并乘方向 s = +1 做多 / -1 做空）:
     sv_p[t] = s * (MA_p[t] - MA_p[t - W]) / (W * ATR14[t])
     白话：看过去 10 根内每条均线平均每根走多快，方向是否一致且“快线跑得比中线快、中线跑得比慢线快”。
  2. 路径效率比 ER_p[t]:
     ER_p[t] = |MA_p[t] - MA_p[t - W]| / sum_{k=t-W+1..t} |MA_p[k] - MA_p[k-1]|
     白话：净位移 ÷ 总折返路程，越接近 1 说明走得越顺滑无锯齿（震荡走平会被压低）。
  3. 防单根脉冲占比 max_step_share35[t]:
     max_step_share35[t] = max_{k=t-W+1..t} |MA35[k] - MA35[k-1]| / sum_{k=t-W+1..t} |MA35[k] - MA35[k-1]|
     白话：如果 10 根里的涨幅全靠其中 1 根极端消息大 K 拉出来，占比会接近 1；稳步传导一般 <= 0.45。

  状态分级（仅输出只读状态标签与参考权重，不直接改写任何入场或出场底座）:
    - C2_StrongConduction : sv35 > sv50 > sv60 且 sv35 > 0, sv50 > 0 且 er35 >= 0.70, er50 >= 0.70 且 max_step_share35 <= 0.45  (suggested_weight = 1.0)
    - C1_EarlyConduction  : sv35 > sv50 且 sv35 > 0 且 sv50 > sv60 且 er35 >= 0.60 且非 C2                                    (suggested_weight = 0.75)
    - C0_NoConduction     : 其余有效 K 线                                                                                   (suggested_weight = 0.5)
    - C_Warmup            : 均线/ATR14 预热不足或 ATR14 <= 0                                                                (suggested_weight = 0.5)
"""
from __future__ import annotations

import math
from typing import Any, Dict, Sequence, Tuple

import numpy as np

from quant_lib.exits.parabolic_danger_k.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-cond"
DEFAULT_WINDOW = 10

CONDUCTION_STATES: Tuple[str, ...] = (
    "C2_StrongConduction",
    "C1_EarlyConduction",
    "C0_NoConduction",
    "C_Warmup",
)


def _window_vel_er_and_share(
    ma: np.ndarray,
    atr14: np.ndarray,
    window: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(ma)
    vel = np.full(n, np.nan, dtype=np.float64)
    er = np.full(n, np.nan, dtype=np.float64)
    share = np.full(n, np.nan, dtype=np.float64)
    if n <= window:
        return vel, er, share

    diffs = np.full(n, np.nan, dtype=np.float64)
    diffs[1:] = np.abs(ma[1:] - ma[:-1])

    for t in range(window, n):
        m_now = float(ma[t])
        m_prev = float(ma[t - window])
        at_now = float(atr14[t])
        d_win = diffs[t - window + 1 : t + 1]
        if not (
            math.isfinite(m_now)
            and math.isfinite(m_prev)
            and math.isfinite(at_now)
            and at_now > 0.0
            and np.all(np.isfinite(d_win))
        ):
            continue
        net_disp = m_now - m_prev
        vel[t] = net_disp / (float(window) * at_now)
        total_path = float(np.sum(d_win))
        if total_path <= 1e-12:
            er[t] = 0.0
            share[t] = 0.0
        else:
            er[t] = min(1.0, abs(net_disp) / total_path)
            share[t] = float(np.max(d_win)) / total_path
    return vel, er, share


def precompute_conduction_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    window: int = DEFAULT_WINDOW,
) -> Dict[str, Any]:
    """Precompute causal, mirror-invariant MA35/MA50/MA60 velocities, ER, and spike share."""
    _ = o
    n = len(c)
    if n == 0:
        empty = np.zeros(0, dtype=np.float64)
        return {
            "n": 0,
            "window": int(window),
            "atr14": empty,
            "v35": empty,
            "v50": empty,
            "v60": empty,
            "er35": empty,
            "er50": empty,
            "max_step_share35": empty,
        }

    p0 = float(c[0])
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0

    ma35_0 = compute_sma(c0, 35)
    ma50_0 = compute_sma(c0, 50)
    ma60_0 = compute_sma(c0, 60)
    atr14 = compute_atr14(h0, l0, c0)

    v35, er35, share35 = _window_vel_er_and_share(ma35_0, atr14, window)
    v50, er50, _ = _window_vel_er_and_share(ma50_0, atr14, window)
    v60, _, _ = _window_vel_er_and_share(ma60_0, atr14, window)

    return {
        "n": int(n),
        "window": int(window),
        "atr14": atr14,
        "v35": v35,
        "v50": v50,
        "v60": v60,
        "er35": er35,
        "er50": er50,
        "max_step_share35": share35,
    }


def evaluate_bar_conduction(ctx: Dict[str, Any], j: int, side: int) -> Dict[str, Any]:
    """Classify MA35/MA50/MA60 dynamic conduction state for candidate `side` at bar `j`."""
    n = int(ctx["n"])
    if side not in (1, -1) or not (0 <= j < n):
        return {
            "state": "C_Warmup",
            "sv35": None,
            "sv50": None,
            "sv60": None,
            "er35": None,
            "er50": None,
            "max_step_share35": None,
            "suggested_weight": 0.5,
        }

    s = float(side)
    sv35 = s * float(ctx["v35"][j])
    sv50 = s * float(ctx["v50"][j])
    sv60 = s * float(ctx["v60"][j])
    er35 = float(ctx["er35"][j])
    er50 = float(ctx["er50"][j])
    share35 = float(ctx["max_step_share35"][j])
    atr_j = float(ctx["atr14"][j])

    if (
        not (
            math.isfinite(atr_j)
            and atr_j > 0.0
            and math.isfinite(sv35)
            and math.isfinite(sv50)
            and math.isfinite(sv60)
            and math.isfinite(er35)
            and math.isfinite(er50)
            and math.isfinite(share35)
        )
    ):
        return {
            "state": "C_Warmup",
            "sv35": None,
            "sv50": None,
            "sv60": None,
            "er35": None,
            "er50": None,
            "max_step_share35": None,
            "suggested_weight": 0.5,
        }

    is_c2 = (
        (sv35 > sv50 > sv60)
        and (sv35 > 0.0)
        and (sv50 > 0.0)
        and (er35 >= 0.70)
        and (er50 >= 0.70)
        and (share35 <= 0.45)
    )
    is_c1 = (not is_c2) and (sv35 > sv50) and (sv35 > 0.0) and (sv50 > sv60) and (er35 >= 0.60)

    if is_c2:
        state = "C2_StrongConduction"
        weight = 1.0
    elif is_c1:
        state = "C1_EarlyConduction"
        weight = 0.75
    else:
        state = "C0_NoConduction"
        weight = 0.5

    return {
        "state": state,
        "sv35": round(sv35, 6),
        "sv50": round(sv50, 6),
        "sv60": round(sv60, 6),
        "er35": round(er35, 6),
        "er50": round(er50, 6),
        "max_step_share35": round(share35, 6),
        "suggested_weight": weight,
    }


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
) -> Dict[str, Any]:
    """Modular strategy adapter (`quant_lib/strategies/` contract) for `(symbol, tf)`."""
    _ = bars_by_tf
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_conduction_context(o, h, l, c)
    return {
        "symbol": symbol,
        "tf": tf,
        "conduction_ctx": ctx,
        "ready": len(bars) > 60 + DEFAULT_WINDOW,
    }
