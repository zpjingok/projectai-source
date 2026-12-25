"""Vectorized NumPy feature operators for Package 04 / EV16.

Parity against pure-Python references in `ev16_core.py` is asserted in `build_shock_panel_worker.py` and P0.
"""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

from ev16_core import EV16_CONSEC_CAP, EV16_N_SEG, EV16_PRE_WINDOW, EV16_SEG_LEN


def rolling_max(x: np.ndarray, w: int) -> np.ndarray:
    n = len(x)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= w:
        out[w - 1:] = np.lib.stride_tricks.sliding_window_view(x, w).max(axis=1)
    return out


def rolling_min(x: np.ndarray, w: int) -> np.ndarray:
    n = len(x)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= w:
        out[w - 1:] = np.lib.stride_tricks.sliding_window_view(x, w).min(axis=1)
    return out


def abs_path_prefix(C: np.ndarray) -> np.ndarray:
    cs = np.zeros(len(C), dtype=np.float64)
    if len(C) > 1:
        cs[1:] = np.cumsum(np.abs(np.diff(C)))
    return cs


def rolling_atr_np(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, period: int) -> np.ndarray:
    """Byte-identical copy of U20 exact prefix-sum ATR (NaN if any invalid TR in window)."""
    n = len(C)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= period:
        return out
    ok = np.isfinite(O) & np.isfinite(H) & np.isfinite(L) & np.isfinite(C) & (O > 0) & (H > 0) & (L > 0) & (C > 0) & (H >= L)
    tr = np.full(n, np.nan, dtype=np.float64)
    vp = ok[1:] & ok[:-1]
    pc_ = C[:-1]
    tr_raw = np.maximum(H[1:] - L[1:], np.maximum(np.abs(H[1:] - pc_), np.abs(L[1:] - pc_)))
    tr[1:] = np.where(vp, tr_raw, np.nan)
    bad = (~np.isfinite(tr)).astype(np.int64)
    trc = np.where(np.isfinite(tr), tr, 0.0)
    cs_tr = np.cumsum(trc)
    cs_bad = np.cumsum(bad)
    idx = np.arange(period, n)
    w_sum = cs_tr[idx] - cs_tr[idx - period]
    w_bad = cs_bad[idx] - cs_bad[idx - period]
    val = w_sum / float(period)
    good = (w_bad == 0) & np.isfinite(val) & (val > 0.0)
    out[idx] = np.where(good, val, np.nan)
    return out


def pre_shock_structure_np(
    O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray,
    atr14: np.ndarray, atr60: np.ndarray,
    t: np.ndarray, side: np.ndarray, A: np.ndarray,
) -> np.ndarray:
    """Vectorized twin of `ev16_core.pre_shock_structure_features`.

    Returns (len(t), 20) matching `EV16_PRE_STRUCT_COLS`.
    """
    n = len(t)
    out = np.zeros((n, 20), dtype=np.float64)
    if n == 0:
        return out
    s = side.astype(np.float64)
    t_end = t - 1
    ok_seg = (t_end - EV16_PRE_WINDOW) >= 0
    mx = rolling_max(H, EV16_SEG_LEN)
    mn = rolling_min(L, EV16_SEG_LEN)
    cs = abs_path_prefix(C)

    # 0..11: 4x8 segments ending at t-1
    if np.any(ok_seg):
        te = t_end[ok_seg]
        so = s[ok_seg]
        Ao = A[ok_seg]
        for k in range(EV16_N_SEG):
            a = te - EV16_PRE_WINDOW + k * EV16_SEG_LEN
            b = a + EV16_SEG_LEN
            out[ok_seg, 3 * k] = so * (C[b] - C[a]) / Ao
            out[ok_seg, 3 * k + 1] = (mx[b] - mn[b]) / Ao
            out[ok_seg, 3 * k + 2] = (cs[b] - cs[a]) / Ao
        pre_p = cs[te - 16] - cs[te - 32]
        post_p = cs[te] - cs[te - 16]
        tot_p = pre_p + post_p
        out[ok_seg, 19] = np.where(tot_p > 0.0, (post_p - pre_p) / np.where(tot_p > 0.0, tot_p, 1.0), 0.0)
    out[:, 12] = (~ok_seg).astype(np.float64)

    # 13, 14: pre_comp_atr14_atr60 & mask
    ok_te = t_end >= 0
    a14p = np.where(ok_te, atr14[np.maximum(t_end, 0)], np.nan)
    a60p = np.where(ok_te, atr60[np.maximum(t_end, 0)], np.nan)
    ok_comp = ok_te & np.isfinite(a14p) & np.isfinite(a60p) & (a14p > 0.0) & (a60p > 0.0)
    out[:, 13] = np.where(ok_comp, np.log(np.where(ok_comp, a14p, 1.0) / np.where(ok_comp, a60p, 1.0)), 0.0)
    out[:, 14] = (~ok_comp).astype(np.float64)

    # 15, 16, 17: shock-bar fav wick, adv wick, close pos
    ot, ht, lt, ct = O[t], H[t], L[t], C[t]
    uw = ht - np.maximum(ot, ct)
    lw = np.minimum(ot, ct) - lt
    out[:, 15] = np.where(side == 1, uw, lw) / A
    out[:, 16] = np.where(side == 1, lw, uw) / A
    rng_t = ht - lt
    out[:, 17] = np.where(rng_t > 0.0, s * (2.0 * (ct - lt) / np.where(rng_t > 0.0, rng_t, 1.0) - 1.0), 0.0)

    # 18: consecutive same-direction closes in shock direction s ending at t-1 (capped at 32)
    consec = np.zeros(n, dtype=np.float64)
    for idx_r in range(n):
        j = int(t[idx_r]) - 1
        sv = float(s[idx_r])
        cnt = 0
        while j >= 1 and cnt < EV16_CONSEC_CAP:
            if sv * (C[j] - C[j - 1]) > 0.0:
                cnt += 1
                j -= 1
            else:
                break
        consec[idx_r] = float(cnt) / float(EV16_CONSEC_CAP)
    out[:, 18] = consec
    return out
