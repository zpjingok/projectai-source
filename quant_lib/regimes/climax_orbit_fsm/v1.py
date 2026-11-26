"""Decoupled Pure-OHLC Climax Detachment vs Steady Orbit Trajectory State Machine (`v1`, D-59 / D-75 / D-76 / D-77).

Exact Mathematical Formulation (pure continuous OHLC bar sequence, zero PnL/stop-loss coupling,
zero `entries/` or `exits/` imports, zero calendar-time parameters, `p0 = closes[0]` origin shift):

  1. Shared Causal Coordinates (`quant_lib.regimes.ma_primitives`):
     - Origin-shifted arrays `o_rel, h_rel, l_rel, c_rel` (`p0 = closes[0]`) & causal Wilder `ATR(14)`.
     - Causal `SMA_p` & scale-invariant velocity `v_tilde_p = sqrt(p) * (SMA_p(t) - SMA_p(t-1)) / ATR_14(t)`
       for periods `(3, p_f, p_m, p_s)` (default triad `(10, 20, 35)`).
     - Directional projection for `side in (+1, -1)` (`s = float(side)`):
       `sc = s * c_rel`, `so = s * o_rel`, `ext = h_rel if side == 1 else -l_rel`,
       `m3 = s * ma_rel[3]`, `mf = s * ma_rel[p_f]`, `mm = s * ma_rel[p_m]`, `ms = s * ma_rel[p_s]`,
       `vtf = s * v_tilde[p_f]`, `vtm = s * v_tilde[p_m]`, `vts = s * v_tilde[p_s]`.

  2. Dimensionless Kinematic Features (`atr_safe = max(atr, 1e-12)`):
     - Fast-carrier detachment:
       `dc_f[t] = (sc[t] - mf[t]) / atr_safe[t]`
       `de_f[t] = (ext[t] - mf[t]) / atr_safe[t]`
     - Mid-carrier & spread alignment:
       `dc_m[t] = (sc[t] - mm[t]) / atr_safe[t]`
       `gap_ms[t] = (mm[t] - ms[t]) / atr_safe[t]`
     - Multi-bar K-line chord velocity (ATR / bar):
       `vk2[t] = (sc[t] - sc[t-2]) / (2.0 * atr_safe[t])`
       `vk3[t] = (sc[t] - sc[t-3]) / (3.0 * atr_safe[t])`
       `vk_max[t] = max(vk2[t], vk3[t])`
     - Carrier orbit smoothness from `quant_lib.regimes.flow_fluency.ma_fluency` (`M2_SMOOTH_CURVE`, `M3_SILKY_TREND`):
       `strict_silky_orbit[t] = (mf > mm) & (mm > ms) & (gap_ms >= 0.15) & (M_m == M3 & dir_m == side) & (M_s == M3 & dir_s == side)`
       `smooth_orbit_ready[t] = (mf > mm) & (mm > ms) & (gap_ms >= 0.10) & (M_m >= M2 & dir_m == side & vtm >= 0.30) & (M_s >= M2 & dir_s == side & vts >= 0.20)`

  3. Single-Pass Causal 4-State Hysteresis FSM (`CLIMAX_ORBIT_STATES`, `int8 0..3`):
     - `3: R3_CLIMAX_DETACH` (爆拉/爆跌离轨):
       - Enter when `vk_max[t] >= 1.05` AND:
         * `(dc_f[t] >= 3.15 or de_f[t] >= 3.55)` if `strict_silky_orbit[t]` is True;
         * `(dc_f[t] >= 2.80 or de_f[t] >= 3.20)` otherwise.
       - Once active, persists until EITHER the prior bar already fired `climax_ma3_exit_sig`
         OR `dc_f[t] < 1.15` (snapback cooled near `MA_f`), unless re-triggered by a new climax onset.
       - Inside `R3_CLIMAX_DETACH`, emits two pure kinematic flags (zero PnL dependency):
         * `climax_opp_bar_sig[t]`: `(sc[t] - so[t]) < 0` (opposite candle body);
         * `climax_ma3_exit_sig[t]`: `(sc[t] - m3[t]) < 0` (close crossed back across `MA3`), which arms
           end-of-episode disarm for `t + 1`.
     - `2: R2_STEADY_ORBIT` (慢推/阶梯 `S→MA轨道`):
       - Enter when not in `R3` and `smooth_orbit_ready[t]` and `dc_f[t] >= -0.80`;
       - Hold when `(prev_state == R2_STEADY_ORBIT or returning from silky R3 episode)` AND
         `(mm[t] > ms[t]) & (vtm[t] >= 0.15) & (vts[t] >= 0.15) & (dc_m[t] >= -0.35)`.
     - `1: R1_LAUNCH_OR_STEP` (起步/阶梯回踩推动):
       - Else if `((mf[t] > mm[t]) and (vtm[t] > 0.0))` or `((vtf[t] >= 0.25) and (vtm[t] >= 0.10))`.
     - `0: R0_NEUTRAL_OR_CHOP` (中性/震荡).

Plain-Chinese meaning & failure boundary:
  - 在看什么：专门分辨趋势行进中的两种截然不同的流速状态——“K 线高速冲刺并大幅甩开 `MA10` 的爆拉/爆跌离轨期（`R3_CLIMAX_DETACH`）” vs “斜率温和、`MA20/35` 丝滑排列推进的慢推/阶梯轨道期（`R2_STEADY_ORBIT`）”。
  - 怎么算：纯连续 OHLC 棒序下，用 `2~3` 根 K 线推进速度 `vk_max` 与收盘/极值偏离 `MA10` 的 ATR 倍数抓爆拉/爆跌离轨，并用迟滞追踪直到收盘穿回 `MA3` 或乖离回落至 `1.15 ATR` 以下；若 `MA20/35` 已呈丝滑轨道排列则适当抬高离轨门槛防止误杀稳态主升浪。
  - 什么时候会判错：遇到单根极端跳空缺口导致 `vk_max` 瞬间暴冲但后续直接沿着缺口走平而非回抽时，可能触发 `R3`；若大级别持续慢阴无加速推进但 `MA20/35` 斜率未达 `0.20` 门槛，会停在 `R1_LAUNCH_OR_STEP` 而不是 `R2_STEADY_ORBIT`。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.flow_fluency.ma_fluency import (
    M_STATE_SILKY_TREND,
    M_STATE_SMOOTH_CURVE,
    scan_ma_fluency,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-climax-orbit"

STATE_R0_NEUTRAL_OR_CHOP = 0
STATE_R1_LAUNCH_OR_STEP = 1
STATE_R2_STEADY_ORBIT = 2
STATE_R3_CLIMAX_DETACH = 3

CLIMAX_ORBIT_STATES: Tuple[str, ...] = (
    "R0_NEUTRAL_OR_CHOP",
    "R1_LAUNCH_OR_STEP",
    "R2_STEADY_ORBIT",
    "R3_CLIMAX_DETACH",
)
STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(CLIMAX_ORBIT_STATES)}

DEFAULT_TRIAD: Tuple[int, int, int] = (10, 20, 35)
_EPS_TOL = 1e-11


def _normalize_triad(triad: Sequence[int]) -> Tuple[int, int, int]:
    if len(triad) != 3:
        raise ValueError(f"triad must have 3 integer periods, got {triad!r}")
    pf, pm, ps = (int(triad[0]), int(triad[1]), int(triad[2]))
    if not (3 <= pf < pm < ps):
        raise ValueError(f"triad must satisfy 3 <= pf < pm < ps, got {(pf, pm, ps)!r}")
    return pf, pm, ps


def precompute_climax_orbit_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, Any]:
    """Build strictly causal `ma_primitives` context and attach climax/orbit caches."""
    pf, pm, ps = _normalize_triad(triad)
    ctx = precompute_ma_primitives_context(
        opens, highs, lows, closes, periods=(3, pf, pm, ps)
    )
    ctx.setdefault("ma_fluency_cache", {})
    ctx.setdefault("climax_orbit_cache", {})
    ctx["climax_orbit_version"] = VERSION
    return ctx


def scan_climax_orbit_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, np.ndarray]:
    """Scan causal 4-state climax-detachment vs steady-orbit FSM for a single direction."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    pf, pm, ps = _normalize_triad(triad)
    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "climax_orbit_cache", {}
    )
    ck = ((pf, pm, ps), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    ctx.setdefault("ma_fluency_cache", {})
    n = int(ctx["n"])
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]

    k3 = ensure_period(ctx, 3)
    kf = ensure_period(ctx, pf)
    km = ensure_period(ctx, pm)
    ks = ensure_period(ctx, ps)

    mf_m = scan_ma_fluency(ctx, pm)
    mf_s = scan_ma_fluency(ctx, ps)

    s = float(side)
    sc = s * c_rel
    so = s * o_rel
    ext = h_rel if side == 1 else -l_rel

    m3 = s * k3["ma_rel"]
    mf = s * kf["ma_rel"]
    mm = s * km["ma_rel"]
    ms = s * ks["ma_rel"]
    vtf = s * kf["v_tilde"]
    vtm = s * km["v_tilde"]
    vts = s * ks["v_tilde"]

    atr_safe = np.maximum(atr, 1e-12)
    dc_f = (sc - mf) / atr_safe
    de_f = (ext - mf) / atr_safe
    dc_m = (sc - mm) / atr_safe
    gap_ms = (mm - ms) / atr_safe

    vk2 = np.full(n, np.nan, dtype=np.float64)
    vk3 = np.full(n, np.nan, dtype=np.float64)
    if n > 2:
        vk2[2:] = (sc[2:] - sc[:-2]) / (2.0 * atr_safe[2:])
    if n > 3:
        vk3[3:] = (sc[3:] - sc[:-3]) / (3.0 * atr_safe[3:])
    vk_max = np.fmax(vk2, vk3)

    strict_silky_orbit = (
        np.isfinite(mf)
        & np.isfinite(mm)
        & np.isfinite(ms)
        & np.isfinite(gap_ms)
        & (mf > mm)
        & (mm > ms)
        & (gap_ms >= 0.15 - _EPS_TOL)
        & (mf_m["state"] == M_STATE_SILKY_TREND)
        & (mf_m["state_dir"] == side)
        & (mf_s["state"] == M_STATE_SILKY_TREND)
        & (mf_s["state_dir"] == side)
    )
    smooth_orbit_ready = (
        np.isfinite(mf)
        & np.isfinite(mm)
        & np.isfinite(ms)
        & np.isfinite(gap_ms)
        & np.isfinite(vtm)
        & np.isfinite(vts)
        & (mf > mm)
        & (mm > ms)
        & (gap_ms >= 0.10 - _EPS_TOL)
        & (mf_m["state"] >= M_STATE_SMOOTH_CURVE)
        & (mf_m["state_dir"] == side)
        & (vtm >= 0.30 - _EPS_TOL)
        & (mf_s["state"] >= M_STATE_SMOOTH_CURVE)
        & (mf_s["state_dir"] == side)
        & (vts >= 0.20 - _EPS_TOL)
    )

    state = np.zeros(n, dtype=np.int8)
    climax_onset = np.zeros(n, dtype=bool)
    climax_was_silky = np.zeros(n, dtype=bool)
    climax_opp_bar_sig = np.zeros(n, dtype=bool)
    climax_ma3_exit_sig = np.zeros(n, dtype=bool)
    run_bars = np.zeros(n, dtype=np.int32)

    start_i = max(ps, 14)
    prev_state = STATE_R0_NEUTRAL_OR_CHOP
    cur_run = 0
    climax_ep_active = False
    ep_crossed_ma3 = False
    ep_was_silky = False

    for t in range(start_i, n):
        a_t = float(atr[t])
        dc_f_t = float(dc_f[t])
        de_f_t = float(de_f[t])
        dc_m_t = float(dc_m[t])
        vk_t = float(vk_max[t])
        vtf_t = float(vtf[t])
        vtm_t = float(vtm[t])
        vts_t = float(vts[t])
        m3_t = float(m3[t])
        mf_t = float(mf[t])
        mm_t = float(mm[t])
        ms_t = float(ms[t])

        if not (
            np.isfinite(a_t)
            and a_t > 0.0
            and np.isfinite(dc_f_t)
            and np.isfinite(de_f_t)
            and np.isfinite(dc_m_t)
            and np.isfinite(vk_t)
            and np.isfinite(vtf_t)
            and np.isfinite(vtm_t)
            and np.isfinite(vts_t)
            and np.isfinite(m3_t)
        ):
            prev_state = STATE_R0_NEUTRAL_OR_CHOP
            cur_run = 0
            climax_ep_active = False
            ep_crossed_ma3 = False
            ep_was_silky = False
            continue

        is_silky_t = bool(strict_silky_orbit[t])
        dc_thr = 3.15 if is_silky_t else 2.80
        de_thr = 3.55 if is_silky_t else 3.20
        is_climax_enter = (vk_t >= 1.05 - _EPS_TOL) and (
            (dc_f_t >= dc_thr - _EPS_TOL) or (de_f_t >= de_thr - _EPS_TOL)
        )

        returned_from_silky_r3 = False
        if is_climax_enter:
            climax_onset[t] = True
            if not climax_ep_active:
                ep_was_silky = is_silky_t
            climax_ep_active = True
            ep_crossed_ma3 = False
        elif climax_ep_active:
            if ep_crossed_ma3 or (dc_f_t < 1.15 - _EPS_TOL):
                returned_from_silky_r3 = ep_was_silky
                climax_ep_active = False
                ep_crossed_ma3 = False

        if climax_ep_active:
            next_state = STATE_R3_CLIMAX_DETACH
            climax_was_silky[t] = ep_was_silky
            if (float(sc[t]) - float(so[t])) < -_EPS_TOL:
                climax_opp_bar_sig[t] = True
            if (float(sc[t]) - m3_t) < -_EPS_TOL:
                climax_ma3_exit_sig[t] = True
                ep_crossed_ma3 = True
        else:
            can_hold_orbit = (prev_state == STATE_R2_STEADY_ORBIT) or returned_from_silky_r3
            orbit_enter = bool(smooth_orbit_ready[t]) and (dc_f_t >= -0.80 - _EPS_TOL)
            orbit_hold = (
                can_hold_orbit
                and (mm_t > ms_t)
                and (vtm_t >= 0.15 - _EPS_TOL)
                and (vts_t >= 0.15 - _EPS_TOL)
                and (dc_m_t >= -0.35 - _EPS_TOL)
            )
            if orbit_enter or orbit_hold:
                next_state = STATE_R2_STEADY_ORBIT
            elif ((mf_t > mm_t) and (vtm_t > 0.0)) or (
                (vtf_t >= 0.25 - _EPS_TOL) and (vtm_t >= 0.10 - _EPS_TOL)
            ):
                next_state = STATE_R1_LAUNCH_OR_STEP
            else:
                next_state = STATE_R0_NEUTRAL_OR_CHOP

        cur_run = (cur_run + 1) if (next_state == prev_state) else 1
        state[t] = next_state
        run_bars[t] = cur_run
        prev_state = next_state

    res = {
        "state": state,
        "dc_f": dc_f,
        "de_f": de_f,
        "dc_m": dc_m,
        "gap_ms": gap_ms,
        "vk2": vk2,
        "vk3": vk3,
        "vk_max": vk_max,
        "strict_silky_orbit": strict_silky_orbit,
        "climax_onset": climax_onset,
        "climax_was_silky": climax_was_silky,
        "climax_opp_bar_sig": climax_opp_bar_sig,
        "climax_ma3_exit_sig": climax_ma3_exit_sig,
        "run_bars": run_bars,
    }
    cache[ck] = res
    return res


def scan_climax_orbit_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and compute unified dominant `(state, state_dir)`."""
    pos = scan_climax_orbit_for_side(ctx, 1, triad=triad)
    neg = scan_climax_orbit_for_side(ctx, -1, triad=triad)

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
        tie_pos = tie_active & (pos["dc_f"] >= neg["dc_f"])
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


def evaluate_bar_climax_orbit(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, Any]:
    """Return causal climax-vs-orbit diagnostics at bar index `j`."""
    idx = int(j)
    fsm = scan_climax_orbit_fsm(ctx, triad=triad)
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
    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME[st_code],
        "run_bars": int(sub["run_bars"][idx]),
        "dc_f": float(sub["dc_f"][idx]),
        "de_f": float(sub["de_f"][idx]),
        "dc_m": float(sub["dc_m"][idx]),
        "vk_max": float(sub["vk_max"][idx]),
        "strict_silky_orbit": bool(sub["strict_silky_orbit"][idx]),
        "climax_onset": bool(sub["climax_onset"][idx]),
        "climax_was_silky": bool(sub["climax_was_silky"][idx]),
        "climax_opp_bar_sig": bool(sub["climax_opp_bar_sig"][idx]),
        "climax_ma3_exit_sig": bool(sub["climax_ma3_exit_sig"][idx]),
    }


def make_regime_gate(
    allowed_states: Sequence[int] = (STATE_R1_LAUNCH_OR_STEP, STATE_R2_STEADY_ORBIT),
    forbid_climax: bool = False,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for strategy recipes."""
    allowed = frozenset(int(x) for x in allowed_states)
    tr = _normalize_triad(triad)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_climax_orbit(ctx, int(j), side=int(side), triad=tr)
        st = int(info["state_code"])
        ok = st in allowed
        if forbid_climax and st == STATE_R3_CLIMAX_DETACH:
            ok = False
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed climax/orbit context from completed OHLC bars."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_climax_orbit_context(o, h, l, c, triad=triad)
    scan_climax_orbit_fsm(ctx, triad=triad)
    ctx["ready"] = True
    return ctx
