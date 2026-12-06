"""Fixed-Exit Primitive Benchmark Module (v5.3 — Layer 1 Production / Layer 2 Deferred).

Audit Fixes Applied (v5.3):
- Audit Micro-Bug Fix: Trailing / ratchet stop `cand_sl` is strictly clamped on the valid
  stop side of current bar close `cj` (`min(cand_sl, cj - tick)` for long; `max(cand_sl, cj + tick)`
  for short) so a stop order can NEVER jump above current market price and earn an illegal fill.
- Audit Conclusion (b1): Premature Layer 2 dynamic continuation exit model is intentionally
  deferred/removed from the active core path until Step A confirms genuine directional entry
  edge over MA60 slope and volatility baselines. Layer 1 provides rock-solid fixed-exit
  primitives for `forward_xray.py` paired same-path replay and post-Step-A exit benchmarks.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .data_guard import OHLCVSeries, compute_bars_and_ts_to_major_break


@dataclass(frozen=True)
class FrozenEntry:
    bar_idx: int
    direction: int       # +1 long, -1 short
    entry_price: float
    initial_stop: float  # initial stop price defining 1R = |entry - stop|
    sigma_price: float   # robust slow vol in price units at entry
    fill_at_open: bool = False  # v5.8.4 Patch 7.3: True when filled at open_ts[bar_idx] (scan includes bar_idx itself!)


@dataclass
class ExitTradeRecord:
    entry_idx: int
    exit_idx: int
    direction: int
    bars_held: int
    exit_reason: str
    gross_r: float
    net_1t_r: float
    net_2t_r: float
    mfe_r: float
    mae_r: float
    capture_efficiency: float


@dataclass
class ExitMenuSummary:
    exit_name: str
    n_trades: int
    total_net_1t_r: float
    mean_net_1t_r: float
    total_net_2t_r: float
    ex_top5pct_net_1t_r: float
    win_rate_1t: float
    true_stop_rate: float
    median_capture_eff_on_favorable: float
    median_bars_held: float
    n_censored_or_unsettled: int = 0
    unsettled_mtm_total_net_1t_r: float = 0.0


def _simulate_single_trade_exit(
    series: OHLCVSeries,
    entry: FrozenEntry,
    *,
    mode: str,
    max_hold_bars: int = 120,
    fixed_tp_r: float | None = None,
    trail_k_sigma: float = 2.5,
    bars_to_break: np.ndarray | None = None,
    flat_unprotected_before_break: bool = False,
) -> ExitTradeRecord:
    """Strictly causal bar-by-bar exit simulator with limit-lock deferral & clamped trailing stop."""
    n = series.n
    o, h, l, c = series.open, series.high, series.low, series.close
    lock_dir = (
        series.limit_lock_dir
        if series.limit_lock_dir is not None
        else np.zeros(n, dtype=np.int8)
    )
    tick = series.cost_spec.tick
    d = entry.direction
    ep = entry.entry_price
    risk = max(abs(ep - entry.initial_stop), tick)
    sig = max(entry.sigma_price, tick)
    cost_1t = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)

    active_sl = entry.initial_stop
    tp_price = (ep + d * fixed_tp_r * risk) if fixed_tp_r is not None else None
    best_fav_price = ep
    mfe_r = 0.0
    mae_r = 0.0
    start_j = entry.bar_idx if entry.fill_at_open else (entry.bar_idx + 1)
    raw_end = (entry.bar_idx + max_hold_bars - 1) if entry.fill_at_open else (entry.bar_idx + max_hold_bars)
    end_limit = min(n - 1, max(start_j, raw_end))
    exit_idx = end_limit
    exit_price = float(c[exit_idx])
    reason = "max_hold"
    trail_moved = False
    exited_in_loop = False

    def _apply_close_limit_deferral(idx_now: int, close_px: float, base_reason: str) -> tuple[int, float, str]:
        """Defer close-of-bar exits when bar closes adversely limit-locked (`lock_dir == -d`), matching `labels.py`."""
        if int(lock_dir[idx_now]) == -d:
            k_un = idx_now + 1
            while k_un < n and int(lock_dir[k_un]) == -d:
                k_un += 1
            if k_un >= n:
                e_idx = max(0, n - 1)
                e_px = max(tick, float(c[e_idx]) - d * 2.0 * tick)
                return e_idx, e_px, "unsettled_limit_lock_eof"
            e_px = max(tick, float(o[k_un]) - d * 2.0 * tick)
            return k_un, e_px, f"{base_reason}_limit_deferred"
        return idx_now, close_px, base_reason

    for j in range(start_j, end_limit + 1):
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])

        # 1) Open gap past active stop FIRST (v5.6/v5.8.3: directional adverse limit lock `lock_dir == -d`)
        if (d == 1 and oj <= active_sl) or (d == -1 and oj >= active_sl):
            if int(lock_dir[j]) == -d:
                k_un = j + 1
                while k_un < n and int(lock_dir[k_un]) == -d:
                    k_un += 1
                if k_un >= n:
                    exit_idx = max(0, n - 1)
                    exit_price = max(tick, float(c[exit_idx]) - d * 2.0 * tick)
                    reason = "unsettled_limit_lock_eof"
                else:
                    exit_idx = k_un
                    exit_price = max(tick, float(o[exit_idx]) - d * 2.0 * tick)
                    reason = "sl_limit_deferred"
            else:
                exit_idx = j
                exit_price = oj
                reason = "sl_gap"
            mae_r = max(mae_r, d * (ep - exit_price) / risk)
            exited_in_loop = True
            break

        # 2) Open gap past fixed TP
        if tp_price is not None and ((d == 1 and oj >= tp_price) or (d == -1 and oj <= tp_price)):
            exit_idx = j
            exit_price = oj
            reason = "tp_gap"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            exited_in_loop = True
            break

        # 3) Intra-bar stop / TP (worst-case stop priority on dual touch)
        hit_sl = (d == 1 and lj <= active_sl) or (d == -1 and hj >= active_sl)
        hit_tp = tp_price is not None and ((d == 1 and hj >= tp_price) or (d == -1 and lj <= tp_price))

        if hit_sl:
            exit_idx = j
            exit_price = active_sl
            reason = "sl_trail" if trail_moved else "sl_initial"
            mae_r = max(mae_r, d * (ep - (lj if d == 1 else hj)) / risk)
            exited_in_loop = True
            break
        if hit_tp:
            exit_idx = j
            exit_price = float(tp_price)
            reason = "tp_hit"
            mfe_r = max(mfe_r, d * (exit_price - ep) / risk)
            exited_in_loop = True
            break

        if d == 1:
            best_fav_price = max(best_fav_price, hj)
            mfe_r = max(mfe_r, (hj - ep) / risk)
            mae_r = max(mae_r, (ep - lj) / risk)
        else:
            best_fav_price = min(best_fav_price, lj)
            mfe_r = max(mfe_r, (ep - lj) / risk)
            mae_r = max(mae_r, (hj - ep) / risk)

        # 4) Close-of-bar policies (v5.6.1: adverse limit-lock deferral aligned with `labels.py`)
        if mode == "fixed_horizon" and (j - entry.bar_idx) >= max_hold_bars:
            exit_idx, exit_price, reason = _apply_close_limit_deferral(j, cj, "horizon_close")
            mae_r = max(mae_r, d * (ep - exit_price) / risk)
            exited_in_loop = True
            break

        if flat_unprotected_before_break and bars_to_break is not None:
            unrealized_r = d * (cj - ep) / risk
            if bars_to_break[j] < 1.0 and unrealized_r < 0.5:
                exit_idx, exit_price, reason = _apply_close_limit_deferral(j, cj, "d75_pre_break_flat")
                mae_r = max(mae_r, d * (ep - exit_price) / risk)
                exited_in_loop = True
                break

        # Trailing stop update (strictly clamped on stop side of current close cj!)
        if mode == "wide_trail":
            cand_sl = best_fav_price - d * trail_k_sigma * sig
            if d == 1:
                cand_sl = min(cand_sl, cj - tick)
                if cand_sl > active_sl:
                    active_sl = cand_sl
                    trail_moved = True
            else:
                cand_sl = max(cand_sl, cj + tick)
                if cand_sl < active_sl:
                    active_sl = cand_sl
                    trail_moved = True

    if not exited_in_loop:
        base_end_reason = "data_end_censored" if (raw_end >= n) else "max_hold"
        exit_idx, exit_price, reason = _apply_close_limit_deferral(end_limit, float(c[end_limit]), base_end_reason)
        mae_r = max(mae_r, d * (ep - exit_price) / risk)

    gross_r = d * (exit_price - ep) / risk
    net_1t = gross_r - cost_1t / risk
    net_2t = gross_r - cost_2t / risk
    cap_eff = net_1t / mfe_r if mfe_r > 1e-6 else 0.0
    return ExitTradeRecord(
        entry_idx=entry.bar_idx,
        exit_idx=exit_idx,
        direction=d,
        bars_held=max(1, exit_idx - entry.bar_idx + (1 if entry.fill_at_open else 0)),
        exit_reason=reason,
        gross_r=gross_r,
        net_1t_r=net_1t,
        net_2t_r=net_2t,
        mfe_r=mfe_r,
        mae_r=mae_r,
        capture_efficiency=cap_eff,
    )


def summarize_exit_records(exit_name: str, records: Sequence[ExitTradeRecord]) -> ExitMenuSummary:
    """Summarize settled trades separately from cutoff-censored / EOF-limit-locked unsettled trades (v5.8.3)."""
    if not records:
        return ExitMenuSummary(exit_name, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0)
    unsettled_reasons = ("data_end_censored", "unsettled_limit_lock_eof")
    settled = [r for r in records if r.exit_reason not in unsettled_reasons]
    unsettled = [r for r in records if r.exit_reason in unsettled_reasons]
    unsettled_mtm_sum = float(sum(r.net_1t_r for r in unsettled))
    if not settled:
        return ExitMenuSummary(
            exit_name=exit_name,
            n_trades=0,
            total_net_1t_r=0.0,
            mean_net_1t_r=0.0,
            total_net_2t_r=0.0,
            ex_top5pct_net_1t_r=0.0,
            win_rate_1t=0.0,
            true_stop_rate=0.0,
            median_capture_eff_on_favorable=0.0,
            median_bars_held=0.0,
            n_censored_or_unsettled=len(unsettled),
            unsettled_mtm_total_net_1t_r=unsettled_mtm_sum,
        )
    n1 = np.array([r.net_1t_r for r in settled], dtype=np.float64)
    n2 = np.array([r.net_2t_r for r in settled], dtype=np.float64)
    sn1 = np.sort(n1)
    k_drop = max(0, int(np.floor(0.05 * sn1.size)))
    ex_top5 = float(np.sum(sn1[: sn1.size - k_drop]))
    fav_caps = [r.capture_efficiency for r in settled if r.mfe_r >= 1.0]
    true_stops = sum(1 for r in settled if r.exit_reason in ("sl_initial", "sl_gap", "sl_limit_deferred"))
    return ExitMenuSummary(
        exit_name=exit_name,
        n_trades=len(settled),
        total_net_1t_r=float(np.sum(n1)),
        mean_net_1t_r=float(np.mean(n1)),
        total_net_2t_r=float(np.sum(n2)),
        ex_top5pct_net_1t_r=ex_top5,
        win_rate_1t=float(np.mean(n1 > 0.0)),
        true_stop_rate=float(true_stops) / float(len(settled)),
        median_capture_eff_on_favorable=float(np.median(fav_caps)) if fav_caps else 0.0,
        median_bars_held=float(np.median([r.bars_held for r in settled])),
        n_censored_or_unsettled=len(unsettled),
        unsettled_mtm_total_net_1t_r=unsettled_mtm_sum,
    )


def evaluate_fixed_exit_menu(
    series: OHLCVSeries,
    entries: Sequence[FrozenEntry],
    *,
    is_24x7: bool = False,
) -> dict[str, ExitMenuSummary]:
    """Benchmark 4 parsimonious fixed exit primitives on identical frozen entries."""
    b2b, _ = compute_bars_and_ts_to_major_break(
        series.close_ts, series.tf_seconds, series.code, is_24x7=is_24x7
    )
    configs = [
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
    out: dict[str, ExitMenuSummary] = {}
    for name, kw in configs:
        recs = [_simulate_single_trade_exit(series, e, **kw) for e in entries]
        out[name] = summarize_exit_records(name, recs)
    return out
