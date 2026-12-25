"""Unit Tests for E03 Step 2 Pure-Stdlib Contracts, Dual-Column Wilson Gates, S2-G1 Step 3 Rule,
S2-G2 AST Hard-Isolation Auditor & Parallel Chunk Bit-Exact Reproducibility.

- All pure-stdlib contract tests (`TestE03Step2PureStdlibContracts`) run with ZERO third-party dependencies
  under bare `/usr/bin/python3` on clean Linux `x86_64` or macOS `arm64` environments (`0` skips).
- Vectorized worker chunk determinism test (`TestE03Step2WorkerDeterminism`) runs whenever `numpy` is installed.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e03_contracts import E03ContractError, WILSON_Z_95, scan_e03_step1_sources_ast_strict  # noqa: E402
from e03_step2_contracts import (  # noqa: E402
    STEP2_ALL_15_ENVS,
    STEP2_MANDATORY_FPR_11_ENVS,
    evaluate_e03_step3_joint_decision_rule,
    evaluate_wilson_step2_gate_e03,
    exact_binomial_tail_prob,
    scan_e03_step2_s2_g2_ast_isolation,
)

try:
    import numpy as np  # noqa: F401

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class TestE03Step2PureStdlibContracts(unittest.TestCase):
    def test_01_canonical_15_environments_and_wilson_z_guard(self) -> None:
        self.assertEqual(len(STEP2_ALL_15_ENVS), 15)
        self.assertEqual(len(STEP2_MANDATORY_FPR_11_ENVS), 11)
        self.assertIn("REAL_A2_30M_WC_V3B", STEP2_MANDATORY_FPR_11_ENVS)
        self.assertIn("SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE", STEP2_ALL_15_ENVS)

        with self.assertRaises(E03ContractError):
            evaluate_wilson_step2_gate_e03("FPR", 126, 2000, z_val=1.64485)
        with self.assertRaises(E03ContractError):
            evaluate_wilson_step2_gate_e03("FPR", 10, 2000, failed_reps=1)

    def test_02_exact_wilson_fpr_and_power_boundaries_n2000(self) -> None:
        g126 = evaluate_wilson_step2_gate_e03("FPR", 126, 2000, z_val=WILSON_Z_95)
        self.assertTrue(g126["mandatory_gate_passed"])
        self.assertEqual(g126["s2_g1_strict_band"], "PASS_0_126")

        g127 = evaluate_wilson_step2_gate_e03("FPR", 127, 2000)
        self.assertFalse(g127["mandatory_gate_passed"])
        self.assertEqual(g127["blueprint_wilson_verdict"], "HOLD")
        self.assertEqual(g127["s2_g1_strict_band"], "GRAY_127_156")

        g174 = evaluate_wilson_step2_gate_e03("FPR", 174, 2000)
        self.assertEqual(g174["blueprint_wilson_verdict"], "FAIL")

        p1636 = evaluate_wilson_step2_gate_e03("POWER", 1636, 2000)
        self.assertTrue(p1636["mandatory_gate_passed"])
        p1635 = evaluate_wilson_step2_gate_e03("POWER", 1635, 2000)
        self.assertFalse(p1635["mandatory_gate_passed"])
        self.assertEqual(p1635["blueprint_wilson_verdict"], "HOLD")

        bprob = exact_binomial_tail_prob(10, 8, 10, "0.5")
        self.assertAlmostEqual(bprob, 56.0 / 1024.0, places=12)

    def test_03_s2_g1_step3_joint_decision_rule_protects_underpowered_and_ni_crossings(self) -> None:
        # 1) All 5 gates pass -> REVIEW
        self.assertEqual(
            evaluate_e03_step3_joint_decision_rule(
                marginal_null_rejected=True,
                marginal_full_g1_promoted=True,
                point_delta_auc=0.015,
                paired_one_sided_95_ub_delta_auc=0.025,
                p1_05_passed=True,
                right_tail_passed=True,
                eb_point_diff=-0.004,
                eb_one_sided_95_ub=0.005,
                eb_worsened_stop=False,
                rclip_point_diff=0.04,
                rclip_one_sided_95_lb=-0.01,
                rclip_worsened_stop=False,
                ambiguous_sensitivity_no_flip=True,
            ),
            "REVIEW",
        )
        # 2) Worsened early breakdown -> STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED
        self.assertEqual(
            evaluate_e03_step3_joint_decision_rule(
                marginal_null_rejected=True,
                marginal_full_g1_promoted=True,
                point_delta_auc=0.022,
                paired_one_sided_95_ub_delta_auc=0.032,
                p1_05_passed=True,
                right_tail_passed=True,
                eb_point_diff=0.028,
                eb_one_sided_95_ub=0.039,
                eb_worsened_stop=True,
                rclip_point_diff=0.02,
                rclip_one_sided_95_lb=-0.01,
                rclip_worsened_stop=False,
                ambiguous_sensitivity_no_flip=True,
            ),
            "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED",
        )
        # 3) Non-significant dAUC with 1-sided 95% UB >= +0.010 -> mandatory HOLD (never false STOP_CONFIG!)
        self.assertEqual(
            evaluate_e03_step3_joint_decision_rule(
                marginal_null_rejected=False,
                marginal_full_g1_promoted=False,
                point_delta_auc=0.003,
                paired_one_sided_95_ub_delta_auc=0.013,
                p1_05_passed=False,
                right_tail_passed=True,
                eb_point_diff=0.001,
                eb_one_sided_95_ub=0.007,
                eb_worsened_stop=False,
                rclip_point_diff=0.01,
                rclip_one_sided_95_lb=-0.02,
                rclip_worsened_stop=False,
                ambiguous_sensitivity_no_flip=True,
            ),
            "HOLD",
        )
        # 4) Positive dAUC passing G1, EB point non-inferior (+0.003 <= +0.010) but finite-sample UB = +0.014 > +0.010 -> HOLD!
        self.assertEqual(
            evaluate_e03_step3_joint_decision_rule(
                marginal_null_rejected=True,
                marginal_full_g1_promoted=True,
                point_delta_auc=0.014,
                paired_one_sided_95_ub_delta_auc=0.024,
                p1_05_passed=True,
                right_tail_passed=True,
                eb_point_diff=0.003,
                eb_one_sided_95_ub=0.014,
                eb_worsened_stop=False,
                rclip_point_diff=0.03,
                rclip_one_sided_95_lb=-0.01,
                rclip_worsened_stop=False,
                ambiguous_sensitivity_no_flip=True,
            ),
            "HOLD",
        )

    def test_04_ast_s2_g2_worker_and_coordinator_isolation(self) -> None:
        all_py = sorted(list(SRC_DIR.glob("*.py")) + [Path(__file__).resolve()])
        base_clean = scan_e03_step1_sources_ast_strict(all_py)
        self.assertTrue(base_clean["passed"], msg=str(base_clean))

        s2_clean = scan_e03_step2_s2_g2_ast_isolation(
            [SRC_DIR / "e03_step2_calibration.py", SRC_DIR / "e03_step2_worker.py"]
        )
        self.assertTrue(s2_clean["passed"], msg=str(s2_clean))

        with tempfile.TemporaryDirectory() as td:
            w_bad = Path(td) / "e03_step2_worker.py"
            w_bad.write_text('X = "e03_path_scalars_D_only.parquet"\n', encoding="utf-8")
            c_bad = Path(td) / "e03_step2_calibration.py"
            c_bad.write_text("run_e03_full_replication(a, b)\n", encoding="utf-8")
            bad_res = scan_e03_step2_s2_g2_ast_isolation([w_bad, c_bad])
            self.assertFalse(bad_res["passed"])
            self.assertEqual(len(bad_res["violations"]), 2)


@unittest.skipUnless(HAS_NUMPY, "NumPy not installed in pure-stdlib environment")
class TestE03Step2WorkerDeterminism(unittest.TestCase):
    def test_05_chunk_split_invariance_1chunk_vs_2chunks(self) -> None:
        import os
        from e03_step2_worker import execute_e03_calibration_chunk

        for k_env in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
            os.environ[k_env] = "1"

        t_full = {
            "env_key": "SYNTH_N3_V3A",
            "scenario": "N3",
            "waves_per_year": 500,
            "p1_beta": 0.0,
            "start_rep": 1,
            "end_rep": 2,
            "namespace": "E03_STEP2_UNITTEST_NS",
            "allow_step2_formal": False,
            "boot_draws": 1000,
            "out_chunk_json": None,
        }
        t_a = dict(t_full, start_rep=1, end_rep=1)
        t_b = dict(t_full, start_rep=2, end_rep=2)

        r_full = execute_e03_calibration_chunk(t_full)["rep_records"]
        r_split = execute_e03_calibration_chunk(t_a)["rep_records"] + execute_e03_calibration_chunk(t_b)["rep_records"]
        self.assertEqual(r_full, r_split)


if __name__ == "__main__":
    unittest.main()
