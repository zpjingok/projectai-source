"""Unit tests for /live_monitor/ signal detection, snapshot generation, and paper ledger."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
from paper_ledger import PaperLedger
from signal_detector import build_snapshot_dataset, evaluate_bar_index, normalize_completed_bars
from fractal_detector import evaluate_fractal_penetration, find_last_closed_macro_idx, FRACTAL_TOP5_PAIRS


class TestLiveMonitor(unittest.TestCase):
    def test_find_last_closed_macro_idx_zero_lookahead(self) -> None:
        # Macro 60m bars: 09:00 (ends 10:00), 10:00 (ends 11:00), 11:00 (ends 12:00)
        macro_times = [32400, 36000, 39600]  # 09:00, 10:00, 11:00 in seconds
        dur = 3600

        # At 09:15, bar 0 (09:00) has NOT closed yet
        self.assertEqual(find_last_closed_macro_idx(macro_times, 33300, "60m"), -1)

        # At 10:00, bar 0 (09:00) has closed; bar 1 (10:00) is starting/in-progress
        self.assertEqual(find_last_closed_macro_idx(macro_times, 36000, "60m"), 0)

        # At 10:15, bar 0 is still the latest closed bar; bar 1 is still forming!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 36900, "60m"), 0)

        # At 10:55, bar 0 is STILL the latest closed bar! (ZERO lookahead)
        self.assertEqual(find_last_closed_macro_idx(macro_times, 39300, "60m"), 0)

        # At 11:00, bar 1 (10:00) has closed!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 39600, "60m"), 1)

        # At 12:00, bar 2 (11:00) has also closed!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 43200, "60m"), 2)

    def test_fractal_top5_pairs_configured(self) -> None:
        tags = [p["tag"] for p in FRACTAL_TOP5_PAIRS]
        self.assertIn("main_swing_60_10", tags)
        self.assertIn("swing_60_15", tags)
        self.assertIn("agile_30_5", tags)
        self.assertIn("deep_penetration_120_10", tags)
        self.assertIn("overnight_swing_120_30", tags)

    def test_paper_ledger_gap_stop_and_2r_breakeven(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = PaperLedger(Path(tmpdir))
            sig = {
                "signal_id": "sig_gap_test_01",
                "symbol": "KQ.i@DCE.p",
                "contract_id": "tianqin:KQ.i@DCE.p",
                "name": "棕榈油加权指数",
                "timeframe": "15m",
                "direction": "short",
                "direction_cn": "做空",
                "tier": "tier1_action",
                "branch_cn": "60m->15m",
                "k_tag": "👑 0010好K探刺拒止",
                "signal_close": 9000.0,
                "signal_time": 1000,
                "signal_source_time": "2026-11-06T09:00:00+08:00",
                "atr14": 50.0,
                "sl_price": 9040.0,  # 40 points risk
                "metrics": {"combo_stop_price": 9040.0},
            }
            dummy_bar = {"time": 1000, "source_time": "2026-11-06T09:00:00+08:00", "open": 9010.0, "high": 9030.0, "low": 8990.0, "close": 9000.0}
            ledger.register_signal_and_snapshot(sig, [dummy_bar])

            pos = ledger.load_positions()["open_positions"][0]
            self.assertEqual(pos["risk_points"], 40.0)

            # Bar 1: Favorable run by +90 points (> 2R = 80 points) -> triggers 2R breakeven
            bar1 = {"time": 1900, "source_time": "2026-11-06T09:15:00+08:00", "open": 9000.0, "high": 9005.0, "low": 8910.0, "close": 8920.0}
            ledger.update_open_positions_for_slot("KQ.i@DCE.p", "15m", [dummy_bar, bar1])
            pos1 = ledger.load_positions()["open_positions"][0]
            self.assertTrue(pos1["breakeven_armed"])
            self.assertEqual(pos1["active_stop_price"], 9000.0)  # Stop moved to entry price

            # Bar 2: Gap open at 9050 (above stop 9000) -> strictly execute at OPEN 9050 (sl_gap)
            bar2 = {"time": 2800, "source_time": "2026-11-06T09:30:00+08:00", "open": 9050.0, "high": 9060.0, "low": 9040.0, "close": 9045.0}
            closed = ledger.update_open_positions_for_slot("KQ.i@DCE.p", "15m", [dummy_bar, bar1, bar2])
            self.assertEqual(len(closed), 1)
            c = closed[0]
            self.assertEqual(c["exit_reason"], "sl_gap")
            self.assertEqual(c["exit_price"], 9050.0)  # Zero concealment: filled at open!

    def test_snapshot_and_signal_detection_on_palm_oil(self) -> None:
        ds = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "30m", limit=800, contract_id="tianqin:KQ.i@DCE.p", copy_result=False)
        bars = normalize_completed_bars(ds["bars"], max_bars=800)
        self.assertGreater(len(bars), 300)

        found_tier1 = []
        for idx in range(130, len(bars)):
            win = bars[max(0, idx - 299) : idx + 1]
            sigs = evaluate_bar_index(
                win,
                len(win) - 1,
                symbol="KQ.i@DCE.p",
                contract_id="tianqin:KQ.i@DCE.p",
                name="棕榈油加权指数",
                timeframe="30m",
            )
            for s in sigs:
                if s["tier"] == "tier1_action":
                    found_tier1.append((idx, s, win))

        self.assertGreaterEqual(len(found_tier1), 1)
        idx, sig, win = found_tier1[0]
        self.assertIn(sig["direction"], ("long", "short"))
        self.assertTrue(sig["prefilled_sample_draft"]["ma_segments"])

        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = PaperLedger(Path(tmpdir))
            reg = ledger.register_signal_and_snapshot(sig, win)
            self.assertEqual(reg["position_status"], "OPEN")
            snap_file = ledger.snapshots_dir / f"{sig['signal_id']}.json"
            self.assertTrue(snap_file.is_file())
            snap_data = json.loads(snap_file.read_text(encoding="utf-8"))
            self.assertIn("MA3", snap_data["ma"])
            self.assertIn("MA60", snap_data["ma"])

            # Advance 20 bars to trigger MA3xMA5 or mark-to-market
            later_win = bars[max(0, idx - 250) : min(len(bars), idx + 25)]
            ledger.update_open_positions_for_slot("KQ.i@DCE.p", "30m", later_win)
            pos = ledger.load_positions()
            self.assertEqual(len(pos["open_positions"]) + len(pos["closed_positions"]), 1)


if __name__ == "__main__":
    unittest.main()
