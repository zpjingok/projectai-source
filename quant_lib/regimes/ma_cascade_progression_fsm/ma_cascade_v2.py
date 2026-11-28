r"""Thin Modular Lifecycle Orchestrator `ma_cascade_v2` (`D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80`).

Preserves `ma_cascade_v1.py` (`SHA12 = bffe6d3a7372`) untouched per `AGENTS.md` Rule 6.
Composes 4 independent, reusable atomic regime state machines over a single shared `ma_primitives` `pctx`
(zero duplicate SMA/ATR computation, zero hardcoded cross-TF pairs, zero calendar-time parameters):
  1. `box_ma_comp_v1` (Lamp 1 — Genesis A: Multi-MA Ribbon Compression & Confirmed Box-Edge Breakout,
     suppressing internal `T1` chop bounces while trapped inside `BC1_ACTIVE_COIL`);
  2. `staircase_comb_v1` (Lamp 2 — Genesis C: Causal Dow `HH-HL` Staircase Progressive MA Combing,
     eliminating pullback flicker on `MO2612-C-6000 3m 09:33~11:03`);
  3. `wave1_deduction_v1` (Lamp 3 — Genesis-Agnostic Wave-1 Laminar Efficiency & Exact Closed-Form
     10-Bar SMA Deduction Safety Margin `C_crit`, blocking weak choppy `SN 3m 09:00` while arming
     `SN 3m 22:27` & `LC 60m 10-16` first pullbacks before `50/60` crosses);
  4. `ma60120_bridge_v1` (Lamp 4 — `T2.5` `MA60-MA120` Fan Corridor Relay Bridge without narrow-gap
     upper cap, filling the 44-bar lag chasm between `50/60` and `120/168`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    BC2_BOX_BREAKOUT,
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.consolidation_breakout_fsm.v1 import (
    STATE_C1_CONSOLIDATION,
    STATE_C2_POST_CONS_DEPARTURE,
    scan_consolidation_fsm,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    STK_T1_EARLY_2035_ONLY,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T4_FLOOR_WITHOUT_2035,
    intrinsic_lever_arm,
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma60120_corridor_bridge_fsm.ma60120_bridge_v1 import (
    precompute_ma60120_bridge_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v1 import (
    _compute_scale_invariant_sweeps,
    _rolling_any_past,
)
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    PS3_DEEP_SHRINK,
    scan_ma_puff_shrink_for_side,
)
from quant_lib.regimes.staircase_ma_combing_fsm.staircase_comb_v1 import (
    precompute_staircase_comb_context,
)
from quant_lib.regimes.wave1_deduction_arm_fsm.wave1_deduction_v1 import (
    precompute_wave1_deduction_context,
)

VERSION_V2 = "2.0.0-modular-4lamps-ma-cascade-fsm"

CSV2_0_IDLE_OR_CHOP = 0
CSV2_1_GENESIS_BUILD = 1
CSV2_2_PREORBIT_OR_STAIR_ARMED = 2
CSV2_3_EARLY_T1_ORBIT_LEAD = 3
CSV2_4_FLOOR_5060_T2 = 4
CSV2_5_BRIDGE_60120_T25 = 5
CSV2_6_GRAND_120168_T3 = 6
CSV2_7_SQUAT_FLOOR_RESUME_CS6 = 7

CASC_V2_STATE_NAMES: Dict[int, str] = {
    CSV2_0_IDLE_OR_CHOP: "CSV2_0_IDLE_OR_CHOP",
    CSV2_1_GENESIS_BUILD: "CSV2_1_GENESIS_BUILD",
    CSV2_2_PREORBIT_OR_STAIR_ARMED: "CSV2_2_PREORBIT_OR_STAIR_ARMED",
    CSV2_3_EARLY_T1_ORBIT_LEAD: "CSV2_3_EARLY_T1_ORBIT_LEAD",
    CSV2_4_FLOOR_5060_T2: "CSV2_4_FLOOR_5060_T2",
    CSV2_5_BRIDGE_60120_T25: "CSV2_5_BRIDGE_60120_T25",
    CSV2_6_GRAND_120168_T3: "CSV2_6_GRAND_120168_T3",
    CSV2_7_SQUAT_FLOOR_RESUME_CS6: "CSV2_7_SQUAT_FLOOR_RESUME_CS6",
}

# Tri-Genesis bit flags (bitmask 0..7)
GEN_BIT_BOX_COMP = 1      # Lamp 1: Multi-MA compressed box breakout
GEN_BIT_SWEEP_ARC = 2     # Lamp B: Turtle-Soup sweep / MA reversal arc
GEN_BIT_STAIRCASE = 4     # Lamp 2: Dow HH-HL progressive MA combing

CASCADE_V2_FORMULATIONS: Tuple[str, ...] = (
    "F1_TriGenesis_Relay",
    "F2_TriGenesis_FluxAndBridge",
    "F3_StrictRope_TwoHL_DeepBridge",
)

CASCADE_V2_ABLATIONS: Tuple[str, ...] = (
    "Abl_NoBoxComp",
    "Abl_NoStaircase",
    "Abl_NoWave1Ded",
    "Abl_NoBridge60120",
)


@dataclass(frozen=True)
class CascadeV2Params:
    """Dimensionless orchestration parameters (`D-75`)."""

    gen_memory_bars: int = 65
    fast_memory_bars: int = 28
    orbit_squat_memory_bars: int = 45
    t1_max_orbit_age: int = 24
    fresh_max_orbit_age: int = 30
    stack_formulation: str = "F2_LinearParallel_Channel"


def _orchestrate_side_v2(
    *,
    fm: str,
    params: CascadeV2Params,
    use_box_comp: bool,
    use_staircase: bool,
    use_wave1_ded: bool,
    use_bridge_60120: bool,
    valid_bar: np.ndarray,
    stack_d: Dict[str, np.ndarray],
    opp_act_2035: np.ndarray,
    orb_d: Dict[str, np.ndarray],
    in_unbroken_coil: np.ndarray,
    box_brk_raw: np.ndarray,
    legacy_cons_raw: np.ndarray,
    gen_sweep_raw: np.ndarray,
    gen_rarc_raw: np.ndarray,
    gen_a2l_raw: np.ndarray,
    stair_d: Dict[str, np.ndarray],
    w1_d: Dict[str, np.ndarray],
    br_d: Dict[str, np.ndarray],
    c_above_20: np.ndarray,
    c_above_50_buf: np.ndarray,
    g5_10: np.ndarray,
    g10_20: np.ndarray,
    g20_35: np.ndarray,
    dg10_2: np.ndarray,
    u5: np.ndarray,
    u10: np.ndarray,
    u20: np.ndarray,
    u35: np.ndarray,
    u50: np.ndarray,
    u120: np.ndarray,
    da_50_60: np.ndarray,
    puff10_ps: np.ndarray,
    puff10_nconf: np.ndarray,
) -> Dict[str, np.ndarray]:
    n = len(valid_bar)
    tier = stack_d["stack_tier"]
    opp_floor = stack_d["opp_narrow_floor"]
    orb_age = orb_d["orbit_age"]

    w1_armed = w1_d["is_preorbit_armed"] if use_wave1_ded else np.zeros(n, dtype=bool)
    w1_weak = w1_d["is_weak_impulse"] if use_wave1_ded else np.zeros(n, dtype=bool)
    stair_act = stair_d["is_staircase_active"] if use_staircase else np.zeros(n, dtype=bool)
    stair_pb = stair_d["is_hl_pullback_hold"] if use_staircase else np.zeros(n, dtype=bool)
    br_act = br_d["is_bridge_active"] if use_bridge_60120 else np.zeros(n, dtype=bool)
    br_hold = br_d["is_fan_cruise_or_hold"] if use_bridge_60120 else np.zeros(n, dtype=bool)

    # Strict active unbroken box veto: while BC1_ACTIVE_COIL is active (price has NOT broken out of the
    # MA-compressed sideways box), internal bounces are chop oscillations and cannot arm T1!
    coil_trap = in_unbroken_coil.copy() if use_box_comp else np.zeros(n, dtype=bool)

    # 1. Tri-Genesis signals (`A: BoxMAComp`, `B: SweepOrArc`, `C: StaircaseComb`)
    raw_a = box_brk_raw if use_box_comp else legacy_cons_raw
    has_box_gen, bsince_box = _rolling_any_past(raw_a, params.gen_memory_bars)
    # Reset stale genesis latches whenever market re-enters an unbroken BC1 sideways box!
    if use_box_comp:
        last_coil_idx = -999999
        valid_since_coil = np.ones(n, dtype=bool)
        for idx_c in range(n):
            if coil_trap[idx_c]:
                last_coil_idx = idx_c
                valid_since_coil[idx_c] = False
            elif last_coil_idx >= 0 and (idx_c - last_coil_idx) > 0:
                valid_since_coil[idx_c] = True
    else:
        valid_since_coil = np.ones(n, dtype=bool)

    # Only count sweeps/arcs/staircase AFTER exiting any unbroken coil box
    has_sweep = np.zeros(n, dtype=bool)
    has_rarc = np.zeros(n, dtype=bool)
    last_sw = -999999
    last_ra = -999999
    for idx_c in range(n):
        if coil_trap[idx_c]:
            last_sw = -999999
            last_ra = -999999
            continue
        if gen_sweep_raw[idx_c]:
            last_sw = idx_c
        if gen_rarc_raw[idx_c]:
            last_ra = idx_c
        if 0 <= idx_c - last_sw <= params.gen_memory_bars:
            has_sweep[idx_c] = True
        if 0 <= idx_c - last_ra <= (params.gen_memory_bars // 2):
            has_rarc[idx_c] = True

    if fm == "F3_StrictRope_TwoHL_DeepBridge":
        arc_flip = (~coil_trap) & ((has_sweep & (has_rarc | gen_a2l_raw)) | (has_rarc & gen_a2l_raw & c_above_20))
    else:
        arc_flip = (~coil_trap) & (
            (has_sweep & (has_rarc | gen_a2l_raw | c_above_20)) | ((has_rarc | gen_a2l_raw) & c_above_20)
        )

    has_arc_gen = np.zeros(n, dtype=bool)
    has_stair_gen = np.zeros(n, dtype=bool)
    last_ag = -999999
    last_sg = -999999
    for idx_c in range(n):
        if coil_trap[idx_c]:
            last_ag = -999999
            last_sg = -999999
            continue
        if arc_flip[idx_c]:
            last_ag = idx_c
        if stair_act[idx_c]:
            last_sg = idx_c
        if 0 <= idx_c - last_ag <= params.gen_memory_bars:
            has_arc_gen[idx_c] = True
        if 0 <= idx_c - last_sg <= params.gen_memory_bars:
            has_stair_gen[idx_c] = True
    if use_box_comp:
        has_box_gen = has_box_gen & (~coil_trap)

    gen_mask = (
        np.where(has_box_gen, GEN_BIT_BOX_COMP, 0)
        | np.where(has_arc_gen, GEN_BIT_SWEEP_ARC, 0)
        | np.where(has_stair_gen, GEN_BIT_STAIRCASE, 0)
    ).astype(np.int8)
    has_any_gen = gen_mask > 0

    # 2. Fast-chain pull-up & slow kinematic catch-up
    fast_pull_bar = (
        valid_bar
        & (~opp_floor)
        & (~coil_trap)
        & c_above_20
        & (g5_10 >= 0.12)
        & (g10_20 >= 0.15)
        & (u10 >= 0.22)
        & (u20 >= 0.08)
    )
    has_fast_pull, _ = _rolling_any_past(fast_pull_bar, params.fast_memory_bars)

    slow_catch_f1 = (u35 >= 0.25) & ((u50 >= 0.05) | ((u50 >= -0.05) & (da_50_60 > 0.0)))
    slow_catch_f2 = (
        (g10_20 >= 0.35)
        & (g20_35 >= 0.20)
        & (u20 >= 0.25)
        & (u35 >= 0.28)
        & ((u50 >= 0.08) | ((u50 >= -0.03) & (da_50_60 > 0.008)))
    )

    # 3. Late-orbit exhaustion
    late_by_flux = (
        (orb_age > params.fresh_max_orbit_age)
        & (
            ((g20_35 >= 1.10) & (g5_10 <= 0.18) & (dg10_2 < -0.03))
            | ((puff10_nconf >= 2) & (puff10_ps >= PS3_DEEP_SHRINK))
        )
    )
    if fm == "F3_StrictRope_TwoHL_DeepBridge":
        is_late_exhaust = (orb_age > params.fresh_max_orbit_age) | (
            (puff10_nconf >= 2) & (puff10_ps >= PS3_DEEP_SHRINK)
        )
    else:
        is_late_exhaust = late_by_flux

    # 4. Causal 8-state orchestration scan
    state = np.zeros(n, dtype=np.int8)
    cascade_age = np.zeros(n, dtype=np.int32)
    is_ordered = np.zeros(n, dtype=bool)

    last_active_orbit_t = -999999
    ordered_latch = False
    c_age = 0

    for t in range(n):
        if (not valid_bar[t]) or opp_floor[t] or opp_act_2035[t]:
            last_active_orbit_t = -999999
            ordered_latch = False
            c_age = 0
            state[t] = CSV2_0_IDLE_OR_CHOP
            continue

        tr = int(tier[t])
        gen_ok = bool(has_any_gen[t])
        fp_ok = bool(has_fast_pull[t])
        trap_t = bool(coil_trap[t])
        w1_ok = bool(w1_armed[t])
        st_ok = bool(stair_act[t]) and (not trap_t)

        # Weak first-wave rejection: if freshly out of a box (`<= 14b`) with `WD1_WEAK_CHOP_IMPULSE`
        # and low laminar efficiency (< 0.18), block false premature pre-orbit / T1 activation!
        weak_box_pop = (
            use_wave1_ded
            and bool(w1_weak[t])
            and (0 <= int(bsince_box[t]) <= 14)
            and (float(w1_d["laminar_etr"][t]) < 0.18)
            and (not st_ok)
        )

        if tr == STK_T1_EARLY_2035_ONLY:
            age_ok = int(orb_age[t]) <= params.t1_max_orbit_age
            if fm == "F1_TriGenesis_Relay":
                kin_ok = bool(slow_catch_f1[t])
            else:
                # Keep slow kinematic catch-up mandatory for CS3_EARLY_T1 (zero chop leak!),
                # while CSV2_2_PREORBIT_OR_STAIR_ARMED holds w1_ok / st_ok seamlessly!
                kin_ok = bool(slow_catch_f2[t])
            t1_ok = (not trap_t) and (not weak_box_pop) and gen_ok and (fp_ok or w1_ok or st_ok) and age_ok and kin_ok
            if t1_ok:
                state[t] = CSV2_3_EARLY_T1_ORBIT_LEAD
                ordered_latch = True
                last_active_orbit_t = t
                c_age += 1
            elif (not trap_t) and (not weak_box_pop) and ((w1_ok and gen_ok) or st_ok):
                state[t] = CSV2_2_PREORBIT_OR_STAIR_ARMED
                ordered_latch = True
                c_age = max(1, c_age + 1)
            else:
                state[t] = CSV2_1_GENESIS_BUILD if (gen_ok and not trap_t) else CSV2_0_IDLE_OR_CHOP
                c_age = 0

        elif tr == STK_T2_SINGLE_FLOOR_ORBIT:
            state[t] = CSV2_5_BRIDGE_60120_T25 if br_act[t] else CSV2_4_FLOOR_5060_T2
            if ordered_latch or (gen_ok and (fp_ok or w1_ok or st_ok)):
                ordered_latch = True
            last_active_orbit_t = t
            c_age += 1

        elif tr == STK_T3_DUAL_FLOOR_ORBIT:
            state[t] = CSV2_6_GRAND_120168_T3
            if ordered_latch or (gen_ok and (fp_ok or w1_ok or st_ok)):
                ordered_latch = True
            last_active_orbit_t = t
            c_age += 1

        elif tr == STK_T4_FLOOR_WITHOUT_2035:
            since_orb = t - last_active_orbit_t
            floor_rising = (u50[t] >= 0.0) and ((u50[t] >= 0.05) or (u120[t] >= 0.05) or bool(br_hold[t]))
            ma35_held = (u35[t] >= -0.08) and bool(c_above_50_buf[t]) and bool(c_above_20[t]) and (g10_20[t] >= 0.0)
            forefront_turn = (u5[t] > 0.05) and ((g5_10[t] > -0.10) or (u10[t] > 0.0))
            if (0 < since_orb <= params.orbit_squat_memory_bars) and floor_rising and ma35_held and forefront_turn:
                state[t] = CSV2_7_SQUAT_FLOOR_RESUME_CS6
                c_age += 1
            elif (not trap_t) and (not weak_box_pop) and st_ok:
                state[t] = CSV2_2_PREORBIT_OR_STAIR_ARMED
                ordered_latch = True
                c_age = max(1, c_age + 1)
            else:
                if u50[t] < -0.05:
                    ordered_latch = False
                    last_active_orbit_t = -999999
                state[t] = CSV2_0_IDLE_OR_CHOP
                c_age = 0

        else:
            # T0 or T5: check Pre-Orbit Wave-1 Armed OR Staircase Combing (`MO 3m 10:03 / 10:18~10:27`)!
            if u35[t] < -0.20 and u50[t] < -0.05:
                ordered_latch = False
                last_active_orbit_t = -999999
                c_age = 0
            if trap_t or weak_box_pop:
                state[t] = CSV2_0_IDLE_OR_CHOP
                c_age = 0
            elif (w1_ok and gen_ok and bool(c_above_20[t])) or st_ok:
                state[t] = CSV2_2_PREORBIT_OR_STAIR_ARMED
                ordered_latch = True
                c_age = max(1, c_age + 1)
            elif gen_ok:
                state[t] = CSV2_1_GENESIS_BUILD
                c_age = 0
            else:
                state[t] = CSV2_0_IDLE_OR_CHOP
                c_age = 0

        cascade_age[t] = c_age
        is_ordered[t] = ordered_latch and (state[t] >= CSV2_2_PREORBIT_OR_STAIR_ARMED)

    is_preorbit = state == CSV2_2_PREORBIT_OR_STAIR_ARMED
    is_early_t1 = state == CSV2_3_EARLY_T1_ORBIT_LEAD
    is_t2_only = state == CSV2_4_FLOOR_5060_T2
    is_t25_bridge = state == CSV2_5_BRIDGE_60120_T25
    is_t3_grand = state == CSV2_6_GRAND_120168_T3
    is_t4_squat = state == CSV2_7_SQUAT_FLOOR_RESUME_CS6

    is_t2_to_t3 = is_t2_only | is_t25_bridge | is_t3_grand
    is_fresh_t2_to_t3 = is_t2_to_t3 & is_ordered & (~is_late_exhaust)
    is_fresh_no_squat = is_preorbit | is_early_t1 | is_fresh_t2_to_t3
    is_fresh_cascade = is_fresh_no_squat | is_t4_squat
    is_any_active = is_preorbit | is_early_t1 | is_t2_to_t3 | is_t4_squat

    return {
        "cascade_state": state,
        "genesis_mask": gen_mask,
        "cascade_age": cascade_age,
        "orbit_age": orb_age,
        "is_ordered_cascade": is_ordered,
        "is_preorbit_or_stair": is_preorbit,
        "is_stair_hl_pullback": stair_pb & (~coil_trap),
        "is_wave1_ded_armed": w1_armed & (~coil_trap) & (~weak_box_pop if isinstance(weak_box_pop, np.ndarray) else True),
        "is_early_t1_lead": is_early_t1,
        "is_t2_5060_only": is_t2_only & is_ordered & (~is_late_exhaust),
        "is_t25_bridge_60120": is_t25_bridge & is_ordered & (~is_late_exhaust),
        "is_t3_grand_120168": is_t3_grand & is_ordered & (~is_late_exhaust),
        "is_t4_squat_resume": is_t4_squat,
        "is_fresh_t2_to_t3": is_fresh_t2_to_t3,
        "is_fresh_no_squat": is_fresh_no_squat,
        "is_fresh_cascade": is_fresh_cascade,
        "is_any_cascade_active": is_any_active,
        "is_late_exhaust": is_late_exhaust & is_t2_to_t3,
        "in_unbroken_coil": coil_trap,
    }


def precompute_ma_cascade_v2_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    params: CascadeV2Params = CascadeV2Params(),
    shared_stack_v2_ctx: Optional[Dict[str, Any]] = None,
    include_ablations: bool = True,
) -> Dict[str, Any]:
    """Precompute all 4 atomic lamps + `ma_cascade_v2` formulations & single-lamp ablations on 1 shared `pctx`."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    sctx = (
        shared_stack_v2_ctx
        if shared_stack_v2_ctx is not None
        else precompute_four_layer_stack_v2_context(o_arr, h_arr, l_arr, c_arr)
    )
    pctx = sctx["prim_ctx"]

    if n < 65 or pctx is None:
        empty_i8 = np.zeros(n, dtype=np.int8)
        empty_i32 = np.zeros(n, dtype=np.int32)
        empty_b = np.zeros(n, dtype=bool)
        keys_all = list(CASCADE_V2_FORMULATIONS) + (list(CASCADE_V2_ABLATIONS) if include_ablations else [])
        by_form = {
            k: {
                sgn: {
                    "cascade_state": empty_i8.copy(),
                    "genesis_mask": empty_i8.copy(),
                    "cascade_age": empty_i32.copy(),
                    "orbit_age": empty_i32.copy(),
                    "is_ordered_cascade": empty_b.copy(),
                    "is_preorbit_or_stair": empty_b.copy(),
                    "is_stair_hl_pullback": empty_b.copy(),
                    "is_wave1_ded_armed": empty_b.copy(),
                    "is_early_t1_lead": empty_b.copy(),
                    "is_t2_5060_only": empty_b.copy(),
                    "is_t25_bridge_60120": empty_b.copy(),
                    "is_t3_grand_120168": empty_b.copy(),
                    "is_t4_squat_resume": empty_b.copy(),
                    "is_fresh_t2_to_t3": empty_b.copy(),
                    "is_fresh_no_squat": empty_b.copy(),
                    "is_fresh_cascade": empty_b.copy(),
                    "is_any_cascade_active": empty_b.copy(),
                    "is_late_exhaust": empty_b.copy(),
                    "in_unbroken_coil": empty_b.copy(),
                }
                for sgn in (1, -1)
            }
            for k in keys_all
        }
        return {
            "version": VERSION_V2,
            "n": n,
            "params": params,
            "stack_v2_ctx": sctx,
            "by_form": by_form,
        }

    # Shared `pctx` -> zero duplicate SMA / ATR computation across all 4 atomic lamps!
    box_ctx = precompute_box_ma_comp_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    stair_ctx = precompute_staircase_comb_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    w1_ctx = precompute_wave1_deduction_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    br60120_ctx = precompute_ma60120_bridge_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)

    legacy_cons = scan_consolidation_fsm(pctx)
    arc20 = scan_ma_arc(pctx, 20)
    arc35 = scan_ma_arc(pctx, 35)
    arc60 = scan_ma_arc(pctx, 60)

    k5 = ensure_period(pctx, 5)
    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k50 = ensure_period(pctx, 50)
    k60 = ensure_period(pctx, 60)

    c_rel = pctx["c_rel"]
    h_rel = pctx["h_rel"]
    l_rel = pctx["l_rel"]
    atr = pctx["atr"]

    bull_sw20, bear_sw20 = _compute_scale_invariant_sweeps(h_rel, l_rel, c_rel, atr, lookback=20, min_age=3)
    bull_sw40, bear_sw40 = _compute_scale_invariant_sweeps(h_rel, l_rel, c_rel, atr, lookback=40, min_age=4)
    bull_sw = bull_sw20 | bull_sw40
    bear_sw = bear_sw20 | bear_sw40

    valid_bar = (
        sctx["orb2035_ctx"]["valid_bar"]
        & np.isfinite(atr)
        & (atr > 0.0)
        & np.isfinite(k5["ma_rel"])
        & np.isfinite(k10["ma_rel"])
        & np.isfinite(k20["ma_rel"])
        & np.isfinite(k50["v_bar"])
        & np.isfinite(k60["v_bar"])
    )
    atr_safe = np.where(valid_bar, atr, np.nan)
    g5_10_pos = ((k5["ma_rel"] - k10["ma_rel"]) / atr_safe) / intrinsic_lever_arm(5, 10)
    g10_20_pos = ((k10["ma_rel"] - k20["ma_rel"]) / atr_safe) / intrinsic_lever_arm(10, 20)
    g20_35_pos = sctx["orb2035_ctx"]["g_iso_pos"]
    da_50_60_pos = (k50["v_bar"] / math.sqrt(50.0)) - (k60["v_bar"] / math.sqrt(60.0))

    fm_map = {
        "F1_TriGenesis_Relay": (
            "F1_RibbonTight_BodyBox",
            "F1_DowPivots_CombGain",
            "F1_PureDeduction_Margin18",
            "F1_TurnAndFan_Bridge",
        ),
        "F2_TriGenesis_FluxAndBridge": (
            "F2_ConvergingRope_ClearBreak",
            "F2_RatchetHL_MidCombNonDec",
            "F2_Laminar_Plus_DeductionSafety",
            "F2_ConfirmedFan_ZeroBraid",
        ),
        "F3_StrictRope_TwoHL_DeepBridge": (
            "F3_Deep7MA_RopeOnly",
            "F3_StrictTwoHL_FullComb",
            "F3_Deep60_120_Deduction",
            "F3_StrictDualSlope_Cruise",
        ),
    }

    keys_all = list(CASCADE_V2_FORMULATIONS) + (list(CASCADE_V2_ABLATIONS) if include_ablations else [])
    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {k: {} for k in keys_all}
    stk_fm = params.stack_formulation

    for sgn in (1, -1):
        sf = float(sgn)
        stack_d = sctx["stack_by_form"][stk_fm][sgn]
        opp_act_2035 = sctx["stack_by_form"][stk_fm][-sgn]["act_2035"]
        orb_d = sctx["orb2035_ctx"]["formulations"][stk_fm][sgn]
        puff10 = scan_ma_puff_shrink_for_side(pctx, sgn, pair=(10, 20))

        leg_cons_raw = (
            ((legacy_cons["state"] == STATE_C2_POST_CONS_DEPARTURE) & (legacy_cons["dep_dir"] == sgn))
            | (
                (np.r_[0, legacy_cons["state"][:-1]] == STATE_C1_CONSOLIDATION)
                & ((sf * (c_rel - k20["ma_rel"])) > 0.25 * atr_safe)
            )
        )
        gen_sweep = bull_sw if sgn == 1 else bear_sw
        rarc_k = "rev_arc_up" if sgn == 1 else "rev_arc_dn"
        a2l_k = "arc_to_line_up" if sgn == 1 else "arc_to_line_dn"
        gen_rarc = arc20[rarc_k] | arc35[rarc_k] | arc60[rarc_k]
        gen_a2l = arc20[a2l_k] | arc35[a2l_k] | arc60[a2l_k]

        c_above_20 = np.isfinite(k20["ma_rel"]) & ((sf * (c_rel - k20["ma_rel"])) > 0.0)
        c_above_50_buf = np.isfinite(k50["ma_rel"]) & np.isfinite(atr_safe) & (
            (sf * (c_rel - k50["ma_rel"])) >= -0.25 * atr_safe
        )
        g5_10 = np.nan_to_num(sf * g5_10_pos, nan=-999.0)
        g10_20 = np.nan_to_num(sf * g10_20_pos, nan=-999.0)
        g20_35 = np.nan_to_num(sf * g20_35_pos, nan=-999.0)
        dg10_2 = np.zeros(n, dtype=np.float64)
        if n > 2:
            dg10_2[2:] = np.nan_to_num((sf * g10_20_pos[2:]) - (sf * g10_20_pos[:-2]), nan=0.0)

        u5 = np.nan_to_num(sf * k5["v_bar"], nan=-999.0)
        u10 = np.nan_to_num(sf * k10["v_bar"], nan=-999.0)
        u20 = np.nan_to_num(sf * sctx["orb2035_ctx"]["uf_pos"], nan=-999.0)
        u35 = np.nan_to_num(sf * sctx["orb2035_ctx"]["us_pos"], nan=-999.0)
        u50 = np.nan_to_num(sf * sctx["fl5060_ctx"]["ua_pos"], nan=-999.0)
        u120 = np.nan_to_num(sf * sctx["fl120168_ctx"]["ua_pos"], nan=-999.0)
        da_50_60 = np.nan_to_num(sf * da_50_60_pos, nan=-999.0)

        common_kw = dict(
            params=params,
            valid_bar=valid_bar,
            stack_d=stack_d,
            opp_act_2035=opp_act_2035,
            orb_d=orb_d,
            legacy_cons_raw=leg_cons_raw,
            gen_sweep_raw=gen_sweep,
            gen_rarc_raw=gen_rarc,
            gen_a2l_raw=gen_a2l,
            c_above_20=c_above_20,
            c_above_50_buf=c_above_50_buf,
            g5_10=g5_10,
            g10_20=g10_20,
            g20_35=g20_35,
            dg10_2=dg10_2,
            u5=u5,
            u10=u10,
            u20=u20,
            u35=u35,
            u50=u50,
            u120=u120,
            da_50_60=da_50_60,
            puff10_ps=puff10["state_a"],
            puff10_nconf=puff10["n_confirmed"],
        )

        for fm in CASCADE_V2_FORMULATIONS:
            bfm, sfm, wfm, rfm = fm_map[fm]
            box_d = box_ctx["by_form"][bfm]
            box_brk_s = (box_d["state"] == BC2_BOX_BREAKOUT) & (box_d["brk_dir"] == sgn)
            by_form[fm][sgn] = _orchestrate_side_v2(
                fm=fm,
                use_box_comp=True,
                use_staircase=True,
                use_wave1_ded=True,
                use_bridge_60120=True,
                in_unbroken_coil=box_d["is_active_coil"],
                box_brk_raw=box_brk_s,
                stair_d=stair_ctx["by_form"][sfm][sgn],
                w1_d=w1_ctx["by_form"][wfm][sgn],
                br_d=br60120_ctx["by_form"][rfm][sgn],
                **common_kw,
            )

        if include_ablations:
            box_f2 = box_ctx["by_form"]["F2_ConvergingRope_ClearBreak"]
            box_brk_f2 = (box_f2["state"] == BC2_BOX_BREAKOUT) & (box_f2["brk_dir"] == sgn)
            st_f2 = stair_ctx["by_form"]["F2_RatchetHL_MidCombNonDec"][sgn]
            w1_f2 = w1_ctx["by_form"]["F2_Laminar_Plus_DeductionSafety"][sgn]
            br_f2 = br60120_ctx["by_form"]["F2_ConfirmedFan_ZeroBraid"][sgn]

            abl_specs = (
                ("Abl_NoBoxComp", False, True, True, True),
                ("Abl_NoStaircase", True, False, True, True),
                ("Abl_NoWave1Ded", True, True, False, True),
                ("Abl_NoBridge60120", True, True, True, False),
            )
            for ak, ub, us, uw, ur in abl_specs:
                by_form[ak][sgn] = _orchestrate_side_v2(
                    fm="F2_TriGenesis_FluxAndBridge",
                    use_box_comp=ub,
                    use_staircase=us,
                    use_wave1_ded=uw,
                    use_bridge_60120=ur,
                    in_unbroken_coil=box_f2["is_active_coil"],
                    box_brk_raw=box_brk_f2,
                    stair_d=st_f2,
                    w1_d=w1_f2,
                    br_d=br_f2,
                    **common_kw,
                )

    return {
        "version": VERSION_V2,
        "n": n,
        "params": params,
        "stack_v2_ctx": sctx,
        "box_ctx": box_ctx,
        "stair_ctx": stair_ctx,
        "wave1_ctx": w1_ctx,
        "bridge60120_ctx": br60120_ctx,
        "by_form": by_form,
    }


def scan_ma_cascade_v2_for_side(
    cascade_v2_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_TriGenesis_FluxAndBridge",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in cascade_v2_ctx["by_form"]:
        raise ValueError(f"Unknown formulation/ablation {formulation!r}")
    return cascade_v2_ctx["by_form"][formulation][side]


def make_cascade_v2_regime_gate(
    *,
    mode: str = "fresh_cascade_all",
    formulation: str = "F2_TriGenesis_FluxAndBridge",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        cctx = cache.get(key)
        if cctx is None:
            cache.clear()
            cctx = precompute_ma_cascade_v2_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
                include_ablations=False,
            )
            cache[key] = cctx
        d = cctx["by_form"][formulation][side]
        if mode == "fresh_no_squat":
            return bool(d["is_fresh_no_squat"][bar_index])
        if mode == "preorbit_or_t1":
            return bool(d["is_preorbit_or_stair"][bar_index] or d["is_early_t1_lead"][bar_index])
        if mode == "t25_bridge_only":
            return bool(d["is_t25_bridge_60120"][bar_index])
        return bool(d["is_fresh_cascade"][bar_index])

    return _gate


REGIME_FN = make_cascade_v2_regime_gate()
