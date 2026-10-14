import gzip
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
from frozen_datasets import make_reference, object_root, read_reference, write_reference_file
from snapshot_resolver import load_verified_snapshot, snapshot_digest
from store import Store


class FrozenDatasetReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parents[1] / "runtime" / "tests")
        self.project = Path(self.temp.name)
        self.strategy = self.project / "strategy-research-v2" / "STR-V2-0001_test"
        self.datasets = self.strategy / "系统记录" / "datasets"
        self.datasets.mkdir(parents=True)
        self.snapshot = {
            "dataset_id": "fixture:X:60m:v1",
            "contract_id": "fixture:X",
            "timeframe": "60m",
            "bars": [{"time": 1, "open": 1, "high": 2, "low": 0, "close": 1}],
        }
        self.raw = json.dumps(self.snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        self.path = self.datasets / f"fixture-{snapshot_digest(self.snapshot)[:24]}.json"
        self.sample = {"snapshot_path": self.path.relative_to(self.project).as_posix(), "dataset_id": self.snapshot["dataset_id"], "contract_id": "fixture:X", "timeframe": "60m"}

    def tearDown(self):
        self.temp.cleanup()

    def test_resolver_loads_byte_verified_reference_without_changing_snapshot(self):
        reference = write_reference_file(self.project, self.path, self.raw)
        with self.path.open("r", encoding="utf-8") as stream:
            stub = json.load(stream)
        self.assertEqual(stub, reference)
        _, value = load_verified_snapshot(self.project, self.strategy, self.sample)
        self.assertEqual(value, self.snapshot)
        self.assertEqual(read_reference(self.project, reference), self.raw)
        object_file = self.project / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256" / f"{hashlib.sha256(self.raw).hexdigest()}.json.gz"
        self.assertEqual(gzip.decompress(object_file.read_bytes()), self.raw)

    def test_corrupt_size_or_digest_fails_closed(self):
        reference = make_reference(self.project, self.raw)
        for damaged in ({**reference, "size": reference["size"] + 1}, {**reference, "sha256": "0" * 64}):
            with self.assertRaises(ValueError):
                read_reference(self.project, damaged)

    def test_truncated_object_fails_closed(self):
        reference = make_reference(self.project, self.raw)
        path = object_root(self.project) / f"{reference['sha256']}.json.gz"
        path.write_bytes(path.read_bytes()[:-5])
        with self.assertRaises(ValueError):
            read_reference(self.project, reference)

    def test_reference_rejects_any_user_supplied_object_path(self):
        reference = make_reference(self.project, self.raw)
        reference["path"] = "../../outside.json.gz"
        with self.assertRaisesRegex(ValueError, "invalid frozen dataset reference"):
            read_reference(self.project, reference)

    def test_reference_calculation_is_side_effect_free_on_empty_root(self):
        empty_project = self.project / "empty"
        reference = make_reference(empty_project, self.raw, write=False)
        self.assertEqual(reference["size"], len(self.raw))
        self.assertFalse(empty_project.exists())

    def test_concurrent_same_digest_writers_publish_one_verified_object(self):
        errors = []
        barrier = threading.Barrier(8)
        def write():
            try:
                barrier.wait()
                make_reference(self.project, self.raw)
            except Exception as exc:  # surfaced in the parent test thread
                errors.append(exc)
        workers = [threading.Thread(target=write) for _ in range(8)]
        for worker in workers: worker.start()
        for worker in workers: worker.join()
        self.assertEqual(errors, [])
        object_files = list(object_root(self.project).glob("*.json.gz"))
        self.assertEqual(len(object_files), 1)
        self.assertEqual(read_reference(self.project, make_reference(self.project, self.raw, write=False)), self.raw)

    def test_object_ancestor_symlink_is_rejected(self):
        private_project = self.project / "private"
        real = private_project / "actual"
        real.mkdir(parents=True)
        shared = private_project / "strategy-research-v2"
        shared.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            make_reference(private_project, self.raw)

    def test_missing_object_does_not_fallback_to_live_or_neighbor_data(self):
        reference = make_reference(self.project, self.raw)
        from frozen_datasets import object_root
        (object_root(self.project) / f"{reference['sha256']}.json.gz").unlink()
        write_reference_file(self.project, self.path, self.raw)
        (object_root(self.project) / f"{reference['sha256']}.json.gz").unlink()
        with self.assertRaises(ValueError):
            load_verified_snapshot(self.project, self.strategy, self.sample)

    def test_store_new_snapshot_write_is_opt_in_and_uses_shared_reference(self):
        store = Store(self.project)
        item = {"folder": self.strategy.relative_to(self.project).as_posix(), "storage_layout": "continuous/v1"}
        (self.strategy / "系统记录" / "datasets").mkdir(parents=True, exist_ok=True)
        sample = {"dataset_id": self.snapshot["dataset_id"]}
        with patch.dict(os.environ, {"RESEARCH_FROZEN_DATASET_COMPRESSION": "1"}):
            store._save_snapshot(item, sample, self.snapshot)
        self.assertEqual(sample["snapshot_status"], "created")
        _, loaded = load_verified_snapshot(self.project, self.strategy, sample)
        self.assertEqual(loaded, self.snapshot)

    def test_compression_rejects_custom_store_root(self):
        alternate = self.project / "alternate-research-root"
        store = Store(self.project, root=alternate)
        item = {"folder": (self.strategy).as_posix(), "storage_layout": "continuous/v1"}
        with patch.dict(os.environ, {"RESEARCH_FROZEN_DATASET_COMPRESSION": "1"}):
            with self.assertRaisesRegex(ValueError, "requires the project's strategy-research-v2 root"):
                store._save_snapshot(item, {"dataset_id": self.snapshot["dataset_id"]}, self.snapshot)


if __name__ == "__main__":
    unittest.main()
