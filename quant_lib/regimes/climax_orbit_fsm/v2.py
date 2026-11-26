"""Purified Pure-OHLC Climax Detachment vs Steady Orbit vs Shock-Gap FSM (`v2`, D-59 / D-75 / D-76 / D-77 / D-78).

Why `v2` replaces `v1` for Gate 1+2 purity (see `GATE12_AUDIT.md`):
  `v1` failed Gate 1+2 because 67.42% of `R3` triggers were 1-bar/gap shocks (`GapOr1BarShock`),
  65.58% occurred in immature trends (`age < 10`), and 17.30% were wick-only spikes (`de_wick_only`),
  making global `R3_Onset_All` continue MORE (`ret20=+0.146, Fat=21.1%`) than `R2_Orbit_Ctrl` (`+0.132, 13.5%`).

3 Candidate Formulations Compared before Choosing `V2-C`:
  - `V2-A` (Pure threshold bump `dc >= 4.0`, rejected): Gate 2 showed `dc >= 4.0` is MORE contaminated
    by gap breakouts (`ret20=+0.412/+0.431`), worsening false positives.
  - `V2-B` (Pure `trend_age >= p_m` filter without gap separation, rejected): Immature spikes still
    vanish into `R0/R1` unlabelled, and 1-bar overnight shocks inside mature trends still fire `R3`.
  - `V2-C` (Selected · `v2.0.0-climax-orbit-purified`): Explicit 5-state separation isolating
    `4: R4_SHOCK_GAP` from genuine multi-bar mature `3: R3_CLIMAX_DETACH`.

Exact Mathematical Formulation (pure continuous OHLC bar sequence, zero PnL/stop-loss,
zero `entries/`/`exits/`, zero calendar params, `p0 = closes[0]` origin shift):
  Shared causal arrays from `v1` / `ma_primitives`:
    - `sc = s * c_rel`, `so = s * o_rel`, `ext = h_rel if s==+1 else -l_rel`
    - `m3, mf, mm, ms` for `(3, p_f, p_m, p_s)` (default `(10, 20, 35)`), `atr_safe = max(atr, 1e-12)`
    - `dc_f = (sc - mf) / atr_safe`, `de_f = (ext - mf) / atr_safe`, `dc_m = (sc - mm) / atr_safe`
    - `vk2[t] = (sc[t] - sc[t-2]) / (2 * atr_safe[t])`, `vk3[t] = (sc[t] - sc[t-3]) / (3 * atr_safe[t])`
    - `vk_max[t] = max(vk2[t], vk3[t])`
  Additional purified kinematic variables:
    - `trend_age[t]`: consecutive causal bars up to `t` with `mf > mm` (0 when `mf <= mm`).
    - `gap_open_atr[t] = (so[t] - sc[t-1]) / atr_safe[t]`
    - `bar1_move[t] = (sc[t] - sc[t-1]) / atr_safe[t]`
    - `bar2_move[t] = (sc[t-1] - sc[t-2]) / atr_safe[t]`
    - `move3[t] = (sc[t] - sc[t-3]) / atr_safe[t]`
    - `bar1_share[t] = bar1_move[t] / max(move3[t], 1e-12)` if `bar1_move[t] > 0` else `0.0`
    - `is_gap_shock[t]`: `(abs(gap_open_atr[t]) >= 0.80) or (abs(gap_open_atr[t-1]) >= 0.80) or (bar1_share[t] >= 0.70)`

  5 Causal States (`int8 0..4`):
    - `3: R3_CLIMAX_DETACH` (Mature Multi-Bar Parabolic Climax):
      Enter when ALL hold:
        1. Maturity: `trend_age[t] >= p_m` (scale-invariant, e.g. `>= 20` bars for `10-20-35`);
        2. Multi-bar sustained push (NOT gap/1-bar shock): `not is_gap_shock[t]` and `bar1_move[t] >= 0.30`
           and `bar2_move[t] >= 0.30` and `vk3[t] >= 1.00`;
        3. Close-confirmed detachment (not wick-only): `dc_f[t] >= (3.15 if strict_silky_orbit[t] else 2.80)`.
      Hold/exit hysteresis identical to `v1`: persists until prior bar fired `climax_ma3_exit_sig` (`sc < m3`)
      or `dc_f[t] < 1.15`; emits `climax_opp_bar_sig` and `climax_ma3_exit_sig` inside `R3`.
    - `4: R4_SHOCK_GAP` (Isolated Gap / 1-Bar News Impulse / Immature Sudden Jump):
      When NOT entering/holding `R3`, AND either:
        `(vk_max[t] >= 1.05 and (dc_f[t] >= dc_thr or de_f[t] >= de_thr))`
        OR `(abs(gap_open_atr[t]) >= 1.00 and dc_f[t] >= 2.50)`.
      Tagged instantaneously without triggering `climax_ma3_exit_sig` so shock breakouts do not masquerade
      as mature parabolic exhaustion.
    - `2: R2_STEADY_ORBIT`, `1: R1_LAUNCH_OR_STEP`, `0: R0_NEUTRAL_OR_CHOP`:
      Identical to `v1` (with `can_hold_orbit` preserved across returning silky `R3` or brief `R4` if `orbit_hold` holds).

Plain-Chinese meaning & failure boundary:
  - 在看什么：把“真正走成熟后的多棒连续加速离轨（`R3_CLIMAX_DETACH`）”与“刚起步的跳空/单根消息脉冲（`R4_SHOCK_GAP`）”、“稳态缓慢推动轨道（`R2_STEADY_ORBIT`）”彻底分家。
  - 怎么算：`R3` 要求均线已多头/空头排列满 `p_m` 根（默认 20 根）且连续 2~3 根合力推升（单根贡献不超过 70%、前两棒无 >=0.8 ATR 跳空）、收盘真把 `MA10` 甩开；跳空或刚起势的急冲归进 `R4`，不再误贴“爆冲耗竭”标签。
  - 什么时候会判错：如果某波真耗竭在 `trend_age < p_m` 的急V反里出现，`v2` 会先归进 `R4` 而非 `R3`；需待闸门 2 体检验证分界线是否清晰。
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

VERSION = "2.0.0-climax-orbit-purified"

STATE_R0_NEUTRAL_OR_CHOP = 0
STATE_R1_LAUNCH_OR_STEP = 1
STATE_R2_STEADY_ORBIT = 2
STATE_R3_CLIMAX_DETACH = 3
STATE_R4_SHOCK_GAP = 4

CLIMAX_ORBIT_V2_STATES: Tuple[str, ...] = (
    "R0_NEUTRAL_OR_CHOP",
    "R1_LAUNCH_OR_STEP",
    "R2_STEADY_ORBIT",
    "R3_CLIMAX_DETACH",
    "R4_SHOCK_GAP",
)
STATE_CODE_TO_NAME_V2: Dict[int, str] = {idx: name for idx, name in enumerate(CLIMAX_ORBIT_V2_STATES)}

DEFAULT_TRIAD: Tuple[int, int, int] = (10, 20, 35)
_EPS_TOL = 1e-11


def _normalize_triad(triad: Sequence[int]) -> Tuple[int, int, int]:
    if len(triad) != 3:
        raise ValueError(f"triad must have 3 integer periods, got {triad!r}")
    pf, pm, ps = (int(triad[0]), int(triad[1]), int(triad[2]))
    if not (3 <= pf < pm < ps):
        raise ValueError(f"triad must satisfy 3 <= pf < pm < ps, got {(pf, pm, ps)!r}")
    return pf, pm, ps


def precompute_climax_orbit_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, Any]:
    """Build strictly causal `ma_primitives` context for climax_orbit_fsm v2."""
    pf, pm, ps = _normalize_triad(triad)
    ctx = precompute_ma_primitives_context(
        opens, highs, lows, closes, periods=(3, pf, pm, ps)
    )
    ctx.setdefault("ma_fluency_cache", {})
    ctx.setdefault("climax_orbit_v2_cache", {})
    ctx["climax_orbit_v2_version"] = VERSION
    return ctx


def scan_climax_orbit_v2_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, np.ndarray]:
    """Scan causal 5-state climax/orbit/shock FSM (`v2`) for a single direction."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    pf, pm, ps = _normalize_triad(triad)
    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "climax_orbit_v2_cache", {}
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
    gap_open_atr = np.full(n, np.nan, dtype=np.float64)
    bar1_move = np.full(n, np.nan, dtype=np.float64)
    bar2_move = np.full(n, np.nan, dtype=np.float64)
    move3 = np.full(n, np.nan, dtype=np.float64)
    bar1_share = np.zeros(n, dtype=np.float64)

    if n > 1:
        gap_open_atr[1:] = (so[1:] - sc[:-1]) / atr_safe[1:]
        bar1_move[1:] = (sc[1:] - sc[:-1]) / atr_safe[1:]
    if n > 2:
        vk2[2:] = (sc[2:] - sc[:-2]) / (2.0 * atr_safe[2:])
        bar2_move[2:] = (sc[1:-1] - sc[:-2]) / atr_safe[2:]
    if n > 3:
        vk3[3:] = (sc[3:] - sc[:-3]) / (3.0 * atr_safe[3:])
        move3[3:] = (sc[3:] - sc[:-3]) / atr_safe[3:]
        pos_b1 = np.isfinite(bar1_move[3:]) & (bar1_move[3:] > 0.0) & np.isfinite(move3[3:])
        sh_slice = np.zeros(n - 3, dtype=np.float64)
        sh_slice[pos_b1] = bar1_move[3:][pos_b1] / np.maximum(move3[3:][pos_b1], 1e-12)
        bar1_share[3:] = sh_slice

    vk_max = np.fmax(vk2, vk3)

    trend_age = np.zeros(n, dtype=np.int32)
    age = 0
    for idx in range(pm, n):
        if np.isfinite(mf[idx]) and np.isfinite(mm[idx]) and (mf[idx] > mm[idx]):
            age += 1
        else:
            age = 0
        trend_age[idx] = age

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
    shock_flag = np.zeros(n, dtype=bool)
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
        vk3_t = float(vk3[t])
        vtf_t = float(vtf[t])
        vtm_t = float(vtm[t])
        vts_t = float(vts[t])
        m3_t = float(m3[t])
        mf_t = float(mf[t])
        mm_t = float(mm[t])
        ms_t = float(ms[t])
        gap_t = float(gap_open_atr[t])
        gap_prev_t = float(gap_open_atr[t - 1])
        b1_t = float(bar1_move[t])
        b2_t = float(bar2_move[t])
        sh1_t = float(bar1_share[t])
        age_t = int(trend_age[t])

        if not (
            np.isfinite(a_t)
            and a_t > 0.0
            and np.isfinite(dc_f_t)
            and np.isfinite(de_f_t)
            and np.isfinite(dc_m_t)
            and np.isfinite(vk_t)
            and np.isfinite(vk3_t)
            and np.isfinite(vtf_t)
            and np.isfinite(vtm_t)
            and np.isfinite(vts_t)
            and np.isfinite(m3_t)
            and np.isfinite(gap_t)
            and np.isfinite(gap_prev_t)
            and np.isfinite(b1_t)
            and np.isfinite(b2_t)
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

        is_gap_shock = (
            (abs(gap_t) >= 0.80 - _EPS_TOL)
            or (abs(gap_prev_t) >= 0.80 - _EPS_TOL)
            or (sh1_t >= 0.70 - _EPS_TOL)
        )
        is_multibar_mature = (
            (age_t >= pm)
            and (not is_gap_shock)
            and (b1_t >= 0.30 - _EPS_TOL)
            and (b2_t >= 0.30 - _EPS_TOL)
            and (vk3_t >= 1.00 - _EPS_TOL)
        )
        is_climax_enter = is_multibar_mature and (dc_f_t >= dc_thr - _EPS_TOL)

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
            is_shock_gap = (
                (vk_t >= 1.05 - _EPS_TOL)
                and ((dc_f_t >= dc_thr - _EPS_TOL) or (de_f_t >= de_thr - _EPS_TOL))
            ) or ((abs(gap_t) >= 1.00 - _EPS_TOL) and (dc_f_t >= 2.50 - _EPS_TOL))
            if is_shock_gap:
                next_state = STATE_R4_SHOCK_GAP
                shock_flag[t] = True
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
        "trend_age": trend_age,
        "gap_open_atr": gap_open_atr,
        "bar1_move": bar1_move,
        "bar2_move": bar2_move,
        "bar1_share": bar1_share,
        "strict_silky_orbit": strict_silky_orbit,
        "climax_onset": climax_onset,
        "climax_was_silky": climax_was_silky,
        "climax_opp_bar_sig": climax_opp_bar_sig,
        "climax_ma3_exit_sig": climax_ma3_exit_sig,
        "shock_flag": shock_flag,
        "run_bars": run_bars,
    }
    cache[ck] = res
    return res


def scan_climax_orbit_v2_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and compute unified dominant `(state, state_dir)`."""
    pos = scan_climax_orbit_v2_for_side(ctx, 1, triad=triad)
    neg = scan_climax_orbit_v2_for_side(ctx, -1, triad=triad)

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


def evaluate_bar_climax_orbit_v2(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Dict[str, Any]:
    """Return causal climax-vs-orbit v2 diagnostics at bar index `j`."""
    idx = int(j)
    fsm = scan_climax_orbit_v2_fsm(ctx, triad=triad)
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
        "state": STATE_CODE_TO_NAME_V2[st_code],
        "run_bars": int(sub["run_bars"][idx]),
        "trend_age": int(sub["trend_age"][idx]),
        "dc_f": float(sub["dc_f"][idx]),
        "de_f": float(sub["de_f"][idx]),
        "dc_m": float(sub["dc_m"][idx]),
        "vk_max": float(sub["vk_max"][idx]),
        "vk3": float(sub["vk3"][idx]),
        "gap_open_atr": float(sub["gap_open_atr"][idx]),
        "bar1_share": float(sub["bar1_share"][idx]),
        "strict_silky_orbit": bool(sub["strict_silky_orbit"][idx]),
        "climax_onset": bool(sub["climax_onset"][idx]),
        "climax_was_silky": bool(sub["climax_was_silky"][idx]),
        "climax_opp_bar_sig": bool(sub["climax_opp_bar_sig"][idx]),
        "climax_ma3_exit_sig": bool(sub["climax_ma3_exit_sig"][idx]),
        "shock_flag": bool(sub["shock_flag"][idx]),
    }


def make_regime_gate_v2(
    allowed_states: Sequence[int] = (STATE_R1_LAUNCH_OR_STEP, STATE_R2_STEADY_ORBIT),
    forbid_climax: bool = False,
    forbid_shock: bool = False,
    triad: Sequence[int] = DEFAULT_TRIAD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for v2."""
    allowed = frozenset(int(x) for x in allowed_states)
    tr = _normalize_triad(triad)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_climax_orbit_v2(ctx, int(j), side=int(side), triad=tr)
        st = int(info["state_code"])
        ok = st in allowed
        if forbid_climax and st == STATE_R3_CLIMAX_DETACH:
            ok = False
        if forbid_shock and st == STATE_R4_SHOCK_GAP:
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
    """Thin recipe hook returning precomputed climax/orbit v2 context from completed OHLC bars."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_climax_orbit_v2_context(o, h, l, c, triad=triad)
    scan_climax_orbit_v2_fsm(ctx, triad=triad)
    ctx["ready"] = True
    return ctx
