"""Unit tests for thin strategy assembly `midtrend_cascade_v2_orx6_v1.py` (`D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import math
from pathlib import Path
import unittest

import numpy as np

from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (
    _load_sample_bars_and_window,
)
from quant_lib.strategies import midtrend_cascade_v2_orx6_v1 as strat


def _load_s0754_bar_dicts() -> list[dict]:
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


class TestMidtrendCascadeV2Orx6V1(unittest.TestCase):
    def test_ast_zero_forbidden_imports_and_calendar(self) -> None:
        p = Path(strat.__file__)
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("big_ma", node.module)
                self.assertNotIn("datetime", node.module)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("big_ma", alias.name)
                    self.assertNotIn("datetime", alias.name)

    def test_causal_truncation_and_end_to_end_pipeline(self) -> None:
        bars = _load_s0754_bar_dicts()
        rctx_full = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", bars)
        self.assertTrue(rctx_full["ready"])
        evs_full = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", bars, regime_ctx=rctx_full)
        self.assertGreater(len(evs_full), 0)

        kept_pure = [
            e for e in evs_full
            if strat.REGIME_GATE_FN(e, rctx_full, route_mode="pure_golden_route")
        ]
        kept_unpruned = [
            e for e in evs_full
            if strat.REGIME_GATE_FN(e, rctx_full, route_mode="full_unpruned")
        ]
        self.assertGreater(len(kept_pure), 0)
        self.assertGreaterEqual(len(kept_unpruned), len(kept_pure))

        pure_idxs = {(e["sig_idx"], e["side"]) for e in kept_pure}
        unp_idxs = {(e["sig_idx"], e["side"]) for e in kept_unpruned}
        self.assertTrue(pure_idxs.issubset(unp_idxs))

        for cut in (360, 440):
            sub_bars = bars[:cut]
            rctx_sub = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", sub_bars)
            evs_sub = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", sub_bars, regime_ctx=rctx_sub)
            full_prefix = [e for e in evs_full if e["sig_idx"] < cut - 1]
            sub_prefix = [e for e in evs_sub if e["sig_idx"] < cut - 1]
            self.assertEqual(len(full_prefix), len(sub_prefix))
            for ef, es in zip(full_prefix, sub_prefix):
                self.assertEqual(ef["sig_idx"], es["sig_idx"])
                self.assertEqual(ef["side"], es["side"])
                self.assertAlmostEqual(ef["stop_price"], es["stop_price"], places=6)
                g_f = strat.REGIME_GATE_FN(ef, rctx_full, route_mode="pure_golden_route")
                g_s = strat.REGIME_GATE_FN(es, rctx_sub, route_mode="pure_golden_route")
                self.assertEqual(g_f, g_s)

        e0 = kept_pure[0]
        if e0["sig_idx"] < len(bars) - 2:
            ex = strat.EXIT_FN(e0, bars, {}, regime_ctx=rctx_full)
            self.assertIn("net_2t_r", ex)
            self.assertTrue(math.isfinite(float(ex["net_2t_r"])))
            self.assertGreaterEqual(int(ex["exit_idx"]), int(e0["sig_idx"]))

    def test_bull_bear_mirror_symmetry_1e9(self) -> None:
        bars = _load_s0754_bar_dicts()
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
        rc_b = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", bars)
        rc_m = strat.REGIME_FN("KQ.i@CFFEX.IM", "60m", mbars)
        ev_b = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", bars, regime_ctx=rc_b)
        ev_m = strat.ENTRY_FN("KQ.i@CFFEX.IM", "60m", mbars, regime_ctx=rc_m)
        self.assertEqual(len(ev_b), len(ev_m))

        for eb, em in zip(ev_b, ev_m):
            self.assertEqual(eb["sig_idx"], em["sig_idx"])
            self.assertEqual(eb["side"], -em["side"])
            for rm in ("pure_golden_route", "full_unpruned", "midbridge_t25_t3_cs6"):
                self.assertEqual(
                    strat.REGIME_GATE_FN(eb, rc_b, route_mode=rm),
                    strat.REGIME_GATE_FN(em, rc_m, route_mode=rm),
                )
            if eb["sig_idx"] < len(bars) - 2 and strat.REGIME_GATE_FN(eb, rc_b):
                xb = strat.EXIT_FN(eb, bars, {}, regime_ctx=rc_b)
                xm = strat.EXIT_FN(em, mbars, {}, regime_ctx=rc_m)
                self.assertEqual(int(xb["exit_idx"]), int(xm["exit_idx"]))
                self.assertAlmostEqual(float(xb["net_2t_r"]), float(xm["net_2t_r"]), places=6)


if __name__ == "__main__":
    unittest.main()
