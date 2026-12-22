"""F07 Causal Entry Timing & Pullback Depth Paired First-Passage Barrier Audit (L12).

HARD INVARIANTS (L12):
1. Entry trigger universe is 100% causal (<= t0 ONLY), including ALL failed counterexamples.
   NEVER filters by post-hoc waves or lifecycle_annotation!
2. Same-bar dual touch of SL and TP is CONSERVATIVELY scored as LOSS (SL first, -1.0 R gross).
3. Crossing segment boundary, gap_break, or >= 1577836800 is RIGHT_CENSORED (never spliced).
4. Reports gross, 1t, and 2t net E[R_net], win_rate_diff, MAE/MFE, time_stop_rate, miss_rate,
   opportunity-adjusted per-signal E[R_net], and 2018/2019 + 8-symbol same-sign stability.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.stats import norm

from .binding import (
    D10_MATURE_8,
    F07_CONSERVATIVE_DUAL_TOUCH_RULE,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    Y2018_START_TS,
    Y2019_START_TS,
)


def evaluate_first_passage_barrier(
    *,
    seg_bar_idxs: np.ndarray,
    seg_close_ts: np.ndarray,
    seg_highs: np.ndarray,
    seg_lows: np.ndarray,
    seg_closes: np.ndarray,
    seg_atrs: np.ndarray,
    seg_gaps: np.ndarray,
    seg_valids: np.ndarray,
    entry_pos: int,
    direction: int,
    k_sl: float,
    mk_ratio: float,
    t_max: int,
    cost_1t_price: float,
    cost_2t_price: float,
    max_ts_exclusive: int = PRE20_CUTOFF_TS,
) -> Dict[str, Any]:
    """Fixed-risk first-passage barrier with strict conservative dual-touch SL-first scoring."""
    n = len(seg_closes)
    if entry_pos < 0 or entry_pos >= n:
        return {"status": "RIGHT_CENSORED", "exit_pos": -1}
    if (not bool(seg_valids[entry_pos])) or bool(seg_gaps[entry_pos]) or int(seg_close_ts[entry_pos]) >= max_ts_exclusive:
        return {"status": "RIGHT_CENSORED", "exit_pos": -1}
    atr_e = float(seg_atrs[entry_pos])
    if (not math.isfinite(atr_e)) or atr_e <= 0.0:
        return {"status": "UNKNOWN_MISSING_ATR", "exit_pos": -1}

    entry_px = float(seg_closes[entry_pos])
    sl_dist = float(k_sl) * atr_e
    tp_dist = float(k_sl) * float(mk_ratio) * atr_e
    c1_r = cost_1t_price / sl_dist
    c2_r = cost_2t_price / sl_dist

    if direction == 1:
        sl_px = entry_px - sl_dist
        tp_px = entry_px + tp_dist
    else:
        sl_px = entry_px + sl_dist
        tp_px = entry_px - tp_dist

    mfe_r = 0.0
    mae_r = 0.0
    prev_bidx = int(seg_bar_idxs[entry_pos])

    for step in range(1, t_max + 1):
        j = entry_pos + step
        if j >= n:
            return {"status": "RIGHT_CENSORED", "exit_pos": -1}
        if (
            (not bool(seg_valids[j]))
            or bool(seg_gaps[j])
            or int(seg_bar_idxs[j]) != prev_bidx + 1
            or int(seg_close_ts[j]) >= max_ts_exclusive
        ):
            return {"status": "RIGHT_CENSORED", "exit_pos": -1}
        prev_bidx = int(seg_bar_idxs[j])

        hi_j = float(seg_highs[j])
        lo_j = float(seg_lows[j])
        if direction == 1:
            fav = (hi_j - entry_px) / sl_dist
            adv = (entry_px - lo_j) / sl_dist
            hit_sl = lo_j <= sl_px
            hit_tp = hi_j >= tp_px
        else:
            fav = (entry_px - lo_j) / sl_dist
            adv = (hi_j - entry_px) / sl_dist
            hit_sl = hi_j >= sl_px
            hit_tp = lo_j <= tp_px

        if fav > mfe_r:
            mfe_r = fav
        if adv > mae_r:
            mae_r = adv

        # HARD L12 RULE: same-bar dual touch -> conservative LOSS (SL first)
        if hit_sl and hit_tp:
            r_g = -1.0
            return {
                "status": "DUAL_TOUCH_SL_LOSS",
                "dual_touch": True,
                "exit_pos": j,
                "exit_ts": int(seg_close_ts[j]),
                "hold_bars": step,
                "r_gross": r_g,
                "r_1t": r_g - c1_r,
                "r_2t": r_g - c2_r,
                "win": 0,
                "mfe_r": mfe_r,
                "mae_r": mae_r,
            }
        if hit_sl:
            r_g = -1.0
            return {
                "status": "SL_HIT",
                "dual_touch": False,
                "exit_pos": j,
                "exit_ts": int(seg_close_ts[j]),
                "hold_bars": step,
                "r_gross": r_g,
                "r_1t": r_g - c1_r,
                "r_2t": r_g - c2_r,
                "win": 0,
                "mfe_r": mfe_r,
                "mae_r": mae_r,
            }
        if hit_tp:
            r_g = float(mk_ratio)
            return {
                "status": "TP_HIT",
                "dual_touch": False,
                "exit_pos": j,
                "exit_ts": int(seg_close_ts[j]),
                "hold_bars": step,
                "r_gross": r_g,
                "r_1t": r_g - c1_r,
                "r_2t": r_g - c2_r,
                "win": 1,
                "mfe_r": mfe_r,
                "mae_r": mae_r,
            }

    # Time stop at entry_pos + t_max
    j_end = entry_pos + t_max
    r_g = float(direction) * (float(seg_closes[j_end]) - entry_px) / sl_dist
    return {
        "status": "TIME_STOP",
        "dual_touch": False,
        "exit_pos": j_end,
        "exit_ts": int(seg_close_ts[j_end]),
        "hold_bars": t_max,
        "r_gross": r_g,
        "r_1t": r_g - c1_r,
        "r_2t": r_g - c2_r,
        "win": 1 if r_g > 0.0 else 0,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
    }


def _paired_two_sided_pvalue(diffs: np.ndarray, block_stride: int = 4) -> float:
    """Block-subsampled paired z-test p-value to account for serial overlap."""
    if len(diffs) < 10:
        return 1.0
    sub = diffs[:: max(1, block_stride)]
    if len(sub) < 5:
        sub = diffs
    sd = float(np.std(sub, ddof=1))
    if sd <= 1e-12:
        return 1.0
    z = abs(float(np.mean(sub))) / (sd / math.sqrt(float(len(sub))))
    return float(max(1e-15, min(1.0, 2.0 * (1.0 - norm.cdf(z)))))


# 30 preregistered F07 specs (3 causal triggers x delay strategies x barrier grid = 30 exact)
F07_TRIAL_SPECS_30: Tuple[Dict[str, Any], ...] = (
    # Trigger U1: Causal MA10 zero-cross velocity turn aligned with MA20 velocity (12 trials)
    {"spec_id": "F07_U1_PB_MA5_Q025_K10_M15_T16", "trigger": "U1_VEL10_TURN", "delay": "PB_MA5_025", "w_wait": 4, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U1_PB_MA10_Q000_K10_M15_T16", "trigger": "U1_VEL10_TURN", "delay": "PB_MA10_000", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U1_PB_MA20_Q025_K10_M15_T16", "trigger": "U1_VEL10_TURN", "delay": "PB_MA20_025", "w_wait": 8, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U1_PB_MA10_Q000_K10_M20_T32", "trigger": "U1_VEL10_TURN", "delay": "PB_MA10_000", "w_wait": 6, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U1_PB_MA20_Q000_K10_M20_T32", "trigger": "U1_VEL10_TURN", "delay": "PB_MA20_000", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U1_PB_MA35_Q025_K10_M20_T32", "trigger": "U1_VEL10_TURN", "delay": "PB_MA35_025", "w_wait": 12, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U1_PB_MA10_Q000_K15_M15_T32", "trigger": "U1_VEL10_TURN", "delay": "PB_MA10_000", "w_wait": 6, "k_sl": 1.5, "mk": 1.5, "t_max": 32},
    {"spec_id": "F07_U1_PB_MA20_Q000_K15_M20_T32", "trigger": "U1_VEL10_TURN", "delay": "PB_MA20_000", "w_wait": 8, "k_sl": 1.5, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U1_EV_ACCEL5_K10_M15_T16", "trigger": "U1_VEL10_TURN", "delay": "EV_ACCEL5", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U1_EV_ACCEL10_K10_M20_T32", "trigger": "U1_VEL10_TURN", "delay": "EV_ACCEL10", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U1_EV_VEL5_K15_M15_T32", "trigger": "U1_VEL10_TURN", "delay": "EV_VEL5", "w_wait": 8, "k_sl": 1.5, "mk": 1.5, "t_max": 32},
    {"spec_id": "F07_U1_PB_MA20_Q050_K15_M15_T16", "trigger": "U1_VEL10_TURN", "delay": "PB_MA20_050", "w_wait": 6, "k_sl": 1.5, "mk": 1.5, "t_max": 16},
    # Trigger U2: Causal S2 never-cross-zero decel->reaccel on MA20 (9 trials)
    {"spec_id": "F07_U2_PB_MA5_Q025_K10_M15_T16", "trigger": "U2_S2_MA20", "delay": "PB_MA5_025", "w_wait": 4, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U2_PB_MA10_Q000_K10_M15_T16", "trigger": "U2_S2_MA20", "delay": "PB_MA10_000", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U2_PB_MA20_Q025_K10_M20_T32", "trigger": "U2_S2_MA20", "delay": "PB_MA20_025", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U2_PB_MA20_Q000_K15_M15_T32", "trigger": "U2_S2_MA20", "delay": "PB_MA20_000", "w_wait": 8, "k_sl": 1.5, "mk": 1.5, "t_max": 32},
    {"spec_id": "F07_U2_PB_MA35_Q025_K15_M20_T32", "trigger": "U2_S2_MA20", "delay": "PB_MA35_025", "w_wait": 12, "k_sl": 1.5, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U2_EV_ACCEL5_K10_M15_T16", "trigger": "U2_S2_MA20", "delay": "EV_ACCEL5", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U2_EV_ACCEL10_K10_M20_T32", "trigger": "U2_S2_MA20", "delay": "EV_ACCEL10", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U2_EV_VEL5_K15_M20_T32", "trigger": "U2_S2_MA20", "delay": "EV_VEL5", "w_wait": 8, "k_sl": 1.5, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U2_PB_MA10_Q025_K15_M15_T16", "trigger": "U2_S2_MA20", "delay": "PB_MA10_025", "w_wait": 4, "k_sl": 1.5, "mk": 1.5, "t_max": 16},
    # Trigger U3: Causal pure-price momentum onset (disp_w10 >= 0.75 ATR60 & vel_p30_5 same sign) (9 trials)
    {"spec_id": "F07_U3_PB_MA5_Q025_K10_M15_T16", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA5_025", "w_wait": 4, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U3_PB_MA10_Q025_K10_M15_T16", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA10_025", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U3_PB_MA10_Q000_K10_M20_T32", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA10_000", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U3_PB_MA20_Q025_K10_M20_T32", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA20_025", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U3_PB_MA20_Q000_K15_M15_T32", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA20_000", "w_wait": 12, "k_sl": 1.5, "mk": 1.5, "t_max": 32},
    {"spec_id": "F07_U3_PB_MA35_Q025_K15_M20_T32", "trigger": "U3_MOM_IMPULSE", "delay": "PB_MA35_025", "w_wait": 12, "k_sl": 1.5, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U3_EV_ACCEL5_K10_M15_T16", "trigger": "U3_MOM_IMPULSE", "delay": "EV_ACCEL5", "w_wait": 6, "k_sl": 1.0, "mk": 1.5, "t_max": 16},
    {"spec_id": "F07_U3_EV_ACCEL10_K10_M20_T32", "trigger": "U3_MOM_IMPULSE", "delay": "EV_ACCEL10", "w_wait": 8, "k_sl": 1.0, "mk": 2.0, "t_max": 32},
    {"spec_id": "F07_U3_EV_VEL5_K15_M15_T32", "trigger": "U3_MOM_IMPULSE", "delay": "EV_VEL5", "w_wait": 8, "k_sl": 1.5, "mk": 1.5, "t_max": 32},
)


def _find_delayed_entry_pos(
    *,
    delay_rule: str,
    t0_pos: int,
    direction: int,
    w_wait: int,
    seg_len: int,
    seg_bar_idxs: np.ndarray,
    seg_gaps: np.ndarray,
    seg_valids: np.ndarray,
    seg_dist: Dict[int, np.ndarray],
    seg_b_sign: Dict[int, np.ndarray],
    seg_s1: Dict[int, np.ndarray],
) -> Optional[int]:
    """Strictly causal delay trigger search inside [t0+1 .. t0+w_wait] within same contiguous segment."""
    prev_bidx = int(seg_bar_idxs[t0_pos])
    seen_dip = False
    for step in range(1, w_wait + 1):
        j = t0_pos + step
        if j >= seg_len:
            return None
        if (not bool(seg_valids[j])) or bool(seg_gaps[j]) or int(seg_bar_idxs[j]) != prev_bidx + 1:
            return None
        prev_bidx = int(seg_bar_idxs[j])

        if delay_rule.startswith("PB_MA"):
            parts = delay_rule.split("_")
            ma_p = int(parts[1][2:])
            q_thr = float(parts[2]) / 100.0
            dval = float(seg_dist[ma_p][j])
            if math.isfinite(dval) and (float(direction) * dval) <= q_thr:
                return j
        elif delay_rule == "EV_ACCEL5":
            # Pullback dip (B_5 against direction) followed by re-acceleration (B_5 with direction)
            bs = int(seg_b_sign[5][j])
            if bs * direction < 0:
                seen_dip = True
            elif seen_dip and bs * direction > 0:
                return j
        elif delay_rule == "EV_ACCEL10":
            bs = int(seg_b_sign[10][j])
            if bs * direction < 0:
                seen_dip = True
            elif seen_dip and bs * direction > 0:
                return j
        elif delay_rule == "EV_VEL5":
            if int(seg_s1[5][j]) == direction:
                return j
    return None


def run_f07_entry_timing_suite(
    *,
    bar_df: Any,
    cont_df: Any,
    fluid_df: Any,
    causal_arrays: Dict[str, Any],
    static_cost_table: Dict[str, Dict[str, Any]],
    start_trial_index: int = 211,
) -> Dict[str, Any]:
    """Execute all 30 F07 causal entry timing paired barrier trials on Dev-OOS 2018 & 2019 (purged)."""
    assert len(F07_TRIAL_SPECS_30) == 30

    # Pre-extract segment slices for fast execution
    vel5_all = cont_df["vel_p30_5"].to_numpy(dtype=np.float64)
    vel20_all = cont_df["vel_p30_20"].to_numpy(dtype=np.float64)
    disp10_all = cont_df["disp_w10"].to_numpy(dtype=np.float64)
    dist_all = {p: fluid_df[f"dist_close_ma{p}_atr60"].to_numpy(dtype=np.float64) for p in (5, 10, 20, 35)}

    seg_cache: List[Dict[str, Any]] = []
    for (sym, cid, sid), grp in bar_df.groupby(["symbol", "contract_id", "segment_id"], sort=True):
        pos = grp.index.to_numpy()
        cmeta = static_cost_table[str(sym)]
        c1_px = (1.0 + float(cmeta["fee_max_ticks"]) * float(cmeta["fee_buffer_mult"])) * float(cmeta["tick"])
        c2_px = (2.0 + float(cmeta["fee_max_ticks"]) * float(cmeta["fee_buffer_mult"])) * float(cmeta["tick"])

        b_idxs = grp["bar_idx_in_segment"].to_numpy(dtype=np.int64)
        c_ts = grp["close_ts"].to_numpy(dtype=np.int64)
        yrs = grp["year"].to_numpy(dtype=np.int32)
        highs = grp["high_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        lows = grp["low_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        closes = grp["close_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        atrs = grp["atr60_raw"].to_numpy(dtype=np.float64)
        gaps = grp["gap_break"].to_numpy(dtype=bool)
        valids = grp["valid_ohlc"].to_numpy(dtype=bool)

        s1_10 = causal_arrays["s1"][10][pos]
        s2_20 = causal_arrays["s2"][20][pos]
        v5 = vel5_all[pos]
        v20 = vel20_all[pos]
        d10 = disp10_all[pos]

        # Build the 3 strictly causal <= t0 trigger signal arrays (+1 long, -1 short, 0 none)
        n_seg = len(pos)
        u1 = np.zeros(n_seg, dtype=np.int8)
        u2 = np.zeros(n_seg, dtype=np.int8)
        u3 = np.zeros(n_seg, dtype=np.int8)
        for i in range(1, n_seg):
            if np.isfinite(v20[i]):
                if int(s1_10[i]) == 1 and v20[i] > 0.0:
                    u1[i] = 1
                elif int(s1_10[i]) == -1 and v20[i] < 0.0:
                    u1[i] = -1
            if int(s2_20[i]) != 0:
                u2[i] = int(s2_20[i])
            if np.isfinite(d10[i]) and np.isfinite(d10[i - 1]) and np.isfinite(v5[i]):
                if d10[i] >= 0.75 and d10[i - 1] < 0.75 and v5[i] > 0.0:
                    u3[i] = 1
                elif d10[i] <= -0.75 and d10[i - 1] > -0.75 and v5[i] < 0.0:
                    u3[i] = -1

        seg_cache.append(
            {
                "symbol": str(sym),
                "segment_id": str(sid),
                "n": n_seg,
                "bar_idxs": b_idxs,
                "close_ts": c_ts,
                "years": yrs,
                "highs": highs,
                "lows": lows,
                "closes": closes,
                "atrs": atrs,
                "gaps": gaps,
                "valids": valids,
                "c1_px": c1_px,
                "c2_px": c2_px,
                "triggers": {"U1_VEL10_TURN": u1, "U2_S2_MA20": u2, "U3_MOM_IMPULSE": u3},
                "dist": {p: dist_all[p][pos] for p in (5, 10, 20, 35)},
                "b_sign": {5: causal_arrays["l03_b_sign"][5][pos], 10: causal_arrays["l03_b_sign"][10][pos]},
                "s1": {5: causal_arrays["s1"][5][pos]},
            }
        )

    trials: List[Dict[str, Any]] = []
    trigger_totals: Dict[str, int] = {"U1_VEL10_TURN": 0, "U2_S2_MA20": 0, "U3_MOM_IMPULSE": 0}
    for seg in seg_cache:
        for tname, tarr in seg["triggers"].items():
            # Count OOS 2018+2019 causal triggers
            oos_m = (seg["years"] >= 2018) & (tarr != 0)
            trigger_totals[tname] += int(np.sum(oos_m))

    for offset, spec in enumerate(F07_TRIAL_SPECS_30):
        tid = f"T{start_trial_index + offset:03d}"
        tname = str(spec["trigger"])
        drule = str(spec["delay"])
        w_wait = int(spec["w_wait"])
        k_sl = float(spec["k_sl"])
        mk = float(spec["mk"])
        t_max = int(spec["t_max"])

        imm_gross: List[float] = []
        imm_1t: List[float] = []
        imm_2t: List[float] = []
        imm_win: List[int] = []
        imm_mae: List[float] = []
        imm_mfe: List[float] = []
        imm_tstop = 0
        imm_dual = 0

        del_gross: List[float] = []
        del_1t: List[float] = []
        del_2t: List[float] = []
        del_win: List[int] = []
        del_mae: List[float] = []
        del_mfe: List[float] = []
        del_tstop = 0
        del_dual = 0

        # Paired per-signal vectors (missed delayed signals get 0.0 R in opportunity-adjusted vector)
        sig_imm_2t: List[float] = []
        sig_del_2t_opp: List[float] = []
        filled_diffs_2t: List[float] = []
        sig_years: List[int] = []
        sig_syms: List[str] = []

        n_signals_total = 0
        n_censored = 0
        n_filled = 0
        n_missed = 0

        for seg in seg_cache:
            sym = seg["symbol"]
            tarr = seg["triggers"][tname]
            nz = np.nonzero(tarr != 0)[0]
            for idx_i in nz.tolist():
                yr = int(seg["years"][idx_i])
                if yr not in (2018, 2019):
                    continue
                cts_i = int(seg["close_ts"][idx_i])
                # Strict split boundary ceiling to prevent 2018->2019 overlap or >= PRE20_CUTOFF_TS
                max_ts = Y2019_START_TS if yr == 2018 else PRE20_CUTOFF_TS
                if yr == 2018 and cts_i < Y2018_START_TS:
                    continue
                if yr == 2019 and cts_i < Y2019_START_TS:
                    continue

                n_signals_total += 1
                direction = int(tarr[idx_i])
                res_imm = evaluate_first_passage_barrier(
                    seg_bar_idxs=seg["bar_idxs"],
                    seg_close_ts=seg["close_ts"],
                    seg_highs=seg["highs"],
                    seg_lows=seg["lows"],
                    seg_closes=seg["closes"],
                    seg_atrs=seg["atrs"],
                    seg_gaps=seg["gaps"],
                    seg_valids=seg["valids"],
                    entry_pos=idx_i,
                    direction=direction,
                    k_sl=k_sl,
                    mk_ratio=mk,
                    t_max=t_max,
                    cost_1t_price=seg["c1_px"],
                    cost_2t_price=seg["c2_px"],
                    max_ts_exclusive=max_ts,
                )
                if res_imm["status"] in ("RIGHT_CENSORED", "UNKNOWN_MISSING_ATR"):
                    n_censored += 1
                    continue

                del_pos = _find_delayed_entry_pos(
                    delay_rule=drule,
                    t0_pos=idx_i,
                    direction=direction,
                    w_wait=w_wait,
                    seg_len=seg["n"],
                    seg_bar_idxs=seg["bar_idxs"],
                    seg_gaps=seg["gaps"],
                    seg_valids=seg["valids"],
                    seg_dist=seg["dist"],
                    seg_b_sign=seg["b_sign"],
                    seg_s1=seg["s1"],
                )
                if del_pos is None:
                    # Missed delayed entry
                    n_missed += 1
                    imm_gross.append(res_imm["r_gross"])
                    imm_1t.append(res_imm["r_1t"])
                    imm_2t.append(res_imm["r_2t"])
                    imm_win.append(res_imm["win"])
                    imm_mae.append(res_imm["mae_r"])
                    imm_mfe.append(res_imm["mfe_r"])
                    if res_imm["status"] == "TIME_STOP":
                        imm_tstop += 1
                    if res_imm["dual_touch"]:
                        imm_dual += 1
                    sig_imm_2t.append(res_imm["r_2t"])
                    sig_del_2t_opp.append(0.0)
                    sig_years.append(yr)
                    sig_syms.append(sym)
                    continue

                res_del = evaluate_first_passage_barrier(
                    seg_bar_idxs=seg["bar_idxs"],
                    seg_close_ts=seg["close_ts"],
                    seg_highs=seg["highs"],
                    seg_lows=seg["lows"],
                    seg_closes=seg["closes"],
                    seg_atrs=seg["atrs"],
                    seg_gaps=seg["gaps"],
                    seg_valids=seg["valids"],
                    entry_pos=del_pos,
                    direction=direction,
                    k_sl=k_sl,
                    mk_ratio=mk,
                    t_max=t_max,
                    cost_1t_price=seg["c1_px"],
                    cost_2t_price=seg["c2_px"],
                    max_ts_exclusive=max_ts,
                )
                if res_del["status"] in ("RIGHT_CENSORED", "UNKNOWN_MISSING_ATR"):
                    n_censored += 1
                    continue

                n_filled += 1
                imm_gross.append(res_imm["r_gross"])
                imm_1t.append(res_imm["r_1t"])
                imm_2t.append(res_imm["r_2t"])
                imm_win.append(res_imm["win"])
                imm_mae.append(res_imm["mae_r"])
                imm_mfe.append(res_imm["mfe_r"])
                if res_imm["status"] == "TIME_STOP":
                    imm_tstop += 1
                if res_imm["dual_touch"]:
                    imm_dual += 1

                del_gross.append(res_del["r_gross"])
                del_1t.append(res_del["r_1t"])
                del_2t.append(res_del["r_2t"])
                del_win.append(res_del["win"])
                del_mae.append(res_del["mae_r"])
                del_mfe.append(res_del["mfe_r"])
                if res_del["status"] == "TIME_STOP":
                    del_tstop += 1
                if res_del["dual_touch"]:
                    del_dual += 1

                sig_imm_2t.append(res_imm["r_2t"])
                sig_del_2t_opp.append(res_del["r_2t"])
                filled_diffs_2t.append(res_del["r_2t"] - res_imm["r_2t"])
                sig_years.append(yr)
                sig_syms.append(sym)

        n_eval = n_filled + n_missed
        miss_rate = (float(n_missed) / float(n_eval)) if n_eval > 0 else 1.0
        censor_rate = (float(n_censored) / float(n_signals_total)) if n_signals_total > 0 else 0.0

        def _mean(xs: Sequence[float]) -> float:
            return float(np.mean(xs)) if len(xs) > 0 else 0.0

        er_g_imm = _mean(imm_gross)
        er_1t_imm = _mean(imm_1t)
        er_2t_imm = _mean(imm_2t)
        wr_imm = _mean(imm_win)
        er_g_del = _mean(del_gross)
        er_1t_del = _mean(del_1t)
        er_2t_del = _mean(del_2t)
        wr_del = _mean(del_win)
        er_2t_del_opp = (1.0 - miss_rate) * er_2t_del
        delta_filled_2t = er_2t_del - er_2t_imm
        delta_opp_2t = er_2t_del_opp - er_2t_imm

        # Per-year & per-mature-symbol paired delta (opportunity-adjusted per signal)
        arr_imm = np.array(sig_imm_2t, dtype=np.float64)
        arr_del_opp = np.array(sig_del_2t_opp, dtype=np.float64)
        arr_diff_opp = arr_del_opp - arr_imm
        arr_yr = np.array(sig_years, dtype=np.int32)
        arr_sym = np.array(sig_syms, dtype=object)

        d2018 = float(np.mean(arr_diff_opp[arr_yr == 2018])) if np.any(arr_yr == 2018) else 0.0
        d2019 = float(np.mean(arr_diff_opp[arr_yr == 2019])) if np.any(arr_yr == 2019) else 0.0
        sym_deltas: Dict[str, float] = {}
        same_sign_syms = 0
        ref_sign = 1 if delta_opp_2t > 0.0 else (-1 if delta_opp_2t < 0.0 else 0)
        for s in D10_MATURE_8:
            ms = arr_sym == s
            sd_v = float(np.mean(arr_diff_opp[ms])) if np.any(ms) else 0.0
            sym_deltas[s] = round(sd_v, 6)
            if ref_sign != 0 and ((ref_sign > 0 and sd_v > 0.0) or (ref_sign < 0 and sd_v < 0.0)):
                same_sign_syms += 1

        pval = _paired_two_sided_pvalue(arr_diff_opp, block_stride=4)

        trials.append(
            {
                "trial_id": tid,
                "family": "F07",
                "spec_id": spec["spec_id"],
                "trigger_universe": tname,
                "delay_rule": drule,
                "w_wait": w_wait,
                "k_sl": k_sl,
                "mk_ratio": mk,
                "t_max": t_max,
                "causal_trigger_only": True,
                "posthoc_wave_filtered": False,
                "dual_touch_rule": F07_CONSERVATIVE_DUAL_TOUCH_RULE,
                "n_signals_total": n_signals_total,
                "n_eval": n_eval,
                "n_filled": n_filled,
                "n_missed": n_missed,
                "n_censored": n_censored,
                "miss_rate": round(miss_rate, 6),
                "censoring_rate": round(censor_rate, 6),
                "time_stop_rate_imm": round(imm_tstop / float(max(1, n_eval)), 6),
                "time_stop_rate_del": round(del_tstop / float(max(1, n_filled)), 6),
                "dual_touch_count_imm": imm_dual,
                "dual_touch_count_del": del_dual,
                "e_r_gross_imm": round(er_g_imm, 6),
                "e_r_1t_imm": round(er_1t_imm, 6),
                "e_r_2t_imm": round(er_2t_imm, 6),
                "e_r_gross_del": round(er_g_del, 6),
                "e_r_1t_del": round(er_1t_del, 6),
                "e_r_2t_del": round(er_2t_del, 6),
                "e_r_2t_del_opp_adj": round(er_2t_del_opp, 6),
                "delta_e_r_2t_filled": round(delta_filled_2t, 6),
                "delta_e_r_2t_opp_adj": round(delta_opp_2t, 6),
                "win_rate_imm": round(wr_imm, 6),
                "win_rate_del": round(wr_del, 6),
                "win_rate_diff": round(wr_del - wr_imm, 6),
                "mean_mae_imm": round(_mean(imm_mae), 6),
                "mean_mae_del": round(_mean(del_mae), 6),
                "mean_mfe_imm": round(_mean(imm_mfe), 6),
                "mean_mfe_del": round(_mean(del_mfe), 6),
                "year_2018_delta": round(d2018, 6),
                "year_2019_delta": round(d2019, 6),
                "years_2018_2019_same_sign": bool((d2018 > 0.0 and d2019 > 0.0) or (d2018 < 0.0 and d2019 < 0.0)),
                "mature_8_same_sign_count": same_sign_syms,
                "mature_8_deltas": sym_deltas,
                "p_value_raw": round(pval, 8),
            }
        )

    # Synthetic dual-touch conservation self-check (LT08 anchor)
    st_res = evaluate_first_passage_barrier(
        seg_bar_idxs=np.array([0, 1, 2], dtype=np.int64),
        seg_close_ts=np.array([1520000000, 1520001800, 1520003600], dtype=np.int64),
        seg_highs=np.array([100.5, 105.0, 101.0], dtype=np.float64),
        seg_lows=np.array([99.5, 95.0, 99.0], dtype=np.float64),
        seg_closes=np.array([100.0, 102.0, 100.5], dtype=np.float64),
        seg_atrs=np.array([1.0, 1.0, 1.0], dtype=np.float64),
        seg_gaps=np.array([False, False, False], dtype=bool),
        seg_valids=np.array([True, True, True], dtype=bool),
        entry_pos=0,
        direction=1,
        k_sl=1.0,
        mk_ratio=2.0,
        t_max=2,
        cost_1t_price=0.01,
        cost_2t_price=0.02,
    )

    return {
        "schema_version": "D13_L_F07_ENTRY_TIMING_V1",
        "trial_count": len(trials),
        "causal_trigger_only": True,
        "posthoc_wave_filtered": False,
        "dual_touch_rule": F07_CONSERVATIVE_DUAL_TOUCH_RULE,
        "dual_touch_synthetic_check": {
            "status": st_res["status"],
            "r_gross": st_res["r_gross"],
            "win": st_res["win"],
            "passed": st_res["status"] == "DUAL_TOUCH_SL_LOSS" and st_res["r_gross"] == -1.0 and st_res["win"] == 0,
        },
        "trigger_oos_signal_totals": trigger_totals,
        "trials": trials,
    }
