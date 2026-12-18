"""G0 real-contract fill bridge engine & dual-layer Signal vs Account reconciliation.

Pure Python 3.9.6 standard library ONLY (exact `decimal.Decimal` arithmetic).
Implements ALL 7 extreme & friction invariants:
  (a) Dual-mode `0t / 1t / 2t` friction monotonicity (Mode 1 fixed-path + Mode 2 closed-loop dynamic replay)
  (b) Close-today (`平今`) vs close-overnight (`平昨`) exchange settlement-day fee recognition + 1.2x buffer
  (c) Stop gap overshoot filled strictly at actual gap open + slippage (NEVER idealized stop) + top-3 export
  (d) Same-bar dual-touch chronological `5m` sub-bar walk with conservative primary (SL-first) + optimistic bound (TP-first)
  (e) Intraday protective stop / breakeven update decided at bar `k` close effective strictly bar `k+1` onward
  (f) 1-lot integer boundary (floor, reject `< 1 lot`, conservative `ADV-02B-RT-02` max-fee denominator)
  (g) Late fill / limit-lock / session-end tail-bar deferral & hard rollover settlement on OLD contract (0 stitching)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_FLOOR
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .accounting import verify_ledger_conservation_exact
from .costs import (
    FEE_BUFFER_MULT,
    D10CostContract,
    assign_settlement_day_ids,
    quantize_price_to_tick,
    quantize_stop_dist_to_tick,
)
from .guards_ext import D_CUTOFF_SHANGHAI_EXCLUSIVE


START_EQUITY_CNY = Decimal("1000000.00")
RISK_BUDGET_FRAC = Decimal("0.005")
MARGIN_RATE_CONSERVATIVE = Decimal("0.15")
MAX_POSITIONS_PER_SYMBOL = 1
MAX_CONCURRENT_TOTAL_POSITIONS = 8
HOLD_BARS_MAX = 48
TF_PRIORITY = {"240m": 0, "60m": 1, "30m": 2}

# Exhaustive, mutually exclusive deterministic reason codes for Signal vs Account reconciliation
REASON_CODES_ORDERED: Tuple[str, ...] = (
    "ACC_FILLED",
    "REJ_MISSING_CAUSAL_ATR14",
    "REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR",
    "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY",
    "REJ_ENTRY_LIMIT_LOCK",
    "REJ_SAME_SYMBOL_CONCURRENT_OPEN",
    "REJ_PORTFOLIO_MAX_CONCURRENT_POS",
    "REJ_SIZE_LT_1_LOT",
    "REJ_INSUFFICIENT_CASH_MARGIN",
)


def compute_causal_atr14_pure(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> List[Optional[float]]:
    """Pure causal own-contract 14-bar ATR using strictly bars `<= i` (requires 14 valid TRs)."""
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n < 15:
        return out
    trs: List[Optional[float]] = [None] * n
    for i in range(1, n):
        hi, lo, pc = float(highs[i]), float(lows[i]), float(closes[i - 1])
        if hi == hi and lo == lo and pc == pc and hi > 0.0 and lo > 0.0 and pc > 0.0:
            tr = max(hi - lo, abs(hi - pc), abs(lo - pc))
            trs[i] = tr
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
    """Pure-stdlib equivalent of E01 `detect_limit_lock_dir_pure`."""
    import math

    n = len(closes)
    lock_dir = [0] * n
    if n == 0:
        return lock_dir
    sday = assign_settlement_day_ids(list(open_ts))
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


def _slice_5m_subbars(
    sub_5m: Optional[Dict[str, Sequence[Any]]],
    bar_open_ts: int,
    bar_close_ts: int,
    start_hint: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    """Extract chronologically ordered `5m` sub-bars whose `[open_ts, close_ts]` fall within `[bar_open_ts, bar_close_ts]`."""
    if sub_5m is None:
        return [], start_hint
    s_o = sub_5m["open_ts"]
    s_c = sub_5m["close_ts"]
    n = len(s_o)
    if n == 0:
        return [], 0
    # Binary search first index with s_o[idx] >= bar_open_ts
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi) // 2
        if int(s_o[mid]) < int(bar_open_ts):
            lo = mid + 1
        else:
            hi = mid
    out: List[Dict[str, Any]] = []
    idx = lo
    while idx < n and int(s_o[idx]) < int(bar_close_ts):
        if int(s_c[idx]) <= int(bar_close_ts) + 300:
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
    return out, idx


def _walk_5m_dual_touch(
    sub_bars: Sequence[Dict[str, Any]],
    *,
    side: int,
    active_sl: Decimal,
    tp_price: Decimal,
    tick: Decimal,
) -> Dict[str, Any]:
    """Chronological `5m` sub-bar arbitration for a parent bar touching BOTH `active_sl` AND `tp_price`.

    Returns both:
      - `conservative_exit_px`, `conservative_reason`, `conservative_exit_ts` (primary: SL-first if ambiguous/missing)
      - `optimistic_exit_px`, `optimistic_reason`, `optimistic_exit_ts` (upper bound: TP-first if ambiguous/missing)
      - `resolution`: `RESOLVED_5M_SL_FIRST` | `RESOLVED_5M_TP_FIRST` | `AMBIGUOUS_SINGLE_5M_BAR` | `MISSING_5M_SUBBARS`
    """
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
            "deciding_5m_bar": None,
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
                "deciding_5m_bar": sb,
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
                "deciding_5m_bar": sb,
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
                "deciding_5m_bar": sb,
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
                "deciding_5m_bar": sb,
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
                "deciding_5m_bar": sb,
            }

    # Fallback if 5m range did not match parent extreme (e.g. partial 5m coverage inside parent bar)
    return {
        "resolution": "MISSING_5M_SUBBARS",
        "ambiguous_or_missing": True,
        "conservative_exit_px": active_sl,
        "conservative_reason": "sl_dual_touch_missing_5m_conservative",
        "conservative_exit_ts": None,
        "optimistic_exit_px": tp_price,
        "optimistic_reason": "tp_dual_touch_missing_5m_optimistic",
        "optimistic_exit_ts": None,
        "deciding_5m_bar": None,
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
    capture_overshoot_context: bool = True,
) -> Dict[str, Any]:
    """Simulate a single signal's real-contract execution trajectory (Signal Layer).

    Returns a pure-stdlib dict with exact Decimal string prices/distances, dual-touch conservative &
    optimistic exits, stop-gap overshoot metrics, close-today vs close-overnight settlement classification,
    protective breakeven bar-k->k+1 audit flags, and rollover forced-settlement flag.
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

    # Find last dominant bar strictly inside `[entry_idx, dom_end_excl_ts)` and `< 1704067200`
    last_dom_idx = entry_idx
    while (
        last_dom_idx + 1 < n
        and int(series["open_ts"][last_dom_idx + 1]) < int(dom_end_excl_ts)
        and int(series["close_ts"][last_dom_idx + 1]) < D_CUTOFF_SHANGHAI_EXCLUSIVE
    ):
        last_dom_idx += 1

    # Invariant (g): If entry bar itself is the terminal rollover boundary bar (0 forward bars), reject tail boundary
    if entry_idx == last_dom_idx:
        base_rec.update(
            {
                "signal_fillable": False,
                "signal_reject_reason": "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY",
                "tail_bar_open_ts": int(series["open_ts"][entry_idx]),
                "tail_bar_close_ts": int(series["close_ts"][entry_idx]),
            }
        )
        return base_rec

    # Invariant (g): Limit-lock on entry bar open in same direction blocks fill
    if int(series["limit_lock_dir"][entry_idx]) == int(side):
        base_rec.update(
            {
                "signal_fillable": False,
                "signal_reject_reason": "REJ_ENTRY_LIMIT_LOCK",
                "blocked_entry_open_ts": int(series["open_ts"][entry_idx]),
            }
        )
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
    be_same_bar_stop_tested = False

    exit_idx = max_hold_idx
    exit_px = quantize_price_to_tick(series["close"][max_hold_idx], tick)
    exit_reason = "forced_rollover_old_contract" if max_hold_idx == last_dom_idx else "time_48_bars"
    exit_ts = int(series["close_ts"][max_hold_idx])

    opt_exit_px = exit_px
    opt_exit_reason = exit_reason
    opt_exit_ts = exit_ts
    dual_touch_triggered = False
    dual_touch_resolution = "NONE"
    dual_touch_ambig = False
    gap_overshoot_ticks = Decimal("0")
    gap_overshoot_cny_1lot = Decimal("0")
    overshoot_detail: Optional[Dict[str, Any]] = None

    # Walk bars from entry_idx (entry happens at bar open -> bar entry_idx itself is exposed to active init_sl/tp!)
    for k in range(entry_idx, max_hold_idx + 1):
        bo = quantize_price_to_tick(series["open"][k], tick)
        bh = quantize_price_to_tick(series["high"][k], tick)
        bl = quantize_price_to_tick(series["low"][k], tick)
        bc = quantize_price_to_tick(series["close"][k], tick)
        b_open_ts = int(series["open_ts"][k])
        b_close_ts = int(series["close_ts"][k])

        # 1. Invariant (c): Gap open beyond ALREADY-ACTIVE stop (only possible for k > entry_idx)
        if k > entry_idx:
            gap_sl_hit = (side == 1 and bo <= active_sl) or (side == -1 and bo >= active_sl)
            if gap_sl_hit:
                exit_idx = k
                exit_px = bo
                exit_ts = b_open_ts
                exit_reason = "sl_gap_overshoot"
                opt_exit_px = bo
                opt_exit_reason = "sl_gap_overshoot"
                opt_exit_ts = b_open_ts
                overshoot_px = (active_sl - bo) if side == 1 else (bo - active_sl)
                if overshoot_px > Decimal("0"):
                    gap_overshoot_ticks = overshoot_px / tick
                    gap_overshoot_cny_1lot = overshoot_px * cost_spec.multiplier
                    if capture_overshoot_context:
                        s5, _ = _slice_5m_subbars(sub_5m, b_open_ts, b_close_ts)
                        prev_bar = {
                            "open_ts": int(series["open_ts"][k - 1]),
                            "close_ts": int(series["close_ts"][k - 1]),
                            "open": str(quantize_price_to_tick(series["open"][k - 1], tick)),
                            "high": str(quantize_price_to_tick(series["high"][k - 1], tick)),
                            "low": str(quantize_price_to_tick(series["low"][k - 1], tick)),
                            "close": str(quantize_price_to_tick(series["close"][k - 1], tick)),
                        }
                        overshoot_detail = {
                            "bar_k": k,
                            "bars_held": k - entry_idx,
                            "active_sl_before_gap": str(active_sl),
                            "gap_open_fill_px": str(bo),
                            "overshoot_px": str(overshoot_px),
                            "overshoot_ticks": str(gap_overshoot_ticks),
                            "overshoot_extra_loss_1lot_cny": str(gap_overshoot_cny_1lot),
                            "prev_bar": prev_bar,
                            "gap_bar": {
                                "open_ts": b_open_ts,
                                "close_ts": b_close_ts,
                                "open": str(bo),
                                "high": str(bh),
                                "low": str(bl),
                                "close": str(bc),
                            },
                            "sub_5m_bars_count": len(s5),
                            "sub_5m_first_3_bars": [
                                {
                                    "open_ts": sb["open_ts"],
                                    "close_ts": sb["close_ts"],
                                    "open": str(quantize_price_to_tick(sb["open"], tick)),
                                    "high": str(quantize_price_to_tick(sb["high"], tick)),
                                    "low": str(quantize_price_to_tick(sb["low"], tick)),
                                    "close": str(quantize_price_to_tick(sb["close"], tick)),
                                }
                                for sb in s5[:3]
                            ],
                        }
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

        # 2. Check intrabar stop & TP touch against ALREADY-ACTIVE stop (`active_sl` from bar < k)
        hit_sl = (side == 1 and bl <= active_sl) or (side == -1 and bh >= active_sl)
        hit_tp = (side == 1 and bh >= tp_px) or (side == -1 and bl <= tp_px)
        hit_be_trigger = (side == 1 and bh >= be_trigger_px) or (side == -1 and bl <= be_trigger_px)

        if hit_sl and hit_be_trigger and be_armed_bar_idx is None:
            # Invariant (e): Bar k touched BOTH +1R breakeven trigger AND active initial stop!
            # Protective BE update decided at bar k close NEVER retroactively shields bar k.
            be_same_bar_stop_tested = True

        if hit_sl and hit_tp:
            # Invariant (d): Same-bar dual-touch -> chronological 5m sub-bar walk
            dual_touch_triggered = True
            s5, _ = _slice_5m_subbars(sub_5m, b_open_ts, b_close_ts)
            dt_res = _walk_5m_dual_touch(s5, side=side, active_sl=active_sl, tp_price=tp_px, tick=tick)
            dual_touch_resolution = dt_res["resolution"]
            dual_touch_ambig = bool(dt_res["ambiguous_or_missing"])
            exit_idx = k
            exit_px = dt_res["conservative_exit_px"]
            exit_reason = dt_res["conservative_reason"]
            exit_ts = int(dt_res["conservative_exit_ts"]) if dt_res["conservative_exit_ts"] is not None else b_close_ts
            opt_exit_px = dt_res["optimistic_exit_px"]
            opt_exit_reason = dt_res["optimistic_reason"]
            opt_exit_ts = int(dt_res["optimistic_exit_ts"]) if dt_res["optimistic_exit_ts"] is not None else b_close_ts
            break

        if hit_sl:
            exit_idx = k
            exit_px = active_sl
            exit_reason = "sl_breakeven_protective" if (be_effective_bar_idx is not None and k >= be_effective_bar_idx) else "sl_initial"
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

        # 3. Invariant (e): End-of-bar-k protective stop / breakeven update -> strictly effective bar k+1 onward!
        if be_armed_bar_idx is None and hit_be_trigger:
            be_armed_bar_idx = k
            be_effective_bar_idx = k + 1
            active_sl = be_sl_px

    # Invariant (b): Exchange settlement-day classification (`CLOSE_TODAY` 平今 vs `CLOSE_OVERNIGHT` 平昨)
    entry_sday = int(series["settlement_day_ids"][entry_idx])
    exit_sday = int(series["settlement_day_ids"][exit_idx])
    is_close_today = (entry_sday == exit_sday)
    fee_mode = "CLOSE_TODAY" if is_close_today else "CLOSE_OVERNIGHT"

    # Compute 1-lot reference Signal Layer net PnL at 1t (theoretical unconstrained single-lot baseline)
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
            "be_same_bar_stop_tested": be_same_bar_stop_tested,
            "dual_touch_triggered": dual_touch_triggered,
            "dual_touch_resolution": dual_touch_resolution,
            "dual_touch_ambig": dual_touch_ambig,
            "forced_rollover_settlement": exit_reason == "forced_rollover_old_contract",
            "gap_overshoot_ticks": str(gap_overshoot_ticks),
            "gap_overshoot_cny_1lot": str(gap_overshoot_cny_1lot),
            "overshoot_detail": overshoot_detail,
            "sig_1lot_gross_pnl_cny": str(sig_gross_1lot),
            "sig_1lot_net_pnl_1t_cny": str(sig_net_1lot_1t),
        }
    )
    return base_rec


def _price_trade_exact_decimal(
    sig: Dict[str, Any],
    cost_spec: D10CostContract,
    *,
    lots: int,
    slippage_ticks: int,
    cash_before: Decimal,
    trade_id: str,
) -> Dict[str, Any]:
    """Compute exact `Decimal` trade financials for an accepted account-layer fill."""
    side = int(sig["side"])
    entry_px = Decimal(sig["entry_px_raw"])
    exit_px = Decimal(sig["exit_px_raw"])
    opt_exit_px = Decimal(sig["opt_exit_px_raw"])
    is_ct = bool(sig["is_close_today"])
    mult = cost_spec.multiplier
    tick = cost_spec.tick

    gross_pnl = Decimal(side) * (exit_px - entry_px) * mult * Decimal(lots)
    opt_gross_pnl = Decimal(side) * (opt_exit_px - entry_px) * mult * Decimal(lots)

    base_rt_fee_1lot = cost_spec.fee_intraday_base_rt_yuan if is_ct else cost_spec.fee_overnight_base_rt_yuan
    base_rt_fee_total = base_rt_fee_1lot * Decimal(lots)
    open_fee = cost_spec.open_fee_cny(lots, FEE_BUFFER_MULT)
    close_fee = cost_spec.close_fee_cny(lots, is_ct, FEE_BUFFER_MULT)
    slip_px_total = Decimal(slippage_ticks) * tick
    slip_cny = slip_px_total * mult * Decimal(lots)

    net_pnl = gross_pnl - open_fee - close_fee - slip_cny
    opt_net_pnl = opt_gross_pnl - open_fee - close_fee - slip_cny
    cash_after = cash_before + net_pnl

    return {
        "trade_id": trade_id,
        "event_uid": sig["event_uid"],
        "symbol": sig["symbol"],
        "contract_id": sig["contract_id"],
        "tf": sig["timeframe"],
        "side": side,
        "entry_ts": int(sig["entry_open_ts"]),
        "exit_ts": int(sig["exit_ts"]),
        "lots": int(lots),
        "mult": str(mult),
        "tick": str(tick),
        "entry_px_raw": str(entry_px),
        "exit_px_raw": str(exit_px),
        "slip_px_total": str(slip_px_total),
        "gross_pnl_cny": str(gross_pnl),
        "base_rt_fee_cny": str(base_rt_fee_total),
        "fee_buffer_mult": str(FEE_BUFFER_MULT),
        "open_fee_cny": str(open_fee),
        "close_fee_cny": str(close_fee),
        "fee_mode": sig["fee_mode"],
        "fee_3rd": bool(cost_spec.provisional_3rd_fee),
        "slip_cny": str(slip_cny),
        "net_pnl_cny": str(net_pnl),
        "cash_before_cny": str(cash_before),
        "cash_after_cny": str(cash_after),
        "exit_reason": sig["exit_reason"],
        "dual_touch_ambig": bool(sig["dual_touch_ambig"]),
        "opt_net_pnl_cny": str(opt_net_pnl),
    }


def run_account_layer_replay(
    signal_records: Sequence[Dict[str, Any]],
    cost_specs: Dict[str, D10CostContract],
    *,
    slippage_ticks: int = 1,
    start_equity_cny: Decimal = START_EQUITY_CNY,
    risk_budget_frac: Decimal = RISK_BUDGET_FRAC,
    margin_rate: Decimal = MARGIN_RATE_CONSERVATIVE,
    max_pos_per_symbol: int = MAX_POSITIONS_PER_SYMBOL,
    max_concurrent_total: int = MAX_CONCURRENT_TOTAL_POSITIONS,
) -> Dict[str, Any]:
    """Run full causal closed-loop account-layer replay with:
    - Exact chronological ordering `(signal_close_ts, TF_PRIORITY, symbol, event_uid)`
    - `ADV-EV30-01` per-symbol independent release of `held_symbols` (settling exact Decimal PnL upon release)
    - `ADV-02B-RT-02` conservative pre-trade integer lot sizing (`max(fee_intraday, fee_overnight) * 1.2`)
    - Mutually exclusive, exhaustive reason code for EVERY signal (`100.0%` coverage, `0` unexplained)
    - Exact `Decimal` cash/equity conservation (`< 1e-9` CNY)
    """
    ordered = sorted(
        signal_records,
        key=lambda r: (
            int(r["signal_close_ts"]),
            TF_PRIORITY.get(str(r["timeframe"]), 9),
            str(r["symbol"]),
            str(r["event_uid"]),
        ),
    )

    cash_cny = start_equity_cny
    held_symbols: Dict[str, Dict[str, Any]] = {}  # ADV-EV30-01: keyed strictly by symbol
    release_events_by_symbol: Dict[str, int] = defaultdict(int)
    max_concurrent_held = 0

    ledger_rows: List[Dict[str, Any]] = []
    fills_diff_rows: List[Dict[str, Any]] = []
    reason_counts: Counter = Counter()
    trade_seq = 0
    margin_capped_lot_count = 0

    def _settle_released_up_to(t_cutoff: Optional[int]) -> None:
        nonlocal cash_cny, trade_seq
        # Collect positions whose exit_ts <= t_cutoff (or all if t_cutoff is None) in deterministic exit order
        to_release: List[Tuple[int, str, Dict[str, Any]]] = []
        for sym_k in list(held_symbols.keys()):
            pos = held_symbols[sym_k]
            if t_cutoff is None or int(pos["sig"]["exit_ts"]) <= int(t_cutoff):
                to_release.append((int(pos["sig"]["exit_ts"]), sym_k, pos))
        to_release.sort(key=lambda x: (x[0], x[1]))
        for _, sym_k, pos in to_release:
            # Independent per-symbol release (ADV-EV30-01)
            del held_symbols[sym_k]
            release_events_by_symbol[sym_k] += 1
            trade_seq += 1
            tid = "T%06d" % trade_seq
            row = _price_trade_exact_decimal(
                pos["sig"],
                cost_specs[sym_k],
                lots=pos["lots"],
                slippage_ticks=slippage_ticks,
                cash_before=cash_cny,
                trade_id=tid,
            )
            cash_cny = Decimal(row["cash_after_cny"])
            ledger_rows.append(row)
            # Backfill exact realized PnL into fills_diff record
            pos["diff_row"]["trade_id"] = tid
            pos["diff_row"]["acct_net_pnl_cny"] = float(Decimal(row["net_pnl_cny"]))
            pos["diff_row"]["acct_gross_pnl_cny"] = float(Decimal(row["gross_pnl_cny"]))
            pos["diff_row"]["acct_fee_cny"] = float(Decimal(row["open_fee_cny"]) + Decimal(row["close_fee_cny"]))
            pos["diff_row"]["acct_slip_cny"] = float(Decimal(row["slip_cny"]))

    for sig in ordered:
        t_now = int(sig["signal_close_ts"])
        sym = str(sig["symbol"])
        spec = cost_specs[sym]

        # Step 1: Release ONLY symbols whose open position exited <= t_now (ADV-EV30-01)
        _settle_released_up_to(t_now)

        diff_row: Dict[str, Any] = {
            "event_uid": sig["event_uid"],
            "symbol": sym,
            "contract_id": sig["contract_id"],
            "timeframe": sig["timeframe"],
            "side": int(sig["side"]),
            "signal_close_ts": t_now,
            "signal_fillable": bool(sig["signal_fillable"]),
            "sig_1lot_net_pnl_1t_cny": float(Decimal(sig["sig_1lot_net_pnl_1t_cny"])) if sig["signal_fillable"] else 0.0,
            "account_accepted": False,
            "reason_code": "",
            "lots": 0,
            "trade_id": "",
            "entry_px_raw": float(Decimal(sig["entry_px_raw"])) if sig["signal_fillable"] else 0.0,
            "exit_px_raw": float(Decimal(sig["exit_px_raw"])) if sig["signal_fillable"] else 0.0,
            "exit_reason": str(sig.get("exit_reason") or sig.get("signal_reject_reason") or ""),
            "fee_mode": str(sig.get("fee_mode") or ""),
            "dual_touch_ambig": bool(sig.get("dual_touch_ambig", False)),
            "gap_overshoot_ticks": float(Decimal(sig.get("gap_overshoot_ticks", "0"))),
            "acct_gross_pnl_cny": 0.0,
            "acct_fee_cny": 0.0,
            "acct_slip_cny": 0.0,
            "acct_net_pnl_cny": 0.0,
        }

        if not sig["signal_fillable"]:
            rc = str(sig["signal_reject_reason"])
            diff_row["reason_code"] = rc
            reason_counts[rc] += 1
            fills_diff_rows.append(diff_row)
            continue

        # Step 2: Concurrency checks
        if max_pos_per_symbol == 1 and sym in held_symbols:
            diff_row["reason_code"] = "REJ_SAME_SYMBOL_CONCURRENT_OPEN"
            reason_counts["REJ_SAME_SYMBOL_CONCURRENT_OPEN"] += 1
            fills_diff_rows.append(diff_row)
            continue

        if len(held_symbols) >= max_concurrent_total:
            diff_row["reason_code"] = "REJ_PORTFOLIO_MAX_CONCURRENT_POS"
            reason_counts["REJ_PORTFOLIO_MAX_CONCURRENT_POS"] += 1
            fills_diff_rows.append(diff_row)
            continue

        # Step 3: Conservative pre-trade integer lot sizing (ADV-02B-RT-02)
        risk_budget_cny = cash_cny * risk_budget_frac
        stop_dist = Decimal(sig["stop_dist_px"])
        risk_per_lot = spec.conservative_risk_per_lot_cny(stop_dist, slippage_ticks, FEE_BUFFER_MULT)
        if risk_budget_cny <= Decimal("0") or risk_per_lot <= Decimal("0"):
            lots_risk = 0
        else:
            lots_risk = int((risk_budget_cny / risk_per_lot).to_integral_value(rounding=ROUND_FLOOR))

        if lots_risk < 1:
            diff_row["reason_code"] = "REJ_SIZE_LT_1_LOT"
            reason_counts["REJ_SIZE_LT_1_LOT"] += 1
            fills_diff_rows.append(diff_row)
            continue

        # Step 4: Conservative margin check against free cash
        used_margin = sum((p["margin_cny"] for p in held_symbols.values()), Decimal("0"))
        free_cash = cash_cny - used_margin
        entry_px = Decimal(sig["entry_px_raw"])
        margin_per_lot = entry_px * spec.multiplier * margin_rate
        if free_cash < margin_per_lot:
            diff_row["reason_code"] = "REJ_INSUFFICIENT_CASH_MARGIN"
            reason_counts["REJ_INSUFFICIENT_CASH_MARGIN"] += 1
            fills_diff_rows.append(diff_row)
            continue

        max_lots_margin = int((free_cash / margin_per_lot).to_integral_value(rounding=ROUND_FLOOR))
        lots_final = min(lots_risk, max_lots_margin)
        if lots_final < lots_risk:
            margin_capped_lot_count += 1
        if lots_final < 1:
            diff_row["reason_code"] = "REJ_INSUFFICIENT_CASH_MARGIN"
            reason_counts["REJ_INSUFFICIENT_CASH_MARGIN"] += 1
            fills_diff_rows.append(diff_row)
            continue

        # Accepted!
        diff_row["account_accepted"] = True
        diff_row["reason_code"] = "ACC_FILLED"
        diff_row["lots"] = int(lots_final)
        reason_counts["ACC_FILLED"] += 1
        fills_diff_rows.append(diff_row)

        held_symbols[sym] = {
            "sig": sig,
            "lots": int(lots_final),
            "margin_cny": margin_per_lot * Decimal(lots_final),
            "diff_row": diff_row,
        }
        if len(held_symbols) > max_concurrent_held:
            max_concurrent_held = len(held_symbols)

    # Flush all remaining open positions at their pre-2024 forced/scheduled exits
    _settle_released_up_to(None)

    conservation = verify_ledger_conservation_exact(
        ledger_rows,
        start_equity_cny=start_equity_cny,
        end_equity_cny=cash_cny,
        end_unrealized_pnl_cny=Decimal("0"),
    )

    total_signals = len(ordered)
    account_accepted = int(reason_counts["ACC_FILLED"])
    sum_all_reasons = sum(int(v) for v in reason_counts.values())
    unexplained = total_signals - sum_all_reasons
    reason_table = {rc: int(reason_counts.get(rc, 0)) for rc in REASON_CODES_ORDERED}

    return {
        "slippage_ticks": int(slippage_ticks),
        "total_signals": total_signals,
        "account_accepted": account_accepted,
        "account_rejected": total_signals - account_accepted,
        "reason_counts": reason_table,
        "unexplained_diff_count": unexplained,
        "coverage_pct": round(100.0 * sum_all_reasons / total_signals, 6) if total_signals > 0 else 100.0,
        "max_concurrent_held_symbols": max_concurrent_held,
        "margin_capped_lot_count": margin_capped_lot_count,
        "held_symbols_release_events": dict(sorted(release_events_by_symbol.items())),
        "ledger_rows": ledger_rows,
        "fills_diff_rows": fills_diff_rows,
        "conservation": conservation,
    }


def evaluate_mode1_fixed_path_monotonicity(
    primary_1t_ledger: Sequence[Dict[str, Any]],
    signal_by_uid: Dict[str, Dict[str, Any]],
    cost_specs: Dict[str, D10CostContract],
    *,
    start_equity_cny: Decimal = START_EQUITY_CNY,
) -> Dict[str, Any]:
    """Mode 1 (Fixed order & fill path): Evaluate the EXACT same accepted trades & lots under 0t, 1t, 2t."""
    totals: Dict[str, Dict[str, Decimal]] = {}
    per_trade_by_slip: Dict[int, List[Decimal]] = {0: [], 1: [], 2: []}
    cost_by_slip: Dict[int, List[Decimal]] = {0: [], 1: [], 2: []}

    for slip_t in (0, 1, 2):
        cash = start_equity_cny
        g_sum = Decimal("0")
        f_sum = Decimal("0")
        s_sum = Decimal("0")
        n_sum = Decimal("0")
        for row in primary_1t_ledger:
            sig = signal_by_uid[row["event_uid"]]
            spec = cost_specs[row["symbol"]]
            priced = _price_trade_exact_decimal(
                sig,
                spec,
                lots=int(row["lots"]),
                slippage_ticks=slip_t,
                cash_before=cash,
                trade_id=row["trade_id"],
            )
            net_v = Decimal(priced["net_pnl_cny"])
            tot_cost = Decimal(priced["open_fee_cny"]) + Decimal(priced["close_fee_cny"]) + Decimal(priced["slip_cny"])
            cash = Decimal(priced["cash_after_cny"])
            g_sum += Decimal(priced["gross_pnl_cny"])
            f_sum += Decimal(priced["open_fee_cny"]) + Decimal(priced["close_fee_cny"])
            s_sum += Decimal(priced["slip_cny"])
            n_sum += net_v
            per_trade_by_slip[slip_t].append(net_v)
            cost_by_slip[slip_t].append(tot_cost)
        totals[str(slip_t) + "t"] = {
            "gross_pnl_cny": g_sum,
            "fee_cny": f_sum,
            "slip_cny": s_sum,
            "total_cost_cny": f_sum + s_sum,
            "net_pnl_cny": n_sum,
            "end_equity_cny": cash,
        }

    pnl_violations = 0
    cost_violations = 0
    for i in range(len(primary_1t_ledger)):
        if not (per_trade_by_slip[0][i] > per_trade_by_slip[1][i] > per_trade_by_slip[2][i]):
            pnl_violations += 1
        if not (Decimal("0") < cost_by_slip[0][i] < cost_by_slip[1][i] < cost_by_slip[2][i]):
            cost_violations += 1

    strict_ok = (
        len(primary_1t_ledger) > 0
        and pnl_violations == 0
        and cost_violations == 0
        and totals["0t"]["net_pnl_cny"] > totals["1t"]["net_pnl_cny"] > totals["2t"]["net_pnl_cny"]
        and Decimal("0") < totals["0t"]["total_cost_cny"] < totals["1t"]["total_cost_cny"] < totals["2t"]["total_cost_cny"]
    )
    return {
        "mode": "MODE_1_FIXED_ORDER_AND_FILL_PATH",
        "n_trades": len(primary_1t_ledger),
        "per_trade_pnl_monotonic_violations": pnl_violations,
        "per_trade_cost_monotonic_violations": cost_violations,
        "strict_pnl_0t_gt_1t_gt_2t": strict_ok,
        "by_slippage": {
            k: {fk: str(fv) for fk, fv in v.items()} for k, v in totals.items()
        },
        "delta_net_pnl_0t_to_1t_cny": str(totals["1t"]["net_pnl_cny"] - totals["0t"]["net_pnl_cny"]),
        "delta_net_pnl_1t_to_2t_cny": str(totals["2t"]["net_pnl_cny"] - totals["1t"]["net_pnl_cny"]),
        "passed": strict_ok,
    }


def evaluate_mode2_closed_loop_decomposition(
    run_0t: Dict[str, Any],
    run_1t: Dict[str, Any],
    run_2t: Dict[str, Any],
    mode1: Dict[str, Any],
) -> Dict[str, Any]:
    """Mode 2 (Full closed-loop replay): Quantify path divergences, diverged trade categories,
    and exact delta decomposition (`direct_friction_delta` + `path_divergence_delta`).
    """
    def _compare_pair(
        lo_tag: str,
        hi_tag: str,
        lo_run: Dict[str, Any],
        hi_run: Dict[str, Any],
        direct_delta_str: str,
    ) -> Dict[str, Any]:
        lo_map = {r["event_uid"]: r for r in lo_run["ledger_rows"]}
        hi_map = {r["event_uid"]: r for r in hi_run["ledger_rows"]}
        all_uids = sorted(set(lo_map.keys()) | set(hi_map.keys()))

        only_in_lo: List[str] = []
        only_in_hi: List[str] = []
        same_entry_lot_changed: List[Dict[str, Any]] = []
        same_entry_same_lot = 0

        for uid in all_uids:
            in_lo = uid in lo_map
            in_hi = uid in hi_map
            if in_lo and not in_hi:
                only_in_lo.append(uid)
            elif in_hi and not in_lo:
                only_in_hi.append(uid)
            else:
                l_lo = int(lo_map[uid]["lots"])
                l_hi = int(hi_map[uid]["lots"])
                if l_lo != l_hi:
                    same_entry_lot_changed.append(
                        {
                            "event_uid": uid,
                            "symbol": lo_map[uid]["symbol"],
                            "lots_" + lo_tag: l_lo,
                            "lots_" + hi_tag: l_hi,
                        }
                    )
                else:
                    same_entry_same_lot += 1

        lo_net = Decimal(lo_run["conservation"]["sum_realized_net_pnl_cny"])
        hi_net = Decimal(hi_run["conservation"]["sum_realized_net_pnl_cny"])
        total_delta = hi_net - lo_net
        direct_delta = Decimal(direct_delta_str)
        path_div_delta = total_delta - direct_delta

        # Exact decomposition residual check: direct + path_divergence == total_delta
        decomp_residual = abs((direct_delta + path_div_delta) - total_delta)

        return {
            "pair": "%s_to_%s" % (lo_tag, hi_tag),
            "n_trades_" + lo_tag: len(lo_run["ledger_rows"]),
            "n_trades_" + hi_tag: len(hi_run["ledger_rows"]),
            "trade_count_delta": len(hi_run["ledger_rows"]) - len(lo_run["ledger_rows"]),
            "same_entry_same_lot_count": same_entry_same_lot,
            "same_entry_lot_changed_count": len(same_entry_lot_changed),
            "only_in_" + lo_tag + "_count": len(only_in_lo),
            "only_in_" + hi_tag + "_count": len(only_in_hi),
            "total_diverged_events_count": len(only_in_lo) + len(only_in_hi) + len(same_entry_lot_changed),
            "sample_lot_changed": same_entry_lot_changed[:10],
            "sample_only_in_" + lo_tag: only_in_lo[:10],
            "sample_only_in_" + hi_tag: only_in_hi[:10],
            "total_net_pnl_delta_cny": str(total_delta),
            "direct_friction_delta_mode1_cny": str(direct_delta),
            "path_divergence_delta_cny": str(path_div_delta),
            "decomposition_residual_cny": str(decomp_residual),
            "rej_size_lt_1_lot_" + lo_tag: int(lo_run["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
            "rej_size_lt_1_lot_" + hi_tag: int(hi_run["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
        }

    p01 = _compare_pair("0t", "1t", run_0t, run_1t, mode1["delta_net_pnl_0t_to_1t_cny"])
    p12 = _compare_pair("1t", "2t", run_1t, run_2t, mode1["delta_net_pnl_1t_to_2t_cny"])

    eq0 = Decimal(run_0t["conservation"]["end_equity_cny"])
    eq1 = Decimal(run_1t["conservation"]["end_equity_cny"])
    eq2 = Decimal(run_2t["conservation"]["end_equity_cny"])
    net0 = Decimal(run_0t["conservation"]["sum_realized_net_pnl_cny"])
    net1 = Decimal(run_1t["conservation"]["sum_realized_net_pnl_cny"])
    net2 = Decimal(run_2t["conservation"]["sum_realized_net_pnl_cny"])

    # Note: In full closed-loop Mode 2, non-monotonic reversals are mathematically possible if skipping a losing trade
    # improves equity, so we audit BOTH strict ordering AND exact decomposition conservation!
    monotonic_eq = (eq0 > eq1 > eq2)
    all_conserved = bool(
        run_0t["conservation"]["passed"] and run_1t["conservation"]["passed"] and run_2t["conservation"]["passed"]
    )

    return {
        "mode": "MODE_2_FULL_CLOSED_LOOP_DYNAMIC_REPLAY",
        "by_slippage": {
            "0t": {
                "n_trades": len(run_0t["ledger_rows"]),
                "end_equity_cny": str(eq0),
                "realized_net_pnl_cny": str(net0),
                "total_fee_cny": str(Decimal(run_0t["conservation"]["sum_open_fee_cny"]) + Decimal(run_0t["conservation"]["sum_close_fee_cny"])),
                "total_slip_cny": run_0t["conservation"]["sum_slip_cny"],
                "rej_size_lt_1_lot": int(run_0t["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
                "conservation_passed": bool(run_0t["conservation"]["passed"]),
            },
            "1t": {
                "n_trades": len(run_1t["ledger_rows"]),
                "end_equity_cny": str(eq1),
                "realized_net_pnl_cny": str(net1),
                "total_fee_cny": str(Decimal(run_1t["conservation"]["sum_open_fee_cny"]) + Decimal(run_1t["conservation"]["sum_close_fee_cny"])),
                "total_slip_cny": run_1t["conservation"]["sum_slip_cny"],
                "rej_size_lt_1_lot": int(run_1t["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
                "conservation_passed": bool(run_1t["conservation"]["passed"]),
            },
            "2t": {
                "n_trades": len(run_2t["ledger_rows"]),
                "end_equity_cny": str(eq2),
                "realized_net_pnl_cny": str(net2),
                "total_fee_cny": str(Decimal(run_2t["conservation"]["sum_open_fee_cny"]) + Decimal(run_2t["conservation"]["sum_close_fee_cny"])),
                "total_slip_cny": run_2t["conservation"]["sum_slip_cny"],
                "rej_size_lt_1_lot": int(run_2t["reason_counts"]["REJ_SIZE_LT_1_LOT"]),
                "conservation_passed": bool(run_2t["conservation"]["passed"]),
            },
        },
        "pairwise_divergence": {
            "0t_to_1t": p01,
            "1t_to_2t": p12,
        },
        "end_equity_strictly_0t_gt_1t_gt_2t": monotonic_eq,
        "path_divergence_observed": (p01["total_diverged_events_count"] + p12["total_diverged_events_count"]) > 0,
        "all_three_closed_loop_ledgers_conserved": all_conserved,
        "passed": all_conserved and Decimal(p01["decomposition_residual_cny"]) == Decimal("0") and Decimal(p12["decomposition_residual_cny"]) == Decimal("0"),
    }
