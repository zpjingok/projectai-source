"""Model Review → NiceTrend (ZPJ 2026-11-16): entry / exit ratings, notes without 📌, and several signals of one move
transferred into one 行情演变 case that carries the model's signal info. Live monitor + market data are read-only;
cards, judgments and samples go to a temp research root."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

import sys
HERE = Path(__file__).resolve().parent.parent
PROJECT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import model_review
from server import _dataset_for_new_sample, bind_strategy_context, enrich_sample
from store import Store


def _complete(bars):
    return [b for b in bars if b.get("time") is not None and b.get("is_complete") is not False]


class TestNiceTrend(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        events = model_review.live_events(PROJECT)
        if not events:
            raise unittest.SkipTest("no live monitor signals on disk")
        # two signals of one move: same contract / TF / side, a few hours apart (the later card's bars hold both)
        events = sorted(events, key=lambda e: int(e["signal_time"]))
        pair = None
        for i, a in enumerate(events):
            for b in events[i + 1:]:
                if (b["contract_id"], b["micro_tf"], b["direction"]) == (a["contract_id"], a["micro_tf"], a["direction"]) and 0 < int(b["signal_time"]) - int(a["signal_time"]) <= 6 * 3600:
                    pair = (a, b)
                    break
            if pair:
                break
        cls.first = (pair or (events[-1], None))[0]
        cls.second = pair[1] if pair else None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name) / "research"
        self.store = Store(PROJECT, root)
        self.subs = {k: self.store.create(n, p, o, [3, 5, 10, 20, 35, 60])["id"] for k, n, p, o in (
            ("good_k", "好K", "entry", "candles"), ("s_trend", "S", "entry", "ma"), ("danger_k", "危险K", "exit", "candles"), ("post_entry", "离场", "exit", "ma"))}
        self.nice = self.store.create("NiceTrend test", "evolution", None, [])["id"]
        targets = Path(self._tmp.name) / "targets.json"
        targets.write_text(json.dumps(self.subs), encoding="utf-8")
        self._env = os.environ.get("RESEARCH_UI_SYNC_TARGETS")
        os.environ["RESEARCH_UI_SYNC_TARGETS"] = str(targets)
        self._sid = model_review.NICETREND_SID
        model_review.NICETREND_SID = self.nice
        self.mr = model_review.ModelReview(PROJECT, self.store.root)

    def tearDown(self) -> None:
        model_review.NICETREND_SID = self._sid
        if self._env is None:
            os.environ.pop("RESEARCH_UI_SYNC_TARGETS", None)
        else:
            os.environ["RESEARCH_UI_SYNC_TARGETS"] = self._env
        self._tmp.cleanup()

    def _marks(self, card, offset):
        """A trend pen, an entry K box and a pullback-end point around this card's trigger bar."""
        bars = _complete(card["datasets"]["micro"]["bars"])
        k = next(i for i, b in enumerate(bars) if int(b["time"]) >= int(card["micro"]["trigger_time"]))
        b0, b1 = bars[k - 12 + offset], bars[k]
        box = {"start_time": int(bars[k - 1]["time"]), "end_time": int(b1["time"]),
               "low": min(float(bars[k - 1]["low"]), float(b1["low"])), "high": max(float(bars[k - 1]["high"]), float(b1["high"]))}
        return {"micro": {"tf": card["micro"]["tf"], "dataset_id": card["micro"]["dataset_id"], "main_judgment_time": int(b1["time"]),
                          "ma_segments": [{"id": "pen-a", "period": 20, "start_time": int(b0["time"]), "end_time": int(b1["time"]), "semantic_role": "trend_context", "note": ""},
                                          {"id": "model-x", "period": 10, "start_time": int(b0["time"]), "end_time": int(b1["time"]), "semantic_role": "pullback_end_evidence", "note": ""}],
                          "entry_candles": box, "exit_candles": None}}

    def _nice(self, card_id, ids):
        return self.mr.file(card_id, {"nicetrend": {"card_ids": ids}}, self.store, bind_strategy_context, enrich_sample, _dataset_for_new_sample)

    def test_ratings_and_note_without_bookmark(self) -> None:
        cid = self.first["id"]
        card = self.mr.judge(cid, {"label": "note", "entry_rating": "good", "exit_rating": "not_sure", "note": "形态像", "reasons": []})
        self.assertEqual((card["judgment"]["entry_rating"], card["judgment"]["exit_rating"]), ("good", "not_sure"))
        row = next(c for c in self.mr.list_cards()["cards"] if c["id"] == cid)
        self.assertEqual(row["status"], "noted", "notes / ratings alone do not bookmark (📌 only via Q / a question tag)")
        self.assertEqual(row["entry_rating"], "good")
        card = self.mr.judge(cid, {"label": "question", "reasons": ["Macro headwind"], "note": "形态像"})
        self.assertEqual(card["judgment"]["entry_rating"], "good", "a later save without ratings keeps them")
        self.assertEqual(next(c for c in self.mr.list_cards()["cards"] if c["id"] == cid)["status"], "judged")
        with self.assertRaises(ValueError):
            self.mr.judge(cid, {"label": "note", "entry_rating": "great"})

    def test_no_marks_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self._nice(self.first["id"], [self.first["id"]])
        self.assertEqual(self.store.samples(self.nice), [])

    def test_one_signal_becomes_a_case_with_model_info_and_syncs(self) -> None:
        cid = self.first["id"]
        card = self.mr.card(cid)
        self.mr.judge(cid, {"label": "note", "entry_rating": "good", "exit_rating": "not_good", "note": "第一次回调", "draft_marks": self._marks(card, 0)})
        res = self._nice(cid, [cid])
        case = self.store.samples(self.nice)[0]
        self.assertEqual(res["saved"][0]["sample_id"], case["id"])
        self.assertEqual(case["purpose"], "evolution")
        self.assertEqual(case["evolution_direction"], self.first["direction"])
        self.assertEqual([s["semantic_role"] for s in case["ma_segments"]], ["evolution_trend_ma"], "the model's own pens are not carried")
        self.assertIsNotNone(case["entry_candles"])
        self.assertEqual(len(case["pullback_end_points"]), 1)
        sig = case["model_review"]["signals"][0]
        self.assertEqual((sig["card_id"], sig["entry_rating"], sig["exit_rating"], sig["note"]), (cid, "good", "not_good", "第一次回调"))
        for key in ("model_entry", "model_result", "gates_at_trigger", "signal_ids", "model_version"):
            self.assertIn(key, sig)
        self.assertIn("不作入场特征", case["model_review"]["note"])
        self.assertTrue(res["sync"].get("created"), "the case is synced into the sub-studies like a hand-drawn one")
        self.assertEqual(len(self.store.samples(self.subs["good_k"])), 1)
        row = next(c for c in self.mr.list_cards()["cards"] if c["id"] == cid)
        self.assertEqual(row["nicetrend"], f"{self.nice}/{case['id']}")
        # transferring again updates the same case, nothing duplicated
        res2 = self._nice(cid, [cid])
        self.assertTrue(res2["updated"])
        self.assertEqual(len(self.store.samples(self.nice)), 1)
        case2 = self.store.samples(self.nice)[0]
        self.assertEqual(len(case2["ma_segments"]), 1)
        self.assertEqual(len(case2["model_review"]["signals"]), 1)

    def test_two_signals_of_one_move_go_into_one_case(self) -> None:
        if not self.second:
            self.skipTest("no two signals of one move on disk")
        a, b = self.first["id"], self.second["id"]
        ca, cb = self.mr.card(a), self.mr.card(b)
        self.mr.judge(a, {"label": "note", "entry_rating": "good", "note": "A", "draft_marks": self._marks(ca, 0)})
        self.mr.judge(b, {"label": "note", "entry_rating": "not_good", "note": "B", "draft_marks": self._marks(cb, 2)})
        res = self._nice(b, [a, b])
        cases = self.store.samples(self.nice)
        self.assertEqual(len(cases), 1)
        sigs = cases[0]["model_review"]["signals"]
        self.assertEqual([s["card_id"] for s in sigs], [a, b], "one entry per signal, by time")
        self.assertEqual([s["entry_rating"] for s in sigs], ["good", "not_good"], "each signal keeps its own rating")
        self.assertEqual(res["signals"], 2)
        listed = {c["id"]: c for c in self.mr.list_cards()["cards"]}
        self.assertEqual(listed[a]["nicetrend"], listed[b]["nicetrend"])


if __name__ == "__main__":
    unittest.main()
