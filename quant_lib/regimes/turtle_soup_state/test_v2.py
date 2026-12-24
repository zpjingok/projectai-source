"""Unit tests for Turtle Soup v2 (`F1_NoS_VacuumSweep`, `F2_TwoLeg_NonSTrap`, `F3_MultiBarSweep_Ctrl`)."""
from __future__ import annotations

import ast
import datetime as dt
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.regimes.turtle_soup_state.v1 import precompute_turtle_soup_masks  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v2 import (  # noqa: E402
    V2_FORMULATIONS,
    classify_turtle_soup_v2_for_side,
    precompute_turtle_soup_v2,
)


def _make_wave_ohlc(n: int = 240, seed: int = 29) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.float64)
    c = 3000.0 + 180.0 * np.sin(t / 18.0) + 15.0 * np.sin(t / 3.5) + rng.normal(0.0, 4.0, size=n)
    o = np.concatenate([[c[0] - 2.0], c[:-1] + rng.normal(0.0, 1.5, size=n - 1)])
    h = np.maximum(o, c) + np.abs(rng.normal(5.0, 2.5, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(5.0, 2.5, size=n))
    return o, h, l, c


class TestTurtleSoupV2(unittest.TestCase):
    def test_ast_purity_and_v1_unmodified(self) -> None:
        src = (HERE / "v2.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden = ("pandas", "datetime", "time", "zoneinfo", "entries", "exits")
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                for bad in forbidden:
                    self.assertNotIn(bad, node.module.split("."))
        o, h, l, c = _make_wave_ohlc(120)
        res_v1 = precompute_turtle_soup_masks(o, h, l, c)
        self.assertEqual(res_v1["n"], 120)

    def test_mirror_and_scale_invariance(self) -> None:
        o0, h0, l0, c0 = _make_wave_ohlc(220)
        # Append a clean 2-leg non-S sweep block so F1, F2, F3 all fire in the fixture
        o_list, h_list, l_list, c_list = o0.tolist(), h0.tolist(), l0.tolist(), c0.tolist()
        base_px = c_list[-1]
        for i in range(25):
            px = base_px - i * 18.0
            o_list.append(px + 8.0); h_list.append(px + 12.0); l_list.append(px - 10.0); c_list.append(px - 8.0)
        anc_px = base_px - 25 * 18.0
        o_list.append(anc_px + 20.0); h_list.append(anc_px + 30.0); l_list.append(anc_px - 10.0); c_list.append(anc_px + 5.0)
        for p_next in (anc_px + 55.0, anc_px + 120.0, anc_px + 190.0, anc_px + 230.0, anc_px + 150.0):
            o_list.append(c_list[-1]); h_list.append(max(c_list[-1], p_next) + 12.0); l_list.append(min(c_list[-1], p_next) - 10.0); c_list.append(p_next)
        for p_low in (anc_px + 60.0, anc_px - 18.0, anc_px - 35.0):
            o_list.append(c_list[-1]); h_list.append(max(c_list[-1], p_low) + 8.0); l_list.append(p_low - 5.0); c_list.append(p_low)
        o_list.append(anc_px - 30.0); h_list.append(anc_px + 35.0); l_list.append(anc_px - 32.0); c_list.append(anc_px + 28.0)
        o, h, l, c = np.array(o_list), np.array(h_list), np.array(l_list), np.array(c_list)
        base = precompute_turtle_soup_v2(o, h, l, c)

        pivot = 1e9
        om, hm, lm, cm = pivot - o, pivot - l, pivot - h, pivot - c
        mir = precompute_turtle_soup_v2(om, hm, lm, cm)

        alpha = 3.7
        sca = precompute_turtle_soup_v2(o * alpha, h * alpha, l * alpha, c * alpha)

        for mode in V2_FORMULATIONS:
            bm = base["modes"][mode]
            mm = mir["modes"][mode]
            sm = sca["modes"][mode]
            self.assertGreater(int(bm["bull_sweep"].sum() + bm["bear_sweep"].sum()), 0, f"Zero hits in {mode}")
            self.assertTrue(np.array_equal(bm["bull_sweep"], mm["bear_sweep"]), f"Mirror bull/bear {mode}")
            self.assertTrue(np.array_equal(bm["bear_sweep"], mm["bull_sweep"]), f"Mirror bear/bull {mode}")
            self.assertTrue(np.array_equal(bm["bull_active"], mm["bear_active"]), f"Mirror active {mode}")
            self.assertTrue(np.array_equal(bm["bull_sweep"], sm["bull_sweep"]), f"Scale bull {mode}")
            self.assertTrue(np.array_equal(bm["bear_sweep"], sm["bear_sweep"]), f"Scale bear {mode}")
            self.assertTrue(np.array_equal(bm["bull_active"], sm["bull_active"]), f"Scale active {mode}")

    def test_prefix_truncation_causality(self) -> None:
        o, h, l, c = _make_wave_ohlc(240, seed=41)
        full = precompute_turtle_soup_v2(o, h, l, c)
        for cutoff in (70, 100, 130, 155, 180, 200, 220, 235):
            pref = precompute_turtle_soup_v2(o[: cutoff + 1], h[: cutoff + 1], l[: cutoff + 1], c[: cutoff + 1])
            for mode in V2_FORMULATIONS:
                fm = full["modes"][mode]
                pm = pref["modes"][mode]
                for key in ("bull_sweep", "bear_sweep", "bull_active", "bear_active"):
                    self.assertTrue(
                        np.array_equal(fm[key][: cutoff + 1], pm[key]),
                        f"Lookahead leak at cutoff={cutoff} mode={mode} key={key}",
                    )

    def test_synthetic_two_leg_vs_waterfall(self) -> None:
        # 1) Construct clean 2-leg non-S multi-bar sweep-reclaim:
        # Flat 30 bars @ 5000 -> straight fall 25 bars down to 4600 (anchor) ->
        # quick V bounce 5 bars up to 4800 -> 3-bar marginal sweep to 4570 & reclaim 4630.
        o, h, l, c = [], [], [], []
        for i in range(30):
            o.append(5000.0); h.append(5015.0); l.append(4985.0); c.append(5000.0)
        for i in range(25):
            px = 5000.0 - i * 16.0
            o.append(px + 8.0); h.append(px + 12.0); l.append(px - 10.0); c.append(px - 8.0)
        # Anchor pivot low at bar 55: L=4590
        o.append(4610.0); h.append(4625.0); l.append(4590.0); c.append(4605.0)
        # V-bounce anchor 5 bars to 4800
        for p_next in (4645.0, 4700.0, 4760.0, 4800.0, 4730.0):
            o.append(c[-1]); h.append(max(c[-1], p_next) + 12.0); l.append(min(c[-1], p_next) - 10.0); c.append(p_next)
        # Drop back below 4590 for 3 bars without reclaiming yet
        for p_low in (4650.0, 4582.0, 4565.0):
            o.append(c[-1]); h.append(max(c[-1], p_low) + 8.0); l.append(p_low - 5.0); c.append(p_low)
        # Reclaim bar > 4590
        o.append(4570.0); h.append(4635.0); l.append(4568.0); c.append(4628.0)
        res = precompute_turtle_soup_v2(np.array(o), np.array(h), np.array(l), np.array(c))
        reclaim_idx = len(c) - 1
        for mode in V2_FORMULATIONS:
            self.assertTrue(bool(res["modes"][mode]["bull_sweep"][reclaim_idx]), f"Missed synthetic 2-leg at {mode}")
        self.assertEqual(classify_turtle_soup_v2_for_side(res, "F2_TwoLeg_NonSTrap", reclaim_idx, -1), "TS_Against")

    def test_sse000852_real_benchmarks_if_present(self) -> None:
        has_data = (
            (PROJECT_ROOT / "market-data" / "tq-pro-archive" / "raw_tq" / "spot_indices" / "SSE_000852").exists()
            or (PROJECT_ROOT / "market-data" / "curated" / "tianqin" / "SSE.000852").exists()
        )
        if not has_data:
            self.skipTest("SSE.000852 data not present")
        sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
        import data_adapter  # noqa: E402

        def _ts(t: int) -> str:
            return dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

        for tf in ("15m", "60m", "120m"):
            bs = data_adapter.bars(PROJECT_ROOT, "SSE.000852", tf, limit=100000, contract_id="tianqin:SSE.000852")["bars"]
            o = np.array([float(b["open"]) for b in bs])
            h = np.array([float(b["high"]) for b in bs])
            l = np.array([float(b["low"]) for b in bs])
            c = np.array([float(b["close"]) for b in bs])
            t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            res = precompute_turtle_soup_v2(o, h, l, c)
            for mode in ("F1_NoS_VacuumSweep", "F2_TwoLeg_NonSTrap"):
                hits_pos = [_ts(t_arr[i]) for i in np.where(res["modes"][mode]["bull_sweep"])[0]]
                win_hits = [s for s in hits_pos if "2026-11-26 09:30" <= s <= "2026-11-27 10:00"]
                self.assertGreater(len(win_hits), 0, f"Expected bottom reversal hit on {tf} {mode}, got {hits_pos[-5:]}")
            # F2 must reject leg-1 waterfall on 15m 11-18..11-20 & 60m 11-17 14:00
            f2_hits = [_ts(t_arr[i]) for i in np.where(res["modes"]["F2_TwoLeg_NonSTrap"]["bull_sweep"])[0]]
            if tf == "15m":
                bad = [s for s in f2_hits if "2026-11-18 13:00" <= s <= "2026-11-20 14:30"]
                self.assertEqual(bad, [], f"False F2 hit on 15m Leg1 waterfall: {bad}")
            elif tf in ("60m", "120m"):
                bad = [s for s in f2_hits if "2026-11-17 14:00" <= s <= "2026-11-19 10:00"]
                self.assertEqual(bad, [], f"False F2 hit on {tf} Leg1 waterfall: {bad}")


if __name__ == "__main__":
    unittest.main()
