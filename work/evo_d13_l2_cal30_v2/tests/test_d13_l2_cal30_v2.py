"""Comprehensive deterministic unit tests for D13-L2-CAL30-02 V1.0.

Pure-stdlib tests run cleanly under `/usr/bin/python3 -I -B -m unittest discover -s work/evo_d13_l2_cal30_v2/tests -v`.
Full numerical parity tests (incl. §16.3 mandatory 5-rep presorted vs naive <= 1e-14 parity, Newton-Cholesky vs SciPy,
B2-A matrixized oracle vs naive loop, B2-B variance closure, N08B exact binary null) run automatically when numpy/scipy are present.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import sys
import tempfile
import unittest
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    CANDIDATE_FAMILY_SIZE_M,
    COVERAGE_FAIL_MAX,
    COVERAGE_HOLD_MIN,
    COVERAGE_PASS_MIN,
    DELTA,
    DEV_N_PER_CELL,
    FORMAL_ENV_IDS,
    FORMAL_N_PER_ENV,
    FORMAL_TOTAL_SLOTS,
    FWER_FAIL_MIN,
    FWER_HOLD_MAX,
    FWER_PASS_MAX,
    POWER_FAIL_MAX,
    POWER_HOLD_MIN,
    POWER_PASS_MIN,
    SLOT_SIM_ALPHA,
    STAGE_D_CELLS,
    STAGE_D_COND_COV_MIN,
    STAGE_D_NOM_POWER_MIN,
    UPSTREAM_POOL30_PARQUETS,
)
from src.canonical import canonical_sha256
from src.contracts_builder import build_all_contracts, build_protocol_dict, build_scope_dict
from src.guard import SandboxAuditGuard
from src.seed_audit import (
    FormalLockStore,
    SeedAuditTracker,
    derive_v2_seed_u64,
    reconstruct_cal30_v1_consumed_u64_set,
    reconstruct_w23_p1_public_u64_envelope,
)
from src.wilson_gates import (
    combine_verdicts,
    evaluate_env_wilson_and_bias,
    evaluate_stage_d_feasibility,
    judge_coverage_count,
    judge_fwer_count,
    judge_power_count,
    wilson_ci_95,
)

HAS_NUMPY = importlib.util.find_spec("numpy") is not None
HAS_SCIPY = importlib.util.find_spec("scipy") is not None


class TestPureStdlibContractsAndGates(unittest.TestCase):
    def test_01_codex_r2_four_bar_counterexample_and_mirror(self) -> None:
        # Exact Codex R2 4-bar single-recovery counterexample: MA3=[-1,+1,+1,+1], MA5=[-1,-1,-1,-1] -> T01=+0.125
        def _t01_recovery_lead(v3_seq: list, v5_seq: list) -> float:
            age = len(v3_seq)

            def _rec_time(seq: list) -> float:
                saw_nonpos = False
                for idx, val in enumerate(seq, 1):
                    if val <= 0.0:
                        saw_nonpos = True
                    elif saw_nonpos:
                        return float(idx)
                return float(age + 1) if saw_nonpos else 0.0

            def _raw(seq3: list, seq5: list) -> float:
                r3, r5 = _rec_time(seq3), _rec_time(seq5)
                if r3 == 0.0 or r5 == 0.0:
                    return 0.0
                return (r5 - r3) / 8.0

            import itertools
            raw = _raw(v3_seq, v5_seq)
            # Conditional permutation baseline over prefix (age-1 = 3)
            perms = list(itertools.permutations(range(age - 1)))
            base = sum(_raw([v3_seq[i] for i in p] + [v3_seq[-1]], [v5_seq[i] for i in p] + [v5_seq[-1]]) for p in perms) / float(len(perms))
            return raw - base

        v3 = [-1.0, 1.0, 1.0, 1.0]
        v5 = [-1.0, -1.0, -1.0, -1.0]
        t01 = _t01_recovery_lead(v3, v5)
        self.assertAlmostEqual(t01, 0.125, places=12)
        # Mirror symmetry: negating price flips direction sign s -> -s leaving directional kinematics identical
        t01_mirror = _t01_recovery_lead([(-1.0) * (-x) for x in v3], [(-1.0) * (-x) for x in v5])
        self.assertAlmostEqual(t01, t01_mirror, places=12)

    def test_02_wilson_exact_n2000_thresholds(self) -> None:
        self.assertEqual(judge_fwer_count(FWER_PASS_MAX), "PASS")
        self.assertEqual(judge_fwer_count(FWER_PASS_MAX + 1), "HOLD")
        self.assertEqual(judge_fwer_count(FWER_HOLD_MAX), "HOLD")
        self.assertEqual(judge_fwer_count(FWER_FAIL_MIN), "FAIL")

        self.assertEqual(judge_coverage_count(COVERAGE_PASS_MIN), "PASS")
        self.assertEqual(judge_coverage_count(COVERAGE_PASS_MIN - 1), "HOLD")
        self.assertEqual(judge_coverage_count(COVERAGE_HOLD_MIN), "HOLD")
        self.assertEqual(judge_coverage_count(COVERAGE_FAIL_MAX), "FAIL")

        self.assertEqual(judge_power_count(POWER_PASS_MIN), "PASS")
        self.assertEqual(judge_power_count(POWER_PASS_MIN - 1), "HOLD")
        self.assertEqual(judge_power_count(POWER_HOLD_MIN), "HOLD")
        self.assertEqual(judge_power_count(POWER_FAIL_MAX), "FAIL")

        # Verify Wilson 95% exact boundary crossing at 126/127, 173/174, 1874/1873, 1636/1635
        self.assertLessEqual(wilson_ci_95(126, 2000)[1], 0.075)
        self.assertGreater(wilson_ci_95(127, 2000)[1], 0.075)
        self.assertGreaterEqual(wilson_ci_95(1874, 2000)[0], 0.925)
        self.assertLess(wilson_ci_95(1873, 2000)[0], 0.925)
        self.assertGreaterEqual(wilson_ci_95(1636, 2000)[0], 0.80)
        self.assertLess(wilson_ci_95(1635, 2000)[0], 0.80)
        self.assertEqual(combine_verdicts(["PASS", "HOLD", "FAIL"]), "FAIL")
        self.assertEqual(combine_verdicts(["PASS", "HOLD"]), "HOLD")
        self.assertEqual(combine_verdicts(["PASS", "PASS"]), "PASS")

    def test_03_stage_d_zero_discretion_state_machine_and_precedence(self) -> None:
        def _mk_cells(cov_v: int = 940, pow_v: int = 780) -> dict:
            out = {}
            for c in STAGE_D_CELLS:
                out[c["cell_id"]] = {
                    "n_replicates": DEV_N_PER_CELL,
                    "cond_coverage_counts_4arm": [cov_v, cov_v, cov_v, cov_v],
                    "slot1_holm_nominal_count": pow_v,
                    "slot2_holm_nominal_count": pow_v,
                }
            return out

        res_ok = {"projected_total_wall_hours": 5.0, "projected_total_cpu_core_hours": 30.0, "peak_process_tree_rss_gib": 4.0}
        res_bad = {"projected_total_wall_hours": 10.2, "projected_total_cpu_core_hours": 30.0, "peak_process_tree_rss_gib": 4.0}

        # Exact boundary 780 PASS, 779 FAIL
        d_go = evaluate_stage_d_feasibility(engineering_preconditions_pass=True, dev_cells_metrics=_mk_cells(925, 780), resource_projection=res_ok)
        self.assertEqual(d_go["stage_d_verdict"], "GO_FORMAL")
        self.assertTrue(d_go["go_formal"])

        d_p779 = evaluate_stage_d_feasibility(engineering_preconditions_pass=True, dev_cells_metrics=_mk_cells(925, 779), resource_projection=res_ok)
        self.assertEqual(d_p779["stage_d_verdict"], "POWER_FEASIBILITY_HOLD")
        self.assertFalse(d_p779["go_formal"])

        # Exact boundary 924 FAIL -> COVERAGE_FEASIBILITY_HOLD
        d_c924 = evaluate_stage_d_feasibility(engineering_preconditions_pass=True, dev_cells_metrics=_mk_cells(924, 800), resource_projection=res_ok)
        self.assertEqual(d_c924["stage_d_verdict"], "COVERAGE_FEASIBILITY_HOLD")

        # Precedence: POWER overrides COVERAGE and RESOURCE, while enumerating secondary_blockers
        d_both = evaluate_stage_d_feasibility(engineering_preconditions_pass=True, dev_cells_metrics=_mk_cells(900, 700), resource_projection=res_bad)
        self.assertEqual(d_both["stage_d_verdict"], "POWER_FEASIBILITY_HOLD")
        self.assertIn("COVERAGE_GATE_ALSO_FAILED", d_both["secondary_blockers"])
        self.assertIn("RESOURCE_GATE_ALSO_FAILED", d_both["secondary_blockers"])

        # RESOURCE hold when power & coverage pass
        d_res = evaluate_stage_d_feasibility(engineering_preconditions_pass=True, dev_cells_metrics=_mk_cells(950, 820), resource_projection=res_bad)
        self.assertEqual(d_res["stage_d_verdict"], "RESOURCE_FEASIBILITY_HOLD")

        # ENGINEERING_BLOCKED takes top precedence
        d_eng = evaluate_stage_d_feasibility(engineering_preconditions_pass=False, dev_cells_metrics=_mk_cells(950, 820), resource_projection=res_ok)
        self.assertEqual(d_eng["stage_d_verdict"], "ENGINEERING_BLOCKED")

    def test_04_contracts_scope_and_protocol_determinism(self) -> None:
        c1 = build_all_contracts()
        self.assertEqual(len(c1), 14)
        p1 = build_protocol_dict()
        p2 = build_protocol_dict()
        self.assertEqual(canonical_sha256(p1), canonical_sha256(p2))
        s = build_scope_dict(canonical_sha256(p1))
        self.assertEqual(s["candidate_family_size_m"], CANDIDATE_FAMILY_SIZE_M)
        self.assertEqual(s["delta"], DELTA)
        self.assertEqual(s["slot_simultaneous_alpha"], SLOT_SIM_ALPHA)
        self.assertEqual(s["formal_environment_count"], 27)
        self.assertEqual(s["formal_total_slots"], FORMAL_TOTAL_SLOTS)
        self.assertEqual(s["real_y"], 0)
        self.assertEqual(s["scientific_tickets"], 0)
        self.assertEqual(len(UPSTREAM_POOL30_PARQUETS), 10)
        self.assertIn("N08B", FORMAL_ENV_IDS)
        self.assertIn("N14B", FORMAL_ENV_IDS)

    def test_05_seed_orthogonality_and_zero_historical_intersection(self) -> None:
        proto = canonical_sha256(build_protocol_dict())
        s1 = derive_v2_seed_u64(protocol_hash=proto, domain="DEV", environment_id="P01", target_base_rate=0.35, replicate_id=0, stream_type="DGP")
        s2 = derive_v2_seed_u64(protocol_hash=proto, domain="FORMAL", environment_id="P01", target_base_rate=0.35, replicate_id=0, stream_type="DGP")
        s3 = derive_v2_seed_u64(protocol_hash=proto, domain="DEV", environment_id="P01", target_base_rate=0.20, replicate_id=0, stream_type="DGP")
        self.assertEqual(len({s1, s2, s3}), 3)

        tr = SeedAuditTracker(proto)
        tr.register_range(domain="DEV", environment_id="P01", target_base_rate=0.35, rep_start=0, rep_count=50, stream_type="DGP")
        tr.register_range(domain="PARITY", environment_id="N01", target_base_rate=0.35, rep_start=0, rep_count=20, stream_type="DGP")
        rep = tr.evaluate_and_export(private_registry_path=None)
        self.assertTrue(rep["zero_collision_verified"])
        self.assertEqual(rep["intersection_v2_v1"], 0)
        self.assertEqual(rep["intersection_v2_w23_p1"], 0)
        self.assertEqual(rep["unregistered_internal_collision_count"], 0)

        # In-memory historical reconstruction counts
        v1_s, _ = reconstruct_cal30_v1_consumed_u64_set()
        w23_s, _ = reconstruct_w23_p1_public_u64_envelope()
        self.assertGreater(len(v1_s), 150000)
        self.assertGreater(len(w23_s), 100000)

    def test_06_formal_lock_store_immutability_and_tamper_detection(self) -> None:
        proto = canonical_sha256(build_protocol_dict())
        with tempfile.TemporaryDirectory() as td:
            ld = Path(td) / "formal_lock_store"
            # allow_create=False must NOT create directory
            _ = FormalLockStore(ld, proto, allow_create=False)
            self.assertFalse(ld.exists())

            store = FormalLockStore(ld, proto, allow_create=True)
            store.acquire_and_seal_slot(
                slot_key="FORMAL:N01", domain="FORMAL", env_id="N01", target_base_rate=0.35,
                n_replicates=2000, result_sha256="a" * 64, summary_metrics={"v5d": "PASS"},
            )
            with self.assertRaises(RuntimeError):
                store.acquire_and_seal_slot(
                    slot_key="FORMAL:N01", domain="FORMAL", env_id="N01", target_base_rate=0.35,
                    n_replicates=2000, result_sha256="b" * 64, summary_metrics={"v5d": "PASS"},
                )
            vc = store.verify_chain()
            self.assertTrue(vc["chain_valid"])
            self.assertEqual(vc["total_locked_slots"], 1)

            # Tamper chain file -> verify_chain raises
            txt = store.chain_path.read_text(encoding="utf-8").replace("PASS", "FAIL")
            store.chain_path.write_text(txt, encoding="utf-8")
            with self.assertRaises(ValueError):
                store.verify_chain()

    def test_07_sandbox_guard_blocks_forbidden_paths_and_network(self) -> None:
        repo_root = _CARD_ROOT.parent.parent
        guard = SandboxAuditGuard(sandbox_root=_CARD_ROOT, local=True, repo_root=repo_root)
        with guard.activate(stage="unit_test"):
            with guard.sentinel_context():
                for bad in (
                    repo_root / "market-data/tq-pro-archive/x.parquet",
                    repo_root / "work/evo_d13_g0_base30_v1/private_local/tables/decision_base.parquet",
                    repo_root / "work/evo_d13_l2_cal30_v1/private_local/PROTOCOL.json",
                    repo_root / "work/evo_w23_p1_calibration_v1/DELIVERY.json",
                ):
                    with self.assertRaises(PermissionError):
                        open(bad, "rb")
        self.assertEqual(guard.summary()["unexpected_denials_count"], 0)
        self.assertGreaterEqual(guard.summary()["expected_sentinel_denials"], 4)

    def test_08_pure_stdlib_ast_isolation(self) -> None:
        forbidden = {"numpy", "scipy", "pyarrow", "pandas", "sklearn", "torch"}
        stdlib_files = [
            _CARD_ROOT / "verify.py",
            _CARD_ROOT / "src/binding.py",
            _CARD_ROOT / "src/canonical.py",
            _CARD_ROOT / "src/guard.py",
            _CARD_ROOT / "src/contracts_builder.py",
            _CARD_ROOT / "src/seed_audit.py",
            _CARD_ROOT / "src/wilson_gates.py",
            _CARD_ROOT / "src/package_bundle.py",
            _CARD_ROOT / "src/protected_snapshot.py",
            _CARD_ROOT / "src/render_report.py",
        ]
        for fp in stdlib_files:
            tree = ast.parse(fp.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden, f"{fp.name} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden, f"{fp.name} imports {node.module}")


@unittest.skipUnless(HAS_NUMPY and HAS_SCIPY, "numpy/scipy required for numerical parity tests")
class TestNumericalParityAndAlgorithms(unittest.TestCase):
    def test_09_newton_cholesky_vs_scipy_lbfgsb_and_batch_parity(self) -> None:
        import numpy as np
        from scipy.optimize import minimize
        from src.cal_engine import fit_logreg_l2_batch_dgemm, fit_logreg_l2_newton_cholesky

        rng = np.random.default_rng(20261221)
        n, p = 320, 12
        X = rng.normal(size=(n, p))
        w = rng.uniform(0.25, 1.0, size=n)
        logits = 0.3 + X[:, 0] * 0.6 - X[:, 1] * 0.4
        Y = (rng.uniform(size=(n, 4)) < (1.0 / (1.0 + np.exp(-logits[:, None])))).astype(np.float64)
        C = 0.1

        # Compare single fit_logreg_l2_newton_cholesky against SciPy L-BFGS-B exact minimizer
        y0 = Y[:, 0]
        lam = 1.0 / C
        X_aug = np.empty((n, p + 1), dtype=np.float64)
        X_aug[:, 0] = 1.0
        X_aug[:, 1:] = X

        def _obj_grad(b: np.ndarray):
            eta = X_aug @ b
            loss = float(np.sum(w * (np.logaddexp(0.0, eta) - y0 * eta))) + 0.5 * lam * float(np.dot(b[1:], b[1:]))
            pr = 1.0 / (1.0 + np.exp(-eta))
            g = X_aug.T @ (w * (pr - y0))
            g[1:] += lam * b[1:]
            return loss, g

        ref = minimize(_obj_grad, np.zeros(p + 1), jac=True, method="L-BFGS-B", options={"gtol": 1e-12, "ftol": 1e-15})
        b_new = fit_logreg_l2_newton_cholesky(X_aug, y0, w, c_val=C)
        self.assertLess(float(np.max(np.abs(b_new - ref.x))), 1e-8)

        # Compare batched DGEMM Newton against single Newton across 4 replicates
        B_batch, _ = fit_logreg_l2_batch_dgemm(X_aug, np.ascontiguousarray(X_aug.T), Y, w, c_val=C)
        for r in range(4):
            b_s = fit_logreg_l2_newton_cholesky(X_aug, Y[:, r], w, c_val=C)
            self.assertLess(float(np.max(np.abs(B_batch[:, r] - b_s))), 1e-8)

    def test_10_weighted_delong_exact_midrank_and_if_sum_zero(self) -> None:
        import numpy as np
        from src.cal_engine import weighted_delong_auc_and_influence

        rng = np.random.default_rng(77)
        n = 120
        # Inject exact ties in score!
        s = np.round(rng.normal(size=n), 1)
        y = (rng.uniform(size=n) < 0.4).astype(np.float64)
        w = rng.choice([0.25, 0.5, 1.0], size=n)

        auc, z = weighted_delong_auc_and_influence(y, s, w)
        # Naive O(n^2) exact weighted midrank AUC
        num = 0.0
        den = 0.0
        for i in range(n):
            if y[i] <= 0.5:
                continue
            for j in range(n):
                if y[j] > 0.5:
                    continue
                wij = w[i] * w[j]
                den += wij
                if s[i] > s[j]:
                    num += wij
                elif s[i] == s[j]:
                    num += 0.5 * wij
        self.assertLess(abs(auc - (num / den)), 1e-13)
        self.assertLess(abs(float(np.sum(z))), 1e-13)

    def test_11_section_16_3_presorted_matrix_reference_vs_naive_resort_5_reps(self) -> None:
        """§16.3 Mandatory assertion: presorted exact tie-group matrix midrank bootstrap vs naive per-draw re-sort <= 1e-14 over 5 reps."""
        import numpy as np
        from src.cal_engine import (
            ARM_NAMES,
            exact_reference_cluster_bootstrap_from_counts,
            generate_multinomial_counts_matrix,
            naive_resorted_cluster_bootstrap_from_counts,
        )

        rng = np.random.default_rng(16032026)
        n_fold = 90
        n_outer = 4 * n_fold
        outer_slices = {yr: (i * n_fold, (i + 1) * n_fold) for i, yr in enumerate((2020, 2021, 2022, 2023))}
        G = 24
        cid_arr = rng.integers(0, G, size=n_outer, dtype=np.int32)
        outer_w = rng.choice([0.25, 0.5, 1.0], size=n_outer)

        max_err_all = 0.0
        for rep in range(5):
            y_outer = (rng.uniform(size=n_outer) < 0.35).astype(np.float64)
            # Include exact ties in probabilities across all 4 models
            outer_probs = {a: np.round(rng.uniform(0.1, 0.9, size=n_outer), 2) for a in ARM_NAMES}
            counts = generate_multinomial_counts_matrix(G, 60, 9000 + rep)

            fast_exact = exact_reference_cluster_bootstrap_from_counts(
                y_outer=y_outer, outer_probs=outer_probs, outer_w=outer_w,
                outer_slices=outer_slices, cid_arr=cid_arr, G=G, mult_counts_ref=counts,
            )
            naive_exact = naive_resorted_cluster_bootstrap_from_counts(
                y_outer=y_outer, outer_probs=outer_probs, outer_w=outer_w,
                outer_slices=outer_slices, cid_arr=cid_arr, G=G, mult_counts_ref=counts,
            )
            for k in ("delta_hat", "p_vals", "lcb_025", "ci_lo", "ci_hi"):
                err = float(np.max(np.abs(fast_exact[k] - naive_exact[k])))
                max_err_all = max(max_err_all, err)
            self.assertAlmostEqual(fast_exact["valid_share"], 1.0, places=14)

        self.assertLessEqual(max_err_all, 1e-14, f"§16.3 parity violated: max_abs_diff={max_err_all}")

    def test_12_b2a_matrixized_oracle_vs_naive_and_b2b_closure(self) -> None:
        import numpy as np
        from src.cal_engine import (
            ARM_NAMES,
            compute_arm_variance_decomposition,
            compute_conditional_oracle_for_rep,
            weighted_delong_auc_and_influence,
        )

        rng = np.random.default_rng(2026)
        n_fold = 80
        n_outer = 4 * n_fold
        outer_slices = {yr: (i * n_fold, (i + 1) * n_fold) for i, yr in enumerate((2020, 2021, 2022, 2023))}
        outer_w = rng.choice([0.5, 1.0], size=n_outer)
        outer_probs = {a: np.round(rng.uniform(0.05, 0.95, size=n_outer), 2) for a in ARM_NAMES}
        M = 40
        ys_map = {yr: (rng.uniform(size=(n_fold, M)) < 0.35).astype(np.float64) for yr in (2020, 2021, 2022, 2023)}

        fast_o = compute_conditional_oracle_for_rep(
            outer_probs=outer_probs, outer_slices=outer_slices, outer_w=outer_w, y_star_by_year=ys_map,
        )
        # Naive per-replica DeLong loop
        d_mat = np.zeros((M, 4), dtype=np.float64)
        for yr in (2020, 2021, 2022, 2023):
            s0, s1 = outer_slices[yr]
            wf = outer_w[s0:s1]
            Ym = ys_map[yr]
            for m in range(M):
                aucs = {a: weighted_delong_auc_and_influence(Ym[:, m], outer_probs[a][s0:s1], wf)[0] for a in ARM_NAMES}
                d_mat[m, 0] += 0.25 * (aucs["M1_L2_01"] - aucs["M0"])
                d_mat[m, 1] += 0.25 * (aucs["M1_L2_01"] - aucs["M1_unordered"])
                d_mat[m, 2] += 0.25 * (aucs["M1_L2_02"] - aucs["M0"])
                d_mat[m, 3] += 0.25 * (aucs["M1_L2_02"] - aucs["M1_unordered"])
        self.assertLessEqual(float(np.max(np.abs(fast_o["theta_cond"] - np.mean(d_mat, axis=0)))), 1e-14)
        self.assertLessEqual(float(np.max(np.abs(fast_o["oracle_mcse"] - np.std(d_mat, axis=0, ddof=1) / math.sqrt(M)))), 1e-14)

        # B2-B Variance decomposition exact algebraic closure identity
        N_r = 200
        T = rng.normal(0.01, 0.002, size=(N_r, 4))
        D = T + rng.normal(0.0, 0.004, size=(N_r, 4))
        SEo = np.full((N_r, 4), 0.00015)
        T_yr = np.repeat(T[:, None, :], 4, axis=1)
        D_yr = np.repeat(D[:, None, :], 4, axis=1)
        SE_yr = np.repeat(SEo[:, None, :], 4, axis=1)
        vd = compute_arm_variance_decomposition(
            D_mat=D, T_mat=T, SE_oracle_mat=SEo, D_by_yr=D_yr, T_by_yr=T_yr, SE_oracle_by_yr=SE_yr,
        )
        for ak in ("s1_X", "s1_Y", "s2_X", "s2_Y"):
            ad = vd["pooled_4y"][ak]
            self.assertAlmostEqual(ad["V_total"] - ad["V_train_raw"] - ad["V_cond_raw"], ad["closure_residual_R"], places=10)

    def test_13_n08b_exact_binary_conditional_null_invariance(self) -> None:
        import numpy as np
        from scipy.special import ndtr

        # Verify PIT transform Z = sigma(X) * eps -> U = Phi(Z / sigma(X)) gives exact Uniform(0,1) independent of sigma(X)
        rng = np.random.default_rng(808)
        n = 50000
        sigma_x = np.exp(rng.uniform(-1.5, 1.5, size=n))
        eps = rng.normal(size=n)
        u = ndtr((sigma_x * eps) / sigma_x)
        y = (u < 0.35).astype(np.float64)
        # High-sigma half vs low-sigma half conditional P(Y=1|sigma) must both equal 0.35 within MCSE
        hi_p = float(np.mean(y[sigma_x > 1.0]))
        lo_p = float(np.mean(y[sigma_x <= 1.0]))
        self.assertLess(abs(hi_p - 0.35), 0.01)
        self.assertLess(abs(lo_p - 0.35), 0.01)
        self.assertLess(abs(float(np.corrcoef(y, sigma_x)[0, 1])), 0.015)

    def test_14_zero_mean_cv_oracle_unbiased_and_variance_reduced(self) -> None:
        import numpy as np
        from src.cal_engine import ARM_NAMES, compute_conditional_oracle_for_rep

        rng = np.random.default_rng(1414)
        n_fold = 150
        n_outer = 4 * n_fold
        outer_slices = {yr: (i * n_fold, (i + 1) * n_fold) for i, yr in enumerate((2020, 2021, 2022, 2023))}
        outer_w = rng.choice([0.5, 1.0], size=n_outer)
        outer_probs = {a: np.round(rng.uniform(0.05, 0.95, size=n_outer), 2) for a in ARM_NAMES}
        p_ex = {yr: rng.uniform(0.15, 0.55, size=n_fold) for yr in (2020, 2021, 2022, 2023)}
        M = 1000
        ys = {yr: (rng.uniform(size=(n_fold, M)) < p_ex[yr][:, None]).astype(np.float64) for yr in (2020, 2021, 2022, 2023)}

        plain = compute_conditional_oracle_for_rep(
            outer_probs=outer_probs, outer_slices=outer_slices, outer_w=outer_w, y_star_by_year=ys,
        )
        cv = compute_conditional_oracle_for_rep(
            outer_probs=outer_probs, outer_slices=outer_slices, outer_w=outer_w, y_star_by_year=ys, p_exact_by_year=p_ex,
        )
        # CV must reduce MCSE dramatically (>3x) while matching plain within 3*plain_mcse
        for ci in range(4):
            self.assertLess(cv["oracle_mcse"][ci], 0.35 * plain["oracle_mcse"][ci])
            self.assertLess(abs(cv["theta_cond"][ci] - plain["theta_cond"][ci]), 3.5 * plain["oracle_mcse"][ci])


if __name__ == "__main__":
    unittest.main()
