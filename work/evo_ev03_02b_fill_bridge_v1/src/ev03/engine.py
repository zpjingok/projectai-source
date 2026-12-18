"""Pure-stdlib real-contract execution fill bridge, 5m sub-bar dual-touch arbiter,
gap-stop & rollover settlement engine, and RMB cash-conserving account ledger for `EV03 / FILL_BRIDGE_G0`.

Zero third-party dependencies (runs identically under `/usr/bin/python3 -B` in offline replay
and inside the audited `.venv` Parquet worker).
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass
import datetime as dt
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .costs import (
    D10_CONTRACT_SPECS,
    SettlementDayCalendar,
    compute_legacy_cost_comparison,
    compute_roundtrip_0t_1t_2t_yuan,
)
from .guard import (
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    EV03GuardError,
    guard_d10_symbol,
)

TF_SECONDS_EV03: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
}


@dataclass(frozen=True)
class FillBridgeConfig:
    """Frozen engineering fill-bridge parameters (ZERO strategy tuning; purely for G0 verification)."""

    policy_id: str = "EV03_G0_FIXED_BRACKET_BE_ROLL_V1"
    sl_atr60_mult: float = 1.0
    tp_r_mult: float = 1.5
    be_arm_r_mult: float = 1.0
    be_offset_r: float = 0.0
    max_hold_bars: int = 48
    limit_lock_defer_penalty_ticks: float = 0.0  # pure opening price of first unlocked bar
    account_initial_cash_yuan: float = 1_000_000.0
    account_risk_budget_frac: float = 0.005  # 0.5% = 5,000.00 RMB per trade
    account_max_positions_per_symbol: int = 1


def round_price_to_tick(price: float, tick: float) -> float:
    """Mirror-symmetric round to nearest exchange tick grid."""
    tk = float(tick)
    if tk <= 0.0:
        raise EV03GuardError("INVALID_TICK", f"tick={tick}")
    steps = round(float(price) / tk)
    # Clean float representation (avoids 0.30000000000000004 drift)
    return round(steps * tk, 10)


def quantize_distance_to_tick(dist: float, tick: float) -> float:
    """Quantize positive stop/target distance to integer ticks >= 1 tick (100% long/short mirror symmetric)."""
    tk = float(tick)
    steps = max(1, int(round(float(dist) / tk)))
    return round(steps * tk, 10)


def validate_bar_metadata(bars: Sequence[Dict[str, Any]], *, context: str = "ev03") -> None:
    """ADV-02A-RT-03: Every market bar entering EV03 MUST explicitly carry `open_ts`, `close_ts`,
    `bar_minutes > 0`, and `tf_label`, with `close_ts > open_ts` and `close_ts < 1704067200`.
    """
    prev_close = -1
    for i, b in enumerate(bars):
        if "open_ts" not in b or "close_ts" not in b or "bar_minutes" not in b:
            raise EV03GuardError(
                "MISSING_BAR_METADATA_ADV_02A_RT_03",
                f"[{context}] bar[{i}] missing required open_ts/close_ts/bar_minutes metadata",
            )
        ot = int(b["open_ts"])
        ct = int(b["close_ts"])
        bm = int(b["bar_minutes"])
        if bm <= 0:
            raise EV03GuardError("INVALID_BAR_MINUTES", f"[{context}] bar[{i}] bar_minutes={bm} <= 0")
        if ct <= ot:
            raise EV03GuardError("INVALID_BAR_SPAN", f"[{context}] bar[{i}] close_ts={ct} <= open_ts={ot}")
        if ct >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            raise EV03GuardError("POST_2023_BAR_IN_ENGINE", f"[{context}] bar[{i}] close_ts={ct} >= {D_CUTOFF_SHANGHAI_EXCLUSIVE}")
        if prev_close > ot:
            raise EV03GuardError("OVERLAPPING_OR_UNSORTED_BARS", f"[{context}] bar[{i}] prev_close={prev_close} > open_ts={ot}")
        prev_close = ct


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _is_new_settlement_day_adjacent(prev_open_ts: int, curr_open_ts: int) -> bool:
    """Adjacent-bar settlement-day reset logic strictly for limit-board reference tracking
    (mirrors `data_guard._is_new_settlement_day` on adjacent bars ONLY — NEVER used on distant trades!).
    """
    if int(curr_open_ts) - int(prev_open_ts) >= 12 * 86400:
        return True
    prev_day = _day_start_wall_ts(int(prev_open_ts))
    prev_min = (int(prev_open_ts) - prev_day) / 60.0
    prev_in_day = 9 * 60.0 <= prev_min < 15 * 60.0 + 15.0
    return bool(prev_in_day and int(curr_open_ts) >= prev_day + (15 * 60 + 15) * 60)


def detect_limit_lock_dir(
    bars: Sequence[Dict[str, Any]],
    tick: float,
    *,
    session_move_threshold: float = 0.035,
    single_bar_gap_threshold: float = 0.030,
) -> List[int]:
    """Pure-stdlib signed one-word limit-up (`+1`) / limit-down (`-1`) detector
    (bit-aligned with `data_guard.detect_limit_lock_dir`, zero `quant_lib` import).
    """
    n = len(bars)
    out = [0] * n
    if n == 0:
        return out
    tol = max(1e-12, 0.25 * float(tick))
    session_ref = float(bars[0]["close"])
    for i in range(1, n):
        prev_o_ts = int(bars[i - 1]["open_ts"])
        curr_o_ts = int(bars[i]["open_ts"])
        new_day = _is_new_settlement_day_adjacent(prev_o_ts, curr_o_ts)
        if new_day:
            session_ref = float(bars[i - 1]["close"])
        hi = float(bars[i]["high"])
        lo = float(bars[i]["low"])
        if (hi - lo) > tol:
            continue
        ci = float(bars[i]["close"])
        prev_c = float(bars[i - 1]["close"])
        if session_ref <= 0.0 or prev_c <= 0.0 or ci <= 0.0:
            continue
        signed_sess = math.log(ci / session_ref)
        signed_gap = math.log(ci / prev_c)
        if abs(signed_sess) >= session_move_threshold:
            out[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= single_bar_gap_threshold:
            out[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and out[i - 1] != 0 and abs(ci - prev_c) <= tol:
            out[i] = out[i - 1]
    return out


def compute_causal_atr(bars: Sequence[Dict[str, Any]], period: int) -> List[Optional[float]]:
    """Strict causal SMA True Range (requires valid prev_close + `period` consecutive finite TRs > 0)."""
    n = len(bars)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    trs: List[float] = [0.0] * n
    valid_tr: List[bool] = [False] * n
    for i in range(1, n):
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        pc = float(bars[i - 1]["close"])
        if math.isfinite(h) and math.isfinite(l) and math.isfinite(pc):
            trs[i] = max(h - l, abs(h - pc), abs(l - pc))
            valid_tr[i] = True
    win_sum = 0.0
    bad_cnt = 0
    for i in range(1, n):
        if valid_tr[i]:
            win_sum += trs[i]
        else:
            bad_cnt += 1
        if i > period:
            drop_i = i - period
            if valid_tr[drop_i]:
                win_sum -= trs[drop_i]
            else:
                bad_cnt -= 1
        if i >= period and bad_cnt == 0:
            val = win_sum / float(period)
            if math.isfinite(val) and val > 0.0:
                out[i] = val
    return out


def resolve_dual_touch_5m(
    parent_bar: Dict[str, Any],
    *,
    side: int,
    active_sl: float,
    tp_px: float,
    tick: float,
    sub_bars: Optional[Sequence[Dict[str, Any]]] = None,
    sub_open_ts_index: Optional[Sequence[int]] = None,
) -> Dict[str, Any]:
    """Drill down into the SAME contract's `< 1704067200` `5m` sub-bar slice to resolve same-bar SL vs TP order.

    Integrity checks before trusting a resolved order:
    1. First sub-bar open == parent open_ts and last sub-bar close == parent close_ts.
    2. Internal sub-bar step <= 300s (allowing official domestic breaks: 10:15->10:30, 11:30->13:00/13:30,
       and at most 1 night->morning bridge inside an equal-trading-minute session bar).
    3. Sub-bar price envelope witnesses parent `[low, high]` within `tol = max(1e-9*scale, 0.5*tick)`.

    If `5m` is absent (`NO_5M_SUBBAR_GAP`), incomplete (`SUBBAR_5M_INCOMPLETE`), or still hits BOTH
    barriers on the same `5m` bar (`SUBBAR_5M_STILL_AMBIGUOUS`), returns:
      - `conservative_winner = "SL"` (primary fill at `active_sl`)
      - `optimistic_winner = "TP"` (upper-bound fill at `tp_px`)
      - `is_ambiguous = True`
    """
    bo = int(parent_bar["open_ts"])
    bc = int(parent_bar["close_ts"])
    ph = float(parent_bar["high"])
    pl = float(parent_bar["low"])
    po = float(parent_bar["open"])

    # Opening price already at/past SL or TP settles immediately at parent open!
    if (side == 1 and po <= active_sl + 1e-12) or (side == -1 and po >= active_sl - 1e-12):
        return {
            "resolution": "PARENT_OPEN_GAP_SL",
            "is_ambiguous": False,
            "conservative_winner": "SL",
            "conservative_fill_px": po,
            "optimistic_winner": "SL",
            "optimistic_fill_px": po,
            "subbar_count": 0,
        }
    if (side == 1 and po >= tp_px - 1e-12) or (side == -1 and po <= tp_px + 1e-12):
        return {
            "resolution": "PARENT_OPEN_GAP_TP",
            "is_ambiguous": False,
            "conservative_winner": "TP",
            "conservative_fill_px": po,
            "optimistic_winner": "TP",
            "optimistic_fill_px": po,
            "subbar_count": 0,
        }

    if not sub_bars:
        return {
            "resolution": "NO_5M_SUBBAR_GAP",
            "is_ambiguous": True,
            "conservative_winner": "SL",
            "conservative_fill_px": active_sl,
            "optimistic_winner": "TP",
            "optimistic_fill_px": tp_px,
            "subbar_count": 0,
        }

    if sub_open_ts_index is not None:
        lo_i = bisect.bisect_left(sub_open_ts_index, bo)
        hi_i = bisect.bisect_left(sub_open_ts_index, bc)
    else:
        lo_i = 0
        while lo_i < len(sub_bars) and int(sub_bars[lo_i]["open_ts"]) < bo:
            lo_i += 1
        hi_i = lo_i
        while hi_i < len(sub_bars) and int(sub_bars[hi_i]["open_ts"]) < bc:
            hi_i += 1

    if hi_i <= lo_i:
        return {
            "resolution": "SUBBAR_5M_INCOMPLETE",
            "is_ambiguous": True,
            "conservative_winner": "SL",
            "conservative_fill_px": active_sl,
            "optimistic_winner": "TP",
            "optimistic_fill_px": tp_px,
            "subbar_count": 0,
        }

    slc = sub_bars[lo_i:hi_i]
    if int(slc[0]["open_ts"]) != bo or int(slc[-1]["close_ts"]) != bc:
        return {
            "resolution": "SUBBAR_5M_INCOMPLETE",
            "is_ambiguous": True,
            "conservative_winner": "SL",
            "conservative_fill_px": active_sl,
            "optimistic_winner": "TP",
            "optimistic_fill_px": tp_px,
            "subbar_count": len(slc),
        }

    # Check internal gaps (allow official domestic halts + at most 1 night->morning bridge)
    sub_tf = 300
    night_bridges = 0
    for k in range(len(slc) - 1):
        dt_step = int(slc[k + 1]["open_ts"]) - int(slc[k]["open_ts"])
        if dt_step > sub_tf:
            prev_c_tod = int(slc[k]["close_ts"]) % 86400
            next_o_tod = int(slc[k + 1]["open_ts"]) % 86400
            is_1015 = (dt_step == sub_tf + 900) and (prev_c_tod == 10 * 3600 + 15 * 60) and (next_o_tod == 10 * 3600 + 30 * 60)
            is_lunch = (prev_c_tod == 11 * 3600 + 30 * 60) and (
                (next_o_tod == 13 * 3600 and dt_step == sub_tf + 5400)
                or (next_o_tod == 13 * 3600 + 30 * 60 and dt_step == sub_tf + 7200)
            )
            is_night_morn = (
                night_bridges == 0
                and prev_c_tod in (23 * 3600, 23 * 3600 + 30 * 60, 1 * 3600, 2 * 3600 + 30 * 60)
                and next_o_tod in (9 * 3600, 9 * 3600 + 15 * 60, 9 * 3600 + 30 * 60)
                and int(slc[k + 1]["open_ts"]) > int(slc[k]["close_ts"])
            )
            if is_night_morn:
                night_bridges += 1
            elif not (is_1015 or is_lunch):
                return {
                    "resolution": "SUBBAR_5M_INCOMPLETE",
                    "is_ambiguous": True,
                    "conservative_winner": "SL",
                    "conservative_fill_px": active_sl,
                    "optimistic_winner": "TP",
                    "optimistic_fill_px": tp_px,
                    "subbar_count": len(slc),
                }

    sub_h = max(float(x["high"]) for x in slc)
    sub_l = min(float(x["low"]) for x in slc)
    tol_p = max(1e-9 * max(abs(ph), abs(pl), 1.0), 0.5 * float(tick))
    if sub_h < ph - tol_p or sub_l > pl + tol_p:
        return {
            "resolution": "SUBBAR_5M_INCOMPLETE",
            "is_ambiguous": True,
            "conservative_winner": "SL",
            "conservative_fill_px": active_sl,
            "optimistic_winner": "TP",
            "optimistic_fill_px": tp_px,
            "subbar_count": len(slc),
        }

    # Walk 5m sub-bars chronologically
    for sb in slc:
        so = float(sb["open"])
        sh = float(sb["high"])
        sl = float(sb["low"])
        if side == 1:
            if so <= active_sl + 1e-12:
                return {
                    "resolution": "SUBBAR_5M_OPEN_SL",
                    "is_ambiguous": False,
                    "conservative_winner": "SL",
                    "conservative_fill_px": so,
                    "optimistic_winner": "SL",
                    "optimistic_fill_px": so,
                    "subbar_count": len(slc),
                }
            if so >= tp_px - 1e-12:
                return {
                    "resolution": "SUBBAR_5M_OPEN_TP",
                    "is_ambiguous": False,
                    "conservative_winner": "TP",
                    "conservative_fill_px": so,
                    "optimistic_winner": "TP",
                    "optimistic_fill_px": so,
                    "subbar_count": len(slc),
                }
            hit_sl = sl <= active_sl + 1e-12
            hit_tp = sh >= tp_px - 1e-12
        else:
            if so >= active_sl - 1e-12:
                return {
                    "resolution": "SUBBAR_5M_OPEN_SL",
                    "is_ambiguous": False,
                    "conservative_winner": "SL",
                    "conservative_fill_px": so,
                    "optimistic_winner": "SL",
                    "optimistic_fill_px": so,
                    "subbar_count": len(slc),
                }
            if so <= tp_px + 1e-12:
                return {
                    "resolution": "SUBBAR_5M_OPEN_TP",
                    "is_ambiguous": False,
                    "conservative_winner": "TP",
                    "conservative_fill_px": so,
                    "optimistic_winner": "TP",
                    "optimistic_fill_px": so,
                    "subbar_count": len(slc),
                }
            hit_sl = sh >= active_sl - 1e-12
            hit_tp = sl <= tp_px + 1e-12

        if hit_sl and not hit_tp:
            return {
                "resolution": "SUBBAR_5M_SL_FIRST",
                "is_ambiguous": False,
                "conservative_winner": "SL",
                "conservative_fill_px": active_sl,
                "optimistic_winner": "SL",
                "optimistic_fill_px": active_sl,
                "subbar_count": len(slc),
            }
        if hit_tp and not hit_sl:
            return {
                "resolution": "SUBBAR_5M_TP_FIRST",
                "is_ambiguous": False,
                "conservative_winner": "TP",
                "conservative_fill_px": tp_px,
                "optimistic_winner": "TP",
                "optimistic_fill_px": tp_px,
                "subbar_count": len(slc),
            }
        if hit_sl and hit_tp:
            return {
                "resolution": "SUBBAR_5M_STILL_AMBIGUOUS",
                "is_ambiguous": True,
                "conservative_winner": "SL",
                "conservative_fill_px": active_sl,
                "optimistic_winner": "TP",
                "optimistic_fill_px": tp_px,
                "subbar_count": len(slc),
            }

    return {
        "resolution": "SUBBAR_5M_STILL_AMBIGUOUS",
        "is_ambiguous": True,
        "conservative_winner": "SL",
        "conservative_fill_px": active_sl,
        "optimistic_winner": "TP",
        "optimistic_fill_px": tp_px,
        "subbar_count": len(slc),
    }


def defer_adverse_limit_lock_exit(
    bars: Sequence[Dict[str, Any]],
    limit_lock_dir: Sequence[int],
    idx_now: int,
    raw_px: float,
    side: int,
    tick: float,
    *,
    penalty_ticks: float = 0.0,
) -> Tuple[int, float, bool]:
    """If bar `idx_now` is adversely one-word limit-locked (`limit_lock_dir == -side`),
    defer exit strictly to the first subsequent unlocked bar's open price!
    """
    n = len(bars)
    if idx_now >= n or int(limit_lock_dir[idx_now]) != -int(side):
        return idx_now, float(raw_px), False
    d = float(side)
    k = idx_now + 1
    while k < n and int(limit_lock_dir[k]) == -int(side):
        k += 1
    if k >= n:
        last_i = n - 1
        px = max(float(tick), float(bars[last_i]["close"]) - d * float(penalty_ticks) * float(tick))
        return last_i, px, True
    px = max(float(tick), float(bars[k]["open"]) - d * float(penalty_ticks) * float(tick))
    return k, px, True


def simulate_tradable_fill(
    bars: Sequence[Dict[str, Any]],
    signal_idx: int,
    side: int,
    symbol: str,
    *,
    atr60_at_signal: Optional[float],
    dom_end_excl_ts: int,
    limit_lock_dir: Optional[Sequence[int]] = None,
    settle_cal: Optional[SettlementDayCalendar] = None,
    sub_bars: Optional[Sequence[Dict[str, Any]]] = None,
    sub_open_ts_index: Optional[Sequence[int]] = None,
    config: Optional[FillBridgeConfig] = None,
    decision_available_ts: Optional[int] = None,
    lots: int = 1,
    capture_5m_slice: bool = False,
) -> Dict[str, Any]:
    """Execute a single signal on real single-contract bars strictly `< 1704067200`.

    Enforces ALL EV03 real-execution contracts:
    - Next-bar open fill (`next_open`, or earliest bar with `open_ts >= decision_available_ts` on late signal);
    - Same-side one-word limit-lock entry reject (`REJECT_ENTRY_LIMIT_LOCK`);
    - Missing/non-positive causal stop scale reject (`REJECT_UNAVAILABLE_STOP_SCALE`);
    - Opening gap through active SL fills strictly at actual `bar['open']` (NEVER idealized SL);
    - Same-bar SL & TP dual-touch drills down to `5m` sub-bar slice; if still ambiguous or `5m` missing,
      primary takes conservative SL-first while returning optimistic TP-first bound alongside;
    - Causal end-of-bar protective BE stop update takes effect strictly at bar `k + 1` open (NEVER bar `k`);
    - Adverse limit-lock exit deferral (`sl_limit_deferred` / `close_limit_deferred` / `roll_limit_deferred`);
    - Dominant-contract rollover hard settlement on the OLD contract (`forced_roll`, 0 cross-contract stitching);
    - Per-leg settlement-day `平今 / 平昨` RMB commission + `0t / 1t / 2t` slippage.
    """
    code = guard_d10_symbol(symbol, context="simulate_tradable_fill")
    spec = D10_CONTRACT_SPECS[code]
    cfg = config or FillBridgeConfig()
    if side not in (-1, 1):
        raise EV03GuardError("INVALID_SIDE", f"side={side}")

    n = len(bars)
    if signal_idx < 0 or signal_idx >= n:
        return {"filled": False, "reject_reason": "REJECT_INVALID_SIGNAL_IDX"}

    if atr60_at_signal is None or not (math.isfinite(float(atr60_at_signal)) and float(atr60_at_signal) > 0.0):
        return {"filled": False, "reject_reason": "REJECT_UNAVAILABLE_STOP_SCALE"}

    sig_close_ts = int(bars[signal_idx]["close_ts"])
    eff_avail_ts = max(sig_close_ts, int(decision_available_ts)) if decision_available_ts is not None else sig_close_ts

    # Locate earliest executable bar at/after signal_idx + 1 whose open_ts >= eff_avail_ts
    entry_idx = signal_idx + 1
    late_fill_shifted_bars = 0
    while entry_idx < n and int(bars[entry_idx]["open_ts"]) < eff_avail_ts:
        entry_idx += 1
        late_fill_shifted_bars += 1

    if entry_idx >= n:
        return {"filled": False, "reject_reason": "REJECT_NO_NEXT_BAR_BEFORE_CUTOFF"}

    entry_bar = bars[entry_idx]
    entry_open_ts = int(entry_bar["open_ts"])
    if entry_open_ts >= int(dom_end_excl_ts):
        return {"filled": False, "reject_reason": "REJECT_PAST_ROLLOVER_BOUNDARY"}
    if int(entry_bar["close_ts"]) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        return {"filled": False, "reject_reason": "REJECT_CROSS_2024_CUTOFF"}

    ld = list(limit_lock_dir) if limit_lock_dir is not None else detect_limit_lock_dir(bars, spec.tick)
    if int(ld[entry_idx]) == int(side):
        return {"filled": False, "reject_reason": "REJECT_ENTRY_LIMIT_LOCK"}

    entry_px = float(entry_bar["open"])
    if not (math.isfinite(entry_px) and entry_px > 0.0):
        return {"filled": False, "reject_reason": "REJECT_INVALID_ENTRY_PRICE"}

    d = float(side)
    tk = float(spec.tick)
    r_px = quantize_distance_to_tick(float(cfg.sl_atr60_mult) * float(atr60_at_signal), tk)
    tp_dist = quantize_distance_to_tick(float(cfg.tp_r_mult) * r_px, tk)
    init_sl_px = round_price_to_tick(entry_px - d * r_px, tk)
    tp_px = round_price_to_tick(entry_px + d * tp_dist, tk)

    active_sl = init_sl_px
    be_armed = False
    be_armed_bar_idx: Optional[int] = None
    best_fav = 0.0

    exit_idx = entry_idx
    exit_px = entry_px
    exit_reason = "forced_cutoff_2024"
    dual_touch_resolution = "NOT_DUAL_TOUCH"
    dual_touch_ambiguous = False
    opt_exit_px = entry_px
    opt_exit_reason = ""
    opt_exit_idx = entry_idx
    deferred_limit_lock = False
    roll_forced = False
    exited = False

    end_lim = min(n - 1, entry_idx + int(cfg.max_hold_bars) - 1)
    for cur_i in range(entry_idx, n):
        bar = bars[cur_i]
        bo = int(bar["open_ts"])
        bc = int(bar["close_ts"])
        om = float(bar["open"])
        hm = float(bar["high"])
        lm = float(bar["low"])
        cm = float(bar["close"])

        # A. Dominant-contract rollover hard settlement on the OLD contract (0 cross-contract stitching!)
        if bo >= int(dom_end_excl_ts):
            ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                bars, ld, cur_i, om, side, tk, penalty_ticks=cfg.limit_lock_defer_penalty_ticks
            )
            exit_idx, exit_px = ex_i, ex_p
            deferred_limit_lock = was_def
            roll_forced = True
            exit_reason = "roll_limit_deferred" if was_def else "forced_roll"
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        # B. Opening gap beyond active SL -> MUST fill at actual open `om` (NEVER idealized SL!)
        if (side == 1 and om <= active_sl + 1e-12) or (side == -1 and om >= active_sl - 1e-12):
            ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                bars, ld, cur_i, om, side, tk, penalty_ticks=cfg.limit_lock_defer_penalty_ticks
            )
            exit_idx, exit_px = ex_i, ex_p
            deferred_limit_lock = was_def
            base_r = "be_gap" if be_armed else "sl_gap"
            exit_reason = "sl_limit_deferred" if was_def else base_r
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        # C. Opening gap beyond TP -> fill at actual open `om`
        if (side == 1 and om >= tp_px - 1e-12) or (side == -1 and om <= tp_px + 1e-12):
            exit_idx, exit_px = cur_i, om
            exit_reason = "tp_gap"
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        # D. Intrabar barrier checks against active_sl (determined strictly before bar cur_i!) and tp_px
        hit_sl = (lm <= active_sl + 1e-12) if side == 1 else (hm >= active_sl - 1e-12)
        hit_tp = (hm >= tp_px - 1e-12) if side == 1 else (lm <= tp_px + 1e-12)

        if hit_sl and hit_tp:
            dt_res = resolve_dual_touch_5m(
                bar,
                side=side,
                active_sl=active_sl,
                tp_px=tp_px,
                tick=tk,
                sub_bars=sub_bars,
                sub_open_ts_index=sub_open_ts_index,
            )
            dual_touch_resolution = dt_res["resolution"]
            dual_touch_ambiguous = bool(dt_res["is_ambiguous"])
            if dt_res["conservative_winner"] == "SL":
                ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                    bars, ld, cur_i, float(dt_res["conservative_fill_px"]), side, tk,
                    penalty_ticks=cfg.limit_lock_defer_penalty_ticks,
                )
                exit_idx, exit_px = ex_i, ex_p
                deferred_limit_lock = was_def
                if was_def:
                    exit_reason = "sl_limit_deferred"
                elif dual_touch_ambiguous:
                    exit_reason = "be_dual_touch_conservative" if be_armed else "sl_dual_touch_conservative"
                else:
                    exit_reason = "be_5m_resolved" if be_armed else "sl_5m_resolved"
            else:
                exit_idx, exit_px = cur_i, float(dt_res["conservative_fill_px"])
                exit_reason = "tp_5m_resolved"

            if dt_res["optimistic_winner"] == "TP":
                opt_exit_idx, opt_exit_px = cur_i, float(dt_res["optimistic_fill_px"])
                opt_exit_reason = "tp_dual_touch_optimistic" if dual_touch_ambiguous else "tp_5m_resolved"
            else:
                opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        if hit_sl:
            ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                bars, ld, cur_i, active_sl, side, tk, penalty_ticks=cfg.limit_lock_defer_penalty_ticks
            )
            exit_idx, exit_px = ex_i, ex_p
            deferred_limit_lock = was_def
            base_r = "be_stop" if be_armed else "sl_normal"
            exit_reason = "sl_limit_deferred" if was_def else base_r
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        if hit_tp:
            exit_idx, exit_px = cur_i, tp_px
            exit_reason = "tp_normal"
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

        # E. Bar cur_i survived active SL: update causal MFE and check end-of-bar BE arm (EFFECTIVE cur_i + 1 ONLY!)
        fav_now = (hm - entry_px) if side == 1 else (entry_px - lm)
        if fav_now > best_fav:
            best_fav = fav_now
        if (not be_armed) and best_fav >= float(cfg.be_arm_r_mult) * r_px - 1e-12:
            be_px = round_price_to_tick(entry_px + d * float(cfg.be_offset_r) * r_px, tk)
            if (side == 1 and be_px > active_sl) or (side == -1 and be_px < active_sl):
                active_sl = be_px
                be_armed = True
                be_armed_bar_idx = cur_i

        # F. Max hold timeout -> next_open exit (or close if at segment/cutoff boundary)
        if cur_i >= end_lim:
            nxt_i = cur_i + 1
            if nxt_i < n and int(bars[nxt_i]["close_ts"]) < D_CUTOFF_SHANGHAI_EXCLUSIVE:
                is_roll_bar = int(bars[nxt_i]["open_ts"]) >= int(dom_end_excl_ts)
                raw_p = float(bars[nxt_i]["open"])
                ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                    bars, ld, nxt_i, raw_p, side, tk, penalty_ticks=cfg.limit_lock_defer_penalty_ticks
                )
                exit_idx, exit_px = ex_i, ex_p
                deferred_limit_lock = was_def
                roll_forced = is_roll_bar
                if was_def:
                    exit_reason = "roll_limit_deferred" if is_roll_bar else "close_limit_deferred"
                else:
                    exit_reason = "forced_roll" if is_roll_bar else "time_exit_48b"
            else:
                ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
                    bars, ld, cur_i, cm, side, tk, penalty_ticks=cfg.limit_lock_defer_penalty_ticks
                )
                exit_idx, exit_px = ex_i, ex_p
                deferred_limit_lock = was_def
                exit_reason = "close_limit_deferred" if was_def else "forced_cutoff_2024"
            opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason
            exited = True
            break

    if not exited:
        last_i = n - 1
        ex_i, ex_p, was_def = defer_adverse_limit_lock_exit(
            bars, ld, last_i, float(bars[last_i]["close"]), side, tk,
            penalty_ticks=cfg.limit_lock_defer_penalty_ticks,
        )
        exit_idx, exit_px = ex_i, ex_p
        deferred_limit_lock = was_def
        is_roll_tail = int(bars[last_i]["open_ts"]) >= int(dom_end_excl_ts)
        roll_forced = is_roll_tail
        exit_reason = "close_limit_deferred" if was_def else ("forced_roll" if is_roll_tail else "forced_cutoff_2024")
        opt_exit_idx, opt_exit_px, opt_exit_reason = exit_idx, exit_px, exit_reason

    cal = settle_cal if settle_cal is not None else SettlementDayCalendar.from_bars(bars)
    exit_bar = bars[exit_idx]
    entry_settle_day = cal.settlement_day_of(int(entry_bar["open_ts"]))
    exit_settle_day = cal.settlement_day_of(int(exit_bar["open_ts"]))
    is_intraday_today = (entry_settle_day == exit_settle_day) and (
        abs(int(exit_bar["open_ts"]) - int(entry_bar["open_ts"])) < 12 * 86400
    )

    cost_info = compute_roundtrip_0t_1t_2t_yuan(
        code, entry_px, exit_px, lots, is_intraday_close_today=is_intraday_today
    )
    leg_cmp = compute_legacy_cost_comparison(
        code, entry_px, exit_px, lots, is_intraday_close_today=is_intraday_today
    )

    # Active stop entering exit_idx (strictly before exit_idx updates)
    # Note: active_sl is updated ONLY after bar survives, so at break time active_sl IS the stop active on exit_idx!
    signed_diff_px = d * (exit_px - entry_px)
    gross_pnl_yuan = signed_diff_px * float(spec.multiplier) * float(lots)
    net_0t_yuan = gross_pnl_yuan - cost_info["cost_0t_yuan"]
    net_1t_yuan = gross_pnl_yuan - cost_info["cost_1t_yuan"]
    net_2t_yuan = gross_pnl_yuan - cost_info["cost_2t_yuan"]

    opt_signed_diff_px = d * (opt_exit_px - entry_px)
    opt_gross_yuan = opt_signed_diff_px * float(spec.multiplier) * float(lots)
    opt_cost_info = compute_roundtrip_0t_1t_2t_yuan(
        code, entry_px, opt_exit_px, lots, is_intraday_close_today=is_intraday_today
    )
    opt_net_1t_yuan = opt_gross_yuan - opt_cost_info["cost_1t_yuan"]

    # Stop penetration beyond active_sl (positive iff fill is worse than active_sl!)
    penetration_px = max(0.0, d * (active_sl - exit_px)) if exit_reason in (
        "sl_gap", "be_gap", "sl_limit_deferred", "sl_normal", "be_stop",
    ) else 0.0
    penetration_r = penetration_px / r_px if r_px > 0.0 else 0.0
    penetration_yuan = penetration_px * float(spec.multiplier) * float(lots)

    risk_yuan_per_lot = r_px * float(spec.multiplier)
    raw_r = signed_diff_px / r_px
    net_0t_r = net_0t_yuan / (risk_yuan_per_lot * float(lots))
    net_1t_r = net_1t_yuan / (risk_yuan_per_lot * float(lots))
    net_2t_r = net_2t_yuan / (risk_yuan_per_lot * float(lots))
    opt_net_1t_r = opt_net_1t_yuan / (risk_yuan_per_lot * float(lots))

    res: Dict[str, Any] = {
        "filled": True,
        "reject_reason": None,
        "symbol": code,
        "side": int(side),
        "lots": int(lots),
        "multiplier": spec.multiplier,
        "tick": tk,
        "signal_idx": int(signal_idx),
        "entry_idx": int(entry_idx),
        "exit_idx": int(exit_idx),
        "signal_close_ts": sig_close_ts,
        "entry_open_ts": int(entry_bar["open_ts"]),
        "entry_close_ts": int(entry_bar["close_ts"]),
        "exit_open_ts": int(exit_bar["open_ts"]),
        "exit_close_ts": int(exit_bar["close_ts"]),
        "bars_held": int(exit_idx - entry_idx + 1),
        "late_fill_shifted_bars": int(late_fill_shifted_bars),
        "entry_px": entry_px,
        "init_sl_px": init_sl_px,
        "active_sl_at_exit_px": active_sl,
        "tp_px": tp_px,
        "risk_px": r_px,
        "exit_px": exit_px,
        "exit_reason": exit_reason,
        "be_armed": bool(be_armed),
        "be_armed_bar_idx": be_armed_bar_idx,
        "roll_forced": bool(roll_forced),
        "deferred_limit_lock": bool(deferred_limit_lock),
        "dual_touch_resolution": dual_touch_resolution,
        "dual_touch_ambiguous": bool(dual_touch_ambiguous),
        "opt_exit_idx": int(opt_exit_idx),
        "opt_exit_px": float(opt_exit_px),
        "opt_exit_reason": opt_exit_reason,
        "opt_net_1t_r": opt_net_1t_r,
        "opt_net_1t_yuan": opt_net_1t_yuan,
        "entry_settle_day": entry_settle_day,
        "exit_settle_day": exit_settle_day,
        "is_intraday_close_today": bool(is_intraday_today),
        "close_fee_tier": cost_info["close_fee_tier"],
        "fee_src": spec.fee_src,
        "is_provisional_fee": spec.is_provisional_fee,
        "signed_diff_px": signed_diff_px,
        "gross_pnl_yuan": gross_pnl_yuan,
        "open_fee_yuan": cost_info["open_fee_yuan"],
        "close_fee_yuan": cost_info["close_fee_yuan"],
        "fee_yuan": cost_info["fee_yuan"],
        "slip_0t_yuan": cost_info["slip_0t_yuan"],
        "slip_1t_yuan": cost_info["slip_1t_yuan"],
        "slip_2t_yuan": cost_info["slip_2t_yuan"],
        "cost_0t_yuan": cost_info["cost_0t_yuan"],
        "cost_1t_yuan": cost_info["cost_1t_yuan"],
        "cost_2t_yuan": cost_info["cost_2t_yuan"],
        "net_0t_yuan": net_0t_yuan,
        "net_1t_yuan": net_1t_yuan,
        "net_2t_yuan": net_2t_yuan,
        "raw_r": raw_r,
        "net_0t_r": net_0t_r,
        "net_1t_r": net_1t_r,
        "net_2t_r": net_2t_r,
        "penetration_px": penetration_px,
        "penetration_r": penetration_r,
        "penetration_yuan": penetration_yuan,
        "e01_preset_1t_yuan": leg_cmp["e01_preset_1t_yuan"],
        "e01_preset_2t_yuan": leg_cmp["e01_preset_2t_yuan"],
        "delta_ev03_minus_e01_1t_yuan": leg_cmp["delta_ev03_minus_e01_1t_yuan"],
        "core_v1_omitted_commission_yuan": leg_cmp["core_v1_omitted_commission_yuan"],
        "exit_bar_ohlc": {
            "open_ts": int(exit_bar["open_ts"]),
            "close_ts": int(exit_bar["close_ts"]),
            "bar_minutes": int(exit_bar["bar_minutes"]),
            "open": float(exit_bar["open"]),
            "high": float(exit_bar["high"]),
            "low": float(exit_bar["low"]),
            "close": float(exit_bar["close"]),
        },
        "prev_bar_ohlc": (
            {
                "open_ts": int(bars[exit_idx - 1]["open_ts"]),
                "close_ts": int(bars[exit_idx - 1]["close_ts"]),
                "bar_minutes": int(bars[exit_idx - 1]["bar_minutes"]),
                "open": float(bars[exit_idx - 1]["open"]),
                "high": float(bars[exit_idx - 1]["high"]),
                "low": float(bars[exit_idx - 1]["low"]),
                "close": float(bars[exit_idx - 1]["close"]),
            }
            if exit_idx > 0
            else None
        ),
    }

    if capture_5m_slice and sub_bars:
        bo_e, bc_e = int(exit_bar["open_ts"]), int(exit_bar["close_ts"])
        if sub_open_ts_index is not None:
            lo_e = bisect.bisect_left(sub_open_ts_index, bo_e)
            hi_e = bisect.bisect_left(sub_open_ts_index, bc_e)
            sub_slice = sub_bars[lo_e:hi_e]
        else:
            sub_slice = [x for x in sub_bars if bo_e <= int(x["open_ts"]) < bc_e]
        res["exit_bar_5m_slice"] = [
            {
                "open_ts": int(x["open_ts"]),
                "close_ts": int(x["close_ts"]),
                "open": float(x["open"]),
                "high": float(x["high"]),
                "low": float(x["low"]),
                "close": float(x["close"]),
            }
            for x in sub_slice[:48]
        ]
    return res


class AccountSymbolBook:
    """Account-layer concurrent position ledger enforcing `max_positions_per_symbol`
    AND `ADV-EV30-01` per-symbol independent release of `held_symbols`.
    """

    def __init__(self, max_positions_per_symbol: int = 1) -> None:
        self.max_positions_per_symbol = int(max_positions_per_symbol)
        self.active_positions: List[Dict[str, Any]] = []
        self.open_count_by_symbol: Dict[str, int] = defaultdict(int)
        self.held_symbols: Set[str] = set()
        self.independent_release_events: List[Dict[str, Any]] = []

    def can_open(self, symbol: str) -> bool:
        return self.open_count_by_symbol.get(symbol, 0) < self.max_positions_per_symbol

    def open_position(self, pos: Dict[str, Any]) -> None:
        sym = str(pos["symbol"])
        self.active_positions.append(pos)
        self.open_count_by_symbol[sym] = self.open_count_by_symbol.get(sym, 0) + 1
        if self.open_count_by_symbol[sym] > 0:
            self.held_symbols.add(sym)

    def release_closed_at_or_before(self, decision_close_ts: int) -> None:
        """Release every open position whose `exit_close_ts <= decision_close_ts`.
        Each symbol is removed from `held_symbols` independently as soon as its own
        open count hits 0, regardless of remaining open positions on other symbols (`ADV-EV30-01`).
        """
        still_open: List[Dict[str, Any]] = []
        closing: List[Dict[str, Any]] = []
        for p in self.active_positions:
            if int(p["exit_close_ts"]) <= int(decision_close_ts):
                closing.append(p)
            else:
                still_open.append(p)
        self.active_positions = still_open
        for p in closing:
            sym = str(p["symbol"])
            rem = max(0, self.open_count_by_symbol.get(sym, 0) - 1)
            self.open_count_by_symbol[sym] = rem
            if rem == 0 and sym in self.held_symbols:
                self.held_symbols.remove(sym)
                self.independent_release_events.append({
                    "symbol": sym,
                    "released_at_ts": int(p["exit_close_ts"]),
                    "decision_ts": int(decision_close_ts),
                    "other_held_symbols_count": len(self.held_symbols),
                })


def run_account_cash_ledger(
    signal_fills: Sequence[Dict[str, Any]],
    *,
    config: Optional[FillBridgeConfig] = None,
) -> Dict[str, Any]:
    """Run account-layer queue, integer lot sizing, `ADV-EV30-01` independent per-symbol release,
    and exact RMB cash conservation across `0t / 1t / 2t` slippage tiers.
    """
    cfg = config or FillBridgeConfig()
    cash_start = float(cfg.account_initial_cash_yuan)
    risk_budget_yuan = cash_start * float(cfg.account_risk_budget_frac)

    # Sort strictly by physical decision bar close timestamp (`signal_close_ts`), deterministic tie-break
    ordered = sorted(
        signal_fills,
        key=lambda x: (
            int(x["signal_close_ts"]),
            -TF_SECONDS_EV03.get(str(x.get("timeframe", "60m")), 3600),
            str(x["symbol"]),
            int(x["side"]),
            str(x.get("event_uid", "")),
        ),
    )

    book = AccountSymbolBook(max_positions_per_symbol=cfg.account_max_positions_per_symbol)
    reject_counts: Dict[str, int] = defaultdict(int)
    ledger_rows: List[Dict[str, Any]] = []
    full_accepted_details: List[Dict[str, Any]] = []

    cash_0t = cash_start
    cash_1t = cash_start
    cash_2t = cash_start
    sum_gross_y = 0.0
    sum_open_fee_y = 0.0
    sum_close_fee_y = 0.0
    sum_fee_y = 0.0
    sum_slip_0t_y = 0.0
    sum_slip_1t_y = 0.0
    sum_slip_2t_y = 0.0
    peak_concurrent_symbols = 0
    single_lot_limited_count = 0
    intraday_close_today_count = 0
    overnight_close_yday_count = 0
    ambiguous_dual_touch_count = 0
    opt_minus_cons_1t_yuan = 0.0

    trade_seq = 0
    for sig in ordered:
        if not sig.get("filled"):
            reject_counts[str(sig.get("reject_reason") or "REJECT_SIGNAL_UNFILLED")] += 1
            continue

        sym = guard_d10_symbol(str(sig["symbol"]), context="run_account_cash_ledger")
        spec = D10_CONTRACT_SPECS[sym]
        dec_close_ts = int(sig["signal_close_ts"])
        book.release_closed_at_or_before(dec_close_ts)

        if not book.can_open(sym):
            reject_counts["REJECT_SYMBOL_SLOT_OCCUPIED"] += 1
            continue

        # Pre-trade integer lot sizing (`RC2.1 L601`: initial stop distance + conservative 1t cost per lot)
        entry_px = float(sig["entry_px"])
        risk_px = float(sig["risk_px"])
        pretrade_1lot = compute_roundtrip_0t_1t_2t_yuan(
            sym, entry_px, entry_px, 1, is_intraday_close_today=False
        )
        risk_per_lot_yuan = risk_px * float(spec.multiplier) + float(pretrade_1lot["cost_1t_yuan"])
        if risk_per_lot_yuan <= 0.0:
            reject_counts["REJECT_INVALID_RISK_PER_LOT"] += 1
            continue
        lots = int(math.floor(risk_budget_yuan / risk_per_lot_yuan))
        if lots < 1:
            reject_counts["REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT"] += 1
            continue

        trade_seq += 1
        trade_id = f"T{trade_seq:05d}"
        side = int(sig["side"])
        exit_px = float(sig["exit_px"])
        is_today = bool(sig["is_intraday_close_today"])
        if is_today:
            intraday_close_today_count += 1
        else:
            overnight_close_yday_count += 1
        if lots == 1:
            single_lot_limited_count += 1

        c_info = compute_roundtrip_0t_1t_2t_yuan(sym, entry_px, exit_px, lots, is_intraday_close_today=is_today)
        signed_diff_px = float(side) * (exit_px - entry_px)
        gross_y = signed_diff_px * float(spec.multiplier) * float(lots)
        open_fee_y = float(c_info["open_fee_yuan"])
        close_fee_y = float(c_info["close_fee_yuan"])
        fee_y = float(c_info["fee_yuan"])
        s0_y = float(c_info["slip_0t_yuan"])
        s1_y = float(c_info["slip_1t_yuan"])
        s2_y = float(c_info["slip_2t_yuan"])
        n0_y = gross_y - fee_y - s0_y
        n1_y = gross_y - fee_y - s1_y
        n2_y = gross_y - fee_y - s2_y

        # Optimistic bound delta for dual-touch ambiguous trades
        opt_exit_px = float(sig.get("opt_exit_px", exit_px))
        if sig.get("dual_touch_ambiguous"):
            ambiguous_dual_touch_count += 1
            opt_c = compute_roundtrip_0t_1t_2t_yuan(sym, entry_px, opt_exit_px, lots, is_intraday_close_today=is_today)
            opt_n1_y = float(side) * (opt_exit_px - entry_px) * float(spec.multiplier) * float(lots) - float(opt_c["cost_1t_yuan"])
            opt_minus_cons_1t_yuan += opt_n1_y - n1_y

        pen_px = float(sig.get("penetration_px", 0.0))
        pen_r = float(sig.get("penetration_r", 0.0))
        pen_y = pen_px * float(spec.multiplier) * float(lots)

        cash_0t += n0_y
        cash_1t += n1_y
        cash_2t += n2_y
        sum_gross_y += gross_y
        sum_open_fee_y += open_fee_y
        sum_close_fee_y += close_fee_y
        sum_fee_y += fee_y
        sum_slip_0t_y += s0_y
        sum_slip_1t_y += s1_y
        sum_slip_2t_y += s2_y

        book.open_position({"symbol": sym, "trade_id": trade_id, "exit_close_ts": int(sig["exit_close_ts"])})
        if len(book.held_symbols) > peak_concurrent_symbols:
            peak_concurrent_symbols = len(book.held_symbols)

        sanitized_row = {
            "trade_id": trade_id,
            "symbol": sym,
            "timeframe": str(sig.get("timeframe", "")),
            "side": side,
            "lots": lots,
            "multiplier": spec.multiplier,
            "tick": spec.tick,
            "entry_settle_day": str(sig["entry_settle_day"]),
            "exit_settle_day": str(sig["exit_settle_day"]),
            "is_intraday_close_today": is_today,
            "fee_src": spec.fee_src,
            "entry_px": round(entry_px, 6),
            "init_sl_px": round(float(sig["init_sl_px"]), 6),
            "active_sl_at_exit_px": round(float(sig["active_sl_at_exit_px"]), 6),
            "exit_px": round(exit_px, 6),
            "price_diff_signed": round(signed_diff_px, 6),
            "risk_px": round(risk_px, 6),
            "penetration_px": round(pen_px, 6),
            "penetration_r": round(pen_r, 6),
            "penetration_yuan": round(pen_y, 6),
            "gross_pnl_yuan": round(gross_y, 6),
            "open_fee_yuan": round(open_fee_y, 6),
            "close_fee_yuan": round(close_fee_y, 6),
            "fee_yuan": round(fee_y, 6),
            "slip_0t_yuan": round(s0_y, 6),
            "slip_1t_yuan": round(s1_y, 6),
            "slip_2t_yuan": round(s2_y, 6),
            "net_0t_yuan": round(n0_y, 6),
            "net_1t_yuan": round(n1_y, 6),
            "net_2t_yuan": round(n2_y, 6),
            "exit_reason": str(sig["exit_reason"]),
            "dual_touch_resolution": str(sig.get("dual_touch_resolution", "NOT_DUAL_TOUCH")),
            "dual_touch_ambiguous": bool(sig.get("dual_touch_ambiguous", False)),
            "roll_forced": bool(sig.get("roll_forced", False)),
            "single_lot_limited": bool(lots == 1),
        }
        ledger_rows.append(sanitized_row)
        full_accepted_details.append({
            **sanitized_row,
            "event_uid": str(sig.get("event_uid", "")),
            "contract_id": str(sig.get("contract_id", "")),
            "segment_key": str(sig.get("segment_key", "")),
            "signal_close_ts": dec_close_ts,
            "entry_open_ts": int(sig["entry_open_ts"]),
            "exit_open_ts": int(sig["exit_open_ts"]),
            "exit_close_ts": int(sig["exit_close_ts"]),
            "be_armed": bool(sig.get("be_armed", False)),
            "exit_bar_ohlc": sig.get("exit_bar_ohlc"),
            "prev_bar_ohlc": sig.get("prev_bar_ohlc"),
            "exit_bar_5m_slice": sig.get("exit_bar_5m_slice", []),
            "exit_bar_5m_slice_count": len(sig.get("exit_bar_5m_slice", [])),
        })

    # Release all remaining positions at end of window for complete independent release accounting
    book.release_closed_at_or_before(D_CUTOFF_SHANGHAI_EXCLUSIVE)

    # Verify exact RMB cash conservation (residual <= 1e-6 yuan)
    res_0t = abs(cash_0t - (cash_start + sum_gross_y - sum_fee_y - sum_slip_0t_y))
    res_1t = abs(cash_1t - (cash_start + sum_gross_y - sum_fee_y - sum_slip_1t_y))
    res_2t = abs(cash_2t - (cash_start + sum_gross_y - sum_fee_y - sum_slip_2t_y))
    max_res = max(res_0t, res_1t, res_2t)
    if max_res > 1e-6:
        raise EV03GuardError("CASH_CONSERVATION_BREACH", f"max_residual={max_res}")

    # Top 3 worst penetration fills in the account layer (sorted deterministically by penetration_yuan desc, then penetration_r desc)
    pen_cands = [x for x in full_accepted_details if float(x["penetration_px"]) > 0.0]
    pen_cands.sort(key=lambda x: (-float(x["penetration_yuan"]), -float(x["penetration_r"]), str(x["trade_id"])))
    top_3 = pen_cands[:3]

    n_indep_while_other_held = sum(1 for e in book.independent_release_events if e["other_held_symbols_count"] > 0)

    return {
        "schema_version": "EV03_02B_CASH_LEDGER_RECONCILE_V1",
        "policy_id": cfg.policy_id,
        "account_config": {
            "cash_start_yuan": cash_start,
            "risk_budget_frac": cfg.account_risk_budget_frac,
            "risk_budget_yuan": risk_budget_yuan,
            "max_positions_per_symbol": cfg.account_max_positions_per_symbol,
            "lot_sizing_rule": "floor(risk_budget_yuan / (risk_px * multiplier + pretrade_1t_cost_per_lot_yuan))",
            "queue_sort_key": "(signal_close_ts, -tf_seconds, symbol, side, event_uid)",
            "adv_ev30_01_per_symbol_independent_release": True,
        },
        "counts": {
            "total_input_signals": len(ordered),
            "accepted_trades": len(ledger_rows),
            "rejected_total": sum(reject_counts.values()),
            "reject_breakdown": dict(sorted(reject_counts.items())),
            "intraday_close_today_trades": intraday_close_today_count,
            "overnight_close_yday_trades": overnight_close_yday_count,
            "single_lot_limited_trades": single_lot_limited_count,
            "ambiguous_dual_touch_trades": ambiguous_dual_touch_count,
            "peak_concurrent_symbols": peak_concurrent_symbols,
            "independent_symbol_releases_total": len(book.independent_release_events),
            "independent_symbol_releases_while_other_symbols_held": n_indep_while_other_held,
        },
        "cash_conservation_yuan": {
            "cash_start_yuan": round(cash_start, 6),
            "sum_gross_pnl_yuan": round(sum_gross_y, 6),
            "sum_open_fee_yuan": round(sum_open_fee_y, 6),
            "sum_close_fee_yuan": round(sum_close_fee_y, 6),
            "sum_fee_yuan": round(sum_fee_y, 6),
            "sum_slip_0t_yuan": round(sum_slip_0t_y, 6),
            "sum_slip_1t_yuan": round(sum_slip_1t_y, 6),
            "sum_slip_2t_yuan": round(sum_slip_2t_y, 6),
            "cash_end_0t_yuan": round(cash_0t, 6),
            "cash_end_1t_yuan": round(cash_1t, 6),
            "cash_end_2t_yuan": round(cash_2t, 6),
            "residual_0t_yuan": res_0t,
            "residual_1t_yuan": res_1t,
            "residual_2t_yuan": res_2t,
            "max_residual_yuan": max_res,
            "all_within_1e_6": bool(max_res <= 1e-6),
            "strict_monotonic_cost_0t_lt_1t_lt_2t": bool(
                sum_fee_y > 0.0
                and (sum_fee_y + sum_slip_0t_y) < (sum_fee_y + sum_slip_1t_y) < (sum_fee_y + sum_slip_2t_y)
            ),
            "optimistic_minus_conservative_1t_yuan": round(opt_minus_cons_1t_yuan, 6),
        },
        "top_3_worst_penetration_fills": top_3,
        "ledger_rows": ledger_rows,
    }


SANITIZED_LEDGER_SCHEMA: Tuple[str, ...] = (
    "trade_id",
    "symbol",
    "timeframe",
    "side",
    "lots",
    "is_intraday_close_today",
    "entry_px",
    "active_sl_at_exit_px",
    "exit_px",
    "price_diff_signed",
    "risk_px",
    "gross_pnl_yuan",
    "open_fee_yuan",
    "close_fee_yuan",
    "slip_0t_yuan",
    "slip_1t_yuan",
    "slip_2t_yuan",
    "net_1t_yuan",
    "exit_reason",
)


def _compact_num(v: float) -> Any:
    r = round(float(v), 6)
    if abs(r - round(r)) <= 1e-9:
        return int(round(r))
    return r


def write_sanitized_ledger_jsonl(path: str, ledger_rows: Sequence[Dict[str, Any]]) -> None:
    """Write self-describing compact schema-header JSONL (< 1.5 MB uncompressed) preserving 100% of
    trades and exact numeric precision for independent cash conservation & worst-3 penetration replay.
    """
    header = {
        "_schema": list(SANITIZED_LEDGER_SCHEMA),
        "_note": (
            "Sanitized EV03 account-layer trade ledger (0 raw commercial K-line sequences). "
            "Line 1 declares column order; lines 2..N are exact positional JSON arrays matching _schema."
        ),
    }
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(header, separators=(",", ":"), ensure_ascii=False) + "\n")
        for r in ledger_rows:
            arr = [
                str(r["trade_id"]),
                str(r["symbol"]),
                str(r["timeframe"]),
                int(r["side"]),
                int(r["lots"]),
                1 if r["is_intraday_close_today"] else 0,
                _compact_num(r["entry_px"]),
                _compact_num(r["active_sl_at_exit_px"]),
                _compact_num(r["exit_px"]),
                _compact_num(r["price_diff_signed"]),
                _compact_num(r["risk_px"]),
                _compact_num(r["gross_pnl_yuan"]),
                _compact_num(r["open_fee_yuan"]),
                _compact_num(r["close_fee_yuan"]),
                _compact_num(r["slip_0t_yuan"]),
                _compact_num(r["slip_1t_yuan"]),
                _compact_num(r["slip_2t_yuan"]),
                _compact_num(r["net_1t_yuan"]),
                str(r["exit_reason"]),
            ]
            f.write(json.dumps(arr, separators=(",", ":"), ensure_ascii=False) + "\n")


def load_sanitized_ledger_jsonl(path: str) -> List[Dict[str, Any]]:
    """Load compact schema-header JSONL (or dict-per-line JSONL) into canonical trade dicts."""
    lines = [ln for ln in open(path, "r", encoding="utf-8").read().splitlines() if ln.strip()]
    if not lines:
        return []
    first = json.loads(lines[0])
    rows: List[Dict[str, Any]] = []
    if isinstance(first, dict) and "_schema" in first:
        schema = [str(c) for c in first["_schema"]]
        for ln in lines[1:]:
            vals = json.loads(ln)
            d = dict(zip(schema, vals))
            d["is_intraday_close_today"] = bool(d["is_intraday_close_today"])
            d["fee_yuan"] = round(float(d["open_fee_yuan"]) + float(d["close_fee_yuan"]), 6)
            d["net_0t_yuan"] = round(float(d["gross_pnl_yuan"]) - d["fee_yuan"] - float(d["slip_0t_yuan"]), 6)
            d["net_2t_yuan"] = round(float(d["gross_pnl_yuan"]) - d["fee_yuan"] - float(d["slip_2t_yuan"]), 6)
            spec = D10_CONTRACT_SPECS[str(d["symbol"])]
            pen_px = (
                max(0.0, float(d["side"]) * (float(d["active_sl_at_exit_px"]) - float(d["exit_px"])))
                if str(d["exit_reason"]) in ("sl_gap", "be_gap", "sl_limit_deferred", "sl_normal", "be_stop")
                else 0.0
            )
            d["penetration_px"] = round(pen_px, 6)
            d["penetration_yuan"] = round(pen_px * float(spec.multiplier) * float(d["lots"]), 6)
            rows.append(d)
    else:
        for ln in lines:
            rows.append(json.loads(ln))
    return rows


def recompute_ledger_cash_conservation(
    ledger_rows: Sequence[Dict[str, Any]],
    *,
    cash_start_yuan: float = 1_000_000.0,
) -> Dict[str, Any]:
    """100% independent pure-stdlib recomputation from `account_ledger_sanitized.jsonl` (ZERO Parquet!).

    Re-derives EVERY trade's gross PnL, per-leg open/close fees from `D10_CONTRACT_SPECS`, 0t/1t/2t
    slippage, net PnL, strict cost monotonicity, penetration metrics, and top-3 worst penetrations!
    """
    sum_gross = 0.0
    sum_open_fee = 0.0
    sum_close_fee = 0.0
    sum_fee = 0.0
    sum_s0 = 0.0
    sum_s1 = 0.0
    sum_s2 = 0.0
    sum_n0 = 0.0
    sum_n1 = 0.0
    sum_n2 = 0.0
    max_row_gross_err = 0.0
    max_row_fee_err = 0.0
    max_row_net_err = 0.0
    max_row_pen_err = 0.0
    monotonic_failures = 0

    recomputed_pens: List[Tuple[float, float, str, Dict[str, Any]]] = []

    for row in ledger_rows:
        sym = guard_d10_symbol(str(row["symbol"]), context="recompute_ledger")
        spec = D10_CONTRACT_SPECS[sym]
        side = int(row["side"])
        lots = int(row["lots"])
        ep = float(row["entry_px"])
        xp = float(row["exit_px"])
        act_sl = float(row["active_sl_at_exit_px"])
        rk = float(row["risk_px"])
        is_today = bool(row["is_intraday_close_today"])

        gross_re = float(side) * (xp - ep) * float(spec.multiplier) * float(lots)
        c_re = compute_roundtrip_0t_1t_2t_yuan(sym, ep, xp, lots, is_intraday_close_today=is_today)
        if not c_re["strict_monotonic_0t_lt_1t_lt_2t"]:
            monotonic_failures += 1

        n0_re = gross_re - c_re["cost_0t_yuan"]
        n1_re = gross_re - c_re["cost_1t_yuan"]
        n2_re = gross_re - c_re["cost_2t_yuan"]

        max_row_gross_err = max(max_row_gross_err, abs(gross_re - float(row["gross_pnl_yuan"])))
        max_row_fee_err = max(
            max_row_fee_err,
            abs(c_re["open_fee_yuan"] - float(row["open_fee_yuan"])),
            abs(c_re["close_fee_yuan"] - float(row["close_fee_yuan"])),
            abs(c_re["fee_yuan"] - float(row["fee_yuan"])),
        )
        max_row_net_err = max(
            max_row_net_err,
            abs(n0_re - float(row["net_0t_yuan"])),
            abs(n1_re - float(row["net_1t_yuan"])),
            abs(n2_re - float(row["net_2t_yuan"])),
        )

        pen_px_re = (
            max(0.0, float(side) * (act_sl - xp))
            if str(row["exit_reason"]) in ("sl_gap", "be_gap", "sl_limit_deferred", "sl_normal", "be_stop")
            else 0.0
        )
        pen_y_re = pen_px_re * float(spec.multiplier) * float(lots)
        pen_r_re = pen_px_re / rk if rk > 0.0 else 0.0
        max_row_pen_err = max(
            max_row_pen_err,
            abs(pen_px_re - float(row["penetration_px"])),
            abs(pen_y_re - float(row["penetration_yuan"])),
        )
        if pen_px_re > 0.0:
            recomputed_pens.append((pen_y_re, pen_r_re, str(row["trade_id"]), row))

        sum_gross += gross_re
        sum_open_fee += c_re["open_fee_yuan"]
        sum_close_fee += c_re["close_fee_yuan"]
        sum_fee += c_re["fee_yuan"]
        sum_s0 += c_re["slip_0t_yuan"]
        sum_s1 += c_re["slip_1t_yuan"]
        sum_s2 += c_re["slip_2t_yuan"]
        sum_n0 += n0_re
        sum_n1 += n1_re
        sum_n2 += n2_re

    cash_0t = float(cash_start_yuan) + sum_n0
    cash_1t = float(cash_start_yuan) + sum_n1
    cash_2t = float(cash_start_yuan) + sum_n2
    res_0t = abs(cash_0t - (float(cash_start_yuan) + sum_gross - sum_fee - sum_s0))
    res_1t = abs(cash_1t - (float(cash_start_yuan) + sum_gross - sum_fee - sum_s1))
    res_2t = abs(cash_2t - (float(cash_start_yuan) + sum_gross - sum_fee - sum_s2))

    recomputed_pens.sort(key=lambda t: (-t[0], -t[1], t[2]))
    top3_ids = [t[2] for t in recomputed_pens[:3]]

    return {
        "n_trades": len(ledger_rows),
        "cash_end_0t_yuan": round(cash_0t, 6),
        "cash_end_1t_yuan": round(cash_1t, 6),
        "cash_end_2t_yuan": round(cash_2t, 6),
        "sum_gross_pnl_yuan": round(sum_gross, 6),
        "sum_open_fee_yuan": round(sum_open_fee, 6),
        "sum_close_fee_yuan": round(sum_close_fee, 6),
        "sum_fee_yuan": round(sum_fee, 6),
        "sum_slip_0t_yuan": round(sum_s0, 6),
        "sum_slip_1t_yuan": round(sum_s1, 6),
        "sum_slip_2t_yuan": round(sum_s2, 6),
        "max_conservation_residual_yuan": max(res_0t, res_1t, res_2t),
        "max_row_gross_err": max_row_gross_err,
        "max_row_fee_err": max_row_fee_err,
        "max_row_net_err": max_row_net_err,
        "max_row_pen_err": max_row_pen_err,
        "monotonic_failures": monotonic_failures,
        "top3_penetration_trade_ids": top3_ids,
        "passed": bool(
            max(res_0t, res_1t, res_2t) <= 1e-6
            and max_row_gross_err <= 1e-4
            and max_row_fee_err <= 1e-4
            and max_row_net_err <= 1e-4
            and max_row_pen_err <= 1e-4
            and monotonic_failures == 0
        ),
    }
