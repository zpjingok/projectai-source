r"""Left-Side Fast/Slow MA Overtake & MA10 Peak-Stall Kinematic State Machine
(`fast_ma_overtake_stall_v1.py` · `D-68 / D-75 / D-78 / D-80`).

Physical Phenomenon & Pure-SMA Kinematics (Long `sgn = +1`; Short `sgn = -1` exact mirror):
  Let origin-shifted signed coordinates be:
      c_s(t) = sgn * (C(t) - p_0),   o_s(t) = sgn * (O(t) - p_0),
      m_p(t) = sgn * (SMA_p(t) - p_0),   p in {3, 5, 10, 20},
      v_p(t) = m_p(t) - m_p(t - 1),        (1st difference / velocity)
      a_p(t) = v_p(t) - v_p(t - 1),        (2nd difference / acceleration)
  and rolling causal peak velocities over recent short windows:
      v_{3,pk}(t)  = max_{k in [t-3, t]} v_3(k),
      v_{10,pk}(t) = max_{k in [t-4, t]} v_{10}(k).

  When a short-term impulse stops expanding and begins to stall *before* price breaks down through
  `MA5` (so `MA3` has not yet crossed below `MA5` on the right side):
    1. Because `SMA_3` has a shorter window than `SMA_5`, `SMA_3` brakes first (`a_3(t) < 0` and
       `v_3(t)` falls away from its recent peak `v_{3,pk}(t)`), while `SMA_5` is still dropping old
       bars from 5 bars ago and maintains higher pro-trend speed (`v_5(t) > v_3(t)`) or even
       accelerates (`a_5(t) > 0 > a_3(t)`). This "slower MA5 overtakes braking MA3" fingerprint
       recurs across `CZCE.SH 5m` (`09:25~09:30` & `10:00~10:10`), `OILUSD 120m` (`TRG-0016`),
       `SHFE.sn 60m` (`TRG-0019`), and `DCE.jm 15m` (`TRG-0014`).
    2. Distinguishing a healthy mid-wave pause (e.g. `CZCE.SH 5m 09:25~09:30`, where `MA10` is still
       near peak speed at `84%~100%` of `v_{10,pk}`) from a genuine short-wave exhaustion (e.g.
       `CZCE.SH 5m 10:00~10:10`, where `MA10` drops from `-2.70` to `-1.70 -> -1.50`, i.e. `55%~63%`
       of peak): require `MA10` velocity to decay substantially from its causal 5-bar peak
       (`v_{10}(t) <= 0.78 * v_{10,pk}(t)` with `v_{10,pk}(t) >= 0.12 * ATR_14(t)`).

Four Causal States (`0..3`):
  - `FMS0_IDLE (0)`: No active overtake/stall condition.
  - `FMS1_MA5_OVERTAKE_MA3 (1)`: Active impulse (`v_{3,pk} >= 0.25 ATR`, `v_5 > 0`, `m_3 >= m_5 - 0.15 ATR`),
    `MA3` braking (`a_3 < 0` or `v_3 <= 0.05 ATR`) AND `MA5` overtakes `MA3` (`v_5 > v_3`).
    (Mid-trend pullback warning; should NOT blindly flatten strong trend runners by itself.)
  - `FMS2_OVERTAKE_MA10_STALL (2)`: `FMS1` (or `v_3 <= 0.05 ATR < v_5`) AND `MA10` peak-stall
    (`v_{10,pk} >= 0.12 ATR` and `v_{10}(t) <= 0.78 * v_{10,pk}(t)` and `a_{10}(t) <= 0.05 ATR`).
    (Left-side short-wave exhaustion lock signal.)
  - `FMS3_STALL_REVERSAL_CLOSE (3)`: `FMS2` AND bar-level stall/reversal confirmation at close:
    (`c_s(t) - o_s(t) <= 0.15 ATR` [small/opposite body] OR `c_s(t) < c_s(t-4)` [`SMA5` dropout break]
    OR `h_s(t) <= h_s(t-1)` [failed new extreme]).

Three Parallel Formulations (`ALL_FMS_FORMULATIONS`, `AGENTS.md` Rule 2):
  1. `FMS_F1_OvertakeOnly`: Active when `state >= FMS1` (ablation control without `MA10` stall).
  2. `FMS_F2_Overtake_MA10Stall`: Active when `state >= FMS2` (primary left-side lock candidate).
  3. `FMS_F3_AccelFlip_MA10Stall`: Strict 2nd-derivative flip (`(a_3 < 0 < a_5)` OR `v_3 <= 0.05 ATR < v_5`)
     combined with `MA10` peak stall.

Hard Constitutional Locks (`D-75 / D-80`):
  - Pure `regimes/` module: ZERO `entries/` / `exits/` / `pandas` / `datetime` imports.
  - Continuous bar-index OHLC + pure `SMA` only; exact affine mirror & positive scale invariance.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-fast-ma-overtake-stall-fsm"

FMS0_IDLE = 0
FMS1_MA5_OVERTAKE_MA3 = 1
FMS2_OVERTAKE_MA10_STALL = 2
FMS3_STALL_REVERSAL_CLOSE = 3

FMS_STATE_NAMES: Dict[int, str] = {
    FMS0_IDLE: "FMS0_IDLE",
    FMS1_MA5_OVERTAKE_MA3: "FMS1_MA5_OVERTAKE_MA3",
    FMS2_OVERTAKE_MA10_STALL: "FMS2_OVERTAKE_MA10_STALL",
    FMS3_STALL_REVERSAL_CLOSE: "FMS3_STALL_REVERSAL_CLOSE",
}

FMS_F1_OVERTAKE_ONLY = "FMS_F1_OvertakeOnly"
FMS_F2_OVERTAKE_MA10_STALL = "FMS_F2_Overtake_MA10Stall"
FMS_F3_ACCELFLIP_MA10_STALL = "FMS_F3_AccelFlip_MA10Stall"

ALL_FMS_FORMULATIONS: Tuple[str, ...] = (
    FMS_F1_OVERTAKE_ONLY,
    FMS_F2_OVERTAKE_MA10_STALL,
    FMS_F3_ACCELFLIP_MA10_STALL,
)


def _rolling_max_causal(arr: np.ndarray, window: int) -> np.ndarray:
    """Strictly causal rolling max over `[i - window + 1 .. i]` without NaN pollution."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n == 0 or window <= 0:
        return out
    for i in range(n):
        lo = max(0, i - window + 1)
        seg = arr[lo : i + 1]
        fin = seg[np.isfinite(seg)]
        if fin.size > 0:
            out[i] = float(np.max(fin))
    return out


def precompute_fast_ma_overtake_stall_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `p0 = C_0` pure-SMA kinematics context for `fast_ma_overtake_stall_v1`."""
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o_f, h_f, l_f, c_f, periods=(3, 5, 10, 20))
    )
    for p in (3, 5, 10, 20):
        ensure_period(pctx, p)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "cache": {},
    }


def _compute_side_arrays(pctx: Dict[str, Any], sgn: int) -> Dict[str, np.ndarray]:
    fsgn = float(sgn)
    n = int(pctx["n"])
    atr: np.ndarray = pctx["atr"]

    o_s = fsgn * pctx["o_rel"]
    c_s = fsgn * pctx["c_rel"]
    h_s = pctx["h_rel"] if sgn == 1 else -pctx["l_rel"]

    m3 = fsgn * ensure_period(pctx, 3)["ma_rel"]
    m5 = fsgn * ensure_period(pctx, 5)["ma_rel"]
    m10 = fsgn * ensure_period(pctx, 10)["ma_rel"]

    v3 = np.full(n, np.nan, dtype=np.float64)
    v5 = np.full(n, np.nan, dtype=np.float64)
    v10 = np.full(n, np.nan, dtype=np.float64)
    a3 = np.full(n, np.nan, dtype=np.float64)
    a5 = np.full(n, np.nan, dtype=np.float64)
    a10 = np.full(n, np.nan, dtype=np.float64)

    if n > 1:
        v3[1:] = m3[1:] - m3[:-1]
        v5[1:] = m5[1:] - m5[:-1]
        v10[1:] = m10[1:] - m10[:-1]
    if n > 2:
        a3[2:] = v3[2:] - v3[1:-1]
        a5[2:] = v5[2:] - v5[1:-1]
        a10[2:] = v10[2:] - v10[1:-1]

    v3_pk = _rolling_max_causal(v3, 4)
    v10_pk = _rolling_max_causal(v10, 5)

    state = np.zeros(n, dtype=np.int8)
    is_overtake = np.zeros(n, dtype=bool)
    is_ma10_stall = np.zeros(n, dtype=bool)
    is_accel_flip = np.zeros(n, dtype=bool)
    ma10_ratio = np.full(n, np.nan, dtype=np.float64)

    for i in range(14, n):
        at = float(atr[i])
        if not (
            np.isfinite(at)
            and at > 1e-12
            and np.isfinite(v3[i])
            and np.isfinite(v5[i])
            and np.isfinite(v10[i])
            and np.isfinite(a3[i])
            and np.isfinite(a5[i])
            and np.isfinite(a10[i])
            and np.isfinite(v3_pk[i])
            and np.isfinite(v10_pk[i])
            and np.isfinite(m3[i])
            and np.isfinite(m5[i])
        ):
            continue

        eps = 1e-7 * at
        v3_i, v5_i, v10_i = float(v3[i]), float(v5[i]), float(v10[i])
        a3_i, a5_i, a10_i = float(a3[i]), float(a5[i]), float(a10[i])
        pk3_i, pk10_i = float(v3_pk[i]), float(v10_pk[i])

        if pk10_i > eps:
            ma10_ratio[i] = v10_i / pk10_i

        # Active short-term pro-trend push prior to cross-down breakdown
        had_push = (pk3_i >= 0.25 * at) and (v5_i > eps) and ((float(m3[i]) - float(m5[i])) >= -0.15 * at)
        if not had_push:
            continue

        # Core MA5 overtaking braking MA3
        ma3_braking = (a3_i < -eps) or (v3_i <= 0.05 * at)
        overtake = ma3_braking and (v5_i > v3_i + eps)
        if not overtake:
            continue

        is_overtake[i] = True

        # Strict 2nd-derivative flip: MA3 decelerating while MA5 accelerates pro-trend (or MA3 stalled <= 0.05A)
        accel_flip = ((a3_i < -eps) and (a5_i > eps)) or (v3_i <= 0.05 * at)
        is_accel_flip[i] = bool(accel_flip)

        # MA10 peak-stall confirmation: MA10 had meaningful impulse and now lost >=22% of its 5-bar peak speed
        ma10_stall = (pk10_i >= 0.12 * at) and (v10_i <= 0.78 * pk10_i + eps) and (a10_i <= 0.05 * at)
        is_ma10_stall[i] = bool(ma10_stall)

        if not ma10_stall:
            state[i] = FMS1_MA5_OVERTAKE_MA3
            continue

        # Bar-level stall / reversal confirmation at close
        body_s = float(c_s[i]) - float(o_s[i])
        brk_pk5 = (i >= 4) and (float(c_s[i]) < float(c_s[i - 4]) - eps)
        no_new_ext = float(h_s[i]) <= float(h_s[i - 1]) + eps
        if (body_s <= 0.15 * at) or brk_pk5 or no_new_ext:
            state[i] = FMS3_STALL_REVERSAL_CLOSE
        else:
            state[i] = FMS2_OVERTAKE_MA10_STALL

    return {
        "state": state,
        "is_overtake": is_overtake,
        "is_ma10_stall": is_ma10_stall,
        "is_accel_flip": is_accel_flip,
        "v3_atr": np.where(np.isfinite(atr) & (atr > 1e-12), v3 / atr, np.nan),
        "v5_atr": np.where(np.isfinite(atr) & (atr > 1e-12), v5 / atr, np.nan),
        "v10_atr": np.where(np.isfinite(atr) & (atr > 1e-12), v10 / atr, np.nan),
        "a3_atr": np.where(np.isfinite(atr) & (atr > 1e-12), a3 / atr, np.nan),
        "a5_atr": np.where(np.isfinite(atr) & (atr > 1e-12), a5 / atr, np.nan),
        "ma10_ratio": ma10_ratio,
    }


def scan_fast_ma_overtake_stall_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = FMS_F2_OVERTAKE_MA10_STALL,
) -> Dict[str, np.ndarray]:
    """Return strictly causal arrays for side `sgn in (+1, -1)` and requested `formulation`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn!r}")
    if formulation not in ALL_FMS_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}; expected one of {ALL_FMS_FORMULATIONS}")

    base = ctx["cache"].get(sgn)
    if base is None:
        base = _compute_side_arrays(ctx["prim_ctx"], sgn)
        ctx["cache"][sgn] = base

    st = base["state"]
    if formulation == FMS_F1_OVERTAKE_ONLY:
        active = st >= FMS1_MA5_OVERTAKE_MA3
    elif formulation == FMS_F2_OVERTAKE_MA10_STALL:
        active = st >= FMS2_OVERTAKE_MA10_STALL
    else:
        active = (st >= FMS2_OVERTAKE_MA10_STALL) & base["is_accel_flip"]

    out = dict(base)
    out["is_active"] = active
    return out


def evaluate_bar_fast_ma_overtake_stall(
    ctx: Dict[str, Any],
    idx: int,
    sgn: int,
    *,
    formulation: str = FMS_F2_OVERTAKE_MA10_STALL,
) -> Dict[str, Any]:
    """Point-in-time diagnostic lookup at bar index `idx`."""
    res = scan_fast_ma_overtake_stall_for_side(ctx, sgn, formulation=formulation)
    st = int(res["state"][idx])
    return {
        "idx": int(idx),
        "sgn": int(sgn),
        "formulation": formulation,
        "state": st,
        "state_name": FMS_STATE_NAMES[st],
        "is_active": bool(res["is_active"][idx]),
        "is_overtake": bool(res["is_overtake"][idx]),
        "is_ma10_stall": bool(res["is_ma10_stall"][idx]),
        "is_accel_flip": bool(res["is_accel_flip"][idx]),
        "v3_atr": float(res["v3_atr"][idx]) if np.isfinite(res["v3_atr"][idx]) else None,
        "v5_atr": float(res["v5_atr"][idx]) if np.isfinite(res["v5_atr"][idx]) else None,
        "v10_atr": float(res["v10_atr"][idx]) if np.isfinite(res["v10_atr"][idx]) else None,
        "ma10_ratio": float(res["ma10_ratio"][idx]) if np.isfinite(res["ma10_ratio"][idx]) else None,
    }


REGIME_FN = scan_fast_ma_overtake_stall_for_side
