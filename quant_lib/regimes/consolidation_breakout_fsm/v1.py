"""Atomic Pure-OHLC Consolidation & Post-Consolidation Departure State Machine (`v1`, D-59 / D-75 / D-76 / D-77).

Exact Mathematical Formulation (pure continuous OHLC bar sequence, zero PnL/stop-loss coupling,
zero `entries/` imports, zero calendar-time parameters, `p0 = closes[0]` origin shift):
  Reuses shared OHLC arrays & kinematics from `quant_lib.regimes.ma_primitives`:
    - `c_rel`, `h_rel`, `l_rel` (`p0 = closes[0]`), `atr` (`ATR_14`), and reference `ensure_period(ctx, p_ref)`
      yielding `ma_ref = ma_rel[p_ref]` and scale-invariant velocity `v_tilde_ref = v_tilde[p_ref]`.
  True Range:
    `tr[0] = h_rel[0] - l_rel[0]`,
    `tr[t] = max(h_rel[t] - l_rel[t], |h_rel[t] - c_rel[t-1]|, |l_rel[t] - c_rel[t-1]|)`.

  Rolling Window Features over `[t - window .. t]` (`window = 40`, `p_ref = 35`, `t >= max(window, p_ref)`):
    1. Box Bounds & Diffusive Compression:
       `box_hi[t] = max(h_rel[t-window : t+1])`, `box_lo[t] = min(l_rel[t-window : t+1])`,
       `box_h[t] = box_hi[t] - box_lo[t]`, `box_mid[t] = 0.5 * (box_hi[t] + box_lo[t])`,
       `rn[t] = box_h[t] / (sqrt(window) * max(atr[t], 1e-12))`.
    2. Choppiness Index (100 * log10(TR_sum / Box_Range) / log10(W)):
       `ci[t] = 100.0 * log10(max(sum(tr[t-window+1 : t+1]), 1e-12) / max(box_h[t], 1e-12)) / log10(window)`.
    3. Efficiency Ratio:
       `er[t] = |c_rel[t] - c_rel[t-window]| / max(sum(|diff(c_rel[t-window : t+1])|), 1e-12)`.
    4. Mean-Reversion Cross Flips around `ma_ref`:
       Forward-fill non-zero signs of `d = c_rel - ma_ref` (exact `0`-diff under mirror `P' = K - P` and `3.7x` scaling);
       `flips[t] = count(s[k] * s[k-1] < 0)` inside `[t-window .. t]`.

  Consolidation Bar Predicate (`is_cons_bar[t]`):
    `is_cons_bar[t] = (ci[t] >= 56.0) and (rn[t] <= 0.90) and (flips[t] >= 4) and (er[t] <= 0.20)`.

  4 Causal States (`CONS_FSM_STATES`, int8 `0..3`):
    - `0: C0_TREND_OR_OPEN`: Non-consolidation baseline. Accumulates consecutive `cons_streak`; transitions to
      `C1_CONSOLIDATION` once `cons_streak >= min_cons_streak` (default `3`), initializing box bounds
      `(core_hi, core_lo, core_mid)` and `cons_len = cons_streak`.
    - `1: C1_CONSOLIDATION`: Active multi-swing consolidation block. Expands/updates `(core_hi, core_lo, core_mid)`
      and `cons_len` while `is_cons_bar[t]` is True. Stays in `C1` if `is_cons_bar[t]` OR
      (`|c_rel[t] - core_mid| <= 1.20 * atr[t]` and `ci[t] >= 52.0`). Otherwise transitions to:
        - `2: C2_POST_CONS_DEPARTURE` with `dep_dir = +1` if `(c_rel[t] - core_mid > 1.20 * atr[t] and v_tilde_ref[t] > 0.10)` or `(c_rel[t] > core_hi)`,
        - `2: C2_POST_CONS_DEPARTURE` with `dep_dir = -1` if `(core_mid - c_rel[t] > 1.20 * atr[t] and v_tilde_ref[t] < -0.10)` or `(c_rel[t] < core_lo)`,
        - `0: C0_TREND_OR_OPEN` otherwise (eruptive expansion without directional velocity).
    - `2: C2_POST_CONS_DEPARTURE`: Fresh post-consolidation departure window (`bars_since_cons <= max_dep_bars`, default `35`).
      Tracks `box_broken` (`c_rel[t] > core_hi` for `+1`, `c_rel[t] < core_lo` for `-1`). Re-enters `C1_CONSOLIDATION` if
      `is_cons_bar[t]` persists for `min_cons_streak` bars (failed breakout), resets to `C0_TREND_OR_OPEN` if price
      reverses across equilibrium (`dep_dir * (c_rel[t] - core_mid) < -0.50 * atr[t]`), or advances to
      `C3_TREND_MATURED` once `bars_since_cons > max_dep_bars`.
    - `3: C3_TREND_MATURED`: Matured trend beyond the fresh departure window. Re-enters `C1_CONSOLIDATION` on
      `min_cons_streak` new consolidation bars, or resets to `C0_TREND_OR_OPEN` when `dep_dir * v_tilde_ref[t] < -0.10`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：专门识别 K 线“大块多波来回横盘震荡（价格压缩 + 路径锯齿高 + 反复穿梭均线）”以及“刚脱离盘整区间的初破发力窗口”，不看任何入场信号或盈亏结果。
  - 怎么算：纯连续 K 线 40 棒滑动窗口下，同时用波动效率 `ER <= 0.20`、锯齿指数 `CI >= 56`、扩散压缩 `box / (sqrt(W)*ATR) <= 0.90` 和穿均线次数 `flips >= 4` 识别盘整块，再用单向偏离盘整中轴 `> 1.20 ATR` 且 `MA35` 有同向速度或直接破箱沿触发 `C2` 初破期（最多持续 35 根）。
  - 什么时候会错：若前期盘整持续远短于 40 根（如仅 10~15 根窄幅紧缩旗形）或极端宽幅大喇叭震荡（波幅 `> 0.90*sqrt(40)*ATR ≈ 5.7 ATR`），本状态机不会标为 `C1`；此外在 `C2` 刚离箱尚未破箱沿时属于“提前识别初破”，是否需要等 `box_broken=True` 由下游配方按需开关决定。
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-cons-fsm"

STATE_C0_TREND_OR_OPEN = 0
STATE_C1_CONSOLIDATION = 1
STATE_C2_POST_CONS_DEPARTURE = 2
STATE_C3_TREND_MATURED = 3

CONS_FSM_STATES: Tuple[str, ...] = (
    "C0_TREND_OR_OPEN",
    "C1_CONSOLIDATION",
    "C2_POST_CONS_DEPARTURE",
    "C3_TREND_MATURED",
)

STATE_CODE_TO_NAME: Dict[int, str] = {idx: name for idx, name in enumerate(CONS_FSM_STATES)}


def precompute_consolidation_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    window: int = 40,
    p_ref: int = 35,
) -> Dict[str, Any]:
    """Build pure-OHLC `ma_primitives` context suitable for `scan_consolidation_fsm`."""
    _ = int(window)
    return precompute_ma_primitives_context(opens, highs, lows, closes, periods=(int(p_ref),))


def _compute_window_features(
    ctx: Dict[str, Any],
    *,
    window: int,
    p_ref: int,
) -> Dict[str, np.ndarray]:
    n = int(ctx["n"])
    w = int(window)
    pr = int(p_ref)
    if w < 10:
        raise ValueError(f"window must be >= 10, got {window}")

    kin_ref = ensure_period(ctx, pr)
    c_rel: np.ndarray = ctx["c_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    atr: np.ndarray = ctx["atr"]
    ma_ref: np.ndarray = kin_ref["ma_rel"]
    v_tilde_ref: np.ndarray = kin_ref["v_tilde"]

    tr = np.empty(n, dtype=np.float64)
    if n > 0:
        tr[0] = h_rel[0] - l_rel[0]
    if n > 1:
        hl = h_rel[1:] - l_rel[1:]
        hc = np.abs(h_rel[1:] - c_rel[:-1])
        lc = np.abs(l_rel[1:] - c_rel[:-1])
        tr[1:] = np.maximum(hl, np.maximum(hc, lc))

    box_hi = np.full(n, np.nan, dtype=np.float64)
    box_lo = np.full(n, np.nan, dtype=np.float64)
    ci = np.full(n, np.nan, dtype=np.float64)
    rn = np.full(n, np.nan, dtype=np.float64)
    er = np.full(n, np.nan, dtype=np.float64)
    flips = np.zeros(n, dtype=np.int16)

    start_idx = max(w, pr)
    if n > start_idx:
        # Rolling max/min over window + 1 bars [t - w .. t]
        h_win = sliding_window_view(h_rel, w + 1)
        l_win = sliding_window_view(l_rel, w + 1)
        hi_all = np.max(h_win, axis=1)
        lo_all = np.min(l_win, axis=1)
        box_hi[w:] = hi_all
        box_lo[w:] = lo_all

        box_h_all = np.maximum(hi_all - lo_all, 1e-12)

        # Rolling TR sum over w bars [t - w + 1 .. t]
        tr_csum = np.concatenate(([0.0], np.cumsum(tr)))
        tr_sum_all = tr_csum[w + 1 :] - tr_csum[1 : n - w + 1]
        ci[w:] = 100.0 * np.log10(np.maximum(tr_sum_all, 1e-12) / box_h_all) / math.log10(float(w))

        atr_safe = np.maximum(atr[w:], 1e-12)
        rn[w:] = box_h_all / (math.sqrt(float(w)) * atr_safe)

        # Rolling Efficiency Ratio ER_w
        abs_dc = np.abs(np.diff(c_rel))
        dc_csum = np.concatenate(([0.0], np.cumsum(abs_dc)))
        path_all = np.maximum(dc_csum[w:] - dc_csum[: n - w], 1e-12)
        net_all = np.abs(c_rel[w:] - c_rel[:-w])
        er[w:] = net_all / path_all

        # Forward-filled non-zero signs of (c_rel - ma_ref) for flip counting over [t - w .. t]
        diff_m = c_rel - ma_ref
        raw_s = np.sign(diff_m)
        ff_s = np.zeros(n, dtype=np.int8)
        cur_s = 0
        for i in range(n):
            val = raw_s[i]
            if np.isfinite(val) and val != 0.0:
                cur_s = 1 if val > 0.0 else -1
            ff_s[i] = cur_s
        flip_edge = np.zeros(n, dtype=np.int32)
        if n > 1:
            valid_pair = (ff_s[1:] != 0) & (ff_s[:-1] != 0) & np.isfinite(ma_ref[1:]) & np.isfinite(ma_ref[:-1])
            flip_edge[1:] = np.where(valid_pair & (ff_s[1:] != ff_s[:-1]), 1, 0)
        flip_csum = np.concatenate(([0], np.cumsum(flip_edge)))
        # Edges inside [t - w .. t] are edges (t - w + 1) .. t
        flips[w:] = (flip_csum[w + 1 :] - flip_csum[1 : n - w + 1]).astype(np.int16)

    box_mid = 0.5 * (box_hi + box_lo)
    is_cons_bar = (
        np.isfinite(ci)
        & np.isfinite(rn)
        & np.isfinite(er)
        & np.isfinite(v_tilde_ref)
        & (ci >= 56.0)
        & (rn <= 0.90)
        & (flips >= 4)
        & (er <= 0.20)
    )
    if n > 0:
        is_cons_bar[:start_idx] = False

    return {
        "box_hi": box_hi,
        "box_lo": box_lo,
        "box_mid": box_mid,
        "ci": ci,
        "rn": rn,
        "er": er,
        "flips": flips,
        "v_tilde_ref": v_tilde_ref,
        "is_cons_bar": is_cons_bar,
    }


def scan_consolidation_fsm(
    ctx: Dict[str, Any],
    *,
    window: int = 40,
    p_ref: int = 35,
    min_cons_streak: int = 3,
    max_dep_bars: int = 35,
) -> Dict[str, np.ndarray]:
    """Run causal O(N) 4-state Consolidation & Post-Consolidation Departure FSM (cached in `ctx`)."""
    cache = ctx.setdefault("_cons_fsm_cache", {})
    key = (int(window), int(p_ref), int(min_cons_streak), int(max_dep_bars))
    if key in cache:
        return cache[key]

    n = int(ctx["n"])
    w = int(window)
    pr = int(p_ref)
    min_streak = max(1, int(min_cons_streak))
    max_dep = max(1, int(max_dep_bars))

    feats = _compute_window_features(ctx, window=w, p_ref=pr)
    c_rel: np.ndarray = ctx["c_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]
    atr: np.ndarray = ctx["atr"]
    box_hi: np.ndarray = feats["box_hi"]
    box_lo: np.ndarray = feats["box_lo"]
    box_mid: np.ndarray = feats["box_mid"]
    ci: np.ndarray = feats["ci"]
    v_tilde_ref: np.ndarray = feats["v_tilde_ref"]
    is_cons_bar: np.ndarray = feats["is_cons_bar"]

    state = np.zeros(n, dtype=np.int8)
    dep_dir_arr = np.zeros(n, dtype=np.int8)
    cons_len_arr = np.zeros(n, dtype=np.int32)
    bars_since_arr = np.full(n, -1, dtype=np.int32)
    box_broken_arr = np.zeros(n, dtype=bool)
    core_hi_arr = np.full(n, np.nan, dtype=np.float64)
    core_lo_arr = np.full(n, np.nan, dtype=np.float64)
    core_mid_arr = np.full(n, np.nan, dtype=np.float64)

    cur_st = STATE_C0_TREND_OR_OPEN
    dep_dir = 0
    cons_streak = 0
    re_cons_streak = 0
    cons_len = 0
    last_cons_bar = -1
    box_broken = False
    core_hi = np.nan
    core_lo = np.nan
    core_mid = np.nan

    start_idx = max(w, pr)
    for t in range(start_idx, n):
        c_t = float(c_rel[t])
        h_t = float(h_rel[t])
        l_t = float(l_rel[t])
        atr_t = float(atr[t])
        vt_t = float(v_tilde_ref[t])
        ci_t = float(ci[t])
        cons_t = bool(is_cons_bar[t])

        if not (math.isfinite(c_t) and math.isfinite(atr_t) and atr_t > 0.0 and math.isfinite(vt_t)):
            state[t] = cur_st
            continue

        if cur_st == STATE_C0_TREND_OR_OPEN:
            if cons_t:
                cons_streak += 1
                if cons_streak >= min_streak:
                    cur_st = STATE_C1_CONSOLIDATION
                    dep_dir = 0
                    cons_len = cons_streak
                    last_cons_bar = t
                    re_cons_streak = 0
                    box_broken = False
                    core_hi = float(box_hi[t])
                    core_lo = float(box_lo[t])
                    core_mid = float(box_mid[t])
            else:
                cons_streak = 0

        elif cur_st == STATE_C1_CONSOLIDATION:
            if cons_t:
                cons_len += 1
                last_cons_bar = t
                if h_t > core_hi:
                    core_hi = h_t
                if l_t < core_lo:
                    core_lo = l_t
                core_mid = 0.5 * (core_hi + core_lo)
            else:
                stay_cond = (abs(c_t - core_mid) <= 1.20 * atr_t) and math.isfinite(ci_t) and (ci_t >= 52.0)
                if stay_cond:
                    last_cons_bar = t
                else:
                    up_dep = (c_t - core_mid > 1.20 * atr_t and vt_t > 0.10) or (c_t > core_hi)
                    dn_dep = (core_mid - c_t > 1.20 * atr_t and vt_t < -0.10) or (c_t < core_lo)
                    if up_dep and not dn_dep:
                        cur_st = STATE_C2_POST_CONS_DEPARTURE
                        dep_dir = 1
                        re_cons_streak = 0
                        box_broken = bool(c_t > core_hi)
                    elif dn_dep and not up_dep:
                        cur_st = STATE_C2_POST_CONS_DEPARTURE
                        dep_dir = -1
                        re_cons_streak = 0
                        box_broken = bool(c_t < core_lo)
                    else:
                        cur_st = STATE_C0_TREND_OR_OPEN
                        dep_dir = 0
                        cons_streak = 0
                        re_cons_streak = 0
                        cons_len = 0
                        last_cons_bar = -1
                        box_broken = False
                        core_hi = np.nan
                        core_lo = np.nan
                        core_mid = np.nan

        elif cur_st == STATE_C2_POST_CONS_DEPARTURE:
            bars_since = t - last_cons_bar
            if dep_dir == 1 and c_t > core_hi:
                box_broken = True
            elif dep_dir == -1 and c_t < core_lo:
                box_broken = True

            re_cons_streak = (re_cons_streak + 1) if cons_t else 0
            if re_cons_streak >= min_streak:
                cur_st = STATE_C1_CONSOLIDATION
                dep_dir = 0
                cons_len = re_cons_streak
                cons_streak = re_cons_streak
                re_cons_streak = 0
                last_cons_bar = t
                box_broken = False
                core_hi = float(box_hi[t])
                core_lo = float(box_lo[t])
                core_mid = float(box_mid[t])
            elif float(dep_dir) * (c_t - core_mid) < -0.50 * atr_t:
                cur_st = STATE_C0_TREND_OR_OPEN
                dep_dir = 0
                cons_streak = 0
                re_cons_streak = 0
                cons_len = 0
                last_cons_bar = -1
                box_broken = False
                core_hi = np.nan
                core_lo = np.nan
                core_mid = np.nan
            elif bars_since > max_dep:
                cur_st = STATE_C3_TREND_MATURED
                re_cons_streak = 0

        elif cur_st == STATE_C3_TREND_MATURED:
            re_cons_streak = (re_cons_streak + 1) if cons_t else 0
            if re_cons_streak >= min_streak:
                cur_st = STATE_C1_CONSOLIDATION
                dep_dir = 0
                cons_len = re_cons_streak
                cons_streak = re_cons_streak
                re_cons_streak = 0
                last_cons_bar = t
                box_broken = False
                core_hi = float(box_hi[t])
                core_lo = float(box_lo[t])
                core_mid = float(box_mid[t])
            elif float(dep_dir) * vt_t < -0.10:
                cur_st = STATE_C0_TREND_OR_OPEN
                dep_dir = 0
                cons_streak = 0
                re_cons_streak = 0
                cons_len = 0
                last_cons_bar = -1
                box_broken = False
                core_hi = np.nan
                core_lo = np.nan
                core_mid = np.nan

        state[t] = cur_st
        dep_dir_arr[t] = dep_dir
        cons_len_arr[t] = cons_len
        if last_cons_bar >= 0 and cur_st in (STATE_C1_CONSOLIDATION, STATE_C2_POST_CONS_DEPARTURE, STATE_C3_TREND_MATURED):
            bars_since_arr[t] = t - last_cons_bar
        box_broken_arr[t] = box_broken
        core_hi_arr[t] = core_hi
        core_lo_arr[t] = core_lo
        core_mid_arr[t] = core_mid

    out = {
        "state": state,
        "dep_dir": dep_dir_arr,
        "cons_len": cons_len_arr,
        "bars_since_cons": bars_since_arr,
        "box_broken": box_broken_arr,
        "core_hi": core_hi_arr,
        "core_lo": core_lo_arr,
        "core_mid": core_mid_arr,
        "ci": feats["ci"],
        "rn": feats["rn"],
        "er": feats["er"],
        "flips": feats["flips"],
        "is_cons_bar": is_cons_bar,
    }
    cache[key] = out
    return out


def evaluate_bar_consolidation(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    *,
    window: int = 40,
    p_ref: int = 35,
    min_cons_streak: int = 3,
    max_dep_bars: int = 35,
) -> Dict[str, Any]:
    """Read-only per-bar query returning consolidation FSM state, direction, box bounds, and counters."""
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")
    n = int(ctx["n"])
    idx = int(j)
    if idx < 0 or idx >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")

    fsm = scan_consolidation_fsm(
        ctx,
        window=window,
        p_ref=p_ref,
        min_cons_streak=min_cons_streak,
        max_dep_bars=max_dep_bars,
    )
    st_code = int(fsm["state"][idx])
    dep_dir = int(fsm["dep_dir"][idx])
    atr_j = float(ctx["atr"][idx])
    c_j = float(ctx["c_rel"][idx])
    core_mid_j = float(fsm["core_mid"][idx])
    dist_mid_atr = ((c_j - core_mid_j) / atr_j) if (math.isfinite(core_mid_j) and math.isfinite(atr_j) and atr_j > 0.0) else None
    return {
        "j": idx,
        "side": side,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME[st_code],
        "is_consolidation": st_code == STATE_C1_CONSOLIDATION,
        "is_post_cons_departure": st_code == STATE_C2_POST_CONS_DEPARTURE,
        "is_matured": st_code == STATE_C3_TREND_MATURED,
        "dep_dir": dep_dir,
        "same_dir": (side is not None and dep_dir == int(side)),
        "cons_len": int(fsm["cons_len"][idx]),
        "bars_since_cons": int(fsm["bars_since_cons"][idx]),
        "box_broken": bool(fsm["box_broken"][idx]),
        "dist_mid_atr": round(dist_mid_atr, 3) if dist_mid_atr is not None else None,
        "ci": round(float(fsm["ci"][idx]), 2) if math.isfinite(float(fsm["ci"][idx])) else None,
        "rn": round(float(fsm["rn"][idx]), 3) if math.isfinite(float(fsm["rn"][idx])) else None,
        "er": round(float(fsm["er"][idx]), 3) if math.isfinite(float(fsm["er"][idx])) else None,
        "flips": int(fsm["flips"][idx]),
    }


REGIME_FN = evaluate_bar_consolidation


def make_regime_gate(
    *,
    allowed_states: Sequence[int] = (STATE_C2_POST_CONS_DEPARTURE,),
    require_same_dir: bool = True,
    min_cons_len: int = 10,
    require_box_broken: bool = False,
    window: int = 40,
    p_ref: int = 35,
    min_cons_streak: int = 3,
    max_dep_bars: int = 35,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Strategy-recipe adapter matching modular `REGIME_GATE_FN(ctx, j, side) -> (allow, info)`."""
    allowed_set = frozenset(int(s) for s in allowed_states)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_consolidation(
            ctx,
            int(j),
            int(side),
            window=window,
            p_ref=p_ref,
            min_cons_streak=min_cons_streak,
            max_dep_bars=max_dep_bars,
        )
        ok = info["state_code"] in allowed_set and info["cons_len"] >= int(min_cons_len)
        if ok and require_same_dir:
            ok = bool(info["same_dir"])
        if ok and require_box_broken:
            ok = bool(info["box_broken"])
        return ok, info

    return _gate


__all__ = [
    "VERSION",
    "STATE_C0_TREND_OR_OPEN",
    "STATE_C1_CONSOLIDATION",
    "STATE_C2_POST_CONS_DEPARTURE",
    "STATE_C3_TREND_MATURED",
    "CONS_FSM_STATES",
    "STATE_CODE_TO_NAME",
    "precompute_consolidation_context",
    "scan_consolidation_fsm",
    "evaluate_bar_consolidation",
    "REGIME_FN",
    "make_regime_gate",
]
