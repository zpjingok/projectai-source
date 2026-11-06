from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import index_pipeline as pipeline
import index_store as store
import resolve_index_revisions as resolver


ROUTE = Path(__file__).resolve().parent
PROJECT = ROUTE.parents[1]
TEST_TEMP = PROJECT / "runtime" / "tests" / "tianqin" / "index-revisions"
FREQUENCIES = list(pipeline.LEGACY_PERIODS.values())


def make_row(symbol: str, frequency: str, ts: int, serial: int, *, close="100", known="2026-09-24T10:00:00+08:00"):
    duration = next(seconds for seconds, label in pipeline.PERIODS.items() if label == frequency)
    return {
        "symbol": symbol, "frequency": frequency, "timestamp_ns": ts,
        "serial_id": serial, "provider_time": ts, "duration_seconds": duration,
        "open": "100", "high": str(max(101, float(close))), "low": "99", "close": str(close),
        "volume": "10", "open_oi": "20", "close_oi": "21", "open_interest": "21",
        "known_time": known, "known_time_provenance": "supplier_snapshot", "gap_before": "False",
    }


class IndexRevisionResolverTests(unittest.TestCase):
    def setUp(self):
        TEST_TEMP.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="revision-test-", dir=TEST_TEMP)
        self.root = Path(self.temp.name)
        self.raw_root = self.root / "market-data" / "raw" / "tianqin" / "index"
        self.source_id = "20260925_001147_7da01d1f"
        self.source_dir = self.raw_root / self.source_id
        self.source_dir.mkdir(parents=True)
        self.catalog_path = self.root / "market-data" / "catalog" / "tianqin-index.json"
        self.catalog_path.parent.mkdir(parents=True)
        self.symbols = [f"KQ.i@DCE.p{i:02d}" for i in range(13)]
        universe = [{"symbol": symbol, "name": symbol} for symbol in self.symbols]
        jobs = {}
        datasets = []
        self.conflict_keys = set()
        for si, symbol in enumerate(self.symbols):
            for fi, frequency in enumerate(FREQUENCIES):
                key = f"{symbol}|{frequency}"
                slug = symbol
                if si * 8 + fi < 15:
                    self.conflict_keys.add(key)
                    parent_rel = Path("market-data/raw/tianqin/index/parent/bars") / slug / f"{frequency}.csv"
                    quarantine_rel = Path("market-data/raw/tianqin/index") / self.source_id / "quarantine" / f"{slug}_{frequency}.csv"
                    serial_rel = Path("market-data/raw/tianqin/index") / self.source_id / "serial" / slug / f"{frequency}.csv"
                    parent_path = self.root / parent_rel
                    quarantine_path = self.root / quarantine_rel
                    serial_path = self.root / serial_rel
                    parent_rows = [make_row(symbol, frequency, 100, 1), make_row(symbol, frequency, 200, 2)]
                    new_known = "2026-09-25T00:38:21+08:00"
                    new_rows = [make_row(symbol, frequency, 100, 1, known=new_known),
                                make_row(symbol, frequency, 200, 2, close="102", known=new_known),
                                make_row(symbol, frequency, 300, 3, close="103", known=new_known)]
                    store.atomic_write_csv(parent_path, parent_rows)
                    store.atomic_write_csv(quarantine_path, new_rows)
                    store.atomic_write_csv(serial_path, new_rows)
                    parent_version = "parent_v2"
                    jobs[key] = {
                        "symbol": symbol, "frequency": frequency,
                        "duration_seconds": next(seconds for seconds, label in pipeline.PERIODS.items() if label == frequency),
                        "name": symbol, "status": "conflict_pending", "conflict_timestamps": [200],
                        "parent_raw_path": str(parent_rel), "parent_manifest": "market-data/raw/tianqin/index/parent/checkpoint.json",
                        "parent_version": parent_version, "quarantine_path": str(quarantine_rel),
                        "raw_serial_path": str(serial_rel), "raw_path": str(parent_rel),
                    }
                    version, manifest = parent_version, "market-data/raw/tianqin/index/parent/checkpoint.json"
                else:
                    raw_rel = Path("market-data/raw/tianqin/index") / self.source_id / "bars" / slug / f"{frequency}.csv"
                    raw_path = self.root / raw_rel
                    store.atomic_write_csv(raw_path, [make_row(symbol, frequency, 100, 1)])
                    jobs[key] = {"symbol": symbol, "frequency": frequency,
                                 "duration_seconds": next(seconds for seconds, label in pipeline.PERIODS.items() if label == frequency),
                                 "name": symbol, "status": "success", "raw_path": str(raw_rel)}
                    version, manifest = self.source_id, f"market-data/raw/tianqin/index/{self.source_id}/checkpoint.json"
                datasets.append({"source": "Tianqin", "symbol": symbol, "frequency": frequency,
                                 "version": version, "manifest": manifest, "native": True})
        for name in ("calendar.json", "instrument-metadata.json", "instrument-metadata.normalized.json"):
            (self.source_dir / name).write_text("{}\n", encoding="utf-8")
        checkpoint = {
            "schema": "tianqin_weighted_index_run/v1", "run_id": self.source_id,
            "created_at": "2026-09-25T00:11:47+08:00", "status": "partial_failure",
            "publish_status": "published", "universe_frozen": True, "universe": universe,
            "jobs": jobs, "source_scope": "data-collection-route/tianqin/index_scope.json",
            "artifacts": {"calendar": "calendar.json", "instrument_metadata": "instrument-metadata.json",
                          "normalized_metadata": "instrument-metadata.normalized.json"},
            "stages": {"inventory": {"status": "complete"}},
        }
        (self.source_dir / "checkpoint.json").write_text(json.dumps(checkpoint), encoding="utf-8")
        self.catalog_path.write_text(json.dumps({"schema": "tianqin_index_catalog/v1", "datasets": datasets}), encoding="utf-8")
        self.original_checkpoint = (self.source_dir / "checkpoint.json").read_bytes()
        self.patches = [
            patch.object(pipeline, "ROOT", self.root), patch.object(pipeline, "RAW_ROOT", self.raw_root),
            patch.object(pipeline, "PUBLISH_CATALOG", self.catalog_path),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def _unpublished_profile(self):
        cp = json.loads(self.original_checkpoint.decode("utf-8"))
        cp["run_id"] = "unpublished_fixture_14x8"
        cp["publish_status"] = None
        cp["universe"].append({"symbol": "SSE.000852", "name": "SSE.000852", "series_kind": "market_index"})
        source_entries = [item for item in cp["jobs"].values() if item["status"] == "success"][:8]
        for source_entry in source_entries:
            entry = dict(source_entry)
            entry["symbol"] = "SSE.000852"
            entry["parent_manifest"] = "market-data/raw/tianqin/index/parent/checkpoint.json"
            entry["parent_version"] = "parent_v2"
            entry["parent_raw_path"] = "market-data/raw/tianqin/index/parent/bars/SSE.000852.csv"
            entry["raw_path"] = f"market-data/raw/tianqin/index/{cp['run_id']}/bars/SSE.000852/{entry['frequency']}.csv"
            raw_path = self.root / entry["raw_path"]
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text("new-symbol-fixture", encoding="utf-8")
            cp["jobs"][f"{entry['symbol']}|{entry['frequency']}"] = entry
        for entry in cp["jobs"].values():
            entry["parent_manifest"] = "market-data/raw/tianqin/index/parent/checkpoint.json"
            entry["parent_version"] = "parent_v2"
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        for item in catalog["datasets"]:
            item["manifest"] = "market-data/raw/tianqin/index/parent/checkpoint.json"
            item["version"] = "parent_v2"
        for entry in source_entries:
            catalog["datasets"].append({
                "source": "Tianqin", "symbol": "SSE.000852", "frequency": entry["frequency"],
                "version": "parent_v2", "manifest": "market-data/raw/tianqin/index/parent/checkpoint.json",
                "native": True,
            })
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        return cp

    def test_unpublished_14_by_8_scope_requires_explicit_opt_in(self):
        cp = self._unpublished_profile()
        with self.assertRaisesRegex(ValueError, "explicit --allow-unpublished-source"):
            resolver._source_scope(cp)
        scope = resolver._source_scope(cp, allow_unpublished_source=True)
        self.assertEqual(scope["profile"], "unpublished")
        self.assertEqual(scope["native_count"], 112)
        self.assertEqual(scope["derived_count"], 140)

    def test_unpublished_scope_counts_are_derived_from_frozen_universe(self):
        symbols = ["KQ.i@DCE.a", "KQ.i@DCE.b"]
        checkpoint = {
            "run_id": "arbitrary-run-id", "universe_frozen": True,
            "publish_status": None, "universe": [{"symbol": symbol} for symbol in symbols],
            "jobs": {f"{symbol}|{frequency}": {"symbol": symbol, "frequency": frequency,
                    "status": "success"} for symbol in symbols for frequency in FREQUENCIES},
        }
        scope = resolver._source_scope(checkpoint, allow_unpublished_source=True)
        self.assertEqual(scope["native_count"], 16)
        self.assertEqual(scope["derived_count"], 20)

    def test_unpublished_preflight_checks_all_112_parent_bindings(self):
        cp = self._unpublished_profile()
        resolver._catalog_preflight(self.root, cp, f"{cp['run_id']}_resolution", unpublished=True)
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        target = next(item for item in catalog["datasets"] if item["symbol"] == "SSE.000852")
        target["version"] = "wrong-parent-version"
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "parent binding differs"):
            resolver._catalog_preflight(self.root, cp, f"{cp['run_id']}_resolution", unpublished=True)

    def test_unpublished_preflight_allows_only_genuinely_new_native_keys(self):
        cp = self._unpublished_profile()
        for frequency in FREQUENCIES:
            cp["jobs"][f"SHFE.sp2701|{frequency}"] = {
                "symbol": "SHFE.sp2701", "frequency": frequency, "status": "success",
                "old_count": 0, "raw_path": f"new/SHFE.sp2701/{frequency}.csv",
            }
        child = f"{cp['run_id']}_resolution"
        resolver._catalog_preflight(self.root, cp, child, unpublished=True)
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        catalog["datasets"].append({"source": "Tianqin", "native": True,
                                    "symbol": "SHFE.sp2701", "frequency": "1m",
                                    "version": "unrelated", "manifest": "unrelated/checkpoint.json"})
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "appeared before resolution"):
            resolver._catalog_preflight(self.root, cp, child, unpublished=True)

    def test_unpublished_inherited_raw_files_are_in_resolution_fingerprint(self):
        cp = self._unpublished_profile()
        source_bytes = json.dumps(cp, sort_keys=True).encode("utf-8")
        entry = next(item for item in cp["jobs"].values() if item["status"] == "success")
        raw_path = resolver._project_path(self.root, entry["raw_path"])
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text("before", encoding="utf-8")
        before = resolver._fingerprint(source_bytes, cp, self.root, include_inherited_raw=True,
                                       approval_evidence={"kind": "reference", "reference": "fixture"})
        raw_path.write_text("after", encoding="utf-8")
        after = resolver._fingerprint(source_bytes, cp, self.root, include_inherited_raw=True,
                                      approval_evidence={"kind": "reference", "reference": "fixture"})
        self.assertNotEqual(before, after)

    def test_unpublished_scope_rejects_catalog_drift_before_any_child_creation(self):
        cp = self._unpublished_profile()
        source_dir = self.raw_root / cp["run_id"]
        source_dir.mkdir(exist_ok=True)
        (source_dir / "checkpoint.json").write_text(json.dumps(cp), encoding="utf-8")
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        catalog["datasets"].pop()
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "complete unpublished source scope"):
            resolver.resolve(source_dir, allow_unpublished_source=True, approval_ref="approved-fixture")
        self.assertFalse((self.raw_root / f"{cp['run_id']}_resolution").exists())

    def test_missing_normalized_metadata_is_generated_from_source_metadata(self):
        source_cp = json.loads(self.original_checkpoint.decode("utf-8"))
        metadata_path = self.source_dir / "instrument-metadata.json"
        metadata_path.write_text(json.dumps({"instruments": {
            "KQ.i@DCE.p00": {"instrument_id": "KQ.i@DCE.p00", "price_tick": 1}
        }}), encoding="utf-8")
        child_dir = self.root / "normalized-child"
        child_dir.mkdir()
        result = resolver._write_normalized_metadata(self.source_dir, child_dir, source_cp)
        normalized = json.loads((child_dir / result).read_text(encoding="utf-8"))
        self.assertEqual(normalized["instruments"]["KQ.i@DCE.p00"]["series_kind"], "weighted_index")
        self.assertEqual(normalized["instruments"]["KQ.i@DCE.p00"]["price_tick"], 1)
        self.assertEqual(normalized["provenance"]["KQ.i@DCE.p00"]["source_ref"], str(metadata_path.resolve()))

    def test_missing_normalized_metadata_uses_postprocess_reference_fallback(self):
        source_cp = json.loads(self.original_checkpoint.decode("utf-8"))
        (self.source_dir / "instrument-metadata.json").write_text(
            json.dumps({"KQ.i@DCE.p00": {"instrument_id": "KQ.i@DCE.p00"}}), encoding="utf-8")
        valid_trading_time = {"day": [["09:00:00", "10:00:00"]]}
        with patch.object(pipeline, "_load_reference", return_value=(None, {
                "KQ.i@DCE.p00": {"trading_time": valid_trading_time, "price_tick": 1}
        }, self.root / "reference")):
            child_dir = self.root / "fallback-child"
            child_dir.mkdir()
            result = resolver._write_normalized_metadata(self.source_dir, child_dir, source_cp)
        normalized = json.loads((child_dir / result).read_text(encoding="utf-8"))
        instrument = normalized["instruments"]["KQ.i@DCE.p00"]
        self.assertEqual(instrument["trading_time"], valid_trading_time)
        self.assertEqual(normalized["provenance"]["KQ.i@DCE.p00"]["fallback_fields"], ["price_tick", "trading_time"])

    def test_unpublished_published_child_repeat_is_verified_and_idempotent(self):
        source_cp = self._unpublished_profile()
        source_dir = self.raw_root / source_cp["run_id"]
        source_dir.mkdir(exist_ok=True)
        source_bytes = json.dumps(source_cp, sort_keys=True).encode("utf-8")
        (source_dir / "checkpoint.json").write_bytes(source_bytes)
        (source_dir / "calendar.json").write_text("{}", encoding="utf-8")
        (source_dir / "instrument-metadata.json").write_text("{}", encoding="utf-8")
        evidence = {"kind": "reference", "reference": "approved-fixture"}
        fingerprint = resolver._fingerprint(source_bytes, source_cp, self.root,
                                            include_inherited_raw=True, approval_evidence=evidence)
        child_id = f"{source_cp['run_id']}_resolution"
        child_dir = self.raw_root / child_id
        child_dir.mkdir()
        child_jobs = {}
        for key, item in source_cp["jobs"].items():
            child_jobs[key] = {**item, "status": "success"}
        child_cp = {
            "run_id": child_id, "source_run": source_cp["run_id"],
            "universe_frozen": True,
            "universe": source_cp["universe"], "jobs": child_jobs,
            "resolution": {"status": "published", "input_fingerprint": fingerprint},
            "stages": {
                "native_publish": {"status": "complete", "published_count": 112},
                "aggregation": {"status": "success", "dataset_count": 140},
                "derived_publish": {"status": "success", "published_count": 140},
                "inventory": {"status": "complete"},
            },
        }
        (child_dir / "checkpoint.json").write_text(json.dumps(child_cp), encoding="utf-8")
        (child_dir / "resolution-input.json").write_text(json.dumps({
            "source_run": source_cp["run_id"], "input_fingerprint": fingerprint,
            "approval_evidence": evidence,
        }), encoding="utf-8")
        child_manifest = f"market-data/raw/tianqin/index/{child_id}/checkpoint.json"
        datasets = []
        for i, item in enumerate(child_jobs.values()):
            path = f"published/native-{i}.csv"
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("native", encoding="utf-8")
            datasets.append({"source": "Tianqin", "native": True, "symbol": item["symbol"],
                             "frequency": item["frequency"], "manifest": child_manifest,
                             "version": child_id, "path": path})
        for i, (symbol, frequency) in enumerate(
                (item["symbol"], f"derived-{index}")
                for item in source_cp["universe"] for index in range(10)):
            path = f"published/derived-{i}.csv"
            (self.root / path).write_text("derived", encoding="utf-8")
            datasets.append({"source": "Tianqin", "native": False, "symbol": symbol,
                             "frequency": frequency, "path": path})
        self.catalog_path.write_text(json.dumps({"datasets": datasets}), encoding="utf-8")
        result = resolver.resolve(source_dir, publish=True, allow_unpublished_source=True,
                                  approval_ref="approved-fixture")
        self.assertEqual(result, child_dir)

    def test_unpublished_postprocess_requires_all_112_jobs_and_112_140_counts(self):
        symbols = [f"KQ.i@DCE.p{i:02d}" for i in range(13)] + ["SSE.000852"]
        jobs = {f"{symbol}|{frequency}": {"symbol": symbol, "frequency": frequency, "status": "success"}
                for symbol in symbols for frequency in FREQUENCIES}
        checkpoint = {
            "run_id": "unpublished_resolution", "universe": [{"symbol": symbol} for symbol in symbols],
            "universe_frozen": True,
            "jobs": jobs, "resolution": {}, "stages": {
                "native_publish": {"status": "complete", "published_count": 112},
                "aggregation": {"status": "success", "dataset_count": 140},
                "derived_publish": {"status": "success", "published_count": 140},
                "inventory": {"status": "complete"},
            },
        }
        resolver._require_publishable_jobs(checkpoint)
        child_dir = self.root / "unpublished-resolution"
        child_dir.mkdir()
        datasets = ([{"source": "Tianqin", "native": True, "symbol": symbol, "frequency": frequency}
                     for symbol in symbols for frequency in FREQUENCIES]
                    + [{"source": "Tianqin", "native": False, "symbol": symbol,
                        "frequency": f"derived-{index}"}
                       for symbol in symbols for index in range(10)])
        self.catalog_path.write_text(json.dumps({"datasets": datasets}), encoding="utf-8")
        resolver._verify_postprocess(self.root, child_dir, checkpoint, unpublished=True)
        self.assertEqual(checkpoint["resolution"]["catalog_native_count"], 112)
        self.assertEqual(checkpoint["resolution"]["catalog_derived_count"], 140)
        jobs[next(iter(jobs))]["status"] = "failed"
        with self.assertRaisesRegex(RuntimeError, "all 112 jobs successful"):
            resolver._require_publishable_jobs(checkpoint)

    def test_approved_revisions_create_one_resolved_child_and_field_ledger(self):
        child_dir = resolver.resolve(self.source_dir)
        child_cp = json.loads((child_dir / "checkpoint.json").read_text(encoding="utf-8"))
        self.assertEqual(child_cp["resolution"]["resolved_jobs"], 15)
        self.assertEqual(child_cp["resolution"]["inherited_jobs"], 89)
        self.assertEqual(sum(job["status"] == "success" for job in child_cp["jobs"].values()), 104)
        resolved = next(job for job in child_cp["jobs"].values() if job.get("resolution_status") == "resolved")
        self.assertNotIn("conflict_timestamps", resolved)
        self.assertNotIn("quarantine_path", resolved)
        self.assertEqual(resolved["revision_resolution"]["status"], "resolved")
        self.assertEqual(resolved["count"], 3)
        self.assertEqual(resolved["first"], 100)
        self.assertEqual(resolved["last"], 300)
        self.assertEqual(resolved["appended_count"], 1)
        self.assertEqual(resolved["new_last"], 300)
        rows = store.read_csv(self.root / resolved["raw_path"])
        self.assertEqual(rows[0]["known_time"], "2026-09-24T10:00:00+08:00")
        self.assertEqual(rows[1]["known_time"], "2026-09-25T00:38:21+08:00")
        self.assertEqual(float(rows[1]["close"]), 102.0)
        ledger = json.loads((child_dir / "revision-ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ledger["records"]), 30)
        self.assertEqual({item["field"] for item in ledger["records"]}, {"close", "high"})
        self.assertIn("not independent authentication", ledger["semantics"])
        self.assertEqual((self.source_dir / "checkpoint.json").read_bytes(), self.original_checkpoint)
        same_dir = resolver.resolve(self.source_dir)
        self.assertEqual(same_dir, child_dir)
        self.assertEqual(len(list(self.raw_root.glob(f"{self.source_id}_resolution*"))), 1)

    def test_policy_approval_reference_is_frozen_for_published_parent_too(self):
        child_dir = resolver.resolve(self.source_dir, approval_ref="permanent-current-provider-policy")
        marker = json.loads((child_dir / "resolution-input.json").read_text(encoding="utf-8"))
        checkpoint = json.loads((child_dir / "checkpoint.json").read_text(encoding="utf-8"))
        expected = {"kind": "reference", "reference": "permanent-current-provider-policy"}
        self.assertEqual(marker["approval_evidence"], expected)
        self.assertEqual(checkpoint["resolution"]["approval_evidence"], expected)

    def test_serial_change_is_rejected(self):
        cp_path = self.source_dir / "checkpoint.json"
        cp = json.loads(cp_path.read_text(encoding="utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        qpath = self.root / entry["quarantine_path"]
        qrows = store.read_csv(qpath)
        qrows[1]["serial_id"] = 3
        qrows[2]["serial_id"] = 4
        store.atomic_write_csv(qpath, qrows)
        with self.assertRaisesRegex(ValueError, "serial identity differs between quarantine and raw evidence"):
            resolver.resolve(self.source_dir)
        qrows[1]["serial_id"] = 2
        qrows[2]["serial_id"] = 3
        store.atomic_write_csv(qpath, qrows)
        with self.assertRaisesRegex(ValueError, "input marker differs"):
            resolver.resolve(self.source_dir)

    def test_interrupted_child_recovers_only_when_existing_bytes_match(self):
        with patch.object(resolver, "_copy_artifact", side_effect=RuntimeError("simulated interruption")):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                resolver.resolve(self.source_dir)
        child_dir = self.raw_root / f"{self.source_id}_resolution"
        self.assertTrue((child_dir / "resolution-input.json").is_file())
        self.assertFalse((child_dir / "checkpoint.json").exists())
        partial_bar = next((child_dir / "bars").rglob("*.csv"))
        expected_bytes = partial_bar.read_bytes()
        partial_bar.write_bytes(b"corrupt partial output")
        with self.assertRaisesRegex(ValueError, "differs from deterministic input"):
            resolver.resolve(self.source_dir)
        partial_bar.write_bytes(expected_bytes)
        resumed = resolver.resolve(self.source_dir)
        self.assertEqual(resumed, child_dir)
        self.assertTrue((child_dir / "checkpoint.json").is_file())
        self.assertEqual((self.source_dir / "checkpoint.json").read_bytes(), self.original_checkpoint)

    def test_false_or_incomplete_conflict_timestamps_are_rejected(self):
        cp_path = self.source_dir / "checkpoint.json"
        cp = json.loads(cp_path.read_text(encoding="utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        entry["conflict_timestamps"] = [100]
        cp_path.write_text(json.dumps(cp), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflict ledger does not match"):
            resolver.resolve(self.source_dir)

    def test_missing_raw_serial_evidence_fails_closed(self):
        cp = json.loads(self.original_checkpoint.decode("utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        entry.pop("raw_serial_path")
        with self.assertRaisesRegex(ValueError, "raw serial evidence path is missing"):
            resolver._revision_merge(self.root, self.source_id, entry)

    def test_raw_serial_value_mismatch_fails_closed(self):
        cp = json.loads(self.original_checkpoint.decode("utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        serial_path = self.root / entry["raw_serial_path"]
        rows = store.read_csv(serial_path)
        rows[1]["close"] = "999"
        store.atomic_write_csv(serial_path, rows)
        with self.assertRaisesRegex(ValueError, "supplier OHLC/OI differs"):
            resolver._revision_merge(self.root, self.source_id, entry)

    def test_parent_snapshot_without_overlap_fails_as_unverified_seam(self):
        cp = json.loads(self.original_checkpoint.decode("utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        for field in ("quarantine_path", "raw_serial_path"):
            path = self.root / entry[field]
            rows = store.read_csv(path)
            for index, row in enumerate(rows):
                row["timestamp_ns"] = str(400 + index * 100)
                row["provider_time"] = row["timestamp_ns"]
                row["serial_id"] = str(4 + index)
            store.atomic_write_csv(path, rows)
        with self.assertRaisesRegex(ValueError, "unverified seam"):
            resolver._revision_merge(self.root, self.source_id, entry)

    def test_supplier_snapshot_serial_gap_fails_closed(self):
        cp = json.loads(self.original_checkpoint.decode("utf-8"))
        entry = next(item for item in cp["jobs"].values() if item["status"] == "conflict_pending")
        for field in ("quarantine_path", "raw_serial_path"):
            path = self.root / entry[field]
            rows = store.read_csv(path)
            rows[2]["serial_id"] = "4"
            store.atomic_write_csv(path, rows)
        with self.assertRaisesRegex(ValueError, "supplier snapshot contains a serial gap"):
            resolver._revision_merge(self.root, self.source_id, entry)

    def test_publish_requires_all_standard_stages_and_expected_catalog_scope(self):
        def fake_postprocess(child_dir, child_cp, reference_dir=None):
            child_cp["stages"].update({
                "native_publish": {"status": "complete", "published_count": 104},
                "aggregation": {"status": "success", "dataset_count": 130},
                "derived_publish": {"status": "success", "published_count": 130},
                "inventory": {"status": "complete"},
            })
            datasets = json.loads(self.catalog_path.read_text(encoding="utf-8"))["datasets"]
            for item in datasets:
                if item.get("native", True):
                    item["manifest"] = f"market-data/raw/tianqin/index/{child_cp['run_id']}/checkpoint.json"
                    item["version"] = child_cp["run_id"]
                    item["path"] = "native.csv"
            (self.root / "native.csv").write_text("fixture\n", encoding="utf-8")
            for i, (symbol, frequency) in enumerate(
                    (symbol, f"derived-{index}") for symbol in self.symbols for index in range(10)):
                path = f"derived-{i}.csv"
                (self.root / path).write_text("fixture\n", encoding="utf-8")
                datasets.append({"source": "Tianqin", "native": False, "symbol": symbol,
                                 "frequency": frequency, "path": path})
            self.catalog_path.write_text(json.dumps({"datasets": datasets}), encoding="utf-8")
            pipeline._save_checkpoint(child_dir, child_cp)
            return 0

        with patch.object(pipeline, "_postprocess_run", side_effect=fake_postprocess):
            child_dir = resolver.resolve(self.source_dir, publish=True)
            again = resolver.resolve(self.source_dir, publish=True)
            self.assertEqual(pipeline._postprocess_run.call_count, 1)
            self.assertEqual(again, child_dir)
        child_cp = json.loads((child_dir / "checkpoint.json").read_text(encoding="utf-8"))
        self.assertEqual(child_cp["resolution"]["status"], "published")
        self.assertEqual(child_cp["resolution"]["catalog_native_count"], 104)
        self.assertEqual(child_cp["resolution"]["catalog_derived_count"], 130)

    def test_numeric_identity_uses_exact_decimal_and_rejects_one_nanosecond_difference(self):
        symbol, frequency = "KQ.i@DCE.test", "1m"
        root = self.root
        parent = self.root / "identity-parent.csv"
        quarantine = self.root / "identity-quarantine.csv"
        serial_evidence = self.root / "identity-serial.csv"
        old = make_row(symbol, frequency, 1_775_696_700_000_000_000, 10)
        new = dict(old)
        new.update(timestamp_ns="1.7756967e18", provider_time="1775696700000000000.0", duration_seconds="6e1",
                   close="101", known_time="2026-09-25T00:00:00+08:00")
        store.atomic_write_csv(parent, [old])
        store.atomic_write_csv(quarantine, [new])
        store.atomic_write_csv(serial_evidence, [new])
        entry = {"symbol": symbol, "frequency": frequency, "parent_raw_path": str(parent),
                 "quarantine_path": str(quarantine), "parent_version": "parent_v1",
                 "raw_serial_path": str(serial_evidence),
                 "conflict_timestamps": [int(old["timestamp_ns"])]}
        rows, ledger, changed, _ = resolver._revision_merge(root, "source", entry)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(changed, [int(old["timestamp_ns"])])
        new["timestamp_ns"] = str(int(old["timestamp_ns"]) + 1)
        new["provider_time"] = new["timestamp_ns"]
        store.atomic_write_csv(quarantine, [new])
        store.atomic_write_csv(serial_evidence, [new])
        entry["conflict_timestamps"] = [int(old["timestamp_ns"])]
        with self.assertRaisesRegex(ValueError, "timestamp identity changed for serial_id"):
            resolver._revision_merge(root, "source", entry)

    def test_legacy_parent_missing_identity_fields_are_preserved(self):
        entry = next(item for item in json.loads(self.original_checkpoint)["jobs"].values()
                     if item["status"] == "conflict_pending" and item["frequency"] == "1m")
        parent = self.root / entry["parent_raw_path"]
        old_rows = store.read_csv(parent)
        for row in old_rows:
            row["provider_time"] = ""
            row["duration_seconds"] = ""
        store.atomic_write_csv(parent, old_rows)
        rows, ledger, changed, _ = resolver._revision_merge(self.root, self.source_id, entry)
        self.assertGreaterEqual(len(ledger), 1)
        self.assertEqual(changed, [200])
        self.assertEqual([row["provider_time"] for row in rows[:2]], ["", ""])
        self.assertEqual([row["duration_seconds"] for row in rows[:2]], ["", ""])
        self.assertEqual(rows[2]["provider_time"], "300")
        self.assertEqual(store.read_csv(parent), old_rows)

        old_rows[0]["provider_time"] = "101"
        store.atomic_write_csv(parent, old_rows)
        with self.assertRaisesRegex(ValueError, "provider_time must exactly equal timestamp_ns"):
            resolver._revision_merge(self.root, self.source_id, entry)


if __name__ == "__main__":
    unittest.main()
