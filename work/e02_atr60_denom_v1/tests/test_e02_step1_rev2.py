"""Unit & Contract Test Suite for E02 Step 1 Rev.2 (`work/e02_atr60_denom_v1/tests/test_e02_step1_rev2.py`).

Covers all pure-stdlib governance contracts plus dedicated mathematical & regression tests for
Gemini findings `REV-S1-01`, `REV-S1-02`, `REV-S1-03`, and `REV-S1-04`.
Zero external market-data or `d_only_cache/` disk I/O; runs standalone after extracting `E02_STEP1_REV2_REVIEW.zip`.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e02_contracts import (
    BlindYViolationError,
    D_CUTOFF_SHANGHAI_SEC,
    E02ContractError,
    FormalNamespaceLockedError,
    STEP2_FORMAL_RESERVED_NAMESPACE,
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
    import scipy  # noqa: F401
    import sklearn  # noqa: F401
    import e02_vectorized_math as vmath
    import e02_vectorized_math_rev2 as vmath2

    HAS_SCI_STACK = True
except ImportError:
    HAS_SCI_STACK = False


class TestE02Step1Rev2PureStdlibContracts(unittest.TestCase):
    def test_01_all_bundle_python_sources_pass_strict_ast_zero_imputation_and_imports(self) -> None:
        bundle_root = Path(__file__).resolve().parents[1]
        py_files = sorted(list((bundle_root / "src").glob("*.py")) + list((bundle_root / "tests").glob("*.py")))
        self.assertGreaterEqual(len(py_files), 8)
        res = scan_python_sources_ast_strict(py_files)
        self.assertTrue(res["passed"], msg=str(res))
        self.assertEqual(res["import_violations"], [])
        self.assertEqual(res["imputation_violations"], [])

    def test_02_step2_formal_seed_namespace_locked_and_wilson_exact_cutoffs(self) -> None:
        with self.assertRaises(FormalNamespaceLockedError):
            derive_e02_seed("N0", 1, namespace=STEP2_FORMAL_RESERVED_NAMESPACE, allow_step2_formal=False)
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"], "PASS")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"], "HOLD")
        self.assertEqual(evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"], "PASS")

    def test_03_blind_y_guard_obs02_and_obs03_contracts(self) -> None:
        with self.assertRaises(BlindYViolationError):
            assert_step1_blind_columns(["event_uid", "Y60"])
        with self.assertRaises(BlindYViolationError):
            assert_step1_blind_columns(["event_uid", "prob_R_full"])
        self.assertTrue(assert_zero_forbidden_modules_loaded(context="rev2_test")["passed"])
        self.assertFalse(compare_cross_arch({"x": 1}, {"x": 1.0})["passed"])
        trace = [
            {
                "recipient_event_id": "E1",
                "recipient_group_id": "G1",
                "recipient_stratum": "2020",
                "donor_event_id": "E2",
                "donor_group_id": "G2",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": D_CUTOFF_SHANGHAI_SEC - 100,
                "row_pos_in_group": 0,
                "donor_row_pos_in_group": 0,
            },
            {
                "recipient_event_id": "E2",
                "recipient_group_id": "G2",
                "recipient_stratum": "2020",
                "donor_event_id": "E1",
                "donor_group_id": "G1",
                "donor_stratum": "2020",
                "donor_maturity_at_ts": D_CUTOFF_SHANGHAI_SEC - 100,
                "row_pos_in_group": 0,
                "donor_row_pos_in_group": 0,
            },
        ]
        self.assertTrue(audit_v3a_donor_trace_sorted(trace, D_CUTOFF_SHANGHAI_SEC, {"E1", "E2"}, {"G1": 1, "G2": 1})["passed"])


@unittest.skipUnless(HAS_SCI_STACK, "NumPy/SciPy/scikit-learn required for Rev.2 statistical harness tests")
class TestE02Step1Rev2StatisticalFixes(unittest.TestCase):
    def test_04_rev_s1_01_one_sided_bonferroni_bound_vs_two_sided_display_and_wave_shared_p1(self) -> None:
        """REV-S1-01: Prove boundary case where two-sided 95% lower bound (`q_0.025 < 0`) would falsely fail
        while true one-sided 95% lower bound (`q_0.05 > 0`, `p_one_sided <= 0.05`) rightly rejects null,
        and verify `calibrate_p1_beta_on_disjoint_design_set_rev2` enforces wave-shared latent shocks.
        """
        rng = np.random.Generator(np.random.PCG64(20261216))
        years = np.repeat(np.array([2020, 2021, 2022, 2023], dtype=np.int64), 400)
        n = len(years)
        syms = np.asarray([f"SYM_{i % 10}" for i in range(n)], dtype=str)
        s30 = np.asarray([f"S_{years[i]}_{i % 20:02d}" for i in range(n)], dtype=str)
        c30 = np.asarray([f"C_{years[i]}_{(i * 11) // n:02d}" for i in range(n)], dtype=str)
        w = np.ones(n, dtype=np.float64)
        z0 = rng.standard_normal(n)
        sig = rng.standard_normal(n)
        y = (rng.uniform(0.0, 1.0, size=n) < vmath.sigmoid_vec(0.6 * z0 + 0.145 * sig)).astype(np.float64)
        p_base = vmath.sigmoid_vec(0.6 * z0)

        # Scan narrow signal weight to find a clean realization with `q_0.025 < 0 < q_0.05`
        hit_boundary = False
        for mult in (0.09, 0.11, 0.125, 0.14, 0.155, 0.17, 0.19):
            p_cand = vmath.sigmoid_vec(0.6 * z0 + mult * sig)
            g_m1 = vmath2.evaluate_4yr_equal_weight_paired_gate_rev2(
                years_arr=years,
                symbols_arr=syms,
                y_arr=y,
                scores_cand=p_cand,
                scores_base=p_base,
                weights_arr=w,
                sym30d_arr=s30,
                cal30d_arr=c30,
                boot_draws=2500,
                boot_seed=77,
                family_m=1,
            )
            self.assertLessEqual(g_m1["display_two_sided_95_low"], g_m1["decision_one_sided_95_bonf_low"] + 1e-12)
            if g_m1["display_two_sided_95_low"] < 0.0 < g_m1["decision_one_sided_95_bonf_low"] and g_m1["conservative_p_one_sided"] <= 0.05:
                self.assertTrue(g_m1["null_rejected_alpha_0p05"])
                hit_boundary = True
                break
        self.assertTrue(hit_boundary, "Expected at least one boundary realization with q_0.025 < 0 < q_0.05")

        # Family size m=2 reduces one-sided quantile from 0.05 to 0.025 (matching two-sided lower bound!)
        g_m2 = vmath2.evaluate_4yr_equal_weight_paired_gate_rev2(
            years_arr=years,
            symbols_arr=syms,
            y_arr=y,
            scores_cand=p_cand,
            scores_base=p_base,
            weights_arr=w,
            sym30d_arr=s30,
            cal30d_arr=c30,
            boot_draws=2500,
            boot_seed=77,
            family_m=2,
        )
        self.assertAlmostEqual(g_m2["decision_one_sided_95_bonf_low"], g_m2["display_two_sided_95_low"], places=12)

        cal_p1 = vmath2.calibrate_p1_beta_on_disjoint_design_set_rev2(20261216, target_delta_auc=0.010, waves_per_year=600)
        self.assertTrue(cal_p1["wave_shared_latent_enforced"])
        self.assertLessEqual(cal_p1["abs_error"], 0.001)
        self.assertTrue(cal_p1["theoretical_500w_power_assessment"]["delta_threshold_untouched"])

    def test_05_rev_s1_02_nonlinear_and_step_confounding_and_p1_05_interception(self) -> None:
        """REV-S1-02: Verify `generate_formal_scale_synthetic_dataset_rev2` injects residual nonlinear `q`
        & `240m` step confounding into `X_cand`, causing smooth `V1` underfit on `N2_STEP` that is
        intercepted by `run_p1_05_attribution_audit_rev2`, whereas true `P1` morphology signal passes `P1-05`!
        """
        ds_step, y_step, _, _ = vmath2.generate_formal_scale_synthetic_dataset_rev2("N2_STEP", 20261218, waves_per_year=240)
        step_ind = ((ds_step.q < -0.65) & (ds_step.tfs == "240m")).astype(np.float64)
        corr_nl0 = abs(float(np.corrcoef(ds_step.X_cand[:, 2], ds_step.q)[0, 1]))
        corr_step = abs(float(np.corrcoef(ds_step.X_cand[:, 4], step_ind)[0, 1]))
        self.assertGreater(corr_nl0, 0.35, "cand_morph_nl_q_0 must be coupled with q")
        self.assertGreater(corr_step, 0.45, "cand_morph_step_240 must be coupled with 1{q<-0.65 & TF==240m}")

        aud_step = vmath2.run_p1_05_attribution_audit_rev2(ds_step, y_step, boot_draws=1500, boot_seed=31)
        self.assertNotEqual(aud_step["p1_05_attribution_verdict"], "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION")

        # Adversarial non-separable opposite-corner TF x q step: smooth V1 falsely promotes G1, and P1-05 actively blocks into HOLD!
        ds_opp, y_opp, _ = vmath2.generate_adversarial_nonseparable_step_dataset_rev2(20261218, waves_per_year=240)
        aud_opp = vmath2.run_p1_05_attribution_audit_rev2(ds_opp, y_opp, boot_draws=1500, boot_seed=31)
        self.assertTrue(aud_opp["v1_shape_full_g1_promoted"], msg=str(aud_opp))
        self.assertTrue(aud_opp["v1_underfit_flag_ge_0p005"], msg=str(aud_opp))
        self.assertTrue(str(aud_opp["p1_05_attribution_verdict"]).startswith("HOLD_"), msg=str(aud_opp))

        # Contrast with true morphology signal P1 (strong beta=0.42): retains >=60% on V1_spline & V_vol_tree and passes P1-05!
        ds_p1, y_p1, _, _ = vmath2.generate_formal_scale_synthetic_dataset_rev2("P1", 20261218, waves_per_year=240, p1_beta_shape=0.42)
        aud_p1 = vmath2.run_p1_05_attribution_audit_rev2(ds_p1, y_p1, boot_draws=1500, boot_seed=31)
        self.assertEqual(aud_p1["p1_05_attribution_verdict"], "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION", msg=str(aud_p1))
        self.assertFalse(aud_p1["strong_control_proxy_hold_flag_ge_0p005"])

    def test_06_rev_s1_03_wave_purged_v3b_crossfit_and_mehler_binary_icc_inversion(self) -> None:
        """REV-S1-03: Verify `cross_fit_v1_baseline_probs_for_v3b_rev2` purges boundary-spanning waves/maturity
        and `calibrate_v3b_latent_shares_from_binary_residuals_rev2` inverts attenuated binary residual correlations
        back to latent normal variance shares `(v_wave, v_block)` and passes `verify_v3b_dependency_reproduction_rev2`.
        """
        ds_n3, y_n3, _, _ = vmath2.generate_formal_scale_synthetic_dataset_rev2("N3", 20261221, waves_per_year=300)
        # Deliberately force a wave at end of 2018 to share natural_wave_id with first wave of 2019 AND cross 2019-01-01 maturity!
        w_mut = ds_n3.wave_ids.copy()
        eff_mut = ds_n3.effective_end_ts.copy()
        idx_2018_last = int(np.flatnonzero(ds_n3.years == 2018)[-1])
        idx_2019_first = int(np.flatnonzero(ds_n3.years == 2019)[0])
        w_mut[idx_2018_last] = w_mut[idx_2019_first]
        eff_mut[idx_2018_last - 1] = vmath.YEAR_START_SHANGHAI_TS[2019] + 7200

        ds_mut = vmath2.PreparedPipelineDatasetRev2(
            **{
                **ds_n3.__dict__,
                "wave_ids": w_mut,
                "effective_end_ts": eff_mut,
            }
        )
        p_cf, cf_audit = vmath2.cross_fit_v1_baseline_probs_for_v3b_rev2(ds_mut, y_n3)
        self.assertTrue(cf_audit["zero_shared_natural_wave_id"])
        self.assertTrue(cf_audit["zero_maturity_or_embargo_breach"])
        self.assertGreaterEqual(cf_audit["total_boundary_rows_purged"], 2)

        icc = vmath2.calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_mut, y_n3, p_cf)
        self.assertTrue(icc["shares_sum_to_1"])
        # For N3 (`true v_wave=0.40, v_block=0.20`, total intra-wave latent corr = 0.60), binary correlation is attenuated
        # (~2/pi * asin(0.60) = 0.41), so total calibrated intra-wave latent corr (`v_wave + v_block`) MUST exceed raw binary corr!
        self.assertGreater(
            icc["calibrated_total_intra_wave_latent_corr"],
            icc["observed_binary_residual_corr_wave"] + 0.10,
        )
        self.assertGreater(icc["calibrated_latent_v_block"], icc["observed_binary_residual_corr_block"] + 0.02)
        self.assertAlmostEqual(icc["calibrated_latent_v_wave"], 0.40, delta=0.10)

        rep_chk = vmath2.verify_v3b_dependency_reproduction_rev2(ds_mut, p_cf, icc, n_check_draws=20, seed=909)
        self.assertTrue(rep_chk["dependency_reproduced_ok"], msg=str(rep_chk))
        self.assertEqual(rep_chk["status"], "OK")

    def test_07_rev_s1_04_raw_q_exp_proxy_and_shallow_tree_budget_symmetry(self) -> None:
        """REV-S1-04: Verify `exp(q)` is computed on raw `q_raw = log(ATR14/ATR60)` BEFORE standardization
        (differs from `exp(q_std)` whenever `std(q_raw) != 1`), `V1_SPLINE_PLUS_PROXY` is full-rank, and
        `fit_predict_shallow_tree_control_rev2` enforces fixed shallow-tree hyperparameter symmetry.
        """
        rng = np.random.Generator(np.random.PCG64(88))
        n = 320
        b_raw = rng.normal(-4.2, 0.30, size=n)
        q_raw = rng.normal(-0.15, 0.28, size=n)  # realistic narrow std(q_raw) = 0.28 != 1.0!
        tf_arr = np.where(np.arange(n) % 2 == 0, "10m", "15m")
        w = np.ones(n, dtype=np.float64)

        px_mat, px_names = vmath2.build_raw_explicit_proxy_columns_rev2(tf_arr, q_raw, ("15m",), -0.35, 0.08)
        self.assertEqual(px_names[0], "proxy_exp_q_raw")
        np.testing.assert_allclose(px_mat[:, 0], np.exp(q_raw), rtol=0.0, atol=1e-14)
        q_z = (q_raw - float(np.mean(q_raw))) / float(np.std(q_raw))
        self.assertGreater(float(np.max(np.abs(px_mat[:, 0] - np.exp(q_z)))), 0.50)

        sp_spp, Z_spp = vmath2.fit_control_design_spec_rev2(
            tf_train=tf_arr,
            b_train=b_raw,
            q_train=q_raw,
            weights_train=w,
            arm_kind="V1_SPLINE_PLUS_PROXY",
            tf_vocab=("10m", "15m"),
        )
        self.assertTrue(sp_spp.uses_raw_q_for_exp_proxy)
        self.assertIn("proxy_exp_q_raw", sp_spp.kept_col_names)
        self.assertEqual(int(np.linalg.matrix_rank(Z_spp)), Z_spp.shape[1])

        y = (rng.uniform(0.0, 1.0, size=n) < vmath.sigmoid_vec(1.2 * q_raw)).astype(np.float64)
        cfg = vmath2.ShallowTreeConfigRev2()
        preds_a = vmath2.fit_predict_shallow_tree_control_rev2(Z_spp[:240], y[:240], w[:240], Z_spp[240:], cfg, peer_cfg=cfg)
        preds_b = vmath2.fit_predict_shallow_tree_control_rev2(Z_spp[:240], y[:240], w[:240], Z_spp[240:], cfg, peer_cfg=cfg)
        np.testing.assert_allclose(preds_a, preds_b, rtol=0.0, atol=0.0)

        bad_peer = vmath2.ShallowTreeConfigRev2(max_depth=5)
        with self.assertRaises(E02ContractError) as ctx:
            vmath2.fit_predict_shallow_tree_control_rev2(Z_spp[:240], y[:240], w[:240], Z_spp[240:], cfg, peer_cfg=bad_peer)
        self.assertEqual(ctx.exception.code, "SHALLOW_TREE_BUDGET_ASYMMETRY")


if __name__ == "__main__":
    unittest.main()
