"""Verification suite for dynamic MA state v4 (Py/JS parity, zero magic numbers, orbit, standalone pairs, D(f,m), HTTP freeze)."""
from __future__ import annotations

import http.client
import json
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
import server
from sandbox_http import sandbox_http_server, temporary_directory
from dynamic_blocks.v3_engine import TRIADS, analyze_timeline_v3
from dynamic_blocks.v4_engine import (
    STANDALONE_PAIRS,
    VERSION,
    analyze_timeline_v4,
)

JS_PATH = RESEARCH_UI_DIR / "static" / "dynamic-matrix.js"


def _load_complete_bars(symbol: str, tf: str, cid: str, limit: int = 3000) -> list[dict]:
    raw = data_adapter.bars(ROOT_DIR, symbol, tf, limit=limit, contract_id=cid, copy_result=False)["bars"]
    return [b for b in raw if b.get("is_complete") is not False]


def _run_node_timeline_v4(bars: list[dict]) -> list[dict]:
    script = (
        f"const D = require({json.dumps(str(JS_PATH))});\n"
        "let raw = '';\n"
        "process.stdin.on('data', d => raw += d);\n"
        "process.stdin.on('end', () => {\n"
        "  const bars = JSON.parse(raw);\n"
        "  const tl = D.analyzeSeriesTimeline(bars, { version: 'v4' });\n"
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


class TestDynamicMatrixV4(unittest.TestCase):
    def test_01_py_js_exact_parity_across_real_contracts(self) -> None:
        self.assertEqual(VERSION, "v4")
        fixtures = [
            ("KQ.i@SHFE.ni", "3m", "tianqin:KQ.i@SHFE.ni", 1200),
            ("KQ.i@GFEX.lc", "60m", "tianqin:KQ.i@GFEX.lc", 3000),
            ("KQ.i@GFEX.lc", "240m", "tianqin:KQ.i@GFEX.lc", 1500),
            ("DCE.p2701", "1d", "tianqin:DCE.p2701", 800),
            ("CZCE.OI701", "s30m", "tianqin:CZCE.OI701", 2000),
            ("CZCE.OI701", "s60m", "tianqin:CZCE.OI701", 1500),
            ("CZCE.OI701", "s120m", "tianqin:CZCE.OI701", 1800),
            ("KQ.i@SHFE.ru", "s60m", "tianqin:KQ.i@SHFE.ru", 1500),
        ]
        for sym, tf, cid, lim in fixtures:
            bars = _load_complete_bars(sym, tf, cid, limit=lim)
            py_rows = analyze_timeline_v4(bars)
            js_rows = _run_node_timeline_v4(bars)
            self.assertEqual(len(py_rows), len(js_rows), f"Length mismatch on {cid} {tf}")
            for p, j in zip(py_rows, js_rows):
                lt = p["last_time"]
                self.assertEqual(p["side_int"], j["side"], f"{cid} {tf} side @ {lt}")
                self.assertEqual(p["stage"], j["stage"], f"{cid} {tf} stage @ {lt}")
                self.assertEqual(p["active_triad"], j["active_triad"], f"{cid} {tf} active_triad @ {lt}")
                self.assertEqual(p["triad"], j["triad"], f"{cid} {tf} triad @ {lt}")
                self.assertEqual(p["has_stage3"], j["hasStage3"], f"{cid} {tf} has_stage3 @ {lt}")
                self.assertEqual(p["cascade_state"], j["cascadeState"], f"{cid} {tf} cascade_state @ {lt}")
                self.assertEqual(p["wave_decay_state"], j["waveDecayState"], f"{cid} {tf} wave_decay @ {lt}")
                self.assertEqual(p["is_standalone_pair"], j["isStandalonePair"], f"{cid} {tf} standalone @ {lt}")
                self.assertEqual(p["is_parallel_orbit"], j["isParallelOrbit"], f"{cid} {tf} parallel_orbit @ {lt}")
                self.assertEqual(p["opposing_macro_ma"], j["opposingMacroMa"], f"{cid} {tf} opposing_macro @ {lt}")
                self.assertEqual(p["highlight_periods"], j["highlightPeriods"], f"{cid} {tf} hl_periods @ {lt}")
                self.assertEqual(p["highlight_triad"], j["highlightTriad"], f"{cid} {tf} hl_triad @ {lt}")

                pw, jw = p["wide_corridor"], j["wideCorridor"]
                self.assertEqual(pw["pair"], jw["pair"], f"{cid} {tf} wide.pair @ {lt}")
                self.assertEqual(pw["expanding"], jw["expanding"], f"{cid} {tf} wide.exp @ {lt}")
                self.assertEqual(pw["is_wide"], jw["isWide"], f"{cid} {tf} wide.is @ {lt}")
                self.assertAlmostEqual(pw["width_atr"], jw["widthAtr"], places=3, msg=f"{cid} {tf} wide.w @ {lt}")

                pp, jp = p["next_bar_projection"], j["proj"]
                if pp:
                    self.assertIsNotNone(jp, f"{cid} {tf} missing JS proj @ {lt}")
                    self.assertAlmostEqual(pp["P_keep_f_strict"], jp["pKeep"], places=3, msg=f"{cid} {tf} pKeep @ {lt}")
                    self.assertAlmostEqual(pp["P_keep_sma_f"], jp["pKeepSma"], places=3, msg=f"{cid} {tf} pKeepSma @ {lt}")
                    self.assertAlmostEqual(pp["P_keep_ema_f"], jp["pKeepEma"], places=3, msg=f"{cid} {tf} pKeepEma @ {lt}")
                    self.assertAlmostEqual(pp["P_above_sma_f"], jp["pAboveSma"], places=3, msg=f"{cid} {tf} pAboveSma @ {lt}")
                    self.assertAlmostEqual(pp["P_expand_fs"], jp["pExpand"], places=3, msg=f"{cid} {tf} pExpand @ {lt}")
                else:
                    self.assertIsNone(jp, f"{cid} {tf} unexpected JS proj @ {lt}")

    def test_02_zero_magic_numbers_gfex_lc_and_oi701_s30m_counter_guard(self) -> None:
        bars_lc = _load_complete_bars("KQ.i@GFEX.lc", "60m", "tianqin:KQ.i@GFEX.lc", limit=3500)
        v3_by_t = {r["last_time"]: r for r in analyze_timeline_v3(bars_lc)}
        v4_by_t = {r["last_time"]: r for r in analyze_timeline_v4(bars_lc)}

        r3_1016 = v3_by_t["2025-10-16 13:00"]
        r4_1016 = v4_by_t["2025-10-16 13:00"]
        self.assertEqual(r3_1016["stage"], "Chop_NoCarrier")
        self.assertEqual(r4_1016["side"], "LONG")
        self.assertEqual(r4_1016["stage"], "Stage1_ImpulseExpand")

        r4_1017 = v4_by_t["2025-10-17 14:00"]
        self.assertEqual(r4_1017["side"], "LONG")
        self.assertEqual(r4_1017["stage"], "Stage4_CruiseOrbit")

        bars_s30 = _load_complete_bars("CZCE.OI701", "s30m", "tianqin:CZCE.OI701", limit=2000)
        v4_s30 = analyze_timeline_v4(bars_s30)
        window = [r for r in v4_s30 if "2026-11-04 10:45" <= str(r["last_time"]) <= "2026-11-04 21:00"]
        self.assertGreaterEqual(len(window), 6)
        for r in window:
            self.assertEqual(r["side"], "SHORT", f"OI701 s30m counter-bounce guard failed at {r['last_time']}")

    def test_03_parallel_orbit_recognition_dce_p2701_s0577(self) -> None:
        bars = _load_complete_bars("DCE.p2701", "1d", "tianqin:DCE.p2701", limit=800)
        by_date = {str(r["last_time"])[:10]: r for r in analyze_timeline_v4(bars)}
        for day in ("2026-11-10", "2026-11-11"):
            r = by_date[day]
            self.assertEqual(r["side"], "SHORT", f"Expected SHORT on {day}")
            self.assertEqual(r["stage"], "Stage4_ParallelOrbit", f"Expected ParallelOrbit on {day}")
            self.assertTrue(r["is_parallel_orbit"])
            self.assertEqual(r["active_triad"], "10-20-35")

    def test_04_standalone_pairs_boundary_and_oi701_s60m_handover(self) -> None:
        self.assertEqual(STANDALONE_PAIRS, ((10, 20), (20, 35)))
        self.assertTrue(all(50 not in t for t in TRIADS))

        bars = _load_complete_bars("CZCE.OI701", "s60m", "tianqin:CZCE.OI701", limit=1500)
        tl = analyze_timeline_v4(bars)
        self.assertTrue(all(50 not in r["triad"] and 50 not in r["highlight_periods"] for r in tl))
        by_t = {r["last_time"]: r for r in tl}

        r_0900 = by_t["2026-11-04 09:00"]
        ts_51020 = next(x for x in r_0900["triad_states"] if x["triad"] == "5-10-20")
        self.assertEqual(ts_51020["stage"], "Stage4_SecondExpDecay")
        self.assertFalse(r_0900["active_triad"] == "5-10-20" and r_0900["has_stage3"])

        for ts in ("2026-11-04 11:15", "2026-11-04 14:15", "2026-11-04 21:00"):
            r = by_t[ts]
            self.assertEqual(r["side"], "SHORT", f"Expected SHORT @ {ts}")
            self.assertTrue(r["is_standalone_pair"], f"Expected standalone pair @ {ts}")
            self.assertEqual(r["active_triad"], "10-20", f"Expected 10-20 @ {ts}")
            self.assertEqual(r["highlight_periods"], [10, 20], f"Must highlight only 10-20 @ {ts}")

    def test_05_wave2_divergence_and_tight_flag_decoupling(self) -> None:
        bars_oi120 = _load_complete_bars("CZCE.OI701", "s120m", "tianqin:CZCE.OI701", limit=1800)
        tl_oi120 = analyze_timeline_v4(bars_oi120)

        w_apr = [r for r in tl_oi120 if "2026-04-14 21:00" <= str(r["last_time"]) <= "2026-04-16 21:00"]
        self.assertGreaterEqual(len(w_apr), 6)
        for r in w_apr:
            self.assertEqual(r["side"], "SHORT", f"35-60-120 must not hijack SHORT @ {r['last_time']}")
            self.assertEqual(r["wave_decay_state"], "WAVE2_DECAY_10_20", f"Expected D(10,20) @ {r['last_time']}")
            self.assertNotEqual(r["cascade_state"], "STATE_A_FAST_SLOW_UP")

        w_flag = [r for r in tl_oi120 if "2026-04-24 09:00" <= str(r["last_time"]) <= "2026-04-28 21:00"]
        self.assertGreaterEqual(len(w_flag), 8)
        for r in w_flag:
            self.assertNotEqual(r["cascade_state"], "STATE_C_CASCADE_DECEL", f"Tight flag false STATE_C @ {r['last_time']}")
            self.assertNotIn(r["wave_decay_state"], ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35"), f"False W2 @ {r['last_time']}")
        by_oi = {r["last_time"]: r for r in tl_oi120}
        r_flag_s3 = by_oi["2026-04-27 11:15"]
        self.assertEqual(r_flag_s3["side"], "LONG")
        self.assertTrue(r_flag_s3["is_standalone_pair"])
        self.assertEqual(r_flag_s3["active_triad"], "20-35")
        self.assertEqual(r_flag_s3["stage"], "Stage3_Buy2_ReCrossResume")

        w_may = [r for r in tl_oi120 if "2026-05-12 09:00" <= str(r["last_time"]) <= "2026-05-14 11:15"]
        self.assertGreaterEqual(len(w_may), 7)
        for r in w_may:
            self.assertEqual(r["wave_decay_state"], "WAVE2_DECAY_20_35", f"Expected D(20,35) @ {r['last_time']}")

        bars_ru = _load_complete_bars("KQ.i@SHFE.ru", "s60m", "tianqin:KQ.i@SHFE.ru", limit=1500)
        tl_ru = analyze_timeline_v4(bars_ru)
        by_ru = {r["last_time"]: r for r in tl_ru}
        r_ru_start = by_ru["2026-11-11 09:00"]
        self.assertEqual(r_ru_start["side"], "LONG")
        self.assertEqual(r_ru_start["active_triad"], "10-20-35")
        self.assertEqual(r_ru_start["stage"], "Stage1_ImpulseExpand")

        w_ru = [r for r in tl_ru if "2026-11-13 14:15" <= str(r["last_time"]) <= "2026-11-16 21:00"]
        self.assertGreaterEqual(len(w_ru), 8)
        for r in w_ru:
            self.assertEqual(r["wave_decay_state"], "WAVE2_DECAY_10_20", f"Expected SHFE.ru D(10,20) @ {r['last_time']}")

    def test_06_real_market_causality_and_mirror_symmetry(self) -> None:
        for sym, tf, cid in (
            ("KQ.i@GFEX.lc", "60m", "tianqin:KQ.i@GFEX.lc"),
            ("CZCE.OI701", "s120m", "tianqin:CZCE.OI701"),
        ):
            bars = _load_complete_bars(sym, tf, cid, limit=1800)[-260:]
            tl_full = analyze_timeline_v4(bars)

            for cut in (80, 150, 220):
                tl_cut = analyze_timeline_v4(bars[: cut + 1])
                for key in ("side_int", "stage", "active_triad", "cascade_state", "wave_decay_state", "is_standalone_pair", "is_parallel_orbit", "highlight_triad"):
                    self.assertEqual(tl_cut[cut][key], tl_full[cut][key], f"{cid} causal leak on {key}@{cut}")

            k_mir = 30000.0
            mir_bars = [
                {
                    **b,
                    "open": k_mir - float(b["open"]),
                    "high": k_mir - float(b["low"]),
                    "low": k_mir - float(b["high"]),
                    "close": k_mir - float(b["close"]),
                }
                for b in bars
            ]
            tl_mir = analyze_timeline_v4(mir_bars)
            for idx in range(40, len(bars)):
                a, m = tl_full[idx], tl_mir[idx]
                self.assertEqual(m["side_int"], -a["side_int"], f"{cid} mirror side @{idx}")
                self.assertEqual(m["stage"], a["stage"], f"{cid} mirror stage @{idx}")
                self.assertEqual(m["active_triad"], a["active_triad"], f"{cid} mirror triad @{idx}")
                self.assertEqual(m["cascade_state"], a["cascade_state"], f"{cid} mirror cascade @{idx}")
                self.assertEqual(m["wave_decay_state"], a["wave_decay_state"], f"{cid} mirror wave_decay @{idx}")
                self.assertEqual(m["is_standalone_pair"], a["is_standalone_pair"], f"{cid} mirror standalone @{idx}")
                self.assertEqual(m["is_parallel_orbit"], a["is_parallel_orbit"], f"{cid} mirror orbit @{idx}")
                self.assertEqual(m["highlight_triad"], a["highlight_triad"], f"{cid} mirror hl @{idx}")

    def test_07_http_frozen_v1_v2_v3_immutable_and_v4_404(self) -> None:
        old_project = server.PROJECT
        with temporary_directory() as tmp:
            state_dir = Path(tmp) / "live_monitor" / "state"
            state_dir.mkdir(parents=True, exist_ok=True)
            frozen_paths = {}
            mtimes = {}
            for ver in ("v1", "v2", "v3"):
                p = state_dir / f"ma_dynamic_state_matrix_{ver}.json"
                p.write_text(json.dumps({"version": ver, "symbols": []}), encoding="utf-8")
                frozen_paths[ver] = p
                mtimes[ver] = p.stat().st_mtime_ns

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

                st_def, b_def = get_json("/api/dynamic-state/matrix")
                self.assertEqual(st_def, 404)
                self.assertEqual(b_def["error"], "version_not_found")
                self.assertEqual(b_def["version"], "v4")

                st_v4, _ = get_json("/api/dynamic-state/matrix?version=v4")
                self.assertEqual(st_v4, 404)

                for ver in ("v1", "v2", "v3"):
                    st_ref, b_ref = get_json(f"/api/dynamic-state/matrix?version={ver}&refresh=1")
                    self.assertEqual(st_ref, 409)
                    self.assertEqual(b_ref["error"], "frozen_version_immutable")
                    self.assertEqual(frozen_paths[ver].stat().st_mtime_ns, mtimes[ver])
                    self.assertEqual(frozen_paths[ver].read_text(encoding="utf-8"), json.dumps({"version": ver, "symbols": []}))
            finally:
                httpd.shutdown()
                thread.join()
                httpd.server_close()
                server.PROJECT = old_project


if __name__ == "__main__":
    unittest.main()
