import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import server


class BarsResponseCacheTests(unittest.TestCase):
    def setUp(self):
        server._clear_bars_json_cache()

    @staticmethod
    def dataset(version, close):
        return {
            "contract_id": "mt4:TEST",
            "timeframe": "60m",
            "dataset_id": f"mt4:TEST:60m:{version}",
            "bars": [{"time": 1, "open": close, "high": close, "low": close, "close": close}],
        }

    def test_same_verified_dataset_reuses_encoded_bytes(self):
        first = self.dataset("v1", 10)
        raw = server._bars_json_bytes(first)
        first["bars"][0]["close"] = 999
        again = server._bars_json_bytes(self.dataset("v1", 10))
        self.assertIs(raw, again)
        self.assertEqual(json.loads(again)["bars"][0]["close"], 10)

    def test_new_dataset_version_never_reuses_old_bytes(self):
        old = server._bars_json_bytes(self.dataset("v1", 10))
        new = server._bars_json_bytes(self.dataset("v2", 11))
        self.assertNotEqual(old, new)
        self.assertEqual(json.loads(new)["dataset_id"], "mt4:TEST:60m:v2")

    def test_wind_dataset_never_enters_http_json_cache(self):
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            server._bars_json_bytes({"contract_id": "wind:TEST", "dataset_id": "wind:TEST:60m:v1", "source": "Wind", "bars": []})

    def test_legacy_sample_is_listed_without_exposing_retired_frozen_bars(self):
        view = server._sample_api_view({
            "id": "S-OLD", "contract_id": "wind:TEST", "dataset_id": "wind:TEST:60m:v1",
            "dataset_snapshot": {"source": "Wind", "bars": [{"close": 999}]},
        })
        self.assertEqual(view["dataset_source_status"], "source_retired")
        self.assertIn("来源已退役", view["dataset_source_message"])
        self.assertNotIn("dataset_snapshot", view)
        nested_only = server._sample_api_view({
            "id": "S-OLD-2", "contract_id": "fixture:TEST", "dataset_id": "fixture:TEST:60m:v1",
            "dataset_snapshot": {"contract_id": "wind:TEST", "source": "Wind", "bars": [{"close": 999}]},
        })
        self.assertEqual(nested_only["dataset_source_status"], "source_retired")
        self.assertNotIn("dataset_snapshot", nested_only)

    def test_new_sample_resolution_rejects_a_retired_id_before_cache_lookup(self):
        key = ("wind:TEST", "60m", "wind:TEST:60m:v1")
        server._BARS_JSON_CACHE[key] = json.dumps({
            "contract_id": key[0], "timeframe": key[1], "dataset_id": key[2], "bars": [{"close": 999}],
        }).encode("utf-8")
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            server._dataset_for_new_sample({"contract_id": key[0], "timeframe": key[1], "dataset_id": key[2]})

    def test_existing_nonwind_cache_key_cannot_serve_a_wind_snapshot(self):
        key = ("tianqin:TEST", "60m", "tianqin:TEST:60m:v1")
        server._BARS_JSON_CACHE[key] = json.dumps({
            "contract_id": key[0], "timeframe": key[1], "dataset_id": key[2],
            "source": "Wind", "bars": [{"close": 999}],
        }).encode("utf-8")
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            server._dataset_for_new_sample({"contract_id": key[0], "timeframe": key[1], "dataset_id": key[2]})

    def test_missing_retired_scan_d_dataset_reports_provider_retirement(self):
        class MissingWindSnapshot:
            def dataset_for_match(self, *_args):
                raise KeyError("frozen dataset not found")

            def get_run(self, *_args):
                return {
                    "run": {"coverage": [{"dataset_id": "D-001", "contract_id": "wind:TEST", "source": "Wind"}]},
                    "matches": [{"match_id": "M-1", "dataset_id": "D-001"}],
                }

        with self.assertRaisesRegex(ValueError, "来源已退役"):
            server._dataset_for_match(MissingWindSnapshot(), "STR-1", "RUN-1", "M-1")


if __name__ == "__main__":
    unittest.main()
