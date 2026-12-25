"""Stage A real-time causal state snapshot (<= t ONLY) + L03 B_n(t) + R28 + Prefix Invariance (L06/L07/Y07/Y12).

Consumes strictly V0..V5 foundation primitives + exact causal integer closes from observed_bars.parquet.
Zero future information, zero post-hoc wave annotations, zero V8 clock columns in model features.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .binding import (
    CAUSAL_SNAPSHOT_META_9,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRICE_SCALE,
    R28_NON_ADJACENT_PAIRS,
)


def compute_segment_causal_kinematics_from_ohlc(
    *,
    open_int: np.ndarray,
    high_int: np.ndarray,
    low_int: np.ndarray,
    close_int: np.ndarray,
    gap_break: np.ndarray,
    valid_ohlc: np.ndarray,
) -> Dict[str, Any]:
    """Pure <= t causal computation of ATR60, 11-line MA, D_n(t), L03 B_n(t) (streak >= n+2), S1/S2/S5/S6, R28, P2a bag."""
    n = len(close_int)
    streak = np.zeros(n, dtype=np.int32)
    tr_int = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        if (not bool(valid_ohlc[i])) or bool(gap_break[i]):
            streak[i] = 0
            continue
        if i == 0 or streak[i - 1] == 0:
            streak[i] = 1
            tr_int[i] = float(high_int[i] - low_int[i])
        else:
            streak[i] = streak[i - 1] + 1
            pc = int(close_int[i - 1])
            tr_int[i] = float(max(int(high_int[i]) - int(low_int[i]), abs(int(high_int[i]) - pc), abs(int(low_int[i]) - pc)))

    # ATR60_raw (strictly causal 60-bar arithmetic mean of TR when streak >= 60, matching CORE)
    atr60 = np.full(n, np.nan, dtype=np.float64)
    c_float = close_int.astype(np.float64) / float(PRICE_SCALE)
    csum_tr = np.zeros(n + 1, dtype=np.float64)
    tr_clean = np.where(np.isfinite(tr_int), tr_int, 0.0)
    csum_tr[1:] = np.cumsum(tr_clean)
    for i in range(n):
        if streak[i] >= 60:
            atr60[i] = (csum_tr[i + 1] - csum_tr[i + 1 - 60]) / (60.0 * float(PRICE_SCALE))

    csum_c = np.zeros(n + 1, dtype=np.int64)
    csum_c[1:] = np.cumsum(close_int.astype(np.int64))

    ma_vals: Dict[int, np.ndarray] = {}
    d_int: Dict[int, np.ndarray] = {}
    d_valid: Dict[int, np.ndarray] = {}
    b_int: Dict[int, np.ndarray] = {}
    b_valid: Dict[int, np.ndarray] = {}
    b_sign: Dict[int, np.ndarray] = {}
    b_norm: Dict[int, np.ndarray] = {}
    s1_flag: Dict[int, np.ndarray] = {}
    s2_flag: Dict[int, np.ndarray] = {}
    s5_flag: Dict[int, np.ndarray] = {}
    s6_flag: Dict[int, np.ndarray] = {}

    l03_boundary_checked = 0
    l03_boundary_violations = 0

    for p in MA_PERIODS_11:
        ma = np.full(n, np.nan, dtype=np.float64)
        dv = np.zeros(n, dtype=bool)
        di = np.zeros(n, dtype=np.int64)
        bv = np.zeros(n, dtype=bool)
        bi = np.zeros(n, dtype=np.int64)
        bs = np.zeros(n, dtype=np.int8)
        bn = np.full(n, np.nan, dtype=np.float64)
        s1 = np.zeros(n, dtype=np.int8)
        s2 = np.zeros(n, dtype=np.int8)
        s5 = np.zeros(n, dtype=np.int8)
        s6 = np.zeros(n, dtype=np.int8)

        idx_ma = np.nonzero(streak >= p)[0]
        if len(idx_ma) > 0:
            ma[idx_ma] = (csum_c[idx_ma + 1] - csum_c[idx_ma + 1 - p]).astype(np.float64) / (float(p) * float(PRICE_SCALE))

        idx_d = np.nonzero(streak >= p + 1)[0]
        if len(idx_d) > 0:
            dv[idx_d] = True
            di[idx_d] = close_int[idx_d] - close_int[idx_d - p]

        # Strict L03 lower bound: streak >= p + 2!
        # At streak == p + 1: dv is True and bv MUST remain False (UNKNOWN_INSUFFICIENT_WARMUP).
        idx_eq = np.nonzero(streak == p + 1)[0]
        l03_boundary_checked += int(len(idx_eq))
        idx_b = np.nonzero(streak >= p + 2)[0]
        if len(idx_b) > 0:
            bv[idx_b] = True
            bi[idx_b] = di[idx_b] - di[idx_b - 1]
            bs[idx_b] = np.sign(bi[idx_b]).astype(np.int8)
            a_b = atr60[idx_b]
            ok_a = np.isfinite(a_b) & (a_b > 0.0)
            bn[idx_b[ok_a]] = (bi[idx_b[ok_a]].astype(np.float64) / (float(p) * float(PRICE_SCALE))) / a_b[ok_a]

        if len(idx_eq) > 0 and bool(np.any(bv[idx_eq])):
            l03_boundary_violations += int(np.sum(bv[idx_eq]))

        # S1 (zero-cross recovery), S2 (never-cross-zero decel->reaccel), S5 (sustained accel), S6 (decel onset)
        # Signed (+1 long, -1 short mirror) so every single mechanism is 100% long-short mirror symmetric!
        for i in range(n):
            if streak[i] >= p + 2:
                # S1: D crossed from <=0 to >0 (+1) or from >=0 to <0 (-1)
                if di[i] > 0 and di[i - 1] <= 0:
                    s1[i] = 1
                elif di[i] < 0 and di[i - 1] >= 0:
                    s1[i] = -1
            if streak[i] >= p + 3:
                # S2: Velocity NEVER crossed zero over [t-2, t-1, t], decelerated at t-1, re-accelerated at t
                if di[i] > 0 and di[i - 1] > 0 and di[i - 2] > 0 and bi[i - 1] < 0 and bi[i] > 0:
                    s2[i] = 1
                elif di[i] < 0 and di[i - 1] < 0 and di[i - 2] < 0 and bi[i - 1] > 0 and bi[i] < 0:
                    s2[i] = -1
                # S5: Sustained directional acceleration >= 2 bars
                if di[i] > 0 and bi[i] > 0 and bi[i - 1] > 0:
                    s5[i] = 1
                elif di[i] < 0 and bi[i] < 0 and bi[i - 1] < 0:
                    s5[i] = -1
                # S6: Deceleration onset while moving in direction
                if di[i] > 0 and bi[i] < 0 and bi[i - 1] >= 0:
                    s6[i] = 1
                elif di[i] < 0 and bi[i] > 0 and bi[i - 1] <= 0:
                    s6[i] = -1

        ma_vals[p] = ma
        d_int[p] = di
        d_valid[p] = dv
        b_int[p] = bi
        b_valid[p] = bv
        b_sign[p] = bs
        b_norm[p] = bn
        s1_flag[p] = s1
        s2_flag[p] = s2
        s5_flag[p] = s5
        s6_flag[p] = s6

    # On-demand R28 non-adjacent pairs: gap_atr(a,b) and opening_raw_atr(a,b)
    r28_gap: Dict[Tuple[int, int], np.ndarray] = {}
    r28_open_raw: Dict[Tuple[int, int], np.ndarray] = {}
    for a, b in R28_NON_ADJACENT_PAIRS:
        gap = np.full(n, np.nan, dtype=np.float64)
        opn = np.full(n, np.nan, dtype=np.float64)
        ok_g = (streak >= b) & np.isfinite(atr60) & (atr60 > 0.0)
        gap[ok_g] = (ma_vals[a][ok_g] - ma_vals[b][ok_g]) / atr60[ok_g]
        ok_o = (streak >= b + 1) & np.isfinite(atr60) & (atr60 > 0.0)
        idx_o = np.nonzero(ok_o)[0]
        if len(idx_o) > 0:
            d_ab = (ma_vals[a][idx_o] - ma_vals[b][idx_o]) - (ma_vals[a][idx_o - 1] - ma_vals[b][idx_o - 1])
            opn[idx_o] = d_ab / atr60[idx_o]
        r28_gap[(a, b)] = gap
        r28_open_raw[(a, b)] = opn

    # Strictly causal pure-price direction indicators (<= t)
    price_dir_10 = np.zeros(n, dtype=np.int8)
    price_dir_20 = np.zeros(n, dtype=np.int8)
    idx10 = np.nonzero(streak >= 11)[0]
    if len(idx10) > 0:
        price_dir_10[idx10] = np.sign(close_int[idx10] - close_int[idx10 - 10]).astype(np.int8)
    idx20 = np.nonzero(streak >= 21)[0]
    if len(idx20) > 0:
        price_dir_20[idx20] = np.sign(close_int[idx20] - close_int[idx20 - 20]).astype(np.int8)

    # Signed close increment & range/ATR60 (pure <= t)
    close_inc = np.full(n, np.nan, dtype=np.float64)
    range_atr = np.full(n, np.nan, dtype=np.float64)
    ok_ci = (streak >= 2) & np.isfinite(atr60) & (atr60 > 0.0)
    idx_ci = np.nonzero(ok_ci)[0]
    if len(idx_ci) > 0:
        close_inc[idx_ci] = ((close_int[idx_ci] - close_int[idx_ci - 1]).astype(np.float64) / float(PRICE_SCALE)) / atr60[idx_ci]
    ok_ra = (streak >= 1) & np.isfinite(atr60) & (atr60 > 0.0)
    range_atr[ok_ra] = ((high_int[ok_ra] - low_int[ok_ra]).astype(np.float64) / float(PRICE_SCALE)) / atr60[ok_ra]

    # Causal regime code (strictly <= t): +2 ADVANCING_UP, +1 DECEL_UP, -2 ADVANCING_DOWN, -1 DECEL_DOWN, 0 FLAT_OR_CHOP, -9 UNKNOWN
    regime_code = np.full(n, -9, dtype=np.int8)
    for i in range(n):
        if streak[i] < 22 or (not np.isfinite(atr60[i])) or atr60[i] <= 0.0:
            regime_code[i] = -9
        elif d_int[20][i] > 0:
            regime_code[i] = 2 if b_int[20][i] >= 0 else 1
        elif d_int[20][i] < 0:
            regime_code[i] = -2 if b_int[20][i] <= 0 else -1
        else:
            regime_code[i] = 0

    return {
        "streak": streak,
        "atr60": atr60,
        "ma_vals": ma_vals,
        "d_int": d_int,
        "d_valid": d_valid,
        "b_int": b_int,
        "b_valid": b_valid,
        "b_sign": b_sign,
        "b_norm": b_norm,
        "s1_flag": s1_flag,
        "s2_flag": s2_flag,
        "s5_flag": s5_flag,
        "s6_flag": s6_flag,
        "r28_gap": r28_gap,
        "r28_open_raw": r28_open_raw,
        "price_dir_10": price_dir_10,
        "price_dir_20": price_dir_20,
        "close_inc": close_inc,
        "range_atr": range_atr,
        "regime_code": regime_code,
        "l03_boundary_checked": l03_boundary_checked,
        "l03_boundary_violations": l03_boundary_violations,
    }


def compute_p2a_permutation_invariant_bag(
    vectors: np.ndarray,
    window: int = 16,
) -> np.ndarray:
    """Order-invariant multi-bar summary over [t-window+1 .. t]: (mean, std, min, max) per channel.

    By construction, permuting the rows inside [t-window+1 .. t] leaves every output IDENTICAL (0 diff).
    """
    n, d = vectors.shape
    out = np.full((n, d * 4), np.nan, dtype=np.float64)
    if n < window:
        return out
    # Sort-free exact invariant stats via sliding window view
    win = np.lib.stride_tricks.sliding_window_view(vectors, window, axis=0)  # (n-w+1, d, w)
    # Only evaluate where all values in window are finite
    finite_mask = np.all(np.isfinite(win), axis=2)  # (n-w+1, d)
    means = np.where(finite_mask, np.mean(win, axis=2), np.nan)
    stds = np.where(finite_mask, np.std(win, axis=2), np.nan)
    mins = np.where(finite_mask, np.min(win, axis=2), np.nan)
    maxs = np.where(finite_mask, np.max(win, axis=2), np.nan)
    for c in range(d):
        out[window - 1 :, c * 4 + 0] = means[:, c]
        out[window - 1 :, c * 4 + 1] = stds[:, c]
        out[window - 1 :, c * 4 + 2] = mins[:, c]
        out[window - 1 :, c * 4 + 3] = maxs[:, c]
    return out


def build_causal_state_snapshot(
    *,
    obs_df: Any,
    bar_df: Any,
    cont_df: Any,
    events_df: Any,
) -> Dict[str, Any]:
    """Construct Table 3 (causal_state_snapshot.parquet) strictly from <= t V0..V5 & observed_bars."""
    # Map decision bar indices per segment_id to global bar_df row index
    n_dec = len(bar_df)
    seg_to_dec_pos: Dict[str, Dict[int, int]] = {}
    for pos, (sid, bidx) in enumerate(zip(bar_df["segment_id"].tolist(), bar_df["bar_idx_in_segment"].tolist())):
        seg_to_dec_pos.setdefault(str(sid), {})[int(bidx)] = pos

    # Event aggregation strictly <= t by (segment_id, bar_idx_in_segment)
    # Note: same_bar_order is UNRESOLVED -> LAG_0 counts unordered event totals only!
    ev_total_bar = np.zeros(n_dec, dtype=np.int32)
    ev_vel_pos_bar = np.zeros(n_dec, dtype=np.int32)
    ev_vel_neg_bar = np.zeros(n_dec, dtype=np.int32)
    ev_pair_cross_bar = np.zeros(n_dec, dtype=np.int32)
    ev_flat_exit_bar = np.zeros(n_dec, dtype=np.int32)
    ev_htf_dir_bar = np.zeros(n_dec, dtype=np.int32)

    same_bar_multi_events = 0
    ev_sids = events_df["segment_id"].tolist()
    ev_bidxs = events_df["bar_idx_in_segment"].tolist()
    ev_types = events_df["event_type"].tolist()
    ev_dirs = events_df["direction_s"].tolist()
    for sid, bidx, etype, edir in zip(ev_sids, ev_bidxs, ev_types, ev_dirs):
        pos_map = seg_to_dec_pos.get(str(sid))
        if pos_map is None:
            continue
        pos = pos_map.get(int(bidx))
        if pos is None:
            continue
        ev_total_bar[pos] += 1
        et = str(etype)
        if et in ("VELOCITY_SIGN_CHANGE", "VELOCITY_ZERO_CROSS_POS", "VELOCITY_ZERO_CROSS_NEG"):
            if int(edir) >= 0 and et != "VELOCITY_ZERO_CROSS_NEG":
                ev_vel_pos_bar[pos] += 1
            else:
                ev_vel_neg_bar[pos] += 1
        elif et in ("PAIR_SIDE_CROSS", "CROSS_TO_ORDERED", "CROSS_TO_INVERTED"):
            ev_pair_cross_bar[pos] += 1
        elif et == "FLAT_EXIT":
            ev_flat_exit_bar[pos] += 1
        elif et == "HTF_DAILY_MA_DIR_CHANGE":
            ev_htf_dir_bar[pos] += 1
    same_bar_multi_events = int(np.sum(ev_total_bar >= 2))

    # Allocate decision-bar feature arrays
    dec_l03_b_sign = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_l03_b_norm = {p: np.full(n_dec, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    dec_l03_b_ready = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_s1 = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_s2 = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_s5 = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_s6 = {p: np.zeros(n_dec, dtype=np.int8) for p in MA_PERIODS_11}
    dec_r28_gap = {pair: np.full(n_dec, np.nan, dtype=np.float64) for pair in R28_NON_ADJACENT_PAIRS}
    dec_r28_open = {pair: np.full(n_dec, np.nan, dtype=np.float64) for pair in R28_NON_ADJACENT_PAIRS}
    dec_pdir10 = np.zeros(n_dec, dtype=np.int8)
    dec_pdir20 = np.zeros(n_dec, dtype=np.int8)
    dec_regime = np.full(n_dec, -9, dtype=np.int8)
    dec_valid_mask = np.zeros(n_dec, dtype=np.int32)

    # Event lag bucket counts & relays (strictly <= t, within each segment!)
    lag_arrays: Dict[str, np.ndarray] = {
        k: np.zeros(n_dec, dtype=np.int32)
        for k in (
            "ev_count_lag0",
            "ev_count_lag1_3",
            "ev_count_lag4_8",
            "ev_count_lag9_20",
            "ev_count_lag21_60",
            "ev_vel_pos_lag1_3",
            "ev_vel_neg_lag1_3",
            "ev_pair_cross_lag1_3",
            "ev_flat_exit_lag1_3",
            "ev_htf_dir_lag1_3",
            "ev_accel_pos_lag1_3",
            "ev_relay_accel_to_vel_1_3",
            "ev_relay_vel_to_pair_1_3",
            "ev_relay_flat_to_vel_1_3",
            "ev_relay_fast_to_slow_1_8",
            "ev_relay_htf_to_30m_1_8",
            "s8_multi_sync_count",
        )
    }

    total_l03_checked = 0
    total_l03_violations = 0
    atr_reconcile_max_diff = 0.0
    sample_real_segments_for_pi: List[Dict[str, Any]] = []

    for sid, grp in obs_df.groupby("segment_id", sort=True):
        grp_s = grp.sort_values("bar_idx_in_segment")
        o_int = np.rint(grp_s["open"].to_numpy(dtype=np.float64) * float(PRICE_SCALE)).astype(np.int64)
        h_int = np.rint(grp_s["high"].to_numpy(dtype=np.float64) * float(PRICE_SCALE)).astype(np.int64)
        l_int = np.rint(grp_s["low"].to_numpy(dtype=np.float64) * float(PRICE_SCALE)).astype(np.int64)
        c_int = np.rint(grp_s["close"].to_numpy(dtype=np.float64) * float(PRICE_SCALE)).astype(np.int64)
        gaps = grp_s["gap_break"].to_numpy(dtype=bool)
        valids = grp_s["valid_ohlc"].to_numpy(dtype=bool)
        b_idxs = grp_s["bar_idx_in_segment"].to_numpy(dtype=np.int64)

        kin = compute_segment_causal_kinematics_from_ohlc(
            open_int=o_int,
            high_int=h_int,
            low_int=l_int,
            close_int=c_int,
            gap_break=gaps,
            valid_ohlc=valids,
        )
        total_l03_checked += kin["l03_boundary_checked"]
        total_l03_violations += kin["l03_boundary_violations"]

        if len(sample_real_segments_for_pi) < 5 and len(c_int) >= 160:
            sample_real_segments_for_pi.append(
                {
                    "segment_id": str(sid),
                    "open_int": o_int.copy(),
                    "high_int": h_int.copy(),
                    "low_int": l_int.copy(),
                    "close_int": c_int.copy(),
                    "gap_break": gaps.copy(),
                    "valid_ohlc": valids.copy(),
                }
            )

        pos_map = seg_to_dec_pos.get(str(sid), {})
        if not pos_map:
            continue

        # Map observed positions -> global decision positions
        obs_pos_list: List[int] = []
        dec_pos_list: List[int] = []
        for obs_i, bidx in enumerate(b_idxs.tolist()):
            dp = pos_map.get(int(bidx))
            if dp is not None:
                obs_pos_list.append(obs_i)
                dec_pos_list.append(dp)
        if not obs_pos_list:
            continue
        op = np.array(obs_pos_list, dtype=np.int64)
        dp_arr = np.array(dec_pos_list, dtype=np.int64)

        # Reconcile ATR60 against frozen bar_index
        frozen_atr = bar_df["atr60_raw"].to_numpy(dtype=np.float64)[dp_arr]
        calc_atr = kin["atr60"][op]
        both_ok = np.isfinite(frozen_atr) & np.isfinite(calc_atr)
        if np.any(both_ok):
            atr_reconcile_max_diff = max(atr_reconcile_max_diff, float(np.max(np.abs(frozen_atr[both_ok] - calc_atr[both_ok]))))

        for bit, p in enumerate(MA_PERIODS_11):
            dec_l03_b_sign[p][dp_arr] = kin["b_sign"][p][op]
            dec_l03_b_norm[p][dp_arr] = kin["b_norm"][p][op]
            dec_l03_b_ready[p][dp_arr] = kin["b_valid"][p][op].astype(np.int8)
            dec_s1[p][dp_arr] = kin["s1_flag"][p][op]
            dec_s2[p][dp_arr] = kin["s2_flag"][p][op]
            dec_s5[p][dp_arr] = kin["s5_flag"][p][op]
            dec_s6[p][dp_arr] = kin["s6_flag"][p][op]
            dec_valid_mask[dp_arr] |= (kin["b_valid"][p][op].astype(np.int32) << bit)

        for pair in R28_NON_ADJACENT_PAIRS:
            dec_r28_gap[pair][dp_arr] = kin["r28_gap"][pair][op]
            dec_r28_open[pair][dp_arr] = kin["r28_open_raw"][pair][op]

        dec_pdir10[dp_arr] = kin["price_dir_10"][op]
        dec_pdir20[dp_arr] = kin["price_dir_20"][op]
        dec_regime[dp_arr] = kin["regime_code"][op]

        # Segment-local causal lag-bucket event aggregations & directed relays (strictly <= t, no cross-segment!)
        m = len(dp_arr)
        s_tot = ev_total_bar[dp_arr]
        s_vp = ev_vel_pos_bar[dp_arr]
        s_vn = ev_vel_neg_bar[dp_arr]
        s_pc = ev_pair_cross_bar[dp_arr]
        s_fe = ev_flat_exit_bar[dp_arr]
        s_htf = ev_htf_dir_bar[dp_arr]
        # On-demand integer acceleration sign flip (>0) count across 11 MAs on bar t
        s_acc_pos = np.zeros(m, dtype=np.int32)
        s_s12_any = np.zeros(m, dtype=np.int32)
        s_fast_vel = np.zeros(m, dtype=np.int32)
        s_slow_vel = np.zeros(m, dtype=np.int32)
        for p in MA_PERIODS_11:
            bs_d = dec_l03_b_sign[p][dp_arr]
            br_d = dec_l03_b_ready[p][dp_arr]
            s_acc_pos += ((bs_d > 0) & (br_d == 1)).astype(np.int32)
            s_s12_any += ((dec_s1[p][dp_arr] != 0) | (dec_s2[p][dp_arr] != 0)).astype(np.int32)
            if p <= 20:
                s_fast_vel += (dec_s1[p][dp_arr] != 0).astype(np.int32)
            elif p >= 60:
                s_slow_vel += (dec_s1[p][dp_arr] != 0).astype(np.int32)

        def _win_sum(arr: np.ndarray, lo: int, hi: int) -> np.ndarray:
            cs = np.concatenate(([0], np.cumsum(arr, dtype=np.int64)))
            res = np.zeros(len(arr), dtype=np.int32)
            for idx_k in range(len(arr)):
                a_i = max(0, idx_k - hi)
                b_i = idx_k - lo + 1
                if b_i > a_i:
                    res[idx_k] = int(cs[b_i] - cs[a_i])
            return res

        lag_arrays["ev_count_lag0"][dp_arr] = s_tot
        lag_arrays["ev_count_lag1_3"][dp_arr] = _win_sum(s_tot, 1, 3)
        lag_arrays["ev_count_lag4_8"][dp_arr] = _win_sum(s_tot, 4, 8)
        lag_arrays["ev_count_lag9_20"][dp_arr] = _win_sum(s_tot, 9, 20)
        lag_arrays["ev_count_lag21_60"][dp_arr] = _win_sum(s_tot, 21, 60)

        vp_1_3 = _win_sum(s_vp, 1, 3)
        vn_1_3 = _win_sum(s_vn, 1, 3)
        pc_1_3 = _win_sum(s_pc, 1, 3)
        fe_1_3 = _win_sum(s_fe, 1, 3)
        htf_1_3 = _win_sum(s_htf, 1, 3)
        acc_1_3 = _win_sum(s_acc_pos, 1, 3)
        lag_arrays["ev_vel_pos_lag1_3"][dp_arr] = vp_1_3
        lag_arrays["ev_vel_neg_lag1_3"][dp_arr] = vn_1_3
        lag_arrays["ev_pair_cross_lag1_3"][dp_arr] = pc_1_3
        lag_arrays["ev_flat_exit_lag1_3"][dp_arr] = fe_1_3
        lag_arrays["ev_htf_dir_lag1_3"][dp_arr] = htf_1_3
        lag_arrays["ev_accel_pos_lag1_3"][dp_arr] = acc_1_3

        # Directed strict-lag relays (lag >= 1 ONLY -> strictly excludes same-bar UNRESOLVED order!)
        lag_arrays["ev_relay_accel_to_vel_1_3"][dp_arr] = ((acc_1_3 > 0) & ((s_vp + s_vn) > 0)).astype(np.int32)
        lag_arrays["ev_relay_vel_to_pair_1_3"][dp_arr] = (((vp_1_3 + vn_1_3) > 0) & (s_pc > 0)).astype(np.int32)
        lag_arrays["ev_relay_flat_to_vel_1_3"][dp_arr] = ((fe_1_3 > 0) & ((s_vp + s_vn) > 0)).astype(np.int32)
        lag_arrays["ev_relay_fast_to_slow_1_8"][dp_arr] = ((_win_sum(s_fast_vel, 1, 8) > 0) & (s_slow_vel > 0)).astype(np.int32)
        lag_arrays["ev_relay_htf_to_30m_1_8"][dp_arr] = ((_win_sum(s_htf, 1, 8) > 0) & ((s_vp + s_vn) > 0)).astype(np.int32)
        lag_arrays["s8_multi_sync_count"][dp_arr] = _win_sum(s_s12_any, 0, 5)

    # Aggregate S1..S7 counts across 11 lines
    s1_any = sum((dec_s1[p] != 0).astype(np.int32) for p in MA_PERIODS_11)
    s2_any = sum((dec_s2[p] != 0).astype(np.int32) for p in MA_PERIODS_11)
    s5_any = sum((dec_s5[p] != 0).astype(np.int32) for p in MA_PERIODS_11)
    s6_any = sum((dec_s6[p] != 0).astype(np.int32) for p in MA_PERIODS_11)
    s3_any = ev_vel_pos_bar + ev_vel_neg_bar
    s4_any = ev_flat_exit_bar
    s7_any = ev_pair_cross_bar

    # F04 4-quadrant shares (active push vs mechanical rollout across 11 lines from V2_MA_CONTRIBUTION)
    q_pp = np.zeros(n_dec, dtype=np.float64)
    q_pn = np.zeros(n_dec, dtype=np.float64)
    q_np = np.zeros(n_dec, dtype=np.float64)
    q_nn = np.zeros(n_dec, dtype=np.float64)
    q_cnt = np.zeros(n_dec, dtype=np.float64)
    for p in MA_PERIODS_11:
        a1 = cont_df[f"act1_{p}"].to_numpy(dtype=np.float64)
        r1 = cont_df[f"rol1_{p}"].to_numpy(dtype=np.float64)
        ok = np.isfinite(a1) & np.isfinite(r1)
        q_cnt += ok.astype(np.float64)
        q_pp += (ok & (a1 > 0.0) & (r1 > 0.0)).astype(np.float64)
        q_pn += (ok & (a1 > 0.0) & (r1 <= 0.0)).astype(np.float64)
        q_np += (ok & (a1 <= 0.0) & (r1 > 0.0)).astype(np.float64)
        q_nn += (ok & (a1 <= 0.0) & (r1 <= 0.0)).astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        q_pp = np.where(q_cnt > 0.0, q_pp / q_cnt, np.nan)
        q_pn = np.where(q_cnt > 0.0, q_pn / q_cnt, np.nan)
        q_np = np.where(q_cnt > 0.0, q_np / q_cnt, np.nan)
        q_nn = np.where(q_cnt > 0.0, q_nn / q_cnt, np.nan)

    # Assemble snapshot rows with all 9 mandatory causal metadata columns (L07)
    bar_ids = bar_df["bar_id"].tolist()
    syms = bar_df["symbol"].tolist()
    cids = bar_df["contract_id"].tolist()
    sids = bar_df["segment_id"].tolist()
    bidxs = bar_df["bar_idx_in_segment"].tolist()
    c_ts = bar_df["close_ts"].tolist()
    avail = bar_df["available_at"].tolist()
    yrs = bar_df["year"].tolist()

    snapshot_rows: List[Dict[str, Any]] = []
    for i in range(n_dec):
        cts_i = int(c_ts[i])
        av_i = int(avail[i])
        row: Dict[str, Any] = {
            # Primary key + 9 mandatory causal metadata fields
            "symbol": str(syms[i]),
            "contract_id": str(cids[i]),
            "bar_idx_in_segment": int(bidxs[i]),
            "year": int(yrs[i]),
            "event_at": cts_i,
            "observed_at": cts_i,
            "confirmed_at": cts_i,
            "available_at": av_i,
            "source_bar_id": str(bar_ids[i]),
            "segment_id": str(sids[i]),
            "direction": 1,
            "definition_version": "CAUSAL_SNAPSHOT_V1",
            "valid_mask": int(dec_valid_mask[i]),
            # Core causal states (<= t ONLY)
            "causal_price_dir_w10": int(dec_pdir10[i]),
            "causal_price_dir_w20": int(dec_pdir20[i]),
            "causal_regime_code": int(dec_regime[i]),
            "causal_is_advancing": 1 if abs(int(dec_regime[i])) == 2 else 0,
            "s1_any_count": int(s1_any[i]),
            "s2_any_count": int(s2_any[i]),
            "s3_any_count": int(s3_any[i]),
            "s4_any_count": int(s4_any[i]),
            "s5_any_count": int(s5_any[i]),
            "s6_any_count": int(s6_any[i]),
            "s7_any_count": int(s7_any[i]),
            "s8_multi_sync_count": int(lag_arrays["s8_multi_sync_count"][i]),
            "q_act_pos_rol_pos_share": None if np.isnan(q_pp[i]) else float(q_pp[i]),
            "q_act_pos_rol_neg_share": None if np.isnan(q_pn[i]) else float(q_pn[i]),
            "q_act_neg_rol_pos_share": None if np.isnan(q_np[i]) else float(q_np[i]),
            "q_act_neg_rol_neg_share": None if np.isnan(q_nn[i]) else float(q_nn[i]),
        }
        for k in (
            "ev_count_lag0", "ev_count_lag1_3", "ev_count_lag4_8", "ev_count_lag9_20", "ev_count_lag21_60",
            "ev_vel_pos_lag1_3", "ev_vel_neg_lag1_3", "ev_pair_cross_lag1_3", "ev_flat_exit_lag1_3",
            "ev_htf_dir_lag1_3", "ev_accel_pos_lag1_3", "ev_relay_accel_to_vel_1_3", "ev_relay_vel_to_pair_1_3",
            "ev_relay_flat_to_vel_1_3", "ev_relay_fast_to_slow_1_8", "ev_relay_htf_to_30m_1_8",
        ):
            row[k] = int(lag_arrays[k][i])
        for p in MA_PERIODS_11:
            row[f"l03_b_sign_{p}"] = int(dec_l03_b_sign[p][i])
            row[f"l03_b_ready_{p}"] = int(dec_l03_b_ready[p][i])
            bn_v = dec_l03_b_norm[p][i]
            row[f"l03_b_norm_{p}"] = None if np.isnan(bn_v) else float(bn_v)
            row[f"s1_zero_cross_{p}"] = int(dec_s1[p][i])
            row[f"s2_decel_reaccel_{p}"] = int(dec_s2[p][i])
            row[f"s5_sustained_accel_{p}"] = int(dec_s5[p][i])
            row[f"s6_decel_onset_{p}"] = int(dec_s6[p][i])
        for a, b in R28_NON_ADJACENT_PAIRS:
            gv = dec_r28_gap[(a, b)][i]
            ov = dec_r28_open[(a, b)][i]
            row[f"r28_gap_{a}_{b}"] = None if np.isnan(gv) else float(gv)
            row[f"r28_opening_raw_{a}_{b}"] = None if np.isnan(ov) else float(ov)
        snapshot_rows.append(row)

    # Verify all 9 mandatory causal metadata keys exist on row 0
    missing_meta = [m for m in CAUSAL_SNAPSHOT_META_9 if m not in snapshot_rows[0]]

    # Build Prefix Invariance adversary check on synthetic + real PRE20 segments (L07 / Y07)
    pi_audit = run_prefix_invariance_audit(sample_real_segments_for_pi)

    return {
        "snapshot_rows": snapshot_rows,
        "arrays": {
            "l03_b_sign": dec_l03_b_sign,
            "l03_b_norm": dec_l03_b_norm,
            "l03_b_ready": dec_l03_b_ready,
            "s1": dec_s1,
            "s2": dec_s2,
            "s5": dec_s5,
            "s6": dec_s6,
            "r28_gap": dec_r28_gap,
            "r28_open": dec_r28_open,
            "price_dir_10": dec_pdir10,
            "price_dir_20": dec_pdir20,
            "regime_code": dec_regime,
            "s1_any": s1_any,
            "s2_any": s2_any,
            "s3_any": s3_any,
            "s4_any": s4_any,
            "s5_any": s5_any,
            "s6_any": s6_any,
            "s7_any": s7_any,
            "lag_arrays": lag_arrays,
            "q_shares": (q_pp, q_pn, q_np, q_nn),
        },
        "audit": {
            "missing_causal_meta_9": missing_meta,
            "l03_streak_eq_n_plus_1_checked": total_l03_checked,
            "l03_streak_eq_n_plus_1_violations": total_l03_violations,
            "atr60_reconcile_max_diff": atr_reconcile_max_diff,
            "same_bar_multi_event_bars": same_bar_multi_events,
            "same_bar_order_rule": "UNRESOLVED",
            "prefix_invariance": pi_audit,
        },
    }


def run_prefix_invariance_audit(real_segments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Rewrite t+1..end OHLC to +50% and -50% on synthetic & real segments; assert exact 0 drift on <= t."""
    cases: List[Dict[str, Any]] = []

    # 1. Synthetic deterministic 160-bar segment
    rng = np.random.default_rng(20200101)
    n_s = 160
    c_s = np.rint((1000.0 + np.cumsum(rng.normal(0.0, 4.0, n_s))) * PRICE_SCALE).astype(np.int64)
    o_s = np.concatenate(([c_s[0]], c_s[:-1]))
    h_s = np.maximum(o_s, c_s) + 20000
    l_s = np.minimum(o_s, c_s) - 20000
    synth_seg = {
        "segment_id": "SYNTH_PI_SEG_01",
        "open_int": o_s,
        "high_int": h_s,
        "low_int": l_s,
        "close_int": c_s,
        "gap_break": np.zeros(n_s, dtype=bool),
        "valid_ohlc": np.ones(n_s, dtype=bool),
    }

    all_segs = [synth_seg] + list(real_segments)
    max_float_diff = 0.0
    total_discrete_diffs = 0
    total_prefix_bars = 0

    for seg in all_segs:
        sid = str(seg["segment_id"])
        n = len(seg["close_int"])
        cut = min(max(80, n // 2), n - 10)
        base = compute_segment_causal_kinematics_from_ohlc(
            open_int=seg["open_int"],
            high_int=seg["high_int"],
            low_int=seg["low_int"],
            close_int=seg["close_int"],
            gap_break=seg["gap_break"],
            valid_ohlc=seg["valid_ohlc"],
        )
        for tag, mult in (("PLUS_50_PCT", 1.5), ("MINUS_50_PCT", 0.5)):
            o_p = seg["open_int"].copy()
            h_p = seg["high_int"].copy()
            l_p = seg["low_int"].copy()
            c_p = seg["close_int"].copy()
            o_p[cut + 1 :] = np.maximum(100, np.rint(o_p[cut + 1 :] * mult).astype(np.int64))
            h_p[cut + 1 :] = np.maximum(100, np.rint(h_p[cut + 1 :] * mult).astype(np.int64))
            l_p[cut + 1 :] = np.maximum(100, np.rint(l_p[cut + 1 :] * mult).astype(np.int64))
            c_p[cut + 1 :] = np.maximum(100, np.rint(c_p[cut + 1 :] * mult).astype(np.int64))

            pert = compute_segment_causal_kinematics_from_ohlc(
                open_int=o_p,
                high_int=h_p,
                low_int=l_p,
                close_int=c_p,
                gap_break=seg["gap_break"],
                valid_ohlc=seg["valid_ohlc"],
            )
            seg_fdiff = 0.0
            seg_ddiff = 0
            sl = slice(0, cut + 1)

            for key in ("atr60", "close_inc", "range_atr"):
                a = base[key][sl]
                b = pert[key][sl]
                if not np.array_equal(np.isnan(a), np.isnan(b)):
                    seg_ddiff += int(np.sum(np.isnan(a) != np.isnan(b)))
                ok = np.isfinite(a) & np.isfinite(b)
                if np.any(ok):
                    seg_fdiff = max(seg_fdiff, float(np.max(np.abs(a[ok] - b[ok]))))

            for key in ("streak", "price_dir_10", "price_dir_20", "regime_code"):
                seg_ddiff += int(np.sum(base[key][sl] != pert[key][sl]))

            for p in MA_PERIODS_11:
                for dk in ("d_int", "d_valid", "b_int", "b_valid", "b_sign", "s1_flag", "s2_flag", "s5_flag", "s6_flag"):
                    seg_ddiff += int(np.sum(base[dk][p][sl] != pert[dk][p][sl]))
                a = base["b_norm"][p][sl]
                b = pert["b_norm"][p][sl]
                if not np.array_equal(np.isnan(a), np.isnan(b)):
                    seg_ddiff += int(np.sum(np.isnan(a) != np.isnan(b)))
                ok = np.isfinite(a) & np.isfinite(b)
                if np.any(ok):
                    seg_fdiff = max(seg_fdiff, float(np.max(np.abs(a[ok] - b[ok]))))

            for pair in R28_NON_ADJACENT_PAIRS:
                for fk in ("r28_gap", "r28_open_raw"):
                    a = base[fk][pair][sl]
                    b = pert[fk][pair][sl]
                    if not np.array_equal(np.isnan(a), np.isnan(b)):
                        seg_ddiff += int(np.sum(np.isnan(a) != np.isnan(b)))
                    ok = np.isfinite(a) & np.isfinite(b)
                    if np.any(ok):
                        seg_fdiff = max(seg_fdiff, float(np.max(np.abs(a[ok] - b[ok]))))

            max_float_diff = max(max_float_diff, seg_fdiff)
            total_discrete_diffs += seg_ddiff
            total_prefix_bars += cut + 1
            cases.append(
                {
                    "segment_id": sid,
                    "perturbation": tag,
                    "cut_index": int(cut),
                    "prefix_bars_checked": int(cut + 1),
                    "max_float_diff": float(seg_fdiff),
                    "discrete_diffs": int(seg_ddiff),
                    "passed": (seg_fdiff == 0.0) and (seg_ddiff == 0),
                }
            )

    return {
        "schema_version": "D13_L_PREFIX_INVARIANCE_V1",
        "cases_tested": len(cases),
        "total_prefix_bars_checked": total_prefix_bars,
        "max_float_diff": float(max_float_diff),
        "discrete_diffs": int(total_discrete_diffs),
        "exact_zero_drift": (max_float_diff == 0.0) and (total_discrete_diffs == 0),
        "passed": (max_float_diff <= FLOAT_ABS_TOL) and (total_discrete_diffs == 0),
        "cases": cases,
    }
