"""Adversarial unit tests for `fsm_runner_stop_dissector.py` v2.1 (19 constitutional & audit-regression checks)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    precompute_distilled_presets_v1_context,
    scan_swing_river_squat_for_side,
)
from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.fsm_runner_stop_dissector import (
    FSM11_SUBSTATE_SPECS,
    N_FSM11_SUBSTATES,
    SUBSTATE_BY_CODE,
    _build_sample_from_causal_bars,
    _compute_bh_fdr_qvalues,
    _convert_user_time_to_mt4_server_epoch,
    _mt4_server_epoch_to_utc_and_bj,
    _select_anchor_bar_index,
    attach_cross_market_agreement,
    decode_mask_to_cn_names,
    dissect_pool_cohort,
    extract_11fsm_substate_masks,
    load_adhoc_market_anchor_sample,
    load_fsm11_dissector_cache,
    render_fsm_dissection_report_md,
    unpack_bitmask_matrix,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import CachedPoolView


def _make_synthetic_ohlc(n: int = 440, seed: int = 20261208) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    drift = np.zeros(n, dtype=np.float64)
    drift[80:160] = 4.5
    drift[160:220] = 0.0
    drift[220:300] = -4.0
    drift[300:390] = 5.0
    c = 4000.0 + np.cumsum(drift + rng.normal(0.0, 10.0, n))
    o = c - rng.normal(0.0, 4.0, n)
    h = np.maximum(o, c) + rng.uniform(1.0, 11.0, n)
    l = np.minimum(o, c) - rng.uniform(1.0, 11.0, n)
    # Plant exact doji bar (`O == C == (H+L)/2`)
    o[250] = c[250] = 0.5 * (h[250] + l[250])
    return o, h, l, c


def _make_synthetic_pool(
    n: int,
    *,
    close_ts: np.ndarray,
    trail_r2: np.ndarray,
    hit_3r: np.ndarray,
    inst_stop: np.ndarray,
    tfs: list[str] | None = None,
    tf_idx: np.ndarray | None = None,
    ladder_idx: np.ndarray | None = None,
    sym_idx: np.ndarray | None = None,
    sgn: np.ndarray | None = None,
) -> CachedPoolView:
    tfs_use = tfs or ["60m"]
    tf_i = tf_idx if tf_idx is not None else np.zeros(n, dtype=np.int16)
    lad_i = ladder_idx if ladder_idx is not None else np.ones(n, dtype=np.int8)
    sym_i = sym_idx if sym_idx is not None else (np.arange(n, dtype=np.int32) % 3)
    sgn_u = sgn if sgn is not None else np.ones(n, dtype=np.int8)
    return CachedPoolView(
        name="synthetic_dom",
        features_18=np.zeros((n, 18), dtype=np.float32),
        z_18=np.zeros((n, 18), dtype=np.float64),
        open_ts=close_ts - 3600,
        close_ts=close_ts,
        entry_ts=close_ts,
        sgn=sgn_u,
        stop_ticks=np.full(n, 20.0, dtype=np.float32),
        mfe_48h_r=np.where(hit_3r, 4.0, np.where(inst_stop, 0.2, 1.2)).astype(np.float32),
        mae_48h_r=np.where(inst_stop, 1.0, 0.4).astype(np.float32),
        hit_3r_before_sl=hit_3r.astype(bool),
        fade_1p5r_to_0r=np.zeros(n, dtype=bool),
        instant_stop=inst_stop.astype(bool),
        fixed2r_net_1t=np.clip(trail_r2, -1.0, 2.0).astype(np.float32),
        fixed2r_net_2t=np.clip(trail_r2 - 0.03, -1.05, 1.95).astype(np.float32),
        trail3p_net_1t=(trail_r2 + 0.03).astype(np.float32),
        trail3p_net_2t=trail_r2.astype(np.float32),
        steplock_net_1t=np.full(n, np.nan, dtype=np.float32),
        steplock_net_2t=np.full(n, np.nan, dtype=np.float32),
        cost_1t_r=np.full(n, 0.03, dtype=np.float32),
        sym_idx=sym_i,
        contract_idx=sym_i.copy(),
        tf_idx=tf_i,
        ladder_idx=lad_i,
        c01_trail3p=np.ones(n, dtype=bool),
        c01_fixed2r=np.ones(n, dtype=bool),
        c01_steplock=np.zeros(n, dtype=bool),
        pure_c0_mask=np.ones(n, dtype=bool),
        symbols=["DCE.p", "SHFE.ni", "INE.sc"],
        contracts=["DCE.p2405", "SHFE.ni2405", "INE.sc2405"],
        timeframes=tfs_use,
        ladders=[(5, 10, 20), (10, 20, 35), (20, 35, 50)],
        audit_counts={},
    )


class TestFsmRunnerStopDissectorV2(unittest.TestCase):
    def test_01_exact_mirror_symmetry_all_37_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(440, seed=101)
        K = 12000.0
        m_orig = extract_11fsm_substate_masks(o, h, l, c)
        m_mir = extract_11fsm_substate_masks(K - o, K - l, K - h, K - c)

        u_orig_pos = unpack_bitmask_matrix(m_orig[1])[80:]
        u_orig_neg = unpack_bitmask_matrix(m_orig[-1])[80:]
        u_mir_pos = unpack_bitmask_matrix(m_mir[1])[80:]
        u_mir_neg = unpack_bitmask_matrix(m_mir[-1])[80:]

        mismatches = {}
        for sp in FSM11_SUBSTATE_SPECS:
            d1 = int(np.sum(u_orig_pos[:, sp.bit] != u_mir_neg[:, sp.bit]))
            d2 = int(np.sum(u_orig_neg[:, sp.bit] != u_mir_pos[:, sp.bit]))
            if d1 + d2 > 0:
                mismatches[sp.code] = d1 + d2
        self.assertEqual(mismatches, {}, f"Mirror symmetry failed on: {mismatches}")

    def test_02_exact_positive_scale_invariance_all_37_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(440, seed=102)
        alpha = 17.3
        m_orig = extract_11fsm_substate_masks(o, h, l, c)
        m_scaled = extract_11fsm_substate_masks(alpha * o, alpha * h, alpha * l, alpha * c)

        mismatches = {}
        for sgn in (1, -1):
            u1 = unpack_bitmask_matrix(m_orig[sgn])[80:]
            u2 = unpack_bitmask_matrix(m_scaled[sgn])[80:]
            for sp in FSM11_SUBSTATE_SPECS:
                d = int(np.sum(u1[:, sp.bit] != u2[:, sp.bit]))
                if d > 0:
                    mismatches[f"{sp.code}_{sgn}"] = d
        self.assertEqual(mismatches, {}, f"Scale invariance failed on: {mismatches}")

    def test_03_strict_zero_lookahead_all_37_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(440, seed=103)
        cut = 280
        m_base = extract_11fsm_substate_masks(o, h, l, c)
        o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
        o2[cut + 1 :] *= 1.8
        h2[cut + 1 :] *= 2.0
        l2[cut + 1 :] *= 0.6
        c2[cut + 1 :] *= 1.7
        m_fut = extract_11fsm_substate_masks(o2, h2, l2, c2)

        leaks = {}
        for sgn in (1, -1):
            u1 = unpack_bitmask_matrix(m_base[sgn])[: cut + 1]
            u2 = unpack_bitmask_matrix(m_fut[sgn])[: cut + 1]
            for sp in FSM11_SUBSTATE_SPECS:
                d = int(np.sum(u1[:, sp.bit] != u2[:, sp.bit]))
                if d > 0:
                    leaks[f"{sp.code}_{sgn}"] = d
        self.assertEqual(leaks, {}, f"Look-ahead violation detected on: {leaks}")

    def test_04_sample_builder_truncates_future_causally(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(400, seed=104)
        ots = np.arange(400, dtype=np.int64) * 3600 + 1600000000
        cts = ots + 3600
        anchor = 310
        s1 = _build_sample_from_causal_bars(
            sample_id="S1",
            label="test",
            symbol="DCE.p",
            timeframe="60m",
            sgn=1,
            open_ts=ots,
            close_ts=cts,
            opens=o,
            highs=h,
            lows=l,
            closes=c,
            anchor_idx=anchor,
            fms=(10, 20, 35),
        )
        o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
        o2[anchor + 1 :] = 99999.0
        h2[anchor + 1 :] = 100500.0
        l2[anchor + 1 :] = 100.0
        c2[anchor + 1 :] = 123.0
        s2 = _build_sample_from_causal_bars(
            sample_id="S1",
            label="test",
            symbol="DCE.p",
            timeframe="60m",
            sgn=1,
            open_ts=ots,
            close_ts=cts,
            opens=o2,
            highs=h2,
            lows=l2,
            closes=c2,
            anchor_idx=anchor,
            fms=(10, 20, 35),
        )
        np.testing.assert_allclose(s1.features_18, s2.features_18, atol=0.0, rtol=0.0)
        self.assertEqual(s1.fsm11_mask, s2.fsm11_mask)
        self.assertEqual(s1.bars_before_anchor, anchor + 1)

    def test_05_post_2024_leakage_guard_blocks_eval(self) -> None:
        n = 40
        cts = np.arange(n, dtype=np.int64) * 86400 + 1700000000
        cts[-1] = int(DESIGN_2025_START_TS + 86400)
        pool = _make_synthetic_pool(
            n,
            close_ts=cts,
            trail_r2=np.zeros(n, dtype=np.float64),
            hit_3r=np.zeros(n, dtype=bool),
            inst_stop=np.zeros(n, dtype=bool),
        )
        with self.assertRaises(LeakageGuardError):
            dissect_pool_cohort(pool, np.zeros(n, dtype=np.uint64), np.ones(n, dtype=bool), np.arange(n), cohort_label="leak")

    def test_06_recovers_planted_runner_lifter_safe_mine_and_fat_tail_trap(self) -> None:
        rng = np.random.default_rng(2026)
        n = 360
        cts = np.arange(n, dtype=np.int64) * 86400 + 1500000000
        r2 = rng.normal(0.05, 0.30, n)
        hit_3r = np.zeros(n, dtype=bool)
        inst_stop = np.zeros(n, dtype=bool)
        masks = np.zeros(n, dtype=np.uint64)

        b_youth = SUBSTATE_BY_CODE["F01_YOUTH_VIGOR"].bit
        b_floor = SUBSTATE_BY_CODE["F04_MACRO_DUAL_FLOOR"].bit
        b_wqp = SUBSTATE_BY_CODE["F05_WQP_VETO"].bit
        b_climax = SUBSTATE_BY_CODE["F10_CLIMAX_SHOCK"].bit

        masks[0:50] |= np.uint64((1 << b_youth) | (1 << b_floor))
        r2[0:50] = 2.4
        r2[0:10] = 4.8
        hit_3r[0:42] = True

        masks[50:95] |= np.uint64(1 << b_youth)
        r2[50:95] = 0.05
        masks[95:140] |= np.uint64(1 << b_floor)
        r2[95:140] = 0.05

        masks[140:195] |= np.uint64(1 << b_wqp)
        r2[140:195] = -1.02
        inst_stop[140:195] = True

        masks[195:240] |= np.uint64(1 << b_climax)
        r2[195:231] = -1.02
        inst_stop[195:231] = True
        r2[231:240] = 5.4
        hit_3r[231:240] = True

        pool = _make_synthetic_pool(n, close_ts=cts, trail_r2=r2, hit_3r=hit_3r, inst_stop=inst_stop)
        res = dissect_pool_cohort(
            pool,
            masks,
            np.ones(n, dtype=bool),
            np.arange(n),
            cohort_label="planted_test",
            dedup_waves=False,
            min_single_n=15,
            min_pair_n=15,
            n_boot=500,
            sample_fsm_mask=int((1 << b_youth) | (1 << b_floor)),
        )
        by_code = {r["code"]: r for r in res["single_states"]}
        self.assertEqual(by_code["F05_WQP_VETO"]["mine_safety_class"], "SAFE_MINE_CLEAR_0X")
        self.assertGreater(by_code["F05_WQP_VETO"]["fat_tail_audit"]["veto_0x_delta_winz95_mean_2t_r"], 0.05)
        self.assertGreaterEqual(by_code["F05_WQP_VETO"]["fat_tail_audit"]["veto_0x_fat_tail_retention"], 0.99)
        self.assertEqual(by_code["F10_CLIMAX_SHOCK"]["mine_safety_class"], "FAT_TAIL_KILLER_TRAP")

        top_p = next(
            p for p in res["top_runner_lifting_pairs"]
            if tuple(sorted(p["codes"])) == ("F01_YOUTH_VIGOR", "F04_MACRO_DUAL_FLOOR")
        )
        self.assertTrue(top_p["sample_lit"])
        self.assertLess(top_p["bh_q_lift_2t"], 0.10)
        self.assertEqual(top_p["fdr_status"], "FDR_PASS_Q10")

        attach_cross_market_agreement(res, res, mt4_pool=pool, mt4_masks=masks)
        self.assertTrue(top_p["mt4_cross_check"]["available"])
        self.assertTrue(top_p["mt4_cross_check"]["same_expectancy_sign"])

        md = render_fsm_dissection_report_md(
            {
                "mode": "global_cohort_dissection",
                "query_label": "planted_test",
                "generated_at": "2026-12-08T00:00:00Z",
                "elapsed_seconds": 0.1,
                "zero_leakage_declaration": {"history_end_date": "2024-12-31", "max_domestic_close_ts": 1700000000, "max_mt4_close_ts": 1700000000},
                "domestic_dissection": res,
                "mt4_dissection": res,
            }
        )
        self.assertIn("青春活力初生波", md)
        self.assertIn("过校正", md)
        self.assertIn("笔均缩尾变", md)

    def test_07_physical_wave_dedup_collapses_cross_tf_isomorphic_duplicates(self) -> None:
        n_waves = 30
        n = n_waves * 2
        base_ts = np.arange(n_waves, dtype=np.int64) * 86400 + 1600000000
        cts = np.repeat(base_ts, 2)
        tf_idx = np.tile(np.array([0, 1], dtype=np.int16), n_waves)
        lad_idx = np.tile(np.array([1, 0], dtype=np.int8), n_waves)
        pool = _make_synthetic_pool(
            n,
            close_ts=cts,
            trail_r2=np.ones(n, dtype=np.float64),
            hit_3r=np.ones(n, dtype=bool),
            inst_stop=np.zeros(n, dtype=bool),
            tfs=["30m", "60m"],
            tf_idx=tf_idx,
            ladder_idx=lad_idx,
            sym_idx=np.zeros(n, dtype=np.int32),
            sgn=np.ones(n, dtype=np.int8),
        )
        res = dissect_pool_cohort(pool, np.zeros(n, dtype=np.uint64), np.ones(n, dtype=bool), np.arange(n), cohort_label="wave_dedup", dedup_waves=True)
        self.assertEqual(res["n_before_wave_dedup"], 60)
        self.assertEqual(res["n_events"], 30)

    def test_08_substate_registry_integrity_and_f11_split(self) -> None:
        self.assertEqual(N_FSM11_SUBSTATES, 37)
        self.assertEqual([s.bit for s in FSM11_SUBSTATE_SPECS], list(range(N_FSM11_SUBSTATES)))
        self.assertIn("F11_SPOON_L4_SWEEP_BAN", SUBSTATE_BY_CODE)
        self.assertIn("F11_SPOON_L3_CORRIDOR", SUBSTATE_BY_CODE)
        self.assertIn("F11_OPP_L4_REVERSAL", SUBSTATE_BY_CODE)
        self.assertEqual(decode_mask_to_cn_names((1 << 0) | (1 << 26)), ["青春活力初生波", "拧绳箱体破箱"])

    def test_09_singular_flat_limit_lock_zero_mirror_asymmetry_and_no_false_positive_lights(self) -> None:
        """[M-4] Prolonged zero-range flat lock (ATR14=0 and ATR60=0) must have 0 flat-bar asymmetry & 0 false trend lights."""
        o, h, l, c = _make_synthetic_ohlc(520, seed=109)
        p1 = float(c[199])
        o[200:225] = h[200:225] = l[200:225] = c[200:225] = p1  # 25 flat bars (ATR14 == 0)
        p2 = float(c[309])
        o[310:385] = h[310:385] = l[310:385] = c[310:385] = p2  # 75 flat bars (ATR14 == 0 & ATR60 == 0)

        K = 20000.0
        m_orig = extract_11fsm_substate_masks(o, h, l, c)
        m_mir = extract_11fsm_substate_masks(K - o, K - l, K - h, K - c)

        u_op = unpack_bitmask_matrix(m_orig[1])
        u_on = unpack_bitmask_matrix(m_orig[-1])
        u_mp = unpack_bitmask_matrix(m_mir[1])
        u_mn = unpack_bitmask_matrix(m_mir[-1])

        # Exact 0 mirror asymmetry across: (a) entire 25-bar flat segment & recovery [80..309],
        # (b) entire 75-bar flat segment [310..384], and (c) full post-75 recovery [410..519].
        check_slices = [slice(80, 310), slice(310, 385), slice(410, 520)]
        mismatches = {}
        for sp in FSM11_SUBSTATE_SPECS:
            d_tot = 0
            for sl in check_slices:
                d_tot += int(np.sum(u_op[sl, sp.bit] != u_mn[sl, sp.bit]))
                d_tot += int(np.sum(u_on[sl, sp.bit] != u_mp[sl, sp.bit]))
            if d_tot > 0:
                mismatches[sp.code] = d_tot
        self.assertEqual(mismatches, {}, f"Flat-bar mirror asymmetry detected: {mismatches}")

        # On deep flat bars (224 and 380), NO positive/composite bit may light up, while GRD_G_HARD_VETO MUST light up!
        pos_bits = [sp.bit for sp in FSM11_SUBSTATE_SPECS if sp.role_hint != "risk"]
        for flat_bar_i in (224, 380):
            for sgn in (1, -1):
                u = u_op if sgn == 1 else u_on
                self.assertEqual(int(np.sum(u[flat_bar_i, pos_bits])), 0, f"Positive trend bit falsely lit on flat bar {flat_bar_i}")
                self.assertTrue(bool(u[flat_bar_i, SUBSTATE_BY_CODE["GRD_G_HARD_VETO"].bit]))

    def test_10_random_coinflip_negative_baseline_zero_winsorized_illusion(self) -> None:
        """[F-3] Across 50 random 15% coin-flips on a negative-baseline pool, mean per-trade Winsorized95 delta ~ 0 (no +77R illusion!)."""
        rng_base = np.random.default_rng(777)
        n = 500
        cts = np.arange(n, dtype=np.int64) * 86400 + 1500000000
        r2 = np.where(rng_base.random(n) < 0.40, -1.03, np.where(rng_base.random(n) < 0.12, 3.8, 0.15))
        pool = _make_synthetic_pool(n, close_ts=cts, trail_r2=r2, hit_3r=(r2 >= 3.0), inst_stop=(r2 <= -1.0))

        b_wqp = SUBSTATE_BY_CODE["F05_WQP_VETO"].bit
        winz_mean_deltas: list[float] = []
        n_false_safe = 0
        n_trials = 50
        for sd in range(1, n_trials + 1):
            rng_c = np.random.default_rng(1000 + sd)
            masks = np.zeros(n, dtype=np.uint64)
            masks[rng_c.random(n) < 0.15] |= np.uint64(1 << b_wqp)
            res = dissect_pool_cohort(pool, masks, np.ones(n, dtype=bool), np.arange(n), cohort_label=f"cf_{sd}", dedup_waves=False, n_boot=300)
            row = next(r for r in res["single_states"] if r["code"] == "F05_WQP_VETO")
            winz_mean_deltas.append(float(row["fat_tail_audit"]["veto_0x_delta_winz95_mean_2t_r"]))
            if row["mine_safety_class"] == "SAFE_MINE_CLEAR_0X":
                n_false_safe += 1

        self.assertLess(abs(float(np.mean(winz_mean_deltas))), 0.015)
        self.assertLessEqual(n_false_safe, 5)  # <= 10% vs 100% under old pool-sum bug!

    def test_11_bh_fdr_suppresses_pure_noise_pair_explosion(self) -> None:
        """[F-3] Pure-noise 20-state pool (~150 pairs) must NOT spam FDR-passed pairs or safe mines!"""
        rng = np.random.default_rng(20260001)
        n = 600
        cts = np.arange(n, dtype=np.int64) * 86400 + 1500000000
        r2 = np.where(rng.random(n) < 0.36, -1.03, np.where(rng.random(n) < 0.10, 4.2, 0.10))
        hit_3r = r2 >= 3.0
        inst_stop = r2 <= -1.0
        masks = np.zeros(n, dtype=np.uint64)
        # Assign 18 independent random atomic bits with ~35% prevalence -> >100 valid cross-FSM pairs
        chosen_bits = [0, 2, 4, 7, 10, 13, 14, 16, 17, 20, 21, 23, 24, 25, 26, 27, 29, 30]
        for b in chosen_bits:
            masks[rng.random(n) < 0.35] |= np.uint64(1 << b)

        pool = _make_synthetic_pool(n, close_ts=cts, trail_r2=r2, hit_3r=hit_3r, inst_stop=inst_stop)
        res = dissect_pool_cohort(pool, masks, np.ones(n, dtype=bool), np.arange(n), cohort_label="null_noise", dedup_waves=False, min_pair_n=25, n_boot=500)
        self.assertGreater(res["m_total_pairs_tested"], 100)
        self.assertEqual(res["n_pairs_fdr_pass_lift_q10"], 0)
        self.assertEqual(res["n_pairs_fdr_pass_safe_mine"], 0)
        # Verify BH helper monotonicity & scaling
        qs = _compute_bh_fdr_qvalues([0.002, 0.010, 0.040], m_total=300)
        self.assertEqual(qs, [0.6, 1.0, 1.0])

    def test_12_select_anchor_bar_prevents_intraday_unclosed_peeking(self) -> None:
        """[F-1.3] Intraday timestamp 10:15 must NOT peek into unclosed 10:00-11:15 bar!"""
        # Bars: 09:00-10:00, 10:00-11:15, 11:15-13:45 (wall clock seconds)
        o_ts = np.array([1715763600, 1715767200, 1715771700], dtype=np.int64)
        c_ts = np.array([1715767200, 1715771700, 1715780700], dtype=np.int64)
        t_1015 = 1715767200 + 900  # 10:15 (inside second bar, BEFORE 11:15 close!)
        # bar_close MUST pick bar 0 (09:00-10:00), NOT bar 1!
        self.assertEqual(_select_anchor_bar_index(o_ts, c_ts, t_1015, time_ref="bar_close", context_label="t"), 0)
        # bar_close at exact 11:15 picks bar 1!
        self.assertEqual(_select_anchor_bar_index(o_ts, c_ts, 1715771700, time_ref="bar_close", context_label="t"), 1)
        # bar_open at 10:15 MUST raise ValueError (refusing silent peek!)
        with self.assertRaises(ValueError):
            _select_anchor_bar_index(o_ts, c_ts, t_1015, time_ref="bar_open", context_label="t")
        # bar_open at exact 10:00 picks bar 1
        self.assertEqual(_select_anchor_bar_index(o_ts, c_ts, 1715767200, time_ref="bar_open", context_label="t"), 1)

    def test_13_mt4_dst_timezone_conversion_exact_us_ny_close(self) -> None:
        """[F-2] Verify exact MT4 New-York-Close DST (America/New_York + 7h: UTC+3 summer / UTC+2 winter)."""
        # 2024-11-01 12:30 UTC (US still DST, EU winter -> broker is UTC+3 => 15:30 server!)
        ep_nfp = _convert_user_time_to_mt4_server_epoch("2024-11-01 12:30", "utc")
        self.assertEqual(ep_nfp, _convert_user_time_to_mt4_server_epoch("2024-11-01 15:30", "server"))
        # Same NFP instant in Beijing (20:30+08:00 -> 15:30 server!)
        ep_nfp_bj = _convert_user_time_to_mt4_server_epoch("2024-11-01 20:30", "shanghai")
        self.assertEqual(ep_nfp_bj, ep_nfp)
        # Winter 2024-12-31 19:00 UTC -> 21:00 server (UTC+2)
        ep_win = _convert_user_time_to_mt4_server_epoch("2024-12-31 19:00", "utc")
        self.assertEqual(ep_win, _convert_user_time_to_mt4_server_epoch("2024-12-31 21:00", "server"))
        _, utc_s, bj_s = _mt4_server_epoch_to_utc_and_bj(ep_win)
        self.assertEqual(utc_s, "2024-12-31 19:00 UTC")
        self.assertEqual(bj_s, "2025-01-01 03:00+08:00")

    def test_14_real_archive_adhoc_loader_fixes_all_audit_counterexamples(self) -> None:
        """[F-1.1 + F-1.2 + F-1.3] Live repo regression against all 4 audit counterexamples (read-only)."""
        arch = _REPO_ROOT / "market-data" / "tq-pro-archive"
        if not arch.is_dir():
            self.skipTest("Local tq-pro-archive not present")

        # 1) Non-session 15m explicit contract (`INE.sc2408` previously crashed with TypeError: NoneType!)
        s_sc = load_adhoc_market_anchor_sample(
            symbol="INE.sc2408", timeframe="15m", anchor_time="2024-07-10 10:30", direction="long",
            time_ref="bar_close", domestic_archive=arch,
        )
        self.assertGreater(s_sc.anchor_close_ts, s_sc.anchor_ts)
        self.assertLessEqual(s_sc.anchor_close_ts_str, "2024-07-10 10:30")

        # 2) CZCE `__YYYY` explicit contract (`CZCE.OI701` -> must resolve `CZCE_OI701__2026`, NOT silently degrade to index!)
        s_oi = load_adhoc_market_anchor_sample(
            symbol="CZCE.OI701", timeframe="60m", anchor_time="2026-12-04 11:30", direction="long",
            time_ref="bar_close", domestic_archive=arch,
        )
        self.assertIn("contract_1m_session:CZCE.OI701", s_oi.data_source)

        # 3) Missing explicit contract MUST raise FileNotFoundError (ZERO silent fallback to index!)
        with self.assertRaises(FileNotFoundError):
            load_adhoc_market_anchor_sample(
                symbol="CZCE.OI9999", timeframe="60m", anchor_time="2024-07-10 11:30", direction="long",
                time_ref="bar_close", domestic_archive=arch,
            )

        # 4) Generic symbol `SHFE.ni` 120m 2024-07-15 21:00 (`bar_open`) MUST hit real main contract `SHFE.ni2409` at exact 21:00!
        s_ni = load_adhoc_market_anchor_sample(
            symbol="SHFE.ni", timeframe="120m", anchor_time="2024-07-15 21:00", direction="long",
            time_ref="bar_open", domestic_archive=arch,
        )
        self.assertEqual(s_ni.anchor_ts_str, "2024-07-15 21:00")
        self.assertIn("SHFE.ni2409", s_ni.data_source)

        # 5) Intraday `10:15` on 60m `bar_close` MUST NOT peek unclosed `10:00-11:15` bar!
        s_intraday = load_adhoc_market_anchor_sample(
            symbol="SHFE.ni2409", timeframe="60m", anchor_time="2024-05-15 10:15", direction="long",
            time_ref="bar_close", domestic_archive=arch,
        )
        self.assertLessEqual(s_intraday.anchor_close_ts_str, "2024-05-15 10:15")
        self.assertEqual(s_intraday.anchor_ts_str, "2024-05-15 09:00")

    def test_15_preset_c_bit32_uses_canonical_20_35_50_scale(self) -> None:
        """[M-1] Verify Bit 32 (`PRE_C_RIVER_SQUAT`) matches canonical `fms=(20,35,50)` exactly."""
        o, h, l, c = _make_synthetic_ohlc(520, seed=115)
        dctx = precompute_distilled_presets_v1_context(o, h, l, c)
        not_flat = ~np.asarray(dctx["kin_cache"]["is_singular_flat_veto"], dtype=bool)
        masks = extract_11fsm_substate_masks(o, h, l, c)
        bit_c = SUBSTATE_BY_CODE["PRE_C_RIVER_SQUAT"].bit
        for sgn in (1, -1):
            expected = np.asarray(scan_swing_river_squat_for_side(dctx, sgn, fms=(20, 35, 50))["is_active"], dtype=bool) & not_flat
            actual = unpack_bitmask_matrix(masks[sgn])[:, bit_c]
            self.assertEqual(int(np.sum(expected != actual)), 0)

    def test_16_curated_csv_fallback_no_double_8h_offset(self) -> None:
        """[F-v2-1] Post-2026-12-05 domestic CSV fallback must NOT double-add +8h onto Beijing wall clock."""
        arch = _REPO_ROOT / "market-data" / "tq-pro-archive"
        csv_root = _REPO_ROOT / "market-data" / "curated" / "tianqin"
        if not arch.is_dir() or not csv_root.is_dir():
            self.skipTest("Local tq-pro-archive or curated/tianqin not present")

        # All 5 re-audit counterexamples at 2026-12-08 15:00 (bar_close) -> MUST hit 14:00..15:00 bar with exact OHLC!
        expected = {
            "DCE.p": (8640.0, 8640.0, 8531.0, 8541.0),
            "SHFE.sn": (321794.0, 322606.0, 320501.0, 320809.0),
            "CFFEX.IM": (6013.0, 6074.5, 6007.0, 6063.9),
            "SHFE.ni": (116289.0, 116719.0, 116070.0, 116608.0),
            "CZCE.OI": (9732.0, 9734.0, 9692.0, 9701.0),
        }
        for sym, exp_ohlc in expected.items():
            s = load_adhoc_market_anchor_sample(
                symbol=sym,
                timeframe="60m",
                anchor_time="2026-12-08 15:00",
                direction="long",
                time_ref="bar_close",
                domestic_archive=arch,
            )
            self.assertIn("curated_tianqin_csv", s.data_source)
            self.assertEqual(s.anchor_ts_str, "2026-12-08 14:00", f"{sym} open_ts shifted!")
            self.assertEqual(s.anchor_close_ts_str, "2026-12-08 15:00", f"{sym} close_ts shifted!")
            self.assertEqual(s.anchor_ohlc, exp_ohlc, f"{sym} OHLC mismatch!")

        # Exact bar_open on 2026-12-09 14:00 (previously raised ValueError with phantom 08:00..17:00 opens!)
        s_open = load_adhoc_market_anchor_sample(
            symbol="SHFE.ni",
            timeframe="60m",
            anchor_time="2026-12-09 14:00",
            direction="long",
            time_ref="bar_open",
            domestic_archive=arch,
        )
        self.assertEqual(s_open.anchor_ts_str, "2026-12-09 14:00")
        self.assertEqual(s_open.anchor_close_ts_str, "2026-12-09 15:00")

    def test_17_bar_close_staleness_guard_blocks_stale_contracts_and_mt4(self) -> None:
        """[F-v2-2] bar_close must refuse silently returning bars stale past end of local dataset unless allow_stale=True."""
        # Synthetic guard check
        o_ts = np.array([1715763600, 1715767200], dtype=np.int64)
        c_ts = np.array([1715767200, 1715770800], dtype=np.int64)
        # 2h lag (<= 4h after-hours limit) passes cleanly
        self.assertEqual(
            _select_anchor_bar_index(o_ts, c_ts, 1715770800 + 7200, time_ref="bar_close", context_label="s", tf_sec=3600),
            1,
        )
        # 5h lag (> 4h limit) raises ValueError unless allow_stale=True
        with self.assertRaises(ValueError):
            _select_anchor_bar_index(o_ts, c_ts, 1715770800 + 5 * 3600, time_ref="bar_close", context_label="s", tf_sec=3600)
        self.assertEqual(
            _select_anchor_bar_index(
                o_ts, c_ts, 1715770800 + 5 * 3600, time_ref="bar_close", context_label="s", tf_sec=3600, allow_stale=True
            ),
            1,
        )

        # Live repo checks against all 3 re-audit stale counterexamples
        arch = _REPO_ROOT / "market-data" / "tq-pro-archive"
        mt4_db = _REPO_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"
        if arch.is_dir():
            # 1) Specific active contract past archive cutoff (86h stale)
            with self.assertRaises(ValueError):
                load_adhoc_market_anchor_sample(
                    symbol="SHFE.ni2701", timeframe="60m", anchor_time="2026-12-08 15:00",
                    direction="long", time_ref="bar_close", domestic_archive=arch,
                )
            # Explicit allow_stale=True works when user consciously accepts stale archive bar
            s_ok = load_adhoc_market_anchor_sample(
                symbol="SHFE.ni2701", timeframe="60m", anchor_time="2026-12-08 15:00",
                direction="long", time_ref="bar_close", domestic_archive=arch, allow_stale=True,
            )
            self.assertLess(s_ok.anchor_close_ts_str, "2026-12-08 00:00")

            # 2) Expired contract queried 199 days after expiry
            with self.assertRaises(ValueError):
                load_adhoc_market_anchor_sample(
                    symbol="SHFE.ni2405", timeframe="60m", anchor_time="2024-11-15 15:00",
                    direction="long", time_ref="bar_close", domestic_archive=arch,
                )
        if mt4_db.is_file():
            # 3) MT4 unsynced future date (4 days stale past 2026-12-04)
            with self.assertRaises(ValueError):
                load_adhoc_market_anchor_sample(
                    symbol="XAUUSD", timeframe="60m", anchor_time="2026-12-08 15:00",
                    direction="long", time_ref="bar_close", mt4_tz="shanghai", mt4_sqlite=mt4_db,
                )

    def test_18_two_stage_adaptive_bootstrap_recovers_isolated_pair_under_300plus_hypotheses(self) -> None:
        """[M-v2-1] Even with n_boot=600 and M>=300 pairs, an isolated true synergy pair MUST upgrade to >=4000 and pass BH-FDR q<0.10."""
        rng = np.random.default_rng(20261209)
        n = 1600
        cts = np.arange(n, dtype=np.int64) * 86400 + 1500000000
        # Plant 26 independent random atomic bits across all 11 FSMs -> >280 valid cross-FSM pairs!
        atomic_bits = [sp.bit for sp in FSM11_SUBSTATE_SPECS if sp.fsm_group.startswith("FSM_")][:26]
        masks = np.zeros(n, dtype=np.uint64)
        for b in atomic_bits:
            masks[rng.random(n) < 0.25] |= np.uint64(1 << b)

        b1 = SUBSTATE_BY_CODE["F02_MATURE_POST_ARC"].bit
        b2 = SUBSTATE_BY_CODE["F07_S5_ACTIVE"].bit
        m1 = ((masks >> np.uint64(b1)) & np.uint64(1)) != 0
        m2 = ((masks >> np.uint64(b2)) & np.uint64(1)) != 0
        both = m1 & m2
        only1 = m1 & (~m2)
        only2 = m2 & (~m1)

        # Pure interaction signal: strong +2.2R ONLY when both lit; neutralize both parent marginals so parents stay neutral!
        r2 = rng.normal(0.0, 0.85, size=n)
        r2[both] = 2.4 + rng.normal(0.0, 0.35, size=int(np.sum(both)))
        # Offset only1/only2 slightly so neither parent alone drives a cluster of clone pairs
        shift_1 = float(np.sum(r2[both])) / max(int(np.sum(only1)), 1)
        shift_2 = float(np.sum(r2[both])) / max(int(np.sum(only2)), 1)
        r2[only1] -= shift_1
        r2[only2] -= shift_2
        hit_3r = r2 >= 1.8
        inst_stop = r2 <= -1.0

        pool = _make_synthetic_pool(n, close_ts=cts, trail_r2=r2, hit_3r=hit_3r, inst_stop=inst_stop)
        # Deliberately pass legacy n_boot=600 (where old floor 1/601 locked q >= 0.45!)
        res = dissect_pool_cohort(pool, masks, np.ones(n, dtype=bool), np.arange(n), cohort_label="iso_pair", dedup_waves=False, min_pair_n=25, n_boot=600)
        self.assertGreaterEqual(res["m_total_pairs_tested"], 250)
        self.assertGreaterEqual(res["n_pairs_fdr_pass_lift_q10"], 1)
        planted = [p for p in res["top_runner_lifting_pairs"] if set(p["codes"]) == {"F02_MATURE_POST_ARC", "F07_S5_ACTIVE"}]
        self.assertEqual(len(planted), 1, "Isolated planted pair missing from top_runner_lifting_pairs!")
        self.assertGreaterEqual(int(planted[0]["n_boot_used"]), 4000)
        self.assertLess(float(planted[0]["bh_q_lift_2t"]), 0.10)
        self.assertEqual(planted[0]["fdr_status"], "FDR_PASS_Q10")

    def test_19_subdir_cwd_cache_loading_without_relative_path_error(self) -> None:
        """[M-v2-2] Calling load_fsm11_dissector_cache() from a subdirectory (e.g. quant_lib/self_learner) must succeed."""
        fsm_npz = _REPO_ROOT / "runs" / "v60_phase3_sample_atlas" / "pre2025_fsm11_states_cache.npz"
        if not fsm_npz.is_file():
            self.skipTest("Local FSM11 cache not present")
        old_cwd = os.getcwd()
        try:
            os.chdir(_REPO_ROOT / "quant_lib" / "self_learner")
            loaded = load_fsm11_dissector_cache()
            self.assertEqual(loaded.dom_all15_mask.shape[0], loaded.fast_cache.dom_all15.n)
            self.assertGreater(loaded.dom_all15_mask.shape[0], 100000)
        finally:
            os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
