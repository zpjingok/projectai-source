"""Vectorized NumPy feature operators for Package 03 (EV10 / EV11 / EV12 / SEC10_3).

All operators work on per-contract 60m arrays (same contract only, zero stitching) and on row index
arrays `t` (decision bar index inside the contract array) + `side` (+1/-1). Parity against the pure
Python references in `pkg03_core.py` is asserted in the panel worker and in P0.
"""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

from pkg03_core import (
    EV10_N_SEG,
    EV10_SEG_LEN,
    EV11_DOJI_Q,
    EV11_FLAT_Q,
    EV11_N_RBIN,
    EV11_N_SHAPE,
    EV11_N_SYM,
    EV11_RANGE_Q,
    EV11_SMOOTH_ALPHA,
    EV11_STRONG_Q,
    EV11_WINDOW,
)


def rolling_max(x: np.ndarray, w: int) -> np.ndarray:
    """out[j] = max(x[j-w+1..j]) for j >= w-1 else nan."""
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
    """cs[j] = sum_{i=1..j} |C_i - C_{i-1}|, cs[0] = 0."""
    cs = np.zeros(len(C), dtype=np.float64)
    if len(C) > 1:
        cs[1:] = np.cumsum(np.abs(np.diff(C)))
    return cs


def segment_triples_np(
    H: np.ndarray, L: np.ndarray, C: np.ndarray, t: np.ndarray, side: np.ndarray, A: np.ndarray,
    n_seg: int = EV10_N_SEG, seg_len: int = EV10_SEG_LEN,
) -> Tuple[np.ndarray, np.ndarray]:
    W = n_seg * seg_len
    n = len(t)
    out = np.zeros((n, 3 * n_seg), dtype=np.float64)
    ok = (t - W) >= 0
    mx = rolling_max(H, seg_len)
    mn = rolling_min(L, seg_len)
    cs = abs_path_prefix(C)
    s = side.astype(np.float64)
    tt = t[ok]
    for k in range(n_seg):
        a = tt - W + k * seg_len
        b = a + seg_len
        out[ok, 3 * k] = s[ok] * (C[b] - C[a]) / A[ok]
        out[ok, 3 * k + 1] = (mx[b] - mn[b]) / A[ok]
        out[ok, 3 * k + 2] = (cs[b] - cs[a]) / A[ok]
    mask = (~ok).astype(np.float64)
    return out, mask


def lexsort_triples_np(trip: np.ndarray, n_seg: int = EV10_N_SEG) -> np.ndarray:
    """Row-wise stable lexicographic sort of triples by (disp, range, path) ascending (ties -> original order)."""
    n = trip.shape[0]
    T = trip.reshape(n, n_seg, 3)
    keys_idx = np.broadcast_to(np.arange(n_seg, dtype=np.float64), (n, n_seg))
    # np.lexsort sorts by last key first -> pass (idx, path, range, disp)
    order = np.lexsort((keys_idx, T[:, :, 2], T[:, :, 1], T[:, :, 0]), axis=1)
    S = np.take_along_axis(T, order[:, :, None], axis=1)
    return S.reshape(n, 3 * n_seg)


def endpoint32_np(H, L, C, t, side, A) -> np.ndarray:
    n = len(t)
    out = np.zeros((n, 4), dtype=np.float64)
    ok = (t - 32) >= 0
    mx = rolling_max(H, 32)
    mn = rolling_min(L, 32)
    cs = abs_path_prefix(C)
    tt = t[ok]
    s = side.astype(np.float64)[ok]
    out[ok, 0] = s * (C[tt] - C[tt - 32]) / A[ok]
    out[ok, 1] = (mx[tt] - mn[tt]) / A[ok]
    out[ok, 2] = (cs[tt] - cs[tt - 32]) / A[ok]
    out[~ok, 3] = 1.0
    return out


def ev11_shape_pace_np(C: np.ndarray, t: np.ndarray, side: np.ndarray, A: np.ndarray) -> np.ndarray:
    """Vectorized twin of pkg03_core.ev11_shape_pace -> columns EV11_SHAPE_COLS + EV11_PACE_COLS (10)."""
    n = len(t)
    Wn = EV11_WINDOW + 1
    out = np.zeros((n, 10), dtype=np.float64)
    out[:, 6] = 1.0  # mask_no_shape default
    ok = (t - EV11_WINDOW) >= 0
    idx = np.flatnonzero(ok)
    if idx.size == 0:
        return out
    tt = t[idx]
    s = side.astype(np.float64)[idx]
    Aa = A[idx]
    offs = np.arange(-EV11_WINDOW, 1)
    J = tt[:, None] + offs[None, :]
    Cw = C[J]
    SC = s[:, None] * Cw
    mn = SC.min(axis=1)
    mx = SC.max(axis=1)
    # latest argmin
    rev_arg = np.argmin(SC[:, ::-1], axis=1)
    m_rel = (Wn - 1) - rev_arg
    rel_pos = np.where(mx > mn, 2.0 * (SC[:, -1] - mn) / np.where(mx > mn, mx - mn, 1.0) - 1.0, 0.0)
    out[idx, 2] = rel_pos
    dC = np.abs(np.diff(Cw, axis=1))  # (n, 32): dC[:, i] = |C[w_{i+1}] - C[w_i]|
    col = np.arange(EV11_WINDOW)[None, :]
    after_m = col >= m_rel[:, None]  # transition i (w_i -> w_{i+1}) counts if i >= m_rel
    dCm = np.where(after_m, dC, 0.0)
    cum_full = np.concatenate([np.zeros((len(idx), 1)), np.cumsum(dCm, axis=1)], axis=1)  # cum at window pos k
    P = cum_full[:, -1]
    shape_ok = (m_rel < Wn - 1) & (P > 0.0)
    rows = np.flatnonzero(shape_ok)
    if rows.size:
        r_idx = idx[rows]
        mr = m_rel[rows]
        s_r = s[rows]
        A_r = Aa[rows]
        Cm = Cw[rows, mr]
        net = s_r * (Cw[rows, -1] - Cm) / A_r
        # max adverse from running max on positions >= m_rel
        pos = np.arange(Wn)[None, :]
        valid = pos >= mr[:, None]
        SCr = np.where(valid, SC[rows], -np.inf)
        run_max = np.maximum.accumulate(SCr, axis=1)
        adv = np.where(valid, run_max - SC[rows], 0.0)
        max_adv = adv.max(axis=1) / A_r
        cumr = cum_full[rows]
        Pr = P[rows]
        lvls = []
        jpos = []
        for q in (0.25, 0.50, 0.75):
            hit = (cumr >= q * Pr[:, None]) & valid
            k = np.argmax(hit, axis=1)
            lvls.append(s_r * (Cw[rows, k] - Cm) / A_r)
            jpos.append(k)
        out[r_idx, 0] = net
        out[r_idx, 1] = max_adv
        out[r_idx, 3] = lvls[0]
        out[r_idx, 4] = lvls[1]
        out[r_idx, 5] = lvls[2]
        out[r_idx, 6] = 0.0
        out[r_idx, 7] = ((Wn - 1) - mr) / float(EV11_WINDOW)
        out[r_idx, 8] = (jpos[1] - mr) / float(EV11_WINDOW)
        out[r_idx, 9] = ((Wn - 1) - jpos[2]) / float(EV11_WINDOW)
    return out


# =============================================================================================
# EV11 grammar: per-bar raw descriptors -> train-fold thresholds -> symbols -> transition model
# =============================================================================================

def bar_raw_descriptors(O, H, L, C, atr60_bar) -> Dict[str, np.ndarray]:
    """Per-bar unsigned raw descriptors normalised by the bar's OWN causal ATR60 (j >= 60 else invalid)."""
    n = len(C)
    dC = np.zeros(n)
    dC[1:] = C[1:] - C[:-1]
    rng = H - L
    with np.errstate(divide="ignore", invalid="ignore"):
        bf = np.where(rng > 0.0, np.abs(C - O) / np.where(rng > 0.0, rng, 1.0), 0.0)
        lw = np.minimum(O, C) - L
        uw = H - np.maximum(O, C)
        A = atr60_bar
        okA = np.isfinite(A) & (A > 0.0)
        x_abs = np.where(okA, np.abs(dC) / np.where(okA, A, 1.0), np.nan)
        rr = np.where(okA, rng / np.where(okA, A, 1.0), np.nan)
    valid = okA.copy()
    valid[0] = False
    return {
        "dsign": np.sign(dC),
        "x_abs": x_abs,
        "bf": bf,
        "zero_rng": (rng <= 0.0),
        "wdiff": lw - uw,  # sign only
        "rr": rr,
        "valid": valid,
    }


def fit_grammar_thresholds(x_abs: np.ndarray, bf: np.ndarray, rr: np.ndarray, train_mask: np.ndarray) -> Dict[str, float]:
    m = train_mask
    return {
        "flat": float(np.quantile(x_abs[m], EV11_FLAT_Q)),
        "doji": float(np.quantile(bf[m], EV11_DOJI_Q)),
        "strong": float(np.quantile(bf[m], EV11_STRONG_Q)),
        "r1": float(np.quantile(rr[m], EV11_RANGE_Q[0])),
        "r2": float(np.quantile(rr[m], EV11_RANGE_Q[1])),
    }


def bar_symbols(desc: Dict[str, np.ndarray], thr: Dict[str, float], s: float) -> np.ndarray:
    """Vectorized twin of pkg03_core.ev11_bar_symbol (with per-bar ATR60 normaliser); -1 where invalid."""
    flat = desc["x_abs"] < thr["flat"]
    d = np.where(flat, 1, np.where(s * desc["dsign"] > 0.0, 2, 0))
    bf = desc["bf"]
    sh = np.where(desc["zero_rng"] | (bf < thr["doji"]), 0,
                  np.where(bf >= thr["strong"], 1, np.where(s * desc["wdiff"] >= 0.0, 2, 3)))
    rr = desc["rr"]
    rb = np.where(rr < thr["r1"], 0, np.where(rr < thr["r2"], 1, 2))
    sym = (d * EV11_N_SHAPE + sh) * EV11_N_RBIN + rb
    return np.where(desc["valid"], sym, -1).astype(np.int64)


def transition_tables(sym_seqs, train_masks) -> Tuple[np.ndarray, np.ndarray]:
    """Smoothed log P1[a, b] = log P(b | a) and log P2[a, b, c] = log P(c | a, b) from training bars only.
    `sym_seqs` is a list of per-(contract, side) symbol arrays; transitions count only when ALL involved bars
    are valid AND inside the training mask (close_ts < cutoff)."""
    K = EV11_N_SYM
    c1 = np.zeros((K, K), dtype=np.float64)
    c2 = np.zeros((K, K, K), dtype=np.float64)
    for seq, tm in zip(sym_seqs, train_masks):
        if len(seq) < 3:
            continue
        a, b, c = seq[:-2], seq[1:-1], seq[2:]
        ok1 = (seq[:-1] >= 0) & (seq[1:] >= 0) & tm[:-1] & tm[1:]
        np.add.at(c1, (seq[:-1][ok1], seq[1:][ok1]), 1.0)
        ok2 = (a >= 0) & (b >= 0) & (c >= 0) & tm[:-2] & tm[1:-1] & tm[2:]
        np.add.at(c2, (a[ok2], b[ok2], c[ok2]), 1.0)
    al = EV11_SMOOTH_ALPHA
    p1 = (c1 + al) / (c1.sum(axis=1, keepdims=True) + al * K)
    p2 = (c2 + al) / (c2.sum(axis=2, keepdims=True) + al * K)
    return np.log(p1), np.log(p2)


def dir_of_sym(K: int = EV11_N_SYM) -> np.ndarray:
    return np.arange(K) // (EV11_N_SHAPE * EV11_N_RBIN)


def grammar_row_features(sym: np.ndarray, t: np.ndarray, lp1: np.ndarray, lp2: np.ndarray) -> np.ndarray:
    """Row features over the causal 32-bar window ending at t (bars t-31..t) for ONE (contract, side) symbol
    sequence. Returns (n, 7): EV11_GRAMMAR_COLS + gr_mask_missing."""
    n = len(t)
    out = np.zeros((n, 7), dtype=np.float64)
    W = EV11_WINDOW
    ok = (t - W) >= 0
    idx = np.flatnonzero(ok)
    if idx.size == 0:
        out[:, 6] = 1.0
        return out
    J = t[idx][:, None] + np.arange(-W + 1, 1)[None, :]  # bars t-31..t
    S = sym[J]
    Sprev = sym[J - 1]
    Sprev2 = sym[J - 2]
    valid_row = np.all(S >= 0, axis=1) & np.all(Sprev >= 0, axis=1) & np.all(Sprev2 >= 0, axis=1)
    d1 = dir_of_sym()
    p1 = np.exp(lp1)
    p2 = np.exp(lp2)
    up_mask = (d1 == 2)
    dn_mask = (d1 == 0)
    tilt1_tab = p1[:, up_mask].sum(axis=1) - p1[:, dn_mask].sum(axis=1)  # (K,)
    tilt2_tab = p2[:, :, up_mask].sum(axis=2) - p2[:, :, dn_mask].sum(axis=2)  # (K, K)
    rows = np.flatnonzero(valid_row)
    if rows.size:
        Sr = S[rows]
        Pr = Sprev[rows]
        P2r = Sprev2[rows]
        g1 = lp1[Pr, Sr].mean(axis=1)
        g2 = lp2[P2r, Pr, Sr].mean(axis=1)
        g3 = tilt1_tab[Sr[:, -1]]
        g4 = tilt2_tab[Sr[:, -2], Sr[:, -1]]
        D = d1[Sr]  # (r, 32) 0 down 1 flat 2 up
        # signed dwell: current run of identical non-flat direction ending at t
        last = D[:, -1]
        same = (D == last[:, None])
        rev = same[:, ::-1]
        run_len = np.where(np.all(rev, axis=1), W, np.argmin(rev, axis=1))
        sign_last = np.where(last == 2, 1.0, np.where(last == 0, -1.0, 0.0))
        g5 = sign_last * run_len / float(W)
        # mean run length of direction runs inside the window
        changes = (D[:, 1:] != D[:, :-1]).sum(axis=1)
        g6 = (W / (changes + 1.0)) / float(W)
        ridx = idx[rows]
        out[ridx, 0] = g1
        out[ridx, 1] = g2
        out[ridx, 2] = g3
        out[ridx, 3] = g4
        out[ridx, 4] = g5
        out[ridx, 5] = g6
    bad = np.ones(n, dtype=bool)
    bad[idx[rows]] = False
    out[bad, 6] = 1.0
    return out
