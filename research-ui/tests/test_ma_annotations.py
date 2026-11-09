import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from ma_annotations import enrich_ma_segments, validate_ma_segments
from research_metadata import observed_changes
from schema import normalize_sample, validate_structure
from server import enrich_sample
from store import Store


def make_rows():
    return [
        {"time": i, "source_time": f"2026-01-0{i+1}T00:00:00+08:00", "open": 9+i, "high": 11+i,
         "low": 8+i, "close": 10+i, "is_complete": True,
         "gap_before": 2 if i == 4 else False}
        for i in range(7)
    ]


def make_payload(rows, segment=None):
    return {
        "contract_id": "test:DEMO", "timeframe": "1d", "dataset_id": "test:DEMO:1d:brush-v1",
        "direction": "long", "category": "pending", "ma_config": {"mas": [{"period": 3, "color": "#000000", "width": 2}]},
        "research_object": "ma", "purpose": "entry", "focus_ma_periods": [],
        "ma_segments": [segment or {"id": "brush-1", "period": 3, "start_time": 3, "end_time": 6, "note": "观察回踩"}],
        "dataset_snapshot": {"dataset_id": "test:DEMO:1d:brush-v1", "contract_id": "test:DEMO", "timeframe": "1d", "bars": rows},
    }


class MaAnnotationTests(unittest.TestCase):
    def test_trusted_enrichment_rebuilds_client_derived_fields(self):
        rows = make_rows()
        raw = make_payload(rows)
        raw["ma_segments"][0].update({"display_points": [{"time": 3, "value": 999999}],
                                      "research_points": [{"time": 3, "value": -999}],
                                      "calculation": {"research": "forged"}, "quality": {"status": "perfect"}})
        enriched = enrich_sample(raw, {"dataset_id": raw["dataset_id"], "contract_id": raw["contract_id"],
                                       "timeframe": raw["timeframe"], "bars": rows})
        seg = enriched["ma_segments"][0]
        self.assertEqual(seg["display_points"][0], {"time": 3, "value": 12.0, "gap_before": False})
        self.assertEqual(seg["calculation"]["display"], "close_sma_display_v1")
        self.assertEqual(seg["research_points"][0]["value"], 12.0)
        self.assertNotEqual(seg["display_points"][0]["value"], 999999)

    def test_gap_keeps_display_path_but_resets_strict_research_values(self):
        seg = enrich_ma_segments([{"id": "a", "period": 3, "start_time": 3, "end_time": 6, "note": ""}],
                                 make_rows(), purpose="entry", research_object="ma")[0]
        self.assertEqual(seg["display_points"][1]["value"], 13.0)
        self.assertTrue(seg["display_points"][1]["gap_before"])
        self.assertIsNone(seg["research_points"][1]["value"])
        self.assertIsNone(seg["research_points"][2]["value"])
        self.assertIn("gap_before", seg["quality"]["research_explanation"])
        self.assertEqual(seg["quality"]["display_research_differing_points"], 2)

    def test_same_period_segments_match_independent_calculations_and_ignore_future_rows(self):
        rows = make_rows()
        brushes = [
            {"id": "early", "period": 3, "start_time": 3, "end_time": 4, "note": "early"},
            {"id": "late", "period": 3, "start_time": 5, "end_time": 6, "note": "late"},
        ]
        cached = enrich_ma_segments(brushes, rows, purpose="entry", research_object="ma")
        independent = [enrich_ma_segments([brush], rows, purpose="entry", research_object="ma")[0] for brush in brushes]
        self.assertEqual(cached, independent)

        future_extended_rows = rows + [{"time": 7, "source_time": "future", "open": 900, "high": 901,
                                        "low": 899, "close": 900, "is_complete": True, "gap_before": False}]
        with_future = enrich_ma_segments(brushes, future_extended_rows, purpose="entry", research_object="ma")
        self.assertEqual(cached, with_future)

    def test_invalid_bars_and_forbidden_scope_are_rejected(self):
        rows = make_rows()
        rows[5]["is_complete"] = False
        with self.assertRaisesRegex(ValueError, "incomplete selected bar"):
            enrich_ma_segments([{"id": "a", "period": 3, "start_time": 3, "end_time": 6}], rows,
                               purpose="entry", research_object="ma")
        with self.assertRaisesRegex(ValueError, "only available"):
            enrich_ma_segments([{"id": "a", "period": 3, "start_time": 3, "end_time": 6}], make_rows(),
                               purpose="entry", research_object="candles")
        with self.assertRaisesRegex(ValueError, "only available"):
            enrich_ma_segments([{"id": "a", "period": 3, "start_time": 3, "end_time": 6}], make_rows(),
                               purpose="evolution", research_object=None)

    def test_semantic_roles_are_explicit_and_legacy_missing_role_stays_unclassified(self):
        legacy = enrich_ma_segments([{"id": "legacy", "period": 3, "start_time": 3, "end_time": 4}],
                                    make_rows(), purpose="entry", research_object="ma")[0]
        self.assertNotIn("semantic_role", legacy)
        validate_structure({"contract_id": "x", "timeframe": "1d", "dataset_id": "d", "direction": "long",
                            "category": "pending", "ma_config": [], "purpose": "exit", "research_object": "ma",
                            "ma_segments": [{"id": "old", "period": 3, "start_time": 3, "end_time": 4}]})
        with self.assertRaisesRegex(ValueError, "only available for entry MA"):
            enrich_ma_segments([{"id": "classified", "period": 3, "start_time": 3, "end_time": 4,
                                "semantic_role": "trend_context"}], make_rows(), purpose="exit", research_object="ma")
        with self.assertRaisesRegex(ValueError, "semantic_role"):
            enrich_ma_segments([{"id": "bad", "period": 3, "start_time": 3, "end_time": 4,
                                "semantic_role": "entry_signal"}], make_rows(), purpose="entry", research_object="ma")

    def test_mixed_semantic_roles_keep_each_segment_id_period_and_order(self):
        rows = [
            {"time": index, "open": 100 + index, "high": 102 + index, "low": 99 + index,
             "close": 101 + index, "is_complete": True, "gap_before": False}
            for index in range(180)
        ]
        segments = [
            {"id": "trend-120", "period": 120, "start_time": 170, "end_time": 171,
             "semantic_role": "trend_context"},
            {"id": "trend-168", "period": 168, "start_time": 170, "end_time": 171,
             "semantic_role": "trend_context"},
            {"id": "pullback-3", "period": 3, "start_time": 172, "end_time": 173,
             "semantic_role": "pullback_end_evidence"},
            {"id": "pullback-50", "period": 50, "start_time": 172, "end_time": 173,
             "semantic_role": "pullback_end_evidence"},
            {"id": "legacy-unclassified", "period": 10, "start_time": 176, "end_time": 178},
        ]

        enriched = enrich_ma_segments(segments, rows, purpose="entry", research_object="ma",
                                      main_judgment_time=175)
        self.assertEqual([segment["id"] for segment in enriched],
                         ["trend-120", "trend-168", "pullback-3", "pullback-50", "legacy-unclassified"])
        self.assertEqual([segment["period"] for segment in enriched], [120, 168, 3, 50, 10])
        self.assertEqual([segment.get("semantic_role", "unclassified") for segment in enriched],
                         ["trend_context", "trend_context", "pullback_end_evidence",
                          "pullback_end_evidence", "unclassified"])

    def test_main_judgment_is_an_independent_completed_close_point(self):
        rows = make_rows()
        rows[5]["time"] = None
        payload = make_payload(rows, {"id": "trend", "period": 3, "start_time": 3, "end_time": 4,
                                      "semantic_role": "trend_context"})
        payload["main_judgment_time"] = rows[5]["source_time"]
        payload["entry_time"] = 2
        payload["decision_time"] = 2
        payload["confirmation_time"] = 1
        enriched = enrich_sample(payload, {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"],
                                           "timeframe": payload["timeframe"], "bars": rows})
        self.assertEqual(enriched["main_judgment_time"], rows[5]["source_time"])
        self.assertEqual(enriched["entry_time"], 2)
        self.assertEqual(enriched["decision_time"], 2)
        self.assertEqual(enriched["confirmation_time"], 1)

        self.assertNotIn("post_judgment_bar_count", enriched["ma_segments"][0])
        payload["ma_segments"][0]["end_time"] = 6
        seg = enrich_sample(payload, {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"],
                                      "timeframe": payload["timeframe"], "bars": rows})["ma_segments"][0]
        self.assertEqual(seg["end_time"], 6)
        self.assertEqual(seg["pre_judgment_end_time"], rows[5]["source_time"])
        self.assertEqual(seg["post_judgment_bar_count"], 1)
        payload["ma_segments"][0]["semantic_role"] = "unclassified"
        seg = enrich_sample(payload, {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"],
                                      "timeframe": payload["timeframe"], "bars": rows})["ma_segments"][0]
        self.assertNotIn("post_judgment_bar_count", seg)

        rows[5]["is_complete"] = False
        with self.assertRaisesRegex(ValueError, "main_judgment_time bar is incomplete"):
            enrich_sample(payload, {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"],
                                    "timeframe": payload["timeframe"], "bars": rows})

    def test_main_judgment_alone_is_valid_pending_annotation(self):
        rows = make_rows()
        payload = make_payload(rows)
        payload.update(entry_time=None, decision_time=None, confirmation_time=None, ma_segments=[], context=None)
        payload["main_judgment_time"] = 5
        result = enrich_sample(payload, {"dataset_id": payload["dataset_id"], "contract_id": payload["contract_id"],
                                         "timeframe": payload["timeframe"], "bars": rows})
        validate_structure(result)
        self.assertEqual(result["main_judgment_time"], 5)
        self.assertIsNone(result["entry_time"])
        self.assertEqual(result["category"], "pending")

    def test_old_samples_normalize_without_manufacturing_revision(self):
        old = {"id": "S-0001", "contract_id": "test:DEMO", "entry_price_mode": "close", "exit_price_mode": "close",
               "add_position_points": [], "add_position_stop_losses": []}
        new = normalize_sample(old)
        self.assertEqual(new["ma_segments"], [])
        self.assertEqual(observed_changes(old, new), [])

    def test_save_reopen_revision_and_compact_markdown_preserve_brush_in_json(self):
        tmp_root = Path(__file__).resolve().parents[1] / "runtime" / "tests" / "brush-semantics-20261013"
        tmp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("MA brush")
            raw_payload = make_payload(make_rows())
            raw_payload["main_judgment_time"] = 6
            payload = enrich_sample(raw_payload, {
                "dataset_id": "test:DEMO:1d:brush-v1", "contract_id": "test:DEMO", "timeframe": "1d", "bars": make_rows()
            })
            saved = store.add_sample(strategy["id"], payload)
            seg = saved["ma_segments"][0]
            self.assertEqual(seg["id"], "brush-1")
            self.assertEqual(saved["chart_snapshot_status"], "not_requested")
            self.assertFalse(list((Path(strategy["folder_path"]) / "系统记录" / "snapshots").glob("*.svg")))
            markdown = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", markdown)
            overview = (Path(strategy["folder_path"]) / "样本总览.md").read_text(encoding="utf-8")
            self.assertIn("- 用途：entry", overview)
            self.assertIn("- 主要判断点：6", overview)
            self.assertNotIn("人工 MA 关注段", markdown)
            self.assertNotIn("观察回踩", markdown)
            original_json = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{saved['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(original_json["ma_segments"][0]["note"], "观察回踩")
            tampered = {**saved, "ma_segments": [{**seg, "display_points": [{"time": 3, "value": -10}],
                                                   "quality": {"research_explanation": "forged"}}]}
            trusted_rows = json.loads((root / saved["snapshot_path"]).read_text(encoding="utf-8"))["bars"]
            trusted = {"dataset_id": saved["dataset_id"], "contract_id": saved["contract_id"],
                       "timeframe": saved["timeframe"], "bars": trusted_rows}
            rebuilt = enrich_sample(tampered, trusted)
            revised = store.update_sample(strategy["id"], saved["id"], rebuilt)
            self.assertEqual(revised["revision"], 2)
            self.assertEqual(revised["ma_segments"][0]["display_points"][0]["value"], 12.0)
            self.assertEqual(revised["snapshot_path"], saved["snapshot_path"])
            self.assertFalse(list((Path(strategy["folder_path"]) / "系统记录" / "snapshots").glob("*.svg")))
            reopened = Store(root, root / "store")
            self.assertEqual(reopened.samples(strategy["id"])[0]["ma_segments"], revised["ma_segments"])
            old_revision = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "revisions" / "S-0001.r000001.json").read_text(encoding="utf-8"))
            self.assertEqual(old_revision["ma_segments"][0], seg)
            current_revision = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "S-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(current_revision["ma_segments"], revised["ma_segments"])
            contract = reopened.refresh_research(strategy["id"])
            index = json.loads(Path(contract["paths"]["sample_index"]["absolute_path"]).read_text(encoding="utf-8"))
            row = index["samples"][0]
            self.assertEqual(row["purpose"], "entry")
            self.assertEqual(row["main_judgment_time"], 6)
            self.assertEqual(row["ma_attention"][0]["semantic_role"], "unclassified")

    def test_legacy_role_default_does_not_create_semantic_change(self):
        rows = make_rows()
        full = enrich_ma_segments([{"id": "old", "period": 3, "start_time": 3, "end_time": 4}], rows,
                                  purpose="entry", research_object="ma")
        old = {"ma_segments": [dict(full[0])]}
        old["ma_segments"][0].pop("semantic_role", None)
        rebuilt = enrich_ma_segments(old["ma_segments"], rows, purpose="entry", research_object="ma")
        self.assertNotIn("semantic_role", rebuilt[0])
        self.assertEqual(observed_changes(old, {"ma_segments": rebuilt}), [])

    def test_duplicate_ids_and_period_validation(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_structure({"contract_id": "x", "timeframe": "1d", "dataset_id": "d", "direction": "long",
                                "category": "pending", "ma_config": [], "purpose": "entry", "research_object": "ma",
                                "ma_segments": [{"id": "same", "period": 3, "start_time": 3, "end_time": 6},
                                                {"id": "same", "period": 5, "start_time": 3, "end_time": 6}]})
        with self.assertRaisesRegex(ValueError, "period"):
            enrich_ma_segments([{"id": "a", "period": 4, "start_time": 3, "end_time": 6}], make_rows(),
                               purpose="entry", research_object="ma")

    def test_ma300_and_ma600_shown_on_chart_are_accepted(self):
        # ZPJ 2026-11-07: MA300/MA600 were added to the chart; highlights on them must save.
        for period in (300, 600):
            validate_ma_segments([{"id": f"ma{period}", "period": period, "start_time": 3, "end_time": 6}],
                                 purpose="entry", research_object="ma")


if __name__ == "__main__":
    unittest.main()
