"""Pure Python 3.9.6 stdlib unittest suite for LC5-EVO-D1.2.1 / CAL-REV1."""
from __future__ import annotations

import math
import pathlib
import random
import shutil
import sys
import unittest

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from audit_hook import AuditPolicyViolation, SandboxAuditGuard
from calibration_v2 import (
    FORMAL_N,
    WILSON_Z_95,
    CalibrationSpec,
    ConfirmReuseError,
    FormalLockRerunError,
    FormalLockStore,
    SeedCollisionError,
    SeedRegistry,
    calibrate_joint_bivariate,
    calibrate_scalar,
    combine_gate_and_drift_verdict,
    derive_seed,
    evaluate_formal_env_gates,
    evaluate_formal_injection_drift,
    evaluate_marginal_only_submission,
    evaluate_null_gate_2000,
    evaluate_power_gate_2000,
    run_formal_single,
    size_confirm_rounds,
    wilson_ci_95,
)
from fixtures import (
    make_coherent_bivariate_draw,
    make_coherent_bivariate_formal_draw,
    make_fixed_ratio_bivariate_draw,
    make_scalar_formal_draw,
    make_scalar_tanh_draw,
    run_all_counterexamples,
)


class TestCalibrationV2(unittest.TestCase):
    def setUp(self) -> None:
        self.test_tmp = ROOT_DIR / "tmp" / ("unittest_" + self._testMethodName)
        if self.test_tmp.exists():
            shutil.rmtree(self.test_tmp)
        self.test_tmp.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        if self.test_tmp.exists():
            shutil.rmtree(self.test_tmp)

    def test_ce01_exact_wilson_boundaries_and_invalid_rounds(self) -> None:
        # Null 0.075 exact boundaries
        self.assertEqual(evaluate_null_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_null_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(174, 2000)["verdict"], "FAIL")

        # Power 0.800 exact boundaries
        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")

        # Missing / extra / negative / bool rounds -> INVALID
        self.assertEqual(evaluate_power_gate_2000(1700, 1999)["verdict"], "INVALID")
        self.assertEqual(evaluate_null_gate_2000(100, 2001)["verdict"], "INVALID")
        self.assertEqual(evaluate_null_gate_2000(-1, 2000)["verdict"], "INVALID")
        self.assertEqual(evaluate_power_gate_2000(2001, 2000)["verdict"], "INVALID")

        # Exact Wilson CI mathematical verification
        lo126, hi126 = wilson_ci_95(126, 2000, WILSON_Z_95)
        lo127, hi127 = wilson_ci_95(127, 2000, WILSON_Z_95)
        self.assertLessEqual(hi126, 0.075)
        self.assertGreater(hi127, 0.075)
        lo173, _ = wilson_ci_95(173, 2000, WILSON_Z_95)
        lo174, _ = wilson_ci_95(174, 2000, WILSON_Z_95)
        self.assertLessEqual(lo173, 0.075)
        self.assertGreater(lo174, 0.075)

    def test_ce02_seed_derivation_disjoint_and_collision_blocking(self) -> None:
        s1 = derive_seed("C", "E", "R", "search", 0, 0, "c0")
        s2 = derive_seed("C", "E", "R", "confirm", 0, 0, "c0")
        s3 = derive_seed("C", "E", "R", "formal", 0, 0, "c0")
        self.assertEqual(len({s1, s2, s3}), 3)
        self.assertEqual(s1, derive_seed("C", "E", "R", "search", 0, 0, "c0"))

        reg = SeedRegistry(forbidden_historical_seeds=(999999,))
        reg.register("search", s1)
        with self.assertRaises(SeedCollisionError):
            reg.register("confirm", s1)
        with self.assertRaises(SeedCollisionError):
            reg.register("formal", s1)
        with self.assertRaises(SeedCollisionError):
            reg.register("search", s1)
        with self.assertRaises(SeedCollisionError):
            reg.register("formal", 999999)

    def test_ce03_persistent_formal_lock_blocks_rerun_and_readonly_replay(self) -> None:
        spec = CalibrationSpec(
            card="T_LOCK", env="T_ENV", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="t_lock"
        )
        store = FormalLockStore(self.test_tmp / "locks")
        rec = run_formal_single(
            spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store, SeedRegistry()
        )
        self.assertEqual(rec["verdict"], "PASS")
        with self.assertRaises(FormalLockRerunError):
            run_formal_single(
                spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store, SeedRegistry()
            )
        # Simulated restart with new store instance
        store2 = FormalLockStore(self.test_tmp / "locks")
        with self.assertRaises(FormalLockRerunError):
            run_formal_single(
                spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store2, SeedRegistry()
            )
        rep = store2.verify_formal_replay(rec["lock_key"], rec["inputs_sha256"])
        self.assertTrue(rep["replay_ok"])
        self.assertEqual(rep["draws_executed_during_replay"], 0)

    def test_ce04_best_iteration_retention_and_earliest_tie_break(self) -> None:
        ce = run_all_counterexamples(self.test_tmp / "ce")
        self.assertTrue(ce["CE-04"]["pass"])
        self.assertEqual(ce["CE-04"]["selected_bisection_iter"], 1)
        self.assertEqual(ce["CE-04"]["final_bisection_iter"], 6)
        self.assertTrue(ce["CE-04"]["tie_break_kept_earliest"])

    def test_ce05_precheck_unreachable_invalid_and_precision_ladder(self) -> None:
        # Non-positive target & invalid bounds
        bad_t = CalibrationSpec("C", "E", (0.0,), ((0.0, 1.0),), (1,), "r")
        self.assertEqual(calibrate_scalar(bad_t, make_scalar_tanh_draw())["verdict"], "HOLD")
        bad_b = CalibrationSpec("C", "E", (0.015,), ((2.0, 1.0),), (1,), "r")
        self.assertEqual(calibrate_scalar(bad_b, make_scalar_tanh_draw())["verdict"], "HOLD")
        non_mono = CalibrationSpec("C", "E", (0.015,), ((0.0, 2.0),), (-1,), "r")
        res_nm = calibrate_scalar(non_mono, make_scalar_tanh_draw())
        self.assertEqual(res_nm["verdict"], "HOLD")
        self.assertEqual(res_nm["reason"], "PRECHECK_NON_MONOTONE")

        # Confirm sizing multiple of 256, min 256
        self.assertEqual(size_confirm_rounds(0.001, 0.015), 256)
        self.assertEqual(size_confirm_rounds(0.003, 0.015) % 256, 0)
        self.assertGreaterEqual(size_confirm_rounds(0.003, 0.015), 512)

    def test_ce06_drift_hold_and_never_masks_null_fail(self) -> None:
        gates = evaluate_formal_env_gates("null", 174, 5, 2000)
        drift = evaluate_formal_injection_drift([0.013664], [0.015], enforce_drift=True)
        comb = combine_gate_and_drift_verdict(gates["raw_gate_verdict"], drift)
        self.assertEqual(comb["verdict"], "FAIL")
        self.assertTrue(comb["drift_flagged"])

        # High overshoot 1.035 on passing power gate -> INJECTION_DRIFT_HOLD
        gates_p = evaluate_formal_env_gates("power_delta", 1750, 1500, 2000)
        drift_hi = evaluate_formal_injection_drift([0.015 * 1.035], [0.015], enforce_drift=True)
        comb_hi = combine_gate_and_drift_verdict(gates_p["raw_gate_verdict"], drift_hi)
        self.assertEqual(comb_hi["verdict"], "INJECTION_DRIFT_HOLD")

    def test_ce07_and_ce08_bivariate_joint_vs_unverified(self) -> None:
        # Unknown coherence rejected immediately
        spec_unk = CalibrationSpec(
            card="U", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.0), (0.0, 2.0)),
            monotone_direction=(1, 1), seed_root="u", component_names=("a", "b"),
            joint_mode=True, coherence_certified=False,
        )
        self.assertEqual(calibrate_joint_bivariate(spec_unk, make_coherent_bivariate_draw())["verdict"], "HOLD_JOINT_UNVERIFIED")

        # Marginal pair cannot masquerade as joint
        marg = evaluate_marginal_only_submission({"verdict": "PASS"}, {"verdict": "PASS"})
        self.assertEqual(marg["verdict"], "HOLD_JOINT_UNVERIFIED")

        # Fixed 2.5:1 ratio rejected
        spec_fix = CalibrationSpec(
            card="F", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.5), (0.0, 2.5)),
            monotone_direction=(1, 1), seed_root="f", component_names=("a", "b"),
            joint_mode=True, coherence_certified=True,
        )
        self.assertEqual(calibrate_joint_bivariate(spec_fix, make_fixed_ratio_bivariate_draw(2.5))["verdict"], "HOLD_JOINT_UNVERIFIED")

        # Coherent invertible 2-param fixture passes
        spec_ok = CalibrationSpec(
            card="J", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.5), (0.0, 2.5)),
            monotone_direction=(1, 1), seed_root="j", component_names=("a", "b"),
            joint_mode=True, coherence_certified=True,
        )
        reg = SeedRegistry()
        cal = calibrate_joint_bivariate(spec_ok, make_coherent_bivariate_draw(), registry=reg)
        self.assertEqual(cal["verdict"], "READY_FOR_FORMAL")
        self.assertLessEqual(cal["confirm"]["max_abs_rel_err"], 0.020)
        self.assertLessEqual(cal["confirm"]["max_rel_se"], 0.010)

    def test_ce09_exact_injection_low_power_still_fails(self) -> None:
        spec = CalibrationSpec("C9", "E9", (0.015,), ((0.0, 2.0),), (1,), "r9")
        cnt = {"i": 0}

        def _draw(p, s):
            i = cnt["i"]
            cnt["i"] = i + 1
            return (0.015,), (i < 1552), False

        rec = run_formal_single(spec, "power_delta", (0.5,), _draw, FormalLockStore(self.test_tmp / "ce09"), SeedRegistry())
        self.assertEqual(rec["verdict"], "FAIL")
        self.assertTrue(rec["injection_drift"]["drift_ok"])

    def test_all_9_counterexample_groups_pass(self) -> None:
        all_ce = run_all_counterexamples(self.test_tmp / "all_ce")
        self.assertEqual(len(all_ce), 9)
        for cid, row in all_ce.items():
            self.assertTrue(row["pass"], msg="Failed counterexample %s: %s" % (cid, row))

    def test_audit_hook_sentinels(self) -> None:
        guard = SandboxAuditGuard(
            repo_root=ROOT_DIR,
            writable_root=self.test_tmp,
            allowed_read_files=(),
            allowed_read_dirs=(ROOT_DIR,),
            deny_subprocess=True,
            deny_network=True,
        )
        guard.install()
        try:
            res = guard.run_sentinel_probes()
            self.assertEqual(len(res), 8)
            for item in res:
                self.assertTrue(item["pass"], msg="Sentinel failed: %s" % item)
            summ = guard.build_public_summary()
            self.assertEqual(summ["denied_unexpected_total"], 0)
            self.assertEqual(summ["sentinel_probes_passed"], 8)
        finally:
            guard.deactivate()


if __name__ == "__main__":
    unittest.main()
