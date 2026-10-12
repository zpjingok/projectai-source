"""Regression checks for the EA's reverse-chronological MT4 shift cursor."""
from pathlib import Path
import unittest


EA_SOURCE = Path(__file__).with_name("ProjectAI_ClosedBars.mq4")


def pending_shifts(epochs_by_shift, highwater):
    """Reference model for ExportForward; index is the MT4 shift number."""
    bars = len(epochs_by_shift)
    if bars < 2 or epochs_by_shift[1] <= highwater:
        return []
    oldest_shift = bars - 1
    if epochs_by_shift[oldest_shift] > highwater:
        start_shift = oldest_shift
    else:
        low, high, start_shift = 1, oldest_shift, 0
        while low <= high:
            mid = (low + high) // 2
            if epochs_by_shift[mid] > highwater:
                start_shift = mid
                low = mid + 1
            else:
                high = mid - 1
    return list(range(start_shift, 0, -1))


class EACursorLogicTest(unittest.TestCase):
    def test_cursor_before_oldest_available_includes_oldest_closed_bar(self):
        # Shift 0 is the forming candle; shifts 1..4 are closed, newest first.
        epochs = [500, 400, 300, 200, 100]
        shifts = pending_shifts(epochs, 50)
        self.assertEqual(shifts, [4, 3, 2, 1])
        self.assertEqual([epochs[s] for s in shifts], [100, 200, 300, 400])

    def test_gap_cursor_uses_first_bar_strictly_after_highwater(self):
        epochs = [500, 400, 300, 200, 100]
        self.assertEqual(pending_shifts(epochs, 250), [2, 1])
        self.assertEqual(pending_shifts(epochs, 350), [1])

    def test_cursor_at_or_after_newest_closed_bar_has_no_pending_work(self):
        epochs = [500, 400, 300, 200, 100]
        self.assertEqual(pending_shifts(epochs, 400), [])
        self.assertEqual(pending_shifts(epochs, 450), [])

    def test_failed_write_keeps_cursor_and_retries_same_oldest_pending_bar(self):
        epochs = [500, 400, 300, 200, 100]
        cursor = 50
        first_batch = pending_shifts(epochs, cursor)[:2]
        self.assertEqual([epochs[s] for s in first_batch], [100, 200])
        # If writing 200 fails, only 100 was durably acknowledged.
        cursor = 100
        retry = pending_shifts(epochs, cursor)
        self.assertEqual([epochs[s] for s in retry], [200, 300, 400])

    def test_ea_source_uses_the_tested_bounds_and_no_extra_floor_cursor(self):
        source = EA_SOURCE.read_text(encoding="utf-8")
        self.assertIn('Print("RUN_START version=2.00', source)
        self.assertIn("if(oldest_time>states[i].highwater) start_shift=oldest_shift;", source)
        self.assertIn("if(bar_time<=states[i].highwater) return;", source)
        self.assertNotIn("LoadNewHistory", source)
        self.assertNotIn("floor_key", source)


if __name__ == "__main__":
    unittest.main()
