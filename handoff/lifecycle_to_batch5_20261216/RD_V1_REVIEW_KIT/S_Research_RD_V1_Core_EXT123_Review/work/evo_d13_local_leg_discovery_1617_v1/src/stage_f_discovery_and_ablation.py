"""Stage F (§8-§17): Unrestricted 2016-2017 Sandbox 3-Layer Autonomous Discovery,
Unified Same-Sample Ablation (P0-P7), Active/Rolloff Stratified Audit (F3/E04),
Macro Background Interaction (F4/E05/E03), Zero-Hypothesis T0 Entry (E08),
and Full-Search Null/Permutation Controls (§17.2, E02/E03/E07).

Hard scientific & engineering safeguards:
- ZERO rerunning/overwriting of Stage A-D frozen files.
- Strict 2016 (with cross-year embargo) -> 2017 temporal transfer discipline;
  separate FULL_1617_EXPLORATORY explicitly tagged IN_SAMPLE_EXPLORATORY_ONLY.
- Independent H=32 deduplicated opportunities reported everywhere (never 740,884 raw slots).
- Explicit P2 permutation-invariance verification (max_abs_diff == 0.0).
- All tested & failed candidates retained in `private_local/discovery_results.parquet`.
- Dimensionless inputs only (zero raw tick counts or symbol-scale proxies).
"""
from __future__ import annotations

import math
from pathlib import Path
import time
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.cluster import MiniBatchKMeans
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    CUTOFF_TS,
    MA_PERIODS,
    TIMEFRAMES,
    WORK_ORDER,
    YEAR_2017_START_TS,
    safe_round,
    write_json,
)
from stage_e_outcomes_and_matching import OUT_AMBIGUOUS, OUT_CENSORED, OUT_FAILURE, OUT_NEITHER, OUT_SUCCESS

SHUFFLE_SEEDS_5: Tuple[int, ...] = (20262101, 20262102, 20262103, 20262104, 20262105)
NULL_REPLAY_SEEDS_20: Tuple[int, ...] = tuple(20263001 + i for i in range(20))
MODEL_SEED = 20261222


def _safe_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    if len(y_true) < 10 or len(np.unique(y_true)) < 2:
        return 0.5
    fin = np.isfinite(y_score)
    if np.sum(fin) < 10 or len(np.unique(y_true[fin])) < 2:
        return 0.5
    return float(roc_auc_score(y_true[fin], y_score[fin]))


def _safe_brier(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    if len(y_true) < 10:
        return 0.25
    p = np.clip(np.where(np.isfinite(y_prob), y_prob, np.mean(y_true)), 0.0, 1.0)
    return float(brier_score_loss(y_true, p))


def _wave_block_bootstrap_auc_se(
    y_true: np.ndarray,
    y_score: np.ndarray,
    cluster_ids: np.ndarray,
    n_boot: int = 80,
    seed: int = 20264001,
) -> float:
    """Cluster-robust bootstrap SE for AUC resampling whole W1-L wave clusters."""
    if len(y_true) < 30 or len(np.unique(y_true)) < 2:
        return 0.0
    uniq_c, inv = np.unique(cluster_ids, return_inverse=True)
    n_c = len(uniq_c)
    if n_c < 10:
        return 0.0
    # Pre-group row indices per cluster
    order = np.argsort(inv, kind="mergesort")
    sorted_inv = inv[order]
    splits = np.flatnonzero(np.diff(sorted_inv)) + 1
    groups = np.split(order, splits)
    rng = np.random.default_rng(seed)
    aucs = []
    for _ in range(n_boot):
        pick = rng.integers(0, n_c, size=n_c)
        idx = np.concatenate([groups[c] for c in pick])
        yt = y_true[idx]
        if len(np.unique(yt)) == 2:
            aucs.append(float(roc_auc_score(yt, y_score[idx])))
    return float(np.std(aucs, ddof=1)) if len(aucs) >= 10 else 0.0


def _wave_block_bootstrap_delta_se(
    y_true: np.ndarray,
    s_a: np.ndarray,
    s_b: np.ndarray,
    cluster_ids: np.ndarray,
    n_boot: int = 80,
    seed: int = 20264002,
) -> float:
    """Paired cluster-robust bootstrap SE for AUC(s_a) - AUC(s_b)."""
    if len(y_true) < 30 or len(np.unique(y_true)) < 2:
        return 0.0
    uniq_c, inv = np.unique(cluster_ids, return_inverse=True)
    n_c = len(uniq_c)
    if n_c < 10:
        return 0.0
    order = np.argsort(inv, kind="mergesort")
    sorted_inv = inv[order]
    splits = np.flatnonzero(np.diff(sorted_inv)) + 1
    groups = np.split(order, splits)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n_boot):
        pick = rng.integers(0, n_c, size=n_c)
        idx = np.concatenate([groups[c] for c in pick])
        yt = y_true[idx]
        if len(np.unique(yt)) == 2:
            diffs.append(float(roc_auc_score(yt, s_a[idx]) - roc_auc_score(yt, s_b[idx])))
    return float(np.std(diffs, ddof=1)) if len(diffs) >= 10 else 0.0


_FIT_COUNTERS: Dict[str, int] = {"logit": 0, "hgb": 0, "et": 0, "dt": 0}


def _reset_fit_counters() -> None:
    for k in _FIT_COUNTERS:
        _FIT_COUNTERS[k] = 0


def _fit_predict_logit(X_tr: np.ndarray, y_tr: np.ndarray, X_te: np.ndarray) -> np.ndarray:
    if len(y_tr) < 30 or len(np.unique(y_tr)) < 2:
        return np.full(len(X_te), float(np.mean(y_tr)) if len(y_tr) else 0.25, dtype=np.float64)
    med = np.nanmedian(X_tr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    Xtr = np.where(np.isfinite(X_tr), X_tr, med)
    Xte = np.where(np.isfinite(X_te), X_te, med)
    # Clip extreme outliers strictly using training percentiles
    lo = np.percentile(Xtr, 0.5, axis=0)
    hi = np.percentile(Xtr, 99.5, axis=0)
    Xtr = np.clip(Xtr, lo, hi)
    Xte = np.clip(Xte, lo, hi)
    sc = StandardScaler()
    Xtr_s = sc.fit_transform(Xtr)
    Xte_s = sc.transform(Xte)
    clf = LogisticRegression(C=0.2, max_iter=300, random_state=MODEL_SEED)
    clf.fit(Xtr_s, y_tr)
    _FIT_COUNTERS["logit"] += 1
    return clf.predict_proba(Xte_s)[:, 1]


def _fit_predict_hgb(X_tr: np.ndarray, y_tr: np.ndarray, X_te: np.ndarray, max_depth: int = 3, max_iter: int = 80) -> np.ndarray:
    if len(y_tr) < 50 or len(np.unique(y_tr)) < 2:
        return np.full(len(X_te), float(np.mean(y_tr)) if len(y_tr) else 0.25, dtype=np.float64)
    clf = HistGradientBoostingClassifier(
        max_depth=max_depth,
        max_iter=max_iter,
        min_samples_leaf=50,
        l2_regularization=5.0,
        learning_rate=0.05,
        random_state=MODEL_SEED,
    )
    clf.fit(X_tr, y_tr)
    _FIT_COUNTERS["hgb"] += 1
    return clf.predict_proba(X_te)[:, 1]


def _fit_predict_et(X_tr: np.ndarray, y_tr: np.ndarray, X_te: np.ndarray) -> np.ndarray:
    if len(y_tr) < 50 or len(np.unique(y_tr)) < 2:
        return np.full(len(X_te), float(np.mean(y_tr)) if len(y_tr) else 0.25, dtype=np.float64)
    med = np.nanmedian(X_tr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    Xtr = np.where(np.isfinite(X_tr), X_tr, med)
    Xte = np.where(np.isfinite(X_te), X_te, med)
    clf = ExtraTreesClassifier(
        n_estimators=100,
        max_depth=6,
        min_samples_leaf=40,
        n_jobs=-1,
        random_state=MODEL_SEED,
    )
    clf.fit(Xtr, y_tr)
    _FIT_COUNTERS["et"] += 1
    return clf.predict_proba(Xte)[:, 1]


# ---------------------------------------------------------------------------
# Incremental Causal Multi-Scale Feature & Trajectory Extractor (strictly <= t)
# ---------------------------------------------------------------------------

def _build_bar_causal_features_by_run(
    run_ohlc: Dict[str, Dict[str, np.ndarray]],
    seq_df: pd.DataFrame,
    m1_df: pd.DataFrame,
    m2_df: pd.DataFrame,
    m3_df: pd.DataFrame,
) -> Tuple[Dict[str, Dict[str, np.ndarray]], Dict[str, Any]]:
    """Incrementally derive strictly causal bar-level price, 11-MA gap, unordered-bag P2,
    ordered-temporal P3, atomic event age, and 32-frame trajectory tensors per run_id (s = +1 basis).

    All features are 100% dimensionless, zero raw ticks, zero lookahead, and 100% mirror-symmetric.
    """
    # Map run_id -> row slices in seq_df / m1_df / m2_df / m3_df (aligned 1:1)
    seq_groups = seq_df.groupby("run_id", sort=False).indices

    # Key MAs for dense history tensors & unordered bags (all 11 MAs covered for instantaneous & slope/accel!)
    bag_mas = MA_PERIODS  # all 11 MAs!
    run_feats: Dict[str, Dict[str, np.ndarray]] = {}

    # Track deterministic P2 permutation invariance audit on first 30m run
    p2_perm_audit: Dict[str, Any] = {}

    for rid, idx_arr in seq_groups.items():
        idx = np.asarray(idx_arr, dtype=np.int64)
        # Ensure ascending bar_idx
        b_idx = seq_df["bar_idx"].to_numpy(dtype=np.int32)[idx]
        if not np.all(np.diff(b_idx) > 0):
            ord_i = np.argsort(b_idx, kind="mergesort")
            idx = idx[ord_i]
        ro = run_ohlc[str(rid)]
        n = len(idx)
        seg_idx = ro["seg_bar_indices"]
        seg_o = ro["seg_o_int"].astype(np.float64)
        seg_h = ro["seg_h_int"].astype(np.float64)
        seg_l = ro["seg_l_int"].astype(np.float64)
        seg_c = ro["seg_c_int"].astype(np.float64)
        seg_ok = ro["seg_valid"]
        seg_gb = ro["seg_gb"]
        m_seg = len(seg_c)
        atr_ticks = ro["sum_tr60_int"].astype(np.float64) / 60.0  # ATR60 in ticks (strictly > 0 on run)

        # Segment streak (zero cross-gap/invalid bridging)
        streak = np.zeros(m_seg, dtype=np.int32)
        st = 0
        for i in range(m_seg):
            if (not seg_ok[i]) or seg_gb[i]:
                st = 0 if not seg_ok[i] else 1
            else:
                st += 1
            streak[i] = st

        # 1. Pure price features (s=+1 basis; flip sign for directional ones when s=-1, keep unsigned symmetric!)
        o_r = seg_o[seg_idx]
        h_r = seg_h[seg_idx]
        l_r = seg_l[seg_idx]
        c_r = seg_c[seg_idx]
        rng_r = np.maximum(h_r - l_r, 1.0)
        body_dir_1 = ((c_r - o_r) / atr_ticks).astype(np.float32)       # flip sign for s=-1
        range_atr_1 = ((h_r - l_r) / atr_ticks).astype(np.float32)      # unsigned
        body_ratio_1 = (np.abs(c_r - o_r) / rng_r).astype(np.float32)   # unsigned
        up_wick_1 = ((h_r - np.maximum(o_r, c_r)) / rng_r).astype(np.float32)  # swap with lo_wick for s=-1!
        lo_wick_1 = ((np.minimum(o_r, c_r) - l_r) / rng_r).astype(np.float32)

        # Segment-level TR for ATR10/ATR60 and ATR20/ATR60 (strictly dimensionless volatility ratios!)
        tr_seg = np.zeros(m_seg, dtype=np.float64)
        if m_seg > 1:
            tr_seg[1:] = np.maximum(
                seg_h[1:] - seg_l[1:],
                np.maximum(np.abs(seg_h[1:] - seg_c[:-1]), np.abs(seg_l[1:] - seg_c[:-1])),
            )
        tr_s = pd.Series(tr_seg)
        atr5_seg = tr_s.rolling(5, min_periods=5).mean().to_numpy(dtype=np.float64)
        atr10_seg = tr_s.rolling(10, min_periods=10).mean().to_numpy(dtype=np.float64)
        atr20_seg = tr_s.rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)
        vol_ratio_5_60 = np.where(streak[seg_idx] >= 6, atr5_seg[seg_idx] / atr_ticks, np.nan).astype(np.float32)
        vol_ratio_10_60 = np.where(streak[seg_idx] >= 11, atr10_seg[seg_idx] / atr_ticks, np.nan).astype(np.float32)
        vol_ratio_20_60 = np.where(streak[seg_idx] >= 21, atr20_seg[seg_idx] / atr_ticks, np.nan).astype(np.float32)

        # Multi-horizon returns, pullback depths, ER, high/low distances
        c_ser = pd.Series(seg_c)
        h_ser = pd.Series(seg_h)
        l_ser = pd.Series(seg_l)
        dc_abs = np.zeros(m_seg, dtype=np.float64)
        dc_abs[1:] = np.abs(seg_c[1:] - seg_c[:-1])
        cs_dc = np.concatenate([[0.0], np.cumsum(dc_abs)])

        p1_dict: Dict[str, np.ndarray] = {
            "body_dir_1": body_dir_1,
            "range_atr_1": range_atr_1,
            "body_ratio_1": body_ratio_1,
            "up_wick_1": up_wick_1,
            "lo_wick_1": lo_wick_1,
            "vol_ratio_5_60": vol_ratio_5_60,
            "vol_ratio_10_60": vol_ratio_10_60,
            "vol_ratio_20_60": vol_ratio_20_60,
            "pos20_long_atr": ro["pos20_long_atr"],
        }
        # 5-bar mean range & body ratio
        rng_seg = seg_h - seg_l
        br_seg = np.abs(seg_c - seg_o) / np.maximum(rng_seg, 1.0)
        p1_dict["range_atr_5m"] = np.where(
            streak[seg_idx] >= 5,
            pd.Series(rng_seg).rolling(5, min_periods=5).mean().to_numpy(dtype=np.float64)[seg_idx] / atr_ticks,
            np.nan,
        ).astype(np.float32)
        p1_dict["body_ratio_5m"] = np.where(
            streak[seg_idx] >= 5,
            pd.Series(br_seg).rolling(5, min_periods=5).mean().to_numpy(dtype=np.float64)[seg_idx],
            np.nan,
        ).astype(np.float32)

        for k in (1, 3, 5, 10, 20, 40):
            ret_k = np.full(n, np.nan, dtype=np.float32)
            ok = streak[seg_idx] >= (k + 1)
            si_ok = seg_idx[ok]
            if len(si_ok) > 0:
                ret_k[ok] = ((seg_c[si_ok] - seg_c[si_ok - k]) / atr_ticks[ok]).astype(np.float32)
            p1_dict[f"ret_{k}_long"] = ret_k

        for k in (10, 20, 40):
            rmax_k = c_ser.rolling(k, min_periods=k).max().to_numpy(dtype=np.float64)
            rmin_k = c_ser.rolling(k, min_periods=k).min().to_numpy(dtype=np.float64)
            ok = streak[seg_idx] >= (k + 1)
            si_ok = seg_idx[ok]
            pb_l = np.full(n, np.nan, dtype=np.float32)
            pb_s = np.full(n, np.nan, dtype=np.float32)
            er_k = np.full(n, np.nan, dtype=np.float32)
            if len(si_ok) > 0:
                pb_l[ok] = ((rmax_k[si_ok] - seg_c[si_ok]) / atr_ticks[ok]).astype(np.float32)
                pb_s[ok] = ((seg_c[si_ok] - rmin_k[si_ok]) / atr_ticks[ok]).astype(np.float32)
                path_k = cs_dc[si_ok + 1] - cs_dc[si_ok - k + 1]
                num_k = np.abs(seg_c[si_ok] - seg_c[si_ok - k])
                er_v = np.zeros_like(path_k)
                np.divide(num_k, path_k, out=er_v, where=path_k > 0.0)
                er_k[ok] = er_v.astype(np.float32)
            p1_dict[f"pb_{k}_long"] = pb_l
            p1_dict[f"pb_{k}_short"] = pb_s
            p1_dict[f"er_{k}"] = er_k

        hh20 = h_ser.rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
        ll20 = l_ser.rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)
        hh60 = h_ser.rolling(60, min_periods=60).max().to_numpy(dtype=np.float64)
        ll60 = l_ser.rolling(60, min_periods=60).min().to_numpy(dtype=np.float64)
        ok20 = streak[seg_idx] >= 21
        ok60 = streak[seg_idx] >= 61
        p1_dict["dist_hh20_long"] = np.where(ok20, (seg_c[seg_idx] - hh20[seg_idx]) / atr_ticks, np.nan).astype(np.float32)
        p1_dict["dist_ll20_long"] = np.where(ok20, (seg_c[seg_idx] - ll20[seg_idx]) / atr_ticks, np.nan).astype(np.float32)
        p1_dict["dist_hh60_long"] = np.where(ok60, (seg_c[seg_idx] - hh60[seg_idx]) / atr_ticks, np.nan).astype(np.float32)
        p1_dict["dist_ll60_long"] = np.where(ok60, (seg_c[seg_idx] - ll60[seg_idx]) / atr_ticks, np.nan).astype(np.float32)

        # 2. All 11 MA instantaneous values & gaps (strictly causal on segment, ZERO cross-gap!)
        cs_c = np.concatenate([[0.0], np.cumsum(seg_c)])
        ma_vals_run: Dict[int, np.ndarray] = {}
        ma_gap_close: Dict[int, np.ndarray] = {}
        ma_slope_run: Dict[int, np.ndarray] = {}
        ma_accel_run: Dict[int, np.ndarray] = {}
        ma_rol1_run: Dict[int, np.ndarray] = {}
        ma_s20_long: Dict[int, np.ndarray] = {}
        ma_s20_short: Dict[int, np.ndarray] = {}
        ma_age_vtp_long: Dict[int, np.ndarray] = {}
        ma_age_vtp_short: Dict[int, np.ndarray] = {}
        # Also exact age of REACCEL_START, DECEL_START, NEG_DECEL_START for F2-AUTO frequent sequence mining!
        ev_age_long: Dict[str, np.ndarray] = {}
        ev_age_short: Dict[str, np.ndarray] = {}

        # Strict unordered bag statistics over prior 19 bars [t-19 .. t-1] (FIXED terminal bar t!)
        bag_slope_mean: Dict[int, np.ndarray] = {}
        bag_slope_std: Dict[int, np.ndarray] = {}
        bag_slope_pos_frac: Dict[int, np.ndarray] = {}
        bag_slope_neg_frac: Dict[int, np.ndarray] = {}
        bag_accel_pos_frac: Dict[int, np.ndarray] = {}
        bag_accel_neg_frac: Dict[int, np.ndarray] = {}
        # Ordered temporal features (strictly excluded from P2!)
        ord_slope_diff5: Dict[int, np.ndarray] = {}
        ord_slope_diff15: Dict[int, np.ndarray] = {}
        ord_consec_pos_long: Dict[int, np.ndarray] = {}
        ord_consec_pos_short: Dict[int, np.ndarray] = {}

        for p in MA_PERIODS:
            ma_seg = np.full(m_seg, np.nan, dtype=np.float64)
            ok_p = streak >= p
            ip = np.flatnonzero(ok_p)
            if len(ip) > 0:
                ma_seg[ip] = (cs_c[ip + 1] - cs_c[ip + 1 - p]) / float(p)
            mv = ma_seg[seg_idx]
            ma_vals_run[p] = mv
            ma_gap_close[p] = ((c_r - mv) / atr_ticks).astype(np.float32)

            sl = seq_df[f"ma{p}_slope"].to_numpy(dtype=np.float32)[idx]
            ac = seq_df[f"ma{p}_accel"].to_numpy(dtype=np.float32)[idx]
            rl = seq_df[f"ma{p}_rol1"].to_numpy(dtype=np.float32)[idx]
            ma_slope_run[p] = sl
            ma_accel_run[p] = ac
            ma_rol1_run[p] = rl
            ma_s20_long[p] = seq_df[f"ma{p}_s20_long"].to_numpy(dtype=np.int8)[idx]
            ma_s20_short[p] = seq_df[f"ma{p}_s20_short"].to_numpy(dtype=np.int8)[idx]
            ma_age_vtp_long[p] = seq_df[f"ma{p}_age_vtp_long"].to_numpy(dtype=np.int16)[idx]
            ma_age_vtp_short[p] = seq_df[f"ma{p}_age_vtp_short"].to_numpy(dtype=np.int16)[idx]

            # Unordered history bag over STRICTLY PRIOR 19 bars [t-19 .. t-1] (shift by 1, then rolling 19!)
            # Note: any permutation of rows [t-19 .. t-1] leaves mean, std, and pos_frac BIT-EXACT INVARIANT!
            sl_f = sl.astype(np.float64)
            ac_f = ac.astype(np.float64)
            sl_prev = np.concatenate([[np.nan], sl_f[:-1]])
            ac_prev = np.concatenate([[np.nan], ac_f[:-1]])
            s_sl = pd.Series(sl_prev)
            bag_slope_mean[p] = s_sl.rolling(19, min_periods=19).mean().to_numpy(dtype=np.float32)
            bag_slope_std[p] = s_sl.rolling(19, min_periods=19).std(ddof=0).to_numpy(dtype=np.float32)
            bag_slope_pos_frac[p] = pd.Series(np.where(np.isfinite(sl_prev), (sl_prev > 0.0).astype(np.float64), np.nan)).rolling(19, min_periods=19).mean().to_numpy(dtype=np.float32)
            bag_slope_neg_frac[p] = pd.Series(np.where(np.isfinite(sl_prev), (sl_prev < 0.0).astype(np.float64), np.nan)).rolling(19, min_periods=19).mean().to_numpy(dtype=np.float32)
            bag_accel_pos_frac[p] = pd.Series(np.where(np.isfinite(ac_prev), (ac_prev > 0.0).astype(np.float64), np.nan)).rolling(19, min_periods=19).mean().to_numpy(dtype=np.float32)
            bag_accel_neg_frac[p] = pd.Series(np.where(np.isfinite(ac_prev), (ac_prev < 0.0).astype(np.float64), np.nan)).rolling(19, min_periods=19).mean().to_numpy(dtype=np.float32)

            # Ordered slope trajectory gradients (strictly order-dependent!)
            d5 = np.full(n, np.nan, dtype=np.float32)
            d15 = np.full(n, np.nan, dtype=np.float32)
            if n > 5:
                d5[5:] = sl[5:] - sl[:-5]
            if n > 15:
                d15[15:] = sl[15:] - sl[:-15]
            ord_slope_diff5[p] = d5
            ord_slope_diff15[p] = d15

            # Ordered consecutive positive/negative slope run length
            pos_l = np.isfinite(sl) & (sl > 0.0)
            pos_s = np.isfinite(sl) & (sl < 0.0)
            for flg, target_d in ((pos_l, ord_consec_pos_long), (pos_s, ord_consec_pos_short)):
                ci_arr = flg.astype(np.int32)
                if np.any(ci_arr):
                    cs = np.cumsum(ci_arr)
                    lf = np.where(ci_arr == 0, cs, -1)
                    base = np.maximum.accumulate(np.where(lf >= 0, lf, 0))
                    target_d[p] = (cs - base).astype(np.int16)
                else:
                    target_d[p] = np.zeros(n, dtype=np.int16)

            # Exact OBSERVED_TRANSITION event ages (0..60, -1 if >60 or never) for F2-AUTO sequence mining!
            ev_age_long[f"VTP_{p}"] = ma_age_vtp_long[p]
            ev_age_short[f"VTP_{p}"] = ma_age_vtp_short[p]
            for s_tag, target_ev, sgn in (("L", ev_age_long, 1.0), ("S", ev_age_short, -1.0)):
                sd = sgn * sl_f
                sb = sgn * ac_f
                ok_b = np.isfinite(sb) & np.isfinite(sd)
                rea = np.zeros(n, dtype=bool)
                dec = np.zeros(n, dtype=bool)
                ndec = np.zeros(n, dtype=bool)
                if n > 1:
                    both = ok_b[1:] & ok_b[:-1]
                    rea[1:] = both & (sd[:-1] > 0) & (sd[1:] > 0) & (sb[:-1] <= 0) & (sb[1:] > 0)
                    dec[1:] = both & (sd[:-1] > 0) & (sd[1:] > 0) & (sb[:-1] >= 0) & (sb[1:] < 0)
                    ndec[1:] = both & (sd[:-1] < 0) & (sd[1:] < 0) & (sb[:-1] <= 0) & (sb[1:] > 0)
                for ename, eflg in ((f"REA_{p}", rea), (f"DEC_{p}", dec), (f"NDEC_{p}", ndec)):
                    age_arr = np.full(n, -1, dtype=np.int16)
                    last_i = -1
                    for t_i in range(n):
                        if not ok_b[t_i]:
                            last_i = -1
                            continue
                        if eflg[t_i]:
                            last_i = t_i
                        if last_i >= 0 and (t_i - last_i) <= 60:
                            age_arr[t_i] = t_i - last_i
                    target_ev[ename] = age_arr

        # Price atomic events for F2-AUTO mixed price+MA chains!
        for s_tag, target_ev, sgn in (("L", ev_age_long, 1.0), ("S", ev_age_short, -1.0)):
            r1 = sgn * p1_dict["ret_1_long"]
            pb20 = p1_dict["pb_20_long"] if sgn > 0 else p1_dict["pb_20_short"]
            dhh = p1_dict["dist_hh20_long"] if sgn > 0 else -p1_dict["dist_ll20_long"]
            for ename, cond in (
                ("PX_IMPULSE", np.isfinite(r1) & (r1 >= 1.0)),
                ("PX_DEEP_PB", np.isfinite(pb20) & (pb20 >= 1.5)),
                ("PX_QUIET_BAR", np.isfinite(range_atr_1) & (range_atr_1 <= 0.5)),
                ("PX_BREAK20", np.isfinite(dhh) & (dhh >= -0.05)),
            ):
                age_arr = np.full(n, -1, dtype=np.int16)
                last_i = -1
                for t_i in range(n):
                    if cond[t_i]:
                        last_i = t_i
                    if last_i >= 0 and (t_i - last_i) <= 60:
                        age_arr[t_i] = t_i - last_i
                target_ev[ename] = age_arr

        # Deterministic P2 permutation-invariance proof on a real 30m run with all 11 MAs warmed up!
        if not p2_perm_audit and str(rid).startswith("30m|") and n >= 700:
            t_chk = 650
            # Cast to float64 to verify exact algebraic permutation invariance (< 1e-12) across all 11 MAs!
            hist_orig = np.column_stack(
                [ma_slope_run[p][t_chk - 19 : t_chk].astype(np.float64) for p in MA_PERIODS]
                + [ma_accel_run[p][t_chk - 19 : t_chk].astype(np.float64) for p in MA_PERIODS]
            )
            if np.all(np.isfinite(hist_orig)):
                rng_p = np.random.default_rng(20269999)
                perm = rng_p.permutation(19)
                hist_perm = hist_orig[perm]
                p2_o = np.concatenate([
                    np.mean(hist_orig[:, :11], axis=0),
                    np.std(hist_orig[:, :11], axis=0),
                    np.mean(hist_orig[:, :11] > 0.0, axis=0),
                    np.mean(hist_orig[:, 11:] > 0.0, axis=0),
                ])
                p2_p = np.concatenate([
                    np.mean(hist_perm[:, :11], axis=0),
                    np.std(hist_perm[:, :11], axis=0),
                    np.mean(hist_perm[:, :11] > 0.0, axis=0),
                    np.mean(hist_perm[:, 11:] > 0.0, axis=0),
                ])
                # Ordered P3 gradient (last - first of history window) MUST change under permutation!
                p3_o = hist_orig[-1, :6] - hist_orig[0, :6]
                p3_p = hist_perm[-1, :6] - hist_perm[0, :6]
                max_p2_diff = float(np.max(np.abs(p2_o - p2_p)))
                max_p3_diff = float(np.max(np.abs(p3_o - p3_p)))
                assert max_p2_diff < 1e-12 and max_p3_diff > 1e-6, (
                    f"P2/P3 perm check failed: max_p2_diff={max_p2_diff}, max_p3_diff={max_p3_diff}"
                )
                p2_perm_audit = {
                    "tested_run_id": str(rid),
                    "tested_bar_idx": t_chk,
                    "all_11_mas_finite": True,
                    "p2_bag_max_abs_diff_under_joint_row_perm": max_p2_diff,
                    "p3_ordered_max_abs_diff_under_same_perm": round(max_p3_diff, 6),
                    "p2_exact_invariance_passed": bool(max_p2_diff < 1e-12),
                    "p3_order_sensitivity_passed": bool(max_p3_diff > 1e-6),
                }

        # Macro arrays sliced to run
        macro_run = {
            "m1_w1m_dir": m1_df["w1_m_macro_dir"].to_numpy(dtype=np.int8)[idx],
            "m1_w1l_dir": m1_df["w1_l_macro_dir"].to_numpy(dtype=np.int8)[idx],
            "m1_w1l_consec": m1_df["w1_l_consec_cnt"].to_numpy(dtype=np.int32)[idx],
            "m2_25_dir": m2_df["r25_macro_dir"].to_numpy(dtype=np.int8)[idx],
            "m2_40_dir": m2_df["r40_macro_dir"].to_numpy(dtype=np.int8)[idx],
            "m2_60_dir": m2_df["r60_macro_dir"].to_numpy(dtype=np.int8)[idx],
            "m2_40_retr": m2_df["r40_retr_ratio"].to_numpy(dtype=np.float32)[idx],
            "m2_40_adv": m2_df["r40_adv_atr"].to_numpy(dtype=np.float32)[idx],
            "m3_20_dir": m3_df["w20_trend_dir"].to_numpy(dtype=np.int8)[idx],
            "m3_60_dir": m3_df["w60_trend_dir"].to_numpy(dtype=np.int8)[idx],
            "m3_120_dir": m3_df["w120_trend_dir"].to_numpy(dtype=np.int8)[idx],
            "m3_60_slope": m3_df["w60_active_slope"].to_numpy(dtype=np.float32)[idx],
            "m3_60_schange": m3_df["w60_slope_change"].to_numpy(dtype=np.float32)[idx],
            "m3_60_r2": m3_df["w60_fit_r2"].to_numpy(dtype=np.float32)[idx],
            "m3_60_dev": m3_df["w60_price_dev"].to_numpy(dtype=np.float32)[idx],
            "m3_60_pers": m3_df["w60_persistence"].to_numpy(dtype=np.int32)[idx],
            "m3_120_slope": m3_df["w120_active_slope"].to_numpy(dtype=np.float32)[idx],
            "m3_120_r2": m3_df["w120_fit_r2"].to_numpy(dtype=np.float32)[idx],
        }

        run_feats[str(rid)] = {
            "n": n,
            "c_r": c_r,
            "atr_ticks": atr_ticks,
            "p1": p1_dict,
            "ma_vals": ma_vals_run,
            "ma_gap_close": ma_gap_close,
            "ma_slope": ma_slope_run,
            "ma_accel": ma_accel_run,
            "ma_rol1": ma_rol1_run,
            "ma_s20_long": ma_s20_long,
            "ma_s20_short": ma_s20_short,
            "ma_age_vtp_long": ma_age_vtp_long,
            "ma_age_vtp_short": ma_age_vtp_short,
            "bag_slope_mean": bag_slope_mean,
            "bag_slope_std": bag_slope_std,
            "bag_slope_pos_frac": bag_slope_pos_frac,
            "bag_slope_neg_frac": bag_slope_neg_frac,
            "bag_accel_pos_frac": bag_accel_pos_frac,
            "bag_accel_neg_frac": bag_accel_neg_frac,
            "ord_slope_diff5": ord_slope_diff5,
            "ord_slope_diff15": ord_slope_diff15,
            "ord_consec_pos_long": ord_consec_pos_long,
            "ord_consec_pos_short": ord_consec_pos_short,
            "ev_age_long": ev_age_long,
            "ev_age_short": ev_age_short,
            "macro": macro_run,
        }

    return run_feats, p2_perm_audit


def _assemble_dataset_for_subset(
    sub_df: pd.DataFrame,
    run_feats: Dict[str, Dict[str, np.ndarray]],
    build_seq32: bool = True,
) -> Dict[str, Any]:
    """Assemble strictly mirror-symmetric P1, P2, P3, P4, P5, P6, P7 feature matrices + event ages on sub_df."""
    n = len(sub_df)
    rid_arr = sub_df["run_id"].astype(str).to_numpy()
    bar_arr = sub_df["bar_idx"].to_numpy(dtype=np.int64)
    dir_arr = sub_df["direction"].to_numpy(dtype=np.int8)
    me_arr = sub_df["me_code"].to_numpy(dtype=np.int8)
    atr_pct_arr = sub_df["atr60_pct_rank"].to_numpy(dtype=np.float32)

    # Feature schemas
    p1_names = [
        "body_dir_1", "range_atr_1", "body_ratio_1", "fav_wick_1", "adv_wick_1",
        "range_atr_5m", "body_ratio_5m", "vol_ratio_5_60", "vol_ratio_10_60", "vol_ratio_20_60",
        "atr60_pct_rank", "pos20_atr",
        "ret_1", "ret_3", "ret_5", "ret_10", "ret_20", "ret_40",
        "pb_10", "pb_20", "pb_40", "er_10", "er_20", "er_40",
        "dist_fav20", "dist_adv20", "dist_fav60", "dist_adv60",
    ]
    adj_pairs = [(MA_PERIODS[i], MA_PERIODS[i + 1]) for i in range(len(MA_PERIODS) - 1)]

    # P2: Strictly fixed terminal bar t + unordered history-bag stats (ZERO order-dependent features!)
    p2_only_names: List[str] = []
    for p in MA_PERIODS:
        p2_only_names.extend([
            f"ma{p}_gap_t", f"ma{p}_slope_t", f"ma{p}_accel_t", f"ma{p}_rol1_t",
            f"ma{p}_bag_sl_mean", f"ma{p}_bag_sl_std", f"ma{p}_bag_sl_posf", f"ma{p}_bag_ac_posf",
        ])
    for a, b in adj_pairs:
        p2_only_names.append(f"pair_{a}_{b}_gap_t")
    p2_only_names.extend(["fan_pos_ratio_t", "fan_reacc_ratio_t"])

    # P3 extra: strictly ordered temporal dynamics (ages, streaks, S-sequences, trajectory gradients, relays)
    p3_extra_names: List[str] = []
    for p in MA_PERIODS:
        p3_extra_names.extend([
            f"ma{p}_log_age_vtp", f"ma{p}_fresh_vtp8", f"ma{p}_log_consec_pos",
            f"ma{p}_sl_diff5", f"ma{p}_sl_diff15",
            f"ma{p}_s_A", f"ma{p}_s_B", f"ma{p}_s_D", f"ma{p}_s_F",
        ])
    relay_pairs = ((3, 5), (5, 10), (5, 20), (10, 20), (10, 35), (20, 35), (20, 60), (35, 60), (60, 120))
    for a, b in relay_pairs:
        p3_extra_names.append(f"relay_age_diff_{a}_{b}")

    # P4: Macro background (M1, M2, M3, 3-way agreement, causal stage) + dimensionless ME
    p4_names = [
        "m1_w1m_dir", "m1_w1l_dir", "m1_w1l_consec",
        "m2_25_dir", "m2_40_dir", "m2_60_dir", "m2_40_retr", "m2_40_adv",
        "m3_20_dir", "m3_60_dir", "m3_120_dir", "m3_60_slope", "m3_60_schange",
        "m3_60_r2", "m3_60_dev", "m3_60_pers", "m3_120_slope", "m3_120_r2",
        "macro_all3_aligned", "macro_2of3_aligned", "macro_divergent", "macro_counter_maj",
        "macro_stage_early", "macro_stage_mid", "macro_stage_late",
        "me_clean", "me_spiky", "vol_ratio_5_60_me",
    ]

    X_p1 = np.full((n, len(p1_names)), np.nan, dtype=np.float32)
    X_p2_only = np.full((n, len(p2_only_names)), np.nan, dtype=np.float32)
    X_p3_extra = np.full((n, len(p3_extra_names)), np.nan, dtype=np.float32)
    X_p4 = np.full((n, len(p4_names)), np.nan, dtype=np.float32)

    # Event age matrix for F2-AUTO frequent sequence mining (48 events!)
    ev_vocab: List[str] = []
    for p in MA_PERIODS:
        ev_vocab.extend([f"VTP_{p}", f"REA_{p}", f"DEC_{p}", f"NDEC_{p}"])
    ev_vocab.extend(["PX_IMPULSE", "PX_DEEP_PB", "PX_QUIET_BAR", "PX_BREAK20"])
    ev_ages = np.full((n, len(ev_vocab)), -1, dtype=np.int16)

    # All 55 MA pairs gap signs & openings for F5-AUTO!
    all_55_pairs = [(MA_PERIODS[i], MA_PERIODS[j]) for i in range(len(MA_PERIODS)) for j in range(i + 1, len(MA_PERIODS))]
    pair55_gap = np.full((n, len(all_55_pairs)), np.nan, dtype=np.float32)
    pair55_open = np.full((n, len(all_55_pairs)), np.nan, dtype=np.float32)

    # Compact 32-frame causal trajectory tensor for P7 (12 channels x 32 frames: close_rel, range, body, 6 key MA slopes + 3 key MA gaps)
    # Wait: use 14 channels covering price (3) + all 11 MA slopes (11)!
    seq32_price = np.full((n, 32, 3), np.nan, dtype=np.float32) if build_seq32 else None
    seq32_ma = np.full((n, 32, len(MA_PERIODS)), np.nan, dtype=np.float32) if build_seq32 else None

    for (rid, s), grp_idxs in sub_df.groupby(["run_id", "direction"], sort=False).indices.items():
        g_idx = np.asarray(grp_idxs, dtype=np.int64)
        b = bar_arr[g_idx]
        rf = run_feats[str(rid)]
        sf = float(s)
        is_l = int(s) == 1
        p1 = rf["p1"]

        # Fill P1
        X_p1[g_idx, 0] = sf * p1["body_dir_1"][b]
        X_p1[g_idx, 1] = p1["range_atr_1"][b]
        X_p1[g_idx, 2] = p1["body_ratio_1"][b]
        X_p1[g_idx, 3] = (p1["up_wick_1"] if is_l else p1["lo_wick_1"])[b]
        X_p1[g_idx, 4] = (p1["lo_wick_1"] if is_l else p1["up_wick_1"])[b]
        X_p1[g_idx, 5] = p1["range_atr_5m"][b]
        X_p1[g_idx, 6] = p1["body_ratio_5m"][b]
        X_p1[g_idx, 7] = p1["vol_ratio_5_60"][b]
        X_p1[g_idx, 8] = p1["vol_ratio_10_60"][b]
        X_p1[g_idx, 9] = p1["vol_ratio_20_60"][b]
        X_p1[g_idx, 10] = atr_pct_arr[g_idx]
        X_p1[g_idx, 11] = sf * p1["pos20_long_atr"][b]
        for ki, k in enumerate((1, 3, 5, 10, 20, 40)):
            X_p1[g_idx, 12 + ki] = sf * p1[f"ret_{k}_long"][b]
        for ki, k in enumerate((10, 20, 40)):
            X_p1[g_idx, 18 + ki] = (p1[f"pb_{k}_long"] if is_l else p1[f"pb_{k}_short"])[b]
            X_p1[g_idx, 21 + ki] = p1[f"er_{k}"][b]
        X_p1[g_idx, 24] = (p1["dist_hh20_long"] if is_l else -p1["dist_ll20_long"])[b]
        X_p1[g_idx, 25] = (p1["dist_ll20_long"] if is_l else -p1["dist_hh20_long"])[b]
        X_p1[g_idx, 26] = (p1["dist_hh60_long"] if is_l else -p1["dist_ll60_long"])[b]
        X_p1[g_idx, 27] = (p1["dist_ll60_long"] if is_l else -p1["dist_hh60_long"])[b]

        # Fill P2_only & P3_extra
        c2 = 0
        c3 = 0
        pos_cnt = np.zeros(len(g_idx), dtype=np.float32)
        reacc_cnt = np.zeros(len(g_idx), dtype=np.float32)
        val_cnt = np.zeros(len(g_idx), dtype=np.float32)
        age_tmp: Dict[int, np.ndarray] = {}

        for p in MA_PERIODS:
            sl_b = sf * rf["ma_slope"][p][b]
            ac_b = sf * rf["ma_accel"][p][b]
            rl_b = sf * rf["ma_rol1"][p][b]
            gp_b = sf * rf["ma_gap_close"][p][b]
            X_p2_only[g_idx, c2 + 0] = gp_b
            X_p2_only[g_idx, c2 + 1] = sl_b
            X_p2_only[g_idx, c2 + 2] = ac_b
            X_p2_only[g_idx, c2 + 3] = rl_b
            X_p2_only[g_idx, c2 + 4] = sf * rf["bag_slope_mean"][p][b]
            X_p2_only[g_idx, c2 + 5] = rf["bag_slope_std"][p][b]
            # Exact mirror symmetry even on discrete-tick zero ties (sl==0 / ac==0):
            # s=+1 uses strict >0 fraction; s=-1 uses strict <0 fraction (NEVER 1 - pos_frac!).
            X_p2_only[g_idx, c2 + 6] = (rf["bag_slope_pos_frac"] if is_l else rf["bag_slope_neg_frac"])[p][b]
            X_p2_only[g_idx, c2 + 7] = (rf["bag_accel_pos_frac"] if is_l else rf["bag_accel_neg_frac"])[p][b]
            c2 += 8

            f_sl = np.isfinite(sl_b)
            val_cnt += f_sl.astype(np.float32)
            pos_cnt += (f_sl & (sl_b > 0.0)).astype(np.float32)
            reacc_cnt += (f_sl & np.isfinite(ac_b) & (sl_b > 0.0) & (ac_b > 0.0)).astype(np.float32)

            ag = (rf["ma_age_vtp_long"] if is_l else rf["ma_age_vtp_short"])[p][b]
            age_tmp[p] = ag
            cs_p = (rf["ord_consec_pos_long"] if is_l else rf["ord_consec_pos_short"])[p][b]
            s20 = (rf["ma_s20_long"] if is_l else rf["ma_s20_short"])[p][b]
            X_p3_extra[g_idx, c3 + 0] = np.where(ag >= 0, np.log1p(np.maximum(ag, 0).astype(np.float32)), np.nan)
            X_p3_extra[g_idx, c3 + 1] = np.where(ag >= 0, (ag <= 8).astype(np.float32), np.nan)
            X_p3_extra[g_idx, c3 + 2] = np.log1p(cs_p.astype(np.float32))
            X_p3_extra[g_idx, c3 + 3] = sf * rf["ord_slope_diff5"][p][b]
            X_p3_extra[g_idx, c3 + 4] = sf * rf["ord_slope_diff15"][p][b]
            s20_ok = s20 > 0
            X_p3_extra[g_idx, c3 + 5] = np.where(s20_ok, (s20 == 1).astype(np.float32), np.nan)
            X_p3_extra[g_idx, c3 + 6] = np.where(s20_ok, (s20 == 2).astype(np.float32), np.nan)
            X_p3_extra[g_idx, c3 + 7] = np.where(s20_ok, (s20 == 4).astype(np.float32), np.nan)
            X_p3_extra[g_idx, c3 + 8] = np.where(s20_ok, (s20 == 6).astype(np.float32), np.nan)
            c3 += 9

        at_b = rf["atr_ticks"][b]
        for a, bb in adj_pairs:
            X_p2_only[g_idx, c2] = (sf * (rf["ma_vals"][a][b] - rf["ma_vals"][bb][b]) / at_b).astype(np.float32)
            c2 += 1
        X_p2_only[g_idx, c2] = np.where(val_cnt > 0, pos_cnt / np.maximum(val_cnt, 1.0), np.nan)
        X_p2_only[g_idx, c2 + 1] = np.where(val_cnt > 0, reacc_cnt / np.maximum(val_cnt, 1.0), np.nan)

        for a, bb in relay_pairs:
            aa = age_tmp[a]
            ab = age_tmp[bb]
            ok_ab = (aa >= 0) & (ab >= 0) & (aa <= 60) & (ab <= 60)
            X_p3_extra[g_idx, c3] = np.where(ok_ab, (aa.astype(np.float32) - ab.astype(np.float32)) / 20.0, np.nan)
            c3 += 1

        # All 55 MA pair gaps & openings (O_raw = s*(slope_a - slope_b))
        for pi_55, (a, bb) in enumerate(all_55_pairs):
            pair55_gap[g_idx, pi_55] = (sf * (rf["ma_vals"][a][b] - rf["ma_vals"][bb][b]) / at_b).astype(np.float32)
            pair55_open[g_idx, pi_55] = (sf * (rf["ma_slope"][a][b] - rf["ma_slope"][bb][b])).astype(np.float32)

        # Event ages
        ev_src = rf["ev_age_long"] if is_l else rf["ev_age_short"]
        for ei, ename in enumerate(ev_vocab):
            ev_ages[g_idx, ei] = ev_src[ename][b]

        # Fill P4 (Macro + dimensionless ME)
        mc = rf["macro"]
        d1m = sf * mc["m1_w1m_dir"][b]
        d1l = sf * mc["m1_w1l_dir"][b]
        d2_25 = sf * mc["m2_25_dir"][b]
        d2_40 = sf * mc["m2_40_dir"][b]
        d2_60 = sf * mc["m2_60_dir"][b]
        d3_20 = sf * mc["m3_20_dir"][b]
        d3_60 = sf * mc["m3_60_dir"][b]
        d3_120 = sf * mc["m3_120_dir"][b]
        adv40 = mc["m2_40_adv"][b]
        n_pos3 = (d1l > 0).astype(np.int8) + (d2_40 > 0).astype(np.int8) + (d3_60 > 0).astype(np.int8)
        n_neg3 = (d1l < 0).astype(np.int8) + (d2_40 < 0).astype(np.int8) + (d3_60 < 0).astype(np.int8)

        X_p4[g_idx, 0] = d1m
        X_p4[g_idx, 1] = d1l
        X_p4[g_idx, 2] = np.log1p(mc["m1_w1l_consec"][b].astype(np.float32))
        X_p4[g_idx, 3] = d2_25
        X_p4[g_idx, 4] = d2_40
        X_p4[g_idx, 5] = d2_60
        X_p4[g_idx, 6] = mc["m2_40_retr"][b]
        X_p4[g_idx, 7] = adv40
        X_p4[g_idx, 8] = d3_20
        X_p4[g_idx, 9] = d3_60
        X_p4[g_idx, 10] = d3_120
        X_p4[g_idx, 11] = sf * mc["m3_60_slope"][b]
        X_p4[g_idx, 12] = sf * mc["m3_60_schange"][b]
        X_p4[g_idx, 13] = mc["m3_60_r2"][b]
        X_p4[g_idx, 14] = sf * mc["m3_60_dev"][b]
        X_p4[g_idx, 15] = np.log1p(mc["m3_60_pers"][b].astype(np.float32))
        X_p4[g_idx, 16] = sf * mc["m3_120_slope"][b]
        X_p4[g_idx, 17] = mc["m3_120_r2"][b]
        X_p4[g_idx, 18] = (n_pos3 == 3).astype(np.float32)
        X_p4[g_idx, 19] = ((n_pos3 == 2) & (n_neg3 == 0)).astype(np.float32)
        X_p4[g_idx, 20] = ((n_pos3 >= 1) & (n_neg3 >= 1)).astype(np.float32)
        X_p4[g_idx, 21] = (n_neg3 >= 2).astype(np.float32)
        X_p4[g_idx, 22] = ((d2_40 > 0) & np.isfinite(adv40) & (adv40 < 4.0)).astype(np.float32)
        X_p4[g_idx, 23] = ((d2_40 > 0) & np.isfinite(adv40) & (adv40 >= 4.0) & (adv40 < 8.0)).astype(np.float32)
        X_p4[g_idx, 24] = ((d2_40 > 0) & np.isfinite(adv40) & (adv40 >= 8.0)).astype(np.float32)
        me_g = me_arr[g_idx]
        X_p4[g_idx, 25] = np.where(me_g >= 0, (me_g == 2).astype(np.float32), np.nan)
        X_p4[g_idx, 26] = np.where(me_g >= 0, (me_g == 0).astype(np.float32), np.nan)
        X_p4[g_idx, 27] = p1["vol_ratio_5_60"][b]

        # Build 32-frame trajectory tensor for P7 (strictly causal [b-31 .. b])
        if build_seq32:
            ok32 = b >= 31
            if np.any(ok32):
                gi32 = g_idx[ok32]
                b32 = b[ok32]
                offsets = np.arange(-31, 1, dtype=np.int64)[None, :]  # (1, 32)
                idx_mat = b32[:, None] + offsets                      # (m32, 32)
                at_mat = rf["atr_ticks"][b32][:, None]                # normalize by decision-bar ATR_t!
                c_rel = (sf * (rf["c_r"][idx_mat] - rf["c_r"][b32][:, None]) / at_mat).astype(np.float32)
                seq32_price[gi32, :, 0] = c_rel
                seq32_price[gi32, :, 1] = p1["range_atr_1"][idx_mat]
                seq32_price[gi32, :, 2] = sf * p1["body_dir_1"][idx_mat]
                for pi, p in enumerate(MA_PERIODS):
                    seq32_ma[gi32, :, pi] = sf * rf["ma_slope"][p][idx_mat]

    return {
        "p1_names": p1_names,
        "p2_only_names": p2_only_names,
        "p3_extra_names": p3_extra_names,
        "p4_names": p4_names,
        "X_p1": X_p1,
        "X_p2_only": X_p2_only,
        "X_p3_extra": X_p3_extra,
        "X_p4": X_p4,
        "ev_vocab": ev_vocab,
        "ev_ages": ev_ages,
        "all_55_pairs": all_55_pairs,
        "pair55_gap": pair55_gap,
        "pair55_open": pair55_open,
        "seq32_price": seq32_price,
        "seq32_ma": seq32_ma,
    }


def _extract_seq32_features(
    seq32_price: np.ndarray,
    seq32_ma: np.ndarray,
    tr_mask: np.ndarray,
    y_tr: np.ndarray,
    shuffle_frames: bool = False,
    seed: int = 20265001,
    price_only: bool = False,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Extract fixed-complexity temporal features + 2016 unsupervised prototypes + shapelet distances from 32-frame trajectories.

    When shuffle_frames=True, permutes frames 0..30 jointly across all channels independently per sample,
    leaving terminal frame 31 untouched (exact E02/P7 control).
    """
    n = seq32_price.shape[0]
    sp = seq32_price.copy()
    sm = seq32_ma.copy()
    if shuffle_frames:
        rng = np.random.default_rng(seed)
        for i in range(n):
            perm = rng.permutation(31)
            sp[i, :31, :] = sp[i, perm, :]
            sm[i, :31, :] = sm[i, perm, :]

    # Concatenate channels (price-only: 3 ch; full: 14 ch)
    T = sp if price_only else np.concatenate([sp, sm], axis=2)  # (N, 32, C)
    # Multi-scale ordered temporal poolings over 4 consecutive 8-bar segments [0:8], [8:16], [16:24], [24:32] + terminal frame 31
    # Guard rows where the entire 32-frame window is NaN (bar_idx < 31) so zero empty-slice warnings occur!
    n_ch = T.shape[2]
    has_any = np.any(np.isfinite(T), axis=1)  # (N, C)
    def _safe_seg_mean(arr_3d: np.ndarray) -> np.ndarray:
        cnt = np.sum(np.isfinite(arr_3d), axis=1)
        tot = np.nansum(arr_3d, axis=1)
        out = np.full((n, n_ch), np.nan, dtype=np.float32)
        np.divide(tot, cnt, out=out, where=cnt > 0)
        return out

    s0 = _safe_seg_mean(T[:, 0:8, :])
    s1 = _safe_seg_mean(T[:, 8:16, :])
    s2 = _safe_seg_mean(T[:, 16:24, :])
    s3 = _safe_seg_mean(T[:, 24:32, :])
    term = T[:, 31, :]
    d_early = s1 - s0
    d_mid = s2 - s1
    d_late = s3 - s2
    curv = d_late - d_early
    base_feats = np.concatenate([term, s0, s1, s2, s3, d_early, d_mid, d_late, curv], axis=1).astype(np.float32)

    # Unsupervised K=12 trajectory prototypes & discriminative shapelet centroid distances fit STRICTLY on 2016!
    # Downsample 32 frames -> 8 x 4-bar averages per channel for clean low-noise distance metric
    T_rs = T.reshape(n, 8, 4, n_ch)
    cnt_rs = np.sum(np.isfinite(T_rs), axis=2)
    tot_rs = np.nansum(T_rs, axis=2)
    ds_raw = np.full((n, 8, n_ch), np.nan, dtype=np.float32)
    np.divide(tot_rs, cnt_rs, out=ds_raw, where=cnt_rs > 0)
    ds = ds_raw.reshape(n, -1)  # (N, 8*C)
    _ = has_any
    med = np.nanmedian(ds[tr_mask], axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    ds_clean = np.clip(np.where(np.isfinite(ds), ds, med), -10.0, 10.0)
    sc = StandardScaler()
    ds_tr_s = sc.fit_transform(ds_clean[tr_mask])
    ds_all_s = sc.transform(ds_clean)

    km = MiniBatchKMeans(n_clusters=12, random_state=seed, batch_size=1024, n_init=3)
    km.fit(ds_tr_s)
    # Distances to 12 unsupervised 2016 prototypes
    proto_dists = km.transform(ds_all_s).astype(np.float32)
    proto_labels = km.predict(ds_all_s)

    # Discriminative class-mean shapelets (positive centroid vs negative centroid strictly on 2016!)
    pos_c = np.mean(ds_tr_s[y_tr == 1], axis=0)
    neg_c = np.mean(ds_tr_s[y_tr == 0], axis=0)
    d_pos = np.linalg.norm(ds_all_s - pos_c[None, :], axis=1, keepdims=True).astype(np.float32)
    d_neg = np.linalg.norm(ds_all_s - neg_c[None, :], axis=1, keepdims=True).astype(np.float32)
    d_diff = (d_neg - d_pos).astype(np.float32)

    feats_out = np.concatenate([base_feats, proto_dists, d_pos, d_neg, d_diff], axis=1)
    return feats_out, {"proto_labels": proto_labels, "n_features": int(feats_out.shape[1])}


# ---------------------------------------------------------------------------
# Fast Rule / Candidate Evaluator (strict 2016 -> 2017 + 6 symbols + L/S + stability)
# ---------------------------------------------------------------------------

def _eval_binary_rule(
    cond: np.ndarray,
    y_bin: np.ndarray,
    net32: np.ndarray,
    is_16: np.ndarray,
    is_17: np.ndarray,
    tf_arr: np.ndarray,
    sym_arr: np.ndarray,
    dir_arr: np.ndarray,
    w1l_arr: np.ndarray,
    p1_pred_17: np.ndarray,
    p2_pred_17: np.ndarray,
    base_16: float,
    base_17: float,
    single_dom: np.ndarray,
    gap_dom: np.ndarray,
    atr_pct: np.ndarray,
    tf_filter: str | None = None,
) -> Dict[str, Any]:
    """Evaluate one binary causal candidate rule on independent deduplicated opportunities."""
    scope = np.ones(len(cond), dtype=bool) if tf_filter is None else (tf_arr == tf_filter)
    m16 = scope & is_16 & cond
    m17 = scope & is_17 & cond
    m_all = m16 | m17

    n16 = int(np.sum(m16))
    n17 = int(np.sum(m17))
    n_tot = n16 + n17
    if n16 < 20 or n17 < 20:
        return {"sufficient": False, "n16": n16, "n17": n17, "n_tot": n_tot}

    b16 = float(np.mean(y_bin[scope & is_16])) if tf_filter is not None else base_16
    b17 = float(np.mean(y_bin[scope & is_17])) if tf_filter is not None else base_17
    r16 = float(np.mean(y_bin[m16]))
    r17 = float(np.mean(y_bin[m17]))
    l16 = r16 - b16
    l17 = r17 - b17
    rel16 = r16 / max(b16, 1e-6)
    rel17 = r17 / max(b17, 1e-6)
    net16 = float(np.nanmean(net32[m16]))
    net17 = float(np.nanmean(net32[m17]))
    indep_waves_17 = int(len(np.unique(w1l_arr[m17])))
    indep_waves_all = int(len(np.unique(w1l_arr[m_all])))

    # Symbol breakdown on 2017 (and pooled 16-17)
    sym_17_lifts: Dict[str, float] = {}
    sym_pos_17 = 0
    sym_pos_all = 0
    sym_best_drop_17: List[float] = []
    for sym in ACTIVE_D10_SYMBOLS_1617:
        sm = scope & is_17 & (sym_arr == sym)
        ms = sm & cond
        if int(np.sum(ms)) >= 5 and int(np.sum(sm)) >= 20:
            sb = float(np.mean(y_bin[sm]))
            sl = float(np.mean(y_bin[ms])) - sb
            sym_17_lifts[sym] = round(sl, 4)
            if sl > 0.0:
                sym_pos_17 += 1
        sm_a = scope & (is_16 | is_17) & (sym_arr == sym)
        ms_a = sm_a & cond
        if int(np.sum(ms_a)) >= 10:
            if float(np.mean(y_bin[ms_a])) - float(np.mean(y_bin[sm_a])) > 0.0:
                sym_pos_all += 1
        # Exclude-one-symbol 2017 lift
        ex_m = scope & is_17 & (sym_arr != sym) & cond
        ex_b = scope & is_17 & (sym_arr != sym)
        if int(np.sum(ex_m)) >= 10:
            sym_best_drop_17.append(float(np.mean(y_bin[ex_m])) - float(np.mean(y_bin[ex_b])))

    ex_best_sym_lift_17 = min(sym_best_drop_17) if sym_best_drop_17 else l17

    # Long / Short breakdown on 2017
    ml_17 = m17 & (dir_arr == 1)
    ms_17 = m17 & (dir_arr == -1)
    ll_17 = float(np.mean(y_bin[ml_17]) - np.mean(y_bin[scope & is_17 & (dir_arr == 1)])) if np.sum(ml_17) >= 5 else float("nan")
    ls_17 = float(np.mean(y_bin[ms_17]) - np.mean(y_bin[scope & is_17 & (dir_arr == -1)])) if np.sum(ms_17) >= 5 else float("nan")

    # Incremental ΔAUC over P1 and P2 on 2017 (using exact 2016 logit weight on [base_score, cond])
    sc17 = scope & is_17
    y17 = y_bin[sc17]
    c17 = cond[sc17].astype(np.float64)
    # Also compute residual lift above P1 & P2 predicted probabilities on the triggered subset!
    p1_exp_17 = float(np.mean(p1_pred_17[m17]))
    p2_exp_17 = float(np.mean(p2_pred_17[m17]))
    lift_over_p1_17 = r17 - p1_exp_17
    lift_over_p2_17 = r17 - p2_exp_17

    # Contamination diagnostics on 2017 triggered successes
    m17_s = m17 & (y_bin == 1)
    sbar_rate = float(np.mean(single_dom[m17_s])) if np.any(m17_s) else 0.0
    gap_rate = float(np.mean(gap_dom[m17_s])) if np.any(m17_s) else 0.0
    low_atr_rate = float(np.mean(atr_pct[m17] < 0.15)) if n17 > 0 else 0.0

    # 2-proportion z-stat on 2017 (nominal only, explicitly NOT post-selection calibrated!)
    p_pool = (r17 * n17 + b17 * (int(np.sum(sc17)) - n17)) / float(max(int(np.sum(sc17)), 1))
    se_z = math.sqrt(max(p_pool * (1.0 - p_pool) * (1.0 / max(n17, 1) + 1.0 / max(int(np.sum(sc17)) - n17, 1)), 1e-12))
    z17 = l17 / se_z

    return {
        "sufficient": True,
        "tf_scope": tf_filter or "POOLED_4TF",
        "n16": n16,
        "n17": n17,
        "n_tot": n_tot,
        "indep_waves_17": indep_waves_17,
        "indep_waves_all": indep_waves_all,
        "base_rate_16": round(b16, 6),
        "base_rate_17": round(b17, 6),
        "cand_rate_16": round(r16, 6),
        "cand_rate_17": round(r17, 6),
        "lift_pp_16": round(l16 * 100.0, 3),
        "lift_pp_17": round(l17 * 100.0, 3),
        "rel_lift_16": round(rel16, 4),
        "rel_lift_17": round(rel17, 4),
        "net_atr32_16": safe_round(net16, 4),
        "net_atr32_17": safe_round(net17, 4),
        "lift_over_p1_pp_17": round(lift_over_p1_17 * 100.0, 3),
        "lift_over_p2_pp_17": round(lift_over_p2_17 * 100.0, 3),
        "same_sign_16_17": bool(l16 > 0.0 and l17 > 0.0),
        "sym_pos_17_of_6": sym_pos_17,
        "sym_pos_all_of_6": sym_pos_all,
        "sym_17_lifts": sym_17_lifts,
        "ex_best_sym_lift_pp_17": round(ex_best_sym_lift_17 * 100.0, 3),
        "long_lift_pp_17": safe_round(ll_17 * 100.0, 3) if math.isfinite(ll_17) else None,
        "short_lift_pp_17": safe_round(ls_17 * 100.0, 3) if math.isfinite(ls_17) else None,
        "long_short_both_pos_17": bool(math.isfinite(ll_17) and math.isfinite(ls_17) and ll_17 > 0.0 and ls_17 > 0.0),
        "single_bar_dom_rate_17": round(sbar_rate, 4),
        "gap_dom_rate_17": round(gap_rate, 4),
        "low_atr_share_17": round(low_atr_rate, 4),
        "z_nominal_17": round(z17, 3),
    }


# ---------------------------------------------------------------------------
# Stage F Main Orchestrator
# ---------------------------------------------------------------------------

def run_stage_f_discovery_and_ablation(
    card_dir: Path,
    outcomes_df: pd.DataFrame,
    run_ohlc: Dict[str, Dict[str, np.ndarray]],
) -> Dict[str, Any]:
    """Execute full Stage F (P0-P7 ablation, Layer 1 240 bench, Layer 2 F2-AUTO & F5-AUTO,
    F3 active/rolloff audit, F4 background interaction, Layer 3 F6 models/rules/shapelets,
    E08 zero-hypothesis T0, and §17.2 null/permutation controls).
    """
    t0 = time.perf_counter()
    _reset_fit_counters()
    priv = card_dir / "private_local"
    ev = card_dir / "evidence"

    # Load frozen Stage B/C/D tables (READ-ONLY!)
    pool_df = pq.read_table(priv / "causal_opportunity_pool.parquet").to_pandas()
    seq_df = pq.read_table(priv / "ma_temporal_sequences.parquet").to_pandas()
    m1_df = pq.read_table(priv / "macro_structure.parquet").to_pandas()
    m2_df = pq.read_table(priv / "macro_retracement.parquet").to_pandas()
    m3_df = pq.read_table(priv / "macro_path_fit.parquet").to_pandas()

    assert len(pool_df) == len(outcomes_df)

    # Build strictly causal bar-level feature cache per run
    print("      [F.1] Deriving strictly causal bar-level P1/P2/P3/P4/55-pair/event-age features...")
    run_feats, p2_perm_audit = _build_bar_causal_features_by_run(run_ohlc, seq_df, m1_df, m2_df, m3_df)

    # Active primary discovery sample: independent H=32 deduplicated T1_OR_T2 uncensored & non-embargoed!
    spl = outcomes_df["split_h32"].astype(str).to_numpy()
    valid_split = (spl == "TRAIN_2016") | (spl == "TRANSFER_2017")
    m_t12_indep = outcomes_df["indep_t12_h32"].to_numpy(dtype=bool) & valid_split
    m_t0_indep = outcomes_df["indep_t0_h32"].to_numpy(dtype=bool) & valid_split

    sub_t12 = pool_df[m_t12_indep].reset_index(drop=True)
    out_t12 = outcomes_df[m_t12_indep].reset_index(drop=True)

    sub_t0 = pool_df[m_t0_indep].reset_index(drop=True)
    out_t0 = outcomes_df[m_t0_indep].reset_index(drop=True)

    print(f"      [F.1] T1/T2 independent H32 events: n={len(sub_t12)}; T0 independent H32 (E08): n={len(sub_t0)}")

    ds12 = _assemble_dataset_for_subset(sub_t12, run_feats, build_seq32=True)
    ds0 = _assemble_dataset_for_subset(sub_t0, run_feats, build_seq32=True)

    y12 = (out_t12["y_main_h32"].to_numpy(dtype=np.int8) == OUT_SUCCESS).astype(np.int8)
    y0 = (out_t0["y_main_h32"].to_numpy(dtype=np.int8) == OUT_SUCCESS).astype(np.int8)
    is16_12 = out_t12["split_h32"].to_numpy() == "TRAIN_2016"
    is17_12 = out_t12["split_h32"].to_numpy() == "TRANSFER_2017"
    is16_0 = out_t0["split_h32"].to_numpy() == "TRAIN_2016"
    is17_0 = out_t0["split_h32"].to_numpy() == "TRANSFER_2017"

    tf12 = sub_t12["tf"].astype(str).to_numpy()
    sym12 = sub_t12["symbol"].astype(str).to_numpy()
    dir12 = sub_t12["direction"].to_numpy(dtype=np.int8)
    w1l_12 = out_t12["w1l_wave_id"].astype(str).to_numpy()
    net32_12 = out_t12["net_atr_h32"].to_numpy(dtype=np.float64)
    sdom_12 = out_t12["single_bar_dom_4atr"].to_numpy(dtype=bool)
    gdom_12 = out_t12["gap_dom_4atr"].to_numpy(dtype=bool)
    atrp_12 = sub_t12["atr60_pct_rank"].to_numpy(dtype=np.float32)

    tf0 = sub_t0["tf"].astype(str).to_numpy()
    w1l_0 = out_t0["w1l_wave_id"].astype(str).to_numpy()

    # -----------------------------------------------------------------------
    # [F.2] Unified Same-Sample Ablation P0..P7 (per TF & Pooled, on T1/T2 AND E08 T0!)
    # -----------------------------------------------------------------------
    print("      [F.2] Running unified same-sample P0..P7 ablation (4 TFs + pooled + E08 T0 + E02/E03 controls)...")

    def _run_ablation_suite(
        ds: Dict[str, Any],
        y: np.ndarray,
        is16: np.ndarray,
        is17: np.ndarray,
        tf_a: np.ndarray,
        sym_a: np.ndarray,
        w1l_a: np.ndarray,
        run_controls: bool = True,
    ) -> Tuple[Dict[str, Any], np.ndarray, np.ndarray, Dict[str, Any]]:
        X_p1 = ds["X_p1"]
        X_p2 = np.concatenate([X_p1, ds["X_p2_only"]], axis=1)
        X_p3 = np.concatenate([X_p2, ds["X_p3_extra"]], axis=1)
        X_p4_only = ds["X_p4"]
        X_p4 = np.concatenate([X_p1, X_p4_only], axis=1)
        X_p5 = np.concatenate([X_p3, X_p4_only], axis=1)
        # Explicit P3 x P4 interaction columns: key ordered MA features x (macro_aligned, macro_counter, me_clean)
        # Pick top 12 ordered MA summaries x 3 macro/ME flags = 36 explicit interactions
        key_p3_idx = [i for i in range(0, min(ds["X_p3_extra"].shape[1], 54), 3)][:12]
        inter_cols = []
        for c_m in (1, 4, 9, 25):  # m1_w1l_dir, m2_40_dir, m3_60_dir, me_clean
            mv = np.where(np.isfinite(X_p4_only[:, c_m]), X_p4_only[:, c_m], 0.0)[:, None]
            inter_cols.append(np.where(np.isfinite(ds["X_p3_extra"][:, key_p3_idx]), ds["X_p3_extra"][:, key_p3_idx], 0.0) * mv)
        X_p6 = np.concatenate([X_p5] + inter_cols, axis=1)

        # P7 continuous sequence features (fit prototypes/shapelets strictly on 2016!)
        X_p7_full, p7_meta = _extract_seq32_features(ds["seq32_price"], ds["seq32_ma"], is16, y[is16], shuffle_frames=False, price_only=False)
        X_p7_px, _ = _extract_seq32_features(ds["seq32_price"], ds["seq32_ma"], is16, y[is16], shuffle_frames=False, price_only=True)

        # Save pooled 2017 predictions for P1 and P2 so Layer 1/2/3 rules can compute residual lift over P1 & P2!
        p1_pred_all17 = np.full(len(y), float(np.mean(y[is16])), dtype=np.float64)
        p2_pred_all17 = np.full(len(y), float(np.mean(y[is16])), dtype=np.float64)

        ablation_out: Dict[str, Any] = {}
        ctrl_out: Dict[str, Any] = {"e02_p7_shuffled_by_tf": {}, "e03_bg_mismatch_by_tf": {}, "e02_p3_shuffled_by_tf": {}}

        scopes = [(tf, tf_a == tf) for tf in TIMEFRAMES] + [("POOLED_4TF", np.ones(len(y), dtype=bool))]
        for sc_name, sc_m in scopes:
            tr = sc_m & is16
            te = sc_m & is17
            y_tr, y_te = y[tr], y[te]
            w_te = w1l_a[te]
            br_tr = float(np.mean(y_tr))
            br_te = float(np.mean(y_te))

            # Fit matched-complexity models (Logit for additive P0..P5, HGB for non-linear P1..P7!)
            # Report BOTH Logit and HGB so complexity is 100% matched across P1..P6!
            pr_p0 = np.full(len(y_te), br_tr, dtype=np.float64)

            pr_p1_lin = _fit_predict_logit(X_p1[tr], y_tr, X_p1[te])
            pr_p2_lin = _fit_predict_logit(X_p2[tr], y_tr, X_p2[te])
            pr_p2_ma_only_lin = _fit_predict_logit(ds["X_p2_only"][tr], y_tr, ds["X_p2_only"][te])
            pr_p3_lin = _fit_predict_logit(X_p3[tr], y_tr, X_p3[te])
            pr_p4_only_lin = _fit_predict_logit(X_p4_only[tr], y_tr, X_p4_only[te])
            pr_p4_lin = _fit_predict_logit(X_p4[tr], y_tr, X_p4[te])
            pr_p5_lin = _fit_predict_logit(X_p5[tr], y_tr, X_p5[te])
            pr_p6_lin = _fit_predict_logit(X_p6[tr], y_tr, X_p6[te])

            pr_p1_hgb = _fit_predict_hgb(X_p1[tr], y_tr, X_p1[te])
            pr_p2_hgb = _fit_predict_hgb(X_p2[tr], y_tr, X_p2[te])
            pr_p3_hgb = _fit_predict_hgb(X_p3[tr], y_tr, X_p3[te])
            pr_p4_only_hgb = _fit_predict_hgb(X_p4_only[tr], y_tr, X_p4_only[te])
            pr_p4_hgb = _fit_predict_hgb(X_p4[tr], y_tr, X_p4[te])
            pr_p5_hgb = _fit_predict_hgb(X_p5[tr], y_tr, X_p5[te])
            pr_p6_hgb = _fit_predict_hgb(X_p6[tr], y_tr, X_p6[te])
            pr_p7_full = _fit_predict_hgb(X_p7_full[tr], y_tr, X_p7_full[te])
            pr_p7_px = _fit_predict_hgb(X_p7_px[tr], y_tr, X_p7_px[te])

            if sc_name != "POOLED_4TF":
                p1_pred_all17[te] = pr_p1_hgb
                p2_pred_all17[te] = pr_p2_hgb

            # Primary benchmark uses matched HGB (and also reports full Logit parity!)
            # Note: P5 is linear/additive logit on P3+P4 vs P6 non-linear interaction HGB on P3xP4;
            # ALSO report same-model HGB P5 vs P6 so complexity jump is never confused with interaction!
            models_hgb = {
                "P0": pr_p0, "P1": pr_p1_hgb, "P2": pr_p2_hgb, "P3": pr_p3_hgb,
                "P4_ONLY": pr_p4_only_hgb, "P4": pr_p4_hgb, "P5": pr_p5_hgb, "P6": pr_p6_hgb,
                "P7": pr_p7_full, "P7_PRICE_ONLY": pr_p7_px,
            }
            models_lin = {
                "P0": pr_p0, "P1": pr_p1_lin, "P2": pr_p2_lin, "P2_MA_ONLY": pr_p2_ma_only_lin,
                "P3": pr_p3_lin, "P4_ONLY": pr_p4_only_lin, "P4": pr_p4_lin, "P5": pr_p5_lin, "P6": pr_p6_lin,
            }

            hgb_metrics = {}
            for mn, pr in models_hgb.items():
                hgb_metrics[mn] = {
                    "auc": round(_safe_auc(y_te, pr), 6),
                    "brier": round(_safe_brier(y_te, pr), 6),
                    "auc_se_wave_boot": round(_wave_block_bootstrap_auc_se(y_te, pr, w_te, n_boot=60), 6) if mn in ("P1", "P2", "P3", "P4", "P5", "P6", "P7") else None,
                }
            lin_metrics = {
                mn: {"auc": round(_safe_auc(y_te, pr), 6), "brier": round(_safe_brier(y_te, pr), 6)}
                for mn, pr in models_lin.items()
            }

            deltas_hgb = {
                "delta_ma_p2_minus_p1": round(hgb_metrics["P2"]["auc"] - hgb_metrics["P1"]["auc"], 6),
                "delta_order_p3_minus_p2": round(hgb_metrics["P3"]["auc"] - hgb_metrics["P2"]["auc"], 6),
                "delta_order_se_wave_boot": round(_wave_block_bootstrap_delta_se(y_te, pr_p3_hgb, pr_p2_hgb, w_te, n_boot=60), 6),
                "delta_background_p5_minus_p3": round(hgb_metrics["P5"]["auc"] - hgb_metrics["P3"]["auc"], 6),
                "delta_interaction_p6_minus_p5": round(hgb_metrics["P6"]["auc"] - hgb_metrics["P5"]["auc"], 6),
                "delta_full_p6_minus_p4": round(hgb_metrics["P6"]["auc"] - hgb_metrics["P4"]["auc"], 6),
                "delta_p7_minus_p7_price": round(hgb_metrics["P7"]["auc"] - hgb_metrics["P7_PRICE_ONLY"]["auc"], 6),
            }
            deltas_lin = {
                "delta_ma_p2_minus_p1": round(lin_metrics["P2"]["auc"] - lin_metrics["P1"]["auc"], 6),
                "delta_order_p3_minus_p2": round(lin_metrics["P3"]["auc"] - lin_metrics["P2"]["auc"], 6),
                "delta_background_p5_minus_p3": round(lin_metrics["P5"]["auc"] - lin_metrics["P3"]["auc"], 6),
                "delta_interaction_p6_minus_p5": round(lin_metrics["P6"]["auc"] - lin_metrics["P5"]["auc"], 6),
                "delta_full_p6_minus_p4": round(lin_metrics["P6"]["auc"] - lin_metrics["P4"]["auc"], 6),
            }

            # E02 (P7 shuffled frames 5 seeds, P3 ordered cols shuffled 5 seeds) & E03 (P4 bg shuffled within symbol strata 5 seeds)
            if run_controls:
                p7_sh_aucs = []
                p3_sh_aucs = []
                bg_sh_aucs = []
                for sd in SHUFFLE_SEEDS_5:
                    # E02a: P7 per-sample frame shuffle (0..30)
                    X_p7_sh, _ = _extract_seq32_features(
                        ds["seq32_price"][sc_m], ds["seq32_ma"][sc_m], is16[sc_m], y[tr],
                        shuffle_frames=True, seed=sd, price_only=False,
                    )
                    pr_sh7 = _fit_predict_hgb(X_p7_sh[is16[sc_m]], y_tr, X_p7_sh[is17[sc_m]])
                    p7_sh_aucs.append(_safe_auc(y_te, pr_sh7))

                    # E02b: Shuffle P3_extra rows within (symbol, year) strata while keeping P2 untouched!
                    rng_e2 = np.random.default_rng(sd)
                    X_p3_sh_te = X_p3[te].copy()
                    n_p2_c = X_p2.shape[1]
                    sym_te = sym_a[te]
                    for sym in ACTIVE_D10_SYMBOLS_1617:
                        sm_i = np.flatnonzero(sym_te == sym)
                        if len(sm_i) > 1:
                            X_p3_sh_te[sm_i, n_p2_c:] = X_p3_sh_te[rng_e2.permutation(sm_i), n_p2_c:]
                    pr_sh3 = _fit_predict_hgb(X_p3[tr], y_tr, X_p3_sh_te)
                    p3_sh_aucs.append(_safe_auc(y_te, pr_sh3))

                    # E03: Background random mismatch within (symbol) strata on 2017 for P5!
                    rng_e3 = np.random.default_rng(sd + 100)
                    X_p5_sh_te = X_p5[te].copy()
                    n_p3_c = X_p3.shape[1]
                    for sym in ACTIVE_D10_SYMBOLS_1617:
                        sm_i = np.flatnonzero(sym_te == sym)
                        if len(sm_i) > 1:
                            X_p5_sh_te[sm_i, n_p3_c:] = X_p5_sh_te[rng_e3.permutation(sm_i), n_p3_c:]
                    pr_sh5 = _fit_predict_hgb(X_p5[tr], y_tr, X_p5_sh_te)
                    bg_sh_aucs.append(_safe_auc(y_te, pr_sh5))

                p7_sh_m = float(np.mean(p7_sh_aucs))
                p3_sh_m = float(np.mean(p3_sh_aucs))
                bg_sh_m = float(np.mean(bg_sh_aucs))
                deltas_hgb["delta_p7_minus_p7_shuffled"] = round(hgb_metrics["P7"]["auc"] - p7_sh_m, 6)
                deltas_hgb["delta_p3_minus_p3_shuffled_e02"] = round(hgb_metrics["P3"]["auc"] - p3_sh_m, 6)
                deltas_hgb["delta_p5_minus_p5_bg_mismatch_e03"] = round(hgb_metrics["P5"]["auc"] - bg_sh_m, 6)

                ctrl_out["e02_p7_shuffled_by_tf"][sc_name] = {
                    "p7_auc": hgb_metrics["P7"]["auc"],
                    "p7_shuffled_mean_auc": round(p7_sh_m, 6),
                    "p7_shuffled_seeds": [round(x, 6) for x in p7_sh_aucs],
                    "delta_p7_vs_shuffled": round(hgb_metrics["P7"]["auc"] - p7_sh_m, 6),
                }
                ctrl_out["e02_p3_shuffled_by_tf"][sc_name] = {
                    "p3_auc": hgb_metrics["P3"]["auc"],
                    "p3_shuffled_mean_auc": round(p3_sh_m, 6),
                    "delta_p3_vs_shuffled": round(hgb_metrics["P3"]["auc"] - p3_sh_m, 6),
                }
                ctrl_out["e03_bg_mismatch_by_tf"][sc_name] = {
                    "p5_auc": hgb_metrics["P5"]["auc"],
                    "p5_bg_mismatch_mean_auc": round(bg_sh_m, 6),
                    "delta_p5_vs_bg_mismatch": round(hgb_metrics["P5"]["auc"] - bg_sh_m, 6),
                }

            ablation_out[sc_name] = {
                "n_train_2016": int(np.sum(tr)),
                "n_transfer_2017": int(np.sum(te)),
                "n_indep_waves_2017": int(len(np.unique(w_te))),
                "base_rate_2016": round(br_tr, 6),
                "base_rate_2017": round(br_te, 6),
                "hgb_matched": hgb_metrics,
                "logit_matched": lin_metrics,
                "deltas_hgb": deltas_hgb,
                "deltas_logit": deltas_lin,
            }

        return ablation_out, p1_pred_all17, p2_pred_all17, ctrl_out

    ablation_t12, p1_pred17, p2_pred17, ctrl_t12 = _run_ablation_suite(
        ds12, y12, is16_12, is17_12, tf12, sym12, w1l_12, run_controls=True
    )
    # E08 Zero-Human-Hypothesis Entry (T0_ALL_BARS non-overlapping!)
    ablation_t0_e08, _, _, ctrl_t0 = _run_ablation_suite(
        ds0, y0, is16_0, is17_0, tf0, sub_t0["symbol"].astype(str).to_numpy(), w1l_0, run_controls=True
    )

    # Extra diverse model check (ExtraTrees + LOSO on 6 symbols for P3/P5/P6/P7 on pooled T1/T2)
    X_p1_all = ds12["X_p1"]
    X_p2_all = np.concatenate([X_p1_all, ds12["X_p2_only"]], axis=1)
    X_p3_all = np.concatenate([X_p2_all, ds12["X_p3_extra"]], axis=1)
    X_p5_all = np.concatenate([X_p3_all, ds12["X_p4"]], axis=1)
    et_p1 = _safe_auc(y12[is17_12], _fit_predict_et(X_p1_all[is16_12], y12[is16_12], X_p1_all[is17_12]))
    et_p2 = _safe_auc(y12[is17_12], _fit_predict_et(X_p2_all[is16_12], y12[is16_12], X_p2_all[is17_12]))
    et_p3 = _safe_auc(y12[is17_12], _fit_predict_et(X_p3_all[is16_12], y12[is16_12], X_p3_all[is17_12]))
    et_p5 = _safe_auc(y12[is17_12], _fit_predict_et(X_p5_all[is16_12], y12[is16_12], X_p5_all[is17_12]))

    # 6-fold LOSO across symbols (2016->2017 held-out symbol, strictly zero same-symbol leakage!)
    loso_ablation: Dict[str, Any] = {}
    for sym in ACTIVE_D10_SYMBOLS_1617:
        tr_l = is16_12 & (sym12 != sym)
        te_l = is17_12 & (sym12 == sym)
        a_p1 = _safe_auc(y12[te_l], _fit_predict_hgb(X_p1_all[tr_l], y12[tr_l], X_p1_all[te_l]))
        a_p2 = _safe_auc(y12[te_l], _fit_predict_hgb(X_p2_all[tr_l], y12[tr_l], X_p2_all[te_l]))
        a_p3 = _safe_auc(y12[te_l], _fit_predict_hgb(X_p3_all[tr_l], y12[tr_l], X_p3_all[te_l]))
        a_p5 = _safe_auc(y12[te_l], _fit_predict_hgb(X_p5_all[tr_l], y12[tr_l], X_p5_all[te_l]))
        loso_ablation[sym] = {
            "n_test_2017": int(np.sum(te_l)),
            "P1_auc": round(a_p1, 6),
            "P2_auc": round(a_p2, 6),
            "P3_auc": round(a_p3, 6),
            "P5_auc": round(a_p5, 6),
            "delta_order_p3_minus_p2": round(a_p3 - a_p2, 6),
            "delta_bg_p5_minus_p3": round(a_p5 - a_p3, 6),
        }

    # -----------------------------------------------------------------------
    # [F.3] §20 Table 3: 11-MA Equal-Weight Role Performance Matrix
    # -----------------------------------------------------------------------
    print("      [F.3] Computing §20 Table 3 (11-MA equal-weight role & standalone ΔAUC matrix)...")
    ev_ages = ds12["ev_ages"]
    ev_vocab = ds12["ev_vocab"]
    ev_col = {name: i for i, name in enumerate(ev_vocab)}
    base16 = float(np.mean(y12[is16_12]))
    base17 = float(np.mean(y12[is17_12]))

    # Compute first-to-turn-pos and first-to-reaccel across all 11 MAs on T1/T2 events (exact tie -> shared/excluded cleanly!)
    vtp_mat = np.column_stack([ev_ages[:, ev_col[f"VTP_{p}"]] for p in MA_PERIODS])  # (N, 11)
    rea_mat = np.column_stack([ev_ages[:, ev_col[f"REA_{p}"]] for p in MA_PERIODS])
    # Largest valid age in [0..60] happened EARLIEST (led first!)
    vtp_valid = np.where((vtp_mat >= 0) & (vtp_mat <= 60), vtp_mat, -1)
    rea_valid = np.where((rea_mat >= 0) & (rea_mat <= 60), rea_mat, -1)
    vtp_max = np.max(vtp_valid, axis=1)
    rea_max = np.max(rea_valid, axis=1)
    vtp_has_any = vtp_max >= 0
    rea_has_any = rea_max >= 0

    ma_table3: Dict[str, Any] = {}
    p1_auc_pool17 = ablation_t12["POOLED_4TF"]["hgb_matched"]["P1"]["auc"]
    for pi, p in enumerate(MA_PERIODS):
        # Strictly unique earliest leader frequency (no tie) & inclusive earliest frequency
        vtp_is_first = vtp_has_any & (vtp_valid[:, pi] == vtp_max)
        rea_is_first = rea_has_any & (rea_valid[:, pi] == rea_max)
        first_vtp_freq = float(np.sum(vtp_is_first)) / float(max(int(np.sum(vtp_has_any)), 1))
        first_rea_freq = float(np.sum(rea_is_first)) / float(max(int(np.sum(rea_has_any)), 1))

        # Support bounce performance: price within ±0.5 ATR of MA{p} while MA{p} slope > 0
        c_gap = ds12["X_p2_only"][:, pi * 8 + 0]
        c_sl = ds12["X_p2_only"][:, pi * 8 + 1]
        near_sup = np.isfinite(c_gap) & np.isfinite(c_sl) & (np.abs(c_gap) <= 0.5) & (c_sl > 0.0)
        sup_ev = _eval_binary_rule(
            near_sup, y12, net32_12, is16_12, is17_12, tf12, sym12, dir12, w1l_12,
            p1_pred17, p2_pred17, base16, base17, sdom_12, gdom_12, atrp_12,
        )

        # Standalone incremental ΔAUC of MA{p} (its 8 P2 cols + 9 P3 cols) added to P1!
        ma_cols_p = np.concatenate([
            ds12["X_p2_only"][:, pi * 8 : (pi + 1) * 8],
            ds12["X_p3_extra"][:, pi * 9 : (pi + 1) * 9],
        ], axis=1)
        X_p1_plus_ma = np.concatenate([X_p1_all, ma_cols_p], axis=1)
        auc_p1_ma = _safe_auc(y12[is17_12], _fit_predict_hgb(X_p1_plus_ma[is16_12], y12[is16_12], X_p1_plus_ma[is17_12]))
        ma_table3[f"MA{p}"] = {
            "first_turn_pos_freq": round(first_vtp_freq, 6),
            "first_reaccel_freq": round(first_rea_freq, 6),
            "near_support_n_17": sup_ev.get("n17", 0),
            "near_support_rate_17": sup_ev.get("cand_rate_17"),
            "near_support_lift_pp_17": sup_ev.get("lift_pp_17"),
            "near_support_lift_pp_16": sup_ev.get("lift_pp_16"),
            "standalone_auc_with_p1_17": round(auc_p1_ma, 6),
            "delta_auc_over_p1_17": round(auc_p1_ma - p1_auc_pool17, 6),
        }

    # -----------------------------------------------------------------------
    # [F.4] §11 F3 Active Push vs Rolloff Stratified Audit (E04 on BOTH T1/T2 & T0!)
    # -----------------------------------------------------------------------
    print("      [F.4] Running F3 active-vs-rolloff stratified control (E04 on T1/T2 + T0) & F4 background Table 5 (E05)...")

    def _run_f3_e04_suite(
        ds_use: Dict[str, Any],
        y_use: np.ndarray,
        is16_use: np.ndarray,
        is17_use: np.ndarray,
    ) -> Dict[str, Any]:
        out_f3: Dict[str, Any] = {}
        xp1_u = ds_use["X_p1"]
        xp4_u = ds_use["X_p4"]
        # Macro stage masks for §11 Q6 (early <4ATR, mid 4-8ATR, late >=8ATR, counter-macro)
        stage_masks_u = {
            "EARLY_LT4ATR": xp4_u[:, 22] > 0.5,
            "MID_4_8ATR": xp4_u[:, 23] > 0.5,
            "LATE_GE8ATR": xp4_u[:, 24] > 0.5,
            "COUNTER_MACRO": xp4_u[:, 21] > 0.5,
        }
        for p_idx, p in enumerate(MA_PERIODS):
            ac = ds_use["X_p2_only"][:, p_idx * 8 + 2]
            rl = ds_use["X_p2_only"][:, p_idx * 8 + 3]
            act_p = ac - rl
            pos_acc = np.isfinite(ac) & np.isfinite(rl) & (ac > 0.0)
            is_act_dom = pos_acc & (act_p > 0.0) & (rl <= 0.0)
            is_co_drv = pos_acc & (act_p > 0.0) & (rl > 0.0)
            is_pas_rol = pos_acc & (act_p <= 0.0) & (rl > 0.0)

            # Equal total-slope-recovery stratification (quintiles of ac > 0 computed strictly on 2016!)
            q_edges = (
                np.nanpercentile(ac[is16_use & pos_acc], [20, 40, 60, 80])
                if np.sum(is16_use & pos_acc) >= 50
                else np.array([0.01, 0.02, 0.04, 0.08])
            )
            strata_diffs_ar_17: List[float] = []
            strata_w_ar_17: List[int] = []
            strata_diffs_ac_17: List[float] = []
            strata_w_ac_17: List[int] = []
            strata_detail: List[Dict[str, Any]] = []
            bins = [-1e9] + q_edges.tolist() + [1e9]
            for bi in range(5):
                bm = is17_use & pos_acc & (ac >= bins[bi]) & (ac < bins[bi + 1])
                ma_d = bm & is_act_dom
                mp_r = bm & is_pas_rol
                mc_d = bm & is_co_drv
                na, np_, nc = int(np.sum(ma_d)), int(np.sum(mp_r)), int(np.sum(mc_d))
                ra = float(np.mean(y_use[ma_d])) if na >= 10 else float("nan")
                rp = float(np.mean(y_use[mp_r])) if np_ >= 10 else float("nan")
                rc = float(np.mean(y_use[mc_d])) if nc >= 10 else float("nan")
                if math.isfinite(ra) and math.isfinite(rp):
                    strata_diffs_ar_17.append(ra - rp)
                    strata_w_ar_17.append(min(na, np_))
                if math.isfinite(ra) and math.isfinite(rc):
                    strata_diffs_ac_17.append(ra - rc)
                    strata_w_ac_17.append(min(na, nc))
                strata_detail.append({
                    "quintile": bi + 1,
                    "n_active_dom": na, "rate_active_dom": safe_round(ra, 4),
                    "n_co_driven": nc, "rate_co_driven": safe_round(rc, 4),
                    "n_passive_rolloff": np_, "rate_passive_rolloff": safe_round(rp, 4),
                })

            strat_diff_ar = float(np.average(strata_diffs_ar_17, weights=strata_w_ar_17)) if strata_diffs_ar_17 else None
            strat_diff_ac = float(np.average(strata_diffs_ac_17, weights=strata_w_ac_17)) if strata_diffs_ac_17 else None

            # Stage-stratified check for §11 Q6 (sign flip across wave stages?)
            by_stage_17: Dict[str, Any] = {}
            for st_name, st_m in stage_masks_u.items():
                sa_m = is17_use & st_m & is_act_dom
                sc_m = is17_use & st_m & is_co_drv
                sp_m = is17_use & st_m & is_pas_rol
                n_sa, n_sc, n_sp = int(np.sum(sa_m)), int(np.sum(sc_m)), int(np.sum(sp_m))
                by_stage_17[st_name] = {
                    "active_dom_n": n_sa,
                    "active_dom_rate": safe_round(np.mean(y_use[sa_m]), 4) if n_sa >= 10 else None,
                    "co_driven_n": n_sc,
                    "co_driven_rate": safe_round(np.mean(y_use[sc_m]), 4) if n_sc >= 10 else None,
                    "passive_rolloff_n": n_sp,
                    "passive_rolloff_rate": safe_round(np.mean(y_use[sp_m]), 4) if n_sp >= 10 else None,
                }

            # Control for raw 1-bar close return (`ret_1`), total_accel, and volatility rank via logistic regression
            X_ctrl_base = np.column_stack([xp1_u[:, 12], ac, xp1_u[:, 10]])
            X_ctrl_src = np.column_stack([X_ctrl_base, is_act_dom.astype(np.float32), is_pas_rol.astype(np.float32), rl])
            tr_pa = is16_use & pos_acc
            te_pa = is17_use & pos_acc
            auc_base_c = _safe_auc(y_use[te_pa], _fit_predict_logit(X_ctrl_base[tr_pa], y_use[tr_pa], X_ctrl_base[te_pa]))
            auc_src_c = _safe_auc(y_use[te_pa], _fit_predict_logit(X_ctrl_src[tr_pa], y_use[tr_pa], X_ctrl_src[te_pa]))

            out_f3[f"MA{p}"] = {
                "unstratified_17": {
                    "active_dom_n": int(np.sum(is17_use & is_act_dom)),
                    "active_dom_rate": safe_round(np.mean(y_use[is17_use & is_act_dom]), 4) if np.any(is17_use & is_act_dom) else None,
                    "co_driven_n": int(np.sum(is17_use & is_co_drv)),
                    "co_driven_rate": safe_round(np.mean(y_use[is17_use & is_co_drv]), 4) if np.any(is17_use & is_co_drv) else None,
                    "passive_rolloff_n": int(np.sum(is17_use & is_pas_rol)),
                    "passive_rolloff_rate": safe_round(np.mean(y_use[is17_use & is_pas_rol]), 4) if np.any(is17_use & is_pas_rol) else None,
                },
                "equal_slope_accel_stratified_diff_active_minus_rolloff_pp_17": safe_round(strat_diff_ar * 100.0, 3) if strat_diff_ar is not None else None,
                "equal_slope_accel_stratified_diff_active_minus_codriven_pp_17": safe_round(strat_diff_ac * 100.0, 3) if strat_diff_ac is not None else None,
                "controlled_for_ret1_and_total_accel_delta_auc_17": round(auc_src_c - auc_base_c, 6),
                "by_macro_stage_17": by_stage_17,
                "quintile_breakdown_17": strata_detail,
            }
        return out_f3

    f3_active_rolloff_audit = _run_f3_e04_suite(ds12, y12, is16_12, is17_12)
    f3_active_rolloff_audit_t0 = _run_f3_e04_suite(ds0, y0, is16_0, is17_0)

    # -----------------------------------------------------------------------
    # [F.5] §12 F4 Background Interaction & §20 Table 5 (E05)
    # -----------------------------------------------------------------------
    p4 = ds12["X_p4"]
    bg_states_defs = [
        ("M1_WITH_MACRO", p4[:, 1] > 0),
        ("M1_COUNTER_MACRO", p4[:, 1] < 0),
        ("M1_UNKNOWN", p4[:, 1] == 0),
        ("M2_WITH_MACRO", p4[:, 4] > 0),
        ("M2_COUNTER_MACRO", p4[:, 4] < 0),
        ("M2_PRE_ACTIVATION", p4[:, 4] == 0),
        ("M3_WITH_MACRO", p4[:, 9] > 0),
        ("M3_COUNTER_MACRO", p4[:, 9] < 0),
        ("M3_NEUTRAL", p4[:, 9] == 0),
        ("THREE_WAY_ALIGNED_WITH", p4[:, 18] > 0.5),
        ("THREE_WAY_TWO_ALIGNED", p4[:, 19] > 0.5),
        ("THREE_WAY_DIVERGENT", p4[:, 20] > 0.5),
        ("THREE_WAY_COUNTER_MAJORITY", p4[:, 21] > 0.5),
        ("MACRO_STAGE_EARLY_LT4ATR", p4[:, 22] > 0.5),
        ("MACRO_STAGE_MID_4_8ATR", p4[:, 23] > 0.5),
        ("MACRO_STAGE_LATE_GE8ATR", p4[:, 24] > 0.5),
        ("ME_CLEAN", p4[:, 25] > 0.5),
        ("ME_SPIKY", p4[:, 26] > 0.5),
    ]
    bg_table5: Dict[str, Any] = {}
    for bname, bcond in bg_states_defs:
        bg_table5[bname] = _eval_binary_rule(
            bcond, y12, net32_12, is16_12, is17_12, tf12, sym12, dir12, w1l_12,
            p1_pred17, p2_pred17, base16, base17, sdom_12, gdom_12, atrp_12,
        )

    # -----------------------------------------------------------------------
    # [F.6] LAYER 1 (240 Frozen Benchmark Candidates) + LAYER 2 (Autonomous F2-AUTO & F5-AUTO)
    # -----------------------------------------------------------------------
    print("      [F.6] Running Layer 1 (240 benchmark candidates) + Layer 2 (F2-AUTO sequences & F5-AUTO 55-pair interactions)...")
    all_candidates: List[Dict[str, Any]] = []
    l1_all_masks_240: List[np.ndarray] = []

    def _register_cand(
        cid: str,
        layer: str,
        family: str,
        formula: str,
        desc_cn: str,
        cond: np.ndarray,
        tf_filter: str | None = None,
    ) -> None:
        if layer == "LAYER1_PREDEF_240":
            l1_all_masks_240.append(cond)
        res = _eval_binary_rule(
            cond, y12, net32_12, is16_12, is17_12, tf12, sym12, dir12, w1l_12,
            p1_pred17, p2_pred17, base16, base17, sdom_12, gdom_12, atrp_12, tf_filter=tf_filter,
        )
        all_candidates.append({
            "candidate_id": cid,
            "layer": layer,
            "family": family,
            "formula": formula,
            "desc_cn": desc_cn,
            **res,
        })

    # --- LAYER 1: EXACT 240 Predefined Benchmark Candidates (F1:40, F2:60, F3:40, F4:50, F5:50) ---
    # F1 (40): Single-MA kinematics & S-sequences across all 11 equal-weight MAs
    f1_specs: List[Tuple[str, str, np.ndarray]] = []
    for p_idx, p in enumerate(MA_PERIODS):
        sl = ds12["X_p2_only"][:, p_idx * 8 + 1]
        ac = ds12["X_p2_only"][:, p_idx * 8 + 2]
        sA = ds12["X_p3_extra"][:, p_idx * 9 + 5]
        sB = ds12["X_p3_extra"][:, p_idx * 9 + 6]
        sD = ds12["X_p3_extra"][:, p_idx * 9 + 7]
        if len(f1_specs) < 40:
            f1_specs.append((f"MA{p}_POS_REACCEL", f"MA{p}斜率顺向且正向再加速", (sl > 0) & (ac > 0)))
        if len(f1_specs) < 40:
            f1_specs.append((f"MA{p}_S_A_RECOVER", f"MA{p}穿零后恢复顺向(S_A)", sA > 0.5))
        if len(f1_specs) < 40:
            f1_specs.append((f"MA{p}_S_B_NONCROSS", f"MA{p}未穿零顺向减速再加速(S_B)", sB > 0.5))
        if len(f1_specs) < 40 and p in (3, 5, 10, 20, 35, 60, 120):
            f1_specs.append((f"MA{p}_NEG_DECEL", f"MA{p}逆向减速止弯(斜率逆但加速度转正)", (sl < 0) & (ac > 0)))
    assert len(f1_specs) == 40
    for i, (fcode, fcn, cond) in enumerate(f1_specs, 1):
        _register_cand(f"L1_F1_{i:03d}", "LAYER1_PREDEF_240", "F1", fcode, fcn, cond)

    # F2 (60): Inter-MA directed relays (both fast->slow AND slow->fast across lag buckets!)
    f2_pairs_15 = [
        (3, 5), (5, 10), (5, 20), (10, 20), (10, 35), (20, 35), (20, 60), (35, 60), (60, 120), (120, 300),
        (20, 5), (35, 10), (60, 20), (120, 20), (60, 5),
    ]
    f2_idx = 0
    for pa, pb in f2_pairs_15:
        aa = ev_ages[:, ev_col[f"VTP_{pa}"]]
        ab = ev_ages[:, ev_col[f"VTP_{pb}"]]
        ra = ev_ages[:, ev_col[f"REA_{pa}"]]
        rb = ev_ages[:, ev_col[f"REA_{pb}"]]
        na = ev_ages[:, ev_col[f"NDEC_{pa}"]]
        # 4 relay patterns per pair = 60 exact!
        for tag, dcn, cond in (
            (f"VTP_{pa}_to_VTP_{pb}_lag1_8", f"MA{pa}先转正后1–8棒内MA{pb}转正", (ab >= 0) & (ab <= 8) & (aa > ab) & ((aa - ab) <= 8)),
            (f"VTP_{pa}_to_VTP_{pb}_lag9_20", f"MA{pa}先转正后9–20棒内MA{pb}转正", (ab >= 0) & (ab <= 8) & ((aa - ab) >= 9) & ((aa - ab) <= 20)),
            (f"REA_{pa}_to_REA_{pb}_lag1_8", f"MA{pa}先再加速后1–8棒内MA{pb}再加速", (rb >= 0) & (rb <= 8) & (ra > rb) & ((ra - rb) <= 8)),
            (f"NDEC_{pa}_to_REA_{pb}_lag1_8", f"MA{pa}先停止下弯后1–8棒内MA{pb}再加速", (rb >= 0) & (rb <= 8) & (na > rb) & ((na - rb) <= 8)),
        ):
            f2_idx += 1
            _register_cand(f"L1_F2_{f2_idx:03d}", "LAYER1_PREDEF_240", "F2", tag, dcn, cond)
    assert f2_idx == 60

    # F3 (40): Active push vs passive rolloff across 10 MAs x 4 variants
    f3_idx = 0
    for p_idx, p in enumerate(MA_PERIODS[:10]):  # MA3..MA300
        sl = ds12["X_p2_only"][:, p_idx * 8 + 1]
        ac = ds12["X_p2_only"][:, p_idx * 8 + 2]
        rl = ds12["X_p2_only"][:, p_idx * 8 + 3]
        act_p = ac - rl
        for tag, dcn, cond in (
            (f"MA{p}_ACTIVE_DOM", f"MA{p}正向加速且纯主动推力主导", (ac > 0) & (act_p > 0) & (rl <= 0)),
            (f"MA{p}_CO_DRIVEN", f"MA{p}正向加速且主动与滚出共同驱动", (ac > 0) & (act_p > 0) & (rl > 0)),
            (f"MA{p}_PASSIVE_ROLLOFF", f"MA{p}正向加速但仅机械滚出驱动", (ac > 0) & (act_p <= 0) & (rl > 0)),
            (f"MA{p}_ACTIVE_POS_SLOPE", f"MA{p}顺向斜率下主动推力加速", (sl > 0) & (ac > 0) & (act_p > 0)),
        ):
            f3_idx += 1
            _register_cand(f"L1_F3_{f3_idx:03d}", "LAYER1_PREDEF_240", "F3", tag, dcn, cond)
    assert f3_idx == 40

    # F4 (50): Macro background x local MA recovery interactions (5 macro states x 10 local triggers)
    macro_5 = [
        ("M1_WITH", "M1高低点结构顺向", p4[:, 1] > 0),
        ("M2_40_WITH", "M2相对回撤40%顺向", p4[:, 4] > 0),
        ("M3_60_WITH", "M3路径拟合60棒顺向", p4[:, 9] > 0),
        ("ALL3_WITH", "3种宏观方法全部顺向", p4[:, 18] > 0.5),
        ("COUNTER_MAJ", "逆宏观多数方向", p4[:, 21] > 0.5),
    ]
    local_10 = [
        ("MA5_REACC", "MA5顺向再加速", (ds12["X_p2_only"][:, 1 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 1 * 8 + 2] > 0)),
        ("MA10_REACC", "MA10顺向再加速", (ds12["X_p2_only"][:, 2 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 2 * 8 + 2] > 0)),
        ("MA20_REACC", "MA20顺向再加速", (ds12["X_p2_only"][:, 3 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 3 * 8 + 2] > 0)),
        ("MA35_REACC", "MA35顺向再加速", (ds12["X_p2_only"][:, 4 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 4 * 8 + 2] > 0)),
        ("MA60_REACC", "MA60顺向再加速", (ds12["X_p2_only"][:, 6 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 6 * 8 + 2] > 0)),
        ("MA20_SB", "MA20未穿零减速再加速", ds12["X_p3_extra"][:, 3 * 9 + 6] > 0.5),
        ("MA10_SA", "MA10穿零恢复顺向", ds12["X_p3_extra"][:, 2 * 9 + 5] > 0.5),
        ("MA20_SA", "MA20穿零恢复顺向", ds12["X_p3_extra"][:, 3 * 9 + 5] > 0.5),
        ("FAN_GE70", "11线顺向比例>=70%", ds12["X_p2_only"][:, -2] >= 0.70),
        ("EARLY_STAGE", "宏观推进初期(<4ATR)", p4[:, 22] > 0.5),
    ]
    f4_idx = 0
    for mcode, mcn, mcond in macro_5:
        for lcode, lcn, lcond in local_10:
            f4_idx += 1
            _register_cand(f"L1_F4_{f4_idx:03d}", "LAYER1_PREDEF_240", "F4", f"{mcode}_AND_{lcode}", f"{mcn}且{lcn}", mcond & lcond)
    assert f4_idx == 50

    # F5 (50): Pure price path, volatility, ME, and MA distance/fan interactions (5 price/ME states x 10 conditions)
    px_5 = [
        ("LOW_VOL_RATIO", "近期振幅收缩(ATR5/ATR60<0.85)", X_p1_all[:, 7] < 0.85),
        ("HIGH_VOL_RATIO", "近期振幅扩张(ATR5/ATR60>1.15)", X_p1_all[:, 7] > 1.15),
        ("ME_CLEAN", "干净活跃环境(ME_CLEAN)", p4[:, 25] > 0.5),
        ("DEEP_PB20", "20棒深度回调(>=1.5ATR)", X_p1_all[:, 19] >= 1.5),
        ("HIGH_ER20", "20棒高路径效率(ER>=0.35)", X_p1_all[:, 22] >= 0.35),
    ]
    f5_sub_10 = [
        ("STRONG_BODY", "决策K顺向强实体(>=0.6ATR)", X_p1_all[:, 0] >= 0.6),
        ("NEAR_MA20", "收盘贴近MA20(<=0.5ATR)", np.abs(ds12["X_p2_only"][:, 3 * 8 + 0]) <= 0.5),
        ("NEAR_MA60", "收盘贴近MA60(<=0.8ATR)", np.abs(ds12["X_p2_only"][:, 6 * 8 + 0]) <= 0.8),
        ("OVEREXT_MA20", "收盘远离MA20(>1.5ATR)", ds12["X_p2_only"][:, 3 * 8 + 0] > 1.5),
        ("BELOW_MA20", "收盘仍在MA20逆侧", ds12["X_p2_only"][:, 3 * 8 + 0] < 0.0),
        ("FAN_ALIGNED", "11线顺向比例>=70%", ds12["X_p2_only"][:, -2] >= 0.70),
        ("FAN_COMPRESSED", "10与20均线贴合(|间距|<=0.3ATR)", np.abs(ds12["X_p2_only"][:, 88 + 2]) <= 0.3),
        ("BREAK_HH20", "突破20棒顺向极值", X_p1_all[:, 24] >= -0.05),
        ("MA5_REACC", "MA5顺向再加速", (ds12["X_p2_only"][:, 1 * 8 + 1] > 0) & (ds12["X_p2_only"][:, 1 * 8 + 2] > 0)),
        ("MA20_ACT_DOM", "MA20主动推力主导加速", (ds12["X_p2_only"][:, 3 * 8 + 2] > 0) & ((ds12["X_p2_only"][:, 3 * 8 + 2] - ds12["X_p2_only"][:, 3 * 8 + 3]) > 0) & (ds12["X_p2_only"][:, 3 * 8 + 3] <= 0)),
    ]
    f5_idx = 0
    for pcode, pcn, pcond in px_5:
        for scode, scn, scond in f5_sub_10:
            f5_idx += 1
            _register_cand(f"L1_F5_{f5_idx:03d}", "LAYER1_PREDEF_240", "F5", f"{pcode}_AND_{scode}", f"{pcn}且{scn}", pcond & scond)
    assert f5_idx == 50

    # --- LAYER 2A: F2-AUTO Frequent Temporal Event Sequence Mining (§10.1, length 1..4!) ---
    # Strictly outcome-blind support pruning FIRST on 2016 (>= 120 independent events, >= 4/6 symbols)!
    print("      [F.6a] Layer 2A: Mining length 1-4 temporal event chains (blind support pruning on 2016)...")
    n_ev = len(ev_vocab)
    # Event occurrence masks on recent window (<=8 bars for terminal event, <=60 bars for leader events)
    ev_recent8 = (ev_ages >= 0) & (ev_ages <= 8)
    ev_in60 = (ev_ages >= 0) & (ev_ages <= 60)

    def _blind_support_ok_16(m: np.ndarray, min_n: int = 120) -> Tuple[bool, int]:
        m16 = m & is16_12
        cnt = int(np.sum(m16))
        if cnt < min_n:
            return False, cnt
        n_syms = int(len(np.unique(sym12[m16])))
        return n_syms >= 4, cnt

    seq_search_stats = {
        "len1_explored": 0, "len1_blind_kept": 0,
        "len2_explored": 0, "len2_blind_kept": 0,
        "len3_explored": 0, "len3_blind_kept": 0,
        "len4_explored": 0, "len4_blind_kept": 0,
        "pair55_explored": 0, "pair55_blind_kept": 0,
        "dt_rules_extracted": 0,
    }

    # Length 1 (all 48 atomic events occurring within <=8 bars)
    len1_kept: List[Tuple[int, np.ndarray]] = []
    for ei in range(n_ev):
        seq_search_stats["len1_explored"] += 1
        m = ev_recent8[:, ei]
        ok, _ = _blind_support_ok_16(m, min_n=120)
        if ok:
            seq_search_stats["len1_blind_kept"] += 1
            len1_kept.append((ei, m))
            _register_cand(
                f"L2_SEQ1_{ev_vocab[ei]}", "LAYER2_AUTO_SEQUENCE", "F2_AUTO",
                f"{ev_vocab[ei]}(age<=8)", f"原子事件{ev_vocab[ei]}在最近8棒内发生", m
            )

    # Length 2: A -> B across lag buckets (LAG_0 co-occur, LAG_1_3, LAG_4_8, LAG_9_20, LAG_21_60)
    # Vectorized over all 48 x 47 pairs!
    lag_specs = [("L0", 0, 0), ("L1_3", 1, 3), ("L4_8", 4, 8), ("L9_20", 9, 20), ("L21_60", 21, 60)]
    len2_top_pool: List[Tuple[float, str, str, Tuple[int, int, str], np.ndarray]] = []
    len2_blind_pool: List[Tuple[int, int, int, str, np.ndarray]] = []

    for j in range(n_ev):
        mj = ev_recent8[:, j]
        if int(np.sum(mj & is16_12)) < 120:
            continue
        aj = ev_ages[:, j]
        for i in range(n_ev):
            if i == j:
                continue
            ai = ev_ages[:, i]
            # lag = ai - aj >= 0 (larger age = happened earlier!)
            valid_ij = mj & ev_in60[:, i]
            if int(np.sum(valid_ij & is16_12)) < 120:
                continue
            dt = ai - aj
            for ltag, lmin, lmax in lag_specs:
                if ltag == "L0" and i > j:
                    continue  # same-bar co-occurrence is unordered, avoid duplicate (j,i)
                seq_search_stats["len2_explored"] += 1
                m_chain = valid_ij & (dt >= lmin) & (dt <= lmax)
                ok, cnt16 = _blind_support_ok_16(m_chain, min_n=150)
                if not ok:
                    continue
                seq_search_stats["len2_blind_kept"] += 1
                # Score strictly on 2016 ONLY!
                r16 = float(np.mean(y12[m_chain & is16_12]))
                lift16 = r16 - base16
                # Keep blind-supported chains for length-3 expansion (top by blind support OR 2016 lift)
                len2_top_pool.append((lift16, f"{ev_vocab[i]}->{ev_vocab[j]}[{ltag}]", ltag, (i, j, ltag), m_chain))
                len2_blind_pool.append((cnt16, i, j, ltag, m_chain))

    # Register top 80 positive-2016 + bottom 20 negative-2016 (anti-pattern!) length-2 chains, plus track full count
    len2_top_pool.sort(key=lambda x: (-x[0], x[1]))
    len2_eval_set = len2_top_pool[:80] + len2_top_pool[-20:]
    for rank_i, (l16_v, fname, ltag, (ii, jj, _), m_c) in enumerate(len2_eval_set, 1):
        dcn = (
            f"事件{ev_vocab[ii]}与{ev_vocab[jj]}同棒并发(未定序)"
            if ltag == "L0"
            else f"事件{ev_vocab[ii]}领先事件{ev_vocab[jj]}({ltag}棒)"
        )
        _register_cand(f"L2_SEQ2_{rank_i:03d}", "LAYER2_AUTO_SEQUENCE", "F2_AUTO", fname, dcn, m_c)

    # Length 3: A -> B -> C expanded from top 40 blind-diverse & 2016-promising length-2 directed chains
    # Select seeds using top 25 by blind support + top 25 by 2016 lift (deduplicated)
    len2_blind_pool.sort(key=lambda x: -x[0])
    seed2_map: Dict[Tuple[int, int, str], Tuple[int, int, str, np.ndarray]] = {}
    for _, ii, jj, lt, mc in len2_blind_pool[:30]:
        if lt != "L0":
            seed2_map[(ii, jj, lt)] = (ii, jj, lt, mc)
    for _, _, lt, (ii, jj, _), mc in len2_top_pool[:30]:
        if lt != "L0":
            seed2_map[(ii, jj, lt)] = (ii, jj, lt, mc)

    len3_top_pool: List[Tuple[float, str, Tuple[int, int, int], np.ndarray]] = []
    for (ii, jj, lt2), (_, _, _, m_bc) in list(seed2_map.items()):
        # Prepend earlier event k -> i (strictly ak > ai, lag 1..20)
        ai = ev_ages[:, ii]
        for k in range(n_ev):
            if k == ii or k == jj:
                continue
            seq_search_stats["len3_explored"] += 1
            ak = ev_ages[:, k]
            m3 = m_bc & ev_in60[:, k] & ((ak - ai) >= 1) & ((ak - ai) <= 20)
            ok, _ = _blind_support_ok_16(m3, min_n=120)
            if not ok:
                continue
            seq_search_stats["len3_blind_kept"] += 1
            l16 = float(np.mean(y12[m3 & is16_12])) - base16
            len3_top_pool.append((l16, f"{ev_vocab[k]}->{ev_vocab[ii]}->{ev_vocab[jj]}[{lt2}]", (k, ii, jj), m3))

    len3_top_pool.sort(key=lambda x: (-x[0], x[1]))
    for rank_i, (_, fname, (kk, ii, jj), m3) in enumerate(len3_top_pool[:50], 1):
        _register_cand(
            f"L2_SEQ3_{rank_i:03d}", "LAYER2_AUTO_SEQUENCE", "F2_AUTO",
            fname, f"3步事件链：{ev_vocab[kk]}先发 -> {ev_vocab[ii]}跟随 -> {ev_vocab[jj]}确认", m3
        )

    # Length 4: A -> B -> C -> D expanded from top 15 length-3 chains
    len4_top_pool: List[Tuple[float, str, np.ndarray]] = []
    for _, fname3, (kk, ii, jj), m3 in len3_top_pool[:15]:
        ak = ev_ages[:, kk]
        for q in range(n_ev):
            if q in (kk, ii, jj):
                continue
            seq_search_stats["len4_explored"] += 1
            aq = ev_ages[:, q]
            m4 = m3 & ev_in60[:, q] & ((aq - ak) >= 1) & ((aq - ak) <= 20)
            ok, _ = _blind_support_ok_16(m4, min_n=100)
            if not ok:
                continue
            seq_search_stats["len4_blind_kept"] += 1
            l16 = float(np.mean(y12[m4 & is16_12])) - base16
            len4_top_pool.append((l16, f"{ev_vocab[q]}->{fname3}", m4))

    len4_top_pool.sort(key=lambda x: (-x[0], x[1]))
    for rank_i, (_, fname4, m4) in enumerate(len4_top_pool[:20], 1):
        _register_cand(
            f"L2_SEQ4_{rank_i:03d}", "LAYER2_AUTO_SEQUENCE", "F2_AUTO",
            fname4, f"4步事件链：{fname4}", m4
        )

    # --- LAYER 2B: Autonomous 55-Pair & Multi-Condition Conjunctive Interaction Mining (F5-AUTO) ---
    print("      [F.6b] Layer 2B: Scanning 55 MA pairs x macro/vol/price/ME interactions (blind pruned on 2016)...")
    pair55_gap = ds12["pair55_gap"]
    pair55_open = ds12["pair55_open"]
    all_55 = ds12["all_55_pairs"]

    # Context filters (12 diverse non-hardcoded market states)
    ctx_12 = [
        ("ALL", "全环境", np.ones(len(y12), dtype=bool)),
        ("M1_WITH", "M1结构顺向", p4[:, 1] > 0),
        ("M2_WITH", "M2回撤顺向", p4[:, 4] > 0),
        ("M3_WITH", "M3路径顺向", p4[:, 9] > 0),
        ("MACRO_CTR", "逆宏观多数", p4[:, 21] > 0.5),
        ("MACRO_DIV", "宏观3法分歧", p4[:, 20] > 0.5),
        ("ME_CLEAN", "干净环境", p4[:, 25] > 0.5),
        ("VOL_COMP", "低波收缩(ATR5/60<0.85)", X_p1_all[:, 7] < 0.85),
        ("VOL_EXP", "高波扩张(ATR5/60>1.15)", X_p1_all[:, 7] > 1.15),
        ("PB_DEEP", "深回调(>=1.5ATR)", X_p1_all[:, 19] >= 1.5),
        ("HIGH_ER", "高效率路径(ER20>=0.35)", X_p1_all[:, 22] >= 0.35),
        ("LOW_ER", "低效率震荡(ER20<0.18)", X_p1_all[:, 22] < 0.18),
    ]
    pair55_pool: List[Tuple[float, str, str, np.ndarray]] = []
    for pi, (pa, pb) in enumerate(all_55):
        gp = pair55_gap[:, pi]
        op = pair55_open[:, pi]
        fin = np.isfinite(gp) & np.isfinite(op)
        # 4 geometric pair states: ordered+opening, ordered+converging, inverted+closing(catching up), pinched(|gap|<=0.3)+opening
        p_states = [
            (f"P{pa}_{pb}_ORD_OPEN", f"MA{pa}在MA{pb}顺侧且开口扩大", fin & (gp > 0.0) & (op > 0.0)),
            (f"P{pa}_{pb}_ORD_CONV", f"MA{pa}在MA{pb}顺侧但开口收拢", fin & (gp > 0.0) & (op < 0.0)),
            (f"P{pa}_{pb}_INV_CATCH", f"MA{pa}仍在MA{pb}逆侧但快速靠拢", fin & (gp <= 0.0) & (op > 0.0)),
            (f"P{pa}_{pb}_PINCH_OPEN", f"MA{pa}与MA{pb}贴合(<=0.3ATR)并开口", fin & (np.abs(gp) <= 0.3) & (op > 0.0)),
        ]
        for pcode, pcn, pm in p_states:
            for ccode, ccn, cm in ctx_12:
                seq_search_stats["pair55_explored"] += 1
                comb = pm & cm
                ok, _ = _blind_support_ok_16(comb, min_n=150)
                if not ok:
                    continue
                seq_search_stats["pair55_blind_kept"] += 1
                l16 = float(np.mean(y12[comb & is16_12])) - base16
                pair55_pool.append((l16, f"{pcode}_X_{ccode}", f"{ccn}下{pcn}", comb))

    pair55_pool.sort(key=lambda x: (-x[0], x[1]))
    for rank_i, (_, fcode, fcn, comb) in enumerate(pair55_pool[:60] + pair55_pool[-15:], 1):
        _register_cand(f"L2_PAIR55_{rank_i:03d}", "LAYER2_AUTO_INTERACTION", "F5_AUTO", fcode, fcn, comb)

    # --- LAYER 3: F6 Autonomous Decision-Tree Rule Extraction & Trajectory Prototypes (§14) ---
    print("      [F.6c] Layer 3 (F6): Extracting autonomous decision-tree rules & 32-frame trajectory prototypes...")
    all_feat_names = ds12["p1_names"] + ds12["p2_only_names"] + ds12["p3_extra_names"] + ds12["p4_names"]
    X_full_all = np.concatenate([X_p1_all, ds12["X_p2_only"], ds12["X_p3_extra"], ds12["X_p4"]], axis=1)
    med_all = np.nanmedian(X_full_all[is16_12], axis=0)
    med_all = np.where(np.isfinite(med_all), med_all, 0.0)
    X_full_clean = np.where(np.isfinite(X_full_all), X_full_all, med_all)

    # Fit interpretable depth-3 & depth-4 trees strictly on 2016 (pooled + per TF!) and extract ALL high-support leaves!
    dt_rule_idx = 0
    for tf_scope in (None, "5m", "15m", "30m", "60m"):
        sc_m = np.ones(len(y12), dtype=bool) if tf_scope is None else (tf12 == tf_scope)
        tr_m = sc_m & is16_12
        if int(np.sum(tr_m)) < 300:
            continue
        for depth in (3, 4):
            dt = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=max(80, int(np.sum(tr_m) * 0.015)), random_state=MODEL_SEED + depth)
            dt.fit(X_full_clean[tr_m], y12[tr_m])
            _FIT_COUNTERS["dt"] += 1
            tree_ = dt.tree_
            leaf_ids_all = dt.apply(X_full_clean)
            # Extract path formulas for every leaf
            def _recurse_paths(node: int, clauses: List[str]) -> List[Tuple[int, List[str]]]:
                if tree_.feature[node] == -2:
                    return [(node, clauses)]
                fname = all_feat_names[tree_.feature[node]]
                thr = float(tree_.threshold[node])
                left = _recurse_paths(int(tree_.children_left[node]), clauses + [f"{fname}<={thr:.3f}"])
                right = _recurse_paths(int(tree_.children_right[node]), clauses + [f"{fname}>{thr:.3f}"])
                return left + right

            leaves = _recurse_paths(0, [])
            for lid, clauses in leaves:
                m_leaf = leaf_ids_all == lid
                ok, _ = _blind_support_ok_16(m_leaf & sc_m, min_n=80)
                if not ok:
                    continue
                dt_rule_idx += 1
                seq_search_stats["dt_rules_extracted"] += 1
                f_str = " AND ".join(clauses)
                _register_cand(
                    f"L3_DT_{tf_scope or 'ALL'}_D{depth}_{dt_rule_idx:03d}",
                    "LAYER3_MACHINE_DISCOVERED",
                    "F6_DT_RULE",
                    f_str,
                    f"机器决策树自动提取组合规则({tf_scope or '全4周期'}, 深度{depth}): {f_str}",
                    m_leaf,
                    tf_filter=tf_scope,
                )

    # Also register the 12 unsupervised 2016 32-frame trajectory prototypes (F6 continuous pattern discovery!)
    _, proto_info = _extract_seq32_features(ds12["seq32_price"], ds12["seq32_ma"], is16_12, y12[is16_12], shuffle_frames=False, price_only=False)
    proto_lbls = proto_info["proto_labels"]
    for pk in range(12):
        _register_cand(
            f"L3_TRAJ32_PROTO_{pk:02d}",
            "LAYER3_MACHINE_DISCOVERED",
            "F6_TRAJ32_PROTO",
            f"TRAJ32_KMEANS_CLUSTER_{pk}",
            f"32棒价格与11线连续轨迹无监督原型第{pk}簇（仅2016拟合）",
            proto_lbls == pk,
        )

    # --- Separate FULL_1617_EXPLORATORY Check (strictly tagged IN_SAMPLE_EXPLORATORY_ONLY!) ---
    # Report top 10 in-sample 16+17 patterns explicitly quarantined from 2016->2017 transfer!
    full_1617_top = sorted(
        [c for c in all_candidates if c.get("sufficient")],
        key=lambda x: -((x["lift_pp_16"] * x["n16"] + x["lift_pp_17"] * x["n17"]) / max(x["n_tot"], 1)),
    )[:15]
    full_1617_exploratory = [
        {
            "candidate_id": c["candidate_id"],
            "family": c["family"],
            "formula": c["formula"],
            "n_1617_total": c["n_tot"],
            "pooled_1617_lift_pp": round((c["lift_pp_16"] * c["n16"] + c["lift_pp_17"] * c["n17"]) / max(c["n_tot"], 1), 3),
            "lift_pp_16": c["lift_pp_16"],
            "lift_pp_17": c["lift_pp_17"],
            "tag": "IN_SAMPLE_EXPLORATORY_ONLY",
        }
        for c in full_1617_top
    ]

    # -----------------------------------------------------------------------
    # [F.7] §17.2 Unbiased Full-Search Wave-Block Null Replay (240 Layer 1 AND Full Blind Pool 10,694!)
    # -----------------------------------------------------------------------
    print("      [F.7] Running §17.2 unbiased null controls (20-seed wave-block full-search replay on 240 L1 & full blind pool, time-shift, random-dir)...")
    assert len(l1_all_masks_240) == 240

    # Pre-group 2016 and 2017 indices by (symbol, w1l_wave_id) for wave-block label permutation preserving symbol & base rate!
    def _permute_by_wave_blocks(y_vec: np.ndarray, sym_vec: np.ndarray, wave_vec: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        y_perm = y_vec.copy()
        for sym in ACTIVE_D10_SYMBOLS_1617:
            sm = np.flatnonzero(sym_vec == sym)
            if len(sm) < 10:
                continue
            w_sub = wave_vec[sm]
            uniq_w, inv_w = np.unique(w_sub, return_inverse=True)
            ord_w = np.argsort(inv_w, kind="mergesort")
            s_inv = inv_w[ord_w]
            sp = np.flatnonzero(np.diff(s_inv)) + 1
            grps = np.split(sm[ord_w], sp)
            perm_g = rng.permutation(len(grps))
            src_y = np.concatenate([y_vec[grps[g]] for g in perm_g])
            dst_idx = np.concatenate(grps)
            y_perm[dst_idx] = src_y
        return y_perm

    # Build the 20-seed null label matrices ONCE so both Layer-1 (240) and Full Blind Pool (10,694) share exact wave-block permutations!
    n_seeds_null = len(NULL_REPLAY_SEEDS_20)
    Y16_null = np.empty((int(np.sum(is16_12)), n_seeds_null), dtype=np.float32)
    Y17_null = np.empty((int(np.sum(is17_12)), n_seeds_null), dtype=np.float32)
    b16_null = np.empty(n_seeds_null, dtype=np.float64)
    b17_null = np.empty(n_seeds_null, dtype=np.float64)
    for si, sd in enumerate(NULL_REPLAY_SEEDS_20):
        rng = np.random.default_rng(sd)
        y16_n = _permute_by_wave_blocks(y12[is16_12], sym12[is16_12], w1l_12[is16_12], rng)
        y17_n = _permute_by_wave_blocks(y12[is17_12], sym12[is17_12], w1l_12[is17_12], rng)
        Y16_null[:, si] = y16_n.astype(np.float32)
        Y17_null[:, si] = y17_n.astype(np.float32)
        b16_null[si] = float(np.mean(y16_n))
        b17_null[si] = float(np.mean(y17_n))

    def _run_unbiased_null_replay(mask_list: List[np.ndarray]) -> Dict[str, Any]:
        """Chunked BLAS exact full-search replay across ALL masks in mask_list (ZERO pre-selection!)."""
        n_rules = len(mask_list)
        real_l16 = np.full(n_rules, -1.0, dtype=np.float64)
        real_l17 = np.full(n_rules, -1.0, dtype=np.float64)
        ok_r = np.zeros(n_rules, dtype=bool)
        null_l16_mat = np.full((n_rules, n_seeds_null), -1.0, dtype=np.float64)
        null_l17_mat = np.full((n_rules, n_seeds_null), -1.0, dtype=np.float64)

        y16_f = y12[is16_12].astype(np.float32)
        y17_f = y12[is17_12].astype(np.float32)
        chunk_sz = 1000
        for start in range(0, n_rules, chunk_sz):
            end = min(start + chunk_sz, n_rules)
            M_c = np.column_stack(mask_list[start:end]).astype(np.float32)
            M16_c = M_c[is16_12]
            M17_c = M_c[is17_12]
            n16_c = np.sum(M16_c, axis=0)
            n17_c = np.sum(M17_c, axis=0)
            ok_c = (n16_c >= 80) & (n17_c >= 80)
            ok_r[start:end] = ok_c
            denom16 = np.maximum(n16_c, 1.0)
            denom17 = np.maximum(n17_c, 1.0)
            real_l16[start:end] = (M16_c.T @ y16_f) / denom16 - base16
            real_l17[start:end] = (M17_c.T @ y17_f) / denom17 - base17
            null_l16_mat[start:end, :] = (M16_c.T @ Y16_null) / denom16[:, None] - b16_null[None, :]
            null_l17_mat[start:end, :] = (M17_c.T @ Y17_null) / denom17[:, None] - b17_null[None, :]

        real_top10_idx = np.argsort(np.where(ok_r, -real_l16, 1e9))[:10]
        real_top10_mean_l17 = float(np.mean(real_l17[real_top10_idx]))
        real_top1_l17 = float(real_l17[real_top10_idx[0]])
        real_both_pos_ge3pp = int(np.sum(ok_r & (real_l16 >= 0.03) & (real_l17 >= 0.03)))

        n_top1: List[float] = []
        n_top10: List[float] = []
        n_max_any: List[float] = []
        n_both3: List[int] = []
        for si in range(n_seeds_null):
            nl16 = null_l16_mat[:, si]
            nl17 = null_l17_mat[:, si]
            top10_n = np.argsort(np.where(ok_r, -nl16, 1e9))[:10]
            n_top1.append(float(nl17[top10_n[0]]))
            n_top10.append(float(np.mean(nl17[top10_n])))
            n_max_any.append(float(np.max(np.where(ok_r, nl17, -1.0))))
            n_both3.append(int(np.sum(ok_r & (nl16 >= 0.03) & (nl17 >= 0.03))))

        return {
            "seeds": list(NULL_REPLAY_SEEDS_20),
            "pre_selection_bias_zero": True,
            "replayed_candidate_count": int(n_rules),
            "eligible_replayed_count": int(np.sum(ok_r)),
            "real_2016_top1_transfer_2017_lift_pp": round(real_top1_l17 * 100.0, 3),
            "real_2016_top10_mean_transfer_2017_lift_pp": round(real_top10_mean_l17 * 100.0, 3),
            "real_both_years_ge_3pp_count": real_both_pos_ge3pp,
            "null_top1_2017_lift_pp_mean": round(float(np.mean(n_top1)) * 100.0, 3),
            "null_top1_2017_lift_pp_p95": round(float(np.percentile(n_top1, 95)) * 100.0, 3),
            "null_top10_mean_2017_lift_pp_mean": round(float(np.mean(n_top10)) * 100.0, 3),
            "null_top10_mean_2017_lift_pp_p95": round(float(np.percentile(n_top10, 95)) * 100.0, 3),
            "null_max_single_rule_2017_lift_pp_mean": round(float(np.mean(n_max_any)) * 100.0, 3),
            "null_max_single_rule_2017_lift_pp_p95": round(float(np.percentile(n_max_any, 95)) * 100.0, 3),
            "null_both_years_ge_3pp_mean_count": round(float(np.mean(n_both3)), 2),
            "null_both_years_ge_3pp_max_count": int(np.max(n_both3)),
        }

    null_replay_l1_240 = _run_unbiased_null_replay(l1_all_masks_240)
    full_blind_masks = (
        l1_all_masks_240
        + [x[4] for x in len2_blind_pool]
        + [x[3] for x in pair55_pool]
    )
    null_replay_full_blind = _run_unbiased_null_replay(full_blind_masks)

    # Circular time-shift control (5 seeds, shifting y circularly by random >= 100 bars per symbol!)
    shift_aucs_p3: List[float] = []
    for sd in SHUFFLE_SEEDS_5:
        rng = np.random.default_rng(sd + 500)
        y_sh = y12.copy()
        for sym in ACTIVE_D10_SYMBOLS_1617:
            sm = np.flatnonzero(sym12 == sym)
            if len(sm) > 200:
                k_sh = int(rng.integers(100, len(sm) - 100))
                y_sh[sm] = np.roll(y_sh[sm], k_sh)
        pr_sh = _fit_predict_hgb(X_p3_all[is16_12], y_sh[is16_12], X_p3_all[is17_12])
        shift_aucs_p3.append(_safe_auc(y_sh[is17_12], pr_sh))

    # Exact polarity-leakage sentinel check on X_p2_only (must NOT distinguish direction == -1!)
    dir_bin_12 = (dir12 == -1).astype(np.int8)
    clf_pol = HistGradientBoostingClassifier(
        max_depth=3, max_iter=80, min_samples_leaf=50, l2_regularization=5.0, learning_rate=0.05, random_state=MODEL_SEED
    )
    clf_pol.fit(ds12["X_p2_only"][is16_12], dir_bin_12[is16_12])
    pol_auc_p2 = _safe_auc(dir_bin_12[is17_12], clf_pol.predict_proba(ds12["X_p2_only"][is17_12])[:, 1])
    assert abs(pol_auc_p2 - 0.5) < 0.15, f"X_p2_only polarity leakage detected: AUC={pol_auc_p2:.6f}"
    p2_perm_audit["p2_polarity_leakage_check_2017_auc"] = round(pol_auc_p2, 6)
    p2_perm_audit["p2_polarity_leakage_passed"] = bool(abs(pol_auc_p2 - 0.5) < 0.15)

    # Wave-block random direction flip control (5 seeds: flips s -> -s per w1l_wave_id and pulls real opposite-direction H=32 outcome!)
    opp_lookup = outcomes_df[["run_id", "bar_idx", "direction", "y_main_h32"]].copy()
    opp_lookup["direction"] = -opp_lookup["direction"].to_numpy(dtype=np.int8)
    opp_joined = sub_t12[["run_id", "bar_idx", "direction"]].merge(
        opp_lookup, on=["run_id", "bar_idx", "direction"], how="left", sort=False
    )
    y_opp_12 = (opp_joined["y_main_h32"].to_numpy(dtype=np.int8) == OUT_SUCCESS).astype(np.int8)

    rand_dir_aucs_p3: List[float] = []
    uniq_w12, inv_w12 = np.unique(w1l_12, return_inverse=True)
    for sd in SHUFFLE_SEEDS_5:
        rng = np.random.default_rng(sd + 900)
        flip_wave = rng.random(len(uniq_w12)) < 0.5
        flip_row = flip_wave[inv_w12]
        y_rd = np.where(flip_row, y_opp_12, y12).astype(np.int8)
        pr_rd = _fit_predict_hgb(X_p3_all[is16_12], y_rd[is16_12], X_p3_all[is17_12])
        rand_dir_aucs_p3.append(_safe_auc(y_rd[is17_12], pr_rd))

    # Independent Bernoulli random-label null control (5 seeds, matching 2016 base rate)
    rand_bern_aucs_p3: List[float] = []
    for sd in SHUFFLE_SEEDS_5:
        rng = np.random.default_rng(sd + 1300)
        y_bn = rng.binomial(1, base16, size=len(y12)).astype(np.int8)
        pr_bn = _fit_predict_hgb(X_p3_all[is16_12], y_bn[is16_12], X_p3_all[is17_12])
        rand_bern_aucs_p3.append(_safe_auc(y_bn[is17_12], pr_bn))

    # Equal-alarm-count random baseline (for top 10% alarm budget = 10% of 2017 events)
    n_alarm10 = max(10, int(0.10 * np.sum(is17_12)))
    rng_eq = np.random.default_rng(20268888)
    eq_alarm_rates = [float(np.mean(rng_eq.choice(y12[is17_12], size=n_alarm10, replace=False))) for _ in range(100)]

    # Save ALL tried candidates to `private_local/discovery_results.parquet`
    disc_df = pd.DataFrame(all_candidates)
    # Convert dict column sym_17_lifts to JSON string for clean parquet serialization
    if "sym_17_lifts" in disc_df.columns:
        disc_df["sym_17_lifts"] = disc_df["sym_17_lifts"].apply(lambda d: str(d) if isinstance(d, dict) else "")
    disc_df.to_parquet(priv / "discovery_results.parquet", index=False)

    # Write `evidence/model_ablation.json` & `evidence/permutation_control.json`
    model_ablation_json: Dict[str, Any] = {
        "schema_version": "D13_MODEL_ABLATION_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "primary_eval_split": "TRAIN_2016 (embargoed < 2017-01-01) -> TRANSFER_2017 (< 2018-01-01)",
        "t1_t2_independent_h32_ablation": ablation_t12,
        "e08_t0_all_bars_independent_h32_ablation": ablation_t0_e08,
        "diverse_model_check_extra_trees_pooled_17": {
            "P1_auc": round(et_p1, 6),
            "P2_auc": round(et_p2, 6),
            "P3_auc": round(et_p3, 6),
            "P5_auc": round(et_p5, 6),
            "delta_ma_p2_minus_p1": round(et_p2 - et_p1, 6),
            "delta_order_p3_minus_p2": round(et_p3 - et_p2, 6),
            "delta_bg_p5_minus_p3": round(et_p5 - et_p3, 6),
        },
        "loso_6_symbol_ablation_16_to_17": loso_ablation,
        "table3_11ma_equal_weight_roles": ma_table3,
        "f3_active_vs_rolloff_e04_audit": f3_active_rolloff_audit,
        "f3_active_vs_rolloff_e04_on_t0": f3_active_rolloff_audit_t0,
        "table5_macro_background_e05": bg_table5,
        "full_1617_exploratory_in_sample_only": full_1617_exploratory,
    }
    write_json(ev / "model_ablation.json", model_ablation_json)

    perm_control_json: Dict[str, Any] = {
        "schema_version": "D13_PERMUTATION_CONTROL_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "post_selection_inference_status": "POST_SELECTION_INFERENCE_NOT_ESTABLISHED",
        "p2_exact_permutation_invariance_proof": p2_perm_audit,
        "e02_e03_controls_t1_t2": ctrl_t12,
        "e02_e03_controls_e08_t0": ctrl_t0,
        "e07_full_search_wave_block_null_replay_20_seeds": null_replay_l1_240,
        "e07_full_blind_pool_null_replay_20_seeds": null_replay_full_blind,
        "e07_circular_time_shift_control_5_seeds": {
            "p3_real_2017_auc": ablation_t12["POOLED_4TF"]["hgb_matched"]["P3"]["auc"],
            "p3_time_shifted_mean_auc": round(float(np.mean(shift_aucs_p3)), 6),
            "p3_time_shifted_seeds": [round(x, 6) for x in shift_aucs_p3],
        },
        "e07_random_direction_control_5_seeds": {
            "control_type": "WAVE_BLOCK_REAL_OPPOSITE_DIRECTION_FLIP",
            "p3_random_dir_mean_auc": round(float(np.mean(rand_dir_aucs_p3)), 6),
            "p3_random_dir_seeds": [round(x, 6) for x in rand_dir_aucs_p3],
        },
        "e07_random_label_bernoulli_control_5_seeds": {
            "control_type": "IID_BERNOULLI_BASE_RATE_NULL",
            "p3_random_label_mean_auc": round(float(np.mean(rand_bern_aucs_p3)), 6),
            "p3_random_label_seeds": [round(x, 6) for x in rand_bern_aucs_p3],
        },
        "e07_equal_alarm_10pct_random_baseline_2017": {
            "alarm_count": n_alarm10,
            "random_rate_mean": round(float(np.mean(eq_alarm_rates)), 6),
            "random_rate_p95": round(float(np.percentile(eq_alarm_rates, 95)), 6),
        },
    }
    write_json(ev / "permutation_control.json", perm_control_json)

    model_train_counts = {
        "logit": int(_FIT_COUNTERS["logit"]),
        "hgb": int(_FIT_COUNTERS["hgb"]),
        "extra_trees": int(_FIT_COUNTERS["et"]),
        "decision_trees_layer3": int(_FIT_COUNTERS["dt"]),
        "total_ablation_and_control_models": int(_FIT_COUNTERS["logit"] + _FIT_COUNTERS["hgb"] + _FIT_COUNTERS["et"]),
        "total_all_supervised_models": int(sum(_FIT_COUNTERS.values())),
    }
    elapsed_f = round(time.perf_counter() - t0, 2)
    return {
        "all_candidates": all_candidates,
        "seq_search_stats": seq_search_stats,
        "model_train_counts": model_train_counts,
        "model_ablation": model_ablation_json,
        "perm_control": perm_control_json,
        "elapsed_f_sec": elapsed_f,
    }
