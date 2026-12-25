"""CORE.MA_KINEMATICS — Exact-integer 11-MA dual-scale velocity/acceleration + R15-B 9-cell state.

100% pure Python 3.9+ standard library only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import MA_PERIODS_11
from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    is_bar_ohlc_usable,
    sgn_int,
    validate_bar_causal_clock,
)

_R15B_MAP: Dict[Tuple[int, int], str] = {
    (1, 1): "POS_ACCELERATING",
    (1, -1): "POS_DECELERATING",
    (1, 0): "POS_STABLE",
    (-1, -1): "NEG_ACCELERATING",
    (-1, 1): "NEG_DECELERATING",
    (-1, 0): "NEG_STABLE",
    (0, 1): "FLAT_TURNING_POS",
    (0, -1): "FLAT_TURNING_NEG",
    (0, 0): "FLAT",
}


def classify_r15b(d_nt: Optional[int], b_nt: Optional[int]) -> str:
    """Exact R15-B integer bijection over (sgn(D_nt), sgn(B_nt)); invalid -> UNKNOWN first."""
    if d_nt is None or b_nt is None:
        return "UNKNOWN"
    return _R15B_MAP[(sgn_int(int(d_nt)), sgn_int(int(b_nt)))]


@dataclass
class MAKinematicsState:
    segment_id: Optional[str] = None
    run_c: List[int] = field(default_factory=list)
    run_tr: List[int] = field(default_factory=list)
    sum_tr60: int = 0
    prev_d_int: Dict[int, Optional[int]] = field(default_factory=lambda: {p: None for p in MA_PERIODS_11})
    prev_nonzero_d_sign: Dict[int, int] = field(default_factory=lambda: {p: 0 for p in MA_PERIODS_11})
    event_seq_counter: int = 0
    had_gap_break: bool = False

    def reset_streak(self, *, gap_break: bool = False) -> None:
        self.run_c.clear()
        self.run_tr.clear()
        self.sum_tr60 = 0
        for p in MA_PERIODS_11:
            self.prev_d_int[p] = None
            self.prev_nonzero_d_sign[p] = 0
        if gap_break:
            self.had_gap_break = True


class MAKinematicsModule:
    module_id: str = "CORE.MA_KINEMATICS"
    core_free_parameter_count: int = 2

    def init_state(self) -> MAKinematicsState:
        return MAKinematicsState()

    def update(
        self,
        state: Optional[MAKinematicsState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> Tuple[MAKinematicsState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state.reset_streak(gap_break=False)
            state.event_seq_counter = 0
            state.had_gap_break = False
        state.segment_id = bar.segment_id

        periods = cfg.ma_periods
        s = ctx.direction_s

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset_streak(gap_break=bar.gap_break)
            if not usable:
                return (
                    state,
                    {
                        "slope_atr_raw": {p: None for p in periods},
                        "velocity_pool30": {p: None for p in periods},
                        "acceleration_atr_raw": {p: None for p in periods},
                        "acceleration_period_scaled": {p: None for p in periods},
                    },
                    {
                        "kinematics_sign_state": {p: "UNKNOWN" for p in periods},
                        "d_int": {p: None for p in periods},
                        "b_int": {p: None for p in periods},
                        "unknown_reason": {p: "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER" for p in periods},
                    },
                    [],
                )

        assert bar.high_int is not None and bar.low_int is not None and bar.close_int is not None
        hi, li, ci = int(bar.high_int), int(bar.low_int), int(bar.close_int)

        if state.run_c:
            prev_c = state.run_c[-1]
            tr_i = max(hi - li, abs(hi - prev_c), abs(li - prev_c))
            state.run_tr.append(tr_i)
            state.sum_tr60 += tr_i
            if len(state.run_tr) > 60:
                state.sum_tr60 -= state.run_tr[-61]

        state.run_c.append(ci)
        st = len(state.run_c)

        # Resolve ATR60 denominator in scaled integer units
        atr60_scaled: Optional[float] = None
        atr_missing_reason = "NONE"
        if ctx.use_bar_atr60_override and bar.atr60_raw is not None:
            if math.isfinite(bar.atr60_raw) and bar.atr60_raw > 0.0:
                atr60_scaled = float(bar.atr60_raw) * float(bar.price_scale)
            else:
                atr_missing_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
        else:
            if len(state.run_tr) >= 60:
                if state.sum_tr60 > 0:
                    atr60_scaled = float(state.sum_tr60) / 60.0
                else:
                    atr_missing_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
            else:
                atr_missing_reason = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"

        atr_ok = atr60_scaled is not None and atr60_scaled > 0.0

        slope_raw: Dict[int, Optional[float]] = {}
        vel_p30: Dict[int, Optional[float]] = {}
        accel_raw: Dict[int, Optional[float]] = {}
        accel_scaled: Dict[int, Optional[float]] = {}
        sign_state: Dict[int, str] = {}
        d_int_out: Dict[int, Optional[int]] = {}
        b_int_out: Dict[int, Optional[int]] = {}
        unk_rsn: Dict[int, str] = {}
        events: List[Dict[str, Any]] = []

        for n_p in periods:
            if st >= n_p + 1:
                d_nt = s * (ci - state.run_c[st - 1 - n_p])
                d_int_out[n_p] = d_nt
                prev_d = state.prev_d_int[n_p]
                b_nt = (d_nt - prev_d) if (prev_d is not None and st >= n_p + 2) else None
                b_int_out[n_p] = b_nt

                # Exact integer R15-B 9-cell state (requires n + 2 bars)
                sign_state[n_p] = classify_r15b(d_nt, b_nt)

                # Continuous velocity & acceleration (shared current-bar A_t)
                if atr_ok:
                    assert atr60_scaled is not None
                    vel_p30[n_p] = float(d_nt) / atr60_scaled
                    slope_raw[n_p] = float(d_nt) / (float(n_p) * atr60_scaled)
                    if b_nt is not None:
                        accel_scaled[n_p] = float(b_nt) / atr60_scaled
                        accel_raw[n_p] = float(b_nt) / (float(n_p) * atr60_scaled)
                        unk_rsn[n_p] = "NONE"
                    else:
                        accel_scaled[n_p] = None
                        accel_raw[n_p] = None
                        unk_rsn[n_p] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"
                else:
                    vel_p30[n_p] = None
                    slope_raw[n_p] = None
                    accel_scaled[n_p] = None
                    accel_raw[n_p] = None
                    unk_rsn[n_p] = atr_missing_reason

                # Layer C velocity zero-cross event
                prev_nz = state.prev_nonzero_d_sign[n_p]
                if d_nt > 0:
                    if prev_nz == -1:
                        state.event_seq_counter += 1
                        events.append(
                            {
                                "event_seq_id": state.event_seq_counter,
                                "emitter_module": self.module_id,
                                "event_type": "VELOCITY_ZERO_CROSS_POS",
                                "subject_id": f"MA_{n_p}",
                                "direction_s": s,
                                "event_time": bar.close_ts,
                                "observed_at": bar.close_ts,
                                "confirmed_at": bar.close_ts,
                                "available_at": bar.available_at,
                                "roundtrip_cycle_index": 0,
                                "previous_nonzero_side": prev_nz,
                                "touch_duration_before_event": None,
                            }
                        )
                    state.prev_nonzero_d_sign[n_p] = 1
                elif d_nt < 0:
                    if prev_nz == 1:
                        state.event_seq_counter += 1
                        events.append(
                            {
                                "event_seq_id": state.event_seq_counter,
                                "emitter_module": self.module_id,
                                "event_type": "VELOCITY_ZERO_CROSS_NEG",
                                "subject_id": f"MA_{n_p}",
                                "direction_s": s,
                                "event_time": bar.close_ts,
                                "observed_at": bar.close_ts,
                                "confirmed_at": bar.close_ts,
                                "available_at": bar.available_at,
                                "roundtrip_cycle_index": 0,
                                "previous_nonzero_side": prev_nz,
                                "touch_duration_before_event": None,
                            }
                        )
                    state.prev_nonzero_d_sign[n_p] = -1

                state.prev_d_int[n_p] = d_nt
            else:
                d_int_out[n_p] = None
                b_int_out[n_p] = None
                slope_raw[n_p] = None
                vel_p30[n_p] = None
                accel_raw[n_p] = None
                accel_scaled[n_p] = None
                sign_state[n_p] = "UNKNOWN"
                unk_rsn[n_p] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"

        return (
            state,
            {
                "slope_atr_raw": slope_raw,
                "velocity_pool30": vel_p30,
                "acceleration_atr_raw": accel_raw,
                "acceleration_period_scaled": accel_scaled,
            },
            {
                "kinematics_sign_state": sign_state,
                "d_int": d_int_out,
                "b_int": b_int_out,
                "unknown_reason": unk_rsn,
            },
            events,
        )

    def run_segment(
        self,
        bars: Sequence[VisibleBar],
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> List[Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]]:
        st = self.init_state()
        out = []
        for b in bars:
            st, la, lb, lc = self.update(st, b, ctx, cfg)
            out.append((la, lb, lc))
        return out
