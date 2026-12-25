"""Strictly causal 4-layer MA movie features, 3 zero-fee trend rulers, and dedup."""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from intake_multitf_1617 import CUTOFF_TS, ME_CLEAN, ME_SPIKY_TINY

MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)
BG_PAIRS: Tuple[Tuple[int, int], ...] = (
    (20, 35), (20, 50), (35, 50), (35, 60), (50, 60), (60, 120),
)
ACT_PAIRS: Tuple[Tuple[int, int], ...] = (
    (3, 5), (3, 10), (5, 10), (5, 20), (10, 20), (10, 35), (20, 35),
)
VALID_PAIR_COMBOS: Tuple[Tuple[Tuple[int, int], Tuple[int, int]], ...] = tuple(
    (bg, act) for bg in BG_PAIRS for act in ACT_PAIRS if act[1] <= bg[0]
)
BG_STATES: Tuple[str, ...] = ("BG_ANY", "BG_THIN_RAIL", "BG_FAN_OPEN", "BG_FRESH_RELAY")
ACT_TYPES: Tuple[str, ...] = (
    "MOV_CROSS_HOLD",
    "MOV_CASCADE_CROSS",
    "MOV_SMOOTH_S",
    "MOV_UGLY_S",
    "MOV_PRIOR_STEEP_REL",
    "MOV_PULL_MA_FOLLOW",
    "MOV_PULL_NO_FOLLOW",
)
K_GRID: Tuple[int, ...] = (3, 5, 8, 12)
K_STATES: Tuple[str, ...] = ("K_ON_RAIL", "K_DIP_RECLAIM", "K_OVEREXT")
ME_LEVELS: Tuple[str, ...] = ("ALL_BARS", "ME_CLEAN")

H_MAX = 64
REFRACTORY_BARS = 12
PAD_GAP = 16


def effective_c(bg_pair: Tuple[int, int], act_pair: Tuple[int, int]) -> int:
    """Third distinct slow reference line when b == c."""
    c, d = bg_pair
    _, b = act_pair
    return d if b == c else c


UNIQUE_TRIPLES: Tuple[Tuple[int, int, int], ...] = tuple(
    sorted({(act[0], act[1], effective_c(bg, act)) for bg, act in VALID_PAIR_COMBOS})
)


def _rolling_mean(x: np.ndarray, w: int) -> np.ndarray:
    n = len(x)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w:
        return out
    fin = np.isfinite(x)
    xz = np.where(fin, x, 0.0)
    cs = np.concatenate([[0.0], np.cumsum(xz)])
    cc = np.concatenate([[0], np.cumsum(fin.astype(np.int32))])
    cnt = cc[w:] - cc[:-w]
    s = cs[w:] - cs[:-w]
    ok = cnt == w
    out[w - 1 :] = np.where(ok, s / w, np.nan)
    return out


def _rolling_max(x: np.ndarray, w: int) -> np.ndarray:
    return pd.Series(x).rolling(w, min_periods=w).max().to_numpy(dtype=np.float64)


def _rolling_min(x: np.ndarray, w: int) -> np.ndarray:
    return pd.Series(x).rolling(w, min_periods=w).min().to_numpy(dtype=np.float64)


def _rolling_quantile_causal(x: np.ndarray, q: float, w: int = 240, min_p: int = 40) -> np.ndarray:
    return pd.Series(x).rolling(w, min_periods=min_p).quantile(q).to_numpy(dtype=np.float64)


def _consec_true(cond: np.ndarray) -> np.ndarray:
    """Consecutive True streak length ending at each bar (strictly causal)."""
    n = len(cond)
    out = np.zeros(n, dtype=np.int32)
    c = cond.astype(np.int32)
    if n == 0 or not np.any(c):
        return out
    cs = np.cumsum(c)
    # Reset positions where cond is False
    last_false = np.where(c == 0, cs, -1)
    # Forward-fill last_false using maximum.accumulate
    base = np.maximum.accumulate(np.where(last_false >= 0, last_false, 0))
    return (cs - base).astype(np.int32)


def _cross_age(gap_raw: np.ndarray) -> np.ndarray:
    """Bars since directional cross (>0 after <=0); 0 if not >0 or never seen <=0."""
    fin = np.isfinite(gap_raw)
    pos = fin & (gap_raw > 0.0)
    nonpos = fin & (gap_raw <= 0.0)
    seen_nonpos = np.maximum.accumulate(nonpos.astype(np.int8)) > 0
    streak = _consec_true(pos)
    return np.where(seen_nonpos, streak, 0).astype(np.int32)


def _shift(x: np.ndarray, k: int, fill: float = np.nan) -> np.ndarray:
    out = np.full_like(x, fill)
    if k == 0:
        return x.copy()
    if k > 0 and k < len(x):
        out[k:] = x[:-k]
    elif k < 0 and -k < len(x):
        out[:k] = x[-k:]
    return out


def compute_segment_causal_signals(seg_df: pd.DataFrame, s: int) -> Dict[str, object]:
    """Compute strictly causal (<= t) Layer 1-4 boolean masks for one segment & direction."""
    assert s in (1, -1)
    n = len(seg_df)
    o = seg_df["open"].to_numpy(dtype=np.float64)
    h = seg_df["high"].to_numpy(dtype=np.float64)
    l = seg_df["low"].to_numpy(dtype=np.float64)
    c = seg_df["close"].to_numpy(dtype=np.float64)
    a_t = seg_df["atr60"].to_numpy(dtype=np.float64)
    me_code = seg_df["me_code"].to_numpy(dtype=np.int8)

    # Mirror-symmetric adverse intrabar extreme: L for long, H for short
    adv_bar = l if s == 1 else h
    a_ok = np.isfinite(a_t) & (a_t > 0.0)
    a_safe = np.where(a_ok, a_t, np.nan)

    # Base MAs and causal derivatives (raw; always divided by current-bar A_t!)
    mas: Dict[int, np.ndarray] = {}
    d1: Dict[int, np.ndarray] = {}
    d2: Dict[int, np.ndarray] = {}
    d3_abs: Dict[int, np.ndarray] = {}
    acc10_raw: Dict[int, np.ndarray] = {}
    for p in MA_PERIODS:
        m_arr = _rolling_mean(c, p)
        v_raw = s * (m_arr - _shift(m_arr, 1))
        ac_raw = v_raw - _shift(v_raw, 1)
        jk_abs = np.abs(ac_raw - _shift(ac_raw, 1))
        mas[p] = m_arr
        d1[p] = v_raw
        d2[p] = ac_raw
        d3_abs[p] = jk_abs
        acc10_raw[p] = _rolling_mean(ac_raw, 10)

    # Causal rolling quantiles for jerk (|d3|) and steepness (|vel_b|)
    jerk_med: Dict[int, np.ndarray] = {}
    jerk_q75: Dict[int, np.ndarray] = {}
    vel_q75: Dict[int, np.ndarray] = {}
    for p in (3, 5, 10, 20):
        jm12 = _rolling_mean(d3_abs[p], 12) / a_safe
        jerk_med[p] = _rolling_quantile_causal(jm12, 0.50)
        jerk_q75[p] = _rolling_quantile_causal(jm12, 0.75)
    for p in (5, 10, 20, 35):
        vel_mag = np.abs(d1[p]) / a_safe
        vel_q75[p] = _rolling_quantile_causal(vel_mag, 0.75)

    # Pair gaps and cross ages
    gap_raw: Dict[Tuple[int, int], np.ndarray] = {}
    age_pair: Dict[Tuple[int, int], np.ndarray] = {}
    needed_pairs = set(BG_PAIRS) | set(ACT_PAIRS)
    for bg, act in VALID_PAIR_COMBOS:
        if act[1] < bg[0]:
            needed_pairs.add((act[1], bg[0]))
        needed_pairs.add((act[1], effective_c(bg, act)))
    for p1, p2 in needed_pairs:
        gr = s * (mas[p1] - mas[p2])
        gap_raw[(p1, p2)] = gr
        age_pair[(p1, p2)] = _cross_age(gr)

    # Layer 1: ME masks
    base_ok = a_ok & (me_code >= 0)
    me_masks = {
        "ALL_BARS": base_ok.copy(),
        "ME_CLEAN": base_ok & (me_code == ME_CLEAN),
        "ME_SPIKY_TINY": base_ok & (me_code == ME_SPIKY_TINY),
    }

    # Layer 2: Slow-line background masks (6 pairs x 4 states)
    bg_masks: Dict[Tuple[Tuple[int, int], str], np.ndarray] = {}
    for cp, dp in BG_PAIRS:
        gr = gap_raw[(cp, dp)]
        g_norm = gr / a_safe
        vc = d1[cp]
        vd = d1[dp]
        ready = a_ok & np.isfinite(g_norm) & np.isfinite(vc) & np.isfinite(vd)
        acc_c_dim = cp * np.abs(acc10_raw[cp]) / a_safe
        acc_d_dim = dp * np.abs(acc10_raw[dp]) / a_safe
        thin = (
            ready
            & (g_norm > 0.0) & (g_norm <= 0.45)
            & (vc >= 0.0) & (vd >= 0.0)
            & (acc_c_dim <= 0.25) & (acc_d_dim <= 0.25)
        )
        fan = (
            ready
            & (g_norm > 0.45)
            & (vc >= 0.0) & (vd >= 0.0)
            & ((gr - _shift(gr, 10)) >= 0.0)
            & ((gr - _shift(gr, 5)) >= 0.0)
        )
        ag = age_pair[(cp, dp)]
        fresh = ready & (ag >= 1) & (ag <= 25)
        bg_masks[((cp, dp), "BG_ANY")] = ready
        bg_masks[((cp, dp), "BG_THIN_RAIL")] = thin
        bg_masks[((cp, dp), "BG_FAN_OPEN")] = fan
        bg_masks[((cp, dp), "BG_FRESH_RELAY")] = fresh

    # Precompute burst displacement (1..5 bar rapid move >= 1.5 A_t, fixed denominator A_t)
    sc = s * c
    sadv = s * adv_bar
    burst_disp_raw = np.full(n, -np.inf, dtype=np.float64)
    for m_lag in range(1, 6):
        burst_disp_raw = np.maximum(burst_disp_raw, sc - _shift(sc, m_lag))
    origin_low5 = _rolling_min(_shift(sc, 1), 5)

    # Layer 3A: Pair-only actions (MOV_CROSS_HOLD, MOV_PRIOR_STEEP_REL, MOV_PULL_MA_FOLLOW, MOV_PULL_NO_FOLLOW)
    act_pair_masks: Dict[Tuple[Tuple[int, int], str, int], np.ndarray] = {}
    for ap, bp in ACT_PAIRS:
        gr = gap_raw[(ap, bp)]
        ag = age_pair[(ap, bp)]
        va = d1[ap]
        vb = d1[bp]
        both_rel = a_ok & np.isfinite(va) & np.isfinite(vb) & (va > 0.0) & (vb > 0.0) & ((va - vb) > 0.0)
        consec_rel = _consec_true(both_rel)
        # Prior 15-bar max vel_b_raw
        vb_max15 = _rolling_max(vb, 15)
        vq75 = vel_q75[bp]

        for k in K_GRID:
            # 1. MOV_CROSS_HOLD_k
            g_max_k = _rolling_max(gr, k)
            g_start = _shift(gr, k - 1)
            ch = (
                a_ok
                & (ag >= k) & (ag <= k + 12)
                & (gr >= g_start)
                & (gr >= 0.85 * g_max_k)
            )
            act_pair_masks[((ap, bp), "MOV_CROSS_HOLD", k)] = ch

            # 2. MOV_PRIOR_STEEP_REL_k
            prior_steep = (_shift(vb_max15, k) / a_safe) >= vq75
            psr = a_ok & np.isfinite(vq75) & prior_steep & (consec_rel >= k)
            act_pair_masks[((ap, bp), "MOV_PRIOR_STEEP_REL", k)] = psr

            # 3. MOV_PULL_MA_FOLLOW_k vs MOV_PULL_NO_FOLLOW_k
            b_ok = (_shift(burst_disp_raw, k) / a_safe) >= 1.5
            orig_k = _shift(origin_low5, k)
            hold_origin = _rolling_min(sadv, k) > orig_k
            base_pull = a_ok & b_ok & hold_origin & np.isfinite(va) & np.isfinite(vb) & np.isfinite(_shift(vb, k))
            ma_follow = (
                (va > 0.0)
                & (vb > 0.0)
                & (vb > _shift(vb, k))
                & (gr > 0.0)
                & ((sc - s * mas[bp]) >= 0.0)
            )
            act_pair_masks[((ap, bp), "MOV_PULL_MA_FOLLOW", k)] = base_pull & ma_follow
            act_pair_masks[((ap, bp), "MOV_PULL_NO_FOLLOW", k)] = base_pull & (~ma_follow)

    # Layer 3B: Triple-dependent S actions (MOV_SMOOTH_S, MOV_UGLY_S)
    act_triple_masks: Dict[Tuple[Tuple[int, int, int], str, int], np.ndarray] = {}
    for ap, bp, cp_eff in UNIQUE_TRIPLES:
        gr = gap_raw[(ap, bp)]
        g_bc = gap_raw[(bp, cp_eff)]
        va = d1[ap]
        vb = d1[bp]
        ab_acc = d2[bp]
        min_gap_ab_pos = _consec_true(np.isfinite(gr) & (gr > 0.0))
        min_bc_nonneg = _consec_true(np.isfinite(g_bc) & (g_bc >= 0.0))
        consec_va_pos = _consec_true(np.isfinite(va) & (va > 0.0))
        min_gap_thr = 0.08 * np.sqrt(float(bp - ap))
        j_med = jerk_med[ap]
        j_q75 = jerk_q75[ap]

        for k in K_GRID:
            s_win = k + 12
            stay_aligned = (min_gap_ab_pos >= s_win) & (min_bc_nonneg >= s_win)
            # Peak in [t-k-20 .. t-k-4] (window=17 shifted by k+4), trough in [t-k-6 .. t-k] (window=7 shifted by k)
            gap_peak = _shift(_rolling_max(gr, 17), k + 4)
            gap_trough = _shift(_rolling_min(gr, 7), k)
            s_base = (
                a_ok
                & stay_aligned
                & np.isfinite(gap_peak) & np.isfinite(gap_trough)
                & ((gap_peak / a_safe) >= min_gap_thr)
                & (gap_trough <= 0.75 * gap_peak)
                & (gr > 1.05 * gap_trough)
                & (gr > _shift(gr, k - 1))
                & (consec_va_pos >= k)
            )
            vb_min = _rolling_min(vb, k + 11)
            acc_b_dim = bp * _rolling_mean(ab_acc, k + 9) / a_safe
            jerk_s = _rolling_mean(d3_abs[ap], k + 11) / a_safe

            b_straight = (vb_min >= 0.0) & (acc_b_dim >= -0.20)
            b_dome = (vb_min < 0.0) | (acc_b_dim < -0.25)

            smooth_s = s_base & b_straight & np.isfinite(j_med) & (jerk_s < j_med)
            ugly_s = s_base & np.isfinite(j_q75) & ((jerk_s > j_q75) | b_dome)
            act_triple_masks[((ap, bp, cp_eff), "MOV_SMOOTH_S", k)] = smooth_s
            act_triple_masks[((ap, bp, cp_eff), "MOV_UGLY_S", k)] = ugly_s

    # Layer 3C: Cascade cross (depends on (bg_pair, act_pair))
    act_cascade_masks: Dict[Tuple[Tuple[int, int], Tuple[int, int], int], np.ndarray] = {}
    for bg, act in VALID_PAIR_COMBOS:
        cp, dp = bg
        ap, bp = act
        gr_ab = gap_raw[(ap, bp)]
        ag_ab = age_pair[(ap, bp)]
        ag_cd = age_pair[(cp, dp)]
        cond_cd = (ag_cd > ag_ab) & ((ag_cd - ag_ab) <= 20)
        if bp < cp:
            ag_bc = age_pair[(bp, cp)]
            cond_bc = (ag_bc > ag_ab) & ((ag_bc - ag_ab) <= 20)
            prior_relay = cond_bc | cond_cd
        else:
            prior_relay = cond_cd
        for k in K_GRID:
            g_max_k = _rolling_max(gr_ab, k)
            casc = (
                a_ok
                & (ag_ab >= k) & (ag_ab <= k + 12)
                & (gr_ab >= 0.80 * g_max_k)
                & prior_relay
            )
            act_cascade_masks[(bg, act, k)] = casc

    # Layer 4: K-line relative position masks
    k_pair_masks: Dict[Tuple[Tuple[int, int], str], np.ndarray] = {}
    for ap, bp in ACT_PAIRS:
        dist_b = s * (c - mas[bp]) / a_safe
        dist_a = s * (c - mas[ap]) / a_safe
        k_pair_masks[((ap, bp), "K_ON_RAIL")] = a_ok & (dist_b >= 0.0) & (dist_b <= 1.8) & (dist_a >= 0.0)
        k_pair_masks[((ap, bp), "K_OVEREXT")] = a_ok & (dist_b > 2.2)

    k_dip_masks: Dict[Tuple[int, int, int], np.ndarray] = {}
    reclaim_bar = s * (c - o) >= 0.0
    for ap, bp, cp_eff in UNIQUE_TRIPLES:
        # Directional upper edge of (MA_a, MA_b) band
        band_hi = np.maximum(s * mas[ap], s * mas[bp])
        dip_dist = (sadv - band_hi) / a_safe
        dipped3 = _rolling_min(dip_dist, 3) <= 0.15
        above_c3 = _rolling_min(sc - s * mas[cp_eff], 3) >= 0.0
        adv_above_c = (sadv - s * mas[cp_eff]) / a_safe >= -0.25
        reclaimed = ((sc - s * mas[ap]) > 0.0) & ((sc - s * mas[bp]) > 0.0) & reclaim_bar
        k_dip_masks[(ap, bp, cp_eff)] = a_ok & dipped3 & above_c3 & adv_above_c & reclaimed

    return {
        "me_masks": me_masks,
        "bg_masks": bg_masks,
        "act_pair_masks": act_pair_masks,
        "act_triple_masks": act_triple_masks,
        "act_cascade_masks": act_cascade_masks,
        "k_pair_masks": k_pair_masks,
        "k_dip_masks": k_dip_masks,
        "mas": mas,
        "d1": d1,
    }


def compute_segment_rulers(
    seg_df: pd.DataFrame, s: int, mas: Dict[int, np.ndarray], d1: Dict[int, np.ndarray]
) -> Dict[str, object]:
    """Compute zero-fee forward rulers R1, R2_H32, R2_H64_WIDE, R3 strictly within segment."""
    n = len(seg_df)
    h = seg_df["high"].to_numpy(dtype=np.float64)
    l = seg_df["low"].to_numpy(dtype=np.float64)
    c = seg_df["close"].to_numpy(dtype=np.float64)
    a_t = seg_df["atr60"].to_numpy(dtype=np.float64)
    cts = seg_df["close_ts"].to_numpy(dtype=np.int64)
    is_act = seg_df["is_active"].to_numpy(dtype=bool)

    a_ok = np.isfinite(a_t) & (a_t > 0.0)
    idx_arr = np.arange(n, dtype=np.int64)
    fwd_idx = np.minimum(idx_arr + H_MAX, max(n - 1, 0))
    max_fwd_cts = np.where(idx_arr + H_MAX < n, cts[fwd_idx], CUTOFF_TS)
    uncensored = is_act & a_ok & (idx_arr + H_MAX < n) & (max_fwd_cts < CUTOFF_TS)

    fav_bar = h if s == 1 else l
    adv_bar = l if s == 1 else h
    sc = s * c
    sfav = s * fav_bar
    sadv = s * adv_bar

    # Ruler R2: pure future OHLC, zero future MAs
    mfe32 = np.zeros(n, dtype=np.float64)
    mae32 = np.zeros(n, dtype=np.float64)
    mfe64 = np.zeros(n, dtype=np.float64)
    mae64 = np.zeros(n, dtype=np.float64)
    net32 = np.full(n, np.nan, dtype=np.float64)
    net64 = np.full(n, np.nan, dtype=np.float64)
    net16 = np.full(n, np.nan, dtype=np.float64)

    if n > H_MAX:
        # Vectorized forward rolling max/min over steps 1..H
        f_max = np.full(n, -np.inf, dtype=np.float64)
        a_min = np.full(n, np.inf, dtype=np.float64)
        for step in range(1, H_MAX + 1):
            sl = n - step
            f_max[:sl] = np.maximum(f_max[:sl], sfav[step:])
            a_min[:sl] = np.minimum(a_min[:sl], sadv[step:])
            if step == 32:
                mfe32[:sl] = np.maximum(0.0, f_max[:sl] - sc[:sl])
                mae32[:sl] = np.maximum(0.0, sc[:sl] - a_min[:sl])
                net32[:sl] = sc[step:] - sc[:sl]
            elif step == 64:
                mfe64[:sl] = np.maximum(0.0, f_max[:sl] - sc[:sl])
                mae64[:sl] = np.maximum(0.0, sc[:sl] - a_min[:sl])
                net64[:sl] = sc[step:] - sc[:sl]
            if step == 16:
                net16[:sl] = sc[step:] - sc[:sl]

    a_safe = np.where(a_ok, a_t, np.nan)
    mfe32_n = mfe32 / a_safe
    mae32_n = mae32 / a_safe
    net32_n = net32 / a_safe
    mfe64_n = mfe64 / a_safe
    mae64_n = mae64 / a_safe
    net64_n = net64 / a_safe
    net16_n = net16 / a_safe

    r2_h32 = uncensored & (mfe32_n >= 2.5) & (net32_n >= 1.5) & (mae32_n <= 1.5)
    r2_h64_wide = uncensored & (mfe64_n >= 3.5) & (net64_n >= 2.5) & (mae64_n <= 2.2)
    mfe64_ge35 = uncensored & (mfe64_n >= 3.5)

    # Rulers R1 and R3 per unique triple (a, b, c_eff)
    r1_20: Dict[Tuple[int, int, int], np.ndarray] = {}
    r1_40: Dict[Tuple[int, int, int], np.ndarray] = {}
    r1_streak: Dict[Tuple[int, int, int], np.ndarray] = {}
    r3_16: Dict[Tuple[int, int, int], np.ndarray] = {}

    for ap, bp, cp_eff in UNIQUE_TRIPLES:
        ab_ok = s * (mas[ap] - mas[bp]) > 0.0
        c_minus_mc = sc - s * mas[cp_eff]
        streak = np.zeros(n, dtype=np.int16)
        mfe_on_rail = np.zeros(n, dtype=np.float64)
        still = uncensored.copy()
        thr_c = -0.3 * a_safe
        for step in range(1, H_MAX + 1):
            sl = n - step
            if sl <= 0:
                break
            step_ok = ab_ok[step:] & (c_minus_mc[step:] > thr_c[:sl])
            still[:sl] &= step_ok
            still[sl:] = False
            if not np.any(still[:sl]):
                break
            streak[:sl] += still[:sl].astype(np.int16)
            ex = np.maximum(0.0, sfav[step:] - sc[:sl])
            mfe_on_rail[:sl] = np.where(still[:sl], np.maximum(mfe_on_rail[:sl], ex), mfe_on_rail[:sl])

        mfe_rail_n = mfe_on_rail / a_safe
        r1_streak[(ap, bp, cp_eff)] = streak
        r1_20[(ap, bp, cp_eff)] = uncensored & (streak >= 20) & (mfe_rail_n >= 2.0)
        r1_40[(ap, bp, cp_eff)] = uncensored & (streak >= 40) & (mfe_rail_n >= 2.0)

        # R3 at t0 + 16
        r3 = np.zeros(n, dtype=bool)
        if n > 16:
            sl = n - 16
            r3[:sl] = (
                uncensored[:sl]
                & ((s * (mas[ap][16:] - mas[bp][16:])) > 0.0)
                & ((s * (mas[bp][16:] - mas[cp_eff][16:])) > 0.0)
                & (d1[ap][16:] > 0.0)
                & (d1[bp][16:] > 0.0)
                & (d1[cp_eff][16:] > 0.0)
                & (net16_n[:sl] >= 1.2)
            )
        r3_16[(ap, bp, cp_eff)] = r3

    return {
        "uncensored": uncensored,
        "max_fwd_close_ts": max_fwd_cts,
        "r2_h32": r2_h32,
        "r2_h64_wide": r2_h64_wide,
        "mfe64_ge35": mfe64_ge35,
        "mae64": mae64_n.astype(np.float32),
        "mfe64": mfe64_n.astype(np.float32),
        "r1_20": r1_20,
        "r1_40": r1_40,
        "r1_streak": r1_streak,
        "r3_16": r3_16,
    }


def refractory_dedup(idx: np.ndarray, gap: int = REFRACTORY_BARS) -> np.ndarray:
    """Exact greedy refractory deduplication on sorted slot indices."""
    n = len(idx)
    if n <= 1:
        return idx
    d = np.diff(idx)
    if np.all(d >= gap):
        return idx
    breaks = np.flatnonzero(d >= gap) + 1
    starts = np.empty(len(breaks) + 1, dtype=np.int64)
    ends = np.empty(len(breaks) + 1, dtype=np.int64)
    starts[0] = 0
    starts[1:] = breaks
    ends[:-1] = breaks - 1
    ends[-1] = n - 1
    spans = idx[ends] - idx[starts]
    if np.all(spans < gap):
        return idx[starts]
    out: List[int] = []
    long_m = spans >= gap
    for ci in range(len(starts)):
        s_i = int(starts[ci])
        if not long_m[ci]:
            out.append(int(idx[s_i]))
        else:
            e_i = int(ends[ci])
            last = int(idx[s_i])
            out.append(last)
            for j in range(s_i + 1, e_i + 1):
                v = int(idx[j])
                if v - last >= gap:
                    out.append(v)
                    last = v
    return np.asarray(out, dtype=np.int64)
