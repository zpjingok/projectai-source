from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas import LeakageGuardError, context_extensions as ext
from quant_lib.self_learner.phase3_atlas.feature_extension_audit import fit_scaler
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES, SeriesFeatureCache,
)


def make_cache(bars: np.ndarray) -> SeriesFeatureCache:
    t = np.arange(len(bars))
    return SeriesFeatureCache.from_arrays(
        open_ts=t, close_ts=t + 1, open_p=bars[:, 0], high_p=bars[:, 1],
        low_p=bars[:, 2], close_p=bars[:, 3],
    )


def sample_bars() -> np.ndarray:
    rng = np.random.default_rng(34)
    close = 100 + rng.normal(0, 0.4, 600).cumsum()
    opened = close + rng.normal(0, 0.2, 600)
    return np.column_stack((opened, np.maximum(opened, close) + 0.3,
                            np.minimum(opened, close) - 0.45, close))


class TestFeatureExtensions(unittest.TestCase):
    fms = (5, 10, 20)

    def check_batch_invariants(self, compute, limits):
        bars = sample_bars()
        baseline = compute(make_cache(bars), 1)
        reflected = 211 - bars[:, [0, 2, 1, 3]]
        np.testing.assert_allclose(baseline, compute(make_cache(reflected), -1), atol=1e-10, rtol=0)
        np.testing.assert_allclose(baseline, compute(make_cache(bars * 3.25), 1), atol=1e-10, rtol=0)
        np.testing.assert_array_equal(baseline[:157], compute(make_cache(bars[:157]), 1))
        self.assertTrue(np.isnan(baseline[0]).all())
        for col, (lo, hi) in zip(baseline.T, limits, strict=True):
            self.assertTrue(np.all((col[np.isfinite(col)] >= lo) & (col[np.isfinite(col)] <= hi)))
        flat = compute(make_cache(np.ones((180, 4))), 1)
        self.assertFalse(np.isinf(flat).any())

    def test_ut_ext_b_age(self):
        self.check_batch_invariants(lambda cache, side: ext.compute_ext_block_b(cache, self.fms),
                                    ext.EXT_LIMITS["B"])
        got = ext._sign_run_age(np.array([np.nan, 0, 1, 0, 1, -1, 0, -1]), 5)
        np.testing.assert_allclose(got, [np.nan, np.nan, 0, np.log1p(1 / 5),
                                        np.log1p(2 / 5), 0, np.log1p(1 / 5), np.log1p(2 / 5)])
        self.assertFalse(set(ext.EXT_BLOCK_B_NAMES).intersection(CORE_18_FEATURE_NAMES))

    def test_ut_ext_c_deduction(self):
        self.check_batch_invariants(lambda cache, side: ext.compute_ext_block_c(cache, self.fms, side),
                                    ext.EXT_LIMITS["C"])
        cache = make_cache(sample_bars())
        values = ext.compute_ext_block_c(cache, self.fms, 1)
        c = cache.c_rel
        for col, p in enumerate(self.fms[:2]):
            sma = cache.get_sma(p)
            front = (c[1:] - c[:-1]) / p
            deduction = (c[:-1] - ext._lag(c, p)[1:]) / p
            np.testing.assert_allclose((front + deduction)[p-1:], np.diff(sma)[p-1:], atol=1e-12)
            # The next slope if its close equals this bar's close.
            expected = (c[50:-1] - ext._lag(c, p-1)[50:-1]) / p / cache.atr14[50:-1]
            np.testing.assert_allclose(values[50:-1, col], expected, atol=1e-12)
        flat = ext.compute_ext_block_c(make_cache(np.ones((180, 4))), self.fms, 1)
        self.assertTrue(np.isnan(flat[-1, [0, 1, 2, 4, 5]]).all())
        self.assertEqual(flat[-1, 3], 0)

    def test_ut_ext_a_geometry(self):
        self.check_batch_invariants(lambda cache, side: ext.compute_ext_block_a(cache, self.fms, side),
                                    ext.EXT_LIMITS["A"])
        cache = make_cache(sample_bars())
        t = 30
        fast, mid, slow = [cache.get_sma(p) for p in self.fms]
        expected = [mid[t] - mid[t-1], slow[t] - slow[t-1],
                    mid[t] - mid[t-1] - mid[t-2] + mid[t-3],
                    *(cache.c_rel[t] - line[t] for line in (fast, mid, slow))]
        np.testing.assert_allclose(ext.compute_ext_block_a(cache, self.fms, 1)[t],
                                   np.clip(np.array(expected) / cache.atr14[t], -6, 6), atol=1e-12)

    def test_ut_ext_e_bounded_chain(self):
        bars = sample_bars()
        cache = make_cache(bars)
        t = 512
        reflections = make_cache(211 - bars[:, [0, 2, 1, 3]])
        scaled = make_cache(bars * 3.25)
        prefix = make_cache(bars[:t+1])
        for target, side in ((reflections, -1), (scaled, 1), (prefix, 1)):
            pair = ext.compute_ext_e_pair(target, t, side, 10, 35)
            np.testing.assert_allclose(pair.vector, ext.compute_ext_e_pair(cache, t, 1, 10, 35).vector,
                                       atol=1e-10, rtol=0)
            chain = ext.compute_ext_block_e(target, t, side)
            expected = ext.compute_ext_block_e(cache, t, 1)
            self.assertEqual(chain.status, expected.status)
            self.assertEqual(chain.examined_states, expected.examined_states)
            np.testing.assert_allclose(chain.vector, expected.vector, atol=1e-10, rtol=0)

        call_log = []
        def fsm(ctx, p):
            call_log.append((p, ctx["n"]))
            state = np.zeros(ctx["n"], dtype=int)
            if p == 5:
                state[-1] = ext.STATE_S3_PRE_TURN_ARC2
            if p == 10:
                state[-1] = ext.STATE_S2_DECEL_ARC1
            return {1: {"state": state, "imin_idx": np.full(ctx["n"], ctx["n"] - p)}}

        def pair(ctx, fast, slow, side):
            return ext.RolePair((fast, slow), np.array([slow == 20, 0, 0, 1, 1]))

        with patch.object(ext, "scan_single_ma_s_fsm", side_effect=fsm), patch.object(ext, "_pair_from_context", side_effect=pair):
            chain = ext.compute_ext_block_e(cache, t, 1)
        self.assertEqual(chain.actor_periods, (5, 10))
        self.assertEqual(chain.support_period, 20)
        self.assertEqual(chain.background_period, 35)
        self.assertEqual([p for p, _ in call_log], [3, 5, 10])
        self.assertTrue(all(n < t + 1 and n <= 4*p + 14 for p, n in call_log))
        self.assertEqual(chain.vector[1], np.log(10 / 5))
        self.assertEqual(chain.vector[-1], np.log(20 / 5))

    def test_ut_ext_e_retains_no_s_status(self):
        close = np.arange(600) / 4 + 100
        cache = make_cache(np.column_stack((close, close + 1, close - 1, close)))
        outcome = ext.compute_ext_block_e(cache, 599, 1)
        self.assertEqual(outcome.status, "no_s_transmission")
        self.assertIsNone(outcome.lead_period)
        self.assertEqual(outcome.vector[0], 0)
        self.assertTrue(np.isnan(outcome.vector[1:]).all())
        self.assertEqual(ext.compute_ext_block_e(cache, 5, 1).status, "warmup")

    def test_ut_ext_d_true_wicks_and_zero_range(self):
        self.check_batch_invariants(lambda cache, side: ext.compute_ext_block_d(cache, self.fms, side),
                                    ext.EXT_LIMITS["D"])
        bars = np.full((100, 4), 104.0)
        bars[96] = [102, 105, 95, 104]
        d = ext.compute_ext_block_d(make_cache(bars), self.fms, 1)
        np.testing.assert_allclose(d[-1], [0.8, 0.6, 0.8], atol=1e-12)
        self.assertTrue(np.isnan(d[95]).all())
        self.assertTrue(np.isnan(d[:99, 2]).all())

    def test_ut_ext_schema_and_scaler_boundary(self):
        names = (*CORE_18_FEATURE_NAMES, *(name for block in "BCAED"
                    for name in getattr(ext, f"EXT_BLOCK_{block}_NAMES")))
        self.assertEqual(len(names), len(set(names)))
        baseline = np.array([[1.0], [3.0]])
        cutoff = DESIGN_2025_START_TS
        with self.assertRaises(LeakageGuardError):
            fit_scaler(baseline, np.array([cutoff - 1, cutoff]), ("test_feature",))
        ts = np.array([cutoff - 2, cutoff - 1])
        with self.assertRaises(ValueError):
            fit_scaler(np.array([[np.nan], [3.0]]), ts, ("test_feature",))
        scaler = fit_scaler(baseline, ts, ("test_feature",))
        np.testing.assert_allclose(scaler.transform(baseline).ravel(), [-1, 1])


if __name__ == "__main__":
    unittest.main()
