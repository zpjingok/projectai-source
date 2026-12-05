#!/usr/bin/env python3
"""P1：天勤专业版 37 期货指数全周期历史主干采集（Parquet zstd + 1m 按年分片 + 断点续传 + 50GiB 磁盘熔断）。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from tqsdk import TqApi, TqAuth

ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
MANIFEST_PATH = ARCHIVE_DIR / "manifests" / "p0_earliest_manifest.json"
OUT_ROOT = ARCHIVE_DIR / "raw_tq" / "futures_index"
PROGRESS_PATH = ARCHIVE_DIR / "manifests" / "p1_progress.json"

MIN_FREE_BYTES = 50 * 1024**3  # 50 GiB 硬熔断线
END_DT = datetime(2026, 12, 6, 0, 0, 0)
COLS = ["datetime", "open", "high", "low", "close", "volume", "open_oi", "close_oi"]

TIMEFRAMES = [
    ("1d", 86400),
    ("week", 604800),
    ("240m", 14400),
    ("120m", 7200),
    ("60m", 3600),
    ("30m", 1800),
    ("15m", 900),
    ("10m", 600),
    ("5m", 300),
    ("3m", 180),
]


def _safe_sym(symbol: str) -> str:
    return symbol.replace("KQ.i@", "").replace(".", "_")


def _resolve_start_dt(rec: dict) -> datetime:
    candidates = []
    for k in ("1d_first", "1m_first_in_1d_window"):
        v = rec.get(k)
        if v:
            dt = datetime.fromisoformat(v).astimezone(SHANGHAI).replace(tzinfo=None)
            candidates.append(dt)
    if not candidates:
        return datetime(2016, 1, 1, 0, 0, 0)
    earliest = min(candidates)
    if earliest <= datetime(2016, 1, 10):
        return datetime(2016, 1, 1, 0, 0, 0)
    from datetime import timedelta
    return (earliest - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)


def _fetch_with_retry(api: TqApi, symbol: str, dur_sec: int, start_dt: datetime, end_dt: datetime, retries: int = 3) -> pd.DataFrame | None:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            df = api.get_kline_data_series(symbol, dur_sec, start_dt, end_dt)
            if df is None or len(df) == 0:
                return pd.DataFrame(columns=COLS)
            clean = df.dropna(subset=["close"]).copy()
            if len(clean) == 0:
                return pd.DataFrame(columns=COLS)
            for c in COLS:
                if c not in clean.columns:
                    clean[c] = 0.0
            clean = clean[COLS].drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
            clean["datetime"] = clean["datetime"].astype("int64")
            return clean
        except Exception as exc:
            last_err = exc
            print(f"    [重试 {attempt}/{retries}] {symbol} dur={dur_sec} ({start_dt.date()}~{end_dt.date()}): {exc}", flush=True)
            time.sleep(2 * attempt)
    raise RuntimeError(f"下载失败 {symbol} dur={dur_sec}: {last_err}")


def _write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, target)


def _check_disk_guard() -> int:
    free = shutil.disk_usage(ARCHIVE_DIR).free
    if free < MIN_FREE_BYTES:
        raise SystemExit(f"[磁盘熔断] 剩余可用空间 {free / 1024**3:.2f} GiB < 50 GiB 安全线，立即停止。")
    return free


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    futures = manifest["futures"]
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    cred_file = PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt"
    user, pwd = resolve_credentials(default_file=cred_file)
    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)

    progress: dict = {"started_at": datetime.now(SHANGHAI).isoformat(timespec="seconds"), "symbols": {}}
    total = len(futures)

    try:
        for idx, rec in enumerate(futures, 1):
            free_bytes = _check_disk_guard()
            sym = rec["symbol"]
            safe = _safe_sym(sym)
            sym_dir = OUT_ROOT / safe
            sym_dir.mkdir(parents=True, exist_ok=True)
            start_dt = _resolve_start_dt(rec)
            print(f"[P1 {idx}/{total}] {sym} (start={start_dt.date()}, free={free_bytes/1024**3:.1f} GiB)", flush=True)

            sym_stats = {"start_dt": start_dt.isoformat(), "timeframes": {}}

            # 1. 中大周期：单次全跨度下载
            for tf, dur_sec in TIMEFRAMES:
                out_file = sym_dir / f"{tf}.parquet"
                if out_file.is_file() and out_file.stat().st_size > 0:
                    existing_df = pd.read_parquet(out_file, columns=["datetime"])
                    sym_stats["timeframes"][tf] = {"rows": int(len(existing_df)), "bytes": out_file.stat().st_size, "skipped": True}
                    continue
                t0 = time.time()
                df = _fetch_with_retry(api, sym, dur_sec, start_dt, END_DT)
                if df is not None and len(df) > 0:
                    _write_parquet_atomic(df, out_file)
                    sym_stats["timeframes"][tf] = {
                        "rows": int(len(df)),
                        "first_ns": int(df["datetime"].iloc[0]),
                        "last_ns": int(df["datetime"].iloc[-1]),
                        "bytes": out_file.stat().st_size,
                        "sec": round(time.time() - t0, 2),
                    }
                else:
                    sym_stats["timeframes"][tf] = {"rows": 0}

            # 2. 1m 母本：按年分片下载，合并原子写
            out_1m = sym_dir / "1m.parquet"
            if out_1m.is_file() and out_1m.stat().st_size > 0:
                existing_1m = pd.read_parquet(out_1m, columns=["datetime"])
                sym_stats["timeframes"]["1m"] = {"rows": int(len(existing_1m)), "bytes": out_1m.stat().st_size, "skipped": True}
            else:
                parts_dir = sym_dir / "_parts_1m"
                parts_dir.mkdir(parents=True, exist_ok=True)
                t0 = time.time()
                part_frames = []
                for yr in range(start_dt.year, END_DT.year + 1):
                    part_file = parts_dir / f"{yr}.parquet"
                    if part_file.is_file() and part_file.stat().st_size > 0:
                        part_df = pd.read_parquet(part_file)
                    else:
                        yr_start = max(start_dt, datetime(yr, 1, 1, 0, 0, 0))
                        yr_end = min(END_DT, datetime(yr, 12, 31, 23, 59, 59))
                        if yr_start > yr_end:
                            continue
                        part_df = _fetch_with_retry(api, sym, 60, yr_start, yr_end)
                        if part_df is not None:
                            _write_parquet_atomic(part_df, part_file)
                    if part_df is not None and len(part_df) > 0:
                        part_frames.append(part_df)

                if part_frames:
                    merged = pd.concat(part_frames, ignore_index=True)
                    merged = merged.drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
                    _write_parquet_atomic(merged, out_1m)
                    shutil.rmtree(parts_dir, ignore_errors=True)
                    sym_stats["timeframes"]["1m"] = {
                        "rows": int(len(merged)),
                        "first_ns": int(merged["datetime"].iloc[0]),
                        "last_ns": int(merged["datetime"].iloc[-1]),
                        "bytes": out_1m.stat().st_size,
                        "sec": round(time.time() - t0, 2),
                    }
                    print(f"  -> 1m 合并完成: {len(merged):,} 根 ({out_1m.stat().st_size/1024**2:.1f} MB, {time.time()-t0:.1f}s)", flush=True)
                else:
                    sym_stats["timeframes"]["1m"] = {"rows": 0}

            progress["symbols"][sym] = sym_stats
            progress["updated_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
            PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")

        progress["finished_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
        PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[P1 全部完成]", flush=True)
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())
