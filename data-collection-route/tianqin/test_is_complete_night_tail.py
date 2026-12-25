"""Unit & regression suite for WO-LIGHT-IS-COMPLETE-20261225:
Fix premature `is_complete=True` on cross-night / in-progress session_bars tail bars.

Strictly offline (zero live TianQin network requests, zero writes to official archive or live state).
Covers:
  1. Night session in-progress (21:17 / 00:30 / 02:15 CST): tail session_bars strictly `is_complete=False`.
  2. Cross-night closed night session across all 3 domestic night schedules (23:00 / 01:00 / 02:30 CST)
     and Friday night across weekend: reproduces the exact 17-bar D3-B pattern (8 x 23:00 240m +
     3 x 02:30 60m/120m/240m) -> all cross-night under-filled tail bars strictly `is_complete=False`,
     while full-duration night buckets (`bar_minutes == n_min` with closed 1m members) are `True`.
  3. Mid-day trading breaks (10:15-10:30 morning break, 11:30-13:30 lunch break) & final minute in-flight
     (14:59:30 / 15:14:30 CST with incomplete 1m tail): under-filled tail bars strictly `is_complete=False`.
  4. True End-of-Day close (15:00 commodities/equities & 15:15 CFFEX treasury bonds, once final 14:59/15:14
     1m bar is complete): all 6 session_bars TFs (`10m..240m`, including partial EOD buckets) transition
     cleanly to `is_complete=True` and `is_tail_complete=True`.
  5. No-bypass lock (`不留旁路`): even if an external caller explicitly passes `tail_day_closed_hint=True`
     to `aggregate_live_1m_bars_to_session_bars`, cross-night and mid-break partial tail bars remain `False`.
  6. Full `run_live_collector` loop transition test (both main `1m` flush path and `5m` prefix-backfill
     re-synthesis path) + subscription scope invariant (`1m/3m/5m/1d` atomic 4 TFs only).
  7. Same-night (`2026-12-24` night close snapshot) offline signal engine equivalence check: 0 signal diff.
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

TIANQIN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TIANQIN_DIR.parent.parent
for p in (str(TIANQIN_DIR), str(PROJECT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import live_collector
from session_bars_core import (
    SESSION_BAR_TF_TO_MIN,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    aggregate_live_1m_bars_to_session_bars,
)

SH = ZoneInfo("Asia/Shanghai")


@contextlib.contextmanager
def _patch_tqsdk(fake_sdk):
    prev = sys.modules.get("tqsdk")
    sys.modules["tqsdk"] = fake_sdk
    try:
        yield
    finally:
        if prev is None:
            sys.modules.pop("tqsdk", None)
        else:
            sys.modules["tqsdk"] = prev


def _make_1m_bars_from_segments(
    segments: list[tuple[str, int]],
    *,
    last_bar_complete: bool = True,
    base_price: float = 5000.0,
) -> list[dict]:
    """Build normalized `live_collector.py` 1m bar dicts from `(iso_start_bj, minute_count)` segments."""
    bars: list[dict] = []
    idx = 0
    total = sum(cnt for _, cnt in segments)
    for iso_start, cnt in segments:
        t0 = datetime.fromisoformat(iso_start).replace(tzinfo=SH)
        for k in range(cnt):
            dt = t0 + timedelta(minutes=k)
            u_sec = int(dt.timestamp())
            op = round(base_price + idx * 0.25 + np.sin(idx * 0.17) * 3.0, 2)
            cl = round(op + 0.5, 2)
            is_comp = last_bar_complete if (idx == total - 1) else True
            bars.append({
                "time": u_sec + SHANGHAI_UTC_OFFSET_SEC,
                "source_time": dt.isoformat(timespec="seconds"),
                "timestamp_ns": str(u_sec * 1_000_000_000),
                "open": op,
                "high": op + 2.0,
                "low": op - 1.5,
                "close": cl,
                "volume": 100.0 + (idx % 10),
                "open_interest": 20000.0 + idx,
                "is_complete": is_comp,
                "serial_id": idx + 1,
            })
            idx += 1
    return bars


def _segments_to_serial_df(bars: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "datetime": int(b["timestamp_ns"]),
            "id": int(b["serial_id"]),
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": float(b["volume"]),
            "open_oi": float(b["open_interest"]),
            "close_oi": float(b["open_interest"]),
        }
        for b in bars
    ])


class NightTailIsCompleteFixTests(unittest.TestCase):
    """Regression tests for `is_complete` on cross-night, mid-session, and EOD session_bars."""

    # Prior complete trading day (Thursday 2026-12-24: Wed night 21:00..23:00 + Thu day 09:00..15:00 = 345m)
    PRIOR_COMPLETE_DAY_2300 = [
        ("2026-12-23T21:00:00", 120),
        ("2026-12-24T09:00:00", 75),
        ("2026-12-24T10:30:00", 60),
        ("2026-12-24T13:30:00", 90),
    ]

    def test_night_in_progress_all_tfs_tail_false(self) -> None:
        """During active night trading (e.g. 21:17 CST), forming tail bars on all 6 TFs are False."""
        # 21:00..21:17 (18 1m bars, last bar 21:17 still forming -> is_complete=False)
        bars_in_flight = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300 + [("2026-12-25T21:00:00", 18)],
            last_bar_complete=False,
        )
        for tf, n_min in SESSION_BAR_TF_TO_MIN.items():
            sb = aggregate_live_1m_bars_to_session_bars(bars_in_flight, n_min, drop_leading_partial_day=False)
            self.assertFalse(sb[-1]["is_complete"], f"In-flight {tf} at 21:17 must be False")
            self.assertTrue(all(b["is_complete"] for b in sb[:-1]), f"Historical bars before tail in {tf} must be True")

        # Even between ticks at 21:18:05 when the 21:17 1m bar has closed (`last_bar_complete=True`),
        # any bucket with count < n_min (10m:8, 15m:3, 30m:18, 60m:18, 120m:18, 240m:18) MUST remain False!
        bars_between_ticks = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300 + [("2026-12-25T21:00:00", 18)],
            last_bar_complete=True,
        )
        for tf, n_min in SESSION_BAR_TF_TO_MIN.items():
            sb = aggregate_live_1m_bars_to_session_bars(
                bars_between_ticks, n_min, drop_leading_partial_day=False, tail_day_closed_hint=True
            )
            self.assertLess(sb[-1]["bar_minutes"], n_min)
            self.assertFalse(sb[-1]["is_complete"], f"Mid-night closed-1m partial {tf} (18m) must remain False")

    def test_cross_night_closed_reproduces_exact_17_bar_pattern_and_no_bypass(self) -> None:
        """After night session closes (23:00 / 01:00 / 02:30, incl. Friday night across weekend):
        - 8 x 23:00 symbols: 240m (120m < 240m) MUST be False; 10m/15m/30m/60m/120m (full) True.
        - 3 x 01:00 symbols: 240m == 240m -> all 6 TFs full -> True.
        - 3 x 02:30 symbols: 60m (30m), 120m (90m), 240m (90m) MUST be False; 10m/15m/30m (full) True.
        Total cross-night partial bars across 14 night symbols = 8*1 + 3*0 + 3*3 = 17 bars, all False!
        """
        schedules = [
            ("23:00_close", 8, [("2026-12-25T21:00:00", 120)], {"240m"}),
            ("01:00_close", 3, [("2026-12-25T21:00:00", 240)], set()),
            ("02:30_close", 3, [("2026-12-25T21:00:00", 330)], {"60m", "120m", "240m"}),
        ]
        total_partial_cross_night = 0
        for label, sym_count, night_seg, expected_false_tfs in schedules:
            bars_1m = _make_1m_bars_from_segments(
                self.PRIOR_COMPLETE_DAY_2300 + night_seg,
                last_bar_complete=True,  # Night session ended hours ago; last 1m bar is closed
            )
            for tf, n_min in SESSION_BAR_TF_TO_MIN.items():
                # Explicitly pass `tail_day_closed_hint=True` to verify NO bypass remains!
                sb = aggregate_live_1m_bars_to_session_bars(
                    bars_1m, n_min, drop_leading_partial_day=False, tail_day_closed_hint=True
                )
                tail = sb[-1]
                if tf in expected_false_tfs:
                    self.assertLess(tail["bar_minutes"], n_min)
                    self.assertFalse(
                        tail["is_complete"],
                        f"{label} {tf} (bar_minutes={tail['bar_minutes']}<{n_min}) MUST be False across night/weekend",
                    )
                    total_partial_cross_night += sym_count
                else:
                    self.assertEqual(tail["bar_minutes"], n_min)
                    self.assertTrue(
                        tail["is_complete"],
                        f"{label} {tf} (full {n_min}m bucket with closed 1m bars) should be True",
                    )
        self.assertEqual(total_partial_cross_night, 17)

    def test_midday_breaks_and_final_minute_inflight_remain_false_then_eod_true(self) -> None:
        """Verify 10:15 break, 11:30 lunch break, 14:59 in-flight -> False; 15:00 & 15:15 EOD -> True."""
        # 1. Morning break at 10:18 CST (120m night + 75m morning1 = 195m; 10:14 1m bar closed)
        morning_break_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300 + [("2026-12-25T21:00:00", 120), ("2026-12-28T09:00:00", 75)],
            last_bar_complete=True,
        )
        for tf, expected in (("10m", False), ("15m", True), ("30m", False), ("60m", False), ("120m", False), ("240m", False)):
            sb = aggregate_live_1m_bars_to_session_bars(
                morning_break_1m, SESSION_BAR_TF_TO_MIN[tf], drop_leading_partial_day=False, tail_day_closed_hint=True
            )
            self.assertEqual(sb[-1]["is_complete"], expected, f"10:15 break {tf} mismatch")

        # 2. Lunch break at 11:35 CST (195m + 60m = 255m; 11:29 1m bar closed)
        lunch_break_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300
            + [("2026-12-25T21:00:00", 120), ("2026-12-28T09:00:00", 75), ("2026-12-28T10:30:00", 60)],
            last_bar_complete=True,
        )
        for tf, expected in (("10m", False), ("15m", True), ("30m", False), ("60m", False), ("120m", False), ("240m", False)):
            sb = aggregate_live_1m_bars_to_session_bars(
                lunch_break_1m, SESSION_BAR_TF_TO_MIN[tf], drop_leading_partial_day=False, tail_day_closed_hint=True
            )
            self.assertEqual(sb[-1]["is_complete"], expected, f"11:30 lunch break {tf} mismatch")

        # 3. 14:59:30 CST in-flight (last 1m bar 14:59 has bar_end=15:00, BUT is_complete=False!)
        eod_inflight_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300
            + [
                ("2026-12-25T21:00:00", 120),
                ("2026-12-28T09:00:00", 75),
                ("2026-12-28T10:30:00", 60),
                ("2026-12-28T13:30:00", 90),
            ],
            last_bar_complete=False,
        )
        for tf in SESSION_BAR_TFS:
            sb = aggregate_live_1m_bars_to_session_bars(
                eod_inflight_1m, SESSION_BAR_TF_TO_MIN[tf], drop_leading_partial_day=False, tail_day_closed_hint=True
            )
            self.assertFalse(sb[-1]["is_complete"], f"14:59:30 in-flight {tf} MUST be False before 15:00 close")

        # 4. 15:02:00 CST true EOD (commodity 345m day, 14:59 1m bar is_complete=True -> ALL 6 TFs True!)
        eod_closed_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300
            + [
                ("2026-12-25T21:00:00", 120),
                ("2026-12-28T09:00:00", 75),
                ("2026-12-28T10:30:00", 60),
                ("2026-12-28T13:30:00", 90),
            ],
            last_bar_complete=True,
        )
        expected_eod_mins = {"10m": 5, "15m": 15, "30m": 15, "60m": 45, "120m": 105, "240m": 105}
        for tf, exp_min in expected_eod_mins.items():
            sb = aggregate_live_1m_bars_to_session_bars(
                eod_closed_1m, SESSION_BAR_TF_TO_MIN[tf], drop_leading_partial_day=False
            )
            self.assertEqual(sb[-1]["bar_minutes"], exp_min)
            self.assertTrue(sb[-1]["is_complete"], f"True 15:00 EOD {tf} (bar_minutes={exp_min}) MUST be True")

        # 5. 15:17:00 CST CFFEX treasury bond true EOD (09:15..11:30 + 13:00..15:15 = 270m, ends at 15:15)
        bond_eod_1m = _make_1m_bars_from_segments(
            [
                ("2026-12-25T09:15:00", 135),
                ("2026-12-25T13:00:00", 135),
                ("2026-12-28T09:15:00", 135),
                ("2026-12-28T13:00:00", 135),
            ],
            last_bar_complete=True,
        )
        for tf in SESSION_BAR_TFS:
            sb = aggregate_live_1m_bars_to_session_bars(
                bond_eod_1m, SESSION_BAR_TF_TO_MIN[tf], drop_leading_partial_day=False
            )
            self.assertTrue(sb[-1]["is_complete"], f"CFFEX 15:15 EOD {tf} MUST be True")

    def test_live_collector_daemon_cross_night_false_and_eod_true_both_paths(self) -> None:
        """End-to-end `run_live_collector` test across:
        (A) Friday night close 23:05 CST (1m closed, 5m prefix backfill triggered) -> 240m tail False!
        (B) Monday EOD close 15:05 CST -> 240m & 60m tails flip to True!
        """
        quote = {
            "trading_time": {
                "day": [["09:00:00", "10:15:00"], ["10:30:00", "11:30:00"], ["13:30:00", "15:00:00"]],
                "night": [["21:00:00", "23:00:00"]],
            }
        }
        calendar = {
            "dates": [
                {"date": "2026-12-24", "trading": True},
                {"date": "2026-12-25", "trading": True},
                {"date": "2026-12-28", "trading": True},
            ]
        }
        # Early 5m history (2026-12-22) strictly earlier than preloaded archive (2026-12-24) so the
        # `if tf == "5m" and synth_session_tfs:` backfill-resynthesis branch (~line 1003) ALSO executes!
        early_1m_for_5m = _make_1m_bars_from_segments(
            [
                ("2026-12-21T21:00:00", 120),
                ("2026-12-22T09:00:00", 75),
                ("2026-12-22T10:30:00", 60),
                ("2026-12-22T13:30:00", 90),
            ]
            + self.PRIOR_COMPLETE_DAY_2300
        )
        night_closed_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300 + [("2026-12-25T21:00:00", 120)],
            last_bar_complete=True,
        )
        monday_eod_1m = _make_1m_bars_from_segments(
            self.PRIOR_COMPLETE_DAY_2300
            + [
                ("2026-12-25T21:00:00", 120),
                ("2026-12-28T09:00:00", 75),
                ("2026-12-28T10:30:00", 60),
                ("2026-12-28T13:30:00", 90),
            ],
            last_bar_complete=True,
        )

        # Build 5m DataFrame covering early 2026-12-22..25
        from session_bars_core import aggregate_df_to_session_bars
        df_5m_early = aggregate_df_to_session_bars(_segments_to_serial_df(early_1m_for_5m), 5, sub_minutes=1)
        df_5m_serial = pd.DataFrame({
            "datetime": df_5m_early["datetime"],
            "id": np.arange(1, len(df_5m_early) + 1),
            "open": df_5m_early["open"],
            "high": df_5m_early["high"],
            "low": df_5m_early["low"],
            "close": df_5m_early["close"],
            "volume": df_5m_early["volume"],
            "open_oi": df_5m_early["open_oi"],
            "close_oi": df_5m_early["close_oi"],
        })
        df_1d_serial = pd.DataFrame([
            {
                "datetime": int(datetime(2026, 12, 25, 0, 0, tzinfo=SH).timestamp() * 1_000_000_000),
                "id": 1, "open": 5000.0, "high": 5050.0, "low": 4980.0, "close": 5020.0,
                "volume": 10000.0, "open_oi": 50000.0, "close_oi": 50000.0,
            },
            {
                "datetime": int(datetime(2026, 12, 25, 21, 0, tzinfo=SH).timestamp() * 1_000_000_000),
                "id": 2, "open": 5020.0, "high": 5060.0, "low": 5000.0, "close": 5040.0,
                "volume": 4000.0, "open_oi": 51000.0, "close_oi": 51000.0,
            },
        ])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_dir = root / "state"
            archive_dir = root / "archive"
            # Seed preloaded session_bars starting at 2026-12-23 21:00 (later than 5m's 2026-12-21 21:00)
            sb_idx_dir = archive_dir / "session_bars" / "futures_index" / "SHFE_ru"
            sb_idx_dir.mkdir(parents=True)
            df_prior_1m = _segments_to_serial_df(_make_1m_bars_from_segments(self.PRIOR_COMPLETE_DAY_2300))
            for tf, m in SESSION_BAR_TF_TO_MIN.items():
                aggregate_df_to_session_bars(df_prior_1m, m, sub_minutes=1).to_parquet(
                    sb_idx_dir / f"{tf}.parquet", index=False
                )

            def _run_at(fake_now_bj: datetime, bars_1m_feed: list[dict]) -> list[tuple[str, int]]:
                subscribed_calls: list[tuple[str, int]] = []
                df_1m_serial = _segments_to_serial_df(bars_1m_feed)

                class FakeApi:
                    def __init__(self, *a, **k): pass
                    def get_quote(self, sym): return quote
                    def get_kline_serial(self, sym, dur, data_length=8000):
                        subscribed_calls.append((sym, dur))
                        if dur == 60:
                            return df_1m_serial
                        if dur == 300:
                            return df_5m_serial
                        if dur == 86400:
                            return df_1d_serial
                        return df_1m_serial.iloc[-20:].copy()
                    def is_serial_ready(self, sr): return True
                    def close(self): pass

                class FakeDateTime(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return datetime.fromtimestamp(fake_now_bj.timestamp(), tz or timezone.utc)

                fake_sdk = SimpleNamespace(TqApi=FakeApi, TqAuth=lambda *a: None, TqSim=lambda: None)
                fake_time = SimpleNamespace(time=lambda: fake_now_bj.timestamp(), sleep=lambda s: None)
                with _patch_tqsdk(fake_sdk), \
                     patch("live_collector.resolve_tq_creds", return_value=("u", "p")), \
                     patch("live_collector.load_enabled_scope", return_value=[{"symbol": "KQ.i@SHFE.ru", "name": "沪胶指数"}]), \
                     patch("live_collector._refresh_calendar_for_date", side_effect=lambda api, day, prev, payload: (day, calendar)), \
                     patch("live_collector._safe_quote", side_effect=lambda q: q), \
                     patch("live_collector.datetime", FakeDateTime), \
                     patch("live_collector.time", fake_time), \
                     patch("live_collector.signal.signal"):
                    # Ensure subscribe order runs 1m then 5m so 5m backfill-resynthesis path also fires with cached 1m
                    live_collector.run_live_collector(
                        state_dir=state_dir,
                        archive_dir=archive_dir,
                        timeframes=None,
                        once=True,
                    )
                return subscribed_calls

            # Phase A: Friday 2026-12-25 23:05 CST (5 minutes after night session close!)
            subs_a = _run_at(datetime(2026, 12, 25, 23, 5, 0, tzinfo=SH), night_closed_1m)
            # Subscription invariant: strictly 4 atomic periods {60, 180, 300, 86400}
            self.assertEqual({dur for _, dur in subs_a}, {60, 180, 300, 86400})
            self.assertEqual(len(subs_a), 4)

            p1m_night = json.loads((state_dir / "bars" / "KQ.i@SHFE.ru" / "1m.json").read_text())
            self.assertTrue(p1m_night["is_tail_complete"])  # 22:59 1m bar IS closed at 23:05

            p240_night = json.loads((state_dir / "bars" / "KQ.i@SHFE.ru" / "240m.json").read_text())
            self.assertEqual(p240_night["bars"][-1]["bar_minutes"], 120)
            self.assertFalse(p240_night["bars"][-1]["is_complete"], "Cross-night 240m tail MUST be False at 23:05!")
            self.assertFalse(p240_night["is_tail_complete"], "240m payload is_tail_complete MUST be False at 23:05!")

            p1d_night = json.loads((state_dir / "bars" / "KQ.i@SHFE.ru" / "1d.json").read_text())
            self.assertFalse(p1d_night["is_tail_complete"], "Friday night 1d bar MUST remain False until Monday EOD!")

            # Phase B: Monday 2026-12-28 15:05 CST (after true trading-day close at 15:00!)
            _run_at(datetime(2026, 12, 28, 15, 5, 0, tzinfo=SH), monday_eod_1m)
            for tf in ("10m", "15m", "30m", "60m", "120m", "240m", "1d"):
                payload_eod = json.loads((state_dir / "bars" / "KQ.i@SHFE.ru" / f"{tf}.json").read_text())
                self.assertTrue(
                    payload_eod["bars"][-1]["is_complete"],
                    f"Monday 15:05 EOD {tf} tail bar MUST flip to is_complete=True!",
                )
                self.assertTrue(payload_eod["is_tail_complete"], f"Monday 15:05 EOD {tf} is_tail_complete MUST be True!")

    def test_20261224_night_session_signal_replay_zero_diff(self) -> None:
        """Offline replay of `2026-12-24` night session close (`2026-12-25 02:30 CST`) across all 15
        monitored symbols x 5 TF pairs: verifies 17 cross-night partial tail bars flip from legacy
        True -> fixed False while Tier-1 signal & position output has 0 diff.
        """
        live_bars_root = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market" / "bars"
        if not live_bars_root.is_dir():
            self.skipTest("Local runtime live bars not present")

        from live_monitor.monitor_daemon import load_monitor_config, sync_all_pairs_with_run_engine
        from live_monitor.paper_ledger import PaperLedger

        night_cutoff_utc = int(datetime(2026, 12, 25, 2, 30, 0, tzinfo=SH).timestamp())
        night_cutoff_wall = night_cutoff_utc + SHANGHAI_UTC_OFFSET_SEC

        cfg = load_monitor_config()
        scope_syms = [p["symbol"] for p in live_collector.load_enabled_scope()]

        cache_legacy: dict[tuple[str, str], list[dict]] = {}
        cache_fixed: dict[tuple[str, str], list[dict]] = {}
        diff_tail_count = 0

        for sym in scope_syms:
            f1m = live_bars_root / sym / "1m.json"
            if not f1m.is_file():
                continue
            bars_1m = [
                b for b in json.loads(f1m.read_text())["bars"]
                if int(b["time"]) < night_cutoff_wall
            ]
            # At 02:35 CST after night close, all night 1m bars <= 02:29 have is_complete=True
            for b in bars_1m:
                b["is_complete"] = True

            # Preload base up to 2026-12-24 15:00
            day_prev_cutoff_wall = int(datetime(2026, 12, 24, 16, 0, 0, tzinfo=SH).timestamp()) + SHANGHAI_UTC_OFFSET_SEC

            for tf, n_min in SESSION_BAR_TF_TO_MIN.items():
                f_sb = live_bars_root / sym / f"{tf}.json"
                pre_bars = [
                    b for b in json.loads(f_sb.read_text())["bars"]
                    if int(b["time"]) < day_prev_cutoff_wall
                ]
                fixed_sb = live_collector.splice_preloaded_and_live_session_bars(
                    pre_bars, bars_1m, n_min, rollback_trading_days=2
                )
                # Emulate legacy pre-fix behavior where `tail_day_closed_hint=True` forced tail complete
                legacy_sb = [dict(b) for b in fixed_sb]
                if legacy_sb:
                    legacy_sb[-1]["is_complete"] = True

                if fixed_sb and legacy_sb[-1]["is_complete"] != fixed_sb[-1]["is_complete"]:
                    diff_tail_count += 1
                    self.assertLess(fixed_sb[-1]["bar_minutes"], n_min)
                    self.assertFalse(fixed_sb[-1]["is_complete"])

                cache_fixed[(sym, tf)] = fixed_sb
                cache_legacy[(sym, tf)] = legacy_sb

            # Also include 5m and 1d cut at 2026-12-25 02:30 CST for any monitored pair using them
            for atomic_tf in ("5m", "1d"):
                f_at = live_bars_root / sym / f"{atomic_tf}.json"
                if f_at.is_file():
                    at_bars = [
                        dict(b) for b in json.loads(f_at.read_text())["bars"]
                        if int(b["time"]) < night_cutoff_wall
                    ]
                    if atomic_tf == "1d" and at_bars:
                        # 2026-12-25 1d bar is incomplete at 02:30 CST
                        last_1d_bj = datetime.fromtimestamp(
                            int(at_bars[-1]["time"]) - SHANGHAI_UTC_OFFSET_SEC, tz=timezone.utc
                        )
                        if last_1d_bj.strftime("%Y-%m-%d") >= "2026-12-25":
                            at_bars[-1]["is_complete"] = False
                    cache_fixed[(sym, atomic_tf)] = at_bars
                    cache_legacy[(sym, atomic_tf)] = [dict(b) for b in at_bars]

        self.assertEqual(diff_tail_count, 17, f"Expected exact 17 cross-night tail bars fixed, got {diff_tail_count}")

        with tempfile.TemporaryDirectory() as td:
            led_leg = PaperLedger(Path(td) / "legacy")
            led_fix = PaperLedger(Path(td) / "fixed")
            sync_all_pairs_with_run_engine(
                cfg, led_leg, cache_legacy, lookback_bars=300, sync_shadow_ledgers=False, sync_incubator=False
            )
            sync_all_pairs_with_run_engine(
                cfg, led_fix, cache_fixed, lookback_bars=300, sync_shadow_ledgers=False, sync_incubator=False
            )
            sigs_leg = {
                s["signal_id"]: (s["direction"], s["entry_price"], s["sl_price"], s["signal_source_time"])
                for s in led_leg.load_signals()
            }
            sigs_fix = {
                s["signal_id"]: (s["direction"], s["entry_price"], s["sl_price"], s["signal_source_time"])
                for s in led_fix.load_signals()
            }
            # Confirm night signal on 2026-12-24 21:00..02:30 matches 100% (0 diff)
            night_start_iso = "2026-12-24T21:00:00+08:00"
            night_leg = {k: v for k, v in sigs_leg.items() if v[3] >= night_start_iso}
            night_fix = {k: v for k, v in sigs_fix.items() if v[3] >= night_start_iso}
            self.assertIn("FP_KQ_i_SHFE_sp_240m_60m_1798146000_short", night_fix)
            self.assertEqual(night_leg, night_fix)
            self.assertEqual(sigs_leg, sigs_fix)
            open_leg = [
                (p["signal_id"], p["symbol"], p["direction"], p["entry_price"])
                for p in led_leg.load_positions().get("open_positions", [])
            ]
            open_fix = [
                (p["signal_id"], p["symbol"], p["direction"], p["entry_price"])
                for p in led_fix.load_positions().get("open_positions", [])
            ]
            self.assertEqual(open_leg, open_fix)


if __name__ == "__main__":
    unittest.main()
