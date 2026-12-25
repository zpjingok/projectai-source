#!/usr/bin/env python3
"""每日 15:30 日终收盘归档追加器（Stage D2：原子追平 + 6 档 session_bars + 主力连续双保险）。

调度选型说明：
  推荐采用 macOS `launchd`（配合 Asia/Shanghai 时区守护包装脚本，在交易日 15:25–16:00 窗口触发），
  而非在 `live_collector.py` 守护进程内部挂载收盘钩子，原因：
    1. 进程隔离：Parquet 归档写入、INDEX.json 更新与 KQ.m@ 短连接查询与实时守护完全解耦，
       不会阻塞或拖垮 `live_collector` 及 `live_monitor`；
    2. 统一收市窗口：15:25–16:00 处于商品/股指（15:00）与国债（15:15）白盘彻底收市之后、
       夜盘（21:00）开盘之前，从物理时间上杜绝在途半截日线或跨夜 120m/240m 棒入库；
    3. 幂等补追：若主机在 15:30 休眠，唤醒后或人工补跑均可凭借 `last_success_date` 与
       `datetime` 幂等去重安全补追。

核心硬约束：
  - 严禁追加任何未到收盘时刻的在途半截棒；
  - `raw_tq/futures_index/<品种>/{1m,3m,5m,1d}.parquet` 仅追新不覆旧（同 datetime 异价记冲突且保留旧值）；
  - 新品种缺失归档目录立即停工报错；
  - 强制校验 `< 1577836800 * 10^9`（2020-01-01 UTC）历史前缀 100% 字节守恒；
  - 全批 staged 预演 + 备份原子替换，任一品种故障整批回滚并非零退出；
  - 主力连续双保险：优先 `TqApi` `KQ.m@` `underlying_symbol`，异常自动回落至
    「持仓量最大 -> 成交量最大 -> 到期近者 + 远月单向棘轮锁 + 连续 2 交易日防抖」。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from session_bars_core import (
    ATOMIC_FUTURES_NATIVE_TFS,
    DEFAULT_MAX_GENERATION_GAP_DAYS,
    PRE20_CUTOFF_UTC_NS,
    PRE20_CUTOFF_UTC_SEC,
    SESSION_BAR_COLS,
    SESSION_BAR_MINUTES,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    Pre20PrefixViolationError,
    assert_pre20_prefix_conserved,
    assign_trading_session_ids_from_utc_sec,
    incremental_update_session_bars,
    is_frozen_pre20_contract_dir,
    prod_dir_from_contract,
    strip_cross_decade_backfill,
)

DEFAULT_ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
DEFAULT_LIVE_BARS_DIR = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market" / "bars"
DEFAULT_STATE_DIR = PROJECT_ROOT / "runtime" / "state" / "archive-append"
DEFAULT_SCOPE_PATH = TIANQIN_DIR / "index_scope.json"

FUTURES_COLS: list[str] = ["datetime", "open", "high", "low", "close", "volume", "open_oi", "close_oi"]
APPEND_ATOMIC_TFS: tuple[tuple[str, int], ...] = (
    ("1m", 60),
    ("3m", 180),
    ("5m", 300),
    ("1d", 86400),
)
APPEND_ATOMIC_TF_DUR: dict[str, int] = dict(APPEND_ATOMIC_TFS)

WINDOW_START_HM: tuple[int, int] = (15, 25)
WINDOW_END_HM: tuple[int, int] = (16, 0)
CONSECUTIVE_FAILURE_WARN_THRESHOLD: int = 3
STALE_ALERT_TRADING_DAYS_THRESHOLD: int = 10

README_STAGE_D2_MARKER = "<!-- STAGE_D2_ARCHIVE_APPEND_POLICY -->"
README_STAGE_D2_NOTICE = (
    f"\n{README_STAGE_D2_MARKER}\n"
    "## Stage D2 日终收盘归档追加与停更声明\n\n"
    "- `raw_tq/futures_index/` 与 `raw_tq/futures_main_cont/` 仅由 `archive_append.py` 于交易日 `15:30`（`15:25–16:00` 收市窗口）追加已完结 `1m / 3m / 5m / 1d` 原子棒，不覆盖已有 `datetime`，严格守恒 `<2020-01-01` 历史前缀。\n"
    "- `raw_tq/` 下既有 `10m / 15m / 30m / 60m / 120m / 240m / week` 已**永久停止增量更新**（仅保留历史对照），全 6 档日内周期 `10m / 15m / 30m / 60m / 120m / 240m` 统一由 `session_bars/` 回退至少 2 个完整交易日增量更新。\n"
    "- `raw_tq/futures_contracts/` 逐合约层随历史合约到期自然封存（已完结 `<2020` 单合约目录受 `SKIP_FROZEN` 硬只读保护）。\n"
)


class ArchiveAppendError(RuntimeError):
    """Base error for archive_append failures triggering full batch rollback."""


class OutsideCloseWindowError(ArchiveAppendError):
    """Raised when invoked outside the 15:25–16:00 post-close window without explicit override."""


class MissingArchiveDirectoryError(ArchiveAppendError):
    """Raised when an enabled symbol has no initialized directory inside the archive."""


class MainContractReplayError(ArchiveAppendError):
    """Raised when the 60-day fallback main-contract replay agreement falls below threshold."""


# ---------------------------------------------------------------------------
# Trading-day calendar & window helpers
# ---------------------------------------------------------------------------

def is_in_post_close_window(now_bj: datetime) -> bool:
    """True iff `now_bj` is Mon..Fri and 15:25 <= HH:MM < 16:00 Asia/Shanghai."""
    t = now_bj.astimezone(SHANGHAI) if now_bj.tzinfo else now_bj.replace(tzinfo=SHANGHAI)
    if t.weekday() > 4:
        return False
    hm = (t.hour, t.minute)
    return WINDOW_START_HM <= hm < WINDOW_END_HM


def count_trading_days_between(start_date_str: str | None, end_date_str: str) -> int:
    """Count Mon..Fri weekday trading days strictly after `start_date_str` up to `end_date_str`."""
    if not start_date_str:
        return 0
    d0 = date.fromisoformat(start_date_str[:10])
    d1 = date.fromisoformat(end_date_str[:10])
    if d1 <= d0:
        return 0
    cnt = 0
    cur = d0 + timedelta(days=1)
    while cur <= d1:
        if cur.weekday() <= 4:
            cnt += 1
        cur += timedelta(days=1)
    return cnt


# ---------------------------------------------------------------------------
# Completed-bar filtering & no-overwrite merge
# ---------------------------------------------------------------------------

def _enforce_raw_futures_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame({
            "datetime": pd.Series(dtype="int64"),
            **{c: pd.Series(dtype="float64") for c in FUTURES_COLS[1:]},
        })
    out = pd.DataFrame(index=range(len(df)))
    out["datetime"] = df["datetime"].to_numpy(dtype=np.int64)
    for c in FUTURES_COLS[1:]:
        if c in df.columns:
            out[c] = df[c].to_numpy(dtype=np.float64)
        else:
            out[c] = np.zeros(len(df), dtype=np.float64)
    return out


def _verify_raw_parquet_schema(path: Path) -> None:
    expected = [
        ("datetime", pa.int64()),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.float64()),
        ("open_oi", pa.float64()),
        ("close_oi", pa.float64()),
    ]
    actual = [(f.name, f.type) for f in pq.read_schema(path)]
    if actual != expected:
        raise ArchiveAppendError(f"RAW_PARQUET_SCHEMA_MISMATCH:{path}:{actual}")


def _verify_session_parquet_schema(path: Path) -> None:
    expected = [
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
    actual = [(f.name, f.type) for f in pq.read_schema(path)]
    if actual != expected:
        raise ArchiveAppendError(f"SESSION_PARQUET_SCHEMA_MISMATCH:{path}:{actual}")


def filter_completed_bars_for_archive(
    bars: Sequence[dict[str, Any]],
    tf_name: str,
    cutoff_bj: datetime,
) -> pd.DataFrame:
    """Extract strictly completed bars from live JSON payload, rejecting all in-flight half-bars.

    Rules:
      - Drop any bar where `is_complete is False`.
      - For intraday (`1m/3m/5m`): require `open_utc + dur_sec <= cutoff_utc`.
        Also reject night-session bars whose Beijing hour >= 20 on `cutoff_bj.date()` when
        running in post-close daytime window (no next-trading-day in-flight night bars).
      - For daily (`1d`): accept trading date `D` ONLY if `D < cutoff_bj.date()` OR
        (`D == cutoff_bj.date()` and `cutoff_bj >= 15:15` Asia/Shanghai).
    """
    if not bars:
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    dur_sec = APPEND_ATOMIC_TF_DUR[tf_name]
    cutoff_tz = cutoff_bj.astimezone(SHANGHAI) if cutoff_bj.tzinfo else cutoff_bj.replace(tzinfo=SHANGHAI)
    cutoff_utc = int(cutoff_tz.timestamp())
    cutoff_date = cutoff_tz.date()
    day_closed = (cutoff_tz.hour, cutoff_tz.minute) >= (15, 15)

    rows: list[dict[str, Any]] = []
    for b in bars:
        if not isinstance(b, dict):
            continue
        if b.get("is_complete") is False:
            continue
        raw_ns = b.get("timestamp_ns")
        if raw_ns is not None and str(raw_ns).strip():
            dt_ns = int(raw_ns)
            open_utc = dt_ns // 1_000_000_000
        elif b.get("time") is not None:
            open_utc = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
            dt_ns = open_utc * 1_000_000_000
        else:
            continue

        bar_bj = datetime.fromtimestamp(open_utc, timezone.utc).astimezone(SHANGHAI)
        if tf_name == "1d":
            bar_d = bar_bj.date()
            if bar_d > cutoff_date:
                continue
            if bar_d == cutoff_date and not day_closed:
                continue
        else:
            close_utc = open_utc + dur_sec
            if close_utc > cutoff_utc:
                continue

        o = float(b["open"])
        h = float(b["high"])
        l = float(b["low"])
        c = float(b["close"])
        if not (np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and np.isfinite(c)):
            continue
        oi = float(b.get("open_interest") or b.get("close_oi") or 0.0)
        rows.append({
            "datetime": dt_ns,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": float(b.get("volume") or 0.0),
            "open_oi": float(b.get("open_oi", oi) or 0.0),
            "close_oi": oi,
        })

    if not rows:
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    df = pd.DataFrame(rows, columns=FUTURES_COLS)
    df = df.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime").reset_index(drop=True)
    return _enforce_raw_futures_dtypes(df)


def load_completed_live_df(bar_json_path: Path, tf_name: str, cutoff_bj: datetime) -> pd.DataFrame:
    if not bar_json_path.is_file():
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    payload = json.loads(bar_json_path.read_text(encoding="utf-8-sig"))
    return filter_completed_bars_for_archive(payload.get("bars") or [], tf_name, cutoff_bj)


def merge_append_no_overwrite(
    existing_df: pd.DataFrame | None,
    incoming_df: pd.DataFrame,
    *,
    symbol: str = "",
    tf_name: str = "",
    ohlc_atol: float = 1e-6,
) -> tuple[pd.DataFrame, int, list[dict[str, Any]]]:
    """Append strictly new `datetime` rows without ever overwriting existing `datetime` rows.

    If an incoming row shares an existing `datetime` with a differing OHLC value, it is NOT
    overwritten; instead a conflict entry is recorded and the existing row is preserved verbatim.
    """
    exist = _enforce_raw_futures_dtypes(existing_df) if (existing_df is not None and not existing_df.empty) else _enforce_raw_futures_dtypes(pd.DataFrame())
    inc = _enforce_raw_futures_dtypes(incoming_df) if (incoming_df is not None and not incoming_df.empty) else _enforce_raw_futures_dtypes(pd.DataFrame())

    if not exist.empty:
        exist = exist.drop_duplicates(subset=["datetime"], keep="first").sort_values("datetime").reset_index(drop=True)
    if inc.empty:
        return exist, 0, []

    inc = inc.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime").reset_index(drop=True)
    if exist.empty:
        return inc, len(inc), []

    exist_dts = exist["datetime"].to_numpy(dtype=np.int64)
    exist_idx_map = {int(dt): i for i, dt in enumerate(exist_dts)}
    inc_dts = inc["datetime"].to_numpy(dtype=np.int64)

    new_positions: list[int] = []
    conflicts: list[dict[str, Any]] = []
    for j, dt_val in enumerate(inc_dts):
        dt_int = int(dt_val)
        pos = exist_idx_map.get(dt_int)
        if pos is None:
            new_positions.append(j)
            continue
        # Existing timestamp: verify whether OHLC differs (never overwrite!)
        old_ohlc = (
            float(exist.at[pos, "open"]),
            float(exist.at[pos, "high"]),
            float(exist.at[pos, "low"]),
            float(exist.at[pos, "close"]),
        )
        new_ohlc = (
            float(inc.at[j, "open"]),
            float(inc.at[j, "high"]),
            float(inc.at[j, "low"]),
            float(inc.at[j, "close"]),
        )
        if not all(abs(a - b) <= ohlc_atol for a, b in zip(old_ohlc, new_ohlc)):
            conflicts.append({
                "symbol": symbol,
                "timeframe": tf_name,
                "datetime": dt_int,
                "existing_ohlc": list(old_ohlc),
                "incoming_ohlc": list(new_ohlc),
            })

    if not new_positions:
        return exist, 0, conflicts

    new_rows = inc.iloc[new_positions].copy()
    merged = (
        pd.concat([exist, new_rows], ignore_index=True)
        .sort_values("datetime")
        .reset_index(drop=True)
    )
    merged = _enforce_raw_futures_dtypes(merged)

    # Strict invariants: monotonic unique datetime + <2020 prefix conservation
    dts_final = merged["datetime"].to_numpy(dtype=np.int64)
    if dts_final.size > 1 and not bool(np.all(np.diff(dts_final) > 0)):
        raise ArchiveAppendError(f"NON_MONOTONIC_DATETIME:{symbol}:{tf_name}")
    assert_pre20_prefix_conserved(exist, merged, target_label=f"{symbol}:{tf_name}")

    return merged, len(new_positions), conflicts


# ---------------------------------------------------------------------------
# All-or-nothing staging & rollback transaction
# ---------------------------------------------------------------------------

class BatchTransaction:
    """Stages all file writes first and commits atomically with full rollback on any error."""

    def __init__(self, archive_dir: Path) -> None:
        self.archive_dir = Path(archive_dir)
        tag = f"{os.getpid()}_{int(time.time() * 1000)}"
        self.stage_dir = self.archive_dir / f".archive_append_stage_{tag}"
        self.backup_dir = self.archive_dir / f".archive_append_backup_{tag}"
        self.staged_ops: list[tuple[Path, Path]] = []  # (staged_file, final_target)

    def _next_stage_path(self, suffix: str) -> Path:
        self.stage_dir.mkdir(parents=True, exist_ok=True)
        return self.stage_dir / f"item_{len(self.staged_ops):05d}{suffix}"

    def stage_parquet(self, df: pd.DataFrame, target: Path, *, kind: str = "raw") -> Path:
        # Enforce <2020 prefix conservation against current on-disk file BEFORE staging
        if target.is_file() and target.stat().st_size > 0:
            old_df = pd.read_parquet(target)
            assert_pre20_prefix_conserved(old_df, df, target_label=str(target))
        sp = self._next_stage_path(".parquet")
        df.to_parquet(sp, index=False, compression="zstd")
        if kind == "raw":
            _verify_raw_parquet_schema(sp)
        elif kind == "session":
            _verify_session_parquet_schema(sp)
        self.staged_ops.append((sp, target))
        return sp

    def stage_text(self, content: str, target: Path, *, suffix: str = ".txt") -> Path:
        sp = self._next_stage_path(suffix)
        sp.write_text(content, encoding="utf-8")
        self.staged_ops.append((sp, target))
        return sp

    def commit(self, *, fail_after_n: int | None = None) -> None:
        """Atomically move all staged files into place; rollback ALL targets if any step fails."""
        if not self.staged_ops:
            self.cleanup()
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        committed: list[tuple[Path, Path | None]] = []  # (target, backup_copy_or_None_if_new)
        try:
            for idx, (staged, target) in enumerate(self.staged_ops):
                if fail_after_n is not None and idx >= fail_after_n:
                    raise ArchiveAppendError(f"INJECTED_COMMIT_FAILURE_AT_INDEX:{idx}:{target}")
                target.parent.mkdir(parents=True, exist_ok=True)
                bak: Path | None = None
                if target.is_file():
                    bak = self.backup_dir / f"bak_{idx:05d}{target.suffix}"
                    shutil.copy2(target, bak)
                # Atomic replace within target directory (cross-fs safe via sibling temp)
                sibling_tmp = target.with_suffix(target.suffix + f".tmp.{os.getpid()}")
                shutil.copy2(staged, sibling_tmp)
                os.replace(sibling_tmp, target)
                committed.append((target, bak))
        except Exception:
            # Roll back EVERY already-committed target in reverse order
            for target, bak in reversed(committed):
                try:
                    if bak is not None and bak.is_file():
                        tmp_restore = target.with_suffix(target.suffix + f".restore.{os.getpid()}")
                        shutil.copy2(bak, tmp_restore)
                        os.replace(tmp_restore, target)
                    elif target.is_file():
                        target.unlink()
                except Exception:
                    pass
            self.cleanup()
            raise
        self.cleanup()

    def cleanup(self) -> None:
        for d in (self.stage_dir, self.backup_dir):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
# Dual-insurance main-contract resolver (KQ.m@ primary + OI/Vol ratchet fallback)
# ---------------------------------------------------------------------------

def parse_delivery_ym(contract_symbol: str, ref_year: int) -> int:
    """Parse contract delivery month as YYYYMM integer (handles 4-digit YYMM and CZCE 3-digit YMM)."""
    code = contract_symbol.split(".", 1)[1] if "." in contract_symbol else contract_symbol
    m = re.search(r"(\d{3,4})$", code)
    if not m:
        raise ValueError(f"INVALID_CONTRACT_DELIVERY_CODE:{contract_symbol}")
    digits = m.group(1)
    if len(digits) == 4:
        return (2000 + int(digits[:2])) * 100 + int(digits[2:])
    y_dig = int(digits[0])
    mm = int(digits[1:])
    decade = (int(ref_year) // 10) * 10
    cands = [decade - 10 + y_dig, decade + y_dig, decade + 10 + y_dig]
    best_y = min(cands, key=lambda y: abs(y - ref_year) if y >= ref_year - 1 else 999)
    return best_y * 100 + mm


@dataclass
class MainContractDecision:
    symbol: str
    main_contract: str
    source: str  # "tq_kqm" | "oi_ratchet_fallback"
    switched: bool
    prev_main_contract: str | None
    pending_candidate: str | None = None
    pending_streak: int = 0


def select_main_contract_oi_ratchet(
    current_main: str | None,
    candidates_oi_vol: Mapping[str, tuple[float, float]],
    *,
    ref_year: int,
    pending_candidate: str | None = None,
    pending_streak: int = 0,
    debounce_days: int = 2,
) -> tuple[str, bool, str | None, int]:
    """Fallback dominant-contract selector with unidirectional far-month ratchet and 2-day debounce.

    Ranking priority:
      1. Open Interest (`close_oi`) descending
      2. Volume (`volume`) descending
      3. Nearest delivery month (`delivery_ym` ascending)
    Switching rule:
      - Unidirectional ratchet: strictly requires `delivery_ym(cand) > delivery_ym(current_main)`
        (backward switches to an earlier delivery month are physically forbidden).
      - Dual liquidity leadership: when `current_main` is still active on day t, a candidate
        qualifies when BOTH `close_oi > cur_oi` AND `volume > cur_vol` (matching official KQ.m@
        liquidity handoff semantics; if `current_main` is absent/expired, max OI->Vol->nearest wins).
      - Debounce: candidate must qualify for `debounce_days` consecutive trading days (default 2)
        before switching.
    Returns `(new_main, switched, new_pending, new_streak)`.
    """
    if not candidates_oi_vol:
        if current_main:
            return current_main, False, pending_candidate, pending_streak
        raise ArchiveAppendError("NO_CANDIDATE_CONTRACTS_AVAILABLE")

    if not current_main:
        ranked = sorted(
            candidates_oi_vol.items(),
            key=lambda kv: (float(kv[1][0]), float(kv[1][1]), -parse_delivery_ym(kv[0], ref_year)),
            reverse=True,
        )
        return ranked[0][0], False, None, 0

    cur_ym = parse_delivery_ym(current_main, ref_year)
    cur_present = current_main in candidates_oi_vol
    cur_oi, cur_vol = candidates_oi_vol.get(current_main, (0.0, 0.0))

    farther_qual: list[tuple[str, float, float, int]] = []
    for c_sym, (oi, vol) in candidates_oi_vol.items():
        c_ym = parse_delivery_ym(c_sym, ref_year)
        if c_ym <= cur_ym:
            continue  # Unidirectional far-month ratchet lock: NEVER roll backward!
        if (not cur_present) or (float(oi) > float(cur_oi) and float(vol) > float(cur_vol)):
            farther_qual.append((c_sym, float(oi), float(vol), c_ym))

    if not farther_qual:
        return current_main, False, None, 0

    # Priority: max OI -> max Volume -> nearest delivery month
    farther_qual.sort(key=lambda x: (x[1], x[2], -x[3]), reverse=True)
    winner = farther_qual[0][0]

    if winner == pending_candidate:
        new_streak = int(pending_streak) + 1
    else:
        new_streak = 1

    if new_streak >= int(debounce_days):
        return winner, True, None, 0
    return current_main, False, winner, new_streak


def resolve_kqm_underlying_live(api: Any, kqi_symbols: Sequence[str], timeout_sec: float = 12.0) -> dict[str, str]:
    """Primary path: query live `KQ.m@` `underlying_symbol` via TqApi (supported on free tier)."""
    quotes: dict[str, Any] = {}
    for kqi in kqi_symbols:
        kqm = kqi.replace("KQ.i@", "KQ.m@")
        try:
            quotes[kqi] = api.get_quote(kqm)
        except Exception:
            continue
    deadline = time.time() + timeout_sec
    while quotes and time.time() < deadline:
        ready = sum(1 for q in quotes.values() if str(getattr(q, "underlying_symbol", "") or "").strip())
        if ready >= len(quotes):
            break
        api.wait_update(deadline=min(deadline, time.time() + 1.0))
    out: dict[str, str] = {}
    for kqi, q in quotes.items():
        u = str(getattr(q, "underlying_symbol", "") or "").strip()
        if u:
            out[kqi] = u
    return out


def replay_main_contract_60d(
    archive_dir: Path,
    kqi_symbols: Sequence[str],
    *,
    days: int = 60,
    debounce_days: int = 2,
    min_agreement: float = 0.95,
) -> dict[str, Any]:
    """Replay the last `days` trading days comparing self-built OI/Vol ratchet vs `cont_quotes` (`KQ.m@`).

    Raises `MainContractReplayError` if overall agreement rate `< min_agreement`.
    """
    cq_root = Path(archive_dir) / "manifests" / "cont_quotes"
    fc_root = Path(archive_dir) / "raw_tq" / "futures_contracts"

    total_days = 0
    total_matched = 0
    total_backward_violations = 0
    per_symbol: dict[str, Any] = {}

    for kqi in kqi_symbols:
        dn = kqi.replace("KQ.i@", "").replace(".", "_")
        cq_file = cq_root / f"{dn}.json"
        if not cq_file.is_file():
            continue
        recs = json.loads(cq_file.read_text(encoding="utf-8"))
        valid = [
            (str(r["date"])[:10], next((str(v).strip() for k, v in r.items() if k != "date" and v), ""))
            for r in recs
        ]
        valid = [(d, c) for d, c in valid if c]
        if len(valid) < days + 5:
            continue

        win = valid[-(days + 5):]
        eval_days = valid[-days:]
        d0, d1 = win[0][0], win[-1][0]

        by_date: dict[str, dict[str, tuple[float, float]]] = {}
        sym_dir = fc_root / dn
        if sym_dir.is_dir():
            for cdir in sorted(sym_dir.iterdir()):
                p1d = cdir / "1d.parquet"
                if not p1d.is_file():
                    continue
                c_dot = cdir.name.split("__")[0].replace("_", ".", 1)
                df = pd.read_parquet(p1d, columns=["datetime", "volume", "close_oi"])
                if df.empty:
                    continue
                dts = (
                    pd.to_datetime(df["datetime"], unit="ns", utc=True)
                    .dt.tz_convert("Asia/Shanghai")
                    .dt.strftime("%Y-%m-%d")
                )
                mask = (dts >= d0) & (dts <= d1)
                if not mask.any():
                    continue
                for ds, vol, oi in zip(dts.loc[mask], df.loc[mask, "volume"], df.loc[mask, "close_oi"]):
                    by_date.setdefault(str(ds), {})[c_dot] = (float(oi), float(vol))

        cur_main = win[0][1]
        pending: str | None = None
        streak = 0
        preds: dict[str, str] = {}
        switches_gt = 0
        switches_pred = 0

        for idx_d, (ds, gt_c) in enumerate(win):
            ref_y = int(ds[:4])
            # Prediction effective for today is state settled after yesterday's EOD
            preds[ds] = cur_main
            prev_ym = parse_delivery_ym(cur_main, ref_y)
            cands = by_date.get(ds, {})
            new_main, switched, pending, streak = select_main_contract_oi_ratchet(
                cur_main,
                cands,
                ref_year=ref_y,
                pending_candidate=pending,
                pending_streak=streak,
                debounce_days=debounce_days,
            )
            if switched:
                if parse_delivery_ym(new_main, ref_y) <= prev_ym:
                    total_backward_violations += 1
                switches_pred += 1
            cur_main = new_main

        matched = 0
        for i, (ds, gt_c) in enumerate(eval_days):
            if i > 0 and eval_days[i][1] != eval_days[i - 1][1]:
                switches_gt += 1
            if preds.get(ds) == gt_c:
                matched += 1

        total_days += len(eval_days)
        total_matched += matched
        per_symbol[kqi] = {
            "window": f"{eval_days[0][0]}..{eval_days[-1][0]}",
            "days": len(eval_days),
            "matched": matched,
            "agreement_rate": round(matched / max(1, len(eval_days)), 6),
            "gt_switches": switches_gt,
            "pred_switches": switches_pred,
        }

    overall_rate = total_matched / max(1, total_days)
    result = {
        "days_per_symbol": days,
        "debounce_days": debounce_days,
        "symbols_evaluated": len(per_symbol),
        "total_symbol_days": total_days,
        "total_matched": total_matched,
        "overall_agreement_rate": round(overall_rate, 6),
        "backward_ratchet_violations": total_backward_violations,
        "min_agreement_required": min_agreement,
        "passed": (overall_rate >= min_agreement) and (total_backward_violations == 0),
        "per_symbol": per_symbol,
    }
    if not result["passed"]:
        raise MainContractReplayError(
            f"MAIN_CONTRACT_60D_REPLAY_BELOW_THRESHOLD: "
            f"rate={overall_rate:.4f} < {min_agreement:.4f}, backward_violations={total_backward_violations}"
        )
    return result


# ---------------------------------------------------------------------------
# Metadata & INDEX.json & README_DATA.md & State/Alert updaters
# ---------------------------------------------------------------------------

def _build_updated_index_json(archive_dir: Path, staged_file_stats: dict[str, dict[str, Any]], now_utc: datetime) -> str:
    """Update `INDEX.json` in exact `tq_pro_archive_index/v1` schema for all touched files."""
    idx_path = archive_dir / "INDEX.json"
    if idx_path.is_file():
        payload = json.loads(idx_path.read_text(encoding="utf-8"))
    else:
        payload = {
            "schema": "tq_pro_archive_index/v1",
            "generated_at": now_utc.isoformat(),
            "root_name": archive_dir.name,
            "note": "Paths are relative to tq-pro-archive/. Read README_DATA.md for the data dictionary.",
            "file_count": 0,
            "total_bytes": 0,
            "files": [],
        }

    files_list: list[dict[str, Any]] = list(payload.get("files") or [])
    by_path: dict[str, int] = {str(it["path"]): i for i, it in enumerate(files_list) if isinstance(it, dict) and "path" in it}

    for rel_path, meta in sorted(staged_file_stats.items()):
        entry = dict(meta)
        entry["path"] = rel_path
        entry["mtime"] = now_utc.isoformat()
        if rel_path in by_path:
            merged = dict(files_list[by_path[rel_path]])
            merged.update(entry)
            files_list[by_path[rel_path]] = merged
        else:
            files_list.append(entry)
            by_path[rel_path] = len(files_list) - 1

    files_list.sort(key=lambda x: str(x.get("path", "")))
    payload["generated_at"] = now_utc.isoformat()
    payload["file_count"] = len(files_list)
    payload["total_bytes"] = int(sum(int(it.get("bytes") or 0) for it in files_list))
    payload["files"] = files_list
    return json.dumps(payload, ensure_ascii=False)


def _build_updated_readme_md(archive_dir: Path) -> str | None:
    readme_path = archive_dir / "README_DATA.md"
    if not readme_path.is_file():
        return README_STAGE_D2_NOTICE.lstrip()
    current = readme_path.read_text(encoding="utf-8")
    if README_STAGE_D2_MARKER in current:
        return None  # Already present (idempotent)
    return current.rstrip() + "\n" + README_STAGE_D2_NOTICE


def _build_updated_main_contracts_jsonl(
    jsonl_path: Path,
    run_date: str,
    decisions: Sequence[MainContractDecision],
) -> str:
    """Idempotently upsert `(run_date, symbol)` records into `manifests/main_contracts_daily.jsonl`."""
    existing_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    if jsonl_path.is_file():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                k = (str(rec.get("date", "")), str(rec.get("symbol", "")))
                existing_by_key[k] = rec
            except Exception:
                continue

    for d in decisions:
        existing_by_key[(run_date, d.symbol)] = {
            "date": run_date,
            "symbol": d.symbol,
            "main_contract": d.main_contract,
            "source": d.source,
            "switched": bool(d.switched),
            "prev_main_contract": d.prev_main_contract,
        }

    ordered_keys = sorted(existing_by_key.keys())
    return "\n".join(json.dumps(existing_by_key[k], ensure_ascii=False) for k in ordered_keys) + ("\n" if ordered_keys else "")


def _load_state(state_dir: Path) -> dict[str, Any]:
    sf = state_dir / "archive_append_state.json"
    if sf.is_file():
        try:
            return json.loads(sf.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "schema": "archive_append_state/v1",
        "last_success_date": None,
        "consecutive_failures": 0,
        "last_error": None,
        "alert_status": "OK",
        "main_contract_state": {},
    }


def _save_state_atomic(state_dir: Path, state: dict[str, Any]) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    sf = state_dir / "archive_append_state.json"
    tmp = sf.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, sf)
    return sf


def _write_alert_sentinel(state_dir: Path, alert_payload: dict[str, Any]) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    af = state_dir / "ALERT"
    tmp = state_dir / ".ALERT.tmp"
    tmp.write_text(json.dumps(alert_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, af)
    return af


def _check_and_record_staleness_alert(state_dir: Path, state: dict[str, Any], run_date: str) -> tuple[int, bool]:
    """Evaluate trading-day gap since `last_success_date`; write `ALERT` file if gap > 10 trading days."""
    last_ok = state.get("last_success_date")
    gap_td = count_trading_days_between(last_ok, run_date)
    alert_triggered = gap_td > STALE_ALERT_TRADING_DAYS_THRESHOLD
    state["trading_days_since_last_success"] = gap_td
    if alert_triggered:
        state["alert_status"] = "ALERT"
        _write_alert_sentinel(
            state_dir,
            {
                "alert_level": "ALERT",
                "reason": "ARCHIVE_APPEND_STALE_GT_10_TRADING_DAYS",
                "last_success_date": last_ok,
                "current_date": run_date,
                "trading_days_gap": gap_td,
                "threshold_trading_days": STALE_ALERT_TRADING_DAYS_THRESHOLD,
            },
        )
        print(
            f"[ARCHIVE_APPEND ALERT] 距上次成功归档已超 {gap_td} 个交易日 (> {STALE_ALERT_TRADING_DAYS_THRESHOLD})，已写入 {state_dir / 'ALERT'}！",
            flush=True,
        )
    return gap_td, alert_triggered


# ---------------------------------------------------------------------------
# Core end-of-day append runner
# ---------------------------------------------------------------------------

def run_archive_append(
    *,
    archive_dir: Path = DEFAULT_ARCHIVE_DIR,
    live_bars_dir: Path = DEFAULT_LIVE_BARS_DIR,
    state_dir: Path = DEFAULT_STATE_DIR,
    scope_path: Path = DEFAULT_SCOPE_PATH,
    symbols_override: Sequence[str] | None = None,
    now_bj: datetime | None = None,
    allow_outside_window: bool = False,
    skip_main_cont: bool = False,
    kqm_resolver: Callable[[Sequence[str]], dict[str, str]] | None = None,
    fallback_candidates_provider: Callable[[str, str], dict[str, tuple[float, float]]] | None = None,
    contract_bars_provider: Callable[[str, str, datetime], pd.DataFrame] | None = None,
    inject_symbol_failure: str | None = None,
    inject_commit_failure_after_n: int | None = None,
) -> dict[str, Any]:
    """Execute one atomic end-of-day archive append batch (with full rollback on any failure)."""
    t0 = time.time()
    now_tz = (now_bj.astimezone(SHANGHAI) if (now_bj and now_bj.tzinfo) else (now_bj.replace(tzinfo=SHANGHAI) if now_bj else datetime.now(SHANGHAI)))
    now_utc = now_tz.astimezone(timezone.utc)
    run_date = now_tz.strftime("%Y-%m-%d")

    if not allow_outside_window and not is_in_post_close_window(now_tz):
        raise OutsideCloseWindowError(
            f"OUTSIDE_POST_CLOSE_WINDOW: now_bj={now_tz.isoformat(timespec='seconds')}, "
            f"required Mon..Fri 15:25-16:00 Asia/Shanghai"
        )

    archive_dir = Path(archive_dir)
    live_bars_dir = Path(live_bars_dir)
    state_dir = Path(state_dir)
    state = _load_state(state_dir)
    gap_td, stale_alert = _check_and_record_staleness_alert(state_dir, state, run_date)
    _save_state_atomic(state_dir, state)

    # Resolve enabled KQ.i@ symbols from index_scope.json
    if symbols_override is not None:
        kqi_symbols = [str(s) for s in symbols_override]
    else:
        sc = json.loads(Path(scope_path).read_text(encoding="utf-8-sig"))
        kqi_symbols = [
            str(p["symbol"])
            for p in sc.get("products", [])
            if p.get("enabled", True) and str(p.get("symbol", "")).startswith("KQ.i@")
        ]

    raw_index_root = archive_dir / "raw_tq" / "futures_index"
    sb_index_root = archive_dir / "session_bars" / "futures_index"
    raw_mc_root = archive_dir / "raw_tq" / "futures_main_cont"
    manifests_dir = archive_dir / "manifests"

    tx = BatchTransaction(archive_dir)
    staged_index_meta: dict[str, dict[str, Any]] = {}
    all_conflicts: list[dict[str, Any]] = []
    index_summary: dict[str, Any] = {}
    main_cont_summary: dict[str, Any] = {}
    main_decisions: list[MainContractDecision] = []

    try:
        # 1. Stage all enabled KQ.i@ futures_index atomic TFs (1m/3m/5m/1d) + 6-TF session_bars
        for sym in kqi_symbols:
            if inject_symbol_failure and sym == inject_symbol_failure:
                raise ArchiveAppendError(f"INJECTED_SYMBOL_FAILURE:{sym}")

            safe = sym.replace("KQ.i@", "").replace(".", "_")
            sym_raw_dir = raw_index_root / safe
            sym_sb_dir = sb_index_root / safe

            # Hard rule: missing symbol archive directory -> fail & stop!
            if not sym_raw_dir.is_dir():
                raise MissingArchiveDirectoryError(f"MISSING_FUTURES_INDEX_DIR:{sym}:{sym_raw_dir}")

            sym_added: dict[str, int] = {}
            sym_conflicts = 0
            merged_1m_df: pd.DataFrame | None = None

            for tf_name, _ in APPEND_ATOMIC_TFS:
                target_pq = sym_raw_dir / f"{tf_name}.parquet"
                if not target_pq.is_file():
                    raise MissingArchiveDirectoryError(f"MISSING_RAW_PARQUET:{sym}:{target_pq}")
                existing_df = pd.read_parquet(target_pq)
                incoming_df = load_completed_live_df(live_bars_dir / sym / f"{tf_name}.json", tf_name, now_tz)
                merged_df, added_n, conflicts = merge_append_no_overwrite(
                    existing_df, incoming_df, symbol=sym, tf_name=tf_name
                )
                sym_added[tf_name] = int(added_n)
                sym_conflicts += len(conflicts)
                all_conflicts.extend(conflicts)

                if added_n > 0:
                    sp = tx.stage_parquet(merged_df, target_pq, kind="raw")
                    rel = f"raw_tq/futures_index/{safe}/{tf_name}.parquet"
                    staged_index_meta[rel] = {
                        "category": "raw_tq",
                        "group": "futures_index",
                        "symbol_dir": safe,
                        "frequency": tf_name,
                        "symbol": sym,
                        "bytes": sp.stat().st_size,
                        "rows": int(len(merged_df)),
                        "first_ns": int(merged_df["datetime"].iloc[0]),
                        "last_ns": int(merged_df["datetime"].iloc[-1]),
                    }
                if tf_name == "1m":
                    merged_1m_df = merged_df

            # Incremental 6-TF session_bars update from >=2 trading days rollback (clamped >= 2020-01-01)
            sb_counts: dict[str, int] = {}
            if merged_1m_df is not None and not merged_1m_df.empty and (sym_added.get("1m", 0) > 0 or not sym_sb_dir.is_dir()):
                for m in SESSION_BAR_MINUTES:
                    stf = f"{m}m"
                    sb_target = sym_sb_dir / f"{stf}.parquet"
                    exist_sb = pd.read_parquet(sb_target) if (sb_target.is_file() and sb_target.stat().st_size > 0) else None
                    updated_sb = incremental_update_session_bars(
                        exist_sb,
                        merged_1m_df,
                        m,
                        sub_minutes=1,
                        rollback_trading_days=2,
                        min_rollback_utc_sec=PRE20_CUTOFF_UTC_SEC,
                    )
                    sp_sb = tx.stage_parquet(updated_sb, sb_target, kind="session")
                    rel_sb = f"session_bars/futures_index/{safe}/{stf}.parquet"
                    staged_index_meta[rel_sb] = {
                        "category": "session_bars",
                        "group": "futures_index",
                        "symbol_dir": safe,
                        "frequency": stf,
                        "bytes": sp_sb.stat().st_size,
                    }
                    sb_counts[stf] = int(len(updated_sb))

            index_summary[sym] = {
                "dir": safe,
                "added_rows": sym_added,
                "conflict_count": sym_conflicts,
                "session_bars_updated": sb_counts,
            }

        # 2. Main-contract continuous layer dual-insurance (KQ.m@ primary + OI/Vol ratchet fallback)
        mc_state: dict[str, dict[str, Any]] = dict(state.get("main_contract_state") or {})
        if not skip_main_cont and kqi_symbols:
            kqm_map: dict[str, str] = {}
            if kqm_resolver is not None:
                try:
                    kqm_map = dict(kqm_resolver(kqi_symbols) or {})
                except Exception as exc:
                    print(f"[ArchiveAppend] KQ.m@ 查询异常，回落持仓量棘轮判定: {exc}", flush=True)
                    kqm_map = {}

            for sym in kqi_symbols:
                safe = sym.replace("KQ.i@", "").replace(".", "_")
                prev_rec = dict(mc_state.get(sym) or {})
                prev_main = prev_rec.get("current_main")
                if not prev_main:
                    cq_seed = manifests_dir / "cont_quotes" / f"{safe}.json"
                    if cq_seed.is_file():
                        try:
                            cq_recs = json.loads(cq_seed.read_text(encoding="utf-8"))
                            if cq_recs:
                                last_r = cq_recs[-1]
                                prev_main = next(
                                    (str(v).strip() for k, v in last_r.items() if k != "date" and v),
                                    None,
                                )
                        except Exception:
                            prev_main = None
                pending_cand = prev_rec.get("pending_candidate")
                pending_streak = int(prev_rec.get("pending_streak") or 0)

                if sym in kqm_map and kqm_map[sym]:
                    resolved_c = str(kqm_map[sym])
                    dec = MainContractDecision(
                        symbol=sym,
                        main_contract=resolved_c,
                        source="tq_kqm",
                        switched=bool(prev_main and resolved_c != prev_main),
                        prev_main_contract=prev_main,
                        pending_candidate=None,
                        pending_streak=0,
                    )
                else:
                    cands = fallback_candidates_provider(sym, run_date) if fallback_candidates_provider else {}
                    if cands or prev_main:
                        new_m, sw, new_p, new_s = select_main_contract_oi_ratchet(
                            prev_main,
                            cands,
                            ref_year=now_tz.year,
                            pending_candidate=pending_cand,
                            pending_streak=pending_streak,
                            debounce_days=2,
                        )
                        dec = MainContractDecision(
                            symbol=sym,
                            main_contract=new_m,
                            source="oi_ratchet_fallback",
                            switched=sw,
                            prev_main_contract=prev_main,
                            pending_candidate=new_p,
                            pending_streak=new_s,
                        )
                    else:
                        continue

                main_decisions.append(dec)
                mc_state[sym] = {
                    "current_main": dec.main_contract,
                    "pending_candidate": dec.pending_candidate,
                    "pending_streak": dec.pending_streak,
                    "source": dec.source,
                    "updated_date": run_date,
                }

                # Append main contract's unadjusted 1m/3m/5m/1d bars to raw_tq/futures_main_cont/<safe>/
                mc_dir = raw_mc_root / safe
                if mc_dir.is_dir():
                    mc_added: dict[str, int] = {}
                    mc_conflicts = 0
                    for tf_name, _ in APPEND_ATOMIC_TFS:
                        if contract_bars_provider is not None:
                            inc_c = contract_bars_provider(dec.main_contract, tf_name, now_tz)
                        else:
                            inc_c = load_completed_live_df(live_bars_dir / dec.main_contract / f"{tf_name}.json", tf_name, now_tz)
                        if inc_c is None or inc_c.empty:
                            mc_added[tf_name] = 0
                            continue
                        inc_c = strip_cross_decade_backfill(inc_c, max_gap_days=DEFAULT_MAX_GENERATION_GAP_DAYS)
                        mc_target = mc_dir / f"{tf_name}.parquet"
                        exist_mc = pd.read_parquet(mc_target) if (mc_target.is_file() and mc_target.stat().st_size > 0) else None
                        merged_mc, added_mc, conf_mc = merge_append_no_overwrite(
                            exist_mc, inc_c, symbol=f"KQ.m@{safe}", tf_name=tf_name
                        )
                        mc_added[tf_name] = int(added_mc)
                        mc_conflicts += len(conf_mc)
                        all_conflicts.extend(conf_mc)
                        if added_mc > 0:
                            sp_mc = tx.stage_parquet(merged_mc, mc_target, kind="raw")
                            rel_mc = f"raw_tq/futures_main_cont/{safe}/{tf_name}.parquet"
                            staged_index_meta[rel_mc] = {
                                "category": "raw_tq",
                                "group": "futures_main_cont",
                                "symbol_dir": safe,
                                "frequency": tf_name,
                                "bytes": sp_mc.stat().st_size,
                            }
                    main_cont_summary[sym] = {
                        "main_contract": dec.main_contract,
                        "source": dec.source,
                        "switched": dec.switched,
                        "added_rows": mc_added,
                        "conflict_count": mc_conflicts,
                    }

            if main_decisions:
                jsonl_target = manifests_dir / "main_contracts_daily.jsonl"
                jsonl_txt = _build_updated_main_contracts_jsonl(jsonl_target, run_date, main_decisions)
                sp_j = tx.stage_text(jsonl_txt, jsonl_target, suffix=".jsonl")
                staged_index_meta["manifests/main_contracts_daily.jsonl"] = {
                    "category": "manifests",
                    "bytes": sp_j.stat().st_size,
                }

        # 3. Stage metadata (archive_append_manifest.json, README_DATA.md, INDEX.json)
        run_manifest = {
            "schema": "archive_append_manifest/v1",
            "run_date": run_date,
            "executed_at": now_tz.isoformat(timespec="seconds"),
            "symbols_count": len(kqi_symbols),
            "total_added_rows_index": int(sum(sum(v["added_rows"].values()) for v in index_summary.values())),
            "total_conflicts": len(all_conflicts),
            "conflicts": all_conflicts[:200],
            "futures_index": index_summary,
            "futures_main_cont": main_cont_summary,
            "stale_trading_days_gap": gap_td,
            "stale_alert_triggered": stale_alert,
        }
        m_target = manifests_dir / "archive_append_manifest.json"
        sp_m = tx.stage_text(json.dumps(run_manifest, ensure_ascii=False, indent=2), m_target, suffix=".json")
        staged_index_meta["manifests/archive_append_manifest.json"] = {
            "category": "manifests",
            "bytes": sp_m.stat().st_size,
        }

        updated_readme = _build_updated_readme_md(archive_dir)
        if updated_readme is not None:
            sp_r = tx.stage_text(updated_readme, archive_dir / "README_DATA.md", suffix=".md")
            staged_index_meta["README_DATA.md"] = {"bytes": sp_r.stat().st_size}

        if staged_index_meta:
            idx_txt = _build_updated_index_json(archive_dir, staged_index_meta, now_utc)
            tx.stage_text(idx_txt, archive_dir / "INDEX.json", suffix=".json")

        # 4. Atomic all-or-nothing commit
        tx.commit(fail_after_n=inject_commit_failure_after_n)

    except Exception as exc:
        tx.cleanup()
        state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
        state["last_error"] = f"{type(exc).__name__}: {exc}"
        state["last_failed_at"] = now_tz.isoformat(timespec="seconds")
        if state["consecutive_failures"] > STALE_ALERT_TRADING_DAYS_THRESHOLD:
            state["alert_status"] = "ALERT"
            _write_alert_sentinel(
                state_dir,
                {
                    "alert_level": "ALERT",
                    "reason": "CONSECUTIVE_FAILURES_GT_10",
                    "consecutive_failures": state["consecutive_failures"],
                    "last_error": state["last_error"],
                    "current_date": run_date,
                },
            )
        elif state["consecutive_failures"] >= CONSECUTIVE_FAILURE_WARN_THRESHOLD:
            state["alert_status"] = "WARNING_3D"
            print(
                f"[ARCHIVE_APPEND WARNING_3D] 连续 {state['consecutive_failures']} 次归档追加失败: {state['last_error']}",
                flush=True,
            )
        _save_state_atomic(state_dir, state)
        raise

    # 5. Record success state
    state["last_success_date"] = run_date
    state["consecutive_failures"] = 0
    state["last_error"] = None
    state["last_success_at"] = now_tz.isoformat(timespec="seconds")
    state["main_contract_state"] = mc_state
    if not stale_alert:
        state["alert_status"] = "OK"
    _save_state_atomic(state_dir, state)

    run_manifest["elapsed_seconds"] = round(time.time() - t0, 3)
    return run_manifest


def _ensure_tq_no_proxy() -> None:
    required = [
        "*shinnytech.com",
        "free-api.shinnytech.com",
        "open-api.shinnytech.com",
        "auth.shinnytech.com",
        "127.0.0.1",
        "localhost",
    ]
    cur = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    parts = [p.strip() for p in cur.split(",") if p.strip()]
    for r in required:
        if r not in parts:
            parts.append(r)
    val = ",".join(parts)
    os.environ["NO_PROXY"] = val
    os.environ["no_proxy"] = val


def _filter_df_to_trading_day(df: pd.DataFrame, tf_name: str, run_date: str) -> pd.DataFrame:
    """Keep only bars belonging to trading day `run_date` (prevents backfilling pre-switch days)."""
    if df is None or df.empty:
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    dts = df["datetime"].to_numpy(dtype=np.int64)
    secs = dts // 1_000_000_000
    if tf_name == "1d":
        bj_dates = (
            pd.to_datetime(dts, unit="ns", utc=True)
            .tz_convert("Asia/Shanghai")
            .strftime("%Y-%m-%d")
        )
        mask = bj_dates == run_date
        return _enforce_raw_futures_dtypes(df.loc[mask].reset_index(drop=True))

    sids = assign_trading_session_ids_from_utc_sec(secs)
    keep_mask = np.zeros(len(df), dtype=bool)
    for sid in np.unique(sids):
        idx = np.flatnonzero(sids == sid)
        last_bj = datetime.fromtimestamp(int(secs[idx[-1]]), timezone.utc).astimezone(SHANGHAI)
        if last_bj.hour >= 20:
            # In-flight night session for next trading day
            continue
        if last_bj.strftime("%Y-%m-%d") == run_date:
            keep_mask[idx] = True
    return _enforce_raw_futures_dtypes(df.loc[keep_mask].reset_index(drop=True))


def _tq_kline_df_to_completed_raw(
    raw_df: pd.DataFrame,
    tf_name: str,
    cutoff_bj: datetime,
) -> pd.DataFrame:
    """Convert raw tqsdk kline DataFrame to strictly completed 8-column futures DataFrame for `cutoff_bj`'s trading day."""
    if raw_df is None or raw_df.empty:
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    valid = raw_df[raw_df["datetime"] > 0].copy()
    if valid.empty:
        return _enforce_raw_futures_dtypes(pd.DataFrame())
    bars: list[dict[str, Any]] = []
    for row in valid.itertuples(index=False):
        dt_ns = int(getattr(row, "datetime"))
        o = float(getattr(row, "open"))
        h = float(getattr(row, "high"))
        l = float(getattr(row, "low"))
        c = float(getattr(row, "close"))
        if not (np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and np.isfinite(c)):
            continue
        bars.append({
            "timestamp_ns": dt_ns,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": float(getattr(row, "volume", 0.0) or 0.0),
            "open_oi": float(getattr(row, "open_oi", 0.0) or 0.0),
            "close_oi": float(getattr(row, "close_oi", 0.0) or 0.0),
            "is_complete": True,
        })
    completed = filter_completed_bars_for_archive(bars, tf_name, cutoff_bj)
    run_date = (cutoff_bj.astimezone(SHANGHAI) if cutoff_bj.tzinfo else cutoff_bj.replace(tzinfo=SHANGHAI)).strftime("%Y-%m-%d")
    return _filter_df_to_trading_day(completed, tf_name, run_date)


def _make_live_tq_providers(
    *,
    fetch_main_cont_bars: bool = True,
) -> tuple[Callable[[Sequence[str]], dict[str, str]], Callable[[str, str, datetime], pd.DataFrame]]:
    """Build live TqApi resolvers sharing one short-lived session for KQ.m@ quotes + main-contract atomic bars."""
    prefetched: dict[tuple[str, str], pd.DataFrame] = {}

    def _resolve_and_prefetch(kqi_symbols: Sequence[str]) -> dict[str, str]:
        _ensure_tq_no_proxy()
        from tqsdk import TqApi, TqAuth

        cred_candidates = (
            PROJECT_ROOT / "data-collection-route" / "tianqin.txt",
            TIANQIN_DIR / "tianqin.txt",
        )
        user, pwd = None, None
        for cand in cred_candidates:
            if cand.is_file():
                user, pwd = resolve_credentials(credentials_file=cand)
                break
        if not user:
            user, pwd = resolve_credentials()
        api = TqApi(auth=TqAuth(user, pwd), disable_print=True)
        try:
            kqm_map = resolve_kqm_underlying_live(api, kqi_symbols)
            if fetch_main_cont_bars and kqm_map:
                unique_contracts = sorted(set(kqm_map.values()))
                data_lens = {"1m": 700, "3m": 260, "5m": 180, "1d": 15}
                serials: dict[tuple[str, str], pd.DataFrame] = {}
                for contract in unique_contracts:
                    for tf_name, dur in APPEND_ATOMIC_TFS:
                        try:
                            serials[(contract, tf_name)] = api.get_kline_serial(
                                contract, dur, data_length=data_lens[tf_name]
                            )
                        except Exception as exc:
                            print(f"[ArchiveAppend] 订阅主连合约 {contract} {tf_name} 失败: {exc}", flush=True)
                deadline = time.time() + 25.0
                while serials and time.time() < deadline:
                    ready = sum(
                        1
                        for df in serials.values()
                        if len(df) > 0 and bool((df["datetime"] > 0).any())
                    )
                    if ready >= len(serials):
                        break
                    api.wait_update(deadline=min(deadline, time.time() + 1.0))
                # One final drain to ensure trailing bars settled
                api.wait_update(deadline=time.time() + 1.0)
                for key, df in serials.items():
                    prefetched[key] = df.copy()
            return kqm_map
        finally:
            api.close()

    def _get_contract_bars(contract_symbol: str, tf_name: str, cutoff_bj: datetime) -> pd.DataFrame:
        raw_df = prefetched.get((contract_symbol, tf_name))
        if raw_df is None:
            return _enforce_raw_futures_dtypes(pd.DataFrame())
        return _tq_kline_df_to_completed_raw(raw_df, tf_name, cutoff_bj)

    return _resolve_and_prefetch, _get_contract_bars


def _make_live_tq_kqm_resolver() -> Callable[[Sequence[str]], dict[str, str]]:
    resolver, _ = _make_live_tq_providers(fetch_main_cont_bars=False)
    return resolver


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="天勤 15:30 日终收盘归档追加器 (archive_append)")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR, help="tq-pro-archive 根目录")
    parser.add_argument("--live-bars-dir", type=Path, default=DEFAULT_LIVE_BARS_DIR, help="live_collector bars 目录")
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR, help="状态与告警落盘目录")
    parser.add_argument("--scope", type=Path, default=DEFAULT_SCOPE_PATH, help="index_scope.json 路径")
    parser.add_argument("--symbols", nargs="+", default=None, help="限定追平的 KQ.i@ 品种列表")
    parser.add_argument("--allow-outside-window", action="store_true", help="允许在 15:25–16:00 窗口外执行（测试/补追用）")
    parser.add_argument("--skip-main-cont", action="store_true", help="跳过主力连续层续写")
    parser.add_argument("--offline-only", action="store_true", help="不建立天勤网络连接（仅本地测试/回落）")
    parser.add_argument("--replay-60d", action="store_true", help="仅执行最近 60 交易日自建主力判定回放对照")
    args = parser.parse_args(argv)

    if args.replay_60d:
        sc = json.loads(args.scope.read_text(encoding="utf-8-sig"))
        kqi_syms = args.symbols or [
            str(p["symbol"]) for p in sc.get("products", [])
            if p.get("enabled", True) and str(p.get("symbol", "")).startswith("KQ.i@")
        ]
        res = replay_main_contract_60d(args.archive_dir, kqi_syms, days=60, debounce_days=2, min_agreement=0.95)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    try:
        if args.offline_only:
            kqm_fn, mc_bars_fn = None, None
        else:
            kqm_fn, mc_bars_fn = _make_live_tq_providers(fetch_main_cont_bars=not args.skip_main_cont)
        receipt = run_archive_append(
            archive_dir=args.archive_dir,
            live_bars_dir=args.live_bars_dir,
            state_dir=args.state_dir,
            scope_path=args.scope,
            symbols_override=args.symbols,
            allow_outside_window=args.allow_outside_window,
            skip_main_cont=args.skip_main_cont,
            kqm_resolver=kqm_fn,
            contract_bars_provider=mc_bars_fn,
        )
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"[ArchiveAppend FAIL] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
