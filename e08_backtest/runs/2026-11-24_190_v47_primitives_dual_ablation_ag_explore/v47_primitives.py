#!/usr/bin/env python3
"""
Standalone Causal V4.7 Morphological Primitives (P1..P4) for Run 190 Ablation
==============================================================================
Strictly causal (uses bars <= j only), affine-mirror exact (uses causal p0 = closes[0]
origin shift + local-anchor sliding windows), and O(N) vectorized precomputation.

Fixes the 5-10-20 `U == F` collision present in `s_relay_post_scorer.py` by setting
`p_u = max(3, f // 2)` (`5` for f=10, `3` for f=5), guaranteeing `p_u < f`.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


DEFAULT_PRIM_PERIODS: Tuple[int, ...] = (3, 5, 10, 20)


def _causal_sma_shifted(arr: np.ndarray, period: int) -> np.ndarray:
    """Sliding-window SMA free of prefix-sum drift and bit-exact under sign negation."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    p = int(period)
    if p <= 0 or n < p:
        return out
    win = sliding_window_view(arr, p)
    p_win = win[:, :1]
    out[p - 1 :] = p_win[:, 0] + np.mean(win - p_win, axis=1)
    return out


def _causal_ma_diff_shifted(c_s: np.ndarray, period: int) -> np.ndarray:
    """Exact 1-bar SMA increment `(c_s[k] - c_s[k-p]) / p` for k >= p."""
    n = len(c_s)
    out = np.full(n, np.nan, dtype=np.float64)
    p = int(period)
    if p <= 0 or n <= p:
        return out
    out[p:] = (c_s[p:] - c_s[:-p]) / float(p)
    return out


def _causal_chord_vel_shifted(c_s: np.ndarray, period: int, w_step: int) -> np.ndarray:
    """
    Exact chord velocity `(SMA_p[k] - SMA_p[k - w_step]) / w_step` without subtracting
    large adjacent moving averages. Valid for k >= period + w_step - 1.
    """
    n = len(c_s)
    p = int(period)
    w = int(w_step)
    out = np.full(n, np.nan, dtype=np.float64)
    if p <= 0 or w <= 0 or n < p + w:
        return out
    # (M[k] - M[k-w]) / w == (1 / (p*w)) * sum_{r=0}^{w-1} (c_s[k-r] - c_s[k-p-r])
    diffs = c_s[p:] - c_s[:-p]  # diffs[i] corresponds to bar k = p + i, length n - p
    if w == 1:
        out[p:] = diffs / float(p)
        return out
    if len(diffs) < w:
        return out
    win_d = sliding_window_view(diffs, w)
    out[p + w - 1 :] = np.sum(win_d, axis=1) / float(p * w)
    return out


def _causal_atr14(h_s: np.ndarray, l_s: np.ndarray, c_s: np.ndarray) -> np.ndarray:
    """Strictly causal 14-bar True Range SMA (exact invariance under K - P)."""
    n = len(c_s)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = max(0.0, float(h_s[0] - l_s[0]))
    if n > 1:
        hl = h_s[1:] - l_s[1:]
        hc = np.abs(h_s[1:] - c_s[:-1])
        lc = np.abs(l_s[1:] - c_s[:-1])
        tr[1:] = np.maximum(hl, np.maximum(hc, lc))
    atr = np.empty(n, dtype=np.float64)
    prefix_n = min(13, n)
    if prefix_n > 0:
        atr[:prefix_n] = np.cumsum(tr[:prefix_n]) / np.arange(1, prefix_n + 1, dtype=np.float64)
    if n >= 14:
        win = sliding_window_view(tr, 14)
        atr[13:] = np.mean(win, axis=1)
    return atr


def precompute_v47_pack(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
) -> Dict[str, Any]:
    """Precompute O(N) causal shifted OHLC, SMAs, 1-bar velocities, chord velocities, ATR14."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {"n": 0, "p0": 0.0, "c_s": c, "sma": {}, "v1": {}, "v_chord": {}, "atr14": c}

    p0 = float(c[0])
    h_s = h - p0
    l_s = l - p0
    c_s = c - p0

    sma = {p: _causal_sma_shifted(c_s, p) for p in DEFAULT_PRIM_PERIODS}
    v1 = {p: _causal_ma_diff_shifted(c_s, p) for p in (5, 10)}
    v_chord = {
        (10, 2): _causal_chord_vel_shifted(c_s, 10, 2),
        (20, 3): _causal_chord_vel_shifted(c_s, 20, 3),
    }
    atr14 = _causal_atr14(h_s, l_s, c_s)

    return {
        "n": int(n),
        "p0": p0,
        "o_s": o - p0,
        "h_s": h_s,
        "l_s": l_s,
        "c_s": c_s,
        "sma": sma,
        "v1": v1,
        "v_chord": v_chord,
        "atr14": atr14,
    }


def _resolve_tp_t0(
    F: np.ndarray,
    M: np.ndarray,
    sgn: float,
    j: int,
    m: int,
    w_m: int,
    t0: Optional[int],
    t_pk: Optional[int],
) -> Tuple[int, int]:
    """Use validated upstream (t0, t_pk) if provided, else strictly causal G_fm peak locator."""
    lb_valid = m + w_m - 1
    tp: Optional[int] = None
    if t_pk is not None:
        tp_cand = int(t_pk)
        if m - 1 <= tp_cand < j:
            tp = tp_cand
    if tp is None:
        win_lo = max(lb_valid, j - m)
        seg = sgn * (F[win_lo:j] - M[win_lo:j])
        tp = win_lo + int(np.argmax(seg))

    t0_out: Optional[int] = None
    if t0 is not None:
        t0_cand = int(t0)
        if 0 <= t0_cand <= tp:
            t0_out = t0_cand
    if t0_out is None:
        lb0 = max(m - 1, tp - 2 * m)
        k = tp
        while k > lb0 and sgn * float(F[k] - M[k]) > 0.0:
            k -= 1
        if k > lb0 and sgn * float(F[k] - M[k]) <= 0.0:
            t0_out = min(tp, k + 1)
        elif tp > lb0:
            seg0 = sgn * (F[lb0 : tp + 1] - M[lb0 : tp + 1])
            t0_out = lb0 + int(np.argmin(seg0))
        else:
            t0_out = lb0
    return int(t0_out), int(tp)


def eval_v47_primitives(
    vpack: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    t0: Optional[int] = None,
    t_pk: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Evaluate continuous V4.7 primitives & binary gates at bar `j` for `side` (+1/-1).
    Strictly causal (<= j) and affine-mirror invariant.
    """
    n = int(vpack["n"])
    f = int(f)
    m = int(m)
    p_u = max(3, f // 2)  # 5 for (10,20); 3 for (5,10) -- avoids U == F bug
    w_m = max(2, int(round(float(m) / 7.0)))  # 3 for m=20; 2 for m=10
    j = int(j)

    invalid_out: Dict[str, Any] = {
        "valid": False,
        "hat_vF_1_atr": 0.0,
        "hat_vF_2_atr": 0.0,
        "sag2_area_norm": 0.0,
        "chord_mid_accel": 0.0,
        "chord_s2_keep": 0.0,
        "glide_ratio": 0.0,
        "arc_kappa_ratio": 0.0,
        "p1_deduct_pos": False,
        "p1_pass": False,
        "p2_pass": False,
        "p3_pass": False,
        "p4_pass": False,
        "p4_pos": False,
        "p1_p3_pass": False,
        "p1_p2_p3_pass": False,
    }

    if n == 0 or j < m + w_m + 2 or j >= n:
        return invalid_out

    c_s = vpack["c_s"]
    U = vpack["sma"][p_u]
    F = vpack["sma"][f]
    M = vpack["sma"][m]
    v_f = vpack["v1"][f]
    v_chord_m = vpack["v_chord"].get((m, w_m))
    if v_chord_m is None:
        v_chord_m = _causal_chord_vel_shifted(c_s, m, w_m)

    atr_j = max(float(vpack["atr14"][j]), 1e-12)
    sgn = 1.0 if int(side) == 1 else -1.0

    t0_u, tp = _resolve_tp_t0(F, M, sgn, j, m, w_m, t0, t_pk)
    if np.isnan(F[tp]) or np.isnan(M[tp]) or np.isnan(U[j]) or np.isnan(F[j]):
        return invalid_out

    G_peak_raw = sgn * float(F[tp] - M[tp])
    has_pos_lobe = bool(G_peak_raw > 1e-12 * atr_j)
    G_peak = G_peak_raw if has_pos_lobe else atr_j

    # --- P1: causal flat-bar deduction + Stage-2 virtual extended concavity ---
    hat_vF_1 = sgn * float(c_s[j] - c_s[j - f + 1]) / float(f)
    hat_vF_2 = sgn * float(c_s[j] - c_s[j - f + 2]) / float(f)
    hat_vF_1_atr = float(hat_vF_1 / atr_j)
    hat_vF_2_atr = float(hat_vF_2 / atr_j)

    F_seg = sgn * F[tp : j + 1]
    F_ext = np.concatenate([F_seg, [F_seg[-1] + hat_vF_1, F_seg[-1] + hat_vF_1 + hat_vF_2]])
    chord2 = np.linspace(F_ext[0], F_ext[-1], len(F_ext))
    sag2_area_norm = float(np.sum(chord2 - F_ext) / G_peak) if has_pos_lobe else 0.0

    p1_deduct_pos = bool(hat_vF_1 > 0.0)
    p1_pass = bool(hat_vF_1 > 0.0 and sag2_area_norm > 0.0)

    # --- P2: causal chord midline progression & Stage-2 non-fading retention ---
    vm_s1_raw = sgn * v_chord_m[t0_u : tp + 1]
    vm_s1 = vm_s1_raw[~np.isnan(vm_s1_raw)]
    vm_s2_raw = sgn * v_chord_m[tp : j + 1]
    vm_s2 = vm_s2_raw[~np.isnan(vm_s2_raw)]

    mean_vm_s1 = float(np.mean(vm_s1)) if len(vm_s1) > 0 else 0.0
    mean_vm_s2 = float(np.mean(vm_s2)) if len(vm_s2) > 0 else 0.0
    min_vm_s2 = float(np.min(vm_s2)) if len(vm_s2) > 0 else 0.0
    chord_mid_accel = float(mean_vm_s2 / mean_vm_s1) if mean_vm_s1 > 1e-12 * atr_j else 0.0

    if len(vm_s2) > 1:
        mean_vm_s2_pre = float(np.mean(vm_s2[:-1]))
        chord_s2_keep = (
            float(vm_s2[-1]) / mean_vm_s2_pre
            if mean_vm_s2_pre > 1e-12 * atr_j
            else 0.0
        )
        mid_not_fading_j = bool(float(vm_s2[-1]) >= mean_vm_s2_pre)
    elif len(vm_s2) == 1:
        chord_s2_keep = 1.0 if min_vm_s2 > 0.0 else 0.0
        mid_not_fading_j = True
    else:
        chord_s2_keep = 0.0
        mid_not_fading_j = False

    p2_pass = bool(
        has_pos_lobe
        and len(vm_s1) > 0
        and len(vm_s2) > 0
        and min_vm_s2 > 0.0
        and mean_vm_s1 > 0.0
        and mean_vm_s2 > mean_vm_s1
        and mid_not_fading_j
    )

    # --- P3: zero-magic duration balance with U == F bug fixed ---
    k_imp = min(tp, t0_u)
    k_floor = max(f - 1, k_imp - m)
    while k_imp > k_floor and not np.isnan(U[k_imp]) and not np.isnan(F[k_imp]) and sgn * float(U[k_imp] - F[k_imp]) > 0.0:
        k_imp -= 1
    p_pk = k_imp + int(np.argmax(sgn * c_s[k_imp : tp + 1]))
    L_p11 = int(p_pk - k_imp + 1)

    if p_pk + 1 < j:
        vf_glide = sgn * v_f[p_pk + 1 : j]
        vf_glide = vf_glide[~np.isnan(vf_glide)]
        L_glide = int(np.sum(vf_glide > 0.0))
    else:
        L_glide = 0

    if tp + 1 < j:
        vf_s2_pre = sgn * v_f[tp + 1 : j]
        vf_s2_pre = vf_s2_pre[~np.isnan(vf_s2_pre)]
        neg_vf = int(np.sum(vf_s2_pre <= 0.0))
    else:
        neg_vf = 0

    glide_ratio = float(L_glide) / float(max(1, L_p11))
    p3_pass = bool(neg_vf > 0 or L_glide <= L_p11)

    # --- P4: dual-arc curvature symmetry ---
    s1_lo = max(t0_u, f)
    if s1_lo <= tp:
        vf_s1_seg = sgn * v_f[s1_lo : tp + 1]
        i_pk = s1_lo + int(np.nanargmax(vf_s1_seg))
    else:
        i_pk = tp

    if j > tp and tp >= f:
        vf_s2_seg = sgn * v_f[tp : j]
        i_w = tp + int(np.nanargmin(vf_s2_seg))
    else:
        i_w = tp

    if not np.isnan(v_f[i_pk]) and not np.isnan(v_f[i_w]) and not np.isnan(v_f[j]):
        vf_ipk = sgn * float(v_f[i_pk])
        vf_iw = sgn * float(v_f[i_w])
        vf_j = sgn * float(v_f[j])
        k1_raw = (vf_ipk - vf_iw) / float(max(1, i_w - i_pk))
        vf_end_1s = max(vf_j, hat_vF_1)
        k2_1s = (vf_end_1s - vf_iw) / float(max(1, (j + 1) - i_w))
        arc_kappa_ratio = float(k2_1s / k1_raw) if k1_raw > 1e-12 * atr_j else 0.0
    else:
        arc_kappa_ratio = 0.0

    p4_pass = bool(0.20 <= arc_kappa_ratio <= 2.80)
    p4_pos = bool(arc_kappa_ratio > 0.0)

    p1_p3_pass = bool(p1_pass and p3_pass)
    p1_p2_p3_pass = bool(p1_pass and p2_pass and p3_pass)

    return {
        "valid": True,
        "t0_used": int(t0_u),
        "tp_used": int(tp),
        "L_p11": int(L_p11),
        "L_glide": int(L_glide),
        "neg_vf": int(neg_vf),
        "hat_vF_1_atr": float(hat_vF_1_atr),
        "hat_vF_2_atr": float(hat_vF_2_atr),
        "sag2_area_norm": float(sag2_area_norm),
        "chord_mid_accel": float(chord_mid_accel),
        "chord_s2_keep": float(chord_s2_keep),
        "glide_ratio": float(glide_ratio),
        "arc_kappa_ratio": float(arc_kappa_ratio),
        "p1_deduct_pos": p1_deduct_pos,
        "p1_pass": p1_pass,
        "p2_pass": p2_pass,
        "p3_pass": p3_pass,
        "p4_pass": p4_pass,
        "p4_pos": p4_pos,
        "p1_p3_pass": p1_p3_pass,
        "p1_p2_p3_pass": p1_p2_p3_pass,
    }
