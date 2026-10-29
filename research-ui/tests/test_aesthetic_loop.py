import json
import random
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from datetime import date as Date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
_TEST_TMP = Path(__file__).resolve().parents[2] / "runtime" / "tests" / "aesthetic-loop-tmp"
_TEST_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TEST_TMP)
from aesthetic import api, scorer, workspace
from aesthetic.features import FEATURE_NAMES, compute as feature_compute
from aesthetic.labels import LabelLog
from aesthetic.workspace import Workspace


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

    def test_out_of_order_capture_projection_uses_source_time_not_sync_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = LabelLog(Path(tmp) / "labels.jsonl")
            candidate = cand(1)
            later = log.add(candidate, "like", external_event_id="review-B",
                            source_created_at="2026-10-24T02:00:00+00:00")
            older = log.add(candidate, "dislike", reason="其他", external_event_id="review-A",
                            source_created_at="2026-10-24T01:00:00+00:00")
            self.assertEqual(older["action"], "projection_superseded")
            self.assertEqual(log.current()["c1"]["event_id"], later["event_id"])
            retry = log.add(candidate, "dislike", reason="其他", external_event_id="review-A",
                            source_created_at="2026-10-24T01:00:00+00:00")
            self.assertEqual(retry["event_id"], older["event_id"])
            self.assertEqual(log.current()["c1"]["label"], "like")

        with tempfile.TemporaryDirectory() as tmp:
            log = LabelLog(Path(tmp) / "labels.jsonl")
            candidate = cand(1)
            first = log.add(candidate, "dislike", reason="其他", external_event_id="review-A",
                            source_created_at="2026-10-24T01:00:00+00:00")
            second = log.add(candidate, "like", external_event_id="review-B",
                             source_created_at="2026-10-24T02:00:00+00:00")
            self.assertEqual(log.current()["c1"]["event_id"], second["event_id"])
            self.assertNotEqual(first["event_id"], second["event_id"])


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

    def test_evaluation_metrics_computed_and_generalization(self):
        rnd = random.Random(1)
        labels = []
        for i in range(25):
            labels.append({"candidate": cand(i, s_present=1.0, trend_count=rnd.random()), "label": "like"})
            labels.append({"candidate": cand(100 + i, trend_count=rnd.random()), "label": "dislike"})
        ev = scorer.evaluate(labels)
        self.assertEqual(ev["status"], "ready")
        self.assertEqual(ev["n_eval"], 50)
        self.assertGreater(ev["accuracy"], 0.8)
        self.assertGreater(ev["like_recall"], 0.8)
        self.assertGreater(ev["dislike_recall"], 0.8)


def _spaced(n):
    rows = []
    for i in range(n):
        row = cand(i)
        row["index"] = i * 21
        row["time"] = row["index"]
        rows.append(row)
    return rows


def _clone(row):
    return {**row, "features": dict(row["features"])}


def _install(ws, candidates, training=None):
    training = list(training or [])
    ws.seeds = lambda: {"seeds": []}
    ws.training_labels = lambda seeds: [{"candidate": _clone(x["candidate"]), "label": x["label"]} for x in training]
    ws.train = lambda seeds: {"kind": "prior", "label_version": "test", "n_like": 0, "n_dislike": 0}
    ws.pool = lambda *, today: {"built_at": "t", "candidates": [_clone(c) for c in candidates]}


def _ws(tmp):
    root = Path(tmp)
    return Workspace(root, lambda cid, tf: {"bars": []}, lambda: [],
                     research_root=root / "research", state_root=root / "state", freeze_sources=False)


@contextmanager
def _quota(**values):
    old = dict(workspace.QUOTA)
    workspace.QUOTA = values
    try:
        yield
    finally:
        workspace.QUOTA = old


def _label_all(ws, day, items, batch):
    for item in items:
        ws.labels.add(item, "like", queue_date=day, queue_source=item.get("queue_source"), queue_batch=batch)


class QueueBatches(unittest.TestCase):
    def test_quota_totals_one_hundred(self):
        self.assertEqual(workspace.QUOTA, {"top_score": 55, "similar": 25, "drawing": 10, "random": 5, "explore": 5})
        self.assertEqual(sum(workspace.QUOTA.values()), 100)

    def test_feature_vector_cache_reuses_values_and_misses_on_source_time_direction_or_s_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = []
            for i in range(80):
                close = 100.0 + i * 0.1
                rows.append({"time": i, "open": close, "high": close + 1, "low": close - 1,
                             "close": close, "is_complete": True, "gap_before": False,
                             "is_gap": False, "conflict": False, "quality_flags": []})
            dataset = {"dataset_id": "test:cache-v1", "contract_id": "test:X", "timeframe": "30m", "bars": rows}
            root = Path(tmp)
            ws = Workspace(root, lambda *_: dataset, lambda: [],
                           research_root=root / "research", state_root=root / "runtime" / "state" / "aesthetic")
            candidate = {"id": "cache-candidate", "contract_id": "test:X", "timeframe": "30m",
                         "dataset_id": dataset["dataset_id"], "time": 55, "direction": "long",
                         "s_period": 10, "features": {}}
            entry = {"candidate": candidate, "label": "like"}
            with patch("aesthetic.workspace.compute", wraps=feature_compute) as compute_mock:
                first = ws._refresh([entry])
                self.assertEqual(compute_mock.call_count, 1)
                second = ws._refresh([entry])
                self.assertEqual(compute_mock.call_count, 1)
                self.assertEqual(first[0]["candidate"]["features"], second[0]["candidate"]["features"])
                for changed in ({**candidate, "time": 56}, {**candidate, "direction": "short"},
                                {**candidate, "s_period": 5}):
                    ws._refresh([{**entry, "candidate": changed}])
                self.assertEqual(compute_mock.call_count, 4)
                dataset["dataset_id"] = "test:cache-v2"
                dataset["bars"][55]["close"] += 4
                dataset["bars"][55]["open"] = dataset["bars"][55]["close"]
                ws._refresh([entry])
                self.assertEqual(compute_mock.call_count, 5)
            cache_path = ws.state / "feature-cache-v4.json"
            cache_doc = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(cache_doc["schema"], "aesthetic-feature-cache/v4")
            self.assertTrue(cache_doc["vectors"])
            self.assertTrue(all(len(vector) == len(FEATURE_NAMES) for vector in cache_doc["vectors"].values()))

    def test_same_seed_repeats_and_next_batch_stays_apart(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            first, second = _ws(tmp), _ws(tmp2)
            pool = _spaced(160)
            _install(first, pool)
            _install(second, pool)
            day = "2026-01-02"
            one = first._build_queue(day, 1, [])
            again = second._build_queue(day, 1, [])
            self.assertEqual([i["id"] for i in one["items"]], [i["id"] for i in again["items"]])
            self.assertGreaterEqual(len(one["items"]), 20)
            nxt = first._build_queue(day, 2, one["items"])
            self.assertTrue(nxt["items"])
            self.assertEqual(nxt["batch"], 2)
            taken = {i["id"] for i in one["items"]}
            self.assertTrue(taken.isdisjoint(i["id"] for i in nxt["items"]))
            for older in one["items"]:
                for newer in nxt["items"]:
                    self.assertGreater(abs(older["index"] - newer["index"]), 10)

    def test_legacy_file_is_batch_one_and_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(tmp)
            day = Date.today().isoformat()
            folder = ws.root / "queues"
            folder.mkdir(parents=True)
            raw = json.dumps({"schema": "aesthetic-queue/v2", "date": day, "items": [{
                "id": "legacy", "contract_id": "t:X", "timeframe": "30m", "time": 1, "index": 1,
                "direction": "long", "s_period": 10, "features": {"s_present": 0}, "queue_source": "random"}]},
                ensure_ascii=False)
            path = folder / f"{day}.json"
            path.write_text(raw, encoding="utf-8")
            ws.train = lambda seeds: (_ for _ in ()).throw(AssertionError("existing queue must not retrain"))
            view = ws.view(day)
            self.assertEqual((view["batch"], view["total"], view["done"], view["can_extend"]), (1, 1, 0, False))
            self.assertEqual(path.read_text(encoding="utf-8"), raw)
            self.assertFalse(any(folder.glob(f"{day}.b*.json")))

    def test_unfinished_batch_blocks_the_next_one(self):
        with tempfile.TemporaryDirectory() as tmp, _quota(random=2, drawing=0, boundary=0, similar=0):
            ws = _ws(tmp)
            _install(ws, _spaced(6))
            day = Date.today().isoformat()
            opened = api.handle_get(ws, ["queue"], {})
            self.assertEqual(opened["batch"], 1)
            self.assertEqual(opened["total"], 2)
            self.assertFalse(opened["can_extend"])
            self.assertNotIn("score", opened["items"][0])
            self.assertNotIn("queue_source", opened["items"][0])
            blocked = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertEqual(blocked, {"created": False, "reason": "unfinished", "queue": api.handle_get(ws, ["queue"], {})})
            self.assertFalse((ws.root / "queues" / f"{day}.b02.json").exists())

    def test_finished_batch_extends_and_undo_returns_to_it(self):
        with tempfile.TemporaryDirectory() as tmp, _quota(random=2, drawing=0, boundary=0, similar=0):
            ws = _ws(tmp)
            _install(ws, _spaced(8))
            day = Date.today().isoformat()
            first = api.handle_get(ws, ["queue"], {})
            saved = api.handle_post(ws, ["labels"], {"date": day, "id": first["items"][0]["id"], "label": "like"})
            self.assertEqual(saved["status"]["batch"], 1)
            self.assertEqual(ws.labels.events()[-1]["queue_batch"], 1)
            self.assertFalse(saved["status"]["can_extend"])
            api.handle_post(ws, ["labels"], {"date": day, "id": first["items"][1]["id"], "label": "like"})
            ready = api.handle_get(ws, ["queue"], {})
            self.assertTrue(ready["can_extend"])
            self.assertEqual(ready["extend_size"], 2)
            created = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertTrue(created["created"])
            self.assertEqual(created["queue"]["batch"], 2)
            self.assertEqual(created["queue"]["done"], 0)
            self.assertEqual(created["queue"]["today_done"], 2)
            self.assertEqual(created["queue"]["today_total"], 4)
            self.assertTrue((ws.root / "queues" / f"{day}.b02.json").is_file())
            batches = ws.list_batches(day)
            for older in batches[0]["items"]:
                for newer in batches[1]["items"]:
                    self.assertGreater(abs(older["index"] - newer["index"]), 10)
            again = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertEqual(again["reason"], "unfinished")
            self.assertFalse((ws.root / "queues" / f"{day}.b03.json").exists())
            undone = api.handle_post(ws, ["undo"], {})
            back = api.handle_get(ws, ["queue"], {})
            self.assertEqual(back["batch"], 1)
            self.assertEqual(back["done"], 1)
            self.assertIn(undone["undone"], [i["id"] for i in back["items"]])
            self.assertFalse(back["can_extend"])
            api.handle_post(ws, ["labels"], {"date": day, "id": undone["undone"], "label": "like"})
            resumed = api.handle_get(ws, ["queue"], {})
            self.assertEqual(resumed["batch"], 2)
            self.assertEqual(resumed["done"], 0)

    def test_short_batch_and_empty_followup_do_not_open_another(self):
        with tempfile.TemporaryDirectory() as tmp, _quota(random=2, drawing=0, boundary=0, similar=0):
            ws = _ws(tmp)
            _install(ws, _spaced(1))
            day = Date.today().isoformat()
            opened = api.handle_get(ws, ["queue"], {})
            self.assertEqual(opened["total"], 1)
            api.handle_post(ws, ["labels"], {"date": day, "id": opened["items"][0]["id"], "label": "like"})
            denied = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertEqual(denied["reason"], "no_more")
            self.assertTrue(denied["queue"]["no_more"])
            self.assertFalse((ws.root / "queues" / f"{day}.exhausted.json").exists())

        with tempfile.TemporaryDirectory() as tmp, _quota(random=1, drawing=0, boundary=0, similar=0):
            ws = _ws(tmp)
            _install(ws, _spaced(1))
            day = Date.today().isoformat()
            opened = api.handle_get(ws, ["queue"], {})
            api.handle_post(ws, ["labels"], {"date": day, "id": opened["items"][0]["id"], "label": "like"})
            denied = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertEqual(denied["reason"], "no_more")
            self.assertTrue((ws.root / "queues" / f"{day}.exhausted.json").is_file())
            self.assertFalse((ws.root / "queues" / f"{day}.b02.json").exists())
            self.assertFalse(api.handle_get(ws, ["queue"], {})["can_extend"])
            api.handle_post(ws, ["undo"], {})
            api.handle_post(ws, ["labels"], {"date": day, "id": opened["items"][0]["id"], "label": "like"})
            self.assertFalse(api.handle_get(ws, ["queue"], {})["can_extend"])
            api.handle_post(ws, ["undo"], {})
            api.handle_post(ws, ["labels"], {"date": day, "id": opened["items"][0]["id"], "label": "dislike", "reason": "其他"})
            self.assertTrue(api.handle_get(ws, ["queue"], {})["can_extend"])
            retry = api.handle_post(ws, ["queue", "next"], {"date": day})
            self.assertFalse(retry["created"])
            self.assertTrue(retry["queue"]["no_more"])

    def test_only_today_can_extend_and_a_missing_day_is_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(tmp)
            past = api.handle_post(ws, ["queue", "next"], {"date": "2020-01-01"})
            self.assertEqual(past, {"created": False, "reason": "not_today"})
            self.assertFalse((ws.root / "queues").exists())
            missing = ws.extend(Date.today().isoformat())
            self.assertEqual(missing, {"created": False, "reason": "missing"})
            self.assertFalse((ws.root / "queues").exists())
            with self.assertRaises(ValueError):
                ws.extend("../2026-01-01")
            with self.assertRaises(ValueError):
                ws.list_batches("2026/01/01")

    def test_two_extensions_create_one_batch(self):
        with tempfile.TemporaryDirectory() as tmp, _quota(random=2, drawing=0, boundary=0, similar=0):
            ws = _ws(tmp)
            _install(ws, _spaced(8))
            day = Date.today().isoformat()
            first = ws.queue(day)
            _label_all(ws, day, first["items"], 1)
            results = []

            def run():
                results.append(ws.extend(day))

            threads = [threading.Thread(target=run) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(sorted(result["created"] for result in results), [False, True])
            self.assertEqual(len(list((ws.root / "queues").glob(f"{day}.b*.json"))), 1)
            self.assertEqual(ws.list_batches(day)[1]["batch"], 2)


if __name__ == "__main__":
    unittest.main()
