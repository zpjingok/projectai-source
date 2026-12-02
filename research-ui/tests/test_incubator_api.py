import http.client
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from store import Store


class IncubatorApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = temporary_directory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name)
        self.store = Store(self.proj, self.proj / "research")

        class TestHandler(server.Handler):
            store = self.store

        self.httpd = sandbox_http_server(TestHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        conn.request("GET", path, None, headers or {})
        resp = conn.getresponse()
        body = resp.read()
        etag = resp.getheader("ETag")
        status = resp.status
        conn.close()
        return status, etag, body

    def test_incubator_signals_endpoint_missing_populated_and_etag_304(self):
        with patch.object(server, "PROJECT", self.proj):
            status, etag1, raw1 = self.get("/api/incubator/signals")
            self.assertEqual(status, 200)
            self.assertTrue(etag1)
            data1 = json.loads(raw1.decode("utf-8"))
            self.assertEqual(data1["strategies"], [])
            self.assertEqual(data1["signals"], [])

            status_304, _, raw_304 = self.get("/api/incubator/signals", {"If-None-Match": etag1})
            self.assertEqual(status_304, 304)
            self.assertEqual(raw_304, b"")

            idx_path = self.proj / "live_monitor" / "state" / "incubator" / "signals_index.json"
            idx_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema": "incubator_signals_index/v1",
                "updated_at": "2026-11-21T12:00:00+08:00",
                "strategies": [{"id": "cand_x", "label": "预备X", "forward_closed": 1}],
                "signals": [{"id": "inc:cand_x:KQ.i@DCE.p:60m:1763683200:long", "symbol": "KQ.i@DCE.p", "micro_tf": "60m"}],
            }
            idx_path.write_text(json.dumps(payload), encoding="utf-8")

            status2, etag2, raw2 = self.get("/api/incubator/signals", {"If-None-Match": etag1})
            self.assertEqual(status2, 200)
            self.assertNotEqual(etag2, etag1)
            self.assertEqual(json.loads(raw2.decode("utf-8")), payload)

            status2_304, _, _ = self.get("/api/incubator/signals", {"If-None-Match": etag2})
            self.assertEqual(status2_304, 304)

    def test_static_incubator_js_whitelisted(self):
        status, _, raw = self.get("/incubator-signals.js")
        self.assertEqual(status, 200)
        self.assertIn(b"IncubatorSignalsUI", raw)

    def test_workbench_keeps_saved_tracks_when_monitor_only_updates_one(self):
        monitor = self.proj / "live_monitor"
        plugins = monitor / "incubator" / "strategies"
        state = monitor / "state" / "incubator"
        (plugins / "_archive").mkdir(parents=True)
        state.mkdir(parents=True)
        for name in ("fast", "saved"):
            (plugins / f"{name}.py").touch()
        (plugins / "_archive" / "retired.py").touch()

        def ledger(name, day, signal_time):
            payload = {
                "summary": {"id": name, "label": name},
                "updated_at": f"2026-11-{day}T12:00:00+08:00",
                "signals": [{"id": f"{name}-{signal_time}", "strategy_id": name,
                             "signal_time": signal_time, "symbol": "p", "micro_tf": "60m"}],
            }
            (state / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
            return payload

        fast = ledger("fast", 22, 2)
        saved = ledger("saved", 21, 1)
        ledger("retired", 20, 0)
        (state / "signals_index.json").write_text(json.dumps({
            "strategies": [fast["summary"]], "signals": fast["signals"],
        }), encoding="utf-8")

        with patch.object(server, "PROJECT", self.proj):
            status, etag, raw = self.get("/api/incubator/signals")
            self.assertEqual(status, 200)
            payload = json.loads(raw)
            self.assertEqual(payload["updated_at"], fast["updated_at"])
            self.assertEqual(payload["strategies"], [
                dict(fast["summary"], updated_at=fast["updated_at"]),
                dict(saved["summary"], updated_at=saved["updated_at"]),
            ])
            self.assertEqual(payload["signals"], fast["signals"] + saved["signals"])
            self.assertEqual(self.get("/api/incubator/signals", {"If-None-Match": etag})[0], 304)

            refreshed = ledger("fast", 23, 3)
            status, _, raw = self.get("/api/incubator/signals", {"If-None-Match": etag})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw)["signals"], refreshed["signals"] + saved["signals"])


if __name__ == "__main__":
    unittest.main()
