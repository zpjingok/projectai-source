"""Pure Python >= 3.9 stdlib offline unit test suite for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Covers:
- All 11 mandatory hand-calculated synthetic boundary fixtures (+ 3 extra: ADV-EV30-01, RC2.1 L602
  multi-day night trap & 12-day holiday, additive mirror symmetry & 0t<1t<2t all-10 monotonicity);
- All 14 live runtime sentinel probes (ADV-CP1-GEM-01, ADV-02A-RT-01..05, zero-network);
- Independent offline recomputation of 100% RMB cash conservation & top-3 worst penetration fills
  directly from `evidence/account_ledger_sanitized.jsonl` (ZERO Parquet or 3rd-party packages!).
"""

from __future__ import annotations

import json
import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = os.path.dirname(TESTS_DIR)
SRC_DIR = os.path.join(BUNDLE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ev03.costs import D10_CONTRACT_SPECS, PositionLotLedger, compute_roundtrip_0t_1t_2t_yuan, resolve_settlement_day_standalone  # noqa: E402
from ev03.engine import load_sanitized_ledger_jsonl, recompute_ledger_cash_conservation, validate_bar_metadata  # noqa: E402
from ev03.guard import (  # noqa: E402
    EV03GuardError,
    audit_python_sources_ast,
    audit_sys_modules,
    guard_raw_parquet_columns,
)
from ev03.synthetic_fixtures import run_14_runtime_sentinels, run_all_synthetic_fixtures  # noqa: E402


class TestEV03FillBridgeG0(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fx_bundle = run_all_synthetic_fixtures()
        cls.fx_by_id = {f["fixture_id"]: f for f in cls.fx_bundle["fixtures"]}
        cls.sent_bundle = run_14_runtime_sentinels(src_dir=SRC_DIR, trace_path="")

    def test_01_night_open_next_morning_close_today(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_01_NIGHT_OPEN_NEXT_MORNING_CLOSE_TODAY"]["passed"])

    def test_02_friday_night_to_monday_afternoon_close_today(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_02_FRIDAY_NIGHT_TO_MONDAY_AFTERNOON_CLOSE_TODAY"]["passed"])

    def test_03_friday_day_to_monday_morning_close_yday(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_03_FRIDAY_DAY_TO_MONDAY_MORNING_CLOSE_YDAY"]["passed"])

    def test_04_same_day_reenter_and_reclose_today(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_04_SAME_DAY_REENTER_AND_RECLOSE_TODAY"]["passed"])

    def test_05_mixed_yday_today_fifo_partial_close(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_05_MIXED_YDAY_TODAY_FIFO_PARTIAL_CLOSE"]["passed"])

    def test_06_single_lot_limited_no_split(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_06_SINGLE_LOT_LIMITED_NO_SPLIT"]["passed"])

    def test_07_t12_be_armed_overnight_minus_3a_gap_both_legs(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_07_T12_BE_ARMED_OVERNIGHT_MINUS_3A_GAP_BOTH_LEGS"]["passed"])

    def test_08_dual_touch_5m_resolved_vs_ambiguous_dual_bounds(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_08_DUAL_TOUCH_5M_RESOLVED_VS_AMBIGUOUS_DUAL_BOUNDS"]["passed"])

    def test_09_causal_be_next_bar_only_no_retroactive_stop(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_09_CAUSAL_BE_NEXT_BAR_ONLY_NO_RETROACTIVE_STOP"]["passed"])

    def test_10_limit_lock_reject_defer_and_late_fill(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_10_LIMIT_LOCK_REJECT_DEFER_AND_LATE_FILL"]["passed"])

    def test_11_rollover_forced_roll_old_contract_only(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_11_ROLLOVER_FORCED_ROLL_OLD_CONTRACT_ONLY"]["passed"])

    def test_12_adv_ev30_01_independent_release_and_1lot_reject(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_12_ADV_EV30_01_INDEPENDENT_RELEASE_AND_1LOT_REJECT"]["passed"])

    def test_13_rc2_1_l602_multiday_night_trap_and_12d_holiday(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_13_RC2_1_L602_MULTIDAY_NIGHT_TRAP_AND_12D_HOLIDAY"]["passed"])

    def test_14_mirror_symmetry_and_all10_0t_1t_2t_monotonic(self) -> None:
        self.assertTrue(self.fx_by_id["FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC"]["passed"])

    def test_15_all_14_runtime_sentinels_and_advisories(self) -> None:
        self.assertEqual(self.sent_bundle["n_sentinels"], 14)
        self.assertTrue(self.sent_bundle["all_passed"], msg=json.dumps(self.sent_bundle, indent=2))
        # Direct ADV-02A-RT-02 bare outcome column schema guard check
        for bare in ("label", "target", "outcome"):
            with self.assertRaises(EV03GuardError) as ctx:
                guard_raw_parquet_columns(["datetime", "open", "high", "low", "close"], file_schema_columns=["datetime", "open", "high", "low", "close", bare])
            self.assertEqual(ctx.exception.code, "FORBIDDEN_OUTCOME_COLUMN")
        # Direct ADV-02A-RT-03 bar metadata check
        with self.assertRaises(EV03GuardError) as ctx2:
            validate_bar_metadata([{"open_ts": 1000, "close_ts": 1600, "open": 1, "high": 2, "low": 1, "close": 1.5}])
        self.assertEqual(ctx2.exception.code, "MISSING_BAR_METADATA_ADV_02A_RT_03")

    def test_16_ast_static_and_dynamic_zero_forbidden_imports(self) -> None:
        py_files = []
        for sub in ("src", "tests"):
            base = os.path.join(BUNDLE_DIR, sub)
            for dp, dn, fns in os.walk(base):
                dn[:] = sorted(d for d in dn if d != "__pycache__")
                for fn in sorted(fns):
                    if fn.endswith(".py"):
                        py_files.append(os.path.join(dp, fn))
        ast_res = audit_python_sources_ast(py_files)
        self.assertTrue(ast_res["passed"])
        self.assertTrue(ast_res["adv_02a_rt_05_dynamic_import_guard_active"])
        sm = audit_sys_modules("test_16")
        self.assertTrue(sm["passed"])

    def test_17_offline_account_ledger_cash_conservation_and_top3_penetration(self) -> None:
        ledger_p = os.path.join(BUNDLE_DIR, "evidence", "account_ledger_sanitized.jsonl")
        cash_p = os.path.join(BUNDLE_DIR, "evidence", "cash_ledger_reconcile.json")
        if not (os.path.isfile(ledger_p) and os.path.isfile(cash_p)):
            self.skipTest("Run after full evidence generation")
        rows = load_sanitized_ledger_jsonl(ledger_p)
        cl = json.loads(open(cash_p, "r", encoding="utf-8").read())
        recomp = recompute_ledger_cash_conservation(rows, cash_start_yuan=float(cl["account_config"]["cash_start_yuan"]))
        self.assertTrue(recomp["passed"], msg=json.dumps(recomp))
        self.assertLessEqual(recomp["max_conservation_residual_yuan"], 1e-6)
        self.assertAlmostEqual(recomp["cash_end_0t_yuan"], float(cl["cash_conservation_yuan"]["cash_end_0t_yuan"]), places=3)
        self.assertAlmostEqual(recomp["cash_end_1t_yuan"], float(cl["cash_conservation_yuan"]["cash_end_1t_yuan"]), places=3)
        self.assertAlmostEqual(recomp["cash_end_2t_yuan"], float(cl["cash_conservation_yuan"]["cash_end_2t_yuan"]), places=3)
        self.assertEqual([t["trade_id"] for t in cl["top_3_worst_penetration_fills"]], recomp["top3_penetration_trade_ids"])
        self.assertEqual(len(cl["top_3_worst_penetration_fills"]), 3)


if __name__ == "__main__":
    unittest.main()
