"""Tests for staging Workbench temporary markup with frozen OHLC bar slices."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib import request as urlrequest

RESEARCH_UI_DIR = Path(__file__).resolve().parents[1]
if str(RESEARCH_UI_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_UI_DIR))

import server as ui_server  # noqa: E402
import triage_pool  # noqa: E402


def _make_bars(count: int, *, start_time: int = 1796000000, step: int = 900, include_ts_ns: bool = True) -> list[dict]:
    rows = []
    for i in range(count):
        t = start_time + i * step
        row = {
            "time": t,
            "source_time": f"2026-12-01T00:00:00+08:00#{i}",
            "open": 500.0 + i * 0.1,
            "high": 501.0 + i * 0.1,
            "low": 499.0 + i * 0.1,
            "close": 500.5 + i * 0.1,
            "volume": 1234.0,
            "open_interest": 56789.0,
            "is_complete": True,
            "gap_before": False,
        }
        if include_ts_ns:
            row["timestamp_ns"] = str((t - 8 * 3600) * 1_000_000_000)
        rows.append(row)
    return rows


class TestStageTemporaryMarkup(unittest.TestCase):
    def test_stage_freezes_pure_ohlc_slice_and_pool_record(self) -> None:
        bars = _make_bars(1200)
        dataset = {
            "dataset_id": "tianqin:KQ.i@INE.sc:15m:abc123",
            "contract_id": "tianqin:KQ.i@INE.sc",
            "time_basis": "Asia/Shanghai",
            "bars": bars,
        }
        t0 = bars[800]["time"]
        t1 = bars[820]["time"]
        payload = {
            "symbol": "KQ.i@INE.sc",
            "contract_id": "tianqin:KQ.i@INE.sc",
            "contract_name": "原油加权指数",
            "timeframe": "15m",
            "family": "good_ma_smooth_arc_benchmark",
            "tags": "圆弧，单线、同构, 圆弧",
            "note": "MA20圆弧形态测试",
            "annotations": [
                {"kind": "ma", "period": 20, "start": {"time": t1, "price": 582.0}, "end": {"time": t0, "price": 580.0}},
                {"kind": "box", "start": {"time": t0, "price": 579.0}, "end": {"time": t1, "price": 583.0}, "note": "主段"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item, created = triage_pool.stage_temporary_markup(root, payload, dataset=dataset)
            self.assertTrue(created)
            self.assertEqual(item["id"], "TRG-0001")
            self.assertEqual(item["family"], "good_ma_smooth_arc_benchmark")
            self.assertEqual(item["tags"], ["圆弧", "单线", "同构"])
            self.assertEqual(item["direction"], "")
            self.assertEqual(item["ma_periods"], [20])
            self.assertEqual(item["bars_file"], "quant_lib/diagnostics/triage_bars/TRG-0001.json")
            # 700 pre + 21 window bars (800..820 inclusive) + 200 post = 921
            self.assertEqual(item["bars_count"], 921)
            self.assertEqual(item["window_start_ts_utc"], t0 - 8 * 3600)
            self.assertEqual(item["window_end_ts_utc"], t1 - 8 * 3600)

            slice_path = root / item["bars_file"]
            self.assertTrue(slice_path.is_file())
            raw = slice_path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest()[:12], item["bars_sha12"])

            doc = json.loads(raw.decode("utf-8"))
            self.assertEqual(doc["schema"], "triage_bars_slice/v1")
            self.assertEqual(doc["window_start_idx"], 700)
            self.assertEqual(doc["window_end_idx"], 720)
            self.assertEqual(doc["slice_pre_bars"], 700)
            self.assertEqual(doc["slice_post_bars"], 200)
            # Reversed MA endpoints are normalized to ascending time
            self.assertEqual(doc["annotations"][0]["start"]["time"], t0)
            self.assertEqual(doc["annotations"][0]["end"]["time"], t1)
            # Pure OHLC: volume and open_interest must be stripped
            sample_bar = doc["bars"][0]
            self.assertNotIn("volume", sample_bar)
            self.assertNotIn("open_interest", sample_bar)
            self.assertEqual(sample_bar["ts_utc"], bars[100]["time"] - 8 * 3600)

            # Re-staging same window updates existing item idempotently
            payload2 = {**payload, "note": "更新备注"}
            item2, created2 = triage_pool.stage_temporary_markup(root, payload2, dataset=dataset)
            self.assertFalse(created2)
            self.assertEqual(item2["id"], "TRG-0001")
            self.assertEqual(item2["note"], "更新备注")
            self.assertEqual(triage_pool.list_pool(root)["total"], 1)

    def test_mt4_unknown_utc_and_short_history(self) -> None:
        bars = _make_bars(50, include_ts_ns=False)
        dataset = {
            "dataset_id": "mt4:OILUSD:15m:xyz",
            "contract_id": "mt4:OILUSD",
            "time_basis": "MT4 server wall time; UTC offset and historical DST unverified",
            "bars": bars,
        }
        payload = {
            "symbol": "OILUSD",
            "timeframe": "15m",
            "annotations": [
                {"kind": "ma", "period": 10, "start": {"time": bars[10]["time"], "price": 501.0}, "end": {"time": bars[20]["time"], "price": 502.0}},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item, created = triage_pool.stage_temporary_markup(root, payload, dataset=dataset)
            self.assertTrue(created)
            self.assertEqual(item["bars_count"], 50)
            self.assertIsNone(item["window_start_ts_utc"])
            self.assertTrue(item["note"].startswith("临时标注：MA10("))

    def test_rejects_empty_or_out_of_range_annotations(self) -> None:
        bars = _make_bars(20)
        dataset = {"time_basis": "Asia/Shanghai", "bars": bars}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                triage_pool.stage_temporary_markup(root, {"symbol": "X", "timeframe": "15m", "annotations": []}, dataset=dataset)
            with self.assertRaises(ValueError):
                triage_pool.stage_temporary_markup(
                    root,
                    {
                        "symbol": "X",
                        "timeframe": "15m",
                        "annotations": [
                            {"kind": "ma", "period": 5, "start": {"time": 100, "price": 1.0}, "end": {"time": 200, "price": 2.0}}
                        ],
                    },
                    dataset=dataset,
                )

    def test_http_post_temporary_markup_endpoint(self) -> None:
        bars = _make_bars(100)
        dataset = {
            "dataset_id": "tianqin:KQ.i@INE.sc:15m:http123",
            "contract_id": "tianqin:KQ.i@INE.sc",
            "time_basis": "Asia/Shanghai",
            "bars": bars,
        }
        payload = {
            "symbol": "KQ.i@INE.sc",
            "contract_id": "tianqin:KQ.i@INE.sc",
            "contract_name": "原油加权指数",
            "timeframe": "15m",
            "family": "unclassified",
            "note": "HTTP端到端回归测试",
            "annotations": [
                {"kind": "ma", "period": 20, "start": {"time": bars[30]["time"], "price": 503.0}, "end": {"time": bars[40]["time"], "price": 504.0}},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), ui_server.Handler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with mock.patch.object(ui_server, "PROJECT", root), mock.patch.object(ui_server, "bars", return_value=dataset):
                    req = urlrequest.Request(
                        f"http://127.0.0.1:{port}/api/triage-pool/temporary-markup",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlrequest.urlopen(req, timeout=5) as resp:
                        self.assertEqual(resp.status, 201)
                        body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(body["created"])
                self.assertEqual(body["item"]["id"], "TRG-0001")
                self.assertEqual(body["item"]["bars_count"], 100)
                self.assertTrue((root / body["item"]["bars_file"]).is_file())
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
