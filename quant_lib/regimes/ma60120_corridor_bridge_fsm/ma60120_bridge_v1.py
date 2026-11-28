r"""Atomic Lamp 4: `MA60-MA120` Fan Corridor Relay Bridge FSM (`T2.5`)
(`ma60120_bridge_v1`, D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80).

Purpose & Geometric Distinction from Narrow-Ribbon Floors:
  - Bridges the `~44`-bar center-of-mass lag chasm between `50/60` (`~27b` lag) and `120/168` (`~71b` lag)
    via `(60, 120)` (`~42b` center lag), catching medium-to-major trend phases (`LC 15m/60m`, `SN 3m`,
    `MO 3m`, `S-0506`, `S-0698`, `S-0405`, `S-0694`) `25~35` bars earlier than `120/168`.
  - **CRITICAL GEOMETRIC DESIGN**: Unlike `50/60` (`1.20x` ratio, $\kappa = 0.68$) and `120/168`
    (`1.40x` ratio, $\kappa = 2.01$) which hug tightly as slender rails, `(60, 120)` has a `2.00x`
    period ratio ($\kappa = 3.2568$, `4.8x` wider intrinsic lever arm) and naturally fans open into
    a wide relay corridor during strong trends. Therefore **NO upper gap width cap** is imposed;
    instead it enforces **dual forward slope + zero-braid (`cross_cnt <= 1`) + non-shrinking
    normalized lever-arm spread $\Delta_3 \widetilde{G}_{60,120} \ge -0.04$ + one-sided residency**.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-ma60120-corridor-bridge-fsm"

BR0_IDLE = 0
BR1_PINCH_TURN_BRIDGE = 1
BR2_FAN_CORRIDOR_CRUISE = 2
BR3_CORRIDOR_CUSHION_HOLD = 3
BR4_CORRIDOR_CONVERGE_FADE = 4

BRIDGE_60120_STATE_NAMES: Dict[int, str] = {
    BR0_IDLE: "BR0_IDLE",
    BR1_PINCH_TURN_BRIDGE: "BR1_PINCH_TURN_BRIDGE",
    BR2_FAN_CORRIDOR_CRUISE: "BR2_FAN_CORRIDOR_CRUISE",
    BR3_CORRIDOR_CUSHION_HOLD: "BR3_CORRIDOR_CUSHION_HOLD",
    BR4_CORRIDOR_CONVERGE_FADE: "BR4_CORRIDOR_CONVERGE_FADE",
}

BRIDGE_60120_FORMULATIONS: Tuple[str, ...] = (
    "F1_TurnAndFan_Bridge",
    "F2_ConfirmedFan_ZeroBraid",
    "F3_StrictDualSlope_Cruise",
)

KAPPA_60_120: float = (120.0 - 60.0) / (2.0 * ((60.0 * 120.0) ** 0.25))


@dataclass(frozen=True)
class Bridge60120Params:
    """Dimensionless causal parameters (`D-75`, ZERO narrow-gap upper cap!)."""

    braid_win: int = 30
    res_60_win: int = 16
    res_120_win: int = 24
    confirm_bars: int = 2


def _rolling_mean_bool(mask: np.ndarray, w: int) -> np.ndarray:
    n = len(mask)
    out = np.full(n, np.nan, dtype=np.float64)
    if 0 < w <= n:
        out[w - 1 :] = np.mean(sliding_window_view(mask.astype(np.float64), w), axis=1)
    return out


def precompute_ma60120_bridge_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    params: Bridge60120Params = Bridge60120Params(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute scale-invariant `MA60-MA120` fan corridor bridge states across 3 formulations."""
    o_arr = np.asarray(opens, dtype=np.float64)
    h_arr = np.asarray(highs, dtype=np.float64)
    l_arr = np.asarray(lows, dtype=np.float64)
    c_arr = np.asarray(closes, dtype=np.float64)
    n = len(c_arr)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=(60, 120))
    )
    k60 = ensure_period(pctx, 60)
    k120 = ensure_period(pctx, 120)

    c_rel = pctx["c_rel"]
    atr = pctx["atr"]
    m60 = k60["ma_rel"]
    m120 = k120["ma_rel"]
    u60_pos = k60["v_bar"]
    u120_pos = k120["v_bar"]

    valid = np.isfinite(m60) & np.isfinite(m120) & np.isfinite(u60_pos) & np.isfinite(u120_pos) & np.isfinite(atr) & (atr > 0.0)
    atr_safe = np.where(valid, atr, np.nan)

    g_iso_pos = ((m60 - m120) / atr_safe) / KAPPA_60_120
    da_pos = (u60_pos / math.sqrt(60.0)) - (u120_pos / math.sqrt(120.0))

    # Zero-braid cross count between MA60 and MA120 over rolling braid_win bars
    diff_pos = m60 - m120
    tol = 1e-7 * np.where(valid, atr, 1.0)
    sgn_d = np.where(diff_pos > tol, 1, np.where(diff_pos < -tol, -1, 0)).astype(np.int8)
    ff_s = np.zeros(n, dtype=np.int8)
    cur = 0
    for i in range(n):
        if valid[i] and sgn_d[i] != 0:
            cur = int(sgn_d[i])
        ff_s[i] = cur
    cross_edge = np.zeros(n, dtype=np.int32)
    if n > 1:
        cross_edge[1:] = np.where(valid[1:] & valid[:-1] & (ff_s[1:] != 0) & (ff_s[:-1] != 0) & (ff_s[1:] != ff_s[:-1]), 1, 0)
    cross_cnt = np.zeros(n, dtype=np.int32)
    bw = int(params.braid_win)
    if n >= bw:
        cross_cnt[bw - 1 :] = np.sum(sliding_window_view(cross_edge, bw), axis=1)

    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {fm: {} for fm in BRIDGE_60120_FORMULATIONS}

    for sgn in (1, -1):
        sf = float(sgn)
        g_iso = np.nan_to_num(sf * g_iso_pos, nan=-999.0)
        u60 = np.nan_to_num(sf * u60_pos, nan=-999.0)
        u120 = np.nan_to_num(sf * u120_pos, nan=-999.0)
        da = np.nan_to_num(sf * da_pos, nan=-999.0)

        dg3 = np.zeros(n, dtype=np.float64)
        if n > 3:
            dg3[3:] = np.nan_to_num((sf * g_iso_pos[3:]) - (sf * g_iso_pos[:-3]), nan=0.0)

        above_60 = valid & ((sf * (c_rel - m60)) > 0.0)
        above_120 = valid & ((sf * (c_rel - m120)) > 0.0)
        above_120_buf = valid & ((sf * (c_rel - m120)) >= -0.15 * atr)

        eta60 = np.nan_to_num(_rolling_mean_bool(above_60, int(params.res_60_win)), nan=0.0)
        eta120 = np.nan_to_num(_rolling_mean_bool(above_120, int(params.res_120_win)), nan=0.0)

        pinch_turn = (
            valid
            & (g_iso >= -0.35)
            & (g_iso <= 0.20)
            & (u60 >= 0.20)
            & (u120 >= -0.05)
            & (da > 0.008)
            & (eta60 >= 0.75)
            & (cross_cnt <= 1)
        )
        fan_cruise_f2 = (
            valid
            & (g_iso > 0.02)
            & (u60 >= 0.18)
            & (u120 >= 0.02)
            & ((dg3 >= -0.04) | (u60 >= 0.35))
            & (cross_cnt <= 1)
            & (eta120 >= 0.80)
        )
        fan_cruise_f3 = (
            valid
            & (g_iso > 0.08)
            & (u60 >= 0.22)
            & (u120 >= 0.12)
            & (dg3 >= -0.03)
            & (cross_cnt == 0)
            & (eta120 >= 0.85)
        )
        cushion_hold = (
            valid
            & (g_iso > 0.08)
            & (~above_60)
            & above_120_buf
            & (u60 >= -0.04)
            & (u120 >= 0.04)
            & (cross_cnt <= 1)
        )
        conv_fade = valid & (g_iso > 0.55) & (u60 <= 0.0) & (dg3 < -0.04)

        for fm in BRIDGE_60120_FORMULATIONS:
            state = np.zeros(n, dtype=np.int8)
            c_cnt = 0
            cur_st = BR0_IDLE
            conf_req = int(params.confirm_bars)

            for t in range(n):
                if not valid[t]:
                    cur_st = BR0_IDLE
                    c_cnt = 0
                    continue

                if conv_fade[t]:
                    cur_st = BR4_CORRIDOR_CONVERGE_FADE
                    c_cnt = 0
                elif fm == "F1_TurnAndFan_Bridge":
                    if fan_cruise_f2[t]:
                        cur_st = BR2_FAN_CORRIDOR_CRUISE
                    elif pinch_turn[t]:
                        cur_st = BR1_PINCH_TURN_BRIDGE
                    elif cur_st in (BR1_PINCH_TURN_BRIDGE, BR2_FAN_CORRIDOR_CRUISE, BR3_CORRIDOR_CUSHION_HOLD) and cushion_hold[t]:
                        cur_st = BR3_CORRIDOR_CUSHION_HOLD
                    else:
                        cur_st = BR0_IDLE
                elif fm == "F2_ConfirmedFan_ZeroBraid":
                    if fan_cruise_f2[t]:
                        c_cnt += 1
                        if c_cnt >= conf_req or cur_st in (BR1_PINCH_TURN_BRIDGE, BR2_FAN_CORRIDOR_CRUISE, BR3_CORRIDOR_CUSHION_HOLD):
                            cur_st = BR2_FAN_CORRIDOR_CRUISE
                    else:
                        c_cnt = 0
                        if pinch_turn[t]:
                            cur_st = BR1_PINCH_TURN_BRIDGE
                        elif cur_st in (BR2_FAN_CORRIDOR_CRUISE, BR3_CORRIDOR_CUSHION_HOLD) and cushion_hold[t]:
                            cur_st = BR3_CORRIDOR_CUSHION_HOLD
                        else:
                            cur_st = BR0_IDLE
                else:
                    # F3_StrictDualSlope_Cruise
                    if fan_cruise_f3[t]:
                        c_cnt += 1
                        if c_cnt >= conf_req or cur_st == BR2_FAN_CORRIDOR_CRUISE:
                            cur_st = BR2_FAN_CORRIDOR_CRUISE
                    else:
                        c_cnt = 0
                        cur_st = BR0_IDLE

                state[t] = cur_st

            is_cruise_or_hold = (state == BR2_FAN_CORRIDOR_CRUISE) | (state == BR3_CORRIDOR_CUSHION_HOLD)
            is_bridge_active = is_cruise_or_hold | (state == BR1_PINCH_TURN_BRIDGE)
            by_form[fm][sgn] = {
                "state": state,
                "g_iso": g_iso,
                "u60": u60,
                "u120": u120,
                "da_60_120": da,
                "is_bridge_active": is_bridge_active,
                "is_fan_cruise_or_hold": is_cruise_or_hold,
                "is_converge_fade": state == BR4_CORRIDOR_CONVERGE_FADE,
            }

    return {
        "version": VERSION,
        "n": n,
        "params": params,
        "prim_ctx": pctx,
        "by_form": by_form,
    }


def scan_ma60120_bridge_for_side(
    br_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_ConfirmedFan_ZeroBraid",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in BRIDGE_60120_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return br_ctx["by_form"][formulation][side]


def make_ma60120_bridge_regime_gate(
    *,
    mode: str = "bridge_active",
    formulation: str = "F2_ConfirmedFan_ZeroBraid",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        bctx = cache.get(key)
        if bctx is None:
            cache.clear()
            bctx = precompute_ma60120_bridge_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
            )
            cache[key] = bctx
        d = bctx["by_form"][formulation][side]
        if mode == "fan_cruise_only":
            return bool(d["is_fan_cruise_or_hold"][bar_index])
        return bool(d["is_bridge_active"][bar_index])

    return _gate


REGIME_FN = make_ma60120_bridge_regime_gate()
