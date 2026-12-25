"""Pure-stdlib unified time-block cluster statistics & market-wide trading-day gap audit (§9.2, §9.3).

Matches BASE30 unified origin (1451606400) and night-session trading-day attribution identically.
"""

from __future__ import annotations

import bisect
import datetime as dt
import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    BASE30_UNIFIED_TRADING_DATES,
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D_START_2016_SHANGHAI_SEC,
    FOLD_NAMES,
    OUTER_FOLDS,
    SYNC_30D_ORIGIN_SHANGHAI_SEC,
    SYNC_30D_WINDOW_SEC,
    TIME_BLOCK_SCHEMES,
    TIME_BLOCK_WINDOWS,
)


def shanghai_date_and_hour(ts_shanghai: int) -> Tuple[str, int]:
    d = dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc)
    return d.strftime("%Y-%m-%d"), int(d.hour)


def map_bar_to_unified_trading_date(
    *,
    open_ts: int,
    unified_trading_dates: Sequence[str],
) -> Tuple[str, int]:
    """Exact BASE30 night-session unified trading-date attribution."""
    open_d, open_h = shanghai_date_and_hour(open_ts)
    if open_h >= 18:
        idx = bisect.bisect_right(unified_trading_dates, open_d)
        if idx < len(unified_trading_dates):
            return unified_trading_dates[idx], idx
        return unified_trading_dates[-1], len(unified_trading_dates) - 1
    if open_h < 6:
        idx = bisect.bisect_left(unified_trading_dates, open_d)
        if idx < len(unified_trading_dates):
            return unified_trading_dates[idx], idx
        return unified_trading_dates[-1], len(unified_trading_dates) - 1
    idx = bisect.bisect_left(unified_trading_dates, open_d)
    if idx < len(unified_trading_dates):
        return unified_trading_dates[idx], idx
    return unified_trading_dates[-1], len(unified_trading_dates) - 1


def compute_unified_blocks_for_ts(
    *,
    open_ts: int,
    close_ts: int,
    unified_trading_dates: Sequence[str],
) -> Dict[str, Any]:
    ct = int(close_ts)
    cal_day_idx = (ct - D_START_2016_SHANGHAI_SEC) // 86400
    sync_30d_compat = (ct - SYNC_30D_ORIGIN_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC
    td_date, td_idx = map_bar_to_unified_trading_date(
        open_ts=int(open_ts), unified_trading_dates=unified_trading_dates
    )
    out: Dict[str, Any] = {
        "cal_day_idx": int(cal_day_idx),
        "trading_date": td_date,
        "trading_day_idx": int(td_idx),
        "sync_30d_compat": int(sync_30d_compat),
    }
    for w in TIME_BLOCK_WINDOWS:
        out[f"cal_{w}d"] = int(cal_day_idx // w)
        out[f"td_{w}d"] = int(td_idx // w)
    return out


def compute_descriptive_concentration(counts: Sequence[int]) -> Optional[float]:
    pos = [int(c) for c in counts if int(c) > 0]
    if not pos:
        return None
    s1 = sum(pos)
    s2 = sum(c * c for c in pos)
    if s2 <= 0:
        return None
    return float(s1 * s1) / float(s2)


def _summarize_cluster_key_counts(key_counts: Dict[Any, int]) -> Dict[str, Any]:
    g = len(key_counts)
    df = max(0, g - 1)
    total = sum(key_counts.values())
    sizes = sorted(key_counts.values())
    max_share = (float(sizes[-1]) / float(total)) if (total > 0 and sizes) else 0.0
    n_conc = compute_descriptive_concentration(sizes)
    return {
        "events_total": int(total),
        "non_empty_clusters_G": int(g),
        "nominal_df_G_minus_1": int(df),
        "max_cluster_size": int(sizes[-1]) if sizes else 0,
        "max_cluster_weight_share": round(max_share, 8),
        "descriptive_concentration": {
            "N_concentration": round(n_conc, 6) if n_conc is not None else None,
            "tag": CONCENTRATION_TAG,
            "disclaimer": CONCENTRATION_DISCLAIMER,
        },
    }


def summarize_pool_clusters(
    cluster_rows: Sequence[Dict[str, Any]],
    *,
    anchor_prefix: str,  # "wave" (primary) or "obs" (sensitivity)
) -> Dict[str, Any]:
    """Compute causal_wave, symbol x block, and sync_block stats across all 11 schemes and scopes."""
    scopes = ("overall", "outer_4y") + FOLD_NAMES

    def _filter_scope(sc: str) -> List[Dict[str, Any]]:
        if sc == "overall":
            return list(cluster_rows)
        if sc == "outer_4y":
            return [r for r in cluster_rows if r["fold"] in OUTER_FOLDS]
        return [r for r in cluster_rows if r["fold"] == sc]

    # Causal wave clusters
    wave_by_scope: Dict[str, Any] = {}
    for sc in scopes:
        sub = _filter_scope(sc)
        wcnt: Dict[str, int] = defaultdict(int)
        for r in sub:
            wcnt[str(r["causal_wave_key"])] += 1
        wave_by_scope[sc] = _summarize_cluster_key_counts(wcnt)

    # All 11 sync schemes (both sync_block and symbol x block, plus cross-block macro waves)
    schemes_out: Dict[str, Any] = {}
    for scheme_key, cal_kind, win_days, col_suffix in TIME_BLOCK_SCHEMES:
        blk_col = f"{anchor_prefix}_{col_suffix}"
        obs_blk_col = f"obs_{col_suffix}"
        by_scope: Dict[str, Any] = {}
        for sc in scopes:
            sub = _filter_scope(sc)
            sync_cnt: Dict[int, int] = defaultdict(int)
            sym_blk_cnt: Dict[Tuple[str, int], int] = defaultdict(int)
            wave_obs_blocks: Dict[str, set] = defaultdict(set)
            for r in sub:
                bid = int(r[blk_col])
                sync_cnt[bid] += 1
                sym_blk_cnt[(str(r["symbol"]), bid)] += 1
                wave_obs_blocks[str(r["causal_wave_key"])].add(int(r[obs_blk_col]))
            cross_block_waves = sum(1 for bs in wave_obs_blocks.values() if len(bs) > 1)
            by_scope[sc] = {
                "sync_block": _summarize_cluster_key_counts(sync_cnt),
                "symbol_x_block": _summarize_cluster_key_counts(sym_blk_cnt),
                "unique_macro_waves": len(wave_obs_blocks),
                "cross_block_macro_waves": int(cross_block_waves),
            }
        schemes_out[scheme_key] = {
            "scheme_key": scheme_key,
            "calendar_kind": cal_kind,
            "window_days": int(win_days),
            "anchor_mode": anchor_prefix,
            "by_scope": by_scope,
        }

    return {
        "anchor_mode": anchor_prefix,
        "causal_wave_by_scope": wave_by_scope,
        "schemes": schemes_out,
    }


def compute_market_empty_trading_day_gap(
    active_td_indices: Sequence[int],
    *,
    total_trading_days: int = BASE30_UNIFIED_TRADING_DATES,
) -> Dict[str, Any]:
    """Compute longest consecutive market-wide no-opportunity gap across unified trading days [0..N-1]."""
    present = set(int(x) for x in active_td_indices)
    runs: List[int] = []
    cur = 0
    for d in range(total_trading_days):
        if d not in present:
            cur += 1
        else:
            if cur > 0:
                runs.append(cur)
                cur = 0
    if cur > 0:
        runs.append(cur)
    max_gap = max(runs) if runs else 0
    sv = sorted(runs)
    p50 = float(sv[len(sv) // 2]) if sv else 0.0
    p90 = float(sv[min(len(sv) - 1, int(math.floor(0.90 * (len(sv) - 1))))]) if sv else 0.0
    return {
        "total_unified_trading_days": int(total_trading_days),
        "days_with_at_least_one_event": len(present),
        "empty_days_total": int(total_trading_days - len(present)),
        "empty_gap_run_count": len(runs),
        "longest_empty_gap_trading_days": int(max_gap),
        "empty_gap_p50_trading_days": p50,
        "empty_gap_p90_trading_days": p90,
    }
