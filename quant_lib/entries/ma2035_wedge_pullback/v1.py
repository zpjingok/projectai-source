"""MA35 Arc -> MA20xMA35 Cross -> First Wedge Pullback -> MA3xMA5 Entry (`v1.py`, `D-59` / `D-75`).

Exact Mathematical Formulation (for periods `(p_f, p_u, p_m, p_s) = (3, 5, 20, 35)`, continuous OHLC bar order):
  All prices are origin-shifted (`X_rel = X - C_0`) and normalized by strictly causal Wilder `ATR_14(t)`
  via `quant_lib.regimes.ma_primitives`. Let directional sign `sigma in {+1, -1}` (+1 long, -1 short):
    - `MA_p(t) = SMA_p(C_rel)[t]`
    - `g_{m,s}(t) = sigma * (MA_m(t) - MA_s(t))`        (mid-slow wedge spread)
    - `g_{f,u}(t) = sigma * (MA_f(t) - MA_u(t))`        (fast trigger spread MA3 - MA5)
    - `u_p(t) = sigma * (MA_p(t) - MA_p(t-1)) / ATR_14(t)`  (directional 1-bar MA velocity)
    - `u_bar_p(t) = sigma * v_bar_p(t)`                 (smoothed scale-invariant velocity)
    - `probe_t = L_rel[t]` if `sigma = +1` else `H_rel[t]`
    - `d_{prb,m}(t) = sigma * (probe_t - MA_m(t))`      (<= 0 means pullback probed into MA20)
    - `d_{C,m}(t) = sigma * (C_rel[t] - MA_m(t))`, `d_{C,s}(t) = sigma * (C_rel[t] - MA_s(t))`
    - `d_{f,s}(t) = sigma * (MA_f(t) - MA_s(t))`, `d_{u,s}(t) = sigma * (MA_u(t) - MA_s(t))`

  Causal 4-State Machine (`0: IDLE`, `1: IMPULSE_WAIT_SEP`, `2: IN_FIRST_WEDGE`, `3: CONSUMED`):
    1. Entry into `IMPULSE_WAIT_SEP` (`c0 = i`):
       On directional cross `g_{m,s}(i-1) <= 0 AND g_{m,s}(i) > 0`, require `MA_s` to have exhibited
       a directional arc (`arc_dir | rev_arc_dir | arc_to_line_dir` from `ma_primitives/arc.py`) within
       `[max(0, i - round(1.5 * p_s)), i]` (disabled only in ablation `W2_NoArcGate`).
       (In `W3_PinchOrCross` only: while in `CONSUMED` with `g_{m,s}(i) > 0` and `arc_to_line_dir[i]`,
        if a recent pinch valley `0 < g_{m,s}(t_pinch) <= 0.30 * ATR_14(i)` re-expands for 3 bars with
        `d_{prb,m}(i) > 0`, allow re-entering `IMPULSE_WAIT_SEP` from `c0 = t_pinch`.)
    2. Separation & Floor Integrity:
       If `g_{m,s}(i) <= 0` -> `IDLE`. If `(i - c0) > L_span` (`round(1.5*p_s)=52`, or `round(1.8*p_s)=63` for `W3`)
       -> `CONSUMED`. Track running peak spread `g_max = max(g_max, g_{m,s})` and impulse extreme bar `t_pk`.
       `sep_ok` becomes True once `d_{prb,m}(i) > 0 AND d_{f,s}(i) > 0 AND d_{u,s}(i) > 0 AND
       (g_{f,u}(i) > 0 OR d_{C,m}(i) > 0.5 * ATR_14(i))`.
       Once `sep_ok` holds, if either fast line violates `MA_s` (`d_{f,s}(i) <= 0 OR d_{u,s}(i) <= 0`) -> `CONSUMED`.
    3. Entry into `IN_FIRST_WEDGE` (`pb_start = i`):
       When `sep_ok` is True and `state == IMPULSE_WAIT_SEP`, enter `IN_FIRST_WEDGE` on first bar where:
       `d_{prb,m}(i) <= 0 AND (g_{f,u}(i) <= 0 OR g_{f,u}(i-1) <= 0)` and meaningful depth holds:
       `min(d_{C,m}(i), sigma * (MA_f(i) - MA_m(i))) <= 0.25 * ATR_14(i) OR d_{prb,m}(i) <= -0.15 * ATR_14(i)`.
    4. Anti-Window-Dropout `MA3xMA5` Trigger & 5 Variant Jaw Integrity Checks at bar `j = i`:
       Trigger candidate fires on the first bar in `IN_FIRST_WEDGE` satisfying:
         `g_{f,u}(i) > 0 AND g_{f,u}(i) > g_{f,u}(i-1) AND u_f(i) > 0 AND d_{C,s}(i) > 0
          AND sigma * C_rel[i] > min_{t in [pb_start..i]}(sigma * C_rel[t])`.
       Variant jaw checks (`ok_jaw`):
         - `W1_StrictExpand`: `min_{[pb_start..i]} u_m > 0 AND (g_{m,s}(i) - g_{m,s}(i-1) > 0) AND g_{m,s}(i) > g_{m,s}(max(c0, pb_start-1))`
         - `W2_DualForwardJaw`: `min_{[pb_start..i]} u_m > 0 AND u_s(i) > 0 AND g_{m,s}(i) >= 0.85 * g_max`
         - `W3_PinchOrCross`: pinch-reset enabled + `min_{[pb_start..i]} u_bar_m > -0.02 AND u_s(i) > 0 AND g_{m,s}(i) >= 0.60 * g_max`
         - `W2_NoArcGate`: identical to `W2_DualForwardJaw` without the `MA35` arc check
         - `W2_AllowRepeat`: identical to `W2_DualForwardJaw` except post-trigger resets to `IMPULSE_WAIT_SEP` (`sep_ok=False`)
       If `u_m(i) <= 0` (for `W1/W2/W2_*`) or `IN_FIRST_WEDGE` exits upward (`d_{prb,m}(i) > 0.5*ATR AND g_{f,u}(i) > 0.15*ATR`)
       without firing, the first-wedge quota transitions to `CONSUMED`.
    5. Unified Stop Loss (`compute_unified_stop` on unshifted OHLC):
       `pb_ext = min(L[t_pk : j+1])` (long) or `max(H[t_pk : j+1])` (short); `sl_raw = pb_ext - sigma * tick`;
       `risk = max(sigma * (C[j] - sl_raw), 2 * tick)`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：先等 `MA35` 画出翻转圆弧、`MA20` 顺向穿过 `MA35` 拉出一段空间后，价格首次回踩落进 `MA20` 与 `MA35` 的夹角里（允许单根影线触及甚至微刺 `MA35`，但 `MA3/MA5` 不能穿破 `MA35`），且回调期间 `MA20` 和 `MA35` 的顺向张开趋势没有被破坏，最后在 `MA3` 顺向重穿 `MA5` 拐头那根 K 线入场。
  - 怎么算：用因果 4 态机锁死“只做穿越后的首次进夹角”，同时过滤掉价格下跌时因 `SMA3/5` 退窗导致的假金叉（要求 `MA3` 自身同向加速且收盘高于回踩谷值）。
  - 什么时候会错：① 在宽幅震荡市里，`MA35` 刚拐平、`MA20` 穿越后容易在 `MA35` 附近反复摩擦（通过 `sep_ok` 脱离与 `MA35` 圆弧门槛抑制）；② 交叉很久之后才出现的二波缩口（如 `S-0736` 距交叉 42 根且开口回缩 40%）不在 `W1/W2` 首波覆盖内，交由 `W3` 独立检验；③ 大周期强反向压制时若不配大线背景或顺势离场，小周期仍易遭遇冲高回落。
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

from e08_backtest import core_v1 as core  # noqa: E402
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    ensure_period,
    precompute_ma_primitives_context,
    scan_ma_arc,
)

VERSION = "1.0.0-ma2035wedge"

VARIANTS: Tuple[str, ...] = (
    "W1_StrictExpand",
    "W2_DualForwardJaw",
    "W3_PinchOrCross",
    "W2_NoArcGate",
    "W2_AllowRepeat",
)

_STATE_IDLE = 0
_STATE_WAIT_SEP = 1
_STATE_IN_WEDGE = 2
_STATE_CONSUMED = 3


def _safe_tick_causal(symbol: str, bars: Sequence[Dict[str, Any]] | None = None) -> float:
    """Return official domestic tick or causally infer power-of-10 tick from warmup prefix."""
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        pass
    if bars:
        prefix = bars[: min(len(bars), 120)]
        vals: List[float] = []
        for b in prefix:
            vals.extend((float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])))
        diffs = [round(abs(vals[i] - vals[i - 1]), 6) for i in range(1, len(vals))]
        pos = [d for d in diffs if d > 1e-7]
        if pos:
            md = min(pos)
            exp = math.floor(math.log10(md) + 1e-9)
            return float(10.0 ** exp)
    return 0.01


def _compute_unified_stop_raw(
    h_raw: np.ndarray, l_raw: np.ndarray, c_raw: np.ndarray, t_pk: int, j: int, side: int, tick: float
) -> Tuple[float, float]:
    """Compute unified pullback-extreme stop (`pb_ext +- 1 tick`, `>= 2 ticks`) on raw OHLC."""
    cj = float(c_raw[j])
    if side == 1:
        pb_ext = float(np.min(l_raw[t_pk : j + 1]))
        sl_raw = pb_ext - tick
        risk = max(cj - sl_raw, 2.0 * tick)
        sl_eff = cj - risk
    else:
        pb_ext = float(np.max(h_raw[t_pk : j + 1]))
        sl_raw = pb_ext + tick
        risk = max(sl_raw - cj, 2.0 * tick)
        sl_eff = cj + risk
    return float(sl_eff), float(risk)


def _scan_one_side(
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
    """Run causal directional scan for `side in (+1, -1)` ensuring exact mirror symmetry."""
    n = int(ctx["n"])
    if n <= p_slow + 6:
        return []

    sgn = float(side)
    atr: np.ndarray = ctx["atr"]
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
    if side == 1:
        arc_flag = arc_s["arc_up"] | arc_s["rev_arc_up"] | arc_s["arc_to_line_up"]
        a2l_flag = arc_s["arc_to_line_up"]
        s_probe = l_rel
        s_imp = h_rel
    else:
        arc_flag = arc_s["arc_dn"] | arc_s["rev_arc_dn"] | arc_s["arc_to_line_dn"]
        a2l_flag = arc_s["arc_to_line_dn"]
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

    use_arc_gate = variant != "W2_NoArcGate"
    allow_pinch = variant == "W3_PinchOrCross"
    allow_repeat = variant == "W2_AllowRepeat"

    lookback_arc = max(12, int(round(1.50 * float(p_slow))))
    max_span = max(15, int(round((1.80 if allow_pinch else 1.50) * float(p_slow))))

    state = _STATE_IDLE
    c0 = -1
    sep_ok = False
    pb_start = -1
    t_pk = -1
    imp_ext = -1e30
    g_max = 0.0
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

        # 1. MA20 x MA35 directional cross reset
        if g_prev <= eps_px and g_i > eps_px:
            arc_ok = True
            if use_arc_gate:
                w0 = max(0, i - lookback_arc)
                arc_ok = bool(np.any(arc_flag[w0 : i + 1]))
            if arc_ok:
                state = _STATE_WAIT_SEP
                c0 = i
                t_pk = i
                imp_ext = float(s_imp[i])
                g_max = g_i
                pb_start = -1
                sep_ok = bool(
                    float(d_prb_m[i]) > eps_px
                    and float(d_f_s[i]) > eps_px
                    and float(d_u_s[i]) > eps_px
                    and float(g_fu[i]) > eps_px
                )
            else:
                state = _STATE_IDLE
            continue

        if g_i <= eps_px:
            state = _STATE_IDLE
            continue

        # Optional W3 pinch-and-reopen reset from CONSUMED
        if state == _STATE_CONSUMED and allow_pinch and bool(a2l_flag[i]) and i >= 4:
            if (
                (float(g_ms[i]) - float(g_ms[i - 1])) > eps_px
                and (float(g_ms[i - 1]) - float(g_ms[i - 2])) > eps_px
                and (float(g_ms[i - 2]) - float(g_ms[i - 3])) > eps_px
                and float(g_ms[i - 3]) <= 0.30 * atr_i
                and float(d_prb_m[i]) > eps_px
                and float(d_u_s[i]) > eps_px
            ):
                state = _STATE_WAIT_SEP
                c0 = i - 3
                t_pk = i
                imp_ext = float(s_imp[i])
                g_max = g_i
                pb_start = -1
                sep_ok = bool(float(g_fu[i]) > eps_px)
                continue

        if state in (_STATE_IDLE, _STATE_CONSUMED):
            continue

        if (i - c0) > max_span:
            state = _STATE_CONSUMED
            continue

        if g_i > g_max:
            g_max = g_i

        # Floor survival: once separated, MA3 and MA5 must stay strictly on trend side of MA35
        if sep_ok and (float(d_f_s[i]) <= eps_px or float(d_u_s[i]) <= eps_px):
            state = _STATE_CONSUMED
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

        if state == _STATE_IN_WEDGE:
            um_i = float(u_m[i])
            if not allow_pinch and um_i <= eps_u:
                state = _STATE_CONSUMED
                continue

            gfu_i = float(g_fu[i])
            gfu_prev = float(g_fu[i - 1])
            uf_i = float(u_f[i])
            dcs_i = float(d_c_s[i])

            # Anti-window-dropout MA3 x MA5 cross trigger
            if gfu_prev <= eps_px and gfu_i > eps_px:
                pb_c_min = float(np.min(s_c[pb_start : i + 1]))
                real_turn = (
                    uf_i > eps_u
                    and dcs_i > eps_px
                    and (float(s_c[i]) - pb_c_min) > eps_px
                )
                if not real_turn:
                    # Stay in IN_WEDGE if pullback is still alive
                    continue

                us_i = float(u_s[i])
                dg_i = g_i - g_prev
                if variant == "W1_StrictExpand":
                    min_um = float(np.min(u_m[pb_start : i + 1]))
                    g_ref = float(g_ms[max(c0, pb_start - 1)])
                    ok_jaw = (min_um > eps_u) and (dg_i > eps_px) and ((g_i - g_ref) > eps_px)
                elif variant in ("W2_DualForwardJaw", "W2_NoArcGate", "W2_AllowRepeat"):
                    min_um = float(np.min(u_m[pb_start : i + 1]))
                    ok_jaw = (min_um > eps_u) and (us_i > eps_u) and (g_i >= 0.85 * g_max)
                elif variant == "W3_PinchOrCross":
                    min_ubm = float(np.min(ub_m[pb_start : i + 1]))
                    ok_jaw = (min_ubm > -0.02) and (us_i > eps_u) and (g_i >= 0.60 * g_max)
                else:
                    raise ValueError(f"Unsupported variant={variant!r}")

                if ok_jaw and i >= int(min_j):
                    hits.append(
                        {
                            "j": int(i),
                            "sig_idx": int(i),
                            "side": int(side),
                            "variant": variant,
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

                if allow_repeat:
                    state = _STATE_WAIT_SEP
                    sep_ok = False
                    pb_start = -1
                    t_pk = i
                    imp_ext = float(s_imp[i])
                else:
                    state = _STATE_CONSUMED
            elif float(d_prb_m[i]) > 0.50 * atr_i and gfu_i > 0.15 * atr_i:
                # Exited wedge cleanly without firing -> first-wedge quota consumed
                state = _STATE_CONSUMED

    return hits


def scan_wedge_pullback(
    ctx: Dict[str, Any],
    *,
    variant: str = "W2_DualForwardJaw",
    p_fast: int = 3,
    p_ultra: int = 5,
    p_mid: int = 20,
    p_slow: int = 35,
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Scan causal MA20xMA35 first wedge pullback + MA3xMA5 triggers on a `ma_primitives` ctx."""
    if variant not in VARIANTS:
        raise ValueError(f"Unsupported variant={variant!r}; expected one of {VARIANTS}")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    for p in (p_fast, p_ultra, p_mid, p_slow):
        ensure_period(ctx, int(p))

    sides = (1, -1) if side is None else (int(side),)
    out: List[Dict[str, Any]] = []
    for sgn in sides:
        out.extend(
            _scan_one_side(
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


def scan_wedge_pullback_bars(
    bars: Sequence[Dict[str, Any]],
    symbol: str,
    tf: str = "60m",
    *,
    variant: str = "W2_DualForwardJaw",
    p_fast: int = 3,
    p_ultra: int = 5,
    p_mid: int = 20,
    p_slow: int = 35,
    min_stop_ticks: float = 8.0,
    side: int | None = None,
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Incubator/Backtest-compatible bar scanner returning `sig_idx, side, sl_price, entry_idx, entry_p, note`."""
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
    hits = scan_wedge_pullback(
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
                "c0": int(hit["c0"]),
                "t_pk": t_pk,
                "pb_start": int(hit["pb_start"]),
                "span_from_cross": int(hit["span_from_cross"]),
                "g_ms_atr": hit["g_ms_atr"],
                "dg_ms_atr": hit["dg_ms_atr"],
                "note": (
                    f"20-35夹角首次回踩({variant}) span={hit['span_from_cross']}b "
                    f"g={hit['g_ms_atr']:.2f}A stop={stop_t}t"
                ),
            }
        )
    return out


def detect_signals(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    *,
    variant: str = "W2_DualForwardJaw",
    min_stop_ticks: float = 8.0,
) -> List[Dict[str, Any]]:
    """Standard `ENTRY_FN` / `detect_signals` wrapper."""
    _ = bars_by_tf
    return scan_wedge_pullback_bars(
        bars,
        symbol,
        tf=tf,
        variant=variant,
        min_stop_ticks=min_stop_ticks,
    )


__all__ = [
    "VERSION",
    "VARIANTS",
    "scan_wedge_pullback",
    "scan_wedge_pullback_bars",
    "detect_signals",
]
