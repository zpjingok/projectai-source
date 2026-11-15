"""K-study tags K1/K2/K3/K>3 (ZPJ 2026-11-14): the server counts the bars of each K box on the frozen bars."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import candle_box_bar_counts  # noqa: E402


class CandleBoxCountTest(unittest.TestCase):
    def test_counts_bars_inside_each_box(self):
        bars = [{"time": t} for t in (100, 200, 300, 400, 500)]
        sample = {"entry_candles": {"start_time": 200, "end_time": 400}, "exit_candles": {"start_time": 500, "end_time": 500}}
        self.assertEqual(candle_box_bar_counts(sample, bars), {"entry_candles": 3, "exit_candles": 1})

    def test_session_gap_counts_real_bars_only(self):
        bars = [{"time": 100}, {"time": 5000}]
        self.assertEqual(candle_box_bar_counts({"entry_candles": {"start_time": 100, "end_time": 5000}}, bars)["entry_candles"], 2)

    def test_missing_box_is_none_and_reversed_box_works(self):
        out = candle_box_bar_counts({"entry_candles": None, "exit_candles": {"start_time": 300, "end_time": 100}}, [{"time": 100}, {"time": 300}, {}])
        self.assertEqual(out, {"entry_candles": None, "exit_candles": 2})


if __name__ == "__main__":
    unittest.main()
