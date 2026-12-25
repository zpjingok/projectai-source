"""Offline pure-stdlib Python 3.9.6 unit test suite for `LC5-EVO-D1.2 / CP-2 / 02b / EV03`.

Runs cleanly in a clean empty `/tmp` extraction directory with ZERO third-party dependencies:
  /usr/bin/python3 -B -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest

BUNDLE_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fill_bridge.accounting import run_synthetic_open_position_fixture, verify_ledger_conservation_exact  # noqa: E402
from fill_bridge.costs import FEE_BUFFER_MULT, get_canonical_d10_cost_contracts  # noqa: E402
from fill_bridge.guards_ext import (  # noqa: E402
    SignalColumnGuardError,
    audit_directory_ast_ev03,
    audit_source_ast_ev03,
    resolve_causal_parent_240m_strict,
    validate_market_columns_dual_lock,
    validate_signal_identity_projection,
)
from fill_bridge.synthetic_twins import run_all_synthetic_twins  # noqa: E402


class TestEV03FillBridgeOffline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.twins = run_all_synthetic_twins()

    def test_01_all_synthetic_twins_pass(self) -> None:
        self.assertTrue(self.twins["all_passed"], msg=json.dumps(self.twins, indent=2))
        self.assertEqual(self.twins["passed_twins"], self.twins["total_twins"])
        self.assertGreaterEqual(self.twins["total_twins"], 12)

    def test_02_invariant_a_dual_mode_monotonicity_and_divergence(self) -> None:
        t = self.twins["twins"]["invariant_a_dual_mode_monotonicity"]
        self.assertTrue(t["passed"])
        self.assertTrue(t["mode1_passed"])
        self.assertTrue(t["mode2_passed"])
        self.assertTrue(t["mode2_path_divergence_observed"])

    def test_03_invariant_b_close_today_vs_overnight_and_adv02b_rt02(self) -> None:
        t = self.twins["twins"]["invariant_b_close_today_vs_overnight_fees"]
        self.assertTrue(t["passed"])
        self.assertTrue(t["ine_sc_night_to_morning_classified_close_today"])
        self.assertTrue(t["ine_sc_after_day_close_classified_overnight"])
        specs = get_canonical_d10_cost_contracts()
        lh = specs["DCE.lh"]
        self.assertGreater(lh.fee_intraday_base_rt_yuan, lh.fee_overnight_base_rt_yuan)
        self.assertEqual(lh.conservative_max_rt_fee_per_lot(FEE_BUFFER_MULT), lh.fee_intraday_base_rt_yuan * FEE_BUFFER_MULT)
        for sym3 in ("CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p"):
            self.assertTrue(specs[sym3].provisional_3rd_fee)

    def test_04_invariant_c_stop_gap_overshoot_never_idealized(self) -> None:
        t = self.twins["twins"]["invariant_c_stop_gap_overshoot"]
        self.assertTrue(t["passed"])
        self.assertTrue(t["idealized_stop_rejected"])
        self.assertEqual(Decimal(t["overshoot_ticks"]), Decimal("150"))

    def test_05_invariant_d_dual_touch_5m_and_bounds(self) -> None:
        t = self.twins["twins"]["invariant_d_same_bar_dual_touch_5m"]
        self.assertTrue(t["passed"])
        self.assertLess(Decimal(t["ambig_5m_conservative_px"]), Decimal(t["ambig_5m_optimistic_px"]))
        self.assertLess(Decimal(t["missing_5m_conservative_px"]), Decimal(t["missing_5m_optimistic_px"]))

    def test_06_invariant_e_protective_stop_strictly_next_bar(self) -> None:
        t = self.twins["twins"]["invariant_e_protective_stop_ordering"]
        self.assertTrue(t["passed"])
        self.assertEqual(t["e1_be_armed_bar_k"] + 1, t["e1_be_effective_bar_k_plus_1"])
        self.assertTrue(t["e2_same_bar_stop_tested"])
        self.assertEqual(t["e2_exit_reason"], "sl_initial")

    def test_07_invariant_f_one_lot_integer_boundary(self) -> None:
        t = self.twins["twins"]["invariant_f_one_lot_integer_boundary"]
        self.assertTrue(t["passed"])
        self.assertEqual(t["lt1_rejected_count"], 1)
        self.assertEqual(t["eq1_accepted_lots"], 1)

    def test_08_invariant_g_rollover_tail_and_limit_lock(self) -> None:
        t = self.twins["twins"]["invariant_g_rollover_tail_and_limit_lock"]
        self.assertTrue(t["passed"])
        self.assertTrue(t["rollover_basis_gap_stripped_zero_stitching"])
        self.assertEqual(t["tail_bar_reject_reason"], "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY")
        self.assertEqual(t["limit_lock_reject_reason"], "REJ_ENTRY_LIMIT_LOCK")

    def test_09_open_position_nonzero_unrealized_pnl_conservation(self) -> None:
        fix = run_synthetic_open_position_fixture()
        self.assertTrue(fix["passed"])
        self.assertNotEqual(Decimal(fix["end_unrealized_pnl_cny"]), Decimal("0"))
        self.assertEqual(Decimal(fix["cumulative_conservation_residual_decimal_cny"]), Decimal("0"))

    def test_10_advisories_adv01c_rt01_adv_rt_ev02_04_adv_ev30_01(self) -> None:
        self.assertTrue(self.twins["twins"]["adv_01c_rt_01_late_parent_240m"]["passed"])
        self.assertTrue(self.twins["twins"]["adv_rt_ev02_04_intermediate_dir_symlink_blocked"]["passed"])
        self.assertTrue(self.twins["twins"]["adv_ev30_01_independent_held_symbols_release"]["passed"])
        # Extra direct check of ADV-01C-RT-01
        idx, late = resolve_causal_parent_240m_strict(500, [400, 500], [400, 510])
        self.assertEqual(idx, 0)
        self.assertTrue(late)

    def test_11_dual_lock_column_and_ast_isolation(self) -> None:
        with self.assertRaises(SignalColumnGuardError):
            validate_market_columns_dual_lock(["datetime", "open", "high", "low", "close"], schema_columns=["datetime", "open", "high", "low", "close", "label"])
        with self.assertRaises(SignalColumnGuardError):
            validate_market_columns_dual_lock(["datetime", "open", "high", "low", "close", "volume"])
        with self.assertRaises(SignalColumnGuardError):
            validate_signal_identity_projection(["event_uid", "fp_strict_world_close"])
        # Dynamic AST bypass catch check
        v_dyn = audit_source_ast_ev03("x = __import__('socket')\n")
        self.assertGreater(len(v_dyn), 0)
        v_mod = audit_source_ast_ev03("import importlib\nimportlib.import_module('e08_backtest')\n")
        self.assertGreater(len(v_mod), 0)
        # Bundle source AST clean check
        ast_res = audit_directory_ast_ev03(BUNDLE_DIR, rel_base=BUNDLE_DIR)
        self.assertTrue(ast_res["passed"], msg=str(ast_res["violations"]))


if __name__ == "__main__":
    unittest.main()
