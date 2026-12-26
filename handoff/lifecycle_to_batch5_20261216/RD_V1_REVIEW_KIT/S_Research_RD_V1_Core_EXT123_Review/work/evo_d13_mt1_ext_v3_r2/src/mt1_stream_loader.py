"""MT1 universal 8+4 multi-timeframe continuous obs_block stream loader (D13-MT1-EXT-V3-02, V2.3).

V2.3 Upgrades:
- Domestic 8-TF full spectrum: 5m (native), 10m/15m/30m/60m/120m/240m (derived ONE-STEP from same-contract 5m
  via canonical_session_aggregator), and 1d (native official daily).
- External OILUSD 4-TF pre-2020 spectrum: H4, D1, 2d, W1.
- Raw wallclock 30m/60m/240m parquets are NEVER read as feature measurement inputs.
- ObsBlockStream carries exact `bar_minutes`, dimensionless `bar_fill_ratio`, and truthful `origin`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .binding_mt1_v3 import (
    D10_TICK_SIZES,
    DOMESTIC_DERIVED_SESSION_TFS_6,
    DOMESTIC_TFS_8,
    ETA_MAX_DEFAULT,
    MAX_SCHEDULED_CLOSURE_SEC,
    MT4_SQLITE_REL,
    OILUSD_TICK_SIZE,
    ORIGIN_CANONICAL_SESSION_FROM_5M,
    ORIGIN_NATIVE_1D,
    ORIGIN_NATIVE_5M,
    ORIGIN_NATIVE_MT4_OILUSD,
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
        (11 * 60 + 30, 13 * 60 + 30),  # Commodity futures 11:30 -> 13:30 (7200s)
        (11 * 60 + 30, 13 * 60 + 0),   # CFFEX financial futures 11:30 -> 13:00 (5400s)
        (12 * 60 + 0, 13 * 60 + 0),    # Legacy 60m bucket 12:00 -> 13:00 (3600s)
    }
)
_CN_SESSION_CLOSE_MINUTES = frozenset(
    {
        15 * 60 + 0,   # 15:00 commodity & equity-index close
        15 * 60 + 15,  # 15:15 CFFEX bond futures close
        16 * 60 + 0,   # 240m legacy wallclock bucket end
        23 * 60 + 0,   # 23:00 night close
        23 * 60 + 30,  # 23:30 night close
        0 * 60 + 0,    # 00:00 legacy night bucket end
        1 * 60 + 0,    # 01:00 night close (ni/sn)
        2 * 60 + 30,   # 02:30 night close (sc)
    }
)
_CN_SESSION_OPEN_MINUTES = frozenset(
    {
        8 * 60 + 0,    # 08:00 legacy 240m open
        9 * 60 + 0,    # 09:00 commodity day open
        9 * 60 + 15,   # 09:15 CFFEX bond day open
        9 * 60 + 30,   # 09:30 CFFEX equity-index day open
        20 * 60 + 0,   # 20:00 legacy 240m night open
        21 * 60 + 0,   # 21:00 commodity night open
    }
)
# Verified exchange-wide delayed night-session openings (prev_close_ts, cur_open_ts) in Shanghai wall-clock epoch.
# 2019-12-25: SHFE/DCE/CZCE/INE collectively delayed night open from 21:00 to 22:30.
# Under canonical session-elapsed bucketing, ALL intraday TFs (5m..240m) close day at 15:00 and open at 22:30!
CN_EXCHANGE_DELAYED_NIGHT_OPENS: FrozenSet[Tuple[int, int]] = frozenset(
    {
        (1577286000, 1577313000),  # 2019-12-25 15:00 -> 22:30 (gap=27000s)
        (1577286000, 1577311200),  # 2019-12-25 15:00 -> 22:00 (legacy 60m clock bucket compatibility)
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
    """Classify the gap between two consecutive valid bars into CONTIGUOUS, SCHEDULED_CLOSURE, or DATA_GAP_OR_ROLL."""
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
        if 3600 <= gap_sec <= 5400:
            return GAP_CLASS_SCHEDULED_CLOSURE, "DAILY_SETTLEMENT_CLOSURE"
        if 82800 <= gap_sec <= 97200:
            return GAP_CLASS_SCHEDULED_CLOSURE, "HOLIDAY_CLOSURE"
        if gap_sec >= 144000:
            return GAP_CLASS_SCHEDULED_CLOSURE, "WEEKEND_OR_HOLIDAY_CLOSURE"
        return GAP_CLASS_DATA_GAP_OR_ROLL, "INTRASESSION_DROP"

    if profile == "CN_FUTURES":
        if bar_sec >= 86400:
            return GAP_CLASS_SCHEDULED_CLOSURE, "DAILY_OVERNIGHT_OR_HOLIDAY"
        prev_hm = (int(prev_close_ts) % 86400) // 60
        cur_hm = (int(cur_open_ts) % 86400) // 60

        if (prev_hm, cur_hm) == _CN_MORNING_BREAK and gap_sec == 900:
            return GAP_CLASS_SCHEDULED_CLOSURE, "MORNING_BREAK"
        if (prev_hm, cur_hm) in _CN_LUNCH_BREAKS and gap_sec in (3600, 5400, 7200):
            return GAP_CLASS_SCHEDULED_CLOSURE, "LUNCH_BREAK"
        delayed_set = (
            CN_EXCHANGE_DELAYED_NIGHT_OPENS if exchange_delayed_opens is None else exchange_delayed_opens
        )
        if (int(prev_close_ts), int(cur_open_ts)) in delayed_set:
            return GAP_CLASS_SCHEDULED_CLOSURE, "EXCHANGE_DELAYED_NIGHT_OPEN"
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

    open_ts: np.ndarray            # int64
    close_ts: np.ndarray           # int64
    open_int: np.ndarray           # int64
    high_int: np.ndarray           # int64
    low_int: np.ndarray            # int64
    close_int: np.ndarray          # int64
    tick_int_arr: np.ndarray       # int64
    contract_id: Tuple[str, ...]
    valid_ohlc: np.ndarray         # bool

    gap_sec: np.ndarray            # int64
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

    # V2.3 provenance & bar completeness fields
    origin: str
    bar_minutes: np.ndarray        # int32
    bar_fill_ratio: np.ndarray     # float64 dimensionless (bar_minutes / target_minutes)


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
    bar_minutes: Optional[Sequence[int]] = None,
    bar_fill_ratio: Optional[Sequence[float]] = None,
    origin: str = "unspecified",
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

    default_bmin = max(1, bsec // 60)
    bmin_arr = (
        np.full(n, default_bmin, dtype=np.int32)
        if bar_minutes is None
        else np.asarray(bar_minutes, dtype=np.int32)[keep_mask]
    )
    bfill_arr = (
        np.ones(n, dtype=np.float64)
        if bar_fill_ratio is None
        else np.asarray(bar_fill_ratio, dtype=np.float64)[keep_mask]
    )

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

    for bid, (s, e) in enumerate(blocks):
        length = e - s
        obs_block_id[s:e] = bid
        obs_idx_in_block[s:e] = np.arange(0, length, dtype=np.int64)
        streak_valid[s:e] = np.arange(1, length + 1, dtype=np.int64)

        if length < 2:
            continue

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
        origin=origin,
        bar_minutes=bmin_arr,
        bar_fill_ratio=bfill_arr,
    )


# ---------------------------------------------------------------------------
# On-Disk 8+4 Multi-Timeframe Stream Loaders (Pure OHLC, Strictly <2020)
# ---------------------------------------------------------------------------


def _read_same_contract_raw_parquet(
    symbol: str,
    contract_id: str,
    raw_tf: str,
    *,
    repo_root: Path = REPO_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Read ONLY authorized raw_tf in ('5m', '1d') from same-contract raw_tq directory."""
    if raw_tf not in ("5m", "1d"):
        raise ValueError(
            f"RAW_WALLCLOCK_FORBIDDEN_AS_MEASUREMENT_INPUT:raw_tf={raw_tf!r},allowed=('5m','1d')"
        )
    if symbol not in D10_TICK_SIZES:
        raise ValueError(f"UNAUTHORIZED_OR_UNKNOWN_D10_SYMBOL:{symbol!r}")

    sym_dir = symbol.replace(".", "_")
    cid_dir = contract_id.replace(".", "_")
    fp = Path(repo_root).resolve() / TQ_CONTRACTS_ROOT_REL / sym_dir / cid_dir / f"{raw_tf}.parquet"
    if not fp.is_file():
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return empty_i, empty_i, empty_f, empty_f, empty_f, empty_f

    cols = ["datetime", "open", "high", "low", "close"]
    if firewall is not None:
        tbl = firewall.open_parquet_table(fp, columns=cols)
    else:
        with open(fp, "rb") as fh:
            tbl = pq.read_table(fh, columns=cols)

    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
    open_ts = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
    close_offset = 54000 if raw_tf == "1d" else TIMEFRAME_SECONDS[raw_tf]
    close_ts = open_ts + close_offset
    return (
        open_ts,
        close_ts,
        tbl["open"].to_numpy(zero_copy_only=False),
        tbl["high"].to_numpy(zero_copy_only=False),
        tbl["low"].to_numpy(zero_copy_only=False),
        tbl["close"].to_numpy(zero_copy_only=False),
    )


def load_tq_contract_stream(
    symbol: str,
    contract_id: str,
    timeframe: str,
    *,
    repo_root: Path = REPO_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
    eta_max: float = ETA_MAX_DEFAULT,
) -> ObsBlockStream:
    """Load one authorized D10 single-contract stream across DOMESTIC_TFS_8 strictly < 2020-01-01.

    - '5m' -> native same-contract 5m.parquet (origin='native_same_contract_5m')
    - '10m','15m','30m','60m','120m','240m' -> ONE-STEP canonical session-elapsed aggregation from
      same-contract 5m.parquet (origin='canonical_session_elapsed_from_same_contract_5m')
    - '1d' -> native same-contract official 1d.parquet (origin='native_same_contract_official_1d')
    Never reads raw wallclock 30m/60m/240m parquets; never substitutes index bars.
    """
    if timeframe not in DOMESTIC_TFS_8:
        raise ValueError(f"UNSUPPORTED_DOMESTIC_TIMEFRAME:{timeframe!r}")
    if symbol not in D10_TICK_SIZES:
        raise ValueError(f"UNAUTHORIZED_OR_UNKNOWN_D10_SYMBOL:{symbol!r}")

    if timeframe in ("5m", "1d"):
        ots, cts, op, hp, lp, cp = _read_same_contract_raw_parquet(
            symbol, contract_id, timeframe, repo_root=repo_root, firewall=firewall
        )
        n = int(ots.shape[0])
        origin = ORIGIN_NATIVE_5M if timeframe == "5m" else ORIGIN_NATIVE_1D
        return build_obs_block_stream(
            symbol=symbol,
            timeframe=timeframe,
            market_profile="CN_FUTURES",
            tick_size=D10_TICK_SIZES[symbol],
            open_ts=ots,
            close_ts=cts,
            contract_id=[contract_id] * n,
            open_prices=op,
            high_prices=hp,
            low_prices=lp,
            close_prices=cp,
            origin=origin,
            eta_max=eta_max,
            cutoff_mode="truncate",
        )

    # Derived one-step from same-contract 5m ONLY
    from .canonical_session_aggregator import aggregate_5m_to_canonical_session_bars

    ots5, cts5, op5, hp5, lp5, cp5 = _read_same_contract_raw_parquet(
        symbol, contract_id, "5m", repo_root=repo_root, firewall=firewall
    )
    n5 = int(ots5.shape[0])
    agg = aggregate_5m_to_canonical_session_bars(
        symbol=symbol,
        source_timeframe="5m",
        target_timeframe=timeframe,
        open_ts=ots5,
        close_ts=cts5,
        contract_id=[contract_id] * n5,
        open_prices=op5,
        high_prices=hp5,
        low_prices=lp5,
        close_prices=cp5,
        cutoff_mode="truncate",
        suppress_carry_flat=True,
        market_profile="CN_FUTURES",
    )
    return build_obs_block_stream(
        symbol=symbol,
        timeframe=timeframe,
        market_profile="CN_FUTURES",
        tick_size=D10_TICK_SIZES[symbol],
        open_ts=agg.open_ts,
        close_ts=agg.close_ts,
        contract_id=agg.contract_id,
        open_int=agg.open_int,
        high_int=agg.high_int,
        low_int=agg.low_int,
        close_int=agg.close_int,
        upstream_gap_break=agg.upstream_gap_break,
        bar_minutes=agg.bar_minutes,
        bar_fill_ratio=agg.bar_fill_ratio,
        origin=ORIGIN_CANONICAL_SESSION_FROM_5M,
        eta_max=eta_max,
        cutoff_mode="reject",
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
            origin=ORIGIN_NATIVE_MT4_OILUSD,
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
        origin=ORIGIN_NATIVE_MT4_OILUSD,
        eta_max=eta_max,
        cutoff_mode="reject",
    )
