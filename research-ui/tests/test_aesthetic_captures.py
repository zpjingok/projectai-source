import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from aesthetic.captures import CaptureStore, RevisionConflict, _validate_annotations
from aesthetic import api, dynamic_roles
from aesthetic.workspace import Workspace
from aesthetic.workspace import _marked_periods, _override_unavailable_reason
from data_adapter import MA_PERIODS
from ma_annotations import validate_ma_segments


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _dataset(count=40, *, dataset_id="tianqin:TEST:1h:v1"):
    rows = []
    for i in range(count):
        close = 100.0 + i / 10
        rows.append({"time": i, "open": close, "high": close + 1,
                     "low": close - 1, "close": close, "is_complete": True,
                     "gap_before": False, "is_gap": False, "conflict": False,
                     "quality_flags": []})
    return {"dataset_id": dataset_id, "contract_id": "tianqin:TEST",
            "timeframe": "1h", "source": "fixture", "source_manifest": {"version": 1},
            "aggregation_policy": {"native": True}, "status": "available", "bars": rows}


class CaptureStorageTests(unittest.TestCase):
    def isolated(self):
        parent = PROJECT_ROOT / "runtime" / "tests" / "aesthetic-captures" / "tmp"
        parent.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="aesthetic-capture-", dir=parent)

    def test_source_freeze_contains_metadata_quality_and_detects_tampering(self):
        with self.isolated() as tmp:
            dataset = _dataset()
            store = CaptureStore(Path(tmp) / "project" / "strategy-research-v2" / "AES-审美复核" / "captures")
            refs = store.freeze_source(dataset)
            dataset["bars"][0]["close"] = -1
            frozen = store.read_source(refs["source_ref"])
            self.assertEqual(frozen["dataset"]["bars"][0]["close"], 100)
            self.assertIn("quality_flags", frozen["dataset"]["bars"][0])
            source_file = store.sources / (refs["source_ref"][4:] + ".json")
            doc = json.loads(source_file.read_text(encoding="utf-8"))
            doc["dataset"]["bars"][0]["close"] = -2
            source_file.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity"):
                store.read_source(refs["source_ref"])

    def test_legacy_batch_sidecar_adds_each_source_without_rewriting_queue(self):
        with self.isolated() as tmp:
            project = Path(tmp) / "project"
            data = _dataset()
            queue_root = project / "strategy-research-v2" / "AES-审美复核" / "queues"
            queue_root.mkdir(parents=True)
            day, batch = "2026-01-02", 1
            items = [{"id": f"candidate-{i}", "contract_id": "tianqin:TEST", "timeframe": "1h",
                      "dataset_id": data["dataset_id"], "time": 20 + i, "index": 20 + i,
                      "direction": "long", "s_period": 10, "features": {"s_present": 1},
                      "queue_source": "random"} for i in range(2)]
            path = queue_root / f"{day}.json"
            original = json.dumps({"schema": "aesthetic-queue/v2", "date": day,
                                   "batch": batch, "items": items}, ensure_ascii=False)
            path.write_text(original, encoding="utf-8")
            ws = Workspace(project, lambda *_: data, lambda: [])
            first = ws.resolve_queue_source(day, batch, items[0]["id"])[2]
            second = ws.resolve_queue_source(day, batch, items[1]["id"])[2]
            self.assertEqual(first["provenance_status"], "legacy_refrozen")
            self.assertEqual(second["provenance_status"], "legacy_refrozen")
            self.assertEqual(first["source_ref"], second["source_ref"])
            self.assertEqual(second["original_dataset_id"], data["dataset_id"])
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_new_queue_source_version_must_match_before_snapshot_binding(self):
        with self.isolated() as tmp:
            dataset = _dataset(dataset_id="tianqin:TEST:1h:new")
            ws = Workspace(Path(tmp) / "project", lambda *_: dataset, lambda: [])
            queue = {"date": "2026-01-02", "batch": 1, "items": [{
                "id": "candidate", "contract_id": "tianqin:TEST", "timeframe": "1h",
                "dataset_id": "tianqin:TEST:1h:old", "time": 25, "direction": "long"}]}
            with self.assertRaisesRegex(ValueError, "source version changed"):
                ws._freeze_queue_sources(queue)
            queue["items"][0]["dataset_id"] = dataset["dataset_id"]
            frozen = ws._freeze_queue_sources(queue)
            self.assertTrue(frozen["items"][0]["source_ref"].startswith("src_"))
            source = ws.captures.read_source(frozen["items"][0]["source_ref"])
            self.assertEqual(len(source["dataset"]["bars"]), len(dataset["bars"]))

    def test_exact_batch_item_capture_detail_uses_dynamic_roles_and_nine_line_config(self):
        with self.isolated() as tmp:
            project = Path(tmp) / "project"
            dataset = _dataset()
            for i, row in enumerate(dataset["bars"]):
                row["ma25"] = (sum(x["close"] for x in dataset["bars"][max(0, i - 24):i + 1]) / 25
                               if i >= 24 else None)
            root = project / "strategy-research-v2" / "AES-审美复核" / "queues"
            root.mkdir(parents=True)
            day = "2026-01-02"
            base = {"contract_id": "tianqin:TEST", "timeframe": "1h", "dataset_id": dataset["dataset_id"],
                    "time": 25, "index": 25, "direction": "long", "s_period": 10,
                    "features": {"s_present": 1}, "queue_source": "random",
                    "k_template_version": "frozen-templates-v1",
                    "k_match": {"kind": "shape_similarity", "similarity": 0.73, "bars": 3,
                                "template_id": "template-old", "template_version": "frozen-templates-v1",
                                "start_time": 23, "end_time": 25},
                    "k_similarity": 0.73, "k_status": "matched", "k_match_reason": None}
            for batch, item_id, time in ((1, "first", 20), (2, "second", 25)):
                item = {**base, "id": item_id, "time": time, "index": time}
                path = root / (f"{day}.json" if batch == 1 else f"{day}.b{batch:02d}.json")
                path.write_text(json.dumps({"schema": "aesthetic-queue/v2", "date": day,
                                            "batch": batch, "items": [item]}), encoding="utf-8")
            ws = Workspace(project, lambda *_: dataset, lambda: [])
            batch_view = api.handle_get(ws, ["queue"], {"date": [day], "batch": ["2"]})
            self.assertEqual((batch_view["batch"], batch_view["items"][0]["id"]), (2, "second"))
            current_bundle = {"version": "current-k-v2", "templates": [{
                "k": 1, "template_id": "current-one-k", "source_event_id": "other-contract:1",
                "contract_id": "DCE.i2609", "direction": "long",
                "vector": [[0, 0.5, 0.5, 0, 0, 0, 0]], "start_time": -2, "end_time": -2}]}
            with patch("aesthetic.k_evidence.templates_for", return_value=current_bundle):
                item_view = api.handle_get(ws, ["item", "second"], {"date": [day], "batch": ["2"]})
            self.assertEqual(item_view["source_ref"], ws.resolve_queue_source(day, 2, "second")[2]["source_ref"])
            self.assertEqual(item_view["k_match"]["template_id"], "template-old")
            self.assertEqual(item_view["current_diagnostic"]["provenance"], "current")
            self.assertEqual(item_view["current_diagnostic"]["frozen_template_version"], "frozen-templates-v1")
            self.assertEqual(item_view["current_diagnostic"]["k_match"]["template_id"], "current-one-k")
            self.assertEqual(item_view["current_diagnostic"]["k_match"]["bars"], 1)
            self.assertEqual((item_view["current_diagnostic"]["k_match"]["start_time"],
                              item_view["current_diagnostic"]["k_match"]["end_time"]), (25, 25))
            self.assertEqual(item_view["item"]["k_match"]["template_id"], "template-old")
            self.assertEqual(item_view["item"]["machine_annotations"]["k_match"]["template_id"], "template-old")
            self.assertEqual(item_view["item"]["k_provenance"]["source"], "frozen_queue")
            self.assertNotIn("25", item_view["ma"])
            self.assertEqual(item_view["item"]["roles"]["s_period"], 10)
            self.assertEqual(item_view["item"]["machine_annotations"]["ma_segments"][0]["semantic_role"], "pullback_end_evidence")
            self.assertEqual(len(item_view["interpretations"]), 1)
            self.assertEqual(item_view["interpretations"][0]["interpretation_id"], "dynamic-ma-roles/v1")
            created = api.handle_post(ws, ["captures"], {"date": day, "batch": 2, "candidate_id": "second",
                                                        "interpretation_id": "dynamic-ma-roles/v1"})
            detail = api.handle_get(ws, ["captures", created["capture_ref"]], {})
            self.assertEqual(detail["source_ref"], item_view["source_ref"])
            self.assertEqual(detail["dataset"]["bars"][-1]["time"], 25)
            self.assertTrue(all(row["time"] <= 25 for row in detail["dataset"]["bars"]))
            self.assertNotIn(25, [row["period"] for row in detail["ma_config"]["mas"]])
            self.assertEqual(detail["interpretation_id"], "dynamic-ma-roles/v1")
            self.assertEqual(len(detail["interpretations"]), 1)
            self.assertEqual(detail["k_match"]["template_id"], "template-old")
            self.assertEqual(detail["k_provenance"]["source"], "frozen_queue")

    def test_capture_feedback_is_idempotent_revisioned_and_cutoff_safe(self):
        with self.isolated() as tmp:
            project = Path(tmp) / "project"
            dataset = _dataset()
            ws = Workspace(project, lambda *_: dataset, lambda: [])
            refs = ws.captures.freeze_source(dataset)
            item = {"id": "candidate-one", "time": 25, "direction": "long"}
            interpretation = {"id": "interp-a", "interpretation_id": "interp-a",
                              "annotations": {"direction": "long", "ma_segments": []},
                              "ma_points": [{"period": 25, "points": [{"time": 25, "value": 102.5}]}]}
            config = {"mas": [{"period": 25, "color": "#7950F2", "width": 2}]}
            created = ws.captures.create(day="2026-01-02", batch=1, item=item, source=refs,
                                         interpretation_id="interp-a", interpretations=[interpretation],
                                         ma_config=config, position=0)
            capture_ref = created["capture_ref"]
            annotations = {"direction": "long", "ma_config": config, "main_judgment_time": 25,
                           "context": {"start_time": 10, "end_time": 20, "low": 99, "high": 104}}
            body = {"request_id": "request-1", "expected_revision": 0, "annotations": annotations,
                    "pattern_fit": "match", "explanation_fit": "uncertain", "timing": "on_time", "note": ""}
            first = ws.captures.feedback(capture_ref, body, dataset)
            again = ws.captures.feedback(capture_ref, body, dataset)
            self.assertEqual(first["review_event_id"], again["review_event_id"])
            self.assertEqual(len(ws.captures.feedback_events(capture_ref)), 1)
            self.assertTrue(first["return_url"].startswith("/aesthetic.html?"))
            stale = {**body, "request_id": "request-stale"}
            with self.assertRaises(RevisionConflict):
                ws.captures.feedback(capture_ref, stale, dataset)
            future = {**body, "request_id": "request-future", "expected_revision": 1,
                      "annotations": {**annotations, "context": {"start_time": 10, "end_time": 30, "low": 99, "high": 104}}}
            with self.assertRaisesRegex(ValueError, "after decision_time"):
                ws.captures.feedback(capture_ref, future, dataset)
            self.assertEqual(len(ws.captures.feedback_events(capture_ref)), 1)
            self.assertFalse((ws.root / "labels.jsonl").exists())
            self.assertEqual(ws.captures.read_source(refs["source_ref"])["dataset"], dataset)

    def test_two_simultaneous_feedback_posts_cannot_share_one_revision(self):
        with self.isolated() as tmp:
            dataset = _dataset()
            store = CaptureStore(Path(tmp) / "captures")
            refs = store.freeze_source(dataset)
            capture = store.create(day="2026-01-02", batch=1,
                                   item={"id": "candidate", "time": 25, "direction": "short"},
                                   source=refs, interpretation_id=None, interpretations=[],
                                   ma_config={"mas": []}, position=0)
            def post(request_id):
                return store.feedback(capture["capture_ref"], {
                    "request_id": request_id, "expected_revision": 0,
                    "annotations": {"direction": "short", "ma_config": {"mas": []}},
                    "pattern_fit": "uncertain", "explanation_fit": None, "timing": None, "note": ""}, dataset)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(post, f"request-{i}") for i in range(2)]
                results = []
                for future in futures:
                    try:
                        results.append(future.result())
                    except RevisionConflict as exc:
                        results.append(exc)
            self.assertEqual(sum(isinstance(x, RevisionConflict) for x in results), 1)
            self.assertEqual(len(store.feedback_events(capture["capture_ref"])), 1)

    def test_ma25_is_removed_and_full_standard_ladder_remains(self):
        self.assertEqual(MA_PERIODS, [3, 5, 10, 20, 35, 50, 60, 120, 168])
        self.assertEqual(len(dynamic_roles.standard_display_ma_config()["mas"]), 9)
        # Legacy annotation validation remains readable; new AES display is the nine-line catalog.
        validate_ma_segments([{"id": "ma25", "period": 25, "start_time": 10,
                               "end_time": 25, "semantic_role": "trend_context"}],
                             purpose="entry", research_object="ma")

    def test_dynamic_roles_are_causal_and_explicit_unsupported_s_never_falls_back(self):
        rows = _dataset(70)["bars"]
        candidate = {"id": "c", "time": 35, "direction": "long", "s_period": 10, "cross_period": 5}
        before = dynamic_roles.roles_for(candidate, rows)
        changed_future = [dict(x) for x in rows]
        for row in changed_future[36:]:
            row["close"] = row["open"] = row["high"] = row["low"] = 1e8
        after = dynamic_roles.roles_for(candidate, changed_future)
        self.assertEqual(before, after)
        self.assertEqual(_marked_periods({"ma_segments": [{"period": 60, "semantic_role": "pullback_end_evidence"}]}),
                         ([], "unsupported_marked_s"))

    def test_future_manual_s_or_k_annotation_is_unavailable_for_training(self):
        rows = _dataset(30)["bars"]
        annotations = {"main_judgment_time": 20,
                       "ma_segments": [{"period": 10, "semantic_role": "pullback_end_evidence",
                                        "start_time": 10, "end_time": 21}],
                       "entry_candles": {"start_time": 18, "end_time": 22}}
        self.assertEqual(_override_unavailable_reason(annotations, 20, rows), "future_annotation")

    def test_capture_feedback_projects_labels_idempotently_and_undo_does_not_resurrect(self):
        with self.isolated() as tmp:
            project = Path(tmp) / "project"
            dataset = _dataset()
            day = "2026-01-02"
            queue_root = project / "strategy-research-v2" / "AES-审美复核" / "queues"
            queue_root.mkdir(parents=True)
            item = {"id": "candidate-one", "contract_id": dataset["contract_id"],
                    "timeframe": dataset["timeframe"], "dataset_id": dataset["dataset_id"],
                    "time": 25, "index": 25, "direction": "long", "s_period": 10,
                    "cross_period": 5, "features": {"s_present": 1}, "queue_source": "random"}
            ws = Workspace(project, lambda *_: dataset, lambda: [])
            refs = ws.captures.freeze_source(dataset)
            item.update(refs)
            (queue_root / f"{day}.json").write_text(json.dumps({"schema": "aesthetic-queue/v2",
                "date": day, "batch": 1, "items": [item]}), encoding="utf-8")
            capture = ws.create_capture({"date": day, "batch": 1, "candidate_id": item["id"]})
            annotations = {"direction": "long", "ma_config": capture["display_ma_config"],
                           "main_judgment_time": 25, "entry_time": 25}
            body = {"request_id": "feedback-one", "expected_revision": 0, "annotations": annotations,
                    "pattern_fit": "match", "explanation_fit": "uncertain", "timing": "on_time", "note": "shape"}
            first = ws.save_capture_feedback(capture["capture_ref"], body)
            again = ws.save_capture_feedback(capture["capture_ref"], body)
            self.assertEqual(first["label_sync"], "synced")
            self.assertEqual(again["label_sync"], "already_synced")
            self.assertEqual(first["review_event_id"], again["review_event_id"])
            self.assertEqual(len(ws.labels.events()), 1)
            event = ws.labels.current()[item["id"]]
            self.assertEqual(event["label"], "like")
            self.assertEqual(event["external_event_id"], first["review_event_id"])
            self.assertEqual(event["candidate"]["training_override"]["revision"], 1)
            ws.labels.undo()
            replay = ws.save_capture_feedback(capture["capture_ref"], body)
            self.assertEqual(replay["label_sync"], "already_synced")
            self.assertNotIn(item["id"], ws.labels.current())


if __name__ == "__main__":
    unittest.main()
