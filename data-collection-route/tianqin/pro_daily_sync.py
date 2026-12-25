#!/usr/bin/env python3
"""天勤专业版日终增量同步器（唯一底层数据源 market-data/tq-pro-archive/）。

功能（Stage C1 规范版）：
1. 原生采集严格收缩为不可约原子周期：futures_index 与 futures_contracts 仅采 ("1d", "5m", "3m", "1m")，
   主力连续仅采 ("1d", "5m")，现货指数仅采 ("1d", "5m", "1m")；停止对 raw_tq 下 >=10m 墙钟周期的增量更新。
2. 基于最新 1m（单合约无 1m 时依次回退 5m / 3m）母本，按至少回退 2 个完整交易日夜盘首棒（且硬钳位 >=2020-01-01）
   一步增量重算 session_bars/{futures_index,futures_contracts}/ 全 6 档日内周期（10m/15m/30m/60m/120m/240m）。
3. 双防线堵死郑商所 3 位代码 10 年跨代混装：入口剥离 >365 天倒补段 + 拒绝跨代合并 + 路由至 <EXCH_CONTRACT>__<YYYY>。
4. 硬锁护栏：已完结 <2020 单合约目录强制 SKIP_FROZEN；连续序列 <2020 前缀行数与字节值 100% 守恒校验。
"""
from __future__ import annotations

import argparse
import json
import os
import re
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
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from session_bars_core import (
    ATOMIC_FUTURES_NATIVE_TFS,
    DEFAULT_MAX_GENERATION_GAP_DAYS,
    PRE20_CLAMP_BJ_NAIVE_DT,
    PRE20_CUTOFF_UTC_SEC,
    SESSION_BAR_MINUTES,
    assert_no_cross_decade_merge,
    assert_not_frozen_contract_dir,
    incremental_update_session_bars,
    is_frozen_pre20_contract_dir,
    prod_dir_from_contract,
    resolve_contract_storage_dir,
    strip_cross_decade_backfill,
    write_parquet_guarded,
)

CREDENTIAL_CANDIDATES = (
    PROJECT_ROOT / "data-collection-route" / "tianqin.txt",
    TIANQIN_DIR / "tianqin.txt",
    PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt",
    TIANQIN_DIR / "新建文本文档.txt",
)


def _resolve_pro_creds() -> tuple[str, str]:
    for cand in CREDENTIAL_CANDIDATES:
        if cand.is_file():
            return resolve_credentials(credentials_file=cand)
    return resolve_credentials()

ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
MANIFEST_P0 = ARCHIVE_DIR / "manifests" / "p0_earliest_manifest.json"
INDEX_SCOPE_PATH = TIANQIN_DIR / "index_scope.json"
OUT_SYNC_MANIFEST = ARCHIVE_DIR / "manifests" / "pro_daily_sync_manifest.json"

RAW_INDEX_DIR = ARCHIVE_DIR / "raw_tq" / "futures_index"
RAW_MAIN_CONT_DIR = ARCHIVE_DIR / "raw_tq" / "futures_main_cont"
RAW_CONTRACTS_DIR = ARCHIVE_DIR / "raw_tq" / "futures_contracts"
RAW_SPOT_DIR = ARCHIVE_DIR / "raw_tq" / "spot_indices"
SESSION_INDEX_DIR = ARCHIVE_DIR / "session_bars" / "futures_index"
SESSION_CONTRACTS_DIR = ARCHIVE_DIR / "session_bars" / "futures_contracts"

MIN_FREE_BYTES = 50 * 1024**3
FUTURES_COLS = ["datetime", "open", "high", "low", "close", "volume", "open_oi", "close_oi"]
SPOT_COLS = ["datetime", "open", "high", "low", "close", "volume"]

INDEX_NATIVE_TFS: tuple[tuple[str, int], ...] = ATOMIC_FUTURES_NATIVE_TFS
CONTRACT_NATIVE_TFS: tuple[tuple[str, int], ...] = ATOMIC_FUTURES_NATIVE_TFS
MAIN_CONT_NATIVE_TFS: tuple[tuple[str, int], ...] = (
    ("1d", 86400),
    ("5m", 300),
)
SPOT_NATIVE_TFS: tuple[tuple[str, int], ...] = (
    ("1d", 86400),
    ("5m", 300),
    ("1m", 60),
)


def _safe_sym(symbol: str) -> str:
    return symbol.replace("KQ.i@", "").replace("KQ.m@", "").replace(".", "_")


def _prod_dir_from_contract(contract_symbol: str) -> str:
    """Map e.g. 'DCE.p2701' -> 'DCE_p', 'CZCE.OI701' -> 'CZCE_OI', 'CFFEX.IM2612' -> 'CFFEX_IM'."""
    return prod_dir_from_contract(contract_symbol)


def _check_disk_guard() -> int:
    free = shutil.disk_usage(ARCHIVE_DIR).free
    if free < MIN_FREE_BYTES:
        raise SystemExit(f"[磁盘熔断] 剩余空间 {free / 1024**3:.2f} GiB < 50 GiB 安全线，停止。")
    return free


def _write_parquet_atomic(
    df: pd.DataFrame,
    target: Path,
    *,
    enforce_pre20_prefix: bool = True,
    is_contract_dir: bool = False,
) -> None:
    write_parquet_guarded(
        df,
        target,
        enforce_pre20_prefix=enforce_pre20_prefix,
        is_contract_dir=is_contract_dir,
    )


def _read_existing_parquet(path: Path, cols: list[str]) -> pd.DataFrame:
    if not path.is_file() or path.stat().st_size == 0:
        return pd.DataFrame(columns=cols)
    df = pd.read_parquet(path)
    for c in cols:
        if c not in df.columns:
            df[c] = 0.0
    return df[cols].copy()


def _last_bj_naive_dt(df: pd.DataFrame) -> datetime | None:
    if df.empty:
        return None
    val = int(df["datetime"].iloc[-1])
    sec = val // 1_000_000_000 if abs(val) >= 10**15 else val
    return datetime.fromtimestamp(sec, tz=SHANGHAI).replace(tzinfo=None)


def _fetch_range(
    api: Any,
    symbol: str,
    dur_sec: int,
    start_dt: datetime,
    end_dt: datetime,
    cols: list[str],
    retries: int = 3,
) -> pd.DataFrame | None:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            df = api.get_kline_data_series(symbol, dur_sec, start_dt, end_dt)
            if df is None or len(df) == 0:
                return pd.DataFrame(columns=cols)
            clean = df.dropna(subset=["close"]).copy()
            if clean.empty:
                return pd.DataFrame(columns=cols)
            for c in cols:
                if c not in clean.columns:
                    clean[c] = 0.0
            clean = clean[cols].drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
            clean["datetime"] = clean["datetime"].astype("int64")
            return clean
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if "non-existent instrument" in last_err:
                return None
            print(f"    [重试 {attempt}/{retries}] {symbol} dur={dur_sec}: {last_err}", flush=True)
            time.sleep(1.5 * attempt)
    print(f"    [跳过失败] {symbol} dur={dur_sec}: {last_err}", flush=True)
    return None


def _sync_parquet_incremental(
    api: Any,
    symbol: str,
    tf_name: str,
    dur_sec: int,
    target_path: Path,
    end_dt: datetime,
    cols: list[str],
    default_lookback_days: int = 180,
    overlap_days: int = 3,
    *,
    is_contract: bool = False,
    enforce_pre20_prefix: bool = True,
    max_gap_days: int = DEFAULT_MAX_GENERATION_GAP_DAYS,
) -> tuple[pd.DataFrame, int]:
    """Incrementally fetch missing tail and atomically merge into target_path with C1 guards."""
    if is_contract:
        assert_not_frozen_contract_dir(target_path.parent)

    existing = _read_existing_parquet(target_path, cols)
    last_dt = _last_bj_naive_dt(existing)
    if last_dt is not None:
        start_dt = (last_dt - timedelta(days=overlap_days)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        start_dt = (end_dt - timedelta(days=default_lookback_days)).replace(hour=0, minute=0, second=0, microsecond=0)

    # Hard clamp incremental overlap >= 2020-01-01 00:00:00 UTC (08:00 Beijing) on existing continuous series
    if enforce_pre20_prefix and not existing.empty and start_dt < PRE20_CLAMP_BJ_NAIVE_DT:
        start_dt = PRE20_CLAMP_BJ_NAIVE_DT

    if start_dt > end_dt:
        return existing, 0

    delta = _fetch_range(api, symbol, dur_sec, start_dt, end_dt, cols=cols)
    if delta is None or delta.empty:
        return existing, 0

    if is_contract:
        delta = strip_cross_decade_backfill(delta, max_gap_days=max_gap_days)
        assert_no_cross_decade_merge(
            existing, delta, max_gap_days=max_gap_days, target_label=str(target_path)
        )

    prev_len = len(existing)
    if existing.empty:
        merged = delta
    else:
        merged = (
            pd.concat([existing, delta], ignore_index=True)
            .drop_duplicates(subset=["datetime"], keep="last")
            .sort_values("datetime")
            .reset_index(drop=True)
        )
    merged["datetime"] = merged["datetime"].astype("int64")
    _write_parquet_atomic(
        merged,
        target_path,
        enforce_pre20_prefix=enforce_pre20_prefix,
        is_contract_dir=is_contract,
    )
    return merged, max(0, len(merged) - prev_len)


def _rebuild_session_bars_from_df(
    df_sub: pd.DataFrame,
    out_dir: Path,
    sub_minutes: int = 1,
    *,
    rollback_trading_days: int = 2,
    enforce_pre20_prefix: bool = True,
    is_contract_dir: bool = False,
) -> dict[str, int]:
    """Incrementally update all 6 session_bars timeframes (10m..240m) via >=2-trading-day rollback."""
    if is_contract_dir:
        assert_not_frozen_contract_dir(out_dir)
    if df_sub.empty:
        return {}
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for m in SESSION_BAR_MINUTES:
        if m <= sub_minutes or (m % sub_minutes) != 0:
            continue
        target = out_dir / f"{m}m.parquet"
        existing_sb = pd.read_parquet(target) if (target.is_file() and target.stat().st_size > 0) else None
        agg = incremental_update_session_bars(
            existing_sb,
            df_sub,
            m,
            sub_minutes=sub_minutes,
            rollback_trading_days=rollback_trading_days,
            min_rollback_utc_sec=PRE20_CUTOFF_UTC_SEC,
        )
        _write_parquet_atomic(
            agg,
            target,
            enforce_pre20_prefix=enforce_pre20_prefix,
            is_contract_dir=is_contract_dir,
        )
        counts[f"{m}m"] = int(len(agg))
    return counts


def _resolve_active_main_contracts(api: Any, index_symbols: list[str]) -> dict[str, str]:
    """Query TqApi for each product's current active main contract via KQ.m@."""
    mapping: dict[str, str] = {}
    quotes = {}
    for idx_sym in index_symbols:
        m_sym = idx_sym.replace("KQ.i@", "KQ.m@")
        try:
            quotes[idx_sym] = api.get_quote(m_sym)
        except Exception:
            pass
    deadline = time.time() + 10.0
    while time.time() < deadline:
        ready = sum(1 for q in quotes.values() if getattr(q, "underlying_symbol", ""))
        if ready >= len(quotes):
            break
        api.wait_update(deadline=time.time() + 1.0)
    for idx_sym, q in quotes.items():
        u = str(getattr(q, "underlying_symbol", "") or "").strip()
        if u:
            mapping[idx_sym] = u
    return mapping


LIVE_STATE_BARS_DIR = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market" / "bars"


def _live_json_to_df(bar_json_path: Path, cols: list[str]) -> pd.DataFrame:
    """Convert completed bars in tianqin-live-market JSON into raw_tq UTC-ns Parquet DataFrame."""
    if not bar_json_path.is_file():
        return pd.DataFrame(columns=cols)
    payload = json.loads(bar_json_path.read_text(encoding="utf-8"))
    bars = payload.get("bars") or []
    rows = []
    for b in bars:
        if not isinstance(b, dict) or b.get("is_complete") is False:
            continue
        raw_ns = b.get("timestamp_ns")
        if raw_ns is not None and str(raw_ns).strip():
            dt_ns = int(raw_ns)
        elif b.get("time") is not None:
            dt_ns = (int(b["time"]) - 8 * 3600) * 1_000_000_000
        else:
            continue
        rec = {
            "datetime": dt_ns,
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": float(b.get("volume") or 0.0),
            "open_oi": float(b.get("open_interest") or 0.0),
            "close_oi": float(b.get("open_interest") or 0.0),
        }
        rows.append({c: rec.get(c, 0.0) for c in cols})
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows, columns=cols)
    df["datetime"] = df["datetime"].astype("int64")
    return df.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime").reset_index(drop=True)


def _merge_df_into_parquet(
    delta: pd.DataFrame,
    target_path: Path,
    cols: list[str],
    *,
    is_contract: bool = False,
    enforce_pre20_prefix: bool = True,
    max_gap_days: int = DEFAULT_MAX_GENERATION_GAP_DAYS,
) -> tuple[pd.DataFrame, int]:
    if is_contract:
        assert_not_frozen_contract_dir(target_path.parent)
    existing = _read_existing_parquet(target_path, cols)
    if delta.empty:
        return existing, 0
    if is_contract:
        delta = strip_cross_decade_backfill(delta, max_gap_days=max_gap_days)
        if delta.empty:
            return existing, 0
        assert_no_cross_decade_merge(
            existing, delta, max_gap_days=max_gap_days, target_label=str(target_path)
        )
    prev_len = len(existing)
    if existing.empty:
        merged = delta[cols].copy()
    else:
        merged = (
            pd.concat([existing, delta[cols]], ignore_index=True)
            .drop_duplicates(subset=["datetime"], keep="last")
            .sort_values("datetime")
            .reset_index(drop=True)
        )
    merged["datetime"] = merged["datetime"].astype("int64")
    _write_parquet_atomic(
        merged,
        target_path,
        enforce_pre20_prefix=enforce_pre20_prefix,
        is_contract_dir=is_contract,
    )
    return merged, max(0, len(merged) - prev_len)


def _sync_from_live_state(index_symbols: list[str], explicit_contracts: set[str], now_bj: datetime) -> dict[str, Any]:
    """Offline lossless catch-up: flush completed bars from runtime/state/tianqin-live-market into tq-pro-archive."""
    summary: dict[str, Any] = {
        "schema": "tq_pro_daily_sync_manifest/v1",
        "mode": "from_live_state",
        "synced_at": now_bj.isoformat(timespec="seconds"),
        "futures_index": {},
        "futures_contracts": {},
        "spot_indices": {},
    }
    for idx, sym in enumerate(index_symbols, 1):
        _check_disk_guard()
        s_dir_name = _safe_sym(sym)
        raw_dir = RAW_INDEX_DIR / s_dir_name
        live_sym_dir = LIVE_STATE_BARS_DIR / sym
        added_info: dict[str, int] = {}
        df_1m_latest = _read_existing_parquet(raw_dir / "1m.parquet", FUTURES_COLS)
        for tf_name, _ in INDEX_NATIVE_TFS:
            delta = _live_json_to_df(live_sym_dir / f"{tf_name}.json", FUTURES_COLS)
            merged, added = _merge_df_into_parquet(delta, raw_dir / f"{tf_name}.parquet", FUTURES_COLS)
            added_info[tf_name] = added
            if tf_name == "1m":
                df_1m_latest = merged
        sb_counts = _rebuild_session_bars_from_df(df_1m_latest, SESSION_INDEX_DIR / s_dir_name, sub_minutes=1)
        last_1m_dt = _last_bj_naive_dt(df_1m_latest)
        summary["futures_index"][sym] = {
            "dir": s_dir_name,
            "added_rows": added_info,
            "session_bars_rows": sb_counts,
            "last_1m": last_1m_dt.isoformat(timespec="seconds") if last_1m_dt else None,
        }
        print(
            f"  [LiveFlush Index {idx:02d}/{len(index_symbols)}] {sym:16s} +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d} last={last_1m_dt}",
            flush=True,
        )

    # Also flush any specific futures contracts present in live state or explicit_contracts
    live_contracts = set(explicit_contracts)
    if LIVE_STATE_BARS_DIR.is_dir():
        for d in LIVE_STATE_BARS_DIR.iterdir():
            if d.is_dir() and not d.name.startswith("KQ.") and re.match(r"^(CZCE|DCE|SHFE|INE|CFFEX|GFEX)\.[A-Za-z]+\d+$", d.name):
                live_contracts.add(d.name)
    for idx, c_sym in enumerate(sorted(live_contracts), 1):
        _check_disk_guard()
        live_c_dir = LIVE_STATE_BARS_DIR / c_sym
        deltas_by_tf: dict[str, pd.DataFrame] = {}
        df_hint: pd.DataFrame | None = None
        for tf_name, _ in CONTRACT_NATIVE_TFS:
            raw_delta = _live_json_to_df(live_c_dir / f"{tf_name}.json", FUTURES_COLS)
            cleaned_delta = strip_cross_decade_backfill(raw_delta, max_gap_days=DEFAULT_MAX_GENERATION_GAP_DAYS)
            deltas_by_tf[tf_name] = cleaned_delta
            if df_hint is None and not cleaned_delta.empty:
                df_hint = cleaned_delta

        prod_dir, c_dir_name, raw_c_dir = resolve_contract_storage_dir(
            RAW_CONTRACTS_DIR,
            c_sym,
            df_hint=df_hint,
            reference_dt=now_bj,
        )
        sb_c_dir = SESSION_CONTRACTS_DIR / prod_dir / c_dir_name

        frozen_raw, reason_raw = is_frozen_pre20_contract_dir(raw_c_dir)
        frozen_sb, reason_sb = is_frozen_pre20_contract_dir(sb_c_dir)
        if frozen_raw or frozen_sb:
            reason = reason_raw or reason_sb
            print(f"  [SKIP_FROZEN LiveFlush Contract] {c_sym:14s} dir={c_dir_name} reason={reason}", flush=True)
            summary["futures_contracts"][c_sym] = {
                "prod_dir": prod_dir,
                "dir": c_dir_name,
                "status": "SKIP_FROZEN",
                "reason": reason,
            }
            continue

        added_info = {}
        df_1m_c = _read_existing_parquet(raw_c_dir / "1m.parquet", FUTURES_COLS)
        df_5m_c = _read_existing_parquet(raw_c_dir / "5m.parquet", FUTURES_COLS)
        df_3m_c = _read_existing_parquet(raw_c_dir / "3m.parquet", FUTURES_COLS)
        for tf_name, _ in CONTRACT_NATIVE_TFS:
            delta = deltas_by_tf[tf_name]
            merged, added = _merge_df_into_parquet(
                delta,
                raw_c_dir / f"{tf_name}.parquet",
                FUTURES_COLS,
                is_contract=True,
                enforce_pre20_prefix=True,
            )
            added_info[tf_name] = added
            if tf_name == "1m":
                df_1m_c = merged
            elif tf_name == "5m":
                df_5m_c = merged
            elif tf_name == "3m":
                df_3m_c = merged
        if not df_1m_c.empty:
            sb_counts = _rebuild_session_bars_from_df(
                df_1m_c, sb_c_dir, sub_minutes=1, enforce_pre20_prefix=True, is_contract_dir=True
            )
            last_c_dt = _last_bj_naive_dt(df_1m_c)
        elif not df_5m_c.empty:
            sb_counts = _rebuild_session_bars_from_df(
                df_5m_c, sb_c_dir, sub_minutes=5, enforce_pre20_prefix=True, is_contract_dir=True
            )
            last_c_dt = _last_bj_naive_dt(df_5m_c)
        elif not df_3m_c.empty:
            sb_counts = _rebuild_session_bars_from_df(
                df_3m_c, sb_c_dir, sub_minutes=3, enforce_pre20_prefix=True, is_contract_dir=True
            )
            last_c_dt = _last_bj_naive_dt(df_3m_c)
        else:
            sb_counts = {}
            last_c_dt = None
        summary["futures_contracts"][c_sym] = {
            "prod_dir": prod_dir,
            "dir": c_dir_name,
            "added_rows": added_info,
            "session_bars_rows": sb_counts,
            "last_bar": last_c_dt.isoformat(timespec="seconds") if last_c_dt else None,
        }
        print(
            f"  [LiveFlush Contract {idx:02d}/{len(live_contracts)}] {c_sym:14s} ({c_dir_name}) +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d} last={last_c_dt}",
            flush=True,
        )

    # Flush spot indices if present in live state (e.g. SSE.000852)
    if LIVE_STATE_BARS_DIR.is_dir() and RAW_SPOT_DIR.is_dir():
        for d in sorted(LIVE_STATE_BARS_DIR.iterdir()):
            if not d.is_dir() or not d.name.startswith(("SSE.", "SZSE.")):
                continue
            s_dir = RAW_SPOT_DIR / _safe_sym(d.name)
            if not s_dir.is_dir():
                continue
            added_info = {}
            for tf_name, _ in SPOT_NATIVE_TFS:
                delta = _live_json_to_df(d / f"{tf_name}.json", SPOT_COLS)
                _, added = _merge_df_into_parquet(delta, s_dir / f"{tf_name}.parquet", SPOT_COLS)
                added_info[tf_name] = added
            summary["spot_indices"][d.name] = {"added_rows": added_info}
            print(f"  [LiveFlush Spot] {d.name:14s} +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d}", flush=True)

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="天勤专业版日终增量同步器 (tq-pro-archive)")
    parser.add_argument("--scope", choices=("core17", "all43", "all39", "all37"), default="core17", help="指数同步范围：core17（核心17期货品种）或 all43（全部43品种，含 RM/V/UR/SM/PS/EC；all39/all37 为向后兼容别名）")
    parser.add_argument("--from-live-state", action="store_true", help="离线模式：直接把 runtime/state/tianqin-live-market 已完结 K 线增量落盘进 tq-pro-archive 并重建 session_bars")
    parser.add_argument("--contracts", nargs="*", default=None, help="用户显式指定需要同步的具体合约列表（默认仅同步 index_scope.json 中启用的具体合约；传空表示不同步具体合约）")
    parser.add_argument("--all-main-contracts", action="store_true", help="【需 Pro 账号】自动解析并同步全部品种的当前主力具体单合约（默认关闭）")
    parser.add_argument("--index-only", action="store_true", help="仅同步指数合约，跳过全部具体单合约与主力连续")
    parser.add_argument("--skip-main-cont", action="store_true", help="跳过主力连续 KQ.m@ 同步")
    parser.add_argument("--skip-spot", action="store_true", help="跳过现货宽基指数同步")
    parser.add_argument("--end-date", default=None, help="截点日期 YYYY-MM-DD（默认明天00:00以含当日全量收盘）")
    args = parser.parse_args(argv)

    t0 = time.time()
    _check_disk_guard()

    p0 = json.loads(MANIFEST_P0.read_text(encoding="utf-8"))
    if args.scope == "core17":
        index_symbols = list(p0.get("existing_17_symbols") or [])
    else:
        index_symbols = [r["symbol"] for r in (p0.get("futures") or []) if r.get("symbol")]

    # Explicit enabled specific contracts from index_scope.json
    explicit_contracts: set[str] = set()
    if INDEX_SCOPE_PATH.is_file():
        sc = json.loads(INDEX_SCOPE_PATH.read_text(encoding="utf-8"))
        for prod in sc.get("products", []):
            if prod.get("enabled", True) and prod.get("series_kind") == "futures_contract":
                explicit_contracts.add(str(prod["symbol"]))

    now_bj = datetime.now(SHANGHAI)

    if args.from_live_state:
        print(f"[ProDailySync] 离线实时态落盘模式 scope={args.scope} ({len(index_symbols)} 指数)", flush=True)
        summary = _sync_from_live_state(index_symbols, explicit_contracts, now_bj)
        summary["elapsed_seconds"] = round(time.time() - t0, 2)
        OUT_SYNC_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        tmp_m = OUT_SYNC_MANIFEST.with_suffix(".tmp.json")
        tmp_m.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_m, OUT_SYNC_MANIFEST)
        print(f"[ProDailySync 完成] 耗时 {summary['elapsed_seconds']}s -> {OUT_SYNC_MANIFEST}", flush=True)
        return 0
    if args.end_date:
        end_dt = datetime.strptime(args.end_date, "%Y-%m-%d") + timedelta(days=1)
    else:
        end_dt = (now_bj + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)

    from tqsdk import TqApi, TqAuth
    user, pwd = _resolve_pro_creds()
    print(f"[ProDailySync] 启动 scope={args.scope} ({len(index_symbols)} 指数), end_dt={end_dt.isoformat()}", flush=True)

    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)
    summary: dict[str, Any] = {
        "schema": "tq_pro_daily_sync_manifest/v1",
        "synced_at": now_bj.isoformat(timespec="seconds"),
        "scope": args.scope,
        "end_dt": end_dt.isoformat(timespec="seconds"),
        "active_main_contracts": {},
        "futures_index": {},
        "futures_contracts": {},
        "spot_indices": {},
    }

    try:
        # 1. Discover current active main contracts via KQ.m@ ONLY when --all-main-contracts is explicitly requested
        active_main_map: dict[str, str] = {}
        if args.all_main_contracts and not args.index_only:
            active_main_map = _resolve_active_main_contracts(api, index_symbols)
            summary["active_main_contracts"] = active_main_map
            print(f"[ProDailySync] 解析当前主力合约: {len(active_main_map)}/{len(index_symbols)}", flush=True)

        # 2. Sync futures_index + rebuild session_bars/futures_index
        for idx, sym in enumerate(index_symbols, 1):
            _check_disk_guard()
            s_dir_name = _safe_sym(sym)
            raw_dir = RAW_INDEX_DIR / s_dir_name
            added_info: dict[str, int] = {}
            df_1m_latest = pd.DataFrame(columns=FUTURES_COLS)

            for tf_name, dur_sec in INDEX_NATIVE_TFS:
                df_merged, added = _sync_parquet_incremental(
                    api, sym, tf_name, dur_sec, raw_dir / f"{tf_name}.parquet", end_dt, FUTURES_COLS
                )
                added_info[tf_name] = added
                if tf_name == "1m":
                    df_1m_latest = df_merged

            sb_counts = _rebuild_session_bars_from_df(df_1m_latest, SESSION_INDEX_DIR / s_dir_name, sub_minutes=1)
            last_1m_dt = _last_bj_naive_dt(df_1m_latest)
            summary["futures_index"][sym] = {
                "dir": s_dir_name,
                "added_rows": added_info,
                "session_bars_rows": sb_counts,
                "last_1m": last_1m_dt.isoformat(timespec="seconds") if last_1m_dt else None,
            }
            print(
                f"  [Index {idx:02d}/{len(index_symbols)}] {sym:16s} +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d} last={last_1m_dt}",
                flush=True,
            )

            # Optional main_cont KQ.m@ (skipped under --index-only or --skip-main-cont)
            if not args.skip_main_cont and not args.index_only:
                m_sym = sym.replace("KQ.i@", "KQ.m@")
                mc_dir = RAW_MAIN_CONT_DIR / s_dir_name
                for tf_name, dur_sec in MAIN_CONT_NATIVE_TFS:
                    _sync_parquet_incremental(
                        api, m_sym, tf_name, dur_sec, mc_dir / f"{tf_name}.parquet", end_dt, FUTURES_COLS
                    )

        # 3. Sync specific contracts ONLY if explicitly specified by user (--contracts / index_scope.json / --all-main-contracts)
        if args.index_only:
            contracts_to_sync = []
        elif args.contracts is not None:
            contracts_to_sync = sorted(set(args.contracts) | set(active_main_map.values()))
        else:
            contracts_to_sync = sorted(set(explicit_contracts) | set(active_main_map.values()))
        if contracts_to_sync:
            print(f"[ProDailySync] 同步用户指定具体单合约 ({len(contracts_to_sync)} 个)...", flush=True)
        else:
            print("[ProDailySync] 已按设置跳过具体单合约同步（仅同步指数合约）", flush=True)
        for idx, c_sym in enumerate(contracts_to_sync, 1):
            _check_disk_guard()
            prod_dir, c_dir_name, raw_c_dir = resolve_contract_storage_dir(
                RAW_CONTRACTS_DIR,
                c_sym,
                reference_dt=end_dt,
            )
            sb_c_dir = SESSION_CONTRACTS_DIR / prod_dir / c_dir_name

            frozen_raw, reason_raw = is_frozen_pre20_contract_dir(raw_c_dir)
            frozen_sb, reason_sb = is_frozen_pre20_contract_dir(sb_c_dir)
            if frozen_raw or frozen_sb:
                reason = reason_raw or reason_sb
                print(f"  [SKIP_FROZEN Contract] {c_sym:16s} dir={c_dir_name} reason={reason}", flush=True)
                summary["futures_contracts"][c_sym] = {
                    "prod_dir": prod_dir,
                    "dir": c_dir_name,
                    "status": "SKIP_FROZEN",
                    "reason": reason,
                }
                continue

            added_info = {}
            df_1m_c = pd.DataFrame(columns=FUTURES_COLS)
            df_5m_c = pd.DataFrame(columns=FUTURES_COLS)
            df_3m_c = pd.DataFrame(columns=FUTURES_COLS)

            for tf_name, dur_sec in CONTRACT_NATIVE_TFS:
                df_merged, added = _sync_parquet_incremental(
                    api,
                    c_sym,
                    tf_name,
                    dur_sec,
                    raw_c_dir / f"{tf_name}.parquet",
                    end_dt,
                    FUTURES_COLS,
                    default_lookback_days=365,
                    is_contract=True,
                    enforce_pre20_prefix=True,
                )
                added_info[tf_name] = added
                if tf_name == "1m":
                    df_1m_c = df_merged
                elif tf_name == "5m":
                    df_5m_c = df_merged
                elif tf_name == "3m":
                    df_3m_c = df_merged

            if not df_1m_c.empty:
                sb_counts = _rebuild_session_bars_from_df(
                    df_1m_c, sb_c_dir, sub_minutes=1, enforce_pre20_prefix=True, is_contract_dir=True
                )
                last_c_dt = _last_bj_naive_dt(df_1m_c)
            elif not df_5m_c.empty:
                sb_counts = _rebuild_session_bars_from_df(
                    df_5m_c, sb_c_dir, sub_minutes=5, enforce_pre20_prefix=True, is_contract_dir=True
                )
                last_c_dt = _last_bj_naive_dt(df_5m_c)
            elif not df_3m_c.empty:
                sb_counts = _rebuild_session_bars_from_df(
                    df_3m_c, sb_c_dir, sub_minutes=3, enforce_pre20_prefix=True, is_contract_dir=True
                )
                last_c_dt = _last_bj_naive_dt(df_3m_c)
            else:
                sb_counts = {}
                last_c_dt = None

            summary["futures_contracts"][c_sym] = {
                "prod_dir": prod_dir,
                "dir": c_dir_name,
                "added_rows": added_info,
                "session_bars_rows": sb_counts,
                "last_bar": last_c_dt.isoformat(timespec="seconds") if last_c_dt else None,
            }
            print(
                f"  [Contract {idx:02d}/{len(contracts_to_sync)}] {c_sym:16s} ({c_dir_name}) +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d} last={last_c_dt}",
                flush=True,
            )

        # 4. Sync spot indices (e.g. SSE.000852)
        if not args.skip_spot and RAW_SPOT_DIR.is_dir():
            spot_recs = p0.get("spot_indices") or []
            for rec in spot_recs:
                s_sym = rec.get("symbol")
                if not s_sym:
                    continue
                s_dir = RAW_SPOT_DIR / _safe_sym(s_sym)
                if not s_dir.is_dir():
                    continue
                added_info = {}
                for tf_name, dur_sec in SPOT_NATIVE_TFS:
                    _, added = _sync_parquet_incremental(
                        api, s_sym, tf_name, dur_sec, s_dir / f"{tf_name}.parquet", end_dt, SPOT_COLS
                    )
                    added_info[tf_name] = added
                summary["spot_indices"][s_sym] = {"added_rows": added_info}
                print(f"  [Spot] {s_sym:14s} +1m={added_info.get('1m', 0):5d} +1d={added_info.get('1d', 0):2d}", flush=True)

    finally:
        api.close()

    summary["elapsed_seconds"] = round(time.time() - t0, 2)
    OUT_SYNC_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    tmp_m = OUT_SYNC_MANIFEST.with_suffix(".tmp.json")
    tmp_m.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_m, OUT_SYNC_MANIFEST)
    print(f"[ProDailySync 完成] 耗时 {summary['elapsed_seconds']}s -> {OUT_SYNC_MANIFEST}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
