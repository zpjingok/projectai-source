"""Standalone unit test for `wave1_deduction_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import unittest
import numpy as np
from quant_lib.regimes.wave1_deduction_arm_fsm.wave1_deduction_v1 import (
    WAVE1_DED_FORMULATIONS,
    precompute_wave1_deduction_context,
    scan_wave1_deduction_for_side,
)


class TestWave1DeductionV1(unittest.TestCase):
    def test_closed_form_matches_numerical_hold_and_symmetries(self) -> None:
        rng = np.random.default_rng(7)
        n = 220
        c = 2000.0 + rng.normal(0.0, 0.5, n)
        c[140:152] = np.linspace(2000.5, 2012.0, 12)
        c[152:] = 2010.0 + rng.normal(0.0, 0.4, n - 152)
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 0.5
        l = np.minimum(o, c) - 0.5

        full = precompute_wave1_deduction_context(o, h, l, c)
        part = precompute_wave1_deduction_context(o[:170], h[:170], l[:170], c[:170])
        mir = precompute_wave1_deduction_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        scl = precompute_wave1_deduction_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)

        # Verify closed-form C_crit at t=151 matches exact brute-force 10-bar SMA projection!
        d_f2 = scan_wave1_deduction_for_side(full, 1)
        c_crit = float(d_f2["c_crit_price"][151])
        eps = 1e-4
        for delta, expect_ok in ((+eps, True), (-eps, False)):
            c_hold = c_crit + delta
            pf = {p: float(np.mean(np.r_[c[151 - (p - 10) + 1 : 152], np.full(10, c_hold)])) for p in (20, 35, 50, 60)}
            m35_now = float(np.mean(c[151 - 34 : 152]))
            m60_now = float(np.mean(c[151 - 59 : 152]))
            ok = (pf[20] > pf[35] > pf[50] > pf[60]) and (pf[35] > m35_now) and (pf[60] > m60_now)
            self.assertEqual(ok, expect_ok)

        for fm in WAVE1_DED_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_wave1_deduction_for_side(full, 1, formulation=fm)["state"][:170],
                scan_wave1_deduction_for_side(part, 1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_wave1_deduction_for_side(full, 1, formulation=fm)["state"],
                scan_wave1_deduction_for_side(mir, -1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_wave1_deduction_for_side(full, 1, formulation=fm)["state"],
                scan_wave1_deduction_for_side(scl, 1, formulation=fm)["state"],
            )


if __name__ == "__main__":
    unittest.main()
