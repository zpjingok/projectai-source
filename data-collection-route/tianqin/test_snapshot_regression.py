"""Regression evidence using fake SDK objects; no network or credentials."""
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from collections import UserDict
from collector import BJ, collect, market_state
from test_integration import FakeStream

SCHEDULE = {"day": [["09:00:00", "10:15:00"], ["10:30:00", "11:30:00"], ["13:30:00", "15:00:00"]],
            "night": [["21:00:00", "26:30:00"]]}
CONFIG = dict(symbols=["INE.sc2610"],trigger_mode="intraday",lookback_days=5,max_age_seconds=120)


class SnapshotApi(FakeStream):
    def __init__(self, fresh=False, history_error=False):
        super().__init__()
        self.now = datetime(2026,9,11,9,30,tzinfo=BJ) if fresh else datetime(2026,9,11,16,30,tzinfo=BJ)
        self.stamp = self.now if fresh else self.now.replace(hour=15,minute=0)
        self.history_error = history_error

    def get_quote(self, symbol):
        self.q.update(instrument_id=symbol,expired=False,datetime=self.stamp.isoformat(),
                      last_price=100,highest=103,bid_price1=99,ask_price1=101,volume=20,trading_time=SCHEDULE)
        return self.q

    def get_kline_serial(self, *args, **kwargs):
        if self.history_error: raise RuntimeError("fake historical service error")
        return super().get_kline_serial(*args, **kwargs)

    def wait_update(self, deadline=None):
        time.sleep(.02)
        return False


class MetadataApi(SnapshotApi):
    def __init__(self):
        super().__init__(fresh=True)
        self.events = 0

    def wait_update(self, deadline=None):
        self.events += 1
        if self.events <= 2:
            self.q["volume"] += 1
            return True
        if self.events == 3:
            self.now += timedelta(seconds=1)
            self.q.update(datetime=self.now.isoformat(),last_price=101)
            return True
        return super().wait_update(deadline)


class SnapshotRegressionTests(unittest.TestCase):
    def run_fake(self, api, directory):
        return collect("live",CONFIG,seconds=.08,output_root=directory,api=api,clock=lambda:api.now,sound=False)

    def test_closed_snapshot_saved_with_original_time_and_age(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.run_fake(SnapshotApi(),folder)
            stats = result["symbols"]["INE.sc2610"]
            self.assertEqual(stats["initial_snapshots"],1)
            self.assertEqual(stats["received_updates"],0)
            self.assertEqual(stats["valid_recent_quotes"],0)
            self.assertEqual(stats["latest_observed_age_seconds"],5400)
            self.assertIn("15:00:00",stats["latest_observed_quote_time"])
            self.assertNotEqual(result["status"],"quotes_verified")
            self.assertEqual(result["alerts"],[])
            with closing(sqlite3.connect(Path(result["run_directory"])/"quotes.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT record_type,valid,reason FROM quotes").fetchall(),
                                 [("initial_snapshot",0,"stale_quote")])

    def test_fresh_snapshot_alone_does_not_verify_stream(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.run_fake(SnapshotApi(fresh=True),folder)
            self.assertEqual(result["symbols"]["INE.sc2610"]["valid_initial_snapshots"],1)
            self.assertEqual(result["symbols"]["INE.sc2610"]["distinct_quote_times"],0)
            self.assertNotEqual(result["status"],"quotes_verified")

    def test_metadata_repeating_initial_time_does_not_verify_stream(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.run_fake(MetadataApi(),folder)
            self.assertEqual(result["symbols"]["INE.sc2610"]["distinct_quote_times"],1)
            self.assertNotEqual(result["status"],"quotes_verified")

    def test_history_error_preserves_quote_already_received(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.run_fake(SnapshotApi(history_error=True),folder)
            self.assertEqual(result["history_subscription"],"partial")
            self.assertEqual(result["history_error_types"]["INE.sc2610"],"RuntimeError")
            self.assertFalse(result["symbols"]["INE.sc2610"]["strategy_ready"])
            self.assertEqual(result["alerts"],[])
            self.assertEqual(result["symbols"]["INE.sc2610"]["initial_snapshots"],1)
            self.assertEqual(len((Path(result["run_directory"])/"quotes.jsonl").read_text(encoding="utf-8").splitlines()),1)

    def test_real_sdk_schedule_structure_and_malformed_input(self):
        for schedule in [SCHEDULE,json.dumps(SCHEDULE)]:
            q = UserDict(trading_time=schedule)
            self.assertEqual(market_state(q,datetime(2026,9,11,16,30,tzinfo=BJ)),"outside_scheduled_hours")
            self.assertEqual(market_state(q,datetime(2026,9,12,1,tzinfo=BJ)),"scheduled_open")
        for malformed in [{"day":[["bad","bad"]]}, {"day":[["13","15"]]}, "not-json"]:
            self.assertEqual(market_state({"trading_time":malformed},datetime.now(BJ)),"unknown")


if __name__ == "__main__": unittest.main()
