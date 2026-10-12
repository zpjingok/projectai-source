import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from collector import BJ, CollectorError, collect, daily_context, load_config, market_state, trading_date_for_quote

class FakeNoData:
    def __init__(self, error=None): self.error, self.closed = error, False
    def get_quote(self, symbol):
        if self.error: raise self.error
        return {"instrument_id": symbol, "expired": False, "datetime": "2026-09-10 09:30:00", "last_price": 100.0}
    def get_kline_serial(self, *args, **kwargs): return []
    def get_trading_calendar(self, *args, **kwargs): return []
    def wait_update(self, deadline=None): return False
    def close(self): self.closed = True

class CollectorTests(unittest.TestCase):
    def config(self): return {"symbols": ["INE.sc2610", "CZCE.SH611"], "trigger_mode": "intraday", "lookback_days": 5, "max_age_seconds": 120}
    def test_demo_full_run_and_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            a = collect("demo", self.config(), output_root=td, sound=False); b = collect("demo", self.config(), output_root=td, sound=False)
            self.assertEqual((a["status"], a["source"], len(a["alerts"])), ("demo_completed", "DEMO", 2)); self.assertNotEqual(a["run_directory"], b["run_directory"])
            db = sqlite3.connect(a["signals_database"]); self.assertEqual(db.execute("select count(*) from observations").fetchone()[0], 12); db.close()
    def test_daily_context_current_and_missing_day(self):
        td = date(2026, 9, 10); cal = {td-timedelta(days=i): True for i in range(8)}
        rows = [{"id": i, "datetime": datetime.combine(td-timedelta(days=i), datetime.min.time(), BJ).isoformat(), "high": 103 if i == 0 else 100} for i in range(6)]
        got, hist, why = daily_context(rows, datetime(2026, 9, 10, 9, 30, tzinfo=BJ), cal); self.assertEqual((got, why, len(hist), max(x["high"] for x in hist)), (td, "ready", 5, 100))
        del cal[td-timedelta(days=2)]; self.assertEqual(daily_context(rows, datetime(2026, 9, 10, 9, 30, tzinfo=BJ), cal)[2], "missing_previous_daily_bars")
    def test_calendar_night_weekend_holiday(self):
        fri, mon = date(2026, 9, 11), date(2026, 9, 14); cal = {fri: True, date(2026,9,12): False, date(2026,9,13): False, mon: True, date(2026,9,15): False, date(2026,9,16): True}
        self.assertEqual(trading_date_for_quote(datetime(2026,9,11,21,tzinfo=BJ), cal), mon); self.assertEqual(trading_date_for_quote(datetime(2026,9,12,1,tzinfo=BJ), cal), mon); self.assertIsNone(trading_date_for_quote(datetime(2026,9,15,10,tzinfo=BJ), cal))
        cal[date(2026,9,15)] = True; self.assertEqual(trading_date_for_quote(datetime(2026,9,15,10,tzinfo=BJ), cal), date(2026,9,15))
    def test_market_state_sdk_schedule_shapes(self):
        q = {"trading_time": {"day": [["09:00:00", "10:15:00"]], "night": [["21:00:00", "26:30:00"]]}}
        self.assertEqual(market_state(q, datetime(2026, 9, 10, 22, tzinfo=BJ)), "scheduled_open")
        self.assertEqual(market_state(q, datetime(2026, 9, 10, 15, tzinfo=BJ)), "outside_scheduled_hours")
        self.assertEqual(market_state({"trading_time": "not-json"}, datetime.now(BJ)), "unknown")
    def test_bar_close_rejected(self):
        with self.assertRaises(CollectorError): collect("demo", {**self.config(), "trigger_mode":"bar_close"}, seconds=1, sound=False)
    def test_fake_no_data_and_error_summary_close(self):
        with tempfile.TemporaryDirectory() as td:
            api = FakeNoData(); r = collect("live", self.config(), seconds=.05, output_root=td, api=api, clock=lambda: datetime(2026,9,10,1,30,tzinfo=timezone.utc), sound=False); self.assertEqual(r["status"], "snapshot_only"); self.assertTrue(api.closed)
            raw = Path(r["run_directory"],"quotes.jsonl").read_text(encoding="utf-8").splitlines(); self.assertEqual(json.loads(raw[0])["record_type"], "initial_snapshot")
            bad = FakeNoData(RuntimeError("secret")); r = collect("live", self.config(), seconds=1, output_root=td, api=bad, sound=False); self.assertEqual(r["status"], "error"); self.assertTrue(bad.closed)
    def test_strict_json(self):
        with tempfile.TemporaryDirectory() as td:
            r = collect("demo", self.config(), output_root=td, sound=False); raw = Path(r["run_directory"], "summary.json").read_text(); self.assertNotIn("NaN", raw); json.loads(raw)

if __name__ == "__main__": unittest.main(verbosity=2)
