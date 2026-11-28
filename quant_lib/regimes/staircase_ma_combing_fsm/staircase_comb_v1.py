r"""Atomic Lamp 2: Causal Dow Staircase (`HH-HL`) Progressive MA Combing FSM
(`staircase_comb_v1`, D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80).

Purpose & Decoupled Role:
  - Captures Genesis Archetype C (`阶梯波浪理顺均线`, e.g. `CFFEX.MO2612-C-6000 3m 2026-11-27 09:33~11:03`):
    market launches from tangled or 100% inverted MAs WITHOUT a horizontal box or smooth single-wave arc,
    instead alternating `Break Prev Swing High (HH) -> Shallow Higher-Low Pullback (HL) -> Break Prev High (HH)`
    to comb `MA5..60` pair-by-pair into trend alignment (`comb6: 4/15 -> 10/15 -> 13/15 -> 15/15`).
  - Eliminates `ma_cascade_v1`'s pullback dropout flicker (`MO 3m 10:03` & `10:18~10:27`) via
    `SCB3_COMBING_HL_PULLBACK` (price pulling back above confirmed Higher Low while mid-slow MA
    combing score `comb_mid` holds its ratchet without uncombing).
  - Pure continuous OHLC, bit-exact mirror symmetry (`P' = K - P`) & positive scaling (`D-75`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-staircase-comb-fsm"

SCB0_IDLE = 0
SCB1_FIRST_STEP_BUILD = 1
SCB2_COMBING_IMPULSE = 2
SCB3_COMBING_HL_PULLBACK = 3
SCB4_FULLY_COMBED_ORBIT = 4

STAIRCASE_STATE_NAMES: Dict[int, str] = {
    SCB0_IDLE: "SCB0_IDLE",
    SCB1_FIRST_STEP_BUILD: "SCB1_FIRST_STEP_BUILD",
    SCB2_COMBING_IMPULSE: "SCB2_COMBING_IMPULSE",
    SCB3_COMBING_HL_PULLBACK: "SCB3_COMBING_HL_PULLBACK",
    SCB4_FULLY_COMBED_ORBIT: "SCB4_FULLY_COMBED_ORBIT",
}

STAIRCASE_FORMULATIONS: Tuple[str, ...] = (
    "F1_DowPivots_CombGain",
    "F2_RatchetHL_MidCombNonDec",
    "F3_StrictTwoHL_FullComb",
)

CORE6_PERIODS: Tuple[int, ...] = (5, 10, 20, 35, 50, 60)
MID5_PERIODS: Tuple[int, ...] = (10, 20, 35, 50, 60)


@dataclass(frozen=True)
class StaircaseCombParams:
    """Dimensionless causal parameters for `staircase_comb_v1`."""

    swing_rev_atr: float = 0.85
    hl_min_gain_atr: float = 0.08
    hh_min_brk_atr: float = 0.04
    hl_hold_tol_atr: float = 0.15
    comb_gain_win: int = 35
    mid_ratchet_win: int = 12


def _compute_combing_scores_for_side(
    m_dict: Dict[int, np.ndarray],
    atr: np.ndarray,
    sgn: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return `(comb6, comb_mid)` in `[0.0, 1.0]` for direction `sgn` (`+1` or `-1`)."""
    n = len(atr)
    sf = float(sgn)
    tol = 1e-7 * np.where(np.isfinite(atr) & (atr > 0.0), atr, 1.0)

    cnt6 = np.zeros(n, dtype=np.float64)
    for i in range(len(CORE6_PERIODS)):
        ma_a = m_dict[CORE6_PERIODS[i]]
        for j in range(i + 1, len(CORE6_PERIODS)):
            ma_b = m_dict[CORE6_PERIODS[j]]
            ok = np.isfinite(ma_a) & np.isfinite(ma_b) & ((sf * (ma_a - ma_b)) > tol)
            cnt6 += np.where(ok, 1.0, 0.0)

    cnt_mid = np.zeros(n, dtype=np.float64)
    for i in range(len(MID5_PERIODS)):
        ma_a = m_dict[MID5_PERIODS[i]]
        for j in range(i + 1, len(MID5_PERIODS)):
            ma_b = m_dict[MID5_PERIODS[j]]
            ok = np.isfinite(ma_a) & np.isfinite(ma_b) & ((sf * (ma_a - ma_b)) > tol)
            cnt_mid += np.where(ok, 1.0, 0.0)

    return cnt6 / 15.0, cnt_mid / 10.0


def _scan_causal_dow_swings(
    y_hi: np.ndarray,
    y_lo: np.ndarray,
    y_c: np.ndarray,
    atr: np.ndarray,
    params: StaircaseCombParams,
) -> Dict[str, np.ndarray]:
    """Single-pass O(N) zero-lookahead ATR ZigZag staircase tracker in directional coordinates."""
    n = len(y_c)
    hl_cnt_arr = np.zeros(n, dtype=np.int32)
    hh_cnt_arr = np.zeros(n, dtype=np.int32)
    struct_ok_arr = np.zeros(n, dtype=bool)
    in_pb_leg_arr = np.zeros(n, dtype=bool)
    last_hl_arr = np.full(n, np.nan, dtype=np.float64)

    leg = 0  # 0=uninit, +1=upswing, -1=downswing
    cur_pk = np.nan
    cur_tr = np.nan
    prev_sw_hi = np.nan
    prev_sw_lo = np.nan
    hl_cnt = 0
    hh_cnt = 0
    cur_leg_broke_hh = False

    rev_k = float(params.swing_rev_atr)
    hl_k = float(params.hl_min_gain_atr)
    hh_k = float(params.hh_min_brk_atr)
    tol_k = float(params.hl_hold_tol_atr)

    for t in range(n):
        at = float(atr[t])
        if (not np.isfinite(at)) or at <= 0.0 or (not np.isfinite(y_c[t])):
            continue
        hi_t = float(y_hi[t])
        lo_t = float(y_lo[t])
        c_t = float(y_c[t])

        if leg == 0:
            cur_pk = hi_t
            cur_tr = lo_t
            leg = 1
            continue

        if leg == 1:
            if hi_t >= cur_pk:
                cur_pk = hi_t
            if np.isfinite(prev_sw_hi) and (not cur_leg_broke_hh) and (cur_pk > prev_sw_hi + hh_k * at):
                hh_cnt += 1
                cur_leg_broke_hh = True
            # Confirm swing high & switch to pullback leg on ATR reversal
            if (cur_pk - lo_t >= rev_k * at) and (hi_t < cur_pk):
                prev_sw_hi = cur_pk
                leg = -1
                cur_tr = lo_t
                cur_leg_broke_hh = False
        else:
            if lo_t <= cur_tr:
                cur_tr = lo_t
            # If pullback violates previous confirmed swing low beyond tolerance, staircase resets!
            if np.isfinite(prev_sw_lo) and (cur_tr < prev_sw_lo - tol_k * at):
                hl_cnt = 0
                hh_cnt = 0
            # Confirm swing low & switch to impulse leg on ATR rebound
            if (hi_t - cur_tr >= rev_k * at) and (lo_t > cur_tr):
                if np.isfinite(prev_sw_lo):
                    if cur_tr > prev_sw_lo + hl_k * at:
                        hl_cnt += 1
                    elif cur_tr < prev_sw_lo - tol_k * at:
                        hl_cnt = 0
                        hh_cnt = 0
                else:
                    # First confirmed trough establishes anchor low
                    hl_cnt = max(hl_cnt, 0)
                prev_sw_lo = cur_tr
                leg = 1
                cur_pk = hi_t
                cur_leg_broke_hh = np.isfinite(prev_sw_hi) and (cur_pk > prev_sw_hi + hh_k * at)
                if cur_leg_broke_hh:
                    hh_cnt += 1

        # Live structure check on bar t
        anchor_lo = prev_sw_lo
        struct_ok = np.isfinite(anchor_lo) and (c_t >= anchor_lo - tol_k * at) and (lo_t >= anchor_lo - 0.35 * at)
        if not struct_ok and np.isfinite(anchor_lo) and (c_t < anchor_lo - 0.35 * at):
            hl_cnt = 0
            hh_cnt = 0

        hl_cnt_arr[t] = hl_cnt
        hh_cnt_arr[t] = hh_cnt
        struct_ok_arr[t] = struct_ok
        in_pb_leg_arr[t] = leg == -1
        last_hl_arr[t] = anchor_lo

    return {
        "hl_count": hl_cnt_arr,
        "hh_count": hh_cnt_arr,
        "struct_ok": struct_ok_arr,
        "in_pb_leg": in_pb_leg_arr,
        "last_hl": last_hl_arr,
    }


def precompute_staircase_comb_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    params: StaircaseCombParams = StaircaseCombParams(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute mirror-symmetric `staircase_comb_v1` arrays across all 3 formulations & both sides."""
    o_arr = np.asarray(opens, dtype=np.float64)
    h_arr = np.asarray(highs, dtype=np.float64)
    l_arr = np.asarray(lows, dtype=np.float64)
    c_arr = np.asarray(closes, dtype=np.float64)
    n = len(c_arr)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=CORE6_PERIODS)
    )
    for p in CORE6_PERIODS:
        ensure_period(pctx, p)

    c_rel = pctx["c_rel"]
    h_rel = pctx["h_rel"]
    l_rel = pctx["l_rel"]
    atr = pctx["atr"]
    m_dict = {p: pctx["kin"][p]["ma_rel"] for p in CORE6_PERIODS}
    u20 = pctx["kin"][20]["v_bar"]
    u35 = pctx["kin"][35]["v_bar"]

    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {fm: {} for fm in STAIRCASE_FORMULATIONS}
    g_win = int(params.comb_gain_win)
    r_win = int(params.mid_ratchet_win)

    for sgn in (1, -1):
        sf = float(sgn)
        y_hi = h_rel if sgn == 1 else -l_rel
        y_lo = l_rel if sgn == 1 else -h_rel
        y_c = sf * c_rel
        y_m20 = sf * m_dict[20]
        y_m35 = sf * m_dict[35]
        u20_s = np.nan_to_num(sf * u20, nan=-999.0)
        u35_s = np.nan_to_num(sf * u35, nan=-999.0)

        comb6, comb_mid = _compute_combing_scores_for_side(m_dict, atr, sgn)
        sw = _scan_causal_dow_swings(y_hi, y_lo, y_c, atr, params)

        # Rolling min comb6 over [t - g_win .. t] and rolling max comb_mid over [t - r_win .. t]
        comb6_gain = np.zeros(n, dtype=np.float64)
        mid_non_dec = np.zeros(n, dtype=bool)
        for t in range(n):
            lo_g = max(0, t - g_win)
            comb6_gain[t] = comb6[t] - float(np.min(comb6[lo_g : t + 1]))
            lo_r = max(0, t - r_win)
            mid_non_dec[t] = comb_mid[t] >= (float(np.max(comb_mid[lo_r : t + 1])) - 0.101)

        valid_60 = np.isfinite(m_dict[60]) & np.isfinite(atr) & (atr > 0.0)
        c_above_20 = valid_60 & (y_c > y_m20)
        c_above_35_buf = valid_60 & (y_c >= y_m35 - 0.20 * atr)
        slope_fwd = (u20_s >= 0.08) | (u35_s >= 0.08)

        hl_c = sw["hl_count"]
        hh_c = sw["hh_count"]
        st_ok = sw["struct_ok"]

        for fm in STAIRCASE_FORMULATIONS:
            state = np.zeros(n, dtype=np.int8)
            if fm == "F1_DowPivots_CombGain":
                stair_ok = valid_60 & st_ok & (hl_c >= 1) & (hh_c >= 1) & slope_fwd
                active_comb = stair_ok & (comb6 >= 0.60) & (comb6_gain >= 0.25)
            elif fm == "F2_RatchetHL_MidCombNonDec":
                stair_ok = (
                    valid_60
                    & st_ok
                    & (((hl_c >= 1) & (hh_c >= 1)) | ((hh_c >= 2) & c_above_35_buf))
                    & slope_fwd
                )
                active_comb = (
                    stair_ok
                    & mid_non_dec
                    & (comb6 >= 0.65)
                    & ((comb6_gain >= 0.25) | ((comb6 >= 0.85) & (hl_c >= 1)))
                )
            else:
                # F3_StrictTwoHL_FullComb
                stair_ok = valid_60 & st_ok & (hl_c >= 2) & (hh_c >= 2) & slope_fwd
                active_comb = stair_ok & mid_non_dec & (comb_mid >= 0.70) & (comb6 >= 0.73)

            build_m = valid_60 & st_ok & ((hl_c >= 1) | (hh_c >= 1)) & (comb6 >= 0.40) & (~active_comb)
            full_m = active_comb & (comb6 >= (14.0 / 15.0 - 1e-9)) & c_above_35_buf
            imp_m = active_comb & (~full_m) & c_above_20 & (~sw["in_pb_leg"])
            pb_m = active_comb & (~full_m) & (~imp_m) & c_above_35_buf

            state[build_m] = SCB1_FIRST_STEP_BUILD
            state[imp_m] = SCB2_COMBING_IMPULSE
            state[pb_m] = SCB3_COMBING_HL_PULLBACK
            state[full_m] = SCB4_FULLY_COMBED_ORBIT

            is_active = (state == SCB2_COMBING_IMPULSE) | (state == SCB3_COMBING_HL_PULLBACK) | (state == SCB4_FULLY_COMBED_ORBIT)
            by_form[fm][sgn] = {
                "state": state,
                "comb6": comb6,
                "comb_mid": comb_mid,
                "comb6_gain": comb6_gain,
                "hl_count": hl_c,
                "hh_count": hh_c,
                "is_staircase_active": is_active,
                "is_hl_pullback_hold": state == SCB3_COMBING_HL_PULLBACK,
                "is_fully_combed": state == SCB4_FULLY_COMBED_ORBIT,
            }

    return {
        "version": VERSION,
        "n": n,
        "params": params,
        "prim_ctx": pctx,
        "by_form": by_form,
    }


def scan_staircase_comb_for_side(
    stair_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_RatchetHL_MidCombNonDec",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in STAIRCASE_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return stair_ctx["by_form"][formulation][side]


def make_staircase_comb_regime_gate(
    *,
    mode: str = "staircase_active",
    formulation: str = "F2_RatchetHL_MidCombNonDec",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        sctx = cache.get(key)
        if sctx is None:
            cache.clear()
            sctx = precompute_staircase_comb_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
            )
            cache[key] = sctx
        d = sctx["by_form"][formulation][side]
        if mode == "hl_pullback_only":
            return bool(d["is_hl_pullback_hold"][bar_index])
        if mode == "fully_combed_only":
            return bool(d["is_fully_combed"][bar_index])
        return bool(d["is_staircase_active"][bar_index])

    return _gate


REGIME_FN = make_staircase_comb_regime_gate()
