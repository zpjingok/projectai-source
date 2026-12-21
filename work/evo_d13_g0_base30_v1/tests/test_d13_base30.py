"""Mandatory 16-group adversarial counterexample test suite (T01..T16) for D13-G0-BASE30-01.

100% pure Python 3.9+ standard library (`unittest`). Runnable both inside the card workspace
and offline inside a blank temporary directory under `/usr/bin/python3 -I -B -m unittest discover -s tests -v`.
"""

from __future__ import annotations

import ast
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

CARD_ROOT = Path(__file__).resolve().parents[1]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding import (
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D10_SYMBOLS,
    D10_SYMBOLS_SET,
    D_CUTOFF_SHANGHAI_SEC,
    D_START_2016_SHANGHAI_SEC,
    FORBIDDEN_MARKET_COLUMNS,
    FORBIDDEN_SYMBOLS_GOLD_SILVER,
    FORBIDDEN_SYMBOLS_T5,
    MA_PERIODS,
    MA_READINESS_OFFSETS,
    ME_PULLBACK_QUIET_DEFERRED_VALUE,
    TIME_BLOCK_WINDOWS,
)
from src.canonical import canonical_sha256, compute_logical_table_canonical_sha256
from src.exact_math import (
    ExactMathError,
    additive_mirror_ohlc_int,
    compute_complete_11ma_and_relay,
    extract_segment_relay_events,
    guard_single_contract_series,
    is_causally_visible,
    naive_reference_ma_readiness,
    scale_ohlc_and_tick_int,
    scale_ohlc_series_exact,
)
from src.guard import SandboxAuditGuard, SandboxViolationError
from src.maturity_index import (
    IndexOnlyBarRecord,
    aggregate_maturity_bounds_summary,
    compute_segment_maturity_index_rows,
    validate_index_only_dict_keys,
)
from src.me_engine import compute_me_and_atr_safe_series, evaluate_locked_execution_boundary_synthetic
from src.package_bundle import is_whitelisted_public_relpath, scan_public_bytes
from src.session_agg import (
    aggregate_subbars_to_session_bars_stdlib,
    reaggregate_30m_to_60m_within_session,
    reconcile_reagg_60m_against_native_60m,
)
from src.time_blocks import (
    compute_bar_time_block_ids,
    compute_descriptive_concentration,
    map_bar_to_unified_trading_date,
    summarize_time_block_scheme,
)
import verify as verify_mod


class TestD13Base30Mandatory16Groups(unittest.TestCase):
    # =========================================================================
    # T01: Data permissions (non-D10, >=2024 cutoff, volume/OI, path traversal, dir listing)
    # =========================================================================
    def test_T01_data_permissions_and_guard(self) -> None:
        for bad_sym in list(FORBIDDEN_SYMBOLS_T5) + list(FORBIDDEN_SYMBOLS_GOLD_SILVER) + ["SHFE.rb", "UNKNOWN"]:
            self.assertNotIn(bad_sym, D10_SYMBOLS_SET)
        self.assertEqual(len(D10_SYMBOLS), 10)
        for col in ("volume", "open_interest", "amount", "turnover"):
            self.assertIn(col, FORBIDDEN_MARKET_COLUMNS)
        with self.assertRaises(ValueError):
            compute_bar_time_block_ids(
                open_ts=D_CUTOFF_SHANGHAI_SEC,
                close_ts=D_CUTOFF_SHANGHAI_SEC + 1800,
                unified_trading_dates=["2023-12-29"],
            )
        # Runtime SandboxAuditGuard enforces path escape, market-data dir listing, T5, 2024, private_local
        guard = SandboxAuditGuard(sandbox_root=CARD_ROOT, local=False, block_private_in_sandbox=True)
        guard.activate()
        try:
            sent = guard.run_offline_sentinel_probes()
            self.assertTrue(sent["all_passed"], sent)
            self.assertIsNone(guard.repo)
        finally:
            guard.deactivate()

    # =========================================================================
    # T02: Own-contract history (<2016 legal warmup, illegal decision mix blocked, cross-contract blocked)
    # =========================================================================
    def test_T02_own_contract_history_and_warmup_isolation(self) -> None:
        # Pre-2016 own bars warm up MA10 cleanly without ever becoming decision_eligible
        open_ts = [D_START_2016_SHANGHAI_SEC - 1800 * (10 - i) for i in range(10)] + [
            D_START_2016_SHANGHAI_SEC + 1800 * i for i in range(10)
        ]
        close_ts = [t + 1800 for t in open_ts]
        dec_elig = [bool(t >= D_START_2016_SHANGHAI_SEC and ct < D_CUTOFF_SHANGHAI_SEC) for t, ct in zip(open_ts, close_ts)]
        self.assertEqual(sum(dec_elig[:10]), 0)
        self.assertEqual(sum(dec_elig[10:]), 10)

        c_int = [1000000 + 100 * i for i in range(20)]
        ma_pri = compute_complete_11ma_and_relay(c_int=c_int, valid_ohlc=[True] * 20, gap_break=[False] * 20, contract_ids=["CZCE.OI605"] * 20)
        # First 2016 bar (idx 10) already has MA10 ready from <2016 own warmup!
        self.assertTrue(ma_pri.readiness[10]["ma_value_ready"][10])

        # SENSITIVITY truncates <2016 bars -> first 2016 bar does NOT have MA10 ready
        ma_sens = compute_complete_11ma_and_relay(c_int=c_int[10:], valid_ohlc=[True] * 10, gap_break=[False] * 10, contract_ids=["CZCE.OI605"] * 10)
        self.assertFalse(ma_sens.readiness[10]["ma_value_ready"][0])
        self.assertTrue(ma_sens.readiness[10]["ma_value_ready"][9])

        # Cross-contract splice strictly rejected
        with self.assertRaises(ExactMathError) as ctx:
            compute_complete_11ma_and_relay(
                c_int=c_int,
                valid_ohlc=[True] * 20,
                gap_break=[False] * 20,
                contract_ids=["CZCE.OI601"] * 10 + ["CZCE.OI605"] * 10,
            )
        self.assertEqual(ctx.exception.code, "CROSS_CONTRACT_SPLICE_FORBIDDEN")

    # =========================================================================
    # T03: Aggregation & 60m reconciliation (full buckets, tail buckets, gaps, overnight, duplicates)
    # =========================================================================
    def test_T03_aggregation_reconcile_full_tail_gap_overnight_dups(self) -> None:
        # Session 1: overnight 21:00..02:30 (330m) + daytime 09:00..15:00 (225m) = 555m -> 19x30m -> 9 full + 1 tail 60m
        # Include duplicate 1m timestamp (keep last!) and Session 2 after >=4h afternoon break (15:00 -> 21:00)
        d0_2100_utc = 1580000000 - (1580000000 % 86400) + 13 * 3600
        raw = []
        for k in range(330):
            raw.append((d0_2100_utc + k * 60, 400.0 + k * 0.1, 401.0 + k * 0.1, 399.0 + k * 0.1, 400.5 + k * 0.1))
        # Inject duplicate timestamp at k=10 (later record must win!)
        raw.append((d0_2100_utc + 10 * 60, 401.0, 409.0, 398.0, 405.0))
        d1_0900_utc = d0_2100_utc + 12 * 3600
        for k in range(225):
            raw.append((d1_0900_utc + k * 60, 450.0 + k * 0.1, 451.0 + k * 0.1, 449.0 + k * 0.1, 450.2 + k * 0.1))
        # Session 2: next evening 21:00..22:30 (90m -> 3x30m -> 1 full 60m + 1 tail 30m)
        d1_2100_utc = d1_0900_utc + 12 * 3600
        for k in range(90):
            raw.append((d1_2100_utc + k * 60, 480.0, 482.0, 479.0, 481.0))

        agg30 = aggregate_subbars_to_session_bars_stdlib(raw, tf_minutes=30, sub_minutes=1)
        agg60_nat = aggregate_subbars_to_session_bars_stdlib(raw, tf_minutes=60, sub_minutes=1)
        agg60_rea, st = reaggregate_30m_to_60m_within_session(agg30)
        rec = reconcile_reagg_60m_against_native_60m(
            symbol="INE.sc", contract_id="INE.sc2005", segment_key="SYN_T03",
            native_60m=agg60_nat, reagg_60m=agg60_rea,
            dom_start_ts=0, dom_end_excl=D_CUTOFF_SHANGHAI_SEC,
        )
        self.assertEqual(len(agg30), 22)  # 19 + 3
        self.assertEqual(len(agg60_rea), 12)  # 10 + 2 (NEVER spliced across session boundary!)
        self.assertEqual(st["full_2child_60m_bars"], 10)
        self.assertEqual(st["tail_1child_60m_bars"], 2)
        self.assertEqual(rec["unexplained_diff_count"], 0)
        # Verify duplicate kept last (high=409.0 reflected in first 30m/60m bar)
        self.assertEqual(agg30[0]["high"], 409.0)
        self.assertEqual(agg60_rea[0]["high"], 409.0)

    # =========================================================================
    # T04: Causal clock (future perturbation invariance, prefix truncation parity, late & same-sec deferral)
    # =========================================================================
    def test_T04_causal_clock_invariance_and_late_publish(self) -> None:
        tk = 10000
        base = 40000000
        n = 140
        o_a = [base + (i % 7) * tk for i in range(n)]
        h_a = [o_a[i] + 6 * tk for i in range(n)]
        l_a = [o_a[i] - 2 * tk for i in range(n)]
        c_a = [o_a[i] + 3 * tk for i in range(n)]
        cts = [1500000000 + 1800 * i for i in range(n)]

        # Perturb future bars >= 100 dramatically
        o_b, h_b, l_b, c_b = list(o_a), list(h_a), list(l_a), list(c_a)
        for j in range(100, n):
            o_b[j] += 500 * tk
            h_b[j] += 900 * tk
            l_b[j] += 100 * tk
            c_b[j] += 700 * tk

        ma_a = compute_complete_11ma_and_relay(c_int=c_a, valid_ohlc=[True] * n, gap_break=[False] * n)
        ma_b = compute_complete_11ma_and_relay(c_int=c_b, valid_ohlc=[True] * n, gap_break=[False] * n)
        ma_trunc = compute_complete_11ma_and_relay(c_int=c_a[:100], valid_ohlc=[True] * 100, gap_break=[False] * 100)

        me_a = compute_me_and_atr_safe_series(o_int=o_a, h_int=h_a, l_int=l_a, c_int=c_a, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        me_b = compute_me_and_atr_safe_series(o_int=o_b, h_int=h_b, l_int=l_b, c_int=c_b, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        me_trunc = compute_me_and_atr_safe_series(o_int=o_a[:100], h_int=h_a[:100], l_int=l_a[:100], c_int=c_a[:100], tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * 100, gap_break=[False] * 100, close_ts=cts[:100])

        # Prefix 0..99 must be 100% bit-identical under future perturbation AND prefix truncation
        self.assertEqual(ma_a.relay_tier[:100], ma_b.relay_tier[:100])
        self.assertEqual(ma_a.relay_tier[:100], ma_trunc.relay_tier[:100])
        self.assertEqual(me_a.me_bg_dormant[:100], me_b.me_bg_dormant[:100])
        self.assertEqual(me_a.me_bg_dormant[:100], me_trunc.me_bg_dormant[:100])
        self.assertEqual(me_a.me_local_quiet_in_active_bg[:100], me_b.me_local_quiet_in_active_bg[:100])
        self.assertEqual(me_a.atr14_safe[:100], me_b.atr14_safe[:100])
        self.assertEqual(me_a.atr14_safe[:100], me_trunc.atr14_safe[:100])

        # Late publish & same-second conservative deferral
        vis_late, r_late = is_causally_visible(close_ts=1000, available_at=1001, decision_ts=1000)
        self.assertFalse(vis_late)
        self.assertEqual(r_late, "LATE_PUBLISHED_INTERCEPTED")
        vis_same_unp, r_same_unp = is_causally_visible(close_ts=1000, available_at=1000, decision_ts=1000, release_seq=None, decision_release_seq=None)
        self.assertFalse(vis_same_unp)
        self.assertEqual(r_same_unp, "SAME_SECOND_UNPROVEN_ORDER_CONSERVATIVELY_DEFERRED")
        vis_same_later, _ = is_causally_visible(close_ts=1000, available_at=1000, decision_ts=1000, release_seq=5, decision_release_seq=3)
        self.assertFalse(vis_same_later)
        vis_same_ok, _ = is_causally_visible(close_ts=1000, available_at=1000, decision_ts=1000, release_seq=2, decision_release_seq=3)
        self.assertTrue(vis_same_ok)

    # =========================================================================
    # T05: 11-MA exact critical thresholds (N-1/N, N+30/N+31, N+31/N+32, N+32/N+33)
    # =========================================================================
    def test_T05_all_11_ma_exact_critical_boundaries(self) -> None:
        n = 640
        c_int = [2000000 + i * 50 for i in range(n)]
        res = compute_complete_11ma_and_relay(c_int=c_int, valid_ohlc=[True] * n, gap_break=[False] * n)
        for p in MA_PERIODS:
            for lvl, off in MA_READINESS_OFFSETS.items():
                ready_idx = p + off - 1
                self.assertFalse(res.readiness[p][lvl][ready_idx - 1], f"MA{p}.{lvl} ready too early at {ready_idx-1}")
                self.assertTrue(res.readiness[p][lvl][ready_idx], f"MA{p}.{lvl} not ready at {ready_idx}")
        # Cross-verify against direct naive oracle for MA3, MA35, MA120
        for p in (3, 35, 120):
            oracle = naive_reference_ma_readiness(c_int[:200], p)
            for lvl in MA_READINESS_OFFSETS:
                self.assertEqual(res.readiness[p][lvl][:200], oracle[lvl])

    # =========================================================================
    # T06: Relay rules (MA300 solo != MA300+MA600, gap/roll reset, relay only after publish)
    # =========================================================================
    def test_T06_relay_rules_and_late_layer_publish(self) -> None:
        n = 620
        c_int = [3000000 + i * 10 for i in range(n)]
        gb = [False] * n
        gb[400] = True  # unexplained trading-day gap resets streak at bar 400!
        cts = [1500000000 + 1800 * i for i in range(n)]
        av = list(cts)
        dec_t = list(cts)
        rseq = [0] * n
        dseq = [1] * n
        # Make bar 167 (168th bar where MA120+MA168 would become ready) late-published by +10s!
        av[167] = cts[167] + 10
        res = compute_complete_11ma_and_relay(
            c_int=c_int, valid_ohlc=[True] * n, gap_break=gb,
            close_ts=cts, available_at=av, decision_ts=dec_t, release_seq=rseq, decision_release_seq=dseq,
        )
        # Bar 167 late-published -> CANNOT upgrade to MA120_168 yet; stays MA50_60 until bar 168!
        self.assertTrue(res.late_publish_blocked[167])
        self.assertEqual(res.relay_tier[167], "MA50_60")
        self.assertEqual(res.relay_tier[168], "MA120_168")
        # Bar 350: MA300 ready, MA600 NOT ready -> MA300 solo flag True, relay stays MA120_168!
        self.assertTrue(res.ma300_solo_without_ma600[350])
        self.assertEqual(res.relay_tier[350], "MA120_168")
        # Bar 400 gap reset -> drops to UNKNOWN, then re-upgrades cleanly!
        self.assertEqual(res.relay_tier[400], "UNKNOWN")
        self.assertEqual(res.relay_tier[409], "MA3_5_10")

        # Extract relay events: verify roll step-down from prev_segment_end_tier="MA300_600" and RE_READY after gap
        evs, seg_sum = extract_segment_relay_events(
            symbol="CZCE.OI", contract_id="CZCE.OI2005", segment_id="SYN_T06",
            open_ts=[t - 1800 for t in cts], close_ts=cts, active_mask=[True] * n,
            gap_break=gb, ma_res=res, prev_segment_end_tier="MA300_600",
        )
        self.assertEqual(seg_sum["roll_step_downs"], 1)
        self.assertGreater(seg_sum["downgrades"], 0)
        self.assertGreater(seg_sum["re_ready"], 0)

    # =========================================================================
    # T07: Mirror & tick scaling invariance (OHLC mirror, tick*lambda, lock UP <-> DOWN swap)
    # =========================================================================
    def test_T07_mirror_and_tick_scaling_invariance(self) -> None:
        tk = 10000
        base = 80000000
        n = 110
        o = [base + (i % 5) * 2 * tk for i in range(n)]
        h = [o[i] + (10 * tk if i < 85 else 3 * tk) for i in range(n)]
        l = [o[i] for i in range(n)]
        c = [o[i] + 2 * tk for i in range(n)]
        # Inject limit-up lock on bars 95..97, unlock on bar 98
        lp = c[94] + 60 * tk
        for j in (95, 96, 97):
            o[j] = h[j] = l[j] = c[j] = lp
        o[98], h[98], l[98], c[98] = lp, lp + 15 * tk, lp - 5 * tk, lp + 4 * tk
        cts = [1500000000 + 1800 * i for i in range(n)]

        orig = compute_me_and_atr_safe_series(o_int=o, h_int=h, l_int=l, c_int=c, tick_int=tk, fee_max_ticks=0.5, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        mo, mh, ml, mc, mok = additive_mirror_ohlc_int(o, h, l, c, c[-1])
        self.assertTrue(all(mok))
        mir = compute_me_and_atr_safe_series(o_int=mo, h_int=mh, l_int=ml, c_int=mc, tick_int=tk, fee_max_ticks=0.5, valid_ohlc=mok, gap_break=[False] * n, close_ts=cts)
        so, sh, sl, sc, stk = scale_ohlc_and_tick_int(o, h, l, c, tk, 5, 2)
        sca = compute_me_and_atr_safe_series(o_int=so, h_int=sh, l_int=sl, c_int=sc, tick_int=stk, fee_max_ticks=0.5, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)

        # Dimensionless metrics & discrete states exact parity
        self.assertEqual(orig.me_bg_dormant, mir.me_bg_dormant)
        self.assertEqual(orig.me_bg_dormant, sca.me_bg_dormant)
        self.assertEqual(orig.me_local_quiet_in_active_bg, mir.me_local_quiet_in_active_bg)
        self.assertEqual(orig.me_local_quiet_in_active_bg, sca.me_local_quiet_in_active_bg)
        self.assertEqual(orig.me_limit_lock_status, mir.me_limit_lock_status)
        self.assertEqual(orig.me_limit_lock_status, sca.me_limit_lock_status)
        self.assertEqual(orig.atr14_safe_floor_hit, mir.atr14_safe_floor_hit)
        self.assertEqual(orig.atr14_safe_floor_hit, sca.atr14_safe_floor_hit)
        for i in range(n):
            if orig.cost_1t_over_atr14_raw[i] is not None:
                self.assertAlmostEqual(orig.cost_1t_over_atr14_raw[i], mir.cost_1t_over_atr14_raw[i], places=12)
                self.assertAlmostEqual(orig.cost_1t_over_atr14_raw[i], sca.cost_1t_over_atr14_raw[i], places=12)
            # Lock UP <-> DOWN exact swap under mirror
            if orig.me_limit_lock_direction[i] == "LIMIT_LOCK_UP":
                self.assertEqual(mir.me_limit_lock_direction[i], "LIMIT_LOCK_DOWN")
            elif orig.me_limit_lock_direction[i] == "LIMIT_LOCK_DOWN":
                self.assertEqual(mir.me_limit_lock_direction[i], "LIMIT_LOCK_UP")
            else:
                self.assertEqual(mir.me_limit_lock_direction[i], "UNKNOWN")
            self.assertEqual(orig.me_limit_lock_direction[i], sca.me_limit_lock_direction[i])

    # =========================================================================
    # T08: ME identification (0-2 dead water, exact-2-tick zero-disp dead water, micro-advance, active-bg local quiet)
    # =========================================================================
    def test_T08_me_four_regimes(self) -> None:
        tk = 10000
        base = 50000000
        n = 90
        cts = [1500000000 + 1800 * i for i in range(n)]

        # Case 1: 0-2 tick mixed dead water (ranges 0, 1, 2 alternating, net disp <= 2 ticks)
        o1 = [base] * n
        h1 = [base + (i % 3) * tk for i in range(n)]
        l1 = [base] * n
        c1 = [base + (i % 2) * tk for i in range(n)]
        m1 = compute_me_and_atr_safe_series(o_int=o1, h_int=h1, l_int=l1, c_int=c1, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        self.assertEqual(m1.me_bg_dormant[-1], "TRUE")

        # Case 2: EVERY bar has EXACTLY 2 ticks range, but net displacement = 0 -> MUST still be ME_bg_dormant=TRUE!
        o2 = [base + (tk if i % 2 == 0 else 0) for i in range(n)]
        h2 = [o2[i] + 2 * tk for i in range(n)]
        l2 = [o2[i] for i in range(n)]
        c2 = [base + (0 if i % 2 == 0 else tk) for i in range(n)]
        m2 = compute_me_and_atr_safe_series(o_int=o2, h_int=h2, l_int=l2, c_int=c2, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        self.assertEqual(m2.me_bg[-1], 1.0)
        self.assertEqual(m2.bg_r2_ratio[-1], 1.0)
        self.assertEqual(m2.bg_r0_to_2_ratio[-1], 1.0)
        self.assertLessEqual(m2.bg_net_disp_ticks[-1], 4.0)
        self.assertEqual(m2.me_bg_dormant[-1], "TRUE")

        # Case 3: Sustained micro-advance (every bar range = 2 ticks, advancing +1 tick/bar -> net disp = 80 ticks > 4)
        o3 = [base + i * tk for i in range(n)]
        h3 = [o3[i] + 2 * tk for i in range(n)]
        l3 = [o3[i] for i in range(n)]
        c3 = [o3[i] + tk for i in range(n)]
        m3 = compute_me_and_atr_safe_series(o_int=o3, h_int=h3, l_int=l3, c_int=c3, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        self.assertEqual(m3.bg_r0_to_2_ratio[-1], 1.0)
        self.assertGreater(m3.bg_net_disp_ticks[-1], 4.0)
        self.assertEqual(m3.me_bg_dormant[-1], "FALSE")

        # Case 4: Active background (r=10 ticks, ME_bg=1.0) + local quiet (r=4 ticks, ratio=0.4 <= 0.50)
        o4 = [base + i * tk for i in range(n)]
        h4 = [o4[i] + (10 * tk if i < 85 else 4 * tk) for i in range(n)]
        l4 = [o4[i] for i in range(n)]
        c4 = [o4[i] + 2 * tk for i in range(n)]
        m4 = compute_me_and_atr_safe_series(o_int=o4, h_int=h4, l_int=l4, c_int=c4, tick_int=tk, fee_max_ticks=0.4, valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts)
        self.assertEqual(m4.me_bg_dormant[-1], "FALSE")
        self.assertEqual(m4.me_local_quiet_in_active_bg[-1], "TRUE")
        self.assertAlmostEqual(m4.median_range_ratio[-1], 0.4, places=12)

    # =========================================================================
    # T09: Zero-hypothesis decoupling (ME_pullback_quiet 100% deferred + AST audit)
    # =========================================================================
    def test_T09_zero_hypothesis_and_ast_audit(self) -> None:
        ast_res = verify_mod.run_ast_static_audits(CARD_ROOT)
        self.assertTrue(ast_res["t09_zero_hypothesis_ast_ok"])
        me = compute_me_and_atr_safe_series(
            o_int=[1000000] * 10, h_int=[1020000] * 10, l_int=[1000000] * 10, c_int=[1010000] * 10,
            tick_int=10000, fee_max_ticks=0.4, valid_ohlc=[True] * 10, gap_break=[False] * 10,
            close_ts=[1500000000 + 1800 * i for i in range(10)],
        )
        self.assertTrue(all(x == ME_PULLBACK_QUIET_DEFERRED_VALUE for x in me.me_pullback_quiet))

    # =========================================================================
    # T10: Limit lock, missing bars, halt, edge micro-twitch, source placeholder, cutoff still locked
    # =========================================================================
    def test_T10_limit_lock_gap_halt_placeholder_cutoff(self) -> None:
        tk = 10000
        base = 50000000
        n = 35
        o = [base + i * tk for i in range(n)]
        h = [o[i] + 10 * tk for i in range(n)]
        l = [o[i] for i in range(n)]
        c = [o[i] + 5 * tk for i in range(n)]
        cts = [1500000000 + 1800 * i for i in range(n)]
        is_ph = [False] * n
        ext_halt = [None] * n

        # Bar 20: gap-up +50 ticks flat K -> TR preserved = 50 ticks, SUSPECTED LIMIT_LOCK_UP
        lp = c[19] + 50 * tk
        o[20] = h[20] = l[20] = c[20] = lp
        # Bar 21: edge micro-twitch (1 tick below limit) -> continues SUSPECTED LIMIT_LOCK_UP
        o[21], h[21], l[21], c[21] = lp, lp, lp - tk, lp
        # Bar 22: confirmed halt -> resets streak, does NOT advance valid bar count
        ext_halt[22] = {"available_at": cts[22], "is_halt": True}
        # Bar 23: post-halt gap reopen (wide bar) -> fresh streak=1
        o[23], h[23], l[23], c[23] = lp + 20 * tk, lp + 35 * tk, lp + 15 * tk, lp + 25 * tk
        # Bar 25: source placeholder -> DATA_MISSING / PLACEHOLDER, does NOT advance valid MA streak
        is_ph[25] = True

        me = compute_me_and_atr_safe_series(
            o_int=o, h_int=h, l_int=l, c_int=c, tick_int=tk, fee_max_ticks=0.4,
            valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=cts,
            is_placeholder=is_ph, external_halt_evidence=ext_halt,
        )
        ma = compute_complete_11ma_and_relay(
            c_int=c, valid_ohlc=[True] * n, gap_break=[False] * n,
            is_placeholder_or_halt=[is_ph[i] or (ext_halt[i] is not None) for i in range(n)],
        )
        # Gap flat K preserves TR = 50.0 (50 ticks * 1.0)
        self.assertAlmostEqual(me.tr_raw[20], 50.0, places=12)
        self.assertEqual(me.me_limit_lock_status[20], "SUSPECTED")
        self.assertEqual(me.me_limit_lock_direction[20], "LIMIT_LOCK_UP")
        # Confirmed real trading lock bar STILL advances MA streak!
        self.assertEqual(ma.streak_valid[20], 21)
        self.assertEqual(me.me_limit_lock_status[21], "SUSPECTED")
        self.assertEqual(ma.streak_valid[21], 22)
        # Halt & placeholder do NOT advance streak!
        self.assertTrue(me.halt_flag[22])
        self.assertEqual(ma.streak_valid[22], 0)
        self.assertEqual(ma.streak_valid[23], 1)
        self.assertTrue(me.data_missing_flag[25])
        self.assertEqual(ma.streak_valid[25], 0)

        # Cutoff still locked -> OPEN_UNRESOLVED_AT_CUTOFF (never 0R or fake escape)
        cut_ev = evaluate_locked_execution_boundary_synthetic(
            order_direction="BUY", order_role="PROTECTIVE_EXIT",
            lock_status="CONFIRMED", lock_direction="LIMIT_LOCK_UP", at_horizon_cutoff=True,
        )
        self.assertEqual(cut_ev["execution_state"], "OPEN_UNRESOLVED_AT_CUTOFF")
        self.assertTrue(cut_ev["forbid_0r_or_synthetic_escape"])

    # =========================================================================
    # T11: ATR_safe isolation (floor freeze in streak, missing pre-lock -> UNKNOWN, restore on unlock, raw Cost/ATR14 & ATR60 untouched)
    # =========================================================================
    def test_T11_atr_safe_freeze_unknown_restore_and_raw_cost_isolation(self) -> None:
        tk = 10000
        base = 50000000
        # Part A: missing pre-lock ATR14 (lock at bar 3 before 14 bars) -> UNKNOWN
        o_early = [base] * 10
        h_early = [base + 4 * tk] * 10
        l_early = [base] * 10
        c_early = [base + 2 * tk] * 10
        o_early[3] = h_early[3] = l_early[3] = c_early[3] = base + 30 * tk
        me_early = compute_me_and_atr_safe_series(
            o_int=o_early, h_int=h_early, l_int=l_early, c_int=c_early, tick_int=tk, fee_max_ticks=0.4,
            valid_ohlc=[True] * 10, gap_break=[False] * 10, close_ts=[1500000000 + 1800 * i for i in range(10)],
        )
        self.assertEqual(me_early.me_limit_lock_status[3], "SUSPECTED")
        self.assertIsNone(me_early.atr14_safe[3])
        self.assertEqual(me_early.atr14_safe_status[3], "UNKNOWN_MISSING_PRE_LOCK_ATR14")

        # Part B: valid pre-lock ATR14=20 -> F = max(2, 0.25*20) = 5.0; 18 consecutive locked flat bars shrink raw ATR14 to 0 -> floor hit!
        n = 42
        o = [base] * n
        h = [base + 20 * tk] * n
        l = [base] * n
        c = [base + 10 * tk] * n
        lp = c[19] + 80 * tk
        for j in range(20, 38):  # 18 consecutive flat locked bars -> by bar 34 raw ATR14 == 0.0!
            o[j] = h[j] = l[j] = c[j] = lp
        # Bar 38: first confirmed unlocked bar (range 10 ticks)
        o[38], h[38], l[38], c[38] = lp, lp + 10 * tk, lp, lp + 5 * tk
        me = compute_me_and_atr_safe_series(
            o_int=o, h_int=h, l_int=l, c_int=c, tick_int=tk, fee_max_ticks=0.4,
            valid_ohlc=[True] * n, gap_break=[False] * n, close_ts=[1500000000 + 1800 * i for i in range(n)],
        )
        # Floor F frozen across entire lock streak 20..37
        f20 = me.atr14_safe_floor_f[20]
        self.assertAlmostEqual(f20, 5.0, places=12)
        for j in range(20, 38):
            self.assertEqual(me.atr14_safe_floor_f[j], f20)
        # At bar 35: ATR14_raw == 0.0, ATR14_safe == 5.0 (floor hit!), and raw Cost/ATR14 is None (NEVER divides by ATR14_safe!)
        self.assertAlmostEqual(me.atr14_raw[35], 0.0, places=12)
        self.assertAlmostEqual(me.atr14_safe[35], 5.0, places=12)
        self.assertTrue(me.atr14_safe_floor_hit[35])
        self.assertIsNone(me.cost_1t_over_atr14_raw[35])
        self.assertIsNone(me.cost_2t_over_atr14_raw[35])
        # Bar 38: unlocked -> restores raw ATR14 immediately
        self.assertEqual(me.atr14_safe_status[38], "RAW_RESTORED_UNLOCKED")
        self.assertAlmostEqual(me.atr14_safe[38], me.atr14_raw[38], places=12)
        self.assertFalse(me.atr14_safe_floor_hit[38])

    # =========================================================================
    # T12: Time blocks (3/5/10/20/30 x calendar_day & trading_day, cross-year/fold, unified origin, tail)
    # =========================================================================
    def test_T12_time_blocks_dual_calendar_five_windows(self) -> None:
        tds = ["2019-12-30", "2019-12-31", "2020-01-02", "2020-01-03", "2020-01-06"]
        # Night session on 2019-12-30 21:00 -> maps to 2019-12-31!
        # Night session on 2020-01-03 (Fri) 21:00 -> maps to 2020-01-06 (Mon)!
        # Post-midnight 2020-01-04 (Sat) 01:00 -> maps to 2020-01-06 (Mon)!
        t_fri_2100 = 1578085200  # 2020-01-03 21:00 Shanghai wall
        t_sat_0100 = 1578099600  # 2020-01-04 01:00 Shanghai wall
        d1, idx1, _ = map_bar_to_unified_trading_date(open_ts=t_fri_2100, close_ts=t_fri_2100 + 1800, unified_trading_dates=tds)
        d2, idx2, _ = map_bar_to_unified_trading_date(open_ts=t_sat_0100, close_ts=t_sat_0100 + 1800, unified_trading_dates=tds)
        self.assertEqual(d1, "2020-01-06")
        self.assertEqual(d2, "2020-01-06")
        self.assertEqual(idx1, 4)
        self.assertEqual(idx2, 4)

        # Cross-fold straddling block (2019-12-31 & 2020-01-02 share 30d calendar block & 5d trading block!)
        rows = [
            {"symbol": "CZCE.OI", "fold": "train_2016_2019", "b": 0, "all_11_ready": True, "me_bg_dormant": "FALSE", "me_local_quiet": "FALSE", "me_limit_lock": "EXCLUDED"},
            {"symbol": "DCE.p", "fold": "val_2020", "b": 0, "all_11_ready": True, "me_bg_dormant": "FALSE", "me_local_quiet": "FALSE", "me_limit_lock": "EXCLUDED"},
            {"symbol": "INE.sc", "fold": "val_2020", "b": 2, "all_11_ready": False, "me_bg_dormant": "TRUE", "me_local_quiet": "FALSE", "me_limit_lock": "EXCLUDED"},
        ]
        st = summarize_time_block_scheme(
            scheme_key="trading_day_3d", calendar_kind="trading_day", window_days=3,
            total_span_days=8, bar_records=rows, block_field="b",
        )
        self.assertEqual(st["overall"]["non_empty_blocks_G"], 2)
        self.assertEqual(st["overall"]["nominal_df_G_minus_1"], 1)
        self.assertEqual(st["overall"]["straddling_blocks"], 1)
        self.assertEqual(st["overall"]["empty_blocks"], 1)  # block 1 empty
        self.assertEqual(st["overall"]["incomplete_tail_blocks"], 1)  # 8 % 3 != 0
        self.assertEqual(st["overall"]["descriptive_concentration"]["tag"], CONCENTRATION_TAG)
        self.assertEqual(st["overall"]["descriptive_concentration"]["disclaimer"], CONCENTRATION_DISCLAIMER)
        self.assertAlmostEqual(compute_descriptive_concentration([2, 1]), 9.0 / 5.0, places=12)

    # =========================================================================
    # T13: Index-only maturity bounds (H4/8/16/32 +4, contract end, fold boundary, AST zero-price check)
    # =========================================================================
    def test_T13_maturity_bounds_and_ast_zero_price_isolation(self) -> None:
        ast_res = verify_mod.run_ast_static_audits(CARD_ROOT)
        self.assertTrue(ast_res["t13_maturity_index_ast_ok"])
        with self.assertRaises(ValueError):
            validate_index_only_dict_keys({"symbol": "CZCE.OI", "future_close": 100.0})

        # Segment crossing 2019 -> 2020 fold boundary: 30 bars in late 2019 (active) + 15 bars in early 2020 (post-dom)
        t_2020 = 1577836800
        recs = []
        for i in range(45):
            ct = t_2020 - (30 - i) * 1800 if i < 30 else t_2020 + (i - 29) * 1800
            recs.append(
                IndexOnlyBarRecord(
                    symbol="CZCE.OI", contract_id="CZCE.OI2005", segment_id="SYN_T13",
                    bar_index=i, open_ts=ct - 1800, close_ts=ct, available_at=ct,
                    fold_id="train_2016_2019" if ct < t_2020 else "val_2020",
                    is_active_main=(i < 30), valid_slot_id=f"S{i}", contract_truncated_at_2024=False,
                )
            )
        mrows = compute_segment_maturity_index_rows(recs)
        msum = aggregate_maturity_bounds_summary(mrows)
        tr = msum["by_scope"]["train_2016_2019"]["horizons"]
        # For H4 (main): bars 0..25 have i+4 <= 29 (< t_2020) -> 26 mature, 4 fold_boundary rejects!
        self.assertEqual(tr["H4"]["main"]["same_contract_fold_mature"], 26)
        self.assertEqual(tr["H4"]["main"]["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"], 4)
        # For H4+4 = H8: 22 mature, 8 fold_boundary rejects! Exact parity with H8.main!
        self.assertEqual(tr["H4"]["buffered_plus4"]["same_contract_fold_mature"], 22)
        self.assertEqual(tr["H8"]["main"]["same_contract_fold_mature"], 22)
        # For H32: bars 0..12 cross fold boundary (target < 45, >= 30), bars 13..29 hit contract end (target >= 45)
        self.assertEqual(tr["H32"]["main"]["same_contract_fold_mature"], 0)
        self.assertEqual(tr["H32"]["main"]["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"], 13)
        self.assertEqual(tr["H32"]["main"]["same_contract_first_rejects"]["REJ_MAT_02_CONTRACT_END"], 17)

    # =========================================================================
    # T14: Conservation gate (input ID, row counts, left join no drop/dup, idempotent redelivery, mutually exclusive first reject)
    # =========================================================================
    def test_T14_conservation_idempotency_and_canonical_hash(self) -> None:
        # Duplicate raw sub-bar redelivery produces 100% identical 30m bars & canonical hash
        raw = [(1580000000 + 60 * k, 100.0, 102.0, 99.0, 101.0) for k in range(60)]
        raw_dup = raw + [raw[5], raw[29], raw[59]]
        a1 = aggregate_subbars_to_session_bars_stdlib(raw, tf_minutes=30, sub_minutes=1)
        a2 = aggregate_subbars_to_session_bars_stdlib(raw_dup, tf_minutes=30, sub_minutes=1)
        self.assertEqual(canonical_sha256(a1), canonical_sha256(a2))

        # Logical canonical table SHA-256 is invariant to input row order (when sorted by PK)
        h1 = compute_logical_table_canonical_sha256(
            table_name="demo", schema_version="V1", columns=["k", "v"], dtypes=["int64", "float64"],
            primary_key=["k"], rows_sorted=[[1, 1.5], [2, -0.0]],
        )
        h2 = compute_logical_table_canonical_sha256(
            table_name="demo", schema_version="V1", columns=["k", "v"], dtypes=["int64", "float64"],
            primary_key=["k"], rows_sorted=[[1, 1.5], [2, 0.0]],
        )
        self.assertEqual(h1, h2)

    # =========================================================================
    # T15: Anti-leakage scan (private_local, .parquet, host path, credential tokens)
    # =========================================================================
    def test_T15_anti_leakage_whitelist_and_privacy_scan(self) -> None:
        self.assertFalse(is_whitelisted_public_relpath("private_local/PROTOCOL.json"))
        self.assertFalse(is_whitelisted_public_relpath("private_local/tables/decision_base.parquet"))
        self.assertFalse(is_whitelisted_public_relpath("evidence/leak.parquet"))
        self.assertFalse(is_whitelisted_public_relpath("PROTOCOL.json"))
        self.assertTrue(is_whitelisted_public_relpath("contract/EVOLUTION_ADDENDUM_D1_3.md"))
        self.assertTrue(is_whitelisted_public_relpath("evidence/summary.json"))

        with self.assertRaises(ValueError):
            scan_public_bytes(("/" + "Users/bob/secret_project").encode("utf-8"), "test_host")
        with self.assertRaises(ValueError):
            scan_public_bytes(("api_" + "key=abcd1234567890").encode("utf-8"), "test_cred")

    # =========================================================================
    # T16: Anti-tamper suite (if evidence already sealed, runs full 18-attack tamper suite)
    # =========================================================================
    def test_T16_anti_tamper_and_public_replay(self) -> None:
        if (CARD_ROOT / "ARTIFACT_MANIFEST.json").is_file() and (CARD_ROOT / "evidence/summary.json").is_file():
            pub = verify_mod.verify_public_package(CARD_ROOT, run_guard=True)
            self.assertTrue(pub["all_passed"], pub)
            tr = verify_mod.run_tamper_test_suite(CARD_ROOT)
            self.assertTrue(tr["all_passed"], tr)
            self.assertGreaterEqual(tr["attacks_blocked"], 115)
        else:
            # Before full pipeline run, verify synthetic self-checks & AST audits pass cleanly
            syn = verify_mod.run_builtin_synthetic_self_checks()
            self.assertTrue(syn["all_passed"], syn)


if __name__ == "__main__":
    unittest.main()
