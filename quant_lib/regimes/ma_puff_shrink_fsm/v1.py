"""MA Puff-Shrinkage Causal Finite-State Machine (`v1`, D-59 / D-75 / D-76 / D-78).

Pure continuous-OHLC, strictly causal, zero-PnL, affine-mirror & price-scale invariant
regime state machine detecting consecutive shrinkage in directional MA-spread breathing
waves ("puffs") without falsely penalizing the entry bar's own pullback contraction.

Mathematical Definition (`p0 = closes[0]` origin-shifted coordinates, Wilder ATR(14)):
  For any ordered MA pair `(f, m)` with `0 < f < m` and direction `side in {+1, -1}`:
    - Scale normalization factor: `s_pair = sqrt((m - f) / 5.0)`
    - Directional dimensionless spread:
        `g[i] = side * (MA_f_rel[i] - MA_m_rel[i]) / atr[i]`
    - Directional bar high:
        `s_hi[i] = h_rel[i]` (`side == +1`) or `-l_rel[i]` (`side == -1`)
    - Hysteresis puff extractor (`phase`: `0=IDLE, 1=EXPANDING, 2=CONTRACTING`):
        `min_peak = 0.35 * s_pair`, `min_drop_abs = 0.25 * s_pair`, `min_drop_frac = 0.35`,
        `reexpand_abs = 0.10 * s_pair`, `reset_neg = 0.45 * s_pair`, `active_w3_min_bars = max(3, f - 1)`.
      Only puffs that have already peaked and entered/completed contraction
      (`completed + ([current] if phase == 2 else [])`) enter `confirmed`.
  - Formulation A (`state_a`):
      `PS0_FRESH (0)`        : `n_confirmed <= 1`
      `PS1_EXPANDING (1)`    : `pk_ratio >= 0.85`
      `PS4_MULTI_SHRINK (4)` : `shrink_streak >= 2` or `(shrink_streak == 1 and phase == 1 and cur_bars >= active_w3_min_bars and cur_pk < 0.85 * pk_last)`
      `PS3_DEEP_SHRINK (3)`  : `pk_ratio < 0.60` or `area_ratio < 0.50`
      `PS2_SOFT_SHRINK (2)`  : remaining `0.60 <= pk_ratio < 0.85` and `area_ratio >= 0.50`
  - Formulation B (`state_b`, crosses shrinkage with price new-high push & `K0_CHOP_OVERLAP`):
      `PB0_FRESH (0)`                : `state_a == PS0_FRESH`
      `PB1_HEALTHY_EXPAND (1)`       : `state_a == PS1_EXPANDING`
      `PB4_STALL_NO_NEW_HIGH (4)`    : `state_a >= 2` and `new_high_on_last == 0`
      `PB3_WEDGE_CHOP_EXHAUST (3)`   : `state_a >= 2` and `new_high_on_last == 1` and `k0_recent3 == 1`
      `PB2_CLEAN_PULLBACK_SHRINK (2)`: `state_a >= 2` and `new_high_on_last == 1` and `k0_recent3 == 0`

Plain-Chinese meaning & failure boundary:
  - 在看什么：追踪快慢均线差（默认 `MA5-MA10` 与本级 `MA_f-MA_m`）一浪浪张开又收口的“呼吸囊”，看多浪之间张开峰值与面积是否在连续萎缩，以及缩口同时价格是干净推进还是陷入重叠震荡/涨不动。
  - 怎么算：纯连续 OHLC 棒序 + `p0` 平移 + `ATR(14)` 无量纲化，严格要求只统计已经过峰确认的呼吸囊，严禁把 S 弯入场当根刚收口的状态充作第 N 浪萎缩。
  - 什么时候会错：正常大趋势中途出现一次干净回踩后再次起步（`PB2_CLEAN_PULLBACK_SHRINK`）仍可能延续大行情；因此下游不可一刀切封杀全部缩口态，须结合 `Gate 2` 区分度与后续路由决定拦截边界。
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.flow_fluency.v1 import (
    K_STATE_CHOP_OVERLAP,
    ensure_fluency_caches,
    scan_kline_fluency,
)
from quant_lib.regimes.ma_primitives import (
    DEFAULT_PERIODS,
    ensure_period,
    precompute_ma_primitives_context,
)

VERSION = "1.0.0-ma-puff-shrink-fsm"
DEFAULT_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20))

PS0_FRESH = 0
PS1_EXPANDING = 1
PS2_SOFT_SHRINK = 2
PS3_DEEP_SHRINK = 3
PS4_MULTI_SHRINK = 4

PS_NAMES: Dict[int, str] = {
    PS0_FRESH: "PS0_FRESH",
    PS1_EXPANDING: "PS1_EXPANDING",
    PS2_SOFT_SHRINK: "PS2_SOFT_SHRINK",
    PS3_DEEP_SHRINK: "PS3_DEEP_SHRINK",
    PS4_MULTI_SHRINK: "PS4_MULTI_SHRINK",
}

PB0_FRESH = 0
PB1_HEALTHY_EXPAND = 1
PB2_CLEAN_PULLBACK_SHRINK = 2
PB3_WEDGE_CHOP_EXHAUST = 3
PB4_STALL_NO_NEW_HIGH = 4

PB_NAMES: Dict[int, str] = {
    PB0_FRESH: "PB0_FRESH",
    PB1_HEALTHY_EXPAND: "PB1_HEALTHY_EXPAND",
    PB2_CLEAN_PULLBACK_SHRINK: "PB2_CLEAN_PULLBACK_SHRINK",
    PB3_WEDGE_CHOP_EXHAUST: "PB3_WEDGE_CHOP_EXHAUST",
    PB4_STALL_NO_NEW_HIGH: "PB4_STALL_NO_NEW_HIGH",
}


def _resolve_pair(pair: Sequence[int] | str) -> Tuple[int, int]:
    if isinstance(pair, str):
        parts = [int(x) for x in pair.replace("-", "_").split("_") if x]
        if len(parts) != 2:
            raise ValueError(f"Expected MA pair like '5_10', got {pair!r}")
        f, m = parts
    else:
        if len(pair) != 2:
            raise ValueError(f"Expected 2-tuple (f, m), got {pair!r}")
        f, m = int(pair[0]), int(pair[1])
    if f <= 0 or m <= f:
        raise ValueError(f"Require 0 < f < m, got {(f, m)!r}")
    return f, m


def precompute_ma_puff_shrink_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = DEFAULT_PERIODS,
) -> Dict[str, Any]:
    """Precompute shared `ma_primitives` + `flow_fluency` context for puff-shrink scanning."""
    needed = tuple(sorted(set(int(p) for p in periods if int(p) >= 3) | {5, 10, 20, 35}))
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=needed)
    ensure_fluency_caches(ctx)
    ctx.setdefault("ma_puff_shrink_cache", {})
    ctx["ma_puff_shrink_version"] = VERSION
    return ctx


def scan_ma_puff_shrink_for_side(
    ctx: Dict[str, Any],
    side: int,
    pair: Sequence[int] | str = (5, 10),
) -> Dict[str, np.ndarray]:
    """Run strictly causal MA puff-shrinkage FSM (`Formulation A & B`) for one direction."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m = _resolve_pair(pair)
    ensure_fluency_caches(ctx)
    cache: Dict[Tuple[Tuple[int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "ma_puff_shrink_cache", {}
    )
    ck = ((f, m), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    if n == 0:
        empty_i8 = np.zeros(0, dtype=np.int8)
        empty_i16 = np.zeros(0, dtype=np.int16)
        empty_f64 = np.zeros(0, dtype=np.float64)
        out0: Dict[str, np.ndarray] = {
            "state_a": empty_i8,
            "state_b": empty_i8,
            "phase": empty_i8,
            "n_confirmed": empty_i16,
            "shrink_streak": empty_i16,
            "new_high_on_last": empty_i8,
            "k_flu_state": empty_i8,
            "k0_recent3": empty_i8,
            "gap": empty_f64,
            "pk_last": empty_f64,
            "pk_prev": empty_f64,
            "area_last": empty_f64,
            "area_prev": empty_f64,
            "pk_ratio": empty_f64,
            "area_ratio": empty_f64,
        }
        cache[ck] = out0
        return out0

    kf = ensure_period(ctx, f)
    km = ensure_period(ctx, m)
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    atr: np.ndarray = ctx["atr"]
    k_res = scan_kline_fluency(ctx)
    k_st_arr: np.ndarray = k_res["state"]

    sgn = float(side)
    ma_f = kf["ma_rel"]
    ma_m = km["ma_rel"]
    s_hi = h_rel if side == 1 else -l_rel

    g_arr = np.full(n, np.nan, dtype=np.float64)
    valid_g = np.isfinite(ma_f) & np.isfinite(ma_m) & np.isfinite(atr) & (atr > 1e-12)
    g_arr[valid_g] = sgn * (ma_f[valid_g] - ma_m[valid_g]) / atr[valid_g]

    s_pair = math.sqrt(float(m - f) / 5.0)
    min_peak = 0.35 * s_pair
    min_drop_abs = 0.25 * s_pair
    min_drop_frac = 0.35
    reexpand_abs = 0.10 * s_pair
    reset_neg = 0.45 * s_pair
    active_w3_min_bars = max(3, int(f) - 1)

    state_a = np.zeros(n, dtype=np.int8)
    state_b = np.zeros(n, dtype=np.int8)
    phase_arr = np.zeros(n, dtype=np.int8)
    n_conf_arr = np.zeros(n, dtype=np.int16)
    streak_arr = np.zeros(n, dtype=np.int16)
    new_hi_arr = np.zeros(n, dtype=np.int8)
    k_flu_arr = np.zeros(n, dtype=np.int8)
    k0_r3_arr = np.zeros(n, dtype=np.int8)

    pk_last_arr = np.full(n, np.nan, dtype=np.float64)
    pk_prev_arr = np.full(n, np.nan, dtype=np.float64)
    area_last_arr = np.full(n, np.nan, dtype=np.float64)
    area_prev_arr = np.full(n, np.nan, dtype=np.float64)
    pk_ratio_arr = np.full(n, np.nan, dtype=np.float64)
    area_ratio_arr = np.full(n, np.nan, dtype=np.float64)

    phase = 0
    completed: List[Tuple[float, float, float]] = []
    cur_pk = 0.0
    cur_area = 0.0
    cur_hi = 0.0
    cur_tr = 0.0
    cur_bars = 0

    for i in range(n):
        v = float(g_arr[i])
        hi_i = float(s_hi[i])
        a_i = float(atr[i]) if np.isfinite(atr[i]) else 0.0
        k_st = int(k_st_arr[i])
        k_flu_arr[i] = k_st
        lo_k = max(0, i - 2)
        k0_r3 = 1 if np.any(k_st_arr[lo_k : i + 1] == K_STATE_CHOP_OVERLAP) else 0
        k0_r3_arr[i] = k0_r3

        if (not math.isfinite(v)) or v < -reset_neg:
            phase = 0
            completed.clear()
            cur_pk = 0.0
            cur_area = 0.0
            cur_hi = 0.0
            cur_tr = 0.0
            cur_bars = 0
            continue

        if phase == 0:
            if v >= min_peak:
                phase = 1
                cur_pk = v
                cur_area = max(v, 0.0)
                cur_hi = hi_i
                cur_bars = 1
        elif phase == 1:
            cur_bars += 1
            cur_area += max(v, 0.0)
            if hi_i > cur_hi:
                cur_hi = hi_i
            if v >= cur_pk:
                cur_pk = v
            elif cur_pk >= min_peak and (cur_pk - v) >= max(min_drop_abs, min_drop_frac * cur_pk):
                phase = 2
                cur_tr = v
        else:  # phase == 2
            cur_area += max(v, 0.0)
            if hi_i > cur_hi:
                cur_hi = hi_i
            if v <= cur_tr:
                cur_tr = v
            elif (v - cur_tr) >= reexpand_abs or (v >= min_peak and (v - cur_tr) >= 0.5 * reexpand_abs):
                completed.append((cur_pk, cur_area, cur_hi))
                phase = 1
                cur_pk = v
                cur_area = max(v, 0.0)
                cur_hi = hi_i
                cur_bars = 1

        phase_arr[i] = phase

        confirmed = completed
        n_comp = len(completed)
        if phase == 2:
            n_conf = n_comp + 1
            last_tup = (cur_pk, cur_area, cur_hi)
            prev_tup = completed[-1] if n_comp >= 1 else None
        else:
            n_conf = n_comp
            last_tup = completed[-1] if n_comp >= 1 else None
            prev_tup = completed[-2] if n_comp >= 2 else None

        n_conf_arr[i] = n_conf
        if n_conf == 0 or last_tup is None:
            continue

        pk_last_v, area_last_v, hi_last_v = last_tup
        pk_last_arr[i] = pk_last_v
        area_last_arr[i] = area_last_v

        if n_conf <= 1 or prev_tup is None:
            state_a[i] = PS0_FRESH
            state_b[i] = PB0_FRESH
            continue

        pk_prev_v, area_prev_v, hi_prev_v = prev_tup
        pk_prev_arr[i] = pk_prev_v
        area_prev_arr[i] = area_prev_v

        pk_ratio_v = pk_last_v / max(pk_prev_v, 1e-12)
        area_ratio_v = area_last_v / max(area_prev_v, 1e-12)
        pk_ratio_arr[i] = pk_ratio_v
        area_ratio_arr[i] = area_ratio_v

        # Count trailing consecutive peak-shrink transitions in confirmed puffs
        streak = 0
        if phase == 2:
            # Check transition completed[-1] -> (cur_pk, ...)
            if cur_pk < 0.85 * completed[-1][0]:
                streak = 1
                for idx in range(n_comp - 1, 0, -1):
                    if completed[idx][0] < 0.85 * completed[idx - 1][0]:
                        streak += 1
                    else:
                        break
        else:
            for idx in range(n_comp - 1, 0, -1):
                if completed[idx][0] < 0.85 * completed[idx - 1][0]:
                    streak += 1
                else:
                    break
        streak_arr[i] = streak

        new_hi_v = 1 if (hi_last_v - hi_prev_v) > 1e-9 * max(a_i, 1e-12) else 0
        new_hi_arr[i] = new_hi_v

        if pk_ratio_v >= 0.85:
            st_a = PS1_EXPANDING
        elif streak >= 2 or (
            streak == 1
            and phase == 1
            and cur_bars >= active_w3_min_bars
            and cur_pk < 0.85 * pk_last_v
        ):
            st_a = PS4_MULTI_SHRINK
        elif pk_ratio_v < 0.60 or area_ratio_v < 0.50:
            st_a = PS3_DEEP_SHRINK
        else:
            st_a = PS2_SOFT_SHRINK

        state_a[i] = st_a
        if st_a == PS1_EXPANDING:
            state_b[i] = PB1_HEALTHY_EXPAND
        elif new_hi_v == 0:
            state_b[i] = PB4_STALL_NO_NEW_HIGH
        elif k0_r3 == 1:
            state_b[i] = PB3_WEDGE_CHOP_EXHAUST
        else:
            state_b[i] = PB2_CLEAN_PULLBACK_SHRINK

    out: Dict[str, np.ndarray] = {
        "state_a": state_a,
        "state_b": state_b,
        "phase": phase_arr,
        "n_confirmed": n_conf_arr,
        "shrink_streak": streak_arr,
        "new_high_on_last": new_hi_arr,
        "k_flu_state": k_flu_arr,
        "k0_recent3": k0_r3_arr,
        "gap": g_arr,
        "pk_last": pk_last_arr,
        "pk_prev": pk_prev_arr,
        "area_last": area_last_arr,
        "area_prev": area_prev_arr,
        "pk_ratio": pk_ratio_arr,
        "area_ratio": area_ratio_arr,
    }
    cache[ck] = out
    return out


def scan_ma_puff_shrink_fsm(
    ctx: Dict[str, Any],
    pair: Sequence[int] | str = (5, 10),
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) for MA puff-shrinkage states."""
    pos = scan_ma_puff_shrink_for_side(ctx, 1, pair=pair)
    neg = scan_ma_puff_shrink_for_side(ctx, -1, pair=pair)
    return {
        1: pos,
        -1: neg,
        "pair": _resolve_pair(pair),
    }


def evaluate_bar_ma_puff_shrink(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    pair: Sequence[int] | str = (5, 10),
) -> Dict[str, Any]:
    """Return scalar puff-shrinkage snapshot at bar `j` for `side`."""
    res = scan_ma_puff_shrink_for_side(ctx, int(side), pair=pair)
    idx = int(j)
    st_a = int(res["state_a"][idx])
    st_b = int(res["state_b"][idx])
    return {
        "j": idx,
        "side": int(side),
        "pair": _resolve_pair(pair),
        "state_a_code": st_a,
        "state_a_name": PS_NAMES[st_a],
        "state_b_code": st_b,
        "state_b_name": PB_NAMES[st_b],
        "phase": int(res["phase"][idx]),
        "n_confirmed": int(res["n_confirmed"][idx]),
        "shrink_streak": int(res["shrink_streak"][idx]),
        "new_high_on_last": int(res["new_high_on_last"][idx]),
        "k_flu_state": int(res["k_flu_state"][idx]),
        "k0_recent3": int(res["k0_recent3"][idx]),
        "gap": float(res["gap"][idx]),
        "pk_last": float(res["pk_last"][idx]),
        "pk_prev": float(res["pk_prev"][idx]),
        "pk_ratio": float(res["pk_ratio"][idx]),
        "area_ratio": float(res["area_ratio"][idx]),
    }


def make_regime_gate(
    *,
    pair: Sequence[int] | str = (5, 10),
    formulation: str = "B",
    blocked_states: Sequence[int] = (PB3_WEDGE_CHOP_EXHAUST, PB4_STALL_NO_NEW_HIGH),
) -> Callable[[Dict[str, Any], int, int], bool]:
    """Create decoupled `(ctx, j, side) -> bool` entry gate (`True` = allow, `False` = veto)."""
    resolved = _resolve_pair(pair)
    form = str(formulation).upper()
    if form not in ("A", "B"):
        raise ValueError(f"formulation must be 'A' or 'B', got {formulation!r}")
    field = "state_a" if form == "A" else "state_b"
    veto_set = {int(s) for s in blocked_states}

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> bool:
        if side not in (1, -1):
            raise ValueError(f"side must be 1 or -1, got {side!r}")
        res = scan_ma_puff_shrink_for_side(ctx, int(side), pair=resolved)
        return int(res[field][int(j)]) not in veto_set

    return _gate


REGIME_FN = precompute_ma_puff_shrink_context

__all__ = [
    "VERSION",
    "DEFAULT_PAIRS",
    "PS0_FRESH",
    "PS1_EXPANDING",
    "PS2_SOFT_SHRINK",
    "PS3_DEEP_SHRINK",
    "PS4_MULTI_SHRINK",
    "PS_NAMES",
    "PB0_FRESH",
    "PB1_HEALTHY_EXPAND",
    "PB2_CLEAN_PULLBACK_SHRINK",
    "PB3_WEDGE_CHOP_EXHAUST",
    "PB4_STALL_NO_NEW_HIGH",
    "PB_NAMES",
    "precompute_ma_puff_shrink_context",
    "scan_ma_puff_shrink_for_side",
    "scan_ma_puff_shrink_fsm",
    "evaluate_bar_ma_puff_shrink",
    "make_regime_gate",
    "REGIME_FN",
]
