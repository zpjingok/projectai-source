"""Standalone unit test for `box_ma_comp_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import unittest
import numpy as np
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    BOX_COMP_FORMULATIONS,
    precompute_box_ma_comp_context,
)


class TestBoxMACompV1(unittest.TestCase):
    def test_mirror_scale_and_truncation(self) -> None:
        rng = np.random.default_rng(42)
        n = 260
        c = 1000.0 + np.cumsum(rng.normal(0.0, 1.0, n))
        c[80:160] = 1005.0 + rng.normal(0.0, 0.35, 80)
        c[160:] = 1005.0 + np.linspace(0.0, 35.0, n - 160)
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + 0.6
        l = np.minimum(o, c) - 0.6
        h[120] += 8.0  # single wick spike inside box!

        full = precompute_box_ma_comp_context(o, h, l, c)
        part = precompute_box_ma_comp_context(o[:190], h[:190], l[:190], c[:190])
        mir = precompute_box_ma_comp_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        scl = precompute_box_ma_comp_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)

        for fm in BOX_COMP_FORMULATIONS:
            np.testing.assert_array_equal(full["by_form"][fm]["state"][:190], part["by_form"][fm]["state"])
            np.testing.assert_array_equal(full["by_form"][fm]["state"], mir["by_form"][fm]["state"])
            np.testing.assert_array_equal(full["by_form"][fm]["brk_dir"], -mir["by_form"][fm]["brk_dir"])
            np.testing.assert_array_equal(full["by_form"][fm]["state"], scl["by_form"][fm]["state"])


if __name__ == "__main__":
    unittest.main()
