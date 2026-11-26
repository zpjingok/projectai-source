"""Unit tests for `quant_lib/regimes/big_ma_background/v2.py`."""
from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.regimes.big_ma_background import v1 as bg1  # noqa: E402
from quant_lib.regimes.big_ma_background import v2 as bg2  # noqa: E402
from quant_lib.regimes.big_ma_background.test_v1 import _make_synthetic_series  # noqa: E402


class BigMaBackgroundV2Tests(unittest.TestCase):
    def test_v1_sha12_untouched(self) -> None:
        v1_path = Path(__file__).resolve().parent / "v1.py"
        sha12 = hashlib.sha256(v1_path.read_bytes()).hexdigest()[:12]
        self.assertEqual(sha12, "f6eda87ebc71")

    def test_exact_partition_identity_vs_v1(self) -> None:
        o, h, l, c = _make_synthetic_series(420, seed=11)
        ctx = bg1.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        for sd in (1, -1):
            for th in (0.0, 0.20, 0.40):
                r1 = bg1.classify_big_ma_background(ctx, sd, theta=th)
                r2 = bg2.classify_big_ma_background_v2(ctx, sd, theta=th)
                for key in ("m1", "m2", "m3"):
                    arr = r2[key]
                    np.testing.assert_array_equal(arr == bg2.BG2_UNAVAILABLE, r1["f1"] == bg1.BG_UNAVAILABLE)
                    np.testing.assert_array_equal(arr == bg2.BG2_WITH, r1["f1"] == bg1.BG_WITH)
                    np.testing.assert_array_equal(arr == bg2.BG2_AGAINST, r1["f1"] == bg1.BG_AGAINST)
                    np.testing.assert_array_equal(
                        (arr >= bg2.BG2_MX_TURN_WITH) & (arr <= bg2.BG2_MX_TURN_AGAINST),
                        r1["f1"] == bg1.BG_MIXED,
                    )

    def test_affine_mirror_symmetry(self) -> None:
        o, h, l, c = _make_synthetic_series(400, seed=23)
        k_const = 25000.0
        o_m, h_m, l_m, c_m = k_const - o, k_const - l, k_const - h, k_const - c
        ctx = bg1.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        ctx_m = bg1.precompute_big_ma_background(o_m, h_m, l_m, c_m, periods=(20, 35, 60))
        for th in (0.0, 0.20, 0.40):
            r_pos = bg2.classify_big_ma_background_v2(ctx, 1, theta=th)
            r_neg_m = bg2.classify_big_ma_background_v2(ctx_m, -1, theta=th)
            for key in ("m1", "m2", "m3", "f2_m1", "f2_m2", "f2_m3"):
                np.testing.assert_array_equal(r_pos[key], r_neg_m[key])

    def test_same_series_polarity_involution(self) -> None:
        o, h, l, c = _make_synthetic_series(420, seed=31)
        ctx = bg1.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        for th in (0.0, 0.20, 0.40):
            rp = bg2.classify_big_ma_background_v2(ctx, 1, theta=th)
            rn = bg2.classify_big_ma_background_v2(ctx, -1, theta=th)
            for key in ("m1", "m2", "m3"):
                np.testing.assert_array_equal(rp[key] == bg2.BG2_MX_TURN_WITH, rn[key] == bg2.BG2_MX_TURN_AGAINST)
                np.testing.assert_array_equal(rp[key] == bg2.BG2_MX_TURN_AGAINST, rn[key] == bg2.BG2_MX_TURN_WITH)
                np.testing.assert_array_equal(rp[key] == bg2.BG2_MX_CHOP, rn[key] == bg2.BG2_MX_CHOP)
                np.testing.assert_array_equal(rp[key] == bg2.BG2_WITH, rn[key] == bg2.BG2_AGAINST)

    def test_causal_truncation_and_scale_invariance(self) -> None:
        o, h, l, c = _make_synthetic_series(380, seed=55)
        ctx_full = bg1.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        full_neg = bg2.classify_big_ma_background_v2(ctx_full, -1, theta=0.20)
        full_pos = bg2.classify_big_ma_background_v2(ctx_full, 1, theta=0.20)

        rng = np.random.default_rng(77)
        cuts = sorted(set(int(x) for x in rng.integers(15, 379, size=8)))
        self.assertEqual(len(cuts), 8)
        for k in cuts:
            ctx_k = bg1.precompute_big_ma_background(o[: k + 1], h[: k + 1], l[: k + 1], c[: k + 1], periods=(20, 35, 60))
            rk_neg = bg2.classify_big_ma_background_v2(ctx_k, -1, theta=0.20)
            rk_pos = bg2.classify_big_ma_background_v2(ctx_k, 1, theta=0.20)
            for key in ("m1", "m2", "m3", "f2_m1", "f2_m2", "f2_m3"):
                self.assertEqual(int(rk_neg[key][k]), int(full_neg[key][k]))
                self.assertEqual(int(rk_pos[key][k]), int(full_pos[key][k]))

        ctx_scaled = bg1.precompute_big_ma_background(o * 3.7, h * 3.7, l * 3.7, c * 3.7, periods=(20, 35, 60))
        for sd in (1, -1):
            r_orig = bg2.classify_big_ma_background_v2(ctx_full, sd, theta=0.20)
            r_sc = bg2.classify_big_ma_background_v2(ctx_scaled, sd, theta=0.20)
            for key in ("m1", "m2", "m3", "f2_m1", "f2_m2", "f2_m3"):
                np.testing.assert_array_equal(r_orig[key], r_sc[key])

        ctx0 = bg1.precompute_big_ma_background([], [], [], [], periods=(20, 35, 60))
        r0 = bg2.classify_big_ma_background_v2(ctx0, 1)
        self.assertEqual(len(r0["m1"]), 0)


if __name__ == "__main__":
    unittest.main()
