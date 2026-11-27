r"""Refined Decoupled `MA20-MA35` Parallel Orbit FSM & 4-Layer Modular Trend Stacker
(`ma2035_orbit_v2`, D-68 / D-72 / D-75 / D-77 / D-78 / D-80).

Preserves `ma2035_orbit_v1.py` (`SHA12 = 5c18a08749e4`) untouched per `AGENTS.md` Rule 6, while resolving
three structural flaws uncovered on ZPJ's newly added `STR-V2-0015` benchmarks (`S-0754`, `S-0756`, `S-0758`):

  1. Orthogonal Climax-Stall Cue vs Structural Orbit Cruise (`S-0758` & `S-0754` fix):
     In `v1`, `dec_climax` ($d_{C,35} \ge 3.40 \land \text{counter-bar}$) overwrote `state` into `O4_DECAY_EXIT_WARN`,
     knocking `9/37` bars of `S-0758` out of `O2_PARALLEL_CRUISE` (`T2 -> T5`) even while `E_20 = E_35 = 1.000`
     and `u_20 >= 1.19, u_35 >= 1.49`. Consistent with `Run 245` (`F-190`, where `ClimaxStall` showed `+0.0450R`
     20-bar continuation vs `RailBreak` `-0.0296R..-0.1844R` reversal), `v2` restricts `STATE_O4_DECAY_EXIT_WARN`
     strictly to structural rail breakdown (`DECAY_RAIL_BREAK`), and emits `climax_stall_flag` / `climax_stall_pulse`
     as orthogonal boolean signals for decoupled stop-ratchet / BE locking.

  2. Guaranteed `O4_DECAY_EXIT_WARN` Pulse Before `O0_IDLE` Reset (`S-0758` `11-26 00:00` V-smash fix):
     In `v1`, a violent single-bar counter-smash (`-3.56 ATR` on `S-0758` bar `8426`) triggered `hard_reset`
     ($d_{C,35} \le -0.85$) before `dec_rail`, jumping `O2 -> O0` without emitting `O4` / `decay_pulse`.
     In `v2`, any structural exit from an active orbit `O1/O2/O3` via `dec_rail | hard_reset` (while `valid_ok`
     is finite) transitions to `O4_DECAY_EXIT_WARN` (`rail_break_pulse = True`) on that exact breakdown bar first,
     and drops to `O0_IDLE` on the subsequent bar if `hard_reset` persists.

  3. Narrow-Floor Micro-Kiss Continuity (`S-0756` `8237..8249` fix):
     In `v1`, `50/60` briefly micro-kissing `-0.06 ATR` while keeping `E_50 = E_60 = 1.000, u_50 >= +0.27`
     dropped `T3 -> T1` for `13` bars despite an active `120/168` narrow floor (`+0.82 ATR`) and active `20-35`
     orbit. `v2` adds a pure linear micro-kiss continuity bridge `act_5060_bridge` under active `20-35`, while
     preserving the contiguous middle-layer bridge requirement (`floor_5060_ok`) for `T2/T3` so residual
     `120/168` inertia alone never leaks sideways chop into `T2`.

Exact formulas, variable definitions, and plain-Chinese explanations are documented in `FORMULA.md`.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v1 import (
    ATR_PERIOD,
    CONFIRM_BARS,
    DECAY_CLIMAX_STALL,
    DECAY_NONE,
    DECAY_RAIL_BREAK,
    ORBIT_FORMULATIONS,
    ORBIT_STATE_NAMES,
    REL35_MODE_NAMES,
    REL35_NONE,
    REL35_ORBIT_WITH_5060,
    REL35_SCURVE_ON_5060,
    STACK_TIER_NAMES,
    STATE_O0_IDLE,
    STATE_O1_IGNITION_EXPAND,
    STATE_O2_PARALLEL_CRUISE,
    STATE_O3_POCKET_HOLD,
    STATE_O4_DECAY_EXIT_WARN,
    STK_T0_NEUTRAL_CHOP,
    STK_T1_EARLY_2035_ONLY,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T4_FLOOR_WITHOUT_2035,
    STK_T5_DECAY_EXIT_WARN,
    STK_T6_CONFLICT_COUNTER_FLOOR,
    Orbit2035Params,
    _shifted_deduction,
    _trajectory_linearity_and_crosses,
    intrinsic_lever_arm,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S2_DECEL_ARC1,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (
    CARRIER_C2_CUSHION_HOLD,
    STATE_S4_LATE_FADE,
    compute_atr14,
    compute_ema_causal,
    compute_sma,
    mount_single_ma_carrier,
    precompute_twin_floor_context,
)

VERSION_V2 = "2.0.0-ma2035-orbit-and-4layer-stack"


def _run_orbit_fsm_loop_v2(
    valid_ok: np.ndarray,
    ign_ent: np.ndarray,
    cru_ent: np.ndarray,
    cru_hld: np.ndarray,
    pkt_hld: np.ndarray,
    pkt_resume: np.ndarray,
    dec_rail: np.ndarray,
    hard_reset: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Causal 5-state orbit loop (`v2`):
      - `dec_climax` is orthogonalized out of `O4` so steep linear trends never drop cruise on pause bars;
      - Any structural breakdown (`dec_rail | hard_reset`) from `O1..O3` emits `STATE_O4_DECAY_EXIT_WARN`
        (`DECAY_RAIL_BREAK`) on the breakdown bar before resetting to `O0_IDLE`.
    """
    n = len(valid_ok)
    state = np.zeros(n, dtype=np.int8)
    decay_kind = np.zeros(n, dtype=np.int8)
    orbit_age = np.zeros(n, dtype=np.int32)
    pocket_touch_cnt = np.zeros(n, dtype=np.int32)

    cur_st = STATE_O0_IDLE
    c_ign = 0
    c_cru = 0
    age = 0
    pkt_cnt = 0

    for t in range(n):
        if not valid_ok[t]:
            cur_st = STATE_O0_IDLE
            c_ign = 0
            c_cru = 0
            age = 0
            pkt_cnt = 0
            continue

        c_ign = (c_ign + 1) if ign_ent[t] else 0
        c_cru = (c_cru + 1) if cru_ent[t] else 0

        if cur_st == STATE_O0_IDLE:
            if c_cru >= CONFIRM_BARS:
                cur_st = STATE_O2_PARALLEL_CRUISE
                age = 1
                pkt_cnt = 0
            elif c_ign >= CONFIRM_BARS:
                cur_st = STATE_O1_IGNITION_EXPAND
                age = 1
                pkt_cnt = 0
        elif cur_st in (STATE_O1_IGNITION_EXPAND, STATE_O2_PARALLEL_CRUISE, STATE_O3_POCKET_HOLD):
            if dec_rail[t] or hard_reset[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_RAIL_BREAK
                age += 1
            elif cur_st == STATE_O3_POCKET_HOLD:
                if pkt_resume[t] and cru_hld[t]:
                    cur_st = STATE_O2_PARALLEL_CRUISE
                    age += 1
                elif pkt_hld[t]:
                    cur_st = STATE_O3_POCKET_HOLD
                    age += 1
                else:
                    cur_st = STATE_O4_DECAY_EXIT_WARN
                    decay_kind[t] = DECAY_RAIL_BREAK
                    age += 1
            else:
                if cru_ent[t] or (cur_st == STATE_O2_PARALLEL_CRUISE and cru_hld[t] and not pkt_hld[t]):
                    cur_st = STATE_O2_PARALLEL_CRUISE
                    age += 1
                elif cru_hld[t] and not pkt_hld[t]:
                    cur_st = STATE_O2_PARALLEL_CRUISE if c_cru >= 1 else STATE_O1_IGNITION_EXPAND
                    age += 1
                elif pkt_hld[t]:
                    cur_st = STATE_O3_POCKET_HOLD
                    age += 1
                    pkt_cnt += 1
                else:
                    cur_st = STATE_O0_IDLE
                    age = 0
                    pkt_cnt = 0
        else:
            # Currently in STATE_O4_DECAY_EXIT_WARN
            if hard_reset[t]:
                cur_st = STATE_O0_IDLE
                age = 0
                pkt_cnt = 0
            elif c_cru >= CONFIRM_BARS:
                cur_st = STATE_O2_PARALLEL_CRUISE
                age += 1
            elif dec_rail[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_RAIL_BREAK
                age += 1
            elif pkt_hld[t]:
                cur_st = STATE_O3_POCKET_HOLD
                age += 1
            else:
                cur_st = STATE_O0_IDLE
                age = 0
                pkt_cnt = 0

        state[t] = cur_st
        orbit_age[t] = age
        pocket_touch_cnt[t] = pkt_cnt

    return state, decay_kind, orbit_age, pocket_touch_cnt


def precompute_ma2035_orbit_v2_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    pair: Tuple[int, int] = (20, 35),
    params: Orbit2035Params = Orbit2035Params(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_sfsm_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    pf, ps = int(pair[0]), int(pair[1])
    if pf < 6 or ps <= pf:
        raise ValueError(f"Expected 6 <= p_f < p_s, got {pair}")

    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    p_bar = math.sqrt(float(pf) * float(ps))
    kappa = intrinsic_lever_arm(pf, ps)
    h_step = max(3, int(math.floor(0.12 * p_bar)))
    w_ded = max(3, int(math.floor(0.15 * float(pf))))
    l_orb = max(10, int(math.floor(0.40 * float(ps))))
    l_ign = max(5, int(math.floor(0.25 * float(pf))))
    start_t = max(ps - 1 + h_step, ps - 1 + l_orb, ATR_PERIOD)

    if n <= start_t + 2:
        empty_f = np.full(n, np.nan, dtype=np.float64)
        empty_b = np.zeros(n, dtype=bool)
        empty_i8 = np.zeros(n, dtype=np.int8)
        empty_i32 = np.zeros(n, dtype=np.int32)
        by_form: Dict[str, Any] = {
            fm: {
                sgn: {
                    "state": empty_i8.copy(),
                    "active": empty_b.copy(),
                    "is_cruise": empty_b.copy(),
                    "is_pocket": empty_b.copy(),
                    "is_decay_warn": empty_b.copy(),
                    "decay_kind": empty_i8.copy(),
                    "decay_pulse": empty_b.copy(),
                    "rail_break_pulse": empty_b.copy(),
                    "climax_stall_flag": empty_b.copy(),
                    "climax_stall_pulse": empty_b.copy(),
                    "dc_f": empty_f.copy(),
                    "dc_s": empty_f.copy(),
                    "orbit_age": empty_i32.copy(),
                    "pocket_touch_cnt": empty_i32.copy(),
                }
                for sgn in (1, -1)
            }
            for fm in ORBIT_FORMULATIONS
        }
        return {
            "version": VERSION_V2,
            "n": int(n),
            "pair": (pf, ps),
            "kappa": kappa,
            "h_step": h_step,
            "w_ded": w_ded,
            "l_orb": l_orb,
            "l_ign": l_ign,
            "start_t": start_t,
            "params": params,
            "p0": float(c_arr[0]) if n > 0 else 0.0,
            "o_rel": empty_f,
            "h_rel": empty_f,
            "l_rel": empty_f,
            "c_rel": empty_f,
            "valid_bar": empty_b,
            "atr14": empty_f,
            "ma_f_rel": empty_f,
            "ma_s_rel": empty_f,
            "g_raw_pos": empty_f,
            "g_iso_pos": empty_f,
            "dg_iso_pos": empty_f,
            "uf_pos": empty_f,
            "us_pos": empty_f,
            "uef_pos": empty_f,
            "ues_pos": empty_f,
            "zhf_pos": empty_f,
            "zhs_pos": empty_f,
            "er_f": empty_f,
            "er_s": empty_f,
            "cross_cnt": empty_i32,
            "formulations": by_form,
            "prim_ctx": shared_prim_ctx,
            "sfsm_ctx": shared_sfsm_ctx,
        }

    p0 = float(c_arr[0])
    o_rel = o_arr - p0
    h_rel = h_arr - p0
    l_rel = l_arr - p0
    c_rel = c_arr - p0

    atr14 = compute_atr14(h_rel, l_rel, c_rel, period=ATR_PERIOD)
    ma_f = compute_sma(c_rel, pf)
    ma_s = compute_sma(c_rel, ps)
    ema_f = compute_ema_causal(c_rel, pf)
    ema_s = compute_ema_causal(c_rel, ps)

    ded_mean = compute_sma(c_rel, w_ded)
    ded_f = _shifted_deduction(ded_mean, pf, w_ded)
    ded_s = _shifted_deduction(ded_mean, ps, w_ded)

    ma_f_lag = np.r_[np.full(h_step, np.nan), ma_f[:-h_step]]
    ma_s_lag = np.r_[np.full(h_step, np.nan), ma_s[:-h_step]]
    ema_f_lag = np.r_[np.full(h_step, np.nan), ema_f[:-h_step]]
    ema_s_lag = np.r_[np.full(h_step, np.nan), ema_s[:-h_step]]

    idx_ok = np.arange(n) >= start_t
    valid_bar = (
        idx_ok
        & np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(ma_f)
        & np.isfinite(ma_s)
        & np.isfinite(ma_f_lag)
        & np.isfinite(ma_s_lag)
        & np.isfinite(ema_f)
        & np.isfinite(ema_s)
        & np.isfinite(ema_f_lag)
        & np.isfinite(ema_s_lag)
        & np.isfinite(ded_f)
        & np.isfinite(ded_s)
    )

    atr_safe = np.where(valid_bar, atr14, np.nan)
    spf, sps = math.sqrt(float(pf)), math.sqrt(float(ps))
    with np.errstate(divide="ignore", invalid="ignore"):
        g_raw_pos = (ma_f - ma_s) / atr_safe
        g_iso_pos = g_raw_pos / kappa
        g_iso_lag = np.r_[
            np.full(h_step, np.nan),
            ((ma_f - ma_s) / np.where(atr14 > 0.0, atr14, np.nan) / kappa)[:-h_step],
        ]
        dg_iso_pos = np.where(valid_bar & np.isfinite(g_iso_lag), g_iso_pos - g_iso_lag, np.nan)

        uf_pos = spf * (ma_f - ma_f_lag) / (float(h_step) * atr_safe)
        us_pos = sps * (ma_s - ma_s_lag) / (float(h_step) * atr_safe)
        uef_pos = spf * (ema_f - ema_f_lag) / (float(h_step) * atr_safe)
        ues_pos = sps * (ema_s - ema_s_lag) / (float(h_step) * atr_safe)

        zhf_pos = (c_rel - ded_f) / (spf * atr_safe)
        zhs_pos = (c_rel - ded_s) / (sps * atr_safe)

    er_f, er_s, cross_cnt = _trajectory_linearity_and_crosses(ma_f, ma_s, ps, l_orb)

    if shared_prim_ctx is None:
        prim_ctx = precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=(pf, ps))
    else:
        prim_ctx = shared_prim_ctx
        ensure_period(prim_ctx, pf)
        ensure_period(prim_ctx, ps)
    line_s = scan_ma_line(prim_ctx, ps)
    arc_s = scan_ma_arc(prim_ctx, ps)

    if shared_sfsm_ctx is None:
        sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(ps,))
    else:
        sfsm_ctx = shared_sfsm_ctx
        if ps not in sfsm_ctx.get("periods", ()):
            sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(ps,))
    s_fsm_s = scan_single_ma_s_fsm(sfsm_ctx, ps)

    valid_full = valid_bar & np.isfinite(dg_iso_pos) & np.isfinite(er_f) & np.isfinite(er_s)

    by_form = {fm: {} for fm in ORBIT_FORMULATIONS}
    for sgn in (1, -1):
        sf = float(sgn)
        uf = sf * uf_pos
        us = sf * us_pos
        uef = sf * uef_pos
        ues = sf * ues_pos
        gi = sf * g_iso_pos
        dgi = sf * dg_iso_pos
        zhf = sf * zhf_pos
        zhs = sf * zhs_pos

        s_c = sf * c_rel
        s_o = sf * o_rel
        s_mf = sf * ma_f
        s_ms = sf * ma_s
        s_ext = l_rel if sgn == 1 else (-h_rel)

        with np.errstate(divide="ignore", invalid="ignore"):
            dc_f = (s_c - s_mf) / atr_safe
            dc_s = (s_c - s_ms) / atr_safe
            dprobe_f = (s_ext - s_mf) / atr_safe
            dc_f_lag1 = np.r_[np.nan, dc_f[:-1]]
            ddc_f1 = dc_f - dc_f_lag1
            vel_ratio = uf / np.maximum(us, 0.15)

        eta_s = compute_sma((s_c > s_ms).astype(np.float64), l_orb)
        eta_f = compute_sma((s_c > s_mf).astype(np.float64), l_ign)
        v_ok = valid_full & np.isfinite(eta_s) & np.isfinite(eta_f)

        ign_ent = (
            v_ok
            & (gi > 0.0)
            & (dgi > 0.02)
            & (uf > us)
            & (us > 0.05)
            & (uef >= 0.15)
            & (dc_f > 0.0)
            & (eta_f >= 0.80)
            & (eta_s >= 0.65)
        )
        pkt_hld = (
            v_ok
            & (gi >= -0.22)
            & (us > 0.04)
            & (ues > 0.04)
            & (eta_s >= 0.70)
            & (dc_s > -0.65)
            & ((dprobe_f <= 0.10) | (uf <= 0.18) | (gi < params.g_iso_cruise_min))
        )
        pkt_resume = v_ok & (dc_f > 0.15) & (uf > 0.15) & (gi > 0.08)

        dec_rail = v_ok & (
            ((dc_f < -0.10) & (uf <= 0.0) & (dgi < -0.04))
            | ((dc_s < -0.25) & (uf < us))
        )
        raw_climax = v_ok & (dc_s >= params.climax_dist_s) & ((s_c < s_o) | (ddc_f1 <= -0.70))
        hard_reset = (~v_ok) | (gi < -0.22) | (us <= -0.05) | (dc_s <= -0.85) | (eta_s < 0.55)

        if sgn == 1:
            s35_struct = (
                line_s["line_up"]
                | arc_s["arc_to_line_up"]
                | arc_s["rev_arc_up"]
                | (s_fsm_s[1]["state"] >= STATE_S2_DECEL_ARC1)
            )
        else:
            s35_struct = (
                line_s["line_dn"]
                | arc_s["arc_to_line_dn"]
                | arc_s["rev_arc_dn"]
                | (s_fsm_s[-1]["state"] >= STATE_S2_DECEL_ARC1)
            )

        f1_cru_ent = (
            v_ok
            & (gi >= params.g_iso_cruise_min)
            & (eta_s >= params.eta_outer_min)
            & (uf >= params.u_fast_min)
            & (us >= params.u_slow_min)
            & (uef >= 0.18)
            & (ues >= 0.12)
            & (dc_s > 0.0)
        )
        f1_cru_hld = (
            v_ok
            & (gi > 0.05)
            & (eta_s >= 0.78)
            & (uf > 0.03)
            & (us > 0.05)
            & (ues > 0.05)
            & (dc_s > -0.15)
        )

        f2_cru_ent = (
            v_ok
            & (gi >= params.g_iso_cruise_min)
            & (eta_s >= params.eta_outer_min)
            & (er_f >= 0.78)
            & (er_s >= 0.78)
            & (cross_cnt == 0)
            & (uf >= 0.18)
            & (us >= 0.15)
            & (vel_ratio >= 0.25)
            & (vel_ratio <= 2.50)
            & (zhf > -0.10)
            & (zhs > 0.0)
            & (dc_s > 0.0)
        )
        f2_cru_hld = (
            v_ok
            & (gi > 0.05)
            & (eta_s >= 0.78)
            & (er_s >= 0.70)
            & (cross_cnt <= 1)
            & (uf > 0.0)
            & (us > 0.05)
            & (dc_s > -0.15)
        )

        f3_cru_ent = f1_cru_ent & s35_struct
        f3_cru_hld = f1_cru_hld & (s35_struct | (er_s >= 0.78))
        f3_ign_ent = ign_ent & s35_struct

        spec_map = {
            "F1_IsoRibbon_EchoFreeOrbit": (ign_ent, f1_cru_ent, f1_cru_hld),
            "F2_LinearParallel_Channel": (ign_ent & (cross_cnt <= 1), f2_cru_ent, f2_cru_hld),
            "F3_Coupled35_DualModeOrbit": (f3_ign_ent, f3_cru_ent, f3_cru_hld),
        }
        for fm_name, (i_ent, c_ent, c_hld) in spec_map.items():
            st_arr, dk_arr, age_arr, pcnt_arr = _run_orbit_fsm_loop_v2(
                v_ok, i_ent, c_ent, c_hld, pkt_hld, pkt_resume, dec_rail, hard_reset
            )
            act_arr = (
                (st_arr == STATE_O1_IGNITION_EXPAND)
                | (st_arr == STATE_O2_PARALLEL_CRUISE)
                | (st_arr == STATE_O3_POCKET_HOLD)
            )
            dec_arr = st_arr == STATE_O4_DECAY_EXIT_WARN
            prev_dec = np.r_[False, dec_arr[:-1]]
            rb_pulse = dec_arr & (~prev_dec)

            c_flag = act_arr & raw_climax
            prev_cf = np.r_[False, c_flag[:-1]]
            c_pulse = c_flag & (~prev_cf)

            by_form[fm_name][sgn] = {
                "state": st_arr,
                "active": act_arr,
                "is_cruise": st_arr == STATE_O2_PARALLEL_CRUISE,
                "is_pocket": st_arr == STATE_O3_POCKET_HOLD,
                "is_decay_warn": dec_arr,
                "decay_kind": dk_arr,
                "decay_pulse": rb_pulse,
                "rail_break_pulse": rb_pulse,
                "climax_stall_flag": c_flag,
                "climax_stall_pulse": c_pulse,
                "dc_f": dc_f,
                "dc_s": dc_s,
                "orbit_age": age_arr,
                "pocket_touch_cnt": pcnt_arr,
            }

    return {
        "version": VERSION_V2,
        "n": int(n),
        "pair": (pf, ps),
        "kappa": kappa,
        "h_step": h_step,
        "w_ded": w_ded,
        "l_orb": l_orb,
        "l_ign": l_ign,
        "start_t": start_t,
        "params": params,
        "p0": p0,
        "o_rel": o_rel,
        "h_rel": h_rel,
        "l_rel": l_rel,
        "c_rel": c_rel,
        "valid_bar": valid_full,
        "atr14": atr14,
        "ma_f_rel": ma_f,
        "ma_s_rel": ma_s,
        "g_raw_pos": g_raw_pos,
        "g_iso_pos": g_iso_pos,
        "dg_iso_pos": dg_iso_pos,
        "uf_pos": uf_pos,
        "us_pos": us_pos,
        "uef_pos": uef_pos,
        "ues_pos": ues_pos,
        "zhf_pos": zhf_pos,
        "zhs_pos": zhs_pos,
        "er_f": er_f,
        "er_s": er_s,
        "cross_cnt": cross_cnt,
        "formulations": by_form,
        "prim_ctx": prim_ctx,
        "sfsm_ctx": sfsm_ctx,
    }


def scan_ma2035_orbit_v2_for_side(
    ctx: Dict[str, Any], side: int, *, formulation: str = "F2_LinearParallel_Channel"
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in ORBIT_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return ctx["formulations"][formulation][side]


def evaluate_bar_ma2035_orbit_v2(
    ctx: Dict[str, Any], t: int, side: int, *, formulation: str = "F2_LinearParallel_Channel"
) -> Dict[str, Any]:
    res = scan_ma2035_orbit_v2_for_side(ctx, side, formulation=formulation)
    st = int(res["state"][t])
    sf = float(side)
    return {
        "state": st,
        "state_name": ORBIT_STATE_NAMES[st],
        "active": bool(res["active"][t]),
        "is_cruise": bool(res["is_cruise"][t]),
        "is_pocket": bool(res["is_pocket"][t]),
        "is_decay_warn": bool(res["is_decay_warn"][t]),
        "rail_break_pulse": bool(res["rail_break_pulse"][t]),
        "climax_stall_flag": bool(res["climax_stall_flag"][t]),
        "climax_stall_pulse": bool(res["climax_stall_pulse"][t]),
        "decay_kind": int(res["decay_kind"][t]),
        "orbit_age": int(res["orbit_age"][t]),
        "g_iso": float(sf * ctx["g_iso_pos"][t]) if np.isfinite(ctx["g_iso_pos"][t]) else 0.0,
        "uf": float(sf * ctx["uf_pos"][t]) if np.isfinite(ctx["uf_pos"][t]) else 0.0,
        "us": float(sf * ctx["us_pos"][t]) if np.isfinite(ctx["us_pos"][t]) else 0.0,
    }


def precompute_four_layer_stack_v2_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    orbit_params: Orbit2035Params = Orbit2035Params(),
) -> Dict[str, Any]:
    """Precompute ZPJ's 4-layer composable trend regime stack (`v2`):
      1) `(50, 60)` narrow floor (`twin_ma_floor_fsm/v1` + linear micro-kiss continuity under active `20-35`)
      2) `(120, 168)` narrow floor (`twin_ma_floor_fsm/v1`)
      3) `MA35` vs `(50, 60)` dual mode (`REL35_ORBIT_WITH_5060` vs `REL35_SCURVE_ON_5060`)
      4) `(20, 35)` parallel orbit (`ma2035_orbit_v2`)
    """
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    prim_ctx = precompute_ma_primitives_context(
        o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 50, 60, 120, 168)
    )
    sfsm_ctx = precompute_s_fsm_context(
        o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 60)
    )

    orb2035_ctx = precompute_ma2035_orbit_v2_context(
        o_arr,
        h_arr,
        l_arr,
        c_arr,
        pair=(20, 35),
        params=orbit_params,
        shared_prim_ctx=prim_ctx,
        shared_sfsm_ctx=sfsm_ctx,
    )
    fl5060_ctx = precompute_twin_floor_context(
        o_arr, h_arr, l_arr, c_arr, pair=(50, 60), shared_prim_ctx=prim_ctx
    )
    fl120168_ctx = precompute_twin_floor_context(
        o_arr, h_arr, l_arr, c_arr, pair=(120, 168), shared_prim_ctx=prim_ctx
    )

    kappa_35_50 = intrinsic_lever_arm(35, 50)
    atr14 = orb2035_ctx["atr14"]
    ma35 = orb2035_ctx["ma_s_rel"]
    ma50 = fl5060_ctx["ma_a_rel"]
    with np.errstate(divide="ignore", invalid="ignore"):
        g3550_iso_pos = ((ma35 - ma50) / np.where(atr14 > 0.0, atr14, np.nan)) / kappa_35_50
    er35 = orb2035_ctx["er_s"]
    u35_pos = orb2035_ctx["us_pos"]
    s35_scan = scan_single_ma_s_fsm(sfsm_ctx, 35)

    floor_form_pair_map = {
        "F1_IsoRibbon_EchoFreeOrbit": "F1_IsoLever_EchoFreeFloor",
        "F2_LinearParallel_Channel": "F2_SlenderTube_ZeroBraid",
        "F3_Coupled35_DualModeOrbit": "F1_IsoLever_EchoFreeFloor",
    }

    stack_by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {}
    for orb_fm in ORBIT_FORMULATIONS:
        fl_fm = floor_form_pair_map[orb_fm]
        mnt35_5060 = mount_single_ma_carrier(fl5060_ctx, carrier_p=35, formulation=fl_fm)
        stack_by_form[orb_fm] = {}

        for sgn in (1, -1):
            sf = float(sgn)
            orb_d = orb2035_ctx["formulations"][orb_fm][sgn]
            f50_s = fl5060_ctx["formulations"][fl_fm][sgn]
            f50_o = fl5060_ctx["formulations"][fl_fm][-sgn]
            f120_s = fl120168_ctx["formulations"][fl_fm][sgn]
            f120_o = fl120168_ctx["formulations"][fl_fm][-sgn]
            m35_s = mnt35_5060[sgn]

            act_2035 = orb_d["active"]
            dec_2035 = orb_d["is_decay_warn"]
            act_5060_raw = f50_s["active"]
            fade_5060 = f50_s["state"] == STATE_S4_LATE_FADE
            act_120168 = f120_s["active"]
            opp_narrow = f50_o["active"] | f120_o["active"]

            # Narrow 50/60 linear micro-kiss bridge when 20-35 orbit is genuinely active (S-0756 8237..8249)
            g50_iso = sf * fl5060_ctx["g_iso_pos"]
            ua50 = sf * fl5060_ctx["ua_pos"]
            ub60 = sf * fl5060_ctx["ub_pos"]
            er50 = fl5060_ctx["er_a"]
            er60 = fl5060_ctx["er_b"]
            act_5060_bridge = (
                act_2035
                & fl5060_ctx["valid_bar"]
                & (~f50_o["active"])
                & np.isfinite(g50_iso)
                & (g50_iso >= -0.15)
                & np.isfinite(er50)
                & (er50 >= 0.85)
                & np.isfinite(er60)
                & (er60 >= 0.85)
                & np.isfinite(ua50)
                & (ua50 >= 0.18)
                & np.isfinite(ub60)
                & (ub60 >= 0.15)
            )
            act_5060 = act_5060_raw | act_5060_bridge

            g3550_iso = sf * g3550_iso_pos
            u35 = sf * u35_pos
            is_35_orbit = (
                act_5060
                & np.isfinite(g3550_iso)
                & (g3550_iso >= 0.15)
                & (u35 > 0.12)
                & np.isfinite(er35)
                & (er35 >= 0.75)
            )
            is_35_scurve = (
                act_5060
                & (~is_35_orbit)
                & (
                    (s35_scan[sgn]["state"] >= STATE_S2_DECEL_ARC1)
                    | (m35_s["carrier_state"] == CARRIER_C2_CUSHION_HOLD)
                )
            )
            rel35_mode = np.zeros(n, dtype=np.int8)
            rel35_mode[is_35_scurve] = REL35_SCURVE_ON_5060
            rel35_mode[is_35_orbit] = REL35_ORBIT_WITH_5060
            has_35_link = rel35_mode > 0
            floor_5060_ok = act_5060 & has_35_link

            tier = np.zeros(n, dtype=np.int8)

            # T4: Floor active without 20-35 orbit (and no opposite floor)
            m_t4 = (~opp_narrow) & (~act_2035) & (~dec_2035) & (act_5060_raw | act_120168)
            tier[m_t4] = STK_T4_FLOOR_WITHOUT_2035

            # T1: Early 20-35 orbit lead before contiguous 50/60+35 floor activates
            m_t1 = (~opp_narrow) & act_2035 & (~floor_5060_ok)
            tier[m_t1] = STK_T1_EARLY_2035_ONLY

            # T2: Single Narrow-Floor Orbit (20-35 + contiguous 50/60+35 floor active, 120/168 not active)
            m_t2 = (~opp_narrow) & act_2035 & floor_5060_ok & (~act_120168)
            tier[m_t2] = STK_T2_SINGLE_FLOOR_ORBIT

            # T3: Dual Narrow-Floor Grand Orbit (20-35 orbit + 50/60+35 + 120/168 both active)
            m_t3 = (~opp_narrow) & act_2035 & floor_5060_ok & act_120168
            tier[m_t3] = STK_T3_DUAL_FLOOR_ORBIT

            # T5: Structural Rail-Break Exit Warning (or 50/60 S4 late-fade when 20-35 decays)
            m_t5 = (~opp_narrow) & (dec_2035 | (fade_5060 & dec_2035))
            tier[m_t5] = STK_T5_DECAY_EXIT_WARN

            # T6: Conflict against opposite narrow floor (50/60 or 120/168)
            tier[opp_narrow] = STK_T6_CONFLICT_COUNTER_FLOOR

            is_stacked = (tier == STK_T2_SINGLE_FLOOR_ORBIT) | (tier == STK_T3_DUAL_FLOOR_ORBIT)
            exit_warn = dec_2035 & (act_5060 | act_120168 | fade_5060 | np.r_[False, act_2035[:-1]])
            prev_ew = np.r_[False, exit_warn[:-1]]

            stack_by_form[orb_fm][sgn] = {
                "stack_tier": tier,
                "is_stacked_trend": is_stacked,
                "is_any_orbit_trend": is_stacked | (tier == STK_T1_EARLY_2035_ONLY),
                "rel35_mode": rel35_mode,
                "act_2035": act_2035,
                "dec_2035": dec_2035,
                "rail_break_pulse": orb_d["rail_break_pulse"],
                "climax_stall_flag": orb_d["climax_stall_flag"],
                "climax_stall_pulse": orb_d["climax_stall_pulse"],
                "act_5060": act_5060,
                "act_5060_raw": act_5060_raw,
                "act_120168": act_120168,
                "opp_narrow_floor": opp_narrow,
                "exit_warn": exit_warn,
                "exit_warn_pulse": exit_warn & (~prev_ew),
            }

    return {
        "version": VERSION_V2,
        "n": int(n),
        "orb2035_ctx": orb2035_ctx,
        "fl5060_ctx": fl5060_ctx,
        "fl120168_ctx": fl120168_ctx,
        "prim_ctx": prim_ctx,
        "sfsm_ctx": sfsm_ctx,
        "stack_by_form": stack_by_form,
    }


def scan_four_layer_stack_v2_for_side(
    stack_ctx: Dict[str, Any], side: int, *, formulation: str = "F2_LinearParallel_Channel"
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in ORBIT_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return stack_ctx["stack_by_form"][formulation][side]


def evaluate_bar_four_layer_stack_v2(
    stack_ctx: Dict[str, Any], t: int, side: int, *, formulation: str = "F2_LinearParallel_Channel"
) -> Dict[str, Any]:
    d = scan_four_layer_stack_v2_for_side(stack_ctx, side, formulation=formulation)
    tr = int(d["stack_tier"][t])
    rm = int(d["rel35_mode"][t])
    return {
        "stack_tier": tr,
        "stack_tier_name": STACK_TIER_NAMES[tr],
        "is_stacked_trend": bool(d["is_stacked_trend"][t]),
        "is_any_orbit_trend": bool(d["is_any_orbit_trend"][t]),
        "rel35_mode": rm,
        "rel35_mode_name": REL35_MODE_NAMES[rm],
        "act_2035": bool(d["act_2035"][t]),
        "dec_2035": bool(d["dec_2035"][t]),
        "rail_break_pulse": bool(d["rail_break_pulse"][t]),
        "climax_stall_flag": bool(d["climax_stall_flag"][t]),
        "act_5060": bool(d["act_5060"][t]),
        "act_120168": bool(d["act_120168"][t]),
        "opp_narrow_floor": bool(d["opp_narrow_floor"][t]),
        "exit_warn_pulse": bool(d["exit_warn_pulse"][t]),
    }


def make_regime_gate_v2(
    *,
    mode: str = "stacked_t2_t3",
    formulation: str = "F2_LinearParallel_Channel",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    """Return a thin `REGIME_FN(bars, bar_index, side) -> bool` adapter (`v2`)."""
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        sctx = cache.get(key)
        if sctx is None:
            cache.clear()
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
            cache[key] = sctx
        d = sctx["stack_by_form"][formulation][side]
        if mode == "any_orbit_t1_t3":
            return bool(d["is_any_orbit_trend"][bar_index])
        if mode == "dual_floor_t3":
            return int(d["stack_tier"][bar_index]) == STK_T3_DUAL_FLOOR_ORBIT
        if mode == "no_counter_floor":
            return not bool(d["opp_narrow_floor"][bar_index])
        return bool(d["is_stacked_trend"][bar_index])

    return _gate


REGIME_FN_V2 = make_regime_gate_v2()

__all__ = [
    "CONFIRM_BARS",
    "DECAY_CLIMAX_STALL",
    "DECAY_NONE",
    "DECAY_RAIL_BREAK",
    "ORBIT_FORMULATIONS",
    "ORBIT_STATE_NAMES",
    "REGIME_FN_V2",
    "REL35_MODE_NAMES",
    "REL35_NONE",
    "REL35_ORBIT_WITH_5060",
    "REL35_SCURVE_ON_5060",
    "STACK_TIER_NAMES",
    "STATE_O0_IDLE",
    "STATE_O1_IGNITION_EXPAND",
    "STATE_O2_PARALLEL_CRUISE",
    "STATE_O3_POCKET_HOLD",
    "STATE_O4_DECAY_EXIT_WARN",
    "STK_T0_NEUTRAL_CHOP",
    "STK_T1_EARLY_2035_ONLY",
    "STK_T2_SINGLE_FLOOR_ORBIT",
    "STK_T3_DUAL_FLOOR_ORBIT",
    "STK_T4_FLOOR_WITHOUT_2035",
    "STK_T5_DECAY_EXIT_WARN",
    "STK_T6_CONFLICT_COUNTER_FLOOR",
    "VERSION_V2",
    "Orbit2035Params",
    "evaluate_bar_four_layer_stack_v2",
    "evaluate_bar_ma2035_orbit_v2",
    "intrinsic_lever_arm",
    "make_regime_gate_v2",
    "precompute_four_layer_stack_v2_context",
    "precompute_ma2035_orbit_v2_context",
    "scan_four_layer_stack_v2_for_side",
    "scan_ma2035_orbit_v2_for_side",
]
