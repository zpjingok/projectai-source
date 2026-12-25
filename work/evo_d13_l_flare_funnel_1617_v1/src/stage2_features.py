"""Stage 2: 68 causal physical quality features (G1..G6) + 64x24 GPU movie tensor."""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from stage1_flares import MA_PERIODS, _roll_mean

HTF_MAPPING = {
    "10m": ("60m", "240m"),
    "15m": ("60m", "240m"),
    "30m": ("240m", "1d"),
    "60m": ("240m", "1d"),
}

FEATURE_NAMES: List[str] = [
    # G1: Local River Order & Tangle (12)
    "g1_ma60_120_gap", "g1_ma60_vel", "g1_ma120_vel", "g1_river_aligned",
    "g1_close_vs_river_mid", "g1_close_above_river", "g1_is_inside_river_tangle",
    "g1_kendall_tau8", "g1_kendall_tau_mid_slow", "g1_slow_crosses_w32",
    "g1_fan_spread_3_120", "g1_ma20_vs_ma60_gap",
    # G2: HTF Causal Resonance (12)
    "g2_htf1_ready", "g2_htf1_ma20_35_gap", "g2_htf1_ma20_vel", "g2_htf1_ma35_vel",
    "g2_htf1_inside_river_tangle", "g2_htf1_er10_signed", "g2_htf1_er10_abs",
    "g2_htf1_close_vs_ma20", "g2_htf2_ready", "g2_htf2_ma5_20_gap",
    "g2_htf2_ma10_vel", "g2_htf2_er10_signed",
    # G3: Backbone [20, 35, 50] 32-frame Straightness vs Dome (10)
    "g3_ma20_straight_r2", "g3_ma35_straight_r2", "g3_ma20_lin_slope",
    "g3_ma35_lin_slope", "g3_ma20_acc_mean16", "g3_ma35_acc_mean16",
    "g3_is_curved_dome", "g3_gap_20_35_std32", "g3_gap_20_35_mono32",
    "g3_ma35_50_gap",
    # G4: Fast Line [3, 5, 10] S-Curve Silkiness vs Sawtooth (10)
    "g4_ma3_jerk_energy16", "g4_ma5_jerk_energy16", "g4_ma3_sign_flips16",
    "g4_ma5_sign_flips16", "g4_prior_push_24", "g4_pullback_depth_ratio",
    "g4_pullback_bars", "g4_turn_vel_ratio", "g4_fast_gap_3_10", "g4_fast_vel_sync",
    # G5: Mechanical Deduction Wall Tailwind/Headwind (13)
    "g5_ded_ma10_k1", "g5_ded_ma10_k3", "g5_ded_ma10_k5",
    "g5_ded_ma20_k1", "g5_ded_ma20_k3", "g5_ded_ma20_k5",
    "g5_ded_ma35_k1", "g5_ded_ma35_k3", "g5_ded_ma35_k5",
    "g5_ded_ma60_k1", "g5_ded_ma60_k3", "g5_ded_ma60_k5",
    "g5_tailwind_share",
    # G6: ME Cleanliness & Entry Sweet Spot (11)
    "g6_amp_ticks", "g6_risk_ticks", "g6_body_ratio_w20", "g6_wick_spike_w20",
    "g6_er_w20", "g6_er_w20_signed", "g6_dist_close_ma20", "g6_dist_close_ma20_abs",
    "g6_bar_dir_body_ratio", "g6_bar_range_atr", "g6_family_count",
]

MOVIE_CHANNELS: List[str] = (
    ["rel_open", "rel_fav_ext", "rel_adv_ext", "rel_close"]
    + [f"rel_ma{p}" for p in MA_PERIODS]
    + [f"vel_ma{p}" for p in MA_PERIODS]
    + ["gap_3_10", "gap_20_35", "gap_60_120", "bar_range_atr"]
)

_X32 = np.arange(32, dtype=np.float64)
_X32_C = _X32 - _X32.mean()
_X32_SS = float(np.sum(_X32_C ** 2))


def _lin_r2_slope(y: np.ndarray) -> Tuple[float, float]:
    """Closed-form OLS R^2 and slope over length-32 vector."""
    if len(y) != 32 or not np.all(np.isfinite(y)):
        return 0.0, 0.0
    yc = y - y.mean()
    ss_y = float(np.sum(yc ** 2))
    if ss_y <= 1e-18:
        return 0.0, 0.0
    cov = float(np.sum(_X32_C * yc))
    slope = cov / _X32_SS
    r2 = (cov * cov) / (_X32_SS * ss_y)
    return float(np.clip(r2, 0.0, 1.0)), float(slope)


def _kendall_tau_a(vals: np.ndarray, direction: float) -> float:
    """Signed Kendall tau-a against descending order (fast > slow for s=+1)."""
    valid = vals[np.isfinite(vals)]
    k = len(valid)
    if k < 2:
        return 0.0
    sv = direction * valid
    conc = 0
    disc = 0
    total = k * (k - 1) // 2
    for i in range(k - 1):
        diff = sv[i] - sv[i + 1:]
        conc += int(np.sum(diff > 0.0))
        disc += int(np.sum(diff < 0.0))
    return float(conc - disc) / float(total)


def precompute_htf_segment_table(htf_seg: pd.DataFrame) -> Dict[str, np.ndarray]:
    """Compute strictly causal HTF indicators on one (symbol, segment_id) HTF slice."""
    h = htf_seg["high"].to_numpy(dtype=np.float64)
    l = htf_seg["low"].to_numpy(dtype=np.float64)
    c = htf_seg["close"].to_numpy(dtype=np.float64)
    cts = htf_seg["close_ts"].to_numpy(dtype=np.int64)
    m = len(c)
    tr = np.empty(m, dtype=np.float64)
    tr[0] = h[0] - l[0]
    if m > 1:
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr14 = _roll_mean(tr, 14)
    atr20 = _roll_mean(tr, 20)
    ma5 = _roll_mean(c, 5)
    ma10 = _roll_mean(c, 10)
    ma20 = _roll_mean(c, 20)
    ma35 = _roll_mean(c, 35)
    ma60 = _roll_mean(c, 60)
    ma120 = _roll_mean(c, 120)

    def _vel(arr: np.ndarray) -> np.ndarray:
        v = np.full(m, np.nan, dtype=np.float64)
        if m > 1:
            v[1:] = arr[1:] - arr[:-1]
        return v

    dc = np.zeros(m, dtype=np.float64)
    if m > 1:
        dc[1:] = np.abs(c[1:] - c[:-1])
    cs_dc = np.concatenate([[0.0], np.cumsum(dc)])
    er10_raw = np.full(m, np.nan, dtype=np.float64)
    if m > 10:
        path10 = np.maximum(cs_dc[11:] - cs_dc[1:-10], 1e-9)
        er10_raw[10:] = (c[10:] - c[:-10]) / path10

    return {
        "close_ts": cts, "c": c, "atr14": atr14, "atr20": atr20,
        "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma35": ma35, "ma60": ma60, "ma120": ma120,
        "v10": _vel(ma10), "v20": _vel(ma20), "v35": _vel(ma35),
        "er10_raw": er10_raw,
    }


def _mount_htf_features(
    htf_tbl: Dict[str, np.ndarray] | None,
    bar_close_ts: int,
    direction: float,
    is_secondary: bool,
) -> Tuple[float, ...]:
    """Mount latest closed HTF bar (htf_close_ts <= bar_close_ts) strictly causally."""
    if htf_tbl is None or len(htf_tbl["close_ts"]) == 0:
        return (0.0, 0.0, 0.0, 0.0) if is_secondary else (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    pos = int(np.searchsorted(htf_tbl["close_ts"], bar_close_ts, side="right")) - 1
    if pos < 0:
        return (0.0, 0.0, 0.0, 0.0) if is_secondary else (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    if is_secondary:
        a = htf_tbl["atr14"][pos]
        m5, m20, v10, er = htf_tbl["ma5"][pos], htf_tbl["ma20"][pos], htf_tbl["v10"][pos], htf_tbl["er10_raw"][pos]
        if not (np.isfinite(a) and a > 0.0 and np.isfinite(m5) and np.isfinite(m20) and np.isfinite(v10)):
            return (0.0, 0.0, 0.0, 0.0)
        return (
            1.0,
            float(direction * (m5 - m20) / a),
            float(direction * v10 / a),
            float(direction * er) if np.isfinite(er) else 0.0,
        )
    a = htf_tbl["atr20"][pos]
    m20, m35 = htf_tbl["ma20"][pos], htf_tbl["ma35"][pos]
    v20, v35 = htf_tbl["v20"][pos], htf_tbl["v35"][pos]
    m60, m120 = htf_tbl["ma60"][pos], htf_tbl["ma120"][pos]
    c_h, er = htf_tbl["c"][pos], htf_tbl["er10_raw"][pos]
    if not (np.isfinite(a) and a > 0.0 and np.isfinite(m20) and np.isfinite(m35) and np.isfinite(v20)):
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    gap20_35 = float(direction * (m20 - m35) / a)
    tangle = 0.0
    if np.isfinite(m60) and np.isfinite(m120):
        lo_r, hi_r = min(m60, m120) - 0.25 * a, max(m60, m120) + 0.25 * a
        if (lo_r <= c_h <= hi_r) or (lo_r <= m20 <= hi_r):
            tangle = 1.0
    elif abs(gap20_35) < 0.15:
        tangle = 1.0
    er_s = float(direction * er) if np.isfinite(er) else 0.0
    return (
        1.0,
        gap20_35,
        float(direction * v20 / a),
        float(direction * v35 / a) if np.isfinite(v35) else 0.0,
        tangle,
        er_s,
        abs(er_s),
        float(direction * (c_h - m20) / a),
    )


def extract_stage2_features_and_movies(
    indices: np.ndarray,
    kin: Dict,
    r1: np.ndarray,
    close_ts: np.ndarray,
    fam_count: np.ndarray,
    direction: int,
    htf1_tbl: Dict[str, np.ndarray] | None,
    htf2_tbl: Dict[str, np.ndarray] | None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Extract 68 causal features and (N, 64, 24) float32 causal movie tensor for flares."""
    n = len(indices)
    feats = np.zeros((n, len(FEATURE_NAMES)), dtype=np.float64)
    movies = np.zeros((n, 64, len(MOVIE_CHANNELS)), dtype=np.float32)
    if n == 0:
        return feats, movies

    s = float(direction)
    o, h, l, c = kin["o"], kin["h"], kin["l"], kin["c"]
    a = kin["atr60"]
    tick = kin["tick_size"]
    mas, vels, accs, jerks = kin["mas"], kin["vels"], kin["accs"], kin["jerks"]
    fav_p = h if direction == 1 else l
    adv_p = l if direction == 1 else h

    def _safe(v: float) -> float:
        return float(v) if np.isfinite(v) else 0.0

    for row_i, i_raw in enumerate(indices):
        i = int(i_raw)
        ai = float(a[i])
        ci = float(c[i])
        inv_a = 1.0 / ai

        # --- G1: River order & tangle ---
        m60, m120 = mas[60][i], mas[120][i]
        v60, v120 = vels[60][i], vels[120][i]
        m20, m35, m50, m3 = mas[20][i], mas[35][i], mas[50][i], mas[3][i]
        has_riv = np.isfinite(m60) and np.isfinite(m120)
        g1_gap = _safe(s * (m60 - m120) * inv_a) if has_riv else 0.0
        g1_v60 = _safe(s * v60 * inv_a)
        g1_v120 = _safe(s * v120 * inv_a)
        g1_aligned = 1.0 if (has_riv and g1_gap > 0.0 and g1_v60 > 0.0) else 0.0
        g1_mid = _safe(s * (ci - 0.5 * (m60 + m120)) * inv_a) if has_riv else _safe(s * (ci - m60) * inv_a)
        if has_riv:
            fwd_riv = max(m60, m120) if direction == 1 else min(m60, m120)
            g1_above = 1.0 if s * (ci - fwd_riv) > 0.0 else 0.0
            lo_r, hi_r = min(m60, m120) - 0.25 * ai, max(m60, m120) + 0.25 * ai
            w16 = max(0, i - 15)
            d_riv = mas[60][w16: i + 1] - mas[120][w16: i + 1]
            riv_cross = bool(np.any(d_riv[1:] * d_riv[:-1] <= 0.0)) if len(d_riv) > 1 and np.all(np.isfinite(d_riv)) else False
            g1_tangle = 1.0 if ((lo_r <= ci <= hi_r) or (lo_r <= m20 <= hi_r) or (lo_r <= m35 <= hi_r) or riv_cross) else 0.0
        else:
            g1_above = 1.0 if (np.isfinite(m60) and s * (ci - m60) > 0.0) else 0.0
            g1_tangle = 1.0 if (np.isfinite(m60) and abs(ci - m60) <= 0.35 * ai) else 0.0

        vals8 = np.array([mas[p][i] for p in MA_PERIODS], dtype=np.float64)
        tau8 = _kendall_tau_a(vals8, s)
        tau_ms = _kendall_tau_a(vals8[3:], s)

        w32 = max(0, i - 31)
        crosses = 0
        for p1, p2 in ((20, 35), (35, 60), (60, 120)):
            diff = mas[p1][w32: i + 1] - mas[p2][w32: i + 1]
            ok = np.isfinite(diff[:-1]) & np.isfinite(diff[1:])
            if np.any(ok):
                crosses += int(np.sum((diff[:-1][ok] * diff[1:][ok]) <= 0.0))
        g1_spread = _safe(s * (m3 - m120) * inv_a) if np.isfinite(m120) else _safe(s * (m3 - m60) * inv_a)
        g1_20_60 = _safe(s * (m20 - m60) * inv_a)

        # --- G2: HTF causal resonance ---
        h1 = _mount_htf_features(htf1_tbl, int(close_ts[i]), s, is_secondary=False)
        h2 = _mount_htf_features(htf2_tbl, int(close_ts[i]), s, is_secondary=True)

        # --- G3: Backbone straightness vs dome ---
        if i >= 31:
            r2_20, sl20 = _lin_r2_slope(mas[20][i - 31: i + 1])
            r2_35, sl35 = _lin_r2_slope(mas[35][i - 31: i + 1])
            g2035 = s * (mas[20][i - 31: i + 1] - mas[35][i - 31: i + 1]) * inv_a
            if np.all(np.isfinite(g2035)):
                g3_std = float(np.std(g2035))
                g3_mono = float(np.mean((g2035[1:] > 0.0) & (g2035[1:] >= g2035[:-1] - 0.01)))
            else:
                g3_std, g3_mono = 0.0, 0.0
        else:
            r2_20, sl20, r2_35, sl35, g3_std, g3_mono = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

        w16_s = max(0, i - 15)
        a20_w = s * accs[20][w16_s: i + 1] * inv_a
        a35_w = s * accs[35][w16_s: i + 1] * inv_a
        g3_acc20 = float(np.nanmean(a20_w)) if np.any(np.isfinite(a20_w)) else 0.0
        g3_acc35 = float(np.nanmean(a35_w)) if np.any(np.isfinite(a35_w)) else 0.0
        v20_early = float(np.nanmean(s * vels[20][max(0, i - 24): max(1, i - 8)])) if i >= 10 else 0.0
        v20_now = _safe(s * vels[20][i])
        g3_dome = 1.0 if (g3_acc20 < -0.002 and (r2_20 < 0.85 or (v20_early > 0.0 and v20_now < 0.5 * v20_early))) else 0.0
        g3_35_50 = _safe(s * (m35 - m50) * inv_a)

        # --- G4: Fast-line S-curve silkiness vs sawtooth ---
        j3 = jerks[3][w16_s: i + 1] * inv_a
        j5 = jerks[5][w16_s: i + 1] * inv_a
        g4_j3 = float(np.sqrt(np.nanmean(j3 * j3))) if np.any(np.isfinite(j3)) else 0.0
        g4_j5 = float(np.sqrt(np.nanmean(j5 * j5))) if np.any(np.isfinite(j5)) else 0.0
        v3_w = vels[3][w16_s: i + 1]
        v5_w = vels[5][w16_s: i + 1]
        g4_flips3 = float(np.sum((v3_w[1:] * v3_w[:-1]) < 0.0)) / 15.0 if len(v3_w) > 1 else 0.0
        g4_flips5 = float(np.sum((v5_w[1:] * v5_w[:-1]) < 0.0)) / 15.0 if len(v5_w) > 1 else 0.0

        w24_s = max(0, i - 24)
        sc24 = s * c[w24_s: i + 1]
        rmin24 = np.minimum.accumulate(sc24)
        prior_push = float(np.max(sc24 - rmin24) * inv_a) if len(sc24) > 1 else 0.0
        sc16 = s * c[w16_s: i]
        if len(sc16) > 0:
            pk_pos = int(np.argmax(sc16))
            pk_val = float(sc16[pk_pos])
            dip_min = float(np.min(sc16[pk_pos:]))
            pb_depth = (pk_val - dip_min) * inv_a
            pb_ratio = pb_depth / max(prior_push, 0.5)
            pb_bars = float(len(sc16) - pk_pos) / 16.0
        else:
            pb_ratio, pb_bars = 0.0, 0.0
        v3_rms = float(np.sqrt(np.nanmean(v3_w[:-1] ** 2))) if len(v3_w) > 1 and np.any(np.isfinite(v3_w[:-1])) else 0.01 * ai
        g4_turn_r = _safe(s * vels[3][i] / max(v3_rms, 0.01 * ai))
        g4_gap3_10 = _safe(s * (mas[3][i] - mas[10][i]) * inv_a)
        g4_vsync = _safe(min(s * vels[3][i], s * vels[5][i], s * vels[10][i]) * inv_a)

        # --- G5: Mechanical deduction wall (exact match to -s * EXT deduct_threshold) ---
        deds = []
        for p_n in (10, 20, 35, 60):
            for k_step in (1, 3, 5):
                if i - p_n + 1 >= 0:
                    roll_mean = float(np.mean(c[i - p_n + 1: i - p_n + k_step + 1]))
                    deds.append(s * (ci - roll_mean) * inv_a)
                else:
                    deds.append(0.0)
        tw_share = float(np.mean([1.0 if d > 0.0 else 0.0 for d in deds]))

        # --- G6: ME cleanliness & entry sweet spot ---
        amp_t = min(_safe(kin["amp_ticks"][i]), 200.0)
        risk_t = min(_safe(r1[i] / tick), 300.0)
        br20 = _safe(kin["body_ratio_w20"][i])
        wk20 = _safe(kin["wick_spike_w20"][i])
        er20 = _safe(kin["er_w20"][i])
        er20_s = _safe(s * kin["er_w20_raw"][i])
        d_ma20 = _safe(s * (ci - m20) * inv_a)
        dir_body = float(s * (ci - o[i]) / max(h[i] - l[i], tick))
        bar_rng_a = float((h[i] - l[i]) * inv_a)

        feats[row_i, :] = [
            g1_gap, g1_v60, g1_v120, g1_aligned, g1_mid, g1_above, g1_tangle,
            tau8, tau_ms, float(crosses) / 10.0, g1_spread, g1_20_60,
            *h1, *h2,
            r2_20, r2_35, s * sl20 * inv_a, s * sl35 * inv_a, g3_acc20, g3_acc35,
            g3_dome, g3_std, g3_mono, g3_35_50,
            g4_j3, g4_j5, g4_flips3, g4_flips5, prior_push, pb_ratio, pb_bars,
            g4_turn_r, g4_gap3_10, g4_vsync,
            *deds, tw_share,
            amp_t, risk_t, br20, wk20, er20, er20_s, d_ma20, abs(d_ma20),
            dir_body, bar_rng_a, float(fam_count[i]),
        ]

        # --- 64-frame x 24-channel causal movie tensor (front zero-padded if i < 63) ---
        start_f = max(0, i - 63)
        flen = i - start_f + 1
        pad = 64 - flen
        sl = slice(start_f, i + 1)
        movies[row_i, pad:, 0] = (s * (o[sl] - ci) * inv_a).astype(np.float32)
        movies[row_i, pad:, 1] = (s * (fav_p[sl] - ci) * inv_a).astype(np.float32)
        movies[row_i, pad:, 2] = (s * (adv_p[sl] - ci) * inv_a).astype(np.float32)
        movies[row_i, pad:, 3] = (s * (c[sl] - ci) * inv_a).astype(np.float32)
        for ch_k, p in enumerate(MA_PERIODS):
            mv = np.nan_to_num(s * (mas[p][sl] - ci) * inv_a, nan=0.0)
            vv = np.nan_to_num(s * vels[p][sl] * inv_a, nan=0.0)
            movies[row_i, pad:, 4 + ch_k] = mv.astype(np.float32)
            movies[row_i, pad:, 12 + ch_k] = vv.astype(np.float32)
        movies[row_i, pad:, 20] = np.nan_to_num(s * (mas[3][sl] - mas[10][sl]) * inv_a, nan=0.0).astype(np.float32)
        movies[row_i, pad:, 21] = np.nan_to_num(s * (mas[20][sl] - mas[35][sl]) * inv_a, nan=0.0).astype(np.float32)
        movies[row_i, pad:, 22] = np.nan_to_num(s * (mas[60][sl] - mas[120][sl]) * inv_a, nan=0.0).astype(np.float32)
        movies[row_i, pad:, 23] = ((h[sl] - l[sl]) * inv_a).astype(np.float32)

    return np.nan_to_num(feats, nan=0.0, posinf=0.0, neginf=0.0), movies
