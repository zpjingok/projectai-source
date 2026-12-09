"""Single source of truth for equal-trading-minute session bar aggregation.

Bit-for-bit identical bucketing rule shared by:
  1. `pro_build_session_bars.py` / `pro_daily_sync.py` (offline Parquet archive builder)
  2. `live_collector.py` (real-time intraday session bar synthesizer from live 1m bars)
  3. `research-ui/tq_pro_archive_adapter.py` (on-demand session bar builder for historical contracts)
  4. `quant_lib/self_learner/data_guard.py` (backtest & self-learner session_bars alignment)

Rule:
  - Trading day boundary: adjacent bar gap >= 4h (14400s) AND previous bar falls in
    Shanghai daytime session [08:00, 16:00] (minutes 480..960 of Beijing wall-clock day).
  - Within each trading day, consecutive sub-bars (1m or 5m) are numbered 0, 1, 2, ...
    and bucketed by `intra_idx // (tf_minutes // sub_minutes)`.
  - For live rolling windows (which may start mid-day), `drop_leading_partial_day=True`
    discards session_id == 0 when >= 2 sessions exist so bucket alignment never drifts.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

import numpy as np
import pandas as pd

SHANGHAI_UTC_OFFSET_SEC = 8 * 3600
SHANGHAI_TZ = timezone(timedelta(hours=8))
SESSION_BAR_MINUTES: tuple[int, ...] = (10, 30, 60, 120, 240)
SESSION_BAR_TFS: tuple[str, ...] = tuple(f"{m}m" for m in SESSION_BAR_MINUTES)
SESSION_BAR_TF_TO_MIN: dict[str, int] = {f"{m}m": m for m in SESSION_BAR_MINUTES}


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
    """Aggregate UTC-nanosecond/second `1m` (or `5m`) DataFrame into equal-minute session bars."""
    m = int(n_min)
    sm = int(sub_minutes)
    if sm <= 0 or m <= sm or (m % sm) != 0:
        raise ValueError(f"n_min={m} must be an exact multiple strictly greater than sub_minutes={sm}")
    bars_per_bucket = m // sm
    sub_sec = sm * 60

    cols = [
        "datetime", "open_ts", "close_ts", "bar_minutes",
        "open", "high", "low", "close", "volume", "open_oi", "close_oi",
    ]
    if df_sub is None or df_sub.empty:
        return pd.DataFrame(columns=cols)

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
    return agg[cols]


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
                bucket_complete = members_complete and (
                    count == m or is_day_close_bar or bool(tail_day_closed_hint)
                )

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
