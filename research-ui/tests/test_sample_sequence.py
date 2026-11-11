import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import Store


def sample_payload(number):
    return {
        "contract_id": "X.CZC",
        "timeframe": "1d",
        "dataset_id": "ds-v1",
        "direction": "long",
        "category": "pending",
        "context": {"start_time": "2026-01-01T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "low": 9, "high": 12},
        "entry_region": {"start_time": "2026-01-02T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "low": 10, "high": 11},
        "decision_time": None,
        "entry_price_mode": "close",
        "note": f"sequence-{number}",
        "ma_config": {"periods": [3, 5, 10, 20, 35, 50, 60]},
        "dataset_snapshot": {
            "dataset_id": "ds-v1",
            "bars": [{"source_time": "2026-01-01T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11}],
        },
    }


class SampleSequenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_base = Path(__file__).resolve().parents[1] / "runtime" / "tests" / "r"
        self.temp_base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=self.temp_base)
        self.root = Path(self.temp.name)
        self.store = Store(self.root, self.root / "store")
        self.strategy = self.store.create("sample sequence")
        self.sid = self.strategy["id"]
        self.item = self.store._item(self.sid)
        self.samples_dir = self.store._machine_dir(self.item, "samples")

    def tearDown(self):
        self.temp.cleanup()

    def test_deleted_index_holes_never_reuse_numbers_before_retained_sample(self):
        created = [self.store.add_sample(self.sid, sample_payload(i)) for i in range(1, 9)]
        for number in (6, 7):
            (self.samples_dir / f"S-{number:04d}.json").unlink()
            (self.samples_dir / "revisions" / f"S-{number:04d}.r000001.json").unlink()
        index = self.store._load()
        item = index["strategies"][self.sid]
        item["sample_ids"] = [sample_id for sample_id in item["sample_ids"] if sample_id not in {"S-0006", "S-0007"}]
        item["next_sample_number"] = 9
        self.store._save(index)

        next_sample = self.store.add_sample(self.sid, sample_payload(9))
        self.assertEqual(created[-1]["id"], "S-0008")
        self.assertEqual(next_sample["id"], "S-0009")
        self.assertGreaterEqual(self.store._item(self.sid)["next_sample_number"], 10)
        self.assertEqual(json.loads((self.samples_dir / "S-0008.json").read_text(encoding="utf-8"))["note"], "sequence-8")

    def test_legacy_index_without_counter_upgrades_from_existing_sample_files(self):
        self.store.add_sample(self.sid, sample_payload(1))
        self.store.add_sample(self.sid, sample_payload(2))
        index = self.store._load()
        del index["strategies"][self.sid]["next_sample_number"]
        self.store._save(index)

        added = self.store.add_sample(self.sid, sample_payload(3))
        self.assertEqual(added["id"], "S-0003")
        self.assertEqual(self.store._item(self.sid)["next_sample_number"], 4)

    def test_counter_advances_and_repeated_additions_do_not_overwrite(self):
        index = self.store._load()
        index["strategies"][self.sid]["next_sample_number"] = 20
        self.store._save(index)

        first = self.store.add_sample(self.sid, sample_payload(20))
        first_bytes = (self.samples_dir / "S-0020.json").read_bytes()
        second = self.store.add_sample(self.sid, sample_payload(21))

        self.assertEqual((first["id"], second["id"]), ("S-0020", "S-0021"))
        self.assertEqual((self.samples_dir / "S-0020.json").read_bytes(), first_bytes)
        self.assertEqual(self.store._item(self.sid)["next_sample_number"], 22)

    def test_new_sample_ids_never_repeat_across_studies(self):
        other = self.store.create("another study")
        for i in range(1, 4):
            self.store.add_sample(other["id"], sample_payload(i))
        index = self.store._load()
        index["strategies"][other["id"]]["next_sample_number"] = 40
        self.store._save(index)

        here = self.store.add_sample(self.sid, sample_payload(1))
        there = self.store.add_sample(other["id"], sample_payload(4))
        self.assertEqual(here["id"], "S-0040")
        self.assertEqual(there["id"], "S-0041")
        self.assertEqual(self.store._item(self.sid)["next_sample_number"], 41)

    def test_orphan_current_and_revision_files_are_included_in_high_water_mark(self):
        (self.samples_dir / "revisions").mkdir(parents=True, exist_ok=True)
        (self.samples_dir / "S-0030.json").write_text("{}\n", encoding="utf-8")
        (self.samples_dir / "revisions" / "S-0031.r000004.json").write_text("{}\n", encoding="utf-8")

        added = self.store.add_sample(self.sid, sample_payload(32))
        self.assertEqual(added["id"], "S-0032")
        self.assertEqual((self.samples_dir / "S-0030.json").read_text(encoding="utf-8"), "{}\n")
        self.assertEqual((self.samples_dir / "revisions" / "S-0031.r000004.json").read_text(encoding="utf-8"), "{}\n")

    def test_invalid_source_match_is_rejected_and_regular_sample_still_succeeds(self):
        malformed = {"fingerprint": "bad", "run_id": "run", "match_id": "match", "rule_id": "rule", "rule_version": "1"}
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            self.store.add_sample(self.sid, sample_payload(1), source_match=malformed)

        added = self.store.add_sample(self.sid, sample_payload(1))
        self.assertEqual(added["id"], "S-0001")
        self.assertNotIn("source_match", added)


if __name__ == "__main__":
    unittest.main()
