import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).parents[1]
REVIEW_ROOT = HERE / "runtime" / "tests" / "reviewed-export"
REVIEW_ROOT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
from matching_store import MatchingStore
from store import PROMPT_VERSION, Store


def feedback(mid, revision=1, **fields):
    return {"match_id": mid, "run_id": "RUN-1", "revision": revision, **fields}


def evidence_fixture():
    matches = [
        {"match_id": "M1", "dataset_id": "D1", "rule_id": "R1", "rule_version": "v1"},
        {"match_id": "M2", "dataset_id": "D2", "rule_id": "R1", "rule_version": "v1"},
        {"match_id": "M3", "dataset_id": "D2", "rule_id": "R1", "rule_version": "v1"},
        {"match_id": "M4", "dataset_id": "D3", "rule_id": "R1", "rule_version": "v1"},
        {"match_id": "M5", "dataset_id": "D3", "rule_id": "R1", "rule_version": "v1"},
        {"match_id": "M6", "dataset_id": "MISSING", "rule_id": "R1", "rule_version": "v1"},
    ]
    latest = [
        feedback("M1", outcome="failure", pattern_fit="pending"),
        feedback("M2", pattern_fit="match"),  # legacy shape-only review
        feedback("M3", outcome="pending", pattern_fit="pending"),
        feedback("M4", note="notes only", box_notes={"context": "note"}),
        feedback("M5", 2, pattern_fit="pending"),  # latest revision resets old shape review
        feedback("M6", pattern_fit="uncertain"),
    ]
    history = [feedback("M5", 1, pattern_fit="mismatch"), *latest]
    pack = {
        "manifest": {"run_id": "RUN-1", "status": "completed", "rule_id": "R1", "rule_version": "v1", "dataset_ids": ["D1", "D2", "D3", "MISSING"], "coverage": [{"source_paths": ["full/path"]}]},
        "manifest_path": "rules/scans/RUN-1/manifest.json",
        "rule_path": "rules/R1/v1.json",
        "matches_path": "rules/scans/RUN-1/matches.json",
        "feedback_path": "rules/scans/RUN-1/feedback.json",
        "rule": {"rule_id": "R1", "version": "v1"},
        "dataset_refs": ["rules/scans/RUN-1/datasets/D1.json", "rules/scans/RUN-1/datasets/D2.json", "rules/scans/RUN-1/datasets/D3.json", "rules/scans/RUN-1/datasets/MISSING.json"],
        "dataset_metadata": [{"dataset_id": x, "bars": [{"time": 1}], "source": "fixture"} for x in ("D1", "D2", "D3", "MISSING")],
        "matches": matches,
        "latest_feedback": latest,
        "feedback_history": history,
    }
    duplicate = {**pack, "manifest": {"run_id": "RUN-2", "status": "completed", "rule_id": "R2", "rule_version": "v2"}, "rule_path": "rules/R2/v2.json", "rule": {"rule_id": "R2", "version": "v2"}, "matches": [{"match_id": "M1", "dataset_id": "D4", "rule_id": "R2", "rule_version": "v2"}], "latest_feedback": [feedback("M1", outcome="success")], "feedback_history": [feedback("M1", outcome="success")], "dataset_refs": ["rules/scans/RUN-2/datasets/D4.json"], "dataset_metadata": [{"dataset_id": "D4", "bars": [{"time": 1}]}]}
    return {"schema_version": "matching-evidence/v1", "rules": [{"rule_id": "R1", "version": "v1"}, {"rule_id": "R2", "version": "v2"}, {"rule_id": "R3", "version": "v1"}], "runs": [pack, duplicate], "active_runs": []}


class ReviewedExportTests(unittest.TestCase):
    def test_latest_feedback_predicate_filters_every_related_collection(self):
        with tempfile.TemporaryDirectory(dir=REVIEW_ROOT) as temp:
            project = Path(temp)
            store = Store(project, project / "storage")
            matching = MatchingStore(store, lambda *_: None, recover=False)
            full = evidence_fixture()
            reviewed = matching.reviewed_evidence("STR-0001", full)
            self.assertEqual(reviewed["reviewed_count"], 5)  # M1/M2/M3/M6 plus duplicate M1
            self.assertEqual(reviewed["unreviewed_count"], 2)
            self.assertEqual([m["match_id"] for m in reviewed["runs"][0]["matches"]], ["M1", "M2", "M3", "M6"])
            self.assertEqual([m["match_id"] for m in reviewed["runs"][1]["matches"]], ["M1"])
            self.assertEqual({x["dataset_id"] for x in reviewed["runs"][0]["dataset_metadata"]}, {"D1", "D2", "MISSING"})
            self.assertEqual(reviewed["runs"][0]["dataset_refs"], ["rules/scans/RUN-1/datasets/D1.json", "rules/scans/RUN-1/datasets/D2.json", "rules/scans/RUN-1/datasets/MISSING.json"])
            self.assertEqual(reviewed["runs"][1]["dataset_refs"], ["rules/scans/RUN-2/datasets/D4.json"])
            self.assertEqual({(r["rule_id"], r["version"]) for r in reviewed["rules"]}, {("R1", "v1"), ("R2", "v2")})
            for run in reviewed["runs"]:
                ids = {m["match_id"] for m in run["matches"]}
                self.assertEqual({x["match_id"] for x in run["latest_feedback"]}, ids)
                self.assertTrue({x["match_id"] for x in run["feedback_history"]} <= ids)
                self.assertNotIn("matches_path", run)
                self.assertNotIn("feedback_path", run)
                self.assertNotIn("coverage", run["manifest"])
            # Every selected dataset needs a frozen metadata record and a matching path.
            self.assertIn("M6", [m["match_id"] for m in reviewed["runs"][0]["matches"]])

    def test_missing_selected_dataset_metadata_or_reference_blocks_export(self):
        with tempfile.TemporaryDirectory(dir=REVIEW_ROOT) as temp:
            project = Path(temp)
            matching = MatchingStore(Store(project, project / "storage"), lambda *_: None, recover=False)
            full = evidence_fixture()
            full["runs"][0]["dataset_metadata"] = [x for x in full["runs"][0]["dataset_metadata"] if x["dataset_id"] != "MISSING"]
            full["runs"][0]["dataset_refs"] = [x for x in full["runs"][0]["dataset_refs"] if not x.endswith("MISSING.json")]
            with self.assertRaisesRegex(ValueError, "缺少冻结行情元数据"):
                matching.reviewed_evidence("STR-0001", full)

    def test_reviewed_match_without_dataset_id_blocks_export(self):
        with tempfile.TemporaryDirectory(dir=REVIEW_ROOT) as temp:
            project = Path(temp)
            matching = MatchingStore(Store(project, project / "storage"), lambda *_: None, recover=False)
            full = evidence_fixture()
            full["runs"][0]["matches"][0].pop("dataset_id")
            with self.assertRaisesRegex(ValueError, "缺少 dataset_id"):
                matching.reviewed_evidence("STR-0001", full)

    def test_current_refresh_writes_the_single_reviewed_projection(self):
        with tempfile.TemporaryDirectory(dir=REVIEW_ROOT) as temp:
            project = Path(temp)
            store = Store(project, project / "storage")
            strategy = store.create("fixture")
            full = evidence_fixture()
            matching=MatchingStore(store,lambda *_:None,recover=False)
            reviewed=matching.reviewed_evidence("STR-0001",full)
            with patch.object(MatchingStore,"reviewed_evidence",return_value=reviewed):
                result=store.refresh_research(strategy["id"])
            reviewed_path=Path(result["paths"]["reviewed_evidence"]["absolute_path"])
            exported=json.loads(reviewed_path.read_text(encoding="utf-8"))
            ids={m["match_id"] for run in exported["runs"] for m in run["matches"]}
            self.assertEqual(ids,{"M1","M2","M3","M6"})
            self.assertEqual(exported["reviewed_count"],5)
            self.assertNotIn("matches_path",json.dumps(exported))
            self.assertNotIn("feedback_path",json.dumps(exported))
            self.assertNotIn("full/path",reviewed_path.read_text(encoding="utf-8"))
            before=reviewed_path.read_bytes()
            full2=evidence_fixture()
            full2["runs"][0]["latest_feedback"].append(feedback("M4",2,outcome="success"))
            full2["runs"][0]["matches"].append({"match_id":"M7","dataset_id":"D5"})
            updated=matching.reviewed_evidence("STR-0001",full2)
            with patch.object(MatchingStore,"reviewed_evidence",return_value=updated):
                second=store.refresh_research(strategy["id"])
            self.assertNotEqual(second["reviewed_count"],result["reviewed_count"])
            self.assertNotEqual(before,reviewed_path.read_bytes())

    def test_empty_reviewed_projection_stays_explicit_and_batches_remain_disabled(self):
        with tempfile.TemporaryDirectory(dir=REVIEW_ROOT) as temp:
            project=Path(temp)
            store=Store(project,project/"storage")
            strategy=store.create("fixture")
            full=evidence_fixture()
            for run in full["runs"]:
                run["latest_feedback"]=[feedback(m["match_id"],pattern_fit="pending",note="only a note") for m in run["matches"]]
            matching=MatchingStore(store,lambda *_:None,recover=False)
            reviewed=matching.reviewed_evidence("STR-0001",full)
            with patch.object(MatchingStore,"reviewed_evidence",return_value=reviewed):
                result=store.refresh_research(strategy["id"])
            self.assertEqual(result["reviewed_count"],0)
            projection=json.loads(Path(result["paths"]["reviewed_evidence"]["absolute_path"]).read_text(encoding="utf-8"))
            self.assertEqual(projection["reviewed_count"],0)
            with self.assertRaisesRegex(ValueError,"new research batches are disabled"):
                store.batch(strategy["id"],require_reviewed=True)


if __name__ == "__main__":
    unittest.main()
