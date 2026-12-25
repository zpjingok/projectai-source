"""Stage B (§4 & §5): Three independent strictly-causal macro trend reconstruction methods
(M1 High-Low Structure, M2 Relative Retracement, M3 Causal Piecewise-Linear Path Fit),
three-way agreement matrix, §5 benchmark evaluation vs >=8 ATR reference moves, and
5-seed matched-volatility random-path control.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import pandas as pd

from config import (
    CUTOFF_TS,
    M1_SCALES,
    M2_ACTIVATION_ATR,
    M2_RETRACE_RATIOS,
    M3_KNOT_MAX_FRAC,
    M3_KNOT_MIN_FRAC,
    M3_MIN_SIDE_BARS,
    M3_TREND_R2_MIN,
    M3_TREND_SPAN_ATR_MIN,
    M3_WINDOWS,
    RECALL_ADV_RET_MIN,
    RECALL_COV_MIN,
    RECALL_IOU_MIN,
    SCALE_NAMES,
    SCALES,
    STAGE_B_RANDOM_SEEDS,
    TARGET_FRAG_MAX,
    TARGET_OVER_MERGE_MAX,
    TARGET_RECALL_RATE,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    safe_round,
    write_json,
)
from data_and_budget_audit import ContinuousRun


@dataclass(frozen=True)
class MacroSegment:
    """One extracted directional macro segment in run-local coordinates."""

    direction: int           # +1 or -1
    start_bar: int           # extreme or causal start bar
    end_bar: int             # extreme or causal end bar
    confirmed_start_at: int  # causal bar when segment started/entered
    confirmed_end_at: int    # causal bar when segment ended (-1 if right-censored)
    is_complete: bool        # True if end confirmed before run boundary


# ---------------------------------------------------------------------------
# Frozen W1 exact directional-change extractor (identical to upstream W1, self-contained for random control)
# ---------------------------------------------------------------------------

def extract_w1_exact(
    c_int: np.ndarray,
    v_num: np.ndarray,
    v_den: int,
    theta_2x: int,
) -> List[Tuple[int, int, int, int, int, str]]:
    """Exact integer W1 directional change matching upstream D13-NATURAL-WAVE-ATLAS-1617-01.

    Returns list of (direction, start_ext, start_conf, end_ext, end_conf, censoring_status).
    """
    n = len(c_int)
    if n < 2:
        return []
    c_list = c_int.tolist()
    v_list = v_num.tolist()
    scale_2den = 2 * int(v_den)
    th2 = int(theta_2x)

    hi_idx, hi_val, hi_v = 0, c_list[0], v_list[0]
    lo_idx, lo_val, lo_v = 0, c_list[0], v_list[0]
    state = 0
    start_idx = start_conf = cand_idx = -1
    cand_val = cand_v = 0
    t_resume = n

    for t in range(1, n):
        ct, vt = c_list[t], v_list[t]
        down_diff = hi_val - ct
        up_diff = ct - lo_val
        down_trig = (down_diff > 0) and (down_diff * scale_2den >= th2 * hi_v)
        up_trig = (up_diff > 0) and (up_diff * scale_2den >= th2 * lo_v)
        if down_trig or up_trig:
            if down_trig and up_trig:
                lhs_down = down_diff * lo_v
                lhs_up = up_diff * hi_v
                if lhs_down > lhs_up:
                    pick_down = True
                elif lhs_up > lhs_down:
                    pick_down = False
                else:
                    pick_down = hi_idx < lo_idx
            else:
                pick_down = down_trig
            if pick_down:
                state = -1
                start_idx, start_conf = hi_idx, t
                best_i, best_v = start_idx + 1, c_list[start_idx + 1]
                for k in range(start_idx + 2, t + 1):
                    if c_list[k] <= best_v:
                        best_v, best_i = c_list[k], k
                cand_idx, cand_val, cand_v = best_i, best_v, v_list[best_i]
            else:
                state = 1
                start_idx, start_conf = lo_idx, t
                best_i, best_v = start_idx + 1, c_list[start_idx + 1]
                for k in range(start_idx + 2, t + 1):
                    if c_list[k] >= best_v:
                        best_v, best_i = c_list[k], k
                cand_idx, cand_val, cand_v = best_i, best_v, v_list[best_i]
            t_resume = t + 1
            break
        if ct >= hi_val:
            hi_idx, hi_val, hi_v = t, ct, vt
        if ct <= lo_val:
            lo_idx, lo_val, lo_v = t, ct, vt

    if state == 0:
        return []

    waves: List[Tuple[int, int, int, int, int, str]] = []
    is_first = True
    for t in range(t_resume, n):
        ct, vt = c_list[t], v_list[t]
        if state == 1:
            if ct >= cand_val:
                cand_idx, cand_val, cand_v = t, ct, vt
            elif (cand_val - ct) * scale_2den >= th2 * cand_v:
                waves.append((1, start_idx, start_conf, cand_idx, t, "LEFT_CENSORED" if is_first else "UNCENSORED"))
                is_first = False
                state = -1
                start_idx, start_conf = cand_idx, t
                best_i, best_v = start_idx + 1, c_list[start_idx + 1]
                for k in range(start_idx + 2, t + 1):
                    if c_list[k] <= best_v:
                        best_v, best_i = c_list[k], k
                cand_idx, cand_val, cand_v = best_i, best_v, v_list[best_i]
        else:
            if ct <= cand_val:
                cand_idx, cand_val, cand_v = t, ct, vt
            elif (ct - cand_val) * scale_2den >= th2 * cand_v:
                waves.append((-1, start_idx, start_conf, cand_idx, t, "LEFT_CENSORED" if is_first else "UNCENSORED"))
                is_first = False
                state = 1
                start_idx, start_conf = cand_idx, t
                best_i, best_v = start_idx + 1, c_list[start_idx + 1]
                for k in range(start_idx + 2, t + 1):
                    if c_list[k] >= best_v:
                        best_v, best_i = c_list[k], k
                cand_idx, cand_val, cand_v = best_i, best_v, v_list[best_i]

    waves.append((state, start_idx, start_conf, cand_idx, -1, "LEFT_AND_RIGHT_CENSORED" if is_first else "RIGHT_CENSORED"))
    return waves


# ---------------------------------------------------------------------------
# §4.1 M1: Causal High-Low Structure Reconstruction (on W1-M and W1-L)
# ---------------------------------------------------------------------------

M1_STATE_CODES: Dict[str, int] = {
    "INSUFFICIENT_HISTORY": 0,
    "HH_HL": 1,
    "LH_LL": -1,
    "HH_LL": 2,
    "LH_HL": 3,
    "EQUAL_BOUNDARY": 4,
}


def compute_m1_structure_run(
    c_int: np.ndarray,
    atr60: np.ndarray,
    tick_size: float,
    w1_waves: List[Tuple[int, int, int, int, int, str]],
) -> Tuple[Dict[str, np.ndarray], List[MacroSegment], List[MacroSegment]]:
    """Strictly causal M1 High-Low structure on one continuous run from confirmed W1 pivots.

    Never reads any pivot before its causal confirmation bar.
    Returns (per_bar_arrays, structural_segments, causal_active_segments).
    """
    n = len(c_int)
    c_list = c_int.tolist()

    # Map causal confirmation bar -> list of (kind 'H'|'L', pivot_idx, pivot_c_int)
    # Strictly causal: pivot is registered ONLY at its confirmation bar!
    pivots_at: Dict[int, List[Tuple[str, int, int]]] = {}
    if w1_waves:
        d0, a0, sc0, _, _, _ = w1_waves[0]
        # Wave 0 start extreme is confirmed at sc0: if UP wave, start is confirmed Low; if DOWN, confirmed High
        pivots_at.setdefault(sc0, []).append(("L" if d0 == 1 else "H", a0, c_list[a0]))
        for d_w, _, _, d_idx, ec_idx, _ in w1_waves:
            if ec_idx >= 0:
                # End of UP wave is confirmed High at ec_idx; end of DOWN wave is confirmed Low at ec_idx
                pivots_at.setdefault(ec_idx, []).append(("H" if d_w == 1 else "L", d_idx, c_list[d_idx]))

    state_code = np.zeros(n, dtype=np.int8)
    macro_dir = np.zeros(n, dtype=np.int8)
    consec_cnt = np.zeros(n, dtype=np.int32)
    dist_h2_atr = np.full(n, np.nan, dtype=np.float32)
    dist_l2_atr = np.full(n, np.nan, dtype=np.float32)
    high_spd_atr = np.full(n, np.nan, dtype=np.float32)
    low_spd_atr = np.full(n, np.nan, dtype=np.float32)
    first_conf_bar = np.full(n, -1, dtype=np.int32)
    last_broken_bar = np.full(n, -1, dtype=np.int32)

    h1_i = h2_i = -1
    h1_c = h2_c = 0
    l1_i = l2_i = -1
    l1_c = l2_c = 0

    cur_dir = 0
    cur_consec = 0
    cur_enter = -1
    cur_origin_pivot = -1
    prev_broken = -1

    struct_segs: List[MacroSegment] = []
    active_segs: List[MacroSegment] = []

    for t in range(n):
        updated = False
        if t in pivots_at:
            for kind, pi, pc in pivots_at[t]:
                if kind == "H":
                    h1_i, h1_c = h2_i, h2_c
                    h2_i, h2_c = pi, pc
                else:
                    l1_i, l1_c = l2_i, l2_c
                    l2_i, l2_c = pi, pc
                updated = True

        if h1_i < 0 or l1_i < 0:
            sc = M1_STATE_CODES["INSUFFICIENT_HISTORY"]
            md = 0
        elif h2_c == h1_c or l2_c == l1_c:
            sc = M1_STATE_CODES["EQUAL_BOUNDARY"]
            md = 0
        elif h2_c > h1_c and l2_c > l1_c:
            sc = M1_STATE_CODES["HH_HL"]
            md = 1
        elif h2_c < h1_c and l2_c < l1_c:
            sc = M1_STATE_CODES["LH_LL"]
            md = -1
        elif h2_c > h1_c and l2_c < l1_c:
            sc = M1_STATE_CODES["HH_LL"]
            md = 0
        else:
            sc = M1_STATE_CODES["LH_HL"]
            md = 0

        if md != cur_dir:
            # Close previous active episode if directional
            if cur_dir != 0 and cur_enter >= 0:
                prev_broken = t
                if t - 1 > cur_enter:
                    active_segs.append(MacroSegment(cur_dir, cur_enter, t - 1, cur_enter, t, True))
                # Structural span from causal origin pivot to causal peak up to break t (confirmed at t)
                if cur_origin_pivot >= 0 and t > cur_origin_pivot:
                    if cur_dir == 1:
                        sub = c_int[cur_origin_pivot : t + 1]
                        # Latest argmax (mirror-symmetric with latest argmin)
                        pk_rel = len(sub) - 1 - int(np.argmax(sub[::-1]))
                    else:
                        sub = c_int[cur_origin_pivot : t + 1]
                        pk_rel = len(sub) - 1 - int(np.argmin(sub[::-1]))
                    pk = cur_origin_pivot + pk_rel
                    if pk > cur_origin_pivot and cur_dir * (c_list[pk] - c_list[cur_origin_pivot]) > 0:
                        struct_segs.append(MacroSegment(cur_dir, cur_origin_pivot, pk, cur_enter, t, True))

            if md != 0:
                cur_dir = md
                cur_consec = 1
                cur_enter = t
                # Causal origin pivot already known at t: L1 for UP (HH_HL), H1 for DOWN (LH_LL)
                cur_origin_pivot = l1_i if md == 1 else h1_i
            else:
                cur_dir = 0
                cur_consec = 0
                cur_enter = -1
                cur_origin_pivot = -1
        elif md != 0 and updated:
            cur_consec += 1

        state_code[t] = sc
        macro_dir[t] = md
        consec_cnt[t] = cur_consec
        first_conf_bar[t] = cur_enter
        last_broken_bar[t] = prev_broken

        at = float(atr60[t])
        if h2_i >= 0:
            dist_h2_atr[t] = float((c_list[t] - h2_c) * tick_size) / at
        if l2_i >= 0:
            dist_l2_atr[t] = float((c_list[t] - l2_c) * tick_size) / at
        if h1_i >= 0 and h2_i > h1_i:
            high_spd_atr[t] = float((h2_c - h1_c) * tick_size) / (at * float(h2_i - h1_i))
        if l1_i >= 0 and l2_i > l1_i:
            low_spd_atr[t] = float((l2_c - l1_c) * tick_size) / (at * float(l2_i - l1_i))

    # Trailing right-censored directional segment at end of run
    if cur_dir != 0 and cur_enter >= 0:
        if n - 1 > cur_enter:
            active_segs.append(MacroSegment(cur_dir, cur_enter, n - 1, cur_enter, -1, False))
        if cur_origin_pivot >= 0 and n - 1 > cur_origin_pivot:
            sub = c_int[cur_origin_pivot:n]
            pk_rel = len(sub) - 1 - int(np.argmax(sub[::-1]) if cur_dir == 1 else np.argmin(sub[::-1]))
            pk = cur_origin_pivot + pk_rel
            if pk > cur_origin_pivot and cur_dir * (c_list[pk] - c_list[cur_origin_pivot]) > 0:
                struct_segs.append(MacroSegment(cur_dir, cur_origin_pivot, pk, cur_enter, -1, False))

    per_bar = {
        "state_code": state_code,
        "macro_dir": macro_dir,
        "consec_cnt": consec_cnt,
        "dist_h2_atr": dist_h2_atr,
        "dist_l2_atr": dist_l2_atr,
        "high_spd_atr": high_spd_atr,
        "low_spd_atr": low_spd_atr,
        "first_conf_bar": first_conf_bar,
        "last_broken_bar": last_broken_bar,
    }
    return per_bar, struct_segs, active_segs


# ---------------------------------------------------------------------------
# §4.2 M2: Causal Relative Retracement Ratio Reconstruction (0.25 / 0.40 / 0.60)
# ---------------------------------------------------------------------------

def compute_m2_retracement_run(
    c_int: np.ndarray,
    sum_tr60_int: np.ndarray,
    tick_size: float,
    w1m_waves: List[Tuple[int, int, int, int, int, str]],
    alpha: float,
) -> Tuple[Dict[str, np.ndarray], List[MacroSegment]]:
    """Strictly causal M2 relative retracement macro reconstruction on one continuous run.

    Anchored at W1-M confirmed reverse extreme; activates after >= 2.0 ATR advance from anchor;
    invalidates when relative retracement (H_t - C_t) / (H_t - L_0) >= alpha (exact integer test).
    """
    n = len(c_int)
    c_list = c_int.tolist()
    v_list = sum_tr60_int.tolist()
    alpha_pct = int(round(alpha * 100.0))
    # Exact integer test: diff >= M2_ACTIVATION_ATR * (sum_tr60 / 60)
    # <=> diff * 600 >= int(round(M2_ACTIVATION_ATR * 10)) * sum_tr60
    act_mult_10 = int(round(M2_ACTIVATION_ATR * 10.0))

    # Map W1-M causal pivot arrival bar -> ('L'|'H', pivot_idx)
    pivots_at: Dict[int, List[Tuple[str, int]]] = {}
    if w1m_waves:
        d0, a0, sc0, _, _, _ = w1m_waves[0]
        pivots_at.setdefault(sc0, []).append(("L" if d0 == 1 else "H", a0))
        for d_w, _, _, d_idx, ec_idx, _ in w1m_waves:
            if ec_idx >= 0:
                pivots_at.setdefault(ec_idx, []).append(("H" if d_w == 1 else "L", d_idx))

    macro_dir = np.zeros(n, dtype=np.int8)
    activated = np.zeros(n, dtype=bool)
    retr_ratio = np.full(n, np.nan, dtype=np.float32)
    adv_atr = np.full(n, np.nan, dtype=np.float32)
    anchor_bar = np.full(n, -1, dtype=np.int32)

    state = 0  # 0 = PRE_ACTIVATION, +1 = UP_ACTIVE, -1 = DOWN_ACTIVE
    cand_L = -1
    cand_H = -1
    act_anchor = -1
    act_confirm = -1
    run_ext_idx = -1
    run_ext_c = 0

    segments: List[MacroSegment] = []

    def _try_activate(t: int) -> None:
        nonlocal state, act_anchor, act_confirm, run_ext_idx, run_ext_c
        ct = c_list[t]
        up_diff = (ct - c_list[cand_L]) if (cand_L >= 0 and t > cand_L) else 0
        dn_diff = (c_list[cand_H] - ct) if (cand_H >= 0 and t > cand_H) else 0
        up_ok = (up_diff > 0) and (up_diff * 600 >= act_mult_10 * v_list[cand_L])
        dn_ok = (dn_diff > 0) and (dn_diff * 600 >= act_mult_10 * v_list[cand_H])
        if not (up_ok or dn_ok):
            return
        if up_ok and dn_ok:
            lhs_up = up_diff * v_list[cand_H]
            lhs_dn = dn_diff * v_list[cand_L]
            if lhs_up > lhs_dn:
                pick_up = True
            elif lhs_dn > lhs_up:
                pick_up = False
            else:
                pick_up = cand_L > cand_H
        else:
            pick_up = up_ok
        if pick_up:
            state = 1
            act_anchor = cand_L
            act_confirm = t
            sub = c_int[act_anchor : t + 1]
            pk_rel = len(sub) - 1 - int(np.argmax(sub[::-1]))
            run_ext_idx = act_anchor + pk_rel
            run_ext_c = c_list[run_ext_idx]
        else:
            state = -1
            act_anchor = cand_H
            act_confirm = t
            sub = c_int[act_anchor : t + 1]
            tr_rel = len(sub) - 1 - int(np.argmin(sub[::-1]))
            run_ext_idx = act_anchor + tr_rel
            run_ext_c = c_list[run_ext_idx]

    for t in range(n):
        if t in pivots_at:
            for kind, pi in pivots_at[t]:
                if kind == "L":
                    cand_L = pi
                else:
                    cand_H = pi

        ct = c_list[t]
        if state == 0:
            _try_activate(t)
        elif state == 1:
            if ct >= run_ext_c:
                run_ext_c = ct
                run_ext_idx = t
            span = run_ext_c - c_list[act_anchor]
            dd = run_ext_c - ct
            if span > 0 and dd * 100 >= alpha_pct * span:
                # Invalidate UP macro trend at t (end_extreme = run_ext_idx, confirmed at t)
                if run_ext_idx > act_anchor:
                    segments.append(MacroSegment(1, act_anchor, run_ext_idx, act_confirm, t, True))
                # Seed reverse high anchor at confirmed peak run_ext_idx; clear stale cand_L < run_ext_idx
                cand_H = run_ext_idx
                if cand_L < run_ext_idx:
                    cand_L = -1
                state = 0
                act_anchor = act_confirm = run_ext_idx = -1
                _try_activate(t)
        else:  # state == -1
            if ct <= run_ext_c:
                run_ext_c = ct
                run_ext_idx = t
            span = c_list[act_anchor] - run_ext_c
            dd = ct - run_ext_c
            if span > 0 and dd * 100 >= alpha_pct * span:
                if run_ext_idx > act_anchor:
                    segments.append(MacroSegment(-1, act_anchor, run_ext_idx, act_confirm, t, True))
                cand_L = run_ext_idx
                if cand_H < run_ext_idx:
                    cand_H = -1
                state = 0
                act_anchor = act_confirm = run_ext_idx = -1
                _try_activate(t)

        if state != 0:
            macro_dir[t] = state
            activated[t] = True
            anchor_bar[t] = act_anchor
            span = state * (run_ext_c - c_list[act_anchor])
            dd = state * (run_ext_c - ct)
            retr_ratio[t] = float(dd) / float(span) if span > 0 else 0.0
            adv_atr[t] = float(span * 60) / float(v_list[act_anchor])

    # Trailing right-censored segment
    if state != 0 and run_ext_idx > act_anchor:
        segments.append(MacroSegment(state, act_anchor, run_ext_idx, act_confirm, -1, False))

    per_bar = {
        "macro_dir": macro_dir,
        "activated": activated,
        "retr_ratio": retr_ratio,
        "adv_atr": adv_atr,
        "anchor_bar": anchor_bar,
    }
    return per_bar, segments


# ---------------------------------------------------------------------------
# §4.3 M3: Causal Piecewise-Linear Path Fit (20 / 60 / 120 bars, BIC selection)
# ---------------------------------------------------------------------------

def _precompute_m3_basis(w: int) -> Dict[str, Any]:
    """Precompute orthonormal 1-seg and 2-seg continuous piecewise-linear bases for window W."""
    j = np.arange(w, dtype=np.float64)
    j_mean = float(np.mean(j))
    u1 = j - j_mean
    norm_u1 = float(np.linalg.norm(u1))
    q1 = u1 / norm_u1

    # Also precompute first-half and second-half linear slope vectors for 1-seg slope change diagnostic
    mid = w // 2
    j_h1 = np.arange(mid, dtype=np.float64)
    u_h1 = j_h1 - np.mean(j_h1)
    v_h1 = u_h1 / float(np.dot(u_h1, u_h1))
    j_h2 = np.arange(w - mid, dtype=np.float64)
    u_h2 = j_h2 - np.mean(j_h2)
    v_h2 = u_h2 / float(np.dot(u_h2, u_h2))

    tau_min = max(M3_MIN_SIDE_BARS, int(math.ceil(M3_KNOT_MIN_FRAC * (w - 1))))
    tau_max = min(w - 1 - M3_MIN_SIDE_BARS, int(math.floor(M3_KNOT_MAX_FRAC * (w - 1))))
    knots = np.arange(tau_min, tau_max + 1, dtype=np.int64)
    n_k = len(knots)

    q2_mat = np.empty((w, n_k), dtype=np.float64)
    r12_arr = np.empty(n_k, dtype=np.float64)
    r22_arr = np.empty(n_k, dtype=np.float64)
    u2_end_arr = np.empty(n_k, dtype=np.float64)

    for ki, tau in enumerate(knots):
        u2_raw = np.maximum(0.0, j - float(tau))
        u2_c = u2_raw - float(np.mean(u2_raw))
        r12 = float(np.dot(u2_c, q1))
        v2 = u2_c - r12 * q1
        r22 = float(np.linalg.norm(v2))
        q2_mat[:, ki] = v2 / r22
        r12_arr[ki] = r12
        r22_arr[ki] = r22
        u2_end_arr[ki] = float(u2_c[-1])

    return {
        "w": w,
        "mid": mid,
        "q1": q1,
        "norm_u1": norm_u1,
        "u1_end": float(u1[-1]),
        "v_h1": v_h1,
        "v_h2": v_h2,
        "knots": knots,
        "q2_mat": q2_mat,
        "r12": r12_arr,
        "r22": r22_arr,
        "u2_end": u2_end_arr,
    }


_M3_BASES: Dict[int, Dict[str, Any]] = {w: _precompute_m3_basis(w) for w in M3_WINDOWS}


def compute_m3_path_fit_run(
    c_int: np.ndarray,
    atr60: np.ndarray,
    tick_size: float,
    w: int,
) -> Tuple[Dict[str, np.ndarray], List[MacroSegment], List[MacroSegment]]:
    """Strictly causal M3 piecewise-linear path fit (1-seg vs 2-seg BIC) on one continuous run.

    100% scale-invariant and mirror-symmetric under c_int -> -c_int.
    Returns (per_bar_arrays, causal_active_segments, anchored_segments).
    """
    n = len(c_int)
    basis = _M3_BASES[w]
    model_2seg = np.zeros(n, dtype=bool)
    slope_1seg = np.full(n, np.nan, dtype=np.float32)
    active_slope = np.full(n, np.nan, dtype=np.float32)
    slope_change = np.full(n, np.nan, dtype=np.float32)
    fit_resid = np.full(n, np.nan, dtype=np.float32)
    fit_r2 = np.full(n, np.nan, dtype=np.float32)
    price_dev = np.full(n, np.nan, dtype=np.float32)
    trend_dir = np.zeros(n, dtype=np.int8)
    persistence = np.zeros(n, dtype=np.int32)
    best_knot_rel = np.full(n, -1, dtype=np.int16)

    if n >= w:
        c_f = c_int.astype(np.float64) * tick_size
        q1 = basis["q1"]
        norm_u1 = basis["norm_u1"]
        u1_end = basis["u1_end"]
        q2_mat = basis["q2_mat"]
        r12 = basis["r12"]
        r22 = basis["r22"]
        u2_end = basis["u2_end"]
        knots = basis["knots"]
        mid = basis["mid"]
        v_h1 = basis["v_h1"]
        v_h2 = basis["v_h2"]
        bic_pen_diff = 2.0 * math.log(float(w))  # (4 - 2) * log(W)

        n_win = n - w + 1
        chunk = 4096
        for s0 in range(0, n_win, chunk):
            s1 = min(n_win, s0 + chunk)
            win = sliding_window_view(c_f[s0 : s1 + w - 1], w)  # shape (m, W)
            atr_t = atr60[s0 + w - 1 : s1 + w - 1]              # shape (m,)
            # Center & normalize strictly by current causal ATR_t
            w_mean = np.mean(win, axis=1, keepdims=True)
            yc = (win - w_mean) / atr_t[:, None]

            sst = np.sum(yc * yc, axis=1)
            c1 = yc @ q1
            rss1 = np.maximum(0.0, sst - c1 * c1)

            c2_all = yc @ q2_mat  # (m, n_knots)
            c2_sq = c2_all * c2_all
            best_ki = np.argmax(c2_sq, axis=1)
            row_idx = np.arange(s1 - s0)
            c2_best = c2_all[row_idx, best_ki]
            rss2 = np.maximum(0.0, rss1 - c2_best * c2_best)

            # Exact BIC comparison: BIC_2 < BIC_1 iff W * log(max(rss2/W, 1e-12) / max(rss1/W, 1e-12)) + 2*log(W) < 0
            mse1 = np.maximum(rss1 / float(w), 1e-12)
            mse2 = np.maximum(rss2 / float(w), 1e-12)
            use_2 = (float(w) * np.log(mse2 / mse1) + bic_pen_diff) < 0.0

            # Exact regression parameters
            b1_single = c1 / norm_u1
            dev1 = yc[:, -1] - b1_single * u1_end

            # 2-seg parameters: delta_b = c2 / r22; b1_two = (c1 - r12 * delta_b) / norm_u1; b2 = b1_two + delta_b
            db = c2_best / r22[best_ki]
            b1_two = (c1 - r12[best_ki] * db) / norm_u1
            b2_two = b1_two + db
            dev2 = yc[:, -1] - (b1_two * u1_end + db * u2_end[best_ki])

            # Half-window slope change for 1-seg windows (second half minus first half)
            h1_s = yc[:, :mid] @ v_h1
            h2_s = yc[:, mid:] @ v_h2
            half_d = h2_s - h1_s

            rss_sel = np.where(use_2, rss2, rss1)
            r2_sel = np.where(sst > 1e-12, np.clip(1.0 - rss_sel / np.maximum(sst, 1e-12), 0.0, 1.0), 0.0)
            act_s = np.where(use_2, b2_two, b1_single)
            s_chg = np.where(use_2, db, half_d)
            dev_sel = np.where(use_2, dev2, dev1)
            act_span = np.where(use_2, (w - 1) - knots[best_ki], w - 1).astype(np.float64)

            # Frozen dimensionless directional classification
            net_fit_span = np.abs(act_s) * act_span
            is_trend = (r2_sel >= M3_TREND_R2_MIN) & (net_fit_span >= M3_TREND_SPAN_ATR_MIN)
            tdir = np.where(is_trend, np.where(act_s > 0.0, 1, -1), 0).astype(np.int8)

            sl = slice(s0 + w - 1, s1 + w - 1)
            model_2seg[sl] = use_2
            slope_1seg[sl] = b1_single.astype(np.float32)
            active_slope[sl] = act_s.astype(np.float32)
            slope_change[sl] = s_chg.astype(np.float32)
            fit_resid[sl] = np.sqrt(rss_sel / float(w)).astype(np.float32)
            fit_r2[sl] = r2_sel.astype(np.float32)
            price_dev[sl] = dev_sel.astype(np.float32)
            trend_dir[sl] = tdir
            best_knot_rel[sl] = np.where(use_2, knots[best_ki], -1).astype(np.int16)

    # Trend persistence & contiguous directional segment extraction
    causal_segs: List[MacroSegment] = []
    anchored_segs: List[MacroSegment] = []
    cur_d = 0
    cur_len = 0
    seg_s = -1
    c_list = c_int.tolist()

    def _emit(d: int, s_bar: int, e_bar: int, conf_end: int, comp: bool) -> None:
        if e_bar > s_bar:
            causal_segs.append(MacroSegment(d, s_bar, e_bar, s_bar, conf_end, comp))
            # Anchored span: earliest causal lookback anchor inside [max(0, s_bar - w + 1), e_bar] -> peak in [anchor, e_bar]
            # Strictly causal at confirmation time conf_end (never uses bars > e_bar!)
            lb_start = max(0, s_bar - w + 1)
            sub_lb = c_int[lb_start : s_bar + 1]
            # Origin extreme within the initiating window [lb_start..s_bar]
            orig_rel = len(sub_lb) - 1 - int(np.argmin(sub_lb[::-1]) if d == 1 else np.argmax(sub_lb[::-1]))
            orig = lb_start + orig_rel
            sub_pk = c_int[orig : e_bar + 1]
            pk_rel = len(sub_pk) - 1 - int(np.argmax(sub_pk[::-1]) if d == 1 else np.argmin(sub_pk[::-1]))
            pk = orig + pk_rel
            if pk > orig and d * (c_list[pk] - c_list[orig]) > 0:
                anchored_segs.append(MacroSegment(d, orig, pk, s_bar, conf_end, comp))

    for t in range(n):
        td = int(trend_dir[t])
        if td == cur_d and td != 0:
            cur_len += 1
        else:
            if cur_d != 0 and seg_s >= 0:
                _emit(cur_d, seg_s, t - 1, t, True)
            if td != 0:
                cur_d = td
                cur_len = 1
                seg_s = t
            else:
                cur_d = 0
                cur_len = 0
                seg_s = -1
        persistence[t] = cur_len

    if cur_d != 0 and seg_s >= 0:
        _emit(cur_d, seg_s, n - 1, -1, False)

    per_bar = {
        "model_2seg": model_2seg,
        "slope_1seg": slope_1seg,
        "active_slope": active_slope,
        "slope_change": slope_change,
        "fit_resid": fit_resid,
        "fit_r2": fit_r2,
        "price_dev": price_dev,
        "trend_dir": trend_dir,
        "persistence": persistence,
        "best_knot_rel": best_knot_rel,
    }
    return per_bar, causal_segs, anchored_segs


# ---------------------------------------------------------------------------
# §5 Benchmark Evaluation against Independent Pure-Price Reference Moves (>=8 ATR)
# ---------------------------------------------------------------------------

def evaluate_segments_against_benchmark(
    tf_runs: Dict[str, List[ContinuousRun]],
    bench_df: pd.DataFrame,
    segs_by_run: Dict[str, List[MacroSegment]],
    dir_series_by_run: Dict[str, np.ndarray] | None,
    w1_segs_by_run: Dict[str, List[MacroSegment]] | None = None,
    require_complete_for_match: bool = True,
) -> Dict[str, Any]:
    """Evaluate one macro reconstruction method against §5 / upstream §8.3 >=8 ATR confirmable events.

    Computes recall, fragmentation, over-merge, time coverage, IoU, advance retention,
    over-extension ratio, reverse-structure contamination, and internal max DD.
    """
    run_map = {r.run_id: r for tf in TIMEFRAMES for r in tf_runs[tf]}
    sub_b = bench_df[bench_df["in_dedup_ge8"] & bench_df["is_confirmable_non_censored"]].reset_index(drop=True)
    n_b = len(sub_b)

    # Pre-index opposite-direction >=4 ATR benchmark moves per (run_id, direction) for reverse contamination
    opp_ref_by_run_dir: Dict[Tuple[str, int], List[Tuple[int, int]]] = {}
    ref_ge4 = bench_df[bench_df["in_dedup_ge4"]]
    for r in ref_ge4.itertuples(index=False):
        opp_ref_by_run_dir.setdefault((str(r.run_id), int(r.direction)), []).append((int(r.start_bar), int(r.end_bar)))

    # Time coverage ratio across all valid bars
    total_bars = sum(len(r.c_int) for r in run_map.values())
    dir_bars = 0
    if dir_series_by_run is not None:
        for rid, arr in dir_series_by_run.items():
            dir_bars += int(np.sum(arr != 0))
    else:
        for rid, run in run_map.items():
            mask = np.zeros(len(run.c_int), dtype=bool)
            for seg in segs_by_run.get(rid, []):
                mask[seg.start_bar : seg.end_bar + 1] = True
            dir_bars += int(mask.sum())
    time_cov_ratio = float(dir_bars) / float(max(total_bars, 1))

    # Segment-level internal drawdown & over-merge / reverse contamination stats
    all_seg_dd_atr: List[float] = []
    all_seg_dd_ratio: List[float] = []
    all_seg_rev_contam: List[float] = []
    all_seg_opp_swallowed: List[int] = []
    total_segments = 0
    for rid, segs in segs_by_run.items():
        run = run_map[rid]
        c_f = run.c_int.astype(np.float64) * run.tick_size
        atr = run.atr60_raw
        for seg in segs:
            if require_complete_for_match and not seg.is_complete:
                continue
            if seg.end_bar <= seg.start_bar:
                continue
            total_segments += 1
            x = float(seg.direction) * c_f[seg.start_bar : seg.end_bar + 1]
            a_v = float(atr[seg.start_bar])
            mdd = float(np.max(np.maximum.accumulate(x) - x)) / a_v
            amp = max(float(x[-1] - x[0]) / a_v, 1e-9)
            all_seg_dd_atr.append(mdd)
            all_seg_dd_ratio.append(mdd / amp if (x[-1] - x[0]) > 0 else float("nan"))
            # Opposite-direction >=4 ATR moves contained/overlapping inside segment
            opp_list = opp_ref_by_run_dir.get((rid, -seg.direction), [])
            seg_len = seg.end_bar - seg.start_bar
            opp_mask = np.zeros(seg_len, dtype=bool)
            swallowed = 0
            for oi, oj in opp_list:
                inter = min(seg.end_bar, oj) - max(seg.start_bar, oi)
                if inter > 0:
                    opp_mask[max(seg.start_bar, oi) - seg.start_bar : min(seg.end_bar, oj) - seg.start_bar] = True
                    if float(inter) / float(max(1, oj - oi)) >= 0.50:
                        swallowed += 1
            all_seg_rev_contam.append(float(np.mean(opp_mask)))
            all_seg_opp_swallowed.append(swallowed)

    # Benchmark-level matching
    hit_arr = np.zeros(n_b, dtype=bool)
    cov_arr = np.zeros(n_b, dtype=np.float64)
    iou_arr = np.zeros(n_b, dtype=np.float64)
    adv_arr = np.zeros(n_b, dtype=np.float64)
    over_ext_arr = np.full(n_b, np.nan, dtype=np.float64)
    rev_contam_matched = np.full(n_b, np.nan, dtype=np.float64)
    union_cov_arr = np.zeros(n_b, dtype=np.float64)
    union_with_w1_hit = np.zeros(n_b, dtype=bool)
    union_with_w1_cov = np.zeros(n_b, dtype=np.float64)
    cat_arr = np.full(n_b, "OUTSIDE_ALGORITHM_DEFINITION", dtype=object)

    bench_by_run = sub_b.groupby("run_id", sort=False).indices
    for rid, b_idxs in bench_by_run.items():
        run = run_map[str(rid)]
        c_f = run.c_int.astype(np.float64) * run.tick_size
        raw_segs = segs_by_run.get(str(rid), [])
        comp_by_dir: Dict[int, List[MacroSegment]] = {1: [], -1: []}
        all_by_dir: Dict[int, List[MacroSegment]] = {1: [], -1: []}
        for seg in raw_segs:
            all_by_dir[seg.direction].append(seg)
            if (not require_complete_for_match) or seg.is_complete:
                comp_by_dir[seg.direction].append(seg)

        w1_by_dir: Dict[int, List[MacroSegment]] = {1: [], -1: []}
        if w1_segs_by_run is not None:
            for ws in w1_segs_by_run.get(str(rid), []):
                if ws.is_complete:
                    w1_by_dir[ws.direction].append(ws)

        for bi in b_idxs:
            gi = int(sub_b["start_bar"].iat[bi])
            gj = int(sub_b["end_bar"].iat[bi])
            s = int(sub_b["direction"].iat[bi])
            b_len = gj - gi
            b_net = float(s) * (c_f[gj] - c_f[gi])

            u_mask = np.zeros(b_len, dtype=bool)
            n_frags = 0
            b_hit = False
            b_iou = -1.0
            b_cov = 0.0
            b_adv = 0.0
            b_seg: MacroSegment | None = None

            for seg in comp_by_dir[s]:
                if seg.end_bar <= gi or seg.start_bar >= gj:
                    continue
                ov_lo = max(gi, seg.start_bar)
                ov_hi = min(gj, seg.end_bar)
                inter = ov_hi - ov_lo
                if inter <= 0:
                    continue
                union_len = max(gj, seg.end_bar) - min(gi, seg.start_bar)
                cov = float(inter) / float(b_len)
                iou = float(inter) / float(union_len)
                adv_ret = (float(s) * (c_f[ov_hi] - c_f[ov_lo])) / b_net

                u_mask[ov_lo - gi : ov_hi - gi] = True
                if cov >= 0.05:
                    n_frags += 1

                is_hit = (cov >= RECALL_COV_MIN) and (iou >= RECALL_IOU_MIN) and (adv_ret >= RECALL_ADV_RET_MIN)
                better = (is_hit and not b_hit) or (
                    is_hit == b_hit
                    and (iou > b_iou + 1e-12 or (abs(iou - b_iou) <= 1e-12 and cov > b_cov + 1e-12))
                )
                if better:
                    b_hit = is_hit
                    b_iou = iou
                    b_cov = cov
                    b_adv = adv_ret
                    b_seg = seg

            # Check boundary-censored match
            any_cens_cov = 0.0
            for seg in all_by_dir[s]:
                inter = min(gj, seg.end_bar) - max(gi, seg.start_bar)
                if inter > 0:
                    any_cens_cov = max(any_cens_cov, float(inter) / float(b_len))

            u_cov = float(np.mean(u_mask))
            hit_arr[bi] = b_hit
            cov_arr[bi] = b_cov
            iou_arr[bi] = max(0.0, b_iou)
            adv_arr[bi] = b_adv
            union_cov_arr[bi] = u_cov

            if b_seg is not None:
                ov_len = min(gj, b_seg.end_bar) - max(gi, b_seg.start_bar)
                seg_len = b_seg.end_bar - b_seg.start_bar
                over_ext_arr[bi] = float(max(0, seg_len - ov_len)) / float(b_len)
                # Reverse contamination inside matched segment
                opp_list = opp_ref_by_run_dir.get((str(rid), -s), [])
                opp_m = np.zeros(max(1, seg_len), dtype=bool)
                for oi, oj in opp_list:
                    inter2 = min(b_seg.end_bar, oj) - max(b_seg.start_bar, oi)
                    if inter2 > 0:
                        opp_m[max(b_seg.start_bar, oi) - b_seg.start_bar : min(b_seg.end_bar, oj) - b_seg.start_bar] = True
                rev_contam_matched[bi] = float(np.mean(opp_m))

            # Union with W1 (if provided)
            if w1_segs_by_run is not None:
                uw1_mask = u_mask.copy()
                w1_hit_local = b_hit
                for ws in w1_by_dir[s]:
                    ov_lo = max(gi, ws.start_bar)
                    ov_hi = min(gj, ws.end_bar)
                    inter = ov_hi - ov_lo
                    if inter <= 0:
                        continue
                    uw1_mask[ov_lo - gi : ov_hi - gi] = True
                    union_len = max(gj, ws.end_bar) - min(gi, ws.start_bar)
                    cov_w = float(inter) / float(b_len)
                    iou_w = float(inter) / float(union_len)
                    adv_w = (float(s) * (c_f[ov_hi] - c_f[ov_lo])) / b_net
                    if cov_w >= RECALL_COV_MIN and iou_w >= RECALL_IOU_MIN and adv_w >= RECALL_ADV_RET_MIN:
                        w1_hit_local = True
                union_with_w1_hit[bi] = w1_hit_local
                union_with_w1_cov[bi] = float(np.mean(uw1_mask))

            # Mutually exclusive 5-category partition (§5 / §8.3)
            if b_hit:
                cat_arr[bi] = "COVERED_SINGLE_WAVE"
            elif any_cens_cov >= RECALL_COV_MIN and b_cov < RECALL_COV_MIN:
                cat_arr[bi] = "BOUNDARY_CENSORED"
            elif b_cov >= RECALL_COV_MIN and b_adv >= RECALL_ADV_RET_MIN and max(0.0, b_iou) < RECALL_IOU_MIN:
                cat_arr[bi] = "OVER_MERGED"
            elif u_cov >= RECALL_COV_MIN and n_frags >= 2:
                cat_arr[bi] = "FRAGMENTED"
            elif u_cov >= RECALL_COV_MIN:
                # Single wave covered >=80% but failed advance_retention or IoU
                cat_arr[bi] = "OVER_MERGED" if max(0.0, b_iou) < RECALL_IOU_MIN else "FRAGMENTED"
            else:
                cat_arr[bi] = "OUTSIDE_ALGORITHM_DEFINITION"

    def _slice_summary(mask: np.ndarray) -> Dict[str, Any]:
        cnt = int(mask.sum())
        if cnt == 0:
            return {"n_events": 0, "single_wave_recall": None}
        cats = {
            c: int((cat_arr[mask] == c).sum())
            for c in ("COVERED_SINGLE_WAVE", "FRAGMENTED", "OVER_MERGED", "BOUNDARY_CENSORED", "OUTSIDE_ALGORITHM_DEFINITION")
        }
        oe = over_ext_arr[mask]
        rc = rev_contam_matched[mask]
        out = {
            "n_events": cnt,
            "single_wave_recall": round(float(hit_arr[mask].mean()), 6),
            "fragmentation_rate": round(cats["FRAGMENTED"] / float(cnt), 6),
            "over_merge_rate": round(cats["OVER_MERGED"] / float(cnt), 6),
            "boundary_censored_rate": round(cats["BOUNDARY_CENSORED"] / float(cnt), 6),
            "outside_definition_rate": round(cats["OUTSIDE_ALGORITHM_DEFINITION"] / float(cnt), 6),
            "union_cov_ge80_rate": round(float((union_cov_arr[mask] >= RECALL_COV_MIN).mean()), 6),
            "iou_p50": round(float(np.median(iou_arr[mask])), 4),
            "iou_mean": round(float(np.mean(iou_arr[mask])), 4),
            "cov_p50": round(float(np.median(cov_arr[mask])), 4),
            "adv_ret_p50": round(float(np.median(adv_arr[mask])), 4),
            "over_extension_p50": safe_round(np.nanmedian(oe), 4) if np.any(np.isfinite(oe)) else None,
            "over_extension_mean": safe_round(np.nanmean(oe), 4) if np.any(np.isfinite(oe)) else None,
            "matched_rev_contamination_mean": safe_round(np.nanmean(rc), 4) if np.any(np.isfinite(rc)) else None,
            "outcome_counts": cats,
        }
        if w1_segs_by_run is not None:
            out["union_with_w1_single_wave_recall"] = round(float(union_with_w1_hit[mask].mean()), 6)
            out["union_with_w1_cov_ge80_rate"] = round(float((union_with_w1_cov[mask] >= RECALL_COV_MIN).mean()), 6)
        return out

    all_m = np.ones(n_b, dtype=bool)
    pooled = _slice_summary(all_m)
    by_tf = {tf: _slice_summary(sub_b["tf"].to_numpy() == tf) for tf in TIMEFRAMES}

    meets_all_3 = bool(
        pooled["single_wave_recall"] is not None
        and pooled["single_wave_recall"] >= TARGET_RECALL_RATE
        and pooled["fragmentation_rate"] <= TARGET_FRAG_MAX
        and pooled["over_merge_rate"] <= TARGET_OVER_MERGE_MAX
    )

    dd_arr = np.asarray(all_seg_dd_atr, dtype=np.float64)
    ddr_arr = np.asarray(all_seg_dd_ratio, dtype=np.float64)
    rc_all = np.asarray(all_seg_rev_contam, dtype=np.float64)
    opp_sw = np.asarray(all_seg_opp_swallowed, dtype=np.int64)

    return {
        "total_complete_macro_segments": total_segments,
        "time_coverage_ratio": round(time_cov_ratio, 6),
        "internal_max_dd_atr_p50": safe_round(np.nanmedian(dd_arr), 4) if len(dd_arr) else None,
        "internal_max_dd_atr_p90": safe_round(np.nanpercentile(dd_arr, 90), 4) if len(dd_arr) else None,
        "internal_dd_ratio_p50": safe_round(np.nanmedian(ddr_arr), 4) if np.any(np.isfinite(ddr_arr)) else None,
        "segment_rev_contamination_mean": safe_round(np.mean(rc_all), 6) if len(rc_all) else None,
        "segment_swallows_opp_ge4atr_rate": round(float(np.mean(opp_sw > 0)), 6) if len(opp_sw) else None,
        "pooled_ge8_confirmable": pooled,
        "by_tf_ge8_confirmable": by_tf,
        "meets_all_sec5_targets_pooled": meets_all_3,
    }


# ---------------------------------------------------------------------------
# Fast Vectorized Pure-Price >=8 ATR Reference Extractor (for 5-seed Random Control)
# ---------------------------------------------------------------------------

def _extract_ge8_reference_moves_fast(
    c_int: np.ndarray,
    atr60: np.ndarray,
    tick_size: float,
) -> List[Tuple[int, int, int]]:
    """Fast pure-price >=8 ATR confirmable reference move extractor for random-path control.

    Returns list of (direction, start_bar, end_bar).
    """
    n = len(c_int)
    if n < 20:
        return []
    c_f = c_int.astype(np.float64) * tick_size
    out: List[Tuple[int, int, int]] = []
    for direction in (1, -1):
        x = (direction * c_int).astype(np.int64)
        pair_best: Dict[Tuple[int, int], Tuple[int, float]] = {}
        for w in (8, 16, 32, 64, 128, 256):
            ww = min(w, n)
            n_win = n - ww + 1
            for t0 in range(0, n_win, 4096):
                t1 = min(n_win, t0 + 4096)
                wx = sliding_window_view(x[t0 : t1 + ww - 1], ww)
                wa = sliding_window_view(atr60[t0 : t1 + ww - 1], ww)
                adv = wx - np.minimum.accumulate(wx, axis=1)
                m_adv = np.max(adv, axis=1)
                min_a = np.min(wa, axis=1)
                cands = np.flatnonzero((m_adv > 0) & (m_adv.astype(np.float64) * tick_size >= (8.0 - 1e-12) * min_a))
                for r in cands:
                    mv = int(m_adv[r])
                    jr = ww - 1 - int(np.argmax(adv[r][::-1]))
                    targ = int(wx[r, jr]) - mv
                    ir = jr - 1 - int(np.argmax((wx[r, :jr] == targ)[::-1]))
                    gi, gj = int(t0 + r + ir), int(t0 + r + jr)
                    if (gi, gj) in pair_best:
                        continue
                    amp = (float(mv) * tick_size) / float(atr60[gi])
                    if amp >= 8.0:
                        pair_best[(gi, gj)] = (mv, amp)
        # Greedy dedup matching upstream
        ordered = sorted(((gi, gj, mv, amp) for (gi, gj), (mv, amp) in pair_best.items()), key=lambda z: (-z[2], -z[3], z[0], z[1]))
        kept: List[Tuple[int, int]] = []
        x_f = float(direction) * c_f
        for gi, gj, _, _ in ordered:
            dup = False
            for ki, kj in kept:
                inter = min(gj, kj) - max(gi, ki)
                if inter > 0 and float(inter) / float(min(gj - gi, kj - ki)) >= 0.50:
                    dup = True
                    break
            if dup:
                continue
            # Confirmability check: left_move >= 1 ATR and right_rev >= 2 ATR
            left_m = max(0.0, float(np.max(x_f[:gi])) - x_f[gi]) / float(atr60[gi]) if gi > 0 else 0.0
            right_r = max(0.0, x_f[gj] - float(np.min(x_f[gj + 1 :]))) / float(atr60[gj]) if gj < n - 1 else 0.0
            kept.append((gi, gj))
            if left_m >= 1.0 and right_r >= 2.0:
                out.append((direction, gi, gj))
    return out


def _run_random_path_macro_control(
    tf_runs: Dict[str, List[ContinuousRun]],
) -> Dict[str, Any]:
    """5-seed matched-volatility random-path control for M1-W1L, M2-0.40, M2-0.60, and M3-W60."""
    # Run on 15m, 30m, 60m full runs and deterministic 50% stride of 5m runs? No — run 100% of ALL runs on ALL 4 TFs!
    # Check speed: 425k bars x 5 seeds with fast vectorized M3/M2/M1/ref takes ~20-35 seconds!
    method_names = ("W1_4SCALE", "M1_W1L_STRUCT", "M2_040", "M2_060", "M3_W60_ANCHORED")
    seed_results: Dict[str, Dict[str, List[float]]] = {
        m: {"recall": [], "frag": [], "over_merge": [], "time_cov": [], "n_ref_ge8": []}
        for m in method_names
    }

    for seed in STAGE_B_RANDOM_SEEDS:
        rng = np.random.default_rng(seed)
        per_m_hits = {m: 0 for m in method_names}
        per_m_frag = {m: 0 for m in method_names}
        per_m_ovm = {m: 0 for m in method_names}
        per_m_dir_bars = {m: 0 for m in method_names}
        total_ref = 0
        total_bars = 0

        for tf in TIMEFRAMES:
            for run in tf_runs[tf]:
                n = len(run.c_int)
                if n < 30:
                    continue
                total_bars += n
                dc = np.diff(run.c_int)
                signs = rng.choice(np.array([-1, 1], dtype=np.int64), size=len(dc))
                syn_c = np.empty(n, dtype=np.int64)
                syn_c[0] = run.c_int[0]
                syn_c[1:] = syn_c[0] + np.cumsum(dc * signs)

                refs = _extract_ge8_reference_moves_fast(syn_c, run.atr60_raw, run.tick_size)
                if not refs:
                    continue
                total_ref += len(refs)

                # Extract W1 scales, M1-W1L, M2-0.40, M2-0.60, M3-W60 on the synthetic path
                w1_s = extract_w1_exact(syn_c, run.sum_tr60_int, 60, 1)
                w1_m = extract_w1_exact(syn_c, run.sum_tr60_int, 60, 2)
                w1_l = extract_w1_exact(syn_c, run.sum_tr60_int, 60, 4)
                w1_xl = extract_w1_exact(syn_c, run.sum_tr60_int, 60, 8)
                w1_all_segs = [
                    MacroSegment(w[0], w[1], w[3], w[2], w[4], w[5] == "UNCENSORED")
                    for wl in (w1_s, w1_m, w1_l, w1_xl)
                    for w in wl
                ]
                pb_m1, m1_segs, _ = compute_m1_structure_run(syn_c, run.atr60_raw, run.tick_size, w1_l)
                pb_m2_40, m2_40_segs = compute_m2_retracement_run(syn_c, run.sum_tr60_int, run.tick_size, w1_m, 0.40)
                pb_m2_60, m2_60_segs = compute_m2_retracement_run(syn_c, run.sum_tr60_int, run.tick_size, w1_m, 0.60)
                pb_m3, _, m3_anc_segs = compute_m3_path_fit_run(syn_c, run.atr60_raw, run.tick_size, 60)

                per_m_dir_bars["W1_4SCALE"] += n
                per_m_dir_bars["M1_W1L_STRUCT"] += int(np.sum(pb_m1["macro_dir"] != 0))
                per_m_dir_bars["M2_040"] += int(np.sum(pb_m2_40["macro_dir"] != 0))
                per_m_dir_bars["M2_060"] += int(np.sum(pb_m2_60["macro_dir"] != 0))
                per_m_dir_bars["M3_W60_ANCHORED"] += int(np.sum(pb_m3["trend_dir"] != 0))

                c_f = syn_c.astype(np.float64) * run.tick_size
                m_segs_map = {
                    "W1_4SCALE": w1_all_segs,
                    "M1_W1L_STRUCT": m1_segs,
                    "M2_040": m2_40_segs,
                    "M2_060": m2_60_segs,
                    "M3_W60_ANCHORED": m3_anc_segs,
                }
                for mname, segs in m_segs_map.items():
                    comp_d = {1: [sg for sg in segs if sg.is_complete and sg.direction == 1],
                              -1: [sg for sg in segs if sg.is_complete and sg.direction == -1]}
                    for s, gi, gj in refs:
                        b_len = gj - gi
                        b_net = float(s) * (c_f[gj] - c_f[gi])
                        u_m = np.zeros(b_len, dtype=bool)
                        b_hit = False
                        b_cov = 0.0
                        b_iou = 0.0
                        b_adv = 0.0
                        for sg in comp_d[s]:
                            if sg.end_bar <= gi or sg.start_bar >= gj:
                                continue
                            ov_lo, ov_hi = max(gi, sg.start_bar), min(gj, sg.end_bar)
                            inter = ov_hi - ov_lo
                            if inter <= 0:
                                continue
                            u_m[ov_lo - gi : ov_hi - gi] = True
                            cov = float(inter) / float(b_len)
                            iou = float(inter) / float(max(gj, sg.end_bar) - min(gi, sg.start_bar))
                            adv = (float(s) * (c_f[ov_hi] - c_f[ov_lo])) / b_net
                            if cov >= RECALL_COV_MIN and iou >= RECALL_IOU_MIN and adv >= RECALL_ADV_RET_MIN:
                                b_hit = True
                            if iou > b_iou:
                                b_iou, b_cov, b_adv = iou, cov, adv
                        if b_hit:
                            per_m_hits[mname] += 1
                        elif b_cov >= RECALL_COV_MIN and b_adv >= RECALL_ADV_RET_MIN and b_iou < RECALL_IOU_MIN:
                            per_m_ovm[mname] += 1
                        elif float(np.mean(u_m)) >= RECALL_COV_MIN:
                            per_m_frag[mname] += 1

        for mname in method_names:
            seed_results[mname]["recall"].append(per_m_hits[mname] / float(max(total_ref, 1)))
            seed_results[mname]["frag"].append(per_m_frag[mname] / float(max(total_ref, 1)))
            seed_results[mname]["over_merge"].append(per_m_ovm[mname] / float(max(total_ref, 1)))
            seed_results[mname]["time_cov"].append(per_m_dir_bars[mname] / float(max(total_bars, 1)))
            seed_results[mname]["n_ref_ge8"].append(float(total_ref))

    summary = {}
    for mname in method_names:
        sr = seed_results[mname]
        summary[mname] = {
            "mean_ref_ge8_events": round(float(np.mean(sr["n_ref_ge8"])), 1),
            "recall_mean": round(float(np.mean(sr["recall"])), 6),
            "recall_min": round(float(np.min(sr["recall"])), 6),
            "recall_max": round(float(np.max(sr["recall"])), 6),
            "fragmentation_mean": round(float(np.mean(sr["frag"])), 6),
            "over_merge_mean": round(float(np.mean(sr["over_merge"])), 6),
            "time_coverage_mean": round(float(np.mean(sr["time_cov"])), 6),
        }
    return {
        "seeds": list(STAGE_B_RANDOM_SEEDS),
        "control_type": "exact_volatility_rademacher_sign_flip",
        "by_method": summary,
    }


# ---------------------------------------------------------------------------
# Stage B Main Orchestrator
# ---------------------------------------------------------------------------

def run_stage_b_macro_trends(
    tf_runs: Dict[str, List[ContinuousRun]],
    atlas_tables: Dict[str, pd.DataFrame],
    leg_inv: pd.DataFrame,
    card_dir: Path,
) -> Tuple[Dict[str, Dict[str, np.ndarray]], Dict[str, Any], Dict[str, Any]]:
    """Run Stage B (§4 & §5): M1, M2, M3 reconstructions, agreement matrix, §5 benchmark eval, random control.

    Returns (per_run_macro_state_cache, macro_reconstruction_json, macro_fragmentation_json).
    """
    nw = atlas_tables["natural_waves"]
    ref_df = atlas_tables["independent_reference_moves"]

    # Index upstream W1 waves by (run_id, scale_name) for exact reuse (zero modification of upstream waves!)
    w1_by_run_scale: Dict[Tuple[str, str], List[Tuple[int, int, int, int, int, str]]] = {}
    w1_all_segs_by_run: Dict[str, List[MacroSegment]] = {}
    for r in nw.itertuples(index=False):
        tup = (
            int(r.direction),
            int(r.start_extreme_at),
            int(r.start_confirmed_at),
            int(r.end_extreme_at),
            int(r.end_confirmed_at),
            str(r.censoring_status),
        )
        w1_by_run_scale.setdefault((str(r.run_id), str(r.scale_name)), []).append(tup)
        w1_all_segs_by_run.setdefault(str(r.run_id), []).append(
            MacroSegment(tup[0], tup[1], tup[3], tup[2], tup[4], bool(r.is_complete))
        )

    # Storage for private parquet tables (bar-level compact arrays)
    m1_rows: List[pd.DataFrame] = []
    m2_rows: List[pd.DataFrame] = []
    m3_rows: List[pd.DataFrame] = []

    # Segments per method for §5 evaluation
    segs_m1_struct: Dict[str, Dict[str, List[MacroSegment]]] = {sc: {} for sc in M1_SCALES}
    segs_m1_active: Dict[str, Dict[str, List[MacroSegment]]] = {sc: {} for sc in M1_SCALES}
    dirs_m1: Dict[str, Dict[str, np.ndarray]] = {sc: {} for sc in M1_SCALES}

    segs_m2: Dict[str, Dict[str, List[MacroSegment]]] = {f"{int(round(a*100))}": {} for a in M2_RETRACE_RATIOS}
    dirs_m2: Dict[str, Dict[str, np.ndarray]] = {f"{int(round(a*100))}": {} for a in M2_RETRACE_RATIOS}

    segs_m3_causal: Dict[int, Dict[str, List[MacroSegment]]] = {w: {} for w in M3_WINDOWS}
    segs_m3_anchored: Dict[int, Dict[str, List[MacroSegment]]] = {w: {} for w in M3_WINDOWS}
    dirs_m3: Dict[int, Dict[str, np.ndarray]] = {w: {} for w in M3_WINDOWS}

    # In-memory cache of primary causal macro directions per run_id for Stage C/D and agreement matrix
    run_macro_cache: Dict[str, Dict[str, np.ndarray]] = {}

    for tf in TIMEFRAMES:
        for run in tf_runs[tf]:
            n = len(run.c_int)
            bar_idx = np.arange(n, dtype=np.int32)
            base_meta = {
                "tf": np.full(n, tf, dtype=object),
                "symbol": np.full(n, run.symbol, dtype=object),
                "run_id": np.full(n, run.run_id, dtype=object),
                "bar_idx": bar_idx,
                "close_ts": run.close_ts,
            }

            # M1 on W1-M and W1-L
            m1_cols = dict(base_meta)
            for sc in M1_SCALES:
                tag = sc.lower().replace("-", "_")
                w1_list = w1_by_run_scale.get((run.run_id, sc), [])
                pb, s_struct, s_act = compute_m1_structure_run(run.c_int, run.atr60_raw, run.tick_size, w1_list)
                segs_m1_struct[sc][run.run_id] = s_struct
                segs_m1_active[sc][run.run_id] = s_act
                dirs_m1[sc][run.run_id] = pb["macro_dir"]
                for k, v in pb.items():
                    m1_cols[f"{tag}_{k}"] = v
            m1_rows.append(pd.DataFrame(m1_cols))

            # M2 on 0.25, 0.40, 0.60 (anchored at W1-M)
            m2_cols = dict(base_meta)
            w1m_list = w1_by_run_scale.get((run.run_id, "W1-M"), [])
            for a in M2_RETRACE_RATIOS:
                ak = f"{int(round(a * 100))}"
                pb2, s2 = compute_m2_retracement_run(run.c_int, run.sum_tr60_int, run.tick_size, w1m_list, a)
                segs_m2[ak][run.run_id] = s2
                dirs_m2[ak][run.run_id] = pb2["macro_dir"]
                for k, v in pb2.items():
                    m2_cols[f"r{ak}_{k}"] = v
            m2_rows.append(pd.DataFrame(m2_cols))

            # M3 on W=20, 60, 120
            m3_cols = dict(base_meta)
            for w in M3_WINDOWS:
                pb3, s3_c, s3_a = compute_m3_path_fit_run(run.c_int, run.atr60_raw, run.tick_size, w)
                segs_m3_causal[w][run.run_id] = s3_c
                segs_m3_anchored[w][run.run_id] = s3_a
                dirs_m3[w][run.run_id] = pb3["trend_dir"]
                for k, v in pb3.items():
                    m3_cols[f"w{w}_{k}"] = v
            m3_rows.append(pd.DataFrame(m3_cols))

            run_macro_cache[run.run_id] = {
                "m1_w1m_dir": dirs_m1["W1-M"][run.run_id],
                "m1_w1l_dir": dirs_m1["W1-L"][run.run_id],
                "m2_25_dir": dirs_m2["25"][run.run_id],
                "m2_40_dir": dirs_m2["40"][run.run_id],
                "m2_60_dir": dirs_m2["60"][run.run_id],
                "m3_20_dir": dirs_m3[20][run.run_id],
                "m3_60_dir": dirs_m3[60][run.run_id],
                "m3_120_dir": dirs_m3[120][run.run_id],
            }

    # Save private parquets (§13.1)
    priv = card_dir / "private_local"
    priv.mkdir(parents=True, exist_ok=True)
    pd.concat(m1_rows, ignore_index=True).to_parquet(priv / "macro_structure.parquet", index=False)
    pd.concat(m2_rows, ignore_index=True).to_parquet(priv / "macro_retracement.parquet", index=False)
    pd.concat(m3_rows, ignore_index=True).to_parquet(priv / "macro_path_fit.parquet", index=False)

    # --- §4.4 Three-Way Agreement & Local-vs-Macro Alignment Matrix ---
    # Primary representative tuple: (M1=W1-L, M2=0.40, M3=W60)
    bar_agree = {
        "total_bars": 0,
        "all_three_aligned": 0,
        "two_aligned": 0,
        "all_divergent": 0,
        "macro_unknown": 0,
        "single_method_only_known": 0,
    }
    by_tf_bar_agree: Dict[str, Dict[str, int]] = {}
    for tf in TIMEFRAMES:
        ta = {k: 0 for k in bar_agree}
        for run in tf_runs[tf]:
            rc = run_macro_cache[run.run_id]
            d1 = rc["m1_w1l_dir"]
            d2 = rc["m2_40_dir"]
            d3 = rc["m3_60_dir"]
            n = len(d1)
            n_pos = (d1 == 1).astype(np.int8) + (d2 == 1).astype(np.int8) + (d3 == 1).astype(np.int8)
            n_neg = (d1 == -1).astype(np.int8) + (d2 == -1).astype(np.int8) + (d3 == -1).astype(np.int8)
            all3 = (n_pos == 3) | (n_neg == 3)
            two = ((n_pos == 2) & (n_neg == 0)) | ((n_neg == 2) & (n_pos == 0))
            unk = (n_pos == 0) & (n_neg == 0)
            one_only = ((n_pos == 1) & (n_neg == 0)) | ((n_neg == 1) & (n_pos == 0))
            div = (n_pos >= 1) & (n_neg >= 1)  # opposing directions present!
            assert int(all3.sum() + two.sum() + unk.sum() + one_only.sum() + div.sum()) == n
            ta["total_bars"] += n
            ta["all_three_aligned"] += int(all3.sum())
            ta["two_aligned"] += int(two.sum())
            ta["all_divergent"] += int(div.sum())
            ta["macro_unknown"] += int(unk.sum())
            ta["single_method_only_known"] += int(one_only.sum())
        by_tf_bar_agree[tf] = ta
        for k in bar_agree:
            bar_agree[k] += ta[k]

    # Local leg alignment at causal confirmation T (cross-scale dedup complete legs >= 4 ATR & all)
    def _leg_macro_align(df_legs: pd.DataFrame) -> Dict[str, Any]:
        n_l = len(df_legs)
        if n_l == 0:
            return {"n_legs": 0}
        c_all3 = c_two = c_div = c_unk = c_one = 0
        c_with = c_counter = c_local_unk = 0
        # Consensus macro direction = majority sign (at least 2 of 3 agree and 0 opposing, or sum of signs != 0 -> use strict 2-of-3 majority)
        for r in df_legs.itertuples(index=False):
            rc = run_macro_cache[str(r.run_id)]
            t = int(r.start_confirmed_at)
            s = int(r.direction)
            vals = (int(rc["m1_w1l_dir"][t]), int(rc["m2_40_dir"][t]), int(rc["m3_60_dir"][t]))
            np_ = sum(1 for v in vals if v == 1)
            nn_ = sum(1 for v in vals if v == -1)
            if np_ == 3 or nn_ == 3:
                c_all3 += 1
            elif (np_ == 2 and nn_ == 0) or (nn_ == 2 and np_ == 0):
                c_two += 1
            elif np_ == 0 and nn_ == 0:
                c_unk += 1
            elif (np_ == 1 and nn_ == 0) or (nn_ == 1 and np_ == 0):
                c_one += 1
            else:
                c_div += 1
            # Majority sign (>=2 agree)
            maj = 1 if np_ >= 2 else (-1 if nn_ >= 2 else 0)
            if maj == 0:
                c_local_unk += 1
            elif maj == s:
                c_with += 1
            else:
                c_counter += 1
        return {
            "n_legs": n_l,
            "all_three_aligned_rate": round(c_all3 / n_l, 6),
            "two_aligned_rate": round(c_two / n_l, 6),
            "single_method_only_rate": round(c_one / n_l, 6),
            "divergent_opposing_rate": round(c_div / n_l, 6),
            "macro_unknown_rate": round(c_unk / n_l, 6),
            "local_with_macro_majority_rate": round(c_with / n_l, 6),
            "local_counter_macro_majority_rate": round(c_counter / n_l, 6),
            "local_macro_unknown_or_split_rate": round(c_local_unk / n_l, 6),
        }

    comp_legs = leg_inv[leg_inv["is_complete"]]
    leg_align_summary = {
        "primary_tuple": "M1=W1-L, M2=0.40, M3=W60 (evaluated strictly causally at leg start_confirmed_at T)",
        "all_xs_dedup_legs": _leg_macro_align(comp_legs[comp_legs["is_xs_dedup_all"]]),
        "ge4_xs_dedup_legs": _leg_macro_align(comp_legs[comp_legs["is_xs_dedup_ge4"]]),
        "ge8_xs_dedup_legs": _leg_macro_align(comp_legs[comp_legs["is_xs_dedup_ge8"]]),
    }

    # --- §5 Independent Evaluation of ALL M1, M2, M3 Variants + Joint Coverage with W1 ---
    eval_results: Dict[str, Any] = {}
    eval_results["BASELINE_W1_4SCALE"] = evaluate_segments_against_benchmark(
        tf_runs, ref_df, w1_all_segs_by_run, None, w1_segs_by_run=None
    )
    for sc in M1_SCALES:
        tag = sc.replace("-", "")
        eval_results[f"M1_{tag}_STRUCTURAL_SPAN"] = evaluate_segments_against_benchmark(
            tf_runs, ref_df, segs_m1_struct[sc], dirs_m1[sc], w1_segs_by_run=w1_all_segs_by_run
        )
        eval_results[f"M1_{tag}_CAUSAL_ACTIVE_SPAN"] = evaluate_segments_against_benchmark(
            tf_runs, ref_df, segs_m1_active[sc], dirs_m1[sc], w1_segs_by_run=w1_all_segs_by_run
        )
    for a in M2_RETRACE_RATIOS:
        ak = f"{int(round(a * 100))}"
        eval_results[f"M2_RETRACE_{ak}"] = evaluate_segments_against_benchmark(
            tf_runs, ref_df, segs_m2[ak], dirs_m2[ak], w1_segs_by_run=w1_all_segs_by_run
        )
    for w in M3_WINDOWS:
        eval_results[f"M3_PATHFIT_W{w}_ANCHORED"] = evaluate_segments_against_benchmark(
            tf_runs, ref_df, segs_m3_anchored[w], dirs_m3[w], w1_segs_by_run=w1_all_segs_by_run
        )
        eval_results[f"M3_PATHFIT_W{w}_CAUSAL_ACTIVE"] = evaluate_segments_against_benchmark(
            tf_runs, ref_df, segs_m3_causal[w], dirs_m3[w], w1_segs_by_run=w1_all_segs_by_run
        )

    # Joint union of all 3 primary methods + W1
    joint_all_segs: Dict[str, List[MacroSegment]] = {}
    for tf in TIMEFRAMES:
        for run in tf_runs[tf]:
            rid = run.run_id
            joint_all_segs[rid] = (
                list(w1_all_segs_by_run.get(rid, []))
                + list(segs_m1_struct["W1-L"].get(rid, []))
                + list(segs_m2["40"].get(rid, []))
                + list(segs_m2["60"].get(rid, []))
                + list(segs_m3_anchored[60].get(rid, []))
            )
    eval_results["UNION_ALL_M1_M2_M3_PLUS_W1"] = evaluate_segments_against_benchmark(
        tf_runs, ref_df, joint_all_segs, None, w1_segs_by_run=None
    )

    # 5-seed random-path control
    random_ctrl = _run_random_path_macro_control(tf_runs)

    # Determine MACRO_RECONSTRUCTION_VERDICT honestly against §5 targets (single-method independent check)
    single_methods = [
        k for k in eval_results.keys() if k not in ("BASELINE_W1_4SCALE", "UNION_ALL_M1_M2_M3_PLUS_W1")
    ]
    passing_single_methods = [k for k in single_methods if eval_results[k]["meets_all_sec5_targets_pooled"]]
    best_single_method = max(
        single_methods,
        key=lambda k: eval_results[k]["pooled_ge8_confirmable"]["single_wave_recall"] or 0.0,
    )
    macro_verdict = "DEVELOPMENT_SIGNAL_FOUND" if passing_single_methods else "NOT_ESTABLISHED"

    macro_recon_json = {
        "schema_version": "D13_LOCAL_LEG_MACRO_RECONSTRUCTION_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "sec5_targets": {
            "single_wave_recall_min": TARGET_RECALL_RATE,
            "fragmentation_rate_max": TARGET_FRAG_MAX,
            "over_merge_rate_max": TARGET_OVER_MERGE_MAX,
            "upstream_w1_baseline_recall": 0.386811,
            "upstream_w1_baseline_fragmentation": 0.440692,
            "upstream_w1_baseline_over_merge": 0.002413,
        },
        "macro_reconstruction_verdict": macro_verdict,
        "passing_single_methods_all_3_targets": passing_single_methods,
        "best_single_method_by_recall": {
            "method": best_single_method,
            "single_wave_recall": eval_results[best_single_method]["pooled_ge8_confirmable"]["single_wave_recall"],
            "fragmentation_rate": eval_results[best_single_method]["pooled_ge8_confirmable"]["fragmentation_rate"],
            "over_merge_rate": eval_results[best_single_method]["pooled_ge8_confirmable"]["over_merge_rate"],
            "time_coverage_ratio": eval_results[best_single_method]["time_coverage_ratio"],
        },
        "three_way_agreement_bar_level": {
            "pooled_all_4tf": {
                **bar_agree,
                "all_three_aligned_rate": round(bar_agree["all_three_aligned"] / max(bar_agree["total_bars"], 1), 6),
                "two_aligned_rate": round(bar_agree["two_aligned"] / max(bar_agree["total_bars"], 1), 6),
                "divergent_opposing_rate": round(bar_agree["all_divergent"] / max(bar_agree["total_bars"], 1), 6),
                "macro_unknown_rate": round(bar_agree["macro_unknown"] / max(bar_agree["total_bars"], 1), 6),
            },
            "by_tf": by_tf_bar_agree,
        },
        "local_leg_vs_macro_alignment": leg_align_summary,
        "method_evaluations": eval_results,
    }

    macro_frag_json = {
        "schema_version": "D13_LOCAL_LEG_MACRO_FRAGMENTATION_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "anti_gaming_summary_by_method": {
            k: {
                "single_wave_recall": v["pooled_ge8_confirmable"]["single_wave_recall"],
                "fragmentation_rate": v["pooled_ge8_confirmable"]["fragmentation_rate"],
                "over_merge_rate": v["pooled_ge8_confirmable"]["over_merge_rate"],
                "time_coverage_ratio": v["time_coverage_ratio"],
                "iou_p50": v["pooled_ge8_confirmable"]["iou_p50"],
                "adv_ret_p50": v["pooled_ge8_confirmable"]["adv_ret_p50"],
                "over_extension_p50": v["pooled_ge8_confirmable"]["over_extension_p50"],
                "matched_rev_contamination_mean": v["pooled_ge8_confirmable"]["matched_rev_contamination_mean"],
                "internal_max_dd_atr_p50": v["internal_max_dd_atr_p50"],
                "internal_dd_ratio_p50": v["internal_dd_ratio_p50"],
                "segment_swallows_opp_ge4atr_rate": v["segment_swallows_opp_ge4atr_rate"],
                "union_with_w1_single_wave_recall": v["pooled_ge8_confirmable"].get("union_with_w1_single_wave_recall"),
            }
            for k, v in eval_results.items()
        },
        "random_path_control": random_ctrl,
    }

    ev = card_dir / "evidence"
    write_json(ev / "macro_reconstruction.json", macro_recon_json)
    write_json(ev / "macro_fragmentation.json", macro_frag_json)

    return run_macro_cache, macro_recon_json, macro_frag_json
