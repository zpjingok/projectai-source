"""17 mandatory verification tests for `e08_backtest.core_v1` as specified in `knowledge/CORE_V1_SPEC.md`.

Run from project root:
    ./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import unittest
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from e08_backtest.core_v1 import (  # noqa: E402
    LIVE_5_FRACTAL_PAIRS,
    TF_SECONDS,
    UNIVERSE_INSTRUMENTS,
    bar_close_ts,
    build_core_manifest,
    build_macro_to_micro_map,
    check_minimal_3param_5ma,
    check_touch_ma_bounded,
    check_true_turn_sync,
    compute_comprehensive_metrics,
    compute_r_metrics,
    filter_portfolio_mode,
    filter_risk_budget_portfolio,
    generate_d3_minimal_combo_signals,
    get_symbol_tick,
    infer_tf_label,
    load_pair_data,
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


class TestCoreV1Spec17(unittest.TestCase):
    """Covers all 17 tests mandated by `knowledge/CORE_V1_SPEC.md`."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sym = "KQ.i@DCE.p"
        cls.tick = get_symbol_tick(cls.sym)
        (
            cls.ds_macro,
            cls.ds_micro,
            cls.prep_macro,
            cls.prep_micro,
            cls.map_macro_to_micro,
            cls.T_closed_of_micro,
        ) = load_pair_data(cls.sym, "240m", "60m", data_cutoff="2026-11-09T15:00:00+08:00")

    def test_01_no_lookahead_truncation_invariance(self) -> None:
        """Test 1 (防偷看): Across multiple symbols, all 5 fractal pairs, and multiple cutoffs `t`,
        truncating data to `t` (`enable_live_tail=True`) leaves all indicators `<= t`, all signals closing
        `<= t`, all exits closed `<= t`, and all S3 account trades entering `<= t` 100% identical.
        """
        from e08_backtest.core_v1.data import parse_data_cutoff

        # Part 1: Bit-for-bit indicator invariance under truncation
        cut_micro_idx = len(self.ds_micro) // 2
        cut_ts_ind = int(self.ds_micro[cut_micro_idx]["time"])
        sub_micro = [b for b in self.ds_micro if int(b["time"]) <= cut_ts_ind]
        pm_sub = prepare_series(sub_micro, include_long_mas=True)
        for idx in range(len(sub_micro)):
            self.assertEqual(pm_sub["A"][idx], self.prep_micro["A"][idx])
            for p in (3, 5, 10, 20, 35, 60, 120, 168, 300):
                self.assertEqual(pm_sub["M"][p][idx], self.prep_micro["M"][p][idx])

        # Part 2: Multi-symbol x 5 pairs x multiple cutoffs `t` (signal, exit, and S3 account invariance)
        cut_full = "2026-11-09T15:00:00+08:00"
        syms = [("DCE.p", 2.0), ("SHFE.ni", 10.0), ("INE.sc", 0.1), ("CFFEX.IM", 0.2), ("GFEX.lc", 50.0)]
        cuts = (
            "2025-03-12T10:37:00+08:00",
            "2025-11-20T21:45:00+08:00",
            "2026-08-05T14:20:00+08:00",
        )

        def run_cands(sym_str: str, tick_val: float, cutoff_iso: str, live_tail: bool) -> list[dict[str, Any]]:
            out_cands: list[dict[str, Any]] = []
            for mtf, utf in LIVE_5_FRACTAL_PAIRS:
                ds_M, ds_m, pM, pm, mp, _ = load_pair_data(
                    sym_str, mtf, utf, data_cutoff=cutoff_iso, enable_live_tail=live_tail
                )
                sigs, _ = generate_d3_minimal_combo_signals(
                    pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym_str, tick_size=tick_val
                )
                for tr in sigs:
                    out_cands.append(
                        simulate_exit_x2(tr, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                    )
            return out_cands

        def tr_key(t_row: dict[str, Any]) -> tuple[Any, ...]:
            return (t_row["sym"], t_row["pair"], int(t_row["entry_ts"]), int(t_row["side"]))

        total_signals_checked = 0
        total_exits_checked = 0
        total_account_checked = 0

        for code, tick_val in syms:
            sym_full = f"KQ.i@{code}"
            full_cands = run_cands(sym_full, tick_val, cut_full, live_tail=False)
            af_full, _ = filter_risk_budget_portfolio(
                full_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
            )
            for c_iso in cuts:
                t_cut, _ = parse_data_cutoff(c_iso)
                assert t_cut is not None
                trunc_cands = run_cands(sym_full, tick_val, c_iso, live_tail=True)

                # (a) All signals closing <= t_cut must match
                f_sig = {tr_key(x): x for x in full_cands if int(x["entry_close_ts"]) <= t_cut}
                t_sig = {tr_key(x): x for x in trunc_cands if int(x["entry_close_ts"]) <= t_cut}
                total_signals_checked += len(f_sig)
                self.assertEqual(set(f_sig.keys()), set(t_sig.keys()), f"Signal set mismatch at {code} {c_iso}")

                for k in f_sig:
                    for fld in ("entry_p", "risk", "river_state", "branch"):
                        self.assertEqual(f_sig[k][fld], t_sig[k][fld], f"Signal field {fld} mismatch at {code} {c_iso}")
                    # (b) All exits closed <= t_cut in full run must match
                    if int(f_sig[k]["exit_close_ts"]) <= t_cut:
                        total_exits_checked += 1
                        for efld in ("exit_ts", "exit_reason", "ret_r"):
                            self.assertEqual(f_sig[k][efld], t_sig[k][efld], f"Exit field {efld} mismatch at {code} {c_iso}")

                # (c) S3 account trades entering <= t_cut must match
                at_trunc, _ = filter_risk_budget_portfolio(
                    trunc_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
                )
                fa = sorted(tr_key(x) for x in af_full if int(x["entry_close_ts"]) <= t_cut)
                ta = sorted(tr_key(x) for x in at_trunc if int(x["entry_close_ts"]) <= t_cut)
                total_account_checked += len(fa)
                self.assertEqual(fa, ta, f"S3 account trade list mismatch at {code} {c_iso}")

        self.assertGreater(total_signals_checked, 1000)
        self.assertGreater(total_exits_checked, 1000)
        self.assertGreater(total_account_checked, 500)

        # Part 3: Signal-anchored and exit-anchored truncation check (catches intra-macro peeking anywhere)
        import random
        import e08_backtest.core_v1.data as data_mod

        def run_anchored_truncation_check(syms_subset: list[tuple[str, float]], n_per_pair: int = 3) -> tuple[int, int]:
            rng = random.Random(59)
            n_entry_checked = 0
            n_exit_checked = 0
            for code, tick_val in syms_subset:
                sym_full = f"KQ.i@{code}"
                for mtf, utf in LIVE_5_FRACTAL_PAIRS:
                    ds_M, ds_m, pM, pm, mp, _ = load_pair_data(
                        sym_full, mtf, utf, data_cutoff=cut_full, enable_live_tail=False
                    )
                    sigs, _ = generate_d3_minimal_combo_signals(
                        pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym_full, tick_size=tick_val
                    )
                    if not sigs:
                        continue
                    picks = rng.sample(sigs, min(n_per_pair, len(sigs)))
                    last_ts = int(ds_m[-1]["time"])
                    for s in picks:
                        # (3a) Entry-anchored truncation: cut right at signal bar close timestamp
                        cut_entry = int(s["entry_ts"]) + TF_SECONDS[utf]
                        ds_M2, ds_m2, pM2, pm2, mp2, _ = load_pair_data(
                            sym_full, mtf, utf, data_cutoff=cut_entry, enable_live_tail=True
                        )
                        sigs2, _ = generate_d3_minimal_combo_signals(
                            pM2, pm2, ds_M2, ds_m2, mp2, mtf, utf, symbol=sym_full, tick_size=tick_val
                        )
                        by_key = {(int(x["entry_ts"]), int(x["side"])): x for x in sigs2}
                        k_sig = (int(s["entry_ts"]), int(s["side"]))
                        self.assertIn(k_sig, by_key, f"Anchored signal missing at {code} {mtf}->{utf} {k_sig}")
                        for fld in ("entry_p", "risk", "river_state", "branch"):
                            self.assertEqual(
                                s[fld],
                                by_key[k_sig][fld],
                                f"Anchored signal field {fld} mismatch at {code} {mtf}->{utf} {k_sig}",
                            )
                        n_entry_checked += 1

                        # (3b) Exit-anchored truncation: cut right at exit bar close timestamp
                        sim_full = simulate_exit_x2(
                            s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"
                        )
                        if int(sim_full["exit_ts"]) < last_ts:
                            cut_exit = int(sim_full["exit_ts"]) + TF_SECONDS[utf]
                            ds_M3, ds_m3, pM3, pm3, mp3, _ = load_pair_data(
                                sym_full, mtf, utf, data_cutoff=cut_exit, enable_live_tail=True
                            )
                            sigs3, _ = generate_d3_minimal_combo_signals(
                                pM3, pm3, ds_M3, ds_m3, mp3, mtf, utf, symbol=sym_full, tick_size=tick_val
                            )
                            s3 = {(int(x["entry_ts"]), int(x["side"])): x for x in sigs3}.get(k_sig)
                            self.assertIsNotNone(
                                s3, f"Signal missing at exit cutoff for {code} {mtf}->{utf} {k_sig}"
                            )
                            assert s3 is not None
                            sim_cut = simulate_exit_x2(
                                s3, pm3, ds_m3, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"
                            )
                            for efld in ("exit_ts", "exit_reason", "ret_r"):
                                self.assertEqual(
                                    sim_full[efld],
                                    sim_cut[efld],
                                    f"Anchored exit field {efld} mismatch at {code} {mtf}->{utf} {k_sig}",
                                )
                            n_exit_checked += 1
            return n_entry_checked, n_exit_checked

        n_anc_entry, n_anc_exit = run_anchored_truncation_check(syms, n_per_pair=3)
        self.assertGreaterEqual(n_anc_entry, 60)
        self.assertGreaterEqual(n_anc_exit, 50)

        # Part 4: Negative / mutation check — shifting macro-to-micro mapping by 1 bar MUST fail test_01
        orig_map_fn = data_mod.build_macro_to_micro_map

        def shifted_macro_to_micro_map(
            ds_macro: list[dict[str, Any]],
            ds_micro: list[dict[str, Any]],
            macro_tf: str | None = None,
            micro_tf: str | None = None,
        ) -> dict[int, list[int]]:
            mp = orig_map_fn(ds_macro, ds_micro, macro_tf, micro_tf)
            return {k: mp.get(k - 1, []) for k in mp}

        try:
            data_mod.build_macro_to_micro_map = shifted_macro_to_micro_map
            with self.assertRaises(AssertionError, msg="1-bar macro-to-micro lookahead shift must fail anchored check"):
                run_anchored_truncation_check(syms[:1], n_per_pair=3)
        finally:
            data_mod.build_macro_to_micro_map = orig_map_fn

    def test_02_macro_to_micro_causal_alignment_and_240m_inference(self) -> None:
        """Test 2 (大小周期对齐): Micro bar at `t` never sees an unclosed macro bar; 240m is inferred as 240m."""
        self.assertEqual(infer_tf_label(self.ds_macro), "240m")
        self.assertEqual(infer_tf_label(self.ds_micro), "60m")

        for T_next, micro_idxs in self.map_macro_to_micro.items():
            if T_next == 0 or not micro_idxs:
                continue
            T_closed = T_next - 1
            macro_open_ts = int(self.ds_macro[T_closed]["time"])
            next_macro_open_ts = int(self.ds_macro[T_next]["time"])
            for idx_m in micro_idxs:
                micro_open_ts = int(self.ds_micro[idx_m]["time"])
                micro_close_ts = bar_close_ts(micro_open_ts, "60m")
                # Macro bar T_closed opened before T_next, and T_next opened at or before micro_open_ts
                self.assertLess(macro_open_ts, next_macro_open_ts)
                self.assertLessEqual(next_macro_open_ts, micro_open_ts)
                self.assertLess(next_macro_open_ts, micro_close_ts)
                self.assertEqual(self.T_closed_of_micro[idx_m], T_closed)

    def test_03_mixed_timeframe_sorting_by_bar_close_timestamp(self) -> None:
        """Test 3 (时间排序): Mixed timeframe signals are sorted by `close_ts = open_ts + tf_sec`, not `open_ts`."""
        # A 15m bar opening at 09:30 closes at 09:45 (before a 60m bar opening at 09:00 which closes at 10:00!)
        t_0900 = 1700000000
        tr_60m = {
            "sym": "KQ.i@DCE.p",
            "pair": "240m->60m",
            "micro_tf": "60m",
            "side": 1,
            "entry_idx": 10,
            "exit_idx": 20,
            "entry_ts": t_0900,           # open 09:00 -> close 10:00 (t_0900 + 3600)
            "exit_ts": t_0900 + 36000,
            "breakeven_ts": t_0900 + 3600,
            "ret_r": 1.0,
            "stop_ticks": 20.0,
            "cost_1t_r": 0.05,
        }
        tr_15m = {
            "sym": "KQ.i@DCE.p",
            "pair": "60m->15m",
            "micro_tf": "15m",
            "side": 1,
            "entry_idx": 42,
            "exit_idx": 80,
            "entry_ts": t_0900 + 1800,    # open 09:30 -> close 09:45 (t_0900 + 2700 < t_0900 + 3600!)
            "exit_ts": t_0900 + 36000,
            "breakeven_ts": None,
            "ret_r": 1.0,
            "stop_ticks": 20.0,
            "cost_1t_r": 0.05,
        }
        shifted_60 = shift_trades_to_bar_close([tr_60m], "60m")[0]
        shifted_15 = shift_trades_to_bar_close([tr_15m], "15m")[0]
        self.assertLess(shifted_15["entry_close_ts"], shifted_60["entry_close_ts"])

        # Under K=1 (Safe_Pyramiding), the 15m trade closes first at 09:45 and has NOT armed breakeven at 10:00,
        # so it must be admitted first and block the 10:00 60m trade!
        accepted, _ = filter_risk_budget_portfolio([shifted_60, shifted_15], scheme="A0_K1_1R")
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["pair"], "60m->15m")

    def test_04_touch_ma_bounded_and_long_short_mirror(self) -> None:
        """Test 4 (`touch_ma` 有界): A waterfall bar crashing through MA35 is rejected; exact long/short mirror."""
        # Long environment: m5=105, m10=104, m20=102, m35=100, at_M=2.0
        # Normal pullback touching MA10/MA20 and holding above MA35 -> True
        self.assertTrue(
            check_touch_ma_bounded(
                hm=106.0, lm=101.8, cm=104.5, m5_M=105.0, m10_M=104.0, m20_M=102.0, m35_M=100.0, at_M=2.0, side=1
            )
        )
        # Waterfall crash closing below MA35 (cm=98.0 < m35=100.0) -> False
        self.assertFalse(
            check_touch_ma_bounded(
                hm=106.0, lm=97.0, cm=98.0, m5_M=105.0, m10_M=104.0, m20_M=102.0, m35_M=100.0, at_M=2.0, side=1
            )
        )
        # Wick piercing MA35 by more than 0.5 ATR (lm=98.5 < 100 - 0.5*2.0 = 99.0) -> False
        self.assertFalse(
            check_touch_ma_bounded(
                hm=106.0, lm=98.5, cm=100.5, m5_M=105.0, m10_M=104.0, m20_M=102.0, m35_M=100.0, at_M=2.0, side=1
            )
        )
        # Exact mirror for Short around 200.0 (x -> 200 - x)
        self.assertTrue(
            check_touch_ma_bounded(
                hm=200.0 - 101.8,
                lm=200.0 - 106.0,
                cm=200.0 - 104.5,
                m5_M=200.0 - 105.0,
                m10_M=200.0 - 104.0,
                m20_M=200.0 - 102.0,
                m35_M=200.0 - 100.0,
                at_M=2.0,
                side=-1,
            )
        )
        self.assertFalse(
            check_touch_ma_bounded(
                hm=200.0 - 97.0,
                lm=200.0 - 106.0,
                cm=200.0 - 98.0,
                m5_M=200.0 - 105.0,
                m10_M=200.0 - 104.0,
                m20_M=200.0 - 102.0,
                m35_M=200.0 - 100.0,
                at_M=2.0,
                side=-1,
            )
        )

    def test_05_signed_dist_ma_opposite_signs(self) -> None:
        """Test 5 (带符号距离): Trend-side extension and counter-trend break have opposite signs."""
        # Long: close=105 above ma=100 -> +2.5 ATR; close=95 below ma=100 -> -2.5 ATR
        d_long_ext = signed_dist_ma(105.0, 100.0, 2.0, side=1)
        d_long_brk = signed_dist_ma(95.0, 100.0, 2.0, side=1)
        self.assertAlmostEqual(d_long_ext, 2.5)
        self.assertAlmostEqual(d_long_brk, -2.5)
        self.assertLess(d_long_ext * d_long_brk, 0.0)

        # Short: close=95 below ma=100 -> +2.5 ATR; close=105 above ma=100 -> -2.5 ATR
        d_short_ext = signed_dist_ma(95.0, 100.0, 2.0, side=-1)
        d_short_brk = signed_dist_ma(105.0, 100.0, 2.0, side=-1)
        self.assertAlmostEqual(d_short_ext, 2.5)
        self.assertAlmostEqual(d_short_brk, -2.5)
        self.assertLess(d_short_ext * d_short_brk, 0.0)

    def test_06_turn_sync_requires_all_four_elements(self) -> None:
        """Test 6 (`turn_sync` 四要素): Missing any 1 of the 4 elements prevents `check_true_turn_sync` from firing."""
        # Construct a valid 9-bar MA dictionary (indices 0..8, evaluated at idx=8, side=+1)
        # d = [ma[k] - ma[k-1] for k in 1..8] -> 8 diffs: d[0..2] prior pace, d[3..7] window
        def make_ma_from_diffs(diffs: list[float], start: float = 100.0) -> list[float]:
            arr = [start]
            for df in diffs:
                arr.append(arr[-1] + df)
            return arr

        valid_diffs_3 = [1.0, 1.0, 1.0, 0.8, -0.2, 0.3, 0.6, 0.9]  # pace=1.0, trough=-0.2 at rel=1 (bar 5), rec=0.9 > 0
        valid_diffs_5 = [0.8, 0.8, 0.8, 0.6, 0.1, 0.2, 0.4, 0.5]   # pace=0.8, trough=0.1 at rel=1 (bar 5), rec=0.5 > 0
        flat_diffs = [0.5] * 8

        M_valid = {
            3: make_ma_from_diffs(valid_diffs_3),
            5: make_ma_from_diffs(valid_diffs_5),
            10: make_ma_from_diffs(flat_diffs),
            20: make_ma_from_diffs(flat_diffs),
        }
        self.assertTrue(check_true_turn_sync(M_valid, 8, side=1))

        # (1) Missing Element 1: No prior trend pace (d[0..3] <= 0)
        M_no_pace = {
            **M_valid,
            3: make_ma_from_diffs([-0.5, -0.5, -0.5, -0.2, -0.8, 0.3, 0.6, 0.9]),
        }
        self.assertFalse(check_true_turn_sync(M_no_pace, 8, side=1))

        # (2) Missing Element 2: No pullback trough deceleration (accelerating straight up)
        M_no_trough = {
            **M_valid,
            3: make_ma_from_diffs([1.0, 1.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5]),
        }
        self.assertFalse(check_true_turn_sync(M_no_trough, 8, side=1))

        # (3) Missing Element 3: Trough at last bar (no recovery yet) or depth too shallow (< 0.30 * pace)
        M_shallow_or_no_rec = {
            **M_valid,
            3: make_ma_from_diffs([1.0, 1.0, 1.0, 0.9, 0.85, 0.80, 0.75, -0.5]),
        }
        self.assertFalse(check_true_turn_sync(M_shallow_or_no_rec, 8, side=1))

        # (4) Missing Element 4: MA3 bends, but none of MA5/10/20 bends (or trough distance > 3 bars)
        M_no_partner_sync = {
            3: make_ma_from_diffs(valid_diffs_3),
            5: make_ma_from_diffs(flat_diffs),
            10: make_ma_from_diffs(flat_diffs),
            20: make_ma_from_diffs(flat_diffs),
        }
        self.assertFalse(check_true_turn_sync(M_no_partner_sync, 8, side=1))

    def test_07_same_bar_breakeven_arm_and_intrabar_retrace(self) -> None:
        """Test 7 (同柱先冲高再回撤): Hitting +2R intra-bar arms +0.3R stop and closing below it exits on the SAME bar (`sl_intrabar_retrace`)."""
        # Entry at idx=0: Long @ 100.0, risk=10.0 (init_sl=90.0, +2R=120.0, +0.3R breakeven=103.0)
        # Bar 1: opens at 105.0, spikes to High=122.0 (>= +2R, Leg 1 locks +2R, Leg 2 arms 103.0),
        # then retraces and closes at cm=101.0 (<= 103.0)!
        prep = {
            "O": [100.0, 105.0, 95.0],
            "H": [101.0, 122.0, 96.0],
            "L": [99.0, 100.5, 85.0],
            "C": [100.0, 101.0, 88.0],
            "M": {
                3: [100.0, 101.0, 95.0],
                5: [100.0, 102.0, 96.0],
                10: [100.0, 101.0, 97.0],
                20: [95.0, 95.0, 95.0],
                35: [90.0, 90.0, 90.0],
            },
            "A": [5.0, 5.0, 5.0],
            "valid": [True, True, True],
            "times": [1000, 4600, 8200],
            "n": 3,
        }
        tr = {"side": 1, "entry_idx": 0, "entry_ts": 1000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}
        res = simulate_exit_x2(tr, prep, None, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
        self.assertEqual(res["exit_idx"], 1)
        self.assertEqual(res["exit_reason"], "sl_intrabar_retrace")
        self.assertTrue(res["leg1_closed"])
        # Leg 1 locked +2.0R (120.0), Leg 2 stopped at +0.3R (103.0) -> total ret_r = 0.5*2.0 + 0.5*0.3 = +1.15R
        self.assertAlmostEqual(res["ret_r"], 1.15)

    def test_08_gap_stop_fills_at_open_price(self) -> None:
        """Test 8 (跳空穿止损): When open price jumps past `active_sl`, fills at `open` (`sl_gap`), not `sl_p`."""
        # Entry at idx=0: Long @ 100.0, risk=10.0 (active_sl = 90.0)
        # Bar 1: gaps down to Open=84.0 (< 90.0)
        prep = {
            "O": [100.0, 84.0],
            "H": [101.0, 88.0],
            "L": [99.0, 82.0],
            "C": [100.0, 86.0],
            "M": {p: [100.0, 95.0] for p in (3, 5, 10, 20, 35)},
            "A": [5.0, 5.0],
            "valid": [True, True],
            "times": [1000, 4600],
            "n": 2,
        }
        tr = {"side": 1, "entry_idx": 0, "entry_ts": 1000, "entry_p": 100.0, "risk": 10.0, "tick_size": 1.0}
        res = simulate_exit_x2(tr, prep, None, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
        self.assertEqual(res["exit_idx"], 1)
        self.assertEqual(res["exit_reason"], "sl_gap")
        self.assertAlmostEqual(res["exit_p"], 84.0)
        self.assertAlmostEqual(res["ret_r"], -1.6)  # (84 - 100) / 10 = -1.6R, NOT -1.0R

    def test_09_per_symbol_real_tick_size_no_hardcoded_2(self) -> None:
        """Test 9 (按品种 tick_size): Different instruments use their real tick_size; unknown symbol raises KeyError."""
        self.assertAlmostEqual(get_symbol_tick("KQ.i@INE.sc"), 0.1)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@CFFEX.IM"), 0.2)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@DCE.jm"), 0.5)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@CZCE.OI"), 1.0)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@DCE.p"), 2.0)
        self.assertAlmostEqual(get_symbol_tick("DCE.p2701"), 2.0)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@DCE.lh"), 5.0)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@SHFE.ni"), 10.0)
        self.assertAlmostEqual(get_symbol_tick("KQ.i@GFEX.lc"), 50.0)
        with self.assertRaises(KeyError):
            get_symbol_tick("KQ.i@UNKNOWN.xyz")

    def test_10_branch_isolation_strict_min3_5ma_bounds(self) -> None:
        """Test 10 (分支隔离): `Min3_5MA` (`strict_deep_fan=True`) strictly falls in `1.2 < dist_m20 <= 1.75` with zero overlap with `L0_Base`."""
        sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro,
            self.prep_micro,
            self.ds_macro,
            self.ds_micro,
            self.map_macro_to_micro,
            "240m",
            "60m",
            symbol=self.sym,
            tick_size=self.tick,
            strict_min3_deep_fan=True,
        )
        min3_sigs = [s for s in sigs if s["branch"] == "Min3_5MA"]
        l0_sigs = [s for s in sigs if s["branch"] == "L0_Base"]
        self.assertGreater(len(min3_sigs), 0)
        self.assertGreater(len(l0_sigs), 0)
        for s in min3_sigs:
            self.assertGreater(s["dist_m20"], 1.2)
            self.assertLessEqual(s["dist_m20"], 1.75)
        for s in l0_sigs:
            self.assertGreaterEqual(s["dist_m20"], -0.3)
            self.assertLessEqual(s["dist_m20"], 1.2)

    def test_11_true_flip_same_bar_same_price_opposite_side(self) -> None:
        """Test 11 (同点反手): True flip enters at the exact same bar and price with `side = -side`."""
        sigs, _ = generate_d3_minimal_combo_signals(
            self.prep_macro,
            self.prep_micro,
            self.ds_macro,
            self.ds_micro,
            self.map_macro_to_micro,
            "240m",
            "60m",
            symbol=self.sym,
            tick_size=self.tick,
        )
        flip_res = run_true_flip_baseline(
            sigs,
            self.prep_micro,
            self.ds_micro,
            tick_size=self.tick,
            exit_mode="X2_stag48_unlim_runner",
        )
        raw_flips = flip_res["raw_flipped_sims"]
        self.assertEqual(len(raw_flips), len(sigs))
        for orig, flp in zip(sigs, raw_flips):
            self.assertEqual(flp["entry_idx"], orig["entry_idx"])
            self.assertEqual(flp["entry_p"], orig["entry_p"])
            self.assertEqual(flp["side"], -orig["side"])

    def test_12_unbiased_random_baseline_shuffle_before_cooldown(self) -> None:
        """Test 12 (随机基准): Same env_pool, exact target count per seed, all entries from env_pool,
        adjacent entries separated by >= 6 bars, and deterministic repeatability for the same seed.
        """
        sigs, env_pool = generate_d3_minimal_combo_signals(
            self.prep_macro,
            self.prep_micro,
            self.ds_macro,
            self.ds_micro,
            self.map_macro_to_micro,
            "240m",
            "60m",
            symbol=self.sym,
            tick_size=self.tick,
        )
        sims = [simulate_exit_x2(t, self.prep_micro, self.ds_micro) for t in sigs]
        acc = filter_portfolio_mode(sims, "Safe_Pyramiding")
        m = compute_r_metrics(acc)
        target_n = m["n"]
        env_set = {(int(idx_m), int(side)) for idx_m, side in env_pool}

        rnd = run_same_env_random_baseline(
            env_pool,
            self.prep_micro,
            self.ds_micro,
            target_n,
            m["sumR"],
            m["avgR"],
            n_seeds=20,
            tick_size=self.tick,
            base_seed=1000,
        )
        self.assertEqual(rnd["n_seeds"], 20)
        self.assertEqual(len(rnd["seed_results"]), 20)

        for sr in rnd["seed_results"]:
            self.assertIn("z_vs_strat", sr)
            # 1. Exact target count picked per seed
            self.assertEqual(sr["picked_n"], target_n)
            picked = sr["picked_entries"]
            self.assertEqual(len(picked), target_n)
            # 2. Every picked entry comes strictly from env_pool
            for idx_m, side in picked:
                self.assertIn((int(idx_m), int(side)), env_set)
            # 3. Chronologically sorted and every adjacent pair has cooldown >= 6 bars
            for k in range(1, len(picked)):
                self.assertGreaterEqual(int(picked[k][0]) - int(picked[k - 1][0]), 6)

        # Also verify under portfolio_mode="Independent" that post-filter trade count n == target_n
        rnd_ind = run_same_env_random_baseline(
            env_pool,
            self.prep_micro,
            self.ds_micro,
            target_n,
            m["sumR"],
            m["avgR"],
            portfolio_mode="Independent",
            n_seeds=5,
            tick_size=self.tick,
            base_seed=1000,
        )
        for sr in rnd_ind["seed_results"]:
            self.assertEqual(sr["n"], target_n)

        # 4. Same seed produces 100% repeatable results
        rnd_repeat = run_same_env_random_baseline(
            env_pool,
            self.prep_micro,
            self.ds_micro,
            target_n,
            m["sumR"],
            m["avgR"],
            n_seeds=20,
            tick_size=self.tick,
            base_seed=1000,
        )
        self.assertEqual(rnd, rnd_repeat)
        rnd_single = run_same_env_random_baseline(
            env_pool,
            self.prep_micro,
            self.ds_micro,
            target_n,
            m["sumR"],
            m["avgR"],
            n_seeds=1,
            tick_size=self.tick,
            base_seed=1007,
        )
        self.assertEqual(rnd_single["seed_results"][0], rnd["seed_results"][7])

    def test_13_self_check_a_no_stop_long_plus_short_zero(self) -> None:
        """Test 13 (自检 A): Without stop-loss (`no_stop=True`), long + short at the same bar sum to 0.0R."""
        res_a = run_self_check_a_no_stop_symmetry(self.prep_micro, self.ds_micro, tick_size=self.tick)
        self.assertTrue(res_a["passed"])
        self.assertLess(res_a["max_abs_long_plus_short_r"], 1e-12)

    def test_14_self_check_b_shuffled_increments_zero_mean(self) -> None:
        """Test 14 (自检 B): Shuffling bar price increments yields mean return near 0R."""
        res_b = run_self_check_b_shuffled_returns_zero_mean(
            self.ds_macro,
            self.ds_micro,
            self.map_macro_to_micro,
            "240m",
            "60m",
            tick_size=self.tick,
            n_seeds=8,
        )
        self.assertTrue(res_b["passed"], f"Shuffled return mean {res_b['mean_ret_r']} exceeded tolerance")

    def test_15_shared_account_cross_tf_dedup_and_max_total_r(self) -> None:
        """Test 15 (共享账户): Simultaneous 15m and 60m signals on the same symbol count once; total exposure <= max_total_r."""
        t_close = 1710003600
        # 6 synthetic candidates closing at the exact same timestamp across 5 symbols (plus a duplicate 15m on DCE.p)
        cands = [
            {
                "sym": "KQ.i@DCE.p",
                "pair": "240m->60m",
                "micro_tf": "60m",
                "side": 1,
                "entry_idx": 10,
                "exit_idx": 30,
                "entry_ts": t_close - 3600,
                "exit_ts": t_close + 36000,
                "entry_close_ts": t_close,
                "exit_close_ts": t_close + 36000,
                "breakeven_close_ts": None,
                "ret_r": 1.5,
                "stop_ticks": 25.0,
                "cost_1t_r": 0.04,
            },
            {
                "sym": "KQ.i@DCE.p",
                "pair": "60m->15m",
                "micro_tf": "15m",
                "side": 1,
                "entry_idx": 40,
                "exit_idx": 90,
                "entry_ts": t_close - 900,
                "exit_ts": t_close + 36000,
                "entry_close_ts": t_close,
                "exit_close_ts": t_close + 36000,
                "breakeven_close_ts": None,
                "ret_r": 0.8,
                "stop_ticks": 20.0,
                "cost_1t_r": 0.05,
            },
        ]
        for idx_s, sym_code in enumerate(("KQ.i@CZCE.OI", "KQ.i@DCE.jm", "KQ.i@SHFE.ru", "KQ.i@CFFEX.IM")):
            cands.append({
                "sym": sym_code,
                "pair": "240m->60m",
                "micro_tf": "60m",
                "side": 1,
                "entry_idx": 10 + idx_s,
                "exit_idx": 30 + idx_s,
                "entry_ts": t_close - 3600,
                "exit_ts": t_close + 36000,
                "entry_close_ts": t_close,
                "exit_close_ts": t_close + 36000,
                "breakeven_close_ts": None,
                "ret_r": 1.0,
                "stop_ticks": 25.0,
                "cost_1t_r": 0.04,
            })

        accepted, heat = filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", max_total_r=3.0)
        # DCE.p 15m must be deduplicated (only 240m->60m admitted for DCE.p), and total admitted <= 3.0R!
        dce_p_trades = [t for t in accepted if t["sym"] == "KQ.i@DCE.p"]
        self.assertEqual(len(dce_p_trades), 1)
        self.assertEqual(dce_p_trades[0]["pair"], "240m->60m")
        self.assertLessEqual(heat["peak_port_unbe_r"], 3.0)
        self.assertEqual(len(accepted), 3)

    def test_16_live_monitor_trade_for_trade_parity(self) -> None:
        """Test 16 (与 live_monitor 一致): On the same bars, `core_v1` matches `live_monitor`'s `evaluate_pair_with_run_module` trade-for-trade."""
        from e08_backtest.core_v1 import load_bars

        sys.path.insert(0, str(PROJECT_ROOT / "live_monitor"))
        from run_strategy_adapter import evaluate_pair_with_run_module  # noqa: E402

        for mtf, utf in (("240m", "60m"), ("60m", "15m")):
            raw_macro = load_bars(self.sym, mtf)
            raw_micro = load_bars(self.sym, utf)
            ds_M, ds_m, pM, pm, mp, _ = load_pair_data(
                self.sym, mtf, utf, enable_live_tail=True
            )
            live_res = evaluate_pair_with_run_module(
                raw_macro,
                raw_micro,
                symbol=self.sym,
                contract_id=f"tianqin:{self.sym}",
                name="棕榈油加权指数",
                macro_tf=mtf,
                micro_tf=utf,
                pair_role="测试",
                pair_tag="test_tag",
                run_spec="48",
                entry_mode="D3_Minimal_Combo",
                sideways_filter="F2_anti_chop",
                exit_mode="X2_stag48_unlim_runner",
                position_mode="Safe_Pyramiding",
                hold_bars_max=48,
                enable_live_tail=True,
                exclude_counter_river=True,
                small_min_stop_ticks=14.0,
            )
            sigs_core, _ = generate_d3_minimal_combo_signals(
                pM,
                pm,
                ds_M,
                ds_m,
                mp,
                mtf,
                utf,
                symbol=self.sym,
                tick_size=self.tick,
                exclude_counter_river=True,
                small_min_stop_ticks=14.0,
            )
            sims_core = [
                simulate_exit_x2(t, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
                for t in sigs_core
            ]
            acc_core = filter_portfolio_mode(sims_core, "Safe_Pyramiding")
            raw_live = [st for _tr, st in live_res["raw_accepted"]]

            self.assertEqual(len(acc_core), len(raw_live))
            for c_tr, l_tr in zip(acc_core, raw_live):
                self.assertEqual(c_tr["entry_idx"], l_tr["entry_idx"])
                self.assertEqual(c_tr["exit_idx"], l_tr["exit_idx"])
                self.assertEqual(c_tr["side"], l_tr["side"])
                self.assertAlmostEqual(c_tr["ret_r"], l_tr["ret_r"], places=8)
                self.assertEqual(c_tr["exit_reason"], l_tr["exit_reason"])

    def test_17_report_numbers_all_present_in_json_and_engine_parity(self) -> None:
        """Test 17 (报告生成 & 零旧引擎依赖校验): Every number in rendered report exists in result JSON,
        `core_v1` has zero imports from `e08_backtest/engine.py` or `runs/*`, and `prepare_series` matches `engine.prepare_series`.
        """
        # 1. Verify zero forbidden imports in e08_backtest/core_v1/*.py
        core_dir = PROJECT_ROOT / "e08_backtest" / "core_v1"
        for py_file in core_dir.glob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn("engine", alias.name)
                        self.assertNotIn("runs", alias.name)
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertNotIn("engine", mod)
                    self.assertNotIn("runs", mod)

        # 2. Verify prepare_series parity with e08_backtest/engine.py
        from e08_backtest import engine as legacy_engine

        leg_prep = legacy_engine.prepare_series(self.ds_micro)
        for p in (3, 5, 10, 20, 35, 60):
            self.assertEqual(self.prep_micro["M"][p], leg_prep["M"][p])
        self.assertEqual(self.prep_micro["A"], leg_prep["A"])
        self.assertEqual(self.prep_micro["valid"], leg_prep["valid"])

        # 3. Verify report generator numbers are 100% sourced from result JSON
        sample_json: dict[str, Any] = {
            "title": "Core V1 Verification Report",
            "manifest": build_core_manifest("2026-11-09T15:00:00+08:00"),
            "account_summary": {
                "S3_K1_Stop14t_NoCRAll": {
                    "n": 1152,
                    "net2t_sum_r": 506.92,
                    "net2t_avg_r": 0.440,
                    "cluster_se_net2": 0.056,
                    "mtm_dd_net2": 21.35,
                    "mtm_sharpe": 2.41,
                    "equal_dd_net2t": 506.92,
                }
            },
            "by_pair": {
                "240m->60m": {
                    "strategy": {
                        "n": 310,
                        "sumR": 168.40,
                        "avgR": 0.543,
                        "net_1tick_sumR": 152.10,
                        "net_1tick_avgR": 0.491,
                        "net_2tick_sumR": 135.80,
                        "net_2tick_avgR": 0.438,
                    },
                    "flip": {"sumR": -92.15, "avgR": -0.297},
                    "random": {"p50_sumR": 24.50, "p50_avgR": 0.079, "z_avgR": 3.850},
                }
            },
        }
        md = render_markdown_report(sample_json)
        ok, missing = verify_report_numbers_in_json(md, sample_json)
        self.assertTrue(ok, f"Numbers in report not found in JSON: {missing}")

        # Verify numbers inside inline backticks (`...`) are NOT skipped and fail if absent from JSON
        tampered_md = md + "\n- Tampered inline backtick metric: `+98765.43` (`-4321.09R`)\n"
        ok_bad, missing_bad = verify_report_numbers_in_json(tampered_md, sample_json)
        self.assertFalse(ok_bad)
        self.assertIn("+98765.43", missing_bad)
        self.assertIn("-4321.09", missing_bad)


if __name__ == "__main__":
    unittest.main()
