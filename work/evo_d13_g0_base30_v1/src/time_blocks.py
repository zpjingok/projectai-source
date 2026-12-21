"""Unified cross-symbol dual-calendar synchronous time block engine (pure Python 3.9+ stdlib).

Implements Section 9.1 & 9.2:
- 5 window sizes (3, 5, 10, 20, 30) x 2 calendars (calendar_day, trading_day) + compat sync_30d (origin 1451606400).
- Cross-symbol unified time index (NEVER reset per symbol).
- Deterministic night-session trading-day attribution.
- Descriptive time concentration N_concentration = (sum n_b)^2 / sum(n_b^2), explicitly tagged
  DESCRIPTIVE_CONCENTRATION_ONLY and NOT_EFFECTIVE_INDEPENDENT_SAMPLE_SIZE.
"""

from __future__ import annotations

import bisect
import datetime as dt
import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_START_2016_SHANGHAI_SEC,
    FOLD_NAMES,
    SYNC_30D_ORIGIN_SHANGHAI_SEC,
    SYNC_30D_WINDOW_SEC,
    TIME_BLOCK_CALENDARS,
    TIME_BLOCK_WINDOWS,
)


def shanghai_date_and_hour(ts_shanghai: int) -> Tuple[str, int]:
    d = dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc)
    return d.strftime("%Y-%m-%d"), int(d.hour)


def map_bar_to_unified_trading_date(
    *,
    open_ts: int,
    close_ts: int,
    unified_trading_dates: Sequence[str],
) -> Tuple[str, int, str]:
    """Deterministically map a bar to its official exchange trading date & index.

    Rules (frozen in PROTOCOL.json):
    - Daytime bar (06:00 <= hour(open_ts) < 18:00): date(open_ts) (exact match in unified_trading_dates;
      if not found, smallest official date >= date(open_ts) or clamped to last with flag).
    - Evening night bar (hour(open_ts) >= 18:00): smallest official date strictly > date(open_ts)
      (because China futures night session at 21:00 belongs to the next trading day; clamped to last
      <=2023-12-31 date if none exists).
    - Post-midnight night bar (00:00 <= hour(open_ts) < 06:00): smallest official date >= date(open_ts)
      (e.g., Saturday 00:30 maps to Monday's official trading date; Wednesday 00:30 maps to Wednesday).
    """
    if not unified_trading_dates:
        raise ValueError("EMPTY_UNIFIED_TRADING_DATES")
    open_d, open_h = shanghai_date_and_hour(open_ts)
    if open_h >= 18:
        idx = bisect.bisect_right(unified_trading_dates, open_d)
        if idx < len(unified_trading_dates):
            return unified_trading_dates[idx], idx, "NIGHT_EVENING_NEXT_TD"
        return unified_trading_dates[-1], len(unified_trading_dates) - 1, "NIGHT_EVENING_CLAMPED_LAST_TD"
    if open_h < 6:
        idx = bisect.bisect_left(unified_trading_dates, open_d)
        if idx < len(unified_trading_dates):
            return unified_trading_dates[idx], idx, "NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD"
        return unified_trading_dates[-1], len(unified_trading_dates) - 1, "NIGHT_POST_MIDNIGHT_CLAMPED_LAST_TD"
    idx = bisect.bisect_left(unified_trading_dates, open_d)
    if idx < len(unified_trading_dates) and unified_trading_dates[idx] == open_d:
        return open_d, idx, "DAYTIME_EXACT_TD"
    if idx < len(unified_trading_dates):
        return unified_trading_dates[idx], idx, "DAYTIME_NEXT_TD_FALLBACK"
    return unified_trading_dates[-1], len(unified_trading_dates) - 1, "DAYTIME_CLAMPED_LAST_TD"


def compute_bar_time_block_ids(
    *,
    open_ts: int,
    close_ts: int,
    unified_trading_dates: Sequence[str],
) -> Dict[str, Any]:
    """Compute unified calendar_day and trading_day block IDs across all 5 window sizes + sync_30d compat."""
    ct = int(close_ts)
    if ct < D_START_2016_SHANGHAI_SEC or ct >= D_CUTOFF_SHANGHAI_SEC:
        raise ValueError(f"CLOSE_TS_OUT_OF_DECISION_RANGE:{ct}")

    cal_day_idx = (ct - D_START_2016_SHANGHAI_SEC) // 86400
    sync_30d_compat = (ct - SYNC_30D_ORIGIN_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC
    td_date, td_idx, td_rule = map_bar_to_unified_trading_date(
        open_ts=open_ts, close_ts=ct, unified_trading_dates=unified_trading_dates
    )

    out: Dict[str, Any] = {
        "cal_day_idx": int(cal_day_idx),
        "trading_date": td_date,
        "trading_day_idx": int(td_idx),
        "trading_day_rule": td_rule,
        "sync_30d_compat": int(sync_30d_compat),
    }
    for w in TIME_BLOCK_WINDOWS:
        out[f"cal_{w}d"] = int(cal_day_idx // w)
        out[f"td_{w}d"] = int(td_idx // w)
    return out


def compute_descriptive_concentration(counts: Sequence[int]) -> Optional[float]:
    """N_concentration = (sum n_b)^2 / sum(n_b^2). Strictly DESCRIPTIVE_CONCENTRATION_ONLY."""
    pos = [int(c) for c in counts if int(c) > 0]
    if not pos:
        return None
    s1 = sum(pos)
    s2 = sum(c * c for c in pos)
    if s2 <= 0:
        return None
    return float(s1 * s1) / float(s2)


def _quantiles_int(vals: Sequence[int]) -> Dict[str, Any]:
    if not vals:
        return {"count": 0, "min": None, "p10": None, "p25": None, "p50": None, "p75": None, "p90": None, "max": None, "mean": None}
    sv = sorted(int(x) for x in vals)
    n = len(sv)

    def _q(p: float) -> float:
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = min(n - 1, lo + 1)
        w = pos - lo
        return float(sv[lo]) * (1.0 - w) + float(sv[hi]) * w

    return {
        "count": n,
        "min": sv[0],
        "p10": round(_q(0.10), 6),
        "p25": round(_q(0.25), 6),
        "p50": round(_q(0.50), 6),
        "p75": round(_q(0.75), 6),
        "p90": round(_q(0.90), 6),
        "max": sv[-1],
        "mean": round(float(sum(sv)) / float(n), 6),
    }


def _empty_gap_run_stats(non_empty_block_ids: Sequence[int], span_min: int, span_max: int) -> Dict[str, Any]:
    """Compute consecutive empty-block gap lengths (P50 / P90 / Max) within [span_min, span_max]."""
    if span_max < span_min:
        return {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
    present = set(int(b) for b in non_empty_block_ids)
    runs: List[int] = []
    cur = 0
    for bid in range(span_min, span_max + 1):
        if bid not in present:
            cur += 1
        else:
            if cur > 0:
                runs.append(cur)
                cur = 0
    if cur > 0:
        runs.append(cur)
    if not runs:
        return {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
    q = _quantiles_int(runs)
    return {"empty_gap_count": len(runs), "p50": q["p50"], "p90": q["p90"], "max": q["max"]}


def summarize_time_block_scheme(
    *,
    scheme_key: str,
    calendar_kind: str,
    window_days: int,
    total_span_days: int,
    bar_records: Sequence[Dict[str, Any]],
    block_field: str,
) -> Dict[str, Any]:
    """Compute full pool, per-fold, per-symbol, and symbol x block statistics for one sync block scheme.

    Each item in bar_records must contain:
      symbol, fold, block_field (int), all_11_ready (bool), me_bg_dormant (str),
      me_local_quiet (str), me_limit_lock (str).
    """
    # Global span block range [0 .. n_total_blocks - 1]
    n_total_global = (int(total_span_days) + int(window_days) - 1) // int(window_days) if total_span_days > 0 else 0
    has_incomplete_tail = (int(total_span_days) % int(window_days)) != 0 if total_span_days > 0 else False
    tail_block_id = (n_total_global - 1) if has_incomplete_tail else -1

    # Global tracking of which folds each block touches (to detect straddling blocks!)
    folds_per_block: Dict[int, set[str]] = defaultdict(set)
    for r in bar_records:
        folds_per_block[int(r[block_field])].add(str(r["fold"]))

    def _summarize_subset(rows: Sequence[Dict[str, Any]], scope_kind: str, scope_span_total: Optional[int]) -> Dict[str, Any]:
        blk_counts: Dict[int, int] = defaultdict(int)
        blk_syms: Dict[int, set[str]] = defaultdict(set)
        blk_all11: Dict[int, int] = defaultdict(int)
        blk_dorm: Dict[int, int] = defaultdict(int)
        blk_quiet: Dict[int, int] = defaultdict(int)
        blk_lock: Dict[int, int] = defaultdict(int)
        blk_me_unk: Dict[int, int] = defaultdict(int)

        for r in rows:
            bid = int(r[block_field])
            blk_counts[bid] += 1
            blk_syms[bid].add(str(r["symbol"]))
            if r.get("all_11_ready"):
                blk_all11[bid] += 1
            if r.get("me_bg_dormant") == "TRUE":
                blk_dorm[bid] += 1
            if r.get("me_local_quiet") == "TRUE":
                blk_quiet[bid] += 1
            if r.get("me_limit_lock") in ("CONFIRMED", "SUSPECTED"):
                blk_lock[bid] += 1
            if r.get("me_bg_dormant") == "UNKNOWN" or r.get("me_local_quiet") == "UNKNOWN":
                blk_me_unk[bid] += 1

        non_empty_ids = sorted(blk_counts.keys())
        g_clusters = len(non_empty_ids)
        nominal_df = max(0, g_clusters - 1)
        sizes = [blk_counts[b] for b in non_empty_ids]
        sym_cov = [len(blk_syms[b]) for b in non_empty_ids]

        if scope_span_total is not None:
            total_blks = int(scope_span_total)
            span_lo = 0
            span_hi = total_blks - 1
        elif non_empty_ids:
            span_lo = non_empty_ids[0]
            span_hi = non_empty_ids[-1]
            total_blks = span_hi - span_lo + 1
        else:
            span_lo, span_hi, total_blks = 0, -1, 0

        empty_blks = max(0, total_blks - g_clusters)
        incomplete_tail_cnt = 1 if (tail_block_id >= 0 and span_lo <= tail_block_id <= span_hi) else 0
        straddling = sum(1 for b in non_empty_ids if len(folds_per_block[b]) > 1)
        strict_interior = g_clusters - straddling
        n_conc = compute_descriptive_concentration(sizes)

        total_bars = sum(sizes)
        return {
            "bars_total": total_bars,
            "total_blocks_in_span": total_blks,
            "non_empty_blocks_G": g_clusters,
            "nominal_df_G_minus_1": nominal_df,
            "strict_interior_blocks": strict_interior,
            "straddling_blocks": straddling,
            "empty_blocks": empty_blks,
            "incomplete_tail_blocks": incomplete_tail_cnt,
            "block_size_quantiles": _quantiles_int(sizes),
            "common_symbols_per_block_quantiles": _quantiles_int(sym_cov),
            "blocks_with_all_10_symbols": sum(1 for c in sym_cov if c == 10),
            "empty_block_gap_runs": _empty_gap_run_stats(non_empty_ids, span_lo, span_hi),
            "descriptive_concentration": {
                "N_concentration": round(n_conc, 6) if n_conc is not None else None,
                "tag": CONCENTRATION_TAG,
                "disclaimer": CONCENTRATION_DISCLAIMER,
            },
            "block_quality_rates": {
                "all_11_ma_ready_bars": sum(blk_all11.values()),
                "me_bg_dormant_bars": sum(blk_dorm.values()),
                "me_local_quiet_bars": sum(blk_quiet.values()),
                "me_limit_lock_suspect_or_conf_bars": sum(blk_lock.values()),
                "me_any_unknown_bars": sum(blk_me_unk.values()),
            },
        }

    overall_stat = _summarize_subset(bar_records, "overall", n_total_global)

    by_fold: Dict[str, Any] = {}
    for f in FOLD_NAMES:
        f_rows = [r for r in bar_records if r["fold"] == f]
        by_fold[f] = _summarize_subset(f_rows, f, None)

    by_symbol: Dict[str, Any] = {}
    sym_x_blk_total = 0
    for sym in D10_SYMBOLS:
        s_rows = [r for r in bar_records if r["symbol"] == sym]
        st = _summarize_subset(s_rows, sym, n_total_global)
        by_symbol[sym] = st
        sym_x_blk_total += int(st["non_empty_blocks_G"])

    return {
        "scheme_key": scheme_key,
        "calendar_kind": calendar_kind,
        "window_days": int(window_days),
        "total_span_days": int(total_span_days),
        "unified_origin_not_per_symbol_reset": True,
        "overall": overall_stat,
        "by_fold": by_fold,
        "by_symbol": by_symbol,
        "symbol_x_block_non_empty_sum_diagnostic_only": {
            "sum_across_10_symbols": sym_x_blk_total,
            "warning": "DIAGNOSTIC_ONLY_DO_NOT_USE_AS_CROSS_SYMBOL_CLUSTER_DF",
        },
    }
