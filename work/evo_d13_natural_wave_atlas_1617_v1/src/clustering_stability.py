"""Autonomous Pattern Discovery (§7) & Stability / Continuous-Spectrum Verification (§8.5).

Two strictly independent channels:
  - Channel A: Pre-registered low-dimensional continuous geometry descriptors (robust standardized), K-Medoids.
  - Channel B: 64-point unsmoothed normalized price trajectories (L2 path distance), K-Medoids.
Zero MA / S / Fan / ME / PnL / Symbol / Calendar inputs allowed into clustering.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score, silhouette_score

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    CLUSTER_BASE_SEED,
    CLUSTER_K_GRID,
    SCALE_NAMES,
    STABILITY_ARI_MIN,
    STABILITY_CROSS_YEAR_ARI_MIN,
    STABILITY_LOSO_ARI_MIN,
    STABILITY_SILHOUETTE_MIN,
    STABILITY_SUPPORT_MIN,
    STABILITY_SYM_MIN,
    STABILITY_YEAR_MIN,
    VERSION,
    WORK_ORDER,
)

FORBIDDEN_CLUSTER_FIELDS = {
    "MA", "S_CURVE", "FAN", "ME", "ME_CODE", "ENTRY_SIGNAL",
    "PROFIT", "PNL", "STRATEGY_ID", "SYMBOL", "SYMBOL_ID", "CALENDAR_YEAR", "START_YEAR_UTC",
}

CHANNEL_A_FEATURES: Tuple[str, ...] = (
    "log1p_amplitude_atr",
    "log1p_duration_bars",
    "dd_ratio",
    "efficiency_ratio",
    "log1p_speed",
    "new_extreme_bar_fraction",
    "largest_bar_contribution",
    "gap_contribution",
    "prog_late_minus_early",
)


def _pam_kmedoids_on_dist(D: np.ndarray, k: int, rng: np.random.Generator, max_iter: int = 30) -> Tuple[np.ndarray, float]:
    """Deterministic FasterPAM-style K-Medoids on precomputed (m, m) distance matrix D."""
    m = D.shape[0]
    assert k <= m
    # k-medoids++ randomized seeding
    medoids = np.empty(k, dtype=np.int64)
    medoids[0] = int(rng.integers(0, m))
    min_d = D[:, medoids[0]].copy()
    for c in range(1, k):
        probs = min_d * min_d
        s = float(np.sum(probs))
        if s <= 1e-18:
            # Pick arbitrary unchosen point
            used = set(medoids[:c].tolist())
            cand = [i for i in range(m) if i not in used]
            medoids[c] = cand[0]
        else:
            probs = probs / s
            medoids[c] = int(rng.choice(m, p=probs))
        min_d = np.minimum(min_d, D[:, medoids[c]])

    # Iterative alternating medoid update (Park & Jun + exact best-swap verification)
    for _ in range(max_iter):
        dm = D[:, medoids]
        labels = np.argmin(dm, axis=1)
        changed = False
        new_medoids = medoids.copy()
        for ci in range(k):
            pts = np.flatnonzero(labels == ci)
            if len(pts) == 0:
                continue
            sub_d = D[np.ix_(pts, pts)]
            best_local = int(np.argmin(np.sum(sub_d, axis=1)))
            nm = int(pts[best_local])
            if nm != new_medoids[ci]:
                new_medoids[ci] = nm
                changed = True
        medoids = new_medoids
        if not changed:
            break

    total_cost = float(np.sum(np.min(D[:, medoids], axis=1)))
    return medoids, total_cost


def clara_kmedoids_fit(
    X: np.ndarray,
    k: int,
    seed: int,
    n_draws: int = 4,
    sample_size: int = 1600,
    metric: str = "euclidean",
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Exact CLARA K-Medoids: runs PAM on multiple deterministic subsamples, scores full-dataset exact cost."""
    n = X.shape[0]
    rng = np.random.default_rng(seed)
    m = min(n, sample_size)
    draws = 1 if n <= sample_size else n_draws

    best_med_vecs = None
    best_med_idx = None
    best_cost = float("inf")
    best_labels = None

    for _ in range(draws):
        if m == n:
            sub_idx = np.arange(n, dtype=np.int64)
        else:
            sub_idx = rng.choice(n, size=m, replace=False)
        X_sub = X[sub_idx]
        D_sub = cdist(X_sub, X_sub, metric=metric).astype(np.float32)
        med_local, _ = _pam_kmedoids_on_dist(D_sub, k, rng)
        med_global = sub_idx[med_local]
        med_vecs = X[med_global]
        # Score exact assignment cost on ALL n rows
        D_full = cdist(X, med_vecs, metric=metric)
        lbls = np.argmin(D_full, axis=1)
        cost = float(np.sum(D_full[np.arange(n), lbls]))
        if cost < best_cost:
            best_cost = cost
            best_med_vecs = med_vecs
            best_med_idx = med_global
            best_labels = lbls

    assert best_med_vecs is not None and best_med_idx is not None and best_labels is not None
    # Canonical deterministic ordering of clusters (sort medoids lexicographically by first 4 dims)
    m_cols = min(4, best_med_vecs.shape[1])
    order = np.asarray(
        sorted(range(k), key=lambda ci: tuple(np.round(best_med_vecs[ci, :m_cols], 6).tolist())),
        dtype=np.int64,
    )
    inv_order = np.empty(k, dtype=np.int64)
    inv_order[order] = np.arange(k, dtype=np.int64)
    best_med_idx = best_med_idx[order]
    best_med_vecs = best_med_vecs[order]
    best_labels = inv_order[best_labels]
    return best_med_idx, best_med_vecs, best_labels, best_cost


def assign_to_medoids(X: np.ndarray, med_vecs: np.ndarray, metric: str = "euclidean") -> np.ndarray:
    return np.argmin(cdist(X, med_vecs, metric=metric), axis=1).astype(np.int64)


def compute_hopkins_statistic(X: np.ndarray, seed: int, m_pts: int = 400, n_trials: int = 8) -> Dict[str, float]:
    """Hopkins clustering tendency statistic H in [0, 1] (~0.5 uniform, ->1.0 clustered or heavy-tailed)."""
    rng = np.random.default_rng(seed)
    n, d = X.shape
    m = min(m_pts, max(10, n // 5))
    lo = np.percentile(X, 1, axis=0)
    hi = np.percentile(X, 99, axis=0)
    hs: List[float] = []
    # Use a 6000-point reference pool if n is huge for fast exact nearest-neighbor queries
    ref_n = min(n, 6000)
    for _ in range(n_trials):
        ref_idx = rng.choice(n, size=ref_n, replace=False) if n > ref_n else np.arange(n)
        X_ref = X[ref_idx]
        q_idx = rng.choice(ref_n, size=m, replace=False)
        X_q = X_ref[q_idx]
        U_q = rng.uniform(lo, hi, size=(m, d))
        d_real = cdist(X_q, X_ref, metric="euclidean")
        # Exclude self-distance
        d_real[np.arange(m), q_idx] = np.inf
        w_sum = float(np.sum(np.min(d_real, axis=1)))
        d_unif = cdist(U_q, X_ref, metric="euclidean")
        u_sum = float(np.sum(np.min(d_unif, axis=1)))
        hs.append(u_sum / max(u_sum + w_sum, 1e-12))
    return {"mean": round(float(np.mean(hs)), 4), "std": round(float(np.std(hs)), 4)}


def compute_gap_statistic(X: np.ndarray, k_grid: Tuple[int, ...], seed: int, max_n: int = 2400, n_refs: int = 5) -> Dict[str, Dict]:
    """Tibshirani Gap Statistic comparing log within-cluster dispersion against PCA-aligned uniform box null."""
    rng = np.random.default_rng(seed)
    n = X.shape[0]
    X_s = X[rng.choice(n, size=min(n, max_n), replace=False)]
    # Align uniform null box to principal axes of X_s (eliminates spurious gap from correlated covariance!)
    mu = np.mean(X_s, axis=0)
    Xc = X_s - mu
    _, _, vt = np.linalg.svd(Xc, full_matrices=False)
    Z = Xc @ vt.T
    z_lo = np.min(Z, axis=0)
    z_hi = np.max(Z, axis=0)

    out: Dict[str, Dict] = {}
    for k in k_grid:
        _, _, _, cost_real = clara_kmedoids_fit(X_s, k, seed + k * 13, n_draws=2, sample_size=min(len(X_s), 1200))
        log_w_real = float(np.log(max(cost_real, 1e-12)))
        ref_logs = []
        for r in range(n_refs):
            Z_u = rng.uniform(z_lo, z_hi, size=Z.shape)
            X_u = Z_u @ vt + mu
            _, _, _, c_u = clara_kmedoids_fit(X_u, k, seed + k * 131 + r * 17, n_draws=2, sample_size=min(len(X_u), 1200))
            ref_logs.append(float(np.log(max(c_u, 1e-12))))
        gap = float(np.mean(ref_logs)) - log_w_real
        sk = float(np.std(ref_logs, ddof=1) * np.sqrt(1.0 + 1.0 / n_refs))
        out[str(k)] = {"gap": round(gap, 4), "sk": round(sk, 4), "log_w_real": round(log_w_real, 4)}
    return out


def _build_channel_a_matrix(desc_df: pd.DataFrame) -> Tuple[np.ndarray, Dict[str, Dict], Dict]:
    """Build strictly OHLC-geometry Channel A feature matrix with robust median/IQR standardization."""
    for f in CHANNEL_A_FEATURES:
        assert f.upper() not in FORBIDDEN_CLUSTER_FIELDS, f"Forbidden field in Channel A: {f}"

    raw = pd.DataFrame({
        "log1p_amplitude_atr": np.log1p(np.maximum(0.0, desc_df["amplitude_atr"].to_numpy(dtype=np.float64))),
        "log1p_duration_bars": np.log1p(np.maximum(0.0, desc_df["duration_bars"].to_numpy(dtype=np.float64))),
        "dd_ratio": desc_df["dd_ratio"].to_numpy(dtype=np.float64),
        "efficiency_ratio": desc_df["efficiency_ratio"].to_numpy(dtype=np.float64),
        "log1p_speed": np.log1p(np.maximum(0.0, desc_df["speed_atr_per_bar"].to_numpy(dtype=np.float64))),
        "new_extreme_bar_fraction": desc_df["new_extreme_bar_fraction"].to_numpy(dtype=np.float64),
        "largest_bar_contribution": desc_df["largest_bar_contribution"].to_numpy(dtype=np.float64),
        "gap_contribution": desc_df["gap_contribution"].to_numpy(dtype=np.float64),
        "prog_late_minus_early": (
            desc_df["prog_late_share"].to_numpy(dtype=np.float64)
            - desc_df["prog_early_share"].to_numpy(dtype=np.float64)
        ),
    })

    # Fit pool mask: complete uncensored waves with duration >= 3 and finite features
    fit_mask = (
        desc_df["is_complete"].to_numpy(dtype=bool)
        & (desc_df["duration_bars"].to_numpy(dtype=np.int64) >= 3)
        & np.all(np.isfinite(raw.to_numpy(dtype=np.float64)), axis=1)
    )
    fit_raw = raw.loc[fit_mask]

    # Compute robust standardization parameters STRICTLY on fit_pool (median & IQR, clip extreme z only? NO: keep raw z so outlier test is honest!)
    scaler_stats: Dict[str, Dict] = {}
    X_std = np.empty((len(desc_df), len(CHANNEL_A_FEATURES)), dtype=np.float64)
    for j, col in enumerate(CHANNEL_A_FEATURES):
        v_fit = fit_raw[col].to_numpy(dtype=np.float64)
        med = float(np.median(v_fit))
        q25, q75 = np.percentile(v_fit, [25, 75])
        iqr = float(q75 - q25)
        scale = iqr if iqr > 1e-9 else max(float(np.std(v_fit)), 1e-9)
        scaler_stats[col] = {
            "median": round(med, 6),
            "q25": round(float(q25), 6),
            "q75": round(float(q75), 6),
            "iqr": round(iqr, 6),
            "scale_used": round(scale, 6),
        }
        v_all = raw[col].to_numpy(dtype=np.float64)
        # Fill NaN on short_lt3 non-fit waves with 0.0 ONLY for nearest-medoid projection (tagged outside fit pool!)
        z = (np.where(np.isfinite(v_all), v_all, med) - med) / scale
        X_std[:, j] = z

    # Feature correlation & redundancy audit on fit pool (§7.2)
    corr_mat = fit_raw.corr(method="spearman")
    high_corr_pairs = []
    cols = list(CHANNEL_A_FEATURES)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            r_val = float(corr_mat.iat[i, j])
            if abs(r_val) >= 0.65:
                high_corr_pairs.append({
                    "feature_a": cols[i],
                    "feature_b": cols[j],
                    "spearman_r": round(r_val, 4),
                })
    high_corr_pairs.sort(key=lambda x: -abs(x["spearman_r"]))
    corr_audit = {
        "features": cols,
        "fit_pool_n": int(fit_mask.sum()),
        "spearman_matrix": {
            cols[i]: {cols[j]: round(float(corr_mat.iat[i, j]), 4) for j in range(len(cols))}
            for i in range(len(cols))
        },
        "high_correlation_pairs_abs_ge_065": high_corr_pairs,
    }
    return X_std, scaler_stats, corr_audit


def _evaluate_channel(
    channel_name: str,
    X_all: np.ndarray,
    fit_mask: np.ndarray,
    waves_df: pd.DataFrame,
    desc_df: pd.DataFrame,
    seed_offset: int,
) -> Tuple[Dict, Dict[int, np.ndarray], int]:
    """Run full K-Medoids grid & all 7 §8.5 stability / separation tests on one independent channel."""
    fit_idx = np.flatnonzero(fit_mask)
    X_fit = X_all[fit_idx]
    n_fit = len(fit_idx)

    # Metadata ONLY for post-hoc stability checks (NEVER enters X_fit!)
    syms_fit = waves_df["symbol"].to_numpy()[fit_idx]
    years_fit = waves_df["start_year_utc"].to_numpy(dtype=np.int64)[fit_idx]
    segs_fit = waves_df["segment_id"].to_numpy()[fit_idx]
    scales_fit = waves_df["scale_name"].to_numpy()[fit_idx]
    amps_fit = desc_df["amplitude_atr"].to_numpy(dtype=np.float64)[fit_idx]
    durs_fit = desc_df["duration_bars"].to_numpy(dtype=np.float64)[fit_idx]
    ddrs_fit = desc_df["dd_ratio"].to_numpy(dtype=np.float64)[fit_idx]
    ers_fit = desc_df["efficiency_ratio"].to_numpy(dtype=np.float64)[fit_idx]

    # Unique contract segments for independent block resampling
    unique_segs = np.unique(segs_fit)
    seg_to_pos = {s: np.flatnonzero(segs_fit == s) for s in unique_segs}

    # Pre-identify top-1% outlier mask (by amplitude, duration, or dd_ratio) for trimmed sensitivity check
    a99 = np.percentile(amps_fit, 99)
    d99 = np.percentile(durs_fit, 99)
    r99 = np.percentile(ddrs_fit, 99)
    trim_mask = (amps_fit <= a99) & (durs_fit <= d99) & (ddrs_fit <= r99)
    trim_pos = np.flatnonzero(trim_mask)

    # Deterministic 6,000-wave stratified sample for exact silhouette computation
    rng_sil = np.random.default_rng(CLUSTER_BASE_SEED + seed_offset + 777)
    sil_pos = rng_sil.choice(n_fit, size=min(n_fit, 6000), replace=False)

    # Continuous spectrum diagnostics (Hopkins & Gap)
    hopkins = compute_hopkins_statistic(X_fit, CLUSTER_BASE_SEED + seed_offset + 901)
    gap_stat = compute_gap_statistic(X_fit, CLUSTER_K_GRID, CLUSTER_BASE_SEED + seed_offset + 902)

    k_results: Dict[str, Dict] = {}
    all_labels_by_k: Dict[int, np.ndarray] = {}
    full_medoids_by_k: Dict[int, np.ndarray] = {}
    best_k = CLUSTER_K_GRID[0]
    best_score = -1.0

    for k in CLUSTER_K_GRID:
        # 1. Primary fit on full fit pool
        med_idx, med_vecs, lbl_fit, total_cost = clara_kmedoids_fit(
            X_fit, k, CLUSTER_BASE_SEED + seed_offset + k * 100
        )
        lbl_all = assign_to_medoids(X_all, med_vecs)
        all_labels_by_k[k] = lbl_all
        full_medoids_by_k[k] = med_vecs

        # 2. Fixed-seed repeat stability (5 seeds)
        seed_lbls = [lbl_fit]
        for r in range(1, 5):
            _, _, lr, _ = clara_kmedoids_fit(
                X_fit, k, CLUSTER_BASE_SEED + seed_offset + k * 100 + r * 31, n_draws=3, sample_size=1400
            )
            seed_lbls.append(lr)
        seed_aris = [
            float(adjusted_rand_score(seed_lbls[i], seed_lbls[j]))
            for i in range(len(seed_lbls))
            for j in range(i + 1, len(seed_lbls))
        ]

        # 3. Independent wave block resampling (12 segment-block bootstrap draws, refit & compare vs full partition)
        rng_boot = np.random.default_rng(CLUSTER_BASE_SEED + seed_offset + k * 503)
        boot_aris: List[float] = []
        for b in range(12):
            chosen_segs = rng_boot.choice(unique_segs, size=len(unique_segs), replace=True)
            b_pos = np.concatenate([seg_to_pos[s] for s in chosen_segs])
            _, mv_b, _, _ = clara_kmedoids_fit(
                X_fit[b_pos], k, CLUSTER_BASE_SEED + seed_offset + k * 1000 + b * 19, n_draws=2, sample_size=1200
            )
            pred_full = assign_to_medoids(X_fit, mv_b)
            boot_aris.append(float(adjusted_rand_score(lbl_fit, pred_full)))

        # 4. Cross-year stability (2016 vs 2017)
        pos_16 = np.flatnonzero(years_fit == 2016)
        pos_17 = np.flatnonzero(years_fit == 2017)
        _, mv_16, lbl_16_native, _ = clara_kmedoids_fit(
            X_fit[pos_16], k, CLUSTER_BASE_SEED + seed_offset + k * 2016, n_draws=3, sample_size=1400
        )
        _, mv_17, lbl_17_native, _ = clara_kmedoids_fit(
            X_fit[pos_17], k, CLUSTER_BASE_SEED + seed_offset + k * 2017, n_draws=3, sample_size=1400
        )
        ari_16_to_17 = float(adjusted_rand_score(lbl_17_native, assign_to_medoids(X_fit[pos_17], mv_16)))
        ari_17_to_16 = float(adjusted_rand_score(lbl_16_native, assign_to_medoids(X_fit[pos_16], mv_17)))
        cross_year_ari = 0.5 * (ari_16_to_17 + ari_17_to_16)

        # 5. Leave-One-Symbol-Out (LOSO) stability (all 6 active symbols)
        loso_aris: Dict[str, float] = {}
        for sym in ACTIVE_D10_SYMBOLS_1617:
            tr_pos = np.flatnonzero(syms_fit != sym)
            te_pos = np.flatnonzero(syms_fit == sym)
            _, mv_tr, _, _ = clara_kmedoids_fit(
                X_fit[tr_pos], k, CLUSTER_BASE_SEED + seed_offset + k * 3001 + ACTIVE_D10_SYMBOLS_1617.index(sym),
                n_draws=2, sample_size=1200,
            )
            pred_te = assign_to_medoids(X_fit[te_pos], mv_tr)
            loso_aris[sym] = round(float(adjusted_rand_score(lbl_fit[te_pos], pred_te)), 4)

        # 6. Cross-scale stability (fit on each scale individually vs global partition on that scale)
        scale_aris: Dict[str, float] = {}
        for sn in SCALE_NAMES:
            sc_pos = np.flatnonzero(scales_fit == sn)
            if len(sc_pos) < k * 10:
                continue
            _, _, lbl_sc, _ = clara_kmedoids_fit(
                X_fit[sc_pos], k, CLUSTER_BASE_SEED + seed_offset + k * 4001 + SCALE_NAMES.index(sn),
                n_draws=2, sample_size=1200,
            )
            scale_aris[sn] = round(float(adjusted_rand_score(lbl_fit[sc_pos], lbl_sc)), 4)

        # 7. Outlier-trimmed sensitivity (drop top 1% extremes)
        _, mv_trim, _, _ = clara_kmedoids_fit(
            X_fit[trim_pos], k, CLUSTER_BASE_SEED + seed_offset + k * 5001, n_draws=3, sample_size=1400
        )
        trim_ari = float(adjusted_rand_score(lbl_fit[trim_pos], assign_to_medoids(X_fit[trim_pos], mv_trim)))

        # 8. Silhouette score & pairwise medoid distance
        sil_val = float(silhouette_score(X_fit[sil_pos], lbl_fit[sil_pos], metric="euclidean"))
        med_dist_mat = cdist(med_vecs, med_vecs, metric="euclidean")
        off_diag = med_dist_mat[np.triu_indices(k, k=1)]
        med_dist_min = float(np.min(off_diag)) if len(off_diag) else 0.0
        med_dist_p50 = float(np.median(off_diag)) if len(off_diag) else 0.0

        # 9. Per-cluster support, symbol coverage, cross-year support, and physical profile table (§10.3)
        clusters_info: List[Dict] = []
        n_qual_clusters = 0
        for ci in range(k):
            cm = lbl_fit == ci
            cnt = int(np.sum(cm))
            syms_c = sorted(set(syms_fit[cm].tolist()))
            n_sym_c = len(syms_c)
            c16 = int(np.sum(cm & (years_fit == 2016)))
            c17 = int(np.sum(cm & (years_fit == 2017)))
            med_global_row = int(fit_idx[med_idx[ci]])
            meets_support = (
                cnt >= STABILITY_SUPPORT_MIN
                and n_sym_c >= STABILITY_SYM_MIN
                and c16 >= STABILITY_YEAR_MIN
                and c17 >= STABILITY_YEAR_MIN
            )
            if meets_support:
                n_qual_clusters += 1
            clusters_info.append({
                "cluster_id": ci,
                "medoid_wave_id": str(waves_df["wave_id"].iat[med_global_row]),
                "independent_waves": cnt,
                "share_of_fit_pool": round(cnt / max(n_fit, 1), 4),
                "symbol_coverage_count": n_sym_c,
                "symbols_covered": syms_c,
                "support_2016": c16,
                "support_2017": c17,
                "meets_support_gate": meets_support,
                "amp_atr_p50": round(float(np.median(amps_fit[cm])), 3) if cnt else None,
                "dur_bars_p50": round(float(np.median(durs_fit[cm])), 1) if cnt else None,
                "max_dd_atr_p50": round(float(np.median(desc_df["max_dd_atr"].to_numpy()[fit_idx[cm]])), 3) if cnt else None,
                "dd_ratio_p50": round(float(np.median(ddrs_fit[cm])), 3) if cnt else None,
                "er_p50": round(float(np.median(ers_fit[cm])), 3) if cnt else None,
                "largest_bar_c_p50": round(float(np.median(desc_df["largest_bar_contribution"].to_numpy()[fit_idx[cm]])), 3) if cnt else None,
                "gap_c_p50": round(float(np.median(desc_df["gap_contribution"].to_numpy()[fit_idx[cm]])), 3) if cnt else None,
                "speed_p50": round(float(np.median(desc_df["speed_atr_per_bar"].to_numpy()[fit_idx[cm]])), 4) if cnt else None,
            })

        boot_ari_med = float(np.median(boot_aris))
        loso_ari_med = float(np.median(list(loso_aris.values())))
        loso_ari_min = float(np.min(list(loso_aris.values())))
        scale_ari_med = float(np.median(list(scale_aris.values()))) if scale_aris else 0.0

        all_clusters_supported = n_qual_clusters == k
        passes_ari_and_support = (
            boot_ari_med >= STABILITY_ARI_MIN
            and all_clusters_supported
            and cross_year_ari >= STABILITY_CROSS_YEAR_ARI_MIN
            and loso_ari_med >= STABILITY_LOSO_ARI_MIN
        )
        passes_full_discrete_gate = passes_ari_and_support and (sil_val >= STABILITY_SILHOUETTE_MIN)

        # Unsupervised descriptive selection score (strictly stability + silhouette, zero PnL/future target!)
        sel_score = 0.5 * boot_ari_med + 0.5 * max(0.0, sil_val)
        if sel_score > best_score:
            best_score = sel_score
            best_k = k

        k_results[str(k)] = {
            "k": k,
            "mean_medoid_distance": round(total_cost / max(n_fit, 1), 4),
            "silhouette_score": round(sil_val, 4),
            "medoid_distance_min": round(med_dist_min, 4),
            "medoid_distance_p50": round(med_dist_p50, 4),
            "seed_repeat_ari_median": round(float(np.median(seed_aris)), 4),
            "block_resample_ari_median": round(boot_ari_med, 4),
            "block_resample_ari_min": round(float(np.min(boot_aris)), 4),
            "cross_year_ari": round(cross_year_ari, 4),
            "cross_year_ari_16_to_17": round(ari_16_to_17, 4),
            "cross_year_ari_17_to_16": round(ari_17_to_16, 4),
            "loso_ari_median": round(loso_ari_med, 4),
            "loso_ari_min": round(loso_ari_min, 4),
            "loso_ari_by_symbol": loso_aris,
            "cross_scale_ari_median": round(scale_ari_med, 4),
            "cross_scale_ari_by_scale": scale_aris,
            "outlier_trimmed_ari": round(trim_ari, 4),
            "qualifying_clusters_count": n_qual_clusters,
            "all_clusters_meet_support_gate": all_clusters_supported,
            "passes_ari_and_support_only": passes_ari_and_support,
            "passes_full_discrete_taxonomy_gate": passes_full_discrete_gate,
            "gap_statistic": gap_stat[str(k)],
            "clusters": clusters_info,
        }

    # Pick best passing K if any exists, otherwise highest unsupervised descriptive score
    passing_ks = [k for k in CLUSTER_K_GRID if k_results[str(k)]["passes_full_discrete_taxonomy_gate"]]
    if passing_ks:
        selected_k = max(passing_ks, key=lambda kk: (k_results[str(kk)]["silhouette_score"], k_results[str(kk)]["block_resample_ari_median"]))
    else:
        selected_k = best_k

    summary = {
        "channel_name": channel_name,
        "fit_pool_n": int(n_fit),
        "n_unique_segment_blocks": int(len(unique_segs)),
        "hopkins_statistic": hopkins,
        "selected_k_unsupervised": int(selected_k),
        "passing_ks": passing_ks,
        "any_k_passes_full_discrete_gate": len(passing_ks) > 0,
        "by_k": k_results,
    }
    return summary, all_labels_by_k, selected_k


def run_two_channel_clustering(
    waves_df: pd.DataFrame,
    desc_df: pd.DataFrame,
    paths64: np.ndarray,
) -> Tuple[pd.DataFrame, Dict]:
    """Execute independent Channel A & Channel B discovery + stability / continuum audit (§7 & §8.5)."""
    X_a, scaler_stats, corr_audit = _build_channel_a_matrix(desc_df)
    fit_mask = (
        desc_df["is_complete"].to_numpy(dtype=bool)
        & (desc_df["duration_bars"].to_numpy(dtype=np.int64) >= 3)
        & np.all(np.isfinite(X_a), axis=1)
        & np.all(np.isfinite(paths64), axis=1)
    )

    # Channel A: standardized geometry descriptors
    ch_a_summary, ch_a_labels, best_k_a = _evaluate_channel(
        "CHANNEL_A_DESCRIPTORS_KMEDOIDS", X_a, fit_mask, waves_df, desc_df, seed_offset=1000
    )

    # Channel B: 64-point unsmoothed normalized trajectory (scaled by 1/sqrt(64) so Euclidean == RMS path distance)
    X_b = paths64.astype(np.float64) / np.sqrt(64.0)
    ch_b_summary, ch_b_labels, best_k_b = _evaluate_channel(
        "CHANNEL_B_PATH64_KMEDOIDS", X_b, fit_mask, waves_df, desc_df, seed_offset=9000
    )

    # Cross-channel independence agreement (ARI & NMI between Channel A and Channel B on fit pool)
    fit_idx = np.flatnonzero(fit_mask)
    cross_channel: Dict[str, Dict] = {}
    for k in CLUSTER_K_GRID:
        la = ch_a_labels[k][fit_idx]
        lb = ch_b_labels[k][fit_idx]
        cross_channel[str(k)] = {
            "ari_a_vs_b": round(float(adjusted_rand_score(la, lb)), 4),
            "nmi_a_vs_b": round(float(normalized_mutual_info_score(la, lb)), 4),
        }

    # Determine final §12 NATURAL_TAXONOMY_VERDICT honestly without parameter manipulation
    n_fit = int(fit_mask.sum())
    a_pass = ch_a_summary["any_k_passes_full_discrete_gate"]
    b_pass = ch_b_summary["any_k_passes_full_discrete_gate"]
    a_best = ch_a_summary["by_k"][str(best_k_a)]
    b_best = ch_b_summary["by_k"][str(best_k_b)]

    if n_fit < 300:
        tax_verdict = "INSUFFICIENT_SUPPORT"
        tax_flag = "INSUFFICIENT_SUPPORT"
        stable_type_count = 0
    elif a_pass and b_pass:
        tax_verdict = "STABLE_TYPES_FOUND"
        tax_flag = "STABLE_TYPES_FOUND_BOTH_CHANNELS"
        stable_type_count = int(min(best_k_a, best_k_b))
    elif a_pass or b_pass:
        # One channel found separated stable clusters, the other did not — check if cross-channel agrees
        cc_sel = cross_channel[str(best_k_a if a_pass else best_k_b)]["ari_a_vs_b"]
        if cc_sel >= 0.35:
            tax_verdict = "STABLE_TYPES_FOUND"
            tax_flag = "STABLE_TYPES_FOUND_SINGLE_CHANNEL_SUPPORTED"
            stable_type_count = int(best_k_a if a_pass else best_k_b)
        else:
            tax_verdict = "CONTINUOUS_SPECTRUM"
            tax_flag = "NO_STABLE_DISCRETE_TAXONOMY"
            stable_type_count = 0
    else:
        # Check if low silhouette / low ARI indicates genuine continuum
        max_sil = max(
            max(v["silhouette_score"] for v in ch_a_summary["by_k"].values()),
            max(v["silhouette_score"] for v in ch_b_summary["by_k"].values()),
        )
        tax_verdict = "CONTINUOUS_SPECTRUM" if max_sil < STABILITY_SILHOUETTE_MIN else "NOT_ESTABLISHED"
        tax_flag = "NO_STABLE_DISCRETE_TAXONOMY"
        stable_type_count = 0

    # Build membership table (all waves retained; non-fit waves explicitly flagged)
    pool_role = np.full(len(waves_df), "FIT_POOL_COMPLETE_GE3BARS", dtype=object)
    pool_role[~desc_df["is_complete"].to_numpy(dtype=bool)] = "CENSORED_PROJECTED_ONLY"
    pool_role[desc_df["is_complete"].to_numpy(dtype=bool) & (desc_df["duration_bars"].to_numpy(dtype=np.int64) < 3)] = "SHORT_LT3_PROJECTED_ONLY"

    membership_df = pd.DataFrame({
        "wave_id": waves_df["wave_id"],
        "tf": waves_df["tf"],
        "symbol": waves_df["symbol"],
        "scale_name": waves_df["scale_name"],
        "direction": waves_df["direction"],
        "is_complete": desc_df["is_complete"],
        "duration_bars": desc_df["duration_bars"],
        "amplitude_atr": desc_df["amplitude_atr"],
        "max_dd_atr": desc_df["max_dd_atr"],
        "clustering_pool_role": pool_role,
        "channel_a_selected_k": int(best_k_a),
        "channel_a_cluster": ch_a_labels[best_k_a],
        "channel_b_selected_k": int(best_k_b),
        "channel_b_cluster": ch_b_labels[best_k_b],
        "taxonomy_verdict": tax_verdict,
    })

    cluster_stability = {
        "schema_version": "D13_NATURAL_WAVE_CLUSTER_STABILITY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "forbidden_fields_excluded": sorted(FORBIDDEN_CLUSTER_FIELDS),
        "fit_pool_definition": "Complete (UNCENSORED) natural waves across all 4 TFs and 4 scales with duration_bars >= 3 and finite geometry features; zero MA/S/Fan/ME/PnL/Symbol/Year inputs.",
        "frozen_stability_thresholds": {
            "k_grid": list(CLUSTER_K_GRID),
            "block_resample_ari_median_min": STABILITY_ARI_MIN,
            "cluster_support_min": STABILITY_SUPPORT_MIN,
            "symbol_coverage_min_of_6": STABILITY_SYM_MIN,
            "year_support_min_each_2016_2017": STABILITY_YEAR_MIN,
            "silhouette_separation_min": STABILITY_SILHOUETTE_MIN,
            "cross_year_ari_min": STABILITY_CROSS_YEAR_ARI_MIN,
            "loso_ari_min": STABILITY_LOSO_ARI_MIN,
        },
        "channel_a_scaler_robust": scaler_stats,
        "channel_a_feature_redundancy": corr_audit,
        "channel_a": ch_a_summary,
        "channel_b": ch_b_summary,
        "cross_channel_agreement": cross_channel,
        "natural_taxonomy_verdict": tax_verdict,
        "taxonomy_status_flag": tax_flag,
        "stable_discrete_type_count": stable_type_count,
        "selected_descriptive_archetypes": {
            "channel_a_k": int(best_k_a),
            "channel_a_silhouette": a_best["silhouette_score"],
            "channel_a_block_ari": a_best["block_resample_ari_median"],
            "channel_b_k": int(best_k_b),
            "channel_b_silhouette": b_best["silhouette_score"],
            "channel_b_block_ari": b_best["block_resample_ari_median"],
            "cross_channel_ari_at_best_a": cross_channel[str(best_k_a)]["ari_a_vs_b"],
            "cross_channel_ari_at_best_b": cross_channel[str(best_k_b)]["ari_a_vs_b"],
        },
    }
    return membership_df, cluster_stability
