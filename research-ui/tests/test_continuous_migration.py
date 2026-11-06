import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from unittest.mock import patch

HERE = Path(__file__).parents[1]
sys.path.insert(0, str(HERE))

import continuous_migration
from continuous_migration import inspect_migration, migrate_strategies
from server import Handler
from store import CONTINUOUS_LAYOUT, Store


class ContinuousMigrationTests(unittest.TestCase):
    def setUp(self):
        test_temp = Path(os.environ.get("RESEARCH_UI_TEST_TMP", HERE / "runtime" / "tests")) / "continuous-migration"
        test_temp.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=test_temp)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        self.store = Store(self.project, self.project / "strategy-research-v2")
        self.strategy = self.store.create("migration fixture")
        self.sid = self.strategy["id"]
        self.root = Path(self.strategy["folder_path"])
        folder_rel = self.root.relative_to(self.project).as_posix()
        index = self.store._load()
        item = index["strategies"][self.sid]
        sample = {"id": "S-0001", "deleted": True, "revision": 1,
                  "dataset_id": "fixture:old", "contract_id": "mt4:FIX", "timeframe": "60m",
                  "snapshot_path": f"{folder_rel}/datasets/frozen.json", "chart_snapshot_path": f"{folder_rel}/snapshots/old.svg"}
        source_samples = self.root / "samples"
        (source_samples / "revisions").mkdir(parents=True)
        raw_sample = json.dumps(sample, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        (source_samples / "S-0001.json").write_bytes(raw_sample)
        (source_samples / "revisions" / "S-0001.r000001.json").write_bytes(raw_sample)
        (self.root / "datasets").mkdir()
        frozen = b'{"dataset_id":"fixture:old","contract_id":"mt4:FIX","timeframe":"60m","bars":[]}\n'
        (self.root / "datasets" / "frozen.json").write_bytes(frozen)
        (self.root / "snapshots").mkdir()
        (self.root / "snapshots" / "old.svg").write_text("<svg></svg>", encoding="utf-8")
        (self.root / "batches").mkdir()
        (self.root / "batches" / "B-legacy.reviewed-matches.md").write_text("# Old reviewed evidence\n", encoding="utf-8")
        item["sample_ids"] = ["S-0001"]
        item["latest_batch_id"] = "B-legacy"
        item["research_progress"] = {"status": "candidate", "note": "旧结论待复核", "artifacts": [{"label": "历史研究", "path": "research/R-old/说明.md"}], "history": []}
        item["review_progress"] = {"run_id": "R-old", "match_id": "M-old", "filter": "reviewed"}
        item.pop("storage_layout", None)
        item["storage_generation"] = "v2"
        self.store._save(index)
        self.raw_sample = raw_sample
        self.frozen = frozen

    def tearDown(self):
        self.temp.cleanup()

    def tree_state(self, root=None):
        root = root or self.root
        return {path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
                for path in root.rglob("*")}

    def test_dry_run_is_read_only_apply_preserves_sources_deleted_flag_and_is_idempotent(self):
        index_before = self.store.index.read_bytes()
        report = inspect_migration(self.store, [self.sid])
        self.assertTrue(report["ready"])
        self.assertEqual(self.store.index.read_bytes(), index_before)
        self.assertFalse((self.root / "系统记录" / "samples" / "S-0001.json").exists())

        first = migrate_strategies(self.store, [self.sid])
        self.assertEqual(first["migrated"], [self.sid])
        self.assertEqual((self.root / "samples" / "S-0001.json").read_bytes(), self.raw_sample)
        self.assertEqual((self.root / "datasets" / "frozen.json").read_bytes(), self.frozen)
        item = self.store._item(self.sid)
        self.assertEqual(item["storage_layout"], CONTINUOUS_LAYOUT)
        self.assertEqual(item["latest_batch_id"], "B-legacy")
        self.assertEqual(item["research_progress"]["status"], "candidate")
        self.assertEqual(item["review_progress"], {"run_id": "R-old", "match_id": "M-old", "filter": "reviewed"})
        contract = self.store.research_contract(self.sid)
        self.assertTrue(Path(contract["paths"]["entrypoint"]["absolute_path"]).is_file())
        self.assertEqual(self.store.samples(self.sid, include_deleted=True)[0]["deleted"], True)
        self.assertEqual(self.store.samples(self.sid), [])
        copied = self.root / "系统记录" / "samples" / "S-0001.json"
        self.assertEqual(copied.read_bytes(), self.raw_sample)
        self.assertEqual(migrate_strategies(self.store, [self.sid])["migrated"], [])
        self.assertEqual(copied.read_bytes(), self.raw_sample)

    def test_destination_conflict_prevents_any_copy_or_index_switch(self):
        target = self.root / "系统记录" / "samples" / "S-0001.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'{"note":"user data"}')
        before = self.store.index.read_bytes()
        with self.assertRaisesRegex(ValueError, "destination conflicts"):
            migrate_strategies(self.store, [self.sid])
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertEqual(target.read_bytes(), b'{"note":"user data"}')
        self.assertFalse((self.root / "系统记录" / "datasets" / "frozen.json").exists())

    def test_nested_and_top_level_scans_collision_is_rejected_during_preflight(self):
        nested = self.root / "rules" / "scans" / "run-old" / "manifest.json"
        direct = self.root / "scans" / "run-old" / "manifest.json"
        nested.parent.mkdir(parents=True)
        direct.parent.mkdir(parents=True)
        nested.write_text('{"run":"nested"}', encoding="utf-8")
        direct.write_text('{"run":"direct"}', encoding="utf-8")
        report = inspect_migration(self.store, [self.sid])
        self.assertFalse(report["ready"])
        self.assertEqual(report["strategies"][0]["conflicts"], [str(self.root / "系统记录" / "scans" / "run-old" / "manifest.json")])
        self.assertFalse((self.root / "系统记录" / "samples" / "S-0001.json").exists())
        with self.assertRaisesRegex(ValueError, "destination conflicts"):
            migrate_strategies(self.store, [self.sid])

    def assert_wind_blocked_without_writes(self, expected_paths):
        before = self.store.index.read_bytes()
        tree_before = self.tree_state()
        report = inspect_migration(self.store, [self.sid])
        self.assertFalse(report["ready"])
        self.assertCountEqual([x["path"] for x in report["blocked_sources"]], expected_paths)
        self.assertTrue(all(set(x) == {"strategy_id", "path", "reason"} for x in report["blocked_sources"]))
        self.assertTrue(all(x["strategy_id"] == self.sid and x["reason"] for x in report["blocked_sources"]))
        self.assertEqual(self.store.index.read_bytes(), before)
        ledger = self.project / "runtime" / "tests" / "workflow-cleanup-20261010" / "continuous-migration.json"
        with self.assertRaisesRegex(ValueError, "migration blocked by retired Wind sources"):
            migrate_strategies(self.store, [self.sid])
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertEqual(self.tree_state(), tree_before)
        self.assertFalse(ledger.exists())
        self.assertEqual(list(ledger.parent.glob("strategy-index-before-continuous-*.json")), [])

    def test_wind_in_deleted_sample_and_revision_blocks_whole_strategy(self):
        for relative in ("samples/S-0001.json", "samples/revisions/S-0001.r000001.json"):
            path = self.root / relative
            value = json.loads(path.read_text(encoding="utf-8"))
            value["dataset_id"] = "wind:fixture:old"
            path.write_text(json.dumps(value), encoding="utf-8")
        self.assert_wind_blocked_without_writes([
            "samples/S-0001.json", "samples/revisions/S-0001.r000001.json"])

    def test_wind_nested_in_rules_scans_blocks_whole_strategy(self):
        path = self.root / "rules" / "scans" / "R-legacy" / "nested" / "manifest.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"run": {"inputs": [{"dataset_id": "wind:scan:fixture"}]}}), encoding="utf-8")
        self.assert_wind_blocked_without_writes(["rules/scans/R-legacy/nested/manifest.json"])

    def test_wind_json_source_under_dataset_id_folder_blocks_whole_strategy(self):
        dataset_root = self.root / "datasets" / "D-ID"
        dataset_root.mkdir(parents=True)
        for filename, source in (("source.json", "Wind Excel 导出"), ("aggregate.json", "Wind 聚合")):
            path = dataset_root / filename
            path.write_text(json.dumps({"metadata": {"source": source, "dataset_id": "D-ID"}}), encoding="utf-8-sig")
        self.assert_wind_blocked_without_writes(["datasets/D-ID/aggregate.json", "datasets/D-ID/source.json"])

    def test_one_wind_source_blocks_all_selected_strategy_plans(self):
        clean = self.store.create("non-Wind selected fixture")
        index = self.store._load()
        index["strategies"][clean["id"]].pop("storage_layout", None)
        self.store._save(index)
        wind_path = self.root / "scans" / "R-wind" / "manifest.json"
        wind_path.parent.mkdir(parents=True)
        wind_path.write_text(json.dumps({"run": {"source": "wind"}}), encoding="utf-8")
        selected = [self.sid, clean["id"]]
        tree_before = self.tree_state()
        clean_before = self.tree_state(Path(clean["folder_path"]))
        report = inspect_migration(self.store, selected)
        self.assertFalse(report["ready"])
        before = self.store.index.read_bytes()
        with self.assertRaisesRegex(ValueError, "migration blocked by retired Wind sources"):
            migrate_strategies(self.store, selected)
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertEqual(self.tree_state(), tree_before)
        self.assertEqual(self.tree_state(Path(clean["folder_path"])), clean_before)

    def test_dry_run_then_wind_source_change_is_rejected_before_copy(self):
        report = inspect_migration(self.store, [self.sid])
        self.assertTrue(report["ready"])
        path = self.root / "samples" / "S-0001.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        value["contract_id"] = "wind:fixture:changed-after-preflight"
        path.write_text(json.dumps(value), encoding="utf-8")
        before = self.store.index.read_bytes()
        tree_before = self.tree_state()
        with self.assertRaisesRegex(ValueError, "migration blocked by retired Wind sources"):
            migrate_strategies(self.store, [self.sid])
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertEqual(self.tree_state(), tree_before)

    def test_source_digest_is_rechecked_before_any_copy_and_before_reused_target(self):
        reused = self.root / "系统记录" / "samples" / "S-0001.json"
        reused.parent.mkdir(parents=True, exist_ok=True)
        reused.write_bytes(self.raw_sample)
        original_plan = continuous_migration._plan_strategy

        def plan_then_change_source(store, item):
            plan = original_plan(store, item)
            source = self.root / "samples" / "S-0001.json"
            source.write_bytes(source.read_bytes() + b" ")
            return plan

        before = self.store.index.read_bytes()
        with patch("continuous_migration._plan_strategy", side_effect=plan_then_change_source):
            with self.assertRaisesRegex(ValueError, "source changed after planning"):
                migrate_strategies(self.store, [self.sid])
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertEqual(reused.read_bytes(), self.raw_sample)
        self.assertFalse((self.root / "系统记录" / "datasets" / "frozen.json").exists())

    def test_refresh_failure_restores_original_index_and_keeps_copy_retryable(self):
        before = self.store.index.read_bytes()
        with patch.object(Store, "_write_md", side_effect=RuntimeError("injected refresh failure")):
            with self.assertRaisesRegex(RuntimeError, "rolled back to the prior index"):
                migrate_strategies(self.store, [self.sid])
        self.assertEqual(self.store.index.read_bytes(), before)
        self.assertIsNone(self.store._item(self.sid).get("storage_layout"))
        self.assertTrue((self.root / "系统记录" / "samples" / "S-0001.json").is_file())

    def test_api_legacy_batch_returns_410_and_old_chart_snapshot_remains_readable(self):
        migrate_strategies(self.store, [self.sid])
        batch_root = self.store._machine_dir(self.store._item(self.sid), "batches")
        (batch_root / "B-legacy.reviewed-matches.json").write_text(json.dumps({"matching_evidence": {"reviewed_count": 1, "unreviewed_count": 0}}), encoding="utf-8")
        old_store = Handler.store
        Handler.store = self.store
        httpd = sandbox_http_server(Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
            conn.request("GET", f"/api/strategies/{self.sid}")
            details = conn.getresponse()
            details_body = json.loads(details.read())
            self.assertEqual(details.status, 200)
            self.assertEqual(details_body["samples"], [])
            conn.request("POST", f"/api/strategies/{self.sid}/batches", "{}", {"Host": f"127.0.0.1:{httpd.server_port}", "Content-Type": "application/json"})
            response = conn.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, 410)
            self.assertEqual(body["replacement"], "POST /api/strategies/{strategy_id}/research/refresh")
            conn.request("GET", f"/api/strategies/{self.sid}/samples/S-0001/chart")
            image = conn.getresponse()
            self.assertEqual(image.status, 200)
            self.assertEqual(image.read(), b"<svg></svg>")
            sample_path = self.root / "系统记录" / "samples" / "S-0001.json"
            sample = json.loads(sample_path.read_text(encoding="utf-8"))
            sample.update(contract_id="mt4:FIX", dataset_id="D-OLD", source="Wind")
            sample_path.write_text(json.dumps(sample), encoding="utf-8")
            conn.request("GET", f"/api/strategies/{self.sid}/samples/S-0001/chart")
            retired_image = conn.getresponse()
            retired_body = json.loads(retired_image.read())
            self.assertEqual(retired_image.status, 410)
            self.assertEqual(retired_body["error"], "source_retired")
            conn.request("GET", f"/api/strategies/{self.sid}/batches/B-legacy/reviewed-matches.md")
            historical = conn.getresponse()
            text = historical.read().decode("utf-8")
            self.assertEqual(historical.status, 200)
            self.assertIn("历史复核资料", text)
            self.assertIn("# Old reviewed evidence", text)
            conn.request("GET", f"/api/strategies/{self.sid}/reviewed-export")
            export_response = conn.getresponse()
            exported = json.loads(export_response.read())
            self.assertTrue(exported["export"]["historical"])
            self.assertEqual(exported["export"]["current_entrypoint_url"], f"/api/strategies/{self.sid}/markdown")
            conn.request("GET", f"/api/strategies/{self.sid}/markdown")
            markdown = conn.getresponse()
            self.assertEqual(markdown.status, 200)
            self.assertIn("研究进度", markdown.read().decode("utf-8"))
        finally:
            httpd.shutdown()
            thread.join(timeout=2)
            httpd.server_close()
            Handler.store = old_store


if __name__ == "__main__":
    unittest.main()
