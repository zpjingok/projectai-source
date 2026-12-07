#!/usr/bin/env python3
"""第3步：基于 P1 落盘的 1m 母本离线合成真交易分钟等长 K 线（session_bars/），消除 10m 残根与 240m 假钟点。"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
RAW_FUTURES_DIR = ARCHIVE_DIR / "raw_tq" / "futures_index"
OUT_SESSION_DIR = ARCHIVE_DIR / "session_bars" / "futures_index"
MANIFEST_PATH = ARCHIVE_DIR / "manifests" / "session_bars_manifest.json"

TARGET_MINS = [10, 30, 60, 120, 240]


def _assign_trading_session_ids(dt_ns: np.ndarray) -> np.ndarray:
    """按日盘收盘后 (>= 4h 休市且前一根在北京时间 08:00~16:00) 切分交易日 ID。"""
    n = len(dt_ns)
    if n == 0:
        return np.empty(0, dtype=np.int64)
    sec = dt_ns // 1_000_000_000
    # 北京时间当日分钟数 (UTC + 8h)
    bj_sec = sec + 8 * 3600
    bj_mod_min = (bj_sec % 86400) // 60

    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]

    # 新交易日边界：间隔 >= 4 小时 (14400s) 且前一根处于日盘时段 [08:00, 16:00] (480~960分钟)
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    return np.cumsum(is_new_day.astype(np.int64))


def _aggregate_session_bars(df_1m: pd.DataFrame, n_min: int) -> pd.DataFrame:
    dt_ns = df_1m["datetime"].to_numpy(dtype=np.int64)
    session_ids = _assign_trading_session_ids(dt_ns)

    # 每个交易日内部连续计数 0, 1, 2, ...
    _, counts = np.unique(session_ids, return_counts=True)
    # 快速向量化生成日内序号
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    bucket_in_day = intra_idx // n_min

    # 全局唯一桶 ID
    group_key = session_ids * 100000 + bucket_in_day

    df_work = df_1m.assign(_g=group_key)
    agg = df_work.groupby("_g", sort=True).agg(
        datetime=("datetime", "first"),
        last_bar_ns=("datetime", "last"),
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        open_oi=("open_oi", "first"),
        close_oi=("close_oi", "last"),
        bar_minutes=("datetime", "count"),
    ).reset_index(drop=True)

    agg["open_ts"] = (agg["datetime"] // 1_000_000_000).astype("int64")
    agg["close_ts"] = ((agg["last_bar_ns"] // 1_000_000_000) + 60).astype("int64")
    agg["bar_minutes"] = agg["bar_minutes"].astype("int32")

    cols = [
        "datetime", "open_ts", "close_ts", "bar_minutes",
        "open", "high", "low", "close", "volume", "open_oi", "close_oi",
    ]
    return agg[cols]


def _write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, target)


def main() -> int:
    OUT_SESSION_DIR.mkdir(parents=True, exist_ok=True)
    sym_dirs = sorted([d for d in RAW_FUTURES_DIR.iterdir() if d.is_dir()])
    summary = {"generated_at": datetime.now(SHANGHAI).isoformat(timespec="seconds"), "symbols": {}}

    for idx, s_dir in enumerate(sym_dirs, 1):
        f_1m = s_dir / "1m.parquet"
        if not f_1m.is_file():
            continue
        t0 = time.time()
        df_1m = pd.read_parquet(f_1m).sort_values("datetime").reset_index(drop=True)
        out_dir = OUT_SESSION_DIR / s_dir.name
        out_dir.mkdir(parents=True, exist_ok=True)

        sym_stat = {"1m_rows": int(len(df_1m)), "tfs": {}}
        for m in TARGET_MINS:
            tf = f"{m}m"
            out_f = out_dir / f"{tf}.parquet"
            agg = _aggregate_session_bars(df_1m, m)
            _write_parquet_atomic(agg, out_f)
            full_ratio = float((agg["bar_minutes"] == m).mean()) if len(agg) > 0 else 0.0
            sym_stat["tfs"][tf] = {
                "rows": int(len(agg)),
                "full_length_ratio": round(full_ratio, 4),
                "bytes": out_f.stat().st_size,
            }
        summary["symbols"][s_dir.name] = sym_stat
        print(f"[SessionBars {idx}/{len(sym_dirs)}] {s_dir.name} ({len(df_1m):,} 1m) -> 5个周期合成完成 ({time.time()-t0:.1f}s)", flush=True)

    MANIFEST_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SessionBars 全部完成] 清单: {MANIFEST_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
