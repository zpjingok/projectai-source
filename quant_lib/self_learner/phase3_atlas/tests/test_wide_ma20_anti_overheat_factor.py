"""Adversarial unit tests for `wide_ma20_anti_overheat_factor.py`."""
from __future__ import annotations

import unittest
import numpy as np

from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache
from quant_lib.self_learner.phase3_atlas.wide_ma20_anti_overheat_factor import (
    WIDE_MA20_FACTOR_NAMES,
    compute_clean_ma60_disp_and_vel_2d,
    compute_domestic_ma60_clean_position_scale,
    compute_wide_ma20_anti_overheat_2d,
    compute_wide_ma20_for_cached_domestic_pool,
    compute_wide_ma20_for_cached_mt4_pool,
    verify_wide_ma20_factor_f1_invariance,
)


class TestWideMa20AntiOverheatFactor(unittest.TestCase):
    def test_01_f1_causal_mirror_scale_invariance(self) -> None:
        res = verify_wide_ma20_factor_f1_invariance()
        for fname in WIDE_MA20_FACTOR_NAMES:
            self.assertTrue(res[fname]["pass"], msg=f"F1 failed for {fname}: {res[fname]}")
            self.assertEqual(res[fname]["causal_max_abs_diff"], 0.0)
            self.assertLess(res[fname]["mirror_max_abs_diff"], 1e-10)
            self.assertLess(res[fname]["scale_max_abs_diff"], 1e-10)

    def test_02_volume_oi_hook_forbidden(self) -> None:
        n = 120
        ts = 1_650_000_000 + np.arange(n, dtype=np.int64) * 3600
        p = np.linspace(1000.0, 1200.0, n)
        cache = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=p, high_p=p + 5.0, low_p=p - 5.0, close_p=p
        )
        with self.assertRaises(ValueError):
            compute_wide_ma20_anti_overheat_2d(cache, 100, 1, volume_oi_hook=True)

    def test_03_hand_calculated_monotonic_and_overheat_signs(self) -> None:
        # Linear rising trend: MA20 rises every bar -> run_len hits cap 30 -> 30/20 = 1.5
        # MA20 - MA60 is constant on linear trend -> vel_20_60 == 0.0 -> anti_overheat == 0.0
        n = 150
        ts = 1_650_000_000 + np.arange(n, dtype=np.int64) * 3600
        c = 1000.0 + 10.0 * np.arange(n, dtype=np.float64)
        cache = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=c - 2.0, high_p=c + 5.0, low_p=c - 5.0, close_p=c
        )
        v_long = compute_wide_ma20_anti_overheat_2d(cache, 120, 1)
        v_short = compute_wide_ma20_anti_overheat_2d(cache, 120, -1)
        self.assertAlmostEqual(float(v_long[0]), 1.5, places=6)
        self.assertAlmostEqual(float(v_long[1]), 0.0, places=6)
        self.assertAlmostEqual(float(v_short[0]), 0.0, places=6)
        self.assertAlmostEqual(float(v_short[1]), 0.0, places=6)

        # Accelerating rally (quadratic): MA20 pulls away from MA60 -> vel_20_60 > 0 -> anti_overheat < 0
        c_acc = 1000.0 + 0.5 * (np.arange(n, dtype=np.float64) ** 2)
        cache_acc = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=c_acc, high_p=c_acc + 10.0, low_p=c_acc - 10.0, close_p=c_acc
        )
        v_acc = compute_wide_ma20_anti_overheat_2d(cache_acc, 120, 1)
        self.assertGreater(float(v_acc[0]), 1.0)
        self.assertLess(float(v_acc[1]), -0.5)

        # Decelerating/converging rally (sqrt after rise): MA20 converges toward MA60 -> anti_overheat > 0
        c_dec = np.concatenate([np.linspace(1000.0, 2000.0, 90), np.full(60, 2000.0)])
        cache_dec = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=c_dec, high_p=c_dec + 10.0, low_p=c_dec - 10.0, close_p=c_dec
        )
        v_dec = compute_wide_ma20_anti_overheat_2d(cache_dec, 115, 1)
        self.assertGreater(float(v_dec[1]), 0.5)

    def test_04_post_2024_leakage_guard(self) -> None:
        with self.assertRaises(LeakageGuardError):
            compute_wide_ma20_for_cached_domestic_pool(None, "market-data/tq-pro-archive", history_end_date="2025-01-15")  # type: ignore[arg-type]
        with self.assertRaises(LeakageGuardError):
            compute_wide_ma20_for_cached_mt4_pool(None, "market-data/curated/mt4/live-bars/closed_bars.sqlite3", history_end_date="2025-06-01")  # type: ignore[arg-type]

    def test_05_clean_2d_decoupled_invariance_and_quadrant_separation(self) -> None:
        rng = np.random.default_rng(20261210)
        n = 300
        ts = 1_650_000_000 + np.arange(n, dtype=np.int64) * 3600
        c = 5000.0 * np.exp(np.cumsum(rng.normal(0.0, 0.008, size=n)))
        o = np.concatenate([[c[0]], c[:-1]])
        h = np.maximum(o, c) * 1.003
        l = np.minimum(o, c) * 0.997
        c0 = SeriesFeatureCache.from_arrays(open_ts=ts, close_ts=ts + 3600, open_p=o, high_p=h, low_p=l, close_p=c)
        K = 80000.0
        cm = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=K - o, high_p=K - l, low_p=K - h, close_p=K - c
        )
        cs = SeriesFeatureCache.from_arrays(
            open_ts=ts, close_ts=ts + 3600, open_p=11.3 * o, high_p=11.3 * h, low_p=11.3 * l, close_p=11.3 * c
        )
        o_f, h_f, l_f, c_f = o.copy(), h.copy(), l.copy(), c.copy()
        c_f[201:] *= 9.0
        o_f[201:] *= 9.0
        h_f[201:] *= 9.0
        l_f[201:] *= 9.0
        cf = SeriesFeatureCache.from_arrays(open_ts=ts, close_ts=ts + 3600, open_p=o_f, high_p=h_f, low_p=l_f, close_p=c_f)

        for sgn in (1, -1):
            v0 = compute_clean_ma60_disp_and_vel_2d(c0, 200, sgn)
            vf = compute_clean_ma60_disp_and_vel_2d(cf, 200, sgn)
            vm = compute_clean_ma60_disp_and_vel_2d(cm, 200, -sgn)
            vs = compute_clean_ma60_disp_and_vel_2d(cs, 200, sgn)
            self.assertEqual(float(np.max(np.abs(vf - v0))), 0.0)
            self.assertLess(float(np.max(np.abs(vm - v0))), 1e-10)
            self.assertLess(float(np.max(np.abs(vs - v0))), 1e-10)

        # Synthetic counter-MA60 approaching wall (rally then sudden drop while MA20 still > MA60 for short):
        c_wall = np.concatenate([np.linspace(1000.0, 1500.0, 100), np.linspace(1500.0, 1300.0, 18)])
        ts_w = 1_650_000_000 + np.arange(len(c_wall), dtype=np.int64) * 3600
        cw = SeriesFeatureCache.from_arrays(
            open_ts=ts_w, close_ts=ts_w + 3600, open_p=c_wall, high_p=c_wall + 5.0, low_p=c_wall - 5.0, close_p=c_wall
        )
        disp_w, vel_w = compute_clean_ma60_disp_and_vel_2d(cw, len(c_wall) - 1, -1)
        # MA20 is still above MA60 (counter-MA60 for short -> disp < 0), while approaching MA60 (vel > 0)
        self.assertLess(float(disp_w), 0.0)
        self.assertGreater(float(vel_w), 0.0)

    def test_06_whitebox_position_scale_guardrails(self) -> None:
        thr = 0.65
        # PRESET_C and MT4 are strictly protected at 1.0x regardless of disp/vel
        self.assertEqual(
            compute_domestic_ma60_clean_position_scale(-0.13, 1.055, seat_code="PRESET_C", with60_fast_vel_threshold=thr),
            (1.0, "PROTECTED_1X"),
        )
        self.assertEqual(
            compute_domestic_ma60_clean_position_scale(2.27, 1.93, seat_code="FSM_01", market="mt4", with60_fast_vel_threshold=thr),
            (1.0, "PROTECTED_1X"),
        )
        # Hard 0x ban and NaN on Dim A/B are forbidden
        with self.assertRaises(ValueError):
            compute_domestic_ma60_clean_position_scale(
                2.27, 1.93, seat_code="FSM_09_BO", with60_fast_vel_threshold=thr, dim_b_scale=0.0
            )
        with self.assertRaises(ValueError):
            compute_domestic_ma60_clean_position_scale(
                2.27, 1.93, seat_code="FSM_09_BO", with60_fast_vel_threshold=thr, dim_b_scale=float("nan")
            )
        with self.assertRaises(ValueError):
            compute_domestic_ma60_clean_position_scale(
                -0.13, 1.055, seat_code="FSM_01", with60_fast_vel_threshold=thr, dim_a_scale=float("nan")
            )
        # Sample A (counter-MA60 wall) -> Dim A
        self.assertEqual(
            compute_domestic_ma60_clean_position_scale(-0.13, 1.055, seat_code="FSM_01", with60_fast_vel_threshold=thr, dim_a_scale=0.0, dim_b_scale=0.5),
            (0.0, "DIM_A_COUNTER60_WALL"),
        )
        # SHFE.sp 2026-12-07 (with-MA60 compressed breakout fast vel) -> Dim B keeps 0.5x half-size
        self.assertEqual(
            compute_domestic_ma60_clean_position_scale(2.27, 1.93, seat_code="FSM_09_BO", with60_fast_vel_threshold=thr, dim_a_scale=0.0, dim_b_scale=0.5),
            (0.5, "DIM_B_WITH60_FAST_OVERHEAT"),
        )
        # Sample B (with-MA60 mild velocity) -> full 1.0x pass
        self.assertEqual(
            compute_domestic_ma60_clean_position_scale(1.86, 0.351, seat_code="FSM_01", with60_fast_vel_threshold=thr, dim_a_scale=0.0, dim_b_scale=0.5),
            (1.0, "CLEAN_PASS_1X"),
        )


if __name__ == "__main__":
    unittest.main()
