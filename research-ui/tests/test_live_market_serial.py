import unittest
from datetime import datetime, timezone

from live_market_serial import normalize_serial


def row(epoch, serial):
    return {"datetime": epoch * 1_000_000_000, "id": serial, "open": 10, "high": 12,
            "low": 9, "close": 11, "volume": 2, "close_oi": 3}


class LiveSerialTests(unittest.TestCase):
    def test_tail_and_wall_clock_are_explicit(self):
        captured = datetime.fromtimestamp(1_700_000_060, timezone.utc).isoformat()
        result = normalize_serial([row(1_700_000_000, 10), row(1_700_000_060, 12)], captured_at=captured)
        self.assertTrue(result[0]["is_complete"])
        self.assertFalse(result[-1]["is_complete"])
        self.assertTrue(result[-1]["gap_before"])
        self.assertEqual(result[0]["time"], 1_700_000_000 + 8 * 3600)
        self.assertTrue(normalize_serial([row(1_700_000_000, 10)], captured_at=captured, tail_closed=True)[0]["is_complete"])

    def test_rejects_future_duplicates_and_bad_prices(self):
        captured = datetime.fromtimestamp(1_700_000_060, timezone.utc).isoformat()
        for records in ([row(1_700_000_061, 1)], [row(1_700_000_000, 1), row(1_700_000_000, 2)],
                        [{**row(1_700_000_000, 1), "close": 99}]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                normalize_serial(records, captured_at=captured)


if __name__ == "__main__":
    unittest.main()
