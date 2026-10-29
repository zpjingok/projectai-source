import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter as adapter


class CsvNormalizerFastTests(unittest.TestCase):
    def setUp(self):
        test_root = Path(__file__).resolve().parents[2] / "runtime" / "tests"
        test_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=test_root)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, header, rows):
        path = self.root / name
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        return path

    @staticmethod
    def normal_reference(path):
        return [adapter._normal(row) for row in adapter._read_file(path)]

    def test_lowercase_header_matches_generic_normalizer_including_metadata(self):
        header = ["time", "open", "high", "low", "close", "volume", "open_interest", "is_complete", "components_count", "known_time", "quality_flags"]
        path = self.write("standard.csv", header, [["2026-10-25", "1", "3", "1", "2", "", "12", "TRUE", "2", "2026-10-25T09:30", "warm"]])
        fast = adapter._read_csv_normalized(path)
        self.assertEqual(fast, self.normal_reference(path))
        self.assertEqual(fast[0]["components_count"], 2)
        self.assertEqual(fast[0]["is_complete"], True)

    def test_alias_empty_value_falls_through_and_clean_preserves_special_strings(self):
        header = ["time", "open", "high", "low", "close", "close_price", "volume", "is_complete", "bar_start", "bar_end", "available_at", "native", "rule_version"]
        values = ["2026-10-25", "1", "3", "1", "", "2", "", " false ", "", "NaN", " nan ", "NaT", "NaTType"]
        path = self.write("aliases.csv", header, [values])
        result = adapter._read_csv_normalized(path)[0]
        self.assertEqual(result, self.normal_reference(path)[0])
        self.assertEqual(result["close"], 2.0)
        self.assertIs(result["is_complete"], False)
        self.assertEqual(result["bar_end"], None)
        self.assertEqual(result["available_at"], " nan ")
        self.assertEqual(result["native"], None)
        self.assertEqual(result["rule_version"], None)

    def test_uppercase_and_case_duplicate_headers_fall_back(self):
        uppercase = self.write("uppercase.csv", ["TIME", "OPEN", "HIGH", "LOW", "CLOSE"], [["x", "1", "2", "1", "2"]])
        duplicate_case = self.write("duplicate-case.csv", ["time", "TIME", "open", "high", "low", "close"], [["x", "y", "1", "2", "1", "2"]])
        duplicate_exact = self.write("duplicate-exact.csv", ["time", "time", "open", "high", "low", "close"], [["x", "y", "1", "2", "1", "2"]])
        for path in (uppercase, duplicate_case, duplicate_exact):
            self.assertIsNone(adapter._read_csv_normalized(path))

    def test_attribution_and_diagnostic_columns_fall_back(self):
        for name in ("_origin", "row_index"):
            path = self.write(name + ".csv", ["time", "open", "high", "low", "close", name], [["t", "1", "2", "1", "2", "origin"]])
            self.assertIsNone(adapter._read_csv_normalized(path))

    def test_wrong_width_or_non_string_record_falls_back(self):
        extra = self.write("extra.csv", ["time", "open", "high", "low", "close"], [["x", "1", "2", "1", "2", "spare"]])
        short = self.write("short.csv", ["time", "open", "high", "low", "close"], [["x", "1", "2", "1"]])
        for path in (extra, short):
            self.assertIsNone(adapter._read_csv_normalized(path))

    def test_malformed_csv_uses_original_file_reader_and_quality_path(self):
        path = self.write("fallback.csv", ["time", "open", "high", "low", "close"],
                          [["2026-10-25 09:00:00", "1", "2", "1", "2", "extra"]])
        with patch.object(adapter, "inventory_rows", return_value=[]), \
             patch.object(adapter, "_source_paths", return_value=[("MT4 EA已收盘K线", path)]), \
             patch.object(adapter, "_read_file", wraps=adapter._read_file) as fallback_reader:
            result = adapter._bars_uncached(self.root, "TEST", "1m", 0, "mt4:TEST", copy_result=False)
        fallback_reader.assert_called_once_with(path)
        self.assertEqual(len(result["bars"]), 1)
        self.assertEqual(result["bars"][0]["close"], 2.0)

    def test_missing_ohlc_and_invalid_shape_keep_quality_errors(self):
        header = ["time", "open", "high", "low", "close"]
        path = self.write("quality.csv", header, [["", "1", "2", "1", "2"], ["t", "1", "2", "3", "2"], ["t2", "1", "bad", "0", "2"]])
        fast = adapter._read_csv_normalized(path)
        self.assertEqual(fast, self.normal_reference(path))
        self.assertEqual([row.get("_load_quality_error") for row in fast], ["missing_time_or_close", "invalid_ohlc_shape", "invalid_required_ohlc"])


if __name__ == "__main__":
    unittest.main()
