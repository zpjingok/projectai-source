import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import Store


def payload(snapshot=True):
    value = {
        "contract_id": "X.CZC", "timeframe": "1d", "dataset_id": "ds-v1",
        "direction": "long", "category": "pending",
        "context": {"start_time": "t0", "end_time": "t2", "low": 9, "high": 14},
        "entry_ma": {"start_time": "t0", "end_time": "t1", "low": 9, "high": 13},
        "entry_time": "t0", "exit_time": "t1", "entry_price_mode": "open",
        "exit_price_mode": "close", "ma_config": {"periods": [3]},
    }
    if snapshot:
        value["dataset_snapshot"] = {
            "dataset_id": "ds-v1", "contract_id": "X.CZC", "timeframe": "1d",
            "bars": [
                {"time": f"t{i}", "source_time": f"t{i}", "open": 10 + i,
                 "high": 12 + i, "low": 9 + i, "close": 11 + i,
                 "is_complete": True}
                for i in range(3)
            ],
        }
    return value


class ChartSnapshotTests(unittest.TestCase):
    def test_save_freezes_chart_and_progress_links_to_compact_sample_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("chart")
            sample = store.add_sample(strategy["id"], payload())
            chart = root / sample["chart_snapshot_path"]
            self.assertEqual(sample["chart_snapshot_status"], "created")
            self.assertTrue(chart.exists())
            text = chart.read_text(encoding="utf-8")
            self.assertIn("X.CZC", text)
            self.assertIn("ENTRY", text)
            self.assertIn("#f59e0b", text)
            md = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览](样本总览.md)", md)
            self.assertNotIn("研究图快照", md)
            stored = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{sample['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["chart_snapshot_path"], sample["chart_snapshot_path"])
            self.assertTrue((Path(strategy["folder_path"]) / "样本总览.md").is_file())

            revised = store.update_sample(strategy["id"], sample["id"], {"note": "new"})
            self.assertNotEqual(sample["chart_snapshot_path"], revised["chart_snapshot_path"])
            self.assertTrue((root / sample["chart_snapshot_path"]).exists())
            self.assertTrue((root / revised["chart_snapshot_path"]).exists())

    def test_chart_failure_blocks_sample_commit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("chart failure")
            with patch.object(Store, "_chart_svg", side_effect=RuntimeError("renderer unavailable")):
                with self.assertRaisesRegex(ValueError, "frozen snapshot failed"):
                    store.add_sample(strategy["id"], payload())
            self.assertEqual(store.samples(strategy["id"]), [])
            self.assertFalse((store._machine_dir(store._item(strategy["id"]),"samples") / "S-0001.json").exists())

    def test_without_snapshot_is_explicitly_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("no source")
            sample = store.add_sample(strategy["id"], payload(False))
            self.assertEqual(sample["chart_snapshot_status"], "unavailable")
            self.assertNotIn("chart_snapshot_path", sample)


if __name__ == "__main__":
    unittest.main()
