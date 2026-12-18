"""Pure-stdlib offline 17/17 contract + 14 out-of-bounds sentinels + ADV-EV30-01 / ADV-01C-RT-01 /
ADV-CP1-GEM-01 test suite for `LC5-EVO-D1.2 / CP-2 / 02a / EV02` (`core_v2`).

Runs 100% offline under `/usr/bin/python3 -B` in any empty unpacked directory (ZERO third-party
packages, ZERO `market-data/` access, ZERO legacy `e08_backtest/quant_lib/data_adapter/live_monitor`
imports, ZERO `socket/urllib/http/requests` in parent `sys.modules`).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from typing import Any, Dict, List

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from core_v2 import (  # noqa: E402
    CORE_VERSION,
    D10_INSTRUMENTS,
    D_ALLOWED_10,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    TF_SECONDS,
    CoreV2GuardError,
    InputManifestGuard,
    SymbolRiskBook,
    audit_python_sources_ast,
    audit_sys_modules,
    bar_available_ts,
    bar_close_ts,
    build_core_manifest,
    build_macro_to_micro_map,
    check_minimal_3param_5ma,
    check_touch_ma_bounded,
    check_true_turn_sync,
    compute_r_metrics,
    configure_runtime_auditor,
    filter_portfolio_mode,
    filter_risk_budget_portfolio,
    generate_d3_minimal_combo_signals,
    get_symbol_multiplier,
    get_symbol_tick,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_raw_parquet_columns,
    infer_tf_label,
    infer_tf_label_core_v1_naive,
    prepare_series,
    render_markdown_report,
    run_same_env_random_baseline,
    run_self_check_a_no_stop_symmetry,
    run_self_check_b_shuffled_returns_zero_mean,
    run_true_flip_baseline,
    shift_trades_to_bar_close,
    signed_dist_ma,
    simulate_exit_x2,
    verify_report_numbers_in_json,
)
from spec_reference import ref_evaluate_pair_end_to_end, ref_prepare_series  # noqa: E402
from synthetic_fixtures import (  # noqa: E402
    build_synthetic_dual_branch_series,
    build_synthetic_martingale_series,
    build_synthetic_overnight_240m_bars,
    build_synthetic_session_240m_60m_bars,
    run_14_synthetic_sentinels,
)


class TestEV02CoreV2OfflineSuite(unittest.TestCase):
    """Full 17/17 contract + 14 sentinels + governance/isolation checks (pure Python >= 3.9 stdlib)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ds_macro, cls.ds_micro = build_synthetic_dual_branch_series(n_macro=900, ratio=4, seed=101)
        cls.exec_macro, cls.mp, cls.t_closed_map = build_macro_to_micro_map(
            cls.ds_macro, cls.ds_micro, "240m", enable_live_tail=False, micro_tf="60m"
        )
        cls.prep_macro = prepare_series(cls.exec_macro, include_long_mas=True)
        cls.prep_micro = prepare_series(cls.ds_micro, include_long_mas=True)
        cls.sym = "KQ.i@CZCE.OI"
        cls.tick = get_symbol_tick(cls.sym)

    def test_00_sentinels_14_and_child_audithook(self) -> None:
        """All 14 out-of-bounds sentinels pass, including live audithook blocking in child subprocesses."""
        tmp_dir = tempfile.mkdtemp(prefix="ev02_ut_trace_")
        trace_file = os.path.join(tmp_dir, "trace.jsonl")
        try:
            res = run_14_synthetic_sentinels(src_dir=SRC_DIR, trace_path=trace_file)
            self.assertGreaterEqual(res["n_sentinels"], 14)
            self.assertTrue(res["all_passed"], json.dumps(res, indent=2))
            with open(trace_file, "r", encoding="utf-8") as f:
                evts = [json.loads(ln) for ln in f if ln.strip()]
            self.assertTrue(any(e["event"] == "subprocess.Popen" and e["role"] == "parent" for e in evts))
            self.assertTrue(any(e["event"] == "socket.connect" and e["blocked"] and e["role"] == "sentinel_child_net" for e in evts))
            self.assertTrue(any(e["event"] == "open" and e["blocked"] and e["role"] == "sentinel_child_open" for e in evts))
            self.assertTrue(any(e["event"] == "os.listdir" and e["blocked"] and e["role"] == "sentinel_child_listdir" for e in evts))
            # Verify zero host personal path leaks in trace
            with open(trace_file, "r", encoding="utf-8") as f_raw:
                raw_txt = f_raw.read()
            self.assertNotIn("/" + "Users" + "/", raw_txt)
            self.assertNotIn("/" + "home" + "/", raw_txt)
        finally:
            configure_runtime_auditor(enabled=False)
            shutil.rmtree(tmp_dir)

    def test_01_no_lookahead_truncation_invariance_and_negative_mutation(self) -> None:
        """Test 01: Truncating bars at `t < 1704067200` leaves indicators, signals, exits, and S3 account 100% identical; 1-bar shift fails."""
        full_sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick,
        )
        self.assertGreater(len(full_sigs), 5)
        full_sims = [simulate_exit_x2(s, self.prep_micro, self.ds_micro) for s in full_sigs]
        full_acc, _ = filter_risk_budget_portfolio(full_sims, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")

        # Test multiple truncation cutoffs + anchored entry & exit truncation
        cut_indices = [len(self.ds_micro) // 3, len(self.ds_micro) // 2, (3 * len(self.ds_micro)) // 4]
        for ci in cut_indices:
            t_cut = bar_close_ts(self.ds_micro[ci], "60m")
            sub_M = [b for b in self.ds_macro if bar_close_ts(b, "240m") <= t_cut]
            sub_m = [b for b in self.ds_micro if bar_close_ts(b, "60m") <= t_cut]
            eM, mp2, _ = build_macro_to_micro_map(sub_M, sub_m, "240m", enable_live_tail=True, micro_tf="60m")
            pM2 = prepare_series(eM, include_long_mas=True)
            pm2 = prepare_series(sub_m, include_long_mas=True)
            # Indicators bit-for-bit invariant
            for k in range(len(sub_m)):
                self.assertEqual(pm2["A"][k], self.prep_micro["A"][k])
                for p in (3, 5, 10, 20, 35, 60, 120, 168, 300):
                    self.assertEqual(pm2["M"][p][k], self.prep_micro["M"][p][k])
            sigs2, _ = generate_d3_minimal_combo_signals(pM2, pm2, eM, sub_m, mp2, "240m", "60m", symbol=self.sym, tick_size=self.tick)
            sims2 = [simulate_exit_x2(s, pm2, sub_m) for s in sigs2]
            f_key = {(x["entry_ts"], x["side"]): x for x in full_sims if x["entry_close_ts"] <= t_cut}
            t_key = {(x["entry_ts"], x["side"]): x for x in sims2 if x["entry_close_ts"] <= t_cut}
            self.assertEqual(set(f_key.keys()), set(t_key.keys()))
            for k in f_key:
                for fld in ("entry_p", "risk", "branch", "river_state"):
                    self.assertEqual(f_key[k][fld], t_key[k][fld])
                if f_key[k]["exit_close_ts"] <= t_cut:
                    for efld in ("exit_ts", "exit_reason", "ret_r"):
                        self.assertEqual(f_key[k][efld], t_key[k][efld])
            acc2, _ = filter_risk_budget_portfolio(sims2, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
            self.assertEqual(
                [(x["entry_ts"], x["side"]) for x in full_acc if x["entry_close_ts"] <= t_cut],
                [(x["entry_ts"], x["side"]) for x in acc2 if x["entry_close_ts"] <= t_cut],
            )

        # Negative mutation: 1-bar lookahead shift (micro sees unclosed macro bar T+1) MUST diverge
        shifted_mp = {k: self.mp.get(k - 1, []) for k in self.mp}
        s_bad, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, shifted_mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick,
        )
        self.assertNotEqual(
            [(x["entry_ts"], x["side"], x["T_closed"]) for x in full_sigs],
            [(x["entry_ts"], x["side"], x["T_closed"]) for x in s_bad],
        )

    def test_02_session_240m_inference_and_causal_alignment_adv_01c_rt_01(self) -> None:
        """Test 02: Fixes core_v1 `'585m'` defect on equal-trading-min 240m bars (with & without metadata),
        handles overnight 240m, and enforces ADV-01C-RT-01 `parent_available_ts <= micro_close_ts`.
        """
        ds_240, ds_60 = build_synthetic_session_240m_60m_bars(n_days=40)
        # Reproduce core_v1 naive defect quantitatively
        self.assertEqual(infer_tf_label_core_v1_naive(ds_240), "585m")
        # core_v2 fixes it BOTH with metadata AND with metadata stripped (timestamp-only)
        self.assertEqual(infer_tf_label(ds_240), "240m")
        self.assertEqual(infer_tf_label(ds_60), "60m")
        ds_240_nometa = [{"time": b["time"], "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"]} for b in ds_240]
        self.assertEqual(infer_tf_label(ds_240_nometa), "240m")
        # Also verify synthetic overnight 240m
        ds_ov = build_synthetic_overnight_240m_bars(n_days=30)
        self.assertEqual(infer_tf_label(ds_ov), "240m")
        # Verify causal macro->micro alignment on equal-trading-minute bars
        exec_M, mp, tc_map = build_macro_to_micro_map(ds_240, ds_60, "240m", enable_live_tail=False, micro_tf="60m")
        for idx_m, t_c in tc_map.items():
            if t_c < 0:
                continue
            m_open = int(ds_60[idx_m]["time"])
            m_close = bar_close_ts(ds_60[idx_m], "60m")
            p_close = bar_close_ts(exec_M[t_c], "240m")
            p_avail = bar_available_ts(exec_M[t_c], "240m")
            self.assertLessEqual(p_close, m_open)
            self.assertLessEqual(p_close, m_close)
            self.assertLessEqual(p_avail, m_close)

        # ADV-01C-RT-01 negative/late-publication test: delay Bar A (T=4, 21:00->11:15) available_ts by +4h (to 15:15)
        # so the 11:15->14:15 & 14:15->15:00 micro bars MUST step back to T=3!
        ds_240_late = [dict(b) for b in ds_240]
        ds_240_late[4]["available_ts"] = ds_240_late[4]["close_ts"] + 4 * 3600
        _, _, tc_late = build_macro_to_micro_map(ds_240_late, ds_60, "240m", enable_live_tail=False, micro_tf="60m")
        intercepted = 0
        for idx_m, t_norm in tc_map.items():
            if t_norm == 4:
                m_close = bar_close_ts(ds_60[idx_m], "60m")
                if m_close < ds_240_late[4]["available_ts"]:
                    self.assertEqual(tc_late[idx_m], 3)
                    self.assertLessEqual(bar_available_ts(ds_240_late[tc_late[idx_m]], "240m"), m_close)
                    intercepted += 1
        self.assertGreater(intercepted, 0)

    def test_03_mixed_timeframe_sorting_by_bar_close_timestamp(self) -> None:
        """Test 03: Mixed TF signals sort by close_ts, not open_ts (`< 1704067200`)."""
        t_0900 = 1690000000  # 2023-07-22 (< 1704067200)
        tr_60m = {
            "sym": "KQ.i@CZCE.OI", "pair": "240m->60m", "micro_tf": "60m", "side": 1,
            "entry_idx": 10, "exit_idx": 20, "entry_ts": t_0900, "exit_ts": t_0900 + 36000,
            "breakeven_ts": t_0900 + 3600, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05,
        }
        tr_15m = {
            "sym": "KQ.i@CZCE.OI", "pair": "60m->15m", "micro_tf": "15m", "side": 1,
            "entry_idx": 42, "exit_idx": 80, "entry_ts": t_0900 + 1800, "exit_ts": t_0900 + 36000,
            "breakeven_ts": None, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05,
        }
        s60 = shift_trades_to_bar_close([tr_60m], "60m")[0]
        s15 = shift_trades_to_bar_close([tr_15m], "15m")[0]
        self.assertLess(s15["entry_close_ts"], s60["entry_close_ts"])
        acc, _ = filter_risk_budget_portfolio([s60, s15], scheme="A0_K1_1R")
        self.assertEqual(len(acc), 1)
        self.assertEqual(acc[0]["pair"], "60m->15m")

    def test_04_touch_ma_bounded_and_long_short_mirror(self) -> None:
        """Test 04: Waterfall crashing MA35 rejected; exact long/short mirror."""
        self.assertTrue(check_touch_ma_bounded(106.0, 101.8, 104.5, 105.0, 104.0, 102.0, 100.0, 2.0, side=1))
        self.assertFalse(check_touch_ma_bounded(106.0, 97.0, 98.0, 105.0, 104.0, 102.0, 100.0, 2.0, side=1))
        self.assertFalse(check_touch_ma_bounded(106.0, 98.5, 100.5, 105.0, 104.0, 102.0, 100.0, 2.0, side=1))
        # Exact mirror around 200
        self.assertTrue(check_touch_ma_bounded(98.2, 94.0, 95.5, 95.0, 96.0, 98.0, 100.0, 2.0, side=-1))
        self.assertFalse(check_touch_ma_bounded(103.0, 94.0, 102.0, 95.0, 96.0, 98.0, 100.0, 2.0, side=-1))

    def test_05_signed_dist_ma_opposite_signs(self) -> None:
        """Test 05: Signed ATR distance has opposite signs for trend extension vs counter-trend break."""
        self.assertAlmostEqual(signed_dist_ma(105.0, 100.0, 2.0, side=1), 2.5)
        self.assertAlmostEqual(signed_dist_ma(95.0, 100.0, 2.0, side=1), -2.5)
        self.assertAlmostEqual(signed_dist_ma(95.0, 100.0, 2.0, side=-1), 2.5)
        self.assertAlmostEqual(signed_dist_ma(105.0, 100.0, 2.0, side=-1), -2.5)
        with self.assertRaises(ValueError):
            signed_dist_ma(105.0, 100.0, 0.0, side=1)

    def test_06_turn_sync_requires_all_four_elements(self) -> None:
        """Test 06: Missing any of the 4 turn_sync elements prevents trigger."""
        def mk(diffs: List[float]) -> List[float]:
            arr = [100.0]
            for d in diffs:
                arr.append(arr[-1] + d)
            return arr

        v3 = [1.0, 1.0, 1.0, 0.8, -0.2, 0.3, 0.6, 0.9]
        v5 = [0.8, 0.8, 0.8, 0.6, 0.1, 0.2, 0.4, 0.5]
        fl = [0.5] * 8
        M_ok = {3: mk(v3), 5: mk(v5), 10: mk(fl), 20: mk(fl)}
        self.assertTrue(check_true_turn_sync(M_ok, 8, side=1))
        self.assertFalse(check_true_turn_sync({**M_ok, 3: mk([-0.5, -0.5, -0.5, -0.2, -0.8, 0.3, 0.6, 0.9])}, 8, side=1))
        self.assertFalse(check_true_turn_sync({**M_ok, 3: mk([1.0, 1.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5])}, 8, side=1))
        self.assertFalse(check_true_turn_sync({**M_ok, 3: mk([1.0, 1.0, 1.0, 0.9, 0.85, 0.80, 0.75, -0.5])}, 8, side=1))
        self.assertFalse(check_true_turn_sync({3: mk(v3), 5: mk(fl), 10: mk(fl), 20: mk(fl)}, 8, side=1))

    def test_07_same_bar_breakeven_arm_and_intrabar_retrace(self) -> None:
        """Test 07: Same-bar +2R arming & retrace closes on same bar as `sl_intrabar_retrace` (+1.15R), L/S mirror."""
        prep_l = {
            "O": [100.0, 105.0, 95.0], "H": [101.0, 122.0, 96.0], "L": [99.0, 100.5, 85.0], "C": [100.0, 101.0, 88.0],
            "M": {3: [100.0, 101.0, 95.0], 5: [100.0, 102.0, 96.0], 10: [100.0, 101.0, 97.0], 20: [95.0, 95.0, 95.0], 35: [90.0, 90.0, 90.0]},
            "A": [5.0, 5.0, 5.0], "valid": [True, True, True], "times": [1690000000, 1690003600, 1690007200], "n": 3,
        }
        res_l = simulate_exit_x2({"side": 1, "entry_idx": 0, "entry_ts": 1690000000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}, prep_l, None)
        self.assertEqual(res_l["exit_idx"], 1)
        self.assertEqual(res_l["exit_reason"], "sl_intrabar_retrace")
        self.assertAlmostEqual(res_l["ret_r"], 1.15)
        # Mirror short around 200
        prep_s = {
            "O": [100.0, 95.0, 105.0], "H": [101.0, 99.5, 115.0], "L": [99.0, 78.0, 104.0], "C": [100.0, 99.0, 112.0],
            "M": {3: [100.0, 99.0, 105.0], 5: [100.0, 98.0, 104.0], 10: [100.0, 99.0, 103.0], 20: [105.0, 105.0, 105.0], 35: [110.0, 110.0, 110.0]},
            "A": [5.0, 5.0, 5.0], "valid": [True, True, True], "times": [1690000000, 1690003600, 1690007200], "n": 3,
        }
        res_s = simulate_exit_x2({"side": -1, "entry_idx": 0, "entry_ts": 1690000000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}, prep_s, None)
        self.assertEqual(res_s["exit_reason"], "sl_intrabar_retrace")
        self.assertAlmostEqual(res_s["ret_r"], 1.15)

    def test_08_gap_stop_fills_at_open_price(self) -> None:
        """Test 08: Gap past active_sl fills at bar open (`sl_gap`), not `sl_p`."""
        prep = {
            "O": [100.0, 84.0], "H": [101.0, 88.0], "L": [99.0, 82.0], "C": [100.0, 86.0],
            "M": {p: [100.0, 95.0] for p in (3, 5, 10, 20, 35)}, "A": [5.0, 5.0],
            "valid": [True, True], "times": [1690000000, 1690003600], "n": 2,
        }
        res = simulate_exit_x2({"side": 1, "entry_idx": 0, "entry_ts": 1690000000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}, prep, None)
        self.assertEqual(res["exit_reason"], "sl_gap")
        self.assertAlmostEqual(res["exit_p"], 84.0)
        self.assertAlmostEqual(res["ret_r"], -1.6)

    def test_09_per_symbol_real_d10_tick_and_multiplier(self) -> None:
        """Test 09: All 10 D10 real ticks & multipliers exact; unknown raises KeyError; T5 rejected."""
        exp_ticks = {
            "INE.sc": (0.1, 1000), "DCE.jm": (0.5, 60), "CZCE.OI": (1.0, 10), "CZCE.SA": (1.0, 20),
            "DCE.p": (2.0, 10), "SHFE.sp": (2.0, 10), "DCE.lh": (5.0, 16), "SHFE.ru": (5.0, 10),
            "SHFE.ni": (10.0, 1), "SHFE.sn": (10.0, 1),
        }
        self.assertEqual(len(D10_INSTRUMENTS), 10)
        for sym, (tk, mult) in exp_ticks.items():
            self.assertAlmostEqual(get_symbol_tick(f"KQ.i@{sym}"), tk)
            self.assertEqual(get_symbol_multiplier(sym), mult)
        self.assertAlmostEqual(get_symbol_tick("DCE.p2309"), 2.0)
        self.assertAlmostEqual(get_symbol_tick("CZCE.OI305"), 1.0)
        with self.assertRaises(KeyError):
            get_symbol_tick("KQ.i@UNKNOWN.xyz")
        with self.assertRaises(KeyError):
            get_symbol_tick("KQ.i@CFFEX.IM")
        with self.assertRaises(CoreV2GuardError):
            guard_d10_symbol("CFFEX.IM")

    def test_10_branch_isolation_strict_min3_5ma_bounds_and_loose_mutation(self) -> None:
        """Test 10: Both `Min3_5MA` (1.2 < dist_m20 <= 1.75) and `L0_Base` (-0.3 <= dist_m20 <= 1.2)
        have >0 signals with 0 overlap; loosening strict_deep_fan=False leaks dist_m20 <= 1.2!
        """
        sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick, strict_min3_deep_fan=True,
        )
        min3 = [s for s in sigs if s["branch"] == "Min3_5MA"]
        l0 = [s for s in sigs if s["branch"] == "L0_Base"]
        self.assertGreater(len(min3), 0, "Synthetic fixture must fire >0 Min3_5MA signals")
        self.assertGreater(len(l0), 0, "Synthetic fixture must fire >0 L0_Base signals")
        for s in min3:
            self.assertGreater(s["dist_m20"], 1.2)
            self.assertLessEqual(s["dist_m20"], 1.75)
        for s in l0:
            self.assertGreaterEqual(s["dist_m20"], -0.3)
            self.assertLessEqual(s["dist_m20"], 1.2)
        # 0 overlap in entry_idx
        self.assertEqual(len({s["entry_idx"] for s in min3} & {s["entry_idx"] for s in l0}), 0)

        # Negative mutation (end-to-end): loosening strict_min3_deep_fan=False leaks dist_m20 <= 1.2 into Min3_5MA!
        sigs_loose, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick, strict_min3_deep_fan=False,
        )
        leaked_min3 = [s for s in sigs_loose if s["branch"] == "Min3_5MA" and s["dist_m20"] <= 1.2]
        self.assertGreater(len(leaked_min3), 0, "Loose threshold mutation must leak <=1.2 ATR into Min3_5MA")

        # Also direct operator negative mutation
        m_syn = {
            3: [100.0] * 45 + [100.0, 100.0, 100.0, 100.1, 101.6],
            5: [100.0] * 45 + [100.0, 100.0, 100.0, 100.1, 101.4],
            10: [100.0] * 45 + [100.1, 100.1, 100.1, 100.1, 100.8],
            20: [99.0] * 45 + [99.0, 99.1, 99.2, 99.3, 100.0],
            35: [97.0] * 45 + [97.0, 97.0, 97.0, 97.0, 97.0],
        }
        c_syn = [100.0] * 45 + [100.0, 100.1, 100.2, 100.3, 101.6]
        o_syn = [99.5] * 45 + [99.5, 99.6, 99.7, 99.8, 100.2]
        a_syn = [2.0] * 50  # dist_m20 = (101.6 - 100.0) / 2.0 = 0.80 <= 1.2
        self.assertFalse(check_minimal_3param_5ma(m_syn, c_syn, o_syn, a_syn, 49, side=1, strict_deep_fan=True))
        self.assertTrue(check_minimal_3param_5ma(m_syn, c_syn, o_syn, a_syn, 49, side=1, strict_deep_fan=False))

    def test_11_true_flip_same_bar_same_price_opposite_side(self) -> None:
        """Test 11: True flip enters at exact same bar & price with side = -side."""
        sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick,
        )
        flp = run_true_flip_baseline(sigs, self.prep_micro, self.ds_micro, tick_size=self.tick)
        self.assertEqual(len(flp["raw_flipped_sims"]), len(sigs))
        for orig, f_tr in zip(sigs, flp["raw_flipped_sims"]):
            self.assertEqual(f_tr["entry_idx"], orig["entry_idx"])
            self.assertEqual(f_tr["entry_p"], orig["entry_p"])
            self.assertEqual(f_tr["side"], -orig["side"])

    def test_12_unbiased_random_baseline_shuffle_before_cooldown(self) -> None:
        """Test 12: Same env_pool, exact target_n, cooldown >= 6, deterministic repeatability."""
        sigs, env_pool = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick,
        )
        sims = [simulate_exit_x2(t, self.prep_micro, self.ds_micro) for t in sigs]
        acc = filter_portfolio_mode(sims, "Safe_Pyramiding")
        m = compute_r_metrics(acc)
        target_n = min(m["n"], max(1, len(env_pool) // 12))
        env_set = {(int(i), int(s)) for i, s in env_pool}
        r1 = run_same_env_random_baseline(
            env_pool, self.prep_micro, self.ds_micro, target_n, m["sumR"], m["avgR"],
            n_seeds=12, tick_size=self.tick, base_seed=1000,
        )
        r2 = run_same_env_random_baseline(
            env_pool, self.prep_micro, self.ds_micro, target_n, m["sumR"], m["avgR"],
            n_seeds=12, tick_size=self.tick, base_seed=1000,
        )
        self.assertEqual(r1, r2)
        for sr in r1["seed_results"]:
            self.assertEqual(sr["picked_n"], target_n)
            picked = sr["picked_entries"]
            for idx_m, sd in picked:
                self.assertIn((int(idx_m), int(sd)), env_set)
            for k in range(1, len(picked)):
                self.assertGreaterEqual(int(picked[k][0]) - int(picked[k - 1][0]), 6)

    def test_13_self_check_a_no_stop_long_plus_short_zero(self) -> None:
        """Test 13: Self-Check A no_stop symmetry |L + S| < 1e-12."""
        res_a = run_self_check_a_no_stop_symmetry(self.prep_micro, self.ds_micro, tick_size=self.tick)
        self.assertTrue(res_a["passed"])
        self.assertLess(res_a["max_abs_long_plus_short_r"], 1e-12)

    def test_14_self_check_b_shuffled_martingale_32seeds_tight_tolerance(self) -> None:
        """Test 14: Synthetic martingale (n_seeds=32) passes |mean_nostop_r|<=1e-12, |mean_x2_r|<=0.05, |z_x2|<=2.5;
        positive-drift negative mutation MUST fail!
        """
        ds_mM, ds_mm = build_synthetic_martingale_series(n_micro=2400, ratio=4, seed=202301)
        res_b = run_self_check_b_shuffled_returns_zero_mean(
            ds_mM, ds_mm, None, "240m", "60m", tick_size=1.0, n_seeds=32, base_seed=5000,
            tol_x2=0.05, tol_z=2.5, tol_nostop=1e-12,
        )
        self.assertTrue(res_b["passed"], json.dumps(res_b))
        self.assertLessEqual(abs(res_b["mean_nostop_r"]), 1e-12)
        self.assertLessEqual(abs(res_b["mean_x2_r"]), 0.05)
        self.assertLessEqual(abs(res_b["z_x2"]), 2.5)

        # Negative mutation: positive drift (+0.15 ATR/bar) MUST fail!
        res_drift = run_self_check_b_shuffled_returns_zero_mean(
            ds_mM, ds_mm, None, "240m", "60m", tick_size=1.0, n_seeds=6, base_seed=5000,
            tol_x2=0.05, tol_z=2.5, tol_nostop=1e-12, drift_atr_per_bar=0.15,
        )
        self.assertFalse(res_drift["passed"])
        self.assertGreater(res_drift["mean_x2_r"], 0.15)

    def test_15_shared_account_dedup_max_total_r_and_adv_ev30_01(self) -> None:
        """Test 15: D10-only `< 1704067200` cross-TF dedup + max_total_r + ADV-EV30-01 independent symbol release."""
        t_close = 1695003600  # 2023-09-18 (< 1704067200)
        cands = [
            {
                "sym": "KQ.i@DCE.p", "pair": "240m->60m", "micro_tf": "60m", "side": 1,
                "entry_idx": 10, "exit_idx": 30, "entry_ts": t_close - 3600, "exit_ts": t_close + 36000,
                "entry_close_ts": t_close, "exit_close_ts": t_close + 36000, "breakeven_close_ts": None,
                "ret_r": 1.5, "stop_ticks": 25.0, "cost_1t_r": 0.04,
            },
            {
                "sym": "KQ.i@DCE.p", "pair": "60m->15m", "micro_tf": "15m", "side": 1,
                "entry_idx": 40, "exit_idx": 90, "entry_ts": t_close - 900, "exit_ts": t_close + 36000,
                "entry_close_ts": t_close, "exit_close_ts": t_close + 36000, "breakeven_close_ts": None,
                "ret_r": 0.8, "stop_ticks": 20.0, "cost_1t_r": 0.05,
            },
        ]
        for idx_s, sym_code in enumerate(("KQ.i@CZCE.OI", "KQ.i@DCE.jm", "KQ.i@SHFE.ru", "KQ.i@INE.sc")):
            cands.append({
                "sym": sym_code, "pair": "240m->60m", "micro_tf": "60m", "side": 1,
                "entry_idx": 10 + idx_s, "exit_idx": 30 + idx_s, "entry_ts": t_close - 3600,
                "exit_ts": t_close + 36000, "entry_close_ts": t_close, "exit_close_ts": t_close + 36000,
                "breakeven_close_ts": None, "ret_r": 1.0, "stop_ticks": 25.0, "cost_1t_r": 0.04,
            })
        accepted, heat = filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", max_total_r=3.0)
        dce_p_trades = [t for t in accepted if t["sym"] == "KQ.i@DCE.p"]
        self.assertEqual(len(dce_p_trades), 1)
        self.assertEqual(dce_p_trades[0]["pair"], "240m->60m")
        self.assertLessEqual(heat["peak_port_unbe_r"], 3.0)
        self.assertEqual(len(accepted), 3)

        # ADV-EV30-01 explicit test: closing Symbol A while Symbol B remains open MUST release Symbol A immediately!
        book = SymbolRiskBook()
        pos_a = {"sym": "CZCE.OI", "weight_r": 1.0, "exit_close_ts": t_close + 7200}
        pos_b = {"sym": "DCE.p", "weight_r": 1.0, "exit_close_ts": t_close + 36000}
        book.open_position(pos_a)
        book.open_position(pos_b)
        self.assertEqual(book.held_symbols, {"CZCE.OI", "DCE.p"})
        released = book.close_position(pos_a, at_ts=t_close + 7200)
        self.assertTrue(released)
        self.assertNotIn("CZCE.OI", book.held_symbols)
        self.assertIn("DCE.p", book.held_symbols)
        self.assertGreater(book.total_open_r, 0.5)

    def test_16_independent_spec_reference_trade_for_trade_parity(self) -> None:
        """Test 16: Independent specification reference matches core_v2 100% trade-for-trade (zero live_monitor)."""
        sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro, self.prep_micro, self.exec_macro, self.ds_micro, self.mp,
            "240m", "60m", symbol=self.sym, tick_size=self.tick,
            exclude_counter_river=True, small_min_stop_ticks=14.0,
        )
        sims = [simulate_exit_x2(t, self.prep_micro, self.ds_micro, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner") for t in sigs]
        acc_v2 = filter_portfolio_mode(sims, "Safe_Pyramiding")
        acc_ref = ref_evaluate_pair_end_to_end(
            self.exec_macro, self.ds_micro, "240m", "60m",
            tick_size=self.tick, exclude_counter_river=True, small_min_stop_ticks=14.0,
        )
        self.assertGreater(len(acc_v2), 0)
        self.assertEqual(len(acc_v2), len(acc_ref))
        for c_tr, r_tr in zip(acc_v2, acc_ref):
            self.assertEqual(c_tr["entry_idx"], r_tr["entry_idx"])
            self.assertEqual(c_tr["exit_idx"], r_tr["exit_idx"])
            self.assertEqual(c_tr["side"], r_tr["side"])
            self.assertEqual(c_tr["exit_reason"], r_tr["exit_reason"])
            self.assertEqual(c_tr["branch"], r_tr["branch"])
            self.assertAlmostEqual(c_tr["ret_r"], r_tr["ret_r"], places=10)

    def test_17_report_numbers_ast_sys_modules_and_prepare_series_parity(self) -> None:
        """Test 17: AST & sys.modules 0 forbidden imports, prepare_series 100% parity with independent ref,
        report numbers 100% sourced from JSON & inline-backtick tamper caught!
        """
        # 1. AST audit of all src/core_v2/*.py
        core_v2_dir = os.path.join(SRC_DIR, "core_v2")
        py_files = [os.path.join(core_v2_dir, fn) for fn in sorted(os.listdir(core_v2_dir)) if fn.endswith(".py")]
        ast_res = audit_python_sources_ast(py_files)
        self.assertTrue(ast_res["passed"])
        self.assertEqual(ast_res["audited_count"], 9)

        # 2. sys.modules audit: 0 e08_backtest/quant_lib/data_adapter/live_monitor/socket/urllib/http/requests
        sm_res = audit_sys_modules("test_17_offline")
        self.assertTrue(sm_res["passed"])

        # 3. Independent prepare_series bit-for-bit parity (including gap_before & invalid bar resets)
        bars_with_gap = [dict(b) for b in self.ds_micro[:350]]
        bars_with_gap[80]["gap_before"] = True
        bars_with_gap[150]["is_complete"] = False
        p_v2 = prepare_series(bars_with_gap, include_long_mas=True)
        p_ref = ref_prepare_series(bars_with_gap)
        self.assertEqual(p_v2["valid"], p_ref["valid"])
        self.assertEqual(p_v2["resets"], p_ref["resets"])
        for i in range(len(bars_with_gap)):
            if p_ref["A"][i] is None:
                self.assertIsNone(p_v2["A"][i])
            else:
                self.assertAlmostEqual(p_v2["A"][i], p_ref["A"][i], places=10)
            for p in (3, 5, 10, 20, 35, 60, 120, 168, 300):
                if p_ref["M"][p][i] is None:
                    self.assertIsNone(p_v2["M"][p][i])
                else:
                    self.assertAlmostEqual(p_v2["M"][p][i], p_ref["M"][p][i], places=10)

        # 4. Manifest rejects cutoff=None & >=2024; accepts <1704067200; report numbers verified
        with self.assertRaises(CoreV2GuardError):
            build_core_manifest(None)
        with self.assertRaises(CoreV2GuardError):
            build_core_manifest("2026-11-09T15:00:00+08:00")
        sample_json: Dict[str, Any] = {
            "title": "Core V2 Qualification Report",
            "manifest": build_core_manifest("2023-12-31T23:59:59+08:00"),
            "account_summary": {
                "S3_K1_Stop14t_NoCRAll": {
                    "n": 420, "net2t_sum_r": 128.45, "net2t_avg_r": 0.306,
                    "cluster_se_net2": 0.062, "mtm_dd_net2": 14.20, "mtm_sharpe": 1.85, "equal_dd_net2t": 128.45,
                }
            },
            "by_pair": {
                "240m->60m": {
                    "strategy": {
                        "n": 115, "sumR": 45.20, "avgR": 0.393,
                        "net_1tick_sumR": 41.10, "net_1tick_avgR": 0.357,
                        "net_2tick_sumR": 37.00, "net_2tick_avgR": 0.322,
                    },
                    "flip": {"sumR": -28.40, "avgR": -0.247},
                    "random": {"p50_sumR": 4.10, "p50_avgR": 0.036, "z_avgR": 2.910},
                }
            },
        }
        self.assertEqual(sample_json["manifest"]["core_version"], CORE_VERSION)
        md = render_markdown_report(sample_json)
        ok, missing = verify_report_numbers_in_json(md, sample_json)
        self.assertTrue(ok, f"Unexpected missing numbers: {missing}")
        tampered = md + "\n- Tampered inline backtick metric: `+98765.43` (`-4321.09R`)\n"
        ok_bad, miss_bad = verify_report_numbers_in_json(tampered, sample_json)
        self.assertFalse(ok_bad)
        self.assertIn("+98765.43", miss_bad)
        self.assertIn("-4321.09", miss_bad)


if __name__ == "__main__":
    unittest.main()
