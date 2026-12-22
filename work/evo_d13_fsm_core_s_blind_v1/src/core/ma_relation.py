"""CORE.MA_RELATION — 10 authorized adjacent MA pairs + R16 exact integer cross/touch distinction.

100% pure Python 3.9+ standard library only.
Forbids all non-adjacent pairs (55-pair free search physically rejected).
Distinguishes CROSS_TO_* (opposite-side cross, increments cross_count) from
TOUCH_RETURN_* (same-side touch return, increments touch_return_count ONLY).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import AUTHORIZED_ADJACENT_PAIRS_10, MA_PERIODS_11
from .contracts import (
    CausalContext,
    CoreConfig,
    CoreContractError,
    VisibleBar,
    is_bar_ohlc_usable,
    sgn_int,
    validate_bar_causal_clock,
)


def classify_r16_relation(g_int: Optional[int], dg_int: Optional[int]) -> str:
    """Exact R16 7-state + UNKNOWN classification using signed ΔG_int (NEVER |G(t)| - |G(t-1)|)."""
    if g_int is None:
        return "UNKNOWN"
    g = int(g_int)
    if g == 0:
        return "TOUCH"
    if dg_int is None:
        return "UNKNOWN"
    dg = int(dg_int)
    if g > 0:
        if dg > 0:
            return "ORDERED_WIDENING"
        if dg < 0:
            return "ORDERED_NARROWING"
        return "ORDERED_STABLE"
    # g < 0
    if dg < 0:
        return "INVERTED_WIDENING"
    if dg > 0:
        return "INVERTED_NARROWING"
    return "INVERTED_STABLE"


@dataclass
class MARelationState:
    segment_id: Optional[str] = None
    run_c: List[int] = field(default_factory=list)
    run_tr: List[int] = field(default_factory=list)
    sum_tr60: int = 0
    running_ma_sums: Dict[int, int] = field(default_factory=lambda: {p: 0 for p in MA_PERIODS_11})
    prev_g_int: Dict[Tuple[int, int], Optional[int]] = field(
        default_factory=lambda: {pair: None for pair in AUTHORIZED_ADJACENT_PAIRS_10}
    )
    previous_nonzero_side: Dict[Tuple[int, int], int] = field(
        default_factory=lambda: {pair: 0 for pair in AUTHORIZED_ADJACENT_PAIRS_10}
    )
    touch_duration: Dict[Tuple[int, int], int] = field(
        default_factory=lambda: {pair: 0 for pair in AUTHORIZED_ADJACENT_PAIRS_10}
    )
    cross_count: Dict[Tuple[int, int], int] = field(
        default_factory=lambda: {pair: 0 for pair in AUTHORIZED_ADJACENT_PAIRS_10}
    )
    touch_return_count: Dict[Tuple[int, int], int] = field(
        default_factory=lambda: {pair: 0 for pair in AUTHORIZED_ADJACENT_PAIRS_10}
    )
    event_seq_counter: int = 0
    had_gap_break: bool = False

    def reset_streak(self, *, gap_break: bool = False) -> None:
        self.run_c.clear()
        self.run_tr.clear()
        self.sum_tr60 = 0
        for p in MA_PERIODS_11:
            self.running_ma_sums[p] = 0
        for pair in AUTHORIZED_ADJACENT_PAIRS_10:
            self.prev_g_int[pair] = None
            self.previous_nonzero_side[pair] = 0
            self.touch_duration[pair] = 0
        if gap_break:
            self.had_gap_break = True


class MARelationModule:
    module_id: str = "CORE.MA_RELATION"
    core_free_parameter_count: int = 2

    @staticmethod
    def assert_authorized_pair(a: int, b: int) -> Tuple[int, int]:
        pair = (int(a), int(b))
        if pair not in AUTHORIZED_ADJACENT_PAIRS_10:
            raise CoreContractError("UNAUTHORIZED_MA_PAIR", f"pair={pair} not in 10 authorized adjacent pairs")
        return pair

    def init_state(self) -> MARelationState:
        return MARelationState()

    def update(
        self,
        state: Optional[MARelationState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> Tuple[MARelationState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state.reset_streak(gap_break=False)
            for pair in AUTHORIZED_ADJACENT_PAIRS_10:
                state.cross_count[pair] = 0
                state.touch_return_count[pair] = 0
            state.event_seq_counter = 0
            state.had_gap_break = False
        state.segment_id = bar.segment_id

        pairs = cfg.authorized_pairs
        s = ctx.direction_s

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset_streak(gap_break=bar.gap_break)
            if not usable:
                return (
                    state,
                    {
                        "gap_atr": {pair: None for pair in pairs},
                        "opening_velocity_atr": {pair: None for pair in pairs},
                    },
                    {
                        "pair_relation_state": {pair: "UNKNOWN" for pair in pairs},
                        "previous_nonzero_side": {pair: 0 for pair in pairs},
                        "touch_duration": {pair: 0 for pair in pairs},
                        "cross_count": {pair: state.cross_count[pair] for pair in pairs},
                        "touch_return_count": {pair: state.touch_return_count[pair] for pair in pairs},
                        "g_int": {pair: None for pair in pairs},
                        "dg_int": {pair: None for pair in pairs},
                        "unknown_reason": {pair: "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER" for pair in pairs},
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
        for p in cfg.ma_periods:
            state.running_ma_sums[p] += ci
            if st > p:
                state.running_ma_sums[p] -= state.run_c[st - 1 - p]

        atr60_scaled: Optional[float] = None
        atr_reason = "NONE"
        if ctx.use_bar_atr60_override and bar.atr60_raw is not None:
            if math.isfinite(bar.atr60_raw) and bar.atr60_raw > 0.0:
                atr60_scaled = float(bar.atr60_raw) * float(bar.price_scale)
            else:
                atr_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
        else:
            if len(state.run_tr) >= 60:
                if state.sum_tr60 > 0:
                    atr60_scaled = float(state.sum_tr60) / 60.0
                else:
                    atr_reason = "UNKNOWN_ZERO_ATR_DENOMINATOR"
            else:
                atr_reason = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"

        atr_ok = atr60_scaled is not None and atr60_scaled > 0.0

        gap_out: Dict[Tuple[int, int], Optional[float]] = {}
        open_out: Dict[Tuple[int, int], Optional[float]] = {}
        rel_state: Dict[Tuple[int, int], str] = {}
        prev_side_out: Dict[Tuple[int, int], int] = {}
        touch_dur_out: Dict[Tuple[int, int], int] = {}
        cc_out: Dict[Tuple[int, int], int] = {}
        trc_out: Dict[Tuple[int, int], int] = {}
        g_int_out: Dict[Tuple[int, int], Optional[int]] = {}
        dg_int_out: Dict[Tuple[int, int], Optional[int]] = {}
        u_rsn: Dict[Tuple[int, int], str] = {}
        events: List[Dict[str, Any]] = []

        for pair in pairs:
            a, b = pair
            if st < b:
                gap_out[pair] = None
                open_out[pair] = None
                rel_state[pair] = "UNKNOWN"
                prev_side_out[pair] = state.previous_nonzero_side[pair]
                touch_dur_out[pair] = state.touch_duration[pair]
                cc_out[pair] = state.cross_count[pair]
                trc_out[pair] = state.touch_return_count[pair]
                g_int_out[pair] = None
                dg_int_out[pair] = None
                u_rsn[pair] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"
                continue

            sa = state.running_ma_sums[a]
            sb = state.running_ma_sums[b]
            g_int = s * (b * sa - a * sb)
            prev_g = state.prev_g_int[pair]
            dg_int = (g_int - prev_g) if (prev_g is not None and st >= b + 1) else None

            g_int_out[pair] = g_int
            dg_int_out[pair] = dg_int
            rel_state[pair] = classify_r16_relation(g_int, dg_int)

            if atr_ok:
                assert atr60_scaled is not None
                gap_out[pair] = float(g_int) / (float(a * b) * atr60_scaled)
                if dg_int is not None:
                    open_out[pair] = float(dg_int) / (float(b) * atr60_scaled)
                    u_rsn[pair] = "NONE"
                else:
                    open_out[pair] = None
                    u_rsn[pair] = "UNKNOWN_GAP_BREAK_RESET" if state.had_gap_break else "UNKNOWN_INSUFFICIENT_WARMUP"
            else:
                gap_out[pair] = None
                open_out[pair] = None
                u_rsn[pair] = atr_reason

            # R16 event emission: opposite-side CROSS_TO_* vs same-side TOUCH_RETURN_*
            prev_nz = state.previous_nonzero_side[pair]
            td_before = state.touch_duration[pair]
            ev_type: Optional[str] = None

            if g_int == 0:
                state.touch_duration[pair] = td_before + 1
            elif g_int > 0:
                if prev_nz == -1:
                    ev_type = "CROSS_TO_ORDERED"
                    state.cross_count[pair] += 1
                elif prev_nz == 1 and prev_g == 0:
                    ev_type = "TOUCH_RETURN_ORDERED"
                    state.touch_return_count[pair] += 1
                state.previous_nonzero_side[pair] = 1
                state.touch_duration[pair] = 0
            else:
                # g_int < 0
                if prev_nz == 1:
                    ev_type = "CROSS_TO_INVERTED"
                    state.cross_count[pair] += 1
                elif prev_nz == -1 and prev_g == 0:
                    ev_type = "TOUCH_RETURN_INVERTED"
                    state.touch_return_count[pair] += 1
                state.previous_nonzero_side[pair] = -1
                state.touch_duration[pair] = 0

            if ev_type is not None:
                state.event_seq_counter += 1
                events.append(
                    {
                        "event_seq_id": state.event_seq_counter,
                        "emitter_module": self.module_id,
                        "event_type": ev_type,
                        "subject_id": f"PAIR_{a}_{b}",
                        "direction_s": s,
                        "event_time": bar.close_ts,
                        "observed_at": bar.close_ts,
                        "confirmed_at": bar.close_ts,
                        "available_at": bar.available_at,
                        "roundtrip_cycle_index": 0,
                        "previous_nonzero_side": prev_nz,
                        "touch_duration_before_event": td_before,
                    }
                )

            state.prev_g_int[pair] = g_int
            prev_side_out[pair] = state.previous_nonzero_side[pair]
            touch_dur_out[pair] = state.touch_duration[pair]
            cc_out[pair] = state.cross_count[pair]
            trc_out[pair] = state.touch_return_count[pair]

        return (
            state,
            {
                "gap_atr": gap_out,
                "opening_velocity_atr": open_out,
            },
            {
                "pair_relation_state": rel_state,
                "previous_nonzero_side": prev_side_out,
                "touch_duration": touch_dur_out,
                "cross_count": cc_out,
                "touch_return_count": trc_out,
                "g_int": g_int_out,
                "dg_int": dg_int_out,
                "unknown_reason": u_rsn,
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
