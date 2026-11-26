"""Purified Multi-MA Coupled S-Curve Lifecycle FSM (`v2`, D-59 / D-75 / D-76 / D-77 / D-78).

Why `v2` upgrades `v1` for Gate 1 visual purity:
  Auditing all 1,391 Workbench boxes emitted by `v1` against ZPJ's 10 picked clean benchmarks
  (`S-0584, S-0628, S-0654, S-0675, S-0676, S-0686, S-0687, S-0607, S-0730, S-0744`) showed that
  `v1` passed sticky `gap_fm ~ 0.02` bounces, jagged middle carriers, overlapping wick chop,
  and non-confirming/opposite trigger bars. Every single one of the 9/9 recalled ZPJ benchmarks
  satisfies 5 pure-OHLC invariants added cleanly here (keeping `v1.py` untouched).

Exact Mathematical Formulation (pure continuous OHLC, arbitrary triad `3 <= f < m < s`,
default `5_10_20 / 10_20_35 / 20_35_60`, zero PnL/stop-loss, zero `entries/`/`exits/`, zero calendar):
  Reuses `single_ma_s_fsm/v1`, `ma_primitives`, `flow_fluency/ma_fluency`, and `flow_fluency/kline_fluency`:
    - `sc = sgn * c_rel`, `so = sgn * o_rel`, `sh = h_rel if side==1 else -l_rel`, `sl = l_rel if side==1 else -h_rel`
    - `mf, mm, ms`, `utf, utm, uts`, `gap_fm = (mf - mm)/atr_safe`, `gap_ms = (mm - ms)/atr_safe`
    - `fl_m = scan_ma_fluency(ctx, m)`, `fl_s = scan_ma_fluency(ctx, s_p)`, `fl_k = scan_kline_fluency(ctx)`

  Purified `3: MS3_S_TURN_CONFIRM` (requires ALL `v1` coupling locks PLUS 5 geometric purity invariants):
    1. Fresh `ARC_TO_LINE` middle carrier: `bool(is_a2l_m[t])` is True (drops stale straight lines).
    2. Real Stage-1 fast-mid separation: `pk_gfm = max(gap_fm[t0 : imin_t + 1]) >= 1.00`.
    3. Separated & smooth middle carrier: `gap_ms[t] >= 0.15` and `fl_m["r2_quad"][t] >= 0.96`.
    4. Clean Stage-1 bare K-line flow: `max(fl_k["state"][t0 : min(n, imax_t + 2)]) >= K_STATE_STEADY_FLOW (2)`.
    5. Directional trigger-bar confirmation:
         `body_atr = (sc[t] - so[t]) / atr_safe[t] >= 0.20`,
         `cpos = (sc[t] - sl[t]) / max(sh[t] - sl[t], 1e-12) >= 0.50`,
         and `(sc[t] - mf[t]) > 0.0`.

  All other lifecycle states (`MS0_IDLE`, `MS1_COUPLED_LAUNCH`, `MS2_CORRIDOR_PULLBACK`,
  `MS4_EVOLVED_ORBIT`, `MS5_DECAY_OR_BREAK`) follow the same causal structure as `v1`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：只认“先拉出清晰空间（`>=1 ATR`）、一阶段裸 K 走得干净（`>=K2`）、中线处于 `ARC_TO_LINE` 刚转直且光滑（`R2>=0.96`）、慢线未粘连（`gap_ms>=0.15`）、触发当根为顺向阳/阴实体（`>=0.20 ATR` 且收在前半段）”的高纯度三线 S 弯及其后续轨道演化。
  - 怎么算：全部采用对称投影坐标和 ATR/长度无量纲比，零盈亏/止损、零日历时间。
  - 什么时候会判错：极个别横盘紧贴起爆或依赖外围超长线（`MA60+`）但快线 `single_ma_s_fsm` 中途断回 `S0` 的形态（如 `S-0654` 归入 `blocked_misses`）仍受单线状态机前置蓄力条件约束。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.flow_fluency.kline_fluency import K_STATE_STEADY_FLOW, scan_kline_fluency
from quant_lib.regimes.flow_fluency.ma_fluency import M_STATE_SMOOTH_CURVE, scan_ma_fluency
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    CARRIER_ARC_TO_LINE,
    CARRIER_LINE,
    CARRIER_NAMES,
    CARRIER_NONE,
    CARRIER_SUPPORT,
    DEFAULT_TRIADS,
    MULTI_S_STATES,
    SLOW_ALIGNED,
    SLOW_COUNTER,
    SLOW_NAMES,
    SLOW_NEUTRAL,
    STATE_CODE_TO_NAME,
    STATE_MS0_IDLE_OR_BROKEN,
    STATE_MS1_COUPLED_LAUNCH,
    STATE_MS2_CORRIDOR_PULLBACK,
    STATE_MS3_S_TURN_CONFIRM,
    STATE_MS4_EVOLVED_ORBIT,
    STATE_MS5_DECAY_OR_BREAK,
    _resolve_triad,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S1_LINE_IMPULSE,
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    STATE_S5_POST_S_LINE,
    SUBTYPE_NAMES,
    scan_single_ma_s_fsm,
)

VERSION = "2.0.0-multi-ma-s-purified"
_EPS_TOL = 1e-11


def precompute_multi_s_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60),
) -> Dict[str, Any]:
    """Build strictly causal `ma_primitives` context and attach multi-MA S v2 caches."""
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=periods)
    ctx.setdefault("s_fsm_cache", {})
    ctx.setdefault("ma_fluency_cache", {})
    ctx.setdefault("kline_fluency_cache", {})
    ctx.setdefault("multi_s_v2_fsm_cache", {})
    ctx["multi_s_v2_fsm_version"] = VERSION
    return ctx


def scan_multi_ma_s_v2_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan purified 6-state multi-MA coupled S-curve lifecycle (`v2`) for a single polarity."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)
    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "multi_s_v2_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    ctx.setdefault("s_fsm_cache", {})
    ctx.setdefault("ma_fluency_cache", {})
    ctx.setdefault("kline_fluency_cache", {})

    n = int(ctx["n"])
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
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
    fl_k = scan_kline_fluency(ctx)

    sgn = float(side)
    sc = sgn * c_rel
    so = sgn * o_rel
    sh = h_rel if side == 1 else -l_rel
    sl = l_rel if side == 1 else -h_rel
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
    fl_m_r2 = fl_m["r2_quad"]
    fl_k_state = fl_k["state"]

    sf_state = sf["state"]
    sf_sub = sf["subtype"]
    sf_t0 = sf["t0_idx"]
    sf_imax = sf["imax_idx"]
    sf_imin = sf["imin_idx"]

    state = np.zeros(n, dtype=np.int8)
    subtype = np.zeros(n, dtype=np.int8)
    coupled_wave_num = np.zeros(n, dtype=np.int16)
    carrier_mode = np.zeros(n, dtype=np.int8)
    slow_context = np.zeros(n, dtype=np.int8)
    wave_decay_flag = np.zeros(n, dtype=bool)
    run_bars = np.zeros(n, dtype=np.int32)
    pk_gfm_arr = np.full(n, np.nan, dtype=np.float64)
    fm_r2_arr = np.full(n, np.nan, dtype=np.float64)
    k_s1_arr = np.zeros(n, dtype=np.int8)
    body_atr_arr = np.full(n, np.nan, dtype=np.float64)

    start_i = max(s_p, 14) + 2
    prev_state = STATE_MS0_IDLE_OR_BROKEN
    cur_run = 0
    cur_waves = 0
    prev_wave_pk_gap = -1e18
    cur_wave_pk_gap = -1e18

    for t in range(start_i, n):
        a_t = float(atr[t])
        sc_t = float(sc[t])
        so_t = float(so[t])
        sh_t = float(sh[t])
        sl_t = float(sl[t])
        mf_t = float(mf[t])
        mm_t = float(mm[t])
        ms_t = float(ms[t])
        utf_t = float(utf[t])
        utm_t = float(utm[t])
        uts_t = float(uts[t])
        gfm_t = float(gap_fm[t])
        gms_t = float(gap_ms[t])
        r2m_t = float(fl_m_r2[t])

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

        body_atr_t = (sc_t - so_t) / a_t
        body_atr_arr[t] = body_atr_t
        fm_r2_arr[t] = r2m_t
        rng_t = sh_t - sl_t
        cpos_t = ((sc_t - sl_t) / rng_t) if rng_t > 1e-12 else 0.5

        if mm_t > ms_t and uts_t >= 0.05 - _EPS_TOL:
            sl_ctx = SLOW_ALIGNED
        elif mm_t < ms_t and uts_t <= -0.10 + _EPS_TOL:
            sl_ctx = SLOW_COUNTER
        else:
            sl_ctx = SLOW_NEUTRAL
        slow_context[t] = sl_ctx

        sf_t = int(sf_state[t])
        t0_t = int(sf_t0[t])
        imax_t = int(sf_imax[t])
        imin_t = int(sf_imin[t])
        of_m_t = bool(overfast_m[t])
        l_m_t = bool(is_line_m[t])
        a2l_m_t = bool(is_a2l_m[t])

        if a2l_m_t:
            cmode = CARRIER_ARC_TO_LINE
        elif l_m_t:
            cmode = CARRIER_LINE
        elif utm_t >= 0.05 - _EPS_TOL and not of_m_t:
            cmode = CARRIER_SUPPORT
        else:
            cmode = CARRIER_NONE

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

        if gfm_t > cur_wave_pk_gap:
            cur_wave_pk_gap = gfm_t

        # 1. Purified MS3_S_TURN_CONFIRM
        ms3_hit = False
        if sf_t == STATE_S4_TURN_CONFIRM and imax_t >= 0 and imin_t >= 0 and (not of_m_t) and a2l_m_t:
            t0_use = max(0, t0_t) if t0_t >= 0 else max(0, t - 2 * f)
            pk_gfm_val = float(np.nanmax(gap_fm[t0_use : imin_t + 1])) if imin_t >= t0_use else gfm_t
            k_s1_val = int(np.max(fl_k_state[t0_use : min(n, imax_t + 2)])) if imax_t >= t0_use else 0
            pk_gfm_arr[t] = pk_gfm_val
            k_s1_arr[t] = k_s1_val

            if (
                float(gap_fm[imax_t]) > _EPS_TOL
                and pk_gfm_val >= 1.00 - _EPS_TOL
                and gms_t >= 0.15 - _EPS_TOL
                and np.isfinite(r2m_t)
                and r2m_t >= 0.96 - _EPS_TOL
                and k_s1_val >= K_STATE_STEADY_FLOW
                and body_atr_t >= 0.20 - _EPS_TOL
                and cpos_t >= 0.50 - _EPS_TOL
                and (sc_t - mf_t) > _EPS_TOL
            ):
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
        "pk_gfm": pk_gfm_arr,
        "fm_r2": fm_r2_arr,
        "k_s1": k_s1_arr,
        "body_atr": body_atr_arr,
        "wave_decay_flag": wave_decay_flag,
        "run_bars": run_bars,
    }
    cache[ck] = res
    return res


def scan_multi_ma_s_v2_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and compute dominant `(state, state_dir)` for v2."""
    pos = scan_multi_ma_s_v2_for_side(ctx, 1, triad=triad)
    neg = scan_multi_ma_s_v2_for_side(ctx, -1, triad=triad)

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


def evaluate_bar_multi_s_v2(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return purified multi-MA coupled S-curve v2 diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_multi_ma_s_v2_fsm(ctx, triad=triad)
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
        "pk_gfm": float(sub["pk_gfm"][idx]),
        "fm_r2": float(sub["fm_r2"][idx]),
        "k_s1": int(sub["k_s1"][idx]),
        "body_atr": float(sub["body_atr"][idx]),
        "wave_decay_flag": bool(sub["wave_decay_flag"][idx]),
        "run_bars": int(sub["run_bars"][idx]),
    }


def extract_coupled_s_v2_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_wave: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract all purified `MS3_S_TURN_CONFIRM` bars as structured diagnostic events."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_multi_ma_s_v2_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        idxs = np.where(sub["state"] == STATE_MS3_S_TURN_CONFIRM)[0]
        for idx in idxs:
            w = int(sub["coupled_wave_num"][idx])
            if max_wave is not None and w > int(max_wave):
                continue
            events.append(evaluate_bar_multi_s_v2(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_regime_gate_v2(
    triad: Sequence[int] | str = "10_20_35",
    allowed_states: Sequence[int] = (STATE_MS3_S_TURN_CONFIRM, STATE_MS4_EVOLVED_ORBIT),
    max_wave: int | None = None,
    require_slow_non_counter: bool = False,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for v2."""
    allowed = frozenset(int(x) for x in allowed_states)
    tr = _resolve_triad(triad)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_multi_s_v2(ctx, int(j), side=int(side), triad=tr)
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
    """Thin recipe hook returning precomputed purified multi-MA S-curve v2 FSM context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_multi_s_v2_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, tr[0], tr[1], tr[2]))
    scan_multi_ma_s_v2_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
