"""Verification suite for dynamic MA state v3 (review checks 1-4)."""
from __future__ import annotations

import http.client
import json
import math
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
RESEARCH_UI_DIR = TESTS_DIR.parent
ROOT_DIR = RESEARCH_UI_DIR.parent
LIVE_MONITOR_DIR = ROOT_DIR / "live_monitor"

for p in (TESTS_DIR, RESEARCH_UI_DIR, LIVE_MONITOR_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
import schema
import server
from sandbox_http import sandbox_http_server, temporary_directory
from dynamic_blocks.indicators import load_completed_bars
from dynamic_blocks.v3_engine import (
    MA_PERIODS,
    analyze_bar_series_v3,
    analyze_timeline_v3,
    compute_atr_v3,
    compute_ema_v3,
    compute_sma_v3,
    route_symbol_strategy_pool_v3,
    _segment_lengths,
)

JS_PATH = RESEARCH_UI_DIR / "static" / "dynamic-matrix.js"


def _run_node_timeline(bars: list[dict]) -> list[dict]:
    script = (
        f"const D = require({json.dumps(str(JS_PATH))});\n"
        "let raw = '';\n"
        "process.stdin.on('data', d => raw += d);\n"
        "process.stdin.on('end', () => {\n"
        "  const bars = JSON.parse(raw);\n"
        "  const tl = D.analyzeSeriesTimeline(bars, { version: 'v3' });\n"
        "  process.stdout.write(JSON.stringify(tl.rows));\n"
        "});\n"
    )
    proc = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(bars),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _run_node_ni56_overlay(bars: list[dict], start_idx: int, end_idx: int, spacing: int) -> dict:
    script = f"""
const D = require({json.dumps(str(JS_PATH))});
let raw = '';
process.stdin.on('data', d => raw += d);
process.stdin.on('end', () => {{
  const bars = JSON.parse(raw);
  const els = {{}};
  for (const id of ['dynamicStateLayer','dynamicStateBanner','dynamicMatrixPanel','showDynamicStateOnChart','modelReviewBanner','workspaceLayout','switchToMatrixBtn']) {{
    els[id] = {{ id, innerHTML: '', hidden: id === 'modelReviewBanner', checked: true, clientWidth: 1100, clientHeight: 460, attrs: {{}}, classList: {{ toggle: () => {{}} }}, setAttribute(k, v) {{ this.attrs[k] = v; }}, addEventListener() {{}} }};
  }}
  global.document = {{ getElementById: id => els[id] || null, querySelectorAll: () => [], readyState: 'complete', addEventListener() {{}} }};
  global.window = global;
  const t2i = new Map(bars.map((b, i) => [b.time, i]));
  global.ResearchUI = {{
    MAS: [],
    mainBars: () => bars,
    currentContractId: () => 'tianqin:KQ.i@SHFE.ni',
    currentTimeframe: () => '3m',
    timeLabel: t => String(t),
    syncMAUnderlay: () => {{}},
    mainChart: () => ({{
      timeScale: () => ({{
        width: () => 1100,
        height: () => 26,
        options: () => ({{ barSpacing: {spacing} }}),
        timeToCoordinate: t => {{
          const i = t2i.get(t);
          return i == null ? null : 40 + (i - {start_idx}) * {spacing};
        }},
      }}),
    }}),
    mainCandle: () => ({{ priceToCoordinate: p => 380 - (p - 120000) * 0.04 }}),
  }};
  D.getState().matrixVersion = 'v3';
  D.onBarsChanged();
  D.onCrosshair(bars[{end_idx}].time);
  const svg = els.dynamicStateLayer.innerHTML;
  const pillTimes = [...svg.matchAll(/data-dyn-pill-time="(\\d+)"/g)].map(m => Number(m[1]));
  const pills = [...svg.matchAll(/data-dyn-pill-time="(\\d+)"[^>]*>.*?<text[^>]*>([^<]+)<\\/text>/g)].map(m => ({{ time: Number(m[1]), text: m[2] }}));
  process.stdout.write(JSON.stringify({{ pillTimes, pills }}));
}});
"""
    proc = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(bars),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout)


class DynamicMatrixV3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ni_bars = load_completed_bars("KQ.i@SHFE.ni", "3m", limit=3000)
        cls.py_ni = analyze_timeline_v3(cls.ni_bars)
        cls.js_ni = _run_node_timeline(cls.ni_bars)

    def test_check1_ni_2221_next_bar_projection_and_close_121000(self) -> None:
        idx_2221 = next(i for i, r in enumerate(self.py_ni) if r["last_time"] == "2026-11-17 22:21")
        row = self.py_ni[idx_2221]
        proj = row["next_bar_projection"]
        self.assertEqual(row["active_triad"], "35-60-120")
        self.assertEqual(proj["P_keep_sma_f"], 120265.0)
        self.assertAlmostEqual(proj["P_above_sma_f"], 120874.2571, places=4)
        self.assertAlmostEqual(proj["P_keep_ema_f"], 121048.4688, places=4)
        self.assertAlmostEqual(proj["P_keep_f_strict"], 121048.4688, places=4)

        # Feed t+1 close = 121000 (between P_above_sma_f and P_keep_ema_f): SMA35 goes UP while EMA35 goes DOWN
        ext_bars = list(self.ni_bars[: idx_2221 + 1]) + [{**self.ni_bars[idx_2221], "time": self.ni_bars[idx_2221]["time"] + 180, "close": 121000.0}]
        closes = [float(b["close"]) for b in ext_bars]
        segs = _segment_lengths(ext_bars)
        sma35 = compute_sma_v3(closes, 35, segs)
        ema35 = compute_ema_v3(closes, 35, segs)
        self.assertGreater(sma35[-1], sma35[-2])
        self.assertLess(ema35[-1], ema35[-2])

        # Boundary tests: EMA(t+1) > EMA(t) iff close_{t+1} > EMA(t)
        p_ema = proj["P_keep_ema_f"]
        for c_test, expect_up in ((p_ema + 1e-2, True), (p_ema - 1e-2, False)):
            ext = list(self.ni_bars[: idx_2221 + 1]) + [{**self.ni_bars[idx_2221], "time": self.ni_bars[idx_2221]["time"] + 180, "close": c_test}]
            c_arr = [float(b["close"]) for b in ext]
            e_arr = compute_ema_v3(c_arr, 35, _segment_lengths(ext))
            self.assertEqual(e_arr[-1] > e_arr[-2], expect_up)

    def test_check1_causal_atr_and_gap_isolation(self) -> None:
        sub = self.ni_bars[:30]
        full_atr = compute_atr_v3(sub, _segment_lengths(sub), 14)
        for k in range(1, 18):
            trunc_atr = compute_atr_v3(sub[:k], _segment_lengths(sub[:k]), 14)
            for j in range(k):
                self.assertAlmostEqual(trunc_atr[j], full_atr[j], places=10)

        gapped = [dict(b) for b in self.ni_bars[:120]]
        gapped[90]["gap_before"] = True
        gapped[90]["open"] = 150000.0
        gapped[90]["high"] = 150010.0
        gapped[90]["low"] = 149990.0
        gapped[90]["close"] = 150000.0
        gap_atr = compute_atr_v3(gapped, _segment_lengths(gapped), 14)
        self.assertAlmostEqual(gap_atr[90], 20.0, places=6)
        tl_gap = analyze_timeline_v3(gapped)
        self.assertEqual(tl_gap[95]["stage"], "INSUFFICIENT")

    def test_check2_python_js_zero_diff_parity_and_ni_56_bars(self) -> None:
        self.assertEqual(len(self.py_ni), len(self.js_ni))
        slice_56 = [
            (i, p, j)
            for i, (p, j) in enumerate(zip(self.py_ni, self.js_ni))
            if "2026-11-17 14:54" <= p["last_time"] <= "2026-11-17 23:39"
        ]
        self.assertEqual(len(slice_56), 56)

        for idx, p, j in slice_56:
            self.assertEqual(p["stage"], j["stage"], f"stage diff at {p['last_time']}")
            self.assertEqual(p["active_triad"], j["active_triad"], f"triad diff at {p['last_time']}")
            self.assertEqual(p["side_int"], j["side"], f"side diff at {p['last_time']}")
            self.assertEqual(p["has_stage3"], j["hasStage3"], f"hasStage3 diff at {p['last_time']}")
            self.assertEqual(p["cascade_state"], j["cascadeState"], f"cascade diff at {p['last_time']}")
            self.assertEqual(p["continuous_active_depth_N_star"], j["nStar"], f"N* diff at {p['last_time']}")
            self.assertEqual(p["max_broken_carrier_depth"], j["maxBrokenCarrierDepth"], f"broken diff at {p['last_time']}")
            self.assertEqual(p["decel_onset_idx"], j["decelOnsetIdx"], f"onset diff at {p['last_time']}")
            self.assertEqual(p["highlight_triad"], j["highlightTriad"], f"highlight_triad diff at {p['last_time']}")
            self.assertEqual(p["overlap_count"], j["overlapCount"], f"overlap_count diff at {p['last_time']}")
            self.assertEqual(p["wide_corridor"]["is_wide"], j["wideCorridor"]["isWide"], f"wide_corridor diff at {p['last_time']}")
            if p["next_bar_projection"] or j["proj"]:
                pp, jp = p["next_bar_projection"], j["proj"]
                self.assertAlmostEqual(pp["P_keep_sma_f"], jp["pKeepSma"], places=4)
                self.assertAlmostEqual(pp["P_keep_ema_f"], jp["pKeepEma"], places=4)
                self.assertAlmostEqual(pp["P_above_sma_f"], jp["pAboveSma"], places=4)
                self.assertAlmostEqual(pp["P_keep_f_strict"], jp["pKeep"], places=4)
                self.assertAlmostEqual(pp["P_accel_f"], jp["pAccel"], places=4)
                self.assertAlmostEqual(pp["P_expand_fm"], jp["pExpandFm"], places=4)
                self.assertAlmostEqual(pp["P_expand_fs"], jp["pExpand"], places=4)
                self.assertAlmostEqual(pp["P_keep_sma_s"], jp["pKeepS"], places=4)

        by_lt = {p["last_time"]: (p, j) for _, p, j in slice_56}
        self.assertEqual(by_lt["2026-11-17 21:39"][0]["stage"], "Stage3_Buy1_CorridorTurn")
        self.assertEqual(by_lt["2026-11-17 22:21"][0]["stage"], "Stage3_Buy2_ReCrossResume")
        self.assertEqual(by_lt["2026-11-17 22:21"][0]["cascade_state"], "STATE_B_SLOW_THEN_FAST")
        self.assertEqual(by_lt["2026-11-17 22:21"][1]["badge"], "🚀S3②+🟠B")
        self.assertEqual(by_lt["2026-11-17 23:21"][0]["cascade_state"], "STATE_B_SLOW_THEN_FAST")
        for hm in ("23:27", "23:30", "23:33", "23:36"):
            self.assertEqual(by_lt[f"2026-11-17 {hm}"][0]["cascade_state"], "STATE_C_CASCADE_DECEL")
        self.assertEqual(by_lt["2026-11-17 23:39"][0]["cascade_state"], "STATE_C_MA10_REVERSED")
        self.assertEqual(by_lt["2026-11-17 23:39"][0]["max_broken_carrier_depth"], 10)

        # Mirror & short-window (<150 bars) Python vs JS parity
        short_mir = [
            {**b, "open": 250000 - b["open"], "high": 250000 - b["low"], "low": 250000 - b["high"], "close": 250000 - b["close"]}
            for b in self.ni_bars[-90:]
        ]
        py_mir = analyze_timeline_v3(short_mir)
        js_mir = _run_node_timeline(short_mir)
        for p, j in zip(py_mir, js_mir):
            self.assertEqual(p["stage"], j["stage"])
            self.assertEqual(p["cascade_state"], j["cascadeState"])
            self.assertEqual(p["continuous_active_depth_N_star"], j["nStar"])
            self.assertEqual(p["max_broken_carrier_depth"], j["maxBrokenCarrierDepth"])

        # Both 21:39 and 22:21 S3 capsules preserved at barSpacing=6 and 10
        start_idx = slice_56[0][0]
        end_idx = slice_56[-1][0]
        t_2139 = int(by_lt["2026-11-17 21:39"][0]["time"])
        t_2221 = int(by_lt["2026-11-17 22:21"][0]["time"])
        for spacing in (6, 10):
            ov = _run_node_ni56_overlay(self.ni_bars, start_idx, end_idx, spacing)
            self.assertIn(t_2139, ov["pillTimes"], f"21:39 S3 pill missing at spacing={spacing}")
            self.assertIn(t_2221, ov["pillTimes"], f"22:21 S3 pill missing at spacing={spacing}")
            p2221 = next(x for x in ov["pills"] if x["time"] == t_2221)
            self.assertEqual(p2221["text"], "🚀S3②+🟠B")

    def test_check2_counterexamples_eliminated(self) -> None:
        im_bars = load_completed_bars("KQ.i@CFFEX.IM", "1d", limit=300)
        im_row = next(r for r in analyze_timeline_v3(im_bars) if r["last_time"].startswith("2026-11-19"))
        self.assertEqual(im_row["cascade_state"], "NEUTRAL")

        p_bars = load_completed_bars("KQ.i@DCE.p", "1d", limit=300)
        p_row = next(r for r in analyze_timeline_v3(p_bars) if r["last_time"].startswith("2026-11-19"))
        self.assertEqual(p_row["cascade_state"], "STATE_A_FAST_SLOW_UP")

    def test_check3_router_lower_tf_only_and_s3b_permission(self) -> None:
        tf_map = {
            "2d": {"status": "OK", "side_int": -1, "side": "SHORT", "stage": "Stage4_CruiseOrbit", "morphology": "Orbit", "active_triad": "10-20-35", "cascade_state": "NEUTRAL", "last_time": "2026-11-19"},
            "1d": {"status": "OK", "side_int": 0, "side": "FLAT", "stage": "Chop_NoCarrier", "morphology": "Chop", "active_triad": "10-20-35", "cascade_state": "NEUTRAL", "last_time": "2026-11-19"},
            "240m": {"status": "OK", "side_int": 1, "side": "LONG", "stage": "Stage3_Buy2_ReCrossResume", "has_stage3": True, "morphology": "Fans+S-Trend合流", "active_triad": "35-60-120", "cascade_state": "STATE_B_SLOW_THEN_FAST", "last_time": "2026-11-19 15:00"},
            "15m": {"status": "OK", "side_int": 1, "side": "LONG", "stage": "Stage3_Buy1_CorridorTurn", "has_stage3": True, "morphology": "S-Corridor", "active_triad": "5-10-20", "cascade_state": "NEUTRAL", "last_time": "2026-08-01 15:00"},
        }
        rt = route_symbol_strategy_pool_v3(tf_map)
        self.assertEqual(rt["macro_anchor_tf"], "240m")
        self.assertTrue(rt["permission"].startswith("STAGE3_WITH_STATE_B_WATCH"))
        self.assertFalse(any("2d[" in s or "1d[" in s for s in rt["aligned_routes"] + rt["counter_warnings"]))
        self.assertIn("15m", rt["stale_tfs"])
        self.assertIsNotNone(rt["as_of"])

    def test_check4_quick_save_payload_schema_validation(self) -> None:
        script = f"""
const D = require({json.dumps(str(JS_PATH))});
const res = D.buildQuickSamplePayload({{
  act: {{
    index: 100,
    time: 1794925260,
    side: 1,
    triad: [35, 60, 120],
    stage: 'Stage3_Buy2_ReCrossResume',
    cascadeState: 'STATE_B_SLOW_THEN_FAST',
    badge: '🚀S3②+🟠B',
    nStar: 3,
    maxBrokenCarrierDepth: 0,
  }},
  contractId: 'tianqin:KQ.i@SHFE.ni',
  timeframe: '3m',
  datasetId: 'tianqin:KQ.i@SHFE.ni:3m:test',
  maConfig: [{{ period: 3, color: '#6D7C95', width: 2 }}, {{ period: 35, color: '#FF5400', width: 2 }}],
  noteRec: {{ tag: 'exhaust', note: '22:21 观察', dirOverride: '' }},
}});
process.stdout.write(JSON.stringify(res.payload));
"""
        proc = subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True)
        payload = json.loads(proc.stdout)
        payload["purpose"] = "entry"
        payload["research_object"] = "ma"
        payload["focus_ma_periods"] = []
        schema.validate_structure(payload)
        self.assertEqual(payload["outcome"], "pending")
        self.assertEqual(payload["schema_version"], 2)

    def test_check4_http_frozen_v1_v2_immutability_and_404(self) -> None:
        old_project = server.PROJECT
        with temporary_directory() as tmp:
            state_dir = Path(tmp) / "live_monitor" / "state"
            state_dir.mkdir(parents=True, exist_ok=True)
            v1_path = state_dir / "ma_dynamic_state_matrix_v1.json"
            v2_path = state_dir / "ma_dynamic_state_matrix_v2.json"
            v1_path.write_text('{"version":"v1","symbols":[]}', encoding="utf-8")
            v2_path.write_text('{"version":"v2","symbols":[]}', encoding="utf-8")
            v1_mtime = v1_path.stat().st_mtime_ns
            v2_mtime = v2_path.stat().st_mtime_ns
            server.PROJECT = Path(tmp)
            httpd = sandbox_http_server(server.Handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                def get_json(path: str):
                    conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                    conn.request("GET", path)
                    resp = conn.getresponse()
                    data = json.loads(resp.read().decode("utf-8"))
                    conn.close()
                    return resp.status, data

                st_v3_missing, b_v3_missing = get_json("/api/dynamic-state/matrix?version=v3")
                self.assertEqual(st_v3_missing, 404)
                self.assertEqual(b_v3_missing["error"], "version_not_found")

                st_bad, _ = get_json("/api/dynamic-state/matrix?version=v99")
                self.assertEqual(st_bad, 400)

                st_v1, b_v1 = get_json("/api/dynamic-state/matrix?version=v1")
                self.assertEqual(st_v1, 200)
                self.assertEqual(b_v1["version"], "v1")

                st_v1_ref, b_v1_ref = get_json("/api/dynamic-state/matrix?version=v1&refresh=1")
                self.assertEqual(st_v1_ref, 409)
                self.assertEqual(b_v1_ref["error"], "frozen_version_immutable")

                st_v2_ref, b_v2_ref = get_json("/api/dynamic-state/matrix?version=v2&refresh=1")
                self.assertEqual(st_v2_ref, 409)
                self.assertEqual(b_v2_ref["error"], "frozen_version_immutable")

                self.assertEqual(v1_path.stat().st_mtime_ns, v1_mtime)
                self.assertEqual(v2_path.stat().st_mtime_ns, v2_mtime)
                self.assertEqual(v1_path.read_text(encoding="utf-8"), '{"version":"v1","symbols":[]}')
                self.assertEqual(v2_path.read_text(encoding="utf-8"), '{"version":"v2","symbols":[]}')
            finally:
                httpd.shutdown()
                thread.join()
                httpd.server_close()
                server.PROJECT = old_project

    def test_czce_oi701_s30m_20261104_ma35_decel_arc_failed_shift(self) -> None:
        raw = data_adapter.bars(
            ROOT_DIR, "CZCE.OI701", "s30m", limit=500, contract_id="tianqin:CZCE.OI701", copy_result=False
        )["bars"]
        bars = [b for b in raw if b.get("is_complete") is not False]
        py_rows = analyze_timeline_v3(bars)
        js_rows = _run_node_timeline(bars)
        self.assertEqual(len(py_rows), len(js_rows))

        for p, j in zip(py_rows, js_rows):
            self.assertEqual(p["stage"], j["stage"], f"OI701 stage diff at {p['last_time']}")
            self.assertEqual(p["active_triad"], j["active_triad"], f"OI701 triad diff at {p['last_time']}")
            self.assertEqual(p["side_int"], j["side"], f"OI701 side diff at {p['last_time']}")
            self.assertEqual(p["cascade_state"], j["cascadeState"], f"OI701 cascade diff at {p['last_time']}")
            self.assertEqual(p["decel_onset_idx"], j["decelOnsetIdx"], f"OI701 onset diff at {p['last_time']}")

        win_1045_2100 = [
            (p, j) for p, j in zip(py_rows, js_rows)
            if "2026-11-04 10:45" <= p["last_time"] <= "2026-11-04 21:00"
        ]
        self.assertGreaterEqual(len(win_1045_2100), 6)
        for p, j in win_1045_2100:
            self.assertEqual(p["side_int"], -1, f"counter-trend flip at {p['last_time']}")
            self.assertNotEqual(p["cascade_state"], "STATE_ARC_BUILD", f"false ARC_BUILD at {p['last_time']}")

        p_2100, j_2100 = win_1045_2100[-1]
        self.assertEqual(p_2100["last_time"], "2026-11-04 21:00")
        self.assertEqual(p_2100["side_int"], -1)
        self.assertEqual(p_2100["cascade_state"], "STATE_ARC_FAILED_SHIFT")
        self.assertEqual(p_2100["active_triad"], "20-35-60")
        self.assertEqual(j_2100["badge"], "⚠️35缓·转35-60")
        self.assertEqual(j_2100["active_triad"], "20-35-60")

        by_lt = {p["last_time"]: (p, j) for p, j in zip(py_rows, js_rows)}
        for hm in ("09:30", "10:00"):
            p_res, _ = by_lt[f"2026-11-05 {hm}"]
            self.assertEqual(p_res["side_int"], -1)
            self.assertEqual(p_res["active_triad"], "20-35-60")
            self.assertEqual(p_res["stage"], "Stage3_Buy2_ReCrossResume")

    def test_gfex_lc_240m_20251016_s1_and_20251022_s3(self) -> None:
        raw = data_adapter.bars(
            ROOT_DIR, "KQ.i@GFEX.lc", "240m", limit=5000, contract_id="tianqin:KQ.i@GFEX.lc", copy_result=False
        )["bars"]
        bars = [b for b in raw if b.get("is_complete") is not False]
        py_rows = analyze_timeline_v3(bars)
        js_rows = _run_node_timeline(bars)
        self.assertEqual(len(py_rows), len(js_rows))

        for p, j in zip(py_rows, js_rows):
            self.assertEqual(p["stage"], j["stage"], f"lc 240m stage diff at {p['last_time']}")
            self.assertEqual(p["active_triad"], j["active_triad"], f"lc 240m triad diff at {p['last_time']}")
            self.assertEqual(p["side_int"], j["side"], f"lc 240m side diff at {p['last_time']}")
            self.assertEqual(p["cascade_state"], j["cascadeState"], f"lc 240m cascade diff at {p['last_time']}")
            self.assertEqual(p["decel_onset_idx"], j["decelOnsetIdx"], f"lc 240m onset diff at {p['last_time']}")

        s1_win = [
            (p, j) for p, j in zip(py_rows, js_rows)
            if "2025-10-16 08:00" <= p["last_time"] <= "2025-10-21 08:00"
        ]
        self.assertEqual(len(s1_win), 7)
        for p, j in s1_win:
            self.assertEqual(p["side_int"], 1, f"expected LONG at {p['last_time']}")
            self.assertEqual(p["stage"], "Stage1_ImpulseExpand", f"expected Stage1 at {p['last_time']}")

        by_lt = {p["last_time"]: (p, j) for p, j in zip(py_rows, js_rows)}
        p_1021_08, j_1021_08 = by_lt["2025-10-21 08:00"]
        self.assertEqual(p_1021_08["cascade_state"], "NEUTRAL")
        self.assertEqual(j_1021_08["kind"], "STAGE1")

        p_1021_12, j_1021_12 = by_lt["2025-10-21 12:00"]
        self.assertEqual(p_1021_12["stage"], "Stage2_CorridorPullback")
        self.assertEqual(p_1021_12["cascade_state"], "NEUTRAL")
        self.assertEqual(j_1021_12["kind"], "STAGE2")

        p_1022_12, j_1022_12 = by_lt["2025-10-22 12:00"]
        self.assertEqual(p_1022_12["stage"], "Stage3_Buy2_ReCrossResume")
        self.assertTrue(p_1022_12["has_stage3"])
        self.assertEqual(p_1022_12["active_triad"], "5-10-20")
        self.assertEqual(j_1022_12["badge"], "🚀S3②")

    def test_s0606_sn_s120m_and_sa_1d_multi_triad_overlap_and_wide_corridor(self) -> None:
        # 1) STR-V2-0012/S-0606: tianqin:KQ.i@SHFE.sn s120m (2026-11-16 ~ 2026-11-18)
        sn_raw = data_adapter.bars(
            ROOT_DIR, "KQ.i@SHFE.sn", "s120m", limit=1500, contract_id="tianqin:KQ.i@SHFE.sn", copy_result=False
        )["bars"]
        sn_bars = [b for b in sn_raw if b.get("is_complete") is not False]
        py_sn = analyze_timeline_v3(sn_bars)
        js_sn = _run_node_timeline(sn_bars)
        self.assertEqual(len(py_sn), len(js_sn))
        for p, j in zip(py_sn, js_sn):
            self.assertEqual(p["stage"], j["stage"], f"sn s120m stage diff at {p['last_time']}")
            self.assertEqual(p["active_triad"], j["active_triad"], f"sn s120m triad diff at {p['last_time']}")
            self.assertEqual(p["side_int"], j["side"], f"sn s120m side diff at {p['last_time']}")
            self.assertEqual(p["cascade_state"], j["cascadeState"], f"sn s120m cascade diff at {p['last_time']}")
            self.assertEqual(p["highlight_triad"], j["highlightTriad"], f"sn s120m highlight_triad diff at {p['last_time']}")
            self.assertEqual(p["overlap_count"], j["overlapCount"], f"sn s120m overlap_count diff at {p['last_time']}")
            self.assertEqual(p["wide_corridor"]["is_wide"], j["wideCorridor"]["isWide"], f"sn s120m wide diff at {p['last_time']}")

        sn_by_lt = {p["last_time"]: (p, j) for p, j in zip(py_sn, js_sn)}
        p_sn_pb, _ = sn_by_lt["2026-11-17 11:15"]
        t5_pb = next(st for st in p_sn_pb["triad_states"] if st["triad"] == "5-10-20")
        self.assertEqual(t5_pb["side"], -1)
        self.assertEqual(t5_pb["stage"], "Stage2_CorridorPullback")

        for lt in ("2026-11-17 21:00", "2026-11-18 09:00"):
            p_sn, j_sn = sn_by_lt[lt]
            self.assertEqual(p_sn["side_int"], -1, f"sn {lt} side")
            self.assertEqual(p_sn["stage"], "Stage3_Buy2_ReCrossResume", f"sn {lt} stage")
            self.assertTrue(p_sn["has_stage3"])
            self.assertIn("35-60-120", p_sn["overlap_triads"])
            self.assertEqual(p_sn["highlight_triad"], "5-10-20-35-60-120")
            self.assertEqual(p_sn["highlight_periods"], [5, 10, 20, 35, 60, 120])
            self.assertGreaterEqual(p_sn["overlap_count"], 3)
            self.assertTrue(p_sn["wide_corridor"]["is_wide"])
            self.assertEqual(j_sn["highlightTriad"], "5-10-20-35-60-120")

        # 2) Pure Soda SA 1d: tianqin:KQ.i@CZCE.SA 1d (2026-09-18 ~ 2026-10-15)
        sa_raw = data_adapter.bars(
            ROOT_DIR, "KQ.i@CZCE.SA", "1d", limit=1500, contract_id="tianqin:KQ.i@CZCE.SA", copy_result=False
        )["bars"]
        sa_bars = [b for b in sa_raw if b.get("is_complete") is not False]
        py_sa = analyze_timeline_v3(sa_bars)
        js_sa = _run_node_timeline(sa_bars)
        self.assertEqual(len(py_sa), len(js_sa))
        for p, j in zip(py_sa, js_sa):
            self.assertEqual(p["stage"], j["stage"], f"SA 1d stage diff at {p['last_time']}")
            self.assertEqual(p["active_triad"], j["active_triad"], f"SA 1d triad diff at {p['last_time']}")
            self.assertEqual(p["side_int"], j["side"], f"SA 1d side diff at {p['last_time']}")
            self.assertEqual(p["cascade_state"], j["cascadeState"], f"SA 1d cascade diff at {p['last_time']}")
            self.assertEqual(p["highlight_triad"], j["highlightTriad"], f"SA 1d highlight_triad diff at {p['last_time']}")
            self.assertEqual(p["overlap_count"], j["overlapCount"], f"SA 1d overlap_count diff at {p['last_time']}")
            self.assertEqual(p["wide_corridor"]["is_wide"], j["wideCorridor"]["isWide"], f"SA 1d wide diff at {p['last_time']}")

        sa_wide_win = [
            p for p in py_sa
            if "2026-09-24" <= p["last_time"][:10] <= "2026-10-13"
        ]
        self.assertEqual(len(sa_wide_win), 8)
        for p in sa_wide_win:
            self.assertEqual(p["wide_corridor"]["pair"], "10-20", f"SA {p['last_time']} wide pair")
            self.assertTrue(p["wide_corridor"]["is_wide"], f"SA {p['last_time']} not wide")
            self.assertGreaterEqual(p["wide_corridor"]["width_atr"], 0.70, f"SA {p['last_time']} width_atr")

        sa_by_lt = {p["last_time"][:10]: (p, j) for p, j in zip(py_sa, js_sa)}
        for d_str in ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"):
            p_sa, j_sa = sa_by_lt[d_str]
            self.assertIn(p_sa["stage"], ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"), f"SA {d_str} stage")
            self.assertIn("5-10-20", p_sa["overlap_triads"])
            self.assertIn("35-60-120", p_sa["overlap_triads"])
            self.assertEqual(p_sa["highlight_triad"], "5-10-20-35-60-120")
            self.assertEqual(j_sa["highlightTriad"], "5-10-20-35-60-120")


if __name__ == "__main__":
    unittest.main()
