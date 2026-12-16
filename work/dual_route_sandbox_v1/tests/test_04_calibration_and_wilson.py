"""Unit tests for Component 6 (calibration_n3_v3.py): Wilson math, exact binomial, v3A/v3B, cheat traps."""

from __future__ import annotations

import unittest

from calibration_n3_v3 import (
    FORMAL_RESERVED_NAMESPACE,
    audit_pipeline_symmetry,
    audit_v3a_donor_trace,
    compute_rc2_math_reference_table,
    derive_drill_seed,
    evaluate_formal_calibration_gate,
    run_symmetric_pipeline_once,
    run_v3a_equal_length_permutation,
    run_v3b_conditional_null,
    wilson_ci_95,
)
from contracts import ContractViolationError, D_CUTOFF_TS
from synthetic_data import generate_smoke_scenario_dataset


class TestCalibrationAndWilson(unittest.TestCase):
    def test_rc2_section3_wilson_and_binomial_math_exact(self) -> None:
        t = compute_rc2_math_reference_table()
        self.assertEqual(t["floors"]["2000"], [126, 174, 1564, 1636])
        self.assertAlmostEqual(t["wilson_10_of_200_upper"], 0.089578, places=5)
        self.assertAlmostEqual(t["pass_200_true_0p05_k_le_7"], 0.213305, places=5)
        self.assertAlmostEqual(t["onesided_p_200_k_ge_18_true_0p05"], 0.012089, places=5)
        self.assertAlmostEqual(t["onesided_p_200_k_ge_19_true_0p05"], 0.005824, places=5)
        self.assertAlmostEqual(t["detect_200_k_ge_19_true_0p10"], 0.627581, places=5)
        self.assertAlmostEqual(t["pass_1000_true_0p05_wilson_pass"], 0.889438, places=5)
        self.assertAlmostEqual(t["pass_2000_true_0p05_k_le_126"], 0.995743, places=5)
        self.assertAlmostEqual(t["fail_2000_true_0p10_k_ge_174"], 0.977579, places=5)
        self.assertAlmostEqual(t["power_2000_true_0p85_k_ge_1636"], 0.999959, places=5)
        self.assertAlmostEqual(t["step_neg1p3_plain_ols_r2"], 0.6197, places=3)

    def test_formal_gate_cutoffs_and_forbidden_pass_blocks(self) -> None:
        self.assertEqual(evaluate_formal_calibration_gate("FPR", 126, 2000, is_math_fixture=True)["math_boundary_verdict"], "PASS")
        self.assertEqual(evaluate_formal_calibration_gate("FPR", 127, 2000, is_math_fixture=True)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_formal_calibration_gate("FPR", 173, 2000, is_math_fixture=True)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_formal_calibration_gate("FPR", 174, 2000, is_math_fixture=True)["math_boundary_verdict"], "FAIL")

        self.assertEqual(evaluate_formal_calibration_gate("POWER", 1564, 2000, is_math_fixture=True)["math_boundary_verdict"], "FAIL")
        self.assertEqual(evaluate_formal_calibration_gate("POWER", 1565, 2000, is_math_fixture=True)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_formal_calibration_gate("POWER", 1635, 2000, is_math_fixture=True)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_formal_calibration_gate("POWER", 1636, 2000, is_math_fixture=True)["math_boundary_verdict"], "PASS")

        # None of these can obtain formal PASS!
        self.assertFalse(evaluate_formal_calibration_gate("FPR", 4, 200)["formal_pass_allowed"])
        self.assertFalse(evaluate_formal_calibration_gate("FPR", 100, 1999)["formal_pass_allowed"])
        self.assertFalse(evaluate_formal_calibration_gate("FPR", 100, 2000, environments=["N0", "N1"])["formal_pass_allowed"])
        self.assertFalse(evaluate_formal_calibration_gate("FPR", 100, 2000, exchangeable_ok=False)["formal_pass_allowed"])
        self.assertFalse(evaluate_formal_calibration_gate("POWER", 1700, 2000, is_positive_control_valid=False)["formal_pass_allowed"])

    def test_v3a_v3b_and_formal_seed_lock(self) -> None:
        with self.assertRaises(ContractViolationError):
            derive_drill_seed("N0", 1, namespace=FORMAL_RESERVED_NAMESPACE)

        ds = generate_smoke_scenario_dataset("N1", seed=4401, waves_per_year=12)
        v3a = run_v3a_equal_length_permutation(
            ds["dict_rows"], seed=4402, allowed_cutoff_ts=D_CUTOFF_TS,
            stratum_fn=lambda r: f"Y{r['year']}", scenario_is_exchangeable=True,
        )
        self.assertEqual(v3a["status"], "OK")
        exp_eids = {r["event_id"] for r in ds["dict_rows"]}
        exp_glens = {}
        for r in ds["dict_rows"]:
            exp_glens[r["group_id"]] = exp_glens.get(r["group_id"], 0) + 1
        self.assertTrue(audit_v3a_donor_trace(v3a["donor_trace"], D_CUTOFF_TS, exp_eids, exp_glens)["passed"])

        v3b = run_v3b_conditional_null(
            ds["dict_rows"], ds["p_true_map"], seed=4403,
            v_wave=0.4, v_block=0.0, v_indiv=0.6, allowed_cutoff_ts=D_CUTOFF_TS,
        )
        self.assertEqual(v3b["status"], "OK")
        self.assertEqual(len(v3b["null_labels"]), len(ds["dict_rows"]))

        # Frozen Top-K cheat must fail symmetry audit
        pipe_bad = run_symmetric_pipeline_once(
            ds["model_rows"], v3b["null_labels"], ds["cand_col_names"],
            c_grid=(0.01, 0.1), top_k=2, force_bug_frozen_topk=["cand_shape_0", "cand_noise_0"],
        )
        self.assertFalse(audit_pipeline_symmetry(pipe_bad)["passed"])


if __name__ == "__main__":
    unittest.main()
