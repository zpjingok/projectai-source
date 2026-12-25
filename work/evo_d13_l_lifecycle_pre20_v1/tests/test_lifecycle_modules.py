"""Unit tests for D13-L-LIFECYCLE-PRE20-01 V1.0 Stage A/B/C modules & firewall invariants."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from work.evo_d13_l_lifecycle_pre20_v1.src.binding import (
    EXPECTED_DAILY_MA60_CLASSIFICATION,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS_6,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    R21_EXPECTED_BASELINE,
    SEMANTIC_LAYERS_ENUM_4,
)
from work.evo_d13_l_lifecycle_pre20_v1.src.causal_snapshot import (
    compute_p2a_permutation_invariant_bag,
    compute_segment_causal_kinematics_from_ohlc,
    run_prefix_invariance_audit,
)
from work.evo_d13_l_lifecycle_pre20_v1.src.f07_entry_timing import evaluate_first_passage_barrier
from work.evo_d13_l_lifecycle_pre20_v1.src.input_firewall import (
    FirewallError,
    validate_discovery_interface_v2,
    validate_predictor_features,
)
from work.evo_d13_l_lifecycle_pre20_v1.src.price_waves import (
    brute_force_reference_check,
    compute_l_price_b_segment,
    detect_l_price_a_segment,
)
from work.evo_d13_l_lifecycle_pre20_v1.src.stage_c_discovery import benjamini_hochberg_qvalues


class TestLifecycleModules(unittest.TestCase):
    def test_l_price_a_close_only_mirror_and_right_censoring(self) -> None:
        closes = [100.0, 100.4, 101.2, 102.5, 102.0, 103.0, 101.8, 100.5, 101.0, 102.2, 102.4]
        inv = [200.0 - x for x in closes]
        n = len(closes)
        idxs = list(range(n))
        ts = [1500000000 + 1800 * i for i in range(n)]
        atrs = [1.0] * n
        wp, ap = detect_l_price_a_segment(
            symbol="S", contract_id="C1", segment_id="SEG1",
            bar_ids=[f"B{i}" for i in range(n)], bar_idxs=idxs, close_ts=ts, years=[2017] * n,
            closes=closes, atrs=atrs, gap_breaks=[False] * n, valid_ohlcs=[True] * n,
        )
        wn, an = detect_l_price_a_segment(
            symbol="S", contract_id="C1", segment_id="SEG1",
            bar_ids=[f"B{i}" for i in range(n)], bar_idxs=idxs, close_ts=ts, years=[2017] * n,
            closes=inv, atrs=atrs, gap_breaks=[False] * n, valid_ohlcs=[True] * n,
        )
        self.assertEqual(len(wp), len(wn))
        self.assertEqual(wp[-1]["censoring_status"], "RIGHT_CENSORED")
        self.assertEqual(wn[-1]["censoring_status"], "RIGHT_CENSORED")
        for a, b in zip(wp, wn):
            self.assertEqual(a["direction"], -b["direction"])
            self.assertEqual(a["start_bar_idx"], b["start_bar_idx"])
            self.assertEqual(a["end_bar_idx"], b["end_bar_idx"])
            self.assertEqual(a["end_confirmed_bar_idx"], b["end_confirmed_bar_idx"])
        # All annotations must be AUDIT_AND_POSTHOC_ONLY
        for r in ap:
            self.assertEqual(r["view"], "AUDIT_AND_POSTHOC_ONLY")
            self.assertFalse(r["prediction_input_allowed"])

    def test_l_price_b_oracle_and_cutoff_censoring(self) -> None:
        n = 45
        rng = np.random.default_rng(7)
        c = 100.0 + np.cumsum(rng.normal(0.0, 0.4, n))
        h = c + 0.5
        l = c - 0.5
        a = np.full(n, 1.0, dtype=np.float64)
        idxs = np.arange(n, dtype=np.int64)
        ts = np.array([PRE20_CUTOFF_TS - 1800 * (n - 5 - i) for i in range(n)], dtype=np.int64)
        gaps = np.zeros(n, dtype=bool)
        gaps[20] = True  # synthetic gap break
        valids = np.ones(n, dtype=bool)
        res = compute_l_price_b_segment(
            bar_idxs=idxs, close_ts=ts, highs=h, lows=l, closes=c, atrs=a,
            gap_breaks=gaps, valid_ohlcs=valids, cost_2t_price=0.05,
        )
        bf = brute_force_reference_check(
            bar_idxs=idxs.tolist(), close_ts=ts.tolist(), highs=h.tolist(), lows=l.tolist(),
            closes=c.tolist(), atrs=a.tolist(), gap_breaks=gaps.tolist(), valid_ohlcs=valids.tolist(),
            cost_2t_price=0.05, vec_l_price_b=res, sample_positions=list(range(n)),
        )
        self.assertTrue(bf["passed"], bf)
        # Bars crossing gap_break[20] or >= PRE20_CUTOFF_TS must be RIGHT_CENSORED
        self.assertEqual(res[8]["maturity_status"][15], "RIGHT_CENSORED")
        self.assertEqual(res[8]["maturity_status"][n - 6], "RIGHT_CENSORED")

    def test_l03_b_n_t_streak_boundary_and_prefix_invariance(self) -> None:
        n = 120
        c = np.rint((100.0 + np.arange(n) * 0.25) * PRICE_SCALE).astype(np.int64)
        o = np.concatenate(([c[0]], c[:-1]))
        h = np.maximum(o, c) + 5000
        l = np.minimum(o, c) - 5000
        kin = compute_segment_causal_kinematics_from_ohlc(
            open_int=o, high_int=h, low_int=l, close_int=c,
            gap_break=np.zeros(n, dtype=bool), valid_ohlc=np.ones(n, dtype=bool),
        )
        self.assertEqual(kin["l03_boundary_violations"], 0)
        # For MA10: streak == 11 (idx 10) -> d_valid=True, b_valid=False; streak == 12 (idx 11) -> b_valid=True
        self.assertTrue(bool(kin["d_valid"][10][10]))
        self.assertFalse(bool(kin["b_valid"][10][10]))
        self.assertTrue(bool(kin["b_valid"][10][11]))

        pi = run_prefix_invariance_audit([])
        self.assertTrue(pi["exact_zero_drift"])
        self.assertEqual(pi["max_float_diff"], 0.0)
        self.assertEqual(pi["discrete_diffs"], 0)

    def test_p2a_exact_permutation_invariance(self) -> None:
        rng = np.random.default_rng(1234)
        block = rng.normal(0.0, 2.0, (16, 5))
        orig = compute_p2a_permutation_invariant_bag(block, window=16)[-1]
        for seed in (1, 2, 3):
            perm = np.random.default_rng(seed).permutation(16)
            reord = compute_p2a_permutation_invariant_bag(block[perm], window=16)[-1]
            self.assertLessEqual(float(np.max(np.abs(orig - reord))), 1e-12)

    def test_f07_conservative_dual_touch_sl_first_and_censoring(self) -> None:
        res = evaluate_first_passage_barrier(
            seg_bar_idxs=np.array([0, 1, 2], dtype=np.int64),
            seg_close_ts=np.array([1520000000, 1520001800, 1520003600], dtype=np.int64),
            seg_highs=np.array([100.2, 105.0, 101.0], dtype=np.float64),
            seg_lows=np.array([99.8, 95.0, 99.0], dtype=np.float64),
            seg_closes=np.array([100.0, 103.0, 101.0], dtype=np.float64),
            seg_atrs=np.array([1.0, 1.0, 1.0], dtype=np.float64),
            seg_gaps=np.array([False, False, False], dtype=bool),
            seg_valids=np.array([True, True, True], dtype=bool),
            entry_pos=0, direction=1, k_sl=1.0, mk_ratio=2.0, t_max=2,
            cost_1t_price=0.02, cost_2t_price=0.04,
        )
        self.assertEqual(res["status"], "DUAL_TOUCH_SL_LOSS")
        self.assertEqual(res["r_gross"], -1.0)
        self.assertEqual(res["win"], 0)
        self.assertAlmostEqual(res["r_2t"], -1.04, places=12)

        # Cutoff censoring check
        res_c = evaluate_first_passage_barrier(
            seg_bar_idxs=np.array([0, 1], dtype=np.int64),
            seg_close_ts=np.array([PRE20_CUTOFF_TS - 1800, PRE20_CUTOFF_TS], dtype=np.int64),
            seg_highs=np.array([100.2, 100.3], dtype=np.float64),
            seg_lows=np.array([99.8, 99.7], dtype=np.float64),
            seg_closes=np.array([100.0, 100.1], dtype=np.float64),
            seg_atrs=np.array([1.0, 1.0], dtype=np.float64),
            seg_gaps=np.array([False, False], dtype=bool),
            seg_valids=np.array([True, True], dtype=bool),
            entry_pos=0, direction=1, k_sl=1.0, mk_ratio=2.0, t_max=2,
            cost_1t_price=0.02, cost_2t_price=0.04,
        )
        self.assertEqual(res_c["status"], "RIGHT_CENSORED")

    def test_bh_fdr_and_feature_guard(self) -> None:
        qs = benjamini_hochberg_qvalues([0.001, 0.01, 0.04, 0.50])
        self.assertAlmostEqual(qs[0], 0.004, places=12)
        self.assertAlmostEqual(qs[1], 0.02, places=12)
        self.assertAlmostEqual(qs[2], 0.04 * 4.0 / 3.0, places=12)
        self.assertAlmostEqual(qs[3], 0.50, places=12)

        allow = {
            "v0_v5_allowed_fields": ["vel_p30_20"],
            "v6_v7_explicit_reference_fields": ["fan_kendall_tau_11"],
            "v8_forbidden_audit_fields": ["is_night_session"],
            "causal_derived_allowed_fields": ["s2_any_count"],
            "posthoc_forbidden_fields": ["posthoc_stage"],
            "p2_forbidden_sequential_fields": list(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6),
        }
        self.assertEqual(validate_predictor_features(["vel_p30_20", "s2_any_count"], allowlist_contract=allow), ["vel_p30_20", "s2_any_count"])
        with self.assertRaises(FirewallError):
            validate_predictor_features(["is_night_session"], allowlist_contract=allow)
        with self.assertRaises(FirewallError):
            validate_predictor_features(["posthoc_stage"], allowlist_contract=allow)
        with self.assertRaises(FirewallError):
            validate_predictor_features(["fan_kendall_tau_11"], allowlist_contract=allow, allow_explicit_reference=False)
        with self.assertRaises(FirewallError):
            validate_predictor_features(["recovery_age"], allowlist_contract=allow, forbid_sequential_p2=True)

    def test_nb_l3_ext01_validation_rejects_bad_v1_field(self) -> None:
        di = {
            "field_registry": {
                f"f{i}": {"view": "V1_MA_KINEMATICS", "semantic_layer": "FOUNDATION_PRIMITIVE", "learning_permission": "ALLOWED"}
                for i in range(439)
            },
            "p2_forbidden_sequential_fields": list(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6),
        }
        di["field_registry"]["actk_10"] = {
            "view": "V1_MA_KINEMATICS",
            "semantic_layer": "ANCHOR_DEPENDENT_VIEW",
            "learning_permission": "ALLOWED",
        }
        res = validate_discovery_interface_v2(
            di,
            semantic_layers_enum=SEMANTIC_LAYERS_ENUM_4,
            daily_ma60_classification=EXPECTED_DAILY_MA60_CLASSIFICATION,
            r21_actual=R21_EXPECTED_BASELINE,
        )
        self.assertFalse(res["nb_l3_ext01_01_passed"])


if __name__ == "__main__":
    unittest.main()
