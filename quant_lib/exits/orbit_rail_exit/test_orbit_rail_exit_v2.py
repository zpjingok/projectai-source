"""Unit tests for `orbit_rail_exit_v2.py` (`D-68 / D-72 / D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v1 as ore_v1
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
    ORBIT_EXIT_V2_POLICIES,
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (
    _load_sample_bars_and_window,
)


class TestOrbitRailExitV2(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_entries_no_big_ma(self) -> None:
        src = (Path(__file__).parent / "orbit_rail_exit_v2.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for bad in ("datetime", "pandas", "entries", "big_ma"):
                    self.assertNotIn(bad, node.module)

    def test_2_exact_v1_identity_and_mirror_scale_invariance(self) -> None:
        o, h, l, c, times, _, _, _ = _load_sample_bars_and_window("S-0758")
        o, h, l, c, times_c = o[-400:], h[-400:], l[-400:], c[-400:], times[-400:] + 900
        cost = {
            "tick": 10.0,
            "pure_1t_price": 10.0,
            "pure_2t_price": 20.0,
            "d57_price": 15.0,
            "d57_on_price": 25.0,
        }
        ox1 = ore_v1.precompute_orbit_exit_context(o, h, l, c)
        ox2 = precompute_orbit_exit_v2_context(o, h, l, c)

        j = 200
        sl_s = float(c[j]) + 400.0
        rk = 400.0
        for v1_pol in (
            "ORX0_StepBE_Base",
            "ORX1_Wait3R_SD2_Ref",
            "ORX3_Post15R_RailBreak_Ratchet",
            "ORX4_OuterMA35_Ride",
        ):
            r1 = ore_v1.simulate_orbit_rail_exit_causal(ox1, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy=v1_pol)
            r2 = simulate_orbit_rail_exit_v2_causal(ox2, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy=v1_pol)
            self.assertEqual(r1, r2, f"V1 delegate mismatch on {v1_pol}")

        # Exact affine mirror invariance (`K - x`) across all 8 policies
        k_big = 1e9
        ox2_mir = precompute_orbit_exit_v2_context(k_big - o, k_big - l, k_big - h, k_big - c)
        sl_mir = k_big - sl_s
        for pol in ORBIT_EXIT_V2_POLICIES:
            a = simulate_orbit_rail_exit_v2_causal(ox2, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy=pol)
            b = simulate_orbit_rail_exit_v2_causal(ox2_mir, j, len(c) - 1, 1, sl_mir, rk, cost, times_c, policy=pol)
            self.assertEqual(a["exit_idx"], b["exit_idx"], f"Mirror exit_idx diff on {pol}")
            self.assertEqual(a["exit_reason"], b["exit_reason"], f"Mirror reason diff on {pol}")
            self.assertAlmostEqual(a["net_2t_r"], b["net_2t_r"], places=9, msg=f"Mirror net_2t_r diff on {pol}")

        # Exact positive scale invariance (`3.7x`) across all 8 policies
        sc = 3.7
        cost_sc = {k: v * sc for k, v in cost.items()}
        ox2_sc = precompute_orbit_exit_v2_context(o * sc, h * sc, l * sc, c * sc)
        for pol in ORBIT_EXIT_V2_POLICIES:
            a = simulate_orbit_rail_exit_v2_causal(ox2, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy=pol)
            b = simulate_orbit_rail_exit_v2_causal(
                ox2_sc, j, len(c) - 1, -1, sl_s * sc, rk * sc, cost_sc, times_c, policy=pol
            )
            self.assertEqual(a["exit_idx"], b["exit_idx"], f"Scale exit_idx diff on {pol}")
            self.assertAlmostEqual(a["net_2t_r"], b["net_2t_r"], places=9, msg=f"Scale net_2t_r diff on {pol}")

    def test_3_causal_truncation_after_exit_bar(self) -> None:
        o, h, l, c, times, _, i0, _ = _load_sample_bars_and_window("S-0004")
        cost = {
            "tick": 2.0,
            "pure_1t_price": 2.0,
            "pure_2t_price": 4.0,
            "d57_price": 3.0,
            "d57_on_price": 4.0,
        }
        times_c = times + 60
        ox_full = precompute_orbit_exit_v2_context(o, h, l, c)
        # S-0004 window starts at 22:08 (`i0`); `i0 + 24` is `22:32` (`C=9590`, early ignition before orbit)
        j = int(i0) + 24
        sl_l = float(np.min(l[j - 4 : j + 1])) - 4.0
        rk = max(float(c[j]) - sl_l, 2.0)

        r4 = simulate_orbit_rail_exit_v2_causal(
            ox_full, j, len(c) - 1, 1, sl_l, rk, cost, times_c, policy="ORX4_OuterMA35_Ride"
        )
        r6 = simulate_orbit_rail_exit_v2_causal(
            ox_full, j, len(c) - 1, 1, sl_l, rk, cost, times_c, policy="ORX6_OrbitHold_PuffV1_Baton"
        )
        r7 = simulate_orbit_rail_exit_v2_causal(
            ox_full, j, len(c) - 1, 1, sl_l, rk, cost, times_c, policy="ORX7_OrbitHold_EvolvedPuff_LiveDiv"
        )
        self.assertGreater(r6["net_2t_r"], r4["net_2t_r"] + 15.0)
        self.assertGreater(r7["net_2t_r"], r4["net_2t_r"] + 15.0)

        for pol in ORBIT_EXIT_V2_POLICIES:
            res_full = simulate_orbit_rail_exit_v2_causal(
                ox_full, j, len(c) - 1, 1, sl_l, rk, cost, times_c, policy=pol
            )
            ex_i = int(res_full["exit_idx"])
            if ex_i < len(c) - 4:
                cut = ex_i + 2
                ox_sub = precompute_orbit_exit_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
                res_sub = simulate_orbit_rail_exit_v2_causal(
                    ox_sub, j, cut - 1, 1, sl_l, rk, cost, times_c[:cut], policy=pol
                )
                self.assertEqual(res_full["exit_idx"], res_sub["exit_idx"], f"Truncation idx diff on {pol}")
                self.assertAlmostEqual(res_full["net_2t_r"], res_sub["net_2t_r"], places=9)


if __name__ == "__main__":
    unittest.main()
