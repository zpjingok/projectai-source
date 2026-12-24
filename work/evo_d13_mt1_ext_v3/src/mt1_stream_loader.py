"""MT1 universal multi-timeframe continuous obs_block stream loader (D13-MT1-EXT-V3-01, V2.2).

Stage 0 scope only — cures Red-Team 4.3 (scheduled closure vs data gap/roll dichotomy)
and Red-Team 4.4a (flat-bar ATR60 collapse & discrete resolution ratio eta_t gating).

Strictly NO Stage 1..4 HTF bridge, MA11 dynamics, or conduction FSM logic here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .binding_mt1_v3 import (
    CORE_V1_BAR_INDEX_REL,
    CORE_V1_OBSERVED_REL,
    D10_TICK_SIZES,
    ETA_MAX_DEFAULT,
    FLOAT_ABS_TOL,
    MAX_SCHEDULED_CLOSURE_SEC,
    MT4_SQLITE_REL,
    OILUSD_TICK_SIZE,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    REPO_ROOT,
    SHANGHAI_UTC_OFFSET_SEC,
    TIMEFRAME_SECONDS,
    TQ_CONTRACTS_ROOT_REL,
    RuntimeInputFirewall,
    enforce_pre20_cutoff,
)

# ---------------------------------------------------------------------------
# Gap Dichotomy Constants
# ---------------------------------------------------------------------------

GAP_CLASS_BLOCK_START: str = "BLOCK_START"
GAP_CLASS_CONTIGUOUS: str = "CONTIGUOUS"
GAP_CLASS_SCHEDULED_CLOSURE: str = "SCHEDULED_CLOSURE"
GAP_CLASS_DATA_GAP_OR_ROLL: str = "DATA_GAP_OR_ROLL"

# China futures regular session boundary HH:MM pairs (minutes since 00:00 Shanghai)
_CN_MORNING_BREAK = (10 * 60 + 15, 10 * 60 + 30)  # 10:15 -> 10:30 (900s)
_CN_LUNCH_BREAKS = frozenset(
    {
        (11 * 60 + 30, 13 * 60 + 30),  # 11:30 -> 13:30 (7200s)
        (12 * 60 + 0, 13 * 60 + 0),    # 60m raw clock bucket 12:00 -> 13:00 (3600s)
    }
)
_CN_SESSION_CLOSE_MINUTES = frozenset(
    {
        15 * 60 + 0,   # 15:00 day close
        16 * 60 + 0,   # 240m raw bucket end 16:00
        23 * 60 + 0,   # 23:00 night close
        23 * 60 + 30,  # 23:30 night close
        0 * 60 + 0,    # 240m raw night bucket end 00:00
        1 * 60 + 0,    # 01:00 night close (ni/sn)
        2 * 60 + 30,   # 02:30 night close (sc)
    }
)
_CN_SESSION_OPEN_MINUTES = frozenset(
    {
        8 * 60 + 0,    # 240m raw morning bucket start 08:00
        9 * 60 + 0,    # 09:00 day open
        20 * 60 + 0,   # 240m raw night bucket start 20:00
        21 * 60 + 0,   # 21:00 night open
    }
)
# Verified exchange-wide delayed night-session openings (prev_close_ts, cur_open_ts) in Shanghai wall-clock epoch.
# 2019-12-25: SHFE/DCE/CZCE/INE collectively delayed night open from 21:00 to 22:30 (60m raw bucket aligns at 22:00).
CN_EXCHANGE_DELAYED_NIGHT_OPENS: FrozenSet[Tuple[int, int]] = frozenset(
    {
        (1577286000, 1577313000),  # 2019-12-25 15:00 -> 22:30 (5m/15m/30m exact delayed open, gap=27000s)
        (1577286000, 1577311200),  # 2019-12-25 15:00 -> 22:00 (60m raw clock bucket containing 22:30, gap=25200s)
    }
)


def scale_price_array_int(prices: Sequence[float], price_scale: int = PRICE_SCALE) -> np.ndarray:
    """Scale float prices into exact int64 domain using round-half-to-even (matching CORE_V1/EXT_V2)."""
    arr = np.asarray(prices, dtype=np.float64)
    if arr.size == 0:
        return np.empty(0, dtype=np.int64)
    out = np.zeros(arr.shape, dtype=np.int64)
    finite = np.isfinite(arr)
    out[finite] = np.rint(arr[finite] * float(price_scale)).astype(np.int64)
    return out


def classify_interbar_gap(
    *,
    prev_close_ts: int,
    cur_open_ts: int,
    prev_contract_id: str,
    cur_contract_id: str,
    bar_sec: int,
    market_profile: str,
    upstream_gap_break: bool = False,
    roll_flag: bool = False,
    max_scheduled_closure_sec: int = MAX_SCHEDULED_CLOSURE_SEC,
    exchange_delayed_opens: Optional[FrozenSet[Tuple[int, int]]] = None,
) -> Tuple[str, str]:
    """Classify the gap between two consecutive valid bars into CONTIGUOUS, SCHEDULED_CLOSURE, or DATA_GAP_OR_ROLL.

    Returns (gap_class, gap_reason).
    """
    if cur_contract_id != prev_contract_id or roll_flag:
        return GAP_CLASS_DATA_GAP_OR_ROLL, "CONTRACT_ROLL"
    if upstream_gap_break:
        return GAP_CLASS_DATA_GAP_OR_ROLL, "UPSTREAM_GAP_BREAK"

    gap_sec = int(cur_open_ts) - int(prev_close_ts)
    if gap_sec < 0:
        return GAP_CLASS_DATA_GAP_OR_ROLL, "NON_MONOTONIC_TS"
    if gap_sec == 0:
        return GAP_CLASS_CONTIGUOUS, "CONTIGUOUS"
    if gap_sec > int(max_scheduled_closure_sec):
        return GAP_CLASS_DATA_GAP_OR_ROLL, "LONG_HALT_GT_16D"

    profile = market_profile.upper()

    if profile == "CRYPTO_24X7":
        return GAP_CLASS_DATA_GAP_OR_ROLL, "INTRASESSION_DROP"

    if profile == "FX_CFD_DAILY_SETTLE":
        if bar_sec >= 86400:
            return GAP_CLASS_SCHEDULED_CLOSURE, "WEEKEND_OR_HOLIDAY_CLOSURE"
        # Daily maintenance / settlement closure (e.g. OILUSD ~4500s, FX ~3600s)
        if 3600 <= gap_sec <= 5400:
            return GAP_CLASS_SCHEDULED_CLOSURE, "DAILY_SETTLEMENT_CLOSURE"
        # Full 1-day global holiday (~24h + settlement)
        if 82800 <= gap_sec <= 97200:
            return GAP_CLASS_SCHEDULED_CLOSURE, "HOLIDAY_CLOSURE"
        # Weekend (~48h = 172800s) or multi-day holiday (up to 16d)
        if gap_sec >= 144000:
            return GAP_CLASS_SCHEDULED_CLOSURE, "WEEKEND_OR_HOLIDAY_CLOSURE"
        return GAP_CLASS_DATA_GAP_OR_ROLL, "INTRASESSION_DROP"

    if profile == "CN_FUTURES":
        if bar_sec >= 86400:
            return GAP_CLASS_SCHEDULED_CLOSURE, "DAILY_OVERNIGHT_OR_HOLIDAY"
        prev_hm = (int(prev_close_ts) % 86400) // 60
        cur_hm = (int(cur_open_ts) % 86400) // 60

        # Regular morning 15-min break (10:15 -> 10:30, gap == 900s)
        if (prev_hm, cur_hm) == _CN_MORNING_BREAK and gap_sec == 900:
            return GAP_CLASS_SCHEDULED_CLOSURE, "MORNING_BREAK"
        # Regular lunch break (11:30 -> 13:30 = 7200s, or 60m bucket 12:00 -> 13:00 = 3600s)
        if (prev_hm, cur_hm) in _CN_LUNCH_BREAKS and gap_sec in (3600, 7200):
            return GAP_CLASS_SCHEDULED_CLOSURE, "LUNCH_BREAK"
        # Exchange-wide collective delayed night-session opening (e.g. 2019-12-25 15:00 -> 22:30 across SHFE/DCE/CZCE/INE)
        delayed_set = (
            CN_EXCHANGE_DELAYED_NIGHT_OPENS if exchange_delayed_opens is None else exchange_delayed_opens
        )
        if (int(prev_close_ts), int(cur_open_ts)) in delayed_set:
            return GAP_CLASS_SCHEDULED_CLOSURE, "EXCHANGE_DELAYED_NIGHT_OPEN"
        # Inter-session / overnight / weekend / holiday closure between canonical exchange close & open boundaries
        if prev_hm in _CN_SESSION_CLOSE_MINUTES and cur_hm in _CN_SESSION_OPEN_MINUTES and gap_sec >= 14400:
            if gap_sec >= 172800:
                return GAP_CLASS_SCHEDULED_CLOSURE, "WEEKEND_OR_HOLIDAY_CLOSURE"
            return GAP_CLASS_SCHEDULED_CLOSURE, "INTERSESSION_OR_OVERNIGHT_CLOSURE"
        return GAP_CLASS_DATA_GAP_OR_ROLL, "INTRASESSION_DROP"

    raise ValueError(f"UNKNOWN_MARKET_PROFILE:{market_profile!r}")


# ---------------------------------------------------------------------------
# ObsBlockStream Dataclass & Core Builder
# ---------------------------------------------------------------------------


@dataclass
class ObsBlockStream:
    """Standardized integer-domain continuous obs_block stream for any (symbol, timeframe)."""

    symbol: str
    timeframe: str
    timeframe_sec: int
    market_profile: str
    tick_size: float
    tick_int: int
    price_scale: int
    eta_max: float
    n_bars: int
    n_blocks: int
    max_close_ts: Optional[int]
    dropped_ge2020_count: int

    open_ts: np.ndarray        # int64
    close_ts: np.ndarray       # int64
    open_int: np.ndarray       # int64
    high_int: np.ndarray       # int64
    low_int: np.ndarray        # int64
    close_int: np.ndarray      # int64
    tick_int_arr: np.ndarray   # int64
    contract_id: Tuple[str, ...]
    valid_ohlc: np.ndarray     # bool

    gap_sec: np.ndarray        # int64
    gap_class: Tuple[str, ...]
    gap_reason: Tuple[str, ...]

    obs_block_id: np.ndarray       # int64 (-1 for invalid OHLC)
    obs_idx_in_block: np.ndarray   # int64 (-1 for invalid OHLC)
    streak_valid: np.ndarray       # int64 (0 for invalid OHLC, 1+ inside block)

    tr_int: np.ndarray             # int64 (-1 on block head & invalid bars)
    atr14_int: np.ndarray          # float64 (NaN if streak_valid < 15)
    atr60_int: np.ndarray          # float64 (NaN if streak_valid < 61)
    safe_atr60_int: np.ndarray     # float64 (NaN if streak_valid < 61 else max(atr60_int, float(tick_int)))
    eta_t: np.ndarray              # float64 (NaN if streak_valid < 61 else tick_int / safe_atr60_int)
    v_valid: np.ndarray            # bool ((streak_valid >= 61) & (atr60_int > 0.0) & (eta_t <= eta_max))
    is_zero_atr60: np.ndarray      # bool ((streak_valid >= 61) & (atr60_int <= 0.0))

    valid_blocks: Tuple[Tuple[int, int], ...]
    tr_omitted_head_count: int


def build_obs_block_stream(
    *,
    symbol: str,
    timeframe: str,
    market_profile: str,
    tick_size: float,
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    contract_id: Sequence[str],
    open_prices: Optional[Sequence[float]] = None,
    high_prices: Optional[Sequence[float]] = None,
    low_prices: Optional[Sequence[float]] = None,
    close_prices: Optional[Sequence[float]] = None,
    open_int: Optional[Sequence[int]] = None,
    high_int: Optional[Sequence[int]] = None,
    low_int: Optional[Sequence[int]] = None,
    close_int: Optional[Sequence[int]] = None,
    valid_ohlc: Optional[Sequence[bool]] = None,
    upstream_gap_break: Optional[Sequence[bool]] = None,
    roll_flag: Optional[Sequence[bool]] = None,
    eta_max: float = ETA_MAX_DEFAULT,
    price_scale: int = PRICE_SCALE,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    cutoff_mode: str = "truncate",
    timeframe_sec: Optional[int] = None,
) -> ObsBlockStream:
    """Build an ObsBlockStream with strict <2020 entry lock, scheduled-closure continuity, and 4.4a gating."""
    bsec = int(timeframe_sec) if timeframe_sec is not None else int(TIMEFRAME_SECONDS[timeframe])
    ots_raw = np.asarray(open_ts, dtype=np.int64)
    cts_raw = np.asarray(close_ts, dtype=np.int64)
    n_raw = int(cts_raw.shape[0])
    if ots_raw.shape[0] != n_raw or len(contract_id) != n_raw:
        raise ValueError("INPUT_ARRAY_LENGTH_MISMATCH")

    # Entry-point iron lock: filter/reject close_ts >= PRE20_CUTOFF_TS BEFORE any compute arrays are built
    keep_mask, dropped_ge2020 = enforce_pre20_cutoff(
        cts_raw, cutoff_ts=cutoff_ts, mode=cutoff_mode, source_label=f"{symbol}:{timeframe}"
    )

    ots = ots_raw[keep_mask]
    cts = cts_raw[keep_mask]
    n = int(cts.shape[0])
    cids = tuple(str(c) for c, keep in zip(contract_id, keep_mask) if keep)

    tick_int = int(round(float(tick_size) * price_scale))
    tick_ok = tick_int > 0

    if open_int is not None and high_int is not None and low_int is not None and close_int is not None:
        oi = np.asarray(open_int, dtype=np.int64)[keep_mask]
        hi = np.asarray(high_int, dtype=np.int64)[keep_mask]
        li = np.asarray(low_int, dtype=np.int64)[keep_mask]
        ci = np.asarray(close_int, dtype=np.int64)[keep_mask]
        finite_ohlc = np.ones(n, dtype=bool)
    else:
        if open_prices is None or high_prices is None or low_prices is None or close_prices is None:
            raise ValueError("MUST_PROVIDE_EITHER_FLOAT_OR_INT_OHLC")
        o_f = np.asarray(open_prices, dtype=np.float64)[keep_mask]
        h_f = np.asarray(high_prices, dtype=np.float64)[keep_mask]
        l_f = np.asarray(low_prices, dtype=np.float64)[keep_mask]
        c_f = np.asarray(close_prices, dtype=np.float64)[keep_mask]
        finite_ohlc = np.isfinite(o_f) & np.isfinite(h_f) & np.isfinite(l_f) & np.isfinite(c_f)
        oi = scale_price_array_int(o_f, price_scale)
        hi = scale_price_array_int(h_f, price_scale)
        li = scale_price_array_int(l_f, price_scale)
        ci = scale_price_array_int(c_f, price_scale)

    v_in = np.ones(n, dtype=bool) if valid_ohlc is None else np.asarray(valid_ohlc, dtype=bool)[keep_mask]
    ugb = np.zeros(n, dtype=bool) if upstream_gap_break is None else np.asarray(upstream_gap_break, dtype=bool)[keep_mask]
    rf = np.zeros(n, dtype=bool) if roll_flag is None else np.asarray(roll_flag, dtype=bool)[keep_mask]

    usable = (
        v_in
        & finite_ohlc
        & (cts > ots)
        & (li <= ci)
        & (ci <= hi)
        & (li <= oi)
        & (oi <= hi)
        & bool(tick_ok)
    )

    tick_int_arr = np.full(n, tick_int, dtype=np.int64)
    gap_sec_arr = np.zeros(n, dtype=np.int64)
    gap_class_list: List[str] = [""] * n
    gap_reason_list: List[str] = [""] * n

    obs_block_id = np.full(n, -1, dtype=np.int64)
    obs_idx_in_block = np.full(n, -1, dtype=np.int64)
    streak_valid = np.zeros(n, dtype=np.int64)

    tr_int = np.full(n, -1, dtype=np.int64)
    atr14_int = np.full(n, np.nan, dtype=np.float64)
    atr60_int = np.full(n, np.nan, dtype=np.float64)
    safe_atr60_int = np.full(n, np.nan, dtype=np.float64)
    eta_t = np.full(n, np.nan, dtype=np.float64)
    v_valid = np.zeros(n, dtype=bool)
    is_zero_atr60 = np.zeros(n, dtype=bool)

    blocks: List[Tuple[int, int]] = []
    block_start: Optional[int] = None
    cur_block_id = -1

    for i in range(n):
        if not usable[i]:
            if block_start is not None:
                blocks.append((block_start, i))
                block_start = None
            gap_class_list[i] = GAP_CLASS_DATA_GAP_OR_ROLL
            gap_reason_list[i] = "INVALID_OHLC" if tick_ok else "NON_POSITIVE_TICK_INT"
            if i > 0:
                gap_sec_arr[i] = int(ots[i]) - int(cts[i - 1])
            continue

        if block_start is None:
            cur_block_id += 1
            block_start = i
            if i > 0:
                gap_sec_arr[i] = int(ots[i]) - int(cts[i - 1])
            gap_class_list[i] = GAP_CLASS_BLOCK_START
            gap_reason_list[i] = "STREAM_START" if i == 0 else "POST_INVALID_RESTART"
            continue

        # Previous bar (i - 1) is guaranteed valid inside current active block
        g_sec = int(ots[i]) - int(cts[i - 1])
        gap_sec_arr[i] = g_sec
        g_cls, g_rsn = classify_interbar_gap(
            prev_close_ts=int(cts[i - 1]),
            cur_open_ts=int(ots[i]),
            prev_contract_id=cids[i - 1],
            cur_contract_id=cids[i],
            bar_sec=bsec,
            market_profile=market_profile,
            upstream_gap_break=bool(ugb[i]),
            roll_flag=bool(rf[i]),
        )
        gap_class_list[i] = g_cls
        gap_reason_list[i] = g_rsn

        if g_cls == GAP_CLASS_DATA_GAP_OR_ROLL:
            blocks.append((block_start, i))
            cur_block_id += 1
            block_start = i

    if block_start is not None:
        blocks.append((block_start, n))

    # Populate obs_block_id, obs_idx_in_block, streak_valid, TR_int, ATR14, ATR60, safe_atr60_int, eta_t, v_valid
    for bid, (s, e) in enumerate(blocks):
        length = e - s
        obs_block_id[s:e] = bid
        obs_idx_in_block[s:e] = np.arange(0, length, dtype=np.int64)
        streak_valid[s:e] = np.arange(1, length + 1, dtype=np.int64)

        if length < 2:
            # Block head records prev_close_int only; NO TR appended
            continue

        # Block head bar s has tr_int[s] = -1; consecutive bar #2 onward computes true gap TR_int
        h_sub = hi[s + 1 : e]
        l_sub = li[s + 1 : e]
        prev_c = ci[s : e - 1]
        tr_run = np.maximum(h_sub - l_sub, np.maximum(np.abs(h_sub - prev_c), np.abs(l_sub - prev_c)))
        tr_int[s + 1 : e] = tr_run

        pref_tr = np.empty(length, dtype=np.int64)
        pref_tr[0] = 0
        np.cumsum(tr_run, out=pref_tr[1:])

        if length >= 15:
            sum_tr14 = pref_tr[14:length] - pref_tr[0 : length - 14]
            atr14_int[s + 14 : e] = sum_tr14.astype(np.float64) / 14.0

        if length >= 61:
            sum_tr60 = pref_tr[60:length] - pref_tr[0 : length - 60]
            a60 = sum_tr60.astype(np.float64) / 60.0
            safe_a60 = np.maximum(a60, float(tick_int))
            eta_slice = float(tick_int) / safe_a60
            atr60_int[s + 60 : e] = a60
            safe_atr60_int[s + 60 : e] = safe_a60
            eta_t[s + 60 : e] = eta_slice
            is_zero_atr60[s + 60 : e] = a60 <= 0.0
            v_valid[s + 60 : e] = (a60 > 0.0) & (eta_slice <= float(eta_max))

    max_cts = int(np.max(cts)) if n > 0 else None
    if max_cts is not None and max_cts >= int(cutoff_ts):
        raise RuntimeError(f"POST_BUILD_CUTOFF_INVARIANT_BROKEN:{max_cts}>={cutoff_ts}")

    return ObsBlockStream(
        symbol=symbol,
        timeframe=timeframe,
        timeframe_sec=bsec,
        market_profile=market_profile,
        tick_size=float(tick_size),
        tick_int=tick_int,
        price_scale=int(price_scale),
        eta_max=float(eta_max),
        n_bars=n,
        n_blocks=len(blocks),
        max_close_ts=max_cts,
        dropped_ge2020_count=dropped_ge2020,
        open_ts=ots,
        close_ts=cts,
        open_int=oi,
        high_int=hi,
        low_int=li,
        close_int=ci,
        tick_int_arr=tick_int_arr,
        contract_id=cids,
        valid_ohlc=usable,
        gap_sec=gap_sec_arr,
        gap_class=tuple(gap_class_list),
        gap_reason=tuple(gap_reason_list),
        obs_block_id=obs_block_id,
        obs_idx_in_block=obs_idx_in_block,
        streak_valid=streak_valid,
        tr_int=tr_int,
        atr14_int=atr14_int,
        atr60_int=atr60_int,
        safe_atr60_int=safe_atr60_int,
        eta_t=eta_t,
        v_valid=v_valid,
        is_zero_atr60=is_zero_atr60,
        valid_blocks=tuple(blocks),
        tr_omitted_head_count=len(blocks),
    )


# ---------------------------------------------------------------------------
# On-Disk Multi-Timeframe Stream Loaders (Pure OHLC, Strictly <2020)
# ---------------------------------------------------------------------------


def load_tq_contract_stream(
    symbol: str,
    contract_id: str,
    timeframe: str,
    *,
    repo_root: Path = REPO_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
    eta_max: float = ETA_MAX_DEFAULT,
) -> ObsBlockStream:
    """Load one authorized D10 single-contract raw_tq parquet stream strictly truncated < 2020-01-01."""
    if symbol not in D10_TICK_SIZES:
        raise ValueError(f"UNAUTHORIZED_OR_UNKNOWN_D10_SYMBOL:{symbol!r}")
    sym_dir = symbol.replace(".", "_")
    cid_dir = contract_id.replace(".", "_")
    fp = Path(repo_root).resolve() / TQ_CONTRACTS_ROOT_REL / sym_dir / cid_dir / f"{timeframe}.parquet"
    cols = ["datetime", "open", "high", "low", "close"]
    if firewall is not None:
        tbl = firewall.open_parquet_table(fp, columns=cols)
    else:
        with open(fp, "rb") as fh:
            tbl = pq.read_table(fh, columns=cols)

    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
    open_ts = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
    close_offset = 54000 if timeframe == "1d" else TIMEFRAME_SECONDS[timeframe]
    close_ts = open_ts + close_offset
    n = int(open_ts.shape[0])

    return build_obs_block_stream(
        symbol=symbol,
        timeframe=timeframe,
        market_profile="CN_FUTURES",
        tick_size=D10_TICK_SIZES[symbol],
        open_ts=open_ts,
        close_ts=close_ts,
        contract_id=[contract_id] * n,
        open_prices=tbl["open"].to_numpy(zero_copy_only=False),
        high_prices=tbl["high"].to_numpy(zero_copy_only=False),
        low_prices=tbl["low"].to_numpy(zero_copy_only=False),
        close_prices=tbl["close"].to_numpy(zero_copy_only=False),
        eta_max=eta_max,
        cutoff_mode="truncate",
    )


def load_mt4_oilusd_stream(
    timeframe: str,
    *,
    repo_root: Path = REPO_ROOT,
    eta_max: float = ETA_MAX_DEFAULT,
) -> ObsBlockStream:
    """Load pre-2020 OILUSD bars from local MT4 SQLite (strictly WHERE close_ts < PRE20_CUTOFF_TS)."""
    bsec = int(TIMEFRAME_SECONDS[timeframe])
    db_fp = Path(repo_root).resolve() / MT4_SQLITE_REL
    con = sqlite3.connect(f"file:{db_fp}?mode=ro", uri=True)
    try:
        cur = con.cursor()
        rows = cur.execute(
            "SELECT bar_time_server_epoch, open, high, low, close "
            "FROM canonical_bars "
            "WHERE symbol = 'OILUSD' AND timeframe = ? AND (bar_time_server_epoch + ?) < ? "
            "ORDER BY bar_time_server_epoch ASC",
            (timeframe, bsec, PRE20_CUTOFF_TS),
        ).fetchall()
    finally:
        con.close()

    n = len(rows)
    if n == 0:
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return build_obs_block_stream(
            symbol="OILUSD",
            timeframe=timeframe,
            market_profile="FX_CFD_DAILY_SETTLE",
            tick_size=OILUSD_TICK_SIZE,
            open_ts=empty_i,
            close_ts=empty_i,
            contract_id=[],
            open_prices=empty_f,
            high_prices=empty_f,
            low_prices=empty_f,
            close_prices=empty_f,
            eta_max=eta_max,
            cutoff_mode="reject",
        )

    ots = np.fromiter((int(r[0]) for r in rows), dtype=np.int64, count=n)
    cts = ots + bsec
    op = np.fromiter((float(r[1]) for r in rows), dtype=np.float64, count=n)
    hp = np.fromiter((float(r[2]) for r in rows), dtype=np.float64, count=n)
    lp = np.fromiter((float(r[3]) for r in rows), dtype=np.float64, count=n)
    cp = np.fromiter((float(r[4]) for r in rows), dtype=np.float64, count=n)

    return build_obs_block_stream(
        symbol="OILUSD",
        timeframe=timeframe,
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=OILUSD_TICK_SIZE,
        open_ts=ots,
        close_ts=cts,
        contract_id=["OILUSD"] * n,
        open_prices=op,
        high_prices=hp,
        low_prices=lp,
        close_prices=cp,
        eta_max=eta_max,
        cutoff_mode="reject",
    )


# ---------------------------------------------------------------------------
# EXT_V2 / CORE_V1 30m Integer ATR60 Reconciliation
# ---------------------------------------------------------------------------


def _read_parquet_checked(path: Path, columns: Sequence[str], firewall: Optional[RuntimeInputFirewall]) -> pa.Table:
    if firewall is not None:
        return firewall.open_parquet_table(path, columns=columns)
    with open(path, "rb") as fh:
        return pq.read_table(fh, columns=list(columns))


def reconcile_with_ext_v2_30m(
    repo_root: Path = REPO_ROOT,
    *,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """Reconcile MT1 ObsBlockStream integer ATR60 against frozen CORE_V1/EXT_V2 30m segments.

    Verifies max_abs_error <= 1e-12 on all segments with identical block boundaries,
    and explicitly reports any segments where MT1's stricter intraday drop detector cut extra blocks.
    """
    repo_root = Path(repo_root).resolve()
    bi_cols = [
        "segment_id",
        "bar_idx_in_segment",
        "symbol",
        "contract_id",
        "close_ts",
        "tick_size",
        "streak_valid",
        "atr60_raw",
    ]
    ob_cols = [
        "segment_id",
        "d10_segment_seq",
        "bar_idx_in_segment",
        "symbol",
        "contract_id",
        "open_ts",
        "close_ts",
        "open",
        "high",
        "low",
        "close",
        "valid_ohlc",
        "gap_break",
        "decision_eligible",
    ]
    bi_tbl = _read_parquet_checked(repo_root / CORE_V1_BAR_INDEX_REL, bi_cols, firewall)
    ob_tbl = _read_parquet_checked(repo_root / CORE_V1_OBSERVED_REL, ob_cols, firewall)

    bi_seg = bi_tbl["segment_id"].to_pylist()
    bi_bidx = bi_tbl["bar_idx_in_segment"].to_numpy(zero_copy_only=False)
    bi_tick = bi_tbl["tick_size"].to_numpy(zero_copy_only=False)
    bi_sv = bi_tbl["streak_valid"].to_numpy(zero_copy_only=False)
    bi_atr60 = bi_tbl["atr60_raw"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)

    bi_map: Dict[Tuple[str, int], Tuple[int, float]] = {}
    tick_by_seg: Dict[str, float] = {}
    for i in range(bi_tbl.num_rows):
        seg = bi_seg[i]
        bi_map[(seg, int(bi_bidx[i]))] = (int(bi_sv[i]), float(bi_atr60[i]))
        tick_by_seg[seg] = float(bi_tick[i])

    ob_seg = ob_tbl["segment_id"].to_pylist()
    ob_seq = ob_tbl["d10_segment_seq"].to_numpy(zero_copy_only=False)
    ob_bidx = ob_tbl["bar_idx_in_segment"].to_numpy(zero_copy_only=False)
    ob_sym = ob_tbl["symbol"].to_pylist()
    ob_cid = ob_tbl["contract_id"].to_pylist()
    ob_ots = ob_tbl["open_ts"].to_numpy(zero_copy_only=False)
    ob_cts = ob_tbl["close_ts"].to_numpy(zero_copy_only=False)
    ob_o = ob_tbl["open"].to_numpy(zero_copy_only=False)
    ob_h = ob_tbl["high"].to_numpy(zero_copy_only=False)
    ob_l = ob_tbl["low"].to_numpy(zero_copy_only=False)
    ob_c = ob_tbl["close"].to_numpy(zero_copy_only=False)
    ob_v = ob_tbl["valid_ohlc"].to_numpy(zero_copy_only=False)
    ob_gb = ob_tbl["gap_break"].to_numpy(zero_copy_only=False)
    ob_dec = ob_tbl["decision_eligible"].to_numpy(zero_copy_only=False)

    seg_positions: Dict[str, List[int]] = {}
    seg_meta: Dict[str, Tuple[int, str, str]] = {}
    for i in range(ob_tbl.num_rows):
        seg = ob_seg[i]
        if seg not in seg_positions:
            seg_positions[seg] = []
            seg_meta[seg] = (int(ob_seq[i]), ob_sym[i], ob_cid[i])
        seg_positions[seg].append(i)

    ordered_segs = sorted(seg_positions.keys(), key=lambda s: (seg_meta[s][0], s))

    matched_block_segments = 0
    cross_block_diff_segments: List[Dict[str, Any]] = []
    matched_bars_compared = 0
    matched_null_mismatch = 0
    matched_max_abs_err_int = 0.0
    matched_max_abs_err_raw = 0.0
    total_intrasession_cuts = 0
    total_v_valid_dec_bars = 0
    total_dec_bars_checked = 0
    max_close_ts_seen = 0

    for seg in ordered_segs:
        raw_idx = np.asarray(seg_positions[seg], dtype=np.int64)
        bidx_unsorted = ob_bidx[raw_idx]
        if raw_idx.size > 1 and np.any(bidx_unsorted[1:] <= bidx_unsorted[:-1]):
            raw_idx = raw_idx[np.argsort(bidx_unsorted, kind="mergesort")]

        _, sym, cid = seg_meta[seg]
        stream = build_obs_block_stream(
            symbol=sym,
            timeframe="30m",
            market_profile="CN_FUTURES",
            tick_size=tick_by_seg[seg],
            open_ts=ob_ots[raw_idx],
            close_ts=ob_cts[raw_idx],
            contract_id=[cid] * raw_idx.size,
            open_prices=ob_o[raw_idx],
            high_prices=ob_h[raw_idx],
            low_prices=ob_l[raw_idx],
            close_prices=ob_c[raw_idx],
            valid_ohlc=ob_v[raw_idx],
            upstream_gap_break=ob_gb[raw_idx],
            cutoff_mode="reject",
        )
        if stream.max_close_ts is not None:
            max_close_ts_seen = max(max_close_ts_seen, stream.max_close_ts)

        extra_cuts = sum(1 for r in stream.gap_reason if r == "INTRASESSION_DROP")
        total_intrasession_cuts += extra_cuts

        dec_locs = np.flatnonzero(ob_dec[raw_idx])
        total_dec_bars_checked += int(dec_locs.size)
        total_v_valid_dec_bars += int(np.sum(stream.v_valid[dec_locs]))

        seg_bidx = ob_bidx[raw_idx]
        # Compare streak_valid on decision bars to detect cross-block differences
        sv_diffs = 0
        seg_err_int = 0.0
        seg_err_raw = 0.0
        seg_null_mm = 0
        seg_cmp = 0

        for loc in dec_locs:
            up_sv, up_atr60_raw = bi_map[(seg, int(seg_bidx[loc]))]
            mt1_sv = int(stream.streak_valid[loc])
            if mt1_sv != up_sv:
                sv_diffs += 1
                continue
            mt1_a60_int = float(stream.atr60_int[loc])
            up_a60_int = up_atr60_raw * float(PRICE_SCALE)
            mt1_nan = np.isnan(mt1_a60_int)
            up_nan = np.isnan(up_atr60_raw)
            if mt1_nan != up_nan:
                seg_null_mm += 1
            elif not mt1_nan:
                seg_cmp += 1
                e_int = abs(mt1_a60_int - up_a60_int)
                e_raw = abs((mt1_a60_int / float(PRICE_SCALE)) - up_atr60_raw)
                if e_int > seg_err_int:
                    seg_err_int = e_int
                if e_raw > seg_err_raw:
                    seg_err_raw = e_raw

        if extra_cuts == 0 and sv_diffs == 0:
            matched_block_segments += 1
            matched_bars_compared += seg_cmp
            matched_null_mismatch += seg_null_mm
            matched_max_abs_err_int = max(matched_max_abs_err_int, seg_err_int)
            matched_max_abs_err_raw = max(matched_max_abs_err_raw, seg_err_raw)
        else:
            cross_block_diff_segments.append(
                {
                    "segment_id": seg,
                    "symbol": sym,
                    "extra_intrasession_cuts": extra_cuts,
                    "decision_bars_with_streak_diff": sv_diffs,
                    "aligned_decision_bars_compared": seg_cmp,
                    "aligned_bars_max_abs_err_raw": seg_err_raw,
                }
            )
            matched_max_abs_err_raw = max(matched_max_abs_err_raw, seg_err_raw)

    passed = (
        matched_block_segments > 0
        and matched_null_mismatch == 0
        and matched_max_abs_err_raw <= FLOAT_ABS_TOL
        and max_close_ts_seen < PRE20_CUTOFF_TS
    )
    return {
        "segments_total": len(ordered_segs),
        "segments_zero_cross_block_diff": matched_block_segments,
        "segments_with_stricter_mt1_intrasession_cuts": len(cross_block_diff_segments),
        "total_extra_intrasession_cuts": total_intrasession_cuts,
        "decision_bars_total": total_dec_bars_checked,
        "decision_bars_v_valid": total_v_valid_dec_bars,
        "zero_diff_segments_bars_compared": matched_bars_compared,
        "zero_diff_segments_null_mismatch": matched_null_mismatch,
        "zero_diff_segments_max_abs_err_atr60_int": matched_max_abs_err_int,
        "zero_diff_segments_max_abs_err_atr60_raw": matched_max_abs_err_raw,
        "tolerance": FLOAT_ABS_TOL,
        "max_close_ts": max_close_ts_seen,
        "cross_block_diff_details": cross_block_diff_segments,
        "passed": passed,
    }
