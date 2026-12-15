"""Batch 1.5 Stage 2 (W1): White-Box Moving-Average Dynamic Event Grammar.

Pure OHLC + causal SMA/ATR14, zero lookahead, zero backfill, 100% long/short mirror-symmetric,
dimensionless ATR14 & sqrt(p/20) normalized.

Blocks:
- W1.1 Base normalized velocity v*_p(u) = ((MA_p(u)-MA_p(u-1))/ATR14(u)) * sqrt(p/20), P={5,10,20,35,50,60,120}
- W1.2 Block A: Causal turning-point onset vs confirmation separation (anti-noise 0.08 ATR, >=2 pos bars),
       post-turn impulse I_p, acceleration state, and MA5|MA10 sub-wave decoupling N_sub(5|10)
- W1.3 Block B: Cascade ordering Delta_tau_pq = clip(tau_p - tau_q, -24, +24) and EventOrderSignature
- W1.4 Block F: Exiting-window kinetics reusing context_extensions.project_single_ma (k in {1,3,5},
       k>=p explicitly k_ge_p_degenerate -> NaN, F_5,5 never zero-filled)
- W1.5 Block C: Causal Steady_Rail_Support (q in {20,35,60}, L_q={20:12, 35:16, 60:21}, zero future bounce)
- W1.6 Block D: Short (5,10,20) & Long (20,60,120) fan breathing (width, velocity, causal trough, full cycle)
- W1.7 Explicit W1-full vs W1-no-order feature partition to prevent circular self-proof on A''
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.special import ndtr

from quant_lib.self_learner.phase3_atlas.context_extensions import project_single_ma
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache

MA_POOL_W1: tuple[int, ...] = (5, 10, 20, 35, 50, 60, 120)
CASCADE_PAIRS: tuple[tuple[int, int], ...] = (
    (5, 10),
    (10, 20),
    (20, 35),
    (35, 60),
    (20, 60),
    (60, 120),
)
RAIL_PAIRS: tuple[tuple[int, int], ...] = (
    (10, 20),
    (20, 35),
    (35, 60),
)
RAIL_LOOKBACK: dict[int, int] = {20: 12, 35: 16, 60: 21}  # round(12 * sqrt(q/20))
FAN_SPECS: dict[str, tuple[int, int, int]] = {
    "short": (5, 10, 20),
    "long": (20, 60, 120),
}
BLOCK_F_HORIZONS: tuple[int, ...] = (1, 3, 5)

TURN_DEADZONE_ATR: float = 0.08
TURN_MIN_POS_BARS: int = 2
SUBWAVE_DIP_ATR: float = 0.08
SUBWAVE_NEG_VEL: float = -0.05
ACCEL_DEADZONE: float = 0.01
FAN_DW_DEADZONE: float = 0.01
FAN_CYCLE_CONTRACT_MULT: float = 1.25
FAN_CYCLE_MIN_PEAK_ATR: float = 0.30

RAIL_V_MEAN_MIN: float = 0.04
RAIL_V_MIN_FLOOR: float = -0.02
RAIL_GAP_LO: float = -0.15
RAIL_GAP_HI: float = 0.60
RAIL_DAMPING_MAX: float = 0.75
RAIL_DAMPING_EPS: float = 1e-6
RAIL_BREACH_ATR: float = -0.25
RAIL_TAILWIND_MIN: float = 0.50
PRICE_OVER_ATR_MAX: float = 1e5
DIR_EPS: float = 1e-12


@dataclass
class W1SeriesBase:
    """Precomputed strictly causal base arrays for a single OHLC series."""

    n: int
    c0: float
    o_rel: np.ndarray
    h_rel: np.ndarray
    l_rel: np.ndarray
    c_rel: np.ndarray
    close: np.ndarray
    atr14: np.ndarray
    valid_atr: np.ndarray
    ma_rel: dict[int, np.ndarray]
    delta_ma: dict[int, np.ndarray]
    v_star: dict[int, np.ndarray]
    s_ref: np.ndarray  # int8 in {-1, 0, +1}


def compute_w1_series_base(
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
) -> W1SeriesBase:
    """Compute strictly causal ATR14, offset SMAs, v*_p, and unified direction s_ref."""
    o = np.asarray(open_p, dtype=np.float64)
    h = np.asarray(high_p, dtype=np.float64)
    l = np.asarray(low_p, dtype=np.float64)
    c = np.asarray(close_p, dtype=np.float64)
    n = int(c.shape[0])
    if not (o.shape == h.shape == l.shape == c.shape):
        raise ValueError("OHLC arrays must have identical shape")
    if n == 0:
        raise ValueError("Empty OHLC series")

    c0 = float(c[0])
    o_rel = o - c0
    h_rel = h - c0
    l_rel = l - c0
    c_rel = c - c0

    finite_ohlc = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c_rel[0]
    if n > 1:
        prev_c[1:] = c_rel[:-1]
    tr = np.maximum(h_rel - l_rel, np.maximum(np.abs(h_rel - prev_c), np.abs(l_rel - prev_c)))
    tr = np.where(finite_ohlc, tr, np.nan)

    # Exact causal 14-bar simple average TR (NaN for t < 13 or any NaN inside [t-13..t])
    atr14 = np.full(n, np.nan, dtype=np.float64)
    if n >= 14:
        tr_fin = np.isfinite(tr)
        bad_tr_cs = np.r_[0, np.cumsum(~tr_fin)]
        tr_zero = np.where(tr_fin, tr, 0.0)
        tr_cs = np.r_[0.0, np.cumsum(tr_zero)]
        ok14 = (bad_tr_cs[14:] - bad_tr_cs[:-14]) == 0
        raw_atr = (tr_cs[14:] - tr_cs[:-14]) / 14.0
        atr14[13:] = np.where(ok14, raw_atr, np.nan)

    # Explicit r4 zero-ATR & extreme price/ATR domain guard
    valid_atr = (
        np.isfinite(atr14)
        & (atr14 > 0.0)
        & finite_ohlc
        & (np.abs(c) <= PRICE_OVER_ATR_MAX * np.where(np.isfinite(atr14) & (atr14 > 0), atr14, 1.0))
    )
    atr14_clean = np.where(valid_atr, atr14, np.nan)

    # Exact causal SMAs and algebraic delta_ma[p][t] = (c_rel[t] - c_rel[t-p]) / p
    c_fin = np.isfinite(c_rel)
    bad_c_cs = np.r_[0, np.cumsum(~c_fin)]
    c_zero = np.where(c_fin, c_rel, 0.0)
    c_cs = np.r_[0.0, np.cumsum(c_zero)]

    ma_rel: dict[int, np.ndarray] = {}
    delta_ma: dict[int, np.ndarray] = {}
    v_star: dict[int, np.ndarray] = {}

    for p in MA_POOL_W1:
        ma = np.full(n, np.nan, dtype=np.float64)
        if n >= p:
            ok_p = (bad_c_cs[p:] - bad_c_cs[:-p]) == 0
            ma[p - 1 :] = np.where(ok_p, (c_cs[p:] - c_cs[:-p]) / float(p), np.nan)
        dma = np.full(n, np.nan, dtype=np.float64)
        if n > p:
            ok_d = (bad_c_cs[p + 1 :] - bad_c_cs[: -(p + 1)]) == 0
            dma[p:] = np.where(ok_d, (c_rel[p:] - c_rel[:-p]) / float(p), np.nan)
        scale = math.sqrt(float(p) / 20.0)
        vs = np.where(valid_atr & np.isfinite(dma), (dma / atr14_clean) * scale, np.nan)
        ma_rel[p] = ma
        delta_ma[p] = dma
        v_star[p] = vs

    # Unified reference direction s_ref = sign(v*_60 + 0.5 * v*_120), fallback sign(v*_120), else 0
    v60 = v_star[60]
    v120 = v_star[120]
    both_ok = np.isfinite(v60) & np.isfinite(v120)
    comb = np.where(both_ok, v60 + 0.5 * v120, np.nan)
    s_ref = np.zeros(n, dtype=np.int8)
    pos_comb = both_ok & (comb > DIR_EPS)
    neg_comb = both_ok & (comb < -DIR_EPS)
    zero_comb = both_ok & (~pos_comb) & (~neg_comb)
    s_ref[pos_comb] = 1
    s_ref[neg_comb] = -1
    s_ref[zero_comb & (v120 > DIR_EPS)] = 1
    s_ref[zero_comb & (v120 < -DIR_EPS)] = -1

    return W1SeriesBase(
        n=n,
        c0=c0,
        o_rel=o_rel,
        h_rel=h_rel,
        l_rel=l_rel,
        c_rel=c_rel,
        close=c,
        atr14=atr14_clean,
        valid_atr=valid_atr,
        ma_rel=ma_rel,
        delta_ma=delta_ma,
        v_star=v_star,
        s_ref=s_ref,
    )


def compute_s_ref_from_r4_features(x_last: np.ndarray, valid_last: np.ndarray) -> np.ndarray:
    """Exact algebraic equivalent of D2.1 s_ref directly from r4 features89 channels 24 (MA60) & 27 (MA120).

    In r4 features89:
      ch 24 = arcsinh(60 * delta_MA60 / ATR14) -> v*_60 = sinh(ch 24) / sqrt(20 * 60)
      ch 27 = arcsinh(120 * delta_MA120 / ATR14) -> v*_120 = sinh(ch 27) / sqrt(20 * 120)
    """
    x = np.asarray(x_last, dtype=np.float64)
    v = np.asarray(valid_last, dtype=bool)
    ok = v[..., 24] & v[..., 27] & np.isfinite(x[..., 24]) & np.isfinite(x[..., 27])
    v60 = np.where(ok, np.sinh(x[..., 24]) / math.sqrt(20.0 * 60.0), np.nan)
    v120 = np.where(ok, np.sinh(x[..., 27]) / math.sqrt(20.0 * 120.0), np.nan)
    comb = v60 + 0.5 * v120
    s_ref = np.zeros(x.shape[:-1], dtype=np.int8)
    pos = ok & (comb > DIR_EPS)
    neg = ok & (comb < -DIR_EPS)
    zero = ok & (~pos) & (~neg)
    s_ref[pos] = 1
    s_ref[neg] = -1
    s_ref[zero & (v120 > DIR_EPS)] = 1
    s_ref[zero & (v120 < -DIR_EPS)] = -1
    return s_ref


def _fast_block_f_single(base: W1SeriesBase, t: int, side: int, p: int, k: int) -> tuple[str, float, float, float]:
    """Exact algebraic replica of context_extensions.project_single_ma(cache, t, side, p, k, sigma_price=atr14[t]).

    Returns (status, vol_null_probability, turn_diff_mean_clipped, queue_relief_atr_clipped).
    """
    if k >= p:
        return "k_ge_p_degenerate", math.nan, math.nan, math.nan
    if t < max(13, p + k - 1):
        return "warmup", math.nan, math.nan, math.nan
    atr = float(base.atr14[t])
    if not (base.valid_atr[t] and math.isfinite(atr) and atr > 0.0):
        return "invalid_atr", math.nan, math.nan, math.nan
    pivot = t - p + 1
    past = base.c_rel[pivot - k : pivot]
    upcoming = base.c_rel[pivot : pivot + k]
    c_t = float(base.c_rel[t])
    if not (np.isfinite(past).all() and np.isfinite(upcoming).all() and math.isfinite(c_t)):
        return "invalid_atr", math.nan, math.nan, math.nan
    move = float(side) * (upcoming - c_t)
    next_mean = float(upcoming.mean())
    mean_move = float(move.mean())
    tdm = float(np.clip(mean_move / atr, -6.0, 6.0))
    relief = float(np.clip(float(side) * (float(past.mean()) - next_mean) / atr, -6.0, 6.0))
    std_avg = atr * math.sqrt((k + 1) * (2 * k + 1) / (6.0 * k))
    prob = float(ndtr(-mean_move / std_avg))
    return "ok", prob, tdm, relief


def _detect_causal_turn(
    u: np.ndarray,
    ma_rel: np.ndarray,
    atr14: np.ndarray,
    w0: int,
    t: int,
    side: int,
) -> dict[str, Any]:
    """Causal turning-point scanner on [w0..t] with explicit onset vs confirmation separation & 0.08 ATR deadzone."""
    latest_onset = -1
    latest_conf = -1
    in_run = False
    cur_onset = -1
    cur_confirmed = False

    # Need j-1 >= w0 so onset is strictly within [w0+1..t]
    for j in range(w0 + 1, t + 1):
        uj = float(u[j])
        uprev = float(u[j - 1])
        if not (math.isfinite(uj) and math.isfinite(uprev)):
            in_run = False
            cur_confirmed = False
            continue
        if not in_run:
            if uprev <= 0.0 and uj > 0.0:
                in_run = True
                cur_onset = j
                cur_confirmed = False
        else:
            if uj > 0.0:
                if not cur_confirmed and (j - cur_onset + 1) >= TURN_MIN_POS_BARS:
                    atr_j = float(atr14[j])
                    ma_j = float(ma_rel[j])
                    ma_prev = float(ma_rel[cur_onset - 1])
                    if math.isfinite(atr_j) and atr_j > 0.0 and math.isfinite(ma_j) and math.isfinite(ma_prev):
                        disp = float(side) * (ma_j - ma_prev) / atr_j
                        if disp >= TURN_DEADZONE_ATR - 1e-12:
                            cur_confirmed = True
                            latest_onset = cur_onset
                            latest_conf = j
            else:
                in_run = False
                cur_confirmed = False

    v_cur = float(u[t]) if math.isfinite(float(u[t])) else math.nan
    v_prev2 = float(u[t - 2]) if (t - 2 >= w0 and math.isfinite(float(u[t - 2]))) else math.nan
    accel_2b = (v_cur - v_prev2) if (math.isfinite(v_cur) and math.isfinite(v_prev2)) else math.nan
    if math.isfinite(accel_2b):
        accel_state = 1.0 if accel_2b > ACCEL_DEADZONE else (-1.0 if accel_2b < -ACCEL_DEADZONE else 0.0)
    else:
        accel_state = math.nan

    if latest_conf >= 0:
        atr_t = float(atr14[t])
        ma_t = float(ma_rel[t])
        ma_o = float(ma_rel[latest_onset - 1])
        impulse = (
            float(side) * (ma_t - ma_o) / atr_t
            if (math.isfinite(atr_t) and atr_t > 0.0 and math.isfinite(ma_t) and math.isfinite(ma_o))
            else math.nan
        )
        pre_lo = max(w0, latest_onset - 3)
        pre_slice = u[pre_lo:latest_onset]
        pre_fin = pre_slice[np.isfinite(pre_slice)]
        pre_mean = float(pre_fin.mean()) if pre_fin.size > 0 else math.nan
        return {
            "confirmed": 1.0,
            "onset_bar": int(latest_onset),
            "confirm_bar": int(latest_conf),
            "onset_age": float(t - latest_onset),
            "confirm_age": float(t - latest_conf),
            "impulse": float(np.clip(impulse, -20.0, 20.0)) if math.isfinite(impulse) else math.nan,
            "pre_slope_mean": float(np.clip(pre_mean, -10.0, 10.0)) if math.isfinite(pre_mean) else math.nan,
            "v_cur": float(np.clip(v_cur, -10.0, 10.0)) if math.isfinite(v_cur) else math.nan,
            "accel_2b": float(np.clip(accel_2b, -10.0, 10.0)) if math.isfinite(accel_2b) else math.nan,
            "accel_state": accel_state,
        }

    return {
        "confirmed": 0.0,
        "onset_bar": -1,
        "confirm_bar": -1,
        "onset_age": math.nan,
        "confirm_age": math.nan,
        "impulse": math.nan,
        "pre_slope_mean": math.nan,
        "v_cur": float(np.clip(v_cur, -10.0, 10.0)) if math.isfinite(v_cur) else math.nan,
        "accel_2b": float(np.clip(accel_2b, -10.0, 10.0)) if math.isfinite(accel_2b) else math.nan,
        "accel_state": accel_state,
    }


def _extract_subwaves_5_10(base: W1SeriesBase, w0: int, t: int, side: int) -> dict[str, float]:
    """Sub-wave decoupling N_sub(5|10) inside active MA10-MA20 co-directional backbone interval."""
    u5 = float(side) * base.v_star[5]
    u10 = float(side) * base.v_star[10]
    u20 = float(side) * base.v_star[20]

    if not (math.isfinite(float(u10[t])) and math.isfinite(float(u20[t])) and u10[t] > 0.0 and u20[t] > 0.0):
        return {
            "subwave_bb_active": 0.0,
            "subwave_bb_span": 0.0,
            "subwave_n_5_10": 0.0,
            "subwave_bucket": 0.0,
            "subwave_pullback_active": 0.0,
        }

    t_bb = t
    while t_bb > w0:
        j = t_bb - 1
        if math.isfinite(float(u10[j])) and math.isfinite(float(u20[j])) and u10[j] > 0.0 and u20[j] > 0.0:
            t_bb = j
        else:
            break

    state = "INIT"  # INIT -> UP <-> PB
    n_sub = 0
    up_run = 0
    g_peak = -1e9
    pb_deep_bars = 0
    pb_cleared_dip = False

    for j in range(t_bb, t + 1):
        v5 = float(u5[j])
        v10 = float(u10[j])
        atr_j = float(base.atr14[j])
        m5 = float(base.ma_rel[5][j])
        m10 = float(base.ma_rel[10][j])
        if not (math.isfinite(v5) and math.isfinite(v10) and math.isfinite(atr_j) and atr_j > 0.0 and math.isfinite(m5) and math.isfinite(m10)):
            continue
        dv = v5 - v10
        g = float(side) * (m5 - m10) / atr_j

        if state == "INIT":
            if dv > 0.0:
                up_run += 1
                g_peak = max(g_peak, g)
                if up_run >= 2:
                    n_sub = 1
                    state = "UP"
            else:
                up_run = 0
        elif state == "UP":
            if dv > 0.0:
                g_peak = max(g_peak, g)
            else:
                state = "PB"
                up_run = 0
                pb_deep_bars = 1 if dv <= SUBWAVE_NEG_VEL else 0
                pb_cleared_dip = (g_peak - g) >= SUBWAVE_DIP_ATR
        else:  # PB
            if dv <= 0.0:
                up_run = 0
                if dv <= SUBWAVE_NEG_VEL:
                    pb_deep_bars += 1
                if (g_peak - g) >= SUBWAVE_DIP_ATR:
                    pb_cleared_dip = True
            else:
                up_run += 1
                if up_run >= 2:
                    if pb_cleared_dip or pb_deep_bars >= 2:
                        n_sub += 1
                    state = "UP"
                    g_peak = g

    return {
        "subwave_bb_active": 1.0,
        "subwave_bb_span": float(t - t_bb + 1),
        "subwave_n_5_10": float(n_sub),
        "subwave_bucket": float(min(n_sub, 3)),
        "subwave_pullback_active": 1.0 if state == "PB" else 0.0,
    }


def _extract_steady_rail(
    base: W1SeriesBase,
    w0: int,
    t: int,
    side: int,
    p: int,
    q: int,
    f_q3: float,
) -> dict[str, float]:
    """Block C: Strictly causal Steady_Rail_Support for (p, q) over [t - L_q + 1 .. t]."""
    Lq = RAIL_LOOKBACK[q]
    lo = t - Lq + 1
    prefix = f"rail_{p}_{q}"
    nan_out = {
        f"{prefix}_valid": 0.0,
        f"{prefix}_v_mean": math.nan,
        f"{prefix}_v_min": math.nan,
        f"{prefix}_min_gap": math.nan,
        f"{prefix}_damping_ratio": math.nan,
        f"{prefix}_max_consec_breach": math.nan,
        f"{prefix}_f_q3": f_q3,
        f"{prefix}_c1_steady": 0.0,
        f"{prefix}_c2_gap_band": 0.0,
        f"{prefix}_c2_damping": 0.0,
        f"{prefix}_c2_no_breach": 0.0,
        f"{prefix}_c3_tailwind": 0.0,
        f"{prefix}_support": 0.0,
    }
    if lo < max(w0, 1) or not base.valid_atr[lo : t + 1].all():
        return nan_out

    vq = float(side) * base.v_star[q][lo : t + 1]
    mp = base.ma_rel[p][lo - 1 : t + 1]
    mq = base.ma_rel[q][lo - 1 : t + 1]
    atr_ext = base.atr14[lo - 1 : t + 1]
    c_seg = base.c_rel[lo : t + 1]
    if not (np.isfinite(vq).all() and np.isfinite(mp).all() and np.isfinite(mq).all() and np.isfinite(atr_ext).all() and np.isfinite(c_seg).all()):
        return nan_out

    v_mean = float(vq.mean())
    v_min = float(vq.min())
    c1 = bool(v_mean >= RAIL_V_MEAN_MIN - 1e-12 and v_min >= RAIL_V_MIN_FLOOR - 1e-12)

    g_ext = float(side) * (mp - mq) / atr_ext  # length Lq + 1 (indices lo-1 .. t)
    g = g_ext[1:]  # length Lq (indices lo .. t)
    min_gap = float(g.min())
    c2_gap = bool(RAIL_GAP_LO - 1e-12 <= min_gap <= RAIL_GAP_HI + 1e-12)

    # Pullback start = earliest argmax of gap g inside [lo..t]
    pb_start = int(np.argmax(g))
    dg = np.diff(g_ext)  # length Lq; dg[i] = g[i] - g[i-1]
    approach = np.maximum(0.0, -dg)  # positive when fast line approaches rail
    if pb_start < Lq - 1:
        app_after = approach[pb_start + 1 :]
        a_max = float(app_after.max())
        a_end = float(app_after[-2:].mean()) if app_after.size >= 2 else float(app_after[-1])
        if a_max >= RAIL_DAMPING_EPS:
            damping = a_end / a_max
            c2_damp = bool(damping <= RAIL_DAMPING_MAX + 1e-12)
        else:
            damping = math.nan
            c2_damp = False
    else:
        damping = math.nan
        c2_damp = False

    # Close-to-rail breach check: no 2 consecutive closes below MA_q - 0.25 ATR
    dc = float(side) * (c_seg - mq[1:]) / atr_ext[1:]
    breach = dc < RAIL_BREACH_ATR - 1e-12
    max_run = 0
    cur_run = 0
    for b in breach:
        if b:
            cur_run += 1
            if cur_run > max_run:
                max_run = cur_run
        else:
            cur_run = 0
    c2_nob = bool(max_run < 2)
    c3 = bool(math.isfinite(f_q3) and f_q3 >= RAIL_TAILWIND_MIN - 1e-12)
    sup = bool(c1 and c2_gap and c2_damp and c2_nob and c3)

    return {
        f"{prefix}_valid": 1.0,
        f"{prefix}_v_mean": float(np.clip(v_mean, -10.0, 10.0)),
        f"{prefix}_v_min": float(np.clip(v_min, -10.0, 10.0)),
        f"{prefix}_min_gap": float(np.clip(min_gap, -10.0, 10.0)),
        f"{prefix}_damping_ratio": float(np.clip(damping, 0.0, 5.0)) if math.isfinite(damping) else math.nan,
        f"{prefix}_max_consec_breach": float(max_run),
        f"{prefix}_f_q3": f_q3,
        f"{prefix}_c1_steady": 1.0 if c1 else 0.0,
        f"{prefix}_c2_gap_band": 1.0 if c2_gap else 0.0,
        f"{prefix}_c2_damping": 1.0 if c2_damp else 0.0,
        f"{prefix}_c2_no_breach": 1.0 if c2_nob else 0.0,
        f"{prefix}_c3_tailwind": 1.0 if c3 else 0.0,
        f"{prefix}_support": 1.0 if sup else 0.0,
    }


def _extract_fan_breathing(
    base: W1SeriesBase,
    w0: int,
    t: int,
    side: int,
    name: str,
    periods: tuple[int, int, int],
    window: int,
) -> dict[str, float]:
    """Block D: Strictly causal fan width, velocity, confirmed trough, and diverge->converge->reopen cycle."""
    a, b, c_p = periods
    prefix = f"fan_{name}"
    l_fan = min(32, max(6, window - 3))
    lo = max(w0, t - l_fan - 3)
    ma_a = base.ma_rel[a][lo : t + 1]
    ma_b = base.ma_rel[b][lo : t + 1]
    ma_c = base.ma_rel[c_p][lo : t + 1]
    atr_s = base.atr14[lo : t + 1]
    n_seg = t - lo + 1
    if n_seg < 4 or not (np.isfinite(ma_a[-1]) and np.isfinite(ma_b[-1]) and np.isfinite(ma_c[-1]) and np.isfinite(atr_s[-1]) and atr_s[-1] > 0):
        return {
            f"{prefix}_width": math.nan,
            f"{prefix}_aligned": math.nan,
            f"{prefix}_dw": math.nan,
            f"{prefix}_expand_state": math.nan,
            f"{prefix}_trough_confirmed": 0.0,
            f"{prefix}_trough_age": math.nan,
            f"{prefix}_trough_width": math.nan,
            f"{prefix}_reexpand_vel": math.nan,
            f"{prefix}_cycle_state": 0.0,
        }

    hi_m = np.maximum(ma_a, np.maximum(ma_b, ma_c))
    lo_m = np.minimum(ma_a, np.minimum(ma_b, ma_c))
    width = np.where(np.isfinite(hi_m) & np.isfinite(lo_m) & np.isfinite(atr_s) & (atr_s > 0), (hi_m - lo_m) / atr_s, np.nan)
    dw = np.diff(width)  # index i corresponds to bar lo + 1 + i

    w_cur = float(width[-1])
    dw_cur = float(dw[-1]) if (dw.size >= 1 and math.isfinite(float(dw[-1]))) else math.nan
    aligned = 1.0 if (float(side) * (ma_a[-1] - ma_b[-1]) > 0.0 and float(side) * (ma_b[-1] - ma_c[-1]) > 0.0) else 0.0
    if math.isfinite(dw_cur):
        exp_state = 1.0 if dw_cur > FAN_DW_DEADZONE else (-1.0 if dw_cur < -FAN_DW_DEADZONE else 0.0)
    else:
        exp_state = math.nan

    # Latest causal confirmed trough: dw[k] <= 0, dw[k+1] > 0, dw[k+2] > 0 -> confirmed at k_conf_local = k + 2
    trough_bar_local = -1
    conf_bar_local = -1
    reexp_vel = math.nan
    for idx in range(len(dw) - 3, -1, -1):
        d0, d1, d2 = float(dw[idx]), float(dw[idx + 1]), float(dw[idx + 2])
        if math.isfinite(d0) and math.isfinite(d1) and math.isfinite(d2) and d0 <= 0.0 and d1 > 0.0 and d2 > 0.0:
            trough_bar_local = idx + 1  # width index
            conf_bar_local = idx + 3    # width index (<= n_seg - 1)
            reexp_vel = 0.5 * (d1 + d2)
            break

    trough_conf = 1.0 if conf_bar_local >= 0 else 0.0
    trough_age = float((n_seg - 1) - conf_bar_local) if conf_bar_local >= 0 else math.nan
    trough_width = float(width[trough_bar_local]) if trough_bar_local >= 0 else math.nan

    # Full diverge -> converge -> reopen cycle
    full_cycle = False
    if conf_bar_local >= 0 and trough_bar_local > 0 and math.isfinite(dw_cur) and dw_cur > 0.0:
        prior_w = width[:trough_bar_local]
        prior_fin = prior_w[np.isfinite(prior_w)]
        if prior_fin.size > 0:
            w_peak = float(prior_fin.max())
            if w_peak >= FAN_CYCLE_MIN_PEAK_ATR and w_peak >= trough_width * FAN_CYCLE_CONTRACT_MULT:
                full_cycle = True

    if full_cycle:
        cycle_state = 4.0
    elif trough_conf > 0.5 and math.isfinite(dw_cur) and dw_cur > 0.0:
        cycle_state = 3.0
    elif math.isfinite(dw_cur) and dw_cur < -FAN_DW_DEADZONE:
        cycle_state = 2.0
    elif math.isfinite(dw_cur) and dw_cur > FAN_DW_DEADZONE:
        cycle_state = 1.0
    else:
        cycle_state = 0.0

    return {
        f"{prefix}_width": float(np.clip(w_cur, 0.0, 20.0)),
        f"{prefix}_aligned": aligned,
        f"{prefix}_dw": float(np.clip(dw_cur, -10.0, 10.0)) if math.isfinite(dw_cur) else math.nan,
        f"{prefix}_expand_state": exp_state,
        f"{prefix}_trough_confirmed": trough_conf,
        f"{prefix}_trough_age": trough_age,
        f"{prefix}_trough_width": float(np.clip(trough_width, 0.0, 20.0)) if math.isfinite(trough_width) else math.nan,
        f"{prefix}_reexpand_vel": float(np.clip(reexp_vel, 0.0, 10.0)) if math.isfinite(reexp_vel) else math.nan,
        f"{prefix}_cycle_state": cycle_state,
    }


def w1_column_schema() -> dict[str, list[str]]:
    """Exact frozen column groups for W1-full, W1-no-order, and per-block ablation."""
    block_a_kin = []
    block_a_timing = []
    for p in MA_POOL_W1:
        block_a_kin.extend([f"a_vcur_{p}", f"a_accel2b_{p}", f"a_accel_state_{p}"])
        block_a_timing.extend([
            f"a_turn_conf_{p}",
            f"a_onset_age_{p}",
            f"a_confirm_age_{p}",
            f"a_impulse_{p}",
            f"a_pre_slope_{p}",
        ])
    block_a_subwave = [
        "subwave_bb_active",
        "subwave_bb_span",
        "subwave_n_5_10",
        "subwave_bucket",
        "subwave_pullback_active",
    ]

    block_b_order = []
    for p, q in CASCADE_PAIRS:
        block_b_order.extend([f"b_dtau_{p}_{q}", f"b_order_sign_{p}_{q}"])
    block_b_order.extend([
        "b_sig_code",
        "b_sig_slow_mid_fast",
        "b_sig_fast_surge",
        "b_sig_sync_ignition",
    ])

    block_c_rail = []
    for p, q in RAIL_PAIRS:
        pre = f"rail_{p}_{q}"
        block_c_rail.extend([
            f"{pre}_valid",
            f"{pre}_v_mean",
            f"{pre}_v_min",
            f"{pre}_min_gap",
            f"{pre}_damping_ratio",
            f"{pre}_max_consec_breach",
            f"{pre}_f_q3",
            f"{pre}_c1_steady",
            f"{pre}_c2_gap_band",
            f"{pre}_c2_damping",
            f"{pre}_c2_no_breach",
            f"{pre}_c3_tailwind",
            f"{pre}_support",
        ])

    block_d_fan = []
    for name in ("short", "long"):
        pre = f"fan_{name}"
        block_d_fan.extend([
            f"{pre}_width",
            f"{pre}_aligned",
            f"{pre}_dw",
            f"{pre}_expand_state",
            f"{pre}_trough_confirmed",
            f"{pre}_trough_age",
            f"{pre}_trough_width",
            f"{pre}_reexpand_vel",
            f"{pre}_cycle_state",
        ])

    block_f_exitwin = []
    block_f_all_named = []
    for p in MA_POOL_W1:
        for k in BLOCK_F_HORIZONS:
            block_f_all_named.extend([f"f_prob_{p}_{k}", f"f_tdm_{p}_{k}", f"f_relief_{p}_{k}"])
            if k < p:  # Exclude structurally degenerate F_5,5 from dense numeric vector (still kept as NaN in dict!)
                block_f_exitwin.extend([f"f_prob_{p}_{k}", f"f_tdm_{p}_{k}", f"f_relief_{p}_{k}"])

    no_order = block_a_kin + block_a_subwave + block_c_rail + block_d_fan + block_f_exitwin
    full = no_order + block_a_timing + block_b_order
    return {
        "block_a_kin": block_a_kin,
        "block_a_subwave": block_a_subwave,
        "block_a_timing": block_a_timing,
        "block_b_order": block_b_order,
        "block_c_rail": block_c_rail,
        "block_d_fan": block_d_fan,
        "block_f_exitwin": block_f_exitwin,
        "block_f_all_named": block_f_all_named,
        "w1_no_order": no_order,
        "w1_full": full,
    }


W1_SCHEMA = w1_column_schema()


def extract_w1_at_bar(
    base: W1SeriesBase,
    t: int,
    *,
    window: int = 128,
    side_override: int | None = None,
) -> dict[str, Any]:
    """Extract complete causal W1 white-box grammar dict at bar index t using window [t-window+1..t]."""
    t = int(t)
    if t < 0 or t >= base.n:
        raise IndexError(f"bar index {t} out of range [0, {base.n})")

    side = int(side_override) if side_override is not None else int(base.s_ref[t])
    if side not in (-1, 1):
        out: dict[str, Any] = {
            "w1_valid": False,
            "direction_undefined": True,
            "s_ref": 0,
            "window": int(window),
            "event_order_signature": "DIRECTION_UNDEFINED",
        }
        for col in W1_SCHEMA["w1_full"] + ["f_prob_5_5", "f_tdm_5_5", "f_relief_5_5"]:
            out[col] = math.nan
        return out

    w0 = max(0, t - int(window) + 1)
    out = {
        "w1_valid": bool(base.valid_atr[t]),
        "direction_undefined": False,
        "s_ref": int(side),
        "window": int(window),
    }

    # Block A: turning points per MA
    turns: dict[int, dict[str, Any]] = {}
    for p in MA_POOL_W1:
        u_p = float(side) * base.v_star[p]
        td = _detect_causal_turn(u_p, base.ma_rel[p], base.atr14, w0, t, side)
        turns[p] = td
        out[f"a_vcur_{p}"] = td["v_cur"]
        out[f"a_accel2b_{p}"] = td["accel_2b"]
        out[f"a_accel_state_{p}"] = td["accel_state"]
        out[f"a_turn_conf_{p}"] = td["confirmed"]
        out[f"a_onset_age_{p}"] = td["onset_age"]
        out[f"a_confirm_age_{p}"] = td["confirm_age"]
        out[f"a_impulse_{p}"] = td["impulse"]
        out[f"a_pre_slope_{p}"] = td["pre_slope_mean"]

    # Sub-wave decoupling N_sub(5|10)
    out.update(_extract_subwaves_5_10(base, w0, t, side))

    # Block B: cascade ordering Delta_tau_pq = clip(tau_p - tau_q, -24, +24)
    # Note: u_p < u_q (p turned before q) <=> tau_p > tau_q <=> Delta_tau_pq > 0!
    dtau_map: dict[tuple[int, int], float] = {}
    for p, q in CASCADE_PAIRS:
        tp = turns[p]["confirm_age"]
        tq = turns[q]["confirm_age"]
        if math.isfinite(tp) and math.isfinite(tq):
            dtau = float(np.clip(tp - tq, -24.0, 24.0))
            osgn = 1.0 if (tp - tq) >= 2.0 else (-1.0 if (tq - tp) >= 2.0 else 0.0)
        else:
            dtau = math.nan
            osgn = math.nan
        dtau_map[(p, q)] = dtau
        out[f"b_dtau_{p}_{q}"] = dtau
        out[f"b_order_sign_{p}_{q}"] = osgn

    # EventOrderSignature (strictly kinematic, zero argmax role shortcut)
    v60_recent = float(side) * base.v_star[60][max(w0, t - 11) : t + 1]
    slow_established = bool(
        v60_recent.size >= 12
        and np.isfinite(v60_recent).all()
        and (v60_recent > 0.0).all()
    ) or (
        math.isfinite(turns[60]["confirm_age"])
        and turns[60]["confirm_age"] >= 12.0
        and math.isfinite(turns[60]["v_cur"])
        and turns[60]["v_cur"] > 0.0
    )
    tau5 = turns[5]["confirm_age"]
    tau10 = turns[10]["confirm_age"]
    tau20 = turns[20]["confirm_age"]
    mid_before_fast = (
        math.isfinite(tau5)
        and tau5 <= 10.0
        and (
            (math.isfinite(tau20) and tau20 >= tau5 + 2.0)
            or (math.isfinite(tau10) and tau10 >= tau5 + 2.0)
        )
    )
    fast_surge = (
        (math.isfinite(dtau_map[(5, 10)]) and math.isfinite(dtau_map[(10, 20)]) and dtau_map[(5, 10)] >= 2.0 and dtau_map[(10, 20)] >= 2.0)
        or (math.isfinite(dtau_map[(10, 20)]) and math.isfinite(dtau_map[(20, 60)]) and dtau_map[(10, 20)] >= 2.0 and dtau_map[(20, 60)] >= 2.0)
    )
    sync_ign = (
        math.isfinite(tau5)
        and math.isfinite(tau10)
        and math.isfinite(tau20)
        and (max(tau5, tau10, tau20) - min(tau5, tau10, tau20) <= 2.0)
    )

    if slow_established and mid_before_fast:
        sig_name, sig_code = "SLOW_ESTABLISHED_MID_S_FAST_TRIGGER", 1.0
    elif fast_surge:
        sig_name, sig_code = "FAST_SURGE_SLOW_FOLLOW", 2.0
    elif sync_ign:
        sig_name, sig_code = "SYNC_IGNITION", 3.0
    else:
        sig_name, sig_code = "INCOMPLETE_OR_UNCERTAIN", 0.0

    out["event_order_signature"] = sig_name
    out["b_sig_code"] = sig_code
    out["b_sig_slow_mid_fast"] = 1.0 if sig_code == 1.0 else 0.0
    out["b_sig_fast_surge"] = 1.0 if sig_code == 2.0 else 0.0
    out["b_sig_sync_ignition"] = 1.0 if sig_code == 3.0 else 0.0

    # Block F: Exiting-window kinetics (reusing exact context_extensions.project_single_ma formula)
    f_prob_map: dict[tuple[int, int], float] = {}
    for p in MA_POOL_W1:
        for k in BLOCK_F_HORIZONS:
            status_f, prob_f, tdm_f, rel_f = _fast_block_f_single(base, t, side, p, k)
            f_prob_map[(p, k)] = prob_f
            out[f"f_prob_{p}_{k}"] = prob_f
            out[f"f_tdm_{p}_{k}"] = tdm_f
            out[f"f_relief_{p}_{k}"] = rel_f
            if p == 5 and k == 5:
                out["f_5_5_status"] = status_f

    # Block C: Causal Steady_Rail_Support
    for p, q in RAIL_PAIRS:
        out.update(_extract_steady_rail(base, w0, t, side, p, q, f_prob_map[(q, 3)]))

    # Block D: Fan breathing
    for fname, fperiods in FAN_SPECS.items():
        out.update(_extract_fan_breathing(base, w0, t, side, fname, fperiods, int(window)))

    return out


def verify_block_f_against_context_extensions(
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    t: int,
    side: int,
) -> dict[str, Any]:
    """Direct value-for-value verification against quant_lib.self_learner.phase3_atlas.context_extensions."""
    n = len(close_p)
    o_ts = np.arange(n, dtype=np.int64) * 3600 + 1500000000
    c_ts = o_ts + 3600
    cache = SeriesFeatureCache.from_arrays(
        open_ts=o_ts,
        close_ts=c_ts,
        open_p=open_p,
        high_p=high_p,
        low_p=low_p,
        close_p=close_p,
        tf_seconds=3600,
        tick=1.0,
        symbol="SYNTH",
        timeframe="60m",
    )
    base = compute_w1_series_base(open_p, high_p, low_p, close_p)
    w1_row = extract_w1_at_bar(base, t, window=128, side_override=side)

    max_prob_err = 0.0
    max_tdm_err = 0.0
    max_rel_err = 0.0
    degenerate_ok = True
    for p in MA_POOL_W1:
        for k in BLOCK_F_HORIZONS:
            ref = project_single_ma(cache, t, side, p, k, sigma_price=float(cache.atr14[t]))
            got_p = w1_row[f"f_prob_{p}_{k}"]
            got_t = w1_row[f"f_tdm_{p}_{k}"]
            got_r = w1_row[f"f_relief_{p}_{k}"]
            if k >= p:
                if ref.status != "k_ge_p_degenerate" or not (math.isnan(got_p) and math.isnan(got_t) and math.isnan(got_r)):
                    degenerate_ok = False
            elif ref.status == "ok":
                max_prob_err = max(max_prob_err, abs(got_p - float(ref.vol_null_probability)))
                max_tdm_err = max(max_tdm_err, abs(got_t - float(ref.vector[0])))
                max_rel_err = max(max_rel_err, abs(got_r - float(ref.vector[2])))
    return {
        "max_prob_err": max_prob_err,
        "max_tdm_err": max_tdm_err,
        "max_rel_err": max_rel_err,
        "degenerate_k_ge_p_ok": degenerate_ok,
        "f_5_5_is_nan": math.isnan(w1_row["f_prob_5_5"]),
        "f_5_5_status": w1_row.get("f_5_5_status"),
    }


def w1_rows_to_matrix(rows: Sequence[Mapping[str, Any]], cols: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
    """Convert list of W1 dicts to (X float64, valid_mask bool) for specified columns."""
    X = np.empty((len(rows), len(cols)), dtype=np.float64)
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            v = r.get(c, math.nan)
            X[i, j] = math.nan if v is None else float(v)
    valid = np.isfinite(X)
    return X, valid
