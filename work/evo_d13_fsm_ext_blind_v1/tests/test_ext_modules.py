"""Pure-stdlib unit test suite for D13-FSM-EXT-BLIND-01 (V1.1)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import MA_PERIODS_11
from src.canonical import count_python_lines, floats_close, strict_json_loads
from src.fluid_micro_derived import (
    SlidingIntWindowStats,
    bar_geometry_and_gap,
    compute_segment_session_metadata,
    kendall,
    median_ratio,
    price_ma_distance,
    rank,
    rolling_dispersion,
)
from src.htf_daily_alignment import (
    align_asof,
    alignment,
    htf_ma_acceleration,
    htf_ma_direction,
    htf_ma_slope,
)
from src.input_firewall import FirewallPermissionError, enforce_column_projection
from src.ma_deduction_projection import (
    classify_projected_cross,
    deduction_projection,
    gap_atr,
    gaussian_deduction_ref,
    opening_period_scaled_atr,
    opening_raw_atr,
    projected_gap_contraction,
)
from src.price_path_extended import PricePathExtendedEngine
from src.reference.math_reference import (
    build_analytical_linear_history,
    ref_deduction_threshold,
    ref_flat_price_projected_ma,
    ref_kendall_tau_a,
    ref_price_path_window,
    theoretical_linear_ma,
)
from src.registry_loader import FoundationRegistryLoader, RegistryError, run_synthetic_registry_replay
from src.unified_event_stream_ext import (
    EventStreamError,
    assert_four_clock,
    compute_p2_unordered_v2,
    derive_kinematics_atomic_events_on_demand,
    finalize_event_stream_rows,
    query_events_asof,
    rebuild_anchor_window,
    verify_p2_vs_p3_counterexample,
)


class TestExtModules(unittest.TestCase):
    def test_deduction_k_boundaries_and_r28_scale(self) -> None:
        closes = [1000000 + i * 3000 + (500 if i % 3 == 0 else -200) for i in range(40)]
        atr = 15000.0
        r_lt = deduction_projection(closes, 10, 3, 1, atr)
        r_eq = deduction_projection(closes, 3, 3, 1, atr)
        r_gt = deduction_projection(closes, 3, 5, 1, atr)
        self.assertEqual(r_lt["status"], "VALID_PARTIAL_ROLLOUT")
        self.assertEqual(r_eq["status"], "VALID_FULL_REPLACEMENT_BOUNDARY")
        self.assertEqual(r_gt["status"], "UNKNOWN_K_GT_P")
        self.assertIsNone(r_gt["deduct_threshold_atr60"])
        self.assertTrue(floats_close(r_lt["deduct_threshold_atr60"], ref_deduction_threshold(closes, 10, 3, 1, atr)))
        self.assertTrue(floats_close(r_eq["projected_ma_sum_int"] / 3.0, ref_flat_price_projected_ma(closes, 3, 3)))
        self.assertTrue(floats_close(r_gt["projected_ma_sum_int"] / 3.0, float(closes[-1])))
        # R28 scale: O_CORE = a * O_raw
        for a, b in ((3, 5), (5, 20), (10, 35)):
            oraw = opening_raw_atr(closes, a, b, 1, atr)
            ocore = opening_period_scaled_atr(closes, a, b, 1, atr)
            self.assertIsNotNone(oraw)
            self.assertIsNotNone(ocore)
            self.assertTrue(floats_close(ocore, float(a) * oraw))
        self.assertEqual(classify_projected_cross(5, 0), "ORDERED_TO_TOUCH")
        self.assertEqual(classify_projected_cross(-5, 3), "INVERTED_CROSS_ORDERED")
        self.assertAlmostEqual(gaussian_deduction_ref(0.0, 3), 0.5, places=12)

    def test_fluid_micro_geometry_zero_range_and_kendall(self) -> None:
        zr = bar_geometry_and_gap(open_int=100, high_int=100, low_int=100, close_int=100, prev_close_int=98, direction=1, atr60_scaled=10.0)
        self.assertEqual(zr["bar_geometry_status"], "UNKNOWN_ZERO_RANGE")
        self.assertIsNone(zr["bar_close_pos_clv"])
        self.assertIsNone(zr["bar_body_to_range"])
        self.assertIsNone(zr["bar_upper_wick_ratio"])
        self.assertIsNone(zr["bar_lower_wick_ratio"])

        gm = bar_geometry_and_gap(open_int=100, high_int=120, low_int=95, close_int=115, prev_close_int=98, direction=1, atr60_scaled=10.0)
        self.assertEqual(gm["bar_geometry_status"], "VALID")
        self.assertTrue(floats_close(abs(gm["bar_body_to_range"]) + gm["bar_upper_wick_ratio"] + gm["bar_lower_wick_ratio"], 1.0))
        self.assertTrue(floats_close(gm["gap_open_atr"] + gm["bar_body_atr"], (115 - 98) / 10.0))

        dc, df, da = price_ma_distance(high_int=120, low_int=95, close_int=115, ma_sum_int=500, period=5, direction=1, atr60_scaled=10.0)
        self.assertTrue(df >= dc >= da)
        self.assertTrue(floats_close(df - da, (120 - 95) / 10.0))

        # Kendall ties & subset
        ma_sums = {3: 300, 5: 500, 10: 900, 20: None}
        kr = kendall(ma_sums, (3, 5, 10, 20), direction=1)
        self.assertEqual(kr["valid_ma_count"], 3)
        self.assertEqual(kr["tied_pair_count"], 1)  # MA3 == MA5 == 100
        self.assertTrue(floats_close(kr["tau"], ref_kendall_tau_a({3: 100.0, 5: 100.0, 10: 90.0}, 1)))

        # Sliding vol stats exactness vs direct rank/median_ratio & dispersion
        vals = [10, 20, 15, 20, 30, 25, 20, 40]
        sw = SlidingIntWindowStats(5)
        for v in vals:
            sw.push(v)
        self.assertTrue(floats_close(sw.current_rank(), rank(vals, 5)))
        self.assertTrue(floats_close(sw.current_median_ratio(), median_ratio(vals, 5)))
        self.assertGreater(rolling_dispersion(vals, 5), 0.0)

    def test_session_clock_partial_start(self) -> None:
        rows = [
            {"trading_date": "2019-01-02", "session_kind": "NIGHT", "intra_bucket_30m": 6},
            {"trading_date": "2019-01-02", "session_kind": "NIGHT", "intra_bucket_30m": 7},
            {"trading_date": "2019-01-02", "session_kind": "DAY", "intra_bucket_30m": 8},
            {"trading_date": "2019-01-03", "session_kind": "NIGHT", "intra_bucket_30m": 0},
            {"trading_date": "2019-01-03", "session_kind": "NIGHT", "intra_bucket_30m": 1},
        ]
        meta = compute_segment_session_metadata(rows)
        self.assertEqual(meta[0]["session_clock_status"], "PARTIAL_SESSION_START")
        self.assertIsNone(meta[0]["bars_since_session_open"])
        self.assertEqual(meta[2]["session_clock_status"], "COMPLETE")
        self.assertEqual(meta[2]["bars_since_session_open"], 0)
        self.assertTrue(meta[2]["is_session_open_bar"])
        self.assertEqual(meta[3]["bars_since_trading_day_open"], 0)
        self.assertEqual(meta[4]["bars_since_trading_day_open"], 1)

    def test_price_path_extended_vs_bruteforce_oracle(self) -> None:
        eng = PricePathExtendedEngine((3, 5, 10))
        st = eng.init_state()
        hs, ls, cs = [], [], []
        c = 100000
        for i in range(25):
            c = c + (2000 if i % 4 != 0 else -3000)
            h = c + 1500
            l = c - 1200
            hs.append(h)
            ls.append(l)
            cs.append(c)
            out = eng.update_bar(st, segment_id="S1", high_int=h, low_int=l, close_int=c, valid_ohlc=True, gap_break=False, atr60_override_scaled=5000.0)
            for w in (3, 5, 10):
                ref = ref_price_path_window(hs, ls, cs, w, 1, 5000.0)
                for fk in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
                    gv = out[f"{fk}_w{w}"]
                    rv = ref[fk]
                    self.assertEqual(gv is None, rv is None)
                    if gv is not None:
                        self.assertTrue(floats_close(float(gv), float(rv)))

    def test_l03_streak_lock_and_no_materialized_accel(self) -> None:
        closes = [100, 105, 112, 120, 127, 132, 134, 138, 145, 155]
        ts = [1000 + 1800 * i for i in range(len(closes))]
        pb, evs = derive_kinematics_atomic_events_on_demand(
            closes_int=closes, close_ts=ts, available_at=ts, gap_breaks=[False] * len(closes), period=3, direction=1
        )
        # streak == n+1 (4) -> D_n valid, B_n None
        self.assertIsNotNone(pb[3]["d_int"])
        self.assertIsNone(pb[3]["b_int"])
        self.assertEqual(pb[3]["accel_unknown_reason"], "UNKNOWN_INSUFFICIENT_WARMUP")
        # streak == n+2 (5) -> B_n valid
        self.assertIsNotNone(pb[4]["b_int"])
        self.assertTrue(any(e["event_type"] == "ACCELERATION_SIGN_CHANGE" for e in evs))
        # Materializing ACCELERATION_SIGN_CHANGE into Table 5 must raise EventStreamError
        bad_ev = {
            "source_event_uid": None, "source_module": "M", "source_version": "EXT_V1",
            "symbol": "X", "contract_id": "X1", "segment_id": "S1", "bar_idx_in_segment": 5,
            "event_bar_idx": 5, "confirmation_bar_idx": 5, "timeframe": "30m", "parent_timeframe": None,
            "subject_type": "MA_LINE", "subject_id": "MA_3", "event_type": "ACCELERATION_SIGN_CHANGE",
            "direction_s": 1, "transition_origin": "OBSERVED_TRANSITION",
            "event_time": 1000, "observed_at": 1000, "confirmed_at": 1000, "available_at": 1000,
        }
        with self.assertRaises(EventStreamError):
            finalize_event_stream_rows([bad_ev])

    def test_p2_v2_and_projection_firewall(self) -> None:
        self.assertTrue(verify_p2_vs_p3_counterexample()["passed"])
        with self.assertRaises(EventStreamError):
            compute_p2_unordered_v2(history_rows=[{"recovery_age": 1.0}], terminal_row={"recovery_age": 2.0}, channels=("recovery_age",))
        with self.assertRaises(FirewallPermissionError):
            enforce_column_projection("census_tables/opportunity_index.parquet", ["subopportunity_id"])
        with self.assertRaises(FirewallPermissionError):
            enforce_column_projection("pre20_snapshot/observed_bars.parquet", ["volume"])

    def test_htf_interfaces_and_analytical_ma600(self) -> None:
        hist = build_analytical_linear_history(length=605, base_price_int=10000000, slope_per_bar_int=500)
        self.assertTrue(floats_close(sum(hist[:600]) / 600.0, theoretical_linear_ma(10000000, 500, 599, 600)))
        self.assertEqual(htf_ma_direction(hist, 600, 1), 1)
        self.assertGreater(htf_ma_slope(hist, 600, 1, 10000.0), 0.0)
        self.assertEqual(htf_ma_acceleration(hist, 600, 1, 10000.0), 0.0)
        self.assertFalse(align_asof(source_timeframe="1D", target_timeframe="30m", decision_at=5000, confirmed_at=5000, available_at=5000, closed_trading_date="2019-01-05", current_trading_date="2019-01-05"))
        sc, cnt = alignment(source_timeframe="1D", source_ma_set=(5, 60), target_timeframe="30m", target_ma_set=(10, 300), source_dirs={5: 1, 60: -1}, target_dirs={10: 1, 300: 1})
        self.assertEqual(cnt, 4)
        self.assertEqual(sc, 0.0)

    def test_registry_if_contracts_exist(self) -> None:
        cdir = _CARD_ROOT / "contract"
        if (cdir / "FOUNDATION_REGISTRY.json").is_file():
            loader = FoundationRegistryLoader.from_contract_dir(cdir)
            self.assertTrue(run_synthetic_registry_replay(loader)["passed"])
            with self.assertRaises(RegistryError):
                loader.check_view_access(["is_night_session"], enable_v6_reference=True, authorize_v7_pattern=True)
            with self.assertRaises(RegistryError):
                loader.check_view_access(["me_local"], enable_v6_reference=False)
            with self.assertRaises(RegistryError):
                loader.check_view_access(["nonexistent_col"], enable_v6_reference=True, authorize_v7_pattern=True)


if __name__ == "__main__":
    unittest.main()
