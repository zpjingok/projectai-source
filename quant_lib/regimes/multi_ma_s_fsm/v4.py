"""Geometry-Corrected Soft-Defect Full-Stack Multi-MA S-Curve FSM (`v4`, D-59 / D-75 / D-77 / D-78).

Why `v4` upgrades frozen `v3` (`41e7977db8da`) cleanly without altering `v1/v2/v3`:
  Real-market `KQ.i@DCE.jm 3m` paired scale-upgrade cases (`2026-11-26 09:45` and `14:39`) and
  `Gate-2` diagnostics exposed TWO geometric calibration flaws in `v3.0`:
    1. `D6_outer_stale` compared sqrt-inflated velocities `ut_o / ut_m = sqrt(po / pm) * (v_o / v_m)`,
       falsely triggering `D6` (`>= 0.85`) whenever raw `v_60 >= 0.491 * v_20` (a textbook `2:1`
       healthy fan on `10_20_35`!). `v4` replaces `uo_um` with raw geometric slope ratio `vo_vm`.
    2. `D2_mid_angle` imposed a fixed `0.65` floor on `ut_m` even in `8/8` aligned slow parallel
       channels (`S-0628`: `ut_m=0.54, ut_s=0.44`; `JM 3m 14:39`: `ut_m=0.59, ut_s=0.57`), causing
       false `T4_REJECT` when paired with `D6`. When `n_ma_pos >= 7` and `ut_s >= 0.40`, `v4` lowers
       the lower `D2` floor to `0.50` while preserving `0.65` everywhere else (`WB_LOSE3=0.48` kept).
    3. Exposes causal duration arrays (`t01_p`, `ma_run_p`, `t23_p`) for Gate-2 duration bounds audit.

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/exit, zero calendar/time):
  Base events: `(st_v2 == STATE_MS3_S_TURN_CONFIRM) & (w_v2 == 1)` from frozen `v2`.
  For any event index array `event_idxs`, `score_event_stack_v4(ctx, side, triad, event_idxs)` computes:
    - `vo_vm = (sgn * ko["v"][j]) / (sgn * km["v"][j])` if `(sgn * km["v"][j]) > 1e-9` else `0.0`.
    - `t01_p = (imax - t0) / pf`, `t23_p = (j - imax) / pf`,
      `ma_run_p = pos_streak_f[imax] / pf` where `pos_streak_f[i]` counts consecutive bars ending
      at `i` with `sgn * kf["v_tilde"] > 0.05`.
    - Defects `D1..D9` identical to `v3`, EXCEPT:
      * `D2`: `d2_lo_eff = 0.50` if `(n_ma_pos >= 7 and ut_s >= 0.40)` else `0.65`;
        triggers iff `ut_m < d2_lo_eff or ut_m >= 2.00`.
      * `D6`: triggers iff `np.isfinite(ut_o) and ut_o >= 0.15 and (sgn * km["v"][j]) > 1e-9 and vo_vm >= 0.85`.
    - Tiers: `1=T1_CORE (nd==0 & ma>=7)`, `2=T2_GOOD (nd==1 & ma>=7)`,
      `3=T3_WATCH (nd<=1 & ma<=6)`, `4=T4_REJECT (nd>=2)`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：修正 `v3` 中 `D6` 把外围大均线 `sqrt(po/pm)` 放大 `1.73~2.24` 倍导致的误杀、缓解 `7~8/8` 平行推进通道的 `D2` 悬崖，并因果记录启动推进时长（供策略时长筛查）。
  - 什么时候会判错：未触发 `v2 MS3 W1`（如中线早已走成平滑直线的“趋势中 S-curve”）不在本模块召回，由独立路由 `quant_lib.regimes.in_trend_s_fsm` 承接。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    CARRIER_NAMES,
    DEFAULT_TRIADS,
    SLOW_ALIGNED,
    SLOW_COUNTER,
    SLOW_NAMES,
    SLOW_NEUTRAL,
    STATE_CODE_TO_NAME,
    STATE_MS3_S_TURN_CONFIRM,
    SUBTYPE_NAMES,
    _resolve_triad,
)
from quant_lib.regimes.multi_ma_s_fsm.v2 import (
    precompute_multi_s_v2_context,
    scan_multi_ma_s_v2_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import (
    DEFECT_CN_NAMES,
    DEFECT_NAMES,
    TIER_CN_NAMES,
    TIER_NAMES,
    TIER_T0_NONE,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    TIER_T3_WATCH,
    TIER_T4_REJECT,
    V3_RULES,
    _resolve_outer_period,
    decode_defect_mask,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm

VERSION = "4.0.0-geom-slope-fullstack"

V4_RULES: Dict[str, Any] = {
    **V3_RULES,
    "d2_ut_m_lo_parallel": 0.50,
    "d2_parallel_ma_pos_min": 7,
    "d2_parallel_ut_s_min": 0.40,
    "d6_vo_vm_max": 0.85,
    "ma_run_ut_min": 0.05,
}


def score_event_stack_v4(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str,
    event_idxs: np.ndarray | Sequence[int],
) -> Dict[str, np.ndarray]:
    """Evaluate `v4` 9-defect bitmask, 8-MA alignment, durations, and tiers on `event_idxs`."""
    f, m, s_p = _resolve_triad(triad)
    po = _resolve_outer_period(f, m, s_p)
    n = int(ctx["n"])

    defect_mask = np.full(n, -1, dtype=np.int16)
    n_defects = np.full(n, -1, dtype=np.int8)
    n_ma_pos = np.full(n, -1, dtype=np.int8)
    wall_ahead = np.full(n, -1, dtype=np.int8)
    atr_comp_pre = np.full(n, np.nan, dtype=np.float64)
    er_pre80 = np.full(n, np.nan, dtype=np.float64)
    min_c_vs_mm = np.full(n, np.nan, dtype=np.float64)
    vo_vm = np.full(n, np.nan, dtype=np.float64)
    t01_p = np.full(n, np.nan, dtype=np.float64)
    t23_p = np.full(n, np.nan, dtype=np.float64)
    ma_run_p = np.full(n, np.nan, dtype=np.float64)
    tier = np.zeros(n, dtype=np.int8)
    charge_tag = np.full(n, -1, dtype=np.int8)

    ev_arr = np.asarray(event_idxs, dtype=np.int64)
    if len(ev_arr) == 0:
        return {
            "defect_mask": defect_mask,
            "n_defects": n_defects,
            "n_ma_pos": n_ma_pos,
            "wall_ahead": wall_ahead,
            "atr_comp_pre": atr_comp_pre,
            "er_pre80": er_pre80,
            "min_c_vs_mm": min_c_vs_mm,
            "vo_vm": vo_vm,
            "t01_p": t01_p,
            "t23_p": t23_p,
            "ma_run_p": ma_run_p,
            "tier": tier,
            "charge_tag": charge_tag,
        }

    stack_ps: Tuple[int, ...] = tuple(V4_RULES["stack_periods"])
    wall_ps: Tuple[int, ...] = tuple(V4_RULES["d8_wall_periods"])
    for p in set(stack_ps) | {f, m, s_p, po}:
        ensure_period(ctx, p)

    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]

    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    ks = ensure_period(ctx, s_p)
    ko = ensure_period(ctx, po)

    sf = scan_single_ma_s_fsm(ctx, f)[int(side)]
    sf_imax = sf["imax_idx"]
    sf_t0 = sf["t0_idx"]
    lnf = scan_ma_line(ctx, f)
    opp_ln = lnf["line_dn"] if int(side) == 1 else lnf["line_up"]

    sgn = float(side)
    kf_vt = kf["v_tilde"]
    kf_ma = kf["ma_rel"]
    km_vt = km["v_tilde"]
    km_v = km["v"]
    km_ma = km["ma_rel"]
    ks_vt = ks["v_tilde"]
    ks_ma = ks["ma_rel"]
    ko_vt = ko["v_tilde"]
    ko_v = ko["v"]

    pos_streak_f = np.zeros(n, dtype=np.int32)
    run_thr = float(V4_RULES["ma_run_ut_min"])
    cnt = 0
    for i in range(n):
        v_i = float(kf_vt[i])
        if np.isfinite(v_i) and (sgn * v_i) > run_thr:
            cnt += 1
        else:
            cnt = 0
        pos_streak_f[i] = cnt

    stack_vts = [ensure_period(ctx, p)["v_tilde"] for p in stack_ps]
    wall_pairs = [(ensure_period(ctx, mp)["ma_rel"], ensure_period(ctx, mp)["v_tilde"]) for mp in wall_ps]

    d1_min = float(V4_RULES["d1_ut_s_min"])
    d2_lo = float(V4_RULES["d2_ut_m_lo"])
    d2_lo_par = float(V4_RULES["d2_ut_m_lo_parallel"])
    d2_par_ma = int(V4_RULES["d2_parallel_ma_pos_min"])
    d2_par_uts = float(V4_RULES["d2_parallel_ut_s_min"])
    d2_hi = float(V4_RULES["d2_ut_m_hi"])
    d3_max = float(V4_RULES["d3_uf_um_max"])
    d4_min_uf = float(V4_RULES["d4_min_ut_f"])
    d4_ln_n = int(V4_RULES["d4_opp_line_n"])
    d5_t23 = float(V4_RULES["d5_t23_p_max"])
    d6_uo_min = float(V4_RULES["d6_ut_o_min"])
    d6_vo_ratio = float(V4_RULES["d6_vo_vm_max"])
    d7_gfm = float(V4_RULES["d7_g_fm_max"])
    d7_gms = float(V4_RULES["d7_g_ms_min"])
    d7_rsrm = float(V4_RULES["d7_rs_rm_max"])
    d8_lo = float(V4_RULES["d8_wall_lo_atr"])
    d8_hi = float(V4_RULES["d8_wall_hi_atr"])
    d8_ut = float(V4_RULES["d8_wall_ut_max"])
    d9_min_c = float(V4_RULES["d9_min_c_vs_mm_min"])
    st_ut_min = float(V4_RULES["stack_ut_min"])
    core_min = int(V4_RULES["core_ma_pos_min"])
    comp_max = float(V4_RULES["atr_comp_max"])

    for j_raw in ev_arr:
        j = int(j_raw)
        a = max(float(atr[j]), 1e-9)

        imax = int(sf_imax[j])
        if imax < 0 or imax >= j:
            imax = max(5, j - f)
        t0 = int(sf_t0[j])
        if t0 < 0 or t0 >= imax:
            t0 = max(1, imax - f)

        ut_f = float(sgn * kf_vt[j])
        ut_m = float(sgn * km_vt[j])
        ut_s = float(sgn * ks_vt[j])
        ut_o = float(sgn * ko_vt[j]) if np.isfinite(ko_vt[j]) else np.nan
        vm_raw = float(sgn * km_v[j])
        vo_raw = float(sgn * ko_v[j]) if np.isfinite(ko_v[j]) else np.nan

        j5 = max(0, j - 5)
        rm = float(sgn * (km_ma[j] - km_ma[j5]) / (5.0 * a)) if np.isfinite(km_ma[j5]) else 0.0
        rs = float(sgn * (ks_ma[j] - ks_ma[j5]) / (5.0 * a)) if np.isfinite(ks_ma[j5]) else 0.0
        rs_rm = rs / rm if abs(rm) > 1e-6 else 0.0
        uf_um = ut_f / ut_m if abs(ut_m) > 1e-6 else 0.0
        v_ratio_om = vo_raw / vm_raw if (np.isfinite(vo_raw) and vm_raw > 1e-9) else 0.0

        g_fm = float(sgn * (kf_ma[j] - km_ma[j]) / a)
        g_ms = float(sgn * (km_ma[j] - ks_ma[j]) / a)
        dut_s = ut_s - float(sgn * ks_vt[imax])
        t01_val = (imax - t0) / float(f)
        t23_val = (j - imax) / float(f)
        run_val = float(pos_streak_f[imax]) / float(f)

        n_opp_ln = int(np.sum(opp_ln[imax : j + 1]))
        min_ut_f = float(np.min(sgn * kf_vt[imax : j + 1]))

        if j > imax + 1:
            min_c_mm = float(np.min(sgn * (c_rel[imax + 1 : j] - km_ma[imax + 1 : j]) / a))
        else:
            min_c_mm = 0.5

        ma_pos_cnt = 0
        for vt in stack_vts:
            v = float(vt[j])
            if np.isfinite(v) and (sgn * v) > st_ut_min:
                ma_pos_cnt += 1

        has_wall = False
        cj = float(c_rel[j])
        for m_arr, v_arr in wall_pairs:
            mv = float(m_arr[j])
            vv = float(v_arr[j])
            if np.isfinite(mv) and np.isfinite(vv):
                ahead = sgn * (mv - cj) / a
                if d8_lo <= ahead <= d8_hi and (sgn * vv) < d8_ut:
                    has_wall = True
                    break

        p0_pre = max(0, t0 - 80)
        hi_pre = float(np.max(h_rel[p0_pre : t0 + 1]))
        lo_pre = float(np.min(l_rel[p0_pre : t0 + 1]))
        er80_val = abs(float(c_rel[t0] - c_rel[p0_pre])) / max(hi_pre - lo_pre, 1e-9)

        e_lo, e_hi = max(20, t0 - 80), max(21, t0 - 15)
        l_lo, l_hi = max(20, t0 - 15), t0 + 1
        if e_hi > e_lo and l_hi > l_lo:
            atr_early = float(np.mean(atr[e_lo:e_hi]))
            atr_late = float(np.mean(atr[l_lo:l_hi]))
            comp_val = atr_late / max(atr_early, 1e-9)
        else:
            comp_val = np.nan

        d2_lo_eff = d2_lo_par if (ma_pos_cnt >= d2_par_ma and ut_s >= d2_par_uts) else d2_lo

        mask = 0
        if ut_s < d1_min:
            mask |= 1 << 0
        if ut_m < d2_lo_eff or ut_m >= d2_hi:
            mask |= 1 << 1
        if uf_um >= d3_max:
            mask |= 1 << 2
        if min_ut_f < d4_min_uf or (n_opp_ln >= d4_ln_n and dut_s < 0.0):
            mask |= 1 << 3
        if t23_val > d5_t23:
            mask |= 1 << 4
        if np.isfinite(ut_o) and ut_o >= d6_uo_min and vm_raw > 1e-9 and v_ratio_om >= d6_vo_ratio:
            mask |= 1 << 5
        if g_fm < d7_gfm and g_ms >= d7_gms and rs_rm < d7_rsrm:
            mask |= 1 << 6
        if has_wall:
            mask |= 1 << 7
        if min_c_mm < d9_min_c:
            mask |= 1 << 8

        nd = int(mask.bit_count())
        if nd >= 2:
            t_val = TIER_T4_REJECT
        elif ma_pos_cnt < core_min:
            t_val = TIER_T3_WATCH
        elif nd == 0:
            t_val = TIER_T1_CORE
        else:
            t_val = TIER_T2_GOOD

        defect_mask[j] = mask
        n_defects[j] = nd
        n_ma_pos[j] = ma_pos_cnt
        wall_ahead[j] = 1 if has_wall else 0
        atr_comp_pre[j] = comp_val
        er_pre80[j] = er80_val
        min_c_vs_mm[j] = min_c_mm
        vo_vm[j] = v_ratio_om
        t01_p[j] = t01_val
        t23_p[j] = t23_val
        ma_run_p[j] = run_val
        tier[j] = t_val
        charge_tag[j] = 1 if (np.isfinite(comp_val) and comp_val < comp_max) else 0

    return {
        "defect_mask": defect_mask,
        "n_defects": n_defects,
        "n_ma_pos": n_ma_pos,
        "wall_ahead": wall_ahead,
        "atr_comp_pre": atr_comp_pre,
        "er_pre80": er_pre80,
        "min_c_vs_mm": min_c_vs_mm,
        "vo_vm": vo_vm,
        "t01_p": t01_p,
        "t23_p": t23_p,
        "ma_run_p": ma_run_p,
        "tier": tier,
        "charge_tag": charge_tag,
    }


def precompute_multi_s_v4_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Build causal context ensuring full 8-MA stack `(5..168)` plus `v2/v4` caches."""
    needed = tuple(sorted(set(int(p) for p in periods) | set(V4_RULES["stack_periods"]) | {3}))
    ctx = precompute_multi_s_v2_context(opens, highs, lows, closes, periods=needed)
    ctx.setdefault("multi_s_v4_fsm_cache", {})
    ctx["multi_s_v4_fsm_version"] = VERSION
    return ctx


def scan_multi_ma_s_v4_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan `v4` geometry-corrected soft-defect overlay on top of frozen `v2` per-side output."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "multi_s_v4_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    v2_base = scan_multi_ma_s_v2_for_side(ctx, int(side), triad=(f, m, s_p))
    out: Dict[str, np.ndarray] = dict(v2_base)
    event_idxs = np.where(
        (v2_base["state"] == STATE_MS3_S_TURN_CONFIRM) & (v2_base["coupled_wave_num"] == 1)
    )[0]
    scored = score_event_stack_v4(ctx, int(side), (f, m, s_p), event_idxs)
    out.update(scored)
    cache[ck] = out
    return out


def scan_multi_ma_s_v4_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and preserve dominant `(state, state_dir)`."""
    pos = scan_multi_ma_s_v4_for_side(ctx, 1, triad=triad)
    neg = scan_multi_ma_s_v4_for_side(ctx, -1, triad=triad)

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


def evaluate_bar_multi_s_v4(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return full-stack & geometry-corrected soft-defect multi-MA S-curve `v4` diagnostics."""
    idx = int(j)
    fsm = scan_multi_ma_s_v4_fsm(ctx, triad=triad)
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
    t_code = int(sub["tier"][idx])
    d_mask = int(sub["defect_mask"][idx])
    w_raw = int(sub["wall_ahead"][idx])
    c_raw = int(sub["charge_tag"][idx])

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
        "tier_code": t_code,
        "tier": TIER_NAMES.get(t_code, "T0_NONE"),
        "tier_cn": TIER_CN_NAMES.get(t_code, "非W1信号"),
        "defect_mask": d_mask,
        "defects": decode_defect_mask(d_mask),
        "n_defects": int(sub["n_defects"][idx]),
        "n_ma_pos": int(sub["n_ma_pos"][idx]),
        "wall_ahead": bool(w_raw == 1),
        "atr_comp_pre": float(sub["atr_comp_pre"][idx]),
        "er_pre80": float(sub["er_pre80"][idx]),
        "min_c_vs_mm": float(sub["min_c_vs_mm"][idx]),
        "vo_vm": float(sub["vo_vm"][idx]),
        "t01_p": float(sub["t01_p"][idx]),
        "t23_p": float(sub["t23_p"][idx]),
        "ma_run_p": float(sub["ma_run_p"][idx]),
        "charge_tag": bool(c_raw == 1),
    }


def extract_coupled_s_v4_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_tier: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract `v2 MS3 W1` events annotated with `v4` tiers, defects, and durations."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_multi_ma_s_v4_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        mask = (sub["state"] == STATE_MS3_S_TURN_CONFIRM) & (sub["coupled_wave_num"] == 1)
        if max_tier is not None:
            mask = mask & (sub["tier"] >= TIER_T1_CORE) & (sub["tier"] <= int(max_tier))
        for idx in np.where(mask)[0]:
            events.append(evaluate_bar_multi_s_v4(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_regime_gate_v4(
    triad: Sequence[int] | str = "10_20_35",
    max_tier: int = TIER_T2_GOOD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate requiring `v4` `W1` `tier <= max_tier`."""
    tr = _resolve_triad(triad)
    tier_cap = int(max_tier)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_multi_s_v4(ctx, int(j), side=int(side), triad=tr)
        tc = int(info["tier_code"])
        ok = (
            bool(info["is_confirm"])
            and int(info["coupled_wave_num"]) == 1
            and TIER_T1_CORE <= tc <= tier_cap
        )
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed geometry-corrected soft-defect multi-MA S `v4` context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_multi_s_v4_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, tr[0], tr[1], tr[2]))
    scan_multi_ma_s_v4_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
