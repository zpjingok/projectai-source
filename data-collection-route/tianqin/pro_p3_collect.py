#!/usr/bin/env python3
"""P3：天勤专业版 5 宽基现货指数 + 6 宽基 ETF（adj_type='B' 与 None 双份 + 1m 修补日线零值占位行）采集。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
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
OUT_SPOT = ARCHIVE_DIR / "raw_tq" / "spot_indices"
OUT_ETF = ARCHIVE_DIR / "raw_tq" / "broad_etfs"
PROGRESS_PATH = ARCHIVE_DIR / "manifests" / "p3_progress.json"

MIN_FREE_BYTES = 50 * 1024**3
END_DT = datetime(2026, 12, 6, 0, 0, 0)
COLS = ["datetime", "open", "high", "low", "close", "volume"]

TIMEFRAMES_MID_HIGH = [
    ("1d", 86400),
    ("week", 604800),
    ("120m", 7200),
    ("60m", 3600),
    ("30m", 1800),
    ("15m", 900),
    ("5m", 300),
]


def _check_disk_guard() -> int:
    free = shutil.disk_usage(ARCHIVE_DIR).free
    if free < MIN_FREE_BYTES:
        raise SystemExit(f"[磁盘熔断] 剩余空间 {free / 1024**3:.2f} GiB < 50 GiB 安全线，停止。")
    return free


def _write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, target)


def _resolve_start_dt(rec: dict) -> datetime:
    candidates = []
    for k in ("1d_first", "1m_first_in_1d_window"):
        v = rec.get(k)
        if v:
            candidates.append(datetime.fromisoformat(v).astimezone(SHANGHAI).replace(tzinfo=None))
    if not candidates:
        return datetime(2018, 1, 1, 0, 0, 0)
    earliest = min(candidates)
    if earliest <= datetime(2018, 1, 10):
        return datetime(2018, 1, 1, 0, 0, 0)
    return (earliest - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)


def _fetch_series(api: TqApi, symbol: str, dur_sec: int, start_dt: datetime, end_dt: datetime, adj_type=None, retries: int = 3) -> pd.DataFrame:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            kwargs = {"adj_type": adj_type} if adj_type is not None else {}
            df = api.get_kline_data_series(symbol, dur_sec, start_dt, end_dt, **kwargs)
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
            print(f"    [重试 {attempt}/{retries}] {symbol} dur={dur_sec} adj={adj_type}: {exc}", flush=True)
            time.sleep(2 * attempt)
    raise RuntimeError(f"下载失败 {symbol} dur={dur_sec}: {last_err}")


def _fetch_1m_by_year(api: TqApi, symbol: str, start_dt: datetime, out_file: Path, adj_type=None) -> pd.DataFrame:
    if out_file.is_file() and out_file.stat().st_size > 0:
        return pd.read_parquet(out_file)
    parts_dir = out_file.parent / f"_parts_1m_{adj_type or 'None'}"
    parts_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for yr in range(start_dt.year, END_DT.year + 1):
        pf = parts_dir / f"{yr}.parquet"
        if pf.is_file() and pf.stat().st_size > 0:
            pdf = pd.read_parquet(pf)
        else:
            ys = max(start_dt, datetime(yr, 1, 1, 0, 0, 0))
            ye = min(END_DT, datetime(yr, 12, 31, 23, 59, 59))
            if ys > ye:
                continue
            pdf = _fetch_series(api, symbol, 60, ys, ye, adj_type=adj_type)
            _write_parquet_atomic(pdf, pf)
        if len(pdf) > 0:
            frames.append(pdf)
    if not frames:
        return pd.DataFrame(columns=COLS)
    merged = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
    _write_parquet_atomic(merged, out_file)
    shutil.rmtree(parts_dir, ignore_errors=True)
    return merged


def _repair_1d_zeros_from_1m(df_1d: pd.DataFrame, df_1m: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """用当日 1m 修复日线 open/low=0.0 占位异常（仅当 high>0 且 close>0 且当日有 1m 时修补，全零空行则剔除）。"""
    if len(df_1d) == 0:
        return df_1d, 0
    bad_mask = (df_1d["open"] <= 0) | (df_1d["high"] <= 0) | (df_1d["low"] <= 0) | (df_1d["close"] <= 0)
    if not bad_mask.any():
        return df_1d, 0

    df_1d = df_1d.copy()
    m_dates = {}
    if len(df_1m) > 0:
        dt_s = pd.to_datetime(df_1m["datetime"], unit="ns", utc=True).dt.tz_convert("Asia/Shanghai").dt.date
        tmp_m = df_1m.assign(_d=dt_s)
        for d, grp in tmp_m.groupby("_d"):
            valid_g = grp[(grp["open"] > 0) & (grp["low"] > 0) & (grp["high"] > 0) & (grp["close"] > 0)]
            if len(valid_g) > 0:
                m_dates[d] = (
                    float(valid_g["open"].iloc[0]),
                    float(valid_g["high"].max()),
                    float(valid_g["low"].min()),
                    float(valid_g["close"].iloc[-1]),
                )

    repaired = 0
    drop_indices = []
    for idx in df_1d.index[bad_mask]:
        ns = int(df_1d.at[idx, "datetime"])
        d = (datetime.fromtimestamp(ns / 1e9, tz=timezone.utc) + timedelta(hours=8)).date()
        if d in m_dates:
            o, h, l, c = m_dates[d]
            if df_1d.at[idx, "open"] <= 0:
                df_1d.at[idx, "open"] = o
            if df_1d.at[idx, "high"] <= 0:
                df_1d.at[idx, "high"] = h
            if df_1d.at[idx, "low"] <= 0:
                df_1d.at[idx, "low"] = l
            if df_1d.at[idx, "close"] <= 0:
                df_1d.at[idx, "close"] = c
            repaired += 1
        elif df_1d.at[idx, "close"] <= 0:
            drop_indices.append(idx)

    if drop_indices:
        df_1d = df_1d.drop(index=drop_indices).reset_index(drop=True)
    return df_1d, repaired


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    OUT_SPOT.mkdir(parents=True, exist_ok=True)
    OUT_ETF.mkdir(parents=True, exist_ok=True)

    cred_file = PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt"
    user, pwd = resolve_credentials(default_file=cred_file)
    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)

    progress: dict = {"started_at": datetime.now(SHANGHAI).isoformat(timespec="seconds"), "spot_indices": {}, "broad_etfs": {}}

    try:
        # 1. 5 个宽基现货指数
        for idx, rec in enumerate(manifest["spot_indices"], 1):
            _check_disk_guard()
            sym = rec["symbol"]
            safe = sym.replace(".", "_")
            s_dir = OUT_SPOT / safe
            s_dir.mkdir(parents=True, exist_ok=True)
            start_dt = _resolve_start_dt(rec)
            print(f"[P3-现货指数 {idx}/{len(manifest['spot_indices'])}] {sym} (start={start_dt.date()})...", flush=True)

            stats = {"start_dt": start_dt.isoformat(), "tfs": {}}
            df_1m = _fetch_1m_by_year(api, sym, start_dt, s_dir / "1m.parquet", adj_type=None)
            stats["tfs"]["1m"] = {"rows": int(len(df_1m)), "bytes": (s_dir / "1m.parquet").stat().st_size if (s_dir / "1m.parquet").is_file() else 0}

            for tf, dur_sec in TIMEFRAMES_MID_HIGH:
                out_f = s_dir / f"{tf}.parquet"
                if out_f.is_file() and out_f.stat().st_size > 0:
                    df = pd.read_parquet(out_f)
                else:
                    df = _fetch_series(api, sym, dur_sec, start_dt, END_DT, adj_type=None)
                    if tf == "1d":
                        df, rep = _repair_1d_zeros_from_1m(df, df_1m)
                        if rep:
                            print(f"  -> {sym} 1d 修补零值行: {rep} 条", flush=True)
                    _write_parquet_atomic(df, out_f)
                stats["tfs"][tf] = {"rows": int(len(df)), "bytes": out_f.stat().st_size}
            progress["spot_indices"][sym] = stats

        # 2. 6 只宽基 ETF（adj_B + adj_None 双份）
        for idx, rec in enumerate(manifest["broad_etfs"], 1):
            _check_disk_guard()
            sym = rec["symbol"]
            safe = sym.replace(".", "_")
            start_dt = _resolve_start_dt(rec)
            print(f"[P3-宽基ETF {idx}/{len(manifest['broad_etfs'])}] {sym} (start={start_dt.date()}, 双复权)...", flush=True)

            etf_stats = {"start_dt": start_dt.isoformat(), "adj_variants": {}}
            for adj_tag, adj_val in [("adj_B", "B"), ("adj_None", None)]:
                e_dir = OUT_ETF / safe / adj_tag
                e_dir.mkdir(parents=True, exist_ok=True)
                v_stats = {}

                df_1m = _fetch_1m_by_year(api, sym, start_dt, e_dir / "1m.parquet", adj_type=adj_val)
                # 对 1m 也清理 <=0 占位异常
                if len(df_1m) > 0:
                    bad_1m = (df_1m["open"] <= 0) | (df_1m["high"] <= 0) | (df_1m["low"] <= 0) | (df_1m["close"] <= 0)
                    if bad_1m.any():
                        df_1m = df_1m[~bad_1m].reset_index(drop=True)
                        _write_parquet_atomic(df_1m, e_dir / "1m.parquet")
                v_stats["1m"] = {"rows": int(len(df_1m)), "bytes": (e_dir / "1m.parquet").stat().st_size if (e_dir / "1m.parquet").is_file() else 0}

                for tf, dur_sec in TIMEFRAMES_MID_HIGH:
                    out_f = e_dir / f"{tf}.parquet"
                    if out_f.is_file() and out_f.stat().st_size > 0:
                        df = pd.read_parquet(out_f)
                    else:
                        df = _fetch_series(api, sym, dur_sec, start_dt, END_DT, adj_type=adj_val)
                        if tf == "1d":
                            df, rep = _repair_1d_zeros_from_1m(df, df_1m)
                            if rep:
                                print(f"  -> {sym} ({adj_tag}) 1d 用 1m 修补零值行: {rep} 条", flush=True)
                        _write_parquet_atomic(df, out_f)
                    min_p = float(df[["open", "high", "low", "close"]].min().min()) if len(df) > 0 else None
                    v_stats[tf] = {"rows": int(len(df)), "min_price": min_p, "bytes": out_f.stat().st_size}
                etf_stats["adj_variants"][adj_tag] = v_stats

            progress["broad_etfs"][sym] = etf_stats
            progress["updated_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
            PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")

        progress["finished_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
        PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[P3 全部完成]", flush=True)
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())
