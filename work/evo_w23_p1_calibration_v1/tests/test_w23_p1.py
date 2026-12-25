"""Pure Python 3.9+ stdlib unit tests for LC5-EVO-D1.2.1 / W23-P1.

Runs cleanly on `/usr/bin/python3 -I -B -m unittest discover -s tests -v` with ZERO third-party packages.
"""

from __future__ import annotations

import hashlib
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

_PKG_ROOT = str(Path(__file__).resolve().parents[1])
if _PKG_ROOT not in sys.path:
    sys.path.insert(0, _PKG_ROOT)

from src.binding import (
    ALL_22_SLOTS,
    ANTIGRAVITY_SHA256,
    CAL_V2_SHA256,
    CLOSE_SHA256,
    FROZEN_POOLS_DECLARATION,
    M_PREREGISTERED,
    SURVIVING_CARDS,
)
from src.calibration_v2 import (
    FORMAL_DRIFT_TOL,
    FORMAL_N,
    AuthorizedFormalRunManifest,
    CalibrationSpec,
    ConfirmReuseError,
    FormalLockRerunError,
    FormalLockStore,
    FormalManifestError,
    SeedCollisionError,
    SeedRegistry,
    _receipt_digest,
    calibrate_scalar,
    combine_gate_and_drift_verdict,
    compute_slot_key,
    derive_seed,
    evaluate_formal_env_gates,
    evaluate_formal_injection_drift,
    evaluate_null_gate_2000,
    evaluate_power_gate_2000,
    run_formal_single,
)
from src.canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_dumps,
    canonical_loads,
    format_canonical_float,
)
from src.dgp_spec import (
    annual_drift_n4,
    build_frozen_formal_manifest,
    build_v3a_buckets_and_base_labels,
    compute_pool_verdict,
    evaluate_v3a_hard_gate,
    permute_v3a_once_stdlib,
)
from src.exact_math import (
    exact_mean_sd,
    exact_median,
    std_normal_cdf,
    std_normal_ppf,
    student_t_ppf,
    student_t_sf,
)
from src.features_p0 import (
    M0_DIM,
    M1_DIM,
    M1_ORDERED_EXTRA_DIM,
    M1_UNORDERED_DIM,
    RAW_DIM,
)
from src.guard import SandboxAuditGuard, SandboxViolationError
from src.logreg_g1_stdlib import (
    apply_feature_standardizer,
    compute_three_scheme_cluster_inference,
    compute_wave_weights,
    expand_raw_to_m1,
    fit_l2_logistic_irls_stdlib,
    fit_v1_weighted_standardizer,
    fit_weighted_feature_standardizer,
    predict_proba_stdlib,
    run_mini_g1_pipeline_stdlib,
    weighted_delong_auc_and_influence,
    weighted_delong_bruteforce,
)
from src.package_bundle import is_whitelisted_public_relpath, scan_public_bytes
from src.prereg_slots import build_preregistered_m_block
from src.seed_audit import collect_historical_forbidden_seeds, run_full_22slot_seed_audit


class TestW23P1PureStdlib(unittest.TestCase):
    def test_01_verbatim_contracts_and_calibration_v2_sha256(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for rel, exp in (
            ("contract/D1_2_1_CLOSE.md", CLOSE_SHA256),
            ("contract/D1_2_1_ANTIGRAVITY.md", ANTIGRAVITY_SHA256),
            ("src/calibration_v2.py", CAL_V2_SHA256),
        ):
            sha = hashlib.sha256((root / rel).read_bytes()).hexdigest()
            self.assertEqual(sha, exp, f"Hash mismatch for {rel}")

    def test_02_canonical_json_half_even_and_strictness(self) -> None:
        self.assertEqual(format_canonical_float(-0.0), "0.000000000000")
        self.assertEqual(format_canonical_float(-1e-18), "0.000000000000")
        self.assertEqual(format_canonical_float(0.01), "0.010000000000")
        raw = canonical_bytes({"b": 1, "a": [True, 0.5, None]})
        obj = assert_canonical_json_bytes(raw)
        self.assertEqual(obj["b"], 1)
        with self.assertRaises(CanonicalError):
            canonical_loads('{"a": NaN}')
        with self.assertRaises(CanonicalError):
            canonical_loads('{"a": 1, "a": 2}')
        with self.assertRaises(CanonicalError):
            assert_canonical_json_bytes(b'{"a": 1}\n')

    def test_03_exact_math_normal_and_student_t(self) -> None:
        for p in (0.001, 0.05, 0.5, 0.8, 0.95, 1.0 - 0.05 / 15.0):
            z = std_normal_ppf(p)
            self.assertAlmostEqual(std_normal_cdf(z), p, places=12)
        # Known exact Student-t values: df=1 (Cauchy) t=1 -> sf=0.25; df=2 t=sqrt(2) -> sf=(1 - sqrt(2/4))/2 = (1 - 1/sqrt(2))/2
        self.assertAlmostEqual(student_t_sf(1.0, 1.0), 0.25, places=13)
        self.assertAlmostEqual(student_t_sf(0.0, 48.0), 0.5, places=13)
        self.assertAlmostEqual(student_t_sf(math.sqrt(2.0), 2.0), 0.5 * (1.0 - 1.0 / math.sqrt(2.0)), places=13)
        for df in (5.0, 48.0, 475.0, 2786.0):
            q = 1.0 - 0.05 / 15.0
            t_q = student_t_ppf(q, df)
            self.assertAlmostEqual(1.0 - student_t_sf(t_q, df), q, places=11)

    def test_04_wilson_8_boundaries_and_missing_rounds(self) -> None:
        self.assertEqual(evaluate_null_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_null_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_null_gate_2000(174, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_null_gate_2000(50, 1999)["verdict"], "INVALID")
        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_power_gate_2000(1636, 1999)["verdict"], "INVALID")

    def test_05_feature_dimensions_and_prereg_slots_m15(self) -> None:
        self.assertEqual((RAW_DIM, M0_DIM, M1_UNORDERED_DIM, M1_DIM, M1_ORDERED_EXTRA_DIM), (68, 13, 44, 71, 27))
        m_blk = build_preregistered_m_block()
        self.assertEqual(m_blk["m_preregistered"], M_PREREGISTERED)
        self.assertEqual(m_blk["total_slots_enumerated"], 15)
        self.assertEqual(m_blk["active_w23_p1_slot_ids"], ["W_SLOT_06", "W_SLOT_07"])
        for pname, fp in FROZEN_POOLS_DECLARATION.items():
            self.assertEqual(fp["status"], "HOLD_CAPACITY_FROZEN", pname)
            self.assertFalse(fp["promotable"], pname)
            self.assertFalse(fp["merge_or_allowed"], pname)

    def test_06_weighted_delong_exact_parity_with_ties_and_multiwaves(self) -> None:
        rng = random.Random(42)
        y = [rng.randint(0, 1) for _ in range(70)]
        s = [round(rng.gauss(0.0, 1.0), 1) for _ in range(70)]
        wks = [f"wave_{i // 3}" for i in range(70)]
        w = compute_wave_weights(wks)
        a_bf, u_bf = weighted_delong_bruteforce(y, s, w)
        a_fast, u_fast = weighted_delong_auc_and_influence(y, s, w)
        self.assertAlmostEqual(a_bf, a_fast, places=13)
        self.assertAlmostEqual(sum(u_fast), 0.0, places=12)
        for ub, uf in zip(u_bf, u_fast):
            self.assertAlmostEqual(ub, uf, places=13)

    def test_07_scale_invariance_and_irls_convergence(self) -> None:
        rng = random.Random(99)
        raw_fit = []
        for _ in range(80):
            row = [rng.gauss(0.0, 1.0) for _ in range(68)]
            row[1] = 1.0
            row[3] = 1.0
            raw_fit.append(row)
        raw_eval = []
        for _ in range(30):
            row = [rng.gauss(0.0, 1.0) for _ in range(68)]
            row[1] = 1.0
            row[3] = 1.0
            raw_eval.append(row)
        w = [1.0] * 80
        # Scale all continuous cols by 3.5 (P2_neg_ctrl check)
        raw_fit_s = [[v if j in (1, 3) else v * 3.5 for j, v in enumerate(r)] for r in raw_fit]
        raw_eval_s = [[v if j in (1, 3) else v * 3.5 for j, v in enumerate(r)] for r in raw_eval]

        v1_a = fit_v1_weighted_standardizer(raw_fit, w)
        x_a_fit = expand_raw_to_m1(raw_fit, v1_a)
        x_a_eval = expand_raw_to_m1(raw_eval, v1_a)
        ma, sa, ca = fit_weighted_feature_standardizer(x_a_fit, w)
        z_a_eval = apply_feature_standardizer(x_a_eval, ma, sa, ca)

        v1_b = fit_v1_weighted_standardizer(raw_fit_s, w)
        x_b_fit = expand_raw_to_m1(raw_fit_s, v1_b)
        x_b_eval = expand_raw_to_m1(raw_eval_s, v1_b)
        mb, sb, cb = fit_weighted_feature_standardizer(x_b_fit, w)
        z_b_eval = apply_feature_standardizer(x_b_eval, mb, sb, cb)

        max_diff = max(abs(a - b) for ra, rb in zip(z_a_eval, z_b_eval) for a, b in zip(ra, rb))
        self.assertLess(max_diff, 1e-11)

        y = [1 if (0.5 * r[0] - 0.4 * r[2] + rng.gauss(0, 1)) > 0 else 0 for r in raw_fit]
        z_fit = [r[:13] for r in apply_feature_standardizer(x_a_fit, ma, sa, ca)]
        th, conv, iters = fit_l2_logistic_irls_stdlib(z_fit, y, w, 0.1)
        self.assertTrue(conv)
        self.assertLessEqual(iters, 20)
        preds = predict_proba_stdlib([r[:13] for r in z_a_eval], th)
        self.assertTrue(all(0.0 < p < 1.0 for p in preds))

    def test_08_v3a_whole_wave_permutation_and_hard_bias_gate(self) -> None:
        eids = [f"e_{i}" for i in range(40)]
        yrs = [2020] * 20 + [2021] * 20
        wks = [f"w20_{i // 2}" for i in range(20)] + [f"w21_{i // 2}" for i in range(20)]
        plan = build_v3a_buckets_and_base_labels(eids, yrs, wks)
        self.assertEqual(plan["singleton_bucket_count"], 0)
        self.assertAlmostEqual(plan["exchangeable_weight_share"], 1.0)
        y_perm, meta = permute_v3a_once_stdlib(plan, 123456)
        self.assertEqual(meta["cross_year_donor_count"], 0)
        self.assertGreater(meta["swap_rate"], 0.5)
        # Verify whole-wave label integrity (every 2-bar wave has uniform label)
        for i in range(0, 40, 2):
            self.assertEqual(y_perm[i], y_perm[i + 1])
        # Hard bias gate checks
        self.assertEqual(evaluate_v3a_hard_gate("PASS", 0.001, -0.001, 1.0, 0)["verdict"], "PASS")
        self.assertEqual(evaluate_v3a_hard_gate("PASS", 0.0031, 0.000, 1.0, 0)["verdict"], "FAIL")
        self.assertEqual(evaluate_v3a_hard_gate("PASS", 0.000, -0.0031, 1.0, 0)["verdict"], "FAIL")
        self.assertEqual(evaluate_v3a_hard_gate("PASS", 0.000, 0.000, 0.79, 0)["verdict"], "HOLD")
        self.assertEqual(evaluate_v3a_hard_gate("PASS", 0.000, 0.000, 1.0, 1)["verdict"], "INVALID")

    def test_09_formal_manifest_bound_none_and_lock_store_4way_replay(self) -> None:
        m = build_frozen_formal_manifest()
        self.assertIsNone(m.bound_lock_dir)
        self.assertEqual(len(m.approved_slots), 22)
        msha = m.canonical_sha256()
        with tempfile.TemporaryDirectory() as td:
            ldir = Path(td) / "private_local" / "formal_locks"
            store = FormalLockStore(lock_dir=ldir, manifest=m, expected_manifest_sha256=msha)
            spec = CalibrationSpec(
                card="W23_ARC_G1",
                env="N0",
                target_vec=(0.010,),
                bounds=((0.0, 2.0),),
                monotone_direction=(1,),
                seed_root="W23_ARC_G1_20261220",
            )
            reg = SeedRegistry()
            rec = run_formal_single(
                spec, "null", (0.0,), lambda p, s: ((0.0,), False, False), store, reg, n_rounds=FORMAL_N, enforce_injection_drift=False
            )
            self.assertEqual(rec["verdict"], "PASS")
            self.assertEqual(_receipt_digest(rec), rec["receipt_sha256"])
            rep = store.verify_formal_replay(
                card="W23_ARC_G1",
                env="N0",
                lock_key=rec["lock_key"],
                expected_inputs_sha256=rec["inputs_sha256"],
                expected_locked_param=rec["locked_param"],
                expected_target_vec=rec["target_vec"],
                expected_formal_n=FORMAL_N,
                expected_manifest_sha256=msha,
            )
            self.assertTrue(rep["replay_ok"])
            self.assertEqual(rep["draws_executed_during_replay"], 0)
            # Second run on same (card, env) must raise FormalLockRerunError
            with self.assertRaises(FormalLockRerunError):
                run_formal_single(
                    spec, "null", (0.0,), lambda p, s: ((0.0,), False, False), store, SeedRegistry(), n_rounds=FORMAL_N, enforce_injection_drift=False
                )
            # Unregistered slot must fail-closed
            bad_spec = CalibrationSpec(
                card="W23_SBEND_FROZEN",
                env="N0",
                target_vec=(0.010,),
                bounds=((0.0, 2.0),),
                monotone_direction=(1,),
                seed_root="BAD",
            )
            with self.assertRaises(FormalManifestError):
                run_formal_single(
                    bad_spec, "null", (0.0,), lambda p, s: ((0.0,), False, False), store, SeedRegistry(), n_rounds=FORMAL_N, enforce_injection_drift=False
                )

    def test_10_drift_never_masks_fail_and_pool_verdict_precedence(self) -> None:
        drift_bad = evaluate_formal_injection_drift([0.013664], [0.015], tol=FORMAL_DRIFT_TOL, enforce_drift=True)
        self.assertFalse(drift_bad["drift_ok"])
        self.assertEqual(combine_gate_and_drift_verdict("PASS", drift_bad)["verdict"], "INJECTION_DRIFT_HOLD")
        self.assertEqual(combine_gate_and_drift_verdict("FAIL", drift_bad)["verdict"], "FAIL")
        self.assertEqual(combine_gate_and_drift_verdict("INVALID", drift_bad)["verdict"], "INVALID")

        all_pass = {e: "PASS" for _, e in ALL_22_SLOTS[:11]}
        self.assertEqual(compute_pool_verdict(all_pass)["verdict"], "CALIBRATION_PASS")
        with_hold = dict(all_pass, P1_delta="HOLD")
        self.assertEqual(compute_pool_verdict(with_hold)["verdict"], "CALIBRATION_HOLD")
        with_drift = dict(all_pass, P1_delta="INJECTION_DRIFT_HOLD")
        self.assertEqual(compute_pool_verdict(with_drift)["verdict"], "CALIBRATION_INJECTION_DRIFT_HOLD")
        with_both = dict(all_pass, P1_delta="HOLD", P1_2delta="FAIL")
        self.assertEqual(compute_pool_verdict(with_both)["verdict"], "CALIBRATION_FAIL")

    def test_11_22slot_seed_disjointness_and_collision_detection(self) -> None:
        plans = {f"{c}:{e}": {"search_iter_draw_counts": [(0, 16)], "confirm_n": 16, "formal_n": 32} for c, e in ALL_22_SLOTS}
        aud = run_full_22slot_seed_audit(plans)
        self.assertTrue(aud["all_disjoint_passed"])
        self.assertEqual(aud["total_collisions"], 0)
        self.assertEqual(aud["slots_audited"], 22)

        reg = SeedRegistry(collect_historical_forbidden_seeds())
        s0 = derive_seed("W23_ARC_G1", "P1_delta", "W23_ARC_G1_20261220", "search", 0, 0, "effect")
        reg.register("search", s0)
        with self.assertRaises(SeedCollisionError):
            reg.register("confirm", s0)

    def test_12_guard_offline_mode_and_whitelist_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            g = SandboxAuditGuard(sandbox_root=Path(td), local=False, block_private_in_sandbox=True)
            self.assertIsNone(g.repo)
            with g.activate("unit_test"):
                sent = g.run_sentinel_probes()
                self.assertTrue(sent["all_passed"])
                self.assertGreaterEqual(sent["probes_total"], 14)
                self.assertEqual(g.snapshot_audit()["unexpected_denial_count"], 0)
        self.assertTrue(is_whitelisted_public_relpath("evidence/summary.json"))
        self.assertFalse(is_whitelisted_public_relpath("private_local/events.jsonl.gz"))
        self.assertFalse(is_whitelisted_public_relpath("PROTOCOL.json"))
        self.assertFalse(is_whitelisted_public_relpath("data/bars.parquet"))
        bad_host = ("path=/" + "Users" + "/alice/foo").encode("utf-8")
        bad_cred = ("api_" + "key" + "=abcdef123456").encode("utf-8")
        with self.assertRaises(ValueError):
            scan_public_bytes(bad_host, "test.txt")
        with self.assertRaises(ValueError):
            scan_public_bytes(bad_cred, "test.txt")

    def test_13_verifier_hardening_regression_guards(self) -> None:
        import verify as vmod

        # Recursive forbidden real-outcome key scan
        with self.assertRaises(vmod.VerifyFailure) as ctx1:
            vmod._scan_forbidden_real_outcome_keys({"cards": {"W23_ARC_G1": {"real_auc": 0.61}}}, "evidence/summary.json")
        self.assertEqual(ctx1.exception.code, "FORBIDDEN_REAL_OUTCOME_KEY_DETECTED")

        with self.assertRaises(vmod.VerifyFailure) as ctx2:
            vmod._scan_forbidden_real_outcome_keys({"raw_parquet_reads": 1}, "evidence/audit.json")
        self.assertEqual(ctx2.exception.code, "FORBIDDEN_REAL_OUTCOME_KEY_DETECTED")

        # Strict checks.json item-level validation
        with self.assertRaises(vmod.VerifyFailure) as ctx3:
            vmod._verify_checks(
                {
                    "schema_version": "W23_P1_CHECKS_V1",
                    "card_id": "W23-P1",
                    "all_checks_passed": True,
                    "checks_passed": 1,
                    "checks_total": 1,
                    "checks": [{"check_id": "X", "category": "test", "passed": False, "detail": "bad"}],
                }
            )
        self.assertEqual(ctx3.exception.code, "LOCAL_CHECK_ITEM_FAILED")

        # Precision stats internal consistency (EXT-06a2 regression)
        with self.assertRaises(vmod.VerifyFailure) as ctx4:
            vmod._verify_precision_stats_dict(
                {
                    "n": 256,
                    "finite": True,
                    "mean": 0.010,
                    "sample_sd": 0.0016,
                    "se": 0.0001,
                    "rel_se": 0.015,
                    "ratio": 1.0,
                    "abs_rel_err": 0.0,
                },
                0.010,
                "unit_confirm",
            )
        self.assertEqual(ctx4.exception.code, "PRECISION_STATS_REL_SE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
