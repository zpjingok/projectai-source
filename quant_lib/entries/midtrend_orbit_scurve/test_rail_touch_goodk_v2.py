"""Unit & P0 invariant tests for `rail_touch_goodk_v2` (`D-75 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v2 as rtg_v2


class TestRailTouchGoodkV2(unittest.TestCase):
    def _synthetic_trend(self, n: int = 220, seed: int = 41) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(seed)
        c = np.empty(n, dtype=np.float64)
        c[0] = 5000.0
        for i in range(1, n):
            c[i] = c[i - 1] + (2.5 if i % 5 != 0 else -1.8) + rng.normal(0.0, 1.5)
        o = np.roll(c, 1)
        o[0] = c[0]
        h = np.maximum(o, c) + np.abs(rng.normal(2.0, 0.6, size=n))
        l = np.minimum(o, c) - np.abs(rng.normal(2.0, 0.6, size=n))
        return o, h, l, c

    def test_causal_truncation_and_mirror_scale_invariance(self) -> None:
        o, h, l, c = self._synthetic_trend(220, seed=41)
        tick = 1.0
        for fm in rtg_v2.RTG_V2_FORMULATIONS:
            ev_full = rtg_v2.scan_rail_touch_goodk_v2_entries(o, h, l, c, tick=tick, formulation=fm)
            cut = 165
            ev_cut = rtg_v2.scan_rail_touch_goodk_v2_entries(o[:cut], h[:cut], l[:cut], c[:cut], tick=tick, formulation=fm)
            self.assertEqual(
                [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_full if e["j"] < cut],
                [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_cut],
            )

            k_m = 1e9
            ev_mir = rtg_v2.scan_rail_touch_goodk_v2_entries(
                k_m - o, k_m - l, k_m - h, k_m - c, tick=tick, formulation=fm
            )
            self.assertEqual(
                [(e["j"], -e["side"], round(e["risk_denom"], 4)) for e in ev_full],
                [(e["j"], e["side"], round(e["risk_denom"], 4)) for e in ev_mir],
            )

            alpha = 2.5
            ev_scl = rtg_v2.scan_rail_touch_goodk_v2_entries(
                alpha * o, alpha * h, alpha * l, alpha * c, tick=alpha * tick, formulation=fm
            )
            self.assertEqual(
                [(e["j"], e["side"], round(e["stop_ticks"], 6)) for e in ev_full],
                [(e["j"], e["side"], round(e["stop_ticks"], 6)) for e in ev_scl],
            )

    def test_d75_zero_calendar_ast(self) -> None:
        tree = ast.parse(Path(rtg_v2.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    self.assertNotIn(al.name.split(".")[0], {"datetime", "calendar", "zoneinfo"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], {"datetime", "calendar", "zoneinfo"})


if __name__ == "__main__":
    unittest.main()
