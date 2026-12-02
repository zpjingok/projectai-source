"""MA Deduction Catch-up & Rollover Stall State Machine (`ma_deduction_catchup_v1`).

Distilled from ZPJ's `TRG-0032 ~ TRG-0034` (`dangerous_ma_rollover_catchup_zone`):
  - `TRG-0032`: KQ.i@GFEX.lc 120m MA10 short (2026-11-24 14:00 ~ 11-30 10:00)
  - `TRG-0033`: KQ.i@DCE.jm s60m MA20 long  (2026-11-25 21:00 ~ 12-01 14:15)
  - `TRG-0034`: KQ.i@DCE.jm s120m MA10 long (2026-11-25 09:00 ~ 12-01 11:15)

Exact Mathematical Identity (Pure OHLC + Pure SMA, Zero Calendar Time `D-75`, Scale-Invariant):
  For any SMA period P (default P=10 or P=20), let half-window h = P // 2 and trade direction s in {+1, -1}:
    Delta_tot(t)   = s * (C[t] - C[t - P])           = P * s * (SMA_P[t] - SMA_P[t - 1])
    Delta_front(t) = s * (C[t] - C[t - h])           (recent half-window price propulsion)
    Delta_old(t)   = s * (C[t - h] - C[t - P])       (old half-window deduction echo)
    Exact Identity:  Delta_tot(t) == Delta_front(t) + Delta_old(t)
    Deduction Share: rho_ded(t) = Delta_old(t) / Delta_tot(t)  when Delta_tot(t) > 0.

Three Formulations:
  1. `F1_DeductionDom_Catchup`:
     MA is still moving in trade direction (Delta_tot > 0), yet >= 2/3 of its slope comes from
     the old half-window deduction (rho_ded >= 2/3) for >= 2 consecutive bars, OR front propulsion
     has already turned non-positive (Delta_front <= 0 while Delta_tot > 0, i.e., rho_ded >= 1).
  2. `F2_ShockStall_Catchup_FSM` (4-state causal FSM: S0_IDLE -> S1_SHOCK -> S2_CATCHUP -> S3_CLIFF):
     - S1_SHOCK: price launches away from SMA_P (`s*(C - SMA_P) >= 1.5*ATR14` and `Delta_front > Delta_old`).
     - S2_CATCHUP: after S1, price stalls while MA keeps chasing via deduction (`Delta_tot > 0`,
       `rho_ded >= 2/3`, and distance to MA has narrowed below the S1/S2 peak distance).
     - S3_CLIFF: from S2, deduction exhausts (`Delta_front <= 0` or MA slope drops <= 50% of its
       S2 peak slope). Stays in S3 until price breaks cleanly beyond the S1..S2 platform extreme
       with fresh front propulsion (`Delta_front > Delta_old` and `s*C > platform_extreme`),
       or expires after P bars.
     - Active danger zone = `(state == S2_CATCHUP) | (state == S3_CLIFF)`.
  3. `F3_PureHollowSlope_FrontNeg` (Zero-magic pure ordinal relation):
     MA is still sloping in trade direction (`Delta_tot > 0`), while recent half-window price
     has already stalled or reversed (`Delta_front <= 0`, i.e. 100%+ deduction-driven hollow slope).

Plain-Language Summary:
  Recognizes the "deduction catch-up trap" where price makes a sharp impulse and then goes flat,
  causing an SMA to keep climbing steeply purely because old pre-impulse prices are rolling off
  the back of the window — until the old prices finish rolling off and the MA slope abruptly collapses.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "ma_deduction_catchup_v1"

F1_DEDUCTION_DOM = "F1_DeductionDom_Catchup"
F2_SHOCK_STALL_FSM = "F2_ShockStall_Catchup_FSM"
F3_HOLLOW_SLOPE = "F3_PureHollowSlope_FrontNeg"

ALL_FORMULATIONS = (F1_DEDUCTION_DOM, F2_SHOCK_STALL_FSM, F3_HOLLOW_SLOPE)

# FSM state codes for F2
S0_IDLE = 0
S1_SHOCK = 1
S2_CATCHUP = 2
S3_CLIFF = 3


def precompute_ma_deduction_catchup_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    periods: Sequence[int] = (10, 20),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute drift-free `ma_primitives` context for `ma_deduction_catchup_v1`."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o, h, l, c, periods=tuple(sorted(set(periods))))
    )
    for p in periods:
        ensure_period(pctx, int(p))
    return {
        "version": VERSION,
        "pctx": pctx,
        "periods": tuple(sorted(set(int(p) for p in periods))),
    }


def scan_ma_deduction_catchup_for_side(
    ctx: Dict[str, Any],
    side: int,
    *,
    period: int = 10,
    formulation: str = F2_SHOCK_STALL_FSM,
) -> Dict[str, Any]:
    """Strictly causal scan for deduction catch-up & rollover stall on SMA(`period`)."""
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")
    if formulation not in ALL_FORMULATIONS:
        raise ValueError(f"Unsupported formulation={formulation!r}")

    p = int(period)
    half = max(2, p // 2)
    pctx = ctx["pctx"]
    k_p = ensure_period(pctx, p)
    n = int(pctx["n"])
    s = float(side)

    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]
    ma_rel: np.ndarray = k_p["ma_rel"]

    sc = s * c_rel
    sma = s * ma_rel

    delta_tot = np.zeros(n, dtype=np.float64)
    delta_front = np.zeros(n, dtype=np.float64)
    delta_old = np.zeros(n, dtype=np.float64)
    rho_ded = np.zeros(n, dtype=np.float64)
    dist_atr = np.zeros(n, dtype=np.float64)
    v_p = np.zeros(n, dtype=np.float64)

    if n > p:
        delta_tot[p:] = sc[p:] - sc[:-p]
        delta_front[half:] = sc[half:] - sc[:-half]
        delta_old[p:] = sc[p - half : n - half] - sc[:-p]
        v_p[p:] = delta_tot[p:] / float(p)

    valid_atr = np.isfinite(atr) & (atr > 1e-12) & np.isfinite(sma)
    eps = np.where(valid_atr, 1e-9 * atr, 1e-9)
    dist_atr = np.where(valid_atr, (sc - sma) / np.where(valid_atr, atr, 1.0), 0.0)
    pos_tot = delta_tot > eps
    rho_ded = np.where(pos_tot, delta_old / np.where(pos_tot, delta_tot, 1.0), 0.0)

    # F3: Pure hollow slope (MA moving in trade dir, recent half-window flat/reversed)
    f3_mask = pos_tot & (delta_front <= eps)
    f3_mask[:p] = False

    # F1: Deduction-dominant catchup (>=2/3 old share for >=2 bars, or hollow slope)
    raw_dom = pos_tot & (rho_ded >= (2.0 / 3.0))
    f1_mask = np.zeros(n, dtype=bool)
    if n > p + 1:
        f1_mask[p + 1 :] = (raw_dom[p + 1 :] & raw_dom[p:-1]) | f3_mask[p + 1 :]

    # F2: 4-state causal FSM (S0_IDLE -> S1_SHOCK -> S2_CATCHUP -> S3_CLIFF)
    states = np.zeros(n, dtype=np.int8)
    st = S0_IDLE
    peak_dist = 0.0
    peak_vp = 0.0
    plat_ext = -np.inf
    cliff_age = 0
    s1_age = 0

    for i in range(p, n):
        if not valid_atr[i]:
            st = S0_IDLE
            states[i] = S0_IDLE
            continue
        dt_i = float(delta_tot[i])
        df_i = float(delta_front[i])
        do_i = float(delta_old[i])
        rho_i = float(rho_ded[i])
        d_i = float(dist_atr[i])
        vp_i = float(v_p[i])
        sc_i = float(sc[i])
        ep_i = float(eps[i])

        fresh_prop = (dt_i > ep_i) and (df_i > do_i) and (df_i > ep_i)

        if st == S0_IDLE:
            if (d_i >= 1.5) and fresh_prop:
                st = S1_SHOCK
                peak_dist = d_i
                peak_vp = vp_i
                plat_ext = sc_i
                s1_age = 0
        elif st == S1_SHOCK:
            s1_age += 1
            if d_i > peak_dist:
                peak_dist = d_i
            if vp_i > peak_vp:
                peak_vp = vp_i
            if sc_i > plat_ext:
                plat_ext = sc_i

            if (dt_i > ep_i) and (rho_i >= (2.0 / 3.0)) and (d_i < peak_dist - 1e-9):
                st = S2_CATCHUP
                peak_vp = max(peak_vp, vp_i)
            elif dt_i <= ep_i or s1_age > p:
                st = S0_IDLE
        elif st == S2_CATCHUP:
            if vp_i > peak_vp:
                peak_vp = vp_i
            if sc_i > plat_ext:
                plat_ext = sc_i

            # Breakout refresh: price breaks above platform with fresh propulsion -> back to S1
            if fresh_prop and (d_i >= 1.5) and (rho_i < 0.5):
                st = S1_SHOCK
                peak_dist = d_i
                peak_vp = vp_i
                s1_age = 0
            # Cliff collapse: front turned negative or MA slope collapsed <= 50% of peak
            elif (dt_i <= ep_i) or (df_i <= ep_i) or (vp_i <= 0.50 * peak_vp):
                st = S3_CLIFF
                cliff_age = 1
        elif st == S3_CLIFF:
            cliff_age += 1
            # Exit danger zone if price launches cleanly above platform with fresh propulsion,
            # or after P bars of digestion
            if (fresh_prop and sc_i > plat_ext) or (cliff_age > p):
                st = S1_SHOCK if (d_i >= 1.5 and fresh_prop) else S0_IDLE
                if st == S1_SHOCK:
                    peak_dist = d_i
                    peak_vp = vp_i
                    plat_ext = sc_i
                    s1_age = 0

        states[i] = st

    f2_mask = (states == S2_CATCHUP) | (states == S3_CLIFF)

    if formulation == F1_DEDUCTION_DOM:
        is_danger = f1_mask
    elif formulation == F2_SHOCK_STALL_FSM:
        is_danger = f2_mask
    else:
        is_danger = f3_mask

    return {
        "is_danger": is_danger,
        "f1_deduction_dom": f1_mask,
        "f2_fsm_danger": f2_mask,
        "f2_state": states,
        "f3_hollow_slope": f3_mask,
        "rho_ded": rho_ded,
        "dist_atr": dist_atr,
    }


__all__ = [
    "VERSION",
    "F1_DEDUCTION_DOM",
    "F2_SHOCK_STALL_FSM",
    "F3_HOLLOW_SLOPE",
    "ALL_FORMULATIONS",
    "S0_IDLE",
    "S1_SHOCK",
    "S2_CATCHUP",
    "S3_CLIFF",
    "precompute_ma_deduction_catchup_context",
    "scan_ma_deduction_catchup_for_side",
]
