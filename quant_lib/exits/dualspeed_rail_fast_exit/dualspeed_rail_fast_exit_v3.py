r"""Decoupled 1-Lot Dual-Speed Exit v3: Cost-Covered Net-Positive Profit-Lock (`DS4 / DS5`)
(`dualspeed_rail_fast_exit_v3.py` · `Run 270 / F-215` · `D-68 / D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon & Difference vs `v1 / v2`:
  - `v1` (`DS3_UltraWR_BE065_FastLock`) locked breakeven at `be_net = entry_p + max(0.10 R, 2t)` once
    `best_fav >= max(0.65 R, 3t)`. On tight-stop `3m/5m/10m` trades, `0.10 R` can be smaller than
    the `2t` round-trip cost, turning breakeven exits into small `-0.05R ~ -0.15R` net losses and
    dragging `WR_2t` down by `9~14pp`.
  - `v3` leaves `v1` (`X0 / X1 / DS1 / DS2 / DS3`) 100% frozen and delegated, and adds two strictly
    causal cost-covered net-positive profit-lock policies verified in `Run 270` (`F-215`):
      1. `DS4_ProfitLock_065_NetPos` (High-WR Sniper, verified on `EVO3_Solo All8`: `WR_2t 54.82%`,
         `full_sl 32.35%`, `Cap8 +219.33R`, `DD 29.76R`, `MAR 3.845`, `8/8` TFs positive, `z=+4.44`):
         - Half-cut ladder: `best_fav >= 0.45 R -> sl_p = max(sl_p, entry_p - 0.35 R)`.
         - Net-positive profit lock: once `best_fav >= max(0.65 R, c_2t + 2t)`, raise stop to
           $$S_{\text{lock}} = P_{\text{entry}} + c_{2t} + \max(0.12\,R,\; 1\,t)$$
           so every locked stop-out remains strictly net-positive after 2-tick friction.
         - Retains full `v1` dual-speed runner hold (`ever_grand_runner=True` -> `ORX6` orbit &
           chandelier tail) and local burst fast harvest (`ever_grand_runner=False`).
      2. `DS5_ProfitLock_085_NetPos` (Balanced Full-Route Compromise, verified on `ROUTED_v2 All8`:
         `WR_2t 48.30%`, `full_sl 37.81%`, `Cap8 +320.39R`, `DD 74.15R`, `MAR 2.255`, `9/15` syms+):
         - Half-cut ladder: `best_fav >= 0.55 R -> sl_p = max(sl_p, entry_p - 0.35 R)`.
         - Net-positive profit lock: once `best_fav >= max(0.85 R, c_2t + 3t)`, raise stop to
           $$S_{\text{lock}} = P_{\text{entry}} + c_{2t} + \max(0.15\,R,\; 1\,t).$$

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `exits/` module: ZERO `entries/` imports, ZERO `pandas`, ZERO calendar/natural-time/gap
    filters (`D-75`), strictly 1-lot All-In / All-Out.
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `side -> -side`), positive scale invariance (`P' = alpha * P`, `tick' = alpha * tick`), and
    strict causality (`cur_i <= max_idx`).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v1 import (
    DS1_DUALSPEED_BALANCED,
    DS2_HIGHWR_BE080_RATCHET,
    DS3_ULTRAWR_BE065_FASTLOCK,
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    precompute_dualspeed_exit_context,
    simulate_dualspeed_exit_causal,
)

VERSION = "3.0.0-dualspeed-rail-fast-exit-profitlock"

DS4_PROFITLOCK_065_NETPOS = "DS4_ProfitLock_065_NetPos"
DS5_PROFITLOCK_085_NETPOS = "DS5_ProfitLock_085_NetPos"

DUALSPEED_V3_POLICIES: Tuple[str, ...] = (
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    DS1_DUALSPEED_BALANCED,
    DS2_HIGHWR_BE080_RATCHET,
    DS3_ULTRAWR_BE065_FASTLOCK,
    DS4_PROFITLOCK_065_NETPOS,
    DS5_PROFITLOCK_085_NETPOS,
)
_V1_DELEGATE_POLICIES = frozenset((
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    DS1_DUALSPEED_BALANCED,
    DS2_HIGHWR_BE080_RATCHET,
    DS3_ULTRAWR_BE065_FASTLOCK,
))


def precompute_dualspeed_exit_v3_context(
    o: Sequence[float],
    h: Sequence[float],
    l: Sequence[float],
    c: Sequence[float],
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_v2_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_v1_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Reuse exact `v1` dual-speed exit precomputation (zero duplicate indicator work)."""
    return precompute_dualspeed_exit_context(
        o,
        h,
        l,
        c,
        shared_prim_ctx=shared_prim_ctx,
        shared_box_ctx=shared_box_ctx,
        shared_sac_v2_ctx=shared_sac_v2_ctx,
        shared_wqp_v1_ctx=shared_wqp_v1_ctx,
    )


def simulate_dualspeed_exit_v3_causal(
    ds_ctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = DS4_PROFITLOCK_065_NETPOS,
    scale_f: int = 10,
    scale_m: int = 20,
) -> Dict[str, Any]:
    """Strictly causal 1-lot exit simulator supporting frozen `v1` policies + `DS4 / DS5`."""
    if policy in _V1_DELEGATE_POLICIES:
        return simulate_dualspeed_exit_causal(
            ds_ctx,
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
    if policy not in (DS4_PROFITLOCK_065_NETPOS, DS5_PROFITLOCK_085_NETPOS):
        raise ValueError(f"Unsupported dualspeed v3 policy: {policy!r}")

    ox2_ctx = ds_ctx["ox2_ctx"]
    ectx = ox2_ctx["v1_ctx"]["stre_by_side"][side]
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

    if policy == DS4_PROFITLOCK_065_NETPOS:
        be_trig = max(0.65 * r_denom, pure_2t_price + 2.0 * tick)
        half_trig = 0.45 * r_denom
        be_net = entry_p + pure_2t_price + max(0.12 * r_denom, 1.0 * tick)
    else:
        be_trig = max(0.85 * r_denom, pure_2t_price + 3.0 * tick)
        half_trig = 0.55 * r_denom
        be_net = entry_p + pure_2t_price + max(0.15 * r_denom, 1.0 * tick)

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

        # 1. Cost-covered net-positive profit-lock & half-risk cut ladder
        if best_fav >= be_trig:
            if be_net > sl_p and be_net < cm - eps:
                sl_p = be_net
                had_policy_armed = True
                if be_i is None and sl_p >= entry_p:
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

        # 2. Pre-3R non-orbit blind-zone WQP3 2-bar ratchet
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

        # 3. Dual-speed management: grand-rail runner hold vs local non-rail burst harvest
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


EXIT_FN = simulate_dualspeed_exit_v3_causal
