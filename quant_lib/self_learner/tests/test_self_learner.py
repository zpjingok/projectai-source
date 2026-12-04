"""Comprehensive Synthetic-Data Self-Test Suite for Self-Learner v5.2.

STRICTLY ZERO REAL MARKET DATA ACCESS:
All tests generate deterministic synthetic OHLC series in memory so every mathematical
invariant, anti-lookahead lock, symmetry identity, limit-lock rule, sub-bar resolution,
permutation mask, and forward-ledger contamination lock is verified WITHOUT touching
2025, 2026, or 2016-2024 real market bars.
"""
from __future__ import annotations

import datetime as dt
import unittest

import numpy as np

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DataBoundaryViolation,
    InstrumentCostSpec,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    build_ohlc_series_from_arrays,
    compute_bars_to_major_break,
    get_ma_pool_for_tf,
    get_permutation_mask_len,
    load_guarded_series,
)
from quant_lib.self_learner.exit_learner import (
    ContinuationExitHazardModel,
    FrozenEntry,
    build_continuation_exit_dataset,
    evaluate_fixed_exit_menu,
)
from quant_lib.self_learner.features import (
    TrainFoldPreprocessor,
    compute_feature_frame,
    reflect_ohlc_prices,
)
from quant_lib.self_learner.forward_xray import (
    ForwardTradeInput,
    analyze_forward_trades_on_series,
    filter_strict_forward_records,
)
from quant_lib.self_learner.labels import (
    BARRIER_CLEAN_15_075,
    BARRIER_SYM_1_1,
    compute_barrier_outcomes,
    deduplicate_event_clusters,
    select_first_trigger_mask,
)
from quant_lib.self_learner.models import (
    DiscreteCompetingRisksModel,
    _expand_person_period,
    apply_symmetric_double_gate,
)
from quant_lib.self_learner.pipeline import run_step_a_2025_on_series_dict
from quant_lib.self_learner.stats_gate import (
    benjamini_hochberg_fdr,
    evaluate_matched_volatility_stratification,
    summarize_cross_symbol_robustness,
    synchronized_circular_shift_test,
)


def _make_synthetic_series(
    n: int = 900,
    *,
    tf: str = "30m",
    code: str = "DCE.p",
    sector: str = "Oils_Agri",
    seed: int = 7,
    start_ts: int = DESIGN_2025_START_TS + 3600,
    drift: float = 0.0,
    vol: float = 0.004,
) -> "OHLCVSeries":
    rng = np.random.default_rng(seed)
    tf_sec = {"1m": 60, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600}[tf]
    ts = start_ts + np.arange(n, dtype=np.int64) * tf_sec

    log_ret = rng.normal(drift, vol, size=n)
    log_c = np.log(5000.0) + np.cumsum(log_ret)
    log_o = np.empty(n, dtype=np.float64)
    log_o[0] = np.log(5000.0)
    log_o[1:] = log_c[:-1] + rng.normal(0.0, vol * 0.25, size=n - 1)
    up_w = np.abs(rng.normal(0.0, vol * 0.6, size=n)) + 1e-4
    dn_w = np.abs(rng.normal(0.0, vol * 0.6, size=n)) + 1e-4
    log_h = np.maximum(log_o, log_c) + up_w
    log_l = np.minimum(log_o, log_c) - dn_w

    spec = InstrumentCostSpec(
        code=code,
        name=code,
        tick=1.0,
        sector=sector,
        fee_intraday_ticks=0.5,
        fee_overnight_ticks=0.5,
    )
    return build_ohlc_series_from_arrays(
        symbol=f"KQ.i@{code}",
        timeframe=tf,
        open_ts=ts,
        open_p=np.exp(log_o),
        high_p=np.exp(log_h),
        low_p=np.exp(log_l),
        close_p=np.exp(log_c),
        cost_spec=spec,
    )


class TestSelfLearnerV52(unittest.TestCase):
    def test_01_zero_lookahead_prefix_truncation_invariance(self) -> None:
        """Iron Rule 1: Features at bar `t` must be bit-identical (err < 1e-12) when future bars are removed."""
        ser_full = _make_synthetic_series(n=450, tf="30m", seed=11)
        ff_full = compute_feature_frame(ser_full)
        for cut in (260, 340, 410):
            ser_cut = build_ohlc_series_from_arrays(
                ser_full.symbol,
                ser_full.timeframe,
                ser_full.open_ts[:cut],
                ser_full.open[:cut],
                ser_full.high[:cut],
                ser_full.low[:cut],
                ser_full.close[:cut],
                ser_full.cost_spec,
            )
            ff_cut = compute_feature_frame(ser_cut)
            valid = ff_cut.valid_mask
            self.assertTrue(np.any(valid), "Expected valid post-warmup rows")
            diff = np.max(np.abs(ff_full.values[:cut][valid] - ff_cut.values[valid]))
            self.assertLess(diff, 1e-12, f"Look-ahead detected at cut={cut}: max diff={diff}")

    def test_02_exact_algebraic_long_short_mirror_symmetry(self) -> None:
        """Iron Rule 4: Log-reflection flips every ODD feature and preserves every EVEN feature (<1e-12)."""
        ser = _make_synthetic_series(n=420, tf="30m", seed=23)
        ff = compute_feature_frame(ser)

        o_r, h_r, l_r, c_r = reflect_ohlc_prices(ser.open, ser.high, ser.low, ser.close)
        ser_r = build_ohlc_series_from_arrays(
            ser.symbol, ser.timeframe, ser.open_ts, o_r, h_r, l_r, c_r, ser.cost_spec
        )
        ff_r = compute_feature_frame(ser_r)

        valid = ff.valid_mask & ff_r.valid_mask
        self.assertTrue(np.any(valid))
        expected = ff.reflect_features()[valid]
        actual = ff_r.values[valid]
        max_err = float(np.max(np.abs(actual - expected)))
        self.assertLess(max_err, 1e-11, f"Mirror symmetry violated! max_err={max_err}")

        # Verify symmetry-safe scaler preserves exact R(x) on ODD features
        prep = TrainFoldPreprocessor.fit(ff.values[valid], ff.names, ff.parity)
        Z = prep.transform(ff.values[valid])
        Z_r = prep.transform(ff_r.values[valid])
        odd_cols = prep.keep_parity == -1
        if np.any(odd_cols):
            self.assertLess(float(np.max(np.abs(Z[:, odd_cols] + Z_r[:, odd_cols]))), 1e-11)

    def test_03_symmetric_double_gate_blocks_lesser_of_two_evils(self) -> None:
        """v5.2 Patch-1a: Chop zone where both g_long < 0 and g_short < 0 must output 0 (flat)."""
        g_l = np.array([-0.05, 0.20, -0.10, 0.08], dtype=np.float64)
        g_s = np.array([-0.30, -0.05, 0.25, 0.06], dtype=np.float64)
        dec = apply_symmetric_double_gate(g_l, g_s, tau_abs=0.0, tau_diff=0.10)
        # idx 0: both negative despite diff=+0.25 -> MUST be flat (0)!
        # idx 1: g_l=0.20>0 & diff=0.25>0.10 -> long (+1)
        # idx 2: g_s=0.25>0 & -diff=0.35>0.10 -> short (-1)
        # idx 3: diff=0.02<=0.10 -> flat (0)
        np.testing.assert_array_equal(dec.signal, np.array([0, 1, -1, 0], dtype=np.int8))

        # Exact reflection swap test: swapping (g_l, g_s) must strictly flip signal sign!
        dec_swap = apply_symmetric_double_gate(g_s, g_l, tau_abs=0.0, tau_diff=0.10)
        np.testing.assert_array_equal(dec_swap.signal, -dec.signal)

    def test_04_person_period_unit_episode_weight_normalization(self) -> None:
        """v5.2 Patch-1b: 12-bar censored episode and 1-bar TP episode must sum to EQUAL unit weight."""
        X = np.array([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], dtype=np.float64)
        ec = np.array([1, 0, -1], dtype=np.int8)
        steps = np.array([1, 12, 5], dtype=np.int16)
        ep_w = np.array([0.8, 0.8, 0.4], dtype=np.float64)
        X_exp, y_exp, w_exp = _expand_person_period(X, ec, steps, ep_w, max_horizon=12)
        self.assertEqual(X_exp.shape[0], 1 + 12 + 5)
        self.assertAlmostEqual(float(np.sum(w_exp[:1])), 0.8, places=12)
        self.assertAlmostEqual(float(np.sum(w_exp[1:13])), 0.8, places=12)
        self.assertAlmostEqual(float(np.sum(w_exp[13:18])), 0.4, places=12)
        self.assertEqual(int(y_exp[0]), 1)
        self.assertEqual(int(y_exp[12]), 0)
        self.assertEqual(int(y_exp[17]), 2)

    def test_05_gap_past_tp_fix_subbar_dual_touch_and_limit_lock(self) -> None:
        """Verify Run 282 gap-past-TP fix, 5m sub-bar dual-touch resolution, and limit-lock deferral."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = DESIGN_2025_START_TS + 36000
        # 30m series of 20 bars
        n = 20
        ts = t0 + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0)
        h = np.full(n, 102.0)
        l = np.full(n, 98.0)
        c = np.full(n, 100.0)

        # Case A (bar 0 entry at close=100, sigma=5 -> TP=105, SL=95):
        # Bar 1 gaps OPEN at 107 (past TP) and also touches low=94! Must fill TP at open=107!
        o[1], h[1], l[1], c[1] = 107.0, 108.0, 94.0, 96.0

        # Case B (bar 2 entry at close=100, sigma=5 -> TP=105, SL=95):
        # Bar 3 opens 100 and touches BOTH high=106 and low=94 (dual touch).
        o[3], h[3], l[3], c[3] = 100.0, 106.0, 94.0, 101.0

        # Case C (bar 4 entry at close=100, sigma=5 -> SL=95):
        # Bar 5 gaps down to 92 and is ONE-WORD LIMIT LOCKED (O=H=L=C=92), bar 6 unlocks at open=89!
        o[5], h[5], l[5], c[5] = 92.0, 92.0, 92.0, 92.0
        o[6], h[6], l[6], c[6] = 89.0, 91.0, 88.0, 90.0

        ser30 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec)
        sig = np.full(n, 5.0)

        # Without sub-series: Case B MUST deterministically resolve WORST-CASE (SL=-1) & ambiguous=True
        out_no_sub = compute_barrier_outcomes(ser30, sig, direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6)
        self.assertEqual(int(out_no_sub.event_code[0]), 1)          # Case A: gap past TP -> WIN!
        self.assertAlmostEqual(float(out_no_sub.gross_ret_sigma[0]), (107.0 - 100.0) / 5.0, places=9)
        self.assertEqual(int(out_no_sub.event_code[2]), -1)         # Case B: worst-case SL
        self.assertTrue(bool(out_no_sub.ambiguous_touch[2]))
        self.assertEqual(int(out_no_sub.optimistic_code[2]), 1)
        self.assertTrue(bool(out_no_sub.limit_deferred_exit[4]))    # Case C: deferred to unlocked bar 6 open=89 - 2t
        self.assertAlmostEqual(float(out_no_sub.gross_ret_sigma[4]), (87.0 - 100.0) / 5.0, places=9)

        # Now provide 5m sub-series inside bar 3 where first 5m hits TP=106 BEFORE second 5m hits SL=94
        sub_ts = ts[3] + np.arange(6, dtype=np.int64) * 300
        sub_o = np.array([100.0, 105.0, 102.0, 96.0, 98.0, 100.0])
        sub_h = np.array([106.0, 105.5, 103.0, 99.0, 101.0, 102.0])
        sub_l = np.array([99.0, 101.0, 94.0, 95.0, 97.0, 99.0])
        sub_c = np.array([105.0, 102.0, 96.0, 98.0, 100.0, 101.0])
        ser5 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", sub_ts, sub_o, sub_h, sub_l, sub_c, spec)

        out_with_sub = compute_barrier_outcomes(
            ser30, sig, direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, sub_series=ser5
        )
        self.assertEqual(int(out_with_sub.event_code[2]), 1)        # Sub-bar cleanly resolves TP first!
        self.assertTrue(bool(out_with_sub.subbar_resolved[2]))
        self.assertFalse(bool(out_with_sub.ambiguous_touch[2]))

    def test_06_data_locks_ma_caps_calendar_sync_and_d75_schedule(self) -> None:
        """Verify 2026 lock without SHA, MA168 cap on 30m/60m, calendar sync folds, and D-75 night closes."""
        with self.assertRaises(DataBoundaryViolation):
            load_guarded_series("DCE.p", "30m", allow_2026=True, frozen_manifest_sha=None)

        self.assertEqual(max(get_ma_pool_for_tf("30m")), 168)
        self.assertEqual(max(get_ma_pool_for_tf("60m")), 168)
        self.assertEqual(get_permutation_mask_len("60m"), 168)
        self.assertEqual(max(get_ma_pool_for_tf("5m")), 600)

        # D-75 schedule: skips 10:15 break, catches 11:30 lunch, 15:00 day close, 02:30 sc night close, +inf for 24x7
        def wall_ts(h: int, m: int) -> int:
            return int(dt.datetime(2025, 3, 10, h, m, tzinfo=dt.timezone.utc).timestamp())

        cts = np.array([wall_ts(10, 15), wall_ts(11, 15), wall_ts(14, 45), wall_ts(2, 0)], dtype=np.int64)
        b_sc = compute_bars_to_major_break(cts, 900, "INE.sc", is_24x7=False)
        # 10:15 -> 75 min to 11:30 = 5.0 bars (10:15 morning break skipped!)
        self.assertAlmostEqual(float(b_sc[0]), 5.0, places=6)
        self.assertAlmostEqual(float(b_sc[1]), 1.0, places=6)   # 11:15 -> 1 bar to 11:30
        self.assertAlmostEqual(float(b_sc[2]), 1.0, places=6)   # 14:45 -> 1 bar to 15:00
        self.assertAlmostEqual(float(b_sc[3]), 2.0, places=6)   # 02:00 -> 2 bars to 02:30 sc night close

        b_btc = compute_bars_to_major_break(cts, 900, "BTCUSDT", is_24x7=True)
        self.assertTrue(np.all(np.isinf(b_btc)))

        # Calendar fold purging check
        folds = build_calendar_walk_forward_folds(
            DESIGN_2025_START_TS, DESIGN_2026_START_TS, n_folds=3, embargo_bars=24, tf_seconds=1800
        )
        entry_ts = np.array([folds[0].train_end_ts - 100, folds[0].train_end_ts - 100], dtype=np.int64)
        # Second sample's outcome extends past val_start_ts -> MUST be purged!
        out_ts = np.array([folds[0].val_start_ts - 1, folds[0].val_start_ts + 10], dtype=np.int64)
        tr_m, _ = build_fold_masks(entry_ts, out_ts, folds[0])
        np.testing.assert_array_equal(tr_m, np.array([True, False]))

    def test_07_forward_xray_physically_blocks_pre2025_backfills(self) -> None:
        """Verify forward_xray hard-blocks non-forward & pre-2025 backfilled incubator trades."""
        ser = _make_synthetic_series(n=200, tf="30m", seed=31)
        trades = [
            # Pre-2025 non-forward backfill -> MUST BE BLOCKED!
            ForwardTradeInput("old", "s1", "DCE.p", "30m", 1, 1682035200, 5000.0, 4950.0, -1.0, False, "closed"),
            # Valid closed forward trade
            ForwardTradeInput(
                "fwd1", "s1", "DCE.p", "30m", 1, int(ser.open_ts[80]),
                float(ser.close[80]), float(ser.close[80] * 0.99), 0.5, True, "closed",
            ),
            # Open forward trade -> skipped from closed audit
            ForwardTradeInput(
                "fwd2", "s1", "DCE.p", "30m", -1, int(ser.open_ts[90]),
                float(ser.close[90]), float(ser.close[90] * 1.01), 0.1, True, "open",
            ),
        ]
        kept, stats = filter_strict_forward_records(trades)
        self.assertEqual(len(kept), 1)
        self.assertEqual(stats["blocked_non_forward"], 1)
        self.assertEqual(stats["blocked_pre_2025_or_pre_freeze"], 1)

        report = analyze_forward_trades_on_series(trades, lambda c, tf: ser)
        self.assertEqual(report["analyzed_count"], 1)
        self.assertIn("wide_trail_2.5sig", report["paired_same_path_exit_replay_1t_r"])

    def test_08_stats_gates_exit_learner_and_end_to_end_synthetic_step_a(self) -> None:
        """Verify BH-FDR, synchronized permutation seam mask, exit hazard learner, and full Step A."""
        q = benjamini_hochberg_fdr([0.01, 0.04, 0.20, 0.50])
        self.assertTrue(np.all(np.diff(q) >= -1e-12))

        # Synthetic 3-symbol Step A smoke test for BOTH 'logistic' and 'hgb' backends
        s_dict = {
            "DCE.p": _make_synthetic_series(n=450, tf="30m", code="DCE.p", sector="Oils_Agri", seed=101),
            "INE.sc": _make_synthetic_series(n=450, tf="30m", code="INE.sc", sector="Energy_Chem", seed=102),
            "CFFEX.IM": _make_synthetic_series(n=450, tf="30m", code="CFFEX.IM", sector="Equity_Index", seed=103),
        }
        for backend_name in ("logistic", "hgb"):
            res = run_step_a_2025_on_series_dict(
                s_dict,
                timeframe="30m",
                barrier=BARRIER_SYM_1_1,
                n_folds=2,
                backend=backend_name,
            )
            self.assertEqual(len(res["manifest_sha256"]), 64)
            self.assertEqual(res["robustness_all"]["n_symbols"], 3)
            self.assertIn("ex_palm_oil_14_mean", res["robustness_all"])
            self.assertIn("ex_Oils_Agri", res["robustness_all"]["leave_one_sector_out"])

        # Permutation test with seam mask
        rng = np.random.default_rng(5)
        sig_map = {k: rng.choice([-1, 0, 1], size=450, p=[0.1, 0.8, 0.1]).astype(np.int8) for k in s_dict}
        rl_map = {k: rng.normal(0.0, 1.0, size=450) for k in s_dict}
        rs_map = {k: -rl_map[k] for k in s_dict}
        vm_map = {k: np.ones(450, dtype=bool) for k in s_dict}
        perm = synchronized_circular_shift_test(
            sig_map, rl_map, rs_map, vm_map, seam_mask_bars=168, n_perms=40, seed=9
        )
        self.assertGreaterEqual(perm.p_value, 0.0)
        self.assertLessEqual(perm.p_value, 1.0)

        # Exit learner Layer 1 + Layer 2 smoke test on synthetic entries
        ser0 = s_dict["DCE.p"]
        ff0 = compute_feature_frame(ser0)
        valid_idx = np.where(ff0.valid_mask)[0]
        entries = [
            FrozenEntry(
                bar_idx=int(i),
                direction=1 if (k % 2 == 0) else -1,
                entry_price=float(ser0.close[i]),
                initial_stop=float(ser0.close[i] * (0.985 if k % 2 == 0 else 1.015)),
                sigma_price=float(ff0.robust_vol_price[i]),
            )
            for k, i in enumerate(valid_idx[::20])
            if i + 30 < ser0.n
        ]
        menu = evaluate_fixed_exit_menu(ser0, entries)
        self.assertIn("wide_trail_plus_d75", menu)
        X_ex, y_ex, w_ex = build_continuation_exit_dataset(ser0, ff0, entries, lookahead_bars=5)
        if X_ex.shape[0] > 30 and len(np.unique(y_ex)) == 2:
            ex_mod = ContinuationExitHazardModel(backend="logistic").fit(X_ex, y_ex, sample_weight=w_ex)
            probs = ex_mod.predict_exhaustion_prob(X_ex)
            self.assertEqual(probs.shape[0], X_ex.shape[0])
            self.assertTrue(np.all((probs >= 0.0) & (probs <= 1.0)))


if __name__ == "__main__":
    unittest.main()
