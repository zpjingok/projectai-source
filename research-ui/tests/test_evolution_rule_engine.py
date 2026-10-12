import copy
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).parents[1]
sys.path.insert(0, str(HERE))
from rule_engine import scan_dataset, validate_rule
from matching_store import MatchingStore
from store import Store

RULE = {
    "schema": "research.evolution-rule/v1", "rule_id": "test-rise", "version": "v1",
    "name": "fixture", "status": "candidate", "purpose": "evolution",
    "decision": "completed_bar_close", "orientations": ["up"], "dedup": "first_confirmation",
    "stages": [
        {"id": "a", "name": "A", "start_offset": -2, "end_offset": -1,
         "conditions": [{"feature": "ma_slope", "params": {"period": 2, "lookback": 1}, "op": "gt", "threshold": 0}]},
        {"id": "b", "name": "B", "start_offset": 0, "end_offset": 0,
         "conditions": [{"feature": "ma_slope", "params": {"period": 2, "lookback": 1}, "op": "gt", "threshold": 0}]},
    ],
}


def dataset(closes):
    return {"dataset_id": "fixture:v1", "contract_id": "mt4:TEST", "symbol": "TEST", "timeframe": "60m",
            "bars": [{"time": i + 1, "source_time": i + 1, "open": c, "high": c + 1, "low": c - 1,
                      "close": c, "is_complete": True, "gap_before": "0"} for i, c in enumerate(closes)]}


class EvolutionEngineTests(unittest.TestCase):
    def test_pair_slope_feature_is_rejected_cleanly_in_evolution_schema(self):
        r=copy.deepcopy(RULE)
        r["stages"][0]["conditions"][0]={"feature":"ma_pair_slope_min","params":{"period":5,"other_period":10,"lookback":2},"op":"gt","threshold":0}
        with self.assertRaisesRegex(ValueError,"unsupported evolution feature"): validate_rule(r)

    def test_window_match_has_stage_boxes_and_rising_edge_dedup(self):
        hits, errors = scan_dataset(RULE, dataset([1, 2, 3, 4, 5, 6]))
        self.assertFalse(errors)
        self.assertEqual([x["confirmation_time"] for x in hits], [5])
        self.assertEqual([x["id"] for x in hits[0]["stages"]], ["a", "b"])
        self.assertEqual(hits[0]["stages"][0]["box"]["start_time"], 3)
        self.assertEqual(hits[0]["overall_range"]["end_time"], 5)

    def test_rejects_future_offsets_and_excessive_work(self):
        r = copy.deepcopy(RULE); r["stages"][0]["end_offset"] = 1
        with self.assertRaises(ValueError): validate_rule(r)
        r = copy.deepcopy(RULE)
        r["stages"] = [{"id": "wide", "name": "wide", "start_offset": -1000, "end_offset": 0,
                         "conditions": [{"feature": "ma_slope", "params": {"period": 2, "lookback": 1}, "op": "gt", "threshold": 0}]}]
        with self.assertRaisesRegex(ValueError, "evaluation width"): validate_rule(r)

    def test_gap_string_zero_is_clean_but_unknown_quality_resets(self):
        d = dataset([1, 2, 3, 4, 5, 6]); d["bars"][2]["gap_before"] = "unknown"
        hits, _ = scan_dataset(RULE, d)
        self.assertTrue(all(x["confirmation_time"] > 3 for x in hits))

    def test_future_mutation_does_not_change_prefix_matches(self):
        base = dataset([1, 2, 3, 4, 5, 6]); changed = dataset([1, 2, 3, 4, 999, -500])
        prefix, _ = scan_dataset(RULE, {**base, "bars": base["bars"][:4]})
        full, _ = scan_dataset(RULE, changed)
        self.assertEqual([x["confirmation_time"] for x in prefix], [x["confirmation_time"] for x in full if x["confirmation_time"] <= 4])


class EvolutionMatchingPersistenceTests(unittest.TestCase):
    def setUp(self):
        short_test_root = Path(__file__).parents[2] / "_testtmp"
        short_test_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="evolution-rule-", dir=short_test_root)
        self.project = Path(self.temp.name)
        self.store = Store(self.project, self.project / "strategy-research")
        self.sid = self.store.create("evolution fixture", "evolution")["id"]
        self.data = dataset([1, 2, 3, 4, 5, 6])
        self.matching = MatchingStore(self.store, lambda *_: copy.deepcopy(self.data))

    def tearDown(self): self.temp.cleanup()

    def test_purpose_separation_import_scan_and_stage_feedback(self):
        transaction_sid = self.store.create("entry fixture", "entry")["id"]
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.matching.put_rule(transaction_sid, RULE)
        saved = self.matching.put_rule(self.sid, RULE)
        run = self.matching.start_scan(self.sid, {"rule_id": saved["rule_id"], "rule_version": "v1", "targets": [{"contract_id": "mt4:TEST", "timeframe": "60m"}]})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.matching.get_run(self.sid, run["run_id"])
            if result["run"]["status"] not in ("queued", "running"): break
            time.sleep(.01)
        self.assertEqual(result["run"]["status"], "completed", f"scan failed: {result['run'].get('errors')}; coverage={result['run'].get('coverage')}")
        hit = result["matches"][0]
        feedback = self.matching.add_feedback(self.sid, run["run_id"], hit["match_id"], {"pattern_fit": "match", "note": "review", "box_notes": {"stage:a": "A reviewed"}, "expected_revision": 0})
        self.assertEqual(feedback["feedback"]["revision"], 1)
        self.assertEqual(result["run"]["engine_version"], "evolution-rule-engine/v1.2")

    def test_review_required_dataset_is_scanned_as_research_evidence(self):
        self.data["status"] = "review_required"
        self.data["review_flags"] = ["historical_sessions_not_independently_verified"]
        self.matching.put_rule(self.sid, RULE)
        run = self.matching.start_scan(self.sid, {"rule_id": RULE["rule_id"], "rule_version": "v1", "targets": [{"contract_id": "mt4:TEST", "timeframe": "60m"}]})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.matching.get_run(self.sid, run["run_id"])
            if result["run"]["status"] not in ("queued", "running"): break
            time.sleep(.01)
        self.assertEqual(result["run"]["status"], "completed", f"scan failed: {result['run'].get('errors')}; coverage={result['run'].get('coverage')}")
        self.assertEqual(result["run"]["coverage"][0]["status"], "review_required")
        self.assertEqual(result["matches"][0]["quality_flags"], self.data["review_flags"])


if __name__ == "__main__": unittest.main()
