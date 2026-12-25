"""Price-free clock-only left join for H32 / H32+4 coverage, expanding outer/inner folds,
greedy direction-agnostic t..t+32 non-overlapping subset, and sync_30d block distribution.

Pure Python 3.9+ stdlib. Strictly rejects any OHLC price or future-outcome column.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .binding import (
    D_CUTOFF_SHANGHAI_SEC,
    D_START_2016_SHANGHAI_SEC,
    OUTER_VAL_YEARS,
    PURGE_BUFFER_BARS,
    SYNC_30D_WINDOW_SEC,
    YEAR_START_SHANGHAI,
    H_HORIZON,
    H_PURGE_TOTAL,
)

FORBIDDEN_CLOCK_JOIN_COLUMNS = frozenset(
    {
        "open",
        "high",
        "low",
        "close",
        "o",
        "h",
        "l",
        "c",
        "volume",
        "open_interest",
        "close_oi",
        "y_primary",
        "net_advance",
        "net_advance_h32",
        "r_h32",
        "pnl",
        "mfe",
        "mae",
        "future_open",
        "future_high",
        "future_low",
        "future_close",
        "outcome",
        "label",
    }
)


class ClockJoinError(ValueError):
    """Raised on price-column leakage or clock/event integrity violations."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def assert_price_free_rows(rows: Iterable[Dict[str, Any]], label: str) -> None:
    for idx, row in enumerate(rows):
        for k in row.keys():
            if str(k).strip().lower() in FORBIDDEN_CLOCK_JOIN_COLUMNS:
                raise ClockJoinError("FORBIDDEN_PRICE_OR_OUTCOME_COLUMN", f"{label}[{idx}].{k}")


def compute_sync_30d_block_id(close_ts: int) -> int:
    ts = int(close_ts)
    if ts < D_START_2016_SHANGHAI_SEC or ts >= D_CUTOFF_SHANGHAI_SEC:
        raise ClockJoinError("CLOSE_TS_OUT_OF_D_RANGE", str(ts))
    return (ts - D_START_2016_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC


def build_clock_lookup(clock_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Index price-free clock rows by (segment_key, continuity_run_id) and (segment_key, bar)."""
    assert_price_free_rows(clock_rows, "clock_index")

    runs: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    seg_max_run: Dict[str, int] = {}
    seg_max_close: Dict[str, int] = {}
    sym_max_close: Dict[str, int] = {}

    for row in clock_rows:
        ct = int(row["close_ts"])
        if ct >= D_CUTOFF_SHANGHAI_SEC:
            raise ClockJoinError("POST_2023_CLOCK_ROW", f"{row.get('segment_key')}:{ct}")
        sk = str(row["segment_key"])
        rid = int(row["continuity_run_id"])
        runs[(sk, rid)].append(row)
        if sk not in seg_max_run or rid > seg_max_run[sk]:
            seg_max_run[sk] = rid
        if sk not in seg_max_close or ct > seg_max_close[sk]:
            seg_max_close[sk] = ct
        sym = str(row["symbol"])
        if sym not in sym_max_close or ct > sym_max_close[sym]:
            sym_max_close[sym] = ct

    run_close_ts: Dict[Tuple[str, int], List[int]] = {}
    bar_lookup: Dict[Tuple[str, int], Tuple[int, int, Dict[str, Any]]] = {}

    for key, rlist in runs.items():
        rlist.sort(key=lambda r: int(r["bar"]))
        cts: List[int] = []
        prev_ct = -1
        for pos, r in enumerate(rlist):
            ct = int(r["close_ts"])
            if ct <= prev_ct:
                raise ClockJoinError("NON_MONOTONIC_CLOCK_RUN", f"{key} pos={pos} ct={ct} prev={prev_ct}")
            prev_ct = ct
            cts.append(ct)
            bk = (key[0], int(r["bar"]))
            if bk in bar_lookup:
                raise ClockJoinError("DUPLICATE_CLOCK_BAR_KEY", str(bk))
            bar_lookup[bk] = (key[1], pos, r)
        run_close_ts[key] = cts

    # Identify segments reaching the end-of-2023 cutoff (last segment per symbol in 2023)
    end2023_segs = {
        sk for sk, mct in seg_max_close.items() if mct >= YEAR_START_SHANGHAI[2023] + 350 * 86400
    }

    # Per-symbol sorted unique active-main close timestamps (price-free clock only)
    # used to evaluate the 4-bar purge buffer strictly in (t_h32, bound_start) when an old
    # contract expired < 4 bars after t_h32 (BLOCKER-W23G0-01).
    active_ts_sets: Dict[str, set[int]] = defaultdict(set)
    for row in clock_rows:
        if bool(row["is_active_main"]):
            active_ts_sets[str(row["symbol"])].add(int(row["close_ts"]))
    active_close_ts_by_symbol: Dict[str, List[int]] = {
        sym: sorted(ts_set) for sym, ts_set in active_ts_sets.items()
    }

    return {
        "run_close_ts": run_close_ts,
        "bar_lookup": bar_lookup,
        "seg_max_run": seg_max_run,
        "end2023_segs": end2023_segs,
        "active_close_ts_by_symbol": active_close_ts_by_symbol,
    }


def _count_active_bars_strictly_between(sorted_cts: Sequence[int], t_after: int, t_before: int) -> int:
    """Return number of timestamps x in sorted_cts satisfying t_after < x < t_before."""
    if t_before <= t_after:
        return 0
    lo = bisect.bisect_right(sorted_cts, int(t_after))
    hi = bisect.bisect_left(sorted_cts, int(t_before))
    return max(0, hi - lo)


def evaluate_event_clock_coverage(
    ev: Dict[str, Any],
    clock_ctx: Dict[str, Any],
) -> Dict[str, Any]:
    """Left-join H32 and H32+4 (H36) continuous same-contract coverage strictly from clock_ctx."""
    sk = str(ev["segment_key"])
    bar_idx = int(ev["bar"])
    bk = (sk, bar_idx)
    bar_lookup = clock_ctx["bar_lookup"]
    if bk not in bar_lookup:
        raise ClockJoinError("EVENT_MISSING_FROM_CLOCK_INDEX", f"{sk}:{bar_idx}")

    rid, pos, crow = bar_lookup[bk]
    if int(crow["close_ts"]) != int(ev["available_at"]):
        raise ClockJoinError("CLOCK_TIMESTAMP_MISMATCH", f"{sk}:{bar_idx}")
    if not bool(crow["is_active_main"]):
        raise ClockJoinError("EVENT_ON_NON_ACTIVE_BAR", f"{sk}:{bar_idx}")

    has_atr60 = bool(crow["has_atr60"])
    if has_atr60 != bool(ev["availability_mask"]["atr60"]):
        raise ClockJoinError("ATR60_MASK_MISMATCH", f"{sk}:{bar_idx}")

    cts = clock_ctx["run_close_ts"][(sk, rid)]
    n_run = len(cts)
    rem_bars = (n_run - 1) - pos

    has_h32 = bool(pos + H_HORIZON < n_run and cts[pos + H_HORIZON] < D_CUTOFF_SHANGHAI_SEC)
    t_h32: Optional[int] = int(cts[pos + H_HORIZON]) if has_h32 else None

    has_h36 = bool(pos + H_PURGE_TOTAL < n_run and cts[pos + H_PURGE_TOTAL] < D_CUTOFF_SHANGHAI_SEC)
    t_h36: Optional[int] = int(cts[pos + H_PURGE_TOTAL]) if has_h36 else None

    h32_reject: Optional[str] = None
    if not has_h32:
        if rid < int(clock_ctx["seg_max_run"][sk]):
            h32_reject = "REJ_H32_DATA_GAP_BREAK"
        elif int(ev["year"]) == 2023 and sk in clock_ctx["end2023_segs"]:
            h32_reject = "REJ_H32_END_OF_2023_CUTOFF"
        else:
            h32_reject = "REJ_H32_SAME_CONTRACT_END_LT32"

    return {
        "event_id": str(ev["event_id"]),
        "symbol": str(ev["symbol"]),
        "contract": str(ev["contract"]),
        "segment_key": sk,
        "bar": bar_idx,
        "side": int(ev["side"]),
        "year": int(ev["year"]),
        "close_ts": int(ev["available_at"]),
        "family": str(ev["family"]),
        "stage": str(ev["stage"]),
        "event_type": str(ev["event_type"]),
        "has_atr60": has_atr60,
        "rem_bars_continuous": int(rem_bars),
        "has_h32": has_h32,
        "t_h32": t_h32,
        "has_h36": has_h36,
        "t_h36": t_h36,
        "h32_reject_reason": h32_reject,
        "sync_30d_block_id": compute_sync_30d_block_id(int(ev["available_at"])),
    }


def build_fold_mappings_for_events(
    events: Sequence[Dict[str, Any]],
    clock_rows: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Perform isolated clock-only left join and build fold x event_id mappings for all outer and inner folds.

    Returns:
        event_covs: 1-to-1 coverage record per event (price-free).
        fold_rows : fold x event_id records for expanding outer folds (v=2020..2023)
                    and walk-forward inner folds (u=2018..v-1).
    """
    assert_price_free_rows(events, "events")
    clock_ctx = build_clock_lookup(clock_rows)

    seen_ev_ids = set()
    event_covs: List[Dict[str, Any]] = []
    fold_rows: List[Dict[str, Any]] = []

    for ev in events:
        eid = str(ev["event_id"])
        if eid in seen_ev_ids:
            raise ClockJoinError("DUPLICATE_EVENT_ID", eid)
        seen_ev_ids.add(eid)

        cov = evaluate_event_clock_coverage(ev, clock_ctx)
        event_covs.append(cov)

        yr = cov["year"]
        has_a = cov["has_atr60"]
        has_h32 = cov["has_h32"]
        t_h32 = cov["t_h32"]
        has_h36 = cov["has_h36"]
        t_h36 = cov["t_h36"]
        h32_rej = cov["h32_reject_reason"]

        def _eval_split(fold_id: str, fold_kind: str, outer_v: int, split_year: int, role: str) -> Dict[str, Any]:
            bound_start = YEAR_START_SHANGHAI[split_year]
            bound_end = YEAR_START_SHANGHAI[split_year + 1]
            if role == "train":
                sym_active_cts = clock_ctx["active_close_ts_by_symbol"].get(cov["symbol"], ())
                if not has_a:
                    status = "REJ_NO_ATR60"
                    elig = False
                elif not has_h32:
                    status = str(h32_rej)
                    elig = False
                elif t_h32 is not None and t_h32 >= bound_start:
                    status = "REJ_FOLD_TRAIN_H32_CROSSES_VAL_START"
                    elig = False
                else:
                    # H32 matured strictly before bound_start. Check 4-bar purge buffer:
                    # - If same contract continues >= 4 bars after t_h32 (has_h36), require t_h36 < bound_start.
                    # - Otherwise (contract expired < 4 bars after t_h32), check strictly active same-symbol
                    #   clock bars in (t_h32, bound_start) >= PURGE_BUFFER_BARS (4) without treating H32+4 as
                    #   a new 36-bar prediction window (D1.2.1 §3 / BLOCKER-W23G0-01).
                    if has_h36:
                        buf_ok = bool(t_h36 is not None and t_h36 < bound_start)
                    else:
                        buf_bars = _count_active_bars_strictly_between(sym_active_cts, int(t_h32), bound_start)  # type: ignore[arg-type]
                        buf_ok = bool(buf_bars >= PURGE_BUFFER_BARS)
                    if not buf_ok:
                        status = "REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER"
                        elig = False
                    else:
                        status = "ELIGIBLE_FOLD"
                        elig = True
                return {
                    "fold_id": fold_id,
                    "fold_kind": fold_kind,
                    "outer_val_year": outer_v,
                    "split_val_year": split_year,
                    "role": "train",
                    "event_id": eid,
                    "event_type": cov["event_type"],
                    "family": cov["family"],
                    "symbol": cov["symbol"],
                    "side": cov["side"],
                    "year": yr,
                    "close_ts": cov["close_ts"],
                    "t_h32": t_h32,
                    "t_h36": t_h36,
                    "has_atr60": has_a,
                    "has_h32": has_h32,
                    "has_h36": has_h36,
                    "h32_within_split": bool(has_h32 and t_h32 is not None and t_h32 < bound_start),
                    "h36_within_split": bool(has_h36 and t_h36 is not None and t_h36 < bound_start),
                    "cross_year_censored_h32": bool(has_h32 and t_h32 is not None and t_h32 >= bound_start),
                    "eligible_fold": elig,
                    "status": status,
                }
            else:
                # Validation role (within year split_year)
                within_h32 = bool(has_h32 and t_h32 is not None and t_h32 < bound_end)
                within_h36 = bool(has_h36 and t_h36 is not None and t_h36 < bound_end)
                cross_yr_h32 = bool(has_h32 and t_h32 is not None and t_h32 >= bound_end)
                if not has_a:
                    status = "REJ_NO_ATR60"
                    elig = False
                elif not has_h32:
                    status = str(h32_rej)
                    elig = False
                elif not within_h32:
                    status = "REJ_FOLD_VAL_CROSS_YEAR_END_CENSORED_H32"
                    elig = False
                else:
                    status = "ELIGIBLE_FOLD"
                    elig = True
                return {
                    "fold_id": fold_id,
                    "fold_kind": fold_kind,
                    "outer_val_year": outer_v,
                    "split_val_year": split_year,
                    "role": "val",
                    "event_id": eid,
                    "event_type": cov["event_type"],
                    "family": cov["family"],
                    "symbol": cov["symbol"],
                    "side": cov["side"],
                    "year": yr,
                    "close_ts": cov["close_ts"],
                    "t_h32": t_h32,
                    "t_h36": t_h36,
                    "has_atr60": has_a,
                    "has_h32": has_h32,
                    "has_h36": has_h36,
                    "h32_within_split": within_h32,
                    "h36_within_split": within_h36,
                    "cross_year_censored_h32": cross_yr_h32,
                    "eligible_fold": elig,
                    "status": status,
                }

        # Outer folds v = 2020..2023
        for v in OUTER_VAL_YEARS:
            if yr < v:
                fold_rows.append(_eval_split(f"outer_{v}_train", "outer", v, v, "train"))
            elif yr == v:
                fold_rows.append(_eval_split(f"outer_{v}_val", "outer", v, v, "val"))

            # Inner walk-forward folds u = 2018 .. v-1
            for u in range(2018, v):
                if yr < u:
                    fold_rows.append(_eval_split(f"outer_{v}_inner_{u}_train", "inner", v, u, "train"))
                elif yr == u:
                    fold_rows.append(_eval_split(f"outer_{v}_inner_{u}_val", "inner", v, u, "val"))

    return event_covs, fold_rows


def compute_nonoverlap_t32(
    items: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Greedy chronological same-symbol direction-agnostic non-overlapping subset locking [t, t+32].

    Each item must have keys: symbol, close_ts, t_h32, side, event_id.
    An event at t locks the symbol through t_h32 (inclusive), so the next kept event satisfies close_ts > locked_t_h32.
    """
    by_sym: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        by_sym[str(it["symbol"])].append(it)

    kept_total = 0
    kept_by_symbol: Dict[str, int] = {}
    for sym in sorted(by_sym.keys()):
        lst = sorted(by_sym[sym], key=lambda x: (int(x["close_ts"]), int(x["side"]), str(x["event_id"])))
        locked_until = -1
        k_sym = 0
        for it in lst:
            ct = int(it["close_ts"])
            if ct > locked_until:
                t32 = it.get("t_h32")
                if t32 is None:
                    raise ClockJoinError("NONOVERLAP_MISSING_T_H32", str(it.get("event_id")))
                k_sym += 1
                locked_until = int(t32)
        kept_by_symbol[sym] = k_sym
        kept_total += k_sym

    return {
        "n_input_events": len(items),
        "n_nonoverlap_t32": kept_total,
        "by_symbol": kept_by_symbol,
    }


def compute_sync_30d_distribution(
    close_ts_list: Sequence[int],
    period_start_ts: int,
    period_end_ts: int,
) -> Dict[str, Any]:
    """Compute cross-symbol synchronous 30-day calendar block distribution over [period_start_ts, period_end_ts)."""
    start_blk = (int(period_start_ts) - D_START_2016_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC
    end_blk = (int(period_end_ts) - 1 - D_START_2016_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC
    all_blks = list(range(start_blk, end_blk + 1))

    counts: Dict[int, int] = {b: 0 for b in all_blks}
    for ct in close_ts_list:
        b = compute_sync_30d_block_id(int(ct))
        counts[b] = counts.get(b, 0) + 1

    vals = sorted(counts.values())
    n_blk = len(vals)
    occ = sum(1 for v in vals if v > 0)

    def _q(p: float) -> float:
        if n_blk == 0:
            return 0.0
        pos = p * (n_blk - 1)
        lo = int(pos)
        hi = min(n_blk - 1, lo + 1)
        w = pos - lo
        return float(vals[lo]) * (1.0 - w) + float(vals[hi]) * w

    return {
        "total_calendar_blocks": int(n_blk),
        "occupied_blocks": int(occ),
        "zero_blocks": int(n_blk - occ),
        "total_events": int(sum(vals)),
        "min_events_per_block": int(vals[0]) if vals else 0,
        "p25_events_per_block": float(_q(0.25)),
        "median_events_per_block": float(_q(0.50)),
        "p75_events_per_block": float(_q(0.75)),
        "max_events_per_block": int(vals[-1]) if vals else 0,
    }


def compute_symbol_x_30d_blocks(items: Sequence[Dict[str, Any]]) -> int:
    seen = set()
    for it in items:
        b = compute_sync_30d_block_id(int(it["close_ts"]))
        seen.add((str(it["symbol"]), b))
    return len(seen)
