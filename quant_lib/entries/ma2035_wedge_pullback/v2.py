"""MA35 Arc/Carrier -> MA20xMA35 Impulse -> Wedge Pullback -> MA3xMA5 Entry v2 (`D-59` / `D-75` / `D-77`).

Why `v2` (discovered across 19 `STR-V2-0012` benchmark samples, keeping frozen `v1.py` `620b82b54510` untouched):
  1. **Fixes permanent `_STATE_CONSUMED` deadlock (`Impulse Re-Arm`, zero new magic constants)**:
     In `v1.py`, if an early shakeout post-cross fails (`d_{f,s} <= 0`, `span > L_span`, or `u_m <= 0`), the
     state machine locks into `_STATE_CONSUMED` permanently until `MA20` dead-crosses `MA35` — even when
     `g_{20,35} > 0` never died and price later launches a clean second directional impulse followed by a
     textbook wedge pullback (`STR-V2-0012/S-0494` @ `s60m 11-05 06:00`, `S-0604` @ `1d 11-16`).
     `v2` replaces dead-end `_STATE_CONSUMED` with `_STATE_WAIT_REARM`: whenever `g_{m,s} > 0` remains alive
     and a fresh dual-forward impulse (`u_m > 0 & u_s > 0 & dg_{m,s} > 0 & d_{prb,m} > 0.50*ATR & MA_f,u > MA_s
     & g_{f,u} > 0`) emerges, the machine re-arms `c0 = i, g_max = g_i, wave_num += 1` (also supporting mid-trend
     carrier entry from `IDLE` if `MA_s` is in `arc_dir | line_dir`).
  2. **Suppresses opposite-color SMA window-dropout premature triggers (`V2B_Rearm_DirCandleHold`, zero constants)**:
     In `STR-V2-0012/S-0744` (`3m short 05:00 -> 05:03`), `S-0742`, and `S-0667`, `MA3 x MA5` fires 1 bar early on
     an opposite-color candle (`sgn * (C - O) < 0`) due to 5-bar SMA window dropout. `V2B` sets `cross_armed=True`
     inside `IN_WEDGE` and waits up to 3 bars for the first non-opposite candle (`sgn * (C - O) >= 0`) with
     `g_{f,u} > 0 & u_f > 0` to confirm entry.

Exact Mathematical Formulation (pure continuous OHLC, `p0 = C[0]` origin shift, affine/scale invariant):
  Reuses `quant_lib.regimes.ma_primitives` (`scan_ma_arc`, `scan_ma_line`, Wilder `ATR_14`).
  Periods default to `(p_f, p_u, p_m, p_s) = (3, 5, 20, 35)`, direction `sigma in {+1, -1}`:
    - `g_{m,s}(t) = sigma * (MA_m(t) - MA_s(t))`, `g_{f,u}(t) = sigma * (MA_f(t) - MA_u(t))`
    - `u_p(t) = sigma * v_p(t)`, `u_bar_p(t) = sigma * v_bar_p(t)`
    - `probe_t = L_rel[t]` (`+1`) / `-H_rel[t]` (`-1`), `d_{prb,m}(t) = probe_t - sigma * MA_m(t)`
    - `dir_body(t) = sigma * (C_rel[t] - O_rel[t])`
    - States: `0: IDLE`, `1: IMPULSE_WAIT_SEP`, `2: IN_WEDGE`, `3: WAIT_REARM`
  Three registered variants (`V2_VARIANTS`):
    1. `V2A_ImpulseRearm_DualJaw`: Wave-1 `MA20xMA35` (requiring `MA35` arc in `1.5*p_s`) + Impulse Re-Arm from
       `WAIT_REARM` (or `IDLE` with `MA35` arc/line carrier) + `min_{[pb_start..i]} u_m > 0 & u_s(i) > 0 & g_{m,s}(i) >= 0.85 * g_max`.
    2. `V2B_Rearm_DirCandleHold`: Same as `V2A`, plus `cross_armed` holds up to 3 bars in `IN_WEDGE` when `dir_body(i) < 0`
       until the first non-opposite confirming candle `dir_body(i) >= 0 & g_{f,u}(i) > 0 & u_f(i) > 0`.
    3. `V2C_Rearm_SmoothPinch`: Same Re-Arm state machine as `V2A`, with relaxed second-wave pinch tolerance
       (`min_{[pb_start..i]} u_bar_m > -0.02 & u_s(i) > 0 & g_{m,s}(i) >= 0.60 * g_max`, covers `S-0736`).

Plain-Chinese meaning & failure boundary:
  - 在看什么：保留 `v1` 的核心骨架（`MA35` 先成弧、`MA20` 穿 `MA35` 后回踩进夹角且不破坏双线继续张开、`MA3` 顺穿 `MA5` 确认）；新增两项进化：① 前波洗盘失败但 20-35 没死叉时，一旦重新拉出顺向加速脉冲就自动重新上膛（抓回 `S-0494/S-0604`）；② 如果交叉瞬间恰好踩在反向阴/阳线上（如 `S-0744`），不抢跑，最多等 3 根顺向 K 线确认后再扣扳机。
  - 什么时候会错：在小周期横盘摩擦区或 `5m` 高噪声环境下，单纯均线触发仍容易受震荡干扰；放宽缩口保留率至 `0.60`（`V2C`）也会把更多衰退二波放进来。需要搭配大均线背景或 S-Curve 多均线顺排过滤，或用于 `60m~1d` 中大周期。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.ma2035_wedge_pullback.v1 import (  # noqa: E402
    _compute_unified_stop_raw,
    _safe_tick_causal,
)
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    ensure_period,
    precompute_ma_primitives_context,
    scan_ma_arc,
    scan_ma_line,
)

VERSION = "2.0.0-ma2035wedge-rearm"

V2_VARIANTS: Tuple[str, ...] = (
    "V2A_ImpulseRearm_DualJaw",
    "V2B_Rearm_DirCandleHold",
    "V2C_Rearm_SmoothPinch",
)

_STATE_IDLE = 0
_STATE_WAIT_SEP = 1
_STATE_IN_WEDGE = 2
_STATE_WAIT_REARM = 3


def _scan_one_side_v2(
    ctx: Dict[str, Any],
    *,
    side: int,
    variant: str,
    p_fast: int,
    p_ultra: int,
    p_mid: int,
    p_slow: int,
    min_j: int,
) -> List[Dict[str, Any]]:
    """Run strictly causal v2 Re-Arming wedge scan for `side in (+1, -1)`."""
    n = int(ctx["n"])
    if n <= p_slow + 6:
        return []

    sgn = float(side)
    atr: np.ndarray = ctx["atr"]
    o_rel: np.ndarray = ctx["o_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]

    k_f = ensure_period(ctx, p_fast)
    k_u = ensure_period(ctx, p_ultra)
    k_m = ensure_period(ctx, p_mid)
    k_s = ensure_period(ctx, p_slow)

    ma_f = k_f["ma_rel"]
    ma_u = k_u["ma_rel"]
    ma_m = k_m["ma_rel"]
    ma_s = k_s["ma_rel"]

    u_f = sgn * k_f["v"]
    u_m = sgn * k_m["v"]
    u_s = sgn * k_s["v"]
    ub_m = sgn * k_m["v_bar"]

    arc_s = scan_ma_arc(ctx, p_slow, max_age_p=1.50)
    ln_s = scan_ma_line(ctx, p_slow)
    if side == 1:
        arc_flag = arc_s["arc_up"] | arc_s["rev_arc_up"] | arc_s["arc_to_line_up"]
        line_s_flag = ln_s["line_up"] | arc_s["arc_to_line_up"]
        s_probe = l_rel
        s_imp = h_rel
    else:
        arc_flag = arc_s["arc_dn"] | arc_s["rev_arc_dn"] | arc_s["arc_to_line_dn"]
        line_s_flag = ln_s["line_dn"] | arc_s["arc_to_line_dn"]
        s_probe = -h_rel
        s_imp = -l_rel

    g_ms = sgn * (ma_m - ma_s)
    g_fu = sgn * (ma_f - ma_u)
    d_prb_m = s_probe - sgn * ma_m
    d_c_m = sgn * (c_rel - ma_m)
    d_c_s = sgn * (c_rel - ma_s)
    d_f_s = sgn * (ma_f - ma_s)
    d_u_s = sgn * (ma_u - ma_s)
    s_c = sgn * c_rel
    dir_body = sgn * (c_rel - o_rel)

    is_hold_candle = variant == "V2B_Rearm_DirCandleHold"
    is_smooth_pinch = variant == "V2C_Rearm_SmoothPinch"

    lookback_arc = max(12, int(round(1.50 * float(p_slow))))
    max_span = max(15, int(round((1.80 if is_smooth_pinch else 1.50) * float(p_slow))))

    state = _STATE_IDLE
    c0 = -1
    wave_num = 0
    sep_ok = False
    pb_start = -1
    t_pk = -1
    imp_ext = -1e30
    g_max = 0.0
    cross_armed = False
    arm_age = 0
    hits: List[Dict[str, Any]] = []

    start_i = max(p_slow + 5, 1)
    eps_u = 1e-10
    for i in range(start_i, n):
        atr_i = float(atr[i])
        g_i = float(g_ms[i])
        g_prev = float(g_ms[i - 1])
        if not (np.isfinite(atr_i) and atr_i > 0.0 and np.isfinite(g_i) and np.isfinite(g_prev)):
            continue
        eps_px = 1e-10 * atr_i

        # 1. Wave-1 MA_m x MA_s directional cross
        if g_prev <= eps_px and g_i > eps_px:
            w0 = max(0, i - lookback_arc)
            if bool(np.any(arc_flag[w0 : i + 1])):
                state = _STATE_WAIT_SEP
                c0 = i
                wave_num = 1
                t_pk = i
                imp_ext = float(s_imp[i])
                g_max = g_i
                pb_start = -1
                cross_armed = False
                arm_age = 0
                sep_ok = bool(
                    float(d_prb_m[i]) > eps_px
                    and float(d_f_s[i]) > eps_px
                    and float(d_u_s[i]) > eps_px
                    and float(g_fu[i]) > eps_px
                )
            else:
                state = _STATE_IDLE
                wave_num = 0
                cross_armed = False
                arm_age = 0
            continue

        if g_i <= eps_px:
            state = _STATE_IDLE
            wave_num = 0
            cross_armed = False
            arm_age = 0
            continue

        # 2. Impulse Re-Arm when MA_m > MA_s stays alive after prior washout or hit
        if state in (_STATE_IDLE, _STATE_WAIT_REARM):
            s_carrier_ok = True if state == _STATE_WAIT_REARM else bool(arc_flag[i] or line_s_flag[i])
            if (
                s_carrier_ok
                and float(u_m[i]) > eps_u
                and float(u_s[i]) > eps_u
                and (g_i - g_prev) > eps_px
                and float(d_prb_m[i]) > 0.50 * atr_i
                and float(d_f_s[i]) > eps_px
                and float(d_u_s[i]) > eps_px
                and float(g_fu[i]) > eps_px
            ):
                state = _STATE_WAIT_SEP
                c0 = i
                wave_num = wave_num + 1 if wave_num >= 1 else 2
                t_pk = i
                imp_ext = float(s_imp[i])
                g_max = g_i
                pb_start = -1
                cross_armed = False
                arm_age = 0
                sep_ok = True
            continue

        if (i - c0) > max_span:
            state = _STATE_WAIT_REARM
            cross_armed = False
            arm_age = 0
            continue

        if g_i > g_max:
            g_max = g_i

        # Floor integrity: once separated, MA3 and MA5 must stay strictly on trend side of MA_s
        if sep_ok and (float(d_f_s[i]) <= eps_px or float(d_u_s[i]) <= eps_px):
            state = _STATE_WAIT_REARM
            cross_armed = False
            arm_age = 0
            continue

        if state == _STATE_WAIT_SEP:
            si_val = float(s_imp[i])
            if si_val >= imp_ext:
                imp_ext = si_val
                t_pk = i

            if (
                float(d_prb_m[i]) > eps_px
                and float(d_f_s[i]) > eps_px
                and float(d_u_s[i]) > eps_px
                and (float(g_fu[i]) > eps_px or float(d_c_m[i]) > 0.50 * atr_i)
            ):
                sep_ok = True

            if sep_ok and float(d_prb_m[i]) <= eps_px and (float(g_fu[i]) <= eps_px or float(g_fu[i - 1]) <= eps_px):
                d_fm = float(sgn * (ma_f[i] - ma_m[i]))
                if (
                    min(float(d_c_m[i]), d_fm) <= 0.25 * atr_i
                    or float(d_prb_m[i]) <= -0.15 * atr_i
                ):
                    state = _STATE_IN_WEDGE
                    pb_start = i
                    cross_armed = False
                    arm_age = 0

        if state == _STATE_IN_WEDGE:
            if is_smooth_pinch:
                if float(ub_m[i]) <= -0.02:
                    state = _STATE_WAIT_REARM
                    cross_armed = False
                    arm_age = 0
                    continue
            else:
                if float(u_m[i]) <= eps_u:
                    state = _STATE_WAIT_REARM
                    cross_armed = False
                    arm_age = 0
                    continue

            gfu_i = float(g_fu[i])
            gfu_prev = float(g_fu[i - 1])
            uf_i = float(u_f[i])
            dcs_i = float(d_c_s[i])
            us_i = float(u_s[i])
            um_i = float(u_m[i])
            dg_i = g_i - g_prev
            pb_c_min = float(np.min(s_c[pb_start : i + 1]))

            def _eval_jaw() -> bool:
                if is_smooth_pinch:
                    min_ubm = float(np.min(ub_m[pb_start : i + 1]))
                    return (min_ubm > -0.02) and (us_i > eps_u) and (g_i >= 0.60 * g_max)
                min_um = float(np.min(u_m[pb_start : i + 1]))
                return (min_um > eps_u) and (us_i > eps_u) and (g_i >= 0.85 * g_max)

            def _emit_hit() -> None:
                hits.append(
                    {
                        "j": int(i),
                        "sig_idx": int(i),
                        "side": int(side),
                        "variant": variant,
                        "wave_num": int(wave_num),
                        "c0": int(c0),
                        "t_pk": int(max(c0, min(t_pk, i))),
                        "pb_start": int(pb_start),
                        "span_from_cross": int(i - c0),
                        "pb_len": int(i - pb_start),
                        "g_ms_atr": round(g_i / atr_i, 4),
                        "dg_ms_atr": round(dg_i / atr_i, 4),
                        "g_retain": round(g_i / max(g_max, 1e-12), 4),
                        "u_mid": round(um_i, 4),
                        "u_slow": round(us_i, 4),
                    }
                )

            if is_hold_candle:
                body_i = float(dir_body[i])
                if not cross_armed:
                    if gfu_prev <= eps_px and gfu_i > eps_px:
                        real_turn = (
                            uf_i > eps_u
                            and dcs_i > eps_px
                            and (float(s_c[i]) - pb_c_min) > eps_px
                        )
                        if real_turn:
                            if body_i >= -eps_px:
                                if _eval_jaw() and i >= int(min_j):
                                    _emit_hit()
                                state = _STATE_WAIT_REARM
                                cross_armed = False
                                arm_age = 0
                            else:
                                cross_armed = True
                                arm_age = 0
                    elif float(d_prb_m[i]) > 0.50 * atr_i and gfu_i > 0.15 * atr_i:
                        state = _STATE_WAIT_REARM
                        cross_armed = False
                        arm_age = 0
                else:
                    arm_age += 1
                    if gfu_i <= eps_px:
                        cross_armed = False
                        arm_age = 0
                        if float(d_prb_m[i]) > 0.50 * atr_i and gfu_i > 0.15 * atr_i:
                            state = _STATE_WAIT_REARM
                    elif body_i >= -eps_px and uf_i > eps_u and dcs_i > eps_px and (float(s_c[i]) - pb_c_min) > eps_px:
                        if _eval_jaw() and i >= int(min_j):
                            _emit_hit()
                        state = _STATE_WAIT_REARM
                        cross_armed = False
                        arm_age = 0
                    elif arm_age >= 3:
                        state = _STATE_WAIT_REARM
                        cross_armed = False
                        arm_age = 0
            else:
                if gfu_prev <= eps_px and gfu_i > eps_px:
                    real_turn = (
                        uf_i > eps_u
                        and dcs_i > eps_px
                        and (float(s_c[i]) - pb_c_min) > eps_px
                    )
                    if not real_turn:
                        continue
                    if _eval_jaw() and i >= int(min_j):
                        _emit_hit()
                    state = _STATE_WAIT_REARM
                elif float(d_prb_m[i]) > 0.50 * atr_i and gfu_i > 0.15 * atr_i:
                    state = _STATE_WAIT_REARM

    return hits


def scan_wedge_pullback_v2(
    ctx: Dict[str, Any],
    *,
    variant: str = "V2B_Rearm_DirCandleHold",
    p_fast: int = 3,
    p_ultra: int = 5,
    p_mid: int = 20,
    p_slow: int = 35,
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Scan causal v2 Re-Arming MA20xMA35 wedge pullback + MA3xMA5 triggers on a `ma_primitives` ctx."""
    if variant not in V2_VARIANTS:
        raise ValueError(f"Unsupported variant={variant!r}; expected one of {V2_VARIANTS}")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    for p in (p_fast, p_ultra, p_mid, p_slow):
        ensure_period(ctx, int(p))

    sides = (1, -1) if side is None else (int(side),)
    out: List[Dict[str, Any]] = []
    for sgn in sides:
        out.extend(
            _scan_one_side_v2(
                ctx,
                side=sgn,
                variant=variant,
                p_fast=int(p_fast),
                p_ultra=int(p_ultra),
                p_mid=int(p_mid),
                p_slow=int(p_slow),
                min_j=int(min_j),
            )
        )
    out.sort(key=lambda x: (int(x["j"]), -int(x["side"])))
    return out


def scan_wedge_pullback_v2_bars(
    bars: Sequence[Dict[str, Any]],
    symbol: str,
    tf: str = "60m",
    *,
    variant: str = "V2B_Rearm_DirCandleHold",
    p_fast: int = 3,
    p_ultra: int = 5,
    p_mid: int = 20,
    p_slow: int = 35,
    min_stop_ticks: float = 8.0,
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Incubator/Backtest-compatible v2 bar scanner returning `sig_idx, side, sl_price, entry_idx, entry_p, wave_num, note`."""
    _ = tf
    n = len(bars)
    if n < int(p_slow) + 15:
        return []

    o_raw = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h_raw = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l_raw = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c_raw = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    tick = float(_safe_tick_causal(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []

    ctx = precompute_ma_primitives_context(
        o_raw, h_raw, l_raw, c_raw, periods=(int(p_fast), int(p_ultra), int(p_mid), int(p_slow))
    )
    hits = scan_wedge_pullback_v2(
        ctx,
        variant=variant,
        p_fast=p_fast,
        p_ultra=p_ultra,
        p_mid=p_mid,
        p_slow=p_slow,
        side=side,
        min_j=min_j,
    )

    out: List[Dict[str, Any]] = []
    for hit in hits:
        j = int(hit["j"])
        sd = int(hit["side"])
        t_pk = int(hit["t_pk"])
        entry_p = float(c_raw[j])
        if not (math.isfinite(entry_p) and entry_p > 0.0):
            continue
        sl_eff, risk = _compute_unified_stop_raw(h_raw, l_raw, c_raw, t_pk, j, sd, tick)
        if not (math.isfinite(sl_eff) and sl_eff > 0.0 and math.isfinite(risk) and risk > 0.0):
            continue
        if (risk / tick) < float(min_stop_ticks):
            continue
        stop_t = int(round(risk / tick))
        out.append(
            {
                "sig_idx": j,
                "side": sd,
                "sl_price": sl_eff,
                "entry_idx": j,
                "entry_p": entry_p,
                "wave_num": int(hit["wave_num"]),
                "c0": int(hit["c0"]),
                "t_pk": t_pk,
                "pb_start": int(hit["pb_start"]),
                "span_from_cross": int(hit["span_from_cross"]),
                "g_ms_atr": hit["g_ms_atr"],
                "dg_ms_atr": hit["dg_ms_atr"],
                "note": (
                    f"20-35夹角回踩v2(w{hit['wave_num']},{variant}) span={hit['span_from_cross']}b "
                    f"g={hit['g_ms_atr']:.2f}A stop={stop_t}t"
                ),
            }
        )
    return out


def detect_signals_v2(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    *,
    variant: str = "V2B_Rearm_DirCandleHold",
    min_stop_ticks: float = 8.0,
) -> List[Dict[str, Any]]:
    """Standard `ENTRY_FN` / `detect_signals` wrapper for v2."""
    _ = bars_by_tf
    return scan_wedge_pullback_v2_bars(
        bars,
        symbol,
        tf=tf,
        variant=variant,
        min_stop_ticks=min_stop_ticks,
    )


__all__ = [
    "VERSION",
    "V2_VARIANTS",
    "scan_wedge_pullback_v2",
    "scan_wedge_pullback_v2_bars",
    "detect_signals_v2",
]
