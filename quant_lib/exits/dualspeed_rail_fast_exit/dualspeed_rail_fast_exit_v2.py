r"""Decoupled 1-Lot Dual-Speed Exit v2: Left-Side `fast_ma_overtake_stall_v1` (FMS) Active Harvest
vs Grand-Rail Fat-Tail Protection vs Right-Side `MA3xMA5` Control
(`dualspeed_rail_fast_exit_v2.py` · `D-68 / D-72 / D-75 / D-78 / D-80`).

Frozen `v1` Compatibility:
  `dualspeed_rail_fast_exit_v1.py` (`5e766d9c7ecb`) is NEVER modified. The three `v1` benchmarks
  (`X0_StepBE_Base`, `X1_ORX6_OrbitPuff`, `DS1_DualSpeed_RunnerHold_BurstHarvest`) delegate directly
  to `v1` for bit-exact `0.0000R` parity with `Run 263`.

Four New Decoupled 1-Lot Policies (`DUALSPEED_V2_EXIT_POLICIES`):
  4. `FMS_H1_ShortWR_ActiveTP_085R` (Short-Horizon High-WR Left-Side Harvest):
     - Targets ZPJ's short-swing high-WR hypothesis ("after S-curve, take the high-WR short wave
       instead of chasing late fat tails"): once `best_fav >= 0.85R` and close is in meaningful net
       profit (`cm - entry_p >= max(0.35R, pure_2t + 2t)`), if `FMS_F2_Overtake_MA10Stall` fires
       (`MA5` overtakes braking `MA3` + `MA10` loses >=22% of 5-bar peak speed), exits at close
       (`fms_shortwr_active_tp`). Also steps `-0.35R` at `+0.70R` and `BE_net` at `+1.00R`.
  5. `FMS_H2_Sub2R_ActiveTP_GrandSafe` (Stratified Grand-Rail Protected + Sub-2R Stall Harvest):
     - Hard multi-rail trends (`ever_hard_rail`: `pro_macro_120_168_300 | (pro_50_60 & orb_act)`)
       and trades that have already broken past `best_fav >= 2.00R` are 100% EXEMPT from left-side
       FMS market take-profit, preserving full `DS1` fat-tail riding (e.g. `SHFE.sn 10m +14.95R`).
     - Non-hard-rail trades (including early `SAC`-only starts stalled in `[0.85R, 2.00R)`, such as
       `TRG-0024` `CZCE.SH 5m 09:50` peaking at `+1.27R/+1.56R`) harvest at close in net profit
       (`>= max(0.35R, pure_2t + 2t)`) when `FMS_F2_Overtake_MA10Stall` fires (`fms_sub2r_active_tp`).
  6. `FMS_H3_RatchetOnly_NoMarketDump` (Pure 2-Bar Tightening Ablation, Zero Market Dump):
     - Same trigger domain as `FMS_H2` (`~ever_hard_rail & 0.85R <= best_fav < 2.00R & FMS_F2`),
       but never dumps at market close; instead tightens stop to `max(be_net, min(L_t, L_{t-1}) - 1t)`.
  7. `M3X5_Clean_Ctrl` (Right-Side Lagging Cross Control):
     - Exits at close once `MA3 < MA5` AND `Close < MA5` (exact mirror for short), isolating where
       right-side `MA3xMA5` works (`30m`) vs fails (`3m/5m/10m`).

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `exits/` module: ZERO `entries/` imports, ZERO `pandas`, ZERO `datetime`/calendar filters.
  - Bit-exact affine mirror symmetry (`P' = K - P`, `side -> -side`), scale invariance, causality.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v1 import (
    DS1_DUALSPEED_BALANCED,
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    precompute_dualspeed_exit_context,
    simulate_dualspeed_exit_causal,
)
from quant_lib.regimes.fast_ma_overtake_stall_fsm.fast_ma_overtake_stall_v1 import (
    FMS_F1_OVERTAKE_ONLY,
    FMS_F2_OVERTAKE_MA10_STALL,
    FMS_F3_ACCELFLIP_MA10_STALL,
    precompute_fast_ma_overtake_stall_context,
    scan_fast_ma_overtake_stall_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "2.0.0-dualspeed-fms-overtake-stall-exit"

FMS_H1_SHORTWR_ACTIVETP_085R = "FMS_H1_ShortWR_ActiveTP_085R"
FMS_H2_SUB2R_ACTIVETP_GRANDSAFE = "FMS_H2_Sub2R_ActiveTP_GrandSafe"
FMS_H3_RATCHETONLY_NOMARKETDUMP = "FMS_H3_RatchetOnly_NoMarketDump"
M3X5_CLEAN_CTRL = "M3X5_Clean_Ctrl"

DUALSPEED_V2_EXIT_POLICIES: Tuple[str, ...] = (
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    DS1_DUALSPEED_BALANCED,
    FMS_H1_SHORTWR_ACTIVETP_085R,
    FMS_H2_SUB2R_ACTIVETP_GRANDSAFE,
    FMS_H3_RATCHETONLY_NOMARKETDUMP,
    M3X5_CLEAN_CTRL,
)


def precompute_dualspeed_exit_v2_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_v2_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_v1_ctx: Optional[Dict[str, Any]] = None,
    shared_ox2_ctx: Optional[Dict[str, Any]] = None,
    shared_ds_v1_ctx: Optional[Dict[str, Any]] = None,
    shared_fms_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute `v2` exit context by composing frozen `v1` exit context + `fast_ma_overtake_stall_v1`."""
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            o_f, h_f, l_f, c_f, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300)
        )
    )
    for p in (3, 5, 10, 20, 35, 50, 60, 120, 168, 300):
        ensure_period(pctx, p)

    ds_v1_ctx = (
        shared_ds_v1_ctx
        if shared_ds_v1_ctx is not None
        else precompute_dualspeed_exit_context(
            o_f,
            h_f,
            l_f,
            c_f,
            shared_prim_ctx=pctx,
            shared_box_ctx=shared_box_ctx,
            shared_sac_v2_ctx=shared_sac_v2_ctx,
            shared_wqp_v1_ctx=shared_wqp_v1_ctx,
            shared_ox2_ctx=shared_ox2_ctx,
        )
    )
    fms_ctx = (
        shared_fms_ctx
        if shared_fms_ctx is not None
        else precompute_fast_ma_overtake_stall_context(o_f, h_f, l_f, c_f, shared_prim_ctx=pctx)
    )

    fms_by_side: Dict[int, Dict[str, np.ndarray]] = {}
    for side in (1, -1):
        fsgn = float(side)
        m3 = fsgn * ensure_period(pctx, 3)["ma_rel"]
        m5 = fsgn * ensure_period(pctx, 5)["ma_rel"]
        ds_s = ds_v1_ctx["ds_by_side"][side]
        s2 = ds_v1_ctx["ox2_ctx"]["v2_by_side"][side]
        hard_rail = (ds_s["pro_50_60"] & s2["orb_act"]) | ds_s["pro_macro"]
        f1 = scan_fast_ma_overtake_stall_for_side(fms_ctx, side, formulation=FMS_F1_OVERTAKE_ONLY)
        f2 = scan_fast_ma_overtake_stall_for_side(fms_ctx, side, formulation=FMS_F2_OVERTAKE_MA10_STALL)
        f3 = scan_fast_ma_overtake_stall_for_side(fms_ctx, side, formulation=FMS_F3_ACCELFLIP_MA10_STALL)
        fms_by_side[side] = {
            "m3": m3,
            "m5": m5,
            "hard_rail": hard_rail,
            "fms_f1": f1["is_active"],
            "fms_f2": f2["is_active"],
            "fms_f3": f3["is_active"],
            "fms_state": f2["state"],
        }

    return {
        "version": VERSION,
        "ds_v1_ctx": ds_v1_ctx,
        "fms_ctx": fms_ctx,
        "fms_by_side": fms_by_side,
    }


def simulate_dualspeed_exit_v2_causal(
    ds_v2_ctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = FMS_H2_SUB2R_ACTIVETP_GRANDSAFE,
    scale_f: int = 5,
    scale_m: int = 10,
) -> Dict[str, Any]:
    """Strictly causal 1-Lot All-In / All-Out Dual-Speed v2 exit simulator."""
    if policy not in DUALSPEED_V2_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {DUALSPEED_V2_EXIT_POLICIES}")
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")

    ds_v1_ctx = ds_v2_ctx["ds_v1_ctx"]
    if policy in (X0_STEPBE_BASE, X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED):
        return simulate_dualspeed_exit_causal(
            ds_v1_ctx,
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

    ox2_ctx = ds_v1_ctx["ox2_ctx"]
    v1_ctx = ox2_ctx["v1_ctx"]
    ectx = v1_ctx["stre_by_side"][side]
    s2 = ox2_ctx["v2_by_side"][side]
    ds = ds_v1_ctx["ds_by_side"][side]
    fms = ds_v2_ctx["fms_by_side"][side]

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
    m20_arr: np.ndarray = s2["m20"]
    m35_arr: np.ndarray = s2["m35"]
    u20_arr: np.ndarray = s2["u20"]
    u35_arr: np.ndarray = s2["u35"]
    dg10_arr: np.ndarray = s2["dg10_2"]
    puff_baton_arr: np.ndarray = s2["sig_puff_baton"]

    u3_arr: np.ndarray = ds["u3"]
    u5_arr: np.ndarray = ds["u5"]
    wqp5_ex_arr: np.ndarray = ds["wqp5_ex"]
    is_grand_arr: np.ndarray = ds["is_grand"]

    m3_arr: np.ndarray = fms["m3"]
    m5_arr: np.ndarray = fms["m5"]
    hard_rail_arr: np.ndarray = fms["hard_rail"]
    fms_f2_arr: np.ndarray = fms["fms_f2"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else tick
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    pure_2t_price = float(cost_info["pure_2t_price"])
    be_net = entry_p + max(0.10 * r_denom, 2.0 * tick)

    ever_grand = bool(is_grand_arr[j_entry])
    ever_hard_rail = bool(hard_rail_arr[j_entry])
    best_fav = 0.0
    peak_h = float(h_arr[j_entry])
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
        eps = 1e-7 * at_cur

        # 0. Strict causal intrabar stop check BEFORE any close update
        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        if hm > peak_h:
            peak_h = hm
        final_p, final_i = cm, cur_i

        if bool(is_grand_arr[cur_i]):
            ever_grand = True
        if bool(hard_rail_arr[cur_i]):
            ever_hard_rail = True

        bars_held = cur_i - j_entry

        # Dedicated Right-Side Lagging Cross Control (`M3X5_Clean_Ctrl`)
        if policy == M3X5_CLEAN_CTRL:
            m3_i = float(m3_arr[cur_i])
            m5_i = float(m5_arr[cur_i])
            if np.isfinite(m3_i) and np.isfinite(m5_i) and (m3_i < m5_i - eps) and (cm < m5_i - eps):
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "m3x5_clean_close"
                break
            continue

        # 1. Net-Breakeven & Risk-Cut Ladder
        if policy == FMS_H1_SHORTWR_ACTIVETP_085R:
            be_trig = 1.00 * r_denom
            half_trig = 0.70 * r_denom
        else:
            be_trig = (2.00 * r_denom) if ever_grand else (1.00 * r_denom)
            half_trig = (1.40 * r_denom) if ever_grand else (0.70 * r_denom)

        if best_fav >= be_trig:
            if be_net > sl_p and be_net < cm - eps:
                sl_p = be_net
                had_policy_armed = True
                if be_i is None:
                    be_i = cur_i
        elif best_fav >= half_trig:
            cand_half = entry_p - 0.35 * r_denom
            if cand_half > sl_p and cand_half < cm - eps:
                sl_p = cand_half

        in_net_profit = (cm - entry_p) > (pure_2t_price + 0.05 * r_denom)
        meaningful_tp = (cm - entry_p) >= max(0.35 * r_denom, pure_2t_price + 2.0 * tick)
        fms2_now = bool(fms_f2_arr[cur_i])

        # 2. Left-Side `fast_ma_overtake_stall_v1` (FMS_F2) Active Harvest / Ratchet
        if policy == FMS_H1_SHORTWR_ACTIVETP_085R:
            if bars_held >= 2 and best_fav >= 0.85 * r_denom and meaningful_tp and fms2_now:
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "fms_shortwr_active_tp"
                break
        elif policy == FMS_H2_SUB2R_ACTIVETP_GRANDSAFE:
            if (
                bars_held >= 2
                and (not ever_hard_rail)
                and (0.85 * r_denom <= best_fav < 2.00 * r_denom)
                and meaningful_tp
                and fms2_now
            ):
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "fms_sub2r_active_tp"
                break
        elif policy == FMS_H3_RATCHETONLY_NOMARKETDUMP:
            if (
                bars_held >= 2
                and (not ever_hard_rail)
                and (0.85 * r_denom <= best_fav < 2.00 * r_denom)
                and in_net_profit
                and fms2_now
            ):
                prev_l = float(l_arr[cur_i - 1])
                cand_fms = max(be_net, min(prev_l, lm) - 1.0 * tick)
                if cand_fms > sl_p and cand_fms < cm - eps:
                    sl_p = cand_fms
                    had_policy_armed = True
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        # 3. Remaining DS1 Baseline Management (Preserving Identical Runner/Burst Fallback)
        m20_i = float(m20_arr[cur_i])
        m35_i = float(m35_arr[cur_i])
        ext20 = (peak_h - m20_i) / at_cur if np.isfinite(m20_i) else (best_fav / at_cur)

        wqp_arm_r = (1.80 * r_denom) if ever_grand else (1.35 * r_denom)
        if (
            bars_held >= 3
            and (wqp_arm_r <= best_fav < 3.00 * r_denom)
            and (not bool(orb_act[cur_i]))
            and bool(wqp5_ex_arr[cur_i])
            and float(dg10_arr[cur_i]) <= 0.02
        ):
            prev_l = float(l_arr[cur_i - 1])
            cand_wqp = max(be_net, min(prev_l, lm) - 2.0 * tick)
            if cand_wqp > sl_p and cand_wqp < cm - eps:
                sl_p = cand_wqp
                had_policy_armed = True
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if ever_grand:
            in_orb = bool(orb_act[cur_i])
            if best_fav >= 4.0 * r_denom and (not in_orb):
                cand_ch = (entry_p + best_fav) - 3.5 * at_cur
                if cand_ch > sl_p and cand_ch < cm - eps:
                    sl_p = cand_ch
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
            elif best_fav >= 3.0 * r_denom and in_orb:
                cand_raw_ch = (entry_p + best_fav) - 3.5 * at_cur
                cand_orb = min(cand_raw_ch, m20_i - 0.25 * at_cur) if np.isfinite(m20_i) else cand_raw_ch
                if np.isfinite(m35_i):
                    cand_orb = max(cand_orb, m35_i - 0.35 * at_cur)
                if cand_orb >= be_net and cand_orb > sl_p and cand_orb < cm - eps:
                    had_policy_armed = True
                    sl_p = cand_orb
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

            dcs = float(dc35_arr[cur_i]) if np.isfinite(dc35_arr[cur_i]) else 0.0
            u20_c = float(u20_arr[cur_i]) if np.isfinite(u20_arr[cur_i]) else 0.0
            u35_c = float(u35_arr[cur_i]) if np.isfinite(u35_arr[cur_i]) else 0.0

            if bars_held >= 3 and best_fav >= 1.5 * r_denom and bool(rb_pulse[cur_i]):
                had_policy_armed = True
                if in_net_profit and dcs < -0.20:
                    final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                    break
                prev_l = float(l_arr[cur_i - 1])
                cand_rb = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_rb > sl_p and cand_rb < cm - eps:
                    sl_p = cand_rb
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
            elif bars_held >= 4 and in_net_profit and dcs < -0.20 and u20_c < u35_c:
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                break

            if best_fav >= 3.0 * r_denom and bool(cx_puff[cur_i]):
                prev_l = float(l_arr[cur_i - 1])
                cand_cx = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_cx > sl_p and cand_cx < cm - eps:
                    sl_p = cand_cx
                    had_policy_armed = True
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

            if bars_held >= 5 and best_fav >= 2.0 * r_denom and in_net_profit and bool(puff_baton_arr[cur_i]):
                prev_l = float(l_arr[cur_i - 1])
                cand_ex = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_ex > sl_p and cand_ex < cm - eps:
                    sl_p = cand_ex
                    had_policy_armed = True
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
        else:
            brk_pk5 = (cur_i >= 4) and (cm < float(c_arr[cur_i - 4]) - eps)
            u3_c = float(u3_arr[cur_i]) if np.isfinite(u3_arr[cur_i]) else 0.0
            u5_c = float(u5_arr[cur_i]) if np.isfinite(u5_arr[cur_i]) else 0.0
            rng_c = hm - lm
            hm_prev = float(h_arr[cur_i - 1])
            tight_stall_2b = (bars_held >= 2) and (rng_c <= 0.50 * at_cur) and (hm <= hm_prev + eps)
            fast_kink = (u3_c <= 0.02 * at_cur) and (u5_c > u3_c + eps)
            opp_engulf = cm < om - 0.35 * at_cur

            if (
                bars_held >= 2
                and in_net_profit
                and (ext20 >= 2.00 or best_fav >= 1.50 * r_denom)
                and brk_pk5
                and (fast_kink or tight_stall_2b or opp_engulf)
            ):
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "local_burst_stall_tp"
                break
            if best_fav >= 2.5 * r_denom:
                cand_ch = (entry_p + best_fav) - 2.6 * at_cur
                if cand_ch > sl_p and cand_ch < cm - eps:
                    sl_p = cand_ch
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
        "ever_grand_runner": bool(ever_grand),
        "ever_hard_rail": bool(ever_hard_rail),
        "mfe_r": float(mfe_r),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_policy_armed": bool(had_policy_armed),
    }


EXIT_FN = simulate_dualspeed_exit_v2_causal
