"""Read-Only Forward Ledger Four-Quadrant X-Ray Diagnostics (v5.4 — Post-Re-Audit Hardened).

Re-Audit Fixes Applied (v5.4):
- [CE-4] Explicit Timestamp Anchor (`ts_anchor: "open" | "close"`): Eliminates ambiguous
  open-first fallback in `_match_signal_bar_index` where `close_ts[i] == open_ts[i+1]` hijacked
  bar-close timestamps onto bar `i + 1` and skipped the first post-entry stop-out bar.
  Incubator JSON records explicitly use `ts_anchor="open"` (matching `core_v1` `bar["time"]`),
  and callers passing bar-close timestamps must declare `ts_anchor="close"`.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

from e08_backtest.core_v1.timeline import epoch_shanghai_wall_clock

from .data_guard import (
    DESIGN_2025_START_TS,
    OHLCVSeries,
    compute_bars_and_ts_to_major_break,
    normalize_code,
    slice_ohlc_series_to_close_cutoff,
)
from .exit_learner import (
    FrozenEntry,
    _simulate_single_trade_exit,
    summarize_exit_records,
)
from .features import ROBUST_VOL_WINDOW


@dataclass(frozen=True)
class ForwardTradeInput:
    trade_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    direction: int
    signal_ts: int
    entry_price: float
    initial_stop: float
    realized_r: float
    is_forward: bool
    status: str
    ts_anchor: str = "open"  # Explicit: "open" (matches series.open_ts) or "close" (matches series.close_ts)
    fill_ts: int | None = None  # Actual fill timestamp
    exit_ts: int | None = None  # Actual close/exit timestamp (for cutoff isolation)
    fill_mode: str | None = None  # Optional explicit "next_open" | "signal_close"
    realized_net_1t_r: float | None = None  # Explicit net 1t R if available
    realized_r_is_gross: bool = False  # True when `realized_r` comes from incubator gross `result["R"]`

    def __post_init__(self) -> None:
        if self.ts_anchor not in ("open", "close"):
            raise ValueError(f"ts_anchor must be 'open' or 'close', got {self.ts_anchor!r}")


def _parse_optional_ts(val: Any) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        v = int(val)
        return v if v > 0 else None
    s = str(val).strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return int(epoch_shanghai_wall_clock(f"{s} 00:00:00"))
    return int(epoch_shanghai_wall_clock(s.replace("T", " ")[:19]))


@dataclass
class ForwardTradeXRay:
    trade_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    direction: int
    matched_bar_idx: int
    realized_r: float
    mfe_5_sig60: float
    mae_3_sig60: float
    pre_mae_5_sig60: float
    mfe_12_sig60: float
    mae_12_sig60: float
    mfe_12_r0: float
    mae_12_r0: float
    capture_eff_r0: float
    quadrant: str


def filter_strict_forward_records(
    records: Sequence[ForwardTradeInput],
    *,
    min_freeze_ts: int = DESIGN_2025_START_TS,
    cutoff_ts: int | None = None,
) -> tuple[list[ForwardTradeInput], dict[str, int]]:
    """Hard physical lock removing non-forward, pre-2025, pre-freeze, post-cutoff, and open-at-cutoff trades (v5.8.3)."""
    kept: list[ForwardTradeInput] = []
    stats = {
        "total_seen": len(records),
        "blocked_non_forward": 0,
        "blocked_pre_2025_or_pre_freeze": 0,
        "blocked_post_cutoff": 0,
        "skipped_not_closed": 0,
        "open_at_cutoff": 0,
        "kept_closed_forward": 0,
    }
    floor_ts = max(int(DESIGN_2025_START_TS), int(min_freeze_ts))
    for r in records:
        if not r.is_forward:
            stats["blocked_non_forward"] += 1
            if int(r.signal_ts) < floor_ts:
                stats["blocked_pre_2025_or_pre_freeze"] += 1
            continue
        if int(r.signal_ts) < floor_ts:
            stats["blocked_pre_2025_or_pre_freeze"] += 1
            continue
        if cutoff_ts is not None and int(r.signal_ts) > int(cutoff_ts):
            stats["blocked_post_cutoff"] += 1
            continue
        is_post_cutoff_exit = (
            cutoff_ts is not None and r.exit_ts is not None and int(r.exit_ts) > int(cutoff_ts)
        )
        if r.status.lower() != "closed" or is_post_cutoff_exit:
            stats["skipped_not_closed"] += 1
            stats["open_at_cutoff"] += 1
            continue
        kept.append(r)
    stats["kept_closed_forward"] = len(kept)
    return kept, stats


def parse_incubator_json_guarded(
    json_path: Path,
    *,
    min_freeze_ts: int = DESIGN_2025_START_TS,
    ts_anchor: str = "open",
    cutoff_ts: int | None = None,
) -> tuple[list[ForwardTradeInput], dict[str, int]]:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    strat_id = str(raw.get("strategy_id", json_path.stem))
    eff_freeze_ts = int(min_freeze_ts)
    start_date = raw.get("start_date")
    if isinstance(start_date, str) and len(start_date.strip()) >= 10:
        sd_ts = int(epoch_shanghai_wall_clock(f"{start_date.strip()[:10]} 00:00:00"))
        eff_freeze_ts = max(eff_freeze_ts, sd_ts)

    parsed: list[ForwardTradeInput] = []
    for sig in raw.get("signals", []):
        if sig.get("signal_kind") != "entry":
            continue
        entry = sig.get("entry") or {}
        res = sig.get("result") or {}
        mod = sig.get("model") or {}
        if "price" not in entry or "stop0" not in entry:
            continue
        dir_str = str(sig.get("direction", "")).lower()
        d = 1 if dir_str == "long" else (-1 if dir_str == "short" else 0)
        if d == 0:
            continue
        r_val = res.get("R") if res.get("R") is not None else mod.get("R")
        net_1t_val = res.get("net_1t_r") if res.get("net_1t_r") is not None else mod.get("net_1t_r")
        is_gross_r = bool(net_1t_val is None and ("net_2t_r" in res or "net_2t_r" in mod or bool(mod)))
        fill_ts = _parse_optional_ts(entry.get("fill_time") or entry.get("entry_time") or entry.get("time"))
        exit_ts = _parse_optional_ts(
            res.get("exit_time") or res.get("close_time") or mod.get("exit_time") or mod.get("close_time")
        )
        status_str = str(res.get("status") or mod.get("status") or "open")
        f_mode = str(entry.get("fill_mode") or "").strip().lower() or None
        sig_ts_i = int(sig.get("signal_time", 0))
        if f_mode is None and fill_ts is not None and int(fill_ts) > sig_ts_i and ts_anchor == "open":
            f_mode = "next_open"
        parsed.append(
            ForwardTradeInput(
                trade_id=str(sig.get("id", "")),
                strategy_id=strat_id,
                symbol=str(sig.get("symbol", "")),
                timeframe=str(sig.get("micro_tf", "")),
                direction=d,
                signal_ts=sig_ts_i,
                entry_price=float(entry["price"]),
                initial_stop=float(entry["stop0"]),
                realized_r=float(0.0 if r_val is None else r_val),
                is_forward=bool(sig.get("is_forward", False)),
                status=status_str,
                ts_anchor=ts_anchor,
                fill_ts=fill_ts,
                exit_ts=exit_ts,
                fill_mode=f_mode,
                realized_net_1t_r=(float(net_1t_val) if net_1t_val is not None else None),
                realized_r_is_gross=is_gross_r,
            )
        )
    return filter_strict_forward_records(parsed, min_freeze_ts=eff_freeze_ts, cutoff_ts=cutoff_ts)


def classify_four_quadrant(
    mfe_5_sig60: float,
    pre_mae_5_sig60: float,
    mae_3_sig60: float,
    mfe_3_sig60: float,
    mfe_12_sig60: float,
    mae_12_sig60: float,
    realized_r: float,
) -> str:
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


def _match_signal_bar_index(
    series: OHLCVSeries,
    signal_ts: int,
    *,
    ts_anchor: str = "open",
) -> int | None:
    """Strictly match `signal_ts` on the declared anchor array (`open_ts` OR `close_ts`, NEVER ambiguous fallback)."""
    if ts_anchor == "open":
        arr = series.open_ts
    elif ts_anchor == "close":
        arr = series.close_ts
    else:
        raise ValueError(f"ts_anchor must be 'open' or 'close', got {ts_anchor!r}")
    idx = int(np.searchsorted(arr, int(signal_ts), side="left"))
    if idx < series.n and int(arr[idx]) == int(signal_ts):
        return idx
    return None


def analyze_forward_trades_on_series(
    trades: Sequence[ForwardTradeInput],
    series_provider: Callable[[str, str], OHLCVSeries | None],
    *,
    min_freeze_ts: int = DESIGN_2025_START_TS,
    cutoff_ts: int | None = None,
    include_trade_details: bool = False,
) -> dict[str, Any]:
    """Dual-scale four-quadrant audit + paired same-path simple-exit replay (v5.8.3 fill_ts & cutoff hardened)."""
    clean_trades, lock_stats = filter_strict_forward_records(
        trades, min_freeze_ts=min_freeze_ts, cutoff_ts=cutoff_ts
    )
    floor_ts = max(int(DESIGN_2025_START_TS), int(min_freeze_ts))
    open_at_cutoff_ids = [
        r.trade_id
        for r in trades
        if r.is_forward
        and int(r.signal_ts) >= floor_ts
        and (cutoff_ts is None or int(r.signal_ts) <= int(cutoff_ts))
        and (
            r.status.lower() != "closed"
            or (cutoff_ts is not None and r.exit_ts is not None and int(r.exit_ts) > int(cutoff_ts))
        )
    ]

    by_key: dict[tuple[str, str], list[ForwardTradeInput]] = {}
    for tr in clean_trades:
        by_key.setdefault((normalize_code(tr.symbol), tr.timeframe), []).append(tr)

    xrays: list[ForwardTradeXRay] = []
    paired_exit_totals: dict[str, list[float]] = {}
    paired_exit_deltas: dict[str, list[float]] = {}
    missing_path_count = 0
    unsettled_reasons = ("data_end_censored", "unsettled_limit_lock_eof")

    for (code, tf), grp in sorted(by_key.items()):
        series_raw = series_provider(code, tf)
        if series_raw is None:
            missing_path_count += len(grp)
            continue
        if cutoff_ts is not None:
            try:
                series = slice_ohlc_series_to_close_cutoff(series_raw, int(cutoff_ts))
            except Exception:
                missing_path_count += len(grp)
                continue
        else:
            series = series_raw
        if series.n < 30:
            missing_path_count += len(grp)
            continue

        sig60_arr = _compute_causal_sigma60_price(series)
        b2b, _ = compute_bars_and_ts_to_major_break(series.close_ts, series.tf_seconds, series.code, is_24x7=False)
        menu_configs = [
            ("short_fixed_8b", dict(mode="fixed_horizon", max_hold_bars=8)),
            ("sym_tp1_sl1_12b", dict(mode="fixed_horizon", max_hold_bars=12, fixed_tp_r=1.0)),
            ("wide_trail_2.5sig", dict(mode="wide_trail", max_hold_bars=120, trail_k_sigma=2.5)),
            (
                "wide_trail_plus_d75",
                dict(
                    mode="wide_trail",
                    max_hold_bars=120,
                    trail_k_sigma=2.5,
                    bars_to_break=b2b,
                    flat_unprotected_before_break=True,
                ),
            ),
        ]
        sym_recs_by_menu: dict[str, list[Any]] = {nm: [] for nm, _ in menu_configs}
        sym_paired_deltas: dict[str, list[float]] = {nm: [] for nm, _ in menu_configs}
        cost_1t_px = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)

        for tr in grp:
            # v5.8.4 Patch 7.3: Anchor on fill_ts & include fill bar `idx` itself when filled at `open_ts[idx]` (`next_open`)!
            anchor_ts = tr.fill_ts if tr.fill_ts is not None else tr.signal_ts
            idx = _match_signal_bar_index(series, anchor_ts, ts_anchor=tr.ts_anchor)
            if idx is None:
                missing_path_count += 1
                continue
            is_open_fill = bool(tr.fill_mode == "next_open") or bool(
                tr.fill_ts is not None
                and tr.ts_anchor == "open"
                and int(tr.fill_ts) == int(series.open_ts[idx])
                and tr.fill_mode != "signal_close"
            )
            start_j = idx if is_open_fill else (idx + 1)
            s60_idx = max(0, idx - 1) if (is_open_fill and idx > 0 and np.isfinite(sig60_arr[idx - 1])) else idx
            closed_before_cutoff = bool(
                cutoff_ts is not None and tr.exit_ts is not None and int(tr.exit_ts) <= int(cutoff_ts)
            )
            min_req_end = start_j if closed_before_cutoff else (start_j + 11)
            if start_j >= series.n or min_req_end >= series.n or not np.isfinite(sig60_arr[s60_idx]):
                missing_path_count += 1
                continue

            d = tr.direction
            ep = tr.entry_price
            r0 = max(abs(ep - tr.initial_stop), series.cost_spec.tick)
            s60 = max(float(sig60_arr[s60_idx]), series.cost_spec.tick)
            if tr.realized_net_1t_r is not None:
                tr_net_1t_r = float(tr.realized_net_1t_r)
            elif tr.realized_r_is_gross:
                tr_net_1t_r = float(tr.realized_r - cost_1t_px / r0)
            else:
                tr_net_1t_r = float(tr.realized_r)

            mfe_3 = mae_3 = mfe_5 = mae_5 = pre_mae_5 = mfe_12 = mae_12 = 0.0
            best_fav_5 = 0.0
            for step in range(1, 13):
                j = start_j + step - 1
                if j >= series.n:
                    break
                fav = max(0.0, float((series.high[j] - ep) if d == 1 else (ep - series.low[j])))
                adv = max(0.0, float((ep - series.low[j]) if d == 1 else (series.high[j] - ep)))
                if step <= 3:
                    mfe_3 = max(mfe_3, fav)
                    mae_3 = max(mae_3, adv)
                if step <= 5:
                    # v5.3 Audit Fix #10: Pessimistic intra-bar order -> count adverse excursion FIRST!
                    mae_5 = max(mae_5, adv)
                    if fav > best_fav_5:
                        best_fav_5 = fav
                        pre_mae_5 = mae_5
                    mfe_5 = max(mfe_5, fav)
                mfe_12 = max(mfe_12, fav)
                mae_12 = max(mae_12, adv)

            quad = classify_four_quadrant(
                mfe_5 / s60,
                pre_mae_5 / s60,
                mae_3 / s60,
                mfe_3 / s60,
                mfe_12 / s60,
                mae_12 / s60,
                tr_net_1t_r,
            )
            mfe_12_r = mfe_12 / r0
            xrays.append(
                ForwardTradeXRay(
                    trade_id=tr.trade_id,
                    strategy_id=tr.strategy_id,
                    symbol=code,
                    timeframe=tf,
                    direction=d,
                    matched_bar_idx=idx,
                    realized_r=tr_net_1t_r,
                    mfe_5_sig60=mfe_5 / s60,
                    mae_3_sig60=mae_3 / s60,
                    pre_mae_5_sig60=pre_mae_5 / s60,
                    mfe_12_sig60=mfe_12 / s60,
                    mae_12_sig60=mae_12 / s60,
                    mfe_12_r0=mfe_12_r,
                    mae_12_r0=mae_12 / r0,
                    capture_eff_r0=(tr_net_1t_r / mfe_12_r) if mfe_12_r > 1e-6 else 0.0,
                    quadrant=quad,
                )
            )
            fe = FrozenEntry(
                bar_idx=idx,
                direction=d,
                entry_price=ep,
                initial_stop=tr.initial_stop,
                sigma_price=s60,
                fill_at_open=is_open_fill,
            )
            for ename, ekw in menu_configs:
                rec = _simulate_single_trade_exit(series, fe, **ekw)
                sym_recs_by_menu[ename].append(rec)
                if rec.exit_reason not in unsettled_reasons:
                    sym_paired_deltas[ename].append(float(rec.net_1t_r - tr_net_1t_r))

        for ename, recs_list in sym_recs_by_menu.items():
            if recs_list:
                esum = summarize_exit_records(ename, recs_list)
                paired_exit_totals.setdefault(ename, []).append(esum.total_net_1t_r)
                paired_exit_deltas.setdefault(ename, []).append(float(sum(sym_paired_deltas[ename])))

    quad_counts: dict[str, int] = {
        "Q1_good_entry_bad_exit": 0,
        "Q2_adverse_entry": 0,
        "Q3_dead_water": 0,
        "Q4_healthy_capture": 0,
        "Q0_mixed": 0,
    }
    for x in xrays:
        quad_counts[x.quadrant] = quad_counts.get(x.quadrant, 0) + 1

    realized_tot = float(sum(x.realized_r for x in xrays))
    replay_map = {ename: float(sum(vals)) for ename, vals in paired_exit_totals.items()}
    delta_map = {ename: float(sum(vals)) for ename, vals in paired_exit_deltas.items()}
    out: dict[str, Any] = {
        "lock_stats": lock_stats,
        "analyzed_count": len(xrays),
        "missing_path_count": missing_path_count,
        "open_at_cutoff": {
            "count": len(open_at_cutoff_ids),
            "trade_ids": open_at_cutoff_ids,
        },
        "quadrant_counts": quad_counts,
        "realized_total_r": realized_tot,
        "paired_same_path_exit_replay_1t_r": replay_map,
        "paired_same_path_exit_vs_realized_delta_1t_r": delta_map,
        "median_mfe_5_sig60": float(np.median([x.mfe_5_sig60 for x in xrays])) if xrays else 0.0,
        "median_capture_eff_r0": float(np.median([x.capture_eff_r0 for x in xrays])) if xrays else 0.0,
    }
    if include_trade_details:
        out["trade_details"] = [asdict(x) for x in xrays]
    return out
