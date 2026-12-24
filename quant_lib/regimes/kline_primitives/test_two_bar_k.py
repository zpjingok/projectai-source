"""Unit tests for 2-bar reversal / sweep-reclaim primitive (`two_bar_k.py`)."""
from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_lib.regimes.kline_primitives.two_bar_k import TWO_BAR_MODES, scan_two_bar_k  # noqa: E402


def _make_wave_bars(n: int = 180, seed: int = 17) -> list[dict]:
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    base_p = 2200.0 + 55.0 * np.sin(t / 9.0) + 0.35 * t
    c = base_p + rng.normal(0.0, 2.5, size=n)
    o = np.concatenate([[c[0] - 1.0], c[:-1] + rng.normal(0.0, 1.0, size=n - 1)])
    h = np.maximum(o, c) + np.abs(rng.normal(1.8, 1.0, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(1.8, 1.0, size=n))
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


def _make_synthetic_warmup(n: int = 35, base: float = 5500.0) -> list[dict]:
    bars: list[dict] = []
    for i in range(n):
        lvl = base + (i % 2) * 4.0
        bars.append(
            {
                "time": 1795000000 + i * 900,
                "open": lvl - 6.0,
                "high": lvl + 15.0,
                "low": lvl - 15.0,
                "close": lvl + 6.0,
                "gap_before": "0",
                "is_complete": "1",
            }
        )
    return bars


class TestTwoBarK(unittest.TestCase):
    def test_mirror_symmetry_all_modes(self) -> None:
        bars = _make_wave_bars(200)
        bars_m = _mirror_bars(bars, pivot=5000.0)
        for mode in (*TWO_BAR_MODES, "UNION"):
            s1 = scan_two_bar_k(bars, "KQ.i@SHFE.rb", mode=mode)
            s2 = scan_two_bar_k(bars_m, "KQ.i@SHFE.rb", mode=mode)
            self.assertGreater(len(s1), 0, f"Expected signals for mode={mode}")
            self.assertEqual(
                [(x["sig_idx"], x["side"], x["trig"]) for x in s1],
                [(x["sig_idx"], -x["side"], x["trig"]) for x in s2],
                f"Mirror symmetry mismatch for mode={mode}",
            )

    def test_causality_prefix_truncation(self) -> None:
        bars = _make_wave_bars(160)
        full = [(x["sig_idx"], x["side"], x["trig"]) for x in scan_two_bar_k(bars, "KQ.i@SHFE.rb", mode="UNION")]
        for cutoff in (60, 100, 130):
            pref = [(x["sig_idx"], x["side"], x["trig"]) for x in scan_two_bar_k(bars[: cutoff + 1], "KQ.i@SHFE.rb", mode="UNION")]
            self.assertEqual(pref, [s for s in full if s[0] <= cutoff], f"Lookahead leak at cutoff={cutoff}")

    def test_gap_before_blocks_pair(self) -> None:
        bars = _make_synthetic_warmup(35)
        # Bar 35 bearish, Bar 36 sweeps low and reclaims 86%
        bars.append({"time": 1795000000 + 35 * 900, "open": 5508.0, "high": 5514.0, "low": 5463.0, "close": 5476.0, "gap_before": "0", "is_complete": "1"})
        bars.append({"time": 1795000000 + 36 * 900, "open": 5476.0, "high": 5520.0, "low": 5455.0, "close": 5504.0, "gap_before": "0", "is_complete": "1"})
        hits_clean = [x for x in scan_two_bar_k(bars, "SSE.000852", mode="TB2_SweepReclaim") if x["sig_idx"] == 36]
        self.assertEqual(len(hits_clean), 1)

        bars_gap = [dict(b) for b in bars]
        bars_gap[36]["gap_before"] = "1"
        hits_gap = [x for x in scan_two_bar_k(bars_gap, "SSE.000852", mode="TB2_SweepReclaim") if x["sig_idx"] == 36]
        self.assertEqual(len(hits_gap), 0)

    def test_synthetic_sweep_reclaim_vs_weak_bounce(self) -> None:
        bars = _make_synthetic_warmup(35)
        # Strong sweep reclaim: reclaim >= 0.75 & p_box >= 2/3 -> PASS
        bars.append({"time": 1795000000 + 35 * 900, "open": 5508.0, "high": 5514.0, "low": 5463.0, "close": 5476.0, "gap_before": "0", "is_complete": "1"})
        bars.append({"time": 1795000000 + 36 * 900, "open": 5476.0, "high": 5520.0, "low": 5455.0, "close": 5503.0, "gap_before": "0", "is_complete": "1"})
        # Shallow bounce (like 15m 09:45): reclaim ~ 0.27 & p_box ~ 0.33 -> REJECT
        bars.append({"time": 1795000000 + 37 * 900, "open": 5600.0, "high": 5605.0, "low": 5520.0, "close": 5525.0, "gap_before": "0", "is_complete": "1"})
        bars.append({"time": 1795000000 + 38 * 900, "open": 5525.0, "high": 5560.0, "low": 5510.0, "close": 5545.0, "gap_before": "0", "is_complete": "1"})

        hits = scan_two_bar_k(bars, "SSE.000852", mode="TB2_SweepReclaim")
        hit_idxs = [(x["sig_idx"], x["side"]) for x in hits]
        self.assertIn((36, 1), hit_idxs)
        self.assertNotIn((38, 1), hit_idxs)

    def test_real_sse000852_benchmarks_if_present(self) -> None:
        has_data = (
            (PROJECT_ROOT / "market-data" / "tq-pro-archive" / "raw_tq" / "spot_indices" / "SSE_000852").exists()
            or (PROJECT_ROOT / "market-data" / "curated" / "tianqin" / "SSE.000852").exists()
        )
        if not has_data:
            self.skipTest("SSE.000852 data not present")
        sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
        import data_adapter  # noqa: E402

        def ts_str(t: int) -> str:
            return dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

        bs1d = data_adapter.bars(PROJECT_ROOT, "SSE.000852", "1d", limit=100000, contract_id="tianqin:SSE.000852")["bars"]
        hits_1d_ma = scan_two_bar_k(bs1d, "SSE.000852", mode="TB2_SweepReclaim", require_ma_interact=True)
        dates_1d = {(ts_str(bs1d[x["sig_idx"]]["time"])[:10], x["side"]) for x in hits_1d_ma}
        self.assertIn(("2026-11-12", -1), dates_1d)

        bs15 = data_adapter.bars(PROJECT_ROOT, "SSE.000852", "15m", limit=100000, contract_id="tianqin:SSE.000852")["bars"]
        hits_15 = scan_two_bar_k(bs15, "SSE.000852", mode="TB2_SweepReclaim", require_ma_interact=False)
        times_15 = {(ts_str(bs15[x["sig_idx"]]["time"]), x["side"]) for x in hits_15}
        self.assertIn(("2026-11-26 14:15", 1), times_15)
        for hm in ("2026-11-26 09:30", "2026-11-26 09:45", "2026-11-26 10:00", "2026-11-26 10:15", "2026-11-26 10:30"):
            self.assertNotIn((hm, 1), times_15)


if __name__ == "__main__":
    unittest.main()
