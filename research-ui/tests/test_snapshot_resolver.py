import json
import http.client
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
TEST_TMP = Path(os.environ.get("RESEARCH_UI_TEST_TMP", Path(__file__).parents[1] / "runtime" / "tests")) / "snapshot-resolver"
TEST_TMP.mkdir(parents=True, exist_ok=True)
from snapshot_resolver import load_verified_snapshot, resolve_snapshot, restore_snapshot_copy, snapshot_digest
import server
from server import _trusted_snapshot, prepare_copied_sample
from store import Store


class SnapshotResolverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=TEST_TMP)
        self.project = Path(self.temp.name)
        self.strategy = self.project / "strategy-research-v2" / "STR-V2-0001_test"
        self.datasets = self.strategy / "datasets"
        self.datasets.mkdir(parents=True)
        self.snapshot = {
            "dataset_id": "fixture:X:1d:v1",
            "contract_id": "fixture:X",
            "timeframe": "1d",
            "bars": [{"time": 1, "open": 1, "high": 2, "low": 0, "close": 1}],
        }
        suffix = snapshot_digest(self.snapshot)[:24]
        self.expected = self.datasets / f"fixture_X_1d_v1-{suffix}.json"
        self.sample = {
            "snapshot_path": self.expected.relative_to(self.project).as_posix(),
            "dataset_id": self.snapshot["dataset_id"],
            "contract_id": self.snapshot["contract_id"],
            "timeframe": self.snapshot["timeframe"],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_recovers_only_same_strategy_same_identity_same_digest(self):
        candidate = self.datasets / "odd-name.js_n"
        candidate.write_text(json.dumps(self.snapshot, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(resolve_snapshot(self.project, self.strategy, self.sample), candidate.resolve())
        loaded_path, loaded_value = load_verified_snapshot(self.project, self.strategy, self.sample)
        self.assertEqual(loaded_path, candidate.resolve())
        self.assertEqual(loaded_value, self.snapshot)
        restored = restore_snapshot_copy(self.project, self.strategy, self.sample)
        self.assertEqual(restored, self.expected.resolve())
        self.assertEqual(json.loads(self.expected.read_text(encoding="utf-8")), self.snapshot)
        self.assertEqual(candidate.read_bytes(), self.expected.read_bytes())

    def test_equivalent_duplicates_resolve_and_wrong_identity_is_ignored(self):
        one = self.datasets / "one.json"
        two = self.datasets / "two.json"
        one.write_text(json.dumps(self.snapshot), encoding="utf-8")
        two.write_text(json.dumps(self.snapshot, indent=2), encoding="utf-8")
        wrong = {**self.snapshot, "dataset_id": "fixture:X:1d:other"}
        (self.datasets / "wrong.json").write_text(json.dumps(wrong), encoding="utf-8")
        self.assertEqual(resolve_snapshot(self.project, self.strategy, self.sample), one.resolve())
        loaded_path, loaded_value = load_verified_snapshot(self.project, self.strategy, self.sample)
        self.assertEqual(loaded_path, one.resolve())
        self.assertEqual(loaded_value, self.snapshot)

    def test_rejects_digest_mismatch_and_cross_strategy_candidates(self):
        wrong_content = {**self.snapshot, "bars": [{"time": 1, "close": 999}]}
        (self.datasets / "candidate.json").write_text(json.dumps(wrong_content), encoding="utf-8")
        other = self.project / "strategy-research-v2" / "STR-V2-0002_other" / "datasets"
        other.mkdir(parents=True)
        (other / "copy.json").write_text(json.dumps(self.snapshot), encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_snapshot(self.project, self.strategy, self.sample)

    def test_invalid_present_target_is_not_silently_replaced_by_another_candidate(self):
        self.expected.write_text(json.dumps({**self.snapshot, "bars": []}), encoding="utf-8")
        (self.datasets / "good-other-name.json").write_text(json.dumps(self.snapshot), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "failed identity or digest"):
            resolve_snapshot(self.project, self.strategy, self.sample)

    def test_existing_noncanonical_legacy_path_remains_readable(self):
        path = self.datasets / "legacy.json"
        path.write_text(json.dumps(self.snapshot), encoding="utf-8")
        self.sample["snapshot_path"] = path.relative_to(self.project).as_posix()
        self.assertEqual(resolve_snapshot(self.project, self.strategy, self.sample), path.resolve())

    def test_direct_legacy_snapshot_may_omit_identity_fields_but_recovery_may_not(self):
        legacy = {"bars": [{"time": 1, "source_time": "wall-clock", "open": 1, "high": 2, "low": 0, "close": 1}]}
        path = self.datasets / "legacy.json"
        path.write_text(json.dumps(legacy), encoding="utf-8")
        self.sample["snapshot_path"] = path.relative_to(self.project).as_posix()
        self.assertEqual(resolve_snapshot(self.project, self.strategy, self.sample), path.resolve())
        path.unlink()
        candidate = self.datasets / "legacy-candidate.json"
        candidate.write_text(json.dumps(legacy), encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_snapshot(self.project, self.strategy, self.sample)

    def test_retired_wind_snapshot_is_not_read_or_restored(self):
        self.sample.update(contract_id="wind:X", dataset_id="wind:X:1d:v1")
        self.expected.write_text(json.dumps({**self.snapshot, "contract_id": "wind:X", "dataset_id": "wind:X:1d:v1"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            load_verified_snapshot(self.project, self.strategy, self.sample)
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            restore_snapshot_copy(self.project, self.strategy, self.sample)

    def test_retired_wind_source_is_rejected_without_a_wind_dataset_id(self):
        self.sample.update(contract_id="mt4:X", dataset_id="D-OLD", source="Wind")
        self.expected.write_text(json.dumps(self.snapshot), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "来源已退役"):
            load_verified_snapshot(self.project, self.strategy, self.sample)

    def test_copy_and_update_use_trusted_fallback_without_live_bars(self):
        store = Store(self.project, self.project / "strategy-research-v2")
        strategy = store.create("snapshot fallback")
        market = {
            "dataset_id": self.snapshot["dataset_id"], "contract_id": self.snapshot["contract_id"], "timeframe": self.snapshot["timeframe"], "symbol": "X",
            "bars": [
                {"time": "t0", "source_time": "wall-t0", "open": 1, "high": 2, "low": 0, "close": 1, "is_complete": True},
                {"time": "t1", "source_time": "wall-t1", "open": 1, "high": 3, "low": 0, "close": 2, "is_complete": True},
            ],
        }
        payload = {
            "contract_id": market["contract_id"], "timeframe": market["timeframe"], "dataset_id": market["dataset_id"],
            "direction": "long", "category": "pending", "ma_config": [],
            "context": {"start_time": "t0", "end_time": "t1", "low": 0, "high": 3},
            "entry_ma": {"start_time": "t0", "end_time": "t1", "low": 0, "high": 3},
            "dataset_snapshot": market,
        }
        sample = store.add_sample(strategy["id"], payload)
        expected = self.project / sample["snapshot_path"]
        candidate = expected.with_name("renamed-corrupt-suffix.js_n")
        expected.rename(candidate)
        old_store, old_matching = server.Handler.store, server.Handler._matching
        server.Handler.store, server.Handler._matching = store, None
        httpd = sandbox_http_server(server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True); thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
            conn.request("GET", f"/api/strategies/{strategy['id']}/samples/{sample['id']}/dataset")
            response = conn.getresponse(); raw_response = response.read()
            api_payload = json.loads(raw_response)
            self.assertEqual(response.status, 200)
            self.assertEqual(api_payload["dataset_id"], market["dataset_id"])
            self.assertEqual(len(api_payload["bars"]), 2)
            self.assertEqual(api_payload, {
                "dataset_id": market["dataset_id"], "contract_id": market["contract_id"],
                "symbol": "X", "timeframe": market["timeframe"], "status": "available",
                "source": None, "bars": market["bars"], "time_basis": None,
                "source_manifest": None, "source_paths": [], "aggregation_policy": None,
                "review_flags": [], "warning": None, "conflicts": [],
            })
            snapshot_file = candidate
            original_read_text = Path.read_text
            verified_snapshot_reads = []

            def counted_read_text(path, *args, **kwargs):
                if path.resolve() == snapshot_file.resolve():
                    verified_snapshot_reads.append(path)
                return original_read_text(path, *args, **kwargs)

            with patch.object(Path, "read_text", counted_read_text):
                conn.request("GET", f"/api/strategies/{strategy['id']}/samples/{sample['id']}/dataset")
                response = conn.getresponse(); second_response = response.read()
                self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(second_response), api_payload)
            self.assertEqual(len(verified_snapshot_reads), 1, "GET should read and parse the verified snapshot once")
            self.assertNotIn("snapshot_path", api_payload)
            self.assertNotIn("dataset_snapshot", api_payload)
            conn.close()
        finally:
            httpd.shutdown(); thread.join(); httpd.server_close()
            server.Handler.store, server.Handler._matching = old_store, old_matching
        trusted = _trusted_snapshot(store, strategy["id"], sample)
        self.assertEqual(trusted["bars"], market["bars"])
        copy_payload, copied_data = prepare_copied_sample(store, strategy["id"], {"copy_from_sample_id": sample["id"]})
        self.assertEqual(copied_data["bars"], market["bars"])
        self.assertEqual(copy_payload["copied_from_sample_id"], sample["id"])
        lookup = Store._snapshot_source_time_lookup(sample, strategy["folder"], self.project)
        self.assertEqual(lookup["t0"]["value"], "wall-t0")
        revised = store.update_sample(strategy["id"], sample["id"], {"note": "revised from frozen source"})
        self.assertEqual(json.loads((self.project / revised["snapshot_path"]).read_text(encoding="utf-8"))["bars"], market["bars"])
        self.assertTrue(candidate.is_file())


if __name__ == "__main__":
    unittest.main()
