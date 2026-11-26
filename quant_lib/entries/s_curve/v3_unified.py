"""Unified Scale-Invariant S-Curve v3 Entry Engine (`D-59` / `D-75` / `D-76`).

Integrates fast-MA single-line S-curve inflections (`single_ma_scurve.evaluate_bar_scurve`)
with middle-MA directional carrier states (`ma_primitives.scan_ma_line` / `is_arc_to_line_recent`)
and optional triad slow-MA anti-chase guard across arbitrary triads `(f, m, s)`:
  TRIADS = {
      "5_10_20":  (5, 10, 20),
      "10_20_35": (10, 20, 35),
      "20_35_60": (20, 35, 60),
  }

Exact Mathematical Formulation (pure continuous OHLC bar sequence, `p0 = closes[0]` origin shift):
  Let `u_tilde_p(t) = side * sqrt(p) * (SMA_p(t) - SMA_p(t-1)) / ATR_14(t)`,
  `gap_fm(t) = side * (MA_f(t) - MA_m(t))`, `gap_ms(t) = side * (MA_m(t) - MA_s(t))`.

  1. `V3a_CarrierLine` (minimal 2-Lego unified base):
     - Fast MA `f`: `evaluate_bar_scurve(ctx, f, j, side)` succeeds -> `(t0, i_max, i_min, rho_v, ma_ret, subtype)`.
     - Middle carrier `m`: at bar `j`, `MA_m` is in same-direction straight cruise (`line_up/line_dn`)
       OR recent `arc_to_line` (`is_arc_to_line_recent(ctx, m, j, side)`), AND `not overfast_m[j]`,
       AND no reversal across Stage-2 `[i_min .. j]`: `min(u_tilde_m[i_min : j+1]) >= -0.10`.
     - Position alignment: `gap_fm[i_max] > 0.0` (fast led middle at Stage-1 peak) and
       `side * (c_rel[j] - ma_f[j]) > -0.25 * atr[j]` (close not deeply broken against trigger).

  2. `V3b_RoleAndBar` (`V3a` + role separation + trigger bar confirmation):
     - Satisfies `V3a_CarrierLine`.
     - Role separation at valley `i_min`: `u_tilde_m[i_min] > 0.50 * u_tilde_f[i_min]`, AND
       contraction or real velocity dip: `gap_fm[j] < 0.92 * max(gap_fm[i_max : i_min+1]) or rho_v <= 0.15`.
     - Trigger bar confirmation: `side * (c_rel[j] - c_rel[j-1]) > 0.0`, and when `rng = h_rel[j] - l_rel[j] > 0`,
       close lies in the forward 60% of bar range (`(c-l)/rng >= 0.40` long, `(h-c)/rng >= 0.40` short).

  3. `V3c_TriadMacro` (`V3b` + slow-MA non-opposition & anti-old-wave chase guard):
     - Satisfies `V3b_RoleAndBar`.
     - Slow MA `s` not opposing at trigger: `u_tilde_s[j] >= -0.05`.
     - Anti-old-wave guard: if `gap_ms[j] > 0`, require `gap_ms[j] <= 1.35 * max(gap_fm[i_max : j+1])`.

  Deduplication (fixes `i_max == last_imax` suppression of deeper second valley in `S-0746`):
    Causal valley/cooldown dedup on accepted triggers only:
    reject iff `abs(i_min - last_imin) <= max(1, f // 4)` or `(j - last_j) < max(2, f // 4)`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：快线 `MA_f` 在发力拐出 S 弯时，中线 `MA_m` 正在同向走直线（或刚从圆弧转直）托底、不失速也不超快透支，且触发当根 K 线实体顺向确认。
  - 怎么算：不再死卡“交叉后第几根”和抛物线拟合，直接用 `single_ma_scurve` 抓快线真实发力段与速度谷，再叠加中线 `LINE/ARC_TO_LINE`、谷底分工和当根 K 线位置收口。
  - 什么时候会错：在极窄震荡或小周期（`3m/5m`）逆大周期强阻力位置，纯形态仍可能被假突破反打，需配合上层宏观背景门控检验。
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve.single_ma_scurve import evaluate_bar_scurve
from quant_lib.regimes.ma_primitives import (
    ensure_period,
    is_arc_to_line_recent,
    precompute_ma_primitives_context,
    scan_ma_line,
)

VERSION = "3.0.0-unified"

TRIADS: Dict[str, Tuple[int, int, int]] = {
    "5_10_20": (5, 10, 20),
    "10_20_35": (10, 20, 35),
    "20_35_60": (20, 35, 60),
}

VARIANTS: Tuple[str, ...] = (
    "V3a_CarrierLine",
    "V3b_RoleAndBar",
    "V3c_TriadMacro",
)


def evaluate_bar_v3(
    ctx: Dict[str, Any],
    scale_key: str,
    j: int,
    side: int,
    *,
    variant: str = "V3b_RoleAndBar",
) -> Dict[str, Any] | None:
    """Evaluate unified S-Curve v3 (`V3a`/`V3b`/`V3c`) at `(j, side)` for `scale_key`."""
    if scale_key not in TRIADS:
        raise ValueError(f"Unsupported scale_key={scale_key!r}; expected {tuple(TRIADS)}")
    if variant not in VARIANTS:
        raise ValueError(f"Unsupported variant={variant!r}; expected {VARIANTS}")
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")

    f, m, s = TRIADS[scale_key]
    n = int(ctx["n"])
    if j < (s + 6) or j >= n:
        return None

    ev = evaluate_bar_scurve(ctx, f, j, side)
    if ev is None:
        return None

    kin_f = ensure_period(ctx, f)
    kin_m = ensure_period(ctx, m)
    line_m = scan_ma_line(ctx, m)

    is_line_dir = bool(line_m["line_up"][j] if side == 1 else line_m["line_dn"][j])
    is_overfast = bool(line_m["overfast_up"][j] if side == 1 else line_m["overfast_dn"][j])
    if is_overfast:
        return None
    if not (is_line_dir or is_arc_to_line_recent(ctx, m, j, side)):
        return None

    i_max = int(ev["i_max"])
    i_min = int(ev["i_min"])
    sgn = float(side)

    u_tilde_m = sgn * kin_m["v_tilde"]
    seg_um = u_tilde_m[i_min : j + 1]
    if len(seg_um) == 0 or not np.all(np.isfinite(seg_um)):
        return None
    if float(np.min(seg_um)) < -0.10:
        return None

    ma_f = kin_f["ma_rel"]
    ma_m = kin_m["ma_rel"]
    if not (np.isfinite(ma_f[i_max]) and np.isfinite(ma_m[i_max]) and np.isfinite(ma_f[j]) and np.isfinite(ma_m[j])):
        return None

    gap_fm_imax = sgn * float(ma_f[i_max] - ma_m[i_max])
    if gap_fm_imax <= 0.0:
        return None

    c_rel = ctx["c_rel"]
    atr = ctx["atr"]
    if not (np.isfinite(c_rel[j]) and np.isfinite(atr[j]) and float(atr[j]) > 0.0):
        return None
    if sgn * float(c_rel[j] - ma_f[j]) <= -0.25 * float(atr[j]):
        return None

    if variant == "V3a_CarrierLine":
        return {
            **ev,
            "t_pk": i_max,
            "f": f,
            "m": m,
            "s": s,
            "scale_key": scale_key,
            "variant": variant,
        }

    # V3b_RoleAndBar: role separation + gap contraction/dip + trigger bar close confirmation
    u_tilde_f = sgn * kin_f["v_tilde"]
    if not (np.isfinite(u_tilde_f[i_min]) and np.isfinite(u_tilde_m[i_min])):
        return None
    if float(u_tilde_m[i_min]) <= 0.50 * float(u_tilde_f[i_min]):
        return None

    gap_fm = sgn * (ma_f - ma_m)
    seg_gap_s2in = gap_fm[i_max : i_min + 1]
    if len(seg_gap_s2in) == 0 or np.all(np.isnan(seg_gap_s2in)):
        return None
    max_spread_s2in = float(np.nanmax(seg_gap_s2in))
    if not (float(gap_fm[j]) < 0.92 * max_spread_s2in or float(ev["rho_v"]) <= 0.15):
        return None

    if not np.isfinite(c_rel[j - 1]) or sgn * float(c_rel[j] - c_rel[j - 1]) <= 0.0:
        return None
    h_rel = ctx["h_rel"]
    l_rel = ctx["l_rel"]
    rng = float(h_rel[j] - l_rel[j])
    if rng > 0.0:
        pos = (float(c_rel[j] - l_rel[j]) / rng) if side == 1 else (float(h_rel[j] - c_rel[j]) / rng)
        if pos < 0.40:
            return None

    if variant == "V3b_RoleAndBar":
        return {
            **ev,
            "t_pk": i_max,
            "f": f,
            "m": m,
            "s": s,
            "scale_key": scale_key,
            "variant": variant,
        }

    # V3c_TriadMacro: slow-MA non-opposition & anti-old-wave chase guard
    kin_s = ensure_period(ctx, s)
    vs_j = kin_s["v_tilde"][j]
    ma_s = kin_s["ma_rel"]
    if not (np.isfinite(vs_j) and np.isfinite(ma_s[j])):
        return None
    if sgn * float(vs_j) < -0.05:
        return None

    gap_ms_j = sgn * float(ma_m[j] - ma_s[j])
    if gap_ms_j > 0.0:
        seg_gap_all = gap_fm[i_max : j + 1]
        if len(seg_gap_all) == 0 or np.all(np.isnan(seg_gap_all)):
            return None
        max_spread_all = float(np.nanmax(seg_gap_all))
        if gap_ms_j > 1.35 * max_spread_all:
            return None

    return {
        **ev,
        "t_pk": i_max,
        "f": f,
        "m": m,
        "s": s,
        "scale_key": scale_key,
        "variant": variant,
    }


def scan_v3_unified(
    ctx: Dict[str, Any],
    scale_key: str,
    *,
    variant: str = "V3b_RoleAndBar",
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Causal series scan for unified S-Curve v3 with valley/cooldown dedup on accepted hits."""
    if scale_key not in TRIADS:
        raise ValueError(f"Unsupported scale_key={scale_key!r}; expected {tuple(TRIADS)}")
    f, _m, s = TRIADS[scale_key]
    n = int(ctx["n"])
    start_j = max(int(min_j), s + 6)
    if start_j >= n:
        return []

    sides = (1, -1) if side is None else (int(side),)
    cooldown = max(2, f // 4)
    val_tol = max(1, f // 4)

    events: List[Dict[str, Any]] = []
    for sgn in sides:
        last_imin = -999999
        last_j = -999999
        for j in range(start_j, n):
            ev = evaluate_bar_v3(ctx, scale_key, j, sgn, variant=variant)
            if ev is None:
                continue
            imin = int(ev["i_min"])
            if abs(imin - last_imin) <= val_tol or (j - last_j) < cooldown:
                continue
            last_imin = imin
            last_j = j
            events.append(ev)

    events.sort(key=lambda x: (int(x["j"]), -int(x["side"])))
    return events


def detect_signals(
    bars: Sequence[Dict[str, Any]],
    *,
    scale_key: str = "10_20_35",
    variant: str = "V3b_RoleAndBar",
    side: int | None = None,
) -> List[Dict[str, Any]]:
    """Standalone wrapper building `ma_primitives` context from `bars` and running `scan_v3_unified`."""
    f, m, s = TRIADS[scale_key]
    o = [float(b["open"]) for b in bars]
    h = [float(b["high"]) for b in bars]
    l = [float(b["low"]) for b in bars]
    c = [float(b["close"]) for b in bars]
    ctx = precompute_ma_primitives_context(o, h, l, c, periods=(f, m, s))
    return scan_v3_unified(ctx, scale_key, variant=variant, side=side)


__all__ = [
    "VERSION",
    "TRIADS",
    "VARIANTS",
    "evaluate_bar_v3",
    "scan_v3_unified",
    "detect_signals",
]
