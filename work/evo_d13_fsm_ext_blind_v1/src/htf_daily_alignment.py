"""CORE.HTF_DAILY_ALIGNMENT@v1 — Completed trading-day aggregation, R21 rollover isolation, and R35 decoupled HTF operators.

Pure Python 3.9+ standard library only.
- Three independent R35 interfaces: align_asof, htf_ma_{direction,slope,acceleration}, alignment.
- Supports all 11 periods in P; materializes daily MA [5, 10, 20, 60] and reference alignment L0..L4.
- Daily acceleration is DERIVED_ON_DEMAND only (not materialized).
- Strict causality: closed_trading_date < D, confirmed on first valid completed 30m bar of next trading day.
- Zero cross-segment price splicing (95 rollover days isolated as UNKNOWN_ROLLOVER_DAY).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    FAN_LAYERS_5,
    HTF_DAILY_ATR_PERIOD,
    HTF_DAILY_MA_PERIODS_4,
    MA_PERIODS_11,
    PRICE_SCALE,
)
from .canonical import sgn_int

_PERIOD_SET = frozenset(MA_PERIODS_11)


# ---------------------------------------------------------------------------
# R35 Three Independent Parameterized Interfaces
# ---------------------------------------------------------------------------

def align_asof(
    *,
    source_timeframe: str,
    target_timeframe: str,
    decision_at: int,
    confirmed_at: Optional[int],
    available_at: Optional[int],
    closed_trading_date: Optional[str] = None,
    current_trading_date: Optional[str] = None,
) -> bool:
    """Strict causal as-of alignment predicate between arbitrary source and target timeframes."""
    if not source_timeframe or not target_timeframe:
        raise ValueError("INVALID_TIMEFRAME_SPEC")
    if confirmed_at is None or available_at is None:
        return False
    if int(confirmed_at) > int(decision_at) or int(available_at) > int(decision_at):
        return False
    if int(confirmed_at) > int(available_at):
        return False
    if closed_trading_date is not None and current_trading_date is not None:
        if str(closed_trading_date) >= str(current_trading_date):
            return False
    return True


def htf_ma_direction(daily_closes_int: Sequence[int], period: int, direction: int = 1) -> Optional[int]:
    """Exact sign(s * (C_d - C_{d-p})) without ATR denominator (supports all 11 periods in P)."""
    p = int(period)
    if p not in _PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{period}")
    s = int(direction)
    if s not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction}")
    if len(daily_closes_int) < p + 1:
        return None
    diff = s * (int(daily_closes_int[-1]) - int(daily_closes_int[-1 - p]))
    return sgn_int(diff)


def htf_ma_slope(
    daily_closes_int: Sequence[int],
    period: int,
    direction: int,
    daily_atr14_scaled: Optional[float],
) -> Optional[float]:
    """s * Delta MA^D_p(d) / ATR14^D_raw(d) (supports all 11 periods in P)."""
    p = int(period)
    if p not in _PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{period}")
    s = int(direction)
    if s not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction}")
    if len(daily_closes_int) < p + 1:
        return None
    if daily_atr14_scaled is None or not math.isfinite(daily_atr14_scaled) or daily_atr14_scaled <= 0.0:
        return None
    diff = s * (int(daily_closes_int[-1]) - int(daily_closes_int[-1 - p]))
    return float(diff) / (float(p) * float(daily_atr14_scaled))


def htf_ma_acceleration(
    daily_closes_int: Sequence[int],
    period: int,
    direction: int,
    daily_atr14_scaled: Optional[float],
) -> Optional[float]:
    """DERIVED_ON_DEMAND daily MA acceleration (supports all 11 periods in P; not materialized)."""
    p = int(period)
    if p not in _PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{period}")
    s = int(direction)
    if s not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction}")
    if len(daily_closes_int) < p + 2:
        return None
    if daily_atr14_scaled is None or not math.isfinite(daily_atr14_scaled) or daily_atr14_scaled <= 0.0:
        return None
    d_cur = s * (int(daily_closes_int[-1]) - int(daily_closes_int[-1 - p]))
    d_prev = s * (int(daily_closes_int[-2]) - int(daily_closes_int[-2 - p]))
    return float(d_cur - d_prev) / (float(p) * float(daily_atr14_scaled))


def alignment(
    *,
    source_timeframe: str,
    source_ma_set: Sequence[int],
    target_timeframe: str,
    target_ma_set: Sequence[int],
    source_dirs: Dict[int, Optional[int]],
    target_dirs: Dict[int, Optional[int]],
) -> Tuple[Optional[float], int]:
    """Generalized cross-timeframe direction alignment over arbitrary legal MA sets."""
    if not source_timeframe or not target_timeframe:
        raise ValueError("INVALID_TIMEFRAME_SPEC")
    for p in source_ma_set:
        if int(p) not in _PERIOD_SET:
            raise ValueError(f"ILLEGAL_SOURCE_MA:{p}")
    for n in target_ma_set:
        if int(n) not in _PERIOD_SET:
            raise ValueError(f"ILLEGAL_TARGET_MA:{n}")

    valid_pairs = 0
    acc = 0
    for p in source_ma_set:
        sd = source_dirs.get(int(p))
        if sd is None:
            continue
        for n in target_ma_set:
            td = target_dirs.get(int(n))
            if td is None:
                continue
            valid_pairs += 1
            acc += int(sd) * int(td)
    if valid_pairs == 0:
        return None, 0
    return float(acc) / float(valid_pairs), valid_pairs


# ---------------------------------------------------------------------------
# Causal Completed-Trading-Day Streaming Engine (Per Symbol)
# ---------------------------------------------------------------------------

def build_symbol_htf_daily_alignment(
    *,
    symbol_bars: Sequence[Dict[str, Any]],
    non_obs_reasons_by_seg_td: Dict[Tuple[str, str], Sequence[str]],
    bar_30m_dir_by_key: Dict[Tuple[str, str, int], Dict[int, Optional[int]]],
    direction: int = 1,
    price_scale: int = PRICE_SCALE,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Causally stream one symbol's 30m decision bars, closing trading days only on next day's first bar.

    Returns:
      - htf_rows: per-bar materialized HTF alignment rows
      - htf_events: newly confirmed HTF_DAILY events (for Table 5)
      - day_audit: R21 day-level conservation & rollover isolation summary for this symbol
    """
    s = int(direction)
    ordered = sorted(symbol_bars, key=lambda r: (int(r["close_ts"]), int(r["bar_idx_in_segment"])))

    # Per-segment daily valid OHLC history (strictly isolated per segment; NEVER spliced across segments!)
    seg_daily_c: Dict[str, List[int]] = defaultdict(list)
    seg_daily_tr: Dict[str, List[int]] = defaultdict(list)
    seg_sum_tr14: Dict[str, int] = defaultdict(int)
    seg_prev_valid_tdi: Dict[str, Optional[int]] = {}
    seg_last_snap: Dict[str, Dict[str, Any]] = {}
    seg_prev_dirs: Dict[str, Dict[int, Optional[int]]] = defaultdict(lambda: {p: None for p in HTF_DAILY_MA_PERIODS_4})

    # In-progress current trading day accumulator (NEVER visible to bars of the same trading_date!)
    cur_td: Optional[str] = None
    cur_tdi: Optional[int] = None
    cur_in_prog: Dict[str, Dict[str, Any]] = {}

    htf_rows: List[Dict[str, Any]] = []
    htf_events: List[Dict[str, Any]] = []
    day_records: List[Dict[str, Any]] = []

    def _classify_and_close_day(
        td_closed: str,
        tdi_closed: int,
        seg_map: Dict[str, Dict[str, Any]],
        confirm_bar: Optional[Dict[str, Any]],
    ) -> None:
        seg_ids = sorted(seg_map.keys())
        n_segs = len(seg_ids)
        all_skinds = set()
        night_segs = set()
        for sg, acc in seg_map.items():
            all_skinds.update(acc["session_kinds"])
            if "NIGHT" in acc["session_kinds"]:
                night_segs.add(sg)

        if n_segs > 1:
            r21_cat = "two_seg_night_split" if len(night_segs) >= 2 else "two_seg_day_night_split"
        else:
            r21_cat = "single_seg_day_and_night" if ("DAY" in all_skinds and "NIGHT" in all_skinds) else "single_seg_day_only"

        day_records.append(
            {
                "trading_date": td_closed,
                "n_segments": n_segs,
                "r21_category": r21_cat,
                "confirmed_in_pre20": confirm_bar is not None,
            }
        )
        if confirm_bar is None:
            return

        conf_ts = int(confirm_bar["close_ts"])
        avail_ts = int(confirm_bar["available_at"])
        conf_seg = str(confirm_bar["segment_id"])
        conf_cid = str(confirm_bar["contract_id"])
        conf_bidx = int(confirm_bar["bar_idx_in_segment"])
        conf_sym = str(confirm_bar["symbol"])

        if n_segs > 1:
            # Cross-segment rollover day -> strictly UNKNOWN_ROLLOVER_DAY, reset affected segments
            for sg in seg_ids:
                seg_daily_c[sg].clear()
                seg_daily_tr[sg].clear()
                seg_sum_tr14[sg] = 0
                seg_prev_valid_tdi[sg] = None
                seg_prev_dirs[sg] = {p: None for p in HTF_DAILY_MA_PERIODS_4}
                seg_last_snap[sg] = {
                    "closed_trading_date": td_closed,
                    "htf_confirmed_at": conf_ts,
                    "htf_available_at": avail_ts,
                    "htf_source_segment_id": sg,
                    "htf_daily_valid_count": 0,
                    "htf_daily_status": "UNKNOWN_ROLLOVER_DAY",
                    "htf_daily_atr14_raw": None,
                    "daily_dirs": {p: None for p in HTF_DAILY_MA_PERIODS_4},
                    "daily_slopes": {p: None for p in HTF_DAILY_MA_PERIODS_4},
                    "daily_ready": {p: False for p in HTF_DAILY_MA_PERIODS_4},
                    "daily_slope_ready": {p: False for p in HTF_DAILY_MA_PERIODS_4},
                }
            if conf_seg in seg_map:
                ev_time = int(seg_map[conf_seg]["last_close_ts"])
                htf_events.append(
                    {
                        "symbol": conf_sym,
                        "contract_id": conf_cid,
                        "segment_id": conf_seg,
                        "bar_idx_in_segment": conf_bidx,
                        "event_bar_idx": int(seg_map[conf_seg]["last_bar_idx"]),
                        "confirmation_bar_idx": conf_bidx,
                        "timeframe": "1D",
                        "parent_timeframe": "30m",
                        "subject_type": "HTF_DAILY",
                        "subject_id": "DAILY_SNAPSHOT",
                        "event_type": "HTF_DAILY_SNAPSHOT_CONFIRMED",
                        "direction_s": s,
                        "transition_origin": "OBSERVED_TRANSITION",
                        "event_time": ev_time,
                        "observed_at": conf_ts,
                        "confirmed_at": conf_ts,
                        "available_at": avail_ts,
                        "payload": {
                            "closed_trading_date": td_closed,
                            "htf_daily_status": "UNKNOWN_ROLLOVER_DAY",
                            "htf_daily_valid_count": 0,
                        },
                        "unknown_reason": "UNKNOWN_ROLLOVER_DAY",
                    }
                )
            return

        # Single-segment completed day
        sg = seg_ids[0]
        acc = seg_map[sg]
        skinds = acc["session_kinds"]
        non_obs_rc = set(non_obs_reasons_by_seg_td.get((sg, td_closed), ()))

        if (not acc["all_valid"]) or acc["any_gap"]:
            day_quality = "UNKNOWN_INCOMPLETE_DAY"
        elif "DAY" in skinds and "NIGHT" in skinds:
            day_quality = "VALID"
        elif "DAY" in skinds and "NIGHT" not in skinds:
            if (
                "POST_HOLIDAY_NO_NIGHT_SESSION" in non_obs_rc
                and "FIRST_LISTED_OR_YEAR_START_NO_NIGHT" not in non_obs_rc
                and "NO_NIGHT_BARS_RECORDED_SCHEDULE_OR_ILLIQUID" not in non_obs_rc
            ):
                day_quality = "VALID_WITH_SCHEDULED_CLOSURE"
            else:
                day_quality = "UNKNOWN_SESSION_COMPLETENESS"
        else:
            day_quality = "UNKNOWN_INCOMPLETE_DAY"

        # Check same-contract missing trading day gap
        prev_tdi = seg_prev_valid_tdi.get(sg)
        if prev_tdi is not None and tdi_closed != prev_tdi + 1:
            seg_daily_c[sg].clear()
            seg_daily_tr[sg].clear()
            seg_sum_tr14[sg] = 0
            seg_prev_dirs[sg] = {p: None for p in HTF_DAILY_MA_PERIODS_4}

        if day_quality in ("VALID", "VALID_WITH_SCHEDULED_CLOSURE"):
            dh = int(acc["high_int"])
            dl = int(acc["low_int"])
            dc = int(acc["close_int"])
            if seg_daily_c[sg]:
                prev_dc = seg_daily_c[sg][-1]
                dtr = max(dh - dl, abs(dh - prev_dc), abs(dl - prev_dc))
                seg_daily_tr[sg].append(dtr)
                seg_sum_tr14[sg] += dtr
                if len(seg_daily_tr[sg]) > HTF_DAILY_ATR_PERIOD:
                    seg_sum_tr14[sg] -= seg_daily_tr[sg][-(HTF_DAILY_ATR_PERIOD + 1)]
            seg_daily_c[sg].append(dc)
            seg_prev_valid_tdi[sg] = tdi_closed

            vcnt = len(seg_daily_c[sg])
            if len(seg_daily_tr[sg]) >= HTF_DAILY_ATR_PERIOD and seg_sum_tr14[sg] > 0:
                atr14_d_scaled: Optional[float] = float(seg_sum_tr14[sg]) / float(HTF_DAILY_ATR_PERIOD)
                atr14_d_raw: Optional[float] = atr14_d_scaled / float(price_scale)
            else:
                atr14_d_scaled = None
                atr14_d_raw = None

            daily_dirs: Dict[int, Optional[int]] = {}
            daily_slopes: Dict[int, Optional[float]] = {}
            daily_ready: Dict[int, bool] = {}
            daily_slope_ready: Dict[int, bool] = {}
            for p in HTF_DAILY_MA_PERIODS_4:
                d_dir = htf_ma_direction(seg_daily_c[sg], p, s)
                d_slp = htf_ma_slope(seg_daily_c[sg], p, s, atr14_d_scaled)
                daily_dirs[p] = d_dir
                daily_slopes[p] = d_slp
                daily_ready[p] = d_dir is not None
                daily_slope_ready[p] = d_slp is not None

            eff_status = "UNKNOWN_DAILY_WARMUP" if vcnt < (HTF_DAILY_MA_PERIODS_4[0] + 1) else day_quality
            seg_last_snap[sg] = {
                "closed_trading_date": td_closed,
                "htf_confirmed_at": conf_ts,
                "htf_available_at": avail_ts,
                "htf_source_segment_id": sg,
                "htf_daily_valid_count": vcnt,
                "htf_daily_status": eff_status,
                "htf_daily_atr14_raw": atr14_d_raw,
                "daily_dirs": daily_dirs,
                "daily_slopes": daily_slopes,
                "daily_ready": daily_ready,
                "daily_slope_ready": daily_slope_ready,
            }

            if conf_seg == sg:
                ev_time = int(acc["last_close_ts"])
                htf_events.append(
                    {
                        "symbol": conf_sym,
                        "contract_id": conf_cid,
                        "segment_id": conf_seg,
                        "bar_idx_in_segment": conf_bidx,
                        "event_bar_idx": int(acc["last_bar_idx"]),
                        "confirmation_bar_idx": conf_bidx,
                        "timeframe": "1D",
                        "parent_timeframe": "30m",
                        "subject_type": "HTF_DAILY",
                        "subject_id": "DAILY_SNAPSHOT",
                        "event_type": "HTF_DAILY_SNAPSHOT_CONFIRMED",
                        "direction_s": s,
                        "transition_origin": "INITIAL_OBSERVATION" if vcnt == 1 else "OBSERVED_TRANSITION",
                        "event_time": ev_time,
                        "observed_at": conf_ts,
                        "confirmed_at": conf_ts,
                        "available_at": avail_ts,
                        "payload": {
                            "closed_trading_date": td_closed,
                            "htf_daily_status": eff_status,
                            "htf_daily_valid_count": vcnt,
                        },
                        "unknown_reason": "NONE" if eff_status in ("VALID", "VALID_WITH_SCHEDULED_CLOSURE") else eff_status,
                    }
                )
                for p in HTF_DAILY_MA_PERIODS_4:
                    prev_d = seg_prev_dirs[sg].get(p)
                    cur_d = daily_dirs[p]
                    if prev_d is not None and cur_d is not None and cur_d != prev_d:
                        htf_events.append(
                            {
                                "symbol": conf_sym,
                                "contract_id": conf_cid,
                                "segment_id": conf_seg,
                                "bar_idx_in_segment": conf_bidx,
                                "event_bar_idx": int(acc["last_bar_idx"]),
                                "confirmation_bar_idx": conf_bidx,
                                "timeframe": "1D",
                                "parent_timeframe": "30m",
                                "subject_type": "HTF_DAILY",
                                "subject_id": f"DAILY_MA_{p}",
                                "event_type": "HTF_DAILY_MA_DIR_CHANGE",
                                "direction_s": s,
                                "transition_origin": "OBSERVED_TRANSITION",
                                "event_time": ev_time,
                                "observed_at": conf_ts,
                                "confirmed_at": conf_ts,
                                "available_at": avail_ts,
                                "payload": {
                                    "closed_trading_date": td_closed,
                                    "ma_period": p,
                                    "previous_sign": prev_d,
                                    "current_sign": cur_d,
                                },
                                "unknown_reason": "NONE",
                            }
                        )
                    seg_prev_dirs[sg][p] = cur_d
        else:
            seg_daily_c[sg].clear()
            seg_daily_tr[sg].clear()
            seg_sum_tr14[sg] = 0
            seg_prev_valid_tdi[sg] = None
            seg_prev_dirs[sg] = {p: None for p in HTF_DAILY_MA_PERIODS_4}
            seg_last_snap[sg] = {
                "closed_trading_date": td_closed,
                "htf_confirmed_at": conf_ts,
                "htf_available_at": avail_ts,
                "htf_source_segment_id": sg,
                "htf_daily_valid_count": 0,
                "htf_daily_status": day_quality,
                "htf_daily_atr14_raw": None,
                "daily_dirs": {p: None for p in HTF_DAILY_MA_PERIODS_4},
                "daily_slopes": {p: None for p in HTF_DAILY_MA_PERIODS_4},
                "daily_ready": {p: False for p in HTF_DAILY_MA_PERIODS_4},
                "daily_slope_ready": {p: False for p in HTF_DAILY_MA_PERIODS_4},
            }
            if conf_seg == sg:
                ev_time = int(acc["last_close_ts"])
                htf_events.append(
                    {
                        "symbol": conf_sym,
                        "contract_id": conf_cid,
                        "segment_id": conf_seg,
                        "bar_idx_in_segment": conf_bidx,
                        "event_bar_idx": int(acc["last_bar_idx"]),
                        "confirmation_bar_idx": conf_bidx,
                        "timeframe": "1D",
                        "parent_timeframe": "30m",
                        "subject_type": "HTF_DAILY",
                        "subject_id": "DAILY_SNAPSHOT",
                        "event_type": "HTF_DAILY_SNAPSHOT_CONFIRMED",
                        "direction_s": s,
                        "transition_origin": "OBSERVED_TRANSITION",
                        "event_time": ev_time,
                        "observed_at": conf_ts,
                        "confirmed_at": conf_ts,
                        "available_at": avail_ts,
                        "payload": {
                            "closed_trading_date": td_closed,
                            "htf_daily_status": day_quality,
                            "htf_daily_valid_count": 0,
                        },
                        "unknown_reason": day_quality,
                    }
                )

    for b in ordered:
        td = str(b["trading_date"])
        tdi = int(b["trading_day_idx"])
        seg = str(b["segment_id"])

        if cur_td is not None and td != cur_td:
            if td < cur_td:
                raise ValueError(f"NON_MONOTONIC_TRADING_DATE:{b['symbol']}:{cur_td}->{td}")
            assert cur_tdi is not None
            _classify_and_close_day(cur_td, cur_tdi, cur_in_prog, b)
            cur_in_prog = {}
        cur_td = td
        cur_tdi = tdi

        # Emit strictly causal row for current bar using ONLY prior confirmed snapshot of its own segment!
        snap = seg_last_snap.get(seg)
        if snap is not None and not align_asof(
            source_timeframe="1D",
            target_timeframe="30m",
            decision_at=int(b["decision_at"]),
            confirmed_at=snap["htf_confirmed_at"],
            available_at=snap["htf_available_at"],
            closed_trading_date=snap["closed_trading_date"],
            current_trading_date=td,
        ):
            raise AssertionError(f"CAUSAL_HTF_ALIGNMENT_VIOLATION:{b['bar_id']}")

        row: Dict[str, Any] = {
            "bar_id": b["bar_id"],
            "symbol": b["symbol"],
            "symbol_group": b["symbol_group"],
            "contract_id": b["contract_id"],
            "segment_id": seg,
            "bar_idx_in_segment": int(b["bar_idx_in_segment"]),
            "close_ts": int(b["close_ts"]),
            "available_at": int(b["available_at"]),
            "decision_at": int(b["decision_at"]),
            "year": int(b["year"]),
        }
        if snap is None:
            row.update(
                {
                    "closed_trading_date": None,
                    "htf_confirmed_at": None,
                    "htf_available_at": None,
                    "htf_source_segment_id": None,
                    "htf_daily_valid_count": 0,
                    "htf_daily_status": "NOT_YET_CONFIRMED",
                    "htf_daily_atr14_raw": None,
                }
            )
            for p in HTF_DAILY_MA_PERIODS_4:
                row[f"daily_ma{p}_direction"] = None
                row[f"daily_ma{p}_slope_atr14"] = None
                row[f"daily_ma{p}_ready"] = False
                row[f"daily_ma{p}_slope_ready"] = False
            for lname, _ in FAN_LAYERS_5:
                row[f"htf_alignment_{lname}"] = None
                row[f"htf_alignment_valid_count_{lname}"] = 0
        else:
            row.update(
                {
                    "closed_trading_date": snap["closed_trading_date"],
                    "htf_confirmed_at": snap["htf_confirmed_at"],
                    "htf_available_at": snap["htf_available_at"],
                    "htf_source_segment_id": snap["htf_source_segment_id"],
                    "htf_daily_valid_count": snap["htf_daily_valid_count"],
                    "htf_daily_status": snap["htf_daily_status"],
                    "htf_daily_atr14_raw": snap["htf_daily_atr14_raw"],
                }
            )
            for p in HTF_DAILY_MA_PERIODS_4:
                row[f"daily_ma{p}_direction"] = snap["daily_dirs"][p]
                row[f"daily_ma{p}_slope_atr14"] = snap["daily_slopes"][p]
                row[f"daily_ma{p}_ready"] = snap["daily_ready"][p]
                row[f"daily_ma{p}_slope_ready"] = snap["daily_slope_ready"][p]
            dirs_30m = bar_30m_dir_by_key.get((str(b["symbol"]), str(b["contract_id"]), int(b["bar_idx_in_segment"])), {})
            for lname, members in FAN_LAYERS_5:
                score, vcnt = alignment(
                    source_timeframe="1D",
                    source_ma_set=HTF_DAILY_MA_PERIODS_4,
                    target_timeframe="30m",
                    target_ma_set=members,
                    source_dirs=snap["daily_dirs"],
                    target_dirs=dirs_30m,
                )
                row[f"htf_alignment_{lname}"] = score
                row[f"htf_alignment_valid_count_{lname}"] = vcnt
        htf_rows.append(row)

        # Accumulate current bar into in-progress day (ONLY used after current_td ends!)
        hi, li, oi, ci = int(b["high_int"]), int(b["low_int"]), int(b["open_int"]), int(b["close_int"])
        if seg not in cur_in_prog:
            cur_in_prog[seg] = {
                "open_int": oi,
                "high_int": hi,
                "low_int": li,
                "close_int": ci,
                "last_close_ts": int(b["close_ts"]),
                "last_bar_idx": int(b["bar_idx_in_segment"]),
                "session_kinds": {str(b["session_kind"])},
                "all_valid": bool(b["valid_ohlc"]),
                "any_gap": bool(b["gap_break"]),
            }
        else:
            acc = cur_in_prog[seg]
            acc["high_int"] = max(acc["high_int"], hi)
            acc["low_int"] = min(acc["low_int"], li)
            acc["close_int"] = ci
            acc["last_close_ts"] = int(b["close_ts"])
            acc["last_bar_idx"] = int(b["bar_idx_in_segment"])
            acc["session_kinds"].add(str(b["session_kind"]))
            acc["all_valid"] = acc["all_valid"] and bool(b["valid_ohlc"])
            acc["any_gap"] = acc["any_gap"] or bool(b["gap_break"])

    # Record final open day of PRE20 in day_audit (unconfirmed in PRE20, zero lookahead)
    if cur_td is not None and cur_tdi is not None:
        _classify_and_close_day(cur_td, cur_tdi, cur_in_prog, None)

    cat_counts: Dict[str, int] = {
        "single_seg_day_and_night": 0,
        "single_seg_day_only": 0,
        "two_seg_day_night_split": 0,
        "two_seg_night_split": 0,
    }
    for rec in day_records:
        cat_counts[rec["r21_category"]] += 1

    day_audit = {
        "total_trading_days": len(day_records),
        "rollover_trading_days": cat_counts["two_seg_day_night_split"] + cat_counts["two_seg_night_split"],
        "r21_breakdown": cat_counts,
    }
    return htf_rows, htf_events, day_audit


def htf_daily_table_col_specs() -> List[Tuple[str, str]]:
    cols: List[Tuple[str, str]] = [
        ("bar_id", "string"),
        ("symbol", "string"),
        ("symbol_group", "string"),
        ("contract_id", "string"),
        ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"),
        ("close_ts", "int64"),
        ("available_at", "int64"),
        ("decision_at", "int64"),
        ("year", "int32"),
        ("closed_trading_date", "string"),
        ("htf_confirmed_at", "int64"),
        ("htf_available_at", "int64"),
        ("htf_source_segment_id", "string"),
        ("htf_daily_valid_count", "int32"),
        ("htf_daily_status", "string"),
        ("htf_daily_atr14_raw", "float64"),
    ]
    for p in HTF_DAILY_MA_PERIODS_4:
        cols.append((f"daily_ma{p}_direction", "int8"))
        cols.append((f"daily_ma{p}_slope_atr14", "float64"))
        cols.append((f"daily_ma{p}_ready", "bool"))
        cols.append((f"daily_ma{p}_slope_ready", "bool"))
    for lname, _ in FAN_LAYERS_5:
        cols.append((f"htf_alignment_{lname}", "float64"))
        cols.append((f"htf_alignment_valid_count_{lname}", "int32"))
    return cols
