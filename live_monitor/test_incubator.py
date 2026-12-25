"""Unit tests for plugin-based forward incubator (`live_monitor/incubator`)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for _p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from incubator.runner import discover_strategies, update_incubator_ledgers


def _make_bars(count: int, start_ts: int = 1763683200, step: int = 3600) -> list[dict]:
    """Build valid ascending dummy completed bars (starting 2025-11-21T00:00:00Z wall clock)."""
    bars = []
    for i in range(count):
        base = 100.0 + i * 0.2
        bars.append({
            "time": start_ts + i * step,
            "source_time": f"2026-11-21T{i % 24:02d}:00:00+08:00",
            "open": base,
            "high": base + 1.0,
            "low": base - 1.0,
            "close": base + 0.3,
            "volume": 100.0,
            "open_interest": 50.0,
            "is_complete": True,
            "gap_before": False,
        })
    return bars


class TestIncubator(unittest.TestCase):
    def test_discover_strategies_skips_underscore_and_broken_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            (sdir / "_template.py").write_text("STRATEGY_ID = 'should_skip'\n", encoding="utf-8")
            (sdir / "_draft.py").write_text("STRATEGY_ID = 'should_skip_2'\n", encoding="utf-8")
            (sdir / "broken_plugin.py").write_text("raise RuntimeError('bad syntax or import')\n", encoding="utf-8")
            (sdir / "missing_fields.py").write_text("STRATEGY_ID = 'incomplete'\n", encoding="utf-8")
            (sdir / "cand_valid.py").write_text(
                "STRATEGY_ID = 'cand_valid_v1'\n"
                "LABEL = '测试策略'\n"
                "START_DATE = '2026-11-21'\n"
                "TIMEFRAMES = ('60m',)\n"
                "EXIT_SCHEME = 'X-CH3_StepBE'\n"
                "def detect_signals(symbol, tf, bars, bars_by_tf):\n"
                "    return []\n",
                encoding="utf-8",
            )
            found = discover_strategies(sdir)
            self.assertEqual([x["strategy_id"] for x in found], ["cand_valid_v1"])
            self.assertEqual(found[0]["label"], "测试策略")
            self.assertEqual(found[0]["timeframes"], ("60m",))

    def test_empty_strategies_dir_writes_clean_index_without_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            sdir = tpath / "strategies"
            sdir.mkdir()
            state_dir = tpath / "state"
            cfg = {"symbols": [{"symbol": "KQ.i@DCE.p", "name": "棕榈油加权指数"}], "timeframes": ["60m"]}
            res = update_incubator_ledgers(cfg, state_dir, {}, strategies_dir=sdir)
            self.assertEqual(res["schema"], "incubator_signals_index/v1")
            self.assertEqual(res["strategies"], [])
            self.assertEqual(res["signals"], [])
            idx_file = state_dir / "incubator" / "signals_index.json"
            self.assertTrue(idx_file.is_file())
            self.assertEqual(list((state_dir / "incubator").glob("*.md")), [])

    def test_pending_open_transition_to_open_and_closed_via_simulate_shadow_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            sdir = tpath / "strategies"
            sdir.mkdir()
            state_dir = tpath / "state"
            (sdir / "cand_trigger.py").write_text(
                "STRATEGY_ID = 'cand_trig'\n"
                "LABEL = '触发测试'\n"
                "START_DATE = '2025-11-20'\n"
                "TIMEFRAMES = ('60m',)\n"
                "EXIT_SCHEME = 'X-CH3_StepBE'\n"
                "def detect_signals(symbol, tf, bars, bars_by_tf):\n"
                "    return [{'sig_idx': 29, 'side': 1, 'sl_price': float(bars[29]['close']) - 2.0, 'note': 'demo'}]\n",
                encoding="utf-8",
            )
            cfg = {"symbols": [{"symbol": "KQ.i@DCE.p", "name": "棕榈油"}], "timeframes": ["60m"]}
            bars = _make_bars(30)
            bars[29].update({"open": 105.0, "high": 106.5, "low": 104.5, "close": 106.0})

            # Step 1: Decision bar 29 just closed, next bar 30 has not arrived -> pending_open
            res1 = update_incubator_ledgers(cfg, state_dir, {("KQ.i@DCE.p", "60m"): bars}, strategies_dir=sdir)
            self.assertEqual(len(res1["signals"]), 1)
            sig1 = res1["signals"][0]
            self.assertEqual(sig1["id"], f"inc:cand_trig:KQ.i@DCE.p:60m:{bars[29]['time']}:long")
            self.assertEqual(sig1["entry"]["time"], bars[29]["time"])
            self.assertAlmostEqual(sig1["entry"]["price"], 106.0)
            self.assertEqual(sig1["model"]["status"], "open")
            self.assertEqual(sig1["model"]["reason"], "pending_open")
            self.assertIsNone(sig1["result"]["R"])
            self.assertEqual(res1["strategies"][0]["forward_open"], 1)

            # Step 2: Bar 30 opens at 106.2 and closes at 107.2 -> enters at 106.2, floating R > 0
            bar30 = {
                "time": bars[-1]["time"] + 3600,
                "source_time": "2026-11-22T06:00:00+08:00",
                "open": 106.2,
                "high": 107.5,
                "low": 105.8,
                "close": 107.2,
                "volume": 100.0,
                "open_interest": 50.0,
                "is_complete": True,
                "gap_before": False,
            }
            res2 = update_incubator_ledgers(
                cfg, state_dir, {("KQ.i@DCE.p", "60m"): bars + [bar30]}, strategies_dir=sdir
            )
            sig2 = res2["signals"][0]
            self.assertEqual(sig2["id"], sig1["id"])
            self.assertEqual(sig2["entry"]["time"], bar30["time"])
            self.assertAlmostEqual(sig2["entry"]["price"], 106.2)
            self.assertAlmostEqual(sig2["entry"]["stop0"], 104.0)
            self.assertEqual(sig2["model"]["status"], "open")
            self.assertAlmostEqual(sig2["model"]["R"], round((107.2 - 106.2) / 2.2, 4))

            # Step 3: Bar 31 hits initial stop 104.0 -> closes via simulate_shadow_exit sl_normal
            bar31 = {
                "time": bar30["time"] + 3600,
                "source_time": "2026-11-22T07:00:00+08:00",
                "open": 106.5,
                "high": 106.6,
                "low": 103.5,
                "close": 104.2,
                "volume": 100.0,
                "open_interest": 50.0,
                "is_complete": True,
                "gap_before": False,
            }
            res3 = update_incubator_ledgers(
                cfg, state_dir, {("KQ.i@DCE.p", "60m"): bars + [bar30, bar31]}, strategies_dir=sdir
            )
            sig3 = res3["signals"][0]
            self.assertEqual(sig3["model"]["status"], "closed")
            self.assertEqual(sig3["model"]["reason"], "sl_normal")
            self.assertEqual(sig3["model"]["exit_time"], bar31["time"])
            self.assertAlmostEqual(sig3["model"]["exit_price"], 104.0)
            self.assertAlmostEqual(sig3["model"]["R"], -1.0)
            self.assertEqual(res3["strategies"][0]["forward_closed"], 1)
            self.assertEqual(res3["strategies"][0]["forward_open"], 0)
            self.assertLess(res3["strategies"][0]["forward_net_2t_r"], -1.0)

    def test_k1_single_slot_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            sdir = tpath / "strategies"
            sdir.mkdir()
            state_dir = tpath / "state"
            (sdir / "cand_k1.py").write_text(
                "STRATEGY_ID = 'cand_k1'\n"
                "LABEL = 'K1并发测试'\n"
                "START_DATE = '2025-11-20'\n"
                "TIMEFRAMES = ('60m',)\n"
                "EXIT_SCHEME = 'X-CH3_StepBE'\n"
                "def detect_signals(symbol, tf, bars, bars_by_tf):\n"
                "    return [\n"
                "        {'sig_idx': 5, 'side': 1, 'sl_price': 100.0},\n"
                "        {'sig_idx': 7, 'side': 1, 'sl_price': 100.0},\n"
                "        {'sig_idx': 11, 'side': 1, 'sl_price': 102.0},\n"
                "    ]\n",
                encoding="utf-8",
            )
            bars = _make_bars(20)
            for b in bars:
                b.update({"open": 103.0, "high": 103.8, "low": 102.5, "close": 103.2})
            # Bar 9 stops out signal 1 (low 99.5 <= 100.0); signal 2 (sig_idx=7, entry=8) overlaps and must be dropped;
            # signal 3 (sig_idx=11, entry=12) happens after bar 9 stop-out and must be admitted.
            bars[9].update({"open": 102.8, "high": 103.0, "low": 99.5, "close": 101.0})
            cfg = {"symbols": [{"symbol": "KQ.i@DCE.p", "name": "棕榈油"}], "timeframes": ["60m"]}
            res = update_incubator_ledgers(cfg, state_dir, {("KQ.i@DCE.p", "60m"): bars}, strategies_dir=sdir)
            sig_times = sorted(s["signal_time"] for s in res["signals"])
            self.assertEqual(sig_times, [bars[5]["time"], bars[11]["time"]])
            idx_data = json.loads((state_dir / "incubator" / "signals_index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx_data["signals"]), 2)
            self.assertEqual(list((state_dir / "incubator").glob("*.md")), [])

    def test_exit_alert_mode_and_post_tracking(self) -> None:
        import datetime as dt
        import tempfile
        from pathlib import Path
        from e08_backtest import core_v1 as core
        from live_monitor.incubator import runner

        t0 = int(dt.datetime(2026, 11, 10, 0, 0, tzinfo=dt.timezone.utc).timestamp())
        all_bars: list[dict] = []
        for i in range(45):
            base = 100.0 + i * 0.2
            lo = base - 1.0
            hi = base + 2.0
            if i == 27:
                hi, lo = base + 2.6, base - 1.4
            elif i == 29:
                lo = base - 4.6
            elif i == 30:
                hi = base + 3.2
            all_bars.append({
                "time": t0 + i * 3600,
                "open": round(base, 4),
                "high": round(hi, 4),
                "low": round(lo, 4),
                "close": round(base + 1.0, 4),
            })

        t_pre = all_bars[10]["time"]
        t_adj1 = all_bars[25]["time"]
        t_adj2 = all_bars[26]["time"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            strat_dir = root / "strategies"
            state_dir = root / "state"
            strat_dir.mkdir(parents=True)
            state_dir.mkdir(parents=True)
            (strat_dir / "mock_exit_alert.py").write_text(
                f"""STRATEGY_ID = "mock_exit_alert"
LABEL = "模拟离场警示"
START_DATE = "2026-11-11"
TIMEFRAMES = ("60m",)
EXIT_SCHEME = "EXIT_ALERT"

def detect_signals(symbol, tf, bars, bars_by_tf):
    _ = (symbol, tf, bars_by_tf)
    targets = {{{t_pre}, {t_adj1}, {t_adj2}}}
    out = []
    for idx, b in enumerate(bars):
        bt = int(b["time"])
        if bt == {t_pre}:
            out.append({{"sig_idx": idx, "side": 1, "ref_price": b["high"], "trig": "T1_Reject", "note": "pre"}})
        elif bt == {t_adj1}:
            out.append({{"sig_idx": idx, "side": 1, "ref_price": b["high"], "trig": "T1_Reject", "note": "adj1"}})
        elif bt == {t_adj2}:
            out.append({{"sig_idx": idx, "side": 1, "ref_price": b["high"], "trig": "T2_MA5Flat", "note": "adj2_L"}})
            out.append({{"sig_idx": idx, "side": -1, "ref_price": b["low"], "trig": "T1_Reject", "note": "adj2_S"}})
    return out
""",
                encoding="utf-8",
            )
            cfg = {"symbols": [{"symbol": "KQ.i@SHFE.rb"}], "timeframes": ["60m"], "kline_length": 60}

            # 1) Active bar (0 completed bars after t_adj2); K=1 must NOT drop adj1/adj2_L/adj2_S
            res0 = runner.update_incubator_ledgers(
                cfg,
                state_dir,
                {("KQ.i@SHFE.rb", "60m"): all_bars[:27]},
                lookback_bars=30,
                strategies_dir=strat_dir,
            )
            sigs0 = {r["note"]: r for r in res0["signals"]}
            self.assertEqual(set(sigs0.keys()), {"pre", "adj1", "adj2_L", "adj2_S"})
            self.assertEqual(sigs0["pre"]["is_forward"], False)
            self.assertEqual(sigs0["pre"]["model"]["status"], "verified")
            self.assertEqual(sigs0["adj1"]["model"]["status"], "observing")
            self.assertEqual(sigs0["adj2_L"]["signal_kind"], "exit_alert")
            self.assertEqual(sigs0["adj2_L"]["model"]["status"], "active")
            self.assertIsNone(sigs0["adj2_L"]["result"]["R"])
            self.assertIsNone(sigs0["adj2_L"]["result"]["post_rev_atr"])

            # 2) Observing bar (1 completed bar after t_adj2)
            bars_obs = all_bars[:28]
            aj26 = float(core.prepare_series(bars_obs, include_long_mas=False)["A"][26])
            c26 = float(bars_obs[26]["close"])
            res1 = runner.update_incubator_ledgers(
                cfg,
                state_dir,
                {("KQ.i@SHFE.rb", "60m"): bars_obs},
                lookback_bars=30,
                strategies_dir=strat_dir,
            )
            sigs1 = {r["note"]: r for r in res1["signals"]}
            self.assertEqual(sigs1["adj2_L"]["model"]["status"], "observing")
            self.assertEqual(sigs1["adj2_L"]["model"]["bars_held"], 1)
            self.assertAlmostEqual(
                sigs1["adj2_L"]["result"]["post_rev_atr"],
                round((c26 - float(bars_obs[27]["low"])) / aj26, 2),
                places=4,
            )
            self.assertAlmostEqual(
                sigs1["adj2_S"]["result"]["post_rev_atr"],
                round((float(bars_obs[27]["high"]) - c26) / aj26, 2),
                places=4,
            )

            # 3) Verified after 5 completed bars (indices 27..31)
            bars_ver = all_bars[:32]
            res5 = runner.update_incubator_ledgers(
                cfg,
                state_dir,
                {("KQ.i@SHFE.rb", "60m"): bars_ver},
                lookback_bars=30,
                strategies_dir=strat_dir,
            )
            sigs5 = {r["note"]: r for r in res5["signals"]}
            self.assertEqual(sigs5["adj2_L"]["model"]["status"], "verified")
            self.assertEqual(sigs5["adj2_L"]["model"]["bars_held"], 5)
            min_l5 = min(float(b["low"]) for b in all_bars[27:32])
            max_h5 = max(float(b["high"]) for b in all_bars[27:32])
            self.assertAlmostEqual(
                sigs5["adj2_L"]["result"]["post_rev_atr"],
                round((c26 - min_l5) / aj26, 2),
                places=4,
            )
            self.assertAlmostEqual(
                sigs5["adj2_L"]["result"]["post_cont_atr"],
                round((max_h5 - c26) / aj26, 2),
                places=4,
            )

            # 4) Sliding window shifts past t_adj2 -> forward verified records preserved from prior ledger
            res_shift = runner.update_incubator_ledgers(
                cfg,
                state_dir,
                {("KQ.i@SHFE.rb", "60m"): all_bars[30:45]},
                lookback_bars=15,
                strategies_dir=strat_dir,
            )
            kept_notes = {r["note"] for r in res_shift["signals"]}
            self.assertEqual(kept_notes, {"adj1", "adj2_L", "adj2_S"})
            self.assertEqual(res_shift["strategies"][0]["signal_kind"], "exit_alert")
            self.assertEqual(res_shift["strategies"][0]["forward_alerts"], 3)
            self.assertEqual(list((state_dir / "incubator").glob("*.md")), [])

    def test_exit_ts_ma5_exhaust_v1_causality_mirror_and_no_lag_repeat(self) -> None:
        import datetime as dt
        import numpy as np
        from pathlib import Path
        from live_monitor.incubator import runner
        from live_monitor.incubator.strategies import exit_ts_ma5_exhaust_v1 as s_exit

        if not (
            (runner.PROJECT_ROOT / "market-data" / "tq-pro-archive").is_dir()
            or (runner.PROJECT_ROOT / "market-data" / "curated" / "tianqin").is_dir()
        ):
            self.skipTest("tianqin bars unavailable")

        bj = dt.timezone(dt.timedelta(hours=8))

        def _load(sym: str, tf: str, limit: int) -> list[dict]:
            ds = runner.data_adapter.bars(
                runner.PROJECT_ROOT, sym, tf, limit=limit, contract_id=f"tianqin:{sym}", copy_result=False
            )
            return runner.normalize_completed_bars(ds.get("bars") or [], max_bars=limit)

        def _sig_key(h: dict) -> tuple[int, int, str, float, str]:
            return (int(h["sig_idx"]), int(h["side"]), str(h["trig"]), round(float(h["ref_price"]), 6), str(h["note"]))

        # 1) GFEX.lc 2d: keep 2026-01-23 (S-0595), eliminate 2026-02-04 lag repeat (#13), causal 0-diff
        bars_lc = _load("KQ.i@GFEX.lc", "2d", 1000)
        hits_lc = s_exit.detect_signals("KQ.i@GFEX.lc", "2d", bars_lc, {})
        dt_side_lc = {
            (dt.datetime.fromtimestamp(int(bars_lc[h["sig_idx"]]["time"]), bj).strftime("%Y-%m-%d"), int(h["side"]))
            for h in hits_lc
        }
        self.assertIn(("2026-01-23", 1), dt_side_lc)
        self.assertNotIn(("2026-02-04", 1), dt_side_lc)

        s0595_hits = [h for h in hits_lc if int(bars_lc[h["sig_idx"]]["time"]) == 1769126400]
        self.assertEqual(len(s0595_hits), 1)
        for cut_idx in [s0595_hits[0]["sig_idx"], hits_lc[-1]["sig_idx"]]:
            for end in (cut_idx + 1, min(len(bars_lc), cut_idx + 5)):
                full_prefix = [_sig_key(h) for h in hits_lc if int(h["sig_idx"]) < end]
                trunc_hits = [_sig_key(h) for h in s_exit.detect_signals("KQ.i@GFEX.lc", "2d", bars_lc[:end], {})]
                self.assertEqual(trunc_hits, full_prefix)

        # 2) INE.sc 1d: S-0561 short hit (2026-11-18 / 1794960000) and causal 0-diff
        bars_sc = _load("KQ.i@INE.sc", "1d", 2500)
        hits_sc = s_exit.detect_signals("KQ.i@INE.sc", "1d", bars_sc, {})
        ts_side_sc = {(int(bars_sc[h["sig_idx"]]["time"]), int(h["side"])) for h in hits_sc}
        self.assertIn((1794960000, -1), ts_side_sc)
        last_sc_idx = int(hits_sc[-1]["sig_idx"])
        self.assertEqual(
            [_sig_key(h) for h in s_exit.detect_signals("KQ.i@INE.sc", "1d", bars_sc[: last_sc_idx + 1], {})],
            [_sig_key(h) for h in hits_sc if int(h["sig_idx"]) <= last_sc_idx],
        )

        # 3) DCE.lh 30m: exact price-mirror symmetry (side=+1 <-> side=-1)
        bars_lh = _load("KQ.i@DCE.lh", "30m", 600)
        tick = s_exit._safe_tick_size("KQ.i@DCE.lh")
        o = np.array([float(b["open"]) for b in bars_lh], dtype=np.float64)
        h_arr = np.array([float(b["high"]) for b in bars_lh], dtype=np.float64)
        l_arr = np.array([float(b["low"]) for b in bars_lh], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars_lh], dtype=np.float64)
        m_const = 30000.0
        o_m, h_m, l_m, c_m = m_const - o, m_const - l_arr, m_const - h_arr, m_const - c

        long_orig = s_exit.scan_ts_ma5_exhaust_causal(o, h_arr, l_arr, c, tick, 1)
        short_mir = s_exit.scan_ts_ma5_exhaust_causal(o_m, h_m, l_m, c_m, tick, -1)
        self.assertGreater(len(long_orig), 0)
        self.assertEqual(
            [(int(x["sig_idx"]), x["trig"], round(float(x["ref_price"]), 4), x["note"]) for x in long_orig],
            [(int(x["sig_idx"]), x["trig"], round(m_const - float(x["ref_price"]), 4), x["note"]) for x in short_mir],
        )

        short_orig = s_exit.scan_ts_ma5_exhaust_causal(o, h_arr, l_arr, c, tick, -1)
        long_mir = s_exit.scan_ts_ma5_exhaust_causal(o_m, h_m, l_m, c_m, tick, 1)
        self.assertGreater(len(short_orig), 0)
        self.assertEqual(
            [(int(x["sig_idx"]), x["trig"], round(float(x["ref_price"]), 4), x["note"]) for x in short_orig],
            [(int(x["sig_idx"]), x["trig"], round(m_const - float(x["ref_price"]), 4), x["note"]) for x in long_mir],
        )

    def test_exit_parabolic_danger_k_v1_causality_mirror_and_fields(self) -> None:
        import numpy as np
        from live_monitor.incubator import runner
        from live_monitor.incubator.strategies import exit_parabolic_danger_k_v1 as s_pdk

        self.assertEqual(s_pdk.STRATEGY_ID, "exit_parabolic_danger_k_v1")
        self.assertEqual(s_pdk.EXIT_SCHEME, "EXIT_ALERT")
        self.assertEqual(s_pdk.START_DATE, "2026-11-25")
        for tf_req in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
            self.assertIn(tf_req, s_pdk.TIMEFRAMES)

        if not (
            (runner.PROJECT_ROOT / "market-data" / "tq-pro-archive").is_dir()
            or (runner.PROJECT_ROOT / "market-data" / "curated" / "tianqin").is_dir()
        ):
            self.skipTest("tianqin bars unavailable")

        def _load(sym: str, tf: str, limit: int) -> list[dict]:
            ds = runner.data_adapter.bars(
                runner.PROJECT_ROOT, sym, tf, limit=limit, contract_id=f"tianqin:{sym}", copy_result=False
            )
            return runner.normalize_completed_bars(ds.get("bars") or [], max_bars=limit)

        def _sig_key(h: dict) -> tuple[int, int, str, float, float, str]:
            return (
                int(h["sig_idx"]),
                int(h["side"]),
                str(h["trig"]),
                round(float(h["ref_price"]), 6),
                round(float(h["sl_price"]), 6),
                str(h["note"]),
            )

        # 1) GFEX.lc 2d: required fields + strict prefix causality
        bars_lc = _load("KQ.i@GFEX.lc", "2d", 1000)
        hits_lc = s_pdk.detect_signals("KQ.i@GFEX.lc", "2d", bars_lc, {})
        self.assertGreater(len(hits_lc), 0)
        for h in hits_lc:
            for k in ("sig_idx", "side", "ref_price", "sl_price", "trig", "note"):
                self.assertIn(k, h)
            self.assertTrue(str(h["trig"]).strip())
            self.assertNotEqual(str(h["trig"]), "exit_alert")
            self.assertIn(int(h["side"]), (1, -1))

        cut_cands = [int(h["sig_idx"]) for h in hits_lc if int(h["sig_idx"]) >= 34]
        self.assertGreater(len(cut_cands), 0)
        for cut_idx in (cut_cands[0], cut_cands[-1]):
            for end in (cut_idx + 1, min(len(bars_lc), cut_idx + 5)):
                full_prefix = [_sig_key(h) for h in hits_lc if int(h["sig_idx"]) < end]
                trunc_hits = [_sig_key(h) for h in s_pdk.detect_signals("KQ.i@GFEX.lc", "2d", bars_lc[:end], {})]
                self.assertEqual(trunc_hits, full_prefix)

        # 2) DCE.lh 30m: causality + exact price-mirror symmetry (side=+1 <-> side=-1)
        bars_lh = _load("KQ.i@DCE.lh", "30m", 900)
        hits_lh = s_pdk.detect_signals("KQ.i@DCE.lh", "30m", bars_lh, {})
        self.assertGreater(len(hits_lh), 0)
        for h in hits_lh:
            for k in ("sig_idx", "side", "ref_price", "sl_price", "trig", "note"):
                self.assertIn(k, h)
            self.assertNotEqual(str(h["trig"]), "exit_alert")

        last_lh_idx = int(hits_lh[-1]["sig_idx"])
        for end in (last_lh_idx + 1, min(len(bars_lh), last_lh_idx + 5)):
            self.assertEqual(
                [_sig_key(h) for h in s_pdk.detect_signals("KQ.i@DCE.lh", "30m", bars_lh[:end], {})],
                [_sig_key(h) for h in hits_lh if int(h["sig_idx"]) < end],
            )

        tick = s_pdk._safe_tick_size("KQ.i@DCE.lh")
        o = np.array([float(b["open"]) for b in bars_lh], dtype=np.float64)
        h_arr = np.array([float(b["high"]) for b in bars_lh], dtype=np.float64)
        l_arr = np.array([float(b["low"]) for b in bars_lh], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars_lh], dtype=np.float64)
        m_const = 30000.0
        o_m, h_m, l_m, c_m = m_const - o, m_const - l_arr, m_const - h_arr, m_const - c

        long_orig = s_pdk.scan_parabolic_danger_k(o, h_arr, l_arr, c, 1, tick=tick)
        short_mir = s_pdk.scan_parabolic_danger_k(o_m, h_m, l_m, c_m, -1, tick=tick)
        self.assertGreater(len(long_orig), 0)
        self.assertEqual(
            [(int(x["sig_idx"]), x["reason"], round(float(x["ref_price"]), 4), x["note"]) for x in long_orig],
            [(int(x["sig_idx"]), x["reason"], round(m_const - float(x["ref_price"]), 4), x["note"]) for x in short_mir],
        )

        short_orig = s_pdk.scan_parabolic_danger_k(o, h_arr, l_arr, c, -1, tick=tick)
        long_mir = s_pdk.scan_parabolic_danger_k(o_m, h_m, l_m, c_m, 1, tick=tick)
        self.assertGreater(len(short_orig), 0)
        self.assertEqual(
            [(int(x["sig_idx"]), x["reason"], round(float(x["ref_price"]), 4), x["note"]) for x in short_orig],
            [(int(x["sig_idx"]), x["reason"], round(m_const - float(x["ref_price"]), 4), x["note"]) for x in long_mir],
        )

    def test_regime_multi_ma_s_v3_causality_and_mirror(self) -> None:
        import numpy as np
        from live_monitor.incubator import runner
        from live_monitor.incubator.strategies import regime_multi_ma_s_v3 as s_ms3

        self.assertEqual(s_ms3.STRATEGY_ID, "regime_multi_ma_s_v3")
        self.assertEqual(s_ms3.EXIT_SCHEME, "PATTERN_BOX")
        if not (
            (runner.PROJECT_ROOT / "market-data" / "tq-pro-archive").is_dir()
            or (runner.PROJECT_ROOT / "market-data" / "curated" / "tianqin").is_dir()
        ):
            self.skipTest("tianqin bars unavailable")

        ds = runner.data_adapter.bars(
            runner.PROJECT_ROOT, "KQ.i@GFEX.lc", "60m", tail=650, contract_id="tianqin:KQ.i@GFEX.lc", copy_result=False
        )
        bars = runner.normalize_completed_bars(ds.get("bars") or [], max_bars=650)
        self.assertGreater(len(bars), 260)
        hits = s_ms3.detect_signals("KQ.i@GFEX.lc", "60m", bars, {})
        self.assertGreater(len(hits), 0)
        for h in hits:
            self.assertIn("box_label", h)
            self.assertIn("瑕疵(", h["note"])

        # Prefix causal 0-diff at the last emitted signal bar (all <=650 so off == 0)
        last_idx = int(hits[-1]["sig_idx"])
        for end in (last_idx + 1, min(len(bars), last_idx + 5)):
            got_trunc = [
                (int(x["sig_idx"]), int(x["side"]), x["trig"], x["box_label"], x["note"])
                for x in s_ms3.detect_signals("KQ.i@GFEX.lc", "60m", bars[:end], {})
            ]
            exp_prefix = [
                (int(x["sig_idx"]), int(x["side"]), x["trig"], x["box_label"], x["note"])
                for x in hits
                if int(x["sig_idx"]) < end
            ]
            self.assertEqual(got_trunc, exp_prefix)

        # Affine mirror symmetry
        c_vals = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        k_ref = max(50000.0, 2.0 * float(np.max(c_vals)))
        bars_mir = [
            {
                **b,
                "open": k_ref - float(b["open"]),
                "high": k_ref - float(b["low"]),
                "low": k_ref - float(b["high"]),
                "close": k_ref - float(b["close"]),
            }
            for b in bars
        ]
        hits_mir = s_ms3.detect_signals("KQ.i@GFEX.lc", "60m", bars_mir, {})
        self.assertEqual(
            [(int(x["sig_idx"]), int(x["side"]), x["trig"], x["box_label"]) for x in hits],
            [(int(x["sig_idx"]), -int(x["side"]), x["trig"], x["box_label"]) for x in hits_mir],
        )


if __name__ == "__main__":
    unittest.main()
