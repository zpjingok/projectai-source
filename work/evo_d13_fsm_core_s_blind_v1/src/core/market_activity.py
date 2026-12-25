"""CORE.MARKET_ACTIVITY — Thin wrapper over BASE30 ME (k=5, B=80), ATR14_safe isolation, and POOL30 me_pullback_quiet_l2_v1.

100% pure Python 3.9+ standard library only.
Strictly preserves full UNKNOWN_* semantics and isolates ATR14_safe from ATR60_raw.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import (
    ATR_SAFE_FLOOR_A_TICKS,
    ATR_SAFE_FLOOR_B_DEN,
    ATR_SAFE_FLOOR_B_NUM,
    LOCK_CONT_BAND_TICKS,
    LOCK_ONSET_1BAR_ATR14_MULT,
    LOCK_ONSET_1BAR_MIN_TICKS,
    LOCK_ONSET_3BAR_ATR14_MULT,
    LOCK_ONSET_3BAR_MIN_TICKS,
    LOCK_ONSET_NO_ATR_MIN_TICKS,
    LOCK_RANGE_TICKS_MAX,
    ME_ACTIVE_BG_RATIO_MIN_DEN,
    ME_ACTIVE_BG_RATIO_MIN_NUM,
    ME_ACTIVE_TICK_MIN,
    ME_BG_B,
    ME_DORMANT_NARROW_RATIO_MIN_DEN,
    ME_DORMANT_NARROW_RATIO_MIN_NUM,
    ME_DORMANT_NARROW_TICK_MAX,
    ME_DORMANT_NET_DISP_TICKS_MAX,
    ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN,
    ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM,
    ME_LOCAL_K,
    QUIET_MIN_BARS,
)
from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    is_bar_ohlc_usable,
    scale_price_exact,
    validate_bar_causal_clock,
)


def _median_2x_sorted(sorted_vals: Sequence[int]) -> int:
    m = len(sorted_vals)
    if m == 0:
        raise ValueError("EMPTY_MEDIAN")
    mid = m // 2
    if m % 2 == 1:
        return 2 * int(sorted_vals[mid])
    return int(sorted_vals[mid - 1]) + int(sorted_vals[mid])


def compute_me_pullback_quiet_l2_v1(
    *,
    h_int: Sequence[int],
    l_int: Sequence[int],
    streak_valid: Sequence[int],
    p: int,
    s0: int,
    t: int,
    tick_int: int,
    base30_me_bg: Optional[float],
    base30_data_quality_status: str,
    base30_limit_lock_status: str,
    base30_conflict_code: str,
) -> Dict[str, Any]:
    """Exact POOL30 me_pullback_quiet_l2_v1 + normalized DISCRETE_STATE_SCHEMA mapping."""
    age = t - s0 + 1
    tk = int(tick_int)
    if tk <= 0:
        raise ValueError(f"NONPOSITIVE_TICK_INT:{tk}")

    r_push_med_ticks: Optional[float] = None
    r_pb_med_ticks: Optional[float] = None
    q_pb_ratio: Optional[float] = None
    push_r_ge_2_share: Optional[float] = None
    med2x_push: Optional[int] = None
    med2x_pb: Optional[int] = None
    push_ge2_cnt = 0

    if p >= 7 and p < len(h_int) and streak_valid[p] >= 8:
        push_ranges = sorted(int(h_int[i]) - int(l_int[i]) for i in range(p - 7, p + 1))
        med2x_push = _median_2x_sorted(push_ranges)
        r_push_med_ticks = float(med2x_push) / float(2 * tk)
        push_ge2_cnt = sum(1 for rv in push_ranges if rv >= 2 * tk)
        push_r_ge_2_share = float(push_ge2_cnt) / 8.0

    if 0 <= s0 <= t < len(h_int) and streak_valid[t] >= age:
        pb_ranges = sorted(int(h_int[i]) - int(l_int[i]) for i in range(s0, t + 1))
        med2x_pb = _median_2x_sorted(pb_ranges)
        r_pb_med_ticks = float(med2x_pb) / float(2 * tk)

    if med2x_push is not None and med2x_push > 0 and med2x_pb is not None:
        q_pb_ratio = float(med2x_pb) / float(med2x_push)

    no_limit_conflict = (
        base30_limit_lock_status == "EXCLUDED"
        and base30_conflict_code not in ("LIMIT_LOCK_CURRENT_SUPERSEDES_ME", "LIMIT_LOCK_IN_WINDOW_CONFLICT")
    )

    if base30_data_quality_status != "VALID":
        l2_state, l2_reason = "UNKNOWN_DATA_INVALID", f"DATA_QUALITY_{base30_data_quality_status}"
        schema_state = "UNKNOWN_INVALID_ANCHOR"
    elif not no_limit_conflict:
        l2_state, l2_reason = "UNKNOWN_LIMIT_CONFLICT", f"LIMIT_CONFLICT_{base30_limit_lock_status}_{base30_conflict_code}"
        schema_state = "UNKNOWN_INVALID_ANCHOR"
    elif age < QUIET_MIN_BARS:
        l2_state, l2_reason = "UNKNOWN_AGE_LT_2", "PULLBACK_AGE_LT_2"
        schema_state = "UNKNOWN_PB_TOO_SHORT"
    elif base30_me_bg is None or med2x_push is None or med2x_pb is None:
        l2_state, l2_reason = "UNKNOWN_INSUFFICIENT_HISTORY", "MISSING_ME_BG_OR_PUSH_WINDOW"
        schema_state = "UNKNOWN_BG_MISSING"
    elif med2x_push <= 0:
        l2_state, l2_reason = "UNKNOWN_ZERO_PUSH_MEDIAN_RANGE", "R_PUSH_LE_0"
        schema_state = "UNKNOWN_PB_ZERO_DENOM"
    else:
        me_bg_ok = float(base30_me_bg) >= 0.60 - 1e-12
        push_act_ok = (5 * push_ge2_cnt) >= 24
        q_ok = (2 * med2x_pb) <= med2x_push
        if me_bg_ok and push_act_ok and q_ok:
            l2_state, l2_reason = "TRUE", "ALL_CRITERIA_MET"
            schema_state = "TRUE"
        else:
            fails: List[str] = []
            if not me_bg_ok:
                fails.append("ME_BG_LT_060")
            if not push_act_ok:
                fails.append("PUSH_ACT_LT_060")
            if not q_ok:
                fails.append("Q_PB_GT_050")
            l2_state, l2_reason = "FALSE", "|".join(fails)
            schema_state = "UNKNOWN_BG_INACTIVE" if not me_bg_ok else "FALSE"

    return {
        "me_pullback_quiet_l2_v1": l2_state,
        "me_pullback_quiet_l2_reason": l2_reason,
        "me_pullback_quiet_state": schema_state,
        "r_push_median_ticks": r_push_med_ticks,
        "r_pb_median_ticks": r_pb_med_ticks,
        "q_pb_ratio": q_pb_ratio,
        "push_r_ge_2_share": push_r_ge_2_share,
    }


@dataclass
class MarketActivityState:
    segment_id: Optional[str] = None
    run_o: List[int] = field(default_factory=list)
    run_h: List[int] = field(default_factory=list)
    run_l: List[int] = field(default_factory=list)
    run_c: List[int] = field(default_factory=list)
    run_rng: List[int] = field(default_factory=list)
    run_tr: List[int] = field(default_factory=list)
    run_lock_flag: List[int] = field(default_factory=list)
    loc_sorted: List[int] = field(default_factory=list)
    bg_sorted: List[int] = field(default_factory=list)
    sum_tr14: int = 0
    prev_sum_tr14: Optional[int] = None
    loc_ge2: int = 0
    loc_lock_cnt: int = 0
    bg_ge2_cnt: int = 0
    bg_02_cnt: int = 0
    bg_lock_cnt: int = 0
    prev_lock_active: bool = False
    prev_lock_dir: str = "UNKNOWN"
    prev_lock_h: int = 0
    prev_lock_l: int = 0
    last_valid_pre_lock_sum_tr14: Optional[int] = None
    in_lock_streak: bool = False
    frozen_floor_56x_int: Optional[int] = None
    cur_floor_hit_streak: int = 0
    had_gap_break: bool = False

    def reset_streak(self, *, gap_break: bool = False) -> None:
        self.run_o.clear()
        self.run_h.clear()
        self.run_l.clear()
        self.run_c.clear()
        self.run_rng.clear()
        self.run_tr.clear()
        self.run_lock_flag.clear()
        self.loc_sorted.clear()
        self.bg_sorted.clear()
        self.sum_tr14 = 0
        self.prev_sum_tr14 = None
        self.loc_ge2 = 0
        self.loc_lock_cnt = 0
        self.bg_ge2_cnt = 0
        self.bg_02_cnt = 0
        self.bg_lock_cnt = 0
        self.prev_lock_active = False
        self.prev_lock_dir = "UNKNOWN"
        self.prev_lock_h = 0
        self.prev_lock_l = 0
        self.last_valid_pre_lock_sum_tr14 = None
        self.in_lock_streak = False
        self.frozen_floor_56x_int = None
        self.cur_floor_hit_streak = 0
        if gap_break:
            self.had_gap_break = True


class MarketActivityModule:
    """Thin streaming & batch wrapper inheriting exact BASE30 ME + ATR14_safe isolation."""

    module_id: str = "CORE.MARKET_ACTIVITY"
    core_free_parameter_count: int = 5

    def init_state(self) -> MarketActivityState:
        return MarketActivityState()

    def update(
        self,
        state: Optional[MarketActivityState],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
    ) -> Tuple[MarketActivityState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(bar)
        if state is None:
            state = self.init_state()

        if state.segment_id is not None and state.segment_id != bar.segment_id:
            state.reset_streak(gap_break=False)
            state.had_gap_break = False
        state.segment_id = bar.segment_id

        tk = int(bar.tick_int) if bar.tick_int is not None else scale_price_exact(bar.tick_size, bar.price_scale)
        inv_ps = 1.0 / float(bar.price_scale)
        K = ME_LOCAL_K
        B = ME_BG_B
        KB = K + B

        usable = is_bar_ohlc_usable(bar)
        if bar.gap_break or not usable:
            state.reset_streak(gap_break=bar.gap_break)
            if not usable:
                dq = "PLACEHOLDER" if bar.is_placeholder_or_halt else "BAD_OHLC"
                return (
                    state,
                    {
                        "me_local": None,
                        "me_bg": None,
                        "me_q_pb_ratio": None,
                        "atr14_raw": None,
                        "atr14_safe": None,
                    },
                    {
                        "me_activity_state": "UNKNOWN_INVALID",
                        "data_quality_status": dq,
                        "me_limit_lock_status": "UNKNOWN",
                        "me_limit_lock_direction": "UNKNOWN",
                        "me_bg_dormant": "UNKNOWN",
                        "me_local_quiet_in_active_bg": "UNKNOWN",
                        "conflict_code": f"DATA_INVALID_{dq}",
                        "atr14_safe_floor_hit": False,
                        "atr14_safe_status": f"UNKNOWN_DATA_INVALID_{dq}",
                    },
                    [],
                )

        assert bar.open_int is not None and bar.high_int is not None
        assert bar.low_int is not None and bar.close_int is not None
        oi, hi, li, ci = int(bar.open_int), int(bar.high_int), int(bar.low_int), int(bar.close_int)
        rng_i = hi - li

        # Exact TR14 / ATR14_raw (isolated from ATR60_raw!)
        cur_sum_tr14: Optional[int] = None
        atr14_raw_val: Optional[float] = None
        if state.run_c:
            prev_c = state.run_c[-1]
            tr_i = max(rng_i, abs(hi - prev_c), abs(li - prev_c))
            state.run_tr.append(tr_i)
            state.sum_tr14 += tr_i
            if len(state.run_tr) > 14:
                state.sum_tr14 -= state.run_tr[-15]
            if len(state.run_tr) >= 14:
                cur_sum_tr14 = state.sum_tr14
                atr14_raw_val = float(cur_sum_tr14) * inv_ps / 14.0

        # Level 2: Pure-OHLC limit-lock evidence (100% mirror & scale invariant, matching BASE30)
        l_stat = "EXCLUDED"
        l_dir = "UNKNOWN"
        if rng_i <= LOCK_RANGE_TICKS_MAX * tk:
            continued = False
            if state.prev_lock_active:
                if state.prev_lock_dir == "LIMIT_LOCK_UP" and li >= state.prev_lock_h - LOCK_CONT_BAND_TICKS * tk:
                    l_stat, l_dir, continued = "SUSPECTED", "LIMIT_LOCK_UP", True
                elif state.prev_lock_dir == "LIMIT_LOCK_DOWN" and hi <= state.prev_lock_l + LOCK_CONT_BAND_TICKS * tk:
                    l_stat, l_dir, continued = "SUSPECTED", "LIMIT_LOCK_DOWN", True
            if not continued and state.run_c:
                d1 = ci - state.run_c[-1]
                if state.prev_sum_tr14 is not None and state.prev_sum_tr14 > 0:
                    thr1 = max(LOCK_ONSET_1BAR_ATR14_MULT * state.prev_sum_tr14, 14 * LOCK_ONSET_1BAR_MIN_TICKS * tk)
                    if 14 * abs(d1) >= thr1:
                        if d1 > 0 and (rng_i == 0 or ci == hi):
                            l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_UP"
                        elif d1 < 0 and (rng_i == 0 or ci == li):
                            l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_DOWN"
                    if l_stat != "SUSPECTED" and len(state.run_c) >= 3:
                        d3 = ci - state.run_c[-3]
                        thr3 = max(LOCK_ONSET_3BAR_ATR14_MULT * state.prev_sum_tr14, 14 * LOCK_ONSET_3BAR_MIN_TICKS * tk)
                        if 14 * abs(d3) >= thr3:
                            if d3 > 0 and (rng_i == 0 or ci == hi):
                                l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_UP"
                            elif d3 < 0 and (rng_i == 0 or ci == li):
                                l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_DOWN"
                else:
                    if rng_i == 0 and abs(d1) >= LOCK_ONSET_NO_ATR_MIN_TICKS * tk:
                        l_stat = "SUSPECTED"
                        l_dir = "LIMIT_LOCK_UP" if d1 > 0 else "LIMIT_LOCK_DOWN"

        is_lock_now = l_stat in ("CONFIRMED", "SUSPECTED")

        # ATR14_safe isolation (strictly never modifies ATR60_raw)
        atr14_safe_val: Optional[float] = None
        floor_hit = False
        atr_safe_stat = "UNKNOWN_INSUFFICIENT_HISTORY"
        if is_lock_now:
            if not state.in_lock_streak:
                state.in_lock_streak = True
                if state.last_valid_pre_lock_sum_tr14 is not None and state.last_valid_pre_lock_sum_tr14 > 0:
                    state.frozen_floor_56x_int = max(
                        ATR_SAFE_FLOOR_A_TICKS * 14 * ATR_SAFE_FLOOR_B_DEN * tk,
                        ATR_SAFE_FLOOR_B_NUM * state.last_valid_pre_lock_sum_tr14,
                    )
                else:
                    state.frozen_floor_56x_int = None
            if state.frozen_floor_56x_int is not None:
                f_val = float(state.frozen_floor_56x_int) * inv_ps / float(14 * ATR_SAFE_FLOOR_B_DEN)
                if cur_sum_tr14 is not None:
                    if ATR_SAFE_FLOOR_B_DEN * cur_sum_tr14 < state.frozen_floor_56x_int:
                        atr14_safe_val = f_val
                        floor_hit = True
                        state.cur_floor_hit_streak += 1
                        atr_safe_stat = "FLOOR_ACTIVE_HIT"
                    else:
                        atr14_safe_val = float(cur_sum_tr14) * inv_ps / 14.0
                        state.cur_floor_hit_streak = 0
                        atr_safe_stat = "LOCK_STREAK_RAW_ABOVE_FLOOR"
                else:
                    state.cur_floor_hit_streak = 0
                    atr_safe_stat = "UNKNOWN_MISSING_RAW_ATR14"
            else:
                state.cur_floor_hit_streak = 0
                atr_safe_stat = "UNKNOWN_MISSING_PRE_LOCK_ATR14"
        else:
            was_locked = state.in_lock_streak
            state.in_lock_streak = False
            state.frozen_floor_56x_int = None
            state.cur_floor_hit_streak = 0
            if cur_sum_tr14 is not None:
                atr14_safe_val = float(cur_sum_tr14) * inv_ps / 14.0
                atr_safe_stat = "RAW_RESTORED_UNLOCKED" if was_locked else "RAW_NORMAL"
                if cur_sum_tr14 > 0:
                    state.last_valid_pre_lock_sum_tr14 = cur_sum_tr14
            else:
                atr_safe_stat = "UNKNOWN_INSUFFICIENT_HISTORY"

        state.prev_lock_active = is_lock_now
        state.prev_lock_dir = l_dir if is_lock_now else "UNKNOWN"
        state.prev_lock_h = hi
        state.prev_lock_l = li
        state.prev_sum_tr14 = cur_sum_tr14

        # Update sliding disjoint local [t-4..t] and bg [t-84..t-5] windows
        lf = 1 if is_lock_now else 0
        state.run_o.append(oi)
        state.run_h.append(hi)
        state.run_l.append(li)
        state.run_c.append(ci)
        state.run_rng.append(rng_i)
        state.run_lock_flag.append(lf)
        st = len(state.run_rng)

        bisect.insort(state.loc_sorted, rng_i)
        if rng_i >= ME_ACTIVE_TICK_MIN * tk:
            state.loc_ge2 += 1
        state.loc_lock_cnt += lf

        if st > K:
            mv_rng = state.run_rng[st - 1 - K]
            mv_lf = state.run_lock_flag[st - 1 - K]
            pos = bisect.bisect_left(state.loc_sorted, mv_rng)
            state.loc_sorted.pop(pos)
            if mv_rng >= ME_ACTIVE_TICK_MIN * tk:
                state.loc_ge2 -= 1
            state.loc_lock_cnt -= mv_lf

            bisect.insort(state.bg_sorted, mv_rng)
            if mv_rng >= ME_ACTIVE_TICK_MIN * tk:
                state.bg_ge2_cnt += 1
            if mv_rng <= ME_DORMANT_NARROW_TICK_MAX * tk:
                state.bg_02_cnt += 1
            state.bg_lock_cnt += mv_lf

        if st > KB:
            ev_rng = state.run_rng[st - 1 - KB]
            ev_lf = state.run_lock_flag[st - 1 - KB]
            pos = bisect.bisect_left(state.bg_sorted, ev_rng)
            state.bg_sorted.pop(pos)
            if ev_rng >= ME_ACTIVE_TICK_MIN * tk:
                state.bg_ge2_cnt -= 1
            if ev_rng <= ME_DORMANT_NARROW_TICK_MAX * tk:
                state.bg_02_cnt -= 1
            state.bg_lock_cnt -= ev_lf

        me_local_val: Optional[float] = None
        me_bg_val: Optional[float] = None
        two_med_loc: Optional[int] = None
        if st >= K:
            me_local_val = float(state.loc_ge2) / float(K)
            two_med_loc = _median_2x_sorted(state.loc_sorted)

        bg_dorm = "UNKNOWN"
        loc_quiet = "UNKNOWN"
        cfl_code = "LIMIT_LOCK_CURRENT_SUPERSEDES_ME" if is_lock_now else "INSUFFICIENT_HISTORY_BG"

        if st >= KB:
            me_bg_val = float(state.bg_ge2_cnt) / float(B)
            two_med_bg = _median_2x_sorted(state.bg_sorted)
            bg_start_pos = st - KB
            bg_end_pos = st - 1 - K
            net_disp_int = abs(state.run_c[bg_end_pos] - state.run_o[bg_start_pos])

            raw_dormant = (
                (state.bg_02_cnt * ME_DORMANT_NARROW_RATIO_MIN_DEN >= B * ME_DORMANT_NARROW_RATIO_MIN_NUM)
                and (net_disp_int <= ME_DORMANT_NET_DISP_TICKS_MAX * tk)
            )
            if two_med_bg > 0 and two_med_loc is not None:
                raw_local_quiet: Optional[bool] = (
                    (state.bg_ge2_cnt * ME_ACTIVE_BG_RATIO_MIN_DEN >= B * ME_ACTIVE_BG_RATIO_MIN_NUM)
                    and (two_med_loc * ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN <= two_med_bg * ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM)
                )
            else:
                raw_local_quiet = None

            if is_lock_now or state.bg_lock_cnt > 0:
                bg_dorm = "UNKNOWN"
            else:
                bg_dorm = "TRUE" if raw_dormant else "FALSE"

            if is_lock_now or state.loc_lock_cnt > 0 or state.bg_lock_cnt > 0 or two_med_bg == 0:
                loc_quiet = "UNKNOWN"
            else:
                loc_quiet = "TRUE" if raw_local_quiet else "FALSE"

            if is_lock_now:
                cfl_code = "LIMIT_LOCK_CURRENT_SUPERSEDES_ME"
            elif state.loc_lock_cnt > 0 or state.bg_lock_cnt > 0:
                cfl_code = "LIMIT_LOCK_IN_WINDOW_CONFLICT"
            elif bg_dorm == "TRUE" and loc_quiet == "TRUE":
                cfl_code = "OVERLAP_BG_DORMANT_AND_LOCAL_QUIET"
            elif two_med_bg == 0:
                cfl_code = "ZERO_BG_MEDIAN_DENOM"
            else:
                cfl_code = "NONE"

            # Normalized 7-enum CORE.MARKET_ACTIVITY.me_activity_state
            if is_lock_now or state.loc_lock_cnt > 0 or state.bg_lock_cnt > 0:
                me_act_state = "UNKNOWN_INVALID"
            elif two_med_bg == 0:
                me_act_state = "UNKNOWN_ZERO_DENOM"
            elif state.bg_ge2_cnt * ME_ACTIVE_BG_RATIO_MIN_DEN < B * ME_ACTIVE_BG_RATIO_MIN_NUM:
                me_act_state = "INACTIVE_BG"
            elif loc_quiet == "TRUE":
                me_act_state = "ACTIVE_QUIET"
            else:
                me_act_state = "ACTIVE_NOISY"
        else:
            me_act_state = "UNKNOWN_GAP_BREAK" if state.had_gap_break else "UNKNOWN_WARMUP"

        return (
            state,
            {
                "me_local": me_local_val,
                "me_bg": me_bg_val,
                "me_q_pb_ratio": None,
                "atr14_raw": atr14_raw_val,
                "atr14_safe": atr14_safe_val,
            },
            {
                "me_activity_state": me_act_state,
                "data_quality_status": "VALID",
                "me_limit_lock_status": l_stat,
                "me_limit_lock_direction": l_dir,
                "me_bg_dormant": bg_dorm,
                "me_local_quiet_in_active_bg": loc_quiet,
                "conflict_code": cfl_code,
                "atr14_safe_floor_hit": floor_hit,
                "atr14_safe_status": atr_safe_stat,
            },
            [],
        )
