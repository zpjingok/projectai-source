"""Pure Python 3.9.6 standard-library offline unittest suite for Package 07 (`EV30`)."""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest

SANDBOX_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = SANDBOX_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2 import guards  # noqa: E402
from core_v2.data import locate_repo_root_fail_closed  # noqa: E402
from ev30_adapter.accounting import RiskBucketState, compute_dual_cap_remaining  # noqa: E402
from ev30_adapter.capabilities import LEGACY_COMPAT_PERMISSIONS, CapabilityPermissions, EV30CapabilityEngine  # noqa: E402
from ev30_adapter.config import FROZEN_PORTFOLIO_RISK_CONFIG  # noqa: E402
from ev30_adapter.counterexamples import run_all_ev30_counterexamples  # noqa: E402
from ev30_adapter.wave_clock import assign_causal_online_wave_keys, verify_causal_prefix_invariance  # noqa: E402


class TestEV30OfflineSuite(unittest.TestCase):
    def test_01_adv_rt_pkg05_01_and_guards(self) -> None:
        for tok in ("/a24/", "a24_", "/t5/", "t5_"):
            self.assertIn(tok, guards.FORBIDDEN_PATH_TOKENS)
        self.assertIsNotNone(guards.forbidden_token_hit("market-data/A24/foo.parquet"))
        self.assertIsNotNone(guards.forbidden_token_hit("a24_data.parquet"))
        self.assertIsNotNone(guards.forbidden_token_hit("market-data/T5/bar.parquet"))
        self.assertIsNotNone(guards.forbidden_token_hit("t5_bars.parquet"))
        # Legitimate D10 contract names must NOT be falsely rejected
        self.assertIsNone(guards.forbidden_token_hit("market-data/DCE_p/DCE_p2405/5m.parquet"))
        self.assertIsNone(guards.forbidden_token_hit("market-data/DCE_lh/DCE_lh2001/5m.parquet"))
        # Fail-closed shallow REPO_ROOT (ADV-CP2-GEM-01)
        self.assertIsNone(locate_repo_root_fail_closed(Path("/tmp/x/src/core_v2")))
        # Cutoff hard lock
        with self.assertRaises(guards.CutoffViolationError):
            guards.validate_cutoff_shanghai(1704067200)
        self.assertEqual(guards.validate_cutoff_shanghai(1704067199), 1704067199)

    def test_02_frozen_portfolio_risk_config_constants(self) -> None:
        cfg = FROZEN_PORTFOLIO_RISK_CONFIG
        self.assertEqual(cfg.initial_equity_cny, Decimal("1000000.00"))
        self.assertEqual(cfg.fixed_r_ref_cny, Decimal("5000.00"))
        self.assertEqual(cfg.max_pair_risk_units, Decimal("1.0"))
        self.assertEqual(cfg.max_sector_risk_units, Decimal("2.0"))
        self.assertEqual(cfg.max_total_unprotected_units, Decimal("5.0"))
        self.assertEqual(cfg.max_total_gross_units, Decimal("8.0"))
        self.assertEqual(cfg.min_allocatable_unit, Decimal("0.25"))
        # 3-tier active-in-force protection weights
        self.assertEqual(cfg.active_protection_weights(Decimal("0.07"), stop_in_force=True), (Decimal("1.0"), Decimal("1.0")))
        self.assertEqual(cfg.active_protection_weights(Decimal("0.08"), stop_in_force=True), (Decimal("0"), Decimal("0.50")))
        self.assertEqual(cfg.active_protection_weights(Decimal("1.00"), stop_in_force=True), (Decimal("0"), Decimal("0.35")))
        # Pending / unactivated stop NEVER grants protection relief!
        self.assertEqual(cfg.active_protection_weights(Decimal("1.50"), stop_in_force=False), (Decimal("1.0"), Decimal("1.0")))

    def test_03_dual_cap_and_no_refund_invariants(self) -> None:
        seg = RiskBucketState(key="S")
        wav = RiskBucketState(key="W")
        seg.reserve_inflight(Decimal("0.50"))
        wav.reserve_inflight(Decimal("0.50"))
        seg.settle_fill_from_inflight(committed_filled_u=Decimal("0.50"), actual_integer_risk_u=Decimal("0.42"))
        wav.settle_fill_from_inflight(committed_filled_u=Decimal("0.50"), actual_integer_risk_u=Decimal("0.42"))
        # Rounding slack 0.08 is NEVER refunded!
        self.assertEqual(wav.rounding_slack_discarded, Decimal("0.08"))
        self.assertEqual(compute_dual_cap_remaining(seg, wav), Decimal("0.50"))
        # Profitable close NEVER refunds cumulative_filled_deployed!
        seg.record_closed_leg_pnl(leg_net_pnl_cny=Decimal("10000"), r_ref_cny=Decimal("5000"), released_open_u=Decimal("0.50"))
        wav.record_closed_leg_pnl(leg_net_pnl_cny=Decimal("10000"), r_ref_cny=Decimal("5000"), released_open_u=Decimal("0.50"))
        self.assertEqual(wav.cumulative_filled_deployed, Decimal("0.50"))
        self.assertEqual(compute_dual_cap_remaining(seg, wav), Decimal("0.50"))

    def test_04_initial_size_tiers_and_zero_no_order(self) -> None:
        eng = EV30CapabilityEngine(permissions=CapabilityPermissions(mode_name="INIT", allow_initial_size=True))
        r0 = eng.open_initial(
            event_uid="Z0", symbol="CZCE.OI", side=1, request_u=Decimal("0"),
            entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"),
            rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="W0", seg_key="S0", t_now=1000,
        )
        self.assertFalse(r0["accepted"])
        self.assertEqual(r0["status"], "NO_ORDER_ZERO_REQUEST")
        # Non-tier 0.20 / 0.30 rejected per D1.2 §7.1 L420
        r_bad = eng.open_initial(
            event_uid="Z_BAD", symbol="CZCE.OI", side=1, request_u=Decimal("0.30"),
            entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"),
            rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="W1", seg_key="S1", t_now=1000,
        )
        self.assertFalse(r_bad["accepted"])
        self.assertEqual(r_bad["status"], "REJ_INVALID_REQUEST_TIER")

    def test_05_independent_capability_gating_no_cross_unlock(self) -> None:
        # Enabling REOPEN_SAME_WAVE MUST NOT unlock ADD_PROTECTED, PARTIAL, SPLIT_SLEEVE, or PRIORITY!
        eng = EV30CapabilityEngine(permissions=CapabilityPermissions(mode_name="REOPEN_ONLY", allow_reopen_same_wave=True))
        self.assertEqual(
            eng.add_protected_leg(base_leg_id="X", event_uid="A", request_u=Decimal("0.50"), entry_px=Decimal("100"), stop_px=Decimal("90"), rt_fee_per_lot_cny=Decimal("5"), slip_ticks=0, t_now=1000)["status"],
            "BLOCKED_LEGACY_RESTRICTION_ADD_PROTECTED",
        )
        self.assertEqual(
            eng.partial_trim_half(leg_id="X", exit_px=Decimal("100"), t_now=1000, close_fee_per_lot_cny=Decimal("2.5"), slip_ticks=0)["status"],
            "BLOCKED_LEGACY_RESTRICTION_PARTIAL_TRIM",
        )
        self.assertEqual(
            eng.open_split_sleeve(event_uid="S", symbol="CZCE.OI", side=1, core_u=Decimal("0.50"), tactical_u=Decimal("0.25"), reserve_u=Decimal("0.25"), entry_px=Decimal("100"), stop_px=Decimal("90"), mult=Decimal("10"), tick=Decimal("1"), rt_fee_per_lot_cny=Decimal("5"), slip_ticks=0, wave_key="W", seg_key="S", t_now=1000)["status"],
            "BLOCKED_LEGACY_RESTRICTION_SPLIT_SLEEVE",
        )
        self.assertEqual(eng.process_priority_batch([], t_now=1000)["status"], "BLOCKED_LEGACY_RESTRICTION_PRIORITY")

    def test_06_causal_wave_key_prefix_invariance(self) -> None:
        sigs = [
            {"event_uid": "E1", "symbol": "CZCE.OI", "contract_id": "CZCE.OI2101", "timeframe": "60m", "side": 1, "signal_close_ts": 10000, "stop_dist_px": "50"},
            {"event_uid": "E2", "symbol": "CZCE.OI", "contract_id": "CZCE.OI2101", "timeframe": "30m", "side": 1, "signal_close_ts": 13600, "stop_dist_px": "45"},
            {"event_uid": "E3", "symbol": "CZCE.OI", "contract_id": "CZCE.OI2101", "timeframe": "60m", "side": 1, "signal_close_ts": 500000, "stop_dist_px": "50"},
        ]
        assigns = assign_causal_online_wave_keys(sigs)
        self.assertEqual(assigns[0]["causal_wave_key"], assigns[1]["causal_wave_key"])
        self.assertNotEqual(assigns[0]["causal_wave_key"], assigns[2]["causal_wave_key"])
        inv = verify_causal_prefix_invariance(sigs, split_ts=20000)
        self.assertTrue(inv["prefix_invariant"])

    def test_07_all_mandatory_d1_2_counterexamples_pass(self) -> None:
        res = run_all_ev30_counterexamples()
        self.assertTrue(res["all_passed"], msg=json.dumps(res["by_id_passed"]))
        for cid in ("T10", "T11", "T12", "T13", "T14", "G-NEW-02", "X05", "CE_L704_ARITH"):
            self.assertTrue(res["by_id_passed"][cid], msg="Failed " + cid)

    def test_08_legacy_compat_permissions_block_all_extensions(self) -> None:
        eng = EV30CapabilityEngine(permissions=LEGACY_COMPAT_PERMISSIONS)
        self.assertTrue(
            eng.open_initial(
                event_uid="L1", symbol="CZCE.OI", side=1, request_u=Decimal("1.0"),
                entry_px=Decimal("8000"), stop_px=Decimal("7900"), mult=Decimal("10"), tick=Decimal("1"),
                rt_fee_per_lot_cny=Decimal("4.8"), slip_ticks=1, wave_key="W", seg_key="S", t_now=1000,
            )["status"].startswith("BLOCKED_")
        )


if __name__ == "__main__":
    unittest.main()
