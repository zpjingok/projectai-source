import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from engine import Engine

NOW = datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc)

def bar(**kw):
    d = {"source":"sim", "symbol":"sc2610", "trading_date":"2026-09-10", "bar_id":"b1", "ts":"2026-09-10T11:59:30+00:00", "last":110, "high":110, "history":[{"trading_date":f"2026-09-{i:02d}","high":100+i,"complete":True} for i in range(1,6)]}
    d.update(kw); return d

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.db = Path(self.tmp.name)/"a.sqlite"; self.cfg={"trigger_mode":"intraday","max_age_seconds":120}; self.e=Engine(self.db,self.cfg,lambda:NOW)
    def tearDown(self): self.e.close(); self.tmp.cleanup()
    def test_strict_greater_and_current_day_excluded(self):
        self.assertIsNone(self.e.process_bar(bar(last=105)))
        self.assertIsNotNone(self.e.process_bar(bar(bar_id="b2",last=106)))
        self.assertIsNone(self.e.process_bar(bar(bar_id="b3",last=105,history=bar()["history"]+[ {"trading_date":"2026-09-10","high":999,"complete":True}])))
    def test_insufficient_history(self): self.assertIsNone(self.e.process_bar(bar(history=bar()["history"][:4])))
    def test_duplicate_and_restart(self):
        self.assertIsNone(self.e.process_bar(bar(last=105))); self.assertIsNotNone(self.e.process_bar(bar(bar_id="b2"))); self.assertIsNone(self.e.process_bar(bar(bar_id="b2")))
        self.e.close(); self.e=Engine(self.db,self.cfg,lambda:NOW); self.assertIsNone(self.e.process_bar(bar(bar_id="b2")))
    def test_stale_future_and_invalid(self):
        for i,ts in enumerate(["2026-09-09T11:00:00+00:00","2026-09-10T12:01:00+00:00"]): self.assertIsNone(self.e.process_bar(bar(bar_id=f"x{i}",ts=ts)))
        self.assertIsNone(self.e.process_bar(bar(bar_id="nan",last=float("nan"))))
    def test_source_isolation(self):
        self.assertIsNone(self.e.process_bar(bar(source="live",last=105))); self.assertIsNotNone(self.e.process_bar(bar(source="live",bar_id="b2"))); self.assertIsNone(self.e.process_bar(bar(source="sim",last=105))); self.assertIsNotNone(self.e.process_bar(bar(source="sim",bar_id="b2")))
    def test_bar_close(self):
        self.e.close(); self.e=Engine(self.db,{"trigger_mode":"bar_close","max_age_seconds":120},lambda:NOW)
        self.assertIsNone(self.e.process_bar(bar(bar_id="closed0",closed=True,last=105))); self.assertIsNotNone(self.e.process_bar(bar(bar_id="closed1",closed=True,last=110)))
    def test_only_recent_five_days(self):
        history=[{"trading_date":"2026-08-01","high":999,"complete":True}]+[{"trading_date":f"2026-09-{i:02d}","high":100+i,"complete":True} for i in range(1,7)]
        self.assertIsNone(self.e.process_bar(bar(last=106,history=history,bar_id="old0")))
        self.assertIsNotNone(self.e.process_bar(bar(last=107,history=history,bar_id="old1")))
    def test_same_session_round_trip_one_alert(self):
        self.e.process_bar(bar(last=105,bar_id="r0"))
        self.assertIsNotNone(self.e.process_bar(bar(last=106,bar_id="r1")))
        self.e.process_bar(bar(last=104,bar_id="r2"))
        self.assertIsNone(self.e.process_bar(bar(last=107,bar_id="r3")))
        self.assertEqual(self.e.conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 1)
    def test_expired_restarts_baseline(self):
        self.assertIsNone(self.e.process_bar(bar(last=105,bar_id="stale",ts="2026-09-10T11:00:00+00:00")))
        self.assertIsNone(self.e.process_bar(bar(last=110,bar_id="fresh",ts="2026-09-10T11:59:30+00:00")))
    def test_out_of_order_does_not_cross(self):
        self.assertIsNone(self.e.process_bar(bar(last=105,bar_id="t0",ts="2026-09-10T11:59:30+00:00")))
        self.assertIsNone(self.e.process_bar(bar(last=110,bar_id="t1",ts="2026-09-10T11:59:00+00:00")))
    def test_long_gap_rebuilds_baseline(self):
        self.assertIsNone(self.e.process_bar(bar(last=105,bar_id="g0",ts="2026-09-10T11:59:30+00:00")))
        self.e.close(); self.e=Engine(self.db,self.cfg,lambda:datetime(2026,9,10,12,5,1,tzinfo=timezone.utc))
        self.assertIsNone(self.e.process_bar(bar(last=110,bar_id="g1",ts="2026-09-10T12:05:00+00:00")))
    def test_insufficient_history_clears_baseline(self):
        self.assertIsNone(self.e.process_bar(bar(last=105,bar_id="h0")))
        self.assertIsNone(self.e.process_bar(bar(last=110,bar_id="h1",history=bar()["history"][:4])))
        self.assertIsNone(self.e.process_bar(bar(last=110,bar_id="h2")))
    def test_invalid_values_are_null_in_audit(self):
        self.assertIsNone(self.e.process_bar(bar(last=float("nan"),bar_id="null1")))
        row=self.e.conn.execute("SELECT last, high, payload_json FROM observations WHERE bar_id='null1'").fetchone()
        self.assertIsNone(row[0]); self.assertIn('"last": null', row[2])

if __name__ == "__main__": unittest.main()
