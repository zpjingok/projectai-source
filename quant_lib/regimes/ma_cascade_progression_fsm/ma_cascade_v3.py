r"""Modular Lifecycle Orchestrator `ma_cascade_v3` (`D-68 / D-72 / D-75 / D-77 / D-78 / D-80 / D-81`).

Preserves `ma_cascade_v1.py` (`bffe6d3a7372`) and `ma_cascade_v2.py` (`399916ce4957`) untouched.

Three Targeted Mechanism Upgrades (grounded in `11-28 Blueprint` + `Run 256` 15-symbol `L2` X-ray):
  1. **Stale `120/168` Conflict (`STK_T6_CONFLICT`) Causal Release (`use_conflict_release`)**:
     In `v2`, `opp_narrow_floor = f50_opp | f120_opp` unconditionally reset `state -> 0` even after
     `Orb2035` formed a clean opposite trend and both `Close` and `MA20` broke beyond `MA60` (`DCE.p 1d
     2026-10-15..10-26 [S-0764]` locked out for 8 days; `SHFE.ru 30m 11-18`).
     In `v3`: active opposite `50/60` (`f50_opp`) still blocks, whereas lingering opposite `120/168`
     (`f120_opp` alone) is released once `act_2035` is active AND
     $$\sigma(C_t - \text{MA}_{60,t}) > 0 \;\land\; \sigma(\text{MA}_{20,t} - \text{MA}_{60,t}) > 0 \;\land\; u_{35,t} > 0$$
     promoting `STK_T6_CONFLICT` to `STK_T2_SINGLE_FLOOR_ORBIT` (if `act_5060_self | br_act`) else `STK_T1`.

  2. **Asymmetric Hysteresis Latch `[0.08, 0.15]` on `T2.5` Bridge (`use_hysteresis`)**:
     In `v2`, a strong breakout Good-K (`DCE.p 1d 2026-11-17`, `-1.02 ATR`) expanded `ATR14` by `+4.6%`,
     diluting `ub60 = ΔMA60 / ATR14` from `0.151` to `0.141 < 0.15` and flash-dropping `T2.5` for 2 bars.
     In `v3`: ignition keeps `ma60120_bridge_v1` `0.15` unchanged; once `CSV3_5_BRIDGE_60120_T25` was lit at
     `t - 1`, it stays latched in `STK_T2` while strict 5-MA ordering holds
     ($\sigma\text{MA}_{10} > \sigma\text{MA}_{20} > \sigma\text{MA}_{35} > \sigma\text{MA}_{50} > \sigma\text{MA}_{60}$)
     and slow slopes stay >= `0.08` ($u_{50,t} \ge 0.08 \land u_{60,t} \ge 0.08$).

  3. **Universal Unbroken Box-Coil (`BC1_ACTIVE_COIL`) Suppression across `T2 / T2.5 / T3 / CS6` (`use_full_coil_block`)**:
     `Run 256` `L2` X-ray revealed `v2` only checked `coil_trap` on `T1`, leaking `126` `FS3_Core` trades
     inside `UNBROKEN_BOX_COIL` for `-40.88R` (`-0.3244R/t`, Bucket A `40.48%`). In `v3`, `coil_trap[t]`
     suppresses active emission across all stages while preserving `ordered_latch` to resume immediately on breakout.

Competing Formulations (`CASCADE_V3_FORMULATIONS`) & Single-Variable Ablations (`CASCADE_V3_ABLATIONS`):
  - `F1_ConflictRelease_CoilClean`: Upgrades 1 + 3 (`v2` without hysteresis).
  - `F2_Hysteresis_And_CoilClean` (Primary): Upgrades 1 + 2 + 3.
  - `F3_WithEarlyConduction`: `F2` + exports & enables `is_early_conduction_ready` (`Early_T1` with Lamp 3
    `wave1_ded` or `35>50>60` aligned).
"""
from __future__ import annotations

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
    STK_T6_CONFLICT_COUNTER_FLOOR as STK_T6_CONFLICT,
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
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CASC_V2_STATE_NAMES,
    CSV2_0_IDLE_OR_CHOP as CSV3_0_IDLE_OR_CHOP,
    CSV2_1_GENESIS_BUILD as CSV3_1_GENESIS_BUILD,
    CSV2_2_PREORBIT_OR_STAIR_ARMED as CSV3_2_PREORBIT_OR_STAIR_ARMED,
    CSV2_3_EARLY_T1_ORBIT_LEAD as CSV3_3_EARLY_T1_ORBIT_LEAD,
    CSV2_4_FLOOR_5060_T2 as CSV3_4_FLOOR_5060_T2,
    CSV2_5_BRIDGE_60120_T25 as CSV3_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3 as CSV3_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6 as CSV3_7_SQUAT_FLOOR_RESUME_CS6,
    CascadeV2Params as CascadeV3Params,
    GEN_BIT_BOX_COMP,
    GEN_BIT_STAIRCASE,
    GEN_BIT_SWEEP_ARC,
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

VERSION_V3 = "3.0.0-hysteresis-conflict-release-coilclean"

CASC_V3_STATE_NAMES = dict(CASC_V2_STATE_NAMES)

CASCADE_V3_FORMULATIONS: Tuple[str, ...] = (
    "F1_ConflictRelease_CoilClean",
    "F2_Hysteresis_And_CoilClean",
    "F3_WithEarlyConduction",
)

CASCADE_V3_ABLATIONS: Tuple[str, ...] = (
    "Abl_V2_ExactRef",
    "Abl_NoConflictRelease",
    "Abl_NoHysteresis",
    "Abl_NoCoilCleanT23",
)


def _orchestrate_side_v3(
    *,
    params: CascadeV3Params,
    use_conflict_release: bool,
    use_hysteresis: bool,
    use_full_coil_block: bool,
    enable_early_conduction: bool,
    valid_bar: np.ndarray,
    stack_d: Dict[str, np.ndarray],
    opp_act_2035: np.ndarray,
    opp_act_5060: np.ndarray,
    self_act_5060: np.ndarray,
    orb_d: Dict[str, np.ndarray],
    in_unbroken_coil: np.ndarray,
    box_brk_raw: np.ndarray,
    gen_sweep_raw: np.ndarray,
    gen_rarc_raw: np.ndarray,
    gen_a2l_raw: np.ndarray,
    stair_d: Dict[str, np.ndarray],
    w1_d: Dict[str, np.ndarray],
    br_d: Dict[str, np.ndarray],
    c_above_20: np.ndarray,
    c_above_60: np.ndarray,
    ma20_above_60: np.ndarray,
    five_ma_ordered: np.ndarray,
    align_35_50_60: np.ndarray,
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
    u60: np.ndarray,
    u120: np.ndarray,
    da_50_60: np.ndarray,
    puff10_ps: np.ndarray,
    puff10_nconf: np.ndarray,
) -> Dict[str, np.ndarray]:
    n = len(valid_bar)
    tier_raw = stack_d["stack_tier"]
    opp_floor_raw = stack_d["opp_narrow_floor"]
    act_2035 = stack_d["act_2035"]
    orb_age = orb_d["orbit_age"]

    w1_armed = w1_d["is_preorbit_armed"]
    w1_weak = w1_d["is_weak_impulse"]
    stair_act = stair_d["is_staircase_active"]
    stair_pb = stair_d["is_hl_pullback_hold"]
    br_act = br_d["is_bridge_active"]
    br_hold = br_d["is_fan_cruise_or_hold"]
    coil_trap = in_unbroken_coil.copy()

    # Fix 1: Stale 120/168 conflict release once 20-35 orbit + Close & MA20 firmly clear MA60
    stale_120_released = (
        use_conflict_release
        & act_2035
        & (~opp_act_5060)
        & c_above_60
        & ma20_above_60
        & (u35 > 0.0)
    )
    opp_floor_eff = opp_floor_raw & (~stale_120_released)

    has_box_gen, bsince_box = _rolling_any_past(box_brk_raw, params.gen_memory_bars)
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

    has_box_gen = has_box_gen & (~coil_trap)
    gen_mask = (
        np.where(has_box_gen, GEN_BIT_BOX_COMP, 0)
        | np.where(has_arc_gen, GEN_BIT_SWEEP_ARC, 0)
        | np.where(has_stair_gen, GEN_BIT_STAIRCASE, 0)
    ).astype(np.int8)
    has_any_gen = gen_mask > 0

    fast_pull_bar = (
        valid_bar
        & (~opp_floor_eff)
        & (~coil_trap)
        & c_above_20
        & (g5_10 >= 0.12)
        & (g10_20 >= 0.15)
        & (u10 >= 0.22)
        & (u20 >= 0.08)
    )
    has_fast_pull, _ = _rolling_any_past(fast_pull_bar, params.fast_memory_bars)

    slow_catch_f2 = (
        (g10_20 >= 0.35)
        & (g20_35 >= 0.20)
        & (u20 >= 0.25)
        & (u35 >= 0.28)
        & ((u50 >= 0.08) | ((u50 >= -0.03) & (da_50_60 > 0.008)))
    )

    is_late_exhaust = (
        (orb_age > params.fresh_max_orbit_age)
        & (
            ((g20_35 >= 1.10) & (g5_10 <= 0.18) & (dg10_2 < -0.03))
            | ((puff10_nconf >= 2) & (puff10_ps >= PS3_DEEP_SHRINK))
        )
    )

    state = np.zeros(n, dtype=np.int8)
    cascade_age = np.zeros(n, dtype=np.int32)
    is_ordered = np.zeros(n, dtype=bool)
    hyst_t25_latched = False
    last_active_orbit_t = -999999
    ordered_latch = False
    c_age = 0

    for t in range(n):
        if (not valid_bar[t]) or opp_floor_eff[t] or opp_act_2035[t]:
            last_active_orbit_t = -999999
            ordered_latch = False
            hyst_t25_latched = False
            c_age = 0
            state[t] = CSV3_0_IDLE_OR_CHOP
            continue

        tr = int(tier_raw[t])
        if tr == STK_T6_CONFLICT and bool(stale_120_released[t]):
            if bool(self_act_5060[t]) or bool(br_act[t]):
                tr = STK_T2_SINGLE_FLOOR_ORBIT
            else:
                tr = STK_T1_EARLY_2035_ONLY

        gen_ok = bool(has_any_gen[t])
        fp_ok = bool(has_fast_pull[t])
        trap_t = bool(coil_trap[t])
        w1_ok = bool(w1_armed[t])
        st_ok = bool(stair_act[t]) and (not trap_t)

        # Fix 2: Asymmetric hysteresis [0.08, 0.15] on T2.5 bridge
        hyst_keep_ok = (
            use_hysteresis
            and hyst_t25_latched
            and bool(act_2035[t])
            and bool(five_ma_ordered[t])
            and (float(u50[t]) >= 0.08)
            and (float(u60[t]) >= 0.08)
        )
        if bool(br_act[t]):
            hyst_t25_latched = True
        elif not hyst_keep_ok:
            hyst_t25_latched = False

        # Fix 3: Universal unbroken box-coil suppression across all stages (preventing FS3 box-chop bleed)
        if use_full_coil_block and trap_t:
            state[t] = CSV3_0_IDLE_OR_CHOP
            c_age = 0
            cascade_age[t] = 0
            is_ordered[t] = False
            continue

        weak_box_pop = (
            bool(w1_weak[t])
            and (0 <= int(bsince_box[t]) <= 14)
            and (float(w1_d["laminar_etr"][t]) < 0.18)
            and (not st_ok)
        )

        if tr == STK_T1_EARLY_2035_ONLY:
            if hyst_keep_ok:
                state[t] = CSV3_5_BRIDGE_60120_T25
                ordered_latch = True
                last_active_orbit_t = t
                c_age += 1
            else:
                age_ok = int(orb_age[t]) <= params.t1_max_orbit_age
                kin_ok = bool(slow_catch_f2[t])
                t1_ok = (not trap_t) and (not weak_box_pop) and gen_ok and (fp_ok or w1_ok or st_ok) and age_ok and kin_ok
                if t1_ok:
                    state[t] = CSV3_3_EARLY_T1_ORBIT_LEAD
                    ordered_latch = True
                    last_active_orbit_t = t
                    c_age += 1
                elif (not trap_t) and (not weak_box_pop) and ((w1_ok and gen_ok) or st_ok):
                    state[t] = CSV3_2_PREORBIT_OR_STAIR_ARMED
                    ordered_latch = True
                    c_age = max(1, c_age + 1)
                else:
                    state[t] = CSV3_1_GENESIS_BUILD if (gen_ok and not trap_t) else CSV3_0_IDLE_OR_CHOP
                    c_age = 0

        elif tr == STK_T2_SINGLE_FLOOR_ORBIT:
            state[t] = CSV3_5_BRIDGE_60120_T25 if (bool(br_act[t]) or hyst_keep_ok) else CSV3_4_FLOOR_5060_T2
            if ordered_latch or (gen_ok and (fp_ok or w1_ok or st_ok)):
                ordered_latch = True
            last_active_orbit_t = t
            c_age += 1

        elif tr == STK_T3_DUAL_FLOOR_ORBIT:
            state[t] = CSV3_6_GRAND_120168_T3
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
                state[t] = CSV3_7_SQUAT_FLOOR_RESUME_CS6
                c_age += 1
            elif (not trap_t) and (not weak_box_pop) and st_ok:
                state[t] = CSV3_2_PREORBIT_OR_STAIR_ARMED
                ordered_latch = True
                c_age = max(1, c_age + 1)
            else:
                if u50[t] < -0.05:
                    ordered_latch = False
                    last_active_orbit_t = -999999
                state[t] = CSV3_0_IDLE_OR_CHOP
                c_age = 0

        else:
            if u35[t] < -0.20 and u50[t] < -0.05:
                ordered_latch = False
                last_active_orbit_t = -999999
                c_age = 0
            if trap_t or weak_box_pop:
                state[t] = CSV3_0_IDLE_OR_CHOP
                c_age = 0
            elif (w1_ok and gen_ok and bool(c_above_20[t])) or st_ok:
                state[t] = CSV3_2_PREORBIT_OR_STAIR_ARMED
                ordered_latch = True
                c_age = max(1, c_age + 1)
            elif gen_ok:
                state[t] = CSV3_1_GENESIS_BUILD
                c_age = 0
            else:
                state[t] = CSV3_0_IDLE_OR_CHOP
                c_age = 0

        cascade_age[t] = c_age
        is_ordered[t] = ordered_latch and (state[t] >= CSV3_2_PREORBIT_OR_STAIR_ARMED)

    is_preorbit = state == CSV3_2_PREORBIT_OR_STAIR_ARMED
    is_early_t1 = state == CSV3_3_EARLY_T1_ORBIT_LEAD
    is_t2_only = state == CSV3_4_FLOOR_5060_T2
    is_t25_bridge = state == CSV3_5_BRIDGE_60120_T25
    is_t3_grand = state == CSV3_6_GRAND_120168_T3
    is_t4_squat = state == CSV3_7_SQUAT_FLOOR_RESUME_CS6

    early_cond_ready = is_early_t1 & ((w1_armed & (~coil_trap)) | (align_35_50_60 & (u35 >= 0.20)))
    if enable_early_conduction:
        # Promote qualified early-conduction T1 bars to T2.5 routing tier
        state = np.where(early_cond_ready, CSV3_5_BRIDGE_60120_T25, state).astype(np.int8)
        is_early_t1 = state == CSV3_3_EARLY_T1_ORBIT_LEAD
        is_t25_bridge = state == CSV3_5_BRIDGE_60120_T25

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
        "is_wave1_ded_armed": w1_armed & (~coil_trap),
        "is_early_conduction_ready": early_cond_ready,
        "stale_120_released": stale_120_released,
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


def precompute_ma_cascade_v3_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    params: CascadeV3Params = CascadeV3Params(),
    shared_stack_v2_ctx: Optional[Dict[str, Any]] = None,
    include_ablations: bool = True,
) -> Dict[str, Any]:
    """Precompute `ma_cascade_v3` formulations & single-variable ablations over shared `pctx`."""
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
    keys_all = list(CASCADE_V3_FORMULATIONS) + (list(CASCADE_V3_ABLATIONS) if include_ablations else [])

    if n < 65 or pctx is None:
        empty_i8 = np.zeros(n, dtype=np.int8)
        empty_i32 = np.zeros(n, dtype=np.int32)
        empty_b = np.zeros(n, dtype=bool)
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
                    "is_early_conduction_ready": empty_b.copy(),
                    "stale_120_released": empty_b.copy(),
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
        return {"version": VERSION_V3, "n": n, "params": params, "stack_v2_ctx": sctx, "by_form": by_form}

    box_ctx = precompute_box_ma_comp_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    stair_ctx = precompute_staircase_comb_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    w1_ctx = precompute_wave1_deduction_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    br60120_ctx = precompute_ma60120_bridge_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)

    arc20 = scan_ma_arc(pctx, 20)
    arc35 = scan_ma_arc(pctx, 35)
    arc60 = scan_ma_arc(pctx, 60)

    k5 = ensure_period(pctx, 5)
    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)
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
        & np.isfinite(k35["ma_rel"])
        & np.isfinite(k50["ma_rel"])
        & np.isfinite(k60["ma_rel"])
        & np.isfinite(k50["v_bar"])
        & np.isfinite(k60["v_bar"])
    )
    atr_safe = np.where(valid_bar, atr, np.nan)
    g5_10_pos = ((k5["ma_rel"] - k10["ma_rel"]) / atr_safe) / intrinsic_lever_arm(5, 10)
    g10_20_pos = ((k10["ma_rel"] - k20["ma_rel"]) / atr_safe) / intrinsic_lever_arm(10, 20)
    g20_35_pos = sctx["orb2035_ctx"]["g_iso_pos"]
    da_50_60_pos = (k50["v_bar"] / math.sqrt(50.0)) - (k60["v_bar"] / math.sqrt(60.0))

    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {k: {} for k in keys_all}
    stk_fm = params.stack_formulation
    box_f2 = box_ctx["by_form"]["F2_ConvergingRope_ClearBreak"]

    for sgn in (1, -1):
        sf = float(sgn)
        stack_d = sctx["stack_by_form"][stk_fm][sgn]
        stack_opp = sctx["stack_by_form"][stk_fm][-sgn]
        orb_d = sctx["orb2035_ctx"]["formulations"][stk_fm][sgn]
        puff10 = scan_ma_puff_shrink_for_side(pctx, sgn, pair=(10, 20))

        gen_sweep = bull_sw if sgn == 1 else bear_sw
        rarc_k = "rev_arc_up" if sgn == 1 else "rev_arc_dn"
        a2l_k = "arc_to_line_up" if sgn == 1 else "arc_to_line_dn"
        gen_rarc = arc20[rarc_k] | arc35[rarc_k] | arc60[rarc_k]
        gen_a2l = arc20[a2l_k] | arc35[a2l_k] | arc60[a2l_k]

        c_above_20 = np.isfinite(k20["ma_rel"]) & ((sf * (c_rel - k20["ma_rel"])) > 0.0)
        c_above_60 = np.isfinite(k60["ma_rel"]) & ((sf * (c_rel - k60["ma_rel"])) > 0.0)
        ma20_above_60 = np.isfinite(k20["ma_rel"]) & np.isfinite(k60["ma_rel"]) & (
            (sf * (k20["ma_rel"] - k60["ma_rel"])) > 0.0
        )
        five_ma_ordered = (
            ((sf * (k10["ma_rel"] - k20["ma_rel"])) > 0.0)
            & ((sf * (k20["ma_rel"] - k35["ma_rel"])) > 0.0)
            & ((sf * (k35["ma_rel"] - k50["ma_rel"])) > 0.0)
            & ((sf * (k50["ma_rel"] - k60["ma_rel"])) > 0.0)
        )
        align_35_50_60 = (
            ((sf * (k35["ma_rel"] - k50["ma_rel"])) > 0.0)
            & ((sf * (k50["ma_rel"] - k60["ma_rel"])) > 0.0)
        )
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
        u60 = np.nan_to_num(sf * sctx["fl5060_ctx"]["ub_pos"], nan=-999.0)
        u120 = np.nan_to_num(sf * sctx["fl120168_ctx"]["ua_pos"], nan=-999.0)
        da_50_60 = np.nan_to_num(sf * da_50_60_pos, nan=-999.0)

        box_brk_f2 = (box_f2["state"] == BC2_BOX_BREAKOUT) & (box_f2["brk_dir"] == sgn)
        st_f2 = stair_ctx["by_form"]["F2_RatchetHL_MidCombNonDec"][sgn]
        w1_f2 = w1_ctx["by_form"]["F2_Laminar_Plus_DeductionSafety"][sgn]
        br_f2 = br60120_ctx["by_form"]["F2_ConfirmedFan_ZeroBraid"][sgn]

        base_kw = dict(
            params=params,
            valid_bar=valid_bar,
            stack_d=stack_d,
            opp_act_2035=stack_opp["act_2035"],
            opp_act_5060=stack_opp["act_5060"],
            self_act_5060=stack_d["act_5060"],
            orb_d=orb_d,
            in_unbroken_coil=box_f2["is_active_coil"],
            box_brk_raw=box_brk_f2,
            gen_sweep_raw=gen_sweep,
            gen_rarc_raw=gen_rarc,
            gen_a2l_raw=gen_a2l,
            stair_d=st_f2,
            w1_d=w1_f2,
            br_d=br_f2,
            c_above_20=c_above_20,
            c_above_60=c_above_60,
            ma20_above_60=ma20_above_60,
            five_ma_ordered=five_ma_ordered,
            align_35_50_60=align_35_50_60,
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
            u60=u60,
            u120=u120,
            da_50_60=da_50_60,
            puff10_ps=puff10["state_a"],
            puff10_nconf=puff10["n_confirmed"],
        )

        specs: List[Tuple[str, bool, bool, bool, bool]] = [
            ("F1_ConflictRelease_CoilClean", True, False, True, False),
            ("F2_Hysteresis_And_CoilClean", True, True, True, False),
            ("F3_WithEarlyConduction", True, True, True, True),
        ]
        if include_ablations:
            specs.extend([
                ("Abl_V2_ExactRef", False, False, False, False),
                ("Abl_NoConflictRelease", False, True, True, False),
                ("Abl_NoHysteresis", True, False, True, False),
                ("Abl_NoCoilCleanT23", True, True, False, False),
            ])

        for key_name, ucr, uh, ufc, uec in specs:
            by_form[key_name][sgn] = _orchestrate_side_v3(
                use_conflict_release=ucr,
                use_hysteresis=uh,
                use_full_coil_block=ufc,
                enable_early_conduction=uec,
                **base_kw,
            )

    return {
        "version": VERSION_V3,
        "n": n,
        "params": params,
        "stack_v2_ctx": sctx,
        "box_ctx": box_ctx,
        "stair_ctx": stair_ctx,
        "wave1_ctx": w1_ctx,
        "bridge60120_ctx": br60120_ctx,
        "by_form": by_form,
    }


def scan_ma_cascade_v3_for_side(
    cascade_v3_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_Hysteresis_And_CoilClean",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in cascade_v3_ctx["by_form"]:
        raise ValueError(f"Unknown formulation/ablation {formulation!r}")
    return cascade_v3_ctx["by_form"][formulation][side]


def make_cascade_v3_regime_gate(
    *,
    formulation: str = "F2_Hysteresis_And_CoilClean",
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
            cctx = precompute_ma_cascade_v3_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
                include_ablations=False,
            )
            cache[key] = cctx
        return bool(cctx["by_form"][formulation][side]["is_fresh_cascade"][bar_index])

    return _gate


REGIME_FN = make_cascade_v3_regime_gate()
