"""Four independent W23 natural evolution state machines (pure Python 3.9+ stdlib).

Families (60m MA10/20/35 + A=ATR60, pure OHLC, no W20 filter, zero OR merging):
1. s_bend       : s_bend_observe -> s_bend_confirm (or cancel on rail break)
2. arc          : arc_observe -> arc_confirm (or cancel on accel < 0)
3. sprint_breath: sprint_observe -> sprint_breath_rail_held / sprint_breath_rail_broken
4. rail_switch  : rail_switch_observe -> rail_switch_recover / rail_switch_outer_break / rail_switch_conflict
                  (+ same_bar_double_cross diagnostic)

Strict causal two-row append discipline (D1_2_1_CLOSE §3.2-3.3):
- Observation rows have t_confirm=None and parent_event_id=None and are NEVER mutated.
- Confirm/update rows are appended as new rows linked via parent_event_id.
- Indicators may warm up on pre-main own-contract bars, but state machines NEVER inherit state
  from non-active bars and ALWAYS reset on contract roll or E01 data-gap break.
- Normal market closures (overnight, lunch, weekend, exchange holiday) do NOT reset state machines.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    D_CUTOFF_SHANGHAI_SEC,
    EXPOSURE_ID,
    FAMILIES,
    MODEL_VERSION,
    RELEASE_SEQ_MAP,
    RUN_ID,
    YEAR_START_SHANGHAI,
)
from .exact_math import ExactIndicatorSeries, rational_ge, rational_lt


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _year_and_accounting_fold(close_ts: int) -> Tuple[int, str]:
    for yr in (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023):
        if YEAR_START_SHANGHAI[yr] <= close_ts < YEAR_START_SHANGHAI[yr + 1]:
            fold = "train_2016_2019" if yr <= 2019 else f"val_{yr}"
            return yr, fold
    raise ValueError(f"CLOSE_TS_OUT_OF_D_RANGE: {close_ts}")


@dataclass
class _PendingObs:
    event_id: str
    bar_idx: int
    t_observe: int
    causal_wave_key: str
    dep_start_ts: int


def make_market_event_id(
    source_hash: str,
    symbol: str,
    contract: str,
    tf: str,
    close_ts: int,
    side: int,
) -> str:
    raw = f"{source_hash}|{symbol}|{contract}|{tf}|{close_ts}|{side}"
    return "me_" + _sha16(raw)


def make_event_id(
    market_event_id: str,
    model_version: str,
    family: str,
    stage: str,
    event_type: str,
    round_start_ts: int,
) -> str:
    raw = f"{market_event_id}|{model_version}|{family}|{stage}|{event_type}|{round_start_ts}"
    return "ev_" + _sha16(raw)


def _build_event_row(
    *,
    protocol_hash: str,
    source_hash: str,
    symbol: str,
    contract: str,
    segment_key: str,
    tf: str,
    side: int,
    bar_idx: int,
    close_ts: int,
    year: int,
    fold: str,
    family: str,
    stage: str,
    event_type: str,
    t_observe: int,
    t_confirm: Optional[int],
    state_age: int,
    parent_event_id: Optional[str],
    causal_wave_key: str,
    dep_start_ts: int,
    availability_mask: Dict[str, bool],
    reject_reason: Optional[str],
    both_rails_held: Optional[bool] = None,
) -> Dict[str, Any]:
    me_id = make_market_event_id(source_hash, symbol, contract, tf, close_ts, side)
    ev_id = make_event_id(me_id, MODEL_VERSION, family, stage, event_type, t_observe)
    return {
        "run_id": RUN_ID,
        "protocol_hash": protocol_hash,
        "source_hash": source_hash,
        "domain": "D",
        "fold": fold,
        "model_version": MODEL_VERSION,
        "cutoff": D_CUTOFF_SHANGHAI_SEC,
        "exposure_id": EXPOSURE_ID,
        "market_event_id": me_id,
        "event_id": ev_id,
        "origin": "W23_NATURAL_EVOLUTION",
        "symbol": symbol,
        "contract": contract,
        "segment_key": segment_key,
        "tf": tf,
        "side": int(side),
        "clock_id": "SHANGHAI_WALL_SEC_60M_OWN_CONTRACT",
        "bar": int(bar_idx),
        "year": int(year),
        "family": family,
        "stage": stage,
        "t_observe": int(t_observe),
        "t_confirm": int(t_confirm) if t_confirm is not None else None,
        "available_at": int(close_ts),
        "release_seq": int(RELEASE_SEQ_MAP[event_type]),
        "causal_wave_key": causal_wave_key,
        "event_type": event_type,
        "state_age": int(state_age),
        "parent_event_id": parent_event_id,
        "dependency_interval": [int(dep_start_ts), int(close_ts)],
        "availability_mask": dict(availability_mask),
        "reject_reason": reject_reason,
        "both_rails_held": both_rails_held,
    }


def init_family_diag_counters() -> Dict[str, Dict[str, int]]:
    return {
        "s_bend": {
            "observe": 0,
            "confirm": 0,
            "cancel_rail_break": 0,
            "unresolved_segment_end": 0,
            "unresolved_gap_break": 0,
        },
        "arc": {
            "observe": 0,
            "confirm": 0,
            "cancel_accel_neg": 0,
            "unresolved_segment_end": 0,
            "unresolved_gap_break": 0,
        },
        "sprint_breath": {
            "observe": 0,
            "breath_rail_held": 0,
            "breath_rail_broken": 0,
            "breath_both_rails_held": 0,
            "unresolved_segment_end": 0,
            "unresolved_gap_break": 0,
            "unknown_no_prior_year_endpoints": 0,
        },
        "rail_switch": {
            "observe": 0,
            "recover": 0,
            "outer_break": 0,
            "conflict": 0,
            "same_bar_double_cross": 0,
            "unresolved_segment_end": 0,
            "unresolved_gap_break": 0,
        },
    }


def merge_family_diag_counters(dst: Dict[str, Dict[str, int]], src: Dict[str, Dict[str, int]]) -> None:
    for fam, d in src.items():
        for k, v in d.items():
            dst[fam][k] = dst[fam].get(k, 0) + int(v)


def extract_r10_endpoints_for_segment(
    inds: ExactIndicatorSeries,
    close_ts: Sequence[int],
    active_mask: Sequence[bool],
) -> Dict[int, List[Tuple[int, int]]]:
    """Collect all valid active directional r10 = (s * 6 * (C_t - C_{t-10}), sum_TR60) by year."""
    by_yr: Dict[int, List[Tuple[int, int]]] = {}
    for i in range(inds.n):
        if not active_mask[i]:
            continue
        d10 = inds.d10_raw[i]
        str60 = inds.sum_tr60[i]
        if d10 is None or str60 is None or str60 <= 0:
            continue
        yr, _ = _year_and_accounting_fold(int(close_ts[i]))
        lst = by_yr.setdefault(yr, [])
        num = 6 * d10
        lst.append((num, str60))
        lst.append((-num, str60))
    return by_yr


def run_segment_w23(
    *,
    symbol: str,
    contract: str,
    segment_key: str,
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    active_mask: Sequence[bool],
    gap_break: Sequence[bool],
    inds: ExactIndicatorSeries,
    theta_by_year: Dict[int, Optional[Tuple[int, int]]],
    protocol_hash: str,
    source_hash: str,
    tf: str = "60m",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Dict[str, int]]]:
    """Run all 4 independent W23 state machines over one single-contract segment.

    Returns:
        events: causal two-row append event rows (observe + confirm/update), ordered chronologically.
        clock_rows: PRICE-FREE clock & prefix-availability rows for every bar in the segment.
        diag: per-family phase & cancellation diagnostic counters (satisfies exact phase conservation).
    """
    n = inds.n
    events: List[Dict[str, Any]] = []
    clock_rows: List[Dict[str, Any]] = []
    diag = init_family_diag_counters()

    # Continuity run IDs increment on every gap_break (normal closures keep same run_id)
    run_id_num = 0
    cont_runs: List[int] = [0] * n
    for i in range(n):
        if i > 0 and gap_break[i]:
            run_id_num += 1
        cont_runs[i] = run_id_num

    # Per-side state machine variables (initialized fresh on first active bar; NEVER run on pre-main bars)
    s_bend_state: Dict[int, str] = {1: "IDLE", -1: "IDLE"}
    s_bend_pending: Dict[int, Optional[_PendingObs]] = {1: None, -1: None}

    arc_state: Dict[int, str] = {1: "IDLE", -1: "IDLE"}
    arc_streak: Dict[int, int] = {1: 0, -1: 0}
    arc_pending: Dict[int, Optional[_PendingObs]] = {1: None, -1: None}

    sprint_state: Dict[int, str] = {1: "IDLE", -1: "IDLE"}
    sprint_pending: Dict[int, Optional[_PendingObs]] = {1: None, -1: None}

    rail_state: Dict[int, str] = {1: "IDLE", -1: "IDLE"}
    rail_pending: Dict[int, Optional[_PendingObs]] = {1: None, -1: None}

    def _reset_all_states(reason: str) -> None:
        key = "unresolved_gap_break" if reason == "gap" else "unresolved_segment_end"
        for s in (1, -1):
            if s_bend_pending[s] is not None:
                diag["s_bend"][key] += 1
            s_bend_state[s] = "IDLE"
            s_bend_pending[s] = None

            if arc_pending[s] is not None:
                diag["arc"][key] += 1
            arc_state[s] = "IDLE"
            arc_streak[s] = 0
            arc_pending[s] = None

            if sprint_pending[s] is not None:
                diag["sprint_breath"][key] += 1
            sprint_state[s] = "IDLE"
            sprint_pending[s] = None

            if rail_pending[s] is not None:
                diag["rail_switch"][key] += 1
            rail_state[s] = "IDLE"
            rail_pending[s] = None

    active_started = False

    for i in range(n):
        ot_i = int(open_ts[i])
        ct_i = int(close_ts[i])
        is_active = bool(active_mask[i])
        is_gap = bool(gap_break[i])
        streak_i = inds.streak_valid[i]

        has_ma10 = streak_i >= 10
        has_ma20 = streak_i >= 20
        has_ma35 = streak_i >= 35
        has_atr60 = inds.sum_tr60[i] is not None and inds.sum_tr60[i] > 0  # type: ignore[operator]
        prev_cont = (i > 0) and (not is_gap) and (inds.streak_valid[i - 1] > 0)

        # Prefix geometric computability per family
        prefix_s_bend = bool(
            has_ma35
            and inds.g20_raw[i] is not None
            and inds.h140_raw[i] is not None
            and inds.d10_raw[i] is not None
            and prev_cont
            and inds.d10_raw[i - 1] is not None
        )
        prefix_arc = bool(
            has_ma20
            and inds.d20_raw[i] is not None
            and inds.a20_raw[i] is not None
        )
        prefix_rail_switch = bool(
            has_ma35
            and inds.g20_raw[i] is not None
            and inds.h140_raw[i] is not None
            and prev_cont
            and inds.g20_raw[i - 1] is not None
        )
        prefix_sprint = bool(
            has_atr60
            and inds.g20_raw[i] is not None
            and inds.d10_raw[i] is not None
            and prev_cont
            and inds.g20_raw[i - 1] is not None
            and inds.d10_raw[i - 1] is not None
            and inds.sum_tr60[i - 1] is not None
            and inds.sum_tr60[i - 1] > 0  # type: ignore[operator]
        )

        # Accounting year/fold (pre-2016 warmup bars are non-active and mapped to year 2015 or <2016)
        if ct_i >= YEAR_START_SHANGHAI[2016] and ct_i < D_CUTOFF_SHANGHAI_SEC:
            yr_i, fold_i = _year_and_accounting_fold(ct_i)
        else:
            yr_i, fold_i = 2015, "pre_2016_warmup"

        clock_rows.append(
            {
                "symbol": symbol,
                "contract": contract,
                "segment_key": segment_key,
                "bar": int(i),
                "open_ts": ot_i,
                "close_ts": ct_i,
                "year": int(yr_i),
                "fold": fold_i,
                "is_active_main": is_active,
                "gap_break": is_gap,
                "continuity_run_id": int(cont_runs[i]),
                "has_atr60": has_atr60,
                "prefix_s_bend": prefix_s_bend,
                "prefix_arc": prefix_arc,
                "prefix_sprint_breath": prefix_sprint,
                "prefix_rail_switch": prefix_rail_switch,
                "prior_year_theta_known": bool(theta_by_year.get(yr_i) is not None) if is_active else False,
            }
        )

        if not is_active:
            # Never run or inherit state from pre-main or post-main non-active bars
            if active_started:
                _reset_all_states("segment_end")
                active_started = False
            continue

        if not active_started:
            # First active bar of this dominant window: ensure clean initial state
            active_started = True
        elif is_gap or streak_i == 0:
            # E01 data gap or invalid bar inside active window: reset all 4 state machines
            _reset_all_states("gap")

        if streak_i == 0:
            continue

        theta_y = theta_by_year.get(yr_i)
        if prefix_sprint and theta_y is None:
            diag["sprint_breath"]["unknown_no_prior_year_endpoints"] += 2

        g_raw = inds.g20_raw[i]
        h_raw = inds.h140_raw[i]
        d10_raw = inds.d10_raw[i]
        d20_raw = inds.d20_raw[i]
        a20_raw = inds.a20_raw[i]
        str60 = inds.sum_tr60[i]

        g_prev_raw = inds.g20_raw[i - 1] if prev_cont else None
        d10_prev_raw = inds.d10_raw[i - 1] if prev_cont else None
        str60_prev = inds.sum_tr60[i - 1] if prev_cont else None

        avail_base = {
            "ma10": has_ma10,
            "ma20": has_ma20,
            "ma35": has_ma35,
            "atr60": has_atr60,
            "prior_year_theta": theta_y is not None,
        }
        rej_base = None if has_atr60 else "REJ_NO_ATR60"

        for s in (1, -1):
            # ------------------------------------------------------------------
            # 1. S-Bend (s_bend)
            # ------------------------------------------------------------------
            if prefix_s_bend:
                g_s = s * g_raw  # type: ignore[operator]
                h_s = s * h_raw  # type: ignore[operator]
                d10_s = s * d10_raw  # type: ignore[operator]
                d10_prev_s = s * d10_prev_raw  # type: ignore[operator]
                if g_s <= 0 or h_s <= 0:
                    if s_bend_state[s] == "OBSERVED" and s_bend_pending[s] is not None:
                        diag["s_bend"]["cancel_rail_break"] += 1
                    s_bend_state[s] = "IDLE"
                    s_bend_pending[s] = None
                else:
                    if s_bend_state[s] == "IDLE":
                        if d10_prev_s > 0 and d10_s <= 0:
                            dep_start = int(open_ts[max(0, i - 34)])
                            wave_key = f"{symbol}|{contract}|{tf}|{s}|s_bend|{i}|{ct_i}"
                            ev = _build_event_row(
                                protocol_hash=protocol_hash,
                                source_hash=source_hash,
                                symbol=symbol,
                                contract=contract,
                                segment_key=segment_key,
                                tf=tf,
                                side=s,
                                bar_idx=i,
                                close_ts=ct_i,
                                year=yr_i,
                                fold=fold_i,
                                family="s_bend",
                                stage="observe",
                                event_type="s_bend_observe",
                                t_observe=ct_i,
                                t_confirm=None,
                                state_age=0,
                                parent_event_id=None,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                                availability_mask=avail_base,
                                reject_reason=rej_base,
                            )
                            events.append(ev)
                            diag["s_bend"]["observe"] += 1
                            s_bend_state[s] = "OBSERVED"
                            s_bend_pending[s] = _PendingObs(
                                event_id=ev["event_id"],
                                bar_idx=i,
                                t_observe=ct_i,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                            )
                    elif s_bend_state[s] == "OBSERVED":
                        if d10_s > 0:
                            pend = s_bend_pending[s]
                            assert pend is not None
                            ev = _build_event_row(
                                protocol_hash=protocol_hash,
                                source_hash=source_hash,
                                symbol=symbol,
                                contract=contract,
                                segment_key=segment_key,
                                tf=tf,
                                side=s,
                                bar_idx=i,
                                close_ts=ct_i,
                                year=yr_i,
                                fold=fold_i,
                                family="s_bend",
                                stage="confirm",
                                event_type="s_bend_confirm",
                                t_observe=pend.t_observe,
                                t_confirm=ct_i,
                                state_age=i - pend.bar_idx,
                                parent_event_id=pend.event_id,
                                causal_wave_key=pend.causal_wave_key,
                                dep_start_ts=pend.dep_start_ts,
                                availability_mask=avail_base,
                                reject_reason=rej_base,
                            )
                            events.append(ev)
                            diag["s_bend"]["confirm"] += 1
                            s_bend_state[s] = "LOCKED"
                            s_bend_pending[s] = None
                    # LOCKED stays locked until rail breaks (g <= 0 or h <= 0)

            # ------------------------------------------------------------------
            # 2. Arc (arc)
            # ------------------------------------------------------------------
            if prefix_arc:
                d20_s = s * d20_raw  # type: ignore[operator]
                a20_s = s * a20_raw  # type: ignore[operator]
                if arc_state[s] == "IDLE":
                    if d20_s <= 0 and a20_s > 0:
                        arc_streak[s] += 1
                        if arc_streak[s] >= 3:
                            dep_start = int(open_ts[max(0, i - 23)])
                            wave_key = f"{symbol}|{contract}|{tf}|{s}|arc|{i}|{ct_i}"
                            ev = _build_event_row(
                                protocol_hash=protocol_hash,
                                source_hash=source_hash,
                                symbol=symbol,
                                contract=contract,
                                segment_key=segment_key,
                                tf=tf,
                                side=s,
                                bar_idx=i,
                                close_ts=ct_i,
                                year=yr_i,
                                fold=fold_i,
                                family="arc",
                                stage="observe",
                                event_type="arc_observe",
                                t_observe=ct_i,
                                t_confirm=None,
                                state_age=0,
                                parent_event_id=None,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                                availability_mask=avail_base,
                                reject_reason=rej_base,
                            )
                            events.append(ev)
                            diag["arc"]["observe"] += 1
                            arc_state[s] = "OBSERVED"
                            arc_pending[s] = _PendingObs(
                                event_id=ev["event_id"],
                                bar_idx=i,
                                t_observe=ct_i,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                            )
                            arc_streak[s] = 0
                    else:
                        arc_streak[s] = 0
                elif arc_state[s] == "OBSERVED":
                    if d20_s > 0:
                        pend = arc_pending[s]
                        assert pend is not None
                        ev = _build_event_row(
                            protocol_hash=protocol_hash,
                            source_hash=source_hash,
                            symbol=symbol,
                            contract=contract,
                            segment_key=segment_key,
                            tf=tf,
                            side=s,
                            bar_idx=i,
                            close_ts=ct_i,
                            year=yr_i,
                            fold=fold_i,
                            family="arc",
                            stage="confirm",
                            event_type="arc_confirm",
                            t_observe=pend.t_observe,
                            t_confirm=ct_i,
                            state_age=i - pend.bar_idx,
                            parent_event_id=pend.event_id,
                            causal_wave_key=pend.causal_wave_key,
                            dep_start_ts=pend.dep_start_ts,
                            availability_mask=avail_base,
                            reject_reason=rej_base,
                        )
                        events.append(ev)
                        diag["arc"]["confirm"] += 1
                        arc_state[s] = "LOCKED"
                        arc_pending[s] = None
                        arc_streak[s] = 0
                    elif a20_s < 0:
                        # Acceleration turned negative while waiting -> cancel wait; keep original observe row
                        diag["arc"]["cancel_accel_neg"] += 1
                        arc_state[s] = "IDLE"
                        arc_pending[s] = None
                        arc_streak[s] = 0
                    # else d20_s <= 0 and a20_s >= 0: keep waiting in OBSERVED
                elif arc_state[s] == "LOCKED":
                    if d20_s <= 0:
                        arc_state[s] = "IDLE"
                        arc_streak[s] = 0

            # ------------------------------------------------------------------
            # 3. Sprint & Breath (sprint_breath)
            # ------------------------------------------------------------------
            if prefix_sprint and theta_y is not None:
                r10_cur = (s * 6 * d10_raw, str60)  # type: ignore[operator]
                r10_prev = (s * 6 * d10_prev_raw, str60_prev)  # type: ignore[operator]
                g_s = s * g_raw  # type: ignore[operator]
                g_prev_s = s * g_prev_raw  # type: ignore[operator]
                h_s_opt = (s * h_raw) if h_raw is not None else None

                if sprint_state[s] == "IDLE":
                    if rational_lt(r10_prev, theta_y) and rational_ge(r10_cur, theta_y) and g_s > g_prev_s:
                        dep_start = int(open_ts[max(0, i - 61)])
                        wave_key = f"{symbol}|{contract}|{tf}|{s}|sprint_breath|{i}|{ct_i}"
                        ev = _build_event_row(
                            protocol_hash=protocol_hash,
                            source_hash=source_hash,
                            symbol=symbol,
                            contract=contract,
                            segment_key=segment_key,
                            tf=tf,
                            side=s,
                            bar_idx=i,
                            close_ts=ct_i,
                            year=yr_i,
                            fold=fold_i,
                            family="sprint_breath",
                            stage="observe",
                            event_type="sprint_observe",
                            t_observe=ct_i,
                            t_confirm=None,
                            state_age=0,
                            parent_event_id=None,
                            causal_wave_key=wave_key,
                            dep_start_ts=dep_start,
                            availability_mask=avail_base,
                            reject_reason=rej_base,
                        )
                        events.append(ev)
                        diag["sprint_breath"]["observe"] += 1
                        sprint_state[s] = "SPRINTING"
                        sprint_pending[s] = _PendingObs(
                            event_id=ev["event_id"],
                            bar_idx=i,
                            t_observe=ct_i,
                            causal_wave_key=wave_key,
                            dep_start_ts=dep_start,
                        )
                elif sprint_state[s] == "SPRINTING":
                    if rational_lt(r10_cur, r10_prev):
                        pend = sprint_pending[s]
                        assert pend is not None
                        inner_held = g_s > 0
                        both_held = bool(inner_held and (h_s_opt is not None and h_s_opt > 0))
                        etype = "sprint_breath_rail_held" if inner_held else "sprint_breath_rail_broken"
                        avail_sp = dict(avail_base)
                        avail_sp["both_rails_held"] = both_held
                        ev = _build_event_row(
                            protocol_hash=protocol_hash,
                            source_hash=source_hash,
                            symbol=symbol,
                            contract=contract,
                            segment_key=segment_key,
                            tf=tf,
                            side=s,
                            bar_idx=i,
                            close_ts=ct_i,
                            year=yr_i,
                            fold=fold_i,
                            family="sprint_breath",
                            stage="update",
                            event_type=etype,
                            t_observe=pend.t_observe,
                            t_confirm=ct_i,
                            state_age=i - pend.bar_idx,
                            parent_event_id=pend.event_id,
                            causal_wave_key=pend.causal_wave_key,
                            dep_start_ts=pend.dep_start_ts,
                            availability_mask=avail_sp,
                            reject_reason=rej_base,
                            both_rails_held=both_held,
                        )
                        events.append(ev)
                        if inner_held:
                            diag["sprint_breath"]["breath_rail_held"] += 1
                        else:
                            diag["sprint_breath"]["breath_rail_broken"] += 1
                        if both_held:
                            diag["sprint_breath"]["breath_both_rails_held"] += 1
                        sprint_pending[s] = None
                        if rational_ge(r10_cur, theta_y):
                            sprint_state[s] = "LOCKED_ABOVE_THETA"
                        else:
                            sprint_state[s] = "IDLE"
                elif sprint_state[s] == "LOCKED_ABOVE_THETA":
                    if rational_lt(r10_cur, theta_y):
                        sprint_state[s] = "IDLE"

            # ------------------------------------------------------------------
            # 4. Rail Switch (rail_switch)
            # ------------------------------------------------------------------
            if prefix_rail_switch:
                g_s = s * g_raw  # type: ignore[operator]
                g_prev_s = s * g_prev_raw  # type: ignore[operator]
                h_s = s * h_raw  # type: ignore[operator]
                if rail_state[s] == "IDLE":
                    if g_prev_s > 0 and g_s <= 0:
                        if h_s > 0:
                            dep_start = int(open_ts[max(0, i - 34)])
                            wave_key = f"{symbol}|{contract}|{tf}|{s}|rail_switch|{i}|{ct_i}"
                            ev = _build_event_row(
                                protocol_hash=protocol_hash,
                                source_hash=source_hash,
                                symbol=symbol,
                                contract=contract,
                                segment_key=segment_key,
                                tf=tf,
                                side=s,
                                bar_idx=i,
                                close_ts=ct_i,
                                year=yr_i,
                                fold=fold_i,
                                family="rail_switch",
                                stage="observe",
                                event_type="rail_switch_observe",
                                t_observe=ct_i,
                                t_confirm=None,
                                state_age=0,
                                parent_event_id=None,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                                availability_mask=avail_base,
                                reject_reason=rej_base,
                            )
                            events.append(ev)
                            diag["rail_switch"]["observe"] += 1
                            rail_state[s] = "OBSERVED"
                            rail_pending[s] = _PendingObs(
                                event_id=ev["event_id"],
                                bar_idx=i,
                                t_observe=ct_i,
                                causal_wave_key=wave_key,
                                dep_start_ts=dep_start,
                            )
                        else:
                            # Same-bar double cross: NOT a valid rail switch
                            diag["rail_switch"]["same_bar_double_cross"] += 1
                elif rail_state[s] == "OBSERVED":
                    pend = rail_pending[s]
                    assert pend is not None
                    etype_rs: Optional[str] = None
                    diag_k: Optional[str] = None
                    if g_s > 0 and h_s > 0:
                        etype_rs = "rail_switch_recover"
                        diag_k = "recover"
                    elif g_s <= 0 and h_s <= 0:
                        etype_rs = "rail_switch_outer_break"
                        diag_k = "outer_break"
                    elif g_s > 0 and h_s <= 0:
                        etype_rs = "rail_switch_conflict"
                        diag_k = "conflict"
                    if etype_rs is not None and diag_k is not None:
                        ev = _build_event_row(
                            protocol_hash=protocol_hash,
                            source_hash=source_hash,
                            symbol=symbol,
                            contract=contract,
                            segment_key=segment_key,
                            tf=tf,
                            side=s,
                            bar_idx=i,
                            close_ts=ct_i,
                            year=yr_i,
                            fold=fold_i,
                            family="rail_switch",
                            stage="update",
                            event_type=etype_rs,
                            t_observe=pend.t_observe,
                            t_confirm=ct_i,
                            state_age=i - pend.bar_idx,
                            parent_event_id=pend.event_id,
                            causal_wave_key=pend.causal_wave_key,
                            dep_start_ts=pend.dep_start_ts,
                            availability_mask=avail_base,
                            reject_reason=rej_base,
                        )
                        events.append(ev)
                        diag["rail_switch"][diag_k] += 1
                        rail_state[s] = "IDLE"
                        rail_pending[s] = None

    if active_started:
        _reset_all_states("segment_end")

    return events, clock_rows, diag


# ------------------------------------------------------------------------------
# Direct synthetic sequence runners (1-indexed clarity for exact counterexample tests)
# ------------------------------------------------------------------------------

def run_s_bend_synthetic(
    g: Sequence[int],
    h: Sequence[int],
    d10: Sequence[int],
    *,
    gap_break: Optional[Sequence[bool]] = None,
) -> Dict[str, Any]:
    """Run s_bend FSM directly on exact integer sequences (1-indexed output positions)."""
    n = len(g)
    state = "IDLE"
    pending_pos: Optional[int] = None
    observes: List[int] = []
    confirms: List[Tuple[int, int]] = []  # (observe_pos_1based, confirm_pos_1based)
    cancel_rail_break = 0
    unresolved_gap = 0
    for i in range(n):
        if gap_break is not None and gap_break[i]:
            if pending_pos is not None:
                unresolved_gap += 1
            state = "IDLE"
            pending_pos = None
            continue
        if g[i] <= 0 or h[i] <= 0:
            if state == "OBSERVED" and pending_pos is not None:
                cancel_rail_break += 1
            state = "IDLE"
            pending_pos = None
            continue
        if i == 0 or (gap_break is not None and gap_break[i - 1]):
            continue
        if state == "IDLE":
            if d10[i - 1] > 0 and d10[i] <= 0:
                observes.append(i + 1)
                state = "OBSERVED"
                pending_pos = i + 1
        elif state == "OBSERVED":
            if d10[i] > 0:
                assert pending_pos is not None
                confirms.append((pending_pos, i + 1))
                state = "LOCKED"
                pending_pos = None
    unresolved_end = 1 if pending_pos is not None else 0
    return {
        "observes": observes,
        "confirms": confirms,
        "cancel_rail_break": cancel_rail_break,
        "unresolved_gap": unresolved_gap,
        "unresolved_end": unresolved_end,
    }


def run_arc_synthetic(
    vel_d20: Sequence[int],
    *,
    gap_break: Optional[Sequence[bool]] = None,
) -> Dict[str, Any]:
    """Run arc FSM directly on integer MA20 directional velocity sequence (1-indexed output positions)."""
    n = len(vel_d20)
    state = "IDLE"
    streak = 0
    pending_pos: Optional[int] = None
    observes: List[int] = []
    confirms: List[Tuple[int, int]] = []
    cancel_accel_neg = 0
    unresolved_gap = 0
    for i in range(n):
        if gap_break is not None and gap_break[i]:
            if pending_pos is not None:
                unresolved_gap += 1
            state = "IDLE"
            streak = 0
            pending_pos = None
            continue
        if i == 0 or (gap_break is not None and gap_break[i - 1]):
            streak = 0
            continue
        v = vel_d20[i]
        a = vel_d20[i] - vel_d20[i - 1]
        if state == "IDLE":
            if v <= 0 and a > 0:
                streak += 1
                if streak >= 3:
                    observes.append(i + 1)
                    state = "OBSERVED"
                    pending_pos = i + 1
                    streak = 0
            else:
                streak = 0
        elif state == "OBSERVED":
            if v > 0:
                assert pending_pos is not None
                confirms.append((pending_pos, i + 1))
                state = "LOCKED"
                pending_pos = None
                streak = 0
            elif a < 0:
                cancel_accel_neg += 1
                state = "IDLE"
                pending_pos = None
                streak = 0
        elif state == "LOCKED":
            if v <= 0:
                state = "IDLE"
                streak = 0
    unresolved_end = 1 if pending_pos is not None else 0
    return {
        "observes": observes,
        "confirms": confirms,
        "cancel_accel_neg": cancel_accel_neg,
        "unresolved_gap": unresolved_gap,
        "unresolved_end": unresolved_end,
    }


def run_sprint_synthetic(
    r10: Sequence[Tuple[int, int]],
    g: Sequence[int],
    h: Sequence[int],
    theta: Optional[Tuple[int, int]],
) -> Dict[str, Any]:
    """Run sprint_breath FSM directly on exact rational r10 and integer g, h (1-indexed output positions)."""
    n = len(r10)
    if theta is None:
        return {"observes": [], "breaths": [], "unresolved_end": 0}
    state = "IDLE"
    pending_pos: Optional[int] = None
    observes: List[int] = []
    breaths: List[Dict[str, Any]] = []
    for i in range(1, n):
        if state == "IDLE":
            if rational_lt(r10[i - 1], theta) and rational_ge(r10[i], theta) and g[i] > g[i - 1]:
                observes.append(i + 1)
                state = "SPRINTING"
                pending_pos = i + 1
        elif state == "SPRINTING":
            if rational_lt(r10[i], r10[i - 1]):
                assert pending_pos is not None
                inner = g[i] > 0
                breaths.append(
                    {
                        "observe_pos": pending_pos,
                        "breath_pos": i + 1,
                        "event_type": "sprint_breath_rail_held" if inner else "sprint_breath_rail_broken",
                        "both_rails_held": bool(inner and h[i] > 0),
                    }
                )
                pending_pos = None
                state = "LOCKED_ABOVE_THETA" if rational_ge(r10[i], theta) else "IDLE"
        elif state == "LOCKED_ABOVE_THETA":
            if rational_lt(r10[i], theta):
                state = "IDLE"
    return {"observes": observes, "breaths": breaths, "unresolved_end": 1 if pending_pos is not None else 0}


def run_rail_switch_synthetic(g: Sequence[int], h: Sequence[int]) -> Dict[str, Any]:
    """Run rail_switch FSM directly on integer g, h sequences (1-indexed output positions)."""
    n = len(g)
    state = "IDLE"
    pending_pos: Optional[int] = None
    observes: List[int] = []
    updates: List[Tuple[int, int, str]] = []
    same_bar_double_cross = 0
    for i in range(1, n):
        if state == "IDLE":
            if g[i - 1] > 0 and g[i] <= 0:
                if h[i] > 0:
                    observes.append(i + 1)
                    state = "OBSERVED"
                    pending_pos = i + 1
                else:
                    same_bar_double_cross += 1
        elif state == "OBSERVED":
            assert pending_pos is not None
            if g[i] > 0 and h[i] > 0:
                updates.append((pending_pos, i + 1, "rail_switch_recover"))
                state = "IDLE"
                pending_pos = None
            elif g[i] <= 0 and h[i] <= 0:
                updates.append((pending_pos, i + 1, "rail_switch_outer_break"))
                state = "IDLE"
                pending_pos = None
            elif g[i] > 0 and h[i] <= 0:
                updates.append((pending_pos, i + 1, "rail_switch_conflict"))
                state = "IDLE"
                pending_pos = None
    return {
        "observes": observes,
        "updates": updates,
        "same_bar_double_cross": same_bar_double_cross,
        "unresolved_end": 1 if pending_pos is not None else 0,
    }
