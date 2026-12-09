"""Comprehensive 33-Test Adversarial Synthetic Verification Suite (v5.8.3 — Final Audit Closure & 3-Denom Scorecard).

STRICTLY ZERO REAL MARKET DATA ACCESS:
Covers ALL 10 original audit issues + ALL 8 re-audit counterexamples ([CE-1]..[CE-8]) + v5.5..v5.8.3 upgrades:
 1. Zero look-ahead prefix truncation invariance (< 1e-12) across FULL MA(3..600) + ALL Families A..E.
 2. Exact end-to-end log-reflection symmetry across Features (A..E, incl. ma_ribbon_order & Soft-Mode TPO
    & HTF swing stepping) + Preprocessor + Log Barriers + Track A/B + Timeout + 3-Class (< 1e-10).
 3. Audit #1: Pure zero-drift competing-risks hazard calibration (NO 5.26x future-step distortion).
 4. [CE-1]: Asymmetric 1.5:0.75 zero-drift random walk (step_std=0.30σ, high survival) verifies
    horizon-aligned `fit_intercept=True` timeout residual & unbiased `predict_net_edge` at h=8, 12 & 3-class.
 5. Audit #3/#4 + v5.6: Symmetric double-gate blocks lesser-of-two-evils; VolatilityOnlyBaseline uses EVEN
    features only and degrades cleanly to constant probability (NEVER falls back to odd col 0).
 6. Audit #6 + v5.6 Clock-Free Permutation: Pre-sliced negative-mean permutation has zero 0.0-fill bias AND
    clock-free fractional rolling handles mixed day-only, night-session, and 24h global assets cleanly.
 7. Audit #6: Per-symbol causal volatility stratification immune to cross-symbol beta scale differences.
 8. [CE-2 / CE-3]: Quiet flat bar NOT locked; lunch & Fri-night->Mon-morning continuations NEVER reset
    `session_ref`; signed polarity `+1/-1`; `next_open` blocks ALL consecutive same-direction locks.
 9. [CE-6 / Audit #8 / v5.6]: Commodity `09:45` 15m -> 6.0 bars, CFFEX.IM -> 7.0; unregistered symbols degrade
    cleanly to `(inf, 0)` (no KeyError); `60m` `11:00` clamps to `11:30`, `INE.sc` `02:00` clamps to `02:30`.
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
16. [v5.6 MA Ribbon Order & Standalone MA60]: 6-line `ma_ribbon_order` (+1 uptrend, -1 downtrend, ~0 tangle,
    < 1e-12 equal-MA reflection symmetry) + `FeatureFrame.ma60_slope_8` populated when Family A excluded.
17. [v5.6 Mid-Bar Limit-Lock Penetration & Directional Exit]: Parent bar `H > L` with mid-bar 5m adverse
    limit lock defers BOTH single-sided `hit_sl` AND timeout close; `has_price_limits=False` disables locks;
    `exit_learner` defers strictly on adverse `lock_dir == -d`.
18. [v5.6 Cross-Market, Dual-Backend, Zero-Shot OOB & 95k Quantile Symmetry]: `allow_pre2025_train` guard,
    2022-2025 `run_step_a_both_backends_on_series_dict`, `run_zero_shot_oob_on_series_dict` on unregistered
    domestic + external CSV + MT4 SQLite (`canonical_bars`), and 95k-pair `QuantileHonestyLayer` symmetry.
19. [v5.6.1 Data Expansion & MT4 Vault Guards]: Exact sector resolution (`DCE.pp`/`DCE.pg` never collide with
    `DCE.p`), default 15-symbol Step A isolation from expanded `cost_table.json` + `--train-symbols`, low-warmup
    warning + per-symbol eval spans, external multi-TF CSV filtering + FX adaptive tick, and MT4 D-69 date hard-lock.
20. [v5.6.1 Closed-Loop Row Cap & Exit Limit Deferral]: `DiscreteCompetingRisksModel` closed-loop shrink strictly
    caps `hgb` expanded rows <= 180k on adversarial step skew; `exit_learner` defers `horizon_close`, `d75_pre_break_flat`,
    and `max_hold` strictly on adverse `lock_dir == -d` while allowing immediate fills on favorable locks.
21. [v5.7 Codex Adversarial Regression Suite]: Direct-call Step A year lock & OOB overlap ban; MT4/CSV `--data-cutoff`
    clamp; `next_open` causal ex-ante cost & single-side fill decoupling + conservative overnight fee; sparse-signal
    permutation `p=1.0`, constant-score quintile `valid=False`, 5-market within-symbol Simpson immunity; empirical
    gap-slippage payoff calibration; long-holiday `outcome_end_ts` cross-fold MFE immunity & `data_end_censored`.
22. [v5.7.1 MT4 Protocol & Five Iron Red Lines]: Exact MT4 dual-tier cost alignment (`XAU 0.20/0.35`, `OIL 0.030/0.050`,
    `USDCNH 0.00030/0.00050`), `240m` full MA600/Family E support, `C4+C5` 2026 hard-lock, `C2/C3` manifest lock,
    `H1` SQL floor & `H2 <= 600` warmup cap, `USDCNH` train ban, domestic/MT4 anti-mixing, and MT4->Domestic OOB roundtrip.
23. [v5.8 Three-State Eligibility & Streaming Bar-by-Bar Parity]: Decouples `can_score_now`, `order_filled`, and
    `outcome_matured`; verifies live tail bar `n-1` gets finite decision cost and score; proves `predict_frozen_bundle_live`
    on streaming prefixes `series[:t+1]` matches full batch scoring to `< 1e-13` across matured AND live tail bars.
24. [v5.8 Paired-Mirror Brier Calibration & USDCNH Silence Probe]: Proves exact `< 1e-12` mirror symmetry of `BS_move`
    & `BS_dir|move` even on asymmetric `1.5:0.75` barriers, zero climatology bias, exact `per_opp == per_fill * cov`
    identity, Step A/B/OOB wiring, and all 5 read-only USDCNH silence & equal-frequency Top-K MA60 diagnostics.
25. [v5.8.1 Pullback FSM F1 & Controlled Nested Ablation]: Proves 1 deep sustained 3-bar pullback keeps `ordinal=1`
    while 3 detached pullbacks increment `ordinal=1->2->3`, structural invalidation resets state, `< 1e-12` log-mirror
    symmetry & prefix causality (including exact flat/doji ties), and `M0/M1/M2` nested ablation on identical causal opps.
26. [v5.8.1 Pre-Fit LOSO-WF, Calendar-Block Bootstrap & WRC Trial Ledger]: Proves pre-fit sector exclusion via sibling
    tamper invariance (`CFFEX.IF` tamper has 0 effect on `CFFEX.IM` LOSO scores while changing `DCE.p`), calendar-block
    bootstrap CIs, 40-trial pure-noise WRC snooping rejection vs genuine-edge detection, and append-only JSONL CLI ledger.
27. [v5.8.2 Audit Closure]: Proves F1 one-shot reclaim latch blocks consecutive follow-through/chase triggers (<1e-12
    mirror), cohort-isolated WRC refuses mixed domains & prevents cross-span zero-fill dilution, 240m Step B & domestic
    zero_shot_oob mount 5m sub-bars, unified conservative fees, and dual-market (MT4 C2 + Domestic Split v2 2025) OOT exams.
28. [v5.8.3 Patch 1A]: Missing 5m SL sub-bar on 30m dual-touch bar NEVER flips true stop-loss to clean TP (`ambiguous_touch=True, code=-1`).
29. [v5.8.3 Patch 1B]: `D-75` major-break flat control uses `actual_exit_ts` so trades exited before 11:30 keep original TP while `outcome_end_ts` still purges folds.
30. [v5.8.3 Patch 2A/2B]: Asymmetric `1.5:0.75` `VolatilityOnlyBaseline` aligns to one-sided Brier hit rate (`|delta_bs_move| < 0.02`); 3-class timeout envelope >= 6.0.
31. [v5.8.3 Patch 3A/3B/3C]: Direct API `close_ts <= data_cutoff` physical slicing (<1e-12 invariance to wild post-cutoff bars), alias lock (`KQ.i@DCE.p`), initial-only external tick, & `forward_xray` `fill_ts`/`open_at_cutoff`.
32. [v5.8.3 Patch 4A/2C]: Within-`(symbol, tertile)` vol matching prevents cross-symbol fake excess; `< 3` symbols gives `ex_top2_mean=None`; 2-col `E3,E4` Spearman clustering never crashes.
33. [v5.8.3 Patch 1C/4B/4C]: EOF limit-lock unsettled isolation (`unsettled_at_cutoff`, `unsettled_limit_lock_eof`) + 3-denominator `candidate_scorecard` & `signal_close`/`next_open` dual execution sensitivity.
34. [v5.8.4 Patch 1]: `next_open` keeps all 25 one-word limit-down crash bars in Long training weights (`g_long < 0.0`).
35. [v5.8.4 Patch 2]: Per-horizon `outcome_matured_by_h` prevents `h=12` EOF lock erasing `h=3` settled trades; MTM enters stress & daily series.
36. [v5.8.4 Patch 3 & 5]: `cluster_equal_weighted` primary scorecard (`20%` vs `71.4%` raw), `ex_top5pct`/`by_year`/`by_symbol`, & `Track B` tie fix + OOB cost + `[raw ...]` annotations.
37. [v5.8.4 Patch 4 & 7]: `240m` `15:00` clamp & NYE cross-midnight Step B non-deadlock, `+08:00` wall-clock parity, `DCE.p2505` ban, & `runner.py` forward X-Ray alignment.
38. [v5.8.4 Patch 6]: Within-symbol Brier base (no Simpson bias), `1:1` `hgb` `|p_move_l - p_move_s| < 1e-12`, zero `LineSearchWarning`, & `F1` medium-pullback waves `1..4`.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sqlite3
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import numpy as np

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DESIGN_2027_START_TS,
    MT4_2021_START_UTC,
    MT4_2023_START_UTC,
    MT4_2025_START_UTC,
    ARCHIVE_CORE_28,
    ARCHIVE_CORE_EX_GOLD_OIL_25,
    ARCHIVE_NEW_LISTINGS_HOLDOUT_6,
    ARCHIVE_STRESS_PROBES_3,
    MT4_2026_START_UTC,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    InstrumentCostSpec,
    OHLCVSeries,
    _safe_symbol_sector,
    aggregate_1m_df_to_session_bars,
    build_annual_walk_forward_folds,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    build_ohlc_series_from_arrays,
    clamp_session_close_ts,
    compute_archive_panel_weights,
    compute_bars_and_ts_to_major_break,
    detect_limit_lock_dir,
    get_or_build_cost_spec,
    infer_external_cost_defaults,
    load_cost_specs,
    load_external_ohlc_series,
    load_guarded_series,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    normalize_code,
    parse_external_file_symbol_and_tf,
)
from quant_lib.self_learner.archive_audit import (
    run_contract_execution_audit,
    run_etf_t1_long_transfer_probe,
)
from quant_lib.self_learner.exit_learner import (
    FrozenEntry,
    _simulate_single_trade_exit,
    summarize_exit_records,
)
from quant_lib.self_learner.features import (
    ALL_FAMILIES,
    ALL_FAMILIES_WITH_F,
    BASE_ABCD_FAMILIES,
    FSM_F_FAMILIES,
    MACRO_E_FAMILIES,
    TrainFoldPreprocessor,
    compute_feature_frame,
    reflect_ohlc_prices,
)
from quant_lib.self_learner.forward_xray import (
    ForwardTradeInput,
    analyze_forward_trades_on_series,
    parse_incubator_json_guarded,
)
from quant_lib.self_learner.labels import (
    BARRIER_CLEAN_15_075,
    BARRIER_SYM_1_1,
    _resolve_dual_touch_subbar,
    compute_barrier_outcomes,
    compute_uniqueness_weights,
    evaluate_major_break_flat_control,
    select_first_trigger_mask,
)
from quant_lib.self_learner.models import (
    DiscreteCompetingRisksModel,
    DistilledRuleTreeScorer,
    FixedHorizonThreeClassModel,
    QuantileHonestyLayer,
    VolatilityOnlyBaseline,
    apply_symmetric_double_gate,
    calibrate_double_gate_thresholds,
)
from quant_lib.self_learner.pipeline import (
    _build_decision_elig_mask,
    _compute_daily_opportunity_net_series,
    _compute_daily_opportunity_series_v586,
    _compute_symmetric_quintile_monotonicity,
    _parse_cutoff_close_ts,
    _score_symbols_with_fitted,
    append_experiment_trial_ledger,
    evaluate_trial_ledger_wrc,
    load_verified_frozen_bundle,
    main as pipeline_main,
    predict_frozen_bundle_live,
    run_loso_walk_forward_on_series_dict,
    run_pullback_fsm_nested_ablation_on_series_dict,
    run_step_a_2025_on_series_dict,
    run_step_a_both_backends_on_series_dict,
    run_step_b_2026_on_series_dict,
    run_zero_shot_oob_on_series_dict,
    save_frozen_step_a_bundle,
)
from quant_lib.self_learner.stats_gate import (
    build_candidate_scorecard,
    compute_prob_calibration_and_brier,
    evaluate_matched_volatility_stratification,
    infer_trading_day_shift_seconds,
    summarize_cross_symbol_robustness,
    synchronized_calendar_block_bootstrap,
    synchronized_circular_shift_test,
    white_reality_check_stationary_bootstrap,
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
    tf_sec = {"1m": 60, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "240m": 14400}[tf]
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


class TestSelfLearnerV56Final(unittest.TestCase):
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

        # v5.6: All-odd feature subset MUST NOT fall back to col 0; must return constant base rate cleanly!
        X_odd = X[:, 2:4]
        vb_odd = VolatilityOnlyBaseline().fit(X_odd, names[2:4], np.array([-1, -1], dtype=np.int8), moved)
        self.assertIsNone(vb_odd.clf_)
        self.assertEqual(vb_odd.vol_col_indices_, [])
        probs_odd = vb_odd.predict_move_prob(X_odd)
        self.assertTrue(np.allclose(probs_odd, vb_odd.const_prob_, atol=1e-12))

    def test_06_clock_free_fractional_permutation_cross_market(self) -> None:
        """Audit #6 + v5.6: Zero 0.0-fill bias AND pure bar-sequence fractional rolling across global clocks."""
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

        # Mixed day-only (8 bars/day), night-session with Friday evening (19 bars/day), and 24h XAUUSD (48 bars/day)
        # with random dead-water masks: clock-free rolling has ZERO truncation and exact independence from timestamps!
        rng = np.random.default_rng(606)
        ts_day, ts_night, ts_gold = [], [], []
        for d in range(1, 21):
            base_day = _wts(2025, 3, d, 9, 0)
            for b in range(8):
                ts_day.append(base_day + b * 1800)
            for b in range(15):
                ts_night.append(base_day + b * 1800)
            # Friday-style late night bars (21:00..22:30) that previously created pseudo-Saturday bugs in day_grid
            for b in range(4):
                ts_night.append(_wts(2025, 3, d, 21, 0) + b * 1800)
            for b in range(48):
                ts_gold.append(_wts(2025, 3, d, 0, 0) + b * 1800)

        ts_map = {
            "DCE.lh": np.array(ts_day, dtype=np.int64),
            "INE.sc": np.array(ts_night, dtype=np.int64),
            "XAUUSD": np.array(ts_gold, dtype=np.int64),
        }
        sig_map = {k: rng.choice([-1, 0, 0, 1], size=v.size).astype(np.int8) for k, v in ts_map.items()}
        rl_map = {k: np.full(v.size, -0.15, dtype=np.float64) for k, v in ts_map.items()}
        rs_map = {k: np.full(v.size, -0.15, dtype=np.float64) for k, v in ts_map.items()}
        vm_map = {k: (rng.random(v.size) > 0.25) for k, v in ts_map.items()}

        res_with_ts = synchronized_circular_shift_test(
            sig_map, rl_map, rs_map, vm_map, symbol_timestamps=ts_map, seam_mask_bars=4, n_perms=80, seed=19
        )
        res_no_ts = synchronized_circular_shift_test(
            sig_map, rl_map, rs_map, vm_map, symbol_timestamps=None, seam_mask_bars=4, n_perms=80, seed=19
        )
        self.assertEqual(res_with_ts.n_perms_valid, 80)
        self.assertAlmostEqual(res_with_ts.null_mean, -0.15, places=6)
        self.assertAlmostEqual(res_with_ts.observed_stat, -0.15, places=6)
        # Strictly clock-free: passing symbol_timestamps produces bitwise-identical null!
        self.assertAlmostEqual(res_with_ts.null_mean, res_no_ts.null_mean, places=12)
        self.assertAlmostEqual(res_with_ts.p_value, res_no_ts.p_value, places=12)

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

        # v5.6 cross-market decoupling: unregistered symbols degrade cleanly to (inf, 0) instead of KeyError
        b_unk, ts_unk = compute_bars_and_ts_to_major_break(
            np.array([_wts(2025, 3, 10, 9, 45)], dtype=np.int64), 900, "UNKNOWN.xyz", is_24x7=False
        )
        self.assertTrue(bool(np.isinf(b_unk[0])))
        self.assertEqual(int(ts_unk[0]), 0)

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

    def test_16_ma_ribbon_order_symmetry_and_standalone_ma60_slope(self) -> None:
        """[v5.6]: 6-line `ma_ribbon_order` (+1 uptrend, -1 downtrend, ~0 tangle, <1e-12 tie symmetry) + standalone ma60_slope_8."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        n = 260
        ts = _wts(2025, 3, 1, 9, 0) + np.arange(n, dtype=np.int64) * 1800

        # 1) Clean exponential uptrend -> ma_ribbon_order == +1.0
        c_up = 100.0 * np.exp(0.005 * np.arange(n))
        ser_up = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts, c_up * 0.999, c_up * 1.002, c_up * 0.998, c_up, spec, is_24x7=True
        )
        ff_up = compute_feature_frame(ser_up, include_families=("A",))
        idx_rib = ff_up.names.index("ma_ribbon_order")
        self.assertEqual(int(ff_up.parity[idx_rib]), -1)
        self.assertAlmostEqual(float(ff_up.values[-1, idx_rib]), 1.0, places=9)

        # 2) Clean exponential downtrend -> ma_ribbon_order == -1.0
        c_dn = 100.0 * np.exp(-0.005 * np.arange(n))
        ser_dn = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts, c_dn * 1.001, c_dn * 1.002, c_dn * 0.998, c_dn, spec, is_24x7=True
        )
        ff_dn = compute_feature_frame(ser_dn, include_families=("A",))
        self.assertAlmostEqual(float(ff_dn.values[-1, idx_rib]), -1.0, places=9)

        # 3) Multi-scale chop/tangle -> signed mean near 0 and mean |ma_ribbon_order| well below fan (+/-1.0)
        t_idx = np.arange(n, dtype=np.float64)
        c_tg = 100.0 * np.exp(
            0.020 * np.sin(2.0 * np.pi * t_idx / 7.0)
            + 0.015 * np.cos(2.0 * np.pi * t_idx / 23.0)
            + 0.012 * np.sin(2.0 * np.pi * t_idx / 53.0)
        )
        ser_tg = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts, c_tg, c_tg * 1.003, c_tg * 0.997, c_tg, spec, is_24x7=True
        )
        ff_tg = compute_feature_frame(ser_tg, include_families=("A",))
        self.assertLess(abs(float(np.mean(ff_tg.values[140:, idx_rib]))), 0.15)
        self.assertLess(float(np.mean(np.abs(ff_tg.values[140:, idx_rib]))), 0.50)

        # 4) Equal-MA boundary -> exact < 1e-12 log-reflection invariance
        c_eq = np.full(n, 100.0, dtype=np.float64)
        c_eq[:80] = 100.0 * np.exp(0.002 * np.sin(np.arange(80)))
        ser_eq = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts, c_eq, c_eq * 1.002, c_eq * 0.998, c_eq, spec, is_24x7=True
        )
        o_r, h_r, l_r, c_r = reflect_ohlc_prices(ser_eq.open, ser_eq.high, ser_eq.low, ser_eq.close)
        ser_eq_r = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts, o_r, h_r, l_r, c_r, spec, is_24x7=True
        )
        ff_eq = compute_feature_frame(ser_eq, include_families=("A",))
        ff_eq_r = compute_feature_frame(ser_eq_r, include_families=("A",))
        vm_eq = np.isfinite(ff_eq.values[:, idx_rib]) & np.isfinite(ff_eq_r.values[:, idx_rib])
        self.assertTrue(np.any(vm_eq))
        self.assertAlmostEqual(float(ff_eq.values[-1, idx_rib]), 0.0, places=9)
        self.assertLess(
            float(np.max(np.abs(ff_eq_r.values[vm_eq, idx_rib] + ff_eq.values[vm_eq, idx_rib]))), 1e-12
        )

        # 5) Standalone FeatureFrame.ma60_slope_8 populated even when Family A is excluded!
        ff_e1 = compute_feature_frame(ser_up, include_families=("E1",))
        self.assertIsNotNone(ff_e1.ma60_slope_8)
        self.assertTrue(np.isfinite(ff_e1.ma60_slope_8[-1]))
        self.assertGreater(float(ff_e1.ma60_slope_8[-1]), 0.0)

    def test_17_midbar_limit_down_subbar_deferral_has_price_limits_and_exit_learner_dir(self) -> None:
        """[v5.6]: Parent bar H>L with mid-bar 5m adverse lock defers single-sided hit_sl & timeout; has_price_limits=False; directional exit_learner."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        n = 12
        ts = t0 + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0)
        h = np.full(n, 101.0)
        l = np.full(n, 99.0)
        c = np.full(n, 100.0)

        # Parent bar 1 opens normal at 100.0 (H=100.5 > L=92.0 -> parent lock_dir == 0!),
        # drops mid-bar to 92.0 limit-down on 5m sub-bars 2..5 through bar close; bar 2 unlocks at open 88.0!
        o[1], h[1], l[1], c[1] = 100.0, 100.5, 92.0, 92.0
        o[2], h[2], l[2], c[2] = 88.0, 89.0, 87.0, 88.5
        o[3:], h[3:], l[3:], c[3:] = 88.5, 89.5, 87.5, 88.5

        sub_ts = np.concatenate([[ts[0]], ts[1] + np.arange(6, dtype=np.int64) * 300, [ts[2]]])
        sub_o = np.array([100.0, 100.0, 96.0, 92.0, 92.0, 92.0, 92.0, 88.0])
        sub_h = np.array([100.5, 100.5, 97.0, 92.0, 92.0, 92.0, 92.0, 89.0])
        sub_l = np.array([99.5, 96.0, 92.5, 92.0, 92.0, 92.0, 92.0, 87.0])
        sub_c = np.array([100.0, 96.0, 92.5, 92.0, 92.0, 92.0, 92.0, 88.5])
        ser5 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "5m", sub_ts, sub_o, sub_h, sub_l, sub_c, spec, is_24x7=True)
        ser30 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec, is_24x7=True)

        self.assertEqual(int(ser30.limit_lock_dir[1]), 0)   # Parent bar has H > L so parent appears unlocked!
        self.assertEqual(int(ser5.limit_lock_dir[3]), -1)   # Sub-bar 2..5 locked limit-down!
        self.assertEqual(int(ser5.limit_lock_dir[6]), -1)

        # Case A: Single-sided `hit_sl` (sigma=0.05 -> SL ~ 95.12, TP ~ 105.13; parent hits SL only, NOT TP)
        out_sl = compute_barrier_outcomes(
            ser30, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(1, 3, 6), sub_series=ser5
        )
        # Sub-bar 1 hits SL at 92.5 (still unlocked? Wait: sub-bar 1 low is 92.5 <= 95.12 & unlocked!
        # Let's verify exact sub-bar SL lock on sub-bar 2 when SL = 93.0 (sigma=0.0725 -> SL ~ 93.006))
        # First check sigma=0.0725 where sub-bar 1 low=92.5? Better: set sigma=0.075 (SL ~ 92.77) vs sub_l[2]=93.5!
        sub_l_sl = sub_l.copy()
        sub_c_sl = sub_c.copy()
        sub_l_sl[2] = 93.5
        sub_c_sl[2] = 94.0
        ser5_sl = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "5m", sub_ts, sub_o, sub_h, sub_l_sl, sub_c_sl, spec, is_24x7=True
        )
        out_sl_locked = compute_barrier_outcomes(
            ser30, np.full(n, 0.075), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(1, 3, 6), sub_series=ser5_sl
        )
        # SL ~ 92.77 is ONLY breached on locked sub-bar 3 (92.0) and stays locked until bar 2 open 88.0 -> fill 86.0!
        self.assertEqual(int(out_sl_locked.event_code[0]), -1)
        self.assertTrue(bool(out_sl_locked.limit_deferred_exit[0]))
        self.assertEqual(int(out_sl_locked.hold_bars[0]), 2)
        self.assertAlmostEqual(float(out_sl_locked.gross_ret_sigma[0]), float(np.log(86.0 / 100.0) / 0.075), places=6)

        # Case B: Timeout close at h=1 (sigma=0.12 -> SL ~ 88.69, NOT hit on bar 1 [92.0], so ec_by_h[1] == 0!)
        # Tail sub-bar of bar 1 is limit-down locked (-1) -> timeout MUST defer to bar 2 open 88.0 - 2 = 86.0!
        out_to = compute_barrier_outcomes(
            ser30, np.full(n, 0.12), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(1, 3, 6), sub_series=ser5_sl
        )
        self.assertEqual(int(out_to.event_code_by_h[1][0]), 0)
        self.assertTrue(bool(out_to.limit_deferred_by_h[1][0]))
        self.assertEqual(int(out_to.hold_bars_by_h[1][0]), 2)
        self.assertAlmostEqual(float(out_to.gross_ret_by_h[1][0]), float(np.log(86.0 / 100.0) / 0.12), places=6)

        # Case C: `has_price_limits=False` disables limit-lock detection completely even on -8% flat bar
        ser5_nolim = build_ohlc_series_from_arrays(
            "XAUUSD", "5m", sub_ts, sub_o, sub_h, sub_l_sl, sub_c_sl, spec, is_24x7=True, has_price_limits=False
        )
        self.assertFalse(bool(np.any(ser5_nolim.is_limit_lock)))
        self.assertTrue(bool(np.all(ser5_nolim.limit_lock_dir == 0)))

        # Case D: exit_learner directional `lock_dir == -d`
        ts_e = t0 + np.arange(4, dtype=np.int64) * 1800
        # Bar 1 gaps limit-down -8% to 92.0 (flat), bar 2 unlocks at 88.0
        ser_ld = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m", ts_e,
            np.array([100.0, 92.0, 88.0, 88.5]),
            np.array([101.0, 92.0, 89.0, 89.5]),
            np.array([99.0, 92.0, 87.0, 87.5]),
            np.array([100.0, 92.0, 88.5, 88.5]),
            spec, is_24x7=True,
        )
        self.assertEqual(int(ser_ld.limit_lock_dir[1]), -1)
        # Long trade (d=+1) hitting stop on limit-DOWN (-1 == -d) -> MUST defer to bar 2!
        rec_adv = _simulate_single_trade_exit(
            ser_ld, FrozenEntry(0, 1, 100.0, 95.0, 2.0), mode="fixed_tp_sl", max_hold_bars=3
        )
        self.assertEqual(rec_adv.exit_reason, "sl_limit_deferred")
        self.assertEqual(rec_adv.exit_idx, 2)
        # Short trade (d=-1) with stop at 105 and TP at 95 on same limit-DOWN (-1 != -d=+1) -> TP gap fills cleanly on bar 1!
        rec_fav = _simulate_single_trade_exit(
            ser_ld, FrozenEntry(0, -1, 100.0, 105.0, 2.0), mode="fixed_tp_sl", fixed_tp_r=1.0, max_hold_bars=3
        )
        self.assertEqual(rec_fav.exit_reason, "tp_gap")
        self.assertEqual(rec_fav.exit_idx, 1)

    def test_18_v56_multiyear_both_backends_zero_shot_oob_mt4_and_large_quantile_symmetry(self) -> None:
        """[v5.6]: allow_pre2025_train guard; 2022-2025 dual-backend Step A; Zero-Shot OOB CSV+MT4 SQLite; 95k Quantile symmetry."""
        # 1) Constitution Iron Rule 8 guard: train_start_year < 2025 without explicit allow_pre2025_train=True MUST raise
        with self.assertRaises(DataBoundaryViolation):
            load_guarded_series("DCE.p", "60m", allow_2026=False, train_start_year=2022, allow_pre2025_train=False)

        # 2) Multi-year synthetic Step A (2021 warmup + 2022..2025 eval) with BOTH logistic & hgb backends
        t_2022 = _wts(2022, 1, 1, 0, 0)
        n_warm = 650
        n_eval = 960
        n_tot = n_warm + n_eval
        # Space eval bars across 2022..2025 (~36h step so timestamps stay strictly inside [2022, 2026))
        step_sec = 3600
        start_21 = t_2022 - n_warm * step_sec
        ew = np.zeros(n_tot, dtype=bool)
        ew[n_warm:] = True
        s_multi = {
            "DCE.p": _make_synthetic_series(n=n_tot, tf="60m", code="DCE.p", sector="Oils_Agri", seed=801, start_ts=start_21, eval_window_mask=ew),
            "INE.sc": _make_synthetic_series(n=n_tot, tf="60m", code="INE.sc", sector="Energy_Chem", seed=802, start_ts=start_21, eval_window_mask=ew),
        }
        both = run_step_a_both_backends_on_series_dict(
            s_multi,
            timeframe="60m",
            barrier=BARRIER_SYM_1_1,
            include_families=("A", "B", "C", "E1"),
            eval_horizon=8,
            train_start_year=2022,
            data_cutoff="2025-12-31 23:59:59",
        )
        self.assertEqual(set(both["reports"].keys()), {"logistic", "hgb"})
        self.assertEqual(set(both["logistic_vs_hgb_comparison"].keys()), {"logistic", "hgb"})
        self.assertEqual(both["reports"]["logistic"]["n_folds"], 4)
        self.assertEqual(both["reports"]["hgb"]["train_start_year"], 2022)
        self.assertGreaterEqual(both["reports"]["logistic"]["actual_min_open_ts"], t_2022)
        self.assertLess(both["reports"]["logistic"]["actual_max_open_ts"], DESIGN_2026_START_TS)

        # 3) Zero-Shot OOB on unregistered domestic (CZCE.AP) + external CSV (XAUUSD) + MT4 SQLite (OILUSD)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # External CSV for XAUUSD
            syn_gold = _make_synthetic_series(n=900, tf="60m", code="XAUUSD", sector="External_Global", seed=811, start_ts=DESIGN_2025_START_TS)
            csv_path = td_p / "XAUUSD_60m.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["time", "open", "high", "low", "close"])
                for i in range(syn_gold.n):
                    w.writerow([int(syn_gold.open_ts[i]), syn_gold.open[i], syn_gold.high[i], syn_gold.low[i], syn_gold.close[i]])
            ser_gold = load_external_ohlc_series(csv_path, "XAUUSD", "60m", tick=0.01, has_price_limits=False, warmup_bars=650)
            self.assertFalse(bool(np.any(ser_gold.is_limit_lock)))

            # Synthetic MT4 SQLite matching local `canonical_bars` schema (incl. unclosed row that MUST be filtered out!)
            syn_oil = _make_synthetic_series(n=900, tf="60m", code="OILUSD", sector="MT4_Global", seed=812, start_ts=DESIGN_2025_START_TS)
            db_path = td_p / "closed_bars.sqlite3"
            con = sqlite3.connect(db_path)
            con.execute(
                """
                CREATE TABLE canonical_bars (
                    symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER,
                    open REAL, high REAL, low REAL, close REAL, is_closed INTEGER
                )
                """
            )
            con.executemany(
                "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("OILUSD", "H1", int(syn_oil.open_ts[i]), float(syn_oil.open[i]), float(syn_oil.high[i]),
                     float(syn_oil.low[i]), float(syn_oil.close[i]), 1)
                    for i in range(syn_oil.n)
                ] + [
                    ("OILUSD", "H1", int(syn_oil.open_ts[-1]) + 3600, 999.0, 1000.0, 998.0, 999.0, 0)
                ],
            )
            con.commit()
            con.close()
            # Default MT4 spec tick (OILUSD -> 0.015) + SQL-layer eval_end_ts hardware lock (excludes tail bar & unclosed!)
            ser_oil = load_mt4_sqlite_series(
                db_path,
                "OILUSD",
                "60m",
                eval_start_ts=int(syn_oil.open_ts[0]),
                eval_end_ts=int(syn_oil.open_ts[-1]),
                warmup_bars=650,
                frozen_manifest_sha="test18_verified_sha",
            )
            self.assertEqual(ser_oil.n, syn_oil.n - 1)
            self.assertAlmostEqual(ser_oil.cost_spec.tick, 0.015, places=9)

            # End-to-end CLI `--mode zero_shot_oob` using verified frozen manifest + temp MT4 SQLite + UTC date bounds
            mpath_oob = save_frozen_step_a_bundle(both["bundles"]["logistic"], td_p / "bnd", prefix="oob60m")
            rc_oob = pipeline_main([
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mpath_oob),
                "--mt4-sqlite", str(db_path),
                "--mt4-symbols", "OILUSD",
                "--eval-start-date", "2025-01-01",
                "--eval-end-date", "2025-12-31",
                "--n-perms", "10",
                "--data-cutoff", "2025-12-31 23:59:59",
                "--out-dir", str(td_p / "oob_out"),
            ])
            self.assertEqual(rc_oob, 0)
            self.assertTrue((td_p / "oob_out" / "zero_shot_oob_60m_logistic_exam.json").is_file())

            # Unregistered domestic symbol CZCE.AP
            ser_ap = _make_synthetic_series(n=900, tf="60m", code="CZCE.AP", sector="Oils_Agri", seed=813, start_ts=DESIGN_2025_START_TS, is_24x7=False)
            oob_rep = run_zero_shot_oob_on_series_dict(
                both["bundles"]["logistic"],
                {"CZCE.AP": ser_ap, "XAUUSD": ser_gold, "OILUSD": ser_oil},
                n_perms=25,
                data_cutoff="2025-12-31 23:59:59",
            )
            self.assertEqual(oob_rep["eval_symbols"], ["CZCE.AP", "OILUSD", "XAUUSD"])
            self.assertGreaterEqual(oob_rep["track_a_coverage"], 0.0)
            self.assertLessEqual(oob_rep["track_a_coverage"], 1.0)
            qm = oob_rep["quintile_monotonicity"]
            self.assertEqual(len(qm["quintiles"]), 5)
            self.assertTrue(np.isfinite(qm["spearman_rho"]))
            self.assertTrue(np.isfinite(qm["q5_minus_q1_long_spread"]))

        # 4) QuantileHonestyLayer deterministic paired cap (> 90,000 pairs -> 180,000 rows < 200k HGB threshold)
        #    MUST preserve exact < 1e-10 reflection symmetry!
        rng_q = np.random.default_rng(820)
        n_big = 95_000
        X_big = rng_q.normal(0.0, 1.0, size=(n_big, 4))
        par_big = np.array([1, -1, 1, -1], dtype=np.int8)
        mfe_l = np.abs(rng_q.normal(0.8, 0.3, size=n_big)) + 0.1 * X_big[:, 1]
        mae_l = np.abs(rng_q.normal(0.7, 0.3, size=n_big)) - 0.1 * X_big[:, 1]
        mfe_s = np.abs(rng_q.normal(0.8, 0.3, size=n_big)) - 0.1 * X_big[:, 1]
        mae_s = np.abs(rng_q.normal(0.7, 0.3, size=n_big)) + 0.1 * X_big[:, 1]
        X_big_r = X_big * par_big.astype(np.float64)

        ql1 = QuantileHonestyLayer(random_state=42).fit_mirrored(X_big, par_big, mfe_l, mae_l, mfe_s, mae_s)
        ql2 = QuantileHonestyLayer(random_state=42).fit_mirrored(X_big_r, par_big, mfe_s, mae_s, mfe_l, mae_l)
        X_chk = X_big[:200]
        p_mfe1, p_mae1 = ql1.predict(X_chk)
        p_mfe2, p_mae2 = ql2.predict(X_chk)
        self.assertLess(float(np.max(np.abs(p_mfe1 - p_mfe2))), 1e-10)
        self.assertLess(float(np.max(np.abs(p_mae1 - p_mae2))), 1e-10)

    def test_19_v561_data_expansion_sector_collision_external_tf_filter_and_mt4_vault_guard(self) -> None:
        """[v5.6.1]: Exact sector lookup (no DCE.pp->DCE.p prefix bug); Step A default pool isolation;
        low-warmup warning + per-symbol spans; external multi-TF CSV filter & FX tick; MT4 D-69 date hard-lock."""
        # 1) Exact sector resolution: DCE.p -> Oils_Agri, but DCE.pp / DCE.pg MUST NOT falsely match DCE.p!
        self.assertEqual(_safe_symbol_sector("DCE.p"), "Oils_Agri")
        self.assertEqual(_safe_symbol_sector("DCE.p2701"), "Oils_Agri")
        self.assertEqual(_safe_symbol_sector("DCE.pp"), "Unknown_Domestic")
        self.assertEqual(_safe_symbol_sector("DCE.pg"), "Unknown_Domestic")
        self.assertEqual(_safe_symbol_sector("CZCE.PK"), "Unknown_Domestic")
        self.assertEqual(_safe_symbol_sector("CZCE.AP"), "Oils_Agri")
        self.assertEqual(_safe_symbol_sector("CZCE.AP", explicit_sector="Agri_Fruit"), "Agri_Fruit")

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Expanded cost table with blind-test CZCE.AP + prefix-colliding DCE.pp
            ct_path = td_p / "cost_table_ext.json"
            ct_path.write_text(
                json.dumps(
                    [
                        {"code": "DCE.p", "name": "棕榈油", "fee_intraday_ticks": 0.25},
                        {"code": "DCE.pp", "name": "聚丙烯", "tick_size": 1.0, "fee_intraday_ticks": 0.4},
                        {"code": "CZCE.AP", "name": "苹果", "tick_size": 1.0, "sector": "Agri_Fruit", "fee_intraday_ticks": 0.8},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            specs = load_cost_specs(ct_path)
            self.assertEqual(specs["DCE.p"].sector, "Oils_Agri")
            self.assertEqual(specs["DCE.pp"].sector, "Unknown_Domestic")
            self.assertEqual(specs["CZCE.AP"].sector, "Agri_Fruit")
            self.assertEqual(get_or_build_cost_spec("DCE.pg", cost_specs=specs).sector, "Unknown_Domestic")

            # 2) CLI step_a_2025 pool isolation: expanding cost_table.json with CZCE.AP MUST NOT pull it into default Step A!
            seen_default: list[str] = []
            seen_custom: list[str] = []

            def _fake_load_guarded(code: str, tf: str, **kwargs):
                seen_default.append(code)
                return _make_synthetic_series(n=400, tf=tf, code=code, seed=901, start_ts=DESIGN_2025_START_TS)

            def _fake_both(s_dict, **kwargs):
                return {"reports": {}, "bundles": {}, "logistic_vs_hgb_comparison": {}}

            # Mock only the heavy runner & loader to inspect exact symbol selection without touching real disk!
            with mock.patch("quant_lib.self_learner.pipeline.load_cost_specs", return_value=specs), \
                 mock.patch("quant_lib.self_learner.pipeline.load_guarded_series", side_effect=_fake_load_guarded), \
                 mock.patch("quant_lib.self_learner.pipeline._load_optional_subbar_dict", return_value=None), \
                 mock.patch("quant_lib.self_learner.pipeline.run_step_a_both_backends_on_series_dict", side_effect=_fake_both), \
                 mock.patch("quant_lib.self_learner.pipeline.save_frozen_step_a_bundle", return_value=td_p / "m.json"):
                try:
                    pipeline_main([
                        "--mode", "step_a_2025",
                        "--timeframes", "60m",
                        "--backend", "both",
                        "--data-cutoff", "2025-12-31 23:59:59",
                        "--out-dir", str(td_p / "sa_def"),
                    ])
                except KeyError:
                    pass
            self.assertEqual(len(seen_default), 15)
            self.assertNotIn("CZCE.AP", seen_default)
            self.assertNotIn("DCE.pp", seen_default)

            def _fake_load_custom(code: str, tf: str, **kwargs):
                seen_custom.append(code)
                return _make_synthetic_series(n=400, tf=tf, code=code, seed=902, start_ts=DESIGN_2025_START_TS)

            with mock.patch("quant_lib.self_learner.pipeline.load_cost_specs", return_value=specs), \
                 mock.patch("quant_lib.self_learner.pipeline.load_guarded_series", side_effect=_fake_load_custom), \
                 mock.patch("quant_lib.self_learner.pipeline._load_optional_subbar_dict", return_value=None), \
                 mock.patch("quant_lib.self_learner.pipeline.run_step_a_both_backends_on_series_dict", side_effect=_fake_both), \
                 mock.patch("quant_lib.self_learner.pipeline.save_frozen_step_a_bundle", return_value=td_p / "m2.json"):
                try:
                    pipeline_main([
                        "--mode", "step_a_2025",
                        "--timeframes", "60m",
                        "--train-symbols", "DCE.p,SHFE.rb,DCE.pp",
                        "--backend", "both",
                        "--data-cutoff", "2025-12-31 23:59:59",
                        "--out-dir", str(td_p / "sa_cus"),
                    ])
                except KeyError:
                    pass
            self.assertEqual(seen_custom, ["DCE.p", "DCE.pp", "SHFE.rb"])

            # 3) Patch 2: Late-starting symbol emits UserWarning without double-slicing eval_window_mask
            late_start_ts = _wts(2024, 6, 1, 9, 0)
            fake_raw_bars = [
                {"time": late_start_ts + i * 3600, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.2, "is_complete": True}
                for i in range(50)
            ]
            with mock.patch("quant_lib.self_learner.data_guard.load_bars", return_value=fake_raw_bars):
                with warnings.catch_warnings(record=True) as w_rec:
                    warnings.simplefilter("always")
                    ser_late = load_guarded_series(
                        "GFEX.lc",
                        "60m",
                        allow_2026=False,
                        train_start_year=2022,
                        allow_pre2025_train=True,
                        warmup_bars=700,
                        cost_specs=specs,
                    )
            self.assertTrue(any("warmup_bars=0/700" in str(w.message) for w in w_rec))
            self.assertEqual(int(np.sum(ser_late.eval_window_mask)), 50)

            # 4) Patch 3: External multi-TF CSV filter & adaptive tick (XAUUSD -> 0.10, EURUSD -> 0.0001; skips 15m/30m!)
            self.assertEqual(parse_external_file_symbol_and_tf("XAUUSD_60m"), ("XAUUSD", "60m"))
            self.assertEqual(parse_external_file_symbol_and_tf("EURUSD_H1"), ("EURUSD", "60m"))
            self.assertEqual(parse_external_file_symbol_and_tf("XAUUSD_15m"), ("XAUUSD", "15m"))
            self.assertEqual(parse_external_file_symbol_and_tf("SYN_XAU"), ("SYN_XAU", None))
            self.assertAlmostEqual(infer_external_cost_defaults("XAUUSD", 2500.0)[0], 0.10, places=9)
            self.assertAlmostEqual(infer_external_cost_defaults("EURUSD", 1.08)[0], 0.0001, places=9)
            self.assertAlmostEqual(infer_external_cost_defaults("WTI_CUSTOM", 75.0)[0], 0.01, places=9)

            # Build quick frozen 60m bundle and test CLI --external-ohlc-dir filtering + per-symbol span reporting
            s_pair = {
                "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=911, start_ts=DESIGN_2025_START_TS),
                "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", seed=912, start_ts=DESIGN_2025_START_TS),
            }
            rep_s, bnd_s = run_step_a_2025_on_series_dict(
                s_pair,
                timeframe="60m",
                barrier=BARRIER_SYM_1_1,
                include_families=("A", "B"),
                n_folds=2,
                backend="logistic",
                data_cutoff="2025-12-31 23:59:59",
            )
            self.assertEqual(rep_s["train_symbols"], ["DCE.p", "INE.sc"])
            self.assertIn("DCE.p", rep_s["actual_min_open_ts_per_symbol"])
            self.assertIn("start_iso", rep_s["actual_eval_span_per_symbol"]["INE.sc"])

            ext_dir = td_p / "ext_mixed"
            ext_dir.mkdir()

            def _write_csv(path: Path, ser: OHLCVSeries, price_scale: float = 1.0) -> None:
                with path.open("w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(["time", "open", "high", "low", "close"])
                    for i in range(ser.n):
                        w.writerow([
                            int(ser.open_ts[i]),
                            ser.open[i] * price_scale,
                            ser.high[i] * price_scale,
                            ser.low[i] * price_scale,
                            ser.close[i] * price_scale,
                        ])

            syn_xau60 = _make_synthetic_series(n=900, tf="60m", code="XAUUSD", seed=921, start_ts=DESIGN_2025_START_TS, base_price=2500.0)
            syn_eur60 = _make_synthetic_series(n=900, tf="60m", code="EURUSD", seed=922, start_ts=DESIGN_2025_START_TS, base_price=1.08)
            syn_xau15 = _make_synthetic_series(n=900, tf="15m", code="XAUUSD", seed=923, start_ts=DESIGN_2025_START_TS, base_price=2500.0)
            _write_csv(ext_dir / "XAUUSD_60m.csv", syn_xau60)     # ~2500 -> MT4 spec tick 0.10
            _write_csv(ext_dir / "EURUSD_H1.csv", syn_eur60)      # ~1.08 -> FX adaptive tick 0.0001
            _write_csv(ext_dir / "XAUUSD_15m.csv", syn_xau15)     # MUST be skipped on 60m!
            _write_csv(ext_dir / "SPX_30m.csv", syn_xau60)        # MUST be skipped on 60m!

            # Verify EURUSD auto-tick 0.0001 keeps cost_floor_mask alive (unlike old hardcoded 0.01 which wiped 100%)
            ser_eur = load_external_ohlc_series(ext_dir / "EURUSD_H1.csv", "EURUSD", "60m", warmup_bars=650)
            self.assertAlmostEqual(ser_eur.cost_spec.tick, 0.0001, places=9)
            ff_eur = compute_feature_frame(ser_eur, include_families=("A", "B"))
            self.assertGreater(float(np.mean(ff_eur.cost_floor_mask[ff_eur.valid_mask])), 0.90)

            mpath_m = save_frozen_step_a_bundle(bnd_s, td_p / "bnd_ext", prefix="ext60")
            rc_ext = pipeline_main([
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mpath_m),
                "--external-ohlc-dir", str(ext_dir),
                "--n-perms", "10",
                "--data-cutoff", "2025-12-31 23:59:59",
                "--out-dir", str(td_p / "ext_out"),
            ])
            self.assertEqual(rc_ext, 0)
            exam_ext = json.loads((td_p / "ext_out" / "zero_shot_oob_60m_logistic_exam.json").read_text(encoding="utf-8"))
            self.assertEqual(exam_ext["eval_symbols"], ["EURUSD", "XAUUSD"])

            # 5) MT4 D-69 vault hard-lock: omitting eval_start_ts or eval_end_ts MUST raise DataBoundaryViolation!
            db_path = td_p / "mt4_guard.sqlite3"
            con = sqlite3.connect(db_path)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            con.executemany(
                "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("OILUSD", "H1", int(syn_xau60.open_ts[i]), float(syn_xau60.open[i]), float(syn_xau60.high[i]),
                     float(syn_xau60.low[i]), float(syn_xau60.close[i]), 1)
                    for i in range(syn_xau60.n)
                ],
            )
            con.commit()
            con.close()

            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(db_path, "OILUSD", "60m")
            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(db_path, "OILUSD", "60m", eval_start_ts=int(syn_xau60.open_ts[0]))
            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(db_path, "OILUSD", "60m", eval_end_ts=int(syn_xau60.open_ts[-1]))
            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(
                    db_path, "OILUSD", "60m",
                    eval_start_ts=int(syn_xau60.open_ts[-1]),
                    eval_end_ts=int(syn_xau60.open_ts[0]),
                )
            # CLI without --eval-start-date / --eval-end-date MUST refuse!
            with self.assertRaises(DataBoundaryViolation):
                pipeline_main([
                    "--mode", "zero_shot_oob",
                    "--frozen-manifest", str(mpath_m),
                    "--mt4-sqlite", str(db_path),
                    "--mt4-symbols", "OILUSD",
                    "--n-perms", "10",
                    "--data-cutoff", "2025-12-31 23:59:59",
                    "--out-dir", str(td_p / "mt4_fail"),
                ])

    def test_20_v561_closed_loop_row_cap_and_exit_learner_close_limit_deferral(self) -> None:
        """[v5.6.1]: Closed-loop row cap strictly holds hgb expanded rows <= 180k on skewed survival steps;
        exit_learner defers horizon_close, d75_pre_break_flat, and max_hold strictly on adverse lock_dir == -d."""
        # 1) Adversarial skewed step lengths: 30,000 pairs where evenly-spaced naive sample hits long-step clusters
        rng = np.random.default_rng(950)
        n_ep = 30_000
        X = rng.normal(0.0, 1.0, size=(n_ep, 4))
        par = np.array([1, -1, 1, -1], dtype=np.int8)
        # Alternating blocks biased so linspace lands heavily on step=12 rows
        l_step = np.ones(n_ep, dtype=np.int32)
        s_step = np.ones(n_ep, dtype=np.int32)
        l_step[::2] = 12
        s_step[::2] = 12
        # Total rows = 15k*24 + 15k*2 = 390,000 > 180,000; naive keep_n ~ 13,846 lands heavily on even indices -> > 180k!
        l_code = rng.choice([-1, 0, 1], size=n_ep).astype(np.int8)
        s_code = rng.choice([-1, 0, 1], size=n_ep).astype(np.int8)

        captured_rows: list[int] = []
        orig_fit = DiscreteCompetingRisksModel.fit

        def _spy_fit(self_m, X_in, ec, es, *args, **kwargs):
            captured_rows.append(int(np.sum(np.clip(es, 1, self_m.max_horizon))))
            return orig_fit(self_m, X_in, ec, es, *args, **kwargs)

        with mock.patch.object(DiscreteCompetingRisksModel, "fit", _spy_fit):
            m1 = DiscreteCompetingRisksModel(max_horizon=12, backend="hgb", random_state=42).fit_mirrored(
                X, par, l_code, l_step, s_code, s_step
            )
            m2 = DiscreteCompetingRisksModel(max_horizon=12, backend="hgb", random_state=42).fit_mirrored(
                X * par.astype(np.float64), par, s_code, s_step, l_code, l_step
            )
        self.assertEqual(len(captured_rows), 2)
        self.assertLessEqual(captured_rows[0], 180_000)
        self.assertLessEqual(captured_rows[1], 180_000)
        # Exact mirror symmetry preserved under closed-loop shrink!
        # Original long edge = m1(X) MUST equal reflected short edge = m2(R(X')) = m2(X);
        # Original short edge = m1(R(X)) MUST equal reflected long edge = m2(X') = m2(R(X)).
        X_ref_50 = X[:50] * par.astype(np.float64)
        p1_long, _ = m1.predict_net_edge(X[:50], horizon=8, tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        p1_short, _ = m1.predict_net_edge(X_ref_50, horizon=8, tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        p2_long, _ = m2.predict_net_edge(X_ref_50, horizon=8, tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        p2_short, _ = m2.predict_net_edge(X[:50], horizon=8, tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        self.assertLess(float(np.max(np.abs(p1_long - p2_short))), 1e-10)
        self.assertLess(float(np.max(np.abs(p1_short - p2_long))), 1e-10)

        # 2) exit_learner close-bar adverse limit-lock deferral (`horizon_close`, `d75_pre_break_flat`, `max_hold`)
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        ts = t0 + np.arange(5, dtype=np.int64) * 1800
        # Bar 0: normal 100; Bar 1: normal 98; Bar 2: limit-DOWN locked flat at 92.0 (-8% from 100);
        # Bar 3: unlocks at open 88.0 -> long exit must defer from bar 2 to bar 3 at 88.0 - 2.0 = 86.0!
        ser_dn = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p",
            "30m",
            ts,
            np.array([100.0, 98.5, 92.0, 88.0, 88.5]),
            np.array([101.0, 99.0, 92.0, 89.0, 89.5]),
            np.array([99.0, 98.0, 92.0, 87.0, 87.5]),
            np.array([100.0, 98.5, 92.0, 88.5, 88.5]),
            spec,
            is_24x7=True,
        )
        self.assertEqual(int(ser_dn.limit_lock_dir[2]), -1)
        # Wide stop at 80.0 so SL is NOT hit on bar 2 (92.0 > 80.0) -> tests close-of-bar exits directly!
        entry_long = FrozenEntry(0, 1, 100.0, 80.0, 2.0)

        # 2a) fixed_horizon (`horizon_close` on bar 2 -> deferred to bar 3 open 88 - 2 = 86)
        r_fh = _simulate_single_trade_exit(ser_dn, entry_long, mode="fixed_horizon", max_hold_bars=2)
        self.assertEqual(r_fh.exit_reason, "horizon_close_limit_deferred")
        self.assertEqual(r_fh.exit_idx, 3)
        self.assertAlmostEqual(r_fh.gross_r, (86.0 - 100.0) / 20.0, places=6)

        # 2b) d75_pre_break_flat on bar 2 -> deferred to bar 3
        btb = np.array([5.0, 5.0, 0.5, 5.0, 5.0], dtype=np.float64)
        r_d75 = _simulate_single_trade_exit(
            ser_dn, entry_long, mode="fixed_tp_sl", fixed_tp_r=2.0, max_hold_bars=4,
            flat_unprotected_before_break=True, bars_to_break=btb,
        )
        self.assertEqual(r_d75.exit_reason, "d75_pre_break_flat_limit_deferred")
        self.assertEqual(r_d75.exit_idx, 3)
        self.assertAlmostEqual(r_d75.gross_r, (86.0 - 100.0) / 20.0, places=6)

        # 2c) wide_trail fall-through `max_hold` on bar 2 -> deferred to bar 3
        r_mh = _simulate_single_trade_exit(ser_dn, entry_long, mode="wide_trail", trail_k_sigma=20.0, max_hold_bars=2)
        self.assertEqual(r_mh.exit_reason, "max_hold_limit_deferred")
        self.assertEqual(r_mh.exit_idx, 3)
        self.assertAlmostEqual(r_mh.gross_r, (86.0 - 100.0) / 20.0, places=6)

        # 2d) Favorable lock (SHORT d=-1 on limit-DOWN lock_dir=-1 != -d=+1) -> fills immediately on bar 2 at 92.0!
        entry_short = FrozenEntry(0, -1, 100.0, 120.0, 2.0)
        r_fav = _simulate_single_trade_exit(ser_dn, entry_short, mode="fixed_horizon", max_hold_bars=2)
        self.assertEqual(r_fav.exit_reason, "horizon_close")
        self.assertEqual(r_fav.exit_idx, 2)
        self.assertAlmostEqual(r_fav.gross_r, (100.0 - 92.0) / 20.0, places=6)

    def test_21_v57_codex_adversarial_regression_suite(self) -> None:
        """[v5.7 Codex Regression]: All 5 Codex-identified leaks & false-significance counterexamples locked permanently."""
        # ------------------------------------------------------------------
        # 1) Boundary locks: Step A direct-call year lock, OOB overlap ban, and MT4/CSV `--data-cutoff` clamp
        # ------------------------------------------------------------------
        s25_pair = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=961, start_ts=DESIGN_2025_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", seed=962, start_ts=DESIGN_2025_START_TS),
        }
        # 1a) Direct-call Step A with 2026 bar MUST raise DataBoundaryViolation
        s_bad_26 = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=963, start_ts=DESIGN_2026_START_TS),
        }
        with self.assertRaises(DataBoundaryViolation):
            run_step_a_2025_on_series_dict(s_bad_26, timeframe="60m", include_families=("A", "B"), n_folds=2)

        # 1b) Direct-call Step A with pre-start (2024) bar in eval_window under train_start_year=2025 MUST raise
        s_bad_24 = {
            "DCE.p": _make_synthetic_series(
                n=950, tf="60m", code="DCE.p", seed=964, start_ts=DESIGN_2025_START_TS - 30 * 86400
            ),
        }
        with self.assertRaises(DataBoundaryViolation):
            run_step_a_2025_on_series_dict(
                s_bad_24, timeframe="60m", include_families=("A", "B"), n_folds=2, train_start_year=2025
            )

        # Fit clean next_open Step A bundle for tests 1c, 1d, and 2
        _, bnd_no = run_step_a_2025_on_series_dict(
            s25_pair,
            timeframe="60m",
            barrier=BARRIER_SYM_1_1,
            include_families=("A", "B"),
            entry_mode="next_open",
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )

        # 1c) Zero-Shot OOB passing in-universe training symbol ("DCE.p") MUST raise DataBoundaryViolation
        with self.assertRaises(DataBoundaryViolation):
            run_zero_shot_oob_on_series_dict(bnd_no, {"DCE.p": s25_pair["DCE.p"]}, n_perms=10)

        # 1d) MT4 & external CSV strictly clamped by `--data-cutoff` even if `--eval-end-date` is omitted or later!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            mpath = save_frozen_step_a_bundle(bnd_no, td_p / "bnd", prefix="no60")
            # 1,200 hourly bars starting 2025-01-01 (~50 days, reaches 2025-02-19)
            syn_ext = _make_synthetic_series(
                n=1200, tf="60m", code="OILUSD", seed=965, start_ts=DESIGN_2025_START_TS, base_price=75.0
            )
            cutoff_ts = int(syn_ext.open_ts[950])  # ~bar 950; bars 951..1199 are strictly post-cutoff!
            cutoff_iso = dt.datetime.fromtimestamp(cutoff_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

            db_p = td_p / "mt4_cut.sqlite3"
            con = sqlite3.connect(db_p)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            con.executemany(
                "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("OILUSD", "H1", int(syn_ext.open_ts[i]), float(syn_ext.open[i]), float(syn_ext.high[i]),
                     float(syn_ext.low[i]), float(syn_ext.close[i]), 1)
                    for i in range(syn_ext.n)
                ],
            )
            con.commit()
            con.close()

            # Even with `--eval-end-date 2026-12-31`, `--data-cutoff` clamps SQL fetch to <= bar 950!
            rc_cut = pipeline_main([
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mpath),
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "OILUSD",
                "--eval-start-date", "2025-01-01",
                "--eval-end-date", "2026-12-31",
                "--data-cutoff", cutoff_iso,
                "--n-perms", "10",
                "--out-dir", str(td_p / "cut_out"),
            ])
            self.assertEqual(rc_cut, 0)
            rep_cut = json.loads((td_p / "cut_out" / "zero_shot_oob_60m_logistic_exam.json").read_text(encoding="utf-8"))
            # Full 1200 bars would give ~580 eligible bars; clamped to 951 bars gives <= 350 eligible bars!
            self.assertLess(rep_cut["total_eligible_bars"], 380)

            # Same when `--allow-unbounded-mt4` omits `--eval-end-date` -> STILL clamped by `--data-cutoff`!
            rc_cut2 = pipeline_main([
                "--mode", "zero_shot_oob",
                "--frozen-manifest", str(mpath),
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "OILUSD",
                "--allow-unbounded-mt4",
                "--data-cutoff", cutoff_iso,
                "--n-perms", "10",
                "--out-dir", str(td_p / "cut_out2"),
            ])
            self.assertEqual(rc_cut2, 0)
            rep_cut2 = json.loads((td_p / "cut_out2" / "zero_shot_oob_60m_logistic_exam.json").read_text(encoding="utf-8"))
            self.assertEqual(rep_cut2["total_eligible_bars"], rep_cut["total_eligible_bars"])

        # ------------------------------------------------------------------
        # 2) `next_open` strict bar-t causal scoring + single-side fill decoupling + conservative overnight fee
        # ------------------------------------------------------------------
        spec_ov = InstrumentCostSpec(
            "CZCE.AP", "苹果", tick=1.0, sector="Agri_Fruit", fee_intraday_ticks=0.2, fee_overnight_ticks=1.5
        )
        base_s = _make_synthetic_series(n=900, tf="60m", code="CZCE.AP", seed=966, start_ts=DESIGN_2025_START_TS)
        ser_orig = build_ohlc_series_from_arrays(
            "KQ.i@CZCE.AP", "60m", base_s.open_ts, base_s.open, base_s.high, base_s.low, base_s.close, spec_ov, is_24x7=True
        )
        t_chk = 720
        o_tam = ser_orig.open.copy()
        h_tam = ser_orig.high.copy()
        l_tam = ser_orig.low.copy()
        c_tam = ser_orig.close.copy()
        # Tamper bar t+1 into a -8% one-word limit-DOWN lock (short.fillable[t]=False, long.fillable[t]=True!)
        ld_px = float(c_tam[t_chk]) * 0.92
        o_tam[t_chk + 1] = ld_px
        h_tam[t_chk + 1] = ld_px
        l_tam[t_chk + 1] = ld_px
        c_tam[t_chk + 1] = ld_px
        ser_tam = build_ohlc_series_from_arrays(
            "KQ.i@CZCE.AP", "60m", ser_orig.open_ts, o_tam, h_tam, l_tam, c_tam, spec_ov, is_24x7=True
        )
        self.assertEqual(int(ser_tam.limit_lock_dir[t_chk + 1]), -1)

        ff_orig = compute_feature_frame(ser_orig, include_families=bnd_no.include_families)
        ff_tam = compute_feature_frame(ser_tam, include_families=bnd_no.include_families)
        lo_orig = compute_barrier_outcomes(ser_orig, ff_orig.robust_vol_log, direction=1, barrier=bnd_no.barrier, entry_mode="next_open")
        so_orig = compute_barrier_outcomes(ser_orig, ff_orig.robust_vol_log, direction=-1, barrier=bnd_no.barrier, entry_mode="next_open")
        lo_tam = compute_barrier_outcomes(ser_tam, ff_tam.robust_vol_log, direction=1, barrier=bnd_no.barrier, entry_mode="next_open")
        so_tam = compute_barrier_outcomes(ser_tam, ff_tam.robust_vol_log, direction=-1, barrier=bnd_no.barrier, entry_mode="next_open")

        # Conservative fee upper bound check: overnight (1.5t) > intraday (0.2t) -> exante cost uses 1.5t fee!
        exp_cost_p = spec_ov.roundtrip_cost_price(slippage_ticks=1.0, overnight=True)
        self.assertAlmostEqual(
            float(lo_orig.exante_cost_1t_sigma[t_chk]),
            (exp_cost_p / float(ser_orig.close[t_chk])) / float(ff_orig.robust_vol_log[t_chk]),
            places=12,
        )
        # Single-side fillability on bar t_chk when bar t_chk+1 is limit-DOWN: long=True, short=False!
        self.assertTrue(bool(lo_tam.fillable[t_chk]))
        self.assertFalse(bool(so_tam.fillable[t_chk]))

        fv_no = {
            "prep": bnd_no.preprocessor,
            "model_a": bnd_no.track_a_model,
            "model_b": bnd_no.track_b_model,
            "model_3c": bnd_no.three_class_model,
            "q_layer": bnd_no.quantile_layer,
            "vol_base": bnd_no.vol_move_baseline,
            "tau_abs_a": bnd_no.tau_abs_a,
            "tau_diff_a": bnd_no.tau_diff_a,
            "tau_abs_b": bnd_no.tau_abs_b,
            "tau_diff_b": bnd_no.tau_diff_b,
            "tau_abs_3c": bnd_no.tau_abs_3c,
            "tau_diff_3c": bnd_no.tau_diff_3c,
            "ma60_thr": bnd_no.ma60_thr,
        }
        el_orig = _build_decision_elig_mask(ser_orig, ff_orig, entry_mode="next_open")
        el_tam = _build_decision_elig_mask(ser_tam, ff_tam, entry_mode="next_open")
        self.assertEqual(bool(el_orig[t_chk]), bool(el_tam[t_chk]))
        self.assertTrue(bool(el_tam[t_chk]))

        sc_orig = _score_symbols_with_fitted(
            fv_no, {"CZCE.AP": ser_orig}, {"CZCE.AP": ff_orig}, {"CZCE.AP": lo_orig}, {"CZCE.AP": so_orig},
            {"CZCE.AP": el_orig}, ma60_col_idx=bnd_no.ma60_col_idx, barrier=bnd_no.barrier, eval_horizon=bnd_no.eval_horizon,
        )
        sc_tam = _score_symbols_with_fitted(
            fv_no, {"CZCE.AP": ser_tam}, {"CZCE.AP": ff_tam}, {"CZCE.AP": lo_tam}, {"CZCE.AP": so_tam},
            {"CZCE.AP": el_tam}, ma60_col_idx=bnd_no.ma60_col_idx, barrier=bnd_no.barrier, eval_horizon=bnd_no.eval_horizon,
        )
        # Bar-t close score & intended raw decision MUST be 100% bitwise identical despite bar t+1 tamper!
        self.assertAlmostEqual(
            float(sc_orig["s_sym_a"]["CZCE.AP"][t_chk]),
            float(sc_tam["s_sym_a"]["CZCE.AP"][t_chk]),
            places=12,
        )
        self.assertEqual(
            int(sc_orig["raw_track_a"]["CZCE.AP"][t_chk]),
            int(sc_tam["raw_track_a"]["CZCE.AP"][t_chk]),
        )
        # Verify single-side filter keeps long (+1) on limit-down next bar and rejects short (-1) -> 0
        from quant_lib.self_learner.pipeline import _filter_exec_signals
        probe_long = np.zeros(ser_tam.n, dtype=np.int8)
        probe_long[t_chk] = 1
        probe_short = np.zeros(ser_tam.n, dtype=np.int8)
        probe_short[t_chk] = -1
        self.assertEqual(int(_filter_exec_signals(probe_long, lo_tam, so_tam)[t_chk]), 1)
        self.assertEqual(int(_filter_exec_signals(probe_short, lo_tam, so_tam)[t_chk]), 0)

        # ------------------------------------------------------------------
        # 3) Codex Three Zero-Null Statistical Gate Counterexamples
        # ------------------------------------------------------------------
        # 3A: Sparse signal at index 0 of Symbol A (+1) & index 50 of Symbol B (-1) -> MUST give p_value == 1.0!
        n_sp = 100
        sig_a = np.zeros(n_sp, dtype=np.int8); sig_a[0] = 1
        sig_b = np.zeros(n_sp, dtype=np.int8); sig_b[50] = 1
        perm_sp = synchronized_circular_shift_test(
            {"A": sig_a, "B": sig_b},
            {"A": np.full(n_sp, 1.0), "B": np.full(n_sp, -1.0)},
            {"A": np.full(n_sp, -1.0), "B": np.full(n_sp, 1.0)},
            {"A": np.ones(n_sp, dtype=bool), "B": np.ones(n_sp, dtype=bool)},
            seam_mask_bars=12,
            n_perms=500,
            seed=7,
        )
        self.assertAlmostEqual(perm_sp.observed_stat, 0.0, places=12)
        self.assertAlmostEqual(perm_sp.null_mean, 0.0, places=12)
        self.assertAlmostEqual(perm_sp.p_value, 1.0, places=12)

        # 3B: Constant score with +1.0 long return -> MUST report valid=False & None (NEVER spread=+1.0, rho=0.707!)
        q_const = _compute_symmetric_quintile_monotonicity(
            np.zeros(100, dtype=np.float64), np.ones(100, dtype=np.float64), -np.ones(100, dtype=np.float64)
        )
        self.assertFalse(q_const["valid"])
        self.assertIsNone(q_const["q5_minus_q1_long_spread"])
        self.assertIsNone(q_const["spearman_rho"])

        # 3C: 5-market Simpson's paradox -> pooled gives rho=1.0 while per-symbol within-market spread == 0.0!
        rng_simp = np.random.default_rng(967)
        s_list, rl_list, rs_list = [], [], []
        per_m_spreads = []
        for k_m in range(5):
            sk = (-2.0 + float(k_m)) + rng_simp.normal(0.0, 1e-3, size=60)
            rlk = np.full(60, -0.2 + 0.1 * float(k_m), dtype=np.float64)
            rsk = -rlk
            qm_k = _compute_symmetric_quintile_monotonicity(sk, rlk, rsk)
            self.assertTrue(qm_k["valid"])
            self.assertAlmostEqual(float(qm_k["q5_minus_q1_long_spread"]), 0.0, places=12)
            per_m_spreads.append(float(qm_k["q5_minus_q1_long_spread"]))
            s_list.append(sk); rl_list.append(rlk); rs_list.append(rsk)
        q_pool = _compute_symmetric_quintile_monotonicity(
            np.concatenate(s_list), np.concatenate(rl_list), np.concatenate(rs_list)
        )
        self.assertAlmostEqual(float(q_pool["spearman_rho"]), 1.0, places=6)   # Pooled illusion!
        self.assertAlmostEqual(float(np.mean(per_m_spreads)), 0.0, places=12)  # Within-symbol truth!

        # ------------------------------------------------------------------
        # 4) Empirical Gap-Slippage Payoff Calibration (Competing-Risks + 3-Class, zero-param & mirrored!)
        # ------------------------------------------------------------------
        rng_gp = np.random.default_rng(968)
        n_gp = 2000
        X_gp = rng_gp.normal(0.0, 1.0, size=(n_gp, 3))
        par_gp = np.array([1, -1, 1], dtype=np.int8)
        # 45% TP (+1.0σ), 45% SL (-2.0σ gap through -1.0σ stop!), 10% timeout (0.0σ) -> true edge = -0.45σ!
        u_l = rng_gp.random(n_gp)
        u_s = rng_gp.random(n_gp)
        lc_gp = np.where(u_l < 0.45, 1, np.where(u_l < 0.90, -1, 0)).astype(np.int8)
        sc_gp = np.where(u_s < 0.45, 1, np.where(u_s < 0.90, -1, 0)).astype(np.int8)
        ls_gp = np.where(lc_gp != 0, 2, 8).astype(np.int16)
        ss_gp = np.where(sc_gp != 0, 2, 8).astype(np.int16)
        lgr_gp = np.where(lc_gp == 1, 1.0, np.where(lc_gp == -1, -2.0, 0.0)).astype(np.float64)
        sgr_gp = np.where(sc_gp == 1, 1.0, np.where(sc_gp == -1, -2.0, 0.0)).astype(np.float64)

        m_cr = DiscreteCompetingRisksModel(max_horizon=8, backend="logistic", l2_reg=2.0).fit_mirrored(
            X_gp, par_gp, lc_gp, ls_gp, sc_gp, ss_gp,
            long_gross_ret=lgr_gp, short_gross_ret=sgr_gp,
            long_code_by_h={8: lc_gp}, short_code_by_h={8: sc_gp},
            long_gross_by_h={8: lgr_gp}, short_gross_by_h={8: sgr_gp},
        )
        m_3c = FixedHorizonThreeClassModel(l2_reg=2.0).fit_mirrored(
            X_gp, par_gp, lc_gp, sc_gp, long_gross_h=lgr_gp, short_gross_h=sgr_gp
        )
        self.assertAlmostEqual(float(m_cr.realized_sl_mult_by_h_[8]), 2.0, places=6)
        self.assertAlmostEqual(float(m_3c.realized_sl_mult_), 2.0, places=6)
        ed_cr, _ = m_cr.predict_net_edge(X_gp[:100], horizon=8, tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        ed_3c = m_3c.predict_net_edge(X_gp[:100], tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        # True expectation is -0.45σ (uncalibrated nominal 1:1 would wrongly predict ~0.0σ!)
        self.assertLess(float(np.mean(ed_cr)), -0.35)
        self.assertLess(float(np.mean(ed_3c)), -0.35)

        # ------------------------------------------------------------------
        # 5) Long-Holiday Cross-Fold `outcome_end_ts` Leak Immunity + `exit_learner` `data_end_censored`
        # ------------------------------------------------------------------
        n_hol = 120
        ts_hol = np.empty(n_hol, dtype=np.int64)
        t_cur = _wts(2025, 1, 2, 9, 0)
        for ii in range(n_hol):
            if ii == 62:
                # 10-day Spring Festival holiday jump right between bar 61 and bar 62!
                t_cur += 10 * 86400
            ts_hol[ii] = t_cur
            t_cur += 3600
        c_hol = np.full(n_hol, 100.0, dtype=np.float64)
        o_hol = np.full(n_hol, 100.0, dtype=np.float64)
        h_hol = np.full(n_hol, 100.5, dtype=np.float64)
        l_hol = np.full(n_hol, 99.5, dtype=np.float64)
        # Bar 61 immediately triggers TP on bar 60 (resolved at step=1, BEFORE the 10-day holiday!)
        h_hol[61] = 104.0
        c_hol[61] = 103.0
        spec_hol = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_h1 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts_hol, o_hol, h_hol, l_hol, c_hol, spec_hol, is_24x7=True)
        # Clone and spike post-holiday bar 62 high to 150.0 (inside validation fold!)
        h_hol2 = h_hol.copy()
        h_hol2[62] = 150.0
        ser_h2 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts_hol, o_hol, h_hol2, l_hol, c_hol, spec_hol, is_24x7=True)

        sig_const = np.full(n_hol, 0.01, dtype=np.float64)
        out_h1 = compute_barrier_outcomes(ser_h1, sig_const, direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12)
        out_h2 = compute_barrier_outcomes(ser_h2, sig_const, direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12)
        # Bar 60 resolved at step 1 (bar 61), yet `mfe_max_h[60]` reads up to bar 72 -> outcome_end_ts[60] MUST >= close_ts[72]!
        self.assertEqual(int(out_h1.event_step[60]), 1)
        self.assertGreaterEqual(int(out_h1.outcome_end_ts[60]), int(ser_h1.close_ts[72]))

        folds_hol = build_calendar_walk_forward_folds(
            int(ser_h1.close_ts[0]), int(ser_h1.close_ts[-1]) + 1, n_folds=2, min_train_fraction=0.40, embargo_bars=24, tf_seconds=3600
        )
        # Place fold boundary right at post-holiday bar 62: bar 60 MUST be purged from `tm` so tampering bar 62 never changes `mfe_max_h[tm]`!
        from quant_lib.self_learner.data_guard import CalendarFold
        fold_hol = CalendarFold(
            fold_id=0,
            train_start_ts=int(ser_h1.close_ts[0]),
            train_end_ts=int(ser_h1.open_ts[62]),
            val_start_ts=int(ser_h1.open_ts[62]),
            val_end_ts=int(ser_h1.close_ts[-1]) + 1,
            embargo_sec=0,
        )
        tm1, _ = build_fold_masks(ser_h1.close_ts, out_h1.outcome_end_ts, fold_hol)
        tm2, _ = build_fold_masks(ser_h2.close_ts, out_h2.outcome_end_ts, fold_hol)
        self.assertFalse(bool(tm1[60]))
        np.testing.assert_array_equal(tm1, tm2)
        np.testing.assert_allclose(out_h1.mfe_max_h[tm1], out_h2.mfe_max_h[tm2], atol=0.0, rtol=0.0)

        # 5b) exit_learner `data_end_censored` vs `max_hold`
        ser_end = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "30m",
            _wts(2025, 3, 10, 9, 0) + np.arange(5, dtype=np.int64) * 1800,
            np.full(5, 100.0), np.full(5, 100.5), np.full(5, 99.5), np.full(5, 100.0),
            spec_hol, is_24x7=True,
        )
        r_cens = _simulate_single_trade_exit(ser_end, FrozenEntry(2, 1, 100.0, 90.0, 1.0), mode="wide_trail", trail_k_sigma=20.0, max_hold_bars=10)
        r_full = _simulate_single_trade_exit(ser_end, FrozenEntry(0, 1, 100.0, 90.0, 1.0), mode="wide_trail", trail_k_sigma=20.0, max_hold_bars=2)
        self.assertEqual(r_cens.exit_reason, "data_end_censored")
        self.assertEqual(r_full.exit_reason, "max_hold")

    def test_22_v571_mt4_protocol_costs_240m_and_five_iron_red_lines(self) -> None:
        """[v5.7.1]: Exact MT4 dual-tier costs, 240m MA600/Family E, all 5 Iron Red Lines, H1 floor/H2 600-bar cap, & MT4->Domestic OOB."""
        # 1) Exact MT4 dual-tier cost specs matching MT4-001 (XAU 0.20/0.35, OIL 0.030/0.050, USDCNH 0.00030/0.00050)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db_p = td_p / "mt4_protocol.sqlite3"
            con = sqlite3.connect(db_p)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            # Generate continuous synthetic H4 (240m) bars from 2020-07-01 through 2026-06-30 for XAUUSD, OILUSD, USDCNH
            t_start_20 = int(dt.datetime(2020, 7, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
            # ~6 years at 4h (~13,140 bars would be heavy; use 12h spacing? No, true 4h for 2020-07..2026-04 -> let's use 1,800 bars?
            # Need >= 650 bars before 2023-01-01 to verify H2<=600 cap & H1<2021 floor -> use 3,600 4h bars?
            # Wait: 4h * 3600 = 600 days (~1.6y). Better: build compact exact spans:
            # - 120 bars in late 2020 (H1)
            # - 700 bars in 2021-2022 (H2, ending right before 2023-01-01)
            # - 850 bars in 2023-2024 (H3+C1)
            # - 120 bars in 2025 (C2+C3)
            # - 120 bars in 2026 (C4+C5)
            ts_h1 = MT4_2021_START_UTC - np.arange(120, 0, -1, dtype=np.int64) * 14400
            ts_h2 = MT4_2023_START_UTC - np.arange(700, 0, -1, dtype=np.int64) * 14400
            ts_h3c1 = MT4_2023_START_UTC + np.arange(850, dtype=np.int64) * 14400
            ts_c23 = MT4_2025_START_UTC + np.arange(120, dtype=np.int64) * 14400
            ts_c45 = MT4_2026_START_UTC + np.arange(120, dtype=np.int64) * 14400
            ts_all = np.concatenate([ts_h1, ts_h2, ts_h3c1, ts_c23, ts_c45])
            n_tot = ts_all.size

            for sym, base_px, seed_s in (("XAUUSD", 2000.0, 971), ("OILUSD", 75.0, 972), ("USDCNH", 7.2, 973)):
                s_tmp = _make_synthetic_series(n=n_tot, tf="240m", code=sym, seed=seed_s, base_price=base_px)
                con.executemany(
                    "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (sym, "H4", int(ts_all[i]), float(s_tmp.open[i]), float(s_tmp.high[i]),
                         float(s_tmp.low[i]), float(s_tmp.close[i]), 1)
                        for i in range(n_tot)
                    ],
                )
            con.commit()
            con.close()

            # 1a) Verify exact MT4-001 dual-tier costs + D-69 H2<=600 warmup cap on Stage 0 (H3+C1: 2023..2024)
            ser_xau = load_mt4_sqlite_series(
                db_p, "XAUUSD", "240m", eval_start_ts=MT4_2023_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=700
            )
            ser_oil = load_mt4_sqlite_series(
                db_p, "OILUSD", "240m", eval_start_ts=MT4_2023_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=700
            )
            ser_cnh = load_mt4_sqlite_series(
                db_p, "USDCNH", "240m", eval_start_ts=MT4_2023_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=700
            )
            self.assertAlmostEqual(ser_xau.cost_spec.roundtrip_cost_price(1.0), 0.20, places=12)
            self.assertAlmostEqual(ser_xau.cost_spec.roundtrip_cost_price(2.0), 0.35, places=12)
            self.assertAlmostEqual(ser_oil.cost_spec.roundtrip_cost_price(1.0), 0.030, places=12)
            self.assertAlmostEqual(ser_oil.cost_spec.roundtrip_cost_price(2.0), 0.050, places=12)
            self.assertAlmostEqual(ser_cnh.cost_spec.roundtrip_cost_price(1.0), 0.00030, places=12)
            self.assertAlmostEqual(ser_cnh.cost_spec.roundtrip_cost_price(2.0), 0.00050, places=12)
            # H2 pre-2023 warmup strictly capped at <= 600 bars even when caller passes warmup_bars=700!
            self.assertEqual(int(np.sum(~ser_xau.eval_window_mask)), 600)
            self.assertGreaterEqual(int(ser_xau.open_ts[0]), MT4_2021_START_UTC)

            # 1b) Verify H1 (<2021) SQL floor on Stage 1 (2021..2024): ZERO H1 bars loaded by default!
            ser_xau_s1 = load_mt4_sqlite_series(
                db_p, "XAUUSD", "240m", eval_start_ts=MT4_2021_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=700
            )
            self.assertGreaterEqual(int(ser_xau_s1.open_ts[0]), MT4_2021_START_UTC)
            self.assertEqual(int(np.sum(~ser_xau_s1.eval_window_mask)), 0)

            # 2) Verify 240m (H4) full MA(3..600) + ALL_FAMILIES feature computation works cleanly!
            ff_h4 = compute_feature_frame(ser_xau, include_families=ALL_FAMILIES)
            self.assertEqual(max(ff_h4.ma_pool), 600)
            self.assertTrue(bool(np.any(ff_h4.valid_mask)))

            # 3) Iron Red Line 1 (C4+C5 2026+ hard-locked even with manifest SHA unless allow_mt4_2026=True!)
            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(
                    db_p, "XAUUSD", "240m",
                    eval_start_ts=MT4_2025_START_UTC,
                    eval_end_ts=MT4_2026_START_UTC + 86400 * 30,
                    frozen_manifest_sha="verified_sha_1234",
                    allow_mt4_2026=False,
                )

            # 4) Iron Red Line 4 (C2/C3 2025 requires verified frozen_manifest_sha!)
            with self.assertRaises(DataBoundaryViolation):
                load_mt4_sqlite_series(
                    db_p, "XAUUSD", "240m",
                    eval_start_ts=MT4_2025_START_UTC,
                    eval_end_ts=MT4_2026_START_UTC,
                    frozen_manifest_sha=None,
                )
            ser_c23 = load_mt4_sqlite_series(
                db_p, "XAUUSD", "240m",
                eval_start_ts=MT4_2025_START_UTC,
                eval_end_ts=MT4_2026_START_UTC,
                frozen_manifest_sha="verified_sha_1234",
            )
            self.assertLess(int(ser_c23.open_ts[-1]), MT4_2026_START_UTC)

            # 5) Iron Red Line 2 (`USDCNH` strictly forbidden in Step A training — both API & CLI!)
            with self.assertRaises(DataBoundaryViolation):
                run_step_a_2025_on_series_dict(
                    {"XAUUSD": ser_xau, "USDCNH": ser_cnh},
                    timeframe="240m",
                    include_families=("A", "B"),
                    train_start_year=2023,
                    train_end_year=2024,
                )
            with self.assertRaises(DataBoundaryViolation):
                pipeline_main([
                    "--mode", "step_a_2025",
                    "--mt4-sqlite", str(db_p),
                    "--mt4-symbols", "XAUUSD,USDCNH",
                    "--eval-start-date", "2021-01-01",
                    "--eval-end-date", "2024-12-31",
                    "--timeframes", "240m",
                    "--data-cutoff", "2024-12-31 23:59:59",
                    "--out-dir", str(td_p / "bad_cnh"),
                ])

            # 6) Iron Red Line 3 (Domestic + MT4 anti-mixing — both API & CLI!)
            dom_p = _make_synthetic_series(n=900, tf="240m", code="DCE.p", seed=974, start_ts=DESIGN_2025_START_TS)
            with self.assertRaises(DataBoundaryViolation):
                run_step_a_2025_on_series_dict(
                    {"DCE.p": dom_p, "XAUUSD": ser_xau},
                    timeframe="240m",
                    include_families=("A", "B"),
                    train_start_year=2023,
                    train_end_year=2025,
                )
            with self.assertRaises(DataBoundaryViolation):
                pipeline_main([
                    "--mode", "step_a_2025",
                    "--train-symbols", "DCE.p",
                    "--mt4-sqlite", str(db_p),
                    "--mt4-symbols", "XAUUSD,OILUSD",
                    "--eval-start-date", "2021-01-01",
                    "--eval-end-date", "2024-12-31",
                    "--timeframes", "240m",
                    "--data-cutoff", "2024-12-31 23:59:59",
                    "--out-dir", str(td_p / "bad_mix"),
                ])

            # 7) End-to-End Standalone MT4 Stage 1 Step A (2021..2024, XAUUSD+OILUSD, 240m) -> Reverse OOB on Synthetic Domestic 2025!
            out_mt4_sa = td_p / "mt4_step_a"
            rc_sa = pipeline_main([
                "--mode", "step_a_2025",
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "XAUUSD,OILUSD",
                "--eval-start-date", "2021-01-01",
                "--eval-end-date", "2024-12-31",
                "--timeframes", "240m",
                "--families", "A,B",
                "--backend", "logistic",
                "--data-cutoff", "2024-12-31 23:59:59",
                "--out-dir", str(out_mt4_sa),
            ])
            self.assertEqual(rc_sa, 0)
            sa_sum = json.loads((out_mt4_sa / "step_a_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(sa_sum["market_pool"], "mt4_standalone")
            self.assertEqual(sa_sum["train_symbols"], ["OILUSD", "XAUUSD"])
            mpath_mt4 = Path(sa_sum["runs"]["240m__sym_1_1"]["frozen_manifest"])
            bnd_mt4, _ = load_verified_frozen_bundle(mpath_mt4)

            # Reverse Zero-Shot OOB on synthetic domestic 2025 (DCE.p + INE.sc)
            dom_sc = _make_synthetic_series(n=900, tf="240m", code="INE.sc", seed=975, start_ts=DESIGN_2025_START_TS)
            rev_oob = run_zero_shot_oob_on_series_dict(
                bnd_mt4, {"DCE.p": dom_p, "INE.sc": dom_sc}, n_perms=20, data_cutoff="2025-12-31 23:59:59"
            )
            self.assertEqual(rev_oob["eval_symbols"], ["DCE.p", "INE.sc"])
            self.assertIn("within_symbol_quintile_summary", rev_oob)
            self.assertEqual(rev_oob["within_symbol_quintile_summary"]["n_symbols_total"], 2)

    def test_23_v58_three_state_and_streaming_bar_by_bar_vs_batch_parity(self) -> None:
        """[v5.8 P0-1]: Three-state eligibility (`can_score_now`/`order_filled`/`outcome_matured`) + streaming parity < 1e-13."""
        # Train a frozen next_open bundle on 1.5:0.75 asymmetric barrier
        s_tr = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=981, start_ts=DESIGN_2025_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", seed=982, start_ts=DESIGN_2025_START_TS),
        }
        rep_sa, bnd = run_step_a_2025_on_series_dict(
            s_tr,
            timeframe="60m",
            barrier=BARRIER_CLEAN_15_075,
            include_families=("A", "B", "C"),
            entry_mode="next_open",
            eval_horizon=8,
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )
        self.assertIn("probability_calibration", rep_sa)
        self.assertIn("overall", rep_sa["probability_calibration"])

        # Synthetic live series (N=800): bars 788..799 are unmatured live tail!
        ser_full = _make_synthetic_series(n=800, tf="60m", code="CZCE.AP", seed=983, start_ts=DESIGN_2025_START_TS)
        ff_full = compute_feature_frame(ser_full, include_families=bnd.include_families)
        lo_no = compute_barrier_outcomes(
            ser_full, ff_full.robust_vol_log, direction=1, barrier=bnd.barrier, entry_mode="next_open"
        )
        lo_sc = compute_barrier_outcomes(
            ser_full, ff_full.robust_vol_log, direction=1, barrier=bnd.barrier, entry_mode="signal_close"
        )
        # Check three-state masks on live tail bars 788..799
        self.assertTrue(bool(lo_no.can_score_now[799]))
        self.assertTrue(bool(np.isfinite(lo_no.exante_cost_1t_sigma[799])))
        self.assertTrue(bool(lo_no.order_filled[798]))    # bar 799 exists & unlocked -> order fills!
        self.assertFalse(bool(lo_no.order_filled[799]))   # bar 800 not yet arrived -> cannot fill next_open yet!
        self.assertFalse(bool(np.any(lo_no.outcome_matured[788:])))
        self.assertFalse(bool(np.any(lo_no.fillable[788:])))
        # signal_close fills immediately on bar 799 while still unmatured
        self.assertTrue(bool(lo_sc.can_score_now[799]))
        self.assertTrue(bool(lo_sc.order_filled[799]))
        self.assertFalse(bool(lo_sc.outcome_matured[799]))

        # Full batch live prediction vs streaming prefix `series[:t+1]` for t in [770..799]
        batch_live = predict_frozen_bundle_live(bnd, ser_full)
        self.assertTrue(bool(batch_live["can_score_now"][799]))
        self.assertIsNotNone(batch_live["latest"]["g_long_a"])

        # Also compare against batch `_score_symbols_with_fitted` on matured bars (770..787)
        so_no = compute_barrier_outcomes(
            ser_full, ff_full.robust_vol_log, direction=-1, barrier=bnd.barrier, entry_mode="next_open"
        )
        elig_mat = _build_decision_elig_mask(ser_full, ff_full, entry_mode=bnd.entry_mode)
        fv = {
            "prep": bnd.preprocessor,
            "model_a": bnd.track_a_model,
            "model_b": bnd.track_b_model,
            "model_3c": bnd.three_class_model,
            "q_layer": bnd.quantile_layer,
            "vol_base": bnd.vol_move_baseline,
            "tau_abs_a": bnd.tau_abs_a,
            "tau_diff_a": bnd.tau_diff_a,
            "tau_abs_b": bnd.tau_abs_b,
            "tau_diff_b": bnd.tau_diff_b,
            "tau_abs_3c": bnd.tau_abs_3c,
            "tau_diff_3c": bnd.tau_diff_3c,
            "ma60_thr": bnd.ma60_thr,
        }
        batch_hist = _score_symbols_with_fitted(
            fv, {"CZCE.AP": ser_full}, {"CZCE.AP": ff_full}, {"CZCE.AP": lo_no}, {"CZCE.AP": so_no},
            {"CZCE.AP": elig_mat}, ma60_col_idx=bnd.ma60_col_idx, barrier=bnd.barrier, eval_horizon=bnd.eval_horizon,
        )

        for t in range(770, 800):
            ser_pref = OHLCVSeries(
                symbol=ser_full.symbol,
                code=ser_full.code,
                timeframe=ser_full.timeframe,
                tf_seconds=ser_full.tf_seconds,
                open_ts=ser_full.open_ts[: t + 1].copy(),
                close_ts=ser_full.close_ts[: t + 1].copy(),
                open=ser_full.open[: t + 1].copy(),
                high=ser_full.high[: t + 1].copy(),
                low=ser_full.low[: t + 1].copy(),
                close=ser_full.close[: t + 1].copy(),
                is_limit_lock=ser_full.is_limit_lock[: t + 1].copy(),
                cost_spec=ser_full.cost_spec,
                limit_lock_dir=ser_full.limit_lock_dir[: t + 1].copy(),
                eval_window_mask=ser_full.eval_window_mask[: t + 1].copy(),
            )
            st = predict_frozen_bundle_live(bnd, ser_pref)["latest"]
            self.assertEqual(st["can_score_now"], bool(batch_live["can_score_now"][t]))
            if st["can_score_now"]:
                self.assertLess(abs(st["g_long_a"] - float(batch_live["g_long_a"][t])), 1e-13)
                self.assertLess(abs(st["g_short_a"] - float(batch_live["g_short_a"][t])), 1e-13)
                self.assertLess(abs(st["s_sym_a"] - float(batch_live["s_sym_a"][t])), 1e-13)
                self.assertEqual(st["intended_signal_a"], int(batch_live["intended_signal_a"][t]))
                self.assertEqual(st["intended_signal_b"], int(batch_live["intended_signal_b"][t]))
                self.assertEqual(st["intended_signal_3c"], int(batch_live["intended_signal_3c"][t]))
                self.assertEqual(st["intended_signal_m60"], int(batch_live["intended_signal_m60"][t]))
                if elig_mat[t]:
                    self.assertLess(abs(st["s_sym_a"] - float(batch_hist["s_sym_a"]["CZCE.AP"][t])), 1e-13)
                    self.assertEqual(st["intended_signal_a"], int(batch_hist["raw_track_a"]["CZCE.AP"][t]))

    def test_24_v58_paired_brier_asymmetric_mirror_and_usdcnh_silence_diagnostics(self) -> None:
        """[v5.8 P0-2 & P0-3]: Paired-mirror Brier symmetry on asymmetric 1.5:0.75 + USDCNH 5 read-only silence diagnostics."""
        # 1) Asymmetric 1.5:0.75 barrier Brier test where `|ec_l| != |ec_s|` on the same bar (proves paired formula is mirror-exact!)
        from types import SimpleNamespace
        n = 60
        rng = np.random.default_rng(991)
        # Deliberately asymmetric outcomes: long hits timeout (0) while short hits SL (-1), etc.
        ec_l = rng.choice([-1, 0, 0, 1], size=n).astype(np.int8)
        ec_s = rng.choice([-1, -1, 0, 1], size=n).astype(np.int8)
        n1_l = np.where(ec_l == 1, 1.45, np.where(ec_l == -1, -0.80, 0.10))
        n1_s = np.where(ec_s == 1, 1.45, np.where(ec_s == -1, -0.80, 0.10))
        lo_fake = SimpleNamespace(
            fillable=np.ones(n, dtype=bool),
            event_code=ec_l,
            event_code_by_h={8: ec_l},
            net_ret_1t_sigma=n1_l,
            net_ret_1t_by_h={8: n1_l},
            net_ret_2t_sigma=n1_l - 0.05,
            net_ret_2t_by_h={8: n1_l - 0.05},
        )
        so_fake = SimpleNamespace(
            fillable=np.ones(n, dtype=bool),
            event_code=ec_s,
            event_code_by_h={8: ec_s},
            net_ret_1t_sigma=n1_s,
            net_ret_1t_by_h={8: n1_s},
            net_ret_2t_sigma=n1_s - 0.05,
            net_ret_2t_by_h={8: n1_s - 0.05},
        )
        pm_l = rng.uniform(0.4, 0.9, size=n)
        pm_s = rng.uniform(0.4, 0.9, size=n)
        pd_l = rng.uniform(0.2, 0.7, size=n)
        pd_s = rng.uniform(0.2, 0.7, size=n)
        sig = rng.choice([-1, 0, 0, 1], size=n).astype(np.int8)
        elig = np.ones(n, dtype=bool)

        bc1 = compute_prob_calibration_and_brier(
            {"SYM": sig}, {"SYM": pm_l}, {"SYM": pm_s}, {"SYM": pd_l}, {"SYM": pd_s},
            {"SYM": lo_fake}, {"SYM": so_fake}, {"SYM": elig}, horizon=8,
        )
        # Exact P -> P' mirror swap: long <-> short, sig -> -sig
        bc2 = compute_prob_calibration_and_brier(
            {"SYM": -sig}, {"SYM": pm_s}, {"SYM": pm_l}, {"SYM": pd_s}, {"SYM": pd_l},
            {"SYM": so_fake}, {"SYM": lo_fake}, {"SYM": elig}, horizon=8,
        )
        ov1, ov2 = bc1["overall"], bc2["overall"]
        self.assertLess(abs(ov1["bs_move"] - ov2["bs_move"]), 1e-12)
        self.assertLess(abs(ov1["bs_dir_given_move"] - ov2["bs_dir_given_move"]), 1e-12)
        self.assertLess(abs(ov1["delta_bs_move_vs_base"] - ov2["delta_bs_move_vs_base"]), 1e-12)
        self.assertLess(abs(ov1["delta_bs_dir_vs_base"] - ov2["delta_bs_dir_vs_base"]), 1e-12)
        self.assertLess(abs(ov1["net_1t_per_opportunity"] - ov2["net_1t_per_opportunity"]), 1e-12)
        # Exact mathematical identity: per_opportunity == per_filled_trade * fill_coverage
        self.assertAlmostEqual(
            ov1["net_1t_per_opportunity"],
            ov1["net_1t_per_filled_trade"] * ov1["fill_coverage"],
            places=12,
        )
        self.assertEqual(len(ov1["calibration_buckets"]), 6)

        # Constant climatology predictor MUST achieve delta_bs == 0.0 on BOTH move and dir|move even for 1.5:0.75!
        y_mv_all = np.concatenate([(ec_l != 0).astype(float), (ec_s != 0).astype(float)])
        y_dr_all = np.concatenate([(ec_l[ec_l != 0] == 1).astype(float), (ec_s[ec_s != 0] == 1).astype(float)])
        c_mv = np.full(n, float(np.mean(y_mv_all)))
        c_dr = np.full(n, float(np.mean(y_dr_all)))
        bc_clim = compute_prob_calibration_and_brier(
            {"SYM": sig}, {"SYM": c_mv}, {"SYM": c_mv}, {"SYM": c_dr}, {"SYM": c_dr},
            {"SYM": lo_fake}, {"SYM": so_fake}, {"SYM": elig}, horizon=8,
        )
        self.assertAlmostEqual(bc_clim["overall"]["delta_bs_move_vs_base"], 0.0, places=12)
        self.assertAlmostEqual(bc_clim["overall"]["delta_bs_dir_vs_base"], 0.0, places=12)

        # 2) End-to-end Zero-Shot OOB USDCNH silence probe + Step B probability_calibration wiring
        s_tr = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=992, start_ts=DESIGN_2025_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", seed=993, start_ts=DESIGN_2025_START_TS),
        }
        _, bnd = run_step_a_2025_on_series_dict(
            s_tr,
            timeframe="60m",
            barrier=BARRIER_SYM_1_1,
            include_families=("A", "B"),
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )
        # Build synthetic USDCNH with MT4-001 real spread (0.00030/0.00050) + half ultra-quiet dead-water bars
        spec_cnh = InstrumentCostSpec(
            "USDCNH", "USDCNH", tick=0.00015, sector="MT4_FX",
            fee_intraday_ticks=1.0, fee_overnight_ticks=1.0,
            primary_roundtrip_price=0.00030, stress_roundtrip_price=0.00050,
        )
        raw_cnh = _make_synthetic_series(n=950, tf="60m", code="USDCNH", seed=994, start_ts=DESIGN_2025_START_TS, base_price=7.2, vol=0.0008)
        # Compress bars 700..820 to ultra-quiet dead water (< 8 ticks) so cost_floor_pass_rate is strictly in (0, 1)
        o_c, h_c, l_c, c_c = raw_cnh.open.copy(), raw_cnh.high.copy(), raw_cnh.low.copy(), raw_cnh.close.copy()
        mid_px = float(c_c[699])
        o_c[700:830] = mid_px
        c_c[700:830] = mid_px
        h_c[700:830] = mid_px + 0.0002
        l_c[700:830] = mid_px - 0.0002
        ser_cnh = build_ohlc_series_from_arrays(
            "USDCNH", "60m", raw_cnh.open_ts, o_c, h_c, l_c, c_c, spec_cnh, is_24x7=True, has_price_limits=False
        )
        ser_xau = _make_synthetic_series(n=950, tf="60m", code="XAUUSD", seed=995, start_ts=DESIGN_2025_START_TS, base_price=2500.0)

        oob = run_zero_shot_oob_on_series_dict(
            bnd, {"USDCNH": ser_cnh, "XAUUSD": ser_xau}, n_perms=10, data_cutoff="2025-12-31 23:59:59"
        )
        self.assertIn("probability_calibration", oob)
        self.assertIn("per_symbol_silence_diagnostics", oob)
        self.assertIn("silence_diagnostics_summary", oob)
        sd_cnh = oob["per_symbol_silence_diagnostics"]["USDCNH"]
        self.assertGreater(sd_cnh["cost_floor_pass_rate"], 0.0)
        self.assertLess(sd_cnh["cost_floor_pass_rate"], 1.0)
        self.assertEqual(sd_cnh["ref_friction_sigma"], 0.05)
        self.assertIsNotNone(sd_cnh["median_cost_1t_sigma"])
        self.assertIn("shrinkage_vs_ma60", sd_cnh)
        self.assertIn("ref_friction_coverage", sd_cnh)
        self.assertIn("ma60_top_k_matched_net_1t_mean", sd_cnh)
        if sd_cnh["residual_n_trades"] > 0:
            self.assertIsNotNone(sd_cnh["residual_net_1t_mean"])
            self.assertIsNotNone(sd_cnh["ma60_top_k_matched_net_1t_mean"])
            self.assertAlmostEqual(
                sd_cnh["residual_minus_ma60_topk_net_1t"],
                sd_cnh["residual_net_1t_mean"] - sd_cnh["ma60_top_k_matched_net_1t_mean"],
                places=12,
            )

        # Verify Step B 2026 also carries `probability_calibration`
        s26 = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", seed=996, start_ts=DESIGN_2026_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", seed=997, start_ts=DESIGN_2026_START_TS),
        }
        sb = run_step_b_2026_on_series_dict(bnd, s26, n_perms=10, data_cutoff="2026-12-03 15:00:00")
        self.assertIn("probability_calibration", sb)
        self.assertIn("overall", sb["probability_calibration"])

    def _make_pullback_trend_series(
        self,
        n: int,
        *,
        tf: str = "60m",
        code: str = "DCE.p",
        sector: str = "Oils_Agri",
        seed: int = 1001,
        start_ts: int = DESIGN_2025_START_TS + 3600,
        base_price: float = 5000.0,
    ) -> OHLCVSeries:
        """Deterministic alternating trend + crisp MA20 pullback-reclaim cycles for FSM ablation tests."""
        rng = np.random.default_rng(seed)
        tf_sec = {"15m": 900, "30m": 1800, "60m": 3600, "240m": 14400}[tf]
        ts = start_ts + np.arange(n, dtype=np.int64) * tf_sec
        lc = np.zeros(n, dtype=np.float64)
        lo = np.zeros(n, dtype=np.float64)
        lh = np.zeros(n, dtype=np.float64)
        ll = np.zeros(n, dtype=np.float64)

        leg_len = 160
        for t in range(n):
            leg_id = t // leg_len
            pos_in_leg = t % leg_len
            d = 1.0 if (leg_id % 2 == 0) else -1.0
            prev_c = lc[t - 1] if t > 0 else 0.0
            noise = float(rng.normal(0.0, 0.0004))

            # After 50 bars of clean drift, inject periodic 2-bar pullback + reclaim every 18 bars
            if pos_in_leg >= 50 and ((pos_in_leg - 50) % 18) in (0, 1) and t >= 65:
                m20_prev = float(np.mean(lc[t - 19 : t]))
                phase = (pos_in_leg - 50) % 18
                if phase == 0:
                    # Pullback bar touching/piercing MA20 without breaking MA60
                    lc[t] = m20_prev - d * 0.001 + noise * 0.3
                    lo[t] = prev_c
                    if d > 0:
                        ll[t] = min(lo[t], lc[t]) - 0.004
                        lh[t] = max(lo[t], lc[t]) + 0.001
                    else:
                        lh[t] = max(lo[t], lc[t]) + 0.004
                        ll[t] = min(lo[t], lc[t]) - 0.001
                else:
                    # Reclaim bar closing decisively back beyond MA20 in trend direction
                    lo[t] = m20_prev - d * 0.0015
                    lc[t] = m20_prev + d * 0.006 + noise * 0.3
                    if d > 0:
                        ll[t] = min(lo[t], lc[t]) - 0.002
                        lh[t] = max(lo[t], lc[t]) + 0.002
                    else:
                        lh[t] = max(lo[t], lc[t]) + 0.002
                        ll[t] = min(lo[t], lc[t]) - 0.002
            else:
                step = d * 0.0032 + noise
                lc[t] = prev_c + step
                lo[t] = lc[t] - d * 0.001
                lh[t] = max(lo[t], lc[t]) + 0.0018
                ll[t] = min(lo[t], lc[t]) - 0.0018

        o_p = base_price * np.exp(lo)
        h_p = base_price * np.exp(lh)
        l_p = base_price * np.exp(ll)
        c_p = base_price * np.exp(lc)
        h_p = np.maximum(h_p, np.maximum(o_p, c_p))
        l_p = np.minimum(l_p, np.minimum(o_p, c_p))
        spec = InstrumentCostSpec(code, code, tick=1.0, sector=sector, fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        return build_ohlc_series_from_arrays(f"KQ.i@{code}", tf, ts, o_p, h_p, l_p, c_p, spec, is_24x7=True)

    def test_25_v581_f1_pullback_fsm_symmetry_causality_and_nested_ablation(self) -> None:
        """[v5.8.1 P1-1 & P1-2]: F1 pullback FSM behavior, <1e-12 mirror & causality, and M0/M1/M2 nested ablation."""
        # 0) Default ALL_FAMILIES backward-compatibility check (F1 is opt-in via ALL_FAMILIES_WITH_F)
        self.assertNotIn("F1", ALL_FAMILIES)
        self.assertEqual(FSM_F_FAMILIES, ("F1",))
        self.assertEqual(ALL_FAMILIES_WITH_F, ALL_FAMILIES + ("F1",))

        # 1) Deterministic Behavioral Proof:
        #    Phase A: 1 deep sustained 3-bar pullback -> ordinal stays 1 (+0.2) on all 3 bars while max_depth grows
        #    Phase B: Reclaim -> detach >=2 bars above MA10+0.25σ -> 2nd pullback (ordinal=2) -> detach -> 3rd (ordinal=3)
        #    Phase C: Structural break (close < MA60 - 0.25σ) -> full state reset to 0.0
        n_det = 220
        ts_det = DESIGN_2025_START_TS + np.arange(n_det, dtype=np.int64) * 3600
        lc = np.zeros(n_det, dtype=np.float64)
        lo = np.zeros(n_det, dtype=np.float64)
        lh = np.zeros(n_det, dtype=np.float64)
        ll = np.zeros(n_det, dtype=np.float64)

        # Bars 0..119: smooth uptrend (+0.004/bar) establishing active bull regime
        for t in range(120):
            lc[t] = 0.004 * t
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.002

        # Phase A (bars 120, 121, 122): ONE sustained deepening 3-bar pullback into MA20
        for idx_pb, extra_dip in enumerate((0.004, 0.010, 0.016)):
            t = 120 + idx_pb
            m20_est = float(np.mean(lc[t - 19 : t]))
            lc[t] = m20_est - 0.002
            lo[t] = m20_est + 0.001
            lh[t] = m20_est + 0.002
            ll[t] = m20_est - extra_dip

        # Bar 123: Reclaim bar (green close above MA20 while touching zone)
        m20_123 = float(np.mean(lc[104:123]))
        lo[123] = m20_123 - 0.002
        ll[123] = m20_123 - 0.003
        lc[123] = m20_123 + 0.006
        lh[123] = lc[123] + 0.002

        # Bars 124..133: Strong recovery well above MA10 + 0.25σ -> unlocks `in_pb`
        base_rec1 = lc[119] + 0.012
        for k_i, t in enumerate(range(124, 134)):
            lc[t] = base_rec1 + 0.005 * k_i
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.0015

        # Bar 134: 2nd independent pullback + same-bar reclaim
        m20_134 = float(np.mean(lc[115:134]))
        lo[134] = m20_134 - 0.001
        ll[134] = m20_134 - 0.005
        lc[134] = m20_134 + 0.005
        lh[134] = lc[134] + 0.002

        # Bars 135..144: Strong recovery -> unlocks `in_pb` a second time
        base_rec2 = lc[133] + 0.012
        for k_i, t in enumerate(range(135, 145)):
            lc[t] = base_rec2 + 0.005 * k_i
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.0015

        # Bar 145: 3rd independent pullback + same-bar reclaim
        m20_145 = float(np.mean(lc[126:145]))
        lo[145] = m20_145 - 0.001
        ll[145] = m20_145 - 0.006
        lc[145] = m20_145 + 0.005
        lh[145] = lc[145] + 0.002

        # Bar 146: Structural break sharply below MA60 - 0.25σ
        m60_146 = float(np.mean(lc[87:146]))
        lo[146] = m20_145
        lh[146] = m20_145 + 0.001
        lc[146] = m60_146 - 0.08
        ll[146] = lc[146] - 0.005

        # Bars 147..219: flat/doji tie zone (tests dimensionless tie tolerance under reflection)
        for t in range(147, n_det):
            lc[t] = lc[146]
            lo[t] = lc[146]
            lh[t] = lc[146] + 0.002
            ll[t] = lc[146] - 0.002

        spec_det = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_det = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "60m", ts_det, 5000.0 * np.exp(lo), 5000.0 * np.exp(lh), 5000.0 * np.exp(ll), 5000.0 * np.exp(lc),
            spec_det, is_24x7=True,
        )
        ff_det = compute_feature_frame(ser_det, include_families=("F1",))
        idx_age = ff_det.names.index("fsm_regime_age_norm")
        idx_ord = ff_det.names.index("fsm_pullback_ordinal")
        idx_dep = ff_det.names.index("fsm_pullback_max_depth")
        idx_rec = ff_det.names.index("fsm_reclaim_trigger")

        # Active before first pullback
        self.assertGreater(float(ff_det.values[115, idx_age]), 0.5)
        self.assertAlmostEqual(float(ff_det.values[115, idx_ord]), 0.0, places=12)

        # Phase A: ALL 3 deepening bars keep ordinal == 1 (+0.2) while max_depth monotonically rises!
        for t in (120, 121, 122):
            self.assertAlmostEqual(float(ff_det.values[t, idx_ord]), 0.2, places=12)
        self.assertLess(float(ff_det.values[120, idx_dep]), float(ff_det.values[121, idx_dep]))
        self.assertLess(float(ff_det.values[121, idx_dep]), float(ff_det.values[122, idx_dep]))

        # Phase B: Bar 123 reclaim triggers (+1.0) at ordinal 1; bar 124 chase MUST stay 0.0 (one-shot latch v5.8.2);
        # after detach, bar 134 -> ordinal 2 (+0.4), bar 145 -> ordinal 3 (+0.6)!
        self.assertAlmostEqual(float(ff_det.values[123, idx_rec]), 1.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[124, idx_rec]), 0.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[123, idx_ord]), 0.2, places=12)
        self.assertAlmostEqual(float(ff_det.values[130, idx_dep]), 0.0, places=12)  # detached & reset depth
        self.assertAlmostEqual(float(ff_det.values[130, idx_ord]), 0.2, places=12)  # ordinal preserved until invalidation
        self.assertAlmostEqual(float(ff_det.values[134, idx_ord]), 0.4, places=12)
        self.assertAlmostEqual(float(ff_det.values[134, idx_rec]), 1.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[145, idx_ord]), 0.6, places=12)
        self.assertAlmostEqual(float(ff_det.values[145, idx_rec]), 1.0, places=12)

        # Phase C: Structural invalidation resets ALL 4 F1 outputs to 0.0!
        self.assertAlmostEqual(float(ff_det.values[146, idx_age]), 0.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[146, idx_ord]), 0.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[146, idx_dep]), 0.0, places=12)
        self.assertAlmostEqual(float(ff_det.values[146, idx_rec]), 0.0, places=12)

        # 2) Exact < 1e-12 Log-Reflection Symmetry (including flat/doji ties) & Prefix Causality
        def _refl_ser(s_in: OHLCVSeries) -> OHLCVSeries:
            o_r, h_r, l_r, c_r = reflect_ohlc_prices(s_in.open, s_in.high, s_in.low, s_in.close)
            return build_ohlc_series_from_arrays(
                s_in.symbol, s_in.timeframe, s_in.open_ts, o_r, h_r, l_r, c_r, s_in.cost_spec, is_24x7=True
            )

        ser_det_r = _refl_ser(ser_det)
        ff_det_r = compute_feature_frame(ser_det_r, include_families=("F1",))
        ref_expected = ff_det.reflect_features()
        fin_mask = np.isfinite(ff_det.values) & np.isfinite(ff_det_r.values)
        self.assertTrue(bool(np.any(fin_mask)))
        self.assertLess(float(np.max(np.abs(ff_det_r.values[fin_mask] - ref_expected[fin_mask]))), 1e-12)

        # Full ALL_FAMILIES_WITH_F (A..E + F1) mirror check on a long series
        ser_long = self._make_pullback_trend_series(n=900, tf="60m", code="DCE.p", seed=1002)
        ff_all = compute_feature_frame(ser_long, include_families=ALL_FAMILIES_WITH_F)
        ff_all_r = compute_feature_frame(_refl_ser(ser_long), include_families=ALL_FAMILIES_WITH_F)
        vm_all = ff_all.valid_mask & ff_all_r.valid_mask
        self.assertTrue(bool(np.any(vm_all)))
        self.assertLess(
            float(np.max(np.abs(ff_all_r.values[vm_all] - ff_all.reflect_features()[vm_all]))), 1e-11
        )
        # F1 columns specifically remain < 1e-12 even inside the full A..E + F1 matrix
        f1_idx = [i for i, nm in enumerate(ff_all.names) if ff_all.families[nm] == "F1"]
        self.assertEqual(len(f1_idx), 4)
        self.assertLess(
            float(np.max(np.abs(ff_all_r.values[vm_all][:, f1_idx] - ff_all.reflect_features()[vm_all][:, f1_idx]))),
            1e-12,
        )

        # Zero look-ahead prefix truncation invariance on deterministic series
        for cut_t in (122, 134, 146):
            ser_pref = build_ohlc_series_from_arrays(
                "KQ.i@DCE.p", "60m", ts_det[: cut_t + 1],
                ser_det.open[: cut_t + 1], ser_det.high[: cut_t + 1],
                ser_det.low[: cut_t + 1], ser_det.close[: cut_t + 1],
                spec_det, is_24x7=True,
            )
            ff_pref = compute_feature_frame(ser_pref, include_families=("F1",))
            self.assertLess(float(np.max(np.abs(ff_pref.values[cut_t] - ff_det.values[cut_t]))), 1e-12)

        # 3) Controlled 3-Stage Nested Ablation (`M0` vs `M1` vs `M2`) on IDENTICAL causal reclaim opportunities
        s_ab = {
            "DCE.p": self._make_pullback_trend_series(n=1250, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1011),
            "INE.sc": self._make_pullback_trend_series(n=1250, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1012),
        }
        ab_rep = run_pullback_fsm_nested_ablation_on_series_dict(
            s_ab,
            timeframe="60m",
            barrier=BARRIER_SYM_1_1,
            base_families=("A", "B", "C"),
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )
        self.assertGreater(ab_rep["total_causal_opportunities"], 20)
        st0 = ab_rep["stages"]["M0_base_geometry"]
        st1 = ab_rep["stages"]["M1_age_and_depth"]
        st2 = ab_rep["stages"]["M2_full_sequence"]
        # Exact identical causal OOF opportunity count across M0, M1, M2!
        self.assertGreater(st0["n_oof_opportunities"], 0)
        self.assertEqual(st0["n_oof_opportunities"], st1["n_oof_opportunities"])
        self.assertEqual(st1["n_oof_opportunities"], st2["n_oof_opportunities"])
        # Strict nested feature column inclusions
        self.assertEqual(st1["n_features"], st0["n_features"] + 2)
        self.assertEqual(st2["n_features"], st1["n_features"] + 1)
        self.assertNotIn("fsm_reclaim_trigger", st0["feature_names"])
        self.assertNotIn("fsm_reclaim_trigger", st2["feature_names"])
        self.assertIn("fsm_regime_age_norm", st1["feature_names"])
        self.assertIn("fsm_pullback_max_depth", st1["feature_names"])
        self.assertNotIn("fsm_pullback_ordinal", st1["feature_names"])
        self.assertIn("fsm_pullback_ordinal", st2["feature_names"])
        # Nested deltas populated and finite
        nd = ab_rep["nested_deltas"]
        for k_d in (
            "delta_bs_dir_m0_to_m2",
            "delta_bs_dir_m1_to_m2",
            "delta_bs_move_m0_to_m2",
            "delta_bs_move_m1_to_m2",
            "delta_net_1t_per_opp_m0_to_m2",
            "delta_net_1t_per_opp_m1_to_m2",
        ):
            self.assertIsNotNone(nd[k_d])
            self.assertTrue(np.isfinite(nd[k_d]))

    def test_26_v581_pre_fit_loso_wf_block_bootstrap_and_trial_ledger_wrc(self) -> None:
        """[v5.8.1 P1-3 & P1-4]: Pre-fit LOSO-WF leak immunity, calendar-block bootstrap, WRC snooping control & CLI ledger."""
        # 1) Pre-Fit LOSO-WF Strict Sector Exclusion + Adversarial Same-Sector Sibling Tamper Invariance!
        #    Run 1 vs Run 2 keep DCE.p (Oils_Agri), INE.sc (Energy_Chem), and CFFEX.IM (Equity_Index) BIT-IDENTICAL,
        #    while wildly replacing sibling CFFEX.IF (ALSO Equity_Index!).
        #    True Pre-Fit LOSO MUST yield bit-identical scores on CFFEX.IM (proving Equity_Index NEVER enters its own fit),
        #    while DCE.p (whose training pool DOES include CFFEX.IF) MUST change!
        s_p = _make_synthetic_series(n=1800, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1101, start_ts=DESIGN_2025_START_TS)
        s_sc = _make_synthetic_series(n=1800, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1102, start_ts=DESIGN_2025_START_TS)
        s_im = _make_synthetic_series(n=1800, tf="60m", code="CFFEX.IM", sector="Equity_Index", seed=1103, start_ts=DESIGN_2025_START_TS)
        s_if_1 = _make_synthetic_series(n=1800, tf="60m", code="CFFEX.IF", sector="Equity_Index", seed=1104, start_ts=DESIGN_2025_START_TS, drift=0.0005, vol=0.005)
        s_if_2 = _make_synthetic_series(n=1800, tf="60m", code="CFFEX.IF", sector="Equity_Index", seed=9999, start_ts=DESIGN_2025_START_TS, drift=-0.0015, vol=0.015)

        loso_1 = run_loso_walk_forward_on_series_dict(
            {"DCE.p": s_p, "INE.sc": s_sc, "CFFEX.IM": s_im, "CFFEX.IF": s_if_1},
            timeframe="60m", include_families=("A", "B"), n_folds=2, backend="logistic",
            block_days=10, n_boot=200, data_cutoff="2025-12-31 23:59:59",
        )
        loso_2 = run_loso_walk_forward_on_series_dict(
            {"DCE.p": s_p, "INE.sc": s_sc, "CFFEX.IM": s_im, "CFFEX.IF": s_if_2},
            timeframe="60m", include_families=("A", "B"), n_folds=2, backend="logistic",
            block_days=10, n_boot=200, data_cutoff="2025-12-31 23:59:59",
        )

        # Audit table proves disjoint train/val sectors on EVERY (fold, held_out_sector)
        self.assertEqual(len(loso_1["loso_fold_sector_audit"]), 6)  # 2 folds x 3 sectors
        sec_map = {"DCE.p": "Oils_Agri", "INE.sc": "Energy_Chem", "CFFEX.IM": "Equity_Index", "CFFEX.IF": "Equity_Index"}
        for row in loso_1["loso_fold_sector_audit"]:
            hs = row["held_out_sector"]
            self.assertTrue(set(row["train_symbols"]).isdisjoint(set(row["val_symbols"])))
            for c_tr in row["train_symbols"]:
                self.assertNotEqual(sec_map[c_tr], hs)
            for c_va in row["val_symbols"]:
                self.assertEqual(sec_map[c_va], hs)

        # Sibling tamper invariance proof: CFFEX.IM LOSO metrics are BIT-IDENTICAL across Run 1 & Run 2!
        im_1 = loso_1["probability_calibration"]["per_symbol"]["CFFEX.IM"]
        im_2 = loso_2["probability_calibration"]["per_symbol"]["CFFEX.IM"]
        self.assertAlmostEqual(im_1["bs_move"], im_2["bs_move"], places=12)
        self.assertAlmostEqual(im_1["bs_dir_given_move"], im_2["bs_dir_given_move"], places=12)
        self.assertAlmostEqual(im_1["net_1t_per_opportunity"], im_2["net_1t_per_opportunity"], places=12)

        # Meanwhile DCE.p (whose training pool includes CFFEX.IF) DOES reflect the changed training data!
        p_1 = loso_1["probability_calibration"]["per_symbol"]["DCE.p"]
        p_2 = loso_2["probability_calibration"]["per_symbol"]["DCE.p"]
        self.assertGreater(abs(p_1["bs_move"] - p_2["bs_move"]) + abs(p_1["bs_dir_given_move"] - p_2["bs_dir_given_move"]), 1e-9)

        self.assertTrue(loso_1["calendar_block_bootstrap"]["valid"])
        self.assertGreaterEqual(loso_1["calendar_block_bootstrap"]["n_blocks"], 2)
        self.assertEqual(set(loso_1["per_sector_loso_summary"].keys()), {"Oils_Agri", "Energy_Chem", "Equity_Index"})
        self.assertGreater(len(loso_1["daily_net_1t_by_day"]), 5)

        # 2) Direct Synchronized Calendar-Block Bootstrap Verification (positive edge over 12x10-day blocks)
        n_cb = 120
        ts_cb_base = (DESIGN_2025_START_TS // (10 * 86400)) * (10 * 86400)
        ts_cb = ts_cb_base + np.arange(n_cb, dtype=np.int64) * 86400
        sig_cb = np.ones(n_cb, dtype=np.int8)
        rl_cb = np.full(n_cb, 0.50, dtype=np.float64)
        rs_cb = np.full(n_cb, -0.50, dtype=np.float64)
        el_cb = np.ones(n_cb, dtype=bool)
        cb_res = synchronized_calendar_block_bootstrap(
            {"A": sig_cb, "B": sig_cb}, {"A": rl_cb, "B": rl_cb}, {"A": rs_cb, "B": rs_cb},
            {"A": ts_cb, "B": ts_cb}, {"A": el_cb, "B": el_cb}, block_days=10, n_boot=300, seed=11,
        )
        self.assertTrue(cb_res["valid"])
        self.assertEqual(cb_res["n_blocks"], 12)
        self.assertAlmostEqual(cb_res["observed_per_trade_net_1t"], 0.50, places=12)
        self.assertGreater(cb_res["per_trade_ci95_low"], 0.40)
        self.assertGreater(cb_res["per_opp_prob_gt_zero"], 0.99)

        # 3) White's Reality Check (Politis-Romano Stationary Bootstrap):
        #    3A) 20 independent 40-trial pure-noise snooping universes:
        #        Naive t-stat (>1.96) suffers massive false positives (>=50%), whereas WRC controls FPR & stays Uniform(0,1)!
        naive_fp = 0
        wrc_fp = 0
        wrc_ps: list[float] = []
        for s_mc in range(20):
            m_mc = np.random.default_rng(700 + s_mc).normal(0.0, 0.25, size=(40, 200))
            r_mc = white_reality_check_stationary_bootstrap(m_mc, avg_block_len=5.0, n_boot=200, seed=42 + s_mc)
            self.assertTrue(r_mc["valid"])
            self.assertEqual(r_mc["n_trials"], 40)
            if r_mc["naive_best_t_stat"] > 1.96:
                naive_fp += 1
            if r_mc["wrc_p_value"] < 0.05:
                wrc_fp += 1
            wrc_ps.append(float(r_mc["wrc_p_value"]))
        self.assertGreaterEqual(naive_fp / 20.0, 0.50)   # Naive snooping fails badly!
        self.assertLessEqual(wrc_fp / 20.0, 0.15)        # WRC controls family-wise error!
        self.assertGreater(float(np.mean(wrc_ps)), 0.30)
        self.assertLess(float(np.mean(wrc_ps)), 0.70)

        #    3B) Inject genuine strong edge (+0.18/day) in trial #17 -> WRC detects exact trial & `p < 0.05`!
        sig_mat = np.random.default_rng(700).normal(0.0, 0.25, size=(40, 200))
        sig_mat[17, :] += 0.18
        wrc_hit = white_reality_check_stationary_bootstrap(sig_mat, avg_block_len=5.0, n_boot=400, seed=42)
        self.assertTrue(wrc_hit["valid"])
        self.assertEqual(wrc_hit["best_trial_idx"], 17)
        self.assertLess(wrc_hit["wrc_p_value"], 0.05)

        # 4) End-to-End Append-Only Trial Ledger & CLI Wiring (`loso_wf` + `pullback_fsm_ablation` on temp MT4 SQLite)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db_p = td_p / "mt4_p1_cli.sqlite3"
            con = sqlite3.connect(db_p)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            # 1,250 H4 (240m) bars in 2023..2024 (~208 days) with rich pullback-reclaim cycles for XAUUSD & OILUSD
            for sym, base_px, seed_s in (("XAUUSD", 2000.0, 1121), ("OILUSD", 75.0, 1122)):
                s_pb = self._make_pullback_trend_series(
                    n=1250, tf="240m", code=sym, seed=seed_s, start_ts=MT4_2023_START_UTC, base_price=base_px
                )
                con.executemany(
                    "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (sym, "H4", int(s_pb.open_ts[i]), float(s_pb.open[i]), float(s_pb.high[i]),
                         float(s_pb.low[i]), float(s_pb.close[i]), 1)
                        for i in range(s_pb.n)
                    ],
                )
            con.commit()
            con.close()

            shared_ledger = td_p / "shared_trials.jsonl"
            # Run CLI 1: pre-fit LOSO-WF (`XAUUSD` MT4_Metal vs `OILUSD` MT4_Energy) with `F1` included
            rc_loso = pipeline_main([
                "--mode", "step_a_2025",
                "--validation-scheme", "loso_wf",
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "XAUUSD,OILUSD",
                "--eval-start-date", "2023-01-01",
                "--eval-end-date", "2024-12-31",
                "--timeframes", "240m",
                "--families", "A,B,F1",
                "--backend", "logistic",
                "--data-cutoff", "2024-12-31 23:59:59",
                "--trial-ledger", str(shared_ledger),
                "--out-dir", str(td_p / "out_loso"),
            ])
            self.assertEqual(rc_loso, 0)

            # Run CLI 2: controlled M0/M1/M2 pullback FSM nested ablation appending to the SAME ledger
            rc_fsm = pipeline_main([
                "--mode", "step_a_2025",
                "--validation-scheme", "pullback_fsm_ablation",
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "XAUUSD,OILUSD",
                "--eval-start-date", "2023-01-01",
                "--eval-end-date", "2024-12-31",
                "--timeframes", "240m",
                "--families", "A,B",
                "--backend", "logistic",
                "--data-cutoff", "2024-12-31 23:59:59",
                "--trial-ledger", str(shared_ledger),
                "--out-dir", str(td_p / "out_fsm"),
            ])
            self.assertEqual(rc_fsm, 0)

            # Verify strictly append-only JSONL ledger has 1 (LOSO) + 3 (M0/M1/M2) = 4 immutable lines
            # across 2 isolated WRC cohorts (`all_eligible_bars` vs `pullback_reclaim`) — NEVER pooled together!
            lines = [ln for ln in shared_ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 4)
            wrc_ledger = evaluate_trial_ledger_wrc(shared_ledger, avg_block_len=5.0, n_boot=200, seed=7)
            self.assertTrue(wrc_ledger["mixed_cohorts_refused"])
            self.assertFalse(wrc_ledger["valid"])
            self.assertEqual(wrc_ledger["n_total_trials"], 4)
            self.assertEqual(wrc_ledger["n_cohorts"], 2)
            by_dom = {v["opportunity_domain"]: v for v in wrc_ledger["by_cohort"].values()}
            self.assertEqual(set(by_dom.keys()), {"all_eligible_bars", "pullback_reclaim"})
            self.assertEqual(by_dom["all_eligible_bars"]["n_trials"], 1)
            self.assertEqual(by_dom["pullback_reclaim"]["n_trials"], 3)
            for dom_res in by_dom.values():
                self.assertTrue(dom_res["valid"])
                self.assertGreaterEqual(dom_res["n_days"], 10)
                self.assertTrue(dom_res["vs_zero"]["valid"])
                self.assertTrue(dom_res["vs_ma60"]["valid"])
                self.assertIsNotNone(dom_res["best_vs_zero_config_sha256"])

    def test_27_v582_fsm_single_reclaim_latch_cohort_wrc_240m_subbar_and_oot_exam(self) -> None:
        """[v5.8.2 Audit Closure]: One-shot F1 reclaim latch, cohort WRC, 240m/domestic 5m sub-bars, fees & dual-market OOT exams."""
        # ------------------------------------------------------------------
        # Assertion A: F1 One-Shot Reclaim Latch (blocks immediate chase + slow-grind multi-fires) & < 1e-12 Mirror
        # ------------------------------------------------------------------
        n_a = 180
        ts_a = DESIGN_2025_START_TS + np.arange(n_a, dtype=np.int64) * 3600
        lc = np.zeros(n_a, dtype=np.float64)
        lo = np.zeros(n_a, dtype=np.float64)
        lh = np.zeros(n_a, dtype=np.float64)
        ll = np.zeros(n_a, dtype=np.float64)

        # Bars 0..119: clean uptrend (+0.004/bar -> sigma ≈ 0.006, MA10-MA20 ≈ 0.020)
        for t in range(120):
            lc[t] = 0.004 * t
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.002

        # Bar 120: pullback dipping below MA20 (`in_pb = True, ordinal = 1, reclaim = 0.0`)
        m20_120 = float(np.mean(lc[101:120]))
        lo[120] = m20_120 + 0.002
        lc[120] = m20_120 - 0.003
        lh[120] = lo[120] + 0.001
        ll[120] = m20_120 - 0.006

        # Bar 121: FIRST green reclaim bar closing above MA20 (low still touches zone -> bars_since_touch=0) -> MUST fire +1.0!
        m20_121 = float(np.mean(lc[102:121]))
        lo[121] = m20_121 - 0.002
        ll[121] = m20_121 - 0.003
        lc[121] = m20_121 + 0.003
        lh[121] = lc[121] + 0.001

        # Bars 122, 123, 124: 3 consecutive green slow-grind bars inside [MA20 + 0.004, MA10 + 0.15σ] (NOT yet detached!)
        # Under v5.8.1 ALL THREE wrongly fired +1.0; under v5.8.2 one-shot latch ALL THREE MUST be 0.0!
        for k_g, t in enumerate((122, 123, 124)):
            m20_t = float(np.mean(lc[t - 19 : t]))
            lo[t] = m20_t + 0.003 + 0.002 * k_g
            lc[t] = lo[t] + 0.003
            ll[t] = lo[t] - 0.0005
            lh[t] = lc[t] + 0.0005

        # Bars 125..135: strong breakout detachment above MA10 + 0.25σ for >=2 bars -> unlocks `in_pb` & re-arms latch!
        base_d = lc[119] + 0.015
        for k_i, t in enumerate(range(125, 136)):
            lc[t] = base_d + 0.005 * k_i
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.0015

        # Bar 136: 2nd independent pullback + same-bar reclaim -> MUST fire ordinal=2 (+0.4) and reclaim=+1.0!
        m20_136 = float(np.mean(lc[117:136]))
        lo[136] = m20_136 - 0.001
        ll[136] = m20_136 - 0.005
        lc[136] = m20_136 + 0.004
        lh[136] = lc[136] + 0.001

        # Bar 137: immediate chase breakout bar right after bar 136 touch (`bars_since_touch=1 < 2`, `c >> MA10+0.5σ`) -> MUST be 0.0!
        m10_137 = float(np.mean(lc[128:137]))
        lo[137] = lc[136] + 0.001
        ll[137] = lo[137]
        lc[137] = m10_137 + 0.012
        lh[137] = lc[137] + 0.002

        for t in range(138, n_a):
            lc[t] = lc[t - 1] + 0.003
            lo[t] = lc[t] - 0.001
            lh[t] = lc[t] + 0.002
            ll[t] = lc[t] - 0.0015

        spec_a = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_a = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "60m", ts_a, 5000.0 * np.exp(lo), 5000.0 * np.exp(lh), 5000.0 * np.exp(ll), 5000.0 * np.exp(lc),
            spec_a, is_24x7=True,
        )
        ff_a = compute_feature_frame(ser_a, include_families=("F1",))
        idx_ord = ff_a.names.index("fsm_pullback_ordinal")
        idx_rec = ff_a.names.index("fsm_reclaim_trigger")

        self.assertAlmostEqual(float(ff_a.values[120, idx_ord]), 0.2, places=12)
        self.assertAlmostEqual(float(ff_a.values[120, idx_rec]), 0.0, places=12)
        self.assertAlmostEqual(float(ff_a.values[121, idx_rec]), 1.0, places=12)  # First reclaim fires!
        # Following 3 slow-grind green bars MUST stay strictly 0.0 (latch locked while ordinal stays 1)!
        for t_g in (122, 123, 124):
            self.assertAlmostEqual(float(ff_a.values[t_g, idx_ord]), 0.2, places=12)
            self.assertAlmostEqual(float(ff_a.values[t_g, idx_rec]), 0.0, places=12)
        # After detachment, 2nd pullback reclaim fires +1.0, and immediate bar-137 chase bar stays strictly 0.0!
        self.assertAlmostEqual(float(ff_a.values[136, idx_ord]), 0.4, places=12)
        self.assertAlmostEqual(float(ff_a.values[136, idx_rec]), 1.0, places=12)
        self.assertAlmostEqual(float(ff_a.values[137, idx_rec]), 0.0, places=12)

        # Exact < 1e-12 P -> P' mirror symmetry preserved with one-shot latch
        o_r, h_r, l_r, c_r = reflect_ohlc_prices(ser_a.open, ser_a.high, ser_a.low, ser_a.close)
        ser_a_r = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts_a, o_r, h_r, l_r, c_r, spec_a, is_24x7=True)
        ff_a_r = compute_feature_frame(ser_a_r, include_families=("F1",))
        fin_a = np.isfinite(ff_a.values) & np.isfinite(ff_a_r.values)
        self.assertLess(float(np.max(np.abs(ff_a_r.values[fin_a] - ff_a.reflect_features()[fin_a]))), 1e-12)

        # ------------------------------------------------------------------
        # Assertion B: Cohort-Isolated WRC Prevents Cross-Domain Mixing & Cross-Span Zero-Fill Dilution
        # ------------------------------------------------------------------
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            lp = td_p / "cohort_ledger.jsonl"
            days_21_22 = [(dt.date(2021, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(100)]
            days_23_24 = [(dt.date(2023, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(100)]

            def _mk_rep(schema: str, sy: int, ey: int, d_map: dict[str, float]) -> dict[str, object]:
                return {
                    "schema": schema,
                    "timeframe": "240m",
                    "train_symbols": ["OILUSD", "XAUUSD"],
                    "train_start_year": sy,
                    "train_end_year": ey,
                    "data_cutoff": "2024-12-31 23:59:59",
                    "barrier": {"name": "sym_1_1"},
                    "include_families": ["A", "B"],
                    "entry_mode": "signal_close",
                    "eval_horizon": 8,
                    "backend": "logistic",
                    "track_a": {"by_horizon": {"8": {"robustness_all": {"all_mean": 0.0}}}},
                    "probability_calibration": {"overall": {}},
                    "daily_net_1t_by_day": d_map,
                    "daily_excess_vs_ma60_by_day": d_map,
                }

            # Cohort 1: all_eligible_bars, 2023-2024 (100 days, mean +0.020 vs +0.010)
            e1 = append_experiment_trial_ledger(
                lp, _mk_rep("self_learner_v5_8_loso_wf_report", 2023, 2024, {d: 0.020 for d in days_23_24}),
                validation_scheme="loso_wf", label="c1_t1",
            )
            append_experiment_trial_ledger(
                lp, _mk_rep("self_learner_v5_8_loso_wf_report", 2023, 2024, {d: 0.010 for d in days_23_24}),
                validation_scheme="loso_wf", label="c1_t2",
            )
            # Cohort 2: pullback_reclaim, 2023-2024 (same 100 days, sparse non-zero reclaim days with higher amplitude)
            pb_map_1 = {d: (0.40 if i % 5 == 0 else 0.0) for i, d in enumerate(days_23_24)}
            pb_map_2 = {d: (0.15 if i % 5 == 0 else 0.0) for i, d in enumerate(days_23_24)}
            e2 = append_experiment_trial_ledger(
                lp, _mk_rep("self_learner_v5_8_pullback_fsm_nested_ablation", 2023, 2024, pb_map_1),
                validation_scheme="pullback_fsm_ablation", label="c2_m2",
            )
            append_experiment_trial_ledger(
                lp, _mk_rep("self_learner_v5_8_pullback_fsm_nested_ablation", 2023, 2024, pb_map_2),
                validation_scheme="pullback_fsm_ablation", label="c2_m0",
            )
            # Cohort 3: all_eligible_bars, 2021-2024 (200 days, mean +0.015)
            e3 = append_experiment_trial_ledger(
                lp, _mk_rep("self_learner_v5_8_loso_wf_report", 2021, 2024, {d: 0.015 for d in (days_21_22 + days_23_24)}),
                validation_scheme="loso_wf", label="c3_4yr",
            )

            wrc_all = evaluate_trial_ledger_wrc(lp, avg_block_len=5.0, n_boot=200, seed=19)
            self.assertTrue(wrc_all["mixed_cohorts_refused"])
            self.assertFalse(wrc_all["valid"])
            self.assertEqual(wrc_all["n_total_trials"], 5)
            self.assertEqual(wrc_all["n_cohorts"], 3)

            ck1, ck2, ck3 = e1["wrc_cohort_key"], e2["wrc_cohort_key"], e3["wrc_cohort_key"]
            self.assertEqual(len({ck1, ck2, ck3}), 3)
            # Cohort 1 MUST keep exact 100 days & exact 0.020 mean (NEVER diluted to 0.010 by 2021-2022 zero-fill!)
            self.assertEqual(wrc_all["by_cohort"][ck1]["n_trials"], 2)
            self.assertEqual(wrc_all["by_cohort"][ck1]["n_days"], 100)
            self.assertAlmostEqual(wrc_all["by_cohort"][ck1]["vs_zero"]["best_trial_mean"], 0.020, places=12)
            # Cohort 2 strictly isolated from Cohort 1
            self.assertEqual(wrc_all["by_cohort"][ck2]["n_trials"], 2)
            self.assertEqual(wrc_all["by_cohort"][ck2]["n_days"], 100)
            self.assertAlmostEqual(wrc_all["by_cohort"][ck2]["vs_zero"]["best_trial_mean"], 0.080, places=12)
            # Cohort 3 keeps exact 200 days & exact 0.015 mean
            self.assertEqual(wrc_all["by_cohort"][ck3]["n_trials"], 1)
            self.assertEqual(wrc_all["by_cohort"][ck3]["n_days"], 200)
            self.assertAlmostEqual(wrc_all["by_cohort"][ck3]["vs_zero"]["best_trial_mean"], 0.015, places=12)

            # Single-cohort direct query works cleanly
            wrc_c1 = evaluate_trial_ledger_wrc(lp, cohort_key=ck1, avg_block_len=5.0, n_boot=200, seed=19)
            self.assertTrue(wrc_c1["valid"])
            self.assertFalse(wrc_c1["mixed_cohorts_refused"])
            self.assertEqual(wrc_c1["n_trials"], 2)

            # ------------------------------------------------------------------
            # Assertion C + Note 5: 240m Step B & Domestic zero_shot_oob 5m Sub-Bar Wiring + Conservative Fee Parity
            # ------------------------------------------------------------------
            # C1) Unified conservative fee check in exit_learner & evaluate_major_break_flat_control
            spec_ov = InstrumentCostSpec("CZCE.AP", "AP", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.2, fee_overnight_ticks=2.0)
            ts_fee = _wts(2025, 3, 10, 9, 0) + np.arange(10, dtype=np.int64) * 3600
            ser_fee = build_ohlc_series_from_arrays(
                "KQ.i@CZCE.AP", "60m", ts_fee,
                np.full(10, 100.0), np.full(10, 100.5), np.full(10, 99.5), np.full(10, 100.0),
                spec_ov, is_24x7=True,
            )
            rec_fee = _simulate_single_trade_exit(
                ser_fee, FrozenEntry(0, 1, 100.0, 90.0, 1.0), mode="wide_trail", trail_k_sigma=20.0, max_hold_bars=3
            )
            exp_cost_1t = spec_ov.conservative_roundtrip_cost_price(slippage_ticks=1.0)
            self.assertAlmostEqual(rec_fee.net_1t_r, -exp_cost_1t / 10.0, places=12)

            # C2 & D2) Synthetic Domestic Split v2 (`2022-2024` -> `2025 OOT-1`) + `240m` 5m sub-bar wiring + 2026 Step B & OOB!
            # Direct `load_guarded_series` upper-bound `eval_end_year=2024` isolation check via mocked `load_bars`
            t_23_start = _wts(2023, 1, 2, 1, 0)
            t_24_end = _wts(2024, 12, 30, 1, 0)
            t_25_bar = _wts(2025, 1, 2, 1, 0)
            fake_raw_bars = [
                {"time": t_23_start + i * 14400, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
                for i in range(40)
            ] + [
                {"time": t_24_end, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0},
                {"time": t_25_bar, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0},
            ]
            with mock.patch("quant_lib.self_learner.data_guard.load_bars", return_value=fake_raw_bars):
                ser_e24 = load_guarded_series(
                    "DCE.p", "240m", allow_2026=False, data_cutoff="2025-12-31 23:59:59",
                    warmup_bars=0, train_start_year=2023, eval_end_year=2024, allow_pre2025_train=True,
                )
            self.assertLess(int(ser_e24.open_ts[-1]), DESIGN_2025_START_TS)

            # Synthetic series factory for mocked domestic CLI (`2022-2024` dev -> `2025 OOT-1` + `2026 Step B` + `CZCE.AP` OOB)
            t22 = _wts(2022, 1, 3, 1, 0)
            t25 = DESIGN_2025_START_TS + 3600
            t26 = DESIGN_2026_START_TS + 3600
            dom_cache: dict[tuple[str, str, int], OHLCVSeries] = {}
            for sym_c, sec_c, sd_c in (("DCE.p", "Oils_Agri", 1201), ("INE.sc", "Energy_Chem", 1202), ("CZCE.AP", "Oils_Agri", 1203)):
                dom_cache[(sym_c, "240m", 2024)] = _make_synthetic_series(n=1200, tf="240m", code=sym_c, sector=sec_c, seed=sd_c, start_ts=t22)
                dom_cache[(sym_c, "5m", 2024)] = _make_synthetic_series(n=300, tf="5m", code=sym_c, sector=sec_c, seed=sd_c + 10, start_ts=t22)
                dom_cache[(sym_c, "240m", 2025)] = _make_synthetic_series(n=950, tf="240m", code=sym_c, sector=sec_c, seed=sd_c + 20, start_ts=t25)
                dom_cache[(sym_c, "5m", 2025)] = _make_synthetic_series(n=300, tf="5m", code=sym_c, sector=sec_c, seed=sd_c + 30, start_ts=t25)
                dom_cache[(sym_c, "240m", 2026)] = _make_synthetic_series(n=950, tf="240m", code=sym_c, sector=sec_c, seed=sd_c + 40, start_ts=t26)
                dom_cache[(sym_c, "5m", 2026)] = _make_synthetic_series(n=300, tf="5m", code=sym_c, sector=sec_c, seed=sd_c + 50, start_ts=t26)

            recorded_loads: list[tuple[str, str, bool, int | None]] = []

            def _mock_load_guarded(symbol: str, timeframe: str, **kwargs: object) -> OHLCVSeries:
                code_n = symbol.replace("KQ.i@", "")
                a26 = bool(kwargs.get("allow_2026", False))
                eey = kwargs.get("eval_end_year")
                recorded_loads.append((code_n, timeframe, a26, int(eey) if eey is not None else None))
                yr_bucket = 2026 if a26 else (2024 if (eey is not None and int(eey) == 2024) else 2025)
                return dom_cache[(code_n, timeframe, yr_bucket)]

            with mock.patch("quant_lib.self_learner.pipeline.load_guarded_series", side_effect=_mock_load_guarded):
                # 1) Domestic Split v2 Step A (`2022-2024`, `--train-end-year 2024`, `240m`)
                out_dom_sa = td_p / "dom_sa_22_24"
                rc_dsa = pipeline_main([
                    "--mode", "step_a_2025",
                    "--train-symbols", "DCE.p,INE.sc",
                    "--train-start-year", "2022",
                    "--train-end-year", "2024",
                    "--allow-pre2025-train",
                    "--timeframes", "240m",
                    "--families", "A,B",
                    "--backend", "logistic",
                    "--data-cutoff", "2024-12-31 23:59:59",
                    "--out-dir", str(out_dom_sa),
                ])
                self.assertEqual(rc_dsa, 0)
                dsa_sum = json.loads((out_dom_sa / "step_a_summary.json").read_text(encoding="utf-8"))
                self.assertEqual(dsa_sum["train_end_year"], 2024)
                mpath_dom24 = Path(dsa_sum["runs"]["240m__sym_1_1"]["frozen_manifest"])
                bnd_dom24, _ = load_verified_frozen_bundle(mpath_dom24)
                self.assertEqual(bnd_dom24.train_end_year, 2024)
                self.assertLess(bnd_dom24.max_train_close_ts, DESIGN_2025_START_TS)

                # 2) Domestic `step_b_oot_frozen --eval-year 2025` (OOT-1) on `240m` + 5m sub-bar check!
                recorded_loads.clear()
                out_dom_25 = td_p / "dom_oot_2025"
                rc_oot25 = pipeline_main([
                    "--mode", "step_b_oot_frozen",
                    "--frozen-manifest", str(mpath_dom24),
                    "--eval-year", "2025",
                    "--n-perms", "10",
                    "--data-cutoff", "2025-12-31 23:59:59",
                    "--out-dir", str(out_dom_25),
                ])
                self.assertEqual(rc_oot25, 0)
                ex25 = json.loads((out_dom_25 / "step_b_2025_240m_sym_1_1_exam.json").read_text(encoding="utf-8"))
                self.assertEqual(ex25["subbar_5m_available_symbols"], 2)
                self.assertTrue(any(tf_l == "5m" and eey_l == 2025 for _, tf_l, _, eey_l in recorded_loads))

                # 3) Domestic `step_b_2026_frozen` on `240m` MUST also load `5m` sub-bars (Defect 3 fix)!
                recorded_loads.clear()
                out_dom_26 = td_p / "dom_oot_2026"
                rc_oot26 = pipeline_main([
                    "--mode", "step_b_2026_frozen",
                    "--frozen-manifest", str(mpath_dom24),
                    "--n-perms", "10",
                    "--data-cutoff", "2026-12-03 15:00:00",
                    "--out-dir", str(out_dom_26),
                ])
                self.assertEqual(rc_oot26, 0)
                ex26 = json.loads((out_dom_26 / "step_b_2026_240m_sym_1_1_exam.json").read_text(encoding="utf-8"))
                self.assertEqual(ex26["subbar_5m_available_symbols"], 2)
                self.assertTrue(any(tf_l == "5m" and a26_l for _, tf_l, a26_l, _ in recorded_loads))

                # 4) Domestic `zero_shot_oob --eval-symbols CZCE.AP` on `240m` MUST load `5m` sub-bars (Defect 3 fix)!
                recorded_loads.clear()
                out_dom_oob = td_p / "dom_oob_ap"
                rc_oob = pipeline_main([
                    "--mode", "zero_shot_oob",
                    "--frozen-manifest", str(mpath_dom24),
                    "--eval-symbols", "CZCE.AP",
                    "--n-perms", "10",
                    "--data-cutoff", "2025-12-31 23:59:59",
                    "--out-dir", str(out_dom_oob),
                ])
                self.assertEqual(rc_oob, 0)
                exoob = json.loads((out_dom_oob / "zero_shot_oob_240m_logistic_exam.json").read_text(encoding="utf-8"))
                self.assertEqual(exoob["subbar_5m_available_symbols"], 1)
                self.assertTrue(any(sym_l == "CZCE.AP" and tf_l == "5m" for sym_l, tf_l, _, _ in recorded_loads))

                # 5) Negative guard: trying `--eval-year 2025` with a `train_end_year=2025` frozen bundle MUST raise!
                out_dom_sa25 = td_p / "dom_sa_25"
                rc_dsa25 = pipeline_main([
                    "--mode", "step_a_2025",
                    "--train-symbols", "DCE.p,INE.sc",
                    "--train-start-year", "2025",
                    "--timeframes", "240m",
                    "--families", "A,B",
                    "--backend", "logistic",
                    "--data-cutoff", "2025-12-31 23:59:59",
                    "--out-dir", str(out_dom_sa25),
                ])
                self.assertEqual(rc_dsa25, 0)
                mpath_dom25 = Path(
                    json.loads((out_dom_sa25 / "step_a_summary.json").read_text(encoding="utf-8"))["runs"]["240m__sym_1_1"]["frozen_manifest"]
                )
                with self.assertRaises(DataBoundaryViolation):
                    pipeline_main([
                        "--mode", "step_b_oot_frozen",
                        "--frozen-manifest", str(mpath_dom25),
                        "--eval-year", "2025",
                        "--n-perms", "10",
                        "--data-cutoff", "2025-12-31 23:59:59",
                        "--out-dir", str(td_p / "bad_oot_25"),
                    ])

            # ------------------------------------------------------------------
            # Assertion D1: MT4 `2021-2024` Frozen Bundle -> Same-Universe `2025 H1 (C2)` OOT Exam + Overlap Block!
            # ------------------------------------------------------------------
            db_p = td_p / "mt4_oot_v582.sqlite3"
            con = sqlite3.connect(db_p)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            # 1,200 H4 bars in 2021-2024 (train) + 1,000 H4 bars in 2025 H1 (C2 exam) + 300 M5 bars in 2025 H1
            ts_mt4_tr = MT4_2023_START_UTC + np.arange(1200, dtype=np.int64) * 14400
            ts_mt4_c2 = MT4_2025_START_UTC + np.arange(950, dtype=np.int64) * 14400
            ts_mt4_all = np.concatenate([ts_mt4_tr, ts_mt4_c2])
            for sym, base_px, seed_s in (("XAUUSD", 2000.0, 1251), ("OILUSD", 75.0, 1252)):
                s_h4 = _make_synthetic_series(n=ts_mt4_all.size, tf="240m", code=sym, seed=seed_s, base_price=base_px)
                con.executemany(
                    "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (sym, "H4", int(ts_mt4_all[i]), float(s_h4.open[i]), float(s_h4.high[i]),
                         float(s_h4.low[i]), float(s_h4.close[i]), 1)
                        for i in range(ts_mt4_all.size)
                    ],
                )
                s_m5 = _make_synthetic_series(n=250, tf="5m", code=sym, seed=seed_s + 5, start_ts=MT4_2025_START_UTC, base_price=base_px)
                con.executemany(
                    "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (sym, "M5", int(s_m5.open_ts[i]), float(s_m5.open[i]), float(s_m5.high[i]),
                         float(s_m5.low[i]), float(s_m5.close[i]), 1)
                        for i in range(s_m5.n)
                    ],
                )
            con.commit()
            con.close()

            out_mt4_tr = td_p / "mt4_tr_21_24"
            rc_mtr = pipeline_main([
                "--mode", "step_a_2025",
                "--mt4-sqlite", str(db_p),
                "--mt4-symbols", "XAUUSD,OILUSD",
                "--eval-start-date", "2021-01-01",
                "--eval-end-date", "2024-12-31",
                "--timeframes", "240m",
                "--families", "A,B",
                "--backend", "logistic",
                "--data-cutoff", "2024-12-31 23:59:59",
                "--out-dir", str(out_mt4_tr),
            ])
            self.assertEqual(rc_mtr, 0)
            mpath_mt4 = Path(
                json.loads((out_mt4_tr / "step_a_summary.json").read_text(encoding="utf-8"))["runs"]["240m__sym_1_1"]["frozen_manifest"]
            )
            bnd_m, _ = load_verified_frozen_bundle(mpath_mt4)
            self.assertEqual(bnd_m.train_end_year, 2024)
            self.assertGreater(bnd_m.max_train_close_ts, 0)
            self.assertLessEqual(bnd_m.max_train_close_ts, MT4_2025_START_UTC)

            # Same-universe MT4 C2 (2025 H1) OOT exam passes AND mounts 5m sub-bars!
            out_mt4_c2 = td_p / "mt4_oot_c2"
            rc_mc2 = pipeline_main([
                "--mode", "step_b_oot_frozen",
                "--frozen-manifest", str(mpath_mt4),
                "--mt4-sqlite", str(db_p),
                "--eval-start-date", "2025-01-01",
                "--eval-end-date", "2025-06-30",
                "--n-perms", "10",
                "--data-cutoff", "2025-06-30 23:59:59",
                "--out-dir", str(out_mt4_c2),
            ])
            self.assertEqual(rc_mc2, 0)
            ex_mc2 = json.loads((out_mt4_c2 / "step_b_oot_mt4_240m_sym_1_1_exam.json").read_text(encoding="utf-8"))
            self.assertEqual(ex_mc2["eval_symbols"], ["OILUSD", "XAUUSD"])
            self.assertEqual(ex_mc2["eval_window_mode"], "mt4_24x7")
            self.assertEqual(ex_mc2["subbar_5m_available_symbols"], 2)

            # Negative guard: overlapping eval-start-date `2023-06-01` (< max_train_close_ts) MUST raise DataBoundaryViolation!
            with self.assertRaises(DataBoundaryViolation):
                pipeline_main([
                    "--mode", "step_b_oot_frozen",
                    "--frozen-manifest", str(mpath_mt4),
                    "--mt4-sqlite", str(db_p),
                    "--eval-start-date", "2023-06-01",
                    "--eval-end-date", "2025-06-30",
                    "--n-perms", "10",
                    "--data-cutoff", "2025-06-30 23:59:59",
                    "--out-dir", str(td_p / "mt4_bad_overlap"),
                ])

    def test_28_missing_subbar_never_flips_sl_to_clean_tp(self) -> None:
        """[v5.8.3 Patch 1A]: Deleting SL sub-bar on 30m dual-touch bar MUST degrade to ambiguous SL (-1), NEVER clean TP (+1)."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        n = 10
        ts = t0 + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0)
        h = np.full(n, 101.0)
        l = np.full(n, 99.0)
        c = np.full(n, 100.0)
        # Parent bar 1 (09:30..10:00) is a dual-touch bar around entry=100, sigma=0.05 (TP=105.13, SL=95.12):
        # true path drops to 94.0 FIRST (SL!), then rallies to 106.0 (TP).
        o[1], h[1], l[1], c[1] = 100.0, 106.0, 94.0, 105.5
        ser30 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec, is_24x7=True)

        # Complete 6-bar 5m sub-series for bar 1: sub-bar 0 hits SL (94.0), sub-bars 1..5 rally to TP (106.0)
        sub_ts_full = ts[1] + np.arange(6, dtype=np.int64) * 300
        sub_o_full = np.array([100.0, 96.0, 99.0, 102.0, 105.0, 105.5])
        sub_h_full = np.array([100.5, 99.5, 102.5, 105.2, 106.0, 106.0])
        sub_l_full = np.array([94.0, 95.5, 98.5, 101.5, 104.5, 105.0])
        sub_c_full = np.array([96.0, 99.0, 102.0, 105.0, 105.5, 105.5])
        ser5_full = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "5m", sub_ts_full, sub_o_full, sub_h_full, sub_l_full, sub_c_full, spec, is_24x7=True
        )
        tp_p = float(100.0 * np.exp(0.05))
        sl_p = float(100.0 * np.exp(-0.05))

        # Complete sub-bars resolve cleanly to SL (-1)
        rc_full, cl_full, _, _, _ = _resolve_dual_touch_subbar(
            ser5_full, int(ts[1]), int(ser30.close_ts[1]), 1, tp_p, sl_p, parent_high=106.0, parent_low=94.0
        )
        self.assertEqual(rc_full, -1)
        self.assertTrue(cl_full)

        # Case 1: Delete sub-bar 0 (the SL bar!) -> remaining 5 sub-bars ONLY show TP hit!
        ser5_miss0 = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "5m", sub_ts_full[1:], sub_o_full[1:], sub_h_full[1:], sub_l_full[1:], sub_c_full[1:], spec, is_24x7=True
        )
        rc_m0, cl_m0, _, _, _ = _resolve_dual_touch_subbar(
            ser5_miss0, int(ts[1]), int(ser30.close_ts[1]), 1, tp_p, sl_p, parent_high=106.0, parent_low=94.0
        )
        self.assertFalse(cl_m0)
        self.assertEqual(rc_m0, -1)

        out_m0 = compute_barrier_outcomes(
            ser30, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, sub_series=ser5_miss0
        )
        self.assertTrue(bool(out_m0.ambiguous_touch[0]))
        self.assertFalse(bool(out_m0.subbar_resolved[0]))
        self.assertEqual(int(out_m0.event_code[0]), -1)
        self.assertEqual(int(out_m0.optimistic_code[0]), 1)

        # Case 2: Keep sub-bar 0 aligned (quiet), delete sub-bar 2 (internal gap > 300s) -> MUST ALSO reject!
        keep_gap = np.array([0, 1, 3, 4, 5])
        ser5_gap = build_ohlc_series_from_arrays(
            "KQ.i@DCE.p", "5m", sub_ts_full[keep_gap], sub_o_full[keep_gap],
            sub_h_full[keep_gap], sub_l_full[keep_gap], sub_c_full[keep_gap], spec, is_24x7=True
        )
        _, cl_gap, _, _, _ = _resolve_dual_touch_subbar(
            ser5_gap, int(ts[1]), int(ser30.close_ts[1]), 1, tp_p, sl_p, parent_high=106.0, parent_low=94.0
        )
        self.assertFalse(cl_gap)

    def test_29_d75_major_break_preserves_already_exited_trades(self) -> None:
        """[v5.8.3 Patch 1B]: Trade exited at 11:00 keeps TP return under D-75 break control while fold purge keeps full `outcome_end_ts`."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        # 15m domestic bars: 10:30 (closes 10:45), 10:45 (closes 11:00 -> TP!), 11:00 (11:15), 11:15 (11:30 crash to 95!),
        # followed by 12 afternoon bars (13:30..15:00 + next day) so `outcome_end_ts > 11:30`.
        ts_morn = [
            _wts(2025, 3, 10, 10, 30),  # bar 0: close 10:45 (entry long at 100.0)
            _wts(2025, 3, 10, 10, 45),  # bar 1: close 11:00 (hits TP 102.02 cleanly!)
            _wts(2025, 3, 10, 11, 0),   # bar 2: close 11:15
            _wts(2025, 3, 10, 11, 15),  # bar 3: close 11:30 (lunch break — crashes to 95.0!)
        ]
        ts_aft = [_wts(2025, 3, 10, 13, 30) + k * 900 for k in range(6)] + [
            _wts(2025, 3, 10, 21, 0) + k * 900 for k in range(8)
        ]
        ts_all = np.array(ts_morn + ts_aft, dtype=np.int64)
        n = ts_all.size
        o = np.full(n, 100.0)
        h = np.full(n, 100.5)
        l = np.full(n, 99.5)
        c = np.full(n, 100.0)
        # Bar 1 (10:45..11:00) rallies cleanly past TP (~102.02)
        h[1], c[1] = 104.0, 103.5
        # Bar 3 (11:15..11:30) crashes to 95.0 right at lunch close!
        o[3], h[3], l[3], c[3] = 100.0, 100.0, 94.5, 95.0
        ser = build_ohlc_series_from_arrays("KQ.i@DCE.p", "15m", ts_all, o, h, l, c, spec, is_24x7=False)

        out = compute_barrier_outcomes(
            ser, np.full(n, 0.02), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12, horizons=(3, 5, 8, 12)
        )
        t_1100 = _wts(2025, 3, 10, 11, 0)
        t_1130 = _wts(2025, 3, 10, 11, 30)
        self.assertEqual(int(out.event_code[0]), 1)
        self.assertEqual(int(out.actual_exit_ts[0]), t_1100)
        self.assertGreater(int(out.outcome_end_ts[0]), t_1130)  # Fold purge still spans full max_horizon!

        ctrl = evaluate_major_break_flat_control(ser, out, min_bars_before_break=1, is_24x7=False)
        # Already exited at 11:00 <= 11:30 -> MUST NOT be force-flattened or overwritten by 11:30 crash (95.0)!
        self.assertFalse(bool(ctrl["forced_flat_mask"][0]))
        self.assertAlmostEqual(float(ctrl["net_ret_1t_sigma"][0]), float(out.net_ret_1t_sigma[0]), places=12)
        self.assertGreater(float(ctrl["net_ret_1t_sigma"][0]), 0.0)

        # Verify fold purge at 11:30 boundary STILL excludes bar 0 via `outcome_end_ts`!
        from quant_lib.self_learner.data_guard import CalendarFold
        fold = CalendarFold(0, int(ser.close_ts[0]), t_1130, t_1130, int(ser.close_ts[-1]) + 1, embargo_sec=0)
        tm, _ = build_fold_masks(ser.close_ts, out.outcome_end_ts, fold)
        self.assertFalse(bool(tm[0]))

    def test_30_asymmetric_barrier_vol_baseline_brier_alignment(self) -> None:
        """[v5.8.3 Patch 2A/2B]: Asymmetric 1.5:0.75 VolatilityOnlyBaseline matches one-sided Brier rate; 3-class timeout envelope >= 6."""
        s_rw = {
            "DCE.p": _make_synthetic_series(n=1400, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1301, drift=0.0, vol=0.006),
            "INE.sc": _make_synthetic_series(n=1400, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1302, drift=0.0, vol=0.006),
        }
        rep, _ = run_step_a_2025_on_series_dict(
            s_rw,
            timeframe="60m",
            barrier=BARRIER_CLEAN_15_075,
            include_families=("A", "B"),
            eval_horizon=8,
            n_folds=2,
            backend="logistic",
            data_cutoff="2025-12-31 23:59:59",
        )
        ov = rep["probability_calibration"]["overall"]
        self.assertIsNotNone(ov["bs_move_vol_baseline"])
        self.assertIsNotNone(ov["delta_bs_move_vs_vol_baseline"])
        # Under zero-drift random walk, aligned one-sided vol baseline MUST match main model move Brier within < 0.02!
        self.assertLess(abs(float(ov["delta_bs_move_vs_vol_baseline"])), 0.02)

        # Patch 2B: FixedHorizonThreeClassModel preserves large limit-lock timeout tail losses (NOT clipped to -1.0!)
        rng = np.random.default_rng(1303)
        X_3c = rng.normal(0.0, 1.0, size=(300, 2))
        par_3c = np.array([1, -1], dtype=np.int8)
        lc_3c = np.zeros(300, dtype=np.int8)
        sc_3c = np.zeros(300, dtype=np.int8)
        lc_3c[:30] = 1; lc_3c[30:60] = -1
        sc_3c[:30] = 1; sc_3c[30:60] = -1
        lgr_3c = np.full(300, -4.5, dtype=np.float64)
        sgr_3c = np.full(300, -4.5, dtype=np.float64)
        lgr_3c[:30] = 1.0; lgr_3c[30:60] = -1.0
        sgr_3c[:30] = 1.0; sgr_3c[30:60] = -1.0
        m3c = FixedHorizonThreeClassModel(l2_reg=5.0).fit_mirrored(
            X_3c, par_3c, lc_3c, sc_3c, long_gross_h=lgr_3c, short_gross_h=sgr_3c
        )
        self.assertGreaterEqual(m3c.timeout_clip_bound_, 6.0)
        ed_3c = m3c.predict_net_edge(X_3c[:20], tp_mult=1.0, sl_mult=1.0, cost_sigma=0.0)
        # 80% timeout at -4.5σ -> true edge ≈ -3.6σ (old clip [-1, +1] wrongly gave ~ -0.8σ!)
        self.assertLess(float(np.mean(ed_3c)), -2.5)

    def test_31_direct_api_close_ts_cutoff_and_symbol_alias_lock(self) -> None:
        """[v5.8.3 Patch 3A/3B/3C]: Direct API physical close_ts cutoff invariance, alias ban, initial tick & forward_xray fill_ts/cutoff."""
        # 1) Direct API physical close_ts <= data_cutoff slicing invariance across Step A, Step B, and Zero-Shot OOB
        base_p = _make_synthetic_series(n=1000, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1311, start_ts=DESIGN_2025_START_TS)
        base_sc = _make_synthetic_series(n=1000, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1312, start_ts=DESIGN_2025_START_TS)
        # Cut strictly at bar 950's close_ts (so bars 951..999 are post-cutoff!)
        cut_ts = int(base_p.close_ts[950])
        cut_iso = dt.datetime.fromtimestamp(cut_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        def _slice_clean(s: OHLCVSeries, k_end: int) -> OHLCVSeries:
            return build_ohlc_series_from_arrays(
                s.symbol, s.timeframe, s.open_ts[:k_end], s.open[:k_end], s.high[:k_end], s.low[:k_end], s.close[:k_end],
                s.cost_spec, is_24x7=True,
            )

        def _append_wild(s: OHLCVSeries, k_end: int) -> OHLCVSeries:
            o = s.open.copy(); h = s.high.copy(); l = s.low.copy(); c = s.close.copy()
            # Wild +50% / -40% post-cutoff shock bars after k_end!
            o[k_end:] *= 1.5; h[k_end:] *= 1.8; l[k_end:] *= 0.6; c[k_end:] *= 1.4
            return build_ohlc_series_from_arrays(
                s.symbol, s.timeframe, s.open_ts, o, h, l, c, s.cost_spec, is_24x7=True,
            )

        s_clean = {"DCE.p": _slice_clean(base_p, 951), "INE.sc": _slice_clean(base_sc, 951)}
        s_wild = {"DCE.p": _append_wild(base_p, 951), "INE.sc": _append_wild(base_sc, 951)}

        rep1, bnd1 = run_step_a_2025_on_series_dict(
            s_clean, timeframe="60m", include_families=("A", "B"), n_folds=2, backend="logistic", data_cutoff=cut_iso
        )
        rep2, bnd2 = run_step_a_2025_on_series_dict(
            s_wild, timeframe="60m", include_families=("A", "B"), n_folds=2, backend="logistic", data_cutoff=cut_iso
        )
        self.assertEqual(rep1["max_train_close_ts"], rep2["max_train_close_ts"])
        self.assertLessEqual(rep2["max_train_close_ts"], cut_ts)
        self.assertLess(abs(bnd1.tau_abs_a - bnd2.tau_abs_a), 1e-12)
        self.assertLess(
            abs(rep1["probability_calibration"]["overall"]["bs_move"] - rep2["probability_calibration"]["overall"]["bs_move"]),
            1e-12,
        )

        # Symbol alias bypass (`KQ.i@DCE.p` when bundle trained on `DCE.p`) MUST raise DataBoundaryViolation!
        with self.assertRaises(DataBoundaryViolation):
            run_zero_shot_oob_on_series_dict(bnd1, {"KQ.i@DCE.p": s_clean["DCE.p"]}, n_perms=10)

        # Same physical cutoff invariance on Zero-Shot OOB (`CZCE.AP`) and Step B (`2026`)
        oob_ap = _make_synthetic_series(n=1000, tf="60m", code="CZCE.AP", sector="Oils_Agri", seed=1313, start_ts=DESIGN_2025_START_TS)
        oob1 = run_zero_shot_oob_on_series_dict(bnd1, {"CZCE.AP": _slice_clean(oob_ap, 951)}, n_perms=10, data_cutoff=cut_iso)
        oob2 = run_zero_shot_oob_on_series_dict(bnd1, {"CZCE.AP": _append_wild(oob_ap, 951)}, n_perms=10, data_cutoff=cut_iso)
        self.assertLess(
            abs(oob1["probability_calibration"]["overall"]["bs_move"] - oob2["probability_calibration"]["overall"]["bs_move"]),
            1e-12,
        )
        self.assertLess(
            abs(oob1["probability_calibration"]["overall"]["net_1t_per_opportunity"] - oob2["probability_calibration"]["overall"]["net_1t_per_opportunity"]),
            1e-12,
        )

        s26_p = _make_synthetic_series(n=1000, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1314, start_ts=DESIGN_2026_START_TS)
        s26_sc = _make_synthetic_series(n=1000, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1315, start_ts=DESIGN_2026_START_TS)
        cut26_ts = int(s26_p.close_ts[950])
        cut26_iso = dt.datetime.fromtimestamp(cut26_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        sb1 = run_step_b_2026_on_series_dict(
            bnd1, {"DCE.p": _slice_clean(s26_p, 951), "INE.sc": _slice_clean(s26_sc, 951)}, n_perms=10, data_cutoff=cut26_iso
        )
        sb2 = run_step_b_2026_on_series_dict(
            bnd1, {"DCE.p": _append_wild(s26_p, 951), "INE.sc": _append_wild(s26_sc, 951)}, n_perms=10, data_cutoff=cut26_iso
        )
        self.assertLess(
            abs(sb1["probability_calibration"]["overall"]["net_1t_per_opportunity"] - sb2["probability_calibration"]["overall"]["net_1t_per_opportunity"]),
            1e-12,
        )

        # 2) Patch 3A: External CSV initial-only tick inference (10x future price jump never alters initial tick) + close_ts cutoff
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            t0_e = _wts(2025, 1, 2, 0, 0)
            p_csv_1 = td_p / "FOO_60m.csv"
            p_csv_2 = td_p / "FOO2_60m.csv"
            for fp, tail_mult in ((p_csv_1, 1.0), (p_csv_2, 100.0)):
                with fp.open("w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(["time", "open", "high", "low", "close"])
                    for k in range(30):
                        px = 10.0 if k < 10 else 10.0 * tail_mult
                        w.writerow([t0_e + k * 3600, px, px + 0.1, px - 0.1, px])
            # Cutoff at bar 15 open + 1800s -> bar 15 closes at open+3600 > cutoff, so last closed bar is bar 14!
            cut_e = t0_e + 15 * 3600 + 1800
            se1 = load_external_ohlc_series(p_csv_1, "FOO", "60m", eval_start_ts=t0_e + 5 * 3600, eval_end_ts=cut_e, warmup_bars=5)
            se2 = load_external_ohlc_series(p_csv_2, "FOO2", "60m", eval_start_ts=t0_e + 5 * 3600, eval_end_ts=cut_e, warmup_bars=5)
            self.assertTrue(se1.cost_spec.is_heuristic_cost)
            self.assertEqual(se1.cost_spec.tick, se2.cost_spec.tick)  # Initial-only tick invariant to 100x tail jump!
            self.assertLessEqual(int(se1.close_ts[-1]), cut_e)
            self.assertEqual(int(se1.open_ts[-1]), t0_e + 14 * 3600)

        # 3) Patch 3C: forward_xray `fill_ts` excursion anchor & `exit_ts > cutoff_ts` isolation in `open_at_cutoff`
        ser_fx = _make_synthetic_series(n=120, tf="60m", code="DCE.p", seed=1316, start_ts=DESIGN_2025_START_TS)
        # Crash right on bar 61 (between signal_ts=bar 60 and fill_ts=bar 61!) -> starting after fill_ts skips bar 61 pre-fill dip!
        o_fx, h_fx, l_fx, c_fx = ser_fx.open.copy(), ser_fx.high.copy(), ser_fx.low.copy(), ser_fx.close.copy()
        l_fx[61] = c_fx[60] * 0.85
        ser_fx2 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ser_fx.open_ts, o_fx, h_fx, l_fx, c_fx, ser_fx.cost_spec, is_24x7=True)
        tr_closed = ForwardTradeInput(
            trade_id="t_closed", strategy_id="s1", symbol="DCE.p", timeframe="60m", direction=1,
            signal_ts=int(ser_fx2.open_ts[60]), fill_ts=int(ser_fx2.open_ts[61]), exit_ts=int(ser_fx2.open_ts[65]),
            entry_price=float(c_fx[61]), initial_stop=float(c_fx[61] * 0.98), realized_r=1.0, is_forward=True, status="closed",
        )
        tr_post_cut = ForwardTradeInput(
            trade_id="t_post", strategy_id="s1", symbol="DCE.p", timeframe="60m", direction=1,
            signal_ts=int(ser_fx2.open_ts[60]), fill_ts=int(ser_fx2.open_ts[61]), exit_ts=int(ser_fx2.open_ts[80]),
            entry_price=float(c_fx[61]), initial_stop=float(c_fx[61] * 0.98), realized_r=5.0, is_forward=True, status="closed",
        )
        fx_rep = analyze_forward_trades_on_series(
            [tr_closed, tr_post_cut],
            lambda code, tf: ser_fx2,
            min_freeze_ts=DESIGN_2025_START_TS,
            cutoff_ts=int(ser_fx2.open_ts[70]),
            include_trade_details=True,
        )
        self.assertEqual(fx_rep["analyzed_count"], 1)
        self.assertEqual(fx_rep["open_at_cutoff"]["count"], 1)
        self.assertEqual(fx_rep["open_at_cutoff"]["trade_ids"], ["t_post"])
        self.assertAlmostEqual(fx_rep["realized_total_r"], 1.0, places=12)
        self.assertEqual(fx_rep["trade_details"][0]["matched_bar_idx"], 61)  # Anchored on fill_ts=bar 61, NOT signal_ts=60!

    def test_32_within_symbol_vol_matching_ex_top2_and_two_col_spearman(self) -> None:
        """[v5.8.3 Patch 4A/2C]: Within-(symbol, tertile) vol pairing, ex_top2_mean=None for <3 symbols, & 2-col E3,E4 Spearman."""
        # 1) Symbol A has ONLY model trades (+1.0), Symbol B has ONLY baseline trades (+0.3) -> ZERO matched pairs!
        n_sym = 120
        vp = np.concatenate([np.linspace(0.05, 0.95, n_sym), np.linspace(0.05, 0.95, n_sym)])
        sym_codes = np.array(["SYM_A"] * n_sym + ["SYM_B"] * n_sym, dtype=object)
        m_sig = np.concatenate([np.ones(n_sym, dtype=np.int8), np.zeros(n_sym, dtype=np.int8)])
        b_sig = np.concatenate([np.zeros(n_sym, dtype=np.int8), np.ones(n_sym, dtype=np.int8)])
        rl = np.concatenate([np.full(n_sym, 1.0), np.full(n_sym, 0.3)])
        rs = -rl
        elig = np.ones(2 * n_sym, dtype=bool)

        audit = evaluate_matched_volatility_stratification(
            vp, m_sig, b_sig, rl, rs, elig, symbol_codes=sym_codes
        )
        self.assertAlmostEqual(audit.mh_pooled_excess_net_1t, 0.0, places=12)
        self.assertFalse(audit.comparable)
        self.assertFalse(audit.all_main_strata_pass)

        # 2) `ex_top2_mean` MUST be None when < 3 active symbols (e.g. MT4 2-symbol pool), and valid for >= 3 symbols!
        rob2 = summarize_cross_symbol_robustness(
            {"XAUUSD": 0.12, "OILUSD": 0.08}, {"XAUUSD": "MT4_Metal", "OILUSD": "MT4_Energy"}
        )
        self.assertIsNone(rob2["ex_top2_mean"])
        rob3 = summarize_cross_symbol_robustness(
            {"A": 0.10, "B": 0.20, "C": 0.30}, {"A": "S1", "B": "S2", "C": "S3"}
        )
        self.assertAlmostEqual(float(rob3["ex_top2_mean"]), 0.10, places=12)

        # 3) 2-column feature subset `("E3", "E4")` runs full Step A without `spearmanr` scalar / `squareform` crash!
        s_e34 = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1321, start_ts=DESIGN_2025_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1322, start_ts=DESIGN_2025_START_TS),
        }
        rep_e34, _ = run_step_a_2025_on_series_dict(
            s_e34, timeframe="60m", include_families=("E3", "E4"), n_folds=2, backend="logistic", data_cutoff="2025-12-31 23:59:59"
        )
        self.assertGreaterEqual(len(rep_e34["frozen_kept_features"]), 1)

    def test_33_eof_limit_lock_unsettled_and_three_denominator_dual_exec_scorecard(self) -> None:
        """[v5.8.3 Patch 1C/4B/4C]: EOF limit-lock unsettled isolation + 3-denominator scorecard & dual signal_close/next_open."""
        # 1) EOF Continuous Adverse Limit-Down Lock Isolation (labels.py + build_candidate_scorecard + exit_learner.py)
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        t0 = _wts(2025, 3, 10, 9, 0)
        n = 20
        ts = t0 + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0); h = np.full(n, 100.5); l = np.full(n, 99.5); c = np.full(n, 100.0)
        # Bar 2 hits TP cleanly for trade entering at bar 0 (`h[2] = 107.0`)
        h[2], c[2] = 107.0, 106.0
        o[3:14], h[3:14], l[3:14], c[3:14] = 100.0, 100.5, 99.5, 100.0
        # Bars 14..19 (through EOF!) lock continuously limit-DOWN at 92.0 (-8% from 100.0)!
        o[14:], h[14:], l[14:], c[14:] = 92.0, 92.0, 92.0, 92.0
        ser = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec, is_24x7=True)
        self.assertTrue(bool(np.all(ser.limit_lock_dir[14:] == -1)))

        out_l = compute_barrier_outcomes(ser, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(3, 6))
        out_s = compute_barrier_outcomes(ser, np.full(n, 0.05), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=6, horizons=(3, 6))
        # Bar 0 settled cleanly at bar 2 TP (+1); bar 10 entered normally at 100, trapped by bars 14..19 EOF limit-down!
        self.assertTrue(bool(out_l.outcome_matured[0]))
        self.assertFalse(bool(out_l.unsettled_at_cutoff[0]))
        self.assertTrue(bool(out_l.order_filled[10]))
        self.assertTrue(bool(out_l.unsettled_at_cutoff[10]))
        self.assertFalse(bool(out_l.outcome_matured[10]))
        self.assertTrue(bool(out_l.fillable[10]))
        self.assertLess(float(out_l.unsettled_mtm_net_1t_sigma[10]), 0.0)

        sig_raw = np.zeros(n, dtype=np.int8)
        sig_raw[0] = 1   # settles at TP (+1)
        sig_raw[10] = 1  # trapped in EOF limit-down -> unsettled_at_cutoff!
        elig = np.zeros(n, dtype=bool)
        elig[:14] = True
        sc = build_candidate_scorecard(
            {"DCE.p": sig_raw}, {"DCE.p": out_l}, {"DCE.p": out_s}, {"DCE.p": ser}, {"DCE.p": elig},
            horizon=6, entry_mode="signal_close",
        )
        self.assertEqual(sc["intended_events"]["n_intended_events"], 2)
        self.assertEqual(sc["intended_events"]["n_filled_events"], 2)
        self.assertEqual(sc["intended_events"]["n_unsettled_at_cutoff"], 1)
        self.assertLess(sc["intended_events"]["unsettled_mtm_net_1t_sum"], 0.0)
        # Matured win rate strictly excludes the unsettled EOF trade (only bar 0 TP counted -> 100%, n=1)!
        self.assertEqual(sc["matured_filled_events"]["n_matured_filled_events"], 1)
        self.assertAlmostEqual(sc["matured_filled_events"]["net_win_rate_1t"], 1.0, places=12)

        # exit_learner EOF limit-lock isolation
        rec_settled = _simulate_single_trade_exit(ser, FrozenEntry(0, 1, 100.0, 95.0, 5.0), mode="fixed_horizon", fixed_tp_r=1.0, max_hold_bars=6)
        rec_eof = _simulate_single_trade_exit(ser, FrozenEntry(10, 1, 100.0, 95.0, 5.0), mode="fixed_horizon", max_hold_bars=6)
        self.assertEqual(rec_eof.exit_reason, "unsettled_limit_lock_eof")
        esum = summarize_exit_records("eof_test", [rec_settled, rec_eof])
        self.assertEqual(esum.n_trades, 1)
        self.assertEqual(esum.n_censored_or_unsettled, 1)
        self.assertLess(esum.unsettled_mtm_total_net_1t_r, 0.0)

        # 2) End-to-end Step A, Zero-Shot OOB, and Step B emit 3-denom `candidate_scorecard` & dual `execution_sensitivity`
        s25 = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1331, start_ts=DESIGN_2025_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1332, start_ts=DESIGN_2025_START_TS),
        }
        rep_a, bnd_a = run_step_a_2025_on_series_dict(
            s25, timeframe="60m", include_families=("A", "B"), entry_mode="signal_close", n_folds=2, backend="logistic", data_cutoff="2025-12-31 23:59:59"
        )
        s_oob = {"CZCE.AP": _make_synthetic_series(n=950, tf="60m", code="CZCE.AP", sector="Oils_Agri", seed=1333, start_ts=DESIGN_2025_START_TS)}
        rep_oob = run_zero_shot_oob_on_series_dict(bnd_a, s_oob, n_perms=10, data_cutoff="2025-12-31 23:59:59")
        s26 = {
            "DCE.p": _make_synthetic_series(n=950, tf="60m", code="DCE.p", sector="Oils_Agri", seed=1334, start_ts=DESIGN_2026_START_TS),
            "INE.sc": _make_synthetic_series(n=950, tf="60m", code="INE.sc", sector="Energy_Chem", seed=1335, start_ts=DESIGN_2026_START_TS),
        }
        rep_b = run_step_b_2026_on_series_dict(bnd_a, s26, n_perms=10, data_cutoff="2026-12-03 15:00:00")

        for rep_x in (rep_a, rep_oob, rep_b):
            self.assertIn("candidate_scorecard", rep_x)
            self.assertIn("execution_sensitivity", rep_x)
            es = rep_x["execution_sensitivity"]
            self.assertEqual(es["primary_entry_mode"], "signal_close")
            for mode_k in ("signal_close", "next_open"):
                card = es[mode_k]
                self.assertEqual(card["entry_mode"], mode_k)
                self.assertIn("matured_filled_events", card)
                self.assertIn("intended_events", card)
                self.assertIn("eligible_opportunities", card)
                self.assertIn("event_audit_digest", card)
                ie = card["intended_events"]
                me = card["matured_filled_events"]
                # Exact integer conservation across all 3 denominators!
                self.assertEqual(ie["n_intended_events"], ie["n_filled_events"] + ie["n_limit_blocked_entries"])
                self.assertEqual(
                    ie["n_filled_events"],
                    me["n_matured_filled_events"] + ie["n_unsettled_at_cutoff"] + ie["n_unmatured_tail"],
                )
                lo_b, hi_b = me["net_win_rate_1t_bounds"]
                self.assertLessEqual(lo_b, hi_b + 1e-12)

    def test_34_v584_patch1_next_open_limit_crash_survivorship_cured(self) -> None:
        """[v5.8.4 Patch 1]: next_open keeps all 25 one-word limit-down crash bars in Long training weights (`g_long < 0.0`)."""
        def _build_trap_series(code: str, sector: str, seed: int) -> tuple[OHLCVSeries, list[int]]:
            rng = np.random.default_rng(seed)
            n = 1150
            ts = DESIGN_2025_START_TS + np.arange(n, dtype=np.int64) * 3600
            v = 0.008
            lo_a = np.zeros(n, dtype=np.float64)
            lh_a = np.zeros(n, dtype=np.float64)
            ll_a = np.zeros(n, dtype=np.float64)
            lc_a = np.zeros(n, dtype=np.float64)
            cur = 0.0
            for idx_b in range(n):
                lo_a[idx_b] = cur
                lc_a[idx_b] = cur + rng.normal(0.0, 0.35 * v)
                lh_a[idx_b] = max(lo_a[idx_b], lc_a[idx_b]) + 0.15 * v
                ll_a[idx_b] = min(lo_a[idx_b], lc_a[idx_b]) - 0.15 * v
                cur = lc_a[idx_b]

            trap_bars: list[int] = []
            # Plant 33 trap setups (bars 660..1080): 25 crash via one-word limit-down at t+1 (-8%), 8 mild +1.2v wins!
            for idx_k, b_idx in enumerate(range(660, 1090, 13)):
                if b_idx + 14 >= n:
                    break
                # Distinct bullish-looking 4-bar ramp up to b_idx
                for r_step in range(3, -1, -1):
                    k = b_idx - r_step
                    prev_p = lc_a[k - 1]
                    lo_a[k] = prev_p
                    lc_a[k] = prev_p + 0.95 * v
                    lh_a[k] = lc_a[k] + 0.05 * v
                    ll_a[k] = lo_a[k] - 0.05 * v
                if idx_k < 25:
                    trap_bars.append(b_idx)
                    # t+1 opens one-word limit-down (-8% log drop), followed by another -3% drop at t+2!
                    drop1 = lc_a[b_idx] - 0.082
                    lo_a[b_idx + 1] = lh_a[b_idx + 1] = ll_a[b_idx + 1] = lc_a[b_idx + 1] = drop1
                    lo_a[b_idx + 2] = drop1
                    lc_a[b_idx + 2] = drop1 - 0.030
                    lh_a[b_idx + 2] = drop1 + 0.002
                    ll_a[b_idx + 2] = lc_a[b_idx + 2] - 0.005
                else:
                    # Mild normal continuation on 8 non-crash occurrences
                    for f_step in range(1, 5):
                        k = b_idx + f_step
                        lo_a[k] = lc_a[k - 1]
                        lc_a[k] = lo_a[k] + 0.35 * v
                        lh_a[k] = lc_a[k] + 0.10 * v
                        ll_a[k] = lo_a[k] - 0.10 * v

            bp = 5000.0
            o_p = np.round(bp * np.exp(lo_a), 0)
            h_p = np.round(bp * np.exp(lh_a), 0)
            l_p = np.round(bp * np.exp(ll_a), 0)
            c_p = np.round(bp * np.exp(lc_a), 0)
            h_p = np.maximum(h_p, np.maximum(o_p, c_p))
            l_p = np.minimum(l_p, np.minimum(o_p, c_p))
            for b_idx in trap_bars:
                lk_px = round(float(c_p[b_idx]) * 0.92)
                o_p[b_idx + 1] = h_p[b_idx + 1] = l_p[b_idx + 1] = c_p[b_idx + 1] = lk_px
            spec = InstrumentCostSpec(code, code, tick=1.0, sector=sector, fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
            return build_ohlc_series_from_arrays(f"KQ.i@{code}", "60m", ts, o_p, h_p, l_p, c_p, spec, is_24x7=True), trap_bars

        ser_p, crashes_p = _build_trap_series("DCE.p", "Oils_Agri", 3401)
        ser_sc, _ = _build_trap_series("INE.sc", "Energy_Chem", 3402)
        self.assertEqual(len(crashes_p), 25)

        ff_p = compute_feature_frame(ser_p, include_families=("A", "B"))
        lo_p = compute_barrier_outcomes(ser_p, ff_p.robust_vol_log, direction=1, barrier=BARRIER_SYM_1_1, entry_mode="next_open")
        so_p = compute_barrier_outcomes(ser_p, ff_p.robust_vol_log, direction=-1, barrier=BARRIER_SYM_1_1, entry_mode="next_open")
        dec_m = _build_decision_elig_mask(ser_p, ff_p, entry_mode="next_open")
        tr_elig = dec_m & (lo_p.fillable | so_p.fillable)
        lw_p = lo_p.uniqueness_weight * lo_p.order_filled.astype(np.float64) * (~lo_p.unsettled_at_cutoff).astype(np.float64)
        sw_p = so_p.uniqueness_weight * so_p.order_filled.astype(np.float64) * (~so_p.unsettled_at_cutoff).astype(np.float64)

        # All 25 limit-down crashes MUST enter training eligibility with positive Long weight and zero Short weight!
        self.assertEqual(int(np.sum([bool(tr_elig[i] and lw_p[i] > 0.0) for i in crashes_p])), 25)
        self.assertEqual(int(np.sum([bool(sw_p[i] > 0.0) for i in crashes_p])), 0)

        _, bnd = run_step_a_2025_on_series_dict(
            {"DCE.p": ser_p, "INE.sc": ser_sc},
            timeframe="60m",
            include_families=("A", "B"),
            entry_mode="next_open",
            eval_horizon=8,
            n_folds=2,
            backend="hgb",
            data_cutoff="2025-12-31 23:59:59",
        )
        live_pred = predict_frozen_bundle_live(bnd, ser_p)
        pred_on_traps = np.array([float(live_pred["g_long_a"][i]) for i in crashes_p], dtype=np.float64)
        self.assertLess(float(np.mean(pred_on_traps)), 0.0)

    def test_35_v584_patch2_per_horizon_maturity_decoupling_and_mtm_stress(self) -> None:
        """[v5.8.4 Patch 2]: h=12 EOF lock never erases h=3 settled trade; MTM loss enters stress expectancy & daily series."""
        spec = InstrumentCostSpec("DCE.p", "p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        n = 25
        ts = _wts(2025, 3, 10, 9, 0) + np.arange(n, dtype=np.int64) * 1800
        o = np.full(n, 100.0); h = np.full(n, 100.4); l = np.full(n, 99.6); c = np.full(n, 100.0)
        # Bar 11 closes slightly down at 99.5 (normal h=3 timeout exit for bar 8!)
        c[11], l[11] = 99.5, 99.4
        # Bars 15..24 (through EOF!) lock continuously limit-DOWN at 92.0 (-8% from 100.0)
        o[15:], h[15:], l[15:], c[15:] = 92.0, 92.0, 92.0, 92.0
        ser = build_ohlc_series_from_arrays("KQ.i@DCE.p", "30m", ts, o, h, l, c, spec, is_24x7=True)
        self.assertTrue(bool(np.all(ser.limit_lock_dir[15:] == -1)))

        out_l = compute_barrier_outcomes(
            ser, np.full(n, 0.05), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=12, horizons=(3, 5, 8, 12)
        )
        out_s = compute_barrier_outcomes(
            ser, np.full(n, 0.05), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=12, horizons=(3, 5, 8, 12)
        )
        # Bar 8 settled at h=3 (bar 11) even though h=12 hits bars 15..24 EOF lock; fillable stays True!
        self.assertTrue(bool(out_l.fillable[8]))
        self.assertTrue(bool(out_l.fillable[12]))
        self.assertTrue(bool(out_l.outcome_matured_by_h[3][8]))
        self.assertFalse(bool(out_l.unsettled_at_cutoff_by_h[3][8]))
        self.assertTrue(bool(out_l.unsettled_at_cutoff_by_h[12][8]))
        self.assertFalse(bool(out_l.outcome_matured_by_h[12][8]))
        # Bar 12 at h=3 lands on bar 15 -> trapped in EOF limit-down lock!
        self.assertTrue(bool(out_l.unsettled_at_cutoff_by_h[3][12]))
        self.assertFalse(bool(out_l.outcome_matured_by_h[3][12]))

        sig_raw = np.zeros(n, dtype=np.int8)
        sig_raw[8] = 1   # settles at bar 11 (h=3 matured!)
        sig_raw[12] = 1  # enters after bar 8 exits at 11; trapped at bar 15..24 EOF lock!
        elig = np.zeros(n, dtype=bool)
        elig[:13] = True
        sc3 = build_candidate_scorecard(
            {"DCE.p": sig_raw}, {"DCE.p": out_l}, {"DCE.p": out_s}, {"DCE.p": ser}, {"DCE.p": elig},
            horizon=3, entry_mode="signal_close",
        )
        self.assertEqual(sc3["matured_filled_events"]["n_matured_filled_events"], 1)
        self.assertEqual(sc3["intended_events"]["n_unsettled_at_cutoff"], 1)
        exp_mat = float(sc3["matured_filled_events"]["expectancy_net_1t_sigma"])
        exp_stress = float(sc3["intended_events"]["filled_incl_unsettled_expectancy_1t_sigma"])
        self.assertLess(exp_stress, exp_mat - 0.5)

        # Daily series MUST also include bar 12's unsettled MTM loss (never silently zeroed!)
        daily_a, _ = _compute_daily_opportunity_net_series(
            {"DCE.p": sig_raw}, {"DCE.p": np.zeros(n, dtype=np.int8)},
            {"DCE.p": out_l}, {"DCE.p": out_s}, {"DCE.p": ser}, {"DCE.p": elig}, eval_horizon=3,
        )
        self.assertLess(sum(daily_a.values()), exp_mat / 13.0)

    def test_36_v584_patch3_and_5_cluster_equal_scorecard_and_track_b_tie_fix(self) -> None:
        """[v5.8.4 Patch 3 & 5]: Cluster-equal-weighted win rate (20%, NOT 71.4%), ex_top5pct/by_year/by_symbol, & Track B tie gate."""
        # 1) 1 shared macro shock winning across 10 symbols + 4 independent single-symbol losses -> cluster WR MUST be 0.20!
        n = 42
        ts = DESIGN_2025_START_TS + np.arange(n, dtype=np.int64) * 3600
        series_map, lo_map, so_map, sig_map, elig_map = {}, {}, {}, {}, {}
        for idx_s in range(10):
            code = f"SYM_{idx_s:02d}"
            spec = InstrumentCostSpec(code, code, tick=1.0, sector="TestSec", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
            o = np.full(n, 100.0); h = np.full(n, 100.3); l = np.full(n, 99.7); c = np.full(n, 100.0)
            # Shared shock at bar 2 -> bar 3 hits TP across all 10 symbols
            h[3], c[3] = 104.0, 103.5
            sig = np.zeros(n, dtype=np.int8)
            sig[2] = 1
            # 4 independent losses spaced 6h (> 4h cluster window) apart on symbols 0..3
            if idx_s < 4:
                loss_i = 8 + idx_s * 6
                l[loss_i + 1], c[loss_i + 1] = 96.0, 96.5
                sig[loss_i] = 1
            ser = build_ohlc_series_from_arrays(code, "60m", ts, o, h, l, c, spec, is_24x7=True)
            series_map[code] = ser
            lo_map[code] = compute_barrier_outcomes(ser, np.full(n, 0.02), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
            so_map[code] = compute_barrier_outcomes(ser, np.full(n, 0.02), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
            sig_map[code] = sig
            el = np.zeros(n, dtype=bool); el[:36] = True
            elig_map[code] = el

        sc = build_candidate_scorecard(sig_map, lo_map, so_map, series_map, elig_map, horizon=3, entry_mode="signal_close")
        cew = sc["cluster_equal_weighted"]
        self.assertEqual(sc["matured_filled_events"]["n_matured_filled_events"], 14)
        self.assertEqual(cew["n_clusters"], 5)
        self.assertAlmostEqual(float(cew["cluster_net_win_rate_1t"]), 0.20, places=12)
        self.assertLess(float(cew["cluster_expectancy_net_1t_sigma"]), 0.0)
        self.assertIsNotNone(cew["cluster_win_rate_ci95"])
        self.assertLess(float(cew["cluster_ex_top5pct_expectancy_1t_sigma"]), 0.0)
        self.assertIn("2025", sc["by_year"])
        self.assertEqual(len(sc["by_symbol"]), 10)

        # 2) Track B discrete top-leaf tie (>10% coverage on positive leaf) emits signals & respects antisymmetry + raw annotations!
        rng = np.random.default_rng(3601)
        X_raw = rng.normal(0.0, 2.0, size=(800, 2))
        par = np.array([-1, 1], dtype=np.int8)
        prep = TrainFoldPreprocessor.fit(X_raw, ["odd_edge", "even_vol"], par)
        Z = prep.transform(X_raw)
        Z_r = Z * prep.keep_parity.astype(np.float64)
        # ~16% of rows sit in the positive leaf (`odd_edge > 2.0`) -> quantile(0.90) ties max leaf prediction!
        gr_l = np.where(X_raw[:, 0] > 2.0, 0.90, np.where(X_raw[:, 0] < -2.0, -0.95, -0.05))
        gr_s = np.where(X_raw[:, 0] < -2.0, 0.90, np.where(X_raw[:, 0] > 2.0, -0.95, -0.05))
        tb = DistilledRuleTreeScorer(max_depth=2).fit_mirrored(Z, prep.keep_parity, gr_l, gr_s, prep.keep_names)
        gb_l = tb.predict(Z) - 0.08
        gb_s = tb.predict(Z_r) - 0.08
        tau_abs_b, tau_diff_b = calibrate_double_gate_thresholds(gb_l, gb_s, target_coverage=0.10, min_tau_abs=0.0)
        dec_b = apply_symmetric_double_gate(
            gb_l, gb_s, tau_abs=tau_abs_b, tau_diff=tau_diff_b, allow_tie_at_positive_threshold=True
        )
        dec_b_refl = apply_symmetric_double_gate(
            gb_s, gb_l, tau_abs=tau_abs_b, tau_diff=tau_diff_b, allow_tie_at_positive_threshold=True
        )
        self.assertGreater(int(np.sum(dec_b.signal != 0)), 50)
        np.testing.assert_array_equal(dec_b.signal, -dec_b_refl.signal)
        rules_txt = tb.export_rules_text(preprocessor=prep)
        self.assertIn("[raw ", rules_txt)

    def test_37_v584_patch4_and_7_nye_240m_tz_contract_lock_and_incubator_xray(self) -> None:
        """[v5.8.4 Patch 4 & 7]: 240m 15:00 clamp & NYE Step B non-deadlock, +08:00 wall-clock, DCE.p2505 ban, & runner.py xray."""
        # 1) Morning 240m bar opening 09:00 clamps at 15:00 (NOT 11:30!)
        t_0900 = _wts(2024, 6, 3, 9, 0)
        t_2100 = _wts(2024, 6, 3, 21, 0)
        c_clamped = clamp_session_close_ts(np.array([t_0900, t_2100], dtype=np.int64), 14400, "DCE.p", is_24x7=False)
        self.assertEqual(int(c_clamped[0]), _wts(2024, 6, 3, 15, 0))

        # 2) +08:00 Shanghai wall-clock cutoff equals naive wall-clock cutoff (0s shift!)
        ts_naive = _parse_cutoff_close_ts("2025-12-31 15:00:00", is_shanghai_wall_clock=True)
        ts_p0800 = _parse_cutoff_close_ts("2025-12-31T15:00:00+08:00", is_shanghai_wall_clock=True)
        self.assertEqual(ts_naive, ts_p0800)

        # 3) Domestic contract-month normalization & NYE cross-midnight 240m (`2024-12-31 23:00 -> 2025-01-01 02:30`) Step A -> Step B non-deadlock
        self.assertEqual(normalize_code("KQ.m@DCE.p2505"), "DCE.p")
        self.assertEqual(normalize_code("DCE.p2505"), "DCE.p")
        self.assertEqual(normalize_code("CZCE.AP505"), "CZCE.AP")
        self.assertEqual(normalize_code("FOO2"), "FOO2")

        t_nye_2300 = _wts(2024, 12, 31, 23, 0)
        n_24 = 750
        ts_24 = (t_nye_2300 - (n_24 - 1) * 14400) + np.arange(n_24, dtype=np.int64) * 14400
        s24_sc = _make_synthetic_series(n=n_24, tf="240m", code="INE.sc", sector="Energy_Chem", seed=3701, start_ts=int(ts_24[0]), is_24x7=False)
        s24_p = _make_synthetic_series(n=n_24, tf="240m", code="DCE.p", sector="Oils_Agri", seed=3702, start_ts=int(ts_24[0]), is_24x7=False)
        self.assertGreater(int(s24_sc.close_ts[-1]), DESIGN_2025_START_TS)  # Unclosed at 2025-01-01 00:00!

        rep24, bnd24 = run_step_a_2025_on_series_dict(
            {"INE.sc": s24_sc, "DCE.p": s24_p},
            timeframe="240m",
            include_families=("A", "B"),
            n_folds=2,
            backend="logistic",
            train_start_year=2024,
            train_end_year=2024,
        )
        self.assertLessEqual(int(bnd24.max_train_close_ts), DESIGN_2025_START_TS)
        s25_sc = _make_synthetic_series(n=750, tf="240m", code="INE.sc", sector="Energy_Chem", seed=3703, start_ts=DESIGN_2025_START_TS, is_24x7=False)
        s25_p = _make_synthetic_series(n=750, tf="240m", code="DCE.p", sector="Oils_Agri", seed=3704, start_ts=DESIGN_2025_START_TS, is_24x7=False)
        sb25 = run_step_b_2026_on_series_dict(
            bnd24, {"INE.sc": s25_sc, "DCE.p": s25_p}, eval_min_ts=DESIGN_2025_START_TS, eval_max_ts=DESIGN_2026_START_TS, n_perms=10
        )
        self.assertIn("candidate_scorecard", sb25)

        # Contract-month & unauthorized Pre-2025 / 2026 OOB series MUST raise DataBoundaryViolation!
        with self.assertRaises(DataBoundaryViolation):
            run_zero_shot_oob_on_series_dict(bnd24, {"DCE.p2505": s25_p}, n_perms=5)
        s20_ap = _make_synthetic_series(n=700, tf="240m", code="CZCE.AP", sector="Oils_Agri", seed=3705, start_ts=_wts(2020, 3, 1, 0, 0))
        with self.assertRaises(DataBoundaryViolation):
            run_zero_shot_oob_on_series_dict(bnd24, {"CZCE.AP": s20_ap}, n_perms=5)
        s26_ap = _make_synthetic_series(n=700, tf="240m", code="CZCE.AP", sector="Oils_Agri", seed=3706, start_ts=DESIGN_2026_START_TS)
        with self.assertRaises(DataBoundaryViolation):
            run_zero_shot_oob_on_series_dict(bnd24, {"CZCE.AP": s26_ap}, n_perms=5)

        # 4) Patch 7: Real `runner.py` incubator JSON schema + next_open same-bar (`bar 61`) crash stopout detection
        ser_fx = _make_synthetic_series(n=100, tf="60m", code="DCE.p", seed=3707, start_ts=DESIGN_2025_START_TS)
        o_fx, h_fx, l_fx, c_fx = ser_fx.open.copy(), ser_fx.high.copy(), ser_fx.low.copy(), ser_fx.close.copy()
        o_fx[61] = 5000.0; h_fx[61] = 5010.0; l_fx[61] = 4500.0; c_fx[61] = 4980.0  # Instant crash below stop0=4900 on fill bar 61!
        for k in range(62, 75):
            o_fx[k] = 5100.0; h_fx[k] = 5280.0; l_fx[k] = 5080.0; c_fx[k] = 5250.0
        ser_fx2 = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ser_fx.open_ts, o_fx, h_fx, l_fx, c_fx, ser_fx.cost_spec, is_24x7=True)

        with tempfile.TemporaryDirectory() as td:
            inc_json = Path(td) / "strat_demo.json"
            inc_payload = {
                "strategy_id": "strat_demo",
                "start_date": "2025-01-01",
                "signals": [
                    {
                        "id": "tr_stop_bar61",
                        "signal_kind": "entry",
                        "symbol": "KQ.i@DCE.p",
                        "micro_tf": "60m",
                        "direction": "long",
                        "signal_time": int(ser_fx2.open_ts[60]),
                        "is_forward": True,
                        "entry": {"time": int(ser_fx2.open_ts[61]), "price": 5000.0, "stop0": 4900.0},
                        "model": {"exit_time": int(ser_fx2.open_ts[61]) + 1800},
                        "result": {"status": "closed", "R": -1.0, "net_2t_r": -1.03},
                    },
                    {
                        "id": "tr_post_cutoff",
                        "signal_kind": "entry",
                        "symbol": "KQ.i@DCE.p",
                        "micro_tf": "60m",
                        "direction": "long",
                        "signal_time": int(ser_fx2.open_ts[62]),
                        "is_forward": True,
                        "entry": {"time": int(ser_fx2.open_ts[63]), "price": 5100.0, "stop0": 5000.0},
                        "model": {"exit_time": int(ser_fx2.open_ts[85])},
                        "result": {"status": "closed", "R": 5.0, "net_2t_r": 4.97},
                    },
                ],
            }
            inc_json.write_text(json.dumps(inc_payload), encoding="utf-8")
            cut_fx = int(ser_fx2.open_ts[76])
            parsed_fx, lk_fx = parse_incubator_json_guarded(inc_json, min_freeze_ts=DESIGN_2025_START_TS, cutoff_ts=cut_fx)
            self.assertEqual(len(parsed_fx), 1)
            self.assertEqual(lk_fx["open_at_cutoff"], 1)

            rep_fx = analyze_forward_trades_on_series(
                parsed_fx, lambda c, tf: ser_fx2, min_freeze_ts=DESIGN_2025_START_TS, cutoff_ts=cut_fx, include_trade_details=True
            )
            self.assertEqual(rep_fx["analyzed_count"], 1)
            self.assertGreater(float(rep_fx["trade_details"][0]["mae_3_sig60"]), 0.5)
            self.assertNotEqual(rep_fx["trade_details"][0]["quadrant"], "Q1_good_entry_bad_exit")
            self.assertLess(float(rep_fx["paired_same_path_exit_replay_1t_r"]["short_fixed_8b"]), -0.9)

    def test_38_v584_patch6_brier_simpson_1to1_hgb_symmetry_collinearity_and_f1_waves(self) -> None:
        """[v5.8.4 Patch 6]: Within-symbol Brier base, 1:1 hgb |p_move_l - p_move_s| < 1e-12, zero LineSearchWarning, & F1 waves 1..4."""
        # 1) Cross-symbol zero-skill heterogeneous move rates (SYM_A 90%, SYM_B 15%) -> overall delta_bs_move_vs_base <= 1e-6!
        n_b = 120
        ts_b = DESIGN_2025_START_TS + np.arange(n_b, dtype=np.int64) * 3600
        spec_a = InstrumentCostSpec("SYM_A", "SYM_A", tick=1.0, sector="S1", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        spec_b = InstrumentCostSpec("SYM_B", "SYM_B", tick=1.0, sector="S2", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_a = build_ohlc_series_from_arrays("SYM_A", "60m", ts_b, np.full(n_b, 100.0), np.full(n_b, 106.0), np.full(n_b, 99.5), np.full(n_b, 100.0), spec_a, is_24x7=True)
        ser_b = build_ohlc_series_from_arrays("SYM_B", "60m", ts_b, np.full(n_b, 100.0), np.full(n_b, 100.2), np.full(n_b, 99.8), np.full(n_b, 100.0), spec_b, is_24x7=True)
        lo_a = compute_barrier_outcomes(ser_a, np.full(n_b, 0.02), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
        so_a = compute_barrier_outcomes(ser_a, np.full(n_b, 0.02), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
        lo_b = compute_barrier_outcomes(ser_b, np.full(n_b, 0.02), direction=1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
        so_b = compute_barrier_outcomes(ser_b, np.full(n_b, 0.02), direction=-1, barrier=BARRIER_SYM_1_1, max_horizon=4, horizons=(3, 4))
        elig_b = np.zeros(n_b, dtype=bool); elig_b[:100] = True
        pc = compute_prob_calibration_and_brier(
            {"SYM_A": np.zeros(n_b, dtype=np.int8), "SYM_B": np.zeros(n_b, dtype=np.int8)},
            {"SYM_A": np.full(n_b, 0.50), "SYM_B": np.full(n_b, 0.10)},
            {"SYM_A": np.full(n_b, 0.50), "SYM_B": np.full(n_b, 0.10)},
            {"SYM_A": np.full(n_b, 0.50), "SYM_B": np.full(n_b, 0.50)},
            {"SYM_A": np.full(n_b, 0.50), "SYM_B": np.full(n_b, 0.50)},
            {"SYM_A": lo_a, "SYM_B": lo_b},
            {"SYM_A": so_a, "SYM_B": so_b},
            {"SYM_A": elig_b, "SYM_B": elig_b},
            horizon=3,
        )
        self.assertLessEqual(float(pc["overall"]["delta_bs_move_vs_base"]), 1e-6)

        # 2) Zero LineSearchWarning on logistic & exact 1:1 |p_move_l - p_move_s| < 1e-12 on hgb!
        rng = np.random.default_rng(3801)
        X_m = rng.normal(0.0, 1.0, size=(500, 4))
        par_m = np.array([-1, 1, -1, 1], dtype=np.int8)
        lc_m = rng.choice(np.array([-1, 0, 1], dtype=np.int8), size=500)
        sc_m = -lc_m
        ls_m = rng.integers(1, 9, size=500, dtype=np.int16)
        with warnings.catch_warnings(record=True) as w_caught:
            warnings.simplefilter("always")
            DiscreteCompetingRisksModel(backend="logistic", max_horizon=8).fit_mirrored(X_m, par_m, lc_m, ls_m, sc_m, ls_m)
        line_search_warns = [w for w in w_caught if "line search" in str(w.message).lower()]
        self.assertEqual(len(line_search_warns), 0)

        mod_hgb = DiscreteCompetingRisksModel(backend="hgb", max_horizon=8).fit_mirrored(X_m, par_m, lc_m, ls_m, sc_m, ls_m)
        _, cif_l, _, cif_s = mod_hgb.predict_mirrored_net_edge(
            X_m, X_m * par_m.astype(np.float64), horizon=8, tp_mult=1.0, sl_mult=1.0, cost_long=0.05, cost_short=0.05
        )
        self.assertLess(float(np.max(np.abs(cif_l.p_move - cif_s.p_move))), 1e-12)
        self.assertLess(float(np.max(np.abs(cif_l.f_plus - cif_s.f_minus))), 1e-12)

        # 3) F1 medium pullback sequence (dipping MA10 <= MA20 while MA20 > MA60): Waves 1..4 increment [1.0, 2.0, 3.0, 4.0]!
        n_f = 360
        ts_f = DESIGN_2025_START_TS + np.arange(n_f, dtype=np.int64) * 3600
        lo_f = np.zeros(n_f); lh_f = np.zeros(n_f); ll_f = np.zeros(n_f); lc_f = np.zeros(n_f)
        v = 0.006; cur = 0.0; idx_f = 0
        for _ in range(90):
            lo_f[idx_f] = cur; lc_f[idx_f] = cur + 0.45 * v
            lh_f[idx_f] = lc_f[idx_f] + 0.10 * v; ll_f[idx_f] = lo_f[idx_f] - 0.10 * v
            cur = lc_f[idx_f]; idx_f += 1
        wave_idxs: list[int] = []
        dip_Checked = False
        for _ in range(4):
            # ONE 11-bar medium pullback genuinely dipping MA10 <= MA20 while staying >5σ above MA60
            for _ in range(11):
                lo_f[idx_f] = cur; lc_f[idx_f] = cur - 0.48 * v
                lh_f[idx_f] = lo_f[idx_f] + 0.08 * v; ll_f[idx_f] = lc_f[idx_f] - 0.08 * v
                cur = lc_f[idx_f]
                if float(np.mean(lc_f[idx_f - 9 : idx_f + 1])) <= float(np.mean(lc_f[idx_f - 19 : idx_f + 1])):
                    dip_Checked = True
                idx_f += 1
            # Direct bullish reclaim bar closing decisively back above MA20 -> records wave ordinal!
            m20_now = float(np.mean(lc_f[idx_f - 19 : idx_f]))
            lo_f[idx_f] = cur; lc_f[idx_f] = m20_now + 0.50 * v
            lh_f[idx_f] = max(lo_f[idx_f], lc_f[idx_f]) + 0.08 * v
            ll_f[idx_f] = min(lo_f[idx_f], m20_now - 0.05 * v)
            cur = lc_f[idx_f]; wave_idxs.append(idx_f); idx_f += 1
            # 15-bar continuation above MA10 + 0.25σ unlocking `in_pb` cleanly before next wave
            for _ in range(15):
                lo_f[idx_f] = cur; lc_f[idx_f] = cur + 0.52 * v
                lh_f[idx_f] = lc_f[idx_f] + 0.08 * v; ll_f[idx_f] = lo_f[idx_f] - 0.08 * v
                cur = lc_f[idx_f]; idx_f += 1
        self.assertTrue(dip_Checked)
        while idx_f < n_f:
            lo_f[idx_f] = cur; lc_f[idx_f] = cur + 0.10 * v
            lh_f[idx_f] = lc_f[idx_f] + 0.08 * v; ll_f[idx_f] = lo_f[idx_f] - 0.08 * v
            cur = lc_f[idx_f]; idx_f += 1

        spec_f = InstrumentCostSpec("DCE.p", "DCE.p", tick=1.0, sector="Oils_Agri", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        ser_f = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts_f, 5000 * np.exp(lo_f), 5000 * np.exp(lh_f), 5000 * np.exp(ll_f), 5000 * np.exp(lc_f), spec_f, is_24x7=True)
        ff_f = compute_feature_frame(ser_f, include_families=("F1",))
        ord_col = ff_f.names.index("fsm_pullback_ordinal")
        ords = [round(float(ff_f.values[w_i, ord_col]) * 5.0, 2) for w_i in wave_idxs]
        self.assertEqual(ords, [1.0, 2.0, 3.0, 4.0])

        # Exact <1e-12 log-reflection mirror invariance of updated F1
        o_rf, h_rf, l_rf, c_rf = reflect_ohlc_prices(ser_f.open, ser_f.high, ser_f.low, ser_f.close)
        ser_rf = build_ohlc_series_from_arrays("KQ.i@DCE.p", "60m", ts_f, o_rf, h_rf, l_rf, c_rf, spec_f, is_24x7=True)
        ff_rf = compute_feature_frame(ser_rf, include_families=("F1",))
        vm_f = ff_f.valid_mask & ff_rf.valid_mask
        self.assertLess(float(np.max(np.abs(ff_rf.values[vm_f] - ff_f.reflect_features()[vm_f]))), 1e-11)

    def test_39_v585_tq_archive_parquet_bridge_utc_wall_clock_and_120m(self) -> None:
        """[v5.8.5]: `load_tq_archive_series` UTC->+28800s alignment, exact session_bars close_ts preservation, 120m & 37-sym specs."""
        import pandas as pd

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sb_dir = root / "session_bars" / "futures_index" / "SHFE_rb"
            raw_dir = root / "raw_tq" / "futures_index" / "SHFE_rb"
            sb_dir.mkdir(parents=True)
            raw_dir.mkdir(parents=True)

            # Build session_bars 60m including cross-lunch (11:15->14:15 BJ) & cross-NYE (2024-12-31 22:30 -> 2025-01-02 09:30 BJ)
            bj_pairs_60m = [
                (_wts(2024, 12, 30, 9, 0), _wts(2024, 12, 30, 10, 0)),
                (_wts(2024, 12, 30, 10, 0), _wts(2024, 12, 30, 11, 15)),
                (_wts(2024, 12, 30, 11, 15), _wts(2024, 12, 30, 14, 15)),  # spans lunch!
                (_wts(2024, 12, 30, 14, 15), _wts(2024, 12, 30, 15, 0)),
                (_wts(2024, 12, 31, 14, 15), _wts(2024, 12, 31, 15, 0)),
                (_wts(2024, 12, 31, 22, 30), _wts(2025, 1, 2, 9, 30)),    # cross-NYE bar -> MUST be excluded from 2024!
                (_wts(2025, 1, 2, 9, 30), _wts(2025, 1, 2, 10, 45)),
                (_wts(2025, 1, 2, 10, 45), _wts(2025, 1, 2, 13, 45)),
            ]
            # Convert Shanghai literal wall-clock back to true UTC seconds (subtract 28800) for archive storage
            df_sb = pd.DataFrame(
                {
                    "datetime": [(o - SHANGHAI_UTC_OFFSET_SEC) * 10**9 for o, _ in bj_pairs_60m],
                    "open_ts": [o - SHANGHAI_UTC_OFFSET_SEC for o, _ in bj_pairs_60m],
                    "close_ts": [c - SHANGHAI_UTC_OFFSET_SEC for _, c in bj_pairs_60m],
                    "bar_minutes": [60] * len(bj_pairs_60m),
                    "open": [3500.0 + i for i in range(len(bj_pairs_60m))],
                    "high": [3510.0 + i for i in range(len(bj_pairs_60m))],
                    "low": [3490.0 + i for i in range(len(bj_pairs_60m))],
                    "close": [3505.0 + i for i in range(len(bj_pairs_60m))],
                }
            )
            df_sb.to_parquet(sb_dir / "60m.parquet", index=False)

            # Build raw_tq 15m in UTC nanoseconds
            bj_15m = [_wts(2024, 12, 30, 9, 0) + k * 900 for k in range(5)] + [_wts(2025, 1, 2, 9, 0)]
            df_raw = pd.DataFrame(
                {
                    "datetime": [(o - SHANGHAI_UTC_OFFSET_SEC) * 10**9 for o in bj_15m],
                    "open": [3500.0] * len(bj_15m),
                    "high": [3505.0] * len(bj_15m),
                    "low": [3495.0] * len(bj_15m),
                    "close": [3502.0] * len(bj_15m),
                }
            )
            df_raw.to_parquet(raw_dir / "15m.parquet", index=False)

            # 1) 2024 load: preserves exact 11:15->14:15 close_ts (NOT clamped to 11:30!) and excludes cross-NYE bar!
            s24 = load_tq_archive_series(
                root, "SHFE.rb", "60m", train_start_year=2024, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=0
            )
            self.assertEqual(s24.n, 5)
            self.assertEqual(int(s24.open_ts[2]), _wts(2024, 12, 30, 11, 15))
            self.assertEqual(int(s24.close_ts[2]), _wts(2024, 12, 30, 14, 15))
            self.assertLessEqual(int(s24.close_ts[-1]), DESIGN_2025_START_TS)

            # 2) 2025 OOT load: picks up cross-NYE bar as read-only warmup ONLY (no overlap with eval) & 2 eval bars
            s25 = load_tq_archive_series(
                root, "SHFE.rb", "60m", train_start_year=2025, eval_end_year=2025, warmup_bars=6
            )
            self.assertEqual(int(np.sum(s25.eval_window_mask)), 2)
            self.assertEqual(int(s25.open_ts[s25.eval_window_mask][0]), _wts(2025, 1, 2, 9, 30))
            self.assertLessEqual(int(s25.close_ts[~s25.eval_window_mask][-1]), int(s25.open_ts[s25.eval_window_mask][0]))

            # 3) raw_tq 15m UTC ns -> +28800s Shanghai wall-clock exact match
            s15 = load_tq_archive_series(
                root, "SHFE.rb", "15m", train_start_year=2024, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=0
            )
            self.assertEqual(s15.n, 5)
            self.assertEqual(int(s15.open_ts[0]), _wts(2024, 12, 30, 9, 0))

            # 4) Vault lock: allow_2026 without SHA denied; pre-2025 without opt-in denied
            with self.assertRaises(DataBoundaryViolation):
                load_tq_archive_series(root, "SHFE.rb", "60m", allow_2026=True)
            with self.assertRaises(DataBoundaryViolation):
                load_tq_archive_series(root, "SHFE.rb", "60m", train_start_year=2024, eval_end_year=2024)

            # 5) 120m feature support + expanded 37-symbol specs (exact exchange ticks & sectors)
            s120 = _make_synthetic_series(n=720, tf="60m", code="SHFE.au", seed=3901, start_ts=DESIGN_2025_START_TS)
            s120 = build_ohlc_series_from_arrays(
                "KQ.i@SHFE.au", "120m", s120.open_ts, s120.open, s120.high, s120.low, s120.close,
                get_or_build_cost_spec("SHFE.au"), is_24x7=True
            )
            ff120 = compute_feature_frame(s120, include_families=ALL_FAMILIES)
            self.assertTrue(bool(np.any(ff120.valid_mask)))
            sp_au = get_or_build_cost_spec("SHFE.au")
            sp_t = get_or_build_cost_spec("CFFEX.T")
            sp_if = get_or_build_cost_spec("CFFEX.IF")
            self.assertAlmostEqual(sp_au.tick, 0.02, places=6)
            self.assertEqual(sp_au.sector, "Precious_Metals")
            self.assertTrue(sp_au.is_heuristic_cost)
            self.assertAlmostEqual(sp_t.tick, 0.005, places=6)
            self.assertEqual(sp_t.sector, "Treasury_Bond")
            self.assertAlmostEqual(sp_if.tick, 0.2, places=6)
            self.assertGreater(sp_if.fee_intraday_ticks, 5.0)
            self.assertEqual(len(ARCHIVE_CORE_28), 28)
            self.assertEqual(len(ARCHIVE_CORE_EX_GOLD_OIL_25), 25)
            self.assertTrue(all(x not in ARCHIVE_CORE_EX_GOLD_OIL_25 for x in ("SHFE.au", "SHFE.ag", "INE.sc")))
            self.assertEqual(len(ARCHIVE_NEW_LISTINGS_HOLDOUT_6), 6)
            self.assertEqual(len(ARCHIVE_STRESS_PROBES_3), 3)

    def test_40_v585_session_bar_cross_lunch_night_subbar_and_bond_1515(self) -> None:
        """[v5.8.5]: `_resolve_dual_touch_subbar` handles cross-lunch & night->morning session_bars while still rejecting real gaps; CFFEX.T 15:15."""
        spec_rb = get_or_build_cost_spec("SHFE.rb")
        # Parent 60m session bar: 11:15 -> 14:15 (15m morning 11:15..11:30 + 2h lunch + 45m afternoon 13:30..14:15)
        sub_open = np.array(
            [_wts(2024, 6, 3, 11, 15) + k * 300 for k in range(3)]
            + [_wts(2024, 6, 3, 13, 30) + k * 300 for k in range(9)],
            dtype=np.int64,
        )
        # Sub-bar 1 (11:20) hits TP (106.0) FIRST; sub-bar 6 (13:45) later crashes to SL (94.0)
        sub_o = np.full(12, 100.0)
        sub_h = np.full(12, 101.0); sub_h[1] = 106.5
        sub_l = np.full(12, 99.0); sub_l[6] = 93.5
        sub_c = np.full(12, 100.0)
        ser5 = build_ohlc_series_from_arrays("KQ.i@SHFE.rb", "5m", sub_open, sub_o, sub_h, sub_l, sub_c, spec_rb, is_24x7=False)
        rc, cl, _, _, _ = _resolve_dual_touch_subbar(
            ser5, _wts(2024, 6, 3, 11, 15), _wts(2024, 6, 3, 14, 15), 1, 106.0, 94.0, parent_high=106.5, parent_low=93.5
        )
        self.assertEqual(rc, 1)
        self.assertTrue(cl)

        # Delete the last 5m sub-bar (14:10..14:15) -> tail mismatch MUST reject!
        ser5_tail_miss = build_ohlc_series_from_arrays(
            "KQ.i@SHFE.rb", "5m", sub_open[:-1], sub_o[:-1], sub_h[:-1], sub_l[:-1], sub_c[:-1], spec_rb, is_24x7=False
        )
        _, cl_tm, _, _, _ = _resolve_dual_touch_subbar(
            ser5_tail_miss, _wts(2024, 6, 3, 11, 15), _wts(2024, 6, 3, 14, 15), 1, 106.0, 94.0, parent_high=106.5, parent_low=93.5
        )
        self.assertFalse(cl_tm)

        # Cross-night-to-morning session bar: 22:30 -> next day 09:30 (23:00 -> 09:00 bridge)
        sub_nm = np.array(
            [_wts(2024, 6, 3, 22, 30) + k * 300 for k in range(6)]
            + [_wts(2024, 6, 4, 9, 0) + k * 300 for k in range(6)],
            dtype=np.int64,
        )
        ser5_nm = build_ohlc_series_from_arrays("KQ.i@SHFE.rb", "5m", sub_nm, sub_o, sub_h, sub_l, sub_c, spec_rb, is_24x7=False)
        rc_nm, cl_nm, _, _, _ = _resolve_dual_touch_subbar(
            ser5_nm, _wts(2024, 6, 3, 22, 30), _wts(2024, 6, 4, 9, 30), 1, 106.0, 94.0, parent_high=106.5, parent_low=93.5
        )
        self.assertEqual(rc_nm, 1)
        self.assertTrue(cl_nm)

        # CFFEX.T 15:00-15:15 bar closes at 15:15 and does NOT split settlement day prematurely
        t_ts = np.array([_wts(2024, 6, 3, 14, 45), _wts(2024, 6, 3, 15, 0), _wts(2024, 6, 4, 9, 30)], dtype=np.int64)
        c_ts_t = clamp_session_close_ts(t_ts, 900, "CFFEX.T", is_24x7=False)
        self.assertEqual(int(c_ts_t[1]), _wts(2024, 6, 3, 15, 15))
        # Flat limit-up at 15:00 (+4% vs 14:45) must still register as limit-up within same settlement day
        t_o = np.array([100.0, 104.0, 104.0])
        ld_t = detect_limit_lock_dir(t_ts, t_o, t_o, t_o, t_o, 0.005, is_24x7=False, has_price_limits=True)
        self.assertEqual(int(ld_t[1]), 1)
        self.assertEqual(int(ld_t[2]), 0)  # Next day 09:30 reset session_ref cleanly!

    def test_41_v585_two_level_panel_balance_weights_and_annual_5fold_wf(self) -> None:
        """[v5.8.5]: Two-level panel weights equalize long-night vs day-only annual bar mass & apply D-79+ cluster discounts; 5-fold annual WF."""
        s_au = _make_synthetic_series(n=200, tf="60m", code="SHFE.au", seed=4101, start_ts=_wts(2023, 2, 1, 9, 0))
        s_ag = _make_synthetic_series(n=200, tf="60m", code="SHFE.ag", seed=4102, start_ts=_wts(2023, 2, 1, 9, 0))
        s_if = _make_synthetic_series(n=80, tf="60m", code="CFFEX.IF", seed=4103, start_ts=_wts(2023, 2, 1, 9, 0))
        s_rb = _make_synthetic_series(n=120, tf="60m", code="SHFE.rb", seed=4104, start_ts=_wts(2023, 2, 1, 9, 0))
        s_p = _make_synthetic_series(n=120, tf="60m", code="DCE.p", seed=4105, start_ts=_wts(2023, 2, 1, 9, 0))
        s_m = _make_synthetic_series(n=120, tf="60m", code="DCE.m", seed=4106, start_ts=_wts(2023, 2, 1, 9, 0))
        s_map = {"SHFE.au": s_au, "SHFE.ag": s_ag, "CFFEX.IF": s_if, "SHFE.rb": s_rb, "DCE.p": s_p, "DCE.m": s_m}
        # Only mask first 50% of SHFE.au active -> verifies weights strictly use active_masks (zero leakage from inactive bars!)
        m_map = {k: np.ones(v.n, dtype=bool) for k, v in s_map.items()}
        m_map["SHFE.au"][100:] = False

        w_map, aud = compute_archive_panel_weights(s_map, m_map)
        # Active counts in 2023: au=100, ag=200, IF=80, rb=120, p=120, m=120 -> median = 120.0
        self.assertAlmostEqual(float(aud["median_active_bars_by_year"]["2023"]), 120.0, places=6)
        self.assertTrue(bool(np.all(w_map["SHFE.au"][100:] == 0.0)))
        self.assertAlmostEqual(float(w_map["SHFE.ag"][0]), 0.50 * (120.0 / 200.0), places=6)
        self.assertAlmostEqual(float(w_map["CFFEX.IF"][0]), 0.50 * (120.0 / 80.0), places=6)
        self.assertAlmostEqual(float(w_map["DCE.p"][0]), 0.65 * 1.0, places=6)
        self.assertAlmostEqual(float(w_map["DCE.m"][0]), 1.00 * 1.0, places=6)
        # Equalized annual mass: SHFE.ag (200 bars * 0.30 = 60.0) == CFFEX.IF (80 bars * 0.75 = 60.0)!
        self.assertAlmostEqual(float(np.sum(w_map["SHFE.ag"])), float(np.sum(w_map["CFFEX.IF"])), places=6)

        folds = build_annual_walk_forward_folds(2016, 2024, first_val_year=2020, is_shanghai_wall_clock=True, embargo_bars=24, tf_seconds=3600)
        self.assertEqual(len(folds), 5)
        self.assertEqual([f.val_start_ts for f in folds], [_wts(y, 1, 1, 0, 0) for y in range(2020, 2025)])
        self.assertTrue(all(f.train_end_ts == f.val_start_ts - 24 * 3600 for f in folds))

    def test_42_v585_contract_execution_audit_zero_stitch_and_czce_suffix(self) -> None:
        """[v5.8.5]: Contract audit resolves CZCE `__year` dirs, backfills pre-listing warmup, & never leaks +20% roll gap."""
        import pandas as pd

        # Fit a tiny valid frozen bundle on synthetic 60m data
        s_tr = {
            "CZCE.OI": _make_synthetic_series(n=900, tf="60m", code="CZCE.OI", seed=4201, start_ts=_wts(2024, 1, 2, 9, 0)),
            "DCE.p": _make_synthetic_series(n=900, tf="60m", code="DCE.p", seed=4202, start_ts=_wts(2024, 1, 2, 9, 0)),
        }
        _, bundle = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B", "C"), backend="logistic",
            train_start_year=2024, train_end_year=2024, n_folds=2, target_coverage=0.30,
        )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1) Create index series spanning late 2015 -> early 2016 (800 bars ending 2016-01-10) for pre-listing warmup backfill
            idx_s = _make_synthetic_series(
                n=800, tf="60m", code="CZCE.OI", seed=4203,
                start_ts=_wts(2016, 1, 10, 9, 0) - 800 * 3600, base_price=6000.0,
            )
            sb_dir = root / "session_bars" / "futures_index" / "CZCE_OI"
            sb_dir.mkdir(parents=True)
            pd.DataFrame({
                "datetime": (idx_s.open_ts - SHANGHAI_UTC_OFFSET_SEC) * 10**9,
                "open_ts": idx_s.open_ts - SHANGHAI_UTC_OFFSET_SEC,
                "close_ts": idx_s.close_ts - SHANGHAI_UTC_OFFSET_SEC,
                "bar_minutes": np.full(idx_s.n, 60, dtype=np.int32),
                "open": idx_s.open, "high": idx_s.high, "low": idx_s.low, "close": idx_s.close,
            }).to_parquet(sb_dir / "60m.parquet", index=False)

            # 2) Two consecutive CZCE contracts with a massive +20% roll price gap (6000 vs 7200)
            c_root = root / "raw_tq" / "futures_contracts" / "CZCE_OI"
            for cname, suffix, start_dt, base_px, seed_c in [
                ("CZCE_OI605", "2016", _wts(2016, 1, 4, 9, 0), 6000.0, 4204),
                ("CZCE_OI609", "2016", _wts(2016, 1, 10, 9, 0), 7200.0, 4205),
            ]:
                cdir = c_root / f"{cname}__{suffix}"
                cdir.mkdir(parents=True)
                cs = _make_synthetic_series(n=260, tf="60m", code="CZCE.OI", seed=seed_c, start_ts=start_dt, base_price=base_px, vol=0.004)
                pd.DataFrame({
                    "datetime": (cs.open_ts - SHANGHAI_UTC_OFFSET_SEC) * 10**9,
                    "open": cs.open, "high": cs.high, "low": cs.low, "close": cs.close,
                }).to_parquet(cdir / "60m.parquet", index=False)
                (cdir / "_done.json").write_text(json.dumps({
                    "contract": cname.replace("_", "."), "dom_start": "2016-01-05", "dom_end": "2016-01-25",
                    "win_start": "2016-01-04", "win_end": "2016-02-10",
                }), encoding="utf-8")

            # Also add a decadal duplicate CZCE_OI605__2025 to prove suffix matching picks __2016!
            dup_dir = c_root / "CZCE_OI605__2025"
            dup_dir.mkdir(parents=True)
            (dup_dir / "_done.json").write_text(json.dumps({
                "contract": "CZCE.OI605", "dom_start": "2025-12-12", "dom_end": "2026-04-13",
                "win_start": "2025-09-13", "win_end": "2026-04-28",
            }), encoding="utf-8")

            cq_dir = root / "manifests" / "cont_quotes"
            cq_dir.mkdir(parents=True)
            cq_rows = [
                {"date": f"2016-01-{d:02d}T00:00:00", "KQ.m@CZCE.OI": "CZCE.OI605"} for d in range(5, 13)
            ] + [
                {"date": f"2016-01-{d:02d}T00:00:00", "KQ.m@CZCE.OI": "CZCE.OI609"} for d in range(13, 20)
            ]
            (cq_dir / "CZCE_OI.json").write_text(json.dumps(cq_rows), encoding="utf-8")

            res = run_contract_execution_audit(
                bundle, root, symbols=["CZCE.OI"], eval_start_date="2016-01-01", eval_end_date="2016-12-31",
                index_reference_cluster_exp_1t=0.10, index_reference_cluster_wr_1t=0.55,
            )
            self.assertEqual(res["segment_stats"]["total_segments"], 2)
            self.assertEqual(res["segment_stats"]["evaluated_segments"], 2)
            self.assertEqual(res["segment_stats"]["missing_contract_dirs"], 0)
            self.assertGreater(res["segment_stats"]["segments_with_index_warmup_backfill"], 0)
            # Zero-stitching check: with vol=0.004 and barrier 1:1, no individual contract trade can have absurd +50σ roll return!
            if res["cluster_equal_weighted"]["n_matured"] > 0:
                self.assertLess(abs(res["cluster_equal_weighted"]["event_expectancy_net_1t_sigma"]), 5.0)

            # 2025 vault lock
            with self.assertRaises(DataBoundaryViolation):
                run_contract_execution_audit(bundle, root, symbols=["CZCE.OI"], eval_end_date="2025-06-30")

    def test_43_v585_etf_t1_long_probe_and_mt4_h1_warmup_cap(self) -> None:
        """[v5.8.5]: ETF T+1 blocks same-day barrier exits & trades long-only; MT4 allow_h1_warmup caps <=600 bars."""
        import pandas as pd

        # 1) Create synthetic ETF 60m series where Day T bar 0 gets long signal, Day T bar 1 spikes +/-8% (same-day TP&SL),
        #    and Day T+1 bar 0 stays calm -> T+1 MUST ignore Day T bar 1!
        s_tr = {
            "DCE.p": _make_synthetic_series(n=850, tf="60m", code="DCE.p", seed=4301, start_ts=_wts(2024, 1, 2, 9, 0), drift=0.0015),
            "INE.sc": _make_synthetic_series(n=850, tf="60m", code="INE.sc", seed=4302, start_ts=_wts(2024, 1, 2, 9, 0), drift=0.0015),
        }
        _, bundle = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B", "C"), backend="logistic",
            train_start_year=2024, train_end_year=2024, n_folds=2, target_coverage=0.40,
        )
        # Force permissive non-negative thresholds so positive-expectation long bars fire deterministically on ETF
        bundle_perm = type(bundle)(**{**bundle.__dict__, "tau_abs_a": 0.0, "tau_diff_a": 0.0})

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            etf_b = root / "raw_tq" / "broad_etfs" / "SSE_510300" / "adj_B"
            etf_n = root / "raw_tq" / "broad_etfs" / "SSE_510300" / "adj_None"
            etf_b.mkdir(parents=True)
            etf_n.mkdir(parents=True)

            # Build 220 trading days * 4 bars/day (09:30, 10:30, 13:00, 14:00) -> 880 bars (>600 warmup)
            o_list, h_list, l_list, c_list, ts_list = [], [], [], [], []
            px = 4.0
            rng = np.random.default_rng(4303)
            d0 = dt.date(2022, 1, 4)
            for d_i in range(220):
                cur_d = d0 + dt.timedelta(days=d_i)
                for hh, mm in ((9, 30), (10, 30), (13, 0), (14, 0)):
                    ts_bj = _wts(cur_d.year, cur_d.month, cur_d.day, hh, mm)
                    ret = float(rng.normal(0.0005, 0.004))
                    op = px
                    cl = px * float(np.exp(ret))
                    hi = max(op, cl) * (1.0 + 0.003)
                    lo = min(op, cl) * (1.0 - 0.003)
                    # Inject extreme same-day intraday spike on bar 1 (10:30) of late eval days
                    if d_i >= 180 and hh == 10:
                        hi = op * 1.12
                        lo = op * 0.88
                    ts_list.append(ts_bj)
                    o_list.append(op); h_list.append(hi); l_list.append(lo); c_list.append(cl)
                    px = cl
            dt_ns = (np.array(ts_list, dtype=np.int64) - SHANGHAI_UTC_OFFSET_SEC) * 10**9
            df_b = pd.DataFrame({"datetime": dt_ns, "open": o_list, "high": h_list, "low": l_list, "close": c_list})
            df_n = pd.DataFrame({"datetime": dt_ns, "open": np.array(o_list) * 0.5, "high": np.array(h_list) * 0.5,
                                 "low": np.array(l_list) * 0.5, "close": np.array(c_list) * 0.5})
            df_b.to_parquet(etf_b / "60m.parquet", index=False)
            df_n.to_parquet(etf_n / "60m.parquet", index=False)

            probe = run_etf_t1_long_transfer_probe(
                bundle_perm, root, etf_symbols=["SSE.510300"], eval_start_date="2022-07-01", eval_end_date="2022-12-31"
            )
            diag = probe["by_etf_diagnostics"]["SSE.510300"]
            self.assertGreater(diag["n_first_trigger_t1_trades"], 0)
            self.assertGreater(diag["t1_locked_same_day_barrier_touches"], 0)

            # 2) MT4 allow_h1_warmup cap <= 600 bars on 2021-01-01 start even when warmup_bars=700 requested
            db_p = root / "mt4_cap.sqlite3"
            con = sqlite3.connect(db_p)
            con.execute(
                "CREATE TABLE canonical_bars (symbol TEXT, timeframe TEXT, bar_time_server_epoch INTEGER, "
                "open REAL, high REAL, low REAL, close REAL, is_closed INTEGER)"
            )
            s_mt4 = _make_synthetic_series(n=1000, tf="240m", code="XAUUSD", seed=4304, start_ts=MT4_2021_START_UTC - 750 * 14400, base_price=1900.0)
            con.executemany(
                "INSERT INTO canonical_bars VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                [("XAUUSD", "H4", int(s_mt4.open_ts[i]), float(s_mt4.open[i]), float(s_mt4.high[i]),
                  float(s_mt4.low[i]), float(s_mt4.close[i])) for i in range(s_mt4.n)],
            )
            con.commit()
            con.close()
            ser_cap = load_mt4_sqlite_series(
                db_p, "XAUUSD", "240m", eval_start_ts=MT4_2021_START_UTC, eval_end_ts=MT4_2023_START_UTC,
                warmup_bars=700, allow_h1_warmup=True,
            )
            self.assertEqual(int(np.sum(~ser_cap.eval_window_mask)), 600)

    def test_44_v586_trading_day_shift_and_micro_day_zero_drop_merge(self) -> None:
        """[v5.8.6]: Domestic -4h dead-zone eliminates Saturday micro-days; MT4 -1s + zero-drop micro-day merge preserves 100% opps."""
        # 1) Domestic futures: Friday 09:00..15:00 + Friday night 21:00..Sat 02:30 -> ALL merge into Friday (0 Sat days!)
        spec_au = InstrumentCostSpec("SHFE.au", "au", tick=0.02, sector="Precious_Metals", fee_intraday_ticks=0.5, fee_overnight_ticks=1.0)
        # 2024-03-01 is Friday; 2024-03-02 01:00 & 02:30 are Friday night session bars
        ts_fri_open = np.array([
            _wts(2024, 3, 1, 9, 0), _wts(2024, 3, 1, 10, 0), _wts(2024, 3, 1, 11, 0),
            _wts(2024, 3, 1, 13, 0), _wts(2024, 3, 1, 14, 0), _wts(2024, 3, 1, 21, 0),
            _wts(2024, 3, 1, 22, 0), _wts(2024, 3, 1, 23, 0),
            _wts(2024, 3, 2, 0, 0), _wts(2024, 3, 2, 1, 30),  # close_ts = Sat 01:00 and Sat 02:30!
        ], dtype=np.int64)
        n_d = ts_fri_open.size
        c_ts_fri = ts_fri_open + 3600
        ser_au = build_ohlc_series_from_arrays(
            "KQ.i@SHFE.au", "60m", ts_fri_open,
            np.full(n_d, 500.0), np.full(n_d, 501.0), np.full(n_d, 499.0), np.full(n_d, 500.0),
            spec_au, close_ts=c_ts_fri, is_24x7=False,
        )
        sig_au = np.zeros(n_d, dtype=np.int8)
        sig_au[-1] = 1  # Single trade on Sat 02:30 bar!

        class _MockOut:
            def __init__(self, r: np.ndarray) -> None:
                self.net_ret_1t_by_h = {8: r}
                self.unsettled_at_cutoff_by_h = None
                self.unsettled_mtm_net_1t_by_h = None

        r_l = np.zeros(n_d, dtype=np.float64)
        r_l[-1] = -1.0  # -1σ stop-out on Fri night 02:30 close
        elig_d = np.ones(n_d, dtype=bool)
        d_a, _, _, aud_d = _compute_daily_opportunity_series_v586(
            {"SHFE.au": sig_au}, {"SHFE.au": np.zeros(n_d, dtype=np.int8)},
            {"SHFE.au": _MockOut(r_l)}, {"SHFE.au": _MockOut(np.zeros(n_d))},
            {"SHFE.au": ser_au}, {"SHFE.au": elig_d}, eval_horizon=8,
        )
        self.assertEqual(aud_d["day_shift_seconds"], -4 * 3600)
        self.assertEqual(list(d_a.keys()), ["2024-03-01"])  # ZERO Saturday 2024-03-02 key!
        self.assertAlmostEqual(d_a["2024-03-01"], -1.0 / 10.0, places=12)  # NOT amplified to -1.0/2!
        self.assertTrue(aud_d["zero_opportunities_dropped"])
        self.assertEqual(aud_d["total_opportunities_preserved"], 10)

        # 2) MT4 NY+7 broker server time + micro-day zero-drop fallback merge
        self.assertEqual(infer_trading_day_shift_seconds(["XAUUSD", "OILUSD"]), -1)
        spec_xau = InstrumentCostSpec("XAUUSD", "XAUUSD", tick=0.10, sector="MT4_Metal", fee_intraday_ticks=1.0, fee_overnight_ticks=1.0)
        # 5 normal days (20 bars each) + 1 sparse Sunday DST micro-day (2 bars with +1.0σ trade)
        ts_mt4_list = []
        r_mt4_list = []
        sig_mt4_list = []
        for d_off in range(5):
            day_base = _wts(2024, 3, 4 + d_off, 0, 0)  # Mon..Fri
            for h_i in range(20):
                ts_mt4_list.append(day_base + h_i * 3600)
                r_mt4_list.append(0.0)
                sig_mt4_list.append(0)
        # Add Fri 20:00 -> Sat 00:00 H4-style bar closing at exact Sat 00:00 (must stay on Fri!)
        ts_mt4_list.append(_wts(2024, 3, 8, 23, 0))
        r_mt4_list.append(0.0)
        sig_mt4_list.append(0)
        # Add Sun 2024-03-10 22:00, 23:00 (2 micro-day bars < 0.10 * 20 -> MUST merge into Friday, 0 dropped!)
        ts_mt4_list.extend([_wts(2024, 3, 10, 22, 0), _wts(2024, 3, 10, 23, 0)])
        r_mt4_list.extend([0.0, 2.3])
        sig_mt4_list.extend([0, 1])
        ts_mt4 = np.array(ts_mt4_list, dtype=np.int64)
        n_m = ts_mt4.size
        ser_xau = build_ohlc_series_from_arrays(
            "XAUUSD", "60m", ts_mt4,
            np.full(n_m, 2100.0), np.full(n_m, 2105.0), np.full(n_m, 2095.0), np.full(n_m, 2100.0),
            spec_xau, close_ts=ts_mt4 + 3600, is_24x7=True, has_price_limits=False,
        )
        d_m, _, _, aud_m = _compute_daily_opportunity_series_v586(
            {"XAUUSD": np.array(sig_mt4_list, dtype=np.int8)},
            {"XAUUSD": np.zeros(n_m, dtype=np.int8)},
            {"XAUUSD": _MockOut(np.array(r_mt4_list, dtype=np.float64))},
            {"XAUUSD": _MockOut(np.zeros(n_m, dtype=np.float64))},
            {"XAUUSD": ser_xau}, {"XAUUSD": np.ones(n_m, dtype=bool)}, eval_horizon=8,
        )
        self.assertEqual(aud_m["n_micro_days_merged"], 1)
        self.assertTrue(aud_m["zero_opportunities_dropped"])
        self.assertEqual(aud_m["total_opportunities_preserved"], n_m)
        self.assertNotIn("2024-03-09", d_m)  # Sat 00:00 close stayed on Fri 2024-03-08!
        self.assertNotIn("2024-03-10", d_m)  # Sun micro-day merged cleanly into Fri 2024-03-08!
        self.assertAlmostEqual(d_m["2024-03-08"], 2.3 / 23.0, places=12)

    def test_45_v586_studentized_wrc_hansen_spa_and_matched_ma60(self) -> None:
        """[v5.8.6]: Studentized WRC neutralizes cross-trial variance; Hansen SPA excludes deep negatives; vs_ma60_matched is fold-causal."""
        rng = np.random.default_rng(58601)
        t_days = 400
        # Trial 0: low-variance high-SNR sniper (mean +0.0022, sd 0.010 -> t ~ +4.4)
        # Trial 1: high-variance noisy trial (mean +0.0025, sd 0.120 -> t ~ +0.4, larger raw mean!)
        # Trial 2..4: deeply negative dead-end trials (mean -0.015, sd 0.020 -> t ~ -15)
        mat = np.zeros((5, t_days), dtype=np.float64)
        mat[0] = rng.normal(0.0022, 0.010, size=t_days)
        mat[1] = rng.normal(0.0025, 0.120, size=t_days)
        for k in (2, 3, 4):
            mat[k] = rng.normal(-0.0150, 0.020, size=t_days)
        # Ensure Trial 1 has slightly higher raw mean than Trial 0 so raw WRC picks wrong trial
        mat[1] += (float(np.mean(mat[0])) + 0.0010 - float(np.mean(mat[1])))

        res = white_reality_check_stationary_bootstrap(mat, avg_block_len=5.0, n_boot=1000, seed=58602)
        self.assertTrue(res["valid"])
        self.assertEqual(res["raw_best_trial_idx"], 1)           # Raw unstudentized picks noisy Trial 1
        self.assertEqual(res["best_trial_idx"], 0)               # Studentized picks genuine sniper Trial 0!
        self.assertGreater(res["raw_wrc_p_value"], 0.15)         # Raw WRC drowned by high-variance Trial 1
        self.assertLess(res["studentized_wrc_p_value"], 0.01)    # Studentized WRC cleanly detects Trial 0!
        self.assertLessEqual(res["hansen_spa_p_value"], res["studentized_wrc_p_value"])
        self.assertGreaterEqual(res["hansen_spa_n_excluded_deep_negative"], 3)
        self.assertEqual(len(res["per_trial_studentized_t"]), 5)

        # End-to-end matched-coverage MA60 + ledger WRC check (n=1900 so MA600 warms before fold 0 train end)
        s_tr = {
            "DCE.p": _make_synthetic_series(n=1900, tf="60m", code="DCE.p", seed=58610, start_ts=_wts(2024, 1, 2, 9, 0), drift=0.0012),
            "INE.sc": _make_synthetic_series(n=1900, tf="60m", code="INE.sc", seed=58611, start_ts=_wts(2024, 1, 2, 9, 0), drift=0.0012),
        }
        rep, bnd = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B", "C"), backend="hgb",
            train_start_year=2024, train_end_year=2024, n_folds=2, target_coverage=0.10,
        )
        self.assertIn("daily_excess_vs_ma60_matched_by_day", rep)
        self.assertIn("daily_bucketing_audit", rep)
        self.assertTrue(rep["daily_bucketing_audit"]["zero_opportunities_dropped"])
        self.assertIsNotNone(bnd.ma60_thr_matched)
        self.assertIsNotNone(bnd.oof_fold_windows)
        self.assertGreaterEqual(len(bnd.oof_fold_windows), 1)
        for fr in rep["fold_reports"]:
            self.assertIn("track_a_train_coverage", fr)
            self.assertIn("ma60_thr_matched", fr)

        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "v586_ledger.jsonl"
            append_experiment_trial_ledger(lp, rep, validation_scheme="standard", label="t_v586")
            wrc = evaluate_trial_ledger_wrc(lp, avg_block_len=5.0, n_boot=300, seed=58603)
            self.assertTrue(wrc["valid"])
            self.assertTrue(wrc["vs_zero"]["valid"])
            self.assertTrue(wrc["vs_ma60_fixed10"]["valid"])
            self.assertTrue(wrc["vs_ma60_matched"]["valid"])
            self.assertEqual(wrc["best_vs_ma60_matched_label"], "t_v586")

    def test_46_v586_strict_oof_fold_contract_audit_and_loso_cluster_summary(self) -> None:
        """[v5.8.6]: Strict OOF fold-bundle contract audit skips train-only years, blocks leakage, & LOSO emits per-sector clusters."""
        import pandas as pd

        # 1) Build synthetic domestic series (n=2200 so MA600 warms well before fold 0 & fold 1)
        s_tr = {
            "CZCE.OI": _make_synthetic_series(n=2200, tf="60m", code="CZCE.OI", sector="Oils_Agri", seed=58620, start_ts=_wts(2023, 1, 3, 9, 0), drift=0.0008),
            "INE.sc": _make_synthetic_series(n=2200, tf="60m", code="INE.sc", sector="Energy_Chem", seed=58621, start_ts=_wts(2023, 1, 3, 9, 0), drift=0.0008),
        }
        rep, bundle = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B", "C"), backend="hgb",
            train_start_year=2023, train_end_year=2024, n_folds=2, target_coverage=0.35,
        )
        self.assertIsNotNone(bundle.oof_fold_windows)
        self.assertEqual(len(bundle.oof_fold_windows), 2)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Write synthetic index + contract spanning full 2023-2024 range
            idx_dir = root / "session_bars" / "futures_index" / "CZCE_OI"
            idx_dir.mkdir(parents=True)
            ser_oi = s_tr["CZCE.OI"]
            df_idx = pd.DataFrame({
                "open_ts": ser_oi.open_ts - SHANGHAI_UTC_OFFSET_SEC,
                "close_ts": ser_oi.close_ts - SHANGHAI_UTC_OFFSET_SEC,
                "open": ser_oi.open, "high": ser_oi.high, "low": ser_oi.low, "close": ser_oi.close,
            })
            df_idx.to_parquet(idx_dir / "60m.parquet", index=False)

            c_dir = root / "raw_tq" / "futures_contracts" / "CZCE_OI" / "CZCE_OI2405"
            c_dir.mkdir(parents=True)
            df_c = pd.DataFrame({
                "datetime": (ser_oi.open_ts - SHANGHAI_UTC_OFFSET_SEC) * 10**9,
                "open": ser_oi.open, "high": ser_oi.high, "low": ser_oi.low, "close": ser_oi.close,
            })
            df_c.to_parquet(c_dir / "60m.parquet", index=False)

            cq_dir = root / "manifests" / "cont_quotes"
            cq_dir.mkdir(parents=True)
            # Single residency spanning early train window + validation fold windows
            cq_rows = [
                {"date": (dt.date(2023, 1, 3) + dt.timedelta(days=k)).isoformat() + "T00:00:00", "KQ.m@CZCE.OI": "CZCE.OI2405"}
                for k in range(420)
            ]
            (cq_dir / "CZCE_OI.json").write_text(json.dumps(cq_rows), encoding="utf-8")

            res_oof = run_contract_execution_audit(
                bundle, root, symbols=["CZCE.OI"], eval_start_date="2023-01-01", eval_end_date="2024-12-31",
                use_oof_fold_bundles=True,
            )
            self.assertEqual(res_oof["evaluation_mode"], "strict_oof_fold_bundles")
            self.assertGreater(res_oof["oof_fold_audit"]["oof_bars_scored"], 0)
            self.assertGreater(res_oof["oof_fold_audit"]["oof_bars_skipped_outside_val_folds"], 0)

            # Leakage guard: tampering a fold bundle's max_train_close_ts into its own validation window MUST raise!
            bad_bundle = type(bundle)(**bundle.__dict__)
            bad_fb = type(bundle)(**{**bundle.oof_fold_windows[0]["bundle"].__dict__, "max_train_close_ts": int(bundle.oof_fold_windows[0]["val_end_ts"])})
            bad_bundle.oof_fold_windows = [{**bundle.oof_fold_windows[0], "bundle": bad_fb}] + list(bundle.oof_fold_windows[1:])
            with self.assertRaises(DataBoundaryViolation):
                run_contract_execution_audit(
                    bad_bundle, root, symbols=["CZCE.OI"], eval_start_date="2023-01-01", eval_end_date="2024-12-31",
                    use_oof_fold_bundles=True,
                )

        # 2) LOSO-WF emits per-sector cluster scorecard fields
        loso_rep = run_loso_walk_forward_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B"), backend="hgb",
            train_start_year=2023, train_end_year=2024, n_folds=2, target_coverage=0.25, n_boot=100,
        )
        self.assertIn("daily_excess_vs_ma60_matched_by_day", loso_rep)
        for sec, row in loso_rep["per_sector_loso_summary"].items():
            self.assertIn("n_clusters", row)
            self.assertIn("cluster_net_win_rate_1t", row)
            self.assertIn("cluster_expectancy_net_1t_sigma", row)
            self.assertIn("cluster_expectancy_net_2t_sigma", row)

    def test_47_v586_allow_2025_oot_cli_alias_blocks_2026(self) -> None:
        """[v5.8.6]: CLI `--allow-2025-oot` unlocks authorized <=2025-12-31 contract_audit while strictly blocking 2026."""
        import pandas as pd
        from quant_lib.self_learner.pipeline import main as cli_main

        s_tr = {
            "CZCE.OI": _make_synthetic_series(n=1000, tf="60m", code="CZCE.OI", sector="Oils_Agri", seed=58630, start_ts=_wts(2024, 1, 2, 9, 0)),
            "INE.sc": _make_synthetic_series(n=1000, tf="60m", code="INE.sc", sector="Energy_Chem", seed=58631, start_ts=_wts(2024, 1, 2, 9, 0)),
        }
        _, bundle = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B"), backend="hgb",
            train_start_year=2024, train_end_year=2024, n_folds=2, target_coverage=0.25,
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mpath = save_frozen_step_a_bundle(bundle, root / "frozen", prefix="b2024")
            idx_dir = root / "session_bars" / "futures_index" / "CZCE_OI"
            idx_dir.mkdir(parents=True)
            s_25 = _make_synthetic_series(n=950, tf="60m", code="CZCE.OI", sector="Oils_Agri", seed=58632, start_ts=_wts(2024, 11, 1, 9, 0))
            pd.DataFrame({
                "open_ts": s_25.open_ts - SHANGHAI_UTC_OFFSET_SEC,
                "close_ts": s_25.close_ts - SHANGHAI_UTC_OFFSET_SEC,
                "open": s_25.open, "high": s_25.high, "low": s_25.low, "close": s_25.close,
            }).to_parquet(idx_dir / "60m.parquet", index=False)
            c_dir = root / "raw_tq" / "futures_contracts" / "CZCE_OI" / "CZCE_OI2505"
            c_dir.mkdir(parents=True)
            pd.DataFrame({
                "datetime": (s_25.open_ts - SHANGHAI_UTC_OFFSET_SEC) * 10**9,
                "open": s_25.open, "high": s_25.high, "low": s_25.low, "close": s_25.close,
            }).to_parquet(c_dir / "60m.parquet", index=False)
            cq_dir = root / "manifests" / "cont_quotes"
            cq_dir.mkdir(parents=True)
            cq_rows = [
                {"date": (dt.date(2025, 1, 2) + dt.timedelta(days=k)).isoformat() + "T00:00:00", "KQ.m@CZCE.OI": "CZCE.OI2505"}
                for k in range(30)
            ]
            (cq_dir / "CZCE_OI.json").write_text(json.dumps(cq_rows), encoding="utf-8")

            # 1) `--allow-2025-oot` MUST reject any 2026 eval_end_date or 2026 data_cutoff!
            with self.assertRaises(DataBoundaryViolation):
                cli_main([
                    "--mode", "contract_audit", "--frozen-manifest", str(mpath), "--tq-archive-dir", str(root),
                    "--eval-symbols", "CZCE.OI", "--eval-start-date", "2025-01-01", "--eval-end-date", "2026-01-10",
                    "--allow-2025-oot", "--data-cutoff", "2025-12-31 23:59:59", "--out-dir", str(root / "out_bad1"),
                ])
            with self.assertRaises(DataBoundaryViolation):
                cli_main([
                    "--mode", "contract_audit", "--frozen-manifest", str(mpath), "--tq-archive-dir", str(root),
                    "--eval-symbols", "CZCE.OI", "--eval-start-date", "2025-01-01", "--eval-end-date", "2025-12-31",
                    "--allow-2025-oot", "--data-cutoff", "2026-01-05 15:00:00", "--out-dir", str(root / "out_bad2"),
                ])

            # 2) `--allow-2025-oot` succeeds strictly on <= 2025-12-31!
            rc = cli_main([
                "--mode", "contract_audit", "--frozen-manifest", str(mpath), "--tq-archive-dir", str(root),
                "--eval-symbols", "CZCE.OI", "--eval-start-date", "2025-01-01", "--eval-end-date", "2025-12-31",
                "--allow-2025-oot", "--data-cutoff", "2025-12-31 23:59:59", "--out-dir", str(root / "out_ok"),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue((root / "out_ok" / "contract_audit_60m_sym_1_1_hgb.json").is_file())

    def test_48_v590_ratchet_monotonic_non_retreat_next_bar_delay_and_gap_realism(self) -> None:
        """[v5.9.0]: Ratchet never retreats, bar-k close update only applies on bar k+1, gap past SL fills at real open, & NoOp matches labels.py."""
        from quant_lib.self_learner.exit_learner import (
            NoOpStopRatchet,
            ParametricStopRatchet,
            simulate_dynamic_ratchet_trade,
        )

        spec = InstrumentCostSpec("SHFE.au", "au", tick=0.02, sector="Precious_Metals", fee_intraday_ticks=0.5, fee_overnight_ticks=1.0)
        n = 25
        ts = _wts(2024, 5, 6, 9, 0) + np.arange(n, dtype=np.int64) * 7200
        # Entry at bar 5 close = 500.0, s_log = 0.02 -> 1R = 0.75 * 0.02 = 0.015 log return (~7.5 RMB), TP = +2R = +0.030 (~515.23)
        o_p = np.full(n, 500.0, dtype=np.float64)
        h_p = np.full(n, 501.0, dtype=np.float64)
        l_p = np.full(n, 499.0, dtype=np.float64)
        c_p = np.full(n, 500.0, dtype=np.float64)

        # Bar 6 (k=1): dips early to 497.0 (-0.40R), then surges to 511.0 (+1.45R > be_trigger 1.25R) and closes at 509.0 (+1.19R).
        # CRITICAL: A retroactive bug would hit +0.10R stop on bar 6's 497.0 low; causal k+1 delay MUST NOT exit on bar 6!
        o_p[6], l_p[6], h_p[6], c_p[6] = 500.0, 497.0, 511.0, 509.0
        # Bar 7 (k=2): holds at 507.0 (+0.93R), MFE stays +1.45R; malicious oscillating policy tries to loosen stop back to -0.95R!
        o_p[7], l_p[7], h_p[7], c_p[7] = 508.5, 506.0, 509.5, 507.0
        # Bar 8 (k=3): overnight crash gap opening directly at 485.0 (-2.03R, far below +0.20R ratchet stop!).
        # CRITICAL: MUST fill at real gap open 485.0 (NOT idealized +0.20R stop price ~501.50)!
        o_p[8], l_p[8], h_p[8], c_p[8] = 485.0, 483.0, 487.0, 484.0

        ser = build_ohlc_series_from_arrays("KQ.i@SHFE.au", "120m", ts, o_p, h_p, l_p, c_p, spec, close_ts=ts + 7200, is_24x7=False)

        class _MaliciousRetreatingPolicy:
            policy_name = "malicious_retreat"

            def propose_stop_r(self, *, step_k: int, feat_vec: np.ndarray, active_sl_r: float, exante_cost_1t_r: float) -> float:
                if step_k == 1:
                    return 0.20  # Tighten to +0.20R after bar 6 close
                return -0.95     # Illegal attempt to retreat stop back to -0.95R after bar 7 close!

            def to_spec_dict(self) -> dict:
                return {"family": "test"}

        sim = simulate_dynamic_ratchet_trade(
            ser, 5, direction=1, sigma_log_entry=0.02, policy=_MaliciousRetreatingPolicy(),
            barrier=BARRIER_CLEAN_15_075, eval_horizon=8, entry_mode="signal_close",
        )
        # Bar 6 had -1.0R active; Bar 7 had +0.20R active; Bar 8 MUST STILL have +0.20R active (non-retreat!)
        self.assertEqual(len(sim.stop_path_r), 3)
        self.assertAlmostEqual(sim.stop_path_r[0], -1.0, places=12)
        self.assertAlmostEqual(sim.stop_path_r[1], 0.20, places=12)
        self.assertAlmostEqual(sim.stop_path_r[2], 0.20, places=12)  # Zero retreat!
        self.assertEqual(sim.exit_idx, 8)                             # Did NOT retroactively exit on bar 6!
        self.assertEqual(sim.exit_reason, "ratchet_gap")
        self.assertAlmostEqual(sim.exit_price, 485.0, places=12)      # Exact real gap open fill, zero idealization!
        self.assertLess(sim.gross_r, -1.95)
        self.assertGreater(sim.stop_overshoot_r, 2.15)

        # Verify NoOpStopRatchet matches labels.py compute_barrier_outcomes bit-for-bit (< 1e-12)
        ser_syn = _make_synthetic_series(n=400, tf="60m", code="DCE.m", seed=59001, start_ts=_wts(2024, 1, 3, 9, 0))
        ff_syn = compute_feature_frame(ser_syn, include_families=("A", "B"))
        lo_syn = compute_barrier_outcomes(ser_syn, ff_syn.robust_vol_log, direction=1, barrier=BARRIER_CLEAN_15_075, horizons=(8,))
        so_syn = compute_barrier_outcomes(ser_syn, ff_syn.robust_vol_log, direction=-1, barrier=BARRIER_CLEAN_15_075, horizons=(8,))
        checked = 0
        for idx_i in range(80, 360, 9):
            if not np.isfinite(ff_syn.robust_vol_log[idx_i]) or ser_syn.is_limit_lock[idx_i]:
                continue
            for d_chk, tbl in ((1, lo_syn), (-1, so_syn)):
                if not tbl.fillable_by_h[8][idx_i]:
                    continue
                s_noop = simulate_dynamic_ratchet_trade(
                    ser_syn, idx_i, d_chk, float(ff_syn.robust_vol_log[idx_i]),
                    policy=NoOpStopRatchet(), barrier=BARRIER_CLEAN_15_075, eval_horizon=8, entry_mode="signal_close",
                )
                self.assertEqual(s_noop.exit_code, int(tbl.event_code_by_h[8][idx_i]))
                self.assertEqual(s_noop.parent_exit_close_ts, int(tbl.actual_exit_ts_by_h[8][idx_i]))
                self.assertLessEqual(s_noop.actual_exit_ts, s_noop.parent_exit_close_ts)
                if s_noop.exit_reason in ("tp_gap", "sl_gap") and not s_noop.limit_deferred:
                    self.assertEqual(s_noop.actual_exit_ts, int(ser_syn.open_ts[s_noop.exit_idx]))
                self.assertAlmostEqual(s_noop.net_1t_sigma, float(tbl.net_ret_1t_by_h[8][idx_i]), places=12)
                self.assertAlmostEqual(s_noop.net_2t_sigma, float(tbl.net_ret_2t_by_h[8][idx_i]), places=12)
                checked += 1
        self.assertGreater(checked, 40)

    def test_49_v590_exact_log_mirror_symmetry_and_nested_pure_oof_purge(self) -> None:
        """[v5.9.0]: 100% (<1e-13) log-reflection mirror symmetry on Parametric & Hazard ratchets + purged Nested-OOF + FrozenPhase2Bundle."""
        from quant_lib.self_learner.exit_learner import (
            FrozenPhase2Bundle,
            HazardModelStopRatchet,
            ParametricStopRatchet,
            build_precomputed_entry_episode,
            load_verified_frozen_phase2_bundle,
            run_nested_expanding_oof_exit_learning,
            save_frozen_phase2_bundle,
            simulate_dynamic_ratchet_trade,
        )

        ser = _make_synthetic_series(n=450, tf="60m", code="SHFE.cu", seed=59002, start_ts=_wts(2023, 2, 1, 9, 0), vol=0.012)
        o_r, h_r, l_r, c_r = reflect_ohlc_prices(ser.open, ser.high, ser.low, ser.close)
        ser_r = build_ohlc_series_from_arrays(ser.symbol, ser.timeframe, ser.open_ts, o_r, h_r, l_r, c_r, ser.cost_spec, is_24x7=True, has_price_limits=False)
        ser_f = build_ohlc_series_from_arrays(ser.symbol, ser.timeframe, ser.open_ts, ser.open, ser.high, ser.low, ser.close, ser.cost_spec, is_24x7=True, has_price_limits=False)
        ff_f = compute_feature_frame(ser_f, include_families=("A",))
        ff_r = compute_feature_frame(ser_r, include_families=("A",))

        param_pol = ParametricStopRatchet(stall_min_step=2, stall_mfe_cap_r=0.35, stall_sl_r=-0.55, be_trigger_mfe_r=1.10, be_lock_offset_r=0.15)
        wide_param_pol = ParametricStopRatchet(
            stall_min_step=2, stall_mfe_cap_r=0.35, stall_sl_r=-0.55,
            be_trigger_mfe_r=0.0, post_2r_floor_r=0.85, tp_cap_r=5.5, trail_drawback_r=1.8, max_hold_bars=16,
        )
        with self.assertRaises(ValueError):
            ParametricStopRatchet(tp_cap_r=1.5)  # Lowering +2.0R (+1.5sigma) TP upper bound is strictly forbidden!

        # Also build a non-trivial HazardModelStopRatchet from paired episodes
        eps_train = []
        for idx_i in range(80, 320, 6):
            if np.isfinite(ff_f.robust_vol_log[idx_i]):
                eps_train.append(build_precomputed_entry_episode(ser_f, idx_i, 1, float(ff_f.robust_vol_log[idx_i]), fold_val_year=2023))
                eps_train.append(build_precomputed_entry_episode(ser_r, idx_i, -1, float(ff_r.robust_vol_log[idx_i]), fold_val_year=2023))

        from quant_lib.self_learner.exit_learner import fit_hazard_ratchet_on_oof_episodes
        haz_pol, _ = fit_hazard_ratchet_on_oof_episodes(eps_train)

        for pol in (param_pol, wide_param_pol, haz_pol):
            for idx_i in range(325, 425, 5):
                s_l = float(ff_f.robust_vol_log[idx_i])
                s_s = float(ff_r.robust_vol_log[idx_i])
                self.assertLess(abs(s_l - s_s), 1e-13)
                feats_l: list[tuple[int, np.ndarray]] = []
                feats_s: list[tuple[int, np.ndarray]] = []
                # Set 0 commission spec to test pure log-price ratchet & gross_r mirror identity (< 1e-13)
                zero_spec = InstrumentCostSpec("SYM", "SYM", tick=1e-6, sector="Metals_NewEnergy", fee_intraday_ticks=0.0, fee_overnight_ticks=0.0, primary_roundtrip_price=0.0, stress_roundtrip_price=0.0)
                sf0 = build_ohlc_series_from_arrays("SYM", "60m", ser_f.open_ts, ser_f.open, ser_f.high, ser_f.low, ser_f.close, zero_spec, is_24x7=True, has_price_limits=False)
                sr0 = build_ohlc_series_from_arrays("SYM", "60m", ser_r.open_ts, ser_r.open, ser_r.high, ser_r.low, ser_r.close, zero_spec, is_24x7=True, has_price_limits=False)
                sim_long = simulate_dynamic_ratchet_trade(sf0, idx_i, 1, s_l, policy=pol, record_step_features=feats_l)
                sim_short = simulate_dynamic_ratchet_trade(sr0, idx_i, -1, s_s, policy=pol, record_step_features=feats_s)
                self.assertEqual(sim_long.exit_idx, sim_short.exit_idx)
                self.assertEqual(sim_long.exit_code, sim_short.exit_code)
                self.assertEqual(sim_long.exit_reason, sim_short.exit_reason)
                self.assertEqual(len(sim_long.stop_path_r), len(sim_short.stop_path_r))
                for a_r, b_r in zip(sim_long.stop_path_r, sim_short.stop_path_r):
                    self.assertLess(abs(a_r - b_r), 1e-13)
                self.assertLess(abs(sim_long.gross_r - sim_short.gross_r), 1e-13)
                for (kl, vl), (ks, vs) in zip(feats_l, feats_s):
                    self.assertEqual(kl, ks)
                    self.assertLess(float(np.max(np.abs(vl - vs))), 1e-13)

        # Verify Nested-OOF cross-year boundary purge + FrozenPhase2Bundle SHA256 lock
        v2024_start = _wts(2024, 1, 1, 0, 0)
        # Create 30 episodes in 2023, with 1 straddling episode entering Dec 31 2023 and exiting Jan 2 2024
        ts_cross = _wts(2023, 12, 20, 9, 0) + np.arange(120, dtype=np.int64) * 14400
        ser_cross = _make_synthetic_series(n=120, tf="240m", code="SHFE.cu", seed=59003, start_ts=int(ts_cross[0]))
        eps_nested = []
        for k_e in range(5, 80, 2):
            ep_obj = build_precomputed_entry_episode(ser_cross, k_e, 1 if k_e % 4 == 0 else -1, 0.015, fold_val_year=2023 if ser_cross.close_ts[k_e] < v2024_start else 2024)
            eps_nested.append(ep_obj)
        straddler = [e for e in eps_nested if e.decision_close_ts < v2024_start and e.baseline_sim.actual_exit_ts > v2024_start]
        self.assertGreaterEqual(len(straddler), 1)
        fold_wins = [
            {"val_year": 2023, "val_start_ts": _wts(2023, 1, 1, 0, 0), "val_end_ts": v2024_start},
            {"val_year": 2024, "val_start_ts": v2024_start, "val_end_ts": _wts(2025, 1, 1, 0, 0)},
        ]
        nested_res = run_nested_expanding_oof_exit_learning(eps_nested, fold_wins)
        n_before_2024 = sum(1 for e in eps_nested if e.decision_close_ts < v2024_start)
        # Fold 0 (2023, 0 prior folds) MUST strictly use zero-parameter NoOpStopRatchet (zero hindsight cold-start prior!)
        self.assertTrue(bool(nested_res["fold_diagnostics"][0]["parametric_fit"].get("cold_start_noop")))
        self.assertEqual(nested_res["parametric_policy_by_year"][2023].policy_name, "noop_fixed_barrier")
        # Purged train count for 2024 MUST strictly exclude the straddling trade(s)!
        self.assertEqual(nested_res["fold_diagnostics"][1]["n_train_purged_oof"], n_before_2024 - len(straddler))

        with tempfile.TemporaryDirectory() as td:
            p2_bnd = FrozenPhase2Bundle(
                schema="self_learner_v5_9_0_frozen_phase2_bundle",
                version="5.9.0",
                phase1_manifest_sha256="eb538654" * 8,
                phase1_bundle_sha256="fc798343" * 8,
                timeframe="120m",
                barrier=BARRIER_CLEAN_15_075,
                eval_horizon=8,
                entry_mode="signal_close",
                train_oof_start_year=2020,
                train_oof_end_year=2024,
                max_train_close_ts=1735658100,
                data_cutoff="2024-12-31 23:59:59",
                selected_family="parametric",
                exit_policy=param_pol,
                portfolio_risk_config={"max_sector_risk_units": 2.0, "max_pair_risk_units": 1.0},
            )
            mp2 = save_frozen_phase2_bundle(p2_bnd, Path(td))
            loaded_p2, sha_p2 = load_verified_frozen_phase2_bundle(mp2)
            self.assertEqual(len(sha_p2), 64)
            self.assertEqual(loaded_p2.exit_policy.policy_name, param_pol.policy_name)
            self.assertEqual(loaded_p2.parent_entry_manifest_sha256, "eb538654" * 8)
            raw_mp2 = json.loads(mp2.read_text(encoding="utf-8"))
            self.assertEqual(raw_mp2["manifest"]["parent_entry_manifest_sha256"], "eb538654" * 8)

            # Bloodline mismatch MUST raise DataBoundaryViolation
            with self.assertRaises(DataBoundaryViolation):
                FrozenPhase2Bundle(**{**p2_bnd.__dict__, "parent_entry_manifest_sha256": "deadbeef" * 8})

            # Vault guard: >= 2025 max_train_close_ts MUST raise DataBoundaryViolation
            bad_p2 = FrozenPhase2Bundle(**{**p2_bnd.__dict__, "max_train_close_ts": DESIGN_2025_START_TS})
            with self.assertRaises(DataBoundaryViolation):
                save_frozen_phase2_bundle(bad_p2, Path(td), prefix="bad2025")

    def test_50_v590_portfolio_concurrency_caps_5m_contract_fallback_and_gap_sizing(self) -> None:
        """[v5.9.0]: Pair (<=1.0), sector (<=2.0), & same-symbol caps; Probes_3 blacklist; gap -4.89R -> -2.445% equity; 5m->120m contract fallback."""
        import pandas as pd
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            UNCONSTRAINED_G0_RISK_CONFIG,
            run_portfolio_simulation,
        )

        def _mk_sim(sym: str, sec: str, t_in: int, t_out: int, r1: float) -> Phase2TradeSimulation:
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=4,
                decision_close_ts=t_in, entry_ts=t_in, actual_exit_ts=t_out, direction=1,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=4, exit_code=1 if r1 > 0 else -1, exit_reason="tp_hit" if r1 > 0 else "sl_gap",
                ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
                bar_close_mtm_r=((t_out, r1),), gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75,
                net_2t_sigma=(r1 - 0.05) * 0.75, gross_r=r1, net_1t_r=r1, net_2t_r=r1 - 0.05,
                mfe_r=max(0.0, r1), mae_r=max(0.0, -r1), stop_overshoot_r=max(0.0, -1.0 - r1),
                entry_edge_score=0.30,
            )

        t0 = _wts(2024, 3, 4, 15, 0)
        t1 = _wts(2024, 3, 5, 15, 0)
        t2 = _wts(2024, 3, 8, 15, 0)
        t2_next = _wts(2024, 3, 11, 15, 0)
        t3 = _wts(2024, 3, 12, 15, 0)

        cands = [
            # 1) Simultaneous SHFE.au + SHFE.ag at t0 -> MUST split 0.5 + 0.5 = 1.0 unit (pair cap <= 1.0)
            _mk_sim("SHFE.au", "Precious_Metals", t0, t2, 2.0),
            _mk_sim("SHFE.ag", "Precious_Metals", t0, t2, 2.0),
            # 2) Same-symbol duplicate SHFE.au at t1 while t0..t2 still open -> MUST block!
            _mk_sim("SHFE.au", "Precious_Metals", t1, t2, 1.5),
            # 3) 4 overlapping Energy_Chem trades at t1 -> sector cap MUST clamp total concurrent units to 2.0 (0.5 each)!
            _mk_sim("INE.sc", "Energy_Chem", t1, t2, 1.0),
            _mk_sim("CZCE.TA", "Energy_Chem", t1, t2, 1.0),
            _mk_sim("CZCE.MA", "Energy_Chem", t1, t2, 1.0),
            _mk_sim("DCE.eg", "Energy_Chem", t1, t2, 1.0),
            # 4) Isolated -4.89R overnight gap crash on next trading day t2_next -> at 0.50% risk/1R, drops equity by exact 2.445%!
            _mk_sim("SHFE.cu", "Metals_NewEnergy", t2_next, t3, -4.89),
        ]
        rep_c = run_portfolio_simulation(cands, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-03-01", eval_end_date="2024-03-20")
        rep_g0 = run_portfolio_simulation(cands, config=UNCONSTRAINED_G0_RISK_CONFIG, eval_start_date="2024-03-01", eval_end_date="2024-03-20")

        self.assertEqual(rep_c["execution_counts"]["blocked_breakdown"]["same_symbol_open"], 1)
        self.assertAlmostEqual(rep_c["execution_counts"]["peak_concurrent_by_sector"]["Precious_Metals"], 1.0, places=9)
        self.assertAlmostEqual(rep_c["execution_counts"]["peak_concurrent_by_sector"]["Energy_Chem"], 2.0, places=9)
        self.assertAlmostEqual(rep_g0["execution_counts"]["peak_concurrent_by_sector"]["Energy_Chem"], 4.0, places=9)
        self.assertAlmostEqual(rep_c["account_metrics_7"]["max_dd_pct"], 4.89 * 0.005, places=6)

        # Probes_3 blacklist guard
        with self.assertRaises(DataBoundaryViolation):
            run_portfolio_simulation([_mk_sim("CZCE.AP", "Oils_Agri", t0, t2, 1.0)], eval_start_date="2024-03-01", eval_end_date="2024-03-20")

        # 5m.parquet -> 120m session-bar synthesis exactness & fallback in run_contract_execution_audit
        from quant_lib.self_learner.data_guard import aggregate_1m_df_to_session_bars, aggregate_intraday_df_to_session_bars
        # Build 3 days of synthetic 1m bars (09:00..10:15 = 75m, 10:30..11:30 = 60m, 13:30..15:00 = 90m -> 225m/day)
        rows_1m = []
        px = 1000.0
        for d_i in range(3):
            base_d = _wts(2024, 4, 8 + d_i, 0, 0) - SHANGHAI_UTC_OFFSET_SEC
            for seg_s, seg_len in ((9 * 3600, 75), (10 * 3600 + 1800, 60), (13 * 3600 + 1800, 90)):
                for m_i in range(seg_len):
                    t_ns = (base_d + seg_s + m_i * 60) * 10**9
                    px += 0.2
                    rows_1m.append((t_ns, px, px + 0.5, px - 0.5, px + 0.1))
        df_1m = pd.DataFrame(rows_1m, columns=["datetime", "open", "high", "low", "close"])
        # Derive exact 5m bars from df_1m
        df_1m_g = df_1m.assign(_b5=df_1m["datetime"] // (300 * 10**9))
        df_5m = df_1m_g.groupby("_b5", sort=True).agg(
            datetime=("datetime", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last")
        ).reset_index(drop=True)

        agg1 = aggregate_1m_df_to_session_bars(df_1m, 120)
        agg5 = aggregate_intraday_df_to_session_bars(df_5m, 120, sub_minutes=5)
        df_1m_g15 = df_1m.assign(_b15=df_1m["datetime"] // (900 * 10**9))
        df_15m = df_1m_g15.groupby("_b15", sort=True).agg(
            datetime=("datetime", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last")
        ).reset_index(drop=True)
        agg15 = aggregate_intraday_df_to_session_bars(df_15m, 120, sub_minutes=15)
        self.assertEqual(len(agg1), len(agg5))
        self.assertEqual(len(agg1), len(agg15))
        self.assertTrue(np.array_equal(agg1["open_ts"].to_numpy(), agg5["open_ts"].to_numpy()))
        self.assertTrue(np.array_equal(agg1["close_ts"].to_numpy(), agg5["close_ts"].to_numpy()))
        self.assertTrue(np.array_equal(agg1["open_ts"].to_numpy(), agg15["open_ts"].to_numpy()))
        self.assertTrue(np.array_equal(agg1["close_ts"].to_numpy(), agg15["close_ts"].to_numpy()))
        self.assertLess(float(np.max(np.abs(agg1[["open", "high", "low", "close"]].to_numpy() - agg5[["open", "high", "low", "close"]].to_numpy()))), 1e-12)
        self.assertLess(float(np.max(np.abs(agg1[["open", "high", "low", "close"]].to_numpy() - agg15[["open", "high", "low", "close"]].to_numpy()))), 1e-12)

        from quant_lib.self_learner.portfolio_sim import compute_paired_right_tail_retention
        base_rt = [_mk_sim(f"SHFE.cu", "Metals_NewEnergy", t0 + k * 86400, t2 + k * 86400, float(k - 5)) for k in range(20)]
        cand_rt = [_mk_sim(f"SHFE.cu", "Metals_NewEnergy", t0 + k * 86400, t2 + k * 86400, float(k - 5) * 1.2) for k in range(20)]
        rt_audit = compute_paired_right_tail_retention(base_rt, cand_rt)
        self.assertAlmostEqual(rt_audit["top10pct_realized_net_1t_r_retention"], 1.2, places=9)
        self.assertAlmostEqual(rt_audit["top5pct_realized_net_1t_r_retention"], 1.2, places=9)

    def test_51_v591_post2r_floor_subbar_3locks_slot_release_unprot_cap_20d_throttle_and_attribution(self) -> None:
        """[v5.9.1]: Post-2R profit floor never turns into loss; 2-tick doji non-singular; subbar 3-lock missing-bar penalty;
        exact 5m subbar slot release; unprotected <=5.0 cap + cost-protected recognition; 20d rolling throttle; slot vs paired bootstrap."""
        from quant_lib.self_learner.exit_learner import (
            ParametricStopRatchet,
            Phase2TradeSimulation,
            simulate_dynamic_ratchet_trade,
        )
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            UNCONSTRAINED_G0_RISK_CONFIG,
            compare_portfolio_arms,
            compute_paired_exit_bootstrap_test,
            run_portfolio_simulation,
        )

        spec_au = InstrumentCostSpec("SHFE.au", "au", tick=0.02, sector="Precious_Metals", fee_intraday_ticks=0.5, fee_overnight_ticks=1.0)
        n = 20
        ts = _wts(2024, 6, 3, 9, 0) + np.arange(n, dtype=np.int64) * 7200
        o_p = np.full(n, 500.0, dtype=np.float64)
        h_p = np.full(n, 500.5, dtype=np.float64)
        l_p = np.full(n, 499.5, dtype=np.float64)
        c_p = np.full(n, 500.0, dtype=np.float64)

        # 1) Post-2R Profit Floor Test: Entry at bar 4 close = 500.0, s_log = 0.02 -> 1R = 0.015 log (~7.55 RMB), +2R ~ 515.23
        # Bar 5 (k=1): rallies to 517.0 (+2.22R >= 2.0R) and closes strong at 514.0 (+1.84R).
        o_p[5], l_p[5], h_p[5], c_p[5] = 500.2, 499.8, 517.0, 514.0
        # Bar 6 (k=2): opens at 513.5 and crashes V-shaped intraday down to 494.0 (-0.80R)!
        o_p[6], h_p[6], l_p[6], c_p[6] = 513.5, 513.8, 494.0, 495.0
        ser_v = build_ohlc_series_from_arrays("KQ.i@SHFE.au", "120m", ts, o_p, h_p, l_p, c_p, spec_au, close_ts=ts + 7200, is_24x7=False)

        old_vacuum_pol = ParametricStopRatchet(post_2r_floor_r=0.0, tp_cap_r=5.5, trail_drawback_r=2.5, max_hold_bars=16)
        new_floor_pol = ParametricStopRatchet(post_2r_floor_r=0.85, tp_cap_r=5.5, trail_drawback_r=1.8, max_hold_bars=16)
        sim_vac = simulate_dynamic_ratchet_trade(ser_v, 4, 1, 0.02, policy=old_vacuum_pol)
        sim_flr = simulate_dynamic_ratchet_trade(ser_v, 4, 1, 0.02, policy=new_floor_pol)
        # Old vacuum allowed +2.22R winner to ride down to 2.22 - 2.50 = -0.28R loss; v5.9.1 locks +0.85R positive cushion!
        self.assertLess(sim_vac.net_1t_r, -0.25)
        self.assertEqual(sim_flr.exit_idx, 6)
        self.assertEqual(sim_flr.exit_reason, "ratchet_stop")
        self.assertAlmostEqual(sim_flr.gross_r, 0.85, places=6)
        self.assertGreater(sim_flr.net_1t_r, 0.75)

        # 2) 2-tick narrow doji non-singularity check on `wick_against_r` (index 7)
        o_d, h_d, l_d, c_d = np.full(12, 500.0), np.full(12, 500.04), np.full(12, 500.00), np.full(12, 500.00)
        ser_doji = build_ohlc_series_from_arrays("KQ.i@SHFE.au", "120m", ts[:12], o_d, h_d, l_d, c_d, spec_au, close_ts=ts[:12] + 7200, is_24x7=False)
        doji_feats: list[tuple[int, np.ndarray]] = []
        simulate_dynamic_ratchet_trade(ser_doji, 2, 1, 0.02, record_step_features=doji_feats)
        self.assertEqual(len(doji_feats[0][1]), 10)
        self.assertLess(abs(float(doji_feats[0][1][7])), 0.05)  # ~2 ticks / 7.5 RMB << 0.05 (eliminates +1.0 doji singularity!)

        # 3) Sub-Bar 3-Lock Missing-Bar Conservative Penalty (E-1) & Exact 5m Sub-Bar Exit Timestamp (E-2)
        b_open = _wts(2024, 6, 10, 9, 0)
        p_ots = np.array([b_open - 7200, b_open, b_open + 7200], dtype=np.int64)
        p_cts = p_ots + 7200
        # Entry at bar 0 close = 500.0, s_log = 0.02 -> initial SL = 500 * exp(-0.015) = 492.556
        po = np.array([500.0, 499.0, 495.0])
        ph = np.array([500.5, 499.5, 496.0])
        pl = np.array([499.5, 490.0, 494.0])
        pc = np.array([500.0, 494.0, 495.0])
        ser_p = build_ohlc_series_from_arrays("KQ.i@SHFE.au", "120m", p_ots, po, ph, pl, pc, spec_au, close_ts=p_cts, is_24x7=True)

        # Build 24 intact 5m sub-bars inside [b_open, b_open + 7200], touching SL (~492.56) on sub-bar k=2 (09:10..09:15)
        s_ots = b_open + np.arange(24, dtype=np.int64) * 300
        s_cts = s_ots + 300
        so = np.full(24, 495.0)
        sh = np.full(24, 495.5)
        sl_arr = np.full(24, 494.5)
        sc = np.full(24, 494.8)
        so[0], sh[0] = 499.0, 499.5
        sl_arr[2], sc[2] = 490.0, 491.0  # Hits SL on 3rd 5m sub-bar closing at b_open + 900!
        sl_arr[-1], sc[-1] = 493.8, 494.0
        sub_clean = build_ohlc_series_from_arrays("KQ.i@SHFE.au", "5m", s_ots, so, sh, sl_arr, sc, spec_au, close_ts=s_cts, is_24x7=True)

        sim_clean = simulate_dynamic_ratchet_trade(ser_p, 0, 1, 0.02, sub_series=sub_clean)
        self.assertFalse(sim_clean.subbar_incomplete_penalized)
        self.assertEqual(sim_clean.actual_exit_ts, int(s_cts[2]))  # Exact 09:15 5m exit timestamp (< 11:00 parent close)!
        self.assertEqual(sim_clean.parent_exit_close_ts, int(p_cts[1]))

        # Now delete sub-bar index 5 (internal missing 5m bar!) -> MUST trigger 3-lock failure & conservative penalty!
        keep_m = np.arange(24) != 5
        sub_corrupt = build_ohlc_series_from_arrays(
            "KQ.i@SHFE.au", "5m", s_ots[keep_m], so[keep_m], sh[keep_m], sl_arr[keep_m], sc[keep_m],
            spec_au, close_ts=s_cts[keep_m], is_24x7=True,
        )
        sim_corrupt = simulate_dynamic_ratchet_trade(ser_p, 0, 1, 0.02, sub_series=sub_corrupt)
        self.assertTrue(sim_corrupt.subbar_incomplete_penalized)
        self.assertLessEqual(sim_corrupt.exit_price, 490.0)
        self.assertLess(sim_corrupt.exit_price, sim_clean.exit_price - 2.0)

        # Verify immediate slot release in `portfolio_sim` at parent close `b_open + 7200`:
        # `sim_clean` exited at `b_open + 900`, so a correlated `SHFE.ag` trade arriving at `b_open + 7200` gets full 1.0 unit!
        def _mk_p2_sim(
            sym: str, sec: str, t_in: int, t_out: int, r1: float,
            stop_upds: tuple[tuple[int, float], ...] = (), c1_r: float = 0.08,
        ) -> Phase2TradeSimulation:
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=4,
                decision_close_ts=t_in, entry_ts=t_in, actual_exit_ts=t_out, direction=1,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=4, exit_code=1 if r1 > 0 else -1, exit_reason="tp_hit" if r1 > 0 else "sl_initial",
                ratchet_tightened=bool(stop_upds), final_active_sl_r=stop_upds[-1][1] if stop_upds else -1.0,
                stop_path_r=(-1.0,), bar_close_mtm_r=((t_out, r1),),
                gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75, net_2t_sigma=(r1 - 0.04) * 0.75,
                gross_r=r1, net_1t_r=r1, net_2t_r=r1 - 0.04, mfe_r=max(0.0, r1), mae_r=max(0.0, -r1),
                stop_overshoot_r=0.0, entry_edge_score=0.35, parent_exit_close_ts=t_out,
                exante_cost_1t_r=c1_r, stop_updates_ts_r=stop_upds,
            )

        ag_arrival = _mk_p2_sim("SHFE.ag", "Precious_Metals", int(p_cts[1]), int(p_cts[1]) + 7200, 1.5)
        rep_slot = run_portfolio_simulation(
            [sim_clean, ag_arrival], config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20", include_accepted_ledger=True,
        )
        self.assertEqual(rep_slot["execution_counts"]["n_accepted_trades"], 2)
        self.assertAlmostEqual(rep_slot["_accepted_ledger"][1]["risk_units"], 1.0, places=9)

        # 4) Account-Wide Unprotected Risk Cap (`<= 5.0` units) + Dynamic Cost-Protected Slot Release (P-1)
        ta = _wts(2024, 7, 1, 15, 0)
        tb_block = _wts(2024, 7, 2, 11, 15)
        tc_lock = _wts(2024, 7, 2, 15, 0)
        td_open = _wts(2024, 7, 3, 11, 15)
        te_end = _wts(2024, 7, 8, 15, 0)
        five_sectors = [
            # First position locks +0.85R (> c1_r=0.08) at `tc_lock`!
            _mk_p2_sim("SHFE.au", "Precious_Metals", ta, te_end, 2.0, stop_upds=((tc_lock, 0.85),)),
            _mk_p2_sim("SHFE.rb", "Ferrous", ta, te_end, 1.0),
            _mk_p2_sim("INE.sc", "Energy_Chem", ta, te_end, 1.0),
            _mk_p2_sim("DCE.p", "Oils_Agri", ta, te_end, 1.0),
            _mk_p2_sim("SHFE.cu", "Metals_NewEnergy", ta, te_end, 1.0),
            # Arrives at `tb_block < tc_lock` when all 5 positions are still unprotected -> MUST BE BLOCKED!
            _mk_p2_sim("CFFEX.IF", "Equity_Bond", tb_block, te_end, 1.0),
            # Arrives at `td_open > tc_lock` AFTER SHFE.au locked +0.85R -> unprotected count dropped to 4.0 -> ACCEPTED!
            _mk_p2_sim("CFFEX.T", "Equity_Bond", td_open, te_end, 1.0),
            # Same-symbol SHFE.au duplicate at `td_open` -> STILL BLOCKED even though SHFE.au is protected!
            _mk_p2_sim("SHFE.au", "Precious_Metals", td_open, te_end, 1.0),
        ]
        rep_p1 = run_portfolio_simulation(
            five_sectors, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-07-01", eval_end_date="2024-07-15",
        )
        self.assertEqual(rep_p1["execution_counts"]["blocked_breakdown"]["total_unprotected_cap"], 1)
        self.assertEqual(rep_p1["execution_counts"]["blocked_breakdown"]["same_symbol_open"], 1)
        self.assertEqual(rep_p1["execution_counts"]["n_accepted_trades"], 6)
        self.assertAlmostEqual(rep_p1["execution_counts"]["peak_concurrent_unprotected_units"], 5.0, places=9)
        self.assertAlmostEqual(rep_p1["execution_counts"]["peak_concurrent_total_units"], 6.0, places=9)

        # 5) Causal 20-Trading-Day Rolling Sector Throttle (P-2: >=6.0u -> 0.50x, >=9.0u -> 0.25x when sector share <= 22%)
        serial_pm = []
        bg_non_pm = []
        bg_sectors = (
            ("SHFE.rb", "Ferrous"),
            ("DCE.m", "Oils_Agri"),
            ("SHFE.cu", "Metals_NewEnergy"),
            ("CFFEX.IF", "Equity_Index"),
            ("CFFEX.T", "Treasury_Bond"),
            ("INE.sc", "Energy_Chem"),
        )
        cur_d = dt.date(2024, 8, 1)
        added = 0
        while added < 13:
            if cur_d.weekday() < 5:
                if added < 9:
                    b_in = _wts(cur_d.year, cur_d.month, cur_d.day, 9, 0)
                    b_out = _wts(cur_d.year, cur_d.month, cur_d.day, 9, 15)
                    for b_sym, b_sec in bg_sectors:
                        bg_non_pm.append(_mk_p2_sim(b_sym, b_sec, b_in, b_out, 1.0))
                tin = _wts(cur_d.year, cur_d.month, cur_d.day, 9, 30)
                tout = _wts(cur_d.year, cur_d.month, cur_d.day, 15, 0)
                sym_pm = "SHFE.au" if added % 2 == 0 else "SHFE.ag"
                serial_pm.append(_mk_p2_sim(sym_pm, "Precious_Metals", tin, tout, 1.0))
                added += 1
            cur_d += dt.timedelta(days=1)
        rep_roll = run_portfolio_simulation(
            bg_non_pm + serial_pm, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-08-01", eval_end_date="2024-08-30", include_accepted_ledger=True,
        )
        u_seq = [
            row["risk_units"]
            for row in rep_roll["_accepted_ledger"]
            if row["key"].split("|")[0] in {"SHFE.au", "SHFE.ag"}
        ]
        # Trades 0..5: 6 * 1.0 = 6.0u; Trades 6..11: 6 * 0.5 = 3.0u (cum=9.0u); Trade 12: 0.25u!
        self.assertEqual(u_seq[:6], [1.0] * 6)
        self.assertEqual(u_seq[6:12], [0.5] * 6)
        self.assertEqual(u_seq[12], 0.25)

        # 6) Pre-filter `raw_cluster_size`, Slot vs Same-Trade Decomposition, Active-Day Sortino & Paired Bootstrap (P-3..P-5)
        t_sync = _wts(2024, 9, 3, 15, 0)
        t_sync_out = _wts(2024, 9, 5, 15, 0)
        # 3-symbol polyester cluster triggers simultaneously; pair cap + min_unit=0.50 forces 2 blocks -> 1 survivor MUST NOT become size=1!
        strict_cfg = CONSTRAINED_PORTFOLIO_RISK_CONFIG.__class__(
            **{**CONSTRAINED_PORTFOLIO_RISK_CONFIG.__dict__, "min_allocatable_unit": 0.60}
        )
        burst3 = [
            _mk_p2_sim("CZCE.TA", "Energy_Chem", t_sync, t_sync_out, 1.2),
            _mk_p2_sim("DCE.eg", "Energy_Chem", t_sync, t_sync_out, 1.0),
            _mk_p2_sim("CZCE.MA", "Energy_Chem", t_sync, t_sync_out, 0.8),
        ]
        rep_b3 = run_portfolio_simulation(burst3, config=strict_cfg, eval_start_date="2024-09-01", eval_end_date="2024-09-30")
        self.assertEqual(rep_b3["execution_counts"]["n_accepted_trades"], 1)
        self.assertEqual(rep_b3["constitution_metrics_7"]["size1_isolated_clusters"]["n_clusters"], 0)
        self.assertEqual(rep_b3["constitution_metrics_7"]["size2plus_synced_clusters"]["n_clusters"], 1)

        # Paired bootstrap & exact slot decomposition check across 16 paired trades over May-Sep 2024
        base_16, cand_16 = [], []
        for k_i in range(16):
            ti = _wts(2024, 5, 6, 15, 0) + k_i * 5 * 86400
            base_16.append(_mk_p2_sim("SHFE.cu", "Metals_NewEnergy", ti, ti + 86400, 0.20 if k_i % 2 == 0 else -0.80))
            cand_16.append(_mk_p2_sim("SHFE.cu", "Metals_NewEnergy", ti, ti + 2 * 86400, 1.40 if k_i % 2 == 0 else -0.60))
        rg0 = run_portfolio_simulation(base_16, config=UNCONSTRAINED_G0_RISK_CONFIG, eval_start_date="2024-05-01", eval_end_date="2024-09-30", include_accepted_ledger=True)
        rg1 = run_portfolio_simulation(base_16, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-05-01", eval_end_date="2024-09-30", include_accepted_ledger=True)
        rg2 = run_portfolio_simulation(cand_16, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-05-01", eval_end_date="2024-09-30", include_accepted_ledger=True)
        cmp_arms = compare_portfolio_arms(rg0, rg1, rg2, raw_baseline_sims=base_16, raw_g2_sims=cand_16)
        dec_21 = cmp_arms["g2_minus_g1_pure_ratchet_effect"]["slot_vs_same_trade_decomposition"]
        self.assertAlmostEqual(
            dec_21["paired_same_trade_delta_r"] + dec_21["slot_replacement_delta_r"],
            cmp_arms["g2_minus_g1_pure_ratchet_effect"]["delta_total_weighted_net_1t_r"],
            places=12,
        )
        p_boot = cmp_arms["unconfounded_paired_exit_bootstrap"]
        self.assertTrue(p_boot["valid"])
        self.assertGreater(p_boot["paired_cluster_mean_delta_2t_r"], 0.50)
        self.assertLess(p_boot["block_bootstrap_p_one_sided_2t"], 0.01)
        self.assertGreaterEqual(rg2["account_metrics_7"]["sortino_daily_ann"], rg2["account_metrics_7"]["sortino_all_days_diluted"] - 1e-9)

    def test_52_v592_ut1_causal_non_overlap_cross_rollover_consistency(self) -> None:
        """[v5.9.2 UT-1]: Same-symbol 16-bar hold at bar 0 vs overlapping bar 5 & cross-rollover rb2405->rb2410 signal:
        100% identical block count across training score, contract gate, paired bootstrap, right-tail & portfolio_sim (residual same_symbol_open == 0)."""
        import pandas as pd
        from quant_lib.self_learner.archive_audit import run_contract_execution_audit
        from quant_lib.self_learner.exit_learner import (
            NoOpStopRatchet,
            ParametricStopRatchet,
            _score_policy_on_training_episodes,
            build_precomputed_entry_episode,
            evaluate_policy_on_episodes,
            filter_causal_non_overlapping_episodes,
            simulate_dynamic_ratchet_trade,
        )
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            compute_paired_exit_bootstrap_test,
            compute_paired_right_tail_retention,
            run_portfolio_simulation,
        )

        spec_rb = InstrumentCostSpec("SHFE.rb", "rb", tick=1.0, sector="Ferrous", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        n = 45
        ts = _wts(2024, 4, 1, 9, 0) + np.arange(n, dtype=np.int64) * 7200
        # Gentle drift +0.10R per bar so 8b baseline timeouts at bar 8, while 16b wide policy holds all 16 bars!
        px = 3600.0 * np.exp(np.arange(n, dtype=np.float64) * 0.0012)
        ser_2405 = build_ohlc_series_from_arrays(
            "SHFE.rb2405", "120m", ts, px, px * 1.001, px * 0.999, px, spec_rb, close_ts=ts + 7200, is_24x7=False
        )
        ser_2410 = build_ohlc_series_from_arrays(
            "SHFE.rb2410", "120m", ts, px * 1.01, px * 1.011, px * 1.009, px * 1.01, spec_rb, close_ts=ts + 7200, is_24x7=False
        )

        wide16_pol = ParametricStopRatchet(stall_min_step=0, post_2r_floor_r=0.0, trail_drawback_r=0.0, tp_cap_r=5.5, max_hold_bars=16)

        # Construct 4 candidate episodes across rb2405 -> rb2410:
        # - bar 0 (rb2405): holds 16 bars (exits at close_ts[16])
        # - bar 5 (rb2405): overlaps bar 0!
        # - bar 11 (rb2410, after rollover): ALSO overlaps bar 0 across contract rollover rb2405 -> rb2410!
        # - bar 18 (rb2410): enters AFTER bar 0 settled at bar 16 -> accepted!
        eps_rb = [
            build_precomputed_entry_episode(ser_2405, 0, 1, 0.02, fold_val_year=2024, signal_bar_idx=0, contract_code="rb2405"),
            build_precomputed_entry_episode(ser_2405, 5, 1, 0.02, fold_val_year=2024, signal_bar_idx=5, contract_code="rb2405"),
            build_precomputed_entry_episode(ser_2410, 11, 1, 0.02, fold_val_year=2024, signal_bar_idx=11, contract_code="rb2410"),
            build_precomputed_entry_episode(ser_2410, 18, 1, 0.02, fold_val_year=2024, signal_bar_idx=18, contract_code="rb2410"),
        ]

        # 1) Direct `filter_causal_non_overlapping_episodes` under 16-bar policy
        kept_eps = filter_causal_non_overlapping_episodes(eps_rb, policy=wide16_pol)
        n_blocked_filter = len(eps_rb) - len(kept_eps)
        self.assertEqual(n_blocked_filter, 2)
        self.assertEqual([e.signal_bar_idx for e in kept_eps], [0, 18])

        # 2) Training scorer `_score_policy_on_training_episodes`
        sc_train = _score_policy_on_training_episodes(eps_rb, wide16_pol)
        self.assertEqual(sc_train["n_blocked_causal_overlap"], n_blocked_filter)
        self.assertEqual(sc_train["n_evaluated_non_overlapping"], 2)

        # 3) Raw overlapping sims vs filtered sims in paired bootstrap, right-tail, and portfolio_sim
        raw_base_sims = [
            simulate_dynamic_ratchet_trade(e.series, e.entry_idx, e.direction, e.sigma_log_entry, policy=NoOpStopRatchet(), contract_code=e.contract_code)
            for e in eps_rb
        ]
        raw_wide_sims = [
            simulate_dynamic_ratchet_trade(e.series, e.entry_idx, e.direction, e.sigma_log_entry, policy=wide16_pol, contract_code=e.contract_code)
            for e in eps_rb
        ]
        pb_res = compute_paired_exit_bootstrap_test(
            raw_base_sims, raw_wide_sims, eval_start_date="2024-03-25", eval_end_date="2024-05-01"
        )
        rt_res = compute_paired_right_tail_retention(
            raw_base_sims, raw_wide_sims, eval_start_date="2024-03-25", eval_end_date="2024-05-01"
        )
        self.assertEqual(pb_res["n_candidate_overlap_blocked"], n_blocked_filter)
        self.assertEqual(rt_res["n_candidate_overlap_blocked"], n_blocked_filter)

        # Raw sims fed into portfolio_sim MUST block exact same 2 trades; filtered sims MUST leave residual same_symbol_open == 0!
        rep_raw_port = run_portfolio_simulation(
            raw_wide_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-03-25", eval_end_date="2024-05-01"
        )
        self.assertEqual(rep_raw_port["execution_counts"]["blocked_breakdown"]["same_symbol_open"], n_blocked_filter)

        causal_wide_sims = evaluate_policy_on_episodes(eps_rb, wide16_pol, enforce_causal_non_overlap=True)
        self.assertEqual(len(eps_rb) - len(causal_wide_sims), n_blocked_filter)
        rep_clean_port = run_portfolio_simulation(
            causal_wide_sims, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-03-25", eval_end_date="2024-05-01"
        )
        self.assertEqual(rep_clean_port["execution_counts"]["blocked_breakdown"]["same_symbol_open"], 0)
        self.assertEqual(rep_clean_port["execution_counts"]["n_accepted_trades"], 2)

        # 4) Verify `run_contract_execution_audit` cross-segment rollover causal non-overlap on rb2405 -> rb2410
        s_tr = {
            "SHFE.rb": _make_synthetic_series(n=950, tf="60m", code="SHFE.rb", sector="Ferrous", seed=59201, start_ts=_wts(2023, 1, 3, 9, 0)),
            "SHFE.cu": _make_synthetic_series(n=950, tf="60m", code="SHFE.cu", sector="Metals_NewEnergy", seed=59202, start_ts=_wts(2023, 1, 3, 9, 0)),
        }
        _, bnd = run_step_a_2025_on_series_dict(
            s_tr, timeframe="60m", include_families=("A", "B"), backend="hgb",
            train_start_year=2023, train_end_year=2024, n_folds=2, target_coverage=0.45,
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ser_rb = s_tr["SHFE.rb"]
            idx_dir = root / "session_bars" / "futures_index" / "SHFE_rb"
            idx_dir.mkdir(parents=True)
            pd.DataFrame({
                "open_ts": ser_rb.open_ts - SHANGHAI_UTC_OFFSET_SEC,
                "close_ts": ser_rb.close_ts - SHANGHAI_UTC_OFFSET_SEC,
                "open": ser_rb.open, "high": ser_rb.high, "low": ser_rb.low, "close": ser_rb.close,
            }).to_parquet(idx_dir / "60m.parquet", index=False)
            for cname in ("SHFE_rb2405", "SHFE_rb2410"):
                cdir = root / "raw_tq" / "futures_contracts" / "SHFE_rb" / cname
                cdir.mkdir(parents=True)
                pd.DataFrame({
                    "datetime": (ser_rb.open_ts - SHANGHAI_UTC_OFFSET_SEC) * 10**9,
                    "open": ser_rb.open, "high": ser_rb.high, "low": ser_rb.low, "close": ser_rb.close,
                }).to_parquet(cdir / "60m.parquet", index=False)
            cq_dir = root / "manifests" / "cont_quotes"
            cq_dir.mkdir(parents=True)
            cq_rows = [
                {
                    "date": (dt.date(2023, 1, 3) + dt.timedelta(days=k)).isoformat() + "T00:00:00",
                    "KQ.m@SHFE.rb": "SHFE.rb2405" if k < 60 else "SHFE.rb2410",
                }
                for k in range(180)
            ]
            (cq_dir / "SHFE_rb.json").write_text(json.dumps(cq_rows), encoding="utf-8")

            aud_16 = run_contract_execution_audit(
                bnd, root, symbols=["SHFE.rb"], eval_start_date="2023-01-01", eval_end_date="2024-12-31",
                phase2_exit_policy=wide16_pol, return_phase2_simulations=True, return_precomputed_episodes=True,
            )
            raw_ep_list = aud_16["precomputed_episodes"]
            kept_from_aud = filter_causal_non_overlapping_episodes(raw_ep_list, policy=wide16_pol)
            self.assertEqual(aud_16["n_causal_overlap_blocked"], len(raw_ep_list) - len(kept_from_aud))
            rep_aud_port = run_portfolio_simulation(
                aud_16["phase2_simulations"], config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
                eval_start_date="2023-01-01", eval_end_date="2024-12-31",
            )
            self.assertEqual(rep_aud_port["execution_counts"]["blocked_breakdown"]["same_symbol_open"], 0)

    def test_53_v592_ut2_contract_native_right_truncation_zero_leakage(self) -> None:
        """[v5.9.2 UT-2]: Straddling contract trades entering < v0=2022-01-01 are strictly right-truncated <= v0;
        mutating ANY price > v0 produces 0-bit difference in in-fold selected parameters & weights."""
        from quant_lib.self_learner.exit_learner import (
            HazardModelStopRatchet,
            NoOpStopRatchet,
            build_precomputed_entry_episode,
            evaluate_policy_on_episodes,
            run_nested_expanding_oof_exit_learning,
        )

        v0_2022 = _wts(2022, 1, 1, 0, 0)
        # Span Sep 2021 .. Feb 2022 on 240m bars (>60 non-overlapping episodes < v0, straddlers across v0, & >60 bars > v0)
        ser_a = _make_synthetic_series(n=950, tf="240m", code="SHFE.rb2205", sector="Ferrous", seed=59210, start_ts=_wts(2021, 9, 1, 9, 0), vol=0.018)

        # World B: identical strictly up to `close_ts <= v0_2022`, wildly mutated (+400% & -75%) on EVERY bar with `close_ts > v0_2022`!
        after_v0 = ser_a.close_ts > v0_2022
        self.assertGreater(int(np.sum(after_v0)), 40)
        o_b, h_b, l_b, c_b = ser_a.open.copy(), ser_a.high.copy(), ser_a.low.copy(), ser_a.close.copy()
        mult = np.where((np.arange(ser_a.n) % 2) == 0, 5.0, 0.25)
        o_b[after_v0] *= mult[after_v0]
        c_b[after_v0] *= mult[after_v0]
        h_b[after_v0] = np.maximum(o_b[after_v0], c_b[after_v0]) * 1.15
        l_b[after_v0] = np.minimum(o_b[after_v0], c_b[after_v0]) * 0.85
        ser_b = build_ohlc_series_from_arrays(
            "SHFE.rb2205", "240m", ser_a.open_ts, o_b, h_b, l_b, c_b, ser_a.cost_spec, close_ts=ser_a.close_ts, is_24x7=False
        )

        cut_idx = int(np.searchsorted(ser_a.close_ts, v0_2022, side="right")) - 1

        def _build_eps(s_in: OHLCVSeries) -> list:
            out = []
            # Spaced 9 bars apart so >= 50 non-overlapping prior episodes fit non-trivial Parametric & Hazard models
            indices = list(range(8, max(20, cut_idx - 4), 9)) + [max(8, cut_idx - 2), cut_idx + 4, cut_idx + 15]
            for idx_i in sorted(set(indices)):
                if idx_i + 10 >= s_in.n:
                    continue
                vy = 2021 if int(s_in.close_ts[idx_i]) < v0_2022 else 2022
                sig_use = 0.08 if idx_i == max(8, cut_idx - 2) else 0.016
                out.append(
                    build_precomputed_entry_episode(
                        s_in, idx_i, 1 if (idx_i % 2 == 0) else -1, sig_use,
                        fold_val_year=vy, signal_bar_idx=idx_i, contract_code="SHFE.rb2205",
                    )
                )
            return out

        eps_a = _build_eps(ser_a)
        eps_b = _build_eps(ser_b)

        # Confirm presence of straddling trades (`entry_ts < v0_2022` and untruncated `actual_exit_ts > v0_2022`)
        straddlers_a = [e for e in eps_a if e.entry_ts < v0_2022 and e.baseline_sim.actual_exit_ts > v0_2022]
        self.assertGreaterEqual(len(straddlers_a), 1)
        # Verify right-truncated trajectory strictly stops `<= v0_2022`
        trunc_sims = evaluate_policy_on_episodes(
            [e for e in eps_a if e.entry_ts < v0_2022],
            NoOpStopRatchet(),
            cutoff_close_ts=v0_2022,
            settle_on_series_end=True,
        )
        self.assertTrue(all(int(s.actual_exit_ts) <= v0_2022 for s in trunc_sims))

        folds = [
            {"val_year": 2021, "val_start_ts": _wts(2021, 1, 1, 0, 0), "val_end_ts": v0_2022},
            {"val_year": 2022, "val_start_ts": v0_2022, "val_end_ts": _wts(2023, 1, 1, 0, 0)},
        ]
        res_a = run_nested_expanding_oof_exit_learning(eps_a, folds)
        res_b = run_nested_expanding_oof_exit_learning(eps_b, folds)

        # 0-bit identity across ALL selected 2022 fold policies, scores, & Hazard linear weights!
        for fam_key in ("wide_fixed_policy_by_year", "wide_trail_policy_by_year", "parametric_policy_by_year", "hazard_policy_by_year"):
            pa = res_a[fam_key][2022]
            pb = res_b[fam_key][2022]
            self.assertEqual(json.dumps(pa.to_spec_dict(), sort_keys=True), json.dumps(pb.to_spec_dict(), sort_keys=True))
            if isinstance(pa, HazardModelStopRatchet) and isinstance(pb, HazardModelStopRatchet):
                if pa.stall_model is not None and pb.stall_model is not None:
                    self.assertEqual(float(np.max(np.abs(pa.stall_model.coef_ - pb.stall_model.coef_))), 0.0)
                    self.assertEqual(float(np.max(np.abs(pa.stall_model.intercept_ - pb.stall_model.intercept_))), 0.0)
                if pa.rev_model is not None and pb.rev_model is not None:
                    self.assertEqual(float(np.max(np.abs(pa.rev_model.coef_ - pb.rev_model.coef_))), 0.0)
                    self.assertEqual(float(np.max(np.abs(pa.rev_model.intercept_ - pb.rev_model.intercept_))), 0.0)

        fd_a = res_a["fold_diagnostics"][1]
        fd_b = res_b["fold_diagnostics"][1]
        self.assertEqual(fd_a["parametric_fit"]["score"], fd_b["parametric_fit"]["score"])
        self.assertEqual(fd_a["hazard_fit"]["score"], fd_b["hazard_fit"]["score"])

    def test_54_v592_ut3_log_mirror_symmetry_and_020r_inverted_hammer_clamp(self) -> None:
        """[v5.9.2 UT-3]: Single-bar spike to +2.1R then pullback closing at +0.05R locks active stop at
        `min(post_2r_floor, +0.05 - 0.20) = -0.15R` (never +0.04R hair-trigger!), with < 1e-12 long/short net R error."""
        from quant_lib.self_learner.exit_learner import (
            STOP_SIDE_CLAMP_BUFFER_R,
            ParametricStopRatchet,
            simulate_dynamic_ratchet_trade,
        )

        self.assertAlmostEqual(STOP_SIDE_CLAMP_BUFFER_R, 0.20, places=12)
        spec = InstrumentCostSpec("SHFE.au", "au", tick=0.02, sector="Precious_Metals", fee_intraday_ticks=0.5, fee_overnight_ticks=1.0)
        n = 12
        ts = _wts(2024, 5, 13, 9, 0) + np.arange(n, dtype=np.int64) * 7200
        p0 = 500.0
        s_log = 0.02
        r_log = 0.75 * s_log  # 0.015 log return = 1R

        # Long path: enters at bar 1 close = p0 (500.0)
        o_l = np.full(n, p0, dtype=np.float64)
        h_l = np.full(n, p0 * np.exp(0.10 * r_log), dtype=np.float64)
        l_l = np.full(n, p0 * np.exp(-0.10 * r_log), dtype=np.float64)
        c_l = np.full(n, p0, dtype=np.float64)

        # Bar 2 (step_k=1): spikes intraday to +2.10R, then inverted-hammer pullback closing at +0.05R!
        o_l[2] = p0 * np.exp(0.02 * r_log)
        h_l[2] = p0 * np.exp(2.10 * r_log)
        l_l[2] = p0 * np.exp(-0.05 * r_log)
        c_l[2] = p0 * np.exp(0.05 * r_log)

        # Bar 3 (step_k=2): mild dip to +0.01R (which an old 0.01R buffer -> +0.04R stop WOULD falsely stop out!),
        # followed by drop to -0.35R hitting the true -0.15R stop!
        o_l[3] = p0 * np.exp(0.03 * r_log)
        h_l[3] = p0 * np.exp(0.12 * r_log)
        l_l[3] = p0 * np.exp(-0.35 * r_log)
        c_l[3] = p0 * np.exp(-0.25 * r_log)

        # Exact log-reflected short series around p0 (`P' = p0^2 / P`)
        o_s = (p0 * p0) / o_l
        h_s = (p0 * p0) / l_l
        l_s = (p0 * p0) / h_l
        c_s = (p0 * p0) / c_l

        ser_long = build_ohlc_series_from_arrays("SHFE.au", "120m", ts, o_l, h_l, l_l, c_l, spec, close_ts=ts + 7200, is_24x7=False)
        ser_short = build_ohlc_series_from_arrays("SHFE.au", "120m", ts, o_s, h_s, l_s, c_s, spec, close_ts=ts + 7200, is_24x7=False)

        pol = ParametricStopRatchet(stall_min_step=0, post_2r_floor_r=1.25, trail_drawback_r=1.8, tp_cap_r=4.5, max_hold_bars=12)
        sim_l = simulate_dynamic_ratchet_trade(ser_long, 1, 1, s_log, policy=pol)
        sim_s = simulate_dynamic_ratchet_trade(ser_short, 1, -1, s_log, policy=pol)

        # Stop active on bar 3 (index 1 of stop_path_r) MUST be `min(1.25, +0.05 - 0.20) = -0.15R`!
        self.assertEqual(len(sim_l.stop_path_r), 2)
        self.assertAlmostEqual(sim_l.stop_path_r[0], -1.0, places=12)
        self.assertAlmostEqual(sim_l.stop_path_r[1], -0.15, places=12)
        self.assertAlmostEqual(sim_s.stop_path_r[1], -0.15, places=12)
        self.assertAlmostEqual(sim_l.gross_r, -0.15, places=12)
        self.assertLess(abs(sim_l.net_1t_r - sim_s.net_1t_r), 1e-12)
        self.assertLess(abs(sim_l.net_2t_r - sim_s.net_2t_r), 1e-12)

    def test_55_v592_ut4_next_open_same_direction_limit_lock_rejection(self) -> None:
        """[v5.9.2 UT-4]: `next_open` strictly rejects `high == low > signal_close` limit-up longs and
        `high == low < signal_close` limit-down shorts into `blocked_limit_lock` (zero fabricated fills)."""
        from quant_lib.self_learner.exit_learner import NoOpStopRatchet, simulate_dynamic_ratchet_trade
        from quant_lib.self_learner.portfolio_sim import CONSTRAINED_PORTFOLIO_RISK_CONFIG, run_portfolio_simulation

        spec = InstrumentCostSpec("SHFE.rb", "rb", tick=1.0, sector="Ferrous", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        n = 15
        ts = _wts(2024, 5, 20, 9, 0) + np.arange(n, dtype=np.int64) * 7200
        o_p = np.full(n, 3600.0, dtype=np.float64)
        h_p = np.full(n, 3615.0, dtype=np.float64)
        l_p = np.full(n, 3585.0, dtype=np.float64)
        c_p = np.full(n, 3600.0, dtype=np.float64)

        # Bar 3: one-word limit-up `high == low == open == 3690.0 > signal_close (3600.0)` (+2.5%, even below 3% heuristic!)
        o_p[3] = h_p[3] = l_p[3] = c_p[3] = 3690.0
        # Bar 4..6 rally to 3900 (would be a fake winner if illegally filled!)
        o_p[4:7], h_p[4:7], l_p[4:7], c_p[4:7] = 3750.0, 3920.0, 3740.0, 3900.0

        # Bar 9: one-word limit-down `high == low == open == 3510.0 < signal_close (3600.0)`
        o_p[8], h_p[8], l_p[8], c_p[8] = 3600.0, 3610.0, 3590.0, 3600.0
        o_p[9] = h_p[9] = l_p[9] = c_p[9] = 3510.0
        o_p[10:13], h_p[10:13], l_p[10:13], c_p[10:13] = 3450.0, 3460.0, 3300.0, 3320.0

        ser = build_ohlc_series_from_arrays("SHFE.rb2410", "120m", ts, o_p, h_p, l_p, c_p, spec, close_ts=ts + 7200, is_24x7=False)

        sim_up_long = simulate_dynamic_ratchet_trade(ser, 2, 1, 0.02, policy=NoOpStopRatchet(), entry_mode="next_open")
        sim_dn_short = simulate_dynamic_ratchet_trade(ser, 8, -1, 0.02, policy=NoOpStopRatchet(), entry_mode="next_open")
        self.assertTrue(sim_up_long.blocked_limit_lock)
        self.assertEqual(sim_up_long.exit_reason, "blocked_limit_lock")
        self.assertEqual(sim_up_long.bars_held, 0)
        self.assertEqual(sim_up_long.net_1t_r, 0.0)
        self.assertTrue(sim_dn_short.blocked_limit_lock)
        self.assertEqual(sim_dn_short.exit_reason, "blocked_limit_lock")
        self.assertEqual(sim_dn_short.net_1t_r, 0.0)

        # Opposite-direction sell on limit-up bar 3 IS physically fillable (selling at limit-up has infinite bid liquidity!)
        sim_up_short = simulate_dynamic_ratchet_trade(ser, 2, -1, 0.02, policy=NoOpStopRatchet(), entry_mode="next_open")
        self.assertFalse(sim_up_short.blocked_limit_lock)

        # Rejected `blocked_limit_lock` order at bar 2 MUST NOT occupy the symbol slot or block a valid trade at bar 3!
        from quant_lib.self_learner.exit_learner import build_precomputed_entry_episode, filter_causal_non_overlapping_episodes
        ep_blk_t1 = build_precomputed_entry_episode(ser, 2, 1, 0.02, entry_mode="next_open", signal_bar_idx=2)
        ep_ok_t2 = build_precomputed_entry_episode(ser, 3, 1, 0.02, entry_mode="next_open", signal_bar_idx=3)
        kept_after_blk = filter_causal_non_overlapping_episodes([ep_blk_t1, ep_ok_t2])
        self.assertEqual(len(kept_after_blk), 2)
        sim_ok_t2 = kept_after_blk[1].baseline_sim
        self.assertFalse(sim_ok_t2.blocked_limit_lock)

        # Portfolio simulation MUST record both rejected orders in `blocked_limit_lock` with 1 accepted valid trade (`sim_ok_t2`)!
        rep = run_portfolio_simulation(
            [sim_up_long, sim_dn_short], config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-05-15", eval_end_date="2024-05-30",
        )
        self.assertEqual(rep["execution_counts"]["blocked_breakdown"]["blocked_limit_lock"], 2)
        self.assertEqual(rep["execution_counts"]["n_accepted_trades"], 0)
        rep_with_t2 = run_portfolio_simulation(
            [sim_up_long, sim_ok_t2], config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-05-15", eval_end_date="2024-05-30",
        )
        self.assertEqual(rep_with_t2["execution_counts"]["blocked_breakdown"]["blocked_limit_lock"], 1)
        self.assertEqual(rep_with_t2["execution_counts"]["n_accepted_trades"], 1)

    def test_56_v592_ut5_tiered_residual_risk_and_online_intrabatch_20d_throttle(self) -> None:
        """[v5.9.2 UT-5]: 2 open +1.25R positions carry `2 * 0.35 = 0.70u` residual sector exposure -> max `1.30u` new
        (physical total `3.30u < 4.00u`), and 2nd/3rd same-bar arrivals read online-accumulated 20d sector units."""
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import CONSTRAINED_PORTFOLIO_RISK_CONFIG, run_portfolio_simulation

        def _mk_sim(
            sym: str, sec: str, t_in: int, t_out: int, r1: float,
            stop_upds: tuple[tuple[int, float], ...] = (), edge: float = 0.35,
        ) -> Phase2TradeSimulation:
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=4,
                decision_close_ts=t_in, entry_ts=t_in, actual_exit_ts=t_out, direction=1,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=4, exit_code=1, exit_reason="tp_hit",
                ratchet_tightened=bool(stop_upds), final_active_sl_r=stop_upds[-1][1] if stop_upds else -1.0,
                stop_path_r=(-1.0,), bar_close_mtm_r=((t_out, r1),),
                gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75, net_2t_sigma=(r1 - 0.04) * 0.75,
                gross_r=r1, net_1t_r=r1, net_2t_r=r1 - 0.04, mfe_r=max(0.0, r1), mae_r=0.0,
                stop_overshoot_r=0.0, entry_edge_score=edge, parent_exit_close_ts=t_out,
                exante_cost_1t_r=0.06, stop_updates_ts_r=stop_upds,
            )

        # Part A: 2 open Energy_Chem positions locked at +1.25R (`>= 1.00R` -> `0.35` residual weight each -> `0.70u` total)
        t_open = _wts(2024, 6, 3, 15, 0)
        t_lock = _wts(2024, 6, 4, 15, 0)
        t_burst = _wts(2024, 6, 5, 15, 0)
        t_end = _wts(2024, 6, 12, 15, 0)
        cands_res = [
            _mk_sim("INE.sc", "Energy_Chem", t_open, t_end, 3.0, stop_upds=((t_lock, 1.25),), edge=0.50),
            _mk_sim("SHFE.ru", "Energy_Chem", t_open, t_end, 3.0, stop_upds=((t_lock, 1.25),), edge=0.48),
            # 3 new non-paired / distinct-pair Energy_Chem signals at `t_burst > t_lock`:
            # Remaining sector residual budget = `2.00 - 2 * 0.35 = 1.30u`!
            _mk_sim("SHFE.sp", "Energy_Chem", t_burst, t_end, 1.5, edge=0.45),
            _mk_sim("CZCE.TA", "Energy_Chem", t_burst, t_end, 1.5, edge=0.40),
            _mk_sim("CZCE.FG", "Energy_Chem", t_burst, t_end, 1.5, edge=0.35),
        ]
        rep_res = run_portfolio_simulation(
            cands_res, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20", include_accepted_ledger=True,
        )
        new_u = sum(row["risk_units"] for row in rep_res["_accepted_ledger"][2:])
        self.assertAlmostEqual(new_u, 1.30, places=9)
        self.assertAlmostEqual(rep_res["execution_counts"]["peak_concurrent_by_sector"]["Energy_Chem"], 3.30, places=9)
        self.assertAlmostEqual(rep_res["execution_counts"]["peak_concurrent_residual_by_sector"]["Energy_Chem"], 2.00, places=9)
        self.assertEqual(rep_res["execution_counts"]["blocked_breakdown"]["sector_concurrency_cap"], 1)

        # Part B: Online intra-batch 20d sector throttle:
        # Prior settled Energy_Chem units in 20d window = `5.50u` (5 trades * 1.0u + 1 pair-split 0.5u -> Wait: 5 trades * 1.0u = 5.0u,
        # plus 1 trade arriving when 1 breakeven +0.50R open pos left `0.50u`? Even simpler: 6 prior days where 5 trades had 1.0u = 5.0u,
        # then at `t_batch` 3 concurrent non-paired Energy_Chem signals arrive:
        # Trade 1 takes 1.0u -> online 20d jumps `5.0 -> 6.0u (>= 6.0 Tier 1!)` -> Trade 2 & Trade 3 on the SAME bar throttle to `0.50u`!)
        prior_5u = []
        bg_5_sectors = (
            ("SHFE.rb", "Ferrous"),
            ("DCE.m", "Oils_Agri"),
            ("SHFE.cu", "Metals_NewEnergy"),
            ("CFFEX.IF", "Equity_Index"),
            ("CFFEX.T", "Treasury_Bond"),
        )
        for d_k in range(5):
            bi = _wts(2024, 8, 1 + d_k, 9, 0)
            bo = _wts(2024, 8, 1 + d_k, 9, 15)
            for b_sym, b_sec in bg_5_sectors:
                prior_5u.append(_mk_sim(b_sym, b_sec, bi, bo, 1.0))
            ti = _wts(2024, 8, 1 + d_k, 9, 30)
            to = _wts(2024, 8, 1 + d_k, 15, 0)
            prior_5u.append(_mk_sim("INE.sc", "Energy_Chem", ti, to, 1.0))
        t_same = _wts(2024, 8, 12, 15, 0)
        t_same_out = _wts(2024, 8, 14, 15, 0)
        same_bar_3 = [
            _mk_sim("INE.sc", "Energy_Chem", t_same, t_same_out, 1.0, edge=0.50),
            _mk_sim("SHFE.ru", "Energy_Chem", t_same, t_same_out, 1.0, edge=0.40),
            _mk_sim("SHFE.sp", "Energy_Chem", t_same, t_same_out, 1.0, edge=0.30),
        ]
        rep_online = run_portfolio_simulation(
            prior_5u + same_bar_3, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-08-01", eval_end_date="2024-08-20", include_accepted_ledger=True,
        )
        batch_ledger = {row["key"].split("|")[0]: row["risk_units"] for row in rep_online["_accepted_ledger"][-3:]}
        # INE.sc (highest edge) read 5.0u -> 1.0u (online 20d = 6.0u); SHFE.ru & SHFE.sp immediately read 6.0u -> 0.50u each!
        self.assertAlmostEqual(batch_ledger["INE.sc"], 1.00, places=9)
        self.assertAlmostEqual(batch_ledger["SHFE.ru"], 0.50, places=9)
        self.assertAlmostEqual(batch_ledger["SHFE.sp"], 0.50, places=9)
        self.assertEqual(rep_online["execution_counts"]["throttle_breakdown"]["rolling_20d_tier1_050x"], 2)

        # Part C: `[+0.08R, +1.00R) -> 0.50` middle residual tier + `max_total_gross_units = 8.0u` physical gross cap!
        # (C1) Middle residual tier: 2 open Metals_NewEnergy positions locked at +0.50R (`0.50` residual each -> `1.00u` residual)
        # leave exactly `2.00 - 1.00 = 1.00u` budget for `SHFE.sn` + `SHFE.al` at `t_burst` (`1.0u` accepted, `SHFE.al` blocked by sector cap)!
        cands_mid_tier = [
            _mk_sim("SHFE.cu", "Metals_NewEnergy", t_open, t_end, 2.0, stop_upds=((t_lock, 0.50),), edge=0.60),
            _mk_sim("SHFE.ni", "Metals_NewEnergy", t_open, t_end, 2.0, stop_upds=((t_lock, 0.50),), edge=0.58),
            _mk_sim("SHFE.sn", "Metals_NewEnergy", t_burst, t_end, 1.5, edge=0.45),
            _mk_sim("SHFE.al", "Metals_NewEnergy", t_burst, t_end, 1.5, edge=0.40),
            _mk_sim("GFEX.lc", "Metals_NewEnergy", t_burst, t_end, 1.5, edge=0.35),
        ]
        rep_mid = run_portfolio_simulation(
            cands_mid_tier, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20", include_accepted_ledger=True,
        )
        new_u_mid = sum(row["risk_units"] for row in rep_mid["_accepted_ledger"][2:])
        self.assertAlmostEqual(new_u_mid, 1.00, places=9)
        self.assertAlmostEqual(rep_mid["execution_counts"]["peak_concurrent_by_sector"]["Metals_NewEnergy"], 3.00, places=9)
        self.assertEqual(rep_mid["execution_counts"]["blocked_breakdown"]["sector_concurrency_cap"], 1)

        # (C2) Physical gross cap `max_total_gross_units = 8.0u`: Batch 1 (4u) locks +1.25R, then Batch 2 (4u) opens & locks +1.25R
        # so total open physical units = `8.0u` while unprotected = `0.0u <= 5.0u`; 9th arrival is blocked by `total_gross_cap`!
        t_o2 = _wts(2024, 6, 4, 21, 0)
        t_l2 = _wts(2024, 6, 5, 9, 30)
        cands_gross = [
            _mk_sim("SHFE.cu", "Metals_NewEnergy", t_open, t_end, 2.5, stop_upds=((t_lock, 1.25),), edge=0.60),
            _mk_sim("SHFE.ni", "Metals_NewEnergy", t_open, t_end, 2.5, stop_upds=((t_lock, 1.25),), edge=0.58),
            _mk_sim("SHFE.rb", "Ferrous", t_open, t_end, 2.5, stop_upds=((t_lock, 1.25),), edge=0.55),
            _mk_sim("DCE.i", "Ferrous", t_open, t_end, 2.5, stop_upds=((t_lock, 1.25),), edge=0.54),
            _mk_sim("DCE.m", "Agri_Oilseed", t_o2, t_end, 2.5, stop_upds=((t_l2, 1.25),), edge=0.53),
            _mk_sim("CZCE.CF", "Agri_Oilseed", t_o2, t_end, 2.5, stop_upds=((t_l2, 1.25),), edge=0.52),
            _mk_sim("SHFE.au", "Precious_Metals", t_o2, t_end, 2.5, stop_upds=((t_l2, 1.25),), edge=0.51),
            _mk_sim("CFFEX.IF", "Equity_Index", t_o2, t_end, 2.5, stop_upds=((t_l2, 1.25),), edge=0.50),
            _mk_sim("SHFE.sn", "Metals_NewEnergy", t_burst, t_end, 1.5, edge=0.45),
        ]
        rep_gross = run_portfolio_simulation(
            cands_gross, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
        )
        self.assertAlmostEqual(rep_gross["execution_counts"]["peak_concurrent_total_units"], 8.00, places=9)
        self.assertEqual(rep_gross["execution_counts"]["blocked_breakdown"]["total_gross_cap"], 1)

    def test_57_v592_ut6_sortino_active_vs_diluted_algebraic_identity(self) -> None:
        """[v5.9.2 UT-6]: On a 20-day series with 30% flat zero-return days (`f = 0.70`),
        `sortino_active_ann == sortino_all_days_diluted / sqrt(0.70)` to `< 1e-9`."""
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            compute_active_and_diluted_sortino,
            run_portfolio_simulation,
        )

        # Build exact 20 weekday calendar days (`2024-04-01` .. `2024-04-26`, 4 full weeks = 20 weekdays)
        cal_20 = []
        d_cur = dt.date(2024, 4, 1)
        while len(cal_20) < 20:
            if d_cur.weekday() < 5:
                cal_20.append(d_cur.isoformat())
            d_cur += dt.timedelta(days=1)

        # Place 14 single-day trades on the first 14 trading days (leaving 6 flat zero-exposure days = 30%!)
        rets_r = [1.8, -0.9, 1.4, -0.6, 2.0, -1.0, 1.2, 0.8, -0.7, 1.5, -0.5, 1.9, -0.8, 1.6]
        sims_14 = []
        for ds, r_val in zip(cal_20[:14], rets_r):
            d_obj = dt.date.fromisoformat(ds)
            tin = _wts(d_obj.year, d_obj.month, d_obj.day, 9, 30)
            tout = _wts(d_obj.year, d_obj.month, d_obj.day, 15, 0)
            sims_14.append(
                Phase2TradeSimulation(
                    symbol="SHFE.cu", sector="Metals_NewEnergy", fold_val_year=2024, entry_idx=0, exit_idx=2,
                    decision_close_ts=tin, entry_ts=tin, actual_exit_ts=tout, direction=1,
                    entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                    bars_held=2, exit_code=1 if r_val > 0 else -1, exit_reason="tp_hit" if r_val > 0 else "sl_initial",
                    ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
                    bar_close_mtm_r=((tout, r_val),), gross_sigma=r_val * 0.75, net_1t_sigma=r_val * 0.75,
                    net_2t_sigma=(r_val - 0.04) * 0.75, gross_r=r_val, net_1t_r=r_val, net_2t_r=r_val - 0.04,
                    mfe_r=max(0.0, r_val), mae_r=max(0.0, -r_val), stop_overshoot_r=0.0, entry_edge_score=0.40,
                )
            )

        rep = run_portfolio_simulation(
            sims_14, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            trading_calendar_days=cal_20, eval_start_date=cal_20[0], eval_end_date=cal_20[-1],
        )
        am = rep["account_metrics_7"]
        self.assertAlmostEqual(am["active_position_day_fraction"], 0.70, places=12)
        self.assertGreater(am["sortino_active_ann"], 1.0)
        self.assertLess(abs(am["sortino_active_ann"] - am["sortino_all_days_diluted"] / float(np.sqrt(0.70))), 1e-9)
        self.assertIn("max_dd_hwm_pct", am)
        self.assertIn("max_dd_closed_pct", am)

        # Direct array check as well
        raw_r = np.array([0.008, -0.004, 0.006, 0.0, -0.005, 0.009, 0.0, 0.007, -0.003, 0.0], dtype=np.float64)
        exp_m = np.array([True, True, True, False, True, True, False, True, True, False], dtype=bool)
        sd = compute_active_and_diluted_sortino(raw_r, exp_m)
        self.assertLess(abs(sd["sortino_active_ann"] - sd["sortino_all_days_diluted"] / float(np.sqrt(0.70))), 1e-12)

    def test_58_v592_ut7_d75_self_calibrating_subbar_integrity_across_markets(self) -> None:
        """[v5.9.2 UT-7]: Zero clock hardcoding D-75 sub-bar integrity across Domestic (10:15-10:30 halt),
        CFFEX (IF/IC), and MT4 (240m/5m 23h rollover): intact -> False incomplete; 40% deleted -> True incomplete."""
        from quant_lib.self_learner.exit_learner import (
            NoOpStopRatchet,
            _verify_subbar_slice_integrity,
            simulate_dynamic_ratchet_trade,
        )

        def _build_market_fixture(kind: str) -> tuple[OHLCVSeries, OHLCVSeries]:
            sub_ots: list[int] = []
            p_ots: list[int] = []
            p_cts: list[int] = []
            if kind == "domestic_120m":
                spec = InstrumentCostSpec("SHFE.rb", "rb", tick=1.0, sector="Ferrous", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
                tf_p = "120m"
                for d_i in range(4):
                    d_base = _wts(2024, 4, 8 + d_i, 0, 0)
                    day_5m: list[int] = []
                    # 09:00..10:15 (15), 10:30..11:30 (12), 13:30..15:00 (18) = 45 5m bars/day (bucket 24 + residual 21)
                    for start_s, cnt_5 in ((9 * 3600, 15), (10 * 3600 + 1800, 12), (13 * 3600 + 1800, 18)):
                        for k in range(cnt_5):
                            day_5m.append(d_base + start_s + k * 300)
                    sub_ots.extend(day_5m)
                    p_ots.extend([day_5m[0], day_5m[24]])
                    p_cts.extend([day_5m[23] + 300, day_5m[-1] + 300])
                code = "SHFE.rb"
            elif kind == "cffex_120m":
                spec = InstrumentCostSpec("CFFEX.IF", "IF", tick=0.2, sector="Equity_Index", fee_intraday_ticks=1.0, fee_overnight_ticks=1.0)
                tf_p = "120m"
                for d_i in range(4):
                    d_base = _wts(2024, 4, 8 + d_i, 0, 0)
                    day_5m = []
                    # 09:30..11:30 (24) + 13:00..15:00 (24) = 48 5m bars/day (two exact 24-bar 120m bars)
                    for start_s, cnt_5 in ((9 * 3600 + 1800, 24), (13 * 3600, 24)):
                        for k in range(cnt_5):
                            day_5m.append(d_base + start_s + k * 300)
                    sub_ots.extend(day_5m)
                    p_ots.extend([day_5m[0], day_5m[24]])
                    p_cts.extend([day_5m[23] + 300, day_5m[47] + 300])
                code = "CFFEX.IF"
            else:  # mt4_240m (23h schedule: closed 00:00..01:00, open 01:00..24:00; six H4 bars 00:00, 04:00..20:00)
                spec = InstrumentCostSpec("XAUUSD", "XAUUSD", tick=0.01, sector="MT4_Global", fee_intraday_ticks=1.0, fee_overnight_ticks=1.0)
                tf_p = "240m"
                for d_i in range(3):
                    d_base = _wts(2024, 4, 8 + d_i, 0, 0)
                    for h4 in range(6):
                        b_o = d_base + h4 * 14400
                        b_c = b_o + 14400
                        p_ots.append(b_o)
                        p_cts.append(b_c)
                        s_start = b_o + 3600 if h4 == 0 else b_o
                        for t5 in range(s_start, b_c, 300):
                            sub_ots.append(t5)
                code = "XAUUSD"

            s_ots_arr = np.asarray(sub_ots, dtype=np.int64)
            s_cts_arr = s_ots_arr + 300
            s_px = 2000.0 + np.sin(np.arange(s_ots_arr.size, dtype=np.float64) * 0.1) * 5.0
            sub_ser = build_ohlc_series_from_arrays(
                code, "5m", s_ots_arr, s_px, s_px + 2.0, s_px - 2.0, s_px + 0.5, spec, close_ts=s_cts_arr, is_24x7=(kind == "mt4_240m"), has_price_limits=(kind != "mt4_240m")
            )

            po_arr = np.asarray(p_ots, dtype=np.int64)
            pc_arr = np.asarray(p_cts, dtype=np.int64)
            po, ph, pl, pc = [], [], [], []
            for bo, bc in zip(po_arr.tolist(), pc_arr.tolist()):
                lo_i = int(np.searchsorted(s_ots_arr, bo, side="left"))
                hi_i = int(np.searchsorted(s_ots_arr, bc, side="left"))
                po.append(float(sub_ser.open[lo_i]))
                ph.append(float(np.max(sub_ser.high[lo_i:hi_i])))
                pl.append(float(np.min(sub_ser.low[lo_i:hi_i])))
                pc.append(float(sub_ser.close[hi_i - 1]))
            par_ser = build_ohlc_series_from_arrays(
                code, tf_p, po_arr, np.asarray(po), np.asarray(ph), np.asarray(pl), np.asarray(pc),
                spec, close_ts=pc_arr, is_24x7=(kind == "mt4_240m"), has_price_limits=(kind != "mt4_240m"),
            )
            return par_ser, sub_ser

        for m_kind in ("domestic_120m", "cffex_120m", "mt4_240m"):
            par_s, sub_s = _build_market_fixture(m_kind)
            # 1) Every intact parent bar across all 3 markets MUST pass (`subbar_incomplete == False`)!
            for j in range(par_s.n):
                lo_j = int(np.searchsorted(sub_s.open_ts, int(par_s.open_ts[j]), side="left"))
                hi_j = int(np.searchsorted(sub_s.open_ts, int(par_s.close_ts[j]), side="left"))
                self.assertTrue(
                    _verify_subbar_slice_integrity(
                        sub_s, lo_j, hi_j, int(par_s.open_ts[j]), int(par_s.close_ts[j]),
                        parent_high=float(par_s.high[j]), parent_low=float(par_s.low[j]), parent_series=par_s,
                    ),
                    msg=f"Intact bar {j} failed on {m_kind}",
                )
            sim_ok = simulate_dynamic_ratchet_trade(par_s, 0, 1, 0.02, policy=NoOpStopRatchet(), eval_horizon=4, sub_series=sub_s)
            self.assertFalse(sim_ok.subbar_incomplete)

            # 2) Delete 40% of sub-bars (both scattered & contiguous middle block) -> MUST trigger `subbar_incomplete == True`!
            keep_scattered = (np.arange(sub_s.n) % 5) < 3  # Keeps 60%, deletes 40%!
            sub_bad_scat = build_ohlc_series_from_arrays(
                sub_s.code, "5m", sub_s.open_ts[keep_scattered], sub_s.open[keep_scattered], sub_s.high[keep_scattered],
                sub_s.low[keep_scattered], sub_s.close[keep_scattered], sub_s.cost_spec, close_ts=sub_s.close_ts[keep_scattered],
                is_24x7=(m_kind == "mt4_240m"), has_price_limits=(m_kind != "mt4_240m"),
            )
            sim_bad_scat = simulate_dynamic_ratchet_trade(par_s, 0, 1, 0.02, policy=NoOpStopRatchet(), eval_horizon=4, sub_series=sub_bad_scat)
            self.assertTrue(sim_bad_scat.subbar_incomplete, msg=f"Scattered 40% deletion missed on {m_kind}")

            # Contiguous middle 40% deletion inside bar 1
            lo_1 = int(np.searchsorted(sub_s.open_ts, int(par_s.open_ts[1]), side="left"))
            hi_1 = int(np.searchsorted(sub_s.open_ts, int(par_s.close_ts[1]), side="left"))
            n_1 = hi_1 - lo_1
            del_cnt = max(1, int(round(0.40 * n_1)))
            del_lo = lo_1 + (n_1 - del_cnt) // 2
            keep_contig = np.ones(sub_s.n, dtype=bool)
            keep_contig[del_lo : del_lo + del_cnt] = False
            sub_bad_contig = build_ohlc_series_from_arrays(
                sub_s.code, "5m", sub_s.open_ts[keep_contig], sub_s.open[keep_contig], sub_s.high[keep_contig],
                sub_s.low[keep_contig], sub_s.close[keep_contig], sub_s.cost_spec, close_ts=sub_s.close_ts[keep_contig],
                is_24x7=(m_kind == "mt4_240m"), has_price_limits=(m_kind != "mt4_240m"),
            )
            sim_bad_contig = simulate_dynamic_ratchet_trade(par_s, 0, 1, 0.02, policy=NoOpStopRatchet(), eval_horizon=4, sub_series=sub_bad_contig)
            self.assertTrue(sim_bad_contig.subbar_incomplete, msg=f"Contiguous 40% deletion missed on {m_kind}")

    def test_59_v592_ut8_winsorized_top5pct_and_occam_g1_wide_fixed_selection(self) -> None:
        """[v5.9.2 UT-8]: Top-5% winsorization caps top 5% trades to `+1.90R` (not 0.0R); when `G2` has zero net
        advantage over `G1_wide_fixed`, Occam penalty (`0.015R * n_free_params`) selects 2-parameter `G1_wide_fixed`."""
        from quant_lib.self_learner.exit_learner import (
            ParametricStopRatchet,
            build_precomputed_entry_episode,
            compute_winsorized_top_pct_net_r,
            fit_parametric_ratchet_on_oof_episodes,
        )

        # 1) Exact Winsorized-Top-5% (`+1.90R` cap) check on 40 trades (`ceil(0.05 * 40) = 2` top trades)
        r_40 = np.full(40, 0.25, dtype=np.float64)
        w_40 = np.ones(40, dtype=np.float64)
        r_40[7], w_40[7] = 5.20, 1.0   # Top #1 weighted (+5.20R -> capped to 1.0 * 1.90 = +1.90R)
        r_40[19], w_40[19] = 4.80, 0.5 # Top #2 weighted (+2.40R -> capped to 0.5 * 1.90 = +0.95R)
        win_sum = compute_winsorized_top_pct_net_r(r_40, weights=w_40, top_pct=0.05, cap_r=1.90)
        exp_sum = 38 * 0.25 + 1.90 + 0.95
        self.assertAlmostEqual(win_sum, exp_sum, places=12)

        # 2) Occam Razor Tie-Break: 30 non-overlapping episodes where winners march monotonically to +3.6R by bar 10
        # (never pulling back >= 1.5R after +2R) and losers hit -1.0R on bar 1 (before step_k=2 stall).
        # Thus `G1_wide_fixed (3.5R, 12b, 2p)` and `G2 (fl=0.85/1.25/1.60, tr=1.5..2.2, tp=3.5R, h=12, 4p/5p)`
        # produce IDENTICAL trajectories & net R, while both strongly beat `NoOp (2.0R, 8b)`!
        spec = InstrumentCostSpec("SHFE.cu", "cu", tick=10.0, sector="Metals_NewEnergy", fee_intraday_ticks=0.2, fee_overnight_ticks=0.2)
        n_bars = 30 * 20 + 40
        ts_all = _wts(2023, 1, 3, 9, 0) + np.arange(n_bars, dtype=np.int64) * 7200
        o_p = np.full(n_bars, 70000.0, dtype=np.float64)
        h_p = np.full(n_bars, 70050.0, dtype=np.float64)
        l_p = np.full(n_bars, 69950.0, dtype=np.float64)
        c_p = np.full(n_bars, 70000.0, dtype=np.float64)

        s_log = 0.016
        r_log = 0.75 * s_log  # 0.012
        entry_indices = []
        for k_ep in range(30):
            b0 = 10 + k_ep * 20
            entry_indices.append(b0)
            o_p[b0] = c_p[b0] = 70000.0
            h_p[b0], l_p[b0] = 70050.0, 69950.0
            if k_ep % 2 == 0:
                # Smooth monotonic trend reaching +3.60R on bar 10 (beats 2.0R/8b cleanly, zero pullback -> trail/floor never fire!)
                for step in range(1, 15):
                    prev_r = min(3.70, 0.36 * (step - 1))
                    cur_r = min(3.70, 0.36 * step)
                    o_p[b0 + step] = 70000.0 * np.exp(prev_r * r_log)
                    c_p[b0 + step] = 70000.0 * np.exp(cur_r * r_log)
                    h_p[b0 + step] = max(o_p[b0 + step], c_p[b0 + step]) * 1.0005
                    l_p[b0 + step] = min(o_p[b0 + step], c_p[b0 + step]) * 0.9995
            else:
                # Immediate bar-1 initial stop (-1.10R on step_k=1, so step_k=2..3 stall never fires either!)
                o_p[b0 + 1] = 70000.0
                h_p[b0 + 1] = 70020.0
                l_p[b0 + 1] = 70000.0 * np.exp(-1.15 * r_log)
                c_p[b0 + 1] = 70000.0 * np.exp(-1.05 * r_log)

        ser_occam = build_ohlc_series_from_arrays("SHFE.cu", "120m", ts_all, o_p, h_p, l_p, c_p, spec, close_ts=ts_all + 7200, is_24x7=False)
        eps_occam = [
            build_precomputed_entry_episode(ser_occam, b_i, 1, s_log, fold_val_year=2023, signal_bar_idx=b_i)
            for b_i in entry_indices
        ]
        sel_pol, sel_diag = fit_parametric_ratchet_on_oof_episodes(eps_occam)
        self.assertIsInstance(sel_pol, ParametricStopRatchet)
        assert isinstance(sel_pol, ParametricStopRatchet)
        self.assertEqual(sel_pol.family_role, "g1_wide_fixed")
        self.assertEqual(sel_pol.n_free_params, 2)
        self.assertEqual(sel_pol.post_2r_floor_r, 0.0)
        self.assertEqual(sel_pol.trail_drawback_r, 0.0)
        self.assertEqual(sel_pol.stall_min_step, 0)
        self.assertAlmostEqual(sel_diag["complexity_penalty_r"], 2 * 0.015, places=12)

    def test_60_v592_c10_contract_arms_fidelity_and_subbar_adversarial_regressions(self) -> None:
        """[v5.9.2 C-02/C-06/C-09/C-10 Stage A Adversarial Regressions]:
        1) BLOCKER-1 & BLOCKER-4: 10d `SHFE.rb` `120m+5m` right-truncation `<= v0` (`entry_idx=0` & straddler) has 0-bit
           difference vs physically truncated series `<= v0` even when hitting SL, and tail `entry_idx=27/30` has `subbar_incomplete == False`;
        2) BLOCKER-2: Multi-bar recurring `>= 40%` contiguous middle sub-bar deletion across ALL morning/first bars -> `subbar_incomplete == True`;
        3) BLOCKER-3: MT4 `00:00..04:00` rollover H4 dual-touch (`01:05` TP before `01:50` SL) -> `exit_code == +1` & `subbar_incomplete == False`,
           and single complete `5m` dual-touch -> conservative `-1` WITHOUT false `subbar_incomplete == True`;
        4) C-09 & C-10: End-to-end `audit_phase2_contract_arms_fidelity` across `G0 / G1+ / G1_wide_fixed / G1_wide_trail / G2` +
           `compare_portfolio_arms` unweighted Winsorized delta + bare new-listing `normalize_underlying_symbol` (`ao2505 -> SHFE.ao`)."""
        from quant_lib.self_learner.archive_audit import audit_phase2_contract_arms_fidelity
        from quant_lib.self_learner.exit_learner import (
            NoOpStopRatchet,
            ParametricStopRatchet,
            _verify_subbar_slice_integrity,
            build_precomputed_entry_episode,
            normalize_underlying_symbol,
            simulate_dynamic_ratchet_trade,
        )
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            UNCONSTRAINED_G0_RISK_CONFIG,
            compare_portfolio_arms,
            compute_paired_right_tail_retention,
            run_portfolio_simulation,
        )

        # Bare contract normalization for new listings (`ARCHIVE_NEW_LISTINGS_HOLDOUT_6`)
        self.assertEqual(normalize_underlying_symbol("ao2505"), "SHFE.ao")
        self.assertEqual(normalize_underlying_symbol("IM2412"), "CFFEX.IM")
        self.assertEqual(normalize_underlying_symbol("lc2411"), "GFEX.lc")

        # Build 10-day 100% complete `SHFE.rb` `120m` (3 bars/day: 21:00..23:00 [24], 09:00..11:15 w/ 900s halt [24], 11:15..15:00 w/ 7200s lunch [21]) + `5m`
        spec_rb = InstrumentCostSpec("SHFE.rb", "rb", tick=1.0, sector="Ferrous", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        sub_ots_10d: list[int] = []
        p_ots_10d: list[int] = []
        p_cts_10d: list[int] = []
        for d_i in range(10):
            # Prior evening 21:00..23:00 (24 bars) + Day 09:00..10:15 (15) + 10:30..11:30 (12) + 13:30..15:00 (18) = 69 5m bars/day
            d_prev_night = _wts(2024, 4, 7 + d_i, 21, 0)
            d_day = _wts(2024, 4, 8 + d_i, 0, 0)
            day_5m: list[int] = [d_prev_night + k * 300 for k in range(24)]
            for start_s, cnt_5 in ((9 * 3600, 15), (10 * 3600 + 1800, 12), (13 * 3600 + 1800, 18)):
                for k in range(cnt_5):
                    day_5m.append(d_day + start_s + k * 300)
            sub_ots_10d.extend(day_5m)
            p_ots_10d.extend([day_5m[0], day_5m[24], day_5m[48]])
            p_cts_10d.extend([day_5m[23] + 300, day_5m[47] + 300, day_5m[68] + 300])

        s_ots = np.asarray(sub_ots_10d, dtype=np.int64)
        s_cts = s_ots + 300
        # Dip sharply on bar 1 (day 0 morning) so bar-0 entry hits SL inside bar 1!
        s_open = np.full(s_ots.size, 3600.0, dtype=np.float64)
        s_high = np.full(s_ots.size, 3610.0, dtype=np.float64)
        s_low = np.full(s_ots.size, 3590.0, dtype=np.float64)
        s_close = np.full(s_ots.size, 3600.0, dtype=np.float64)
        s_low[30:40] = 3480.0
        s_close[30:40] = 3500.0
        # Also dip on day 3 bar 10 so straddler entry_idx=9 hits SL at bar 10!
        b10_s_lo = 3 * 69 + 24
        s_low[b10_s_lo + 4 : b10_s_lo + 10] = 3480.0
        s_close[b10_s_lo + 4 : b10_s_lo + 10] = 3500.0

        sub_rb_10d = build_ohlc_series_from_arrays("SHFE.rb2410", "5m", s_ots, s_open, s_high, s_low, s_close, spec_rb, close_ts=s_cts, is_24x7=False)
        po_arr = np.asarray(p_ots_10d, dtype=np.int64)
        pc_arr = np.asarray(p_cts_10d, dtype=np.int64)
        po, ph, pl, pc = [], [], [], []
        for bo, bc in zip(po_arr.tolist(), pc_arr.tolist()):
            li = int(np.searchsorted(s_ots, bo, side="left"))
            hi = int(np.searchsorted(s_ots, bc, side="left"))
            po.append(float(sub_rb_10d.open[li]))
            ph.append(float(np.max(sub_rb_10d.high[li:hi])))
            pl.append(float(np.min(sub_rb_10d.low[li:hi])))
            pc.append(float(sub_rb_10d.close[hi - 1]))
        par_rb_10d = build_ohlc_series_from_arrays("SHFE.rb2410", "120m", po_arr, np.asarray(po), np.asarray(ph), np.asarray(pl), np.asarray(pc), spec_rb, close_ts=pc_arr, is_24x7=False)

        # (1a) BLOCKER-1 check at BOTH `entry_idx = 0` (`v0 = close_ts[1]`) and `entry_idx = 9` (`v0 = close_ts[10]`):
        for e_idx, v0_cut in ((0, int(par_rb_10d.close_ts[1])), (9, int(par_rb_10d.close_ts[10]))):
            ep_full = build_precomputed_entry_episode(par_rb_10d, e_idx, 1, 0.02, sub_series=sub_rb_10d, contract_code="SHFE.rb2410")
            sim_from_full = simulate_dynamic_ratchet_trade(
                ep_full.series, ep_full.entry_idx, 1, 0.02, policy=NoOpStopRatchet(),
                sub_series=ep_full.sub_series, cutoff_close_ts=v0_cut, settle_on_series_end=True,
                subbar_break_profile=ep_full.subbar_break_profile,
            )
            p_keep = par_rb_10d.close_ts <= v0_cut
            s_keep = sub_rb_10d.close_ts <= v0_cut
            par_trunc = build_ohlc_series_from_arrays(
                "SHFE.rb2410", "120m", par_rb_10d.open_ts[p_keep], par_rb_10d.open[p_keep], par_rb_10d.high[p_keep],
                par_rb_10d.low[p_keep], par_rb_10d.close[p_keep], spec_rb, close_ts=par_rb_10d.close_ts[p_keep], is_24x7=False,
            )
            sub_trunc = build_ohlc_series_from_arrays(
                "SHFE.rb2410", "5m", sub_rb_10d.open_ts[s_keep], sub_rb_10d.open[s_keep], sub_rb_10d.high[s_keep],
                sub_rb_10d.low[s_keep], sub_rb_10d.close[s_keep], spec_rb, close_ts=sub_rb_10d.close_ts[s_keep], is_24x7=False,
            )
            ep_trunc = build_precomputed_entry_episode(par_trunc, e_idx, 1, 0.02, sub_series=sub_trunc, contract_code="SHFE.rb2410")
            sim_from_trunc = simulate_dynamic_ratchet_trade(
                ep_trunc.series, ep_trunc.entry_idx, 1, 0.02, policy=NoOpStopRatchet(),
                sub_series=ep_trunc.sub_series, cutoff_close_ts=v0_cut, settle_on_series_end=True,
                subbar_break_profile=ep_trunc.subbar_break_profile,
            )
            self.assertFalse(sim_from_full.subbar_incomplete)
            self.assertEqual(sim_from_full.subbar_incomplete, sim_from_trunc.subbar_incomplete)
            self.assertEqual(sim_from_full.exit_price, sim_from_trunc.exit_price)
            self.assertEqual(sim_from_full.net_1t_r, sim_from_trunc.net_1t_r)
            self.assertEqual(sim_from_full.actual_exit_ts, sim_from_trunc.actual_exit_ts)

        # (1b) BLOCKER-4 check: Tail-of-series `entry_idx = 27` (last day night session of 30-bar series) MUST NOT false-positive!
        ep_tail = build_precomputed_entry_episode(par_rb_10d, 27, 1, 0.02, sub_series=sub_rb_10d, contract_code="SHFE.rb2410")
        self.assertFalse(ep_tail.baseline_sim.subbar_incomplete)

        # (2) BLOCKER-2 check: Recurring 41.7% (10/24) middle deletion across ALL morning bars on 4-day `CFFEX.IF`!
        spec_if = InstrumentCostSpec("CFFEX.IF", "IF", tick=0.2, sector="Equity_Index", fee_intraday_ticks=1.0, fee_overnight_ticks=1.0)
        if_sub_ots: list[int] = []
        if_p_ots: list[int] = []
        if_p_cts: list[int] = []
        for d_i in range(4):
            d_base = _wts(2024, 4, 8 + d_i, 0, 0)
            morn = [d_base + 9 * 3600 + 1800 + k * 300 for k in range(24)]
            aft = [d_base + 13 * 3600 + k * 300 for k in range(24)]
            if_p_ots.extend([morn[0], aft[0]])
            if_p_cts.extend([morn[-1] + 300, aft[-1] + 300])
            # Delete middle 10 sub-bars (indices 7..16 -> 3000s dropout) in EVERY SINGLE morning bar!
            if_sub_ots.extend(morn[:7] + morn[17:] + aft)
        if_s_arr = np.asarray(if_sub_ots, dtype=np.int64)
        if_px = np.full(if_s_arr.size, 3500.0, dtype=np.float64)
        sub_if_corrupt = build_ohlc_series_from_arrays("CFFEX.IF", "5m", if_s_arr, if_px, if_px + 5.0, if_px - 5.0, if_px, spec_if, close_ts=if_s_arr + 300, is_24x7=False)
        par_if = build_ohlc_series_from_arrays(
            "CFFEX.IF", "120m", np.asarray(if_p_ots, dtype=np.int64), np.full(8, 3500.0), np.full(8, 3505.0),
            np.full(8, 3495.0), np.full(8, 3500.0), spec_if, close_ts=np.asarray(if_p_cts, dtype=np.int64), is_24x7=False,
        )
        lo_m0 = int(np.searchsorted(sub_if_corrupt.open_ts, int(par_if.open_ts[0]), side="left"))
        hi_m0 = int(np.searchsorted(sub_if_corrupt.open_ts, int(par_if.close_ts[0]), side="left"))
        self.assertFalse(
            _verify_subbar_slice_integrity(
                sub_if_corrupt, lo_m0, hi_m0, int(par_if.open_ts[0]), int(par_if.close_ts[0]),
                parent_high=3505.0, parent_low=3495.0, parent_series=par_if,
            )
        )

        # (3) BLOCKER-3 check: MT4 `XAUUSD` `00:00..04:00` rollover H4 dual-touch (`01:05` hits +2R TP BEFORE `01:50` hits -1R SL)
        spec_xau = InstrumentCostSpec("XAUUSD", "XAUUSD", tick=0.01, sector="MT4_Global", fee_intraday_ticks=1.0, fee_overnight_ticks=1.0)
        mt4_sub_ots: list[int] = []
        mt4_p_ots: list[int] = []
        mt4_p_cts: list[int] = []
        for d_i in range(3):
            d_base = _wts(2024, 4, 8 + d_i, 0, 0)
            for h4 in range(6):
                bo = d_base + h4 * 14400
                bc = bo + 14400
                mt4_p_ots.append(bo)
                mt4_p_cts.append(bc)
                for t5 in range(bo + (3600 if h4 == 0 else 0), bc, 300):
                    mt4_sub_ots.append(t5)
        ms_ots = np.asarray(mt4_sub_ots, dtype=np.int64)
        mo = np.full(ms_ots.size, 2000.0, dtype=np.float64)
        mh = np.full(ms_ots.size, 2002.0, dtype=np.float64)
        ml = np.full(ms_ots.size, 1998.0, dtype=np.float64)
        mc = np.full(ms_ots.size, 2000.0, dtype=np.float64)
        # Enter long at Day 1 last H4 bar (`entry_idx = 5`, close = 2000.0, sigma_log = 0.01 -> +2R = 1.5% ~ 2030.23, -1R = -0.75% ~ 1985.06).
        # Next bar (`j = 6`, Day 2 `00:00..04:00` rollover bar, first 5m starts at `01:00`):
        lo_j6 = int(np.searchsorted(ms_ots, mt4_p_ots[6], side="left"))
        mh[lo_j6 + 1] = 2040.0  # `01:05` hits +2R TP first!
        ml[lo_j6 + 10] = 1975.0 # `01:50` drops past -1R SL later!
        sub_mt4 = build_ohlc_series_from_arrays("XAUUSD", "5m", ms_ots, mo, mh, ml, mc, spec_xau, close_ts=ms_ots + 300, is_24x7=True, has_price_limits=False)
        mp_o, mp_h, mp_l, mp_c = [], [], [], []
        for bo, bc in zip(mt4_p_ots, mt4_p_cts):
            li = int(np.searchsorted(ms_ots, bo, side="left"))
            hi = int(np.searchsorted(ms_ots, bc, side="left"))
            mp_o.append(float(sub_mt4.open[li]))
            mp_h.append(float(np.max(sub_mt4.high[li:hi])))
            mp_l.append(float(np.min(sub_mt4.low[li:hi])))
            mp_c.append(float(sub_mt4.close[hi - 1]))
        par_mt4 = build_ohlc_series_from_arrays(
            "XAUUSD", "240m", np.asarray(mt4_p_ots, dtype=np.int64), np.asarray(mp_o), np.asarray(mp_h),
            np.asarray(mp_l), np.asarray(mp_c), spec_xau, close_ts=np.asarray(mt4_p_cts, dtype=np.int64), is_24x7=True, has_price_limits=False,
        )
        sim_mt4_dual = simulate_dynamic_ratchet_trade(par_mt4, 5, 1, 0.01, policy=NoOpStopRatchet(), sub_series=sub_mt4)
        self.assertEqual(sim_mt4_dual.exit_code, 1)
        self.assertEqual(sim_mt4_dual.exit_reason, "tp_hit")
        self.assertFalse(sim_mt4_dual.subbar_incomplete)

        # Also test single complete 5m sub-bar touching BOTH TP and SL: conservative `-1` WITHOUT false `subbar_incomplete == True`!
        mh_same = mh.copy()
        ml_same = ml.copy()
        ml_same[lo_j6 + 1] = 1975.0  # Same `01:05` 5m sub-bar touches BOTH +2R and -1R!
        sub_mt4_same = build_ohlc_series_from_arrays("XAUUSD", "5m", ms_ots, mo, mh_same, ml_same, mc, spec_xau, close_ts=ms_ots + 300, is_24x7=True, has_price_limits=False)
        sim_mt4_same5m = simulate_dynamic_ratchet_trade(par_mt4, 5, 1, 0.01, policy=NoOpStopRatchet(), sub_series=sub_mt4_same)
        self.assertEqual(sim_mt4_same5m.exit_code, -1)
        self.assertFalse(sim_mt4_same5m.subbar_incomplete)

        # (4) C-09 & C-10 end-to-end multi-arm `audit_phase2_contract_arms_fidelity` (`G0 / G1+ / G1_wide_fixed / G1_wide_trail / G2`)
        con_eps = [
            build_precomputed_entry_episode(par_rb_10d, 3, 1, 0.015, sub_series=sub_rb_10d, fold_val_year=2024, signal_bar_idx=3, contract_code="SHFE.rb2410"),
            build_precomputed_entry_episode(par_rb_10d, 15, 1, 0.015, sub_series=sub_rb_10d, fold_val_year=2024, signal_bar_idx=15, contract_code="SHFE.rb2410"),
        ]
        idx_eps = [
            build_precomputed_entry_episode(par_rb_10d, 3, 1, 0.015, sub_series=sub_rb_10d, fold_val_year=2024, signal_bar_idx=3, contract_code="SHFE.rb"),
            build_precomputed_entry_episode(par_rb_10d, 15, 1, 0.015, sub_series=sub_rb_10d, fold_val_year=2024, signal_bar_idx=15, contract_code="SHFE.rb"),
        ]
        arms_5 = {
            "G0": NoOpStopRatchet(),
            "G1+": NoOpStopRatchet(),
            "G1_wide_fixed": ParametricStopRatchet(stall_min_step=0, post_2r_floor_r=0.0, trail_drawback_r=0.0, tp_cap_r=4.5, max_hold_bars=12),
            "G1_wide_trail": ParametricStopRatchet(stall_min_step=0, post_2r_floor_r=0.0, trail_drawback_r=1.8, tp_cap_r=4.5, max_hold_bars=12),
            "G2": ParametricStopRatchet(stall_min_step=2, post_2r_floor_r=1.25, trail_drawback_r=1.8, tp_cap_r=4.5, max_hold_bars=12),
        }
        fid = audit_phase2_contract_arms_fidelity(
            con_eps,
            policy_arms=arms_5,
            index_episodes=idx_eps,
            eval_start_date="2024-04-01",
            eval_end_date="2024-04-30",
        )
        self.assertEqual(set(fid["arms"].keys()), {"G0", "G1+", "G1_wide_fixed", "G1_wide_trail", "G2"})
        for arm_k, arm_d in fid["arms"].items():
            self.assertEqual(arm_d["contract_subbar_incomplete_count"], 0, msg=f"{arm_k} had subbar_incomplete")
            self.assertIn("relative_basis_retention_vs_g0", arm_d)
            self.assertIn("contract_next_open_retention", arm_d)

        # Verify `compare_portfolio_arms` & `compute_paired_right_tail_retention` C-09 unweighted Winsorized fields
        rep_g0 = run_portfolio_simulation([e.baseline_sim for e in con_eps], config=UNCONSTRAINED_G0_RISK_CONFIG, eval_start_date="2024-04-01", eval_end_date="2024-04-30", include_accepted_ledger=True)
        rep_g1 = run_portfolio_simulation([e.baseline_sim for e in con_eps], config=CONSTRAINED_PORTFOLIO_RISK_CONFIG, eval_start_date="2024-04-01", eval_end_date="2024-04-30", include_accepted_ledger=True)
        cmp_rep = compare_portfolio_arms(rep_g0, rep_g1, rep_g1)
        self.assertIn("delta_winsorized_top5pct_unweighted_trades_net_1t_r", cmp_rep["g2_minus_g1_pure_ratchet_effect"])
        rt_rep = compute_paired_right_tail_retention([e.baseline_sim for e in con_eps], [e.baseline_sim for e in con_eps], eval_start_date="2024-04-01", eval_end_date="2024-04-30")
        self.assertIn("cand_winsorized_top5pct_unweighted_net_1t_r", rt_rep)

    def test_61_v593_ut9_dedicated_role_pools_and_relative_winrate_guardrail(self) -> None:
        """[v5.9.3 UT-9 (`F-01` & `F-02`)]:
        1) `wide_fixed` (6 cands, 2p), `wide_trail` (18 cands, 3p), and `post2r_floor_ratchet` (108 cands, 4p/5p, fl>0)
           strictly exclude `NoOp` (zero cross-role fallback) while preserving all 133 canonical prior grid values;
        2) On a synthetic contract fold with `wr_base ~= 0.372` (42/113) and `wr_cand ~= 0.354` (40/113 >= wr_base - 0.045),
           `_score_policy_on_training_episodes` NEVER triggers a `-100` win-rate cliff veto (`passes_guardrail == True`)."""
        from quant_lib.self_learner.exit_learner import (
            ParametricStopRatchet,
            _build_parametric_candidate_grid,
            _score_policy_on_training_episodes,
            build_precomputed_entry_episode,
            run_nested_expanding_oof_exit_learning,
        )

        # 1) F-01: Strict dedicated role pool isolation & 133 canonical parameter invariance
        pool_noop = _build_parametric_candidate_grid(mode="noop")
        pool_wf = _build_parametric_candidate_grid(mode="wide_fixed")
        pool_wt = _build_parametric_candidate_grid(mode="wide_trail")
        pool_g2 = _build_parametric_candidate_grid(mode="post2r_floor_ratchet")
        pool_full = _build_parametric_candidate_grid(mode="full")

        self.assertEqual(len(pool_noop), 1)
        self.assertEqual(len(pool_wf), 6)
        self.assertEqual(len(pool_wt), 18)
        self.assertEqual(len(pool_g2), 108)
        self.assertEqual(len(pool_full), 133)

        for p_wf in pool_wf:
            self.assertNotEqual(p_wf.family_role, "noop")
            self.assertEqual(p_wf.family_role, "g1_wide_fixed")
            self.assertEqual(p_wf.n_free_params, 2)
            self.assertEqual(p_wf.post_2r_floor_r, 0.0)
            self.assertEqual(p_wf.trail_drawback_r, 0.0)
        self.assertEqual({p.tp_cap_r for p in pool_wf}, {3.5, 4.5, 5.5})
        self.assertEqual({p.max_hold_bars for p in pool_wf}, {12, 16})

        for p_wt in pool_wt:
            self.assertNotIn(p_wt.family_role, {"noop", "g1_wide_fixed"})
            self.assertEqual(p_wt.family_role, "g1_wide_trail")
            self.assertEqual(p_wt.n_free_params, 3)
            self.assertEqual(p_wt.post_2r_floor_r, 0.0)
        self.assertEqual({p.trail_drawback_r for p in pool_wt}, {1.5, 1.8, 2.2})

        for p_g2 in pool_g2:
            self.assertNotIn(p_g2.family_role, {"noop", "g1_wide_fixed", "g1_wide_trail"})
            self.assertEqual(p_g2.family_role, "g2_post2r_ratchet")
            self.assertIn(p_g2.n_free_params, {4, 5})
            self.assertGreater(p_g2.post_2r_floor_r, 0.0)
        self.assertEqual({p.post_2r_floor_r for p in pool_g2}, {0.85, 1.25, 1.60})
        self.assertEqual({p.stall_min_step for p in pool_g2}, {0, 2})

        # 2) F-02: Synthetic contract fold (`113` non-overlapping episodes):
        #    `NoOp (2.0R/8b)` wins `42 / 113 = 0.37168` (`0.372`), while `G2 (fl=1.25R, tr=1.8R, tp=4.5R, h=12)`
        #    wins `40 / 113 = 0.35398` (`0.354`, below the old `0.36` cliff yet `>= wr_base - 0.045 = 0.32668`!).
        spec = InstrumentCostSpec("SHFE.cu", "cu", tick=10.0, sector="Metals_NewEnergy", fee_intraday_ticks=0.2, fee_overnight_ticks=0.2)
        n_ep = 113
        n_bars = n_ep * 20 + 60
        ts_all = _wts(2021, 1, 4, 9, 0) + np.arange(n_bars, dtype=np.int64) * 7200
        p0 = 70000.0
        o_p = np.full(n_bars, p0, dtype=np.float64)
        h_p = np.full(n_bars, p0 + 30.0, dtype=np.float64)
        l_p = np.full(n_bars, p0 - 30.0, dtype=np.float64)
        c_p = np.full(n_bars, p0, dtype=np.float64)

        s_log = 0.016
        r_log = 0.75 * s_log  # 0.012
        entry_indices: list[int] = []
        winners_40 = ["big_win"] * 18 + ["med_rev"] * 22
        others_73 = ["marginal"] * 2 + ["loss"] * 71
        # Deterministic even interleaving (<= 2 mild -0.50R losses between winners, so both NoOp & G2 recover to HWM at every winner!)
        archetypes: list[str] = []
        o_cursor = 0
        for w_i, w_arch in enumerate(winners_40):
            archetypes.append(w_arch)
            take_n = 2 if w_i < 33 else 1
            archetypes.extend(others_73[o_cursor : o_cursor + take_n])
            o_cursor += take_n
        self.assertEqual(len(archetypes), n_ep)
        for k_ep, arch in enumerate(archetypes):
            b0 = 10 + k_ep * 20
            entry_indices.append(b0)
            o_p[b0] = c_p[b0] = p0
            h_p[b0], l_p[b0] = p0 + 30.0, p0 - 30.0
            if arch == "big_win":
                # 18 big-trend winners: march +0.43R/bar with +2.35R gap open on bar 5 -> +4.65R by bar 11
                # (`NoOp` exits at +2.35R tp_gap -> unambiguously Top-10% baseline winners; `G2` captures +4.5R!)
                for st in range(1, 16):
                    r_prev = 2.35 if st == 5 else min(4.70, 0.43 * (st - 1))
                    r_cur = max(r_prev, min(4.70, 0.43 * st))
                    o_p[b0 + st] = p0 * np.exp(r_prev * r_log)
                    c_p[b0 + st] = p0 * np.exp(r_cur * r_log)
                    h_p[b0 + st] = max(o_p[b0 + st], c_p[b0 + st]) * 1.0004
                    l_p[b0 + st] = min(o_p[b0 + st], c_p[b0 + st]) * 0.9996
            elif arch == "med_rev":
                # 22 medium +2.15R reversal winners: bar 1..2 touches +2.15R & closes +1.85R, bar 3 opens +1.70R and reverses intraday to -0.35R
                # (`NoOp` takes +2.0R; `G2` hits +1.25R positive profit-floor ratchet_stop > 0!)
                o_p[b0 + 1], h_p[b0 + 1], l_p[b0 + 1], c_p[b0 + 1] = p0, p0 * np.exp(1.10 * r_log), p0 * np.exp(-0.05 * r_log), p0 * np.exp(1.00 * r_log)
                o_p[b0 + 2], h_p[b0 + 2], l_p[b0 + 2], c_p[b0 + 2] = p0 * np.exp(1.00 * r_log), p0 * np.exp(2.15 * r_log), p0 * np.exp(0.95 * r_log), p0 * np.exp(1.85 * r_log)
                o_p[b0 + 3], h_p[b0 + 3], l_p[b0 + 3], c_p[b0 + 3] = p0 * np.exp(1.70 * r_log), p0 * np.exp(1.75 * r_log), p0 * np.exp(-0.45 * r_log), p0 * np.exp(-0.35 * r_log)
                for st in range(4, 16):
                    o_p[b0 + st] = c_p[b0 + st] = p0 * np.exp(-0.35 * r_log)
                    h_p[b0 + st] = p0 * np.exp(-0.25 * r_log)
                    l_p[b0 + st] = p0 * np.exp(-0.45 * r_log)
            elif arch == "marginal":
                # 2 marginal slow-drift bar-8 winners (+0.30R at bar 8) that drift down to -0.25R by bar 12!
                for st in range(1, 9):
                    o_p[b0 + st] = c_p[b0 + st] = p0 * np.exp(0.30 * r_log)
                    h_p[b0 + st] = p0 * np.exp(0.34 * r_log)
                    l_p[b0 + st] = p0 * np.exp(0.10 * r_log)
                for st in range(9, 16):
                    o_p[b0 + st] = c_p[b0 + st] = p0 * np.exp(-0.25 * r_log)
                    h_p[b0 + st] = p0 * np.exp(-0.15 * r_log)
                    l_p[b0 + st] = p0 * np.exp(-0.35 * r_log)
            else:
                # 71 clean mild -0.50R losers across bars 1..15 (never hits -1.0R or +0.40R)
                for st in range(1, 16):
                    o_p[b0 + st] = p0 * np.exp(-0.52 * r_log)
                    c_p[b0 + st] = p0 * np.exp(-0.50 * r_log)
                    h_p[b0 + st] = p0 * np.exp(-0.35 * r_log)
                    l_p[b0 + st] = p0 * np.exp(-0.60 * r_log)

        ser_syn = build_ohlc_series_from_arrays("SHFE.cu2109", "120m", ts_all, o_p, h_p, l_p, c_p, spec, close_ts=ts_all + 7200, is_24x7=False)
        eps_113 = [
            build_precomputed_entry_episode(ser_syn, b_i, 1, s_log, fold_val_year=2021, signal_bar_idx=b_i, contract_code="SHFE.cu2109")
            for b_i in entry_indices
        ]
        cand_g2 = ParametricStopRatchet(stall_min_step=0, post_2r_floor_r=1.25, trail_drawback_r=1.8, tp_cap_r=4.5, max_hold_bars=12)
        sc = _score_policy_on_training_episodes(eps_113, cand_g2)
        self.assertAlmostEqual(round(sc["base_win_rate_1t"], 3), 0.372, places=3)
        self.assertAlmostEqual(round(sc["win_rate_1t"], 3), 0.354, places=3)
        self.assertLess(sc["win_rate_1t"], 0.36)
        self.assertGreaterEqual(sc["win_rate_1t"], sc["base_win_rate_1t"] - 0.045)
        self.assertTrue(sc["passes_physical_guardrail"])
        self.assertTrue(sc["passes_winsor_positive"])
        self.assertTrue(sc["passes_guardrail"])
        self.assertGreater(sc["score"], 0.0)

        # Verify Nested-OOF Fold 1 (2022) never collapses ANY dedicated role pool (`wide_fixed`, `wide_trail`, `parametric`, `hazard`) to `NoOp`!
        v0_2022 = int(ser_syn.close_ts[-1]) + 7200
        folds_2 = [
            {"val_year": 2021, "val_start_ts": int(ser_syn.open_ts[0]) - 7200, "val_end_ts": v0_2022},
            {"val_year": 2022, "val_start_ts": v0_2022, "val_end_ts": v0_2022 + 30 * 86400},
        ]
        nested = run_nested_expanding_oof_exit_learning(eps_113, folds_2)
        self.assertEqual(nested["wide_fixed_policy_by_year"][2021].policy_name, "noop_fixed_barrier")
        self.assertEqual(nested["parametric_policy_by_year"][2021].policy_name, "noop_fixed_barrier")
        self.assertEqual(nested["wide_fixed_policy_by_year"][2022].family_role, "g1_wide_fixed")
        self.assertEqual(nested["wide_trail_policy_by_year"][2022].family_role, "g1_wide_trail")
        self.assertEqual(nested["parametric_policy_by_year"][2022].family_role, "g2_post2r_ratchet")
        self.assertGreater(nested["parametric_policy_by_year"][2022].post_2r_floor_r, 0.0)
        self.assertNotEqual(nested["hazard_policy_by_year"][2022].policy_name, "noop_fixed_barrier")

    def test_62_v593_ut10_low_volume_20d_two_tier_sector_share_anti_crowding(self) -> None:
        """[v5.9.3 UT-10 (`F-03` & `F-04`)]:
        1) On a low-frequency synthetic stream where trailing 20-day total deployed units stay in `6.0u ~ 10.0u` (`< 12.0u`)
           while `Energy_Chem` triggers densely (40% raw signal share), `min_total_units = 4.0` + two-tier share throttle
           (`>22% -> 0.50u`, `>25% -> 0.25u`) activates BOTH tiers and strictly caps `Energy_Chem` risk share `<= 26.0%`;
        2) Multi-level Occam's Razor ladder (`2p -> 3p -> 4/5p -> Hazard`) promotes only on `>= +10% Calmar` or `p < 0.10`."""
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            PortfolioRiskConfig,
            evaluate_multi_level_occam_ladder,
            run_portfolio_simulation,
        )

        self.assertAlmostEqual(CONSTRAINED_PORTFOLIO_RISK_CONFIG.rolling_sector_min_total_units, 4.0, places=9)
        self.assertAlmostEqual(CONSTRAINED_PORTFOLIO_RISK_CONFIG.rolling_sector_tier1_share, 0.22, places=9)
        self.assertAlmostEqual(CONSTRAINED_PORTFOLIO_RISK_CONFIG.rolling_sector_tier2_share, 0.25, places=9)

        def _mk_sim(sym: str, sec: str, d_obj: dt.date, r1: float = 1.0) -> Phase2TradeSimulation:
            t_in = _wts(d_obj.year, d_obj.month, d_obj.day, 9, 30)
            t_out = _wts(d_obj.year, d_obj.month, d_obj.day, 15, 0)
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=2,
                decision_close_ts=t_in, entry_ts=t_in, actual_exit_ts=t_out, direction=1,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=2, exit_code=1, exit_reason="tp_hit",
                ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
                bar_close_mtm_r=((t_out, r1),), gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75,
                net_2t_sigma=(r1 - 0.04) * 0.75, gross_r=r1, net_1t_r=r1, net_2t_r=r1 - 0.04,
                mfe_r=max(0.0, r1), mae_r=0.0, stop_overshoot_r=0.0, entry_edge_score=0.35,
            )

        # Build a 20-trading-day low-frequency window with 10 raw single-day signals (6 across 6 non-Energy sectors
        # + 4 densely clustered Energy_Chem signals = 40.0% raw signal share, total 20d volume `8.0u..10.0u` inside `6.0u..10.0u < 12.0u`!).
        weekdays_20: list[dt.date] = []
        d_cur = dt.date(2024, 3, 4)
        while len(weekdays_20) < 20:
            if d_cur.weekday() < 5:
                weekdays_20.append(d_cur)
            d_cur += dt.timedelta(days=1)

        cycle_schedule = [
            (0, "SHFE.rb", "Ferrous"),
            (2, "DCE.m", "Oils_Agri"),
            (4, "SHFE.cu", "Metals_NewEnergy"),
            (6, "INE.sc", "Energy_Chem"),       # tot=3.0 < 4.0 -> 1.00u (tot becomes 4.00u, Energy=1.00u = 25.0%)
            (8, "SHFE.ru", "Energy_Chem"),      # tot=4.0 >= 4.0, share=25.0% > 22.0% -> Tier 1 `0.50u` (Energy=1.50u, tot=4.50u = 33.3%)
            (10, "SHFE.sp", "Energy_Chem"),     # tot=4.5 >= 4.0, share=33.3% > 25.0% -> Tier 2 `0.25u` (Energy=1.75u, tot=4.75u)
            (12, "CFFEX.IF", "Equity_Index"),
            (14, "CFFEX.T", "Treasury_Bond"),
            (16, "CZCE.TA", "Energy_Chem"),     # tot=6.75 >= 4.0, share=1.75/6.75=25.93% > 25.0% -> Tier 2 `0.25u` (Energy=2.00u, tot=7.00u)
            (18, "SHFE.au", "Precious_Metals"), # tot becomes 8.00u (inside 6.0u..10.0u < 12.0u!), Energy share = 2.00/8.00 = 25.00% <= 26.0%!
        ]
        stream_low_vol: list[Phase2TradeSimulation] = [
            _mk_sim(sym_s, sec_s, weekdays_20[d_rel]) for d_rel, sym_s, sec_s in cycle_schedule
        ]

        # Control check: old v5.9.2 config (`min_total_units=12.0`, single-tier `0.25`) stayed completely asleep (`10.0u < 12.0u` -> `40.0% >> 26.0%`)!
        old_v592_cfg = PortfolioRiskConfig(
            rolling_sector_min_total_units=12.0,
            rolling_sector_tier1_share=0.25,
            rolling_sector_tier2_share=0.99,
        )
        rep_old = run_portfolio_simulation(
            stream_low_vol, config=old_v592_cfg,
            trading_calendar_days=[d.isoformat() for d in weekdays_20],
            eval_start_date=weekdays_20[0].isoformat(), eval_end_date=weekdays_20[-1].isoformat(),
        )
        self.assertAlmostEqual(rep_old["execution_counts"]["total_deployed_risk_units"], 10.0, places=9)
        self.assertAlmostEqual(rep_old["by_sector"]["Energy_Chem"]["risk_share"], 0.40, places=6)

        # v5.9.3 check (`min_total_units=4.0`, `>22% -> 0.50u`, `>25% -> 0.25u`): activates BOTH tiers (`8.0u` in `6.0u..10.0u`) & caps Energy_Chem <= 26.0%!
        rep_new = run_portfolio_simulation(
            stream_low_vol, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            trading_calendar_days=[d.isoformat() for d in weekdays_20],
            eval_start_date=weekdays_20[0].isoformat(), eval_end_date=weekdays_20[-1].isoformat(),
        )
        self.assertAlmostEqual(rep_new["execution_counts"]["total_deployed_risk_units"], 8.0, places=9)
        ec_share_new = float(rep_new["by_sector"]["Energy_Chem"]["risk_share"])
        self.assertAlmostEqual(ec_share_new, 0.25, places=9)
        self.assertLessEqual(ec_share_new, 0.26)
        self.assertLessEqual(float(rep_new["account_metrics_7"]["max_sector_risk_share"]), 0.26)
        self.assertEqual(rep_new["execution_counts"]["throttle_breakdown"]["rolling_20d_tier1_050x"], 1)
        self.assertEqual(rep_new["execution_counts"]["throttle_breakdown"]["rolling_20d_tier2_025x"], 2)

        # 2) F-04 ③: Multi-Level Occam's Razor Ladder verification (`2p -> 3p -> 4p -> Hazard`)
        gates_all_pass = {
            ak: {"gates_1_to_5_pass_count": 5, "all_gates_1_to_5_pass": True}
            for ak in ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic")
        }
        # 3p lifts Calmar +15% over 2p (`1.30 -> 1.495`), while 4p lifts only +3% (`1.54`) with p=0.28 and Hazard lifts +1% (`1.55`) with p=0.40 -> selects `G1_wide_trail (3p)`!
        occ_3p = evaluate_multi_level_occam_ladder(
            gates_1_to_5_by_arm=gates_all_pass,
            calmar_by_arm={"G1_wide_fixed": 1.30, "G1_wide_trail": 1.50, "G2_parametric": 1.54, "G2_hazard_logistic": 1.55},
            paired_bootstrap_fn=lambda a, b: {
                "paired_cluster_mean_delta_2t_r": 0.02,
                "block_bootstrap_p_one_sided_2t": 0.28,
                "calendar_10d_block_p_one_sided_2t": 0.30,
            },
        )
        self.assertTrue(occ_3p["pass"])
        self.assertTrue(occ_3p["occam_dimensionality_reduction_triggered"])
        self.assertEqual(occ_3p["occam_selected_winner_arm"], "G1_wide_trail")

        # When ZERO arms pass Gates 1..5 -> `pass` is strictly `False` (Terminus Branch B)!
        gates_none_pass = {
            ak: {"gates_1_to_5_pass_count": 4, "all_gates_1_to_5_pass": False}
            for ak in ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic")
        }
        occ_fail = evaluate_multi_level_occam_ladder(
            gates_1_to_5_by_arm=gates_none_pass,
            calmar_by_arm={"G1_wide_fixed": 0.90, "G1_wide_trail": 1.05, "G2_parametric": 1.18, "G2_hazard_logistic": 1.10},
            paired_bootstrap_fn=lambda a, b: {
                "paired_cluster_mean_delta_2t_r": 0.03,
                "block_bootstrap_p_one_sided_2t": 0.12,
                "calendar_10d_block_p_one_sided_2t": 0.14,
            },
        )
        self.assertFalse(occ_fail["pass"])

    def test_63_scale_isomorphic_wave_dedup_causal_lock_and_portfolio_cap(self) -> None:
        """[Scale-Isomorphic Wave Dedup]: Same-wave multi-TF merge (`30m 10-20-35` vs `60m 5-10-20`), micro-stop >=10t preference,
        lagged post-stop double-loss prevention, anchor anti-chaining, zero look-ahead, shuffle invariance, & mirror symmetry."""
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            UNCONSTRAINED_G0_RISK_CONFIG,
            run_portfolio_simulation,
        )
        from quant_lib.self_learner.scale_isomorphic_dedup import assign_causal_wave_clusters

        def _mk_tf_sim(
            sym: str,
            sec: str,
            t_close: int,
            t_in: int,
            t_out: int,
            *,
            sgn: int = 1,
            tf: str = "60m",
            fms: tuple[int, int, int] = (10, 20, 35),
            stop_ticks: float | None = 16.0,
            r1: float = 1.5,
            score: float = 0.40,
        ) -> Phase2TradeSimulation:
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=2,
                decision_close_ts=t_close, entry_ts=t_in, actual_exit_ts=t_out, direction=sgn,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=2, exit_code=1 if r1 > 0 else -1, exit_reason="tp_hit" if r1 > 0 else "sl_initial",
                ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
                bar_close_mtm_r=((t_out, r1),), gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75,
                net_2t_sigma=(r1 - 0.04) * 0.75, gross_r=r1, net_1t_r=r1, net_2t_r=r1 - 0.04,
                mfe_r=max(0.0, r1), mae_r=max(0.0, -r1), stop_overshoot_r=0.0,
                entry_edge_score=score, timeframe=tf, ma_fms=fms, initial_stop_ticks=stop_ticks,
            )

        t_1030 = _wts(2024, 6, 10, 10, 30)
        t_1050 = _wts(2024, 6, 10, 10, 50)
        t_1100 = _wts(2024, 6, 10, 11, 0)
        t_1400 = _wts(2024, 6, 10, 14, 0)
        t_next = _wts(2024, 6, 11, 10, 0)
        t_next_out = _wts(2024, 6, 11, 14, 0)

        # Case 1: Simultaneous 11:00 triggers on SHFE.rb:
        #   - 15m (20,35,50) [phys_s=750] with too-tight 6-tick stop (<10t safety floor) -> skipped for primary!
        #   - 30m (10,20,35) [phys_s=1050] with valid 14-tick stop (>=10t) -> MUST win primary!
        #   - 60m (5,10,20)  [phys_s=1200] with 26-tick stop -> merged into same WaveCluster & blocked!
        s_15m_narrow = _mk_tf_sim("SHFE.rb", "Ferrous", t_1100, t_1100, t_1400, tf="15m", fms=(20, 35, 50), stop_ticks=6.0, r1=-1.0)
        s_30m_good = _mk_tf_sim("SHFE.rb", "Ferrous", t_1100, t_1100, t_1400, tf="30m", fms=(10, 20, 35), stop_ticks=14.0, r1=2.0)
        s_60m_dup = _mk_tf_sim("SHFE.rb", "Ferrous", t_1100, t_1100, t_1400, tf="60m", fms=(5, 10, 20), stop_ticks=26.0, r1=1.2)

        # Case 2: Lagged post-stop duplicate on DCE.m:
        #   - 30m (10,20,35) fires at 10:30 and STOPS OUT early at 10:50 (-1.0R; symbol slot is now FREE at 11:00!).
        #   - 60m (5,10,20) fires at 11:00 (30m lag <= 2*60m) on the exact same physical wave (-1.0R).
        #   - Constrained portfolio MUST block the 11:00 lagged duplicate so same wave never loses -2.0R!
        m_30m_early = _mk_tf_sim("DCE.m", "Oils_Agri", t_1030, t_1030, t_1050, tf="30m", fms=(10, 20, 35), stop_ticks=12.0, r1=-1.0)
        m_60m_lagged = _mk_tf_sim("DCE.m", "Oils_Agri", t_1100, t_1100, t_1400, tf="60m", fms=(5, 10, 20), stop_ticks=22.0, r1=-1.0)

        # Case 3: Genuine next-day wave on SHFE.rb -> distinct WaveCluster, MUST be accepted!
        s_next_wave = _mk_tf_sim("SHFE.rb", "Ferrous", t_next, t_next, t_next_out, tf="60m", fms=(10, 20, 35), stop_ticks=18.0, r1=1.8)

        stream = [s_60m_dup, s_15m_narrow, s_30m_good, m_30m_early, m_60m_lagged, s_next_wave]
        rep = run_portfolio_simulation(
            stream, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20", include_accepted_ledger=True,
        )
        self.assertEqual(rep["execution_counts"]["n_accepted_trades"], 3)
        self.assertEqual(rep["execution_counts"]["blocked_breakdown"]["scale_isomorphic_wave_dedup"], 3)
        self.assertEqual(rep["execution_counts"]["n_raw_wave_clusters"], 3)
        self.assertEqual(rep["execution_counts"]["n_accepted_wave_clusters"], 3)
        self.assertEqual(rep["constitution_metrics_7"]["n_independent_wave_clusters"], 3)
        self.assertLessEqual(rep["execution_counts"]["max_wave_cluster_deployed_units"], 1.0 + 1e-9)
        self.assertLessEqual(rep["execution_counts"]["peak_same_symbol_concurrent_units"], 1.0 + 1e-9)
        acc_tfs = [(row["key"].split("|")[0], row["timeframe"]) for row in rep["_accepted_ledger"]]
        self.assertIn(("SHFE.rb", "30m"), acc_tfs)
        self.assertNotIn(("SHFE.rb", "15m"), acc_tfs)
        self.assertAlmostEqual(rep["by_symbol"]["DCE.m"]["total_weighted_net_1t_r"], -1.0, places=9)

        # Unconstrained G0 allows the post-stop 11:00 re-fire (2 trades, -2.0R), yet independent wave count stays 3 (no DoF inflation)
        rep_g0 = run_portfolio_simulation(
            [m_30m_early, m_60m_lagged], config=UNCONSTRAINED_G0_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
        )
        self.assertEqual(rep_g0["execution_counts"]["n_accepted_trades"], 2)
        self.assertEqual(rep_g0["constitution_metrics_7"]["n_independent_wave_clusters"], 1)

        # Permutation invariance, zero future look-ahead, anchor anti-chaining (15m vs 240m), & mirror symmetry
        s_240m_macro = _mk_tf_sim("SHFE.rb", "Ferrous", t_1100, t_1100, t_1400, tf="240m", fms=(10, 20, 35), stop_ticks=45.0)
        base_prefix = [m_30m_early, s_60m_dup, s_30m_good, s_15m_narrow, m_60m_lagged]
        asg_prefix = assign_causal_wave_clusters(base_prefix)
        asg_with_future = assign_causal_wave_clusters(base_prefix + [s_next_wave, s_240m_macro])
        self.assertEqual(asg_prefix, asg_with_future[: len(base_prefix)])

        # Shuffle invariance on primary/dedup classification
        rng = np.random.default_rng(20261208)
        perm = rng.permutation(len(base_prefix)).tolist()
        asg_shuf = assign_causal_wave_clusters([base_prefix[i] for i in perm])
        restored = [None] * len(base_prefix)
        for shuf_pos, orig_pos in enumerate(perm):
            restored[orig_pos] = asg_shuf[shuf_pos]
        for a0, a1 in zip(asg_prefix, restored):
            self.assertEqual(a0.is_cluster_primary, a1.is_cluster_primary)
            self.assertEqual(a0.dedup_reason, a1.dedup_reason)

        # Mirror symmetry (`direction -> -direction`)
        mirrored = [
            _mk_tf_sim(
                x.symbol, x.sector, x.decision_close_ts, x.entry_ts, x.actual_exit_ts,
                sgn=-x.direction, tf=x.timeframe, fms=x.ma_fms, stop_ticks=x.initial_stop_ticks,
                r1=x.net_1t_r, score=x.entry_edge_score,
            )
            for x in base_prefix
        ]
        self.assertEqual(
            [(a.wave_cluster_id, a.is_cluster_primary, a.dedup_reason) for a in asg_prefix],
            [(a.wave_cluster_id, a.is_cluster_primary, a.dedup_reason) for a in assign_causal_wave_clusters(mirrored)],
        )

    def test_64_independent_sleeve_daily_mtm_synthesis(self) -> None:
        """Exact daily MTM synthesis of independent sleeves: single-sleeve identity + anti-correlated DD cancellation."""
        from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
        from quant_lib.self_learner.portfolio_sim import (
            CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            run_portfolio_simulation,
            synthesize_independent_sleeves,
        )

        def _mk_s(sym: str, sec: str, day_in: int, day_out: int, r1: float, r2: float | None = None) -> Phase2TradeSimulation:
            t_in = _wts(2024, 6, day_in, 10, 0)
            t_out = _wts(2024, 6, day_out, 14, 0)
            r2v = (r1 - 0.05) if r2 is None else r2
            return Phase2TradeSimulation(
                symbol=sym, sector=sec, fold_val_year=2024, entry_idx=0, exit_idx=2,
                decision_close_ts=t_in - 3600, entry_ts=t_in, actual_exit_ts=t_out, direction=1,
                entry_price=100.0, exit_price=101.0, sigma_log_entry=0.02, initial_risk_sigma=0.75,
                bars_held=2, exit_code=1 if r1 > 0 else -1, exit_reason="tp_hit" if r1 > 0 else "sl_initial",
                ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
                bar_close_mtm_r=((t_out, r1),), gross_sigma=r1 * 0.75, net_1t_sigma=r1 * 0.75,
                net_2t_sigma=r2v * 0.75, gross_r=r1, net_1t_r=r1, net_2t_r=r2v,
                mfe_r=max(0.0, r1), mae_r=max(0.0, -r1), stop_overshoot_r=0.0,
                entry_edge_score=0.9, timeframe="60m", ma_fms=(10, 20, 35), initial_stop_ticks=15.0,
            )

        # Sleeve A: +2R on day 3, -1R on day 5, +2R on day 10
        sl_a = [_mk_s("SHFE.rb", "Ferrous", 3, 3, 2.0), _mk_s("SHFE.rb", "Ferrous", 5, 5, -1.0), _mk_s("DCE.m", "Oils_Agri", 10, 10, 2.0)]
        # Sleeve B: exact mirror on days 3 and 5 (-2R / +1R) + +2R on day 12 (tests exact daily cancellation!)
        sl_b = [_mk_s("DCE.p", "Oils_Agri", 3, 3, -2.0), _mk_s("DCE.p", "Oils_Agri", 5, 5, 1.0), _mk_s("SHFE.cu", "Nonferrous", 12, 12, 2.0)]

        rep_a = run_portfolio_simulation(
            sl_a, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
            universe_symbols=("SHFE.rb", "DCE.m", "DCE.p", "SHFE.cu"),
            include_accepted_ledger=True, include_daily_series=True,
        )
        rep_b = run_portfolio_simulation(
            sl_b, config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
            universe_symbols=("SHFE.rb", "DCE.m", "DCE.p", "SHFE.cu"),
            include_accepted_ledger=True, include_daily_series=True,
        )

        # 1) Single-sleeve weight 1.0 MUST reproduce run_portfolio_simulation to machine precision!
        syn_a = synthesize_independent_sleeves(
            [("A", rep_a, 1.0)],
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
            universe_symbols=("SHFE.rb", "DCE.m", "DCE.p", "SHFE.cu"),
        )
        self.assertAlmostEqual(syn_a["account_metrics_7"]["final_equity_mult"], rep_a["account_metrics_7"]["final_equity_mult"], places=10)
        self.assertAlmostEqual(syn_a["account_metrics_7"]["max_dd_hwm_pct"], rep_a["account_metrics_7"]["max_dd_hwm_pct"], places=10)
        self.assertAlmostEqual(syn_a["constitution_metrics_7"]["total_weighted_net_1t_r"], rep_a["constitution_metrics_7"]["total_weighted_net_1t_r"], places=10)
        self.assertAlmostEqual(syn_a["constitution_metrics_7"]["winsorized_top5pct_trades_net_1t_r"], rep_a["constitution_metrics_7"]["winsorized_top5pct_trades_net_1t_r"], places=10)
        self.assertEqual(syn_a["account_metrics_7"]["longest_dd_days"], rep_a["account_metrics_7"]["longest_dd_days"])

        # 2) 50/50 synthesis of A + B cancels days 3 & 5 completely -> 0.0% MaxDD!
        syn_ab = synthesize_independent_sleeves(
            [("A", rep_a, 0.5), ("B", rep_b, 0.5)],
            eval_start_date="2024-06-01", eval_end_date="2024-06-20",
            universe_symbols=("SHFE.rb", "DCE.m", "DCE.p", "SHFE.cu"),
        )
        self.assertLess(syn_ab["account_metrics_7"]["max_dd_hwm_pct"], 1e-6)
        self.assertLessEqual(syn_ab["risk_bounds"]["max_theoretical_same_symbol_units"], 1.0 + 1e-9)
        self.assertAlmostEqual(syn_ab["constitution_metrics_7"]["total_weighted_net_1t_r"], 2.0, places=9)
        self.assertLess(syn_ab["pairwise_orthogonality"]["A__vs__B"]["daily_return_pearson_corr"], -0.5)


if __name__ == "__main__":
    unittest.main()
