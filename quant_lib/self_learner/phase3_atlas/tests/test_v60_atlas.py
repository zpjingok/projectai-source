"""Adversarial unit tests (UT-1 ~ UT-12) for self_learner v6.0.2 Phase 3 Atlas.

Stage A Gate: ALL 12 tests MUST pass 100% green before executing Stage B.
Run with:
    PYTHONPATH=quant_lib:. .venv/bin/python -m unittest discover -s quant_lib/self_learner/phase3_atlas/tests -v
"""

from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from self_learner.data_guard import InstrumentCostSpec, OHLCVSeries
from self_learner.portfolio_sim import compute_winsorized_top_pct_net_r
from self_learner.phase3_atlas import LeakageGuardError
from self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    DESIGN_2025_START_TS,
    LOWCOST6_SYMBOLS,
    MT4_2025_START_UTC,
    HistoricalEventPool,
    _EventPoolBuilder,
    _detect_wide_aperture_candidates,
    _scan_single_series_into_builder,
    _summarize_pool_slice,
    apply_causal_non_overlap_mask,
    audit_short_tf_5m10m_and_shadow_wins,
    build_track2_truth_audit,
    scan_domestic_index_history,
    scan_domestic_real_contract_history,
    scan_mt4_history,
    simulate_candidate_event_outcomes,
)
from self_learner.phase3_atlas.fsm_distiller import (
    distill_pure_pre2025_whitebox_rules,
    evaluate_11_fsms_on_window,
    reconcile_strategies_to_canonical_11,
)
from self_learner.phase3_atlas.formula_gap_detector import (
    evaluate_formula_3gate_admission,
    evaluate_neighbor_residual_tear,
    recall_historical_twins,
    run_track3_formula_gap_engine,
    verify_builtin_probe_f1_invariance,
)
from self_learner.phase3_atlas.run_v60_atlas import _peak_rss_mb, run_v60_atlas_pipeline
from self_learner.phase3_atlas.sample_atlas import (
    build_track1_atlas_summary,
    fit_historical_scaler,
    fit_pre2025_pure_prototype_bank,
    fit_unsupervised_atlas,
)
from self_learner.phase3_atlas.sample_loader import (
    FORBIDDEN_OUTCOME_FIELDS,
    MarketSeriesResolver,
    infer_native_strategy_fms,
    load_manual_samples,
    load_shadow_signals,
    strip_forbidden_outcome_fields,
)
from self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    PROBE_4_FEATURE_NAMES,
    SeriesFeatureCache,
    SubSeriesCache,
    UpperSeriesCache,
    compute_wide_and_probes_22d,
)

N_FEATURES_18 = len(CORE_18_FEATURE_NAMES)
N_PROBES_4 = len(PROBE_4_FEATURE_NAMES)

REPO_ROOT = Path(__file__).resolve().parents[4]
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
SAMPLES_ROOT = REPO_ROOT / "strategy-research-v2"
MT4_SQLITE = REPO_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"


def _make_synthetic_multitf(
    *,
    n_30m: int = 720,
    seed: int = 2024,
    base_price: float = 3800.0,
    start_ts: int = 1672531200,  # 2023-01-01 00:00:00 UTC (strictly pre-2025)
) -> tuple[
    tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
]:
    """Generate strictly aligned 5m -> 30m -> 120m synthetic OHLC arrays."""
    rng = np.random.default_rng(seed)
    n_5m = n_30m * 6
    open_5m = start_ts + np.arange(n_5m, dtype=np.int64) * 300
    close_5m = open_5m + 300

    # Smooth regime shifts (uptrend + pullback + consolidation)
    t_grid = np.linspace(0.0, 12.0 * np.pi, n_5m)
    drift = 0.08 * np.sin(t_grid) + 0.05 * np.cos(0.35 * t_grid)
    shocks = rng.normal(0.0, 1.8, size=n_5m)
    c5 = base_price + np.cumsum(drift + shocks)
    o5 = np.empty_like(c5)
    o5[0] = base_price
    o5[1:] = c5[:-1]
    w_up = np.abs(rng.normal(0.0, 1.1, size=n_5m))
    w_dn = np.abs(rng.normal(0.0, 1.1, size=n_5m))
    h5 = np.maximum(o5, c5) + w_up
    l5 = np.minimum(o5, c5) - w_dn

    # Aggregate 6 x 5m -> 30m
    o30 = o5.reshape(n_30m, 6)[:, 0].copy()
    h30 = np.max(h5.reshape(n_30m, 6), axis=1).copy()
    l30 = np.min(l5.reshape(n_30m, 6), axis=1).copy()
    c30 = c5.reshape(n_30m, 6)[:, -1].copy()
    open_30 = open_5m.reshape(n_30m, 6)[:, 0].copy()
    close_30 = close_5m.reshape(n_30m, 6)[:, -1].copy()

    # Aggregate 4 x 30m -> 120m
    n_120m = n_30m // 4
    m = n_120m * 4
    o120 = o30[:m].reshape(n_120m, 4)[:, 0].copy()
    h120 = np.max(h30[:m].reshape(n_120m, 4), axis=1).copy()
    l120 = np.min(l30[:m].reshape(n_120m, 4), axis=1).copy()
    c120 = c30[:m].reshape(n_120m, 4)[:, -1].copy()
    open_120 = open_30[:m].reshape(n_120m, 4)[:, 0].copy()
    close_120 = close_30[:m].reshape(n_120m, 4)[:, -1].copy()

    return (
        (open_30, close_30, o30, h30, l30, c30),
        (open_120, close_120, o120, h120, l120, c120),
        (open_5m, close_5m, o5, h5, l5, c5),
    )


def _make_caches(
    b30: tuple[np.ndarray, ...],
    b120: tuple[np.ndarray, ...],
    b5: tuple[np.ndarray, ...],
    *,
    tick: float = 1.0,
) -> tuple[SeriesFeatureCache, UpperSeriesCache, SubSeriesCache]:
    c30 = SeriesFeatureCache.from_arrays(
        open_ts=b30[0], close_ts=b30[1], open_p=b30[2], high_p=b30[3], low_p=b30[4], close_p=b30[5],
        symbol="SYNTH", timeframe="30m", tick=tick,
    )
    c120 = UpperSeriesCache.from_arrays(
        open_ts=b120[0], close_ts=b120[1], open_p=b120[2], high_p=b120[3], low_p=b120[4], close_p=b120[5],
        timeframe="120m",
    )
    c5 = SubSeriesCache.from_arrays(
        open_ts=b5[0], close_ts=b5[1], open_p=b5[2], high_p=b5[3], low_p=b5[4], close_p=b5[5],
        timeframe="5m",
    )
    return c30, c120, c5


def _make_synthetic_ohlcv_series(
    b: tuple[np.ndarray, ...],
    *,
    symbol: str = "SHFE.rb2405",
    code: str = "SHFE.rb",
    timeframe: str = "30m",
    tf_seconds: int = 1800,
    tick: float = 1.0,
    limit_lock_dir: np.ndarray | None = None,
) -> OHLCVSeries:
    open_ts, close_ts, o, h, l, c = b
    n = len(c)
    spec = InstrumentCostSpec(
        code=code,
        name=code,
        tick=tick,
        sector="ferrous",
        fee_intraday_ticks=0.2,
        fee_overnight_ticks=0.2,
    )
    lld = np.zeros(n, dtype=np.int8) if limit_lock_dir is None else np.asarray(limit_lock_dir, dtype=np.int8)
    return OHLCVSeries(
        symbol=symbol,
        code=code,
        timeframe=timeframe,
        tf_seconds=tf_seconds,
        open_ts=open_ts.astype(np.int64),
        close_ts=close_ts.astype(np.int64),
        open=o.astype(np.float64),
        high=h.astype(np.float64),
        low=l.astype(np.float64),
        close=c.astype(np.float64),
        is_limit_lock=(lld != 0),
        cost_spec=spec,
        limit_lock_dir=lld,
        eval_window_mask=np.ones(n, dtype=bool),
    )


def _make_dummy_pool(
    *,
    n: int = 60,
    track_name: str = "domestic_contract",
    close_ts: np.ndarray | None = None,
    features_18: np.ndarray | None = None,
    probes_4: np.ndarray | None = None,
    symbols: list[str] | None = None,
    contracts: list[str] | None = None,
    sym_idx: np.ndarray | None = None,
    contract_idx: np.ndarray | None = None,
    entry_ts: np.ndarray | None = None,
    fixed2r_exit_ts: np.ndarray | None = None,
    trail3p_exit_ts: np.ndarray | None = None,
    fixed2r_net_1t: np.ndarray | None = None,
    fixed2r_net_2t: np.ndarray | None = None,
    trail3p_net_1t: np.ndarray | None = None,
    trail3p_net_2t: np.ndarray | None = None,
    hit_3r_before_sl: np.ndarray | None = None,
    instant_stop: np.ndarray | None = None,
    blocked_limit_lock: np.ndarray | None = None,
) -> HistoricalEventPool:
    rng = np.random.default_rng(77)
    base_ts = 1672531200 + np.arange(n, dtype=np.int64) * 86400
    cts = base_ts + 1800 if close_ts is None else np.asarray(close_ts, dtype=np.int64)
    ots = cts - 1800
    ets = cts if entry_ts is None else np.asarray(entry_ts, dtype=np.int64)
    f2_ex = ets + 7200 if fixed2r_exit_ts is None else np.asarray(fixed2r_exit_ts, dtype=np.int64)
    t3_ex = ets + 10800 if trail3p_exit_ts is None else np.asarray(trail3p_exit_ts, dtype=np.int64)
    f18 = rng.normal(0.0, 1.0, size=(n, N_FEATURES_18)).astype(np.float32) if features_18 is None else np.asarray(features_18, dtype=np.float32)
    p4 = rng.normal(0.0, 1.0, size=(n, N_PROBES_4)).astype(np.float32) if probes_4 is None else np.asarray(probes_4, dtype=np.float32)
    return HistoricalEventPool(
        track_name=track_name,
        features_18=f18,
        probes_4=p4,
        probe_avail=np.ones((n, N_PROBES_4), dtype=bool),
        open_ts=ots,
        close_ts=cts,
        entry_ts=ets,
        sgn=np.ones(n, dtype=np.int8),
        stop_ticks=np.full(n, 25.0, dtype=np.float32),
        ret_h_1t=np.zeros((n, 5), dtype=np.float32),
        ret_h_2t=np.zeros((n, 5), dtype=np.float32),
        mfe_48h_r=np.full(n, 2.0, dtype=np.float32),
        mae_48h_r=np.full(n, -0.5, dtype=np.float32),
        hit_3r_before_sl=np.zeros(n, dtype=bool) if hit_3r_before_sl is None else np.asarray(hit_3r_before_sl, dtype=bool),
        fade_1p5r_to_0r=np.zeros(n, dtype=bool),
        instant_stop=np.zeros(n, dtype=bool) if instant_stop is None else np.asarray(instant_stop, dtype=bool),
        fixed2r_net_1t=np.full(n, 0.5, dtype=np.float32) if fixed2r_net_1t is None else np.asarray(fixed2r_net_1t, dtype=np.float32),
        fixed2r_net_2t=np.full(n, 0.4, dtype=np.float32) if fixed2r_net_2t is None else np.asarray(fixed2r_net_2t, dtype=np.float32),
        fixed2r_exit_ts=f2_ex,
        trail3p_net_1t=np.full(n, 0.6, dtype=np.float32) if trail3p_net_1t is None else np.asarray(trail3p_net_1t, dtype=np.float32),
        trail3p_net_2t=np.full(n, 0.5, dtype=np.float32) if trail3p_net_2t is None else np.asarray(trail3p_net_2t, dtype=np.float32),
        trail3p_exit_ts=t3_ex,
        blocked_limit_lock=np.zeros(n, dtype=bool) if blocked_limit_lock is None else np.asarray(blocked_limit_lock, dtype=bool),
        subbar_incomplete=np.zeros(n, dtype=bool),
        sym_idx=np.zeros(n, dtype=np.int16) if sym_idx is None else np.asarray(sym_idx, dtype=np.int16),
        contract_idx=np.zeros(n, dtype=np.int32) if contract_idx is None else np.asarray(contract_idx, dtype=np.int32),
        tf_idx=np.zeros(n, dtype=np.int8),
        ladder_idx=np.zeros(n, dtype=np.int8),
        symbols=symbols or ["SHFE.rb"],
        contracts=contracts or ["SHFE.rb2405"],
        timeframes=["30m"],
        ladders=[(10, 20, 35)],
        audit_counts={"subbar_incomplete_count": 0},
    )


class TestV60AtlasAdversarial(unittest.TestCase):
    """12 adversarial Stage A unit tests (UT-1 ~ UT-12)."""

    # ------------------------------------------------------------------
    # UT-1: Exact causality / zero future leak
    # ------------------------------------------------------------------
    def test_ut01_exact_causality_zero_future_leak(self) -> None:
        b30, b120, b5 = _make_synthetic_multitf(n_30m=720, seed=101)
        c30, c120, c5 = _make_caches(b30, b120, b5)
        t_star = 580
        close_star = int(b30[1][t_star])

        x18_a, p4_a, fl_a = compute_wide_and_probes_22d(
            c30, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120, sub_cache=c5
        )
        self.assertTrue(all(fl_a.values()), f"Expected all 4 probes available, got {fl_a}")

        # Inject +1000% extreme future spike strictly after t_star across all 3 timeframes
        def _spike(b: tuple[np.ndarray, ...], cut_close: int) -> tuple[np.ndarray, ...]:
            ots, cts, o, h, l, c = [arr.copy() for arr in b]
            fut = cts > cut_close
            o[fut] *= 11.0
            h[fut] *= 12.0
            l[fut] *= 10.5
            c[fut] *= 11.5
            return (ots, cts, o, h, l, c)

        b30_m = _spike(b30, close_star)
        b120_m = _spike(b120, close_star)
        b5_m = _spike(b5, close_star)
        c30_m, c120_m, c5_m = _make_caches(b30_m, b120_m, b5_m)

        x18_b, p4_b, _ = compute_wide_and_probes_22d(
            c30_m, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120_m, sub_cache=c5_m
        )
        diff_18 = float(np.max(np.abs(x18_a - x18_b)))
        diff_4 = float(np.max(np.abs(p4_a - p4_b)))
        self.assertEqual(diff_18, 0.0, f"18D causality violation: max_diff={diff_18}")
        self.assertEqual(diff_4, 0.0, f"4D probe causality violation: max_diff={diff_4}")

    # ------------------------------------------------------------------
    # UT-2: Affine mirror symmetry P' = K - P, sgn' = -sgn
    # ------------------------------------------------------------------
    def test_ut02_affine_mirror_symmetry(self) -> None:
        b30, b120, b5 = _make_synthetic_multitf(n_30m=720, seed=202)
        K = 100000.0

        def _mirror(b: tuple[np.ndarray, ...]) -> tuple[np.ndarray, ...]:
            ots, cts, o, h, l, c = b
            return (ots.copy(), cts.copy(), K - o, K - l, K - h, K - c)

        c30, c120, c5 = _make_caches(b30, b120, b5)
        c30_m, c120_m, c5_m = _make_caches(_mirror(b30), _mirror(b120), _mirror(b5))

        for t_star in (540, 583, 640):
            for fms in ((5, 10, 20), (10, 20, 35), (20, 35, 50)):
                for sgn in (1, -1):
                    x18_a, p4_a, _ = compute_wide_and_probes_22d(
                        c30, t_star, sgn=sgn, fms=fms, upper_cache=c120, sub_cache=c5
                    )
                    x18_b, p4_b, _ = compute_wide_and_probes_22d(
                        c30_m, t_star, sgn=-sgn, fms=fms, upper_cache=c120_m, sub_cache=c5_m
                    )
                    err_22 = float(np.max(np.abs(np.concatenate([x18_a, p4_a]) - np.concatenate([x18_b, p4_b]))))
                    self.assertLess(
                        err_22,
                        1e-10,
                        f"Affine mirror symmetry violated at t={t_star}, fms={fms}, sgn={sgn}: err={err_22}",
                    )

    # ------------------------------------------------------------------
    # UT-3: Positive scale invariance P' = alpha * P
    # ------------------------------------------------------------------
    def test_ut03_positive_scale_invariance(self) -> None:
        b30, b120, b5 = _make_synthetic_multitf(n_30m=720, seed=303)
        c30, c120, c5 = _make_caches(b30, b120, b5, tick=1.0)

        for alpha in (13.7, 0.003):
            def _scale(b: tuple[np.ndarray, ...], a: float = alpha) -> tuple[np.ndarray, ...]:
                ots, cts, o, h, l, c = b
                return (ots.copy(), cts.copy(), o * a, h * a, l * a, c * a)

            c30_s, c120_s, c5_s = _make_caches(_scale(b30), _scale(b120), _scale(b5), tick=alpha)
            for t_star in (550, 611):
                x18_a, p4_a, _ = compute_wide_and_probes_22d(
                    c30, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120, sub_cache=c5
                )
                x18_b, p4_b, _ = compute_wide_and_probes_22d(
                    c30_s, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120_s, sub_cache=c5_s
                )
                err_22 = float(np.max(np.abs(np.concatenate([x18_a, p4_a]) - np.concatenate([x18_b, p4_b]))))
                self.assertLess(err_22, 1e-10, f"Scale invariance violated for alpha={alpha}: err={err_22}")

    # ------------------------------------------------------------------
    # UT-4: Real manual samples S-0831 / S-0833 / S-0086 (entry_time=None)
    # ------------------------------------------------------------------
    def test_ut04_manual_samples_tier_anchor_and_ma_check(self) -> None:
        src_dir = SAMPLES_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
        targets = ["S-0831.json", "S-0833.json", "S-0086.json"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp) / "STR-V2-0012_test" / "samples"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for name in targets:
                src_fp = src_dir / name
                self.assertTrue(src_fp.is_file(), f"Missing real sample {src_fp}")
                raw = json.loads(src_fp.read_text(encoding="utf-8"))
                self.assertIsNone(raw.get("entry_time"), f"Expected entry_time=None in {name}")
                shutil.copy2(src_fp, tmp_dir / name)

            resolver = MarketSeriesResolver(
                samples_root=SAMPLES_ROOT,
                domestic_archive=ARCHIVE_ROOT,
                mt4_sqlite=MT4_SQLITE,
            )
            rep = load_manual_samples(tmp_dir, resolver=resolver, source_type="manual_sample", compute_probes=True)
            self.assertEqual(len(rep.unaligned_samples), 0, f"Unexpected unaligned samples: {rep.unaligned_samples}")
            self.assertEqual(len(rep.records), 3)

            by_id = {r.sample_id: r for r in rep.records}
            for sid in ("S-0831", "S-0833", "S-0086"):
                rec = by_id[sid]
                self.assertEqual(len(rec.fms), 3)
                self.assertLess(rec.fms[0], rec.fms[1])
                self.assertLess(rec.fms[1], rec.fms[2])
                self.assertTrue(rec.ma_check_passed)
                self.assertIsNotNone(rec.ma_check_max_err)
                self.assertLess(float(rec.ma_check_max_err), 1e-3, f"{sid} MA err too large: {rec.ma_check_max_err}")
                self.assertIn("inflection", rec.anchor_mode, f"{sid} unexpected anchor_mode={rec.anchor_mode}")
                self.assertGreaterEqual(rec.n_history_bars, 520)
                self.assertTrue(bool(np.all(np.isfinite(rec.features_18))))

                # Verify t_star falls within pullback_end_evidence window (or within ±3 bars for Tier 1)
                raw = json.loads((src_dir / f"{sid}.json").read_text(encoding="utf-8"))
                pb_segs = [s for s in raw.get("ma_segments", []) if s.get("semantic_role") == "pullback_end_evidence"]
                self.assertTrue(len(pb_segs) > 0)
                pb_min = min(int(s["start_time"]) for s in pb_segs)
                pb_max = max(int(s["end_time"]) for s in pb_segs)
                if rec.anchor_mode.startswith("tier2"):
                    self.assertGreaterEqual(rec.t_star, pb_min)
                    self.assertLessEqual(rec.t_star, pb_max)
                else:
                    # Tier 1 allows small shift around main_judgment_time
                    self.assertLessEqual(abs(rec.anchor_shift_bars), 3)

    # ------------------------------------------------------------------
    # UT-5: 2025/2026 anti-peek physical hard lock
    # ------------------------------------------------------------------
    def test_ut05_post_2024_leakage_physical_hard_lock(self) -> None:
        # (a) Physical stripping of outcome / PnL / exit fields
        poisoned = {
            "id": "S-TEST",
            "direction": "long",
            "outcome": "success",
            "pnl": 9999.0,
            "r_multiple": 4.5,
            "exit_time": 1735689600,
            "exit_price": 4500.0,
            "nested": {"pnl_r": 2.0, "status": "win", "keep_me": 42},
        }
        cleaned = strip_forbidden_outcome_fields(poisoned)
        for bad in ("outcome", "pnl", "r_multiple", "exit_time", "exit_price"):
            self.assertNotIn(bad, cleaned)
        self.assertNotIn("pnl_r", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["keep_me"], 42)

        # (b) Scanner & CLI reject history_end_date > 2024-12-31
        with self.assertRaises(LeakageGuardError):
            scan_domestic_index_history(ARCHIVE_ROOT, symbols=("SHFE.rb",), timeframes=("120m",), history_end_date="2025-01-01")
        with self.assertRaises(LeakageGuardError):
            scan_domestic_real_contract_history(ARCHIVE_ROOT, symbols=("SHFE.rb",), timeframes=("120m",), history_end_date="2025-03-01")
        with self.assertRaises(LeakageGuardError):
            scan_mt4_history(MT4_SQLITE, symbols=("XAUUSD",), timeframes=("240m",), history_end_date="2025-01-15")
        with self.assertRaises(LeakageGuardError):
            run_v60_atlas_pipeline(
                samples_root=SAMPLES_ROOT,
                domestic_archive=ARCHIVE_ROOT,
                mt4_sqlite=MT4_SQLITE,
                output_dir=Path(tempfile.gettempdir()) / "should_never_run",
                history_end_date="2025-01-01",
            )

        # (c) Scaler, Track 2 audit, and Track 3 tear/3-gate reject any ts >= 2025-01-01
        rng = np.random.default_rng(55)
        X_ok = rng.normal(size=(80, N_FEATURES_18))
        ts_bad = np.full(80, DESIGN_2025_START_TS - 3600, dtype=np.int64)
        ts_bad[-1] = DESIGN_2025_START_TS  # 2025-01-01 00:00:00+08:00 wall
        with self.assertRaises(LeakageGuardError):
            fit_historical_scaler(X_ok, ts_bad)

        ts_ok = np.full(80, DESIGN_2025_START_TS - 86400, dtype=np.int64)
        scaler = fit_historical_scaler(X_ok, ts_ok)
        Z_ok = scaler.transform(X_ok)
        model = fit_unsupervised_atlas(Z_ok, scaler, k_candidates=(4,), n_bootstrap=5)

        pool_bad = _make_dummy_pool(n=40, close_ts=np.concatenate([ts_ok[:39], np.array([DESIGN_2025_START_TS + 60])]))
        with self.assertRaises(LeakageGuardError):
            build_track2_truth_audit(model, {"clusters": []}, dom_index_pool=pool_bad, dom_contract_pool=None, mt4_pool=None)

        with self.assertRaises(LeakageGuardError):
            evaluate_neighbor_residual_tear(
                Z_ok, np.zeros(80, dtype=bool), np.zeros(80, dtype=bool), ts_bad
            )

        with self.assertRaises(LeakageGuardError):
            evaluate_formula_3gate_admission(
                formula_name="P1",
                cn_name="test",
                dom_X18=X_ok,
                dom_f_new=rng.normal(size=80),
                dom_valid_mask=np.ones(80, dtype=bool),
                dom_hit_3r=np.zeros(80, dtype=bool),
                dom_instant_stop=np.zeros(80, dtype=bool),
                dom_net_2t_r=np.zeros(80),
                dom_close_ts=ts_bad,
            )

        with self.assertRaises(LeakageGuardError):
            run_track3_formula_gap_engine(model, primary_dom_pool=pool_bad, mt4_pool=None)

        # MT4 UTC boundary check
        ts_mt4_bad = np.full(80, MT4_2025_START_UTC - 3600, dtype=np.int64)
        ts_mt4_bad[0] = MT4_2025_START_UTC
        with self.assertRaises(LeakageGuardError):
            fit_historical_scaler(X_ok, ts_mt4_bad, markets=["mt4"] * 80)

    # ------------------------------------------------------------------
    # UT-6: Scaler isolation lock (2025/2026 outliers cannot change hash)
    # ------------------------------------------------------------------
    def test_ut06_scaler_isolation_hash_lock(self) -> None:
        rng = np.random.default_rng(606)
        X_hist = rng.normal(loc=0.5, scale=1.5, size=(500, N_FEATURES_18))
        ts_hist = DESIGN_2025_START_TS - np.arange(1, 501, dtype=np.int64) * 7200

        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "scaler_a.json"
            p2 = Path(tmp) / "scaler_b.json"

            # Run A: normal 2025/2026 manual/seed/shadow features
            scaler_a = fit_historical_scaler(X_hist, ts_hist)
            scaler_a.save(p1)
            Z_manual_a = scaler_a.transform(rng.normal(size=(80, N_FEATURES_18)))
            _ = fit_unsupervised_atlas(Z_manual_a, scaler_a, k_candidates=(4,), n_bootstrap=5)
            h_a = hashlib.sha256(p1.read_bytes()).hexdigest()

            # Run B: extreme ±1e6 outliers injected in 2025/2026 manual/seed/shadow features
            scaler_b = fit_historical_scaler(X_hist, ts_hist)
            X_2026_extreme = np.full((80, N_FEATURES_18), 1e6, dtype=np.float64)
            X_2026_extreme[::2] = -1e6
            Z_manual_b = scaler_b.transform(X_2026_extreme)
            _ = fit_unsupervised_atlas(Z_manual_b, scaler_b, k_candidates=(4,), n_bootstrap=5)
            scaler_b.save(p2)
            h_b = hashlib.sha256(p2.read_bytes()).hexdigest()

            self.assertEqual(h_a, h_b, "scaler_2016_2024.json SHA256 changed when 2025/2026 samples were perturbed!")
            self.assertEqual(float(np.max(np.abs(scaler_a.medians - scaler_b.medians))), 0.0)
            self.assertEqual(float(np.max(np.abs(scaler_a.iqrs - scaler_b.iqrs))), 0.0)

    # ------------------------------------------------------------------
    # UT-7: Wide-aperture dedup + MFE/MAE sub-bar order arbitration
    # ------------------------------------------------------------------
    def test_ut07_wide_aperture_dedup_and_subbar_touch_arbitration(self) -> None:
        # Part A: dedup_bars=4 prevents consecutive duplicate triggers
        b30, _, _ = _make_synthetic_multitf(n_30m=400, seed=707)
        c30 = SeriesFeatureCache.from_arrays(
            open_ts=b30[0], close_ts=b30[1], open_p=b30[2], high_p=b30[3], low_p=b30[4], close_p=b30[5],
            symbol="SYNTH", timeframe="30m", tick=1.0,
        )
        cands = _detect_wide_aperture_candidates(c30, np.ones(c30.n, dtype=bool), min_warmup=260, dedup_bars=4)
        last_by_key: dict[tuple[int, tuple[int, int, int]], int] = {}
        for t_idx, sgn, lad in cands:
            key = (sgn, lad)
            if key in last_by_key:
                self.assertGreaterEqual(t_idx - last_by_key[key], 4, "dedup_bars=4 violated!")
            last_by_key[key] = t_idx

        # Part B: Sub-bar order arbitration (SL-first -> +4R vs +3.5R-first -> -1R)
        n_bars = 40
        t0 = 1700000000
        open_30 = t0 + np.arange(n_bars, dtype=np.int64) * 1800
        close_30 = open_30 + 1800
        entry_px = 1000.0
        r_struct = 10.0  # -1R = 990, +2R = 1020, +3R = 1030, +4R = 1040

        def _build_pair(sl_first: bool) -> tuple[OHLCVSeries, OHLCVSeries]:
            o30 = np.full(n_bars, entry_px, dtype=np.float64)
            h30 = np.full(n_bars, entry_px + 2.0, dtype=np.float64)
            l30 = np.full(n_bars, entry_px - 2.0, dtype=np.float64)
            c30_arr = np.full(n_bars, entry_px, dtype=np.float64)

            # Event at t_idx = 5 -> bar 6 is simultaneous wide bar touching both SL and TP
            # Make parent bar high/low EXACTLY match child 5m extrema (D-75 consistency lock!)
            h30[6] = entry_px + (42.0 if sl_first else 35.0)
            l30[6] = entry_px - 12.0  # -1.2R
            c30_arr[6] = entry_px + (35.0 if sl_first else -11.0)
            c30_arr[7:] = c30_arr[6]
            o30[7:] = c30_arr[6]
            h30[7:] = c30_arr[6] + 1.0
            l30[7:] = c30_arr[6] - 1.0

            ser30 = _make_synthetic_ohlcv_series((open_30, close_30, o30, h30, l30, c30_arr), tick=0.5)

            # Build exact 6 x 5m sub-bars per 30m bar
            n_5 = n_bars * 6
            o5_ts = t0 + np.arange(n_5, dtype=np.int64) * 300
            c5_ts = o5_ts + 300
            o5 = np.repeat(o30, 6)
            h5 = np.repeat(h30, 6)
            l5 = np.repeat(l30, 6)
            c5 = np.repeat(c30_arr, 6)

            # Customize the 6 sub-bars inside bar 6 (indices 36..41)
            for k in range(36, 42):
                o5[k] = entry_px
                h5[k] = entry_px + 2.0
                l5[k] = entry_px - 2.0
                c5[k] = entry_px
            if sl_first:
                # Sub-bar 0 hits -1.2R FIRST, then sub-bar 4 rallies to +4.2R
                l5[36] = entry_px - 12.0
                c5[36] = entry_px - 11.0
                o5[37:40] = entry_px - 11.0
                c5[37:40] = entry_px - 5.0
                h5[40] = entry_px + 42.0
                c5[40] = entry_px + 38.0
                o5[41] = entry_px + 38.0
                c5[41] = entry_px + 35.0
            else:
                # Sub-bar 0 rallies to +3.5R FIRST, then sub-bar 4 drops to -1.2R
                h5[36] = entry_px + 35.0
                c5[36] = entry_px + 32.0
                o5[37:40] = entry_px + 32.0
                c5[37:40] = entry_px + 10.0
                l5[40] = entry_px - 12.0
                c5[40] = entry_px - 11.0
                o5[41] = entry_px - 11.0
                c5[41] = entry_px - 11.0

            ser5 = _make_synthetic_ohlcv_series(
                (o5_ts, c5_ts, o5, h5, l5, c5), timeframe="5m", tf_seconds=300, tick=0.5
            )
            return ser30, ser5

        # Case 1: SL first -> +4.2R later => MUST be Instant Stop (NOT Runner!)
        ser30_a, ser5_a = _build_pair(sl_first=True)
        sim_a = simulate_candidate_event_outcomes(ser30_a, t_idx=5, sgn=1, r_struct=r_struct, sub_series=ser5_a)
        self.assertTrue(sim_a["instant_stop"], f"Expected instant_stop=True, got {sim_a}")
        self.assertFalse(sim_a["hit_3r_before_sl"], f"Optimistic bias! Expected hit_3r_before_sl=False, got {sim_a}")
        self.assertLess(sim_a["fixed2r_net_1t"], -0.9)
        self.assertFalse(sim_a["subbar_incomplete"])

        # Case 2: +3.5R first -> -1.2R later => MUST be Runner + +2R TP!
        ser30_b, ser5_b = _build_pair(sl_first=False)
        sim_b = simulate_candidate_event_outcomes(ser30_b, t_idx=5, sgn=1, r_struct=r_struct, sub_series=ser5_b)
        self.assertTrue(sim_b["hit_3r_before_sl"], f"Expected hit_3r_before_sl=True, got {sim_b}")
        self.assertFalse(sim_b["instant_stop"], f"Expected instant_stop=False, got {sim_b}")
        self.assertGreater(sim_b["fixed2r_net_1t"], 1.5)
        self.assertFalse(sim_b["subbar_incomplete"])

        # Case 3: No sub-series -> strict conservative SL-first (zero optimistic bias)
        sim_c = simulate_candidate_event_outcomes(ser30_b, t_idx=5, sgn=1, r_struct=r_struct, sub_series=None)
        self.assertTrue(sim_c["instant_stop"])
        self.assertFalse(sim_c["hit_3r_before_sl"])

    # ------------------------------------------------------------------
    # UT-8: 8GB M1 memory redline guardrail (< 1.8 GB peak RSS)
    # ------------------------------------------------------------------
    def test_ut08_memory_guard_under_1800mb(self) -> None:
        pool = scan_domestic_index_history(
            ARCHIVE_ROOT, symbols=("SHFE.rb", "DCE.m"), timeframes=("120m",), history_end_date="2024-12-31"
        )
        self.assertGreater(pool.n, 100)
        del pool
        gc.collect()
        peak_mb = _peak_rss_mb()
        self.assertLess(peak_mb, 1800.0, f"Peak RSS {peak_mb:.1f} MB exceeded 1800 MB guardrail!")

    # ------------------------------------------------------------------
    # UT-9: Dual-source shadow adapter anti-win-bias & zero-label lock
    # ------------------------------------------------------------------
    def test_ut09_dual_source_shadow_adapter_bias_and_zero_label(self) -> None:
        b30, _, _ = _make_synthetic_multitf(n_30m=420, seed=909, start_ts=1700000000)
        # Shift timestamps so last 60 bars cross into 2025/2026
        o_ts = DESIGN_2025_START_TS - 360 * 1800 + np.arange(420, dtype=np.int64) * 1800
        c_ts = o_ts + 1800
        cache = SeriesFeatureCache.from_arrays(
            open_ts=o_ts, close_ts=c_ts, open_p=b30[2], high_p=b30[3], low_p=b30[4], close_p=b30[5],
            symbol="SHFE.rb", timeframe="30m", tick=1.0,
        )
        override = {("SHFE.rb", "30m"): cache}
        resolver = MarketSeriesResolver()

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Mixed wins + losses (including pre-2025 and post-2024 rows)
            f_mixed = Path(tmp) / "mixed.jsonl"
            rows_mixed = []
            for idx, r_mult, out_lbl in [
                (300, 2.5, "win"),
                (315, -1.0, "loss"),
                (330, 1.8, "win"),
                (345, -1.0, "loss"),
                (380, 3.0, "win"),   # post-2024
                (395, -1.0, "loss"), # post-2024
            ]:
                rows_mixed.append(
                    {
                        "signal_id": f"sig_{idx}",
                        "strategy_tag": "shadow_demo",
                        "symbol": "SHFE.rb",
                        "tf": "30m",
                        "direction": "long",
                        "bar_open_ts": int(o_ts[idx]),
                        "pnl": r_mult * 1000.0,
                        "r_multiple": r_mult,
                        "outcome": out_lbl,
                        "exit_time": int(c_ts[idx]) + 3600,
                        "exit_price": float(b30[5][idx]) + 50.0,
                    }
                )
            f_mixed.write_text("\n".join(json.dumps(r) for r in rows_mixed), encoding="utf-8")
            rep_m = load_shadow_signals(f_mixed, resolver=resolver, series_override=override)
            self.assertEqual(len(rep_m.records), 6)
            self.assertFalse(rep_m.stats["biased_subset_warning"])
            self.assertEqual(rep_m.stats["pre_2025_count"], 4)
            self.assertEqual(rep_m.stats["post_2024_count"], 2)
            for rec in rep_m.records:
                self.assertEqual(rec.source_type, "shadow_signal")
                self.assertFalse(rec.biased_subset_warning)
                for bad in FORBIDDEN_OUTCOME_FIELDS:
                    self.assertFalse(hasattr(rec, bad), f"AtlasRecord leaked forbidden attribute {bad}!")

            # Verify >= 2025 shadow timestamps cannot enter historical scaler
            post_ts = np.array([r.t_star_close for r in rep_m.records if r.is_post_2024], dtype=np.int64)
            post_X = np.vstack([r.features_18 for r in rep_m.records if r.is_post_2024])
            with self.assertRaises(LeakageGuardError):
                fit_historical_scaler(post_X, post_ts)

            # 2. Win-only subset MUST trigger biased_subset_warning = True
            f_win = Path(tmp) / "win_only.jsonl"
            rows_win = [
                {
                    "signal_id": f"win_{k}",
                    "strategy_tag": "biased_strat",
                    "symbol": "SHFE.rb",
                    "tf": "30m",
                    "direction": "long",
                    "bar_open_ts": int(o_ts[300 + k * 5]),
                    "pnl": 500.0,
                    "r_multiple": 2.0,
                    "outcome": "win",
                }
                for k in range(10)
            ]
            f_win.write_text("\n".join(json.dumps(r) for r in rows_win), encoding="utf-8")
            rep_w = load_shadow_signals(f_win, resolver=resolver, series_override=override)
            self.assertEqual(len(rep_w.records), 10)
            self.assertTrue(rep_w.stats["biased_subset_warning"])
            self.assertTrue(all(r.biased_subset_warning for r in rep_w.records))

    # ------------------------------------------------------------------
    # UT-10: Domestic real contract dual-track locks (D-75, C-01, C-05, Winsorized_95%)
    # ------------------------------------------------------------------
    def test_ut10_real_contract_dual_track_locks(self) -> None:
        # (a) D-75 real contract 5m sub-bar lock == 0 on real archive SHFE.rb 120m
        pool_real = scan_domestic_real_contract_history(
            ARCHIVE_ROOT, symbols=("SHFE.rb",), timeframes=("120m",), history_end_date="2024-12-31"
        )
        self.assertGreater(pool_real.n, 100)
        self.assertEqual(int(pool_real.audit_counts["subbar_incomplete_count"]), 0)
        self.assertEqual(int(np.sum(pool_real.subbar_incomplete)), 0)

        # Also verify D-75 flags corrupted 5m sub-series (missing bars inside simultaneous touch bar)
        n_bars = 20
        t0 = 1700000000
        open_30 = t0 + np.arange(n_bars, dtype=np.int64) * 1800
        close_30 = open_30 + 1800
        o30 = np.full(n_bars, 1000.0)
        h30 = np.full(n_bars, 1002.0)
        l30 = np.full(n_bars, 998.0)
        c30 = np.full(n_bars, 1000.0)
        h30[6] = 1035.0
        l30[6] = 985.0
        ser30 = _make_synthetic_ohlcv_series((open_30, close_30, o30, h30, l30, c30), tick=1.0)
        # Drop 4 out of 6 5m sub-bars inside bar 6 so integrity check fails
        o5_all = t0 + np.arange(n_bars * 6, dtype=np.int64) * 300
        keep = np.ones(n_bars * 6, dtype=bool)
        keep[37:41] = False
        o5_bad = o5_all[keep]
        c5_bad = o5_bad + 300
        m5 = len(o5_bad)
        ser5_bad = _make_synthetic_ohlcv_series(
            (o5_bad, c5_bad, np.full(m5, 1000.0), np.full(m5, 1002.0), np.full(m5, 998.0), np.full(m5, 1000.0)),
            timeframe="5m", tf_seconds=300, tick=1.0,
        )
        sim_bad = simulate_candidate_event_outcomes(ser30, t_idx=5, sgn=1, r_struct=10.0, sub_series=ser5_bad)
        self.assertTrue(sim_bad["subbar_incomplete"], "D-75 failed to detect incomplete 5m sub-bar slice!")
        self.assertTrue(sim_bad["instant_stop"])

        # (b) C-01 cross-rollover causal non-overlap (SHFE.rb2405 vs SHFE.rb2410 -> same underlying SHFE.rb)
        t_entry = np.array([1700000000, 1700003600, 1700020000], dtype=np.int64)
        t_exit = np.array([1700010000, 1700015000, 1700030000], dtype=np.int64)
        pool_c01 = _make_dummy_pool(
            n=3,
            symbols=["SHFE.rb2405", "SHFE.rb2410"],
            contracts=["SHFE.rb2405", "SHFE.rb2410"],
            sym_idx=np.array([0, 1, 1], dtype=np.int16),
            contract_idx=np.array([0, 1, 1], dtype=np.int32),
            entry_ts=t_entry,
            fixed2r_exit_ts=t_exit,
            trail3p_exit_ts=t_exit,
        )
        mask_c01, st_c01 = apply_causal_non_overlap_mask(pool_c01, arm="fixed_2r")
        self.assertEqual(st_c01["same_symbol_open_violations"], 0)
        self.assertEqual(st_c01["n_overlap_blocked"], 1)
        self.assertEqual(mask_c01.tolist(), [True, False, True])

        # (c) C-05 next_open one-word limit-lock rejection
        b30, _, _ = _make_synthetic_multitf(n_30m=400, seed=1010)
        lld = np.ones(len(b30[0]), dtype=np.int8)  # every bar limit-up locked (+1)
        ser_lk = _make_synthetic_ohlcv_series(b30, limit_lock_dir=lld, tick=1.0)
        builder = _EventPoolBuilder("test_c05")
        _scan_single_series_into_builder(
            builder, ser_lk, contract_label="SHFE.rb2405", cutoff_close_ts=int(b30[1][-1]) + 1
        )
        p_lk = builder.build()
        long_mask = p_lk.sgn == 1
        if bool(np.any(long_mask)):
            self.assertTrue(bool(np.all(p_lk.blocked_limit_lock[long_mask])), "C-05 failed to flag limit-up long!")
            _, st_lk = apply_causal_non_overlap_mask(p_lk, arm="fixed_2r")
            self.assertGreater(st_lk["n_limit_blocked"], 0)

        # (d) Exact 2R fixed vs 3p wide-trail Winsorized_95% comparison
        f2_1t = np.array([2.0] * 10 + [-1.0] * 10, dtype=np.float32)
        f2_2t = f2_1t - 0.1
        # Wide trail has 1 huge +5.5R fat-tail winner, but rest slightly weaker so winsorized_95 differs
        t3_1t = np.array([5.5] + [1.2] * 9 + [-1.0] * 10, dtype=np.float32)
        t3_2t = t3_1t - 0.1
        pool_w = _make_dummy_pool(
            n=20,
            fixed2r_net_1t=f2_1t,
            fixed2r_net_2t=f2_2t,
            trail3p_net_1t=t3_1t,
            trail3p_net_2t=t3_2t,
        )
        all_m = np.ones(20, dtype=bool)
        summary = _summarize_pool_slice(pool_w, all_m, all_m, all_m)
        exp_f2_w95 = round(float(compute_winsorized_top_pct_net_r(f2_1t, top_pct=0.05, cap_r=1.90)), 2)
        exp_t3_w95 = round(float(compute_winsorized_top_pct_net_r(t3_1t, top_pct=0.05, cap_r=1.90)), 2)
        self.assertAlmostEqual(summary["fixed_2r"]["winsorized_95_net_1t_r"], exp_f2_w95, places=2)
        self.assertAlmostEqual(summary["wide_trail_3p"]["winsorized_95_net_1t_r"], exp_t3_w95, places=2)
        self.assertNotAlmostEqual(summary["fixed_2r"]["winsorized_95_net_1t_r"], summary["wide_trail_3p"]["winsorized_95_net_1t_r"], places=2)

    # ------------------------------------------------------------------
    # UT-11: Cross-TF strict closed-bar causality (no unclosed upper-TF bar peek)
    # ------------------------------------------------------------------
    def test_ut11_cross_tf_strict_closed_bar_causality(self) -> None:
        # Base start at 2023-01-01 01:30 UTC so 120m bars are [07:30..09:30], [09:30..11:30], etc.
        t_start = int(dt.datetime(2023, 1, 1, 1, 30, 0, tzinfo=dt.timezone.utc).timestamp())
        b30, b120, b5 = _make_synthetic_multitf(n_30m=720, seed=1111, start_ts=t_start)

        # Pick t_star such that t_star % 4 == 0:
        # e.g. 30m bar [09:30..10:00] sits in FIRST quarter of unclosed 120m bar [09:30..11:30]!
        t_star = 560  # 560 % 4 == 0
        u_idx_unclosed = t_star // 4
        # Sanity check geometry: upper bar open == 30m open, upper bar close > 30m close
        self.assertEqual(int(b120[0][u_idx_unclosed]), int(b30[0][t_star]))
        self.assertGreater(int(b120[1][u_idx_unclosed]), int(b30[1][t_star]))
        self.assertLessEqual(int(b120[1][u_idx_unclosed - 1]), int(b30[1][t_star]))

        c30, c120, c5 = _make_caches(b30, b120, b5)
        _, p4_a, fl_a = compute_wide_and_probes_22d(
            c30, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120, sub_cache=c5
        )
        self.assertTrue(fl_a["upper_tf_available"] and fl_a["sub_tf_available"])

        # Inject violent spike into the UNCLOSED 120m bar [09:30..11:30] (and all later 120m bars)
        # AND into all 5m sub-bars closing AFTER 10:00 (inside 10:00..11:30 and beyond)
        b120_m = [arr.copy() for arr in b120]
        b120_m[2][u_idx_unclosed:] *= 5.0
        b120_m[3][u_idx_unclosed:] *= 6.0
        b120_m[4][u_idx_unclosed:] *= 0.2
        b120_m[5][u_idx_unclosed:] *= 5.5

        cut_close = int(b30[1][t_star])
        b5_m = [arr.copy() for arr in b5]
        fut5 = b5_m[1] > cut_close
        b5_m[2][fut5] *= 5.0
        b5_m[3][fut5] *= 6.0
        b5_m[4][fut5] *= 0.2
        b5_m[5][fut5] *= 5.5

        _, c120_m, c5_m = _make_caches(b30, tuple(b120_m), tuple(b5_m))
        _, p4_b, _ = compute_wide_and_probes_22d(
            c30, t_star, sgn=1, fms=(10, 20, 35), upper_cache=c120_m, sub_cache=c5_m
        )

        # P2 (idx 1), P3 (idx 2), P4 (idx 3) MUST be 0.0 change!
        self.assertEqual(float(abs(p4_a[1] - p4_b[1])), 0.0, f"P2 leaked unclosed upper-TF bar! {p4_a[1]} vs {p4_b[1]}")
        self.assertEqual(float(abs(p4_a[2] - p4_b[2])), 0.0, f"P3 leaked future 5m sub-bar! {p4_a[2]} vs {p4_b[2]}")
        self.assertEqual(float(abs(p4_a[3] - p4_b[3])), 0.0, f"P4 leaked unclosed upper/sub bar! {p4_a[3]} vs {p4_b[3]}")

    # ------------------------------------------------------------------
    # UT-12: Few-shot recall, residual tear referee & 3-gate formula admission
    # ------------------------------------------------------------------
    def test_ut12_few_shot_recall_tear_referee_and_3gate_admission(self) -> None:
        rng = np.random.default_rng(1212)
        n_dom, n_mt4 = 240, 160

        # Part A: Torn neighbor ball where 18D is pure noise (AUC ~ 0.50),
        # while hidden variable P3 cleanly splits +4R Runners vs -1R Instant Stops on BOTH markets!
        X_dom = rng.normal(0.0, 1.0, size=(n_dom, N_FEATURES_18))
        X_mt4 = rng.normal(0.0, 1.0, size=(n_mt4, N_FEATURES_18))
        y_dom = np.array([1] * (n_dom // 2) + [0] * (n_dom - n_dom // 2), dtype=int)
        rng.shuffle(y_dom)
        y_mt4 = np.array([1] * (n_mt4 // 2) + [0] * (n_mt4 - n_mt4 // 2), dtype=int)
        rng.shuffle(y_mt4)

        p3_dom = np.where(y_dom == 1, 2.2, -2.2) + rng.normal(0.0, 0.5, size=n_dom)
        p3_mt4 = np.where(y_mt4 == 1, 2.0, -2.0) + rng.normal(0.0, 0.5, size=n_mt4)
        ts_dom = 1609459200 + np.arange(n_dom, dtype=np.int64) * 86400 * 3
        ts_mt4 = 1609459200 + np.arange(n_mt4, dtype=np.int64) * 86400 * 4

        scaler = fit_historical_scaler(X_dom, ts_dom)
        Z_dom = scaler.transform(X_dom)
        model = fit_unsupervised_atlas(Z_dom[:80], scaler, k_candidates=(4,), n_bootstrap=5)

        # Verify few-shot recall works for a single seed point
        p4_dom = rng.normal(size=(n_dom, N_PROBES_4)).astype(np.float32)
        p4_dom[:, 2] = p3_dom.astype(np.float32)
        dom_pool = _make_dummy_pool(
            n=n_dom,
            close_ts=ts_dom,
            features_18=X_dom,
            probes_4=p4_dom,
            hit_3r_before_sl=(y_dom == 1),
            instant_stop=(y_dom == 0),
            fixed2r_net_2t=np.where(y_dom == 1, 2.0, -1.0),
        )
        recall = recall_historical_twins(Z_dom[0], model, dom_pool, k_nn=80, top_examples=20, seed_label="seed_1")
        self.assertEqual(recall["domestic_twins_summary"]["n_twins"], 80)
        self.assertEqual(len(recall["top20_historical_twins"]), 20)

        # Verify residual tear referee triggers BLIND_SPOT_DETECTED_PROBE_CROSS_TF
        tear = evaluate_neighbor_residual_tear(
            Z_dom,
            hit_3r=(y_dom == 1),
            instant_stop=(y_dom == 0),
            close_ts=ts_dom,
            group_label="synthetic_torn_ball",
        )
        self.assertEqual(tear["verdict"], "BLIND_SPOT_DETECTED_PROBE_CROSS_TF", f"Tear failed to trigger: {tear}")
        self.assertGreaterEqual(tear["tear_index"], 0.44)
        self.assertLess(tear["local_18d_oof_auc"], 0.56)
        self.assertGreater(len(tear["same_neighbor_opposite_fate_pairs"]), 0)

        # Verify 3-gate admission PASSES P3 (ADMIT_TO_V61)
        f1_p3 = verify_builtin_probe_f1_invariance(2)
        self.assertTrue(f1_p3["pass"])
        adm_p3 = evaluate_formula_3gate_admission(
            formula_name="P3_sub_tf_micro_alignment",
            cn_name="下级小周期微结构反转",
            dom_X18=X_dom,
            dom_f_new=p3_dom,
            dom_valid_mask=np.ones(n_dom, dtype=bool),
            dom_hit_3r=(y_dom == 1),
            dom_instant_stop=(y_dom == 0),
            dom_net_2t_r=np.where(y_dom == 1, 2.5, -1.1),
            dom_close_ts=ts_dom,
            mt4_f_new=p3_mt4,
            mt4_valid_mask=np.ones(n_mt4, dtype=bool),
            mt4_hit_3r=(y_mt4 == 1),
            mt4_instant_stop=(y_mt4 == 0),
            mt4_net_2t_r=np.where(y_mt4 == 1, 2.2, -1.1),
            mt4_close_ts=ts_mt4,
            f1_audit=f1_p3,
        )
        self.assertTrue(adm_p3["gate_f1"]["pass"])
        self.assertTrue(adm_p3["gate_f2"]["pass"])
        self.assertTrue(adm_p3["gate_f3"]["pass"])
        self.assertEqual(adm_p3["decision"], "ADMIT_TO_V61")

        # Part B: Redundant pseudo-formula `2.0 * X18[:, 2] + tiny_noise` MUST be blocked by Gate F2 (|rho| >= 0.70)
        f_redundant = 2.0 * X_dom[:, 2] + rng.normal(0.0, 0.02, size=n_dom)
        adm_dup = evaluate_formula_3gate_admission(
            formula_name="pseudo_redundant_dim3",
            cn_name="冗余伪新公式",
            dom_X18=X_dom,
            dom_f_new=f_redundant,
            dom_valid_mask=np.ones(n_dom, dtype=bool),
            dom_hit_3r=(y_dom == 1),
            dom_instant_stop=(y_dom == 0),
            dom_net_2t_r=np.where(y_dom == 1, 2.5, -1.1),
            dom_close_ts=ts_dom,
            f1_audit=f1_p3,
        )
        self.assertFalse(adm_dup["gate_f2"]["pass"], f"Gate F2 failed to block redundant formula! {adm_dup['gate_f2']}")
        self.assertGreaterEqual(adm_dup["gate_f2"]["max_abs_spearman"], 0.70)
        self.assertEqual(adm_dup["decision"], "REJECT")

    # ------------------------------------------------------------------
    # UT-13: Native MA gear router & incubator nested sanitizer (`v6.0.3` Fix #1)
    # ------------------------------------------------------------------
    def test_ut13_native_ma_gear_router_and_incubator_sanitizer(self) -> None:
        self.assertEqual(infer_native_strategy_fms({}, "ZC510_All_NonCR_Wait3R")[0], (5, 10, 20))
        self.assertEqual(infer_native_strategy_fms({"gear": 1}, "P-G120")[0], (5, 10, 20))
        self.assertEqual(infer_native_strategy_fms({"gear": 2}, "P-G120")[0], (10, 20, 35))
        self.assertEqual(infer_native_strategy_fms({"gear": 3}, "P-G120")[0], (20, 35, 50))
        self.assertEqual(infer_native_strategy_fms({"branch": "F_SB1(20/35)"}, "F-SB1_StepBE")[0], (20, 35, 50))
        self.assertEqual(infer_native_strategy_fms({"note": "HighWR_ROUTED [ICR](5-10)"}, "cand_highwr_routed_v2")[0], (5, 10, 20))
        self.assertEqual(infer_native_strategy_fms({}, "cand_orbit2035_lead_reentry_x0_60m_1d")[0], (20, 35, 50))

        b10, _, _ = _make_synthetic_multitf(n_30m=360, seed=1313, start_ts=1700000000)
        cache = SeriesFeatureCache.from_arrays(
            open_ts=b10[0], close_ts=b10[1], open_p=b10[2], high_p=b10[3], low_p=b10[4], close_p=b10[5],
            symbol="SHFE.ni", timeframe="10m", tick=10.0,
        )
        override = {("SHFE.ni", "10m"): cache}
        resolver = MarketSeriesResolver()

        with tempfile.TemporaryDirectory() as tmp:
            inc_dir = Path(tmp) / "incubator"
            inc_dir.mkdir()
            # 1. Aggregate index file MUST be skipped
            (inc_dir / "signals_index.json").write_text(
                json.dumps({"strategy_id": None, "signals": [{"id": "dup", "symbol": "SHFE.ni", "micro_tf": "10m", "direction": 1, "signal_time": int(b10[0][300]), "signal_kind": "entry"}]}),
                encoding="utf-8",
            )
            # 2. Exit alert probe MUST be skipped
            (inc_dir / "exit_parabolic_danger_k_v1.json").write_text(
                json.dumps({"strategy_id": "exit_parabolic_danger_k_v1", "signals": [{"id": "ex1", "symbol": "SHFE.ni", "micro_tf": "10m", "direction": 1, "signal_time": int(b10[0][300]), "signal_kind": "exit_alert"}]}),
                encoding="utf-8",
            )
            # 3. Retired spoon MUST be skipped
            (inc_dir / "cand_ma_spoon_v1_1.json").write_text(
                json.dumps({"strategy_id": "cand_ma_spoon_v1_1", "signals": [{"id": "sp1", "symbol": "SHFE.ni", "micro_tf": "10m", "direction": 1, "signal_time": int(b10[0][300]), "signal_kind": "entry"}]}),
                encoding="utf-8",
            )
            # 4. Active entry incubator track with nested `result` & outcome `model` dict
            (inc_dir / "cand_highwr_routed_v2_x0_3m_1d.json").write_text(
                json.dumps(
                    {
                        "strategy_id": "cand_highwr_routed_v2_x0_3m_1d",
                        "signals": [
                            {
                                "id": "inc_1",
                                "symbol": "SHFE.ni",
                                "micro_tf": "10m",
                                "direction": 1,
                                "signal_time": int(b10[0][300]),
                                "signal_kind": "entry",
                                "note": "HighWR_ROUTED [ICR](5-10)",
                                "result": {"status": "closed", "R": 2.4, "net_2t_r": 2.15, "exit_time": int(b10[1][305])},
                                "model": {"status": "closed", "R": 2.4, "net_2t_r": 2.15, "exit_price": 4000.0},
                            },
                            {
                                "id": "inc_2",
                                "symbol": "SHFE.ni",
                                "micro_tf": "10m",
                                "direction": -1,
                                "signal_time": int(b10[0][320]),
                                "signal_kind": "entry",
                                "note": "HighWR_ROUTED [EVO3](20-35)",
                                "result": {"status": "closed", "R": -1.0, "net_2t_r": -1.08, "exit_time": int(b10[1][322])},
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rep = load_shadow_signals(inc_dir, resolver=resolver, series_override=override)
            self.assertEqual(len(rep.records), 2)
            self.assertEqual(rep.stats["non_entry_probe_skipped"], 1)
            self.assertGreaterEqual(rep.stats["retired_incubator_skipped"], 1)
            self.assertEqual(rep.stats["native_fms_alignment_rate"], 1.0)
            by_id = {r.sample_id: r for r in rep.records}
            self.assertEqual(by_id["inc_1"].fms, (5, 10, 20))
            self.assertEqual(by_id["inc_2"].fms, (20, 35, 50))
            self.assertAlmostEqual(rep.outcome_side_table[by_id["inc_1"].record_id]["net_2t_r"], 2.15, places=3)
            # Verify nested result & outcome model dict are completely stripped
            stripped = strip_forbidden_outcome_fields(
                {"note": "ok", "result": {"R": 2.0, "net_2t_r": 1.8}, "model": {"R": 2.0, "exit_price": 100.0}}
            )
            self.assertNotIn("result", stripped)
            self.assertNotIn("model", stripped)

    # ------------------------------------------------------------------
    # UT-14: Next-open fill, C-05 limit-lock deferral & close-clamped trailing stop (`v6.0.3` Fix #3)
    # ------------------------------------------------------------------
    def test_ut14_next_open_fill_limit_deferral_and_close_clamped_trail(self) -> None:
        n_bars = 30
        t0 = 1700000000
        o_ts = t0 + np.arange(n_bars, dtype=np.int64) * 1800
        c_ts = o_ts + 1800
        o = np.full(n_bars, 1000.0)
        h = np.full(n_bars, 1001.0)
        l = np.full(n_bars, 999.0)
        c = np.full(n_bars, 1000.0)
        # At bar 6 (next_open after t_idx=5), price gaps UP to 1015.0 (+1.5R above close[5]=1000), then stays flat at 1015
        o[6:] = 1015.0
        h[6:] = 1016.0
        l[6:] = 1014.0
        c[6:] = 1015.0
        ser_gap = _make_synthetic_ohlcv_series((o_ts, c_ts, o, h, l, c), tick=0.5)
        sim_no = simulate_candidate_event_outcomes(ser_gap, t_idx=5, sgn=1, r_struct=10.0, fill_mode="next_open")
        sim_sc = simulate_candidate_event_outcomes(ser_gap, t_idx=5, sgn=1, r_struct=10.0, fill_mode="signal_close")
        # next_open enters at 1015 and exits at 1015 -> ~0 gross R; signal_close falsely captures +1.5R phantom gap!
        self.assertLess(abs(sim_no["fixed2r_net_1t"]), 0.30)
        self.assertGreater(sim_sc["fixed2r_net_1t"], 1.20)
        self.assertAlmostEqual(sim_no["gap_open_r"], 1.5, places=4)

        # Close-side trailing stop clamp test: bar 6 spikes to +4.2R (1042) then crashes to close at +0.5R (1005);
        # bar 7 opens at 1005 and rallies cleanly to +5.6R (1056)!
        # Without close-side clamping, active_sl at end of bar 6 would be 4.2 - 1.8 = +2.4R (1024 > 1005!), falsely stopping out at bar 7 open (1005)!
        o2, h2, l2, c2 = np.full(n_bars, 1000.0), np.full(n_bars, 1001.0), np.full(n_bars, 999.0), np.full(n_bars, 1000.0)
        h2[6] = 1042.0
        l2[6] = 1000.0
        c2[6] = 1005.0
        o2[7] = 1005.0
        l2[7] = 1004.8
        h2[7] = 1058.0
        c2[7] = 1056.0
        ser_wick = _make_synthetic_ohlcv_series((o_ts, c_ts, o2, h2, l2, c2), tick=0.5)
        sim_wick = simulate_candidate_event_outcomes(ser_wick, t_idx=5, sgn=1, r_struct=10.0)
        self.assertGreater(sim_wick["trail3p_net_1t"], 5.0, f"Unclamped hanging stop prematurely killed bar 7 rally! {sim_wick}")

        # Adverse limit-down deferral on stop gap: bar 7 opens limit-down locked (-1) at 980 (-2.0R), unlocks on bar 8 at 960 (-4.0R)
        o3, h3, l3, c3 = np.full(n_bars, 1000.0), np.full(n_bars, 1001.0), np.full(n_bars, 999.0), np.full(n_bars, 1000.0)
        lld = np.zeros(n_bars, dtype=np.int8)
        o3[7] = h3[7] = l3[7] = c3[7] = 980.0
        lld[7] = -1  # limit-down locked! Cannot sell at 980!
        o3[8:] = h3[8:] = l3[8:] = c3[8:] = 960.0
        ser_lim = _make_synthetic_ohlcv_series((o_ts, c_ts, o3, h3, l3, c3), tick=0.5, limit_lock_dir=lld)
        sim_lim = simulate_candidate_event_outcomes(ser_lim, t_idx=5, sgn=1, r_struct=10.0)
        self.assertLess(sim_lim["fixed2r_net_1t"], -3.9, f"Failed to defer limit-down stop exit to bar 8 unlock! {sim_lim}")

    # ------------------------------------------------------------------
    # UT-15: Pre2025PurePrototypeBank 0-bit post-2024 independence (`v6.0.3` Fix #2)
    # ------------------------------------------------------------------
    def test_ut15_pre2025_pure_prototype_bank_zero_post2024_bits(self) -> None:
        rng = np.random.default_rng(1515)
        X_pre = rng.normal(0.0, 1.2, size=(180, N_FEATURES_18))
        ts_pre = (DESIGN_2025_START_TS - 200 * 86400) + np.arange(180, dtype=np.int64) * 86400
        scaler = fit_historical_scaler(X_pre, ts_pre)
        bank_a = fit_pre2025_pure_prototype_bank(scaler, X_pre, ts_pre, k_prototypes=5)
        bank_b = fit_pre2025_pure_prototype_bank(scaler, X_pre.copy(), ts_pre.copy(), k_prototypes=5)
        self.assertEqual(bank_a.sha256(), bank_b.sha256())

        # Any >= 2025 timestamp MUST raise LeakageGuardError
        ts_contaminated = ts_pre.copy()
        ts_contaminated[-1] = DESIGN_2025_START_TS
        with self.assertRaises(LeakageGuardError):
            fit_pre2025_pure_prototype_bank(scaler, X_pre, ts_contaminated, k_prototypes=5)

    # ------------------------------------------------------------------
    # UT-16: All_15 stratification, ex-Top-2 symbols & strict Q1 gate (`v6.0.3` Fix #4)
    # ------------------------------------------------------------------
    def test_ut16_all15_ex_top2_and_strict_q1_false_goldmine_rejection(self) -> None:
        rng = np.random.default_rng(1616)
        n = 120
        X = np.vstack([rng.normal(-2.0, 0.2, size=(60, 18)), rng.normal(2.0, 0.2, size=(60, 18))]).astype(np.float32)
        ts = 1650000000 + np.arange(n, dtype=np.int64) * 86400
        scaler = fit_historical_scaler(X, ts)
        atlas = fit_unsupervised_atlas(scaler.transform(X), scaler, k_candidates=(2,), n_bootstrap=3)

        # Cluster A (first 60): true goldmine on All_15 (+0.40R index, +0.38R contract -> 95% retention, +0.30R MT4)
        # Cluster B (second 60): false Q1 like C3 (+0.40R index, +0.04R contract -> 10% retention < 70%, -0.015R MT4)
        lbls, _, _, _ = atlas.predict_with_mahalanobis(scaler.transform(X))
        k_true = int(lbls[0])
        k_false = int(lbls[60])
        self.assertNotEqual(k_true, k_false)

        syms = list(CONSTITUTIONAL_ALL_15[:5])
        s_idx = np.array([i % 5 for i in range(n)], dtype=np.int32)
        idx_pool = _make_dummy_pool(
            n=n, track_name="domestic_index", close_ts=ts, features_18=X, symbols=syms, sym_idx=s_idx,
            fixed2r_net_1t=np.full(n, 0.40, dtype=np.float32), fixed2r_net_2t=np.full(n, 0.35, dtype=np.float32),
            trail3p_net_1t=np.full(n, 0.40, dtype=np.float32), trail3p_net_2t=np.full(n, 0.35, dtype=np.float32),
        )
        con_r1 = np.where(np.arange(n) < 60, 0.38, 0.04).astype(np.float32)
        con_r2 = np.where(np.arange(n) < 60, 0.34, 0.02).astype(np.float32)
        con_pool = _make_dummy_pool(
            n=n, track_name="domestic_contract", close_ts=ts, features_18=X, symbols=syms, sym_idx=s_idx,
            fixed2r_net_1t=con_r1, fixed2r_net_2t=con_r2, trail3p_net_1t=con_r1, trail3p_net_2t=con_r2,
        )
        mt4_r2 = np.where(np.arange(n) < 60, 0.30, -0.015).astype(np.float32)
        mt4_pool = _make_dummy_pool(
            n=n, track_name="mt4", close_ts=ts, features_18=X, symbols=["XAUUSD"], sym_idx=np.zeros(n, dtype=np.int32),
            fixed2r_net_1t=mt4_r2 + 0.02, fixed2r_net_2t=mt4_r2, trail3p_net_1t=mt4_r2 + 0.02, trail3p_net_2t=mt4_r2,
        )
        t1_stub = {"clusters": [{"cluster_id": 0, "n_manual": 30, "manual_share": 0.5, "n_shadow": 30, "shadow_share": 0.5, "portrait_cn": "A"}, {"cluster_id": 1, "n_manual": 30, "manual_share": 0.5, "n_shadow": 30, "shadow_share": 0.5, "portrait_cn": "B"}]}
        t2, _ = build_track2_truth_audit(atlas, t1_stub, dom_index_pool=idx_pool, dom_contract_pool=con_pool, mt4_pool=mt4_pool)
        by_cid = {r["cluster_id"]: r for r in t2["clusters_dual_track"]}
        self.assertEqual(by_cid[k_true]["quadrant"], "Q1_CORE_GOLDMINE")
        self.assertEqual(by_cid[k_false]["quadrant"], "Q2_ILLUSION_OR_NOISE_BAN", "False-Q1 low-retention/neg-MT4 cluster was not rejected!")
        self.assertGreater(by_cid[k_true]["domestic_contract_all15"]["wide_trail_3p"]["ex_top2_symbols_net_2t_r"], 0.0)

    # ------------------------------------------------------------------
    # UT-17: Short-TF 5m/10m LowCost6 anatomy & post-2024 lock
    # ------------------------------------------------------------------
    def test_ut17_short_tf_5m10m_lowcost6_anatomy(self) -> None:
        rng = np.random.default_rng(1717)
        n = 80
        X = rng.normal(0.0, 1.0, size=(n, 18)).astype(np.float32)
        ts = 1680000000 + np.arange(n, dtype=np.int64) * 3600
        scaler = fit_historical_scaler(X, ts)
        atlas = fit_unsupervised_atlas(scaler.transform(X[:40]), scaler, k_candidates=(2,), n_bootstrap=3)
        syms = [LOWCOST6_SYMBOLS[0], "DCE.p"]
        s_idx = np.array([0 if i < 40 else 1 for i in range(n)], dtype=np.int32)
        pool = _make_dummy_pool(
            n=n, close_ts=ts, features_18=X, symbols=syms, sym_idx=s_idx,
            fixed2r_net_2t=np.where(s_idx == 0, 0.25, -0.15).astype(np.float32),
        )
        pool.steplock_net_1t = np.where(s_idx == 0, 0.35, -0.10).astype(np.float32)
        pool.steplock_net_2t = np.where(s_idx == 0, 0.28, -0.15).astype(np.float32)
        pool.steplock_exit_ts = pool.fixed2r_exit_ts.copy()
        pool.cost_1t_r_arr = np.full(n, 0.10, dtype=np.float32)
        res = audit_short_tf_5m10m_and_shadow_wins(atlas, short_tf_contract_pool=pool)
        hv = res["historical_2021_2024_5m10m_real_contract_audit"]
        self.assertTrue(hv["enabled"])
        self.assertGreater(hv["lowcost6_stop_ge14t_low_cr18"]["step_lock_short"]["mean_2t_r"], 0.20)
        self.assertLess(hv["other9_stop_ge14t_low_cr18"]["step_lock_short"]["mean_2t_r"], 0.0)

    # ------------------------------------------------------------------
    # UT-18: 11-Canonical-FSM future-spike causality & pure-text max_depth<=3 distiller (`v6.0.3` Fix #5)
    # ------------------------------------------------------------------
    def test_ut18_canonical_11_fsm_causality_and_pure_text_whitebox_distiller(self) -> None:
        b30, _, _ = _make_synthetic_multitf(n_30m=460, seed=1818, start_ts=1680000000)
        _, _, o, h, l, c = b30
        q = [("rec_long", 380, 1, (10, 20, 35)), ("rec_short", 380, -1, (5, 10, 20))]
        res_base = evaluate_11_fsms_on_window(o, h, l, c, q)
        self.assertEqual(len(res_base), 2)

        # Violent 9x future spike strictly after bar 380 MUST produce 0 difference across all 11 FSMs
        o_f, h_f, l_f, c_f = o.copy(), h.copy(), l.copy(), c.copy()
        o_f[381:] *= 9.0
        h_f[381:] *= 9.5
        l_f[381:] *= 0.2
        c_f[381:] *= 9.0
        res_fut = evaluate_11_fsms_on_window(o_f, h_f, l_f, c_f, q)
        self.assertEqual(res_base, res_fut, "11-Canonical-FSM evaluator leaked future bars > t_star!")

        # Pure-text white-box distiller: strict pre-2025 lock & zero raw code operators (`&` / `|`)
        rng = np.random.default_rng(1819)
        n = 240
        X = rng.normal(0.0, 1.0, size=(n, 18)).astype(np.float32)
        # Inject clean white-box pattern: low vol regime (dim 17 <= 0.4) & high pre-break compression (dim 9 > 0.3) => +2.0R
        good = (X[:, 17] <= 0.4) & (X[:, 9] > 0.3)
        r2t = np.where(good, 1.8, -0.6).astype(np.float32)
        ts = 1660000000 + np.arange(n, dtype=np.int64) * 86400
        dom_pool = _make_dummy_pool(
            n=n, close_ts=ts, features_18=X, symbols=list(CONSTITUTIONAL_ALL_15[:3]),
            sym_idx=np.array([i % 3 for i in range(n)], dtype=np.int32),
            trail3p_net_2t=r2t, trail3p_net_1t=r2t + 0.05, instant_stop=~good,
        )
        wb = distill_pure_pre2025_whitebox_rules(primary_dom_pool=dom_pool)
        self.assertTrue(wb["strictly_pre_2025_fitted"])
        rules = wb["swing_60m_120m_goldmine_rules"]
        self.assertGreater(len(rules), 0)
        for rl in rules:
            txt = rl["rule_text_cn"]
            self.assertTrue(txt.startswith("必须同时满足："))
            self.assertNotIn("&", txt)
            self.assertNotIn("|", txt)

        # Post-2024 timestamp MUST raise LeakageGuardError
        bad_ts = ts.copy()
        bad_ts[-1] = DESIGN_2025_START_TS
        bad_pool = _make_dummy_pool(n=n, close_ts=bad_ts, features_18=X)
        with self.assertRaises(LeakageGuardError):
            distill_pure_pre2025_whitebox_rules(primary_dom_pool=bad_pool)


if __name__ == "__main__":
    unittest.main(verbosity=2)
