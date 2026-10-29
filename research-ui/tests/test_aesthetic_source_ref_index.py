import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aesthetic.candidate_cache import CacheBudget
from aesthetic.captures import CaptureStore


class FrozenSourceIndexTests(unittest.TestCase):
    def setUp(self):
        test_runtime = Path(__file__).parents[1] / "runtime" / "tests"
        test_runtime.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=test_runtime)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.budget = CacheBudget(self.root / "state", 1024 * 1024,
                                  owned_roots=(self.root / "state" / "source-ref-index",))
        self.store = CaptureStore(self.root / "research" / "captures",
                                  source_ref_cache=self.root / "state" / "source-ref-index",
                                  budget=self.budget)

    def test_fast_reference_reuse_hashes_all_snapshot_bytes_without_json_decode(self):
        dataset = {"contract_id": "X", "timeframe": "30m", "dataset_id": "v1",
                   "bars": [{"time": i, "close": i + 1, "is_complete": True} for i in range(100)]}
        ref = self.store.freeze_source(dataset)
        with mock.patch.object(self.store, "read_source", side_effect=AssertionError("must use byte index")):
            found = self.store.verified_source_ref(ref["source_ref"])
        self.assertEqual(found, ref)

    def test_corrupt_snapshot_is_rejected_and_preserved(self):
        dataset = {"contract_id": "X", "timeframe": "30m", "dataset_id": "v1",
                   "bars": [{"time": 1, "close": 2, "is_complete": True}]}
        ref = self.store.freeze_source(dataset)
        path = self.store.sources / (ref["source_ref"][4:] + ".json")
        original = path.read_bytes()
        path.write_bytes(original + b"corrupt")
        corrupt = path.read_bytes()
        self.assertIsNone(self.store.verified_source_ref(ref["source_ref"]))
        self.assertEqual(path.read_bytes(), corrupt)

    def test_fallback_does_not_index_bytes_changed_after_json_validation(self):
        dataset = {"contract_id": "X", "timeframe": "30m", "dataset_id": "v1",
                   "bars": [{"time": 1, "close": 2, "is_complete": True}]}
        ref = self.store.freeze_source(dataset)
        digest = ref["source_ref"][4:]
        snapshot = self.store.sources / (digest + ".json")
        self.store._source_ref_index_path(digest).unlink()
        original = self.store._write_source_ref_index

        def race(*args, **kwargs):
            original(*args, **kwargs)
            snapshot.write_bytes(snapshot.read_bytes() + b"changed-after-validation")

        with mock.patch.object(self.store, "_write_source_ref_index", side_effect=race):
            self.assertIsNone(self.store.verified_source_ref(ref["source_ref"]))


if __name__ == "__main__":
    unittest.main()
