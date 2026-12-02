r"""Causal SMA Window-Dropout Queue Exhaustion & Gap-Pinch Guard State Machine
(`window_queue_pinch_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (Distilled from `Run 138 Char1_v1` & `Run 141 Char1_v2 PatchA`;
`SHFE.br 10m 2026-11-03 10:50` fake-turn trap & `STR-V2-0014` 11 terminal-wobble samples):
  Because an `SMA(p_f)` updates via `SMA_{p_f}(i) - SMA_{p_f}(i-1) = (C_i - C_{i - p_f}) / p_f`,
  at the tail of an extended impulse wave, the historical prices `C_{i - p_f}, C_{i - p_f + 1},
  C_{i - p_f + 2}` scheduled to drop out of the sliding window over the next `1..3` bars have
  already climbed up to the current price plateau (`C_{i-1}`). Consequently:
    1. Even if price holds flat or prints a small pro-trend bar, `SMA(p_f)` mathematically loses
       its window-replacement buffer (`b_f -> 0`, `Q_pre -> 0`) and stalls/pinches toward `SMA(p_s)`.
    2. Entering a late micro-turn under exhausted `Q_pre` walks straight into fish-tail whipsaw
       (blocking it lifted `P-G10m` WR by `+10.5pp`), while tightening in-flight stops (`1.5R~3.0R`)
       on `WQP3` added `+43.47R` to `NR-P1_B3B_X1d` in true forward trading.

Scale-Invariant Carrier Pairs (`(p_f, p_s) in {(5, 10), (10, 20), (20, 35)}`):
  Characteristic Brownian peak-spread threshold scales naturally with lever arm `(p_s - p_f) / sqrt(p_s)`:
    `theta_pk(p_f, p_s) = 0.85 * ((p_s - p_f) / 5.0) * sqrt(10.0 / p_s)`
  yielding `0.850` on `(5,10)`, `1.202` on `(10,20)`, and `1.363` on `(20,35)` with zero per-scale
  special-case branches (`D-68`).

Strictly Causal Pending Window-Exit Queue Buffer (`t <= i`, `p_f >= 5`):
  `Q_pre(i) = min_{m in {0, 1, 2}} [ sgn * (C_{i-1} - C_{i - p_f + m}) / ATR_14(i) ]`
  Notice `i - p_f + 2 <= i - 3 < i - 1` for all `p_f >= 5`: `100%` backward-looking historical bars!

4-State Causal Lifecycle (`WQP0..WQP3` per carrier pair & polarity `sgn in {+1, -1}`):
  - `WQP0_INACTIVE` (`0`): Carrier corridor inactive (`g <= -0.15`).
  - `WQP1_HEALTHY_BUFFER` (`1`): Active corridor with healthy window-dropout cushion.
  - `WQP2_QUEUE_THINNING` (`2`): Early caution (`age >= p_f, g_peak >= theta_pk, Q_pre <= 0.25,
    ret_ratio <= 0.75`), not yet pinched.
  - `WQP3_PINCH_EXHAUSTED` (`3`): Terminal queue exhaustion / wobble triggered (`is_exhausted = True`:
    entry veto & in-flight tighten sensor).

Three Competing Formulations (`D-68`):
  - `WQP_F1_RealizedBufferWobble` (`Run 138 Char1_v1`): `(age >= p_f or i - pk_i >= 4) &
    (g_peak >= theta_pk) & (ret_ratio <= 0.65) & (min_{k in [i-3..i]} b_f[k] <= 0.05) &
    (neg_b >= 2 or flips >= 1)`.
  - `WQP_F2_QueuePinch_Char1v2` (Main · `Run 141 Char1_v2`): `WQP_F1` OR predictive queue pinch
    `(age >= p_f) & (g_peak >= theta_pk) & (ret_ratio <= 0.55) & (Q_pre <= 0.15) & (v_s > 0) &
    (v_f <= 0.45 * v_s)`.
  - `WQP_F3_PurePredictiveQueue` (Pure Pending-Queue Isolation): `(age >= p_f) &
    (g_peak >= theta_pk) & (ret_ratio <= 0.60) & (Q_pre <= 0.10) & (v_s > 0) & (v_f < v_s)`
    (tests pure forward-dropout mechanics without historical `wobble_cnt`).

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO sizing, ZERO `entries/` or
    `exits/` imports, ZERO `pandas`, ZERO calendar-time/gap parameters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`), and strict causality (`t <= j`).
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-window-queue-pinch"

WQP0_INACTIVE = 0
WQP1_HEALTHY_BUFFER = 1
WQP2_QUEUE_THINNING = 2
WQP3_PINCH_EXHAUSTED = 3

WQP_STATE_NAMES: Dict[int, str] = {
    WQP0_INACTIVE: "WQP0_INACTIVE",
    WQP1_HEALTHY_BUFFER: "WQP1_HEALTHY_BUFFER",
    WQP2_QUEUE_THINNING: "WQP2_QUEUE_THINNING",
    WQP3_PINCH_EXHAUSTED: "WQP3_PINCH_EXHAUSTED",
}

PAIR_5_10: Tuple[int, int] = (5, 10)
PAIR_10_20: Tuple[int, int] = (10, 20)
PAIR_20_35: Tuple[int, int] = (20, 35)
ALL_WQP_PAIRS: Tuple[Tuple[int, int], ...] = (PAIR_5_10, PAIR_10_20, PAIR_20_35)

WQP_F1_REALIZED_WOBBLE = "WQP_F1_RealizedBufferWobble"
WQP_F2_QUEUE_PINCH_CHAR1V2 = "WQP_F2_QueuePinch_Char1v2"
WQP_F3_PURE_PREDICTIVE_QUEUE = "WQP_F3_PurePredictiveQueue"
ALL_WQP_FORMULATIONS: Tuple[str, ...] = (
    WQP_F1_REALIZED_WOBBLE,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    WQP_F3_PURE_PREDICTIVE_QUEUE,
)


def characteristic_peak_threshold(pf: int, ps: int) -> float:
    """Scale-invariant Brownian spread peak threshold (`0.850` on `5/10`, `1.202` on `10/20`)."""
    return 0.85 * (float(ps - pf) / 5.0) * math.sqrt(10.0 / float(ps))


def _scan_pair_side(
    pctx: Dict[str, Any],
    pf: int,
    ps: int,
    sgn: int,
) -> Dict[str, Dict[str, np.ndarray]]:
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if pf < 5 or ps <= pf:
        raise ValueError(f"Require 5 <= pf < ps, got ({pf}, {ps})")

    n = int(pctx["n"])
    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
    fsgn = float(sgn)

    mf = ensure_period(pctx, pf)["ma_rel"]
    ms = ensure_period(pctx, ps)["ma_rel"]

    g = fsgn * (mf - ms) / atr_safe
    vf = np.zeros(n, dtype=np.float64)
    vs = np.zeros(n, dtype=np.float64)
    if n > 1:
        vf[1:] = fsgn * (mf[1:] - mf[:-1]) / atr_safe[1:]
        vs[1:] = fsgn * (ms[1:] - ms[:-1]) / atr_safe[1:]

    bf = np.zeros(n, dtype=np.float64)
    if n > pf:
        bf[pf:] = fsgn * (c_rel[pf:] - c_rel[:-pf]) / atr_safe[pf:]

    q_pre = np.full(n, 99.0, dtype=np.float64)
    for i in range(pf + 2, n):
        ai = float(atr_safe[i])
        if np.isfinite(ai):
            drops = c_rel[i - pf : i - pf + 3]
            q_pre[i] = float(np.min(fsgn * (float(c_rel[i - 1]) - drops) / ai))

    pk_thr = characteristic_peak_threshold(pf, ps)
    look_w = max(25, int(round(1.8 * float(ps))))

    age_arr = np.zeros(n, dtype=np.int32)
    g_peak_arr = np.zeros(n, dtype=np.float64)
    ret_ratio_arr = np.ones(n, dtype=np.float64)

    st_f1 = np.zeros(n, dtype=np.int8)
    st_f2 = np.zeros(n, dtype=np.int8)
    st_f3 = np.zeros(n, dtype=np.int8)

    cur_age = 0
    cur_g_pk = 0.0

    for i in range(ps + 2, n):
        gi = float(g[i])
        if not (np.isfinite(gi) and np.isfinite(vf[i]) and np.isfinite(vs[i])):
            cur_age = 0
            cur_g_pk = 0.0
            continue

        if gi > -0.15:
            cur_age += 1
            if gi > cur_g_pk:
                cur_g_pk = gi
        else:
            cur_age = 0
            cur_g_pk = max(0.0, gi)
            continue

        age_arr[i] = cur_age
        w0 = max(ps, i - look_w)
        win_g = g[w0 : i + 1]
        loc_g_pk = float(np.nanmax(win_g))
        loc_pk_i = w0 + int(np.nanargmax(win_g))
        eff_g_pk = max(cur_g_pk, loc_g_pk)
        g_peak_arr[i] = eff_g_pk
        rr = gi / eff_g_pk if eff_g_pk > 1e-9 else 1.0
        ret_ratio_arr[i] = rr

        post_bf = bf[loc_pk_i : i + 1]
        neg_b = int(np.sum(post_bf <= 0.15))
        flips = int(np.sum((post_bf[1:] * post_bf[:-1]) <= 0.0)) if len(post_bf) > 1 else 0
        min_bf_4 = float(np.min(bf[max(ps, i - 3) : i + 1]))

        f1_hit = (
            (cur_age >= pf or (i - loc_pk_i) >= 4)
            and (eff_g_pk >= pk_thr)
            and (rr <= 0.65)
            and (min_bf_4 <= 0.05)
            and (neg_b >= 2 or flips >= 1)
        )
        q_pinch = (
            (cur_age >= pf)
            and (eff_g_pk >= pk_thr)
            and (rr <= 0.55)
            and (q_pre[i] <= 0.15)
            and (vs[i] > 0.0)
            and (vf[i] <= 0.45 * vs[i])
        )
        f2_hit = f1_hit or q_pinch
        f3_hit = (
            (cur_age >= pf)
            and (eff_g_pk >= pk_thr)
            and (rr <= 0.60)
            and (q_pre[i] <= 0.10)
            and (vs[i] > 0.0)
            and (vf[i] < vs[i])
        )
        thin_warn = (
            (cur_age >= pf)
            and (eff_g_pk >= pk_thr)
            and (q_pre[i] <= 0.25)
            and (rr <= 0.75)
        )

        st_f1[i] = WQP3_PINCH_EXHAUSTED if f1_hit else (WQP2_QUEUE_THINNING if thin_warn else WQP1_HEALTHY_BUFFER)
        st_f2[i] = WQP3_PINCH_EXHAUSTED if f2_hit else (WQP2_QUEUE_THINNING if thin_warn else WQP1_HEALTHY_BUFFER)
        st_f3[i] = WQP3_PINCH_EXHAUSTED if f3_hit else (WQP2_QUEUE_THINNING if thin_warn else WQP1_HEALTHY_BUFFER)

    out: Dict[str, Dict[str, np.ndarray]] = {}
    for fm, st_arr in (
        (WQP_F1_REALIZED_WOBBLE, st_f1),
        (WQP_F2_QUEUE_PINCH_CHAR1V2, st_f2),
        (WQP_F3_PURE_PREDICTIVE_QUEUE, st_f3),
    ):
        ex = st_arr == WQP3_PINCH_EXHAUSTED
        onset = np.zeros(n, dtype=bool)
        onset[0] = bool(ex[0])
        if n > 1:
            onset[1:] = ex[1:] & (~ex[:-1])
        out[fm] = {
            "state": st_arr,
            "is_exhausted": ex,
            "is_exhaust_onset": onset,
            "is_healthy_buffer": st_arr == WQP1_HEALTHY_BUFFER,
            "is_queue_thinning": st_arr == WQP2_QUEUE_THINNING,
            "q_pre": q_pre,
            "bf": bf,
            "g": g,
            "g_peak": g_peak_arr,
            "ret_ratio": ret_ratio_arr,
            "vf": vf,
            "vs": vs,
            "age": age_arr,
        }
    return out


def precompute_window_queue_pinch_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    pairs: Sequence[Tuple[int, int]] = ALL_WQP_PAIRS,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute causal `window_queue_pinch` arrays across carrier pairs, formulations, and sides."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(5, 10, 20, 35, 50, 60)
        )
    )
    for pf, ps in pairs:
        ensure_period(pctx, pf)
        ensure_period(pctx, ps)

    cache: Dict[Tuple[int, Tuple[int, int]], Dict[str, Dict[str, np.ndarray]]] = {}
    for pair in pairs:
        ptup = (int(pair[0]), int(pair[1]))
        for sd in (1, -1):
            cache[(sd, ptup)] = _scan_pair_side(pctx, ptup[0], ptup[1], sd)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "cache": cache,
    }


def scan_window_queue_pinch_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    pair: Tuple[int, int] = PAIR_5_10,
    formulation: str = WQP_F2_QUEUE_PINCH_CHAR1V2,
) -> Dict[str, np.ndarray]:
    if formulation not in ALL_WQP_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    ptup = (int(pair[0]), int(pair[1]))
    key = (int(sgn), ptup)
    by_fm = ctx["cache"].get(key)
    if by_fm is None:
        by_fm = _scan_pair_side(ctx["prim_ctx"], ptup[0], ptup[1], int(sgn))
        ctx["cache"][key] = by_fm
    return by_fm[formulation]


def evaluate_bar_window_queue_pinch(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    pair: Tuple[int, int] = PAIR_5_10,
    formulation: str = WQP_F2_QUEUE_PINCH_CHAR1V2,
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_window_queue_pinch_for_side(ctx, sgn, pair=pair, formulation=formulation)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": WQP_STATE_NAMES[st],
        "is_exhausted": bool(d["is_exhausted"][j]),
        "is_healthy_buffer": bool(d["is_healthy_buffer"][j]),
        "q_pre": round(float(d["q_pre"][j]), 4),
        "ret_ratio": round(float(d["ret_ratio"][j]), 4),
        "g_peak": round(float(d["g_peak"][j]), 4),
        "age": int(d["age"][j]),
    }


def make_window_queue_pinch_veto_gate(
    *,
    pairs: Sequence[Tuple[int, int]] = (PAIR_5_10, PAIR_10_20),
    formulation: str = WQP_F2_QUEUE_PINCH_CHAR1V2,
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    """Return True (PASS / NOT vetoed) when NONE of `pairs` is in `WQP3_PINCH_EXHAUSTED`."""
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        sig = (len(bars), int(bars[-1]["time"]), float(bars[-1]["close"]))
        ctx = memo.get(sig)
        if ctx is None:
            memo.clear()
            o = [float(b["open"]) for b in bars]
            h = [float(b["high"]) for b in bars]
            l = [float(b["low"]) for b in bars]
            c = [float(b["close"]) for b in bars]
            ctx = precompute_window_queue_pinch_context(o, h, l, c, pairs=pairs)
            memo[sig] = ctx
        for pr in pairs:
            d = scan_window_queue_pinch_for_side(ctx, side, pair=pr, formulation=formulation)
            if bool(d["is_exhausted"][bar_index]):
                return False
        return True

    return _gate


REGIME_FN = precompute_window_queue_pinch_context
