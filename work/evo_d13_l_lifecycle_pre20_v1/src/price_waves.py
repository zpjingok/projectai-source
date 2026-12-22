"""Stage A pure-price natural waves (L-PRICE-A) and causal forward targets (L-PRICE-B) (L05/L06).

STRICT PURE-PRICE INVARIANT: Zero MA, slope, S, topology, ME, AGE4, or H20 inputs.
All operations strictly stay within contiguous same-(symbol, contract_id) non-gap segments < 1577836800.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .binding import (
    CENSUS_CLASSES_8,
    FLOAT_ABS_TOL,
    HORIZONS_3,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
)


def _classify_wave(censoring_status: str, amplitude_atr: Optional[float], duration_bars: int, theta_atr: float) -> str:
    if censoring_status == "RIGHT_CENSORED":
        return "RIGHT_CENSORED"
    amp = 0.0 if amplitude_atr is None else float(amplitude_atr)
    if amp >= 2.0 * theta_atr and duration_bars >= 6:
        return "SUSTAINED_TREND"
    if amp < 1.5 * theta_atr and duration_bars <= 5:
        return "FAILED_LAUNCH"
    return "CHOP_RANGE"


def detect_l_price_a_segment(
    *,
    symbol: str,
    contract_id: str,
    segment_id: str,
    bar_ids: Sequence[str],
    bar_idxs: Sequence[int],
    close_ts: Sequence[int],
    years: Sequence[int],
    closes: Sequence[float],
    atrs: Sequence[Optional[float]],
    gap_breaks: Sequence[bool],
    valid_ohlcs: Sequence[bool],
    theta_atr: float = 1.0,
    atr_scale_name: str = "atr60_raw",
    definition_version: str = "L_PRICE_A_V1",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Close-only deterministic state machine (L05) with frozen extreme-bar causal ATR.

    Returns (wave_rows, bar_annotation_rows) for one segment.
    """
    n = len(closes)
    waves: List[Dict[str, Any]] = []

    # Split into strictly contiguous non-gap valid sub-runs < PRE20_CUTOFF_TS
    runs: List[Tuple[int, int]] = []
    cur_start: Optional[int] = None
    for i in range(n):
        valid_bar = (
            bool(valid_ohlcs[i])
            and (not bool(gap_breaks[i]))
            and int(close_ts[i]) < PRE20_CUTOFF_TS
        )
        if not valid_bar:
            if cur_start is not None:
                runs.append((cur_start, i - 1))
                cur_start = None
            continue
        if cur_start is None:
            cur_start = i
        elif int(bar_idxs[i]) != int(bar_idxs[i - 1]) + 1:
            runs.append((cur_start, i - 1))
            cur_start = i
    if cur_start is not None:
        runs.append((cur_start, n - 1))

    # Default per-bar annotations (AUDIT_AND_POSTHOC_ONLY)
    bar_ann: List[Dict[str, Any]] = []
    for i in range(n):
        bar_ann.append(
            {
                "bar_id": str(bar_ids[i]),
                "symbol": symbol,
                "contract_id": contract_id,
                "segment_id": segment_id,
                "bar_idx_in_segment": int(bar_idxs[i]),
                "close_ts": int(close_ts[i]),
                "year": int(years[i]),
                "wave_id": None,
                "wave_direction": 0,
                "wave_class": "UNKNOWN",
                "posthoc_stage": "UNKNOWN",
                "census_class_8": "UNKNOWN",
                "rel_pos_in_wave": None,
                "posthoc_remaining_bars": None,
                "posthoc_future_total_advance_atr": None,
                "counterexample_type": "NONE",
                "view": "AUDIT_AND_POSTHOC_ONLY",
                "prediction_input_allowed": False,
                "definition_version": definition_version,
            }
        )

    wave_seq = 0

    def _emit_wave(
        direction: int,
        start_pos: int,
        end_pos: int,
        start_conf_pos: int,
        end_conf_pos: Optional[int],
        max_pb_atr: float,
        pb_count: int,
        censoring_status: str,
        censoring_reason: str,
    ) -> Dict[str, Any]:
        nonlocal wave_seq
        wave_seq += 1
        wid = f"{segment_id}__W{wave_seq:04d}_{atr_scale_name}_{int(round(theta_atr * 10))}"
        a_start = atrs[start_pos]
        if a_start is not None and math.isfinite(float(a_start)) and float(a_start) > 0.0:
            amp_atr: Optional[float] = float(direction) * (float(closes[end_pos]) - float(closes[start_pos])) / float(a_start)
        else:
            amp_atr = None
        dur = int(bar_idxs[end_pos]) - int(bar_idxs[start_pos])
        wcls = _classify_wave(censoring_status, amp_atr, dur, theta_atr)
        rec = {
            "wave_id": wid,
            "symbol": symbol,
            "contract_id": contract_id,
            "segment_id": segment_id,
            "direction": int(direction),
            "start_bar_idx": int(bar_idxs[start_pos]),
            "end_bar_idx": int(bar_idxs[end_pos]),
            "start_confirmed_bar_idx": int(bar_idxs[start_conf_pos]),
            "end_confirmed_bar_idx": int(bar_idxs[end_conf_pos]) if end_conf_pos is not None else None,
            "confirm_lag_bars": (int(bar_idxs[end_conf_pos]) - int(bar_idxs[end_pos])) if end_conf_pos is not None else None,
            "start_close_ts": int(close_ts[start_pos]),
            "end_close_ts": int(close_ts[end_pos]),
            "year": int(years[start_pos]),
            "duration_bars": dur,
            "amplitude_atr": amp_atr,
            "max_internal_pullback_atr": float(max_pb_atr),
            "internal_pullback_count": int(pb_count),
            "wave_class": wcls,
            "censoring_status": censoring_status,
            "censoring_reason": censoring_reason,
            "theta_atr": float(theta_atr),
            "atr_scale_name": atr_scale_name,
            "definition_version": definition_version,
            "_start_pos": start_pos,
            "_end_pos": end_pos,
        }
        waves.append(rec)
        return rec

    seg_waves: List[Dict[str, Any]] = []
    for r_lo, r_hi in runs:
        state = "WAIT_ATR"
        ref_pos = -1
        ref_c = 0.0
        ref_a = 0.0
        w_start = -1
        w_start_conf = -1
        ext_pos = -1
        ext_c = 0.0
        ext_a = 0.0
        max_pb = 0.0
        pb_cnt = 0
        in_pb = False
        run_waves_start = len(seg_waves)

        for i in range(r_lo, r_hi + 1):
            c_i = float(closes[i])
            a_raw = atrs[i]
            a_ok = a_raw is not None and math.isfinite(float(a_raw)) and float(a_raw) > 0.0
            a_i = float(a_raw) if a_ok else 0.0

            if not a_ok:
                if state in ("UP", "DOWN"):
                    seg_waves.append(
                        _emit_wave(
                            1 if state == "UP" else -1,
                            w_start,
                            ext_pos,
                            w_start_conf,
                            None,
                            max_pb,
                            pb_cnt,
                            "RIGHT_CENSORED",
                            "MISSING_ATR_BREAK",
                        )
                    )
                    state = "WAIT_ATR"
                continue

            if state == "WAIT_ATR":
                state = "INIT"
                ref_pos = i
                ref_c = c_i
                ref_a = a_i
                continue

            if state == "INIT":
                thr = theta_atr * ref_a
                if c_i - ref_c >= thr:
                    state = "UP"
                    w_start = ref_pos
                    w_start_conf = i
                    ext_pos = i
                    ext_c = c_i
                    ext_a = a_i
                    max_pb = 0.0
                    pb_cnt = 0
                    in_pb = False
                elif ref_c - c_i >= thr:
                    state = "DOWN"
                    w_start = ref_pos
                    w_start_conf = i
                    ext_pos = i
                    ext_c = c_i
                    ext_a = a_i
                    max_pb = 0.0
                    pb_cnt = 0
                    in_pb = False
                continue

            if state == "UP":
                if c_i > ext_c:
                    ext_pos = i
                    ext_c = c_i
                    ext_a = a_i
                    in_pb = False
                else:
                    pb_atr = (ext_c - c_i) / ext_a
                    if pb_atr >= theta_atr:
                        # Confirm end of UP wave at ext_pos, confirmed at bar i
                        seg_waves.append(
                            _emit_wave(
                                1,
                                w_start,
                                ext_pos,
                                w_start_conf,
                                i,
                                max_pb,
                                pb_cnt,
                                "COMPLETE",
                                "NONE",
                            )
                        )
                        state = "DOWN"
                        w_start = ext_pos
                        w_start_conf = i
                        ext_pos = i
                        ext_c = c_i
                        ext_a = a_i
                        max_pb = 0.0
                        pb_cnt = 0
                        in_pb = False
                    else:
                        if pb_atr > max_pb:
                            max_pb = pb_atr
                        if pb_atr >= 0.25 * theta_atr and not in_pb:
                            pb_cnt += 1
                            in_pb = True
                continue

            if state == "DOWN":
                if c_i < ext_c:
                    ext_pos = i
                    ext_c = c_i
                    ext_a = a_i
                    in_pb = False
                else:
                    pb_atr = (c_i - ext_c) / ext_a
                    if pb_atr >= theta_atr:
                        seg_waves.append(
                            _emit_wave(
                                -1,
                                w_start,
                                ext_pos,
                                w_start_conf,
                                i,
                                max_pb,
                                pb_cnt,
                                "COMPLETE",
                                "NONE",
                            )
                        )
                        state = "UP"
                        w_start = ext_pos
                        w_start_conf = i
                        ext_pos = i
                        ext_c = c_i
                        ext_a = a_i
                        max_pb = 0.0
                        pb_cnt = 0
                        in_pb = False
                    else:
                        if pb_atr > max_pb:
                            max_pb = pb_atr
                        if pb_atr >= 0.25 * theta_atr and not in_pb:
                            pb_cnt += 1
                            in_pb = True

        # End of contiguous run -> right-censor unconfirmed active state
        c_reason = "PRE20_CUTOFF_OR_SEGMENT_END" if r_hi == n - 1 else "GAP_OR_NONCONTIGUOUS_BREAK"
        if state in ("UP", "DOWN"):
            seg_waves.append(
                _emit_wave(
                    1 if state == "UP" else -1,
                    w_start,
                    r_hi,
                    w_start_conf,
                    None,
                    max_pb,
                    pb_cnt,
                    "RIGHT_CENSORED",
                    c_reason,
                )
            )
        elif state == "INIT" and ref_pos >= 0:
            for p in range(ref_pos, r_hi + 1):
                bar_ann[p]["wave_class"] = "RIGHT_CENSORED"
                bar_ann[p]["posthoc_stage"] = "RIGHT_CENSORED"
                bar_ann[p]["census_class_8"] = "RIGHT_CENSORED"
                bar_ann[p]["counterexample_type"] = "RIGHT_CENSORED_INIT"

        # Annotate every bar covered by waves in this run (non-overlapping [start, end), inclusive on last wave)
        run_w = seg_waves[run_waves_start:]
        for idx_w, w in enumerate(run_w):
            sp = int(w["_start_pos"])
            ep = int(w["_end_pos"])
            wdir = int(w["direction"])
            wcls = str(w["wave_class"])
            wid = str(w["wave_id"])
            is_last = idx_w == len(run_w) - 1
            hi_bar = ep if is_last else max(sp, ep - 1)
            span = max(1, ep - sp)

            run_ext = float(closes[sp])
            seen_pb = False
            for p in range(sp, hi_bar + 1):
                cp = float(closes[p])
                ap = atrs[p]
                a_valid = ap is not None and math.isfinite(float(ap)) and float(ap) > 0.0
                rel_pos = float(p - sp) / float(span)
                rem_bars = int(ep - p)
                fut_adv = (
                    (float(wdir) * (float(closes[ep]) - cp) / float(ap))
                    if a_valid
                    else None
                )

                if wcls == "RIGHT_CENSORED":
                    stage = "RIGHT_CENSORED"
                    c8 = "RIGHT_CENSORED"
                    ce = "RIGHT_CENSORED"
                elif wcls == "CHOP_RANGE":
                    stage = "CHOP"
                    c8 = "CHOP_RANGE"
                    ce = "CHOP_NO_FOLLOWTHROUGH"
                elif wcls == "FAILED_LAUNCH":
                    if rel_pos <= 0.5:
                        stage = "LAUNCH"
                        c8 = "FAILED_LAUNCH"
                        ce = "FAILED_LAUNCH_EARLY"
                    else:
                        stage = "PULLBACK_FAIL"
                        c8 = "PULLBACK_STALL_FAIL"
                        ce = "FAILED_LAUNCH_STALL"
                else:
                    # SUSTAINED_TREND
                    made_new_ext = (wdir == 1 and cp > run_ext) or (wdir == -1 and cp < run_ext)
                    if made_new_ext:
                        run_ext = cp
                    pb_d = (float(wdir) * (run_ext - cp) / float(ap)) if a_valid else 0.0
                    if rel_pos < 0.20:
                        stage = "LAUNCH"
                        c8 = "SUSTAINED_TREND_ADVANCE"
                        ce = "POSITIVE_TREND"
                    elif rel_pos >= 0.85:
                        stage = "EXHAUSTION"
                        c8 = "DIRECT_TREND_REVERSAL"
                        ce = "TREND_EXHAUSTION_REVERSAL"
                    elif pb_d >= 0.25 * theta_atr:
                        seen_pb = True
                        stage = "PULLBACK_HEALTHY"
                        c8 = "PULLBACK_RE_ADVANCE"
                        ce = "POSITIVE_HEALTHY_PULLBACK"
                    elif seen_pb and made_new_ext:
                        stage = "RE_ADVANCE"
                        c8 = "PULLBACK_RE_ADVANCE"
                        ce = "POSITIVE_RE_ADVANCE"
                    else:
                        stage = "ADVANCE"
                        c8 = "SUSTAINED_TREND_ADVANCE"
                        ce = "POSITIVE_TREND"

                bar_ann[p].update(
                    {
                        "wave_id": wid,
                        "wave_direction": wdir,
                        "wave_class": wcls,
                        "posthoc_stage": stage,
                        "census_class_8": c8,
                        "rel_pos_in_wave": round(rel_pos, 6),
                        "posthoc_remaining_bars": rem_bars,
                        "posthoc_future_total_advance_atr": fut_adv,
                        "counterexample_type": ce,
                    }
                )

    clean_waves: List[Dict[str, Any]] = []
    for w in waves:
        rec = {k: v for k, v in w.items() if not k.startswith("_")}
        clean_waves.append(rec)
    return clean_waves, bar_ann


def compute_l_price_b_segment(
    *,
    bar_idxs: np.ndarray,
    close_ts: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    atrs: np.ndarray,
    gap_breaks: np.ndarray,
    valid_ohlcs: np.ndarray,
    cost_2t_price: float,
    horizons: Sequence[int] = HORIZONS_3,
    dc_threshold: float = 1.0,
) -> Dict[int, Dict[str, np.ndarray]]:
    """Compute vectorized L-PRICE-B causal forward outcomes strictly within one segment (< 1577836800)."""
    n = len(closes)
    # Build contiguous valid span length ahead of each index i
    valid_bar = valid_ohlcs.astype(bool) & (~gap_breaks.astype(bool)) & (close_ts < PRE20_CUTOFF_TS)
    contig_ahead = np.zeros(n, dtype=np.int32)
    for i in range(n - 1, -1, -1):
        if not valid_bar[i]:
            contig_ahead[i] = 0
        elif i + 1 < n and valid_bar[i + 1] and int(bar_idxs[i + 1]) == int(bar_idxs[i]) + 1:
            contig_ahead[i] = contig_ahead[i + 1] + 1
        else:
            contig_ahead[i] = 0

    abs_dc = np.zeros(n, dtype=np.float64)
    if n > 1:
        abs_dc[1:] = np.abs(closes[1:] - closes[:-1])
    csum_abs_dc = np.concatenate(([0.0], np.cumsum(abs_dc)))

    out: Dict[int, Dict[str, np.ndarray]] = {}
    for h in horizons:
        mature = (contig_ahead >= h) & valid_bar
        atr_ok = np.isfinite(atrs) & (atrs > 0.0)
        valid_h = mature & atr_ok

        status = np.full(n, "RIGHT_CENSORED", dtype=object)
        status[mature & (~atr_ok)] = "UNKNOWN_MISSING_ATR"
        status[valid_h] = "MATURE"

        mat_ts = np.full(n, -1, dtype=np.int64)
        fwd_net_pos = np.full(n, np.nan, dtype=np.float64)
        fwd_mfe_pos = np.full(n, np.nan, dtype=np.float64)
        fwd_mae_pos = np.full(n, np.nan, dtype=np.float64)
        fwd_net_neg = np.full(n, np.nan, dtype=np.float64)
        fwd_mfe_neg = np.full(n, np.nan, dtype=np.float64)
        fwd_mae_neg = np.full(n, np.nan, dtype=np.float64)
        fwd_er = np.full(n, np.nan, dtype=np.float64)

        cont_pos = np.full(n, -1, dtype=np.int8)
        cont_neg = np.full(n, -1, dtype=np.int8)
        dir_pos = np.full(n, -1, dtype=np.int8)
        dir_neg = np.full(n, -1, dtype=np.int8)
        exh_pos = np.full(n, -1, dtype=np.int8)
        exh_neg = np.full(n, -1, dtype=np.int8)

        idxs = np.nonzero(valid_h)[0]
        if len(idxs) > 0:
            mat_ts[idxs] = close_ts[idxs + h]
            c0 = closes[idxs]
            ch = closes[idxs + h]
            a0 = atrs[idxs]
            diff = ch - c0
            net_p = diff / a0
            net_n = -net_p
            fwd_net_pos[idxs] = net_p
            fwd_net_neg[idxs] = net_n

            # Sliding window max high and min low over [i+1 .. i+h]
            win_h = np.lib.stride_tricks.sliding_window_view(highs, h)
            win_l = np.lib.stride_tricks.sliding_window_view(lows, h)
            max_hi = win_h[idxs + 1].max(axis=1)
            min_lo = win_l[idxs + 1].min(axis=1)

            mfe_p = np.maximum(0.0, (max_hi - c0) / a0)
            mae_p = np.maximum(0.0, (c0 - min_lo) / a0)
            mfe_n = np.maximum(0.0, (c0 - min_lo) / a0)
            mae_n = np.maximum(0.0, (max_hi - c0) / a0)
            fwd_mfe_pos[idxs] = mfe_p
            fwd_mae_pos[idxs] = mae_p
            fwd_mfe_neg[idxs] = mfe_n
            fwd_mae_neg[idxs] = mae_n

            path_len = csum_abs_dc[idxs + h + 1] - csum_abs_dc[idxs + 1]
            with np.errstate(divide="ignore", invalid="ignore"):
                er_vals = np.where(path_len > 0.0, np.abs(diff) / path_len, np.nan)
            fwd_er[idxs] = er_vals

            cost_atr = cost_2t_price / a0
            cont_pos[idxs] = ((net_p >= dc_threshold) & (mae_p < dc_threshold)).astype(np.int8)
            cont_neg[idxs] = ((net_n >= dc_threshold) & (mae_n < dc_threshold)).astype(np.int8)
            dir_pos[idxs] = ((net_p > 0.0) & ((net_p - cost_atr) > 0.0)).astype(np.int8)
            dir_neg[idxs] = ((net_n > 0.0) & ((net_n - cost_atr) > 0.0)).astype(np.int8)
            exh_pos[idxs] = ((net_p <= -0.5 * dc_threshold) | (mae_p >= 1.5 * dc_threshold)).astype(np.int8)
            exh_neg[idxs] = ((net_n <= -0.5 * dc_threshold) | (mae_n >= 1.5 * dc_threshold)).astype(np.int8)

        out[h] = {
            "maturity_status": status,
            "maturity_ts": mat_ts,
            "fwd_net_pos": fwd_net_pos,
            "fwd_mfe_pos": fwd_mfe_pos,
            "fwd_mae_pos": fwd_mae_pos,
            "fwd_net_neg": fwd_net_neg,
            "fwd_mfe_neg": fwd_mfe_neg,
            "fwd_mae_neg": fwd_mae_neg,
            "fwd_er": fwd_er,
            "task_cont_pos": cont_pos,
            "task_cont_neg": cont_neg,
            "task_dir_pos": dir_pos,
            "task_dir_neg": dir_neg,
            "task_exhaust_pos": exh_pos,
            "task_exhaust_neg": exh_neg,
        }
    return out


def brute_force_reference_check(
    *,
    bar_idxs: Sequence[int],
    close_ts: Sequence[int],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    atrs: Sequence[Optional[float]],
    gap_breaks: Sequence[bool],
    valid_ohlcs: Sequence[bool],
    cost_2t_price: float,
    vec_l_price_b: Dict[int, Dict[str, np.ndarray]],
    sample_positions: Sequence[int],
) -> Dict[str, Any]:
    """Independent pure-Python brute-force oracle for Y05/Y06 (<= 1e-12 float, 0 discrete diffs)."""
    n = len(closes)
    max_float_err = 0.0
    discrete_diffs = 0
    checked_points = 0
    mirror_diffs = 0

    for h in HORIZONS_3:
        vb = vec_l_price_b[h]
        for i in sample_positions:
            if i < 0 or i >= n:
                continue
            checked_points += 1
            # Brute-force contiguity check
            is_mature = True
            if i + h >= n:
                is_mature = False
            else:
                for k in range(i, i + h + 1):
                    if (not valid_ohlcs[k]) or gap_breaks[k] or int(close_ts[k]) >= PRE20_CUTOFF_TS:
                        is_mature = False
                        break
                    if k > i and int(bar_idxs[k]) != int(bar_idxs[k - 1]) + 1:
                        is_mature = False
                        break
            a0 = atrs[i]
            a_ok = a0 is not None and math.isfinite(float(a0)) and float(a0) > 0.0
            exp_status = "MATURE" if (is_mature and a_ok) else ("UNKNOWN_MISSING_ATR" if is_mature else "RIGHT_CENSORED")
            if str(vb["maturity_status"][i]) != exp_status:
                discrete_diffs += 1
                continue
            if exp_status != "MATURE":
                continue

            c0 = float(closes[i])
            ch = float(closes[i + h])
            af = float(a0)
            net_p = (ch - c0) / af
            max_hi = max(float(highs[i + j]) for j in range(1, h + 1))
            min_lo = min(float(lows[i + j]) for j in range(1, h + 1))
            mfe_p = max(0.0, (max_hi - c0) / af)
            mae_p = max(0.0, (c0 - min_lo) / af)
            plen = sum(abs(float(closes[i + j]) - float(closes[i + j - 1])) for j in range(1, h + 1))
            er = (abs(ch - c0) / plen) if plen > 0.0 else None

            for act_v, exp_v in (
                (float(vb["fwd_net_pos"][i]), net_p),
                (float(vb["fwd_mfe_pos"][i]), mfe_p),
                (float(vb["fwd_mae_pos"][i]), mae_p),
                (float(vb["fwd_net_neg"][i]), -net_p),
                (float(vb["fwd_mfe_neg"][i]), mae_p),
                (float(vb["fwd_mae_neg"][i]), mfe_p),
            ):
                err = abs(act_v - exp_v)
                if err > max_float_err:
                    max_float_err = err

            # Mirror symmetry identity: neg MFE == pos MAE, neg MAE == pos MFE, neg net == -pos net
            if abs(float(vb["fwd_net_pos"][i]) + float(vb["fwd_net_neg"][i])) > FLOAT_ABS_TOL:
                mirror_diffs += 1
            if abs(float(vb["fwd_mfe_pos"][i]) - float(vb["fwd_mae_neg"][i])) > FLOAT_ABS_TOL:
                mirror_diffs += 1

            act_er = vb["fwd_er"][i]
            if er is None:
                if not np.isnan(act_er):
                    discrete_diffs += 1
            else:
                if np.isnan(act_er):
                    discrete_diffs += 1
                else:
                    err = abs(float(act_er) - er)
                    if err > max_float_err:
                        max_float_err = err

            exp_cont_p = 1 if (net_p >= 1.0 and mae_p < 1.0) else 0
            exp_dir_p = 1 if (net_p > 0.0 and (net_p - cost_2t_price / af) > 0.0) else 0
            if int(vb["task_cont_pos"][i]) != exp_cont_p or int(vb["task_dir_pos"][i]) != exp_dir_p:
                discrete_diffs += 1

    return {
        "checked_points": checked_points,
        "max_float_diff": float(max_float_err),
        "discrete_diffs": int(discrete_diffs),
        "mirror_diffs": int(mirror_diffs),
        "passed": (max_float_err <= FLOAT_ABS_TOL) and (discrete_diffs == 0) and (mirror_diffs == 0),
    }


def build_all_price_waves_and_outcomes(
    bar_df: Any,
    static_cost_table: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute Table 1 (natural_wave_index), Table 2 (lifecycle_annotation), and L-PRICE-B arrays."""
    all_waves: List[Dict[str, Any]] = []
    all_bar_ann: List[Dict[str, Any]] = []
    n_total = len(bar_df)

    # Pre-allocate global L-PRICE-B arrays aligned to bar_df row order
    l_price_b: Dict[int, Dict[str, np.ndarray]] = {}
    for h in HORIZONS_3:
        l_price_b[h] = {
            "maturity_status": np.full(n_total, "RIGHT_CENSORED", dtype=object),
            "maturity_ts": np.full(n_total, -1, dtype=np.int64),
            "fwd_net_pos": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_mfe_pos": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_mae_pos": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_net_neg": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_mfe_neg": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_mae_neg": np.full(n_total, np.nan, dtype=np.float64),
            "fwd_er": np.full(n_total, np.nan, dtype=np.float64),
            "task_cont_pos": np.full(n_total, -1, dtype=np.int8),
            "task_cont_neg": np.full(n_total, -1, dtype=np.int8),
            "task_dir_pos": np.full(n_total, -1, dtype=np.int8),
            "task_dir_neg": np.full(n_total, -1, dtype=np.int8),
            "task_exhaust_pos": np.full(n_total, -1, dtype=np.int8),
            "task_exhaust_neg": np.full(n_total, -1, dtype=np.int8),
        }

    # Brute-force reference audit across first 12 segments
    bf_max_err = 0.0
    bf_disc = 0
    bf_mirror = 0
    bf_checked = 0
    seg_idx_counter = 0

    for (sym, cid, sid), grp in bar_df.groupby(["symbol", "contract_id", "segment_id"], sort=True):
        pos_arr = grp.index.to_numpy()
        b_ids = grp["bar_id"].tolist()
        b_idxs = grp["bar_idx_in_segment"].to_numpy(dtype=np.int64)
        c_ts = grp["close_ts"].to_numpy(dtype=np.int64)
        yrs = grp["year"].to_numpy(dtype=np.int32)
        highs = grp["high_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        lows = grp["low_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        closes = grp["close_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        atrs = grp["atr60_raw"].to_numpy(dtype=np.float64)
        gaps = grp["gap_break"].to_numpy(dtype=bool)
        valids = grp["valid_ohlc"].to_numpy(dtype=bool)

        atr_list = [None if (not np.isfinite(x) or x <= 0.0) else float(x) for x in atrs]
        seg_waves, seg_ann = detect_l_price_a_segment(
            symbol=str(sym),
            contract_id=str(cid),
            segment_id=str(sid),
            bar_ids=b_ids,
            bar_idxs=b_idxs.tolist(),
            close_ts=c_ts.tolist(),
            years=yrs.tolist(),
            closes=closes.tolist(),
            atrs=atr_list,
            gap_breaks=gaps.tolist(),
            valid_ohlcs=valids.tolist(),
            theta_atr=1.0,
            atr_scale_name="atr60_raw",
        )
        all_waves.extend(seg_waves)
        all_bar_ann.extend(seg_ann)

        cmeta = static_cost_table[str(sym)]
        cost_2t_price = (2.0 + float(cmeta["fee_max_ticks"]) * float(cmeta["fee_buffer_mult"])) * float(cmeta["tick"])
        seg_b = compute_l_price_b_segment(
            bar_idxs=b_idxs,
            close_ts=c_ts,
            highs=highs,
            lows=lows,
            closes=closes,
            atrs=atrs,
            gap_breaks=gaps,
            valid_ohlcs=valids,
            cost_2t_price=cost_2t_price,
            horizons=HORIZONS_3,
            dc_threshold=1.0,
        )
        for h in HORIZONS_3:
            for k, arr in seg_b[h].items():
                l_price_b[h][k][pos_arr] = arr

        if seg_idx_counter < 12:
            step = max(1, len(closes) // 25)
            sample_pos = list(range(0, len(closes), step))[:25]
            if len(closes) > 1:
                sample_pos.append(len(closes) - 1)
            bf = brute_force_reference_check(
                bar_idxs=b_idxs.tolist(),
                close_ts=c_ts.tolist(),
                highs=highs.tolist(),
                lows=lows.tolist(),
                closes=closes.tolist(),
                atrs=atr_list,
                gap_breaks=gaps.tolist(),
                valid_ohlcs=valids.tolist(),
                cost_2t_price=cost_2t_price,
                vec_l_price_b=seg_b,
                sample_positions=sample_pos,
            )
            bf_max_err = max(bf_max_err, bf["max_float_diff"])
            bf_disc += bf["discrete_diffs"]
            bf_mirror += bf["mirror_diffs"]
            bf_checked += bf["checked_points"]
        seg_idx_counter += 1

    # Verify mirror symmetry of L-PRICE-A on a synthetic exact inverted price path
    synth_c = [100.0, 100.5, 101.2, 102.0, 101.6, 102.5, 101.3, 100.8, 101.9, 100.5, 99.0, 100.2, 101.5]
    synth_inv = [200.0 - x for x in synth_c]
    s_idx = list(range(len(synth_c)))
    s_ts = [1500000000 + 1800 * i for i in s_idx]
    s_yr = [2017] * len(synth_c)
    s_atr = [1.0] * len(synth_c)
    w_pos, _ = detect_l_price_a_segment(
        symbol="SYNTH", contract_id="S1", segment_id="SEG_SYNTH",
        bar_ids=[f"B{i}" for i in s_idx], bar_idxs=s_idx, close_ts=s_ts, years=s_yr,
        closes=synth_c, atrs=s_atr, gap_breaks=[False] * len(synth_c), valid_ohlcs=[True] * len(synth_c),
    )
    w_neg, _ = detect_l_price_a_segment(
        symbol="SYNTH", contract_id="S1", segment_id="SEG_SYNTH",
        bar_ids=[f"B{i}" for i in s_idx], bar_idxs=s_idx, close_ts=s_ts, years=s_yr,
        closes=synth_inv, atrs=s_atr, gap_breaks=[False] * len(synth_c), valid_ohlcs=[True] * len(synth_c),
    )
    l_price_a_mirror_diffs = 0
    if len(w_pos) != len(w_neg):
        l_price_a_mirror_diffs += abs(len(w_pos) - len(w_neg)) + 1
    else:
        for wp, wn in zip(w_pos, w_neg):
            if (
                wp["direction"] != -wn["direction"]
                or wp["start_bar_idx"] != wn["start_bar_idx"]
                or wp["end_bar_idx"] != wn["end_bar_idx"]
                or wp["end_confirmed_bar_idx"] != wn["end_confirmed_bar_idx"]
                or wp["wave_class"] != wn["wave_class"]
            ):
                l_price_a_mirror_diffs += 1

    # Validate census_class_8 membership
    invalid_c8 = sum(1 for r in all_bar_ann if r["census_class_8"] not in CENSUS_CLASSES_8)

    return {
        "wave_rows": all_waves,
        "bar_annotation_rows": all_bar_ann,
        "l_price_b": l_price_b,
        "reference_audit": {
            "l_price_b_checked_points": bf_checked,
            "l_price_b_max_float_diff": bf_max_err,
            "l_price_b_discrete_diffs": bf_disc,
            "l_price_b_mirror_diffs": bf_mirror,
            "l_price_a_mirror_diffs": l_price_a_mirror_diffs,
            "invalid_census_class_8_count": invalid_c8,
            "passed": (
                bf_max_err <= FLOAT_ABS_TOL
                and bf_disc == 0
                and bf_mirror == 0
                and l_price_a_mirror_diffs == 0
                and invalid_c8 == 0
            ),
        },
    }
