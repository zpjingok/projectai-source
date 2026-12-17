"""Component 4: Volatility baselines V0/V1, training-fold-only spline knots & proxy negative controls,
pure-Python deterministic weighted L2 logistic / Ridge regression, and shallow tree control adapter (P1-05).

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from contracts import (
    ContractViolationError,
    LeakageViolationError,
    SchemaViolationError,
    canonical_hash,
    is_finite_number,
    validate_world_feature_names,
)

BASELINE_CONTRACT_R2 = "R2_VOL"
BASELINE_CONTRACT_WORLD = "WORLD_VOL"
VALID_BASELINE_CONTRACTS = frozenset({BASELINE_CONTRACT_R2, BASELINE_CONTRACT_WORLD})
DEFAULT_TF_CATEGORIES = ("30m", "60m", "240m")
DEFAULT_SPLINE_QUANTILES = (0.20, 0.40, 0.60, 0.80)


@dataclass(frozen=True)
class ModelRow:
    event_id: str
    year: int
    symbol: str
    tf: str
    wave_id: str
    overlap_group_id: str
    b: float
    q: float
    weight: float
    cand_features: Dict[str, float]
    y: Optional[int] = None
    fold_role: str = "UNASSIGNED"
    native_stop_geom: Optional[float] = None
    native_friction_ratio: Optional[float] = None


def _weighted_quantile(values: Sequence[float], weights: Sequence[float], q: float) -> float:
    pairs = sorted(zip(values, weights), key=lambda x: x[0])
    total_w = math.fsum(w for _, w in pairs)
    if total_w <= 0.0:
        raise SchemaViolationError("NONPOSITIVE_TOTAL_WEIGHT", "Total weight must be > 0.")
    target = q * total_w
    acc = 0.0
    for val, w in pairs:
        acc += w
        if acc >= target:
            return float(val)
    return float(pairs[-1][0])


def _dedup_knots(knots: Sequence[float], eps: float = 1e-12) -> Tuple[Tuple[float, ...], int]:
    kept: List[float] = []
    removed = 0
    for k in sorted(knots):
        if not kept or abs(k - kept[-1]) > eps:
            kept.append(float(k))
        else:
            removed += 1
    return tuple(kept), removed


def _solve_linear_system(a_mat: List[List[float]], b_vec: List[float]) -> List[float]:
    """Deterministic Gaussian elimination with partial pivoting for small p x p float64 systems."""
    n = len(b_vec)
    A = [row[:] + [b_vec[i]] for i, row in enumerate(a_mat)]
    for col in range(n):
        pivot_row = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[pivot_row][col]) < 1e-14:
            # Tiny deterministic diagonal jitter fallback for singular column
            A[col][col] += 1e-10
            pivot_row = col
        if pivot_row != col:
            A[col], A[pivot_row] = A[pivot_row], A[col]
        piv = A[col][col]
        for j in range(col, n + 1):
            A[col][j] /= piv
        for r in range(n):
            if r == col:
                continue
            factor = A[r][col]
            if factor == 0.0:
                continue
            for j in range(col, n + 1):
                A[r][j] -= factor * A[col][j]
    return [A[i][n] for i in range(n)]


def sigmoid(z: float) -> float:
    if z >= 0.0:
        ez = math.exp(-min(z, 500.0))
        return 1.0 / (1.0 + ez)
    ez = math.exp(max(z, -500.0))
    return ez / (1.0 + ez)


def weighted_brier(y: Sequence[int], probs: Sequence[float], weights: Sequence[float]) -> float:
    if not y:
        raise SchemaViolationError("EMPTY_BRIER_INPUT", "Empty inputs to weighted_brier.")
    w_sum = math.fsum(weights)
    if w_sum <= 0.0:
        raise SchemaViolationError("NONPOSITIVE_WEIGHT_SUM", "Sum of weights must be > 0.")
    return math.fsum(w * ((float(yi) - float(pi)) ** 2) for yi, pi, w in zip(y, probs, weights)) / w_sum


def weighted_auc(y: Sequence[int], scores: Sequence[float], weights: Sequence[float]) -> Optional[float]:
    """Exact tie-aware weighted ROC-AUC. Returns None if only one class is present."""
    pos_w = math.fsum(w for yi, w in zip(y, weights) if yi == 1)
    neg_w = math.fsum(w for yi, w in zip(y, weights) if yi == 0)
    if pos_w <= 0.0 or neg_w <= 0.0:
        return None
    items = sorted(zip(scores, y, weights), key=lambda x: x[0])
    cum_neg_below = 0.0
    concordant = 0.0
    n = len(items)
    i = 0
    while i < n:
        j = i
        tie_pos_w = 0.0
        tie_neg_w = 0.0
        s_val = items[i][0]
        while j < n and items[j][0] == s_val:
            if items[j][1] == 1:
                tie_pos_w += items[j][2]
            else:
                tie_neg_w += items[j][2]
            j += 1
        concordant += tie_pos_w * (cum_neg_below + 0.5 * tie_neg_w)
        cum_neg_below += tie_neg_w
        i = j
    return concordant / (pos_w * neg_w)


def weighted_corr(x: Sequence[float], y: Sequence[float], w: Sequence[float]) -> float:
    w_sum = math.fsum(w)
    if w_sum <= 0.0:
        return 0.0
    mx = math.fsum(wi * xi for xi, wi in zip(x, w)) / w_sum
    my = math.fsum(wi * yi for yi, wi in zip(y, w)) / w_sum
    cov = math.fsum(wi * (xi - mx) * (yi - my) for xi, yi, wi in zip(x, y, w))
    vx = math.fsum(wi * ((xi - mx) ** 2) for xi, wi in zip(x, w))
    vy = math.fsum(wi * ((yi - my) ** 2) for yi, wi in zip(y, w))
    denom = math.sqrt(vx * vy)
    if denom <= 1e-15:
        return 0.0
    return cov / denom


@dataclass
class FrozenLogisticModel:
    feature_names: Tuple[str, ...]
    weights: Tuple[float, ...]  # weights[0] is intercept; weights[1:] correspond to feature_names
    c_reg: float
    fit_fold: str
    contract_name: str
    converged: bool
    n_iter: int

    def predict_proba(self, x_rows: Sequence[Sequence[float]], forbid_extra_obj: Any = None) -> List[float]:
        """Score frozen model on feature matrix ONLY; physically refuses label/account objects."""
        if forbid_extra_obj is not None:
            raise LeakageViolationError(
                "SCORE_FORBIDS_EXTRA_OBJECTS",
                "FrozenLogisticModel.predict_proba refuses label or account objects.",
            )
        b0 = self.weights[0]
        w = self.weights[1:]
        p_dim = len(w)
        out: List[float] = []
        for row in x_rows:
            if len(row) != p_dim:
                raise SchemaViolationError("FEATURE_DIM_MISMATCH", f"Expected {p_dim} features, got {len(row)}.")
            z = b0 + math.fsum(wi * float(xi) for wi, xi in zip(w, row))
            out.append(sigmoid(z))
        return out


def fit_weighted_l2_logistic(
    x_rows: Sequence[Sequence[float]],
    y: Sequence[int],
    sample_weights: Sequence[float],
    c_reg: float,
    feature_names: Sequence[str],
    fit_fold: str,
    contract_name: str,
    max_iter: int = 25,
    tol: float = 1e-9,
) -> FrozenLogisticModel:
    """Deterministic damped Newton-IRLS L2 logistic regression (unpenalized intercept).

    Objective: sum_i w_i * log(1 + exp(-y_signed_i * (b0 + w^T x_i))) + (1/(2*C)) * ||w||^2.
    """
    n = len(x_rows)
    if n == 0:
        raise SchemaViolationError("EMPTY_TRAIN_SET", "Cannot fit logistic model on empty dataset.")
    p = len(x_rows[0])
    lam = 1.0 / max(float(c_reg), 1e-9)
    # Normalize weights so total sum = n (keeps L2 penalty invariant to wave-weight scaling vs sample count)
    raw_w_sum = math.fsum(sample_weights)
    if raw_w_sum <= 0.0:
        raise SchemaViolationError("NONPOSITIVE_WEIGHTS", "Training weights must sum > 0.")
    w_norm = [float(wi) * (n / raw_w_sum) for wi in sample_weights]

    # Prepend constant 1.0 for intercept
    X_aug = [[1.0] + [float(v) for v in row] for row in x_rows]
    dim = p + 1
    beta = [0.0] * dim

    # Initialize intercept to weighted log-odds
    pos_rate = math.fsum(wi * float(yi) for wi, yi in zip(w_norm, y)) / n
    pos_rate = min(max(pos_rate, 1e-6), 1.0 - 1e-6)
    beta[0] = math.log(pos_rate / (1.0 - pos_rate))

    def _loss(b_vec: Sequence[float]) -> float:
        data_loss = 0.0
        for row, yi, wi in zip(X_aug, y, w_norm):
            z = math.fsum(bj * xj for bj, xj in zip(b_vec, row))
            # log(1 + exp(z)) - y*z numerically stable
            if z > 0.0:
                ll = z + math.log1p(math.exp(-z)) - float(yi) * z
            else:
                ll = math.log1p(math.exp(z)) - float(yi) * z
            data_loss += wi * ll
        reg_loss = 0.5 * lam * math.fsum(bj * bj for bj in b_vec[1:])
        return data_loss + reg_loss

    converged = False
    n_iter = 0
    cur_loss = _loss(beta)

    for it in range(1, max_iter + 1):
        n_iter = it
        grad = [0.0] * dim
        hess = [[0.0] * dim for _ in range(dim)]
        for row, yi, wi in zip(X_aug, y, w_norm):
            z = math.fsum(bj * xj for bj, xj in zip(beta, row))
            prob = sigmoid(z)
            diff = wi * (prob - float(yi))
            h_wt = wi * max(prob * (1.0 - prob), 1e-9)
            for j in range(dim):
                xj = row[j]
                grad[j] += diff * xj
                hx = h_wt * xj
                for k in range(j, dim):
                    hess[j][k] += hx * row[k]
        for j in range(dim):
            for k in range(j):
                hess[j][k] = hess[k][j]
        # L2 penalty on non-intercept entries
        hess[0][0] += 1e-8
        for j in range(1, dim):
            grad[j] += lam * beta[j]
            hess[j][j] += lam

        step = _solve_linear_system(hess, [-g for g in grad])
        max_step = max(abs(s) for s in step)

        # Backtracking line search for guaranteed monotone convergence
        alpha = 1.0
        accepted = False
        while alpha >= 1e-4:
            cand = [bj + alpha * sj for bj, sj in zip(beta, step)]
            cand_loss = _loss(cand)
            if cand_loss <= cur_loss + 1e-12:
                beta = cand
                cur_loss = cand_loss
                accepted = True
                break
            alpha *= 0.5
        if not accepted or max_step * alpha < tol:
            converged = True
            break

    return FrozenLogisticModel(
        feature_names=tuple(feature_names),
        weights=tuple(beta),
        c_reg=float(c_reg),
        fit_fold=fit_fold,
        contract_name=contract_name,
        converged=converged,
        n_iter=n_iter,
    )


def fit_weighted_ridge_residualizer(
    design_x: Sequence[Sequence[float]],
    target_col: Sequence[float],
    sample_weights: Sequence[float],
    alpha: float = 1.0,
) -> Tuple[float, List[float]]:
    """Fit weighted Ridge regression target_col ~ 1 + design_x strictly on training fold."""
    n = len(design_x)
    p = len(design_x[0])
    dim = p + 1
    w_sum = math.fsum(sample_weights)
    w_norm = [float(wi) * (n / w_sum) for wi in sample_weights]
    xtx = [[0.0] * dim for _ in range(dim)]
    xty = [0.0] * dim
    for row, yi, wi in zip(design_x, target_col, w_norm):
        aug = [1.0] + [float(v) for v in row]
        for j in range(dim):
            xty[j] += wi * aug[j] * float(yi)
            wxj = wi * aug[j]
            for k in range(j, dim):
                xtx[j][k] += wxj * aug[k]
    for j in range(dim):
        for k in range(j):
            xtx[j][k] = xtx[k][j]
    xtx[0][0] += 1e-8
    for j in range(1, dim):
        xtx[j][j] += float(alpha)
    coef = _solve_linear_system(xtx, xty)
    return coef[0], coef[1:]


def apply_ridge_residual(
    design_x: Sequence[Sequence[float]],
    target_col: Sequence[float],
    intercept: float,
    coefs: Sequence[float],
) -> List[float]:
    return [
        float(yi) - (intercept + math.fsum(cj * float(xj) for cj, xj in zip(coefs, row)))
        for row, yi in zip(design_x, target_col)
    ]


@dataclass
class VolBaselineTransform:
    """Training-fold-only fitted preprocessor for V0, V1, V1_spline, and proxy negative controls."""

    contract: str
    fit_fold: str
    outer_val_year: int
    tf_categories: Tuple[str, ...] = DEFAULT_TF_CATEGORIES
    mean_b: float = 0.0
    std_b: float = 1.0
    mean_q: float = 0.0
    std_q: float = 1.0
    knots_b: Tuple[float, ...] = ()
    knots_q: Tuple[float, ...] = ()
    knots_b_dedup_removed: int = 0
    knots_q_dedup_removed: int = 0
    q_p20: float = 0.0
    q_p80: float = 0.0
    train_n: int = 0
    fitted: bool = False
    cand_means: Dict[str, float] = field(default_factory=dict)
    cand_stds: Dict[str, float] = field(default_factory=dict)

    def fit(self, train_rows: Sequence[ModelRow], cand_col_names: Sequence[str] = ()) -> "VolBaselineTransform":
        if self.contract not in VALID_BASELINE_CONTRACTS:
            raise SchemaViolationError("INVALID_BASELINE_CONTRACT", f"Unknown contract={self.contract}")
        if not train_rows:
            raise SchemaViolationError("EMPTY_TRAIN_ROWS", "Cannot fit VolBaselineTransform on empty rows.")
        validate_world_feature_names(cand_col_names)

        # Hard leakage guard: refuse ANY validation-year or non-TRAIN row in fit!
        for r in train_rows:
            if r.year >= self.outer_val_year or r.fold_role == "VAL":
                raise LeakageViolationError(
                    "VALIDATION_ROW_IN_FIT",
                    f"Event {r.event_id} (year={r.year}, role={r.fold_role}) leaked into fit for outer_val_year={self.outer_val_year}.",
                    {"event_id": r.event_id, "year": r.year, "outer_val_year": self.outer_val_year},
                )
            if self.contract == BASELINE_CONTRACT_WORLD and (
                r.native_stop_geom is not None or r.native_friction_ratio is not None
            ):
                raise ContractViolationError(
                    "WORLD_BASELINE_FORBIDS_STRATEGY_STOP",
                    f"Pure WORLD baseline forbids native stop/friction fields on event {r.event_id}.",
                )

        ws = [float(r.weight) for r in train_rows]
        w_sum = math.fsum(ws)
        bs = [float(r.b) for r in train_rows]
        qs = [float(r.q) for r in train_rows]

        self.mean_b = math.fsum(w * v for w, v in zip(ws, bs)) / w_sum
        self.mean_q = math.fsum(w * v for w, v in zip(ws, qs)) / w_sum
        var_b = math.fsum(w * ((v - self.mean_b) ** 2) for w, v in zip(ws, bs)) / w_sum
        var_q = math.fsum(w * ((v - self.mean_q) ** 2) for w, v in zip(ws, qs)) / w_sum
        self.std_b = math.sqrt(var_b) if var_b > 1e-12 else 1.0
        self.std_q = math.sqrt(var_q) if var_q > 1e-12 else 1.0

        b_std_vals = [(v - self.mean_b) / self.std_b for v in bs]
        q_std_vals = [(v - self.mean_q) / self.std_q for v in qs]

        raw_kb = [_weighted_quantile(b_std_vals, ws, qq) for qq in DEFAULT_SPLINE_QUANTILES]
        raw_kq = [_weighted_quantile(q_std_vals, ws, qq) for qq in DEFAULT_SPLINE_QUANTILES]
        self.knots_b, self.knots_b_dedup_removed = _dedup_knots(raw_kb)
        self.knots_q, self.knots_q_dedup_removed = _dedup_knots(raw_kq)

        self.q_p20 = _weighted_quantile(qs, ws, 0.20)
        self.q_p80 = _weighted_quantile(qs, ws, 0.80)

        self.cand_means = {}
        self.cand_stds = {}
        for col in cand_col_names:
            vals = [float(r.cand_features[col]) for r in train_rows]
            mc = math.fsum(w * v for w, v in zip(ws, vals)) / w_sum
            vc = math.fsum(w * ((v - mc) ** 2) for w, v in zip(ws, vals)) / w_sum
            self.cand_means[col] = mc
            self.cand_stds[col] = math.sqrt(vc) if vc > 1e-12 else 1.0

        self.train_n = len(train_rows)
        self.fitted = True
        return self

    def _tf_dummies(self, tf: str) -> List[float]:
        # Omit first TF as reference category to avoid collinearity with intercept
        return [1.0 if tf == cat else 0.0 for cat in self.tf_categories[1:]]

    def transform_v0(self, rows: Sequence[ModelRow]) -> Tuple[List[str], List[List[float]]]:
        if not self.fitted:
            raise SchemaViolationError("TRANSFORM_NOT_FITTED", "Must call fit() before transform.")
        names = [f"tf_{cat}" for cat in self.tf_categories[1:]] + ["b_std", "q_std"]
        mat: List[List[float]] = []
        for r in rows:
            b_s = (float(r.b) - self.mean_b) / self.std_b
            q_s = (float(r.q) - self.mean_q) / self.std_q
            mat.append(self._tf_dummies(r.tf) + [b_s, q_s])
        return names, mat

    def transform_v1(self, rows: Sequence[ModelRow]) -> Tuple[List[str], List[List[float]]]:
        """V1: training-centered/standardized b, q plus b^2, q^2, b*q and TF dummies."""
        base_names, base_mat = self.transform_v0(rows)
        names = base_names + ["b_std_sq", "q_std_sq", "b_std_x_q_std"]
        mat: List[List[float]] = []
        for r, brow in zip(rows, base_mat):
            b_s, q_s = brow[-2], brow[-1]
            mat.append(brow + [b_s * b_s, q_s * q_s, b_s * q_s])
        return names, mat

    def transform_v1_spline(self, rows: Sequence[ModelRow]) -> Tuple[List[str], List[List[float]]]:
        """P1-05 V1_spline: V1 + training-fold 20/40/60/80 quantile hinge knots + TF x b, TF x q, TF x knots."""
        base_names, base_mat = self.transform_v1(rows)
        tf_cats = self.tf_categories[1:]
        extra_names: List[str] = []
        for i in range(len(self.knots_b)):
            extra_names.append(f"hinge_b_{i}")
        for i in range(len(self.knots_q)):
            extra_names.append(f"hinge_q_{i}")
        for cat in tf_cats:
            extra_names.append(f"tf_{cat}_x_b")
            extra_names.append(f"tf_{cat}_x_q")
            for i in range(len(self.knots_q)):
                extra_names.append(f"tf_{cat}_x_hinge_q_{i}")
        names = base_names + extra_names

        mat: List[List[float]] = []
        for r, brow in zip(rows, base_mat):
            tf_d = self._tf_dummies(r.tf)
            b_s = (float(r.b) - self.mean_b) / self.std_b
            q_s = (float(r.q) - self.mean_q) / self.std_q
            hb = [max(0.0, b_s - k) for k in self.knots_b]
            hq = [max(0.0, q_s - k) for k in self.knots_q]
            inter: List[float] = []
            for d_val in tf_d:
                inter.append(d_val * b_s)
                inter.append(d_val * q_s)
                for hqv in hq:
                    inter.append(d_val * hqv)
            mat.append(brow + hb + hq + inter)
        return names, mat

    def transform_proxy_neg_controls(
        self, rows: Sequence[ModelRow], step_q_threshold: float = -0.65
    ) -> Tuple[List[str], List[List[float]]]:
        """P1-05 explicit negative-control volatility proxies: exp(q), q<p20, q>p80, TF*q, TF*threshold."""
        if not self.fitted:
            raise SchemaViolationError("TRANSFORM_NOT_FITTED", "Must call fit() before transform.")
        tf_cats = self.tf_categories[1:]
        names = ["proxy_exp_q", "proxy_q_lt_p20", "proxy_q_gt_p80"]
        for cat in tf_cats:
            names.append(f"proxy_tf_{cat}_x_q")
            names.append(f"proxy_tf_{cat}_x_q_lt_p20")
            names.append(f"proxy_tf_{cat}_x_q_lt_step")
        mat: List[List[float]] = []
        for r in rows:
            q_val = float(r.q)
            exp_q = math.exp(min(max(q_val, -10.0), 10.0))
            lt_p20 = 1.0 if q_val < self.q_p20 else 0.0
            gt_p80 = 1.0 if q_val > self.q_p80 else 0.0
            lt_step = 1.0 if q_val < step_q_threshold else 0.0
            tf_d = self._tf_dummies(r.tf)
            row_vals = [exp_q, lt_p20, gt_p80]
            for d_val in tf_d:
                row_vals.append(d_val * q_val)
                row_vals.append(d_val * lt_p20)
                row_vals.append(d_val * lt_step)
            mat.append(row_vals)
        return names, mat

    def transform_candidates(
        self, rows: Sequence[ModelRow], cand_col_names: Sequence[str]
    ) -> Tuple[List[str], List[List[float]]]:
        if not self.fitted:
            raise SchemaViolationError("TRANSFORM_NOT_FITTED", "Must call fit() before transform.")
        validate_world_feature_names(cand_col_names)
        mat: List[List[float]] = []
        for r in rows:
            mat.append(
                [
                    (float(r.cand_features[c]) - self.cand_means[c]) / self.cand_stds[c]
                    for c in cand_col_names
                ]
            )
        return list(cand_col_names), mat

    def frozen_manifest(self) -> Dict[str, Any]:
        payload = {
            "contract": self.contract,
            "fit_fold": self.fit_fold,
            "outer_val_year": self.outer_val_year,
            "train_n": self.train_n,
            "mean_b": self.mean_b,
            "std_b": self.std_b,
            "mean_q": self.mean_q,
            "std_q": self.std_q,
            "knots_b": list(self.knots_b),
            "knots_q": list(self.knots_q),
            "knots_b_dedup_removed": self.knots_b_dedup_removed,
            "knots_q_dedup_removed": self.knots_q_dedup_removed,
            "q_p20": self.q_p20,
            "q_p80": self.q_p80,
            "cand_cols": sorted(self.cand_means.keys()),
        }
        payload["manifest_hash"] = canonical_hash(payload)
        return payload


def assert_no_outer_baseline_swap(preregistered_primary: str, requested_primary: str) -> None:
    """Enforce P1-05 rule forbidding outer-fold primary baseline substitution."""
    if preregistered_primary != requested_primary:
        raise ContractViolationError(
            "OUTER_FOLD_BASELINE_SWAP_FORBIDDEN",
            f"Cannot swap preregistered primary baseline '{preregistered_primary}' to '{requested_primary}' after viewing outer results.",
            {"preregistered": preregistered_primary, "requested": requested_primary},
        )


@dataclass(frozen=True)
class ShallowTreeConfig:
    """Preset shallow tree control parameters per LC5-RC2 §4.1."""

    max_depth: int = 3
    n_estimators: int = 100
    min_samples_leaf: int = 50
    learning_rate: float = 0.05
    l2_reg: float = 10.0
    seed: int = 17


@dataclass
class _TreeNode:
    is_leaf: bool
    leaf_value: float = 0.0
    feat_idx: int = -1
    threshold: float = 0.0
    left: Optional["_TreeNode"] = None
    right: Optional["_TreeNode"] = None


class ShallowTreeControlAdapter:
    """Deterministic pure-Python gradient-boosted depth-<=3 tree adapter for P1-05 parity checks.

    Verifies exact column & hyperparameter budget parity between V_vol_tree and V_vol_tree + shape.
    """

    def __init__(self, config: ShallowTreeConfig, contract_name: str, fit_fold: str):
        self.config = config
        self.contract_name = contract_name
        self.fit_fold = fit_fold
        self.feature_names: Tuple[str, ...] = ()
        self.init_logit: float = 0.0
        self.trees: List[_TreeNode] = []

    @staticmethod
    def assert_same_budget_parity(base_cfg: ShallowTreeConfig, cand_cfg: ShallowTreeConfig) -> None:
        if base_cfg != cand_cfg:
            raise ContractViolationError(
                "TREE_BUDGET_ASYMMETRY",
                f"Baseline and candidate tree adapters must share identical budget config: {base_cfg} != {cand_cfg}.",
                {"base": base_cfg.__dict__, "cand": cand_cfg.__dict__},
            )

    def _build_tree(
        self,
        x_rows: Sequence[Sequence[float]],
        grads: Sequence[float],
        hess: Sequence[float],
        indices: List[int],
        depth: int,
    ) -> _TreeNode:
        cfg = self.config
        sum_g = math.fsum(grads[i] for i in indices)
        sum_h = math.fsum(hess[i] for i in indices)
        leaf_val = -sum_g / (sum_h + cfg.l2_reg)
        if depth >= cfg.max_depth or len(indices) < 2 * cfg.min_samples_leaf:
            return _TreeNode(is_leaf=True, leaf_value=leaf_val)

        parent_score = (sum_g * sum_g) / (sum_h + cfg.l2_reg)
        best_gain = 1e-12
        best_feat = -1
        best_thr = 0.0
        best_left: List[int] = []
        best_right: List[int] = []
        n_feats = len(x_rows[0])

        for f_idx in range(n_feats):
            vals = sorted(set(x_rows[i][f_idx] for i in indices))
            if len(vals) <= 1:
                continue
            # Use up to 7 deterministic quantile candidate split thresholds for speed
            if len(vals) > 8:
                step = len(vals) / 8.0
                cands = [vals[int(step * k)] for k in range(1, 8)]
            else:
                cands = [0.5 * (vals[k] + vals[k + 1]) for k in range(len(vals) - 1)]
            for thr in cands:
                l_idx = [i for i in indices if x_rows[i][f_idx] <= thr]
                r_idx = [i for i in indices if x_rows[i][f_idx] > thr]
                if len(l_idx) < cfg.min_samples_leaf or len(r_idx) < cfg.min_samples_leaf:
                    continue
                gl = math.fsum(grads[i] for i in l_idx)
                hl = math.fsum(hess[i] for i in l_idx)
                gr = sum_g - gl
                hr = sum_h - hl
                gain = (gl * gl) / (hl + cfg.l2_reg) + (gr * gr) / (hr + cfg.l2_reg) - parent_score
                if gain > best_gain:
                    best_gain = gain
                    best_feat = f_idx
                    best_thr = thr
                    best_left = l_idx
                    best_right = r_idx

        if best_feat == -1:
            return _TreeNode(is_leaf=True, leaf_value=leaf_val)
        return _TreeNode(
            is_leaf=False,
            feat_idx=best_feat,
            threshold=best_thr,
            left=self._build_tree(x_rows, grads, hess, best_left, depth + 1),
            right=self._build_tree(x_rows, grads, hess, best_right, depth + 1),
        )

    @staticmethod
    def _predict_tree_row(node: _TreeNode, row: Sequence[float]) -> float:
        cur = node
        while not cur.is_leaf:
            if row[cur.feat_idx] <= cur.threshold:
                cur = cur.left  # type: ignore[assignment]
            else:
                cur = cur.right  # type: ignore[assignment]
        return cur.leaf_value

    def fit(
        self,
        x_rows: Sequence[Sequence[float]],
        y: Sequence[int],
        sample_weights: Sequence[float],
        feature_names: Sequence[str],
        train_years: Optional[Sequence[int]] = None,
        outer_val_year: Optional[int] = None,
    ) -> "ShallowTreeControlAdapter":
        validate_world_feature_names(feature_names)
        if train_years is not None and outer_val_year is not None:
            for yr in train_years:
                if yr >= outer_val_year:
                    raise LeakageViolationError(
                        "VALIDATION_ROW_IN_TREE_FIT",
                        f"Tree fit received year={yr} >= outer_val_year={outer_val_year}.",
                    )
        n = len(x_rows)
        if n == 0:
            raise SchemaViolationError("EMPTY_TREE_TRAIN", "Cannot fit tree on empty rows.")
        self.feature_names = tuple(feature_names)
        w_sum = math.fsum(sample_weights)
        w_norm = [float(w) * (n / w_sum) for w in sample_weights]
        pos_rate = min(max(math.fsum(w * yi for w, yi in zip(w_norm, y)) / n, 1e-6), 1.0 - 1e-6)
        self.init_logit = math.log(pos_rate / (1.0 - pos_rate))
        logits = [self.init_logit] * n
        all_idx = list(range(n))
        self.trees = []

        for _ in range(self.config.n_estimators):
            grads = []
            hess = []
            for i in range(n):
                p = sigmoid(logits[i])
                grads.append(w_norm[i] * (p - float(y[i])))
                hess.append(w_norm[i] * max(p * (1.0 - p), 1e-6))
            tree = self._build_tree(x_rows, grads, hess, all_idx, depth=0)
            self.trees.append(tree)
            for i in range(n):
                logits[i] += self.config.learning_rate * self._predict_tree_row(tree, x_rows[i])
        return self

    def predict_proba(self, x_rows: Sequence[Sequence[float]]) -> List[float]:
        out: List[float] = []
        lr = self.config.learning_rate
        for row in x_rows:
            if len(row) != len(self.feature_names):
                raise SchemaViolationError(
                    "TREE_FEATURE_DIM_MISMATCH",
                    f"Expected {len(self.feature_names)} cols, got {len(row)}.",
                )
            z = self.init_logit + math.fsum(lr * self._predict_tree_row(t, row) for t in self.trees)
            out.append(sigmoid(z))
        return out

    def adapter_manifest(self) -> Dict[str, Any]:
        payload = {
            "contract_name": self.contract_name,
            "fit_fold": self.fit_fold,
            "config": self.config.__dict__,
            "feature_names": list(self.feature_names),
            "n_trees_built": len(self.trees),
        }
        payload["manifest_hash"] = canonical_hash(payload)
        return payload
