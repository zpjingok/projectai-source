"""Stage C1 offline verification suite for TianQin atomic collector & 6-TF session_bars pipeline.

Strictly offline (zero live TianQin network requests, zero writes to real market-data/tq-pro-archive/).
Covers:
  - C1-G1: Atomic native TF shrinkage (`1d/5m/3m/1m`), 6-TF `session_bars_core` (`10m..240m`),
           11-column Parquet Schema (`datetime[ns]`, `open_ts/close_ts[s]`, `bar_minutes[int32]`),
           and 0-diff alignment against `canonical_session_aggregator.py`.
  - C1-G2: Incremental >=2-trading-day rollback re-aggregation (mid-night 23:00 cut & next-day 15:00 cut)
           producing 100% bit-exact parity with full-history one-shot aggregation across all 6 TFs
           (for both 1m and 5m sub-bar streams) plus >=2020-01-01 hard rollback clamp.
  - C1-G3: CZCE 3-digit 10-year wraparound double defense (`CZCE.OI701` mixed 2016+2026 with 3287d gap):
           Defense A (`strip_cross_decade_backfill` + `CrossDecadeMergeError` rejection) and
           Defense B (`CZCE_OI701__2026` routing without touching `CZCE_OI701__2016` or unsuffixed dir).
  - C1-G4: `SKIP_FROZEN` single-contract hard lock (`__2016..__2019`, `_done.json win_end<2020`,
           `max(datetime)<2020`) and continuous-table `<2020` prefix conservation hard lock.
"""
from __future__ import annotations

import hashlib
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
import pyarrow as pa
import pyarrow.parquet as pq

TIANQIN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TIANQIN_DIR.parent.parent
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import live_collector
import pro_build_session_bars
import pro_daily_sync
import pro_p1_collect
import pro_p2_collect
import pro_p3_collect
from session_bars_core import (
    ATOMIC_FUTURES_NATIVE_TFS,
    ATOMIC_FUTURES_TF_NAMES,
    PRE20_CLAMP_BJ_NAIVE_DT,
    PRE20_CUTOFF_UTC_NS,
    PRE20_CUTOFF_UTC_SEC,
    SESSION_BAR_COLS,
    SESSION_BAR_MINUTES,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    CrossDecadeMergeError,
    FrozenArchiveError,
    Pre20PrefixViolationError,
    aggregate_df_to_session_bars,
    assert_no_cross_decade_merge,
    assert_pre20_prefix_conserved,
    compute_incremental_session_rollback_cut_sec,
    incremental_update_session_bars,
    is_frozen_pre20_contract_dir,
    resolve_contract_storage_dir,
    strip_cross_decade_backfill,
    write_parquet_guarded,
)
from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (
    aggregate_5m_to_canonical_session_bars,
)

SH = ZoneInfo("Asia/Shanghai")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bj_ns(year: int, month: int, day: int, hour: int, minute: int) -> int:
    dt = datetime(year, month, day, hour, minute, 0, tzinfo=SH)
    return int(dt.timestamp()) * 1_000_000_000


def _make_commodity_1m_day(
    day_date: datetime,
    *,
    include_night: bool = True,
    include_day: bool = True,
    base_price: float = 10000.0,
    seed_offset: int = 0,
) -> pd.DataFrame:
    """Synthesize a realistic Chinese commodity 1m trading day:
      night: (day_date - 1) 21:00..22:59 (120 bars)
      morning 1: day_date 09:00..10:14 (75 bars)
      morning 2: day_date 10:30..11:29 (60 bars)
      afternoon: day_date 13:30..14:59 (90 bars)
      Total full day = 345 1m bars = 69 5m bars.
    """
    timestamps_ns: list[int] = []
    if include_night:
        prev_day = day_date - timedelta(days=1)
        t0 = datetime(prev_day.year, prev_day.month, prev_day.day, 21, 0, tzinfo=SH)
        for i in range(120):
            timestamps_ns.append(int((t0 + timedelta(minutes=i)).timestamp()) * 1_000_000_000)
    if include_day:
        for h0, m0, cnt in ((9, 0, 75), (10, 30, 60), (13, 30, 90)):
            t0 = datetime(day_date.year, day_date.month, day_date.day, h0, m0, tzinfo=SH)
            for i in range(cnt):
                timestamps_ns.append(int((t0 + timedelta(minutes=i)).timestamp()) * 1_000_000_000)

    n = len(timestamps_ns)
    idx = np.arange(n, dtype=np.float64) + seed_offset
    # Non-flat distinct OHLC per bar so carry-flat suppression never fires
    opens = base_price + np.round(np.sin(idx * 0.13) * 20.0 + idx * 0.15, 2)
    closes = opens + np.round(np.cos(idx * 0.27) * 4.0 + 0.5, 2)
    highs = np.maximum(opens, closes) + 3.0 + (idx % 5)
    lows = np.minimum(opens, closes) - 2.5 - (idx % 3)
    vols = 100.0 + (idx % 17) * 5.0
    oi = 50000.0 + idx * 2.0
    return pd.DataFrame({
        "datetime": np.array(timestamps_ns, dtype=np.int64),
        "open": opens.astype(np.float64),
        "high": highs.astype(np.float64),
        "low": lows.astype(np.float64),
        "close": closes.astype(np.float64),
        "volume": vols.astype(np.float64),
        "open_oi": oi.astype(np.float64),
        "close_oi": (oi + 1.0).astype(np.float64),
    })


def _make_cffex_1m_day(
    day_date: datetime,
    *,
    is_bond: bool = False,
    base_price: float = 4000.0,
) -> pd.DataFrame:
    """Synthesize CFFEX equity (09:30..11:30, 13:00..15:00) or bond (09:15..11:30, 13:00..15:15) 1m day."""
    segments = ((9, 15, 135), (13, 0, 135)) if is_bond else ((9, 30, 120), (13, 0, 120))
    ts_ns: list[int] = []
    for h0, m0, cnt in segments:
        t0 = datetime(day_date.year, day_date.month, day_date.day, h0, m0, tzinfo=SH)
        for i in range(cnt):
            ts_ns.append(int((t0 + timedelta(minutes=i)).timestamp()) * 1_000_000_000)
    n = len(ts_ns)
    idx = np.arange(n, dtype=np.float64)
    opens = base_price + np.round(idx * 0.2 + np.sin(idx * 0.19) * 8.0, 2)
    closes = opens + np.round(np.cos(idx * 0.31) * 2.0 + 0.4, 2)
    return pd.DataFrame({
        "datetime": np.array(ts_ns, dtype=np.int64),
        "open": opens,
        "high": np.maximum(opens, closes) + 2.0,
        "low": np.minimum(opens, closes) - 2.0,
        "close": closes,
        "volume": 200.0 + (idx % 11) * 3.0,
        "open_oi": 20000.0 + idx,
        "close_oi": 20001.0 + idx,
    })


def _rollup_1m_to_5m(df_1m: pd.DataFrame) -> pd.DataFrame:
    """Exact 1m -> 5m atomic rollup within trading days."""
    sb5 = aggregate_df_to_session_bars(df_1m, 5, sub_minutes=1)
    return sb5[["datetime", "open", "high", "low", "close", "volume", "open_oi", "close_oi"]].copy()


class StageC1GateTests(unittest.TestCase):
    """C1-G1 .. C1-G4 offline verification gates."""

    # ------------------------------------------------------------------
    # C1-G1: Atomic TFs + 6-TF session_bars + Schema + Canonical Parity
    # ------------------------------------------------------------------
    def test_c1_g1_atomic_tfs_and_canonical_six_tf_parity(self) -> None:
        forbidden_wallclock = {"10m", "15m", "30m", "60m", "120m", "240m"}

        # 1. Verify all 5 collector scripts restrict native downloads to irreducible atomic TFs
        self.assertEqual(ATOMIC_FUTURES_TF_NAMES, ("1d", "5m", "3m", "1m"))
        self.assertEqual([tf for tf, _ in pro_daily_sync.INDEX_NATIVE_TFS], ["1d", "5m", "3m", "1m"])
        self.assertEqual([tf for tf, _ in pro_daily_sync.CONTRACT_NATIVE_TFS], ["1d", "5m", "3m", "1m"])
        self.assertEqual([tf for tf, _ in pro_daily_sync.MAIN_CONT_NATIVE_TFS], ["1d", "5m"])
        self.assertEqual([tf for tf, _ in pro_daily_sync.SPOT_NATIVE_TFS], ["1d", "5m", "1m"])

        p1_tfs = {tf for tf, _ in pro_p1_collect.TIMEFRAMES}
        self.assertEqual(p1_tfs, {"1d", "week", "5m", "3m"})
        self.assertTrue(p1_tfs.isdisjoint(forbidden_wallclock))

        p2_cont_tfs = {tf for tf, _ in pro_p2_collect.CONT_M_TFS}
        p2_contract_tfs = [tf for tf, _ in pro_p2_collect.CONTRACT_TFS]
        self.assertEqual(p2_cont_tfs, {"1d", "5m"})
        self.assertEqual(p2_contract_tfs, ["1d", "5m", "3m", "1m"])
        self.assertTrue(set(p2_contract_tfs).isdisjoint(forbidden_wallclock))

        p3_tfs = {tf for tf, _ in pro_p3_collect.TIMEFRAMES_MID_HIGH}
        self.assertEqual(p3_tfs, {"1d", "week", "5m"})
        self.assertTrue(p3_tfs.isdisjoint(forbidden_wallclock))

        self.assertEqual(live_collector.LIVE_NATIVE_ATOMIC_TFS, ("1d", "5m", "3m", "1m"))
        _, sub_default, synth_default = live_collector.plan_live_timeframes(None)
        self.assertEqual(set(sub_default), {"1m", "3m", "5m", "1d"})
        self.assertTrue(set(sub_default).isdisjoint(forbidden_wallclock))
        self.assertEqual(tuple(synth_default), ("10m", "15m", "30m", "60m", "120m", "240m"))

        _, sub_enforced, synth_enforced = live_collector.plan_live_timeframes(
            ["15m", "30m", "120m"], enforce_atomic_for_session=True
        )
        self.assertEqual(sub_enforced, ["1m"])
        self.assertEqual(synth_enforced, ["15m", "30m", "120m"])

        # 2. Verify session_bars_core covers all 6 intraday TFs & matches canonical_session_aggregator 100%
        self.assertEqual(SESSION_BAR_MINUTES, (10, 15, 30, 60, 120, 240))
        self.assertEqual(SESSION_BAR_TFS, ("10m", "15m", "30m", "60m", "120m", "240m"))

        # Test commodity (night + 10:15 break + lunch) AND CFFEX equity & bond schedules
        days_2019 = [datetime(2019, 12, d) for d in (10, 11, 12)]
        comm_1m = pd.concat(
            [_make_commodity_1m_day(d, seed_offset=i * 500) for i, d in enumerate(days_2019)],
            ignore_index=True,
        )
        cffex_if_1m = pd.concat([_make_cffex_1m_day(d, is_bond=False) for d in days_2019], ignore_index=True)
        cffex_t_1m = pd.concat([_make_cffex_1m_day(d, is_bond=True) for d in days_2019], ignore_index=True)

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            for label, df_1m in (("SHFE.ru", comm_1m), ("CFFEX.IF", cffex_if_1m), ("CFFEX.T", cffex_t_1m)):
                df_5m = _rollup_1m_to_5m(df_1m)
                open_ts_sh = (df_5m["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
                close_ts_sh = open_ts_sh + 300
                cids = [f"{label}2005"] * len(df_5m)

                for m in SESSION_BAR_MINUTES:
                    tf = f"{m}m"
                    sb_from_1m = aggregate_df_to_session_bars(df_1m, m, sub_minutes=1)
                    sb_from_5m = aggregate_df_to_session_bars(df_5m, m, sub_minutes=5)

                    # 1m->TF and 5m->TF MUST match bit-for-bit on all 11 columns
                    pd.testing.assert_frame_equal(sb_from_1m, sb_from_5m, check_exact=True, check_dtype=True)

                    # Verify persisted 11-column Parquet Arrow schema exact types & timestamp units
                    pq_path = tmp_root / label.replace(".", "_") / f"{tf}.parquet"
                    write_parquet_guarded(sb_from_1m, pq_path, enforce_pre20_prefix=False)
                    schema = pq.read_schema(pq_path)
                    expected_fields = [
                        ("datetime", pa.int64()),
                        ("open_ts", pa.int64()),
                        ("close_ts", pa.int64()),
                        ("bar_minutes", pa.int32()),
                        ("open", pa.float64()),
                        ("high", pa.float64()),
                        ("low", pa.float64()),
                        ("close", pa.float64()),
                        ("volume", pa.float64()),
                        ("open_oi", pa.float64()),
                        ("close_oi", pa.float64()),
                    ]
                    self.assertEqual([(f.name, f.type) for f in schema], expected_fields)
                    # datetime is UTC ns (19 digits), open_ts/close_ts are UTC seconds (10 digits)
                    self.assertGreater(int(sb_from_1m["datetime"].iloc[0]), 10**18)
                    self.assertLess(int(sb_from_1m["open_ts"].iloc[0]), 10**11)
                    self.assertLess(int(sb_from_1m["close_ts"].iloc[0]), 10**11)
                    self.assertEqual(int(sb_from_1m["datetime"].iloc[0]), int(sb_from_1m["open_ts"].iloc[0]) * 1_000_000_000)

                    # Compare 0-diff against V2.3 canonical_session_aggregator
                    canon = aggregate_5m_to_canonical_session_bars(
                        symbol=label,
                        target_timeframe=tf,
                        open_ts=open_ts_sh,
                        close_ts=close_ts_sh,
                        contract_id=cids,
                        open_prices=df_5m["open"].to_numpy(),
                        high_prices=df_5m["high"].to_numpy(),
                        low_prices=df_5m["low"].to_numpy(),
                        close_prices=df_5m["close"].to_numpy(),
                        cutoff_ts=PRE20_CUTOFF_UTC_SEC + SHANGHAI_UTC_OFFSET_SEC,
                    )
                    self.assertEqual(len(sb_from_1m), canon.n_bars, f"{label} {tf} row count mismatch")
                    np.testing.assert_array_equal(
                        sb_from_1m["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC,
                        canon.open_ts,
                    )
                    np.testing.assert_array_equal(
                        sb_from_1m["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC,
                        canon.close_ts,
                    )
                    np.testing.assert_array_equal(
                        sb_from_1m["bar_minutes"].to_numpy(dtype=np.int32),
                        canon.bar_minutes,
                    )
                    np.testing.assert_allclose(sb_from_1m["open"].to_numpy(), canon.open_int / 10000.0, atol=1e-9)
                    np.testing.assert_allclose(sb_from_1m["high"].to_numpy(), canon.high_int / 10000.0, atol=1e-9)
                    np.testing.assert_allclose(sb_from_1m["low"].to_numpy(), canon.low_int / 10000.0, atol=1e-9)
                    np.testing.assert_allclose(sb_from_1m["close"].to_numpy(), canon.close_int / 10000.0, atol=1e-9)

    # ------------------------------------------------------------------
    # C1-G2: >=2-trading-day rollback incremental re-aggregation == full
    # ------------------------------------------------------------------
    def test_c1_g2_incremental_two_day_rollback_exact_parity(self) -> None:
        # 6 consecutive trading days in Dec 2026: Mon..Fri + next Mon
        day_dates = [
            datetime(2026, 12, 7),
            datetime(2026, 12, 8),
            datetime(2026, 12, 9),
            datetime(2026, 12, 10),
            datetime(2026, 12, 11),
            datetime(2026, 12, 14),
        ]
        # Build per-day 1m chunks; Day 5 (Dec 11) split into night (21:00..23:00) and day (09:00..15:00)
        d1_4 = pd.concat(
            [_make_commodity_1m_day(day_dates[i], seed_offset=i * 400) for i in range(4)],
            ignore_index=True,
        )
        d5_night = _make_commodity_1m_day(day_dates[4], include_night=True, include_day=False, seed_offset=4 * 400)
        d5_day = _make_commodity_1m_day(day_dates[4], include_night=False, include_day=True, seed_offset=4 * 400 + 120)
        d6_full = _make_commodity_1m_day(day_dates[5], seed_offset=5 * 400)

        # Cumulative feeds at each cut:
        # Cut 1: D1..D4 15:00
        # Cut 2: D1..D5 23:00 (mid-trading-day cut across 120m/240m night-to-day!)
        # Cut 3: D1..D5 15:00 (Day 5 complete)
        # Cut 4: D1..D6 15:00 (Day 6 complete)
        batches_1m = [
            d1_4,
            pd.concat([d1_4, d5_night], ignore_index=True),
            pd.concat([d1_4, d5_night, d5_day], ignore_index=True),
            pd.concat([d1_4, d5_night, d5_day, d6_full], ignore_index=True),
        ]
        full_1m = batches_1m[-1]
        batches_5m = [_rollup_1m_to_5m(b) for b in batches_1m]
        full_5m = batches_5m[-1]

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            for label, sub_min, batches, full_sub in (
                ("from_1m", 1, batches_1m, full_1m),
                ("from_5m", 5, batches_5m, full_5m),
            ):
                out_dir = tmp_root / label
                # Step 1: initial build at Cut 1
                pro_daily_sync._rebuild_session_bars_from_df(batches[0], out_dir, sub_minutes=sub_min)

                # Step 2: Cut 2 (Day 5 night 23:00)
                # Verify rollback cut lands on Day 2 (2026-12-08) night open = 2026-12-07 21:00+08:00
                sb240_cut1 = pd.read_parquet(out_dir / "240m.parquet")
                sub_sec_cut2 = batches[1]["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000
                cut_sec = compute_incremental_session_rollback_cut_sec(
                    sb240_cut1, sub_sec_cut2, rollback_trading_days=2
                )
                cut_bj = datetime.fromtimestamp(cut_sec, tz=SH)
                self.assertEqual((cut_bj.hour, cut_bj.minute), (21, 0), f"rollback did not land on 21:00: {cut_bj}")
                self.assertEqual(cut_bj.strftime("%Y-%m-%d %H:%M"), "2026-12-07 21:00")

                pro_daily_sync._rebuild_session_bars_from_df(batches[1], out_dir, sub_minutes=sub_min)
                # Verify Cut 2 partial day also matches full aggregation up to Cut 2
                for m in SESSION_BAR_MINUTES:
                    inc_c2 = pd.read_parquet(out_dir / f"{m}m.parquet")
                    ref_c2 = aggregate_df_to_session_bars(batches[1], m, sub_minutes=sub_min)
                    pd.testing.assert_frame_equal(inc_c2, ref_c2, check_exact=True, check_dtype=True)

                # Step 3 (Cut 3: Day 5 15:00) & Step 4 (Cut 4: Day 6 15:00)
                pro_daily_sync._rebuild_session_bars_from_df(batches[2], out_dir, sub_minutes=sub_min)
                pro_daily_sync._rebuild_session_bars_from_df(batches[3], out_dir, sub_minutes=sub_min)

                for m in SESSION_BAR_MINUTES:
                    inc_final = pd.read_parquet(out_dir / f"{m}m.parquet")
                    ref_final = aggregate_df_to_session_bars(full_sub, m, sub_minutes=sub_min)
                    pd.testing.assert_frame_equal(
                        inc_final, ref_final, check_exact=True, check_dtype=True
                    )

        # Verify rollback cut hard-clamp >= 2020-01-01 across the 2019->2020 year boundary
        # 2019-12-30, 2019-12-31 (no NYE night), 2020-01-02 (day only), 2020-01-03 (with night)
        cross_days = [
            _make_commodity_1m_day(datetime(2019, 12, 30), include_night=True, include_day=True, seed_offset=0),
            _make_commodity_1m_day(datetime(2019, 12, 31), include_night=True, include_day=True, seed_offset=400),
            _make_commodity_1m_day(datetime(2020, 1, 2), include_night=False, include_day=True, seed_offset=800),
            _make_commodity_1m_day(datetime(2020, 1, 3), include_night=True, include_day=True, seed_offset=1200),
        ]
        df_pre_plus_jan2 = pd.concat(cross_days[:3], ignore_index=True)
        df_all_cross = pd.concat(cross_days, ignore_index=True)
        existing_sb = aggregate_df_to_session_bars(df_pre_plus_jan2, 60, sub_minutes=1)
        cut_cross = compute_incremental_session_rollback_cut_sec(
            existing_sb,
            df_all_cross["datetime"].to_numpy(dtype=np.int64) // 1_000_000_000,
            rollback_trading_days=2,
            min_rollback_utc_sec=PRE20_CUTOFF_UTC_SEC,
        )
        self.assertIsNotNone(cut_cross)
        self.assertGreaterEqual(cut_cross, PRE20_CUTOFF_UTC_SEC)
        inc_cross = incremental_update_session_bars(
            existing_sb, df_all_cross, 60, sub_minutes=1, rollback_trading_days=2
        )
        ref_cross = aggregate_df_to_session_bars(df_all_cross, 60, sub_minutes=1)
        pd.testing.assert_frame_equal(inc_cross, ref_cross, check_exact=True, check_dtype=True)

    # ------------------------------------------------------------------
    # C1-G3: CZCE 3-digit 10-year backfill stripping + __YYYY routing
    # ------------------------------------------------------------------
    def test_c1_g3_czce_cross_decade_double_defense(self) -> None:
        # Build synthetic 2016 + 2026 mixed CZCE.OI701 (gap ~3287 days > 365 days)
        df_2016_1m = _make_commodity_1m_day(datetime(2016, 12, 9), base_price=7200.0, seed_offset=0)
        df_2026_1m = pd.concat(
            [
                _make_commodity_1m_day(datetime(2026, 12, 8), base_price=9100.0, seed_offset=100),
                _make_commodity_1m_day(datetime(2026, 12, 9), base_price=9150.0, seed_offset=500),
            ],
            ignore_index=True,
        )
        mixed_1m = pd.concat([df_2016_1m, df_2026_1m], ignore_index=True)

        # Defense A-1: strip_cross_decade_backfill on DataFrame keeps 100% of 2026, strips 100% of 2016
        cleaned_1m = strip_cross_decade_backfill(mixed_1m, max_gap_days=365)
        pd.testing.assert_frame_equal(cleaned_1m, df_2026_1m, check_exact=True, check_dtype=True)

        # Defense A-2: strip_cross_decade_backfill on live_collector bar dict list
        mixed_live_bars = []
        for row in mixed_1m.itertuples(index=False):
            u_sec = int(row.datetime) // 1_000_000_000
            mixed_live_bars.append({
                "time": u_sec + SHANGHAI_UTC_OFFSET_SEC,
                "timestamp_ns": str(int(row.datetime)),
                "open": float(row.open),
                "high": float(row.high),
                "low": float(row.low),
                "close": float(row.close),
                "volume": float(row.volume),
                "open_interest": float(row.close_oi),
                "is_complete": True,
                "source_time": datetime.fromtimestamp(u_sec, tz=SH).isoformat(timespec="seconds"),
            })
        cleaned_live_bars = strip_cross_decade_backfill(mixed_live_bars, max_gap_days=365)
        self.assertEqual(len(cleaned_live_bars), len(df_2026_1m))
        self.assertTrue(all(b["source_time"].startswith("2026-") for b in cleaned_live_bars))

        # Defense A-3: Direct merge of 2016 existing + 2026 delta MUST raise CrossDecadeMergeError
        with self.assertRaises(CrossDecadeMergeError):
            assert_no_cross_decade_merge(df_2016_1m, df_2026_1m, max_gap_days=365, target_label="CZCE_OI701/1m")

        # Defense B + End-to-End Dry Run in isolated temp archive
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw_contracts = root / "raw_tq" / "futures_contracts"
            sb_contracts = root / "session_bars" / "futures_contracts"
            live_bars_dir = root / "live_state" / "bars"

            # Seed existing frozen historical generation CZCE_OI701__2016
            dir_2016 = raw_contracts / "CZCE_OI" / "CZCE_OI701__2016"
            dir_2016.mkdir(parents=True)
            df_2016_1m.to_parquet(dir_2016 / "1m.parquet", index=False, compression="zstd")
            (dir_2016 / "_done.json").write_text(
                json.dumps({"contract": "CZCE.OI701", "win_start": "2016-04-14", "win_end": "2016-12-10"}),
                encoding="utf-8",
            )
            sha_2016_before = _sha256_file(dir_2016 / "1m.parquet")
            sha_done_before = _sha256_file(dir_2016 / "_done.json")

            # Verify resolve_contract_storage_dir routes to CZCE_OI701__2026 (NOT unsuffixed, NOT __2016)
            prod, dname, full_p = resolve_contract_storage_dir(
                raw_contracts, "CZCE.OI701", df_hint=mixed_1m, reference_dt=datetime(2026, 12, 9, 20, 0, tzinfo=SH)
            )
            self.assertEqual((prod, dname), ("CZCE_OI", "CZCE_OI701__2026"))
            self.assertEqual(full_p, raw_contracts / "CZCE_OI" / "CZCE_OI701__2026")

            # Seed mixed 2016+2026 live JSON for CZCE.OI701 and run pro_daily_sync._sync_from_live_state
            live_oi = live_bars_dir / "CZCE.OI701"
            live_oi.mkdir(parents=True)
            (live_oi / "1m.json").write_text(json.dumps({"bars": mixed_live_bars}), encoding="utf-8")
            df_5m_mixed = pd.concat([_rollup_1m_to_5m(df_2016_1m), _rollup_1m_to_5m(df_2026_1m)], ignore_index=True)
            live_5m_bars = [
                {
                    "time": int(r.datetime) // 1_000_000_000 + SHANGHAI_UTC_OFFSET_SEC,
                    "timestamp_ns": str(int(r.datetime)),
                    "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close),
                    "volume": float(r.volume), "open_interest": float(r.close_oi), "is_complete": True,
                }
                for r in df_5m_mixed.itertuples(index=False)
            ]
            (live_oi / "5m.json").write_text(json.dumps({"bars": live_5m_bars}), encoding="utf-8")
            live_1d_bars = [
                {
                    "time": _bj_ns(2016, 12, 9, 0, 0) // 1_000_000_000 + SHANGHAI_UTC_OFFSET_SEC,
                    "timestamp_ns": str(_bj_ns(2016, 12, 9, 0, 0)),
                    "open": 7200.0, "high": 7250.0, "low": 7180.0, "close": 7210.0,
                    "volume": 1000.0, "open_interest": 50000.0, "is_complete": True,
                },
                {
                    "time": _bj_ns(2026, 12, 9, 0, 0) // 1_000_000_000 + SHANGHAI_UTC_OFFSET_SEC,
                    "timestamp_ns": str(_bj_ns(2026, 12, 9, 0, 0)),
                    "open": 9100.0, "high": 9200.0, "low": 9080.0, "close": 9160.0,
                    "volume": 2000.0, "open_interest": 60000.0, "is_complete": True,
                },
            ]
            (live_oi / "1d.json").write_text(json.dumps({"bars": live_1d_bars}), encoding="utf-8")

            with patch.object(pro_daily_sync, "ARCHIVE_DIR", root), \
                 patch.object(pro_daily_sync, "RAW_INDEX_DIR", root / "raw_tq" / "futures_index"), \
                 patch.object(pro_daily_sync, "RAW_CONTRACTS_DIR", raw_contracts), \
                 patch.object(pro_daily_sync, "RAW_SPOT_DIR", root / "raw_tq" / "spot_indices"), \
                 patch.object(pro_daily_sync, "SESSION_INDEX_DIR", root / "session_bars" / "futures_index"), \
                 patch.object(pro_daily_sync, "SESSION_CONTRACTS_DIR", sb_contracts), \
                 patch.object(pro_daily_sync, "LIVE_STATE_BARS_DIR", live_bars_dir), \
                 patch.object(pro_daily_sync, "_check_disk_guard", return_value=100 * 1024**3):
                summary = pro_daily_sync._sync_from_live_state(
                    index_symbols=[],
                    explicit_contracts={"CZCE.OI701"},
                    now_bj=datetime(2026, 12, 9, 20, 10, tzinfo=SH),
                )

            # Check routed path, zero unsuffixed pollution, zero 2016 leak, all 6 session_bars written
            self.assertEqual(summary["futures_contracts"]["CZCE.OI701"]["dir"], "CZCE_OI701__2026")
            self.assertFalse((raw_contracts / "CZCE_OI" / "CZCE_OI701").exists())
            self.assertFalse((sb_contracts / "CZCE_OI" / "CZCE_OI701").exists())

            dir_2026 = raw_contracts / "CZCE_OI" / "CZCE_OI701__2026"
            sb_2026 = sb_contracts / "CZCE_OI" / "CZCE_OI701__2026"
            self.assertTrue(dir_2026.is_dir())
            # No >=10m wall-clock parquets written to raw_tq
            for wall_tf in ("10m", "15m", "30m", "60m", "120m", "240m"):
                self.assertFalse((dir_2026 / f"{wall_tf}.parquet").exists())
            # Pure 2026 rows in raw_tq 1m, 5m, 1d
            for tf in ("1m", "5m", "1d"):
                out_df = pd.read_parquet(dir_2026 / f"{tf}.parquet")
                min_y = datetime.fromtimestamp(int(out_df["datetime"].min()) / 1e9, tz=SH).year
                self.assertEqual(min_y, 2026, f"2016 backfill leaked into {tf}.parquet!")
            # All 6 session_bars written under CZCE_OI701__2026
            self.assertEqual(
                set(summary["futures_contracts"]["CZCE.OI701"]["session_bars_rows"].keys()),
                {"10m", "15m", "30m", "60m", "120m", "240m"},
            )
            for tf in SESSION_BAR_TFS:
                self.assertTrue((sb_2026 / f"{tf}.parquet").is_file())

            # Frozen CZCE_OI701__2016 untouched byte-for-byte
            self.assertEqual(_sha256_file(dir_2016 / "1m.parquet"), sha_2016_before)
            self.assertEqual(_sha256_file(dir_2016 / "_done.json"), sha_done_before)

            # Also verify live_collector strips 2016 backfill on CZCE.OI701 and only subscribes atomic TFs
            subscribed_calls: list[tuple[str, int]] = []
            mixed_1m_for_live = mixed_1m.copy()
            mixed_1m_for_live["id"] = np.arange(1, len(mixed_1m_for_live) + 1)
            mixed_1m_for_live["open_interest"] = mixed_1m_for_live["close_oi"]

            class FakeLiveApi:
                def __init__(self, *a, **k): pass
                def get_quote(self, symbol):
                    return {"trading_time": {"day": [["09:00:00", "11:30:00"], ["13:30:00", "15:00:00"]], "night": [["21:00:00", "23:00:00"]]}}
                def get_kline_serial(self, symbol, dur, data_length=8000):
                    subscribed_calls.append((symbol, dur))
                    if dur == 60:
                        return mixed_1m_for_live
                    return mixed_1m_for_live.iloc[-10:].copy()
                def is_serial_ready(self, sr): return True
                def close(self): pass

            fake_sdk = SimpleNamespace(TqApi=FakeLiveApi, TqAuth=lambda *a: None, TqSim=lambda: None)
            live_out_dir = root / "live_collector_out"
            prev_tq = sys.modules.get("tqsdk")
            sys.modules["tqsdk"] = fake_sdk
            try:
                with patch("live_collector.resolve_tq_creds", return_value=("u", "p")), \
                     patch("live_collector.load_enabled_scope", return_value=[{"symbol": "CZCE.OI701", "name": "OI701"}]), \
                     patch("live_collector._calendar", side_effect=RuntimeError("offline")), \
                     patch("live_collector.signal.signal"):
                    live_collector.run_live_collector(state_dir=live_out_dir, archive_dir=None, timeframes=None, once=True)
            finally:
                if prev_tq is None:
                    sys.modules.pop("tqsdk", None)
                else:
                    sys.modules["tqsdk"] = prev_tq

            # Subscribed durations MUST ONLY be atomic (60, 180, 300, 86400) — ZERO 600/900/1800/3600/7200/14400
            self.assertEqual({dur for _, dur in subscribed_calls}, {60, 180, 300, 86400})
            live_1m_saved = json.loads((live_out_dir / "bars" / "CZCE.OI701" / "1m.json").read_text(encoding="utf-8"))
            self.assertEqual(len(live_1m_saved["bars"]), len(df_2026_1m))
            self.assertTrue(all(b["source_time"].startswith("2026-") for b in live_1m_saved["bars"]))
            # All 6 session_bars JSONs (including 15m!) were synthesized from 1m
            for stf in ("10m", "15m", "30m", "60m", "120m", "240m"):
                sb_json = live_out_dir / "bars" / "CZCE.OI701" / f"{stf}.json"
                self.assertTrue(sb_json.is_file(), f"live_collector did not synthesize {stf}.json")
                payload = json.loads(sb_json.read_text(encoding="utf-8"))
                self.assertEqual(payload["aggregation_policy"], "tq_pro_session_bars_from_1m")
                self.assertTrue(all(b["source_time"].startswith("2026-") for b in payload["bars"]))

    # ------------------------------------------------------------------
    # C1-G4: SKIP_FROZEN single-contract lock & <2020 prefix conservation
    # ------------------------------------------------------------------
    def test_c1_g4_skip_frozen_and_pre20_prefix_conservation_locks(self) -> None:
        df_2019_5m = _rollup_1m_to_5m(
            pd.concat(
                [
                    _make_commodity_1m_day(datetime(2019, 12, 30), seed_offset=0),
                    _make_commodity_1m_day(datetime(2019, 12, 31), seed_offset=400),
                ],
                ignore_index=True,
            )
        )
        df_2020_5m = _rollup_1m_to_5m(
            _make_commodity_1m_day(datetime(2020, 1, 2), include_night=False, include_day=True, seed_offset=800)
        )
        df_2020_jan3_5m = _rollup_1m_to_5m(
            _make_commodity_1m_day(datetime(2020, 1, 3), include_night=True, include_day=True, seed_offset=1200)
        )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw_contracts = root / "raw_tq" / "futures_contracts"

            # 1. All 3 SKIP_FROZEN triggers on single-contract dirs
            # Trigger (a): suffix __2016..__2019
            d_suf = raw_contracts / "CZCE_OI" / "CZCE_OI701__2016"
            d_suf.mkdir(parents=True)
            frozen, reason = is_frozen_pre20_contract_dir(d_suf)
            self.assertTrue(frozen)
            self.assertIn("2016", reason)
            with self.assertRaises(FrozenArchiveError):
                write_parquet_guarded(df_2020_5m, d_suf / "5m.parquet", is_contract_dir=True)

            # Trigger (b): _done.json win_end < 2020-01-01
            d_done = raw_contracts / "SHFE_ru" / "SHFE_ru1909"
            d_done.mkdir(parents=True)
            (d_done / "_done.json").write_text(json.dumps({"win_end": "2019-09-15"}), encoding="utf-8")
            frozen, reason = is_frozen_pre20_contract_dir(d_done)
            self.assertTrue(frozen)
            self.assertIn("done_json", reason)
            with self.assertRaises(FrozenArchiveError):
                write_parquet_guarded(df_2020_5m, d_done / "5m.parquet", is_contract_dir=True)

            # Trigger (c): existing Parquet max(datetime) < 1577836800 * 10**9 (no suffix, no _done.json)
            d_pq = raw_contracts / "SHFE_ru" / "SHFE_ru1905"
            d_pq.mkdir(parents=True)
            pq_1905 = d_pq / "5m.parquet"
            df_2019_5m.to_parquet(pq_1905, index=False, compression="zstd")
            sha_1905 = _sha256_file(pq_1905)
            frozen, reason = is_frozen_pre20_contract_dir(d_pq)
            self.assertTrue(frozen)
            self.assertIn("parquet_max_lt_2020", reason)
            with self.assertRaises(FrozenArchiveError):
                pro_daily_sync._sync_parquet_incremental(
                    api=None,
                    symbol="SHFE.ru1905",
                    tf_name="5m",
                    dur_sec=300,
                    target_path=pq_1905,
                    end_dt=datetime(2026, 12, 10),
                    cols=pro_daily_sync.FUTURES_COLS,
                    is_contract=True,
                )
            self.assertEqual(_sha256_file(pq_1905), sha_1905)

            # Trigger (d): _sync_from_live_state gracefully records SKIP_FROZEN without modifying SHFE_ru1905
            live_dir = root / "live" / "bars"
            (live_dir / "SHFE.ru1905").mkdir(parents=True)
            (live_dir / "SHFE.ru1905" / "5m.json").write_text(
                json.dumps({"bars": [{"time": 1577926800 + SHANGHAI_UTC_OFFSET_SEC, "timestamp_ns": str(1577926800 * 10**9), "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0, "open_interest": 1.0, "is_complete": True}]}),
                encoding="utf-8",
            )
            with patch.object(pro_daily_sync, "ARCHIVE_DIR", root), \
                 patch.object(pro_daily_sync, "RAW_INDEX_DIR", root / "raw_tq" / "futures_index"), \
                 patch.object(pro_daily_sync, "RAW_CONTRACTS_DIR", raw_contracts), \
                 patch.object(pro_daily_sync, "RAW_SPOT_DIR", root / "raw_tq" / "spot_indices"), \
                 patch.object(pro_daily_sync, "SESSION_INDEX_DIR", root / "session_bars" / "futures_index"), \
                 patch.object(pro_daily_sync, "SESSION_CONTRACTS_DIR", root / "session_bars" / "futures_contracts"), \
                 patch.object(pro_daily_sync, "LIVE_STATE_BARS_DIR", live_dir), \
                 patch.object(pro_daily_sync, "_check_disk_guard", return_value=100 * 1024**3):
                summ = pro_daily_sync._sync_from_live_state([], {"SHFE.ru1905"}, datetime(2026, 12, 10, 16, 0, tzinfo=SH))
            self.assertEqual(summ["futures_contracts"]["SHFE.ru1905"]["status"], "SKIP_FROZEN")
            self.assertEqual(_sha256_file(pq_1905), sha_1905)

            # 2. Continuous series: overlap start_dt clamp >= 2020-01-01 + <2020 prefix conservation lock
            idx_pq = root / "raw_tq" / "futures_index" / "SHFE_ru" / "5m.parquet"
            idx_pq.parent.mkdir(parents=True)
            base_cont = pd.concat([df_2019_5m, df_2020_5m], ignore_index=True)
            base_cont.to_parquet(idx_pq, index=False, compression="zstd")
            sha_cont_before = _sha256_file(idx_pq)

            # Verify legitimate post-2020 append clamps start_dt >= PRE20_CLAMP_BJ_NAIVE_DT and succeeds
            seen_starts: list[datetime] = []

            class GoodMockApi:
                def get_kline_data_series(self, sym, dur, start_dt, end_dt):
                    seen_starts.append(start_dt)
                    return df_2020_jan3_5m.copy()

            merged_ok, added_ok = pro_daily_sync._sync_parquet_incremental(
                GoodMockApi(),
                "KQ.i@SHFE.ru",
                "5m",
                300,
                idx_pq,
                datetime(2020, 1, 4),
                pro_daily_sync.FUTURES_COLS,
                overlap_days=3,
                is_contract=False,
                enforce_pre20_prefix=True,
            )
            self.assertEqual(len(seen_starts), 1)
            self.assertGreaterEqual(seen_starts[0], PRE20_CLAMP_BJ_NAIVE_DT)
            self.assertEqual(added_ok, len(df_2020_jan3_5m))
            self.assertEqual(len(merged_ok), len(base_cont) + len(df_2020_jan3_5m))
            sha_cont_after_ok = _sha256_file(idx_pq)

            # Tamper Probe 1: mutate 1 single <2020 cell -> MUST raise Pre20PrefixViolationError & keep file intact
            tampered_val = merged_ok.copy()
            pre_idx = int(np.flatnonzero(tampered_val["datetime"].to_numpy() < PRE20_CUTOFF_UTC_NS)[0])
            tampered_val.loc[pre_idx, "close"] = float(tampered_val.loc[pre_idx, "close"]) + 0.01
            with self.assertRaises(Pre20PrefixViolationError):
                write_parquet_guarded(tampered_val, idx_pq, enforce_pre20_prefix=True)
            self.assertEqual(_sha256_file(idx_pq), sha_cont_after_ok)
            self.assertFalse(idx_pq.with_suffix(".tmp.parquet").exists())

            # Tamper Probe 2: malicious API returns mutated <2020 row -> _sync_parquet_incremental rejects it
            bad_delta = tampered_val.iloc[[pre_idx]].copy()

            class EvilMockApi:
                def get_kline_data_series(self, sym, dur, start_dt, end_dt):
                    return bad_delta

            with self.assertRaises(Pre20PrefixViolationError):
                pro_daily_sync._sync_parquet_incremental(
                    EvilMockApi(),
                    "KQ.i@SHFE.ru",
                    "5m",
                    300,
                    idx_pq,
                    datetime(2020, 1, 5),
                    pro_daily_sync.FUTURES_COLS,
                    is_contract=False,
                    enforce_pre20_prefix=True,
                )
            self.assertEqual(_sha256_file(idx_pq), sha_cont_after_ok)

            # Tamper Probe 3: dropping 1 <2020 row -> MUST raise Pre20PrefixViolationError
            tampered_drop = merged_ok.drop(index=[pre_idx]).reset_index(drop=True)
            with self.assertRaises(Pre20PrefixViolationError):
                assert_pre20_prefix_conserved(merged_ok, tampered_drop, target_label="drop_probe")

            # Tamper Probe 4: session_bars/futures_index <2020 prefix mutation also blocked
            sb_dir = root / "session_bars" / "futures_index" / "SHFE_ru"
            pro_daily_sync._rebuild_session_bars_from_df(merged_ok, sb_dir, sub_minutes=5)
            sb_30m_path = sb_dir / "30m.parquet"
            sb_30m = pd.read_parquet(sb_30m_path)
            sha_sb30 = _sha256_file(sb_30m_path)
            sb_tampered = sb_30m.copy()
            sb_pre_i = int(np.flatnonzero(sb_tampered["datetime"].to_numpy() < PRE20_CUTOFF_UTC_NS)[0])
            sb_tampered.loc[sb_pre_i, "high"] = float(sb_tampered.loc[sb_pre_i, "high"]) + 1.0
            with self.assertRaises(Pre20PrefixViolationError):
                write_parquet_guarded(sb_tampered, sb_30m_path, enforce_pre20_prefix=True)
            self.assertEqual(_sha256_file(sb_30m_path), sha_sb30)


if __name__ == "__main__":
    unittest.main()
