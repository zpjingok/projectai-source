import json, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from store import Store

class StoreTests(unittest.TestCase):
    def test_strategy_rename_keeps_stable_folder_and_updates_markdown(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); store = Store(root, root / "strategies")
            strategy = store.create("原名称")
            folder = root / strategy["folder"]
            renamed = store.rename(strategy["id"], "新名称")
            self.assertEqual(renamed["name"], "新名称")
            self.assertEqual(renamed["folder"], strategy["folder"])
            self.assertTrue(folder.exists())
            self.assertIn("新名称", store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8"))

    def test_strategy_delete_removes_active_catalog_but_keeps_folder(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); s=Store(root, root/"strategies"); x=s.create("待删除")
            folder=root/x["folder"]
            deleted=s.delete_strategy(x["id"])
            self.assertEqual(deleted["id"], x["id"])
            self.assertEqual(s.list(), [])
            self.assertTrue(folder.exists())

    def test_strategy_full_batch_and_soft_delete(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); s=Store(root, root/"strategies"); x=s.create("S型")
            box={"start_time":"2026-01-01","end_time":"2026-01-03","low":1,"high":3}
            sample=s.add_sample(x["id"], {"contract_id":"wind:SH611.CZC","timeframe":"1d","dataset_id":"wind:SH611.CZC:1d:test","direction":"long","category":"positive","context":box,"entry_region":box,"decision_time":None,"entry_price_mode":"close","ma_config":[],"note":"均线收敛"})
            with self.assertRaisesRegex(ValueError, "new research batches are disabled"):
                s.batch(x["id"])
            self.assertTrue(s.markdown_path(s._item(x["id"])).exists())
            s.delete_sample(x["id"],sample["id"]); saved=json.loads((s._machine_dir(s._item(x["id"]),"samples")/f"{sample['id']}.json").read_text(encoding="utf-8")); self.assertTrue(saved["deleted"])
