"""Bar-walk & signal-path simulator absorbing `ADV-RT-EV03-01..05` while preserving 100% `LEGACY_COMPAT` parity.

Pure Python 3.9.6 standard library ONLY (exact `decimal.Decimal` arithmetic).
Advisories absorbed:
  - `ADV-RT-EV03-01`: Explicitly separates `sl_open_exact` (`bo == active_sl`, 0 overshoot) from
    strictly-positive `sl_gap_overshoot` (`overshoot_px > 0`) in EV30 unified mode; preserves
    `LEGACY_COMPAT` label mapping (`sl_gap_overshoot` for `bo <= active_sl`) when `legacy_compat_mode=True`.
  - `ADV-RT-EV03-02`: Supports exit-side adverse limit-lock deferral (`D1.2 §3.3.5`): when
    `defer_adverse_limit_lock_exit=True` and `limit_lock_dir[k] == -side`, stop/time/rollover exit
    defers to the first subsequent non-locked bar, holding risk/margin occupied until actual close
    (or flags `unsettled_limit_lock_at_cutoff=True` if locked through the segment end; NEVER zeros!).
  - `ADV-RT-EV03-04`: Tightens `5m` sub-bar slice strictly to `close_ts <= bar_close_ts` in EV30 unified mode
    (while `legacy_compat_mode=True` retains EV03's `<= bar_close_ts + 300` for exact bit-for-bit parity check).
"""
from __future__ import annotations

from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import (
    FEE_BUFFER_MULT,
    D10CostContract,
    assign_settlement_day_ids,
    quantize_price_to_tick,
    quantize_stop_dist_to_tick,
)

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200
HOLD_BARS_MAX = 48


def compute_causal_atr14_pure(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> List[Optional[float]]:
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n < 15:
        return out
    trs: List[Optional[float]] = [None] * n
    for i in range(1, n):
        hi, lo, pc = float(highs[i]), float(lows[i]), float(closes[i - 1])
        if hi == hi and lo == lo and pc == pc and hi > 0.0 and lo > 0.0 and pc > 0.0:
            trs[i] = max(hi - lo, abs(hi - pc), abs(lo - pc))
    win_sum = 0.0
    bad_cnt = 0
    for i in range(1, n):
        v = trs[i]
        if v is None:
            bad_cnt += 1
        else:
            win_sum += v
        if i > 14:
            old = trs[i - 14]
            if old is None:
                bad_cnt -= 1
            else:
                win_sum -= old
        if i >= 14 and bad_cnt == 0 and win_sum > 0.0:
            out[i] = win_sum / 14.0
    return out


def detect_limit_lock_dir_stdlib(
    open_ts: Sequence[int],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    tick: float,
) -> List[int]:
    n = len(closes)
    lock_dir = [0] * n
    if n == 0:
        return lock_dir
    sday = assign_settlement_day_ids(list(open_ts), enable_daily_calendar_fallback=False)
    tol = max(1e-12, 0.25 * float(tick))
    session_ref = float(closes[0])
    for i in range(1, n):
        new_day = sday[i] != sday[i - 1]
        if new_day:
            session_ref = float(closes[i - 1])
        hi, lo, ci, prev_c = float(highs[i]), float(lows[i]), float(closes[i]), float(closes[i - 1])
        if (hi - lo) > tol or ci <= 0.0 or session_ref <= 0.0 or prev_c <= 0.0:
            continue
        signed_sess = math.log(ci / session_ref)
        signed_gap = math.log(ci / prev_c)
        if abs(signed_sess) >= 0.035:
            lock_dir[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= 0.030:
            lock_dir[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and lock_dir[i - 1] != 0 and abs(ci - prev_c) <= tol:
            lock_dir[i] = lock_dir[i - 1]
    return lock_dir


def slice_5m_subbars(
    sub_5m: Optional[Dict[str, Sequence[Any]]],
    bar_open_ts: int,
    bar_close_ts: int,
    *,
    strict_close_le_bar_close: bool = True,
) -> List[Dict[str, Any]]:
    """Extract chronologically ordered `5m` sub-bars inside `[bar_open_ts, bar_close_ts]`.

    `ADV-RT-EV03-04`: `strict_close_le_bar_close=True` enforces `s_c[idx] <= bar_close_ts` strictly!
    """
    if sub_5m is None:
        return []
    s_o = sub_5m["open_ts"]
    s_c = sub_5m["close_ts"]
    n = len(s_o)
    if n == 0:
        return []
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi) // 2
        if int(s_o[mid]) < int(bar_open_ts):
            lo = mid + 1
        else:
            hi = mid
    close_slack = 0 if strict_close_le_bar_close else 300
    out: List[Dict[str, Any]] = []
    idx = lo
    while idx < n and int(s_o[idx]) < int(bar_close_ts):
        if int(s_c[idx]) <= int(bar_close_ts) + close_slack:
            out.append(
                {
                    "open_ts": int(s_o[idx]),
                    "close_ts": int(s_c[idx]),
                    "open": float(sub_5m["open"][idx]),
                    "high": float(sub_5m["high"][idx]),
                    "low": float(sub_5m["low"][idx]),
                    "close": float(sub_5m["close"][idx]),
                }
            )
        idx += 1
    return out


def walk_5m_dual_touch(
    sub_bars: Sequence[Dict[str, Any]],
    *,
    side: int,
    active_sl: Decimal,
    tp_price: Decimal,
    tick: Decimal,
) -> Dict[str, Any]:
    if not sub_bars:
        return {
            "resolution": "MISSING_5M_SUBBARS",
            "ambiguous_or_missing": True,
            "conservative_exit_px": active_sl,
            "conservative_reason": "sl_dual_touch_missing_5m_conservative",
            "conservative_exit_ts": None,
            "optimistic_exit_px": tp_price,
            "optimistic_reason": "tp_dual_touch_missing_5m_optimistic",
            "optimistic_exit_ts": None,
        }
    for sb in sub_bars:
        so = quantize_price_to_tick(sb["open"], tick)
        sh = quantize_price_to_tick(sb["high"], tick)
        sl_v = quantize_price_to_tick(sb["low"], tick)

        gap_sl = (side == 1 and so <= active_sl) or (side == -1 and so >= active_sl)
        gap_tp = (side == 1 and so >= tp_price) or (side == -1 and so <= tp_price)
        if gap_sl:
            return {
                "resolution": "RESOLVED_5M_SL_GAP_FIRST",
                "ambiguous_or_missing": False,
                "conservative_exit_px": so,
                "conservative_reason": "sl_gap_5m_resolved",
                "conservative_exit_ts": int(sb["close_ts"]),
                "optimistic_exit_px": so,
                "optimistic_reason": "sl_gap_5m_resolved",
                "optimistic_exit_ts": int(sb["close_ts"]),
            }
        if gap_tp:
            return {
                "resolution": "RESOLVED_5M_TP_GAP_FIRST",
                "ambiguous_or_missing": False,
                "conservative_exit_px": so,
                "conservative_reason": "tp_gap_5m_resolved",
                "conservative_exit_ts": int(sb["close_ts"]),
                "optimistic_exit_px": so,
                "optimistic_reason": "tp_gap_5m_resolved",
                "optimistic_exit_ts": int(sb["close_ts"]),
            }
        hit_sl = (side == 1 and sl_v <= active_sl) or (side == -1 and sh >= active_sl)
        hit_tp = (side == 1 and sh >= tp_price) or (side == -1 and sl_v <= tp_price)
        if hit_sl and not hit_tp:
            return {
                "resolution": "RESOLVED_5M_SL_FIRST",
                "ambiguous_or_missing": False,
                "conservative_exit_px": active_sl,
                "conservative_reason": "sl_5m_resolved",
                "conservative_exit_ts": int(sb["close_ts"]),
                "optimistic_exit_px": active_sl,
                "optimistic_reason": "sl_5m_resolved",
                "optimistic_exit_ts": int(sb["close_ts"]),
            }
        if hit_tp and not hit_sl:
            return {
                "resolution": "RESOLVED_5M_TP_FIRST",
                "ambiguous_or_missing": False,
                "conservative_exit_px": tp_price,
                "conservative_reason": "tp_5m_resolved",
                "conservative_exit_ts": int(sb["close_ts"]),
                "optimistic_exit_px": tp_price,
                "optimistic_reason": "tp_5m_resolved",
                "optimistic_exit_ts": int(sb["close_ts"]),
            }
        if hit_sl and hit_tp:
            return {
                "resolution": "AMBIGUOUS_SINGLE_5M_BAR",
                "ambiguous_or_missing": True,
                "conservative_exit_px": active_sl,
                "conservative_reason": "sl_dual_touch_5m_ambig_conservative",
                "conservative_exit_ts": int(sb["close_ts"]),
                "optimistic_exit_px": tp_price,
                "optimistic_reason": "tp_dual_touch_5m_ambig_optimistic",
                "optimistic_exit_ts": int(sb["close_ts"]),
            }
    return {
        "resolution": "MISSING_5M_SUBBARS",
        "ambiguous_or_missing": True,
        "conservative_exit_px": active_sl,
        "conservative_reason": "sl_dual_touch_missing_5m_conservative",
        "conservative_exit_ts": None,
        "optimistic_exit_px": tp_price,
        "optimistic_reason": "tp_dual_touch_missing_5m_optimistic",
        "optimistic_exit_ts": None,
    }


def simulate_signal_path_on_segment(
    *,
    event_uid: str,
    symbol: str,
    contract_id: str,
    segment_key: str,
    timeframe: str,
    side: int,
    bar_idx: int,
    signal_open_ts: int,
    signal_close_ts: int,
    natural_wave_id: str,
    series: Dict[str, Any],
    sub_5m: Optional[Dict[str, Sequence[Any]]],
    cost_spec: D10CostContract,
    dom_end_excl_ts: int,
    legacy_compat_mode: bool = True,
    defer_adverse_limit_lock_exit: bool = False,
) -> Dict[str, Any]:
    """Simulate a signal's real-contract execution trajectory.

    - When `legacy_compat_mode=True` and `defer_adverse_limit_lock_exit=False`:
      100% bit-for-bit parity with EV03 (`02b`).
    - When `legacy_compat_mode=False`:
      - `ADV-RT-EV03-01`: distinguishes `sl_open_exact` (`bo == active_sl`) vs `sl_gap_overshoot` (`overshoot_px > 0`).
      - `ADV-RT-EV03-02`: when `defer_adverse_limit_lock_exit=True`, defers exit across adverse limit-lock bars
        (`limit_lock_dir[k] == -side`) to the first subsequent bar that is not adversely locked (`D1.2 §3.3.5`).
      - `ADV-RT-EV03-04`: `5m` sub-bar slice strictly `<= bar_close_ts`.
    """
    n = len(series["open_ts"])
    atr14_val = series["atr14"][bar_idx] if (0 <= bar_idx < n) else None

    base_rec: Dict[str, Any] = {
        "event_uid": event_uid,
        "symbol": symbol,
        "contract_id": contract_id,
        "segment_key": segment_key,
        "timeframe": timeframe,
        "side": int(side),
        "bar_idx": int(bar_idx),
        "signal_open_ts": int(signal_open_ts),
        "signal_close_ts": int(signal_close_ts),
        "natural_wave_id": natural_wave_id,
        "tick": str(cost_spec.tick),
        "mult": str(cost_spec.multiplier),
        "provisional_3rd_fee": cost_spec.provisional_3rd_fee,
    }

    if atr14_val is None or not (atr14_val > 0.0):
        base_rec.update({"signal_fillable": False, "signal_reject_reason": "REJ_MISSING_CAUSAL_ATR14"})
        return base_rec

    entry_idx = bar_idx + 1
    if (
        entry_idx >= n
        or int(series["open_ts"][entry_idx]) >= int(dom_end_excl_ts)
        or int(series["close_ts"][entry_idx]) >= D_CUTOFF_SHANGHAI_EXCLUSIVE
    ):
        base_rec.update({"signal_fillable": False, "signal_reject_reason": "REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR"})
        return base_rec

    last_dom_idx = entry_idx
    while (
        last_dom_idx + 1 < n
        and int(series["open_ts"][last_dom_idx + 1]) < int(dom_end_excl_ts)
        and int(series["close_ts"][last_dom_idx + 1]) < D_CUTOFF_SHANGHAI_EXCLUSIVE
    ):
        last_dom_idx += 1

    if entry_idx == last_dom_idx:
        base_rec.update({"signal_fillable": False, "signal_reject_reason": "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY"})
        return base_rec

    if int(series["limit_lock_dir"][entry_idx]) == int(side):
        base_rec.update({"signal_fillable": False, "signal_reject_reason": "REJ_ENTRY_LIMIT_LOCK"})
        return base_rec

    tick = cost_spec.tick
    entry_px = quantize_price_to_tick(series["open"][entry_idx], tick)
    stop_dist = quantize_stop_dist_to_tick(1.5 * float(atr14_val), tick, min_ticks=2)
    tp_dist = Decimal("2") * stop_dist
    init_sl = (entry_px - stop_dist) if side == 1 else (entry_px + stop_dist)
    tp_px = (entry_px + tp_dist) if side == 1 else (entry_px - tp_dist)
    be_trigger_px = (entry_px + stop_dist) if side == 1 else (entry_px - stop_dist)
    be_sl_px = (entry_px + tick) if side == 1 else (entry_px - tick)

    max_hold_idx = min(entry_idx + HOLD_BARS_MAX, last_dom_idx)
    active_sl = init_sl
    be_armed_bar_idx: Optional[int] = None
    be_effective_bar_idx: Optional[int] = None
    be_effective_ts: Optional[int] = None

    exit_idx = max_hold_idx
    exit_px = quantize_price_to_tick(series["close"][max_hold_idx], tick)
    exit_reason = "forced_rollover_old_contract" if max_hold_idx == last_dom_idx else "time_48_bars"
    exit_ts = int(series["close_ts"][max_hold_idx])

    opt_exit_px = exit_px
    opt_exit_reason = exit_reason
    opt_exit_ts = exit_ts
    dual_touch_triggered = False
    dual_touch_ambig = False
    gap_overshoot_ticks = Decimal("0")
    sl_open_exact_flag = False
    deferred_exit_bars = 0
    deferred_exit_pending_reason: Optional[str] = None
    unsettled_limit_lock_at_cutoff = False
    strict_5m = not legacy_compat_mode

    def _finish_deferred_exit_at(k_idx: int, reason_prefix: str) -> None:
        nonlocal exit_idx, exit_px, exit_ts, exit_reason, opt_exit_px, opt_exit_reason, opt_exit_ts
        bo_k = quantize_price_to_tick(series["open"][k_idx], tick)
        exit_idx = k_idx
        exit_px = bo_k
        exit_ts = int(series["open_ts"][k_idx])
        exit_reason = reason_prefix + "_after_limit_lock_defer"
        opt_exit_px = bo_k
        opt_exit_reason = exit_reason
        opt_exit_ts = exit_ts

    walk_end = last_dom_idx if defer_adverse_limit_lock_exit else max_hold_idx
    for k in range(entry_idx, walk_end + 1):
        bo = quantize_price_to_tick(series["open"][k], tick)
        bh = quantize_price_to_tick(series["high"][k], tick)
        bl = quantize_price_to_tick(series["low"][k], tick)
        b_open_ts = int(series["open_ts"][k])
        b_close_ts = int(series["close_ts"][k])
        adverse_locked = int(series["limit_lock_dir"][k]) == (-int(side))

        # If a prior bar triggered an exit that was deferred by adverse limit-lock (`ADV-RT-EV03-02`)
        if deferred_exit_pending_reason is not None:
            if adverse_locked:
                deferred_exit_bars += 1
                if k == walk_end:
                    # Locked all the way to segment end -> record unsettled flag, exit at terminal mark
                    unsettled_limit_lock_at_cutoff = True
                    exit_idx = k
                    exit_px = quantize_price_to_tick(series["close"][k], tick)
                    exit_ts = b_close_ts
                    exit_reason = "unsettled_adverse_limit_lock_at_cutoff"
                    opt_exit_px = exit_px
                    opt_exit_reason = exit_reason
                    opt_exit_ts = exit_ts
                continue
            _finish_deferred_exit_at(k, deferred_exit_pending_reason)
            overshoot_px = (active_sl - exit_px) if side == 1 else (exit_px - active_sl)
            if overshoot_px > Decimal("0"):
                gap_overshoot_ticks = overshoot_px / tick
            break

        if k > max_hold_idx:
            break

        # 1. Gap open at/beyond ALREADY-ACTIVE stop (k > entry_idx)
        if k > entry_idx:
            gap_sl_hit = (side == 1 and bo <= active_sl) or (side == -1 and bo >= active_sl)
            if gap_sl_hit:
                if defer_adverse_limit_lock_exit and adverse_locked:
                    deferred_exit_pending_reason = "sl_gap"
                    deferred_exit_bars += 1
                    if k == walk_end:
                        unsettled_limit_lock_at_cutoff = True
                        exit_idx = k
                        exit_px = quantize_price_to_tick(series["close"][k], tick)
                        exit_ts = b_close_ts
                        exit_reason = "unsettled_adverse_limit_lock_at_cutoff"
                        opt_exit_px, opt_exit_reason, opt_exit_ts = exit_px, exit_reason, exit_ts
                    continue
                exit_idx = k
                exit_px = bo
                exit_ts = b_open_ts
                overshoot_px = (active_sl - bo) if side == 1 else (bo - active_sl)
                if overshoot_px == Decimal("0"):
                    sl_open_exact_flag = True
                    exit_reason = "sl_gap_overshoot" if legacy_compat_mode else "sl_open_exact"
                else:
                    gap_overshoot_ticks = overshoot_px / tick
                    exit_reason = "sl_gap_overshoot"
                opt_exit_px = bo
                opt_exit_reason = exit_reason
                opt_exit_ts = b_open_ts
                break

            gap_tp_hit = (side == 1 and bo >= tp_px) or (side == -1 and bo <= tp_px)
            if gap_tp_hit:
                exit_idx = k
                exit_px = bo
                exit_ts = b_open_ts
                exit_reason = "tp_gap_open"
                opt_exit_px = bo
                opt_exit_reason = "tp_gap_open"
                opt_exit_ts = b_open_ts
                break

        hit_sl = (side == 1 and bl <= active_sl) or (side == -1 and bh >= active_sl)
        hit_tp = (side == 1 and bh >= tp_px) or (side == -1 and bl <= tp_px)
        hit_be_trigger = (side == 1 and bh >= be_trigger_px) or (side == -1 and bl <= be_trigger_px)

        if hit_sl and hit_tp:
            dual_touch_triggered = True
            s5 = slice_5m_subbars(sub_5m, b_open_ts, b_close_ts, strict_close_le_bar_close=strict_5m)
            dt_res = walk_5m_dual_touch(s5, side=side, active_sl=active_sl, tp_price=tp_px, tick=tick)
            dual_touch_ambig = bool(dt_res["ambiguous_or_missing"])
            if defer_adverse_limit_lock_exit and adverse_locked and dt_res["conservative_reason"].startswith("sl_"):
                deferred_exit_pending_reason = "sl_dual_touch"
                deferred_exit_bars += 1
                continue
            exit_idx = k
            exit_px = dt_res["conservative_exit_px"]
            exit_reason = dt_res["conservative_reason"]
            exit_ts = int(dt_res["conservative_exit_ts"]) if dt_res["conservative_exit_ts"] is not None else b_close_ts
            opt_exit_px = dt_res["optimistic_exit_px"]
            opt_exit_reason = dt_res["optimistic_reason"]
            opt_exit_ts = int(dt_res["optimistic_exit_ts"]) if dt_res["optimistic_exit_ts"] is not None else b_close_ts
            break

        if hit_sl:
            if defer_adverse_limit_lock_exit and adverse_locked:
                deferred_exit_pending_reason = "sl_intrabar"
                deferred_exit_bars += 1
                if k == walk_end:
                    unsettled_limit_lock_at_cutoff = True
                    exit_idx = k
                    exit_px = quantize_price_to_tick(series["close"][k], tick)
                    exit_ts = b_close_ts
                    exit_reason = "unsettled_adverse_limit_lock_at_cutoff"
                    opt_exit_px, opt_exit_reason, opt_exit_ts = exit_px, exit_reason, exit_ts
                continue
            exit_idx = k
            exit_px = active_sl
            exit_reason = (
                "sl_breakeven_protective"
                if (be_effective_bar_idx is not None and k >= be_effective_bar_idx)
                else "sl_initial"
            )
            exit_ts = b_close_ts
            opt_exit_px = exit_px
            opt_exit_reason = exit_reason
            opt_exit_ts = exit_ts
            break

        if hit_tp:
            exit_idx = k
            exit_px = tp_px
            exit_reason = "tp_2r_limit"
            exit_ts = b_close_ts
            opt_exit_px = exit_px
            opt_exit_reason = exit_reason
            opt_exit_ts = exit_ts
            break

        if k == max_hold_idx and defer_adverse_limit_lock_exit and adverse_locked:
            deferred_exit_pending_reason = "forced_rollover" if max_hold_idx == last_dom_idx else "time_48_bars"
            deferred_exit_bars += 1
            if k == walk_end:
                unsettled_limit_lock_at_cutoff = True
                exit_idx = k
                exit_px = quantize_price_to_tick(series["close"][k], tick)
                exit_ts = b_close_ts
                exit_reason = "unsettled_adverse_limit_lock_at_cutoff"
                opt_exit_px, opt_exit_reason, opt_exit_ts = exit_px, exit_reason, exit_ts
            continue

        if be_armed_bar_idx is None and hit_be_trigger:
            be_armed_bar_idx = k
            be_effective_bar_idx = k + 1
            if k + 1 < n:
                be_effective_ts = int(series["open_ts"][k + 1])
            active_sl = be_sl_px

    entry_sday = int(series["settlement_day_ids"][entry_idx])
    exit_sday = int(series["settlement_day_ids"][exit_idx])
    is_close_today = entry_sday == exit_sday
    fee_mode = "CLOSE_TODAY" if is_close_today else "CLOSE_OVERNIGHT"

    sig_gross_1lot = Decimal(side) * (exit_px - entry_px) * cost_spec.multiplier
    sig_open_fee_1lot = cost_spec.open_fee_cny(1, FEE_BUFFER_MULT)
    sig_close_fee_1lot = cost_spec.close_fee_cny(1, is_close_today, FEE_BUFFER_MULT)
    sig_slip_1lot_1t = cost_spec.slippage_cny(1, 1)
    sig_net_1lot_1t = sig_gross_1lot - sig_open_fee_1lot - sig_close_fee_1lot - sig_slip_1lot_1t

    base_rec.update(
        {
            "signal_fillable": True,
            "signal_reject_reason": None,
            "entry_idx": entry_idx,
            "exit_idx": exit_idx,
            "entry_open_ts": int(series["open_ts"][entry_idx]),
            "entry_close_ts": int(series["close_ts"][entry_idx]),
            "exit_ts": int(exit_ts),
            "exit_bar_close_ts": int(series["close_ts"][exit_idx]),
            "entry_px_raw": str(entry_px),
            "exit_px_raw": str(exit_px),
            "opt_exit_px_raw": str(opt_exit_px),
            "stop_dist_px": str(stop_dist),
            "init_sl_px": str(init_sl),
            "tp_px": str(tp_px),
            "exit_reason": exit_reason,
            "opt_exit_reason": opt_exit_reason,
            "entry_sday": entry_sday,
            "exit_sday": exit_sday,
            "is_close_today": is_close_today,
            "fee_mode": fee_mode,
            "be_armed_bar_idx": be_armed_bar_idx,
            "be_effective_bar_idx": be_effective_bar_idx,
            "be_effective_ts": be_effective_ts,
            "dual_touch_triggered": dual_touch_triggered,
            "dual_touch_ambig": dual_touch_ambig,
            "gap_overshoot_ticks": str(gap_overshoot_ticks),
            "sl_open_exact_flag": sl_open_exact_flag,
            "deferred_exit_bars": deferred_exit_bars,
            "unsettled_limit_lock_at_cutoff": unsettled_limit_lock_at_cutoff,
            "sig_1lot_gross_pnl_cny": str(sig_gross_1lot),
            "sig_1lot_net_pnl_1t_cny": str(sig_net_1lot_1t),
        }
    )
    return base_rec
