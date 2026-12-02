"""Unit tests for STR-V2-0010 Good-K forward incubator plugins (D-73)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for _p in (HERE, PROJECT_ROOT, HERE / "incubator" / "strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _goodk_core as gkc  # noqa: E402
from incubator import runner as inc_runner  # noqa: E402
from incubator.strategies._archive import (  # noqa: E402
    cand_goodk_consec_v2,
    cand_goodk_fractal_v1,
    cand_goodk_single_k1_v1,
    cand_goodk_trend_v1,
)


def _make_test_bars(n: int = 160, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    base_p = 2000.0 + 45.0 * np.sin(t / 11.0) + 0.4 * t
    c = base_p + rng.normal(0.0, 2.2, size=n)
    o = np.concatenate([[c[0] - 1.0], c[:-1] + rng.normal(0.0, 0.7, size=n - 1)])
    h = np.maximum(o, c) + np.abs(rng.normal(1.2, 0.8, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(1.2, 0.8, size=n))
    return [
        {
            "time": int(1795000000 + i * 3600),
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
            "gap_before": "0",
            "is_complete": "1",
        }
        for i in range(n)
    ]


class TestGoodKIncubatorPlugins(unittest.TestCase):
    def test_gap_before_string_zero_is_false(self) -> None:
        bars = _make_test_bars(60)
        prep = gkc.prepare_goodk_arrays(bars)
        self.assertFalse(bool(np.any(prep["gb"])))
        self.assertTrue(bool(np.all(prep["ic"])))
        self.assertTrue(bool(np.all(np.isfinite(prep["atr"][20:]))))

    def test_mirror_symmetry_and_p0_causal_truncation(self) -> None:
        bars = _make_test_bars(160)
        bars_mirror = [
            {
                "time": b["time"],
                "open": 5000.0 - b["open"],
                "high": 5000.0 - b["low"],
                "low": 5000.0 - b["high"],
                "close": 5000.0 - b["close"],
                "gap_before": "0",
                "is_complete": "1",
            }
            for b in bars
        ]
        for mod in (
            cand_goodk_single_k1_v1,
            cand_goodk_fractal_v1,
            cand_goodk_consec_v2,
            cand_goodk_trend_v1,
        ):
            s1 = mod.detect_signals("KQ.i@SHFE.rb", "60m", bars, {"60m": bars})
            s2 = mod.detect_signals("KQ.i@SHFE.rb", "60m", bars_mirror, {"60m": bars_mirror})
            self.assertGreater(len(s1), 0, f"Expected signals from {mod.STRATEGY_ID}")
            self.assertEqual(
                [(x["sig_idx"], x["side"]) for x in s1],
                [(x["sig_idx"], -x["side"]) for x in s2],
                f"Mirror mismatch in {mod.STRATEGY_ID}",
            )
            for s in s1:
                j = int(s["sig_idx"])
                sub = mod.detect_signals("KQ.i@SHFE.rb", "60m", bars[: j + 1], {"60m": bars[: j + 1]})
                self.assertTrue(
                    any(int(x["sig_idx"]) == j and int(x["side"]) == int(s["side"]) for x in sub),
                    f"P0 truncation mismatch in {mod.STRATEGY_ID} at bar {j}",
                )

    def test_runner_excludes_retired_goodk_plugins(self) -> None:
        discovered = inc_runner.discover_strategies()
        ids = {d["strategy_id"] for d in discovered}
        for expected in (
            "cand_goodk_single_k1_v1",
            "cand_goodk_fractal_v1",
            "cand_goodk_consec_v2",
            "cand_goodk_trend_v1",
        ):
            self.assertNotIn(expected, ids)


if __name__ == "__main__":
    unittest.main()
