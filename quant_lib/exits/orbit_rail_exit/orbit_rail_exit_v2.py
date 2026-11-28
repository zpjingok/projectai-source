r"""Decoupled Orbit-Upgrade Hold & Evolved MA Puff-Shrinkage Baton Exit Simulator
(`orbit_rail_exit_v2`, D-68 / D-72 / D-75 / D-77 / D-78 / D-80).

Evolves `orbit_rail_exit_v1` by fusing two orthogonal, scale-invariant mechanisms
while keeping `orbit_rail_exit_v1.py` (`46bd8a8ca167`) and `ma_puff_shrink_fsm/v1.py`
(`94bc5cd59cef`, from conversation `b47ba8a7-5f29-4985-8340-17f793516151`) 100% frozen:

  1. **Same-TF Orbit-Upgrade Chandelier Exemption (`ORX5_OrbitUpgrade_Hold`)**:
     - Once open excursion `M_i >= 2.0 * R_0`, locks net breakeven `BE_net`.
     - When `is_any_orbit_trend[i]` (`MA20-MA35` active orbit `O1/O2/O3` in `T1/T2/T3`)
       is True, **suspends fixed `3.0~3.5 ATR` price chandeliers** (which prematurely shook out
       `SHFE.sn2612P350000 1m` at `+10.61R` before its `+50R+` orbit run) and trails structurally
       behind outer rail `MA35 - 0.35 * ATR_eff` (once `>= BE_net`), closing only on genuine
       outer-rail `MA35` breakdown (`dc_35 < -0.20 & u_20 < u_35`) or `rail_break_pulse` ratchet.
     - When NOT in an active `20-35` orbit, retains standard `3.5 * ATR_eff` chandelier after `+4.0R`.

  2. **Same-TF Scale-Promoted Puff-Shrinkage & Live New-High Divergence (`ORX6 / ORX7 / ORX8`)**:
     - Directly consumes `ma_puff_shrink_fsm/v1` on `(5, 10)` and `(10, 20)` without cross-TF coupling:
       * Before `(10, 20)` completes `>= 2` breathing puffs (`n_confirmed(10,20) < 2`), monitors
         inner pair `(5, 10)` (`PS3_DEEP_SHRINK / PS4_MULTI_SHRINK`), gated by outer non-acceleration
         (`dg10_2 <= 0.02 & dg20_2 <= 0.02`) so Wave-1->Wave-2 handoffs are never cut early.
       * Once `(10, 20)` matures (`n_confirmed(10,20) >= 2`), automatically promotes the baton on the
         SAME timeframe to `(10, 20)` (`PS3/PS4`, isomorphic to `3x` higher-TF `(5, 10)` with `r=0.747`
         and zero higher-TF bar-close lag) or `(5, 10)` `PS4_MULTI_SHRINK / PB4_STALL_NO_NEW_HIGH`
         concordant with `(10, 20)` contraction.
     - `ORX7_OrbitHold_EvolvedPuff_LiveDiv` additionally resolves `ma_puff_shrink_fsm/v1`'s `phase==1`
       live-wave lag by detecting post-entry **Peak -> Pinch (`<= 0.45 * pk`) -> New-High Weak Spread
       (`<= 0.55 * pk`) & Slope (`<= 0.65 * u_pk`)** while outer `20-35` stops widening (`dg20_2 <= 0.02`).
     - `ORX8_StepBE_EvolvedPuff_NoExemp` keeps `StepBE`'s `3.0 ATR` chandelier WITH `EvolvedPuff`
       (no chandelier exemption) as the orthogonal factorial control.

Complete mathematical equations, variable definitions, and failure boundaries are in `FORMULA.md`.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v1 as ore_v1
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    intrinsic_lever_arm,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
    scan_ma2035_orbit_v2_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    PB4_STALL_NO_NEW_HIGH,
    PS3_DEEP_SHRINK,
    PS4_MULTI_SHRINK,
    precompute_ma_puff_shrink_context,
    scan_ma_puff_shrink_for_side,
)

VERSION = "2.0.0-orbit-puff-upgrade-exit"

ORBIT_EXIT_V2_POLICIES: tuple[str, ...] = (
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX3_Post15R_RailBreak_Ratchet",
    "ORX4_OuterMA35_Ride",
    "ORX5_OrbitUpgrade_Hold",
    "ORX6_OrbitHold_PuffV1_Baton",
    "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
    "ORX8_StepBE_EvolvedPuff_NoExemp",
)

_V1_DELEGATE_POLICIES = frozenset((
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX3_Post15R_RailBreak_Ratchet",
    "ORX4_OuterMA35_Ride",
))


def _build_side_puff_kinematics(
    pctx: Dict[str, Any],
    sctx: Dict[str, Any],
    side: int,
    formulation: str,
) -> Dict[str, Any]:
    """Precompute strictly causal, mirror-symmetric per-side puff & kinematic arrays."""
    sf = float(side)
    n = int(pctx["n"])

    stk = scan_four_layer_stack_v2_for_side(sctx, side, formulation=formulation)
    orb = scan_ma2035_orbit_v2_for_side(sctx["orb2035_ctx"], side, formulation=formulation)
    ps5 = scan_ma_puff_shrink_for_side(pctx, side, pair=(5, 10))
    ps10 = scan_ma_puff_shrink_for_side(pctx, side, pair=(10, 20))

    k5 = ensure_period(pctx, 5)
    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)

    atr: np.ndarray = pctx["atr"]
    m5 = sf * k5["ma_rel"]
    m10 = sf * k10["ma_rel"]
    m20 = sf * k20["ma_rel"]
    m35 = sf * k35["ma_rel"]

    u5 = sf * k5["v"]
    u10 = sf * k10["v"]
    u20 = sf * k20["v"]
    u35 = sf * k35["v"]

    denom5 = np.maximum(atr * intrinsic_lever_arm(5, 10), 1e-12)
    denom10 = np.maximum(atr * intrinsic_lever_arm(10, 20), 1e-12)
    denom20 = np.maximum(atr * intrinsic_lever_arm(20, 35), 1e-12)

    valid_a = np.isfinite(atr) & (atr > 1e-12)
    g5_iso = np.where(valid_a & np.isfinite(m5) & np.isfinite(m10), (m5 - m10) / denom5, 0.0)
    g10_iso = np.where(valid_a & np.isfinite(m10) & np.isfinite(m20), (m10 - m20) / denom10, 0.0)
    g20_iso = np.where(valid_a & np.isfinite(m20) & np.isfinite(m35), (m20 - m35) / denom20, 0.0)

    dg10_2 = np.zeros(n, dtype=np.float64)
    dg20_2 = np.zeros(n, dtype=np.float64)
    if n > 2:
        dg10_2[2:] = g10_iso[2:] - g10_iso[:-2]
        dg20_2[2:] = g20_iso[2:] - g20_iso[:-2]

    has_p10 = ps10["n_confirmed"] >= 2
    p5_deep = (ps5["state_a"] == PS3_DEEP_SHRINK) | (ps5["state_a"] == PS4_MULTI_SHRINK)
    p10_deep = (ps10["state_a"] == PS3_DEEP_SHRINK) | (ps10["state_a"] == PS4_MULTI_SHRINK)

    # Pre-baton `(5,10)` exhaustion requires `(10,20)` non-accelerating (`dg10_2 <= 0.02`)
    p5_exh = p5_deep & (dg10_2 <= 0.02)
    pk10_safe = np.where(np.isfinite(ps10["pk_last"]), np.maximum(ps10["pk_last"], 1e-9), 1e9)
    p10_exh = (
        p10_deep
        | ((ps5["state_a"] == PS4_MULTI_SHRINK) & ((ps10["phase"] == 2) | (dg10_2 <= 0.0)))
        | (
            (ps5["state_b"] == PB4_STALL_NO_NEW_HIGH)
            & (ps10["phase"] == 2)
            & (ps10["gap"] <= 0.45 * pk10_safe)
        )
    )
    sig_puff_baton = np.where(has_p10, p10_exh, p5_exh)

    # Climax-stall coupled with puff contraction (`S-0758` 23:45 protection without early liftoff choke)
    cx_puff = orb["climax_stall_flag"] & (ps5["phase"] == 2) & (ps10["state_a"] >= 2)

    return {
        "orb_act": stk["is_any_orbit_trend"],
        "rb_pulse": orb["rail_break_pulse"] | orb["is_decay_warn"],
        "cx_puff": cx_puff,
        "dc35": orb["dc_s"],
        "m10": m10,
        "m20": m20,
        "m35": m35,
        "u5": u5,
        "u10": u10,
        "u20": u20,
        "u35": u35,
        "g5_iso": g5_iso,
        "g10_iso": g10_iso,
        "dg10_2": dg10_2,
        "dg20_2": dg20_2,
        "has_p10": has_p10,
        "sig_puff_baton": sig_puff_baton,
    }


def precompute_orbit_exit_v2_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    shared_stack_v2_ctx: Optional[Dict[str, Any]] = None,
    formulation: str = "F2_LinearParallel_Channel",
) -> Dict[str, Any]:
    """Precompute drift-free, `p0 = c[0]` origin-shifted exit v2 context for both sides."""
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)

    sctx = (
        precompute_four_layer_stack_v2_context(o_f, h_f, l_f, c_f)
        if shared_stack_v2_ctx is None
        else shared_stack_v2_ctx
    )
    v1_ctx = ore_v1.precompute_orbit_exit_context(
        o_f, h_f, l_f, c_f, shared_orb_v2_ctx=sctx["orb2035_ctx"], formulation=formulation
    )
    pctx = precompute_ma_puff_shrink_context(o_f, h_f, l_f, c_f, periods=(5, 10, 20, 35))

    v2_by_side = {
        1: _build_side_puff_kinematics(pctx, sctx, 1, formulation),
        -1: _build_side_puff_kinematics(pctx, sctx, -1, formulation),
    }
    return {
        "version": VERSION,
        "formulation": formulation,
        "v1_ctx": v1_ctx,
        "v2_by_side": v2_by_side,
    }


def simulate_orbit_rail_exit_v2_causal(
    ox2_ctx: Dict[str, Any],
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
    """Strictly causal orbit-upgrade & puff-shrinkage dynamic exit simulator."""
    if policy not in ORBIT_EXIT_V2_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {ORBIT_EXIT_V2_POLICIES}")
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")

    v1_ctx = ox2_ctx["v1_ctx"]
    if policy in _V1_DELEGATE_POLICIES:
        return ore_v1.simulate_orbit_rail_exit_causal(
            v1_ctx,
            j_entry,
            max_idx,
            side,
            sl_price,
            risk_denom,
            cost_info,
            times_c,
            policy=policy,
            scale_f=scale_f,
            scale_m=scale_m,
        )

    ectx = v1_ctx["stre_by_side"][side]
    s2 = ox2_ctx["v2_by_side"][side]

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    orb_act: np.ndarray = s2["orb_act"]
    rb_pulse: np.ndarray = s2["rb_pulse"]
    cx_puff: np.ndarray = s2["cx_puff"]
    dc35_arr: np.ndarray = s2["dc35"]
    m10_arr: np.ndarray = s2["m10"]
    m20_arr: np.ndarray = s2["m20"]
    m35_arr: np.ndarray = s2["m35"]
    u5_arr: np.ndarray = s2["u5"]
    u10_arr: np.ndarray = s2["u10"]
    u20_arr: np.ndarray = s2["u20"]
    u35_arr: np.ndarray = s2["u35"]
    g5_arr: np.ndarray = s2["g5_iso"]
    g10_arr: np.ndarray = s2["g10_iso"]
    dg10_arr: np.ndarray = s2["dg10_2"]
    dg20_arr: np.ndarray = s2["dg20_2"]
    has_p10_arr: np.ndarray = s2["has_p10"]
    puff_baton_arr: np.ndarray = s2["sig_puff_baton"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else tick
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])

    exempt_chandelier = policy in (
        "ORX5_OrbitUpgrade_Hold",
        "ORX6_OrbitHold_PuffV1_Baton",
        "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
    )
    use_puff = policy in (
        "ORX6_OrbitHold_PuffV1_Baton",
        "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
        "ORX8_StepBE_EvolvedPuff_NoExemp",
    )
    use_live_div = policy in (
        "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
        "ORX8_StepBE_EvolvedPuff_NoExemp",
    )

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    had_policy_armed = False

    # Trade-local post-entry Peak -> Pinch -> NewHigh Divergence state
    pk5_g = 0.0
    pk5_u = 0.0
    pk5_h = entry_p
    min5_g = 1e18
    pinched5 = False

    pk10_g = 0.0
    pk10_u = 0.0
    pk10_h = entry_p
    min10_g = 1e18
    pinched10 = False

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

        # Update trade-local post-entry wave trackers when live_div is enabled
        live_div5 = False
        live_div10 = False
        if use_live_div:
            g5i = float(g5_arr[cur_i]) if np.isfinite(g5_arr[cur_i]) else 0.0
            u5i = float(u5_arr[cur_i]) if np.isfinite(u5_arr[cur_i]) else 0.0
            if not pinched5:
                if g5i >= pk5_g:
                    pk5_g = g5i
                    pk5_u = max(pk5_u, u5i)
                    pk5_h = max(pk5_h, hm)
                    min5_g = g5i
                else:
                    if hm > pk5_h:
                        pk5_h = hm
                    if g5i < min5_g:
                        min5_g = g5i
                    if pk5_g >= 1.10 and min5_g <= 0.45 * pk5_g and (pk5_g - min5_g) >= 0.45:
                        pinched5 = True
            else:
                if g5i < min5_g:
                    min5_g = g5i
                if g5i >= 0.85 * pk5_g:
                    pk5_g = g5i
                    pk5_u = max(pk5_u, u5i)
                    pk5_h = max(pk5_h, hm)
                    min5_g = g5i
                    pinched5 = False

            g10i = float(g10_arr[cur_i]) if np.isfinite(g10_arr[cur_i]) else 0.0
            u10i = float(u10_arr[cur_i]) if np.isfinite(u10_arr[cur_i]) else 0.0
            if not pinched10:
                if g10i >= pk10_g:
                    pk10_g = g10i
                    pk10_u = max(pk10_u, u10i)
                    pk10_h = max(pk10_h, hm)
                    min10_g = g10i
                else:
                    if hm > pk10_h:
                        pk10_h = hm
                    if g10i < min10_g:
                        min10_g = g10i
                    if pk10_g >= 1.05 and min10_g <= 0.45 * pk10_g and (pk10_g - min10_g) >= 0.45:
                        pinched10 = True
            else:
                if g10i < min10_g:
                    min10_g = g10i
                if g10i >= 0.85 * pk10_g:
                    pk10_g = g10i
                    pk10_u = max(pk10_u, u10i)
                    pk10_h = max(pk10_h, hm)
                    min10_g = g10i
                    pinched10 = False

            dg10_i = float(dg10_arr[cur_i])
            dg20_i = float(dg20_arr[cur_i])
            live_div5 = (
                pinched5
                and (hm >= pk5_h - 0.10 * at_cur)
                and (g5i <= 0.55 * pk5_g)
                and (u5i <= 0.60 * max(pk5_u, 0.15))
                and (dg10_i <= 0.02)
                and (dg20_i <= 0.02)
            )
            live_div10 = (
                pinched10
                and (hm >= pk10_h - 0.10 * at_cur)
                and (g10i <= 0.55 * pk10_g)
                and (u10i <= 0.65 * max(pk10_u, 0.15))
                and (dg20_i <= 0.02)
            )

        # 1. Protective breakeven & MA20-capped orbit chandelier (never shakes out above MA20!)
        if exempt_chandelier:
            if best_fav >= 2.0 * r_denom and be_net > sl_p:
                sl_p = be_net
                if be_i is None:
                    be_i = cur_i

            in_orb = bool(orb_act[cur_i])
            if best_fav >= 4.0 * r_denom and (not in_orb):
                cand_ch = (entry_p + best_fav) - 3.5 * at_cur
                if cand_ch > sl_p and cand_ch < cm:
                    sl_p = cand_ch
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
            elif best_fav >= 3.0 * r_denom and in_orb:
                m20_i = float(m20_arr[cur_i])
                m35_i = float(m35_arr[cur_i])
                cand_raw_ch = (entry_p + best_fav) - 3.5 * at_cur
                # Cap chandelier at inner rail `MA20 - 0.25*ATR` so normal pullbacks above MA20
                # (like SN_P_1m 22:48, MO_1m 13:15, S-0754) are never stopped out early, while
                # extreme parabolic extensions (like S-0758 dc35=5.27 ATR) still lock behind MA20!
                cand_orb = min(cand_raw_ch, m20_i - 0.25 * at_cur) if np.isfinite(m20_i) else cand_raw_ch
                if np.isfinite(m35_i):
                    cand_orb = max(cand_orb, m35_i - 0.35 * at_cur)
                if cand_orb >= be_net and cand_orb > sl_p and cand_orb < cm:
                    had_policy_armed = True
                    sl_p = cand_orb
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
        else:
            # ORX8_StepBE_EvolvedPuff_NoExemp: standard StepBE baseline ratchets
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
                if cand_sl > sl_p and cand_sl < cm:
                    sl_p = cand_sl
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        bars_held = cur_i - j_entry
        in_net_profit = (cm - entry_p) > pure_2t_price
        dcs = float(dc35_arr[cur_i]) if np.isfinite(dc35_arr[cur_i]) else 0.0
        u20_c = float(u20_arr[cur_i]) if np.isfinite(u20_arr[cur_i]) else 0.0
        u35_c = float(u35_arr[cur_i]) if np.isfinite(u35_arr[cur_i]) else 0.0

        # 2. Structural outer-rail MA35 break & RailBreak 2-bar ratchet
        if bars_held >= 3 and best_fav >= 1.5 * r_denom and bool(rb_pulse[cur_i]):
            had_policy_armed = True
            if in_net_profit and dcs < -0.20:
                final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                break
            prev_l = float(l_arr[cur_i - 1])
            cand_rb = max(be_net, min(prev_l, lm) - 2.0 * tick)
            if cand_rb > sl_p and cand_rb < cm:
                sl_p = cand_rb
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i
        elif bars_held >= 4 and in_net_profit and dcs < -0.20 and u20_c < u35_c:
            had_policy_armed = True
            final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
            break

        # 3. Climax-stall + puff contraction 2-bar ratchet (protects S-0758 without choking liftoffs)
        if exempt_chandelier and best_fav >= 3.0 * r_denom and bool(cx_puff[cur_i]):
            had_policy_armed = True
            prev_l = float(l_arr[cur_i - 1])
            cand_cx = max(be_net, min(prev_l, lm) - 2.0 * tick)
            if cand_cx > sl_p and cand_cx < cm:
                sl_p = cand_cx
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        # 4. Same-TF Puff-Shrinkage Baton & Live New-High Divergence Non-Dumping Ratchet
        if use_puff and bars_held >= 5 and best_fav >= 2.0 * r_denom and in_net_profit:
            puff_hit = bool(puff_baton_arr[cur_i])
            if use_live_div:
                has_p10_i = bool(has_p10_arr[cur_i])
                exh_now = puff_hit or (live_div10 if has_p10_i else live_div5)
            else:
                exh_now = puff_hit

            if exh_now:
                had_policy_armed = True
                prev_l = float(l_arr[cur_i - 1])
                ref_l = lm if (cm < om and (live_div5 or live_div10)) else min(prev_l, lm)
                cand_ex = max(be_net, ref_l - 2.0 * tick)
                if cand_ex > sl_p and cand_ex < cm:
                    sl_p = cand_ex
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

    gross_r = (final_p - entry_p) / r_denom
    mfe_r = best_fav / r_denom

    d_e = int(times_c[j_entry]) // 86400
    d_x = int(times_c[final_i]) // 86400
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(mfe_r),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_policy_armed": bool(had_policy_armed),
    }


EXIT_FN_V2 = simulate_orbit_rail_exit_v2_causal

__all__ = [
    "VERSION",
    "ORBIT_EXIT_V2_POLICIES",
    "precompute_orbit_exit_v2_context",
    "simulate_orbit_rail_exit_v2_causal",
    "EXIT_FN_V2",
]
