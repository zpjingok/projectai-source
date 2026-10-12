import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from schema import normalize_sample, validate_structure
from server import enrich_sample, prepare_copied_sample
from store import Store


def data():
    rows = []
    for i, (o, c) in enumerate(((10, 11), (11, 12), (12, 13))):
        rows.append({"time": f"t{i}", "source_time": f"t{i}", "open": o, "high": c + 1, "low": o - 1, "close": c, "is_complete": True})
    return {"dataset_id": "mt4:X:1d:v1", "contract_id": "mt4:X", "symbol": "X", "timeframe": "1d", "source": "MT4 test fixture", "bars": rows, "time_basis": "Asia/Shanghai"}


def base_payload():
    return {
        "contract_id": "mt4:X", "timeframe": "1d", "dataset_id": "mt4:X:1d:v1", "direction": "long", "category": "pending",
        "context": {"start_time": "t0", "end_time": "t2", "low": 9, "high": 14},
        "entry_ma": {"start_time": "t0", "end_time": "t1", "low": 9, "high": 13},
        "entry_candles": None, "exit_ma": None, "exit_candles": None,
        "entry_time": "t0", "exit_time": "t1", "entry_price_mode": "open", "exit_price_mode": "close",
        "direction": "long", "ma_config": [],
    }


class SchemaV2Tests(unittest.TestCase):
    def test_legacy_alias_and_explicit_null(self):
        self.assertEqual(normalize_sample({"decision_time": "t1"})["entry_time"], "t1")
        self.assertIsNone(normalize_sample({"decision_time": "t1", "entry_time": None})["entry_time"])

    def test_enrich_derives_both_prices_and_cutoffs(self):
        result = enrich_sample(base_payload(), data())
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["entry_price"], 10.0)
        self.assertEqual(result["exit_price"], 12.0)
        self.assertEqual(result["entry_feature_cutoff"], "previous_completed_bar_plus_open")
        self.assertEqual(result["exit_feature_cutoff"], "decision_bar_close")
        self.assertIn("aggregation_policy", result["dataset_snapshot"])

    def test_same_bar_open_to_close_is_allowed_but_zero_time_is_not(self):
        p = base_payload(); p["exit_time"] = "t0"; p["exit_price_mode"] = "close"
        self.assertEqual(enrich_sample(p, data())["exit_price"], 11.0)
        p["entry_price_mode"] = "close"
        with self.assertRaisesRegex(ValueError, "later"):
            enrich_sample(p, data())

    def test_exit_only_is_allowed_without_pnl_inference(self):
        p = base_payload(); p["entry_time"] = None; p["entry_price_mode"] = "close"
        result = enrich_sample(p, data())
        self.assertIsNone(result["entry_price"])
        self.assertEqual(result["exit_price"], 12.0)

    def test_strategy_purpose_current_json_and_immutable_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "store"); strategy = store.create("退出形态", "exit")
            self.assertIn("离场研究", strategy["folder"])
            sample = store.add_sample(strategy["id"], {**base_payload(), "dataset_snapshot": data()})
            saved = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{sample['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["purpose"], "exit")
            self.assertEqual(saved["schema_version"], 2)
            self.assertEqual(saved["snapshot_path"], sample["snapshot_path"])
            md = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", md)
            self.assertNotIn("displaySma", md)
            with self.assertRaisesRegex(ValueError, "new research batches are disabled"):
                store.batch(strategy["id"])
            with self.assertRaisesRegex(ValueError, "immutable"):
                store.update_sample(strategy["id"], sample["id"], {"timeframe": "5m"})

    def test_copy_uses_original_snapshot_without_live_bars(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "store"); strategy = store.create("copy")
            source = store.add_sample(strategy["id"], enrich_sample({**base_payload(), "dataset_snapshot": data()}, data()))
            source_path = root / source["snapshot_path"]
            before = source_path.read_bytes()
            request = {**base_payload(), "copy_from_sample_id": source["id"], "note": "copied", "dataset_snapshot": {"bars": []}}
            with patch("server.bars", side_effect=AssertionError("live bars must not be read")):
                copied_payload, trusted = prepare_copied_sample(store, strategy["id"], request)
                copied = store.add_sample(strategy["id"], enrich_sample(copied_payload, trusted))
            self.assertEqual(copied["copied_from_sample_id"], source["id"])
            self.assertEqual(copied["entry_price"], source["entry_price"])
            copied_snapshot = json.loads((root / copied["snapshot_path"]).read_text(encoding="utf-8"))
            self.assertEqual(copied_snapshot["bars"], data()["bars"])
            self.assertEqual(source_path.read_bytes(), before)

    def test_add_position_annotations_validate_and_save_as_schema_two(self):
        payload = {
            **base_payload(),
            "entry_time": None,
            "exit_time": None,
            "context": None,
            "entry_ma": None,
            "entry_candles": None,
            "add_position_points": [
                {"id": "add-1", "time": "t0", "price": 11, "price_source": "close", "reference_time": "t0", "note": "first add"},
                {"id": "add-2", "time": "t1", "price": 10, "price_source": "low", "reference_time": "t1", "note": "second add"},
            ],
            "add_position_stop_losses": [
                {"id": "add-stop-1", "start_time": "t0", "end_time": "t2", "price": 8, "price_source": "manual", "reference_time": "t1", "note": "risk line one"},
                {"id": "add-stop-2", "start_time": "t1", "end_time": "t2", "price": 13, "price_source": "close", "reference_time": "t2", "note": "risk line two"},
            ],
        }
        enriched = enrich_sample(payload, data())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); store = Store(root, root / "store"); strategy = store.create("add only")
            saved = store.add_sample(strategy["id"], {**enriched, "dataset_snapshot": data()})
            self.assertEqual(saved["schema_version"], 2)
            self.assertEqual(len(saved["add_position_points"]), 2)
            self.assertEqual(saved["add_position_points"][0]["reference_time"], "t0")
            self.assertEqual(len(saved["add_position_stop_losses"]), 2)
            self.assertEqual(saved["add_position_stop_losses"][1]["id"], "add-stop-2")
            svg = (root / saved["chart_snapshot_path"]).read_text(encoding="utf-8")
            self.assertIn("加仓 1", svg)
            self.assertIn("加仓 2", svg)
            self.assertIn("加仓止损点（历史标注） 1", svg)
            self.assertIn("加仓止损点（历史标注） 2", svg)
            self.assertIn(strategy["id"], svg)
            markdown = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", markdown)
            self.assertNotIn("加仓点：2", markdown)
            authoritative = json.loads((Path(strategy["folder_path"]) / "系统记录" / "samples" / f"{saved['id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(authoritative["add_position_points"], saved["add_position_points"])
            self.assertEqual(authoritative["add_position_stop_losses"], saved["add_position_stop_losses"])
            revised = store.update_sample(strategy["id"], saved["id"], {"add_position_points": [{**saved["add_position_points"][0], "note": "revised point"}, saved["add_position_points"][1]]})
            self.assertEqual(revised["revision"], 2)
            self.assertIn("add_position_points", [change["field"] for change in revised["correction_history"][-1]["changes"]])
            copy_request = {**base_payload(), "copy_from_sample_id": saved["id"], "add_position_points": saved["add_position_points"], "add_position_stop_losses": saved["add_position_stop_losses"]}
            copied_payload, trusted = prepare_copied_sample(store, strategy["id"], copy_request)
            copied = store.add_sample(strategy["id"], enrich_sample(copied_payload, trusted))
            self.assertEqual(copied["add_position_points"], saved["add_position_points"])
            self.assertEqual(copied["add_position_stop_losses"], saved["add_position_stop_losses"])

    def test_add_position_point_price_and_unique_ids_are_enforced(self):
        p = {**base_payload(), "add_position_points": [{"id": "dup", "time": "t0", "price": 999, "price_source": "close", "reference_time": "t0"}]}
        with self.assertRaisesRegex(ValueError, "does not match reference close"):
            enrich_sample(p, data())
        p["add_position_points"][0]["price"] = 11
        p["add_position_stop_losses"] = [{"id": "dup", "start_time": "t0", "end_time": "t1", "price": 8, "price_source": "manual", "reference_time": "t1"}]
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_structure(enrich_sample(p, data()))

    def test_add_position_point_supports_all_ohlc_sources_and_rejects_incomplete_bar(self):
        prices = {"open": 11, "high": 13, "low": 10, "close": 12}
        for source, price in prices.items():
            with self.subTest(source=source):
                p = {**base_payload(), "add_position_points": [{"id": f"point-{source}", "time": "t1", "price": price, "price_source": source, "reference_time": "t1"}]}
                self.assertEqual(enrich_sample(p, data())["add_position_points"][0]["price"], price)
        incomplete = data(); incomplete["bars"][1]["is_complete"] = False
        p = {**base_payload(), "add_position_points": [{"id": "incomplete", "time": "t1", "price": 12, "price_source": "close", "reference_time": "t1"}]}
        with self.assertRaisesRegex(ValueError, "incomplete"):
            enrich_sample(p, incomplete)

    def test_supplemental_entry_linked_stop_is_directional_and_frozen_bar_validated(self):
        point = {"id": "supp-1", "time": "t1", "price": 12, "price_source": "close", "reference_time": "t1", "annotation_role": "supplemental_entry"}
        stop = {"id": "stop-1", "point_id": "supp-1", "source": "auto", "start_time": "t1", "end_time": "t2", "price": 10, "price_source": "low", "reference_time": "t1"}
        p = {**base_payload(), "entry_time": None, "exit_time": None, "add_position_points": [point], "add_position_stop_losses": [stop]}
        enriched = enrich_sample(p, data())
        validate_structure(enriched)
        self.assertEqual(enriched["add_position_stop_losses"][0]["point_id"], "supp-1")
        p["direction"] = "short"
        with self.assertRaisesRegex(ValueError, "automatic price does not match linked point high"):
            enrich_sample(p, data())
        p["add_position_stop_losses"] = [{**stop, "source": "manual", "price_source": "manual", "price": 7}]
        p["add_position_stop_losses"][0]["reference_time"] = "t0"
        with self.assertRaisesRegex(ValueError, "anchor does not match its linked point"):
            enrich_sample(p, data())

    def test_linked_stop_relationship_is_single_and_preserves_legacy_unlinked_lines(self):
        p = {**base_payload(), "add_position_points": [{"id": "supp-1", "time": "t1", "price": 12, "price_source": "close", "reference_time": "t1", "annotation_role": "supplemental_entry"}], "add_position_stop_losses": [
            {"id": "stop-1", "point_id": "supp-1", "source": "manual", "start_time": "t1", "end_time": "t2", "price": 7, "price_source": "manual", "reference_time": "t1"},
            {"id": "stop-2", "point_id": "supp-1", "source": "manual", "start_time": "t1", "end_time": "t2", "price": 6, "price_source": "manual", "reference_time": "t1"},
        ]}
        with self.assertRaisesRegex(ValueError, "at most one linked stop"):
            validate_structure(enrich_sample(p, data()))
        legacy = {**base_payload(), "add_position_points": [{"id": "old-p", "time": "t1", "price": 12, "price_source": "close", "reference_time": "t1"}], "add_position_stop_losses": [{"id": "old-stop", "start_time": "t1", "end_time": "t2", "price": 7, "price_source": "manual", "reference_time": "t1"}]}
        normalized = normalize_sample(legacy)
        self.assertNotIn("annotation_role", normalized["add_position_points"][0])
        self.assertNotIn("point_id", normalized["add_position_stop_losses"][0])
        validate_structure(enrich_sample(normalized, data()))


if __name__ == "__main__":
    unittest.main()
