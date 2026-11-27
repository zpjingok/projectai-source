"""Unit tests for `orbit_rail_exit_v1.py` (`D-72 / D-75 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v1 import (
    ORBIT_EXIT_POLICIES,
    precompute_orbit_exit_context,
    simulate_orbit_rail_exit_causal,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (
    _load_sample_bars_and_window,
)


class TestOrbitRailExitV1(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_entries(self) -> None:
        src = (Path(__file__).parent / "orbit_rail_exit_v1.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for bad in ("datetime", "pandas", "entries", "big_ma"):
                    self.assertNotIn(bad, node.module)

    def test_2_exact_baseline_identity_and_mirror_invariance(self) -> None:
        o, h, l, c, times, _, _, _ = _load_sample_bars_and_window("S-0758")
        o, h, l, c, times_c = o[-400:], h[-400:], l[-400:], c[-400:], times[-400:] + 900
        cost = {
            "tick": 10.0,
            "pure_1t_price": 10.0,
            "pure_2t_price": 20.0,
            "d57_price": 15.0,
            "d57_on_price": 25.0,
        }
        ox_pos = precompute_orbit_exit_context(o, h, l, c)
        ectx_s = stre.precompute_tier_exit_context(o, h, l, c, -1)

        j = 200
        sl_s = float(c[j]) + 400.0
        rk = 400.0
        r_orx0 = simulate_orbit_rail_exit_causal(
            ox_pos, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy="ORX0_StepBE_Base"
        )
        r_ref0 = stre.simulate_tier_routed_exit_causal(
            ectx_s, j, len(c) - 1, -1, sl_s, rk, cost, times_c, base_exit_mode="StepBE_No48", policy="Base"
        )
        self.assertEqual(r_orx0, r_ref0)

        k_big = 1e9
        ox_mir = precompute_orbit_exit_context(k_big - o, k_big - l, k_big - h, k_big - c)
        sl_mir = k_big - sl_s
        for pol in ORBIT_EXIT_POLICIES:
            a = simulate_orbit_rail_exit_causal(ox_pos, j, len(c) - 1, -1, sl_s, rk, cost, times_c, policy=pol)
            b = simulate_orbit_rail_exit_causal(ox_mir, j, len(c) - 1, 1, sl_mir, rk, cost, times_c, policy=pol)
            self.assertEqual(a["exit_idx"], b["exit_idx"], f"Mirror exit_idx diff on {pol}")
            self.assertEqual(a["exit_reason"], b["exit_reason"], f"Mirror reason diff on {pol}")
            self.assertAlmostEqual(a["net_2t_r"], b["net_2t_r"], places=9, msg=f"Mirror net_2t_r diff on {pol}")

    def test_3_causal_truncation_after_exit_bar(self) -> None:
        o, h, l, c, times, _, _, _ = _load_sample_bars_and_window("S-0758")
        o, h, l, c, times_c = o[-400:], h[-400:], l[-400:], c[-400:], times[-400:] + 900
        cost = {
            "tick": 10.0,
            "pure_1t_price": 10.0,
            "pure_2t_price": 20.0,
            "d57_price": 15.0,
            "d57_on_price": 25.0,
        }
        ox_full = precompute_orbit_exit_context(o, h, l, c)
        j = 180
        sl_s = float(c[j]) + 500.0
        for pol in ORBIT_EXIT_POLICIES:
            res_full = simulate_orbit_rail_exit_causal(
                ox_full, j, len(c) - 1, -1, sl_s, 500.0, cost, times_c, policy=pol
            )
            ex_i = int(res_full["exit_idx"])
            if ex_i < len(c) - 5:
                cut = ex_i + 2
                ox_sub = precompute_orbit_exit_context(o[:cut], h[:cut], l[:cut], c[:cut])
                res_sub = simulate_orbit_rail_exit_causal(
                    ox_sub, j, cut - 1, -1, sl_s, 500.0, cost, times_c[:cut], policy=pol
                )
                self.assertEqual(res_full["exit_idx"], res_sub["exit_idx"])
                self.assertAlmostEqual(res_full["net_2t_r"], res_sub["net_2t_r"], places=9)


if __name__ == "__main__":
    unittest.main()
