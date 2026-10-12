"""Independent review of the live adapter using a local fake service only."""
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from collector import BJ, collect


class FakeStream:
    def __init__(self, offset=0, expired=False):
        self.now = datetime(2026, 9, 10, 9, 30, tzinfo=BJ)
        self.offset, self.expired = offset, expired
        self.q = {"datetime": ""}
        self.index = 0
        self.closed = False

    def get_quote(self, symbol):
        self.q.update(instrument_id=symbol, expired=self.expired)
        return self.q

    def get_trading_calendar(self, *args):
        return [{"date": self.now.date()+timedelta(days=i),
                 "trading": (self.now.date()+timedelta(days=i)).weekday()<5}
                for i in range(-20, 10)]

    def get_kline_serial(self, *args, **kwargs):
        days = [r["date"] for r in self.get_trading_calendar()
                if r["trading"] and r["date"] <= self.now.date()][-6:]
        return [{"id": i, "datetime": int(datetime.combine(d, datetime.min.time(), BJ).timestamp()*1e9),
                 "high": 103 if i==5 else 100} for i,d in enumerate(days)]

    def is_serial_ready(self, serial): return True
    def is_changing(self, quote): return True
    def close(self): self.closed = True

    def wait_update(self, deadline=None):
        if self.index == 3:
            time.sleep(.03)
            return False
        self.now += timedelta(seconds=1)
        self.q.update(datetime=(self.now+timedelta(seconds=self.offset)).isoformat(),
                      last_price=[99,101,102][self.index], highest=103,
                      bid_price1=98,ask_price1=104,volume=self.index+1)
        self.index += 1
        return True


class IntegrationTests(unittest.TestCase):
    config = dict(symbols=["INE.sc2610"], trigger_mode="intraday", lookback_days=5, max_age_seconds=120)

    def test_live_path_quotes_engine_and_persistent_dedup(self):
        with tempfile.TemporaryDirectory() as folder:
            for expected_alerts in [1, 0]:
                api = FakeStream()
                result = collect("live",self.config,seconds=.15,output_root=folder,
                                 api=api,clock=lambda:api.now,sound=False)
                self.assertEqual(result["status"], "quotes_verified")
                self.assertEqual(len(result["alerts"]), expected_alerts)
                self.assertTrue(result["symbols"]["INE.sc2610"]["strategy_ready"])
                self.assertTrue(api.closed)
            with closing(sqlite3.connect(result["signals_database"])) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM alerts").fetchone()[0],1)
                self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0],6)

    def test_stale_future_and_expired_are_captured_but_cannot_alert(self):
        for offset,expired in [(-300,False),(30,False),(0,True)]:
            with self.subTest(offset=offset,expired=expired), tempfile.TemporaryDirectory() as folder:
                api = FakeStream(offset,expired)
                result = collect("live",self.config,seconds=.15,output_root=folder,
                                 api=api,clock=lambda:api.now,sound=False)
                self.assertEqual(result["status"],"partial_data")
                self.assertEqual(result["symbols"]["INE.sc2610"]["valid_recent_quotes"],0)
                self.assertEqual(result["alerts"],[])
                lines = Path(result["run_directory"],"quotes.jsonl").read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(lines),4)
                self.assertTrue(all(json.loads(line)["valid"] is False for line in lines))


if __name__ == "__main__": unittest.main()
