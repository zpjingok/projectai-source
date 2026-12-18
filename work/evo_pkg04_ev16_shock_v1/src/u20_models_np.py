"""Vectorized NumPy/SciPy modeling, walk-forward CV, calibration, cluster-robust SE,
and exact B=20,000 paired block bootstrap engine for LC5-EVO-D1.2 / CP-3 / Container 3A (`U20`).

Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as sp_stats
from scipy.optimize import minimize_scalar

from u20_core import (
    ALPHA_BONF_U,
    ALPHA_FAMILY,
    C_GRID,
    D10_SYMBOLS,
    FAMILY_M_U,
    SESSION_BUCKETS,
    TEMP_MAX,
    TEMP_MIN,
    U1_EXTRA_FEATURE_NAMES,
    U1_FEATURE_NAMES,
    V0_FEATURE_NAMES,
    V1_EXTRA_FEATURE_NAMES,
    V1_FEATURE_NAMES,
)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    z_clip = np.clip(z, -35.0, 35.0)
    return 1.0 / (1.0 + np.exp(-z_clip))


def _softmax(Z: np.ndarray) -> np.ndarray:
    Zm = Z - np.max(Z, axis=1, keepdims=True)
    E = np.exp(np.clip(Zm, -50.0, 0.0))
    return E / np.sum(E, axis=1, keepdims=True)


def fit_l2_logistic_irls(
    X: np.ndarray,
    y: np.ndarray,
    w: np.ndarray,
    C: float,
    *,
    max_iter: int = 40,
    tol: float = 1e-9,
    init_theta: Optional[np.ndarray] = None,
) -> Tuple[float, np.ndarray]:
    """Exact damped Newton-IRLS solver for weighted L2 binary logistic regression.

    Minimizes: sum_i w_i * [log(1 + exp(eta_i)) - y_i * eta_i] + 0.5 / C * ||beta||_2^2
    where eta_i = b + X_i @ beta. Matches sklearn LogisticRegression(C=C, solver='lbfgs') to < 1e-8.
    """
    n, p = X.shape
    X1 = np.empty((n, p + 1), dtype=np.float64)
    X1[:, 0] = 1.0
    if p > 0:
        X1[:, 1:] = X
    y_f = y.astype(np.float64, copy=False)
    w_f = w.astype(np.float64, copy=False)
    lam = np.empty(p + 1, dtype=np.float64)
    lam[0] = 0.0
    if p > 0:
        lam[1:] = 1.0 / float(C)

    if init_theta is not None and len(init_theta) == p + 1:
        theta = init_theta.astype(np.float64, copy=True)
    else:
        w_sum = float(np.sum(w_f))
        p0 = float(np.sum(w_f * y_f)) / max(w_sum, 1e-15)
        p0 = min(max(p0, 1e-6), 1.0 - 1e-6)
        theta = np.zeros(p + 1, dtype=np.float64)
        theta[0] = math.log(p0 / (1.0 - p0))

    def _obj(th: np.ndarray) -> float:
        eta = X1 @ th
        # stable log(1 + exp(eta)) - y * eta
        loss = np.logaddexp(0.0, eta) - y_f * eta
        return float(np.dot(w_f, loss)) + 0.5 * float(np.dot(lam, th * th))

    f_cur = _obj(theta)
    diag_idx = np.arange(p + 1)
    for _ in range(max_iter):
        eta = X1 @ theta
        prob = _sigmoid(eta)
        diff = w_f * (prob - y_f)
        grad = X1.T @ diff + lam * theta
        if float(np.max(np.abs(grad))) < tol:
            break
        wt = w_f * np.maximum(prob * (1.0 - prob), 1e-12)
        H = (X1.T * wt) @ X1
        H[diag_idx, diag_idx] += lam + 1e-12
        try:
            step = -np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            step = -np.linalg.lstsq(H, grad, rcond=None)[0]
        g_dot_s = float(np.dot(grad, step))
        if g_dot_s >= 0.0:
            step = -grad / (np.diag(H) + 1e-8)
            g_dot_s = float(np.dot(grad, step))
        alpha = 1.0
        while alpha > 1e-6:
            th_new = theta + alpha * step
            f_new = _obj(th_new)
            if f_new <= f_cur + 1e-4 * alpha * g_dot_s + 1e-14:
                theta = th_new
                f_cur = f_new
                break
            alpha *= 0.5
        else:
            break
    return float(theta[0]), theta[1:].copy()


def fit_l2_multinomial_irls(
    X: np.ndarray,
    y: np.ndarray,
    w: np.ndarray,
    C: float,
    *,
    n_classes: int = 4,
    max_iter: int = 40,
    tol: float = 1e-10,
    init_Theta: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Exact damped Newton-IRLS solver for weighted L2 multinomial softmax regression.

    Minimizes: -sum_i w_i * log(p_{i, y_i}) + 0.5 / C * sum_k ||beta_k||_2^2 + 0.5 * 1e-10 * sum_k b_k^2.
    Matches sklearn LogisticRegression(C=C, solver='lbfgs') multinomial probabilities to < 1e-7.
    """
    n, p = X.shape
    K = int(n_classes)
    d = p + 1
    X1 = np.empty((n, d), dtype=np.float64)
    X1[:, 0] = 1.0
    if p > 0:
        X1[:, 1:] = X
    y_i = y.astype(np.int64, copy=False)
    w_f = w.astype(np.float64, copy=False)

    # One-hot target matrix
    Y_oh = np.zeros((n, K), dtype=np.float64)
    Y_oh[np.arange(n), y_i] = 1.0

    # Penalty vector per class: tiny ridge 1e-12 on intercepts for identifiability & empty-class safety
    lam_1 = np.empty(d, dtype=np.float64)
    lam_1[0] = 1e-12
    if p > 0:
        lam_1[1:] = 1.0 / float(C)
    lam_full = np.tile(lam_1, K)

    if init_Theta is not None and init_Theta.shape == (K, d):
        Theta = init_Theta.astype(np.float64, copy=True)
    else:
        w_sum = max(float(np.sum(w_f)), 1e-15)
        priors = np.array([float(np.sum(w_f[y_i == k])) / w_sum for k in range(K)], dtype=np.float64)
        priors = np.clip(priors, 1e-6, 1.0)
        log_p = np.log(priors)
        log_p -= float(np.mean(log_p))

        Theta = np.zeros((K, d), dtype=np.float64)
        Theta[:, 0] = log_p

    def _obj(Th: np.ndarray) -> float:
        Z = X1 @ Th.T
        Zm = Z - np.max(Z, axis=1, keepdims=True)
        lse = np.log(np.sum(np.exp(Zm), axis=1)) + np.max(Z, axis=1)
        z_true = Z[np.arange(n), y_i]
        nll = float(np.dot(w_f, lse - z_true))
        reg = 0.5 * float(np.sum((Th * Th) * lam_1[None, :]))
        return nll + reg

    f_cur = _obj(Theta)
    kd = K * d
    diag_idx = np.arange(kd)

    for _ in range(max_iter):
        Z = X1 @ Theta.T
        P = _softmax(Z)
        R = (P - Y_oh) * w_f[:, None]  # (n, K)
        G = R.T @ X1 + Theta * lam_1[None, :]  # (K, d)
        g_flat = G.reshape(-1)
        if float(np.max(np.abs(g_flat))) < tol:
            break

        # Exact K*d x K*d symmetric block Hessian
        H = np.empty((kd, kd), dtype=np.float64)
        for a in range(K):
            pa = P[:, a]
            waa = w_f * np.maximum(pa * (1.0 - pa), 1e-14)
            Haa = (X1.T * waa) @ X1
            H[a * d : (a + 1) * d, a * d : (a + 1) * d] = Haa
            for b in range(a + 1, K):
                wab = -w_f * pa * P[:, b]
                Hab = (X1.T * wab) @ X1
                H[a * d : (a + 1) * d, b * d : (b + 1) * d] = Hab
                H[b * d : (b + 1) * d, a * d : (a + 1) * d] = Hab.T
        H[diag_idx, diag_idx] += lam_full + 1e-12

        try:
            step = -np.linalg.solve(H, g_flat)
        except np.linalg.LinAlgError:
            step = -np.linalg.lstsq(H, g_flat, rcond=None)[0]

        g_dot_s = float(np.dot(g_flat, step))
        if g_dot_s >= 0.0:
            step = -g_flat / (np.diag(H) + 1e-8)
            g_dot_s = float(np.dot(g_flat, step))

        alpha = 1.0
        while alpha > 1e-6:
            Th_new = Theta + alpha * step.reshape(K, d)
            f_new = _obj(Th_new)
            if f_new <= f_cur + 1e-4 * alpha * g_dot_s + 1e-14:
                Theta = Th_new
                f_cur = f_new
                break
            alpha *= 0.5
        else:
            break

    # Center intercepts to mean 0 (leaves softmax identical)
    Theta[:, 0] -= float(np.mean(Theta[:, 0]))
    return Theta[:, 0].copy(), Theta[:, 1:].copy()


class CausalDesignBuilder:
    """Strictly causal training-fold-only design matrix builder for V0, V1, and U1.

    Handles `b_log_atr60_atr240` missingness cleanly using training-fold mean/std on valid rows ONLY
    and explicit `mask_missing_atr240` (zero fake-zero in raw data).
    """

    def __init__(self, model_name: str) -> None:
        if model_name not in ("V0", "V1", "U1"):
            raise ValueError("Unsupported model_name: " + str(model_name))
        self.model_name = model_name
        self.mu_b: float = 0.0
        self.sd_b: float = 1.0
        self.mu_q: float = 0.0
        self.sd_q: float = 1.0
        self.mu_all: Optional[np.ndarray] = None
        self.sd_all: Optional[np.ndarray] = None

    def _raw_matrix(self, data: Dict[str, np.ndarray], *, fit_bq: bool, w: Optional[np.ndarray] = None) -> np.ndarray:
        n = len(data["q_log_atr14_atr60"])
        cols: List[np.ndarray] = []

        # V0: 10 symbol indicators + 4 session indicators
        sym_idx = data["sym_idx"]
        for i in range(len(D10_SYMBOLS)):
            cols.append((sym_idx == i).astype(np.float64))
        sess_idx = data["sess_idx"]
        for i in range(len(SESSION_BUCKETS)):
            cols.append((sess_idx == i).astype(np.float64))

        if self.model_name in ("V1", "U1"):
            b_raw = data["b_log_atr60_atr240"]
            mask_m240 = data["mask_missing_atr240"]
            q_raw = data["q_log_atr14_atr60"]
            valid_b = (mask_m240 < 0.5) & np.isfinite(b_raw)
            valid_q = np.isfinite(q_raw)

            if fit_bq:
                assert w is not None
                if np.any(valid_b):
                    wb = w[valid_b]
                    wb_s = max(float(np.sum(wb)), 1e-15)
                    self.mu_b = float(np.dot(wb, b_raw[valid_b])) / wb_s
                    vb = float(np.dot(wb, (b_raw[valid_b] - self.mu_b) ** 2)) / wb_s
                    self.sd_b = math.sqrt(vb) if vb > 1e-24 else 1.0
                else:
                    self.mu_b, self.sd_b = 0.0, 1.0
                if np.any(valid_q):
                    wq = w[valid_q]
                    wq_s = max(float(np.sum(wq)), 1e-15)
                    self.mu_q = float(np.dot(wq, q_raw[valid_q])) / wq_s
                    vq = float(np.dot(wq, (q_raw[valid_q] - self.mu_q) ** 2)) / wq_s
                    self.sd_q = math.sqrt(vq) if vq > 1e-24 else 1.0
                else:
                    self.mu_q, self.sd_q = 0.0, 1.0

            b_std = np.where(valid_b, (np.where(valid_b, b_raw, self.mu_b) - self.mu_b) / self.sd_b, 0.0)
            q_std = np.where(valid_q, (np.where(valid_q, q_raw, self.mu_q) - self.mu_q) / self.sd_q, 0.0)
            b_sq = np.where(valid_b, b_std * b_std, 0.0)
            q_sq = np.where(valid_q, q_std * q_std, 0.0)
            b_q = np.where(valid_b & valid_q, b_std * q_std, 0.0)

            cols.extend(
                [
                    b_std,
                    mask_m240.astype(np.float64),
                    q_std,
                    b_sq,
                    q_sq,
                    b_q,
                    data["log_atr24_atr60"],
                    data["disp_1"],
                    data["disp_4"],
                    data["disp_16"],
                    data["abs_disp_16"],
                ]
            )

        if self.model_name == "U1":
            for k in U1_EXTRA_FEATURE_NAMES:
                cols.append(data[k])

        return np.column_stack(cols).astype(np.float64, copy=False)

    def fit_transform(self, data: Dict[str, np.ndarray], w: np.ndarray) -> np.ndarray:
        X = self._raw_matrix(data, fit_bq=True, w=w)
        ws = max(float(np.sum(w)), 1e-15)
        mu = (w @ X) / ws
        diff = X - mu[None, :]
        var = (w @ (diff * diff)) / ws
        sd = np.where(var > 1e-24, np.sqrt(var), 1.0)
        self.mu_all = mu
        self.sd_all = sd
        return diff / sd[None, :]

    def transform(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        assert self.mu_all is not None and self.sd_all is not None
        X = self._raw_matrix(data, fit_bq=False)
        return (X - self.mu_all[None, :]) / self.sd_all[None, :]


def fit_oof_logistic_calibrator(logits: np.ndarray, y: np.ndarray, w: np.ndarray) -> Dict[str, Any]:
    """Fit 1D logistic calibration `sigmoid(a * z + b)` on inner OOF logits; fallback to freq prior if a <= 0."""
    X1 = logits.reshape(-1, 1)
    b_cal, a_arr = fit_l2_logistic_irls(X1, y, w, C=1e6, max_iter=35, tol=1e-9)
    a_cal = float(a_arr[0])
    if (not math.isfinite(a_cal)) or (not math.isfinite(b_cal)) or a_cal <= 0.0:
        p_prior = float(np.dot(w, y)) / max(float(np.sum(w)), 1e-15)
        p_prior = min(max(p_prior, 1e-6), 1.0 - 1e-6)
        return {"a": 0.0, "b": math.log(p_prior / (1.0 - p_prior)), "fallback_to_prior": True}
    return {"a": a_cal, "b": float(b_cal), "fallback_to_prior": False}


def fit_oof_temperature_scaler(logits: np.ndarray, y: np.ndarray, w: np.ndarray) -> Dict[str, Any]:
    """Fit single temperature T in [0.5, 2.0] minimizing wave-weighted multi-class log-loss (tie -> closest to 1.0)."""
    y_i = y.astype(np.int64, copy=False)
    w_sum = max(float(np.sum(w)), 1e-15)
    n = len(y_i)
    ar = np.arange(n)

    def _nll(T: float) -> float:
        Zs = logits / float(T)
        Zm = Zs - np.max(Zs, axis=1, keepdims=True)
        lse = np.log(np.sum(np.exp(Zm), axis=1)) + np.max(Zs, axis=1)
        return float(np.dot(w, lse - Zs[ar, y_i])) / w_sum

    loss_1 = _nll(1.0)
    res = minimize_scalar(_nll, bounds=(TEMP_MIN, TEMP_MAX), method="bounded", options={"xatol": 1e-6})
    t_opt = float(res.x)
    loss_opt = float(res.fun)
    # Tie rule: closest to 1.0 if within 1e-9 of T=1.0
    if abs(loss_opt - loss_1) <= 1e-9:
        t_opt = 1.0
        loss_opt = loss_1
    t_opt = min(max(t_opt, TEMP_MIN), TEMP_MAX)
    return {"T": t_opt, "oof_logloss_raw": loss_1, "oof_logloss_cal": loss_opt}


def weighted_auc_np(y: np.ndarray, scores: np.ndarray, w: np.ndarray) -> float:
    """Exact weighted ROC-AUC with mid-rank tie handling (verified < 1e-12 vs pure Python & sklearn)."""
    y_b = (y == 1)
    w_pos_tot = float(np.sum(w[y_b]))
    w_neg_tot = float(np.sum(w[~y_b]))
    if w_pos_tot <= 0.0 or w_neg_tot <= 0.0:
        return float("nan")
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    y_ord = y_b[order]
    w_ord = w[order]
    wp = np.where(y_ord, w_ord, 0.0)
    wn = np.where(~y_ord, w_ord, 0.0)

    # Check ties cleanly
    diff = np.empty(len(s_ord), dtype=bool)
    diff[0] = True
    if len(s_ord) > 1:
        diff[1:] = s_ord[1:] != s_ord[:-1]
    if bool(np.all(diff)):
        cum_neg = np.cumsum(wn) - wn
        return float(np.dot(wp, cum_neg)) / (w_pos_tot * w_neg_tot)
    grp_starts = np.flatnonzero(diff)
    wp_g = np.add.reduceat(wp, grp_starts)
    wn_g = np.add.reduceat(wn, grp_starts)
    cum_neg_g = np.cumsum(wn_g) - 0.5 * wn_g
    return float(np.dot(wp_g, cum_neg_g)) / (w_pos_tot * w_neg_tot)


def weighted_brier_binary_np(y: np.ndarray, p: np.ndarray, w: np.ndarray) -> float:
    ws = max(float(np.sum(w)), 1e-15)
    return float(np.dot(w, (p - y) ** 2)) / ws


def weighted_brier_multiclass_np(y: np.ndarray, P: np.ndarray, w: np.ndarray, n_classes: int = 4) -> float:
    ws = max(float(np.sum(w)), 1e-15)
    n = len(y)
    Y_oh = np.zeros((n, n_classes), dtype=np.float64)
    Y_oh[np.arange(n), y.astype(np.int64)] = 1.0
    sq = np.sum((P - Y_oh) ** 2, axis=1)
    return float(np.dot(w, sq)) / ws


def weighted_logloss_multiclass_np(y: np.ndarray, P: np.ndarray, w: np.ndarray) -> float:
    ws = max(float(np.sum(w)), 1e-15)
    p_true = np.clip(P[np.arange(len(y)), y.astype(np.int64)], 1e-15, 1.0)
    return float(-np.dot(w, np.log(p_true))) / ws


def _delong_influence_single(y: np.ndarray, scores: np.ndarray, w: np.ndarray) -> Tuple[float, np.ndarray]:
    """Exact weighted DeLong observation-level linearized influence vector psi_i such that
    sum_i psi_i = 0 and Var(sum_g u_g) estimates Var(AUC) under cluster dependence!
    """
    n = len(y)
    y_b = (y == 1)
    W_pos = float(np.sum(w[y_b]))
    W_neg = float(np.sum(w[~y_b]))
    if W_pos <= 0.0 or W_neg <= 0.0:
        return float("nan"), np.zeros(n, dtype=np.float64)
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    y_ord = y_b[order]
    w_ord = w[order]
    wp = np.where(y_ord, w_ord, 0.0)
    wn = np.where(~y_ord, w_ord, 0.0)

    diff = np.empty(n, dtype=bool)
    diff[0] = True
    if n > 1:
        diff[1:] = s_ord[1:] != s_ord[:-1]
    grp_starts = np.flatnonzero(diff)
    grp_id = np.cumsum(diff) - 1

    wp_g = np.add.reduceat(wp, grp_starts)
    wn_g = np.add.reduceat(wn, grp_starts)

    # For positive obs in group g: placement V10(g) = (sum_{h < g} wn_h + 0.5 * wn_g) / W_neg
    cum_neg_before = np.cumsum(wn_g) - wn_g
    v10_g = (cum_neg_before + 0.5 * wn_g) / W_neg
    auc = float(np.dot(wp_g, v10_g)) / W_pos

    # For negative obs in group g: placement V01(g) = (sum_{h > g} wp_h + 0.5 * wp_g) / W_pos
    cum_pos_after = W_pos - np.cumsum(wp_g)
    v01_g = (cum_pos_after + 0.5 * wp_g) / W_pos

    psi_ord = np.where(
        y_ord,
        (w_ord / W_pos) * (v10_g[grp_id] - auc),
        (w_ord / W_neg) * (v01_g[grp_id] - auc),
    )
    psi = np.empty(n, dtype=np.float64)
    psi[order] = psi_ord
    return auc, psi


def cluster_delta_auc_se(
    y: np.ndarray,
    s_cand: np.ndarray,
    s_base: np.ndarray,
    w: np.ndarray,
    cluster_ids: np.ndarray,
) -> Tuple[float, float, int]:
    """Exact paired cluster-robust DeLong SE for AUC(s_cand) - AUC(s_base) within a single fold."""
    auc_c, psi_c = _delong_influence_single(y, s_cand, w)
    auc_b, psi_b = _delong_influence_single(y, s_base, w)
    if not (math.isfinite(auc_c) and math.isfinite(auc_b)):
        return float("nan"), float("nan"), 0
    diff_psi = psi_c - psi_b
    _, inv = np.unique(cluster_ids, return_inverse=True)
    G = int(inv.max()) + 1
    if G < 2:
        return auc_c - auc_b, float("nan"), G
    u = np.bincount(inv, weights=diff_psi, minlength=G)
    u_centered = u - float(np.mean(u))
    var = (float(G) / float(G - 1)) * float(np.dot(u_centered, u_centered))
    return float(auc_c - auc_b), math.sqrt(max(var, 1e-24)), G


def stratified_4yr_delta_auc_test(
    years: np.ndarray,
    y: np.ndarray,
    s_cand: np.ndarray,
    s_base: np.ndarray,
    w: np.ndarray,
    cluster_schemes: Dict[str, np.ndarray],
    *,
    val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    m_bonf: int = FAMILY_M_U,
) -> Dict[str, Any]:
    """4-year equal-weighted paired delta-AUC + conservative 3-scheme cluster-robust SE & t-test."""
    per_year_d: List[float] = []
    per_scheme_var: Dict[str, float] = {k: 0.0 for k in cluster_schemes}
    per_scheme_df: Dict[str, int] = {k: 0 for k in cluster_schemes}
    n_yr = len(val_years)

    for yr in val_years:
        m = (years == yr)
        d_yr = weighted_auc_np(y[m], s_cand[m], w[m]) - weighted_auc_np(y[m], s_base[m], w[m])
        per_year_d.append(d_yr)
        for sch, cid in cluster_schemes.items():
            _, se_y, G_y = cluster_delta_auc_se(y[m], s_cand[m], s_base[m], w[m], cid[m])
            per_scheme_var[sch] += (se_y ** 2) / float(n_yr * n_yr)
            per_scheme_df[sch] += max(0, G_y - 1)

    mean_d = float(np.mean(per_year_d))
    sch_out: Dict[str, Dict[str, Any]] = {}
    max_p = 0.0
    min_lb_bonf = float("inf")
    min_lb_nom = float("inf")
    for sch in cluster_schemes:
        se = math.sqrt(max(per_scheme_var[sch], 1e-24))
        df = max(1, per_scheme_df[sch])
        t_stat = mean_d / se
        p_1s = float(sp_stats.t.sf(t_stat, df))
        t_nom = float(sp_stats.t.ppf(1.0 - ALPHA_FAMILY, df))
        t_bonf = float(sp_stats.t.ppf(1.0 - ALPHA_FAMILY / float(m_bonf), df))
        lb_nom = mean_d - t_nom * se
        lb_bonf = mean_d - t_bonf * se
        sch_out[sch] = {"se": se, "df": df, "p_one_sided": p_1s, "lb_1s_95_nom": lb_nom, "lb_1s_95_bonf": lb_bonf}
        if p_1s > max_p:
            max_p = p_1s
        if lb_bonf < min_lb_bonf:
            min_lb_bonf = lb_bonf
        if lb_nom < min_lb_nom:
            min_lb_nom = lb_nom

    return {
        "mean_4yr_delta_auc": mean_d,
        "per_year_delta_auc": per_year_d,
        "max_p_one_sided": max_p,
        "min_lb_1s_95_nom": min_lb_nom,
        "min_lb_1s_95_bonf": min_lb_bonf,
        "schemes": sch_out,
    }


def stratified_4yr_g2_test(
    years: np.ndarray,
    y: np.ndarray,
    P_cand: np.ndarray,
    P_base: np.ndarray,
    w: np.ndarray,
    cluster_schemes: Dict[str, np.ndarray],
    *,
    val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    active_ovr_classes: Sequence[int] = (0, 1, 2),
    m_bonf: int = FAMILY_M_U,
    n_classes: int = 4,
) -> Dict[str, Any]:
    """4-year equal-weighted G2 (delta_macro_OVR_AUC + 4-state Brier_skill + per-class delta AUC)
    with conservative 3-scheme cluster-robust SEs.
    """
    n_yr = len(val_years)
    # 1. Per-class OVR delta AUC & macro OVR delta AUC
    class_deltas: Dict[int, float] = {}
    macro_per_yr: List[float] = []
    macro_var: Dict[str, float] = {k: 0.0 for k in cluster_schemes}
    macro_df: Dict[str, int] = {k: 0 for k in cluster_schemes}

    # 2. 4-state Brier skill: per-year BS_cand, BS_base -> equal-year average -> 1 - BS_cand_avg / BS_base_avg
    bs_c_yr: List[float] = []
    bs_b_yr: List[float] = []
    bs_c_psi_by_yr: List[np.ndarray] = []
    bs_b_psi_by_yr: List[np.ndarray] = []
    yr_masks: List[np.ndarray] = []

    for c in active_ovr_classes:
        class_deltas[c] = 0.0

    for yr in val_years:
        m = (years == yr)
        yr_masks.append(m)
        y_m = y[m]
        w_m = w[m]
        Pc_m = P_cand[m]
        Pb_m = P_base[m]
        n_m = len(y_m)

        # Macro OVR influence sum across active_ovr_classes
        psi_macro_m = np.zeros(n_m, dtype=np.float64)
        d_classes_yr: List[float] = []
        for c in active_ovr_classes:
            yc = (y_m == c).astype(np.int64)
            ac, pc_i = _delong_influence_single(yc, Pc_m[:, c], w_m)
            ab, pb_i = _delong_influence_single(yc, Pb_m[:, c], w_m)
            dc = float(ac - ab)
            class_deltas[c] += dc / float(n_yr)
            d_classes_yr.append(dc)
            psi_macro_m += (pc_i - pb_i) / float(len(active_ovr_classes))
        macro_per_yr.append(float(np.mean(d_classes_yr)))

        for sch, cid in cluster_schemes.items():
            _, inv = np.unique(cid[m], return_inverse=True)
            G_y = int(inv.max()) + 1
            if G_y >= 2:
                u = np.bincount(inv, weights=psi_macro_m, minlength=G_y)
                uc = u - float(np.mean(u))
                macro_var[sch] += (float(G_y) / float(G_y - 1)) * float(np.dot(uc, uc)) / float(n_yr * n_yr)
                macro_df[sch] += G_y - 1

        # 4-state Brier score & observation influence
        Y_oh = np.zeros((n_m, n_classes), dtype=np.float64)
        Y_oh[np.arange(n_m), y_m.astype(np.int64)] = 1.0
        sq_c = np.sum((Pc_m - Y_oh) ** 2, axis=1)
        sq_b = np.sum((Pb_m - Y_oh) ** 2, axis=1)
        ws = max(float(np.sum(w_m)), 1e-15)
        bsc = float(np.dot(w_m, sq_c)) / ws
        bsb = float(np.dot(w_m, sq_b)) / ws
        bs_c_yr.append(bsc)
        bs_b_yr.append(bsb)
        bs_c_psi_by_yr.append((w_m / ws) * (sq_c - bsc))
        bs_b_psi_by_yr.append((w_m / ws) * (sq_b - bsb))

    mean_macro_d = float(np.mean(macro_per_yr))
    min_cls_d = min(class_deltas.values())
    mean_bs_c = float(np.mean(bs_c_yr))
    mean_bs_b = float(np.mean(bs_b_yr))
    brier_skill = (1.0 - mean_bs_c / mean_bs_b) if mean_bs_b > 1e-15 else 0.0

    # Delta-method cluster-robust SE for Brier_skill = 1 - (mean_bs_c / mean_bs_b)
    # d(BS_skill) = -(1 / mean_bs_b) * d(mean_bs_c) + (mean_bs_c / mean_bs_b^2) * d(mean_bs_b)
    bs_var: Dict[str, float] = {k: 0.0 for k in cluster_schemes}
    for yi, m in enumerate(yr_masks):
        psi_bs_yr = (
            -(1.0 / max(mean_bs_b, 1e-15)) * bs_c_psi_by_yr[yi]
            + (mean_bs_c / max(mean_bs_b * mean_bs_b, 1e-15)) * bs_b_psi_by_yr[yi]
        ) / float(n_yr)
        for sch, cid in cluster_schemes.items():
            _, inv = np.unique(cid[m], return_inverse=True)
            G_y = int(inv.max()) + 1
            if G_y >= 2:
                u = np.bincount(inv, weights=psi_bs_yr, minlength=G_y)
                uc = u - float(np.mean(u))
                bs_var[sch] += (float(G_y) / float(G_y - 1)) * float(np.dot(uc, uc))

    max_p_macro = 0.0
    min_lb_macro_bonf = float("inf")
    min_lb_macro_nom = float("inf")
    max_p_bs = 0.0
    min_lb_bs_bonf = float("inf")
    min_lb_bs_nom = float("inf")
    sch_out: Dict[str, Dict[str, Any]] = {}

    for sch in cluster_schemes:
        df = max(1, macro_df[sch])
        t_nom = float(sp_stats.t.ppf(1.0 - ALPHA_FAMILY, df))
        t_bonf = float(sp_stats.t.ppf(1.0 - ALPHA_FAMILY / float(m_bonf), df))

        se_m = math.sqrt(max(macro_var[sch], 1e-24))
        p_m = float(sp_stats.t.sf(mean_macro_d / se_m, df))
        lb_m_nom = mean_macro_d - t_nom * se_m
        lb_m_bonf = mean_macro_d - t_bonf * se_m

        se_b = math.sqrt(max(bs_var[sch], 1e-24))
        p_b = float(sp_stats.t.sf(brier_skill / se_b, df))
        lb_b_nom = brier_skill - t_nom * se_b
        lb_b_bonf = brier_skill - t_bonf * se_b

        sch_out[sch] = {
            "df": df,
            "macro_se": se_m,
            "macro_p_1s": p_m,
            "macro_lb_bonf": lb_m_bonf,
            "bs_se": se_b,
            "bs_p_1s": p_b,
            "bs_lb_bonf": lb_b_bonf,
        }
        max_p_macro = max(max_p_macro, p_m)
        min_lb_macro_bonf = min(min_lb_macro_bonf, lb_m_bonf)
        min_lb_macro_nom = min(min_lb_macro_nom, lb_m_nom)
        max_p_bs = max(max_p_bs, p_b)
        min_lb_bs_bonf = min(min_lb_bs_bonf, lb_b_bonf)
        min_lb_bs_nom = min(min_lb_bs_nom, lb_b_nom)

    return {
        "delta_macro_ovr_auc": mean_macro_d,
        "brier_skill": brier_skill,
        "mean_bs_cand": mean_bs_c,
        "mean_bs_base": mean_bs_b,
        "per_class_delta_auc": class_deltas,
        "min_single_class_delta_auc": min_cls_d,
        "max_p_macro_1s": max_p_macro,
        "max_p_bs_1s": max_p_bs,
        "max_p_joint_1s": max(max_p_macro, max_p_bs),
        "min_lb_macro_bonf": min_lb_macro_bonf,
        "min_lb_macro_nom": min_lb_macro_nom,
        "min_lb_bs_bonf": min_lb_bs_bonf,
        "min_lb_bs_nom": min_lb_bs_nom,
        "schemes": sch_out,
    }


def _precompute_sorted_auc_struct(y: np.ndarray, scores: np.ndarray, w: np.ndarray, cl_inv: np.ndarray) -> Dict[str, Any]:
    """Pre-sort once for exact vectorized B=20,000 paired block bootstrap weighted ROC-AUC."""
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    y_ord = (y[order] == 1)
    w_ord = w[order]
    cl_ord = cl_inv[order]
    n = len(s_ord)
    diff = np.empty(n, dtype=bool)
    diff[0] = True
    if n > 1:
        diff[1:] = s_ord[1:] != s_ord[:-1]
    has_ties = not bool(np.all(diff))
    grp_starts = np.flatnonzero(diff) if has_ties else None
    return {
        "y_ord": y_ord,
        "w_ord": w_ord,
        "cl_ord": cl_ord,
        "has_ties": has_ties,
        "grp_starts": grp_starts,
    }


def _eval_auc_boot_chunk(st: Dict[str, Any], mult: np.ndarray) -> np.ndarray:
    """Compute exact weighted ROC-AUC for a chunk of bootstrap cluster multiplicities `mult` (B_chunk, G)."""
    # mult[:, cl_ord] has shape (B_chunk, n)
    W = mult[:, st["cl_ord"]] * st["w_ord"][None, :]
    y_ord = st["y_ord"]
    Wp = np.where(y_ord[None, :], W, 0.0)
    Wn = np.where(~y_ord[None, :], W, 0.0)
    pos_tot = np.sum(Wp, axis=1)
    neg_tot = np.sum(Wn, axis=1)
    denom = pos_tot * neg_tot
    valid = denom > 0.0

    if not st["has_ties"]:
        cum_neg = np.cumsum(Wn, axis=1) - Wn
        num = np.sum(Wp * cum_neg, axis=1)
    else:
        gs = st["grp_starts"]
        Wp_g = np.add.reduceat(Wp, gs, axis=1)
        Wn_g = np.add.reduceat(Wn, gs, axis=1)
        cum_neg_g = np.cumsum(Wn_g, axis=1) - 0.5 * Wn_g
        num = np.sum(Wp_g * cum_neg_g, axis=1)

    out = np.full(mult.shape[0], np.nan, dtype=np.float64)
    out[valid] = num[valid] / denom[valid]
    return out


def paired_block_bootstrap_g1_p2(
    years: np.ndarray,
    y: np.ndarray,
    p_cand: np.ndarray,
    p_base: np.ndarray,
    w: np.ndarray,
    cluster_schemes: Dict[str, np.ndarray],
    *,
    B: int = 20000,
    seed: int = 20261216,
    val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    m_bonf: int = FAMILY_M_U,
    chunk_size: int = 250,
) -> Dict[str, Any]:
    """Exact stratified-by-year paired block bootstrap (B = 20,000) across ALL 3 schemes for G1."""
    n_yr = len(val_years)
    # Point estimates
    auc_c_yr = []
    auc_b_yr = []
    bs_c_yr = []
    bs_b_yr = []
    for yr in val_years:
        m = (years == yr)
        auc_c_yr.append(weighted_auc_np(y[m], p_cand[m], w[m]))
        auc_b_yr.append(weighted_auc_np(y[m], p_base[m], w[m]))
        bs_c_yr.append(weighted_brier_binary_np(y[m], p_cand[m], w[m]))
        bs_b_yr.append(weighted_brier_binary_np(y[m], p_base[m], w[m]))

    delta_auc_pt = float(np.mean(auc_c_yr) - np.mean(auc_b_yr))
    mean_bs_c = float(np.mean(bs_c_yr))
    mean_bs_b = float(np.mean(bs_b_yr))
    brier_skill_pt = (1.0 - mean_bs_c / mean_bs_b) if mean_bs_b > 1e-15 else 0.0

    alpha_bonf = ALPHA_FAMILY / float(m_bonf)
    schemes_res: Dict[str, Any] = {}

    for s_idx, (sch_name, cid_all) in enumerate(cluster_schemes.items()):
        rng = np.random.default_rng(seed + 1009 * (s_idx + 1))
        boot_dauc = np.zeros(B, dtype=np.float64)
        boot_bsc = np.zeros(B, dtype=np.float64)
        boot_bsb = np.zeros(B, dtype=np.float64)
        valid_mask = np.ones(B, dtype=bool)
        yr_cluster_counts: Dict[str, int] = {}

        for yr in val_years:
            m = (years == yr)
            y_m = y[m]
            w_m = w[m]
            pc_m = p_cand[m]
            pb_m = p_base[m]
            _, cl_inv = np.unique(cid_all[m], return_inverse=True)
            G = int(cl_inv.max()) + 1
            yr_cluster_counts[str(yr)] = G

            st_c = _precompute_sorted_auc_struct(y_m, pc_m, w_m, cl_inv)
            st_b = _precompute_sorted_auc_struct(y_m, pb_m, w_m, cl_inv)

            # Cluster aggregates for exact fast Brier
            w_cl = np.bincount(cl_inv, weights=w_m, minlength=G)
            bsc_cl = np.bincount(cl_inv, weights=w_m * (pc_m - y_m) ** 2, minlength=G)
            bsb_cl = np.bincount(cl_inv, weights=w_m * (pb_m - y_m) ** 2, minlength=G)

            for start in range(0, B, chunk_size):
                end = min(B, start + chunk_size)
                bc = end - start
                draws = rng.integers(0, G, size=(bc, G))
                # Vectorized multiplicity count per row
                mult = np.zeros((bc, G), dtype=np.float64)
                np.add.at(mult, (np.arange(bc)[:, None], draws), 1.0)

                ac_b = _eval_auc_boot_chunk(st_c, mult)
                ab_b = _eval_auc_boot_chunk(st_b, mult)
                da_b = ac_b - ab_b

                wt_b = mult @ w_cl
                bsc_b = (mult @ bsc_cl) / np.maximum(wt_b, 1e-15)
                bsb_b = (mult @ bsb_cl) / np.maximum(wt_b, 1e-15)

                ok = np.isfinite(da_b) & (wt_b > 0.0)
                valid_mask[start:end] &= ok
                boot_dauc[start:end] += np.where(ok, da_b, 0.0) / float(n_yr)
                boot_bsc[start:end] += np.where(ok, bsc_b, 0.0) / float(n_yr)
                boot_bsb[start:end] += np.where(ok, bsb_b, 0.0) / float(n_yr)

        v_idx = np.flatnonzero(valid_mask)
        n_valid = int(v_idx.size)
        da_v = boot_dauc[v_idx]
        bs_skill_v = 1.0 - (boot_bsc[v_idx] / np.maximum(boot_bsb[v_idx], 1e-15))

        # Centered one-sided p-value: (1 + count(delta* - delta_hat >= delta_hat)) / (1 + n_valid)
        p_dauc = float(1 + int(np.sum((da_v - delta_auc_pt) >= delta_auc_pt))) / float(1 + n_valid)
        p_bs = float(1 + int(np.sum((bs_skill_v - brier_skill_pt) >= brier_skill_pt))) / float(1 + n_valid)

        schemes_res[sch_name] = {
            "n_boot_requested": B,
            "n_valid": n_valid,
            "valid_rate": float(n_valid) / float(B),
            "clusters_per_year": yr_cluster_counts,
            "delta_auc": {
                "point": delta_auc_pt,
                "boot_se": float(np.std(da_v, ddof=1)),
                "ci_95_two_sided": [float(np.quantile(da_v, 0.025)), float(np.quantile(da_v, 0.975))],
                "lb_1s_95_nominal": float(np.quantile(da_v, ALPHA_FAMILY)),
                "ub_1s_95_nominal": float(np.quantile(da_v, 1.0 - ALPHA_FAMILY)),
                "lb_1s_95_bonferroni_m6": float(np.quantile(da_v, alpha_bonf)),
                "p_one_sided_centered": p_dauc,
            },
            "brier_skill": {
                "point": brier_skill_pt,
                "boot_se": float(np.std(bs_skill_v, ddof=1)),
                "ci_95_two_sided": [float(np.quantile(bs_skill_v, 0.025)), float(np.quantile(bs_skill_v, 0.975))],
                "lb_1s_95_nominal": float(np.quantile(bs_skill_v, ALPHA_FAMILY)),
                "lb_1s_95_bonferroni_m6": float(np.quantile(bs_skill_v, alpha_bonf)),
                "p_one_sided_centered": p_bs,
            },
        }

    # Conservative aggregation across all 3 schemes
    cons_lb_bonf = min(schemes_res[k]["delta_auc"]["lb_1s_95_bonferroni_m6"] for k in schemes_res)
    cons_lb_nom = min(schemes_res[k]["delta_auc"]["lb_1s_95_nominal"] for k in schemes_res)
    cons_ub_nom = max(schemes_res[k]["delta_auc"]["ub_1s_95_nominal"] for k in schemes_res)
    cons_p = max(schemes_res[k]["delta_auc"]["p_one_sided_centered"] for k in schemes_res)
    cons_bs_lb_bonf = min(schemes_res[k]["brier_skill"]["lb_1s_95_bonferroni_m6"] for k in schemes_res)
    cons_bs_p = max(schemes_res[k]["brier_skill"]["p_one_sided_centered"] for k in schemes_res)

    return {
        "point_delta_auc": delta_auc_pt,
        "point_mean_auc_cand": float(np.mean(auc_c_yr)),
        "point_mean_auc_base": float(np.mean(auc_b_yr)),
        "point_brier_skill": brier_skill_pt,
        "point_mean_brier_cand": mean_bs_c,
        "point_mean_brier_base": mean_bs_b,
        "per_year": {
            str(yr): {
                "auc_cand": float(auc_c_yr[i]),
                "auc_base": float(auc_b_yr[i]),
                "delta_auc": float(auc_c_yr[i] - auc_b_yr[i]),
                "brier_cand": float(bs_c_yr[i]),
                "brier_base": float(bs_b_yr[i]),
                "brier_skill": float(1.0 - bs_c_yr[i] / bs_b_yr[i]) if bs_b_yr[i] > 1e-15 else 0.0,
            }
            for i, yr in enumerate(val_years)
        },
        "conservative_3scheme": {
            "delta_auc_lb_1s_95_bonf_m6": cons_lb_bonf,
            "delta_auc_lb_1s_95_nominal": cons_lb_nom,
            "delta_auc_ub_1s_95_nominal": cons_ub_nom,
            "delta_auc_max_p_one_sided": cons_p,
            "brier_skill_lb_1s_95_bonf_m6": cons_bs_lb_bonf,
            "brier_skill_max_p_one_sided": cons_bs_p,
        },
        "schemes": schemes_res,
    }


def paired_block_bootstrap_g2_p2(
    years: np.ndarray,
    y: np.ndarray,
    P_cand: np.ndarray,
    P_base: np.ndarray,
    w: np.ndarray,
    cluster_schemes: Dict[str, np.ndarray],
    *,
    B: int = 20000,
    seed: int = 20261216,
    val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    active_ovr_classes: Sequence[int] = (0, 1, 2),
    n_classes: int = 4,
    m_bonf: int = FAMILY_M_U,
    chunk_size: int = 250,
) -> Dict[str, Any]:
    """Exact stratified-by-year paired block bootstrap (B = 20,000) across ALL 3 schemes for 4-state G2."""
    n_yr = len(val_years)
    n_cls_act = len(active_ovr_classes)
    per_yr_info: Dict[str, Any] = {}
    macro_c_yr = []
    macro_b_yr = []
    bs_c_yr = []
    bs_b_yr = []
    ll_c_yr = []
    ll_b_yr = []
    cls_delta_sum = {int(c): 0.0 for c in range(n_classes)}
    cls_valid_yr_cnt = {int(c): 0 for c in range(n_classes)}

    for yr in val_years:
        m = (years == yr)
        y_m, w_m, Pc_m, Pb_m = y[m], w[m], P_cand[m], P_base[m]
        cls_auc_c = {}
        cls_auc_b = {}
        for c in range(n_classes):
            yc = (y_m == c).astype(np.int64)
            ac = weighted_auc_np(yc, Pc_m[:, c], w_m)
            ab = weighted_auc_np(yc, Pb_m[:, c], w_m)
            cls_auc_c[str(c)] = float(ac) if math.isfinite(ac) else None
            cls_auc_b[str(c)] = float(ab) if math.isfinite(ab) else None
            if math.isfinite(ac) and math.isfinite(ab):
                cls_delta_sum[c] += float(ac - ab)
                cls_valid_yr_cnt[c] += 1
        mc = float(np.mean([cls_auc_c[str(c)] for c in active_ovr_classes]))
        mb = float(np.mean([cls_auc_b[str(c)] for c in active_ovr_classes]))
        bsc = weighted_brier_multiclass_np(y_m, Pc_m, w_m, n_classes=n_classes)
        bsb = weighted_brier_multiclass_np(y_m, Pb_m, w_m, n_classes=n_classes)
        llc = weighted_logloss_multiclass_np(y_m, Pc_m, w_m)
        llb = weighted_logloss_multiclass_np(y_m, Pb_m, w_m)
        macro_c_yr.append(mc)
        macro_b_yr.append(mb)
        bs_c_yr.append(bsc)
        bs_b_yr.append(bsb)
        ll_c_yr.append(llc)
        ll_b_yr.append(llb)
        per_yr_info[str(yr)] = {
            "macro_ovr_auc_cand": mc,
            "macro_ovr_auc_base": mb,
            "delta_macro_ovr_auc": mc - mb,
            "brier_4state_cand": bsc,
            "brier_4state_base": bsb,
            "brier_skill_4state": (1.0 - bsc / bsb) if bsb > 1e-15 else 0.0,
            "logloss_4state_cand": llc,
            "logloss_4state_base": llb,
            "per_class_auc_cand": cls_auc_c,
            "per_class_auc_base": cls_auc_b,
        }

    delta_macro_pt = float(np.mean(macro_c_yr) - np.mean(macro_b_yr))
    mean_bs_c = float(np.mean(bs_c_yr))
    mean_bs_b = float(np.mean(bs_b_yr))
    brier_skill_pt = (1.0 - mean_bs_c / mean_bs_b) if mean_bs_b > 1e-15 else 0.0
    per_cls_delta_mean = {
        str(c): (cls_delta_sum[c] / float(cls_valid_yr_cnt[c]) if cls_valid_yr_cnt[c] > 0 else None)
        for c in range(n_classes)
    }

    alpha_bonf = ALPHA_FAMILY / float(m_bonf)
    schemes_res: Dict[str, Any] = {}

    for s_idx, (sch_name, cid_all) in enumerate(cluster_schemes.items()):
        rng = np.random.default_rng(seed + 5003 * (s_idx + 1))
        boot_dmacro = np.zeros(B, dtype=np.float64)
        boot_bsc = np.zeros(B, dtype=np.float64)
        boot_bsb = np.zeros(B, dtype=np.float64)
        valid_mask = np.ones(B, dtype=bool)
        yr_cluster_counts: Dict[str, int] = {}

        for yr in val_years:
            m = (years == yr)
            y_m, w_m, Pc_m, Pb_m = y[m], w[m], P_cand[m], P_base[m]
            _, cl_inv = np.unique(cid_all[m], return_inverse=True)
            G = int(cl_inv.max()) + 1
            yr_cluster_counts[str(yr)] = G

            # Precompute sorted AUC structs for active OVR classes
            st_c_list = [_precompute_sorted_auc_struct((y_m == c).astype(np.int64), Pc_m[:, c], w_m, cl_inv) for c in active_ovr_classes]
            st_b_list = [_precompute_sorted_auc_struct((y_m == c).astype(np.int64), Pb_m[:, c], w_m, cl_inv) for c in active_ovr_classes]

            Y_oh = np.zeros((len(y_m), n_classes), dtype=np.float64)
            Y_oh[np.arange(len(y_m)), y_m.astype(np.int64)] = 1.0
            sq_c = np.sum((Pc_m - Y_oh) ** 2, axis=1)
            sq_b = np.sum((Pb_m - Y_oh) ** 2, axis=1)
            w_cl = np.bincount(cl_inv, weights=w_m, minlength=G)
            bsc_cl = np.bincount(cl_inv, weights=w_m * sq_c, minlength=G)
            bsb_cl = np.bincount(cl_inv, weights=w_m * sq_b, minlength=G)

            for start in range(0, B, chunk_size):
                end = min(B, start + chunk_size)
                bc = end - start
                draws = rng.integers(0, G, size=(bc, G))
                mult = np.zeros((bc, G), dtype=np.float64)
                np.add.at(mult, (np.arange(bc)[:, None], draws), 1.0)

                dm_chunk = np.zeros(bc, dtype=np.float64)
                ok = np.ones(bc, dtype=bool)
                for ci in range(n_cls_act):
                    ac_b = _eval_auc_boot_chunk(st_c_list[ci], mult)
                    ab_b = _eval_auc_boot_chunk(st_b_list[ci], mult)
                    dc_b = ac_b - ab_b
                    ok &= np.isfinite(dc_b)
                    dm_chunk += np.where(np.isfinite(dc_b), dc_b, 0.0) / float(n_cls_act)

                wt_b = mult @ w_cl
                bsc_b = (mult @ bsc_cl) / np.maximum(wt_b, 1e-15)
                bsb_b = (mult @ bsb_cl) / np.maximum(wt_b, 1e-15)
                ok &= (wt_b > 0.0)

                valid_mask[start:end] &= ok
                boot_dmacro[start:end] += np.where(ok, dm_chunk, 0.0) / float(n_yr)
                boot_bsc[start:end] += np.where(ok, bsc_b, 0.0) / float(n_yr)
                boot_bsb[start:end] += np.where(ok, bsb_b, 0.0) / float(n_yr)

        v_idx = np.flatnonzero(valid_mask)
        n_valid = int(v_idx.size)
        dm_v = boot_dmacro[v_idx]
        bs_v = 1.0 - (boot_bsc[v_idx] / np.maximum(boot_bsb[v_idx], 1e-15))

        p_dm = float(1 + int(np.sum((dm_v - delta_macro_pt) >= delta_macro_pt))) / float(1 + n_valid)
        p_bs = float(1 + int(np.sum((bs_v - brier_skill_pt) >= brier_skill_pt))) / float(1 + n_valid)

        schemes_res[sch_name] = {
            "n_boot_requested": B,
            "n_valid": n_valid,
            "valid_rate": float(n_valid) / float(B),
            "clusters_per_year": yr_cluster_counts,
            "delta_macro_ovr_auc": {
                "point": delta_macro_pt,
                "boot_se": float(np.std(dm_v, ddof=1)),
                "ci_95_two_sided": [float(np.quantile(dm_v, 0.025)), float(np.quantile(dm_v, 0.975))],
                "lb_1s_95_nominal": float(np.quantile(dm_v, ALPHA_FAMILY)),
                "lb_1s_95_bonferroni_m6": float(np.quantile(dm_v, alpha_bonf)),
                "p_one_sided_centered": p_dm,
            },
            "brier_skill_4state": {
                "point": brier_skill_pt,
                "boot_se": float(np.std(bs_v, ddof=1)),
                "ci_95_two_sided": [float(np.quantile(bs_v, 0.025)), float(np.quantile(bs_v, 0.975))],
                "lb_1s_95_nominal": float(np.quantile(bs_v, ALPHA_FAMILY)),
                "lb_1s_95_bonferroni_m6": float(np.quantile(bs_v, alpha_bonf)),
                "p_one_sided_centered": p_bs,
            },
        }

    cons_dm_lb = min(schemes_res[k]["delta_macro_ovr_auc"]["lb_1s_95_bonferroni_m6"] for k in schemes_res)
    cons_dm_p = max(schemes_res[k]["delta_macro_ovr_auc"]["p_one_sided_centered"] for k in schemes_res)
    cons_bs_lb = min(schemes_res[k]["brier_skill_4state"]["lb_1s_95_bonferroni_m6"] for k in schemes_res)
    cons_bs_p = max(schemes_res[k]["brier_skill_4state"]["p_one_sided_centered"] for k in schemes_res)

    return {
        "active_ovr_classes": list(active_ovr_classes),
        "all_4_columns_retained_in_brier_and_logloss": True,
        "point_delta_macro_ovr_auc": delta_macro_pt,
        "point_mean_macro_ovr_auc_cand": float(np.mean(macro_c_yr)),
        "point_mean_macro_ovr_auc_base": float(np.mean(macro_b_yr)),
        "point_brier_skill_4state": brier_skill_pt,
        "point_mean_brier_4state_cand": mean_bs_c,
        "point_mean_brier_4state_base": mean_bs_b,
        "point_mean_logloss_4state_cand": float(np.mean(ll_c_yr)),
        "point_mean_logloss_4state_base": float(np.mean(ll_b_yr)),
        "per_class_delta_auc": per_cls_delta_mean,
        "min_active_class_delta_auc": min(per_cls_delta_mean[str(c)] for c in active_ovr_classes),
        "per_year": per_yr_info,
        "conservative_3scheme": {
            "delta_macro_ovr_auc_lb_1s_95_bonf_m6": cons_dm_lb,
            "delta_macro_ovr_auc_max_p_one_sided": cons_dm_p,
            "brier_skill_4state_lb_1s_95_bonf_m6": cons_bs_lb,
            "brier_skill_4state_max_p_one_sided": cons_bs_p,
        },
        "schemes": schemes_res,
    }


def walk_forward_fit_predict(
    data_all: Dict[str, np.ndarray],
    model_name: str,
    task: str,
    *,
    val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    inner_start_year: int = 2018,
    c_grid: Sequence[float] = C_GRID,
) -> Dict[str, Any]:
    """Strict purged + whole-cluster block_32 non-splitting walk-forward fit & predict for V0/V1/U1.

    Uses ONLY training-fold Y (`close_ts < val_start_ts` AND `purge_end_ts_h32_plus4 < val_start_ts`
    AND whole-cluster non-straddling blocks). NEVER reads outer validation Y!
    """
    if task not in ("G1", "G2"):
        raise ValueError("task must be G1 or G2")

    years = data_all["year"]
    close_ts = data_all["close_ts"]
    purge_ts = data_all["purge_end_ts_h32_plus4"]
    complete = data_all["h32_complete_window"]
    straddle = data_all["block_32_straddles_fold"]
    b32_uid = data_all["d10_block_32_uid"]
    y_col = data_all["y_clean_adv"] if task == "G1" else data_all["y_fp_4state"]

    # Precompute block min/max close_ts for whole-cluster boundary exclusion
    uniq_b, inv_b = np.unique(b32_uid, return_inverse=True)
    n_b = len(uniq_b)
    b_max_ts = np.full(n_b, -1, dtype=np.int64)
    np.maximum.at(b_max_ts, inv_b, close_ts)
    b_min_ts = np.full(n_b, 10**18, dtype=np.int64)
    np.minimum.at(b_min_ts, inv_b, close_ts)
    row_b_max_ts = b_max_ts[inv_b]
    row_b_min_ts = b_min_ts[inv_b]

    # Wave weight 1/n_wave within scorable non-straddling complete-window block
    scorable_base = complete & (~straddle)
    b_counts = np.bincount(inv_b, weights=scorable_base.astype(np.float64), minlength=n_b)
    w_all = np.where(scorable_base, 1.0 / np.maximum(b_counts[inv_b], 1.0), 0.0)

    def _year_start_ts(yr: int) -> int:
        import datetime as _dt
        return int(_dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=_dt.timezone.utc).timestamp())

    def _slice_data(mask: np.ndarray) -> Dict[str, np.ndarray]:
        return {k: v[mask] for k, v in data_all.items()}

    n_total = len(years)
    if task == "G1":
        out_raw_logit = np.full(n_total, np.nan, dtype=np.float64)
        out_prob = np.full(n_total, np.nan, dtype=np.float64)
    else:
        out_raw_logit = np.full((n_total, 4), np.nan, dtype=np.float64)
        out_prob = np.full((n_total, 4), np.nan, dtype=np.float64)

    fold_audit: Dict[str, Any] = {}

    for v_yr in val_years:
        v_start_ts = _year_start_ts(v_yr)
        # Outer train: strictly before v_start_ts, purged H32+4 before v_start_ts, whole block before v_start_ts
        tr_mask = (
            scorable_base
            & (close_ts < v_start_ts)
            & (purge_ts > 0)
            & (purge_ts < v_start_ts)
            & (row_b_max_ts < v_start_ts)
            & (y_col >= 0)
        )
        # Outer val: strictly in v_yr, non-straddling complete window (NEVER touches y_col!)
        va_mask = scorable_base & (years == v_yr) & (row_b_min_ts >= v_start_ts)

        # Inner walk-forward folds: iv in range(inner_start_year, v_yr)
        inner_years = list(range(inner_start_year, v_yr))
        c_brier_scores: Dict[float, float] = {}
        c_oof_logits: Dict[float, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

        for c_val in c_grid:
            oof_z_list = []
            oof_y_list = []
            oof_w_list = []
            iv_briers = []
            for iv in inner_years:
                iv_start = _year_start_ts(iv)
                itr = (
                    scorable_base
                    & (close_ts < iv_start)
                    & (purge_ts > 0)
                    & (purge_ts < iv_start)
                    & (row_b_max_ts < iv_start)
                    & (y_col >= 0)
                )
                iva = scorable_base & (years == iv) & (row_b_min_ts >= iv_start) & (y_col >= 0)
                if not (np.any(itr) and np.any(iva)):
                    continue
                db = CausalDesignBuilder(model_name)
                X_itr = db.fit_transform(_slice_data(itr), w_all[itr])
                X_iva = db.transform(_slice_data(iva))
                y_itr = y_col[itr]
                w_itr = w_all[itr]
                y_iva = y_col[iva]
                w_iva = w_all[iva]
                if task == "G1":
                    b0, beta = fit_l2_logistic_irls(X_itr, y_itr, w_itr, c_val)
                    z_iva = b0 + X_iva @ beta
                    p_iva = _sigmoid(z_iva)
                    iv_briers.append(weighted_brier_binary_np(y_iva, p_iva, w_iva))
                else:
                    b0, Beta = fit_l2_multinomial_irls(X_itr, y_itr, w_itr, c_val, n_classes=4)
                    z_iva = b0[None, :] + X_iva @ Beta.T
                    p_iva = _softmax(z_iva)
                    iv_briers.append(weighted_brier_multiclass_np(y_iva, p_iva, w_iva, n_classes=4))
                oof_z_list.append(z_iva)
                oof_y_list.append(y_iva)
                oof_w_list.append(w_iva)
            c_brier_scores[float(c_val)] = float(np.mean(iv_briers)) if iv_briers else float("inf")
            if oof_z_list:
                c_oof_logits[float(c_val)] = (
                    np.concatenate(oof_z_list, axis=0),
                    np.concatenate(oof_y_list, axis=0),
                    np.concatenate(oof_w_list, axis=0),
                )

        # Select C* minimizing inner wave-weighted Brier (tie -> smaller C)
        best_c = min(c_grid, key=lambda c: (round(c_brier_scores[float(c)], 12), float(c)))
        oof_z, oof_y, oof_w = c_oof_logits[float(best_c)]

        # Refit on full outer train fold
        db_outer = CausalDesignBuilder(model_name)
        X_tr = db_outer.fit_transform(_slice_data(tr_mask), w_all[tr_mask])
        X_va = db_outer.transform(_slice_data(va_mask))
        y_tr = y_col[tr_mask]
        w_tr = w_all[tr_mask]

        if task == "G1":
            cal_info = fit_oof_logistic_calibrator(oof_z, oof_y, oof_w)
            b0, beta = fit_l2_logistic_irls(X_tr, y_tr, w_tr, best_c)
            z_va = b0 + X_va @ beta
            p_va = _sigmoid(cal_info["a"] * z_va + cal_info["b"])
            out_raw_logit[va_mask] = z_va
            out_prob[va_mask] = p_va
        else:
            cal_info = fit_oof_temperature_scaler(oof_z, oof_y, oof_w)
            b0, Beta = fit_l2_multinomial_irls(X_tr, y_tr, w_tr, best_c, n_classes=4)
            z_va = b0[None, :] + X_va @ Beta.T
            p_va = _softmax(z_va / float(cal_info["T"]))
            out_raw_logit[va_mask] = z_va
            out_prob[va_mask] = p_va

        fold_audit[str(v_yr)] = {
            "train_rows": int(np.sum(tr_mask)),
            "train_blocks": int(len(np.unique(b32_uid[tr_mask]))),
            "val_rows": int(np.sum(va_mask)),
            "val_blocks": int(len(np.unique(b32_uid[va_mask]))),
            "inner_years": inner_years,
            "c_grid_brier": {str(k): v for k, v in c_brier_scores.items()},
            "selected_C": float(best_c),
            "calibration": cal_info,
            "train_max_close_ts": int(np.max(close_ts[tr_mask])),
            "train_max_purge_end_ts": int(np.max(purge_ts[tr_mask])),
            "val_min_close_ts": int(np.min(close_ts[va_mask])),
            "zero_block_overlap_verified": int(len(set(b32_uid[tr_mask].tolist()) & set(b32_uid[va_mask].tolist()))) == 0,
        }

    return {
        "model_name": model_name,
        "task": task,
        "raw_logit": out_raw_logit,
        "prob": out_prob,
        "w_all": w_all,
        "fold_audit": fold_audit,
    }
