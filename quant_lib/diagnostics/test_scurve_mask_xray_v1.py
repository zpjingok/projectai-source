"""Unit & P0 invariant tests for `quant_lib.diagnostics.scurve_mask_xray_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from quant_lib.diagnostics import scurve_mask_xray_v1 as mxray


class TestScurveMaskXrayV1(unittest.TestCase):
    def _make_synthetic_ohlc(self, n: int = 240, seed: int = 19) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(seed)
        c = np.empty(n, dtype=np.float64)
        c[0] = 3500.0
        for i in range(1, n):
            # Create S-curve-like wave: strong surge -> brief dip -> resume
            if 40 <= i < 52:
                drift = 3.2
            elif 52 <= i < 57:
                drift = -1.6
            elif 57 <= i < 95:
                drift = 2.8
            elif 130 <= i < 146:
                drift = -3.0
            elif 146 <= i < 152:
                drift = 1.4
            elif 152 <= i < 190:
                drift = -2.6
            else:
                drift = 0.05
            c[i] = c[i - 1] + drift + rng.normal(0.0, 1.5)
        o = np.roll(c, 1)
        o[0] = c[0] - 0.5
        sp_u = np.abs(rng.normal(2.0, 0.8, size=n))
        sp_d = np.abs(rng.normal(2.0, 0.8, size=n))
        h = np.maximum(o, c) + sp_u
        l = np.minimum(o, c) - sp_d
        return o, h, l, c

    def test_causal_truncation_and_affine_mirror_scale_invariance(self) -> None:
        o, h, l, c = self._make_synthetic_ohlc(240, seed=19)
        ctx_full = mxray.precompute_scurve_mask_xray_context(o, h, l, c)

        # 1. Causal truncation check
        for cut in (120, 185):
            ctx_cut = mxray.precompute_scurve_mask_xray_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fp, mp in mxray.DEFAULT_PAIRS:
                for sd in (1, -1):
                    for idx in (75, cut - 1):
                        self.assertEqual(
                            mxray.tag_bar_scurve_mask_and_coupled(ctx_full, idx, sd, scale_f=fp, scale_m=mp),
                            mxray.tag_bar_scurve_mask_and_coupled(ctx_cut, idx, sd, scale_f=fp, scale_m=mp),
                        )
                    sigs_full = [
                        x for x in mxray.scan_scale_covariant_coupled_signals(ctx_full, fp, mp, sd, mode="sc_tri")
                        if x < cut
                    ]
                    sigs_cut = mxray.scan_scale_covariant_coupled_signals(ctx_cut, fp, mp, sd, mode="sc_tri")
                    self.assertEqual(sigs_full, sigs_cut)

        # 2. Affine mirror P' = K - P (K = 1e9) & positive scaling P'' = alpha * P (alpha = 3.7)
        k_mirror = 1e9
        o_m, h_m, l_m, c_m = k_mirror - o, k_mirror - l, k_mirror - h, k_mirror - c
        ctx_mir = mxray.precompute_scurve_mask_xray_context(o_m, h_m, l_m, c_m)

        alpha = 3.7
        ctx_scl = mxray.precompute_scurve_mask_xray_context(alpha * o, alpha * h, alpha * l, alpha * c)

        for fp, mp in mxray.DEFAULT_PAIRS:
            for idx in (58, 90, 153, 210):
                for sd in (1, -1):
                    t_orig = mxray.tag_bar_scurve_mask_and_coupled(ctx_full, idx, sd, scale_f=fp, scale_m=mp)
                    t_mir = mxray.tag_bar_scurve_mask_and_coupled(ctx_mir, idx, -sd, scale_f=fp, scale_m=mp)
                    t_scl = mxray.tag_bar_scurve_mask_and_coupled(ctx_scl, idx, sd, scale_f=fp, scale_m=mp)
                    self.assertEqual(t_orig, t_mir, f"Mirror mismatch at ({fp},{mp}) idx={idx} sd={sd}")
                    self.assertEqual(t_orig, t_scl, f"Scale mismatch at ({fp},{mp}) idx={idx} sd={sd}")

    def test_zero_volatility_flat_bars_do_not_divide_by_zero(self) -> None:
        flat = np.full(80, 1000.0, dtype=np.float64)
        ctx = mxray.precompute_scurve_mask_xray_context(flat, flat, flat, flat)
        tag = mxray.tag_bar_scurve_mask_and_coupled(ctx, 60, 1, scale_f=10, scale_m=20)
        self.assertEqual(tag["f_mask"], "F3_FlatFlag")
        self.assertFalse(tag["sc_tri_j"])
        self.assertAlmostEqual(mxray.corridor_scale_factor(10, 20), 1.0, places=12)

    def test_crosstab_report_exact_closure_and_auag_exclusion(self) -> None:
        trades = [
            {
                "sym": "KQ.i@DCE.p",
                "net_2t_r": 4.5,
                "weight_r": 1.0,
                "year_bucket": "H1_2025",
                "bucket": "Bucket_D_FatTail",
                "mask_xray_tags": {
                    "f_mask": "F1_DeepArc",
                    "m_mask": "M2_AccelArch",
                    "cell_3x3": "F1_DeepArc_x_M2_AccelArch",
                    "is_golden_4cell": True,
                    "is_m3_neg_spoon": False,
                    "c1_ratio_ok_j": True,
                    "c2_semivar_ok_j": True,
                    "c3_inflect_ok_j": True,
                    "sc_tri_j": True,
                    "sc_tri_win": True,
                    "micro_goodk_j": True,
                    "sc_tri_goodk_j": True,
                    "sc_tri_goodk_win": True,
                },
            },
            {
                "sym": "KQ.i@SHFE.ni",
                "net_2t_r": -1.05,
                "weight_r": 0.5,
                "year_bucket": "H2_2026",
                "bucket": "Bucket_A_InstantStop",
                "mask_xray_tags": {
                    "f_mask": "F1_DeepArc",
                    "m_mask": "M3_DecelDip",
                    "cell_3x3": "F1_DeepArc_x_M3_DecelDip",
                    "is_golden_4cell": False,
                    "is_m3_neg_spoon": True,
                    "c1_ratio_ok_j": False,
                    "c2_semivar_ok_j": False,
                    "c3_inflect_ok_j": False,
                    "sc_tri_j": False,
                    "sc_tri_win": False,
                    "micro_goodk_j": False,
                    "sc_tri_goodk_j": False,
                    "sc_tri_goodk_win": False,
                },
            },
            {
                "sym": "KQ.i@SHFE.au",
                "net_2t_r": 8.0,
                "weight_r": 1.0,
                "year_bucket": "H2_2026",
                "abcd_bucket": "Bucket_D_FatTail",
                "mask_xray_tags": {},
            },
        ]
        rep = mxray.build_mask_3x3_crosstab_report(trades)
        self.assertEqual(rep["n_trades"], 2)
        self.assertAlmostEqual(rep["total_weighted_2t_r"], 4.5 - 0.525, places=6)
        self.assertEqual(rep["operator_splits"]["SC_Tri_j"]["bucket_d_r_retention_pct"], 100.0)

    def test_d75_ast_no_calendar_or_bigma_or_exit_imports(self) -> None:
        mod_path = Path(mxray.__file__)
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        forbidden_attrs = {"weekday", "isoweekday", "hour", "minute", "max_gap"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, forbidden_attrs)
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("big_ma", node.module)
                self.assertNotIn("exits", node.module)


if __name__ == "__main__":
    unittest.main()
