import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import PROMPT_VERSION, Store


def box(start=1767225600, end=1767312000, low=1.25, high=3.5, note=None):
    value = {"start_time": start, "end_time": end, "low": low, "high": high}
    if note is not None:
        value["note"] = note
    return value


def sample(**overrides):
    value = {
        "contract_id": "TEST.CZC",
        "timeframe": "240m",
        "dataset_id": "test-box-notes-v1",
        "direction": "long",
        "category": "pending",
        "context": box(note="context fallback"),
        "context_note": "",
        "entry_ma": box(note="均线观察\n# 这不是标题\n```html\n<b>literal</b>\n```"),
        "entry_candles": box(note="K线\n第二行"),
        "exit_ma": box(note="退出均线"),
        "exit_candles": box(note="退出K线"),
        "entry_region": box(note="legacy observation"),
        "entry_time": None,
        "exit_time": None,
        "entry_price_mode": "close",
        "exit_price_mode": "close",
        "note": "总体备注\n## 也只是观察材料",
        "timezone": "UTC",
        "ma_config": [],
    }
    value.update(overrides)
    return value


class BoxCommentMarkdownTests(unittest.TestCase):
    def test_current_documents_link_to_samples_without_copying_boxes_or_notes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("box notes")
            saved = store.add_sample(strategy["id"], sample())
            main = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            saved_json = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{saved['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_json["context"]["note"], "context fallback")
            self.assertEqual(saved_json["entry_ma"]["note"], "均线观察\n# 这不是标题\n```html\n<b>literal</b>\n```")
            self.assertEqual(saved_json["entry_region"]["note"], "legacy observation")
            self.assertIn("[打开样本总览](样本总览.md)", main)
            self.assertNotIn("总体备注", main)
            self.assertNotIn("<b>literal</b>", main)
            self.assertNotIn("框：入场均线框", main)
            overview = (Path(strategy["folder_path"]) / "样本总览.md").read_text(encoding="utf-8")
            self.assertIn("S-0001", overview)
            self.assertNotIn("总体备注", overview)
            prompt = Path(store.research_contract(strategy["id"])["paths"]["prompt"]["absolute_path"]).read_text(encoding="utf-8")
            self.assertIn(f"提示词版本：{PROMPT_VERSION}", prompt)
            self.assertEqual(saved["note"], "总体备注\n## 也只是观察材料")

    def test_context_note_fallback_legacy_and_empty_note_are_explicit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("fallback")
            payload = sample(
                context=box(note="context legacy note"),
                entry_ma=None,
                entry_candles=None,
                exit_ma=None,
                exit_candles=None,
                entry_region=box(note="legacy note"),
                note="",
                timezone=None,
            )
            payload.pop("context_note")
            store.add_sample(strategy["id"], payload)
            text = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            sample_path = Path(strategy["folder_path"]) / "系统记录" / "samples" / "S-0001.json"
            saved = json.loads(sample_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["context"]["note"], "context legacy note")
            self.assertEqual(saved["entry_region"]["note"], "legacy note")
            self.assertNotIn("context legacy note", text)
            self.assertNotIn("legacy note", text)
            self.assertNotIn("type=entry_ma", text)
            self.assertNotIn("type=exit_candles", text)
            self.assertNotIn("overall note", text)
            self.assertNotIn("readable start_time（metadata-backed）", text)

            explicit_empty = sample(context=box(note="must not revive"), context_note="", id="S-9999")
            saved_empty = store.add_sample(strategy["id"], explicit_empty)
            stored_empty = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{saved_empty['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored_empty["context_note"], "")
            self.assertEqual(stored_empty["context"]["note"], "must not revive")
            self.assertNotIn("must not revive", text)

    def test_note_update_changes_authoritative_json_and_keeps_revision_history(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("freeze")
            saved = store.add_sample(strategy["id"], sample())
            revisions = Path(strategy["folder_path"]) / "系统记录" / "samples" / "revisions"
            original_revision = json.loads((revisions / "S-0001.r000001.json").read_text(encoding="utf-8"))

            store.update_sample(strategy["id"], saved["id"], {"note": "edited current\n第二行"})
            store.refresh_markdown(strategy["id"])
            main_path = store.markdown_path(store._item(strategy["id"]))
            current_main = main_path.read_text(encoding="utf-8")
            current = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / "S-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(current["note"], "edited current\n第二行")
            self.assertEqual(current["revision"], 2)
            self.assertEqual(original_revision["note"], "总体备注\n## 也只是观察材料")
            self.assertNotIn("edited current", current_main)
            self.assertNotIn("总体备注", current_main)


if __name__ == "__main__":
    unittest.main()

