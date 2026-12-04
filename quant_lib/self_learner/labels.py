"""Competing-risks fast-escape label engine, sub-bar (1m/5m) dual-touch resolver,
limit-lock execution rules, sample uniqueness weighting, and event-cluster dedup.

Strictly implements v5.2 fixes:
- Primary targets: symmetric 1:1 barrier (separates move vs direction) & 1.5:0.75 burst.
  Narrow 0.6-0.8:1 is strictly diagnostic-only (`is_primary=False`).
- Timeout / censored bars NEVER dropped from denominator: always settled at expiry close
  with full round-trip friction for realized expectation, AND preserved as right-censored
  events for discrete-time competing-risks likelihood.
- Fixes Run 282 gap-past-TP bug: if bar opens past TP, fills at open as TP win; if bar
  opens past SL, fills at open with full real gap slippage.
- Dual-touch inside a bar: descends to `sub_series` (1m/5m) when provided; unresolved
  finest-bar dual-touch deterministically defaults to WORST-CASE (SL first) and records
  exact ambiguity rate plus optimistic upper bound.
- Limit-lock (high == low): blocks entry fills on locked bars and defers trapped stops
  to the first subsequent unlocked bar with extra penalty slippage.
- Training labels ALWAYS use pure continuous paths (zero calendar/session-break leak);
  D-75 order-time-known major-break close-out is evaluated strictly in a separate
  risk-control comparison function.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .data_guard import OHLCVSeries, compute_bars_to_major_break

HORIZONS: tuple[int, ...] = (3, 5, 8, 12)
MAX_HORIZON: int = 12
POST_ESCAPE_START: int = 8
POST_ESCAPE_END: int = 24


@dataclass(frozen=True)
class BarrierSpec:
    name: str
    tp_mult: float
    sl_mult: float
    is_primary: bool = True


BARRIER_SYM_1_1 = BarrierSpec(name="sym_1_1", tp_mult=1.0, sl_mult=1.0, is_primary=True)
BARRIER_CLEAN_15_075 = BarrierSpec(name="clean_15_075", tp_mult=1.5, sl_mult=0.75, is_primary=True)
BARRIER_DIAG_075_1 = BarrierSpec(name="diag_075_1", tp_mult=0.75, sl_mult=1.0, is_primary=False)


@dataclass
class BarrierOutcomeTable:
    """Complete per-bar competing-risks & continuous path metrics for one direction (+1 or -1)."""

    direction: int                  # +1 long, -1 short
    barrier: BarrierSpec
    entry_mode: str                 # 'signal_close' or 'next_open'
    max_horizon: int
    n: int

    # Entry metadata
    fillable: np.ndarray            # bool: entry valid (post-warmup, sufficient future, not limit-locked)
    entry_price: np.ndarray         # float64
    sigma_price: np.ndarray         # float64 (frozen at decision bar t)
    signal_bar_consumed: np.ndarray # float64: directed signal bar body / sigma_price
    kinetic_slip_price: np.ndarray  # float64: state-coupled slippage in price units

    # Competing-risks outcomes (pessimistic worst-case on unresolved dual-touch)
    event_code: np.ndarray          # int8: +1 TP first, -1 SL first, 0 right-censored at max_horizon
    event_step: np.ndarray          # int16: 1..max_horizon
    optimistic_code: np.ndarray     # int8: optimistic bound on unresolved dual-touch
    ambiguous_touch: np.ndarray     # bool: unresolved dual-touch inside finest bar
    subbar_resolved: np.ndarray     # bool: dual-touch resolved via 1m/5m sub-series
    limit_deferred_exit: np.ndarray # bool: stop exit deferred due to limit-lock bar
    outcome_end_ts: np.ndarray      # int64: close_ts of exit/censoring bar (for fold purging)

    # Realized net returns in sigma_price units (ALL fillable trades incl. timeouts!)
    gross_ret_sigma: np.ndarray     # float64
    net_ret_1t_sigma: np.ndarray    # float64
    net_ret_2t_sigma: np.ndarray    # float64
    net_ret_3t_sigma: np.ndarray    # float64
    net_ret_kinetic_sigma: np.ndarray  # float64

    # Path quality & honest diagnostics
    pre_escape_mae: np.ndarray      # float64 (>= 0): max adverse move BEFORE exit/TP touch (sigma units)
    mfe_max_h: np.ndarray           # float64 (>= 0): max favorable excursion within max_horizon (sigma)
    mae_max_h: np.ndarray           # float64 (>= 0): max adverse excursion within max_horizon (sigma)
    time_disc_utility: np.ndarray   # float64: smooth time-discounted utility (Gemini)
    post_escape_disp_8_24: np.ndarray  # float64: directional close[t+24]-close[t+8] / sigma (Patch-5)
    uniqueness_weight: np.ndarray   # float64: Lopez de Prado sample uniqueness weight


def _compute_kinetic_slippage_price(
    series: OHLCVSeries,
    direction: int,
    alpha: float = 1.5,
) -> np.ndarray:
    """Gemini Exp 2: kinetic penalty slippage when signal bar closes in extreme 15% of range."""
    rng = series.high - series.low
    n = series.n
    # Causal 60-bar median range
    med_rng = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        lo = max(0, i - 59)
        med_rng[i] = float(np.median(rng[lo : i + 1]))
    med_rng = np.maximum(med_rng, series.cost_spec.tick)

    rng_safe = np.maximum(rng, 1e-12)
    if direction == 1:
        extreme = (series.high - series.close) <= 0.15 * rng_safe
    else:
        extreme = (series.close - series.low) <= 0.15 * rng_safe
    extreme = extreme & (rng > 1e-12)

    mult = 1.0 + alpha * np.where(extreme, np.clip(rng / med_rng, 0.0, 4.0), 0.0)
    return series.cost_spec.roundtrip_cost_price(slippage_ticks=0.0) + mult * series.cost_spec.tick


def _resolve_dual_touch_subbar(
    sub_series: OHLCVSeries,
    bar_open_ts: int,
    bar_close_ts: int,
    direction: int,
    tp_price: float,
    sl_price: float,
) -> tuple[int, bool]:
    """Walk sub-bars inside `[bar_open_ts, bar_close_ts)` to resolve intra-bar TP vs SL order.

    Returns `(outcome_code, resolved_cleanly)`:
    - outcome_code: +1 (TP first), -1 (SL first)
    - resolved_cleanly: True if sub-bars unambiguously separated touch order; False if still ambiguous.
    """
    lo_idx = int(np.searchsorted(sub_series.open_ts, bar_open_ts, side="left"))
    hi_idx = int(np.searchsorted(sub_series.open_ts, bar_close_ts, side="left"))
    if hi_idx <= lo_idx:
        return -1, False

    for k in range(lo_idx, hi_idx):
        o = float(sub_series.open[k])
        h = float(sub_series.high[k])
        l = float(sub_series.low[k])
        if direction == 1:
            if o >= tp_price:
                return 1, True
            if o <= sl_price:
                return -1, True
            hit_tp = h >= tp_price
            hit_sl = l <= sl_price
        else:
            if o <= tp_price:
                return 1, True
            if o >= sl_price:
                return -1, True
            hit_tp = l <= tp_price
            hit_sl = h >= sl_price

        if hit_tp and not hit_sl:
            return 1, True
        if hit_sl and not hit_tp:
            return -1, True
        if hit_tp and hit_sl:
            # Ambiguous even inside finest sub-bar -> deterministic worst-case SL
            return -1, False
    return -1, False


def compute_uniqueness_weights(
    fillable: np.ndarray,
    event_step: np.ndarray,
    entry_offset: int = 0,
) -> np.ndarray:
    """Compute Lopez de Prado sample uniqueness weights across overlapping label lifespans."""
    n = fillable.shape[0]
    concurrency = np.zeros(n + 64, dtype=np.float64)
    for i in range(n):
        if not fillable[i]:
            continue
        s = i + entry_offset
        e = min(concurrency.shape[0] - 1, s + int(event_step[i]))
        concurrency[s : e + 1] += 1.0

    weights = np.zeros(n, dtype=np.float64)
    for i in range(n):
        if not fillable[i]:
            continue
        s = i + entry_offset
        e = min(concurrency.shape[0] - 1, s + int(event_step[i]))
        span = concurrency[s : e + 1]
        weights[i] = float(np.mean(1.0 / np.maximum(span, 1.0)))
    return weights


def compute_barrier_outcomes(
    series: OHLCVSeries,
    robust_vol_price: np.ndarray,
    *,
    direction: int,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    max_horizon: int = MAX_HORIZON,
    entry_mode: str = "signal_close",
    sub_series: OHLCVSeries | None = None,
    gamma_disc: float = 0.85,
    lambda_mae: float = 1.35,
    limit_lock_penalty_ticks: float = 2.0,
) -> BarrierOutcomeTable:
    """Compute strictly causal, worst-case competing-risks outcomes on pure continuous paths.

    Parameters
    ----------
    direction : int
        `+1` for long, `-1` for short.
    entry_mode : str
        `'signal_close'` enters at `close[t]` and monitors `t+1 .. t+max_horizon`;
        `'next_open'` enters at `open[t+1]` and monitors `t+1 .. t+max_horizon` (checking
        limit-lock on bar `t+1` before allowing fill).
    """
    if direction not in (1, -1):
        raise ValueError("direction must be +1 or -1")
    if entry_mode not in ("signal_close", "next_open"):
        raise ValueError("entry_mode must be 'signal_close' or 'next_open'")

    n = series.n
    o = series.open
    h = series.high
    l = series.low
    c = series.close
    locked = series.is_limit_lock
    sig = np.asarray(robust_vol_price, dtype=np.float64)

    cost_1t = series.cost_spec.roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t = series.cost_spec.roundtrip_cost_price(slippage_ticks=2.0)
    cost_3t = series.cost_spec.roundtrip_cost_price(slippage_ticks=3.0)
    cost_kin = _compute_kinetic_slippage_price(series, direction=direction)

    fillable = np.zeros(n, dtype=bool)
    entry_price = np.full(n, np.nan, dtype=np.float64)
    signal_consumed = np.full(n, np.nan, dtype=np.float64)

    event_code = np.zeros(n, dtype=np.int8)
    event_step = np.full(n, max_horizon, dtype=np.int16)
    optimistic_code = np.zeros(n, dtype=np.int8)
    ambiguous_touch = np.zeros(n, dtype=bool)
    subbar_resolved = np.zeros(n, dtype=bool)
    limit_deferred = np.zeros(n, dtype=bool)
    outcome_end_ts = np.zeros(n, dtype=np.int64)

    gross_ret = np.full(n, np.nan, dtype=np.float64)
    net_1t = np.full(n, np.nan, dtype=np.float64)
    net_2t = np.full(n, np.nan, dtype=np.float64)
    net_3t = np.full(n, np.nan, dtype=np.float64)
    net_kin = np.full(n, np.nan, dtype=np.float64)

    pre_escape_mae = np.full(n, np.nan, dtype=np.float64)
    mfe_max_h = np.full(n, np.nan, dtype=np.float64)
    mae_max_h = np.full(n, np.nan, dtype=np.float64)
    time_disc_u = np.full(n, np.nan, dtype=np.float64)
    post_disp = np.full(n, np.nan, dtype=np.float64)

    for i in range(n):
        s_i = float(sig[i])
        if not np.isfinite(s_i) or s_i <= 1e-12:
            continue
        if i + max_horizon >= n:
            continue

        # Entry price & limit-lock check
        if entry_mode == "signal_close":
            if locked[i]:
                continue
            ep = float(c[i])
            first_mon = i + 1
        else:
            # Next bar open
            if locked[i + 1]:
                # Check if gapped/locked in entry direction (cannot buy limit-up / sell limit-down)
                if (direction == 1 and o[i + 1] >= c[i]) or (direction == -1 and o[i + 1] <= c[i]):
                    continue
            ep = float(o[i + 1])
            first_mon = i + 1

        fillable[i] = True
        entry_price[i] = ep
        signal_consumed[i] = float(direction) * (float(c[i]) - float(o[i])) / s_i

        tp_dist = barrier.tp_mult * s_i
        sl_dist = barrier.sl_mult * s_i
        tp_p = ep + direction * tp_dist
        sl_p = ep - direction * sl_dist

        code_i = 0
        opt_i = 0
        step_i = max_horizon
        exit_p = float(c[i + max_horizon])
        end_bar = i + max_horizon
        amb_i = False
        sub_res_i = False
        lim_def_i = False

        run_mfe = 0.0
        run_mae = 0.0
        pre_mae_rec = 0.0
        disc_sum = 0.0
        resolved = False

        for step in range(1, max_horizon + 1):
            j = first_mon + (step - 1) if entry_mode == "next_open" else (i + step)
            if j >= n:
                break
            oj = float(o[j])
            hj = float(h[j])
            lj = float(l[j])
            cj = float(c[j])

            # Continuous MFE/MAE & time-discounted utility across full horizon
            if direction == 1:
                bar_fav = max(0.0, (hj - ep) / s_i)
                bar_adv = max(0.0, (ep - lj) / s_i)
            else:
                bar_fav = max(0.0, (ep - lj) / s_i)
                bar_adv = max(0.0, (hj - ep) / s_i)

            d_mfe = max(0.0, bar_fav - run_mfe)
            d_mae = max(0.0, bar_adv - run_mae)
            run_mfe = max(run_mfe, bar_fav)
            run_mae = max(run_mae, bar_adv)
            disc_sum += (gamma_disc ** (step - 1)) * (d_mfe - lambda_mae * d_mae)

            if resolved:
                continue

            # Check open gap FIRST (fixes Run 282 gap-past-TP bug!)
            if direction == 1:
                open_past_tp = oj >= tp_p
                open_past_sl = oj <= sl_p
                hit_tp = hj >= tp_p
                hit_sl = lj <= sl_p
            else:
                open_past_tp = oj <= tp_p
                open_past_sl = oj >= sl_p
                hit_tp = lj <= tp_p
                hit_sl = hj >= sl_p

            if open_past_tp:
                code_i = 1
                opt_i = 1
                step_i = step
                exit_p = oj
                end_bar = j
                # Open gap occurred before intra-bar low -> pre_mae stays prior run_mae before this bar
                pre_mae_rec = run_mae - d_mae
                resolved = True
                continue

            if open_past_sl:
                code_i = -1
                opt_i = -1
                step_i = step
                end_bar = j
                # Limit-lock deferral: if bar j is locked against us, cannot exit until unlocked!
                if locked[j]:
                    lim_def_i = True
                    k_un = j + 1
                    while k_un < n and locked[k_un]:
                        k_un += 1
                    if k_un < n:
                        exit_p = float(o[k_un]) - direction * limit_lock_penalty_ticks * series.cost_spec.tick
                        end_bar = k_un
                    else:
                        exit_p = oj - direction * limit_lock_penalty_ticks * series.cost_spec.tick
                else:
                    exit_p = oj
                pre_mae_rec = run_mae
                resolved = True
                continue

            if hit_tp and not hit_sl:
                code_i = 1
                opt_i = 1
                step_i = step
                exit_p = tp_p
                end_bar = j
                pre_mae_rec = run_mae
                resolved = True
            elif hit_sl and not hit_tp:
                code_i = -1
                opt_i = -1
                step_i = step
                end_bar = j
                if locked[j]:
                    lim_def_i = True
                    k_un = j + 1
                    while k_un < n and locked[k_un]:
                        k_un += 1
                    exit_p = (
                        float(o[k_un]) - direction * limit_lock_penalty_ticks * series.cost_spec.tick
                        if k_un < n
                        else sl_p - direction * limit_lock_penalty_ticks * series.cost_spec.tick
                    )
                    if k_un < n:
                        end_bar = k_un
                else:
                    exit_p = sl_p
                pre_mae_rec = run_mae
                resolved = True
            elif hit_tp and hit_sl:
                # Dual touch inside single bar -> descend to 1m/5m sub-series if provided
                if sub_series is not None:
                    res_code, clean = _resolve_dual_touch_subbar(
                        sub_series,
                        int(series.open_ts[j]),
                        int(series.close_ts[j]),
                        direction,
                        tp_p,
                        sl_p,
                    )
                    if clean:
                        sub_res_i = True
                        code_i = res_code
                        opt_i = res_code
                        exit_p = tp_p if res_code == 1 else sl_p
                    else:
                        amb_i = True
                        code_i = -1   # 100% deterministic worst-case
                        opt_i = 1
                        exit_p = sl_p
                else:
                    amb_i = True
                    code_i = -1       # 100% deterministic worst-case
                    opt_i = 1
                    exit_p = sl_p
                step_i = step
                end_bar = j
                pre_mae_rec = run_mae
                resolved = True

        if not resolved:
            # Censored / timeout at max_horizon: exit at horizon close (kept in denominator!)
            code_i = 0
            opt_i = 0
            step_i = max_horizon
            end_bar = min(n - 1, (first_mon + max_horizon - 1) if entry_mode == "next_open" else (i + max_horizon))
            exit_p = float(c[end_bar])
            pre_mae_rec = run_mae

        g_ret = float(direction) * (exit_p - ep) / s_i
        event_code[i] = code_i
        optimistic_code[i] = opt_i
        event_step[i] = step_i
        ambiguous_touch[i] = amb_i
        subbar_resolved[i] = sub_res_i
        limit_deferred[i] = lim_def_i
        outcome_end_ts[i] = int(series.close_ts[end_bar])

        gross_ret[i] = g_ret
        net_1t[i] = g_ret - cost_1t / s_i
        net_2t[i] = g_ret - cost_2t / s_i
        net_3t[i] = g_ret - cost_3t / s_i
        net_kin[i] = g_ret - float(cost_kin[i]) / s_i

        pre_escape_mae[i] = pre_mae_rec
        mfe_max_h[i] = run_mfe
        mae_max_h[i] = run_mae
        time_disc_u[i] = disc_sum - cost_1t / s_i

        if i + POST_ESCAPE_END < n:
            post_disp[i] = (
                float(direction)
                * (float(c[i + POST_ESCAPE_END]) - float(c[i + POST_ESCAPE_START]))
                / s_i
            )

    uniq_w = compute_uniqueness_weights(
        fillable,
        event_step,
        entry_offset=1 if entry_mode == "next_open" else 0,
    )

    return BarrierOutcomeTable(
        direction=direction,
        barrier=barrier,
        entry_mode=entry_mode,
        max_horizon=max_horizon,
        n=n,
        fillable=fillable,
        entry_price=entry_price,
        sigma_price=sig,
        signal_bar_consumed=signal_consumed,
        kinetic_slip_price=cost_kin,
        event_code=event_code,
        event_step=event_step,
        optimistic_code=optimistic_code,
        ambiguous_touch=ambiguous_touch,
        subbar_resolved=subbar_resolved,
        limit_deferred_exit=limit_deferred,
        outcome_end_ts=outcome_end_ts,
        gross_ret_sigma=gross_ret,
        net_ret_1t_sigma=net_1t,
        net_ret_2t_sigma=net_2t,
        net_ret_3t_sigma=net_3t,
        net_ret_kinetic_sigma=net_kin,
        pre_escape_mae=pre_escape_mae,
        mfe_max_h=mfe_max_h,
        mae_max_h=mae_max_h,
        time_disc_utility=time_disc_u,
        post_escape_disp_8_24=post_disp,
        uniqueness_weight=uniq_w,
    )


# ---------------------------------------------------------------------------
# D-75 Risk/Exit Control Comparison (Strictly Post-Training, Zero Look-Ahead)
# ---------------------------------------------------------------------------

def evaluate_major_break_flat_control(
    series: OHLCVSeries,
    outcomes: BarrierOutcomeTable,
    *,
    min_bars_before_break: int = 3,
    is_24x7: bool = False,
) -> dict[str, np.ndarray]:
    """D-75 Risk-Control Layer ONLY: evaluate order-time-known flat-before-major-break policy.

    Uses ONLY `compute_bars_to_major_break(series.close_ts, ...)` known at order time (never peeks
    `t_{i+1}`). Blocks entries with `< min_bars_before_break` bars left before lunch/day/night close
    and flattens open positions at the final bar close prior to the scheduled major break.
    """
    b2b = compute_bars_to_major_break(
        series.close_ts, series.tf_seconds, series.code, is_24x7=is_24x7
    )
    n = series.n
    allowed = outcomes.fillable & (b2b >= float(min_bars_before_break))
    adj_net_1t = outcomes.net_ret_1t_sigma.copy()
    adj_net_2t = outcomes.net_ret_2t_sigma.copy()
    forced_flat = np.zeros(n, dtype=bool)
    cost_1t = series.cost_spec.roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t = series.cost_spec.roundtrip_cost_price(slippage_ticks=2.0)

    for i in range(n):
        if not allowed[i]:
            adj_net_1t[i] = np.nan
            adj_net_2t[i] = np.nan
            continue
        rem_bars = int(np.floor(b2b[i])) if np.isfinite(b2b[i]) else outcomes.max_horizon + 1
        if rem_bars < int(outcomes.event_step[i]):
            # Flattened at the scheduled session-close bar (known at decision time)
            flat_idx = min(n - 1, i + rem_bars)
            g_ret = (
                float(outcomes.direction)
                * (float(series.close[flat_idx]) - float(outcomes.entry_price[i]))
                / float(outcomes.sigma_price[i])
            )
            adj_net_1t[i] = g_ret - cost_1t / float(outcomes.sigma_price[i])
            adj_net_2t[i] = g_ret - cost_2t / float(outcomes.sigma_price[i])
            forced_flat[i] = True

    return {
        "allowed_mask": allowed,
        "forced_flat_mask": forced_flat,
        "net_ret_1t_sigma": adj_net_1t,
        "net_ret_2t_sigma": adj_net_2t,
    }


# ---------------------------------------------------------------------------
# First-Trigger after Cooldown (v5.2 Patch-5) & Event-Cluster Deduplication
# ---------------------------------------------------------------------------

def select_first_trigger_mask(
    signal_dir: np.ndarray,
    event_step: np.ndarray,
    *,
    cooldown_bars: int | None = None,
) -> np.ndarray:
    """Select non-overlapping first-trigger entries matching flat-account live execution.

    Once an entry triggers at bar `i`, subsequent triggers are blocked until the active trade
    completes (`i + event_step[i]`, or `i + cooldown_bars` if specified).
    """
    n = signal_dir.shape[0]
    selected = np.zeros(n, dtype=bool)
    busy_until = -1
    for i in range(n):
        if i <= busy_until:
            continue
        if signal_dir[i] != 0:
            selected[i] = True
            hold = int(cooldown_bars) if cooldown_bars is not None else max(1, int(event_step[i]))
            busy_until = i + hold
    return selected


def deduplicate_event_clusters(
    timestamps: np.ndarray,
    directions: np.ndarray,
    cluster_window_sec: int,
) -> np.ndarray:
    """Assign cross-symbol / cross-timeframe cluster IDs so simultaneous macro waves count once.

    Events with the same direction within `cluster_window_sec` of the active cluster's start
    share a single cluster ID. Returns int64 `cluster_ids` aligned to input arrays.
    """
    n = int(timestamps.shape[0])
    if n == 0:
        return np.empty(0, dtype=np.int64)
    order = np.argsort(timestamps, kind="mergesort")
    cluster_ids = np.full(n, -1, dtype=np.int64)
    next_cid = 0
    last_ts_by_dir: dict[int, int] = {}
    last_cid_by_dir: dict[int, int] = {}

    for idx in order:
        ts = int(timestamps[idx])
        d = int(directions[idx])
        if d in last_ts_by_dir and (ts - last_ts_by_dir[d]) <= cluster_window_sec:
            cluster_ids[idx] = last_cid_by_dir[d]
        else:
            cluster_ids[idx] = next_cid
            last_cid_by_dir[d] = next_cid
            last_ts_by_dir[d] = ts
            next_cid += 1
    return cluster_ids
