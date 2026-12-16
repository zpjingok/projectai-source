"""Self-Contained Triple-Purged Parsimonious Causal Readout Models, Dilution Governance, Multi-Horizon &
Within-(Sym x Year x TF) Anti-Shortcut Audits, and Corrected Control-N3_v2 Calibration for WO-R2-PARSIMONY-01.

ZERO torch imports, ZERO GPU, ZERO Batch 1 M3 weights.
Uses `observed=True` on all pandas Categorical groupby calls for full pandas 2.x / 3.x compatibility.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from .protocol_r2p import (
    BOOT_DRAWS_R2P,
    CONTROL_N3_V2_ABS_MEDIAN_MAX,
    CONTROL_N3_V2_BOOT_DRAWS,
    CONTROL_N3_V2_FPR_MAX,
    CONTROL_N3_V2_PERMS,
    ELASTICNET_C_GRID,
    ELASTICNET_L1_RATIO,
    LR_C_GRID,
    SEED_R2P,
    TOP_QUOTA_FRAC,
    TOPK_GRID,
)

WINDOW_LEN = 128
EMBARGO_BARS = 128
TF_SECONDS: dict[str, int] = {
    "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}


def wall_year_ts(year: int) -> int:
    """Shanghai wall-clock epoch seconds for YYYY-01-01 00:00:00 (exact match to project convention)."""
    return int(dt.datetime(int(year), 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def deterministic_seed_r2p(*parts: Any) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(h[:4], "little") & 0x7FFFFFFF


def compute_wave_equal_weights(wave_ids: np.ndarray | pd.Series) -> np.ndarray:
    arr = np.asarray(wave_ids)
    if arr.size == 0:
        return np.array([], dtype=np.float64)
    _, inv, counts = np.unique(arr, return_inverse=True, return_counts=True)
    return 1.0 / counts[inv].astype(np.float64)


def uid_tiebreak_rank_order(scores: np.ndarray, uid_hashes: np.ndarray) -> np.ndarray:
    s = np.asarray(scores, dtype=np.float64)
    u = np.asarray(uid_hashes, dtype=str)
    return np.lexsort((u, -s))


def select_top_quota_mask(scores: np.ndarray, uid_hashes: np.ndarray, quota_frac: float = TOP_QUOTA_FRAC) -> np.ndarray:
    n = len(scores)
    k = int(math.floor(float(quota_frac) * n))
    mask = np.zeros(n, dtype=bool)
    if k <= 0:
        return mask
    order = uid_tiebreak_rank_order(scores, uid_hashes)
    mask[order[:k]] = True
    return mask


def weighted_roc_auc_exact(y: np.ndarray, scores: np.ndarray, weights: np.ndarray | None = None) -> float:
    y_b = np.asarray(y, dtype=np.float64)
    s = np.asarray(scores, dtype=np.float64)
    w = np.ones(len(y_b), dtype=np.float64) if weights is None else np.asarray(weights, dtype=np.float64)
    if y_b.size == 0:
        return math.nan
    order = np.argsort(s, kind="mergesort")
    s_ord = s[order]
    wp = w[order] * y_b[order]
    wn = w[order] * (1.0 - y_b[order])
    tot_p = float(wp.sum())
    tot_n = float(wn.sum())
    if tot_p <= 0.0 or tot_n <= 0.0:
        return math.nan
    change = np.r_[True, s_ord[1:] != s_ord[:-1]]
    starts = np.flatnonzero(change)
    if len(starts) < len(s_ord):
        wp = np.add.reduceat(wp, starts)
        wn = np.add.reduceat(wn, starts)
    cum_wn_prev = np.cumsum(wn) - wn
    return float(np.sum(wp * (cum_wn_prev + 0.5 * wn))) / (tot_p * tot_n)


def build_cluster_mult_matrix(cluster_ids: np.ndarray, *, draws: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    _, g_inv = np.unique(np.asarray(cluster_ids, dtype=str), return_inverse=True)
    n_g = int(g_inv.max()) + 1 if g_inv.size else 0
    rng = np.random.default_rng(int(seed))
    if n_g == 0:
        return g_inv, np.zeros((draws, 0), dtype=np.int32)
    idx = rng.integers(0, n_g, size=(draws, n_g), dtype=np.int32)
    mult = np.zeros((draws, n_g), dtype=np.int32)
    rows = np.repeat(np.arange(draws, dtype=np.int32), n_g)
    np.add.at(mult, (rows, idx.ravel()), 1)
    return g_inv, mult


def _vectorized_boot_weighted_auc(
    y: np.ndarray,
    scores: np.ndarray,
    base_weights: np.ndarray,
    g_inv: np.ndarray,
    g_mult: np.ndarray,
    *,
    chunk_size: int = 250,
) -> np.ndarray:
    draws = g_mult.shape[0]
    y_f = np.asarray(y, dtype=np.float64)
    s = np.asarray(scores, dtype=np.float64)
    w = np.asarray(base_weights, dtype=np.float64)
    order = np.argsort(s, kind="mergesort")
    s_ord, y_ord, w_ord, g_ord = s[order], y_f[order], w[order], g_inv[order]
    change = np.r_[True, s_ord[1:] != s_ord[:-1]]
    starts = np.flatnonzero(change)
    has_ties = len(starts) < len(s_ord)

    out = np.full(draws, np.nan, dtype=np.float64)
    for lo in range(0, draws, chunk_size):
        hi = min(draws, lo + chunk_size)
        m_chunk = g_mult[lo:hi, g_ord].astype(np.float64)
        w_eff = m_chunk * w_ord[None, :]
        wp = w_eff * y_ord[None, :]
        wn = w_eff * (1.0 - y_ord)[None, :]
        if has_ties:
            wp = np.add.reduceat(wp, starts, axis=1)
            wn = np.add.reduceat(wn, starts, axis=1)
        tot_p = wp.sum(axis=1)
        tot_n = wn.sum(axis=1)
        valid = (tot_p > 0.0) & (tot_n > 0.0)
        if np.any(valid):
            wp_v, wn_v = wp[valid], wn[valid]
            cum_wn_prev = np.cumsum(wn_v, axis=1) - wn_v
            num = np.sum(wp_v * (cum_wn_prev + 0.5 * wn_v), axis=1)
            res = np.full(hi - lo, np.nan, dtype=np.float64)
            res[valid] = num / (tot_p[valid] * tot_n[valid])
            out[lo:hi] = res
    return out


def _vectorized_boot_top_quota_rate(
    y_num: np.ndarray,
    scores: np.ndarray,
    uid_hashes: np.ndarray,
    base_weights: np.ndarray,
    g_inv: np.ndarray,
    g_mult: np.ndarray,
    *,
    quota_frac: float = TOP_QUOTA_FRAC,
    valid_mask: np.ndarray | None = None,
    chunk_size: int = 250,
) -> tuple[float, np.ndarray]:
    y_f = np.asarray(y_num, dtype=np.float64)
    w = np.asarray(base_weights, dtype=np.float64)
    vm = np.ones(len(y_f), dtype=bool) if valid_mask is None else np.asarray(valid_mask, dtype=bool)
    order = uid_tiebreak_rank_order(scores, uid_hashes)

    n = len(y_f)
    k_obs = int(math.floor(float(quota_frac) * n))
    sel_obs = np.zeros(n, dtype=bool)
    if k_obs > 0:
        sel_obs[order[:k_obs]] = True
    sel_v = sel_obs & vm & np.isfinite(y_f)
    obs_val = float(np.sum(w[sel_v] * y_f[sel_v]) / np.sum(w[sel_v])) if np.any(sel_v) and np.sum(w[sel_v]) > 0 else math.nan

    draws = g_mult.shape[0]
    y_ord = np.where(vm[order] & np.isfinite(y_f[order]), y_f[order], 0.0)
    vm_ord = (vm[order] & np.isfinite(y_f[order])).astype(np.float64)
    w_ord, g_ord = w[order], g_inv[order]

    out = np.full(draws, np.nan, dtype=np.float64)
    for lo in range(0, draws, chunk_size):
        hi = min(draws, lo + chunk_size)
        m_chunk = g_mult[lo:hi, g_ord].astype(np.float64)
        k_draw = np.floor(float(quota_frac) * m_chunk.sum(axis=1))
        csum = np.cumsum(m_chunk, axis=1)
        take_copies = np.clip(k_draw[:, None] - (csum - m_chunk), 0.0, m_chunk)
        w_sel = take_copies * w_ord[None, :] * vm_ord[None, :]
        den = w_sel.sum(axis=1)
        num = (w_sel * y_ord[None, :]).sum(axis=1)
        ok = den > 0.0
        res = np.full(hi - lo, np.nan, dtype=np.float64)
        res[ok] = num[ok] / den[ok]
        out[lo:hi] = res
    return obs_val, out


def paired_conservative_cluster_bootstrap(
    *,
    y: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    uid_hashes: np.ndarray,
    weights: np.ndarray,
    sym30d_clusters: np.ndarray,
    cal30d_clusters: np.ndarray,
    metric: str = "auc",
    valid_mask: np.ndarray | None = None,
    draws: int = BOOT_DRAWS_R2P,
    seed: int = SEED_R2P,
    quota_frac: float = TOP_QUOTA_FRAC,
    flip_sign_for_p: bool = False,
) -> dict[str, Any]:
    g_sym, m_sym = build_cluster_mult_matrix(sym30d_clusters, draws=draws, seed=seed)
    g_cal, m_cal = build_cluster_mult_matrix(cal30d_clusters, draws=draws, seed=seed + 100003)

    if metric == "auc":
        obs_c = weighted_roc_auc_exact(y, scores_cand, weights)
        obs_b = weighted_roc_auc_exact(y, scores_base, weights)
        obs_d = float(obs_c - obs_b)
        rep_sym = _vectorized_boot_weighted_auc(y, scores_cand, weights, g_sym, m_sym) - _vectorized_boot_weighted_auc(y, scores_base, weights, g_sym, m_sym)
        rep_cal = _vectorized_boot_weighted_auc(y, scores_cand, weights, g_cal, m_cal) - _vectorized_boot_weighted_auc(y, scores_base, weights, g_cal, m_cal)
    elif metric == "top_quota":
        obs_c, rc_sym = _vectorized_boot_top_quota_rate(y, scores_cand, uid_hashes, weights, g_sym, m_sym, quota_frac=quota_frac, valid_mask=valid_mask)
        obs_b, rb_sym = _vectorized_boot_top_quota_rate(y, scores_base, uid_hashes, weights, g_sym, m_sym, quota_frac=quota_frac, valid_mask=valid_mask)
        _, rc_cal = _vectorized_boot_top_quota_rate(y, scores_cand, uid_hashes, weights, g_cal, m_cal, quota_frac=quota_frac, valid_mask=valid_mask)
        _, rb_cal = _vectorized_boot_top_quota_rate(y, scores_base, uid_hashes, weights, g_cal, m_cal, quota_frac=quota_frac, valid_mask=valid_mask)
        obs_d = float(obs_c - obs_b)
        rep_sym = rc_sym - rb_sym
        rep_cal = rc_cal - rb_cal
    else:
        raise ValueError(f"Unknown metric: {metric}")

    def _summ(rep: np.ndarray) -> dict[str, Any]:
        v = rep[np.isfinite(rep)]
        if v.size == 0 or not math.isfinite(obs_d):
            return {"ci_low": math.nan, "ci_high": math.nan, "p_one_sided": math.nan, "valid_draws": 0}
        lo, hi = [float(x) for x in np.quantile(v, [0.025, 0.975])]
        if flip_sign_for_p:
            p_one = float((1 + np.sum(-(v - obs_d) >= (-obs_d))) / (len(v) + 1))
        else:
            p_one = float((1 + np.sum((v - obs_d) >= obs_d)) / (len(v) + 1))
        return {"ci_low": lo, "ci_high": hi, "p_one_sided": p_one, "valid_draws": int(len(v))}

    s_sym = _summ(rep_sym)
    s_cal = _summ(rep_cal)
    return {
        "cand_value": float(obs_c),
        "base_value": float(obs_b),
        "delta": obs_d,
        "symbol_30d_BS": s_sym,
        "global_calendar_30d_BS": s_cal,
        "conservative_ci_low": float(min(s_sym["ci_low"], s_cal["ci_low"])),
        "conservative_ci_high": float(max(s_sym["ci_high"], s_cal["ci_high"])),
        "conservative_p_one_sided": float(max(s_sym["p_one_sided"], s_cal["p_one_sided"])),
    }


def fit_transform_single_block(
    X_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    apply_pca: bool = True,
    clip_val: float = 8.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    Xtr = np.asarray(X_tr, dtype=np.float64)
    Xte = np.asarray(X_te, dtype=np.float64)
    Xtr = np.where(np.isfinite(Xtr), Xtr, np.nan)
    Xte = np.where(np.isfinite(Xte), Xte, np.nan)
    with np.errstate(all="ignore"):
        med = np.nanmedian(Xtr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    Xtr = np.clip(np.where(np.isnan(Xtr), med[None, :], Xtr), -clip_val, clip_val)
    Xte = np.clip(np.where(np.isnan(Xte), med[None, :], Xte), -clip_val, clip_val)
    mu = Xtr.mean(axis=0)
    sd = Xtr.std(axis=0)
    sd_safe = np.where(sd > 1e-12, sd, 1.0)
    Ztr = np.clip((Xtr - mu[None, :]) / sd_safe[None, :], -clip_val, clip_val)
    Zte = np.clip((Xte - mu[None, :]) / sd_safe[None, :], -clip_val, clip_val)
    in_dim = int(Ztr.shape[1])
    if apply_pca and in_dim > 1 and Ztr.shape[0] > 2 and float(np.var(Ztr)) > 1e-12:
        pca = PCA(n_components=0.99, svd_solver="full")
        Ztr_p = pca.fit_transform(Ztr)
        Zte_p = pca.transform(Zte)
        return Ztr_p, Zte_p, {"in_dim": in_dim, "out_dim": int(Ztr_p.shape[1]), "pca": True}
    return Ztr, Zte, {"in_dim": in_dim, "out_dim": in_dim, "pca": False}


def build_triple_purged_fold_masks_r2p(
    df: pd.DataFrame,
    val_year: int,
    *,
    train_start_year: int = 2016,
    e1_exit_ts_col: str | None = "e1_exit_ts",
    segment_key_col: str | None = "segment_key",
    embargo_bars: int = EMBARGO_BARS,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    val_start = wall_year_ts(val_year)
    val_end = wall_year_ts(val_year + 1)
    tr_start = wall_year_ts(train_start_year)

    c_ts = df["signal_close_ts"].to_numpy(dtype=np.int64)
    o_end = df["outcome_end_ts"].to_numpy(dtype=np.int64)
    if e1_exit_ts_col and e1_exit_ts_col in df.columns:
        e1_ts = df[e1_exit_ts_col].fillna(-1).to_numpy(dtype=np.int64)
        eff_end = np.where(e1_ts > 0, np.maximum(o_end, e1_ts), o_end)
    else:
        eff_end = o_end

    val_mask = (c_ts >= val_start) & (c_ts < val_end) & (o_end < val_end)
    tr_raw = (c_ts >= tr_start) & (c_ts < val_start)
    g1_ok = eff_end < val_start
    nw = df["natural_wave_id"].astype(str).to_numpy()
    val_nw = set(nw[val_mask])
    g2_ok = ~np.isin(nw, list(val_nw))

    syms = df["symbol"].astype(str).to_numpy()
    tfs = df["timeframe"].astype(str).to_numpy()
    bars = df["bar_idx"].to_numpy(dtype=np.int64)
    wstarts = df["win_start_ts"].to_numpy(dtype=np.int64)
    segs = df[segment_key_col].astype(str).to_numpy() if (segment_key_col and segment_key_col in df.columns) else None

    first_val_info: dict[tuple[str, str], dict[str, Any]] = {}
    for vi in np.flatnonzero(val_mask):
        key = (str(syms[vi]), str(tfs[vi]))
        cur = first_val_info.get(key)
        ws_v = int(wstarts[vi])
        ts_v = int(c_ts[vi])
        if cur is None or ws_v < cur["ws"] or (ws_v == cur["ws"] and ts_v < cur["ts"]):
            first_val_info[key] = {"ws": ws_v, "ts": ts_v, "bar": int(bars[vi]), "seg": str(segs[vi]) if segs is not None else None, "tfs": TF_SECONDS[str(tfs[vi])]}

    g3_ok = np.ones(len(df), dtype=bool)
    for ti in np.flatnonzero(tr_raw):
        info = first_val_info.get((str(syms[ti]), str(tfs[ti])))
        if info is None:
            continue
        if int(c_ts[ti]) >= info["ws"] - int(embargo_bars) * int(info["tfs"]):
            g3_ok[ti] = False
            continue
        if info["seg"] is None or (segs is not None and str(segs[ti]) == info["seg"]):
            if int(bars[ti]) >= info["bar"] - (WINDOW_LEN - 1) - int(embargo_bars):
                g3_ok[ti] = False

    train_mask = tr_raw & g1_ok & g2_ok & g3_ok
    audit = {
        "val_year": int(val_year),
        "n_train_raw": int(tr_raw.sum()),
        "n_purged_outcome_end": int((tr_raw & (~g1_ok)).sum()),
        "n_purged_shared_wave": int((tr_raw & g1_ok & (~g2_ok)).sum()),
        "n_purged_embargo_128b": int((tr_raw & g1_ok & g2_ok & (~g3_ok)).sum()),
        "n_train_final": int(train_mask.sum()),
        "n_val_final": int(val_mask.sum()),
    }
    return train_mask, val_mask, audit


def build_inner_chronological_purged_splits_r2p(
    tr_df: pd.DataFrame,
    *,
    n_splits: int = 3,
    e1_exit_ts_col: str | None = "e1_exit_ts",
    segment_key_col: str | None = "segment_key",
    embargo_bars: int = EMBARGO_BARS,
) -> list[tuple[np.ndarray, np.ndarray]]:
    n = len(tr_df)
    c_ts = tr_df["signal_close_ts"].to_numpy(dtype=np.int64)
    o_end = tr_df["outcome_end_ts"].to_numpy(dtype=np.int64)
    if e1_exit_ts_col and e1_exit_ts_col in tr_df.columns:
        e1_ts = tr_df[e1_exit_ts_col].fillna(-1).to_numpy(dtype=np.int64)
        eff_end = np.where(e1_ts > 0, np.maximum(o_end, e1_ts), o_end)
    else:
        eff_end = o_end

    order = np.lexsort((np.arange(n, dtype=np.int64), c_ts))
    chunks = np.array_split(order, n_splits + 1)
    nw = tr_df["natural_wave_id"].astype(str).to_numpy()
    syms = tr_df["symbol"].astype(str).to_numpy()
    tfs = tr_df["timeframe"].astype(str).to_numpy()
    bars = tr_df["bar_idx"].to_numpy(dtype=np.int64)
    wstarts = tr_df["win_start_ts"].to_numpy(dtype=np.int64)
    segs = tr_df[segment_key_col].astype(str).to_numpy() if (segment_key_col and segment_key_col in tr_df.columns) else None

    splits: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(1, n_splits + 1):
        val_idx = chunks[k]
        cand_tr = np.concatenate(chunks[:k])
        if len(val_idx) == 0 or len(cand_tr) == 0:
            continue
        val_start_ts = int(c_ts[val_idx].min())
        val_nw = set(nw[val_idx])
        first_val: dict[tuple[str, str], tuple[int, int, str | None, int]] = {}
        for vi in val_idx:
            key = (str(syms[vi]), str(tfs[vi]))
            ws_v = int(wstarts[vi])
            seg_v = str(segs[vi]) if segs is not None else None
            if key not in first_val or ws_v < first_val[key][0]:
                first_val[key] = (ws_v, int(bars[vi]), seg_v, TF_SECONDS[str(tfs[vi])])
        kept = []
        for ti in cand_tr:
            if int(c_ts[ti]) >= val_start_ts or int(eff_end[ti]) >= val_start_ts or str(nw[ti]) in val_nw:
                continue
            key = (str(syms[ti]), str(tfs[ti]))
            if key in first_val:
                ws_v, bi_v, seg_v, tfs_v = first_val[key]
                if int(c_ts[ti]) >= ws_v - int(embargo_bars) * tfs_v:
                    continue
                if (seg_v is None or (segs is not None and str(segs[ti]) == seg_v)) and int(bars[ti]) >= bi_v - (WINDOW_LEN - 1) - int(embargo_bars):
                    continue
            kept.append(int(ti))
        if len(kept) >= 20:
            splits.append((np.asarray(kept, dtype=np.int64), np.asarray(val_idx, dtype=np.int64)))
    return splits


def _prob_to_logit(p: np.ndarray, eps: float = 1e-4) -> np.ndarray:
    pc = np.clip(np.asarray(p, dtype=np.float64), eps, 1.0 - eps)
    return np.log(pc / (1.0 - pc))


def _fit_lr_prob(X_tr: np.ndarray, y_tr: np.ndarray, w_tr: np.ndarray, X_te: np.ndarray, C: float) -> tuple[np.ndarray, np.ndarray]:
    if len(np.unique(y_tr)) < 2 or X_tr.shape[1] == 0:
        base_p = float(np.average(y_tr, weights=w_tr)) if len(y_tr) > 0 and np.sum(w_tr) > 0 else 0.5
        return np.full(len(X_te), base_p, dtype=np.float64), np.zeros(X_tr.shape[1], dtype=np.float64)
    clf = LogisticRegression(C=float(C), solver="lbfgs", max_iter=1000)
    clf.fit(X_tr, y_tr, sample_weight=w_tr)
    return clf.predict_proba(X_te)[:, 1].astype(np.float64), clf.coef_.ravel().astype(np.float64)


def _sklearn_version_tuple() -> tuple[int, int]:
    parts = sklearn.__version__.split(".")
    return int(parts[0]), int(parts[1])


def fit_single_block_cv_oof_and_val(
    X_tr: np.ndarray,
    X_te: np.ndarray,
    y_tr: np.ndarray,
    wave_tr: np.ndarray,
    inner_splits: list[tuple[np.ndarray, np.ndarray]],
    *,
    apply_pca: bool = True,
    c_grid: tuple[float, ...] = LR_C_GRID,
) -> dict[str, Any]:
    n_tr = len(y_tr)
    w_tr_full = compute_wave_equal_weights(wave_tr)
    in_trans = []
    for itr, iva in inner_splits:
        xi_tr, xi_va, _ = fit_transform_single_block(X_tr[itr], X_tr[iva], apply_pca=apply_pca)
        in_trans.append((itr, iva, xi_tr, xi_va, compute_wave_equal_weights(wave_tr[itr]), compute_wave_equal_weights(wave_tr[iva])))

    best_c = float(c_grid[0])
    best_auc = -1.0
    best_in_oof = np.full(n_tr, np.nan, dtype=np.float64)
    for c_val in c_grid:
        aucs = []
        oof_c = np.full(n_tr, np.nan, dtype=np.float64)
        for itr, iva, xi_tr, xi_va, wi_tr, wi_va in in_trans:
            p_va, _ = _fit_lr_prob(xi_tr, y_tr[itr], wi_tr, xi_va, c_val)
            oof_c[iva] = p_va
            a = weighted_roc_auc_exact(y_tr[iva], p_va, wi_va)
            if math.isfinite(a):
                aucs.append(a)
        sc = float(np.mean(aucs)) if aucs else 0.5
        if sc > best_auc:
            best_auc = sc
            best_c = float(c_val)
            best_in_oof = oof_c

    xo_tr, xo_te, t_info = fit_transform_single_block(X_tr, X_te, apply_pca=apply_pca)
    p_val, coef = _fit_lr_prob(xo_tr, y_tr, w_tr_full, xo_te, best_c)
    return {
        "prob_val": p_val,
        "prob_in_oof": best_in_oof,
        "best_c": best_c,
        "best_inner_auc": best_auc,
        "out_dim": int(xo_tr.shape[1]),
        "coef": coef,
        "transform_info": t_info,
    }


def fit_concat_blocks_single_c(
    block_list: list[tuple[np.ndarray, np.ndarray, bool]],
    y_tr: np.ndarray,
    wave_tr: np.ndarray,
    inner_splits: list[tuple[np.ndarray, np.ndarray]],
    *,
    c_grid: tuple[float, ...] = LR_C_GRID,
) -> dict[str, Any]:
    w_tr_full = compute_wave_equal_weights(wave_tr)
    in_mats = []
    for itr, iva in inner_splits:
        tr_parts, va_parts = [], []
        for xtr_b, _, do_pca in block_list:
            a_tr, a_va, _ = fit_transform_single_block(xtr_b[itr], xtr_b[iva], apply_pca=do_pca)
            tr_parts.append(a_tr)
            va_parts.append(a_va)
        in_mats.append((itr, iva, np.concatenate(tr_parts, axis=1), np.concatenate(va_parts, axis=1),
                        compute_wave_equal_weights(wave_tr[itr]), compute_wave_equal_weights(wave_tr[iva])))

    best_c = float(c_grid[0])
    best_auc = -1.0
    for c_val in c_grid:
        aucs = []
        for itr, iva, xi_tr, xi_va, wi_tr, wi_va in in_mats:
            p_va, _ = _fit_lr_prob(xi_tr, y_tr[itr], wi_tr, xi_va, c_val)
            a = weighted_roc_auc_exact(y_tr[iva], p_va, wi_va)
            if math.isfinite(a):
                aucs.append(a)
        sc = float(np.mean(aucs)) if aucs else 0.5
        if sc > best_auc:
            best_auc = sc
            best_c = float(c_val)

    o_tr_p, o_te_p = [], []
    for xtr_b, xte_b, do_pca in block_list:
        a_tr, a_te, _ = fit_transform_single_block(xtr_b, xte_b, apply_pca=do_pca)
        o_tr_p.append(a_tr)
        o_te_p.append(a_te)
    Xtr_all = np.concatenate(o_tr_p, axis=1)
    Xte_all = np.concatenate(o_te_p, axis=1)
    p_val, _ = _fit_lr_prob(Xtr_all, y_tr, w_tr_full, Xte_all, best_c)
    return {"prob_val": p_val, "best_c": best_c, "best_inner_auc": best_auc, "out_dim": int(Xtr_all.shape[1])}


def fit_two_stage_meta_combiner(
    component_results: list[tuple[str, dict[str, Any]]],
    y_tr: np.ndarray,
    wave_tr: np.ndarray,
    *,
    meta_c: float = 0.1,
) -> dict[str, Any]:
    n_tr = len(y_tr)
    valid_mask = np.ones(n_tr, dtype=bool)
    in_logits, val_logits, names = [], [], []
    for nm, res in component_results:
        names.append(nm)
        pin = np.asarray(res["prob_in_oof"], dtype=np.float64)
        valid_mask &= np.isfinite(pin)
        in_logits.append(_prob_to_logit(np.where(np.isfinite(pin), pin, 0.5)))
        val_logits.append(_prob_to_logit(res["prob_val"]))

    Z_in = np.column_stack(in_logits)[valid_mask]
    Z_val = np.column_stack(val_logits)
    y_in = y_tr[valid_mask]
    w_in = compute_wave_equal_weights(wave_tr[valid_mask])

    if len(y_in) < 20 or len(np.unique(y_in)) < 2:
        p_val = 1.0 / (1.0 + np.exp(-np.mean(Z_val, axis=1)))
        return {"prob_val": p_val, "meta_weights": {nm: 1.0 / len(names) for nm in names}, "n_inner_oof": int(len(y_in))}

    mu = np.mean(Z_in, axis=0)
    sd = np.where(np.std(Z_in, axis=0) > 1e-6, np.std(Z_in, axis=0), 1.0)
    Z_in_s = np.clip((Z_in - mu) / sd, -8.0, 8.0)
    Z_val_s = np.clip((Z_val - mu) / sd, -8.0, 8.0)
    p_val, coef = _fit_lr_prob(Z_in_s, y_in, w_in, Z_val_s, meta_c)
    return {
        "prob_val": p_val,
        "meta_weights": {nm: float(c) for nm, c in zip(names, coef)},
        "n_inner_oof": int(len(y_in)),
    }


def fit_elasticnet_sparse_fold(
    X_tr: np.ndarray,
    X_te: np.ndarray,
    y_tr: np.ndarray,
    wave_tr: np.ndarray,
    inner_splits: list[tuple[np.ndarray, np.ndarray]],
    feature_names: list[str],
    *,
    c_grid: tuple[float, ...] = ELASTICNET_C_GRID,
    l1_ratio: float = ELASTICNET_L1_RATIO,
) -> dict[str, Any]:
    w_tr_full = compute_wave_equal_weights(wave_tr)
    in_trans = []
    for itr, iva in inner_splits:
        xi_tr, xi_va, _ = fit_transform_single_block(X_tr[itr], X_tr[iva], apply_pca=False)
        in_trans.append((itr, iva, xi_tr, xi_va, compute_wave_equal_weights(wave_tr[itr]), compute_wave_equal_weights(wave_tr[iva])))

    use_legacy_penalty = _sklearn_version_tuple() < (1, 8)

    def _fit_en(xtr, ytr, wtr, xte, c_v):
        if len(np.unique(ytr)) < 2:
            bp = float(np.average(ytr, weights=wtr)) if len(ytr) > 0 else 0.5
            return np.full(len(xte), bp, dtype=np.float64), np.zeros(xtr.shape[1], dtype=np.float64)
        kw: dict[str, Any] = dict(C=float(c_v), l1_ratio=float(l1_ratio), solver="saga", max_iter=400, tol=1e-3, random_state=17)
        if use_legacy_penalty:
            kw["penalty"] = "elasticnet"
        clf = LogisticRegression(**kw)
        clf.fit(xtr, ytr, sample_weight=wtr)
        return clf.predict_proba(xte)[:, 1].astype(np.float64), clf.coef_.ravel().astype(np.float64)

    best_c = float(c_grid[0])
    best_auc = -1.0
    for c_val in c_grid:
        aucs = []
        for itr, iva, xi_tr, xi_va, wi_tr, wi_va in in_trans:
            p_va, _ = _fit_en(xi_tr, y_tr[itr], wi_tr, xi_va, c_val)
            a = weighted_roc_auc_exact(y_tr[iva], p_va, wi_va)
            if math.isfinite(a):
                aucs.append(a)
        sc = float(np.mean(aucs)) if aucs else 0.5
        if sc > best_auc:
            best_auc = sc
            best_c = float(c_val)

    xo_tr, xo_te, _ = fit_transform_single_block(X_tr, X_te, apply_pca=False)
    p_val, coef = _fit_en(xo_tr, y_tr, w_tr_full, xo_te, best_c)
    nz_idx = np.flatnonzero(np.abs(coef) > 1e-6)
    top_order = nz_idx[np.argsort(-np.abs(coef[nz_idx]))]
    top_feats = [(feature_names[int(i)], float(coef[int(i)])) for i in top_order[:15]]
    return {
        "prob_val": p_val,
        "best_c": best_c,
        "best_inner_auc": best_auc,
        "n_nonzero_features": int(len(nz_idx)),
        "top_features": top_feats,
    }


def _screen_topk_indices_wave_auc(X_tr: np.ndarray, y_tr: np.ndarray, w_tr: np.ndarray, k: int) -> np.ndarray:
    p = X_tr.shape[1]
    scores = np.zeros(p, dtype=np.float64)
    for j in range(p):
        col = X_tr[:, j]
        if np.std(col) < 1e-12:
            scores[j] = 0.0
            continue
        a = weighted_roc_auc_exact(y_tr, col, w_tr)
        scores[j] = abs(a - 0.5) if math.isfinite(a) else 0.0
    order = np.lexsort((np.arange(p), -scores))
    return order[: min(int(k), p)]


def fit_train_only_topk_grid_fold(
    X_tr: np.ndarray,
    X_te: np.ndarray,
    y_tr: np.ndarray,
    wave_tr: np.ndarray,
    inner_splits: list[tuple[np.ndarray, np.ndarray]],
    feature_names: list[str],
    *,
    k_grid: tuple[int, ...] = TOPK_GRID,
    c_grid: tuple[float, ...] = LR_C_GRID,
) -> dict[int, dict[str, Any]]:
    w_tr_full = compute_wave_equal_weights(wave_tr)
    in_ranked = []
    max_k = max(k_grid)
    for itr, iva in inner_splits:
        xi_tr, xi_va, _ = fit_transform_single_block(X_tr[itr], X_tr[iva], apply_pca=False)
        wi_tr = compute_wave_equal_weights(wave_tr[itr])
        wi_va = compute_wave_equal_weights(wave_tr[iva])
        rk = _screen_topk_indices_wave_auc(xi_tr, y_tr[itr], wi_tr, max_k)
        in_ranked.append((itr, iva, xi_tr, xi_va, wi_tr, wi_va, rk))

    xo_tr, xo_te, _ = fit_transform_single_block(X_tr, X_te, apply_pca=False)
    outer_rk = _screen_topk_indices_wave_auc(xo_tr, y_tr, w_tr_full, max_k)

    out_by_k: dict[int, dict[str, Any]] = {}
    for k in k_grid:
        best_c = float(c_grid[0])
        best_auc = -1.0
        for c_val in c_grid:
            aucs = []
            for itr, iva, xi_tr, xi_va, wi_tr, wi_va, rk in in_ranked:
                idx_k = rk[:k]
                p_va, _ = _fit_lr_prob(xi_tr[:, idx_k], y_tr[itr], wi_tr, xi_va[:, idx_k], c_val)
                a = weighted_roc_auc_exact(y_tr[iva], p_va, wi_va)
                if math.isfinite(a):
                    aucs.append(a)
            sc = float(np.mean(aucs)) if aucs else 0.5
            if sc > best_auc:
                best_auc = sc
                best_c = float(c_val)
        sel_k = outer_rk[:k]
        p_val, coef = _fit_lr_prob(xo_tr[:, sel_k], y_tr, w_tr_full, xo_te[:, sel_k], best_c)
        out_by_k[int(k)] = {
            "prob_val": p_val,
            "best_c": best_c,
            "best_inner_auc": best_auc,
            "selected_features": [(feature_names[int(i)], float(c)) for i, c in zip(sel_k, coef)],
        }
    return out_by_k


def fit_reg_gbdt_fold(X_tr: np.ndarray, X_te: np.ndarray, y_tr: np.ndarray, wave_tr: np.ndarray) -> np.ndarray:
    w_tr = compute_wave_equal_weights(wave_tr)
    xo_tr, xo_te, _ = fit_transform_single_block(X_tr, X_te, apply_pca=False)
    if len(np.unique(y_tr)) < 2:
        return np.full(len(xo_te), float(np.average(y_tr, weights=w_tr)), dtype=np.float64)
    clf = HistGradientBoostingClassifier(
        max_depth=3, max_iter=100, learning_rate=0.05, min_samples_leaf=50, l2_regularization=10.0, random_state=17
    )
    clf.fit(xo_tr, y_tr, sample_weight=w_tr)
    return clf.predict_proba(xo_te)[:, 1].astype(np.float64)


def assert_triple_purge_invariants_r2p(proof_df: pd.DataFrame) -> list[str]:
    """Pandas 2.x/3.x-safe triple purge invariant validator (uses observed=True!)."""
    errs: list[str] = []
    if proof_df.empty:
        return ["EMPTY_PROOF_DF"]
    for (coh, fld), g in proof_df.groupby(["cohort", "fold"], observed=True):
        tr = g[g["role_train_or_val"] == "train"]
        va = g[g["role_train_or_val"] == "val"]
        if len(tr) == 0 or len(va) == 0:
            errs.append(f"{coh}|fold={fld}: empty train({len(tr)}) or val({len(va)})")
            continue
        f_start = int(va["fold_val_start_ts"].iloc[0])
        if int(tr["outcome_end_ts"].max()) >= f_start:
            errs.append(f"{coh}|fold={fld}: OUTCOME_END_LEAK max={int(tr['outcome_end_ts'].max())} >= {f_start}")
        if "e1_exit_ts" in tr.columns:
            e1_tr = tr["e1_exit_ts"].to_numpy(dtype=np.int64)
            bad_e1 = e1_tr[(e1_tr > 0) & (e1_tr >= f_start)]
            if len(bad_e1) > 0:
                errs.append(f"{coh}|fold={fld}: E1_EXIT_LEAK count={len(bad_e1)}")
        shared_w = set(tr["natural_wave_id_hash"]).intersection(set(va["natural_wave_id_hash"]))
        if shared_w:
            errs.append(f"{coh}|fold={fld}: SHARED_NATURAL_WAVE count={len(shared_w)}")
        va_first = va.groupby(["symbol_hash", "timeframe"], observed=True)["win_start_ts"].min().to_dict()
        for (sh, tf), grp_tr in tr.groupby(["symbol_hash", "timeframe"], observed=True):
            if (sh, tf) in va_first:
                emb_cut = int(va_first[(sh, tf)]) - EMBARGO_BARS * TF_SECONDS.get(str(tf), 3600)
                if int(grp_tr["signal_close_ts"].max()) >= emb_cut:
                    errs.append(f"{coh}|fold={fld}|{sh}|{tf}: EMBARGO_128B_VIOLATION")
    return errs


def compute_within_sym_year_tf_metrics(df: pd.DataFrame, score_col: str, *, quota_frac: float = TOP_QUOTA_FRAC) -> dict[str, Any]:
    w_all = compute_wave_equal_weights(df["natural_wave_id_hash"].to_numpy())
    df_loc = df.copy()
    df_loc["_w"] = w_all
    auc_num, auc_den, lift_num, lift_den, rate_num, base_num, n_strata_used = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0
    for _, g in df_loc.groupby(["symbol_hash", "fold", "timeframe"], observed=True):
        if len(g) < 10:
            continue
        y = g["y_primary"].to_numpy(dtype=np.int32)
        if len(np.unique(y)) < 2:
            continue
        w = g["_w"].to_numpy(dtype=np.float64)
        s = g[score_col].to_numpy(dtype=np.float64)
        u = g["event_uid_hash"].astype(str).to_numpy()
        sw = float(w.sum())
        if sw <= 0.0:
            continue
        a = weighted_roc_auc_exact(y, s, w)
        if not math.isfinite(a):
            continue
        k = max(1, int(math.floor(quota_frac * len(g))))
        sel = select_top_quota_mask(s, u, quota_frac=float(k) / float(len(g)))
        if not np.any(sel) or float(w[sel].sum()) <= 0.0:
            continue
        r_top = float(np.sum(w[sel] * y[sel]) / np.sum(w[sel]))
        r_base = float(np.sum(w * y) / sw)
        auc_num += sw * a
        auc_den += sw
        lift_num += sw * (r_top - r_base)
        rate_num += sw * r_top
        base_num += sw * r_base
        lift_den += sw
        n_strata_used += 1
    return {
        "n_strata_used": int(n_strata_used),
        "within_sym_year_tf_auc": float(auc_num / auc_den) if auc_den > 0 else math.nan,
        "within_sym_year_tf_top30_rate": float(rate_num / lift_den) if lift_den > 0 else math.nan,
        "within_sym_year_tf_base_rate": float(base_num / lift_den) if lift_den > 0 else math.nan,
        "within_sym_year_tf_top30_lift": float(lift_num / lift_den) if lift_den > 0 else math.nan,
    }


def compute_arm_full_metrics(df: pd.DataFrame, score_col: str, *, quota_frac: float = TOP_QUOTA_FRAC) -> dict[str, Any]:
    y = df["y_primary"].to_numpy(dtype=np.int32)
    s = df[score_col].to_numpy(dtype=np.float64)
    u = df["event_uid_hash"].astype(str).to_numpy()
    w = compute_wave_equal_weights(df["natural_wave_id_hash"].to_numpy())
    w_ev = np.ones(len(y), dtype=np.float64)

    sel = select_top_quota_mask(s, u, quota_frac=quota_frac)
    top_wave = float(np.sum(w[sel] * y[sel]) / np.sum(w[sel])) if np.any(sel) else math.nan
    top_ev = float(np.mean(y[sel])) if np.any(sel) else math.nan
    base_wave = float(np.sum(w * y) / np.sum(w))

    lv = df["l1_l2_eval_valid"].to_numpy(dtype=bool)
    l12 = df["is_l1_l2_strict"].to_numpy(dtype=np.float64)
    sel_lv = sel & lv
    stall_top = float(np.sum(w[sel_lv] * l12[sel_lv]) / np.sum(w[sel_lv])) if np.any(sel_lv) and np.sum(w[sel_lv]) > 0 else math.nan
    stall_base = float(np.sum(w[lv] * l12[lv]) / np.sum(w[lv])) if np.any(lv) and np.sum(w[lv]) > 0 else math.nan

    multi_h: dict[str, Any] = {}
    for h in (8, 16, 32, 48):
        col_na, col_ok = f"net_advance_atr_H{h}", f"valid_strict_H{h}"
        if col_na in df.columns and col_ok in df.columns:
            ok_m = df[col_ok].to_numpy(dtype=bool) & np.isfinite(df[col_na].to_numpy(dtype=np.float64))
            na_v = df[col_na].to_numpy(dtype=np.float64)
            sel_h = sel & ok_m
            mean_top = float(np.sum(w[sel_h] * na_v[sel_h]) / np.sum(w[sel_h])) if np.any(sel_h) and np.sum(w[sel_h]) > 0 else math.nan
            mean_all = float(np.sum(w[ok_m] * na_v[ok_m]) / np.sum(w[ok_m])) if np.any(ok_m) and np.sum(w[ok_m]) > 0 else math.nan
            multi_h[f"H{h}"] = {
                "n_valid": int(ok_m.sum()),
                "top30_mean_net_advance_atr": mean_top,
                "base_mean_net_advance_atr": mean_all,
                "top30_lift_atr": float(mean_top - mean_all) if (math.isfinite(mean_top) and math.isfinite(mean_all)) else math.nan,
            }

    sym_counts = df.loc[sel, "symbol_hash"].value_counts().to_numpy(dtype=np.float64)
    n_eff_sym = float(1.0 / np.sum((sym_counts / sym_counts.sum()) ** 2)) if (sym_counts.size > 0 and sym_counts.sum() > 0) else 0.0

    per_year = {}
    for yr, g in df.groupby("fold", observed=True):
        wy = compute_wave_equal_weights(g["natural_wave_id_hash"].to_numpy())
        per_year[str(int(yr))] = weighted_roc_auc_exact(g["y_primary"].to_numpy(dtype=np.int32), g[score_col].to_numpy(dtype=np.float64), wy)

    return {
        "n_events": int(len(df)),
        "n_natural_waves": int(df["natural_wave_id_hash"].nunique()),
        "base_rate_wave_weighted": base_wave,
        "auc_wave_weighted": weighted_roc_auc_exact(y, s, w),
        "auc_event_weighted": weighted_roc_auc_exact(y, s, w_ev),
        "top30_rate_wave_weighted": top_wave,
        "top30_rate_event_weighted": top_ev,
        "top30_lift_wave_weighted": float(top_wave - base_wave),
        "top30_stall_l1l2_wave_weighted": stall_top,
        "base_stall_l1l2_wave_weighted": stall_base,
        "top30_n_eff_symbols": n_eff_sym,
        "per_year_auc_wave_weighted": per_year,
        "within_sym_year_tf": compute_within_sym_year_tf_metrics(df, score_col, quota_frac=quota_frac),
        "multi_horizon_net_advance": multi_h,
    }


def compute_paired_comparison(df: pd.DataFrame, cand_col: str, base_col: str, *, tag: str, draws: int = BOOT_DRAWS_R2P) -> dict[str, Any]:
    y = df["y_primary"].to_numpy(dtype=np.int32)
    sc = df[cand_col].to_numpy(dtype=np.float64)
    sb = df[base_col].to_numpy(dtype=np.float64)
    u = df["event_uid_hash"].astype(str).to_numpy()
    w = compute_wave_equal_weights(df["natural_wave_id_hash"].to_numpy())
    sym_cl = df["sym30d_cluster"].astype(str).to_numpy()
    cal_cl = df["cal30d_cluster"].astype(str).to_numpy()
    lv = df["l1_l2_eval_valid"].to_numpy(dtype=bool)
    l12 = df["is_l1_l2_strict"].to_numpy(dtype=np.float64)

    b_auc = paired_conservative_cluster_bootstrap(
        y=y, scores_cand=sc, scores_base=sb, uid_hashes=u, weights=w,
        sym30d_clusters=sym_cl, cal30d_clusters=cal_cl, metric="auc", draws=draws, seed=deterministic_seed_r2p("R2P", tag, "auc"),
    )
    b_top = paired_conservative_cluster_bootstrap(
        y=y, scores_cand=sc, scores_base=sb, uid_hashes=u, weights=w,
        sym30d_clusters=sym_cl, cal30d_clusters=cal_cl, metric="top_quota", draws=draws, seed=deterministic_seed_r2p("R2P", tag, "top30"),
    )
    b_stl = paired_conservative_cluster_bootstrap(
        y=l12, scores_cand=sc, scores_base=sb, uid_hashes=u, weights=w,
        sym30d_clusters=sym_cl, cal30d_clusters=cal_cl, metric="top_quota", valid_mask=lv, draws=draws,
        seed=deterministic_seed_r2p("R2P", tag, "stall"), flip_sign_for_p=True,
    )

    yr_deltas = {}
    for yr, g in df.groupby("fold", observed=True):
        wy = compute_wave_equal_weights(g["natural_wave_id_hash"].to_numpy())
        yy = g["y_primary"].to_numpy(dtype=np.int32)
        yr_deltas[str(int(yr))] = float(
            weighted_roc_auc_exact(yy, g[cand_col].to_numpy(dtype=np.float64), wy)
            - weighted_roc_auc_exact(yy, g[base_col].to_numpy(dtype=np.float64), wy)
        )
    n_pos_years = int(sum(1 for v in yr_deltas.values() if math.isfinite(v) and v > 0.0))

    pooled_d = float(b_auc["delta"])
    worst_sym, worst_rem_d = None, math.inf
    for sh in sorted(df["symbol_hash"].astype(str).unique()):
        sub = df[df["symbol_hash"].astype(str) != sh]
        if len(sub) < 20:
            continue
        ysub = sub["y_primary"].to_numpy(dtype=np.int32)
        if len(np.unique(ysub)) < 2:
            continue
        wsub = compute_wave_equal_weights(sub["natural_wave_id_hash"].to_numpy())
        d_sub = float(
            weighted_roc_auc_exact(ysub, sub[cand_col].to_numpy(dtype=np.float64), wsub)
            - weighted_roc_auc_exact(ysub, sub[base_col].to_numpy(dtype=np.float64), wsub)
        )
        if d_sub < worst_rem_d:
            worst_rem_d, worst_sym = d_sub, sh
    l1o_retention = float(worst_rem_d / pooled_d) if (pooled_d > 1e-9 and math.isfinite(worst_rem_d)) else None

    return {
        "auc_wave_weighted": b_auc,
        "top30_rate_wave_weighted": b_top,
        "top30_stall_l1l2_wave_weighted": b_stl,
        "per_year_delta_auc": yr_deltas,
        "n_positive_years": n_pos_years,
        "n_eval_years": int(len(yr_deltas)),
        "leave_top1_symbol_out": {
            "worst_dropped_symbol_hash": worst_sym,
            "remaining_delta_auc": float(worst_rem_d) if math.isfinite(worst_rem_d) else None,
            "retention_ratio_vs_pooled": l1o_retention,
        },
    }


def run_control_n3_v2_cal30d_permutation(
    folds_cache: list[dict[str, Any]],
    *,
    meta_all: pd.DataFrame,
    y_all: np.ndarray,
    cand_key: str,
    base_key: str,
    n_perms: int = CONTROL_N3_V2_PERMS,
    boot_draws: int = CONTROL_N3_V2_BOOT_DRAWS,
    seed: int = SEED_R2P,
) -> dict[str, Any]:
    rng = np.random.default_rng(int(seed))
    cal_blocks = (meta_all["signal_close_ts"].to_numpy(dtype=np.int64) // (30 * 86400)).astype(np.int64)
    val_idx_all = np.concatenate([f["val_idx"] for f in folds_cache])
    w_val = compute_wave_equal_weights(meta_all.iloc[val_idx_all]["natural_wave_id"].to_numpy())
    sym_cl_val = np.array(
        [f"{s}|{int(ts) // (30 * 86400)}" for s, ts in zip(meta_all.iloc[val_idx_all]["symbol"].to_numpy(), meta_all.iloc[val_idx_all]["signal_close_ts"].to_numpy())],
        dtype=str,
    )
    cal_cl_val = cal_blocks[val_idx_all].astype(str)
    g_sym, m_sym = build_cluster_mult_matrix(sym_cl_val, draws=boot_draws, seed=seed + 11)
    g_cal, m_cal = build_cluster_mult_matrix(cal_cl_val, draws=boot_draws, seed=seed + 29)

    sym_cal_blocks = np.array(
        [f"{s}|{int(ts) // (30 * 86400)}" for s, ts in zip(meta_all["symbol"].to_numpy(), meta_all["signal_close_ts"].to_numpy())],
        dtype=str,
    )
    unique_blks = list(np.unique(sym_cal_blocks))
    blk_to_rows = {b: np.flatnonzero(sym_cal_blocks == b) for b in unique_blks}
    deltas = np.full(n_perms, np.nan, dtype=np.float64)
    sym_corrs: list[float] = []
    sym_real_rate = meta_all.groupby("symbol", observed=True)["y_primary"].mean()
    fpr_two, fpr_pos, valid_n = 0, 0, 0

    for pi in range(n_perms):
        perm_blks = rng.permutation(unique_blks)
        y_src = np.concatenate([y_all[blk_to_rows[b]] for b in perm_blks])
        y_perm = np.empty_like(y_all)
        pos = 0
        for b in unique_blks:
            r = blk_to_rows[b]
            y_perm[r] = y_src[pos : pos + len(r)]
            pos += len(r)
        if pi < 25:
            sp = pd.Series(y_perm).groupby(meta_all["symbol"].to_numpy()).mean().reindex(sym_real_rate.index)
            c_v = float(np.corrcoef(sym_real_rate.to_numpy(dtype=np.float64), sp.to_numpy(dtype=np.float64))[0, 1])
            if math.isfinite(c_v):
                sym_corrs.append(c_v)
        pb_l, pc_l = [], []
        for f in folds_cache:
            tr_i, w_tr = f["tr_idx"], f["w_tr"]
            pb, _ = _fit_lr_prob(f[f"X_tr_{base_key}"], y_perm[tr_i], w_tr, f[f"X_te_{base_key}"], f[f"c_{base_key}"])
            pc, _ = _fit_lr_prob(f[f"X_tr_{cand_key}"], y_perm[tr_i], w_tr, f[f"X_te_{cand_key}"], f[f"c_{cand_key}"])
            pb_l.append(pb)
            pc_l.append(pc)
        sb, sc = np.concatenate(pb_l), np.concatenate(pc_l)
        yv = y_perm[val_idx_all]
        if len(np.unique(yv)) < 2:
            continue
        d_obs = weighted_roc_auc_exact(yv, sc, w_val) - weighted_roc_auc_exact(yv, sb, w_val)
        if not math.isfinite(d_obs):
            continue
        deltas[pi] = d_obs
        rs = (_vectorized_boot_weighted_auc(yv, sc, w_val, g_sym, m_sym) - _vectorized_boot_weighted_auc(yv, sb, w_val, g_sym, m_sym))
        rc = (_vectorized_boot_weighted_auc(yv, sc, w_val, g_cal, m_cal) - _vectorized_boot_weighted_auc(yv, sb, w_val, g_cal, m_cal))
        rs, rc = rs[np.isfinite(rs)], rc[np.isfinite(rc)]
        if len(rs) > 20 and len(rc) > 20:
            lo = min(float(np.quantile(rs, 0.025)), float(np.quantile(rc, 0.025)))
            hi = max(float(np.quantile(rs, 0.975)), float(np.quantile(rc, 0.975)))
            valid_n += 1
            if lo > 0.0 or hi < 0.0:
                fpr_two += 1
            if lo > 0.0:
                fpr_pos += 1

    dv = deltas[np.isfinite(deltas)]
    med_signed, mean_signed = float(np.median(dv)), float(np.mean(dv))
    sd_d = float(np.std(dv, ddof=1))
    fpr_two_rate = float(fpr_two / valid_n) if valid_n > 0 else math.nan
    fpr_pos_rate = float(fpr_pos / valid_n) if valid_n > 0 else math.nan
    pass_unbiased = (abs(med_signed) <= CONTROL_N3_V2_ABS_MEDIAN_MAX) and (abs(mean_signed) <= CONTROL_N3_V2_ABS_MEDIAN_MAX)
    pass_fpr = math.isfinite(fpr_two_rate) and (fpr_two_rate <= CONTROL_N3_V2_FPR_MAX)
    return {
        "comparison": f"{cand_key}_minus_{base_key}",
        "permutation_unit": "global_shuffle_of_(symbol, cal_30d)_blocks (decouples both temporal & cross-symbol base-rate order)",
        "mean_symbol_base_rate_corr_in_null": float(np.mean(sym_corrs)) if sym_corrs else math.nan,
        "n_perms_requested": int(n_perms),
        "n_perms_valid": int(valid_n),
        "median_signed_delta_auc": med_signed,
        "mean_signed_delta_auc": mean_signed,
        "sd_delta_auc": sd_d,
        "folded_median_abs_delta_auc_info": float(np.median(np.abs(dv))),
        "theoretical_half_normal_0p6745_sd_info": float(0.6745 * sd_d),
        "fpr_conservative_95ci_two_sided": fpr_two_rate,
        "fpr_conservative_95ci_positive_only": fpr_pos_rate,
        "pass_location_unbiased_le_0p003": bool(pass_unbiased),
        "pass_fpr_le_0p075": bool(pass_fpr),
        "status": "PASS" if (pass_unbiased and pass_fpr) else "FAIL",
    }


def run_control_p1_inmemory_sandbox_r2p(seed: int = SEED_R2P) -> dict[str, Any]:
    """Strictly in-memory positive-leak sandbox (zero disk persistence): z_leak = y + N(0, 2.5^2)."""
    rng = np.random.default_rng(int(seed))
    n_tot = 3000
    n_tr = 1500
    X = rng.normal(0.0, 1.0, size=(n_tot, 16))
    logits = 0.25 * X[:, 0] - 0.20 * X[:, 1] + 0.15 * X[:, 2]
    p_true = 1.0 / (1.0 + np.exp(-logits))
    y = (rng.uniform(0.0, 1.0, size=n_tot) < p_true).astype(np.int32)
    z_leak = (y.astype(np.float64) + rng.normal(0.0, 2.5, size=n_tot))[:, None]

    X_tr, X_te = X[:n_tr], X[n_tr:]
    y_tr, y_te = y[:n_tr], y[n_tr:]
    w_tr = np.ones(n_tr, dtype=np.float64)
    w_te = np.ones(len(y_te), dtype=np.float64)

    p_base, _ = _fit_lr_prob(X_tr, y_tr, w_tr, X_te, C=0.3)
    p_cand, _ = _fit_lr_prob(np.hstack([X_tr, z_leak[:n_tr]]), y_tr, w_tr, np.hstack([X_te, z_leak[n_tr:]]), C=0.3)

    syms = np.array([f"S{i % 10}" for i in range(len(y_te))], dtype=str)
    cal = np.array([f"M{i // 35}" for i in range(len(y_te))], dtype=str)
    sym_cl = np.array([f"{s}|{c}" for s, c in zip(syms, cal)], dtype=str)
    uids = np.array([f"u{i:05d}" for i in range(len(y_te))], dtype=str)
    res = paired_conservative_cluster_bootstrap(
        y=y_te, scores_cand=p_cand, scores_base=p_base, uid_hashes=uids, weights=w_te,
        sym30d_clusters=sym_cl, cal30d_clusters=cal, metric="auc", draws=500, seed=seed + 7,
    )
    ok = (res["delta"] >= 0.025) and (res["conservative_ci_low"] > 0.015)
    return {
        "control": "Control_P1_inmemory_sandbox_r2p",
        "persisted_to_disk": False,
        "auc_base": res["base_value"],
        "auc_cand": res["cand_value"],
        "delta_auc": res["delta"],
        "conservative_ci_low": res["conservative_ci_low"],
        "conservative_ci_high": res["conservative_ci_high"],
        "status": "PASS" if ok else "FAIL",
    }
