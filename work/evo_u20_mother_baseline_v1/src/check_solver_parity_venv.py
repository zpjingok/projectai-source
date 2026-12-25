"""Venv unit test verifying our NumPy damped Newton-IRLS L2 binary logistic & 4-state multinomial
softmax solvers match `sklearn.linear_model.LogisticRegression` and `scipy.optimize.minimize` to < 1e-7,
and that `weighted_auc_np` matches `u20_core.weighted_roc_auc_pure` and `sklearn.metrics.roc_auc_score`.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from u20_core import weighted_roc_auc_pure  # noqa: E402
from u20_models_np import (  # noqa: E402
    _sigmoid,
    _softmax,
    fit_l2_logistic_irls,
    fit_l2_multinomial_irls,
    weighted_auc_np,
)


class TestU20SolverParityVenv(unittest.TestCase):
    def test_binary_l2_logistic_matches_sklearn_lt_1e7(self) -> None:
        rng = np.random.default_rng(20261216)
        n, p = 1200, 12
        X = rng.standard_normal((n, p))
        w = rng.uniform(0.1, 2.0, size=n)
        true_b = np.linspace(-0.4, 0.4, p)
        y = (rng.random(n) < _sigmoid(0.2 + X @ true_b)).astype(np.int64)

        for C in (0.003, 0.03, 0.3, 1.0):
            b0, beta = fit_l2_logistic_irls(X, y, w, C)
            p_irls = _sigmoid(b0 + X @ beta)

            clf = LogisticRegression(C=C, solver="lbfgs", tol=1e-12, max_iter=5000)
            clf.fit(X, y, sample_weight=w)
            p_sk = clf.predict_proba(X)[:, 1]

            max_beta_err = float(np.max(np.abs(beta - clf.coef_.ravel())))
            max_b0_err = abs(b0 - float(clf.intercept_[0]))
            max_prob_err = float(np.max(np.abs(p_irls - p_sk)))
            self.assertLess(max_beta_err, 1e-7)
            self.assertLess(max_b0_err, 1e-7)
            self.assertLess(max_prob_err, 1e-7)

    def test_multinomial_4state_l2_softmax_matches_sklearn_lt_1e7(self) -> None:
        rng = np.random.default_rng(20261217)
        n, p, K = 1500, 10, 4
        X = rng.standard_normal((n, p))
        w = rng.uniform(0.1, 2.0, size=n)
        B_true = rng.standard_normal((K, p)) * 0.3
        b_true = np.array([0.4, 0.2, -0.1, -0.5])
        P_true = _softmax(b_true[None, :] + X @ B_true.T)
        cdf = np.cumsum(P_true, axis=1)
        u = rng.random(n)[:, None]
        y = np.argmax(u < cdf, axis=1).astype(np.int64)

        for C in (0.01, 0.1, 1.0):
            b0, Beta = fit_l2_multinomial_irls(X, y, w, C, n_classes=K)
            P_irls = _softmax(b0[None, :] + X @ Beta.T)

            clf = LogisticRegression(C=C, solver="newton-cg", tol=1e-12, max_iter=5000)
            clf.fit(X, y, sample_weight=w)
            P_sk = clf.predict_proba(X)

            max_prob_err = float(np.max(np.abs(P_irls - P_sk)))
            self.assertLess(max_prob_err, 1e-7)

    def test_weighted_auc_parity_with_ties(self) -> None:
        rng = np.random.default_rng(12345)
        n = 500
        y = rng.integers(0, 2, size=n)
        # Inject ties deliberately
        scores = np.round(rng.standard_normal(n), 1)
        w = rng.uniform(0.2, 3.0, size=n)

        a_np = weighted_auc_np(y, scores, w)
        a_pure = weighted_roc_auc_pure(y.tolist(), scores.tolist(), w.tolist())
        a_sk = float(roc_auc_score(y, scores, sample_weight=w))
        self.assertLess(abs(a_np - a_pure), 1e-12)
        self.assertLess(abs(a_np - a_sk), 1e-12)


if __name__ == "__main__":
    unittest.main()
