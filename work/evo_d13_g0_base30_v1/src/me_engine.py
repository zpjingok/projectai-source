"""ME public profile, zero-hypothesis decoupling, limit-lock evidence, and ATR_safe isolation.

Pure Python 3.9+ standard library only.
Strictly enforces:
- Frozen parameters: k=5, B=80, r>=2, narrow(0..2)>=0.90, net_disp<=4 tick, ME_bg>=0.60,
  median_local/median_bg<=0.50, ATR_safe floor F = max(2*tick, 0.25*ATR14_pre_lock).
- Exact integer comparisons (zero floating-point threshold jitter).
- 100% additive-mirror symmetry (with LIMIT_LOCK_UP <-> LIMIT_LOCK_DOWN swap) and tick-scale invariance.
- ME_pullback_quiet HARDCODED to "UNKNOWN_DEFERRED_TO_STEP_1B" on 100% of rows.
- ZERO definitions of wave/trend segmentation or Stage-2 candidate rules.
- Raw Cost/ATR14 ALWAYS uses raw ATR14; ATR60(t0) is NEVER replaced.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ATR_SAFE_FLOOR_A_TICKS,
    ATR_SAFE_FLOOR_B_DEN,
    ATR_SAFE_FLOOR_B_NUM,
    FEE_BUFFER_MULT,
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
    ME_PULLBACK_QUIET_DEFERRED_VALUE,
    PRICE_SCALE,
)
from .exact_math import ExactMathError, guard_single_contract_series


@dataclass
class MEAndATRSafeSeries:
    n: int
    # Raw OHLC / range / ATR metrics
    r_ticks: List[Optional[float]]
    tr_raw: List[Optional[float]]
    atr14_raw: List[Optional[float]]
    atr60_raw: List[Optional[float]]
    cost_1t_over_atr14_raw: List[Optional[float]]
    cost_2t_over_atr14_raw: List[Optional[float]]
    # Dual-scale ME raw metrics
    me_local: List[Optional[float]]
    me_bg: List[Optional[float]]
    me_local_over_bg: List[Optional[float]]
    median_range_local_ticks: List[Optional[float]]
    median_range_bg_ticks: List[Optional[float]]
    median_range_ratio: List[Optional[float]]
    bg_r0_ratio: List[Optional[float]]
    bg_r1_ratio: List[Optional[float]]
    bg_r2_ratio: List[Optional[float]]
    bg_r_ge2_ratio: List[Optional[float]]
    bg_r0_to_2_ratio: List[Optional[float]]
    bg_net_disp_ticks: List[Optional[float]]
    bg_net_disp_atr60: List[Optional[float]]
    bg_lock_suspect_ratio: List[Optional[float]]
    local_lock_suspect_ratio: List[Optional[float]]
    consec_flat_or_quiet_bars: List[int]
    # State evidence fields (Section 7.3)
    data_quality_status: List[str]           # VALID | DATA_MISSING | HALT | BAD_OHLC | PLACEHOLDER
    data_missing_flag: List[bool]
    halt_flag: List[bool]
    me_limit_lock_status: List[str]          # CONFIRMED | SUSPECTED | EXCLUDED | UNKNOWN
    me_limit_lock_direction: List[str]       # LIMIT_LOCK_UP | LIMIT_LOCK_DOWN | UNKNOWN
    me_limit_lock_evidence_avail_ts: List[Optional[int]]
    me_bg_dormant: List[str]                 # TRUE | FALSE | UNKNOWN
    me_bg_dormant_reason: List[str]
    me_local_quiet_in_active_bg: List[str]   # TRUE | FALSE | UNKNOWN
    me_local_quiet_reason: List[str]
    me_local_quiet_raw_numeric: List[Optional[bool]]
    me_pullback_quiet: List[str]             # ALWAYS "UNKNOWN_DEFERRED_TO_STEP_1B"
    conflict_code: List[str]
    # ATR_safe dual-denominator isolation (Section 8)
    atr14_pre_lock_ref: List[Optional[float]]
    atr14_safe_floor_f: List[Optional[float]]
    atr14_safe: List[Optional[float]]
    atr14_safe_floor_hit: List[bool]
    atr14_safe_status: List[str]
    atr14_safe_floor_hit_streak: List[int]


def _median_2x_sorted(sorted_vals: Sequence[int]) -> int:
    """Return 2 * statistical median as exact integer (odd: 2*v[m]; even: v[m-1] + v[m])."""
    m = len(sorted_vals)
    if m == 0:
        raise ValueError("EMPTY_MEDIAN")
    mid = m // 2
    if m % 2 == 1:
        return 2 * int(sorted_vals[mid])
    return int(sorted_vals[mid - 1]) + int(sorted_vals[mid])


def compute_me_and_atr_safe_series(
    *,
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    tick_int: int,
    fee_max_ticks: float,
    valid_ohlc: Sequence[bool],
    gap_break: Sequence[bool],
    close_ts: Sequence[int],
    contract_ids: Optional[Sequence[str]] = None,
    is_placeholder: Optional[Sequence[bool]] = None,
    external_halt_evidence: Optional[Sequence[Optional[Dict[str, Any]]]] = None,
    external_limit_evidence: Optional[Sequence[Optional[Dict[str, Any]]]] = None,
    fee_buffer_mult: float = FEE_BUFFER_MULT,
    price_scale: int = PRICE_SCALE,
) -> MEAndATRSafeSeries:
    """Compute causal dual-scale ME profile, 4-state evidence, and ATR14_safe dual-denominator isolation.

    All discrete decisions use exact integer arithmetic over o_int/h_int/l_int/c_int and tick_int.
    External halt/limit evidence is respected ONLY when evidence_available_at <= close_ts (no backfill!).
    """
    if contract_ids is not None:
        guard_single_contract_series(contract_ids)

    n = len(c_int)
    if not (len(o_int) == len(h_int) == len(l_int) == len(valid_ohlc) == len(gap_break) == len(close_ts) == n):
        raise ExactMathError("ME_INPUT_LEN_MISMATCH", f"n={n}")
    tk = int(tick_int)
    if tk <= 0:
        raise ExactMathError("NONPOSITIVE_TICK_INT", str(tk))

    inv_ps = 1.0 / float(price_scale)
    tick_price = float(tk) * inv_ps
    cost_1t_price = (float(fee_max_ticks) * float(fee_buffer_mult) + 1.0) * tick_price
    cost_2t_price = (float(fee_max_ticks) * float(fee_buffer_mult) + 2.0) * tick_price

    # Allocate output arrays
    r_ticks: List[Optional[float]] = [None] * n
    tr_raw: List[Optional[float]] = [None] * n
    atr14_raw: List[Optional[float]] = [None] * n
    atr60_raw: List[Optional[float]] = [None] * n
    cost1_atr14: List[Optional[float]] = [None] * n
    cost2_atr14: List[Optional[float]] = [None] * n

    me_local: List[Optional[float]] = [None] * n
    me_bg: List[Optional[float]] = [None] * n
    me_local_over_bg: List[Optional[float]] = [None] * n
    med_loc_t: List[Optional[float]] = [None] * n
    med_bg_t: List[Optional[float]] = [None] * n
    med_ratio: List[Optional[float]] = [None] * n
    bg_r0: List[Optional[float]] = [None] * n
    bg_r1: List[Optional[float]] = [None] * n
    bg_r2: List[Optional[float]] = [None] * n
    bg_rge2: List[Optional[float]] = [None] * n
    bg_r02: List[Optional[float]] = [None] * n
    bg_nd_t: List[Optional[float]] = [None] * n
    bg_nd_a60: List[Optional[float]] = [None] * n
    bg_lock_r: List[Optional[float]] = [None] * n
    loc_lock_r: List[Optional[float]] = [None] * n
    consec_flat: List[int] = [0] * n

    dq_status: List[str] = ["VALID"] * n
    dm_flag: List[bool] = [False] * n
    halt_flag: List[bool] = [False] * n
    lock_stat: List[str] = ["UNKNOWN"] * n
    lock_dir: List[str] = ["UNKNOWN"] * n
    lock_ev_ts: List[Optional[int]] = [None] * n
    bg_dorm: List[str] = ["UNKNOWN"] * n
    bg_dorm_rsn: List[str] = ["INSUFFICIENT_HISTORY"] * n
    loc_quiet: List[str] = ["UNKNOWN"] * n
    loc_quiet_rsn: List[str] = ["INSUFFICIENT_HISTORY"] * n
    loc_quiet_raw: List[Optional[bool]] = [None] * n
    pb_quiet: List[str] = [ME_PULLBACK_QUIET_DEFERRED_VALUE] * n
    cfl_code: List[str] = ["NONE"] * n

    pre_lock_ref: List[Optional[float]] = [None] * n
    floor_f_out: List[Optional[float]] = [None] * n
    atr14_safe_out: List[Optional[float]] = [None] * n
    floor_hit_out: List[bool] = [False] * n
    atr_safe_stat: List[str] = ["UNKNOWN_INSUFFICIENT_HISTORY"] * n
    floor_hit_streak_out: List[int] = [0] * n

    # Streaming state strictly reset on gap_break or invalid/placeholder/halt bar
    K = ME_LOCAL_K
    B = ME_BG_B
    KB = K + B  # 85

    run_o: List[int] = []
    run_h: List[int] = []
    run_l: List[int] = []
    run_c: List[int] = []
    run_rng: List[int] = []
    run_tr: List[int] = []
    run_lock_flag: List[int] = []  # 1 if CONFIRMED or SUSPECTED, else 0

    sum_tr14 = 0
    sum_tr60 = 0
    prev_sum_tr14: Optional[int] = None

    # Sliding window accumulators for local [t-4..t] and bg [t-84..t-5]
    loc_sorted: List[int] = []
    bg_sorted: List[int] = []
    loc_ge2 = 0
    loc_lock_cnt = 0
    bg_r0_cnt = 0
    bg_r1_cnt = 0
    bg_r2_cnt = 0
    bg_ge2_cnt = 0
    bg_02_cnt = 0
    bg_lock_cnt = 0

    # Lock & ATR_safe state
    prev_lock_active = False
    prev_lock_dir = "UNKNOWN"
    prev_lock_h = 0
    prev_lock_l = 0
    last_valid_pre_lock_sum_tr14: Optional[int] = None
    in_lock_streak = False
    frozen_floor_14x_int: Optional[int] = None  # exact 14 * F in price_scale units!
    cur_floor_hit_streak = 0
    cur_flat_streak = 0

    def _reset_streams() -> None:
        nonlocal sum_tr14, sum_tr60, prev_sum_tr14
        nonlocal loc_ge2, loc_lock_cnt, bg_r0_cnt, bg_r1_cnt, bg_r2_cnt, bg_ge2_cnt, bg_02_cnt, bg_lock_cnt
        nonlocal prev_lock_active, prev_lock_dir, prev_lock_h, prev_lock_l
        nonlocal last_valid_pre_lock_sum_tr14, in_lock_streak, frozen_floor_14x_int
        nonlocal cur_floor_hit_streak, cur_flat_streak
        run_o.clear()
        run_h.clear()
        run_l.clear()
        run_c.clear()
        run_rng.clear()
        run_tr.clear()
        run_lock_flag.clear()
        loc_sorted.clear()
        bg_sorted.clear()
        sum_tr14 = 0
        sum_tr60 = 0
        prev_sum_tr14 = None
        loc_ge2 = 0
        loc_lock_cnt = 0
        bg_r0_cnt = 0
        bg_r1_cnt = 0
        bg_r2_cnt = 0
        bg_ge2_cnt = 0
        bg_02_cnt = 0
        bg_lock_cnt = 0
        prev_lock_active = False
        prev_lock_dir = "UNKNOWN"
        prev_lock_h = 0
        prev_lock_l = 0
        last_valid_pre_lock_sum_tr14 = None
        in_lock_streak = False
        frozen_floor_14x_int = None
        cur_floor_hit_streak = 0
        cur_flat_streak = 0

    two_tk = 2 * tk
    one_tk = tk

    for i in range(n):
        ct_i = int(close_ts[i])

        # Level 1: Data validity & verifiable HALT check
        ext_h = external_halt_evidence[i] if external_halt_evidence is not None else None
        is_confirmed_halt = False
        if ext_h is not None:
            h_avail = int(ext_h.get("available_at", ct_i))
            if h_avail <= ct_i and bool(ext_h.get("is_halt", False)):
                is_confirmed_halt = True

        is_ph = bool(is_placeholder[i]) if is_placeholder is not None else False
        is_ok = bool(valid_ohlc[i]) and (not is_ph) and (not is_confirmed_halt)

        if bool(gap_break[i]) or not is_ok:
            _reset_streams()
            if not is_ok:
                if is_confirmed_halt:
                    dq_status[i] = "HALT"
                    halt_flag[i] = True
                elif is_ph:
                    dq_status[i] = "PLACEHOLDER"
                    dm_flag[i] = True
                else:
                    dq_status[i] = "BAD_OHLC"
                    dm_flag[i] = True
                lock_stat[i] = "UNKNOWN"
                lock_dir[i] = "UNKNOWN"
                bg_dorm[i] = "UNKNOWN"
                bg_dorm_rsn[i] = f"DATA_INVALID_{dq_status[i]}"
                loc_quiet[i] = "UNKNOWN"
                loc_quiet_rsn[i] = f"DATA_INVALID_{dq_status[i]}"
                cfl_code[i] = f"DATA_INVALID_{dq_status[i]}"
                atr_safe_stat[i] = f"UNKNOWN_DATA_INVALID_{dq_status[i]}"
                continue

        oi = int(o_int[i])
        hi = int(h_int[i])
        li = int(l_int[i])
        ci = int(c_int[i])
        rng_i = hi - li
        r_ticks[i] = float(rng_i) / float(tk)

        if rng_i == 0:
            cur_flat_streak += 1
        else:
            cur_flat_streak = 0
        consec_flat[i] = cur_flat_streak

        # Compute raw TR, ATR14, ATR60 (strictly preserving gap TR on flat bars!)
        cur_sum_tr14: Optional[int] = None
        cur_sum_tr60: Optional[int] = None
        if run_c:
            prev_c = run_c[-1]
            tr_i = max(rng_i, abs(hi - prev_c), abs(li - prev_c))
            tr_raw[i] = float(tr_i) * inv_ps
            run_tr.append(tr_i)
            sum_tr14 += tr_i
            if len(run_tr) > 14:
                sum_tr14 -= run_tr[-15]
            if len(run_tr) >= 14:
                cur_sum_tr14 = sum_tr14
                a14 = float(sum_tr14) * inv_ps / 14.0
                atr14_raw[i] = a14
                if sum_tr14 > 0:
                    cost1_atr14[i] = cost_1t_price / a14
                    cost2_atr14[i] = cost_2t_price / a14
            sum_tr60 += tr_i
            if len(run_tr) > 60:
                sum_tr60 -= run_tr[-61]
            if len(run_tr) >= 60:
                cur_sum_tr60 = sum_tr60
                atr60_raw[i] = float(sum_tr60) * inv_ps / 60.0

        # Level 2: Limit-lock evidence (external causal evidence first, else pure-OHLC SUSPECTED heuristic)
        l_stat = "EXCLUDED"
        l_dir = "UNKNOWN"
        l_av_ts: Optional[int] = ct_i
        ext_l = external_limit_evidence[i] if external_limit_evidence is not None else None
        used_ext_limit = False
        if ext_l is not None:
            ev_av = int(ext_l.get("available_at", ct_i))
            if ev_av <= ct_i:
                used_ext_limit = True
                l_stat = str(ext_l.get("status", "UNKNOWN"))
                l_dir = str(ext_l.get("direction", "UNKNOWN"))
                l_av_ts = ev_av

        if not used_ext_limit:
            # Pure-OHLC heuristic: max grade is SUSPECTED (NEVER CONFIRMED without exchange limit feed!)
            if rng_i > LOCK_RANGE_TICKS_MAX * tk:
                l_stat = "EXCLUDED"
                l_dir = "UNKNOWN"
            else:
                # 1) Continuation of active lock streak (exact mirror-symmetric band check)
                continued = False
                if prev_lock_active:
                    if prev_lock_dir == "LIMIT_LOCK_UP" and li >= prev_lock_h - LOCK_CONT_BAND_TICKS * tk:
                        l_stat = "SUSPECTED"
                        l_dir = "LIMIT_LOCK_UP"
                        continued = True
                    elif prev_lock_dir == "LIMIT_LOCK_DOWN" and hi <= prev_lock_l + LOCK_CONT_BAND_TICKS * tk:
                        l_stat = "SUSPECTED"
                        l_dir = "LIMIT_LOCK_DOWN"
                        continued = True
                if not continued and run_c:
                    # 2) Onset from large 1-bar gap/move or 3-bar directional surge into flat/edge-twitch extreme
                    d1 = ci - run_c[-1]
                    if prev_sum_tr14 is not None and prev_sum_tr14 > 0:
                        # Exact integer comparison: 14 * |d1| >= max(3 * sum_tr14, 14 * 10 * tk)
                        thr1_14x = max(LOCK_ONSET_1BAR_ATR14_MULT * prev_sum_tr14, 14 * LOCK_ONSET_1BAR_MIN_TICKS * tk)
                        if 14 * abs(d1) >= thr1_14x:
                            if d1 > 0 and (rng_i == 0 or ci == hi):
                                l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_UP"
                            elif d1 < 0 and (rng_i == 0 or ci == li):
                                l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_DOWN"
                        if l_stat != "SUSPECTED" and len(run_c) >= 3:
                            d3 = ci - run_c[-3]
                            thr3_14x = max(LOCK_ONSET_3BAR_ATR14_MULT * prev_sum_tr14, 14 * LOCK_ONSET_3BAR_MIN_TICKS * tk)
                            if 14 * abs(d3) >= thr3_14x:
                                if d3 > 0 and (rng_i == 0 or ci == hi):
                                    l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_UP"
                                elif d3 < 0 and (rng_i == 0 or ci == li):
                                    l_stat, l_dir = "SUSPECTED", "LIMIT_LOCK_DOWN"
                    else:
                        # Early bars before ATR14 ready: require flat bar + >=20 tick jump
                        if rng_i == 0 and abs(d1) >= LOCK_ONSET_NO_ATR_MIN_TICKS * tk:
                            l_stat = "SUSPECTED"
                            l_dir = "LIMIT_LOCK_UP" if d1 > 0 else "LIMIT_LOCK_DOWN"

        lock_stat[i] = l_stat
        lock_dir[i] = l_dir
        lock_ev_ts[i] = l_av_ts
        is_lock_now = l_stat in ("CONFIRMED", "SUSPECTED")

        # Update ATR14_safe dual-denominator isolation (Section 8)
        if is_lock_now:
            if not in_lock_streak:
                in_lock_streak = True
                if last_valid_pre_lock_sum_tr14 is not None and last_valid_pre_lock_sum_tr14 > 0:
                    # 14 * F = max(14 * 2 * tick_int, 0.25 * last_valid_pre_lock_sum_tr14)
                    # Keep 4 * 14 * F = 56 * F exact integer!
                    # Let's compute 56 * F = max(56 * a * tick_int, b_num * last_valid_pre_lock_sum_tr14 * (4 // b_den))
                    frozen_floor_14x_int = max(
                        ATR_SAFE_FLOOR_A_TICKS * 14 * ATR_SAFE_FLOOR_B_DEN * tk,
                        ATR_SAFE_FLOOR_B_NUM * last_valid_pre_lock_sum_tr14,
                    )  # this is 56 * F in price_scale units (exact integer!)
                else:
                    frozen_floor_14x_int = None

            if last_valid_pre_lock_sum_tr14 is not None:
                pre_lock_ref[i] = float(last_valid_pre_lock_sum_tr14) * inv_ps / 14.0
            if frozen_floor_14x_int is not None:
                f_val = float(frozen_floor_14x_int) * inv_ps / float(14 * ATR_SAFE_FLOOR_B_DEN)
                floor_f_out[i] = f_val
                if cur_sum_tr14 is not None:
                    # Compare 4 * cur_sum_tr14 vs frozen_floor_14x_int (exact integer!)
                    cur_56x = ATR_SAFE_FLOOR_B_DEN * cur_sum_tr14
                    if cur_56x < frozen_floor_14x_int:
                        atr14_safe_out[i] = f_val
                        floor_hit_out[i] = True
                        cur_floor_hit_streak += 1
                        floor_hit_streak_out[i] = cur_floor_hit_streak
                        atr_safe_stat[i] = "FLOOR_ACTIVE_HIT"
                    else:
                        atr14_safe_out[i] = float(cur_sum_tr14) * inv_ps / 14.0
                        floor_hit_out[i] = False
                        cur_floor_hit_streak = 0
                        floor_hit_streak_out[i] = 0
                        atr_safe_stat[i] = "LOCK_STREAK_RAW_ABOVE_FLOOR"
                else:
                    atr14_safe_out[i] = None
                    cur_floor_hit_streak = 0
                    atr_safe_stat[i] = "UNKNOWN_MISSING_RAW_ATR14"
            else:
                atr14_safe_out[i] = None
                cur_floor_hit_streak = 0
                atr_safe_stat[i] = "UNKNOWN_MISSING_PRE_LOCK_ATR14"
        else:
            was_locked = in_lock_streak
            in_lock_streak = False
            frozen_floor_14x_int = None
            cur_floor_hit_streak = 0
            floor_hit_streak_out[i] = 0
            if cur_sum_tr14 is not None:
                a14_val = float(cur_sum_tr14) * inv_ps / 14.0
                atr14_safe_out[i] = a14_val
                atr_safe_stat[i] = "RAW_RESTORED_UNLOCKED" if was_locked else "RAW_NORMAL"
                if cur_sum_tr14 > 0:
                    last_valid_pre_lock_sum_tr14 = cur_sum_tr14
            else:
                atr14_safe_out[i] = None
                atr_safe_stat[i] = "UNKNOWN_INSUFFICIENT_HISTORY"

        prev_lock_active = is_lock_now
        prev_lock_dir = l_dir if is_lock_now else "UNKNOWN"
        prev_lock_h = hi
        prev_lock_l = li
        prev_sum_tr14 = cur_sum_tr14

        # Append current bar to continuous run & update disjoint local [t-4..t] and bg [t-84..t-5] windows
        run_o.append(oi)
        run_h.append(hi)
        run_l.append(li)
        run_c.append(ci)
        run_rng.append(rng_i)
        lf = 1 if is_lock_now else 0
        run_lock_flag.append(lf)
        st = len(run_rng)

        # Insert into local window
        bisect.insort(loc_sorted, rng_i)
        if rng_i >= ME_ACTIVE_TICK_MIN * tk:
            loc_ge2 += 1
        loc_lock_cnt += lf

        # If local exceeded K, shift oldest local element into background window
        if st > K:
            moved_rng = run_rng[st - 1 - K]
            moved_lf = run_lock_flag[st - 1 - K]
            pos = bisect.bisect_left(loc_sorted, moved_rng)
            loc_sorted.pop(pos)
            if moved_rng >= ME_ACTIVE_TICK_MIN * tk:
                loc_ge2 -= 1
            loc_lock_cnt -= moved_lf

            # Add moved element to bg window
            bisect.insort(bg_sorted, moved_rng)
            if moved_rng == 0:
                bg_r0_cnt += 1
            elif moved_rng <= one_tk:
                bg_r1_cnt += 1
            elif moved_rng <= two_tk:
                bg_r2_cnt += 1
            if moved_rng >= ME_ACTIVE_TICK_MIN * tk:
                bg_ge2_cnt += 1
            if moved_rng <= ME_DORMANT_NARROW_TICK_MAX * tk:
                bg_02_cnt += 1
            bg_lock_cnt += moved_lf

        # If bg exceeded B, evict oldest bg element
        if st > KB:
            ev_rng = run_rng[st - 1 - KB]
            ev_lf = run_lock_flag[st - 1 - KB]
            pos = bisect.bisect_left(bg_sorted, ev_rng)
            bg_sorted.pop(pos)
            if ev_rng == 0:
                bg_r0_cnt -= 1
            elif ev_rng <= one_tk:
                bg_r1_cnt -= 1
            elif ev_rng <= two_tk:
                bg_r2_cnt -= 1
            if ev_rng >= ME_ACTIVE_TICK_MIN * tk:
                bg_ge2_cnt -= 1
            if ev_rng <= ME_DORMANT_NARROW_TICK_MAX * tk:
                bg_02_cnt -= 1
            bg_lock_cnt -= ev_lf

        # Local window outputs (ready when st >= K)
        two_med_loc: Optional[int] = None
        if st >= K:
            me_local[i] = float(loc_ge2) / float(K)
            two_med_loc = _median_2x_sorted(loc_sorted)
            med_loc_t[i] = float(two_med_loc) / (2.0 * float(tk))
            loc_lock_r[i] = float(loc_lock_cnt) / float(K)

        # Background window outputs & Level 3/4 decisions (ready when st >= KB = 85)
        if st >= KB:
            me_bg_val = float(bg_ge2_cnt) / float(B)
            me_bg[i] = me_bg_val
            if bg_ge2_cnt > 0:
                me_local_over_bg[i] = (float(loc_ge2) / float(K)) / me_bg_val
            two_med_bg = _median_2x_sorted(bg_sorted)
            med_bg_t[i] = float(two_med_bg) / (2.0 * float(tk))
            if two_med_bg > 0 and two_med_loc is not None:
                med_ratio[i] = float(two_med_loc) / float(two_med_bg)

            bg_r0[i] = float(bg_r0_cnt) / float(B)
            bg_r1[i] = float(bg_r1_cnt) / float(B)
            bg_r2[i] = float(bg_r2_cnt) / float(B)
            bg_rge2[i] = me_bg_val
            bg_r02[i] = float(bg_02_cnt) / float(B)
            bg_lock_r[i] = float(bg_lock_cnt) / float(B)

            # Background net displacement over [t-84, t-5]: abs(C[t-5] - O[t-84]) (exact integer, 100% mirror invariant)
            bg_start_pos = st - KB
            bg_end_pos = st - 1 - K
            net_disp_int = abs(run_c[bg_end_pos] - run_o[bg_start_pos])
            bg_nd_t[i] = float(net_disp_int) / float(tk)
            if cur_sum_tr60 is not None and cur_sum_tr60 > 0:
                bg_nd_a60[i] = (float(net_disp_int) * 60.0) / float(cur_sum_tr60)

            # Raw numerical dormant condition: narrow(0..2) >= 0.90 AND net_disp <= 4 ticks
            raw_dormant = (
                (bg_02_cnt * ME_DORMANT_NARROW_RATIO_MIN_DEN >= B * ME_DORMANT_NARROW_RATIO_MIN_NUM)
                and (net_disp_int <= ME_DORMANT_NET_DISP_TICKS_MAX * tk)
            )

            # Raw numerical local-quiet-in-active-bg condition: ME_bg >= 0.60 AND med_local / med_bg <= 0.50
            if two_med_bg > 0 and two_med_loc is not None:
                raw_local_quiet: Optional[bool] = (
                    (bg_ge2_cnt * ME_ACTIVE_BG_RATIO_MIN_DEN >= B * ME_ACTIVE_BG_RATIO_MIN_NUM)
                    and (two_med_loc * ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN <= two_med_bg * ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM)
                )
            else:
                raw_local_quiet = None
            loc_quiet_raw[i] = raw_local_quiet

            # Level 3: ME_bg_dormant (limit-lock conflict must be excluded!)
            if is_lock_now:
                bg_dorm[i] = "UNKNOWN"
                bg_dorm_rsn[i] = "CONFLICT_LIMIT_LOCK_CURRENT"
            elif bg_lock_cnt > 0:
                bg_dorm[i] = "UNKNOWN"
                bg_dorm_rsn[i] = "CONFLICT_LIMIT_LOCK_IN_BG"
            else:
                bg_dorm[i] = "TRUE" if raw_dormant else "FALSE"
                bg_dorm_rsn[i] = "OK_DORMANT" if raw_dormant else "OK_NOT_DORMANT"

            # Level 4: me_local_quiet_in_active_bg (data valid, denom > 0, limit-lock conflict excluded)
            if is_lock_now:
                loc_quiet[i] = "UNKNOWN"
                loc_quiet_rsn[i] = "CONFLICT_LIMIT_LOCK_CURRENT"
            elif loc_lock_cnt > 0:
                loc_quiet[i] = "UNKNOWN"
                loc_quiet_rsn[i] = "CONFLICT_LIMIT_LOCK_IN_LOCAL"
            elif bg_lock_cnt > 0:
                loc_quiet[i] = "UNKNOWN"
                loc_quiet_rsn[i] = "CONFLICT_LIMIT_LOCK_IN_BG"
            elif two_med_bg == 0:
                loc_quiet[i] = "UNKNOWN"
                loc_quiet_rsn[i] = "UNKNOWN_ZERO_BG_MEDIAN"
            else:
                loc_quiet[i] = "TRUE" if raw_local_quiet else "FALSE"
                loc_quiet_rsn[i] = "OK_LOCAL_QUIET" if raw_local_quiet else "OK_NOT_LOCAL_QUIET"

            # Explicit conflict accounting code
            if is_lock_now:
                cfl_code[i] = "LIMIT_LOCK_CURRENT_SUPERSEDES_ME"
            elif loc_lock_cnt > 0 or bg_lock_cnt > 0:
                cfl_code[i] = "LIMIT_LOCK_IN_WINDOW_CONFLICT"
            elif bg_dorm[i] == "TRUE" and loc_quiet[i] == "TRUE":
                cfl_code[i] = "OVERLAP_BG_DORMANT_AND_LOCAL_QUIET"
            elif two_med_bg == 0:
                cfl_code[i] = "ZERO_BG_MEDIAN_DENOM"
            else:
                cfl_code[i] = "NONE"
        else:
            bg_dorm[i] = "UNKNOWN"
            bg_dorm_rsn[i] = "INSUFFICIENT_HISTORY_BG"
            loc_quiet[i] = "UNKNOWN"
            loc_quiet_rsn[i] = "INSUFFICIENT_HISTORY_BG"
            cfl_code[i] = "LIMIT_LOCK_CURRENT_SUPERSEDES_ME" if is_lock_now else "INSUFFICIENT_HISTORY_BG"

    return MEAndATRSafeSeries(
        n=n,
        r_ticks=r_ticks,
        tr_raw=tr_raw,
        atr14_raw=atr14_raw,
        atr60_raw=atr60_raw,
        cost_1t_over_atr14_raw=cost1_atr14,
        cost_2t_over_atr14_raw=cost2_atr14,
        me_local=me_local,
        me_bg=me_bg,
        me_local_over_bg=me_local_over_bg,
        median_range_local_ticks=med_loc_t,
        median_range_bg_ticks=med_bg_t,
        median_range_ratio=med_ratio,
        bg_r0_ratio=bg_r0,
        bg_r1_ratio=bg_r1,
        bg_r2_ratio=bg_r2,
        bg_r_ge2_ratio=bg_rge2,
        bg_r0_to_2_ratio=bg_r02,
        bg_net_disp_ticks=bg_nd_t,
        bg_net_disp_atr60=bg_nd_a60,
        bg_lock_suspect_ratio=bg_lock_r,
        local_lock_suspect_ratio=loc_lock_r,
        consec_flat_or_quiet_bars=consec_flat,
        data_quality_status=dq_status,
        data_missing_flag=dm_flag,
        halt_flag=halt_flag,
        me_limit_lock_status=lock_stat,
        me_limit_lock_direction=lock_dir,
        me_limit_lock_evidence_avail_ts=lock_ev_ts,
        me_bg_dormant=bg_dorm,
        me_bg_dormant_reason=bg_dorm_rsn,
        me_local_quiet_in_active_bg=loc_quiet,
        me_local_quiet_reason=loc_quiet_rsn,
        me_local_quiet_raw_numeric=loc_quiet_raw,
        me_pullback_quiet=pb_quiet,
        conflict_code=cfl_code,
        atr14_pre_lock_ref=pre_lock_ref,
        atr14_safe_floor_f=floor_f_out,
        atr14_safe=atr14_safe_out,
        atr14_safe_floor_hit=floor_hit_out,
        atr14_safe_status=atr_safe_stat,
        atr14_safe_floor_hit_streak=floor_hit_streak_out,
    )


def evaluate_locked_execution_boundary_synthetic(
    *,
    order_direction: str,     # "BUY" | "SELL"
    order_role: str,          # "ENTRY" | "PROTECTIVE_EXIT"
    lock_status: str,         # "CONFIRMED" | "SUSPECTED" | "EXCLUDED" | "UNKNOWN"
    lock_direction: str,      # "LIMIT_LOCK_UP" | "LIMIT_LOCK_DOWN" | "UNKNOWN"
    at_horizon_cutoff: bool = False,
) -> Dict[str, Any]:
    """Synthetic interface contract for one-way limit-lock fill & cutoff boundary (D1.3 §10.2 & §8).

    NEVER used to replay real future prices in D13-G0-BASE30-01; synthetic fixture interface check only.
    """
    od = str(order_direction).upper()
    role = str(order_role).upper()
    ls = str(lock_status).upper()
    ld = str(lock_direction).upper()
    if od not in ("BUY", "SELL") or role not in ("ENTRY", "PROTECTIVE_EXIT"):
        raise ValueError(f"INVALID_ORDER_SPEC: {od}/{role}")

    locked_dir = (
        (ld == "LIMIT_LOCK_UP" and od == "BUY")
        or (ld == "LIMIT_LOCK_DOWN" and od == "SELL")
    )
    if ls in ("CONFIRMED", "SUSPECTED") and locked_dir:
        if at_horizon_cutoff and role == "PROTECTIVE_EXIT":
            return {
                "can_assume_fill": False,
                "execution_state": "OPEN_UNRESOLVED_AT_CUTOFF",
                "forbid_0r_or_synthetic_escape": True,
                "reason": f"{ls}_{ld}_BLOCKS_{od}_{role}_AT_CUTOFF",
            }
        return {
            "can_assume_fill": False,
            "execution_state": "DEFER_HOLD_POSITION_UNTIL_UNLOCK" if role == "PROTECTIVE_EXIT" else "BLOCKED_ONE_WAY_LOCK_NO_FILL",
            "forbid_0r_or_synthetic_escape": True,
            "reason": f"{ls}_{ld}_BLOCKS_{od}_{role}",
        }
    if ls in ("CONFIRMED", "SUSPECTED") and not locked_dir:
        return {
            "can_assume_fill": False,
            "execution_state": "OPPOSITE_SIDE_REQUIRES_FILL_EVIDENCE",
            "forbid_0r_or_synthetic_escape": True,
            "reason": f"{ls}_{ld}_OPPOSITE_{od}_NEEDS_EVIDENCE",
        }
    return {
        "can_assume_fill": True,
        "execution_state": "ELIGIBLE_NORMAL_SIM_FILL",
        "forbid_0r_or_synthetic_escape": False,
        "reason": f"{ls}_NORMAL",
    }
