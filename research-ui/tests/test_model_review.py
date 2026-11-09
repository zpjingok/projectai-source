from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

import sys
HERE = Path(__file__).resolve().parent.parent
PROJECT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live_monitor_bridge
import model_review
from server import _dataset_for_new_sample, bind_strategy_context, enrich_sample
from store import Store


class TestModelReview(unittest.TestCase):
    """Reads the live monitor state and market data read-only; cards, judgments and samples go to a temp research root.
    (Review datasets are content-addressed snapshots under runtime/state, which is a cache that never overwrites.)"""

    @classmethod
    def setUpClass(cls) -> None:
        events = model_review.live_events(PROJECT)
        multi = [e for e in events if len(e["pairs"]) > 1]
        if not events:
            raise unittest.SkipTest("no live monitor signals on disk")
        cls.event = (multi or events)[0]

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(PROJECT, Path(self._tmp.name) / "research")
        self.sid = self.store.create("S-Trend test", "entry", "ma", [3, 5, 10, 20, 35, 60])["id"]
        self.mr = model_review.ModelReview(PROJECT, self.store.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _file(self, sample):
        return self.mr.file(self.event["id"], {"items": [{"strategy_id": self.sid, "sample": sample}]},
                            self.store, bind_strategy_context, enrich_sample, _dataset_for_new_sample)

    def test_events_are_merged_and_carry_their_own_engine_version(self) -> None:
        events = model_review.live_events(PROJECT)
        ids = [e["id"] for e in events]
        self.assertEqual(len(ids), len(set(ids)), "one card per symbol + micro bar + side")
        sigs = json.loads((PROJECT / "live_monitor" / "state" / "signals_index.json").read_text(encoding="utf-8"))["signals"]
        self.assertEqual(sum(len(e["pairs"]) for e in events), len([s for s in sigs if s.get("signal_time") is not None]))
        run = (sigs[0].get("metrics") or {}).get("strategy_run")
        if run:
            ev = next(e for e in events if any(p["signal_id"] == sigs[0]["signal_id"] for p in e["pairs"]))
            self.assertEqual(ev["engine"]["run"], run, "the version comes from the signal, not the current config")

    def test_list_hides_results_until_judged(self) -> None:
        listed = self.mr.list_cards()
        self.assertTrue(all("result" not in c for c in listed["cards"]))
        self.assertTrue(all(c["status"] == "todo" for c in listed["cards"]))

    def test_blind_card_then_reveal_after_judgment(self) -> None:
        card = self.mr.card(self.event["id"])
        self.assertFalse(card["revealed"])
        self.assertNotIn("model", card)
        self.assertNotIn("remark", card)
        self.assertEqual(card["datasets"]["micro"]["bars"][-1]["time"], self.event["signal_time"], "micro stops at the decision bar")
        for m, ds in zip(card["macros"], card["datasets"]["macros"]):
            self.assertLessEqual(ds["bars"][-1]["time"], m["last_closed_time"], "macro stops at the last closed bar")
        self.assertEqual(len(card["micro"]["gates"]["env"]), len(card["micro"]["gates"]["kbar"]))
        # Known at the decision bar, so shown blind: entry at the trigger, initial stop / 1R, the model's MA highlights.
        self.assertEqual(card["entry"]["time"], self.event["signal_time"])
        self.assertIsNotNone(card["entry"]["price"])
        self.assertIsNotNone(card["entry"]["stop0"])
        self.assertNotIn("exit_time", card["entry"], "no exit before judging")
        self.assertIsInstance(card["event"]["machine_pens"], list)
        for pen in card["event"]["machine_pens"]:
            self.assertLessEqual(pen["end_time"], self.event["signal_time"], "model highlights end at the signal bar")
        with self.assertRaises(ValueError):
            self.mr.judge(self.event["id"], {"label": "great"})
        card = self.mr.judge(self.event["id"], {"label": "good", "reasons": ["回踩到位"]})
        self.assertTrue(card["revealed"])
        self.assertIn(card["model"]["source"], ("ledger", "resim (not in ledger)"))
        self.assertGreater(card["datasets"]["micro"]["bars"][-1]["time"], self.event["signal_time"])
        row = next(r for r in card["remark"]["rows"] if r[0] == self.event["signal_time"])
        if card["model"]["source"] == "ledger" and card["model"]["status"] == "closed":
            self.assertAlmostEqual(float(card["model"]["R"]), row[3], delta=0.02, msg="ledger R = the run's own exit re-simulated")
        listed = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed["status"], "judged")
        self.assertIn("result", listed)

    def test_remark_entry_must_be_in_range_and_bad_without_it_is_a_negative(self) -> None:
        with self.assertRaises(ValueError):
            self.mr.judge(self.event["id"], {"label": "bad", "remark_entry_time": 1})
        self.mr.judge(self.event["id"], {"label": "bad"})
        self.assertEqual([n["card_id"] for n in self.mr.negatives()["negatives"]], [self.event["id"]])
        card = self.mr.card(self.event["id"])
        later = next(r[0] for r in card["remark"]["rows"] if r[0] > self.event["signal_time"])
        self.mr.judge(self.event["id"], {"label": "bad", "remark_entry_time": later})
        self.assertEqual(self.mr.negatives()["negatives"], [], "a better entry marked means it is not a pure negative")

    def test_file_requires_judgment_and_the_cards_own_frozen_dataset(self) -> None:
        card = self.mr.card(self.event["id"])
        draft = copy.deepcopy(live_monitor_bridge.get_signal_detail(PROJECT, self.event["pairs"][0]["signal_id"])["enriched_draft"])
        draft.update(dataset_id=card["micro"]["dataset_id"], timeframe=card["micro"]["tf"], contract_id=self.event["contract_id"])
        draft.pop("outcome", None)
        with self.assertRaises(ValueError):
            self._file(draft)
        self.mr.judge(self.event["id"], {"label": "good"})
        with self.assertRaises(ValueError):
            self._file({**draft, "dataset_id": "tianqin:not-this-card"})
        res = self._file({**draft, "model_review": {"card_id": "forged"}})
        sample = self.store.samples(self.sid)[0]
        self.assertEqual(res["saved"][0]["sample_id"], sample["id"])
        self.assertEqual(sample["outcome"], "pending")
        self.assertEqual(sample["model_review"]["card_id"], self.event["id"], "provenance is set by the server, not the client")
        self.assertEqual(sample["dataset_id"], card["micro"]["dataset_id"])
        listed = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed["status"], "filed")

    def test_bad_without_better_entry_is_not_filed_as_an_entry_sample(self) -> None:
        card = self.mr.card(self.event["id"])
        draft = copy.deepcopy(live_monitor_bridge.get_signal_detail(PROJECT, self.event["pairs"][0]["signal_id"])["enriched_draft"])
        draft.update(dataset_id=card["micro"]["dataset_id"], timeframe=card["micro"]["tf"], contract_id=self.event["contract_id"])
        self.mr.judge(self.event["id"], {"label": "bad"})
        with self.assertRaises(ValueError):
            self._file(draft)
        self.assertEqual(self.store.samples(self.sid), [])

    def test_invalid_card_id_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.mr.card("../../etc")
        with self.assertRaises(KeyError):
            self.mr.card("live_KQ_i_NONE_10m_1700000000_long")

    def test_server_routes_exist(self) -> None:
        src = (HERE / "server.py").read_text(encoding="utf-8")
        for route in ('"/api/model-review/cards"', '"/api/model-review/negatives"', '["api","model-review","cards"]', 'parts[4]=="judgment"', 'parts[4]=="file"'):
            self.assertIn(route, src)


if __name__ == "__main__":
    unittest.main()
