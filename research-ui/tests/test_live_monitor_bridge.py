from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sys
HERE = Path(__file__).resolve().parent.parent
PROJECT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live_monitor_bridge
from server import DatasetVersionUnavailable, _dataset_for_new_sample, bind_strategy_context, enrich_sample
from store import Store

LIVE_STATE = PROJECT / "live_monitor" / "state"


def _first_signal_with_snapshot():
    doc = json.loads((LIVE_STATE / "signals_index.json").read_text(encoding="utf-8"))
    for sig in doc.get("signals", []):
        rel = sig.get("snapshot_path") or f"snapshots/{sig['signal_id']}.json"
        if (LIVE_STATE / rel).is_file():
            return sig, rel
    raise unittest.SkipTest("no V1 live signal with a snapshot on disk")


class TestLiveMonitorBridge(unittest.TestCase):
    """Runs against a temp copy of one V1 signal; the live daemon's own state is never written."""

    def setUp(self) -> None:
        sig, rel = _first_signal_with_snapshot()
        self._tmp = tempfile.TemporaryDirectory()
        self.project = Path(self._tmp.name)
        state = self.project / "live_monitor" / "state"
        (state / Path(rel).parent).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(LIVE_STATE / rel, state / rel)
        (state / "signals_index.json").write_text(
            json.dumps({"signals": [sig]}, ensure_ascii=False), encoding="utf-8")
        self.signal = sig
        self.snapshot_file = state / rel

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_summary_and_signal_detail_and_save_reviewed_sample(self) -> None:
        summary = live_monitor_bridge.get_summary(self.project)
        self.assertIn("heartbeat", summary)
        self.assertEqual(len(summary["signals"]), 1)
        sig_id = summary["signals"][0]["signal_id"]

        detail = live_monitor_bridge.get_signal_detail(self.project, sig_id)
        self.assertEqual(detail["signal"]["signal_id"], sig_id)
        self.assertGreaterEqual(len(detail["dataset"]["bars"]), 120)

        enriched_draft = detail["enriched_draft"]
        self.assertGreaterEqual(len(enriched_draft.get("ma_segments", [])), 2)
        for seg in enriched_draft["ma_segments"]:
            self.assertGreater(len(seg.get("display_points", [])), 0)

        store = Store(self.project, self.project / "strategies")
        sid = store.create("S-Trend-Pullback-Resume", "entry", "ma", [3, 5, 10, 20, 35, 60])["id"]

        # Simulate the user moving entry_time one bar earlier.
        bars = detail["dataset"]["bars"]
        sig_bar_idx = next(i for i, b in enumerate(bars) if b["time"] == detail["signal"]["signal_time"])
        adjusted_entry_time = bars[max(65, sig_bar_idx - 1)]["time"]
        user_payload = copy.deepcopy(enriched_draft)
        user_payload["entry_time"] = adjusted_entry_time
        user_payload["note"] = "人工复盘微调入场点后保存"

        result = live_monitor_bridge.save_reviewed_sample(
            self.project, store, sig_id, {"strategy_id": sid, "sample": user_payload},
            bind_strategy_context, enrich_sample)
        self.assertEqual(result["sample"]["entry_time"], adjusted_entry_time)
        self.assertTrue(result["signal"]["reviewed"])
        self.assertEqual(result["signal"]["saved_sample_id"], result["sample"]["id"])

    def test_ledger_returns_every_trade_with_ledger_r(self) -> None:
        state = self.project / "live_monitor" / "state"
        closed = [{"position_id": f"p{i}", "signal_id": f"s{i}", "symbol": "KQ.i@DCE.p", "timeframe": "10m", "macro_tf": "60m",
                   "direction": "short", "signal_time": 1000 + i, "exit_time": 2000 + i, "ret_r": 0.5, "exit_reason": "sl_normal",
                   "bars_held": 3} for i in range(60)]
        open_ = {"o1": {"position_id": "o1", "signal_id": "s-open", "symbol": "KQ.i@DCE.p", "timeframe": "5m", "macro_tf": "30m",
                        "direction": "long", "signal_time": 5000, "ret_r": 0.1, "current_price": 1.0, "exit_time": 9999}}
        (state / "positions.json").write_text(json.dumps({"open_positions": open_, "closed_positions": closed}), encoding="utf-8")
        (self.project / "live_monitor" / "config.json").write_text(json.dumps({"strategy_engine": {"run": "43", "exit_mode": "X1_mfe_decel"}}), encoding="utf-8")
        ledger = live_monitor_bridge.get_ledger(self.project)
        self.assertEqual(len(ledger["rows"]), 61, "all closed trades, not just the summary's latest 50")
        self.assertEqual(ledger["model_version"]["run"], "43")
        opened = next(r for r in ledger["rows"] if r["status"] == "open")
        self.assertEqual(opened["pair"], "30m→5m")
        self.assertIsNone(opened["exit_time"], "an open trade has no exit time even if the ledger row carries one")
        self.assertEqual(opened["exit_reason"], "open")
        self.assertAlmostEqual(sum(r["ret_r"] for r in ledger["rows"] if r["status"] == "closed"), 30.0)

    def test_saved_live_sample_without_outcome_is_pending_not_success(self) -> None:
        store = Store(self.project, self.project / "strategies")
        sid = store.create("S-Trend-Pullback-Resume", "entry", "ma", [3, 5, 10, 20, 35, 60])["id"]
        detail = live_monitor_bridge.get_signal_detail(self.project, self.signal["signal_id"])
        payload = copy.deepcopy(detail["enriched_draft"])
        payload.pop("outcome", None)
        result = live_monitor_bridge.save_reviewed_sample(
            self.project, store, self.signal["signal_id"], {"strategy_id": sid, "sample": payload},
            bind_strategy_context, enrich_sample)
        self.assertEqual(result["sample"]["outcome"], "pending")

    def test_save_reviewed_sample_never_falls_back_to_a_non_entry_strategy(self) -> None:
        store = Store(self.project, self.project / "strategies")
        exit_sid = store.create("离场研究", "exit", "ma", [])["id"]
        detail = live_monitor_bridge.get_signal_detail(self.project, self.signal["signal_id"])
        with self.assertRaises(ValueError):
            live_monitor_bridge.save_reviewed_sample(
                self.project, store, self.signal["signal_id"],
                {"strategy_id": exit_sid, "sample": copy.deepcopy(detail["enriched_draft"])},
                bind_strategy_context, enrich_sample)
        self.assertEqual(store.samples(exit_sid), [])

    def test_live_snapshot_resolves_only_its_exact_frozen_bars(self) -> None:
        snap = json.loads(self.snapshot_file.read_text(encoding="utf-8"))
        cid, tf, ds_id = snap["contract_id"], snap["timeframe"], snap["dataset_id"]

        resolved = live_monitor_bridge.resolve_live_snapshot_dataset(self.project, cid, tf, ds_id)
        self.assertEqual(resolved["dataset_id"], ds_id)
        self.assertEqual(resolved["bars"], snap["bars"])

        # Wrong digest, wrong timeframe, or a changed file must not resolve.
        prefix = ds_id.rsplit(":", 1)[0]
        self.assertIsNone(live_monitor_bridge.resolve_live_snapshot_dataset(self.project, cid, tf, prefix + ":deadbeef"))
        self.assertIsNone(live_monitor_bridge.resolve_live_snapshot_dataset(self.project, cid, "1d" if tf != "1d" else "5m", ds_id))
        snap["bars"][-1]["close"] = snap["bars"][-1]["close"] + 1
        self.snapshot_file.write_text(json.dumps(snap), encoding="utf-8")
        self.assertIsNone(live_monitor_bridge.resolve_live_snapshot_dataset(self.project, cid, tf, ds_id))

        # A missing snapshot is not rebuilt from current local bars.
        self.snapshot_file.unlink()
        self.assertIsNone(live_monitor_bridge.resolve_live_snapshot_dataset(self.project, cid, tf, ds_id))

    def test_new_sample_with_unknown_live_snapshot_is_rejected(self) -> None:
        with self.assertRaises(DatasetVersionUnavailable):
            _dataset_for_new_sample({
                "contract_id": self.signal["contract_id"],
                "timeframe": self.signal["timeframe"],
                "dataset_id": "live_snapshot:SIG-20260417-OI8888-5m-1776388200:deadbeef",
            })


if __name__ == "__main__":
    unittest.main()
