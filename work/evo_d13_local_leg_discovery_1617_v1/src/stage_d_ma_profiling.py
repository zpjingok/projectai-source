"""Stage D (§7): Strictly outcome-blind 11-MA equal-weight dynamic temporal profiling.

- Equal weight across all 11 MA periods: {3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600}.
- Exact CORE/EXT integer kinematics: D_n(t) requires streak >= n + 1; B_n(t) strictly requires streak >= n + 2 (L03 lock).
- Exact active push vs historical rolloff decomposition: act1_num + rol1_num == B_n(t) (0 diff) + rank-1 act1 disclosure.
- Full S-sequence trajectory classification (A..G + UNKNOWN) preserving continuous kinematics.
- Full 11x11 directed inter-MA atomic transition lag-bucket census enforcing SAME_BAR_ORDER = UNRESOLVED (dt == 0).
- ZERO contact with future price outcomes Y.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from config import (
    HIST_WINDOWS,
    LAG_BUCKETS,
    MA_PERIODS,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    safe_round,
    write_json,
)
from data_and_budget_audit import ContinuousRun

# R15-B 9-state + UNKNOWN encoding
R15B_NAMES: Tuple[str, ...] = (
    "UNKNOWN",
    "POS_ACCELERATING",
    "POS_DECELERATING",
    "POS_STABLE",
    "NEG_ACCELERATING",
    "NEG_DECELERATING",
    "NEG_STABLE",
    "FLAT_TURNING_POS",
    "FLAT_TURNING_NEG",
    "FLAT",
)
R15B_MAP: Dict[Tuple[int, int], int] = {
    (1, 1): 1,
    (1, -1): 2,
    (1, 0): 3,
    (-1, -1): 4,
    (-1, 1): 5,
    (-1, 0): 6,
    (0, 1): 7,
    (0, -1): 8,
    (0, 0): 9,
}

# R15-A 7-state + UNKNOWN encoding
R15A_NAMES: Tuple[str, ...] = (
    "UNKNOWN",
    "ACTIVE_DOMINANT",
    "CO_DRIVEN",
    "PASSIVE_ROLLOFF_ONLY",
    "COUNTERACTED_ACTIVE_POS",
    "COUNTERACTED_ACTIVE_NEG",
    "NON_RECOVERING",
)

# S-sequence A..G + UNKNOWN encoding (§7.3)
S_SEQ_NAMES: Tuple[str, ...] = (
    "UNKNOWN",
    "S_A_CROSS_ZERO_RECOVER",
    "S_B_NONCROSS_REACCEL",
    "S_C_FLAT_PLATFORM_RESUME",
    "S_D_BRIEF_RECOVER_REFAIL",
    "S_E_MULTI_PROBE_RECOVER",
    "S_F_ROLLOFF_DRIVEN_RECOVER",
    "S_G_OTHER_VALID",
)


def compute_segment_11ma_kinematics_exact(
    seg_c_int: np.ndarray,
    seg_valid_ohlc: np.ndarray,
    seg_gap_break: np.ndarray,
) -> Dict[str, Any]:
    """Compute strictly causal exact-integer D_p, B_p, act1, rol1, R15-B, R15-A across all 11 MAs for s = +1.

    Note on mirror symmetry:
    For s = -1, D_p(-1) = -D_p(+1), B_p(-1) = -B_p(+1), act1(-1) = -act1(+1), rol1(-1) = -rol1(+1).
    Streak resets strictly on invalid OHLC or gap_break; never splices across gaps/contracts.
    """
    m = len(seg_c_int)
    streak = np.zeros(m, dtype=np.int32)
    st = 0
    for i in range(m):
        if (not seg_valid_ohlc[i]) or seg_gap_break[i]:
            st = 0
            if not seg_valid_ohlc[i]:
                continue
            st = 1
        else:
            st += 1
        streak[i] = st

    act1 = np.zeros(m, dtype=np.int64)
    act1_valid = streak >= 2
    if m > 1:
        act1[1:] = seg_c_int[1:] - seg_c_int[:-1]

    d_map: Dict[int, np.ndarray] = {}
    d_ok_map: Dict[int, np.ndarray] = {}
    b_map: Dict[int, np.ndarray] = {}
    b_ok_map: Dict[int, np.ndarray] = {}
    rol1_map: Dict[int, np.ndarray] = {}

    max_id_err = 0
    for p in MA_PERIODS:
        d_ok = streak >= (p + 1)
        b_ok = streak >= (p + 2)  # L03 hard lock!
        d_arr = np.zeros(m, dtype=np.int64)
        b_arr = np.zeros(m, dtype=np.int64)
        r_arr = np.zeros(m, dtype=np.int64)

        idx_d = np.flatnonzero(d_ok)
        if len(idx_d) > 0:
            d_arr[idx_d] = seg_c_int[idx_d] - seg_c_int[idx_d - p]
        idx_b = np.flatnonzero(b_ok)
        if len(idx_b) > 0:
            b_arr[idx_b] = d_arr[idx_b] - d_arr[idx_b - 1]
            r_arr[idx_b] = seg_c_int[idx_b - 1 - p] - seg_c_int[idx_b - p]
            # Exact algebraic identity check: act1 + rol1 == B_p
            err = int(np.max(np.abs((act1[idx_b] + r_arr[idx_b]) - b_arr[idx_b])))
            if err > max_id_err:
                max_id_err = err

        d_map[p] = d_arr
        d_ok_map[p] = d_ok
        b_map[p] = b_arr
        b_ok_map[p] = b_ok
        rol1_map[p] = r_arr

    assert max_id_err == 0, f"act1 + rol1 != B_p integer error: {max_id_err}"
    return {
        "streak": streak,
        "act1": act1,
        "act1_valid": act1_valid,
        "d_map": d_map,
        "d_ok_map": d_ok_map,
        "b_map": b_map,
        "b_ok_map": b_ok_map,
        "rol1_map": rol1_map,
        "max_act_rol_id_err": max_id_err,
    }


def _classify_r15b_vec(d_arr: np.ndarray, b_arr: np.ndarray, b_ok: np.ndarray, s: int) -> np.ndarray:
    m = len(d_arr)
    out = np.zeros(m, dtype=np.int8)
    sd = np.sign(d_arr * s)
    sb = np.sign(b_arr * s)
    # Vectorized lookup via (sd+1)*3 + (sb+1)
    lut = np.array([4, 6, 5, 8, 9, 7, 2, 3, 1], dtype=np.int8)
    codes = lut[(sd + 1) * 3 + (sb + 1)]
    out[b_ok] = codes[b_ok]
    return out


def _classify_r15a_vec(act1: np.ndarray, rol1: np.ndarray, b_ok: np.ndarray, s: int) -> np.ndarray:
    m = len(act1)
    out = np.zeros(m, dtype=np.int8)
    iv = act1 * s
    rv = rol1 * s
    tv = iv + rv
    pos_t = tv > 0
    out[b_ok & pos_t & (iv > 0) & (rv <= 0)] = 1  # ACTIVE_DOMINANT
    out[b_ok & pos_t & (iv > 0) & (rv > 0)] = 2   # CO_DRIVEN
    out[b_ok & pos_t & (iv <= 0) & (rv > 0)] = 3  # PASSIVE_ROLLOFF_ONLY
    neg_t = ~pos_t
    out[b_ok & neg_t & (iv > 0) & (rv < 0)] = 4   # COUNTERACTED_ACTIVE_POS
    out[b_ok & neg_t & (iv < 0) & (rv > 0)] = 5   # COUNTERACTED_ACTIVE_NEG
    out[b_ok & neg_t & (iv <= 0) & (rv <= 0)] = 6 # NON_RECOVERING
    return out


def _classify_s_sequence_vec(
    d_arr: np.ndarray,
    b_arr: np.ndarray,
    r15a: np.ndarray,
    streak: np.ndarray,
    p: int,
    s: int,
    w: int = 20,
) -> np.ndarray:
    """Vectorized strictly causal S-sequence classification (A..G + UNKNOWN) over window W.

    Valid iff streak[t] >= p + 1 + w (so all W bars in [t-w+1..t] have valid D_p and B_p).
    100% mirror-symmetric under s -> -s and d_arr -> -d_arr, b_arr -> -b_arr.
    """
    m = len(d_arr)
    out = np.zeros(m, dtype=np.int8)
    valid = streak >= (p + 1 + w)
    if not np.any(valid):
        return out

    ds = d_arr * s
    bs = b_arr * s

    # Prefix sums of boolean indicators over [t - w + 1 .. t - 1] (length w - 1 prior window)
    def _prior_cnt(flag: np.ndarray) -> np.ndarray:
        cs = np.concatenate([[0], np.cumsum(flag.astype(np.int32))])
        # For index t >= w-1, sum over [t-w+1 .. t-1] is cs[t] - cs[t - w + 1]
        res = np.zeros(m, dtype=np.int32)
        if m >= w:
            res[w - 1 :] = cs[w - 1 : m] - cs[: m - w + 1]
        return res

    pos_prior = _prior_cnt(ds > 0) > 0
    neg_prior = _prior_cnt(ds < 0) > 0
    zero_prior = _prior_cnt(ds == 0) > 0
    nonpos_prior = _prior_cnt(ds <= 0) > 0
    decel_prior = _prior_cnt(bs < 0) > 0
    neg_probe_cnt = _prior_cnt((ds < 0) & (bs > 0))
    # Transition neg->pos strictly inside prior window [t-w+2 .. t-1]
    rec_ev = np.zeros(m, dtype=bool)
    if m > 1:
        rec_ev[1:] = (ds[:-1] <= 0) & (ds[1:] > 0)
    cs_rec = np.concatenate([[0], np.cumsum(rec_ev.astype(np.int32))])
    had_inner_rec = np.zeros(m, dtype=bool)
    if m >= w:
        # strictly inside [t-w+2 .. t-1] -> cs_rec[t] - cs_rec[t - w + 2]
        had_inner_rec[w - 1 :] = (cs_rec[w - 1 : m] - cs_rec[1 : m - w + 2]) > 0

    d_t_pos = ds > 0
    b_t_pos = bs > 0
    d_prev_nonpos = np.zeros(m, dtype=bool)
    if m > 1:
        d_prev_nonpos[1:] = ds[:-1] <= 0

    # Default valid -> S_G_OTHER_VALID (7), then assign specific classes in documented priority
    out[valid] = 7
    # S_D: brief recover then re-fail
    m_d = valid & pos_prior & neg_prior & had_inner_rec & ((~d_t_pos) | (bs < 0))
    out[m_d] = 4
    # S_E: reverse decel -> multi probes (>=2) -> positive recovery
    m_e = valid & d_t_pos & (~pos_prior) & neg_prior & (neg_probe_cnt >= 2)
    out[m_e] = 5
    # S_A: pos -> decel -> cross <=0 -> recover pos
    m_a = valid & d_t_pos & pos_prior & neg_prior & (d_prev_nonpos | b_t_pos)
    out[m_a] = 1
    # S_B: pos -> decel -> NEVER cross <=0 -> re-accelerate!
    m_b = valid & d_t_pos & b_t_pos & (~nonpos_prior) & decel_prior
    out[m_b] = 2
    # S_C: pos -> flat zero platform (no neg cross) -> resume pos accel
    m_c = valid & d_t_pos & b_t_pos & pos_prior & zero_prior & (~neg_prior)
    out[m_c] = 3
    # S_F: rolloff-driven recovery (active <= 0, rolloff > 0)
    m_f = valid & d_t_pos & b_t_pos & (r15a == 3) & (nonpos_prior | decel_prior)
    out[m_f] = 6

    return out


def _consec_true_int(flag: np.ndarray) -> np.ndarray:
    n = len(flag)
    c = flag.astype(np.int32)
    if n == 0 or not np.any(c):
        return np.zeros(n, dtype=np.int32)
    cs = np.cumsum(c)
    last_f = np.where(c == 0, cs, -1)
    base = np.maximum.accumulate(np.where(last_f >= 0, last_f, 0))
    return (cs - base).astype(np.int32)


def _bars_since_event_strict(ev_flag: np.ndarray, valid_reset: np.ndarray) -> np.ndarray:
    """Bars elapsed since most recent True in ev_flag within same continuous valid streak; -1 if never occurred."""
    n = len(ev_flag)
    out = np.full(n, -1, dtype=np.int32)
    last = -1
    for i in range(n):
        if not valid_reset[i]:
            last = -1
            continue
        if ev_flag[i]:
            last = i
        if last >= 0:
            out[i] = i - last
    return out


def _lag_bucket_idx(dt: int) -> int:
    if dt == 0:
        return 0
    if 1 <= dt <= 3:
        return 1
    if 4 <= dt <= 8:
        return 2
    if 9 <= dt <= 20:
        return 3
    if 21 <= dt <= 60:
        return 4
    return -1


def run_stage_d_ma_profiling(
    tf_runs: Dict[str, List[ContinuousRun]],
    card_dir: Path,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Run Stage D (§7): Outcome-blind 11-MA dynamic temporal profiling across all 4 TFs.

    Saves `private_local/ma_temporal_sequences.parquet` and writes 4 descriptive evidence JSONs:
      - ma_role_discovery.json
      - s_sequence_discovery.json
      - temporal_relay.json
      - active_rolloff_analysis.json
    Also returns causal_clock_and_identity_audit dict.
    """
    n_ma = len(MA_PERIODS)
    n_lag_b = len(LAG_BUCKETS)

    # Accumulators (strictly outcome-blind, pooled across both mirrored directions s in {+1, -1})
    role_counts: Dict[str, Dict[int, Dict[str, Any]]] = {
        tf: {
            p: {
                "total_directed_bars": 0,
                "d_ready": 0,
                "b_ready": 0,
                "r15b_counts": np.zeros(len(R15B_NAMES), dtype=np.int64),
                "slope_abs_sum": 0.0,
                "accel_abs_sum": 0.0,
                "consec_pos_sum": 0.0,
                "consec_pos_n": 0,
                "window_ready_counts": {w: 0 for w in HIST_WINDOWS},
                "window_trough_rec_sum": {w: 0.0 for w in HIST_WINDOWS},
            }
            for p in MA_PERIODS
        }
        for tf in TIMEFRAMES
    }

    r15a_counts: Dict[str, Dict[int, np.ndarray]] = {
        tf: {p: np.zeros(len(R15A_NAMES), dtype=np.int64) for p in MA_PERIODS}
        for tf in TIMEFRAMES
    }
    max_act1_rank1_diff: Dict[int, float] = {p: 0.0 for p in MA_PERIODS}
    total_act_rol_id_checks = 0
    max_act_rol_id_err_all = 0

    # S-sequence counts across all 4 TFs x 11 MAs x W in {10, 20, 40, 60}
    s_windows = (10, 20, 40, 60)
    s_seq_counts: Dict[str, Dict[int, Dict[int, np.ndarray]]] = {
        tf: {w: {p: np.zeros(len(S_SEQ_NAMES), dtype=np.int64) for p in MA_PERIODS} for w in s_windows}
        for tf in TIMEFRAMES
    }

    # Inter-MA temporal relay matrices (strictly OBSERVED_TRANSITION only; dt==0 -> LAG_0_SAME_BAR_UNRESOLVED!)
    # Event types tracked: VEL_TURN_POS, REACCEL_START, DECEL_START, NEG_DECEL_START
    ev_types = ("VEL_TURN_POS", "REACCEL_START", "DECEL_START", "NEG_DECEL_START")
    # relay_counts[ev_type][i_lead, j_follow, lag_bucket_idx] for lag >= 1; same_bar_counts[ev_type][i, j] for i < j at dt==0
    relay_counts: Dict[str, np.ndarray] = {et: np.zeros((n_ma, n_ma, n_lag_b), dtype=np.int64) for et in ev_types}
    same_bar_counts: Dict[str, np.ndarray] = {et: np.zeros((n_ma, n_ma), dtype=np.int64) for et in ev_types}
    ev_total_counts: Dict[str, np.ndarray] = {et: np.zeros(n_ma, dtype=np.int64) for et in ev_types}

    # Store compact per-bar table (`s = +1` exact kinematics + both `s = +1/-1` S-seq W=20 & event-age codes)
    # Note: because kinematics are 100% exact mirror-symmetric, s = -1 values equal exact negation of s = +1!
    seq_chunks: List[pd.DataFrame] = []

    l03_boundary_bars_checked = 0
    l03_boundary_violations = 0

    for tf in TIMEFRAMES:
        for run in tf_runs[tf]:
            kin = compute_segment_11ma_kinematics_exact(run.seg_c_int, run.seg_valid_ohlc, run.seg_gap_break)
            max_act_rol_id_err_all = max(max_act_rol_id_err_all, kin["max_act_rol_id_err"])

            r_idx = run.seg_bar_indices
            n = len(r_idx)
            atr = run.atr60_raw
            tk = run.tick_size
            streak_run = kin["streak"][r_idx]
            act1_run = kin["act1"][r_idx]
            act1_v_run = kin["act1_valid"][r_idx]

            # Check L03 boundary (streak == p + 1 => d_ok True, b_ok MUST be False!)
            for p in MA_PERIODS:
                bd = streak_run == (p + 1)
                cnt_bd = int(bd.sum())
                l03_boundary_bars_checked += cnt_bd
                if cnt_bd > 0:
                    if not (np.all(kin["d_ok_map"][p][r_idx][bd]) and np.all(~kin["b_ok_map"][p][r_idx][bd])):
                        l03_boundary_violations += 1

            # Per-bar compact frame for this run
            cols: Dict[str, Any] = {
                "tf": np.full(n, tf, dtype=object),
                "symbol": np.full(n, run.symbol, dtype=object),
                "run_id": np.full(n, run.run_id, dtype=object),
                "bar_idx": np.arange(n, dtype=np.int32),
                "close_ts": run.close_ts,
                "streak": streak_run.astype(np.int32),
            }

            # Precompute per-MA event flags (for both directions s in {+1, -1}) on the segment, then slice to run
            ev_run_flags: Dict[int, Dict[str, List[np.ndarray]]] = {
                1: {et: [] for et in ev_types},
                -1: {et: [] for et in ev_types},
            }

            # Signed close increment in ATR units for rank-1 act1 disclosure
            sci_atr = np.where(act1_v_run, (act1_run.astype(np.float64) * tk) / atr, np.nan)

            for pi, p in enumerate(MA_PERIODS):
                d_seg = kin["d_map"][p]
                d_ok_seg = kin["d_ok_map"][p]
                b_seg = kin["b_map"][p]
                b_ok_seg = kin["b_ok_map"][p]
                rol1_seg = kin["rol1_map"][p]

                d_run = d_seg[r_idx]
                d_ok_run = d_ok_seg[r_idx]
                b_run = b_seg[r_idx]
                b_ok_run = b_ok_seg[r_idx]
                rol1_run = rol1_seg[r_idx]

                total_act_rol_id_checks += int(b_ok_run.sum())

                # Verify rank-1 act1 redundancy: p * (act1 * tk / (p * atr)) == sci_atr
                if np.any(b_ok_run):
                    act1_p_atr = (act1_run[b_ok_run].astype(np.float64) * tk) / (float(p) * atr[b_ok_run])
                    diff_r1 = float(np.max(np.abs(float(p) * act1_p_atr - sci_atr[b_ok_run])))
                    if diff_r1 > max_act1_rank1_diff[p]:
                        max_act1_rank1_diff[p] = diff_r1

                # Store long-signed compact columns (float32 / int8)
                slope_long = np.where(d_ok_run, (d_run.astype(np.float64) * tk) / (float(p) * atr), np.nan).astype(np.float32)
                accel_long = np.where(b_ok_run, (b_run.astype(np.float64) * tk) / (float(p) * atr), np.nan).astype(np.float32)
                rol1_long = np.where(b_ok_run, (rol1_run.astype(np.float64) * tk) / (float(p) * atr), np.nan).astype(np.float32)
                cols[f"ma{p}_slope"] = slope_long
                cols[f"ma{p}_accel"] = accel_long
                cols[f"ma{p}_rol1"] = rol1_long

                # Window trough recovery across 6 history windows (on segment so pre-main warmup is respected!)
                d_seg_f = np.where(d_ok_seg, d_seg.astype(np.float64), np.nan)
                d_ser = pd.Series(d_seg_f)
                win_mins: Dict[int, np.ndarray] = {}
                win_maxs: Dict[int, np.ndarray] = {}
                for w in HIST_WINDOWS:
                    win_mins[w] = d_ser.rolling(w, min_periods=w).min().to_numpy(dtype=np.float64)[r_idx]
                    win_maxs[w] = d_ser.rolling(w, min_periods=w).max().to_numpy(dtype=np.float64)[r_idx]

                for s in (1, -1):
                    r15b_seg = _classify_r15b_vec(d_seg, b_seg, b_ok_seg, s)
                    r15a_seg = _classify_r15a_vec(kin["act1"], rol1_seg, b_ok_seg, s)
                    r15b_run = r15b_seg[r_idx]
                    r15a_run = r15a_seg[r_idx]

                    rc = role_counts[tf][p]
                    rc["total_directed_bars"] += n
                    rc["d_ready"] += int(d_ok_run.sum())
                    rc["b_ready"] += int(b_ok_run.sum())
                    rc["r15b_counts"] += np.bincount(r15b_run, minlength=len(R15B_NAMES))
                    r15a_counts[tf][p] += np.bincount(r15a_run, minlength=len(R15A_NAMES))

                    if np.any(d_ok_run):
                        rc["slope_abs_sum"] += float(np.sum(np.abs(slope_long[d_ok_run])))
                    if np.any(b_ok_run):
                        rc["accel_abs_sum"] += float(np.sum(np.abs(accel_long[b_ok_run])))

                    pos_run = d_ok_run & ((d_run * s) > 0)
                    cp = _consec_true_int(pos_run)
                    if np.any(pos_run):
                        rc["consec_pos_sum"] += float(np.sum(cp[pos_run]))
                        rc["consec_pos_n"] += int(pos_run.sum())

                    for w in HIST_WINDOWS:
                        w_ok = streak_run >= (p + w)
                        cnt_w = int(w_ok.sum())
                        rc["window_ready_counts"][w] += cnt_w
                        if cnt_w > 0:
                            if s == 1:
                                rec_ticks = d_run[w_ok].astype(np.float64) - win_mins[w][w_ok]
                            else:
                                rec_ticks = win_maxs[w][w_ok] - d_run[w_ok].astype(np.float64)
                            rec_atr = (rec_ticks * tk) / (float(p) * atr[w_ok])
                            rc["window_trough_rec_sum"][w] += float(np.sum(rec_atr))

                    # S-sequences for W in {10, 20, 40, 60}
                    for sw in s_windows:
                        s_seq_seg = _classify_s_sequence_vec(d_seg, b_seg, r15a_seg, kin["streak"], p, s, w=sw)
                        s_seq_run = s_seq_seg[r_idx]
                        s_seq_counts[tf][sw][p] += np.bincount(s_seq_run, minlength=len(S_SEQ_NAMES))
                        if sw == 20:
                            if s == 1:
                                cols[f"ma{p}_s20_long"] = s_seq_run
                            else:
                                cols[f"ma{p}_s20_short"] = s_seq_run

                    if s == 1:
                        cols[f"ma{p}_r15b_long"] = r15b_run
                        cols[f"ma{p}_r15a_long"] = r15a_run

                    # Atomic OBSERVED_TRANSITION flags (strictly requiring valid previous bar too!)
                    m_seg = len(d_seg)
                    ds = d_seg * s
                    bs = b_seg * s
                    vtp = np.zeros(m_seg, dtype=bool)
                    rea = np.zeros(m_seg, dtype=bool)
                    dec = np.zeros(m_seg, dtype=bool)
                    ndec = np.zeros(m_seg, dtype=bool)
                    if m_seg > 1:
                        both_d = d_ok_seg[1:] & d_ok_seg[:-1]
                        both_b = b_ok_seg[1:] & b_ok_seg[:-1]
                        vtp[1:] = both_d & (ds[:-1] <= 0) & (ds[1:] > 0)
                        rea[1:] = both_b & (ds[:-1] > 0) & (ds[1:] > 0) & (bs[:-1] <= 0) & (bs[1:] > 0)
                        dec[1:] = both_b & (ds[:-1] > 0) & (ds[1:] > 0) & (bs[:-1] >= 0) & (bs[1:] < 0)
                        ndec[1:] = both_b & (ds[:-1] < 0) & (ds[1:] < 0) & (bs[:-1] <= 0) & (bs[1:] > 0)

                    ev_run_flags[s]["VEL_TURN_POS"].append(vtp[r_idx])
                    ev_run_flags[s]["REACCEL_START"].append(rea[r_idx])
                    ev_run_flags[s]["DECEL_START"].append(dec[r_idx])
                    ev_run_flags[s]["NEG_DECEL_START"].append(ndec[r_idx])

                    if s == 1:
                        cols[f"ma{p}_age_vtp_long"] = _bars_since_event_strict(vtp, d_ok_seg)[r_idx].astype(np.int16)
                    else:
                        cols[f"ma{p}_age_vtp_short"] = _bars_since_event_strict(vtp, d_ok_seg)[r_idx].astype(np.int16)

            # Accumulate 11x11 inter-MA exact bar-index relays for both directions (strictly SAME_BAR_ORDER=UNRESOLVED!)
            for s in (1, -1):
                for et in ev_types:
                    flags_list = ev_run_flags[s][et]
                    # For each MA, get sorted event bar indices
                    ev_idxs = [np.flatnonzero(f) for f in flags_list]
                    for j in range(n_ma):
                        ev_total_counts[et][j] += int(len(ev_idxs[j]))
                    # Same-bar co-occurrence (i < j, dt == 0 -> LAG_0_SAME_BAR_UNRESOLVED)
                    for i in range(n_ma):
                        fi = flags_list[i]
                        if not np.any(fi):
                            continue
                        for j in range(i + 1, n_ma):
                            sb = int(np.sum(fi & flags_list[j]))
                            same_bar_counts[et][i, j] += sb
                            relay_counts[et][i, j, 0] += sb
                            relay_counts[et][j, i, 0] += sb
                    # Strict directed lag >= 1: for each follower event at t_j, find latest leader event t_i < t_j
                    for i in range(n_ma):
                        idx_i = ev_idxs[i]
                        if len(idx_i) == 0:
                            continue
                        for j in range(n_ma):
                            if i == j:
                                continue
                            idx_j = ev_idxs[j]
                            if len(idx_j) == 0:
                                continue
                            # searchsorted(..., side='left') - 1 gives strictly < t_j (lag >= 1!)
                            pos = np.searchsorted(idx_i, idx_j, side="left") - 1
                            ok = pos >= 0
                            if not np.any(ok):
                                continue
                            dts = idx_j[ok] - idx_i[pos[ok]]
                            # Count into frozen buckets [1..3], [4..8], [9..20], [21..60]
                            relay_counts[et][i, j, 1] += int(np.sum((dts >= 1) & (dts <= 3)))
                            relay_counts[et][i, j, 2] += int(np.sum((dts >= 4) & (dts <= 8)))
                            relay_counts[et][i, j, 3] += int(np.sum((dts >= 9) & (dts <= 20)))
                            relay_counts[et][i, j, 4] += int(np.sum((dts >= 21) & (dts <= 60)))

            seq_chunks.append(pd.DataFrame(cols))

    assert l03_boundary_violations == 0, f"L03 streak==p+1 boundary violations: {l03_boundary_violations}"

    # Save compact private_local/ma_temporal_sequences.parquet
    priv = card_dir / "private_local"
    priv.mkdir(parents=True, exist_ok=True)
    pd.concat(seq_chunks, ignore_index=True).to_parquet(priv / "ma_temporal_sequences.parquet", index=False)

    # --- Build evidence/ma_role_discovery.json (strictly outcome-blind census) ---
    ma_role_by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        tf_d = {}
        for p in MA_PERIODS:
            rc = role_counts[tf][p]
            tot = max(rc["total_directed_bars"], 1)
            dr = max(rc["d_ready"], 1)
            br = max(rc["b_ready"], 1)
            r15b_dist = {R15B_NAMES[k]: int(rc["r15b_counts"][k]) for k in range(len(R15B_NAMES))}
            r15b_share = {R15B_NAMES[k]: round(float(rc["r15b_counts"][k]) / float(tot), 6) for k in range(len(R15B_NAMES))}
            tf_d[f"MA{p}"] = {
                "total_directed_bars": rc["total_directed_bars"],
                "d_ready_rate": round(rc["d_ready"] / float(tot), 6),
                "b_ready_rate": round(rc["b_ready"] / float(tot), 6),
                "mean_abs_slope_atr": round(rc["slope_abs_sum"] / float(dr), 6),
                "mean_abs_accel_atr": round(rc["accel_abs_sum"] / float(br), 6),
                "mean_consec_pos_bars": round(rc["consec_pos_sum"] / float(max(rc["consec_pos_n"], 1)), 2),
                "r15b_counts": r15b_dist,
                "r15b_shares": r15b_share,
                "window_ready_rates": {f"w{w}": round(rc["window_ready_counts"][w] / float(tot), 6) for w in HIST_WINDOWS},
                "window_mean_trough_recovery_atr": {
                    f"w{w}": round(rc["window_trough_rec_sum"][w] / float(max(rc["window_ready_counts"][w], 1)), 6)
                    if rc["window_ready_counts"][w] > 0 else None
                    for w in HIST_WINDOWS
                },
            }
        ma_role_by_tf[tf] = tf_d

    ma_role_json = {
        "schema_version": "D13_LOCAL_LEG_MA_ROLE_DISCOVERY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "outcome_blind_status": True,
        "equal_weight_11_ma_periods": list(MA_PERIODS),
        "history_windows": list(HIST_WINDOWS),
        "window_anchor_disclosure": "FIXED_CAUSAL_WINDOW [t - W + 1, t] within same continuous contract segment",
        "l03_boundary_audit": {
            "bars_with_streak_eq_p_plus_1_checked": l03_boundary_bars_checked,
            "violations": l03_boundary_violations,
        },
        "by_tf": ma_role_by_tf,
    }

    # --- Build evidence/s_sequence_discovery.json (strictly outcome-blind census) ---
    s_seq_summary: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        s_seq_summary[tf] = {}
        for sw in s_windows:
            sw_d = {}
            for p in MA_PERIODS:
                cnts = s_seq_counts[tf][sw][p]
                tot = int(np.sum(cnts))
                valid_tot = tot - int(cnts[0])
                sw_d[f"MA{p}"] = {
                    "total_directed_bars": tot,
                    "valid_window_bars": valid_tot,
                    "counts": {S_SEQ_NAMES[k]: int(cnts[k]) for k in range(len(S_SEQ_NAMES))},
                    "shares_of_valid": {
                        S_SEQ_NAMES[k]: round(float(cnts[k]) / float(max(valid_tot, 1)), 6)
                        for k in range(1, len(S_SEQ_NAMES))
                    },
                }
            s_seq_summary[tf][f"w{sw}"] = sw_d

    s_seq_json = {
        "schema_version": "D13_LOCAL_LEG_S_SEQUENCE_DISCOVERY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "outcome_blind_status": True,
        "non_exhaustive_disclosure": "S_A..S_F are descriptive reference classes; S_G_OTHER_VALID preserves all other valid trajectories.",
        "by_tf_and_window": s_seq_summary,
    }

    # --- Build evidence/temporal_relay.json (11x11 directed relays + SAME_BAR_ORDER=UNRESOLVED) ---
    relay_summary: Dict[str, Any] = {}
    for et in ev_types:
        # Compare small->larger vs larger->small vs same-bar across all pairs
        small_leads = 0
        large_leads = 0
        same_bar_tot = 0
        top_directed_pairs: List[Dict[str, Any]] = []
        for i in range(n_ma):
            for j in range(n_ma):
                if i == j:
                    continue
                if i < j:
                    same_bar_tot += int(same_bar_counts[et][i, j])
                lag1_60 = int(np.sum(relay_counts[et][i, j, 1:]))
                lag1_8 = int(relay_counts[et][i, j, 1] + relay_counts[et][i, j, 2])
                if MA_PERIODS[i] < MA_PERIODS[j]:
                    small_leads += lag1_60
                else:
                    large_leads += lag1_60
                top_directed_pairs.append({
                    "lead_ma": f"MA{MA_PERIODS[i]}",
                    "follow_ma": f"MA{MA_PERIODS[j]}",
                    "direction_class": "FAST_TO_SLOW" if MA_PERIODS[i] < MA_PERIODS[j] else "SLOW_TO_FAST",
                    "lag_0_same_bar_unresolved": int(relay_counts[et][i, j, 0]),
                    "lag_1_3": int(relay_counts[et][i, j, 1]),
                    "lag_4_8": int(relay_counts[et][i, j, 2]),
                    "lag_9_20": int(relay_counts[et][i, j, 3]),
                    "lag_21_60": int(relay_counts[et][i, j, 4]),
                    "total_directed_lag_1_60": lag1_60,
                    "short_relay_lag_1_8": lag1_8,
                })
        top_directed_pairs.sort(key=lambda x: (-x["short_relay_lag_1_8"], x["lead_ma"], x["follow_ma"]))
        relay_summary[et] = {
            "per_ma_observed_transition_counts": {f"MA{MA_PERIODS[k]}": int(ev_total_counts[et][k]) for k in range(n_ma)},
            "aggregate_fast_leads_slow_lag_1_60": small_leads,
            "aggregate_slow_leads_fast_lag_1_60": large_leads,
            "aggregate_same_bar_unresolved_pairs": same_bar_tot,
            "slow_leads_fast_share_of_directed": round(large_leads / float(max(small_leads + large_leads, 1)), 6),
            "top_25_short_relays_lag_1_8": top_directed_pairs[:25],
            "all_110_directed_pairs_lag_1_60_nonzero": int(sum(1 for x in top_directed_pairs if x["total_directed_lag_1_60"] > 0)),
        }

    temporal_relay_json = {
        "schema_version": "D13_LOCAL_LEG_TEMPORAL_RELAY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "outcome_blind_status": True,
        "same_bar_order_rule": "UNRESOLVED (dt == 0 strictly excluded from directed lag >= 1 counts)",
        "transition_origin_filter": "OBSERVED_TRANSITION_ONLY",
        "lag_buckets": [{"name": b[0], "min_lag": b[1], "max_lag": b[2]} for b in LAG_BUCKETS],
        "by_event_type": relay_summary,
    }

    # --- Build evidence/active_rolloff_analysis.json (outcome-blind R15-A + algebraic identities) ---
    ar_by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        ar_by_tf[tf] = {}
        for p in MA_PERIODS:
            cnts = r15a_counts[tf][p]
            tot = int(np.sum(cnts))
            v_tot = tot - int(cnts[0])
            pos_rec = int(cnts[1] + cnts[2] + cnts[3])
            ar_by_tf[tf][f"MA{p}"] = {
                "valid_b_bars": v_tot,
                "counts": {R15A_NAMES[k]: int(cnts[k]) for k in range(len(R15A_NAMES))},
                "shares_of_valid": {
                    R15A_NAMES[k]: round(float(cnts[k]) / float(max(v_tot, 1)), 6)
                    for k in range(1, len(R15A_NAMES))
                },
                "passive_rolloff_share_of_pos_accel": round(float(cnts[3]) / float(max(pos_rec, 1)), 6),
                "active_dominant_share_of_pos_accel": round(float(cnts[1]) / float(max(pos_rec, 1)), 6),
                "co_driven_share_of_pos_accel": round(float(cnts[2]) / float(max(pos_rec, 1)), 6),
            }

    active_rolloff_json = {
        "schema_version": "D13_LOCAL_LEG_ACTIVE_ROLLOFF_ANALYSIS_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "outcome_blind_status": True,
        "exact_integer_identity_audit": {
            "identity": "act1_num(t) + rol1_num(t) == B_p(t)",
            "total_bar_ma_checks": total_act_rol_id_checks,
            "max_integer_abs_error": max_act_rol_id_err_all,
        },
        "act1_rank1_redundancy_disclosure": {
            "identity": "p * act1_p_atr == signed_close_increment / ATR60_raw",
            "max_abs_diff_by_ma": {f"MA{p}": max_act1_rank1_diff[p] for p in MA_PERIODS},
            "true_linear_dof_across_11_act1_cols": 1,
        },
        "by_tf": ar_by_tf,
    }

    ev = card_dir / "evidence"
    write_json(ev / "ma_role_discovery.json", ma_role_json)
    write_json(ev / "s_sequence_discovery.json", s_seq_json)
    write_json(ev / "temporal_relay.json", temporal_relay_json)
    write_json(ev / "active_rolloff_analysis.json", active_rolloff_json)

    stage_d_audit = {
        "l03_boundary_bars_checked": l03_boundary_bars_checked,
        "l03_boundary_violations": l03_boundary_violations,
        "act_rol_identity_checks": total_act_rol_id_checks,
        "act_rol_identity_max_err": max_act_rol_id_err_all,
        "act1_rank1_max_err": max(max_act1_rank1_diff.values()),
    }
    return ma_role_json, s_seq_json, temporal_relay_json, active_rolloff_json, stage_d_audit
