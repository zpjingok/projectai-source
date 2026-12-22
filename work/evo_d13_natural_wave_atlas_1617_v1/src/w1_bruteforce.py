"""Independent slow brute-force interval-scanning verifier (§8.2).

MUST NOT import or share state-machine implementation with w1_dc.py.
Determines extremes and confirmation bars strictly via explicit interval scans.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np


def _latest_argmax(arr: np.ndarray) -> int:
    """Return latest index attaining maximum in non-empty 1D array."""
    rev_idx = int(np.argmax(arr[::-1]))
    return int(len(arr) - 1 - rev_idx)


def _latest_argmin(arr: np.ndarray) -> int:
    """Return latest index attaining minimum in non-empty 1D array."""
    rev_idx = int(np.argmin(arr[::-1]))
    return int(len(arr) - 1 - rev_idx)


def brute_force_max_dd_atr(c_int: np.ndarray, a: int, d: int, direction: int, v_num_a: int, v_den: int) -> float:
    """Direct explicit pairwise definition max_{A <= i <= j <= D} (X_i - X_j) / V_A."""
    x = direction * c_int[a : d + 1]
    m = len(x)
    # Explicit prefix max scan independent of descriptor code
    best_drop = 0
    for j in range(m):
        # Explicit scan over all i <= j
        peak_i = int(np.max(x[: j + 1]))
        drop = peak_i - int(x[j])
        if drop > best_drop:
            best_drop = drop
    return (float(best_drop) * float(v_den)) / float(v_num_a)


def brute_force_scan_dc(
    c_int: np.ndarray,
    v_num: np.ndarray,
    v_den: int,
    theta_2x: int,
) -> Tuple[List[Dict], bool]:
    """Independent interval-scanning DC reference implementation.

    At every candidate confirmation bar t, recomputes the extreme from scratch over
    the full open-closed interval (anchor, t] instead of maintaining running state.
    """
    n = len(c_int)
    if n < 2:
        return [], True

    scale_2den = 2 * int(v_den)
    th2 = int(theta_2x)

    # Step 1: Explicit prefix scan to find first initialization confirmation bar t0
    init_found = False
    cur_dir = 0
    anchor = -1
    anchor_conf = -1

    for t in range(1, n):
        prefix = c_int[:t]
        h_idx = _latest_argmax(prefix)
        l_idx = _latest_argmin(prefix)
        ct = int(c_int[t])
        d_down = int(c_int[h_idx]) - ct
        d_up = ct - int(c_int[l_idx])
        vh = int(v_num[h_idx])
        vl = int(v_num[l_idx])
        trig_down = (d_down > 0) and (d_down * scale_2den >= th2 * vh)
        trig_up = (d_up > 0) and (d_up * scale_2den >= th2 * vl)
        if not (trig_down or trig_up):
            continue
        if trig_down and trig_up:
            if d_down * vl > d_up * vh:
                pick_down = True
            elif d_up * vh > d_down * vl:
                pick_down = False
            else:
                pick_down = h_idx < l_idx
        else:
            pick_down = trig_down
        cur_dir = -1 if pick_down else 1
        anchor = h_idx if pick_down else l_idx
        anchor_conf = t
        init_found = True
        break

    if not init_found:
        return [], True

    # Step 2: Iterative explicit interval scanning from (anchor, cur_dir, anchor_conf)
    results: List[Dict] = []
    first_wave = True

    while True:
        confirmed_t = -1
        confirmed_ext = -1

        for t in range(anchor_conf + 1, n):
            window = c_int[anchor + 1 : t + 1]
            if cur_dir == 1:
                ext_idx = anchor + 1 + _latest_argmax(window)
                diff = int(c_int[ext_idx]) - int(c_int[t])
            else:
                ext_idx = anchor + 1 + _latest_argmin(window)
                diff = int(c_int[t]) - int(c_int[ext_idx])
            if diff > 0 and diff * scale_2den >= th2 * int(v_num[ext_idx]):
                confirmed_ext = ext_idx
                confirmed_t = t
                break

        if confirmed_t != -1:
            cens = "LEFT_CENSORED" if first_wave else "UNCENSORED"
            amp = (float(cur_dir * (int(c_int[confirmed_ext]) - int(c_int[anchor]))) * float(v_den)) / float(v_num[anchor])
            mdd = brute_force_max_dd_atr(c_int, anchor, confirmed_ext, cur_dir, int(v_num[anchor]), v_den)
            results.append({
                "direction": cur_dir,
                "start_extreme_at": anchor,
                "start_confirmed_at": anchor_conf,
                "end_extreme_at": confirmed_ext,
                "end_confirmed_at": confirmed_t,
                "duration": confirmed_ext - anchor,
                "amplitude": amp,
                "max_drawdown": mdd,
                "censoring_status": cens,
            })
            first_wave = False
            anchor = confirmed_ext
            anchor_conf = confirmed_t
            cur_dir = -cur_dir
        else:
            # Right-censored final wave over (anchor, n-1]
            rem = c_int[anchor + 1 : n]
            ext_idx = anchor + 1 + (_latest_argmax(rem) if cur_dir == 1 else _latest_argmin(rem))
            cens = "LEFT_AND_RIGHT_CENSORED" if first_wave else "RIGHT_CENSORED"
            amp = (float(cur_dir * (int(c_int[ext_idx]) - int(c_int[anchor]))) * float(v_den)) / float(v_num[anchor])
            mdd = brute_force_max_dd_atr(c_int, anchor, ext_idx, cur_dir, int(v_num[anchor]), v_den)
            results.append({
                "direction": cur_dir,
                "start_extreme_at": anchor,
                "start_confirmed_at": anchor_conf,
                "end_extreme_at": ext_idx,
                "end_confirmed_at": -1,
                "duration": ext_idx - anchor,
                "amplitude": amp,
                "max_drawdown": mdd,
                "censoring_status": cens,
            })
            break

    return results, False
