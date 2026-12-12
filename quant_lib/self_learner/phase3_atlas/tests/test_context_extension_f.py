"""Synthetic checks only. No installed market archive or core fixture is opened."""

import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from quant_lib.self_learner.phase3_atlas import LeakageGuardError, context_extensions as ext
from quant_lib.self_learner.phase3_atlas import feature_extension_f_audit as audit
from quant_lib.self_learner.phase3_atlas.tests.test_context_extensions import make_cache, sample_bars


class TestMechanicalF(unittest.TestCase):
    def test_exact_single_and_pair_threshold(self):
        bars = sample_bars()
        t, p, q, k = 145, 10, 35, 4
        close = bars[:t+1, 3]
        cache = make_cache(bars)
        for side in (1, -1):
            single = ext.project_single_ma(cache, t, side, p, k)
            pair = ext.project_ma_pair(cache, t, side, p, q, k)
            for projection, periods in ((single, (p,)), (pair, (p, q))):
                future = np.r_[close, np.full(k, projection.threshold_price)]
                projection_means = [future[-n:].mean() for n in periods]
                reference = close[-p:].mean() if len(periods) == 1 else projection_means[1]
                self.assertLess(abs(projection_means[0] - reference), 1e-11)
            future = np.r_[close, np.full(k, close[-1])]
            change = (future[-p:].mean() - future[-q:].mean()) - (close[-p:].mean() - close[-q:].mean())
            self.assertAlmostEqual(pair.vector[0], np.clip(side * change / cache.atr14[t], -6, 6), places=11)

    def test_invariances_and_queue_extreme(self):
        bars, t = sample_bars(), 140
        cache = make_cache(bars)
        for fn, periods in ((ext.project_single_ma, (10, 3)), (ext.project_ma_pair, (10, 35, 3))):
            expected = fn(cache, t, 1, *periods).vector
            for series, direction in ((bars[:t+1], 1), (bars*3.1, 1), (250-bars[:, [0, 2, 1, 3]], -1)):
                np.testing.assert_allclose(fn(make_cache(series), t, direction, *periods).vector, expected,
                                           atol=1e-10, rtol=0)
        for side in (1, -1):
            vector = ext.project_single_ma(cache, t, side, 10, 3).vector
            # Q_pre at next decision i=t+1, using the specification's frozen ATR at t.
            q_pre = min(side*(cache.c_rel[t]-cache.c_rel[t+1-10+m])/cache.atr14[t] for m in range(3))
            self.assertAlmostEqual(vector[1], np.clip(-q_pre, -6, 6))

    def test_analytic_probability_and_degeneracy(self):
        cache = make_cache(sample_bars())
        for p in (5, 10):
            got = ext.project_single_ma(cache, 90, 1, p, p)
            self.assertEqual(got.status, "k_ge_p_degenerate")
            self.assertTrue(np.isnan(got.vector).all())
        self.assertEqual(ext.project_ma_pair(cache, 90, -1, 5, 10, 5).status, "k_ge_p_degenerate")
        self.assertEqual(ext.project_single_ma(cache, 12, 1, 5, 2).status, "warmup")
        flat = ext.project_ma_pair(make_cache(np.ones((90, 4))), 85, 1, 5, 10, 3)
        self.assertTrue(np.isnan(flat.vector).all())
        bull = ext.project_single_ma(cache, 90, 1, 5, 4, sigma_price=1)
        bear = ext.project_single_ma(cache, 90, -1, 5, 4, sigma_price=1)
        self.assertAlmostEqual(bull.vol_null_probability+bear.vol_null_probability, 1)
        bars = sample_bars()
        log_tr = audit._compute_true_range(*map(np.log, bars[:, [1, 2, 3]].T))
        model_vol = audit._rolling_median(log_tr, audit.ROBUST_VOL_WINDOW)
        self.assertTrue(np.isnan(ext.estimate_f_sigma_price(cache, 58)))
        for t in (59, 60, 99):
            self.assertAlmostEqual(ext.estimate_f_sigma_price(cache, t), bars[t, 3] * model_vol[t])
            self.assertAlmostEqual(ext.estimate_f_sigma_price(make_cache(bars * 4), t),
                                   4 * ext.estimate_f_sigma_price(cache, t))

    def test_group_uses_only_adjacent_pairs_and_exact_risk(self):
        bars = sample_bars()
        cache = make_cache(bars)
        group = ext.project_key_ma_group(cache, 125, 1, (5, 10, 35), {5: 2, 10: 4, 35: 8})
        self.assertEqual(list(group.adjacent_pairs), [(5, 10), (10, 35)])
        for (p, q), pair in group.adjacent_pairs.items():
            k = {5: 2, 10: 4}[p]
            close = np.r_[bars[:126, 3], np.full(k, pair.threshold_price)]
            self.assertAlmostEqual(close[-p:].mean(), close[-q:].mean(), places=11)
        projections = [ext.MechanicalProjection("ok", np.clip(raw, -6, 6), raw_vector=raw)
                       for raw in (np.array([7., 8., 0.]), np.array([7., 9., 0.]))]
        self.assertEqual(ext.summarize_ma_projections(tuple(projections)), (0.0, 2.0))

    def test_scenario_levels_sign_and_order(self):
        bars, t = sample_bars(), 105
        result = ext.project_key_mas_scenarios(make_cache(bars), t, -1)
        self.assertEqual(result.ma.shape, (4, 3, 5))
        for i, close in enumerate(result.future_close):
            future = np.r_[bars[:t+1, 3], close]
            for k in (1, 2, 3):
                means = [future[t+k+1-p:t+k+1].mean() for p in result.periods]
                np.testing.assert_allclose(result.ma[i, k-1], means, atol=1e-12)
                np.testing.assert_array_equal(result.trend_order[i, k-1], np.asarray(result.periods)[np.argsort(means)])

    def test_archive_and_maturity_hard_lock(self):
        cutoff = audit.guard.DESIGN_2025_START_TS
        utc = cutoff - audit.guard.SHANGHAI_UTC_OFFSET_SEC
        day = pd.DataFrame({"open_ts": [utc-3600], "close_ts": [utc],
                            "open": [50.0], "high": [51.0], "low": [49.0], "close": [50.0]})
        with patch("pandas.read_parquet", return_value=day) as read:
            with self.assertRaises(LeakageGuardError):
                audit.load_index(Path("unused"), audit.CONSTITUTIONAL_ALL_15[0])
            self.assertIn(("close_ts", "<", utc), read.call_args.kwargs["filters"])
        f = audit.FOLDS[-1]
        np.testing.assert_array_equal(audit._fold_validation(np.array([cutoff-5000]*3),
                                                             np.array([cutoff-1, cutoff, cutoff+1]), f),
                                      [True, False, False])

    def test_role_shared_support_uses_distinct_slot(self):
        chain = ext.ChainRoles("support_candidate", 5, (5, 10), 20, {}, 35, None, None, np.zeros(7))
        self.assertEqual(audit.resolve_roles(chain), ((5, 20, 35), "shared_support_background_slot"))


if __name__ == "__main__":
    unittest.main()
