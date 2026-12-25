"""Pure Python 3.9.6 stdlib unittest suite for LC5-EVO-D1.2.1 / CAL-REV1-R2."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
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
    canonicalize_for_receipt_hash,
    WILSON_Z_95,
    AuthorizedFormalRunManifest,
    CalibrationSpec,
    FormalLockRerunError,
    FormalLockStore,
    FormalManifestError,
    SeedCollisionError,
    SeedRegistry,
    calibrate_joint_bivariate,
    calibrate_scalar,
    combine_gate_and_drift_verdict,
    compute_slot_key,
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
    make_fixed_ratio_bivariate_draw,
    make_scalar_formal_draw,
    make_scalar_tanh_draw,
    run_all_counterexamples,
)


def _load_verify_mod():
    vpath = ROOT_DIR / "verify.py"
    spec = importlib.util.spec_from_file_location("_test_verify_mod", str(vpath))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestCalibrationV2(unittest.TestCase):
    def setUp(self) -> None:
        self.test_tmp = ROOT_DIR / "tmp" / ("unittest_" + self._testMethodName)
        if self.test_tmp.exists():
            shutil.rmtree(self.test_tmp)
        self.test_tmp.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        if self.test_tmp.exists():
            shutil.rmtree(self.test_tmp)

    def _make_test_store(self, sub: str, slots):
        lock_dir = self.test_tmp / sub
        man = AuthorizedFormalRunManifest.create(
            manifest_id="ut_" + sub,
            lock_dir_relpath=sub,
            approved_slots=slots,
        )
        msha = man.canonical_sha256()
        return FormalLockStore(lock_dir, man, msha), man, msha

    def test_ce01_exact_wilson_boundaries_and_invalid_rounds(self) -> None:
        self.assertEqual(evaluate_null_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_null_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(174, 2000)["verdict"], "FAIL")

        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")

        self.assertEqual(evaluate_power_gate_2000(1700, 1999)["verdict"], "INVALID")
        self.assertEqual(evaluate_null_gate_2000(100, 2001)["verdict"], "INVALID")
        self.assertEqual(evaluate_null_gate_2000(-1, 2000)["verdict"], "INVALID")
        self.assertEqual(evaluate_power_gate_2000(2001, 2000)["verdict"], "INVALID")

        _, hi126 = wilson_ci_95(126, 2000, WILSON_Z_95)
        _, hi127 = wilson_ci_95(127, 2000, WILSON_Z_95)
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

    def test_ce03_persistent_formal_lock_blocks_rerun_and_4way_replay(self) -> None:
        spec = CalibrationSpec(
            card="T_LOCK", env="T_ENV", target_vec=(0.015,), bounds=((0.0, 2.0),), monotone_direction=(1,), seed_root="t_lock"
        )
        store, man, msha = self._make_test_store("locks", [("T_LOCK", "T_ENV")])
        rec = run_formal_single(
            spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store, SeedRegistry()
        )
        self.assertEqual(rec["verdict"], "PASS")
        with self.assertRaises(FormalLockRerunError):
            run_formal_single(
                spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store, SeedRegistry()
            )
        store2 = FormalLockStore(self.test_tmp / "locks", man, msha)
        with self.assertRaises(FormalLockRerunError):
            run_formal_single(
                spec, "power_delta", (0.50,), make_scalar_formal_draw(0.030, 1.10, 0.0020, p_nom=0.89), store2, SeedRegistry()
            )
        rep = store2.verify_formal_replay(
            card="T_LOCK",
            env="T_ENV",
            lock_key=rec["lock_key"],
            expected_inputs_sha256=rec["inputs_sha256"],
            expected_locked_param=(0.50,),
            expected_target_vec=(0.015,),
            expected_formal_n=FORMAL_N,
            expected_manifest_sha256=msha,
            external_summary_binding={
                "manifest_sha256": msha,
                "slot_key": rec["slot_key"],
                "lock_key": rec["lock_key"],
                "inputs_sha256": rec["inputs_sha256"],
                "receipt_sha256": rec["receipt_sha256"],
                "formal_verdict": rec["verdict"],
                "formal_n_rounds": FORMAL_N,
            },
        )
        self.assertTrue(rep["replay_ok"])
        self.assertTrue(rep["four_way_binding_verified"])
        self.assertEqual(rep["draws_executed_during_replay"], 0)

    def test_ce05_precheck_unreachable_invalid_and_precision_ladder(self) -> None:
        bad_t = CalibrationSpec("C", "E", (0.0,), ((0.0, 1.0),), (1,), "r")
        self.assertEqual(calibrate_scalar(bad_t, make_scalar_tanh_draw())["verdict"], "HOLD")
        bad_b = CalibrationSpec("C", "E", (0.015,), ((2.0, 1.0),), (1,), "r")
        self.assertEqual(calibrate_scalar(bad_b, make_scalar_tanh_draw())["verdict"], "HOLD")
        non_mono = CalibrationSpec("C", "E", (0.015,), ((0.0, 2.0),), (-1,), "r")
        res_nm = calibrate_scalar(non_mono, make_scalar_tanh_draw())
        self.assertEqual(res_nm["verdict"], "HOLD")
        self.assertEqual(res_nm["reason"], "PRECHECK_NON_MONOTONE")

        self.assertEqual(size_confirm_rounds(0.001, 0.015), 256)
        self.assertEqual(size_confirm_rounds(0.003, 0.015) % 256, 0)
        self.assertGreaterEqual(size_confirm_rounds(0.003, 0.015), 512)

    def test_ce06_drift_hold_and_never_masks_null_fail(self) -> None:
        gates = evaluate_formal_env_gates("null", 174, 5, 2000)
        drift = evaluate_formal_injection_drift([0.013664], [0.015], enforce_drift=True)
        comb = combine_gate_and_drift_verdict(gates["raw_gate_verdict"], drift)
        self.assertEqual(comb["verdict"], "FAIL")
        self.assertTrue(comb["drift_flagged"])

        gates_p = evaluate_formal_env_gates("power_delta", 1750, 1500, 2000)
        drift_hi = evaluate_formal_injection_drift([0.015 * 1.035], [0.015], enforce_drift=True)
        comb_hi = combine_gate_and_drift_verdict(gates_p["raw_gate_verdict"], drift_hi)
        self.assertEqual(comb_hi["verdict"], "INJECTION_DRIFT_HOLD")

    def test_ce07_and_ce08_bivariate_joint_vs_unverified(self) -> None:
        spec_unk = CalibrationSpec(
            card="U", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.0), (0.0, 2.0)),
            monotone_direction=(1, 1), seed_root="u", component_names=("a", "b"),
            joint_mode=True, coherence_certified=False,
        )
        self.assertEqual(calibrate_joint_bivariate(spec_unk, make_coherent_bivariate_draw())["verdict"], "HOLD_JOINT_UNVERIFIED")
        marg = evaluate_marginal_only_submission({"verdict": "PASS"}, {"verdict": "PASS"})
        self.assertEqual(marg["verdict"], "HOLD_JOINT_UNVERIFIED")

        spec_fix = CalibrationSpec(
            card="F", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.5), (0.0, 2.5)),
            monotone_direction=(1, 1), seed_root="f", component_names=("a", "b"),
            joint_mode=True, coherence_certified=True,
        )
        self.assertEqual(calibrate_joint_bivariate(spec_fix, make_fixed_ratio_bivariate_draw(2.5))["verdict"], "HOLD_JOINT_UNVERIFIED")

        spec_ok = CalibrationSpec(
            card="J", env="E", target_vec=(0.020, 0.020), bounds=((0.0, 2.5), (0.0, 2.5)),
            monotone_direction=(1, 1), seed_root="j", component_names=("a", "b"),
            joint_mode=True, coherence_certified=True,
        )
        cal = calibrate_joint_bivariate(spec_ok, make_coherent_bivariate_draw(), registry=SeedRegistry())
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

        store, _, _ = self._make_test_store("ce09", [("C9", "E9")])
        rec = run_formal_single(spec, "power_delta", (0.5,), _draw, store, SeedRegistry())
        self.assertEqual(rec["verdict"], "FAIL")
        self.assertTrue(rec["injection_drift"]["drift_ok"])

    # --- BLK-CAL-CLOUD-01 Dedicated Unit Tests ---
    def test_blk01_semantic_equal_and_ast_whitelist(self) -> None:
        vmod = _load_verify_mod()
        eq = vmod.semantic_equal
        self.assertTrue(eq({"x": 0.005741208482348825}, {"x": 0.005741208482348603}, float_tol=1e-12))
        self.assertFalse(eq({"x": 0.005741208482348825}, {"x": 0.005741208482348825 + 2e-12}, float_tol=1e-12))
        self.assertFalse(eq({"k": 1751}, {"k": 1752}, float_tol=1e-12))
        self.assertFalse(eq({"flag": True}, {"flag": 1}, float_tol=1e-12))
        self.assertFalse(eq({"flag": False}, {"flag": 0}, float_tol=1e-12))
        self.assertFalse(eq({"v": "PASS"}, {"v": "HOLD"}, float_tol=1e-12))
        self.assertFalse(eq({"x": float("nan")}, {"x": float("nan")}, float_tol=1e-12))
        self.assertFalse(eq({"x": float("inf")}, {"x": float("inf")}, float_tol=1e-12))
        self.assertFalse(eq({"x": [1, 2]}, {"x": [1, 2, 3]}, float_tol=1e-12))
        self.assertFalse(eq({"a": 1}, {"a": 1, "b": 2}, float_tol=1e-12))

        # AST whitelist rejects arbitrary non-stdlib packages even outside old blacklist
        bad_py = self.test_tmp / "bad_import.py"
        bad_py.write_text("import yaml\n", encoding="utf-8")
        errs = vmod._check_ast_pure_stdlib(bad_py, "bad_import.py")
        self.assertTrue(len(errs) > 0)

    # --- BLK-CAL-CLOUD-02 Dedicated Unit Tests (Non-Disk /tmp + /private/tmp Fixtures) ---
    def test_blk02_tmp_sentinel_priority_non_disk_fixtures(self) -> None:
        for sim_root in ("/tmp/sim_repo", "/private/tmp/sim_repo"):
            g = SandboxAuditGuard(
                repo_root=pathlib.Path(sim_root),
                writable_root=pathlib.Path(sim_root + "/work/sandbox"),
            )
            with self.assertRaises(AuditPolicyViolation) as cm1:
                g.check_path_access(sim_root + "/runs/evolution_ledger.jsonl", is_write=True)
            self.assertEqual(cm1.exception.code, "WRITE_OUTSIDE_SANDBOX")

            with self.assertRaises(AuditPolicyViolation) as cm2:
                g.check_path_access("/tmp/outside_unrelated_probe.txt", is_write=True)
            self.assertEqual(cm2.exception.code, "HOST_TMP_BLOCKED")

            with self.assertRaises(AuditPolicyViolation) as cm3:
                g.check_path_access(sim_root + "/work/sandbox/../runs/evolution_ledger.jsonl", is_write=True)
            self.assertEqual(cm3.exception.code, "PATH_TRAVERSAL_BLOCKED")

        # Real on-disk symlink escape strictly inside self.test_tmp (NEVER host /tmp)
        target_f = self.test_tmp / "real_file.txt"
        target_f.write_text("ok\n", encoding="utf-8")
        sym_f = self.test_tmp / "sym_escape.txt"
        os.symlink(str(target_f), str(sym_f))
        try:
            g_real = SandboxAuditGuard(repo_root=ROOT_DIR, writable_root=self.test_tmp)
            with self.assertRaises(AuditPolicyViolation) as cm4:
                g_real.check_path_access(str(sym_f), is_write=True)
            self.assertEqual(cm4.exception.code, "SYMLINK_BLOCKED")
        finally:
            if sym_f.is_symlink():
                sym_f.unlink()

    # --- BLK-CAL-CLOUD-03 & BLK-CAL-CODEX-04 Dedicated Unit Tests ---
    def test_blk03_and_blk04_manifest_pinning_corrupt_lock_and_external_summary(self) -> None:
        # Pinning bound_lock_dir blocks switching even to a directory with the same basename
        d1 = self.test_tmp / "a" / "pinned_locks"
        d2 = self.test_tmp / "b" / "pinned_locks"
        man = AuthorizedFormalRunManifest.create(
            manifest_id="pinned_man",
            lock_dir_relpath="pinned_locks",
            approved_slots=[("CARD_P", "ENV_P")],
            bound_lock_dir=d1,
        )
        msha = man.canonical_sha256()
        with self.assertRaises(FormalManifestError):
            FormalLockStore(d2, man, msha)

        # Corrupt / truncated slot lock file fails closed (never auto-deleted or resampled)
        store = FormalLockStore(d1, man, msha)
        d1.mkdir(parents=True, exist_ok=True)
        skey, _ = compute_slot_key("CARD_P", "ENV_P")
        (d1 / ("%s.slot.lock.json" % skey)).write_text("{corrupt_truncated", encoding="utf-8")
        spec = CalibrationSpec("CARD_P", "ENV_P", (0.015,), ((0.0, 2.0),), (1,), "r_corrupt")
        with self.assertRaises(FormalLockRerunError):
            run_formal_single(spec, "power_delta", (0.5,), make_scalar_formal_draw(), store, SeedRegistry())
        self.assertTrue((d1 / ("%s.slot.lock.json" % skey)).exists())

        # External summary mismatch fails verify_formal_replay
        st_ok, _, msha_ok = self._make_test_store("ext_sum", [("CARD_E", "ENV_E")])
        sp_e = CalibrationSpec("CARD_E", "ENV_E", (0.015,), ((0.0, 2.0),), (1,), "r_e")
        rec_e = run_formal_single(sp_e, "power_delta", (0.5,), make_scalar_formal_draw(p_nom=0.89), st_ok, SeedRegistry())
        bad_rep = st_ok.verify_formal_replay(
            card="CARD_E",
            env="ENV_E",
            lock_key=rec_e["lock_key"],
            expected_inputs_sha256=rec_e["inputs_sha256"],
            expected_locked_param=(0.5,),
            expected_target_vec=(0.015,),
            expected_formal_n=FORMAL_N,
            expected_manifest_sha256=msha_ok,
            external_summary_binding={
                "manifest_sha256": msha_ok,
                "slot_key": rec_e["slot_key"],
                "lock_key": rec_e["lock_key"],
                "inputs_sha256": rec_e["inputs_sha256"],
                "receipt_sha256": "0" * 64,
            },
        )
        self.assertFalse(bad_rep["replay_ok"])
        self.assertIn("EXTERNAL_SUMMARY_MISMATCH", bad_rep["reason"])

    def test_receipt_hash_view(self) -> None:
        canon = canonicalize_for_receipt_hash
        self.assertEqual(canon(6.409376234207663e-05), canon(6.409376234207662e-05))
        for x in (-0.0, -1e-16, 1e-16, 0.0):
            self.assertEqual(canon(x), "0.000000000000")
        for x in (float("nan"), float("inf"), -float("inf")):
            with self.assertRaises(ValueError):
                canon({"test": [x]})
        for bad in ({1: 0}, object()):
            with self.assertRaises(TypeError):
                canon(bad)
        self.assertIs(canon(True), True)
        self.assertIs(type(canon(1)), int)
        self.assertEqual(canon({"x": (None, "1", [2, 1])}), {"x": (None, "1", [2, 1])})

    def test_main_null_n0_write_once_ulp(self) -> None:
        hashes = []
        for i, mean in enumerate((6.409376234207663e-05, 6.409376234207662e-05)):
            st, _, _ = self._make_test_store("ulp%d" % i, [("CAL_SYNTH_S1", "SYNTH_G1_N0")])
            body = {"component_mean_effects": [mean], "component_stats": [{"mean": mean}]}
            path, sha = st.write_receipt_once("a" * 64, body)
            self.assertEqual(json.loads(path.read_bytes()), dict(body, receipt_sha256=sha))
            hashes.append(sha)
        self.assertEqual(*hashes)

    def test_all_14_counterexample_groups_pass(self) -> None:
        all_ce = run_all_counterexamples(self.test_tmp / "all_ce")
        self.assertEqual(len(all_ce), 14)
        for label, passed in all_ce["CE-14"]["cases"].items():
            self.assertIs(passed, True, label)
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
