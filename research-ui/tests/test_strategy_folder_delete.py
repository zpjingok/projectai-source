import copy
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from unittest.mock import patch

HERE = Path(__file__).parents[1]
REVIEW = Path(os.environ.get("RESEARCH_UI_TEST_TMP", HERE / "runtime" / "tests")) / "strategy-folder-delete"
REVIEW.mkdir(parents=True, exist_ok=True)
(REVIEW / "tmp").mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))

from matching_store import ActiveScanConflict, MatchingStore
from store import Store
import server

RULE = {"schema":"research.rule/v1","rule_id":"safe-rule","version":"v1","name":"fixture","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","conditions":[{"feature":"close_ma_gap","params":{"period":2},"op":"gt","threshold":0,"offset":0}],"boxes":{"context":{"bars_before":1,"bars_after":0}}}


class StrategyFolderDeleteTests(unittest.TestCase):
    def make_store(self, base):
        self.assertTrue(Path(base).resolve().is_relative_to(REVIEW.resolve()))
        root = Path(base) / "project"
        root.mkdir(parents=True, exist_ok=True)
        return Store(root, root / "strategy-research-v2")

    def strategy(self, store, name="fixture"):
        item = store.create(name)
        # These tests cover the legacy v2 deletion contract; the application
        # now creates new strategies with continuous/v1 storage by default.
        d=store._load(); d["strategies"][item["id"]].pop("storage_layout",None); d["strategies"][item["id"]]["storage_generation"]="v2"; store._save(d)
        return item, Path(item["folder_path"])

    def test_default_soft_delete_preserves_folder_and_hard_delete_only_removes_target(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); soft, soft_folder = self.strategy(store, "soft")
            kept = store.delete_strategy(soft["id"])
            self.assertFalse(kept["folder_deleted"]); self.assertTrue(soft_folder.is_dir())
            hard, hard_folder = self.strategy(store, "hard")
            sibling = Path(store.root) / "root-sentinel.txt"; sibling.write_text("keep", encoding="utf-8")
            result = store.delete_strategy(hard["id"], delete_folder=True, expected_folder_path=str(hard_folder))
            self.assertTrue(result["folder_deleted"]); self.assertFalse(hard_folder.exists())
            self.assertTrue(soft_folder.is_dir()); self.assertEqual(sibling.read_text(encoding="utf-8"), "keep")
            self.assertEqual(result["strategy"]["id"], hard["id"])

    def test_missing_folder_is_explicit_and_unknown_id_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store); shutil.rmtree(folder)
            result = store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            self.assertTrue(result["folder_was_missing"]); self.assertFalse(result["folder_deleted"])
            with self.assertRaises(KeyError): store.delete_strategy("STR-V2-9999")

    def test_invalid_registration_paths_duplicate_and_legacy_are_refused(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store); other, other_folder = self.strategy(store, "other")
            outside = Path(tmp) / "outside"; outside.mkdir()
            for bad in (str(store.root), str(outside), str(other_folder), str(Path(tmp) / "project" / "strategy-research-v2" / "OTHER_x")):
                d = store._load(); d["strategies"][item["id"]]["folder"] = bad; store._save(d)
                with self.assertRaises(ValueError): store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=bad)
                d["strategies"][item["id"]]["folder"] = str(folder); store._save(d)
            self.assertTrue(other_folder.exists()); self.assertTrue(outside.exists())
            d = store._load(); d["strategies"]["STR-V2-7777"] = {**d["strategies"][item["id"]], "id":"STR-V2-7777"}; store._save(d)
            with self.assertRaisesRegex(ValueError, "another strategy"):
                store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            d["strategies"].pop("STR-V2-7777"); d["strategies"][item["id"]]["storage_generation"]="legacy"; store._save(d)
            with self.assertRaisesRegex(ValueError, "v2 or continuous/v1"):
                store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))

    def test_hard_delete_supports_registered_continuous_v1_strategy(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store=self.make_store(tmp); item=store.create("continuous deletion fixture"); folder=Path(item["folder_path"])
            self.assertEqual(item["storage_generation"],"continuous/v1")
            result=store.delete_strategy(item["id"],delete_folder=True,expected_folder_path=str(folder))
            self.assertTrue(result["folder_deleted"]); self.assertFalse(folder.exists())

    def test_hard_delete_is_disabled_when_configured_root_is_the_legacy_archive(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            project = Path(tmp) / "project"; project.mkdir()
            legacy_root = project / "strategy-research"
            store = Store(project, legacy_root); item = store.create("legacy-root fixture")
            d=store._load(); d["strategies"][item["id"]].pop("storage_layout",None); d["strategies"][item["id"]]["storage_generation"]="v2"; store._save(d)
            with self.assertRaisesRegex(ValueError, "legacy strategy-research archive"):
                store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=item["folder_path"])
            self.assertTrue(Path(item["folder_path"]).exists())

    def test_reparse_point_inside_target_is_refused_before_delete(self):
        if os.name != "nt": self.skipTest("Windows junction validation requires Windows")
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store)
            link_target = Path(tmp) / "junction-target"; link_target.mkdir()
            link = folder / "junction"
            # Both paths were confirmed below this test's review-scoped temp root.
            import subprocess
            proc = subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(link), str(link_target)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            try:
                with self.assertRaisesRegex(ValueError, "reparse point"):
                    store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
                self.assertTrue(folder.exists()); self.assertTrue(link_target.exists())
            finally:
                os.rmdir(link)

    def test_rmtree_partial_failure_keeps_index_and_index_save_failure_is_not_success(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store)
            (folder / "partial.txt").write_text("fixture", encoding="utf-8")
            def partial_then_fail(path):
                (Path(path) / "partial.txt").unlink()
                raise OSError("injected partial failure")
            with patch("store.shutil.rmtree", side_effect=partial_then_fail):
                with self.assertRaisesRegex(RuntimeError, "目录未完整删除，策略仍保留，部分文件可能已删除"):
                    store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            self.assertIn(item["id"], store._load()["strategies"]); self.assertTrue(folder.exists())
            with patch.object(store, "_save", side_effect=OSError("injected index failure")):
                with self.assertRaisesRegex(RuntimeError, "目录可能已删除"):
                    store.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            self.assertFalse(folder.exists()); self.assertIn(item["id"], store._load()["strategies"])

    def test_body_contract_and_detail_capability_marker_over_http(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store)
            old_store, old_matching = server.Handler.store, server.Handler._matching
            server.Handler.store = store; server.Handler._matching = None
            httpd = sandbox_http_server(server.Handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True); thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                conn.request("GET", "/api/strategies/" + item["id"]); response = conn.getresponse()
                detail = json.loads(response.read()); self.assertTrue(detail["folder_delete_supported"])
                self.assertEqual(detail["strategy"]["folder_path"], str(folder))
                cases = (({"delete_folder":"true","expected_folder_path":str(folder)},400), ({"delete_folder":1,"expected_folder_path":str(folder)},400), ({"unknown":True},400), ({"delete_folder":True},400), ({"delete_folder":True,"expected_folder_path":5},400), ({"delete_folder":True,"expected_folder_path":str(folder)+"-changed"},400))
                for body, expected in cases:
                    conn.request("DELETE", "/api/strategies/" + item["id"], json.dumps(body), {"Content-Type":"application/json"})
                    response = conn.getresponse(); response.read(); self.assertEqual(response.status, expected)
                server.Handler._matching._active_sids[item["id"]]=1
                conn.request("DELETE", "/api/strategies/" + item["id"], json.dumps({"delete_folder":True,"expected_folder_path":str(folder)}), {"Content-Type":"application/json"})
                response = conn.getresponse(); response.read(); self.assertEqual(response.status, 409)
                server.Handler._matching._active_sids.pop(item["id"])
                conn.request("DELETE", "/api/strategies/" + item["id"])
                response = conn.getresponse(); payload = json.loads(response.read())
                self.assertEqual(response.status, 200); self.assertTrue(payload["deleted"]); self.assertFalse(payload["folder_deleted"]); self.assertTrue(folder.exists())
                conn.close()
            finally:
                httpd.shutdown(); thread.join(); httpd.server_close()
                server.Handler.store = old_store; server.Handler._matching = old_matching

    def test_active_scan_blocks_delete_then_allows_it_without_recreating_folder(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store)
            entered, release = threading.Event(), threading.Event()
            def loader(*_):
                entered.set(); release.wait(5)
                return {"dataset_id":"fixture:v1","contract_id":"mt4:TEST","timeframe":"60m","status":"available","bars":[{"time":1,"open":1,"high":2,"low":0,"close":1,"is_complete":True}]}
            matching = MatchingStore(store, loader, recover=False); matching.put_rule(item["id"], copy.deepcopy(RULE))
            run = matching.start_scan(item["id"], {"rule_id":"safe-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
            self.assertTrue(entered.wait(2))
            with self.assertRaises(ActiveScanConflict):
                matching.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            release.set()
            deadline = time.time() + 4
            while time.time() < deadline and matching.get_run(item["id"], run["run_id"])["run"]["status"] in ("queued", "running"):
                time.sleep(.01)
            while time.time() < deadline and item["id"] in matching._active_sids:
                time.sleep(.01)
            self.assertNotIn(item["id"], matching._active_sids, "terminal run has released its active-scan lease")
            result = matching.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder))
            self.assertTrue(result["folder_deleted"]); self.assertFalse(folder.exists())

    def test_concurrent_rule_write_and_delete_leave_no_recreated_directory(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, folder = self.strategy(store)
            matching = MatchingStore(store, lambda *_: None, recover=False); barrier = threading.Barrier(3); outcomes=[]
            def write_rule():
                barrier.wait()
                try: matching.put_rule(item["id"], copy.deepcopy(RULE)); outcomes.append("written")
                except KeyError: outcomes.append("missing")
            def delete():
                barrier.wait()
                try: matching.delete_strategy(item["id"], delete_folder=True, expected_folder_path=str(folder)); outcomes.append("deleted")
                except KeyError: outcomes.append("already-deleted")
            a=threading.Thread(target=write_rule); b=threading.Thread(target=delete); a.start(); b.start(); barrier.wait(); a.join(); b.join()
            self.assertIn("deleted", outcomes); self.assertFalse(folder.exists())

    def test_feedback_path_resolution_and_write_are_inside_matching_lock(self):
        with tempfile.TemporaryDirectory(dir=REVIEW / "tmp") as tmp:
            store = self.make_store(tmp); item, _ = self.strategy(store)
            matching = MatchingStore(store, lambda *_: None, recover=False)
            run_folder = matching._scan_root(item["id"]) / "R-fixture"
            run_folder.mkdir(parents=True)
            (run_folder / "manifest.json").write_text(json.dumps({"run_id":"R-fixture","status":"completed"}), encoding="utf-8")
            (run_folder / "matches.json").write_text(json.dumps([{"match_id":"M-000001"}]), encoding="utf-8")
            (run_folder / "feedback.json").write_text("[]", encoding="utf-8")
            (run_folder / "rule.json").write_text(json.dumps(RULE), encoding="utf-8")
            original = matching._run_folder
            def checked_run_folder(sid, rid):
                self.assertTrue(matching._lock._is_owned())
                return original(sid, rid)
            with patch.object(matching, "_run_folder", side_effect=checked_run_folder):
                result = matching.add_feedback(item["id"], "R-fixture", "M-000001", {"pattern_fit":"uncertain","note":"fixture","box_notes":{},"expected_revision":0})
            self.assertEqual(result["feedback"]["revision"], 1)
            self.assertEqual(json.loads((run_folder / "feedback.json").read_text(encoding="utf-8"))[0]["note"], "fixture")


if __name__ == "__main__": unittest.main()
