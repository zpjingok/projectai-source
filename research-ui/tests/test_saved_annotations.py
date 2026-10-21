import sys
import unittest
import json
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import server

class ProjectionTests(unittest.TestCase):
    def test_filters_contract_period_deleted_and_keeps_strategies_separate_without_snapshots(self):
        class FakeStore:
            def list(self):
                return [{"id":"STR-A","name":"均线","purpose":"entry"},{"id":"STR-B","name":"K线","purpose":"entry"}]
            def samples(self, sid):
                return {
                "STR-A":[{"id":"S-0001","contract_id":"tianqin:TEST","timeframe":"1d","dataset_id":"v2","time_basis":"exchange","purpose":"entry","main_judgment_time":2,"ma_segments":[{"period":35,"start_time":1,"end_time":2,"semantic_role":"pullback_end_evidence","display_points":[{"time":1,"value":999999}]}],"note":"A"},
                             {"id":"S-0002","contract_id":"tianqin:OTHER","timeframe":"1d","dataset_id":"v2"},
                             {"id":"S-0003","contract_id":"tianqin:TEST","timeframe":"60m","dataset_id":"v2"}],
                    "STR-B":[{"id":"S-0001","contract_id":"tianqin:TEST","timeframe":"1d","dataset_id":"old","time_basis":"unknown","entry_candles":{"start_time":1,"end_time":2,"low":1,"high":2},"source_match":{"match_id":"M-1"},"note":"B"}]
                }[sid]
        result=server._saved_annotation_projection(FakeStore(),"tianqin:TEST","1d")
        self.assertEqual([(x["strategy_id"],x["sample_id"]) for x in result["samples"]],[("STR-A","S-0001"),("STR-B","S-0001")])
        self.assertEqual(result["samples"][0]["ma_periods"],[35])
        self.assertEqual(result["samples"][0]["purpose"],"entry")
        self.assertEqual(result["samples"][0]["main_judgment_time"],2)
        self.assertEqual(result["samples"][0]["ma_segments"][0]["semantic_role"],"pullback_end_evidence")
        self.assertNotIn("display_points",result["samples"][0]["ma_segments"][0])
        self.assertEqual(result["samples"][1]["source_match"]["match_id"],"M-1")
        self.assertNotIn("dataset_snapshot",result["samples"][0])
        self.assertEqual(result["errors"],[])

    def test_direction_is_projected_without_loading_snapshots(self):
        class FakeStore:
            def list(self): return [{"id": "STR", "name": "方向"}]
            def samples(self, sid):
                return [
                    {"id": "LONG", "contract_id": "tianqin:TEST", "timeframe": "1d", "direction": "long"},
                    {"id": "SHORT", "contract_id": "tianqin:TEST", "timeframe": "1d", "direction": "short"},
                    {"id": "UNKNOWN", "contract_id": "tianqin:TEST", "timeframe": "1d", "direction": "unknown"},
                ]
        result = server._saved_annotation_projection(FakeStore(), "tianqin:TEST", "1d")
        self.assertEqual([sample["direction"] for sample in result["samples"]], ["long", "short", "unknown"])
        self.assertTrue(all("dataset_snapshot" not in sample for sample in result["samples"]))

    def test_deleted_sample_is_excluded_and_timeframe_alias_is_canonicalized(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "ACTIVE.json").write_text(json.dumps({"id": "ACTIVE", "contract_id": "tianqin:TEST", "timeframe": "60m"}), encoding="utf-8")
            (root / "DELETED.json").write_text(json.dumps({"id": "DELETED", "contract_id": "tianqin:TEST", "timeframe": "1h", "deleted": True}), encoding="utf-8")

            class FakeStore:
                def list(self):
                    return [{"id": "STR", "name": "策略"}]

                def _item(self, sid):
                    return {"id": sid, "sample_ids": ["ACTIVE", "DELETED"]}

                def _machine_dir(self, item, kind):
                    return root

            result = server._saved_annotation_projection(FakeStore(), "tianqin:TEST", "1h")
            self.assertEqual([(x["sample_id"], x["timeframe"]) for x in result["samples"]], [("ACTIVE", "60m")])
            self.assertEqual(result["errors"], [])

    def test_one_corrupt_strategy_does_not_hide_other_strategies_or_fail_silently(self):
        class FakeStore:
            def list(self): return [{"id":"BAD"},{"id":"GOOD","name":"有效"}]
            def samples(self,sid):
                if sid=="BAD": raise ValueError("broken sample file")
                return [{"id":"S-1","contract_id":"tianqin:TEST","timeframe":"1d","dataset_id":"v1"}]
        result=server._saved_annotation_projection(FakeStore(),"tianqin:TEST","1d")
        self.assertEqual(len(result["samples"]),1)
        self.assertEqual(result["samples"][0]["strategy_id"],"GOOD")
        self.assertEqual(result["errors"][0]["strategy_id"],"BAD")

if __name__=='__main__': unittest.main()
