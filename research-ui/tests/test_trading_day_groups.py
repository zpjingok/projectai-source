import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_adapter


def day_bar(d, o, h, l, c, complete=True):
    t = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())
    return {"time": t, "source_time": f"{d.isoformat()}T00:00:00+08:00", "open": o, "high": h, "low": l, "close": c,
            "volume": 1.0, "open_interest": 10.0, "is_complete": complete}


def weekdays(start, n, skip=()):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5 and d not in skip:
            out.append(d)
        d += timedelta(days=1)
    return out


class TradingDayGroupTest(unittest.TestCase):
    def setUp(self):
        # Mon 2026-09-28 .. with the National Day holiday 10-01..10-07 closed.
        holiday = {date(2026, 10, d) for d in range(1, 8)}
        self.days = weekdays(date(2026, 9, 28), 12, skip=holiday)
        self.calendar = [d.isoformat() for d in self.days]
        self.bars = [day_bar(d, 100 + i, 110 + i, 90 + i, 105 + i) for i, d in enumerate(self.days)]

    def test_month_groups(self):
        # Calendar runs to 10-30, data to 10-20: September closed, October still forming.
        calendar = self.calendar + [d.isoformat() for d in weekdays(date(2026, 10, 21), 8)]
        rows = data_adapter._trading_day_group_rows(self.bars, 0, calendar, "2026-09-28", months=1)
        self.assertEqual([r["member_days"] for r in rows], [self.calendar[0:3], self.calendar[3:12]])
        self.assertEqual(rows[1]["time"], self.bars[3]["time"])      # labelled by the month's first trading day (10-08)
        self.assertEqual([r["is_complete"] for r in rows], [True, False])
        self.assertEqual(rows[1]["trading_date"], "2026-10-30")
        self.assertEqual((rows[1]["open"], rows[1]["close"]), (103, 116))

    def test_every_tianqin_symbol_with_1d_lists_the_built_periods(self):
        for tf in ("2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"):
            self.assertIn(tf, data_adapter.DAILY_GROUP_PERIODS)

    def test_groups_count_trading_days_across_holidays_and_weekends(self):
        rows = data_adapter._trading_day_group_rows(self.bars, 4, self.calendar, "2026-09-28")
        self.assertEqual([r["member_days"] for r in rows],
                         [self.calendar[0:4], self.calendar[4:8], self.calendar[8:12]])
        first = rows[0]
        self.assertEqual(first["time"], self.bars[0]["time"])          # labelled by its first trading day
        self.assertEqual(first["trading_date"], "2026-10-08")          # 9-28, 9-29, 9-30, then 10-08 after the holiday
        self.assertEqual((first["open"], first["high"], first["low"], first["close"]), (100, 113, 90, 108))
        self.assertTrue(all(r["is_complete"] for r in rows))

    def test_anchor_sets_the_phase(self):
        rows = data_adapter._trading_day_group_rows(self.bars, 4, self.calendar, self.calendar[1])
        # The bucket that would start before the data (9-25..9-28) is left out; the first full one starts 9-29.
        self.assertEqual(rows[0]["member_days"], self.calendar[1:5])

    def test_tail_still_forming_is_incomplete(self):
        calendar = self.calendar + ["2026-10-16", "2026-10-19"]   # calendar knows two more days than the data
        rows = data_adapter._trading_day_group_rows(self.bars[:10], 4, calendar, "2026-09-28")
        self.assertFalse(rows[-1]["is_complete"])
        self.assertEqual(rows[-1]["member_days"], self.calendar[8:10])

    def test_weeks_are_monday_labelled_and_skip_the_holiday_week(self):
        rows = data_adapter._trading_day_group_rows(self.bars, 0, self.calendar, "2000-01-03", weeks=1)
        mondays = [datetime.fromtimestamp(r["time"], timezone.utc).date().isoformat() for r in rows]
        self.assertEqual(mondays, ["2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19"])
        self.assertEqual(rows[0]["member_days"], ["2026-09-28", "2026-09-29", "2026-09-30"])
        self.assertEqual(rows[1]["member_days"], ["2026-10-08", "2026-10-09"])   # 10-08 is a Thursday, still labelled Monday 10-05
        two = data_adapter._trading_day_group_rows(self.bars, 0, self.calendar, "2000-01-03", weeks=2)
        self.assertTrue(all(((datetime.fromtimestamp(r["time"], timezone.utc).date() - date(2000, 1, 3)).days // 7) % 2 == 0 for r in two))

    def test_missing_parent_day_drops_the_bucket_and_resets(self):
        bars = self.bars[:5] + self.bars[6:]
        rows = data_adapter._trading_day_group_rows(bars, 4, self.calendar, "2026-09-28")
        self.assertEqual([r["member_days"][0] for r in rows], [self.calendar[0], self.calendar[8]])
        self.assertTrue(rows[1]["gap_before"])


if __name__ == "__main__":
    unittest.main()
