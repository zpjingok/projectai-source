import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import Store


def sample_payload():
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
        "note": "FULL SAMPLE NOTE MUST REMAIN IN JSON ONLY",
        "ma_config": {"periods": [3, 5, 10, 20, 35, 50, 60]},
        "ma_segments": [{"id": "seg-1", "period": 20, "start_time": "2026-01-02T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "note": "LONG ATTENTION NOTE MUST REMAIN IN JSON ONLY"}],
        "dataset_snapshot": {"dataset_id": "ds-v1", "bars": [
            {"source_time": "2026-01-01T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11},
            {"source_time": "2026-01-02T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11},
            {"source_time": "2026-01-03T00:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11},
        ]},
    }


class CurrentDocumentsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="current-documents-")
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        self.store = Store(self.project, self.project / "strategy-research-v2")
        self.strategy = self.store.create("compact current documents")
        self.root = Path(self.strategy["folder_path"])

    def tearDown(self):
        self.temp.cleanup()

    def test_legacy_markdown_entry_resolves_to_one_compact_progress_page(self):
        item = self.store._item(self.strategy["id"])
        self.assertEqual(self.store.markdown_path(item), self.store.legacy_markdown_path(item))
        self.assertEqual(self.store.markdown_path(item).name, "研究进度.md")
        self.assertFalse((self.root / "策略说明.md").exists())
        self.assertFalse((self.root / f"{self.strategy['id']}_策略说明.md").exists())
        progress = self.store.markdown_path(item).read_text(encoding="utf-8")
        self.assertIn("研究进度", progress)
        self.assertNotIn('\"history\":', progress)
        self.assertNotIn("旧研究经验摘要正文", progress)
        self.assertIn("旧研究经验摘要（可选", progress)
        self.assertIn("[开始研究](当前研究/开始研究.md)", progress)
        self.assertIn("[打开样本总览](样本总览.md)", progress)

    def test_progress_note_is_brief_and_full_state_is_linked_from_index(self):
        long_note="研究状态细节" * 150
        self.store.update_research_progress(self.strategy["id"],{"status":"reviewing","note":long_note,"artifacts":[]})
        progress=self.store.markdown_path(self.store._item(self.strategy["id"])).read_text(encoding="utf-8")
        self.assertIn("…（内容已截短；完整状态见研究台索引）",progress)
        self.assertNotIn(long_note,progress)
        self.assertIn("[研究台索引](../index.json)",progress)
        self.assertIn("历史成果不会自动启用",progress)

    def _assert_local_markdown_links_exist(self, markdown_path):
        text = markdown_path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            if "://" in target or target.startswith("#"):
                continue
            decoded = target.split("#", 1)[0]
            resolved = (markdown_path.parent / decoded).resolve()
            self.assertTrue(resolved.exists(), f"broken local link in {markdown_path.name}: {target}")

    def test_no_history_links_are_omitted_and_all_emitted_links_exist(self):
        progress_path = self.store.markdown_path(self.store._item(self.strategy["id"]))
        progress = progress_path.read_text(encoding="utf-8")
        self.assertIn("当前有效样本数：0", progress)
        self.assertIn("暂无新研究版本", progress)
        self.assertIn("暂无迁入的旧研究成果", progress)
        self.assertNotIn("[查看历史研究版本]", progress)
        self.assertNotIn("[查看迁入的旧研究成果]", progress)
        self._assert_local_markdown_links_exist(progress_path)
        self._assert_local_markdown_links_exist(self.root / "样本总览.md")

    def test_migrated_history_links_are_present_only_when_targets_exist(self):
        item = self.store._item(self.strategy["id"])
        history = self.root / "系统记录" / "history"
        old_research = history / "r"
        old_research.mkdir(parents=True, exist_ok=True)
        (old_research / "legacy-handoff.md").write_text("historical", encoding="utf-8")
        version_dir = history / "research-versions" / "RV-000001"
        version_dir.mkdir(parents=True)
        (version_dir / "manifest.json").write_text("{}", encoding="utf-8")

        self.store.refresh_markdown(self.strategy["id"])
        progress_path = self.store.markdown_path(item)
        progress = progress_path.read_text(encoding="utf-8")
        self.assertIn("[查看历史研究版本](系统记录/history/research-versions/)", progress)
        self.assertIn("[查看迁入的旧研究成果](系统记录/history/r/)", progress)
        self.assertIn("当前有效样本数：0", progress)
        self._assert_local_markdown_links_exist(progress_path)

    def test_research_refresh_updates_progress_links_after_archiving_ai_authored_result(self):
        contract = self.store.research_contract(self.strategy["id"])
        study_note = Path(contract["paths"]["study_note"]["absolute_path"])
        study_note.write_text("AI 研究成果：完成首轮验证。\n", encoding="utf-8")

        refreshed = self.store.refresh_research(self.strategy["id"])
        progress_path = self.store.markdown_path(self.store._item(self.strategy["id"]))
        progress = progress_path.read_text(encoding="utf-8")
        version_root = self.root / "系统记录" / "history" / "research-versions"
        versions = [p for p in version_root.iterdir() if p.is_dir()]
        self.assertEqual(len(versions), 1)
        self.assertIn("[查看历史研究版本](系统记录/history/research-versions/)", progress)
        self.assertIn(f"当前有效样本数：{refreshed['sample_index_count']}", progress)
        self._assert_local_markdown_links_exist(progress_path)

        self.store.refresh_research(self.strategy["id"])
        self.assertEqual(len([p for p in version_root.iterdir() if p.is_dir()]), 1)

    def test_sample_json_is_authoritative_and_indexes_are_compact(self):
        saved = self.store.add_sample(self.strategy["id"], sample_payload())
        refreshed = self.store.refresh_research(self.strategy["id"])
        index_path = Path(refreshed["paths"]["sample_index"]["absolute_path"])
        index = json.loads(index_path.read_text(encoding="utf-8"))
        row = index["samples"][0]
        self.assertEqual(set(row), {"id", "revision", "purpose", "main_judgment_time", "contract_id", "timeframe", "dataset_id", "sample_path", "ma_attention"})
        self.assertEqual(row["ma_attention"], [{"id": "seg-1", "period": 20, "start_time": "2026-01-02T00:00:00Z", "end_time": "2026-01-03T00:00:00Z", "semantic_role": "unclassified"}])
        self.assertNotIn("note", row)
        self.assertNotIn("context", row)
        self.assertNotIn("process_stages", row)
        sample_file = self.root / row["sample_path"]
        canonical = json.loads(sample_file.read_text(encoding="utf-8"))
        self.assertEqual(canonical["note"], "FULL SAMPLE NOTE MUST REMAIN IN JSON ONLY")
        self.assertEqual(canonical["ma_segments"][0]["note"], "LONG ATTENTION NOTE MUST REMAIN IN JSON ONLY")
        overview = (self.root / "样本总览.md").read_text(encoding="utf-8")
        self.assertIn("S-0001", overview)
        self.assertIn("revision 1", overview)
        self.assertNotIn("FULL SAMPLE NOTE", overview)
        self.assertNotIn("LONG ATTENTION NOTE", overview)

    def test_new_batches_are_rejected_and_legacy_strategy_needs_migration(self):
        with self.assertRaisesRegex(ValueError, "new research batches are disabled"):
            self.store.batch(self.strategy["id"])
        data = self.store._load()
        data["strategies"][self.strategy["id"]].pop("storage_layout")
        data["strategies"][self.strategy["id"]]["storage_generation"] = "v2"
        self.store._save(data)
        shutil.rmtree(self.root / "系统记录")
        shutil.rmtree(self.root / "当前研究")
        progress_path = Path(self.store.refresh_markdown(self.strategy["id"]))
        progress_text = progress_path.read_text(encoding="utf-8")
        self.assertIn("\n", progress_text)
        self.assertNotIn("\\n", progress_text)
        with self.assertRaisesRegex(ValueError, "migration_required"):
            self.store.research_contract(self.strategy["id"])
        with self.assertRaisesRegex(ValueError, "migration_required"):
            self.store.refresh_research(self.strategy["id"])
        with self.assertRaisesRegex(ValueError, "migration_required"):
            self.store.batch(self.strategy["id"])
        self.assertFalse((self.root / "系统记录").exists())

    def test_existing_batch_json_can_be_read_without_batch_creation(self):
        history = {"batch_id": "B-20260101T000000.000000Z-abcdef123456", "samples": [{"id": "S-0001"}]}
        batch_dir = self.store._machine_dir(self.store._item(self.strategy["id"]), "batches")
        batch_dir.mkdir(parents=True, exist_ok=True)
        (batch_dir / f"{history['batch_id']}.json").write_text(json.dumps(history), encoding="utf-8")
        self.assertEqual(self.store.read_batch(self.strategy["id"], history["batch_id"]), history)


if __name__ == "__main__":
    unittest.main()
