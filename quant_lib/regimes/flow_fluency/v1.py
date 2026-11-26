"""Decoupled Bar-by-Bar Flow Fluency Regime Combinator & Context (`v1`, D-59 / D-75 / D-76).

Exact Design & Layering:
  - Wraps or shares `quant_lib.regimes.ma_primitives` causal OHLC/ATR/SMA context without mutating
    or duplicating kinematic calculations (`ensure_fluency_caches(ctx)` attaches `kline_fluency_cache`
    and `ma_fluency_cache` in place when an existing `ma_primitives` ctx is passed).
  - Keeps Layer A (pure OHLC K-line laminar flow `kline_fluency.py`) and Layer B (arbitrary single-MA
    trajectory smoothness `ma_fluency.py`) strictly decoupled and independently callable.
  - Exposes `make_fluency_regime_gate(...)` and `REGIME_FN` for thin `quant_lib/strategies/` recipes.

Plain-Chinese meaning & failure boundary:
  - 在看什么：把“K 线层流干净度”和“任意均线轨迹丝滑度”拆成两套可单独调用、也可按需拼装的逐 K 连续状态机。
  - 怎么算：复用 `ma_primitives` 零日历连续坐标，K 线层看真实波幅效率/中点线性度/防单棒脉冲，均线层看跨周期无量纲速度一致性/防顿挫/二次曲线拟合，并各自用滞回输出连续状态与破裂事件。
  - 什么时候会错：均线层存在滞后，K 线层在极端高潮末端前仍显流畅；下游用作背景/过滤/离场辅助时须搭配各自尺度检验，不可无条件代替位置判断。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import (
    DEFAULT_PERIODS,
    precompute_ma_primitives_context,
)

from .kline_fluency import (
    DEFAULT_K_WINDOW,
    K_FLUENCY_STATES,
    K_STATE_CHOP_OVERLAP,
    K_STATE_CODE_TO_NAME,
    K_STATE_LAMINAR_STREAM,
    K_STATE_SPIKY_JUMP,
    K_STATE_STEADY_FLOW,
    evaluate_bar_kline_fluency,
    scan_kline_fluency,
)
from .ma_fluency import (
    M_STATE_CODE_TO_NAME,
    M_STATE_FLAT_TANGLE,
    M_STATE_JERKY_KINK,
    M_STATE_SILKY_TREND,
    M_STATE_SMOOTH_CURVE,
    MA_FLUENCY_STATES,
    evaluate_bar_ma_fluency,
    scan_ma_fluency,
)

VERSION = "1.0.0-flow-fluency"


def ensure_fluency_caches(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Attach fluency layer caches onto an existing `ma_primitives` context without recomputing kinematics."""
    ctx.setdefault("kline_fluency_cache", {})
    ctx.setdefault("ma_fluency_cache", {})
    return ctx


def precompute_fluency_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = DEFAULT_PERIODS,
    k_window: int = DEFAULT_K_WINDOW,
) -> Dict[str, Any]:
    """Build or wrap strictly causal `ma_primitives` context and attach Layer-A/Layer-B fluency caches."""
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=periods)
    ensure_fluency_caches(ctx)
    ctx["flow_fluency_version"] = VERSION
    ctx["default_k_window"] = int(k_window)
    return ctx


def evaluate_bar_fluency(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    periods: Sequence[int] = (10, 20),
    k_window: int = DEFAULT_K_WINDOW,
) -> Dict[str, Any]:
    """Evaluate Layer-A K-line laminar flow and Layer-B MA smoothness independently at bar `j`."""
    ensure_fluency_caches(ctx)
    k_res = evaluate_bar_kline_fluency(ctx, int(j), side=side, window=int(k_window))
    ma_res: Dict[int, Dict[str, Any]] = {}
    for p in periods:
        p_int = int(p)
        ma_res[p_int] = evaluate_bar_ma_fluency(ctx, p_int, int(j), side=side)
    return {
        "j": int(j),
        "side": side,
        "kline": k_res,
        "ma": ma_res,
    }


def make_fluency_regime_gate(
    k_min_state: int | None = None,
    k_require_dir: bool = False,
    forbid_k_spiky: bool = False,
    ma_requirements: Sequence[Tuple[int, int, bool]] = (),
    k_window: int = DEFAULT_K_WINDOW,
) -> Callable[[Dict[str, Any], int, int], bool]:
    """Create a decoupled `(ctx, j, side) -> bool` recipe gate for K-only, MA-only, or K+MA filtering."""
    reqs = tuple((int(p), int(min_st), bool(req_dir)) for p, min_st, req_dir in ma_requirements)
    kw = int(k_window)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> bool:
        if side not in (1, -1):
            raise ValueError(f"side must be 1 or -1, got {side!r}")
        ensure_fluency_caches(ctx)
        if k_min_state is not None or forbid_k_spiky:
            kr = scan_kline_fluency(ctx, window=kw)
            kst = int(kr["state"][j])
            kd = int(kr["state_dir"][j])
            if forbid_k_spiky and kst == K_STATE_SPIKY_JUMP:
                return False
            if k_min_state is not None:
                if kst < int(k_min_state):
                    return False
                if k_require_dir and kd != int(side):
                    return False
        for p_int, min_st, req_dir in reqs:
            mr = scan_ma_fluency(ctx, p_int)
            mst = int(mr["state"][j])
            md = int(mr["state_dir"][j])
            if mst < min_st:
                return False
            if req_dir and md != int(side):
                return False
        return True

    return _gate


REGIME_FN = precompute_fluency_context

__all__ = [
    "VERSION",
    "DEFAULT_K_WINDOW",
    "K_STATE_CHOP_OVERLAP",
    "K_STATE_SPIKY_JUMP",
    "K_STATE_STEADY_FLOW",
    "K_STATE_LAMINAR_STREAM",
    "K_FLUENCY_STATES",
    "K_STATE_CODE_TO_NAME",
    "M_STATE_FLAT_TANGLE",
    "M_STATE_JERKY_KINK",
    "M_STATE_SMOOTH_CURVE",
    "M_STATE_SILKY_TREND",
    "MA_FLUENCY_STATES",
    "M_STATE_CODE_TO_NAME",
    "ensure_fluency_caches",
    "precompute_fluency_context",
    "scan_kline_fluency",
    "evaluate_bar_kline_fluency",
    "scan_ma_fluency",
    "evaluate_bar_ma_fluency",
    "evaluate_bar_fluency",
    "make_fluency_regime_gate",
    "REGIME_FN",
]
