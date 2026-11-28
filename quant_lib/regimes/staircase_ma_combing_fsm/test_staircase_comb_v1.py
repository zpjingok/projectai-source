"""Standalone unit test for `staircase_comb_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import unittest
import numpy as np
from quant_lib.regimes.staircase_ma_combing_fsm.staircase_comb_v1 import (
    STAIRCASE_FORMULATIONS,
    precompute_staircase_comb_context,
    scan_staircase_comb_for_side,
)


class TestStaircaseCombV1(unittest.TestCase):
    def test_mirror_scale_and_truncation(self) -> None:
        n = 240
        t = np.arange(n, dtype=np.float64)
        c = 500.0 - 0.3 * np.minimum(t, 90) + np.maximum(0.0, t - 90) * 0.45 + 2.2 * np.sin(t * 0.45)
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 0.8
        l = np.minimum(o, c) - 0.8

        full = precompute_staircase_comb_context(o, h, l, c)
        part = precompute_staircase_comb_context(o[:180], h[:180], l[:180], c[:180])
        mir = precompute_staircase_comb_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        scl = precompute_staircase_comb_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)

        for fm in STAIRCASE_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_staircase_comb_for_side(full, 1, formulation=fm)["state"][:180],
                scan_staircase_comb_for_side(part, 1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_staircase_comb_for_side(full, 1, formulation=fm)["state"],
                scan_staircase_comb_for_side(mir, -1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_staircase_comb_for_side(full, 1, formulation=fm)["state"],
                scan_staircase_comb_for_side(scl, 1, formulation=fm)["state"],
            )


if __name__ == "__main__":
    unittest.main()
