r"""Decoupled 1-Lot Dual-Speed Exit: Grand-Rail / Sequential-Arc Runner Hold vs Local Burst Harvest
(`dualspeed_rail_fast_exit_v1.py` · `D-68 / D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon & Design Rationale:
  Single-speed exits fail on multi-sub-strategy single-slot (`Per-TF K=1` / `Global K=1`) systems:
    - Applying a tight scalp (`+0.5R ~ +1.5R` or `MA3xMA5`) unconditionally across all trades
      destroys `Bucket_D` fat tails (`+8R ~ +15R`, e.g. `SHFE.sn 10m 1795516800` `+14.26R` 1-lot,
      `INE.sc 5m 1796133300` `+10.00R`), causing `-115R ~ -229R` net degradation (`Run 207 / Run 224`).
    - Conversely, waiting for `+2.0R / +3.0R` (`StepBE / Wait3R / ORX6`) on local 2-MA S-curves
      that LACK `50/60 + 20/35` multi-rail or `20->35->50` sequential-arc backing (e.g. `S-0607`,
      `S-0784`, `S-0785`, `S-0786`, `S-0787`) lets `60%~65%` of `+0.6R ~ +2.2R` winners ride the
      elevator back to breakeven or `-1.0R`, capping win rate at `35% ~ 45%`.

  This pure 1-Lot All-In / All-Out (`1 手全进全出`, zero partial lot splits) exit engine classifies
  the causal regime backing at entry & in-trade (`ever_grand_runner`):
    `is_grand_runner[i] = (pro_50_60_rail[i] & is_orbit_2035[i]) | pro_macro_120_168_300[i] | is_sac2_wave12[i]`
  and evaluates five strictly comparable 1-lot policies (`DUALSPEED_EXIT_POLICIES`):
    1. `X0_StepBE_Base`: Exact `ORX0_StepBE_Base` public benchmark (`0.0` float diff).
    2. `X1_ORX6_OrbitPuff`: Exact `ORX6_OrbitHold_PuffV1_Baton` benchmark (`0.0` float diff).
    3. `DS1_DualSpeed_RunnerHold_BurstHarvest` (Main Balanced Dual-Speed):
       - Runner mode (`ever_grand_runner == True`): preserves full `ORX6` breathing room (`+1.40R -> -0.35R`,
         `+2.00R -> BE_net`, `WQP(5,10)` 2-bar ratchet at `>=2.00R`, `ORX6` `MA20 - 0.25 ATR` orbit cap &
         puff baton) so multi-rail trends (`SHFE.sn 10m +14.95R`, `INE.sc 5m +10.00R`) never get choked on
         early `MA10` retests!
       - Local burst mode (`ever_grand_runner == False`): steps stop to `-0.35R` at `+0.70R`, locks
         `BE_net` at `+1.00R`, and harvests at close in net profit once extended (`ext20 >= 2.0 ATR`
         or `best_fav >= 1.50R`) upon `SMA5` dropout break (`C_i < C_{i-4}`) + fast stall
         (`u3 <= 0.02 < u5` OR 2-bar tight stall `rng < 0.50 ATR & H_i <= H_{i-1}` OR engulfing).
    4. `DS2_HighWR_BE080_NonDumpRatchet` (Pure Ratchet High-WR):
       - Runner mode preserves `+1.40R -> -0.35R` & `+2.00R -> BE_net` (`ORX6 + WQP3` ratchet);
         local non-runner mode locks `BE_net` early at `+0.80R` (`+0.55R -> -0.35R`) and ratchets
         to `min(L_i, L_{i-1}) - 1t` once `best_fav >= 1.20R` or `ext20 >= 2.0` on `brk_pk5 | wqp5_ex`.
    5. `DS3_UltraWR_BE065_FastLock` (70%+ WR Frontier Probe):
       - Locks `BE_net` at `max(0.65R, 3t)` on ALL trades (testing aggressive universal BE frontier)
         and harvests local non-runners once `ext20 >= 1.60` or `best_fav >= 1.00R` on `brk_pk5`.

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `exits/` module: ZERO `entries/` imports, ZERO `pandas`, ZERO `datetime`/calendar-time/gap
    parameters (`D-75`), strictly 1-lot All-In / All-Out.
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `side -> -side`), positive scale invariance (`P' = alpha * P`, `tick' = alpha * tick`), and
    strict causality (`cur_i <= max_idx`).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import precompute_four_layer_stack_v2_context
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import (
    PAIR_5_10,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    precompute_window_queue_pinch_context,
    scan_window_queue_pinch_for_side,
)

VERSION = "1.0.0-dualspeed-rail-fast-exit"

X0_STEPBE_BASE = "X0_StepBE_Base"
X1_ORX6_ORBIT_PUFF = "X1_ORX6_OrbitPuff"
DS1_DUALSPEED_BALANCED = "DS1_DualSpeed_RunnerHold_BurstHarvest"
DS2_HIGHWR_BE080_RATCHET = "DS2_HighWR_BE080_NonDumpRatchet"
DS3_ULTRAWR_BE065_FASTLOCK = "DS3_UltraWR_BE065_FastLock"

DUALSPEED_EXIT_POLICIES: Tuple[str, ...] = (
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    DS1_DUALSPEED_BALANCED,
    DS2_HIGHWR_BE080_RATCHET,
    DS3_ULTRAWR_BE065_FASTLOCK,
)


def _build_side_dualspeed_arrays(
    pctx: Dict[str, Any],
    ox2_ctx: Dict[str, Any],
    sac2_ctx: Dict[str, Any],
    wqp1_ctx: Dict[str, Any],
    side: int,
) -> Dict[str, np.ndarray]:
    fsgn = float(side)
    n = int(pctx["n"])
    atr: np.ndarray = pctx["atr"]

    k3 = ensure_period(pctx, 3)
    k5 = ensure_period(pctx, 5)
    k50 = ensure_period(pctx, 50)
    k60 = ensure_period(pctx, 60)
    k120 = ensure_period(pctx, 120)
    k168 = ensure_period(pctx, 168)
    k300 = ensure_period(pctx, 300)

    m50 = fsgn * k50["ma_rel"]
    m60 = fsgn * k60["ma_rel"]
    m120 = fsgn * k120["ma_rel"]
    m168 = fsgn * k168["ma_rel"]
    m300 = fsgn * k300["ma_rel"]
    u3 = fsgn * k3["v"]
    u5 = fsgn * k5["v"]

    eps_arr = 1e-7 * np.where(np.isfinite(atr) & (atr > 0.0), atr, 1.0)
    pro_50_60 = np.zeros(n, dtype=bool)
    if n > 1:
        valid_60 = np.isfinite(m50[1:]) & np.isfinite(m60[1:]) & np.isfinite(m60[:-1])
        pro_50_60[1:] = valid_60 & ((m50[1:] - m60[1:]) > eps_arr[1:]) & ((m60[1:] - m60[:-1]) > eps_arr[1:])

    pro_macro = np.zeros(n, dtype=bool)
    if n > 3:
        valid_m = np.isfinite(m120[3:]) & np.isfinite(m168[3:]) & np.isfinite(m300[3:]) & np.isfinite(m120[:-3]) & np.isfinite(atr[3:]) & (atr[3:] > 1e-12)
        s120_ok = (m120[3:] - m120[:-3]) >= -0.02 * atr[3:]
        pro_macro[3:] = valid_m & ((m120[3:] - m168[3:]) > eps_arr[3:]) & ((m168[3:] - m300[3:]) > eps_arr[3:]) & s120_ok

    s2 = ox2_ctx["v2_by_side"][side]
    orb_act: np.ndarray = s2["orb_act"]
    sac_w12: np.ndarray = scan_seq_arc_cascade_v2_for_side(
        sac2_ctx, side, formulation=SAC2_F2_DUAL_DOME35_FAN
    )["is_wave12_cascade"]
    wqp5_ex: np.ndarray = scan_window_queue_pinch_for_side(
        wqp1_ctx, side, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2
    )["is_exhausted"]

    is_grand = (pro_50_60 & orb_act) | pro_macro | sac_w12

    return {
        "u3": u3,
        "u5": u5,
        "pro_50_60": pro_50_60,
        "pro_macro": pro_macro,
        "sac_w12": sac_w12,
        "wqp5_ex": wqp5_ex,
        "is_grand": is_grand,
    }


def precompute_dualspeed_exit_context(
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
) -> Dict[str, Any]:
    """Precompute drift-free `p0 = C_0` origin-shifted arrays for all 5 1-lot exit policies."""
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

    bctx = (
        shared_box_ctx
        if shared_box_ctx is not None
        else precompute_box_ma_comp_context(o_f, h_f, l_f, c_f, shared_prim_ctx=pctx)
    )
    sac2_ctx = (
        shared_sac_v2_ctx
        if shared_sac_v2_ctx is not None
        else precompute_seq_arc_cascade_v2_context(o_f, h_f, l_f, c_f, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    )
    wqp1_ctx = (
        shared_wqp_v1_ctx
        if shared_wqp_v1_ctx is not None
        else precompute_window_queue_pinch_context(o_f, h_f, l_f, c_f, shared_prim_ctx=pctx)
    )
    ox2_ctx = (
        shared_ox2_ctx
        if shared_ox2_ctx is not None
        else precompute_orbit_exit_v2_context(
            o_f, h_f, l_f, c_f, shared_stack_v2_ctx=precompute_four_layer_stack_v2_context(o_f, h_f, l_f, c_f)
        )
    )

    ds_by_side = {
        1: _build_side_dualspeed_arrays(pctx, ox2_ctx, sac2_ctx, wqp1_ctx, 1),
        -1: _build_side_dualspeed_arrays(pctx, ox2_ctx, sac2_ctx, wqp1_ctx, -1),
    }

    return {
        "version": VERSION,
        "ox2_ctx": ox2_ctx,
        "ds_by_side": ds_by_side,
    }


def simulate_dualspeed_exit_causal(
    ds_ctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = DS1_DUALSPEED_BALANCED,
    scale_f: int = 5,
    scale_m: int = 10,
) -> Dict[str, Any]:
    """Strictly causal 1-Lot All-In / All-Out Dual-Speed exit simulator."""
    if policy not in DUALSPEED_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {DUALSPEED_EXIT_POLICIES}")
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")

    ox2_ctx = ds_ctx["ox2_ctx"]
    if policy in (X0_STEPBE_BASE, X1_ORX6_ORBIT_PUFF):
        sub_pol = "ORX0_StepBE_Base" if policy == X0_STEPBE_BASE else "ORX6_OrbitHold_PuffV1_Baton"
        sf_eff = int(scale_f) if int(scale_f) in (5, 10, 20, 35) else 20
        sm_eff = int(scale_m) if int(scale_m) in (5, 10, 20, 35) else 35
        out = dict(
            simulate_orbit_rail_exit_v2_causal(
                ox2_ctx,
                j_entry,
                max_idx,
                side,
                sl_price,
                risk_denom,
                cost_info,
                times_c,
                policy=sub_pol,
                scale_f=sf_eff,
                scale_m=sm_eff,
            )
        )
        ex_i = int(out["exit_idx"])
        is_g_arr = ds_ctx["ds_by_side"][side]["is_grand"]
        out["ever_grand_runner"] = bool(np.any(is_g_arr[j_entry : ex_i + 1]))
        return out

    v1_ctx = ox2_ctx["v1_ctx"]
    ectx = v1_ctx["stre_by_side"][side]
    s2 = ox2_ctx["v2_by_side"][side]
    ds = ds_ctx["ds_by_side"][side]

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

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else tick
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    pure_2t_price = float(cost_info["pure_2t_price"])
    be_net = entry_p + max(0.10 * r_denom, 2.0 * tick)

    ever_grand = bool(is_grand_arr[j_entry])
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

        # 0. Strict causal intrabar stop check BEFORE any end-of-bar update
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

        # 1. Early Net-Breakeven & Risk-Cut Ladder (1-lot All-In / All-Out)
        if policy == DS1_DUALSPEED_BALANCED:
            be_trig = (2.00 * r_denom) if ever_grand else (1.00 * r_denom)
            half_trig = (1.40 * r_denom) if ever_grand else (0.70 * r_denom)
        elif policy == DS2_HIGHWR_BE080_RATCHET:
            be_trig = (2.00 * r_denom) if ever_grand else (0.80 * r_denom)
            half_trig = (1.40 * r_denom) if ever_grand else (0.55 * r_denom)
        else:
            be_trig = max(0.65 * r_denom, 3.0 * tick)
            half_trig = 0.45 * r_denom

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

        bars_held = cur_i - j_entry
        in_net_profit = (cm - entry_p) > (pure_2t_price + 0.05 * r_denom)
        m20_i = float(m20_arr[cur_i])
        m35_i = float(m35_arr[cur_i])
        ext20 = (peak_h - m20_i) / at_cur if np.isfinite(m20_i) else (best_fav / at_cur)

        # 2. WQP3 (`Char1_v2`) Pre-3R Non-Orbit Blind-Zone 2-Bar Ratchet (exact `Run 140 X1d` `[1.5R, 3.0R)` domain!)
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

        # 3. Mode-Specific Management: Grand-Rail Runner vs Local Non-Rail Burst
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
            # Local Non-Rail Mode (`S-0607`, `S-0784~0787` short-burst harvest / tight ratchet)
            brk_pk5 = (cur_i >= 4) and (cm < float(c_arr[cur_i - 4]) - eps)
            u3_c = float(u3_arr[cur_i]) if np.isfinite(u3_arr[cur_i]) else 0.0
            u5_c = float(u5_arr[cur_i]) if np.isfinite(u5_arr[cur_i]) else 0.0
            rng_c = hm - lm
            hm_prev = float(h_arr[cur_i - 1])
            tight_stall_2b = (bars_held >= 2) and (rng_c <= 0.50 * at_cur) and (hm <= hm_prev + eps)
            fast_kink = (u3_c <= 0.02 * at_cur) and (u5_c > u3_c + eps)
            opp_engulf = (cm < om - 0.35 * at_cur)

            if policy == DS1_DUALSPEED_BALANCED:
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

            elif policy == DS2_HIGHWR_BE080_RATCHET:
                if (ext20 >= 2.00 or best_fav >= 1.20 * r_denom) and (brk_pk5 or bool(wqp5_ex_arr[cur_i]) or opp_engulf):
                    prev_l = float(l_arr[cur_i - 1])
                    cand_rt = max(be_net, min(prev_l, lm) - 1.0 * tick)
                    if cand_rt > sl_p and cand_rt < cm - eps:
                        sl_p = cand_rt
                        had_policy_armed = True
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i
                if best_fav >= 2.5 * r_denom:
                    cand_ch = (entry_p + best_fav) - 2.6 * at_cur
                    if cand_ch > sl_p and cand_ch < cm - eps:
                        sl_p = cand_ch
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

            else:
                # DS3_UltraWR_BE065_FastLock
                prof_045 = (cm - entry_p) >= max(0.45 * r_denom, 3.0 * tick + pure_2t_price)
                if (
                    bars_held >= 2
                    and prof_045
                    and (ext20 >= 1.60 or best_fav >= 1.00 * r_denom)
                    and brk_pk5
                    and (u3_c <= 0.02 * at_cur or cm < om - eps)
                ):
                    had_policy_armed = True
                    final_p, final_i, reason = cm, cur_i, "ultrawr_fast_harvest_tp"
                    break
                if best_fav >= 0.90 * r_denom and (brk_pk5 or u3_c < u5_c):
                    cand_1b = max(be_net, lm - 1.0 * tick)
                    if cand_1b > sl_p and cand_1b < cm - eps:
                        sl_p = cand_1b
                        had_policy_armed = True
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
        "mfe_r": float(mfe_r),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_policy_armed": bool(had_policy_armed),
    }


EXIT_FN = simulate_dualspeed_exit_causal
