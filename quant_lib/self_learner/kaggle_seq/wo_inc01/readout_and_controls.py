"""Fair Readout Models (BlockRidgeLR, RegHistGBDT), Vectorized Weighted AUC/Top-30% Cluster Bootstrap,
Holm-Bonferroni Multiplicity Adjustment, and Calibration Controls (N1, N3, P1-sandbox) for WO-INC-01.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression, Ridge

from .protocol_inc01 import (
    BOOT_DRAWS_INC01,
    CONTROL_N3_BOOT_DRAWS,
    CONTROL_N3_PERMS,
    LR_C_GRID,
    SEED_INC01,
    TOP_QUOTA_FRAC,
)
from .wave_and_leak_guard import (
    build_inner_chronological_purged_splits,
    compute_wave_equal_weights,
)


def deterministic_seed_inc01(*parts: Any) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(h[:4], "little") & 0x7FFFFFFF


def uid_tiebreak_rank_order(scores: np.ndarray, uid_hashes: np.ndarray) -> np.ndarray:
    """Deterministic descending order by score, breaking exact ties by ascending sha256(event_uid)."""
    s = np.asarray(scores, dtype=np.float64)
    u = np.asarray(uid_hashes, dtype=str)
    # lexsort sorts by last key first -> primary key (-s), secondary key (u)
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
    """Exact weighted ROC AUC with mid-rank tie handling (matches sklearn roc_auc_score to <=1e-14)."""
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
    # Group exact score ties
    change = np.r_[True, s_ord[1:] != s_ord[:-1]]
    starts = np.flatnonzero(change)
    if len(starts) < len(s_ord):
        wp = np.add.reduceat(wp, starts)
        wn = np.add.reduceat(wn, starts)
    cum_wn_prev = np.cumsum(wn) - wn
    num = float(np.sum(wp * (cum_wn_prev + 0.5 * wn)))
    return num / (tot_p * tot_n)


def build_cluster_mult_matrix(cluster_ids: np.ndarray, *, draws: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Build (group_inv_idx [N], group_mult [draws, n_groups]) for shared paired cluster bootstrap."""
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
    """Compute exact weighted ROC AUC across all D bootstrap draws in vectorized chunks."""
    draws = g_mult.shape[0]
    y_f = np.asarray(y, dtype=np.float64)
    s = np.asarray(scores, dtype=np.float64)
    w = np.asarray(base_weights, dtype=np.float64)

    order = np.argsort(s, kind="mergesort")
    s_ord = s[order]
    y_ord = y_f[order]
    w_ord = w[order]
    g_ord = g_inv[order]
    change = np.r_[True, s_ord[1:] != s_ord[:-1]]
    starts = np.flatnonzero(change)
    has_ties = len(starts) < len(s_ord)

    out = np.full(draws, np.nan, dtype=np.float64)
    for lo in range(0, draws, chunk_size):
        hi = min(draws, lo + chunk_size)
        m_chunk = g_mult[lo:hi, g_ord].astype(np.float64)  # (C, N)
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
            wp_v = wp[valid]
            wn_v = wn[valid]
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
    """Compute observed and cluster-bootstrapped weighted mean of y_num in top floor(quota*N) selected events.

    In each bootstrap draw d, selects top floor(quota_frac * sum(m_i)) resampled events along the
    deterministic (-score, sha256(uid)) ranking (including fractional boundary handling if m_i > 1),
    preserving natural-wave weighting of selected events.
    """
    y_f = np.asarray(y_num, dtype=np.float64)
    w = np.asarray(base_weights, dtype=np.float64)
    vm = np.ones(len(y_f), dtype=bool) if valid_mask is None else np.asarray(valid_mask, dtype=bool)
    order = uid_tiebreak_rank_order(scores, uid_hashes)

    # Observed value (exact top K = floor(quota_frac * N))
    n = len(y_f)
    k_obs = int(math.floor(float(quota_frac) * n))
    sel_obs = np.zeros(n, dtype=bool)
    if k_obs > 0:
        sel_obs[order[:k_obs]] = True
    sel_v = sel_obs & vm & np.isfinite(y_f)
    obs_val = float(np.sum(w[sel_v] * y_f[sel_v]) / np.sum(w[sel_v])) if np.any(sel_v) and np.sum(w[sel_v]) > 0 else math.nan

    # Bootstrapped draws
    draws = g_mult.shape[0]
    y_ord = np.where(vm[order] & np.isfinite(y_f[order]), y_f[order], 0.0)
    vm_ord = (vm[order] & np.isfinite(y_f[order])).astype(np.float64)
    w_ord = w[order]
    g_ord = g_inv[order]

    out = np.full(draws, np.nan, dtype=np.float64)
    for lo in range(0, draws, chunk_size):
        hi = min(draws, lo + chunk_size)
        m_chunk = g_mult[lo:hi, g_ord].astype(np.float64)  # (C, N)
        tot_n_draw = m_chunk.sum(axis=1)  # (C,)
        k_draw = np.floor(float(quota_frac) * tot_n_draw)  # (C,)
        csum = np.cumsum(m_chunk, axis=1)
        prev_csum = csum - m_chunk
        # Number of copies of event i that fall within top k_draw
        take_copies = np.clip(k_draw[:, None] - prev_csum, 0.0, m_chunk)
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
    draws: int = BOOT_DRAWS_INC01,
    seed: int = SEED_INC01,
    quota_frac: float = TOP_QUOTA_FRAC,
    flip_sign_for_p: bool = False,
) -> dict[str, Any]:
    """Paired conservative cluster bootstrap: max-width of symbol_30d_BS and global_calendar_30d_BS."""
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
            return {"ci_low": math.nan, "ci_high": math.nan, "p_one_sided": math.nan, "valid_draws": 0, "rep_valid": v}
        lo, hi = [float(x) for x in np.quantile(v, [0.025, 0.975])]
        if flip_sign_for_p:
            # Test H1: obs_d < 0 (e.g. stall rate reduction)
            p_one = float((1 + np.sum(-(v - obs_d) >= (-obs_d))) / (len(v) + 1))
        else:
            p_one = float((1 + np.sum((v - obs_d) >= obs_d)) / (len(v) + 1))
        return {"ci_low": lo, "ci_high": hi, "p_one_sided": p_one, "valid_draws": int(len(v)), "rep_valid": v}

    s_sym = _summ(rep_sym)
    s_cal = _summ(rep_cal)
    cons_lo = float(min(s_sym["ci_low"], s_cal["ci_low"]))
    cons_hi = float(max(s_sym["ci_high"], s_cal["ci_high"]))
    cons_p = float(max(s_sym["p_one_sided"], s_cal["p_one_sided"]))

    return {
        "cand_value": float(obs_c),
        "base_value": float(obs_b),
        "delta": obs_d,
        "symbol_30d_BS": {k: v for k, v in s_sym.items() if k != "rep_valid"},
        "global_calendar_30d_BS": {k: v for k, v in s_cal.items() if k != "rep_valid"},
        "conservative_ci_low": cons_lo,
        "conservative_ci_high": cons_hi,
        "conservative_p_one_sided": cons_p,
        "_rep_sym": s_sym["rep_valid"],
        "_rep_cal": s_cal["rep_valid"],
    }


def apply_holm_across_cohorts(cohort_boot_map: dict[str, dict[str, Any]], alpha: float = 0.05) -> dict[str, dict[str, Any]]:
    """Apply step-down Holm-Bonferroni p-values & conservative adjusted CIs across the 3 primary cohorts."""
    keys = list(cohort_boot_map.keys())
    m = len(keys)
    # Sort ascending by conservative_p_one_sided (ties broken deterministically by key)
    order = sorted(keys, key=lambda k: (float(cohort_boot_map[k]["conservative_p_one_sided"]), k))
    p_holm_map: dict[str, float] = {}
    running_max = 0.0
    out: dict[str, dict[str, Any]] = {}
    for rank, k in enumerate(order):
        p_raw = float(cohort_boot_map[k]["conservative_p_one_sided"])
        adj = min(1.0, (m - rank) * p_raw)
        running_max = max(running_max, adj)
        p_holm_map[k] = running_max
        # Holm step-down adjusted alpha_r = alpha / (m - rank) -> two-sided quantile [alpha_r/2, 1-alpha_r/2]
        alpha_r = float(alpha) / float(m - rank)
        q_lo = alpha_r / 2.0
        q_hi = 1.0 - alpha_r / 2.0
        rs = cohort_boot_map[k]["_rep_sym"]
        rc = cohort_boot_map[k]["_rep_cal"]
        if len(rs) > 0 and len(rc) > 0:
            h_lo = float(min(np.quantile(rs, q_lo), np.quantile(rc, q_lo)))
            h_hi = float(max(np.quantile(rs, q_hi), np.quantile(rc, q_hi)))
        else:
            h_lo, h_hi = math.nan, math.nan
        out[k] = {
            "holm_rank": int(rank),
            "holm_family_m": int(m),
            "p_raw_conservative": p_raw,
            "p_holm_conservative": running_max,
            "holm_alpha_step": alpha_r,
            "holm_conservative_ci_low": h_lo,
            "holm_conservative_ci_high": h_hi,
        }
    return out


# =============================================================================
# Fair Block Transformer, Control-N1 Paraphrase Generator, & Readout Pipelines
# =============================================================================

def fit_transform_single_block(
    X_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    apply_pca: bool = True,
    clip_val: float = 8.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Train-only MedianImputer -> Clip[-8,8] -> StandardScaler -> optional PCA(0.99, full)."""
    Xtr = np.asarray(X_tr, dtype=np.float64)
    Xte = np.asarray(X_te, dtype=np.float64)
    Xtr = np.where(np.isfinite(Xtr), Xtr, np.nan)
    Xte = np.where(np.isfinite(Xte), Xte, np.nan)

    # Train-only column medians (all-NaN column -> 0.0)
    with np.errstate(all="ignore"):
        med = np.nanmedian(Xtr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)

    Xtr = np.where(np.isnan(Xtr), med[None, :], Xtr)
    Xte = np.where(np.isnan(Xte), med[None, :], Xte)

    Xtr = np.clip(Xtr, -clip_val, clip_val)
    Xte = np.clip(Xte, -clip_val, clip_val)

    mu = Xtr.mean(axis=0)
    sd = Xtr.std(axis=0)
    sd_safe = np.where(sd > 1e-12, sd, 1.0)
    Ztr = (Xtr - mu[None, :]) / sd_safe[None, :]
    Zte = (Xte - mu[None, :]) / sd_safe[None, :]
    Ztr = np.clip(Ztr, -clip_val, clip_val)
    Zte = np.clip(Zte, -clip_val, clip_val)

    in_dim = int(Ztr.shape[1])
    if apply_pca and in_dim > 1 and Ztr.shape[0] > 2:
        # Check non-zero total variance
        if float(np.var(Ztr)) > 1e-12:
            pca = PCA(n_components=0.99, svd_solver="full")
            Ztr_p = pca.fit_transform(Ztr)
            Zte_p = pca.transform(Zte)
            return Ztr_p, Zte_p, {"in_dim": in_dim, "out_dim": int(Ztr_p.shape[1]), "pca": True}
    return Ztr, Zte, {"in_dim": in_dim, "out_dim": in_dim, "pca": False}


def make_fixed_orthonormal_paraphrase_weights(d_in: int, d_out: int = 128, seed: int = SEED_INC01) -> tuple[np.ndarray, np.ndarray]:
    """Generate deterministic column-orthonormal W1 (d_in x d_out) and orthogonal W2 (d_out x d_out)."""
    rng = np.random.default_rng(int(seed))
    if d_in >= d_out:
        G1 = rng.standard_normal((d_in, d_out))
        Q1, _ = np.linalg.qr(G1, mode="reduced")
        W1 = Q1.astype(np.float64)
    else:
        G1 = rng.standard_normal((d_out, d_in))
        Q1, _ = np.linalg.qr(G1, mode="reduced")
        W1 = Q1.T.astype(np.float64)
    G2 = rng.standard_normal((d_out, d_out))
    Q2, _ = np.linalg.qr(G2, mode="reduced")
    W2 = Q2.astype(np.float64)
    return W1, W2


def build_control_n1_paraphrase(
    T_tr_raw: np.ndarray,
    T_te_raw: np.ndarray,
    W1: np.ndarray,
    W2: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Train-fitted standardization of full T -> P_paraphrase = tanh(tanh(T_std @ W1) @ W2) (128D)."""
    T_tr_std, T_te_std, _ = fit_transform_single_block(T_tr_raw, T_te_raw, apply_pca=False, clip_val=8.0)
    P_tr = np.tanh(np.tanh(T_tr_std @ W1) @ W2)
    P_te = np.tanh(np.tanh(T_te_std @ W1) @ W2)
    return P_tr, P_te


def fit_block_ridge_lr_fold(
    block_names: list[str],
    outer_blocks_tr: dict[str, np.ndarray],
    outer_blocks_te: dict[str, np.ndarray],
    inner_splits: list[tuple[np.ndarray, np.ndarray]],
    inner_block_cache: list[dict[str, tuple[np.ndarray, np.ndarray]]],
    y_tr: np.ndarray,
    w_tr_wave_ids: np.ndarray,
    c_grid: tuple[float, ...] = LR_C_GRID,
) -> tuple[np.ndarray, float, dict[str, Any], LogisticRegression]:
    """Fit BlockRidgeLR with chronological 3-fold purged inner CV choosing C by pooled wave-weighted AUC."""
    X_tr = np.concatenate([outer_blocks_tr[b] for b in block_names], axis=1)
    X_te = np.concatenate([outer_blocks_te[b] for b in block_names], axis=1)

    best_c = float(c_grid[0])
    best_cv_auc = -1.0
    cv_scores: dict[str, float] = {}

    if inner_splits:
        for c_val in c_grid:
            oof_y_list, oof_p_list, oof_w_list = [], [], []
            for s_i, (itr, iva) in enumerate(inner_splits):
                y_itr = y_tr[itr]
                if len(np.unique(y_itr)) < 2:
                    continue
                Xi_tr = np.concatenate([inner_block_cache[s_i][b][0] for b in block_names], axis=1)
                Xi_va = np.concatenate([inner_block_cache[s_i][b][1] for b in block_names], axis=1)
                clf_i = LogisticRegression(C=float(c_val), solver="lbfgs", max_iter=1000, random_state=42)
                clf_i.fit(Xi_tr, y_itr)
                oof_p_list.append(clf_i.predict_proba(Xi_va)[:, 1])
                oof_y_list.append(y_tr[iva])
                oof_w_list.append(w_tr_wave_ids[iva])
            if oof_y_list:
                y_all = np.concatenate(oof_y_list)
                p_all = np.concatenate(oof_p_list)
                w_all = compute_wave_equal_weights(np.concatenate(oof_w_list))
                auc_c = weighted_roc_auc_exact(y_all, p_all, w_all)
                cv_scores[str(c_val)] = auc_c
                # Ties broken toward smaller C (stronger regularization) because c_grid is ascending!
                if math.isfinite(auc_c) and auc_c > best_cv_auc + 1e-12:
                    best_cv_auc = auc_c
                    best_c = float(c_val)
    else:
        best_c = 0.1

    clf = LogisticRegression(C=best_c, solver="lbfgs", max_iter=1000, random_state=42)
    clf.fit(X_tr, y_tr)
    p_te = clf.predict_proba(X_te)[:, 1]
    return p_te.astype(np.float64), best_c, {"best_c": best_c, "best_inner_cv_auc": best_cv_auc, "cv_scores": cv_scores, "n_features_pca": int(X_tr.shape[1])}, clf


def fit_reg_hist_gbdt_fold(
    X_tr_raw: np.ndarray,
    X_te_raw: np.ndarray,
    y_tr: np.ndarray,
) -> np.ndarray:
    """Secondary readout: train-fitted StandardScaler + fixed regularized HistGradientBoostingClassifier."""
    Z_tr, Z_te, _ = fit_transform_single_block(X_tr_raw, X_te_raw, apply_pca=False, clip_val=8.0)
    clf = HistGradientBoostingClassifier(
        max_depth=3,
        max_iter=100,
        learning_rate=0.05,
        min_samples_leaf=50,
        l2_regularization=10.0,
        random_state=17,
    )
    clf.fit(Z_tr, y_tr)
    return clf.predict_proba(Z_te)[:, 1].astype(np.float64)


def compute_m_orth_residual_fold(
    T_tr_raw: np.ndarray,
    T_te_raw: np.ndarray,
    M_tr_raw: np.ndarray,
    M_te_raw: np.ndarray,
    ridge_alpha: float = 10.0,
) -> tuple[np.ndarray, float]:
    """Compute leak-free out-of-fold residual M_orth = M_te - RidgeProj_train(M | T) and R2_in_T."""
    T_tr_s, T_te_s, _ = fit_transform_single_block(T_tr_raw, T_te_raw, apply_pca=False, clip_val=8.0)
    M_tr_s, M_te_s, _ = fit_transform_single_block(M_tr_raw, M_te_raw, apply_pca=False, clip_val=8.0)
    reg = Ridge(alpha=float(ridge_alpha), random_state=42)
    reg.fit(T_tr_s, M_tr_s)
    M_hat = reg.predict(T_te_s)
    M_orth = M_te_s - M_hat
    ss_res = float(np.sum(M_orth ** 2))
    ss_tot = float(np.sum((M_te_s - M_te_s.mean(axis=0, keepdims=True)) ** 2))
    r2_explained_by_T = 1.0 - ss_res / max(ss_tot, 1e-12)
    return M_orth, float(r2_explained_by_T)


def run_control_n3_cal30d_permutation(
    fold_records: list[dict[str, Any]],
    *,
    meta_all: pd.DataFrame,
    y_all: np.ndarray,
    n_perms: int = CONTROL_N3_PERMS,
    boot_draws: int = CONTROL_N3_BOOT_DRAWS,
    seed: int = SEED_INC01,
) -> dict[str, Any]:
    """Control-N3: 200-permutation 30-day calendar-block label permutation null on precomputed fold PCA blocks.

    Within each year, permutes complete 30-day calendar blocks (preserving within-block temporal
    autocorrelation & class prevalence while destroying feature-label association), refits BlockRidgeLR
    for T and T+M on every outer fold, and checks median(|dAUC|) <= 0.003 & conservative 95% CI FPR <= 7.5%.
    """
    # Build year -> list of 30d calendar block index arrays (sorted chronologically)
    c_ts = meta_all["signal_close_ts"].to_numpy(dtype=np.int64)
    years = pd.to_datetime(c_ts, unit="s", utc=True).year.to_numpy(dtype=np.int32)
    cal30 = (c_ts // (30 * 86400)).astype(np.int64)

    year_block_indices: dict[int, tuple[np.ndarray, list[np.ndarray]]] = {}
    for yr in sorted(np.unique(years).tolist()):
        yr_idx = np.flatnonzero(years == yr)
        yr_ord = yr_idx[np.argsort(c_ts[yr_idx], kind="mergesort")]
        blks = []
        for b_id in np.unique(cal30[yr_ord]):
            blks.append(yr_ord[cal30[yr_ord] == b_id])
        year_block_indices[int(yr)] = (yr_ord, blks)

    # Concatenate OOF validation indices & shared cluster keys across outer folds
    val_idx_concat = np.concatenate([fr["val_idx"] for fr in fold_records])
    w_oof = compute_wave_equal_weights(meta_all.iloc[val_idx_concat]["natural_wave_id"].to_numpy())
    sym_blk_oof = (
        meta_all.iloc[val_idx_concat]["symbol"].astype(str).to_numpy()
        + "|"
        + (c_ts[val_idx_concat] // (30 * 86400)).astype(str)
    )
    cal_blk_oof = (c_ts[val_idx_concat] // (30 * 86400)).astype(str)
    g_sym, m_sym = build_cluster_mult_matrix(sym_blk_oof, draws=boot_draws, seed=seed + 50001)
    g_cal, m_cal = build_cluster_mult_matrix(cal_blk_oof, draws=boot_draws, seed=seed + 60001)

    rng = np.random.default_rng(int(seed) + 70001)
    deltas = np.empty(n_perms, dtype=np.float64)
    fp_two_sided = 0
    fp_pos_one_sided = 0

    for p_i in range(n_perms):
        y_perm = y_all.copy()
        for yr, (yr_ord, blks) in year_block_indices.items():
            if len(blks) <= 1:
                continue
            perm_order = rng.permutation(len(blks))
            y_shuf = np.concatenate([y_all[blks[k]] for k in perm_order])
            y_perm[yr_ord] = y_shuf

        p_T_list, p_TM_list = [], []
        valid_perm = True
        for fr in fold_records:
            tr_idx = fr["tr_idx"]
            y_tr_p = y_perm[tr_idx]
            if len(np.unique(y_tr_p)) < 2:
                valid_perm = False
                break
            c_t = float(fr["best_c_T"])
            c_tm = float(fr["best_c_TM"])
            clf_t = LogisticRegression(C=c_t, solver="lbfgs", max_iter=500, random_state=42)
            clf_t.fit(fr["X_tr_T"], y_tr_p)
            p_T_list.append(clf_t.predict_proba(fr["X_te_T"])[:, 1])

            clf_tm = LogisticRegression(C=c_tm, solver="lbfgs", max_iter=500, random_state=42)
            clf_tm.fit(fr["X_tr_TM_avg"], y_tr_p)
            p_TM_list.append(clf_tm.predict_proba(fr["X_te_TM_avg"])[:, 1])

        if not valid_perm:
            deltas[p_i] = 0.0
            continue

        y_val_p = y_perm[val_idx_concat]
        p_t = np.concatenate(p_T_list)
        p_tm = np.concatenate(p_TM_list)
        obs_d = float(weighted_roc_auc_exact(y_val_p, p_tm, w_oof) - weighted_roc_auc_exact(y_val_p, p_t, w_oof))
        deltas[p_i] = obs_d

        rep_sym = _vectorized_boot_weighted_auc(y_val_p, p_tm, w_oof, g_sym, m_sym) - _vectorized_boot_weighted_auc(y_val_p, p_t, w_oof, g_sym, m_sym)
        rep_cal = _vectorized_boot_weighted_auc(y_val_p, p_tm, w_oof, g_cal, m_cal) - _vectorized_boot_weighted_auc(y_val_p, p_t, w_oof, g_cal, m_cal)
        rs = rep_sym[np.isfinite(rep_sym)]
        rc = rep_cal[np.isfinite(rep_cal)]
        if len(rs) > 0 and len(rc) > 0:
            lo = float(min(np.quantile(rs, 0.025), np.quantile(rc, 0.025)))
            hi = float(max(np.quantile(rs, 0.975), np.quantile(rc, 0.975)))
            if lo > 0.0 or hi < 0.0:
                fp_two_sided += 1
            if lo > 0.0:
                fp_pos_one_sided += 1

    med_abs = float(np.median(np.abs(deltas)))
    fpr_two = float(fp_two_sided / n_perms)
    fpr_pos = float(fp_pos_one_sided / n_perms)
    return {
        "n_perms": int(n_perms),
        "boot_draws_per_perm": int(boot_draws),
        "median_abs_delta_auc": med_abs,
        "mean_delta_auc": float(np.mean(deltas)),
        "p95_abs_delta_auc": float(np.quantile(np.abs(deltas), 0.95)),
        "fpr_conservative_95ci_two_sided": fpr_two,
        "fpr_conservative_95ci_positive_only": fpr_pos,
        "pass_median_le_0003": bool(med_abs <= 0.003),
        "pass_fpr_le_0075": bool(fpr_two <= 0.075),
        "status": "PASS" if (med_abs <= 0.003 and fpr_two <= 0.075) else "FAIL",
    }


def run_control_p1_inmemory_sandbox(seed: int = SEED_INC01) -> dict[str, Any]:
    """Control-P1 (STRICTLY IN-MEMORY SANDBOX — NEVER writes to disk!).

    Constructs a synthetic multi-symbol, multi-year, wave-clustered cohort where T carries realistic
    moderate baseline signal, injects z_leak = y + N(0, 2.5^2) strictly in RAM, and verifies that
    BlockRidgeLR + conservative cluster bootstrap detects (T + z_leak) - T with dAUC >= +0.025 and
    conservative 95% CI lower bound > +0.015.
    """
    rng = np.random.default_rng(int(seed) + 99001)
    n_years = 8  # 2016..2023
    per_year = 600
    n = n_years * per_year
    syms = [f"SYM_{i:02d}" for i in range(10)]

    rows = []
    for yi in range(n_years):
        yr = 2016 + yi
        base_ts = int(pd.Timestamp(f"{yr}-01-01").value // 10**9)
        for k in range(per_year):
            ts = base_ts + int((k / per_year) * 350 * 86400)
            rows.append({
                "event_uid": f"p1_ev_{yr}_{k:04d}",
                "symbol": syms[k % 10],
                "timeframe": "60m",
                "bar_idx": 300 + k * 2,
                "signal_close_ts": ts,
                "win_start_ts": ts - 127 * 3600,
                "outcome_end_ts": ts + 32 * 3600,
                "natural_wave_id": f"p1_w_{syms[k % 10]}_{yr}_{k // 2}",
            })
    df = pd.DataFrame(rows)

    # Generate realistic T features (40D) with modest true signal + noise
    X_T = rng.standard_normal((n, 40))
    w_true = rng.standard_normal(40)
    w_true /= np.linalg.norm(w_true)
    logits = 0.35 * (X_T @ w_true)
    probs = 1.0 / (1.0 + np.exp(-logits))
    y = (rng.random(n) < probs).astype(np.int32)

    # Inject z_leak = y + N(0, 2.5^2) strictly in memory!
    z_leak = (y.astype(np.float64) + rng.normal(0.0, 2.5, size=n))[:, None]

    # 4-fold expanding OOF (2020..2023)
    p_T_oof, p_TL_oof, val_idx_all = [], [], []
    for yr in (2020, 2021, 2022, 2023):
        val_start = int(pd.Timestamp(f"{yr}-01-01").value // 10**9)
        val_end = int(pd.Timestamp(f"{yr+1}-01-01").value // 10**9)
        tr_m = (df["signal_close_ts"] < val_start) & (df["outcome_end_ts"] < val_start)
        va_m = (df["signal_close_ts"] >= val_start) & (df["signal_close_ts"] < val_end) & (df["outcome_end_ts"] < val_end)
        tr_idx = np.flatnonzero(tr_m.to_numpy())
        va_idx = np.flatnonzero(va_m.to_numpy())

        Zt_tr, Zt_te, _ = fit_transform_single_block(X_T[tr_idx], X_T[va_idx], apply_pca=True)
        Zl_tr, Zl_te, _ = fit_transform_single_block(z_leak[tr_idx], z_leak[va_idx], apply_pca=False)

        in_splits = build_inner_chronological_purged_splits(df.iloc[tr_idx].reset_index(drop=True))
        in_cache = []
        for itr, iva in in_splits:
            bt = fit_transform_single_block(X_T[tr_idx[itr]], X_T[tr_idx[iva]], apply_pca=True)[:2]
            bl = fit_transform_single_block(z_leak[tr_idx[itr]], z_leak[tr_idx[iva]], apply_pca=False)[:2]
            in_cache.append({"T": bt, "Z": bl})

        p_t, _, _, _ = fit_block_ridge_lr_fold(
            ["T"], {"T": Zt_tr}, {"T": Zt_te}, in_splits, in_cache,
            y[tr_idx], df.iloc[tr_idx]["natural_wave_id"].to_numpy(),
        )
        p_tl, _, _, _ = fit_block_ridge_lr_fold(
            ["T", "Z"], {"T": Zt_tr, "Z": Zl_tr}, {"T": Zt_te, "Z": Zl_te}, in_splits, in_cache,
            y[tr_idx], df.iloc[tr_idx]["natural_wave_id"].to_numpy(),
        )
        p_T_oof.append(p_t)
        p_TL_oof.append(p_tl)
        val_idx_all.append(va_idx)

    vi = np.concatenate(val_idx_all)
    p_t_all = np.concatenate(p_T_oof)
    p_tl_all = np.concatenate(p_TL_oof)
    y_val = y[vi]
    w_val = compute_wave_equal_weights(df.iloc[vi]["natural_wave_id"].to_numpy())
    uid_h = np.array([hashlib.sha256(u.encode()).hexdigest()[:16] for u in df.iloc[vi]["event_uid"].tolist()])
    c_ts_v = df.iloc[vi]["signal_close_ts"].to_numpy(dtype=np.int64)
    sym_blk = df.iloc[vi]["symbol"].astype(str).to_numpy() + "|" + (c_ts_v // (30 * 86400)).astype(str)
    cal_blk = (c_ts_v // (30 * 86400)).astype(str)

    boot = paired_conservative_cluster_bootstrap(
        y=y_val, scores_cand=p_tl_all, scores_base=p_t_all, uid_hashes=uid_h,
        weights=w_val, sym30d_clusters=sym_blk, cal30d_clusters=cal_blk,
        metric="auc", draws=1000, seed=seed + 99002,
    )
    passed = bool(boot["delta"] >= 0.025 and boot["conservative_ci_low"] > 0.015)
    return {
        "control": "Control_P1_inmemory_sandbox",
        "persisted_to_disk": False,
        "auc_T": boot["base_value"],
        "auc_T_plus_zleak": boot["cand_value"],
        "delta_auc": boot["delta"],
        "conservative_ci_low": boot["conservative_ci_low"],
        "conservative_ci_high": boot["conservative_ci_high"],
        "status": "PASS" if passed else "FAIL",
    }
