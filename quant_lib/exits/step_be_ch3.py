"""Lossless modular extraction of `X-CH3_StepBE` causal stepped-breakeven & 3-ATR chandelier exit.

Extracted directly from `live_monitor/shadow_exit_ledger.py#L479-L521` (WO-02 / Route-B) so
`S-B1_StepBE_W25` and downstream distillers never mis-map it to generic `step_lock`.

Core rules (100% pure-OHLC, mirror-symmetric, zero calendar hardcoding, strict next-bar causality):
  - Initial risk `R = max(stop_dist, 0.5 * atr_eff)`; initial stop at `entry_p - side * R`
    (or explicit `sl_p` when `use_explicit_sl=True`).
  - On bar `cur_i`:
      1. Check opening gap stop (`sl_gap`) and intrabar stop (`sl_normal` / stepped / trailed)
         against the stop active entering bar `cur_i`.
      2. Update `best_fav = max(best_fav, side * (fav_extreme - entry_p))`.
      3. 48-bar stagnant exit: if `best_fav < 2.0 * R` and `bars_held >= 48`, close at bar close
         (or next-bar open in `Tradable` mode).
      4. Causal stop update (effective starting bar `cur_i + 1` ONLY):
         - `best_fav >= 2.0 * R`: move SL to `entry_p + side * max(0.15 * R, 2.0 * tick)` (breakeven + offset).
         - `elif best_fav >= 1.4 * R`: tighten SL to `entry_p - side * 0.35 * R`.
         - `if best_fav >= 3.0 * R` and `atr14[cur_i] > 0`: ratchet SL to
           `(entry_p + side * best_fav) - side * 3.0 * atr14[cur_i]`.

Explicit free parameters (fixed legacy constants, not re-tuned in WO-02):
  1. `tighten_r = 1.4`, `tighten_sl_r = -0.35`
  2. `be_trigger_r = 2.0`, `be_offset_r = 0.15`, `be_min_ticks = 2.0`
  3. `trail_trigger_r = 3.0`, `trail_atr_mult = 3.0`
  4. `stagnant_bars = 48`, `stagnant_req_r = 2.0`
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from quant_lib.self_learner.data_guard import OHLCVSeries
from quant_lib.self_learner.exit_learner import (
    _calibrate_subbar_break_profile,
    _verify_subbar_slice_integrity,
    is_next_open_blocked_by_limit_lock,
)
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    _defer_adverse_limit_lock_exit,
)

VERSION = "1.0.0-wo02-stepbe-ch3"


@dataclass(frozen=True)
class StepBECh3Config:
    """Explicit parameter ledger for `X-CH3_StepBE` (defaults match `shadow_exit_ledger.py` bit-for-bit)."""

    enable_step_be: bool = True
    tighten_r: float = 1.4
    tighten_sl_r: float = -0.35
    be_trigger_r: float = 2.0
    be_offset_r: float = 0.15
    be_min_ticks: float = 2.0
    trail_trigger_r: float = 3.0
    trail_atr_mult: float = 3.0
    stagnant_bars: int = 48
    stagnant_req_r: float = 2.0
    max_hold_bars: int = 9999

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScratchV61Config:
    """Optional `v6.1 Scratch` early-stall exit hook mounted on `StepBECh3` (WO-02 `C6`)."""

    k_star: int = 3
    unrealized_net_r_thr: float = -0.35
    mfe_to_k_r_thr: float = 0.25

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_shadow_atr14(
    high: Sequence[float] | np.ndarray,
    low: Sequence[float] | np.ndarray,
    close: Sequence[float] | np.ndarray,
    *,
    valid_mask: Sequence[bool] | np.ndarray | None = None,
    reset_mask: Sequence[bool] | np.ndarray | None = None,
    period: int = 14,
) -> np.ndarray:
    """Compute exact 14-bar SMA True Range matching `e08_backtest.core_v1.data.prepare_series` (`prep['A']`)."""
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    n = int(c.shape[0])
    out = np.full(n, np.nan, dtype=np.float64)
    if n == 0:
        return out

    tr_window: list[float] = []
    prev_c: float | None = None
    p = max(1, int(period))
    for i in range(n):
        ok = True if valid_mask is None else bool(valid_mask[i])
        gap = False if reset_mask is None else bool(reset_mask[i])
        if not ok or gap:
            tr_window.clear()
            prev_c = None
            if not ok:
                continue
        hi = float(h[i])
        lo = float(l[i])
        cl = float(c[i])
        if not (math.isfinite(hi) and math.isfinite(lo) and math.isfinite(cl)):
            tr_window.clear()
            prev_c = None
            continue
        tr = (hi - lo) if prev_c is None else max(hi - lo, abs(hi - prev_c), abs(lo - prev_c))
        tr_window.append(tr)
        if len(tr_window) > p:
            tr_window.pop(0)
        if len(tr_window) == p:
            out[i] = sum(tr_window) / float(p)
        prev_c = cl
    return out


def simulate_step_be_ch3_causal(
    *,
    open_arr: Sequence[float] | np.ndarray,
    high_arr: Sequence[float] | np.ndarray,
    low_arr: Sequence[float] | np.ndarray,
    close_arr: Sequence[float] | np.ndarray,
    atr_arr: Sequence[float | None] | np.ndarray,
    entry_idx: int,
    entry_p: float,
    side: int,
    risk: float,
    tick_size: float = 1.0,
    sl_p: float | None = None,
    use_explicit_sl: bool = False,
    valid_mask: Sequence[bool] | np.ndarray | None = None,
    start_bar_idx: int | None = None,
    enable_live_tail: bool = True,
    config: StepBECh3Config | None = None,
    record_stop_trace: bool = False,
) -> dict[str, Any]:
    """Simulate exact causal `X-CH3_StepBE` (or `X-CH3` when `config.enable_step_be=False`).

    Bit-exact parity with `live_monitor/shadow_exit_ledger.py#L387-L521` when called with
    default `StepBECh3Config()`, `use_explicit_sl=False`, and `atr_arr = prep_micro['A']`.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    cfg = config or StepBECh3Config()

    n_bars = len(close_arr)
    e_idx = int(entry_idx)
    ep = float(entry_p)
    rk = float(risk)
    if not (math.isfinite(ep) and math.isfinite(rk) and rk > 0.0):
        raise ValueError(f"Invalid entry_p={ep!r} or risk={rk!r}")
    tk = max(float(tick_size), 1e-12)

    # Mirror-invariant coordinate shift anchored at entry_p: long/short execute identically!
    d = float(side)
    init_sl_abs = (
        float(sl_p)
        if (use_explicit_sl and sl_p is not None and math.isfinite(float(sl_p)))
        else (ep - d * rk)
    )
    # Signed relative stop offset `sl_rel = d * (sl_abs - ep)` (starts at -rk, strictly non-decreasing!)
    sl_rel = d * (init_sl_abs - ep)

    breakeven_idx: int | None = None
    best_fav = 0.0
    final_exit_rel = 0.0
    final_exit_idx = e_idx
    exit_reason = "time"
    exited = False

    end_idx = min(e_idx + int(cfg.max_hold_bars), n_bars - 1)
    first_i = int(start_bar_idx) if start_bar_idx is not None else (e_idx + 1)
    stop_trace: list[tuple[int, float, float]] = []

    for cur_i in range(first_i, end_idx + 1):
        if valid_mask is not None and not bool(valid_mask[cur_i]):
            continue
        om = float(open_arr[cur_i])
        hm = float(high_arr[cur_i])
        lm = float(low_arr[cur_i])
        cm = float(close_arr[cur_i])

        # Transform bar into mirror-invariant favorable coordinate relative to `entry_p`
        o_rel = d * (om - ep)
        fav_rel = (hm - ep) if side == 1 else (ep - lm)
        adv_rel = (lm - ep) if side == 1 else (ep - hm)
        c_rel = d * (cm - ep)

        active_sl_abs = ep + d * sl_rel
        if o_rel <= sl_rel:
            final_exit_rel = o_rel
            final_exit_idx = cur_i
            exit_reason = "sl_gap"
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        if adv_rel <= sl_rel:
            final_exit_rel = sl_rel
            final_exit_idx = cur_i
            exit_reason = "sl_normal"
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        if fav_rel > best_fav:
            best_fav = fav_rel

        bars_held = cur_i - e_idx
        final_exit_rel = c_rel
        final_exit_idx = cur_i

        if cfg.stagnant_bars > 0 and best_fav < cfg.stagnant_req_r * rk and bars_held >= cfg.stagnant_bars:
            exit_reason = "stagnant_no2r_48"
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        # Strict causal stop update at bar close — takes effect ONLY on cur_i + 1
        next_sl_rel = sl_rel
        if cfg.enable_step_be:
            if best_fav >= cfg.be_trigger_r * rk:
                be_offset = max(cfg.be_offset_r * rk, cfg.be_min_ticks * tk)
                if be_offset > next_sl_rel:
                    next_sl_rel = be_offset
                if breakeven_idx is None and next_sl_rel >= 0.0:
                    breakeven_idx = cur_i
            elif best_fav >= cfg.tighten_r * rk:
                cand_half = cfg.tighten_sl_r * rk
                if cand_half > next_sl_rel:
                    next_sl_rel = cand_half

        at_raw = atr_arr[cur_i] if cur_i < len(atr_arr) else None
        at_cur = float(at_raw) if (at_raw is not None and math.isfinite(float(at_raw))) else 0.0
        if best_fav >= cfg.trail_trigger_r * rk and at_cur > 0.0:
            cand_trail = best_fav - cfg.trail_atr_mult * at_cur
            if cand_trail > next_sl_rel:
                if breakeven_idx is None and cand_trail >= 0.0:
                    breakeven_idx = cur_i
                next_sl_rel = cand_trail

        sl_rel = next_sl_rel
        if record_stop_trace:
            stop_trace.append((cur_i, active_sl_abs, ep + d * sl_rel))

    still_open = bool(enable_live_tail and (not exited) and final_exit_idx == (n_bars - 1))
    final_exit_p = ep + d * final_exit_rel
    total_r = final_exit_rel / rk
    stop_ticks = max(rk / tk, 1.0)
    net_1t_r = total_r - (1.0 / stop_ticks)
    net_2t_r = total_r - (2.0 / stop_ticks)

    out: dict[str, Any] = {
        "exit_idx": int(final_exit_idx),
        "exit_price": float(final_exit_p),
        "bars_held": int(final_exit_idx - e_idx),
        "breakeven_idx": int(breakeven_idx) if breakeven_idx is not None else None,
        "init_sl_p": float(init_sl_abs),
        "final_sl_p": float(ep + d * sl_rel),
        "best_fav": float(best_fav),
        "best_fav_r": float(best_fav / rk),
        "risk": float(rk),
        "stop_ticks": float(stop_ticks),
        "ret_r": float(total_r),
        "net_1t_r": float(net_1t_r),
        "net_2t_r": float(net_2t_r),
        "exit_reason": "open_live_tail" if still_open else exit_reason,
        "still_open": still_open,
        "status": "OPEN" if still_open else "CLOSED",
    }
    if record_stop_trace:
        out["stop_trace"] = stop_trace
    return out


def simulate_step_be_ch3_tradable(
    series: OHLCVSeries,
    signal_idx: int,
    side: int,
    *,
    explicit_sl_price: float | None = None,
    atr14_arr: np.ndarray | None = None,
    atr_eff_at_signal: float | None = None,
    sub_series: OHLCVSeries | None = None,
    sub_profile: tuple[float, frozenset[int], int, int] | None = None,
    config: StepBECh3Config | None = None,
    scratch_cfg: ScratchV61Config | None = None,
    use_risk_floor_half_atr: bool = True,
    max_bar_idx: int | None = None,
    record_stop_trace: bool = False,
) -> dict[str, Any]:
    """Simulate `X-CH3_StepBE` under Tier-3 real-contract `Tradable` execution rules.

    Enforces:
      - `next_open` fill at `signal_idx + 1` with `C-05` one-word limit-lock entry rejection;
      - Entry gap-beyond-SL guard (`entry_gap_beyond_sl` if open already breached `explicit_sl_price`);
      - `D-75` `5m` sub-bar touch arbitration (verifying pre-stop intrabar MFE/MAE & preventing
        post-stop V-bounce inflation or fake `v6.1 Scratch` triggers);
      - `C-05` adverse limit-lock deferral on gap stops, stagnant closes, and scratch closes;
      - Real bilateral commission + `1t / 2t` slippage via `series.cost_spec`.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    cfg = config or StepBECh3Config()
    n = series.n
    t_idx = int(signal_idx)
    entry_idx = t_idx + 1
    end_lim = min(n - 1, t_idx + int(cfg.max_hold_bars))
    if max_bar_idx is not None:
        end_lim = min(end_lim, int(max_bar_idx))

    if t_idx < 0 or entry_idx > end_lim:
        return {"executed": False, "skip_reason": "no_next_bar"}

    if is_next_open_blocked_by_limit_lock(series, t_idx, side):
        return {"executed": False, "skip_reason": "blocked_limit_lock"}

    d = float(side)
    tick = max(float(series.cost_spec.tick), 1e-12)
    entry_px = float(series.open[entry_idx])
    if not (math.isfinite(entry_px) and entry_px > 0.0):
        return {"executed": False, "skip_reason": "invalid_entry_price"}

    atr_arr = atr14_arr if atr14_arr is not None else compute_shadow_atr14(series.high, series.low, series.close)
    if atr_eff_at_signal is not None and math.isfinite(float(atr_eff_at_signal)) and float(atr_eff_at_signal) > 0.0:
        atr_t = float(atr_eff_at_signal)
    elif t_idx < len(atr_arr) and math.isfinite(float(atr_arr[t_idx])) and float(atr_arr[t_idx]) > 0.0:
        atr_t = float(atr_arr[t_idx])
    else:
        prev_atr = np.asarray(atr_arr[: t_idx + 1], dtype=np.float64)
        fin_atr = prev_atr[np.isfinite(prev_atr) & (prev_atr > 0.0)]
        atr_t = max(float(np.median(fin_atr)) if fin_atr.size > 0 else tick, tick)

    if explicit_sl_price is not None and math.isfinite(float(explicit_sl_price)):
        sl_raw = float(explicit_sl_price)
        if d * (entry_px - sl_raw) <= 0.5 * tick:
            return {"executed": False, "skip_reason": "entry_gap_beyond_sl"}
        stop_dist_exec = abs(entry_px - sl_raw)
        rk = max(stop_dist_exec, 0.5 * atr_t, tick) if use_risk_floor_half_atr else max(stop_dist_exec, tick)
        # Match shadow_exit_ledger.py: active SL starts at `entry_px - side * rk` (strictly >= stop_dist_exec away)
        init_sl_abs = entry_px - d * rk
    else:
        lo_w = max(0, t_idx - 2)
        if side == 1:
            sw = float(np.min(series.low[lo_w : t_idx + 1]))
            sl_raw = min(float(series.close[t_idx]) - 1.5 * atr_t, sw - 0.2 * atr_t)
            rk = max(entry_px - sl_raw, 0.75 * atr_t, tick)
        else:
            sw = float(np.max(series.high[lo_w : t_idx + 1]))
            sl_raw = max(float(series.close[t_idx]) + 1.5 * atr_t, sw + 0.2 * atr_t)
            rk = max(sl_raw - entry_px, 0.75 * atr_t, tick)
        init_sl_abs = entry_px - d * rk

    c1_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    c1_r = c1_px / rk
    c2_r = c2_px / rk

    sub_start_ts = int(sub_series.open_ts[0]) if (sub_series is not None and sub_series.n > 0) else 10**18
    sub_end_ts = int(sub_series.close_ts[-1]) if (sub_series is not None and sub_series.n > 0) else -1
    if sub_series is not None and sub_series.n > 0 and sub_profile is None:
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    def _sub_cov(bo: int, bc: int) -> bool:
        return sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts

    sl_rel = -rk  # relative to entry_px along `side`
    sl_stage = "init"  # "init" | "tighten_035" | "be_lock" | "trail_ch3"
    breakeven_idx: int | None = None
    best_fav = 0.0
    max_mae_r = 0.0
    mfe_by_bar: dict[int, float] = {}
    mae_by_bar: dict[int, float] = {}
    close_r_by_bar: dict[int, float] = {}

    final_exit_px = float(series.close[end_lim])
    final_exit_idx = end_lim
    exit_reason = "contract_end_settle"
    exited = False
    triggered_scratch = False
    deferred_limit_lock = False
    subbar_incomplete_any = False
    stop_trace: list[tuple[int, float, float]] = []

    for cur_i in range(entry_idx, end_lim + 1):
        bo = int(series.open_ts[cur_i])
        bc = int(series.close_ts[cur_i])
        om = float(series.open[cur_i])
        hm = float(series.high[cur_i])
        lm = float(series.low[cur_i])
        cm = float(series.close[cur_i])

        o_rel = d * (om - entry_px)
        fav_rel = (hm - entry_px) if side == 1 else (entry_px - lm)
        adv_rel = (lm - entry_px) if side == 1 else (entry_px - hm)
        c_rel = d * (cm - entry_px)
        active_sl_abs = entry_px + d * sl_rel

        # 1. Opening gap past active SL (including entry bar open check — though o_rel == 0 on entry_idx)
        if o_rel <= sl_rel + 1e-12:
            ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, cur_i, om, side)
            final_exit_idx = ex_i
            final_exit_px = ex_px
            deferred_limit_lock = deferred_limit_lock or was_def
            exit_reason = "sl_gap" if sl_stage == "init" else f"{sl_stage}_gap"
            max_mae_r = max(max_mae_r, max(0.0, -d * (ex_px - entry_px) / rk))
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        # 2. Intrabar stop touch check with D-75 5m sub-bar sequencing for exact pre-stop MFE/MAE
        hit_sl_bar = adv_rel <= sl_rel + 1e-12
        if hit_sl_bar:
            pre_stop_fav = max(0.0, o_rel)
            pre_stop_mae = max(0.0, -sl_rel / rk)
            fill_px = active_sl_abs
            if sub_series is not None and _sub_cov(bo, bc):
                lo_s = int(np.searchsorted(sub_series.open_ts, bo, side="left"))
                hi_s = int(np.searchsorted(sub_series.open_ts, bc, side="left"))
                ok_sub = _verify_subbar_slice_integrity(
                    sub_series,
                    lo_s,
                    hi_s,
                    bo,
                    bc,
                    parent_high=hm,
                    parent_low=lm,
                    precomputed_profile=sub_profile,
                )
                if ok_sub:
                    for ks in range(lo_s, hi_s):
                        so_r = d * (float(sub_series.open[ks]) - entry_px)
                        sf_r = (
                            (float(sub_series.high[ks]) - entry_px)
                            if side == 1
                            else (entry_px - float(sub_series.low[ks]))
                        )
                        sa_r = (
                            (float(sub_series.low[ks]) - entry_px)
                            if side == 1
                            else (entry_px - float(sub_series.high[ks]))
                        )
                        if so_r <= sl_rel + 1e-12:
                            fill_px = float(sub_series.open[ks])
                            break
                        if sa_r <= sl_rel + 1e-12:
                            # Conservative inside the hitting 5m sub-bar: do NOT credit its fav extreme!
                            fill_px = active_sl_abs
                            break
                        pre_stop_fav = max(pre_stop_fav, sf_r)
                        pre_stop_mae = max(pre_stop_mae, max(0.0, -sa_r / rk))
                else:
                    subbar_incomplete_any = True

            if pre_stop_fav > best_fav:
                best_fav = pre_stop_fav
            max_mae_r = max(max_mae_r, pre_stop_mae, max(0.0, -d * (fill_px - entry_px) / rk))
            ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, cur_i, fill_px, side)
            final_exit_idx = ex_i
            final_exit_px = ex_px
            deferred_limit_lock = deferred_limit_lock or was_def
            exit_reason = "sl_normal" if sl_stage == "init" else f"{sl_stage}_sl"
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        # 3. Bar survived active SL: update full-bar causal MFE/MAE
        if fav_rel > best_fav:
            best_fav = fav_rel
        max_mae_r = max(max_mae_r, max(0.0, -adv_rel / rk))

        bars_held = cur_i - t_idx  # 1-based: entry_idx == t_idx + 1 => bars_held == 1
        if bars_held <= 8:
            mfe_by_bar[bars_held] = float(best_fav / rk)
            mae_by_bar[bars_held] = float(max_mae_r)
            close_r_by_bar[bars_held] = float(c_rel / rk)

        final_exit_px = cm
        final_exit_idx = cur_i

        # 4. Optional v6.1 Scratch check at bar k* close (STRICTLY post-survival -> zero -1R cheat!)
        if scratch_cfg is not None and bars_held == int(scratch_cfg.k_star):
            unreal_net_2t_r = (c_rel / rk) - c2_r
            if (
                unreal_net_2t_r <= float(scratch_cfg.unrealized_net_r_thr)
                and (best_fav / rk) < float(scratch_cfg.mfe_to_k_r_thr)
            ):
                nx = min(cur_i + 1, end_lim)
                raw_px = float(series.open[nx]) if cur_i + 1 <= end_lim else cm
                ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, nx, raw_px, side)
                final_exit_idx = ex_i
                final_exit_px = ex_px
                deferred_limit_lock = deferred_limit_lock or was_def
                exit_reason = "scratch_v61"
                triggered_scratch = True
                exited = True
                if record_stop_trace:
                    stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
                break

        # 5. 48-bar stagnant check -> next_open settlement (with C-05 deferral)
        if cfg.stagnant_bars > 0 and best_fav < cfg.stagnant_req_r * rk and bars_held >= cfg.stagnant_bars:
            nx = min(cur_i + 1, end_lim)
            raw_px = float(series.open[nx]) if cur_i + 1 <= end_lim else cm
            ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, nx, raw_px, side)
            final_exit_idx = ex_i
            final_exit_px = ex_px
            deferred_limit_lock = deferred_limit_lock or was_def
            exit_reason = "stagnant_no2r_48"
            exited = True
            if record_stop_trace:
                stop_trace.append((cur_i, active_sl_abs, active_sl_abs))
            break

        # 6. Causal StepBE + 3-ATR Chandelier ratchet (effective cur_i + 1 ONLY!)
        next_sl_rel = sl_rel
        next_stage = sl_stage
        if cfg.enable_step_be:
            if best_fav >= cfg.be_trigger_r * rk:
                be_offset = max(cfg.be_offset_r * rk, cfg.be_min_ticks * tick)
                if be_offset > next_sl_rel:
                    next_sl_rel = be_offset
                    next_stage = "be_lock"
                if breakeven_idx is None and next_sl_rel >= 0.0:
                    breakeven_idx = cur_i
            elif best_fav >= cfg.tighten_r * rk:
                cand_half = cfg.tighten_sl_r * rk
                if cand_half > next_sl_rel:
                    next_sl_rel = cand_half
                    if next_stage == "init":
                        next_stage = "tighten_035"

        at_cur = (
            float(atr_arr[cur_i])
            if (cur_i < len(atr_arr) and math.isfinite(float(atr_arr[cur_i])) and float(atr_arr[cur_i]) > 0.0)
            else 0.0
        )
        if best_fav >= cfg.trail_trigger_r * rk and at_cur > 0.0:
            cand_trail = best_fav - cfg.trail_atr_mult * at_cur
            if cand_trail > next_sl_rel:
                if breakeven_idx is None and cand_trail >= 0.0:
                    breakeven_idx = cur_i
                next_sl_rel = cand_trail
                next_stage = "trail_ch3"

        sl_rel = next_sl_rel
        sl_stage = next_stage
        if record_stop_trace:
            stop_trace.append((cur_i, active_sl_abs, entry_px + d * sl_rel))

    if not exited:
        # Forced natural settlement at last bar of contract / pre-2025 cutoff
        ex_i, ex_px, was_def = _defer_adverse_limit_lock_exit(series, end_lim, float(series.close[end_lim]), side)
        final_exit_idx = ex_i
        final_exit_px = ex_px
        deferred_limit_lock = deferred_limit_lock or was_def

    raw_0t_r = float(d * (final_exit_px - entry_px) / rk)
    net_1t_r = float(raw_0t_r - c1_r)
    net_2t_r = float(raw_0t_r - c2_r)
    is_true_sl = exit_reason in ("sl_normal", "sl_gap")
    sl_overshoot_r = max(0.0, (-raw_0t_r) - 1.0) if is_true_sl else 0.0

    out: dict[str, Any] = {
        "executed": True,
        "skip_reason": None,
        "entry_idx": int(entry_idx),
        "entry_px": float(entry_px),
        "entry_ts": int(series.open_ts[entry_idx]),
        "signal_open_ts": int(series.open_ts[t_idx]),
        "signal_close_ts": int(series.close_ts[t_idx]),
        "exit_idx": int(final_exit_idx),
        "exit_px": float(final_exit_px),
        "exit_ts": int(series.close_ts[final_exit_idx]),
        "breakeven_idx": int(breakeven_idx) if breakeven_idx is not None else None,
        "breakeven_close_ts": int(series.close_ts[breakeven_idx]) if breakeven_idx is not None else None,
        "bars_held": max(1, int(final_exit_idx - t_idx)),
        "init_sl_p": float(init_sl_abs),
        "final_sl_p": float(entry_px + d * sl_rel),
        "risk": float(rk),
        "stop_pct": float(rk / max(entry_px, 1e-12)),
        "stop_ticks": float(rk / tick),
        "cost_1t_r": float(c1_r),
        "cost_2t_r": float(c2_r),
        "raw_0t_r": raw_0t_r,
        "net_0t_r": raw_0t_r,
        "net_1t_r": net_1t_r,
        "net_2t_r": net_2t_r,
        "best_fav_r": float(best_fav / rk),
        "mfe_r": float(best_fav / rk),
        "mae_r": float(max_mae_r),
        "mfe_by_bar": mfe_by_bar,
        "mae_by_bar": mae_by_bar,
        "close_r_by_bar": close_r_by_bar,
        "exit_reason": exit_reason,
        "is_true_sl": bool(is_true_sl),
        "sl_overshoot_r": float(sl_overshoot_r),
        "triggered_scratch": bool(triggered_scratch),
        "deferred_limit_lock": bool(deferred_limit_lock),
        "subbar_incomplete": bool(subbar_incomplete_any),
    }
    if record_stop_trace:
        out["stop_trace"] = stop_trace
    return out


__all__ = [
    "VERSION",
    "StepBECh3Config",
    "ScratchV61Config",
    "compute_shadow_atr14",
    "simulate_step_be_ch3_causal",
    "simulate_step_be_ch3_tradable",
]
