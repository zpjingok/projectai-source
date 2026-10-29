import sys, unittest, tempfile, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter
from data_adapter import MA_PERIODS

class ParquetRuntimeTest(unittest.TestCase):
    def test_installed_pyarrow_reads_parquet_without_mutating_search_path(self):
        try:
            import pandas as pd
            import pyarrow  # noqa: F401
        except ImportError:
            self.skipTest("install the published requirements to run Parquet coverage")
        temp_root = Path(__file__).resolve().parents[1] / "runtime" / "tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        before = list(sys.path)
        with tempfile.TemporaryDirectory(dir=temp_root) as tmp:
            path = Path(tmp) / "synthetic.parquet"
            pd.DataFrame([{"time": "2026-01-01", "open": 1, "high": 3, "low": 0, "close": 2}]).to_parquet(path)
            rows = data_adapter._read_file(path)
        self.assertEqual(rows[0]["close"], 2)
        self.assertEqual(sys.path, before)

class RollingContractTest(unittest.TestCase):
    def test_gap_and_incomplete_restart_ma3(self):
        # Contract exercised by bars(): incomplete clears; gap clears before current bar.
        values=[1,2,3,4,5,6,7,8,9,10]
        complete=[True,True,True,False,True,True,True,True,True,True]
        gaps=[False,False,False,False,False,False,False,True,False,False]
        q=[]; got=[]
        for v,ok,gap in zip(values,complete,gaps):
            if gap or not ok: q.clear()
            if ok:
                q.append(v); q=q[-3:]; got.append(sum(q)/3 if len(q)==3 else None)
            else: got.append(None)
        self.assertEqual(got,[None,None,2,None,None,None,6,None,None,9])

    def test_simultaneous_cold_bar_requests_share_one_read_and_keep_defensive_copies(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            csv_path = root / "bars.csv"
            csv_path.write_text(
                "time,open,high,low,close,is_complete\n"
                "2026-01-01,1,2,0,1,true\n"
                "2026-01-02,2,3,1,2,true\n"
                "2026-01-03,3,4,2,3,true\n",
                encoding="utf-8",
            )
            rows = [{"source": "Tianqin", "symbol": "TEST", "frequency": "1d",
                     "path": "bars.csv", "enabled": True, "native": True}]
            original_read = data_adapter._read_csv_normalized
            reads = 0
            reads_lock = threading.Lock()
            start = threading.Barrier(3)

            def slow_read(path):
                nonlocal reads
                with reads_lock:
                    reads += 1
                time.sleep(0.05)
                return original_read(path)

            data_adapter.clear_caches()
            with patch.object(data_adapter, "inventory_rows", return_value=rows), \
                 patch.object(data_adapter, "_read_csv_normalized", side_effect=slow_read):
                def load():
                    start.wait(timeout=2)
                    return data_adapter.bars(root, "TEST", "1d", contract_id="tianqin:TEST")

                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(load) for _ in range(2)]
                    start.wait(timeout=2)
                    first, second = (future.result(timeout=3) for future in futures)

            self.assertEqual(reads, 1)
            self.assertEqual(first["dataset_id"], second["dataset_id"])
            self.assertEqual(len(first["bars"]), 3)
            self.assertIsNot(first, second)
            self.assertIsNot(first["bars"], second["bars"])


class TianqinMarketIndexTest(unittest.TestCase):
    def test_contract_identity_and_warning_keep_cash_index_separate_from_wind(self):
        rows = [
            {"source": "Tianqin", "symbol": "SSE.000852", "name": "中证1000指数",
             "frequency": "1m", "path": "sse.csv", "enabled": True, "native": True,
             "series_kind": "market_index", "open_interest_semantics": "not_applicable",
             "status": "review_required", "review_flags": ["open_interest_not_applicable"]},
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sse.csv").write_text(
                "time,open,high,low,close,volume,open_interest,is_complete\n"
                "2026-09-24T09:30:00+08:00,100,101,99,100,10,0,true\n", encoding="utf-8")
            with patch.object(data_adapter, "inventory_rows", return_value=rows):
                found = data_adapter.contracts(root)
                ids = {item["id"] for item in found}
                self.assertIn("tianqin:SSE.000852", ids)
                self.assertFalse(any(item.startswith("wind:") for item in ids))
                tq = next(item for item in found if item["id"] == "tianqin:SSE.000852")
                self.assertEqual(tq["series_kind"], "market_index")
                self.assertEqual(tq["open_interest_semantics"], "not_applicable")
                data_adapter.clear_caches()
                bars = data_adapter.bars(root, "SSE.000852", "1m", contract_id="tianqin:SSE.000852")
                self.assertIn("持仓量不适用", bars["warning"])
                self.assertEqual(bars["aggregation_policy"]["series_kind"], "market_index")
                self.assertEqual(bars["aggregation_policy"]["open_interest_semantics"], "not_applicable")
                self.assertEqual(bars["source_metadata"]["open_interest_semantics"], "not_applicable")
                self.assertEqual(bars["bars"][0]["open_interest"], 0)
                with self.assertRaisesRegex(ValueError, "来源已退役"):
                    data_adapter.bars(root, "000852.SH", "1d", contract_id="wind:000852.SH")
