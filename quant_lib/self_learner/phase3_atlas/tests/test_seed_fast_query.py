"""Adversarial unit tests for `seed_fast_query.py` (`v6.0.3+` Fast Offline Cache & Triage Adapter)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

_REPO_ROOT = str(Path(__file__).resolve().parents[4])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.sample_atlas import (
    FrozenRobustScaler,
    Pre2025PurePrototypeBank,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    CachedPoolView,
    DeprecatedFastCacheError,
    FastSeedSample,
    Pre2025FastCache,
    _evaluate_conditional_ablation,
    _pack_pool_arrays,
    _strip_triage_outcomes,
    append_evolution_ledger,
    build_pre2025_fast_cache,
    load_triage_pool_samples,
    main as sfq_main,
    read_evolution_ledger_stats,
    render_fast_query_report_md,
    run_fast_seed_query,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import CORE_18_FEATURE_NAMES


def _make_synthetic_triage_bars(n: int = 360, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    t0 = 1790000000
    px = 4000.0
    bars = []
    for i in range(n):
        drift = 2.0 if i < 290 else (-1.5 if i < 310 else 3.0)
        o = px
        c = o + drift + float(rng.normal(0.0, 5.0))
        h = max(o, c) + abs(float(rng.normal(0.0, 4.0))) + 1.0
        l = min(o, c) - abs(float(rng.normal(0.0, 4.0))) - 1.0
        bars.append({"time": t0 + i * 900, "open": o, "high": h, "low": l, "close": c, "is_complete": True})
        px = c
    return bars


class TestSeedFastQuery(unittest.TestCase):
    def test_01_triage_adapter_strict_causality_mirror_and_scale(self) -> None:
        """Mutating all bars AFTER `window_end_idx` must yield 0.0 diff; mirror & scale must hold < 1e-10."""
        bars = _make_synthetic_triage_bars(360, seed=11)
        win_start, win_end = 295, 315

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "triage_bars").mkdir()
            bars_path = root / "triage_bars/TRG-0001.json"
            bars_mut_path = root / "triage_bars/TRG-0002.json"
            bars_mir_path = root / "triage_bars/TRG-0003.json"
            bars_scl_path = root / "triage_bars/TRG-0004.json"

            def _write_slice(p: Path, b_list: list[dict]) -> None:
                p.write_text(
                    json.dumps(
                        {
                            "sample_id": p.stem,
                            "window_start_idx": win_start,
                            "window_end_idx": win_end,
                            "ma_periods": [10],
                            "bars": b_list,
                        }
                    ),
                    encoding="utf-8",
                )

            _write_slice(bars_path, bars)

            # Future-mutated bars (every bar > win_end violently corrupted)
            bars_mut = [dict(b) for b in bars]
            for j in range(win_end + 1, len(bars_mut)):
                bars_mut[j]["open"] = 999999.0
                bars_mut[j]["high"] = 1000050.0
                bars_mut[j]["low"] = 999900.0
                bars_mut[j]["close"] = 999950.0
            _write_slice(bars_mut_path, bars_mut)

            # Exact affine reflection P' = K - P (high/low swapped)
            K = 20000.0
            bars_mir = [
                {
                    "time": b["time"],
                    "open": K - b["open"],
                    "high": K - b["low"],
                    "low": K - b["high"],
                    "close": K - b["close"],
                    "is_complete": True,
                }
                for b in bars
            ]
            _write_slice(bars_mir_path, bars_mir)

            # Exact positive scaling P' = 3.7 * P
            alpha = 3.7
            bars_scl = [
                {
                    "time": b["time"],
                    "open": alpha * b["open"],
                    "high": alpha * b["high"],
                    "low": alpha * b["low"],
                    "close": alpha * b["close"],
                    "is_complete": True,
                }
                for b in bars
            ]
            _write_slice(bars_scl_path, bars_scl)

            pool = {
                "items": [
                    {
                        "id": "TRG-0001",
                        "family": "test_fam",
                        "symbol": "SHFE.rb",
                        "timeframe": "15m",
                        "direction": "long",
                        "net_r": 9.99,
                        "outcome": "huge_win",
                        "bars_file": "triage_bars/TRG-0001.json",
                    },
                    {
                        "id": "TRG-0002",
                        "family": "test_fam",
                        "symbol": "SHFE.rb",
                        "timeframe": "15m",
                        "direction": "long",
                        "bars_file": "triage_bars/TRG-0002.json",
                    },
                    {
                        "id": "TRG-0003",
                        "family": "test_fam",
                        "symbol": "SHFE.rb",
                        "timeframe": "15m",
                        "direction": "short",
                        "bars_file": "triage_bars/TRG-0003.json",
                    },
                    {
                        "id": "TRG-0004",
                        "family": "test_fam",
                        "symbol": "SHFE.rb",
                        "timeframe": "15m",
                        "direction": "long",
                        "bars_file": "triage_bars/TRG-0004.json",
                    },
                    {
                        "id": "TRG-0005",
                        "family": "test_fam",
                        "symbol": "SHFE.rb",
                        "timeframe": "15m",
                        "direction": "",
                        "bars_file": "triage_bars/TRG-0001.json",
                    },
                ]
            }
            pool_p = root / "triage_samples_pool.json"
            pool_p.write_text(json.dumps(pool), encoding="utf-8")

            loaded = load_triage_pool_samples(pool_p, repo_root=root, families=["test_fam"])
            self.assertEqual(loaded["n_aligned"], 4)
            self.assertEqual(loaded["n_skipped"], 1)
            self.assertEqual(loaded["skipped"][0]["reason"], "missing_direction")

            by_id = {r.sample_id: r for r in loaded["records"]}
            f_base = by_id["TRG-0001"].features_18
            f_mut = by_id["TRG-0002"].features_18
            f_mir = by_id["TRG-0003"].features_18
            f_scl = by_id["TRG-0004"].features_18

            # Strict causality: zero bit difference
            self.assertEqual(float(np.max(np.abs(f_base - f_mut))), 0.0)
            self.assertEqual(by_id["TRG-0001"].anchor_idx, by_id["TRG-0002"].anchor_idx)
            # Exact mirror & scale invariance < 1e-10
            self.assertLess(float(np.max(np.abs(f_base - f_mir))), 1e-10)
            self.assertLess(float(np.max(np.abs(f_base - f_scl))), 1e-10)

    def test_02_lock_b_outcome_stripping(self) -> None:
        raw = {
            "id": "TRG-0099",
            "net_r": 4.2,
            "outcome": "win",
            "nested": {"pnl": 1000.0, "result": {"R": 3.5}, "keep_me": "ok"},
        }
        cleaned = _strip_triage_outcomes(raw)
        self.assertNotIn("net_r", cleaned)
        self.assertNotIn("outcome", cleaned)
        self.assertNotIn("pnl", cleaned["nested"])
        self.assertNotIn("result", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["keep_me"], "ok")

    def test_03_post_2024_cache_guard_rejects_leakage(self) -> None:
        from quant_lib.self_learner.phase3_atlas.atlas_history_audit import HistoricalEventPool

        scaler = FrozenRobustScaler(
            feature_names=CORE_18_FEATURE_NAMES,
            medians=np.zeros(18),
            iqrs=np.ones(18),
            n_fit_events=100,
            max_fit_close_ts=int(DESIGN_2025_START_TS - 3600),
            history_end_date="2024-12-31",
        )
        leaked_pool = HistoricalEventPool(
            track_name="domestic_contract_all15",
            features_18=np.zeros((2, 18), dtype=np.float32),
            probes_4=np.zeros((2, 4), dtype=np.float32),
            probe_avail=np.zeros((2, 4), dtype=np.uint8),
            open_ts=np.array([DESIGN_2025_START_TS, DESIGN_2025_START_TS + 3600], dtype=np.int64),
            close_ts=np.array([DESIGN_2025_START_TS + 3600, DESIGN_2025_START_TS + 7200], dtype=np.int64),
            entry_ts=np.array([DESIGN_2025_START_TS + 3600, DESIGN_2025_START_TS + 7200], dtype=np.int64),
            sgn=np.array([1, -1], dtype=np.int8),
            stop_ticks=np.array([20.0, 20.0], dtype=np.float32),
            ret_h_1t=np.zeros((2, 5), dtype=np.float32),
            ret_h_2t=np.zeros((2, 5), dtype=np.float32),
            mfe_48h_r=np.zeros(2, dtype=np.float32),
            mae_48h_r=np.zeros(2, dtype=np.float32),
            hit_3r_before_sl=np.zeros(2, dtype=bool),
            fade_1p5r_to_0r=np.zeros(2, dtype=bool),
            instant_stop=np.zeros(2, dtype=bool),
            fixed2r_net_1t=np.zeros(2, dtype=np.float32),
            fixed2r_net_2t=np.zeros(2, dtype=np.float32),
            fixed2r_exit_ts=np.array([DESIGN_2025_START_TS + 7200, DESIGN_2025_START_TS + 10800], dtype=np.int64),
            trail3p_net_1t=np.zeros(2, dtype=np.float32),
            trail3p_net_2t=np.zeros(2, dtype=np.float32),
            trail3p_exit_ts=np.array([DESIGN_2025_START_TS + 7200, DESIGN_2025_START_TS + 10800], dtype=np.int64),
            blocked_limit_lock=np.zeros(2, dtype=bool),
            subbar_incomplete=np.zeros(2, dtype=bool),
            sym_idx=np.array([0, 0], dtype=np.int32),
            contract_idx=np.array([0, 0], dtype=np.int32),
            tf_idx=np.array([0, 0], dtype=np.int16),
            ladder_idx=np.array([0, 0], dtype=np.int8),
            symbols=["SHFE.rb"],
            contracts=["SHFE.rb2505"],
            timeframes=["60m"],
            ladders=[(10, 20, 35)],
            audit_counts={},
        )
        with self.assertRaises(LeakageGuardError):
            _pack_pool_arrays("dom_all15", leaked_pool, scaler)

        # Valid <= 2024 pool packs cleanly with 0 same_symbol_open_violations
        valid_ts = int(DESIGN_2025_START_TS) - 86400
        valid_pool = HistoricalEventPool(
            track_name="domestic_contract_all15",
            features_18=np.zeros((2, 18), dtype=np.float32),
            probes_4=np.zeros((2, 4), dtype=np.float32),
            probe_avail=np.zeros((2, 4), dtype=np.uint8),
            open_ts=np.array([valid_ts - 7200, valid_ts - 3600], dtype=np.int64),
            close_ts=np.array([valid_ts - 3600, valid_ts], dtype=np.int64),
            entry_ts=np.array([valid_ts - 3600, valid_ts], dtype=np.int64),
            sgn=np.array([1, -1], dtype=np.int8),
            stop_ticks=np.array([20.0, 20.0], dtype=np.float32),
            ret_h_1t=np.zeros((2, 5), dtype=np.float32),
            ret_h_2t=np.zeros((2, 5), dtype=np.float32),
            mfe_48h_r=np.zeros(2, dtype=np.float32),
            mae_48h_r=np.zeros(2, dtype=np.float32),
            hit_3r_before_sl=np.zeros(2, dtype=bool),
            fade_1p5r_to_0r=np.zeros(2, dtype=bool),
            instant_stop=np.zeros(2, dtype=bool),
            fixed2r_net_1t=np.zeros(2, dtype=np.float32),
            fixed2r_net_2t=np.zeros(2, dtype=np.float32),
            fixed2r_exit_ts=np.array([valid_ts - 1800, valid_ts + 1800], dtype=np.int64),
            trail3p_net_1t=np.zeros(2, dtype=np.float32),
            trail3p_net_2t=np.zeros(2, dtype=np.float32),
            trail3p_exit_ts=np.array([valid_ts - 1800, valid_ts + 1800], dtype=np.int64),
            steplock_net_1t=np.zeros(2, dtype=np.float32),
            steplock_net_2t=np.zeros(2, dtype=np.float32),
            steplock_exit_ts=np.array([valid_ts - 1800, valid_ts + 1800], dtype=np.int64),
            cost_1t_r_arr=np.full(2, 0.05, dtype=np.float32),
            blocked_limit_lock=np.zeros(2, dtype=bool),
            subbar_incomplete=np.zeros(2, dtype=bool),
            sym_idx=np.array([0, 0], dtype=np.int32),
            contract_idx=np.array([0, 0], dtype=np.int32),
            tf_idx=np.array([0, 0], dtype=np.int16),
            ladder_idx=np.array([0, 0], dtype=np.int8),
            symbols=["SHFE.rb"],
            contracts=["SHFE.rb2410"],
            timeframes=["60m"],
            ladders=[(10, 20, 35)],
            audit_counts={"subbar_incomplete_count": 0},
        )
        arrs, meta = _pack_pool_arrays("dom_all15", valid_pool, scaler)
        self.assertEqual(meta["c01_same_symbol_violations"]["trail3p"], 0)
        self.assertEqual(arrs["dom_all15__z_18"].shape, (2, 18))

    def test_04_conditional_ablation_and_fat_tail_guard_and_ledger(self) -> None:
        """Verify negative_avoid ablation accurately flags fat-tail damage vs confirmed toxic zone & append-only ledger."""
        rng = np.random.default_rng(42)
        n = 400
        z = rng.normal(0.0, 1.0, size=(n, 18))
        # Make first 40 points form a tight cluster around +2.5 on first 3 dims and lose money (-0.8R)
        z[:40, :3] = 2.5 + rng.normal(0.0, 0.1, size=(40, 3))
        r2 = rng.normal(0.10, 0.8, size=n).astype(np.float32)
        r2[:40] = -0.80
        # Inject 20 fat-tail winners outside the toxic cluster
        r2[200:220] = 6.0

        scaler = FrozenRobustScaler(
            feature_names=CORE_18_FEATURE_NAMES,
            medians=np.zeros(18),
            iqrs=np.ones(18),
            n_fit_events=n,
            max_fit_close_ts=int(DESIGN_2025_START_TS - 3600),
            history_end_date="2024-12-31",
        )
        bank = Pre2025PurePrototypeBank(
            k_prototypes=2,
            centroids_z=np.vstack([np.zeros(18), np.full(18, 2.0)]),
            diag_vars_z=np.ones((2, 18)),
            weights=np.array([0.7, 0.3]),
            n_fit_events=n,
            max_fit_close_ts=int(DESIGN_2025_START_TS - 3600),
            history_end_date="2024-12-31",
            scaler_sha256=scaler.sha256(),
        )
        ts = np.arange(n, dtype=np.int64) * 3600 + 1600000000
        view = CachedPoolView(
            name="dom_all15",
            features_18=z.astype(np.float32),
            z_18=z,
            open_ts=ts,
            close_ts=ts + 3600,
            entry_ts=ts + 3600,
            sgn=np.ones(n, dtype=np.int8),
            stop_ticks=np.full(n, 20.0, dtype=np.float32),
            mfe_48h_r=np.maximum(r2, 0.0),
            mae_48h_r=np.full(n, -0.5, dtype=np.float32),
            hit_3r_before_sl=(r2 >= 3.0),
            fade_1p5r_to_0r=np.zeros(n, dtype=bool),
            instant_stop=(r2 <= -0.7),
            fixed2r_net_1t=r2,
            fixed2r_net_2t=r2,
            trail3p_net_1t=r2,
            trail3p_net_2t=r2,
            steplock_net_1t=r2,
            steplock_net_2t=r2,
            cost_1t_r=np.full(n, 0.05, dtype=np.float32),
            sym_idx=(np.arange(n, dtype=np.int32) % 5),
            contract_idx=np.zeros(n, dtype=np.int32),
            tf_idx=np.zeros(n, dtype=np.int16),
            ladder_idx=np.zeros(n, dtype=np.int8),
            c01_trail3p=np.ones(n, dtype=bool),
            c01_fixed2r=np.ones(n, dtype=bool),
            c01_steplock=np.ones(n, dtype=bool),
            pure_c0_mask=np.ones(n, dtype=bool),
            symbols=["SHFE.rb", "SHFE.cu", "DCE.p", "CZCE.OI", "INE.sc"],
            contracts=["C1"],
            timeframes=["60m"],
            ladders=[(10, 20, 35)],
            audit_counts={},
        )
        cache = Pre2025FastCache(
            meta={
                "history_end_date": "2024-12-31",
                "zero_leakage_proof": {"domestic_strictly_pre_2025": True, "mt4_strictly_pre_2025": True},
            },
            scaler=scaler,
            pure_bank=bank,
            global_var=np.ones(18),
            dom_all15=view,
            dom_short_5m10m=None,
            mt4=view,
        )
        seeds = [
            FastSeedSample(
                sample_id=f"S{i}",
                family="toxic_test",
                symbol=f"SYM{i}",
                timeframe="60m",
                sgn=1,
                fms=(10, 20, 35),
                fms_source="test",
                anchor_idx=300,
                anchor_mode="test",
                anchor_shift_bars=0,
                anchor_ts=1790000000 + i * 100000,
                bars_before_anchor=301,
                features_18=z[i].copy(),
            )
            for i in range(10)
        ]

        with tempfile.TemporaryDirectory() as td:
            ledger_p = Path(td) / "evolution_ledger.jsonl"
            e1 = append_evolution_ledger(
                ledger_p,
                formula_name="probe_a",
                cn_name="探针A",
                seed_ids=["S0"],
                f1_pass=True,
                f2_pass=True,
                f2_max_rho=0.3,
                f2_vif=1.2,
                f3_pass=False,
                f3_dom_contract_delta_auc=0.001,
                f3_dom_effect_dir=0.01,
                f3_mt4_effect_dir=-0.01,
                f3_cross_market_consistent=False,
            )
            self.assertEqual(e1["cumulative_trials"], 1)
            self.assertEqual(e1["verdict"], "REJECT")
            self.assertEqual(read_evolution_ledger_stats(ledger_p)["cumulative_trials"], 1)

            # Retained conditional ablation & Top-5% fat-tail retention guard work cleanly
            ab = _evaluate_conditional_ablation(
                view,
                np.mean(z[:10], axis=0),
                np.ones(18),
                slice_name="All_15_60m_120m_trail3p",
                base_mask=view.c01_trail3p,
                arm="trail3p",
            )
            t5 = ab["tiers"][0]
            self.assertLess(t5["matched_mean_2t_r"], -0.5)
            self.assertEqual(t5["hard_veto_0x"]["top5pct_fat_tail_r_retention"], 1.0)

            # Abolished legacy fast-cache build/query/verdict entrypoints MUST fail loudly (`DeprecatedFastCacheError`)
            with self.assertRaises(DeprecatedFastCacheError):
                run_fast_seed_query(cache, seeds, query_label="toxic_test", role="negative_avoid", ledger_path=ledger_p)
            with self.assertRaises(DeprecatedFastCacheError):
                build_pre2025_fast_cache(domestic_archive="dummy")
            with self.assertRaises(DeprecatedFastCacheError):
                render_fast_query_report_md({})
            for legacy_cmd in ("build-cache", "query-triage", "query-seeds"):
                with self.assertRaises(DeprecatedFastCacheError):
                    sfq_main([legacy_cmd])


if __name__ == "__main__":
    unittest.main()
