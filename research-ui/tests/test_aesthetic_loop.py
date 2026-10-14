import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from aesthetic import scorer
from aesthetic.features import FEATURE_NAMES
from aesthetic.labels import LabelLog


def cand(i, tf="30m", **over):
    f = {k: 0.0 for k in FEATURE_NAMES}
    f.update(over)
    return {"id": f"c{i}", "contract_id": "test:X", "timeframe": tf, "time": i, "index": i,
            "direction": "long", "s_period": 10, "features": f}


class Labels(unittest.TestCase):
    def test_undo_withdraws_latest_and_restores_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = LabelLog(Path(tmp) / "labels.jsonl")
            log.add(cand(1), "like")
            log.add(cand(1), "dislike", reason="调整太深")
            self.assertEqual(log.current()["c1"]["label"], "dislike")
            log.undo()
            self.assertEqual(log.current()["c1"]["label"], "like")
            log.undo()
            self.assertEqual(log.current(), {})
            self.assertIsNone(log.undo())
            self.assertEqual(len(log.events()), 4)

    def test_dislike_requires_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = LabelLog(Path(tmp) / "labels.jsonl")
            with self.assertRaises(ValueError):
                log.add(cand(1), "dislike")
            with self.assertRaises(ValueError):
                log.add(cand(1), "like", reason="调整太深")


class Scorer(unittest.TestCase):
    def test_prior_until_enough_labels_then_learns_separating_feature(self):
        rnd = random.Random(1)
        labels = []
        for i in range(4):
            labels.append({"candidate": cand(i, s_present=1.0), "label": "like"})
            labels.append({"candidate": cand(100 + i), "label": "dislike"})
        self.assertEqual(scorer.train(labels)["kind"], "prior")
        for i in range(4, 30):
            labels.append({"candidate": cand(i, s_present=1.0, trend_count=rnd.random()), "label": "like"})
            labels.append({"candidate": cand(100 + i, trend_count=rnd.random()), "label": "dislike"})
        labels.append({"candidate": cand(500, s_present=1.0), "label": "unsure"})
        model = scorer.train(labels)
        self.assertEqual(model["kind"], "logistic")
        self.assertEqual((model["n_like"], model["n_dislike"]), (30, 30))
        self.assertGreater(scorer.score(model, cand(900, s_present=1.0)), 0.8)
        self.assertLess(scorer.score(model, cand(901)), 0.2)
        self.assertEqual(scorer.explain(model, 1)[0]["feature"], "s_present")
        self.assertEqual(model["by_level"]["30m"], {"like": 30, "dislike": 30})

    def test_level_does_not_change_score(self):
        labels = []
        for i in range(10):
            labels.append({"candidate": cand(i, tf="1d", s_present=1.0), "label": "like"})
            labels.append({"candidate": cand(100 + i, tf="1m"), "label": "dislike"})
        model = scorer.train(labels)
        self.assertEqual(model["kind"], "logistic")
        same = cand(900, s_present=1.0)
        self.assertEqual(scorer.score(model, {**same, "timeframe": "1m"}),
                         scorer.score(model, {**same, "timeframe": "1mo"}))


if __name__ == "__main__":
    unittest.main()
