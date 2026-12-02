r"""早段未交叉圆弧初转背景状态机（`early_arc_pre_cross_v1` · Run 272 · D-78 Gate 1+2）。

大白话定位：
  专门识别 `S-0795` 这类「快线已经先拐头推进、价格已经越过 `MA20`，但 `MA20` 与 `MA35` 尚未完成金叉/死叉」的早段圆弧转折背景。
  它与要求 `MA20/MA35` 已顺排的延续护盾（`SAC2 / TYV`）在定义域上严格互斥（`s*(MA20-MA35) <= 0`），用于检验早段初转背景是否具备独立正期望，而不是往原延续护盾里硬塞 `OR` 补丁。

完整数学公式（纯 OHLC + 纯 SMA，连续 K 线棒序，D-75，原点平移 `p0 = C_0`，零浮点魔数阈值）：
  令 `s in {+1, -1}` 为方向符号（`+1` 多，`-1` 空）；`C_0(t) = C(t) - C(0)`；
  `MA_k(t) = SMA_k(C_0)(t)`，`v_k(t) = s * (MA_k(t) - MA_k(t-1))`。

  预交叉定义域：`pre_cross(t) := [s * (MA20(t) - MA35(t)) <= 0]`。

  三种零魔数候选刻画（递增严格度）：
  1. **`EAPC_F1`（预交叉收敛）**：
     `pre_cross(t) AND [s*(MA5(t)-MA10(t)) > 0] AND [v10(t) > 0] AND [v20(t) > v35(t)] AND [s*(C_0(t)-MA20(t)) > 0]`
     含义：20/35 尚未交叉，但 5/10 已顺排且 MA10 推进、20 向 35 收拢、收盘已越过 MA20。
  2. **`EAPC_F2`（预交叉 MA20 圆弧拐头）**：
     `EAPC_F1(t) AND [v20(t) > 0] AND [v5(t) > 0]`
     含义：在 F1 基础上要求 `MA20` 本身已拐头顺向推进（而非仅减速）且 `MA5` 持续顺推。
  3. **`EAPC_F3`（预交叉圆弧脱箱）**：
     `EAPC_F2(t) AND (not is_coil(t))`
     含义：在 F2 基础上叠 `box_ma_comp_v1` 脱箱过滤，拦截死横盘内的假拐头。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context


def _sma_causal(arr: np.ndarray, window: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if window <= 0 or n < window:
        return out
    cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
    out[window - 1 :] = (cs[window:] - cs[:-window]) / float(window)
    return out


def precompute_early_arc_pre_cross_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute `EAPC_F1 / F2 / F3` boolean masks for both sides (`+1`, `-1`) strictly causally."""
    c_f = np.asarray(c, dtype=np.float64)
    n = len(c_f)
    p0 = float(c_f[0]) if n > 0 else 0.0
    c0 = c_f - p0

    m5 = _sma_causal(c0, 5)
    m10 = _sma_causal(c0, 10)
    m20 = _sma_causal(c0, 20)
    m35 = _sma_causal(c0, 35)

    if shared_box_ctx is not None:
        bctx = shared_box_ctx
    else:
        pctx = (
            shared_prim_ctx
            if shared_prim_ctx is not None
            else precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60))
        )
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)

    is_coil = np.asarray(bctx.get("is_coil", np.zeros(n, dtype=bool)), dtype=bool)
    if len(is_coil) != n:
        is_coil = np.zeros(n, dtype=bool)

    valid = np.zeros(n, dtype=bool)
    if n >= 37:
        valid[36:] = (
            np.isfinite(m35[36:])
            & np.isfinite(m35[35:-1])
            & np.isfinite(m20[36:])
            & np.isfinite(m20[35:-1])
            & np.isfinite(m10[36:])
            & np.isfinite(m10[35:-1])
            & np.isfinite(m5[36:])
            & np.isfinite(m5[35:-1])
        )

    dm5 = np.zeros(n, dtype=np.float64)
    dm10 = np.zeros(n, dtype=np.float64)
    dm20 = np.zeros(n, dtype=np.float64)
    dm35 = np.zeros(n, dtype=np.float64)
    if n > 1:
        dm5[1:] = m5[1:] - m5[:-1]
        dm10[1:] = m10[1:] - m10[:-1]
        dm20[1:] = m20[1:] - m20[:-1]
        dm35[1:] = m35[1:] - m35[:-1]

    by_side: Dict[int, Dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        s = float(sgn)
        pre_cross = s * (m20 - m35) <= 0.0
        fast_ok = (s * (m5 - m10) > 0.0) & (s * dm10 > 0.0)
        converging = (s * dm20) > (s * dm35)
        price_over_m20 = s * (c0 - m20) > 0.0

        f1 = valid & pre_cross & fast_ok & converging & price_over_m20
        f2 = f1 & (s * dm20 > 0.0) & (s * dm5 > 0.0)
        f3 = f2 & (~is_coil)
        by_side[sgn] = {"F1": f1, "F2": f2, "F3": f3, "pre_cross": valid & pre_cross}

    return {
        "n": n,
        "p0": p0,
        "by_side": by_side,
        "is_coil": is_coil,
    }
