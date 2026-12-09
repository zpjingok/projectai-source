"""Adversarial unit tests for `fsm_runner_stop_dissector.py` (8 constitutional checks)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

_REPO_ROOT = str(Path(__file__).resolve().parents[4])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from quant_lib.self_learner.data_guard import DESIGN_2025_START_TS
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.fsm_runner_stop_dissector import (
    FSM11_SUBSTATE_SPECS,
    N_FSM11_SUBSTATES,
    SUBSTATE_BY_CODE,
    _build_sample_from_causal_bars,
    attach_cross_market_agreement,
    decode_mask_to_cn_names,
    dissect_pool_cohort,
    extract_11fsm_substate_masks,
    render_fsm_dissection_report_md,
    unpack_bitmask_matrix,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import CachedPoolView


def _make_synthetic_ohlc(n: int = 420, seed: int = 20261208) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    # Multi-regime price path (trend + coil + breakout + pullback) to activate diverse FSM states
    drift = np.zeros(n, dtype=np.float64)
    drift[80:160] = 4.5
    drift[160:220] = 0.0
    drift[220:300] = -4.0
    drift[300:380] = 5.0
    c = 4000.0 + np.cumsum(drift + rng.normal(0.0, 10.0, n))
    o = c - rng.normal(0.0, 4.0, n)
    h = np.maximum(o, c) + rng.uniform(1.0, 11.0, n)
    l = np.minimum(o, c) - rng.uniform(1.0, 11.0, n)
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


class TestFsmRunnerStopDissector(unittest.TestCase):
    def test_01_exact_mirror_symmetry_all_35_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(420, seed=101)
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

    def test_02_exact_positive_scale_invariance_all_35_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(420, seed=102)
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

    def test_03_strict_zero_lookahead_all_35_substates(self) -> None:
        o, h, l, c = _make_synthetic_ohlc(420, seed=103)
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
        cts[-1] = int(DESIGN_2025_START_TS + 86400)  # Illegal 2025 timestamp!
        pool = _make_synthetic_pool(
            n,
            close_ts=cts,
            trail_r2=np.zeros(n, dtype=np.float64),
            hit_3r=np.zeros(n, dtype=bool),
            inst_stop=np.zeros(n, dtype=bool),
        )
        masks = np.zeros(n, dtype=np.uint64)
        valid = np.ones(n, dtype=bool)
        with self.assertRaises(LeakageGuardError):
            dissect_pool_cohort(pool, masks, valid, np.arange(n), cohort_label="leak_test")

    def test_06_recovers_planted_runner_lifter_safe_mine_and_fat_tail_trap(self) -> None:
        rng = np.random.default_rng(2026)
        n = 320
        cts = np.arange(n, dtype=np.int64) * 86400 + 1500000000  # Strictly 2017–2018 (pre-2025)
        r2 = rng.normal(0.05, 0.35, n)
        hit_3r = np.zeros(n, dtype=bool)
        inst_stop = np.zeros(n, dtype=bool)
        masks = np.zeros(n, dtype=np.uint64)

        b_youth = SUBSTATE_BY_CODE["F01_YOUTH_VIGOR"].bit
        b_floor = SUBSTATE_BY_CODE["F04_MACRO_DUAL_FLOOR"].bit
        b_wqp = SUBSTATE_BY_CODE["F05_WQP_VETO"].bit
        b_climax = SUBSTATE_BY_CODE["F10_CLIMAX_SHOCK"].bit

        # Group 1 [0..44]: planted 2-FSM synergy (Youth + DualFloor) -> strong runners
        masks[0:45] |= np.uint64((1 << b_youth) | (1 << b_floor))
        r2[0:45] = 2.4
        r2[0:10] = 4.8  # Fat tails inside synergy
        hit_3r[0:38] = True
        # Also give Youth alone [45..85] & DualFloor alone [85..125] mediocre outcomes so pair beats both parents!
        masks[45:85] |= np.uint64(1 << b_youth)
        r2[45:85] = 0.05
        masks[85:125] |= np.uint64(1 << b_floor)
        r2[85:125] = 0.05

        # Group 2 [125..175]: planted pure SAFE MINE (`F05_WQP_VETO`) -> instant stops, ZERO fat tails!
        masks[125:175] |= np.uint64(1 << b_wqp)
        r2[125:175] = -1.02
        inst_stop[125:175] = True

        # Group 3 [175..215]: planted FAT-TAIL-KILLER TRAP (`F10_CLIMAX_SHOCK`) -> many stops BUT carries huge fat tails!
        masks[175:215] |= np.uint64(1 << b_climax)
        r2[175:207] = -1.02
        inst_stop[175:207] = True
        r2[207:215] = 5.4  # 8 giant fat tails (+43.2R)! Banning kills huge share of Top-5%!
        hit_3r[207:215] = True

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
            n_boot=250,
            sample_fsm_mask=int((1 << b_youth) | (1 << b_floor)),
        )
        by_code = {r["code"]: r for r in res["single_states"]}
        self.assertEqual(by_code["F05_WQP_VETO"]["mine_safety_class"], "SAFE_MINE_CLEAR_0X")
        self.assertGreaterEqual(by_code["F05_WQP_VETO"]["fat_tail_audit"]["veto_0x_fat_tail_retention"], 0.99)
        self.assertEqual(by_code["F10_CLIMAX_SHOCK"]["mine_safety_class"], "FAT_TAIL_KILLER_TRAP")

        # Verify planted 2-FSM synergy discovered in top_runner_lifting_pairs
        pair_codes = [tuple(sorted(p["codes"])) for p in res["top_runner_lifting_pairs"]]
        self.assertIn(("F01_YOUTH_VIGOR", "F04_MACRO_DUAL_FLOOR"), pair_codes)
        top_p = next(p for p in res["top_runner_lifting_pairs"] if tuple(sorted(p["codes"])) == ("F01_YOUTH_VIGOR", "F04_MACRO_DUAL_FLOOR"))
        self.assertTrue(top_p["sample_lit"])
        self.assertLess(top_p["p_boot_lift_2t"], 0.05)

        # Verify cross-market attachment & Markdown rendering
        attach_cross_market_agreement(res, res)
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
        self.assertIn("退窗枯竭否决", md)
        self.assertIn("肥尾杀手陷阱警示", md)

    def test_07_physical_wave_dedup_collapses_cross_tf_isomorphic_duplicates(self) -> None:
        # 30 waves, each duplicated as 30m (10,20,35) AND 60m (5,10,20) at exact same timestamp -> must collapse from 60 to 30!
        n_waves = 30
        n = n_waves * 2
        base_ts = np.arange(n_waves, dtype=np.int64) * 86400 + 1600000000
        cts = np.repeat(base_ts, 2)
        tf_idx = np.tile(np.array([0, 1], dtype=np.int16), n_waves)  # 0="30m", 1="60m"
        lad_idx = np.tile(np.array([1, 0], dtype=np.int8), n_waves)  # 1=(10,20,35), 0=(5,10,20) -> 30*35=1050 vs 60*20=1200 (ratio 0.875 in [0.5,2.0])
        sym_idx = np.zeros(n, dtype=np.int32)
        sgn = np.ones(n, dtype=np.int8)
        pool = _make_synthetic_pool(
            n,
            close_ts=cts,
            trail_r2=np.ones(n, dtype=np.float64),
            hit_3r=np.ones(n, dtype=bool),
            inst_stop=np.zeros(n, dtype=bool),
            tfs=["30m", "60m"],
            tf_idx=tf_idx,
            ladder_idx=lad_idx,
            sym_idx=sym_idx,
            sgn=sgn,
        )
        res = dissect_pool_cohort(
            pool,
            np.zeros(n, dtype=np.uint64),
            np.ones(n, dtype=bool),
            np.arange(n),
            cohort_label="wave_dedup_test",
            dedup_waves=True,
        )
        self.assertEqual(res["n_before_wave_dedup"], 60)
        self.assertEqual(res["n_events"], 30)

    def test_08_substate_registry_integrity(self) -> None:
        self.assertEqual(N_FSM11_SUBSTATES, 35)
        bits = [s.bit for s in FSM11_SUBSTATE_SPECS]
        self.assertEqual(bits, list(range(N_FSM11_SUBSTATES)))
        decoded = decode_mask_to_cn_names((1 << 0) | (1 << 26))
        self.assertEqual(decoded, ["青春活力初生波", "拧绳箱体破箱"])


if __name__ == "__main__":
    unittest.main()
