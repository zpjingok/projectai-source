from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import index_pipeline as pipeline
import index_store as store
import resolve_index_revisions as resolver
from index_aggregation import aggregate_and_stage
from test_index_aggregation import write_native


class DirectMinuteMigrationTests(unittest.TestCase):
    def checkpoint(self, periods):
        symbol = "CZCE.SA701"
        jobs = {f"{symbol}|{label}": {"symbol": symbol, "frequency": label,
                 "duration_seconds": seconds, "status": "success"}
                for seconds, label in periods.items()}
        return {"universe_frozen": True, "universe": [{"symbol": symbol}], "jobs": jobs}

    def test_legacy_and_new_checkpoints_keep_distinct_frozen_periods(self):
        old = self.checkpoint(pipeline.LEGACY_PERIODS)
        new = self.checkpoint(pipeline.PERIODS)
        new["native_periods"] = list(pipeline.PERIODS.values())
        self.assertEqual(len(pipeline.frozen_native_frequencies(old)), 8)
        self.assertEqual(len(pipeline.frozen_derived_frequencies(old)), 10)
        self.assertEqual(len(pipeline.frozen_native_frequencies(new)), 10)
        self.assertEqual(len(pipeline.frozen_derived_frequencies(new)), 8)
        self.assertNotIn("3m", pipeline.frozen_derived_frequencies(new))
        self.assertNotIn("10m", pipeline.frozen_derived_frequencies(new))
        missing = self.checkpoint(pipeline.PERIODS)
        missing["jobs"].pop("CZCE.SA701|3m")
        with self.assertRaises(ValueError):
            pipeline.frozen_native_frequencies(missing)
        new["jobs"]["CZCE.SA701|10m"]["duration_seconds"] = 180
        with self.assertRaises(ValueError):
            pipeline.frozen_native_frequencies(new)

    def test_resolver_preflight_accepts_new_direct_periods_over_old_derived(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); symbol="CZCE.SA701"; cp=self.checkpoint(pipeline.PERIODS)
            cp.update(run_id="fixture", publish_status=None, native_periods=list(pipeline.PERIODS.values()))
            parent_manifest="market-data/raw/tianqin/index/previous/checkpoint.json"
            datasets=[]
            for job in cp["jobs"].values():
                freq=job["frequency"]
                if freq in {"3m","10m"}:
                    job.update(old_count=0, raw_path=f"new/{freq}.csv")
                    datasets.append({"source":"Tianqin","symbol":symbol,"frequency":freq,
                                     "native":False,"version":"old-derived"})
                else:
                    job.update(parent_manifest=parent_manifest,parent_version="old-native")
                    datasets.append({"source":"Tianqin","symbol":symbol,"frequency":freq,
                                     "native":True,"version":"old-native","manifest":parent_manifest})
            catalog=root/"market-data/catalog/tianqin-index.json"; catalog.parent.mkdir(parents=True)
            catalog.write_text(json.dumps({"datasets":datasets}))
            scope=resolver._source_scope(cp,allow_unpublished_source=True)
            self.assertEqual((scope["native_count"],scope["derived_count"]),(10,8))
            resolver._catalog_preflight(root,cp,"fixture_resolution",unpublished=True)
            datasets.append({"source":"Tianqin","symbol":symbol,"frequency":"3m",
                             "native":True,"version":"unexpected","manifest":"other"})
            catalog.write_text(json.dumps({"datasets":datasets}))
            with self.assertRaisesRegex(ValueError,"appeared before resolution"):
                resolver._catalog_preflight(root,cp,"fixture_resolution",unpublished=True)

    def test_aggregation_honors_direct_minute_periods_and_legacy_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); symbol = "CZCE.SA701"; tz = timezone(timedelta(hours=8))
            start = datetime(2026, 10, 19, 9, 0, tzinfo=tz)
            rows = []
            for i in range(20):
                dt = start + timedelta(minutes=i)
                rows.append({"time": dt.isoformat(), "timestamp_ns": str(int(dt.timestamp())*1_000_000_000),
                             "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1,
                             "open_oi": 10, "close_oi": 11, "open_interest": 11,
                             "is_complete": "true", "gap_before": "false", "trading_date": "2026-10-19",
                             "known_time": (dt + timedelta(minutes=1)).isoformat(), "source_run": "fixture"})
            source = root/"1m.csv"; write_native(source, rows)
            native = [{"symbol": symbol, "frequency": "1m", "path": str(source), "version": "v1", "native": True}]
            metadata = {"instruments": {symbol: {"trading_time": {"day": [["09:00:00", "09:20:00"]], "night": []}}}}
            calendar = {"dates": [{"date": "2026-10-19", "trading": True}]}
            args = dict(native_datasets=native, normalized_metadata=metadata, calendar_payload=calendar,
                        output_root=root/"derived", as_of="2026-10-20T00:00:00+08:00")
            old = aggregate_and_stage(**args, run_id="old", rules={"derived_frequencies": ["3m", "10m"]})
            self.assertEqual({x["frequency"] for x in old["datasets"]}, {"3m", "10m"})
            new = aggregate_and_stage(**args, run_id="new", rules={"derived_frequencies": []})
            self.assertEqual(new["datasets"], [])
            native.append({"symbol": symbol, "frequency": "3m", "path": "unused", "version": "direct", "native": True})
            mixed = aggregate_and_stage(**args, run_id="mixed", rules={"derived_frequencies": ["3m", "10m"]})
            self.assertEqual({x["frequency"] for x in mixed["datasets"]}, {"10m"})

    def test_publish_replaces_only_matching_derived_entries_and_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); run_id = "direct-fixture"; symbol = "CZCE.SA701"
            run = root/"market-data/raw/tianqin/index"/run_id; run.mkdir(parents=True)
            catalog = root/"market-data/catalog/tianqin-index.json"; catalog.parent.mkdir(parents=True)
            old = []
            for freq in ("3m", "10m"):
                prior = root/"history"/(freq+".csv"); prior.parent.mkdir(exist_ok=True); prior.write_text("old evidence\n")
                old.append({"source":"Tianqin", "symbol":symbol, "frequency":freq, "native":False,
                            "version":"old-derived", "path":prior.relative_to(root).as_posix()})
            other = {"source":"Tianqin", "symbol":"OTHER", "frequency":"1m", "native":True, "version":"keep"}
            catalog.write_text(json.dumps({"datasets":old+[other]}))
            rows = [{"time":"2026-10-19T09:00:00+08:00", "timestamp_ns":"1792371600000000000",
                     "open":"100", "high":"101", "low":"99", "close":"100", "volume":"5",
                     "open_oi":"10", "close_oi":"11", "open_interest":"11", "serial_id":"1"}]
            jobs={}
            for seconds,freq in ((180,"3m"),(600,"10m")):
                raw=run/(freq+".csv"); store.atomic_write_csv(raw, rows)
                jobs[f"{symbol}|{freq}"]={"symbol":symbol,"frequency":freq,"duration_seconds":seconds,
                                          "status":"success","raw_path":raw.relative_to(root).as_posix()}
            cp={"run_id":run_id,"universe":[{"symbol":symbol}],"jobs":jobs,"stages":{}}
            ready={"rows":rows,"review_flags":[],"audit":{"scope":{"sessions":{"historical_validity":"verified"}}},"audit_status":"pass"}
            with patch.multiple(pipeline,ROOT=root,PUBLISH_CATALOG=catalog), \
                 patch.object(pipeline,"_load_reference",return_value=(None,{},None)), \
                 patch.object(pipeline,"normalize_instrument_metadata",return_value={"instruments":{},"issues":[]}), \
                 patch.object(pipeline,"_publish_rows",return_value=ready):
                self.assertEqual(pipeline._publish(run,cp),0)
            result=json.loads(catalog.read_text())["datasets"]
            self.assertEqual(len(result),3)
            self.assertIn(other,result)
            for prior in old:
                active=next(x for x in result if x["symbol"]==symbol and x["frequency"]==prior["frequency"])
                self.assertTrue(active["native"])
                self.assertEqual(cp["jobs"][f"{symbol}|{prior['frequency']}"]["replaced_derived_catalog_entry"],prior)
                self.assertEqual((root/prior["path"]).read_text(),"old evidence\n")


if __name__ == "__main__":
    unittest.main()
