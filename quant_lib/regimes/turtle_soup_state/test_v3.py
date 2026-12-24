"""Unit tests for Turtle Soup v3 5-state Breakout-Exhaustion FSM (`D-75 / D-78`)."""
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
from quant_lib.regimes.turtle_soup_state.v2 import precompute_turtle_soup_v2  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v3 import (  # noqa: E402
    STATE_S2_SHELF_COILING,
    STATE_S3_BREAKOUT_THRUST,
    STATE_S4_DANGER_CLIMAX_REV,
    V3_FORMULATIONS,
    classify_ts_v3_for_entry,
    precompute_turtle_soup_v3,
)


def _make_wave_ohlc(n: int = 240, seed: int = 37) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.float64)
    c = 3000.0 + 180.0 * np.sin(t / 18.0) + 15.0 * np.sin(t / 3.5) + rng.normal(0.0, 4.0, size=n)
    o = np.concatenate([[c[0] - 2.0], c[:-1] + rng.normal(0.0, 1.5, size=n - 1)])
    h = np.maximum(o, c) + np.abs(rng.normal(5.0, 2.5, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(5.0, 2.5, size=n))
    return o, h, l, c


def _make_extended_box_break_fixture() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build a synthetic 20-bar non-S waterfall -> shelf coiling -> breakout -> tip 2-bar reversal."""
    o0, h0, l0, c0 = _make_wave_ohlc(220, seed=43)
    o_list, h_list, l_list, c_list = o0.tolist(), h0.tolist(), l0.tolist(), c0.tolist()
    px = c_list[-1]
    # 20 bars persistent drop without S-wave
    for i in range(20):
        px -= 18.0
        o_list.append(px + 9.0)
        h_list.append(px + 13.0)
        l_list.append(px - 10.0)
        c_list.append(px - 8.0)
    # Anchor pivot at end of leg1
    anc = c_list[-1]
    o_list.append(anc + 4.0); h_list.append(anc + 10.0); l_list.append(anc - 22.0); c_list.append(anc - 10.0)
    shelf_low = l_list[-1]
    # 5-bar coiling bounce (>= 1.2 ATR) not exceeding shelf_low
    for off in (25.0, 55.0, 85.0, 70.0, 45.0):
        o_list.append(c_list[-1])
        c_new = shelf_low + off
        h_list.append(max(c_list[-1], c_new) + 12.0)
        l_list.append(min(c_list[-1], c_new) - 6.0)
        c_list.append(c_new)
    # 2 breakout bars piercing shelf_low by ~1.5 ATR
    o_list.append(c_list[-1]); h_list.append(c_list[-1] + 4.0); l_list.append(shelf_low - 15.0); c_list.append(shelf_low - 12.0)
    o_list.append(c_list[-1]); h_list.append(c_list[-1] + 4.0); l_list.append(shelf_low - 38.0); c_list.append(shelf_low - 32.0)
    # Tip 2-bar sweep-reclaim bar
    o_list.append(shelf_low - 30.0); h_list.append(shelf_low + 18.0); l_list.append(shelf_low - 42.0); c_list.append(shelf_low + 12.0)
    return np.array(o_list), np.array(h_list), np.array(l_list), np.array(c_list)


class TestTurtleSoupV3(unittest.TestCase):
    def test_ast_purity_and_v1_v2_unmodified(self) -> None:
        src = (HERE / "v3.py").read_text(encoding="utf-8")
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
        self.assertEqual(precompute_turtle_soup_masks(o, h, l, c)["n"], 120)
        self.assertEqual(precompute_turtle_soup_v2(o, h, l, c)["n"], 120)

    def test_mirror_and_scale_invariance(self) -> None:
        o, h, l, c = _make_extended_box_break_fixture()
        base = precompute_turtle_soup_v3(o, h, l, c)

        pivot = 1e9
        om, hm, lm, cm = pivot - o, pivot - l, pivot - h, pivot - c
        mir = precompute_turtle_soup_v3(om, hm, lm, cm)

        alpha = 3.7
        sca = precompute_turtle_soup_v3(o * alpha, h * alpha, l * alpha, c * alpha)

        for mode in V3_FORMULATIONS:
            bm = base["modes"][mode]
            mm = mir["modes"][mode]
            sm = sca["modes"][mode]
            self.assertGreater(int(bm["onset_down"].sum() + bm["onset_up"].sum()), 0, f"Zero hits in {mode}")
            for k_up, k_dn in (
                ("state_up", "state_down"),
                ("raw_trig_up", "raw_trig_down"),
                ("onset_up", "onset_down"),
                ("s2_onset_up", "s2_onset_down"),
                ("danger_active_up", "danger_active_down"),
            ):
                self.assertTrue(np.array_equal(bm[k_up], mm[k_dn]), f"Mirror {k_up}->{k_dn} {mode}")
                self.assertTrue(np.array_equal(bm[k_dn], mm[k_up]), f"Mirror {k_dn}->{k_up} {mode}")
                self.assertTrue(np.array_equal(bm[k_up], sm[k_up]), f"Scale {k_up} {mode}")
                self.assertTrue(np.array_equal(bm[k_dn], sm[k_dn]), f"Scale {k_dn} {mode}")

    def test_prefix_truncation_causality(self) -> None:
        o, h, l, c = _make_extended_box_break_fixture()
        full = precompute_turtle_soup_v3(o, h, l, c)
        n_tot = len(c)
        cutoffs = [max(55, int(n_tot * k / 11)) for k in range(1, 11)]
        for cutoff in cutoffs:
            pref = precompute_turtle_soup_v3(o[: cutoff + 1], h[: cutoff + 1], l[: cutoff + 1], c[: cutoff + 1])
            for mode in V3_FORMULATIONS:
                fm = full["modes"][mode]
                pm = pref["modes"][mode]
                for key in (
                    "state_up",
                    "state_down",
                    "raw_trig_up",
                    "raw_trig_down",
                    "onset_up",
                    "onset_down",
                    "s2_onset_up",
                    "s2_onset_down",
                    "danger_active_up",
                    "danger_active_down",
                ):
                    self.assertTrue(
                        np.array_equal(fm[key][: cutoff + 1], pm[key]),
                        f"Lookahead leak at cutoff={cutoff} mode={mode} key={key}",
                    )

    def test_synthetic_phase_sequence_and_classify_api(self) -> None:
        o, h, l, c = _make_extended_box_break_fixture()
        res = precompute_turtle_soup_v3(o, h, l, c)
        idx_rev = len(c) - 1
        idx_brk = len(c) - 2
        idx_coil = len(c) - 5
        for mode in V3_FORMULATIONS:
            st = res["modes"][mode]["state_down"]
            self.assertEqual(int(st[idx_coil]), STATE_S2_SHELF_COILING, f"Expected S2 coil in {mode}")
            self.assertEqual(int(st[idx_brk]), STATE_S3_BREAKOUT_THRUST, f"Expected S3 breakout in {mode}")
            self.assertEqual(int(st[idx_rev]), STATE_S4_DANGER_CLIMAX_REV, f"Expected S4 danger at tip in {mode}")
            self.assertEqual(classify_ts_v3_for_entry(res, mode, idx_rev, -1), "DZ_LateChase")
            self.assertEqual(classify_ts_v3_for_entry(res, mode, idx_rev, +1), "DZ_CounterKnife")

    def test_sse000852_real_benchmarks_6_windows(self) -> None:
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

        def _load(tf: str):
            bs = data_adapter.bars(PROJECT_ROOT, "SSE.000852", tf, limit=100000, contract_id="tianqin:SSE.000852")["bars"]
            o = np.array([float(b["open"]) for b in bs])
            h = np.array([float(b["high"]) for b in bs])
            l = np.array([float(b["low"]) for b in bs])
            c = np.array([float(b["close"]) for b in bs])
            t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            return o, h, l, c, t_arr

        # 1) 2d 2026-09-23 ~ 2026-11-16 MUST be negative (0 hits on F1 & F2)
        o2, h2, l2, c2, t2 = _load("2d")
        r2 = precompute_turtle_soup_v3(o2, h2, l2, c2)
        for mode in ("F1_RibbonNoS_BoxBreak_TipK", "F2_FastCarrier_BoxBreak_TipK"):
            bad_2d = [_ts(t2[i]) for i in np.where(r2["modes"][mode]["raw_trig_down"])[0] if "2026-09-23 00:00" <= _ts(t2[i]) <= "2026-11-16 00:00"]
            self.assertEqual(bad_2d, [], f"2d false positive in {mode}: {bad_2d}")

        # 2) 240m 2026-11-26 12:00 ~ 11-27 08:00 MUST hit on F2 (primary 240m positive)
        o240, h240, l240, c240, t240 = _load("240m")
        r240 = precompute_turtle_soup_v3(o240, h240, l240, c240)
        f2_240 = [_ts(t240[i]) for i in np.where(r240["modes"]["F2_FastCarrier_BoxBreak_TipK"]["raw_trig_down"])[0]]
        self.assertIn("2026-11-26 12:00", f2_240, f"240m missed 11-26 12:00 wick-reject: {f2_240[-5:]}")
        self.assertIn("2026-11-27 08:00", f2_240, f"240m missed 11-27 08:00 engulf reclaim: {f2_240[-5:]}")

        # 3) 15m 2 box negatives vs 2 breakout+reversal K positives
        o15, h15, l15, c15, t15 = _load("15m")
        r15 = precompute_turtle_soup_v3(o15, h15, l15, c15)
        for mode in ("F1_RibbonNoS_BoxBreak_TipK", "F2_FastCarrier_BoxBreak_TipK"):
            hits15 = set(_ts(t15[i]) for i in np.where(r15["modes"][mode]["raw_trig_down"])[0])
            box1_bad = [s for s in hits15 if "2026-11-20 09:30" <= s <= "2026-11-20 14:15"]
            box2_bad = [s for s in hits15 if "2026-11-25 10:30" <= s <= "2026-11-26 13:30"]
            self.assertEqual(box1_bad, [], f"15m Box1 false hit in {mode}: {box1_bad}")
            self.assertEqual(box2_bad, [], f"15m Box2 false hit in {mode}: {box2_bad}")
            self.assertIn("2026-11-23 10:45", hits15, f"15m Brk1 10:45 missed in {mode}")
            self.assertIn("2026-11-23 11:00", hits15, f"15m Brk1 11:00 confirm missed in {mode}")
            self.assertIn("2026-11-26 14:15", hits15, f"15m Brk2 14:15 TB2 missed in {mode}")


if __name__ == "__main__":
    unittest.main()
