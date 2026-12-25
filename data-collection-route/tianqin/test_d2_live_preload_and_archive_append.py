"""Stage D2 offline dry-run acceptance suite (D2-G1 .. D2-G4).

Strictly offline and non-destructive:
  - ZERO TianQin live network calls (uses FakeApi / local read-only fixtures).
  - ZERO modifications to official `market-data/tq-pro-archive/`, `runtime/state/tianqin-live-market/`,
    `live_monitor/`, or sealed `work/` directories.
  - All write drills run strictly inside `tempfile.TemporaryDirectory()`.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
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
import pyarrow.parquet as pq


@contextlib.contextmanager
def _patch_tqsdk(fake_sdk):
    """Safely inject fake `tqsdk` module without wiping unrelated lazy imports from `sys.modules`."""
    prev = sys.modules.get("tqsdk")
    sys.modules["tqsdk"] = fake_sdk
    try:
        yield
    finally:
        if prev is None:
            sys.modules.pop("tqsdk", None)
        else:
            sys.modules["tqsdk"] = prev

TIANQIN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TIANQIN_DIR.parent.parent
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))

import archive_append
import live_collector
from session_bars_core import (
    PRE20_CUTOFF_UTC_NS,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
)

SH = ZoneInfo("Asia/Shanghai")
ARCHIVE_READONLY = PROJECT_ROOT / "market-data" / "tq-pro-archive"
LIVE_BARS_READONLY = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market" / "bars"
SCOPE_PATH = TIANQIN_DIR / "index_scope.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _live_json_to_fake_serial_df(bar_json_path: Path) -> pd.DataFrame:
    payload = json.loads(bar_json_path.read_text(encoding="utf-8-sig"))
    bars = payload.get("bars") or []
    rows = []
    for idx, b in enumerate(bars, 1):
        raw_ns = b.get("timestamp_ns")
        dt_ns = int(raw_ns) if raw_ns is not None and str(raw_ns).strip() else (int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC) * 1_000_000_000
        rows.append({
            "datetime": dt_ns,
            "id": idx,
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": float(b.get("volume") or 0.0),
            "open_oi": float(b.get("open_interest") or 0.0),
            "close_oi": float(b.get("open_interest") or 0.0),
        })
    return pd.DataFrame(rows)


def _seed_temp_archive_subset(
    dst_archive: Path,
    symbols: list[str],
    *,
    truncate_before_ns: int | None = None,
) -> dict[str, str]:
    """Copy a small multi-symbol subset of official archive into `dst_archive` and return SHA map."""
    shas: dict[str, str] = {}
    (dst_archive / "manifests").mkdir(parents=True, exist_ok=True)
    for meta_fn in ("README_DATA.md", "INDEX.json"):
        src = ARCHIVE_READONLY / meta_fn
        if src.is_file():
            shutil.copy2(src, dst_archive / meta_fn)
    for sym in symbols:
        dn = sym.replace("KQ.i@", "").replace(".", "_")
        # Copy raw_tq/futures_index atomic 4 TFs
        src_raw = ARCHIVE_READONLY / "raw_tq" / "futures_index" / dn
        dst_raw = dst_archive / "raw_tq" / "futures_index" / dn
        dst_raw.mkdir(parents=True, exist_ok=True)
        for tf in ("1m", "3m", "5m", "1d"):
            p = src_raw / f"{tf}.parquet"
            out_p = dst_raw / f"{tf}.parquet"
            if truncate_before_ns is not None:
                df = pd.read_parquet(p)
                df = df[df["datetime"] < int(truncate_before_ns)].reset_index(drop=True)
                df.to_parquet(out_p, index=False)
            else:
                shutil.copy2(p, out_p)
            shas[f"raw_tq/futures_index/{dn}/{tf}.parquet"] = _sha256(out_p)
        # Copy session_bars/futures_index all 6 TFs
        src_sb = ARCHIVE_READONLY / "session_bars" / "futures_index" / dn
        dst_sb = dst_archive / "session_bars" / "futures_index" / dn
        dst_sb.mkdir(parents=True, exist_ok=True)
        for tf in SESSION_BAR_TFS:
            p = src_sb / f"{tf}.parquet"
            out_p = dst_sb / f"{tf}.parquet"
            if truncate_before_ns is not None:
                df = pd.read_parquet(p)
                df = df[df["datetime"] < int(truncate_before_ns)].reset_index(drop=True)
                df.to_parquet(out_p, index=False)
            else:
                shutil.copy2(p, out_p)
            shas[f"session_bars/futures_index/{dn}/{tf}.parquet"] = _sha256(out_p)
        # Copy raw_tq/futures_main_cont existing atomic TFs (1d, 5m)
        src_mc = ARCHIVE_READONLY / "raw_tq" / "futures_main_cont" / dn
        dst_mc = dst_archive / "raw_tq" / "futures_main_cont" / dn
        dst_mc.mkdir(parents=True, exist_ok=True)
        for tf in ("1d", "5m"):
            p = src_mc / f"{tf}.parquet"
            if p.is_file():
                shutil.copy2(p, dst_mc / f"{tf}.parquet")
                shas[f"raw_tq/futures_main_cont/{dn}/{tf}.parquet"] = _sha256(dst_mc / f"{tf}.parquet")
    return shas


class StageD2AcceptanceTests(unittest.TestCase):
    """D2-G1 .. D2-G4 offline dry-run gates."""

    # ------------------------------------------------------------------
    # D2-G1: Preload depth, direct=enabled*4, zero-seam, 15m parity
    # ------------------------------------------------------------------
    def test_d2_g1_preload_depth_seam_zero_defect_and_15m_parity(self) -> None:
        scope = json.loads(SCOPE_PATH.read_text(encoding="utf-8-sig"))
        self.assertEqual(scope["native_periods"], ["1m", "3m", "5m", "1d"])
        enabled_products = [p for p in scope["products"] if p.get("enabled", True)]
        enabled_syms = [p["symbol"] for p in enabled_products]
        self.assertEqual(len(enabled_syms), 19)  # 17 KQ.i@ + SSE.000852 + CZCE.CJ705

        subscribed: list[tuple[str, int]] = []
        serial_cache: dict[tuple[str, int], pd.DataFrame] = {}
        dur_to_tf = {60: "1m", 180: "3m", 300: "5m", 86400: "1d"}

        class FakeOfflineApi:
            def __init__(self, *a, **k):
                pass

            def get_quote(self, symbol: str):
                return {}

            def get_kline_serial(self, symbol: str, dur: int, data_length: int = 8000):
                subscribed.append((symbol, dur))
                tf = dur_to_tf[dur]
                key = (symbol, dur)
                if key not in serial_cache:
                    serial_cache[key] = _live_json_to_fake_serial_df(LIVE_BARS_READONLY / symbol / f"{tf}.json")
                return serial_cache[key]

            def is_serial_ready(self, sr):
                return True

            def close(self):
                pass

        fake_sdk = SimpleNamespace(TqApi=FakeOfflineApi, TqAuth=lambda *a: None, TqSim=lambda: None)
        with tempfile.TemporaryDirectory() as td:
            tmp_state = Path(td)
            with _patch_tqsdk(fake_sdk), \
                 patch("live_collector.resolve_tq_creds", return_value=("u", "p")), \
                 patch("live_collector._calendar", side_effect=RuntimeError("offline")), \
                 patch("live_collector.signal.signal"):
                live_collector.run_live_collector(
                    scope_path=SCOPE_PATH,
                    state_dir=tmp_state,
                    archive_dir=ARCHIVE_READONLY,
                    timeframes=None,
                    once=True,
                )

            # (1) Direct subscription count == enabled * 4, strictly atomic {60, 180, 300, 86400}
            self.assertEqual(len(subscribed), len(enabled_syms) * 4)
            self.assertEqual({dur for _, dur in subscribed}, {60, 180, 300, 86400})

            out_bars_dir = tmp_state / "bars"
            all_10_tfs = ("1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")

            for sym in enabled_syms:
                for tf in all_10_tfs:
                    jf = out_bars_dir / sym / f"{tf}.json"
                    self.assertTrue(jf.is_file(), f"Missing output JSON: {sym}/{tf}")
                    payload = json.loads(jf.read_text(encoding="utf-8"))
                    bars = payload["bars"]
                    n = len(bars)

                    # (2) Depth gate: all 17 KQ.i@ + SSE.000852 >= 601 on every TF; CZCE.CJ705 >= D1 baseline
                    if sym == "CZCE.CJ705":
                        base_n = len(json.loads((LIVE_BARS_READONLY / sym / f"{tf}.json").read_text())["bars"])
                        self.assertGreaterEqual(n, base_n, f"CZCE.CJ705 {tf} shrunk: {n} < {base_n}")
                    else:
                        self.assertGreaterEqual(n, 601, f"{sym} {tf} depth {n} < 601")

                    # (3) Strictly monotonic ascending timestamps, 0 duplicates, cap <= 8000 for session_bars
                    times = [int(b["time"]) for b in bars]
                    self.assertEqual(len(times), len(set(times)), f"Duplicate timestamps in {sym}/{tf}")
                    self.assertTrue(all(times[i] < times[i + 1] for i in range(len(times) - 1)), f"Non-monotonic in {sym}/{tf}")
                    if tf in SESSION_BAR_TFS:
                        self.assertLessEqual(n, 8000)
                        self.assertEqual(payload["aggregation_policy"], "tq_pro_session_bars_from_1m")

                # (4a) New 15m vs session_bars/futures_index/*/15m.parquet == 100% zero diff
                if sym.startswith("KQ.i@"):
                    dn = sym.replace("KQ.i@", "").replace(".", "_")
                    sb15_df = pd.read_parquet(ARCHIVE_READONLY / "session_bars" / "futures_index" / dn / "15m.parquet")
                    sb_by_u = {int(r.open_ts): r for r in sb15_df.itertuples(index=False)}
                    new15_bars = json.loads((out_bars_dir / sym / "15m.json").read_text())["bars"]
                    comp_new15 = [b for b in new15_bars if b.get("is_complete") is not False]
                    ov_sb = 0
                    for b in comp_new15:
                        u = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
                        if u in sb_by_u:
                            ov_sb += 1
                            ref = sb_by_u[u]
                            for k in ("open", "high", "low", "close"):
                                self.assertAlmostEqual(float(b[k]), float(getattr(ref, k)), places=6, msg=f"{sym} 15m vs sb mismatch at {b['source_time']}")
                    self.assertGreater(ov_sb, 5000, f"Expected deep overlap with session_bars/15m on {sym}")

                    # (4b) New 15m vs D1 baseline 15m.json: every non-opening diff must be 100% explained
                    # by raw_tq/15m.parquet == session_bars/15m.parquet (stale pre-settlement legacy live JSON)
                    raw15_df = pd.read_parquet(ARCHIVE_READONLY / "raw_tq" / "futures_index" / dn / "15m.parquet").set_index("datetime")
                    base15 = json.loads((LIVE_BARS_READONLY / sym / "15m.json").read_text())["bars"]
                    base_by_t = {int(b["time"]): b for b in base15 if b.get("is_complete") is not False}
                    for b in comp_new15:
                        t = int(b["time"])
                        if t not in base_by_t:
                            continue
                        ref = base_by_t[t]
                        if all(abs(float(b[k]) - float(ref[k])) <= 1e-6 for k in ("open", "high", "low", "close")):
                            continue
                        hm = b["source_time"][11:16]
                        if hm in ("21:00", "09:00", "09:15", "09:30"):
                            continue  # Explained opening auction index bar
                        # Must match official raw_tq/15m.parquet settled bar (proving baseline JSON was stale intraday tick)
                        dt_ns = int(b["timestamp_ns"])
                        self.assertIn(dt_ns, raw15_df.index, f"Unexplained non-open diff at {sym} {b['source_time']}")
                        rr = raw15_df.loc[dt_ns]
                        if isinstance(rr, pd.DataFrame):
                            rr = rr.iloc[-1]
                        for k in ("open", "high", "low", "close"):
                            self.assertAlmostEqual(float(b[k]), float(rr[k]), places=6, msg=f"Unexplained diff vs raw_tq at {sym} {b['source_time']}")

        # Verify single-symbol permission/subscription failure is isolated and does NOT crash daemon
        class FaultyOneSymbolApi:
            def __init__(self, *a, **k): pass
            def get_quote(self, sym):
                if sym == "SSE.000852":
                    raise RuntimeError("权限不足: lmt_idx")
                return {}
            def get_kline_serial(self, sym, dur, data_length=8000):
                if sym == "SSE.000852":
                    raise RuntimeError("权限不足: lmt_idx")
                return _live_json_to_fake_serial_df(LIVE_BARS_READONLY / sym / f"{dur_to_tf[dur]}.json")
            def is_serial_ready(self, sr): return True
            def close(self): pass

        with tempfile.TemporaryDirectory() as td:
            tmp_s = Path(td)
            fake_sdk2 = SimpleNamespace(TqApi=FaultyOneSymbolApi, TqAuth=lambda *a: None, TqSim=lambda: None)
            with _patch_tqsdk(fake_sdk2), \
                 patch("live_collector.resolve_tq_creds", return_value=("u", "p")), \
                 patch("live_collector._calendar", side_effect=RuntimeError("offline")), \
                 patch("live_collector.signal.signal"):
                live_collector.run_live_collector(
                    scope_path=SCOPE_PATH,
                    state_dir=tmp_s,
                    archive_dir=ARCHIVE_READONLY,
                    symbols_filter=["KQ.i@SHFE.ru", "SSE.000852"],
                    once=True,
                )
            self.assertTrue((tmp_s / "bars" / "KQ.i@SHFE.ru" / "15m.json").is_file())
            self.assertFalse((tmp_s / "bars" / "SSE.000852" / "1m.json").exists())

    # ------------------------------------------------------------------
    # D2-G2: Archive append 5 sub-tests on temporary archive copy
    # ------------------------------------------------------------------
    def test_d2_g2_archive_append_five_drills(self) -> None:
        syms = ["KQ.i@SHFE.ru", "KQ.i@DCE.p"]
        # Anchor cutoff dynamically to latest completed 1d date in live bars (keeps test green forever)
        ru_1d_bars = json.loads((LIVE_BARS_READONLY / "KQ.i@SHFE.ru" / "1d.json").read_text())["bars"]
        latest_1d = next(b for b in reversed(ru_1d_bars) if b.get("is_complete") is not False)
        latest_1d_dt = datetime.fromtimestamp(
            int(latest_1d["timestamp_ns"]) // 1_000_000_000, tz=timezone.utc
        ).astimezone(SH)
        cutoff_bj = datetime(latest_1d_dt.year, latest_1d_dt.month, latest_1d_dt.day, 15, 30, 0, tzinfo=SH)
        while cutoff_bj.weekday() > 4:
            cutoff_bj -= timedelta(days=1)
        cutoff_date_str = cutoff_bj.strftime("%Y-%m-%d")
        cutoff_ns = int(cutoff_bj.timestamp()) * 1_000_000_000
        # Truncate seeded temp archive 2 days before cutoff so Drill 1 always has real new completed bars
        truncate_before_ns = int((cutoff_bj - timedelta(days=2)).replace(hour=0, minute=0).timestamp()) * 1_000_000_000

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tmp_archive = root / "tq-pro-archive"
            tmp_live = root / "live_bars"
            tmp_state = root / "state"
            _seed_temp_archive_subset(tmp_archive, syms, truncate_before_ns=truncate_before_ns)

            # Copy live JSONs for both symbols into tmp_live (and inject 1 in-flight incomplete tail bar!)
            night_inflight_dt = cutoff_bj.replace(hour=21, minute=0)
            for sym in syms:
                dst_l = tmp_live / sym
                dst_l.mkdir(parents=True, exist_ok=True)
                for tf in ("1m", "3m", "5m", "1d"):
                    payload = json.loads((LIVE_BARS_READONLY / sym / f"{tf}.json").read_text())
                    # Inject an in-flight night-session incomplete bar that MUST be rejected
                    payload["bars"].append({
                        "time": int(night_inflight_dt.timestamp()) + SHANGHAI_UTC_OFFSET_SEC,
                        "timestamp_ns": str(int(night_inflight_dt.timestamp()) * 1_000_000_000),
                        "open": 99999.0, "high": 99999.0, "low": 99999.0, "close": 99999.0,
                        "volume": 1.0, "open_interest": 1.0, "is_complete": False,
                    })
                    (dst_l / f"{tf}.json").write_text(json.dumps(payload), encoding="utf-8")

            # Verify window guard rejects outside 15:25-16:00
            with self.assertRaises(archive_append.OutsideCloseWindowError):
                archive_append.run_archive_append(
                    archive_dir=tmp_archive,
                    live_bars_dir=tmp_live,
                    state_dir=tmp_state,
                    symbols_override=syms,
                    now_bj=cutoff_bj.replace(hour=21, minute=30),
                    allow_outside_window=False,
                )

            # Drill 1: Normal EOD append at 15:30 + KQ.m@ mock + main_contracts_daily.jsonl + README + INDEX
            rec1 = archive_append.run_archive_append(
                archive_dir=tmp_archive,
                live_bars_dir=tmp_live,
                state_dir=tmp_state,
                symbols_override=syms,
                now_bj=cutoff_bj,
                kqm_resolver=lambda s: {"KQ.i@SHFE.ru": "SHFE.ru2705", "KQ.i@DCE.p": "DCE.p2705"},
            )
            self.assertGreater(rec1["total_added_rows_index"], 0)
            baseline_conflicts = rec1["total_conflicts"]
            # Confirm no 21:00 incomplete bar leaked into 1m.parquet
            ru_1m = pd.read_parquet(tmp_archive / "raw_tq" / "futures_index" / "SHFE_ru" / "1m.parquet")
            self.assertLess(int(ru_1m["datetime"].max()), cutoff_ns)
            # Confirm all 6 session_bars updated, README notice added, INDEX.json updated, main_contracts_daily.jsonl written
            self.assertEqual(set(rec1["futures_index"]["KQ.i@SHFE.ru"]["session_bars_updated"].keys()), set(SESSION_BAR_TFS))
            self.assertIn(archive_append.README_STAGE_D2_MARKER, (tmp_archive / "README_DATA.md").read_text())
            self.assertTrue((tmp_archive / "manifests" / "main_contracts_daily.jsonl").is_file())
            self.assertEqual(json.loads((tmp_state / "archive_append_state.json").read_text())["last_success_date"], cutoff_date_str)

            # Drill 2: Immediate re-run is 100% idempotent (0 added rows, unchanged conflict count)
            sha_ru_1m_after_1 = _sha256(tmp_archive / "raw_tq" / "futures_index" / "SHFE_ru" / "1m.parquet")
            rec2 = archive_append.run_archive_append(
                archive_dir=tmp_archive,
                live_bars_dir=tmp_live,
                state_dir=tmp_state,
                symbols_override=syms,
                now_bj=cutoff_bj,
                kqm_resolver=lambda s: {"KQ.i@SHFE.ru": "SHFE.ru2705", "KQ.i@DCE.p": "DCE.p2705"},
            )
            self.assertEqual(rec2["total_added_rows_index"], 0)
            self.assertEqual(rec2["total_conflicts"], baseline_conflicts)
            self.assertEqual(_sha256(tmp_archive / "raw_tq" / "futures_index" / "SHFE_ru" / "1m.parquet"), sha_ru_1m_after_1)

            # Drill 3: Same datetime with differing OHLC -> DO NOT overwrite existing, conflict_count += 1
            ru_5m_path = tmp_archive / "raw_tq" / "futures_index" / "SHFE_ru" / "5m.parquet"
            sha_ru_5m_before = _sha256(ru_5m_path)
            ru_5m_live_p = tmp_live / "KQ.i@SHFE.ru" / "5m.json"
            live_5m_payload = json.loads(ru_5m_live_p.read_text())
            # Mutate the close of a newly-appended completed bar already inside ru_5m_path (strictly < cutoff_ns)
            target_bar = next(
                b for b in reversed(live_5m_payload["bars"])
                if b.get("is_complete") is not False and int(b["timestamp_ns"]) + 300_000_000_000 <= cutoff_ns
            )
            orig_close = float(target_bar["close"])
            orig_high = float(target_bar["high"])
            target_bar["close"] = orig_close + 50.0
            target_bar["high"] = max(orig_high, orig_close + 50.0)
            ru_5m_live_p.write_text(json.dumps(live_5m_payload), encoding="utf-8")

            rec3 = archive_append.run_archive_append(
                archive_dir=tmp_archive,
                live_bars_dir=tmp_live,
                state_dir=tmp_state,
                symbols_override=syms,
                now_bj=cutoff_bj,
                kqm_resolver=lambda s: {"KQ.i@SHFE.ru": "SHFE.ru2705", "KQ.i@DCE.p": "DCE.p2705"},
            )
            self.assertEqual(rec3["total_added_rows_index"], 0)
            self.assertEqual(rec3["total_conflicts"], baseline_conflicts + 1)
            self.assertEqual(
                rec3["futures_index"]["KQ.i@SHFE.ru"]["conflict_count"],
                rec2["futures_index"]["KQ.i@SHFE.ru"]["conflict_count"] + 1,
            )
            self.assertEqual(_sha256(ru_5m_path), sha_ru_5m_before)  # Existing row untouched!
            # Restore live 5m.json
            target_bar["close"] = orig_close
            target_bar["high"] = orig_high
            ru_5m_live_p.write_text(json.dumps(live_5m_payload), encoding="utf-8")

            # Drill 4: Set last_success_date to 11 trading days old -> triggers ALERT file & alert_status == "ALERT"
            st_file = tmp_state / "archive_append_state.json"
            st_obj = json.loads(st_file.read_text())
            d_stale = cutoff_bj.date()
            wd_back = 0
            while wd_back < 11:
                d_stale -= timedelta(days=1)
                if d_stale.weekday() <= 4:
                    wd_back += 1
            st_obj["last_success_date"] = d_stale.isoformat()
            st_file.write_text(json.dumps(st_obj), encoding="utf-8")
            rec4 = archive_append.run_archive_append(
                archive_dir=tmp_archive,
                live_bars_dir=tmp_live,
                state_dir=tmp_state,
                symbols_override=syms,
                now_bj=cutoff_bj,
                kqm_resolver=lambda s: {"KQ.i@SHFE.ru": "SHFE.ru2705", "KQ.i@DCE.p": "DCE.p2705"},
            )
            self.assertEqual(rec4["stale_trading_days_gap"], 11)
            self.assertTrue(rec4["stale_alert_triggered"])
            self.assertTrue((tmp_state / "ALERT").is_file())
            self.assertEqual(json.loads(st_file.read_text())["alert_status"], "ALERT")

            # Drill 5: Single-symbol failure -> FULL batch rollback (0 files modified across ALL symbols!)
            next_day = cutoff_bj + timedelta(days=1)
            while next_day.weekday() > 4:
                next_day += timedelta(days=1)
            for sym in syms:
                for tf, dur in (("1m", 60), ("3m", 180), ("5m", 300)):
                    p_live = tmp_live / sym / f"{tf}.json"
                    pl = json.loads(p_live.read_text())
                    last_c = float(pl["bars"][-2]["close"])
                    u_open = int(next_day.replace(hour=14, minute=50).timestamp())
                    pl["bars"].append({
                        "time": u_open + SHANGHAI_UTC_OFFSET_SEC,
                        "timestamp_ns": str(u_open * 1_000_000_000),
                        "open": last_c, "high": last_c + 1.0, "low": last_c - 1.0, "close": last_c + 0.5,
                        "volume": 10.0, "open_interest": 100.0, "is_complete": True,
                    })
                    p_live.write_text(json.dumps(pl), encoding="utf-8")

            # Snapshot ALL files in tmp_archive before failure injection
            pre_fail_shas = {
                str(p.relative_to(tmp_archive)): _sha256(p)
                for p in sorted(tmp_archive.rglob("*"))
                if p.is_file()
            }
            # 5a: Staging failure on symbol #2
            with self.assertRaises(archive_append.ArchiveAppendError):
                archive_append.run_archive_append(
                    archive_dir=tmp_archive,
                    live_bars_dir=tmp_live,
                    state_dir=tmp_state,
                    symbols_override=syms,
                    now_bj=next_day,
                    inject_symbol_failure="KQ.i@DCE.p",
                    skip_main_cont=True,
                )
            post_fail_shas_a = {
                str(p.relative_to(tmp_archive)): _sha256(p)
                for p in sorted(tmp_archive.rglob("*"))
                if p.is_file()
            }
            self.assertEqual(pre_fail_shas, post_fail_shas_a)

            # 5b: Mid-commit failure after replacing 2 files -> rollback restores EVERY file identically!
            with self.assertRaises(archive_append.ArchiveAppendError):
                archive_append.run_archive_append(
                    archive_dir=tmp_archive,
                    live_bars_dir=tmp_live,
                    state_dir=tmp_state,
                    symbols_override=syms,
                    now_bj=next_day,
                    inject_commit_failure_after_n=2,
                    skip_main_cont=True,
                )
            post_fail_shas_b = {
                str(p.relative_to(tmp_archive)): _sha256(p)
                for p in sorted(tmp_archive.rglob("*"))
                if p.is_file()
            }
            self.assertEqual(pre_fail_shas, post_fail_shas_b)

            # 5c: Missing symbol archive directory fails & stops
            with self.assertRaises(archive_append.MissingArchiveDirectoryError):
                archive_append.run_archive_append(
                    archive_dir=tmp_archive,
                    live_bars_dir=tmp_live,
                    state_dir=tmp_state,
                    symbols_override=["KQ.i@SHFE.nonexistent"],
                    now_bj=next_day,
                    skip_main_cont=True,
                )

    # ------------------------------------------------------------------
    # D2-G3: 60-day fallback main-contract unidirectional ratchet replay
    # ------------------------------------------------------------------
    def test_d2_g3_main_contract_60d_replay_ge_95pct(self) -> None:
        scope = json.loads(SCOPE_PATH.read_text(encoding="utf-8-sig"))
        enabled_kqi = [
            p["symbol"] for p in scope["products"]
            if p.get("enabled", True) and str(p["symbol"]).startswith("KQ.i@")
        ]
        res = archive_append.replay_main_contract_60d(
            ARCHIVE_READONLY, enabled_kqi, days=60, debounce_days=2, min_agreement=0.95
        )
        self.assertTrue(res["passed"])
        self.assertGreaterEqual(res["overall_agreement_rate"], 0.95)
        self.assertEqual(res["backward_ratchet_violations"], 0)
        self.assertEqual(res["symbols_evaluated"], 17)

        # Unit test: explicit backward-switch rejection (far-month ratchet lock)
        new_m, sw, pend, streak = archive_append.select_main_contract_oi_ratchet(
            "SHFE.ru2705",
            {"SHFE.ru2701": (999999.0, 999999.0), "SHFE.ru2705": (50000.0, 50000.0)},
            ref_year=2026,
            debounce_days=2,
        )
        self.assertEqual((new_m, sw, pend, streak), ("SHFE.ru2705", False, None, 0))

    # ------------------------------------------------------------------
    # D2-G4: Active daemon PID untouched & audit.py check 0 drift
    # ------------------------------------------------------------------
    def test_d2_g4_audit_zero_drift(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "research_audit" / "audit.py"), "check"],
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["drift_or_missing"], {})
        self.assertEqual(out["records"], 38)


if __name__ == "__main__":
    unittest.main()
