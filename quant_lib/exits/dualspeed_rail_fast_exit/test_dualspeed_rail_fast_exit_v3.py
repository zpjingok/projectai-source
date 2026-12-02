"""Unit tests for `dualspeed_rail_fast_exit_v3.py`: mirror symmetry, scale invariance,
strict causality, and cost-covered net-positive profit lock (`DS4 / DS5`).
"""
from __future__ import annotations

import unittest
import numpy as np

from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (
    DS4_PROFITLOCK_065_NETPOS,
    DS5_PROFITLOCK_085_NETPOS,
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
)


def _synth_series(n: int = 320, seed: int = 42):
    rng = np.random.default_rng(seed)
    c = np.zeros(n, dtype=np.float64)
    c[0] = 2000.0
    for i in range(1, n):
        drift = 2.0 if 180 <= i <= 240 else (-1.5 if 241 <= i <= 265 else 0.1)
        c[i] = c[i - 1] + drift + float(rng.normal(0.0, 4.0))
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) + np.abs(rng.normal(2.5, 1.0, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(2.5, 1.0, size=n))
    ts = np.arange(n, dtype=np.int64) * 300 + 1740000000
    return o, h, l, c, ts


class TestDualSpeedExitV3(unittest.TestCase):
    def test_mirror_and_scale_invariance(self) -> None:
        o, h, l, c, ts = _synth_series()
        tick = 1.0
        cost = {"tick": tick, "pure_1t_price": 1.0, "pure_2t_price": 2.0, "d57_price": 1.25, "d57_on_price": 1.40}
        ctx = precompute_dualspeed_exit_v3_context(o, h, l, c)

        K = 6000.0
        ctx_m = precompute_dualspeed_exit_v3_context(K - o, K - l, K - h, K - c)

        alpha = 3.5
        cost_s = {k: v * alpha for k, v in cost.items()}
        ctx_s = precompute_dualspeed_exit_v3_context(o * alpha, h * alpha, l * alpha, c * alpha)

        j = 185
        rk = 20.0
        sl_l = float(c[j]) - rk
        sl_m = (K - float(c[j])) + rk
        sl_s = float(c[j] * alpha) - rk * alpha

        for pol in (X0_STEPBE_BASE, DS4_PROFITLOCK_065_NETPOS, DS5_PROFITLOCK_085_NETPOS):
            r_base = simulate_dualspeed_exit_v3_causal(ctx, j, len(c) - 1, 1, sl_l, rk, cost, ts, policy=pol)
            r_mirr = simulate_dualspeed_exit_v3_causal(ctx_m, j, len(c) - 1, -1, sl_m, rk, cost, ts, policy=pol)
            r_scal = simulate_dualspeed_exit_v3_causal(ctx_s, j, len(c) - 1, 1, sl_s, rk * alpha, cost_s, ts, policy=pol)
            self.assertEqual(r_base["exit_idx"], r_mirr["exit_idx"], pol)
            self.assertAlmostEqual(r_base["net_2t_r"], r_mirr["net_2t_r"], places=9)
            self.assertEqual(r_base["exit_idx"], r_scal["exit_idx"], pol)
            self.assertAlmostEqual(r_base["net_2t_r"], r_scal["net_2t_r"], places=9)

    def test_strict_causality_and_net_positive_lock(self) -> None:
        o, h, l, c, ts = _synth_series(n=260, seed=7)
        # Engineer a clean +0.8R pop followed by sharp reversal back to entry
        j = 200
        entry = float(c[j])
        rk = 10.0
        c[j + 1], o[j + 1], h[j + 1], l[j + 1] = entry + 8.0, entry, entry + 8.5, entry - 0.5
        c[j + 2], o[j + 2], h[j + 2], l[j + 2] = entry - 5.0, entry + 7.5, entry + 7.5, entry - 6.0

        tick = 1.0
        cost = {"tick": tick, "pure_1t_price": 1.0, "pure_2t_price": 2.0, "d57_price": 1.25, "d57_on_price": 1.40}
        ctx = precompute_dualspeed_exit_v3_context(o, h, l, c)
        r_ds4 = simulate_dualspeed_exit_v3_causal(ctx, j, j + 10, 1, entry - rk, rk, cost, ts, policy=DS4_PROFITLOCK_065_NETPOS)
        self.assertEqual(r_ds4["exit_idx"], j + 2)
        self.assertGreater(r_ds4["net_2t_r"], 0.10)

        # Future bar mutation beyond exit_idx must not change exit result
        c2 = c.copy()
        c2[j + 5 :] += 500.0
        ctx2 = precompute_dualspeed_exit_v3_context(o, h, l, c2)
        r_ds4_2 = simulate_dualspeed_exit_v3_causal(ctx2, j, j + 10, 1, entry - rk, rk, cost, ts, policy=DS4_PROFITLOCK_065_NETPOS)
        self.assertEqual(r_ds4["exit_idx"], r_ds4_2["exit_idx"])
        self.assertAlmostEqual(r_ds4["net_2t_r"], r_ds4_2["net_2t_r"], places=9)


if __name__ == "__main__":
    unittest.main()
