"""Session-glued intraday bars (s30m / s60m / s120m) built from 15m like ZPJ's charting app."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_adapter as adapter  # noqa: E402


def ts(day: str, hm: str) -> int:
    return int(datetime.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())


def session_15m(day: str, prev_day: str, *, night: bool = True, complete_last: bool = True) -> list[dict]:
    """One trading day of 15m bars: optional night session 21:00-23:00 on prev_day, then the day session with
    the 10:15-10:30 break and the lunch break."""
    times = []
    if night:
        times += [(prev_day, f"{h:02d}:{m:02d}") for h in (21, 22) for m in (0, 15, 30, 45)]
    day_hm = ["09:00", "09:15", "09:30", "09:45", "10:00", "10:30", "10:45", "11:00", "11:15",
              "13:30", "13:45", "14:00", "14:15", "14:30", "14:45"]
    times += [(day, hm) for hm in day_hm]
    out = []
    for i, (d, hm) in enumerate(times):
        price = 100.0 + i
        out.append({"time": ts(d, hm), "open": price, "high": price + 2, "low": price - 2, "close": price + 1,
                    "volume": 10, "open_interest": 1000 + i, "is_complete": True})
    if not complete_last:
        out[-1]["is_complete"] = False
    return out


class SessionGroupRowsTest(unittest.TestCase):
    def test_60m_day_session_has_four_bars_and_skips_breaks(self):
        rows = adapter._session_group_rows(session_15m("2026-11-10", "2026-11-09"), 4)
        starts = [datetime.fromtimestamp(r["time"], timezone.utc).strftime("%H:%M") for r in rows]
        self.assertEqual(starts, ["21:00", "22:00", "09:00", "10:00", "11:15", "14:15"])
        self.assertEqual([r["components_count"] for r in rows], [4, 4, 4, 4, 4, 3])
        # 10:00 bar = 10:00, 10:30, 10:45, 11:00 -> closes with the 11:00 bar, opens with the 10:00 bar
        parents = session_15m("2026-11-10", "2026-11-09")
        ten = rows[3]
        self.assertEqual(ten["open"], parents[12]["open"])
        self.assertEqual(ten["close"], parents[15]["close"])
        self.assertEqual(ten["high"], max(p["high"] for p in parents[12:16]))
        self.assertEqual(ten["volume"], 40)
        self.assertTrue(all(r["is_complete"] for r in rows))   # the short 14:15 bar ends at 15:00

    def test_30m_and_120m_counts(self):
        parents = session_15m("2026-11-10", "2026-11-09")
        self.assertEqual(len(adapter._session_group_rows(parents, 2)), 4 + 8)
        rows120 = adapter._session_group_rows(parents, 8)
        self.assertEqual([datetime.fromtimestamp(r["time"], timezone.utc).strftime("%H:%M") for r in rows120], ["21:00", "09:00", "11:15"])

    def test_240m_sessions_keep_night_and_day_separate(self):
        parents = session_15m("2026-11-10", "2026-11-09")
        rows = adapter._session_group_rows(parents, adapter.SESSION_GROUP_PERIODS["s240m"])
        self.assertEqual([r["components_count"] for r in rows], [8, 15])
        self.assertEqual(rows[-1]["open"], parents[8]["open"])
        self.assertEqual(rows[-1]["close"], parents[-1]["close"])

    def test_forming_tail_is_incomplete(self):
        parents = session_15m("2026-11-10", "2026-11-09")[:-4]   # day session so far ends with the 13:45 bar
        rows = adapter._session_group_rows(parents, 4)
        self.assertFalse(rows[-1]["is_complete"])               # 11:15 group has 3 of 4 parents, block still open
        self.assertTrue(all(r["is_complete"] for r in rows[:-1]))
        rows = adapter._session_group_rows(session_15m("2026-11-10", "2026-11-09", complete_last=False), 4)
        self.assertFalse(rows[-1]["is_complete"])

    def test_two_days_without_night_session(self):
        parents = session_15m("2026-11-09", "", night=False) + session_15m("2026-11-10", "", night=False)
        rows = adapter._session_group_rows(parents, 4)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[4]["open"], parents[15]["open"])  # a new day starts a new bar

    def test_periods_are_registered(self):
        for tf in ("s30m", "s60m", "s120m"):
            self.assertIn(tf, adapter.PERIODS)
            self.assertIn(tf, adapter.PERIOD_LABELS)


if __name__ == "__main__":
    unittest.main()
