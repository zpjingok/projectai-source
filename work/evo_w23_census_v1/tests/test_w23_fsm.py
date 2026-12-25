"""Comprehensive pure-stdlib unit tests for W23-G0 exact math, 4-family FSMs, mirror symmetry,
prior-year threshold isolation, clock-only left join, and capacity gating.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from typing import List, Tuple

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.binding import PRICE_SCALE, YEAR_START_SHANGHAI
from src.exact_math import (
    ExactMathError,
    additive_mirror_ohlc_int,
    compute_exact_indicators,
    compute_prior_year_sprint_thresholds,
    exact_quantile_ceil_0p9,
    naive_reference_ma_and_atr,
    scale_ohlc_series_exact,
    scale_price_exact,
)
from src.folds import (
    ClockJoinError,
    build_fold_mappings_for_events,
    compute_nonoverlap_t32,
    compute_sync_30d_distribution,
)
from src.summary import compute_g1_power_planning_curve, compute_synthetic_base_rate_block
from src.w23_fsm import (
    extract_r10_endpoints_for_segment,
    run_arc_synthetic,
    run_rail_switch_synthetic,
    run_s_bend_synthetic,
    run_segment_w23,
    run_sprint_synthetic,
)


class TestExactMathAndMirror(unittest.TestCase):
    def test_exact_price_scaling_and_residual_reject(self) -> None:
        self.assertEqual(scale_price_exact(450.1, PRICE_SCALE), 4501000)
        self.assertEqual(scale_price_exact(1234.5, PRICE_SCALE), 12345000)
        with self.assertRaises(ExactMathError) as ctx:
            scale_price_exact(100.12345, PRICE_SCALE)
        self.assertEqual(ctx.exception.code, "NONZERO_ROUNDING_RESIDUAL")
        with self.assertRaises(ExactMathError):
            scale_price_exact(0.0, PRICE_SCALE)
        with self.assertRaises(ExactMathError):
            scale_price_exact(-5.0, PRICE_SCALE)

    def test_full_ohlc_hand_computed_ma_atr_parity(self) -> None:
        # 100 bars with non-trivial oscillations & known tick decimals (0.1 / 0.5)
        closes = [round(500.0 + 0.5 * i + (3.5 if (i % 7 < 3) else -2.5) + 0.1 * (i % 4), 2) for i in range(100)]
        opens = [closes[i - 1] if i > 0 else closes[0] for i in range(100)]
        highs = [round(max(opens[i], closes[i]) + 1.5 + 0.1 * (i % 3), 2) for i in range(100)]
        lows = [round(min(opens[i], closes[i]) - 1.2 - 0.1 * (i % 2), 2) for i in range(100)]

        oi, hi, li, ci, _ = scale_ohlc_series_exact(opens, highs, lows, closes)
        inds = compute_exact_indicators(oi, hi, li, ci)
        ref = naive_reference_ma_and_atr(opens, highs, lows, closes)

        for i in range(100):
            if i < 19:
                self.assertIsNone(inds.g20_raw[i])
            else:
                g_exact = inds.g20_raw[i] / (20.0 * PRICE_SCALE)
                self.assertAlmostEqual(g_exact, ref["MA10"][i] - ref["MA20"][i], places=11)  # type: ignore[operator]
            if i < 34:
                self.assertIsNone(inds.h140_raw[i])
            else:
                h_exact = inds.h140_raw[i] / (140.0 * PRICE_SCALE)
                self.assertAlmostEqual(h_exact, ref["MA20"][i] - ref["MA35"][i], places=11)  # type: ignore[operator]
            if i < 60:
                self.assertIsNone(inds.sum_tr60[i])
            else:
                a_exact = inds.sum_tr60[i] / (60.0 * PRICE_SCALE)
                self.assertAlmostEqual(a_exact, ref["ATR60"][i], places=11)

    def test_positive_price_domain_mirror_and_invalid_breach(self) -> None:
        # Construct series with rich oscillations staying strictly inside (0, 2*C_t)
        n = 160
        closes = [1000.0 + 30.0 * math.sin(i / 6.0) + 12.0 * math.cos(i / 13.0) for i in range(n)]
        closes = [round(x, 2) for x in closes]
        opens = [closes[i - 1] if i > 0 else closes[0] for i in range(n)]
        highs = [round(max(opens[i], closes[i]) + 4.5, 2) for i in range(n)]
        lows = [round(min(opens[i], closes[i]) - 3.5, 2) for i in range(n)]

        oi, hi, li, ci, _ = scale_ohlc_series_exact(opens, highs, lows, closes)
        mo, mh, ml, mc, valid = additive_mirror_ohlc_int(oi, hi, li, ci, ci[-1])
        self.assertTrue(all(valid))

        inds_o = compute_exact_indicators(oi, hi, li, ci)
        inds_m = compute_exact_indicators(mo, mh, ml, mc)

        ts_o = [YEAR_START_SHANGHAI[2018] + 3600 * i for i in range(n)]
        ts_c = [t + 3600 for t in ts_o]
        act = [True] * n
        gaps = [False] * n
        th = {2018: (1, 4)}

        ev_o, _, diag_o = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="M|2018",
            open_ts=ts_o, close_ts=ts_c, active_mask=act, gap_break=gaps,
            inds=inds_o, theta_by_year=th, protocol_hash="p", source_hash="s",
        )
        ev_m, _, diag_m = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="M|2018",
            open_ts=ts_o, close_ts=ts_c, active_mask=act, gap_break=gaps,
            inds=inds_m, theta_by_year=th, protocol_hash="p", source_hash="s",
        )
        self.assertGreater(len(ev_o), 0)
        self.assertEqual(diag_o, diag_m)
        sig_o = sorted((e["bar"], -e["side"], e["event_type"], e["state_age"], e["both_rails_held"]) for e in ev_o)
        sig_m = sorted((e["bar"], e["side"], e["event_type"], e["state_age"], e["both_rails_held"]) for e in ev_m)
        self.assertEqual(sig_o, sig_m)

        # Out-of-positive-domain mirror MUST be marked invalid (NEVER clamped to 0)
        _, _, ml_bad, _, v_bad = additive_mirror_ohlc_int([250], [300], [200], [250], pivot_c_int=100)
        self.assertFalse(v_bad[0])
        self.assertEqual(ml_bad[0], -100)


class TestFourFamilyStateMachines(unittest.TestCase):
    def test_s_bend_counterexamples(self) -> None:
        # 1. Never turns positive -> observe only, 0 confirm
        r1 = run_s_bend_synthetic([1, 1, 1, 1], [1, 1, 1, 1], [3, 0, -1, -2])
        self.assertEqual(r1["observes"], [2])
        self.assertEqual(r1["confirms"], [])
        self.assertEqual(r1["unresolved_end"], 1)

        # 2. Rail breaks BEFORE turning positive -> cancelled; later positive turn does NOT attach to old observe
        r2 = run_s_bend_synthetic([1, 1, 0, 1, 1], [1, 1, 1, 1, 1], [3, 0, -1, 2, 3])
        self.assertEqual(r2["observes"], [2])
        self.assertEqual(r2["confirms"], [])
        self.assertEqual(r2["cancel_rail_break"], 1)

        # 3. Confirm locks until rail break; second dip without rail break does NOT re-emit; re-arms after rail break
        r3 = run_s_bend_synthetic(
            [1, 1, 1, 1, 1, 0, 1, 1, 1],
            [1, 1, 1, 1, 1, 1, 1, 1, 1],
            [2, 0, 2, 0, 2, 1, 2, -1, 3],
        )
        self.assertEqual(r3["observes"], [2, 8])
        self.assertEqual(r3["confirms"], [(2, 3), (8, 9)])

    def test_arc_counterexamples_and_full_ohlc_velocity_match(self) -> None:
        # Benchmark: velocity -4, -3, -2, -1, 0, +1 -> observe at 4, confirm at 6
        r1 = run_arc_synthetic([-4, -3, -2, -1, 0, 1])
        self.assertEqual(r1["observes"], [4])
        self.assertEqual(r1["confirms"], [(4, 6)])

        # Only two accelerations -> no observe
        r2 = run_arc_synthetic([-4, -3, -2, -2, 1])
        self.assertEqual(r2["observes"], [])
        self.assertEqual(r2["confirms"], [])

        # Accel < 0 while waiting cancels pending observation (later +1 must NOT attach!)
        r3 = run_arc_synthetic([-4, -3, -2, -1, -2, 1])
        self.assertEqual(r3["observes"], [4])
        self.assertEqual(r3["confirms"], [])
        self.assertEqual(r3["cancel_accel_neg"], 1)

        # Flat accel == 0 while waiting continues waiting until velocity crosses > 0
        r4 = run_arc_synthetic([-4, -3, -2, -1, -1, 2])
        self.assertEqual(r4["observes"], [4])
        self.assertEqual(r4["confirms"], [(4, 6)])

        # Full OHLC construction whose C[t] - C[t-20] equals [-4, -3, -2, -1, 0, +1] * PRICE_SCALE
        base_c = [1000] * 21
        # Append 6 bars where C[20+k] - C[k] = [-4, -3, -2, -1, 0, +1]
        diffs = [-4, -3, -2, -1, 0, 1]
        c_full = list(base_c)
        for k, d in enumerate(diffs):
            c_full.append(c_full[len(c_full) - 20] + d)
        o_int = [c * PRICE_SCALE for c in c_full]
        h_int = [(c + 2) * PRICE_SCALE for c in c_full]
        l_int = [(c - 2) * PRICE_SCALE for c in c_full]
        c_int = [c * PRICE_SCALE for c in c_full]
        inds = compute_exact_indicators(o_int, h_int, l_int, c_int)
        # Active bars start at index 21 (the first of the 6 velocity points: indices 21..26)
        ts_o = [YEAR_START_SHANGHAI[2018] + 3600 * i for i in range(len(c_int))]
        ts_c = [t + 3600 for t in ts_o]
        act = [i >= 21 for i in range(len(c_int))]
        evs, _, diag = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="ARC|OHLC",
            open_ts=ts_o, close_ts=ts_c, active_mask=act, gap_break=[False] * len(c_int),
            inds=inds, theta_by_year={2018: None}, protocol_hash="p", source_hash="s",
        )
        arc_long = [e for e in evs if e["family"] == "arc" and e["side"] == 1]
        # Index 21 is point 1 -> point 4 is index 24, point 6 is index 26!
        self.assertEqual([(e["event_type"], e["bar"]) for e in arc_long], [("arc_observe", 24), ("arc_confirm", 26)])
        self.assertIsNone(arc_long[0]["t_confirm"])
        self.assertIsNone(arc_long[0]["parent_event_id"])
        self.assertEqual(arc_long[1]["parent_event_id"], arc_long[0]["event_id"])
        self.assertEqual(arc_long[1]["state_age"], 2)
        self.assertEqual(diag["arc"]["observe"], 1)
        self.assertEqual(diag["arc"]["confirm"], 1)

    def test_sprint_breath_counterexamples_and_val_tamper_invariance(self) -> None:
        # 1. Continuous acceleration -> sprint observe only, 0 breath
        r1 = run_sprint_synthetic([(2, 10), (5, 10), (6, 10), (8, 10)], [1, 2, 3, 4], [1, 1, 1, 1], (5, 10))
        self.assertEqual(r1["observes"], [2])
        self.assertEqual(r1["breaths"], [])

        # 2. Breath rail held (both_rails_held=True vs False) & rail broken
        r2 = run_sprint_synthetic([(2, 10), (5, 10), (4, 10)], [1, 2, 1], [1, 1, 1], (5, 10))
        self.assertEqual(r2["breaths"][0]["event_type"], "sprint_breath_rail_held")
        self.assertTrue(r2["breaths"][0]["both_rails_held"])

        r2b = run_sprint_synthetic([(2, 10), (5, 10), (4, 10)], [1, 2, 1], [1, 1, 0], (5, 10))
        self.assertEqual(r2b["breaths"][0]["event_type"], "sprint_breath_rail_held")
        self.assertFalse(r2b["breaths"][0]["both_rails_held"])

        r3 = run_sprint_synthetic([(2, 10), (5, 10), (4, 10)], [1, 2, 0], [1, 1, 1], (5, 10))
        self.assertEqual(r3["breaths"][0]["event_type"], "sprint_breath_rail_broken")
        self.assertFalse(r3["breaths"][0]["both_rails_held"])

        # 3. Breath while r10 still >= theta stays LOCKED until r10 < theta
        r4 = run_sprint_synthetic(
            [(2, 10), (8, 10), (6, 10), (7, 10), (4, 10), (6, 10)],
            [1, 2, 3, 4, 3, 5],
            [1, 1, 1, 1, 1, 1],
            (5, 10),
        )
        # Bar 2 sprints (8/10>=5/10); bar 3 breathes (6/10 < 8/10, still >=5/10 -> LOCKED);
        # bar 4 (7/10) must NOT re-sprint; bar 5 (<5/10) unlocks; bar 6 sprints again!
        self.assertEqual(r4["observes"], [2, 6])
        self.assertEqual(len(r4["breaths"]), 1)

        # 4. g not expanding (g[t] <= g[t-1]) must NOT trigger sprint
        r5 = run_sprint_synthetic([(2, 10), (6, 10)], [5, 5], [1, 1], (5, 10))
        self.assertEqual(r5["observes"], [])

        # 5. Modifying or truncating validation year (2020) NEVER changes prior-year thresholds (2016..2020)
        pool_base = {
            2016: [(i, 10) for i in range(-10, 11)],
            2017: [(i, 10) for i in range(-5, 6)],
            2018: [(i, 10) for i in range(-8, 9)],
            2019: [(i, 10) for i in range(-6, 7)],
            2020: [(500, 10), (600, 10)],
        }
        pool_mut = dict(pool_base)
        pool_mut[2020] = [(-999, 10)]
        pool_trunc = {k: v for k, v in pool_base.items() if k < 2020}

        th_base = compute_prior_year_sprint_thresholds(pool_base, (2016, 2017, 2018, 2019, 2020))
        th_mut = compute_prior_year_sprint_thresholds(pool_mut, (2016, 2017, 2018, 2019, 2020))
        th_trunc = compute_prior_year_sprint_thresholds(pool_trunc, (2016, 2017, 2018, 2019, 2020))
        self.assertEqual(th_base[2016]["status"], "UNKNOWN_NO_PRIOR_YEAR")
        for yr in (2016, 2017, 2018, 2019, 2020):
            self.assertEqual(th_base[yr], th_mut[yr])
            self.assertEqual(th_base[yr], th_trunc[yr])

    def test_rail_switch_counterexamples(self) -> None:
        # Same-bar double cross rejected and counted separately
        r_dbl = run_rail_switch_synthetic([2, 0, 1], [2, 0, 1])
        self.assertEqual(r_dbl["observes"], [])
        self.assertEqual(r_dbl["same_bar_double_cross"], 1)

        # Recover, outer_break, conflict, and unresolved
        r_rec = run_rail_switch_synthetic([2, 0, -1, 1], [2, 2, 1, 1])
        self.assertEqual(r_rec["updates"], [(2, 4, "rail_switch_recover")])

        r_ob = run_rail_switch_synthetic([2, 0, -1], [2, 1, 0])
        self.assertEqual(r_ob["updates"], [(2, 3, "rail_switch_outer_break")])

        r_cf = run_rail_switch_synthetic([2, 0, 1], [2, 1, 0])
        self.assertEqual(r_cf["updates"], [(2, 3, "rail_switch_conflict")])

        r_un = run_rail_switch_synthetic([2, 0, -1, -2], [2, 2, 1, 1])
        self.assertEqual(r_un["observes"], [2])
        self.assertEqual(r_un["updates"], [])
        self.assertEqual(r_un["unresolved_end"], 1)

    def test_premain_no_state_inheritance_and_normal_holiday_no_reset(self) -> None:
        # Build 120 bars; insert a 10-day normal holiday timestamp jump (gap_break=False)
        # and verify state carries across holiday, whereas gap_break=True resets state!
        n = 120
        closes = [round(1000.0 + 0.5 * i, 2) for i in range(60)] + [round(1030.0 - 0.8 * k, 2) for k in range(30)] + [round(1006.0 + 1.2 * k, 2) for k in range(30)]
        opens = [closes[i - 1] if i > 0 else closes[0] for i in range(n)]
        highs = [round(max(opens[i], closes[i]) + 2.0, 2) for i in range(n)]
        lows = [round(min(opens[i], closes[i]) - 2.0, 2) for i in range(n)]
        oi, hi, li, ci, _ = scale_ohlc_series_exact(opens, highs, lows, closes)

        # Normal 10-day holiday between bar 62 and 63 (gap_break=False)
        ts_o = [YEAR_START_SHANGHAI[2018] + 3600 * i + (10 * 86400 if i >= 63 else 0) for i in range(n)]
        ts_c = [t + 3600 for t in ts_o]
        inds_hol = compute_exact_indicators(oi, hi, li, ci, gap_break=[False] * n)
        evs_hol, _, _ = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="HOL",
            open_ts=ts_o, close_ts=ts_c, active_mask=[True] * n, gap_break=[False] * n,
            inds=inds_hol, theta_by_year={2018: (1, 2)}, protocol_hash="p", source_hash="s",
        )
        # Same timestamps without holiday jump -> MUST yield identical event bar indices & types!
        ts_o_no = [YEAR_START_SHANGHAI[2018] + 3600 * i for i in range(n)]
        ts_c_no = [t + 3600 for t in ts_o_no]
        evs_no, _, _ = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="HOL",
            open_ts=ts_o_no, close_ts=ts_c_no, active_mask=[True] * n, gap_break=[False] * n,
            inds=inds_hol, theta_by_year={2018: (1, 2)}, protocol_hash="p", source_hash="s",
        )
        self.assertEqual(
            [(e["bar"], e["side"], e["event_type"]) for e in evs_hol],
            [(e["bar"], e["side"], e["event_type"]) for e in evs_no],
        )

        # Future price mutation strictly after bar 80 MUST NOT alter any event at bar <= 80!
        ci_fut = list(ci[:81]) + [c + 500 * PRICE_SCALE for c in ci[81:]]
        oi_fut = list(oi[:81]) + [o + 500 * PRICE_SCALE for o in oi[81:]]
        hi_fut = list(hi[:81]) + [h + 500 * PRICE_SCALE for h in hi[81:]]
        li_fut = list(li[:81]) + [l + 500 * PRICE_SCALE for l in li[81:]]
        inds_fut = compute_exact_indicators(oi_fut, hi_fut, li_fut, ci_fut, gap_break=[False] * n)
        evs_fut, _, _ = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="HOL",
            open_ts=ts_o_no, close_ts=ts_c_no, active_mask=[True] * n, gap_break=[False] * n,
            inds=inds_fut, theta_by_year={2018: (1, 2)}, protocol_hash="p", source_hash="s",
        )
        self.assertEqual(
            [e for e in evs_no if e["bar"] <= 80],
            [e for e in evs_fut if e["bar"] <= 80],
        )

        # Explicit E01 gap_break at bar 63 resets indicators & state machines
        gb = [i == 63 for i in range(n)]
        inds_gb = compute_exact_indicators(oi, hi, li, ci, gap_break=gb)
        evs_gb, clks_gb, _ = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="GB",
            open_ts=ts_o_no, close_ts=ts_c_no, active_mask=[True] * n, gap_break=gb,
            inds=inds_gb, theta_by_year={2018: (1, 2)}, protocol_hash="p", source_hash="s",
        )
        self.assertEqual(clks_gb[62]["continuity_run_id"], 0)
        self.assertEqual(clks_gb[63]["continuity_run_id"], 1)
        # No events can fire on bar 63..83 because MA20/MA35 indicators reset at gap_break=63
        self.assertEqual([e for e in evs_gb if 63 <= e["bar"] <= 83], [])

        # Pre-main bars (0..75 non-active) MUST NOT emit events or leak pending state into active bars >= 76
        act_late = [i >= 76 for i in range(n)]
        evs_late, _, _ = run_segment_w23(
            symbol="CZCE.OI", contract="CZCE.OI805", segment_key="PREMAIN",
            open_ts=ts_o_no, close_ts=ts_c_no, active_mask=act_late, gap_break=[False] * n,
            inds=inds_hol, theta_by_year={2018: (1, 2)}, protocol_hash="p", source_hash="s",
        )
        obs_ids = {e["event_id"] for e in evs_late if e["stage"] == "observe"}
        for e in evs_late:
            self.assertGreaterEqual(e["bar"], 76)
            if e["stage"] != "observe":
                self.assertIn(e["parent_event_id"], obs_ids)


class TestClockJoinAndCapacity(unittest.TestCase):
    def test_clock_join_rejects_price_column_and_enforces_h32_plus4_purge(self) -> None:
        # Build synthetic clock spanning late 2019 -> early 2020 (100 bars)
        start_ts = YEAR_START_SHANGHAI[2020] - 50 * 3600
        clock_rows = []
        for i in range(100):
            ct = start_ts + (i + 1) * 3600
            yr = 2019 if ct < YEAR_START_SHANGHAI[2020] else 2020
            clock_rows.append(
                {
                    "symbol": "CZCE.OI",
                    "contract": "CZCE.OI005",
                    "segment_key": "SEG_BOUND",
                    "bar": i,
                    "open_ts": ct - 3600,
                    "close_ts": ct,
                    "year": yr,
                    "fold": "train_2016_2019" if yr == 2019 else "val_2020",
                    "is_active_main": True,
                    "gap_break": False,
                    "continuity_run_id": 0,
                    "has_atr60": True,
                    "prefix_s_bend": True,
                    "prefix_arc": True,
                    "prefix_sprint_breath": True,
                    "prefix_rail_switch": True,
                    "prior_year_theta_known": True,
                }
            )

        # Bar 10 -> bar 46 (ct = start + 47*3600 < start + 50*3600 = 2020 start) -> ELIGIBLE_FOLD
        # Bar 15 -> H32 at bar 47 (< 2020), H36 at bar 51 (>= 2020) -> REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER
        # Bar 25 -> H32 at bar 57 (>= 2020) -> REJ_FOLD_TRAIN_H32_CROSSES_VAL_START
        def _mk_ev(eid: str, bar_i: int) -> dict:
            ct = clock_rows[bar_i]["close_ts"]
            return {
                "event_id": eid,
                "symbol": "CZCE.OI",
                "contract": "CZCE.OI005",
                "segment_key": "SEG_BOUND",
                "bar": bar_i,
                "side": 1,
                "year": clock_rows[bar_i]["year"],
                "family": "s_bend",
                "stage": "observe",
                "event_type": "s_bend_observe",
                "available_at": ct,
                "availability_mask": {"atr60": True},
            }

        evs = [_mk_ev("e_ok", 10), _mk_ev("e_buf", 15), _mk_ev("e_cross", 25)]
        _, fold_rows = build_fold_mappings_for_events(evs, clock_rows)
        o20 = {r["event_id"]: r["status"] for r in fold_rows if r["fold_id"] == "outer_2020_train"}
        self.assertEqual(o20["e_ok"], "ELIGIBLE_FOLD")
        self.assertEqual(o20["e_buf"], "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER")
        self.assertEqual(o20["e_cross"], "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START")

        # Price column injected into clock_rows MUST be rejected immediately
        bad_clock = [dict(clock_rows[0], close=1000.0)]
        with self.assertRaises(ClockJoinError) as ctx:
            build_fold_mappings_for_events([evs[0]], bad_clock)
        self.assertEqual(ctx.exception.code, "FORBIDDEN_PRICE_OR_OUTCOME_COLUMN")

    def test_expired_contract_h32_without_h36_active_clock_4bar_buffer(self) -> None:
        # BLOCKER-W23G0-01 regression test:
        # Contract A expires immediately at bar 32 (so bar 0 has has_h32=True, has_h36=False!).
        # Contract B (same symbol) adds active bars strictly in (t_h32, bound_start):
        # - Case 1: >= 4 active bars in (t_h32, bound_start) -> MUST be ELIGIBLE_FOLD.
        # - Case 2: < 4 (3) active bars in (t_h32, bound_start) -> MUST be REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER.
        def _mk_case(n_active_after_t32: int) -> str:
            bound_2020 = YEAR_START_SHANGHAI[2020]
            # Place t_h32 at bound_2020 - (n_active_after_t32 + 1) * 3600
            t_h32 = bound_2020 - (n_active_after_t32 + 1) * 3600
            t0 = t_h32 - 32 * 3600
            clock_rows = []
            for i in range(33):  # bars 0..32 ONLY -> bar 0 has has_h32=True, has_h36=False!
                ct = t0 + i * 3600
                clock_rows.append(
                    {
                        "symbol": "CZCE.OI",
                        "contract": "CZCE.OI909",
                        "segment_key": "SEG_OLD",
                        "bar": i,
                        "open_ts": ct - 3600,
                        "close_ts": ct,
                        "year": 2019,
                        "fold": "train_2016_2019",
                        "is_active_main": True,
                        "gap_break": False,
                        "continuity_run_id": 0,
                        "has_atr60": True,
                        "prefix_s_bend": True,
                        "prefix_arc": True,
                        "prefix_sprint_breath": True,
                        "prefix_rail_switch": True,
                        "prior_year_theta_known": True,
                    }
                )
            for j in range(n_active_after_t32):
                ct = t_h32 + (j + 1) * 3600
                clock_rows.append(
                    {
                        "symbol": "CZCE.OI",
                        "contract": "CZCE.OI001",
                        "segment_key": "SEG_NEXT",
                        "bar": j,
                        "open_ts": ct - 3600,
                        "close_ts": ct,
                        "year": 2019,
                        "fold": "train_2016_2019",
                        "is_active_main": True,
                        "gap_break": False,
                        "continuity_run_id": 0,
                        "has_atr60": True,
                        "prefix_s_bend": True,
                        "prefix_arc": True,
                        "prefix_sprint_breath": True,
                        "prefix_rail_switch": True,
                        "prior_year_theta_known": True,
                    }
                )
            ev = {
                "event_id": "e_exp",
                "symbol": "CZCE.OI",
                "contract": "CZCE.OI909",
                "segment_key": "SEG_OLD",
                "bar": 0,
                "side": 1,
                "year": 2019,
                "family": "s_bend",
                "stage": "observe",
                "event_type": "s_bend_observe",
                "available_at": t0,
                "availability_mask": {"atr60": True},
            }
            covs, frows = build_fold_mappings_for_events([ev], clock_rows)
            self.assertTrue(covs[0]["has_h32"])
            self.assertFalse(covs[0]["has_h36"])
            o20 = [r for r in frows if r["fold_id"] == "outer_2020_train"]
            return o20[0]["status"]

        self.assertEqual(_mk_case(4), "ELIGIBLE_FOLD")
        self.assertEqual(_mk_case(10), "ELIGIBLE_FOLD")
        self.assertEqual(_mk_case(3), "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER")
        self.assertEqual(_mk_case(0), "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER")

    def test_nonoverlap_t32_and_capacity_formulas(self) -> None:
        t0 = YEAR_START_SHANGHAI[2020] + 3600
        items = [
            {"event_id": "e1", "symbol": "CZCE.OI", "close_ts": t0, "t_h32": t0 + 32 * 3600, "side": 1},
            # Same symbol, opposite side, inside [t0, t0+32] -> must be locked out!
            {"event_id": "e2", "symbol": "CZCE.OI", "close_ts": t0 + 10 * 3600, "t_h32": t0 + 42 * 3600, "side": -1},
            # Same symbol, at exact t0+32 -> still inclusive locked out!
            {"event_id": "e3", "symbol": "CZCE.OI", "close_ts": t0 + 32 * 3600, "t_h32": t0 + 64 * 3600, "side": 1},
            # Same symbol, at t0+33 -> accepted!
            {"event_id": "e4", "symbol": "CZCE.OI", "close_ts": t0 + 33 * 3600, "t_h32": t0 + 65 * 3600, "side": -1},
            # Different symbol -> independent!
            {"event_id": "e5", "symbol": "DCE.jm", "close_ts": t0 + 5 * 3600, "t_h32": t0 + 37 * 3600, "side": 1},
        ]
        res = compute_nonoverlap_t32(items)
        self.assertEqual(res["n_nonoverlap_t32"], 3)
        self.assertEqual(res["by_symbol"], {"CZCE.OI": 2, "DCE.jm": 1})

        # Feasible base-rate interval: n < 200 -> empty; n == 500 -> [0.2, 0.8]
        b199 = compute_synthetic_base_rate_block(199)
        self.assertEqual(b199["feasible_base_rate_interval"], [])
        b500 = compute_synthetic_base_rate_block(500)
        self.assertEqual(b500["feasible_base_rate_interval"], [0.2, 0.8])
        self.assertAlmostEqual(b500["by_base_rate"]["0.2"]["margin_pos_100"], 0.0, places=12)
        self.assertAlmostEqual(b500["by_base_rate"]["0.5"]["min_class_margin_100"], 150.0, places=12)

        # G1 SE_max curve m=15 check
        curve = compute_g1_power_planning_curve((15,))
        self.assertTrue(curve[0]["is_w_family_lower_bound"])
        self.assertAlmostEqual(curve[0]["se_max"], 0.010 / (curve[0]["z_alpha"] + curve[0]["z_power_80"]), places=12)


if __name__ == "__main__":
    unittest.main()
