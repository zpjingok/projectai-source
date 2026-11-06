import unittest

from live_market_merge import merge_chart_rows


def bar(time, close=10, complete=True):
    return {"time": time, "open": 10, "high": max(11, close), "low": 9,
            "close": close, "volume": 1, "open_interest": 2, "is_complete": complete}


class LiveMarketMergeTests(unittest.TestCase):
    def test_overlap_prefers_live_and_preserves_inputs(self):
        original = [bar(1), bar(2)]
        live = [bar(2, 11), bar(3, 12, False)]
        result = merge_chart_rows(original, live)
        self.assertEqual([r["time"] for r in result["bars"]], [1, 2, 3])
        self.assertEqual([r["row_source_kind"] for r in result["bars"]],
                         ["published_history", "tianqin_live", "tianqin_live"])
        self.assertEqual(result["bars"][1]["close"], 11)
        self.assertIn("close", result["overlap_revisions"][0]["changed_fields"])
        self.assertEqual(result["incomplete_time"], 3)
        self.assertEqual(original[1]["close"], 10)
        self.assertNotIn("row_source_kind", live[0])

    def test_rejects_duplicate_or_misplaced_unfinished_bars(self):
        for live in ([bar(2), bar(2)], [bar(2, complete=False), bar(3)],
                     [bar(2, complete=False), bar(3, complete=False)]):
            with self.subTest(live=live), self.assertRaises(ValueError):
                merge_chart_rows([bar(1)], live)

    def test_never_downgrades_published_completed_bar(self):
        with self.assertRaises(ValueError):
            merge_chart_rows([bar(1), bar(2)], [bar(2, complete=False)])

    def test_no_fabricated_rows_across_time_gap(self):
        result = merge_chart_rows([bar(1)], [bar(100)])
        self.assertEqual([r["time"] for r in result["bars"]], [1, 100])


if __name__ == "__main__":
    unittest.main()
