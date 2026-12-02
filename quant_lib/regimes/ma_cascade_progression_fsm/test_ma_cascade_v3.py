"""Unit & P0 invariant tests for `ma_cascade_v3` (`D-75 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v3 as casc_v3


class TestMaCascadeV3(unittest.TestCase):
    def _synthetic_ohlc(self, n: int = 320, seed: int = 11) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(seed)
        c = np.empty(n, dtype=np.float64)
        c[0] = 3000.0
        for i in range(1, n):
            drift = 0.05 if i < 90 else (2.4 if i < 240 else -2.2)
            c[i] = c[i - 1] + drift + rng.normal(0.0, 1.8)
        o = np.roll(c, 1)
        o[0] = c[0]
        h = np.maximum(o, c) + np.abs(rng.normal(2.2, 0.7, size=n))
        l = np.minimum(o, c) - np.abs(rng.normal(2.2, 0.7, size=n))
        return o, h, l, c

    def test_causal_truncation_zero_diff(self) -> None:
        o, h, l, c = self._synthetic_ohlc(320, seed=19)
        ctx_full = casc_v3.precompute_ma_cascade_v3_context(o, h, l, c)
        for cut in (220, 275):
            ctx_cut = casc_v3.precompute_ma_cascade_v3_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in casc_v3.CASCADE_V3_FORMULATIONS:
                for sd in (1, -1):
                    d_full = casc_v3.scan_ma_cascade_v3_for_side(ctx_full, sd, formulation=fm)
                    d_cut = casc_v3.scan_ma_cascade_v3_for_side(ctx_cut, sd, formulation=fm)
                    np.testing.assert_array_equal(d_full["cascade_state"][:cut], d_cut["cascade_state"])
                    np.testing.assert_array_equal(d_full["is_t25_bridge_60120"][:cut], d_cut["is_t25_bridge_60120"])

    def test_affine_mirror_and_scale_invariance(self) -> None:
        o, h, l, c = self._synthetic_ohlc(320, seed=23)
        ctx_full = casc_v3.precompute_ma_cascade_v3_context(o, h, l, c)

        k_m = 1e9
        ctx_mir = casc_v3.precompute_ma_cascade_v3_context(k_m - o, k_m - l, k_m - h, k_m - c)
        alpha = 4.25
        ctx_scl = casc_v3.precompute_ma_cascade_v3_context(alpha * o, alpha * h, alpha * l, alpha * c)

        for fm in casc_v3.CASCADE_V3_FORMULATIONS:
            for sd in (1, -1):
                d_orig = casc_v3.scan_ma_cascade_v3_for_side(ctx_full, sd, formulation=fm)
                d_mir = casc_v3.scan_ma_cascade_v3_for_side(ctx_mir, -sd, formulation=fm)
                d_scl = casc_v3.scan_ma_cascade_v3_for_side(ctx_scl, sd, formulation=fm)
                np.testing.assert_array_equal(d_orig["cascade_state"], d_mir["cascade_state"])
                np.testing.assert_array_equal(d_orig["cascade_state"], d_scl["cascade_state"])

    def test_full_coil_suppression_invariant_and_d75_ast(self) -> None:
        o, h, l, c = self._synthetic_ohlc(320, seed=31)
        ctx = casc_v3.precompute_ma_cascade_v3_context(o, h, l, c)
        for sd in (1, -1):
            d = casc_v3.scan_ma_cascade_v3_for_side(ctx, sd, formulation="F2_Hysteresis_And_CoilClean")
            coil = d["in_unbroken_coil"]
            self.assertTrue(np.all(d["cascade_state"][coil] == 0))

        src = Path(casc_v3.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    self.assertNotIn(al.name.split(".")[0], {"datetime", "calendar", "zoneinfo"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], {"datetime", "calendar", "zoneinfo"})


if __name__ == "__main__":
    unittest.main()
