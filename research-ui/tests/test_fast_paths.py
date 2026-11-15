"""Speed-ups of 2026-11-15 must not change any answer:
- /api/strategies sample counts and /api/saved-annotations come from a per-file meta cache (same result, a changed
  file is re-read);
- the model-review card list and the paper ledger answer 304 with no body when the client already has them."""
import http.client
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1]))
import server  # noqa: E402


class FakeStore:
    """Just enough of Store for the projection / count helpers."""
    def __init__(self, root):
        self.root = Path(root)
        self.index = self.root / "strategies.json"
        self.index.write_text("{}", encoding="utf-8")
        self.items = {"S1": {"id": "S1", "sample_ids": []}, "S2": {"id": "S2", "sample_ids": []}}
        for sid in self.items:
            (self.root / sid).mkdir()

    def list(self):
        return [{"id": sid, "name": sid, "purpose": "entry", "research_object": "ma", "focus_ma_periods": [5]} for sid in self.items]

    def _item(self, sid):
        return self.items[sid]

    def _machine_dir(self, item, kind):
        return self.root / item["id"]

    def samples(self, sid, include_deleted=False):
        out = []
        for n in self.items[sid]["sample_ids"]:
            p = self.root / sid / (n + ".json")
            if p.exists():
                x = json.loads(p.read_text(encoding="utf-8"))
                if include_deleted or not x.get("deleted"):
                    out.append(x)
        return out

    def put(self, sid, sample_id, **fields):
        if sample_id not in self.items[sid]["sample_ids"]:
            self.items[sid]["sample_ids"].append(sample_id)
        path = self.root / sid / (sample_id + ".json")
        path.write_text(json.dumps({"id": sample_id, "ma_segments": [{"id": "m", "period": 10, "start_time": 1, "end_time": 2}], **fields}), encoding="utf-8")
        st = path.stat()   # make sure a rewrite within the same clock tick still changes the token
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))


class MetaCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = temporary_directory()
        self.store = FakeStore(self.tmp.name)
        server._SAMPLE_META.clear()
        server._PROJECTION_CACHE.clear()
        s = self.store
        s.put("S1", "S-0001", contract_id="tq:A", timeframe="5m")
        s.put("S1", "S-0002", contract_id="tq:A", timeframe="1h")       # alias of 60m
        s.put("S1", "S-0003", contract_id="tq:B", timeframe="5m")
        s.put("S2", "S-0004", contract_id="tq:A", timeframe="5m", deleted=True)
        s.put("S2", "S-0005", contract_id="tq:A", timeframe="5m")
        s.items["S2"]["sample_ids"].append("S-0099")                    # listed but the file is missing

    def tearDown(self):
        self.tmp.cleanup()

    def projection(self, cid, tf):
        return server._saved_annotation_projection_uncached(self.store, cid, tf)

    def test_counts_match_store_samples(self):
        for _ in range(2):   # cold, then from the cache
            for sid in self.store.items:
                self.assertEqual(server._sample_count(self.store, sid), len(self.store.samples(sid)))
        self.store.put("S1", "S-0001", contract_id="tq:A", timeframe="5m", deleted=True)
        self.assertEqual(server._sample_count(self.store, "S1"), 2, "a changed file is re-read")

    def test_projection_same_with_warm_cache_and_follows_edits(self):
        cold = self.projection("tq:A", "5m")
        self.assertEqual(sorted(r["sample_id"] for r in cold["samples"]), ["S-0001", "S-0005"])
        self.assertEqual([e["sample_id"] for e in cold["errors"]], ["S-0099"])
        server._sample_count(self.store, "S1")  # fills the cache for every file
        warm = self.projection("tq:A", "5m")
        self.assertEqual(warm, cold)
        self.assertEqual([r["sample_id"] for r in self.projection("tq:A", "60m")["samples"]], ["S-0002"])
        # A sample moved to another contract disappears; one moved in appears.
        self.store.put("S1", "S-0001", contract_id="tq:B", timeframe="5m")
        self.store.put("S1", "S-0003", contract_id="tq:A", timeframe="5m")
        self.assertEqual(sorted(r["sample_id"] for r in self.projection("tq:A", "5m")["samples"]), ["S-0003", "S-0005"])
        # Un-deleting is noticed too.
        self.store.put("S2", "S-0004", contract_id="tq:A", timeframe="5m", deleted=False)
        self.assertIn("S-0004", [r["sample_id"] for r in self.projection("tq:A", "5m")["samples"]])

    def test_strategy_sample_list_cached_until_a_file_changes(self):
        server._STRATEGY_SAMPLES_JSON.clear()
        expect = lambda: [server._sample_api_view(x) for x in self.store.samples("S1")]
        self.assertEqual(json.loads(server.strategy_samples_json(self.store, "S1")), expect())
        with patch.object(server.json, "dumps", wraps=json.dumps) as dumps:
            again = server.strategy_samples_json(self.store, "S1")
        self.assertEqual(dumps.call_count, 0, "unchanged files: cached bytes")
        self.assertEqual(json.loads(again), expect())
        self.store.put("S1", "S-0002", contract_id="tq:A", timeframe="5m", note="edited")
        self.assertEqual(json.loads(server.strategy_samples_json(self.store, "S1")), expect())
        self.assertIn("edited", [x.get("note") for x in json.loads(server.strategy_samples_json(self.store, "S1"))])

    def test_strategy_route_same_json_and_304(self):
        server._STRATEGY_SAMPLES_JSON.clear()
        httpd = sandbox_http_server(server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True); thread.start()
        try:
            with patch.object(server.Handler, "store", self.store):
                def get(etag=None):
                    conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                    conn.request("GET", "/api/strategies/S1", headers={"If-None-Match": etag} if etag else {})
                    r = conn.getresponse(); out = r.status, dict(r.getheaders()), r.read(); conn.close(); return out
                status, headers, body = get()
                self.assertEqual(status, 200)
                d = json.loads(body)
                self.assertEqual(d["strategy"]["id"], "S1")
                self.assertEqual(d["samples"], [server._sample_api_view(x) for x in self.store.samples("S1")])
                self.assertIs(d["folder_delete_supported"], True)
                self.assertEqual(get(headers["ETag"])[0], 304)
                self.store.put("S1", "S-0003", contract_id="tq:B", timeframe="5m", note="x")
                self.assertEqual(get(headers["ETag"])[0], 200, "a saved sample changes the tag")
        finally:
            httpd.shutdown(); thread.join(); httpd.server_close()

    def test_skipping_parses_only_matching_files(self):
        server._sample_count(self.store, "S1"); server._sample_count(self.store, "S2")
        real = json.loads
        parsed = []
        def spy(text, *a, **k):
            value = real(text, *a, **k)
            if isinstance(value, dict) and "id" in value: parsed.append(value["id"])
            return value
        with patch.object(server.json, "loads", side_effect=spy):
            self.projection("tq:B", "5m")
        self.assertEqual(parsed, ["S-0003"])


class ETagTests(unittest.TestCase):
    def setUp(self):
        server._ETAG_CACHE.clear()
        self.httpd = sandbox_http_server(server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()

    def get(self, path, etag=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        conn.request("GET", path, headers={"If-None-Match": etag} if etag else {})
        r = conn.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        conn.close()
        return out

    def test_ledger_304_then_200_when_content_changes(self):
        docs = [{"rows": [1]}, {"rows": [1]}, {"rows": [1, 2]}]
        server._LEDGER_CACHE.clear()
        tokens = iter(range(100))   # every request sees "files changed", so get_ledger runs each time
        with patch.object(server.live_monitor_bridge, "get_ledger", side_effect=docs), \
             patch.object(server, "_ledger_tokens", lambda: next(tokens)):
            status, headers, body = self.get("/api/live-monitor/ledger")
            self.assertEqual((status, json.loads(body)), (200, {"rows": [1]}))
            etag = headers["ETag"]
            status, headers, body = self.get("/api/live-monitor/ledger", etag)
            self.assertEqual((status, body), (304, b""), "same content (even a new object) -> 304")
            status, headers, body = self.get("/api/live-monitor/ledger", etag)
            self.assertEqual((status, json.loads(body)), (200, {"rows": [1, 2]}))
            self.assertNotEqual(headers["ETag"], etag)

    def test_ledger_reused_until_its_files_change(self):
        server._LEDGER_CACHE.clear()
        token = [1]
        with patch.object(server.live_monitor_bridge, "get_ledger", side_effect=[{"rows": [1]}, {"rows": [2]}]) as led, \
             patch.object(server, "_ledger_tokens", lambda: token[0]):
            self.assertEqual(json.loads(self.get("/api/live-monitor/ledger")[2]), {"rows": [1]})
            self.assertEqual(json.loads(self.get("/api/live-monitor/ledger")[2]), {"rows": [1]})
            token[0] = 2
            self.assertEqual(json.loads(self.get("/api/live-monitor/ledger")[2]), {"rows": [2]})
        self.assertEqual(led.call_count, 2)
        server._LEDGER_CACHE.clear()

    def test_cards_list_serialised_once_per_cached_object(self):
        cards = {"cards": [{"id": "c1"}]}
        class FakeReview:
            def list_cards(self): return cards
        with patch.object(server.Handler, "model_review", lambda self: FakeReview()), \
             patch.object(server.json, "dumps", wraps=json.dumps) as dumps:
            s1, h1, b1 = self.get("/api/model-review/cards")
            s2, h2, b2 = self.get("/api/model-review/cards")
            s3, h3, b3 = self.get("/api/model-review/cards", h1["ETag"])
        self.assertEqual((s1, s2, s3), (200, 200, 304))
        self.assertEqual(b1, b2)
        self.assertEqual(json.loads(b1), cards)
        self.assertEqual(dumps.call_count, 1)


if __name__ == "__main__":
    unittest.main()
