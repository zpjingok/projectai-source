"""Adversarial Constitutional Unit Tests for `chang_dynamic_probes.py` (SOP Step 4 Gate F1)."""
from __future__ import annotations

import unittest

import numpy as np

from quant_lib.self_learner.phase3_atlas.chang_dynamic_probes import (
    CHANG_DYNAMIC_2_NAMES,
    compute_chang_dynamic_2d,
    verify_chang_probes_f1_invariance,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache


class TestChangDynamicProbes(unittest.TestCase):
    def test_gate_f1_causality_mirror_and_scale_invariance(self) -> None:
        res = verify_chang_probes_f1_invariance()
        for fname in CHANG_DYNAMIC_2_NAMES:
            self.assertIn(fname, res)
            entry = res[fname]
            self.assertTrue(entry["pure_ohlc"])
            self.assertEqual(entry["causal_max_abs_diff"], 0.0, f"{fname} leaked future bars!")
            self.assertLess(entry["mirror_max_abs_diff"], 1e-12, f"{fname} broke mirror symmetry!")
            self.assertLess(entry["scale_max_abs_diff"], 1e-12, f"{fname} broke scale invariance!")
            self.assertTrue(entry["pass"])

    def test_volume_oi_hook_forbidden(self) -> None:
        n = 40
        ts = np.arange(n, dtype=np.int64) * 900
        p = np.linspace(100.0, 120.0, n)
        cache = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 900, open_p=p, high_p=p + 1.0, low_p=p - 1.0, close_p=p
        )
        with self.assertRaises(ValueError):
            compute_chang_dynamic_2d(cache, 30, 1, (10, 20, 35), volume_oi_hook=True)

    def test_geometric_separation_scurve_vs_chang_rolloff(self) -> None:
        """A smooth accelerating S-curve must score strictly higher than a front-loaded cliff + flat
        roll-off (`厂形`) on both `ma_scurve_vs_rolloff_score` and `sub_mid_ma_phase_coupling`."""
        n = 300
        ts = np.arange(n, dtype=np.int64) * 900
        # 1) Chang-shape short: flat around 5000 until bar 282, sudden 2-bar crash to 4800, then flat/slight bounce for 15 bars
        c_chang = np.full(n, 5000.0, dtype=np.float64)
        c_chang[282] = 4900.0
        c_chang[283] = 4800.0
        c_chang[284:] = 4815.0 + 3.0 * np.sin(np.arange(n - 284))
        cache_chang = SeriesFeatureCache.from_arrays(
            open_ts=ts,
            close_ts=ts + 900,
            open_p=c_chang,
            high_p=c_chang + 12.0,
            low_p=c_chang - 12.0,
            close_p=c_chang,
        )
        # At bar 293 (10 bars after crash: MA10 just finished roll-off catch-up, MA20 stranded mid-air, MA5 flat/bounced)
        v_chang = compute_chang_dynamic_2d(cache_chang, 293, -1, (10, 20, 35))

        # 2) Smooth S-curve short: gentle rounded top turning into smooth quadratic downward acceleration through bar 293
        c_scurve = np.full(n, 5000.0, dtype=np.float64)
        k = np.arange(25, dtype=np.float64)
        c_scurve[269:294] = 5000.0 - 0.32 * (k ** 2)
        cache_scurve = SeriesFeatureCache.from_arrays(
            open_ts=ts,
            close_ts=ts + 900,
            open_p=c_scurve,
            high_p=c_scurve + 12.0,
            low_p=c_scurve - 12.0,
            close_p=c_scurve,
        )
        v_scurve = compute_chang_dynamic_2d(cache_scurve, 293, -1, (10, 20, 35))

        self.assertGreater(v_scurve[0], 0.0)
        self.assertLess(v_chang[0], 0.0)
        self.assertGreater(v_scurve[0], v_chang[0] + 0.5)
        self.assertGreater(v_scurve[1], v_chang[1] + 0.5)


if __name__ == "__main__":
    unittest.main()
