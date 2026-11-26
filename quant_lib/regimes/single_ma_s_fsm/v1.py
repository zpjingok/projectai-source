"""Atomic Single-MA S-Curve State Machine (`v1`, D-59 / D-75 / D-76 / D-77).

Exact Mathematical Formulation (pure continuous OHLC, arbitrary integer period `p >= 3`,
strictly causal, zero PnL/stop-loss coupling, zero calendar parameters):
  Reuses shared kinematics from `quant_lib.regimes.ma_primitives`:
    - `u(t) = sgn * v_p(t)`: raw 1-bar ATR14-normalized SMA_p velocity
    - `u_tilde(t) = sgn * v_tilde_p(t) = sqrt(p) * u(t)`: unattenuated random-walk scale velocity
    - `u_bar(t) = sgn * v_bar_p(t)`: smoothed `u_tilde` over `k_sm = max(1, floor(0.10 * p))` bars
      (equals `u_tilde` for `p < 20`; suppresses 5~7x apex zero-crossing jitter on slow MAs)
    - `alpha(t) = sgn * a_tilde_p(t)`: scale-invariant chord curvature over `h_p = max(2, floor(0.25 * p))`
    - `s_ma(t) = sgn * ma_rel_p(t)`, `s_c(t) = sgn * c_rel(t)` (`p0 = C[0]` origin shift)
    - Directional `line_opp / opp_bars` from `line.py`; `arc_same / arc_opp / rev_arc` from `arc.py`.

  Scale-linear bounds:
    - `d_min = max(2, floor(0.45 * p))`, `d_max = max(6, ceil(1.55 * p))`
    - `r_max = max(3, round(0.50 * p))`, `max_up = max(5, ceil(1.50 * p))`
    - `tot_min = max(5, floor(1.05 * p))`, `tot_max = max(12, ceil(2.95 * p))`
    - `opp_reset_bars = max(3, round(0.45 * p))`, `thr_ub0 = 0.05`

  6 Causal States (`S_FSM_STATES`, int8 `0..5`):
    - `0: S0_IDLE`          : Unarmed / reset / aborted to opposite trend or V-reversal (`arc.py`).
    - `1: S1_LINE_IMPULSE`  : Stage-1 straight impulse (`u_bar > 0.05`); arms when `ut_max >= 0.85`.
    - `2: S2_DECEL_ARC1`    : Decelerating first arc (`A_opp`, pullback valley). Tracks `rho_v = ub_min / ub_max`
                              and `ma_ret = (ma_pk - ma_dip) / ma_gain`. Aborts if `rho_v < -0.65` or
                              `(ma_gain > 0.15*atr and ma_ret >= 0.35)` or duration bounds exceeded.
    - `3: S3_PRE_TURN_ARC2` : Second arc (`A_same`) bending toward trend (`re_bars >= 1`, `dn_bars >= max(1, d_min-1)`,
                              `rho_v <= 0.22`, and `arc_same or u_bar > ub_min + 0.03`), awaiting final confirmation.
    - `4: S4_TURN_CONFIRM`  : Single-bar S-curve inflection trigger when:
                                `1 <= re_bars <= r_max`, `d_min <= dn_bars <= d_max`, `tot_min <= tot_bars <= tot_max`,
                                `rho_v in [-0.65, +0.22]`, `ma_gain > 0.15 * atr`, `ma_ret < 0.35`,
                                `u > 0.005`, `u_bar > 0.02`, `(u_bar - ub_min) >= 0.14`,
                                `(u_bar[i] > u_bar[i-1] or arc_same or alpha >= 0.0)`,
                                and anti-window-drop-echo guard `not (s_c[i] < s_ma[i] and s_c[i] <= s_c[i_min])`.
                              Outputs `subtype` (`1=SHALLOW_S` iff `rho_v > -0.12 and ma_ret <= 0.04` else `2=DEEP_S`)
                              and `wave_num >= 1` (`wave_num=1` first S-wave after macro reset vs `wave_num>=2` late chain).
    - `5: S5_POST_S_LINE`   : Post-S directional straight cruise following `S4`; preserves its impulse registers
                              `(s5_t0, s5_imax, s5_utmax, s5_ubmax, s5_mapk)` to cleanly chain into `S2 (wave_num+1)`
                              when the next deceleration arc begins.

Plain-Chinese meaning & failure boundary:
  - 在看什么：把单根均线“前置直线 -> 第一段减速反弧 -> 第二段初弯预备 -> 拐头确认 -> 后续直线”画成一条连续可追溯的 6 态因果状态机，并区分“第 1 波健康 S”与“第 2+ 波末端接力 S”。
  - 怎么算：全尺度共享 `line.py`、`arc.py` 与 `single_ma_scurve` 4 把定量锁（蓄力 `ut_max>=0.85`、速度谷 `rho_v` 与位移回吐 `<35%` 防反转、斜率+退窗守卫、时长窗），无任何日历时间与止损耦合。
  - 什么时候会错：单均线本身不知大线压制/背离，高 `wave_num >= 2` 且 `ma_ret` 偏深（如 `S-0744 bar 9769` `wave=2, ma_ret=28.5%`）在末尾容易追高，下游需搭配 `max_wave` 或上游慢线 `ARC_TO_LINE` 鲜度过滤。
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line

VERSION = "1.0.0-s-fsm"

STATE_IDLE = 0
STATE_S1_LINE_IMPULSE = 1
STATE_S2_DECEL_ARC1 = 2
STATE_S3_PRE_TURN_ARC2 = 3
STATE_S4_TURN_CONFIRM = 4
STATE_S5_POST_S_LINE = 5

S_FSM_STATES: Tuple[str, ...] = (
    "S0_IDLE",
    "S1_LINE_IMPULSE",
    "S2_DECEL_ARC1",
    "S3_PRE_TURN_ARC2",
    "S4_TURN_CONFIRM",
    "S5_POST_S_LINE",
)

STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(S_FSM_STATES)}

SUBTYPE_NONE = 0
SUBTYPE_SHALLOW_S = 1
SUBTYPE_DEEP_S = 2
SUBTYPE_NAMES: Dict[int, str] = {
    SUBTYPE_NONE: "NONE",
    SUBTYPE_SHALLOW_S: "SHALLOW_S",
    SUBTYPE_DEEP_S: "DEEP_S",
}


def _run_directional_s_fsm(ctx: Dict[str, Any], p: int, sgn: int) -> Dict[str, np.ndarray]:
    """Single-pass O(N) causal S-curve state machine for one polarity (`sgn=+1` or `-1`)."""
    n = int(ctx["n"])
    p_int = int(p)
    kin = ensure_period(ctx, p_int)
    l_res = scan_ma_line(ctx, p_int)
    a_res = scan_ma_arc(ctx, p_int)

    atr: np.ndarray = ctx["atr"]
    u = float(sgn) * kin["v"]
    u_tilde = float(sgn) * kin["v_tilde"]
    u_bar = float(sgn) * kin["v_bar"]
    alpha = float(sgn) * kin["a_tilde"]
    s_ma = float(sgn) * kin["ma_rel"]
    s_c = float(sgn) * ctx["c_rel"]
    k_sm = int(kin["k_sm"])

    opp_bars = l_res["dn_bars"] if sgn == 1 else l_res["up_bars"]
    arc_same = a_res["arc_up"] if sgn == 1 else a_res["arc_dn"]
    arc_opp = a_res["arc_dn"] if sgn == 1 else a_res["arc_up"]

    pf = float(p_int)
    d_min = max(2, int(math.floor(0.45 * pf)))
    d_max = max(6, int(math.ceil(1.55 * pf)))
    r_max = max(3, int(round(0.50 * pf)))
    tot_min = max(5, int(math.floor(1.05 * pf)))
    tot_max = max(12, int(math.ceil(2.95 * pf)))
    max_up = max(5, int(math.ceil(1.50 * pf)))
    opp_reset_bars = max(3, int(round(0.45 * pf)))
    thr_ub0 = 0.05
    min_hist_idx = p_int + k_sm

    state = np.zeros(n, dtype=np.int8)
    subtype = np.zeros(n, dtype=np.int8)
    wave_num = np.zeros(n, dtype=np.int16)
    rho_arr = np.full(n, np.nan, dtype=np.float64)
    ret_arr = np.full(n, np.nan, dtype=np.float64)
    imax_arr = np.full(n, -1, dtype=np.int32)
    imin_arr = np.full(n, -1, dtype=np.int32)
    t0_arr = np.full(n, -1, dtype=np.int32)

    cur_st = STATE_IDLE
    cur_waves = 0

    i_t0 = -1
    i_max = -1
    i_min = -1
    ut_max = -1e18
    ub_max = -1e18
    ub_min = 1e18
    ma_t0 = 0.0
    ma_pk = -1e18
    ma_dip = 1e18
    cur_sub = SUBTYPE_NONE

    s5_t0 = -1
    s5_imax = -1
    s5_utmax = -1e18
    s5_ubmax = -1e18
    s5_mapk = -1e18

    def _reset_active() -> None:
        nonlocal cur_st, i_t0, i_max, i_min, ut_max, ub_max, ub_min, ma_t0, ma_pk, ma_dip, cur_sub
        cur_st = STATE_IDLE
        i_t0 = -1
        i_max = -1
        i_min = -1
        ut_max = -1e18
        ub_max = -1e18
        ub_min = 1e18
        ma_t0 = 0.0
        ma_pk = -1e18
        ma_dip = 1e18
        cur_sub = SUBTYPE_NONE

    start_i = p_int + k_sm + 2
    for i in range(start_i, n):
        ui = float(u[i])
        uti = float(u_tilde[i])
        ubi = float(u_bar[i])
        ai = float(atr[i])
        mai = float(s_ma[i])
        ci = float(s_c[i])
        ali = float(alpha[i]) if np.isfinite(alpha[i]) else 0.0

        if not (
            np.isfinite(ui)
            and np.isfinite(uti)
            and np.isfinite(ubi)
            and np.isfinite(ai)
            and ai > 0.0
            and np.isfinite(mai)
        ):
            _reset_active()
            cur_waves = 0
            continue

        # Reset macro wave counter only on sustained opposite directional cruise
        if int(opp_bars[i]) >= opp_reset_bars:
            cur_waves = 0

        if cur_st == STATE_S5_POST_S_LINE:
            if uti >= s5_utmax:
                s5_utmax = uti
            if ubi >= s5_ubmax:
                s5_ubmax = ubi
                s5_imax = i
            if mai >= s5_mapk:
                s5_mapk = mai

            ub_prev = float(u_bar[i - 1])
            dec_from_s5 = (
                (i > s5_imax)
                and (ubi < ub_prev)
                and ((bool(arc_opp[i]) and ubi < 0.65 * s5_ubmax) or ubi <= thr_ub0)
            )
            if (not dec_from_s5) and ubi > thr_ub0 and int(opp_bars[i]) < opp_reset_bars:
                state[i] = STATE_S5_POST_S_LINE
                subtype[i] = cur_sub
                wave_num[i] = cur_waves
                imax_arr[i] = s5_imax
                t0_arr[i] = s5_t0
                continue

            if s5_utmax >= 0.85 and s5_ubmax > 0.0 and s5_imax >= 0 and ubi >= -0.65 * s5_ubmax:
                i_t0 = max(min_hist_idx, s5_t0, s5_imax - max_up)
                while (
                    i_t0 > min_hist_idx
                    and (s5_imax - i_t0) < max_up
                    and np.isfinite(u_bar[i_t0 - 1])
                    and float(u_bar[i_t0 - 1]) > thr_ub0
                ):
                    i_t0 -= 1
                ma_t0 = float(s_ma[i_t0])
                i_max = s5_imax
                ut_max = s5_utmax
                ub_max = s5_ubmax
                ma_pk = max(s5_mapk, mai)
                i_min = i
                ub_min = ubi
                ma_dip = mai
                cur_st = STATE_S2_DECEL_ARC1
            else:
                _reset_active()

        elif cur_st == STATE_S4_TURN_CONFIRM:
            if ubi > thr_ub0 and int(opp_bars[i]) < opp_reset_bars:
                cur_st = STATE_S5_POST_S_LINE
                s5_t0 = i - 1
                s5_imax = i if ubi >= float(u_bar[i - 1]) else (i - 1)
                s5_utmax = max(uti, float(u_tilde[i - 1]))
                s5_ubmax = max(ubi, float(u_bar[i - 1]))
                s5_mapk = max(mai, float(s_ma[i - 1]))
                state[i] = STATE_S5_POST_S_LINE
                subtype[i] = cur_sub
                wave_num[i] = cur_waves
                imax_arr[i] = s5_imax
                t0_arr[i] = s5_t0
                continue
            _reset_active()

        if cur_st == STATE_IDLE:
            if ubi <= thr_ub0:
                continue
            cur_st = STATE_S1_LINE_IMPULSE
            i_t0 = i
            while (
                i_t0 > min_hist_idx
                and (i - i_t0) < max_up
                and np.isfinite(u_bar[i_t0 - 1])
                and float(u_bar[i_t0 - 1]) > thr_ub0
            ):
                i_t0 -= 1
            ma_t0 = float(s_ma[i_t0])
            seg_ub = u_bar[i_t0 : i + 1]
            seg_ut = u_tilde[i_t0 : i + 1]
            i_max = i_t0 + int(np.nanargmax(seg_ub))
            ub_max = float(u_bar[i_max])
            ut_max = float(np.nanmax(seg_ut))
            i_mapk = i_t0 + int(np.nanargmax(s_ma[i_t0 : i + 1]))
            ma_pk = float(s_ma[i_mapk])

            if (
                i > i_max
                and ut_max >= 0.85
                and ((bool(arc_opp[i]) and ubi < 0.65 * ub_max) or ubi < 0.55 * ub_max)
            ):
                cur_st = STATE_S2_DECEL_ARC1
                seg_after = u_bar[i_max + 1 : i + 1]
                i_min = i_max + 1 + int(np.nanargmin(seg_after))
                ub_min = float(u_bar[i_min])
                ma_dip = float(np.nanmin(s_ma[i_mapk : i + 1]))
            else:
                state[i] = STATE_S1_LINE_IMPULSE
                wave_num[i] = cur_waves
                t0_arr[i] = i_t0
                imax_arr[i] = i_max
                continue

        elif cur_st == STATE_S1_LINE_IMPULSE:
            if ubi <= -0.15 and ut_max < 0.85:
                _reset_active()
                continue
            if uti >= ut_max:
                ut_max = uti
            if ubi >= ub_max:
                ub_max = ubi
                i_max = i
                if (i_max - i_t0) > max_up:
                    i_t0 = i_max - max_up
                    ma_t0 = float(s_ma[i_t0])
            if mai >= ma_pk:
                ma_pk = mai

            ub_prev = float(u_bar[i - 1])
            if (
                i > i_max
                and ut_max >= 0.85
                and ubi < ub_prev
                and ((bool(arc_opp[i]) and ubi < 0.65 * ub_max) or ubi < 0.55 * ub_max)
            ):
                cur_st = STATE_S2_DECEL_ARC1
                seg_after = u_bar[i_max + 1 : i + 1]
                i_min = i_max + 1 + int(np.nanargmin(seg_after))
                ub_min = float(u_bar[i_min])
                i_mapk = i_t0 + int(np.nanargmax(s_ma[i_t0 : i + 1]))
                ma_pk = float(s_ma[i_mapk])
                ma_dip = float(np.nanmin(s_ma[i_mapk : i + 1]))
            else:
                if (i - i_max) > d_max and ut_max < 0.85:
                    _reset_active()
                else:
                    state[i] = STATE_S1_LINE_IMPULSE
                    wave_num[i] = cur_waves
                    t0_arr[i] = i_t0
                    imax_arr[i] = i_max
                continue

        # Active valley / second-arc turn evaluation (S2_DECEL_ARC1 or S3_PRE_TURN_ARC2)
        if cur_st in (STATE_S2_DECEL_ARC1, STATE_S3_PRE_TURN_ARC2):
            if uti >= ut_max and ubi >= ub_max:
                ut_max = uti
                ub_max = ubi
                i_max = i
                if (i_max - i_t0) > max_up:
                    i_t0 = i_max - max_up
                    ma_t0 = float(s_ma[i_t0])
                ma_pk = max(ma_pk, mai)
                cur_st = STATE_S1_LINE_IMPULSE
                state[i] = STATE_S1_LINE_IMPULSE
                wave_num[i] = cur_waves
                t0_arr[i] = i_t0
                imax_arr[i] = i_max
                continue

            if uti > ut_max:
                ut_max = uti

            # Monotonic MA-peak guard: reset dip baseline while MA itself still pushes to a new peak
            if mai >= ma_pk:
                ma_pk = mai
                ma_dip = mai
            elif mai < ma_dip:
                ma_dip = mai

            if ubi <= ub_min:
                ub_min = ubi
                i_min = i

            rho_v = ub_min / max(ub_max, 1e-12)
            ma_gain = ma_pk - ma_t0
            ma_ret = max(0.0, (ma_pk - ma_dip) / max(ma_gain, 1e-12))
            dn_bars = i_min - i_max
            re_bars = i - i_min
            tot_bars = i - i_t0

            if (
                rho_v < -0.65
                or (ma_gain > 0.15 * ai and ma_ret >= 0.35)
                or dn_bars > d_max
                or tot_bars > tot_max
                or re_bars > r_max
            ):
                if rho_v < -0.65 or (ma_gain > 0.15 * ai and ma_ret >= 0.35):
                    cur_waves = 0
                _reset_active()
                continue

            rho_arr[i] = rho_v
            ret_arr[i] = ma_ret
            cand_sub = SUBTYPE_SHALLOW_S if (rho_v > -0.12 and ma_ret <= 0.04) else SUBTYPE_DEEP_S
            t0_arr[i] = i_t0
            imax_arr[i] = i_max
            imin_arr[i] = i_min

            echo_bad = (ci < mai) and (ci <= float(s_c[i_min]))
            bending_same = (ubi > float(u_bar[i - 1])) or bool(arc_same[i]) or (ali >= 0.0)
            if (
                1 <= re_bars <= r_max
                and d_min <= dn_bars <= d_max
                and tot_min <= tot_bars <= tot_max
                and rho_v <= 0.22
                and ma_gain > 0.15 * ai
                and ma_ret < 0.35
                and ui > 0.005
                and ubi > 0.02
                and (ubi - ub_min) >= 0.14
                and bending_same
                and (not echo_bad)
            ):
                cur_st = STATE_S4_TURN_CONFIRM
                cur_sub = cand_sub
                cur_waves += 1
                state[i] = STATE_S4_TURN_CONFIRM
                subtype[i] = cur_sub
                wave_num[i] = cur_waves
                continue

            if (
                re_bars >= 1
                and dn_bars >= max(1, d_min - 1)
                and rho_v <= 0.22
                and (bool(arc_same[i]) or ubi > ub_min + 0.03)
            ):
                cur_st = STATE_S3_PRE_TURN_ARC2
                state[i] = STATE_S3_PRE_TURN_ARC2
            else:
                cur_st = STATE_S2_DECEL_ARC1
                state[i] = STATE_S2_DECEL_ARC1
            subtype[i] = cand_sub
            wave_num[i] = cur_waves + 1

    return {
        "state": state,
        "subtype": subtype,
        "wave_num": wave_num,
        "rho_v": rho_arr,
        "ma_ret": ret_arr,
        "t0_idx": t0_arr,
        "imax_idx": imax_arr,
        "imin_idx": imin_arr,
    }


def scan_single_ma_s_fsm(ctx: Dict[str, Any], p: int) -> Dict[str, Any]:
    """Scan causal bi-directional Single-MA S-Curve FSM arrays across `[0 .. n-1]` for period `p`."""
    p_int = int(p)
    if p_int < 3:
        raise ValueError(f"MA period must be >= 3, got {p!r}")
    cache = ctx.setdefault("s_fsm_cache", {})
    cached = cache.get(p_int)
    if cached is not None:
        return cached

    ensure_period(ctx, p_int)
    long_res = _run_directional_s_fsm(ctx, p_int, 1)
    short_res = _run_directional_s_fsm(ctx, p_int, -1)
    res = {
        "p": p_int,
        "version": VERSION,
        1: long_res,
        -1: short_res,
    }
    cache[p_int] = res
    return res


def precompute_s_fsm_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    periods: Sequence[int] = (5, 10, 20, 35, 60),
) -> Dict[str, Any]:
    """Precompute `ma_primitives` context and causal S-Curve FSM states for `periods`."""
    ps = tuple(sorted({int(p) for p in periods if int(p) >= 3}))
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=ps)
    for p_int in ps:
        scan_single_ma_s_fsm(ctx, p_int)
    return ctx


def evaluate_bar_s_fsm(
    ctx: Dict[str, Any],
    p: int,
    j: int,
    side: int,
) -> Dict[str, Any]:
    """Read-only per-bar query returning FSM state, S subtype, wave count, and geometry."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    fsm = scan_single_ma_s_fsm(ctx, int(p))[int(side)]
    st_code = int(fsm["state"][j])
    sub_code = int(fsm["subtype"][j])
    rho_val = float(fsm["rho_v"][j])
    ret_val = float(fsm["ma_ret"][j])
    return {
        "p": int(p),
        "j": int(j),
        "side": int(side),
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME[st_code],
        "is_confirm": st_code == STATE_S4_TURN_CONFIRM,
        "is_pre_turn": st_code == STATE_S3_PRE_TURN_ARC2,
        "is_decel_valley": st_code in (STATE_S2_DECEL_ARC1, STATE_S3_PRE_TURN_ARC2),
        "is_post_line": st_code == STATE_S5_POST_S_LINE,
        "subtype_code": sub_code,
        "subtype": SUBTYPE_NAMES[sub_code],
        "wave_num": int(fsm["wave_num"][j]),
        "rho_v": round(rho_val, 3) if math.isfinite(rho_val) else None,
        "ma_ret": round(ret_val, 4) if math.isfinite(ret_val) else None,
        "t0_idx": int(fsm["t0_idx"][j]),
        "imax_idx": int(fsm["imax_idx"][j]),
        "imin_idx": int(fsm["imin_idx"][j]),
    }


def extract_s_turn_events(
    ctx: Dict[str, Any],
    p: int,
    side: int | None = None,
    *,
    max_wave: int | None = None,
    subtype_filter: str = "ANY",
) -> List[Dict[str, Any]]:
    """Extract pure zero-PnL `S4_TURN_CONFIRM` bars as regime event records (no stop loss)."""
    sides = (1, -1) if side is None else (int(side),)
    fsm_all = scan_single_ma_s_fsm(ctx, int(p))
    events: List[Dict[str, Any]] = []
    for sd in sides:
        fsm = fsm_all[sd]
        idxs = np.where(fsm["state"] == STATE_S4_TURN_CONFIRM)[0]
        for j_np in idxs:
            j = int(j_np)
            sub_name = SUBTYPE_NAMES[int(fsm["subtype"][j])]
            w_num = int(fsm["wave_num"][j])
            if max_wave is not None and w_num > int(max_wave):
                continue
            if subtype_filter != "ANY" and sub_name != subtype_filter:
                continue
            events.append(
                {
                    "j": j,
                    "sig_idx": j,
                    "side": sd,
                    "p": int(p),
                    "state": "S4_TURN_CONFIRM",
                    "subtype": sub_name,
                    "wave_num": w_num,
                    "rho_v": round(float(fsm["rho_v"][j]), 3),
                    "ma_ret": round(float(fsm["ma_ret"][j]), 4),
                    "t0": int(fsm["t0_idx"][j]),
                    "i_max": int(fsm["imax_idx"][j]),
                    "i_min": int(fsm["imin_idx"][j]),
                }
            )
    events.sort(key=lambda x: (x["j"], -x["side"]))
    return events


def make_s_fsm_regime_gate(
    *,
    p: int = 10,
    allowed_states: Sequence[int] = (
        STATE_S3_PRE_TURN_ARC2,
        STATE_S4_TURN_CONFIRM,
        STATE_S5_POST_S_LINE,
    ),
    max_wave: int | None = None,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Strategy-recipe adapter matching modular `REGIME_GATE_FN(ctx, j, side) -> (allow, info)`."""
    allowed_set = frozenset(int(s) for s in allowed_states)
    p_int = int(p)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_s_fsm(ctx, p_int, int(j), int(side))
        ok = info["state_code"] in allowed_set
        if ok and max_wave is not None:
            ok = 1 <= info["wave_num"] <= int(max_wave)
        return ok, info

    return _gate


__all__ = [
    "VERSION",
    "STATE_IDLE",
    "STATE_S1_LINE_IMPULSE",
    "STATE_S2_DECEL_ARC1",
    "STATE_S3_PRE_TURN_ARC2",
    "STATE_S4_TURN_CONFIRM",
    "STATE_S5_POST_S_LINE",
    "S_FSM_STATES",
    "STATE_CODE_TO_NAME",
    "SUBTYPE_NONE",
    "SUBTYPE_SHALLOW_S",
    "SUBTYPE_DEEP_S",
    "SUBTYPE_NAMES",
    "scan_single_ma_s_fsm",
    "precompute_s_fsm_context",
    "evaluate_bar_s_fsm",
    "extract_s_turn_events",
    "make_s_fsm_regime_gate",
]
