import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import server


class BarsETagHTTPTests(unittest.TestCase):
    def setUp(self):
        self.old_limit = server._BARS_JSON_CACHE_LIMIT
        server._BARS_JSON_CACHE_LIMIT = 128
        server._clear_bars_json_cache()
        self.httpd = sandbox_http_server(server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()
        server._BARS_JSON_CACHE_LIMIT = self.old_limit
        server._clear_bars_json_cache()

    def request(self, etag=None, cid="mt4:TEST"):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        headers = {"If-None-Match": etag} if etag else {}
        conn.request("GET", "/api/bars?contract_id=" + cid + "&timeframe=60m", headers=headers)
        response = conn.getresponse()
        body = response.read()
        result = response.status, dict(response.getheaders()), body
        conn.close()
        return result

    @staticmethod
    def dataset(version, close, contract_id="mt4:TEST"):
        return {"contract_id": contract_id, "timeframe": "60m", "dataset_id": f"{contract_id}:60m:{version}",
                "source": "fixture", "bars": [{"time": 1, "open": close, "high": close,
                "low": close, "close": close}]}

    def test_200_then_304_zero_body_then_new_version_200(self):
        old, new = self.dataset("v1", 10), self.dataset("v2", 11)
        with patch.object(server, "bars", side_effect=[old, old, new]) as bars_call:
            status, headers, body = self.request()
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["dataset_id"], old["dataset_id"])
            self.assertTrue(headers["ETag"].startswith('"'))
            self.assertEqual(int(headers["Content-Length"]), len(body))
            etag = headers["ETag"]

            status, headers, body = self.request(etag)
            self.assertEqual(status, 304)
            self.assertEqual(body, b"")
            self.assertNotIn("Content-Length", headers)
            self.assertEqual(headers["ETag"], etag)

            status, headers, body = self.request(etag)
            self.assertEqual(status, 200)
            self.assertNotEqual(headers["ETag"], etag)
            self.assertEqual(json.loads(body)["dataset_id"], new["dataset_id"])
            self.assertEqual(bars_call.call_count, 3, "every conditional request validates via bars() first")

    def test_cache_eviction_then_304_reinserts_exact_snapshot_for_sample_save(self):
        old = self.dataset("v1", 10)
        other = self.dataset("other", 20, "mt4:OTHER")
        server._BARS_JSON_CACHE_LIMIT = 1
        with patch.object(server, "bars", side_effect=[old, old, other]):
            status, headers, body = self.request()
            self.assertEqual(status, 200)
            frozen_raw = body
            server._bars_json_bytes(other)
            self.assertNotIn((old["contract_id"], old["timeframe"], old["dataset_id"]), server._BARS_JSON_CACHE)

            status, headers, body = self.request(headers["ETag"])
            self.assertEqual(status, 304)
            self.assertEqual(body, b"")
            frozen = server._dataset_for_new_sample({"contract_id": old["contract_id"],
                    "timeframe": old["timeframe"], "dataset_id": old["dataset_id"]})
            self.assertEqual(server._bars_json_bytes(frozen), frozen_raw)

    def test_wind_is_rejected_even_with_a_validator(self):
        wind = self.dataset("v1", 999, "wind:TEST")
        wind["source"] = "Wind"
        with patch.object(server, "bars", return_value=wind):
            status, _headers, body = self.request('"anything"', "wind:TEST")
        self.assertEqual(status, 404)
        self.assertIn("来源已退役", body.decode("utf-8"))
        self.assertEqual(server._BARS_JSON_CACHE, {})

    def test_etag_is_bound_to_the_exact_raw_object_during_same_key_replacement(self):
        first = self.dataset("same", 10)
        second = self.dataset("same", 11)
        raw_first = server._bars_json_bytes(first)
        etag_first = server._bars_json_etag(first, raw_first)
        raw_second = json.dumps(second, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        etag_second = server._bars_json_etag(second, raw_second)
        self.assertNotEqual(etag_first, etag_second)
        self.assertEqual(server._bars_json_etag(first, raw_first), etag_first)


if __name__ == "__main__":
    unittest.main()
