import csv
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter as adapter


class TianqinAdapterTests(unittest.TestCase):
    def setUp(self):
        adapter.clear_caches()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "research-ui").mkdir()
        (self.root / "market-data" / "catalog").mkdir(parents=True)
        (self.root / "market-data" / "curated" / "tianqin").mkdir(parents=True)
        self.catalog_path = self.root / "market-data" / "catalog" / "tianqin-index.json"

    def tearDown(self):
        adapter.clear_caches()
        self.temp.cleanup()

    def write_bars(self, relative_path, close, *, gap_before="false", extra=None):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                "time", "open", "high", "low", "close", "volume", "open_interest",
                "is_complete", "gap_before", "trading_date", "serial_id", "known_time", "source_run",
                "calendar_status", "timestamp_ns", "bar_start", "bar_end", "available_at", "native",
                "aggregation_policy", "rule_version", "parent_versions", "components_count",
            ])
            writer.writeheader()
            writer.writerow({
                "time": "2026-09-21T09:00:00+08:00", "open": close - 1, "high": close + 1,
                "low": close - 2, "close": close, "volume": 12, "open_interest": 34,
                "is_complete": "true", "gap_before": gap_before, "trading_date": "2026-09-21",
                "serial_id": "serial-1", "known_time": "2026-09-21T09:01:00+08:00", "source_run": "run-1",
                "calendar_status": "open", "timestamp_ns": "1799974800000000000",
                **(extra or {}),
            })
        return path

    def publish(self, relative_path, *, status="research_available", flags=None, version="v1"):
        self.write_bars(relative_path, 101)
        manifest = "market-data/curated/tianqin/manifest.json"
        (self.root / manifest).write_text(json.dumps({"status": status}), encoding="utf-8")
        self.catalog_path.write_text(json.dumps({
            "schema": "tianqin_index_catalog/v1",
            "datasets": [{
                "source": "Tianqin", "symbol": "KQ.i@DCE.p", "name": "棕榈油加权指数",
                "frequency": "60m", "path": relative_path, "manifest": manifest,
                "version": version, "count": 1, "first": "2026-09-21T09:00:00+08:00",
                "last": "2026-09-21T09:00:00+08:00", "status": status,
                "review_flags": flags or [], "series_kind": "weighted_index",
                "aggregation_policy": "supplier_native_clock", "enabled": True,
            }],
        }, ensure_ascii=False), encoding="utf-8")

    def test_catalog_contract_and_native_metadata_are_exposed(self):
        self.assertEqual(len(adapter.PERIODS), 22)
        self.assertEqual(set(adapter.PERIODS), {
            "1m", "5m", "15m", "30m", "60m", "120m", "240m", "1d",
            "3m", "10m", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo",
            "s30m", "s60m", "s120m", "s240m",
        })
        self.publish("market-data/curated/tianqin/palm-60m.csv", flags=["clock_review"])
        self.write_bars("market-data/curated/tianqin/palm-60m.csv", 101, gap_before="true")
        contract = next(row for row in adapter.contracts(self.root) if row["id"] == "tianqin:KQ.i@DCE.p")
        self.assertEqual(contract["source"], "Tianqin")
        self.assertEqual(contract["time_basis"], "Asia/Shanghai")
        self.assertEqual(contract["timeframes"], ["60m"])
        self.assertEqual(contract["period_status"]["60m"], "available")

        result = adapter.bars(self.root, "KQ.i@DCE.p", "1h", contract_id="tianqin:KQ.i@DCE.p")
        self.assertEqual(result["dataset_id"].split(":", 1)[0], "tianqin")
        self.assertEqual(result["contract_id"], "tianqin:KQ.i@DCE.p")
        self.assertEqual(result["timeframe"], "60m")
        self.assertEqual(result["status"], "research_available")
        self.assertEqual(result["review_flags"], ["clock_review"])
        self.assertEqual(result["source_metadata"]["version"], "v1")
        self.assertEqual(result["source_metadata"]["count"], 1)
        self.assertEqual(result["aggregation_policy"], {
            "native": True, "policy": "supplier_native_clock", "series_kind": "weighted_index",
        })
        bar = result["bars"][0]
        self.assertEqual(bar["gap_before"], True)
        self.assertEqual(bar["trading_date"], "2026-09-21")
        self.assertEqual(bar["serial_id"], "serial-1")
        self.assertEqual(bar["known_time"], "2026-09-21T09:01:00+08:00")
        self.assertEqual(bar["source_run"], "run-1")
        self.assertEqual(datetime.fromtimestamp(bar["time"], timezone.utc).strftime("%Y-%m-%d %H:%M"), "2026-09-21 09:00")
        self.assertEqual(bar["source_time"], "2026-09-21T09:00:00+08:00")
        self.assertEqual(bar["calendar_status"], "open")
        self.assertEqual(bar["timestamp_ns"], "1799974800000000000")

    def test_csv_and_catalog_replacement_invalidate_cached_bars(self):
        first_path = "market-data/curated/tianqin/first.csv"
        self.publish(first_path)
        with patch.object(adapter, "_read_csv_normalized", wraps=adapter._read_csv_normalized) as read_csv:
            first = adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p")
            manifest_path = self.root / "market-data" / "curated" / "tianqin" / "manifest.json"
            manifest_path.write_text(json.dumps({"status": "revised", "revision": 2}), encoding="utf-8")
            adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p")
            self.assertEqual(read_csv.call_count, 2)

            self.write_bars(first_path, 111)
            changed_csv = adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p")
            self.assertEqual(read_csv.call_count, 3)
            self.assertEqual(changed_csv["bars"][0]["close"], 111)
            self.assertNotEqual(first["dataset_id"], changed_csv["dataset_id"])

            second_path = "market-data/curated/tianqin/second.csv"
            self.write_bars(second_path, 121)
            payload = json.loads(self.catalog_path.read_text(encoding="utf-8"))
            payload["datasets"][0].update(path=second_path, version="v2", status="review_required", review_flags=["manual_review"])
            self.catalog_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            changed_catalog = adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p")
            self.assertEqual(read_csv.call_count, 4)
        self.assertEqual(changed_catalog["bars"][0]["close"], 121)
        self.assertEqual(changed_catalog["status"], "review_required")
        self.assertEqual(changed_catalog["review_flags"], ["manual_review"])

    def test_tianqin_source_is_preserved_and_wind_id_is_retired_for_same_symbol(self):
        relative = "market-data/curated/tianqin/palm-60m.csv"
        self.publish(relative)
        tianqin = adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p")
        self.assertEqual(tianqin["source"], "Tianqin")
        self.assertEqual(tianqin["bars"][0]["close"], 101)
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            adapter.bars(self.root, "KQ.i@DCE.p", "60m", contract_id="wind:KQ.i@DCE.p")

    def test_derived_period_metadata_gaps_and_availability_are_preserved(self):
        native_path = "market-data/curated/tianqin/palm-1m.csv"
        derived_path = "market-data/curated/tianqin/palm-3m.csv"
        self.write_bars(native_path, 101)
        self.write_bars(derived_path, 103, gap_before="true", extra={
            "bar_start": "2026-09-21T09:00:00+08:00", "bar_end": "2026-09-21T09:03:00+08:00",
            "available_at": "2026-09-21T09:03:00+08:00", "native": "false",
            "aggregation_policy": "tianqin-session-aligned/v1", "rule_version": "tq-agg/v1",
            "parent_versions": '{"1m":"native-v1"}', "components_count": "3", "serial_id": "",
        })
        manifest = "market-data/curated/tianqin/manifest.json"
        (self.root / manifest).write_text("{}", encoding="utf-8")
        entries = [
            {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "frequency": "1m", "path": native_path,
             "manifest": manifest, "version": "native-v2", "count": 1, "first": "2026-09-21T09:00:00+08:00",
             "last": "2026-09-21T09:00:00+08:00", "native": True, "aggregation_policy": "supplier_native_clock",
             "series_kind": "weighted_index", "enabled": True},
            {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "frequency": "3m", "path": derived_path,
             "manifest": manifest, "version": "derived-v1", "count": 1, "first": "2026-09-21T09:00:00+08:00",
             "last": "2026-09-21T09:00:00+08:00", "native": False,
             "aggregation_policy": "tianqin-session-aligned/v1", "rule_version": "tq-agg/v1",
             "parent_versions": {"1m": "native-v1"}, "components_count": 3,
             "review_flags": ["historical_sessions_not_independently_verified"], "series_kind": "weighted_index",
             "enabled": True},
        ]
        self.catalog_path.write_text(json.dumps({"datasets": entries}), encoding="utf-8")

        contract = next(row for row in adapter.contracts(self.root) if row["id"] == "tianqin:KQ.i@DCE.p")
        self.assertEqual(set(contract["timeframes"]), {"1m", "3m"})
        self.assertEqual(len(contract["timeframes"]), 2)
        result = adapter.bars(self.root, "KQ.i@DCE.p", "3m", contract_id="tianqin:KQ.i@DCE.p")
        self.assertEqual(result["contract_id"], "tianqin:KQ.i@DCE.p")
        self.assertEqual(result["native"], False)
        self.assertEqual(result["aggregation_policy"]["policy"], "tianqin-session-aligned/v1")
        self.assertEqual(result["rule_version"], "tq-agg/v1")
        self.assertEqual(result["parent_versions"], {"1m": "native-v1"})
        self.assertEqual(result["components_count"], 3)
        self.assertEqual(result["stale_parent_versions"], [{
            "frequency": "1m", "parent_version": "native-v1", "current_version": "native-v2"}])
        self.assertIn("数据缺口", result["warning"])
        self.assertIn("父版本已更新", result["warning"])
        self.assertIn("historical_sessions_not_independently_verified", result["review_flags"])
        bar = result["bars"][0]
        self.assertEqual(bar["gap_before"], True)
        self.assertEqual(bar["known_time"], "2026-09-21T09:01:00+08:00")
        self.assertEqual(bar["bar_start"], "2026-09-21T09:00:00+08:00")
        self.assertEqual(bar["bar_end"], "2026-09-21T09:03:00+08:00")
        self.assertEqual(bar["available_at"], "2026-09-21T09:03:00+08:00")
        self.assertEqual(bar["native"], False)
        self.assertEqual(bar["aggregation_policy"], "tianqin-session-aligned/v1")
        self.assertEqual(bar["rule_version"], "tq-agg/v1")
        self.assertEqual(bar["parent_versions"], '{"1m":"native-v1"}')
        self.assertEqual(bar["components_count"], 3)
        self.assertNotIn("serial_id", bar)

    def test_tianqin_multiple_products_keep_independent_contract_ids(self):
        rows = []
        for symbol, name, path in [
            ("KQ.i@DCE.p", "棕榈油加权指数", "p.csv"),
            ("KQ.i@DCE.lh", "生猪加权指数", "lh.csv"),
        ]:
            relative = f"market-data/curated/tianqin/{path}"
            self.write_bars(relative, 101)
            rows.append({"source": "Tianqin", "symbol": symbol, "name": name, "frequency": "3m",
                         "path": relative, "version": "v1", "count": 1, "native": False, "enabled": True})
        self.catalog_path.write_text(json.dumps({"datasets": rows}, ensure_ascii=False), encoding="utf-8")
        contracts = {row["id"]: row for row in adapter.contracts(self.root)}
        self.assertIn("tianqin:KQ.i@DCE.p", contracts)
        self.assertIn("tianqin:KQ.i@DCE.lh", contracts)
        lh = adapter.bars(self.root, "KQ.i@DCE.lh", "3m", contract_id="tianqin:KQ.i@DCE.lh")
        self.assertEqual(lh["contract_id"], "tianqin:KQ.i@DCE.lh")
        self.assertEqual(lh["source_paths"], [str(self.root / "market-data/curated/tianqin/lh.csv")])

    def test_native_chinese_name_replaces_code_name_when_derived_period_is_first(self):
        derived_path = "market-data/curated/tianqin/palm-10m.csv"
        native_path = "market-data/curated/tianqin/palm-1d.csv"
        self.write_bars(derived_path, 101)
        self.write_bars(native_path, 102)
        self.catalog_path.write_text(json.dumps({"datasets": [
            {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "name": "KQ.i@DCE.p",
             "frequency": "10m", "path": derived_path, "manifest": "", "version": "derived-v1",
             "count": 1, "native": False, "enabled": True, "status": "review_required",
             "series_kind": "weighted_index"},
            {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "name": "棕榈油加权指数",
             "frequency": "1d", "path": native_path, "manifest": "", "version": "native-v1",
             "count": 1, "native": True, "enabled": True, "status": "review_required",
             "series_kind": "weighted_index"},
        ]}, ensure_ascii=False), encoding="utf-8")

        contract = next(row for row in adapter.contracts(self.root) if row["id"] == "tianqin:KQ.i@DCE.p")
        self.assertEqual(contract["name"], "棕榈油加权指数")
        self.assertEqual(contract["timeframes"], ["10m", "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"])  # built from 1d (data_adapter DAILY_GROUP_PERIODS)

if __name__ == "__main__":
    unittest.main()
