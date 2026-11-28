r"""Atomic Lamp 3: Wave-1 Laminar Efficiency & Exact Zero-Lookahead SMA Deduction Safety-Margin FSM
(`wave1_deduction_v1`, D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80).

Purpose & Exact Closed-Form Deduction Theorem:
  - Genesis-agnostic Wave-1 verifier (works equally after a box breakout, a Turtle-Soup sweep/arc,
    or a staircase push): answers at bar `t` with **ZERO future lookahead** whether the current
    impulse has banked enough high-efficiency displacement above outgoing historical deduction bars
    to **algebraically guarantee `MA20 > MA35 > MA50 > MA60` with rising `MA35` & `MA60`** over the
    next `k = 10` bars even if price pulls back!
  - Exact Closed-Form Critical Pullback Price (`O(1)` vectorized per bar, zero binary search):
    Let directional shifted close be $y_j = \sigma (C_j - C_0)$. Under a constant `k`-bar holding price
    $y_{\text{hold}}$, $\widehat{M}_p(t+k; y_{\text{hold}}) = \bar{S}_{p,k}(t) + \frac{k}{p} y_{\text{hold}}$
    where $\bar{S}_{p,k}(t) = \frac{1}{p}\sum_{j=t-p+k+1}^t y_j$ uses ONLY past closes `<= t`.
    Then $\widehat{M}_a > \widehat{M}_b$ ($a < b$) and $\widehat{M}_p > M_p(t)$ hold simultaneously iff:
    $$y_{\text{hold}} > y_{\text{crit}}(t) = \max\!\Big(
      y_{20,35}^*(t),\; y_{35,50}^*(t),\; y_{50,60}^*(t),\; \bar{D}_{35,k}(t),\; \bar{D}_{60,k}(t)
    \Big)$$
    where $y_{a,b}^*(t) = \frac{ab}{k(b-a)}(\bar{S}_{b,k}(t) - \bar{S}_{a,k}(t))$ and
    $\bar{D}_{p,k}(t) = \frac{1}{k}\sum_{j=t-p+1}^{t-p+k} y_j$ is the mean of the `k` outgoing bars.
  - Cleanly rejects `SHFE.sn2612P350000 3m 09:00~09:36` (`M_safe = +1.03 ATR, R_safe = 27.7%, e_tr = 0.139`
    -> `WD1_WEAK_CHOP_IMPULSE`) while arming `sn2612P 3m 22:27~22:45` (`+2.55 ATR, 50.3%, e_tr = 0.540`)
    and `GFEX.lc 60m 10-16~10-20` (`+3.43 ATR, 109%, e_tr = 0.284`) into `WD2 / WD3` *before* `50/60` crosses!
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-wave1-deduction-arm-fsm"

WD0_UNARMED = 0
WD1_WEAK_CHOP_IMPULSE = 1
WD2_WAVE1_ORBIT_ARMED = 2
WD3_PULLBACK_HELD_ABOVE_CRIT = 3

WAVE1_DED_STATE_NAMES: Dict[int, str] = {
    WD0_UNARMED: "WD0_UNARMED",
    WD1_WEAK_CHOP_IMPULSE: "WD1_WEAK_CHOP_IMPULSE",
    WD2_WAVE1_ORBIT_ARMED: "WD2_WAVE1_ORBIT_ARMED",
    WD3_PULLBACK_HELD_ABOVE_CRIT: "WD3_PULLBACK_HELD_ABOVE_CRIT",
}

WAVE1_DED_FORMULATIONS: Tuple[str, ...] = (
    "F1_PureDeduction_Margin18",
    "F2_Laminar_Plus_DeductionSafety",
    "F3_Deep60_120_Deduction",
)


@dataclass(frozen=True)
class Wave1DeductionParams:
    """Dimensionless causal parameters (`D-75`, exact mirror & scale invariant)."""

    horizon_k: int = 10
    arm_latch_bars: int = 25
    min_safety_atr: float = 1.85
    min_safety_retr: float = 0.42
    min_laminar_etr: float = 0.24
    crit_hold_buf_atr: float = 0.15


def _rolling_sum_exact(arr: np.ndarray, length: int) -> np.ndarray:
    """Exact float-drift-free rolling window sum via `sliding_window_view` (`out[t]` covers `[t-length+1..t]`)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if 0 < length <= n:
        out[length - 1 :] = np.sum(sliding_window_view(arr, length), axis=1)
    return out


def precompute_wave1_deduction_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    params: Wave1DeductionParams = Wave1DeductionParams(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute exact closed-form 10-bar deduction `C_crit`, laminar `e_tr`, and `WD0..WD3` states."""
    o_arr = np.asarray(opens, dtype=np.float64)
    h_arr = np.asarray(highs, dtype=np.float64)
    l_arr = np.asarray(lows, dtype=np.float64)
    c_arr = np.asarray(closes, dtype=np.float64)
    n = len(c_arr)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=(20, 35, 50, 60, 120))
    )
    for p in (20, 35, 50, 60, 120):
        ensure_period(pctx, p)

    c_rel = pctx["c_rel"]
    h_rel = pctx["h_rel"]
    l_rel = pctx["l_rel"]
    atr = pctx["atr"]
    p0 = float(pctx["p0"])

    # True Range for multi-window laminar impulse efficiency e_tr
    tr = np.zeros(n, dtype=np.float64)
    if n > 0:
        tr[0] = h_rel[0] - l_rel[0]
    if n > 1:
        tr[1:] = np.maximum(
            h_rel[1:] - l_rel[1:],
            np.maximum(np.abs(h_rel[1:] - c_rel[:-1]), np.abs(l_rel[1:] - c_rel[:-1])),
        )
    tr_sums = {w: _rolling_sum_exact(tr, w) for w in (6, 9, 13)}

    k = int(params.horizon_k)
    # Precompute S_{p, k}(t) = (1/p) * sum_{j = t - (p - k) + 1 .. t} c_rel[j]
    # and outgoing deduction mean D_{p, k}(t) = (1/k) * sum_{j = t - p + 1 .. t - p + k} c_rel[j]
    s_bar_pos: Dict[int, np.ndarray] = {}
    d_out_pos: Dict[int, np.ndarray] = {}
    for p in (20, 35, 50, 60, 120):
        keep = p - k
        s_bar_pos[p] = _rolling_sum_exact(c_rel, keep) / float(p)
        m_p = pctx["kin"][p]["ma_rel"]
        # Exact identity: p * m_p(t) = k * D_{p,k}(t) + p * S_{p,k}(t) => D_{p,k}(t) = (p / k) * (m_p(t) - S_{p,k}(t))
        d_out_pos[p] = (float(p) / float(k)) * (m_p - s_bar_pos[p])

    by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {fm: {} for fm in WAVE1_DED_FORMULATIONS}

    for sgn in (1, -1):
        sf = float(sgn)
        y_c = sf * c_rel
        y_o = sf * pctx["o_rel"]
        y_b_hi = np.maximum(y_o, y_c)
        y_lo = l_rel if sgn == 1 else -h_rel
        y_m20 = sf * pctx["kin"][20]["ma_rel"]
        y_m60 = sf * pctx["kin"][60]["ma_rel"]

        # Prior 40-bar body ceiling [t - 43 .. t - 4] for structural Wave-1 breakout clearance
        prev40_b_hi = np.full(n, np.nan, dtype=np.float64)
        if n >= 44:
            prev40_b_hi[43:] = np.max(sliding_window_view(y_b_hi[:-4], 40), axis=1)

        # Pairwise threshold y_{a, b}^*(t) = a*b / (k*(b - a)) * (sf*S_{b,k} - sf*S_{a,k})
        def _pair_y_star(a: int, b: int) -> np.ndarray:
            coef = float(a * b) / float(k * (b - a))
            return coef * (sf * s_bar_pos[b] - sf * s_bar_pos[a])

        y_20_35 = _pair_y_star(20, 35)
        y_35_50 = _pair_y_star(35, 50)
        y_50_60 = _pair_y_star(50, 60)
        y_60_120 = _pair_y_star(60, 120)
        d35 = sf * d_out_pos[35]
        d60 = sf * d_out_pos[60]

        y_crit_60 = np.maximum.reduce([y_20_35, y_35_50, y_50_60, d35, d60])
        y_crit_120 = np.maximum(y_crit_60, y_60_120)

        valid = np.isfinite(y_crit_60) & np.isfinite(atr) & (atr > 0.0)
        atr_safe = np.where(valid, atr, np.nan)

        # Wave range over preceding 12 bars [t - 12 .. t]
        wave_lo12 = np.full(n, np.nan, dtype=np.float64)
        max_drop9 = np.zeros(n, dtype=np.float64)
        if n >= 13:
            wave_lo12[12:] = np.min(sliding_window_view(y_lo, 13), axis=1)
        if n >= 10:
            # Worst single-bar counter-close wipeout inside [t - 8 .. t] (catches SN 09:12 -1230 engulfing!)
            dy = np.diff(y_c)
            max_drop9[9:] = np.max(sliding_window_view(np.maximum(0.0, -dy), 9), axis=1)
        wave_span = np.maximum(y_c - wave_lo12, 0.5 * atr_safe)

        # Full-wave laminar efficiency across 9 & 13 bar windows (no 6-bar post-crash cherry-picking)
        etr_best = np.zeros(n, dtype=np.float64)
        for w_imp in (9, 13):
            if n > w_imp:
                net_imp = np.zeros(n, dtype=np.float64)
                net_imp[w_imp:] = y_c[w_imp:] - y_c[:-w_imp]
                denom = np.maximum(tr_sums[w_imp], 1e-12)
                etr_w = np.where(np.isfinite(tr_sums[w_imp]), net_imp / denom, 0.0)
                etr_best = np.maximum(etr_best, etr_w)

        clean_no_engulf = max_drop9 <= 0.48 * wave_span
        clear_prev40 = (~np.isfinite(prev40_b_hi)) | ((y_c - prev40_b_hi) >= 0.65 * atr_safe)

        for fm in WAVE1_DED_FORMULATIONS:
            yc_arr = y_crit_120 if fm == "F3_Deep60_120_Deduction" else y_crit_60
            v_fm = valid & np.isfinite(yc_arr) & np.isfinite(wave_span)
            m_safe = np.where(v_fm, (y_c - yc_arr) / atr_safe, np.nan)
            r_safe = np.where(v_fm, (y_c - yc_arr) / wave_span, np.nan)
            c_crit_price = p0 + sf * yc_arr

            if fm == "F1_PureDeduction_Margin18":
                arm_trig = v_fm & clear_prev40 & (y_c > y_m60) & (m_safe >= 1.85) & (r_safe >= 0.42)
            elif fm == "F2_Laminar_Plus_DeductionSafety":
                arm_trig = (
                    v_fm
                    & clear_prev40
                    & clean_no_engulf
                    & (y_c > y_m60 + 0.60 * atr_safe)
                    & (m_safe >= params.min_safety_atr)
                    & (r_safe >= params.min_safety_retr)
                    & (etr_best >= params.min_laminar_etr)
                )
            else:
                arm_trig = (
                    v_fm
                    & clear_prev40
                    & clean_no_engulf
                    & (y_c > y_m60 + 0.60 * atr_safe)
                    & (m_safe >= 1.35)
                    & (r_safe >= 0.38)
                    & (etr_best >= params.min_laminar_etr)
                )

            weak_imp = v_fm & (y_c > y_m20) & (y_c > y_m60) & (~arm_trig) & (m_safe < params.min_safety_atr)

            state = np.zeros(n, dtype=np.int8)
            latched_crit_price = np.full(n, np.nan, dtype=np.float64)

            latch_age = -1
            latch_y_crit = np.nan
            max_latch = int(params.arm_latch_bars)
            hold_buf = float(params.crit_hold_buf_atr)

            for t in range(n):
                if not v_fm[t]:
                    latch_age = -1
                    continue
                at = float(atr[t])
                yct = float(y_c[t])
                ms_t = float(m_safe[t])

                if arm_trig[t]:
                    state[t] = WD2_WAVE1_ORBIT_ARMED
                    latch_age = 0
                    latch_y_crit = float(yc_arr[t])
                    latched_crit_price[t] = p0 + sf * latch_y_crit
                elif 0 <= latch_age < max_latch:
                    latch_age += 1
                    # Keep updated tighter/current critical line check: price holds above latched C_crit & current M_safe > 0.15
                    if (yct >= latch_y_crit + hold_buf * at) and (ms_t >= 0.15):
                        state[t] = WD3_PULLBACK_HELD_ABOVE_CRIT
                        latched_crit_price[t] = p0 + sf * latch_y_crit
                    else:
                        latch_age = -1
                        state[t] = WD1_WEAK_CHOP_IMPULSE if weak_imp[t] else WD0_UNARMED
                else:
                    latch_age = -1
                    state[t] = WD1_WEAK_CHOP_IMPULSE if weak_imp[t] else WD0_UNARMED

            by_form[fm][sgn] = {
                "state": state,
                "m_safe_atr": np.nan_to_num(m_safe, nan=-999.0),
                "r_safe_ratio": np.nan_to_num(r_safe, nan=-999.0),
                "laminar_etr": etr_best,
                "c_crit_price": c_crit_price,
                "latched_crit_price": latched_crit_price,
                "is_preorbit_armed": (state == WD2_WAVE1_ORBIT_ARMED) | (state == WD3_PULLBACK_HELD_ABOVE_CRIT),
                "is_pullback_held": state == WD3_PULLBACK_HELD_ABOVE_CRIT,
                "is_weak_impulse": state == WD1_WEAK_CHOP_IMPULSE,
            }

    return {
        "version": VERSION,
        "n": n,
        "params": params,
        "prim_ctx": pctx,
        "by_form": by_form,
    }


def scan_wave1_deduction_for_side(
    w1_ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F2_Laminar_Plus_DeductionSafety",
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in WAVE1_DED_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return w1_ctx["by_form"][formulation][side]


def make_wave1_deduction_regime_gate(
    *,
    mode: str = "preorbit_armed",
    formulation: str = "F2_Laminar_Plus_DeductionSafety",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        wctx = cache.get(key)
        if wctx is None:
            cache.clear()
            wctx = precompute_wave1_deduction_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
            )
            cache[key] = wctx
        d = wctx["by_form"][formulation][side]
        if mode == "pullback_held_only":
            return bool(d["is_pullback_held"][bar_index])
        return bool(d["is_preorbit_armed"][bar_index])

    return _gate


REGIME_FN = make_wave1_deduction_regime_gate()
