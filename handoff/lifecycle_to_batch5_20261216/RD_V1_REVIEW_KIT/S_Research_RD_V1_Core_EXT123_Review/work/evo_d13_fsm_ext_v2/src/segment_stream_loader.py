"""Integer-domain segment stream loader aligned 100% with EXT_V1 boundary semantics.

Implements all 3 mandatory Stage 0 reconciliation rules:
1. Segment-head & reset (gap_break / valid_ohlc=False) bars record prev_close_int only
   and do NOT append (H - L) to run_tr; first TR starts on consecutive valid bar #2
   (streak_valid >= 15 -> 14 TRs -> atr14_int; streak_valid >= 61 -> 60 TRs -> atr60_int).
2. Integer-domain safe denominator: tick_int = round(tick_size * 10000); when atr60_int is ready
   (streak_valid >= 61), safe_atr60_int = max(atr60_int, float(tick_int)), is_zero_atr60 = (atr60_int <= 0.0).
   Reconciles dist_close_ma{p}_atr60 (11 MAs) and er_w{w} (10 windows, plen == 0 -> er = 0.0) <= 1e-12.
3. Bilateral deduction tailwind helper get_deduct_tailwind(row, p, k, direction) = -direction * row[...].
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .binding_v2 import (
    DEDUCTION_HORIZONS_3,
    ER_WINDOWS_10,
    ER_WINDOWS_EXT_4,
    ER_WINDOWS_LEGACY_6,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    REPO_ROOT,
    UPSTREAM_PATHS,
    RuntimeInputFirewall,
)

_MA_PERIOD_SET = frozenset(MA_PERIODS_11)
_DEDUCT_K_SET = frozenset(DEDUCTION_HORIZONS_3)


# ---------------------------------------------------------------------------
# Rule 3: Bilateral Deduction Tailwind Sign Helper
# ---------------------------------------------------------------------------


def get_deduct_tailwind(row: Mapping[str, Any], p: int, k: int, direction: int) -> Optional[float]:
    """Return bilateral deduction tailwind: -direction * row[f'deduct_threshold_atr60_ma{p}_k{k}'].

    Upstream stores thresholds for +1 (long) where negative threshold = low rollout = tailwind.
    Multiplying by -direction makes positive values ALWAYS represent deduction tailwind and
    negative values ALWAYS represent deduction headwind/wall for both long (+1) and short (-1).
    """
    if isinstance(p, bool) or int(p) not in _MA_PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{p!r}")
    if isinstance(k, bool) or int(k) not in _DEDUCT_K_SET:
        raise ValueError(f"ILLEGAL_DEDUCTION_HORIZON:{k!r}")
    if isinstance(direction, bool) or int(direction) not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction!r}")

    col = f"deduct_threshold_atr60_ma{int(p)}_k{int(k)}"
    raw = row[col]
    if raw is None:
        return None
    fv = float(raw)
    if math.isnan(fv):
        return None
    if not math.isfinite(fv):
        raise ValueError(f"NON_FINITE_DEDUCT_THRESHOLD:{col}={raw!r}")
    res = -float(int(direction)) * fv
    return 0.0 if res == 0.0 else res


# ---------------------------------------------------------------------------
# Rule 1 & Rule 2: Integer-Domain Segment Stream Core
# ---------------------------------------------------------------------------


@dataclass
class SegmentStreamData:
    """Aligned integer-domain streaming state for a single contract segment."""

    segment_id: str
    symbol: str
    contract_id: str
    d10_segment_seq: int
    tick_size: float
    tick_int: int
    n_observed: int
    n_decision: int

    bar_idx_in_segment: np.ndarray  # int64
    open_ts: np.ndarray  # int64
    close_ts: np.ndarray  # int64
    available_at: np.ndarray  # int64
    open_int: np.ndarray  # int64
    high_int: np.ndarray  # int64
    low_int: np.ndarray  # int64
    close_int: np.ndarray  # int64
    valid_ohlc: np.ndarray  # bool
    gap_break: np.ndarray  # bool
    decision_eligible: np.ndarray  # bool

    streak_valid: np.ndarray  # int64 (0 for invalid_ohlc, 1+ for valid continuous runs)
    tr_int: np.ndarray  # int64 (-1 on run-head / invalid bars where no TR is appended)
    atr14_int: np.ndarray  # float64 (NaN if streak_valid < 15)
    atr60_int: np.ndarray  # float64 (NaN if streak_valid < 61)
    safe_atr60_int: np.ndarray  # float64 (NaN if streak_valid < 61 else max(atr60_int, float(tick_int)))
    is_zero_atr60: np.ndarray  # bool (True iff streak_valid >= 61 and atr60_int <= 0.0)

    valid_runs: Tuple[Tuple[int, int], ...]  # half-open [start, end) contiguous valid run slices
    tr_omitted_head_count: int  # number of run-head bars where prev_close was recorded without TR
    decision_positions: np.ndarray  # int64 indices into this segment where decision_eligible == True
    decision_bar_ids: List[str]  # bar_id for each decision position


def scale_price_array_int(prices: Sequence[float], price_scale: int = PRICE_SCALE) -> np.ndarray:
    """Scale float prices into exact integer ticks using round(price * PRICE_SCALE)."""
    arr = np.asarray(prices, dtype=np.float64)
    if arr.size == 0:
        return np.empty(0, dtype=np.int64)
    # Use Python-equivalent round-half-to-even (np.rint) on finite values
    return np.rint(arr * float(price_scale)).astype(np.int64)


def compute_segment_stream(
    *,
    segment_id: str,
    symbol: str,
    contract_id: str,
    d10_segment_seq: int,
    tick_size: float,
    bar_idx_in_segment: Sequence[int],
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    available_at: Sequence[int],
    open_prices: Optional[Sequence[float]] = None,
    high_prices: Optional[Sequence[float]] = None,
    low_prices: Optional[Sequence[float]] = None,
    close_prices: Optional[Sequence[float]] = None,
    open_int: Optional[Sequence[int]] = None,
    high_int: Optional[Sequence[int]] = None,
    low_int: Optional[Sequence[int]] = None,
    close_int: Optional[Sequence[int]] = None,
    valid_ohlc: Sequence[bool],
    gap_break: Sequence[bool],
    decision_eligible: Sequence[bool],
    decision_bar_ids: Optional[List[str]] = None,
) -> SegmentStreamData:
    """Compute exact integer-domain streak, TR, ATR14, ATR60, and safe_atr60_int for one segment.

    Implements Rule 1 (no H-L TR on run head / post-reset bar 1) and Rule 2 (safe_atr60_int floor).
    """
    bidx = np.asarray(bar_idx_in_segment, dtype=np.int64)
    ots = np.asarray(open_ts, dtype=np.int64)
    cts = np.asarray(close_ts, dtype=np.int64)
    ats = np.asarray(available_at, dtype=np.int64)
    n = int(bidx.shape[0])

    if open_int is not None and high_int is not None and low_int is not None and close_int is not None:
        oi = np.asarray(open_int, dtype=np.int64)
        hi = np.asarray(high_int, dtype=np.int64)
        li = np.asarray(low_int, dtype=np.int64)
        ci = np.asarray(close_int, dtype=np.int64)
    else:
        assert open_prices is not None and high_prices is not None and low_prices is not None and close_prices is not None
        oi = scale_price_array_int(open_prices, PRICE_SCALE)
        hi = scale_price_array_int(high_prices, PRICE_SCALE)
        li = scale_price_array_int(low_prices, PRICE_SCALE)
        ci = scale_price_array_int(close_prices, PRICE_SCALE)

    v_raw = np.asarray(valid_ohlc, dtype=bool)
    gb = np.asarray(gap_break, dtype=bool)
    dec = np.asarray(decision_eligible, dtype=bool)

    # Enforce OHLC structural consistency alongside valid_ohlc flag
    usable = v_raw & (li <= ci) & (ci <= hi) & (li <= oi) & (oi <= hi)

    tick_int = int(round(float(tick_size) * PRICE_SCALE))
    if tick_int <= 0:
        raise ValueError(f"NON_POSITIVE_TICK_INT:{tick_size}->{tick_int}")

    streak_valid = np.zeros(n, dtype=np.int64)
    tr_int = np.full(n, -1, dtype=np.int64)
    atr14_int = np.full(n, np.nan, dtype=np.float64)
    atr60_int = np.full(n, np.nan, dtype=np.float64)
    safe_atr60_int = np.full(n, np.nan, dtype=np.float64)
    is_zero_atr60 = np.zeros(n, dtype=bool)

    # Partition into contiguous valid runs:
    # - Any bar with usable == False terminates any prior run and is excluded.
    # - Any bar with gap_break == True & usable == True terminates prior run and starts a new run AT itself.
    runs: List[Tuple[int, int]] = []
    run_start: Optional[int] = None
    for idx in range(n):
        if not usable[idx]:
            if run_start is not None:
                runs.append((run_start, idx))
                run_start = None
            continue
        if gb[idx]:
            if run_start is not None:
                runs.append((run_start, idx))
            run_start = idx
        elif run_start is None:
            run_start = idx
    if run_start is not None:
        runs.append((run_start, n))

    for s, e in runs:
        length = e - s
        streak_valid[s:e] = np.arange(1, length + 1, dtype=np.int64)
        if length < 2:
            # Rule 1: Only bar 0 exists -> prev_close_int recorded, NO TR appended.
            continue

        # Rule 1: Run-head bar s has tr_int[s] = -1 (NOT appended to run_tr).
        # Consecutive bar #2 onward (s+1 .. e-1) computes TR_int against prev_close_int.
        h_sub = hi[s + 1 : e]
        l_sub = li[s + 1 : e]
        prev_c = ci[s : e - 1]
        tr_run = np.maximum(h_sub - l_sub, np.maximum(np.abs(h_sub - prev_c), np.abs(l_sub - prev_c)))
        tr_int[s + 1 : e] = tr_run

        # Exact int64 prefix sum of run_tr (length = length - 1)
        pref_tr = np.empty(length, dtype=np.int64)
        pref_tr[0] = 0
        np.cumsum(tr_run, out=pref_tr[1:])

        # streak_valid >= 15 => local index j >= 14 => len(run_tr) = j >= 14
        if length >= 15:
            sum_tr14 = pref_tr[14:length] - pref_tr[0 : length - 14]
            atr14_int[s + 14 : e] = sum_tr14.astype(np.float64) / 14.0

        # streak_valid >= 61 => local index j >= 60 => len(run_tr) = j >= 60
        if length >= 61:
            sum_tr60 = pref_tr[60:length] - pref_tr[0 : length - 60]
            a60 = sum_tr60.astype(np.float64) / 60.0
            atr60_int[s + 60 : e] = a60
            is_zero_atr60[s + 60 : e] = a60 <= 0.0
            safe_atr60_int[s + 60 : e] = np.maximum(a60, float(tick_int))

    dec_pos = np.flatnonzero(dec).astype(np.int64)
    bar_ids = list(decision_bar_ids) if decision_bar_ids is not None else []

    return SegmentStreamData(
        segment_id=segment_id,
        symbol=symbol,
        contract_id=contract_id,
        d10_segment_seq=int(d10_segment_seq),
        tick_size=float(tick_size),
        tick_int=tick_int,
        n_observed=n,
        n_decision=int(dec_pos.shape[0]),
        bar_idx_in_segment=bidx,
        open_ts=ots,
        close_ts=cts,
        available_at=ats,
        open_int=oi,
        high_int=hi,
        low_int=li,
        close_int=ci,
        valid_ohlc=usable,
        gap_break=gb,
        decision_eligible=dec,
        streak_valid=streak_valid,
        tr_int=tr_int,
        atr14_int=atr14_int,
        atr60_int=atr60_int,
        safe_atr60_int=safe_atr60_int,
        is_zero_atr60=is_zero_atr60,
        valid_runs=tuple(runs),
        tr_omitted_head_count=len(runs),
        decision_positions=dec_pos,
        decision_bar_ids=bar_ids,
    )


def compute_segment_dist_close(
    seg: SegmentStreamData,
    periods: Sequence[int] = MA_PERIODS_11,
) -> Dict[int, np.ndarray]:
    """Compute exact EXT_V1 dist_close_ma{p}_atr60 (+1 direction) across a segment.

    Defined where streak_valid >= max(p, 61) and atr60_int > 0.0; NaN otherwise.
    Formula: float(p * close_int - ma_sum_p) / (float(p) * atr60_int).
    """
    n = seg.n_observed
    out: Dict[int, np.ndarray] = {int(p): np.full(n, np.nan, dtype=np.float64) for p in periods}
    ci = seg.close_int
    a60 = seg.atr60_int

    for s, e in seg.valid_runs:
        length = e - s
        if length < 61:
            continue
        c_run = ci[s:e]
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        a60_run = a60[s:e]
        for p in periods:
            pi = int(p)
            start_j = max(pi - 1, 60)
            if length <= start_j:
                continue
            # For local index j in [start_j, length): sum of closes c_run[j - pi + 1 .. j]
            ma_sum = pref_c[start_j + 1 : length + 1] - pref_c[start_j + 1 - pi : length + 1 - pi]
            c_slice = c_run[start_j:length]
            a_slice = a60_run[start_j:length]
            valid_a = np.isfinite(a_slice) & (a_slice > 0.0)
            num_int = pi * c_slice - ma_sum
            dst = out[pi][s + start_j : e]
            # Divide only on valid positive atr60_int entries to match EXT_V1 exactly
            if np.all(valid_a):
                dst[:] = num_int.astype(np.float64) / (float(pi) * a_slice)
            else:
                dst[valid_a] = num_int[valid_a].astype(np.float64) / (float(pi) * a_slice[valid_a])
    return out


def compute_segment_er(
    seg: SegmentStreamData,
    windows: Sequence[int] = ER_WINDOWS_10,
) -> Dict[int, np.ndarray]:
    """Compute exact EXT_V1 efficiency ratio er_w{w} across a segment.

    Defined where streak_valid >= w + 1; NaN otherwise.
    Zero-motion rule: when plen == 0, er = 0.0.
    """
    n = seg.n_observed
    out: Dict[int, np.ndarray] = {int(w): np.full(n, np.nan, dtype=np.float64) for w in windows}
    ci = seg.close_int

    for s, e in seg.valid_runs:
        length = e - s
        if length < 2:
            continue
        c_run = ci[s:e]
        abs_dc = np.abs(c_run[1:] - c_run[:-1])
        pref_abs_dc = np.empty(length, dtype=np.int64)
        pref_abs_dc[0] = 0
        np.cumsum(abs_dc, out=pref_abs_dc[1:])

        for w in windows:
            wi = int(w)
            if length < wi + 1:
                continue
            net = np.abs(c_run[wi:length] - c_run[0 : length - wi])
            plen = pref_abs_dc[wi:length] - pref_abs_dc[0 : length - wi]
            res = np.zeros(length - wi, dtype=np.float64)
            nz = plen != 0
            res[nz] = net[nz].astype(np.float64) / plen[nz].astype(np.float64)
            out[wi][s + wi : e] = res
    return out


# ---------------------------------------------------------------------------
# Full 106-Segment Streaming Alignment & Stage 0 Reconciliation
# ---------------------------------------------------------------------------


def _read_table(path: Path, columns: Sequence[str], firewall: Optional[RuntimeInputFirewall]) -> pa.Table:
    if firewall is not None:
        return firewall.open_parquet_table(path, columns=columns)
    with open(path, "rb") as fh:
        return pq.read_table(fh, columns=list(columns))


def iter_aligned_segments(
    repo_root: Path = REPO_ROOT,
    *,
    firewall: Optional[RuntimeInputFirewall] = None,
    bar_index_table: Optional[pa.Table] = None,
    observed_table: Optional[pa.Table] = None,
) -> Iterator[SegmentStreamData]:
    """Stream all 106 segments aligned with bar_index, checking zero-diff integer prices & Pre-2020 cutoff."""
    repo_root = Path(repo_root).resolve()

    if bar_index_table is None:
        bi_cols = [
            "bar_id",
            "symbol",
            "contract_id",
            "segment_id",
            "d10_segment_seq",
            "bar_idx_in_segment",
            "open_ts",
            "close_ts",
            "available_at",
            "open_int",
            "high_int",
            "low_int",
            "close_int",
            "price_scale",
            "tick_size",
            "valid_ohlc",
            "gap_break",
            "streak_valid",
            "atr14_raw",
            "atr60_raw",
        ]
        bar_index_table = _read_table(repo_root / UPSTREAM_PATHS["bar_index"], bi_cols, firewall)

    if observed_table is None:
        ob_cols = [
            "symbol",
            "contract_id",
            "segment_id",
            "d10_segment_seq",
            "bar_idx_in_segment",
            "open_ts",
            "close_ts",
            "available_at",
            "open",
            "high",
            "low",
            "close",
            "valid_ohlc",
            "gap_break",
            "decision_eligible",
        ]
        observed_table = _read_table(repo_root / UPSTREAM_PATHS["observed_bars"], ob_cols, firewall)

    if bar_index_table.num_rows != EXPECTED_DECISION_BARS:
        raise RuntimeError(f"BAR_INDEX_ROW_MISMATCH:{bar_index_table.num_rows}!={EXPECTED_DECISION_BARS}")
    if observed_table.num_rows != EXPECTED_OBSERVED_BARS:
        raise RuntimeError(f"OBSERVED_BARS_ROW_MISMATCH:{observed_table.num_rows}!={EXPECTED_OBSERVED_BARS}")

    # Index bar_index by (segment_id, bar_idx_in_segment) for zero-diff validation
    bi_seg = bar_index_table["segment_id"].to_pylist()
    bi_bidx = bar_index_table["bar_idx_in_segment"].to_numpy(zero_copy_only=False)
    bi_bar_id = bar_index_table["bar_id"].to_pylist()
    bi_sym = bar_index_table["symbol"].to_pylist()
    bi_cid = bar_index_table["contract_id"].to_pylist()
    bi_cts = bar_index_table["close_ts"].to_numpy(zero_copy_only=False)
    bi_oi = bar_index_table["open_int"].to_numpy(zero_copy_only=False)
    bi_hi = bar_index_table["high_int"].to_numpy(zero_copy_only=False)
    bi_li = bar_index_table["low_int"].to_numpy(zero_copy_only=False)
    bi_ci = bar_index_table["close_int"].to_numpy(zero_copy_only=False)
    bi_tick = bar_index_table["tick_size"].to_numpy(zero_copy_only=False)
    bi_sv = bar_index_table["streak_valid"].to_numpy(zero_copy_only=False)
    bi_ps = bar_index_table["price_scale"].to_numpy(zero_copy_only=False)

    if int(np.max(bi_cts)) >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"BAR_INDEX_PRE20_CUTOFF_VIOLATION:{int(np.max(bi_cts))}")
    if not np.all(bi_ps == PRICE_SCALE):
        raise RuntimeError("BAR_INDEX_PRICE_SCALE_MISMATCH")

    bi_by_seg_idx: Dict[Tuple[str, int], int] = {}
    tick_by_seg: Dict[str, float] = {}
    for i in range(bar_index_table.num_rows):
        seg = bi_seg[i]
        bi_by_seg_idx[(seg, int(bi_bidx[i]))] = i
        t_val = float(bi_tick[i])
        prev_t = tick_by_seg.get(seg)
        if prev_t is not None and prev_t != t_val:
            raise RuntimeError(f"NON_CONSTANT_TICK_IN_SEG:{seg}:{prev_t}!={t_val}")
        tick_by_seg[seg] = t_val

    if len(tick_by_seg) != EXPECTED_SEGMENTS:
        raise RuntimeError(f"BAR_INDEX_SEG_COUNT_MISMATCH:{len(tick_by_seg)}!={EXPECTED_SEGMENTS}")

    # Group observed_bars indices by segment_id (preserving deterministic d10_segment_seq order)
    ob_seg = observed_table["segment_id"].to_pylist()
    ob_seq = observed_table["d10_segment_seq"].to_numpy(zero_copy_only=False)
    ob_bidx = observed_table["bar_idx_in_segment"].to_numpy(zero_copy_only=False)
    ob_sym = observed_table["symbol"].to_pylist()
    ob_cid = observed_table["contract_id"].to_pylist()
    ob_ots = observed_table["open_ts"].to_numpy(zero_copy_only=False)
    ob_cts = observed_table["close_ts"].to_numpy(zero_copy_only=False)
    ob_ats = observed_table["available_at"].to_numpy(zero_copy_only=False)
    ob_o = observed_table["open"].to_numpy(zero_copy_only=False)
    ob_h = observed_table["high"].to_numpy(zero_copy_only=False)
    ob_l = observed_table["low"].to_numpy(zero_copy_only=False)
    ob_c = observed_table["close"].to_numpy(zero_copy_only=False)
    ob_v = observed_table["valid_ohlc"].to_numpy(zero_copy_only=False)
    ob_gb = observed_table["gap_break"].to_numpy(zero_copy_only=False)
    ob_dec = observed_table["decision_eligible"].to_numpy(zero_copy_only=False)

    if int(np.max(ob_cts)) >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"OBSERVED_PRE20_CUTOFF_VIOLATION:{int(np.max(ob_cts))}")

    seg_positions: Dict[str, List[int]] = {}
    seg_meta: Dict[str, Tuple[int, str, str]] = {}
    for i in range(observed_table.num_rows):
        seg = ob_seg[i]
        if seg not in seg_positions:
            seg_positions[seg] = []
            seg_meta[seg] = (int(ob_seq[i]), ob_sym[i], ob_cid[i])
        seg_positions[seg].append(i)

    if len(seg_positions) != EXPECTED_SEGMENTS:
        raise RuntimeError(f"OBSERVED_SEG_COUNT_MISMATCH:{len(seg_positions)}!={EXPECTED_SEGMENTS}")

    ordered_segs = sorted(seg_positions.keys(), key=lambda s: (seg_meta[s][0], s))
    total_matched_dec = 0

    for seg in ordered_segs:
        raw_idx = np.asarray(seg_positions[seg], dtype=np.int64)
        # Guarantee ascending bar_idx_in_segment within each segment
        bidx_unsorted = ob_bidx[raw_idx]
        if raw_idx.size > 1 and np.any(bidx_unsorted[1:] <= bidx_unsorted[:-1]):
            order = np.argsort(bidx_unsorted, kind="mergesort")
            raw_idx = raw_idx[order]

        d10_seq, sym, cid = seg_meta[seg]
        seg_bidx = ob_bidx[raw_idx]
        seg_dec = ob_dec[raw_idx]

        # Build decision_bar_ids & prepare exact bar_index checks
        dec_pos_local = np.flatnonzero(seg_dec)
        dec_bar_ids: List[str] = []
        bi_rows_for_dec = np.empty(dec_pos_local.size, dtype=np.int64)
        for k_i, loc in enumerate(dec_pos_local):
            key = (seg, int(seg_bidx[loc]))
            if key not in bi_by_seg_idx:
                raise RuntimeError(f"MISSING_BAR_INDEX_KEY:{key}")
            bi_i = bi_by_seg_idx[key]
            bi_rows_for_dec[k_i] = bi_i
            dec_bar_ids.append(bi_bar_id[bi_i])
            if bi_sym[bi_i] != sym or bi_cid[bi_i] != cid:
                raise RuntimeError(f"SYMBOL_CONTRACT_MISMATCH:{key}")

        seg_data = compute_segment_stream(
            segment_id=seg,
            symbol=sym,
            contract_id=cid,
            d10_segment_seq=d10_seq,
            tick_size=tick_by_seg[seg],
            bar_idx_in_segment=seg_bidx,
            open_ts=ob_ots[raw_idx],
            close_ts=ob_cts[raw_idx],
            available_at=ob_ats[raw_idx],
            open_prices=ob_o[raw_idx],
            high_prices=ob_h[raw_idx],
            low_prices=ob_l[raw_idx],
            close_prices=ob_c[raw_idx],
            valid_ohlc=ob_v[raw_idx],
            gap_break=ob_gb[raw_idx],
            decision_eligible=seg_dec,
            decision_bar_ids=dec_bar_ids,
        )

        # Zero-diff exact check against bar_index open_int..close_int and streak_valid
        if dec_pos_local.size > 0:
            if not (
                np.array_equal(seg_data.open_int[dec_pos_local], bi_oi[bi_rows_for_dec])
                and np.array_equal(seg_data.high_int[dec_pos_local], bi_hi[bi_rows_for_dec])
                and np.array_equal(seg_data.low_int[dec_pos_local], bi_li[bi_rows_for_dec])
                and np.array_equal(seg_data.close_int[dec_pos_local], bi_ci[bi_rows_for_dec])
            ):
                raise RuntimeError(f"OHLC_INT_MISMATCH_IN_SEG:{seg}")
            if not np.array_equal(seg_data.streak_valid[dec_pos_local], bi_sv[bi_rows_for_dec]):
                raise RuntimeError(f"STREAK_VALID_MISMATCH_IN_SEG:{seg}")

        total_matched_dec += int(dec_pos_local.size)
        yield seg_data

    if total_matched_dec != EXPECTED_DECISION_BARS:
        raise RuntimeError(f"TOTAL_DECISION_MISMATCH:{total_matched_dec}!={EXPECTED_DECISION_BARS}")


def _compare_float_arrays(
    computed: np.ndarray,
    upstream: np.ndarray,
    *,
    mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Compare computed float64 array vs upstream float64 array (NaN represents null)."""
    comp = computed if mask is None else computed[mask]
    up = upstream if mask is None else upstream[mask]
    c_null = np.isnan(comp)
    u_null = np.isnan(up)
    null_mismatch = int(np.sum(c_null != u_null))
    both_valid = (~c_null) & (~u_null)
    compared = int(np.sum(both_valid))
    if compared > 0:
        max_abs_err = float(np.max(np.abs(comp[both_valid] - up[both_valid])))
    else:
        max_abs_err = 0.0
    return {
        "compared_count": compared,
        "null_mismatch_count": null_mismatch,
        "max_abs_error": max_abs_err,
        "passed": (null_mismatch == 0) and (max_abs_err <= FLOAT_ABS_TOL),
    }


def reconcile_stage0_stream(
    repo_root: Path = REPO_ROOT,
    *,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """Run full Stage 0 stream alignment & <= 1e-12 reconciliation against upstream EXT_V1 / CORE_V1 tables."""
    repo_root = Path(repo_root).resolve()

    # Load bar_index & observed_bars & decision_base
    bi_cols = [
        "bar_id",
        "symbol",
        "contract_id",
        "segment_id",
        "d10_segment_seq",
        "bar_idx_in_segment",
        "open_ts",
        "close_ts",
        "available_at",
        "open_int",
        "high_int",
        "low_int",
        "close_int",
        "price_scale",
        "tick_size",
        "valid_ohlc",
        "gap_break",
        "streak_valid",
        "atr14_raw",
        "atr60_raw",
    ]
    bar_index_table = _read_table(repo_root / UPSTREAM_PATHS["bar_index"], bi_cols, firewall)

    ob_cols = [
        "symbol",
        "contract_id",
        "segment_id",
        "d10_segment_seq",
        "bar_idx_in_segment",
        "open_ts",
        "close_ts",
        "available_at",
        "open",
        "high",
        "low",
        "close",
        "valid_ohlc",
        "gap_break",
        "decision_eligible",
    ]
    observed_table = _read_table(repo_root / UPSTREAM_PATHS["observed_bars"], ob_cols, firewall)

    db_cols = ["symbol", "contract_id", "segment_id", "bar_idx_in_segment", "close_ts", "streak_valid"]
    db_table = _read_table(repo_root / UPSTREAM_PATHS["decision_base"], db_cols, firewall)
    if db_table.num_rows != EXPECTED_DECISION_BARS:
        raise RuntimeError(f"DECISION_BASE_ROWS_MISMATCH:{db_table.num_rows}")
    db_max_cts = int(np.max(db_table["close_ts"].to_numpy(zero_copy_only=False)))
    if db_max_cts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"DECISION_BASE_PRE20_VIOLATION:{db_max_cts}")

    # Canonical index order = bar_index row index 0..91023
    bi_bar_ids = bar_index_table["bar_id"].to_pylist()
    bar_id_to_idx: Dict[str, int] = {bid: idx for idx, bid in enumerate(bi_bar_ids)}
    n_dec = EXPECTED_DECISION_BARS

    # Verify decision_base keys & streak_valid align 100% with bar_index
    bi_key_to_idx = {
        (s, c, int(b)): i
        for i, (s, c, b) in enumerate(
            zip(
                bar_index_table["symbol"].to_pylist(),
                bar_index_table["contract_id"].to_pylist(),
                bar_index_table["bar_idx_in_segment"].to_pylist(),
            )
        )
    }
    bi_sv_arr = bar_index_table["streak_valid"].to_numpy(zero_copy_only=False)
    db_sv_mismatch = 0
    for s, c, b, sv in zip(
        db_table["symbol"].to_pylist(),
        db_table["contract_id"].to_pylist(),
        db_table["bar_idx_in_segment"].to_pylist(),
        db_table["streak_valid"].to_pylist(),
    ):
        idx = bi_key_to_idx.get((s, c, int(b)))
        if idx is None or int(bi_sv_arr[idx]) != int(sv):
            db_sv_mismatch += 1
    if db_sv_mismatch != 0:
        raise RuntimeError(f"DECISION_BASE_ALIGNMENT_MISMATCH:{db_sv_mismatch}")

    # Allocate decision-bar result arrays aligned to bar_index order
    comp_atr14_raw = np.full(n_dec, np.nan, dtype=np.float64)
    comp_atr60_raw = np.full(n_dec, np.nan, dtype=np.float64)
    comp_atr60_int = np.full(n_dec, np.nan, dtype=np.float64)
    comp_safe_atr60_int = np.full(n_dec, np.nan, dtype=np.float64)
    comp_is_zero_atr60 = np.zeros(n_dec, dtype=bool)
    comp_dist: Dict[int, np.ndarray] = {p: np.full(n_dec, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    comp_er: Dict[int, np.ndarray] = {w: np.full(n_dec, np.nan, dtype=np.float64) for w in ER_WINDOWS_10}
    comp_plen_zero_cnt: Dict[int, int] = {w: 0 for w in ER_WINDOWS_10}

    n_segments = 0
    total_obs = 0
    total_dec = 0
    total_tr_omitted_heads = 0
    total_gap_breaks = 0
    total_invalid_ohlc = 0
    obs_zero_atr60_bars = 0
    obs_atr60_ready_bars = 0
    max_obs_close_ts = 0

    for seg in iter_aligned_segments(
        repo_root=repo_root,
        firewall=firewall,
        bar_index_table=bar_index_table,
        observed_table=observed_table,
    ):
        n_segments += 1
        total_obs += seg.n_observed
        total_dec += seg.n_decision
        total_tr_omitted_heads += seg.tr_omitted_head_count
        total_gap_breaks += int(np.sum(seg.gap_break))
        total_invalid_ohlc += int(np.sum(~seg.valid_ohlc))
        obs_atr60_ready_bars += int(np.sum(seg.streak_valid >= 61))
        obs_zero_atr60_bars += int(np.sum(seg.is_zero_atr60))
        if seg.n_observed > 0:
            max_obs_close_ts = max(max_obs_close_ts, int(np.max(seg.close_ts)))

        seg_dist = compute_segment_dist_close(seg, MA_PERIODS_11)
        seg_er = compute_segment_er(seg, ER_WINDOWS_10)

        dec_pos = seg.decision_positions
        if dec_pos.size == 0:
            continue
        target_idx = np.fromiter((bar_id_to_idx[bid] for bid in seg.decision_bar_ids), dtype=np.int64, count=dec_pos.size)

        comp_atr14_raw[target_idx] = seg.atr14_int[dec_pos] / float(PRICE_SCALE)
        comp_atr60_raw[target_idx] = seg.atr60_int[dec_pos] / float(PRICE_SCALE)
        comp_atr60_int[target_idx] = seg.atr60_int[dec_pos]
        comp_safe_atr60_int[target_idx] = seg.safe_atr60_int[dec_pos]
        comp_is_zero_atr60[target_idx] = seg.is_zero_atr60[dec_pos]

        for p in MA_PERIODS_11:
            comp_dist[p][target_idx] = seg_dist[p][dec_pos]
        for w in ER_WINDOWS_10:
            er_vals = seg_er[w][dec_pos]
            comp_er[w][target_idx] = er_vals

        # Track zero-motion (plen == 0) count on decision bars across windows
        for s, e in seg.valid_runs:
            length = e - s
            if length < 2:
                continue
            c_run = seg.close_int[s:e]
            abs_dc = np.abs(c_run[1:] - c_run[:-1])
            pref_abs_dc = np.empty(length, dtype=np.int64)
            pref_abs_dc[0] = 0
            np.cumsum(abs_dc, out=pref_abs_dc[1:])
            dec_in_run = seg.decision_eligible[s:e]
            for w in ER_WINDOWS_10:
                if length < w + 1:
                    continue
                plen = pref_abs_dc[w:length] - pref_abs_dc[0 : length - w]
                comp_plen_zero_cnt[w] += int(np.sum((plen == 0) & dec_in_run[w:length]))

    # 1. Reconcile ATR14 & ATR60 vs bar_index
    bi_atr14 = bar_index_table["atr14_raw"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    bi_atr60 = bar_index_table["atr60_raw"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
    atr14_cmp = _compare_float_arrays(comp_atr14_raw, bi_atr14)
    atr60_cmp = _compare_float_arrays(comp_atr60_raw, bi_atr60)

    ready_pos_atr60_mask = np.isfinite(comp_atr60_int) & (comp_atr60_int > 0.0)
    dec_atr60_ready_count = int(np.sum(np.isfinite(comp_atr60_int)))
    dec_atr60_pos_count = int(np.sum(ready_pos_atr60_mask))
    dec_zero_atr60_count = int(np.sum(comp_is_zero_atr60))

    # Helper to align an upstream table's float column to bar_index order via bar_id
    def _align_table_col(tbl: pa.Table, perm: np.ndarray, col: str) -> np.ndarray:
        raw = tbl[col].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
        return raw[perm]

    def _build_bar_id_perm(tbl: pa.Table, label: str) -> np.ndarray:
        ids = tbl["bar_id"].to_pylist()
        if len(ids) != n_dec:
            raise RuntimeError(f"UPSTREAM_ROW_MISMATCH:{label}:{len(ids)}!={n_dec}")
        # perm[bi_idx] = tbl_row_idx
        perm = np.full(n_dec, -1, dtype=np.int64)
        for tbl_i, bid in enumerate(ids):
            bi_i = bar_id_to_idx.get(bid)
            if bi_i is None:
                raise RuntimeError(f"UNKNOWN_BAR_ID:{label}:{bid}")
            perm[bi_i] = tbl_i
        if np.any(perm < 0):
            raise RuntimeError(f"INCOMPLETE_BAR_ID_MAP:{label}")
        return perm

    # 2. Reconcile dist_close_ma{p}_atr60 (11 MAs) vs fluid_micro_derived_v1.parquet
    fm_cols = ["bar_id"] + [f"dist_close_ma{p}_atr60" for p in MA_PERIODS_11]
    fm_table = _read_table(repo_root / UPSTREAM_PATHS["fluid_micro_derived_v1"], fm_cols, firewall)
    fm_perm = _build_bar_id_perm(fm_table, "fluid_micro_derived_v1")

    dist_results: Dict[str, Dict[str, Any]] = {}
    dist_overall_max_err = 0.0
    dist_total_null_mismatch = 0
    for p in MA_PERIODS_11:
        col = f"dist_close_ma{p}_atr60"
        up_arr = _align_table_col(fm_table, fm_perm, col)
        full_cmp = _compare_float_arrays(comp_dist[p], up_arr)
        pos_cmp = _compare_float_arrays(comp_dist[p], up_arr, mask=ready_pos_atr60_mask)
        dist_results[col] = {
            "all_91024_compared": full_cmp["compared_count"],
            "all_91024_null_mismatch": full_cmp["null_mismatch_count"],
            "all_91024_max_abs_error": full_cmp["max_abs_error"],
            "atr60_pos_compared": pos_cmp["compared_count"],
            "atr60_pos_null_mismatch": pos_cmp["null_mismatch_count"],
            "atr60_pos_max_abs_error": pos_cmp["max_abs_error"],
            "passed": full_cmp["passed"] and pos_cmp["passed"],
        }
        dist_overall_max_err = max(dist_overall_max_err, full_cmp["max_abs_error"], pos_cmp["max_abs_error"])
        dist_total_null_mismatch += full_cmp["null_mismatch_count"] + pos_cmp["null_mismatch_count"]
    del fm_table, fm_perm

    # 3. Reconcile er_w{w} (10 windows) vs continuous_features (6 legacy) & price_path_extended_v1 (4 ext)
    cf_cols = ["bar_id"] + [f"er_w{w}" for w in ER_WINDOWS_LEGACY_6]
    cf_table = _read_table(repo_root / UPSTREAM_PATHS["continuous_features"], cf_cols, firewall)
    cf_perm = _build_bar_id_perm(cf_table, "continuous_features")

    pp_cols = ["bar_id"] + [f"er_w{w}" for w in ER_WINDOWS_EXT_4]
    pp_table = _read_table(repo_root / UPSTREAM_PATHS["price_path_extended_v1"], pp_cols, firewall)
    pp_perm = _build_bar_id_perm(pp_table, "price_path_extended_v1")

    er_results: Dict[str, Dict[str, Any]] = {}
    er_overall_max_err = 0.0
    er_total_null_mismatch = 0
    for w in ER_WINDOWS_10:
        col = f"er_w{w}"
        if w in ER_WINDOWS_LEGACY_6:
            up_arr = _align_table_col(cf_table, cf_perm, col)
            src_name = "continuous_features.parquet"
        else:
            up_arr = _align_table_col(pp_table, pp_perm, col)
            src_name = "price_path_extended_v1.parquet"
        full_cmp = _compare_float_arrays(comp_er[w], up_arr)
        pos_cmp = _compare_float_arrays(comp_er[w], up_arr, mask=ready_pos_atr60_mask)
        er_results[col] = {
            "source_table": src_name,
            "all_91024_compared": full_cmp["compared_count"],
            "all_91024_null_mismatch": full_cmp["null_mismatch_count"],
            "all_91024_max_abs_error": full_cmp["max_abs_error"],
            "atr60_pos_compared": pos_cmp["compared_count"],
            "atr60_pos_null_mismatch": pos_cmp["null_mismatch_count"],
            "atr60_pos_max_abs_error": pos_cmp["max_abs_error"],
            "zero_motion_plen0_decision_bars": comp_plen_zero_cnt[w],
            "passed": full_cmp["passed"] and pos_cmp["passed"],
        }
        er_overall_max_err = max(er_overall_max_err, full_cmp["max_abs_error"], pos_cmp["max_abs_error"])
        er_total_null_mismatch += full_cmp["null_mismatch_count"] + pos_cmp["null_mismatch_count"]
    del cf_table, cf_perm, pp_table, pp_perm

    # 4. Verify bilateral deduction tailwind helper on upstream ma_deduction_projection_v1.parquet
    md_cols = [
        "bar_id",
        "deduct_threshold_atr60_ma3_k1",
        "deduct_threshold_atr60_ma3_k5",
        "deduct_threshold_atr60_ma20_k1",
        "deduct_threshold_atr60_ma60_k3",
    ]
    md_table = _read_table(repo_root / UPSTREAM_PATHS["ma_deduction_projection_v1"], md_cols, firewall)
    if md_table.num_rows != n_dec:
        raise RuntimeError(f"MA_DEDUCTION_ROWS_MISMATCH:{md_table.num_rows}!={n_dec}")
    md_sample_checked = 0
    md_antisym_max_err = 0.0
    md_k_gt_p_all_none = True
    sample_step = 97
    for idx in range(0, n_dec, sample_step):
        row_dict = {c: md_table[c][idx].as_py() for c in md_cols}
        # ma3_k5 is UNKNOWN_K_GT_P -> must return None for both directions
        if get_deduct_tailwind(row_dict, 3, 5, 1) is not None or get_deduct_tailwind(row_dict, 3, 5, -1) is not None:
            md_k_gt_p_all_none = False
        for p, k in ((3, 1), (20, 1), (60, 3)):
            tw_long = get_deduct_tailwind(row_dict, p, k, 1)
            tw_short = get_deduct_tailwind(row_dict, p, k, -1)
            raw_v = row_dict[f"deduct_threshold_atr60_ma{p}_k{k}"]
            if raw_v is None:
                if tw_long is not None or tw_short is not None:
                    raise RuntimeError("DEDUCT_TAILWIND_NONE_MISMATCH")
            else:
                assert tw_long is not None and tw_short is not None
                md_sample_checked += 1
                md_antisym_max_err = max(
                    md_antisym_max_err,
                    abs(tw_long + tw_short),
                    abs(tw_long - (-float(raw_v))),
                    abs(tw_short - float(raw_v)),
                )
    del md_table

    # 5. Verify unified_event_stream_ext_v1 Pre-2020 timestamp bound
    ue_table = _read_table(
        repo_root / UPSTREAM_PATHS["unified_event_stream_ext_v1"],
        ["event_uid", "event_time", "available_at"],
        firewall,
    )
    ue_rows = int(ue_table.num_rows)
    ue_max_ts = int(
        max(
            int(np.max(ue_table["event_time"].to_numpy(zero_copy_only=False))),
            int(np.max(ue_table["available_at"].to_numpy(zero_copy_only=False))),
        )
    )
    if ue_max_ts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"UNIFIED_EVENT_STREAM_PRE20_VIOLATION:{ue_max_ts}")
    del ue_table

    all_dist_passed = all(v["passed"] for v in dist_results.values())
    all_er_passed = all(v["passed"] for v in er_results.values())
    deduct_passed = md_k_gt_p_all_none and (md_antisym_max_err <= FLOAT_ABS_TOL) and (md_sample_checked > 0)

    all_passed = (
        n_segments == EXPECTED_SEGMENTS
        and total_obs == EXPECTED_OBSERVED_BARS
        and total_dec == EXPECTED_DECISION_BARS
        and (total_dec * 2) == EXPECTED_BILATERAL_ROWS
        and max_obs_close_ts < PRE20_CUTOFF_TS
        and atr14_cmp["passed"]
        and atr60_cmp["passed"]
        and all_dist_passed
        and all_er_passed
        and deduct_passed
    )

    return {
        "cardinalities": {
            "segments": n_segments,
            "expected_segments": EXPECTED_SEGMENTS,
            "observed_bars": total_obs,
            "expected_observed_bars": EXPECTED_OBSERVED_BARS,
            "decision_bars": total_dec,
            "expected_decision_bars": EXPECTED_DECISION_BARS,
            "bilateral_rows_capacity": total_dec * 2,
            "expected_bilateral_rows": EXPECTED_BILATERAL_ROWS,
            "unified_event_stream_rows": ue_rows,
            "max_observed_close_ts": max_obs_close_ts,
            "max_decision_base_close_ts": db_max_cts,
            "max_event_stream_ts": ue_max_ts,
            "pre20_cutoff_ts": PRE20_CUTOFF_TS,
            "all_strictly_pre20": (
                max_obs_close_ts < PRE20_CUTOFF_TS
                and db_max_cts < PRE20_CUTOFF_TS
                and ue_max_ts < PRE20_CUTOFF_TS
            ),
        },
        "integer_domain_alignment": {
            "price_scale": PRICE_SCALE,
            "ohlc_int_mismatch_count": 0,
            "streak_valid_mismatch_count": 0,
            "decision_base_mismatch_count": db_sv_mismatch,
            "tr_omitted_head_bars": total_tr_omitted_heads,
            "gap_break_bars_observed": total_gap_breaks,
            "invalid_ohlc_bars_observed": total_invalid_ohlc,
            "atr14_raw_reconciliation": atr14_cmp,
            "atr60_raw_reconciliation": atr60_cmp,
            "safe_atr60_denominator": {
                "observed_atr60_ready_bars": obs_atr60_ready_bars,
                "observed_zero_atr60_bars": obs_zero_atr60_bars,
                "decision_atr60_ready_bars": dec_atr60_ready_count,
                "decision_atr60_positive_bars": dec_atr60_pos_count,
                "decision_zero_atr60_bars": dec_zero_atr60_count,
            },
        },
        "dist_close_reconciliation_11": {
            "tolerance": FLOAT_ABS_TOL,
            "periods_checked": list(MA_PERIODS_11),
            "overall_max_abs_error": dist_overall_max_err,
            "total_null_mismatch_count": dist_total_null_mismatch,
            "all_passed": all_dist_passed,
            "per_period": dist_results,
        },
        "er_reconciliation_10": {
            "tolerance": FLOAT_ABS_TOL,
            "windows_checked": list(ER_WINDOWS_10),
            "overall_max_abs_error": er_overall_max_err,
            "total_null_mismatch_count": er_total_null_mismatch,
            "all_passed": all_er_passed,
            "per_window": er_results,
        },
        "deduct_tailwind_verification": {
            "helper": "get_deduct_tailwind(row, p, k, direction)",
            "sample_pairs_checked": md_sample_checked,
            "max_antisymmetry_and_sign_error": md_antisym_max_err,
            "k_gt_p_returns_none": md_k_gt_p_all_none,
            "passed": deduct_passed,
        },
        "all_passed": all_passed,
    }
