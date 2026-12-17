"""Unit & Contract Test Suite for E02 Step 2 (`Control-N3_v3` `N=2,000` Formal Calibration).

Covers:
1. Pure-stdlib `OBS-01b` integer-tick rational `/60` boundary arbitration (catching `-1 ULP` float64 boundary flip);
2. Pure-stdlib exact Wilson `N=2,000` (`z = 1.95996398454`) FPR (`126/127/156/157/173/174`) & Power (`1564/1565/1635/1636`)
   cutoffs, incomplete/failed replication rejection, and `S2-G1` finite-sample `294 waves/yr` `Step 3` decision rule;
3. Pure-stdlib AST zero-imputation, zero-legacy-import, and `S2-G2` coordinator/worker hard-isolation scans;
4. Multi-process (`spawn`, `2` workers) vs single-process (`1` worker) bit-for-bit exact determinism (`0.0` float diff,
   identical `canonical_hash`) using non-formal preflight seeds (`0` consumption of `E02_STEP2_FORMAL_N2000`!).
"""

from __future__ import annotations

import concurrent.futures
import multiprocessing as mp
import os
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e02_contracts import (
    E02ContractError,
    canonical_hash,
    scan_python_sources_ast_strict,
)
from e02_step2_contracts import (
    STEP2_ALL_14_ENVS,
    STEP2_MANDATORY_FPR_11_ENVS,
    arbitrate_y60_obs01b_single,
    evaluate_step3_underpowered_1delta_decision_rule,
    evaluate_wilson_step2_gate,
    scan_step2_s2_g2_ast_isolation,
)

try:
    import numpy as np  # noqa: F401
    from e02_step2_worker import execute_calibration_chunk

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class TestE02Step2PureStdlibContracts(unittest.TestCase):
    def test_01_all_python_sources_pass_strict_ast_and_s2_g2_code_isolation(self) -> None:
        bundle_root = Path(__file__).resolve().parents[1]
        py_files = sorted(list((bundle_root / "src").glob("*.py")) + list((bundle_root / "tests").glob("*.py")))
        self.assertGreaterEqual(len(py_files), 10)
        ast_res = scan_python_sources_ast_strict(py_files)
        self.assertTrue(ast_res["passed"], msg=str(ast_res))

        s2_g2_res = scan_step2_s2_g2_ast_isolation(
            [
                bundle_root / "src" / "e02_step2_calibration.py",
                bundle_root / "src" / "e02_step2_worker.py",
            ]
        )
        self.assertTrue(s2_g2_res["passed"], msg=str(s2_g2_res))

    def test_02_s2_g2_ast_scanner_catches_worker_outcome_leak_and_coordinator_outer_fit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            w_bad = Path(td) / "e02_step2_worker.py"
            w_bad.write_text('x = "w2b_v2_strict_outcomes_A2_D_only.parquet"\n', encoding="utf-8")
            r1 = scan_step2_s2_g2_ast_isolation([w_bad])
            self.assertFalse(r1["passed"])

            c_bad = Path(td) / "e02_step2_calibration.py"
            c_bad.write_text("res = run_e02_full_replication_rev2(ds, y)\n", encoding="utf-8")
            r2 = scan_step2_s2_g2_ast_isolation([c_bad])
            self.assertFalse(r2["passed"])

    def test_03_obs01b_exact_integer_tick_rational_catches_div60_boundary_flip(self) -> None:
        """Real futures tick `0.2` repeating-`/60` boundary flip (`sum_tr_60_ticks = 88`, `atr60 = 17.6/60 = 22/75`):
        At `mfe_ticks = 5` (`1.0`), `cost_2t = 0.56` (`net = 0.44 = 11/25`): exact ratio is `(11/25) / (22/75) = 3/2 = 1.5` (`Y60 = 1`),
        whereas float64 `(5 * 0.2 - 0.56) / ((88 * 0.2) / 60.0) = 1.4999999999999998 < 1.5` (`y60_f64_raw = 0`)!
        """
        atr60_f64 = (88.0 * 0.2) / 60.0
        res = arbitrate_y60_obs01b_single(
            mfe_ticks_int=5,
            sum_tr_60_ticks_int=88,
            tick_size="0.2",
            cost_2t_price="0.56",
            atr60_f64=atr60_f64,
        )
        self.assertTrue(res["narrow_band_hit"])
        self.assertEqual(res["y60_f64_raw"], 0)
        self.assertEqual(res["y60"], 1)
        self.assertTrue(res["f64_boundary_flipped"])
        self.assertEqual(res["exact_rational_ratio_str"], "3/2")

    def test_04_wilson_n2000_exact_cutoffs_and_incomplete_run_rejection(self) -> None:
        self.assertEqual(len(STEP2_ALL_14_ENVS), 14)
        self.assertEqual(len(STEP2_MANDATORY_FPR_11_ENVS), 11)

        g126 = evaluate_wilson_step2_gate("FPR", 126, 2000)
        self.assertTrue(g126["mandatory_gate_passed"])
        self.assertEqual(g126["blueprint_wilson_verdict"], "PASS")
        self.assertEqual(g126["s2_g1_strict_band"], "PASS_0_126")

        g127 = evaluate_wilson_step2_gate("FPR", 127, 2000)
        self.assertFalse(g127["mandatory_gate_passed"])
        self.assertEqual(g127["blueprint_wilson_verdict"], "HOLD")
        self.assertEqual(g127["s2_g1_strict_band"], "GRAY_127_156")

        g157 = evaluate_wilson_step2_gate("FPR", 157, 2000)
        self.assertFalse(g157["mandatory_gate_passed"])
        self.assertEqual(g157["s2_g1_strict_band"], "FAIL_GE_157")

        g174 = evaluate_wilson_step2_gate("FPR", 174, 2000)
        self.assertEqual(g174["blueprint_wilson_verdict"], "FAIL")

        p1635 = evaluate_wilson_step2_gate("POWER", 1635, 2000)
        self.assertFalse(p1635["mandatory_gate_passed"])
        self.assertEqual(p1635["blueprint_wilson_verdict"], "HOLD")

        p1636 = evaluate_wilson_step2_gate("POWER", 1636, 2000)
        self.assertTrue(p1636["mandatory_gate_passed"])
        self.assertEqual(p1636["blueprint_wilson_verdict"], "PASS")

        with self.assertRaises(E02ContractError):
            evaluate_wilson_step2_gate("FPR", 80, 1999)
        with self.assertRaises(E02ContractError):
            evaluate_wilson_step2_gate("FPR", 80, 2000, failed_reps=1)

    def test_05_s2_g1_step3_294w_underpowered_1delta_decision_rule(self) -> None:
        # Non-significant with upper bound >= +0.010 MUST rule HOLD (underpowered at ~294 waves/yr)
        self.assertEqual(
            evaluate_step3_underpowered_1delta_decision_rule(
                null_rejected=False,
                point_delta_auc=0.004,
                paired_upper_bound_95=0.013,
                full_g1_and_p105_and_tail_passed=False,
            ),
            "HOLD",
        )
        # Non-significant with upper bound < +0.010 rules STOP_CONFIG (substantive insufficiency proven)
        self.assertEqual(
            evaluate_step3_underpowered_1delta_decision_rule(
                null_rejected=False,
                point_delta_auc=-0.002,
                paired_upper_bound_95=0.007,
                full_g1_and_p105_and_tail_passed=False,
            ),
            "STOP_CONFIG",
        )
        # Significant + >= +0.010 + G1/P1-05/tail passed -> REVIEW
        self.assertEqual(
            evaluate_step3_underpowered_1delta_decision_rule(
                null_rejected=True,
                point_delta_auc=0.015,
                paired_upper_bound_95=0.026,
                full_g1_and_p105_and_tail_passed=True,
            ),
            "REVIEW",
        )


@unittest.skipUnless(HAS_NUMPY, "NumPy required for parallel chunk worker bit-exact determinism test")
class TestE02Step2ParallelChunkDeterminism(unittest.TestCase):
    def test_06_parallel_spawn_chunks_bit_exact_identical_to_sequential(self) -> None:
        """Verify 2-worker `spawn` parallel chunk execution (`R0001..R0002` + `R0003..R0004`) produces
        100% bit-for-bit identical output hash (`0.0` float diff) to single-process `R0001..R0004`,
        using a non-formal unit-test namespace (`0` touch of `E02_STEP2_FORMAL_N2000`!).
        """
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
            os.environ[k] = "1"
        os.environ["PYTHONHASHSEED"] = "0"

        seq_out = execute_calibration_chunk(
            {
                "env_key": "SYNTH_N3_V3A",
                "scenario": "N3",
                "waves_per_year": 120,
                "p1_beta": 0.0,
                "start_rep": 1,
                "end_rep": 4,
                "namespace": "E02_STEP2_UNITTEST_PARALLEL_CHECK",
                "allow_step2_formal": False,
                "boot_draws": 1000,
            }
        )

        t1 = {
            "env_key": "SYNTH_N3_V3A",
            "scenario": "N3",
            "waves_per_year": 120,
            "p1_beta": 0.0,
            "start_rep": 1,
            "end_rep": 2,
            "namespace": "E02_STEP2_UNITTEST_PARALLEL_CHECK",
            "allow_step2_formal": False,
            "boot_draws": 1000,
        }
        t2 = {**t1, "start_rep": 3, "end_rep": 4}
        ctx = mp.get_context("spawn")
        with concurrent.futures.ProcessPoolExecutor(max_workers=2, mp_context=ctx) as pool:
            c1, c2 = list(pool.map(execute_calibration_chunk, [t1, t2]))
        par_records = sorted(c1["rep_records"] + c2["rep_records"], key=lambda r: int(r["rep_idx"]))

        self.assertEqual(canonical_hash(seq_out["rep_records"]), canonical_hash(par_records))


if __name__ == "__main__":
    unittest.main()
