import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import Store


def sample_payload(note="cleanup fixture"):
    snapshot = {
        "dataset_id": "mt4:TEST:1d:cleanup-v1",
        "contract_id": "mt4:TEST",
        "timeframe": "1d",
        "bars": [{
            "time": 1798761600,
            "source_time": "2026-01-01T00:00:00Z",
            "open": 10,
            "high": 12,
            "low": 9,
            "close": 11,
            "is_complete": True,
        }],
    }
    return {
        "contract_id": "mt4:TEST",
        "timeframe": "1d",
        "dataset_id": "mt4:TEST:1d:cleanup-v1",
        "direction": "long",
        "category": "pending",
        "context": {
            "start_time": 1798761600,
            "end_time": 1798761600,
            "low": 9,
            "high": 12,
        },
        "entry_region": {
            "start_time": 1798761600,
            "end_time": 1798761600,
            "low": 9,
            "high": 12,
        },
        "decision_time": None,
        "entry_price_mode": "close",
        "note": note,
        "ma_config": {"periods": [5, 10, 20, 35]},
        "dataset_snapshot": snapshot,
    }


class SampleCleanupTests(unittest.TestCase):
    def test_revision_guard_soft_delete_preserves_history_and_sample_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            store = Store(project, project / "strategy-research-v2")
            strategy = store.create("isolated cleanup")
            saved = store.add_sample(strategy["id"], sample_payload())
            sample_path = store._machine_dir(store._item(strategy["id"]),"samples") / "S-0001.json"
            revisions_dir = sample_path.parent / "revisions"
            index_path = store.index
            markdown_path = store.markdown_path(strategy)
            snapshot_path = project / saved["snapshot_path"]

            # A stale plan must not touch any durable artifact, including the
            # strategy index and generated main Markdown.
            before_conflict = {
                "sample": sample_path.read_bytes(),
                "index": index_path.read_bytes(),
                "markdown": markdown_path.read_bytes(),
                "revisions": {
                    path.name: path.read_bytes()
                    for path in sorted(revisions_dir.glob("S-0001.r*.json"))
                },
                "snapshot": snapshot_path.read_bytes(),
            }
            with self.assertRaisesRegex(ValueError, "revision_conflict"):
                store.delete_sample(strategy["id"], saved["id"], expected_revision=0)
            after_conflict = {
                "sample": sample_path.read_bytes(),
                "index": index_path.read_bytes(),
                "markdown": markdown_path.read_bytes(),
                "revisions": {
                    path.name: path.read_bytes()
                    for path in sorted(revisions_dir.glob("S-0001.r*.json"))
                },
                "snapshot": snapshot_path.read_bytes(),
            }
            self.assertEqual(after_conflict, before_conflict)

            deleted = store.delete_sample(strategy["id"], saved["id"], expected_revision=1)
            self.assertTrue(deleted["deleted"])
            self.assertEqual(deleted["revision"], 2)
            self.assertEqual(store.samples(strategy["id"]), [])
            self.assertEqual(store.samples(strategy["id"], include_deleted=True)[0]["id"], "S-0001")

            revision_2 = revisions_dir / "S-0001.r000002.json"
            self.assertEqual(json.loads(sample_path.read_text(encoding="utf-8"))["revision"], 2)
            self.assertTrue(json.loads(revision_2.read_text(encoding="utf-8"))["deleted"])
            self.assertTrue(snapshot_path.is_file())
            self.assertEqual(snapshot_path.read_bytes(), before_conflict["snapshot"])

            # Soft deletion keeps S-0001 reserved in the index; the next saved
            # sample receives a fresh ID rather than reusing the deleted one.
            next_sample = store.add_sample(strategy["id"], sample_payload("new after cleanup"))
            self.assertEqual(next_sample["id"], "S-0002")
            self.assertEqual(store._item(strategy["id"])["sample_ids"], ["S-0001", "S-0002"])


if __name__ == "__main__":
    unittest.main()
