"""Unit tests for `midtrend_fast_s_v1.py` (`D-72 / D-75 / D-80`)."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

import numpy as np

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    scan_midtrend_fast_s_entries,
)
from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (
    _load_sample_bars_and_window,
)


class TestMidtrendFastSV1(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_exits(self) -> None:
        src = (Path(__file__).parent / "midtrend_fast_s_v1.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for bad in ("datetime", "pandas", "exits", "big_ma"):
                    self.assertNotIn(bad, node.module)

    def test_2_mirror_scale_and_truncation_invariance(self) -> None:
        o, h, l, c, _, _, _, _ = _load_sample_bars_and_window("S-0756")
        o, h, l, c = o[-500:], h[-500:], l[-500:], c[-500:]
        tick = 10.0
        ev_pos = scan_midtrend_fast_s_entries(o, h, l, c, tick=tick)
        k_big = 1e9
        ev_mir = scan_midtrend_fast_s_entries(k_big - o, k_big - l, k_big - h, k_big - c, tick=tick)
        self.assertEqual(len(ev_pos), len(ev_mir))
        for a, b in zip(ev_pos, sorted(ev_mir, key=lambda d: (d["j"], d["side"]))):
            self.assertEqual(a["j"], b["j"])
            self.assertEqual(a["side"], -b["side"])
            self.assertAlmostEqual(a["risk_denom"], b["risk_denom"], places=6)

        lam = 3.7
        ev_scl = scan_midtrend_fast_s_entries(lam * o, lam * h, lam * l, lam * c, tick=lam * tick)
        self.assertEqual([(e["j"], e["side"]) for e in ev_pos], [(e["j"], e["side"]) for e in ev_scl])

        for cut in (250, 350, 450):
            ev_cut = scan_midtrend_fast_s_entries(o[:cut], h[:cut], l[:cut], c[:cut], tick=tick)
            exp = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_pos if e["j"] < cut]
            got = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_cut]
            self.assertEqual(exp, got)

    def test_3_hits_s0754_s0756_s0758_midtrend_windows(self) -> None:
        ticks = {"S-0754": 0.2, "S-0756": 10.0, "S-0758": 10.0}
        for sid, tk in ticks.items():
            o, h, l, c, _, side, i0, i1 = _load_sample_bars_and_window(sid)
            evs = scan_midtrend_fast_s_entries(o, h, l, c, tick=tk, min_stop_ticks=2.0)
            in_win = [e for e in evs if e["side"] == side and i0 <= e["j"] <= i1]
            self.assertGreaterEqual(len(in_win), 1, f"Expected mid-trend entry hit in {sid}")


if __name__ == "__main__":
    unittest.main()
