"""Wave-2 carrier collapse & held-MA rounded-top rollover exit Lego (`v1`, `D-59 / D-72 / D-75`).

Extracted & cleanly decoupled from the transitional `meso_wave_evolution/v1.py` prototype,
and unified with the `ma_primitives` single-MA `line`/`arc` grammar (`line.py` & `arc.py`):
  1. **`w2_decay_mask[side]`** (Wave-2 Slow-Carrier Velocity Collapse):
     On triad `(f, m, s)` (default `(10, 20, 35)`, scaling cleanly with `f, m, s`):
       - Walk back causal same-cycle start `cyc_start <= i` (max lookback `w_look = max(s + m, 3 * m)`)
         while normalized spread `(m_dir - s_dir) / ATR14 >= -0.04 * (s - m)`.
       - Locate pullback end `pb_hi` in `[cyc_start + 3 .. i - 1]` where `s_c[u] < m_dir[u]` or `v_f[u] <= 0.05`.
       - Require authentic Wave-1 peak `pk_h = max(s_h[cyc_start : pb_hi + 1])` with pullback depth
         `pk_h - min(s_c[pk_idx + 1 : pb_hi + 1]) >= 0.65 * sqrt(f) * ATR14[i]`
         and Wave-1 momentum `max(v_m) >= 1.8 * vmin_m`, `hist_vs_max = max(v_s) >= 1.8 * vmin_s`
         where `vmin_N = 0.35 / sqrt(N)`.
       - Trigger `w2_decay[i] = True` iff Wave-2 slow carrier collapses:
         `v_s[i] < vmin_s  AND  v_s[i] < 0.45 * hist_vs_max  AND  s_c[i] <= pk_h + 0.65 * ATR14[i]`.
  2. **`ma_arctop_mask[side]`** (Held Carrier `MA_m` Rounded-Top Rollover):
     Triggers at bar `i` when held carrier `MA_m` was recently in directional straight cruise
     (`any(line_same_m[max(0, i - h_m - 3) : i])`) and has rolled into opposite curvature
     (`arc_opp_m[i] == True`) with normalized slope decelerating near/through zero (`v_m[i] <= 0.04`).

Plain-Chinese meaning & failure boundary:
  - 在看什么：① 二波上攻/下探时外层慢线速度较第一波峰值塌掉一半以上且价格未真拉开（如烧碱 `15m 11-23 10:45~14:30`）；
    ② 主控中线 `MA_m` 刚走完直线却急弯成反向圆弧并跌近零轴（如橡胶 `10m MA10 11-24 09:40~09:50`）。
  - 怎么算：纯 `stdlib + numpy`，零日历时间参数（`D-75`），严格因果，统一用 `p0 = c[0]` 偏移坐标保证多空镜像绝对零差。
  - 什么时候会错：强势趋势中短暂单根深回调但未破坏慢线加速度时不应直接市价清仓，因此策略内应按 `W1_W2DecayTight` 收紧至保本而非无脑全平。
"""
from __future__ import annotations

import math
from typing import Any, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import (
    ensure_period,
    precompute_ma_primitives_context,
)
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line

VERSION = "1.0.0-w2d"

W2_EXIT_POLICIES: Tuple[str, ...] = (
    "Base",
    "W1_W2DecayTight",
    "W2_ArcTopRollTP",
    "W3_BothTight",
)


def _scan_side_decay(
    h_rel: np.ndarray,
    l_rel: np.ndarray,
    c_rel: np.ndarray,
    atr: np.ndarray,
    kin_f: Dict[str, Any],
    kin_m: Dict[str, Any],
    kin_s: Dict[str, Any],
    line_m: Dict[str, np.ndarray],
    arc_m: Dict[str, np.ndarray],
    f: int,
    m: int,
    s: int,
    side: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Identical bull (`side=+1`) / bear (`side=-1`) exit scanner for bit-exact mirror symmetry."""
    n = len(c_rel)
    sgn = float(side)
    s_c = sgn * c_rel
    s_h = h_rel if side == 1 else -l_rel

    vf = sgn * kin_f["v"]
    vm = sgn * kin_m["v"]
    vs = sgn * kin_s["v"]
    mm = sgn * kin_m["ma_rel"]
    ms = sgn * kin_s["ma_rel"]

    line_same_m = line_m["line_up"] if side == 1 else line_m["line_dn"]
    arc_opp_m = arc_m["arc_dn"] if side == 1 else arc_m["arc_up"]
    h_m = int(kin_m["h_p"])

    sqrt_f = math.sqrt(float(f))
    vmin_m = 0.35 / math.sqrt(float(m))
    vmin_s = 0.35 / math.sqrt(float(s))
    w_look = int(max(s + m, 3 * m))
    ms_scale = max(1e-9, 0.5 * float(s - m))

    w2_decay = np.zeros(n, dtype=bool)
    ma_arctop = np.zeros(n, dtype=bool)

    for i in range(s + 2, n):
        a_i = float(atr[i])
        if not (
            np.isfinite(a_i)
            and a_i > 0.0
            and np.isfinite(vm[i])
            and np.isfinite(vs[i])
            and np.isfinite(mm[i])
            and np.isfinite(ms[i])
        ):
            continue

        # 1. Held-MA rounded-top rollover
        w_line0 = max(0, i - h_m - 3)
        if bool(arc_opp_m[i]) and float(vm[i]) <= 0.04 and bool(np.any(line_same_m[w_line0:i])):
            ma_arctop[i] = True

        # 2. Wave-2 slow-carrier collapse relative to Wave-1 peak
        cyc_start = i
        lo_cap = max(s + 1, i - w_look)
        for u in range(i, lo_cap - 1, -1):
            if not (np.isfinite(mm[u]) and np.isfinite(ms[u]) and np.isfinite(atr[u]) and atr[u] > 0.0):
                break
            ng_ms_u = float(mm[u] - ms[u]) / (ms_scale * float(atr[u]))
            if ng_ms_u < -0.08:
                break
            cyc_start = u

        if (i - cyc_start) < (f + 3):
            continue

        pb_hi = -1
        for u in range(i - 1, cyc_start + 2, -1):
            if float(s_c[u]) < float(mm[u]) or (np.isfinite(vf[u]) and float(vf[u]) <= 0.05):
                pb_hi = u
                break

        if pb_hi <= cyc_start + 2:
            continue

        pk_idx = cyc_start + int(np.argmax(s_h[cyc_start : pb_hi + 1]))
        pk_h = float(s_h[pk_idx])
        if pb_hi < pk_idx + 2:
            continue

        pb_min_c = float(np.min(s_c[pk_idx + 1 : pb_hi + 1]))
        if (pk_h - pb_min_c) < 0.65 * sqrt_f * a_i:
            continue

        vm_slice = vm[cyc_start : pb_hi + 1]
        vs_slice = vs[cyc_start : pb_hi + 1]
        if np.all(np.isnan(vm_slice)) or np.all(np.isnan(vs_slice)):
            continue
        hist_vm_max = float(np.nanmax(vm_slice))
        hist_vs_max = float(np.nanmax(vs_slice))

        had_strong_w1 = (hist_vm_max >= 1.8 * vmin_m) and (hist_vs_max >= 1.8 * vmin_s)
        slow_collapsed = (float(vs[i]) < vmin_s) and (float(vs[i]) < 0.45 * hist_vs_max)
        if had_strong_w1 and slow_collapsed and (float(s_c[i]) <= pk_h + 0.65 * a_i):
            w2_decay[i] = True

    return w2_decay, ma_arctop


def precompute_wave2_decay_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    f: int = 10,
    m: int = 20,
    s: int = 35,
) -> Dict[str, Any]:
    """Precompute causal, mirror-invariant Wave-2 decay and held-MA rounded-top masks."""
    f_i, m_i, s_i = int(f), int(m), int(s)
    if not (3 <= f_i < m_i < s_i):
        raise ValueError(f"Expected 3 <= f < m < s, got {(f, m, s)!r}")

    ctx_mp = precompute_ma_primitives_context(opens, highs, lows, closes, periods=(f_i, m_i, s_i))
    kin_f = ensure_period(ctx_mp, f_i)
    kin_m = ensure_period(ctx_mp, m_i)
    kin_s = ensure_period(ctx_mp, s_i)
    line_m = scan_ma_line(ctx_mp, m_i)
    arc_m = scan_ma_arc(ctx_mp, m_i)

    h_rel: np.ndarray = ctx_mp["h_rel"]
    l_rel: np.ndarray = ctx_mp["l_rel"]
    c_rel: np.ndarray = ctx_mp["c_rel"]
    atr: np.ndarray = ctx_mp["atr"]

    w2_decay_mask: Dict[int, np.ndarray] = {}
    ma_arctop_mask: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        w2_m, arc_m_out = _scan_side_decay(
            h_rel, l_rel, c_rel, atr, kin_f, kin_m, kin_s, line_m, arc_m, f_i, m_i, s_i, sd
        )
        w2_decay_mask[sd] = w2_m
        ma_arctop_mask[sd] = arc_m_out

    return {
        "version": VERSION,
        "n": int(ctx_mp["n"]),
        "f": f_i,
        "m": m_i,
        "s": s_i,
        "w2_decay_mask": w2_decay_mask,
        "ma_arctop_mask": ma_arctop_mask,
    }


def evaluate_exit_trigger(
    wctx: Dict[str, Any],
    i: int,
    side: int,
    policy: str = "W3_BothTight",
    current_gross_r: float = 0.0,
) -> Dict[str, Any]:
    """Evaluate causal exit action on completed bar `i` for open trade `(side, current_gross_r)`."""
    if policy not in W2_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {W2_EXIT_POLICIES}")
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    n = int(wctx["n"])
    if i < 0 or i >= n:
        raise IndexError(f"Index i={i} out of bounds [0, {n})")

    w2_hit = bool(wctx["w2_decay_mask"][side][i])
    arc_hit = bool(wctx["ma_arctop_mask"][side][i])

    if policy == "Base":
        return {"action": "NONE", "reason": "base", "w2_decay": w2_hit, "ma_arctop": arc_hit}
    if policy == "W1_W2DecayTight":
        if w2_hit and current_gross_r >= 0.0:
            return {"action": "TIGHTEN_TO_BE", "reason": "w2_decay_tighten_be", "w2_decay": w2_hit, "ma_arctop": arc_hit}
        if w2_hit:
            return {"action": "TIGHTEN_TO_BE", "reason": "w2_decay_underwater_tighten", "w2_decay": w2_hit, "ma_arctop": arc_hit}
    elif policy == "W2_ArcTopRollTP":
        if arc_hit and current_gross_r > 0.0:
            return {"action": "CLOSE_AT_BAR", "reason": "ma_arctop_profit_take", "w2_decay": w2_hit, "ma_arctop": arc_hit}
    elif policy == "W3_BothTight":
        if arc_hit and current_gross_r > 0.25:
            return {"action": "CLOSE_AT_BAR", "reason": "ma_arctop_profit_take", "w2_decay": w2_hit, "ma_arctop": arc_hit}
        if w2_hit or arc_hit:
            return {"action": "TIGHTEN_TO_BE", "reason": "w2_decay_or_arctop_tighten", "w2_decay": w2_hit, "ma_arctop": arc_hit}

    return {"action": "NONE", "reason": "hold", "w2_decay": w2_hit, "ma_arctop": arc_hit}


__all__ = [
    "VERSION",
    "W2_EXIT_POLICIES",
    "precompute_wave2_decay_context",
    "evaluate_exit_trigger",
]
