"""Unit & P0 invariant tests for `pullback_goodk_seq_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from quant_lib.regimes.kline_primitives import pullback_goodk_seq_v1 as pbk


class TestPullbackGoodkSeqV1(unittest.TestCase):
    def _synthetic_ohlc(self, n: int = 160, seed: int = 5) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(seed)
        c = 1000.0 + np.cumsum(rng.normal(0.8, 3.0, size=n))
        o = np.roll(c, 1)
        o[0] = c[0]
        h = np.maximum(o, c) + np.abs(rng.normal(2.0, 0.8, size=n))
        l = np.minimum(o, c) - np.abs(rng.normal(2.0, 0.8, size=n))
        return o, h, l, c

    def test_shrunk_vs_expanding_and_relay_box(self) -> None:
        o, h, l, c = self._synthetic_ohlc(80, seed=9)
        # Inject controlled 4-bar falling three-methods short relay at bars 50..53
        # Bar 50: strong bear mother (O=1050, C=1030), Bars 51-52: small inside bull pauses, Bar 53: bear confirm (C=1025)
        for i in range(30, 50):
            o[i], h[i], l[i], c[i] = 1060.0, 1065.0, 1055.0, 1058.0
        o[50], h[50], l[50], c[50] = 1055.0, 1056.0, 1034.0, 1035.0
        o[51], h[51], l[51], c[51] = 1036.0, 1042.0, 1035.0, 1040.0
        o[52], h[52], l[52], c[52] = 1040.0, 1044.0, 1038.0, 1041.0
        o[53], h[53], l[53], c[53] = 1041.0, 1042.0, 1024.0, 1025.0

        ctx = pbk.precompute_pullback_goodk_seq_context(o, h, l, c)
        d_short = pbk.scan_pullback_goodk_seq_for_side(ctx, -1)
        self.assertTrue(bool(d_short["relay_3to5b_hit"][53]))
        self.assertEqual(int(d_short["relay_span"][53]), 4)

        # Inject expanding counter-attack veto before bar 65 (short side: 2 bull bars with 2nd bigger >= 0.40 ATR)
        o[63], h[63], l[63], c[63] = 1020.0, 1024.0, 1019.0, 1023.0
        o[64], h[64], l[64], c[64] = 1023.0, 1036.0, 1022.0, 1035.0
        o[65], h[65], l[65], c[65] = 1035.0, 1036.0, 1020.0, 1021.0
        ctx2 = pbk.precompute_pullback_goodk_seq_context(o, h, l, c)
        self.assertEqual(int(ctx2["by_side"][-1]["pbk_state"][65]), pbk.PBK_9_EXPANDING_VETO)

    def test_causal_truncation_and_mirror_scale_invariance(self) -> None:
        o, h, l, c = self._synthetic_ohlc(150, seed=17)
        full = pbk.precompute_pullback_goodk_seq_context(o, h, l, c)
        cut = 110
        sub = pbk.precompute_pullback_goodk_seq_context(o[:cut], h[:cut], l[:cut], c[:cut])
        for sd in (1, -1):
            np.testing.assert_array_equal(full["by_side"][sd]["pbk_state"][:cut], sub["by_side"][sd]["pbk_state"])
            np.testing.assert_array_equal(full["by_side"][sd]["relay_3to5b_hit"][:cut], sub["by_side"][sd]["relay_3to5b_hit"])

        k_m = 1e9
        mir = pbk.precompute_pullback_goodk_seq_context(k_m - o, k_m - l, k_m - h, k_m - c)
        scl = pbk.precompute_pullback_goodk_seq_context(2.75 * o, 2.75 * h, 2.75 * l, 2.75 * c)
        for sd in (1, -1):
            np.testing.assert_array_equal(full["by_side"][sd]["pbk_state"], mir["by_side"][-sd]["pbk_state"])
            np.testing.assert_array_equal(full["by_side"][sd]["pbk_state"], scl["by_side"][sd]["pbk_state"])
            np.testing.assert_array_equal(full["by_side"][sd]["relay_span"], mir["by_side"][-sd]["relay_span"])
            np.testing.assert_array_equal(full["by_side"][sd]["relay_span"], scl["by_side"][sd]["relay_span"])

        tree = ast.parse(Path(pbk.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    self.assertNotIn(al.name.split(".")[0], {"datetime", "calendar", "zoneinfo"})


if __name__ == "__main__":
    unittest.main()
