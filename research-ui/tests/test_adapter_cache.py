import csv
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter as adapter


class AdapterCacheTests(unittest.TestCase):
    def setUp(self):
        adapter.clear_caches()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "research-ui").mkdir()
        (self.root / "market-data" / "catalog").mkdir(parents=True)

    def tearDown(self):
        adapter.clear_caches()
        self.temp.cleanup()

    def register(self, row):
        (self.root / "research-ui" / "registered-datasets.json").write_text(
            json.dumps({"datasets": [row]}, ensure_ascii=False), encoding="utf-8"
        )

    def test_inventory_dependencies_exclude_retired_wind_catalog_scans(self):
        dependencies = adapter._inventory_dependency_paths(self.root)
        normalized = {path.resolve() for path in dependencies}
        catalog = (self.root / "market-data" / "catalog").resolve()
        self.assertNotIn(catalog / "contracts.json", normalized)
        self.assertNotIn(catalog / "backtest" / "registry.json", normalized)
        self.assertFalse(any(path.parent == catalog / "datasets" and path.name.startswith("history_")
                             for path in normalized))

    def csv_source(self, name="bars.csv"):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["time", "open", "high", "low", "close"])
            writer.writeheader()
            writer.writerow({"time": "2026-09-14 09:00:00", "open": 10, "high": 12, "low": 9, "close": 11})
        return path

    def test_bar_cache_takes_ownership_and_preserves_copy_on_return(self):
        path = self.csv_source()
        self.register({"source": "MT4 EA已收盘K线", "symbol": "OILUSD", "frequency": "M5",
                       "path": path.name})
        first = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
        cache_key = next(iter(adapter._BARS_CACHE))
        stored = adapter._BARS_CACHE[cache_key]
        self.assertIsNot(first, stored)
        first["bars"][0]["close"] = 999
        warm = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
        self.assertEqual(warm["bars"][0]["close"], 11)
        self.assertIsNot(warm, stored)
        read_only = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD", copy_result=False)
        self.assertIs(read_only, stored)

    def test_parallel_cold_bar_reads_share_one_cache_build_and_return_isolated_values(self):
        path = self.csv_source()
        self.register({"source": "MT4 EA已收盘K线", "symbol": "OILUSD", "frequency": "M5",
                       "path": path.name})
        original_read = adapter._read_csv_normalized

        def slow_read(source_path):
            time.sleep(0.02)
            return original_read(source_path)

        with patch.object(adapter, "_read_csv_normalized", side_effect=slow_read) as read_csv:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(
                    lambda _: adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD"),
                    range(8),
                ))
        self.assertEqual(read_csv.call_count, 1)
        self.assertEqual([item["bars"][0]["close"] for item in results], [11] * 8)
        self.assertTrue(all(item is not results[0] for item in results[1:]))
        results[0]["bars"][0]["close"] = 999
        self.assertEqual(results[1]["bars"][0]["close"], 11)

    def test_wind_registration_and_source_file_never_enter_bars_cache(self):
        path = self.csv_source()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"status": "published"}), encoding="utf-8")
        self.register({"source": "Wind Excel 导出", "symbol": "P.DCE", "frequency": "1m",
                       "path": path.name, "manifest": manifest.name})
        with patch.object(adapter, "_read_file", wraps=adapter._read_file) as read_file:
            with self.assertRaisesRegex(ValueError, "来源已退役"):
                adapter.bars(self.root, "P.DCE", "1m", contract_id="wind:P.DCE")
        self.assertEqual(read_file.call_count, 0)
        self.assertEqual(adapter.registered_rows(self.root), [])

    def test_retired_wind_id_cannot_reuse_a_preloaded_bar_cache_entry(self):
        path = self.csv_source()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"status": "published"}), encoding="utf-8")
        self.register({"source": "Wind Excel 导出", "symbol": "P.DCE", "frequency": "1m",
                       "path": path.name, "manifest": manifest.name})
        adapter._BARS_CACHE[(str(self.root.resolve()), "P.DCE", "1m", "wind:p.dce", ())] = {"bars": [{"close": 999}]}
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            adapter.bars(self.root, "P.DCE", "1m", contract_id="wind:P.DCE", copy_result=False)

    def test_retired_wind_is_rejected_even_when_its_manifest_changes(self):
        path = self.csv_source()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"status": "published"}), encoding="utf-8")
        self.register({"source": "Wind Excel 导出", "symbol": "P.DCE", "frequency": "1m",
                       "path": path.name, "manifest": manifest.name})
        with patch.object(adapter, "_read_file") as read_file:
            for status in ("published", "revised"):
                manifest.write_text(json.dumps({"status": status}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "来源已退役"):
                    adapter.bars(self.root, "P.DCE", "1m", contract_id="wind:P.DCE")
        read_file.assert_not_called()

    def test_wind_entries_are_removed_from_a_preexisting_registry_cache(self):
        path = self.root / "research-ui" / "registered-datasets.json"
        path.write_text("{\"datasets\":[]}", encoding="utf-8")
        key = (str(self.root.resolve()), adapter._stat_token(path))
        adapter._REGISTERED_CACHE[key] = [{"source": "Wind", "symbol": "OLD", "frequency": "1d"}]
        self.assertEqual(adapter.registered_rows(self.root), [])

    def test_active_source_key_cannot_return_a_wind_bars_cache_value(self):
        with patch.object(adapter, "inventory_rows", return_value=[]), patch.object(adapter, "_source_paths", return_value=[]):
            dependencies = adapter._bar_dependency_paths(self.root, "P.DCE", "1m", [], [])
            key = (str(self.root.resolve()), "P.DCE", "1m", "tianqin:p.dce", adapter._dependency_signature(dependencies))
            adapter._BARS_CACHE[key] = {"contract_id": "tianqin:P.DCE", "dataset_id": "tianqin:P.DCE:1m:old",
                                        "source": "Wind", "bars": [{"close": 999}]}
            with self.assertRaisesRegex(ValueError, "Wind 缓存行情不可读取"):
                adapter.bars(self.root, "P.DCE", "1m", contract_id="tianqin:P.DCE")

    def test_sqlite_sidecar_change_invalidates_result(self):
        dbpath = self.root / "bars.sqlite3"
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute("CREATE TABLE completed_bars(symbol,timeframe,bar_time_server_text,open,high,low,close,tick_volume,is_closed)")
            db.execute("INSERT INTO completed_bars VALUES ('OILUSD','M5','2026.09.14 09:00:00',10,12,9,11,2,1)")
        self.register({"source": "MT4 EA已收盘K线", "symbol": "OILUSD", "frequency": "M5",
                       "manifest": dbpath.name})
        with patch.object(adapter.sqlite3, "connect", wraps=adapter.sqlite3.connect) as connect:
            first = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
            sidecar = Path(str(dbpath) + "-wal")
            sidecar.write_bytes(b"version-one")
            second = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(first["bars"], second["bars"])

    def test_live_wal_same_count_edit_changes_dataset_id_and_moving_average(self):
        dbpath = self.root / "live-bars.sqlite3"
        writer = sqlite3.connect(dbpath)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("""CREATE TABLE completed_bars(
            symbol TEXT,timeframe TEXT,bar_time_server_text TEXT,open REAL,high REAL,
            low REAL,close REAL,tick_volume INTEGER,is_closed INTEGER)""")
        times = ["2026.09.14 09:00:00", "2026.09.14 09:05:00",
                 "2026.09.14 09:10:00", "2026.09.14 09:15:00"]
        writer.executemany("INSERT INTO completed_bars VALUES(?,?,?,?,?,?,?,?,1)", [
            ("OILUSD", "M5", stamp, close, close + 1, close - 1, close, 10)
            for stamp, close in zip(times, (11, 12, 13, 14))
        ])
        writer.commit()
        self.register({"source": "MT4 EA已收盘K线", "symbol": "OILUSD", "frequency": "M5",
                       "manifest": dbpath.name})
        try:
            first = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
            writer.execute("UPDATE completed_bars SET open=22,high=23,low=21,close=22 "
                           "WHERE bar_time_server_text=?", (times[1],))
            writer.commit()
            second = adapter.bars(self.root, "OILUSD", "5m", contract_id="mt4:OILUSD")
            self.assertEqual(len(first["bars"]), len(second["bars"]))
            self.assertNotEqual(first["dataset_id"], second["dataset_id"])
            self.assertNotEqual(first["bars"][-1]["ma3"], second["bars"][-1]["ma3"])
            self.assertAlmostEqual(first["bars"][-1]["ma3"], 13.0)
            self.assertAlmostEqual(second["bars"][-1]["ma3"], 16.3333333333)
        finally:
            writer.close()


if __name__ == "__main__":
    unittest.main()
