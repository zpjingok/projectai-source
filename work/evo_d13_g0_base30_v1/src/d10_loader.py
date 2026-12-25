"""Local-only D10 pure-OHLC PyArrow pushdown loader, 01c 30m/60m session aggregation,
30m -> 60m re-aggregation reconciliation, and expected_slots index builder.

NEVER imported by verify.py or offline stdlib tests.
Strictly enforces:
- ZERO directory listing on market-data/ (reads ONLY paths pre-locked in private_local/INPUT_MANIFEST.json).
- Footer-only datetime unit inspection (never reads row groups before pushdown).
- Column whitelist strictly limited to ['datetime', 'open', 'high', 'low', 'close'].
- PyArrow predicate pushdown [('datetime', '<', 1704038400 * unit_div)].
- E01_ROW_MISMATCH exact raw row count check untouched.
- Exact integer price scaling (PRICE_SCALE=10000) with zero rounding residual.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .binding import (
    D10_SYMBOLS_SET,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    D_START_2016_SHANGHAI_SEC,
    FORBIDDEN_MARKET_COLUMNS,
    NIGHT_CLOSE_MINUTES_D10,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)
from .exact_math import scale_ohlc_series_exact
from .session_agg import reconcile_reagg_60m_against_native_60m, reaggregate_30m_to_60m_within_session
from .time_blocks import map_bar_to_unified_trading_date

OHLC_ALLOWED_COLUMNS: Tuple[str, ...] = ("datetime", "open", "high", "low", "close")
# Official China futures exchange COVID-19 night-session suspension window (public exchange announcement)
COVID_NO_NIGHT_START: str = "2020-02-03"
COVID_NO_NIGHT_END: str = "2020-05-05"


@dataclass
class LoadedSegment30m:
    symbol: str
    contract_id: str
    dom_start_date: str
    dom_end_date: str
    segment_id: str
    d10_segment_seq: int
    sub_minutes: int
    source_path: str
    contract_truncated_at_2024: bool
    n_raw_rows_materialized: int
    n_cross24_30m_dropped: int
    n_cross24_60m_dropped: int
    # 30m bars (all < 1704067200)
    open_ts: List[int]
    close_ts: List[int]
    o_flt: List[float]
    h_flt: List[float]
    l_flt: List[float]
    c_flt: List[float]
    o_int: List[int]
    h_int: List[int]
    l_int: List[int]
    c_int: List[int]
    valid_ohlc: List[bool]
    session_id: List[int]
    intra_bucket_30m: List[int]
    sub_bar_count: List[int]
    is_partial_30m_tail: List[bool]
    active_mask: List[bool]
    decision_eligible: List[bool]
    bar_role: List[str]
    gap_break: List[bool]
    n_clock_breaks: int
    n_missing_td_gaps: int
    n_normal_closures: int
    # 60m reconciliation report for this segment
    reconcile_60m: Dict[str, Any]
    bridge_30m_to_60m: Dict[str, int]
    expected_slot_rows: List[Dict[str, Any]]


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _bar_calendar_date_shanghai(ts_shanghai: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc).strftime("%Y-%m-%d")


def _infer_datetime_unit_footer(pq_path: Path) -> Tuple[str, int, int, List[str]]:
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
) -> Tuple[List[Tuple[str, str, str]], List[str], Dict[str, str]]:
    """Load 2016-01-01..2023-12-31 dominant contract segments, sorted official trading dates,
    and trading_date -> dominant_contract_id map.
    """
    if symbol not in D10_SYMBOLS_SET:
        raise ValueError(f"SYMBOL_NOT_IN_D10: {symbol}")
    fp = repo_root / rel_manifest_path
    if fp.is_symlink():
        raise ValueError(f"SYMLINK_FORBIDDEN:{rel_manifest_path}")
    rows = json.loads(fp.read_text(encoding="utf-8"))
    vk = next(k for k in rows[0] if k != "date")
    segs: List[List[str]] = []
    td_to_contract: Dict[str, str] = {}
    for r in rows:
        ds = str(r["date"])[:10]
        if ds < "2016-01-01" or ds > "2023-12-31":
            continue
        c = str(r.get(vk) or "").strip()
        if not c:
            continue
        td_to_contract[ds] = c
        if not segs or segs[-1][0] != c:
            segs.append([c, ds, ds])
        else:
            segs[-1][2] = ds
    return [(a, b, c) for a, b, c in segs], sorted(td_to_contract.keys()), td_to_contract


def _aggregate_vectorized_01c(
    df_sub: pd.DataFrame,
    *,
    tf_minutes: int,
    sub_minutes: int,
    unit_div: int,
) -> List[Dict[str, Any]]:
    """Vectorized exact replica of 01c _aggregate_intraday_to_session_bars with session/bucket metadata."""
    m = int(tf_minutes)
    sm = int(sub_minutes)
    bars_per_bucket = m // sm
    sub_sec = sm * 60
    if df_sub.empty:
        return []
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    sec = dt_raw // int(unit_div)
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
    bucket_idx = intra_idx // bars_per_bucket
    group_key = session_ids * 100000 + bucket_idx

    agg = (
        work.assign(_g=group_key, _sec=sec, _sid=session_ids, _bidx=bucket_idx)
        .groupby("_g", sort=True)
        .agg(
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            session_id=("_sid", "first"),
            intra_bucket_idx=("_bidx", "first"),
            sub_bar_count=("_sec", "size"),
        )
        .reset_index(drop=True)
    )
    o_ts = (agg["first_sec"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC).tolist()
    c_ts = (agg["last_sec"].to_numpy(dtype=np.int64) + sub_sec + SHANGHAI_UTC_OFFSET_SEC).tolist()
    o_v = agg["open"].to_numpy(dtype=np.float64).tolist()
    h_v = agg["high"].to_numpy(dtype=np.float64).tolist()
    l_v = agg["low"].to_numpy(dtype=np.float64).tolist()
    c_v = agg["close"].to_numpy(dtype=np.float64).tolist()
    s_ids = agg["session_id"].to_numpy(dtype=np.int64).tolist()
    b_ids = agg["intra_bucket_idx"].to_numpy(dtype=np.int64).tolist()
    scnts = agg["sub_bar_count"].to_numpy(dtype=np.int64).tolist()

    return [
        {
            "open_ts": o_ts[i],
            "close_ts": c_ts[i],
            "open": o_v[i],
            "high": h_v[i],
            "low": l_v[i],
            "close": c_v[i],
            "session_id": s_ids[i],
            "intra_bucket_idx": b_ids[i],
            "sub_bar_count": scnts[i],
            "is_partial_tail_bucket": bool(scnts[i] < bars_per_bucket),
        }
        for i in range(len(o_ts))
    ]


def _build_segment_expected_slots(
    *,
    symbol: str,
    contract_id: str,
    segment_id: str,
    dom_start_date: str,
    dom_end_date: str,
    symbol_trading_dates: Sequence[str],
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    decision_eligible: Sequence[bool],
    session_id: Sequence[int],
    intra_bucket_30m: Sequence[int],
) -> List[Dict[str, Any]]:
    """Build expected_slots rows for this dominant contract segment.

    Guarantees:
    - Every decision_eligible 30m bar maps 1-to-1 to a slot_status='OBSERVED' row.
    - Missing official trading days or missing daytime slots (<8 daytime 30m bars) are indexed as
      slot_status='DATA_MISSING' (NEVER fabricating prices; price fields are absent).
    - Missing night sessions on scheduled no-night dates (post-holiday, COVID suspension, DCE.lh) are indexed
      separately as slot_status='NORMAL_CLOSURE_NO_NIGHT'.
    """
    seg_tds = [d for d in symbol_trading_dates if dom_start_date <= d <= dom_end_date]
    td_set = set(symbol_trading_dates)
    td_index = {d: i for i, d in enumerate(symbol_trading_dates)}

    # Group observed active bars by daytime calendar date (or prior-evening night bar attributed to trading day)
    # Every observed active bar gets an exact OBSERVED row keyed by (symbol, segment_id, slot_seq_key)
    obs_rows: List[Dict[str, Any]] = []
    day_bars_by_date: Dict[str, int] = {d: 0 for d in seg_tds}
    night_bars_by_date: Dict[str, int] = {d: 0 for d in seg_tds}

    for i in range(len(open_ts)):
        if not decision_eligible[i]:
            continue
        ot = int(open_ts[i])
        ct = int(close_ts[i])
        dt_open = dt.datetime.fromtimestamp(ot, tz=dt.timezone.utc)
        ds = dt_open.strftime("%Y-%m-%d")
        hr = int(dt_open.hour)
        if 8 <= hr < 18:
            slot_session_kind = "DAY"
            if ds in day_bars_by_date:
                day_bars_by_date[ds] += 1
        else:
            slot_session_kind = "NIGHT"
            td_mapped, _, _ = map_bar_to_unified_trading_date(
                open_ts=ot, close_ts=ct, unified_trading_dates=symbol_trading_dates
            )
            if td_mapped in night_bars_by_date:
                night_bars_by_date[td_mapped] += 1
        obs_rows.append(
            {
                "symbol": symbol,
                "contract_id": contract_id,
                "segment_id": segment_id,
                "slot_id": f"{segment_id}::OBS::{ct}",
                "calendar_date": ds,
                "session_kind": slot_session_kind,
                "slot_status": "OBSERVED",
                "reason_code": "OBSERVED_ACTIVE_30M_BAR",
                "is_observed": True,
                "bar_idx_in_segment": i,
                "open_ts": ot,
                "close_ts": ct,
                "session_id": int(session_id[i]),
                "intra_bucket_30m": int(intra_bucket_30m[i]),
            }
        )

    # Index missing daytime slots & non-night closures strictly for seg_tds (NEVER fabricate OHLC!)
    extra_rows: List[Dict[str, Any]] = []
    has_night_rule = NIGHT_CLOSE_MINUTES_D10.get(symbol) is not None

    for d in seg_tds:
        day_cnt = day_bars_by_date[d]
        if day_cnt == 0:
            # Official trading date in cont_quotes with 0 daytime bars -> 8 missing daytime slots
            for s_idx in range(8):
                extra_rows.append(
                    {
                        "symbol": symbol,
                        "contract_id": contract_id,
                        "segment_id": segment_id,
                        "slot_id": f"{segment_id}::MISS_DAY::{d}::D{s_idx}",
                        "calendar_date": d,
                        "session_kind": "DAY",
                        "slot_status": "DATA_MISSING",
                        "reason_code": "MISSING_ENTIRE_TRADING_DAY",
                        "is_observed": False,
                        "bar_idx_in_segment": -1,
                        "open_ts": None,
                        "close_ts": None,
                        "session_id": -1,
                        "intra_bucket_30m": s_idx,
                    }
                )
        elif day_cnt < 8:
            # Partial daytime session (<8 expected 30m daytime buckets)
            for s_idx in range(day_cnt, 8):
                extra_rows.append(
                    {
                        "symbol": symbol,
                        "contract_id": contract_id,
                        "segment_id": segment_id,
                        "slot_id": f"{segment_id}::MISS_INTRA::{d}::D{s_idx}",
                        "calendar_date": d,
                        "session_kind": "DAY",
                        "slot_status": "DATA_MISSING",
                        "reason_code": "MISSING_INTRADAY_DAYTIME_SLOT",
                        "is_observed": False,
                        "bar_idx_in_segment": -1,
                        "open_ts": None,
                        "close_ts": None,
                        "session_id": -1,
                        "intra_bucket_30m": s_idx,
                    }
                )

        # Record scheduled no-night closures cleanly (1 session-level marker per trading day with no night)
        if not has_night_rule:
            extra_rows.append(
                {
                    "symbol": symbol,
                    "contract_id": contract_id,
                    "segment_id": segment_id,
                    "slot_id": f"{segment_id}::CLOSURE_NONIGHT::{d}",
                    "calendar_date": d,
                    "session_kind": "NIGHT",
                    "slot_status": "NORMAL_CLOSURE",
                    "reason_code": "SYMBOL_NO_NIGHT_SESSION_RULE",
                    "is_observed": False,
                    "bar_idx_in_segment": -1,
                    "open_ts": None,
                    "close_ts": None,
                    "session_id": -1,
                    "intra_bucket_30m": -1,
                }
            )
        elif night_bars_by_date[d] == 0:
            if COVID_NO_NIGHT_START <= d <= COVID_NO_NIGHT_END:
                rsn = "EXCHANGE_COVID_2020_NIGHT_SUSPENSION"
            else:
                # Check if prior trading day was holiday-separated (gap > 1 day for Tue-Fri or > 3 days for Mon)
                idx_d = td_index.get(d, 0)
                if idx_d > 0:
                    prev_d = dt.date.fromisoformat(symbol_trading_dates[idx_d - 1])
                    cur_d = dt.date.fromisoformat(d)
                    gap_days = (cur_d - prev_d).days
                    normal_gap = 3 if cur_d.weekday() == 0 else 1
                    rsn = "POST_HOLIDAY_NO_NIGHT_SESSION" if gap_days > normal_gap else "NO_NIGHT_BARS_RECORDED_SCHEDULE_OR_ILLIQUID"
                else:
                    rsn = "FIRST_LISTED_OR_YEAR_START_NO_NIGHT"
            extra_rows.append(
                {
                    "symbol": symbol,
                    "contract_id": contract_id,
                    "segment_id": segment_id,
                    "slot_id": f"{segment_id}::CLOSURE_NONIGHT::{d}",
                    "calendar_date": d,
                    "session_kind": "NIGHT",
                    "slot_status": "NORMAL_CLOSURE",
                    "reason_code": rsn,
                    "is_observed": False,
                    "bar_idx_in_segment": -1,
                    "open_ts": None,
                    "close_ts": None,
                    "session_id": -1,
                    "intra_bucket_30m": -1,
                }
            )

    return obs_rows + extra_rows


def load_contract_segment_30m_and_reconcile(
    *,
    repo_root: Path,
    symbol: str,
    contract_id: str,
    dom_start_date: str,
    dom_end_date: str,
    d10_segment_seq: int,
    rel_source_path: str,
    sub_minutes: int,
    expected_e01_rows: int,
    contract_truncated_at_2024: bool,
    symbol_trading_dates: Sequence[str],
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> LoadedSegment30m:
    """Read locked pure-OHLC contract parquet (< 1704038400 UTC), aggregate 30m & native 60m,
    re-aggregate 30m->60m within session, verify 0 unexplained diffs, and scale OHLC to exact ints.
    """
    if symbol not in D10_SYMBOLS_SET:
        raise ValueError(f"SYMBOL_NOT_IN_D10: {symbol}")
    fp = repo_root / rel_source_path
    if fp.is_symlink():
        raise ValueError(f"SYMLINK_FORBIDDEN: {rel_source_path}")

    cols = list(OHLC_ALLOWED_COLUMNS)
    for c in cols:
        if c.lower() in FORBIDDEN_MARKET_COLUMNS:
            raise ValueError(f"FORBIDDEN_COLUMN_REQUESTED:{c}")

    unit_name, div, footer_rows, schema_names = _infer_datetime_unit_footer(fp)
    for req_c in cols:
        if req_c not in schema_names:
            raise ValueError(f"MISSING_OHLC_COL:{req_c} in {rel_source_path}")
    if footer_rows == 0:
        raise ValueError(f"EMPTY_CONTRACT_PARQUET:{rel_source_path}")

    cut_raw = int(D_CUTOFF_UTC_SEC) * int(div)
    flt = [("datetime", "<", cut_raw)]
    table = pq.read_table(fp, columns=cols, filters=flt)
    if set(table.column_names) != set(cols):
        raise ValueError(f"COLUMN_PROJECTION_BREACH:{table.column_names}")
    for cn in table.column_names:
        if cn.lower() in FORBIDDEN_MARKET_COLUMNS:
            raise ValueError(f"FORBIDDEN_VOL_OI_MATERIALIZED:{cn}")

    df_sub = table.to_pandas()
    n_raw = int(len(df_sub))
    if n_raw != int(expected_e01_rows):
        raise ValueError(f"E01_ROW_MISMATCH:{symbol}:{contract_id}: {n_raw} != {expected_e01_rows}")
    if n_raw == 0:
        raise ValueError(f"ZERO_ROWS_PRE2024:{symbol}:{contract_id}")
    max_raw = int(df_sub["datetime"].max())
    if max_raw >= cut_raw:
        raise ValueError(f"PUSHDOWN_CUTOFF_BREACH:{rel_source_path}: {max_raw} >= {cut_raw}")

    if access_log is not None:
        access_log.append(
            {
                "symbol": symbol,
                "contract_id": contract_id,
                "source_path": rel_source_path,
                "sub_minutes": int(sub_minutes),
                "inferred_ts_encoding": unit_name,
                "columns_projected": cols,
                "footer_total_rows": int(footer_rows),
                "rows_materialized": n_raw,
                "post_2023_rows_materialized": 0,
                "max_open_ts_shanghai": int(max_raw // div) + SHANGHAI_UTC_OFFSET_SEC,
            }
        )

    # Exact 01c 30m and native 60m aggregation
    agg30_all = _aggregate_vectorized_01c(df_sub, tf_minutes=30, sub_minutes=sub_minutes, unit_div=div)
    agg60_native_all = _aggregate_vectorized_01c(df_sub, tf_minutes=60, sub_minutes=sub_minutes, unit_div=div)
    agg60_reagg_all, _ = reaggregate_30m_to_60m_within_session(agg30_all)

    dom_start_ts = _parse_date_wall_start(dom_start_date)
    dom_end_excl = min(_parse_date_wall_end_excl(dom_end_date), D_CUTOFF_SHANGHAI_SEC)
    segment_id = f"{contract_id}|{dom_start_date}|{dom_end_date}"

    rec_60m = reconcile_reagg_60m_against_native_60m(
        symbol=symbol,
        contract_id=contract_id,
        segment_key=segment_id,
        native_60m=agg60_native_all,
        reagg_60m=agg60_reagg_all,
        dom_start_ts=dom_start_ts,
        dom_end_excl=dom_end_excl,
        cutoff_shanghai_sec=D_CUTOFF_SHANGHAI_SEC,
    )
    if rec_60m["unexplained_diff_count"] != 0:
        raise ValueError(f"60M_REAGG_RECONCILE_FAILED:{segment_id}:{rec_60m['unexplained_diffs_sample']}")

    agg30 = [b for b in agg30_all if int(b["close_ts"]) < D_CUTOFF_SHANGHAI_SEC]
    n_drop30 = len(agg30_all) - len(agg30)
    n_drop60 = sum(1 for b in agg60_native_all if int(b["close_ts"]) >= D_CUTOFF_SHANGHAI_SEC)

    if not agg30 or max(int(b["close_ts"]) for b in agg30) >= D_CUTOFF_SHANGHAI_SEC:
        raise ValueError(f"POST_2023_30M_BREACH:{segment_id}")

    open_ts = [int(b["open_ts"]) for b in agg30]
    close_ts = [int(b["close_ts"]) for b in agg30]
    o_flt = [float(b["open"]) for b in agg30]
    h_flt = [float(b["high"]) for b in agg30]
    l_flt = [float(b["low"]) for b in agg30]
    c_flt = [float(b["close"]) for b in agg30]
    s_ids = [int(b["session_id"]) for b in agg30]
    b_ids = [int(b["intra_bucket_idx"]) for b in agg30]
    scnts = [int(b["sub_bar_count"]) for b in agg30]
    ptails = [bool(b["is_partial_tail_bucket"]) for b in agg30]

    o_int, h_int, l_int, c_int, valid_ohlc = scale_ohlc_series_exact(
        o_flt, h_flt, l_flt, c_flt, price_scale=PRICE_SCALE
    )

    n = len(agg30)
    active_mask = [(dom_start_ts <= open_ts[i] < dom_end_excl) for i in range(n)]
    decision_eligible = [
        bool(active_mask[i] and open_ts[i] >= D_START_2016_SHANGHAI_SEC and close_ts[i] < D_CUTOFF_SHANGHAI_SEC)
        for i in range(n)
    ]

    bar_role: List[str] = []
    for i in range(n):
        if decision_eligible[i]:
            bar_role.append("ACTIVE_MAIN")
        elif open_ts[i] < dom_start_ts:
            bar_role.append("OWN_PRE_MAIN_LT2016" if open_ts[i] < D_START_2016_SHANGHAI_SEC else "OWN_PRE_MAIN_GE2016")
        elif open_ts[i] >= dom_end_excl:
            bar_role.append("POST_MAIN_ROLLED_OUT")
        else:
            bar_role.append("BAD_TIME_OR_OUT_OF_RANGE")

    # Exact 30m <-> 60m active bridge accounting (captures any midnight straddle at dom_start/dom_end)
    n_30_in_inactive_60 = 0
    n_30_inact_in_active_60 = 0
    for rb in agg60_reagg_all:
        if int(rb["close_ts"]) >= D_CUTOFF_SHANGHAI_SEC:
            continue
        r60_act = bool(dom_start_ts <= int(rb["open_ts"]) < dom_end_excl)
        for ch_o, ch_c in zip(rb["child_30m_open_ts"], rb["child_30m_close_ts"]):
            if ch_c >= D_CUTOFF_SHANGHAI_SEC:
                continue
            c30_act = bool(dom_start_ts <= ch_o < dom_end_excl and ch_o >= D_START_2016_SHANGHAI_SEC)
            if c30_act and not r60_act:
                n_30_in_inactive_60 += 1
            elif (not c30_act) and r60_act:
                n_30_inact_in_active_60 += 1

    n_dec = sum(1 for x in decision_eligible if x)
    computed_30 = (
        2 * rec_60m["active_60m_reagg"]
        - rec_60m["active_60m_tail_1child"]
        + n_30_in_inactive_60
        - n_30_inact_in_active_60
    )
    bridge = {
        "active_60m_bars": rec_60m["active_60m_reagg"],
        "tail_1child_buckets": rec_60m["active_60m_tail_1child"],
        "midnight_straddle_30m_active_in_inactive_60m": n_30_in_inactive_60,
        "midnight_straddle_30m_inactive_in_active_60m": n_30_inact_in_active_60,
        "computed_30m_active_bars": computed_30,
        "actual_30m_decision_bars": n_dec,
        "bridge_diff": computed_30 - n_dec,
    }
    if bridge["bridge_diff"] != 0:
        raise ValueError(f"30M_60M_ACTIVE_BRIDGE_MISMATCH:{segment_id}:{bridge}")

    # Gap detection (exact W23-G0 rule: unexplained skipped official trading date resets streak; normal closures preserve)
    gap_break = [False] * n
    n_clock_breaks = 0
    n_missing_td_gaps = 0
    n_normal_closures = 0
    # Use bisect on sorted symbol_trading_dates for O(log D) skipped-date detection
    import bisect as _bisect

    for i in range(1, n):
        if open_ts[i] < close_ts[i - 1] or close_ts[i] <= open_ts[i]:
            gap_break[i] = True
            if decision_eligible[i]:
                n_clock_breaks += 1
            continue
        if open_ts[i] > close_ts[i - 1]:
            c_prev_date = _bar_calendar_date_shanghai(close_ts[i - 1])
            d_curr = _bar_calendar_date_shanghai(open_ts[i])
            if d_curr > c_prev_date:
                # Any official trading date strictly between c_prev_date and d_curr?
                pos = _bisect.bisect_right(symbol_trading_dates, c_prev_date)
                if pos < len(symbol_trading_dates) and symbol_trading_dates[pos] < d_curr:
                    gap_break[i] = True
                    if decision_eligible[i]:
                        n_missing_td_gaps += 1
                else:
                    if decision_eligible[i]:
                        n_normal_closures += 1
            else:
                if decision_eligible[i]:
                    n_normal_closures += 1

    exp_slots = _build_segment_expected_slots(
        symbol=symbol,
        contract_id=contract_id,
        segment_id=segment_id,
        dom_start_date=dom_start_date,
        dom_end_date=dom_end_date,
        symbol_trading_dates=symbol_trading_dates,
        open_ts=open_ts,
        close_ts=close_ts,
        decision_eligible=decision_eligible,
        session_id=s_ids,
        intra_bucket_30m=b_ids,
    )

    return LoadedSegment30m(
        symbol=symbol,
        contract_id=contract_id,
        dom_start_date=dom_start_date,
        dom_end_date=dom_end_date,
        segment_id=segment_id,
        d10_segment_seq=d10_segment_seq,
        sub_minutes=int(sub_minutes),
        source_path=rel_source_path,
        contract_truncated_at_2024=bool(contract_truncated_at_2024),
        n_raw_rows_materialized=n_raw,
        n_cross24_30m_dropped=n_drop30,
        n_cross24_60m_dropped=n_drop60,
        open_ts=open_ts,
        close_ts=close_ts,
        o_flt=o_flt,
        h_flt=h_flt,
        l_flt=l_flt,
        c_flt=c_flt,
        o_int=o_int,
        h_int=h_int,
        l_int=l_int,
        c_int=c_int,
        valid_ohlc=valid_ohlc,
        session_id=s_ids,
        intra_bucket_30m=b_ids,
        sub_bar_count=scnts,
        is_partial_30m_tail=ptails,
        active_mask=active_mask,
        decision_eligible=decision_eligible,
        bar_role=bar_role,
        gap_break=gap_break,
        n_clock_breaks=n_clock_breaks,
        n_missing_td_gaps=n_missing_td_gaps,
        n_normal_closures=n_normal_closures,
        reconcile_60m=rec_60m,
        bridge_30m_to_60m=bridge,
        expected_slot_rows=exp_slots,
    )
