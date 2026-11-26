"""Independent Mature In-Trend Multi-MA S-Curve FSM (`v1`, Route C · D-59 / D-75 / D-77 / D-78).

Why a separate route (`in_trend_s_fsm/v1`) instead of mutating frozen `multi_ma_s_fsm/v2..v4`:
  `multi_ma_s_fsm/v2..v4` enforces `is_a2l_m == True` on local middle MA `m` (capturing Wave-1 /
  recent bend-to-straight curves). Once a trend matures (`KQ.i@DCE.jm 5m 2026-11-24 22:55`), local
  `MA10` is ALREADY a silky straight line (`is_line_m=True, R2=0.998`, `is_a2l_m=False`), while
  `ARC_TO_LINE` has migrated outward to slow/macro MAs (`MA300 = 30m MA50`). This module catches
  those mature in-trend relay S-curves with STRICT ZERO same-(triad, bar) overlap vs `v2..v4`.

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/exit, zero calendar/time):
  Reuses frozen `multi_ma_s_fsm/v1`, `single_ma_s_fsm/v1`, `ma_primitives`, `flow_fluency`,
  and shared stack scorer `score_event_stack_v4` (`quant_lib/regimes/multi_ma_s_fsm/v4.py`).
  For triad `(f, m, s)` (default `5_10_20 / 10_20_35 / 20_35_60`) and `side in {+1, -1}` at bar `t`:
    `STATE_IT3_CONFIRM (3)` triggers iff ALL of the following hold:
      1. Coupling lock: `v1_base["state"][t] == STATE_MS3_S_TURN_CONFIRM` and
         `1 <= int(v1_base["coupled_wave_num"][t]) <= 2`.
      2. Disjoint straight middle carrier: `bool(is_line_m[t]) and (not bool(is_a2l_m[t]))` and
         `fl_m["r2_quad"][t] >= 0.96`.
      3. Mature parallel slow corridor (rejects nested premature traps where mid accelerates away
         from slow, e.g. `JM 3m 09:30 vm/vs=1.62`):
         `(bool(is_line_s[t]) or bool(is_a2l_s[t]))`, `gap_ms[t] >= 0.30`,
         `vs_raw = sgn * ks["v"][t] > 1e-9`, and `vm_vs = (sgn * km["v"][t]) / vs_raw <= 1.40`.
      4. Real Stage-1 fast-mid pocket & pullback return (rejects high mid-air stalls):
         `pk_gfm = max(gap_fm[t0 : imin + 1]) >= 0.95` and
         `(gap_fm[t] <= 0.45 or gap_fm[t] <= 0.45 * pk_gfm)`.
      5. Stage-1 bare K-line flow & directional trigger confirmation:
         `max(fl_k["state"][t0 : min(n, imax + 2)]) >= K_STATE_STEADY_FLOW (2)`,
         `body_atr >= 0.20`, `cpos >= 0.50`, and `(sc[t] - mf[t]) > 0.0`.
  Matched confirm bars are then scored by shared `score_event_stack_v4` for `D1..D9` (with `vo_vm`),
  `n_ma_pos` (`5..168`), `tier` (`T1_CORE..T4_REJECT`), `charge_tag`, and durations.

Plain-Chinese meaning & failure boundary:
  - 在看什么：专抓中线早已走成平滑直线（不再处于 `ARC_TO_LINE` 新弯期）、慢线平行托底且尚未加速劈叉（`vm/vs <= 1.40`）、快线完成一轮顺畅拉升并回踩收口再拐头的“趋势中 S-curve”。与首波版 `v2/v4` 在同三线组同一根 K 上严格零重叠。
  - 什么时候会判错：如果外围 `MA60~300` 已处末期高潮减速却尚未破坏中慢线结构，`T1+T2` 仍依赖 `n_ma_pos >= 7` 及外层状态机限制鱼尾追高。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.flow_fluency.kline_fluency import K_STATE_STEADY_FLOW, scan_kline_fluency
from quant_lib.regimes.flow_fluency.ma_fluency import scan_ma_fluency
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    DEFAULT_TRIADS,
    STATE_MS3_S_TURN_CONFIRM,
    SUBTYPE_NAMES,
    _resolve_triad,
    precompute_multi_s_context,
    scan_multi_ma_s_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import (
    TIER_CN_NAMES,
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    decode_defect_mask,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    V4_RULES,
    score_event_stack_v4,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm

VERSION = "1.0.0-in-trend-s-fsm"
_EPS_TOL = 1e-11

STATE_IT0_IDLE = 0
STATE_IT3_CONFIRM = 3

STATE_CODE_TO_NAME: Dict[int, str] = {
    STATE_IT0_IDLE: "IT0_IDLE",
    STATE_IT3_CONFIRM: "IT3_IN_TREND_CONFIRM",
}

IN_TREND_RULES: Dict[str, Any] = {
    "max_wave_num": 2,
    "r2_quad_min": 0.96,
    "gap_ms_min": 0.30,
    "vm_vs_max": 1.40,
    "pk_gfm_min": 0.95,
    "gap_fm_abs_max": 0.45,
    "gap_fm_ret_frac_max": 0.45,
    "k_s1_min": int(K_STATE_STEADY_FLOW),
    "body_atr_min": 0.20,
    "cpos_min": 0.50,
}


def precompute_in_trend_s_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Build causal context ensuring full 8-MA stack `(5..168)` for in-trend S-curve scanning."""
    needed = tuple(sorted(set(int(p) for p in periods) | set(V4_RULES["stack_periods"]) | {3}))
    ctx = precompute_multi_s_context(opens, highs, lows, closes, periods=needed)
    ctx.setdefault("in_trend_s_fsm_cache", {})
    ctx["in_trend_s_fsm_version"] = VERSION
    return ctx


def scan_in_trend_s_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "5_10_20",
) -> Dict[str, np.ndarray]:
    """Scan disjoint mature in-trend S-curve trigger and overlay shared `v4` defect tiers."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "in_trend_s_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 0.0), atr, 1.0)

    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    ks = ensure_period(ctx, s_p)

    v1_base = scan_multi_ma_s_for_side(ctx, int(side), triad=(f, m, s_p))
    sf = scan_single_ma_s_fsm(ctx, f)[int(side)]
    ln_m = scan_ma_line(ctx, m)
    arc_m = scan_ma_arc(ctx, m)
    ln_s = scan_ma_line(ctx, s_p)
    arc_s = scan_ma_arc(ctx, s_p)
    fl_m = scan_ma_fluency(ctx, m)
    fl_k = scan_kline_fluency(ctx)

    sgn = float(side)
    so = sgn * o_rel
    sc = sgn * c_rel
    sh = h_rel if side == 1 else -l_rel
    sl = l_rel if side == 1 else -h_rel
    mf = sgn * kf["ma_rel"]

    is_line_m = ln_m["line_up"] if side == 1 else ln_m["line_dn"]
    is_a2l_m = arc_m["arc_to_line_up"] if side == 1 else arc_m["arc_to_line_dn"]
    is_line_s = ln_s["line_up"] if side == 1 else ln_s["line_dn"]
    is_a2l_s = arc_s["arc_to_line_up"] if side == 1 else arc_s["arc_to_line_dn"]

    vm_s = sgn * km["v"]
    vs_s = sgn * ks["v"]

    v1_st = v1_base["state"]
    v1_wv = v1_base["coupled_wave_num"]
    v1_sub = v1_base["subtype"]
    gap_fm = v1_base["gap_fm"]
    gap_ms = v1_base["gap_ms"]

    sf_t0 = sf["t0_idx"]
    sf_imax = sf["imax_idx"]
    sf_imin = sf["imin_idx"]
    fl_m_r2 = fl_m["r2_quad"]
    fl_k_st = fl_k["state"]

    state = np.zeros(n, dtype=np.int8)
    subtype = np.zeros(n, dtype=np.int8)
    coupled_wave_num = np.zeros(n, dtype=np.int16)
    pk_gfm_arr = np.full(n, np.nan, dtype=np.float64)
    vm_vs_arr = np.full(n, np.nan, dtype=np.float64)
    fm_r2_arr = np.full(n, np.nan, dtype=np.float64)
    body_atr_arr = np.full(n, np.nan, dtype=np.float64)
    k_s1_arr = np.full(n, -1, dtype=np.int8)

    max_wave = int(IN_TREND_RULES["max_wave_num"])
    r2_min = float(IN_TREND_RULES["r2_quad_min"])
    gms_min = float(IN_TREND_RULES["gap_ms_min"])
    vm_vs_max = float(IN_TREND_RULES["vm_vs_max"])
    pk_min = float(IN_TREND_RULES["pk_gfm_min"])
    gfm_abs = float(IN_TREND_RULES["gap_fm_abs_max"])
    gfm_frac = float(IN_TREND_RULES["gap_fm_ret_frac_max"])
    k_min = int(IN_TREND_RULES["k_s1_min"])
    body_min = float(IN_TREND_RULES["body_atr_min"])
    cpos_min = float(IN_TREND_RULES["cpos_min"])

    cand_idxs = np.where((v1_st == STATE_MS3_S_TURN_CONFIRM) & (v1_wv >= 1) & (v1_wv <= max_wave))[0]
    confirm_idxs: List[int] = []

    for t_raw in cand_idxs:
        t = int(t_raw)
        if not (bool(is_line_m[t]) and (not bool(is_a2l_m[t]))):
            continue
        r2_val = float(fl_m_r2[t])
        if not np.isfinite(r2_val) or r2_val < r2_min - _EPS_TOL:
            continue
        if not (bool(is_line_s[t]) or bool(is_a2l_s[t])):
            continue
        gms_val = float(gap_ms[t])
        if not np.isfinite(gms_val) or gms_val < gms_min - _EPS_TOL:
            continue
        vs_val = float(vs_s[t])
        vm_val = float(vm_s[t])
        if not np.isfinite(vs_val) or vs_val <= 1e-9 or not np.isfinite(vm_val):
            continue
        ratio_ms = vm_val / vs_val
        if ratio_ms > vm_vs_max + _EPS_TOL:
            continue

        t0_t = int(sf_t0[t])
        imax_t = int(sf_imax[t])
        imin_t = int(sf_imin[t])
        if t0_t < 0 or imax_t < t0_t or imin_t < t0_t:
            continue

        pk_g = float(np.nanmax(gap_fm[t0_t : imin_t + 1]))
        gfm_t = float(gap_fm[t])
        if not np.isfinite(pk_g) or pk_g < pk_min - _EPS_TOL:
            continue
        if not (gfm_t <= gfm_abs + _EPS_TOL or gfm_t <= gfm_frac * pk_g + _EPS_TOL):
            continue

        ks1_val = int(np.max(fl_k_st[t0_t : min(n, imax_t + 2)]))
        if ks1_val < k_min:
            continue

        a_t = float(atr_safe[t])
        body_atr = float(sc[t] - so[t]) / a_t
        rng_t = max(float(sh[t] - sl[t]), 1e-12)
        cpos_t = float(sc[t] - sl[t]) / rng_t
        if body_atr < body_min - _EPS_TOL or cpos_t < cpos_min - _EPS_TOL or float(sc[t] - mf[t]) <= _EPS_TOL:
            continue

        state[t] = STATE_IT3_CONFIRM
        subtype[t] = int(v1_sub[t])
        coupled_wave_num[t] = int(v1_wv[t])
        pk_gfm_arr[t] = pk_g
        vm_vs_arr[t] = ratio_ms
        fm_r2_arr[t] = r2_val
        body_atr_arr[t] = body_atr
        k_s1_arr[t] = ks1_val
        confirm_idxs.append(t)

    scored = score_event_stack_v4(ctx, int(side), (f, m, s_p), np.asarray(confirm_idxs, dtype=np.int64))
    out: Dict[str, np.ndarray] = {
        "state": state,
        "subtype": subtype,
        "coupled_wave_num": coupled_wave_num,
        "gap_fm": gap_fm,
        "gap_ms": gap_ms,
        "pk_gfm": pk_gfm_arr,
        "vm_vs": vm_vs_arr,
        "fm_r2": fm_r2_arr,
        "body_atr": body_atr_arr,
        "k_s1": k_s1_arr,
        **scored,
    }
    cache[ck] = out
    return out


def scan_in_trend_s_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "5_10_20",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) for disjoint in-trend S-curve relay triggers."""
    pos = scan_in_trend_s_for_side(ctx, 1, triad=triad)
    neg = scan_in_trend_s_for_side(ctx, -1, triad=triad)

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


def evaluate_bar_in_trend_s(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "5_10_20",
) -> Dict[str, Any]:
    """Return Route-C in-trend S-curve diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_in_trend_s_fsm(ctx, triad=triad)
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
    t_code = int(sub["tier"][idx])
    d_mask = int(sub["defect_mask"][idx])
    w_raw = int(sub["wall_ahead"][idx])
    c_raw = int(sub["charge_tag"][idx])

    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME.get(st_code, "IT0_IDLE"),
        "is_confirm": st_code == STATE_IT3_CONFIRM,
        "subtype_code": sub_code,
        "subtype": SUBTYPE_NAMES.get(sub_code, "NONE"),
        "coupled_wave_num": int(sub["coupled_wave_num"][idx]),
        "gap_fm": float(sub["gap_fm"][idx]),
        "gap_ms": float(sub["gap_ms"][idx]),
        "pk_gfm": float(sub["pk_gfm"][idx]),
        "vm_vs": float(sub["vm_vs"][idx]),
        "fm_r2": float(sub["fm_r2"][idx]),
        "k_s1": int(sub["k_s1"][idx]),
        "body_atr": float(sub["body_atr"][idx]),
        "tier_code": t_code,
        "tier": TIER_NAMES.get(t_code, "T0_NONE"),
        "tier_cn": TIER_CN_NAMES.get(t_code, "非信号"),
        "defect_mask": d_mask,
        "defects": decode_defect_mask(d_mask),
        "n_defects": int(sub["n_defects"][idx]),
        "n_ma_pos": int(sub["n_ma_pos"][idx]),
        "wall_ahead": bool(w_raw == 1),
        "vo_vm": float(sub["vo_vm"][idx]),
        "t01_p": float(sub["t01_p"][idx]),
        "t23_p": float(sub["t23_p"][idx]),
        "ma_run_p": float(sub["ma_run_p"][idx]),
        "charge_tag": bool(c_raw == 1),
    }


def extract_in_trend_s_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "5_10_20",
    side: int | None = None,
    max_tier: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract confirmed Route-C in-trend S-curve events (optionally filtered by `max_tier`)."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_in_trend_s_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        mask = sub["state"] == STATE_IT3_CONFIRM
        if max_tier is not None:
            mask = mask & (sub["tier"] >= TIER_T1_CORE) & (sub["tier"] <= int(max_tier))
        for idx in np.where(mask)[0]:
            events.append(evaluate_bar_in_trend_s(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_in_trend_s_regime_gate(
    triad: Sequence[int] | str = "5_10_20",
    max_tier: int = TIER_T2_GOOD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate for Route C in-trend relays."""
    tr = _resolve_triad(triad)
    tier_cap = int(max_tier)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_in_trend_s(ctx, int(j), side=int(side), triad=tr)
        tc = int(info["tier_code"])
        ok = bool(info["is_confirm"]) and TIER_T1_CORE <= tc <= tier_cap
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "5_10_20",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed Route-C in-trend S-curve context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_in_trend_s_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, tr[0], tr[1], tr[2]))
    scan_in_trend_s_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
