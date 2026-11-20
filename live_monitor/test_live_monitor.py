"""Unit tests for /live_monitor/ signal detection, snapshot generation, and paper ledger."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
from paper_ledger import PaperLedger
from signal_detector import build_snapshot_dataset, evaluate_bar_index, normalize_completed_bars
from fractal_detector import evaluate_fractal_penetration, find_last_closed_macro_idx, FRACTAL_TOP5_PAIRS


class TestLiveMonitor(unittest.TestCase):
    def test_find_last_closed_macro_idx_zero_lookahead(self) -> None:
        # Macro 60m bars: 09:00 (ends 10:00), 10:00 (ends 11:00), 11:00 (ends 12:00)
        macro_times = [32400, 36000, 39600]  # 09:00, 10:00, 11:00 in seconds
        dur = 3600

        # At 09:15, bar 0 (09:00) has NOT closed yet
        self.assertEqual(find_last_closed_macro_idx(macro_times, 33300, "60m"), -1)

        # At 10:00, bar 0 (09:00) has closed; bar 1 (10:00) is starting/in-progress
        self.assertEqual(find_last_closed_macro_idx(macro_times, 36000, "60m"), 0)

        # At 10:15, bar 0 is still the latest closed bar; bar 1 is still forming!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 36900, "60m"), 0)

        # At 10:55, bar 0 is STILL the latest closed bar! (ZERO lookahead)
        self.assertEqual(find_last_closed_macro_idx(macro_times, 39300, "60m"), 0)

        # At 11:00, bar 1 (10:00) has closed!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 39600, "60m"), 1)

        # At 12:00, bar 2 (11:00) has also closed!
        self.assertEqual(find_last_closed_macro_idx(macro_times, 43200, "60m"), 2)

    def test_fractal_top5_pairs_configured(self) -> None:
        tags = [p["tag"] for p in FRACTAL_TOP5_PAIRS]
        self.assertIn("main_swing_60_10", tags)
        self.assertIn("swing_60_15", tags)
        self.assertIn("agile_30_5", tags)
        self.assertIn("deep_penetration_120_10", tags)
        self.assertIn("overnight_swing_120_30", tags)

    def test_paper_ledger_gap_stop_and_2r_breakeven(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = PaperLedger(Path(tmpdir))
            sig = {
                "signal_id": "sig_gap_test_01",
                "symbol": "KQ.i@DCE.p",
                "contract_id": "tianqin:KQ.i@DCE.p",
                "name": "棕榈油加权指数",
                "timeframe": "15m",
                "direction": "short",
                "direction_cn": "做空",
                "tier": "tier1_action",
                "branch_cn": "60m->15m",
                "k_tag": "👑 0010好K探刺拒止",
                "signal_close": 9000.0,
                "signal_time": 1000,
                "signal_source_time": "2026-11-06T09:00:00+08:00",
                "atr14": 50.0,
                "sl_price": 9040.0,  # 40 points risk
                "metrics": {"combo_stop_price": 9040.0},
            }
            dummy_bar = {"time": 1000, "source_time": "2026-11-06T09:00:00+08:00", "open": 9010.0, "high": 9030.0, "low": 8990.0, "close": 9000.0}
            ledger.register_signal_and_snapshot(sig, [dummy_bar])

            pos = ledger.load_positions()["open_positions"][0]
            self.assertEqual(pos["risk_points"], 40.0)

            # Bar 1: Favorable run by +90 points (> 2R = 80 points) -> triggers 2R breakeven
            bar1 = {"time": 1900, "source_time": "2026-11-06T09:15:00+08:00", "open": 9000.0, "high": 9005.0, "low": 8910.0, "close": 8920.0}
            ledger.update_open_positions_for_slot("KQ.i@DCE.p", "15m", [dummy_bar, bar1])
            pos1 = ledger.load_positions()["open_positions"][0]
            self.assertTrue(pos1["breakeven_armed"])
            self.assertLessEqual(pos1["active_stop_price"], 9000.0)  # run43 触发保本锁利 (<= entry_price)

            # Bar 2: Gap open at 9050 (above stop 9000) -> strictly execute at OPEN 9050 (sl_gap)
            bar2 = {"time": 2800, "source_time": "2026-11-06T09:30:00+08:00", "open": 9050.0, "high": 9060.0, "low": 9040.0, "close": 9045.0}
            closed = ledger.update_open_positions_for_slot("KQ.i@DCE.p", "15m", [dummy_bar, bar1, bar2])
            self.assertEqual(len(closed), 1)
            c = closed[0]
            self.assertEqual(c["exit_reason"], "sl_gap")
            self.assertEqual(c["exit_price"], 9050.0)  # Zero concealment: filled at open!

    def test_snapshot_and_signal_detection_on_palm_oil(self) -> None:
        ds = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "30m", limit=800, contract_id="tianqin:KQ.i@DCE.p", copy_result=False)
        bars = normalize_completed_bars(ds["bars"], max_bars=800)
        self.assertGreater(len(bars), 300)

        found_tier1 = []
        for idx in range(130, len(bars)):
            win = bars[max(0, idx - 299) : idx + 1]
            sigs = evaluate_bar_index(
                win,
                len(win) - 1,
                symbol="KQ.i@DCE.p",
                contract_id="tianqin:KQ.i@DCE.p",
                name="棕榈油加权指数",
                timeframe="30m",
            )
            for s in sigs:
                if s["tier"] == "tier1_action":
                    found_tier1.append((idx, s, win))

        self.assertGreaterEqual(len(found_tier1), 1)
        idx, sig, win = found_tier1[0]
        self.assertIn(sig["direction"], ("long", "short"))
        self.assertTrue(sig["prefilled_sample_draft"]["ma_segments"])

        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = PaperLedger(Path(tmpdir))
            reg = ledger.register_signal_and_snapshot(sig, win)
            self.assertEqual(reg["position_status"], "OPEN")
            snap_file = ledger.snapshots_dir / f"{sig['signal_id']}.json"
            self.assertTrue(snap_file.is_file())
            snap_data = json.loads(snap_file.read_text(encoding="utf-8"))
            self.assertIn("MA3", snap_data["ma"])
            self.assertIn("MA60", snap_data["ma"])

            # Advance 20 bars to trigger MA3xMA5 or mark-to-market
            later_win = bars[max(0, idx - 250) : min(len(bars), idx + 25)]
            ledger.update_open_positions_for_slot("KQ.i@DCE.p", "30m", later_win)
            pos = ledger.load_positions()
            self.assertEqual(len(pos["open_positions"]) + len(pos["closed_positions"]), 1)

    def test_run43_bit_for_bit_parity(self) -> None:
        """Verify 100% bit-for-bit parity between Run 43 backtest and live_monitor run_strategy_adapter."""
        from run_strategy_adapter import evaluate_pair_with_run_module, load_run_module

        run_mod, _ = load_run_module("43")
        raw_macro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "120m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        raw_micro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "10m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
        ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

        # 1. Native Run 43 execution
        prep_macro = run_mod.prepare_series(ds_macro)
        prep_micro = run_mod.prepare_series(ds_micro)
        n_macro, n_micro = prep_macro["n"], prep_micro["n"]
        map_macro_to_micro = {i: [] for i in range(n_macro)}
        idx_M = 0
        for idx_m in range(n_micro):
            tm = ds_micro[idx_m]["time"]
            while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
                idx_M += 1
            if ds_macro[idx_M]["time"] <= tm:
                map_macro_to_micro[idx_M].append(idx_m)

        sigs_native = run_mod.generate_clean_signals(
            prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, "S4B_pure_sync", "F2_anti_chop", 2.0
        )
        sims_native = [
            run_mod.simulate_single_exit_trajectory(tr, prep_micro, 48, "X1_mfe_decel")
            for tr in sigs_native
        ]
        stats_native = run_mod.evaluate_portfolio_modes(sims_native, "Safe_Pyramiding")

        # 2. Adapter execution
        res_adapter = evaluate_pair_with_run_module(
            ds_macro,
            ds_micro,
            symbol="KQ.i@DCE.p",
            contract_id="tianqin:KQ.i@DCE.p",
            name="棕榈油加权指数",
            macro_tf="120m",
            micro_tf="10m",
            pair_role="🏹 深度穿透",
            pair_tag="deep_penetration_120_10",
            run_spec="43",
            entry_mode="S4B_pure_sync",
            sideways_filter="F2_anti_chop",
            exit_mode="X1_mfe_decel",
            position_mode="Safe_Pyramiding",
            hold_bars_max=48,
            min_signal_idx=0,
            enable_live_tail=False,
        )

        # Exact count parity (32 trades on KQ.i@DCE.p 120m->10m S4B+F2)
        self.assertEqual(len(res_adapter["signals"]), stats_native["count"])
        self.assertEqual(len(res_adapter["open_positions"]) + len(res_adapter["closed_positions"]), stats_native["count"])

        # Bit-for-bit entry price, risk, and timestamp parity on every single trade
        for ui_sig, (tr_ref, st_ref) in zip(res_adapter["signals"], res_adapter["raw_accepted"]):
            self.assertEqual(ui_sig["signal_time"], tr_ref["entry_ts"])
            self.assertAlmostEqual(ui_sig["entry_price"], tr_ref["entry_p"], places=4)
            self.assertAlmostEqual(ui_sig["risk_points"], round(st_ref["risk"], 2), places=2)
            self.assertAlmostEqual(ui_sig["metrics"]["ret_r"], round(st_ref["ret_r"], 3), places=3)

    def test_run46_standalone_and_bit_for_bit_parity(self) -> None:
        """Verify Run 46 is 100% standalone (zero imports of Run 43/44/45) and bit-for-bit aligned with live_monitor."""
        from run_strategy_adapter import evaluate_pair_with_run_module, load_run_module

        run_mod, script_path = load_run_module("46")
        src_text = script_path.read_text(encoding="utf-8")
        self.assertNotIn("R43_PATH", src_text)
        self.assertNotIn("R44_PATH", src_text)
        self.assertNotIn("R45_PATH", src_text)
        self.assertNotIn("run43.", src_text)
        self.assertNotIn("run44.", src_text)
        self.assertNotIn("run45.", src_text)

        raw_macro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "120m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        raw_micro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
        ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

        prep_macro = run_mod.prepare_series(ds_macro)
        prep_micro = run_mod.prepare_series(ds_micro)
        n_macro, n_micro = prep_macro["n"], prep_micro["n"]
        map_macro_to_micro = {i: [] for i in range(n_macro)}
        idx_M = 0
        for idx_m in range(n_micro):
            tm = ds_micro[idx_m]["time"]
            while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
                idx_M += 1
            if ds_macro[idx_M]["time"] <= tm:
                map_macro_to_micro[idx_M].append(idx_m)

        sigs_native = run_mod.generate_clean_signals(
            prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro, "S4B_pure_sync", "F2_anti_chop", 2.0
        )
        sims_native = [
            run_mod.simulate_single_exit_trajectory(tr, prep_micro, 48, "X2_dual_scale_ma20")
            for tr in sigs_native
        ]
        stats_native = run_mod.evaluate_portfolio_modes(sims_native, "Safe_Pyramiding")

        res_adapter = evaluate_pair_with_run_module(
            ds_macro,
            ds_micro,
            symbol="KQ.i@DCE.p",
            contract_id="tianqin:KQ.i@DCE.p",
            name="棕榈油加权指数",
            macro_tf="120m",
            micro_tf="60m",
            pair_role="🌊 隔夜波段",
            pair_tag="overnight_swing_120_60",
            run_spec="46",
            entry_mode="S4B_pure_sync",
            sideways_filter="F2_anti_chop",
            exit_mode="X2_dual_scale_ma20",
            position_mode="Safe_Pyramiding",
            hold_bars_max=48,
            min_signal_idx=0,
            enable_live_tail=False,
        )

        # Exact count & R parity between native Run 46 and live_monitor adapter
        self.assertEqual(len(res_adapter["signals"]), stats_native["count"])
        self.assertGreaterEqual(stats_native["count"], 54)
        adapter_sum_r = round(sum(s["metrics"]["ret_r"] for s in res_adapter["signals"]), 2)
        self.assertAlmostEqual(adapter_sum_r, stats_native["sumR"], places=1)

        for ui_sig, (tr_ref, st_ref) in zip(res_adapter["signals"], res_adapter["raw_accepted"]):
            self.assertEqual(ui_sig["signal_time"], tr_ref["entry_ts"])
            self.assertAlmostEqual(ui_sig["entry_price"], tr_ref["entry_p"], places=4)
            self.assertAlmostEqual(ui_sig["risk_points"], round(st_ref["risk"], 2), places=2)
            self.assertAlmostEqual(ui_sig["metrics"]["ret_r"], round(st_ref["ret_r"], 3), places=3)

    def test_run48_standalone_and_adapter_parity(self) -> None:
        """Verify Run 48 is 100% standalone, fixes 240m _infer_tf_label, and matches live_monitor bit-for-bit."""
        from run_strategy_adapter import evaluate_pair_with_run_module, load_run_module

        run_mod, script_path = load_run_module("48")
        src_text = script_path.read_text(encoding="utf-8")
        for forbidden in ("R43_PATH", "R46_PATH", "R47_PATH", "run43.", "run46.", "run47."):
            self.assertNotIn(forbidden, src_text)

        raw_240 = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "240m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        ds_240 = [b for b in raw_240 if b.get("is_complete", True)]
        self.assertEqual(run_mod._infer_tf_label(ds_240), "240m")

        raw_macro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "120m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        raw_micro = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "60m", contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
        ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
        ds_micro = [b for b in raw_micro if b.get("is_complete", True)]

        prep_macro = run_mod.prepare_series(ds_macro)
        prep_micro = run_mod.prepare_series(ds_micro)
        n_macro, n_micro = prep_macro["n"], prep_micro["n"]
        map_macro_to_micro = {i: [] for i in range(n_macro)}
        idx_M = 0
        for idx_m in range(n_micro):
            tm = ds_micro[idx_m]["time"]
            while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
                idx_M += 1
            if ds_macro[idx_M]["time"] <= tm:
                map_macro_to_micro[idx_M].append(idx_m)

        sigs_native = run_mod.generate_clean_signals(
            prep_macro, prep_micro, ds_macro, ds_micro, map_macro_to_micro,
            "D3_Minimal_Combo", "F2_anti_chop", 2.0
        )
        sims_native = [
            run_mod.simulate_single_exit_trajectory(tr, prep_micro, 48, "X2_stag48_unlim_runner")
            for tr in sigs_native
        ]
        stats_native = run_mod.evaluate_portfolio_modes(sims_native, "Safe_Pyramiding")

        res_adapter = evaluate_pair_with_run_module(
            ds_macro,
            ds_micro,
            symbol="KQ.i@DCE.p",
            contract_id="tianqin:KQ.i@DCE.p",
            name="棕榈油加权指数",
            macro_tf="120m",
            micro_tf="60m",
            pair_role="🌊 隔夜波段",
            pair_tag="overnight_swing_120_60",
            run_spec="48",
            entry_mode="D3_Minimal_Combo",
            sideways_filter="F2_anti_chop",
            exit_mode="X2_stag48_unlim_runner",
            position_mode="Safe_Pyramiding",
            hold_bars_max=48,
            min_signal_idx=0,
            enable_live_tail=False,
        )

        self.assertEqual(len(res_adapter["signals"]), stats_native["count"])
        for ui_sig, (tr_ref, st_ref) in zip(res_adapter["signals"], res_adapter["raw_accepted"]):
            self.assertEqual(ui_sig["signal_time"], tr_ref["entry_ts"])
            self.assertAlmostEqual(ui_sig["entry_price"], tr_ref["entry_p"], places=4)
            self.assertAlmostEqual(ui_sig["risk_points"], round(st_ref["risk"], 2), places=2)
            self.assertAlmostEqual(ui_sig["metrics"]["ret_r"], round(st_ref["ret_r"], 3), places=3)
            self.assertIn(ui_sig["metrics"]["sub_branch"], ("L0_Base", "Min3_5MA", "M35_Unlock"))

    def test_p0_exit_close_ts_and_breakeven_close_ts_invariants(self) -> None:
        """Verify all closed positions in positions.json and signals_index.json have exact exit_close_ts and breakeven_close_ts."""
        import json
        from run_strategy_adapter import TF_SECONDS

        pos_path = PROJECT_ROOT / "live_monitor" / "state" / "positions.json"
        sig_path = PROJECT_ROOT / "live_monitor" / "state" / "signals_index.json"
        pos = json.loads(pos_path.read_text(encoding="utf-8"))
        sigs = json.loads(sig_path.read_text(encoding="utf-8")).get("signals", [])
        closed = pos.get("closed_positions", [])
        self.assertGreater(len(closed), 400)

        for r in closed:
            tf_sec = TF_SECONDS[r["timeframe"]]
            sig_t = int(r["signal_time"])
            entry_close = int(r["entry_close_ts"])
            exit_t = int(r["exit_time"])
            exit_close = int(r["exit_close_ts"])
            self.assertEqual(entry_close, sig_t + tf_sec)
            self.assertEqual(exit_close, exit_t + tf_sec, f"mismatch on {r['signal_id']}")
            self.assertGreater(exit_close, sig_t, f"exit_close_ts <= signal_time on {r['signal_id']}")
            be_close = r.get("breakeven_close_ts")
            if be_close is not None:
                self.assertGreater(int(be_close), entry_close, f"be_close <= entry_close on {r['signal_id']}")
                self.assertLessEqual(int(be_close), exit_close, f"be_close > exit_close on {r['signal_id']}")

        for s in sigs:
            m = s.get("metrics") or {}
            em = s.get("exit_marker") or {}
            if not em.get("still_open") and em.get("exit_time") is not None:
                tf_sec = TF_SECONDS[s["timeframe"]]
                self.assertEqual(int(m["exit_close_ts"]), int(em["exit_time"]) + tf_sec)
                self.assertGreater(int(m["exit_close_ts"]), int(s["signal_time"]))

    def test_no_counter_river_headwind_in_live_state_and_model_review(self) -> None:
        """Verify counter_river_headwind signals are excluded from live_monitor state and ModelReview cards."""
        import json
        import model_review

        pos_path = PROJECT_ROOT / "live_monitor" / "state" / "positions.json"
        sig_path = PROJECT_ROOT / "live_monitor" / "state" / "signals_index.json"
        pos = json.loads(pos_path.read_text(encoding="utf-8"))
        sigs = json.loads(sig_path.read_text(encoding="utf-8")).get("signals", [])

        for s in sigs:
            self.assertNotEqual((s.get("metrics") or {}).get("river_state"), "counter_river_headwind")
        for p in pos.get("open_positions", []):
            self.assertNotEqual(p.get("river_state"), "counter_river_headwind")
        for p in pos.get("closed_positions", []):
            self.assertNotEqual(p.get("river_state"), "counter_river_headwind")

        mr = model_review.ModelReview(PROJECT_ROOT, PROJECT_ROOT / "strategy-research-v2")
        events = model_review.live_events(PROJECT_ROOT)
        self.assertGreater(len(events), 100)
        cards_res = mr.list_cards()
        self.assertEqual(len(cards_res["cards"]), len(events))

    def test_shadow_exit_ledgers_d19(self) -> None:
        """Verify D-19 shadow exit ledgers (X-CH3 primary, X-M20 secondary) are tracked without altering config.json."""
        cfg = json.loads((PROJECT_ROOT / "live_monitor" / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["strategy_engine"]["exit_mode"], "X2_stag48_unlim_runner")

        shadow_json = PROJECT_ROOT / "live_monitor" / "state" / "shadow_exit_ledgers.json"
        shadow_md = PROJECT_ROOT / "live_monitor" / "state" / "影子离场账本看板.md"
        self.assertTrue(shadow_json.is_file())
        self.assertTrue(shadow_md.is_file())
        payload = json.loads(shadow_json.read_text(encoding="utf-8"))
        self.assertEqual(payload["target_closed_trades"], 100)
        self.assertEqual(payload["forward_freeze_date"], "2026-11-09")
        for k in ("X-0", "X-CH3", "X-M20"):
            self.assertIn(k, payload["forward_since_2026_11_09"])
            self.assertIn(k, payload["rolling_window"])

    def test_shadow_strategy_ledgers_d20(self) -> None:
        """Verify D-20 / D-56 shadow strategy & portfolio ledgers (Core3 x strict causal X-CH3 x Cap7) without touching config.json."""
        from shadow_strategy_ledger import _combine_separate_slots_with_cap

        cfg = json.loads((PROJECT_ROOT / "live_monitor" / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["strategy_engine"]["exit_mode"], "X2_stag48_unlim_runner")

        strat_json = PROJECT_ROOT / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
        strat_md = PROJECT_ROOT / "live_monitor" / "state" / "影子策略与组合账本看板.md"
        self.assertTrue(strat_json.is_file())
        self.assertTrue(strat_md.is_file())
        payload = json.loads(strat_json.read_text(encoding="utf-8"))
        self.assertEqual(payload["target_closed_trades"], 100)
        self.assertEqual(payload["portfolio_unbreakeven_cap"], 7)
        self.assertEqual(payload["forward_freeze_date"], "2026-11-09")
        self.assertEqual(
            payload["same_timestamp_priority_order"]["strategy_order"],
            ["Run48_Base", "P-G120", "P-H05", "P-DRL"],
        )
        for s_k in (
            "Run48_Base",
            "P-G120",
            "P-H05",
            "P-DRL",
            "P-G10m_Char1v2_R2",
            "NR-P1_B3B_X1d",
            "ZP-5m10m_Skip510",
            "P-G10m_Char1v1_R2",
            "WTA-E0_ZC3T_Slope",
            "WTA-Onset_ZC3T_Slope",
            "ZC510_All_NonCR_Wait3R",
            "ZC510_All_NonCR_BigA2_Wait3R",
        ):
            self.assertIn(s_k, payload["standalone_strategies"]["forward_since_2026_11_09"])
            self.assertIn(s_k, payload["standalone_strategies"]["rolling_window"])

        expected_portfolios = (
            "PORT_Core3_XCH3_Cap7",
            "PORT_Core3_X0_Cap7",
            "PORT_Core3_XCH3_Uncapped",
            "PORT_Core3_X0_Uncapped",
            "PORT_R48_G120_XCH3_Cap7",
            "PORT_R48_G120_X0_Cap7",
        )
        for p_k in expected_portfolios:
            self.assertIn(p_k, payload["portfolio_ledgers"]["forward_since_2026_11_09"])
            self.assertIn(p_k, payload["portfolio_ledgers"]["rolling_window"])
            if p_k.endswith("_Cap7"):
                self.assertLessEqual(
                    payload["portfolio_ledgers"]["rolling_window"][p_k]["peak_unbreakeven_positions"], 7
                )
            if "XCH3" in p_k:
                for tr in payload["portfolio_ledgers"]["rolling_window"][p_k]["closed_positions"]:
                    self.assertNotEqual(tr.get("exit_reason"), "sl_intrabar_retrace")

        # Verify X-M20 is NOT in portfolio ledgers (D-56)
        for k in payload["portfolio_ledgers"]["rolling_window"]:
            self.assertNotIn("M20", k)

        # Verify hardcoded same-timestamp tie-breaking order: Run48_Base -> P-G120 -> P-H05 -> symbol -> pair
        t_same = 1762700000
        mock_h05 = [{"entry_close_ts": t_same, "exit_close_ts": t_same + 3600, "breakeven_close_ts": None, "symbol": "KQ.i@DCE.p", "pair": "30m->5m", "side": 1}]
        mock_g120 = [
            {"entry_close_ts": t_same, "exit_close_ts": t_same + 3600, "breakeven_close_ts": None, "symbol": "KQ.i@SHFE.sn", "pair": "Single:120m", "side": 1},
            {"entry_close_ts": t_same, "exit_close_ts": t_same + 3600, "breakeven_close_ts": None, "symbol": "KQ.i@DCE.jm", "pair": "Single:120m", "side": 1},
        ]
        mock_r48 = [
            {"entry_close_ts": t_same, "exit_close_ts": t_same + 3600, "breakeven_close_ts": None, "symbol": "KQ.i@DCE.p", "pair": "60m->10m", "side": 1},
            {"entry_close_ts": t_same, "exit_close_ts": t_same + 3600, "breakeven_close_ts": None, "symbol": "KQ.i@DCE.p", "pair": "30m->5m", "side": 1},
        ]
        combined, skipped = _combine_separate_slots_with_cap(
            [("P-H05", 2, mock_h05), ("P-G120", 1, mock_g120), ("Run48_Base", 0, mock_r48)],
            cap=4,
        )
        self.assertEqual(skipped, 1)
        self.assertEqual(
            [(x["strategy_id"], x["symbol"], x["pair"]) for x in combined],
            [
                ("Run48_Base", "KQ.i@DCE.p", "30m->5m"),
                ("Run48_Base", "KQ.i@DCE.p", "60m->10m"),
                ("P-G120", "KQ.i@DCE.jm", "Single:120m"),
                ("P-G120", "KQ.i@SHFE.sn", "Single:120m"),
            ],
        )

    def test_run103_cross_pair_k1_and_append_only_archive(self) -> None:
        """Verify Run 103 fixes: positions.json enforces per-symbol K=1 across all 5 pairs (matching Run48_Base 100%)
        and shadow forward archives persist >=11-09 trades append-only."""
        from e08_backtest import core_v1 as core
        from shadow_strategy_ledger import FORWARD_FREEZE_TS, _sync_forward_archive

        state_dir = PROJECT_ROOT / "live_monitor" / "state"
        pos = json.loads((state_dir / "positions.json").read_text(encoding="utf-8"))
        all_p = pos.get("open_positions", []) + pos.get("closed_positions", [])
        cands = [
            {
                **x,
                "sym": x["symbol"],
                "pair": x["branch_cn"],
                "micro_tf": x["timeframe"],
                "sector": core.get_symbol_sector(x["symbol"]),
                "exit_close_ts": int(x["exit_close_ts"]) + (86400 * 365 if x.get("status") == "OPEN" else 0),
            }
            for x in all_p
        ]
        acc, _ = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
        self.assertEqual(len(acc), len(all_p), "positions.json must have 0 extra trades under per-symbol K=1 across pairs")

        shadow = json.loads((state_dir / "shadow_strategy_ledgers.json").read_text(encoding="utf-8"))
        r48_fwd = (
            shadow["standalone_strategies"]["forward_since_2026_11_09"]["Run48_Base"]["open_positions"]
            + shadow["standalone_strategies"]["forward_since_2026_11_09"]["Run48_Base"]["closed_positions"]
        )
        live_fwd = [x for x in all_p if int(x["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        keys_live = sorted((x["symbol"], x["branch_cn"], int(x["entry_close_ts"]), x["direction"]) for x in live_fwd)
        keys_r48 = sorted((x["symbol"], x["pair"], int(x["entry_close_ts"]), x["direction"]) for x in r48_fwd)
        self.assertEqual(keys_live, keys_r48, "Forward live positions must match shadow Run48_Base 100%")

        self.assertTrue((state_dir / "shadow_forward_archive.json").is_file())
        self.assertTrue((state_dir / "shadow_exit_forward_archive.json").is_file())

        # Simulate left-edge slide-off in a temp state_dir: archived trade before min_scanned_ts must be restored
        with tempfile.TemporaryDirectory() as tmp:
            t_dir = Path(tmp)
            fake_trade = {
                "signal_id": "KQ.i@INE.sc_Single:10m_1794200000_-1",
                "symbol": "KQ.i@INE.sc",
                "sym": "KQ.i@INE.sc",
                "micro_tf": "10m",
                "signal_time": FORWARD_FREEZE_TS + 600,
                "entry_close_ts": FORWARD_FREEZE_TS + 1200,
                "exit_close_ts": FORWARD_FREEZE_TS + 3600,
                "ret_r": 1.5,
                "net_1t_r": 1.4,
                "net_2t_r": 1.3,
                "still_open": False,
                "status": "CLOSED",
            }
            smap_x0 = {"P-G10m": [fake_trade]}
            smap_xch3 = {"P-G10m": [fake_trade]}
            _sync_forward_archive(t_dir, smap_x0, smap_xch3, {("KQ.i@INE.sc", "10m"): FORWARD_FREEZE_TS}, FORWARD_FREEZE_TS + 10000)
            # Now simulate a future cycle where min_scanned_ts has moved past fake_trade's signal_time
            smap_x0_later: dict[str, list] = {"P-G10m": []}
            smap_xch3_later: dict[str, list] = {"P-G10m": []}
            _sync_forward_archive(
                t_dir,
                smap_x0_later,
                smap_xch3_later,
                {("KQ.i@INE.sc", "10m"): FORWARD_FREEZE_TS + 5000},
                FORWARD_FREEZE_TS + 10000,
            )
            self.assertEqual(len(smap_x0_later["P-G10m"]), 1)
            self.assertEqual(smap_x0_later["P-G10m"][0]["signal_id"], fake_trade["signal_id"])

    def test_zc510_wait3r_and_biga2_parity_and_causality(self) -> None:
        """Verify X-CH3_Wait3R (no StepBE at +1.4R/+2R, causal >=3R 3-ATR chandelier, 48-bar timeout) and BigA2 subset invariant."""
        from e08_backtest import core_v1 as core
        from shadow_exit_ledger import simulate_shadow_exit
        from shadow_strategy_ledger import _prepare_micro_lego_ctx, _scan_zc510_curv_live

        # 1. Synthetic causal Wait3R test:
        # Bar 0 (entry): close=100, risk=2 (1R=2, sl_p=98.5 -> tight stop_dist=1.5 < risk=2.0 preserved for Wait3R)
        # Bar 1: high=104.5 (+2.25R -> StepBE would lock +0.3 at 100.3; Wait3R stays at 98.5)
        # Bar 2: open=101.0, low=99.8, close=101.0 -> retraces past +0.15R BE, must NOT stop Wait3R (low 99.8 > 98.5)
        # Bar 3: high=107.0 (+3.5R, ATR=1.0 -> cand_sl=107-3=104), low=102.0 -> must NOT exit on Bar 3 intrabar!
        # Bar 4: open=104.5, low=103.5, close=104.2 -> hits strict causal Wait3R stop at 104.0 -> sl_normal
        syn_bars = [
            {"time": 1000, "source_time": "t0", "open": 99.5, "high": 100.2, "low": 99.0, "close": 100.0},
            {"time": 1600, "source_time": "t1", "open": 100.0, "high": 104.5, "low": 100.0, "close": 102.0},
            {"time": 2200, "source_time": "t2", "open": 101.0, "high": 101.5, "low": 99.8, "close": 101.0},
            {"time": 2800, "source_time": "t3", "open": 101.0, "high": 107.0, "low": 102.0, "close": 105.0},
            {"time": 3400, "source_time": "t4", "open": 104.5, "high": 105.0, "low": 103.5, "close": 104.2},
        ]
        n_syn = len(syn_bars)
        prep_syn = {
            "O": [b["open"] for b in syn_bars],
            "H": [b["high"] for b in syn_bars],
            "L": [b["low"] for b in syn_bars],
            "C": [b["close"] for b in syn_bars],
            "M": {3: [100.0] * n_syn, 5: [100.0] * n_syn, 10: [100.0] * n_syn, 20: [100.0] * n_syn},
            "A": [1.0] * n_syn,
            "valid": [True] * n_syn,
            "n": n_syn,
        }
        strict_ts = [1900, 2500, 3100, 3700, 4300]
        tr_syn = {
            "sym": "SYN",
            "side": 1,
            "entry_idx": 0,
            "entry_p": 100.0,
            "sl_p": 98.5,
            "risk": 2.0,
            "tick_size": 0.1,
            "micro_tf": "10m",
            "macro_tf": "10m",
            "pair": "ZC510All:10m",
            "_atr_eff": [1.0] * n_syn,
            "_strict_close_ts": strict_ts,
        }
        res_w3 = simulate_shadow_exit(tr_syn, "X-CH3_Wait3R", prep_syn, syn_bars, prep_syn, list(range(n_syn)), enable_live_tail=False)
        res_sb = simulate_shadow_exit(tr_syn, "X-CH3_StepBE", prep_syn, syn_bars, prep_syn, list(range(n_syn)), enable_live_tail=False)
        self.assertEqual(res_sb["exit_idx"], 2, "StepBE stops on bar 2 retrace after +2.25R")
        self.assertEqual(res_w3["exit_idx"], 4, "Wait3R ignores StepBE and waits until causal >=3R chandelier on bar 4")
        self.assertEqual(res_w3["exit_reason"], "sl_normal")
        self.assertAlmostEqual(res_w3["exit_price"], 104.0, places=4)
        self.assertEqual(res_w3["entry_close_ts"], 1900)
        self.assertEqual(res_w3["exit_close_ts"], 4300)
        self.assertEqual(res_w3["breakeven_close_ts"], 3700)

        # 2. Tight stop_dist < 0.5*ATR preserved for Wait3R, and 48-bar stagnant exit works
        stag_bars = [{"time": 1000 + i * 600, "source_time": f"s{i}", "open": 100.0, "high": 100.5, "low": 99.6, "close": 100.0} for i in range(52)]
        n_st = len(stag_bars)
        prep_st = {
            "O": [100.0] * n_st,
            "H": [100.5] * n_st,
            "L": [99.6] * n_st,
            "C": [100.0] * n_st,
            "M": {3: [100.0] * n_st, 5: [100.0] * n_st, 10: [100.0] * n_st, 20: [100.0] * n_st},
            "A": [4.0] * n_st,
            "valid": [True] * n_st,
            "n": n_st,
        }
        tr_stag = {**tr_syn, "sl_p": 99.7, "_atr_eff": [4.0] * n_st, "_strict_close_ts": None}
        res_stag = simulate_shadow_exit(tr_stag, "X-CH3_Wait3R", prep_st, stag_bars, prep_st, list(range(n_st)), enable_live_tail=False)
        self.assertEqual(res_stag["exit_idx"], 1, "Tight sl_p=99.7 < 0.5*ATR triggers at bar 1 low=99.6")
        tr_stag2 = {**tr_syn, "sl_p": 98.0, "_atr_eff": [4.0] * n_st, "_strict_close_ts": None}
        res_stag2 = simulate_shadow_exit(tr_stag2, "X-CH3_Wait3R", prep_st, stag_bars, prep_st, list(range(n_st)), enable_live_tail=False)
        self.assertEqual(res_stag2["exit_reason"], "stagnant_no2r_48")
        self.assertEqual(res_stag2["exit_idx"], 48)

        # 3. BigA2 invariant on real data (10m untouched; 60m drops ONLY WithRiver & wave_ord>=2)
        sym = "KQ.i@SHFE.br"
        tick = core.get_symbol_tick(sym)
        sec = core.get_symbol_sector(sym)
        for tf_chk in ("10m", "60m"):
            ds = data_adapter.bars(PROJECT_ROOT, sym, tf_chk, limit=1200, contract_id=f"tianqin:{sym}", copy_result=False)
            bars = normalize_completed_bars(ds.get("bars", []), max_bars=1200)
            ctx = _prepare_micro_lego_ctx(bars, tick)
            s_all = _scan_zc510_curv_live(ctx, tf_chk, sym, "丁二烯橡胶", sec, min_sig_idx=65, use_big_a2=False)
            s_a2 = _scan_zc510_curv_live(ctx, tf_chk, sym, "丁二烯橡胶", sec, min_sig_idx=65, use_big_a2=True)
            k_all = {(x["entry_idx"], x["side"]): x for x in s_all}
            k_a2 = {(x["entry_idx"], x["side"]): x for x in s_a2}
            self.assertTrue(set(k_a2.keys()).issubset(set(k_all.keys())))
            dropped = [k_all[k] for k in sorted(set(k_all.keys()) - set(k_a2.keys()))]
            if tf_chk == "10m":
                self.assertEqual(dropped, [])
            else:
                for d_sig in dropped:
                    self.assertEqual(d_sig["river_state"], "all_aligned_with_river")
                    self.assertGreaterEqual(int(d_sig["wave_ord"]), 2)
            for k, sig_v in k_all.items():
                self.assertNotEqual(sig_v["river_state"], "counter_river_headwind")
                should_drop = (tf_chk == "60m") and (sig_v["river_state"] == "all_aligned_with_river") and (int(sig_v["wave_ord"]) >= 2)
                self.assertEqual(k not in k_a2, should_drop)


if __name__ == "__main__":
    unittest.main()
