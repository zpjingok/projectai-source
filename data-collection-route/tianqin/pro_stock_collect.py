#!/usr/bin/env python3
"""Batch S1/S2 A股历史数据采集脚本（仅拉取 5m + 1d，后复权 B + 不复权 1d 双轨落盘）。"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from tqsdk import TqApi, TqAuth

STOCKS_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive" / "stocks"
ADJ_B_DIR = STOCKS_DIR / "adj_B"
ADJ_NONE_DIR = STOCKS_DIR / "adj_None"
MANIFEST_DIR = STOCKS_DIR / "manifests"

MIN_FREE_GIB = 50.0


def _check_disk() -> float:
    free_gib = shutil.disk_usage(PROJECT_ROOT).free / (1024 ** 3)
    if free_gib < MIN_FREE_GIB:
        raise RuntimeError(f"磁盘剩余空间不足: {free_gib:.1f} GiB < {MIN_FREE_GIB} GiB")
    return free_gib


def _symbol_safe(sym: str) -> str:
    return sym.replace(".", "_")


def _save_parquet(df: pd.DataFrame, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    if df is None or df.empty:
        return 0
    df = df.copy()
    if "datetime" in df.columns:
        df = df.drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(path)
    return len(df)


def run_batch(manifest_path: Path, progress_path: Path, start_dt: date, end_dt: date, limit: int | None = None) -> None:
    free_gib = _check_disk()
    symbols: list[str] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if limit is not None:
        symbols = symbols[:limit]

    u, p = resolve_credentials()
    api = TqApi(auth=TqAuth(u, p))

    progress = {
        "manifest": str(manifest_path.name),
        "total": len(symbols),
        "done": 0,
        "skipped": 0,
        "failed": [],
        "updated_at": "",
        "free_gib": round(free_gib, 1),
    }

    t0 = time.time()
    try:
        for idx, sym in enumerate(symbols, 1):
            safe = _symbol_safe(sym)
            p_5m_b = ADJ_B_DIR / safe / "5m.parquet"
            p_1d_b = ADJ_B_DIR / safe / "1d.parquet"
            p_1d_n = ADJ_NONE_DIR / safe / "1d.parquet"

            if p_5m_b.is_file() and p_1d_b.is_file() and p_1d_n.is_file():
                progress["done"] += 1
                progress["skipped"] += 1
                continue

            try:
                if not p_5m_b.is_file():
                    df_5m = api.get_kline_data_series(sym, 300, start_dt=start_dt, end_dt=end_dt, adj_type="B")
                    _save_parquet(df_5m, p_5m_b)

                if not p_1d_b.is_file():
                    df_1d_b = api.get_kline_data_series(sym, 86400, start_dt=start_dt, end_dt=end_dt, adj_type="B")
                    _save_parquet(df_1d_b, p_1d_b)

                if not p_1d_n.is_file():
                    df_1d_n = api.get_kline_data_series(sym, 86400, start_dt=start_dt, end_dt=end_dt, adj_type=None)
                    _save_parquet(df_1d_n, p_1d_n)

                progress["done"] += 1
            except Exception as exc:
                progress["failed"].append({"symbol": sym, "error": f"{type(exc).__name__}: {exc}"})

            if idx % 20 == 0 or idx == len(symbols):
                progress["updated_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
                progress["elapsed_sec"] = round(time.time() - t0, 1)
                progress["free_gib"] = round(shutil.disk_usage(PROJECT_ROOT).free / (1024 ** 3), 1)
                progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
                print(
                    f"[{idx}/{len(symbols)}] done={progress['done']} skipped={progress['skipped']} "
                    f"failed={len(progress['failed'])} elapsed={progress['elapsed_sec']}s free={progress['free_gib']}GiB",
                    flush=True,
                )
    finally:
        api.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DIR / "batch_s1_symbols.json")
    parser.add_argument("--progress", type=Path, default=MANIFEST_DIR / "s1_progress.json")
    parser.add_argument("--start", type=str, default="2018-01-02")
    parser.add_argument("--end", type=str, default=datetime.now(SHANGHAI).strftime("%Y-%m-%d"))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    run_batch(
        manifest_path=args.manifest,
        progress_path=args.progress,
        start_dt=date.fromisoformat(args.start),
        end_dt=date.fromisoformat(args.end),
        limit=args.limit,
    )


if __name__ == "__main__":
    main()
