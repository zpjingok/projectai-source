"""Standalone unit test for `ma60120_bridge_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import unittest
import numpy as np
from quant_lib.regimes.ma60120_corridor_bridge_fsm.ma60120_bridge_v1 import (
    BRIDGE_60120_FORMULATIONS,
    precompute_ma60120_bridge_context,
    scan_ma60120_bridge_for_side,
)


class TestMA60120BridgeV1(unittest.TestCase):
    def test_wide_fan_trend_has_no_upper_cap_and_symmetries(self) -> None:
        n = 300
        t = np.arange(n, dtype=np.float64)
        # Strong steep trend where MA60 - MA120 widens > 6 ATR — must stay active (zero narrow cap)!
        c = 1000.0 + np.maximum(0.0, t - 60.0) * 1.5
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 0.8
        l = np.minimum(o, c) - 0.8

        full = precompute_ma60120_bridge_context(o, h, l, c)
        part = precompute_ma60120_bridge_context(o[:220], h[:220], l[:220], c[:220])
        mir = precompute_ma60120_bridge_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        scl = precompute_ma60120_bridge_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)

        d_f2 = scan_ma60120_bridge_for_side(full, 1)
        self.assertTrue(bool(np.all(d_f2["is_fan_cruise_or_hold"][200:])))

        for fm in BRIDGE_60120_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_ma60120_bridge_for_side(full, 1, formulation=fm)["state"][:220],
                scan_ma60120_bridge_for_side(part, 1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_ma60120_bridge_for_side(full, 1, formulation=fm)["state"],
                scan_ma60120_bridge_for_side(mir, -1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_ma60120_bridge_for_side(full, 1, formulation=fm)["state"],
                scan_ma60120_bridge_for_side(scl, 1, formulation=fm)["state"],
            )


if __name__ == "__main__":
    unittest.main()
