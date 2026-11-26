"""Big-MA Background Direction & Pullback Location Classifier (`v1`, D-59 / D-75 / D-78).

Pure continuous-OHLC, strictly causal, affine-mirror & scale-invariant regime module.
Zero PnL, zero exits/entries imports, zero calendar-time parameters.

Mathematical Formulation (`p0 = closes[0]` origin-shifted prices `x0 = x - p0`):
  Given a 3-period tuple `(P1, P2, P3)` (e.g., `(100, 175, 300)` on `60m` or `(20, 35, 60)` on `1d`)
  and `side in {+1, -1}` (`s = float(side)`):
    1. Causal indicators (reusing `compute_sma`, `compute_atr14` from `ma355060_orbit_fsm/v1.py`):
       - `ATR14(t) = SMA(TR, 14)` on continuous bar sequence.
       - `MA_p(t)  = SMA(c0, p)` for `p in (P1, P2, P3)`.
       - `z_p(t)   = sqrt(p) * s * (MA_p(t) - MA_p(t - 3)) / (3 * ATR14(t))` (3-bar slope normalized
         to Brownian scale and ATR).
       - `valid(t) = isfinite(MA_P1, MA_P2, MA_P3, z_P2, z_P3, ATR14) and ATR14(t) > 0`.
    2. **F1 (Slope-Consensus, `theta` default `0.20`)**:
       - `0: BG_UNAVAILABLE` if `not valid(t)`
       - `1: BG_WITH`        if `z_P2 >= theta` and `z_P3 >= theta`
       - `3: BG_AGAINST`     if `z_P2 <= -theta` and `z_P3 <= -theta`
       - `2: BG_MIXED`       otherwise
    3. **F2 (Slope + Price Location)**:
       - `0: L_UNAVAILABLE`  if `not valid(t)`
       - When `F1 == BG_WITH`:
         * `1: L_W_TREND`    if `s * (c0[t] - MA_P1[t]) >= 0` (price on trend side of fast-big MA)
         * `2: L_W_PULLBACK` if `s * (c0[t] - MA_P1[t]) < 0` and `s * (c0[t] - MA_P3[t]) >= 0`
                             (pulled back past `MA_P1` into `[MA_P1, MA_P3]` corridor)
         * `3: L_W_BROKEN`   if `s * (c0[t] - MA_P3[t]) < 0` (broken past slow boundary `MA_P3`)
       - `4: L_MIXED`        when `F1 == BG_MIXED`
       - `5: L_AGAINST`      when `F1 == BG_AGAINST`
    4. **F3 (Stack-Order, no slope)**:
       - `0: BG_UNAVAILABLE` if `not valid(t)`
       - `1: BG_WITH`        if `s * (MA_P1 - MA_P2) > 0` and `s * (MA_P2 - MA_P3) > 0`
       - `3: BG_AGAINST`     if `s * (MA_P1 - MA_P2) < 0` and `s * (MA_P2 - MA_P3) < 0`
       - `2: BG_MIXED`       otherwise

Plain-Chinese meaning & failure boundaries:
  - 在看什么：用三条大均线 `(P1, P2, P3)` 判断当前方向是顺大背景（`WITH`）、震荡分歧（`MIXED`）还是逆大背景（`AGAINST`）；在顺大背景内进一步看价格是在趋势外侧（`W_TREND`）、回踩进大均线夹角走廊（`W_PULLBACK`）还是已经跌穿/涨破最慢大均线（`W_BROKEN`）。
  - 怎么算：先把价格减掉第 1 根收盘价保证平移/镜像对称，再算连续棒序 `SMA` 与 `ATR14`，用 `sqrt(p)` 校准三条大均线 3 根斜率 `z_p` 后按 `theta` 划分，无需任何自然时间参数。
  - 何时判错：① 急 V 型大反转初期，大均线斜率反应滞后，会暂时继续判成旧方向 `WITH` 或 `W_BROKEN`；② 同周期换算到大均线根数（如 `60m` 用 `100/175/300` 近似 `1d 20/35/60`）受日内盘口时长差异影响，含夜盘期货与纯日盘指数/股票并非固定倍数。
"""
from __future__ import annotations

import math
from typing import Any, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma355060_orbit_fsm.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-bigma-bg"

BG_UNAVAILABLE = 0
BG_WITH = 1
BG_MIXED = 2
BG_AGAINST = 3

L_UNAVAILABLE = 0
L_W_TREND = 1
L_W_PULLBACK = 2
L_W_BROKEN = 3
L_MIXED = 4
L_AGAINST = 5

F1_NAMES: Dict[int, str] = {
    BG_UNAVAILABLE: "UNAVAILABLE",
    BG_WITH: "WITH",
    BG_MIXED: "MIXED",
    BG_AGAINST: "AGAINST",
}

F2_NAMES: Dict[int, str] = {
    L_UNAVAILABLE: "UNAVAILABLE",
    L_W_TREND: "W_TREND",
    L_W_PULLBACK: "W_PULLBACK",
    L_W_BROKEN: "W_BROKEN",
    L_MIXED: "MIXED",
    L_AGAINST: "AGAINST",
}

DIFF_STEP_K = 3


def _slope_z(ma: np.ndarray, atr: np.ndarray, period: int, side: float) -> np.ndarray:
    n = len(ma)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= DIFF_STEP_K:
        return out
    diff = ma[DIFF_STEP_K:] - ma[:-DIFF_STEP_K]
    a = atr[DIFF_STEP_K:]
    ok = np.isfinite(diff) & np.isfinite(a) & (a > 0.0)
    vals = np.full(n - DIFF_STEP_K, np.nan, dtype=np.float64)
    scale = math.sqrt(float(period)) * side / float(DIFF_STEP_K)
    vals[ok] = scale * diff[ok] / a[ok]
    out[DIFF_STEP_K:] = vals
    return out


def precompute_big_ma_background(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Tuple[int, int, int] = (100, 175, 300),
) -> Dict[str, Any]:
    """Precompute origin-shifted causal SMAs and ATR14 for Big-MA background classification."""
    _ = opens
    if len(periods) != 3:
        raise ValueError(f"periods must be a 3-tuple, got {periods!r}")
    p_tuple = (int(periods[0]), int(periods[1]), int(periods[2]))
    if not (0 < p_tuple[0] < p_tuple[1] < p_tuple[2]):
        raise ValueError(f"periods must satisfy 0 < P1 < P2 < P3, got {p_tuple!r}")

    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {
            "n": 0,
            "periods": p_tuple,
            "c0": np.zeros(0, dtype=np.float64),
            "atr": np.zeros(0, dtype=np.float64),
            "ma": {p: np.zeros(0, dtype=np.float64) for p in p_tuple},
        }

    p0 = float(c[0])
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0
    atr = compute_atr14(h0, l0, c0)
    ma = {p: compute_sma(c0, p) for p in p_tuple}
    return {
        "n": int(n),
        "periods": p_tuple,
        "c0": c0,
        "atr": atr,
        "ma": ma,
    }


def classify_big_ma_background(
    ctx: Dict[str, Any],
    side: int,
    *,
    theta: float = 0.20,
) -> Dict[str, np.ndarray]:
    """Classify every bar into F1 (slope-consensus), F2 (slope+location), and F3 (stack-order)."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    n = int(ctx["n"])
    p1, p2, p3 = ctx["periods"]
    if n == 0:
        empty_i = np.zeros(0, dtype=np.int8)
        empty_f = np.zeros(0, dtype=np.float64)
        return {
            "f1": empty_i,
            "f2": empty_i,
            "f3": empty_i,
            "z1": empty_f,
            "z2": empty_f,
            "z3": empty_f,
        }

    s = float(side)
    c0: np.ndarray = ctx["c0"]
    atr: np.ndarray = ctx["atr"]
    ma1: np.ndarray = ctx["ma"][p1]
    ma2: np.ndarray = ctx["ma"][p2]
    ma3: np.ndarray = ctx["ma"][p3]

    z1 = _slope_z(ma1, atr, p1, s)
    z2 = _slope_z(ma2, atr, p2, s)
    z3 = _slope_z(ma3, atr, p3, s)

    valid = (
        np.isfinite(ma1)
        & np.isfinite(ma2)
        & np.isfinite(ma3)
        & np.isfinite(z2)
        & np.isfinite(z3)
        & np.isfinite(atr)
        & (atr > 0.0)
    )

    # F1: slope-consensus
    f1 = np.full(n, BG_UNAVAILABLE, dtype=np.int8)
    with_f1 = valid & (z2 >= theta) & (z3 >= theta)
    against_f1 = valid & (z2 <= -theta) & (z3 <= -theta)
    f1[valid] = BG_MIXED
    f1[with_f1] = BG_WITH
    f1[against_f1] = BG_AGAINST

    # F2: slope + price location
    f2 = np.full(n, L_UNAVAILABLE, dtype=np.int8)
    d1 = s * (c0 - ma1)
    d3 = s * (c0 - ma3)
    f2[valid & (f1 == BG_MIXED)] = L_MIXED
    f2[valid & (f1 == BG_AGAINST)] = L_AGAINST
    w_mask = valid & (f1 == BG_WITH)
    f2[w_mask & (d1 >= 0.0)] = L_W_TREND
    f2[w_mask & (d1 < 0.0) & (d3 >= 0.0)] = L_W_PULLBACK
    f2[w_mask & (d3 < 0.0)] = L_W_BROKEN

    # F3: stack-order (no slope)
    f3 = np.full(n, BG_UNAVAILABLE, dtype=np.int8)
    g12 = s * (ma1 - ma2)
    g23 = s * (ma2 - ma3)
    f3[valid] = BG_MIXED
    f3[valid & (g12 > 0.0) & (g23 > 0.0)] = BG_WITH
    f3[valid & (g12 < 0.0) & (g23 < 0.0)] = BG_AGAINST

    return {
        "f1": f1,
        "f2": f2,
        "f3": f3,
        "z1": z1,
        "z2": z2,
        "z3": z3,
    }
