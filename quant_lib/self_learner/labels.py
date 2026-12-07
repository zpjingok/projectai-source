"""Competing-risks fast-escape label engine in exact log-price space (v5.4).

Re-Audit Fixes Applied (v5.4):
- [CE-3]: `next_open` entry blocks ALL consecutive same-direction one-word limit-locked bars
  using signed `series.limit_lock_dir[i + 1] == direction` (not `o[i+1] > c[i]`).
- [CE-5]: `_resolve_dual_touch_subbar` defers adverse sub-bar limit locks INSIDE remaining
  sub-bars of the same parent bar FIRST, only deferring to future parent bars if still locked
  through parent-bar end; timeout exits (`code == 0`) and D-75 forced flats also check adverse
  limit locks (`limit_lock_dir == -direction`) so trapped longs/shorts never get ideal fills.
- [CE-7]: Stores strictly horizon-isolated `gross_ret_by_h`, `hold_bars_by_h`,
  `outcome_end_ts_by_h`, and `limit_deferred_by_h` for every `h in (3, 5, 8, 12)` so
  `select_first_trigger_mask` and horizon-specific timeout regressors never leak future `H=12`
  bars into `h=3, 5, 8`.
- Mirror-Symmetry Note: Features and gross log-space barrier outcomes are strictly invariant
  under `P' = anchor^2 / P` (< 1e-11), and same-bar long/short friction is identical; real
  exchange RMB `tick` costs scale inversely with price under global synthetic inversion.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .data_guard import (
    OHLCVSeries,
    compute_bars_and_ts_to_major_break,
    compute_decision_cost_1t_sigma,
)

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
    """Complete per-bar log-symmetric competing-risks & multi-horizon outcomes."""

    direction: int
    barrier: BarrierSpec
    entry_mode: str
    max_horizon: int
    horizons: tuple[int, ...]
    n: int

    # Entry metadata & v5.8.4 three-state eligibility separation
    fillable: np.ndarray               # entry filled AND forward max_horizon window available (NEVER erased by EOF lock!)
    can_score_now: np.ndarray          # state 1: bar-<=t close-known eligibility (TRUE even on live tail!)
    order_filled: np.ndarray           # state 2: entry execution fillability (bar t for close; bar t+1 for next_open)
    outcome_matured: np.ndarray        # state 3: forward max_horizon window matured AND settled at max_horizon
    entry_price: np.ndarray
    sigma_log: np.ndarray
    cost_1t_sigma: np.ndarray          # per-bar exact realized friction (cost_1t_price / ep) / sigma_log
    exante_cost_1t_sigma: np.ndarray   # strictly bar-i close-known friction across ALL bars 0..n-1 (no tail NaN!)
    signal_bar_consumed: np.ndarray
    kinetic_slip_price: np.ndarray

    # Competing-risks outcomes through max_horizon (worst-case on unresolved dual-touch)
    event_code: np.ndarray             # int8: +1 TP, -1 SL, 0 right-censored at max_horizon
    event_step: np.ndarray             # int16: 1..max_horizon (for competing-risks expansion)
    hold_bars: np.ndarray              # int16: true bars held (includes limit-lock deferrals!)
    optimistic_code: np.ndarray
    ambiguous_touch: np.ndarray
    subbar_resolved: np.ndarray
    limit_deferred_exit: np.ndarray
    outcome_end_ts: np.ndarray
    actual_exit_ts: np.ndarray
    unsettled_at_cutoff: np.ndarray
    unsettled_mtm_net_1t_sigma: np.ndarray

    # Realized log-space returns in sigma_log units at max_horizon
    gross_ret_sigma: np.ndarray
    net_ret_1t_sigma: np.ndarray
    net_ret_2t_sigma: np.ndarray
    net_ret_3t_sigma: np.ndarray
    net_ret_kinetic_sigma: np.ndarray

    # Aligned per-horizon outcomes for h in (3, 5, 8, 12) (Audit #3 + v5.4 [CE-7])
    event_code_by_h: dict[int, np.ndarray]
    gross_ret_by_h: dict[int, np.ndarray]
    net_ret_1t_by_h: dict[int, np.ndarray]
    net_ret_2t_by_h: dict[int, np.ndarray]
    net_ret_kinetic_by_h: dict[int, np.ndarray]
    hold_bars_by_h: dict[int, np.ndarray]
    outcome_end_ts_by_h: dict[int, np.ndarray]
    actual_exit_ts_by_h: dict[int, np.ndarray]
    limit_deferred_by_h: dict[int, np.ndarray]
    unsettled_at_cutoff_by_h: dict[int, np.ndarray]
    unsettled_mtm_net_1t_by_h: dict[int, np.ndarray]
    outcome_matured_by_h: dict[int, np.ndarray]
    fillable_by_h: dict[int, np.ndarray]

    # Path diagnostics
    pre_escape_mae: np.ndarray
    mfe_max_h: np.ndarray
    mae_max_h: np.ndarray
    time_disc_utility: np.ndarray
    post_escape_disp_8_24: np.ndarray
    uniqueness_weight: np.ndarray


def _compute_kinetic_slippage_price(
    series: OHLCVSeries,
    direction: int,
    alpha: float = 1.5,
) -> np.ndarray:
    """Log-space symmetric kinetic penalty slippage when signal bar closes in extreme 15% of log range."""
    lh = np.log(series.high)
    ll = np.log(series.low)
    lc = np.log(series.close)
    rng_log = lh - ll
    n = series.n
    med_rng = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        lo = max(0, i - 59)
        med_rng[i] = float(np.median(rng_log[lo : i + 1]))
    med_rng = np.maximum(med_rng, 1e-8)

    rng_safe = np.maximum(rng_log, 1e-12)
    if direction == 1:
        extreme = (lh - lc) <= 0.15 * rng_safe
    else:
        extreme = (lc - ll) <= 0.15 * rng_safe
    extreme = extreme & (rng_log > 1e-12)

    mult = 1.0 + alpha * np.where(extreme, np.clip(rng_log / med_rng, 0.0, 4.0), 0.0)
    return series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=0.0) + mult * series.cost_spec.tick


def _resolve_dual_touch_subbar(
    sub_series: OHLCVSeries,
    bar_open_ts: int,
    bar_close_ts: int,
    direction: int,
    tp_price: float,
    sl_price: float,
    *,
    parent_high: float | None = None,
    parent_low: float | None = None,
    limit_lock_penalty_ticks: float = 2.0,
) -> tuple[int, bool, float, bool, bool]:
    """Walk sub-bars inside `[bar_open_ts, bar_close_ts)` to resolve intra-bar TP vs SL order.

    v5.8.3 Integrity Lock (Patch 1A):
    Before trusting ANY `resolved_cleanly=True` conclusion, verifies sub-bar slice completeness:
    1. First sub-bar open aligns exactly with `bar_open_ts`.
    2. Adjacent sub-bar open intervals <= `sub_series.tf_seconds` (allowing domestic 10:15-10:30 halt).
    3. Sub-bar price envelope covers BOTH barriers (`tp_price`, `sl_price`) AND parent bar `[parent_low, parent_high]`.
    Incomplete sub-bar coverage falls back strictly to conservative unresolved ambiguity `(-1, False, sl_price, False, False)`.

    v5.4 [CE-5]:
    Returns `(outcome_code, resolved_cleanly, fill_price, still_locked_at_bar_end, was_deferred)`:
    - On sub-bar adverse limit lock (`sub_lock_dir == -direction`), searches REMAINING sub-bars
      inside the SAME parent bar `[k+1, hi_idx)` for the first unlocked sub-bar open FIRST;
      only sets `still_locked_at_bar_end=True` (triggering parent-bar deferral) if the board
      remains locked through the end of the parent bar.
    """
    lo_idx = int(np.searchsorted(sub_series.open_ts, bar_open_ts, side="left"))
    hi_idx = int(np.searchsorted(sub_series.open_ts, bar_close_ts, side="left"))
    if hi_idx <= lo_idx:
        return -1, False, sl_price, False, False

    # 1) First sub-bar must align strictly with parent bar open_ts, and last sub-bar close_ts with bar_close_ts
    if int(sub_series.open_ts[lo_idx]) != int(bar_open_ts):
        return -1, False, sl_price, False, False
    if int(sub_series.close_ts[hi_idx - 1]) != int(bar_close_ts):
        return -1, False, sl_price, False, False

    # 2) No internal missing sub-bar gaps (allow official domestic session breaks inside equal-minute session_bars:
    #    10:15->10:30 morning halt, 11:30->13:00/13:30 lunch break, and at most 1 same-trading-day night->morning bridge)
    sub_tf = int(sub_series.tf_seconds)
    night_bridges = 0
    for k_t in range(lo_idx, hi_idx - 1):
        dt_step = int(sub_series.open_ts[k_t + 1]) - int(sub_series.open_ts[k_t])
        if dt_step > sub_tf:
            prev_c_tod = int(sub_series.close_ts[k_t]) % 86400
            next_o_tod = int(sub_series.open_ts[k_t + 1]) % 86400
            is_1015_halt = (
                (dt_step == sub_tf + 900)
                and (prev_c_tod == 10 * 3600 + 15 * 60)
                and (next_o_tod == 10 * 3600 + 30 * 60)
            )
            is_lunch_halt = (
                (prev_c_tod == 11 * 3600 + 30 * 60)
                and (
                    (next_o_tod == 13 * 3600 and dt_step == sub_tf + 5400)
                    or (next_o_tod == 13 * 3600 + 30 * 60 and dt_step == sub_tf + 7200)
                )
            )
            is_night_to_morning = (
                (night_bridges == 0)
                and (prev_c_tod in (23 * 3600, 23 * 3600 + 30 * 60, 1 * 3600, 2 * 3600 + 30 * 60))
                and (next_o_tod in (9 * 3600, 9 * 3600 + 15 * 60, 9 * 3600 + 30 * 60))
                and (int(sub_series.open_ts[k_t + 1]) > int(sub_series.close_ts[k_t]))
            )
            if is_night_to_morning:
                night_bridges += 1
            elif not (is_1015_halt or is_lunch_halt):
                return -1, False, sl_price, False, False

    # 3) Price envelope must witness BOTH barriers and parent bar H/L (prevents missing SL sub-bar flipping to TP!)
    sub_h_max = float(np.max(sub_series.high[lo_idx:hi_idx]))
    sub_l_min = float(np.min(sub_series.low[lo_idx:hi_idx]))
    ref_scale = max(abs(tp_price), abs(sl_price), abs(float(parent_high)) if parent_high is not None else 0.0, 1.0)
    tol_p = max(1e-9 * ref_scale, 0.5 * float(sub_series.cost_spec.tick))
    if sub_h_max < max(tp_price, sl_price) - tol_p or sub_l_min > min(tp_price, sl_price) + tol_p:
        return -1, False, sl_price, False, False
    if parent_high is not None and sub_h_max < float(parent_high) - tol_p:
        return -1, False, sl_price, False, False
    if parent_low is not None and sub_l_min > float(parent_low) + tol_p:
        return -1, False, sl_price, False, False

    sub_ld = (
        sub_series.limit_lock_dir
        if sub_series.limit_lock_dir is not None
        else np.zeros(sub_series.n, dtype=np.int8)
    )
    tick = sub_series.cost_spec.tick

    def _defer_within_parent(k_start: int, fallback_p: float) -> tuple[float, bool]:
        for k2 in range(k_start + 1, hi_idx):
            if int(sub_ld[k2]) != -direction:
                fp = float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * tick
                return max(tick, fp), False
        return fallback_p, True

    for k in range(lo_idx, hi_idx):
        o = float(sub_series.open[k])
        h = float(sub_series.high[k])
        l = float(sub_series.low[k])
        adv_lk = int(sub_ld[k]) == -direction
        if direction == 1:
            if o >= tp_price:
                return 1, True, o, False, False
            if o <= sl_price:
                if adv_lk:
                    fp, still_lk = _defer_within_parent(k, o)
                    return -1, True, fp, still_lk, True
                return -1, True, o, False, False
            hit_tp = h >= tp_price
            hit_sl = l <= sl_price
        else:
            if o <= tp_price:
                return 1, True, o, False, False
            if o >= sl_price:
                if adv_lk:
                    fp, still_lk = _defer_within_parent(k, o)
                    return -1, True, fp, still_lk, True
                return -1, True, o, False, False
            hit_tp = l <= tp_price
            hit_sl = h >= sl_price

        if hit_tp and not hit_sl:
            return 1, True, tp_price, False, False
        if hit_sl and not hit_tp:
            if adv_lk:
                fp, still_lk = _defer_within_parent(k, sl_price)
                return -1, True, fp, still_lk, True
            return -1, True, sl_price, False, False
        if hit_tp and hit_sl:
            if adv_lk:
                fp, still_lk = _defer_within_parent(k, sl_price)
                return -1, False, fp, still_lk, True
            return -1, False, sl_price, False, False
    return -1, False, sl_price, False, False


def compute_uniqueness_weights(
    fillable: np.ndarray,
    hold_bars: np.ndarray,
) -> np.ndarray:
    """Lopez de Prado sample uniqueness weights across active holding span `[i+1, i+1+hold_bars)`."""
    n = fillable.shape[0]
    max_end = n + int(np.max(hold_bars)) + 4 if n > 0 else 4
    concurrency = np.zeros(max_end, dtype=np.float64)
    for i in range(n):
        if not fillable[i]:
            continue
        hb = max(1, int(hold_bars[i]))
        s = i + 1
        e = min(max_end, s + hb)
        concurrency[s:e] += 1.0

    weights = np.zeros(n, dtype=np.float64)
    for i in range(n):
        if not fillable[i]:
            continue
        hb = max(1, int(hold_bars[i]))
        s = i + 1
        e = min(max_end, s + hb)
        span = concurrency[s:e]
        weights[i] = float(np.mean(1.0 / np.maximum(span, 1.0))) if span.size > 0 else 0.0
    return weights


def compute_barrier_outcomes(
    series: OHLCVSeries,
    robust_vol_log: np.ndarray,
    *,
    direction: int,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    max_horizon: int = MAX_HORIZON,
    horizons: tuple[int, ...] = HORIZONS,
    entry_mode: str = "signal_close",
    sub_series: OHLCVSeries | None = None,
    gamma_disc: float = 0.85,
    lambda_mae: float = 1.35,
    limit_lock_penalty_ticks: float = 2.0,
) -> BarrierOutcomeTable:
    """Compute strictly causal, log-space symmetric competing-risks outcomes on continuous paths."""
    if direction not in (1, -1):
        raise ValueError("direction must be +1 or -1")
    if entry_mode not in ("signal_close", "next_open"):
        raise ValueError("entry_mode must be 'signal_close' or 'next_open'")

    n = series.n
    o, h, l, c = series.open, series.high, series.low, series.close
    lo_arr, lh_arr, ll_arr, lc_arr = np.log(o), np.log(h), np.log(l), np.log(c)
    locked = series.is_limit_lock
    lock_dir = (
        series.limit_lock_dir
        if series.limit_lock_dir is not None
        else np.zeros(n, dtype=np.int8)
    )
    eval_mask = (
        np.asarray(series.eval_window_mask, dtype=bool)
        if series.eval_window_mask is not None
        else np.ones(n, dtype=bool)
    )
    sig = np.asarray(robust_vol_log, dtype=np.float64)

    # v5.8: Unified conservative max(intraday, overnight) fee across features, labels, and live scoring
    cost_1t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)
    cost_3t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=3.0)
    cost_kin_p = _compute_kinetic_slippage_price(series, direction=direction)

    can_score_now = np.zeros(n, dtype=bool)
    order_filled = np.zeros(n, dtype=bool)
    outcome_matured = np.zeros(n, dtype=bool)
    fillable = np.zeros(n, dtype=bool)
    entry_price = np.full(n, np.nan, dtype=np.float64)
    cost_1t_sig = np.full(n, np.nan, dtype=np.float64)
    # Vectorized strictly close-time ex-ante cost across ALL valid bars 0..n-1 (incl. live tail!)
    exante_c1_sig = compute_decision_cost_1t_sigma(series, sig, slippage_ticks=1.0)
    signal_consumed = np.full(n, np.nan, dtype=np.float64)

    event_code = np.zeros(n, dtype=np.int8)
    event_step = np.full(n, max_horizon, dtype=np.int16)
    hold_bars = np.full(n, max_horizon, dtype=np.int16)
    optimistic_code = np.zeros(n, dtype=np.int8)
    ambiguous_touch = np.zeros(n, dtype=bool)
    subbar_resolved = np.zeros(n, dtype=bool)
    limit_deferred = np.zeros(n, dtype=bool)
    outcome_end_ts = np.zeros(n, dtype=np.int64)
    actual_exit_ts = np.zeros(n, dtype=np.int64)
    unsettled_at_cutoff = np.zeros(n, dtype=bool)
    unsettled_mtm_1t = np.full(n, np.nan, dtype=np.float64)

    gross_ret = np.full(n, np.nan, dtype=np.float64)
    net_1t = np.full(n, np.nan, dtype=np.float64)
    net_2t = np.full(n, np.nan, dtype=np.float64)
    net_3t = np.full(n, np.nan, dtype=np.float64)
    net_kin = np.full(n, np.nan, dtype=np.float64)

    use_horizons = tuple(sorted({int(hh) for hh in horizons if 1 <= int(hh) <= max_horizon}))
    ec_by_h = {hh: np.zeros(n, dtype=np.int8) for hh in use_horizons}
    gr_by_h = {hh: np.full(n, np.nan, dtype=np.float64) for hh in use_horizons}
    n1_by_h = {hh: np.full(n, np.nan, dtype=np.float64) for hh in use_horizons}
    n2_by_h = {hh: np.full(n, np.nan, dtype=np.float64) for hh in use_horizons}
    nk_by_h = {hh: np.full(n, np.nan, dtype=np.float64) for hh in use_horizons}
    hb_by_h = {hh: np.full(n, hh, dtype=np.int16) for hh in use_horizons}
    end_ts_by_h = {hh: np.zeros(n, dtype=np.int64) for hh in use_horizons}
    act_exit_ts_by_h = {hh: np.zeros(n, dtype=np.int64) for hh in use_horizons}
    lim_by_h = {hh: np.zeros(n, dtype=bool) for hh in use_horizons}
    unsettled_by_h = {hh: np.zeros(n, dtype=bool) for hh in use_horizons}
    unsettled_mtm_by_h = {hh: np.full(n, np.nan, dtype=np.float64) for hh in use_horizons}
    matured_by_h = {hh: np.zeros(n, dtype=bool) for hh in use_horizons}
    fillable_by_h = {hh: np.zeros(n, dtype=bool) for hh in use_horizons}

    pre_escape_mae = np.full(n, np.nan, dtype=np.float64)
    mfe_max_h = np.full(n, np.nan, dtype=np.float64)
    mae_max_h = np.full(n, np.nan, dtype=np.float64)
    time_disc_u = np.full(n, np.nan, dtype=np.float64)
    post_disp = np.full(n, np.nan, dtype=np.float64)

    def _defer_limit_exit(j_start: int, fallback_p: float) -> tuple[float, int, bool]:
        """Defer exit past consecutive adverse limit locks; flag `is_unsettled_eof=True` if still locked at EOF (v5.8.3)."""
        k_un = j_start + 1
        while k_un < n and int(lock_dir[k_un]) == -direction:
            k_un += 1
        if k_un < n:
            if sub_series is not None:
                lo_u = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[k_un]), side="left"))
                hi_u = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[k_un]), side="left"))
                sub_ld_u = (
                    sub_series.limit_lock_dir
                    if sub_series.limit_lock_dir is not None
                    else np.zeros(sub_series.n, dtype=np.int8)
                )
                if lo_u < hi_u and int(sub_ld_u[lo_u]) == -direction:
                    for k2 in range(lo_u + 1, hi_u):
                        if int(sub_ld_u[k2]) != -direction:
                            fp = float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * series.cost_spec.tick
                            return max(series.cost_spec.tick, fp), k_un, False
                    # Entire k_un sub-bars locked adversely -> keep deferring past k_un!
                    return _defer_limit_exit(k_un, fallback_p)
            fp = float(o[k_un]) - direction * limit_lock_penalty_ticks * series.cost_spec.tick
            return max(series.cost_spec.tick, fp), k_un, False
        # Still adversely limit-locked through data cutoff EOF (`n - 1`) -> unsettled MTM!
        mtm_base = float(c[n - 1]) if n > 0 else fallback_p
        fp = mtm_base - direction * limit_lock_penalty_ticks * series.cost_spec.tick
        return max(series.cost_spec.tick, fp), max(0, n - 1), True

    def _inspect_subbar_sl_touch(j_bar: int, sl_target: float) -> tuple[float, int, bool, bool]:
        """v5.6/v5.8.3: Penetrate parent bar `j_bar` via sub-bars to catch mid-bar adverse limit locks on single-sided `hit_sl`."""
        assert sub_series is not None
        lo_s = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[j_bar]), side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[j_bar]), side="left"))
        if hi_s <= lo_s:
            return sl_target, j_bar, False, False
        sub_ld_arr = (
            sub_series.limit_lock_dir
            if sub_series.limit_lock_dir is not None
            else np.zeros(sub_series.n, dtype=np.int8)
        )
        sub_tick = sub_series.cost_spec.tick
        for k in range(lo_s, hi_s):
            so_k = float(sub_series.open[k])
            sh_k = float(sub_series.high[k])
            sl_k = float(sub_series.low[k])
            gap_sl = (direction == 1 and so_k <= sl_target) or (direction == -1 and so_k >= sl_target)
            touch_sl = (direction == 1 and sl_k <= sl_target) or (direction == -1 and sh_k >= sl_target)
            if not (gap_sl or touch_sl):
                continue
            raw_fill = so_k if gap_sl else sl_target
            if int(sub_ld_arr[k]) == -direction:
                # Adversely limit-locked at SL touch -> scan remaining sub-bars inside parent first
                for k2 in range(k + 1, hi_s):
                    if int(sub_ld_arr[k2]) != -direction:
                        fp = max(sub_tick, float(sub_series.open[k2]) - direction * limit_lock_penalty_ticks * sub_tick)
                        return fp, j_bar, True, False
                fp_def, eb_def, uns_def = _defer_limit_exit(j_bar, raw_fill)
                return fp_def, eb_def, True, uns_def
            return raw_fill, j_bar, False, False
        return sl_target, j_bar, False, False

    def _is_subbar_close_adversely_locked(j_bar: int) -> bool:
        """v5.6: True iff the final sub-bar inside parent bar `j_bar` closes locked adversely."""
        if sub_series is None:
            return False
        lo_s = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[j_bar]), side="left"))
        hi_s = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[j_bar]), side="left"))
        if hi_s <= lo_s:
            return False
        sub_ld_arr = (
            sub_series.limit_lock_dir
            if sub_series.limit_lock_dir is not None
            else np.zeros(sub_series.n, dtype=np.int8)
        )
        return bool(int(sub_ld_arr[hi_s - 1]) == -direction)

    for i in range(n):
        # v5.5 Physical Warmup Isolation: read-only warmup prefix bars (`eval_window_mask == False`)
        # NEVER generate entry labels, returns, or uniqueness concurrency weights!
        if not bool(eval_mask[i]):
            continue
        s_log = float(sig[i])
        if not np.isfinite(s_log) or s_log <= 1e-10:
            continue

        # State 1: `can_score_now[i]` — strictly bar <= i close-known eligibility (NEVER gated by future maturity!)
        if entry_mode == "signal_close":
            if locked[i]:
                continue
            can_score_now[i] = True
            order_filled[i] = True
            ep = float(c[i])
            le = float(lc_arr[i])
            first_mon = i + 1
        else:
            can_score_now[i] = True
            # State 2: `order_filled[i]` — requires bar i+1 arrival & no same-direction one-word limit lock
            if i + 1 >= n or int(lock_dir[i + 1]) == direction:
                continue
            order_filled[i] = True
            ep = float(o[i + 1])
            le = float(lo_arr[i + 1])
            first_mon = i + 1

        # Record actual entry price once filled (even for unmatured tail entries)
        entry_price[i] = ep
        if first_mon >= n:
            continue

        has_max_h_window = bool((i + max_horizon) < n)
        if has_max_h_window:
            fillable[i] = True
        c1_sig = (cost_1t_p / ep) / s_log
        c2_sig = (cost_2t_p / ep) / s_log
        c3_sig = (cost_3t_p / ep) / s_log
        ck_sig = (float(cost_kin_p[i]) / ep) / s_log
        if has_max_h_window:
            cost_1t_sig[i] = c1_sig
            signal_consumed[i] = float(direction) * (float(lc_arr[i]) - float(lo_arr[i])) / s_log

        # Exact log-space barrier thresholds
        log_tp = le + direction * barrier.tp_mult * s_log
        log_sl = le - direction * barrier.sl_mult * s_log
        tp_p = float(np.exp(log_tp))
        sl_p = float(np.exp(log_sl))

        code_i = 0
        opt_i = 0
        step_i = max_horizon
        end_bar = min(n - 1, (first_mon + max_horizon - 1) if entry_mode == "next_open" else (i + max_horizon))
        exit_p = float(c[end_bar])
        amb_i = False
        sub_res_i = False
        lim_def_i = False
        unsettled_i = False

        run_mfe = 0.0
        run_mae = 0.0
        pre_mae_rec = 0.0
        disc_sum = 0.0
        resolved = False

        for step in range(1, max_horizon + 1):
            j = first_mon + (step - 1) if entry_mode == "next_open" else (i + step)
            if j >= n:
                break
            loj, lhj, llj, lcj = float(lo_arr[j]), float(lh_arr[j]), float(ll_arr[j]), float(lc_arr[j])
            oj = float(o[j])
            adv_lock_j = int(lock_dir[j]) == -direction

            if direction == 1:
                bar_fav = max(0.0, (lhj - le) / s_log)
                bar_adv = max(0.0, (le - llj) / s_log)
            else:
                bar_fav = max(0.0, (le - llj) / s_log)
                bar_adv = max(0.0, (lhj - le) / s_log)

            d_mfe = max(0.0, bar_fav - run_mfe)
            d_mae = max(0.0, bar_adv - run_mae)
            run_mfe = max(run_mfe, bar_fav)
            run_mae = max(run_mae, bar_adv)
            disc_sum += (gamma_disc ** (step - 1)) * (d_mfe - lambda_mae * d_mae)

            if not resolved:
                if direction == 1:
                    open_past_tp = loj >= log_tp
                    open_past_sl = loj <= log_sl
                    hit_tp = lhj >= log_tp
                    hit_sl = llj <= log_sl
                else:
                    open_past_tp = loj <= log_tp
                    open_past_sl = loj >= log_sl
                    hit_tp = llj <= log_tp
                    hit_sl = lhj >= log_sl

                if open_past_tp:
                    code_i = 1
                    opt_i = 1
                    step_i = step
                    exit_p = oj
                    end_bar = j
                    pre_mae_rec = run_mae - d_mae
                    resolved = True
                elif open_past_sl:
                    code_i = -1
                    opt_i = -1
                    step_i = step
                    if adv_lock_j:
                        lim_def_i = True
                        exit_p, end_bar, unsettled_i = _defer_limit_exit(j, oj)
                    elif sub_series is not None:
                        # Check if opening sub-bar inside parent bar j is adversely limit-locked
                        lo_s = int(np.searchsorted(sub_series.open_ts, int(series.open_ts[j]), side="left"))
                        hi_s = int(np.searchsorted(sub_series.open_ts, int(series.close_ts[j]), side="left"))
                        sub_ld_arr = (
                            sub_series.limit_lock_dir
                            if sub_series.limit_lock_dir is not None
                            else np.zeros(sub_series.n, dtype=np.int8)
                        )
                        if lo_s < hi_s and int(sub_ld_arr[lo_s]) == -direction:
                            lim_def_i = True
                            found_un = False
                            for k2 in range(lo_s + 1, hi_s):
                                if int(sub_ld_arr[k2]) != -direction:
                                    exit_p = max(
                                        sub_series.cost_spec.tick,
                                        float(sub_series.open[k2])
                                        - direction * limit_lock_penalty_ticks * sub_series.cost_spec.tick,
                                    )
                                    end_bar = j
                                    found_un = True
                                    break
                            if not found_un:
                                exit_p, end_bar, unsettled_i = _defer_limit_exit(j, oj)
                        else:
                            exit_p = oj
                            end_bar = j
                    else:
                        exit_p = oj
                        end_bar = j
                    pre_mae_rec = run_mae
                    resolved = True
                elif hit_tp and not hit_sl:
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
                    if adv_lock_j:
                        lim_def_i = True
                        exit_p, end_bar, unsettled_i = _defer_limit_exit(j, sl_p)
                    elif sub_series is not None:
                        exit_p, end_bar, lim_def_i, unsettled_i = _inspect_subbar_sl_touch(j, sl_p)
                    else:
                        exit_p = sl_p
                        end_bar = j
                    pre_mae_rec = run_mae
                    resolved = True
                elif hit_tp and hit_sl:
                    if sub_series is not None:
                        res_code, clean, fill_p, still_lk, sub_def = _resolve_dual_touch_subbar(
                            sub_series,
                            int(series.open_ts[j]),
                            int(series.close_ts[j]),
                            direction,
                            tp_p,
                            sl_p,
                            parent_high=float(h[j]),
                            parent_low=float(l[j]),
                            limit_lock_penalty_ticks=limit_lock_penalty_ticks,
                        )
                        if clean:
                            sub_res_i = True
                            code_i = res_code
                            opt_i = res_code
                            if res_code == -1 and still_lk:
                                lim_def_i = True
                                exit_p, end_bar, unsettled_i = _defer_limit_exit(j, fill_p)
                            else:
                                lim_def_i = bool(sub_def)
                                exit_p = fill_p
                                end_bar = j
                        else:
                            amb_i = True
                            code_i = -1
                            opt_i = 1
                            if still_lk:
                                lim_def_i = True
                                exit_p, end_bar, unsettled_i = _defer_limit_exit(j, fill_p)
                            else:
                                lim_def_i = bool(sub_def)
                                exit_p = fill_p
                                end_bar = j
                    else:
                        amb_i = True
                        code_i = -1
                        opt_i = 1
                        if adv_lock_j:
                            lim_def_i = True
                            exit_p, end_bar, unsettled_i = _defer_limit_exit(j, sl_p)
                        else:
                            exit_p = sl_p
                            end_bar = j
                    step_i = step
                    pre_mae_rec = run_mae
                    resolved = True

            # Record strictly horizon-isolated snapshots at h in (3, 5, 8, 12) (v5.4 [CE-7])
            if step in ec_by_h:
                if resolved:
                    ec_h = code_i
                    exit_p_h = exit_p
                    end_bar_h = end_bar
                    lim_def_h = lim_def_i
                    unsettled_h = unsettled_i
                else:
                    ec_h = 0
                    if adv_lock_j or _is_subbar_close_adversely_locked(j):
                        lim_def_h = True
                        exit_p_h, end_bar_h, unsettled_h = _defer_limit_exit(j, float(c[j]))
                    else:
                        lim_def_h = False
                        unsettled_h = False
                        exit_p_h = float(c[j])
                        end_bar_h = j
                g_h = float(direction) * float(np.log(exit_p_h / ep)) / s_log
                ec_by_h[step][i] = ec_h
                gr_by_h[step][i] = g_h
                n1_by_h[step][i] = g_h - c1_sig
                n2_by_h[step][i] = g_h - c2_sig
                nk_by_h[step][i] = g_h - ck_sig
                hb_by_h[step][i] = max(1, int(end_bar_h - i))
                end_ts_by_h[step][i] = int(series.close_ts[end_bar_h])
                act_exit_ts_by_h[step][i] = int(series.close_ts[end_bar_h])
                lim_by_h[step][i] = lim_def_h
                fillable_by_h[step][i] = True
                if unsettled_h:
                    unsettled_by_h[step][i] = True
                    unsettled_mtm_by_h[step][i] = g_h - c1_sig
                    matured_by_h[step][i] = False
                else:
                    matured_by_h[step][i] = True

        if not has_max_h_window:
            # Ensure cost_1t_sigma is still populated when at least the shortest horizon had window
            if any(bool(fillable_by_h[hh][i]) for hh in use_horizons):
                cost_1t_sig[i] = c1_sig
            continue

        if not resolved:
            code_i = 0
            opt_i = 0
            step_i = max_horizon
            end_bar = min(n - 1, (first_mon + max_horizon - 1) if entry_mode == "next_open" else (i + max_horizon))
            if int(lock_dir[end_bar]) == -direction or _is_subbar_close_adversely_locked(end_bar):
                lim_def_i = True
                exit_p, end_bar, unsettled_i = _defer_limit_exit(end_bar, float(c[end_bar]))
            else:
                exit_p = float(c[end_bar])
                unsettled_i = False
            pre_mae_rec = run_mae

        g_ret = float(direction) * float(np.log(exit_p / ep)) / s_log
        true_hold = max(1, int(end_bar - i))
        # v5.7: `outcome_end_ts` includes `full_h_bar` for fold Purge (prevents MFE/MAE holiday leak),
        # while v5.8.3 `actual_exit_ts` records the TRUE exit bar close_ts for D-75 break control!
        full_h_bar = min(n - 1, (first_mon + max_horizon - 1) if entry_mode == "next_open" else (i + max_horizon))
        max_end_ts = max(int(series.close_ts[end_bar]), int(series.close_ts[full_h_bar]))
        for hh in use_horizons:
            if int(end_ts_by_h[hh][i]) > max_end_ts:
                max_end_ts = int(end_ts_by_h[hh][i])

        event_code[i] = code_i
        optimistic_code[i] = opt_i
        event_step[i] = step_i
        hold_bars[i] = true_hold
        ambiguous_touch[i] = amb_i
        subbar_resolved[i] = sub_res_i
        limit_deferred[i] = lim_def_i
        outcome_end_ts[i] = max_end_ts
        actual_exit_ts[i] = int(series.close_ts[end_bar])

        gross_ret[i] = g_ret
        net_1t[i] = g_ret - c1_sig
        net_2t[i] = g_ret - c2_sig
        net_3t[i] = g_ret - c3_sig
        net_kin[i] = g_ret - ck_sig

        # v5.8.4 Patch 2: Never overwrite `fillable[i]` to False on EOF limit lock; decouple per-horizon maturity!
        if unsettled_i:
            unsettled_at_cutoff[i] = True
            unsettled_mtm_1t[i] = g_ret - c1_sig
            outcome_matured[i] = False
        else:
            outcome_matured[i] = True

        pre_escape_mae[i] = pre_mae_rec
        mfe_max_h[i] = run_mfe
        mae_max_h[i] = run_mae
        time_disc_u[i] = disc_sum - c1_sig

        if i + POST_ESCAPE_END < n:
            post_disp[i] = (
                float(direction)
                * (float(lc_arr[i + POST_ESCAPE_END]) - float(lc_arr[i + POST_ESCAPE_START]))
                / s_log
            )

    uniq_w = compute_uniqueness_weights(fillable, hold_bars)

    return BarrierOutcomeTable(
        direction=direction,
        barrier=barrier,
        entry_mode=entry_mode,
        max_horizon=max_horizon,
        horizons=use_horizons,
        n=n,
        fillable=fillable,
        can_score_now=can_score_now,
        order_filled=order_filled,
        outcome_matured=outcome_matured,
        entry_price=entry_price,
        sigma_log=sig,
        cost_1t_sigma=cost_1t_sig,
        exante_cost_1t_sigma=exante_c1_sig,
        signal_bar_consumed=signal_consumed,
        kinetic_slip_price=cost_kin_p,
        event_code=event_code,
        event_step=event_step,
        hold_bars=hold_bars,
        optimistic_code=optimistic_code,
        ambiguous_touch=ambiguous_touch,
        subbar_resolved=subbar_resolved,
        limit_deferred_exit=limit_deferred,
        outcome_end_ts=outcome_end_ts,
        actual_exit_ts=actual_exit_ts,
        unsettled_at_cutoff=unsettled_at_cutoff,
        unsettled_mtm_net_1t_sigma=unsettled_mtm_1t,
        gross_ret_sigma=gross_ret,
        net_ret_1t_sigma=net_1t,
        net_ret_2t_sigma=net_2t,
        net_ret_3t_sigma=net_3t,
        net_ret_kinetic_sigma=net_kin,
        event_code_by_h=ec_by_h,
        gross_ret_by_h=gr_by_h,
        net_ret_1t_by_h=n1_by_h,
        net_ret_2t_by_h=n2_by_h,
        net_ret_kinetic_by_h=nk_by_h,
        hold_bars_by_h=hb_by_h,
        outcome_end_ts_by_h=end_ts_by_h,
        actual_exit_ts_by_h=act_exit_ts_by_h,
        limit_deferred_by_h=lim_by_h,
        unsettled_at_cutoff_by_h=unsettled_by_h,
        unsettled_mtm_net_1t_by_h=unsettled_mtm_by_h,
        outcome_matured_by_h=matured_by_h,
        fillable_by_h=fillable_by_h,
        pre_escape_mae=pre_escape_mae,
        mfe_max_h=mfe_max_h,
        mae_max_h=mae_max_h,
        time_disc_utility=time_disc_u,
        post_escape_disp_8_24=post_disp,
        uniqueness_weight=uniq_w,
    )


# ---------------------------------------------------------------------------
# D-75 Risk/Exit Control Comparison via Exact `next_break_ts` (v5.3 Audit Fix #8)
# ---------------------------------------------------------------------------

def evaluate_major_break_flat_control(
    series: OHLCVSeries,
    outcomes: BarrierOutcomeTable,
    *,
    min_bars_before_break: int = 3,
    is_24x7: bool = False,
) -> dict[str, np.ndarray]:
    """Evaluate order-time-known flat-before-major-break risk control (zero look-ahead).

    Uses `next_break_ts` so flattening stops strictly at the LAST bar with `close_ts <= next_break_ts`
    — physically impossible to jump across lunch break or holidays.
    """
    b2b, break_ts = compute_bars_and_ts_to_major_break(
        series.close_ts, series.tf_seconds, series.code, is_24x7=is_24x7
    )
    n = series.n
    allowed = outcomes.fillable & (b2b >= float(min_bars_before_break))
    adj_net_1t = outcomes.net_ret_1t_sigma.copy()
    adj_net_2t = outcomes.net_ret_2t_sigma.copy()
    forced_flat = np.zeros(n, dtype=bool)
    cost_1t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
    cost_2t_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)

    lock_dir = (
        series.limit_lock_dir
        if series.limit_lock_dir is not None
        else np.zeros(n, dtype=np.int8)
    )
    direction = outcomes.direction
    tick = series.cost_spec.tick

    for i in range(n):
        if not allowed[i]:
            adj_net_1t[i] = np.nan
            adj_net_2t[i] = np.nan
            continue
        if is_24x7 or break_ts[i] <= 0:
            continue
        # Patch 1B (v5.8.3): Check TRUE exit timestamp `actual_exit_ts` (NOT fold-purge `outcome_end_ts`!),
        # so trades already exited before the scheduled major break are NEVER overwritten!
        if int(outcomes.actual_exit_ts[i]) > int(break_ts[i]):
            # Find last bar closing on or before scheduled major break timestamp
            pos = int(np.searchsorted(series.close_ts, int(break_ts[i]), side="right")) - 1
            flat_idx = max(i, min(n - 1, pos))
            if int(lock_dir[flat_idx]) == -direction:
                k_un = flat_idx + 1
                while k_un < n and int(lock_dir[k_un]) == -direction:
                    k_un += 1
                if k_un < n:
                    flat_p = max(tick, float(series.open[k_un]) - direction * 2.0 * tick)
                else:
                    flat_p = max(tick, float(series.close[flat_idx]) - direction * 2.0 * tick)
            else:
                flat_p = float(series.close[flat_idx])
            ep = float(outcomes.entry_price[i])
            s_log = float(outcomes.sigma_log[i])
            g_ret = float(direction) * float(np.log(flat_p / ep)) / s_log
            adj_net_1t[i] = g_ret - (cost_1t_p / ep) / s_log
            adj_net_2t[i] = g_ret - (cost_2t_p / ep) / s_log
            forced_flat[i] = True

    return {
        "allowed_mask": allowed,
        "forced_flat_mask": forced_flat,
        "net_ret_1t_sigma": adj_net_1t,
        "net_ret_2t_sigma": adj_net_2t,
    }


# ---------------------------------------------------------------------------
# First-Trigger after Cooldown & Cross-Symbol Event-Cluster Deduplication
# ---------------------------------------------------------------------------

def select_first_trigger_mask(
    signal_dir: np.ndarray,
    hold_bars: np.ndarray,
    *,
    cooldown_bars: int | None = None,
) -> np.ndarray:
    """Select non-overlapping first-trigger entries matching flat-account live execution.

    Uses true `hold_bars` (including limit-lock deferrals) so cooldown never unlocks early.
    """
    n = signal_dir.shape[0]
    selected = np.zeros(n, dtype=bool)
    busy_until = -1
    for i in range(n):
        if i <= busy_until:
            continue
        if signal_dir[i] != 0:
            selected[i] = True
            hold = int(cooldown_bars) if cooldown_bars is not None else max(1, int(hold_bars[i]))
            busy_until = i + hold
    return selected


def deduplicate_event_clusters(
    timestamps: np.ndarray,
    directions: np.ndarray,
    cluster_window_sec: int,
) -> np.ndarray:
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
