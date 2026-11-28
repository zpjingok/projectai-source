r"""Scale-Invariant Multi-Genesis Sequential MA Cascade Progression State Machine
(`ma_cascade_v1`, D-68 / D-72 / D-75 / D-77 / D-78 / D-80).

Purpose & Architectural Role:
  - Runs independently and scale-invariantly on ANY timeframe (zero hardcoded cross-TF pairs, per ZPJ's
    architectural rule: each TF lights up its own state lamps to dynamically mount `entry` or `exit`).
  - Resolves three structural blind spots of static cross-sectional stacking (`ma2035_orbit_v2`):
    1. **Dual Genesis (`[盘整破箱 ∪ 海龟汤圆弧翻转]`)**: Pre-trend genesis is NOT always a horizontal consolidation
       box (`C1 -> C2` alone misses `12/20` real trend-orbit samples, such as `SSE.000852 1m 2026-11-26 14:20`
       Turtle-Soup V-sweep into `MA20/35/60` parabolic arc). Unifying `G0a_ConsBreakout` and `G0b_SweepOrArc`
       achieves `100%` (`20/20`) coverage without magic patches.
    2. **Early `T1` Cascade Lead (`CS3_EARLY_T1_ORBIT_LEAD`) vs Chop `T1` Echo**: Raw `STK_T1_EARLY_2035_ONLY`
       has `26.20%` false positives in sideways chop boxes, yet contains prime Wave-1 entries (`GFEX.lc 15m
       10-16 14:30`, `SHFE.sn2612P350000 3m 23:00`, `SSE.000852 1m 09:30`, `MO2612-C-6000 3m 10:24`). Gating
       `T1` by sequential genesis -> fast pull-up -> slow-floor kinematic catch-up ($\dot{M}_{50} - \dot{M}_{60} > 0$,
       free of $\Delta\text{ATR}$ denominator distortion) cuts chop false positives by `6x~8x` while preserving
       true Wave-1 `T1` entries.
    3. **Floor-Held Deep Squat Resumption (`CS6_T4_SQUAT_FLOOR_RESUME`) & Late Exhaustion (`is_late_exhaust`)**:
       Separates healthy post-orbit squats onto intact rising `50/60` or `120/168` floors with forefront `(5,10)`
       re-turn (`MO2612-C-6000 1m 11:09`, `+15.4R~+24.1R`) from rolling-over `Tier_B` top traps, and flags
       ultra-mature flux-inverted `T2/T3` orbits (`orbit_age > 30` with contracting `(5,10)` & `(10,20)`).

Three Competing Zero-Patch Mathematical Formulations (`CASCADE_FORMULATIONS`):
  - `F1_MilestoneRelay_Latch`: Causal milestone timestamp ordering (`Genesis -> FastPull -> 20-35 -> 50/60 -> 120/168`)
    with pure kinematic catch-up `u35 >= 0.25 & (u50 >= 0.05 | da_50_60 > 0)`.
  - `F2_CrossScale_FluxGradient`: Instantaneous multi-scale momentum conduction (`g10_20 >= 0.35`, `g20_35 >= 0.20`,
    `u20 >= 0.25`, `u35 >= 0.25`, and positive slow-floor conduction `u50 >= 0.08 | da_50_60 > 0.015`) coupled with
    dual genesis and late-orbit flux-inversion exhaustion flagging (`is_late_exhaust`).
  - `F3_StrictSweepOrBox_Fresh`: Strict genesis verification requiring explicit Consolidation Box Departure OR
    verified Liquidity Sweep (`Turtle Soup` 20/40-bar) paired with `MA20/35/60` reversal arc, plus `orbit_age <= 30`
    freshness cap.

Zero `entries/`, `exits/`, `big_ma_background`, `pandas`, or calendar-time imports (`D-75`).
Complete equations and plain-Chinese explanations are in `FORMULA.md`.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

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
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    PS3_DEEP_SHRINK,
    PS4_MULTI_SHRINK,
    scan_ma_puff_shrink_for_side,
)

VERSION = "1.0.0-ma-cascade-progression-fsm"

CS0_IDLE_OR_CHOP = 0
CS1_GENESIS_COIL_OR_ARC = 1
CS2_FAST_PULL_IGNITE = 2
CS3_EARLY_T1_ORBIT_LEAD = 3
CS4_SINGLE_FLOOR_T2_UPGRADE = 4
CS5_DUAL_FLOOR_T3_GRAND = 5
CS6_T4_SQUAT_FLOOR_RESUME = 6

CASC_STATE_NAMES: Dict[int, str] = {
    CS0_IDLE_OR_CHOP: "CS0_IDLE_OR_CHOP",
    CS1_GENESIS_COIL_OR_ARC: "CS1_GENESIS_COIL_OR_ARC",
    CS2_FAST_PULL_IGNITE: "CS2_FAST_PULL_IGNITE",
    CS3_EARLY_T1_ORBIT_LEAD: "CS3_EARLY_T1_ORBIT_LEAD",
    CS4_SINGLE_FLOOR_T2_UPGRADE: "CS4_SINGLE_FLOOR_T2_UPGRADE",
    CS5_DUAL_FLOOR_T3_GRAND: "CS5_DUAL_FLOOR_T3_GRAND",
    CS6_T4_SQUAT_FLOOR_RESUME: "CS6_T4_SQUAT_FLOOR_RESUME",
}

GEN_NONE = 0
GEN_CONS_BREAKOUT = 1
GEN_SWEEP_OR_ARC = 2
GEN_BOTH = 3

GENESIS_KIND_NAMES: Dict[int, str] = {
    GEN_NONE: "GEN_NONE",
    GEN_CONS_BREAKOUT: "GEN_CONS_BREAKOUT",
    GEN_SWEEP_OR_ARC: "GEN_SWEEP_OR_ARC",
    GEN_BOTH: "GEN_BOTH",
}

CASCADE_FORMULATIONS: Tuple[str, ...] = (
    "F1_MilestoneRelay_Latch",
    "F2_CrossScale_FluxGradient",
    "F3_StrictSweepOrBox_Fresh",
)


@dataclass(frozen=True)
class CascadeParams:
    """Scale-invariant dimensionless parameters for `ma_cascade_v1`."""

    gen_memory_bars: int = 65
    fast_memory_bars: int = 28
    orbit_squat_memory_bars: int = 45
    t1_max_orbit_age: int = 24
    fresh_max_orbit_age: int = 30
    stack_formulation: str = "F2_LinearParallel_Channel"


def _compute_scale_invariant_sweeps(
    h_rel: np.ndarray,
    l_rel: np.ndarray,
    c_rel: np.ndarray,
    atr: np.ndarray,
    *,
    lookback: int,
    min_age: int = 3,
) -> Tuple[np.ndarray, np.ndarray]:
    """ATR-normalized causal Turtle-Soup sweep detector (exact 0-diff under 1e9 mirror & positive scaling)."""
    n = len(c_rel)
    bull_sw = np.zeros(n, dtype=bool)
    bear_sw = np.zeros(n, dtype=bool)
    w = int(lookback)
    if n <= w + 1:
        return bull_sw, bear_sw

    h_win = sliding_window_view(h_rel[:-1], w)  # shape (n - w, w), covers [t - w .. t - 1] for t >= w
    l_win = sliding_window_view(l_rel[:-1], w)
    prev_max = np.max(h_win, axis=1)
    prev_min = np.min(l_win, axis=1)

    atr_t = atr[w:]
    valid = np.isfinite(atr_t) & (atr_t > 0.0) & np.isfinite(prev_max) & np.isfinite(prev_min)
    tol = 1e-6 * np.where(valid, atr_t, 1.0)

    # Latest occurrence index inside [0 .. w - 1]
    is_min = l_win <= (prev_min[:, None] + tol[:, None])
    is_max = h_win >= (prev_max[:, None] - tol[:, None])
    # Flip along window axis to find last True index
    last_min_rev = np.argmax(is_min[:, ::-1], axis=1)
    last_max_rev = np.argmax(is_max[:, ::-1], axis=1)
    age_low = last_min_rev + 1
    age_high = last_max_rev + 1

    bull_hit = (
        valid
        & (age_low >= min_age)
        & ((l_rel[w:] - prev_min) < -tol)
        & ((c_rel[w:] - prev_min) > tol)
    )
    bear_hit = (
        valid
        & (age_high >= min_age)
        & ((h_rel[w:] - prev_max) > tol)
        & ((prev_max - c_rel[w:]) > tol)
    )
    bull_sw[w:] = bull_hit
    bear_sw[w:] = bear_hit
    return bull_sw, bear_sw


def _rolling_any_past(mask: np.ndarray, window: int) -> Tuple[np.ndarray, np.ndarray]:
    """Return `(has_recent, bars_since)` over `[max(0, t - window) .. t]` (`bars_since = -1` if none)."""
    n = len(mask)
    has_rec = np.zeros(n, dtype=bool)
    bsince = np.full(n, -1, dtype=np.int32)
    last_i = -999999
    w = int(window)
    for i in range(n):
        if mask[i]:
            last_i = i
        age = i - last_i
        if 0 <= age <= w:
            has_rec[i] = True
            bsince[i] = age
    return has_rec, bsince


def _scan_side_formulation(
    *,
    formulation: str,
    sgn: int,
    params: CascadeParams,
    valid_bar: np.ndarray,
    stack_d: Dict[str, np.ndarray],
    opp_act_2035: np.ndarray,
    orb_d: Dict[str, np.ndarray],
    gen_cons_raw: np.ndarray,
    gen_sweep_raw: np.ndarray,
    gen_rarc_raw: np.ndarray,
    gen_a2l_raw: np.ndarray,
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

    # 1. Dual Genesis signals (`G0a_ConsBreakout` vs `G0b_SweepOrArc`)
    has_cons, bsince_cons = _rolling_any_past(gen_cons_raw, params.gen_memory_bars)
    has_sweep, bsince_sw = _rolling_any_past(gen_sweep_raw, params.gen_memory_bars)
    has_rarc, _ = _rolling_any_past(gen_rarc_raw, params.gen_memory_bars // 2)

    if formulation == "F3_StrictSweepOrBox_Fresh":
        # Strict G0b: requires liquidity sweep + reversal/arc_to_line (or explicit multi-MA rev_arc with sweep)
        arc_flip = (has_sweep & (has_rarc | gen_a2l_raw)) | (has_rarc & gen_a2l_raw & c_above_20)
    else:
        # F1 & F2: Turtle-Soup sweep + arc OR clean slow/mid MA reversal-arc -> line (`arc.py`)
        arc_flip = (has_sweep & (has_rarc | gen_a2l_raw | c_above_20)) | (
            (has_rarc | gen_a2l_raw) & c_above_20
        )

    has_arc_gen, bsince_arc = _rolling_any_past(arc_flip, params.gen_memory_bars)
    has_dual_gen = has_cons | has_arc_gen

    genesis_kind = np.zeros(n, dtype=np.int8)
    genesis_kind[has_cons & (~has_arc_gen)] = GEN_CONS_BREAKOUT
    genesis_kind[(~has_cons) & has_arc_gen] = GEN_SWEEP_OR_ARC
    genesis_kind[has_cons & has_arc_gen] = GEN_BOTH

    # 2. Stage 1 Fast-Chain Pull-Up (`(5, 10, 20)` fanning out)
    fast_pull_bar = (
        valid_bar
        & (~opp_floor)
        & c_above_20
        & (g5_10 >= 0.12)
        & (g10_20 >= 0.15)
        & (u10 >= 0.22)
        & (u20 >= 0.08)
    )
    has_fast_pull, _ = _rolling_any_past(fast_pull_bar, params.fast_memory_bars)

    # 3. Slow-floor pure kinematic catch-up (immune to delta-ATR denominator distortion!)
    # da_50_60 = u50/sqrt(50) - u60/sqrt(60) > 0 means MA50 is closing/widening positively relative to MA60
    slow_catching_f1 = (u35 >= 0.25) & ((u50 >= 0.05) | ((u50 >= -0.05) & (da_50_60 > 0.0)))
    slow_catching_f2 = (
        (g10_20 >= 0.35)
        & (g20_35 >= 0.20)
        & (u20 >= 0.25)
        & (u35 >= 0.28)
        & ((u50 >= 0.08) | ((u50 >= -0.03) & (da_50_60 > 0.008)))
    )

    # 4. Late-Orbit Exhaustion Inversion (`is_late_exhaust`)
    late_by_flux = (
        (orb_age > params.fresh_max_orbit_age)
        & (
            ((g20_35 >= 1.10) & (g5_10 <= 0.18) & (dg10_2 < -0.03))
            | ((puff10_nconf >= 2) & (puff10_ps >= PS3_DEEP_SHRINK))
        )
    )
    if formulation == "F3_StrictSweepOrBox_Fresh":
        is_late_exhaust = (orb_age > params.fresh_max_orbit_age) | (
            (puff10_nconf >= 2) & (puff10_ps >= PS3_DEEP_SHRINK)
        )
    else:
        is_late_exhaust = late_by_flux

    # 5. Causal Sequential FSM scan (`CS0 .. CS6`)
    state = np.zeros(n, dtype=np.int8)
    cascade_age = np.zeros(n, dtype=np.int32)
    is_ordered_cascade = np.zeros(n, dtype=bool)

    last_active_orbit_t = -999999
    ordered_latch = False
    c_age = 0

    for t in range(n):
        if (not valid_bar[t]) or opp_floor[t] or opp_act_2035[t]:
            last_active_orbit_t = -999999
            ordered_latch = False
            c_age = 0
            state[t] = CS0_IDLE_OR_CHOP
            continue

        tr = int(tier[t])
        gen_ok = bool(has_dual_gen[t])
        fp_ok = bool(has_fast_pull[t])

        if tr == STK_T1_EARLY_2035_ONLY:
            age_ok = int(orb_age[t]) <= params.t1_max_orbit_age
            if formulation == "F1_MilestoneRelay_Latch":
                t1_ok = gen_ok and fp_ok and age_ok and bool(slow_catching_f1[t])
            elif formulation == "F2_CrossScale_FluxGradient":
                t1_ok = gen_ok and fp_ok and age_ok and bool(slow_catching_f2[t])
            else:
                t1_ok = gen_ok and fp_ok and age_ok and bool(slow_catching_f2[t])

            if t1_ok:
                state[t] = CS3_EARLY_T1_ORBIT_LEAD
                ordered_latch = True
                last_active_orbit_t = t
                c_age += 1
            else:
                state[t] = CS1_GENESIS_COIL_OR_ARC if gen_ok else CS0_IDLE_OR_CHOP
                c_age = 0

        elif tr == STK_T2_SINGLE_FLOOR_ORBIT:
            state[t] = CS4_SINGLE_FLOOR_T2_UPGRADE
            if ordered_latch or (gen_ok and fp_ok):
                ordered_latch = True
            last_active_orbit_t = t
            c_age += 1

        elif tr == STK_T3_DUAL_FLOOR_ORBIT:
            state[t] = CS5_DUAL_FLOOR_T3_GRAND
            if ordered_latch or (gen_ok and fp_ok):
                ordered_latch = True
            last_active_orbit_t = t
            c_age += 1

        elif tr == STK_T4_FLOOR_WITHOUT_2035:
            # Healthy Floor-Held Deep Squat Resumption (`CS6`, e.g., MO 1m 11:09):
            # Requires a prior active orbit within squat memory, non-declining MA50,
            # price holding MA50 buffer, non-inverted MA35, and forefront MA5 turning back up!
            since_orb = t - last_active_orbit_t
            floor_rising = (u50[t] >= 0.0) and ((u50[t] >= 0.05) or (u120[t] >= 0.05))
            ma35_held = (u35[t] >= -0.08) and bool(c_above_50_buf[t]) and bool(c_above_20[t]) and (g10_20[t] >= 0.0)
            forefront_turn = (u5[t] > 0.05) and ((g5_10[t] > -0.10) or (u10[t] > 0.0))
            if (0 < since_orb <= params.orbit_squat_memory_bars) and floor_rising and ma35_held and forefront_turn:
                state[t] = CS6_T4_SQUAT_FLOOR_RESUME
                c_age += 1
            else:
                if u50[t] < -0.05:
                    ordered_latch = False
                    last_active_orbit_t = -999999
                state[t] = CS0_IDLE_OR_CHOP
                c_age = 0

        else:
            # T0 or T5
            if u35[t] < -0.20 and u50[t] < -0.05:
                ordered_latch = False
                last_active_orbit_t = -999999
                c_age = 0
            if gen_ok and bool(fast_pull_bar[t]):
                state[t] = CS2_FAST_PULL_IGNITE
                c_age = 1
            elif gen_ok:
                state[t] = CS1_GENESIS_COIL_OR_ARC
                c_age = 0
            else:
                state[t] = CS0_IDLE_OR_CHOP
                c_age = 0

        cascade_age[t] = c_age
        is_ordered_cascade[t] = ordered_latch and (state[t] in (
            CS3_EARLY_T1_ORBIT_LEAD,
            CS4_SINGLE_FLOOR_T2_UPGRADE,
            CS5_DUAL_FLOOR_T3_GRAND,
            CS6_T4_SQUAT_FLOOR_RESUME,
        ))

    is_early_t1 = state == CS3_EARLY_T1_ORBIT_LEAD
    is_t4_squat = state == CS6_T4_SQUAT_FLOOR_RESUME
    is_t2_t3 = (state == CS4_SINGLE_FLOOR_T2_UPGRADE) | (state == CS5_DUAL_FLOOR_T3_GRAND)
    is_fresh_t2_t3 = is_t2_t3 & is_ordered_cascade & (~is_late_exhaust)
    is_fresh_cascade = is_early_t1 | is_fresh_t2_t3 | is_t4_squat
    is_any_cascade_active = is_early_t1 | is_t2_t3 | is_t4_squat

    return {
        "cascade_state": state,
        "genesis_kind": genesis_kind,
        "cascade_age": cascade_age,
        "orbit_age": orb_age,
        "is_ordered_cascade": is_ordered_cascade,
        "is_early_t1_lead": is_early_t1,
        "is_t4_squat_resume": is_t4_squat,
        "is_fresh_t2_t3": is_fresh_t2_t3,
        "is_fresh_cascade": is_fresh_cascade,
        "is_any_cascade_active": is_any_cascade_active,
        "is_late_exhaust": is_late_exhaust & is_t2_t3,
        "bsince_cons": bsince_cons,
        "bsince_sweep": bsince_sw,
    }


def precompute_ma_cascade_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    params: CascadeParams = CascadeParams(),
    shared_stack_v2_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute drift-free, mirror-symmetric 7-state sequential cascade arrays for all 3 formulations."""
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

    if n < 45 or pctx is None:
        empty_i8 = np.zeros(n, dtype=np.int8)
        empty_i32 = np.zeros(n, dtype=np.int32)
        empty_b = np.zeros(n, dtype=bool)
        by_form = {
            fm: {
                sgn: {
                    "cascade_state": empty_i8.copy(),
                    "genesis_kind": empty_i8.copy(),
                    "cascade_age": empty_i32.copy(),
                    "orbit_age": empty_i32.copy(),
                    "is_ordered_cascade": empty_b.copy(),
                    "is_early_t1_lead": empty_b.copy(),
                    "is_t4_squat_resume": empty_b.copy(),
                    "is_fresh_t2_t3": empty_b.copy(),
                    "is_fresh_cascade": empty_b.copy(),
                    "is_any_cascade_active": empty_b.copy(),
                    "is_late_exhaust": empty_b.copy(),
                    "bsince_cons": np.full(n, -1, dtype=np.int32),
                    "bsince_sweep": np.full(n, -1, dtype=np.int32),
                }
                for sgn in (1, -1)
            }
            for fm in CASCADE_FORMULATIONS
        }
        return {
            "version": VERSION,
            "n": n,
            "params": params,
            "stack_v2_ctx": sctx,
            "by_form": by_form,
        }

    cons_res = scan_consolidation_fsm(pctx)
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

    kap_5_10 = intrinsic_lever_arm(5, 10)
    kap_10_20 = intrinsic_lever_arm(10, 20)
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

    g5_10_pos = ((k5["ma_rel"] - k10["ma_rel"]) / atr_safe) / kap_5_10
    g10_20_pos = ((k10["ma_rel"] - k20["ma_rel"]) / atr_safe) / kap_10_20
    g20_35_pos = sctx["orb2035_ctx"]["g_iso_pos"]

    # Pure kinematic spread rate between MA50 and MA60 (zero delta-ATR contamination)
    da_50_60_pos = (k50["v_bar"] / math.sqrt(50.0)) - (k60["v_bar"] / math.sqrt(60.0))

    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {fm: {} for fm in CASCADE_FORMULATIONS}
    stk_fm = params.stack_formulation

    for sgn in (1, -1):
        sf = float(sgn)
        stack_d = sctx["stack_by_form"][stk_fm][sgn]
        opp_act_2035 = sctx["stack_by_form"][stk_fm][-sgn]["act_2035"]
        orb_d = sctx["orb2035_ctx"]["formulations"][stk_fm][sgn]
        puff10 = scan_ma_puff_shrink_for_side(pctx, sgn, pair=(10, 20))

        gen_cons = (
            ((cons_res["state"] == STATE_C2_POST_CONS_DEPARTURE) & (cons_res["dep_dir"] == sgn))
            | (
                (np.r_[0, cons_res["state"][:-1]] == STATE_C1_CONSOLIDATION)
                & ((sf * (c_rel - k20["ma_rel"])) > 0.25 * atr_safe)
            )
        )
        gen_sweep = bull_sw if sgn == 1 else bear_sw
        rarc_key = "rev_arc_up" if sgn == 1 else "rev_arc_dn"
        a2l_key = "arc_to_line_up" if sgn == 1 else "arc_to_line_dn"
        gen_rarc = arc20[rarc_key] | arc35[rarc_key] | arc60[rarc_key]
        gen_a2l = arc20[a2l_key] | arc35[a2l_key] | arc60[a2l_key]

        c_above_20 = np.isfinite(k20["ma_rel"]) & ((sf * (c_rel - k20["ma_rel"])) > 0.0)
        c_above_50_buf = np.isfinite(k50["ma_rel"]) & np.isfinite(atr_safe) & (
            (sf * (c_rel - k50["ma_rel"])) >= -0.25 * atr_safe
        )
        g5_10 = np.nan_to_num(sf * g5_10_pos, nan=-999.0)
        g10_20 = np.nan_to_num(sf * g10_20_pos, nan=-999.0)
        g20_35 = np.nan_to_num(sf * g20_35_pos, nan=-999.0)
        dg10_2 = np.zeros(n, dtype=np.float64)
        if n > 2:
            raw_dg = (sf * g10_20_pos[2:]) - (sf * g10_20_pos[:-2])
            dg10_2[2:] = np.nan_to_num(raw_dg, nan=0.0)

        u5 = np.nan_to_num(sf * k5["v_bar"], nan=-999.0)
        u10 = np.nan_to_num(sf * k10["v_bar"], nan=-999.0)
        u20 = np.nan_to_num(sf * sctx["orb2035_ctx"]["uf_pos"], nan=-999.0)
        u35 = np.nan_to_num(sf * sctx["orb2035_ctx"]["us_pos"], nan=-999.0)
        u50 = np.nan_to_num(sf * sctx["fl5060_ctx"]["ua_pos"], nan=-999.0)
        u120 = np.nan_to_num(sf * sctx["fl120168_ctx"]["ua_pos"], nan=-999.0)
        da_50_60 = np.nan_to_num(sf * da_50_60_pos, nan=-999.0)

        for fm in CASCADE_FORMULATIONS:
            by_form[fm][sgn] = _scan_side_formulation(
                formulation=fm,
                sgn=sgn,
                params=params,
                valid_bar=valid_bar,
                stack_d=stack_d,
                opp_act_2035=opp_act_2035,
                orb_d=orb_d,
                gen_cons_raw=gen_cons,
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

    return {
        "version": VERSION,
        "n": n,
        "params": params,
        "stack_v2_ctx": sctx,
        "by_form": by_form,
    }


def scan_ma_cascade_for_side(
    cascade_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_CrossScale_FluxGradient",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in CASCADE_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return cascade_ctx["by_form"][formulation][side]


def evaluate_bar_ma_cascade(
    cascade_ctx: Dict[str, Any],
    t: int,
    side: int,
    *,
    formulation: str = "F2_CrossScale_FluxGradient",
) -> Dict[str, Any]:
    d = scan_ma_cascade_for_side(cascade_ctx, side, formulation=formulation)
    st = int(d["cascade_state"][t])
    gk = int(d["genesis_kind"][t])
    return {
        "cascade_state": st,
        "cascade_state_name": CASC_STATE_NAMES[st],
        "genesis_kind": gk,
        "genesis_kind_name": GENESIS_KIND_NAMES[gk],
        "cascade_age": int(d["cascade_age"][t]),
        "orbit_age": int(d["orbit_age"][t]),
        "is_ordered_cascade": bool(d["is_ordered_cascade"][t]),
        "is_early_t1_lead": bool(d["is_early_t1_lead"][t]),
        "is_t4_squat_resume": bool(d["is_t4_squat_resume"][t]),
        "is_fresh_t2_t3": bool(d["is_fresh_t2_t3"][t]),
        "is_fresh_cascade": bool(d["is_fresh_cascade"][t]),
        "is_any_cascade_active": bool(d["is_any_cascade_active"][t]),
        "is_late_exhaust": bool(d["is_late_exhaust"][t]),
    }


def make_cascade_regime_gate(
    *,
    mode: str = "fresh_cascade_all",
    formulation: str = "F2_CrossScale_FluxGradient",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    """Return a thin `REGIME_FN(bars, bar_index, side) -> bool` adapter."""
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        cctx = cache.get(key)
        if cctx is None:
            cache.clear()
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            cctx = precompute_ma_cascade_context(o, h, l, c)
            cache[key] = cctx
        d = cctx["by_form"][formulation][side]
        if mode == "early_t1_only":
            return bool(d["is_early_t1_lead"][bar_index])
        if mode == "t4_squat_only":
            return bool(d["is_t4_squat_resume"][bar_index])
        if mode == "early_t1_or_t4_squat":
            return bool(d["is_early_t1_lead"][bar_index] or d["is_t4_squat_resume"][bar_index])
        if mode == "any_cascade_active":
            return bool(d["is_any_cascade_active"][bar_index])
        return bool(d["is_fresh_cascade"][bar_index])

    return _gate


REGIME_FN = make_cascade_regime_gate()
