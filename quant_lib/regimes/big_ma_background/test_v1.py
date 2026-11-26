"""Unit tests for `quant_lib/regimes/big_ma_background/v1.py`."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.regimes.big_ma_background import v1 as bg  # noqa: E402


def _make_synthetic_series(n: int = 450, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    rets = rng.normal(0.0, 8.0, size=n)
    # Add regime shifts: flat -> strong down -> bounce -> down
    rets[100:260] -= 4.5
    rets[260:320] += 5.0
    rets[320:] -= 3.5
    c = 6000.0 + np.cumsum(rets)
    o = np.empty(n, dtype=np.float64)
    o[0] = 6000.0
    o[1:] = c[:-1]
    spread = np.abs(rng.normal(12.0, 4.0, size=n)) + 2.0
    h = np.maximum(o, c) + spread * 0.5
    l = np.minimum(o, c) - spread * 0.5
    return o, h, l, c


class BigMaBackgroundTests(unittest.TestCase):
    def test_affine_mirror_symmetry(self) -> None:
        o, h, l, c = _make_synthetic_series(380, seed=7)
        k_const = 20000.0
        o_m, h_m, l_m, c_m = k_const - o, k_const - l, k_const - h, k_const - c

        ctx = bg.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        ctx_m = bg.precompute_big_ma_background(o_m, h_m, l_m, c_m, periods=(20, 35, 60))

        for theta in (0.0, 0.20, 0.40):
            r_long = bg.classify_big_ma_background(ctx, 1, theta=theta)
            r_short_m = bg.classify_big_ma_background(ctx_m, -1, theta=theta)
            for key in ("f1", "f2", "f3"):
                np.testing.assert_array_equal(r_long[key], r_short_m[key])
            for key in ("z1", "z2", "z3"):
                fin = np.isfinite(r_long[key])
                np.testing.assert_array_equal(fin, np.isfinite(r_short_m[key]))
                np.testing.assert_allclose(r_long[key][fin], r_short_m[key][fin], atol=1e-11, rtol=1e-11)

    def test_causal_truncation(self) -> None:
        o, h, l, c = _make_synthetic_series(360, seed=19)
        ctx_full = bg.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        res_full_neg = bg.classify_big_ma_background(ctx_full, -1, theta=0.20)
        res_full_pos = bg.classify_big_ma_background(ctx_full, 1, theta=0.20)

        rng = np.random.default_rng(123)
        cuts = sorted(set(int(x) for x in rng.integers(10, 359, size=8)))
        self.assertEqual(len(cuts), 8)
        for k in cuts:
            ctx_k = bg.precompute_big_ma_background(o[: k + 1], h[: k + 1], l[: k + 1], c[: k + 1], periods=(20, 35, 60))
            res_k_neg = bg.classify_big_ma_background(ctx_k, -1, theta=0.20)
            res_k_pos = bg.classify_big_ma_background(ctx_k, 1, theta=0.20)
            for key in ("f1", "f2", "f3"):
                self.assertEqual(int(res_k_neg[key][k]), int(res_full_neg[key][k]))
                self.assertEqual(int(res_k_pos[key][k]), int(res_full_pos[key][k]))

    def test_scale_invariance(self) -> None:
        o, h, l, c = _make_synthetic_series(360, seed=99)
        s_fac = 3.7
        ctx1 = bg.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        ctx2 = bg.precompute_big_ma_background(o * s_fac, h * s_fac, l * s_fac, c * s_fac, periods=(20, 35, 60))
        for sd in (1, -1):
            r1 = bg.classify_big_ma_background(ctx1, sd, theta=0.20)
            r2 = bg.classify_big_ma_background(ctx2, sd, theta=0.20)
            for key in ("f1", "f2", "f3"):
                np.testing.assert_array_equal(r1[key], r2[key])
            for key in ("z1", "z2", "z3"):
                fin = np.isfinite(r1[key])
                np.testing.assert_allclose(r1[key][fin], r2[key][fin], atol=1e-11, rtol=1e-11)

    def test_monotone_downtrend_short_with_and_empty(self) -> None:
        n = 150
        c = 8000.0 - np.arange(n, dtype=np.float64) * 10.0
        o = c + 4.0
        h = o + 2.0
        l = c - 2.0
        ctx = bg.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        r_short = bg.classify_big_ma_background(ctx, -1, theta=0.20)
        r_long = bg.classify_big_ma_background(ctx, 1, theta=0.20)
        self.assertTrue(np.all(r_short["f1"][:61] == bg.BG_UNAVAILABLE))
        self.assertTrue(np.all(r_short["f1"][62:] == bg.BG_WITH))
        self.assertTrue(np.all(r_short["f2"][62:] == bg.L_W_TREND))
        self.assertTrue(np.all(r_short["f3"][62:] == bg.BG_WITH))
        self.assertTrue(np.all(r_long["f1"][62:] == bg.BG_AGAINST))

        ctx0 = bg.precompute_big_ma_background([], [], [], [], periods=(20, 35, 60))
        r0 = bg.classify_big_ma_background(ctx0, 1)
        self.assertEqual(len(r0["f1"]), 0)


if __name__ == "__main__":
    unittest.main()
