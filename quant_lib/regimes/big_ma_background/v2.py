"""Big-MA Background v2: 3-Way MIXED State Partition (`M1_FastLead`, `M2_EnvelopeBreak`, `M3_SlopeAccel`).

Pure continuous-OHLC, strictly causal, affine-mirror & scale-invariant extension of `v1.py`
(`sha12=f6eda87ebc71`, untouched). Zero PnL, zero exits/entries imports, zero calendar parameters.

Mathematical Formulations (`p0 = closes[0]` origin-shifted coordinates):
  Reuses `precompute_big_ma_background` and `classify_big_ma_background` (`v1.py`).
  On bars where `v1.f1 == BG_MIXED (2)`, partitions `MIXED` into 3 sub-states using zero
  additional constants (with `s = float(side)`, `d1 = s * (c0 - ma1)`, `z1, z2` from `v1`):

    1. `M1_FastLead` (Kinematic Fast-MA Lead, uses `theta`):
       - `z_thr = max(float(theta), 0.0)`
       - If `z_thr > 0.0`: `MX_TURN_WITH` iff `z1 >= z_thr and d1 > 0`; `MX_TURN_AGAINST` iff `z1 <= -z_thr and d1 < 0`
       - If `z_thr == 0.0`: `MX_TURN_WITH` iff `z1 > 0 and d1 > 0`; `MX_TURN_AGAINST` iff `z1 < 0 and d1 < 0`
       - Else `MX_CHOP`
    2. `M2_EnvelopeBreak` (Spatial 3-MA Envelope Breakout, zero constants):
       - `sc = s * c0`, `ma_hi = max(s * ma1, s * ma2, s * ma3)`, `ma_lo = min(s * ma1, s * ma2, s * ma3)`
       - `MX_TURN_WITH` iff `sc > ma_hi and z1 > 0`
       - `MX_TURN_AGAINST` iff `sc < ma_lo and z1 < 0`
       - Else `MX_CHOP`
    3. `M3_SlopeAccel` (Second-Order Slope Convergence `dz2`, step `k = 3`, zero new constants):
       - `dz2[t] = z2[t] - z2[t - 3]` (`nan` for `t < 3`)
       - `MX_TURN_WITH` iff `z1 > 0 and isfinite(dz2) and dz2 > 0 and d1 > 0`
       - `MX_TURN_AGAINST` iff `z1 < 0 and isfinite(dz2) and dz2 < 0 and d1 < 0`
       - Else `MX_CHOP`

  Outputs:
    - 5-state arrays `m1, m2, m3` (`0:UNAVAILABLE, 1:WITH, 2:MX_TURN_WITH, 3:MX_CHOP, 4:MX_TURN_AGAINST, 5:AGAINST`)
    - 7-state arrays `f2_m1, f2_m2, f2_m3` (`0:UNAVAILABLE, 1:W_TREND, 2:W_PULLBACK, 3:W_BROKEN,
      4:MX_TURN_WITH, 5:MX_CHOP, 6:MX_TURN_AGAINST, 7:AGAINST`)
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

from quant_lib.regimes.big_ma_background.v1 import (
    BG_AGAINST,
    BG_MIXED,
    BG_UNAVAILABLE,
    BG_WITH,
    DIFF_STEP_K,
    L_AGAINST,
    L_W_BROKEN,
    L_W_PULLBACK,
    L_W_TREND,
    classify_big_ma_background,
)

VERSION = "2.0.0-bigma-bg"

BG2_UNAVAILABLE = 0
BG2_WITH = 1
BG2_MX_TURN_WITH = 2
BG2_MX_CHOP = 3
BG2_MX_TURN_AGAINST = 4
BG2_AGAINST = 5

V2_NAMES: Dict[int, str] = {
    BG2_UNAVAILABLE: "UNAVAILABLE",
    BG2_WITH: "WITH",
    BG2_MX_TURN_WITH: "MX_TURN_WITH",
    BG2_MX_CHOP: "MX_CHOP",
    BG2_MX_TURN_AGAINST: "MX_TURN_AGAINST",
    BG2_AGAINST: "AGAINST",
}

F2M_UNAVAILABLE = 0
F2M_W_TREND = 1
F2M_W_PULLBACK = 2
F2M_W_BROKEN = 3
F2M_MX_TURN_WITH = 4
F2M_MX_CHOP = 5
F2M_MX_TURN_AGAINST = 6
F2M_AGAINST = 7

F2M_NAMES: Dict[int, str] = {
    F2M_UNAVAILABLE: "UNAVAILABLE",
    F2M_W_TREND: "W_TREND",
    F2M_W_PULLBACK: "W_PULLBACK",
    F2M_W_BROKEN: "W_BROKEN",
    F2M_MX_TURN_WITH: "MX_TURN_WITH",
    F2M_MX_CHOP: "MX_CHOP",
    F2M_MX_TURN_AGAINST: "MX_TURN_AGAINST",
    F2M_AGAINST: "AGAINST",
}

V2_FORMULATIONS: Tuple[str, ...] = ("M1_FastLead", "M2_EnvelopeBreak", "M3_SlopeAccel")


def _build_5_and_7_arrays(
    f1: np.ndarray,
    f2: np.ndarray,
    mixed: np.ndarray,
    tw: np.ndarray,
    ta: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    n = len(f1)
    ch = mixed & (~tw) & (~ta)

    m_arr = np.full(n, BG2_UNAVAILABLE, dtype=np.int8)
    m_arr[f1 == BG_WITH] = BG2_WITH
    m_arr[tw] = BG2_MX_TURN_WITH
    m_arr[ch] = BG2_MX_CHOP
    m_arr[ta] = BG2_MX_TURN_AGAINST
    m_arr[f1 == BG_AGAINST] = BG2_AGAINST

    f2m_arr = np.full(n, F2M_UNAVAILABLE, dtype=np.int8)
    f2m_arr[f2 == L_W_TREND] = F2M_W_TREND
    f2m_arr[f2 == L_W_PULLBACK] = F2M_W_PULLBACK
    f2m_arr[f2 == L_W_BROKEN] = F2M_W_BROKEN
    f2m_arr[tw] = F2M_MX_TURN_WITH
    f2m_arr[ch] = F2M_MX_CHOP
    f2m_arr[ta] = F2M_MX_TURN_AGAINST
    f2m_arr[f2 == L_AGAINST] = F2M_AGAINST

    return m_arr, f2m_arr


def classify_big_ma_background_v2(
    ctx: Dict[str, Any],
    side: int,
    *,
    theta: float = 0.20,
) -> Dict[str, np.ndarray]:
    """Classify every bar under v2 (`M1_FastLead`, `M2_EnvelopeBreak`, `M3_SlopeAccel`)."""
    v1_res = classify_big_ma_background(ctx, side, theta=theta)
    n = int(ctx["n"])
    if n == 0:
        empty_i = np.zeros(0, dtype=np.int8)
        empty_f = np.zeros(0, dtype=np.float64)
        return {
            "m1": empty_i,
            "m2": empty_i,
            "m3": empty_i,
            "f2_m1": empty_i,
            "f2_m2": empty_i,
            "f2_m3": empty_i,
            "z1": empty_f,
            "z2": empty_f,
            "z3": empty_f,
            "dz2": empty_f,
        }

    s = float(side)
    p1, p2, p3 = ctx["periods"]
    c0: np.ndarray = ctx["c0"]
    ma1: np.ndarray = ctx["ma"][p1]
    ma2: np.ndarray = ctx["ma"][p2]
    ma3: np.ndarray = ctx["ma"][p3]

    f1 = v1_res["f1"]
    f2 = v1_res["f2"]
    z1 = v1_res["z1"]
    z2 = v1_res["z2"]
    z3 = v1_res["z3"]

    mixed = f1 == BG_MIXED
    d1 = s * (c0 - ma1)

    # M1_FastLead
    z_thr = max(float(theta), 0.0)
    if z_thr > 0.0:
        tw1 = mixed & (z1 >= z_thr) & (d1 > 0.0)
        ta1 = mixed & (z1 <= -z_thr) & (d1 < 0.0)
    else:
        tw1 = mixed & (z1 > 0.0) & (d1 > 0.0)
        ta1 = mixed & (z1 < 0.0) & (d1 < 0.0)
    m1, f2_m1 = _build_5_and_7_arrays(f1, f2, mixed, tw1, ta1)

    # M2_EnvelopeBreak
    sc = s * c0
    sm1 = s * ma1
    sm2 = s * ma2
    sm3 = s * ma3
    ma_hi = np.maximum(sm1, np.maximum(sm2, sm3))
    ma_lo = np.minimum(sm1, np.minimum(sm2, sm3))
    tw2 = mixed & (sc > ma_hi) & (z1 > 0.0)
    ta2 = mixed & (sc < ma_lo) & (z1 < 0.0)
    m2, f2_m2 = _build_5_and_7_arrays(f1, f2, mixed, tw2, ta2)

    # M3_SlopeAccel
    dz2 = np.full(n, np.nan, dtype=np.float64)
    if n > DIFF_STEP_K:
        dz2[DIFF_STEP_K:] = z2[DIFF_STEP_K:] - z2[:-DIFF_STEP_K]
    dz2_fin = np.isfinite(dz2)
    tw3 = mixed & (z1 > 0.0) & dz2_fin & (dz2 > 0.0) & (d1 > 0.0)
    ta3 = mixed & (z1 < 0.0) & dz2_fin & (dz2 < 0.0) & (d1 < 0.0)
    m3, f2_m3 = _build_5_and_7_arrays(f1, f2, mixed, tw3, ta3)

    return {
        "m1": m1,
        "m2": m2,
        "m3": m3,
        "f2_m1": f2_m1,
        "f2_m2": f2_m2,
        "f2_m3": f2_m3,
        "z1": z1,
        "z2": z2,
        "z3": z3,
        "dz2": dz2,
    }
