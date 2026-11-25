"""Single-MA geometric primitives shared kernel & multi-scale Lego combinator (`D-59`).

Mathematical coordinates (pure continuous OHLC bar sequence, zero calendar params `D-75`):
  1. Origin shift (`p0 = closes[0]`) + Wilder causal ATR(14):
     - Guarantees exact affine-mirror symmetry (`P' = K - P`, `side -> -side`)
       and price-scale invariance (`P'' = c * P`).
  2. Arbitrary integer MA period `p >= 3` (`DEFAULT_PERIODS = (3, 5, 10, 20, 35, 50, 60, 120)`):
     - SMA_p(t) = (1/p) * sum_{k=0}^{p-1} C_{t-k}
     - Raw normalized velocity: v_p(t) = (SMA_p(t) - SMA_p(t-1)) / max(ATR_14(t), eps)
     - Random-walk scale-invariant velocity: v_tilde_p(t) = sqrt(p) * v_p(t)
     - Smoothed velocity v_bar_p(t) = SMA_{k_sm}(v_tilde_p) with k_sm = max(1, floor(0.10 * p))
     - Scale-invariant chord angular rate / curvature over step h_p = max(2, floor(0.25 * p)):
         a_tilde_p(t) = p * (v_bar_p(t) - v_bar_p(t - h_p)) / h_p
                      = p^(3/2) * (v_bar_raw_p(t) - v_bar_raw_p(t - h_p)) / h_p
       Notice why h_p & k_sm scale linearly with p: on slow MAs (MA50/MA60), 1-bar window-dropout
       echoes cross v=0 5..7 times near an arc apex (measured in STR-V2-0012/S-0732); scaling
       h_p suppresses zero-axis jitter without breaking causality or D-75 continuity.

Plain-Chinese meaning:
  - 本模块是单根均线“直线 / 圆弧 / S 弯”三块独立原子积木的共享底座与跨周期拼装调度器。
  - 默认中慢线以图上常用的 `35` 为主（默认集合 `(3, 5, 10, 20, 35, 50, 60, 120)`），同时支持任意整数周期 `p >= 3`。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "1.0.0-maprim"
DEFAULT_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)


def _compute_causal_sma(arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal SMA via `sliding_window_view` (no float cumsum cancellation)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if period > 0 and n >= period:
        out[period - 1 :] = sliding_window_view(arr, period).mean(axis=1)
    return out


def _compute_wilder_atr14_causal(
    h_rel: np.ndarray, l_rel: np.ndarray, c_rel: np.ndarray
) -> np.ndarray:
    """Strictly causal Wilder ATR(14) on `p0`-shifted OHLC arrays."""
    n = len(c_rel)
    if n == 0:
        return np.empty(0, dtype=np.float64)

    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c_rel[0]
    if n > 1:
        prev_c[1:] = c_rel[:-1]
    tr = np.maximum(
        h_rel - l_rel,
        np.maximum(np.abs(h_rel - prev_c), np.abs(l_rel - prev_c)),
    )

    atr = np.full(n, np.nan, dtype=np.float64)
    init_k = min(14, n)
    atr[:init_k] = np.cumsum(tr[:init_k], dtype=np.float64) / np.arange(
        1, init_k + 1, dtype=np.float64
    )
    for i in range(14, n):
        atr[i] = (atr[i - 1] * 13.0 + tr[i]) / 14.0
    return atr


def precompute_ma_primitives_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = DEFAULT_PERIODS,
) -> Dict[str, Any]:
    """Precompute p0-shifted OHLC arrays, causal Wilder ATR(14), and default MA kinematics."""
    o_raw = np.asarray(opens, dtype=np.float64)
    h_raw = np.asarray(highs, dtype=np.float64)
    l_raw = np.asarray(lows, dtype=np.float64)
    c_raw = np.asarray(closes, dtype=np.float64)
    n = len(c_raw)
    if len(o_raw) != n or len(h_raw) != n or len(l_raw) != n:
        raise ValueError("opens, highs, lows, closes must have identical length")

    p0 = float(c_raw[0]) if n > 0 else 0.0
    o_rel = o_raw - p0
    h_rel = h_raw - p0
    l_rel = l_raw - p0
    c_rel = c_raw - p0
    atr = _compute_wilder_atr14_causal(h_rel, l_rel, c_rel)

    ctx: Dict[str, Any] = {
        "version": VERSION,
        "n": n,
        "p0": p0,
        "o_rel": o_rel,
        "h_rel": h_rel,
        "l_rel": l_rel,
        "c_rel": c_rel,
        "atr": atr,
        "kin": {},
        "line_cache": {},
        "arc_cache": {},
    }
    for p in periods:
        if int(p) >= 3:
            ensure_period(ctx, int(p))
    return ctx


def ensure_period(ctx: Dict[str, Any], p: int) -> Dict[str, Any]:
    """Lazily compute and cache exact causal kinematics for arbitrary integer period `p >= 3`."""
    p_int = int(p)
    if p_int < 3:
        raise ValueError(f"MA period must be >= 3, got {p!r}")
    cached = ctx["kin"].get(p_int)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]

    ma_rel = _compute_causal_sma(c_rel, p_int)
    v = np.full(n, np.nan, dtype=np.float64)
    if n >= p_int + 1:
        denom = np.maximum(atr[p_int:], 1e-12)
        v[p_int:] = (ma_rel[p_int:] - ma_rel[p_int - 1 : -1]) / denom

    sp = math.sqrt(float(p_int))
    v_tilde = sp * v

    k_sm = max(1, int(0.10 * p_int))
    if k_sm == 1:
        v_bar = v_tilde.copy()
    else:
        v_bar = np.full(n, np.nan, dtype=np.float64)
        if n >= p_int + k_sm:
            v_bar[p_int + k_sm - 1 :] = sliding_window_view(
                v_tilde[p_int:], k_sm
            ).mean(axis=1)

    h_p = max(2, int(0.25 * p_int))
    a_tilde = np.full(n, np.nan, dtype=np.float64)
    start_a = p_int + k_sm - 1 + h_p
    if n > start_a:
        a_tilde[start_a:] = (
            float(p_int)
            * (v_bar[start_a:] - v_bar[start_a - h_p : -h_p])
            / float(h_p)
        )

    kin = {
        "p": p_int,
        "sqrt_p": sp,
        "k_sm": k_sm,
        "h_p": h_p,
        "ma_rel": ma_rel,
        "v": v,
        "v_tilde": v_tilde,
        "v_bar": v_bar,
        "a_tilde": a_tilde,
    }
    ctx["kin"][p_int] = kin
    return kin


def _check_layer_mode(
    ctx: Dict[str, Any],
    p: int,
    j: int,
    sgn: int,
    mode: str,
    max_age_p: float,
) -> Tuple[bool, Dict[str, Any]]:
    """Evaluate a single upstream MA layer (`line`, `arc_rev`, `arc_to_line`, `arc_or_line`, `none`)."""
    from .arc import evaluate_bar_arc
    from .line import evaluate_bar_line

    if mode == "none":
        return True, {"mode": "none"}
    if mode == "line":
        info = evaluate_bar_line(ctx, p, j, side=sgn)
        return bool(info["is_line_dir"]), info
    if mode == "arc_rev":
        info = evaluate_bar_arc(ctx, p, j, side=sgn, max_age_p=max_age_p)
        return bool(info["is_rev_arc_dir"]), info
    if mode == "arc_to_line":
        info = evaluate_bar_arc(ctx, p, j, side=sgn, max_age_p=max_age_p)
        return bool(info["is_arc_to_line_dir"]), info
    if mode == "arc_or_line":
        l_info = evaluate_bar_line(ctx, p, j, side=sgn)
        a_info = evaluate_bar_arc(ctx, p, j, side=sgn, max_age_p=max_age_p)
        passed = bool(
            a_info["is_rev_arc_dir"]
            or a_info["is_arc_to_line_dir"]
            or l_info["is_line_dir"]
        )
        return passed, {**l_info, **a_info}
    raise ValueError(f"Unsupported Lego layer mode: {mode!r}")


def scan_ma_lego_combo(
    ctx: Dict[str, Any],
    *,
    bg_p: int | None = 60,
    bg_mode: str = "arc_to_line",
    carry_p: int | None = 35,
    carry_mode: str = "line",
    entry_p: int = 20,
    side: int | None = None,
    s_subtype: str = "ANY",
    max_age_p: float = 1.50,
    enforce_ratio_guard: bool = True,
) -> List[Dict[str, Any]]:
    """Compose background (`bg_p`), middle carrier (`carry_p`), and entry S-curve (`entry_p`) Lego blocks.

    Example: `bg_p=60, bg_mode="arc_to_line", carry_p=35, carry_mode="line", entry_p=20`
    captures MA60 just completing bottom/top arc into a straight cruise + MA35 straight + MA20 S-curve.
    Adjacent active periods are guarded within ratio `[1.30, 3.60]` when `enforce_ratio_guard=True`.
    """
    from quant_lib.entries.s_curve.single_ma_scurve import scan_single_ma_scurve

    active_layers: List[Tuple[str, int]] = []
    if bg_p is not None and bg_mode != "none":
        active_layers.append(("bg", int(bg_p)))
    if carry_p is not None and carry_mode != "none":
        active_layers.append(("carry", int(carry_p)))
    active_layers.append(("entry", int(entry_p)))

    if enforce_ratio_guard and len(active_layers) >= 2:
        for idx in range(len(active_layers) - 1):
            hi_name, hi_p = active_layers[idx]
            lo_name, lo_p = active_layers[idx + 1]
            ratio = float(hi_p) / float(lo_p)
            if not (1.30 <= ratio <= 3.60):
                raise ValueError(
                    f"Adjacent Lego ratio {hi_name}(MA{hi_p})/{lo_name}(MA{lo_p})={ratio:.2f} "
                    "outside valid [1.30, 3.60] wave-coupling band"
                )

    raw_sigs = scan_single_ma_scurve(ctx, int(entry_p), side=side, dedup_same_valley=True)
    matched: List[Dict[str, Any]] = []
    for sig in raw_sigs:
        if s_subtype != "ANY" and sig["subtype"] != s_subtype:
            continue
        j = int(sig["j"])
        sgn = int(sig["side"])

        bg_ok, bg_info = (
            _check_layer_mode(ctx, int(bg_p), j, sgn, bg_mode, max_age_p)
            if bg_p is not None and bg_mode != "none"
            else (True, {"mode": "none"})
        )
        if not bg_ok:
            continue

        carry_ok, carry_info = (
            _check_layer_mode(ctx, int(carry_p), j, sgn, carry_mode, max_age_p)
            if carry_p is not None and carry_mode != "none"
            else (True, {"mode": "none"})
        )
        if not carry_ok:
            continue

        matched.append(
            {
                **sig,
                "bg_p": bg_p,
                "bg_mode": bg_mode,
                "carry_p": carry_p,
                "carry_mode": carry_mode,
                "bg_info": bg_info,
                "carry_info": carry_info,
            }
        )
    return matched


from . import arc, line  # noqa: E402, F401
from .arc import evaluate_bar_arc, is_arc_to_line_recent, scan_ma_arc  # noqa: E402, F401
from .line import evaluate_bar_line, scan_ma_line  # noqa: E402, F401

__all__ = [
    "VERSION",
    "DEFAULT_PERIODS",
    "precompute_ma_primitives_context",
    "ensure_period",
    "scan_ma_lego_combo",
    "line",
    "arc",
    "scan_ma_line",
    "evaluate_bar_line",
    "scan_ma_arc",
    "evaluate_bar_arc",
    "is_arc_to_line_recent",
]
