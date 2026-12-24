from __future__ import annotations

import csv
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from index_aggregation import aggregate_and_stage, _parse_sessions


def cal(days):
    return {"dates": [{"date": d.isoformat(), "trading": True} for d in days]}


def write_native(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ("time", "timestamp_ns", "open", "high", "low", "close", "volume",
              "open_oi", "close_oi", "open_interest", "is_complete", "gap_before",
              "gap_status", "trading_date", "known_time", "source_run", "serial_id")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)


def daily_rows(days, *, evening=False):
    result = []
    for i, day in enumerate(days):
        stampday = day - timedelta(days=1) if evening else day
        stamp = f"{stampday.isoformat()}T20:00:00+08:00" if evening else f"{day.isoformat()}T00:00:00+08:00"
        result.append({"time": stamp, "timestamp_ns": "", "open": i + 10, "high": i + 12,
                       "low": i + 9, "close": i + 11, "volume": 100 + i,
                       "open_oi": 1000 + i, "close_oi": 2000 + i, "open_interest": 2000 + i,
                       "is_complete": "true", "gap_before": "false", "gap_status": "none", "trading_date": day.isoformat(),
                       "known_time": f"{day.isoformat()}T15:01:00+08:00", "source_run": "native-run",
                       "serial_id": str(i)})
    return result


class AggregationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / "curated"
        self.symbol = "KQ.i@DCE.p"

    def tearDown(self):
        self.tmp.cleanup()

    def test_daily_oi_known_time_and_audited_trading_date(self):
        days = [date(2015, 1, d) for d in (5, 6, 7, 8)]
        source = self.root / "native.csv"
        write_native(source, daily_rows(days, evening=True))
        result = aggregate_and_stage(native_datasets=[{"source": "Tianqin", "symbol": self.symbol,
            "name": "棕榈油加权指数", "frequency": "1d", "path": str(source), "version": "native-v1", "native": True}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]], "night": []}}}},
            calendar_payload=cal(days), output_root=self.out, run_id="run-a", as_of="2015-01-08", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "2d")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertEqual(float(rows[0]["open_interest"]), 2001)  # last day's OI; never summed
        self.assertEqual(float(rows[0]["volume"]), 201)
        self.assertGreaterEqual(rows[0]["available_at"], rows[0]["bar_end"])
        self.assertEqual(entry["source"], "Tianqin")
        self.assertEqual(entry["name"], "棕榈油加权指数")
        self.assertEqual(entry["status"], "review_required")
        self.assertTrue(entry["enabled"])

    def test_market_index_sessions_and_open_interest_not_applicable_are_preserved(self):
        symbol = "SSE.000852"
        days = [date(2015, 1, 5), date(2015, 1, 6)]
        source = self.root / "sse-native.csv"
        rows = daily_rows(days)
        for row in rows:
            row["open_oi"] = row["close_oi"] = row["open_interest"] = 0
        write_native(source, rows)
        sessions = {"day": [["09:30:00", "11:30:00"], ["13:00:00", "15:00:00"]], "night": []}
        self.assertEqual(_parse_sessions({"trading_time": sessions}), [
            ("day", 34200, 41400), ("day", 46800, 54000)])
        result = aggregate_and_stage(
            native_datasets=[{"source": "Tianqin", "symbol": symbol, "name": "中证1000指数",
                "frequency": "1d", "path": str(source), "version": "sse-v1", "native": True,
                "series_kind": "market_index", "open_interest_semantics": "not_applicable",
                "review_flags": ["open_interest_not_applicable"]}],
            normalized_metadata={"instruments": {symbol: {"trading_time": sessions,
                "series_kind": "market_index", "open_interest_semantics": "not_applicable"}}},
            calendar_payload=cal(days), output_root=self.out, run_id="sse-market-index",
            as_of="2022-04-12T15:01:00+08:00", rules={})
        entry = next(item for item in result["datasets"] if item["frequency"] == "2d")
        self.assertEqual(entry["series_kind"], "market_index")
        self.assertEqual(entry["open_interest_semantics"], "not_applicable")
        self.assertIn("open_interest_not_applicable", entry["review_flags"])
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as stream:
            bar = next(csv.DictReader(stream))
        self.assertEqual(float(bar["open_interest"]), 0.0)

    def test_market_index_rows_before_calendar_start_receive_explicit_review_flag(self):
        symbol = "SSE.000852"
        days = [date(2014, 12, 31), date(2015, 1, 5), date(2015, 1, 6)]
        source = self.root / "sse-calendar-prefix.csv"
        write_native(source, daily_rows(days))
        calendar = cal(days[1:])
        result = aggregate_and_stage(
            native_datasets=[{"source": "Tianqin", "symbol": symbol, "frequency": "1d",
                "path": str(source), "version": "sse-prefix-v1", "native": True,
                "series_kind": "market_index"}],
            normalized_metadata={"instruments": {symbol: {
                "trading_time": {"day": [["09:30:00", "11:30:00"], ["13:00:00", "15:00:00"]], "night": []}}}},
            calendar_payload=calendar, output_root=self.out, run_id="sse-prefix",
            as_of="2015-01-06T15:01:00+08:00", rules={})
        entry = next(item for item in result["datasets"] if item["frequency"] == "2d")
        self.assertIn("calendar_prefix_uncovered_before_2015-01-05", entry["review_flags"])
        self.assertEqual(entry["excluded_counts"]["before_calendar_coverage"], 1)

    def test_known_and_available_times_preserve_parent_microseconds(self):
        days = [date(2015, 1, 5), date(2015, 1, 6)]
        rows = daily_rows(days, evening=True)
        rows[1]["known_time"] = "2015-01-06T15:01:00.800782+08:00"
        source = self.root / "microseconds.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "microseconds-v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=cal(days), output_root=self.out, run_id="microseconds-test", as_of="2015-01-06", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "2d")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bar = next(csv.DictReader(f))
        self.assertEqual(bar["known_time"], "2015-01-06T15:01:00.800782+08:00")
        self.assertEqual(bar["available_at"], "2015-01-06T15:01:00.800782+08:00")

    def test_global_multiday_anchor_and_incomplete_leading_group(self):
        days = [date(2015, 1, 5) + timedelta(days=i) for i in range(4)]
        source = self.root / "native.csv"
        write_native(source, daily_rows(days[1:]))
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d",
            "path": str(source), "version": "v1"}], normalized_metadata={"instruments": {}},
            calendar_payload=cal(days), output_root=self.out, run_id="run-b", as_of="2015-01-08", rules={})
        self.assertFalse(any(x["frequency"] == "2d" for x in result["datasets"]))

    def test_holiday_eve_night_is_not_fabricated_and_intraday_gap_drops_bucket(self):
        days = [date(2026, 9, 24), date(2026, 9, 25), date(2026, 9, 28)]
        calendar = {"dates": [{"date": d.isoformat(), "trading": d != date(2026, 9, 25)} for d in days]}
        start = date(2026, 9, 24)
        rows = []
        # Three full morning minutes; one lunch-period block must not be joined.
        tz = timezone(timedelta(hours=8))
        for i, minute in enumerate((0, 1, 2, 3, 4, 5)):
            stamp = datetime(2026, 9, 24, 9, minute, tzinfo=tz)
            if minute == 4:
                gap = True
            else:
                gap = False
            rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1,
                "open_oi": 10, "close_oi": 11, "open_interest": 11, "is_complete": "true",
                "gap_before": str(gap).lower(), "gap_status": "confirmed_serial_gap" if gap else "none", "trading_date": start.isoformat(),
                "known_time": (stamp + timedelta(minutes=1)).isoformat(), "source_run": "n"})
        source = self.root / "minute.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m",
            "path": str(source), "version": "m1"}], normalized_metadata={"instruments": {self.symbol:
            {"trading_time": {"day": [["09:00", "09:03"], ["11:29", "11:32"]],
                              "night": [["21:00", "23:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="run-c", as_of="2026-09-28", rules={})
        three = [x for x in result["datasets"] if x["frequency"] == "3m"]
        self.assertEqual(len(three), 1)
        with (self.root / three[0]["path"]).open(encoding="utf-8-sig", newline="") as f:
            bars = list(csv.DictReader(f))
        self.assertEqual(len(bars), 1)
        self.assertFalse(any(x["bar_start"].startswith("2026-09-24T21:") for x in bars))
        self.assertIn("current_session_template_not_historical_proof", three[0]["review_flags"])

    def test_friday_night_and_saturday_extension_map_to_monday(self):
        friday, monday = date(2026, 9, 18), date(2026, 9, 21)
        calendar = {"dates": [{"date": (friday + timedelta(days=i)).isoformat(),
                               "trading": friday + timedelta(days=i) in (friday, monday)} for i in range(4)]}
        tz = timezone(timedelta(hours=8))
        rows = []
        stamps = [datetime(2026, 9, 18, 21, m, tzinfo=tz) for m in range(6)]
        stamps += [datetime(2026, 9, 19, 0, m, tzinfo=tz) for m in range(57, 60)]
        stamps += [datetime(2026, 9, 21, 9, m, tzinfo=tz) for m in range(6)]
        for i, stamp in enumerate(stamps):
            rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                "open": 10+i, "high": 11+i, "low": 9+i, "close": 10+i, "volume": 1,
                "open_oi": 100+i, "close_oi": 200+i, "open_interest": 200+i, "is_complete": "true",
                "gap_before": "false", "gap_status": "none", "trading_date": monday.isoformat(),
                "known_time": (stamp + timedelta(minutes=1)).isoformat(), "source_run": "friday-run"})
        source = self.root / "friday.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m",
            "path": str(source), "version": "friday-v1"}], normalized_metadata={"instruments": {self.symbol:
            {"trading_time": {"day": [["09:00:00", "09:06:00"]], "night": [["21:00:00", "25:00:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="friday-run", as_of="2026-09-21", rules={})
        entry = next((x for x in result["datasets"] if x["frequency"] == "3m"), None)
        self.assertIsNotNone(entry, result)
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bars = list(csv.DictReader(f))
        self.assertEqual(len(bars), 5)
        self.assertTrue(all(x["trading_date"] == monday.isoformat() for x in bars))
        self.assertTrue(any(x["bar_start"].startswith("2026-09-19T00:57:") for x in bars))
        timestamps = [int(row["timestamp_ns"]) for row in bars]
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertEqual(len(timestamps), len(set(timestamps)))
        self.assertEqual(entry["first"], bars[0]["time"])
        self.assertEqual(entry["last"], bars[-1]["time"])

    def test_closed_night_bucket_is_kept_even_when_trading_date_is_future(self):
        tz = timezone(timedelta(hours=8))
        cases = [
            (date(2026, 9, 18), date(2026, 9, 21), "friday-future-trading-date"),
            (date(2026, 9, 22), date(2026, 9, 23), "weekday-future-trading-date"),
        ]
        for session_day, trade_day, run_id in cases:
            with self.subTest(run_id=run_id):
                calendar_days = [session_day + timedelta(days=i) for i in range((trade_day - session_day).days + 1)]
                calendar = {"dates": [{"date": d.isoformat(), "trading": d in (session_day, trade_day)}
                                      for d in calendar_days]}
                rows = []
                for minute in range(3):
                    stamp = datetime.combine(session_day, datetime.min.time(), tz) + timedelta(hours=21, minutes=minute)
                    rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                        "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1,
                        "open_oi": 20, "close_oi": 21, "open_interest": 21, "is_complete": "true",
                        "gap_before": "false", "gap_status": "none", "trading_date": trade_day.isoformat(),
                        "known_time": (stamp + timedelta(minutes=1)).isoformat(), "source_run": run_id})
                source = self.root / f"{run_id}.csv"; write_native(source, rows)
                result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m",
                    "path": str(source), "version": run_id}], normalized_metadata={"instruments": {self.symbol:
                    {"trading_time": {"day": [], "night": [["21:00:00", "23:00:00"]]}}}},
                    calendar_payload=calendar, output_root=self.out, run_id=run_id,
                    as_of=f"{session_day.isoformat()}T21:04:00+08:00", rules={})
                entry = next((x for x in result["datasets"] if x["frequency"] == "3m"), None)
                self.assertIsNotNone(entry, result)
                with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
                    bars = list(csv.DictReader(f))
                self.assertEqual(len(bars), 1)
                self.assertEqual(bars[0]["trading_date"], trade_day.isoformat())
                self.assertEqual(bars[0]["bar_end"], f"{session_day.isoformat()}T21:03:00+08:00")

    def test_exchange_break_with_no_raw_night_minutes_produces_no_night_bucket(self):
        thursday = date(2026, 9, 24)
        calendar = {"dates": [{"date": (thursday + timedelta(days=i)).isoformat(),
                               "trading": (thursday + timedelta(days=i)) not in (date(2026, 9, 25), date(2026, 9, 26), date(2026, 9, 27))}
                              for i in range(5)]}
        source = self.root / "day-only.csv"
        tz = timezone(timedelta(hours=8))
        rows = []
        for minute in range(3):
            stamp = datetime(2026, 9, 24, 9, minute, tzinfo=tz)
            rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1,
                "open_oi": 10, "close_oi": 11, "open_interest": 11, "is_complete": "true",
                "gap_before": "false", "gap_status": "none", "trading_date": thursday.isoformat(),
                "known_time": (stamp + timedelta(minutes=1)).isoformat(), "source_run": "holiday-run"})
        write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m",
            "path": str(source), "version": "holiday-v1"}], normalized_metadata={"instruments": {self.symbol:
            {"trading_time": {"day": [["09:00", "09:03"]], "night": [["21:00", "23:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="holiday-run", as_of="2026-09-28", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "3m")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bars = list(csv.DictReader(f))
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0]["trading_date"], thursday.isoformat())

    def test_repeat_is_immutable_and_idempotent(self):
        days = [date(2015, 1, d) for d in (5, 6)]
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        kwargs = dict(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "same"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}}, calendar_payload=cal(days), output_root=self.out,
            run_id="run-d", as_of="2015-01-06", rules={})
        first = aggregate_and_stage(**kwargs)
        path = self.root / first["datasets"][0]["path"]
        before = path.read_bytes(); first["datasets"][0]["status"] = "tampered-memory-only"
        second = aggregate_and_stage(**kwargs)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(first["datasets"][0]["path"], second["datasets"][0]["path"])
        self.assertEqual(first["manifest_path"], second["manifest_path"])

    def test_manifest_is_content_addressed_when_asof_changes(self):
        days = [date(2015, 1, d) for d in (5, 6)]
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        kwargs = dict(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=cal(days), output_root=self.out, run_id="manifest-version", rules={})
        first = aggregate_and_stage(**kwargs, as_of="2015-01-06T15:00:00+08:00")
        second = aggregate_and_stage(**kwargs, as_of="2015-01-06T23:59:59+08:00")
        self.assertNotEqual(first["manifest_path"], second["manifest_path"])
        self.assertTrue(Path(first["manifest_path"]).is_file())
        self.assertTrue(Path(second["manifest_path"]).is_file())
        self.assertEqual(first["datasets"][0]["version"], second["datasets"][0]["version"])
        first_body = json.loads(Path(first["manifest_path"]).read_text(encoding="utf-8"))
        second_body = json.loads(Path(second["manifest_path"]).read_text(encoding="utf-8"))
        self.assertNotEqual(first_body["as_of"], second_body["as_of"])

    def test_fixed_anchor_does_not_move_when_later_rows_are_added(self):
        days = [date(2015, 1, d) for d in (5, 6, 7, 8)]
        source = self.root / "native.csv"
        common = dict(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=cal(days), output_root=self.out, rules={})
        write_native(source, daily_rows(days[:2]))
        first = aggregate_and_stage(**common, run_id="anchor-1", as_of="2015-01-06")
        first_bar = next(x for x in first["datasets"] if x["frequency"] == "2d")
        with (self.root / first_bar["path"]).open(encoding="utf-8-sig", newline="") as f:
            original_start = next(csv.DictReader(f))["bar_start"]
        write_native(source, daily_rows(days))
        later = aggregate_and_stage(**common, run_id="anchor-2", as_of="2015-01-08")
        later_bar = next(x for x in later["datasets"] if x["frequency"] == "2d")
        with (self.root / later_bar["path"]).open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(next(csv.DictReader(f))["bar_start"], original_start)

    def test_week_accepts_holiday_shortened_full_calendar_week(self):
        days = [date(2015, 1, d) for d in (5, 6, 8, 9)]
        all_days = [date(2015, 1, d) for d in range(5, 12)]
        calendar = {"dates": [{"date": d.isoformat(), "trading": d in days} for d in all_days]}
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="run-week", as_of="2015-01-09", rules={})
        self.assertTrue(any(x["frequency"] == "1w" for x in result["datasets"]))

    def test_missing_middle_3m_bucket_marks_next_retained_bar_gap(self):
        day = date(2026, 9, 24)
        calendar = {"dates": [{"date": day.isoformat(), "trading": True}]}
        tz = timezone(timedelta(hours=8))
        # The expected 09:03-09:06 bucket is missing its 09:04 parent minute.
        minutes = (0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11)
        rows = []
        for minute in minutes:
            stamp = datetime(2026, 9, 24, 9, minute, tzinfo=tz)
            rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1,
                "open_oi": 20, "close_oi": 21, "open_interest": 21, "is_complete": "true",
                "gap_before": "false", "gap_status": "none", "trading_date": day.isoformat(),
                "known_time": (stamp + timedelta(minutes=1)).isoformat(), "source_run": "gap-test"})
        source = self.root / "middle-gap.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m", "path": str(source), "version": "gap-v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "09:12"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="gap-test", as_of="2026-09-24", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "3m")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bars = list(csv.DictReader(f))
        self.assertEqual(len(bars), 3)
        self.assertEqual(bars[1]["bar_start"], "2026-09-24T09:06:00+08:00")
        self.assertEqual(bars[1]["gap_before"], "True")
        self.assertIn("excluded_incomplete_bucket", bars[1]["gap_reason"])
        self.assertEqual(entry["excluded_counts"]["missing_parent_minute"], 1)

    def test_first_member_parent_gap_is_transmitted(self):
        day = date(2026, 9, 24)
        tz = timezone(timedelta(hours=8))
        rows = []
        for minute in range(3):
            stamp = datetime(2026, 9, 24, 9, minute, tzinfo=tz)
            rows.append({"time": stamp.isoformat(), "timestamp_ns": str(int(stamp.timestamp())*1_000_000_000),
                "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1,
                "open_oi": 20, "close_oi": 21, "open_interest": 21, "is_complete": "true",
                "gap_before": "true" if minute == 0 else "false",
                "gap_status": "confirmed_serial_gap" if minute == 0 else "none",
                "trading_date": day.isoformat(), "known_time": (stamp + timedelta(minutes=1)).isoformat()})
        source = self.root / "parent-gap.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1m", "path": str(source), "version": "parent-gap-v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "09:03"]]}}}},
            calendar_payload=cal([day]), output_root=self.out, run_id="parent-gap-test", as_of="2026-09-24", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "3m")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bar = next(csv.DictReader(f))
        self.assertEqual(bar["gap_before"], "True")
        self.assertIn("confirmed_serial_gap", bar["gap_reason"])

    def test_internal_daily_parent_gap_excludes_bucket_and_marks_following_bucket(self):
        days = [date(2015, 1, 5), date(2015, 1, 6), date(2015, 1, 7), date(2015, 1, 8),
                date(2015, 1, 9), date(2015, 1, 12)]
        rows = daily_rows(days)
        rows[3]["gap_before"] = "true"; rows[3]["gap_status"] = "confirmed_serial_gap"
        source = self.root / "daily-parent-gap.csv"; write_native(source, rows)
        cal_days = [date(2015, 1, 5) + timedelta(days=i) for i in range(8)]
        calendar = {"dates": [{"date": d.isoformat(), "trading": d in days} for d in cal_days]}
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "daily-gap-v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="daily-gap-test", as_of="2015-01-12", rules={})
        entry = next(x for x in result["datasets"] if x["frequency"] == "2d")
        with (self.root / entry["path"]).open(encoding="utf-8-sig", newline="") as f:
            bars = list(csv.DictReader(f))
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[1]["gap_before"], "True")
        self.assertIn("excluded_incomplete_bucket", bars[1]["gap_reason"])
        self.assertEqual(entry["excluded_counts"]["parent_gap_within_bucket"], 1)

    def test_existing_version_with_different_bytes_is_not_republished(self):
        days = [date(2015, 1, d) for d in (5, 6)]
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        kwargs = dict(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=cal(days), output_root=self.out, run_id="run-conflict", as_of="2015-01-06", rules={})
        first = aggregate_and_stage(**kwargs)
        path = self.root / first["datasets"][0]["path"]
        path.write_text("tampered\n", encoding="utf-8")
        second = aggregate_and_stage(**kwargs)
        self.assertFalse(second["datasets"])
        self.assertIn("aggregation_failed", {x["code"] for x in second["issues"]})
        self.assertEqual(path.read_text(encoding="utf-8"), "tampered\n")

    def test_supplier_extended_hours_fixture(self):
        root = Path(__file__).resolve().parents[2]
        candidates = (
            root / "market-data/tq-pro-archive/legacy_tianqin/references/20260923T024828_f9596c/symbols.json",
            root / "market-data/raw/tianqin/references/20260923T024828_f9596c/symbols.json",
        )
        fixture = next((p for p in candidates if p.exists()), candidates[0])
        if not fixture.exists():
            self.skipTest("checked-in Tianqin supplier reference fixture is unavailable")
        symbols = json.loads(fixture.read_text(encoding="utf-8"))
        ni = _parse_sessions(symbols["KQ.i@SHFE.ni"]["index_metadata"])
        sc = _parse_sessions(symbols["KQ.i@INE.sc"]["index_metadata"])
        self.assertIn(("night", 21 * 3600, 25 * 3600), ni)
        self.assertIn(("night", 21 * 3600, 26 * 3600 + 1800), sc)

    def test_asof_time_and_parent_completeness_are_enforced(self):
        days = [date(2015, 1, 5), date(2015, 1, 6)]
        rows = daily_rows(days)
        rows[1]["is_complete"] = "false"
        source = self.root / "native.csv"; write_native(source, rows)
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d",
            "path": str(source), "version": "v1"}], normalized_metadata={"instruments": {self.symbol:
            {"trading_time": {"day": [["09:00", "15:00"]]}}}}, calendar_payload=cal(days),
            output_root=self.out, run_id="run-e", as_of="2015-01-06T23:59:00+08:00", rules={})
        self.assertFalse(result["datasets"])

    def test_parent_flags_survive_and_asof_before_close_blocks_bucket(self):
        days = [date(2015, 1, 5), date(2015, 1, 6)]
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        kwargs = dict(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source),
            "version": "v1", "review_flags": ["confirmed_serial_gap", "historical_sessions_unverified"]}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=cal(days), output_root=self.out, run_id="run-f", rules={})
        early = aggregate_and_stage(**kwargs, as_of="2015-01-06T14:59:59+08:00")
        self.assertFalse(early["datasets"])
        complete = aggregate_and_stage(**kwargs, as_of="2015-01-06T15:00:00+08:00")
        self.assertTrue({"confirmed_serial_gap", "historical_sessions_unverified"}.issubset(complete["datasets"][0]["review_flags"]))

    def test_month_requires_full_natural_calendar(self):
        days = [date(2015, 1, d) for d in range(15, 32) if date(2015, 1, d).weekday() < 5]
        source = self.root / "native.csv"; write_native(source, daily_rows(days))
        calendar = {"dates": [{"date": date(2015, 1, d).isoformat(), "trading": date(2015, 1, d).weekday() < 5}
                              for d in range(15, 32)]}
        result = aggregate_and_stage(native_datasets=[{"symbol": self.symbol, "frequency": "1d", "path": str(source), "version": "v1"}],
            normalized_metadata={"instruments": {self.symbol: {"trading_time": {"day": [["09:00", "15:00"]]}}}},
            calendar_payload=calendar, output_root=self.out, run_id="run-g", as_of="2015-01-31", rules={})
        self.assertFalse(any(x["frequency"] == "1mo" for x in result["datasets"]))


if __name__ == "__main__":
    unittest.main()
