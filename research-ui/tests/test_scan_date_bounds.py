import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import server


class ScanDateBoundsTests(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            {"id": "mt4:AAA", "symbol": "AAA", "timeframes": ["1d", "5m"]},
            {"id": "mt4:BBB", "symbol": "BBB", "timeframes": ["1d"]},
        ]

    def test_bounds_use_complete_bars_across_all_targets(self):
        def read_bars(_project, symbol, timeframe, limit, contract_id, *, copy_result):
            self.assertEqual(limit, 0)
            self.assertFalse(copy_result)
            values = {
                ("AAA", "5m"): [
                    {"time": 20, "is_complete": True},
                    {"time": 40, "is_complete": False},
                ],
                ("BBB", "1d"): [
                    {"time": 10, "is_complete": True},
                    {"time": 50, "is_complete": True},
                ],
            }
            return {"bars": values[(symbol, timeframe)]}

        with patch.object(server, "contracts", return_value=self.catalog), patch.object(server, "bars", side_effect=read_bars):
            result = server.scan_date_bounds([
                {"contract_id": "mt4:AAA", "timeframe": "5m"},
                {"contract_id": "mt4:BBB", "timeframe": "1d"},
            ])

        self.assertEqual(result, {"from_time": 10, "to_time": 50, "complete_bar_count": 3})

    def test_empty_complete_range_returns_null_bounds(self):
        with patch.object(server, "contracts", return_value=self.catalog), patch.object(
            server, "bars", return_value={"bars": [{"time": 10, "is_complete": False}]}
        ):
            self.assertEqual(server.scan_date_bounds([{"contract_id": "mt4:AAA", "timeframe": "1d"}]),
                             {"from_time": None, "to_time": None, "complete_bar_count": 0})

    def test_rejects_non_catalog_target(self):
        with patch.object(server, "contracts", return_value=self.catalog):
            with self.assertRaises(ValueError):
                server.scan_date_bounds([{"contract_id": "mt4:AAA", "timeframe": "240m"}])


if __name__ == "__main__":
    unittest.main()
