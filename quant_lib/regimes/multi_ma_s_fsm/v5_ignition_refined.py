"""Ignition-Refined Coupled Multi-MA + In-Trend S-Curve FSM (`v5`, D-59 / D-75 / D-77 / D-78).

Evolution 2 (`Evo-2`, pure `regimes/` layer — zero `entries/` or `exits/` imports):
  Distills Run 196 `V2`'s local carrier-steadiness and fast-MA valley-turn reacceleration
  kinematics onto frozen `multi_ma_s_fsm/v4` (`MS3_S_TURN_CONFIRM` with `coupled_wave_num == 1`)
  and frozen `in_trend_s_fsm/v1` (`IT3_IN_TREND_CONFIRM`). Also provides the pure OHLC
  `eval_premature_5_10_20_guard` helper used by Evolution 1 (`Evo-1`) in downstream entry logic.

Three Pre-Considered Mathematical Characterizations (`D-78` pre-registration):
  1. `M1` (Selected Primary — Dual-Role Carrier Hold + Valley Turn Impulse):
     For confirm bar `t` on triad `(f, m, s)` (`sgn in {+1, -1}`), fast-MA anchors `(t0, imax)` from
     `single_ma_s_fsm(f)` (fallback `imax = max(5, t - f)`, `t0 = max(1, imax - f)` if unset):
       - Carrier non-deceleration & role lock:
         `dum3 = sgn * (km["v_tilde"][t] - km["v_tilde"][max(0, t - 3)]) >= -0.02 - eps`
         `role_drop = (max(sgn * v_m[imax..t]) - min(sgn * v_m[imax..t])) /
                      max(max(sgn * v_f[t0+1..t]) - min(sgn * v_f[imax..t]), 1e-12 * atr[t]) <= 0.55 + eps`
       - Fast-MA genuine valley-turn impulse:
         `uf = sgn * kf["v_tilde"][t]`, `uf_min = min(sgn * kf["v_tilde"][imax..t])`,
         `uf_pk = max(sgn * kf["v_tilde"][t0..imax])`,
         `duf_turn = uf - uf_min >= 0.25 - eps`, `duf_ratio = duf_turn / max(uf_pk, 1e-6) >= 0.16 - eps`
       - Forefront `MA3` lead:
         `u3 = sgn * k3["v_tilde"][t] >= 0.15 - eps`
  2. `M2` (Unselected Alternative — Cumulative `MA_m` Quadratic Fit `R2 >= 0.96 & c2/M(1) >= 0.0`):
     Rejected as primary because mature in-trend channels (`JM 5m 22:55`, `JM 3m 14:39`) have
     near-zero or slightly negative `c2`, which would recreate `V2`'s blind spot instead of
     complementing `V2`. Computed transparently as `passed_m2` diagnostics for Gate-2 comparison.
  3. `M3` (Unselected Alternative — Trigger Bar Body Expansion `body_atr >= 0.45`):
     Rejected because it ignores carrier stalling (leaks `WB_br_10m_1450`, `bd=0.45`) while
     falsely blocking smooth higher-TF/intraday turns (`S-0625`, `JM 5m 22:55`) and widening stops.

Plain-Chinese meaning & failure boundary:
  - 在看什么：把 `V2` 最核心的“中线稳住不失速（`dum3 >= -0.02, role_drop <= 0.55`）+ 快线经历真实减速后再加速拐起（`duf_turn >= 0.25, duf_ratio >= 0.16`）+ 前锋 `MA3` 已同向带头（`u3 >= 0.15`）”提炼到 `FSM v4 + InTrend` 触发器上，用来滤掉“中线刚失速或快线微震颤假拐”的弱信号。
  - 什么时候会判错：如果极端脉冲棒本身伴随大幅跳空后短周期均线虚高，局部点火筛选会放行（需要外层 `v4` 瑕疵与均线共振分级 `T1/T2` 约束）。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.in_trend_s_fsm.v1 import (
    STATE_IT3_CONFIRM,
    precompute_in_trend_s_context,
    scan_in_trend_s_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    DEFAULT_TRIADS,
    STATE_MS3_S_TURN_CONFIRM,
    _resolve_triad,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import (
    TIER_NAMES,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    decode_defect_mask,
)
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm

VERSION = "5.0.0-v2dna-ignition-refined"
_EPS_TOL = 1e-11

STATE_V5_IDLE = 0
STATE_V5_MS3_REFINED = 3
STATE_V5_IT3_REFINED = 4

ROUTE_NONE = 0
ROUTE_V4_MS3 = 1
ROUTE_IN_TREND_IT3 = 2

STATE_CODE_TO_NAME: Dict[int, str] = {
    STATE_V5_IDLE: "V5_IDLE",
    STATE_V5_MS3_REFINED: "V5_MS3_IGNITION_REFINED",
    STATE_V5_IT3_REFINED: "V5_IT3_IGNITION_REFINED",
}

V5_IGNITION_RULES: Dict[str, Any] = {
    "m1_dum3_min": -0.02,
    "m1_role_drop_max": 0.55,
    "m1_duf_turn_min": 0.25,
    "m1_duf_ratio_min": 0.16,
    "m1_u3_min": 0.15,
    "m2_r2_quad_min": 0.96,
    "m2_convex_min": 0.0,
    "prem5_raw_v_ratio": 1.50,
}


def eval_premature_5_10_20_guard(ctx: Dict[str, Any], side: int, j: int) -> bool:
    """Return True when a `5_10_20` trigger at `j` is nested inside unrounded `MA10` acceleration."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    idx = int(j)
    if idx < 23:
        return False

    sgn = float(side)
    k10 = ensure_period(ctx, 10)
    k20 = ensure_period(ctx, 20)
    arc10 = scan_ma_arc(ctx, 10)
    a2l10 = bool(arc10["arc_to_line_up"][idx]) if side == 1 else bool(arc10["arc_to_line_dn"][idx])
    if a2l10:
        return False

    a_j = max(float(ctx["atr"][idx]), 1e-12)
    j3 = max(0, idx - 3)
    a_3 = max(float(ctx["atr"][j3]), 1e-12)
    v10 = k10["v"]
    v20 = k20["v"]
    m10 = k10["ma_rel"]
    m20 = k20["ma_rel"]
    if not (np.isfinite(v10[idx]) and np.isfinite(v20[idx]) and np.isfinite(m10[idx]) and np.isfinite(m20[idx])):
        return False
    if not (np.isfinite(m10[j3]) and np.isfinite(m20[j3])):
        return False

    rv10_atr = float(sgn * v10[idx]) / a_j
    rv20_atr = float(sgn * v20[idx]) / a_j
    g10_20_j = float(sgn * (m10[idx] - m20[idx])) / a_j
    g10_20_3 = float(sgn * (m10[j3] - m20[j3])) / a_3
    ratio = float(V5_IGNITION_RULES["prem5_raw_v_ratio"])
    return bool(
        rv10_atr > _EPS_TOL
        and rv10_atr >= ratio * max(rv20_atr, 0.0) - _EPS_TOL
        and g10_20_j > g10_20_3 + _EPS_TOL
    )


def eval_ignition_kinematics_at_bar(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str,
    j: int,
) -> Dict[str, Any]:
    """Compute M1 primary (`passed_m1`) and M2 unselected diagnostic (`passed_m2`) at bar `j`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, _ = _resolve_triad(triad)
    idx = int(j)
    sgn = float(side)
    n = int(ctx["n"])

    if idx < max(f, m, 3) + 2 or idx >= n:
        return {
            "passed_m1": False,
            "passed_m2": False,
            "dum3": float("nan"),
            "role_drop": float("nan"),
            "duf_turn": float("nan"),
            "duf_ratio": float("nan"),
            "u3": float("nan"),
            "r2_quad_m": float("nan"),
            "convex_m": float("nan"),
        }

    k3 = ensure_period(ctx, 3)
    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    sf = scan_single_ma_s_fsm(ctx, f)[int(side)]

    imax = int(sf["imax_idx"][idx])
    if imax < 0 or imax >= idx:
        imax = max(5, idx - f)
    t0 = int(sf["t0_idx"][idx])
    if t0 < 0 or t0 >= imax:
        t0 = max(1, imax - f)

    a_j = max(float(ctx["atr"][idx]), 1e-12)
    kf_vt = kf["v_tilde"]
    km_vt = km["v_tilde"]
    k3_vt = k3["v_tilde"]
    kf_v = kf["v"]
    km_v = km["v"]

    if not (
        np.isfinite(kf_vt[idx])
        and np.isfinite(km_vt[idx])
        and np.isfinite(k3_vt[idx])
        and np.isfinite(km_vt[max(0, idx - 3)])
    ):
        return {
            "passed_m1": False,
            "passed_m2": False,
            "dum3": float("nan"),
            "role_drop": float("nan"),
            "duf_turn": float("nan"),
            "duf_ratio": float("nan"),
            "u3": float("nan"),
            "r2_quad_m": float("nan"),
            "convex_m": float("nan"),
        }

    uf = float(sgn * kf_vt[idx])
    uf_s2 = sgn * kf_vt[imax : idx + 1]
    uf_s1 = sgn * kf_vt[t0 : imax + 1]
    uf_min = float(np.nanmin(uf_s2))
    uf_pk = float(np.nanmax(uf_s1))
    duf_turn = uf - uf_min
    duf_ratio = duf_turn / max(uf_pk, 1e-6)

    u3 = float(sgn * k3_vt[idx])
    dum3 = float(sgn * (km_vt[idx] - km_vt[max(0, idx - 3)]))

    vf_seg = sgn * kf_v[t0 + 1 : idx + 1]
    vf_s2_raw = sgn * kf_v[imax : idx + 1]
    vm_s2_raw = sgn * km_v[imax : idx + 1]
    if len(vf_seg) > 0 and len(vm_s2_raw) > 0:
        num = float(np.nanmax(vm_s2_raw) - np.nanmin(vm_s2_raw))
        den = max(float(np.nanmax(vf_seg) - np.nanmin(vf_s2_raw)), 1e-12 * a_j)
        role_drop = num / den
    else:
        role_drop = 999.0

    passed_m1 = bool(
        np.isfinite(dum3)
        and np.isfinite(role_drop)
        and np.isfinite(duf_turn)
        and np.isfinite(duf_ratio)
        and np.isfinite(u3)
        and dum3 >= float(V5_IGNITION_RULES["m1_dum3_min"]) - _EPS_TOL
        and role_drop <= float(V5_IGNITION_RULES["m1_role_drop_max"]) + _EPS_TOL
        and duf_turn >= float(V5_IGNITION_RULES["m1_duf_turn_min"]) - _EPS_TOL
        and duf_ratio >= float(V5_IGNITION_RULES["m1_duf_ratio_min"]) - _EPS_TOL
        and u3 >= float(V5_IGNITION_RULES["m1_u3_min"]) - _EPS_TOL
    )

    # M2 unselected alternative: cumulative MA_m quadratic fit + convexity on [t0..idx]
    r2_quad_m = float("nan")
    convex_m = float("nan")
    passed_m2 = False
    vm_w = sgn * km_v[t0 + 1 : idx + 1]
    if len(vm_w) >= 4 and np.all(np.isfinite(vm_w)):
        M = np.concatenate(([0.0], np.cumsum(vm_w)))
        m_end = float(M[-1])
        if m_end > 1e-12 * a_j:
            tau = np.linspace(0.0, 1.0, len(M))
            c2, c1, c0 = np.polyfit(tau, M, 2)
            m_quad = c2 * (tau ** 2) + c1 * tau + c0
            ss_tot = float(np.sum((M - np.mean(M)) ** 2))
            if ss_tot > 1e-24 * (a_j ** 2):
                r2_quad_m = 1.0 - float(np.sum((M - m_quad) ** 2)) / ss_tot
                convex_m = float(c2 / m_end)
                passed_m2 = bool(
                    r2_quad_m >= float(V5_IGNITION_RULES["m2_r2_quad_min"]) - _EPS_TOL
                    and convex_m >= float(V5_IGNITION_RULES["m2_convex_min"]) - _EPS_TOL
                )

    return {
        "passed_m1": passed_m1,
        "passed_m2": passed_m2,
        "dum3": dum3,
        "role_drop": role_drop,
        "duf_turn": duf_turn,
        "duf_ratio": duf_ratio,
        "u3": u3,
        "r2_quad_m": r2_quad_m,
        "convex_m": convex_m,
    }


def precompute_multi_s_v5_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Build causal shared context compatible with both `v4`, `in_trend_s_fsm/v1`, and `v5`."""
    ctx = precompute_multi_s_v4_context(opens, highs, lows, closes, periods=periods)
    # Ensure in_trend cache slot exists without mutating v4 caches
    if "in_trend_s_fsm_cache" not in ctx:
        precompute_in_trend_s_context(opens, highs, lows, closes, periods=periods)
        ctx["in_trend_s_fsm_cache"] = {}
    ctx.setdefault("multi_s_v5_fsm_cache", {})
    ctx["multi_s_v5_fsm_version"] = VERSION
    return ctx


def scan_multi_ma_s_v5_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan unified `v4 (MS3 W1)` + `in_trend (IT3)` triggers filtered by M1 local ignition kinematics."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "multi_s_v5_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    v4_res = scan_multi_ma_s_v4_for_side(ctx, int(side), triad=(f, m, s_p))
    it_res = scan_in_trend_s_for_side(ctx, int(side), triad=(f, m, s_p))

    v4_w1 = (v4_res["state"] == STATE_MS3_S_TURN_CONFIRM) & (v4_res["coupled_wave_num"] == 1)
    it_conf = it_res["state"] == STATE_IT3_CONFIRM
    raw_mask = v4_w1 | it_conf

    state = np.zeros(n, dtype=np.int8)
    source_route = np.zeros(n, dtype=np.int8)
    passed_m1 = np.zeros(n, dtype=np.int8)
    passed_m2 = np.zeros(n, dtype=np.int8)
    tier = np.zeros(n, dtype=np.int8)
    defect_mask = np.full(n, -1, dtype=np.int16)
    n_defects = np.full(n, -1, dtype=np.int8)
    n_ma_pos = np.full(n, -1, dtype=np.int8)
    charge_tag = np.full(n, -1, dtype=np.int8)

    dum3 = np.full(n, np.nan, dtype=np.float64)
    role_drop = np.full(n, np.nan, dtype=np.float64)
    duf_turn = np.full(n, np.nan, dtype=np.float64)
    duf_ratio = np.full(n, np.nan, dtype=np.float64)
    u3 = np.full(n, np.nan, dtype=np.float64)
    r2_quad_m = np.full(n, np.nan, dtype=np.float64)
    convex_m = np.full(n, np.nan, dtype=np.float64)

    for j_raw in np.where(raw_mask)[0]:
        j = int(j_raw)
        from_v4 = bool(v4_w1[j])
        src = v4_res if from_v4 else it_res
        route = ROUTE_V4_MS3 if from_v4 else ROUTE_IN_TREND_IT3

        source_route[j] = route
        tier[j] = int(src["tier"][j])
        defect_mask[j] = int(src["defect_mask"][j])
        n_defects[j] = int(src["n_defects"][j])
        n_ma_pos[j] = int(src["n_ma_pos"][j])
        charge_tag[j] = int(src["charge_tag"][j])

        kin = eval_ignition_kinematics_at_bar(ctx, int(side), (f, m, s_p), j)
        passed_m1[j] = 1 if kin["passed_m1"] else 0
        passed_m2[j] = 1 if kin["passed_m2"] else 0
        dum3[j] = kin["dum3"]
        role_drop[j] = kin["role_drop"]
        duf_turn[j] = kin["duf_turn"]
        duf_ratio[j] = kin["duf_ratio"]
        u3[j] = kin["u3"]
        r2_quad_m[j] = kin["r2_quad_m"]
        convex_m[j] = kin["convex_m"]

        if kin["passed_m1"]:
            state[j] = STATE_V5_MS3_REFINED if from_v4 else STATE_V5_IT3_REFINED

    out: Dict[str, np.ndarray] = {
        "state": state,
        "raw_confirm": raw_mask.astype(np.int8),
        "source_route": source_route,
        "passed_m1": passed_m1,
        "passed_m2": passed_m2,
        "tier": tier,
        "defect_mask": defect_mask,
        "n_defects": n_defects,
        "n_ma_pos": n_ma_pos,
        "charge_tag": charge_tag,
        "dum3": dum3,
        "role_drop": role_drop,
        "duf_turn": duf_turn,
        "duf_ratio": duf_ratio,
        "u3": u3,
        "r2_quad_m": r2_quad_m,
        "convex_m": convex_m,
        "gap_fm": v4_res["gap_fm"],
        "gap_ms": v4_res["gap_ms"],
    }
    cache[ck] = out
    return out


def scan_multi_ma_s_v5_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) for ignition-refined `v5` S-curve events."""
    pos = scan_multi_ma_s_v5_for_side(ctx, 1, triad=triad)
    neg = scan_multi_ma_s_v5_for_side(ctx, -1, triad=triad)

    sp = pos["state"]
    sn = neg["state"]
    n = len(sp)
    dom_state = np.zeros(n, dtype=np.int8)
    dom_dir = np.zeros(n, dtype=np.int8)

    pos_win = sp > 0
    neg_win = sn > 0
    both = pos_win & neg_win
    only_pos = pos_win & (~neg_win)
    only_neg = neg_win & (~pos_win)

    dom_state[only_pos] = sp[only_pos]
    dom_dir[only_pos] = 1
    dom_state[only_neg] = sn[only_neg]
    dom_dir[only_neg] = -1

    if np.any(both):
        pos_better = pos["gap_fm"] >= neg["gap_fm"]
        bp = both & pos_better
        bn = both & (~pos_better)
        dom_state[bp] = sp[bp]
        dom_dir[bp] = 1
        dom_state[bn] = sn[bn]
        dom_dir[bn] = -1

    return {
        1: pos,
        -1: neg,
        "state": dom_state,
        "state_dir": dom_dir,
    }


def evaluate_bar_multi_s_v5(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return full `v5` ignition-refined diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_multi_ma_s_v5_fsm(ctx, triad=triad)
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
    t_code = int(sub["tier"][idx])
    d_mask = int(sub["defect_mask"][idx])

    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME.get(st_code, "V5_IDLE"),
        "is_confirm": st_code > 0 and t_code in (TIER_T1_CORE, TIER_T2_GOOD),
        "raw_confirm": bool(int(sub["raw_confirm"][idx]) == 1),
        "source_route": int(sub["source_route"][idx]),
        "passed_m1": bool(int(sub["passed_m1"][idx]) == 1),
        "passed_m2": bool(int(sub["passed_m2"][idx]) == 1),
        "tier_code": t_code,
        "tier": TIER_NAMES.get(t_code, "T0_NONE"),
        "defect_mask": d_mask,
        "defects": decode_defect_mask(d_mask),
        "n_defects": int(sub["n_defects"][idx]),
        "n_ma_pos": int(sub["n_ma_pos"][idx]),
        "charge_tag": bool(int(sub["charge_tag"][idx]) == 1),
        "dum3": float(sub["dum3"][idx]),
        "role_drop": float(sub["role_drop"][idx]),
        "duf_turn": float(sub["duf_turn"][idx]),
        "duf_ratio": float(sub["duf_ratio"][idx]),
        "u3": float(sub["u3"][idx]),
        "r2_quad_m": float(sub["r2_quad_m"][idx]),
        "convex_m": float(sub["convex_m"][idx]),
    }


def extract_v5_refined_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_tier: int | None = TIER_T2_GOOD,
) -> List[Dict[str, Any]]:
    """Extract `v5` M1-refined `v4 + in_trend` events filtered up to `max_tier`."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_multi_ma_s_v5_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        mask = sub["state"] > 0
        if max_tier is not None:
            mask = mask & (sub["tier"] >= TIER_T1_CORE) & (sub["tier"] <= int(max_tier))
        for idx in np.where(mask)[0]:
            events.append(evaluate_bar_multi_s_v5(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_regime_gate_v5(
    triad: Sequence[int] | str = "10_20_35",
    max_tier: int = TIER_T2_GOOD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a `(ctx, j, side) -> (ok, info)` gate requiring M1 ignition refinement + `tier <= max_tier`."""
    tr = _resolve_triad(triad)
    tier_cap = int(max_tier)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_multi_s_v5(ctx, int(j), side=int(side), triad=tr)
        tc = int(info["tier_code"])
        ok = int(info["state_code"]) > 0 and TIER_T1_CORE <= tc <= tier_cap
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed `v5` ignition-refined context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_multi_s_v5_context(
        o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, tr[0], tr[1], tr[2])
    )
    scan_multi_ma_s_v5_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx


__all__ = [
    "DEFAULT_TRIADS",
    "REGIME_FN",
    "ROUTE_IN_TREND_IT3",
    "ROUTE_NONE",
    "ROUTE_V4_MS3",
    "STATE_CODE_TO_NAME",
    "STATE_V5_IDLE",
    "STATE_V5_IT3_REFINED",
    "STATE_V5_MS3_REFINED",
    "V5_IGNITION_RULES",
    "VERSION",
    "eval_ignition_kinematics_at_bar",
    "eval_premature_5_10_20_guard",
    "evaluate_bar_multi_s_v5",
    "extract_v5_refined_events",
    "make_regime_gate_v5",
    "precompute_multi_s_v5_context",
    "scan_multi_ma_s_v5_for_side",
    "scan_multi_ma_s_v5_fsm",
]
