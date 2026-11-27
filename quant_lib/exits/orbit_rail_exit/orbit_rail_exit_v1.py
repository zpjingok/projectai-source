r"""Decoupled `MA20-MA35` Orbit Rail-Break & Climax-Ratchet Dynamic Exit Simulator
(`orbit_rail_exit_v1`, D-68 / D-72 / D-75 / D-77 / D-78 / D-80).

Evaluates five pre-designed, strictly causal exit policies on identical entries & initial stops:
  1. `ORX0_StepBE_Base`: Exact `StepBE_No48` baseline (`0.0000R` identity with `scurve_tier_routed_exit/v1`).
  2. `ORX1_Wait3R_SD2_Ref`: Exact `Wait3R_No48 + SD2_StallDiv_Ratchet` frozen trend baseline.
  3. `ORX2_RailBreak_ClimaxBE`: `StepBE` early protection + lock `be_net` on `climax_stall_flag` (`>=1.5R`)
     + market-close at `Close[i]` upon `rail_break_pulse` (`MA20` inner-rail break & slope turn-over) when
     in net profit (`> 2t`), catching trend endings `15~40` bars earlier than `MA20 x MA35` death cross.
  4. `ORX3_Post15R_RailBreak_Ratchet`: Non-dumping ratchet version — on `rail_break_pulse` or `climax_stall_flag`
     once `best_fav >= 1.5R`, ratchets SL up to `max(be_net, min(L[i-1], L[i]) - 2*tick)` without prematurely
     dumping 1-bar V-shakeouts, and closes at `Close[i]` only if outer rail `MA35` breaks (`dc_35 < -0.20`).
  5. `ORX4_OuterMA35_Ride`: Wide `20-35` pocket rider — holds through `MA20` pocket pullbacks (`O3_POCKET_HOLD`)
     without tight `+1.4R` step-choke, locks `be_net` at `+2.0R` (or `+1.5R` `climax_stall_flag`), trails with
     `3.5 ATR_eff` after `+4.0R`, and closes when outer rail `MA35` breaks (`dc_35 < -0.20 & u_20 < u_35`).

Exact mathematical equations, variable definitions, and failure boundaries are documented in `FORMULA.md`.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    precompute_ma2035_orbit_v2_context,
    scan_ma2035_orbit_v2_for_side,
)

VERSION = "1.0.0-orbit-rail-exit"

ORBIT_EXIT_POLICIES: tuple[str, ...] = (
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX2_RailBreak_ClimaxBE",
    "ORX3_Post15R_RailBreak_Ratchet",
    "ORX4_OuterMA35_Ride",
)


def precompute_orbit_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    shared_orb_v2_ctx: Optional[Dict[str, Any]] = None,
    formulation: str = "F2_LinearParallel_Channel",
) -> Dict[str, Any]:
    """Precompute drift-free p0-shifted mirror-invariant exit contexts for both sides."""
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)

    if shared_orb_v2_ctx is None:
        orb_ctx = precompute_ma2035_orbit_v2_context(o_f, h_f, l_f, c_f, pair=(20, 35))
    else:
        orb_ctx = shared_orb_v2_ctx

    stre_by_side = {
        1: stre.precompute_tier_exit_context(o_f, h_f, l_f, c_f, 1),
        -1: stre.precompute_tier_exit_context(o_f, h_f, l_f, c_f, -1),
    }
    orb_by_side = {
        1: scan_ma2035_orbit_v2_for_side(orb_ctx, 1, formulation=formulation),
        -1: scan_ma2035_orbit_v2_for_side(orb_ctx, -1, formulation=formulation),
    }
    return {
        "version": VERSION,
        "formulation": formulation,
        "orb_ctx": orb_ctx,
        "stre_by_side": stre_by_side,
        "orb_by_side": orb_by_side,
    }


def simulate_orbit_rail_exit_causal(
    ox_ctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = "ORX0_StepBE_Base",
    scale_f: int = 5,
    scale_m: int = 10,
) -> Dict[str, Any]:
    """Strictly causal orbit-aware dynamic exit simulator matching `stre` return schema."""
    if policy not in ORBIT_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {ORBIT_EXIT_POLICIES}")
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")

    ectx = ox_ctx["stre_by_side"][side]
    if policy == "ORX0_StepBE_Base":
        return stre.simulate_tier_routed_exit_causal(
            ectx,
            j_entry,
            max_idx,
            side,
            sl_price,
            risk_denom,
            cost_info,
            times_c,
            base_exit_mode="StepBE_No48",
            policy="Base",
            scale_f=scale_f,
            scale_m=scale_m,
        )
    if policy == "ORX1_Wait3R_SD2_Ref":
        return stre.simulate_tier_routed_exit_causal(
            ectx,
            j_entry,
            max_idx,
            side,
            sl_price,
            risk_denom,
            cost_info,
            times_c,
            base_exit_mode="Wait3R_No48",
            policy="SD2_StallDiv_Ratchet",
            scale_f=max(10, int(scale_f)),
            scale_m=max(20, int(scale_m)),
        )

    orb_s = ox_ctx["orb_by_side"][side]
    orb_ctx = ox_ctx["orb_ctx"]
    sf = float(side)

    rb_pulse: np.ndarray = orb_s["rail_break_pulse"]
    dec_warn: np.ndarray = orb_s["is_decay_warn"]
    climax_flag: np.ndarray = orb_s["climax_stall_flag"]
    dc_s_arr: np.ndarray = orb_s["dc_s"]
    uf_pos: np.ndarray = orb_ctx["uf_pos"]
    us_pos: np.ndarray = orb_ctx["us_pos"]

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])

    use_stepbe = policy in ("ORX2_RailBreak_ClimaxBE", "ORX3_Post15R_RailBreak_Ratchet")

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    had_policy_armed = False

    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_arr[cur_i])
        hm = float(h_arr[cur_i])
        lm = float(l_arr[cur_i])
        cm = float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        # Baseline protective ratchets
        if use_stepbe:
            if best_fav >= 2.0 * r_denom:
                if be_net > sl_p:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

            if best_fav >= 3.0 * r_denom:
                cand_sl = (entry_p + best_fav) - 3.0 * at_cur
                if cand_sl > sl_p:
                    sl_p = cand_sl
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
        else:
            # ORX4_OuterMA35_Ride: wider pocket room
            if best_fav >= 2.0 * r_denom and be_net > sl_p:
                sl_p = be_net
                if be_i is None:
                    be_i = cur_i
            if best_fav >= 4.0 * r_denom:
                cand_sl = (entry_p + best_fav) - 3.5 * at_cur
                if cand_sl > sl_p:
                    sl_p = cand_sl
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        bars_held = cur_i - j_entry
        in_net_profit = (cm - entry_p) > pure_2t_price
        is_rb = bool(rb_pulse[cur_i]) or bool(dec_warn[cur_i])
        is_cx = bool(climax_flag[cur_i])
        dcs = float(dc_s_arr[cur_i]) if np.isfinite(dc_s_arr[cur_i]) else 0.0
        uf_c = sf * float(uf_pos[cur_i]) if np.isfinite(uf_pos[cur_i]) else 0.0
        us_c = sf * float(us_pos[cur_i]) if np.isfinite(us_pos[cur_i]) else 0.0

        # Climax-stall orthogonal BE / 2-bar ratchet (never market-dumps S-0758 runners!)
        if is_cx and best_fav >= 1.5 * r_denom:
            had_policy_armed = True
            if best_fav >= 3.0 * r_denom:
                prev_l = float(l_arr[cur_i - 1])
                cand_cx = max(be_net, min(prev_l, lm) - 2.0 * tick)
            else:
                cand_cx = be_net
            if cand_cx > sl_p and cand_cx < cm:
                sl_p = cand_cx
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if policy == "ORX2_RailBreak_ClimaxBE":
            if bars_held >= 2 and is_rb:
                had_policy_armed = True
                if in_net_profit:
                    final_p, final_i, reason = cm, cur_i, "orbit_rail_break_tp"
                    break
                if best_fav >= 1.0 * r_denom and be_net > sl_p and be_net < cm:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i

        elif policy == "ORX3_Post15R_RailBreak_Ratchet":
            if bars_held >= 3 and best_fav >= 1.5 * r_denom and is_rb:
                had_policy_armed = True
                if in_net_profit and dcs < -0.20:
                    final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                    break
                prev_l = float(l_arr[cur_i - 1])
                cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_r > sl_p and cand_r < cm:
                    sl_p = cand_r
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        elif policy == "ORX4_OuterMA35_Ride":
            if bars_held >= 4 and in_net_profit and (dcs < -0.20) and (uf_c < us_c):
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "outer_ma35_ride_tp"
                break

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = pure_2t_price / r_denom
    same_utc_day = (int(times_c[j_entry]) // 86400) == (int(times_c[final_i]) // 86400)
    c_d57_r = float(cost_info["d57_price"] if same_utc_day else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_policy_armed": bool(had_policy_armed),
    }


__all__ = [
    "ORBIT_EXIT_POLICIES",
    "VERSION",
    "precompute_orbit_exit_context",
    "simulate_orbit_rail_exit_causal",
]
