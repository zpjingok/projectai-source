import tempfile
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from inventory import collect, render, tianqin_rows


class InventoryTests(unittest.TestCase):
    def test_tianqin_inventory_reads_only_published_enabled_versions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'market-data/catalog').mkdir(parents=True)
            (root / 'current.csv').write_text('time,close\n', encoding='utf-8')
            (root / 'old.csv').write_text('time,close\n', encoding='utf-8')
            item = dict(source='Tianqin', symbol='KQ.i@DCE.p', frequency='1m',
                        path='current.csv', count=2, enabled=True, version='current')
            (root / 'market-data/catalog/tianqin-index.json').write_text(json.dumps({
                'datasets': [item, dict(item, enabled=False, path='old.csv', version='old')]
            }), encoding='utf-8')
            rows = list(tianqin_rows(root))
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['version'], rows[0]['rows']), ('current', 2))

    def test_tianqin_inventory_is_current_unique_and_marks_stale_derived_parent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            catalog_dir = root / "market-data/catalog"
            catalog_dir.mkdir(parents=True)
            items = []
            for name in ("p-1m.csv", "p-3m.csv", "lh-1m.csv"):
                (root / name).write_text("time,close\n", encoding="utf-8")
            items.extend([
                {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "frequency": "1m", "path": "p-1m.csv",
                 "version": "native-v2", "native": True, "count": 2, "enabled": True},
                {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "frequency": "3m", "path": "p-3m.csv",
                 "version": "derived-v1", "native": False, "parent_versions": {"1m": "native-v1"},
                 "count": 1, "enabled": True},
                # A duplicate catalog key must not double-count old versions.
                {"source": "Tianqin", "symbol": "KQ.i@DCE.p", "frequency": "1m", "path": "p-1m.csv",
                 "version": "native-v1-old", "native": True, "count": 99, "enabled": True},
                {"source": "Tianqin", "symbol": "KQ.i@DCE.lh", "frequency": "1m", "path": "lh-1m.csv",
                 "version": "lh-v1", "native": True, "count": 3, "enabled": True},
            ])
            (catalog_dir / "tianqin-index.json").write_text(json.dumps({"datasets": items}), encoding="utf-8")
            rows = list(tianqin_rows(root))
            self.assertEqual(len(rows), 3)
            keyed = {(x["symbol"], x["frequency"]): x for x in rows}
            self.assertEqual(keyed[("KQ.i@DCE.p", "1m")]["version"], "native-v1-old")
            derived = keyed[("KQ.i@DCE.p", "3m")]
            self.assertFalse(derived["native"])
            self.assertIn("derived_parent_version_stale", derived["review_flags"])
            self.assertEqual(derived["stale_parent_versions"], [{
                "frequency": "1m", "parent_version": "native-v1", "current_version": "native-v1-old"}])
            self.assertEqual(keyed[("KQ.i@DCE.lh", "1m")]["version"], "lh-v1")

    def test_market_index_inventory_keeps_source_zero_semantics_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            catalog_dir = root / "market-data/catalog"
            catalog_dir.mkdir(parents=True)
            (root / "sse.csv").write_text("time,open_interest\n2026-09-24T09:30:00+08:00,0\n", encoding="utf-8")
            row = {"source": "Tianqin", "symbol": "SSE.000852", "name": "中证1000指数",
                   "frequency": "1m", "path": "sse.csv", "count": 1, "enabled": True,
                   "native": True, "series_kind": "market_index",
                   "open_interest_semantics": "not_applicable"}
            (catalog_dir / "tianqin-index.json").write_text(json.dumps({"datasets": [row]}, ensure_ascii=False), encoding="utf-8")
            result = list(tianqin_rows(root))
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["series_kind"], "market_index")
            self.assertEqual(result[0]["open_interest_semantics"], "not_applicable")
            self.assertIn("open_interest_not_applicable", result[0]["review_flags"])
            self.assertIn("供应商原值仅作来源证据", result[0]["note"])

    def test_render_preserves_data_state(self):
        text = render([{"source": "MT4 EA已收盘", "symbol": "OILUSD", "frequency": "M1",
                        "first": "a", "last": "b", "rows": 1, "priced": None,
                        "status": "collector_rows_unverified_live", "version": "mt4_ea:1:a",
                        "manifest": "data-collection-route/mt4-live-bars/data/closed_bars.sqlite3"}], Path("."))
        self.assertIn("collector_rows_unverified_live", text)
        self.assertIn("OILUSD", text)
        self.assertIn("mt4_ea:1:a", text)

    def test_render_uses_requested_three_tables(self):
        text = render([{"source": "Tianqin", "symbol": "KQ.i@DCE.p", "name": "棕榈油加权指数", "frequency": "1d",
                        "first": "2026-01-01", "last": "2026-01-02", "rows": 2, "priced": 2,
                        "status": "published", "version": "tq-v1",
                        "manifest": "market-data/catalog/tianqin-index.json"}], Path("."))
        self.assertIn("#### 抓取品种清单", text)
        self.assertIn("#### 抓取合约清单", text)
        self.assertIn("### 数据清单", text)
        self.assertIn("1d有记录时间区间", text)
        self.assertIn("1m有记录时间区间", text)
        self.assertIn("棕榈油加权指数 / KQ.i@DCE.p", text)

    def test_inventory_uses_only_mt4_database_and_tianqin_without_wind_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db_path = root / "market-data/curated/mt4/live-bars/closed_bars.sqlite3"
            db_path.parent.mkdir(parents=True)
            with closing(sqlite3.connect(db_path)) as db:
                db.execute("CREATE TABLE canonical_bars (symbol TEXT,timeframe TEXT,bar_time_server_text TEXT,is_closed INTEGER,origin_source TEXT)")
                db.execute("INSERT INTO canonical_bars VALUES ('EURUSD','M1','2026-10-10 10:00:00',1,'mt4_ea')")
                db.commit()
            catalog = root / "market-data/catalog/tianqin-index.json"
            catalog.parent.mkdir(parents=True, exist_ok=True)
            (root / "bars.csv").write_text("time,close\n", encoding="utf-8")
            catalog.write_text(json.dumps({"datasets": [{"source": "Tianqin", "symbol": "KQ.i@DCE.p",
                "name": "棕榈油加权指数", "frequency": "1m", "path": "bars.csv", "count": 1,
                "enabled": True, "version": "tq-v1"}]}), encoding="utf-8")
            registry = root / "research-ui/registered-datasets.json"
            registry.parent.mkdir(parents=True)
            registry.write_text('{"datasets":[{"source":"Wind Excel","symbol":"P.DCE","frequency":"1m","path":"missing.csv"}]}', encoding="utf-8")
            self.assertFalse((root / "market-data/catalog/contracts.json").exists())
            self.assertFalse((root / "market-data/raw/wind").exists())
            rows = collect(root)
            self.assertEqual({row["source"] for row in rows}, {"MT4 EA已收盘K线", "Tianqin"})
            self.assertEqual({row["symbol"] for row in rows}, {"EURUSD", "KQ.i@DCE.p"})


if __name__ == "__main__":
    unittest.main()
