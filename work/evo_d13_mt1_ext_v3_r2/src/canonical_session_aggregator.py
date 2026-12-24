"""Canonical one-step session-elapsed bar aggregator (D13-MT1-EXT-V3-02, V2.3).

Repo-reusable single source of truth for deriving all 6 domestic intraday higher timeframes
(10m, 15m, 30m, 60m, 120m, 240m) directly in ONE STEP from same-contract 5m atomic bars:
  - Strictly forbids chained resampling (e.g. 5m -> 60m -> 120m).
  - Strictly forbids substituting futures_index bars for tradable single-contract bars.
  - Trading-day elapsed-minute full bucketing (k = target_min // 5 in {2, 3, 6, 12, 24, 48}):
      * Starts from the first bar of each trading day (21:00 night open, or 09:00/09:15/09:30 day open).
      * Accumulates k valid 5m bars continuously across night-to-day, 10:15-10:30 morning break,
        and lunch breaks (11:30-13:30 commodity / 11:30-13:00 CFFEX).
      * Force-closes ONLY at trading-day end (15:00/15:15) or on DATA_GAP_OR_ROLL / contract roll / invalid OHLC.
      * Emits exact bar_minutes and dimensionless bar_fill_ratio = bar_minutes / target_minutes.
  - Pure-OHLC carry-flat bar suppression (Iron Law 3: zero volume access):
      * Sub-bar i is carry-flat iff i > 0, same contract as i-1, and O==H==L==C==prev_close_int.
      * If a bucket contains >= 1 non-carry-flat sub-bar, merge OHLC over non-carry-flat sub-bars only.
      * If ALL sub-bars in a bucket are carry-flat (e.g. limit-up/down lock), preserve 1 flat bar.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .binding_mt1_v3 import (
    ORIGIN_CANONICAL_SESSION_FROM_5M,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    enforce_pre20_cutoff,
)
from .mt1_stream_loader import (
    GAP_CLASS_DATA_GAP_OR_ROLL,
    classify_interbar_gap,
    scale_price_array_int,
)

CANONICAL_SESSION_TARGET_MINUTES: Dict[str, int] = {
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "120m": 120,
    "240m": 240,
}

CLOSE_REASON_FULL_BUCKET: str = "FULL_BUCKET"
CLOSE_REASON_TRADING_DAY_CLOSE: str = "TRADING_DAY_CLOSE"
CLOSE_REASON_GAP_OR_ROLL: str = "GAP_OR_ROLL_CLOSE"
CLOSE_REASON_STREAM_END: str = "STREAM_END"


@dataclass
class CanonicalAggregatedBars:
    """Exact integer-domain output of one-step 5m -> canonical session-elapsed aggregation."""

    symbol: str
    source_timeframe: str
    target_timeframe: str
    target_minutes: int
    k_sub_bars: int
    origin: str
    n_bars: int
    max_close_ts: Optional[int]

    open_ts: np.ndarray                 # int64 Shanghai wall-clock epoch seconds
    close_ts: np.ndarray                # int64 Shanghai wall-clock epoch seconds
    open_int: np.ndarray                # int64
    high_int: np.ndarray                # int64
    low_int: np.ndarray                 # int64
    close_int: np.ndarray               # int64
    contract_id: Tuple[str, ...]

    bar_minutes: np.ndarray             # int32 (actual elapsed trading minutes = sub_bar_count * 5)
    bar_fill_ratio: np.ndarray          # float64 dimensionless (bar_minutes / target_minutes)
    sub_bar_count: np.ndarray           # int32
    carry_flat_dropped_count: np.ndarray  # int32
    all_carry_flat_preserved: np.ndarray  # bool
    close_reason: Tuple[str, ...]
    upstream_gap_break: np.ndarray      # bool (True on first bar after a DATA_GAP_OR_ROLL forced close)


def is_new_trading_day_boundary(prev_open_ts_sh: int, cur_open_ts_sh: int) -> bool:
    """Causal Chinese futures trading-day rollover predicate (Shanghai wall-clock epoch seconds).

    A trading day ends whenever the previous bar was in the daytime session (08:00 <= HH:MM < 18:00)
    and the next bar either starts a night session (HH:MM >= 18:00) or falls on a later calendar day.
    Night bars (21:00..02:30) seamlessly belong to the SAME trading day as the following morning (09:00..15:00).
    """
    prev_hm = (int(prev_open_ts_sh) % 86400) // 60
    cur_hm = (int(cur_open_ts_sh) % 86400) // 60
    prev_day = int(prev_open_ts_sh) // 86400
    cur_day = int(cur_open_ts_sh) // 86400
    prev_daytime = 8 * 60 <= prev_hm < 18 * 60
    return bool(prev_daytime and (cur_hm >= 18 * 60 or cur_day != prev_day))


def aggregate_5m_to_canonical_session_bars(
    *,
    symbol: str,
    target_timeframe: str,
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    contract_id: Sequence[str],
    source_timeframe: str = "5m",
    open_int: Optional[Sequence[int]] = None,
    high_int: Optional[Sequence[int]] = None,
    low_int: Optional[Sequence[int]] = None,
    close_int: Optional[Sequence[int]] = None,
    open_prices: Optional[Sequence[float]] = None,
    high_prices: Optional[Sequence[float]] = None,
    low_prices: Optional[Sequence[float]] = None,
    close_prices: Optional[Sequence[float]] = None,
    valid_ohlc: Optional[Sequence[bool]] = None,
    price_scale: int = PRICE_SCALE,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    cutoff_mode: str = "truncate",
    suppress_carry_flat: bool = True,
    market_profile: str = "CN_FUTURES",
) -> CanonicalAggregatedBars:
    """One-step canonical session-elapsed aggregator from same-contract 5m bars.

    Strictly rejects any source_timeframe != '5m' (forbidding chained resampling).
    """
    if source_timeframe != "5m":
        raise ValueError(
            f"CHAINED_RESAMPLING_FORBIDDEN:source_timeframe={source_timeframe!r},must_be='5m'"
        )
    if target_timeframe not in CANONICAL_SESSION_TARGET_MINUTES:
        raise ValueError(f"UNSUPPORTED_CANONICAL_TARGET_TIMEFRAME:{target_timeframe!r}")

    target_min = int(CANONICAL_SESSION_TARGET_MINUTES[target_timeframe])
    k_sub = target_min // 5

    ots_raw = np.asarray(open_ts, dtype=np.int64)
    cts_raw = np.asarray(close_ts, dtype=np.int64)
    n_raw = int(cts_raw.shape[0])
    if ots_raw.shape[0] != n_raw or len(contract_id) != n_raw:
        raise ValueError("AGGREGATOR_INPUT_LENGTH_MISMATCH")

    # Entry-point <2020 cutoff lock on source 5m bars
    keep_mask, _ = enforce_pre20_cutoff(
        cts_raw, cutoff_ts=cutoff_ts, mode=cutoff_mode, source_label=f"{symbol}:5m->{target_timeframe}"
    )
    ots = ots_raw[keep_mask]
    cts = cts_raw[keep_mask]
    cids = tuple(str(c) for c, k in zip(contract_id, keep_mask) if k)
    n = int(cts.shape[0])

    if open_int is not None and high_int is not None and low_int is not None and close_int is not None:
        oi = np.asarray(open_int, dtype=np.int64)[keep_mask]
        hi = np.asarray(high_int, dtype=np.int64)[keep_mask]
        li = np.asarray(low_int, dtype=np.int64)[keep_mask]
        ci = np.asarray(close_int, dtype=np.int64)[keep_mask]
        finite_ohlc = np.ones(n, dtype=bool)
    else:
        if open_prices is None or high_prices is None or low_prices is None or close_prices is None:
            raise ValueError("MUST_PROVIDE_EITHER_INT_OR_FLOAT_OHLC")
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
    usable = (
        v_in
        & finite_ohlc
        & (cts > ots)
        & (li <= ci)
        & (ci <= hi)
        & (li <= oi)
        & (oi <= hi)
    )

    if n == 0 or not np.any(usable):
        return CanonicalAggregatedBars(
            symbol=symbol,
            source_timeframe="5m",
            target_timeframe=target_timeframe,
            target_minutes=target_min,
            k_sub_bars=k_sub,
            origin=ORIGIN_CANONICAL_SESSION_FROM_5M,
            n_bars=0,
            max_close_ts=None,
            open_ts=np.empty(0, dtype=np.int64),
            close_ts=np.empty(0, dtype=np.int64),
            open_int=np.empty(0, dtype=np.int64),
            high_int=np.empty(0, dtype=np.int64),
            low_int=np.empty(0, dtype=np.int64),
            close_int=np.empty(0, dtype=np.int64),
            contract_id=(),
            bar_minutes=np.empty(0, dtype=np.int32),
            bar_fill_ratio=np.empty(0, dtype=np.float64),
            sub_bar_count=np.empty(0, dtype=np.int32),
            carry_flat_dropped_count=np.empty(0, dtype=np.int32),
            all_carry_flat_preserved=np.empty(0, dtype=bool),
            close_reason=(),
            upstream_gap_break=np.empty(0, dtype=bool),
        )

    # Pure-OHLC carry-flat identification (strictly zero volume access!)
    # Sub-bar i is carry-flat iff previous valid bar had same contract_id and O==H==L==C==prev_close_int.
    is_flat = usable & (oi == hi) & (hi == li) & (li == ci)
    is_carry_flat = np.zeros(n, dtype=bool)
    prev_valid_idx = -1
    for i in range(n):
        if not usable[i]:
            prev_valid_idx = -1
            continue
        if prev_valid_idx >= 0 and cids[i] == cids[prev_valid_idx]:
            if is_flat[i] and oi[i] == ci[prev_valid_idx]:
                is_carry_flat[i] = True
        prev_valid_idx = i

    out_open_ts: List[int] = []
    out_close_ts: List[int] = []
    out_open_int: List[int] = []
    out_high_int: List[int] = []
    out_low_int: List[int] = []
    out_close_int: List[int] = []
    out_cids: List[str] = []
    out_bar_min: List[int] = []
    out_fill_ratio: List[float] = []
    out_sub_cnt: List[int] = []
    out_cf_drop: List[int] = []
    out_all_cf: List[bool] = []
    out_reason: List[str] = []
    out_ugb: List[bool] = []

    def _emit_bucket(idxs: List[int], reason: str, ugb_flag: bool) -> None:
        arr_idx = np.asarray(idxs, dtype=np.int64)
        cnt = int(arr_idx.size)
        b_open_ts = int(ots[arr_idx[0]])
        b_close_ts = int(cts[arr_idx[-1]])
        if b_close_ts >= int(cutoff_ts):
            if cutoff_mode == "reject":
                enforce_pre20_cutoff(
                    np.array([b_close_ts], dtype=np.int64),
                    cutoff_ts=cutoff_ts,
                    mode="reject",
                    source_label=f"{symbol}:{target_timeframe}",
                )
            return
        b_o = oi[arr_idx]
        b_h = hi[arr_idx]
        b_l = li[arr_idx]
        b_c = ci[arr_idx]
        b_cf = is_carry_flat[arr_idx]

        if suppress_carry_flat:
            m_nc = ~b_cf
            n_nc = int(np.sum(m_nc))
            if n_nc > 0:
                agg_o = int(b_o[m_nc][0])
                agg_h = int(np.max(b_h[m_nc]))
                agg_l = int(np.min(b_l[m_nc]))
                agg_c = int(b_c[m_nc][-1])
                cf_dropped = cnt - n_nc
                all_cf = False
            else:
                # All sub-bars are carry-flat (e.g. one-line limit lock): preserve 1 flat bar continuously
                agg_o = int(b_o[0])
                agg_h = int(np.max(b_h))
                agg_l = int(np.min(b_l))
                agg_c = int(b_c[-1])
                cf_dropped = 0
                all_cf = True
        else:
            agg_o = int(b_o[0])
            agg_h = int(np.max(b_h))
            agg_l = int(np.min(b_l))
            agg_c = int(b_c[-1])
            cf_dropped = 0
            all_cf = bool(np.all(b_cf))

        bmin = cnt * 5
        out_open_ts.append(b_open_ts)
        out_close_ts.append(b_close_ts)
        out_open_int.append(agg_o)
        out_high_int.append(agg_h)
        out_low_int.append(agg_l)
        out_close_int.append(agg_c)
        out_cids.append(cids[arr_idx[0]])
        out_bar_min.append(bmin)
        out_fill_ratio.append(float(bmin) / float(target_min))
        out_sub_cnt.append(cnt)
        out_cf_drop.append(cf_dropped)
        out_all_cf.append(all_cf)
        out_reason.append(reason)
        out_ugb.append(ugb_flag)

    # Online strictly causal single-pass bucketing
    cur_bucket: List[int] = []
    next_ugb: bool = False
    prev_idx: int = -1

    for i in range(n):
        if not usable[i]:
            if cur_bucket:
                _emit_bucket(cur_bucket, CLOSE_REASON_GAP_OR_ROLL, next_ugb)
                cur_bucket = []
            next_ugb = True
            prev_idx = -1
            continue

        if prev_idx >= 0:
            g_cls, _ = classify_interbar_gap(
                prev_close_ts=int(cts[prev_idx]),
                cur_open_ts=int(ots[i]),
                prev_contract_id=cids[prev_idx],
                cur_contract_id=cids[i],
                bar_sec=300,
                market_profile=market_profile,
            )
            if g_cls == GAP_CLASS_DATA_GAP_OR_ROLL:
                if cur_bucket:
                    _emit_bucket(cur_bucket, CLOSE_REASON_GAP_OR_ROLL, next_ugb)
                    cur_bucket = []
                next_ugb = True
            elif is_new_trading_day_boundary(int(ots[prev_idx]), int(ots[i])):
                if cur_bucket:
                    _emit_bucket(cur_bucket, CLOSE_REASON_TRADING_DAY_CLOSE, next_ugb)
                    cur_bucket = []
                    next_ugb = False

        cur_bucket.append(i)
        prev_idx = i

        if len(cur_bucket) == k_sub:
            _emit_bucket(cur_bucket, CLOSE_REASON_FULL_BUCKET, next_ugb)
            cur_bucket = []
            next_ugb = False

    if cur_bucket:
        _emit_bucket(cur_bucket, CLOSE_REASON_STREAM_END, next_ugb)

    arr_cts = np.asarray(out_close_ts, dtype=np.int64)
    max_cts = int(np.max(arr_cts)) if arr_cts.size > 0 else None
    if max_cts is not None and max_cts >= int(cutoff_ts):
        raise RuntimeError(f"POST_AGG_CUTOFF_VIOLATION:{max_cts}>={cutoff_ts}")

    return CanonicalAggregatedBars(
        symbol=symbol,
        source_timeframe="5m",
        target_timeframe=target_timeframe,
        target_minutes=target_min,
        k_sub_bars=k_sub,
        origin=ORIGIN_CANONICAL_SESSION_FROM_5M,
        n_bars=int(arr_cts.size),
        max_close_ts=max_cts,
        open_ts=np.asarray(out_open_ts, dtype=np.int64),
        close_ts=arr_cts,
        open_int=np.asarray(out_open_int, dtype=np.int64),
        high_int=np.asarray(out_high_int, dtype=np.int64),
        low_int=np.asarray(out_low_int, dtype=np.int64),
        close_int=np.asarray(out_close_int, dtype=np.int64),
        contract_id=tuple(out_cids),
        bar_minutes=np.asarray(out_bar_min, dtype=np.int32),
        bar_fill_ratio=np.asarray(out_fill_ratio, dtype=np.float64),
        sub_bar_count=np.asarray(out_sub_cnt, dtype=np.int32),
        carry_flat_dropped_count=np.asarray(out_cf_drop, dtype=np.int32),
        all_carry_flat_preserved=np.asarray(out_all_cf, dtype=bool),
        close_reason=tuple(out_reason),
        upstream_gap_break=np.asarray(out_ugb, dtype=bool),
    )
