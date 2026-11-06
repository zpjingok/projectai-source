"""Offline tests for native live-bar completion decisions."""
import unittest
import json
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from live_collector import (_normalize_with_completion, _refresh_calendar_for_date,
                            _safe_quote, merge_chart_rows, run_live_collector, normalize_serial)

SH = ZoneInfo("Asia/Shanghai")
QUOTE = {"trading_time": {"day": [["09:00:00", "11:30:00"], ["13:30:00", "15:00:00"]],
                          "night": [["21:00:00", "23:00:00"]]}}
CALENDAR = {"dates": [{"date": "2026-10-21", "trading": True},
                      {"date": "2026-10-22", "trading": True}]}


def record(when, serial=1):
    dt = datetime.fromisoformat(when).replace(tzinfo=SH)
    return {"datetime": int(dt.timestamp() * 1_000_000_000), "id": serial,
            "open": 10, "high": 12, "low": 9, "close": 11, "volume": 3, "close_oi": 5}


def run(when, duration, at, quote=QUOTE, calendar=CALENDAR, extra=()):
    return _normalize_with_completion([record(when), *extra], duration,
                                      datetime.fromisoformat(at).replace(tzinfo=SH).isoformat(),
                                      quote, calendar)


class LiveCompletionTests(unittest.TestCase):
    def test_30m_tolerance_and_next_day(self):
        for at, expected in [("2026-10-21T14:45:00", False),
                             ("2026-10-21T15:00:59", False),
                             ("2026-10-21T15:01:00", True),
                             ("2026-10-22T09:00:00", True)]:
            with self.subTest(at=at):
                bars, decision = run("2026-10-21T14:30:00", 1800, at)
                self.assertEqual(bars[-1]["is_complete"], expected)
                self.assertEqual(decision["closed"], expected)

    def test_one_minute_after_close(self):
        bars, _ = run("2026-10-21T14:59:00", 60, "2026-10-21T15:01:00", {}, None)
        self.assertTrue(bars[-1]["is_complete"])

    def test_daily_calendar_session_and_future(self):
        for at, quote, calendar, expected in [
            ("2026-10-21T15:00:59", QUOTE, CALENDAR, False),
            ("2026-10-21T15:01:00", QUOTE, CALENDAR, True),
            ("2026-10-22T09:00:00", {}, CALENDAR, True),
            ("2026-10-22T09:00:00", QUOTE, None, False),
            ("2026-10-21T15:01:00", {}, CALENDAR, False),
            ("2026-10-21T15:01:00", QUOTE, None, False),
        ]:
            with self.subTest(at=at, quote=quote, calendar=calendar):
                bars, _ = run("2026-10-21T00:00:00", 86400, at, quote, calendar)
                self.assertEqual(bars[-1]["is_complete"], expected)
        bars, decision = run("2026-10-21T21:00:00", 86400, "2026-10-21T23:30:00")
        self.assertFalse(bars[-1]["is_complete"])
        self.assertEqual(decision["reason"], "daily_trading_date_in_future")

    def test_truncated_native_day_bucket(self):
        for seconds, start in [(7200, "2026-10-21T14:00:00"),
                               (14400, "2026-10-21T13:00:00")]:
            with self.subTest(seconds=seconds):
                bars, decision = run(start, seconds, "2026-10-21T15:01:00")
                self.assertTrue(bars[-1]["is_complete"])
                self.assertEqual(decision["reason"], "audited_day_session_closed_before_native_bucket_end")
                self.assertEqual(decision["session_basis"], "calendar_audit_and_current_supplier_reference")
                bars, _ = run(start, seconds, "2026-10-21T15:01:00", {}, None)
                self.assertFalse(bars[-1]["is_complete"])

    def test_placeholder_does_not_hide_valid_tail(self):
        placeholder = {"datetime": 0, "id": -1}
        bars, decision = run("2026-10-21T14:30:00", 1800, "2026-10-21T15:01:00", extra=[placeholder])
        self.assertEqual(len(bars), 1)
        self.assertTrue(bars[0]["is_complete"])
        self.assertEqual(decision["timestamp_ns"], bars[0]["timestamp_ns"])
        self.assertEqual(decision["serial_id"], 1)
        empty, result = _normalize_with_completion([placeholder], 1800, "2026-10-21T15:01:00+08:00", {}, None)
        self.assertEqual(empty, [])
        self.assertEqual(result["reason"], "no_valid_tail")

    def test_incomplete_to_complete_merge_preserves_values(self):
        incomplete, _ = run("2026-10-21T14:30:00", 1800, "2026-10-21T14:45:00")
        complete, _ = run("2026-10-21T14:30:00", 1800, "2026-10-21T15:01:00")
        merged = merge_chart_rows(incomplete, complete)
        self.assertTrue(merged["bars"][-1]["is_complete"])
        self.assertEqual(merged["overlap_revisions"], [])
        for key in ("open", "high", "low", "close", "volume", "open_interest"):
            self.assertEqual(incomplete[0][key], complete[0][key])

    def test_calendar_failure_attempted_once_per_date(self):
        with patch("live_collector._calendar", side_effect=RuntimeError("unavailable")) as get:
            day, calendar = _refresh_calendar_for_date(None, date(2026, 10, 21), None, CALENDAR)
            day, calendar = _refresh_calendar_for_date(None, day, day, calendar)
            self.assertEqual(get.call_count, 1)
            self.assertIs(calendar, CALENDAR)
            _refresh_calendar_for_date(None, date(2026, 10, 22), day, calendar)
            self.assertEqual(get.call_count, 2)
            _, missing = _refresh_calendar_for_date(None, date(2026, 10, 21), None, None)
            self.assertIsNone(missing)

    def test_failed_merge_keeps_existing_file_and_history(self):
        now = datetime.now(SH)
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        rows = [record((today - timedelta(days=1)).isoformat()[:19], 1),
                record(today.isoformat()[:19], 2)]
        previous = normalize_serial(rows, captured_at=now.isoformat(), tail_closed=True)
        class Serial:
            def to_dict(self, _):
                return [rows[-1]]
        class FakeApi:
            def __init__(self, *args, **kwargs): pass
            def get_quote(self, symbol): return {}
            def get_kline_serial(self, *args, **kwargs): return Serial()
            def is_serial_ready(self, serial): return True
            def close(self): pass
        sdk = SimpleNamespace(TqApi=FakeApi, TqAuth=lambda *a: None, TqSim=lambda: None)
        # A private test directory is cleaned after the run; no live state is touched.
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as temp:
            root = Path(temp)
            target = root / "bars" / "TEST" / "1d.json"
            target.parent.mkdir(parents=True)
            original = json.dumps({"bars": previous}, ensure_ascii=False)
            target.write_text(original, encoding="utf-8")
            with patch.dict("sys.modules", {"tqsdk": sdk}), \
                 patch("live_collector.resolve_tq_creds", return_value=("test", "test")), \
                 patch("live_collector.load_enabled_scope", return_value=[{"symbol": "TEST"}]), \
                 patch("live_collector._calendar", side_effect=RuntimeError("unavailable")), \
                 patch("live_collector.signal.signal"):
                run_live_collector(state_dir=root, timeframes=["1d"], once=True)
            self.assertEqual(target.read_text(encoding="utf-8"), original)
            self.assertEqual(len(json.loads(original)["bars"]), 2)

    def test_quote_entity_normalization(self):
        class Quote:
            trading_time = QUOTE["trading_time"]
        self.assertEqual(_safe_quote(Quote())["trading_time"], QUOTE["trading_time"])


if __name__ == "__main__":
    unittest.main()
