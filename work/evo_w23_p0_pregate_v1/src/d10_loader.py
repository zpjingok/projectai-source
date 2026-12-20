"""Local-only D10 pure-OHLC PyArrow pushdown loader & E01/01c 60m session bar aggregator.

NEVER imported by verify.py or offline public checks (which remain 100% pure stdlib).
Enforces:
- Strict D10 10-symbol & manifest path whitelist BEFORE opening any file.
- Footer-only datetime unit inference (NEVER calls read_row_group(0)).
- Column projection strictly limited to ['datetime', 'open', 'high', 'low', 'close'] (ZERO volume/OI).
- PyArrow predicate pushdown [('datetime', '<', 1704038400 * unit_div)] BEFORE materializing rows.
- Exact E01/01c 60m session aggregation + hard close_ts < 1704067200 assertion.
- Exact integer price scaling with zero rounding residual verification.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .binding import (
    D10_SYMBOLS_SET,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)
from .exact_math import scale_ohlc_series_exact

OHLC_ALLOWED_COLUMNS: Tuple[str, ...] = ("datetime", "open", "high", "low", "close")
FORBIDDEN_MARKET_COLUMNS = frozenset({"volume", "open_interest", "close_oi", "oi", "amount", "turnover"})


@dataclass
class LoadedSegment60m:
    symbol: str
    contract_id: str
    dom_start_date: str
    dom_end_date: str
    segment_key: str
    sub_minutes: int
    source_path: str
    open_ts: List[int]
    close_ts: List[int]
    o_int: List[int]
    h_int: List[int]
    l_int: List[int]
    c_int: List[int]
    active_mask: List[bool]
    gap_break: List[bool]
    n_raw_rows_materialized: int
    n_cross24_dropped: int
    n_active_main: int


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _bar_calendar_date_shanghai(ts_shanghai: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc).strftime("%Y-%m-%d")


def _infer_datetime_unit_footer(pq_path: Path) -> Tuple[str, int, int, List[str]]:
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    names = list(pf.schema_arrow.names)
    num_rows = int(md.num_rows)
    if num_rows == 0 or md.num_row_groups == 0:
        return "EMPTY", 1, 0, names
    col_idx = names.index("datetime")
    min_val = int(md.row_group(0).column(col_idx).statistics.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, num_rows, names
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, num_rows, names
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, num_rows, names
    return "UTC_SECONDS_INT64", 1, num_rows, names


def load_d_segments_and_trading_dates(
    repo_root: Path,
    symbol: str,
    rel_manifest_path: str,
) -> Tuple[List[Tuple[str, str, str]], List[str]]:
    """Load 2016-01-01..2023-12-31 dominant contract segments and sorted official trading dates."""
    if symbol not in D10_SYMBOLS_SET:
        raise ValueError(f"SYMBOL_NOT_IN_D10: {symbol}")
    fp = repo_root / rel_manifest_path
    rows = json.loads(fp.read_text(encoding="utf-8"))
    vk = next(k for k in rows[0] if k != "date")
    segs: List[List[str]] = []
    trading_dates: List[str] = []
    for r in rows:
        ds = str(r["date"])[:10]
        if ds < "2016-01-01" or ds > "2023-12-31":
            continue
        c = str(r.get(vk) or "").strip()
        if not c:
            continue
        trading_dates.append(ds)
        if not segs or segs[-1][0] != c:
            segs.append([c, ds, ds])
        else:
            segs[-1][2] = ds
    return [(a, b, c) for a, b, c in segs], sorted(set(trading_dates))


def load_contract_segment_60m_pure_ohlc(
    *,
    repo_root: Path,
    symbol: str,
    contract_id: str,
    dom_start_date: str,
    dom_end_date: str,
    rel_source_path: str,
    sub_minutes: int,
    symbol_trading_dates: Sequence[str],
    expected_e01_rows: Optional[int] = None,
) -> LoadedSegment60m:
    """Read pure OHLC via PyArrow pushdown (< 1704038400 UTC), aggregate 60m bars, scale to exact ints."""
    import numpy as np
    import pyarrow.parquet as pq

    if symbol not in D10_SYMBOLS_SET:
        raise ValueError(f"SYMBOL_NOT_IN_D10: {symbol}")
    fp = repo_root / rel_source_path
    if fp.is_symlink():
        raise ValueError(f"SYMLINK_FORBIDDEN: {rel_source_path}")

    cols = list(OHLC_ALLOWED_COLUMNS)
    for c in cols:
        if c.lower() in FORBIDDEN_MARKET_COLUMNS:
            raise ValueError(f"FORBIDDEN_COLUMN_REQUESTED: {c}")
    _, div, footer_rows, schema_names = _infer_datetime_unit_footer(fp)
    for req_c in cols:
        if req_c not in schema_names:
            raise ValueError(f"MISSING_OHLC_COL:{req_c} in {rel_source_path}")
    if footer_rows == 0:
        raise ValueError(f"EMPTY_CONTRACT_PARQUET: {rel_source_path}")

    cut_raw = int(D_CUTOFF_UTC_SEC) * int(div)
    flt = [("datetime", "<", cut_raw)]
    table = pq.read_table(fp, columns=cols, filters=flt)
    if set(table.column_names) != set(cols):
        raise ValueError(f"COLUMN_PROJECTION_BREACH: {table.column_names}")
    for cn in table.column_names:
        if cn.lower() in FORBIDDEN_MARKET_COLUMNS:
            raise ValueError(f"FORBIDDEN_VOL_OI_MATERIALIZED: {cn}")

    df_sub = table.to_pandas()
    n_raw = int(len(df_sub))
    if expected_e01_rows is not None and n_raw != int(expected_e01_rows):
        raise ValueError(f"E01_ROW_MISMATCH:{symbol}:{contract_id}: {n_raw} != {expected_e01_rows}")
    if n_raw == 0:
        raise ValueError(f"ZERO_ROWS_PRE2024:{symbol}:{contract_id}")
    max_raw = int(df_sub["datetime"].max())
    if max_raw >= cut_raw:
        raise ValueError(f"PUSHDOWN_CUTOFF_BREACH:{rel_source_path}: {max_raw} >= {cut_raw}")

    sm = int(sub_minutes)
    bars_per_bucket = 60 // sm
    sub_sec = sm * 60
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    sec = dt_raw // div
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np.cumsum(is_new_day.astype(np.int64))
    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)
    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .reset_index(drop=True)
    )
    o_ts_all = agg["first_sec"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts_all = agg["last_sec"].to_numpy(dtype=np.int64) + sub_sec + SHANGHAI_UTC_OFFSET_SEC
    keep_d = c_ts_all < D_CUTOFF_SHANGHAI_SEC
    n_drop24 = int((~keep_d).sum())

    open_ts = o_ts_all[keep_d].tolist()
    close_ts = c_ts_all[keep_d].tolist()
    o_flt = agg["open"].to_numpy(dtype=np.float64)[keep_d].tolist()
    h_flt = agg["high"].to_numpy(dtype=np.float64)[keep_d].tolist()
    l_flt = agg["low"].to_numpy(dtype=np.float64)[keep_d].tolist()
    c_flt = agg["close"].to_numpy(dtype=np.float64)[keep_d].tolist()

    if not close_ts or max(close_ts) >= D_CUTOFF_SHANGHAI_SEC:
        raise ValueError(f"POST_2023_CLOSE_TS_BREACH:{contract_id}")

    o_int, h_int, l_int, c_int, _ = scale_ohlc_series_exact(o_flt, h_flt, l_flt, c_flt, price_scale=PRICE_SCALE)

    dom_start_ts = _parse_date_wall_start(dom_start_date)
    dom_end_excl = min(_parse_date_wall_end_excl(dom_end_date), D_CUTOFF_SHANGHAI_SEC)
    n = len(close_ts)
    active_mask = [(dom_start_ts <= open_ts[i] < dom_end_excl) for i in range(n)]
    n_active = sum(1 for x in active_mask if x)
    if n_active == 0:
        raise ValueError(f"EMPTY_ACTIVE_WINDOW:{symbol}:{contract_id}")

    gap_break = [False] * n
    for i in range(1, n):
        dt_gap = open_ts[i] - close_ts[i - 1]
        if open_ts[i] < close_ts[i - 1] or close_ts[i] <= open_ts[i]:
            gap_break[i] = True
            continue
        if dt_gap > 0 and active_mask[i] and active_mask[i - 1]:
            d_prev = _bar_calendar_date_shanghai(open_ts[i - 1])
            d_curr = _bar_calendar_date_shanghai(open_ts[i])
            if d_curr > d_prev:
                c_prev_date = _bar_calendar_date_shanghai(close_ts[i - 1])
                skipped = [d for d in symbol_trading_dates if c_prev_date < d < d_curr]
                if skipped:
                    gap_break[i] = True

    return LoadedSegment60m(
        symbol=symbol,
        contract_id=contract_id,
        dom_start_date=dom_start_date,
        dom_end_date=dom_end_date,
        segment_key=f"{contract_id}|{dom_start_date}|{dom_end_date}",
        sub_minutes=sm,
        source_path=rel_source_path,
        open_ts=open_ts,
        close_ts=close_ts,
        o_int=o_int,
        h_int=h_int,
        l_int=l_int,
        c_int=c_int,
        active_mask=active_mask,
        gap_break=gap_break,
        n_raw_rows_materialized=n_raw,
        n_cross24_dropped=n_drop24,
        n_active_main=n_active,
    )
