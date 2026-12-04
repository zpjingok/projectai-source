"""Discrete-time competing-risks model, algebraic symmetric double-gate scorer,
dual-track PK (Track A continuous math vs Track B distilled tree rules),
honest quantile diagnostic layer, volatility-residual baseline, and Meta-Labeling.

Strictly implements v5.2 patches:
- Patch-1a (Symmetric Double Gate): Long iff g(x) > tau_abs (>= 0) AND g(x) - g(R(x)) > tau_diff;
  Short iff g(R(x)) > tau_abs AND g(R(x)) - g(x) > tau_diff. Prevents "lesser of two evils"
  entries in high-chop zones while maintaining 100% algebraic mirror symmetry.
- Patch-1b (Person-Period Unit Episode Weighting): Each expanded step row receives weight
  `uniqueness_weight / event_step` so every episode sums to unit weight (eliminates 12x
  dead-water gradient inflation). Includes free step intercepts + early (k<=4) vs late (k>4)
  interaction to break proportional hazards without 12x parameter explosion.
- Uses scikit-learn HistGradientBoosting (zero external libomp dependency on macOS arm64)
  and L2 LogisticRegression backends, with strong regularization caps.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.tree import DecisionTreeRegressor, export_text

EPS = 1e-12


def _expand_person_period(
    X: np.ndarray,
    event_code: np.ndarray,
    event_step: np.ndarray,
    episode_weights: np.ndarray,
    max_horizon: int,
    early_cutoff: int = 4,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Expand episodes into discrete-time person-period rows with Patch-1 unit-episode weights.

    For episode `i` lasting `K_i = event_step[i]` steps:
    - Generates `K_i` rows for `s = 1..K_i`.
    - Label `y_row`: 0 (continue/censored), 1 (TP at s==K_i), 2 (SL at s==K_i).
    - Weight `w_row`: `episode_weights[i] / K_i` so sum(w_row for episode i) == episode_weights[i].
    - Appends step one-hot encoding (`max_horizon` dims) + `is_late` (`s > early_cutoff`) indicator.
    """
    n_ep, n_feat = X.shape
    steps_int = np.clip(event_step.astype(np.int64), 1, max_horizon)
    total_rows = int(np.sum(steps_int))
    if total_rows == 0:
        return (
            np.empty((0, n_feat + max_horizon + 1), dtype=np.float64),
            np.empty(0, dtype=np.int8),
            np.empty(0, dtype=np.float64),
        )

    X_exp = np.zeros((total_rows, n_feat + max_horizon + 1), dtype=np.float64)
    y_exp = np.zeros(total_rows, dtype=np.int8)
    w_exp = np.zeros(total_rows, dtype=np.float64)

    pos = 0
    for i in range(n_ep):
        k_i = int(steps_int[i])
        w_per_step = float(episode_weights[i]) / float(k_i)
        end = pos + k_i
        X_exp[pos:end, :n_feat] = X[i]
        # Free step baseline intercept one-hot + early/late regime flag
        for s in range(k_i):
            X_exp[pos + s, n_feat + s] = 1.0
            if (s + 1) > early_cutoff:
                X_exp[pos + s, n_feat + max_horizon] = 1.0
        w_exp[pos:end] = w_per_step
        ec = int(event_code[i])
        if ec == 1:
            y_exp[end - 1] = 1
        elif ec == -1:
            y_exp[end - 1] = 2
        pos = end

    return X_exp, y_exp, w_exp


@dataclass
class CIFPrediction:
    """Cumulative incidence curves across all steps 1..max_horizon."""

    f_plus: np.ndarray          # shape (N, max_horizon): P(TP first within <= h)
    f_minus: np.ndarray         # shape (N, max_horizon): P(SL first within <= h)
    survival: np.ndarray        # shape (N, max_horizon): P(still alive after h)
    p_move: np.ndarray          # shape (N, max_horizon): f_plus + f_minus
    p_dir_given_move: np.ndarray  # shape (N, max_horizon): f_plus / (f_plus + f_minus)

    def expected_edge_at(
        self,
        horizon: int,
        tp_mult: float,
        sl_mult: float,
        cost_sigma: float | np.ndarray = 0.0,
    ) -> np.ndarray:
        """Expected barrier payoff at `horizon` (1-indexed) minus friction."""
        idx = horizon - 1
        return tp_mult * self.f_plus[:, idx] - sl_mult * self.f_minus[:, idx] - cost_sigma


class DiscreteCompetingRisksModel:
    """Discrete-time competing-risks model sharing one hazard curve across H in (3, 5, 8, 12)."""

    def __init__(
        self,
        *,
        backend: str = "hgb",
        max_horizon: int = 12,
        early_cutoff: int = 4,
        max_depth: int = 3,
        min_samples_leaf_frac: float = 0.02,
        l2_reg: float = 5.0,
        learning_rate: float = 0.05,
        max_iter: int = 120,
        random_state: int = 42,
    ) -> None:
        if backend not in ("hgb", "logistic"):
            raise ValueError("backend must be 'hgb' or 'logistic'")
        self.backend = backend
        self.max_horizon = int(max_horizon)
        self.early_cutoff = int(early_cutoff)
        self.max_depth = int(max_depth)
        self.min_samples_leaf_frac = float(min_samples_leaf_frac)
        self.l2_reg = float(l2_reg)
        self.learning_rate = float(learning_rate)
        self.max_iter = int(max_iter)
        self.random_state = int(random_state)
        self.model_: Any = None
        self.classes_: np.ndarray = np.array([0, 1, 2], dtype=np.int8)
        self.n_features_: int = 0

    def _augment_linear_interactions(self, X_exp: np.ndarray) -> np.ndarray:
        """For logistic backend, add early/late interaction with input features (breaks PH)."""
        if self.backend != "logistic":
            return X_exp
        n_f = self.n_features_
        is_late = X_exp[:, -1:]
        return np.hstack([X_exp, X_exp[:, :n_f] * is_late])

    def fit(
        self,
        X: np.ndarray,
        event_code: np.ndarray,
        event_step: np.ndarray,
        episode_weights: np.ndarray | None = None,
    ) -> "DiscreteCompetingRisksModel":
        n_ep, n_f = X.shape
        self.n_features_ = n_f
        w = np.ones(n_ep, dtype=np.float64) if episode_weights is None else np.asarray(episode_weights, dtype=np.float64)
        X_exp, y_exp, w_exp = _expand_person_period(
            X, event_code, event_step, w, self.max_horizon, self.early_cutoff
        )
        X_fit = self._augment_linear_interactions(X_exp)

        if self.backend == "hgb":
            min_leaf = max(20, int(round(self.min_samples_leaf_frac * n_ep)))
            clf = HistGradientBoostingClassifier(
                max_depth=self.max_depth,
                max_leaf_nodes=min(8, 2 ** self.max_depth),
                min_samples_leaf=min_leaf,
                l2_regularization=self.l2_reg,
                learning_rate=self.learning_rate,
                max_iter=self.max_iter,
                early_stopping=False,
                random_state=self.random_state,
            )
            clf.fit(X_fit, y_exp, sample_weight=w_exp)
        else:
            clf = LogisticRegression(
                C=1.0 / max(self.l2_reg, 1e-3),
                max_iter=300,
                random_state=self.random_state,
            )
            clf.fit(X_fit, y_exp, sample_weight=w_exp)

        self.model_ = clf
        self.classes_ = np.asarray(clf.classes_, dtype=np.int8)
        return self

    def fit_mirrored(
        self,
        X: np.ndarray,
        parity: np.ndarray,
        long_code: np.ndarray,
        long_step: np.ndarray,
        short_code: np.ndarray,
        short_step: np.ndarray,
        long_weights: np.ndarray | None = None,
        short_weights: np.ndarray | None = None,
    ) -> "DiscreteCompetingRisksModel":
        """Fit single unified model on both long (X) and mirrored short (R(X)) perspectives."""
        X_ref = X * parity.astype(np.float64)
        X_both = np.vstack([X, X_ref])
        code_both = np.concatenate([long_code, short_code])
        step_both = np.concatenate([long_step, short_step])
        wl = np.ones(X.shape[0]) if long_weights is None else long_weights
        ws = np.ones(X.shape[0]) if short_weights is None else short_weights
        w_both = np.concatenate([wl, ws])
        return self.fit(X_both, code_both, step_both, w_both)

    def predict_cif(self, X: np.ndarray) -> CIFPrediction:
        if self.model_ is None:
            raise RuntimeError("Model must be fitted before predict_cif")
        n, n_f = X.shape
        H = self.max_horizon
        h_plus = np.zeros((n, H), dtype=np.float64)
        h_minus = np.zeros((n, H), dtype=np.float64)

        cls_list = list(self.classes_)
        idx_p = cls_list.index(1) if 1 in cls_list else -1
        idx_m = cls_list.index(2) if 2 in cls_list else -1

        base_buf = np.zeros((n, n_f + H + 1), dtype=np.float64)
        base_buf[:, :n_f] = X

        for s in range(H):
            base_buf[:, n_f:] = 0.0
            base_buf[:, n_f + s] = 1.0
            if (s + 1) > self.early_cutoff:
                base_buf[:, n_f + H] = 1.0
            X_step = self._augment_linear_interactions(base_buf)
            probs = self.model_.predict_proba(X_step)
            if idx_p >= 0:
                h_plus[:, s] = probs[:, idx_p]
            if idx_m >= 0:
                h_minus[:, s] = probs[:, idx_m]

        f_plus = np.zeros((n, H), dtype=np.float64)
        f_minus = np.zeros((n, H), dtype=np.float64)
        surv = np.zeros((n, H), dtype=np.float64)

        s_prev = np.ones(n, dtype=np.float64)
        cum_p = np.zeros(n, dtype=np.float64)
        cum_m = np.zeros(n, dtype=np.float64)
        for s in range(H):
            # Guard numerical sum <= 1
            hp = np.clip(h_plus[:, s], 0.0, 1.0)
            hm = np.clip(h_minus[:, s], 0.0, 1.0)
            tot = hp + hm
            scale = np.where(tot > 1.0, 1.0 / np.maximum(tot, EPS), 1.0)
            hp = hp * scale
            hm = hm * scale

            cum_p = cum_p + s_prev * hp
            cum_m = cum_m + s_prev * hm
            s_prev = np.maximum(0.0, s_prev * (1.0 - hp - hm))

            f_plus[:, s] = cum_p
            f_minus[:, s] = cum_m
            surv[:, s] = s_prev

        p_move = f_plus + f_minus
        p_dir = np.where(p_move > EPS, f_plus / np.maximum(p_move, EPS), 0.5)
        return CIFPrediction(
            f_plus=f_plus,
            f_minus=f_minus,
            survival=surv,
            p_move=p_move,
            p_dir_given_move=p_dir,
        )


# ---------------------------------------------------------------------------
# Symmetric Double-Gate Scorer (v5.2 Patch-1a: Prevents "Lesser of Two Evils")
# ---------------------------------------------------------------------------

@dataclass
class SymmetricDoubleGateDecision:
    g_long: np.ndarray     # g(x)
    g_short: np.ndarray    # g(R(x))
    s_sym: np.ndarray      # g(x) - g(R(x)), exact antisymmetric
    signal: np.ndarray     # int8: +1 long, -1 short, 0 flat


def apply_symmetric_double_gate(
    g_long: np.ndarray,
    g_short: np.ndarray,
    *,
    tau_abs: float = 0.0,
    tau_diff: float = 0.05,
) -> SymmetricDoubleGateDecision:
    """Enforce Patch-1a symmetric double gate:
    Long  iff g(x) > tau_abs AND g(x) - g(R(x)) > tau_diff
    Short iff g(R(x)) > tau_abs AND g(R(x)) - g(x) > tau_diff

    When both g(x) <= tau_abs and g(R(x)) <= tau_abs (negative-expectation chop zone),
    strictly outputs 0 (flat), while remaining 100% invariant under exact reflection.
    """
    if tau_abs < 0.0:
        raise ValueError("tau_abs must be >= 0.0 to prevent negative-expectation entries")
    gl = np.asarray(g_long, dtype=np.float64)
    gs = np.asarray(g_short, dtype=np.float64)
    diff = gl - gs
    sig = np.zeros(gl.shape[0], dtype=np.int8)
    long_cond = (gl > tau_abs) & (diff > tau_diff)
    short_cond = (gs > tau_abs) & ((-diff) > tau_diff)
    sig[long_cond] = 1
    sig[short_cond] = -1
    return SymmetricDoubleGateDecision(g_long=gl, g_short=gs, s_sym=diff, signal=sig)


def calibrate_double_gate_thresholds(
    g_long: np.ndarray,
    g_short: np.ndarray,
    *,
    target_coverage: float = 0.10,
    min_tau_abs: float = 0.0,
) -> tuple[float, float]:
    """Select `(tau_abs, tau_diff)` strictly inside train/val fold to match target coverage."""
    abs_diff = np.abs(g_long - g_short)
    max_side = np.maximum(g_long, g_short)
    eligible = abs_diff[max_side > min_tau_abs]
    if eligible.size == 0:
        return min_tau_abs, float("inf")
    q = max(0.0, min(1.0, 1.0 - target_coverage))
    tau_diff = float(np.quantile(eligible, q))
    return float(min_tau_abs), max(0.0, tau_diff)


# ---------------------------------------------------------------------------
# Track B: Distilled Shallow Tree Rules (Human-Auditable Competitor)
# ---------------------------------------------------------------------------

class DistilledRuleTreeScorer:
    """Track B competitor: single shallow decision tree (max_depth <= 3) trained to mimic Track A."""

    def __init__(
        self,
        *,
        max_depth: int = 3,
        min_samples_leaf_frac: float = 0.03,
        random_state: int = 42,
    ) -> None:
        self.max_depth = int(max_depth)
        self.min_samples_leaf_frac = float(min_samples_leaf_frac)
        self.random_state = int(random_state)
        self.tree_: DecisionTreeRegressor | None = None
        self.feature_names_: list[str] = []

    def fit(
        self,
        X: np.ndarray,
        target_score: np.ndarray,
        feature_names: Sequence[str],
        sample_weight: np.ndarray | None = None,
    ) -> "DistilledRuleTreeScorer":
        min_leaf = max(25, int(round(self.min_samples_leaf_frac * X.shape[0])))
        self.feature_names_ = list(feature_names)
        self.tree_ = DecisionTreeRegressor(
            max_depth=self.max_depth,
            min_samples_leaf=min_leaf,
            random_state=self.random_state,
        )
        self.tree_.fit(X, target_score, sample_weight=sample_weight)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self.tree_ is None:
            raise RuntimeError("DistilledRuleTreeScorer not fitted")
        return self.tree_.predict(X)

    def export_rules_text(self) -> str:
        if self.tree_ is None:
            return ""
        return export_text(self.tree_, feature_names=self.feature_names_, decimals=3)


# ---------------------------------------------------------------------------
# Competitor 1: Fixed-Horizon 3-Class Classifier
# ---------------------------------------------------------------------------

class FixedHorizonThreeClassModel:
    """Direct benchmark for DiscreteCompetingRisksModel at a single fixed horizon."""

    def __init__(
        self,
        *,
        max_depth: int = 3,
        min_samples_leaf_frac: float = 0.02,
        l2_reg: float = 5.0,
        max_iter: int = 100,
        random_state: int = 42,
    ) -> None:
        self.max_depth = max_depth
        self.min_samples_leaf_frac = min_samples_leaf_frac
        self.l2_reg = l2_reg
        self.max_iter = max_iter
        self.random_state = random_state
        self.clf_: HistGradientBoostingClassifier | None = None
        self.classes_: np.ndarray = np.array([-1, 0, 1], dtype=np.int8)

    def fit(
        self,
        X: np.ndarray,
        event_code_at_h: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "FixedHorizonThreeClassModel":
        min_leaf = max(20, int(round(self.min_samples_leaf_frac * X.shape[0])))
        self.clf_ = HistGradientBoostingClassifier(
            max_depth=self.max_depth,
            max_leaf_nodes=min(8, 2 ** self.max_depth),
            min_samples_leaf=min_leaf,
            l2_regularization=self.l2_reg,
            max_iter=self.max_iter,
            early_stopping=False,
            random_state=self.random_state,
        )
        self.clf_.fit(X, event_code_at_h, sample_weight=sample_weight)
        self.classes_ = np.asarray(self.clf_.classes_, dtype=np.int8)
        return self

    def predict_probs(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if self.clf_ is None:
            raise RuntimeError("FixedHorizonThreeClassModel not fitted")
        probs = self.clf_.predict_proba(X)
        cls_list = list(self.classes_)
        p_plus = probs[:, cls_list.index(1)] if 1 in cls_list else np.zeros(X.shape[0])
        p_minus = probs[:, cls_list.index(-1)] if -1 in cls_list else np.zeros(X.shape[0])
        return p_plus, p_minus


# ---------------------------------------------------------------------------
# Honest Quantile Diagnostic Layer & Volatility-Only Residual Baseline
# ---------------------------------------------------------------------------

class QuantileHonestyLayer:
    """Predicts median/lower-median MFE & upper-median MAE to expose pure-volatility artifacts."""

    def __init__(
        self,
        *,
        q_mfe: float = 0.50,
        q_mae: float = 0.50,
        max_depth: int = 3,
        l2_reg: float = 5.0,
        max_iter: int = 100,
        random_state: int = 42,
    ) -> None:
        self.q_mfe = q_mfe
        self.q_mae = q_mae
        self.max_depth = max_depth
        self.l2_reg = l2_reg
        self.max_iter = max_iter
        self.random_state = random_state
        self.reg_mfe_: HistGradientBoostingRegressor | None = None
        self.reg_mae_: HistGradientBoostingRegressor | None = None

    def fit(
        self,
        X: np.ndarray,
        mfe: np.ndarray,
        mae: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "QuantileHonestyLayer":
        min_leaf = max(20, int(round(0.02 * X.shape[0])))
        self.reg_mfe_ = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=self.q_mfe,
            max_depth=self.max_depth,
            min_samples_leaf=min_leaf,
            l2_regularization=self.l2_reg,
            max_iter=self.max_iter,
            early_stopping=False,
            random_state=self.random_state,
        ).fit(X, mfe, sample_weight=sample_weight)
        self.reg_mae_ = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=self.q_mae,
            max_depth=self.max_depth,
            min_samples_leaf=min_leaf,
            l2_regularization=self.l2_reg,
            max_iter=self.max_iter,
            early_stopping=False,
            random_state=self.random_state,
        ).fit(X, mae, sample_weight=sample_weight)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if self.reg_mfe_ is None or self.reg_mae_ is None:
            raise RuntimeError("QuantileHonestyLayer not fitted")
        return self.reg_mfe_.predict(X), self.reg_mae_.predict(X)


class VolatilityOnlyBaseline:
    """Grok Fix-2: predicts expected barrier payoff / move probability using ONLY even volatility features."""

    def __init__(self, alpha: float = 10.0) -> None:
        self.alpha = alpha
        self.vol_col_indices_: list[int] = []
        self.reg_: Ridge | None = None

    def fit(
        self,
        X: np.ndarray,
        feature_names: Sequence[str],
        target_y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "VolatilityOnlyBaseline":
        self.vol_col_indices_ = [
            i
            for i, name in enumerate(feature_names)
            if any(k in name for k in ("vol_ratio", "bar_amp", "amp_expand", "ma_band_width", "ma_band_compress"))
        ]
        if not self.vol_col_indices_:
            self.vol_col_indices_ = [0]
        self.reg_ = Ridge(alpha=self.alpha)
        self.reg_.fit(X[:, self.vol_col_indices_], target_y, sample_weight=sample_weight)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self.reg_ is None:
            raise RuntimeError("VolatilityOnlyBaseline not fitted")
        return self.reg_.predict(X[:, self.vol_col_indices_])


class MetaLabelingFilter:
    """Meta-Labeling on an existing primary signal pool: predicts conditional success probability
    so we can test whether dropping bottom-decile candidates improves net expectancy over
    'take all' and 'random drop same fraction'.
    """

    def __init__(self, c_reg: float = 0.2, random_state: int = 42) -> None:
        self.c_reg = c_reg
        self.random_state = random_state
        self.clf_: LogisticRegression | None = None

    def fit(
        self,
        X_candidates: np.ndarray,
        y_binary_win: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "MetaLabelingFilter":
        self.clf_ = LogisticRegression(C=self.c_reg, max_iter=300, random_state=self.random_state)
        self.clf_.fit(X_candidates, y_binary_win.astype(np.int8), sample_weight=sample_weight)
        return self

    def predict_prob(self, X_candidates: np.ndarray) -> np.ndarray:
        if self.clf_ is None:
            raise RuntimeError("MetaLabelingFilter not fitted")
        return self.clf_.predict_proba(X_candidates)[:, 1]
