import http.client
import json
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
import server
from store import Store


def dataset(dataset_id, *, contract_id="TEST.CZC", timeframe="240m", close_offset=0):
    rows = [
        {"time": index, "open": 2 + close_offset, "high": 3 + close_offset,
         "low": 1 + close_offset, "close": 2.5 + close_offset, "is_complete": True}
        for index in range(1, 5)
    ]
    return {"dataset_id": dataset_id, "contract_id": contract_id, "symbol": "CZC",
            "timeframe": timeframe, "source": "isolated-test", "bars": rows}


def sample_payload(source):
    return {
        "contract_id": source["contract_id"], "timeframe": source["timeframe"],
        "dataset_id": source["dataset_id"], "direction": "long", "category": "pending",
        "context": {"start_time": 1, "end_time": 3, "low": 1, "high": 4},
        "entry_ma": None, "entry_candles": None, "exit_ma": None, "exit_candles": None,
        "entry_region": None, "entry_time": None, "exit_time": None,
        "entry_price_mode": "close", "exit_price_mode": "close", "ma_config": [],
        "entry_stop_loss": {"start_time": 1, "end_time": 3, "price": 1.5,
                            "reference_time": 3, "price_source": "manual"},
        # Client snapshots are untrusted and must be overwritten by server data.
        "dataset_snapshot": {**source, "bars": [{"time": 999, "close": 999}]},
    }


class SaveDatasetCacheTests(unittest.TestCase):
    def setUp(self):
        test_temp = Path(__file__).resolve().parents[1] / "runtime" / "tests"
        test_temp.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=test_temp)
        self.root = Path(self.temp.name)
        self.store = Store(self.root, self.root / "strategy-research")
        self.strategy = self.store.create("dataset cache save")
        self.old_store, self.old_matching = server.Handler.store, server.Handler._matching
        self.old_cache_limit = server._BARS_JSON_CACHE_LIMIT
        server.Handler.store, server.Handler._matching = self.store, None
        server._clear_bars_json_cache()
        self.httpd = sandbox_http_server(server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()
        server.Handler.store, server.Handler._matching = self.old_store, self.old_matching
        server._BARS_JSON_CACHE_LIMIT = self.old_cache_limit
        server._clear_bars_json_cache()
        self.temp.cleanup()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        raw = None if body is None else json.dumps(body).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        conn.request(method, path, raw, headers)
        response = conn.getresponse()
        result = json.loads(response.read())
        status = response.status
        conn.close()
        return status, result

    def request_bytes(self, method, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        conn.request(method, path)
        response = conn.getresponse()
        raw = response.read()
        status = response.status
        conn.close()
        return status, raw

    def get_bars(self, source):
        path = "/api/bars?contract_id=TEST.CZC&timeframe=240m&limit=0"
        status, result = self.request("GET", path)
        self.assertEqual(status, 200)
        self.assertEqual(result["dataset_id"], source["dataset_id"])

    def test_post_uses_exact_get_version_after_source_advances_and_patch_keeps_snapshot(self):
        vendor_status, vendor_bytes = self.request_bytes("GET", "/vendor/lightweight-charts.js")
        self.assertEqual(vendor_status, 200)
        self.assertEqual(vendor_bytes, (Path(__file__).parents[1] / "static/vendor/lightweight-charts.js").read_bytes())
        legacy_status, _ = self.request_bytes("GET", "/quote-monitor/ui/vendor/lightweight-charts.js")
        self.assertEqual(legacy_status, 404)

        original = dataset("stop-line-v1")
        newer = dataset("stop-line-v2", close_offset=100)
        live_source = {"dataset": original}
        with patch.object(server, "bars", side_effect=lambda *args, **kwargs: live_source["dataset"]) as load_bars:
            self.get_bars(original)
            live_source["dataset"] = newer
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples",
                                          sample_payload(original))
            self.assertEqual(status, 201, result)
            self.assertEqual(load_bars.call_count, 1, "POST must use the exact GET version already delivered")
            saved = result["sample"]
            self.assertEqual(saved["dataset_id"], original["dataset_id"])
            frozen = json.loads((self.root / saved["snapshot_path"]).read_text(encoding="utf-8"))
            self.assertEqual(frozen["bars"], original["bars"])
            self.assertEqual(len(frozen["bars"]), 4)
            patch_status, patched = self.request("PATCH", f"/api/strategies/{self.strategy['id']}/samples/{saved['id']}",
                                                 {"note": "保留旧版本"})
            self.assertEqual(patch_status, 200, patched)
            self.assertEqual(patched["sample"]["dataset_id"], original["dataset_id"])
            revised = json.loads((self.root / patched["sample"]["snapshot_path"]).read_text(encoding="utf-8"))
            self.assertEqual(revised["bars"], original["bars"])

    def test_forged_version_cache_eviction_and_restart_return_diagnostic_409(self):
        original = dataset("stop-line-v1")
        newer = dataset("stop-line-v2", close_offset=100)
        with patch.object(server, "bars", side_effect=[newer, newer, newer]):
            payload = sample_payload(original)
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", payload)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")
            self.assertIn("不要直接刷新或清空草稿", result["error"])

            # A cached version is useful only while the bounded cache retains it.
            server._bars_json_bytes(original)
            server._BARS_JSON_CACHE_LIMIT = 1
            server._bars_json_bytes(dataset("other-v1", contract_id="TEST.OTHER"))
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", payload)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")

            server._bars_json_bytes(original)
            server._clear_bars_json_cache()  # Same observable cache state as a server restart.
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", payload)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")
        self.assertEqual(self.store.samples(self.strategy["id"]), [])

    def test_cache_miss_accepts_only_the_still_current_version(self):
        current = dataset("stop-line-v1")
        with patch.object(server, "bars", return_value=current):
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples",
                                          sample_payload(current))
        self.assertEqual(status, 201, result)
        frozen = json.loads((self.root / result["sample"]["snapshot_path"]).read_text(encoding="utf-8"))
        self.assertEqual(frozen["dataset_id"], current["dataset_id"])
        self.assertEqual(frozen["bars"], current["bars"])

    def test_cache_identity_and_payload_contract_period_are_strict(self):
        original = dataset("stop-line-v1")
        server._bars_json_bytes(original)
        with patch.object(server, "bars", return_value=dataset("stop-line-v1", contract_id="TEST.OTHER")):
            forged = sample_payload(original)
            forged["dataset_id"] = "forged-v99"
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", forged)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")
        with patch.object(server, "bars", return_value=original):
            wrong_contract = sample_payload(original)
            wrong_contract["contract_id"] = "TEST.OTHER"
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", wrong_contract)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")
            wrong_period = sample_payload(original)
            wrong_period["timeframe"] = "1d"
            status, result = self.request("POST", f"/api/strategies/{self.strategy['id']}/samples", wrong_period)
            self.assertEqual(status, 409)
            self.assertEqual(result["code"], "dataset_version_unavailable")
        self.assertEqual(self.store.samples(self.strategy["id"]), [])


if __name__ == "__main__":
    unittest.main()
