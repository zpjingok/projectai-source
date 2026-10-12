import csv
import tempfile
import unittest
from pathlib import Path

import index_store as store


def row(ts, sid, **changes):
    value = {
        "symbol": "KQ.i@DCE.p", "frequency": "1m", "timestamp_ns": str(ts),
        "serial_id": str(sid), "provider_time": str(ts), "duration_seconds": 60,
        "open": 10, "high": 12, "low": 9, "close": 11, "volume": 100,
        "open_oi": 200, "close_oi": 210, "open_interest": 210,
        "known_time": "2026-09-23T10:00:00+08:00", "gap_before": False,
    }
    value.update(changes)
    return value


class IndexStoreTests(unittest.TestCase):
    def test_exact_timestamp_string_survives_atomic_csv(self):
        exact = 1787061300123456789
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bars.csv"
            store.atomic_write_csv(path, [row(exact, 1)])
            saved = store.read_csv(path)[0]
        self.assertEqual(saved["timestamp_ns"], str(exact))

    def test_idempotent_overlap_appends_nothing(self):
        old = [row(100, 1), row(200, 2)]
        result = store.merge_rows(old, [row(200, 2), row(300, 3)], "KQ.i@DCE.p", "1m")
        self.assertEqual(result["overlap_count"], 1)
        self.assertEqual(result["appended_count"], 1)
        again = store.merge_rows(result["rows"], [row(200, 2), row(300, 3)], "KQ.i@DCE.p", "1m")
        self.assertEqual(again["appended_count"], 0)
        self.assertEqual(len(again["rows"]), 3)

    def test_any_ohlc_or_open_interest_overlap_conflict_quarantines_job(self):
        for field, changed in (("close", 10.5), ("open_oi", 999), ("close_oi", 999)):
            with self.subTest(field=field):
                result = store.merge_rows([row(100, 1)], [row(100, 1, **{field: changed})], "KQ.i@DCE.p", "1m")
                self.assertEqual(result["rows"][0]["close"], 11)
                self.assertEqual(len(result["quarantine_rows"]), 1)
                self.assertEqual(result["appended_count"], 0)

    def test_no_overlap_seam_classification_uses_serial_ids(self):
        old = [row(100, 10)]
        contiguous = store.merge_rows(old, [row(200, 11)], "KQ.i@DCE.p", "1m")
        self.assertEqual(contiguous["seam_status"], "unverified_seam")
        jumped = store.merge_rows(old, [row(200, 14)], "KQ.i@DCE.p", "1m")
        self.assertEqual(jumped["seam_status"], "confirmed_serial_gap")
        earlier = store.merge_rows([row(300, 12)], [row(100, 10)], "KQ.i@DCE.p", "1m")
        self.assertEqual(earlier["seam_status"], "outside_recent_window")

    def test_cross_segment_serial_regression_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "regress or repeat"):
            store.merge_rows([row(100, 10)], [row(200, 9)], "KQ.i@DCE.p", "1m")

    def test_serial_validation_preserves_source_order_and_identity(self):
        source = [
            {"datetime": 100, "id": 1, "symbol": "KQ.i@DCE.p", "duration": 60,
             "open": 10, "high": 12, "low": 9, "close": 11, "volume": 1,
             "open_oi": 2, "close_oi": 3},
            {"datetime": 200, "id": 2, "symbol": "KQ.i@DCE.p", "duration": 60,
             "open": 10, "high": 12, "low": 9, "close": 11, "volume": 1,
             "open_oi": 2, "close_oi": 3},
            {"datetime": 300, "id": 3, "symbol": "KQ.i@DCE.p", "duration": 60,
             "open": 10, "high": 12, "low": 9, "close": 11, "volume": 1,
             "open_oi": 2, "close_oi": 3},
        ]
        completed, placeholders = store.completed_rows_from_serial(source, "KQ.i@DCE.p", "1m", 60)
        self.assertEqual(len(completed), 2)
        self.assertEqual(placeholders, 0)
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            store.completed_rows_from_serial([source[1], source[0]], "KQ.i@DCE.p", "1m", 60)
        bad_symbol = [dict(x, symbol="KQ.i@SHFE.ru") for x in source]
        with self.assertRaisesRegex(ValueError, "symbol"):
            store.completed_rows_from_serial(bad_symbol, "KQ.i@DCE.p", "1m", 60)
        bad_duration = [dict(x, duration=300) for x in source]
        with self.assertRaisesRegex(ValueError, "duration"):
            store.completed_rows_from_serial(bad_duration, "KQ.i@DCE.p", "1m", 60)


if __name__ == "__main__":
    unittest.main()
