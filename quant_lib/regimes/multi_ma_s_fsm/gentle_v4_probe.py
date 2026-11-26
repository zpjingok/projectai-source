"""Gentle-Uncoil & Anti-Spike Probe on `multi_ma_s_fsm/v4` (`gentle_v4_probe`, D-59 / D-75 / D-78).

Pure `regimes/` diagnostic & filter layer (ZERO `entries/` or `exits/` imports, ZERO PnL/stop):
  Evaluates the 5 atomic sub-conditions of `v5_ignition_refined` (`M1`) and 3 pre-registered
  "Gentle Uncoiling, Anti-Spike (`温和缓起 · 非急刺`)" characterizations (`G1 / G2 / G3`) on top
  of frozen `multi_ma_s_fsm/v4` (`MS3_S_TURN_CONFIRM` with `coupled_wave_num == 1`).

Three Pre-Registered Mathematical Characterizations (`D-78`):
  At trigger bar `t` for triad `(f, m, s)` and `side in {+1, -1}` (`sgn = float(side)`):
    Let `dum3`, `role_drop`, `duf_turn`, `duf_ratio`, `u3`, `passed_m1` come from
    `eval_ignition_kinematics_at_bar(ctx, side, triad, t)`, and define:
      `c_vs_mf = sgn * (c_rel[t] - kf["ma_rel"][t]) / atr[t]`
      `body_atr = sgn * (c_rel[t] - o_rel[t]) / atr[t]`
  1. `G1` (Selected Primary — Carrier Hold + Anti-Climax Proximity & Non-Spiky `MA3`):
     `dum3 >= -0.02 & role_drop <= 0.55 & c_vs_mf <= 1.25 & u3 <= 0.90 & body_atr <= 1.25`
  2. `G2` (Alternative 2 — Pure Gentle Turn Velocity Band):
     `dum3 >= -0.02 & duf_turn < 0.35 & u3 < 0.65`
  3. `G3` (Alternative 3 — Non-Stalling Complement of `M1`):
     `dum3 >= -0.02 & (not passed_m1)`

Plain-Chinese meaning & failure boundary:
  - 在看什么：测试非 `V2` 初弯 `v4` 触发棒中，去掉“单棒急拉/MA3 领冲门槛”并改用“中线不失速 + 限制远超快线/大实体/过热 `MA3` 假突刺（温和缓起）”能否隔离出更稳健的 20 根续涨样本。
  - 什么时候会判错：温和缓起有时包含横盘无力真粘连（依赖上层 `v4 T1+T2` 全栈共振保底）；若极端消息急跌急涨即真趋势起爆（如 `S-0744`），`G1` 上限会将其划出。
"""
from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.multi_ma_s_fsm.v1 import STATE_MS3_S_TURN_CONFIRM, _resolve_triad
from quant_lib.regimes.multi_ma_s_fsm.v4 import (
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (
    V5_IGNITION_RULES,
    eval_ignition_kinematics_at_bar,
    precompute_multi_s_v5_context,
)

VERSION = "1.0.0-gentle-v4-probe"
_EPS_TOL = 1e-11

GENTLE_V4_RULES: Dict[str, float] = {
    "dum3_min": float(V5_IGNITION_RULES["m1_dum3_min"]),
    "role_drop_max": float(V5_IGNITION_RULES["m1_role_drop_max"]),
    "g1_c_vs_mf_max": 1.25,
    "g1_u3_max": 0.90,
    "g1_body_atr_max": 1.25,
    "g2_duf_turn_lt": 0.35,
    "g2_u3_lt": 0.65,
}


def eval_gentle_v4_at_bar(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str,
    j: int,
) -> Dict[str, Any]:
    """Compute M1 atomic flags and G1/G2/G3 gentle-uncoil booleans at bar `j`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)
    idx = int(j)
    n = int(ctx["n"])

    kin = eval_ignition_kinematics_at_bar(ctx, int(side), (f, m, s_p), idx)
    if idx < max(f, m, 3) + 2 or idx >= n or not np.isfinite(kin["dum3"]):
        return {
            "passed_g1": False,
            "passed_g2": False,
            "passed_g3": False,
            "passed_m1": False,
            "f1_dum3_ok": False,
            "f2_rdrop_ok": False,
            "f3_duf_ok": False,
            "f4_dufr_ok": False,
            "f5_u3_ok": False,
            "c_vs_mf": float("nan"),
            "body_atr": float("nan"),
            **kin,
        }

    kf = ensure_period(ctx, f)
    mf_val = float(kf["ma_rel"][idx])
    a_j = max(float(ctx["atr"][idx]), 1e-12)
    sgn = float(side)
    c_vs_mf = float(sgn * (float(ctx["c_rel"][idx]) - mf_val)) / a_j
    body_atr = float(sgn * (float(ctx["c_rel"][idx]) - float(ctx["o_rel"][idx]))) / a_j

    dum3 = float(kin["dum3"])
    rdrop = float(kin["role_drop"])
    duf_t = float(kin["duf_turn"])
    duf_r = float(kin["duf_ratio"])
    u3_val = float(kin["u3"])

    f1 = bool(np.isfinite(dum3) and dum3 >= float(V5_IGNITION_RULES["m1_dum3_min"]) - _EPS_TOL)
    f2 = bool(np.isfinite(rdrop) and rdrop <= float(V5_IGNITION_RULES["m1_role_drop_max"]) + _EPS_TOL)
    f3 = bool(np.isfinite(duf_t) and duf_t >= float(V5_IGNITION_RULES["m1_duf_turn_min"]) - _EPS_TOL)
    f4 = bool(np.isfinite(duf_r) and duf_r >= float(V5_IGNITION_RULES["m1_duf_ratio_min"]) - _EPS_TOL)
    f5 = bool(np.isfinite(u3_val) and u3_val >= float(V5_IGNITION_RULES["m1_u3_min"]) - _EPS_TOL)

    passed_g1 = bool(
        f1
        and f2
        and np.isfinite(c_vs_mf)
        and np.isfinite(body_atr)
        and c_vs_mf <= GENTLE_V4_RULES["g1_c_vs_mf_max"] + _EPS_TOL
        and u3_val <= GENTLE_V4_RULES["g1_u3_max"] + _EPS_TOL
        and body_atr <= GENTLE_V4_RULES["g1_body_atr_max"] + _EPS_TOL
    )
    passed_g2 = bool(
        f1
        and np.isfinite(duf_t)
        and duf_t < GENTLE_V4_RULES["g2_duf_turn_lt"] - _EPS_TOL
        and u3_val < GENTLE_V4_RULES["g2_u3_lt"] - _EPS_TOL
    )
    passed_g3 = bool(f1 and (not bool(kin["passed_m1"])))

    return {
        "passed_g1": passed_g1,
        "passed_g2": passed_g2,
        "passed_g3": passed_g3,
        "f1_dum3_ok": f1,
        "f2_rdrop_ok": f2,
        "f3_duf_ok": f3,
        "f4_dufr_ok": f4,
        "f5_u3_ok": f5,
        "c_vs_mf": c_vs_mf,
        "body_atr": body_atr,
        **kin,
    }


def scan_gentle_v4_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan `v4 (MS3 W1)` triggers with G1/G2/G3 gentle-uncoil & atomic M1 flags."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "gentle_v4_probe_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    v4 = scan_multi_ma_s_v4_for_side(ctx, int(side), triad=(f, m, s_p))
    w1_mask = (v4["state"] == STATE_MS3_S_TURN_CONFIRM) & (v4["coupled_wave_num"] == 1)

    passed_g1 = np.zeros(n, dtype=np.int8)
    passed_g2 = np.zeros(n, dtype=np.int8)
    passed_g3 = np.zeros(n, dtype=np.int8)
    passed_m1 = np.zeros(n, dtype=np.int8)
    f1_arr = np.zeros(n, dtype=np.int8)
    f2_arr = np.zeros(n, dtype=np.int8)
    f3_arr = np.zeros(n, dtype=np.int8)
    f4_arr = np.zeros(n, dtype=np.int8)
    f5_arr = np.zeros(n, dtype=np.int8)
    c_vs_mf_arr = np.full(n, np.nan, dtype=np.float64)
    body_atr_arr = np.full(n, np.nan, dtype=np.float64)

    for j_raw in np.where(w1_mask)[0]:
        idx = int(j_raw)
        ev = eval_gentle_v4_at_bar(ctx, int(side), (f, m, s_p), idx)
        passed_g1[idx] = 1 if ev["passed_g1"] else 0
        passed_g2[idx] = 1 if ev["passed_g2"] else 0
        passed_g3[idx] = 1 if ev["passed_g3"] else 0
        passed_m1[idx] = 1 if ev["passed_m1"] else 0
        f1_arr[idx] = 1 if ev["f1_dum3_ok"] else 0
        f2_arr[idx] = 1 if ev["f2_rdrop_ok"] else 0
        f3_arr[idx] = 1 if ev["f3_duf_ok"] else 0
        f4_arr[idx] = 1 if ev["f4_dufr_ok"] else 0
        f5_arr[idx] = 1 if ev["f5_u3_ok"] else 0
        c_vs_mf_arr[idx] = ev["c_vs_mf"]
        body_atr_arr[idx] = ev["body_atr"]

    out: Dict[str, np.ndarray] = {
        "w1_mask": w1_mask.astype(np.int8),
        "tier": v4["tier"],
        "subtype": v4["subtype"],
        "passed_g1": passed_g1,
        "passed_g2": passed_g2,
        "passed_g3": passed_g3,
        "passed_m1": passed_m1,
        "f1_dum3_ok": f1_arr,
        "f2_rdrop_ok": f2_arr,
        "f3_duf_ok": f3_arr,
        "f4_dufr_ok": f4_arr,
        "f5_u3_ok": f5_arr,
        "c_vs_mf": c_vs_mf_arr,
        "body_atr": body_atr_arr,
    }
    cache[ck] = out
    return out


def scan_gentle_v4_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[int, Dict[str, np.ndarray]]:
    """Scan both directions (`+1`, `-1`) for `gentle_v4_probe`."""
    return {
        1: scan_gentle_v4_for_side(ctx, 1, triad=triad),
        -1: scan_gentle_v4_for_side(ctx, -1, triad=triad),
    }


__all__ = [
    "GENTLE_V4_RULES",
    "VERSION",
    "eval_gentle_v4_at_bar",
    "precompute_multi_s_v4_context",
    "precompute_multi_s_v5_context",
    "scan_gentle_v4_for_side",
    "scan_gentle_v4_fsm",
]
