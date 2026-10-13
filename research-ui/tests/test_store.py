import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
import store
from store import Store

def sample(i=1, snapshot=True):
    p = {"contract_id": "X.CZC", "timeframe": "1d", "dataset_id": "ds-v1", "direction": "long", "category": "pending",
         "context": {"start_time": "2026-01-01T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "low": 9, "high": 12},
         "entry_region": {"start_time": "2026-01-02T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "low": 10, "high": 11},
         "decision_time": None, "entry_price_mode": "close", "note": str(i), "ma_config": {"periods": [3, 5, 10, 20, 35, 50, 60]}}
    if snapshot: p["dataset_snapshot"] = {"dataset_id": "ds-v1", "bars": [{"source_time": "2026-01-01T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11}]}
    return p

class StoreTests(unittest.TestCase):
    def test_missing_legacy_summary_uses_code_defined_empty_template(self):
        temp_root = Path(__file__).resolve().parents[1] / "runtime" / "tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as td:
            root = Path(td); fake_module = root / "research-ui" / "store.py"
            prompt_dir = fake_module.parent / "prompts"
            prompt_dir.mkdir(parents=True)
            shutil.copyfile(Path(__file__).parents[1] / "prompts" / "research_review.md", prompt_dir / "research_review.md")
            with patch.object(store, "__file__", str(fake_module)):
                s = Store(root, root / "store")
                summary = s._legacy_experience_summary()
                self.assertEqual(summary["version"], "empty-template/v1")
                self.assertIn("不代表不存在历史研究结论", summary["content"])
                strategy = s.create("empty data startup")
                self.assertEqual(strategy["id"], "STR-V2-0001")

    def test_channel_dataset_id_round_trips_through_revisions_and_frozen_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = Store(root, root / "store"); st = s.create("channel id")
            dataset_id = "tianqin:KQ.i@DCE.p:60m:0123456789abcdefabcd"
            payload = sample()
            payload.update(contract_id="tianqin:KQ.i@DCE.p", timeframe="60m", dataset_id=dataset_id)
            payload["dataset_snapshot"].update(dataset_id=dataset_id, contract_id=payload["contract_id"], timeframe="60m")
            payload["dataset_snapshot"]["bars"][0].update(time=1, source_time="2026-01-01T00:00:00+08:00")

            saved = s.add_sample(st["id"], payload)
            self.assertEqual(saved["dataset_id"], dataset_id)
            self.assertEqual(json.loads((s._machine_dir(s._item(st["id"]),"samples") / "S-0001.json").read_text(encoding="utf-8"))["dataset_id"], dataset_id)
            snapshot_path = root / saved["snapshot_path"]
            self.assertEqual(json.loads(snapshot_path.read_text(encoding="utf-8"))["dataset_id"], dataset_id)
            self.assertEqual(saved["chart_snapshot_status"], "not_requested")
            self.assertFalse(list((Path(st["folder_path"]) / "系统记录" / "snapshots").glob("*.svg")))

            revised = s.update_sample(st["id"], saved["id"], {"note": "revision keeps channel id"})
            self.assertEqual(revised["revision"], 2)
            self.assertEqual(revised["dataset_id"], dataset_id)
            self.assertEqual(json.loads((s._machine_dir(s._item(st["id"]),"samples") / "revisions" / "S-0001.r000002.json").read_text(encoding="utf-8"))["dataset_id"], dataset_id)

            current_sample = json.loads((s._machine_dir(s._item(st["id"]), "samples") / "S-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(current_sample["dataset_id"], dataset_id)
            self.assertEqual(current_sample["revision"], 2)
            self.assertEqual(current_sample["snapshot_path"], revised["snapshot_path"])
            overview = (Path(st["folder_path"]) / "样本总览.md").read_text(encoding="utf-8")
            self.assertIn("S-0001", overview)
            self.assertNotIn("研究图快照", overview)
            self.assertFalse(list((s._machine_dir(s._item(st["id"]),"snapshots")).glob("*.svg")))

    def test_existing_wind_and_mt4_dataset_ids_remain_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = Store(root, root / "store"); st = s.create("legacy sources")
            for i, dataset_id in enumerate(("wind:LC.GFE:240m:96be8c0cbf6c01f69906", "mt4:EURUSD:1h:fedcba9876543210"), start=1):
                payload = sample(i)
                payload["dataset_id"] = dataset_id
                payload["dataset_snapshot"]["dataset_id"] = dataset_id
                saved = s.add_sample(st["id"], payload)
                self.assertEqual(saved["dataset_id"], dataset_id)

    def test_dataset_id_rejects_paths_and_trailing_newline(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = Store(root, root / "store"); st = s.create("invalid ids")
            for dataset_id in ("wind:../outside", "wind:LC.GFE:60m:bad/id", "wind:LC.GFE:60m:v1\n"):
                payload = sample()
                payload["dataset_id"] = dataset_id
                with self.subTest(dataset_id=repr(dataset_id)), self.assertRaisesRegex(ValueError, "invalid dataset_id"):
                    s.add_sample(st["id"], payload)

    def test_current_sample_revisions_are_immutable_and_new_batches_are_disabled(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = Store(root, root / "store")
            strategy = s.create("S型/原型"); self.assertEqual(strategy["id"], "STR-V2-0001")
            a = s.add_sample(strategy["id"], sample())
            self.assertTrue(list(s._machine_dir(s._item(strategy["id"]),"datasets").glob("ds-v1-*.json")))
            s.add_sample(strategy["id"], sample(2))
            with self.assertRaisesRegex(ValueError, "new research batches are disabled"):
                s.batch(strategy["id"])
            s2 = Store(root, root / "store"); self.assertEqual(len(s2.samples("STR-V2-0001")), 2)
            s2.update_sample("STR-V2-0001", a["id"], {"note": "edited"})
            revisions = list((s._machine_dir(s._item(strategy["id"]),"samples") / "revisions").glob("S-0001.r*.json")); self.assertEqual(len(revisions), 2)
            s2.delete_sample("STR-V2-0001", a["id"]); self.assertEqual(len(s2.samples("STR-V2-0001")), 1); self.assertEqual(len(s2.samples("STR-V2-0001", True)), 2)
            latest = json.loads((s._machine_dir(s._item(strategy["id"]), "samples") / "S-0001.json").read_text(encoding="utf-8"))
            self.assertTrue(latest["deleted"])
            self.assertEqual(latest["revision"], 3)

    def test_snapshot_versions_and_entry_modes_are_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = Store(root, root / "store"); st = s.create("modes")
            a = sample(); a["entry_price_mode"] = "open"; a["dataset_snapshot"]["bars"][0]["close"] = 11
            first = s.add_sample(st["id"], a); old_path = root / first["snapshot_path"]
            b = sample(2); b["dataset_snapshot"]["bars"][0]["close"] = 99
            second = s.add_sample(st["id"], b); self.assertNotEqual(first["snapshot_path"], second["snapshot_path"])
            self.assertEqual(json.loads(old_path.read_text(encoding="utf-8"))["bars"][0]["close"], 11)
            with self.assertRaisesRegex(ValueError, "frozen snapshot failed"):
                s.update_sample(st["id"], second["id"], {"dataset_snapshot": {"bars": [{"close": 123}]}, "entry_price_mode": "close"})
            current = s.samples(st["id"])[1]; self.assertEqual(current["revision"], 1); self.assertEqual(current["snapshot_path"], second["snapshot_path"]); self.assertTrue((root / current["snapshot_path"]).exists())
            samples = {item["id"]: item for item in s.samples(st["id"])}
            self.assertEqual(samples[first["id"]]["entry_price_mode"], "open")
            self.assertEqual(samples[second["id"]]["entry_price_mode"], "close")
            text = s.markdown_path(s._item(st["id"])).read_text(encoding="utf-8")
            self.assertNotIn("entry_price_mode", text)

if __name__ == "__main__": unittest.main()
