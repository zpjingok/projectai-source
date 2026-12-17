"""Unit Tests for E03 Step 1 Pure-Stdlib Contracts & Vectorized Joint Non-Inferiority Harness.

- All pure-stdlib contract tests (`TestE03PureStdlibContracts`) run with ZERO third-party dependencies
  under bare `/usr/bin/python3` on clean Linux `x86_64` or macOS `arm64` environments (`0` skips).
- Vectorized numerical tests (`TestE03VectorizedMath`) run automatically whenever `numpy` is installed.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e03_contracts import (  # noqa: E402
    E03ContractError,
    ForbiddenCutoffError,
    ForbiddenSymbolError,
    FormalNamespaceLockedError,
    ReverseWallCostViolationError,
    STEP1_PREFLIGHT_NAMESPACE,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    arbitrate_first_passage_bar_obs01b,
    arbitrate_unilateral_obs01b,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_p1_02_physical_reverse_wall,
    audit_v3a_donor_trace_sorted,
    compare_cross_arch,
    derive_e03_seed,
    evaluate_wilson_formal_gate_n2000,
    scan_e03_step1_sources_ast_strict,
    validate_e1_lowerbound_and_5class_partition,
)

try:
    import numpy as np  # noqa: F401

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class TestE03PureStdlibContracts(unittest.TestCase):
    def test_01_d_domain_symbol_and_cutoff_guards(self) -> None:
        self.assertEqual(assert_d_allowed_symbol("CZCE.OI"), "CZCE.OI")
        with self.assertRaises(ForbiddenSymbolError):
            assert_d_allowed_symbol("CFFEX.IM")
        with self.assertRaises(ForbiddenSymbolError):
            assert_d_allowed_symbol("SHFE.au")
        self.assertEqual(assert_d_cutoff_shanghai(1704067199), 1704067199)
        with self.assertRaises(ForbiddenCutoffError):
            assert_d_cutoff_shanghai(1704067200)

    def test_02_p1_02_physical_reverse_wall_guard(self) -> None:
        assert_p1_02_physical_reverse_wall(
            deduct_cost_on_forward_once=True,
            deduct_cost_on_reverse_wall=False,
            use_d_net_for_ordering=False,
        )
        with self.assertRaises(ReverseWallCostViolationError):
            assert_p1_02_physical_reverse_wall(
                deduct_cost_on_forward_once=True,
                deduct_cost_on_reverse_wall=True,
                use_d_net_for_ordering=False,
            )
        with self.assertRaises(ReverseWallCostViolationError):
            assert_p1_02_physical_reverse_wall(
                deduct_cost_on_forward_once=True,
                deduct_cost_on_reverse_wall=False,
                use_d_net_for_ordering=True,
            )

    def test_03_obs01b_dual_wall_rational_arbitration_catches_1ulp_flip_and_high_cost(self) -> None:
        # Non-dyadic tick=0.2, sum_tr_60=4440 -> ATR60_exact = 74/5 = 14.8; origin=14.8, high=37.0 -> fav=22.2 -> 22.2/14.8 == 3/2 exact, f64 = 1.4999999999999998
        res = arbitrate_first_passage_bar_obs01b(
            side=1,
            origin_px=14.8,
            bar_high=37.0,
            bar_low=10.0,
            sum_tr_n_ticks_int=4440,
            denom_n=60,
            tick_size=0.2,
            cost_px=0.0,
            atr_n_f64=(4440 * 0.2) / 60.0,
        )
        self.assertTrue(res["hit_up_exact"])
        self.assertFalse(res["hit_up_f64"])
        self.assertTrue(res["f64_boundary_flip_caught"])
        self.assertEqual(res["state_exact_rational"], "CLEAN_ADVANCE")
        self.assertEqual(res["state_f64"], "NEITHER")

        # P1-02 high friction c/A = 1.25 at zero adverse price move MUST NOT trigger reverse wall!
        res_hc = arbitrate_first_passage_bar_obs01b(
            side=-1,
            origin_px=200.0,
            bar_high=200.0,
            bar_low=199.0,
            sum_tr_n_ticks_int=600,
            denom_n=60,
            tick_size=1.0,
            cost_px=12.5,
            atr_n_f64=10.0,
        )
        self.assertFalse(res_hc["hit_down_exact"])
        self.assertEqual(res_hc["state_exact_rational"], "NEITHER")

        uni = arbitrate_unilateral_obs01b(
            mfe_ticks_int=37,
            sum_tr_n_ticks_int=1480,
            denom_n=60,
            tick_size=0.6,
            cost_px=0.0,
            atr_n_f64=(1480 * 0.6) / 60.0,
        )
        self.assertTrue(uni["hit_exact"])
        self.assertFalse(uni["hit_f64"])
        self.assertTrue(uni["f64_boundary_flipped"])

    def test_04_e1_lowerbound_and_5class_set_algebra(self) -> None:
        valid_rec = {
            "n_subset_total": 100,
            "timing_5class_counts": {
                "EXITED_BEFORE_UP_HIT": 70,
                "UP_HIT_BEFORE_EXIT": 12,
                "SAME_BAR_AMBIGUOUS": 6,
                "NEVER_HIT_WITHIN_H32": 8,
                "RIGHT_CENSORED": 4,
            },
            "lower_bound_H8": 55,
            "single_snapshot_lower_bound_H16": 40,
            "both_H8_and_H16_snapshot_count": 35,
            "cumulative_lower_bound_H8_or_H16": 60,
            "same_window_exited_before_up_gap": 10,
        }
        out = validate_e1_lowerbound_and_5class_partition(valid_rec)
        self.assertTrue(out["partition_closed_100pct"])
        self.assertTrue(out["monotonic_cumulative_inequality_holds"])

        bad_rec = dict(valid_rec, cumulative_lower_bound_H8_or_H16=75, same_window_exited_before_up_gap=-5)
        with self.assertRaises(E03ContractError):
            validate_e1_lowerbound_and_5class_partition(bad_rec)

    def test_05_formal_step2_seed_namespace_locked_in_step1(self) -> None:
        rid, sd = derive_e03_seed("SYNTH_N0_V3A", 1, namespace=STEP1_PREFLIGHT_NAMESPACE)
        self.assertIn("E03_STEP1_PREFLIGHT_N20", rid)
        self.assertGreater(sd, 0)
        with self.assertRaises(FormalNamespaceLockedError):
            derive_e03_seed("SYNTH_N0_V3A", 1, namespace=STEP2_FORMAL_RESERVED_NAMESPACE)

    def test_06_exact_wilson_formal_boundaries_n2000_and_preflight_guard(self) -> None:
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"], "PASS")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"], "FAIL")

        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"], "PASS")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"], "FAIL")

        pf = evaluate_wilson_formal_gate_n2000("FPR", 0, 20, is_preflight_only=True)
        self.assertFalse(pf["formal_pass_allowed"])
        self.assertEqual(pf["formal_status"], "PREFLIGHT_N20_NOT_FORMAL_CALIBRATION")

    def test_07_ast_scanner_catches_imputation_imports_and_legacy_oof_probs(self) -> None:
        src_files = sorted(SRC_DIR.glob("*.py"))
        clean = scan_e03_step1_sources_ast_strict(src_files)
        self.assertTrue(clean["passed"], msg=str(clean))

        with tempfile.TemporaryDirectory() as td:
            bad_py = Path(td) / "bad_runner.py"
            bad_py.write_text('import quant_lib\nx = a.nan_to_num(0)\ns = "r2p_oof_predictions.parquet"\n', encoding="utf-8")
            bad_res = scan_e03_step1_sources_ast_strict([bad_py])
            self.assertFalse(bad_res["passed"])
            self.assertEqual(len(bad_res["import_violations"]), 1)
            self.assertEqual(len(bad_res["imputation_violations"]), 1)
            self.assertEqual(len(bad_res["legacy_prob_violations"]), 1)

    def test_08_obs02_cross_arch_and_obs03_sorted_donor_audit(self) -> None:
        cmp_ok = compare_cross_arch({"k": 3, "v": [1.0, 2.0]}, {"k": 3, "v": [1.0, 2.0 + 1e-13]})
        self.assertTrue(cmp_ok["passed"])
        cmp_bad = compare_cross_arch({"k": 3}, {"k": 4})
        self.assertFalse(cmp_bad["passed"])

        buckets = {"2020|2": [("W_A", [0, 1], [1.0, 0.0]), ("W_B", [2, 3], [0.0, 1.0])]}
        aud = audit_v3a_donor_trace_sorted(buckets, {"2020|2": ["W_B", "W_A"]})
        self.assertTrue(aud["passed"])
        self.assertEqual(aud["n_groups_swapped"], 2)


@unittest.skipUnless(HAS_NUMPY, "NumPy not installed in pure-stdlib environment")
class TestE03VectorizedMath(unittest.TestCase):
    def test_09_counterexample_marginal_g1_passes_while_joint_ni_intercepts(self) -> None:
        from e03_vectorized_math import generate_e03_coupled_path_synthetic_dataset, run_e03_full_replication

        ds, out, _ = generate_e03_coupled_path_synthetic_dataset("FP_EARLY_BREAK_COUNTEREXAMPLE", 20261217, waves_per_year=500)
        res = run_e03_full_replication(ds, out, boot_draws=2000, boot_seed=17)
        g = res["gate"]
        self.assertTrue(g["marginal_g1_null_rejected_0p05"])
        self.assertFalse(g["joint_noninferiority_promoted"])
        self.assertEqual(g["joint_verdict"], "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED")

    def test_10_p1_05_intercepts_n2_step_volatility_leak(self) -> None:
        from e03_vectorized_math import generate_e03_coupled_path_synthetic_dataset, run_p1_05_attribution_audit_e03

        ds, out, _ = generate_e03_coupled_path_synthetic_dataset("N2_STEP", 20261218, waves_per_year=500)
        aud = run_p1_05_attribution_audit_e03(ds, out, boot_draws=2000, boot_seed=19)
        self.assertNotEqual(aud["p1_05_attribution_verdict"], "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION")


if __name__ == "__main__":
    unittest.main()
