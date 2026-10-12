import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from ma_annotations import enrich_ma_segments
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

    def test_old_samples_normalize_without_manufacturing_revision(self):
        old = {"id": "S-0001", "contract_id": "test:DEMO", "entry_price_mode": "close", "exit_price_mode": "close",
               "add_position_points": [], "add_position_stop_losses": []}
        new = normalize_sample(old)
        self.assertEqual(new["ma_segments"], [])
        self.assertEqual(observed_changes(old, new), [])

    def test_save_reopen_revision_and_compact_markdown_preserve_brush_in_json(self):
        tmp_root = Path(__file__).resolve().parents[1] / "runtime" / "tests"
        tmp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tmp_root) as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("MA brush")
            payload = enrich_sample(make_payload(make_rows()), {
                "dataset_id": "test:DEMO:1d:brush-v1", "contract_id": "test:DEMO", "timeframe": "1d", "bars": make_rows()
            })
            saved = store.add_sample(strategy["id"], payload)
            seg = saved["ma_segments"][0]
            self.assertEqual(seg["id"], "brush-1")
            svg_path = root / saved["chart_snapshot_path"]
            svg = svg_path.read_text(encoding="utf-8")
            self.assertIn('stroke-width="3"', svg)
            self.assertIn('stroke="#000000"', svg)
            self.assertIn('stroke="#f8fafc"', svg)
            self.assertIn('x="72" y="649"', svg)
            self.assertIn('x="72" y="666"', svg)
            self.assertIn("人工 MA 路径", svg)
            self.assertIn("MA3 人工关注", svg)
            markdown = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", markdown)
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
            self.assertEqual(svg_path.read_text(encoding="utf-8"), svg)
            self.assertTrue((root / revised["chart_snapshot_path"]).is_file())
            reopened = Store(root, root / "store")
            self.assertEqual(reopened.samples(strategy["id"])[0]["ma_segments"], revised["ma_segments"])
            old_revision = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "revisions" / "S-0001.r000001.json").read_text(encoding="utf-8"))
            self.assertEqual(old_revision["ma_segments"][0], seg)
            current_revision = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "S-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(current_revision["ma_segments"], revised["ma_segments"])

    def test_duplicate_ids_and_period_validation(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_structure({"contract_id": "x", "timeframe": "1d", "dataset_id": "d", "direction": "long",
                                "category": "pending", "ma_config": [], "purpose": "entry", "research_object": "ma",
                                "ma_segments": [{"id": "same", "period": 3, "start_time": 3, "end_time": 6},
                                                {"id": "same", "period": 5, "start_time": 3, "end_time": 6}]})
        with self.assertRaisesRegex(ValueError, "period"):
            enrich_ma_segments([{"id": "a", "period": 4, "start_time": 3, "end_time": 6}], make_rows(),
                               purpose="entry", research_object="ma")


if __name__ == "__main__":
    unittest.main()
