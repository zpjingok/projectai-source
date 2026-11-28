"""Unit tests for `midtrend_cascade_v2_routed_exit_rtg_v1.py` (`A1 + B`, `D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import math
from pathlib import Path
import unittest

from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (
    _load_sample_bars_and_window,
)
from quant_lib.strategies import midtrend_cascade_v2_routed_exit_rtg_v1 as strat


def _load_s0754_bars() -> list[dict]:
    o, h, l, c, ts, _, _, _ = _load_sample_bars_and_window("S-0754")
    o, h, l, c, ts = o[-520:], h[-520:], l[-520:], c[-520:], ts[-520:]
    return [
        {
            "time": int(ts[i]),
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
        }
        for i in range(len(c))
    ]


class TestMidtrendCascadeV2RoutedExitRtgV1(unittest.TestCase):
    def test_ast_zero_forbidden_imports(self) -> None:
        src = Path(strat.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("big_ma", node.module)
                self.assertNotIn("datetime", node.module)

    def test_modes_truncation_and_mirror_symmetry(self) -> None:
        bars = _load_s0754_bars()
        rc = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", bars)
        self.assertTrue(rc["ready"])

        for em in ("rtg_f1", "rtg_f2", "rtg_f3", "hybrid_t1_rtg_f2_mid_fast_s"):
            evs = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", bars, regime_ctx=rc, entry_mode=em)
            kept = [e for e in evs if strat.REGIME_GATE_FN(e, rc)]
            self.assertGreater(len(kept), 0, f"Expected gated hits for {em}")
            e0 = kept[0]
            if e0["sig_idx"] < len(bars) - 2:
                for xm in ("uniform_orx6", "stage_routed_a1_state_only", "stage_routed_a1_state_and_swing"):
                    xr = strat.EXIT_FN(e0, bars, {}, regime_ctx=rc, exit_routing_mode=xm)
                    self.assertTrue(math.isfinite(float(xr["net_2t_r"])))

        # 1e9 Mirror check on default hybrid + A1b stage-routed exit
        k_off = 1_000_000_000.0
        mbars = [
            {
                "time": b["time"],
                "open": k_off - b["open"],
                "high": k_off - b["low"],
                "low": k_off - b["high"],
                "close": k_off - b["close"],
            }
            for b in bars
        ]
        rc_m = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", mbars)
        ev_b = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", bars, regime_ctx=rc)
        ev_m = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", mbars, regime_ctx=rc_m)
        self.assertEqual(len(ev_b), len(ev_m))
        for eb, em_ev in zip(ev_b, ev_m):
            self.assertEqual(eb["sig_idx"], em_ev["sig_idx"])
            self.assertEqual(eb["side"], -em_ev["side"])
            gb = strat.REGIME_GATE_FN(eb, rc)
            gm = strat.REGIME_GATE_FN(em_ev, rc_m)
            self.assertEqual(gb, gm)
            if gb and eb["sig_idx"] < len(bars) - 2:
                xb = strat.EXIT_FN(eb, bars, {}, regime_ctx=rc)
                xm_r = strat.EXIT_FN(em_ev, mbars, {}, regime_ctx=rc_m)
                self.assertEqual(int(xb["exit_idx"]), int(xm_r["exit_idx"]))
                self.assertAlmostEqual(float(xb["net_2t_r"]), float(xm_r["net_2t_r"]), places=6)


if __name__ == "__main__":
    unittest.main()
