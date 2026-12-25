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

from session_bars_core import (
    PRE20_CUTOFF_UTC_SEC,
    SESSION_BAR_MINUTES as TARGET_MINS,
    aggregate_df_to_session_bars as _aggregate_session_bars,
    assign_trading_session_ids as _assign_trading_session_ids,
    incremental_update_session_bars as _incremental_update_session_bars,
    write_parquet_guarded,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
RAW_FUTURES_DIR = ARCHIVE_DIR / "raw_tq" / "futures_index"
OUT_SESSION_DIR = ARCHIVE_DIR / "session_bars" / "futures_index"
MANIFEST_PATH = ARCHIVE_DIR / "manifests" / "session_bars_manifest.json"


def _write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    write_parquet_guarded(df, target, enforce_pre20_prefix=True, is_contract_dir=False)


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
            existing_sb = pd.read_parquet(out_f) if (out_f.is_file() and out_f.stat().st_size > 0) else None
            agg = _incremental_update_session_bars(
                existing_sb,
                df_1m,
                m,
                sub_minutes=1,
                rollback_trading_days=2,
                min_rollback_utc_sec=PRE20_CUTOFF_UTC_SEC,
            )
            _write_parquet_atomic(agg, out_f)
            full_ratio = float((agg["bar_minutes"] == m).mean()) if len(agg) > 0 else 0.0
            sym_stat["tfs"][tf] = {
                "rows": int(len(agg)),
                "full_length_ratio": round(full_ratio, 4),
                "bytes": out_f.stat().st_size,
            }
        summary["symbols"][s_dir.name] = sym_stat
        print(f"[SessionBars {idx}/{len(sym_dirs)}] {s_dir.name} ({len(df_1m):,} 1m) -> {len(TARGET_MINS)}个周期合成完成 ({time.time()-t0:.1f}s)", flush=True)

    MANIFEST_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SessionBars 全部完成] 清单: {MANIFEST_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
