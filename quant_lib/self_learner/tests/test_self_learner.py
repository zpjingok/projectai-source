"""Comprehensive 15-Test Adversarial Synthetic Verification Suite (v5.5 — Warmup + Family E).

STRICTLY ZERO REAL MARKET DATA ACCESS:
Covers ALL 10 original audit issues + ALL 8 re-audit counterexamples ([CE-1]..[CE-8]) + v5.5 upgrades:
 1. Zero look-ahead prefix truncation invariance (< 1e-12) across FULL MA(3..600) + ALL Families A..E.
 2. Exact end-to-end log-reflection symmetry across Features (A..E, 20 macro cols incl. Soft-Mode TPO
    & HTF swing stepping) + Preprocessor + Log Barriers + Track A/B + Timeout + 3-Class (< 1e-10).
 3. Audit #1: Pure zero-drift competing-risks hazard calibration (NO 5.26x future-step distortion).
 4. [CE-1]: Asymmetric 1.5:0.75 zero-drift random walk (step_std=0.30σ, high survival) verifies
    horizon-aligned `fit_intercept=True` timeout residual & unbiased `predict_net_edge` at h=8, 12 & 3-class.
 5. Audit #3/#4: Symmetric double-gate blocks lesser-of-two-evils; VolatilityOnlyBaseline uses EVEN features only.
 6. Audit #6 + Shared-Day Grid: Pre-sliced negative-mean permutation has zero 0.0-fill bias AND
    shared-trading-day calendar shift aligns multi-symbol day-only vs night-session assets cleanly.
 7. Audit #6: Per-symbol causal volatility stratification immune to cross-symbol beta scale differences.
 8. [CE-2 / CE-3]: Quiet flat bar NOT locked; lunch & Fri-night->Mon-morning continuations NEVER reset
    `session_ref`; signed polarity `+1/-1`; `next_open` blocks ALL consecutive same-direction locks.
 9. [CE-6 / Audit #8]: Commodity `09:45` 15m -> 6.0 bars, CFFEX.IM -> 7.0; KeyError/NaN guards;
    `60m` `11:00` clamps to `11:30`, `INE.sc` `02:00` clamps to `02:30`; D-75 exits at `11:30`.
10. [CE-5 / Audit #9]: Sub-bar open gap & dual-touch limit-down + V-rebound unlocks INSIDE parent bar
    (negative loss, NEVER +0.78σ); timeout adverse limit deferral; uniqueness span starts at `i+1`.
11. [CE-7]: Horizon-isolated `hold_bars_by_h[3]` never inherits `H=12` cooldown; deferred lock bookkeeping.
12. [CE-4 / Audit #10]: Exit clamp below `cj`; `forward_xray` explicit `ts_anchor="close"` matches bar 80
    (NEVER hijacked to 81), catches bar 81 `-5%` stopout before rally, and refuses Q1.
13. [CE-8]: End-to-end Step A (1.5:0.75, ALL A..E) -> SHA256 freeze -> Step B (<2027 lock) + CLI checks.
14. [v5.5 Warmup Isolation]: 700-bar read-only 2024 warmup enables MA600/E1(480) on 2025 bar 0 while
    physically blocking warmup bars from `valid_mask`, `fillable`, labels, uniqueness concurrency & folds;
    `warmup_bars > 700` raises `DataBoundaryViolation`.
15. [v5.5 Family E Extremes]: Exact 20-col Family E inventory, log-domain Soft-Mode TPO immunity to
    +40σ underflow, dimensionless equal-high reflection invariance & swing-step vs megaphone discrimination.
"""
from __future__ import annotations

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DESIGN_2027_START_TS,
    DataBoundaryViolation,
    InstrumentCostSpec,
    OHLCVSeries,
    build_ohlc_series_from_arrays,
    compute_bars_and_ts_to_major_break,
    load_guarded_series,
)
from quant_lib.self_learner.exit_learner import (
    FrozenEntry,
    _simulate_single_trade_exit,
)
from quant_lib.self_learner.features import (
    ALL_FAMILIES,
    BASE_ABCD_FAMILIES,
    MACRO_E_FAMILIES,
    TrainFoldPreprocessor,
    compute_feature_frame,
    reflect_ohlc_prices,
)
from quant_lib.self_learner.forward_xray import (
    ForwardTradeInput,
    analyze_forward_trades_on_series,
)
from quant_lib.self_learner.labels import (
    BARRIER_CLEAN_15_075,
    BARRIER_SYM_1_1,
    compute_barrier_outcomes,
    compute_uniqueness_weights,
    evaluate_major_break_flat_control,
    select_first_trigger_mask,
)
from quant_lib.self_learner.models import (
    DiscreteCompetingRisksModel,
    DistilledRuleTreeScorer,
    FixedHorizonThreeClassModel,
    VolatilityOnlyBaseline,
    apply_symmetric_double_gate,
)
from quant_lib.self_learner.pipeline import (
    load_verified_frozen_bundle,
    main as pipeline_main,
    run_step_a_2025_on_series_dict,
    run_step_b_2026_on_series_dict,
    save_frozen_step_a_bundle,
)
from quant_lib.self_learner.stats_gate import (
    evaluate_matched_volatility_stratification,
    synchronized_circular_shift_test,
)


def _wts(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    return int(dt.datetime(year, month, day, hour, minute, tzinfo=dt.timezone.utc).timestamp())


def _make_synthetic_series(
    n: int = 600,
    *,
    tf: str = "30m",
    code: str = "DCE.p",
    sector: str = "Oils_Agri",
    seed: int = 7,
    start_ts: int = DESIGN_2025_START_TS + 3600,
    drift: float = 0.0,
    vol: float = 0.004,
    base_price: float = 5000.0,
    is_24x7: bool = True,
    eval_window_mask: np.ndarray | None = None,
) -> OHLCVSeries:
    rng = np.random.default_rng(seed)
    tf_sec = {"1m": 60, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600}[tf]
    ts = start_ts + np.arange(n, dtype=np.int64) * tf_sec

    log_ret = rng.normal(drift, vol, size=n)
    log_c = np.log(base_price) + np.cumsum(log_ret)
    log_o = np.empty(n, dtype=np.float64)
    log_o[0] = np.log(base_price)
    log_o[1:] = log_c[:-1] + rng.normal(0.0, vol * 0.25, size=n - 1)
    up_w = np.abs(rng.normal(0.0, vol * 0.6, size=n)) + 1e-4
    dn_w = np.abs(rng.normal(0.0, vol * 0.6, size=n)) + 1e-4
    log_h = np.maximum(log_o, log_c) + up_w
    log_l = np.minimum(log_o, log_c) - dn_w

    spec = InstrumentCostSpec(
        code=code, name=code, tick=1.0, sector=sector, fee_intraday_ticks=0.5, fee_overnight_ticks=0.5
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
        is_24x7=is_24x7,
        eval_window_mask=eval_window_mask,
    )


class TestSelfLearnerV55WarmupAndFamilyE(unittest.TestCase):
    def test_01_zero_lookahead_prefix_truncation(self) -> None:
        ser_full = _make_synthetic_series(n=950, tf="30m", seed=11)
        ff_full = compute_feature_frame(ser_full, include_families=ALL_FAMILIES)
        for cut in (720, 820, 900):
            ser_cut = build_ohlc_series_from_arrays(
                ser_full.symbol,
                ser_full.timeframe,
                ser_full.open_ts[:cut],
                ser_full.open[:cut],
                ser_full.high[:cut],
                ser_full.low[:cut],
                ser_full.close[:cut],
                ser_full.cost_spec,
                is_24x7=True,
            )
            ff_cut = compute_feature_frame(ser_cut, include_families=ALL_FAMILIES)
            valid = ff_cut.valid_mask
            self.assertTrue(np.any(valid))
            self.assertLess(float(np.max(np.abs(ff_full.values[:cut][valid] - ff_cut.values[valid]))), 1e-12)
            self.assertLess(
                float(np.max(np.abs(ff_full.causal_vol_pct[:cut][valid] - ff_cut.causal_vol_pct[valid]))), 1e-12
            )

    def test_02_end_to_end_log_reflection_symmetry_features_barriers_track_b_and_timeout(self) -> None:
        """Audit #2/#5 + v5.5: Exact P -> P' mirror symmetry across FULL MA600 + ALL A..E + Models."""
        ser = _make_synthetic_series(n=920, tf="30m", seed=23, vol=0.015)
        ff = compute_feature_frame(ser, include_families=ALL_FAMILIES)
        o_r, h_r, l_r, c_r = reflect_ohlc_prices(ser.open, ser.high, ser.low, ser.close)
        ser_r = build_ohlc_series_from_arrays(
            ser.symbol, ser.timeframe, ser.open_ts, o_r, h_r, l_r, c_r, ser.cost_spec, is_24x7=True
        )
        ff_r = compute_feature_frame(ser_r, include_families=ALL_FAMILIES)

        valid = ff.valid_mask & ff_r.valid_mask
        self.assertGreater(int(np.sum(valid)), 200)
        self.assertLess(float(np.max(np.abs(ff_r.values[valid] - ff.reflect_features()[valid]))), 1e-11)

        prep_orig = TrainFoldPreprocessor.fit(ff.values[valid], ff.names, ff.parity)
        prep_refl = TrainFoldPreprocessor.fit(ff_r.values[valid], ff_r.names, ff_r.parity)
        self.assertEqual(prep_orig.keep_indices, prep_refl.keep_indices)
        self.assertLess(float(np.max(np.abs(prep_orig.centers - prep_refl.centers))), 1e-11)
        self.assertLess(float(np.max(np.abs(prep_orig.scales - prep_refl.scales))), 1e-11)

        # Log-space barriers on asymmetric 1.5:0.75: Long(P) == Short(P')
        lo_orig = compute_barrier_outcomes(ser, ff.robust_vol_log, direction=1, barrier=BARRIER_CLEAN_15_075)
        so_orig = compute_barrier_outcomes(ser, ff.robust_vol_log, direction=-1, barrier=BARRIER_CLEAN_15_075)
        lo_refl = compute_barrier_outcomes(ser_r, ff_r.robust_vol_log, direction=1, barrier=BARRIER_CLEAN_15_075)
        so_refl = compute_barrier_outcomes(ser_r, ff_r.robust_vol_log, direction=-1, barrier=BARRIER_CLEAN_15_075)
        m = valid & lo_orig.fillable & so_orig.fillable & lo_refl.fillable & so_refl.fillable
        self.assertTrue(np.any(m))
        np.testing.assert_array_equal(lo_orig.event_code[m], so_refl.event_code[m])
        np.testing.assert_array_equal(lo_orig.event_step[m], so_refl.event_step[m])
        self.assertLess(float(np.max(np.abs(lo_orig.gross_ret_sigma[m] - so_refl.gross_ret_sigma[m]))), 1e-11)
        self.assertLess(float(np.max(np.abs(lo_orig.gross_ret_by_h[8][m] - so_refl.gross_ret_by_h[8][m]))), 1e-11)

        Z = prep_orig.transform(ff.values[m])
        Z_r = prep_refl.transform(ff_r.values[m])

        # Track A competing-risks + intercept-enabled timeout_regs_ MUST be exact mirror-invariant
        ma1 = DiscreteCompetingRisksModel(backend="logistic", max_horizon=12).fit_mirrored(
            Z,
            prep_orig.keep_parity,
            lo_orig.event_code[m],
            lo_orig.event_step[m],
            so_orig.event_code[m],
            so_orig.event_step[m],
            long_gross_ret=lo_orig.gross_ret_sigma[m],
            short_gross_ret=so_orig.gross_ret_sigma[m],
            long_code_by_h={8: lo_orig.event_code_by_h[8][m], 12: lo_orig.event_code_by_h[12][m]},
            short_code_by_h={8: so_orig.event_code_by_h[8][m], 12: so_orig.event_code_by_h[12][m]},
            long_gross_by_h={8: lo_orig.gross_ret_by_h[8][m], 12: lo_orig.gross_ret_by_h[12][m]},
            short_gross_by_h={8: so_orig.gross_ret_by_h[8][m], 12: so_orig.gross_ret_by_h[12][m]},
        )
        ma2 = DiscreteCompetingRisksModel(backend="logistic", max_horizon=12).fit_mirrored(
            Z_r,
            prep_refl.keep_parity,
            lo_refl.event_code[m],
            lo_refl.event_step[m],
            so_refl.event_code[m],
            so_refl.event_step[m],
            long_gross_ret=lo_refl.gross_ret_sigma[m],
            short_gross_ret=so_refl.gross_ret_sigma[m],
            long_code_by_h={8: lo_refl.event_code_by_h[8][m], 12: lo_refl.event_code_by_h[12][m]},
            short_code_by_h={8: so_refl.event_code_by_h[8][m], 12: so_refl.event_code_by_h[12][m]},
            long_gross_by_h={8: lo_refl.gross_ret_by_h[8][m], 12: lo_refl.gross_ret_by_h[12][m]},
            short_gross_by_h={8: so_refl.gross_ret_by_h[8][m], 12: so_refl.gross_ret_by_h[12][m]},
        )
        e1_long, _ = ma1.predict_net_edge(Z, horizon=8, tp_mult=1.5, sl_mult=0.75, cost_sigma=0.0)
        e2_short, _ = ma2.predict_net_edge(Z, horizon=8, tp_mult=1.5, sl_mult=0.75, cost_sigma=0.0)
        self.assertLess(float(np.max(np.abs(e1_long - e2_short))), 1e-10)

        # FixedHorizonThreeClassModel WITH intercept-enabled timeout residual MUST also be exact mirror-invariant
        m3_1 = FixedHorizonThreeClassModel().fit_mirrored(
            Z,
            prep_orig.keep_parity,
            lo_orig.event_code_by_h[8][m],
            so_orig.event_code_by_h[8][m],
            long_gross_h=lo_orig.gross_ret_by_h[8][m],
            short_gross_h=so_orig.gross_ret_by_h[8][m],
        )
        m3_2 = FixedHorizonThreeClassModel().fit_mirrored(
            Z_r,
            prep_refl.keep_parity,
            lo_refl.event_code_by_h[8][m],
            so_refl.event_code_by_h[8][m],
            long_gross_h=lo_refl.gross_ret_by_h[8][m],
            short_gross_h=so_refl.gross_ret_by_h[8][m],
        )
        g3_1 = m3_1.predict_net_edge(Z, tp_mult=1.5, sl_mult=0.75, cost_sigma=0.0)
        g3_2 = m3_2.predict_net_edge(Z, tp_mult=1.5, sl_mult=0.75, cost_sigma=0.0)
        self.assertLess(float(np.max(np.abs(g3_1 - g3_2))), 1e-10)

        # Mirrored Track B distilled tree
        tb1 = DistilledRuleTreeScorer(max_depth=3).fit_mirrored(
            Z, prep_orig.keep_parity, lo_orig.gross_ret_sigma[m], so_orig.gross_ret_sigma[m], prep_orig.keep_names
        )
        tb2 = DistilledRuleTreeScorer(max_depth=3).fit_mirrored(
            Z_r, prep_refl.keep_parity, lo_refl.gross_ret_sigma[m], so_refl.gross_ret_sigma[m], prep_refl.keep_names
        )
        self.assertLess(float(np.max(np.abs(tb1.predict(Z) - tb2.predict(Z)))), 1e-10)
        self.assertLess(float(np.max(np.abs(tb1.predict(Z_r) - tb2.predict(Z_r)))), 1e-10)

    def test_03_audit_fix_1_unbiased_competing_risks_hazard_calibration(self) -> None:
        """Audit #1 Counterexample: True h1+=5%, h1-=5% -> model MUST recover ~5% (NOT 26.3%!)."""
        rng = np.random.default_rng(2025)
        n = 4000
        h_true = 0.05
        max_h = 12
        ec = np.zeros(n, dtype=np.int8)
        st = np.full(n, max_h, dtype=np.int16)
        for i in range(n):
            for s in range(1, max_h + 1):
                u = rng.random()
                if u < h_true:
                    ec[i], st[i] = 1, s
                    break
                elif u < 2.0 * h_true:
                    ec[i], st[i] = -1, s
                    break
        X = rng.normal(0.0, 1.0, size=(n, 3))
        mod = DiscreteCompetingRisksModel(backend="logistic", max_horizon=max_h, l2_reg=1.0).fit(X, ec, st)
        cif = mod.predict_cif(X[:200])
        self.assertAlmostEqual(float(np.mean(cif.f_plus[:, 0])), h_true, delta=0.015)
        self.assertAlmostEqual(float(np.mean(cif.f_minus[:, 0])), h_true, delta=0.015)

    def test_04_ce1_asymmetric_barrier_zero_drift_timeout_residual_unbiased(self) -> None:
        """[CE-1] Counterexample: 1.5:0.75 zero-drift random walk (step_std=0.30σ, high survival).

        Previously `fit_intercept=False` crushed timeout residual to ~0 and biased `predict_net_edge`
        to `-0.13σ`. With horizon-aligned `fit_intercept=True`, BOTH `h=8` and `h=12` competing-risks
        AND 3-class zero-cost expected edges MUST match true zero-drift expectation (~0.0 ± 0.05σ).
        """
        rng = np.random.default_rng(77)
        n = 5000
        max_h = 12
        tp_m, sl_m = 1.5, 0.75
        ec12 = np.zeros(n, dtype=np.int8)
        st12 = np.full(n, max_h, dtype=np.int16)
        gr12 = np.zeros(n, dtype=np.float64)
        ec8 = np.zeros(n, dtype=np.int8)
        gr8 = np.zeros(n, dtype=np.float64)

        for i in range(n):
            pos = 0.0
            resolved = False
            code = 0
            ret = 0.0
            for s in range(1, max_h + 1):
                pos += float(rng.normal(0.0, 0.30))
                if not resolved:
                    if pos >= tp_m:
                        code, ret, resolved = 1, tp_m, True
                        st12[i] = s
                    elif pos <= -sl_m:
                        code, ret, resolved = -1, -sl_m, True
                        st12[i] = s
                if s == 8:
                    ec8[i] = code if resolved else 0
                    gr8[i] = ret if resolved else pos
            ec12[i] = code if resolved else 0
            gr12[i] = ret if resolved else pos

        # Verify survival & positive conditional timeout drift exist (~50% survival, > +0.20σ timeout mean)
        self.assertGreater(float(np.mean(ec12 == 0)), 0.35)
        self.assertGreater(float(np.mean(gr12[ec12 == 0])), 0.20)
        self.assertGreater(float(np.mean(gr8[ec8 == 0])), 0.15)

        X = rng.normal(0.0, 1.0, size=(n, 3))
        mod = DiscreteCompetingRisksModel(backend="logistic", max_horizon=max_h, l2_reg=2.0).fit(
            X,
            ec12,
            st12,
            gross_ret_sigma=gr12,
            event_code_by_h={8: ec8, 12: ec12},
            gross_ret_by_h={8: gr8, 12: gr12},
        )
        X_te = rng.normal(0.0, 1.0, size=(500, 3))
        to_8 = mod.predict_timeout_residual(X_te, horizon=8, clip_lo=-sl_m, clip_hi=tp_m)
        to_12 = mod.predict_timeout_residual(X_te, horizon=12, clip_lo=-sl_m, clip_hi=tp_m)
        self.assertGreater(float(np.mean(to_8)), 0.12)
        self.assertGreater(float(np.mean(to_12)), 0.18)

        edge_8, _ = mod.predict_net_edge(X_te, horizon=8, tp_mult=tp_m, sl_mult=sl_m, cost_sigma=0.0)
        edge_12, _ = mod.predict_net_edge(X_te, horizon=12, tp_mult=tp_m, sl_mult=sl_m, cost_sigma=0.0)
        self.assertAlmostEqual(float(np.mean(edge_8)), 0.0, delta=0.05)
        self.assertAlmostEqual(float(np.mean(edge_12)), 0.0, delta=0.05)

        # Direct rival FixedHorizonThreeClassModel with timeout residual MUST also be unbiased near 0.0!
        m3 = FixedHorizonThreeClassModel(l2_reg=2.0).fit_mirrored(
            X, np.array([1, -1, 1], dtype=np.int8), ec8, ec8, long_gross_h=gr8, short_gross_h=gr8
        )
        edge_3c = m3.predict_net_edge(X_te, tp_mult=tp_m, sl_mult=sl_m, cost_sigma=0.0)
        self.assertAlmostEqual(float(np.mean(edge_3c)), 0.0, delta=0.05)

    def test_05_double_gate_and_volatility_move_baseline_no_fee_subsidy(self) -> None:
        dec = apply_symmetric_double_gate(
            np.array([-0.05, 0.20, -0.10]), np.array([-0.30, -0.05, 0.25]), tau_abs=0.0, tau_diff=0.10
        )
        np.testing.assert_array_equal(dec.signal, np.array([0, 1, -1], dtype=np.int8))

        rng = np.random.default_rng(9)
        X = rng.normal(0.0, 1.0, size=(300, 4))
        names = ["bar_amp", "vol_ratio_5_20", "ma_slope_60_8", "bar_body"]
        parity = np.array([1, 1, -1, -1], dtype=np.int8)
        moved = (X[:, 0] > 0.0).astype(np.int8)
        vb = VolatilityOnlyBaseline().fit(X, names, parity, moved)
        probs = vb.predict_move_prob(X)
        self.assertTrue(np.all((probs >= 0.0) & (probs <= 1.0)))
        self.assertEqual(vb.vol_col_indices_, [0, 1])

    def test_06_permutation_slice_no_zero_bias_and_shared_trading_day_grid(self) -> None:
        """Audit #6 + v5.4: Negative-mean null has zero 0.0-fill bias AND shared trading-day sync aligns unequal-bar assets."""
        n = 500
        vm = np.zeros(n, dtype=bool)
        vm[200:] = True
        sig = np.zeros(n, dtype=np.int8)
        sig[210:260] = 1
        rl = np.full(n, -0.20, dtype=np.float64)
        rs = np.full(n, -0.20, dtype=np.float64)
        res = synchronized_circular_shift_test(
            {"DCE.p": sig}, {"DCE.p": rl}, {"DCE.p": rs}, {"DCE.p": vm}, seam_mask_bars=12, n_perms=100, seed=3
        )
        self.assertAlmostEqual(res.null_mean, -0.20, places=6)
        self.assertAlmostEqual(res.observed_stat, -0.20, places=6)

        # Shared trading-day synchronization across day-only (8 bars/day) vs night-session (16 bars/day) over 30 days
        ts_day, ts_night = [], []
        for d in range(1, 31):
            base_day = _wts(2025, 3, d, 9, 0)
            for b in range(8):
                ts_day.append(base_day + b * 1800)
            for b in range(16):
                ts_night.append(base_day + b * 1800)
        ts_day_arr = np.array(ts_day, dtype=np.int64)
        ts_night_arr = np.array(ts_night, dtype=np.int64)
        sig_d = np.ones_like(ts_day_arr, dtype=np.int8)
        sig_n = np.ones_like(ts_night_arr, dtype=np.int8)
        res_grid = synchronized_circular_shift_test(
            {"DCE.lh": sig_d, "INE.sc": sig_n},
            {"DCE.lh": np.full(ts_day_arr.size, -0.15), "INE.sc": np.full(ts_night_arr.size, -0.15)},
            {"DCE.lh": np.full(ts_day_arr.size, -0.15), "INE.sc": np.full(ts_night_arr.size, -0.15)},
            {"DCE.lh": np.ones(ts_day_arr.size, dtype=bool), "INE.sc": np.ones(ts_night_arr.size, dtype=bool)},
            symbol_timestamps={"DCE.lh": ts_day_arr, "INE.sc": ts_night_arr},
            seam_mask_bars=4,
            n_perms=80,
            seed=19,
        )
        self.assertEqual(res_grid.n_perms_valid, 80)
        self.assertAlmostEqual(res_grid.null_mean, -0.15, places=6)

    def test_07_audit_fix_6_per_symbol_causal_vol_stratification(self) -> None:
        s_hi = _make_synthetic_series(n=900, tf="30m", code="GFEX.lc", vol=0.020, seed=41)
        s_lo = _make_synthetic_series(n=900, tf="30m", code="SHFE.sp", vol=0.002, seed=42)
        ff_hi = compute_feature_frame(s_hi)
        ff_lo = compute_feature_frame(s_lo)
        self.assertLess(float(np.nanmin(ff_hi.causal_vol_pct)), 0.15)
        self.assertGreater(float(np.nanmax(ff_hi.causal_vol_pct)), 0.85)
        self.assertLess(float(np.nanmin(ff_lo.causal_vol_pct)), 0.15)
        self.assertGreater(float(np.nanmax(ff_lo.causal_vol_pct)), 0.85)

        vp = np.concatenate([ff_hi.causal_vol_pct, ff_lo.causal_vol_pct])
        elig = np.concatenate([ff_hi.valid_mask, ff_lo.valid_mask])
        sig = np.ones_like(elig, dtype=np.int8)
        audit = evaluate_matched_volatility_stratification(
            vp, sig, sig, np.zeros_like(vp), np.zeros_like(vp), elig
        )
        self.assertEqual(len(audit.strata), 3)
        self.assertTrue(all(st.n_trades > 0 for st in audit.strata))

    def test_08_ce2_ce3_limit_lock_across_lunch_night_and_consecutive_next_open_block(self) -> None:
        """[CE-2 / CE-3]: Quiet flat NOT locked; lunch & night->morning NEVER reset session_ref; consecutive next_open blocked."""
        spec_lh = InstrumentCostSpec("DCE.lh", "lh", tick=5.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ts_q = _wts(2025, 3, 10, 9, 0) + np.arange(5, dtype=np.int64) * 300
        ser_q = build_ohlc_series_from_arrays(
            "KQ.i@DCE.lh",
            "5m",
            ts_q,
            np.array([15000.0, 15000.0, 15000.0, 13800.0, 13850.0]),
            np.array([15020.0, 15000.0, 15010.0, 13800.0, 13900.0]),
            np.array([14980.0, 15000.0, 14990.0, 13800.0, 13800.0]),
            np.array([15000.0, 15000.0, 15000.0, 13800.0, 13880.0]),
            spec_lh,
        )
        self.assertFalse(bool(ser_q.is_limit_lock[1]))
        self.assertEqual(int(ser_q.limit_lock_dir[3]), -1)

        # [CE-2]: DCE.p 15m locks +6% limit-up at 11:00, 11:15 AND continues locked after lunch at 13:30, 13:45!
        spec_p = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ts_lunch = np.array(
            [
                _wts(2025, 3, 10, 10, 45),
                _wts(2025, 3, 10, 11, 0),
                _wts(2025, 3, 10, 11, 15),
                _wts(2025, 3, 10, 13, 30),
                _wts(2025, 3, 10, 13, 45),
                _wts(2025, 3, 10, 14, 45),  # unlocks before day close
                _wts(2025, 3, 10, 21, 0),   # NEW settlement day after 15:00 close -> flat at 106 is NOT locked!
            ],
            dtype=np.int64,
        )
        o_l = np.array([100.0, 106.0, 106.0, 106.0, 106.0, 105.5, 106.0])
        h_l = np.array([100.5, 106.0, 106.0, 106.0, 106.0, 106.0, 106.0])
        l_l = np.array([99.5, 106.0, 106.0, 106.0, 106.0, 105.0, 106.0])
        c_l = np.array([100.0, 106.0, 106.0, 106.0, 106.0, 106.0, 106.0])
        ser_lunch = build_ohlc_series_from_arrays("KQ.i@DCE.p", "15m", ts_lunch, o_l, h_l, l_l, c_l, spec_p)
        np.testing.assert_array_equal(
            ser_lunch.limit_lock_dir, np.array([0, 1, 1, 1, 1, 0, 0], dtype=np.int8)
        )

        # Friday night limit-down (-6%) continuing into Monday 09:00 morning MUST remain locked (-1)!
        ts_fri_mon = np.array(
            [
                _wts(2025, 3, 7, 14, 45),  # Fri day close = 100
                _wts(2025, 3, 7, 21, 0),   # Fri night (new settlement day) limit-down 94
                _wts(2025, 3, 7, 22, 45),  # still locked 94
                _wts(2025, 3, 10, 9, 0),   # Mon morning SAME settlement day -> STILL locked 94!
            ],
            dtype=np.int64,
        )
        ser_fm = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p",
            "15m",
            ts_fri_mon,
            np.array([100.0, 94.0, 94.0, 94.0]),
            np.array([100.5, 94.0, 94.0, 94.0]),
            np.array([99.5, 94.0, 94.0, 94.0]),
            np.array([100.0, 94.0, 94.0, 94.0]),
            spec_p,
        )
        np.testing.assert_array_equal(ser_fm.limit_lock_dir, np.array([0, -1, -1, -1], dtype=np.int8))

        # [CE-3]: Consecutive 3 one-word limit-up bars at 106.0 -> next_open BUY blocked on ALL bars 0, 1, 2!
        n_c = 12
        ts_c = _wts(2025, 3, 10, 9, 0) + np.arange(n_c, dtype=np.int64) * 300
        o_c = np.full(n_c, 106.0)
        h_c = np.full(n_c, 106.0)
        l_c = np.full(n_c, 106.0)
        c_c = np.full(n_c, 106.0)
        o_c[0], h_c[0], l_c[0], c_c[0] = 100.0, 100.5, 99.5, 100.0
        # Unlock from bar 4 onward
        o_c[4:], h_c[4:], l_c[4:], c_c[4:] = 106.0, 107.0, 105.0, 106.5
        ser_c = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", ts_c, o_c, h_c, l_c, c_c, spec_p)
        np.testing.assert_array_equal(ser_c.limit_lock_dir[:5], np.array([0, 1, 1, 1, 0], dtype=np.int8))
        out_long = compute_barrier_outcomes(
            ser_c, np.full(n_c, 0.02), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=4, entry_mode="next_open"
        )
        out_short = compute_barrier_outcomes(
            ser_c, np.full(n_c, 0.02), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=4, entry_mode="next_open"
        )
        # Long next_open blocked on i=0 (bar 1 locked +1), i=1 (bar 2 locked +1), i=2 (bar 3 locked +1), allowed at i=3 (bar 4 unlocked)
        np.testing.assert_array_equal(out_long.fillable[:4], np.array([False, False, False, True]))
        # Short next_open CAN sell into limit-up board
        np.testing.assert_array_equal(out_short.fillable[:4], np.array([True, True, True, True]))

    def test_09_ce6_session_close_clamp_1015_halt_and_60m_d75_lunch_flat(self) -> None:
        """[CE-6 / Audit #8]: 60m 11:00 bar closes at 11:30 (NOT 12:00); INE.sc 02:00 closes at 02:30; D-75 exits at 11:30."""
        b_p, ts_p = compute_bars_and_ts_to_major_break(
            np.array([_wts(2025, 3, 10, 9, 45), _wts(2025, 3, 10, 10, 15)], dtype=np.int64), 900, "DCE.p"
        )
        self.assertAlmostEqual(float(b_p[0]), 6.0, places=6)
        self.assertAlmostEqual(float(b_p[1]), 4.0, places=6)
        self.assertEqual(int(ts_p[0]), _wts(2025, 3, 10, 11, 30))

        b_im, _ = compute_bars_and_ts_to_major_break(np.array([_wts(2025, 3, 10, 9, 45)], dtype=np.int64), 900, "CFFEX.IM")
        self.assertAlmostEqual(float(b_im[0]), 7.0, places=6)

        with self.assertRaises(KeyError):
            compute_bars_and_ts_to_major_break(
                np.array([_wts(2025, 3, 10, 9, 45)], dtype=np.int64), 900, "UNKNOWN.xyz", is_24x7=False
            )

        spec_p = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        with self.assertRaises(ValueError):
            build_ohlc_series_from_arrays(
                "KQ.i@DCE.p",
                "15m",
                np.array([_wts(2025, 3, 10, 9, 30), _wts(2025, 3, 10, 9, 45)]),
                np.array([100.0, np.nan]),
                np.array([101.0, 101.0]),
                np.array([99.0, 99.0]),
                np.array([100.0, 100.0]),
                spec_p,
            )

        # [CE-6] Exact 60m morning + post-lunch crash counterexample:
        # 09:00 (close 10:00, c=100) enters long; 10:00 (close 11:00, c=100); 11:00 (TRUE close 11:30, c=103); 13:30 crashes to 80!
        ts60 = np.array(
            [
                _wts(2025, 3, 10, 9, 0),
                _wts(2025, 3, 10, 10, 0),
                _wts(2025, 3, 10, 11, 0),
                _wts(2025, 3, 10, 13, 0),
                _wts(2025, 3, 10, 14, 0),
                _wts(2025, 3, 10, 21, 0),
                _wts(2025, 3, 10, 22, 0),
            ],
            dtype=np.int64,
        )
        o60 = np.array([100.0, 100.0, 100.0, 80.0, 80.0, 80.0, 80.0])
        h60 = np.array([100.5, 100.5, 103.0, 81.0, 81.0, 81.0, 81.0])
        l60 = np.array([99.5, 99.5, 99.5, 79.0, 79.0, 79.0, 79.0])
        c60 = np.array([100.0, 100.0, 103.0, 80.0, 80.0, 80.0, 80.0])
        ser60 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts60, o60, h60, l60, c60, spec_p)
        # 11:00 bar MUST clamp to 11:30 (NOT 12:00!)
        self.assertEqual(int(ser60.close_ts[2]), _wts(2025, 3, 10, 11, 30))

        out60 = compute_barrier_outcomes(ser60, np.full(ts60.size, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=4)
        ctrl60 = evaluate_major_break_flat_control(ser60, out60, min_bars_before_break=1)
        self.assertTrue(bool(ctrl60["forced_flat_mask"][0]))
        # Must flatten at bar 2 (11:00-11:30 close=103.0 -> net ~ +0.29σ..+0.56σ), NOT prematurely at bar 1 (100.0 -> -0.30σ)!
        self.assertGreater(float(ctrl60["net_ret_1t_sigma"][0]), 0.20)

        # INE.sc 60m night close: 02:00 bar MUST clamp to 02:30 (NOT 03:00!)
        spec_sc = InstrumentCostSpec("INE.sc", "sc", tick=0.1, sector="Energy_Chem", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_sc = build_ohlc_series_from_arrays(
            "KQ.i@INE.sc",
            "60m",
            np.array([_wts(2025, 3, 11, 1, 0), _wts(2025, 3, 11, 2, 0), _wts(2025, 3, 11, 9, 0)], dtype=np.int64),
            np.array([500.0, 500.0, 500.0]),
            np.array([501.0, 501.0, 501.0]),
            np.array([499.0, 499.0, 499.0]),
            np.array([500.0, 500.0, 500.0]),
            spec_sc,
        )
        self.assertEqual(int(ser_sc.close_ts[1]), _wts(2025, 3, 11, 2, 30))

    def test_10_ce5_subbar_limit_break_v_rebound_and_timeout_limit_deferral(self) -> None:
        """[CE-5 / Audit #9]: Sub-bar limit-down + V-rebound unlocks INSIDE parent bar (negative loss, NEVER +0.78σ!); timeout checks lock."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        n = 12
        ts = t0 + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0)
        h = np.full(n, 101.0)
        l = np.full(n, 99.0)
        c = np.full(n, 100.0)

        # [CE-5] Case A (open_past_sl): Bar 1 opens gap limit-down at 92.0 (sub 0 locked), sub 1 unlocks 92.5 -> V-rebounds 106!
        o[1], h[1], l[1], c[1] = 92.0, 106.0, 92.0, 106.0
        o[2], h[2], l[2], c[2] = 106.0, 107.0, 105.0, 106.0
        sub_ts = np.concatenate([[ts[0]], ts[1] + np.arange(6, dtype=np.int64) * 300])
        sub_o = np.array([100.0, 92.0, 92.5, 98.0, 102.0, 105.5, 106.0])
        sub_h = np.array([100.5, 92.0, 98.0, 102.0, 105.5, 106.0, 106.0])
        sub_l = np.array([99.5, 92.0, 92.5, 98.0, 102.0, 105.0, 105.5])
        sub_c = np.array([100.0, 92.0, 98.0, 102.0, 105.5, 106.0, 106.0])
        ser5 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", sub_ts, sub_o, sub_h, sub_l, sub_c, spec, is_24x7=True)
        self.assertEqual(int(ser5.limit_lock_dir[1]), -1)  # sub-bar 0 of bar 1 is limit-down locked!
        self.assertEqual(int(ser5.limit_lock_dir[2]), 0)   # sub-bar 1 of bar 1 is UNLOCKED!

        ser30 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec, is_24x7=True)
        out = compute_barrier_outcomes(
            ser30, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, sub_series=ser5
        )
        # MUST exit INSIDE bar 1 at sub-bar 1 open minus 2 ticks = 92.5 - 2 = 90.5 (negative ~ -1.996σ, NEVER +0.7844σ!)
        self.assertEqual(int(out.event_code[0]), -1)
        self.assertTrue(bool(out.limit_deferred_exit[0]))
        self.assertEqual(int(out.hold_bars[0]), 1)
        self.assertAlmostEqual(float(out.gross_ret_sigma[0]), float(np.log(90.5 / 100.0) / 0.05), places=6)
        self.assertLess(float(out.gross_ret_sigma[0]), -1.5)

        # [CE-5] Case B (dual-touch hit_tp & hit_sl): Bar 1 opens normally at 100.0, drops to sub-bar 1 locked 92.0,
        # sub-bar 2 unlocks at 92.5 and V-rebounds to 106.0 -> MUST ALSO exit inside bar 1 at 90.5 (NEVER o[2]=104!)
        o_b = o.copy()
        o_b[1] = 100.0
        sub_o_b = np.array([100.0, 100.0, 92.0, 92.5, 99.0, 105.5, 106.0])
        sub_h_b = np.array([100.5, 100.5, 92.0, 99.0, 105.5, 106.0, 106.0])
        sub_l_b = np.array([99.5, 99.5, 92.0, 92.5, 99.0, 105.0, 105.5])
        sub_c_b = np.array([100.0, 100.0, 92.0, 99.0, 105.5, 106.0, 106.0])
        ser5_b = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", sub_ts, sub_o_b, sub_h_b, sub_l_b, sub_c_b, spec, is_24x7=True)
        ser30_b = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o_b, h, l, c, spec, is_24x7=True)
        out_b = compute_barrier_outcomes(
            ser30_b, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, sub_series=ser5_b
        )
        self.assertEqual(int(out_b.event_code[0]), -1)
        self.assertTrue(bool(out_b.subbar_resolved[0]))
        self.assertTrue(bool(out_b.limit_deferred_exit[0]))
        self.assertEqual(int(out_b.hold_bars[0]), 1)
        self.assertAlmostEqual(float(out_b.gross_ret_sigma[0]), float(np.log(90.5 / 100.0) / 0.05), places=6)

        # Timeout exit (code == 0) at adverse limit-down bar MUST also defer to unlock bar (not ideal locked close)!
        ts_to = t0 + np.arange(12, dtype=np.int64) * 300
        o_to = np.full(12, 100.0)
        h_to = np.full(12, 101.0)
        l_to = np.full(12, 99.0)
        c_to = np.full(12, 100.0)
        # Entry bar 0 at 100 with sigma=0.06 -> SL ~ 94.18. Bar 3 gaps -4.5% to 95.5 (above SL!) and locks limit-down!
        o_to[3], h_to[3], l_to[3], c_to[3] = 95.5, 95.5, 95.5, 95.5
        # Bar 4 unlocks lower at open 91.0!
        o_to[4], h_to[4], l_to[4], c_to[4] = 91.0, 92.0, 90.0, 91.5
        ser_to = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", ts_to, o_to, h_to, l_to, c_to, spec, is_24x7=True)
        self.assertEqual(int(ser_to.limit_lock_dir[3]), -1)
        out_to = compute_barrier_outcomes(
            ser_to, np.full(12, 0.06), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(3, 6)
        )
        self.assertEqual(int(out_to.event_code_by_h[3][0]), 0)
        self.assertTrue(bool(out_to.limit_deferred_by_h[3][0]))
        self.assertEqual(int(out_to.hold_bars_by_h[3][0]), 4)
        self.assertAlmostEqual(float(out_to.gross_ret_by_h[3][0]), float(np.log(89.0 / 100.0) / 0.06), places=6)

        # Uniqueness span starts at i+1
        uw = compute_uniqueness_weights(np.array([True, True, False]), np.array([1, 1, 1], dtype=np.int16))
        self.assertAlmostEqual(float(uw[0]), 1.0, places=9)
        self.assertAlmostEqual(float(uw[1]), 1.0, places=9)

    def test_11_ce7_multi_horizon_isolated_cooldown_and_limit_deferral_bookkeeping(self) -> None:
        """[CE-7]: h=3 cooldown uses hold_bars_by_h[3] (strictly independent of bars 4..12); deferred lock records exact exit."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        n = 20
        ts = t0 + np.arange(n, dtype=np.int64) * 300
        o = np.full(n, 100.0)
        h = np.full(n, 100.5)
        l = np.full(n, 99.5)
        c = np.full(n, 100.0)
        # Bar 5 hits H=12 TP at 110, while bars 1..3 are quiet (no hit within h=3)
        h[5], c[5] = 110.0, 109.0
        ser = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", ts, o, h, l, c, spec, is_24x7=True)
        out = compute_barrier_outcomes(
            ser, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12, horizons=(3, 5, 8, 12)
        )
        # Under h=3, trade at i=0 timed out at bar 3 -> hold_bars_by_h[3][0] MUST be 3 (NOT 5 from H=12!)
        self.assertEqual(int(out.hold_bars_by_h[3][0]), 3)
        self.assertEqual(int(out.hold_bars[0]), 5)
        sig_all = np.ones(n, dtype=np.int8)
        ft_h3 = select_first_trigger_mask(sig_all, out.hold_bars_by_h[3])
        self.assertTrue(bool(ft_h3[0]))
        self.assertFalse(bool(ft_h3[3]))
        self.assertTrue(bool(ft_h3[4]))  # Unlocks right after bar 3!

        # Part B: Bar 1..5 continuous limit-down locked at 92.0, bar 6 unlocks at 80.0
        o2, h2, l2, c2 = np.full(n, 100.0), np.full(n, 100.5), np.full(n, 99.5), np.full(n, 100.0)
        for k in range(1, 6):
            o2[k] = h2[k] = l2[k] = c2[k] = 92.0
        o2[6], h2[6], l2[6], c2[6] = 80.0, 82.0, 79.0, 81.0
        ser2 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", ts, o2, h2, l2, c2, spec, is_24x7=True)
        out2 = compute_barrier_outcomes(
            ser2, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12, horizons=(3, 5, 8, 12)
        )
        self.assertTrue(bool(out2.limit_deferred_by_h[3][0]))
        self.assertEqual(int(out2.hold_bars_by_h[3][0]), 6)
        self.assertEqual(int(out2.outcome_end_ts_by_h[3][0]), int(ser2.close_ts[6]))
        self.assertGreaterEqual(int(out2.outcome_end_ts[0]), int(ser2.close_ts[6]))

    def test_12_ce4_exit_ratchet_clamp_and_forward_xray_exact_ts_anchor_no_hijack(self) -> None:
        """[CE-4 / Audit #10]: Exit clamp below cj; forward_xray ts_anchor='close' matches bar 80 (NEVER hijacked to 81!)."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        ts = t0 + np.arange(4, dtype=np.int64) * 1800
        ser_ex = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p",
            "30m",
            ts,
            np.array([100.0, 100.0, 112.0, 114.5]),
            np.array([101.0, 120.0, 115.0, 116.0]),
            np.array([99.0, 100.0, 111.0, 114.0]),
            np.array([100.0, 105.0, 114.0, 115.0]),
            spec,
            is_24x7=True,
        )
        rec = _simulate_single_trade_exit(
            ser_ex, FrozenEntry(0, 1, 100.0, 95.0, 2.0), mode="wide_trail", max_hold_bars=3, trail_k_sigma=2.5
        )
        self.assertEqual(rec.exit_reason, "max_hold")
        self.assertEqual(rec.exit_idx, 3)

        # [CE-4] Exact counterexample: contiguous bars where close_ts[80] == open_ts[81].
        # Bar 81 crashes -5% (instant stopout, realized_r=-1.0); bars 82..86 rally cleanly +2.5% with ZERO drawdown!
        # Previously open-first hijack returned idx=81, skipped bar 81, and falsely classified as Q1_good_entry_bad_exit!
        ser = _make_synthetic_series(n=120, tf="30m", seed=55, vol=0.005, is_24x7=True)
        self.assertEqual(int(ser.close_ts[80]), int(ser.open_ts[81]))
        o2, h2, l2, c2 = ser.open.copy(), ser.high.copy(), ser.low.copy(), ser.close.copy()
        ep = float(c2[80])
        o2[81], h2[81], l2[81], c2[81] = ep, ep * 1.001, ep * 0.95, ep * 0.99
        for k in range(82, 87):
            o2[k] = ep * 1.005
            l2[k] = ep * 1.004
            h2[k] = ep * 1.025
            c2[k] = ep * 1.022
        ser2 = build_ohlc_series_from_arrays(
            ser.symbol, ser.timeframe, ser.open_ts, o2, h2, l2, c2, ser.cost_spec, is_24x7=True
        )

        tr_close_anchor = ForwardTradeInput(
            "t1", "s1", "DCE.p", "30m", 1, int(ser2.close_ts[80]),
            ep, ep * 0.98, -1.0, True, "closed", ts_anchor="close",
        )
        rep_blocked = analyze_forward_trades_on_series(
            [tr_close_anchor], lambda c, tf: ser2, min_freeze_ts=int(ser2.close_ts[80]) + 10
        )
        self.assertEqual(rep_blocked["analyzed_count"], 0)
        self.assertEqual(rep_blocked["lock_stats"]["blocked_pre_2025_or_pre_freeze"], 1)

        rep_ok = analyze_forward_trades_on_series(
            [tr_close_anchor], lambda c, tf: ser2, min_freeze_ts=DESIGN_2025_START_TS, include_trade_details=True
        )
        self.assertEqual(rep_ok["analyzed_count"], 1)
        detail = rep_ok["trade_details"][0]
        # MUST match bar 80 (NOT 81!), MUST observe bar 81's -5% crash in pre_mae_5_sig60, and MUST NOT be Q1!
        self.assertEqual(detail["matched_bar_idx"], 80)
        self.assertGreater(detail["pre_mae_5_sig60"], 3.0)
        self.assertEqual(rep_ok["quadrant_counts"]["Q1_good_entry_bad_exit"], 0)

        # Open-anchor matching ALSO matches exact bar 80
        tr_open_anchor = ForwardTradeInput(
            "t2", "s1", "DCE.p", "30m", 1, int(ser2.open_ts[80]),
            ep, ep * 0.98, -1.0, True, "closed", ts_anchor="open",
        )
        rep_open = analyze_forward_trades_on_series(
            [tr_open_anchor], lambda c, tf: ser2, min_freeze_ts=DESIGN_2025_START_TS, include_trade_details=True
        )
        self.assertEqual(rep_open["trade_details"][0]["matched_bar_idx"], 80)

    def test_13_full_step_a_to_step_b_2026_roundtrip_2027_guard_and_cli_switches(self) -> None:
        """[CE-8]: End-to-end Step A (1.5:0.75, ALL A..E) -> SHA256 freeze (w/ data_cutoff) -> Step B (<2027 lock) + CLI checks."""
        s25 = {
            "DCE.p": _make_synthetic_series(n=950, tf="30m", code="DCE.p", sector="Oils_Agri", seed=101),
            "INE.sc": _make_synthetic_series(n=950, tf="30m", code="INE.sc", sector="Energy_Chem", seed=102),
            "CFFEX.IM": _make_synthetic_series(n=950, tf="30m", code="CFFEX.IM", sector="Equity_Index", seed=103),
        }
        s26_mixed = {
            "DCE.p": _make_synthetic_series(n=920, tf="30m", code="DCE.p", sector="Oils_Agri", seed=201, start_ts=DESIGN_2026_START_TS + 3600),
            "INE.sc": _make_synthetic_series(n=920, tf="30m", code="INE.sc", sector="Energy_Chem", seed=202, start_ts=DESIGN_2026_START_TS + 3600),
            "CFFEX.IM": _make_synthetic_series(n=920, tf="30m", code="CFFEX.IM", sector="Equity_Index", seed=203, start_ts=DESIGN_2026_START_TS + 3600),
        }
        s27_only = {
            "DCE.p": _make_synthetic_series(n=750, tf="30m", code="DCE.p", sector="Oils_Agri", seed=301, start_ts=DESIGN_2027_START_TS + 3600),
            "INE.sc": _make_synthetic_series(n=750, tf="30m", code="INE.sc", sector="Energy_Chem", seed=302, start_ts=DESIGN_2027_START_TS + 3600),
            "CFFEX.IM": _make_synthetic_series(n=750, tf="30m", code="CFFEX.IM", sector="Equity_Index", seed=303, start_ts=DESIGN_2027_START_TS + 3600),
        }

        rep_a, bundle = run_step_a_2025_on_series_dict(
            s25,
            timeframe="30m",
            barrier=BARRIER_CLEAN_15_075,
            eval_horizon=8,
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )
        self.assertEqual(rep_a["data_cutoff"], "2025-12-31 23:59:59")
        self.assertIn("8", rep_a["track_a"]["by_horizon"])

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            mpath = save_frozen_step_a_bundle(bundle, td_p, prefix="test30m")
            loaded_bundle, msha = load_verified_frozen_bundle(mpath)
            self.assertEqual(len(msha), 64)
            self.assertEqual(loaded_bundle.data_cutoff, "2025-12-31 23:59:59")

            exam = run_step_b_2026_on_series_dict(
                loaded_bundle, s26_mixed, n_perms=30, is_24x7=True, data_cutoff="2026-12-03 15:00:00"
            )
            self.assertEqual(exam["data_cutoff"], "2026-12-03 15:00:00")
            self.assertIn("bh_q_value", exam["track_a"]["by_horizon"]["8"]["permutation"])

            # Pure 2027 bars MUST be rejected by Step B upper bound < DESIGN_2027_START_TS!
            with self.assertRaises(DataBoundaryViolation):
                run_step_b_2026_on_series_dict(loaded_bundle, s27_only, n_perms=10, is_24x7=True)

            # Tampering binary bundle MUST raise DataBoundaryViolation
            bpath = td_p / "test30m_bundle.joblib"
            bpath.write_bytes(bpath.read_bytes() + b"tamper")
            with self.assertRaises(DataBoundaryViolation):
                load_verified_frozen_bundle(mpath)

            # [CE-8] CLI missing --data-cutoff MUST raise ValueError (Iron Rule 7)
            with self.assertRaises(ValueError):
                pipeline_main(["--mode", "step_a_2025", "--out-dir", str(td_p / "out")])

            # [CE-8] CLI --mode forward_xray runs end-to-end on synthetic incubator JSON (NO NotImplementedError!)
            inc_dir = td_p / "inc"
            inc_dir.mkdir()
            syn_ser = _make_synthetic_series(n=120, tf="30m", code="DCE.p", seed=99, start_ts=DESIGN_2026_START_TS + 3600)
            inc_payload = {
                "strategy_id": "syn_strat",
                "start_date": "2026-01-01",
                "signals": [
                    {
                        "id": "old_backfill",
                        "signal_kind": "entry",
                        "symbol": "KQ.i@DCE.p",
                        "micro_tf": "30m",
                        "direction": "long",
                        "signal_time": int(syn_ser.open_ts[60]),
                        "is_forward": False,
                        "entry": {"price": float(syn_ser.close[60]), "stop0": float(syn_ser.close[60] * 0.99)},
                        "result": {"status": "closed", "R": 1.0},
                    },
                    {
                        "id": "real_fwd",
                        "signal_kind": "entry",
                        "symbol": "KQ.i@DCE.p",
                        "micro_tf": "30m",
                        "direction": "long",
                        "signal_time": int(syn_ser.open_ts[80]),
                        "is_forward": True,
                        "entry": {"price": float(syn_ser.close[80]), "stop0": float(syn_ser.close[80] * 0.99)},
                        "result": {"status": "closed", "R": -1.0},
                    },
                ],
            }
            (inc_dir / "syn_strat.json").write_text(json.dumps(inc_payload), encoding="utf-8")
            with mock.patch("quant_lib.self_learner.pipeline.load_forward_diagnostic_series", return_value=syn_ser):
                rc = pipeline_main([
                    "--mode", "forward_xray",
                    "--incubator-dir", str(inc_dir),
                    "--min-freeze-date", "2026-01-01",
                    "--data-cutoff", "2026-12-03 15:00:00",
                    "--out-dir", str(td_p / "xray_out"),
                ])
            self.assertEqual(rc, 0)
            xray_out = json.loads((td_p / "xray_out" / "forward_xray_report.json").read_text(encoding="utf-8"))
            self.assertEqual(xray_out["xray"]["analyzed_count"], 1)
            self.assertEqual(xray_out["per_file_lock_stats"]["syn_strat.json"]["blocked_non_forward"], 1)

        with self.assertRaises(DataBoundaryViolation):
            load_guarded_series("DCE.p", "30m", allow_2026=True, frozen_manifest_sha=None)

    def test_14_v55_readonly_warmup_prefix_physical_isolation(self) -> None:
        """[v5.5 Warmup]: 700 pre-2025 warmup bars warm MA600/E1(480) on 2025 bar 0 with ZERO label/fold/uniqueness leak."""
        n_warm = 700
        n_eval = 350
        n_tot = n_warm + n_eval
        start_ts = DESIGN_2025_START_TS - n_warm * 3600
        ew = np.zeros(n_tot, dtype=bool)
        ew[n_warm:] = True

        s_p = _make_synthetic_series(n=n_tot, tf="60m", code="DCE.p", sector="Oils_Agri", seed=501, start_ts=start_ts, eval_window_mask=ew)
        s_sc = _make_synthetic_series(n=n_tot, tf="60m", code="INE.sc", sector="Energy_Chem", seed=502, start_ts=start_ts, eval_window_mask=ew)

        ff = compute_feature_frame(s_p, include_families=ALL_FAMILIES)
        # Warmup bars strictly blocked from valid_mask, while 2025 bar 0 (idx=700) is IMMEDIATELY valid even with MA600 + E1(480)!
        self.assertFalse(bool(np.any(ff.valid_mask[:n_warm])))
        self.assertTrue(bool(ff.valid_mask[n_warm]))

        lo = compute_barrier_outcomes(s_p, ff.robust_vol_log, direction=1, barrier=BARRIER_SYM_1_1)
        # Warmup bars NEVER generate labels, returns, or uniqueness concurrency!
        self.assertFalse(bool(np.any(lo.fillable[:n_warm])))
        self.assertTrue(bool(np.all(np.isnan(lo.net_ret_1t_sigma[:n_warm]))))
        self.assertTrue(bool(np.all(lo.uniqueness_weight[:n_warm] == 0.0)))
        self.assertTrue(bool(lo.fillable[n_warm]))
        uw_eval_only = compute_uniqueness_weights(lo.fillable[n_warm:], lo.hold_bars[n_warm:])
        self.assertAlmostEqual(float(lo.uniqueness_weight[n_warm]), float(uw_eval_only[0]), places=12)

        # Walk-forward folds & reported actual_min_open_ts MUST stay strictly >= 2025-01-01!
        rep, _ = run_step_a_2025_on_series_dict(
            {"DCE.p": s_p, "INE.sc": s_sc},
            timeframe="60m",
            barrier=BARRIER_SYM_1_1,
            include_families=ALL_FAMILIES,
            n_folds=2,
            data_cutoff="2025-12-31 23:59:59",
        )
        self.assertGreaterEqual(rep["actual_min_open_ts"], DESIGN_2025_START_TS)
        self.assertEqual(rep["warmup_bars_per_symbol"]["DCE.p"], n_warm)
        self.assertEqual(rep["eval_bars_per_symbol"]["DCE.p"], n_eval)

        # Hard cap: warmup_bars > 700 or < 0 MUST raise DataBoundaryViolation
        with self.assertRaises(DataBoundaryViolation):
            load_guarded_series("DCE.p", "60m", allow_2026=False, warmup_bars=701)
        with self.assertRaises(DataBoundaryViolation):
            load_guarded_series("DCE.p", "60m", allow_2026=False, warmup_bars=-1)

    def test_15_v55_family_e_extremes_tpo_underflow_equal_highs_and_ablation(self) -> None:
        """[v5.5 Family E]: Exact 20 cols; log-domain TPO resists +40σ underflow; equal-high E6 mirror invariant & megaphone check."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)

        # 1) Exact 20-column Family E inventory & parities
        ser_inv = _make_synthetic_series(n=750, tf="30m", seed=601)
        ff_e = compute_feature_frame(ser_inv, include_families=MACRO_E_FAMILIES)
        self.assertEqual(len(ff_e.names), 20)
        fam_counts = {f: sum(1 for _, v in ff_e.families.items() if v == f) for f in MACRO_E_FAMILIES}
        self.assertEqual(fam_counts, {"E1": 6, "E2": 4, "E3": 2, "E4": 1, "E5": 4, "E6": 3})

        # 2) Extreme +40σ breakout after 239-bar tight range at 100.0 (tests log-domain Soft-Mode TPO against underflow!)
        n_u = 320
        ts_u = _wts(2025, 3, 1, 9, 0) + np.arange(n_u, dtype=np.int64) * 1800
        rng = np.random.default_rng(602)
        c_u = 100.0 + rng.normal(0.0, 0.15, size=n_u)
        o_u = c_u + rng.normal(0.0, 0.05, size=n_u)
        h_u = np.maximum(o_u, c_u) + 0.10
        l_u = np.minimum(o_u, c_u) - 0.10
        o_u[300], h_u[300], l_u[300], c_u[300] = 100.0, 140.0, 100.0, 140.0
        o_u[301:], h_u[301:], l_u[301:], c_u[301:] = 140.0, 140.2, 139.8, 140.0
        ser_u = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts_u, o_u, h_u, l_u, c_u, spec, is_24x7=True)
        ff_u = compute_feature_frame(ser_u, include_families=("E5",))
        idx_dist = ff_u.names.index("tpo_poc_dist_240")
        idx_vac = ff_u.names.index("tpo_vacuum_density_240")
        self.assertTrue(np.isfinite(ff_u.values[301, idx_dist]))
        self.assertGreater(float(ff_u.values[301, idx_dist]), 12.0)
        self.assertLess(float(ff_u.values[301, idx_vac]), 0.05)

        # 3) Equal-high double-tops reflection invariance & swing-step vs megaphone discrimination (E6)
        n_s = 220
        ts_s = _wts(2025, 4, 1, 9, 0) + np.arange(n_s, dtype=np.int64) * 1800
        base_step = 100.0 * np.exp(0.002 * np.arange(n_s))
        o_s = base_step.copy()
        c_s = base_step * 1.0015
        h_s = base_step * 1.003
        l_s = base_step * 0.9985
        h_s[120:144] = float(np.max(h_s[120:144]))
        ser_step = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts_s, o_s, h_s, l_s, c_s, spec, is_24x7=True)
        o_sr, h_sr, l_sr, c_sr = reflect_ohlc_prices(ser_step.open, ser_step.high, ser_step.low, ser_step.close)
        ser_step_r = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts_s, o_sr, h_sr, l_sr, c_sr, spec, is_24x7=True)
        ff_e6 = compute_feature_frame(ser_step, include_families=("E6",))
        ff_e6_r = compute_feature_frame(ser_step_r, include_families=("E6",))
        vm_e6 = ff_e6.valid_mask & ff_e6_r.valid_mask
        self.assertTrue(np.any(vm_e6))
        self.assertLess(float(np.max(np.abs(ff_e6_r.values[vm_e6] - ff_e6.reflect_features()[vm_e6]))), 1e-12)
        idx_st = ff_e6.names.index("htf_swing_step_12x12")
        idx_mg = ff_e6.names.index("htf_megaphone_chop_12x12")
        self.assertGreater(float(ff_e6.values[-1, idx_st]), 0.80)
        self.assertAlmostEqual(float(ff_e6.values[-1, idx_mg]), 0.0, places=6)

        # Expanding megaphone chop (alternating higher-high + lower-low blocks)
        o_m = np.full(n_s, 100.0)
        c_m = np.full(n_s, 100.0)
        h_m = np.full(n_s, 101.0)
        l_m = np.full(n_s, 99.0)
        for blk in range(n_s // 12):
            amp = 1.0 + 0.8 * blk
            sl = slice(blk * 12, (blk + 1) * 12)
            h_m[sl] = 100.0 + amp
            l_m[sl] = 100.0 - amp
        ser_mega = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts_s, o_m, h_m, l_m, c_m, spec, is_24x7=True)
        ff_mg = compute_feature_frame(ser_mega, include_families=("E6",))
        self.assertAlmostEqual(float(ff_mg.values[-1, idx_st]), 0.0, places=6)
        self.assertGreater(float(ff_mg.values[-1, idx_mg]), 0.80)

        # 4) Verify Family E ablation subsets switch cleanly
        ff_base = compute_feature_frame(ser_inv, include_families=BASE_ABCD_FAMILIES)
        ff_all = compute_feature_frame(ser_inv, include_families=ALL_FAMILIES)
        self.assertEqual(len(ff_all.names) - len(ff_base.names), 20)


if __name__ == "__main__":
    unittest.main()
