"""Track 1: Dual-Source Unsupervised Wide-Context Geometry Atlas (`sample_atlas.py`, v6.0.2).

Key invariants:
- `scaler_2016_2024.json` (median & IQR) is fitted STRICTLY on `<= 2024-12-31` historical
  candidate events (Lock A: raises `LeakageGuardError` if any timestamp >= 2025-01-01 enters).
- Manual samples (`manual_sample`), seed samples (`seed_sample`), and full shadow signals
  (`shadow_signal`, outcome-stripped) are projected onto the EXACT SAME frozen 18D coordinate frame.
- Optimal cluster count `K in {4, 5, 6, 7}` is selected via dual validation (Ward hierarchical +
  Diagonal GMM) using BIC + Silhouette + 100-bootstrap ARI stability.
- Samples exceeding `chi2(18, 0.975) = 31.5264` Mahalanobis distance squared to nearest cluster
  centroid are flagged as `Novel_Seed` for Track 3 few-shot historical twin recall.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.stats import chi2
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.mixture import GaussianMixture

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_BEIJING_SERVER_TS, MT4_2025_START_UTC
from . import LeakageGuardError
from .sample_loader import AtlasRecord
from .wide_context_features import CORE_18_CN_LABELS, CORE_18_FEATURE_NAMES

CHI2_18_975: float = float(chi2.ppf(0.975, df=18))  # ~31.5264
CHI2_18_900: float = float(chi2.ppf(0.900, df=18))  # ~25.9894


@dataclass(frozen=True)
class FrozenRobustScaler:
    """Robust median/IQR 18D scaler frozen strictly on `<= 2024-12-31` history (Lock A)."""

    feature_names: tuple[str, ...]
    medians: np.ndarray        # shape (18,)
    iqrs: np.ndarray           # shape (18,), floored at 1e-6
    n_fit_events: int
    max_fit_close_ts: int
    history_end_date: str
    clip_abs: float = 8.0

    def transform(self, X: np.ndarray) -> np.ndarray:
        arr = np.asarray(X, dtype=np.float64)
        if arr.ndim == 1:
            z = (arr - self.medians) / self.iqrs
            return np.clip(np.where(np.isfinite(z), z, 0.0), -self.clip_abs, self.clip_abs)
        z = (arr - self.medians[None, :]) / self.iqrs[None, :]
        return np.clip(np.where(np.isfinite(z), z, 0.0), -self.clip_abs, self.clip_abs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "self_learner_v602_frozen_robust_scaler",
            "feature_names": list(self.feature_names),
            "medians": [round(float(v), 12) for v in self.medians.tolist()],
            "iqrs": [round(float(v), 12) for v in self.iqrs.tolist()],
            "n_fit_events": int(self.n_fit_events),
            "max_fit_close_ts": int(self.max_fit_close_ts),
            "history_end_date": str(self.history_end_date),
            "clip_abs": float(self.clip_abs),
        }

    def sha256(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def save(self, path: Path | str) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        d = self.to_dict()
        sha = self.sha256()
        d["sha256"] = sha
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        return sha

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "FrozenRobustScaler":
        return cls(
            feature_names=tuple(d["feature_names"]),
            medians=np.asarray(d["medians"], dtype=np.float64),
            iqrs=np.asarray(d["iqrs"], dtype=np.float64),
            n_fit_events=int(d["n_fit_events"]),
            max_fit_close_ts=int(d["max_fit_close_ts"]),
            history_end_date=str(d["history_end_date"]),
            clip_abs=float(d.get("clip_abs", 8.0)),
        )


def assert_no_post_2024_timestamps(
    close_ts: np.ndarray,
    *,
    markets: Sequence[str] | np.ndarray | None = None,
    cutoff_domestic_ts: int = DESIGN_2025_START_TS,
    cutoff_mt4_ts: int = MT4_2025_START_BEIJING_SERVER_TS,
    context: str = "historical_pool",
) -> None:
    """Physical hard lock (Lock A / Lock B / UT-5): raises `LeakageGuardError` on any >= 2025 bar."""
    ts = np.asarray(close_ts, dtype=np.int64)
    if ts.size == 0:
        return
    if markets is None:
        max_ts = int(np.max(ts))
        if max_ts >= int(cutoff_domestic_ts):
            raise LeakageGuardError(
                f"[{context}] Post-2024 timestamp detected: max_close_ts={max_ts} >= {int(cutoff_domestic_ts)}"
            )
        return
    m_arr = np.asarray(markets)
    is_mt4 = np.char.lower(m_arr.astype(str)) == "mt4"
    if bool(np.any(is_mt4)):
        mt4_max = int(np.max(ts[is_mt4]))
        if mt4_max >= int(cutoff_mt4_ts):
            raise LeakageGuardError(
                f"[{context}] Post-2024 MT4 timestamp detected: max_close_ts={mt4_max} >= {int(cutoff_mt4_ts)}"
            )
    if bool(np.any(~is_mt4)):
        dom_max = int(np.max(ts[~is_mt4]))
        if dom_max >= int(cutoff_domestic_ts):
            raise LeakageGuardError(
                f"[{context}] Post-2024 domestic timestamp detected: max_close_ts={dom_max} >= {int(cutoff_domestic_ts)}"
            )


def fit_historical_scaler(
    X_hist_18: np.ndarray,
    hist_close_ts: np.ndarray,
    *,
    markets: Sequence[str] | np.ndarray | None = None,
    history_end_date: str = "2024-12-31",
    iqr_floor: float = 1e-6,
) -> FrozenRobustScaler:
    """Fit median/IQR scaler STRICTLY on `<= 2024-12-31` historical events (Lock A)."""
    X = np.asarray(X_hist_18, dtype=np.float64)
    ts = np.asarray(hist_close_ts, dtype=np.int64)
    if X.ndim != 2 or X.shape[1] != 18:
        raise ValueError(f"Expected X_hist_18 shape (N, 18), got {X.shape}")
    if X.shape[0] != ts.shape[0] or X.shape[0] == 0:
        raise ValueError(f"Mismatched or empty historical pool: X={X.shape}, ts={ts.shape}")

    assert_no_post_2024_timestamps(ts, markets=markets, context="fit_historical_scaler")

    med = np.nanmedian(X, axis=0)
    q75 = np.nanpercentile(X, 75.0, axis=0)
    q25 = np.nanpercentile(X, 25.0, axis=0)
    iqr = np.maximum(q75 - q25, float(iqr_floor))
    med = np.where(np.isfinite(med), med, 0.0)
    iqr = np.where(np.isfinite(iqr), iqr, 1.0)
    return FrozenRobustScaler(
        feature_names=CORE_18_FEATURE_NAMES,
        medians=med,
        iqrs=iqr,
        n_fit_events=int(X.shape[0]),
        max_fit_close_ts=int(np.max(ts)),
        history_end_date=str(history_end_date),
    )


@dataclass
class FittedAtlasModel:
    """Fitted unsupervised GMM + Ward dual-verified cluster model in standardized 18D space."""

    scaler: FrozenRobustScaler
    k_opt: int
    gmm: GaussianMixture
    centroids: np.ndarray              # shape (K, 18)
    diag_vars: np.ndarray              # shape (K, 18), regularized >= 0.05
    global_var: np.ndarray             # shape (18,), regularized >= 0.05
    k_selection_table: list[dict[str, Any]]
    subspace_diagnostics: dict[str, Any]

    def predict_with_mahalanobis(self, Z: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Project standardized 18D matrix `Z` onto clusters.

        Returns `(labels, probs, min_mahal_sq, mahal_sq_matrix)`:
        - `labels`: `(N,)` int cluster IDs from GMM posterior
        - `probs`: `(N, K)` GMM posterior probabilities
        - `min_mahal_sq`: `(N,)` minimum squared diagonal-regularized Mahalanobis distance to nearest cluster
        - `mahal_sq_matrix`: `(N, K)` squared Mahalanobis distance to each cluster `k`
        """
        Z_arr = np.asarray(Z, dtype=np.float64)
        if Z_arr.ndim == 1:
            Z_arr = Z_arr[None, :]
        n = Z_arr.shape[0]
        if n == 0:
            return (
                np.empty(0, dtype=np.int32),
                np.empty((0, self.k_opt), dtype=np.float64),
                np.empty(0, dtype=np.float64),
                np.empty((0, self.k_opt), dtype=np.float64),
            )
        probs = self.gmm.predict_proba(Z_arr)
        labels = np.argmax(probs, axis=1).astype(np.int32)
        # Diagonal-regularized Mahalanobis squared distance per cluster (safe against small-sample singularity)
        diff = Z_arr[:, None, :] - self.centroids[None, :, :]  # (N, K, 18)
        mahal_sq_mat = np.sum((diff * diff) / self.diag_vars[None, :, :], axis=2)  # (N, K)
        min_mahal_sq = np.min(mahal_sq_mat, axis=1)
        return labels, probs, min_mahal_sq, mahal_sq_mat


def _fit_gmm_diag(Z: np.ndarray, k: int, seed: int = 42) -> GaussianMixture:
    gmm = GaussianMixture(
        n_components=int(k),
        covariance_type="diag",
        reg_covar=1e-2,
        n_init=8,
        max_iter=300,
        random_state=int(seed),
    )
    gmm.fit(Z)
    return gmm


def _bootstrap_ari_stability(Z: np.ndarray, k: int, base_labels: np.ndarray, n_boot: int = 100, seed: int = 42) -> float:
    """Measure clustering stability via 100 bootstrap resamples (mean ARI vs full-data labels on OOB/in-bag)."""
    n = Z.shape[0]
    if n < max(20, 3 * k):
        return 0.0
    rng = np.random.default_rng(seed)
    aris: list[float] = []
    for b in range(int(n_boot)):
        idx = rng.integers(0, n, size=n)
        Zb = Z[idx]
        try:
            gm = GaussianMixture(
                n_components=int(k),
                covariance_type="diag",
                reg_covar=1e-2,
                n_init=2,
                max_iter=150,
                random_state=int(seed + b + 1),
            )
            gm.fit(Zb)
            pred_full = gm.predict(Z)
            aris.append(float(adjusted_rand_score(base_labels, pred_full)))
        except Exception:
            continue
    return float(np.mean(aris)) if aris else 0.0


def fit_unsupervised_atlas(
    Z_manual: np.ndarray,
    scaler: FrozenRobustScaler,
    *,
    k_candidates: Sequence[int] = (4, 5, 6, 7),
    n_bootstrap: int = 100,
    seed: int = 42,
) -> FittedAtlasModel:
    """Fit Ward + Diagonal GMM across `K in {4, 5, 6, 7}` on standardized manual samples."""
    Z = np.asarray(Z_manual, dtype=np.float64)
    n = Z.shape[0]
    if n < 12:
        raise ValueError(f"Need at least 12 manual samples to fit unsupervised atlas, got {n}")

    valid_ks = [int(k) for k in k_candidates if 2 <= int(k) <= max(2, n // 3)]
    if not valid_ks:
        valid_ks = [min(4, max(2, n // 2))]

    Z_local6 = Z[:, :6]
    k_rows: list[dict[str, Any]] = []
    fitted_gmms: dict[int, GaussianMixture] = {}
    sil_local_by_k: dict[int, float] = {}
    sil_full_by_k: dict[int, float] = {}

    for k in valid_ks:
        gmm = _fit_gmm_diag(Z, k, seed=seed)
        gmm_lbl = gmm.predict(Z)
        bic = float(gmm.bic(Z))
        ward = AgglomerativeClustering(n_clusters=k, linkage="ward")
        ward_lbl = ward.fit_predict(Z)
        ward_gmm_ari = float(adjusted_rand_score(ward_lbl, gmm_lbl))

        n_uniq = len(set(gmm_lbl.tolist()))
        sil_full = float(silhouette_score(Z, gmm_lbl)) if n_uniq >= 2 else -1.0
        # Local 6D clustering silhouette comparison
        gmm6 = _fit_gmm_diag(Z_local6, k, seed=seed)
        lbl6 = gmm6.predict(Z_local6)
        sil_local = float(silhouette_score(Z_local6, lbl6)) if len(set(lbl6.tolist())) >= 2 else -1.0
        # Also evaluate how well the 18D partition separates on 6D vs 18D
        sil_full_on_6d = float(silhouette_score(Z_local6, gmm_lbl)) if n_uniq >= 2 else -1.0

        ari_stab = _bootstrap_ari_stability(Z, k, gmm_lbl, n_boot=n_bootstrap, seed=seed)
        fitted_gmms[k] = gmm
        sil_local_by_k[k] = sil_local
        sil_full_by_k[k] = sil_full
        k_rows.append(
            {
                "k": int(k),
                "bic": round(bic, 3),
                "silhouette_18d": round(sil_full, 4),
                "silhouette_local_6d_own": round(sil_local, 4),
                "silhouette_18d_labels_on_6d": round(sil_full_on_6d, 4),
                "ward_vs_gmm_ari": round(ward_gmm_ari, 4),
                "bootstrap_ari_100": round(ari_stab, 4),
                "stability_pass_070": bool(ari_stab >= 0.70),
                "min_cluster_size": int(min(Counter(gmm_lbl.tolist()).values())),
            }
        )

    # Select optimal K: prefer `bootstrap_ari_100 >= 0.70`, then best normalized composite (BIC + Silhouette + stability)
    bics = np.array([r["bic"] for r in k_rows], dtype=np.float64)
    bic_span = max(float(np.max(bics) - np.min(bics)), 1e-6)
    for r in k_rows:
        bic_norm = (float(r["bic"]) - float(np.min(bics))) / bic_span  # 0 is best
        comp = float(r["silhouette_18d"]) + 0.35 * float(r["bootstrap_ari_100"]) + 0.15 * float(r["ward_vs_gmm_ari"]) - 0.35 * bic_norm
        r["composite_score"] = round(comp, 4)

    passing = [r for r in k_rows if r["stability_pass_070"]]
    pool_sel = passing if passing else k_rows
    best_row = max(pool_sel, key=lambda r: (float(r["composite_score"]), float(r["bootstrap_ari_100"])))
    k_opt = int(best_row["k"])
    gmm_opt = fitted_gmms[k_opt]

    # Sort cluster IDs deterministically by descending cluster count so Cluster_0 is the largest family
    raw_lbl = gmm_opt.predict(Z)
    cnts = Counter(raw_lbl.tolist())
    order = sorted(range(k_opt), key=lambda c: (-cnts.get(c, 0), c))
    if order != list(range(k_opt)):
        inv_map = {old: new for new, old in enumerate(order)}
        gmm_opt.weights_ = gmm_opt.weights_[order].copy()
        gmm_opt.means_ = gmm_opt.means_[order].copy()
        gmm_opt.covariances_ = gmm_opt.covariances_[order].copy()
        gmm_opt.precisions_cholesky_ = gmm_opt.precisions_cholesky_[order].copy()
        _ = inv_map

    centroids = np.asarray(gmm_opt.means_, dtype=np.float64)
    # Regularize diagonal variances for Mahalanobis stability (>= 0.10 in standardized IQR units)
    diag_vars = np.maximum(np.asarray(gmm_opt.covariances_, dtype=np.float64), 0.10)
    global_var = np.maximum(np.var(Z, axis=0), 0.10)

    subspace_diag = {
        "k_opt": k_opt,
        "silhouette_local_6d_at_k_opt": round(sil_local_by_k[k_opt], 4),
        "silhouette_full_18d_at_k_opt": round(sil_full_by_k[k_opt], 4),
        "silhouette_gain_18d_minus_6d": round(sil_full_by_k[k_opt] - sil_local_by_k[k_opt], 4),
        "best_bootstrap_ari": round(float(best_row["bootstrap_ari_100"]), 4),
        "stability_threshold_met": bool(best_row["stability_pass_070"]),
    }

    return FittedAtlasModel(
        scaler=scaler,
        k_opt=k_opt,
        gmm=gmm_opt,
        centroids=centroids,
        diag_vars=diag_vars,
        global_var=global_var,
        k_selection_table=k_rows,
        subspace_diagnostics=subspace_diag,
    )


def _describe_cluster_portrait(centroid_z: np.ndarray) -> tuple[str, list[dict[str, Any]]]:
    """Build Chinese structural portrait & Top-5 standardized shifts relative to market baseline (0.0)."""
    order = np.argsort(np.abs(centroid_z))[::-1]
    top5: list[dict[str, Any]] = []
    tags: list[str] = []
    for j in order[:5].tolist():
        fname = CORE_18_FEATURE_NAMES[j]
        cn = CORE_18_CN_LABELS[fname]
        val = float(centroid_z[j])
        dir_txt = "显著偏高" if val >= 0.4 else ("偏高" if val > 0 else ("显著偏低" if val <= -0.4 else "偏低"))
        top5.append({"feature": fname, "cn_name": cn, "z_shift": round(val, 3), "direction": dir_txt})
        if len(tags) < 3:
            tags.append(f"{cn}{dir_txt}({val:+.2f})")
    return " / ".join(tags), top5


def build_track1_atlas_summary(
    model: FittedAtlasModel,
    manual_records: Sequence[AtlasRecord],
    *,
    seed_records: Sequence[AtlasRecord] = (),
    shadow_records: Sequence[AtlasRecord] = (),
) -> dict[str, Any]:
    """Run Track 1 projection across manual, seed, and shadow records; build portraits, Novel_Seed list & 3-way crosstab."""
    X_m = np.vstack([r.features_18 for r in manual_records]) if manual_records else np.empty((0, 18))
    Z_m = model.scaler.transform(X_m) if X_m.shape[0] > 0 else np.empty((0, 18))
    m_lbl, m_prob, m_d2, _ = model.predict_with_mahalanobis(Z_m)

    X_sh = np.vstack([r.features_18 for r in shadow_records]) if shadow_records else np.empty((0, 18))
    Z_sh = model.scaler.transform(X_sh) if X_sh.shape[0] > 0 else np.empty((0, 18))
    sh_lbl, sh_prob, sh_d2, _ = model.predict_with_mahalanobis(Z_sh)

    X_sd = np.vstack([r.features_18 for r in seed_records]) if seed_records else np.empty((0, 18))
    Z_sd = model.scaler.transform(X_sd) if X_sd.shape[0] > 0 else np.empty((0, 18))
    sd_lbl, sd_prob, sd_d2, _ = model.predict_with_mahalanobis(Z_sd)

    # Identify Novel_Seed outliers (`d^2 > chi2(18, 0.975) = 31.53`)
    novel_seeds: list[dict[str, Any]] = []
    manual_assignments: list[dict[str, Any]] = []
    for i, rec in enumerate(manual_records):
        is_novel = bool(m_d2[i] > CHI2_18_975)
        info = {
            "record_id": rec.record_id,
            "sample_id": rec.sample_id,
            "strategy_tag": rec.strategy_tag,
            "manual_groups": list(rec.manual_groups),
            "contract_id": rec.contract_id,
            "timeframe": rec.raw_timeframe,
            "sgn": int(rec.sgn),
            "fms": list(rec.fms),
            "anchor_mode": rec.anchor_mode,
            "anchor_shift_bars": int(rec.anchor_shift_bars),
            "cluster_id": int(m_lbl[i]),
            "posterior_prob": round(float(m_prob[i, m_lbl[i]]), 4),
            "mahal_sq": round(float(m_d2[i]), 3),
            "is_novel_seed": is_novel,
        }
        manual_assignments.append(info)
        if is_novel:
            novel_seeds.append(info)

    # Cluster portraits + Top-5 centroid reps + Top-3 edge samples
    clusters_summary: list[dict[str, Any]] = []
    for k in range(model.k_opt):
        portrait_txt, top5_feats = _describe_cluster_portrait(model.centroids[k])
        idxs = [i for i in range(len(manual_records)) if int(m_lbl[i]) == k]
        idxs_sorted = sorted(idxs, key=lambda i: float(m_d2[i]))
        reps = [
            {
                "sample_id": manual_records[i].sample_id,
                "record_id": manual_records[i].record_id,
                "contract_id": manual_records[i].contract_id,
                "timeframe": manual_records[i].raw_timeframe,
                "groups": list(manual_records[i].manual_groups),
                "mahal_sq": round(float(m_d2[i]), 3),
            }
            for i in idxs_sorted[:5]
        ]
        edges = [
            {
                "sample_id": manual_records[i].sample_id,
                "record_id": manual_records[i].record_id,
                "contract_id": manual_records[i].contract_id,
                "timeframe": manual_records[i].raw_timeframe,
                "groups": list(manual_records[i].manual_groups),
                "mahal_sq": round(float(m_d2[i]), 3),
            }
            for i in idxs_sorted[-3:][::-1]
        ] if len(idxs_sorted) > 5 else []

        sh_cnt = int(np.sum(sh_lbl == k)) if sh_lbl.size > 0 else 0
        grp_counts = Counter()
        for i in idxs:
            if manual_records[i].manual_groups:
                for g in manual_records[i].manual_groups:
                    grp_counts[g] += 1
            else:
                grp_counts[manual_records[i].strategy_tag] += 1

        clusters_summary.append(
            {
                "cluster_id": int(k),
                "n_manual": len(idxs),
                "manual_share": round(len(idxs) / max(1, len(manual_records)), 4),
                "n_shadow": sh_cnt,
                "shadow_share": round(sh_cnt / max(1, len(shadow_records)), 4) if shadow_records else 0.0,
                "portrait_cn": portrait_txt,
                "top5_feature_shifts": top5_feats,
                "top_manual_groups": [{"group": g, "count": c} for g, c in grp_counts.most_common(6)],
                "centroid_top5_reps": reps,
                "edge_top3_samples": edges,
            }
        )

    # Three-Way Crosstab: Manual Group x Cluster AND Shadow Strategy x Cluster
    manual_group_x_cluster: dict[str, dict[str, int]] = defaultdict(lambda: {f"C{k}": 0 for k in range(model.k_opt)})
    for i, rec in enumerate(manual_records):
        ck = f"C{int(m_lbl[i])}"
        grps = rec.manual_groups if rec.manual_groups else (rec.strategy_tag,)
        for g in grps:
            manual_group_x_cluster[g][ck] += 1

    shadow_strat_x_cluster: dict[str, dict[str, int]] = defaultdict(lambda: {f"C{k}": 0 for k in range(model.k_opt)})
    for i, rec in enumerate(shadow_records):
        ck = f"C{int(sh_lbl[i])}"
        shadow_strat_x_cluster[rec.strategy_tag][ck] += 1

    seed_projections: list[dict[str, Any]] = []
    for i, rec in enumerate(seed_records):
        d2 = float(sd_d2[i])
        ck = int(sd_lbl[i])
        seed_projections.append(
            {
                "record_id": rec.record_id,
                "sample_id": rec.sample_id,
                "contract_id": rec.contract_id,
                "timeframe": rec.raw_timeframe,
                "nearest_cluster": ck,
                "mahal_sq": round(d2, 3),
                "classification": ("EXISTING_CLUSTER_VARIANT" if d2 <= CHI2_18_900 else "NOVEL_SEED_GROUP"),
            }
        )

    return {
        "schema": "self_learner_v602_track1_sample_atlas",
        "k_opt": int(model.k_opt),
        "scaler_sha256": model.scaler.sha256(),
        "chi2_18_975_threshold": round(CHI2_18_975, 4),
        "chi2_18_900_threshold": round(CHI2_18_900, 4),
        "counts": {
            "n_manual": len(manual_records),
            "n_shadow": len(shadow_records),
            "n_seed": len(seed_records),
            "n_novel_seeds_from_manual": len(novel_seeds),
        },
        "k_selection_table": model.k_selection_table,
        "subspace_diagnostics": model.subspace_diagnostics,
        "clusters": clusters_summary,
        "novel_seeds": novel_seeds,
        "seed_projections": seed_projections,
        "crosstab_manual_group_x_cluster": {
            g: dict(row)
            for g, row in sorted(manual_group_x_cluster.items(), key=lambda kv: -sum(kv[1].values()))[:25]
        },
        "crosstab_shadow_strategy_x_cluster": {
            s: dict(row)
            for s, row in sorted(shadow_strat_x_cluster.items(), key=lambda kv: -sum(kv[1].values()))
        },
        "manual_assignments": manual_assignments,
    }


@dataclass(frozen=True)
class Pre2025PurePrototypeBank:
    """One-way anti-leakage prototype bank fitted 100% exclusively on `<= 2024-12-31` historical events (`v6.0.3` Fix #2).

    Guarantees ZERO numerical dependency (0 bits) on any `>= 2025-01-01` manual sample or forward shadow signal,
    making downstream white-box thresholds and strategy prototypes 100% legal for future `OOT_2025` / `Vault_2026` exams.
    """

    k_prototypes: int
    centroids_z: np.ndarray            # shape (K, 18) in frozen `<=2024` scaler coordinates
    diag_vars_z: np.ndarray            # shape (K, 18), regularized >= 0.10
    weights: np.ndarray                # shape (K,)
    n_fit_events: int
    max_fit_close_ts: int
    history_end_date: str
    scaler_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "self_learner_v603_pre2025_pure_prototype_bank",
            "k_prototypes": int(self.k_prototypes),
            "centroids_z": [[round(float(v), 10) for v in row] for row in self.centroids_z.tolist()],
            "diag_vars_z": [[round(float(v), 10) for v in row] for row in self.diag_vars_z.tolist()],
            "weights": [round(float(w), 10) for w in self.weights.tolist()],
            "n_fit_events": int(self.n_fit_events),
            "max_fit_close_ts": int(self.max_fit_close_ts),
            "history_end_date": str(self.history_end_date),
            "scaler_sha256": str(self.scaler_sha256),
        }

    def sha256(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def save(self, path: Path | str) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        d = self.to_dict()
        sha = self.sha256()
        d["sha256"] = sha
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        return sha

    def align_with_query_clusters(self, query_atlas: FittedAtlasModel) -> list[dict[str, Any]]:
        """Read-only cosine/L2 alignment map from human query clusters `C0..C_{K-1}` to pure `<=2024` prototypes."""
        mappings: list[dict[str, Any]] = []
        p_norms = np.maximum(np.linalg.norm(self.centroids_z, axis=1), 1e-12)
        for ck in range(query_atlas.k_opt):
            qc = query_atlas.centroids[ck]
            qn = max(float(np.linalg.norm(qc)), 1e-12)
            cos_sims = (self.centroids_z @ qc) / (p_norms * qn)
            l2_dists = np.linalg.norm(self.centroids_z - qc[None, :], axis=1)
            best_p = int(np.argmax(cos_sims))
            portrait_txt, _ = _describe_cluster_portrait(self.centroids_z[best_p])
            mappings.append(
                {
                    "query_cluster_id": int(ck),
                    "matched_pre2025_prototype_id": f"P{best_p}",
                    "cosine_similarity": round(float(cos_sims[best_p]), 4),
                    "l2_distance_z": round(float(l2_dists[best_p]), 4),
                    "pure_pre2025_portrait_cn": portrait_txt,
                }
            )
        return mappings


def fit_pre2025_pure_prototype_bank(
    scaler: FrozenRobustScaler,
    X_hist_18: np.ndarray,
    hist_close_ts: np.ndarray,
    *,
    markets: Sequence[str] | np.ndarray | None = None,
    k_prototypes: int = 7,
    history_end_date: str = "2024-12-31",
    max_fit_rows: int = 30000,
    seed: int = 42,
) -> Pre2025PurePrototypeBank:
    """Fit pure `<= 2024-12-31` structural GMM prototypes with ZERO `>= 2025` sample inputs (`Lock D`)."""
    ts = np.asarray(hist_close_ts, dtype=np.int64)
    X = np.asarray(X_hist_18, dtype=np.float64)
    if X.ndim != 2 or X.shape[1] != 18 or X.shape[0] != ts.shape[0] or X.shape[0] < max(20, k_prototypes * 3):
        raise ValueError(f"Invalid historical matrix for Pre2025PurePrototypeBank: X={X.shape}, ts={ts.shape}")
    assert_no_post_2024_timestamps(ts, markets=markets, context="fit_pre2025_pure_prototype_bank")

    # Deterministic chronological stride so fit is fast (< 1s) and 100% reproducible
    order_t = np.argsort(ts, kind="mergesort")
    if order_t.size > int(max_fit_rows):
        stride = max(1, order_t.size // int(max_fit_rows))
        sel_idx = order_t[::stride]
    else:
        sel_idx = order_t

    Z_sub = scaler.transform(X[sel_idx])
    k_eff = min(int(k_prototypes), max(2, Z_sub.shape[0] // 5))
    gmm = GaussianMixture(
        n_components=k_eff,
        covariance_type="diag",
        reg_covar=1e-2,
        n_init=4,
        max_iter=200,
        random_state=int(seed),
    )
    gmm.fit(Z_sub)
    # Deterministic ordering by descending component weight (tie-broken by first coordinate)
    order = sorted(range(k_eff), key=lambda i: (-float(gmm.weights_[i]), -float(gmm.means_[i, 0])))
    centroids = np.asarray(gmm.means_[order], dtype=np.float64)
    diag_vars = np.maximum(np.asarray(gmm.covariances_[order], dtype=np.float64), 0.10)
    weights = np.asarray(gmm.weights_[order], dtype=np.float64)

    return Pre2025PurePrototypeBank(
        k_prototypes=k_eff,
        centroids_z=centroids,
        diag_vars_z=diag_vars,
        weights=weights,
        n_fit_events=int(X.shape[0]),
        max_fit_close_ts=int(np.max(ts)),
        history_end_date=str(history_end_date),
        scaler_sha256=scaler.sha256(),
    )
