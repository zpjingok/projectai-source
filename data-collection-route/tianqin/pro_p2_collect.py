#!/usr/bin/env python3
"""P2：天勤专业版 37 品种 KQ.m@ 主力连续 + 历任具体主力合约 K 线采集（Parquet zstd + 十年同名分段隔离 + 断点续传 + 50GiB 熔断）。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from session_bars_core import (
    ATOMIC_FUTURES_NATIVE_TFS,
    DEFAULT_MAX_GENERATION_GAP_DAYS,
    is_frozen_pre20_contract_dir,
    strip_cross_decade_backfill,
    write_parquet_guarded,
)

ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
MANIFEST_PATH = ARCHIVE_DIR / "manifests" / "p0_earliest_manifest.json"
CONT_QUOTES_DIR = ARCHIVE_DIR / "manifests" / "cont_quotes"
OUT_CONT_M = ARCHIVE_DIR / "raw_tq" / "futures_main_cont"
OUT_CONTRACTS = ARCHIVE_DIR / "raw_tq" / "futures_contracts"
PROGRESS_PATH = ARCHIVE_DIR / "manifests" / "p2_progress.json"

MIN_FREE_BYTES = 50 * 1024**3
END_DT = datetime(2026, 12, 6, 0, 0, 0)
COLS = ["datetime", "open", "high", "low", "close", "volume", "open_oi", "close_oi"]

CONT_M_TFS = [
    ("1d", 86400),
    ("5m", 300),
]

CONTRACT_TFS = list(ATOMIC_FUTURES_NATIVE_TFS)


def _safe_sym(symbol: str) -> str:
    return symbol.replace("KQ.i@", "").replace(".", "_")


def _resolve_start_dt(rec: dict) -> datetime:
    candidates = []
    for k in ("1d_first", "1m_first_in_1d_window"):
        v = rec.get(k)
        if v:
            candidates.append(datetime.fromisoformat(v).astimezone(SHANGHAI).replace(tzinfo=None))
    if not candidates:
        return datetime(2016, 1, 1, 0, 0, 0)
    earliest = min(candidates)
    if earliest <= datetime(2016, 1, 10):
        return datetime(2016, 1, 1, 0, 0, 0)
    return (earliest - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)


def _check_disk_guard() -> int:
    free = shutil.disk_usage(ARCHIVE_DIR).free
    if free < MIN_FREE_BYTES:
        raise SystemExit(f"[磁盘熔断] 剩余空间 {free / 1024**3:.2f} GiB < 50 GiB 安全线，停止。")
    return free


def _write_parquet_atomic(df: pd.DataFrame, target: Path, *, is_contract_dir: bool = False) -> None:
    write_parquet_guarded(df, target, enforce_pre20_prefix=True, is_contract_dir=is_contract_dir)


def _fetch_safe(api: Any, symbol: str, dur_sec: int, start_dt: datetime, end_dt: datetime, retries: int = 2) -> tuple[pd.DataFrame | None, str | None]:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            df = api.get_kline_data_series(symbol, dur_sec, start_dt, end_dt)
            if df is None or len(df) == 0:
                return pd.DataFrame(columns=COLS), None
            clean = df.dropna(subset=["close"]).copy()
            if len(clean) == 0:
                return pd.DataFrame(columns=COLS), None
            for c in COLS:
                if c not in clean.columns:
                    clean[c] = 0.0
            clean = clean[COLS].drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
            clean["datetime"] = clean["datetime"].astype("int64")
            return clean, None
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            # 合约不存在直接返回，不无谓重试
            if "non-existent instrument" in last_err:
                return None, last_err
            time.sleep(1.5 * attempt)
    return None, last_err


def _extract_contract_windows(cq_file: Path) -> list[dict]:
    """按时间序列合并同一合约主力区间，若同名合约间隔 > 365 天（如郑商所10年周期）则拆分为独立实例。"""
    recs = json.loads(cq_file.read_text(encoding="utf-8"))
    segments: dict[str, list[tuple[datetime, datetime]]] = {}
    for r in recs:
        d_str = str(r.get("date", ""))[:10]
        if d_str < "2016-01-01":
            continue
        dt = datetime.strptime(d_str, "%Y-%m-%d")
        contract = None
        for k, v in r.items():
            if k != "date" and v:
                contract = str(v).strip()
                break
        if not contract:
            continue
        lst = segments.setdefault(contract, [])
        if not lst or (dt - lst[-1][1]).days > 365:
            lst.append((dt, dt))
        else:
            lst[-1] = (lst[-1][0], dt)

    windows = []
    for contract, spans in segments.items():
        for s_dt, e_dt in spans:
            win_s = max(datetime(2015, 10, 1), s_dt - timedelta(days=90))
            win_e = min(END_DT, e_dt + timedelta(days=15))
            tag = contract if len(spans) == 1 else f"{contract}__{s_dt.year}"
            windows.append({
                "contract": contract,
                "tag": tag,
                "dom_start": s_dt.strftime("%Y-%m-%d"),
                "dom_end": e_dt.strftime("%Y-%m-%d"),
                "win_start": win_s,
                "win_end": win_e,
            })
    windows.sort(key=lambda x: (x["dom_start"], x["contract"]))
    return windows


def main() -> int:
    from tqsdk import TqApi, TqAuth

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    futures = manifest["futures"]
    OUT_CONT_M.mkdir(parents=True, exist_ok=True)
    OUT_CONTRACTS.mkdir(parents=True, exist_ok=True)

    cred_file = PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt"
    user, pwd = resolve_credentials(default_file=cred_file)
    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)

    progress = json.loads(PROGRESS_PATH.read_text(encoding="utf-8")) if PROGRESS_PATH.is_file() else {}
    progress.setdefault("started_at", datetime.now(SHANGHAI).isoformat(timespec="seconds"))
    progress.setdefault("cont_m", {})
    progress.setdefault("contracts_by_symbol", {})

    try:
        # Step 1: KQ.m@ 主力连续
        for idx, rec in enumerate(futures, 1):
            _check_disk_guard()
            sym = rec["symbol"]
            safe = _safe_sym(sym)
            m_sym = sym.replace("KQ.i@", "KQ.m@")
            m_dir = OUT_CONT_M / safe
            m_dir.mkdir(parents=True, exist_ok=True)
            start_dt = _resolve_start_dt(rec)

            done_all = all((m_dir / f"{tf}.parquet").is_file() and (m_dir / f"{tf}.parquet").stat().st_size > 0 for tf, _ in CONT_M_TFS)
            if done_all and sym in progress["cont_m"]:
                continue

            print(f"[P2-KQ.m {idx}/{len(futures)}] {m_sym}...", flush=True)
            tf_stats = {}
            for tf, dur_sec in CONT_M_TFS:
                out_f = m_dir / f"{tf}.parquet"
                if out_f.is_file() and out_f.stat().st_size > 0:
                    tf_stats[tf] = {"skipped": True, "bytes": out_f.stat().st_size}
                    continue
                df, err = _fetch_safe(api, m_sym, dur_sec, start_dt, END_DT)
                if err:
                    tf_stats[tf] = {"error": err}
                elif df is not None and len(df) > 0:
                    _write_parquet_atomic(df, out_f)
                    tf_stats[tf] = {"rows": int(len(df)), "bytes": out_f.stat().st_size}
                else:
                    tf_stats[tf] = {"rows": 0}
            progress["cont_m"][sym] = tf_stats
            progress["updated_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
            PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")

        # Step 2: 具体主力月份合约
        for idx, rec in enumerate(futures, 1):
            free_b = _check_disk_guard()
            sym = rec["symbol"]
            safe = _safe_sym(sym)
            cq_file = CONT_QUOTES_DIR / f"{safe}.json"
            if not cq_file.is_file():
                continue
            windows = _extract_contract_windows(cq_file)
            sym_c_dir = OUT_CONTRACTS / safe
            sym_c_dir.mkdir(parents=True, exist_ok=True)

            sym_rec = progress["contracts_by_symbol"].setdefault(sym, {})
            print(f"[P2-具体合约 {idx}/{len(futures)}] {sym}: 共 {len(windows)} 个合约实例 (free={free_b/1024**3:.1f} GiB)", flush=True)

            ok_cnt = 0
            err_cnt = 0
            for w in windows:
                tag = w["tag"]
                c_sym = w["contract"]
                c_dir = sym_c_dir / tag.replace(".", "_")
                marker = c_dir / "_done.json"
                frozen, frozen_reason = is_frozen_pre20_contract_dir(c_dir)
                if frozen:
                    print(f"    [SKIP_FROZEN P2] {c_dir.name}: {frozen_reason}", flush=True)
                    ok_cnt += 1
                    continue
                if marker.is_file():
                    ok_cnt += 1
                    continue

                c_dir.mkdir(parents=True, exist_ok=True)
                c_stats = {
                    "contract": c_sym,
                    "dom_start": w["dom_start"],
                    "dom_end": w["dom_end"],
                    "win_start": w["win_start"].strftime("%Y-%m-%d"),
                    "win_end": w["win_end"].strftime("%Y-%m-%d"),
                    "tfs": {},
                }
                had_fatal_nonexist = False
                for tf, dur_sec in CONTRACT_TFS:
                    out_f = c_dir / f"{tf}.parquet"
                    if out_f.is_file() and out_f.stat().st_size > 0:
                        c_stats["tfs"][tf] = {"skipped": True}
                        continue
                    df, err = _fetch_safe(api, c_sym, dur_sec, w["win_start"], w["win_end"])
                    if err:
                        c_stats["tfs"][tf] = {"error": err}
                        if "non-existent instrument" in err:
                            had_fatal_nonexist = True
                            break
                    elif df is not None and len(df) > 0:
                        df = strip_cross_decade_backfill(df, max_gap_days=DEFAULT_MAX_GENERATION_GAP_DAYS)
                        _write_parquet_atomic(df, out_f, is_contract_dir=True)
                        c_stats["tfs"][tf] = {"rows": int(len(df)), "bytes": out_f.stat().st_size}
                    else:
                        c_stats["tfs"][tf] = {"rows": 0}

                c_stats["nonexistent"] = had_fatal_nonexist
                marker.write_text(json.dumps(c_stats, ensure_ascii=False, indent=2), encoding="utf-8")
                if had_fatal_nonexist:
                    err_cnt += 1
                else:
                    ok_cnt += 1

            sym_rec["total"] = len(windows)
            sym_rec["ok"] = ok_cnt
            sym_rec["nonexistent_or_err"] = err_cnt
            progress["updated_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
            PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  -> {sym} 完成: ok={ok_cnt}, 缺失/无={err_cnt}", flush=True)

        progress["finished_at"] = datetime.now(SHANGHAI).isoformat(timespec="seconds")
        PROGRESS_PATH.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[P2 全部完成]", flush=True)
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())
