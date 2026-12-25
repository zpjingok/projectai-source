"""CORE.TEMPORAL_EVENTS — Per-MA 5-state lifecycle, append-only causal event log, and 7-mode topology.

100% pure Python 3.9+ standard library only.
Enforces:
- 5 states: NEVER_WEAK | WEAK_UNRECOVERED | RECOVERED | RECOVERED_THEN_FAILED | UNKNOWN
- Four-clock inequality: event_time <= observed_at <= confirmed_at <= available_at
- Append-only event stream (zero overwrite, zero backdating)
- Fixes POOL30 T03 collapse of NEVER_WEAK / WEAK_UNRECOVERED / simultaneous recovery / UNKNOWN
- Supports G05 arbitrary causal observation start-point s0 window reconstruction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import FAN_LAYERS_5, MA_PERIODS_11
from .contracts import (
    CausalContext,
    CoreConfig,
    CoreContractError,
    VisibleBar,
    is_bar_ohlc_usable,
    validate_bar_causal_clock,
)

_MA_TO_LAYER: Dict[int, str] = {p: lname for lname, ps in FAN_LAYERS_5 for p in ps}


def assert_event_clock_inequality(ev: Dict[str, Any]) -> None:
    et = int(ev["event_time"])
    ob = int(ev["observed_at"])
    cf = int(ev["confirmed_at"])
    av = int(ev["available_at"])
    if not (et <= ob <= cf <= av):
        raise CoreContractError(
            "EVENT_CLOCK_INEQUALITY_VIOLATION",
            f"event_time={et},observed_at={ob},confirmed_at={cf},available_at={av}",
        )


def query_events_asof(event_log: Sequence[Dict[str, Any]], tau: int) -> List[Dict[str, Any]]:
    """Strict causal query filter: confirmed_at <= tau AND available_at <= tau."""
    t_q = int(tau)
    out: List[Dict[str, Any]] = []
    for ev in event_log:
        assert_event_clock_inequality(ev)
        if int(ev["confirmed_at"]) <= t_q and int(ev["available_at"]) <= t_q:
            out.append(ev)
    return out


def classify_window_propagation_topology(
    lifecycle_states: Dict[int, str],
    window_events: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Multi-label objective propagation topology classifier over all 7 modes + 4 fallback classes."""
    # Parse first RECOVER_CONFIRMED timestamp per MA and check roundtrips
    first_rec_ts: Dict[int, int] = {}
    rec_count: Dict[int, int] = {p: 0 for p in MA_PERIODS_11}
    had_fail_event = False
    for ev in window_events:
        etype = str(ev["event_type"])
        subj = str(ev["subject_id"])
        if not subj.startswith("MA_"):
            continue
        n_p = int(subj.split("_", 1)[1])
        if etype == "RECOVER_CONFIRMED":
            rec_count[n_p] = rec_count.get(n_p, 0) + 1
            cf = int(ev["confirmed_at"])
            if n_p not in first_rec_ts or cf < first_rec_ts[n_p]:
                first_rec_ts[n_p] = cf
        elif etype == "RECOVERY_FAILED":
            had_fail_event = True

    l0_ps = (3, 5, 10)
    l1_ps = (20, 35)
    l2_ps = (50, 60)
    mid_ps = (20, 35, 50, 60)
    slow_ps = (50, 60, 120, 168, 300, 600)

    matched_modes: List[str] = []

    # MODE_1_FAST_LEAD_OUTWARD: fast L0 recovered strictly before a slower MA (>=20)
    l0_recs = [first_rec_ts[p] for p in l0_ps if p in first_rec_ts]
    non_l0_recs = [first_rec_ts[p] for p in MA_PERIODS_11 if p >= 20 and p in first_rec_ts]
    if l0_recs and non_l0_recs and min(l0_recs) < min(non_l0_recs):
        matched_modes.append("MODE_1_FAST_LEAD_OUTWARD")

    # MODE_2_MID_OUTWARD_DOME_CAP: L1 (20/35) recovered before slower (50/60/120/168) without strict L0 lead
    l1_recs = [first_rec_ts[p] for p in l1_ps if p in first_rec_ts]
    outer_recs = [first_rec_ts[p] for p in slow_ps if p in first_rec_ts]
    if l1_recs and outer_recs and min(l1_recs) < min(outer_recs):
        if not l0_recs or min(l1_recs) <= min(l0_recs):
            matched_modes.append("MODE_2_MID_OUTWARD_DOME_CAP")

    # MODE_3_NESTED_SUB_ARC_IN_MACRO_ARC: fast recovers while a slower (>=20) is WEAK_UNRECOVERED or recovers strictly later
    slower_weak_or_later = any(
        (lifecycle_states.get(p) == "WEAK_UNRECOVERED")
        or (p in first_rec_ts and l0_recs and first_rec_ts[p] > min(l0_recs))
        for p in MA_PERIODS_11
        if p >= 20
    )
    if l0_recs and slower_weak_or_later:
        if any(rec_count.get(p, 0) >= 2 for p in l0_ps) or any(lifecycle_states.get(p) == "WEAK_UNRECOVERED" for p in mid_ps):
            matched_modes.append("MODE_3_NESTED_SUB_ARC_IN_MACRO_ARC")

    # MODE_4_SAME_BAR_MULTI_LAYER_RECOVERY: >=2 distinct fan layers recover on identical confirmed_at
    ts_to_layers: Dict[int, set] = {}
    for p, ts in first_rec_ts.items():
        ts_to_layers.setdefault(ts, set()).add(_MA_TO_LAYER[p])
    if any(len(layers) >= 2 for layers in ts_to_layers.values()):
        matched_modes.append("MODE_4_SAME_BAR_MULTI_LAYER_RECOVERY")

    # MODE_5_FAST_S_UNDER_MID_NEVER_WEAK: fast recovered (or roundtripped) while core L1 (20 & 35) remained NEVER_WEAK
    fast_had_s = any(lifecycle_states.get(p) in ("RECOVERED", "RECOVERED_THEN_FAILED") for p in l0_ps)
    core_never_weak = all(lifecycle_states.get(p) == "NEVER_WEAK" for p in l1_ps)
    if fast_had_s and core_never_weak:
        matched_modes.append("MODE_5_FAST_S_UNDER_MID_NEVER_WEAK")

    # MODE_6_INVERTED_ORDER_CONDUCTION: slower MA b > a recovered strictly earlier than faster MA a
    rec_periods = sorted(first_rec_ts.keys())
    inverted = False
    for idx_a, a in enumerate(rec_periods):
        for b in rec_periods[idx_a + 1 :]:
            if first_rec_ts[b] < first_rec_ts[a]:
                inverted = True
                break
        if inverted:
            break
    if inverted:
        matched_modes.append("MODE_6_INVERTED_ORDER_CONDUCTION")

    # MODE_7_RECOVER_THEN_FAIL_ROUNDTRIP: any RECOVERY_FAILED event or RECOVERED_THEN_FAILED state or >=2 recoveries
    if (
        had_fail_event
        or any(lifecycle_states.get(p) == "RECOVERED_THEN_FAILED" for p in MA_PERIODS_11)
        or any(rec_count.get(p, 0) >= 2 for p in MA_PERIODS_11)
    ):
        matched_modes.append("MODE_7_RECOVER_THEN_FAIL_ROUNDTRIP")

    core_all_unknown = all(lifecycle_states.get(p, "UNKNOWN") == "UNKNOWN" for p in (3, 5, 10, 20, 35, 50, 60))
    any_unknown = any(lifecycle_states.get(p, "UNKNOWN") == "UNKNOWN" for p in MA_PERIODS_11)

    if core_all_unknown:
        primary = "UNKNOWN"
    elif len(matched_modes) > 1:
        primary = "MULTI_TOPOLOGY"
    elif len(matched_modes) == 1:
        primary = matched_modes[0]
    elif any_unknown:
        primary = "PARTIALLY_OBSERVED"
    else:
        primary = "OTHER_VALID_TOPOLOGY"

    return {
        "primary_topology": primary,
        "matched_modes": matched_modes,
        "matched_mode_count": len(matched_modes),
        "first_recovery_ts_by_ma": {str(p): first_rec_ts[p] for p in sorted(first_rec_ts.keys())},
    }


def reconstruct_window_from_causal_s0(
    *,
    d_int_by_bar: Sequence[Dict[int, Optional[int]]],
    close_ts_by_bar: Sequence[int],
    available_at_by_bar: Sequence[int],
    s0: int,
    t: int,
    direction_s: int,
    periods: Sequence[int] = MA_PERIODS_11,
) -> Dict[str, Any]:
    """G05 arbitrary causal observation start-point [s0, t] lifecycle & event reconstruction."""
    if s0 < 0 or t < s0 or t >= len(d_int_by_bar):
        raise CoreContractError("INVALID_CAUSAL_WINDOW", f"s0={s0},t={t},len={len(d_int_by_bar)}")

    states: Dict[int, str] = {p: "UNKNOWN" for p in periods}
    cycles: Dict[int, int] = {p: 0 for p in periods}
    events: List[Dict[str, Any]] = []
    seq_id = 0

    for idx in range(s0, t + 1):
        d_map = d_int_by_bar[idx]
        ct = int(close_ts_by_bar[idx])
        av = int(available_at_by_bar[idx])
        for p in periods:
            d_val = d_map.get(p)
            if d_val is None:
                states[p] = "UNKNOWN"
                continue
            cur = states[p]
            if cur == "UNKNOWN":
                if d_val > 0:
                    states[p] = "NEVER_WEAK"
                else:
                    states[p] = "WEAK_UNRECOVERED"
                    cycles[p] = 1
                    seq_id += 1
                    ev = {
                        "event_seq_id": seq_id,
                        "emitter_module": "CORE.TEMPORAL_EVENTS",
                        "event_type": "WEAKEN_START",
                        "subject_id": f"MA_{p}",
                        "direction_s": direction_s,
                        "event_time": ct,
                        "observed_at": ct,
                        "confirmed_at": ct,
                        "available_at": av,
                        "roundtrip_cycle_index": cycles[p],
                        "previous_nonzero_side": None,
                        "touch_duration_before_event": None,
                    }
                    assert_event_clock_inequality(ev)
                    events.append(ev)
            elif cur == "NEVER_WEAK":
                if d_val <= 0:
                    states[p] = "WEAK_UNRECOVERED"
                    cycles[p] = 1
                    seq_id += 1
                    ev = {
                        "event_seq_id": seq_id,
                        "emitter_module": "CORE.TEMPORAL_EVENTS",
                        "event_type": "WEAKEN_START",
                        "subject_id": f"MA_{p}",
                        "direction_s": direction_s,
                        "event_time": ct,
                        "observed_at": ct,
                        "confirmed_at": ct,
                        "available_at": av,
                        "roundtrip_cycle_index": cycles[p],
                        "previous_nonzero_side": None,
                        "touch_duration_before_event": None,
                    }
                    assert_event_clock_inequality(ev)
                    events.append(ev)
            elif cur == "WEAK_UNRECOVERED":
                if d_val > 0:
                    states[p] = "RECOVERED"
                    seq_id += 1
                    ev = {
                        "event_seq_id": seq_id,
                        "emitter_module": "CORE.TEMPORAL_EVENTS",
                        "event_type": "RECOVER_CONFIRMED",
                        "subject_id": f"MA_{p}",
                        "direction_s": direction_s,
                        "event_time": ct,
                        "observed_at": ct,
                        "confirmed_at": ct,
                        "available_at": av,
                        "roundtrip_cycle_index": cycles[p],
                        "previous_nonzero_side": None,
                        "touch_duration_before_event": None,
                    }
                    assert_event_clock_inequality(ev)
                    events.append(ev)
            elif cur == "RECOVERED":
                if d_val <= 0:
                    states[p] = "RECOVERED_THEN_FAILED"
                    seq_id += 1
                    ev = {
                        "event_seq_id": seq_id,
                        "emitter_module": "CORE.TEMPORAL_EVENTS",
                        "event_type": "RECOVERY_FAILED",
                        "subject_id": f"MA_{p}",
                        "direction_s": direction_s,
                        "event_time": ct,
                        "observed_at": ct,
                        "confirmed_at": ct,
                        "available_at": av,
                        "roundtrip_cycle_index": cycles[p],
                        "previous_nonzero_side": None,
                        "touch_duration_before_event": None,
                    }
                    assert_event_clock_inequality(ev)
                    events.append(ev)
            elif cur == "RECOVERED_THEN_FAILED":
                if d_val > 0:
                    states[p] = "RECOVERED"
                    cycles[p] += 1
                    seq_id += 1
                    ev = {
                        "event_seq_id": seq_id,
                        "emitter_module": "CORE.TEMPORAL_EVENTS",
                        "event_type": "RECOVER_CONFIRMED",
                        "subject_id": f"MA_{p}",
                        "direction_s": direction_s,
                        "event_time": ct,
                        "observed_at": ct,
                        "confirmed_at": ct,
                        "available_at": av,
                        "roundtrip_cycle_index": cycles[p],
                        "previous_nonzero_side": None,
                        "touch_duration_before_event": None,
                    }
                    assert_event_clock_inequality(ev)
                    events.append(ev)

    topo = classify_window_propagation_topology(states, events)
    return {
        "s0": s0,
        "t": t,
        "lifecycle_states": states,
        "roundtrip_cycles": cycles,
        "events": events,
        "topology": topo,
    }


@dataclass
class TemporalEventsState:
    segment_id: Optional[str] = None
    lifecycle_state: Dict[int, str] = field(default_factory=lambda: {p: "UNKNOWN" for p in MA_PERIODS_11})
    roundtrip_cycle_index: Dict[int, int] = field(default_factory=lambda: {p: 0 for p in MA_PERIODS_11})
    event_log: List[Dict[str, Any]] = field(default_factory=list)
    event_seq_counter: int = 0
    had_gap_break: bool = False

    def reset_lifecycle_only(self, *, gap_break: bool = False) -> None:
        # Append-only event_log is NEVER overwritten or cleared within a segment!
        for p in MA_PERIODS_11:
            self.lifecycle_state[p] = "UNKNOWN"
            self.roundtrip_cycle_index[p] = 0
        if gap_break:
            self.had_gap_break = True


class TemporalEventsModule:
    module_id: str = "CORE.TEMPORAL_EVENTS"
    core_free_parameter_count: int = 2

    def init_state(self) -> TemporalEventsState:
        return TemporalEventsState()

    def update(
        self,
        state: Optional[TemporalEventsState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
        *,
        d_int_by_ma: Dict[int, Optional[int]],
    ) -> Tuple[TemporalEventsState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state = self.init_state()
        state.segment_id = bar.segment_id

        periods = cfg.ma_periods
        s = ctx.direction_s

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset_lifecycle_only(gap_break=bar.gap_break)
            if not usable:
                return (
                    state,
                    {},
                    {
                        "temporal_lifecycle_state": {p: "UNKNOWN" for p in periods},
                        "roundtrip_cycle_index": {p: 0 for p in periods},
                        "unknown_reason": {p: "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER" for p in periods},
                    },
                    [],
                )

        new_events: List[Dict[str, Any]] = []
        u_rsn: Dict[int, str] = {}

        for p in periods:
            d_val = d_int_by_ma.get(p)
            if d_val is None:
                state.lifecycle_state[p] = "UNKNOWN"
                u_rsn[p] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"
                continue

            u_rsn[p] = "NONE"
            cur = state.lifecycle_state[p]
            emitted_type: Optional[str] = None

            if cur == "UNKNOWN":
                if d_val > 0:
                    state.lifecycle_state[p] = "NEVER_WEAK"
                else:
                    state.lifecycle_state[p] = "WEAK_UNRECOVERED"
                    state.roundtrip_cycle_index[p] = 1
                    emitted_type = "WEAKEN_START"
            elif cur == "NEVER_WEAK":
                if d_val <= 0:
                    state.lifecycle_state[p] = "WEAK_UNRECOVERED"
                    state.roundtrip_cycle_index[p] = 1
                    emitted_type = "WEAKEN_START"
            elif cur == "WEAK_UNRECOVERED":
                if d_val > 0:
                    state.lifecycle_state[p] = "RECOVERED"
                    emitted_type = "RECOVER_CONFIRMED"
            elif cur == "RECOVERED":
                if d_val <= 0:
                    state.lifecycle_state[p] = "RECOVERED_THEN_FAILED"
                    emitted_type = "RECOVERY_FAILED"
            elif cur == "RECOVERED_THEN_FAILED":
                if d_val > 0:
                    state.lifecycle_state[p] = "RECOVERED"
                    state.roundtrip_cycle_index[p] += 1
                    emitted_type = "RECOVER_CONFIRMED"

            if emitted_type is not None:
                state.event_seq_counter += 1
                ev = {
                    "event_seq_id": state.event_seq_counter,
                    "emitter_module": self.module_id,
                    "event_type": emitted_type,
                    "subject_id": f"MA_{p}",
                    "direction_s": s,
                    "event_time": bar.close_ts,
                    "observed_at": bar.close_ts,
                    "confirmed_at": bar.close_ts,
                    "available_at": bar.available_at,
                    "roundtrip_cycle_index": state.roundtrip_cycle_index[p],
                    "previous_nonzero_side": None,
                    "touch_duration_before_event": None,
                }
                assert_event_clock_inequality(ev)
                state.event_log.append(ev)
                new_events.append(ev)

        return (
            state,
            {},
            {
                "temporal_lifecycle_state": {p: state.lifecycle_state[p] for p in periods},
                "roundtrip_cycle_index": {p: state.roundtrip_cycle_index[p] for p in periods},
                "unknown_reason": u_rsn,
            },
            new_events,
        )
