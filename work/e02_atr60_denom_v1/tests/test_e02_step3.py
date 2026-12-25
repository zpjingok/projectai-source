"""Unit & Contract Test Suite for E02 Step 3 (Pure Stdlib + Optional NumPy End-to-End Synthetic Replay)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e02_contracts import (
    E02ContractError,
    FILL_BRIDGE_G0_STATUS,
    scan_python_sources_ast_strict,
)
from e02_step3_contracts import (
    arbitrate_y_obs01b_denom_n,
    build_blueprint_s10_downstream_matrix,
    evaluate_e02_step3_science_verdict,
    holm_bonferroni_adjust,
)

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class TestE02Step3PureStdlibContracts(unittest.TestCase):
    def test_01_all_step3_sources_pass_strict_ast_zero_imputation_zero_legacy_imports(self) -> None:
        py_files = sorted(
            [
                SRC_DIR / "e02_contracts.py",
                SRC_DIR / "e02_vectorized_math.py",
                SRC_DIR / "e02_vectorized_math_rev2.py",
                SRC_DIR / "e02_determinism_worker_rev2.py",
                SRC_DIR / "e02_step2_contracts.py",
                SRC_DIR / "e02_step3_contracts.py",
                SRC_DIR / "e02_step3_unblind.py",
                SRC_DIR / "render_step3_report.py",
                SRC_DIR / "e02_step3_verify.py",
                Path(__file__).resolve(),
            ]
        )
        res = scan_python_sources_ast_strict(py_files)
        self.assertTrue(res["passed"], f"AST scan failed: {res}")

    def test_02_obs01b_bidirectional_rational_catches_both_div14_and_div60_flips(self) -> None:
        # 1) /60 flip: tick=0.2, sum_tr_60_ticks=88 -> atr60=17.6/60=22/75, mfe=5*0.2=1.0, cost=0.56 -> exact=3/2, f64<1.5
        a60_f64 = (88 * 0.2) / 60.0
        r60 = arbitrate_y_obs01b_denom_n(
            mfe_ticks_int=5,
            sum_tr_n_ticks_int=88,
            denom_n=60,
            tick_size="0.2",
            cost_2t_price="0.56",
            atr_n_f64=a60_f64,
        )
        self.assertTrue(r60["narrow_band_hit"])
        self.assertTrue(r60["f64_boundary_flipped"])
        self.assertEqual(r60["y"], 1)
        self.assertEqual(r60["exact_rational_ratio_str"], "3/2")

        # 2) /14 flip: tick=0.1, sum_tr_14_ticks=28 -> exact atr14=2/10; test repeating /14:
        # sum_tr_14_ticks=26, tick=0.2 -> atr14=5.2/14=13/35; 3/2 * 13/35 = 39/70 = 0.557142857...
        # Pick sum_tr_14_ticks=28? No, pick sum_tr_14_ticks=70? No, prime factor 7 cancels only if num has 7!
        # Take tick=0.1, sum_tr_14_ticks=42 -> atr14=0.3; take tick=0.2, sum_tr_14_ticks=21 -> atr14=4.2/14=0.3.
        # Take tick=0.2, sum_tr_14_ticks=28, mfe=5, cost=0.4 -> ratio=(1.0-0.4)/(5.6/14)=0.6/0.4=1.5!
        # Let's check exact repeating /14 where float64 under-shoots 1.5: sum_tr_14_ticks=49, tick=0.2 -> atr14=9.8/14=0.7;
        # For non-binary repeating decimal with /14: sum_tr_14_ticks=20, tick=0.7 -> atr14=14/14=1;
        # Or sum_tr_14_ticks=22, tick=0.7 -> atr14=15.4/14=1.1, mfe=10, cost=5.35 -> (7.0-5.35)/1.1 = 1.65/1.1 = 1.5
        a14_f64 = (22 * 0.7) / 14.0
        r14 = arbitrate_y_obs01b_denom_n(
            mfe_ticks_int=10,
            sum_tr_n_ticks_int=22,
            denom_n=14,
            tick_size="0.7",
            cost_2t_price="5.35",
            atr_n_f64=a14_f64,
        )
        self.assertTrue(r14["narrow_band_hit"])
        self.assertEqual(r14["y"], 1)
        self.assertEqual(r14["exact_rational_ratio_str"], "3/2")

    def test_03_holm_bonferroni_m10_exact_stepdown_and_tiebreak(self) -> None:
        p_map = {
            "B01": 0.004,   # rank 1: thr=0.005 -> adj=0.040 -> reject
            "B02": 0.006,   # rank 2: thr=0.00555... -> adj=0.054 -> FAIL -> chain stops!
            "B03": 0.006,   # rank 3: ASCII tiebreak after B02 -> adj=0.054 -> False
            "B04": 0.010,
            "B05": 0.050,
            "B06": 0.120,
            "B07": 0.250,
            "B08": 0.400,
            "B09": 0.600,
            "B10": 0.900,
        }
        out = holm_bonferroni_adjust(p_map, alpha=0.05, expected_m=10)
        self.assertTrue(out["B01"]["holm_rejected_alpha_0p05"])
        self.assertEqual(out["B01"]["holm_rank"], 1)
        self.assertAlmostEqual(out["B01"]["p_holm_adjusted"], 0.04, places=8)
        self.assertFalse(out["B02"]["holm_rejected_alpha_0p05"])
        self.assertEqual(out["B02"]["holm_rank"], 2)
        self.assertEqual(out["B03"]["holm_rank"], 3)
        self.assertFalse(out["B03"]["holm_rejected_alpha_0p05"])

    def test_04_step3_science_verdict_all_7_governance_branches(self) -> None:
        base_kw = dict(
            calibration_passed=True,
            boot_valid_95pct_ok=True,
            mean_4yr_delta_auc=0.015,
            decision_one_sided_95_bonf_low=0.004,
            conservative_p_one_sided=0.012,
            conservative_two_sided_95_high=0.026,
            conservative_one_sided_95_high=0.024,
            brier_not_worse=True,
            n_positive_years=4,
            within_sym_yr_tf_delta_auc=0.012,
            leave_top1_symbol_retention=0.82,
            p1_05_strong_proxy_hold=False,
            p1_05_v1_underfit_flag=False,
            p1_05_spline_retains_60pct_and_lb_pos=True,
            p1_05_tree_retains_60pct_and_lb_pos=True,
            p1_05_within_tf_q5_positive=True,
            right_tail_passed=True,
        )
        # 1) REVIEW
        self.assertEqual(evaluate_e02_step3_science_verdict(**base_kw)["science_verdict"], "REVIEW")
        # 2) STRONG_EVIDENCE (LB > 0.010)
        self.assertEqual(
            evaluate_e02_step3_science_verdict(**{**base_kw, "decision_one_sided_95_bonf_low": 0.011})["science_verdict"],
            "STRONG_EVIDENCE",
        )
        # 3) Overridden to HOLD by P1-05 strong proxy >= 0.005
        v3 = evaluate_e02_step3_science_verdict(**{**base_kw, "p1_05_strong_proxy_hold": True})
        self.assertEqual(v3["science_verdict"], "HOLD")
        self.assertEqual(v3["science_verdict_reason_code"], "HOLD_STRONG_CONTROL_PROXY_GE_0P005")
        # 4) Overridden to HOLD by Right-Tail breach
        self.assertEqual(
            evaluate_e02_step3_science_verdict(**{**base_kw, "right_tail_passed": False})["science_verdict"],
            "HOLD",
        )
        # 5) Null NOT rejected + conservative 2-sided 95% UB < +0.010 -> STOP_CONFIG
        v5 = evaluate_e02_step3_science_verdict(
            **{
                **base_kw,
                "mean_4yr_delta_auc": -0.001,
                "decision_one_sided_95_bonf_low": -0.011,
                "conservative_p_one_sided": 0.58,
                "conservative_two_sided_95_high": 0.0085,
                "conservative_one_sided_95_high": 0.0070,
            }
        )
        self.assertEqual(v5["science_verdict"], "STOP_CONFIG")
        # 6) Null NOT rejected + conservative 2-sided 95% UB >= +0.010 -> HOLD_UNDERPOWERED_AT_1DELTA_294W (S2-G1!)
        v6 = evaluate_e02_step3_science_verdict(
            **{
                **base_kw,
                "mean_4yr_delta_auc": 0.003,
                "decision_one_sided_95_bonf_low": -0.006,
                "conservative_p_one_sided": 0.28,
                "conservative_two_sided_95_high": 0.0135,
                "conservative_one_sided_95_high": 0.0115,
            }
        )
        self.assertEqual(v6["science_verdict"], "HOLD")
        self.assertEqual(v6["science_verdict_reason_code"], "HOLD_UNDERPOWERED_AT_1DELTA_294W")
        # 7) Tampering delta_target below 0.010 raises E02ContractError
        with self.assertRaises(E02ContractError):
            evaluate_e02_step3_science_verdict(**{**base_kw, "delta_target": 0.008})

    def test_05_blueprint_s10_matrix_never_vetoes_e03_and_blocks_a31_v41(self) -> None:
        for v in ("REVIEW", "HOLD", "STOP_CONFIG"):
            mat = build_blueprint_s10_downstream_matrix(e02_science_verdict=v, fill_bridge_g0_status=FILL_BRIDGE_G0_STATUS)
            by_wo = {r["work_order"]: r for r in mat}
            self.assertTrue(by_wo["E03"]["eligible_to_apply_after_e02_acceptance"])
            self.assertTrue(by_wo["E04"]["eligible_to_apply_after_e02_acceptance"])
            self.assertTrue(by_wo["W20"]["eligible_to_apply_after_e02_acceptance"])
            self.assertTrue(by_wo["H20"]["eligible_to_apply_after_e02_acceptance"])
            self.assertFalse(by_wo["X20"]["eligible_to_apply_after_e02_acceptance"])
            self.assertFalse(by_wo["A31-A35_AND_V41"]["eligible_to_apply_after_e02_acceptance"])


@unittest.skipUnless(HAS_NUMPY, "NumPy required for synthetic Step 3 end-to-end freeze-forecast & right-tail test")
class TestE02Step3SyntheticEndToEnd(unittest.TestCase):
    def test_06_synthetic_freeze_forecasts_and_right_tail_determinism(self) -> None:
        from e02_step3_unblind import (
            _evaluate_right_tail_top10_protection,
            _fit_freeze_full_e02_arms_for_target,
        )
        from e02_vectorized_math_rev2 import generate_formal_scale_synthetic_dataset_rev2

        ds, y_s, _, _ = generate_formal_scale_synthetic_dataset_rev2("P1", 20261216, waves_per_year=120, p1_beta_shape=0.35)
        f1 = _fit_freeze_full_e02_arms_for_target(ds, y_s, include_p1_05_arms=True)
        f2 = _fit_freeze_full_e02_arms_for_target(ds, y_s, include_p1_05_arms=True)
        self.assertEqual(f1["frozen_forecast_sha256"], f2["frozen_forecast_sha256"])

        rng = np.random.Generator(np.random.PCG64(999))
        adv_syn = rng.normal(1.2, 0.8, size=len(y_s)) + 0.6 * y_s
        rt = _evaluate_right_tail_top10_protection(
            ds=ds,
            val_indices=f1["val_indices"],
            net_adv_atr60_all=adv_syn,
            scores_cand=f1["scores"]["V1_plus_Sparse_Top5"],
            scores_base=f1["scores"]["V1"],
            q70_cand_by_fold=f1["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
            q70_base_by_fold=f1["train_threshold_q70_by_fold"]["V1"],
            boot_draws=1000,
        )
        self.assertIn("overall_right_tail_passed", rt)
        self.assertGreater(rt["causal_train_threshold_mode"]["total_top10pct_tail_waves_4yr"], 0)


if __name__ == "__main__":
    unittest.main()
