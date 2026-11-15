#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 102: H-25 Expanded Carrier Ladder [(5,10), (10,20), (20,35), (35,50), (50,60)]
+ Modularized 6-Filter Feature Pool for Layer ① (`s_curve_detector_v2_1_h25.py`).

Strictly causal (uses only bars <= J, zero future leakage).
Does NOT modify `s_curve_detector_v2_frozen.py` (`cc1851520002`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd

FIXED3_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35))
H25_FIVE_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 50), (50, 60))
ALL_SEVEN_PAIRS: Tuple[Tuple[int, int], ...] = ((3, 5), (5, 10), (10, 20), (20, 35), (35, 50), (50, 60), (60, 120))
NEXT_SLOW_MA: Dict[int, int] = {5: 10, 10: 20, 20: 35, 35: 50, 50: 60, 60: 120}


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan, dtype=float)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1 :] = (cs[n:] - cs[:-n]) / float(n)
    return out


def prepare_chart_arrays(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Prepare causal OHLC, ATR14(prev), and MAs for all candidate periods."""
    bars_sorted = sorted(bars, key=lambda b: int(b["time"]))
    t = np.array([int(b["time"]) for b in bars_sorted], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars_sorted], dtype=float)
    h = np.array([float(b["high"]) for b in bars_sorted], dtype=float)
    l = np.array([float(b["low"]) for b in bars_sorted], dtype=float)
    c = np.array([float(b["close"]) for b in bars_sorted], dtype=float)
    n = len(c)
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    if n > 0:
        tr[0] = h[0] - l[0]
    atr14 = sma(tr, 14)
    atr_prev = np.r_[np.nan, atr14[:-1]]
    # Fallback for bar 14 where atr_prev is NaN but atr14 is finite
    atr_eff = np.where(np.isfinite(atr_prev) & (atr_prev > 0), atr_prev, atr14)
    mas = {p: sma(c, p) for p in (3, 5, 10, 20, 35, 50, 60, 120)}
    return {
        "bars": bars_sorted,
        "n": n,
        "t": t,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "atr": atr14,
        "atr14": atr14,
        "atr_prev": atr_prev,
        "atr_eff": atr_eff,
        "ma": mas,
    }


def scan_pair_simple5(
    ch: Dict[str, Any],
    f: int,
    s: int,
    side: int,
    scale_mode: str = "sqrt_s",
    win_mode: str = "fixed",
    k_contract: float = 0.60,
    p_base: float = 0.65,
    p_sigma: float = 1.0,
) -> Dict[str, np.ndarray]:
    """
    Scan a single MA pair (f, s) across all bars for the 5-parameter S-trend skeleton:
      1. Episode of g = side * (MA_f - MA_s) / ATR > 0 (uncrossed since cross tc);
      2. Bulge peak >= threshold (scaled by scale_mode: 'sigma', 'sqrt_s', or 'atr065');
      3. Pullback contraction: trough <= k_contract * peak;
      4. Slow MA non-retreat: side * (MA_s[i] - MA_s[i - slope_lag]) >= 0;
      5. Fast-slow gap hooks back up on bar i: g[i] > g[i - 1], with trough within hook window.

    Single-variable switches:
      - scale_mode:
          'sigma'  : peak >= p_sigma * rolling_std_250(g)  (Run 101 baseline)
          'sqrt_s' : peak >= p_base * sqrt(s / 10.0)       (Idea #16 analytical scaling, zero 250-bar warmup loss)
          'atr065' : peak >= p_base                        (Fixed ATR threshold)
      - win_mode:
          'fixed'   : h_hook = 3, slope_lag = 3 (Run 101 fixed window)
          'scaled_f': h_hook = max(3, int(round(0.25 * f))), max_pullback = max(8, int(round(0.70 * f))),
                      allowing deeper/longer Stage-2 consolidation on slower pairs (e.g. f=35 -> 24 bars).
    Returns dict with boolean array 'fire', 'in_uncrossed', 'trough_ok', and integer array 'tc_idx', 'peak_idx', 'trough_idx'.
    """
    n = ch["n"]
    atr_used = ch["atr_prev"] if scale_mode == "sigma" else ch["atr_eff"]
    with np.errstate(invalid="ignore", divide="ignore"):
        r = side * (ch["ma"][f] - ch["ma"][s]) / atr_used
    r[~np.isfinite(r)] = np.nan

    sigma = None
    if scale_mode == "sigma":
        sigma = pd.Series(r).rolling(250, min_periods=60).std().shift(1).to_numpy()

    slow = side * ch["ma"][s]
    fast = side * ch["ma"][f]

    if win_mode == "scaled_f":
        h_hook = max(3, int(round(0.25 * f)))
        max_pb = max(12, int(round(0.75 * f)))
        slope_lag = max(2, min(5, f // 5))
    else:
        h_hook = 3
        max_pb = 999999
        slope_lag = 3

    scale_factor = float(np.sqrt(s / 10.0)) if scale_mode == "sqrt_s" else 1.0
    p_thr = p_base * scale_factor

    fire = np.zeros(n, dtype=bool)
    in_uncrossed = np.zeros(n, dtype=bool)
    contracting_unbroken = np.zeros(n, dtype=bool)
    tc_arr = np.full(n, -1, dtype=int)
    pk_arr = np.full(n, -1, dtype=int)
    tr_arr = np.full(n, -1, dtype=int)

    in_ep = False
    tc_i = 0
    peak = trough = 0.0
    pk_i = tr_i = 0

    for i in range(n):
        ri = r[i]
        if not (ri > 0):
            in_ep = False
            continue
        in_uncrossed[i] = True
        if not in_ep:
            in_ep = True
            tc_i = i
            peak = trough = ri
            pk_i = tr_i = i
            tc_arr[i], pk_arr[i], tr_arr[i] = tc_i, pk_i, tr_i
            continue

        # Check peak threshold
        if scale_mode == "sigma":
            sg = sigma[i]
            peak_ok = bool(sg == sg and peak >= p_sigma * sg)
        else:
            peak_ok = bool(peak >= p_thr)

        slow_ok = bool(i >= slope_lag and slow[i] >= slow[i - slope_lag])
        pb_len = i - pk_i

        # Is this pair currently in an unbroken Stage-2 pullback/contraction with slow MA holding?
        if peak_ok and slow_ok and (ri <= 0.85 * peak or trough <= k_contract * peak) and pb_len <= max_pb:
            contracting_unbroken[i] = True

        # Check hook trigger on bar i (using peak/trough up to i-1)
        hook_up = bool(ri > r[i - 1]) or (
            win_mode == "scaled_f"
            and i >= 2
            and (fast[i] - fast[i - 1]) > (fast[i - 1] - fast[i - 2])
            and (fast[i] - fast[i - 1]) > -0.02 * atr_used[i]
        )
        if (
            peak_ok
            and trough <= k_contract * peak
            and tr_i >= i - h_hook
            and pb_len <= max_pb
            and hook_up
            and slow_ok
        ):
            fire[i] = True

        if ri > peak:
            peak = trough = ri
            pk_i = tr_i = i
        elif ri < trough:
            trough = ri
            tr_i = i

        tc_arr[i], pk_arr[i], tr_arr[i] = tc_i, pk_i, tr_i

    return {
        "fire": fire,
        "r": r,
        "in_uncrossed": in_uncrossed,
        "contracting_unbroken": contracting_unbroken,
        "tc_idx": tc_arr,
        "pk_idx": pk_arr,
        "tr_idx": tr_arr,
    }


def select_shallowest_uncrossed_fires(
    pair_scans: Dict[Tuple[int, int], Dict[str, np.ndarray]],
    pairs: Sequence[Tuple[int, int]] = H25_FIVE_PAIRS,
) -> np.ndarray:
    """
    Characterization B (H-25 primary):
    At each bar i, walk from fastest to slowest pair in `pairs`:
    find the FIRST (shallowest) pair whose `in_uncrossed[i]` is True AND whose faster pairs have all
    crossed (`not in_uncrossed[i]`) or whose own `contracting_unbroken[i]` is active; only accept a fire
    from the shallowest uncrossed contracting pair (avoiding redundant fires across multiple slow pairs).
    """
    n = len(next(iter(pair_scans.values()))["fire"])
    out = np.zeros(n, dtype=bool)
    for i in range(n):
        # Find shallowest pair that has a valid fire where faster pairs are either crossed or not firing
        for idx_p, p in enumerate(pairs):
            if pair_scans[p]["fire"][i]:
                # Check if a faster pair already fired on bar i
                faster_fired = any(pair_scans[pairs[k]]["fire"][i] for k in range(idx_p))
                # For slow pairs (35,50) or (50,60), only allow them as active carrier when at least one
                # faster pair (5,10) or (10,20) has recrossed or pinched deeply (g <= 0.25) during the pullback
                if p[0] >= 35:
                    tr_i = int(pair_scans[p]["tr_idx"][i])
                    pk_i = int(pair_scans[p]["pk_idx"][i])
                    lo_w = max(0, pk_i if pk_i >= 0 else i - 15)
                    fast_broken = False
                    for fp in ((5, 10), (10, 20), (20, 35)):
                        if fp[0] < p[0] and fp in pair_scans:
                            r_sub = pair_scans[fp]["r"][lo_w : i + 1]
                            valid_r = r_sub[np.isfinite(r_sub)]
                            if len(valid_r) == 0 or float(np.min(valid_r)) <= 0.15:
                                fast_broken = True
                                break
                    if not fast_broken:
                        continue
                if not faster_fired:
                    out[i] = True
                    break
    return out


def evaluate_6_filter_modules_at_bar(
    ch: Dict[str, Any],
    scan_p: Dict[str, np.ndarray],
    f: int,
    s: int,
    side: int,
    J: int,
    kbar_mod: Any = None,
) -> Dict[str, bool]:
    """
    Evaluate the 6 pluggable Layer-① filter modules at a candidate bar J where the base S skeleton fired:
      - M1_PerpAngle   : Visual normal prominence perp_px >= 18.0 and open/close wedge angles >= 14.0°
      - M2_StartPinch  : Start bar tc MA dispersion <= 1.50 ATR (adaptive to available MAs at tc)
      - M3_Stage1Clean : Stage 1 single-peak zero-sawtooth (no step where dg < -0.05 ATR)
      - M4_SlowNoDecel : Slow MA speed in Stage 2 >= 0.85 * Stage 1 mean speed and no mid-drop > 0.10 ATR
      - M5_Stage2Smooth: Stage 2 no MA5/MA10 downward cap (C[J] >= MA10[J] and sl5 >= -0.15) & no deep V-kink
      - M6_GoodK_v22   : Bar J (or J-1) passes frozen H-22 v2.2 single entry K or H-23 v2.2 multi entry K
    """
    tc = int(scan_p["tc_idx"][J])
    tp = int(scan_p["pk_idx"][J])
    tr = int(scan_p["tr_idx"][J])
    if tc < 0 or tp <= tc or J <= tp:
        return {k: False for k in ("M1_PerpAngle", "M2_StartPinch", "M3_Stage1Clean", "M4_SlowNoDecel", "M5_Stage2Smooth", "M6_GoodK_v22")}

    at = float(ch["atr_eff"][J])
    if not np.isfinite(at) or at <= 0:
        at = 1e-6

    mf = ch["ma"][f]
    ms = ch["ma"][s]
    r = scan_p["r"]

    # M1: Visual normal prominence & wedge angles on [J-71 .. J]
    i0 = max(0, J - 71)
    lo = float(np.min(ch["l"][i0 : J + 1]))
    hi = float(np.max(ch["h"][i0 : J + 1]))
    for m_p, arr in ch["ma"].items():
        sub = arr[i0 : J + 1]
        fin = sub[np.isfinite(sub)]
        if len(fin) > 0:
            lo = min(lo, float(np.min(fin)))
            hi = max(hi, float(np.max(fin)))
    dy = 318.0 / max(hi - lo, 1e-9)
    dx = 852.0 / 72.0
    dt1 = max(1, tp - tc)
    dt2 = max(1, J - tp)
    deg_f1 = float(np.degrees(np.arctan2(side * (mf[tp] - mf[tc]) * dy, dt1 * dx)))
    deg_s1 = float(np.degrees(np.arctan2(side * (ms[tp] - ms[tc]) * dy, dt1 * dx)))
    deg_f2 = float(np.degrees(np.arctan2(side * (mf[tr] - mf[tp]) * dy, max(1, tr - tp) * dx)))
    deg_s2 = float(np.degrees(np.arctan2(side * (ms[tr] - ms[tp]) * dy, max(1, tr - tp) * dx)))
    wedge_open = deg_f1 - deg_s1
    wedge_close = deg_s2 - deg_f2
    dx_b = max(1, tr - tc) * dx
    dy_b = abs(float(ms[tr] - ms[tc])) * dy
    cos_th = dx_b / max(float(np.hypot(dx_b, dy_b)), 1e-9)
    g_px = np.array([side * float(mf[t] - ms[t]) * dy for t in range(tc, tr + 1)])
    if len(g_px) >= 2 and np.all(np.isfinite(g_px)):
        base_px = np.linspace(g_px[0], g_px[-1], len(g_px))
        perp_px = float(np.max(g_px - base_px) * cos_th)
    else:
        perp_px = 0.0
    m1_ok = bool(perp_px >= 18.0 and wedge_open >= 14.0 and wedge_close >= 13.0)

    # M2: Start pinch at tc (adaptive to available MAs so short-history 2d charts are not penalized)
    avail_tc = [float(ch["ma"][p][tc]) for p in (f, s, min(60, NEXT_SLOW_MA.get(s, s))) if p in ch["ma"] and np.isfinite(ch["ma"][p][tc])]
    if len(avail_tc) >= 2:
        tc_disp = (max(avail_tc) - min(avail_tc)) / max(float(ch["atr_eff"][tc]), 1e-6)
        m2_ok = bool(tc_disp <= 1.50 * np.sqrt(s / 10.0))
    else:
        m2_ok = True

    # M3: Stage 1 clean single-peak climb (no step drop < -0.05 ATR)
    r_s1 = r[tc : tp + 1]
    dr_s1 = np.diff(r_s1) if len(r_s1) >= 2 else np.array([0.0])
    m3_ok = bool(np.all(np.isfinite(dr_s1)) and float(np.min(dr_s1)) >= -0.05 * np.sqrt(s / 10.0))

    # M4: Slow MA non-deceleration in Stage 2
    vs_all = side * np.diff(ms[max(0, tc - 1) : J + 1]) / at
    s1_len = max(1, tp - tc)
    vs_s1 = vs_all[:s1_len]
    vs_s2 = vs_all[s1_len:] if len(vs_all) > s1_len else vs_all[-1:]
    vs1_mean = float(np.mean(vs_s1)) if len(vs_s1) > 0 else 0.0
    vs2_mean = float(np.mean(vs_s2)) if len(vs_s2) > 0 else 0.0
    s2_drop = float(np.max(np.maximum.accumulate(vs_s2) - vs_s2)) if len(vs_s2) > 0 else 0.0
    m4_ok = bool(vs2_mean >= 0.85 * vs1_mean and s2_drop <= 0.10 and float(vs_all[-1]) > 0.01)

    # M5: Stage 2 smooth & no MA5/MA10 downward cap at J
    m5 = ch["ma"][5]
    m10 = ch["ma"][10]
    sl5_1 = float(side * (m5[J] - m5[J - 1]) / at) if J >= 1 and np.isfinite(m5[J]) and np.isfinite(m5[J - 1]) else 0.0
    c_m10 = float(side * (ch["c"][J] - m10[J]) / at) if np.isfinite(m10[J]) else 0.0
    vf_s2 = side * np.diff(mf[tp : J + 1]) / at
    dvf_s2 = np.diff(vf_s2) if len(vf_s2) >= 2 else np.array([0.0])
    max_dvf2 = float(np.max(np.abs(dvf_s2))) if len(dvf_s2) > 0 else 0.0
    m5_ok = bool(sl5_1 >= -0.15 and c_m10 >= -0.05 and max_dvf2 <= 0.60)

    # M6: Frozen H-22 / H-23 v2.2 good K trigger at J
    m6_ok = False
    if kbar_mod is not None:
        r22 = kbar_mod.recognize_single_entry_k(
            ch, J, side,
            **kbar_mod.FINAL_FROZEN_SINGLE_KWARGS,
            fast_ma_period=f,
            return_features_on_fail=False,
        )
        r23 = kbar_mod.recognize_multi_entry_k(
            ch, J, side,
            box_len=4,
            **kbar_mod.FINAL_FROZEN_MULTI_KWARGS,
            fast_ma_period=f,
            return_features_on_fail=False,
        )
        m6_ok = bool(r22["passed"] or r23["passed"])

    return {
        "M1_PerpAngle": m1_ok,
        "M2_StartPinch": m2_ok,
        "M3_Stage1Clean": m3_ok,
        "M4_SlowNoDecel": m4_ok,
        "M5_Stage2Smooth": m5_ok,
        "M6_GoodK_v22": m6_ok,
    }


def compute_h25_cluster_stop(
    ch: Dict[str, Any],
    f: int,
    s: int,
    side: int,
    tp: int,
    J: int,
    buffer_atr: float = 0.15,
) -> Dict[str, float]:
    """
    Compute both:
      - `stop_box_atr`: traditional pullback box extreme stop |C[J] - extreme(tp..J)| / ATR + 0.10
      - `stop_cluster_atr`: H-25 slow carrier cluster outer edge stop:
        SL_cluster = min(Low_box, MA_s[J], MA_{s_next}[J]) - buffer_atr * ATR (long; mirrored for short).
    """
    at = float(ch["atr_eff"][J])
    if not np.isfinite(at) or at <= 0:
        at = 1e-6
    lo_idx = max(0, min(tp, J - 2))
    s_next = NEXT_SLOW_MA.get(s, s)
    c_J = float(ch["c"][J])
    ms_J = float(ch["ma"][s][J]) if np.isfinite(ch["ma"][s][J]) else c_J
    msn_J = float(ch["ma"][s_next][J]) if (s_next in ch["ma"] and np.isfinite(ch["ma"][s_next][J])) else ms_J

    if side == 1:
        box_ext = float(np.min(ch["l"][lo_idx : J + 1]))
        sl_box = box_ext - 0.10 * at
        sl_cluster = min(box_ext, ms_J, msn_J) - buffer_atr * at
        dist_box = (c_J - sl_box) / at
        dist_cluster = (c_J - sl_cluster) / at
    else:
        box_ext = float(np.max(ch["h"][lo_idx : J + 1]))
        sl_box = box_ext + 0.10 * at
        sl_cluster = max(box_ext, ms_J, msn_J) + buffer_atr * at
        dist_box = (sl_box - c_J) / at
        dist_cluster = (sl_cluster - c_J) / at

    return {
        "sl_box_price": round(sl_box, 2),
        "sl_cluster_price": round(sl_cluster, 2),
        "dist_box_atr": round(float(dist_box), 3),
        "dist_cluster_atr": round(float(dist_cluster), 3),
        "extra_buffer_atr": round(float(dist_cluster - dist_box), 3),
    }


def compute_h27_uncrossed_features(
    ch: Dict[str, Any],
    J: int,
    side: int,
    age_threshold: int = 20,
) -> Dict[str, Any]:
    """
    Compute H-27 (fastest uncrossed pair + age + pullback count k) at bar J:
      - Ladder: (3,5), (5,10), (10,20), (20,35), (35,50), (50,60), (60,120)
      - `ages`: dict of pair -> consecutive bars up to J where side * (MA_f - MA_s) > 0
      - `n_uncrossed_ge_N`: number of pairs with age >= age_threshold
      - `fastest_uncrossed_pair`: fastest pair with age >= age_threshold (or None)
      - `fastest_age`: age of that fastest pair
      - `pullback_count_k`: number of distinct fast-pair (5,10) pullbacks/contractions completed inside the current
        active slow carrier episode.
      - `h27_layers`: 2-parameter layer mapping (1 / 2 / 3 layers).
    """
    ages: Dict[str, int] = {}
    uncrossed_ge_n: List[Tuple[int, int, int]] = []
    for f, s in ALL_SEVEN_PAIRS:
        mf = ch["ma"][f]
        ms = ch["ma"][s]
        age = 0
        for t in range(J, -1, -1):
            if not (np.isfinite(mf[t]) and np.isfinite(ms[t])):
                break
            if side * (mf[t] - ms[t]) > 0:
                age += 1
            else:
                break
        key = f"{f}/{s}"
        ages[key] = age
        if age >= age_threshold:
            uncrossed_ge_n.append((f, s, age))

    n_ge = len(uncrossed_ge_n)
    if n_ge > 0:
        fastest_f, fastest_s, fastest_age = uncrossed_ge_n[0]
        fastest_pair = f"{fastest_f}/{fastest_s}"
    else:
        fastest_f, fastest_s, fastest_age = None, None, 0
        fastest_pair = None

    # Count how many pullbacks k of (5,10) have occurred during the longest slow carrier episode (e.g. max age among >=20/35)
    slow_ages = [ages[k] for k in ("10/20", "20/35", "35/50", "50/60") if ages[k] > 0]
    carrier_span = max(slow_ages) if slow_ages else ages.get("5/10", 0)
    t_start = max(1, J - carrier_span + 1)
    r5_10 = side * (ch["ma"][5] - ch["ma"][10]) / np.maximum(ch["atr_eff"], 1e-6)
    pb_count = 0
    in_dip = False
    run_peak = 0.0
    for t in range(t_start, J + 1):
        val = float(r5_10[t]) if np.isfinite(r5_10[t]) else 0.0
        if val > run_peak:
            run_peak = val
            if in_dip and val >= 0.75 * run_peak:
                in_dip = False
        elif run_peak >= 0.40 and val <= 0.55 * run_peak and not in_dip:
            in_dip = True
            pb_count += 1

    # 2-parameter layer mapping:
    # 3 layers: >= 4 pairs with age >= N and fastest pair <= 20/35
    # 2 layers: 2 or 3 pairs with age >= N
    # 1 layer : 0 or 1 pair with age >= N
    if n_ge >= 4 and fastest_f is not None and fastest_f <= 20:
        h27_layers = 3
    elif n_ge >= 2:
        h27_layers = 2
    else:
        h27_layers = 1

    # Continuous composite rank score for Spearman correlation:
    h27_score = n_ge * 100.0 + (fastest_age if fastest_age else max(ages.values(), default=0))

    return {
        "age_threshold": age_threshold,
        "ages": ages,
        "n_uncrossed_ge_N": n_ge,
        "fastest_uncrossed_pair": fastest_pair,
        "fastest_age": fastest_age,
        "carrier_span": carrier_span,
        "pullback_count_k": max(1, pb_count),
        "h27_layers": h27_layers,
        "h27_score": round(h27_score, 2),
    }
