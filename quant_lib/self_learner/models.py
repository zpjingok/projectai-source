"""Discrete-time competing-risks model, algebraic symmetric double-gate scorer,
mirrored Track B rule distillation, fixed-horizon 3-class & quantile honesty checks,
and direction-agnostic volatility-clustering baseline (v5.4).

Re-Audit Fixes Applied (v5.4):
- [CE-1]: Fits horizon-aligned timeout residual regressors `timeout_regs_[h]` with
  `fit_intercept=True` (strictly mirror-invariant on paired `[X, R(X)]` while preserving
  positive conditional timeout drift on asymmetric barriers such as `1.5:0.75`), clips to
  `[-sl_mult, +tp_mult]` instead of hardcoded `[-1, +1]`, and adds matching intercept-enabled
  timeout residual scoring (`predict_net_edge`) to `FixedHorizonThreeClassModel`.
"""
from __future__ import annotations

import re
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
    """Expand episodes into exact discrete-time competing-risks person-period rows (v5.3 Fix #1).

    Mathematical guarantee:
    For episode `i` with constant predictable weight `w_i` and realized stopping time `k_i`:
    - Generates `k_i` rows for `s = 1..k_i`.
    - Row weight is strictly constant `w_i` (NEVER divided by future `k_i`!), so maximizing the
      weighted multinomial cross-entropy recovers the EXACT discrete-time competing-risks MLE:
        sum_{s=1}^{k_i-1} ln(1 - h_s^+ - h_s^-) + I[TP] ln(h_{k_i}^+) + I[SL] ln(h_{k_i}^-)
        + I[cens] ln(1 - h_{k_i}^+ - h_{k_i}^-).
    - Appends free step baseline intercepts (`max_horizon` one-hot dims) + `is_late` (`s > early_cutoff`).
    """
    n_ep, n_feat = X.shape
    n_step_cols = max(0, int(max_horizon) - 1)
    _ = early_cutoff
    if n_ep == 0:
        return (
            np.empty((0, n_feat + n_step_cols), dtype=np.float64),
            np.empty(0, dtype=np.int8),
            np.empty(0, dtype=np.float64),
        )
    w_arr = np.asarray(episode_weights, dtype=np.float64)
    keep_ep = np.isfinite(w_arr) & (w_arr > 0.0)
    if not np.any(keep_ep):
        return (
            np.empty((0, n_feat + n_step_cols), dtype=np.float64),
            np.empty(0, dtype=np.int8),
            np.empty(0, dtype=np.float64),
        )
    X_use = X[keep_ep]
    ec_use = np.asarray(event_code, dtype=np.int8)[keep_ep]
    w_use = w_arr[keep_ep]
    steps_int = np.clip(np.asarray(event_step, dtype=np.int64)[keep_ep], 1, max_horizon)
    total_rows = int(np.sum(steps_int))
    if total_rows == 0:
        return (
            np.empty((0, n_feat + n_step_cols), dtype=np.float64),
            np.empty(0, dtype=np.int8),
            np.empty(0, dtype=np.float64),
        )

    # v5.6/v5.8.4 Vectorized full-rank expansion (drops step-0 reference & redundant is_late main effect)
    ep_ids = np.repeat(np.arange(X_use.shape[0], dtype=np.int64), steps_int)
    end_pos = np.cumsum(steps_int)
    start_pos = end_pos - steps_int
    row_idx = np.arange(total_rows, dtype=np.int64)
    step_idx = row_idx - np.repeat(start_pos, steps_int)

    X_exp = np.zeros((total_rows, n_feat + n_step_cols), dtype=np.float64)
    X_exp[:, :n_feat] = X_use[ep_ids]
    non_base = step_idx > 0
    if n_step_cols > 0 and np.any(non_base):
        X_exp[row_idx[non_base], n_feat + step_idx[non_base] - 1] = 1.0

    w_exp = w_use[ep_ids]
    y_exp = np.zeros(total_rows, dtype=np.int8)
    last_rows = end_pos - 1
    y_exp[last_rows[ec_use == 1]] = 1
    y_exp[last_rows[ec_use == -1]] = 2

    return X_exp, y_exp, w_exp


@dataclass
class CIFPrediction:
    """Cumulative incidence curves across steps 1..max_horizon."""

    f_plus: np.ndarray            # shape (N, max_horizon): P(TP first within <= h)
    f_minus: np.ndarray           # shape (N, max_horizon): P(SL first within <= h)
    survival: np.ndarray          # shape (N, max_horizon): P(still alive / censored at h)
    p_move: np.ndarray            # shape (N, max_horizon): f_plus + f_minus
    p_dir_given_move: np.ndarray  # shape (N, max_horizon): f_plus / (f_plus + f_minus)

    def expected_edge_at(
        self,
        horizon: int,
        tp_mult: float,
        sl_mult: float,
        cost_sigma: float | np.ndarray,
        timeout_ret_sigma: float | np.ndarray = 0.0,
    ) -> np.ndarray:
        """Expected net barrier payoff at `horizon` (1-indexed), deducting real friction
        AND accounting for survival-weighted timeout residual value (v5.3 Audit Fix #3).
        """
        idx = horizon - 1
        return (
            tp_mult * self.f_plus[:, idx]
            - sl_mult * self.f_minus[:, idx]
            + self.survival[:, idx] * timeout_ret_sigma
            - cost_sigma
        )


class DiscreteCompetingRisksModel:
    """Discrete-time competing-risks model sharing one hazard curve across H in (3, 5, 8, 12)."""

    def __init__(
        self,
        *,
        backend: str = "logistic",
        max_horizon: int = 12,
        early_cutoff: int = 4,
        max_depth: int = 3,
        min_samples_leaf_frac: float = 0.02,
        l2_reg: float = 5.0,
        learning_rate: float = 0.05,
        max_iter: int = 120,
        random_state: int = 42,
    ) -> None:
        if backend not in ("logistic", "hgb"):
            raise ValueError("backend must be 'logistic' or 'hgb'")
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
        self.timeout_reg_: Ridge | None = None
        self.timeout_regs_: dict[int, Ridge] = {}
        self.timeout_fallbacks_: dict[int, float] = {}
        self.realized_tp_mult_by_h_: dict[int, float] = {}
        self.realized_sl_mult_by_h_: dict[int, float] = {}
        self.classes_: np.ndarray = np.array([0, 1, 2], dtype=np.int8)
        self.n_features_: int = 0

    @staticmethod
    def _compute_realized_payoffs(
        ec: np.ndarray,
        gr: np.ndarray,
        w: np.ndarray,
        min_count: int = 20,
    ) -> tuple[float | None, float | None]:
        """Zero-parameter empirical gap-slippage payoff means on symmetric train pool."""
        pos_w = np.isfinite(w) & (w > 0.0)
        tp_m = (ec == 1) & np.isfinite(gr) & pos_w
        sl_m = (ec == -1) & np.isfinite(gr) & pos_w
        tp_val: float | None = None
        sl_val: float | None = None
        if int(np.sum(tp_m)) >= min_count:
            wt = w[tp_m]
            wsum = float(np.sum(wt))
            tp_val = float(np.sum(wt * gr[tp_m]) / wsum) if wsum > EPS else float(np.mean(gr[tp_m]))
        if int(np.sum(sl_m)) >= min_count:
            ws = w[sl_m]
            wsum = float(np.sum(ws))
            sl_val = float(np.sum(ws * (-gr[sl_m])) / wsum) if wsum > EPS else float(np.mean(-gr[sl_m]))
        return tp_val, sl_val

    def _augment_linear_interactions(self, X_exp: np.ndarray) -> np.ndarray:
        """For logistic backend, add early/late interaction with input features without collinear main effect (v5.8.4)."""
        if self.backend != "logistic":
            return X_exp
        n_f = self.n_features_
        n_rows = X_exp.shape[0]
        n_step_cols = max(0, self.max_horizon - 1)
        if self.early_cutoff <= 0:
            is_late = np.ones((n_rows, 1), dtype=np.float64)
        elif self.early_cutoff >= self.max_horizon or n_step_cols == 0:
            is_late = np.zeros((n_rows, 1), dtype=np.float64)
        else:
            start_col = n_f + self.early_cutoff - 1
            is_late = np.sum(X_exp[:, start_col : n_f + n_step_cols], axis=1, keepdims=True)
        return np.hstack([X_exp, X_exp[:, :n_f] * is_late])

    def _fit_single_timeout_reg(
        self,
        X: np.ndarray,
        ec: np.ndarray,
        gr: np.ndarray,
        w: np.ndarray,
    ) -> tuple[Ridge | None, float]:
        cens = (ec == 0) & np.isfinite(gr) & np.isfinite(w) & (w > 0.0)
        n_c = int(np.sum(cens))
        if n_c == 0:
            return None, 0.0
        wc = w[cens]
        wsum = float(np.sum(wc))
        mean_val = float(np.sum(wc * gr[cens]) / wsum) if wsum > EPS else float(np.mean(gr[cens]))
        if n_c < 30:
            return None, mean_val
        reg = Ridge(alpha=max(20.0, self.l2_reg * 10.0), fit_intercept=True)
        reg.fit(X[cens], gr[cens], sample_weight=wc)
        return reg, mean_val

    def fit(
        self,
        X: np.ndarray,
        event_code: np.ndarray,
        event_step: np.ndarray,
        episode_weights: np.ndarray | None = None,
        gross_ret_sigma: np.ndarray | None = None,
        *,
        event_code_by_h: dict[int, np.ndarray] | None = None,
        gross_ret_by_h: dict[int, np.ndarray] | None = None,
    ) -> "DiscreteCompetingRisksModel":
        n_ep, n_f = X.shape
        self.n_features_ = n_f
        w = (
            np.ones(n_ep, dtype=np.float64)
            if episode_weights is None
            else np.asarray(episode_weights, dtype=np.float64)
        )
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
                solver="newton-cg",
                tol=1e-12,
                max_iter=200,
                random_state=self.random_state,
            )
            clf.fit(X_fit, y_exp, sample_weight=w_exp)

        self.model_ = clf
        self.classes_ = np.asarray(clf.classes_, dtype=np.int8)

        # Fit horizon-aligned intercept-enabled timeout residual regressors (v5.4 [CE-1])
        # + zero-parameter empirical gap-slippage payoff calibration (v5.7)
        self.timeout_regs_ = {}
        self.timeout_fallbacks_ = {}
        self.realized_tp_mult_by_h_ = {}
        self.realized_sl_mult_by_h_ = {}
        self.timeout_reg_ = None
        if event_code_by_h is not None and gross_ret_by_h is not None:
            for hh in sorted(event_code_by_h.keys()):
                if hh in gross_ret_by_h:
                    reg_h, fb_h = self._fit_single_timeout_reg(X, event_code_by_h[hh], gross_ret_by_h[hh], w)
                    self.timeout_fallbacks_[int(hh)] = fb_h
                    if reg_h is not None:
                        self.timeout_regs_[int(hh)] = reg_h
                    tp_h, sl_h = self._compute_realized_payoffs(event_code_by_h[hh], gross_ret_by_h[hh], w)
                    if tp_h is not None:
                        self.realized_tp_mult_by_h_[int(hh)] = tp_h
                    if sl_h is not None:
                        self.realized_sl_mult_by_h_[int(hh)] = sl_h
        if gross_ret_sigma is not None:
            if self.max_horizon not in self.timeout_fallbacks_:
                reg_m, fb_m = self._fit_single_timeout_reg(X, event_code, gross_ret_sigma, w)
                self.timeout_fallbacks_[self.max_horizon] = fb_m
                if reg_m is not None:
                    self.timeout_regs_[self.max_horizon] = reg_m
            if self.max_horizon not in self.realized_tp_mult_by_h_ or self.max_horizon not in self.realized_sl_mult_by_h_:
                tp_m, sl_m = self._compute_realized_payoffs(event_code, gross_ret_sigma, w)
                if tp_m is not None and self.max_horizon not in self.realized_tp_mult_by_h_:
                    self.realized_tp_mult_by_h_[self.max_horizon] = tp_m
                if sl_m is not None and self.max_horizon not in self.realized_sl_mult_by_h_:
                    self.realized_sl_mult_by_h_[self.max_horizon] = sl_m
        self.timeout_reg_ = self.timeout_regs_.get(self.max_horizon)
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
        long_gross_ret: np.ndarray | None = None,
        short_gross_ret: np.ndarray | None = None,
        *,
        long_code_by_h: dict[int, np.ndarray] | None = None,
        short_code_by_h: dict[int, np.ndarray] | None = None,
        long_gross_by_h: dict[int, np.ndarray] | None = None,
        short_gross_by_h: dict[int, np.ndarray] | None = None,
    ) -> "DiscreteCompetingRisksModel":
        """Fit single unified model on paired long (X) and mirrored short (R(X)) perspectives.

        For `hgb`, deterministically caps paired episodes so total expanded rows stay <= 180,000
        (below sklearn's 200k random bin-subsampling threshold), keeping exact pair symmetry.
        """
        n = X.shape[0]
        wl = np.ones(n, dtype=np.float64) if long_weights is None else np.asarray(long_weights, dtype=np.float64)
        ws = np.ones(n, dtype=np.float64) if short_weights is None else np.asarray(short_weights, dtype=np.float64)

        idx = np.arange(n, dtype=np.int64)
        # v5.6: Deterministic paired subsampling cap for BOTH backends
        # - hgb: <= 180,000 expanded rows (strictly below sklearn's 200k random bin-sampling threshold)
        # - logistic: <= 1,500,000 expanded rows (prevents OOM on multi-year 5m pools while preserving symmetry)
        row_cap = 180_000 if self.backend == "hgb" else 1_500_000
        ls_c = np.clip(long_step, 1, self.max_horizon)
        ss_c = np.clip(short_step, 1, self.max_horizon)
        est_rows = int(np.sum(ls_c) + np.sum(ss_c))
        if est_rows > row_cap and n > 1000:
            keep_n = max(1000, int(n * (float(row_cap) / float(est_rows))))
            idx = np.linspace(0, n - 1, keep_n, dtype=np.int64)
            # Closed-loop shrink lock: guarantees expanded rows strictly <= row_cap even on skewed survival lengths
            while idx.size > 1000 and int(np.sum(ls_c[idx]) + np.sum(ss_c[idx])) > row_cap:
                next_n = max(1000, int(idx.size * 0.90))
                if next_n >= idx.size:
                    next_n = max(1000, idx.size - 1)
                idx = np.linspace(0, n - 1, next_n, dtype=np.int64)

        Xs = X[idx]
        X_ref = Xs * parity.astype(np.float64)
        X_both = np.vstack([Xs, X_ref])
        code_both = np.concatenate([long_code[idx], short_code[idx]])
        step_both = np.concatenate([long_step[idx], short_step[idx]])
        w_both = np.concatenate([wl[idx], ws[idx]])
        gr_both = (
            np.concatenate([long_gross_ret[idx], short_gross_ret[idx]])
            if (long_gross_ret is not None and short_gross_ret is not None)
            else None
        )
        ec_by_h_both: dict[int, np.ndarray] | None = None
        gr_by_h_both: dict[int, np.ndarray] | None = None
        if (
            long_code_by_h is not None
            and short_code_by_h is not None
            and long_gross_by_h is not None
            and short_gross_by_h is not None
        ):
            ec_by_h_both = {}
            gr_by_h_both = {}
            for hh in sorted(long_code_by_h.keys()):
                if hh in short_code_by_h and hh in long_gross_by_h and hh in short_gross_by_h:
                    ec_by_h_both[int(hh)] = np.concatenate([long_code_by_h[hh][idx], short_code_by_h[hh][idx]])
                    gr_by_h_both[int(hh)] = np.concatenate([long_gross_by_h[hh][idx], short_gross_by_h[hh][idx]])
        return self.fit(
            X_both,
            code_both,
            step_both,
            w_both,
            gross_ret_sigma=gr_both,
            event_code_by_h=ec_by_h_both,
            gross_ret_by_h=gr_by_h_both,
        )

    def predict_timeout_residual(
        self,
        X: np.ndarray,
        *,
        horizon: int | None = None,
        clip_lo: float = -2.0,
        clip_hi: float = 2.0,
    ) -> np.ndarray:
        h_key = self.max_horizon if horizon is None else int(horizon)
        reg = self.timeout_regs_.get(h_key)
        if reg is not None:
            return np.clip(reg.predict(X), clip_lo, clip_hi)
        if h_key in self.timeout_fallbacks_:
            return np.full(X.shape[0], float(np.clip(self.timeout_fallbacks_[h_key], clip_lo, clip_hi)), dtype=np.float64)
        if self.timeout_reg_ is not None:
            return np.clip(self.timeout_reg_.predict(X), clip_lo, clip_hi)
        if self.max_horizon in self.timeout_fallbacks_:
            return np.full(
                X.shape[0], float(np.clip(self.timeout_fallbacks_[self.max_horizon], clip_lo, clip_hi)), dtype=np.float64
            )
        return np.zeros(X.shape[0], dtype=np.float64)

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

        n_step_cols = max(0, H - 1)
        base_buf = np.zeros((n, n_f + n_step_cols), dtype=np.float64)
        base_buf[:, :n_f] = X

        for s in range(H):
            base_buf[:, n_f:] = 0.0
            if s > 0 and n_step_cols > 0:
                base_buf[:, n_f + s - 1] = 1.0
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
            hp = np.clip(h_plus[:, s], 0.0, 1.0)
            hm = np.clip(h_minus[:, s], 0.0, 1.0)
            tot = hp + hm
            scale = np.where(tot > 1.0, 1.0 / np.maximum(tot, EPS), 1.0)
            hp *= scale
            hm *= scale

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

    def predict_net_edge(
        self,
        X: np.ndarray,
        *,
        horizon: int,
        tp_mult: float,
        sl_mult: float,
        cost_sigma: float | np.ndarray,
    ) -> tuple[np.ndarray, CIFPrediction]:
        h_key = int(horizon)
        eff_tp = max(float(tp_mult), float(self.realized_tp_mult_by_h_.get(h_key, tp_mult)))
        eff_sl = max(float(sl_mult), float(self.realized_sl_mult_by_h_.get(h_key, sl_mult)))
        cif = self.predict_cif(X)
        to_ret = self.predict_timeout_residual(
            X, horizon=horizon, clip_lo=-eff_sl, clip_hi=eff_tp
        )
        edge = cif.expected_edge_at(horizon, eff_tp, eff_sl, cost_sigma, timeout_ret_sigma=to_ret)
        return edge, cif

    def predict_mirrored_net_edge(
        self,
        X: np.ndarray,
        X_ref: np.ndarray,
        *,
        horizon: int,
        tp_mult: float,
        sl_mult: float,
        cost_long: float | np.ndarray,
        cost_short: float | np.ndarray,
    ) -> tuple[np.ndarray, CIFPrediction, np.ndarray, CIFPrediction]:
        """Paired long/short CIF & net-edge prediction with exact 1:1 barrier algebraic mirror symmetrization (v5.8.4 Patch 6.2)."""
        if abs(float(tp_mult) - float(sl_mult)) > 1e-9:
            el, cif_l = self.predict_net_edge(
                X, horizon=horizon, tp_mult=tp_mult, sl_mult=sl_mult, cost_sigma=cost_long
            )
            es, cif_s = self.predict_net_edge(
                X_ref, horizon=horizon, tp_mult=tp_mult, sl_mult=sl_mult, cost_sigma=cost_short
            )
            return el, cif_l, es, cif_s

        h_key = int(horizon)
        eff_tp = max(float(tp_mult), float(self.realized_tp_mult_by_h_.get(h_key, tp_mult)))
        eff_sl = max(float(sl_mult), float(self.realized_sl_mult_by_h_.get(h_key, sl_mult)))
        eff_sym = 0.5 * (eff_tp + eff_sl)

        raw_l = self.predict_cif(X)
        raw_s = self.predict_cif(X_ref)

        fp_l = 0.5 * (raw_l.f_plus + raw_s.f_minus)
        fm_l = 0.5 * (raw_l.f_minus + raw_s.f_plus)
        sv_l = np.clip(1.0 - fp_l - fm_l, 0.0, 1.0)
        pm_l = fp_l + fm_l
        pd_l = np.where(pm_l > EPS, fp_l / np.maximum(pm_l, EPS), 0.5)

        fp_s = fm_l.copy()
        fm_s = fp_l.copy()
        sv_s = sv_l.copy()
        pm_s = pm_l.copy()
        pd_s = np.where(pm_s > EPS, fp_s / np.maximum(pm_s, EPS), 0.5)

        cif_l = CIFPrediction(f_plus=fp_l, f_minus=fm_l, survival=sv_l, p_move=pm_l, p_dir_given_move=pd_l)
        cif_s = CIFPrediction(f_plus=fp_s, f_minus=fm_s, survival=sv_s, p_move=pm_s, p_dir_given_move=pd_s)

        to_raw_l = self.predict_timeout_residual(X, horizon=horizon, clip_lo=-eff_sym, clip_hi=eff_sym)
        to_raw_s = self.predict_timeout_residual(X_ref, horizon=horizon, clip_lo=-eff_sym, clip_hi=eff_sym)
        to_l = 0.5 * (to_raw_l - to_raw_s)
        to_s = -to_l

        edge_l = cif_l.expected_edge_at(horizon, eff_sym, eff_sym, cost_long, timeout_ret_sigma=to_l)
        edge_s = cif_s.expected_edge_at(horizon, eff_sym, eff_sym, cost_short, timeout_ret_sigma=to_s)
        return edge_l, cif_l, edge_s, cif_s


# ---------------------------------------------------------------------------
# Symmetric Double-Gate Decision Wrapper
# ---------------------------------------------------------------------------

@dataclass
class SymmetricDoubleGateDecision:
    g_long: np.ndarray
    g_short: np.ndarray
    s_sym: np.ndarray
    signal: np.ndarray  # int8: +1 long, -1 short, 0 flat


def apply_symmetric_double_gate(
    g_long: np.ndarray,
    g_short: np.ndarray,
    *,
    tau_abs: float = 0.0,
    tau_diff: float = 0.05,
    allow_tie_at_positive_threshold: bool = False,
) -> SymmetricDoubleGateDecision:
    if tau_abs < 0.0:
        raise ValueError("tau_abs must be >= 0.0 to prevent negative-expectation entries")
    gl = np.asarray(g_long, dtype=np.float64)
    gs = np.asarray(g_short, dtype=np.float64)
    diff = gl - gs
    sig = np.zeros(gl.shape[0], dtype=np.int8)
    if allow_tie_at_positive_threshold and np.isfinite(tau_diff) and float(tau_diff) > 1e-9:
        thr_d = float(tau_diff) - 1e-12
        sig[(gl > tau_abs) & (diff >= thr_d)] = 1
        sig[(gs > tau_abs) & ((-diff) >= thr_d)] = -1
    else:
        sig[(gl > tau_abs) & (diff > tau_diff)] = 1
        sig[(gs > tau_abs) & ((-diff) > tau_diff)] = -1
    return SymmetricDoubleGateDecision(g_long=gl, g_short=gs, s_sym=diff, signal=sig)


def calibrate_double_gate_thresholds(
    g_long: np.ndarray,
    g_short: np.ndarray,
    *,
    target_coverage: float = 0.10,
    min_tau_abs: float = 0.0,
) -> tuple[float, float]:
    abs_diff = np.abs(g_long - g_short)
    max_side = np.maximum(g_long, g_short)
    eligible = abs_diff[max_side > min_tau_abs]
    if eligible.size == 0:
        return float(min_tau_abs), float("inf")
    q = max(0.0, min(1.0, 1.0 - target_coverage))
    tau_diff = float(np.quantile(eligible, q))
    return float(min_tau_abs), max(0.0, tau_diff)


# ---------------------------------------------------------------------------
# Track B: Mirrored Shallow Distilled Rule Tree (v5.3 Audit Fix #5)
# ---------------------------------------------------------------------------

class DistilledRuleTreeScorer:
    """Single shallow decision tree (max_depth <= 3) trained on MIRRORED [X, R(X)] data."""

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

    def fit_mirrored(
        self,
        X: np.ndarray,
        parity: np.ndarray,
        g_long: np.ndarray,
        g_short: np.ndarray,
        feature_names: Sequence[str],
        long_weight: np.ndarray | None = None,
        short_weight: np.ndarray | None = None,
    ) -> "DistilledRuleTreeScorer":
        """Train on concatenated `[X, R(X)]` so distilled rules are strictly P -> P' invariant."""
        X_ref = X * parity.astype(np.float64)
        X_both = np.vstack([X, X_ref])
        y_both = np.concatenate([g_long, g_short])
        wl = np.ones(X.shape[0], dtype=np.float64) if long_weight is None else np.asarray(long_weight, dtype=np.float64)
        ws = np.ones(X.shape[0], dtype=np.float64) if short_weight is None else np.asarray(short_weight, dtype=np.float64)
        w_both = np.concatenate([wl, ws])
        ok = np.isfinite(y_both) & np.isfinite(w_both) & (w_both > 0.0)
        X_use = X_both[ok] if np.any(ok) else X_both
        y_use = y_both[ok] if np.any(ok) else np.nan_to_num(y_both, nan=0.0)
        w_use = w_both[ok] if np.any(ok) else np.ones(X_both.shape[0], dtype=np.float64)

        min_leaf = max(25, int(round(self.min_samples_leaf_frac * max(1, X_use.shape[0]))))
        self.feature_names_ = list(feature_names)
        self.tree_ = DecisionTreeRegressor(
            max_depth=self.max_depth,
            min_samples_leaf=min_leaf,
            random_state=self.random_state,
        )
        self.tree_.fit(X_use, y_use, sample_weight=w_use)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self.tree_ is None:
            raise RuntimeError("DistilledRuleTreeScorer not fitted")
        return self.tree_.predict(X)

    def export_rules_text(self, preprocessor: Any | None = None) -> str:
        if self.tree_ is None:
            return ""
        raw_txt = export_text(self.tree_, feature_names=self.feature_names_, decimals=3)
        if preprocessor is None:
            return raw_txt
        keep_names = getattr(preprocessor, "keep_names", None)
        centers = getattr(preprocessor, "centers", None)
        scales = getattr(preprocessor, "scales", None)
        if keep_names is None or centers is None or scales is None:
            return raw_txt
        name_to_cs = {
            str(nm): (float(centers[i]), float(scales[i]))
            for i, nm in enumerate(keep_names)
            if i < len(centers) and i < len(scales)
        }
        split_re = re.compile(r"^(\|[- ]+)([A-Za-z0-9_]+)\s+(<=|>)\s+([-+]?\d+(?:\.\d+)?)\s*$")
        out_lines: list[str] = []
        for line in raw_txt.splitlines():
            m = split_re.match(line)
            if m and m.group(2) in name_to_cs:
                prefix, fnm, op, z_str = m.groups()
                c_v, s_v = name_to_cs[fnm]
                raw_thr = c_v + s_v * float(z_str)
                out_lines.append(f"{prefix}{fnm} {op} {z_str}  [raw {op} {raw_thr:.4f}]")
            else:
                out_lines.append(line)
        return "\n".join(out_lines)


# ---------------------------------------------------------------------------
# Competitor: Fixed-Horizon 3-Class Model (Direct Rival to Competing Risks)
# ---------------------------------------------------------------------------

class FixedHorizonThreeClassModel:
    def __init__(self, *, l2_reg: float = 5.0, random_state: int = 42) -> None:
        self.l2_reg = float(l2_reg)
        self.random_state = int(random_state)
        self.clf_: LogisticRegression | None = None
        self.timeout_reg_: Ridge | None = None
        self.timeout_fallback_: float = 0.0
        self.timeout_clip_bound_: float = 6.0
        self.realized_tp_mult_: float | None = None
        self.realized_sl_mult_: float | None = None
        self.classes_: np.ndarray = np.array([-1, 0, 1], dtype=np.int8)

    def fit_mirrored(
        self,
        X: np.ndarray,
        parity: np.ndarray,
        long_code_h: np.ndarray,
        short_code_h: np.ndarray,
        long_weight: np.ndarray | None = None,
        short_weight: np.ndarray | None = None,
        *,
        long_gross_h: np.ndarray | None = None,
        short_gross_h: np.ndarray | None = None,
    ) -> "FixedHorizonThreeClassModel":
        X_both = np.vstack([X, X * parity.astype(np.float64)])
        y_both = np.concatenate([long_code_h, short_code_h])
        wl = np.ones(X.shape[0], dtype=np.float64) if long_weight is None else np.asarray(long_weight, dtype=np.float64)
        ws = np.ones(X.shape[0], dtype=np.float64) if short_weight is None else np.asarray(short_weight, dtype=np.float64)
        w_both = np.concatenate([wl, ws])
        ok = np.isfinite(w_both) & (w_both > 0.0)
        X_fit = X_both[ok] if np.any(ok) else X_both
        y_fit = y_both[ok] if np.any(ok) else y_both
        w_fit = w_both[ok] if np.any(ok) else np.ones(X_both.shape[0], dtype=np.float64)
        self.clf_ = LogisticRegression(
            C=1.0 / max(self.l2_reg, 1e-3),
            solver="newton-cg",
            tol=1e-12,
            max_iter=200,
            random_state=self.random_state,
        )
        self.clf_.fit(X_fit, y_fit, sample_weight=w_fit)
        self.classes_ = np.asarray(self.clf_.classes_, dtype=np.int8)

        # v5.4 [CE-1]: Fit matching intercept-enabled timeout residual on censored set at eval_horizon
        # + v5.7 empirical realized TP/SL payoff means on symmetric train pool
        self.timeout_reg_ = None
        self.timeout_fallback_ = 0.0
        self.timeout_clip_bound_ = 6.0
        self.realized_tp_mult_ = None
        self.realized_sl_mult_ = None
        if long_gross_h is not None and short_gross_h is not None:
            gr_both = np.concatenate([long_gross_h, short_gross_h])
            self.realized_tp_mult_, self.realized_sl_mult_ = DiscreteCompetingRisksModel._compute_realized_payoffs(
                y_both, gr_both, w_both
            )
            cens = (y_both == 0) & np.isfinite(gr_both) & ok
            n_c = int(np.sum(cens))
            if n_c > 0:
                wc = w_both[cens]
                wsum = float(np.sum(wc))
                self.timeout_fallback_ = (
                    float(np.sum(wc * gr_both[cens]) / wsum) if wsum > EPS else float(np.mean(gr_both[cens]))
                )
                # Patch 2B (v5.8.3): Symmetric 99% envelope (>= 6.0) avoids clamping limit-lock tail losses!
                self.timeout_clip_bound_ = max(float(np.percentile(np.abs(gr_both[cens]), 99)), 6.0)
                if n_c >= 30:
                    self.timeout_reg_ = Ridge(alpha=max(20.0, self.l2_reg * 10.0), fit_intercept=True)
                    self.timeout_reg_.fit(X_both[cens], gr_both[cens], sample_weight=wc)
        return self

    def predict_probs(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if self.clf_ is None:
            raise RuntimeError("FixedHorizonThreeClassModel not fitted")
        probs = self.clf_.predict_proba(X)
        cls_list = list(self.classes_)
        p_plus = probs[:, cls_list.index(1)] if 1 in cls_list else np.zeros(X.shape[0])
        p_minus = probs[:, cls_list.index(-1)] if -1 in cls_list else np.zeros(X.shape[0])
        return p_plus, p_minus

    def predict_timeout_residual(
        self, X: np.ndarray, *, clip_lo: float = -2.0, clip_hi: float = 2.0
    ) -> np.ndarray:
        if self.timeout_reg_ is not None:
            return np.clip(self.timeout_reg_.predict(X), clip_lo, clip_hi)
        return np.full(X.shape[0], float(np.clip(self.timeout_fallback_, clip_lo, clip_hi)), dtype=np.float64)

    def predict_net_edge(
        self,
        X: np.ndarray,
        *,
        tp_mult: float,
        sl_mult: float,
        cost_sigma: float | np.ndarray,
    ) -> np.ndarray:
        eff_tp = max(float(tp_mult), float(self.realized_tp_mult_)) if self.realized_tp_mult_ is not None else float(tp_mult)
        eff_sl = max(float(sl_mult), float(self.realized_sl_mult_)) if self.realized_sl_mult_ is not None else float(sl_mult)
        p_plus, p_minus = self.predict_probs(X)
        p_to = np.clip(1.0 - p_plus - p_minus, 0.0, 1.0)
        cb = float(getattr(self, "timeout_clip_bound_", 6.0))
        to_ret = self.predict_timeout_residual(X, clip_lo=-cb, clip_hi=cb)
        return eff_tp * p_plus - eff_sl * p_minus + p_to * to_ret - cost_sigma


# ---------------------------------------------------------------------------
# Honest Quantile Layer & Direction-Agnostic Volatility Move Baseline (v5.3 Fix #4)
# ---------------------------------------------------------------------------

class QuantileHonestyLayer:
    """Predicts median MFE & median MAE to distinguish genuine positive drift from volatility expansion."""

    def __init__(self, *, q_mfe: float = 0.50, q_mae: float = 0.50, l2_reg: float = 5.0, random_state: int = 42) -> None:
        self.q_mfe = q_mfe
        self.q_mae = q_mae
        self.l2_reg = l2_reg
        self.random_state = random_state
        self.reg_mfe_: HistGradientBoostingRegressor | None = None
        self.reg_mae_: HistGradientBoostingRegressor | None = None

    def fit_mirrored(
        self,
        X: np.ndarray,
        parity: np.ndarray,
        mfe_long: np.ndarray,
        mae_long: np.ndarray,
        mfe_short: np.ndarray,
        mae_short: np.ndarray,
        sample_weight: np.ndarray | None = None,
        *,
        long_weight: np.ndarray | None = None,
        short_weight: np.ndarray | None = None,
    ) -> "QuantileHonestyLayer":
        # v5.6/v5.8.4: Deterministic paired subsampling <= 90,000 pairs + NaN/zero-weight unfilled side filtering
        n = X.shape[0]
        wl_raw = long_weight if long_weight is not None else sample_weight
        ws_raw = short_weight if short_weight is not None else sample_weight
        if n > 90_000:
            idx = np.linspace(0, n - 1, 90_000, dtype=np.int64)
            Xs = X[idx]
            ml, mal, ms, mas = mfe_long[idx], mae_long[idx], mfe_short[idx], mae_short[idx]
            wl = np.asarray(wl_raw, dtype=np.float64)[idx] if wl_raw is not None else None
            ws = np.asarray(ws_raw, dtype=np.float64)[idx] if ws_raw is not None else None
        else:
            Xs = X
            ml, mal, ms, mas = mfe_long, mae_long, mfe_short, mae_short
            wl = np.asarray(wl_raw, dtype=np.float64) if wl_raw is not None else None
            ws = np.asarray(ws_raw, dtype=np.float64) if ws_raw is not None else None

        X_both = np.vstack([Xs, Xs * parity.astype(np.float64)])
        mfe_b = np.concatenate([ml, ms])
        mae_b = np.concatenate([mal, mas])
        if wl is not None and ws is not None:
            w_b: np.ndarray | None = np.concatenate([wl, ws])
        else:
            w_b = None
        ok = np.isfinite(mfe_b) & np.isfinite(mae_b)
        if w_b is not None:
            ok &= np.isfinite(w_b) & (w_b > 0.0)
        X_use = X_both[ok] if np.any(ok) else X_both
        mfe_use = mfe_b[ok] if np.any(ok) else np.nan_to_num(mfe_b, nan=0.0)
        mae_use = mae_b[ok] if np.any(ok) else np.nan_to_num(mae_b, nan=0.0)
        w_use = (w_b[ok] if np.any(ok) else None) if w_b is not None else None
        min_leaf = max(20, int(round(0.02 * max(1, X_use.shape[0]))))
        self.reg_mfe_ = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=self.q_mfe,
            max_depth=3,
            min_samples_leaf=min_leaf,
            l2_regularization=self.l2_reg,
            max_iter=80,
            early_stopping=False,
            random_state=self.random_state,
        ).fit(X_use, mfe_use, sample_weight=w_use)
        self.reg_mae_ = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=self.q_mae,
            max_depth=3,
            min_samples_leaf=min_leaf,
            l2_regularization=self.l2_reg,
            max_iter=80,
            early_stopping=False,
            random_state=self.random_state,
        ).fit(X_use, mae_use, sample_weight=w_use)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if self.reg_mfe_ is None or self.reg_mae_ is None:
            raise RuntimeError("QuantileHonestyLayer not fitted")
        return self.reg_mfe_.predict(X), self.reg_mae_.predict(X)


class VolatilityOnlyBaseline:
    """v5.3 Audit Fix #4: Predicts direction-agnostic move probability `P(TP or SL within H)`
    using ONLY even volatility features.

    Used strictly to audit whether a model's lift comes from pure volatility clustering
    (predicting move rate) rather than genuine conditional directional edge `P(TP | move)`.
    NEVER regresses on `-cost/sigma`.
    """

    def __init__(self, c_reg: float = 0.2) -> None:
        self.c_reg = float(c_reg)
        self.vol_col_indices_: list[int] = []
        self.clf_: LogisticRegression | None = None
        self.const_prob_: float = 0.5

    def fit(
        self,
        X: np.ndarray,
        feature_names: Sequence[str],
        parity: np.ndarray,
        moved_binary: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "VolatilityOnlyBaseline":
        # v5.6: Strictly ALL even features (parity == +1); NEVER falls back to an odd feature (`or [0]`)!
        _ = feature_names
        self.vol_col_indices_ = [i for i, p in enumerate(parity) if int(p) == 1]
        y_all = moved_binary.astype(np.int8)
        if sample_weight is not None:
            w_arr = np.asarray(sample_weight, dtype=np.float64)
            ok = np.isfinite(w_arr) & (w_arr > 0.0)
            X_use = X[ok] if np.any(ok) else X
            y = y_all[ok] if np.any(ok) else y_all
            w_use: np.ndarray | None = w_arr[ok] if np.any(ok) else None
        else:
            X_use = X
            y = y_all
            w_use = None
        if y.size > 0:
            if w_use is not None and float(np.sum(w_use)) > EPS:
                self.const_prob_ = float(np.sum(w_use * y) / np.sum(w_use))
            else:
                self.const_prob_ = float(np.mean(y))
        else:
            self.const_prob_ = 0.5
        if (not self.vol_col_indices_) or np.unique(y).size < 2:
            self.clf_ = None
        else:
            self.clf_ = LogisticRegression(C=self.c_reg, max_iter=200)
            self.clf_.fit(X_use[:, self.vol_col_indices_], y, sample_weight=w_use)
        return self

    def predict_move_prob(self, X: np.ndarray) -> np.ndarray:
        if self.clf_ is None:
            return np.full(X.shape[0], self.const_prob_, dtype=np.float64)
        return self.clf_.predict_proba(X[:, self.vol_col_indices_])[:, 1]
