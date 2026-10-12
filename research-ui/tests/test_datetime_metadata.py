"""Parquet timestamp metadata must survive HTTP and sample JSON persistence."""
import json
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from data_adapter import _normal


class DatetimeMetadataTest(unittest.TestCase):
    def test_normalized_bar_is_json_safe_without_losing_time_metadata(self):
        row = _normal({
            "timestamp": datetime(2026, 9, 16, 9, 1),
            "open": 10, "high": 12, "low": 9, "close": 11,
            "begin_time": datetime(2026, 9, 16, 9, 0),
            "end_time": datetime(2026, 9, 16, 9, 1),
            "known_time": datetime(2026, 9, 16, 9, 1),
            "trading_date": date(2026, 9, 16),
        })
        result = json.loads(json.dumps(row, allow_nan=False))
        self.assertEqual(result["bar_start"], "2026-09-16T09:00:00")
        self.assertEqual(result["bar_end"], "2026-09-16T09:01:00")
        self.assertEqual(result["known_time"], "2026-09-16T09:01:00")
        self.assertEqual(result["trading_date"], "2026-09-16")
        self.assertEqual(result["close"], 11)


if __name__ == "__main__":
    unittest.main()
