r"""Dual-Scale Isomorphic Rail Deep-Squat & Top-Deceleration-Arc State Machine
(`rail_deep_squat_arc_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (ZPJ 4-Sample Archetype: `DCE.p s120m`, `SSE.000852 s120m`,
`SSE.000852 30m`, `SHFE.sn s60m` + their `2x` `MA20-35` deep-pocket counterparts):
  In an established trend where an outer twin-MA corridor rail stays intact, a deep counter-trend
  rebound pulls fast MAs deeply across the inner rail toward the outer rail WITHOUT closing past
  the outer rail; the rebound decelerates into a curved top reversal arc (`rev_arc_same`) and
  fast `MA3` re-crosses back to the trend side on a clean directional Good-K. Once price breaks
  the pre-pullback trend extreme (`pre_ext`), the wave enters its late exhaustion zone.

Two Isomorphic Scales on One Shared Causal Engine:
  1. `SCALE_20_35_DEEP_POCKET` (Scale A · `2x` TF perspective):
     - Rail: `twin_ma_floor_fsm(20, 35)` + `g(20, 35) > 0.10`.
     - Deep squat: price penetrates `>= 0.15 ATR` past `MA20` toward `MA35` (or `g(3, 20) < 0`)
       while `MA3 < MA10` (or `u5 < 0`), closing intact within `MA35`.
     - Top deceleration arc: `MA5` `rev_arc_same` (`scan_ma_arc(pctx, 5)`).
     - Resume confirm: `g(3, 10) > 0`, `u3 > 0`, `(u5 >= -0.10 or du5 > 0)` + Good-K.
  2. `SCALE_50_60_BIG_MA10_S` (Scale B · `1x` TF perspective):
     - Rail: `twin_ma_floor_fsm(50, 60)` + `twin_ma_floor_fsm(120, 168)` co-trending.
     - Deep squat: `MA10` crosses counter-side of `MA20` (`g(10, 20) < 0`) or `u10 < 0` for
       `>= 4` bars, AND `MA3` crosses `MA20` (`g(3, 20) < 0`), closing intact within `MA60`.
     - Top deceleration arc: `MA10` `rev_arc_same` (`scan_ma_arc(pctx, 10)`).
     - Resume confirm: `g(3, 20) > 0` (within `6` bars of re-cross), `u3 > 0`, `u5 > 0`,
       `(u10 >= -0.15 or du10 > 0)` + Good-K.

5-State Causal Lifecycle (`RDS0..RDS4` per polarity `sgn in {+1, -1}`):
  - `RDS0_IDLE` (`0`): Rail inactive or pullback invalidated by closing beyond outer rail.
  - `RDS1_REBOUND_TO_RAIL` (`1`): Active deep pullback inside intact rail (also usable as a
    counter-trend veto mask against rebound-top false entries).
  - `RDS2_TOP_ARC_ARMED` (`2`): Top deceleration reversal arc (`rev_arc_same`) confirmed inside
    the active deep pullback wave while respecting the outer rail.
  - `RDS3_RESUME_CONFIRM` (`3`): Fast `MA3` re-crosses back to trend side with aligned Good-K.
  - `RDS4_POST_PREEXT_LATE` (`4`): Post-resume close beyond `pre_ext` (late exhaustion zone).

Three Competing Zero-Patch Formulations (`D-68`):
  - `F1_Core_TopArc_Resume`: `floor >= 1`, outer rail close tolerance (`-0.15A` / `-0.25A`),
    requires top deceleration arc (`rev_arc_same`).
  - `F2_StrictRailHold_TopArc` (Main): `floor == FLOOR_ACTIVE (2)` + zero close breach of outer
    rail (`c_to_outer >= 0.0` throughout the wave) + requires top deceleration arc.
  - `F3_NoTopArc_Control` (Ablation): Identical to `F2` but removes the `rev_arc_same` requirement.

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO position sizing, ZERO
    `entries/` or `exits/` imports, ZERO `pandas`, ZERO calendar-time/gap parameters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`), and strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (
    STATE_S2_CRUISE_FLOOR,
    precompute_twin_floor_context,
    scan_twin_floor_for_side,
)

VERSION = "1.0.0-rail-deep-squat-arc"

RDS0_IDLE = 0
RDS1_REBOUND_TO_RAIL = 1
RDS2_TOP_ARC_ARMED = 2
RDS3_RESUME_CONFIRM = 3
RDS4_POST_PREEXT_LATE = 4

RDS_STATE_NAMES: Dict[int, str] = {
    RDS0_IDLE: "RDS0_IDLE",
    RDS1_REBOUND_TO_RAIL: "RDS1_REBOUND_TO_RAIL",
    RDS2_TOP_ARC_ARMED: "RDS2_TOP_ARC_ARMED",
    RDS3_RESUME_CONFIRM: "RDS3_RESUME_CONFIRM",
    RDS4_POST_PREEXT_LATE: "RDS4_POST_PREEXT_LATE",
}

SCALE_20_35_DEEP_POCKET = "SCALE_20_35_DEEP_POCKET"
SCALE_50_60_BIG_MA10_S = "SCALE_50_60_BIG_MA10_S"
ALL_RDS_SCALES: Tuple[str, ...] = (
    SCALE_20_35_DEEP_POCKET,
    SCALE_50_60_BIG_MA10_S,
)

F1_CORE_TOPARC_RESUME = "F1_Core_TopArc_Resume"
F2_STRICT_RAILHOLD_TOPARC = "F2_StrictRailHold_TopArc"
F3_NO_TOPARC_CONTROL = "F3_NoTopArc_Control"
ALL_RDS_FORMULATIONS: Tuple[str, ...] = (
    F1_CORE_TOPARC_RESUME,
    F2_STRICT_RAILHOLD_TOPARC,
    F3_NO_TOPARC_CONTROL,
)

_REQUIRED_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168)

_SCALE_SPECS: Dict[str, Dict[str, Any]] = {
    SCALE_20_35_DEEP_POCKET: {
        "rail_pair": (20, 35),
        "macro_pair": None,
        "inner_p": 20,
        "outer_p": 35,
        "arc_p": 5,
        "recross_ref_p": 10,
        "min_rail_gap": 0.10,
        "f1_outer_tol": -0.15,
        "max_wave_age": 24,
        "max_arc_age": 8,
        "max_recross_age": 6,
        "pre_ext_lookback": 20,
        "post_preext_horizon": 20,
    },
    SCALE_50_60_BIG_MA10_S: {
        "rail_pair": (50, 60),
        "macro_pair": (120, 168),
        "inner_p": 20,
        "outer_p": 60,
        "arc_p": 10,
        "recross_ref_p": 20,
        "min_rail_gap": 0.0,
        "f1_outer_tol": -0.25,
        "max_wave_age": 36,
        "max_arc_age": 12,
        "max_recross_age": 6,
        "pre_ext_lookback": 25,
        "post_preext_horizon": 25,
    },
}


def _scan_scale_formulation_side(
    pctx: Dict[str, Any],
    floor_states: Dict[Tuple[int, int], Dict[int, np.ndarray]],
    arc_by_p: Dict[int, Dict[str, np.ndarray]],
    scale: str,
    formulation: str,
    sgn: int,
) -> Dict[str, np.ndarray]:
    """Strictly causal, bit-exact mirror-symmetric single-scale scanner."""
    spec = _SCALE_SPECS[scale]
    n = int(pctx["n"])
    o_rel: np.ndarray = pctx["o_rel"]
    h_rel: np.ndarray = pctx["h_rel"]
    l_rel: np.ndarray = pctx["l_rel"]
    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]

    fsgn = float(sgn)
    dir_o = fsgn * o_rel
    dir_c = fsgn * c_rel
    dir_ext_same = h_rel if sgn == 1 else -l_rel
    dir_ext_opp = l_rel if sgn == 1 else -h_rel
    rng = h_rel - l_rel

    ma_dir: Dict[int, np.ndarray] = {}
    u_dir: Dict[int, np.ndarray] = {}
    for p in _REQUIRED_PERIODS:
        kin = ensure_period(pctx, p)
        ma_dir[p] = fsgn * kin["ma_rel"]
        u_dir[p] = fsgn * kin["v_tilde"]

    rail_pair: Tuple[int, int] = spec["rail_pair"]
    macro_pair = spec["macro_pair"]
    inner_p: int = spec["inner_p"]
    outer_p: int = spec["outer_p"]
    arc_p: int = spec["arc_p"]
    recross_ref_p: int = spec["recross_ref_p"]

    f_rail = floor_states[rail_pair][sgn] if rail_pair in floor_states else None
    f_macro = floor_states[macro_pair][sgn] if (macro_pair is not None and macro_pair in floor_states) else None
    rev_arc_same = arc_by_p[arc_p]["rev_arc_up"] if sgn == 1 else arc_by_p[arc_p]["rev_arc_dn"]

    strict_mode = formulation in (F2_STRICT_RAILHOLD_TOPARC, F3_NO_TOPARC_CONTROL)
    require_top_arc = formulation in (F1_CORE_TOPARC_RESUME, F2_STRICT_RAILHOLD_TOPARC)
    outer_tol = 0.0 if strict_mode else float(spec["f1_outer_tol"])
    min_rail_gap = float(spec["min_rail_gap"])
    max_wave_age = int(spec["max_wave_age"])
    max_arc_age = int(spec["max_arc_age"])
    max_recross_age = int(spec["max_recross_age"])
    pre_ext_lb = int(spec["pre_ext_lookback"])
    post_preext_h = int(spec["post_preext_horizon"])

    state = np.zeros(n, dtype=np.int8)
    is_rebound_to_rail = np.zeros(n, dtype=bool)
    is_top_arc_armed = np.zeros(n, dtype=bool)
    is_resume_confirm = np.zeros(n, dtype=bool)
    is_resume_first = np.zeros(n, dtype=bool)
    is_post_preext_late = np.zeros(n, dtype=bool)
    pre_ext_arr = np.full(n, np.nan, dtype=np.float64)
    post_preext_bars = np.zeros(n, dtype=np.int16)

    wave_active = False
    wave_start = -1
    wave_squat_met = False
    wave_ma3_dipped = False
    wave_u10_neg_bars = 0
    wave_min_ext_inner = 1e9
    wave_last_arc_idx = -999999
    wave_recross_idx = -999999
    wave_resumed = False
    wave_pre_ext = np.nan
    post_break_active = False
    post_break_start = -1

    is_scale_b = scale == SCALE_50_60_BIG_MA10_S

    for i in range(1, n):
        a = float(atr[i])
        if not (np.isfinite(a) and a > 0.0):
            continue
        m3 = float(ma_dir[3][i])
        m5 = float(ma_dir[5][i])
        m10 = float(ma_dir[10][i])
        m20 = float(ma_dir[20][i])
        m_inner = float(ma_dir[inner_p][i])
        m_outer = float(ma_dir[outer_p][i])
        if not (
            np.isfinite(m3)
            and np.isfinite(m5)
            and np.isfinite(m10)
            and np.isfinite(m20)
            and np.isfinite(m_inner)
            and np.isfinite(m_outer)
        ):
            continue

        # 1. Rail & macro background validity
        if is_scale_b:
            rail_st = int(f_rail[i])
            rail_ok = (rail_st == STATE_S2_CRUISE_FLOOR) if strict_mode else (rail_st >= 1)
            if rail_ok and macro_pair is not None:
                m120 = float(ma_dir[macro_pair[0]][i])
                m168 = float(ma_dir[macro_pair[1]][i])
                g_macro = (m120 - m168) / a if (np.isfinite(m120) and np.isfinite(m168)) else np.nan
                mac_st = int(f_macro[i]) if f_macro is not None else 0
                if not (mac_st >= 1 or (np.isfinite(g_macro) and g_macro > 0.0)):
                    rail_ok = False
        else:
            # Scale A (MA20-35 deep pocket): pure geometric corridor continuity
            # (avoids twin_ma_floor_fsm(20,35) S4->0 flicker during deep MA20 pause)
            g20_35 = (float(ma_dir[20][i]) - float(ma_dir[35][i])) / a
            u35 = float(u_dir[35][i])
            min_g2035 = 0.20 if strict_mode else 0.10
            min_u35 = 0.15 if strict_mode else 0.0
            rail_ok = (
                np.isfinite(g20_35)
                and g20_35 > min_g2035
                and np.isfinite(u35)
                and u35 > min_u35
            )

        c_to_outer = (float(dir_c[i]) - m_outer) / a
        outer_held = c_to_outer >= outer_tol

        if (not rail_ok) or (not outer_held):
            wave_active = False
            wave_start = -1
            wave_squat_met = False
            wave_ma3_dipped = False
            wave_u10_neg_bars = 0
            wave_min_ext_inner = 1e9
            wave_last_arc_idx = -999999
            wave_recross_idx = -999999
            wave_resumed = False
            wave_pre_ext = np.nan
            post_break_active = False
            post_break_start = -1
            continue

        g3_10 = (m3 - m10) / a
        g3_20 = (m3 - m20) / a
        g10_20 = (m10 - m20) / a
        ext_to_inner = (float(dir_ext_opp[i]) - m_inner) / a
        u3 = float(u_dir[3][i])
        u5 = float(u_dir[5][i])
        u10 = float(u_dir[10][i])
        u5_prev = float(u_dir[5][i - 1])
        u10_prev = float(u_dir[10][i - 1])
        du5 = u5 - u5_prev if (np.isfinite(u5) and np.isfinite(u5_prev)) else np.nan
        du10 = u10 - u10_prev if (np.isfinite(u10) and np.isfinite(u10_prev)) else np.nan

        # 2. Check post-pre-extreme exhaustion from prior resumed wave
        if post_break_active:
            elapsed_pb = i - post_break_start
            if elapsed_pb <= post_preext_h:
                is_post_preext_late[i] = True
                post_preext_bars[i] = int(elapsed_pb)
                pre_ext_arr[i] = wave_pre_ext
            else:
                post_break_active = False

        # 3. Detect start of a new deep-squat pullback wave
        if is_scale_b:
            pullback_trigger = (g3_20 < 0.0) or (g10_20 < 0.0)
        else:
            pullback_trigger = (ext_to_inner <= -0.15) or (g3_20 < 0.0) or (g3_10 < 0.0 and ext_to_inner <= 0.0)

        if not wave_active:
            if pullback_trigger:
                wave_active = True
                wave_start = i
                wave_squat_met = False
                wave_ma3_dipped = False
                wave_u10_neg_bars = 0
                wave_min_ext_inner = ext_to_inner
                wave_last_arc_idx = -999999
                wave_recross_idx = -999999
                wave_resumed = False
                w0 = max(0, i - pre_ext_lb)
                wave_pre_ext = float(np.max(dir_ext_same[w0 : i + 1]))
                post_break_active = False
                post_break_start = -1
        else:
            # Expire stale wave
            if (i - wave_start) > max_wave_age and not wave_resumed:
                if pullback_trigger:
                    wave_start = i
                    wave_squat_met = False
                    wave_ma3_dipped = False
                    wave_u10_neg_bars = 0
                    wave_min_ext_inner = ext_to_inner
                    wave_last_arc_idx = -999999
                    wave_recross_idx = -999999
                    w0 = max(0, i - pre_ext_lb)
                    wave_pre_ext = float(np.max(dir_ext_same[w0 : i + 1]))
                else:
                    wave_active = False
                    continue

        if not wave_active:
            if is_post_preext_late[i]:
                state[i] = RDS4_POST_PREEXT_LATE
            continue

        pre_ext_arr[i] = wave_pre_ext

        # 4. Update causal wave metrics
        if ext_to_inner < wave_min_ext_inner:
            wave_min_ext_inner = ext_to_inner

        if is_scale_b:
            if g3_20 < 0.0:
                wave_ma3_dipped = True
            if np.isfinite(u10) and u10 < 0.0:
                wave_u10_neg_bars += 1
            if wave_ma3_dipped and (g10_20 < 0.0 or wave_u10_neg_bars >= 4):
                wave_squat_met = True
        else:
            if (g3_10 < 0.0) or (g3_20 < 0.0) or (np.isfinite(u5) and u5 < 0.0):
                wave_ma3_dipped = True
            if wave_ma3_dipped and (wave_min_ext_inner <= -0.15 or g3_20 < 0.0):
                wave_squat_met = True

        if bool(rev_arc_same[i]):
            wave_last_arc_idx = i

        arc_fresh = (i - wave_last_arc_idx) <= max_arc_age

        # Track MA3 re-cross back to trend side of recross_ref_p
        g_recross = g3_20 if recross_ref_p == 20 else g3_10
        m3_prev = float(ma_dir[3][i - 1])
        mref_prev = float(ma_dir[recross_ref_p][i - 1])
        g_recross_prev = (m3_prev - mref_prev) / max(float(atr[i - 1]), 1e-12) if (
            np.isfinite(m3_prev) and np.isfinite(mref_prev) and np.isfinite(atr[i - 1]) and atr[i - 1] > 0.0
        ) else np.nan
        if g_recross > 0.0 and (
            (np.isfinite(g_recross_prev) and g_recross_prev <= 0.0)
            or (wave_ma3_dipped and wave_recross_idx < wave_start)
        ):
            wave_recross_idx = i

        recross_fresh = (g_recross > 0.0) and (0 <= (i - wave_recross_idx) <= max_recross_age)

        # 5. If wave already resumed, check for pre_ext breakout -> RDS4_POST_PREEXT_LATE
        if wave_resumed:
            if (not post_break_active) and np.isfinite(wave_pre_ext) and float(dir_c[i]) > wave_pre_ext:
                post_break_active = True
                post_break_start = i
                is_post_preext_late[i] = True
                post_preext_bars[i] = 0
                state[i] = RDS4_POST_PREEXT_LATE
            elif post_break_active:
                state[i] = RDS4_POST_PREEXT_LATE
            # Reset wave cleanly if a brand-new deep pullback starts after resume
            if is_scale_b and g3_20 < -0.25 and (i - wave_recross_idx) >= 3:
                wave_start = i
                wave_squat_met = False
                wave_ma3_dipped = True
                wave_u10_neg_bars = 1 if (np.isfinite(u10) and u10 < 0.0) else 0
                wave_min_ext_inner = ext_to_inner
                wave_last_arc_idx = i if bool(rev_arc_same[i]) else -999999
                wave_recross_idx = -999999
                wave_resumed = False
                w0 = max(0, i - pre_ext_lb)
                wave_pre_ext = float(np.max(dir_ext_same[w0 : i + 1]))
                post_break_active = False
            elif (not is_scale_b) and ext_to_inner <= -0.15 and g3_10 < 0.0 and (i - wave_recross_idx) >= 3:
                wave_start = i
                wave_squat_met = True
                wave_ma3_dipped = True
                wave_min_ext_inner = ext_to_inner
                wave_last_arc_idx = i if bool(rev_arc_same[i]) else -999999
                wave_recross_idx = -999999
                wave_resumed = False
                w0 = max(0, i - pre_ext_lb)
                wave_pre_ext = float(np.max(dir_ext_same[w0 : i + 1]))
                post_break_active = False
            continue

        # 6. Active pre-resume states (RDS1 / RDS2 / RDS3)
        if wave_squat_met:
            is_rebound_to_rail[i] = True
            state[i] = RDS1_REBOUND_TO_RAIL
            if arc_fresh:
                is_top_arc_armed[i] = True
                state[i] = RDS2_TOP_ARC_ARMED

        # 7. Check Good-K resumption confirmation (RDS3)
        body_atr = (float(dir_c[i]) - float(dir_o[i])) / a
        close_pos = (float(dir_c[i]) - float(dir_ext_opp[i])) / max(float(rng[i]), 1e-12)
        dc_pos = float(dir_c[i]) > float(dir_c[i - 1])
        good_k = (body_atr >= 0.25) and dc_pos and (close_pos >= 0.55)

        if is_scale_b:
            ma_align_ok = (
                np.isfinite(u3)
                and u3 > 0.0
                and np.isfinite(u5)
                and u5 > 0.0
                and ((np.isfinite(u10) and u10 >= -0.15) or (np.isfinite(du10) and du10 > 0.0))
            )
        else:
            ma_align_ok = (
                np.isfinite(u3)
                and u3 > 0.0
                and ((np.isfinite(u5) and u5 >= -0.10) or (np.isfinite(du5) and du5 > 0.0))
            )

        arc_gate_ok = arc_fresh if require_top_arc else True

        if wave_squat_met and arc_gate_ok and recross_fresh and ma_align_ok and good_k:
            is_resume_confirm[i] = True
            is_resume_first[i] = True
            state[i] = RDS3_RESUME_CONFIRM
            wave_resumed = True
            # Check immediate same-bar pre_ext break
            if np.isfinite(wave_pre_ext) and float(dir_c[i]) > wave_pre_ext:
                post_break_active = True
                post_break_start = i

    return {
        "state": state,
        "is_rebound_to_rail": is_rebound_to_rail,
        "is_top_arc_armed": is_top_arc_armed,
        "is_resume_confirm": is_resume_confirm,
        "is_resume_first": is_resume_first,
        "is_post_preext_late": is_post_preext_late,
        "pre_ext_dir": pre_ext_arr,
        "post_preext_bars": post_preext_bars,
    }


def precompute_rail_deep_squat_arc_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    scales: Sequence[str] = ALL_RDS_SCALES,
    formulations: Sequence[str] = ALL_RDS_FORMULATIONS,
    shared_prim_ctx: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Precompute shared primitives, twin-MA floor rails, reversal arcs, and dual-scale FSMs."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(opens, highs, lows, closes, periods=_REQUIRED_PERIODS)
    )
    for p in _REQUIRED_PERIODS:
        ensure_period(pctx, p)

    # Determine required twin-MA floor pairs and arc periods
    needed_pairs = set()
    needed_arcs = set()
    for sc in scales:
        if sc not in _SCALE_SPECS:
            raise ValueError(f"Unknown scale: {sc!r}")
        sp = _SCALE_SPECS[sc]
        if sc == SCALE_50_60_BIG_MA10_S:
            needed_pairs.add(sp["rail_pair"])
            if sp["macro_pair"] is not None:
                needed_pairs.add(sp["macro_pair"])
        needed_arcs.add(sp["arc_p"])

    floor_states: Dict[Tuple[int, int], Dict[int, np.ndarray]] = {}
    for pair in sorted(needed_pairs):
        fctx = precompute_twin_floor_context(
            opens, highs, lows, closes, pair=pair, shared_prim_ctx=pctx
        )
        floor_states[pair] = {
            1: scan_twin_floor_for_side(fctx, 1)["state"],
            -1: scan_twin_floor_for_side(fctx, -1)["state"],
        }

    arc_by_p: Dict[int, Dict[str, np.ndarray]] = {
        p: scan_ma_arc(pctx, p) for p in sorted(needed_arcs)
    }

    by_scale: Dict[str, Dict[str, Dict[int, Dict[str, np.ndarray]]]] = {}
    for sc in scales:
        by_scale[sc] = {}
        for fm in formulations:
            if fm not in ALL_RDS_FORMULATIONS:
                raise ValueError(f"Unknown formulation: {fm!r}")
            by_scale[sc][fm] = {
                1: _scan_scale_formulation_side(pctx, floor_states, arc_by_p, sc, fm, 1),
                -1: _scan_scale_formulation_side(pctx, floor_states, arc_by_p, sc, fm, -1),
            }

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "floor_states": floor_states,
        "arc_by_p": arc_by_p,
        "by_scale": by_scale,
    }


def scan_rail_deep_squat_arc_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    scale: str = SCALE_50_60_BIG_MA10_S,
    formulation: str = F2_STRICT_RAILHOLD_TOPARC,
) -> Dict[str, np.ndarray]:
    """Return full bar-by-bar state & flag arrays for `(scale, formulation, sgn)`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn!r}")
    return ctx["by_scale"][scale][formulation][sgn]


def evaluate_bar_rail_deep_squat_arc(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    scale: str = SCALE_50_60_BIG_MA10_S,
    formulation: str = F2_STRICT_RAILHOLD_TOPARC,
) -> Dict[str, Any]:
    """Evaluate single bar `j` for `(scale, formulation, sgn)`."""
    d = scan_rail_deep_squat_arc_for_side(ctx, sgn, scale=scale, formulation=formulation)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": RDS_STATE_NAMES[st],
        "is_rebound_to_rail": bool(d["is_rebound_to_rail"][j]),
        "is_top_arc_armed": bool(d["is_top_arc_armed"][j]),
        "is_resume_confirm": bool(d["is_resume_confirm"][j]),
        "is_resume_first": bool(d["is_resume_first"][j]),
        "is_post_preext_late": bool(d["is_post_preext_late"][j]),
        "post_preext_bars": int(d["post_preext_bars"][j]),
    }


def make_rail_deep_squat_arc_gate(
    scale: str = SCALE_50_60_BIG_MA10_S,
    formulation: str = F2_STRICT_RAILHOLD_TOPARC,
    mode: str = "resume_confirm",
) -> Callable[[Dict[str, Any], int, int], bool]:
    """Build a thin boolean regime gate for `quant_lib/strategies/` recipes.

    Modes:
      - `"resume_confirm"`: True on `RDS3_RESUME_CONFIRM` (`is_resume_confirm[j]`).
      - `"top_arc_armed"`: True when `is_top_arc_armed[j]` or `is_resume_confirm[j]`.
      - `"veto_counter_rebound"`: True when opposite side is NOT in `RDS1_REBOUND_TO_RAIL`
        (blocks counter-trend entries fired into an intact macro rail rebound).
      - `"not_post_preext_late"`: True when NOT in `RDS4_POST_PREEXT_LATE`.
    """
    if scale not in _SCALE_SPECS:
        raise ValueError(f"Unknown scale: {scale!r}")
    if formulation not in ALL_RDS_FORMULATIONS:
        raise ValueError(f"Unknown formulation: {formulation!r}")

    def _gate(ctx: Dict[str, Any], j: int, sgn: int) -> bool:
        if mode == "resume_confirm":
            return bool(ctx["by_scale"][scale][formulation][sgn]["is_resume_confirm"][j])
        if mode == "top_arc_armed":
            d = ctx["by_scale"][scale][formulation][sgn]
            return bool(d["is_top_arc_armed"][j] or d["is_resume_confirm"][j])
        if mode == "veto_counter_rebound":
            d_opp = ctx["by_scale"][scale][formulation][-sgn]
            return not bool(d_opp["is_rebound_to_rail"][j])
        if mode == "not_post_preext_late":
            return not bool(ctx["by_scale"][scale][formulation][sgn]["is_post_preext_late"][j])
        raise ValueError(f"Unknown gate mode: {mode!r}")

    return _gate


REGIME_FN = precompute_rail_deep_squat_arc_context
