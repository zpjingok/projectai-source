"""Pure-Python stdlib unit tests for E01 Step 2 Rev.2:
- Tightened Step 3 Pass 1 4-column contract (rejecting e1_exit_ts & outcome columns).
- Upgraded recursive AST domain scanner (detecting setUpClass taint + self.<attr> propagation).
- Runtime sys.modules hard isolation guard (data_adapter / e08_backtest / quant_lib / test_core_v1).
- Pure-stdlib zero-I/O synthetic bridge contracts:
  1) 0t/1t/2t bilateral leg cost & 0t preset trap isolation;
  2) Mixed-timeframe sorting by physical close_ts (not open_ts);
  3) Gap stop fills strictly at bar open price;
  4) Same-bar breakeven arm & intrabar retrace + causal next-bar breakeven;
  5) 100% long/short mirror symmetry (<= 1e-12).

Runs cleanly on Python >= 3.9 with ZERO external I/O, ZERO e08_backtest, ZERO quant_lib,
and ZERO third-party dependencies (cloud Linux Gemini replayable).
"""

from __future__ import annotations

import unittest

from e01_contracts import E01BoundaryError
from e01_step2_contracts import ForbiddenOutcomeProjectionError
from e01_step2_rev2_contracts import (
    PASS1_STRICT_4_COLS,
    TF_SECONDS_PURE,
    SynthBar,
    assert_pass1_v2_columns_strict,
    assert_zero_forbidden_modules_loaded,
    audit_test_source_ast_recursive,
    compute_bilateral_leg_costs_0t_1t_2t,
    mirror_synth_bars,
    select_pass1_mask_columns_v2,
    simulate_gap_stop_and_breakeven_pure,
    sort_mixed_timeframe_signals_by_close_ts,
)


class TestE01Step2Rev2Contracts(unittest.TestCase):
    def test_01_sys_modules_isolation_guard_clean_and_trap(self) -> None:
        # Current pure-stdlib test process must have ZERO forbidden modules
        res = assert_zero_forbidden_modules_loaded(context="rev2_unittest")
        self.assertTrue(res["passed"])
        self.assertFalse(res["data_adapter_in_sys_modules"])
        self.assertFalse(res["e08_core_v1_data_in_sys_modules"])
        self.assertFalse(res["test_core_v1_in_sys_modules"])

        # Synthetic injection of data_adapter or e08_backtest.core_v1.data MUST raise!
        with self.assertRaises(E01BoundaryError) as ctx1:
            assert_zero_forbidden_modules_loaded({"os": object(), "data_adapter": object()})
        self.assertEqual(ctx1.exception.code, "FORBIDDEN_MODULE_IN_SYS_MODULES")

        with self.assertRaises(E01BoundaryError) as ctx2:
            assert_zero_forbidden_modules_loaded({"os": object(), "e08_backtest.core_v1.timeline": object()})
        self.assertEqual(ctx2.exception.code, "FORBIDDEN_MODULE_IN_SYS_MODULES")

    def test_02_tightened_pass1_4col_contract_blocks_e1_exit_ts_and_outcomes(self) -> None:
        w2_schema = [
            "event_uid", "cohort", "symbol", "timeframe", "segment_key", "bar_idx", "side",
            "signal_open_ts", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts",
            "y_primary", "net_advance_h32", "forensic_class_strict",
        ]
        sel = select_pass1_mask_columns_v2(w2_schema)
        self.assertEqual(tuple(sel), PASS1_STRICT_4_COLS)
        self.assertNotIn("e1_exit_ts", sel)
        self.assertNotIn("y_primary", sel)
        assert_pass1_v2_columns_strict(sel)

        # d1 schema lacking e1_exit_ts also selects exact 4 columns cleanly
        d1_schema = ["event_uid", "symbol", "signal_close_ts", "outcome_end_ts", "legacy_wave_id", "y_primary"]
        self.assertEqual(tuple(select_pass1_mask_columns_v2(d1_schema)), PASS1_STRICT_4_COLS)

        # Explicitly passing e1_exit_ts or outcome cols in Pass 1 MUST raise!
        with self.assertRaises(ForbiddenOutcomeProjectionError) as ctx_e1:
            assert_pass1_v2_columns_strict(["event_uid", "symbol", "signal_close_ts", "e1_exit_ts"])
        self.assertEqual(ctx_e1.exception.code, "PASS1_V2_EXTRA_OR_EXIT_COL_FORBIDDEN")

        with self.assertRaises(ForbiddenOutcomeProjectionError) as ctx_y:
            assert_pass1_v2_columns_strict(["event_uid", "symbol", "signal_close_ts", "y_primary"])
        self.assertEqual(ctx_y.exception.code, "PASS1_OUTCOME_COLUMN_FORBIDDEN")

    def test_03_recursive_ast_scanner_catches_setupclass_and_attr_taint(self) -> None:
        tainted_src = """
import unittest
from e08_backtest.core_v1 import load_pair_data

class TestSample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds_macro, cls.prep_micro = load_pair_data("KQ.i@DCE.p", "240m", "60m", data_cutoff="2026-11-09T15:00:00+08:00")

    def test_uses_tainted_attr(self):
        return len(self.ds_macro)

    def test_pure_body_still_class_blocked(self):
        return 1 + 1
"""
        aud = audit_test_source_ast_recursive(tainted_src, rel_path="synthetic_tainted.py")
        self.assertTrue(aud["imports_e08_or_data_adapter"])
        self.assertEqual(aud["tests_total"], 2)
        self.assertEqual(aud["tests_pure_synthetic_safe"], 0)
        self.assertEqual(aud["tests_blocked"], 2)
        self.assertTrue(aud["all_tests_blocked_by_class_fixture"])
        by_name = {t["test_name"]: t for t in aud["tests"]}
        self.assertEqual(by_name["test_uses_tainted_attr"]["reads_tainted_class_attrs"], ["ds_macro"])
        self.assertEqual(by_name["test_pure_body_still_class_blocked"]["classification"], "BLOCKED_ALL_BY_CLASS_SETUP_FIXTURE")

        clean_src = """
import unittest
class TestClean(unittest.TestCase):
    def test_pure_math(self):
        self.assertEqual(2 + 2, 4)
"""
        aud_clean = audit_test_source_ast_recursive(clean_src, rel_path="synthetic_clean.py")
        self.assertFalse(aud_clean["imports_e08_or_data_adapter"])
        self.assertEqual(aud_clean["tests_pure_synthetic_safe"], 1)
        self.assertEqual(aud_clean["tests_blocked"], 0)

    def test_04_bridge_bilateral_leg_costs_0t_1t_2t_and_trap(self) -> None:
        c = compute_bilateral_leg_costs_0t_1t_2t(
            fee_intraday_ticks=0.4,
            fee_overnight_ticks=0.4,
            tick=1.0,
            overnight=False,
            fee_buffer_mult=1.03,
            legacy_primary_1t_preset_price=1.412,
        )
        self.assertAlmostEqual(c["cost_0t_roundtrip_price"], 0.412, places=12)
        self.assertAlmostEqual(c["cost_1t_roundtrip_price"], 1.412, places=12)
        self.assertAlmostEqual(c["cost_2t_roundtrip_price"], 2.412, places=12)
        self.assertTrue(c["leg_sum_matches_0t"])
        self.assertTrue(c["strict_monotonic_0t_lt_1t_lt_2t"])
        self.assertTrue(c["legacy_1t_preset_trap_detected"])
        self.assertAlmostEqual(c["legacy_trap_excess_price"], 1.0, places=12)

    def test_05_bridge_mixed_tf_sorting_by_physical_close_ts(self) -> None:
        # 240m bar opens at t=10000 -> closes at 24400; 15m bar opens at t=11000 -> closes at 11900;
        # 60m bar opens at t=10500 -> closes at 14100. Must sort by close_ts: 15m -> 60m -> 240m!
        self.assertEqual(TF_SECONDS_PURE["60m"], 3600)
        self.assertEqual(TF_SECONDS_PURE["240m"], 14400)
        sigs = [
            {"id": "sig_240m", "symbol": "CZCE.OI", "timeframe": "240m", "open_ts": 10000},
            {"id": "sig_15m", "symbol": "CZCE.OI", "timeframe": "15m", "open_ts": 11000},
            {"id": "sig_60m", "symbol": "CZCE.OI", "timeframe": "60m", "open_ts": 10500},
        ]
        ordered = sort_mixed_timeframe_signals_by_close_ts(sigs)
        self.assertEqual([s["id"] for s in ordered], ["sig_15m", "sig_60m", "sig_240m"])
        self.assertEqual([s["close_ts"] for s in ordered], [11900, 14100, 24400])

    def test_06_bridge_gap_stop_fills_at_open_price(self) -> None:
        # Long entry=100, init_sl=95 (R=5). Bar 1 gaps down to open=90 (< 95): MUST fill at 90 (-2.0R), NOT 95 (-1.0R)!
        bars = [
            SynthBar(0, 3600, 100.0, 102.0, 99.0, 101.0),
            SynthBar(3600, 7200, 90.0, 93.0, 89.0, 92.0),
        ]
        res = simulate_gap_stop_and_breakeven_pure(bars, side=1, entry_px=100.0, init_sl=95.0, tick=1.0)
        self.assertEqual(res["exit_reason"], "sl_gap")
        self.assertEqual(res["exit_bar_idx"], 1)
        self.assertAlmostEqual(res["exit_price"], 90.0, places=12)
        self.assertAlmostEqual(res["ret_r"], -2.0, places=12)
        self.assertTrue(res["filled_at_open_gap"])

    def test_07_bridge_breakeven_causal_and_same_bar_retrace(self) -> None:
        # Long entry=100, init_sl=90 (R=10). BE triggers at +2R (120) -> be_sl = 100 + max(0.15*10, 2*1) = 102.0.
        # Bar 0 rallies to 125 (>= 120) and closes at 101 (<= 102); Bar 1 dips to 101.5 (<= 102).
        bars = [
            SynthBar(0, 3600, 100.0, 125.0, 99.0, 101.0),
            SynthBar(3600, 7200, 103.0, 105.0, 101.5, 104.0),
        ]
        # Same-bar BE arm & intrabar retrace exits on bar 0 at 102.0 (+0.2R)
        r_same = simulate_gap_stop_and_breakeven_pure(
            bars, side=1, entry_px=100.0, init_sl=90.0, tick=1.0, allow_same_bar_be_arm_and_retrace=True
        )
        self.assertEqual(r_same["exit_reason"], "be_same_bar_retrace")
        self.assertEqual(r_same["exit_bar_idx"], 0)
        self.assertAlmostEqual(r_same["exit_price"], 102.0, places=12)
        self.assertAlmostEqual(r_same["ret_r"], 0.2, places=12)

        # Causal next-bar mode arms BE after bar 0 and triggers be_stop on bar 1 at 102.0 (+0.2R)
        r_causal = simulate_gap_stop_and_breakeven_pure(
            bars, side=1, entry_px=100.0, init_sl=90.0, tick=1.0, allow_same_bar_be_arm_and_retrace=False
        )
        self.assertEqual(r_causal["exit_reason"], "be_stop")
        self.assertEqual(r_causal["exit_bar_idx"], 1)
        self.assertAlmostEqual(r_causal["exit_price"], 102.0, places=12)
        self.assertAlmostEqual(r_causal["ret_r"], 0.2, places=12)

    def test_08_bridge_long_short_mirror_symmetry_exact(self) -> None:
        anchor = 5000.0
        entry_long = 5000.0
        sl_long = 4950.0  # R = 50
        bars_long = [
            SynthBar(0, 3600, 5000.0, 5040.0, 4980.0, 5020.0),
            SynthBar(3600, 7200, 5020.0, 5120.0, 5010.0, 5090.0),  # arms BE (+2R=5100 -> be_sl=5007.5)
            SynthBar(7200, 10800, 5002.0, 5015.0, 4990.0, 4995.0),  # gap below BE stop -> be_gap at 5002.0
        ]
        bars_short = mirror_synth_bars(bars_long, anchor_price=anchor)
        entry_short = 2.0 * anchor - entry_long
        sl_short = 2.0 * anchor - sl_long  # 5050.0

        res_l = simulate_gap_stop_and_breakeven_pure(bars_long, side=1, entry_px=entry_long, init_sl=sl_long, tick=1.0)
        res_s = simulate_gap_stop_and_breakeven_pure(bars_short, side=-1, entry_px=entry_short, init_sl=sl_short, tick=1.0)
        self.assertEqual(res_l["exit_reason"], res_s["exit_reason"])
        self.assertEqual(res_l["exit_bar_idx"], res_s["exit_bar_idx"])
        self.assertLessEqual(abs(res_l["ret_r"] - res_s["ret_r"]), 1e-12)


if __name__ == "__main__":
    unittest.main()
