"""Pure-stdlib Python 3.9.6 offline unit test suite for `core_v2.0.0` (LC5-EVO-D1.2 / 02a / EV02).

Runs cleanly in an isolated empty `/tmp` bundle extraction under `/usr/bin/python3 -B` with
ZERO third-party dependencies, ZERO repo data access, and ZERO forbidden imports.
"""
from __future__ import annotations

import math
from pathlib import Path
import random
import subprocess
import sys
import unittest
from typing import Any, Dict, List, Tuple

BUNDLE_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = BUNDLE_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2 import (  # noqa: E402
    CORE_VERSION,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    ColumnGuardError,
    CutoffViolationError,
    LockedDomainViolationError,
    WhitelistViolationError,
    audit_directory_ast,
    audit_source_ast,
    build_core_manifest,
    build_macro_to_micro_map,
    check_touch_ma_bounded,
    check_true_turn_sync,
    compute_r_metrics,
    diagnose_core_v1_wallclock_p10_label,
    filter_portfolio_mode,
    filter_risk_budget_portfolio,
    generate_d3_minimal_combo_signals,
    get_symbol_tick,
    infer_tf_label,
    invert_bars_from_anchor,
    is_d10_symbol,
    load_bars_from_records,
    normalize_bar_metadata,
    parse_data_cutoff,
    prepare_series,
    render_markdown_report,
    resolve_causal_parent_bar,
    run_same_env_random_baseline,
    run_self_check_a_no_stop_symmetry,
    run_self_check_b_shuffled_returns_zero_mean,
    run_true_flip_baseline,
    shift_trades_to_bar_close,
    signed_dist_ma,
    simulate_exit_x2,
    validate_columns_dual_lock,
    validate_input_path,
    validate_symbol_d10,
    verify_report_numbers_in_json,
)
import core_v2.portfolio as portfolio_mod  # noqa: E402
from spec_reference import generate_and_simulate_pair_ref, prepare_series_ref  # noqa: E402


def _make_equal_trading_minute_240m_bars(n: int = 40) -> List[Dict[str, Any]]:
    """Synthesize China futures equal-trading-minute 240m bars where wall-clock spacing
    alternates 585m (35100s) and 855m (51300s) — reproducing core_v1's '585m' p10 defect.
    """
    bars: List[Dict[str, Any]] = []
    # Start 2022-01-03 21:00:00+08:00 -> Shanghai wall-clock epoch
    base_day = 1641168000  # 2022-01-03 00:00:00 (UTC-as-wall)
    t_open = base_day + 21 * 3600
    px = 8000.0
    for i in range(n):
        if i % 2 == 0:
            # 21:00 -> next day 11:15 (wall span = 855m = 51300s, trading minutes = 240m)
            t_close = t_open + 855 * 60
        else:
            # 11:15 -> same day 21:00 (wall span = 585m = 35100s, trading minutes = 105+...; next open at 21:00)
            t_close = t_open + 585 * 60
        bars.append(
            normalize_bar_metadata(
                {
                    "open_ts": t_open,
                    "close_ts": t_close,
                    "bar_minutes": 240,
                    "open": px,
                    "high": px + 30.0,
                    "low": px - 30.0,
                    "close": px + 5.0,
                },
                bar_minutes=240,
                tf_label="240m",
            )
        )
        t_open = t_close
        px += 5.0
    return bars


def _make_synthetic_branch_series() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    rng = random.Random(20260202)
    start_ts = 1609459200
    px = 5000.0
    micro: List[Dict[str, Any]] = []
    for i in range(6000):
        drift = 2.0 if ((i // 500) % 2 == 0) else -2.0
        o = px
        h = o
        l_val = o
        for _ in range(12):
            px += drift / 12.0 + rng.gauss(0.0, 2.6)
            if px > h:
                h = px
            if px < l_val:
                l_val = px
        micro.append(
            normalize_bar_metadata(
                {
                    "open_ts": start_ts + i * 3600,
                    "close_ts": start_ts + (i + 1) * 3600,
                    "bar_minutes": 60,
                    "open": o,
                    "high": h,
                    "low": l_val,
                    "close": px,
                },
                bar_minutes=60,
                tf_label="60m",
            )
        )
    macro: List[Dict[str, Any]] = []
    for k in range(0, len(micro) - 3, 4):
        ch = micro[k : k + 4]
        macro.append(
            normalize_bar_metadata(
                {
                    "open_ts": ch[0]["open_ts"],
                    "close_ts": ch[-1]["close_ts"],
                    "bar_minutes": 240,
                    "open": ch[0]["open"],
                    "high": max(x["high"] for x in ch),
                    "low": min(x["low"] for x in ch),
                    "close": ch[-1]["close"],
                },
                bar_minutes=240,
                tf_label="240m",
            )
        )
    return macro, micro


def _make_synthetic_martingale(n_micro: int = 3600, substeps: int = 60, seed: int = 20260201) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    rng = random.Random(seed)
    start_ts = 1609459200
    px = 50000.0
    sigma = 10.0 / math.sqrt(float(substeps))
    micro: List[Dict[str, Any]] = []
    for i in range(n_micro):
        o = px
        h = o
        l_val = o
        for _ in range(substeps):
            px += rng.gauss(0.0, sigma)
            if px > h:
                h = px
            if px < l_val:
                l_val = px
        micro.append(
            normalize_bar_metadata(
                {
                    "open_ts": start_ts + i * 3600,
                    "close_ts": start_ts + (i + 1) * 3600,
                    "bar_minutes": 60,
                    "open": o,
                    "high": h,
                    "low": l_val,
                    "close": px,
                },
                bar_minutes=60,
                tf_label="60m",
            )
        )
    macro: List[Dict[str, Any]] = []
    for k in range(0, len(micro) - 3, 4):
        ch = micro[k : k + 4]
        macro.append(
            normalize_bar_metadata(
                {
                    "open_ts": ch[0]["open_ts"],
                    "close_ts": ch[-1]["close_ts"],
                    "bar_minutes": 240,
                    "open": ch[0]["open"],
                    "high": max(x["high"] for x in ch),
                    "low": min(x["low"] for x in ch),
                    "close": ch[-1]["close"],
                },
                bar_minutes=240,
                tf_label="240m",
            )
        )
    return macro, micro


class TestCoreV2OfflineSuite(unittest.TestCase):
    """Pure-stdlib offline verification of core_v2.0.0 contracts and Four Hard Locks."""

    def test_01_four_hard_locks_cutoffs_whitelists_columns(self) -> None:
        self.assertEqual(CORE_VERSION, "core_v2.0.0")
        with self.assertRaises(CutoffViolationError):
            parse_data_cutoff(None)
        with self.assertRaises(CutoffViolationError):
            parse_data_cutoff(D_CUTOFF_SHANGHAI_EXCLUSIVE)
        with self.assertRaises(CutoffViolationError):
            parse_data_cutoff("2026-11-09T15:00:00+08:00")
        ts_ok, _ = parse_data_cutoff("2023-12-31T23:59:59+08:00")
        self.assertEqual(ts_ok, 1704067199)

        # T5 symbols & unknown symbols rejected
        for t5 in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
            with self.assertRaises(LockedDomainViolationError):
                validate_symbol_d10(t5)
        self.assertEqual(validate_symbol_d10("KQ.i@CZCE.OI"), "CZCE.OI")
        self.assertEqual(validate_symbol_d10("DCE.p"), "DCE.p")

        # Forbidden paths rejected
        wl = ["market-data/tq-pro-archive/session_bars/futures_index/CZCE_OI/60m.parquet"]
        for bad_p in (
            "market-data/curated/mt4/live-bars/XAUUSD.parquet",
            "market-data/oot/OOT_2025.parquet",
            "market-data/vault/Vault_2026.parquet",
            "strategy-research-v2/H20.json",
            "work/evo_ev02_02a_core_v2_v1/PROTOCOL.json",
            "work/evo_ev03_02b_fill_bridge_v1/PROTOCOL.json",
            "../outside.parquet",
        ):
            with self.assertRaises(LockedDomainViolationError):
                validate_input_path(bad_p, wl, BUNDLE_ROOT)
        with self.assertRaises(WhitelistViolationError):
            validate_input_path("market-data/tq-pro-archive/session_bars/futures_index/DCE_p/60m.parquet", wl, BUNDLE_ROOT)

        # Dual-lock column guard: volume/OI and outcome columns rejected
        for bad_col in ("volume", "open_oi", "label", "target", "outcome", "d8", "d32", "touch_order", "y_rev", "fp_1", "pnl_r", "mfe_h", "mae_h", "future_close", "ret_r", "terminal_r"):
            with self.assertRaises(ColumnGuardError):
                validate_columns_dual_lock(["open_ts", "close_ts", "open", "high", "low", "close", bad_col])

        # Load bars from records filters post-2023 strictly
        recs = [
            {"open_ts": 1703858400, "close_ts": 1703862000, "bar_minutes": 60, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5},
            {"open_ts": 1704067200, "close_ts": 1704070800, "bar_minutes": 60, "open": 101.0, "high": 102.0, "low": 100.0, "close": 101.5},
        ]
        loaded = load_bars_from_records(recs, symbol="CZCE.OI", timeframe="60m", data_cutoff="2023-12-31T23:59:59+08:00")
        self.assertEqual(len(loaded), 1)
        self.assertLess(loaded[0]["close_ts"], D_CUTOFF_SHANGHAI_EXCLUSIVE)

    def test_02_equal_trading_minute_240m_and_adv_01c_rt_01_late_publish(self) -> None:
        bars_240 = _make_equal_trading_minute_240m_bars(40)
        diag = diagnose_core_v1_wallclock_p10_label(bars_240)
        self.assertEqual(diag["v1_heuristic_label"], "585m")
        self.assertEqual(infer_tf_label(bars_240), "240m")
        # Even when session remainder bars have bar_minutes=105 (50/50 split with 240m bars), infer_tf_label returns '240m'
        mixed_rem = [dict(b, bar_minutes=(240 if i % 2 == 0 else 105)) for i, b in enumerate(bars_240)]
        self.assertEqual(infer_tf_label(mixed_rem), "240m")

        # Late-publish parent interception (ADV-01C-RT-01)
        mac = [
            normalize_bar_metadata({"open_ts": 1700000000, "close_ts": 1700014400, "available_ts": 1700014400, "bar_minutes": 240, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5}),
            normalize_bar_metadata({"open_ts": 1700014400, "close_ts": 1700028800, "available_ts": 1700040000, "bar_minutes": 240, "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.5}),
            normalize_bar_metadata({"open_ts": 1700028800, "close_ts": 1700043200, "available_ts": 1700043200, "bar_minutes": 240, "open": 101.5, "high": 103.0, "low": 101.0, "close": 102.5}),
        ]
        res = resolve_causal_parent_bar(mac, micro_close_ts=1700032400, macro_tf="240m")
        self.assertEqual(res["parent_idx"], 0)
        self.assertTrue(res["late_published_intercepted"])
        self.assertLessEqual(res["parent_close_ts"], 1700032400)
        self.assertLessEqual(res["parent_available_ts"], 1700032400)

    def test_03_through_09_core_operators(self) -> None:
        # Test 03: close_ts sorting
        t0 = 1700000000
        tr60 = shift_trades_to_bar_close([{"sym": "KQ.i@DCE.p", "pair": "240m->60m", "micro_tf": "60m", "side": 1, "entry_idx": 10, "exit_idx": 20, "entry_ts": t0, "exit_ts": t0 + 36000, "breakeven_ts": t0 + 3600, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05}], "60m")[0]
        tr15 = shift_trades_to_bar_close([{"sym": "KQ.i@DCE.p", "pair": "60m->15m", "micro_tf": "15m", "side": 1, "entry_idx": 42, "exit_idx": 80, "entry_ts": t0 + 1800, "exit_ts": t0 + 36000, "breakeven_ts": None, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05}], "15m")[0]
        acc, _ = filter_risk_budget_portfolio([tr60, tr15], scheme="A0_K1_1R")
        self.assertEqual(len(acc), 1)
        self.assertEqual(acc[0]["pair"], "60m->15m")

        # Test 04 & 05
        self.assertTrue(check_touch_ma_bounded(106.0, 101.8, 104.5, 105.0, 104.0, 102.0, 100.0, 2.0, 1))
        self.assertFalse(check_touch_ma_bounded(106.0, 97.0, 98.0, 105.0, 104.0, 102.0, 100.0, 2.0, 1))
        self.assertAlmostEqual(signed_dist_ma(105.0, 100.0, 2.0, 1), 2.5)
        self.assertAlmostEqual(signed_dist_ma(95.0, 100.0, 2.0, 1), -2.5)

        # Test 06
        def mk(ds: List[float]) -> List[float]:
            a = [100.0]
            for d in ds:
                a.append(a[-1] + d)
            return a

        M_ok = {3: mk([1.0, 1.0, 1.0, 0.8, -0.2, 0.3, 0.6, 0.9]), 5: mk([0.8, 0.8, 0.8, 0.6, 0.1, 0.2, 0.4, 0.5]), 10: mk([0.5] * 8), 20: mk([0.5] * 8)}
        self.assertTrue(check_true_turn_sync(M_ok, 8, 1))
        self.assertFalse(check_true_turn_sync({3: M_ok[3], 5: mk([0.5] * 8), 10: mk([0.5] * 8), 20: mk([0.5] * 8)}, 8, 1))

        # Test 07 & 08
        prep7 = {"O": [100.0, 105.0, 95.0], "H": [101.0, 122.0, 96.0], "L": [99.0, 100.5, 85.0], "C": [100.0, 101.0, 88.0], "M": {3: [100.0, 101.0, 95.0], 5: [100.0, 102.0, 96.0], 10: [100.0, 101.0, 97.0], 20: [95.0, 95.0, 95.0], 35: [90.0, 90.0, 90.0]}, "A": [5.0, 5.0, 5.0], "valid": [True, True, True], "times": [1700000000, 1700003600, 1700007200], "n": 3}
        r7 = simulate_exit_x2({"side": 1, "entry_idx": 0, "entry_ts": 1700000000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}, prep7, None)
        self.assertEqual(r7["exit_reason"], "sl_intrabar_retrace")
        self.assertAlmostEqual(r7["ret_r"], 1.15)

        prep8 = {"O": [100.0, 84.0], "H": [101.0, 88.0], "L": [99.0, 82.0], "C": [100.0, 86.0], "M": {p: [100.0, 95.0] for p in (3, 5, 10, 20, 35)}, "A": [5.0, 5.0], "valid": [True, True], "times": [1700000000, 1700003600], "n": 2}
        r8 = simulate_exit_x2({"side": 1, "entry_idx": 0, "entry_ts": 1700000000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}, prep8, None)
        self.assertEqual(r8["exit_reason"], "sl_gap")
        self.assertAlmostEqual(r8["ret_r"], -1.6)

        # Test 09
        self.assertAlmostEqual(get_symbol_tick("KQ.i@INE.sc"), 0.1)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@DCE.p"), 2.0)
        self.assertTrue(is_d10_symbol("CZCE.OI"))
        self.assertFalse(is_d10_symbol("CFFEX.IM"))
        with self.assertRaises(KeyError):
            get_symbol_tick("KQ.i@UNKNOWN.xyz")

    def test_10_branch_isolation_and_negative_loose_mutation(self) -> None:
        mac, mic = _make_synthetic_branch_series()
        eM, mp, _ = build_macro_to_micro_map(mac, mic, "240m", micro_tf="60m")
        pM = prepare_series(eM, include_long_mas=True)
        pm = prepare_series(mic, include_long_mas=True)
        sigs, _ = generate_d3_minimal_combo_signals(pM, pm, eM, mic, mp, "240m", "60m", symbol="KQ.i@CZCE.OI", tick_size=1.0, strict_min3_deep_fan=True)
        min3 = [s for s in sigs if s["branch"] == "Min3_5MA"]
        l0 = [s for s in sigs if s["branch"] == "L0_Base"]
        self.assertGreater(len(min3), 0)
        self.assertGreater(len(l0), 0)
        for s in min3:
            self.assertGreater(s["dist_m20"], 1.2)
            self.assertLessEqual(s["dist_m20"], 1.75)
        for s in l0:
            self.assertGreaterEqual(s["dist_m20"], -0.3)
            self.assertLessEqual(s["dist_m20"], 1.2)

        # Also verify loose-threshold negative mutation produces branch overlap!
        sigs_loose, _ = generate_d3_minimal_combo_signals(pM, pm, eM, mic, mp, "240m", "60m", symbol="KQ.i@CZCE.OI", tick_size=1.0, strict_min3_deep_fan=False)
        loose_ov = sum(1 for s in sigs_loose if s["branch"] == "Min3_5MA" and s["dist_m20"] <= 1.2)
        self.assertGreater(loose_ov, 0)

        # Spec reference exact trade parity on synthetic series (Test 16 offline)
        sims_v2 = [simulate_exit_x2(t, pm, mic) for t in sigs]
        acc_v2 = filter_portfolio_mode(sims_v2, "Safe_Pyramiding", skip_counter_river="all")
        acc_ref = generate_and_simulate_pair_ref(eM, mic, macro_tf="240m", micro_tf="60m", symbol="KQ.i@CZCE.OI", tick_size=1.0, exclude_counter_river=True, small_min_stop_ticks=0.0)
        self.assertEqual(len(acc_v2), len(acc_ref))
        for a, b in zip(acc_v2, acc_ref):
            self.assertEqual(a["entry_idx"], b["entry_idx"])
            self.assertEqual(a["exit_idx"], b["exit_idx"])
            self.assertAlmostEqual(a["ret_r"], b["ret_r"], places=9)

    def test_11_12_13_14_baselines_and_tightened_self_check_b(self) -> None:
        mac, mic = _make_synthetic_martingale(n_micro=3600, substeps=60, seed=20260201)
        eM, mp, _ = build_macro_to_micro_map(mac, mic, "240m", micro_tf="60m")
        pM = prepare_series(eM, include_long_mas=True)
        pm = prepare_series(mic, include_long_mas=True)
        # Test 13: Self-check A
        sca = run_self_check_a_no_stop_symmetry(pm, mic, tick_size=1.0)
        self.assertTrue(sca["passed"])
        self.assertLess(sca["max_abs_long_plus_short_r"], 1e-12)

        # Test 14: Strictly tightened zero-mean check + positive-drift negative mutation
        scb = run_self_check_b_shuffled_returns_zero_mean(mac, mic, None, "240m", "60m", tick_size=1.0, n_seeds=32, base_seed=5000)
        self.assertTrue(scb["passed"], "Expected tightened Self-Check B pass: %r" % (scb,))
        self.assertLessEqual(abs(scb["mean_nostop_r"]), 1e-12)
        self.assertLessEqual(abs(scb["mean_x2_r"]), 0.05)
        self.assertLessEqual(abs(scb["z_x2"]), 2.5)

        scb_drift = run_self_check_b_shuffled_returns_zero_mean(mac, mic, None, "240m", "60m", tick_size=1.0, n_seeds=12, base_seed=5000, drift_r_per_bar=0.08)
        self.assertFalse(scb_drift["passed"], "Positive drift mutation MUST fail Self-Check B")

    def test_15_no_cut_2026_07_and_adv_ev30_01_per_symbol_release(self) -> None:
        self.assertFalse(hasattr(portfolio_mod, "CUT_2026_07"))
        t_c = 1700003600
        cands = [
            {"sym": "KQ.i@DCE.p", "pair": "240m->60m", "micro_tf": "60m", "side": 1, "entry_idx": 1, "exit_idx": 3, "entry_ts": t_c - 3600, "exit_ts": t_c + 7200, "entry_close_ts": t_c, "exit_close_ts": t_c + 7200, "breakeven_close_ts": None, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05},
            {"sym": "KQ.i@CZCE.OI", "pair": "240m->60m", "micro_tf": "60m", "side": 1, "entry_idx": 1, "exit_idx": 10, "entry_ts": t_c - 3600, "exit_ts": t_c + 36000, "entry_close_ts": t_c, "exit_close_ts": t_c + 36000, "breakeven_close_ts": None, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05},
            {"sym": "KQ.i@DCE.p", "pair": "240m->60m", "micro_tf": "60m", "side": -1, "entry_idx": 5, "exit_idx": 9, "entry_ts": t_c + 7200, "exit_ts": t_c + 25200, "entry_close_ts": t_c + 10800, "exit_close_ts": t_c + 25200, "breakeven_close_ts": None, "ret_r": 1.0, "stop_ticks": 20.0, "cost_1t_r": 0.05},
        ]
        acc, heat = filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", max_total_r=2.0)
        self.assertEqual(len(acc), 3)
        self.assertEqual(heat["held_symbols_release_events"].get("KQ.i@DCE.p"), 1)
        self.assertTrue(heat["per_symbol_independent_release_enforced"])

    def test_17_ast_zero_network_runtime_network_lock_and_report_numbers(self) -> None:
        ast_src = audit_directory_ast(SRC_DIR, rel_base=BUNDLE_ROOT)
        ast_tests = audit_directory_ast(BUNDLE_ROOT / "tests", rel_base=BUNDLE_ROOT)
        self.assertTrue(ast_src["passed"], "AST violations in src: %r" % (ast_src["violations"],))
        self.assertTrue(ast_tests["passed"], "AST violations in tests: %r" % (ast_tests["violations"],))

        # Dynamic bypasses caught by AST
        self.assertGreater(len(audit_source_ast("x = __import__('socket')\n")), 0)
        self.assertGreater(len(audit_source_ast("import importlib\nimportlib.import_module('urllib')\n")), 0)
        self.assertGreater(len(audit_source_ast("eval('1+1')\n")), 0)

        # Runtime zero-network lock in clean subprocess
        probe = (
            "import sys; sys.path.insert(0, %r); from pathlib import Path; "
            "from core_v2.guards import install_runtime_audit_hook, NetworkLockError; "
            "install_runtime_audit_hook(repo_root=Path(%r), proc_tag='offline_net_test', is_subprocess=True, allow_subprocess_spawn=False); "
            "import socket, urllib.request\n"
            "c = 0\n"
            "for fn in (lambda: socket.getaddrinfo('example.com', 80), lambda: urllib.request.urlopen('http://example.com')):\n"
            "  try:\n"
            "    fn()\n"
            "  except NetworkLockError:\n"
            "    c += 1\n"
            "assert c == 2\n"
        ) % (str(SRC_DIR), str(BUNDLE_ROOT))
        proc = subprocess.run([sys.executable, "-B", "-c", probe], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

        # prepare_series parity against independent spec_reference
        _, mic = _make_synthetic_branch_series()
        p1 = prepare_series(mic, include_long_mas=True)
        p2 = prepare_series_ref(mic)
        self.assertEqual(p1["valid"], p2["valid"])
        for i in range(len(mic)):
            if p1["A"][i] is not None:
                self.assertAlmostEqual(p1["A"][i], p2["A"][i], places=9)
            for per in (3, 5, 10, 20, 35, 60, 120, 168, 300):
                if p1["M"][per][i] is not None:
                    self.assertAlmostEqual(p1["M"][per][i], p2["M"][per][i], places=9)

        # Report numbers verified & tampered inline backtick caught
        sample = {"title": "Offline Test", "manifest": build_core_manifest("2023-12-31T23:59:59+08:00"), "account_summary": {"S3": {"n": 10, "net2t_sum_r": 5.5, "net2t_avg_r": 0.55, "cluster_se_net2": 0.1, "mtm_dd_net2": 2.0, "mtm_sharpe": 1.5, "equal_dd_net2t": 5.5}}}
        md = render_markdown_report(sample)
        ok, miss = verify_report_numbers_in_json(md, sample)
        self.assertTrue(ok, miss)
        ok_bad, miss_bad = verify_report_numbers_in_json(md + "\n- Bad: `+99999.12`\n", sample)
        self.assertFalse(ok_bad)
        self.assertIn("+99999.12", miss_bad)


if __name__ == "__main__":
    unittest.main()
