"""Unit & Contract Test Suite for E02 Step 1 (`work/e02_atr60_denom_v1/tests/test_e02_step1.py`).

Pure self-contained synthetic & contract tests (ZERO external market-data or `d_only_cache/` reads),
runnable cleanly on Linux x86_64 after extracting `E02_STEP1_REVIEW.zip`.
"""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e02_contracts import (
    BlindYViolationError,
    D_CUTOFF_SHANGHAI_SEC,
    E02ContractError,
    ForbiddenCutoffError,
    ForbiddenSymbolError,
    FormalNamespaceLockedError,
    HomologousProxyLeakError,
    ImputationForbiddenError,
    LAYER2_18_HOLD_SLOTS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    W1_FULL_COLS_PURE,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_oof_pushdown_filters_strict,
    assert_step1_blind_columns,
    assert_zero_forbidden_modules_loaded,
    audit_v3a_donor_trace_sorted,
    compare_cross_arch,
    derive_e02_seed,
    evaluate_wilson_formal_gate_n2000,
    scan_python_sources_ast_strict,
)

try:
    import numpy as np
    import e02_vectorized_math as vmath

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class TestE02Step1PureStdlibContracts(unittest.TestCase):
    def test_01_d10_whitelist_and_t5_precious_rejection(self) -> None:
        self.assertEqual(assert_d_allowed_symbol("CZCE.OI"), "CZCE.OI")
        self.assertEqual(assert_d_allowed_symbol("DCE.p"), "DCE.p")
        for t5 in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
            with self.assertRaises(ForbiddenSymbolError) as ctx:
                assert_d_allowed_symbol(t5)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_T5_SYMBOL")
        for pm in ("SHFE.au", "SHFE.ag"):
            with self.assertRaises(ForbiddenSymbolError) as ctx:
                assert_d_allowed_symbol(pm)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_PRECIOUS_METAL")

    def test_02_d_cutoff_shanghai_strict_exclusive(self) -> None:
        self.assertEqual(assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC - 1), 1704067199)
        with self.assertRaises(ForbiddenCutoffError):
            assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC)
        with self.assertRaises(ForbiddenCutoffError):
            assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC + 3600)

    def test_03_step1_blind_y_projection_guard(self) -> None:
        ok = assert_step1_blind_columns(["event_uid", "symbol", "signal_close_ts", "outcome_end_ts", "e1_exit_ts"])
        self.assertEqual(len(ok), 5)
        for bad_col in ("y_primary", "Y14", "Y60", "net_advance_h32", "net_advance_atr_H32", "fp_strict_world_close", "prob_R_full"):
            with self.assertRaises(BlindYViolationError):
                assert_step1_blind_columns(["event_uid", bad_col])

    def test_04_haz_e02_02_oof_pushdown_filter_guard(self) -> None:
        assert_oof_pushdown_filters_strict([("fold", "<", 2024), ("is_2024_already_viewed", "==", False)])
        assert_oof_pushdown_filters_strict([("fold", "<=", 2023)])
        with self.assertRaises(ForbiddenCutoffError):
            assert_oof_pushdown_filters_strict(None)
        with self.assertRaises(ForbiddenCutoffError):
            assert_oof_pushdown_filters_strict([("fold", "<=", 2024)])

    def test_05_w1_schema_194_exact_and_18_hold_slots(self) -> None:
        self.assertEqual(len(W1_FULL_COLS_PURE), 194)
        self.assertEqual(W1_FULL_COLS_PURE[30], "rail_10_20_damping_ratio")
        self.assertEqual(W1_FULL_COLS_PURE[43], "rail_20_35_damping_ratio")
        self.assertEqual(W1_FULL_COLS_PURE[56], "rail_35_60_damping_ratio")
        self.assertEqual(len(LAYER2_18_HOLD_SLOTS), 18)

    def test_06_obs_e02_01_four_unsigned_vol_scale_proxies_registered(self) -> None:
        expected = {
            "K_phys__atr_ratio_14_60",
            "K_phys__range_compression_5_20",
            "K_phys__gap_abs_mean5",
            "S_compact_16D__range_atr",
        }
        self.assertEqual(set(OBS_E02_01_PROXY_EXCLUSIONS.keys()), expected)
        for info in OBS_E02_01_PROXY_EXCLUSIONS.values():
            self.assertFalse(info["uses_side_direction"])

    def test_07_step2_formal_seed_namespace_locked_in_step1(self) -> None:
        rid, sd = derive_e02_seed("N2", 1)
        self.assertTrue(rid.startswith("E02_STEP1_PREFLIGHT_N20__N2__R0001"))
        self.assertGreater(sd, 0)
        with self.assertRaises(FormalNamespaceLockedError):
            derive_e02_seed("N2", 1, namespace=STEP2_FORMAL_RESERVED_NAMESPACE, allow_step2_formal=False)
        with self.assertRaises(FormalNamespaceLockedError):
            derive_e02_seed("N2", 1, namespace="FORMAL_ANY", allow_step2_formal=False)

    def test_08_exact_wilson_n2000_boundaries_and_preflight_no_pass(self) -> None:
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"], "PASS")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"], "FAIL")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"], "FAIL")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"], "PASS")
        pre = evaluate_wilson_formal_gate_n2000("FPR", 0, 20, is_preflight_only=True)
        self.assertFalse(pre["formal_pass_allowed"])

    def test_09_obs03_sorted_donor_trace_auditor(self) -> None:
        trace = [
            {
                "recipient_event_id": "E1",
                "recipient_group_id": "G1",
                "recipient_stratum": "2020",
                "donor_event_id": "E3",
                "donor_group_id": "G2",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": 1580000000,
                "row_pos_in_group": 0,
                "donor_row_pos_in_group": 0,
            },
            {
                "recipient_event_id": "E2",
                "recipient_group_id": "G1",
                "recipient_stratum": "2020",
                "donor_event_id": "E4",
                "donor_group_id": "G2",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": 1580003600,
                "row_pos_in_group": 1,
                "donor_row_pos_in_group": 1,
            },
            {
                "recipient_event_id": "E3",
                "recipient_group_id": "G2",
                "recipient_stratum": "2020",
                "donor_event_id": "E1",
                "donor_group_id": "G1",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": 1580000000,
                "row_pos_in_group": 0,
                "donor_row_pos_in_group": 0,
            },
            {
                "recipient_event_id": "E4",
                "recipient_group_id": "G2",
                "recipient_stratum": "2020",
                "donor_event_id": "E2",
                "donor_group_id": "G1",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": 1580003600,
                "row_pos_in_group": 1,
                "donor_row_pos_in_group": 1,
            },
        ]
        res = audit_v3a_donor_trace_sorted(trace, D_CUTOFF_SHANGHAI_SEC, {"E1", "E2", "E3", "E4"}, {"G1": 2, "G2": 2})
        self.assertTrue(res["passed"])
        self.assertTrue(res["obs03_sorted_tiebreak_enforced"])

        # Ribbon reslice must fail deterministically with sorted mixed_donor_groups
        trace_bad = [dict(x) for x in trace]
        trace_bad[1]["donor_group_id"] = "G9_BAD"
        res_bad = audit_v3a_donor_trace_sorted(trace_bad, D_CUTOFF_SHANGHAI_SEC, {"E1", "E2", "E3", "E4"}, {"G1": 2, "G2": 2})
        self.assertFalse(res_bad["passed"])
        self.assertEqual(res_bad["errors"][0]["mixed_donor_groups"], ["G2", "G9_BAD"])

    def test_10_obs02_cross_arch_comparator_type_and_nan_rejection(self) -> None:
        a = {"k": 5, "flag": True, "score": 0.1234567890001, "elapsed_wall_sec": 1.2}
        b = {"k": 5, "flag": True, "score": 0.1234567890009, "elapsed_wall_sec": 9.8}
        self.assertTrue(compare_cross_arch(a, b, atol=1e-10)["passed"])
        # Reject int-vs-float spoofing
        self.assertFalse(compare_cross_arch({"x": 1}, {"x": 1.0})["passed"])
        # Reject bool-vs-int spoofing
        self.assertFalse(compare_cross_arch({"x": True}, {"x": 1})["passed"])
        # Reject NaN / Inf
        self.assertFalse(compare_cross_arch({"x": math.nan}, {"x": math.nan})["passed"])

    def test_11_ast_scanner_catches_forbidden_import_and_imputation(self) -> None:
        bundle_root = Path(__file__).resolve().parents[1]
        py_files = sorted(list((bundle_root / "src").glob("*.py")) + list((bundle_root / "tests").glob("*.py")))
        clean = scan_python_sources_ast_strict(py_files)
        self.assertTrue(clean["passed"], msg=str(clean))

        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "bad_imp.py"
            p1.write_text("import " + "data_adapter\n", encoding="utf-8")
            r1 = scan_python_sources_ast_strict([p1])
            self.assertFalse(r1["zero_forbidden_imports"])

            p2 = Path(td) / "bad_nan.py"
            p2.write_text("import numpy as np\nx = np." + "nanmedian([1.0, 2.0])\n", encoding="utf-8")
            r2 = scan_python_sources_ast_strict([p2])
            self.assertFalse(r2["zero_imputation_calls"])

    def test_12_sys_modules_isolation_guard(self) -> None:
        res = assert_zero_forbidden_modules_loaded(context="unit_test")
        self.assertTrue(res["passed"])
        with self.assertRaises(E02ContractError):
            assert_zero_forbidden_modules_loaded({"sys": object(), "quant_lib.sub": object()})


@unittest.skipUnless(HAS_NUMPY, "NumPy required for vectorized BLAS math tests")
class TestE02Step1VectorizedMath(unittest.TestCase):
    def test_13_zero_imputation_refuses_nan_and_inf(self) -> None:
        ok = np.array([[1.0, -2.0], [0.5, 3.0]], dtype=np.float64)
        self.assertEqual(vmath.assert_all_finite_no_imputation(ok).shape, (2, 2))
        for bad_v in (np.nan, np.inf, -np.inf):
            arr = ok.copy()
            arr[0, 1] = bad_v
            with self.assertRaises(ImputationForbiddenError):
                vmath.assert_all_finite_no_imputation(arr)

    def test_14_candidate_pool_blocks_homologous_proxies(self) -> None:
        clean = vmath.assert_candidate_names_free_of_v1_proxies(["K_phys__wick_asym_cur", "S_compact_16D__ma20_dist"])
        self.assertEqual(len(clean), 2)
        for bad in ("K_phys__atr_ratio_14_60", "K_phys__range_compression_5_20", "K_phys__gap_abs_mean5", "S_compact_16D__range_atr", "R__side"):
            with self.assertRaises(HomologousProxyLeakError):
                vmath.assert_candidate_names_free_of_v1_proxies(["K_phys__wick_asym_cur", bad])

    def test_15_obs_e02_02_single_tf_vs_dual_tf_full_rank_dedup(self) -> None:
        rng = np.random.Generator(np.random.PCG64(42))
        n = 300
        b = rng.normal(0.0, 1.0, size=n)
        q = rng.normal(0.0, 1.0, size=n)
        w = np.ones(n, dtype=np.float64)
        sl = rng.uniform(0.5, 2.0, size=n)
        fl = (rng.uniform(0, 1, size=n) > 0.5).astype(np.float64)
        fr = rng.uniform(0.02, 0.10, size=n)

        # Single-TF (`30m` only): zero `tf_is_*` or `tf_*__x__*` columns kept, full column rank!
        tf_single = np.full(n, "30m", dtype=str)
        sp_s, Z_s = vmath.fit_control_design_spec(
            tf_train=tf_single, b_train=b, q_train=q, weights_train=w, arm_kind="V1_SPLINE",
            tf_vocab=("30m", "60m", "240m"), native_sl_train=sl, use_floor_train=fl, friction_ratio_train=fr,
        )
        self.assertEqual(sp_s.tf_nonref_levels, ())
        self.assertTrue(all("tf_" not in c for c in sp_s.kept_col_names))
        self.assertEqual(int(np.linalg.matrix_rank(Z_s)), Z_s.shape[1])

        # Dual-TF (`10m` & `15m`): keeps `tf_is_15m` and non-degenerate `tf_15m__x__*` interactions at full column rank!
        tf_dual = np.where(np.arange(n) % 2 == 0, "10m", "15m")
        sp_d, Z_d = vmath.fit_control_design_spec(
            tf_train=tf_dual, b_train=b, q_train=q, weights_train=w, arm_kind="V1_SPLINE",
            tf_vocab=("10m", "15m"), native_sl_train=sl, use_floor_train=fl, friction_ratio_train=fr,
        )
        self.assertEqual(sp_d.tf_nonref_levels, ("15m",))
        self.assertIn("tf_is_15m", sp_d.kept_col_names)
        self.assertTrue(any(c.startswith("tf_15m__x__") for c in sp_d.kept_col_names))
        self.assertEqual(int(np.linalg.matrix_rank(Z_d)), Z_d.shape[1])

    def test_16_quadratic_cluster_bootstrap_auc_matches_naive_draw_loop_to_1e_14(self) -> None:
        rng = np.random.Generator(np.random.PCG64(20261216))
        n = 180
        y = rng.integers(0, 2, size=n).astype(np.float64)
        # Include exact ties to stress tie handling!
        scores = np.round(rng.normal(0.0, 1.0, size=n), 1)
        weights = rng.uniform(0.25, 1.0, size=n)
        clusters = np.asarray([f"CL_{i % 15:02d}" for i in range(n)], dtype=str)

        g_inv, mult = vmath.build_cluster_mult_matrix_pcg64(clusters, draws=200, seed=99)
        fast_aucs = vmath.fast_quadratic_cluster_boot_auc_1yr(y, scores, weights, g_inv, mult)

        naive_aucs = np.empty(200, dtype=np.float64)
        for d in range(200):
            w_eff = weights * mult[d, g_inv].astype(np.float64)
            naive_aucs[d] = vmath.weighted_roc_auc_vec(y, scores, w_eff)

        max_diff = float(np.nanmax(np.abs(fast_aucs - naive_aucs)))
        self.assertLessEqual(max_diff, 1e-14)

    def test_17_batch_ridge_residualizer_and_ascii_tiebreak_topk(self) -> None:
        rng = np.random.Generator(np.random.PCG64(7))
        n = 200
        Z_ctrl = rng.standard_normal((n, 4))
        col_a = 0.8 * Z_ctrl[:, 0] + rng.normal(0.0, 0.2, size=n)
        col_sig = rng.standard_normal(n)
        # Exact duplicate signal under two names to test deterministic ASCII ascending tiebreak!
        X_cand = np.column_stack([col_a, col_sig, col_sig.copy(), rng.standard_normal(n)])
        w = np.ones(n, dtype=np.float64)
        names = ("cand_collinear", "cand_zeta_tie", "cand_alpha_tie", "cand_noise")

        res_tr, _, r2_vec = vmath.fit_apply_weighted_ridge_batch(Z_ctrl, X_cand, w)
        self.assertGreater(float(r2_vec[0]), 0.85)
        self.assertLess(float(r2_vec[1]), 0.10)

        y_resid = 0.6 * res_tr[:, 1] + rng.normal(0.0, 0.1, size=n)
        _, sel_names, _ = vmath.select_sparse_topk_by_weighted_corr(res_tr, y_resid, w, names, k_max=2)
        self.assertEqual(sel_names[0], "cand_alpha_tie")
        self.assertEqual(sel_names[1], "cand_zeta_tie")

    def test_18_irls_logistic_convergence_and_prediction_bounds(self) -> None:
        rng = np.random.Generator(np.random.PCG64(123))
        n = 250
        X = rng.standard_normal((n, 5))
        p_true = vmath.sigmoid_vec(-0.2 + 0.9 * X[:, 0] - 0.7 * X[:, 1])
        y = (rng.uniform(0.0, 1.0, size=n) < p_true).astype(np.float64)
        w = rng.uniform(0.2, 1.0, size=n)
        beta, conv, _ = vmath.fit_weighted_l2_logistic_vec(X, y, w, c_reg=0.3)
        self.assertTrue(conv)
        preds = vmath.predict_logistic_vec(beta, X)
        self.assertTrue(bool(np.all((preds > 0.0) & (preds < 1.0))))
        self.assertGreater(vmath.weighted_roc_auc_vec(y, preds, w), 0.70)

    def test_19_synthetic_p1_positive_vs_n2_null_separation(self) -> None:
        ds_n2, y_n2, _, _ = vmath.generate_formal_scale_synthetic_dataset("N2", 20261216, waves_per_year=80)
        res_n2 = vmath.run_e02_full_replication(ds_n2, y_n2, boot_draws=1000, boot_seed=11)
        ds_p1, y_p1, _, _ = vmath.generate_formal_scale_synthetic_dataset("P1", 20261216, waves_per_year=80, p1_beta_shape=0.55)
        res_p1 = vmath.run_e02_full_replication(ds_p1, y_p1, boot_draws=1000, boot_seed=11)
        self.assertGreater(res_p1["gate"]["mean_4yr_delta_auc"], res_n2["gate"]["mean_4yr_delta_auc"] + 0.02)

    def test_20_v3a_equal_length_wave_permutation_high_exchangeability_at_500w(self) -> None:
        ds_n3, y_n3, _, _ = vmath.generate_formal_scale_synthetic_dataset("N3", 20261216, waves_per_year=500)
        v3a = vmath.run_v3a_equal_length_wave_permutation_vec(ds_n3, y_n3, 777, use_sync_block_in_stratum=True)
        self.assertEqual(v3a["status"], "OK")
        self.assertGreaterEqual(v3a["exchangeable_weight_share"], 0.80)
        self.assertTrue(v3a["obs03_donor_audit"]["passed"])


if __name__ == "__main__":
    unittest.main()
