"""Pure Python 3.9+ stdlib unit tests for CORE.* 7 modules, P2 control, and CR-13/14 import firewall.

Run offline with:
  /usr/bin/python3 -I -B -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import CORE_MODULES_7, MA_PERIODS_11
from src.core.contracts import CoreConfig, CoreContractError, validate_input_projection
from src.core.ma_contribution import classify_r15a, evaluate_r14_running_trough
from src.core.ma_kinematics import classify_r15b
from src.core.ma_relation import MARelationModule, classify_r16_relation
from src.core.temporal_events import classify_window_propagation_topology, reconstruct_window_from_causal_s0
from src.import_firewall import RuntimeImportFirewall, audit_card_source_tree
from src.stage_b_fixtures import run_e01_e08_deterministic_suite


class TestCoreModulesAndAcceptance(unittest.TestCase):
    def test_e01_to_e08_all_pass(self) -> None:
        gates = run_e01_e08_deterministic_suite()
        self.assertEqual(len(gates), 8)
        for gid, g in gates.items():
            self.assertTrue(g["passed"], f"Gate {gid} failed: {g}")

    def test_cr13_cr14_import_firewall(self) -> None:
        ast_res = audit_card_source_tree(_CARD_ROOT)
        self.assertTrue(ast_res["all_passed"], f"AST violations: {ast_res}")
        rt_res = RuntimeImportFirewall().run_sentinel_probes()
        self.assertTrue(rt_res["all_passed"], f"Runtime import probes failed: {rt_res}")

    def test_forbidden_columns_and_unauthorized_pairs(self) -> None:
        with self.assertRaises(CoreContractError):
            validate_input_projection(["close_int", "real_y"])
        with self.assertRaises(CoreContractError):
            validate_input_projection(["close_int", "volume"])
        with self.assertRaises(CoreContractError):
            MARelationModule.assert_authorized_pair(3, 600)
        with self.assertRaises(CoreContractError):
            CoreConfig(ma_periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 250, 600))

    def test_r15b_r15a_r16_boundary_exact(self) -> None:
        self.assertEqual(classify_r15b(None, 0), "UNKNOWN")
        self.assertEqual(classify_r15b(-1, 1), "NEG_DECELERATING")
        self.assertEqual(classify_r15a(2, -3), "COUNTERACTED_ACTIVE_POS")
        self.assertEqual(classify_r15a(-3, 2), "COUNTERACTED_ACTIVE_NEG")
        self.assertEqual(classify_r16_relation(2, 12), "ORDERED_WIDENING")
        self.assertEqual(classify_r16_relation(0, -5), "TOUCH")

    def test_r14_trough_boundaries(self) -> None:
        c = [100, 105, 102, 100, 100, 99, 95, 103]
        r = evaluate_r14_running_trough(c_int=c, n_p=3, s=1, s0=3, t=7, atr60_scaled=2.0)
        self.assertEqual(r["t_star"], 6)
        self.assertEqual(r["window_length"], 1)
        r0 = evaluate_r14_running_trough(c_int=c, n_p=3, s=1, s0=3, t=6, atr60_scaled=2.0)
        self.assertEqual(r0["recovery_window_state"], "AT_RUNNING_TROUGH")
        self.assertEqual(r0["active_k_contribution"], 0.0)

    def test_topology_multilabel_fast_s_under_mid_never_weak(self) -> None:
        d_bars = [
            {p: (1 if p >= 20 else -2) for p in MA_PERIODS_11},
            {p: (2 if p >= 20 else 3) for p in MA_PERIODS_11},
        ]
        ts = [1000, 2800]
        rec = reconstruct_window_from_causal_s0(
            d_int_by_bar=d_bars,
            close_ts_by_bar=ts,
            available_at_by_bar=ts,
            s0=0,
            t=1,
            direction_s=1,
        )
        self.assertIn("MODE_5_FAST_S_UNDER_MID_NEVER_WEAK", rec["topology"]["matched_modes"])
        self.assertEqual(rec["lifecycle_states"][20], "NEVER_WEAK")
        self.assertEqual(rec["lifecycle_states"][3], "RECOVERED")


if __name__ == "__main__":
    unittest.main()
