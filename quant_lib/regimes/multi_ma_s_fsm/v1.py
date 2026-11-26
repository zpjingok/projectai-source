"""Multi-MA Coupled S-Curve Lifecycle State Machine (`v1`, D-59 / D-75 / D-76 / D-77 / D-78).

3 Candidate Formulations Compared before Choosing `M3`:
  - `M1` (Bare `single_ma_s_fsm` without carrier coupling, rejected): Cannot see whether the middle
    carrier `MA_m` is supporting, flat, or opposing, nor whether an S-turn evolves into a steady orbit.
  - `M2` (`v3_unified` point-event wrapper, rejected): Only outputs discrete trigger indices `(j, side)`
    and cannot trace pre-turn corridor pullbacks, post-S orbit evolution, or 2nd-wave expansion decay.
  - `M3` (Selected · `v1.0.0-multi-ma-s-fsm`): 6-state causal coupled FSM over `(f, m, s)` reusing
    frozen `single_ma_s_fsm/v1`, `ma_primitives`, and `flow_fluency/ma_fluency`.

Exact Mathematical Formulation (pure continuous OHLC, arbitrary triad `3 <= f < m < s`,
default `5_10_20 / 10_20_35 / 20_35_60`, zero PnL/stop-loss, zero `entries/`/`exits/`, zero calendar):
  Shared directional coordinates (`s = float(side)`):
    - `sc = s * c_rel`, `mf = s * ma_rel[f]`, `mm = s * ma_rel[m]`, `ms = s * ma_rel[s]`
    - `u_tilde_p = s * v_tilde_p`, `atr_safe = max(atr, 1e-12)`
    - `gap_fm = (mf - mm) / atr_safe`, `gap_ms = (mm - ms) / atr_safe`
    - Fast S-curve FSM `sf = scan_single_ma_s_fsm(ctx, f)[side]`
    - Middle carrier `line_m = scan_ma_line(ctx, m)`, `arc_m = scan_ma_arc(ctx, m)`
    - Orbit smoothness `fl_m = scan_ma_fluency(ctx, m)`, `fl_s = scan_ma_fluency(ctx, s)`

  6 Causal Lifecycle States (`int8 0..5`):
    - `0: MS0_IDLE_OR_BROKEN`: Neutral / opposite trend / uncoupled reset (`coupled_wave_num = 0`).
    - `1: MS1_COUPLED_LAUNCH`: Fast `sf.state in {S1, S5}` with `gap_fm > 0`, `u_tilde_m >= 0.05`,
      and `not overfast_m`; tracks current wave peak `cur_wave_peak_gap_fm`.
    - `2: MS2_CORRIDOR_PULLBACK`: Fast `sf.state in {S2, S3}` with `sf.imax >= 0`, `gap_fm[i_max] > 0`,
      `not overfast_m`, and `u_tilde_m >= -0.10` (fast pulls back while middle carrier stays intact).
    - `3: MS3_S_TURN_CONFIRM`: Fast `sf.state == S4_TURN_CONFIRM` AND middle carrier confirmation:
      1. `is_line_m or is_a2l_m` and `not overfast_m`;
      2. `min(u_tilde_m[i_min : t+1]) >= -0.10` (no carrier reversal during valley);
      3. `u_tilde_m[i_min] > 0.50 * u_tilde_f[i_min]` (role separation at valley);
      4. `gap_fm[i_max] > 0.0` and `(sc[t] - mf[t]) > -0.25 * atr_safe[t]`.
      Increments `coupled_wave_num += 1`, outputs `subtype` (`SHALLOW_S=1 / DEEP_S=2`),
      `carrier_mode` (`LINE=1 / ARC_TO_LINE=2`), and `slow_context` (`+1 ALIGNED / 0 NEUTRAL / -1 COUNTER`).
    - `4: MS4_EVOLVED_ORBIT`: Smooth aligned 3-MA orbit (`mf > mm > ms`, `gap_ms >= 0.10`,
      `u_tilde_m >= 0.20`, `u_tilde_s >= 0.15`, `fl_m >= M2(side)`, `fl_s >= M2(side)`, `sc - mm >= -0.35*atr`),
      or holding orbit after `MS3`/`MS4` while `mm > ms`, `u_tilde_m >= 0.15`, `u_tilde_s >= 0.15`,
      and `sc - mm >= -0.35*atr` (yields to `MS2_CORRIDOR_PULLBACK` if fast re-enters `S2/S3`).
    - `5: MS5_DECAY_OR_BREAK`: Entered from active `{MS2, MS3, MS4}` when either middle breaks
      (`u_tilde_m < -0.10 and sc < mm`, or `sc - mm < -0.80 * atr`) OR wave >= 2 expansion decays
      (`coupled_wave_num >= 2` and `cur_wave_peak_gap_fm < 0.75 * prev_wave_peak_gap_fm` and `u_tilde_f < 0`).

Plain-Chinese meaning & failure boundary:
  - 在看什么：把三根均线 `(快, 中, 慢)` 联动时的完整生命周期串成一条连续状态机——从“同步起势 (`MS1`) → 快线回踩中线走廊 (`MS2`) → 耦合 S 弯拐头 (`MS3`) → 演化成平滑平行轨道 (`MS4`) → 中线破坏或二波扩口衰减 (`MS5`)”。
  - 怎么算：直接复用冻结版 `single_ma_s_fsm`（认快线 S 弯相位）、`ma_primitives`（认中线直线/圆弧转直）与 `flow_fluency`（认中慢线轨道丝滑度），零止损、零日历时间、严格逐 K 因果。
  - 什么时候会判错：如果中线 `MA_m` 起势前刚刚处于极端横盘且还未走直（仅微斜），`MS3` 会被 `is_line_m or is_a2l_m` 拦下等待中线确认；`slow_context` 只作为属性输出，默认不阻断逆慢线起爆波（如 `S-0607`）。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.flow_fluency.ma_fluency import M_STATE_SMOOTH_CURVE, scan_ma_fluency
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S1_LINE_IMPULSE,
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    STATE_S5_POST_S_LINE,
    SUBTYPE_DEEP_S,
    SUBTYPE_NONE,
    SUBTYPE_SHALLOW_S,
    SUBTYPE_NAMES,
    scan_single_ma_s_fsm,
)

VERSION = "1.0.0-multi-ma-s-fsm"

DEFAULT_TRIADS: Dict[str, Tuple[int, int, int]] = {
    "5_10_20": (5, 10, 20),
    "10_20_35": (10, 20, 35),
    "20_35_60": (20, 35, 60),
}

STATE_MS0_IDLE_OR_BROKEN = 0
STATE_MS1_COUPLED_LAUNCH = 1
STATE_MS2_CORRIDOR_PULLBACK = 2
STATE_MS3_S_TURN_CONFIRM = 3
STATE_MS4_EVOLVED_ORBIT = 4
STATE_MS5_DECAY_OR_BREAK = 5

MULTI_S_STATES: Tuple[str, ...] = (
    "MS0_IDLE_OR_BROKEN",
    "MS1_COUPLED_LAUNCH",
    "MS2_CORRIDOR_PULLBACK",
    "MS3_S_TURN_CONFIRM",
    "MS4_EVOLVED_ORBIT",
    "MS5_DECAY_OR_BREAK",
)
STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(MULTI_S_STATES)}

CARRIER_NONE = 0
CARRIER_LINE = 1
CARRIER_ARC_TO_LINE = 2
CARRIER_SUPPORT = 3
CARRIER_NAMES: Dict[int, str] = {
    CARRIER_NONE: "NONE",
    CARRIER_LINE: "LINE",
    CARRIER_ARC_TO_LINE: "ARC_TO_LINE",
    CARRIER_SUPPORT: "SUPPORT",
}

SLOW_COUNTER = -1
SLOW_NEUTRAL = 0
SLOW_ALIGNED = 1
SLOW_NAMES: Dict[int, str] = {
    SLOW_COUNTER: "COUNTER",
    SLOW_NEUTRAL: "NEUTRAL",
    SLOW_ALIGNED: "ALIGNED",
}

_EPS_TOL = 1e-11


def _resolve_triad(triad: Sequence[int] | str) -> Tuple[int, int, int]:
    if isinstance(triad, str):
        if triad not in DEFAULT_TRIADS:
            raise ValueError(f"Unknown triad key {triad!r}; expected {tuple(DEFAULT_TRIADS)}")
        return DEFAULT_TRIADS[triad]
    if len(triad) != 3:
        raise ValueError(f"triad must have 3 integer periods, got {triad!r}")
    f, m, s = (int(triad[0]), int(triad[1]), int(triad[2]))
    if not (3 <= f < m < s):
        raise ValueError(f"triad must satisfy 3 <= f < m < s, got {(f, m, s)!r}")
    return f, m, s


def precompute_multi_s_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60),
) -> Dict[str, Any]:
    """Build strictly causal `ma_primitives` context and attach multi-MA S caches."""
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=periods)
    ctx.setdefault("s_fsm_cache", {})
    ctx.setdefault("ma_fluency_cache", {})
    ctx.setdefault("multi_s_fsm_cache", {})
    ctx["multi_s_fsm_version"] = VERSION
    return ctx


def scan_multi_ma_s_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan causal 6-state multi-MA coupled S-curve lifecycle for a single polarity."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)
    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "multi_s_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    ctx.setdefault("s_fsm_cache", {})
    ctx.setdefault("ma_fluency_cache", {})

    n = int(ctx["n"])
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]
    atr_safe = np.maximum(atr, 1e-12)

    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    ks = ensure_period(ctx, s_p)

    sf_all = scan_single_ma_s_fsm(ctx, f)
    sf = sf_all[int(side)]
    line_m = scan_ma_line(ctx, m)
    arc_m = scan_ma_arc(ctx, m)
    fl_m = scan_ma_fluency(ctx, m)
    fl_s = scan_ma_fluency(ctx, s_p)

    sgn = float(side)
    sc = sgn * c_rel
    mf = sgn * kf["ma_rel"]
    mm = sgn * km["ma_rel"]
    ms = sgn * ks["ma_rel"]
    utf = sgn * kf["v_tilde"]
    utm = sgn * km["v_tilde"]
    uts = sgn * ks["v_tilde"]

    is_line_m = line_m["line_up"] if side == 1 else line_m["line_dn"]
    overfast_m = line_m["overfast_up"] if side == 1 else line_m["overfast_dn"]
    is_a2l_m = arc_m["arc_to_line_up"] if side == 1 else arc_m["arc_to_line_dn"]

    gap_fm = (mf - mm) / atr_safe
    gap_ms = (mm - ms) / atr_safe

    sf_state = sf["state"]
    sf_sub = sf["subtype"]
    sf_imax = sf["imax_idx"]
    sf_imin = sf["imin_idx"]

    state = np.zeros(n, dtype=np.int8)
    subtype = np.zeros(n, dtype=np.int8)
    coupled_wave_num = np.zeros(n, dtype=np.int16)
    carrier_mode = np.zeros(n, dtype=np.int8)
    slow_context = np.zeros(n, dtype=np.int8)
    wave_decay_flag = np.zeros(n, dtype=bool)
    run_bars = np.zeros(n, dtype=np.int32)

    start_i = max(s_p, 14) + 2
    prev_state = STATE_MS0_IDLE_OR_BROKEN
    cur_run = 0
    cur_waves = 0
    prev_wave_pk_gap = -1e18
    cur_wave_pk_gap = -1e18

    for t in range(start_i, n):
        a_t = float(atr[t])
        sc_t = float(sc[t])
        mf_t = float(mf[t])
        mm_t = float(mm[t])
        ms_t = float(ms[t])
        utf_t = float(utf[t])
        utm_t = float(utm[t])
        uts_t = float(uts[t])
        gfm_t = float(gap_fm[t])
        gms_t = float(gap_ms[t])

        if not (
            np.isfinite(a_t)
            and a_t > 0.0
            and np.isfinite(mf_t)
            and np.isfinite(mm_t)
            and np.isfinite(ms_t)
            and np.isfinite(utf_t)
            and np.isfinite(utm_t)
            and np.isfinite(uts_t)
        ):
            prev_state = STATE_MS0_IDLE_OR_BROKEN
            cur_run = 0
            cur_waves = 0
            prev_wave_pk_gap = -1e18
            cur_wave_pk_gap = -1e18
            continue

        # Slow context classification
        if mm_t > ms_t and uts_t >= 0.05 - _EPS_TOL:
            sl_ctx = SLOW_ALIGNED
        elif mm_t < ms_t and uts_t <= -0.10 + _EPS_TOL:
            sl_ctx = SLOW_COUNTER
        else:
            sl_ctx = SLOW_NEUTRAL
        slow_context[t] = sl_ctx

        sf_t = int(sf_state[t])
        imax_t = int(sf_imax[t])
        imin_t = int(sf_imin[t])
        of_m_t = bool(overfast_m[t])
        l_m_t = bool(is_line_m[t])
        a2l_m_t = bool(is_a2l_m[t])

        # Carrier mode tag (check ARC_TO_LINE before LINE since A2L bars also satisfy LINE)
        if a2l_m_t:
            cmode = CARRIER_ARC_TO_LINE
        elif l_m_t:
            cmode = CARRIER_LINE
        elif utm_t >= 0.05 - _EPS_TOL and not of_m_t:
            cmode = CARRIER_SUPPORT
        else:
            cmode = CARRIER_NONE

        # Opposite trend / hard reset guard
        if utm_t < -0.25 - _EPS_TOL and gfm_t < -0.20 - _EPS_TOL:
            if prev_state in (STATE_MS2_CORRIDOR_PULLBACK, STATE_MS3_S_TURN_CONFIRM, STATE_MS4_EVOLVED_ORBIT):
                state[t] = STATE_MS5_DECAY_OR_BREAK
                carrier_mode[t] = cmode
                coupled_wave_num[t] = cur_waves
                cur_run = 1
                prev_state = STATE_MS5_DECAY_OR_BREAK
            else:
                cur_waves = 0
                prev_wave_pk_gap = -1e18
                cur_wave_pk_gap = -1e18
                cur_run = (cur_run + 1) if prev_state == STATE_MS0_IDLE_OR_BROKEN else 1
                prev_state = STATE_MS0_IDLE_OR_BROKEN
            run_bars[t] = cur_run
            continue

        # Track wave gap peak while fast leads middle
        if gfm_t > cur_wave_pk_gap:
            cur_wave_pk_gap = gfm_t

        # 1. Check MS3_S_TURN_CONFIRM
        ms3_hit = False
        if sf_t == STATE_S4_TURN_CONFIRM and imax_t >= 0 and imin_t >= 0 and (not of_m_t) and (l_m_t or a2l_m_t):
            if float(gap_fm[imax_t]) > _EPS_TOL and (sc_t - mf_t) > -0.25 * a_t - _EPS_TOL:
                seg_um = utm[imin_t : t + 1]
                if len(seg_um) > 0 and np.all(np.isfinite(seg_um)) and float(np.min(seg_um)) >= -0.10 - _EPS_TOL:
                    if float(utm[imin_t]) > 0.50 * float(utf[imin_t]) - _EPS_TOL:
                        ms3_hit = True

        if ms3_hit:
            if cur_waves >= 1 and cur_wave_pk_gap > -1e17:
                prev_wave_pk_gap = cur_wave_pk_gap
            cur_waves += 1
            cur_wave_pk_gap = max(gfm_t, 0.0)
            next_state = STATE_MS3_S_TURN_CONFIRM
            subtype[t] = int(sf_sub[t])
        else:
            # Check decay / break from active coupled structure
            mid_broken = (utm_t < -0.10 - _EPS_TOL and sc_t < mm_t) or ((sc_t - mm_t) < -0.80 * a_t - _EPS_TOL)
            wave_decay = (
                cur_waves >= 2
                and prev_wave_pk_gap > 0.20
                and cur_wave_pk_gap < 0.75 * prev_wave_pk_gap
                and utf_t < -_EPS_TOL
                and gfm_t < 0.50 * prev_wave_pk_gap
            )
            if wave_decay:
                wave_decay_flag[t] = True

            if prev_state in (STATE_MS2_CORRIDOR_PULLBACK, STATE_MS3_S_TURN_CONFIRM, STATE_MS4_EVOLVED_ORBIT) and (
                mid_broken or wave_decay
            ):
                next_state = STATE_MS5_DECAY_OR_BREAK
            elif prev_state == STATE_MS5_DECAY_OR_BREAK and (mid_broken or (sc_t < mm_t and utm_t < 0.10)):
                next_state = STATE_MS5_DECAY_OR_BREAK
            else:
                # 2. Check MS2_CORRIDOR_PULLBACK
                ms2_hit = (
                    sf_t in (STATE_S2_DECEL_ARC1, STATE_S3_PRE_TURN_ARC2)
                    and imax_t >= 0
                    and float(gap_fm[imax_t]) > _EPS_TOL
                    and (not of_m_t)
                    and utm_t >= -0.10 - _EPS_TOL
                )
                if ms2_hit:
                    next_state = STATE_MS2_CORRIDOR_PULLBACK
                    subtype[t] = int(sf_sub[t])
                else:
                    # 3. Check MS4_EVOLVED_ORBIT
                    orbit_enter = (
                        (mf_t > mm_t)
                        and (mm_t > ms_t)
                        and (gms_t >= 0.10 - _EPS_TOL)
                        and (utm_t >= 0.20 - _EPS_TOL)
                        and (uts_t >= 0.15 - _EPS_TOL)
                        and (int(fl_m["state"][t]) >= M_STATE_SMOOTH_CURVE and int(fl_m["state_dir"][t]) == side)
                        and (int(fl_s["state"][t]) >= M_STATE_SMOOTH_CURVE and int(fl_s["state_dir"][t]) == side)
                        and ((sc_t - mm_t) >= -0.35 * a_t - _EPS_TOL)
                    )
                    orbit_hold = (
                        prev_state in (STATE_MS3_S_TURN_CONFIRM, STATE_MS4_EVOLVED_ORBIT)
                        and (mm_t > ms_t)
                        and (utm_t >= 0.15 - _EPS_TOL)
                        and (uts_t >= 0.15 - _EPS_TOL)
                        and ((sc_t - mm_t) >= -0.35 * a_t - _EPS_TOL)
                    )
                    if orbit_enter or orbit_hold:
                        next_state = STATE_MS4_EVOLVED_ORBIT
                    elif (
                        sf_t in (STATE_S1_LINE_IMPULSE, STATE_S5_POST_S_LINE)
                        and gfm_t > _EPS_TOL
                        and utm_t >= 0.05 - _EPS_TOL
                        and (not of_m_t)
                    ):
                        next_state = STATE_MS1_COUPLED_LAUNCH
                        if sf_t == STATE_S1_LINE_IMPULSE and prev_state in (STATE_MS0_IDLE_OR_BROKEN, STATE_MS5_DECAY_OR_BREAK):
                            cur_waves = 0
                            prev_wave_pk_gap = -1e18
                            cur_wave_pk_gap = gfm_t
                    else:
                        next_state = STATE_MS0_IDLE_OR_BROKEN
                        cur_waves = 0
                        prev_wave_pk_gap = -1e18
                        cur_wave_pk_gap = -1e18

        cur_run = (cur_run + 1) if (next_state == prev_state) else 1
        state[t] = next_state
        coupled_wave_num[t] = cur_waves
        carrier_mode[t] = cmode
        run_bars[t] = cur_run
        prev_state = next_state

    res = {
        "state": state,
        "subtype": subtype,
        "coupled_wave_num": coupled_wave_num,
        "carrier_mode": carrier_mode,
        "slow_context": slow_context,
        "gap_fm": gap_fm,
        "gap_ms": gap_ms,
        "wave_decay_flag": wave_decay_flag,
        "run_bars": run_bars,
    }
    cache[ck] = res
    return res


def scan_multi_ma_s_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and compute dominant `(state, state_dir)`."""
    pos = scan_multi_ma_s_for_side(ctx, 1, triad=triad)
    neg = scan_multi_ma_s_for_side(ctx, -1, triad=triad)

    sp = pos["state"]
    sn = neg["state"]
    n = len(sp)
    dom_state = np.zeros(n, dtype=np.int8)
    dom_dir = np.zeros(n, dtype=np.int8)

    pos_win = sp > sn
    neg_win = sn > sp
    dom_state[pos_win] = sp[pos_win]
    dom_dir[pos_win] = 1
    dom_state[neg_win] = sn[neg_win]
    dom_dir[neg_win] = -1

    tie_active = (sp == sn) & (sp > 0)
    if np.any(tie_active):
        tie_pos = tie_active & (pos["gap_fm"] >= neg["gap_fm"])
        tie_neg = tie_active & (~tie_pos)
        dom_state[tie_pos] = sp[tie_pos]
        dom_dir[tie_pos] = 1
        dom_state[tie_neg] = sn[tie_neg]
        dom_dir[tie_neg] = -1

    return {
        1: pos,
        -1: neg,
        "state": dom_state,
        "state_dir": dom_dir,
    }


def evaluate_bar_multi_s(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return multi-MA coupled S-curve diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_multi_ma_s_fsm(ctx, triad=triad)
    if side is None:
        sd = int(fsm["state_dir"][idx])
        use_sd = sd if sd in (1, -1) else 1
    else:
        if side not in (1, -1):
            raise ValueError(f"side must be 1, -1, or None, got {side!r}")
        use_sd = int(side)
        sd = int(fsm["state_dir"][idx])

    sub = fsm[use_sd]
    st_code = int(sub["state"][idx])
    sub_code = int(sub["subtype"][idx])
    cm_code = int(sub["carrier_mode"][idx])
    sl_code = int(sub["slow_context"][idx])
    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME[st_code],
        "is_confirm": st_code == STATE_MS3_S_TURN_CONFIRM,
        "subtype_code": sub_code,
        "subtype": SUBTYPE_NAMES.get(sub_code, "NONE"),
        "coupled_wave_num": int(sub["coupled_wave_num"][idx]),
        "carrier_mode_code": cm_code,
        "carrier_mode": CARRIER_NAMES.get(cm_code, "NONE"),
        "slow_context": sl_code,
        "slow_context_name": SLOW_NAMES.get(sl_code, "NEUTRAL"),
        "gap_fm": float(sub["gap_fm"][idx]),
        "gap_ms": float(sub["gap_ms"][idx]),
        "wave_decay_flag": bool(sub["wave_decay_flag"][idx]),
        "run_bars": int(sub["run_bars"][idx]),
    }


def extract_coupled_s_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_wave: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract all `MS3_S_TURN_CONFIRM` bars as structured diagnostic events."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_multi_ma_s_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        idxs = np.where(sub["state"] == STATE_MS3_S_TURN_CONFIRM)[0]
        for idx in idxs:
            w = int(sub["coupled_wave_num"][idx])
            if max_wave is not None and w > int(max_wave):
                continue
            events.append(evaluate_bar_multi_s(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_regime_gate(
    triad: Sequence[int] | str = "10_20_35",
    allowed_states: Sequence[int] = (STATE_MS3_S_TURN_CONFIRM, STATE_MS4_EVOLVED_ORBIT),
    max_wave: int | None = None,
    require_slow_non_counter: bool = False,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for strategy recipes."""
    allowed = frozenset(int(x) for x in allowed_states)
    tr = _resolve_triad(triad)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_multi_s(ctx, int(j), side=int(side), triad=tr)
        ok = int(info["state_code"]) in allowed
        if ok and max_wave is not None and int(info["coupled_wave_num"]) > int(max_wave):
            ok = False
        if ok and require_slow_non_counter and int(info["slow_context"]) == SLOW_COUNTER:
            ok = False
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed multi-MA S-curve FSM context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_multi_s_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, tr[0], tr[1], tr[2]))
    scan_multi_ma_s_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
