"""Offline: the last bar of a session is saved in its final form after the close, with no new ticks (ZPJ 2026-11-11).

Before: CZCE.SH701 30m 14:30 bar kept the values of its first seconds until the night session, because after
15:00 no ticks arrive and nothing triggered a save. Small periods (1m..15m) are saved every 30 minutes.
Runs the real collector loop against a fake Tianqin feed and a fake clock, in a temporary folder.
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas as pd

import live_collector
from live_collector import _should_flush, run_live_collector

SH = ZoneInfo("Asia/Shanghai")
QUOTE = {"trading_time": {"day": [["09:00:00", "11:30:00"], ["13:30:00", "15:00:00"]],
                          "night": [["21:00:00", "23:00:00"]]}}
CALENDAR = {"dates": [{"date": "2026-10-21", "trading": True}, {"date": "2026-10-22", "trading": True}]}


def ns(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=SH).timestamp() * 1_000_000_000)


class ShouldFlushTest(unittest.TestCase):
    base = dict(is_initial=False, is_closed=False, prev_closed=False, new_bar_advanced=False, elapsed=10.0,
                tail_end_ts=1000.0, now_ts=1010.0)

    def test_small_periods_wait_30_minutes_not_every_bar(self):
        self.assertFalse(_should_flush("1m", **{**self.base, "new_bar_advanced": True}))
        self.assertFalse(_should_flush("5m", **{**self.base, "elapsed": 1799.0}))
        self.assertTrue(_should_flush("5m", **{**self.base, "elapsed": 1800.0}))

    def test_small_period_saved_at_the_close(self):
        closed = {**self.base, "is_closed": True}
        self.assertFalse(_should_flush("1m", **{**closed, "now_ts": 1030.0}))   # a pause between ticks
        self.assertTrue(_should_flush("1m", **{**closed, "now_ts": 1120.0}))    # 2 minutes, no new bar: break / close
        self.assertFalse(_should_flush("1m", **{**closed, "now_ts": 1120.0, "prev_closed": True}))  # already saved closed

    def test_larger_periods_save_when_a_bar_closes(self):
        self.assertTrue(_should_flush("30m", **{**self.base, "is_closed": True}))
        self.assertTrue(_should_flush("60m", **{**self.base, "new_bar_advanced": True}))
        self.assertFalse(_should_flush("30m", **self.base))


class SessionCloseLoopTest(unittest.TestCase):
    def test_last_30m_bar_is_saved_final_after_the_close(self):
        clock = {"t": datetime(2026, 10, 21, 14, 30, 20, tzinfo=SH).timestamp()}
        frame = pd.DataFrame([
            {"datetime": ns("2026-10-21T14:00:00"), "id": 1, "open": 10.0, "high": 12.0, "low": 9.0, "close": 11.0, "volume": 5.0, "close_oi": 7.0},
            {"datetime": ns("2026-10-21T14:30:00"), "id": 2, "open": 11.0, "high": 11.0, "low": 11.0, "close": 11.0, "volume": 1.0, "close_oi": 7.0},
        ])
        changed = {"flag": False}

        class FakeApi:
            def __init__(self, *a, **k): pass
            def get_quote(self, symbol): return QUOTE
            def get_kline_serial(self, *a, **k): return frame
            def is_serial_ready(self, serial): return True
            def is_changing(self, serial):
                hit, changed["flag"] = changed["flag"], False
                return hit
            def wait_update(self, deadline=None):
                clock["t"] += 5
                # 14:40: ticks move the bar (saved later, not now); after 15:00 nothing arrives any more.
                if abs(clock["t"] - datetime(2026, 10, 21, 14, 40, tzinfo=SH).timestamp()) < 3:
                    frame.loc[1, ["high", "low", "close", "volume"]] = [15.0, 8.0, 12.0, 40.0]
                    changed["flag"] = True
                if clock["t"] > datetime(2026, 10, 21, 15, 3, tzinfo=SH).timestamp():
                    raise KeyboardInterrupt   # end of the scenario
            def close(self): pass

        class FakeDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(clock["t"], tz or timezone.utc)

        sdk = SimpleNamespace(TqApi=FakeApi, TqAuth=lambda *a: None, TqSim=lambda: None)
        fake_time = SimpleNamespace(time=lambda: clock["t"], sleep=lambda s: None)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as temp:
            root = Path(temp)
            target = root / "bars" / "TEST" / "30m.json"
            with patch.dict("sys.modules", {"tqsdk": sdk}), \
                 patch("live_collector.resolve_tq_creds", return_value=("t", "t")), \
                 patch("live_collector.load_enabled_scope", return_value=[{"symbol": "TEST"}]), \
                 patch("live_collector._refresh_calendar_for_date", side_effect=lambda api, day, prev, payload: (day, CALENDAR)), \
                 patch("live_collector._safe_quote", side_effect=lambda q: q), \
                 patch("live_collector.time", fake_time), \
                 patch("live_collector.datetime", FakeDateTime), \
                 patch("live_collector.signal.signal"):
                saved = []
                real_write = live_collector._atomic_write_json
                def spy(path, data):
                    real_write(path, data)
                    if Path(path) == target:
                        saved.append({**data["bars"][-1], "_at": datetime.fromtimestamp(clock["t"], SH).strftime("%H:%M:%S")})
                with patch("live_collector._atomic_write_json", side_effect=spy):
                    with self.assertRaises(KeyboardInterrupt):
                        run_live_collector(state_dir=root, timeframes=["30m"])
            first, last = saved[0], saved[-1]
            self.assertEqual((first["_at"], first["high"], first["close"], first["is_complete"]), ("14:30:20", 11.0, 11.0, False))
            # The 14:40 ticks are not saved on their own (30-minute timer); then the 30-minute save and the close.
            self.assertFalse([x for x in saved if "14:30:21" <= x["_at"] < "15:00:00"])
            self.assertGreaterEqual(last["_at"], "15:00:00")
            self.assertEqual((last["high"], last["low"], last["close"], last["is_complete"]), (15.0, 8.0, 12.0, True))


if __name__ == "__main__":
    unittest.main()
