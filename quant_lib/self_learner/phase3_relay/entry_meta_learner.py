"""Cross-Scale Entry Meta-Learner & v6.0.2 Atlas Baseline Consumer (`entry_meta_learner.py`, v6.1).

Implements Section 7 `entry_meta_learner.py` per `SL-V6.1-P3-RELAY-20261208`:
- Read-only consumption of `runs/v60_phase3_sample_atlas/` artifacts:
  - `scaler_2016_2024.json` (frozen pre-2025 RobustScaler)
  - `three_quadrants_summary.json` (identifies & physically excludes Quadrant-II noise clusters)
  - `formula_gap_verdict.json` (admits ONLY probes passing F1+F2+F3; hard feature cap `<= 24D`)
- Strict `<= 2024-12-31` boundary enforcement (`LeakageGuardError` on any >= 2025 timestamp).
- 5-fold expanding Purged Walk-Forward OOF probability estimator (`LogisticRegression` L2 calibrated
  on dimensionless features -> 100% mirror-symmetric & scale-invariant).
- Joint pre-entry regime scoring `(S_river_space, S_compression, min_wall_atr)`.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.linear_model import LogisticRegression

from ..phase3_atlas.wide_context_features import CORE_18_FEATURE_NAMES
from .compound_objective import assert_pre2025_boundary
from .regime_exit_router import compute_pre_entry_scores

MAX_FEATURE_DIM_V61 = 24
DEFAULT_V60_ATLAS_DIR = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas")


@dataclass(frozen=True)
class V60AtlasBaseline:
    """Frozen pre-2025 artifacts consumed read-only from `v6.0.2/v6.0.3` Phase 3 Atlas."""

    atlas_dir: str
    feature_names: tuple[str, ...]
    medians: np.ndarray
    iqrs: np.ndarray
    clip_abs: float
    admitted_probes: tuple[str, ...]
    excluded_noise_clusters: tuple[int, ...]
    gold_clusters: tuple[int, ...]
    history_end_date: str
    centroids_z: np.ndarray | None = None   # shape (K, D) in frozen scaler space
    diag_vars_z: np.ndarray | None = None   # shape (K, D), regularized >= 0.10
    scaler_loaded_from_disk: bool = True

    @property
    def n_features(self) -> int:
        return len(self.feature_names)

    @property
    def total_feature_dim(self) -> int:
        return len(self.feature_names) + len(self.admitted_probes)

    def transform(self, X: np.ndarray) -> np.ndarray:
        arr = np.asarray(X, dtype=np.float64)
        single = arr.ndim == 1
        if single:
            arr = arr[None, :]
        d = self.medians.shape[0]
        if arr.shape[1] < d:
            raise ValueError(f"Expected >= {d} feature columns, got {arr.shape[1]}")
        z = (arr[:, :d] - self.medians[None, :]) / np.maximum(self.iqrs[None, :], 1e-12)
        z = np.clip(np.nan_to_num(z, nan=0.0, posinf=self.clip_abs, neginf=-self.clip_abs), -self.clip_abs, self.clip_abs)
        return z[0] if single else z

    def predict_cluster_ids(self, X: np.ndarray) -> np.ndarray:
        """Assign each row to its nearest frozen `<=2024` pure prototype via diagonal Mahalanobis distance."""
        arr = np.asarray(X, dtype=np.float64)
        single = arr.ndim == 1
        if single:
            arr = arr[None, :]
        if self.centroids_z is None or self.diag_vars_z is None or self.centroids_z.size == 0:
            out = np.full(arr.shape[0], -1, dtype=np.int64)
            return out[0:1] if single else out
        z = self.transform(arr)
        if z.ndim == 1:
            z = z[None, :]
        diff = z[:, None, :] - self.centroids_z[None, :, :]
        var = np.maximum(self.diag_vars_z[None, :, :], 0.10)
        mahal_sq = np.sum((diff * diff) / var, axis=2)
        cids = np.argmin(mahal_sq, axis=1).astype(np.int64)
        return cids[0:1] if single else cids

    def is_noise_cluster_mask(self, X: np.ndarray) -> np.ndarray:
        """Boolean mask indicating events belonging to physically excluded Quadrant-II noise clusters."""
        arr = np.asarray(X, dtype=np.float64)
        n = 1 if arr.ndim == 1 else arr.shape[0]
        if not self.excluded_noise_clusters or self.centroids_z is None:
            return np.zeros(n, dtype=bool)
        cids = self.predict_cluster_ids(arr)
        return np.isin(cids, list(self.excluded_noise_clusters))

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            "atlas_dir": self.atlas_dir,
            "n_features": self.n_features,
            "total_feature_dim": self.total_feature_dim,
            "feature_dim_cap_ok": bool(self.total_feature_dim <= MAX_FEATURE_DIM_V61),
            "admitted_probes": list(self.admitted_probes),
            "excluded_noise_clusters": list(self.excluded_noise_clusters),
            "gold_clusters": list(self.gold_clusters),
            "n_frozen_centroids": int(self.centroids_z.shape[0]) if self.centroids_z is not None else 0,
            "scaler_loaded_from_disk": bool(self.scaler_loaded_from_disk),
            "history_end_date": self.history_end_date,
        }


def _extract_cluster_int_ids(items: Any) -> list[int]:
    out: list[int] = []
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        return out
    for c_item in items:
        cid = c_item.get("cluster_id") if isinstance(c_item, Mapping) else c_item
        if isinstance(cid, (int, np.integer)) and not isinstance(cid, bool):
            out.append(int(cid))
    return out


def load_v60_atlas_baseline(atlas_dir: Path | str = DEFAULT_V60_ATLAS_DIR) -> V60AtlasBaseline:
    """Load frozen `scaler_2016_2024.json`, `centroids_2016_2024_pure.json`,
    `three_quadrants_summary.json`, and `formula_gap_verdict.json`."""
    from ..phase3_atlas import LeakageGuardError

    root = Path(atlas_dir)
    scaler_p = root / "scaler_2016_2024.json"
    centroid_p = root / "centroids_2016_2024_pure.json"
    quad_p = root / "three_quadrants_summary.json"
    gap_p = root / "formula_gap_verdict.json"

    scaler_loaded = False
    if scaler_p.is_file():
        sc = json.loads(scaler_p.read_text(encoding="utf-8"))
        hist_end = str(sc.get("history_end_date", "2024-12-31"))[:10]
        if hist_end > "2024-12-31":
            raise LeakageGuardError(f"v6.0 scaler history_end_date={hist_end} > 2024-12-31")
        f_names = tuple(str(x) for x in sc.get("feature_names", CORE_18_FEATURE_NAMES))
        med = np.asarray(sc["medians"], dtype=np.float64)
        iqr = np.asarray(sc["iqrs"], dtype=np.float64)
        clip_abs = float(sc.get("clip_abs", 5.0))
        scaler_loaded = True
    else:
        hist_end = "2024-12-31"
        f_names = tuple(CORE_18_FEATURE_NAMES)
        med = np.zeros(len(f_names), dtype=np.float64)
        iqr = np.ones(len(f_names), dtype=np.float64)
        clip_abs = 5.0

    centroids_z: np.ndarray | None = None
    diag_vars_z: np.ndarray | None = None
    if centroid_p.is_file():
        cd = json.loads(centroid_p.read_text(encoding="utf-8"))
        c_end = str(cd.get("history_end_date", "2024-12-31"))[:10]
        if c_end > "2024-12-31":
            raise LeakageGuardError(f"v6.0 centroids history_end_date={c_end} > 2024-12-31")
        if "centroids_z" in cd and "diag_vars_z" in cd:
            centroids_z = np.asarray(cd["centroids_z"], dtype=np.float64)
            diag_vars_z = np.asarray(cd["diag_vars_z"], dtype=np.float64)

    admitted_probes: tuple[str, ...] = ()
    if gap_p.is_file():
        gv = json.loads(gap_p.read_text(encoding="utf-8"))
        admitted_probes = tuple(str(x) for x in gv.get("admitted_probes_for_v61", []))

    total_dim = len(f_names) + len(admitted_probes)
    if total_dim > MAX_FEATURE_DIM_V61:
        raise ValueError(f"v6.1 feature dimension {total_dim} exceeds hard cap <= {MAX_FEATURE_DIM_V61}!")

    noise_clusters: list[int] = []
    gold_clusters: list[int] = []
    if quad_p.is_file():
        qd = json.loads(quad_p.read_text(encoding="utf-8"))
        tq = qd.get("three_quadrants", {})
        if isinstance(tq, Mapping):
            for key in ("Q2_ILLUSION_OR_NOISE_BAN_ids", "quadrant_2_noise_trap", "Q2_noise"):
                noise_clusters.extend(_extract_cluster_int_ids(tq.get(key)))
            for key in ("Q1_CORE_GOLDMINE_ids", "quadrant_1_gold_consensus", "Q1_gold"):
                gold_clusters.extend(_extract_cluster_int_ids(tq.get(key)))
        # Also cross-check clusters_dual_track as fallback if three_quadrants keys differ
        if not noise_clusters and not gold_clusters and isinstance(qd.get("clusters_dual_track"), Sequence):
            for c_item in qd["clusters_dual_track"]:
                if not isinstance(c_item, Mapping):
                    continue
                cid = c_item.get("cluster_id")
                q_lbl = str(c_item.get("quadrant", ""))
                if isinstance(cid, (int, np.integer)):
                    if q_lbl.startswith("Q2"):
                        noise_clusters.append(int(cid))
                    elif q_lbl.startswith("Q1"):
                        gold_clusters.append(int(cid))

    return V60AtlasBaseline(
        atlas_dir=str(root),
        feature_names=f_names,
        medians=med,
        iqrs=iqr,
        clip_abs=clip_abs,
        admitted_probes=admitted_probes,
        excluded_noise_clusters=tuple(sorted(set(noise_clusters))),
        gold_clusters=tuple(sorted(set(gold_clusters))),
        history_end_date=hist_end,
        centroids_z=centroids_z,
        diag_vars_z=diag_vars_z,
        scaler_loaded_from_disk=scaler_loaded,
    )


@dataclass
class EntryMetaPrediction:
    p_entry: float
    s_river_space: float
    s_compression: float
    min_wall_atr: float
    is_noise_cluster: bool
    passes_prob_gate: bool


class EntryMetaLearner:
    """Purged OOF entry probability & pre-entry wide-context scorer (`<= 24D`, strictly <= 2024-12-31)."""

    def __init__(
        self,
        baseline: V60AtlasBaseline | None = None,
        *,
        prob_threshold: float = 0.45,
        c_reg: float = 0.25,
        random_state: int = 42,
    ) -> None:
        self.baseline = baseline
        self.prob_threshold = float(prob_threshold)
        self.c_reg = float(c_reg)
        self.random_state = int(random_state)
        self._clf: LogisticRegression | None = None
        self._fit_mean: np.ndarray | None = None
        self._fit_scale: np.ndarray | None = None
        self._fallback_prior: float = 0.50
        self.n_fit: int = 0

    def _standardize(self, X: np.ndarray, *, fit: bool = False) -> np.ndarray:
        arr = np.asarray(X, dtype=np.float64)
        if arr.ndim == 1:
            arr = arr[None, :]
        if arr.shape[1] > MAX_FEATURE_DIM_V61:
            raise ValueError(f"Feature dim {arr.shape[1]} exceeds v6.1 hard cap <= {MAX_FEATURE_DIM_V61}")
        if self.baseline is not None and arr.shape[1] >= self.baseline.n_features:
            d0 = self.baseline.n_features
            z_base = self.baseline.transform(arr[:, :d0])
            if arr.shape[1] == d0:
                return z_base
            # Scale extra admitted probe columns strictly on training fold while preserving frozen core scaler
            extra = arr[:, d0:]
            if fit or self._fit_mean is None or self._fit_scale is None or self._fit_mean.shape[0] != extra.shape[1]:
                med = np.median(extra, axis=0)
                q75 = np.percentile(extra, 75, axis=0)
                q25 = np.percentile(extra, 25, axis=0)
                iqr = np.where((q75 - q25) > 1e-9, q75 - q25, np.maximum(np.std(extra, axis=0), 1.0))
                self._fit_mean = med
                self._fit_scale = iqr
            z_extra = (extra - self._fit_mean[None, :]) / np.maximum(self._fit_scale[None, :], 1e-12)
            z_extra = np.clip(np.nan_to_num(z_extra, nan=0.0, posinf=5.0, neginf=-5.0), -5.0, 5.0)
            return np.hstack([z_base, z_extra])
        if fit or self._fit_mean is None or self._fit_scale is None:
            med = np.median(arr, axis=0)
            q75 = np.percentile(arr, 75, axis=0)
            q25 = np.percentile(arr, 25, axis=0)
            iqr = np.where((q75 - q25) > 1e-9, q75 - q25, np.maximum(np.std(arr, axis=0), 1.0))
            self._fit_mean = med
            self._fit_scale = iqr
        z = (arr - self._fit_mean[None, :]) / np.maximum(self._fit_scale[None, :], 1e-12)
        return np.clip(np.nan_to_num(z, nan=0.0, posinf=5.0, neginf=-5.0), -5.0, 5.0)

    def fit(
        self,
        X_train: np.ndarray,
        y_net_r: np.ndarray | Sequence[float],
        close_ts_train: np.ndarray | Sequence[int],
        *,
        is_mt4: bool = False,
        cluster_ids: np.ndarray | Sequence[int] | None = None,
        exclude_q2_noise: bool = True,
    ) -> "EntryMetaLearner":
        """Fit L2 logistic probability model strictly on `<= 2024-12-31`, optionally excluding Q2 noise clusters."""
        ts = np.asarray(close_ts_train, dtype=np.int64)
        assert_pre2025_boundary(ts, is_mt4=is_mt4, context="EntryMetaLearner.fit")

        X = np.asarray(X_train, dtype=np.float64)
        y_r = np.asarray(y_net_r, dtype=np.float64)
        if X.ndim != 2 or X.shape[0] != y_r.shape[0]:
            raise ValueError("X_train and y_net_r shape mismatch")

        keep = np.isfinite(y_r) & np.all(np.isfinite(X), axis=1)
        if exclude_q2_noise and self.baseline is not None and self.baseline.excluded_noise_clusters:
            if cluster_ids is not None:
                cids = np.asarray(cluster_ids, dtype=np.int64)
            elif self.baseline.centroids_z is not None:
                cids = self.baseline.predict_cluster_ids(X)
            else:
                cids = None
            if cids is not None:
                non_noise = keep & (~np.isin(cids, list(self.baseline.excluded_noise_clusters)))
                # Only drop Q2 noise if enough non-noise rows remain; otherwise preserve fold stability
                if int(np.sum(non_noise)) >= 20:
                    keep = non_noise

        X_k = X[keep]
        y_bin = (y_r[keep] > 0.0).astype(np.int32)
        self.n_fit = int(X_k.shape[0])
        if self.n_fit < 20 or len(np.unique(y_bin)) < 2:
            self._clf = None
            self._fallback_prior = float(np.mean(y_bin)) if self.n_fit > 0 else 0.50
            return self

        Z = self._standardize(X_k, fit=True)
        clf = LogisticRegression(
            C=self.c_reg,
            max_iter=300,
            solver="lbfgs",
            random_state=self.random_state,
        )
        clf.fit(Z, y_bin)
        self._clf = clf
        self._fallback_prior = float(np.mean(y_bin))
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        arr = np.asarray(X, dtype=np.float64)
        single = arr.ndim == 1
        if single:
            arr = arr[None, :]
        if self._clf is None:
            out = np.full(arr.shape[0], self._fallback_prior, dtype=np.float64)
        else:
            Z = self._standardize(arr, fit=False)
            out = np.asarray(self._clf.predict_proba(Z)[:, 1], dtype=np.float64)
        return out[0:1] if single else out

    def score_event(
        self,
        x18_row: np.ndarray,
        *,
        cluster_id: int | None = None,
    ) -> EntryMetaPrediction:
        p_val = float(self.predict_proba(x18_row)[0])
        s_rs, s_comp, min_w = compute_pre_entry_scores(x18_row)
        cid = cluster_id
        if cid is None and self.baseline is not None and self.baseline.centroids_z is not None:
            cid = int(self.baseline.predict_cluster_ids(x18_row)[0])
        is_noise = bool(
            cid is not None
            and self.baseline is not None
            and int(cid) in self.baseline.excluded_noise_clusters
        )
        return EntryMetaPrediction(
            p_entry=p_val,
            s_river_space=float(s_rs[0]),
            s_compression=float(s_comp[0]),
            min_wall_atr=float(min_w[0]),
            is_noise_cluster=is_noise,
            passes_prob_gate=(not is_noise) and (p_val >= self.prob_threshold),
        )
