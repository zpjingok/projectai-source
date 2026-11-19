"""Verification suite for /api/dynamic-state/pools and research-ui/dynamic_pools.py."""
from __future__ import annotations

import csv
import http.client
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
RESEARCH_UI_DIR = TESTS_DIR.parent
ROOT_DIR = RESEARCH_UI_DIR.parent

for p in (TESTS_DIR, RESEARCH_UI_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
import dynamic_pools
import server
from sandbox_http import sandbox_http_server, temporary_directory


def _row(
    *,
    idx: int = 40,
    time_val: int = 1795000000,
    side_int: int = 1,
    stage: str = "Stage1_ImpulseExpand",
    has_stage3: bool = False,
    stage3_stage: str | None = None,
    cascade_state: str = "NEUTRAL",
    wave_decay_state: str = "NONE",
    is_standalone_pair: bool = False,
    is_parallel_orbit: bool = False,
    overlap_count: int = 1,
    active_triad: str = "10-20-35",
    highlight_triad: str = "10-20-35",
    opposing_macro_ma: int | None = None,
    wide_corridor: dict | None = None,
    close: float = 5000.0,
) -> dict:
    return {
        "version": "v4",
        "index": idx,
        "time": time_val,
        "last_time": "2026-11-19 10:00",
        "close": close,
        "atr": 25.0,
        "side": "LONG" if side_int > 0 else ("SHORT" if side_int < 0 else "FLAT"),
        "side_int": side_int,
        "active_triad": active_triad,
        "triad": [int(x) for x in active_triad.split("-")],
        "stage": stage,
        "has_stage3": has_stage3,
        "stage3_triad": active_triad if has_stage3 else None,
        "stage3_stage": stage3_stage,
        "stage3_triads": [active_triad] if has_stage3 else [],
        "cascade_state": cascade_state,
        "wave_decay_state": wave_decay_state,
        "is_standalone_pair": is_standalone_pair,
        "is_parallel_orbit": is_parallel_orbit,
        "opposing_macro_ma": opposing_macro_ma,
        "overlap_count": overlap_count,
        "highlight_triad": highlight_triad,
        "wide_corridor": wide_corridor or {
            "pair": "NONE",
            "width_atr": 0.0,
            "d_gap_atr": 0.0,
            "expanding": False,
            "is_wide": False,
        },
    }


def _bar(t: int, close: float = 5000.0, gap: bool = False) -> dict:
    return {
        "time": t,
        "open": close - 1.0,
        "high": close + 2.0,
        "low": close - 2.0,
        "close": close,
        "is_complete": True,
        "gap_before": gap,
    }


class TestDynamicPools(unittest.TestCase):
    def setUp(self) -> None:
        dynamic_pools.clear_caches()
        data_adapter.clear_caches()

    def tearDown(self) -> None:
        dynamic_pools.clear_caches()
        data_adapter.clear_caches()

    def test_01_pool_routing_and_dedup_rules(self) -> None:
        # 1. Strong dedup: opp_resonance_boost suppresses opp_s3_s1_impulse and opp_parallel_orbit
        r_boost_s3 = _row(has_stage3=True, stage="Stage3_Buy1_CorridorTurn", overlap_count=2, highlight_triad="5-10-20-35-60")
        r_boost_s1 = _row(stage="Stage1_ImpulseExpand", overlap_count=3, highlight_triad="5-10-20-35-60")
        r_boost_orb = _row(stage="Stage4_ParallelOrbit", is_parallel_orbit=True, overlap_count=2)
        self.assertEqual(dynamic_pools.assigned_opp_pool(r_boost_s3), "opp_resonance_boost")
        self.assertEqual(dynamic_pools.assigned_opp_pool(r_boost_s1), "opp_resonance_boost")
        self.assertEqual(dynamic_pools.assigned_opp_pool(r_boost_orb), "opp_resonance_boost")

        # Single-triad goes to lower pools when overlap_count < 2
        self.assertEqual(dynamic_pools.assigned_opp_pool(_row(has_stage3=True, overlap_count=1)), "opp_s3_s1_impulse")
        self.assertEqual(
            dynamic_pools.assigned_opp_pool(_row(stage="Stage4_ParallelOrbit", is_parallel_orbit=True, overlap_count=1)),
            "opp_parallel_orbit",
        )
        self.assertEqual(
            dynamic_pools.assigned_opp_pool(_row(stage="Stage2_CorridorPullback", cascade_state="STATE_ARC_BUILD")),
            "opp_pullback_arc",
        )

        # 2. STATE_C and WAVE2_DECAY block all opportunity pools
        for cas in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED"):
            blocked = _row(has_stage3=True, stage="Stage3_Buy2_ReCrossResume", overlap_count=3, cascade_state=cas)
            self.assertIsNone(dynamic_pools.assigned_opp_pool(blocked))
            self.assertEqual(dynamic_pools.matching_risk_pools(blocked), ["risk_state_c"])

        for wds in ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35"):
            blocked = _row(stage="Stage1_ImpulseExpand", overlap_count=3, wave_decay_state=wds)
            self.assertIsNone(dynamic_pools.assigned_opp_pool(blocked))
            self.assertEqual(dynamic_pools.matching_risk_pools(blocked), ["risk_wave2_decay"])

        # 3. STATE_B + has_stage3 coexists in opp pool & risk_state_b with S3+B badge
        r_s3b = _row(
            has_stage3=True,
            stage="Stage3_Buy2_ReCrossResume",
            stage3_stage="Stage3_Buy2_ReCrossResume",
            cascade_state="STATE_B_SLOW_THEN_FAST",
            overlap_count=1,
        )
        self.assertEqual(dynamic_pools.assigned_opp_pool(r_s3b), "opp_s3_s1_impulse")
        self.assertEqual(dynamic_pools.matching_risk_pools(r_s3b), ["risk_state_b"])
        b_risk = dynamic_pools.build_badge_meta("risk_state_b", "risk", r_s3b)
        self.assertIn("🚀S3②+🟠B", b_risk["badge_text"])
        self.assertEqual(b_risk["badge_style"], dynamic_pools.S3B_STYLE)

        # 4. Standalone pair goes only to opp_standalone_pair with '双线 10-20'
        r_stand = _row(
            is_standalone_pair=True,
            active_triad="10-20",
            highlight_triad="10-20",
            overlap_count=3,
            stage="Stage1_ImpulseExpand",
            opposing_macro_ma=120,
            wide_corridor={"pair": "10-20", "width_atr": 0.92, "d_gap_atr": 0.05, "expanding": True, "is_wide": True},
        )
        self.assertEqual(dynamic_pools.assigned_opp_pool(r_stand), "opp_standalone_pair")
        ma_stand = dynamic_pools.build_ma_group_info(r_stand)
        self.assertEqual(ma_stand["ma_group_label"], "双线 10-20")
        self.assertEqual(ma_stand["opposing_macro_ma"], 120)
        self.assertIn("宽距 MA10-20 0.92ATR", ma_stand["wide_corridor_hint"])

        # 5. wide_corridor does NOT replace primary highlight_triad on regular triad
        r_wide = _row(
            stage="Stage1_ImpulseExpand",
            overlap_count=3,
            active_triad="5-10-20",
            highlight_triad="5-10-20-35-60",
            wide_corridor={"pair": "10-20", "width_atr": 0.88, "d_gap_atr": 0.04, "expanding": True, "is_wide": True},
        )
        ma_wide = dynamic_pools.build_ma_group_info(r_wide)
        self.assertEqual(ma_wide["ma_group_label"], "5-10-20-35-60")
        self.assertIn("0.88ATR", ma_wide["wide_corridor_hint"])

    def test_02_trace_gap_upgrade_and_as_of_vs_window(self) -> None:
        contract = {"symbol": "KQ.i@DCE.p", "contract_id": "tianqin:KQ.i@DCE.p", "symbol_name": "棕榈油", "source": "tianqin"}
        base_t = 1794700800
        start_ts = base_t + 3600
        end_ts = base_t + 9 * 3600

        # Bar 0 (before start_ts): opp_s3_s1_impulse
        # Bar 1: gap_before=True, opp_s3_s1_impulse -> trace stops at bar 1
        # Bar 2: opp_s3_s1_impulse
        # Bars 3..4: upgraded to opp_resonance_boost -> trace for resonance starts at bar 3
        # Bar 5: Chop (ended)
        # Bars 6..7: new opp_s3_s1_impulse still active at end
        bars = [
            _bar(base_t + 0 * 3600, gap=False),
            _bar(base_t + 1 * 3600, gap=True),
            _bar(base_t + 2 * 3600, gap=False),
            _bar(base_t + 3 * 3600, gap=False),
            _bar(base_t + 4 * 3600, gap=False),
            _bar(base_t + 5 * 3600, gap=False),
            _bar(base_t + 6 * 3600, gap=False),
            _bar(base_t + 7 * 3600, gap=False),
        ]
        tl = [
            _row(idx=0, time_val=bars[0]["time"], stage="Stage1_ImpulseExpand", overlap_count=1),
            _row(idx=1, time_val=bars[1]["time"], stage="Stage1_ImpulseExpand", overlap_count=1),
            _row(idx=2, time_val=bars[2]["time"], stage="Stage1_ImpulseExpand", overlap_count=1),
            _row(idx=3, time_val=bars[3]["time"], stage="Stage1_ImpulseExpand", overlap_count=2, highlight_triad="5-10-20-35-60"),
            _row(idx=4, time_val=bars[4]["time"], stage="Stage1_ImpulseExpand", overlap_count=2, highlight_triad="5-10-20-35-60"),
            _row(idx=5, time_val=bars[5]["time"], side_int=0, stage="Chop_NoCarrier", overlap_count=0),
            _row(idx=6, time_val=bars[6]["time"], stage="Stage1_ImpulseExpand", overlap_count=1),
            _row(idx=7, time_val=bars[7]["time"], stage="Stage1_ImpulseExpand", overlap_count=1),
        ]

        # Direct backward trace checks:
        e_idx2, dur2 = dynamic_pools.trace_pool_run_backward(bars, tl, 2, "opp_s3_s1_impulse", "opportunity")
        self.assertEqual((e_idx2, dur2), (1, 2))  # stopped by gap_before at idx=1
        e_idx4, dur4 = dynamic_pools.trace_pool_run_backward(bars, tl, 4, "opp_resonance_boost", "opportunity")
        self.assertEqual((e_idx4, dur4), (3, 2))  # upgrade at idx=3 resets entry_idx

        as_of_items = dynamic_pools.extract_series_pool_items(
            contract=contract, timeframe="60m", work_bars=bars, timeline=tl,
            start_ts=start_ts, end_ts=end_ts, win_start_local=1, has_bars_in_window=True,
            mode="as_of", entered_only=True,
        )
        self.assertEqual(len(as_of_items), 1)
        self.assertEqual(as_of_items[0]["pool_id"], "opp_s3_s1_impulse")
        self.assertEqual(as_of_items[0]["entry_time"], bars[6]["time"])
        self.assertEqual(as_of_items[0]["last_time"], bars[7]["time"])
        self.assertGreaterEqual(as_of_items[0]["last_time"], as_of_items[0]["entry_time"])
        self.assertEqual(as_of_items[0]["duration_bars"], 2)
        self.assertTrue(as_of_items[0]["is_active"])
        self.assertIsNone(as_of_items[0]["exit_time"])

        win_items = dynamic_pools.extract_series_pool_items(
            contract=contract, timeframe="60m", work_bars=bars, timeline=tl,
            start_ts=start_ts, end_ts=end_ts, win_start_local=1, has_bars_in_window=True,
            mode="window", entered_only=True,
        )
        by_pool_entry = [(x["pool_id"], x["entry_time"], x["duration_bars"], x["is_active"], x["exit_time"]) for x in win_items]
        self.assertEqual(
            by_pool_entry,
            [
                ("opp_resonance_boost", bars[3]["time"], 2, False, bars[4]["time"]),
                ("opp_s3_s1_impulse", bars[1]["time"], 2, False, bars[2]["time"]),
                ("opp_s3_s1_impulse", bars[6]["time"], 2, True, None),
            ],
        )

        # Verify entered_only=False vs True in as_of when run started before start_ts
        pre_bars = [_bar(base_t + i * 3600) for i in range(4)]
        pre_tl = [_row(idx=i, time_val=pre_bars[i]["time"], stage="Stage1_ImpulseExpand", overlap_count=1) for i in range(4)]
        items_entered_only = dynamic_pools.extract_series_pool_items(
            contract=contract, timeframe="60m", work_bars=pre_bars, timeline=pre_tl,
            start_ts=pre_bars[2]["time"], end_ts=pre_bars[3]["time"], win_start_local=2, has_bars_in_window=True,
            mode="as_of", entered_only=True,
        )
        items_all_active = dynamic_pools.extract_series_pool_items(
            contract=contract, timeframe="60m", work_bars=pre_bars, timeline=pre_tl,
            start_ts=pre_bars[2]["time"], end_ts=pre_bars[3]["time"], win_start_local=2, has_bars_in_window=True,
            mode="as_of", entered_only=False,
        )
        self.assertEqual(items_entered_only, [])
        self.assertEqual(len(items_all_active), 1)
        self.assertEqual(items_all_active[0]["entry_time"], pre_bars[0]["time"])
        self.assertEqual(items_all_active[0]["duration_bars"], 4)

    def test_03_real_cross_month_5m_and_mt4_boundaries(self) -> None:
        raw = data_adapter.bars(ROOT_DIR, "KQ.i@DCE.p", "5m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        cleaned = dynamic_pools.clean_completed_bars(raw)
        s_ts, e_ts = dynamic_pools.date_str_to_ts_bounds("2026-10-12", "2026-10-18")
        sliced = dynamic_pools.slice_bars_for_window(cleaned, s_ts, e_ts, warmup_bars=dynamic_pools.WARMUP_BARS)
        # Confirm target historical week is more than 1000 bars back from head of dataset
        trailing_count = sum(1 for b in cleaned if b["time"] > e_ts)
        self.assertGreater(trailing_count, 1000)
        self.assertTrue(sliced["has_bars_in_window"])
        self.assertGreater(len(sliced["work_bars"]), dynamic_pools.WARMUP_BARS)

        res_5m = dynamic_pools.query_pools(
            ROOT_DIR,
            start_date="2026-10-12",
            end_date="2026-10-18",
            mode="window",
            symbols=["tianqin:KQ.i@DCE.p"],
            timeframes=["5m"],
            parallel=False,
        )
        self.assertEqual(res_5m["summary"]["scanned_series"], 1)
        self.assertEqual(res_5m["summary"]["skipped_count"], 0)
        self.assertGreater(res_5m["summary"]["total_items"], 0)

        # MT4 skips unsupported timeframes safely without throwing ValueError / 500
        res_mt4 = dynamic_pools.query_pools(
            ROOT_DIR,
            start_date="2026-11-12",
            end_date="2026-11-16",
            mode="as_of",
            entered_only=False,
            symbols=["mt4:XAUUSD"],
            include_mt4=True,
            timeframes=["2d", "1d", "120m", "60m", "10m", "5m", "3m", "s60m"],
            parallel=False,
        )
        self.assertEqual(res_mt4["summary"]["scanned_series"], 3)  # 1d, 60m, 5m
        skipped_tfs = {s["timeframe"]: s["reason"] for s in res_mt4["skipped"]}
        self.assertEqual(
            skipped_tfs,
            {
                "2d": "unsupported_mt4_timeframe",
                "120m": "unsupported_mt4_timeframe",
                "10m": "unsupported_mt4_timeframe",
                "3m": "unsupported_mt4_timeframe",
                "s60m": "unsupported_mt4_timeframe",
            },
        )

    def _create_sandbox_project(self, root: Path) -> Path:
        (root / "research-ui").mkdir(parents=True, exist_ok=True)
        (root / "market-data" / "catalog").mkdir(parents=True, exist_ok=True)
        (root / "live_monitor" / "state").mkdir(parents=True, exist_ok=True)
        (root / "live_monitor" / "config.json").write_text(
            json.dumps({"symbols": []}, ensure_ascii=False), encoding="utf-8"
        )
        csv_path = root / "oilusd_1d.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["time", "open", "high", "low", "close"])
            w.writeheader()
            for i in range(45):
                day = f"2026-10-{1 + (i % 28):02d}" if i < 28 else f"2026-11-{1 + (i - 28):02d}"
                c = 60.0 + i * 0.8
                w.writerow({"time": f"{day} 00:00:00", "open": c - 0.3, "high": c + 0.5, "low": c - 0.5, "close": c})
        (root / "research-ui" / "registered-datasets.json").write_text(
            json.dumps({
                "datasets": [{
                    "source": "MT4 EA已收盘K线",
                    "symbol": "OILUSD",
                    "frequency": "D1",
                    "path": "oilusd_1d.csv",
                }]
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        return csv_path

    def test_04_cache_hit_and_dependency_invalidation(self) -> None:
        with temporary_directory() as tmp:
            root = Path(tmp)
            csv_path = self._create_sandbox_project(root)
            with patch.object(data_adapter, "bars", wraps=data_adapter.bars) as spy_bars:
                r1 = dynamic_pools.query_pools(
                    root, start_date="2026-11-10", end_date="2026-11-17",
                    symbols=["mt4:OILUSD"], include_mt4=True, timeframes=["1d"], parallel=False,
                )
                r2 = dynamic_pools.query_pools(
                    root, start_date="2026-11-10", end_date="2026-11-17",
                    symbols=["mt4:OILUSD"], include_mt4=True, timeframes=["1d"], mode="window", parallel=False,
                )
                self.assertEqual(spy_bars.call_count, 1)
                self.assertEqual(r1["summary"]["scanned_series"], 1)
                self.assertEqual(r2["summary"]["scanned_series"], 1)

                # Mutate CSV file -> dependency signature must invalidate cache and reload
                with csv_path.open("a", newline="", encoding="utf-8") as fh:
                    w = csv.DictWriter(fh, fieldnames=["time", "open", "high", "low", "close"])
                    w.writerow({"time": "2026-11-18 00:00:00", "open": 96.5, "high": 97.2, "low": 96.1, "close": 97.0})
                r3 = dynamic_pools.query_pools(
                    root, start_date="2026-11-10", end_date="2026-11-18",
                    symbols=["mt4:OILUSD"], include_mt4=True, timeframes=["1d"], parallel=False,
                )
                self.assertEqual(spy_bars.call_count, 2)
                self.assertEqual(r3["summary"]["scanned_series"], 1)

    def test_05_http_endpoints_and_frozen_matrix_409(self) -> None:
        old_project = server.PROJECT
        with temporary_directory() as tmp:
            root = Path(tmp)
            self._create_sandbox_project(root)
            state_dir = root / "live_monitor" / "state"
            frozen_paths = {}
            mtimes = {}
            for ver in ("v1", "v2", "v3"):
                p = state_dir / f"ma_dynamic_state_matrix_{ver}.json"
                p.write_text(json.dumps({"version": ver, "symbols": []}), encoding="utf-8")
                frozen_paths[ver] = p
                mtimes[ver] = p.stat().st_mtime_ns

            server.PROJECT = root
            httpd = sandbox_http_server(server.Handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                def get_raw(path: str):
                    conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                    conn.request("GET", path)
                    resp = conn.getresponse()
                    raw = resp.read().decode("utf-8")
                    conn.close()
                    return resp.status, raw

                st_js, body_js = get_raw("/dynamic-pools.js")
                self.assertEqual(st_js, 200)
                self.assertIn("DynamicPoolsUI", body_js)

                st_html, body_html = get_raw("/index.html")
                self.assertEqual(st_html, 200)
                self.assertIn('id="dynamicPoolsToggleBtn"', body_html)
                self.assertIn('id="dynamicPoolsPage"', body_html)

                st_ok, raw_ok = get_raw(
                    "/api/dynamic-state/pools?start_date=2026-11-10&end_date=2026-11-17&symbols=mt4:OILUSD&include_mt4=1&timeframes=1d,2d"
                )
                self.assertEqual(st_ok, 200)
                data_ok = json.loads(raw_ok)
                self.assertEqual(data_ok["version"], "v4")
                self.assertEqual(len(data_ok["pools"]), 10)
                self.assertEqual(data_ok["summary"]["scanned_series"], 1)
                self.assertEqual(data_ok["skipped"][0]["timeframe"], "2d")

                for bad_qs in (
                    "?mode=invalid",
                    "?start_date=2026-11-20&end_date=2026-11-10",
                    "?timeframes=999m",
                ):
                    st_bad, raw_bad = get_raw(f"/api/dynamic-state/pools{bad_qs}")
                    self.assertEqual(st_bad, 400)
                    self.assertEqual(json.loads(raw_bad)["error"], "invalid_query")

                for ver in ("v1", "v2", "v3"):
                    st_ref, raw_ref = get_raw(f"/api/dynamic-state/matrix?version={ver}&refresh=1")
                    self.assertEqual(st_ref, 409)
                    self.assertEqual(json.loads(raw_ref)["error"], "frozen_version_immutable")
                    self.assertEqual(frozen_paths[ver].stat().st_mtime_ns, mtimes[ver])
            finally:
                httpd.shutdown()
                thread.join()
                httpd.server_close()
                server.PROJECT = old_project


if __name__ == "__main__":
    unittest.main()
