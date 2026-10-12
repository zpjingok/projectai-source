import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from schema import validate_structure
from server import enrich_sample
from store import Store


def base_sample(**overrides):
    value = {
        "contract_id": "TEST.CZC",
        "timeframe": "240m",
        "dataset_id": "stop-line-v1",
        "direction": "long",
        "category": "pending",
        "context": {"start_time": 1, "end_time": 3, "low": 1, "high": 4},
        "entry_ma": None,
        "entry_candles": None,
        "exit_ma": None,
        "exit_candles": None,
        "entry_region": None,
        "entry_time": None,
        "exit_time": None,
        "entry_price_mode": "close",
        "exit_price_mode": "close",
        "ma_config": [],
        "entry_stop_loss": {"start_time": 1, "end_time": 3, "price": 1.5, "note": "止损依据\n保留原文"},
        "dataset_snapshot": {
            "dataset_id": "stop-line-v1",
            "contract_id": "TEST.CZC",
            "timeframe": "240m",
            "source": "isolated-test",
            "bars": [
                {"time": 1, "open": 2, "high": 3, "low": 1, "close": 2.5, "is_complete": True},
                {"time": 2, "open": 2.5, "high": 4, "low": 2, "close": 3, "is_complete": True},
                {"time": 3, "open": 3, "high": 5, "low": 2.5, "close": 4, "is_complete": True},
            ],
        },
    }
    value.update(overrides)
    return value


class StopLossLineTests(unittest.TestCase):
    def test_optional_line_is_structurally_valid_and_can_stand_alone(self):
        payload = base_sample(
            context={"start_time": 1, "end_time": 3, "low": 1, "high": 4},
            entry_stop_loss={"start_time": 1, "end_time": 3, "price": 1.5},
        )
        validate_structure(payload)
        payload["entry_ma"] = None
        payload["entry_candles"] = None
        payload["entry_region"] = None
        validate_structure(payload)

    def test_enrich_sample_requires_real_ordered_bar_endpoints(self):
        payload = base_sample()
        data = payload.pop("dataset_snapshot")
        self.assertEqual(enrich_sample(payload, data)["entry_stop_loss"]["price"], 1.5)
        payload["entry_stop_loss"] = {"start_time": 3, "end_time": 1, "price": 1.5}
        with self.assertRaisesRegex(ValueError, "invalid entry_stop_loss range"):
            enrich_sample(payload, data)
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 99, "price": 1.5}
        with self.assertRaisesRegex(ValueError, "entry_stop_loss endpoint"):
            enrich_sample(payload, data)

    def test_candle_snap_requires_reference_and_matches_raw_ohlc(self):
        payload = base_sample()
        data = payload.pop("dataset_snapshot")
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 1, "price_source": "low", "reference_time": 1}
        saved = enrich_sample(payload, data)
        self.assertEqual(saved["entry_stop_loss"]["price_source"], "low")
        self.assertEqual(saved["entry_stop_loss"]["reference_time"], 1)
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 2, "price_source": "open", "reference_time": 1}
        self.assertEqual(enrich_sample(payload, data)["entry_stop_loss"]["price"], 2)
        payload["entry_stop_loss"]["price"] = 2.01
        with self.assertRaisesRegex(ValueError, "price does not match reference open"):
            enrich_sample(payload, data)
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 1, "price_source": "low"}
        with self.assertRaisesRegex(ValueError, "reference_time"):
            enrich_sample(payload, data)

    def test_close_snap_is_exact_and_requires_a_completed_reference_bar(self):
        payload = base_sample(context=None)
        data = payload.pop("dataset_snapshot")
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 2.5, "price_source": "close", "reference_time": 1}
        saved = enrich_sample(payload, data)
        self.assertEqual(saved["entry_stop_loss"]["price_source"], "close")
        self.assertEqual(saved["entry_stop_loss"]["reference_time"], 1)
        payload["entry_stop_loss"]["price"] = 2.51
        with self.assertRaisesRegex(ValueError, "price does not match reference close"):
            enrich_sample(payload, data)
        payload["entry_stop_loss"]["price"] = 2.5
        data["bars"][0]["is_complete"] = False
        with self.assertRaisesRegex(ValueError, "reference bar is incomplete"):
            enrich_sample(payload, data)

    def test_context_is_optional_but_is_not_a_research_annotation_by_itself(self):
        payload = base_sample(context=None, entry_stop_loss=None, entry_time=2)
        validate_structure(payload)
        payload["entry_time"] = None
        payload["context"] = {"start_time": 1, "end_time": 3, "low": 1, "high": 4}
        with self.assertRaisesRegex(ValueError, "at least one research frame"):
            validate_structure(payload)
        payload["context"] = None
        with self.assertRaisesRegex(ValueError, "at least one research frame"):
            validate_structure(payload)

    def test_high_source_and_manual_source_are_anchored_to_completed_reference(self):
        payload = base_sample()
        data = payload.pop("dataset_snapshot")
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 4, "price_source": "high", "reference_time": 2}
        saved = enrich_sample(payload, data, allow_legacy_unanchored=False)
        self.assertEqual(saved["entry_stop_loss"]["price_source"], "high")
        self.assertEqual(saved["entry_stop_loss"]["reference_time"], 2)
        payload["entry_stop_loss"]["price"] = 4.01
        with self.assertRaisesRegex(ValueError, "price does not match reference high"):
            enrich_sample(payload, data, allow_legacy_unanchored=False)
        payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 3.7, "price_source": "manual", "reference_time": 2}
        saved = enrich_sample(payload, data, allow_legacy_unanchored=False)
        self.assertEqual(saved["entry_stop_loss"]["reference_time"], 2)
        payload["entry_stop_loss"].pop("reference_time")
        with self.assertRaisesRegex(ValueError, "reference_time"):
            enrich_sample(payload, data, allow_legacy_unanchored=False)

    def test_new_line_cannot_use_legacy_unanchored_bypass_but_old_line_can_stay_unchanged(self):
        payload = base_sample()
        data = payload.pop("dataset_snapshot")
        with self.assertRaisesRegex(ValueError, "reference_time"):
            enrich_sample(payload, data, allow_legacy_unanchored=False)
        self.assertEqual(enrich_sample(payload, data)["entry_stop_loss"]["price_source"], "manual")

    def test_sample_revision_markdown_and_frozen_svg_keep_line_and_note(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("stop line")
            saved = store.add_sample(strategy["id"], base_sample())
            sample_path = store._machine_dir(store._item(strategy["id"]),"samples") / f"{saved['id']}.json"
            stored = json.loads(sample_path.read_text(encoding="utf-8"))
            self.assertEqual(stored["entry_stop_loss"]["price"], 1.5)
            self.assertEqual(stored["entry_stop_loss"]["note"], "止损依据\n保留原文")
            self.assertTrue((store._machine_dir(store._item(strategy["id"]),"samples") / "revisions" / "S-0001.r000001.json").exists())
            svg = root / stored["chart_snapshot_path"]
            svg_text = svg.read_text(encoding="utf-8")
            self.assertIn("ENTRY STOP-LOSS", svg_text)
            self.assertIn("stroke=\"#dc2626\"", svg_text)
            markdown = store.markdown_path(store._item(strategy["id"])).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", markdown)
            self.assertNotIn("止损依据", markdown)
            self.assertEqual(stored["entry_stop_loss"]["price"], 1.5)
            self.assertEqual(stored["entry_stop_loss"]["price_source"], "manual")
            updated = store.update_sample(strategy["id"], saved["id"], {"entry_stop_loss": {"start_time": 1, "end_time": 2, "price": 1.75, "note": "修订"}})
            self.assertEqual(updated["revision"], 2)
            self.assertTrue((store._machine_dir(store._item(strategy["id"]),"samples") / "revisions" / "S-0001.r000002.json").exists())

    def test_close_line_without_context_round_trips_into_sample_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("close snap without context")
            payload = base_sample(context=None)
            data = payload.pop("dataset_snapshot")
            payload["entry_stop_loss"] = {"start_time": 1, "end_time": 3, "price": 2.5, "price_source": "close", "reference_time": 1}
            enriched = enrich_sample(payload, data)
            saved = store.add_sample(strategy["id"], enriched)
            stored = next(x for x in store.samples(strategy["id"]) if x["id"] == saved["id"])
            self.assertIsNone(stored["context"])
            self.assertEqual(stored["entry_stop_loss"]["price_source"], "close")
            self.assertEqual(stored["entry_stop_loss"]["reference_time"], 1)
            self.assertEqual(stored["entry_stop_loss"]["price"], 2.5)
            markdown = store.markdown_path(strategy).read_text(encoding="utf-8")
            self.assertIn("[打开样本总览]", markdown)
            self.assertNotIn("未标注背景框", markdown)
            self.assertNotIn("收盘价只能在该K线完成时确认", markdown)


if __name__ == "__main__":
    unittest.main()
