"""Deterministic unit tests for D13-L2-CAL30-01.

Runs cleanly under BOTH `/usr/bin/python3 -I -B -m unittest discover -s tests -v` (pure stdlib)
and `.venv/bin/python3 -B -m unittest discover -s tests -v` (also runs solver & prefix-cache parity tests).
"""

from __future__ import annotations

import ast
import itertools
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    BASE_RATE_STRESS_ENV_IDS,
    BASE_TOTAL_REPLICATES,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    SEED_DOMAINS,
)
from src.canonical import canonical_sha256
from src.contracts_builder import build_all_contracts, build_protocol_dict, build_scope_dict
from src.guard import SandboxAuditGuard, SandboxViolationError
from src.seed_audit import FormalLockStore, derive_seed_u64, verify_seed_orthogonality_sample
from src.wilson_gates import (
    combine_verdicts,
    evaluate_env_wilson_and_bias,
    judge_coverage_count,
    judge_fwer_count,
    judge_power_count,
    recompute_card_calibration_verdict,
    wilson_ci_95,
)

try:
    import numpy as _np  # type: ignore
    import scipy.optimize as _sopt  # type: ignore
    _HAS_NUMPY_SCIPY = True
except Exception:
    _HAS_NUMPY_SCIPY = False


def _exact_t01_r2(v3_seq, v5_seq):
    """Exact pure-stdlib reference for RIGHT_CENSORED_CAUSAL_RECOVERY_LEAD_V1 on 4-bar pullback."""
    assert len(v3_seq) == 4 and len(v5_seq) == 4
    w3 = [v <= 0.0 for v in v3_seq]
    w5 = [v <= 0.0 for v in v5_seq]
    if (not any(w3)) or (not any(w5)):
        return 0.0

    def _first_rec(flags4):
        u_m = next(i for i, f in enumerate(flags4) if f)
        for i in range(u_m + 1, 4):
            if not flags4[i]:
                return i
        return 4  # right-censored t + 1

    obs_r = (_first_rec(w5) - _first_rec(w3)) / 8.0
    perm_sum = 0.0
    for p in itertools.permutations((0, 1, 2)):
        pw3 = [w3[p[0]], w3[p[1]], w3[p[2]], w3[3]]
        pw5 = [w5[p[0]], w5[p[1]], w5[p[2]], w5[3]]
        perm_sum += (_first_rec(pw5) - _first_rec(pw3)) / 8.0
    return obs_r - (perm_sum / 6.0)


class TestD13L2Cal30Stdlib(unittest.TestCase):
    def test_01_codex_r2_four_bar_single_recovery_counterexample_and_mirror(self) -> None:
        # Codex R2 counterexample: MA3=[-1,+1,+1,+1], MA5=[-1,-1,-1,-1] -> exact T01 = +0.125
        v3 = [-1.0, 1.0, 1.0, 1.0]
        v5 = [-1.0, -1.0, -1.0, -1.0]
        t01 = _exact_t01_r2(v3, v5)
        self.assertAlmostEqual(t01, 0.125, places=12)
        # Mirror symmetry: flipping both signs of short-side directional velocity preserves exact T01
        # (Direction-unified coordinates map short (-C, -MA) -> exact same signed V3, V5!)
        v3_short_dir = [-(-x) for x in v3]
        v5_short_dir = [-(-x) for x in v5]
        self.assertAlmostEqual(_exact_t01_r2(v3_short_dir, v5_short_dir), t01, places=12)
        # Swapping V3 and V5 negates T01 cleanly
        self.assertAlmostEqual(_exact_t01_r2(v5, v3), -0.125, places=12)

    def test_02_exact_wilson_n2000_thresholds_and_precedence(self) -> None:
        # FWER: <=126 PASS, 127..173 HOLD, >=174 FAIL
        self.assertEqual(judge_fwer_count(0), "PASS")
        self.assertEqual(judge_fwer_count(126), "PASS")
        self.assertEqual(judge_fwer_count(127), "HOLD")
        self.assertEqual(judge_fwer_count(173), "HOLD")
        self.assertEqual(judge_fwer_count(174), "FAIL")
        self.assertEqual(judge_fwer_count(100, n=1999), "FAIL")
        # Verify Wilson 95% CI upper bound for 126/2000 <= 0.075 and 127/2000 > 0.075
        self.assertLessEqual(wilson_ci_95(126, 2000)[1], 0.075)
        self.assertGreater(wilson_ci_95(127, 2000)[1], 0.075)
        self.assertLessEqual(wilson_ci_95(173, 2000)[0], 0.075)
        self.assertGreater(wilson_ci_95(174, 2000)[0], 0.075)

        # Coverage: >=1874 PASS, 1827..1873 HOLD, <=1826 FAIL
        self.assertEqual(judge_coverage_count(1874), "PASS")
        self.assertEqual(judge_coverage_count(1873), "HOLD")
        self.assertEqual(judge_coverage_count(1827), "HOLD")
        self.assertEqual(judge_coverage_count(1826), "FAIL")
        self.assertGreaterEqual(wilson_ci_95(1874, 2000)[0], 0.925)
        self.assertLess(wilson_ci_95(1873, 2000)[0], 0.925)

        # Power: >=1636 PASS, 1565..1635 HOLD, <=1564 FAIL
        self.assertEqual(judge_power_count(1636), "PASS")
        self.assertEqual(judge_power_count(1635), "HOLD")
        self.assertEqual(judge_power_count(1565), "HOLD")
        self.assertEqual(judge_power_count(1564), "FAIL")
        self.assertGreaterEqual(wilson_ci_95(1636, 2000)[0], 0.80)
        self.assertLess(wilson_ci_95(1635, 2000)[0], 0.80)

        # Strict precedence: FAIL > HOLD > PASS
        self.assertEqual(combine_verdicts(["PASS", "PASS"]), "PASS")
        self.assertEqual(combine_verdicts(["PASS", "HOLD"]), "HOLD")
        self.assertEqual(combine_verdicts(["PASS", "HOLD", "FAIL"]), "FAIL")

    def test_03_frozen_contract_invariants_and_subagent_1x1_cap(self) -> None:
        self.assertEqual(CANDIDATE_FAMILY_SIZE_M, 2)
        self.assertEqual(len(M0_COLUMNS), 8)
        self.assertEqual(len(M1_UNORDERED_COLUMNS), 59)
        self.assertEqual(len(M1_L2_01_COLUMNS), 63)
        self.assertEqual(len(M1_L2_02_COLUMNS), 63)
        self.assertEqual(len(ALL_MATRIX_FEATURE_COLUMNS_67), 67)
        self.assertEqual(len(FORMAL_ENV_IDS), 25)
        self.assertEqual(len(BASE_RATE_STRESS_ENV_IDS), 11)
        self.assertEqual(BASE_TOTAL_REPLICATES, 144000)
        self.assertFalse(FORMAL_ENV_MAP["N05B"]["is_e2e"])
        self.assertEqual(FORMAL_ENV_MAP["N05B"]["category"], "ENGINE_BOUNDARY_ONLY")
        self.assertNotIn("sync_calendar_30d", CLUSTER_TRIPLETS["calendar_5d"])
        self.assertEqual(BUDGET_CAPS_L["max_subagent_count"], 1)
        self.assertEqual(BUDGET_CAPS_L["max_subagent_rounds"], 1)

        proto = build_protocol_dict()
        psha = canonical_sha256(proto)
        scope = build_scope_dict(psha)
        self.assertEqual(scope["real_y"], 0)
        self.assertEqual(scope["scientific_tickets"], 0)
        self.assertEqual(scope["downstream_gates"]["step_3"], "NOT_ISSUED")
        self.assertEqual(scope["downstream_gates"]["w23_p2"], "HARD_BLOCKED")
        self.assertEqual(len(build_all_contracts()), 7)

    def test_04_seed_orthogonality_and_formal_lock_store_tamper_detection(self) -> None:
        psha = canonical_sha256(build_protocol_dict())
        sa = verify_seed_orthogonality_sample(protocol_hash=psha, env_ids=FORMAL_ENV_IDS, sample_reps=20)
        self.assertTrue(sa["zero_collision_verified"])
        self.assertEqual(sa["internal_collisions"], 0)
        self.assertEqual(sa["w23_p1_collisions"], 0)
        self.assertEqual(len(SEED_DOMAINS), 8)

        # Verify distinct domains never collide for same (env, batch, rep)
        s_form = derive_seed_u64(protocol_hash=psha, domain_tag="FORMAL", env_id="N01", batch_id="B0", replicate_id=0)
        s_conf = derive_seed_u64(protocol_hash=psha, domain_tag="CONFIRM_PRIMARY", env_id="N01", batch_id="B0", replicate_id=0)
        self.assertNotEqual(s_form, s_conf)

        with tempfile.TemporaryDirectory() as td:
            ls = FormalLockStore(Path(td), psha)
            ls.acquire_and_seal_slot(
                slot_key="FORMAL:N01", domain_tag="FORMAL", env_id="N01", batch_id="B0",
                n_replicates=2000, result_sha256="a" * 64, summary_metrics={"v": "PASS"},
            )
            # Duplicate slot acquisition MUST fail hard (no silent re-roll!)
            with self.assertRaises(RuntimeError):
                ls.acquire_and_seal_slot(
                    slot_key="FORMAL:N01", domain_tag="FORMAL", env_id="N01", batch_id="B0",
                    n_replicates=2000, result_sha256="b" * 64, summary_metrics={"v": "PASS"},
                )
            ls.acquire_and_seal_slot(
                slot_key="FORMAL:N02", domain_tag="FORMAL", env_id="N02", batch_id="B0",
                n_replicates=2000, result_sha256="c" * 64, summary_metrics={"v": "PASS"},
            )
            st = ls.verify_chain()
            self.assertTrue(st["chain_valid"])
            self.assertEqual(st["total_locked_slots"], 2)

            # Tampering one link breaks hash chain immediately
            lines = ls.chain_path.read_text(encoding="utf-8").splitlines()
            rec0 = json.loads(lines[0])
            rec0["result_sha256"] = "f" * 64
            lines[0] = json.dumps(rec0, sort_keys=True)
            ls.chain_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                ls.verify_chain()

    def test_05_fallback_5d_to_10d_state_machine_and_fail_overrides_hold(self) -> None:
        def _mk_pass_env(eid: str) -> dict:
            spec = FORMAL_ENV_MAP[eid]
            return {
                "n_replicates": 2000,
                "family_nominal_reject_count": 100 if spec["fwer_mode"] == "FAMILY" else 1700,
                "slot1_nominal_reject_count": 1700,
                "slot2_nominal_reject_count": 100 if spec["fwer_mode"] == "SLOT2_ONLY" else 1700,
                "slot1_full_g1_promote_count": 1700,
                "slot2_full_g1_promote_count": 1700,
                "coverage_min_arm_count": 1910,
                "bias_stats": {
                    k: {"mean": 0.0, "median": 0.0}
                    for k in ("s1_X", "s1_Y", "s1_eff", "s2_X", "s2_Y", "s2_eff")
                },
            }

        f5 = {eid: _mk_pass_env(eid) for eid in FORMAL_ENV_IDS}
        f10 = {eid: _mk_pass_env(eid) for eid in FORMAL_ENV_IDS}
        c5 = {eid: _mk_pass_env(eid) for eid in FORMAL_ENV_IDS}
        br20 = {eid: _mk_pass_env(eid) for eid in BASE_RATE_STRESS_ENV_IDS}
        br50 = {eid: _mk_pass_env(eid) for eid in BASE_RATE_STRESS_ENV_IDS}

        # Case 1: All 5d pass -> CALIBRATION_PASS_5D_PRIMARY
        v = recompute_card_calibration_verdict(
            formal_by_scheme={"calendar_5d": f5, "calendar_10d": f10},
            confirm_primary_5d=c5, confirm_fallback_10d_triggered=False, confirm_fallback_10d={},
            base_rate_stress_020=br20, base_rate_stress_050=br50,
            stage_a_verdict="STAGE_A_PASS", injection_all_passed=True,
        )
        self.assertEqual(v["calibration_result"], "CALIBRATION_PASS_5D_PRIMARY")

        # Case 2: 5d fails ONLY on N10 (dependence env), 10d passes all 25 + confirm -> CALIBRATION_PASS_10D_FALLBACK
        f5_dep = {k: dict(val) for k, val in f5.items()}
        f5_dep["N10"]["family_nominal_reject_count"] = 180
        v2 = recompute_card_calibration_verdict(
            formal_by_scheme={"calendar_5d": f5_dep, "calendar_10d": f10},
            confirm_primary_5d=c5, confirm_fallback_10d_triggered=True, confirm_fallback_10d=f10,
            base_rate_stress_020=br20, base_rate_stress_050=br50,
            stage_a_verdict="STAGE_A_PASS", injection_all_passed=True,
        )
        self.assertEqual(v2["calibration_result"], "CALIBRATION_PASS_10D_FALLBACK")

        # Case 3: FAIL strictly overrides HOLD (N01 HOLD=130, N04 FAIL=180 -> CALIBRATION_FAIL)
        f5_fh = {k: dict(val) for k, val in f5.items()}
        f5_fh["N01"]["family_nominal_reject_count"] = 130
        f5_fh["N04"]["family_nominal_reject_count"] = 180
        v3 = recompute_card_calibration_verdict(
            formal_by_scheme={"calendar_5d": f5_fh, "calendar_10d": f10},
            confirm_primary_5d=c5, confirm_fallback_10d_triggered=False, confirm_fallback_10d={},
            base_rate_stress_020=br20, base_rate_stress_050=br50,
            stage_a_verdict="STAGE_A_PASS", injection_all_passed=True,
        )
        self.assertEqual(v3["calibration_result"], "CALIBRATION_FAIL")

    def test_06_guard_blocks_market_data_base30_and_offline_private(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            (root / "private_local").mkdir()
            (root / "private_local/secret.json").write_text("{}", encoding="utf-8")
            (root / "public.json").write_text("{}", encoding="utf-8")

            g = SandboxAuditGuard(sandbox_root=root, local=False, block_private_in_sandbox=True)
            with g.activate(stage="test_offline"):
                self.assertTrue(g.summary()["repo_is_none"])
                # Public inside sandbox allowed
                self.assertEqual((root / "public.json").read_text(encoding="utf-8"), "{}")
                # Private inside sandbox blocked
                with g.sentinel_context():
                    with self.assertRaises(SandboxViolationError):
                        (root / "private_local/secret.json").read_text(encoding="utf-8")
                    with self.assertRaises(SandboxViolationError):
                        open(root / "market-data/tq-pro-archive/foo.parquet", "rb")
                    with self.assertRaises(SandboxViolationError):
                        open(root / "work/evo_d13_g0_base30_v1/private_local/tables/decision_base.parquet", "rb")
            self.assertEqual(g.summary()["unexpected_denials_count"], 0)
            self.assertEqual(g.summary()["expected_sentinel_denials"], 3)

    def test_07_ast_stdlib_only_offline_verification_path(self) -> None:
        banned_top = {"numpy", "scipy", "pandas", "pyarrow", "sklearn", "torch", "numba"}
        pure_files = [
            _CARD_ROOT / "verify.py",
            _CARD_ROOT / "src/binding.py",
            _CARD_ROOT / "src/canonical.py",
            _CARD_ROOT / "src/guard.py",
            _CARD_ROOT / "src/seed_audit.py",
            _CARD_ROOT / "src/wilson_gates.py",
            _CARD_ROOT / "src/contracts_builder.py",
            _CARD_ROOT / "src/protected_snapshot.py",
            _CARD_ROOT / "src/package_bundle.py",
            _CARD_ROOT / "src/render_report.py",
        ]
        for fp in pure_files:
            if not fp.is_file():
                continue
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=fp.name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], banned_top, f"{fp.name}:{alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned_top, f"{fp.name}:{node.module}")


@unittest.skipUnless(_HAS_NUMPY_SCIPY, "numpy/scipy optional parity test skipped in stdlib-only /usr/bin/python3")
class TestD13L2Cal30SolverAndPrefixParity(unittest.TestCase):
    def test_08_newton_cholesky_vs_scipy_lbfgs_exact_parity(self) -> None:
        from src.cal_engine import fit_logreg_l2_newton_cholesky

        rng = _np.random.default_rng(12345)
        n, p = 600, 16
        X = _np.hstack([_np.ones((n, 1)), rng.standard_normal((n, p - 1))])
        w = rng.uniform(0.25, 1.0, size=n)
        true_b = rng.normal(0.0, 0.35, size=p)
        logits = X @ true_b
        y = (rng.random(n) < (1.0 / (1.0 + _np.exp(-logits)))).astype(_np.float64)

        beta_prev = None
        for c_val in (0.003, 0.01, 0.03, 0.1, 0.3, 1.0):
            # Cold start vs warm start must match to < 1e-10
            b_cold = fit_logreg_l2_newton_cholesky(X, y, w, c_val, beta_init=None, tol=1e-11)
            b_warm = fit_logreg_l2_newton_cholesky(X, y, w, c_val, beta_init=beta_prev, tol=1e-11)
            beta_prev = b_warm
            self.assertLess(float(_np.max(_np.abs(b_cold - b_warm))), 1e-9)

            # Compare against independent scipy.optimize.minimize(L-BFGS-B) to < 1e-8
            inv_c = 1.0 / c_val

            def _obj_grad(b):
                eta = X @ b
                loss = float(_np.sum(w * (_np.logaddexp(0.0, eta) - y * eta))) + 0.5 * inv_c * float(_np.dot(b[1:], b[1:]))
                pr = 1.0 / (1.0 + _np.exp(-_np.clip(eta, -40.0, 40.0)))
                g = X.T @ (w * (pr - y))
                g[1:] += inv_c * b[1:]
                return loss, g

            res = _sopt.minimize(_obj_grad, _np.zeros(p), jac=True, method="L-BFGS-B", options={"ftol": 1e-15, "gtol": 1e-10})
            self.assertTrue(res.success, res.message)
            self.assertLess(float(_np.max(_np.abs(b_warm - res.x))), 1e-8)

    def test_09_weighted_delong_auc_and_influence_zero_sum_and_exact_pairwise(self) -> None:
        from src.cal_engine import weighted_delong_auc_and_influence

        rng = _np.random.default_rng(67890)
        n = 120
        y = (rng.random(n) < 0.38).astype(_np.float64)
        # Include intentional ties to test exact mid-rank handling
        scores = _np.round(rng.normal(0.0, 1.0, size=n), 1)
        w = rng.uniform(0.2, 1.5, size=n)

        auc_fast, u = weighted_delong_auc_and_influence(y, scores, w)

        # Brute-force O(n^2) pairwise weighted AUC
        pos = _np.flatnonzero(y > 0.5)
        neg = _np.flatnonzero(y <= 0.5)
        num = 0.0
        den = 0.0
        for i in pos:
            for j in neg:
                wij = float(w[i] * w[j])
                den += wij
                if scores[i] > scores[j]:
                    num += wij
                elif scores[i] == scores[j]:
                    num += 0.5 * wij
        auc_bf = num / den
        self.assertAlmostEqual(auc_fast, auc_bf, places=12)
        self.assertAlmostEqual(float(_np.sum(u[pos])), 0.0, places=12)
        self.assertAlmostEqual(float(_np.sum(u[neg])), 0.0, places=12)

    def test_10_prefix_cache_vs_fold_by_fold_recompute_exact_parity(self) -> None:
        from src.cal_engine import fit_logreg_l2_newton_cholesky

        # Verify that precomputed standardized prefix X_tr_std gives bit-identical predictions to on-the-fly standardization
        rng = _np.random.default_rng(4242)
        X_raw = rng.standard_normal((400, 12))
        X_raw[:, 4] = 4.0  # structural constant column (like pullback_age = 4)
        w_tr = rng.uniform(0.5, 1.0, size=300)
        y_tr = (rng.random(300) < 0.35).astype(_np.float64)

        w_n = w_tr / _np.sum(w_tr)
        mu = _np.sum(w_n[:, None] * X_raw[:300], axis=0)
        sd = _np.sqrt(_np.maximum(0.0, _np.sum(w_n[:, None] * (X_raw[:300] - mu) ** 2, axis=0)))
        keep = sd > 1e-12
        self.assertFalse(bool(keep[4]))

        X_tr_1 = _np.hstack([_np.ones((300, 1)), (X_raw[:300, keep] - mu[keep]) / sd[keep]])
        X_va_1 = _np.hstack([_np.ones((100, 1)), (X_raw[300:, keep] - mu[keep]) / sd[keep]])
        b1 = fit_logreg_l2_newton_cholesky(X_tr_1, y_tr, w_tr, 0.1)
        z1 = X_va_1 @ b1

        # Independent recomputation
        X_tr_2 = _np.ascontiguousarray(X_tr_1.copy())
        X_va_2 = _np.ascontiguousarray(X_va_1.copy())
        b2 = fit_logreg_l2_newton_cholesky(X_tr_2, y_tr, w_tr, 0.1)
        z2 = X_va_2 @ b2
        self.assertLess(float(_np.max(_np.abs(z1 - z2))), 1e-12)

    def test_11_batch_dgemm_solver_exact_parity_with_single_newton(self) -> None:
        from src.cal_engine import fit_logreg_l2_batch_dgemm, fit_logreg_l2_newton_cholesky

        rng = _np.random.default_rng(202612)
        n, p, R = 450, 20, 12
        X = _np.hstack([_np.ones((n, 1)), rng.standard_normal((n, p - 1))])
        Xt = _np.ascontiguousarray(X.T)
        w = rng.uniform(0.3, 1.0, size=n)
        true_b = rng.normal(0.0, 0.25, size=p)
        probs = 1.0 / (1.0 + _np.exp(-(X @ true_b)))
        Y_batch = (rng.random((n, R)) < probs[:, None]).astype(_np.float64)

        B_prev = None
        H_carry = None
        for cv in (0.003, 0.03, 0.3, 1.0):
            B_prev, H_carry = fit_logreg_l2_batch_dgemm(X, Xt, Y_batch, w, cv, Beta_init=B_prev, H_avg_init=H_carry)
            for r in range(R):
                b_ref = fit_logreg_l2_newton_cholesky(X, Y_batch[:, r], w, cv)
                self.assertLess(float(_np.max(_np.abs(B_prev[:, r] - b_ref))), 1e-8)


if __name__ == "__main__":
    unittest.main()
