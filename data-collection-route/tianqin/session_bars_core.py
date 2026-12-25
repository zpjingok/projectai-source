"""Single source of truth for equal-trading-minute session bar aggregation and archive guards.

Bit-for-bit identical bucketing rule shared by:
  1. `pro_build_session_bars.py` / `pro_daily_sync.py` (offline Parquet archive builder)
  2. `live_collector.py` (real-time intraday session bar synthesizer from live 1m bars)
  3. `research-ui/tq_pro_archive_adapter.py` (on-demand session bar builder for historical contracts)
  4. `quant_lib/self_learner/data_guard.py` (backtest & self-learner session_bars alignment)

Rule:
  - Native TianQin downloads are restricted to irreducible atomic timeframes ("1d", "5m", "3m", "1m").
  - All 6 domestic intraday higher timeframes (10m, 15m, 30m, 60m, 120m, 240m) are derived in ONE STEP
    from atomic 1m (or 5m/3m fallback) into `session_bars/` using trading-day elapsed-minute bucketing.
  - Trading day boundary: adjacent bar gap >= 4h (14400s) AND previous bar falls in
    Shanghai daytime session [08:00, 16:00] (minutes 480..960 of Beijing wall-clock day).
  - Within each trading day, consecutive sub-bars (1m, 3m, or 5m) are numbered 0, 1, 2, ...
    and bucketed by `intra_idx // (tf_minutes // sub_minutes)`.
  - For live rolling windows (which may start mid-day), `drop_leading_partial_day=True`
    discards session_id == 0 when >= 2 sessions exist so bucket alignment never drifts.
  - Archive safety guards:
      * `strip_cross_decade_backfill` strips TianQin >365d cross-decade backfill segments.
      * `resolve_contract_storage_dir` routes CZCE 3-digit cycle contracts to `<EXCH_CONTRACT>__<YYYY>`.
      * `is_frozen_pre20_contract_dir` enforces SKIP_FROZEN on finalized <2020 single-contract dirs.
      * `assert_pre20_prefix_conserved` guarantees byte-exact immutability of <2020 rows in continuous tables.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

SHANGHAI_UTC_OFFSET_SEC = 8 * 3600
SHANGHAI_TZ = timezone(timedelta(hours=8))

# Frozen Pre-2020 cutoff: 2020-01-01 00:00:00 UTC == 2020-01-01 08:00:00 Asia/Shanghai
PRE20_CUTOFF_UTC_SEC: int = 1577836800
PRE20_CUTOFF_UTC_NS: int = PRE20_CUTOFF_UTC_SEC * 1_000_000_000
PRE20_CLAMP_BJ_NAIVE_DT: datetime = datetime(2020, 1, 1, 8, 0, 0)

# Irreducible atomic native timeframes for futures_index / futures_contracts
ATOMIC_FUTURES_NATIVE_TFS: tuple[tuple[str, int], ...] = (
    ("1d", 86400),
    ("5m", 300),
    ("3m", 180),
    ("1m", 60),
)
ATOMIC_FUTURES_TF_NAMES: tuple[str, ...] = tuple(tf for tf, _ in ATOMIC_FUTURES_NATIVE_TFS)

# Full 6-tier one-step derived equal-trading-minute session bar timeframes
SESSION_BAR_MINUTES: tuple[int, ...] = (10, 15, 30, 60, 120, 240)
SESSION_BAR_TFS: tuple[str, ...] = tuple(f"{m}m" for m in SESSION_BAR_MINUTES)
SESSION_BAR_TF_TO_MIN: dict[str, int] = {f"{m}m": m for m in SESSION_BAR_MINUTES}
SESSION_BAR_COLS: list[str] = [
    "datetime", "open_ts", "close_ts", "bar_minutes",
    "open", "high", "low", "close", "volume", "open_oi", "close_oi",
]

DEFAULT_MAX_GENERATION_GAP_DAYS: int = 365
_CZCE_3DIGIT_RE = re.compile(r"^CZCE\.[A-Za-z]+\d{3}$")
_SUFFIX_YEAR_RE = re.compile(r"__(\d{4})$")


class CrossDecadeMergeError(RuntimeError):
    """Raised when attempting to merge bars separated by > max_gap_days into one contract file."""


class FrozenArchiveError(RuntimeError):
    """Raised when attempting to write or rebuild a frozen <2020 single-contract directory."""


class Pre20PrefixViolationError(RuntimeError):
    """Raised when a continuous archive table's <2020 prefix row count or values would mutate."""


def _to_utc_seconds(dt_raw: np.ndarray) -> np.ndarray:
    if dt_raw.size == 0:
        return np.empty(0, dtype=np.int64)
    sample = abs(int(dt_raw[0]))
    if sample >= 10**15:
        return (dt_raw // 1_000_000_000).astype(np.int64)
    if sample >= 10**12:
        return (dt_raw // 1_000_000).astype(np.int64)
    if sample >= 10**10:
        return (dt_raw // 1_000).astype(np.int64)
    return dt_raw.astype(np.int64)


def _to_utc_ns(dt_raw: np.ndarray) -> np.ndarray:
    if dt_raw.size == 0:
        return np.empty(0, dtype=np.int64)
    return (_to_utc_seconds(dt_raw) * 1_000_000_000).astype(np.int64)


def _empty_session_bars_df() -> pd.DataFrame:
    return pd.DataFrame({
        "datetime": pd.Series(dtype="int64"),
        "open_ts": pd.Series(dtype="int64"),
        "close_ts": pd.Series(dtype="int64"),
        "bar_minutes": pd.Series(dtype="int32"),
        "open": pd.Series(dtype="float64"),
        "high": pd.Series(dtype="float64"),
        "low": pd.Series(dtype="float64"),
        "close": pd.Series(dtype="float64"),
        "volume": pd.Series(dtype="float64"),
        "open_oi": pd.Series(dtype="float64"),
        "close_oi": pd.Series(dtype="float64"),
    })


def _enforce_session_bars_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return _empty_session_bars_df()
    out = df[SESSION_BAR_COLS].copy()
    out["datetime"] = out["datetime"].astype("int64")
    out["open_ts"] = out["open_ts"].astype("int64")
    out["close_ts"] = out["close_ts"].astype("int64")
    out["bar_minutes"] = out["bar_minutes"].astype("int32")
    for c in ("open", "high", "low", "close", "volume", "open_oi", "close_oi"):
        out[c] = out[c].astype("float64")
    return out


def strip_cross_decade_backfill(
    data: pd.DataFrame | Sequence[dict[str, Any]],
    max_gap_days: int = DEFAULT_MAX_GENERATION_GAP_DAYS,
) -> Any:
    """Strip historical-generation backfill segments separated by > max_gap_days.

    Supports both Parquet/tqsdk DataFrames (with `datetime` column) and live_collector
    bar dict lists (with `timestamp_ns` or `time`). Keeps only the latest contiguous
    generation after the last gap exceeding `max_gap_days`.
    """
    max_gap_sec = int(max_gap_days) * 86400

    if isinstance(data, pd.DataFrame):
        if data.empty or len(data) <= 1 or "datetime" not in data.columns:
            return data.copy()
        work = data.sort_values("datetime").reset_index(drop=True)
        secs = _to_utc_seconds(work["datetime"].to_numpy(dtype=np.int64))
        diffs = np.diff(secs)
        gap_idxs = np.flatnonzero(diffs > max_gap_sec)
        if gap_idxs.size == 0:
            return work
        cut = int(gap_idxs[-1]) + 1
        return work.iloc[cut:].reset_index(drop=True)

    bars = [b for b in (data or []) if isinstance(b, dict)]
    if len(bars) <= 1:
        return list(bars)

    indexed: list[tuple[int, int, dict[str, Any]]] = []
    for pos, b in enumerate(bars):
        raw_ns = b.get("timestamp_ns")
        if raw_ns is not None and str(raw_ns).strip():
            try:
                u_sec = int(raw_ns) // 1_000_000_000
            except (ValueError, TypeError):
                u_sec = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
        elif b.get("time") is not None:
            u_sec = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
        else:
            continue
        indexed.append((u_sec, pos, b))

    if len(indexed) <= 1:
        return [x[2] for x in indexed]

    indexed.sort(key=lambda x: (x[0], x[1]))
    secs = np.array([x[0] for x in indexed], dtype=np.int64)
    diffs = np.diff(secs)
    gap_idxs = np.flatnonzero(diffs > max_gap_sec)
    if gap_idxs.size == 0:
        return [x[2] for x in indexed]
    cut = int(gap_idxs[-1]) + 1
    return [x[2] for x in indexed[cut:]]


def assert_no_cross_decade_merge(
    existing_df: pd.DataFrame | None,
    delta_df: pd.DataFrame | None,
    *,
    max_gap_days: int = DEFAULT_MAX_GENERATION_GAP_DAYS,
    target_label: str = "",
) -> None:
    """Reject merging two DataFrames into a single contract file if separated by > max_gap_days."""
    if existing_df is None or existing_df.empty or delta_df is None or delta_df.empty:
        return
    if "datetime" not in existing_df.columns or "datetime" not in delta_df.columns:
        return
    sec_old = _to_utc_seconds(existing_df["datetime"].to_numpy(dtype=np.int64))
    sec_new = _to_utc_seconds(delta_df["datetime"].to_numpy(dtype=np.int64))
    combined = np.unique(np.concatenate([sec_old, sec_new]))
    if combined.size < 2:
        return
    max_gap_sec = int(np.diff(combined).max())
    if max_gap_sec > int(max_gap_days) * 86400:
        raise CrossDecadeMergeError(
            f"CROSS_DECADE_MERGE_REJECTED: {target_label} "
            f"gap={max_gap_sec / 86400.0:.1f}d > {max_gap_days}d"
        )


def is_czce_three_digit_contract(contract_symbol: str) -> bool:
    """True for CZCE 3-digit cycle contracts (e.g. CZCE.OI701, CZCE.CF605, CZCE.CJ705)."""
    return bool(_CZCE_3DIGIT_RE.match(str(contract_symbol or "").strip()))


def prod_dir_from_contract(contract_symbol: str) -> str:
    """Map e.g. 'DCE.p2701' -> 'DCE_p', 'CZCE.OI701' -> 'CZCE_OI', 'CFFEX.IM2612' -> 'CFFEX_IM'."""
    exch, code = contract_symbol.split(".", 1)
    m = re.match(r"^([A-Za-z]+)\d+$", code)
    prod = m.group(1) if m else code
    return f"{exch}_{prod}"


def is_frozen_pre20_contract_dir(contract_dir: Path) -> tuple[bool, str]:
    """Check whether a single-contract directory is frozen (<2020 finalized history).

    Returns (True, reason) when ANY of the following holds:
      1. Directory name carries a `<2020` generation suffix (`__2016..__2019`, etc.).
      2. `_done.json` exists and records `win_end` or `dom_end` strictly `< "2020-01-01"`.
      3. Any existing non-empty `*.parquet` inside the directory has `max(datetime) < PRE20_CUTOFF_UTC_NS`.
    """
    name = contract_dir.name
    m_suf = _SUFFIX_YEAR_RE.search(name)
    if m_suf is not None:
        yr = int(m_suf.group(1))
        if yr < 2020:
            return True, f"suffix_year_{yr}_pre2020"

    if not contract_dir.is_dir():
        return False, ""

    done_path = contract_dir / "_done.json"
    if done_path.is_file():
        try:
            meta = json.loads(done_path.read_text(encoding="utf-8"))
            for key in ("win_end", "dom_end"):
                val = str(meta.get(key) or "")[:10]
                if len(val) == 10 and val < "2020-01-01":
                    return True, f"done_json_{key}_{val}_pre2020"
        except Exception:
            pass

    for pf in sorted(contract_dir.glob("*.parquet")):
        if pf.name.endswith(".tmp.parquet") or pf.stat().st_size == 0:
            continue
        try:
            tbl = pq.read_table(pf, columns=["datetime"])
            arr = tbl["datetime"].to_numpy()
            if arr.size > 0:
                max_ns = int(_to_utc_ns(arr).max())
                if max_ns < PRE20_CUTOFF_UTC_NS:
                    return True, f"parquet_max_lt_2020:{pf.name}"
        except Exception:
            continue

    return False, ""


def assert_not_frozen_contract_dir(contract_dir: Path) -> None:
    """Hard guard refusing any write/rebuild inside a frozen <2020 contract directory."""
    frozen, reason = is_frozen_pre20_contract_dir(contract_dir)
    if frozen:
        raise FrozenArchiveError(f"SKIP_FROZEN:{contract_dir}:{reason}")


def _dir_latest_utc_sec(d: Path) -> int | None:
    latest: int | None = None
    if not d.is_dir():
        return None
    for pf in d.glob("*.parquet"):
        if pf.name.endswith(".tmp.parquet") or pf.stat().st_size == 0:
            continue
        try:
            arr = pq.read_table(pf, columns=["datetime"])["datetime"].to_numpy()
            if arr.size > 0:
                v = int(_to_utc_seconds(arr).max())
                if latest is None or v > latest:
                    latest = v
        except Exception:
            continue
    return latest


def resolve_contract_storage_dir(
    contracts_root: Path,
    contract_symbol: str,
    *,
    df_hint: pd.DataFrame | None = None,
    reference_dt: datetime | None = None,
    max_gap_days: int = DEFAULT_MAX_GENERATION_GAP_DAYS,
) -> tuple[str, str, Path]:
    """Route a single contract to its canonical directory under `contracts_root`.

    Defense B:
      - If `contract_symbol` is a CZCE 3-digit cycle contract OR any `<EXCH_CONTRACT>__<YYYY>`
        historical generation directory already exists on disk under `<EXCH_PROD>/`,
        NEVER route to the unsuffixed directory `<EXCH_CONTRACT>`.
      - Route deterministically to `<EXCH_CONTRACT>__<YYYY>` matching the current generation year
        (reusing an existing non-frozen `>=2020` generation dir within `max_gap_days` if present).
    """
    prod_dir_name = prod_dir_from_contract(contract_symbol)
    base_name = contract_symbol.replace("KQ.i@", "").replace("KQ.m@", "").replace(".", "_")
    prod_path = contracts_root / prod_dir_name

    existing_suffixed: list[tuple[int, Path]] = []
    if prod_path.is_dir():
        pat = re.compile(rf"^{re.escape(base_name)}__(\d{{4}})$")
        for d in sorted(prod_path.iterdir()):
            if not d.is_dir():
                continue
            m = pat.match(d.name)
            if m:
                existing_suffixed.append((int(m.group(1)), d))

    needs_year_suffix = is_czce_three_digit_contract(contract_symbol) or bool(existing_suffixed)
    if not needs_year_suffix:
        return prod_dir_name, base_name, prod_path / base_name

    if df_hint is not None and not df_hint.empty and "datetime" in df_hint.columns:
        cleaned = strip_cross_decade_backfill(df_hint, max_gap_days=max_gap_days)
        secs = _to_utc_seconds(cleaned["datetime"].to_numpy(dtype=np.int64))
        first_sec = int(secs[0])
        last_sec = int(secs[-1])
        first_year = datetime.fromtimestamp(first_sec, tz=SHANGHAI_TZ).year
        last_year = datetime.fromtimestamp(last_sec, tz=SHANGHAI_TZ).year
    else:
        ref = reference_dt if reference_dt is not None else datetime.now(SHANGHAI_TZ)
        ref_tz = ref if ref.tzinfo is not None else ref.replace(tzinfo=SHANGHAI_TZ)
        first_sec = last_sec = int(ref_tz.timestamp())
        first_year = last_year = int(ref_tz.year)

    max_gap_sec = int(max_gap_days) * 86400
    # 1. Reuse existing non-frozen (>=2020) generation directory matching this generation
    for yr, d in reversed(existing_suffixed):
        if yr < 2020:
            continue
        frozen, _ = is_frozen_pre20_contract_dir(d)
        if frozen:
            continue
        d_latest = _dir_latest_utc_sec(d)
        if d_latest is not None and abs(first_sec - d_latest) <= max_gap_sec:
            return prod_dir_name, d.name, d
        if yr in (first_year, last_year):
            return prod_dir_name, d.name, d

    # 2. Otherwise allocate `<EXCH_CONTRACT>__<first_year>`
    target_name = f"{base_name}__{first_year}"
    return prod_dir_name, target_name, prod_path / target_name


def assert_pre20_prefix_conserved(
    old_df: pd.DataFrame | None,
    new_df: pd.DataFrame,
    *,
    target_label: str = "",
) -> None:
    """Verify byte-exact conservation of all rows strictly `< 2020-01-01 00:00:00 UTC`."""
    if old_df is None or old_df.empty:
        return
    if "datetime" not in old_df.columns:
        return

    old_ns = _to_utc_ns(old_df["datetime"].to_numpy(dtype=np.int64))
    old_mask = old_ns < PRE20_CUTOFF_UTC_NS
    if not np.any(old_mask):
        return

    old_pre = old_df.loc[old_mask].copy()
    old_pre["_sort_ns"] = old_ns[old_mask]
    old_pre = old_pre.sort_values("_sort_ns").drop(columns=["_sort_ns"]).reset_index(drop=True)

    if new_df is None or new_df.empty or "datetime" not in new_df.columns:
        raise Pre20PrefixViolationError(
            f"PRE20_PREFIX_LOST:{target_label}:old_rows={len(old_pre)},new_rows=0"
        )

    new_ns = _to_utc_ns(new_df["datetime"].to_numpy(dtype=np.int64))
    new_mask = new_ns < PRE20_CUTOFF_UTC_NS
    new_pre = new_df.loc[new_mask].copy()
    new_pre["_sort_ns"] = new_ns[new_mask]
    new_pre = new_pre.sort_values("_sort_ns").drop(columns=["_sort_ns"]).reset_index(drop=True)

    if len(new_pre) != len(old_pre):
        raise Pre20PrefixViolationError(
            f"PRE20_PREFIX_ROWCOUNT_MISMATCH:{target_label}:old={len(old_pre)},new={len(new_pre)}"
        )

    for col in old_pre.columns:
        if col not in new_pre.columns:
            raise Pre20PrefixViolationError(
                f"PRE20_PREFIX_COLUMN_MISSING:{target_label}:col={col}"
            )
        a = old_pre[col].to_numpy()
        b = new_pre[col].to_numpy()
        if np.issubdtype(a.dtype, np.floating) or np.issubdtype(b.dtype, np.floating):
            eq = np.array_equal(a.astype(np.float64), b.astype(np.float64), equal_nan=True)
        else:
            eq = np.array_equal(a, b)
        if not eq:
            raise Pre20PrefixViolationError(
                f"PRE20_PREFIX_VALUE_MUTATED:{target_label}:col={col}"
            )


def write_parquet_guarded(
    df: pd.DataFrame,
    target: Path,
    *,
    enforce_pre20_prefix: bool = True,
    is_contract_dir: bool = False,
) -> None:
    """Atomically write Parquet with SKIP_FROZEN and <2020 prefix conservation hard guards."""
    if is_contract_dir:
        assert_not_frozen_contract_dir(target.parent)

    if enforce_pre20_prefix and target.is_file() and target.stat().st_size > 0:
        old_df = pd.read_parquet(target)
        assert_pre20_prefix_conserved(old_df, df, target_label=str(target))

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    try:
        df.to_parquet(tmp, index=False, compression="zstd")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def assign_trading_session_ids_from_utc_sec(utc_sec: np.ndarray) -> np.ndarray:
    """Assign monotonically increasing trading session IDs from UTC epoch seconds."""
    n = int(utc_sec.size)
    if n == 0:
        return np.empty(0, dtype=np.int64)
    bj_sec = utc_sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60

    diff_sec = np.diff(utc_sec, prepend=utc_sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]

    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    return np.cumsum(is_new_day.astype(np.int64))


def assign_trading_session_ids(dt_ns: np.ndarray) -> np.ndarray:
    """Assign trading session IDs from UTC nanosecond/second timestamps."""
    return assign_trading_session_ids_from_utc_sec(_to_utc_seconds(np.asarray(dt_ns, dtype=np.int64)))


def aggregate_df_to_session_bars(
    df_sub: pd.DataFrame,
    n_min: int,
    *,
    sub_minutes: int = 1,
) -> pd.DataFrame:
    """Aggregate UTC-nanosecond/second `1m` (or `3m`/`5m`) DataFrame into equal-minute session bars."""
    m = int(n_min)
    sm = int(sub_minutes)
    if sm <= 0 or m <= sm or (m % sm) != 0:
        raise ValueError(f"n_min={m} must be an exact multiple strictly greater than sub_minutes={sm}")
    bars_per_bucket = m // sm
    sub_sec = sm * 60

    if df_sub is None or df_sub.empty:
        return _empty_session_bars_df()

    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    sec = _to_utc_seconds(dt_raw)
    dt_ns = sec * 1_000_000_000
    session_ids = assign_trading_session_ids_from_utc_sec(sec)

    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)

    if "volume" not in work.columns:
        work["volume"] = 0.0
    if "open_oi" not in work.columns:
        work["open_oi"] = work["open_interest"] if "open_interest" in work.columns else 0.0
    if "close_oi" not in work.columns:
        work["close_oi"] = work["open_interest"] if "open_interest" in work.columns else work["open_oi"]

    agg = (
        work.assign(_g=group_key, _ns=dt_ns, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            datetime=("_ns", "first"),
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            open_oi=("open_oi", "first"),
            close_oi=("close_oi", "last"),
            n_sub=("_ns", "count"),
        )
        .reset_index(drop=True)
    )
    agg["open_ts"] = agg["first_sec"].astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec).astype("int64")
    agg["bar_minutes"] = (agg["n_sub"] * sm).astype("int32")
    return _enforce_session_bars_dtypes(agg)


def compute_incremental_session_rollback_cut_sec(
    existing_sb: pd.DataFrame | None,
    sub_utc_sec: np.ndarray,
    *,
    rollback_trading_days: int = 2,
    min_rollback_utc_sec: int = PRE20_CUTOFF_UTC_SEC,
) -> int | None:
    """Compute the exact trading-day start UTC second to roll back to for incremental session re-aggregation.

    Rolls back at least `rollback_trading_days` complete trading days before `existing_sb`'s tail
    (landing on the exact first sub-bar of that trading day, e.g. 21:00 night open or 09:00/09:15/09:30
    day open), and hard-clamps the rollback cut `>= min_rollback_utc_sec` (default 2020-01-01 UTC).

    Returns:
      - `int` UTC second of the rollback boundary (>= `min_rollback_utc_sec`), or
      - `None` if `sub_utc_sec` contains no trading day starting >= `min_rollback_utc_sec` (no-op).
    """
    if sub_utc_sec.size == 0:
        return None
    sub_sids = assign_trading_session_ids_from_utc_sec(sub_utc_sec)
    _, first_indices = np.unique(sub_sids, return_index=True)
    session_start_secs = sub_utc_sec[first_indices]

    if existing_sb is None or existing_sb.empty:
        return int(session_start_secs[0])

    if "open_ts" in existing_sb.columns:
        exist_open_sec = _to_utc_seconds(existing_sb["open_ts"].to_numpy(dtype=np.int64))
    else:
        exist_open_sec = _to_utc_seconds(existing_sb["datetime"].to_numpy(dtype=np.int64))

    exist_last_sec = int(exist_open_sec.max())
    anchor_pos = int(np.searchsorted(session_start_secs, exist_last_sec, side="right")) - 1
    if anchor_pos < 0:
        cut_pos = 0
    else:
        cut_pos = max(0, anchor_pos - max(0, int(rollback_trading_days)))

    # Hard-clamp rollback boundary >= min_rollback_utc_sec (never re-aggregate <2020 prefix)
    min_cut = int(min_rollback_utc_sec)
    while cut_pos < session_start_secs.size and int(session_start_secs[cut_pos]) < min_cut:
        cut_pos += 1

    if cut_pos >= session_start_secs.size:
        return None
    return int(session_start_secs[cut_pos])


def incremental_update_session_bars(
    existing_sb: pd.DataFrame | None,
    df_sub: pd.DataFrame,
    n_min: int,
    *,
    sub_minutes: int = 1,
    rollback_trading_days: int = 2,
    min_rollback_utc_sec: int = PRE20_CUTOFF_UTC_SEC,
) -> pd.DataFrame:
    """Incrementally update an existing session_bars DataFrame by rolling back >= 2 trading days.

    Slices `df_sub` from the exact trading-day start `cut_sec` (>= `min_rollback_utc_sec`),
    re-aggregates only the tail sessions in one step, and splices seamlessly onto the untouched
    prefix of `existing_sb`. Guaranteed bit-for-bit identical to full-history re-aggregation.
    """
    m = int(n_min)
    sm = int(sub_minutes)
    if sm <= 0 or m <= sm or (m % sm) != 0:
        raise ValueError(f"n_min={m} must be an exact multiple strictly greater than sub_minutes={sm}")

    if df_sub is None or df_sub.empty:
        return _enforce_session_bars_dtypes(existing_sb) if existing_sb is not None else _empty_session_bars_df()

    if existing_sb is None or existing_sb.empty:
        return aggregate_df_to_session_bars(df_sub, m, sub_minutes=sm)

    work_sub = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sub_sec = _to_utc_seconds(work_sub["datetime"].to_numpy(dtype=np.int64))

    work_exist = _enforce_session_bars_dtypes(existing_sb)
    work_exist = work_exist.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)

    cut_sec = compute_incremental_session_rollback_cut_sec(
        work_exist,
        sub_sec,
        rollback_trading_days=rollback_trading_days,
        min_rollback_utc_sec=min_rollback_utc_sec,
    )
    if cut_sec is None:
        return work_exist

    exist_open_sec = _to_utc_seconds(work_exist["open_ts"].to_numpy(dtype=np.int64))
    prefix_sb = work_exist.loc[exist_open_sec < cut_sec].copy()
    tail_sub = work_sub.loc[sub_sec >= cut_sec].copy()
    tail_sb = aggregate_df_to_session_bars(tail_sub, m, sub_minutes=sm)

    if prefix_sb.empty:
        return tail_sb
    if tail_sb.empty:
        return _enforce_session_bars_dtypes(prefix_sb)

    merged = (
        pd.concat([prefix_sb, tail_sb], ignore_index=True)
        .drop_duplicates(subset=["datetime"], keep="last")
        .sort_values("datetime")
        .reset_index(drop=True)
    )
    return _enforce_session_bars_dtypes(merged)


def aggregate_live_1m_bars_to_session_bars(
    live_1m_bars: Sequence[dict[str, Any]],
    n_min: int,
    *,
    drop_leading_partial_day: bool = True,
    tail_day_closed_hint: bool = False,
) -> list[dict[str, Any]]:
    """Synthesize live chart-ready equal-minute session bars from normalized live 1m bars.

    Input `live_1m_bars` follow `live_collector.py` schema:
      - `time`: Shanghai wall-clock epoch seconds (UTC + 8h)
      - `timestamp_ns` (optional): true UTC nanoseconds
      - `open`, `high`, `low`, `close`, `volume`, `open_interest`, `is_complete`, `source_time`

    Output bars match `live_collector.py` / `merge_chart_rows` schema verbatim, with exact
    bucket boundaries identical to `aggregate_df_to_session_bars`.
    """
    m = int(n_min)
    if m <= 1:
        raise ValueError(f"n_min must be > 1, got {m}")
    if not live_1m_bars:
        return []

    # Sort & deduplicate by UTC second
    parsed: list[tuple[int, dict[str, Any]]] = []
    for b in live_1m_bars:
        if not isinstance(b, dict):
            continue
        raw_ns = b.get("timestamp_ns")
        if raw_ns is not None and str(raw_ns).strip():
            try:
                utc_sec = int(raw_ns) // 1_000_000_000
            except (ValueError, TypeError):
                utc_sec = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
        else:
            utc_sec = int(b["time"]) - SHANGHAI_UTC_OFFSET_SEC
        parsed.append((utc_sec, b))
    if not parsed:
        return []

    parsed.sort(key=lambda x: x[0])
    dedup_map: dict[int, dict[str, Any]] = {}
    for u, b in parsed:
        dedup_map[u] = b
    utc_secs = np.array(sorted(dedup_map.keys()), dtype=np.int64)
    bars_ordered = [dedup_map[int(u)] for u in utc_secs]

    session_ids = assign_trading_session_ids_from_utc_sec(utc_secs)
    unique_sessions = np.unique(session_ids)
    start_idx = 0
    if drop_leading_partial_day and unique_sessions.size >= 2:
        # Discard session 0 because a rolling 8000-bar 1m window typically starts mid-session.
        start_idx = int(np.searchsorted(session_ids, unique_sessions[1], side="left"))

    utc_secs = utc_secs[start_idx:]
    session_ids = session_ids[start_idx:]
    bars_ordered = bars_ordered[start_idx:]
    if not bars_ordered:
        return []

    # Bucket within each trading day
    out: list[dict[str, Any]] = []
    n_total = len(bars_ordered)
    i = 0
    while i < n_total:
        sid = int(session_ids[i])
        day_end = i + 1
        while day_end < n_total and int(session_ids[day_end]) == sid:
            day_end += 1
        is_last_day = day_end == n_total

        day_len = day_end - i
        for offset in range(0, day_len, m):
            g_start = i + offset
            g_end = min(i + offset + m, day_end)
            group = bars_ordered[g_start:g_end]
            g_secs = utc_secs[g_start:g_end]
            first = group[0]
            last = group[-1]
            count = len(group)
            is_last_bucket_overall = is_last_day and (g_end == day_end)

            first_utc = int(g_secs[0])
            last_utc = int(g_secs[-1])
            close_utc = last_utc + 60
            wall_time = first_utc + SHANGHAI_UTC_OFFSET_SEC
            source_time = datetime.fromtimestamp(first_utc, timezone.utc).astimezone(SHANGHAI_TZ).isoformat(timespec="seconds")
            bar_end_iso = datetime.fromtimestamp(close_utc, timezone.utc).astimezone(SHANGHAI_TZ).isoformat(timespec="seconds")

            members_complete = all(g.get("is_complete") is not False for g in group)
            last_close_bj_hm = datetime.fromtimestamp(close_utc, timezone.utc).astimezone(SHANGHAI_TZ).strftime("%H:%M")
            is_day_close_bar = last_close_bj_hm in ("15:00", "15:15")

            if not is_last_bucket_overall:
                # Any historical bucket before the very last live bucket is closed once its members are closed.
                bucket_complete = members_complete
            else:
                # Under-filled tail buckets (count < m) close ONLY at true trading-day end (15:00 / 15:15 CST)
                # once their final 1m bar is complete. `tail_day_closed_hint` is kept solely for signature
                # compatibility and never allowed to bypass day-end completion on night/cross-night/break tails.
                _ = tail_day_closed_hint
                bucket_complete = members_complete and (count == m or is_day_close_bar)

            out.append({
                "time": int(wall_time),
                "source_time": source_time,
                "timestamp_ns": str(first_utc * 1_000_000_000),
                "bar_start": source_time,
                "bar_end": bar_end_iso,
                "open": float(first["open"]),
                "high": max(float(g["high"]) for g in group),
                "low": min(float(g["low"]) for g in group),
                "close": float(last["close"]),
                "volume": sum(float(g.get("volume") or 0.0) for g in group),
                "open_interest": float(last.get("open_interest") or 0.0),
                "components_count": count,
                "bar_minutes": count,
                "is_complete": bool(bucket_complete),
                "gap_before": False,
                "aggregation_policy": "tq_pro_session_bars_from_1m",
            })
        i = day_end
    return out
