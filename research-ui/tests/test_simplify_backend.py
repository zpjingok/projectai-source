import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from schema import validate_structure
from server import bind_strategy_context, enrich_sample
from store import PROMPT_VERSION, Store


def snapshot(count=200):
    rows = []
    for i in range(count):
        close = 100 + i / 10
        rows.append({"time": i, "source_time": i, "is_complete": True,
                     "open": close - .1, "high": close + .2, "low": close - .2,
                     "close": close, "gap_before": False})
    return {"dataset_id": "fixture:1d:v1", "contract_id": "mt4:FIXTURE",
            "timeframe": "1d", "bars": rows, "source": "fixture",
            "source_paths": ["fixture.json"], "time_basis": "UTC"}


def frame_sample(**overrides):
    data = snapshot()
    value = {"schema_version": 2, "contract_id": "mt4:FIXTURE", "timeframe": "1d",
             "dataset_id": data["dataset_id"], "direction": "long", "category": "pending",
             "outcome": "pending", "ma_config": [
                 {"period": 3, "color": "#6D7C95", "width": 2},
                 {"period": 120, "color": "#D2D2F4", "width": 2},
                 {"period": 168, "color": "#5252EA", "width": 2}],
             "entry_ma": {"start_time": 170, "end_time": 175, "low": 100, "high": 103},
             "entry_candles": None, "exit_ma": None, "exit_candles": None,
             "entry_time": None, "exit_time": None, "note": "",
             "dataset_snapshot": data}
    value.update(overrides)
    return value


class SimplifyBackendTests(unittest.TestCase):
    def setUp(self):
        temp_root = Path(__file__).parents[1] / "reviews" / "simplify-20260930" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.project = Path(self.temp.name)
        self.store = Store(self.project, self.project / "isolated-v2")

    def tearDown(self):
        self.temp.cleanup()

    def test_strategy_v2_namespace_metadata_patch_and_purpose_guard(self):
        item = self.store.create("one frame", "exit", "candles", [168, 5, 120])
        self.assertEqual(item["id"], "STR-V2-0001")
        self.assertEqual(item["focus_ma_periods"], [5, 120, 168])
        updated = self.store.update_strategy(item["id"], {"focus_ma_periods": [10, 3], "name": "revised"})
        self.assertEqual(updated["focus_ma_periods"], [3, 10])
        sample = frame_sample(purpose="exit", research_object="candles")
        # The store is the trusted strategy boundary and freezes its settings.
        sample.pop("purpose")
        sample.pop("research_object", None)
        sample.pop("focus_ma_periods", None)
        added = self.store.add_sample(item["id"], sample)
        self.assertEqual(added["purpose"], "exit")
        self.assertEqual(added["research_object"], "candles")
        self.assertEqual(added["focus_ma_periods"], [3, 10])
        self.assertEqual(added["outcome"], "pending")
        self.assertEqual(added["category"], "pending")
        with self.assertRaisesRegex(ValueError, "purpose.*cannot change"):
            self.store.update_strategy(item["id"], {"purpose": "entry"})

    def test_http_context_derives_purpose_and_rejects_conflicts(self):
        item = self.store.create("evolution", "evolution")
        payload = bind_strategy_context(self.store, item["id"], {"schema_version": 3})
        self.assertEqual(payload["purpose"], "evolution")
        self.assertIsNone(payload["research_object"])
        self.assertEqual(payload["focus_ma_periods"], [])
        self.assertEqual(payload["storage_generation"], "v2")
        with self.assertRaisesRegex(ValueError, "does not match"):
            bind_strategy_context(self.store, item["id"], {"purpose": "entry"})

    def test_missing_legacy_summary_is_optional_and_sample_failure_is_atomic(self):
        with patch.object(self.store, "_legacy_experience_summary", side_effect=ValueError("summary missing")):
            item = self.store.create("summary optional")
        self.assertEqual(len(self.store.list()), 1)
        progress = Path(item["folder_path"]) / "研究进度.md"
        self.assertIn("可选", progress.read_text(encoding="utf-8"))
        item = self.store.create("snapshot failure")
        with patch.object(self.store, "_save_snapshot", side_effect=OSError("fixture write failure")):
            with self.assertRaisesRegex(ValueError, "frozen snapshot failed"):
                self.store.add_sample(item["id"], frame_sample())
        self.assertEqual(self.store.samples(item["id"]), [])
        index = json.loads(self.store.index.read_text(encoding="utf-8"))
        self.assertEqual(index["strategies"][item["id"]]["sample_ids"], [])

    def test_outcome_revision_is_independent_from_legacy_category_and_json_is_authoritative(self):
        item = self.store.create("outcomes", "entry", "ma", [5, 10])
        first = frame_sample(category="positive", outcome="failure")
        added = self.store.add_sample(item["id"], first)
        self.assertEqual(added["category"], "positive")
        self.assertEqual(added["outcome"], "failure")
        validate_structure(added)
        revised = self.store.update_sample(item["id"], added["id"], {"outcome": "success"}, expected_revision=1)
        self.assertEqual(revised["category"], "positive")
        self.assertEqual(revised["outcome"], "success")
        self.assertEqual(revised["correction_history"][-1]["changes"], [{"field": "outcome", "old": "failure", "new": "success"}])
        current = json.loads((Path(item["folder_path"]) / "系统记录" / "samples" / f"{added['id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(current["purpose"], "entry")
        self.assertEqual(current["focus_ma_periods"], [5, 10])
        self.assertEqual(current["revision"], 2)
        self.assertIn(PROMPT_VERSION, Path(self.store.refresh_research(item["id"])["paths"]["prompt"]["absolute_path"]).read_text(encoding="utf-8"))
        self.assertEqual(current["category"], "positive")
        self.assertEqual(current["outcome"], "success")
        progress = self.store.markdown_path(item).read_text(encoding="utf-8")
        self.assertNotIn("outcome=success", progress)
        self.assertIn("旧研究经验摘要（可选", progress)

    def test_completed_bar_endpoint_gate_and_ma120_168_svg(self):
        item = self.store.create("svg", "entry", "ma", [])
        invalid = frame_sample()
        incomplete = snapshot()
        incomplete["bars"][175]["is_complete"] = False
        with self.assertRaisesRegex(ValueError, "endpoint bar is incomplete"):
            enrich_sample(invalid, incomplete)
        sample = self.store.add_sample(item["id"], frame_sample(process_stages=[{"id": "stage-a", "name": "sample stage", "box": {"start_time": 170, "end_time": 175, "low": 100, "high": 103}}]))
        svg_path = self.project / sample["chart_snapshot_path"]
        svg = svg_path.read_text(encoding="utf-8")
        self.assertIn('stroke="#D2D2F4" stroke-width="2"', svg)
        self.assertIn('stroke="#5252EA" stroke-width="2"', svg)
        self.assertIn('stroke="#2563eb"', svg)
        self.assertIn("168", svg)
        evolution_svg = self.store._evolution_chart_svg({"id": "E-1", "title": "evolution", "contract_id": "mt4:FIXTURE", "timeframe": "1d", "time_basis": "UTC", "overall_range": {"start_time": 0, "end_time": 199, "low": 99, "high": 120}, "stages": [], "ma_config": [{"period": 120, "color": "#D2D2F4", "width": 2}, {"period": 168, "color": "#5252EA", "width": 2}]}, snapshot())
        self.assertIn('stroke="#D2D2F4" stroke-width="2"', evolution_svg)
        self.assertIn('stroke="#5252EA" stroke-width="2"', evolution_svg)


if __name__ == "__main__":
    unittest.main()
