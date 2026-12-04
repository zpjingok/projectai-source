"""Read-Only Forward Ledger Four-Quadrant X-Ray Diagnostics (v5.2 Patch-6).

Hard Safety Locks:
1. Strictly READ-ONLY: never modifies any ledger, strategy config, or model parameter.
2. Physical Val_Pre2025 Isolation Lock: explicitly filters `is_forward == True` AND
   `signal_time >= max(DESIGN_2025_START_TS, strategy_freeze_ts)`. All non-forward / pre-2025
   backfilled entries (such as the 755 historical backfill records inside incubator JSONs)
   are hard-blocked and counted in `blocked_non_forward_count`.
3. Dual-Scale Four-Quadrant Diagnostics (Patch-6):
   - Unified slow-vol scale (`sigma_60`): fair horizontal comparison of entry quality across
     all shadow + incubator tracks regardless of stop width.
   - Native track initial-risk scale (`R0`): vertical audit of exit capture efficiency.
4. Paired Same-Path Exit Replay (Codex): compares realized forward R against frozen simple
   exits replayed on the EXACT same entry fills and market path before claiming "bad exit".
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

from .data_guard import (
    DESIGN_2025_START_TS,
    OHLCVSeries,
    normalize_code,
)
from .exit_learner import FrozenEntry, evaluate_fixed_exit_menu
from .features import ROBUST_VOL_WINDOW

EPS = 1e-12


@dataclass(frozen=True)
class ForwardTradeInput:
    trade_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    direction: int             # +1 long, -1 short
    signal_ts: int             # bar open/signal timestamp
    entry_price: float
    initial_stop: float
    realized_r: float
    is_forward: bool
    status: str                # 'closed' | 'open'


@dataclass
class ForwardTradeXRay:
    trade_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    direction: int
    realized_r: float
    # Unified slow-vol scale (sigma_60) -> cross-track fair entry comparison
    mfe_5_sig60: float
    mae_3_sig60: float
    pre_mae_5_sig60: float
    mfe_12_sig60: float
    mae_12_sig60: float
    # Native track R0 scale -> exit capture efficiency
    mfe_12_r0: float
    mae_12_r0: float
    capture_eff_r0: float
    quadrant: str  # 'Q1_good_entry_bad_exit' | 'Q2_adverse_entry' | 'Q3_dead_water' | 'Q4_healthy_capture' | 'Q0_mixed'


def filter_strict_forward_records(
    records: Sequence[ForwardTradeInput],
    *,
    min_freeze_ts: int = DESIGN_2025_START_TS,
) -> tuple[list[ForwardTradeInput], dict[str, int]]:
    """Hard physical lock removing non-forward, pre-2025, pre-freeze, and unclosed trades."""
    kept: list[ForwardTradeInput] = []
    stats = {
        "total_seen": len(records),
        "blocked_non_forward": 0,
        "blocked_pre_2025_or_pre_freeze": 0,
        "skipped_not_closed": 0,
        "kept_closed_forward": 0,
    }
    floor_ts = max(int(DESIGN_2025_START_TS), int(min_freeze_ts))
    for r in records:
        if not r.is_forward:
            stats["blocked_non_forward"] += 1
            if r.signal_ts < DESIGN_2025_START_TS:
                stats["blocked_pre_2025_or_pre_freeze"] += 1
            continue
        if int(r.signal_ts) < floor_ts:
            stats["blocked_pre_2025_or_pre_freeze"] += 1
            continue
        if r.status.lower() != "closed":
            stats["skipped_not_closed"] += 1
            continue
        kept.append(r)
    stats["kept_closed_forward"] = len(kept)
    return kept, stats


def parse_incubator_json_guarded(
    json_path: Path,
    *,
    min_freeze_ts: int = DESIGN_2025_START_TS,
) -> tuple[list[ForwardTradeInput], dict[str, int]]:
    """Parse one incubator state JSON with hard physical forward-only filter."""
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    strat_id = str(raw.get("strategy_id", json_path.stem))
    parsed: list[ForwardTradeInput] = []
    for sig in raw.get("signals", []):
        if sig.get("signal_kind") != "entry":
            continue
        entry = sig.get("entry") or {}
        res = sig.get("result") or sig.get("model") or {}
        if "price" not in entry or "stop0" not in entry:
            continue
        dir_str = str(sig.get("direction", "")).lower()
        d = 1 if dir_str == "long" else (-1 if dir_str == "short" else 0)
        if d == 0:
            continue
        r_val = res.get("R")
        if r_val is None:
            r_val = 0.0
        parsed.append(
            ForwardTradeInput(
                trade_id=str(sig.get("id", "")),
                strategy_id=strat_id,
                symbol=str(sig.get("symbol", "")),
                timeframe=str(sig.get("micro_tf", "")),
                direction=d,
                signal_ts=int(sig.get("signal_time", 0)),
                entry_price=float(entry["price"]),
                initial_stop=float(entry["stop0"]),
                realized_r=float(r_val),
                is_forward=bool(sig.get("is_forward", False)),
                status=str(res.get("status", "open")),
            )
        )
    return filter_strict_forward_records(parsed, min_freeze_ts=min_freeze_ts)


def classify_four_quadrant(
    mfe_5_sig60: float,
    pre_mae_5_sig60: float,
    mae_3_sig60: float,
    mfe_3_sig60: float,
    mfe_12_sig60: float,
    mae_12_sig60: float,
    realized_r: float,
) -> str:
    """Gemini Exp 1 four-quadrant classification on unified slow-vol scale."""
    if mfe_5_sig60 >= 0.80 and pre_mae_5_sig60 < 0.35 and realized_r <= 0.0:
        return "Q1_good_entry_bad_exit"
    if mae_3_sig60 >= 0.60 and mfe_3_sig60 < 0.20 and realized_r < 0.0:
        return "Q2_adverse_entry"
    if max(mfe_12_sig60, mae_12_sig60) < 0.50:
        return "Q3_dead_water"
    if mfe_5_sig60 >= 0.80 and pre_mae_5_sig60 < 0.35 and realized_r >= 0.60:
        return "Q4_healthy_capture"
    return "Q0_mixed"


def _compute_causal_sigma60_price(series: OHLCVSeries) -> np.ndarray:
    """Strictly causal 60-bar median log True Range converted to price units."""
    h = np.log(series.high)
    l = np.log(series.low)
    c = np.log(series.close)
    c_prev = np.empty_like(c)
    c_prev[0] = c[0]
    c_prev[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - c_prev), np.abs(l - c_prev)))
    n = series.n
    sig_log = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        lo = max(0, i - (ROBUST_VOL_WINDOW - 1))
        if i + 1 >= min(20, ROBUST_VOL_WINDOW):
            sig_log[i] = max(float(np.median(tr[lo : i + 1])), 1e-8)
    return sig_log * series.close


def analyze_forward_trades_on_series(
    trades: Sequence[ForwardTradeInput],
    series_provider: Callable[[str, str], OHLCVSeries | None],
) -> dict[str, Any]:
    """Run dual-scale four-quadrant audit + paired same-path simple-exit replay on closed forward trades."""
    clean_trades, lock_stats = filter_strict_forward_records(trades)

    by_key: dict[tuple[str, str], list[ForwardTradeInput]] = {}
    for tr in clean_trades:
        by_key.setdefault((normalize_code(tr.symbol), tr.timeframe), []).append(tr)

    xrays: list[ForwardTradeXRay] = []
    paired_exit_totals: dict[str, list[float]] = {}
    missing_path_count = 0

    for (code, tf), grp in sorted(by_key.items()):
        series = series_provider(code, tf)
        if series is None or series.n < 30:
            missing_path_count += len(grp)
            continue

        sig60_arr = _compute_causal_sigma60_price(series)
        frozen_entries: list[FrozenEntry] = []

        for tr in grp:
            idx = int(np.searchsorted(series.open_ts, tr.signal_ts, side="left"))
            if idx >= series.n or int(series.open_ts[idx]) != int(tr.signal_ts):
                missing_path_count += 1
                continue
            if idx + 12 >= series.n or not np.isfinite(sig60_arr[idx]):
                missing_path_count += 1
                continue

            d = tr.direction
            ep = tr.entry_price
            r0 = max(abs(ep - tr.initial_stop), series.cost_spec.tick)
            s60 = max(float(sig60_arr[idx]), series.cost_spec.tick)

            mfe_3 = mae_3 = mfe_5 = mae_5 = pre_mae_5 = mfe_12 = mae_12 = 0.0
            best_fav_5 = 0.0
            for step in range(1, 13):
                j = idx + step
                fav = (series.high[j] - ep) if d == 1 else (ep - series.low[j])
                adv = (ep - series.low[j]) if d == 1 else (series.high[j] - ep)
                fav = max(0.0, float(fav))
                adv = max(0.0, float(adv))
                if step <= 3:
                    mfe_3 = max(mfe_3, fav)
                    mae_3 = max(mae_3, adv)
                if step <= 5:
                    if fav > best_fav_5:
                        best_fav_5 = fav
                        pre_mae_5 = mae_5
                    mfe_5 = max(mfe_5, fav)
                    mae_5 = max(mae_5, adv)
                mfe_12 = max(mfe_12, fav)
                mae_12 = max(mae_12, adv)

            quad = classify_four_quadrant(
                mfe_5 / s60,
                pre_mae_5 / s60,
                mae_3 / s60,
                mfe_3 / s60,
                mfe_12 / s60,
                mae_12 / s60,
                tr.realized_r,
            )
            mfe_12_r = mfe_12 / r0
            xrays.append(
                ForwardTradeXRay(
                    trade_id=tr.trade_id,
                    strategy_id=tr.strategy_id,
                    symbol=code,
                    timeframe=tf,
                    direction=d,
                    realized_r=tr.realized_r,
                    mfe_5_sig60=mfe_5 / s60,
                    mae_3_sig60=mae_3 / s60,
                    pre_mae_5_sig60=pre_mae_5 / s60,
                    mfe_12_sig60=mfe_12 / s60,
                    mae_12_sig60=mae_12 / s60,
                    mfe_12_r0=mfe_12_r,
                    mae_12_r0=mae_12 / r0,
                    capture_eff_r0=(tr.realized_r / mfe_12_r) if mfe_12_r > 1e-6 else 0.0,
                    quadrant=quad,
                )
            )
            frozen_entries.append(
                FrozenEntry(
                    bar_idx=idx,
                    direction=d,
                    entry_price=ep,
                    initial_stop=tr.initial_stop,
                    sigma_price=s60,
                )
            )

        if frozen_entries:
            menu = evaluate_fixed_exit_menu(series, frozen_entries)
            for ename, esum in menu.items():
                paired_exit_totals.setdefault(ename, []).append(esum.total_net_1t_r)

    quad_counts: dict[str, int] = {
        "Q1_good_entry_bad_exit": 0,
        "Q2_adverse_entry": 0,
        "Q3_dead_water": 0,
        "Q4_healthy_capture": 0,
        "Q0_mixed": 0,
    }
    for x in xrays:
        quad_counts[x.quadrant] = quad_counts.get(x.quadrant, 0) + 1

    realized_total_r = float(sum(x.realized_r for x in xrays))
    paired_replay_summary = {
        ename: float(sum(vals)) for ename, vals in paired_exit_totals.items()
    }

    return {
        "lock_stats": lock_stats,
        "analyzed_count": len(xrays),
        "missing_path_count": missing_path_count,
        "quadrant_counts": quad_counts,
        "realized_total_r": realized_total_r,
        "paired_same_path_exit_replay_1t_r": paired_replay_summary,
        "median_mfe_5_sig60": float(np.median([x.mfe_5_sig60 for x in xrays])) if xrays else 0.0,
        "median_capture_eff_r0": float(np.median([x.capture_eff_r0 for x in xrays])) if xrays else 0.0,
    }
