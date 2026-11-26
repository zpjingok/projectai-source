"""Layer-1 Macro Background Script FSM (`v1`, D-59 / D-75 / D-76 / D-77 / D-78).

Why this module exists:
  Micro S-curve detectors (`single_ma_s_fsm`, `multi_ma_s_fsm`) inspect only the most recent
  15~30 bars. Looking 60~160 bars back separates fundamentally different market scripts:
  consolidation ignition vs range-edge chasing (negative median forward drift), trend/large-arc
  relay, and Wave-1 reversal after a deep opposing run.

Exact Mathematical Formulation (pure continuous OHLC bar sequence, zero PnL/stop-loss,
zero `entries/`/`exits/` imports, zero calendar-time parameters, `p0 = closes[0]` origin shift):
  Reuses `ma_primitives` (`o_rel, h_rel, l_rel, c_rel, atr`, `MA20`, `MA60`) and
  `consolidation_breakout_fsm/v1` (`state, dep_dir, cons_len, box_broken, bars_since_cons`).

  For polarity `side in {+1, -1}` (`sgn = float(side)`), projected coordinates:
    `sc = sgn * c_rel`, `sh = h_rel if side==1 else -l_rel`, `sl = l_rel if side==1 else -h_rel`,
    `m20 = sgn * ma_rel[20]`, `m60 = sgn * ma_rel[60]`, `atr_safe = max(atr, 1e-12)`.

  At each bar `t` (`t >= max(lookback + local_gap, 60 + lookback)` with defaults `lookback=80, local_gap=16`):
    1. Preceding Box Window `[i0 .. i1]` where `i1 = t - local_gap`, `i0 = i1 - lookback`:
       - `box_hi = max(sh[i0..i1])`, `box_lo = min(sl[i0..i1])`, `box_h = max(box_hi - box_lo, 1e-12)`
       - `rng80 = box_h / atr_safe[t]`
       - `net80_atr = (sc[i1] - sc[i0]) / atr_safe[t]` (signed directional move before local wave)
       - `er80 = |sc[i1] - sc[i0]| / box_h` (box efficiency ratio)
       - `pos80 = (sc[t] - box_lo) / box_h` (current close position relative to prior 80-bar box;
         `<= 0.85` inside box, `> 0.85` near/beyond breakout edge)
       - `rib80 = mean(|m20[i0..i1] - m60[i0..i1]|) / atr_safe[t]`
       - `x20_60 = count(sgn_d[k] * sgn_d[k-1] < 0)` over `k in [i0+1..i1]`, where `sgn_d` is the
         forward-filled non-zero sign of `(m20 - m60)` (exact 0-diff under mirror & scale).
    2. Large-Arc Curvature on `MA60` over `[t - lookback .. t]` (`L = lookback + 1` points):
       Orthogonal polynomial least-squares fit `y(x) = b0 + b1*x + b2*(x^2 - mu2)` on symmetric
       `x in [-1, 1]` (`mu2 = mean(x^2)`), normalized by `atr_safe[t]`:
       - `q_a60 = b2 / atr_safe[t]` (positive = concave bowl turning with `side`)
       - `sl0_60 = (-2*b2 + b1) / atr_safe[t]` (left-end slope), `sl1_60 = (2*b2 + b1) / atr_safe[t]` (right-end slope)
       - `r2_60 = clamp((b1^2 * sum(x^2) + b2^2 * sum((x^2 - mu2)^2)) / max(SST, 1e-18), 0, 1)`.
    3. Long-Base Consolidation Signals (`consolidation_breakout_fsm/v1`):
       - `recent_c1 = count(cons_state[t-40..t] == C1_CONSOLIDATION)`
       - `is_real_c2 = (cons_state[t] == C2) and (dep_dir[t] == side) and (cons_len[t] >= 15) and box_broken[t] and (bars_since_cons[t] <= 25)`.

  5 Mutually Exclusive Causal Macro States (`MACRO_STATES`, int8 `0..4`):
    Let `is_prior_range = (er80 <= 0.35 and rib80 <= 2.20 and x20_60 >= 1) or (recent_c1 >= 8)`,
        `is_big_arc_with = (q_a60 > 0.35 and sl0_60 < -0.20 and sl1_60 > 0.0 and r2_60 >= 0.75)`,
        `is_clean_trend_flag = (x20_60 == 0 and net80_atr > 0.0 and sl1_60 > 0.0)`.
    Priority order:
      1. `1: M1_CONS_IGNITION`     if `is_real_c2` OR (`is_prior_range` and `pos80 <= 0.85`)
      2. `4: M4_RANGE_EDGE_CHASE`  elif `is_prior_range` and `pos80 > 0.85`
      3. `2: M2_TREND_OR_ARC`      elif `(net80_atr >= 3.0 and er80 >= 0.35)` OR `is_big_arc_with` OR `is_clean_trend_flag`
      4. `3: M3_DEEP_REV_W1`       elif `net80_atr <= -3.5 and er80 >= 0.35`
      5. `0: M0_NEUTRAL`           otherwise.

Plain-Chinese meaning & failure boundary:
  - 在看什么：往前多看 `60~160` 根 K 线，给当前时刻标出 5 种宏观大剧本：① 盘整初启/真破大箱（`M1`）、② 顺大趋势或 `MA60` 大圆弧中继（`M2`）、③ 大单边急跌/涨后的首浪反转（`M3`）、④ 震荡箱体边缘追高警示（`M4`）、⑤ 中性过渡（`M0`）。
  - 怎么算：纯连续 OHLC 棒序，基于前 80 棒箱体效率 `er80`、当前价格盒位 `pos80`、`MA20/60` 交叉与带宽、`MA60` 80 棒正交二次曲线曲率及 `consolidation_breakout_fsm` 长箱破位联合判定；零盈亏、零止损、零日历时间。
  - 什么时候会判错：① 刚上市或样本不足 `lookback + 60` 棒的前缀段统一落回 `M0_NEUTRAL`；② 若 80 棒内刚经历极端 V 型倒灌，`er80` 偏低但振幅很大，需结合下游微观多线配合判断，不宜单独拿宏观标签当入场信号。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.consolidation_breakout_fsm.v1 import (
    STATE_C1_CONSOLIDATION,
    STATE_C2_POST_CONS_DEPARTURE,
    scan_consolidation_fsm,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-macro-context-fsm"
_EPS_TOL = 1e-11

STATE_M0_NEUTRAL = 0
STATE_M1_CONS_IGNITION = 1
STATE_M2_TREND_OR_ARC = 2
STATE_M3_DEEP_REV_W1 = 3
STATE_M4_RANGE_EDGE_CHASE = 4

MACRO_STATES: Tuple[str, ...] = (
    "M0_NEUTRAL",
    "M1_CONS_IGNITION",
    "M2_TREND_OR_ARC",
    "M3_DEEP_REV_W1",
    "M4_RANGE_EDGE_CHASE",
)

STATE_CODE_TO_NAME: Dict[int, str] = {i: name for i, name in enumerate(MACRO_STATES)}

STATE_CODE_TO_CN: Dict[int, str] = {
    STATE_M0_NEUTRAL: "中性过渡",
    STATE_M1_CONS_IGNITION: "盘整初启",
    STATE_M2_TREND_OR_ARC: "顺势大弧",
    STATE_M3_DEEP_REV_W1: "大波反转",
    STATE_M4_RANGE_EDGE_CHASE: "箱沿追高",
}


def precompute_macro_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (20, 35, 60),
) -> Dict[str, Any]:
    """Build strictly causal `ma_primitives` context and attach macro-context caches."""
    req = tuple(sorted(set(int(p) for p in periods) | {20, 35, 60}))
    ctx = precompute_ma_primitives_context(opens, highs, lows, closes, periods=req)
    ctx.setdefault("macro_context_v1_cache", {})
    ctx["macro_context_v1_version"] = VERSION
    return ctx


def _vectorized_quad_fit(y: np.ndarray, win_len: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact orthogonal quadratic fit on `x = linspace(-1, 1, win_len)` over rolling windows.

    Returns `(b2, sl0, sl1, r2)` arrays of length `len(y)` (NaN before `win_len - 1` or where window has NaN).
    """
    n = len(y)
    b2 = np.full(n, np.nan, dtype=np.float64)
    sl0 = np.full(n, np.nan, dtype=np.float64)
    sl1 = np.full(n, np.nan, dtype=np.float64)
    r2 = np.full(n, np.nan, dtype=np.float64)
    if n < win_len or win_len < 5:
        return b2, sl0, sl1, r2

    x = np.linspace(-1.0, 1.0, win_len, dtype=np.float64)
    mu2 = float(np.mean(x * x))
    p2 = x * x - mu2
    sx2 = float(np.sum(x * x))
    sp2 = float(np.sum(p2 * p2))

    w = sliding_window_view(y, win_len)  # shape (n - win_len + 1, win_len)
    valid = np.all(np.isfinite(w), axis=1)
    if not np.any(valid):
        return b2, sl0, sl1, r2

    wv = w[valid]
    b0v = np.mean(wv, axis=1)
    b1v = (wv @ x) / sx2
    b2v = (wv @ p2) / sp2
    # Center before squaring to prevent catastrophic cancellation
    yc = wv - b0v[:, None]
    sst = np.sum(yc * yc, axis=1)
    ssr = (b1v * b1v) * sx2 + (b2v * b2v) * sp2
    r2v = np.where(sst > 1e-18, np.clip(ssr / np.maximum(sst, 1e-18), 0.0, 1.0), 0.0)

    out_idx = np.where(valid)[0] + (win_len - 1)
    b2[out_idx] = b2v
    sl0[out_idx] = -2.0 * b2v + b1v
    sl1[out_idx] = 2.0 * b2v + b1v
    r2[out_idx] = r2v
    return b2, sl0, sl1, r2


def scan_macro_context_for_side(
    ctx: Dict[str, Any],
    side: int,
    *,
    lookback: int = 80,
    local_gap: int = 16,
) -> Dict[str, np.ndarray]:
    """Scan strictly causal 5-state macro background script (`v1`) for polarity `side in {+1, -1}`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    lb = int(lookback)
    lg = int(local_gap)
    if lb < 20 or lg < 1:
        raise ValueError(f"Invalid lookback={lb}, local_gap={lg}")

    cache: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = ctx.setdefault("macro_context_v1_cache", {})
    ck = (int(side), lb, lg)
    cached = cache.get(ck)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    atr: np.ndarray = ctx["atr"]
    atr_safe = np.maximum(np.where(np.isfinite(atr), atr, 0.0), 1e-12)

    ma20_rel = ensure_period(ctx, 20)["ma_rel"]
    ma60_rel = ensure_period(ctx, 60)["ma_rel"]
    cfsm = scan_consolidation_fsm(ctx)

    sgn = float(side)
    sc = sgn * c_rel
    sh = h_rel if side == 1 else -l_rel
    sl = l_rel if side == 1 else -h_rel
    m20 = sgn * ma20_rel
    m60 = sgn * ma60_rel

    state = np.zeros(n, dtype=np.int8)
    er80_arr = np.full(n, np.nan, dtype=np.float64)
    pos80_arr = np.full(n, np.nan, dtype=np.float64)
    net80_arr = np.full(n, np.nan, dtype=np.float64)
    rng80_arr = np.full(n, np.nan, dtype=np.float64)
    rib80_arr = np.full(n, np.nan, dtype=np.float64)
    x20_60_arr = np.zeros(n, dtype=np.int16)
    q_a60_arr = np.full(n, np.nan, dtype=np.float64)
    sl0_60_arr = np.full(n, np.nan, dtype=np.float64)
    sl1_60_arr = np.full(n, np.nan, dtype=np.float64)
    r2_60_arr = np.full(n, np.nan, dtype=np.float64)
    recent_c1_arr = np.zeros(n, dtype=np.int16)

    cons_state = cfsm["state"]
    cons_dir = cfsm["dep_dir"]
    cons_len = cfsm["cons_len"]
    cons_broken = cfsm["box_broken"]
    bars_since_cons = cfsm["bars_since_cons"]

    # Prefix sum of C1 bars over last 41 bars [t-40..t]
    is_c1 = (cons_state == STATE_C1_CONSOLIDATION).astype(np.int32)
    c1_cs = np.cumsum(np.insert(is_c1, 0, 0))
    for t in range(n):
        a0 = max(0, t - 40)
        recent_c1_arr[t] = int(c1_cs[t + 1] - c1_cs[a0])

    # Mirror/scale invariant MA20-MA60 sign crossings and |MA20 - MA60| prefix sums
    diff_20_60 = m20 - m60
    abs_diff = np.where(np.isfinite(diff_20_60), np.abs(diff_20_60), 0.0)
    valid_20_60 = np.isfinite(diff_20_60).astype(np.int32)
    abs_cs = np.cumsum(np.insert(abs_diff, 0, 0.0))
    val_cs = np.cumsum(np.insert(valid_20_60, 0, 0))

    # Forward-filled non-zero sign of (m20 - m60)
    sgn_d = np.zeros(n, dtype=np.int8)
    last_s = 0
    for k in range(n):
        dk = diff_20_60[k]
        if np.isfinite(dk):
            tol = 1e-12 * atr_safe[k]
            if dk > tol:
                last_s = 1
            elif dk < -tol:
                last_s = -1
        sgn_d[k] = last_s
    cross_ev = np.zeros(n, dtype=np.int32)
    if n > 1:
        cross_ev[1:] = ((sgn_d[1:] * sgn_d[:-1]) < 0).astype(np.int32)
    cross_cs = np.cumsum(np.insert(cross_ev, 0, 0))

    # Rolling box hi/lo over window (lb + 1)
    win_box = lb + 1
    if n >= win_box + lg:
        hi_win = np.max(sliding_window_view(sh, win_box), axis=1)  # index idx corresponds to window [idx .. idx+lb]
        lo_win = np.min(sliding_window_view(sl, win_box), axis=1)
    else:
        hi_win = np.empty(0, dtype=np.float64)
        lo_win = np.empty(0, dtype=np.float64)

    # Vectorized MA60 orthogonal quadratic fit over [t-lb .. t]
    b2_raw, sl0_raw, sl1_raw, r2_raw = _vectorized_quad_fit(m60, lb + 1)

    start_t = lb + lg
    for t in range(start_t, n):
        a_t = float(atr[t])
        if not (np.isfinite(a_t) and a_t > 0.0):
            continue

        i1 = t - lg
        i0 = i1 - lb
        hi_v = float(hi_win[i0])
        lo_v = float(lo_win[i0])
        box_h = max(hi_v - lo_v, 1e-12)
        net_raw = float(sc[i1] - sc[i0])

        rng80 = box_h / a_t
        net80 = net_raw / a_t
        er80 = abs(net_raw) / box_h
        pos80 = float(sc[t] - lo_v) / box_h

        vcnt = int(val_cs[i1 + 1] - val_cs[i0])
        rib80 = float((abs_cs[i1 + 1] - abs_cs[i0]) / vcnt / a_t) if vcnt > 5 else 9.9
        x2060 = int(cross_cs[i1 + 1] - cross_cs[i0 + 1])

        rng80_arr[t] = rng80
        net80_arr[t] = net80
        er80_arr[t] = er80
        pos80_arr[t] = pos80
        rib80_arr[t] = rib80
        x20_60_arr[t] = x2060

        q_v = float(b2_raw[t] / a_t) if np.isfinite(b2_raw[t]) else np.nan
        s0_v = float(sl0_raw[t] / a_t) if np.isfinite(sl0_raw[t]) else np.nan
        s1_v = float(sl1_raw[t] / a_t) if np.isfinite(sl1_raw[t]) else np.nan
        r2_v = float(r2_raw[t]) if np.isfinite(r2_raw[t]) else np.nan
        q_a60_arr[t] = q_v
        sl0_60_arr[t] = s0_v
        sl1_60_arr[t] = s1_v
        r2_60_arr[t] = r2_v

        is_real_c2 = (
            int(cons_state[t]) == STATE_C2_POST_CONS_DEPARTURE
            and int(cons_dir[t]) == side
            and int(cons_len[t]) >= 15
            and bool(cons_broken[t])
            and int(bars_since_cons[t]) <= 25
        )
        is_prior_range = (
            (er80 <= 0.35 + _EPS_TOL and rib80 <= 2.20 + _EPS_TOL and x2060 >= 1)
            or (int(recent_c1_arr[t]) >= 8)
        )
        is_big_arc_with = (
            np.isfinite(q_v)
            and q_v > 0.35 + _EPS_TOL
            and s0_v < -0.20 - _EPS_TOL
            and s1_v > _EPS_TOL
            and r2_v >= 0.75 - _EPS_TOL
        )
        is_clean_trend_flag = (
            x2060 == 0
            and net80 > _EPS_TOL
            and np.isfinite(s1_v)
            and s1_v > _EPS_TOL
        )

        if is_real_c2 or (is_prior_range and pos80 <= 0.85 + _EPS_TOL):
            st = STATE_M1_CONS_IGNITION
        elif is_prior_range and pos80 > 0.85 + _EPS_TOL:
            st = STATE_M4_RANGE_EDGE_CHASE
        elif (net80 >= 3.0 - _EPS_TOL and er80 >= 0.35 - _EPS_TOL) or is_big_arc_with or is_clean_trend_flag:
            st = STATE_M2_TREND_OR_ARC
        elif net80 <= -3.5 + _EPS_TOL and er80 >= 0.35 - _EPS_TOL:
            st = STATE_M3_DEEP_REV_W1
        else:
            st = STATE_M0_NEUTRAL

        state[t] = st

    res = {
        "state": state,
        "er80": er80_arr,
        "pos80": pos80_arr,
        "net80_atr": net80_arr,
        "rng80": rng80_arr,
        "rib80": rib80_arr,
        "x20_60": x20_60_arr,
        "q_a60": q_a60_arr,
        "sl0_60": sl0_60_arr,
        "sl1_60": sl1_60_arr,
        "r2_60": r2_60_arr,
        "recent_c1": recent_c1_arr,
        "cons_state": cons_state,
        "cons_dir": cons_dir,
        "cons_len": cons_len,
        "cons_broken": cons_broken,
    }
    cache[ck] = res
    return res


def scan_macro_context_fsm(
    ctx: Dict[str, Any],
    *,
    lookback: int = 80,
    local_gap: int = 16,
) -> Dict[Any, Any]:
    """Scan both polarities (`+1`, `-1`) of the 5-state macro context FSM."""
    pos = scan_macro_context_for_side(ctx, 1, lookback=lookback, local_gap=local_gap)
    neg = scan_macro_context_for_side(ctx, -1, lookback=lookback, local_gap=local_gap)
    return {
        1: pos,
        -1: neg,
        "lookback": int(lookback),
        "local_gap": int(local_gap),
        "version": VERSION,
    }


def evaluate_bar_macro_context(
    ctx: Dict[str, Any],
    idx: int,
    side: int,
    *,
    lookback: int = 80,
    local_gap: int = 16,
) -> Dict[str, Any]:
    """Return full macro-context snapshot at bar `idx` for polarity `side`."""
    sub = scan_macro_context_for_side(ctx, side, lookback=lookback, local_gap=local_gap)
    j = int(idx)
    sc = int(sub["state"][j])
    return {
        "idx": j,
        "side": int(side),
        "state_code": sc,
        "state": STATE_CODE_TO_NAME[sc],
        "state_cn": STATE_CODE_TO_CN[sc],
        "er80": float(sub["er80"][j]),
        "pos80": float(sub["pos80"][j]),
        "net80_atr": float(sub["net80_atr"][j]),
        "rng80": float(sub["rng80"][j]),
        "rib80": float(sub["rib80"][j]),
        "x20_60": int(sub["x20_60"][j]),
        "q_a60": float(sub["q_a60"][j]),
        "r2_60": float(sub["r2_60"][j]),
        "cons_state": int(sub["cons_state"][j]),
        "cons_len": int(sub["cons_len"][j]),
        "cons_broken": bool(sub["cons_broken"][j]),
    }


def make_macro_context_gate(
    allowed_states: Sequence[int] = (
        STATE_M0_NEUTRAL,
        STATE_M1_CONS_IGNITION,
        STATE_M2_TREND_OR_ARC,
        STATE_M3_DEEP_REV_W1,
    ),
    *,
    lookback: int = 80,
    local_gap: int = 16,
) -> Callable[[Dict[str, Any], int, int], bool]:
    """Create a decoupled boolean `REGIME_GATE_FN(ctx, idx, side)` for strategy recipes."""
    allowed = frozenset(int(s) for s in allowed_states)

    def _gate(ctx: Dict[str, Any], idx: int, side: int) -> bool:
        sub = scan_macro_context_for_side(ctx, side, lookback=lookback, local_gap=local_gap)
        return int(sub["state"][int(idx)]) in allowed

    return _gate


REGIME_FN = scan_macro_context_fsm
