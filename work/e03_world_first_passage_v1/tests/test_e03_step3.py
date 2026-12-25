"""Pure-Stdlib Contract Unit Tests for E03 Step 3 (`S3-G1 .. S3-G5`)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from e03_contracts import E03ContractError  # noqa: E402
from e03_step3_contracts import (  # noqa: E402
    build_e03_blueprint_s10_downstream_matrix,
    evaluate_ambiguity_direction_flip,
    evaluate_e03_step3_science_verdict,
    holm_bonferroni_adjust,
    scan_e03_step3_haz01_and_isolation_ast,
)


class TestE03Step3PureStdlibContracts(unittest.TestCase):
    def test_01_holm_bonferroni_step_down_m10(self) -> None:
        pvals = {f"B{i:02d}": v for i, v in enumerate([0.004, 0.0055, 0.02, 0.10, 0.25, 0.40, 0.55, 0.70, 0.85, 0.99])}
        res = holm_bonferroni_adjust(pvals, alpha=0.05, expected_m=10)
        self.assertTrue(res["B00"]["holm_rejected_alpha_0p05"])
        self.assertTrue(res["B01"]["holm_rejected_alpha_0p05"])  # 0.0055 <= 0.05/9 = 0.00555556
        self.assertFalse(res["B02"]["holm_rejected_alpha_0p05"])
        self.assertAlmostEqual(res["B00"]["p_holm_adjusted"], 0.04, places=6)
        self.assertAlmostEqual(res["B01"]["p_holm_adjusted"], 0.0495, places=6)

    def test_02_ambiguity_direction_flip_detector(self) -> None:
        ok = evaluate_ambiguity_direction_flip(
            mode_drop_delta_auc=-0.0031,
            mode_pos1_delta_auc=-0.0029,
            mode_neg0_delta_auc=-0.0030,
        )
        self.assertFalse(ok["direction_flipped"])
        self.assertTrue(ok["ambiguous_sensitivity_no_flip"])

        bad = evaluate_ambiguity_direction_flip(
            mode_drop_delta_auc=0.0002,
            mode_pos1_delta_auc=-0.0001,
            mode_neg0_delta_auc=0.0001,
        )
        self.assertTrue(bad["direction_flipped"])
        self.assertFalse(bad["ambiguous_sensitivity_no_flip"])

    def test_03_e03_step3_verdict_all_5_branches(self) -> None:
        base_kwargs = dict(
            calibration_passed=True,
            boot_valid_95pct_ok=True,
            mean_4yr_delta_auc=0.015,
            decision_one_sided_95_bonf_low=0.004,
            conservative_one_sided_95_high=0.025,
            conservative_two_sided_95_high=0.028,
            conservative_p_one_sided=0.004,
            brier_not_worse=True,
            n_positive_years=4,
            within_sym_yr_tf_delta_auc=0.012,
            leave_top1_symbol_retention=0.80,
            ambiguous_sensitivity_no_flip=True,
            p1_05_strong_proxy_hold=False,
            p1_05_v1_underfit_flag=False,
            p1_05_spline_retains_60pct_and_lb_pos=True,
            p1_05_tree_retains_60pct_and_lb_pos=True,
            p1_05_within_tf_q5_positive=True,
            right_tail_passed=True,
            eb_ni_passed_both_modes=True,
            eb_worsened_stop_any_mode=False,
            eb_worst_point_diff=-0.003,
            eb_worst_one_sided_95_ub=0.005,
            rclip_ni_passed_both_modes=True,
            rclip_worsened_stop_any_mode=False,
            rclip_worst_point_diff=0.04,
            rclip_worst_one_sided_95_lb=-0.02,
        )
        # 1) REVIEW when all 5 gates pass
        v_rev = evaluate_e03_step3_science_verdict(**base_kwargs)
        self.assertEqual(v_rev["science_verdict"], "REVIEW")

        # 2) STRONG_EVIDENCE when 1s LB > 0.010
        v_str = evaluate_e03_step3_science_verdict(**{**base_kwargs, "decision_one_sided_95_bonf_low": 0.011})
        self.assertEqual(v_str["science_verdict"], "STRONG_EVIDENCE")

        # 3) STOP_CONFIG when EB worsens even if G1 is strong!
        v_eb = evaluate_e03_step3_science_verdict(**{**base_kwargs, "eb_worsened_stop_any_mode": True, "eb_ni_passed_both_modes": False, "eb_worst_one_sided_95_ub": 0.022})
        self.assertEqual(v_eb["science_verdict"], "STOP_CONFIG")
        self.assertEqual(v_eb["science_verdict_reason_code"], "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED")

        # 4) HOLD when AMBIGUOUS_SAME_BAR flips direction
        v_amb = evaluate_e03_step3_science_verdict(**{**base_kwargs, "ambiguous_sensitivity_no_flip": False})
        self.assertEqual(v_amb["science_verdict"], "HOLD")
        self.assertEqual(v_amb["science_verdict_reason_code"], "HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP")

        # 5) HOLD underpowered at 294w when non-significant and 1s UB >= 0.010
        v_hold = evaluate_e03_step3_science_verdict(
            **{
                **base_kwargs,
                "mean_4yr_delta_auc": -0.001,
                "decision_one_sided_95_bonf_low": -0.014,
                "conservative_one_sided_95_high": 0.012,
                "conservative_two_sided_95_high": 0.015,
                "conservative_p_one_sided": 0.56,
            }
        )
        self.assertEqual(v_hold["science_verdict"], "HOLD")
        self.assertEqual(v_hold["science_verdict_reason_code"], "HOLD_UNDERPOWERED_AT_1DELTA_294W")

        # 6) STOP_CONFIG below delta with power when non-significant and 1s UB < 0.010 and NI passed
        v_stop = evaluate_e03_step3_science_verdict(
            **{
                **base_kwargs,
                "mean_4yr_delta_auc": -0.004,
                "decision_one_sided_95_bonf_low": -0.016,
                "conservative_one_sided_95_high": 0.008,
                "conservative_two_sided_95_high": 0.0095,
                "conservative_p_one_sided": 0.72,
            }
        )
        self.assertEqual(v_stop["science_verdict"], "STOP_CONFIG")
        self.assertEqual(v_stop["science_verdict_reason_code"], "STOP_CONFIG_BELOW_DELTA_WITH_POWER")

        # 7) Reject delta_target tampering
        with self.assertRaises(E03ContractError):
            evaluate_e03_step3_science_verdict(**{**base_kwargs, "delta_target": 0.008})

    def test_04_downstream_s10_matrix_keeps_fill_bridge_blocked(self) -> None:
        m_rev = build_e03_blueprint_s10_downstream_matrix(e03_science_verdict="REVIEW")
        by_wo = {r["work_order"]: r for r in m_rev}
        self.assertTrue(by_wo["X20"]["eligible_to_apply_after_e03_acceptance"])
        self.assertFalse(by_wo["A31_A35_AND_V41"]["eligible_to_apply_after_e03_acceptance"])

        m_hold = build_e03_blueprint_s10_downstream_matrix(e03_science_verdict="HOLD")
        by_wo_h = {r["work_order"]: r for r in m_hold}
        self.assertFalse(by_wo_h["X20"]["eligible_to_apply_after_e03_acceptance"])
        self.assertTrue(by_wo_h["E04"]["eligible_to_apply_after_e03_acceptance"])

    def test_05_ast_step3_source_isolation_blocks_archive_reopen(self) -> None:
        with tempfile.TemporaryDirectory(prefix="e03_s3_ast_") as td:
            p = Path(td) / "e03_step3_unblind.py"
            p.write_text('X = "market-data/tq-pro-archive/foo.parquet"\n', encoding="utf-8")
            res = scan_e03_step3_haz01_and_isolation_ast([p])
            self.assertFalse(res["passed"])


if __name__ == "__main__":
    unittest.main()
