from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from migration.verify_shared_checkpoint import verify


class SharedCheckpointVerifierTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="shared-checkpoint-")
        self.root = Path(self.tmp.name) / "strategy-research-v2"
        self.dataset_dir = self.root / "STR-V2-0001" / "系统记录" / "datasets"
        self.dataset_dir.mkdir(parents=True)
        self.objects = self.root / "_objects" / "datasets" / "v1" / "sha256"
        self.objects.mkdir(parents=True)
        raw = json.dumps({
            "dataset_id": "fixture:sample",
            "contract_id": "fixture:contract",
            "symbol": "fixture",
            "timeframe": "1m",
            "bars": [{"datetime": "2026-01-01T00:00:00"}],
        }, separators=(",", ":")).encode()
        self.digest = hashlib.sha256(raw).hexdigest()
        (self.objects / f"{self.digest}.json.gz").write_bytes(gzip.compress(raw, mtime=0))
        self.ref = self.dataset_dir / "fixture.json"
        self.ref.write_text(json.dumps({"schema": "frozen-dataset-ref/v1", "sha256": self.digest, "size": len(raw)}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_reference_and_object(self):
        result = verify(self.root)
        self.assertEqual((result["references"], result["objects"], result["orphan_objects"]), (1, 1, 0))

    def test_missing_object_rejected(self):
        self.ref.write_text(json.dumps({"schema": "frozen-dataset-ref/v1", "sha256": "0" * 64, "size": 1}))
        with self.assertRaisesRegex(ValueError, "missing objects"):
            verify(self.root)

    def test_corrupt_object_rejected(self):
        path = self.objects / f"{self.digest}.json.gz"
        path.write_bytes(b"not a gzip stream")
        with self.assertRaisesRegex(ValueError, "gzip stream or CRC"):
            verify(self.root)

    def test_malformed_reference_json_rejected(self):
        self.ref.write_text('{"schema":"frozen-dataset-ref/v1",', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid research JSON"):
            verify(self.root)

    def test_symlink_in_research_tree_rejected(self):
        link = self.root / "linked-data"
        link.symlink_to(self.dataset_dir, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink in research tree"):
            verify(self.root)


if __name__ == "__main__":
    unittest.main()
