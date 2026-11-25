"""Unit tests for neutral K-line geometric lego library (`quant_lib/regimes/kline_primitives`)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.regimes.kline_primitives import (  # noqa: E402
    classify_kline_polarity,
    prepare_kline_arrays,
    scan_consec_k,
    scan_fractal,
    scan_fractal_seq,
    scan_single_k,
    scan_trend_k,
)


def _make_wave_bars(n: int = 160, seed: int = 7) -> list[dict]:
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


def _make_fractal_seq_bars() -> list[dict]:
    """Construct clean synthetic bars containing both Top->Bottom (+1) and Bottom->Top (-1) sequences."""
    bars: list[dict] = []
    # 30 warmup bars with stable ATR ~ 10
    for i in range(30):
        base = 2000.0 + (i % 2) * 2.0
        bars.append({
            "time": 1795000000 + i * 3600,
            "open": base - 2.0,
            "high": base + 5.0,
            "low": base - 5.0,
            "close": base + 2.0,
            "gap_before": "0",
            "is_complete": "1",
        })
    # Top fractal at bars 30, 31, 32 (confirm at 32, side=-1)
    bars.append({"time": 1795000000 + 30 * 3600, "open": 2000.0, "high": 2012.0, "low": 1998.0, "close": 2010.0, "gap_before": "0", "is_complete": "1"})
    bars.append({"time": 1795000000 + 31 * 3600, "open": 2010.0, "high": 2026.0, "low": 2008.0, "close": 2014.0, "gap_before": "0", "is_complete": "1"})
    bars.append({"time": 1795000000 + 32 * 3600, "open": 2014.0, "high": 2015.0, "low": 1990.0, "close": 1991.0, "gap_before": "0", "is_complete": "1"})
    # Follow-up bottom fractal at bars 34, 35, 36 (confirm at 36, side=+1 -> TopThenBottom!)
    bars.append({"time": 1795000000 + 33 * 3600, "open": 1991.0, "high": 1994.0, "low": 1986.0, "close": 1988.0, "gap_before": "0", "is_complete": "1"})
    bars.append({"time": 1795000000 + 34 * 3600, "open": 1988.0, "high": 1992.0, "low": 1978.0, "close": 1980.0, "gap_before": "0", "is_complete": "1"})
    bars.append({"time": 1795000000 + 35 * 3600, "open": 1980.0, "high": 1982.0, "low": 1966.0, "close": 1976.0, "gap_before": "0", "is_complete": "1"})
    bars.append({"time": 1795000000 + 36 * 3600, "open": 1976.0, "high": 2002.0, "low": 1974.0, "close": 2001.0, "gap_before": "0", "is_complete": "1"})
    return bars


def _mirror_bars(bars: list[dict], pivot: float = 5000.0) -> list[dict]:
    return [
        {
            "time": b["time"],
            "open": pivot - b["open"],
            "high": pivot - b["low"],
            "low": pivot - b["high"],
            "close": pivot - b["close"],
            "gap_before": b["gap_before"],
            "is_complete": b["is_complete"],
        }
        for b in bars
    ]


class TestKlinePrimitives(unittest.TestCase):
    def test_classify_kline_polarity(self) -> None:
        self.assertEqual(classify_kline_polarity(1, 1), "good_k")
        self.assertEqual(classify_kline_polarity(-1, -1), "good_k")
        self.assertEqual(classify_kline_polarity(1, -1), "bad_k")
        self.assertEqual(classify_kline_polarity(-1, 1), "bad_k")
        self.assertEqual(classify_kline_polarity(0, 1), "neutral")
        self.assertEqual(classify_kline_polarity(1, 0), "neutral")

    def test_gap_before_string_zero_is_false(self) -> None:
        bars = _make_wave_bars(60)
        prep = prepare_kline_arrays(bars)
        self.assertFalse(bool(np.any(prep["gb"])))
        self.assertTrue(bool(np.all(prep["ic"])))
        self.assertTrue(bool(np.all(np.isfinite(prep["atr"][20:]))))

    def test_all_scanners_mirror_and_p0_causal(self) -> None:
        bars = _make_wave_bars(160)
        bars_m = _mirror_bars(bars)
        for name, fn in (
            ("single_k", scan_single_k),
            ("fractal", scan_fractal),
            ("consec_k", scan_consec_k),
            ("trend_k", scan_trend_k),
        ):
            s1 = fn(bars, "KQ.i@SHFE.rb")
            s2 = fn(bars_m, "KQ.i@SHFE.rb")
            self.assertGreater(len(s1), 0, f"Expected non-empty signals for {name}")
            self.assertEqual(
                [(x["sig_idx"], x["side"]) for x in s1],
                [(x["sig_idx"], -x["side"]) for x in s2],
                f"Mirror symmetry mismatch in {name}",
            )
            for ev in s1:
                j = int(ev["sig_idx"])
                sub = fn(bars[: j + 1], "KQ.i@SHFE.rb")
                self.assertTrue(
                    any(int(x["sig_idx"]) == j and int(x["side"]) == int(ev["side"]) for x in sub),
                    f"P0 truncation mismatch in {name} at bar {j}",
                )

    def test_fractal_seq_top_then_bottom_and_mirror(self) -> None:
        bars = _make_fractal_seq_bars()
        bars_m = _mirror_bars(bars)
        seq = scan_fractal_seq(bars, "KQ.i@SHFE.rb", max_gap_bars=12, require_ma_interact=False)
        seq_m = scan_fractal_seq(bars_m, "KQ.i@SHFE.rb", max_gap_bars=12, require_ma_interact=False)

        self.assertEqual(len(seq), 1)
        self.assertEqual(seq[0]["sig_idx"], 36)
        self.assertEqual(seq[0]["prev_sig_idx"], 32)
        self.assertEqual(seq[0]["side"], 1)
        self.assertEqual(seq[0]["trig"], "TopThenBottom")

        self.assertEqual(len(seq_m), 1)
        self.assertEqual(seq_m[0]["sig_idx"], 36)
        self.assertEqual(seq_m[0]["prev_sig_idx"], 32)
        self.assertEqual(seq_m[0]["side"], -1)
        self.assertEqual(seq_m[0]["trig"], "BottomThenTop")

        # P0 truncation on fractal_seq
        sub = scan_fractal_seq(bars[:37], "KQ.i@SHFE.rb", max_gap_bars=12, require_ma_interact=False)
        self.assertEqual([(x["sig_idx"], x["side"]) for x in sub], [(36, 1)])


if __name__ == "__main__":
    unittest.main()
