import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from saved_annotation_geometry import build_saved_annotation_geometry


def rows(count=12):
    return [
        {"time": index, "open": index + 1, "high": index + 3, "low": index,
         "close": index + 2, "is_complete": True, "gap_before": False}
        for index in range(count)
    ]


class SavedGeometryTests(unittest.TestCase):
    def setUp(self):
        self.sample = {
            "id": "S-1", "revision": 2, "updated_at": "now",
            "contract_id": "test:DEMO", "timeframe": "1d",
            "dataset_id": "frozen-v1", "time_basis": "utc-close",
            "purpose": "entry", "main_judgment_time": 10,
            "entry_time": 8, "entry_price": 10,
            "entry_stop_loss": {"start_time": 8, "end_time": 9, "price": 7, "reference_time": 8},
            "ma_segments": [{"id": "ma35", "period": 3, "start_time": 8,
                             "end_time": 10, "semantic_role": "pullback_end_evidence",
                             "display_points": [{"time": 8, "value": 8}],
                             "research_points": [{"time": 8, "value": -999}]}],
            "ma_config": [{"period": 3, "color": "#ff5400"}],
        }
        self.snapshot = {"contract_id": "test:DEMO", "timeframe": "1d",
                         "dataset_id": "frozen-v1", "time_basis": "utc-close", "bars": rows()}

    def test_returns_only_merged_local_windows_and_freezes_display_geometry(self):
        result = build_saved_annotation_geometry(self.sample, self.snapshot)
        self.assertEqual(result["sample_id"], "S-1")
        self.assertEqual(result["geometry"]["ma_config"]["mas"][0]["color"], "#ff5400")
        self.assertNotIn("research_points", result["geometry"]["ma_segments"][0])
        self.assertEqual(result["geometry"]["ma_segments"][0]["semantic_role"], "pullback_end_evidence")
        self.assertEqual(result["geometry"]["main_judgment_time"], 10)
        self.assertEqual(result["dependencies"][0]["bars"][0]["time"], 6)
        self.assertEqual(result["dependencies"][0]["bars"][-1]["time"], 10)
        self.assertLess(sum(len(window["bars"]) for window in result["dependencies"]), len(self.snapshot["bars"]))

    def test_classified_segment_keeps_full_display_geometry_after_judgment(self):
        segment = {**self.sample["ma_segments"][0], "end_time": 11,
                   "display_points": [{"time": 8, "value": 8}, {"time": 9, "value": 9},
                                      {"time": 10, "value": 10}, {"time": 11, "value": 11}]}
        sample = {**self.sample, "main_judgment_time": 9, "ma_segments": [segment]}
        result = build_saved_annotation_geometry(sample, self.snapshot)
        self.assertEqual(result["geometry"]["main_judgment_time"], 9)
        self.assertEqual(result["geometry"]["ma_segments"][0]["end_time"], 11)
        self.assertEqual(result["dependencies"][0]["bars"][-1]["time"], 11)

    def test_legacy_segment_projects_as_unclassified(self):
        sample = dict(self.sample)
        sample["main_judgment_time"] = None
        sample["ma_segments"] = [{key: value for key, value in self.sample["ma_segments"][0].items()
                                  if key != "semantic_role"}]
        result = build_saved_annotation_geometry(sample, self.snapshot)
        self.assertEqual(result["geometry"]["ma_segments"][0]["semantic_role"], "unclassified")

    def test_snapshot_identity_includes_contract_timeframe_dataset_and_basis(self):
        for field, value in (("contract_id", "test:OTHER"), ("timeframe", "60m"),
                             ("dataset_id", "changed"), ("time_basis", "exchange")):
            with self.subTest(field=field):
                snapshot = dict(self.snapshot, **{field: value})
                with self.assertRaises(ValueError):
                    build_saved_annotation_geometry(self.sample, snapshot)

    def test_equivalent_timeframe_aliases_keep_the_same_snapshot_identity(self):
        sample = dict(self.sample, timeframe="1h")
        snapshot = dict(self.snapshot, timeframe="60m")
        self.assertEqual(build_saved_annotation_geometry(sample, snapshot)["timeframe"], "1h")

    def test_appended_bars_are_outside_saved_dependency_windows(self):
        result = build_saved_annotation_geometry(self.sample, self.snapshot)
        self.snapshot["bars"].append({"time": 12, "open": 13, "high": 15, "low": 12,
                                      "close": 14, "is_complete": True, "gap_before": False})
        again = build_saved_annotation_geometry(self.sample, self.snapshot)
        self.assertEqual(result["dependencies"], again["dependencies"])

    def test_ma_warmup_skips_invalid_close_but_includes_the_intervening_rows(self):
        self.snapshot["bars"][7]["close"] = None
        result = build_saved_annotation_geometry(self.sample, self.snapshot)
        self.assertEqual(result["dependencies"][0]["bars"][0]["time"], 5)
        self.assertEqual(result["dependencies"][0]["bars"][2]["time"], 7)
        self.assertIsNone(result["dependencies"][0]["bars"][2]["close"])


if __name__ == "__main__":
    unittest.main()
