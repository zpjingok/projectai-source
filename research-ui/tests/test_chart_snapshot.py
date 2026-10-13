import json
import http.client
import threading
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from snapshot_resolver import load_verified_snapshot
import server
from store import Store


def payload(snapshot=True):
    value = {
        "contract_id": "X.CZC", "timeframe": "1d", "dataset_id": "ds-v1",
        "direction": "long", "category": "pending",
        "context": {"start_time": "t0", "end_time": "t2", "low": 9, "high": 14, "note": "用户标注"},
        "entry_ma": {"start_time": "t0", "end_time": "t1", "low": 9, "high": 13},
        "entry_time": "t0", "exit_time": "t1", "entry_price_mode": "open",
        "exit_price_mode": "close", "ma_config": {"periods": [3]},
    }
    if snapshot:
        value["dataset_snapshot"] = {
            "dataset_id": "ds-v1", "contract_id": "X.CZC", "timeframe": "1d",
            "bars": [
                {"time": f"t{i}", "source_time": f"t{i}", "open": 10 + i,
                 "high": 12 + i, "low": 9 + i, "close": 11 + i,
                 "is_complete": True}
                for i in range(3)
            ],
        }
    return value


class ChartSnapshotTests(unittest.TestCase):
    def test_save_freezes_chart_and_progress_links_to_compact_sample_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("chart")
            sample = store.add_sample(strategy["id"], payload())
            folder = Path(strategy["folder_path"])
            self.assertEqual(sample["snapshot_status"], "created")
            self.assertEqual(sample["chart_snapshot_status"], "not_requested")
            self.assertEqual(sample["snapshot_image_status"], "not_requested")
            self.assertNotIn("chart_snapshot_path", sample)
            self.assertFalse(list((folder / "系统记录" / "snapshots").glob("*.svg")))
            frozen_path, frozen = load_verified_snapshot(root, folder, sample)
            self.assertEqual(frozen_path.resolve(), (root / sample["snapshot_path"]).resolve())
            self.assertEqual(frozen["bars"][0]["close"], 11)
            self.assertEqual(sample["context"]["note"], "用户标注")

            revised = store.update_sample(strategy["id"], sample["id"], {"note": "new"})
            self.assertEqual(revised["revision"], 2)
            self.assertEqual(revised["chart_snapshot_status"], "not_requested")
            self.assertEqual(revised["snapshot_image_status"], "not_requested")
            for key in ("chart_snapshot_path", "snapshot_image_path", "chart_snapshot_error", "snapshot_image_error", "snapshot_error"):
                self.assertNotIn(key, revised)
            revision_dir = folder / "系统记录" / "samples" / "revisions"
            self.assertTrue((revision_dir / "S-0001.r000001.json").is_file())
            self.assertTrue((revision_dir / "S-0001.r000002.json").is_file())
            reopened = Store(root, root / "store")
            current = reopened.samples(strategy["id"])[0]
            _, reopened_frozen = load_verified_snapshot(root, folder, current)
            self.assertEqual(reopened_frozen["bars"], frozen["bars"])

    def test_explicit_render_request_is_rejected_and_legacy_paths_remain_readable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("explicit chart")
            with self.assertRaisesRegex(ValueError, "static_chart_generation_disabled"):
                store.add_sample(strategy["id"], payload(), render_chart=True)
            self.assertEqual(store.samples(strategy["id"]), [])
            self.assertFalse(list((Path(strategy["folder_path"]) / "系统记录" / "snapshots").glob("*.svg")))

            # Existing chart paths remain readable from old saved revisions.
            legacy = root / "legacy.svg"
            legacy.write_text("<svg>historical</svg>", encoding="utf-8")
            old = {"id": "S-0001", "chart_snapshot_path": str(legacy)}
            self.assertTrue(Path(old["chart_snapshot_path"]).is_file())

    def test_explicit_render_request_is_rejected_before_create_or_update(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("chart failure")
            with self.assertRaisesRegex(ValueError, "static_chart_generation_disabled"):
                store.add_sample(strategy["id"], payload(), render_chart=True)
            self.assertEqual(store.samples(strategy["id"]), [])
            self.assertFalse((store._machine_dir(store._item(strategy["id"]), "samples") / "S-0001.json").exists())

            saved = store.add_sample(strategy["id"], payload())
            with self.assertRaisesRegex(ValueError, "static_chart_generation_disabled"):
                store.update_sample(strategy["id"], saved["id"], {"note": "opt-in failure"}, render_chart=True)
            current = store.samples(strategy["id"])[0]
            self.assertEqual(current["revision"], 1)
            self.assertEqual(current.get("note"), saved.get("note"))
            self.assertEqual(current["chart_snapshot_status"], "not_requested")

    def test_http_render_request_returns_stable_frontend_error_code(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("api chart rejection")
            old_store, old_matching = server.Handler.store, server.Handler._matching
            server.Handler.store, server.Handler._matching = store, None
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                body = {**payload(), "render_chart": True}
                conn.request("POST", f"/api/strategies/{strategy['id']}/samples",
                             json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
                response = conn.getresponse()
                result = json.loads(response.read())
                conn.close()
                self.assertEqual(response.status, 400)
                self.assertEqual(result["code"], "static_chart_generation_disabled")
                self.assertEqual(result["error"], "static_chart_generation_disabled")
                self.assertEqual(store.samples(strategy["id"]), [])
            finally:
                httpd.shutdown()
                thread.join()
                httpd.server_close()
                server.Handler.store, server.Handler._matching = old_store, old_matching

    def test_without_snapshot_remains_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / "store")
            strategy = store.create("no source")
            sample = store.add_sample(strategy["id"], payload(False))
            self.assertEqual(sample["chart_snapshot_status"], "unavailable")
            self.assertNotIn("chart_snapshot_path", sample)


if __name__ == "__main__":
    unittest.main()
