r"""Decoupled Mid-Trend Fast S-Curve (`MA5` & `MA10` Forefront-Synced) + Good-K Entry Trigger
(`midtrend_fast_s_v1`, D-68 / D-72 / D-75 / D-77 / D-78 / D-80).

Purpose & architectural decoupling:
  - Designed specifically for ZPJ's missed-ignition problem: when the initial trend launch (`M1` box breakout
    or first `Evo2` S-curve) was missed and price is gliding inside an established trend stack (`20-35` orbit
    + `50/60` / `120/168` narrow floors), heavy 3-MA `in_trend_s_fsm` (`IT3`) fails (`-0.62R / -0.75R` in
    `Run 245`) because silk-orbit pullbacks barely dip to `MA5` or `MA10`.
  - Meanwhile, in ultra-smooth glides (`STR-V2-0015/S-0754` `MO 3m` and `S-0758` `sn 15m`), `MA5` alone does
    not bend deeply enough to fire `S_MA5`, whereas `S_MA10` with forefront `MA5` velocity sync (`u_5 > 0`
    and `G_{5,10} >= -0.15 ATR`, `F-188` echo-free guard) + Good-K thrust catches the exact continuation bar.
  - Zero regime-stack or exit logic is hardcoded inside this module (`D-72`): regime stacking comes from
    `quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py` and exits come from
    `quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py`.

Exact Mathematical Formulation (pure continuous OHLC, bit-exact mirror & scale invariant, zero calendar params `D-75`):
  Let $o_0 = O - C_0,\; h_0 = H - C_0,\; l_0 = L - C_0,\; c_0 = C - C_0$, $\text{ATR}_{14} = \text{SMA}_{14}(\text{TR})$,
  and polarity $\sigma \in \{+1, -1\}$:
  1. Good-K Thrust Bar (`GoodK(j, p)`):
     $$\frac{\sigma(c_0[j] - o_0[j])}{\text{ATR}_{14}[j]} \ge 0.30, \qquad
       \frac{w_{\text{fwd}}^{(\sigma)}[j]}{\max(h_0[j] - l_0[j], 10^{-12})} \le 0.25, \qquad
       \sigma\big(c_0[j] - \text{SMA}_p[j]\big) > 0$$
     where $w_{\text{fwd}}^{(+1)} = h_0 - c_0$ and $w_{\text{fwd}}^{(-1)} = c_0 - l_0$.
  2. Two Atomic Fast S-Curve Sub-Triggers (via `single_ma_s_fsm/v1` `turn_confirm` $S_2/S_3 \to S_4$):
     - `TRIG_SMA5_GK` ($p = 5$):
       $$\text{turn\_confirm}_{5}^{(\sigma)}[j] \;\land\; \text{GoodK}(j, 5) \;\land\;
         \frac{\sigma(\text{SMA}_5[j] - \text{SMA}_{20}[j])}{\text{ATR}_{14}[j]} > -0.10$$
     - `TRIG_SMA10_SYNC_GK` ($p = 10$, forefront `MA5` sync eliminating 10-bar SMA dropout echo):
       $$\text{turn\_confirm}_{10}^{(\sigma)}[j] \;\land\; \text{GoodK}(j, 5) \;\land\;
         \sigma(\text{SMA}_5[j] - \text{SMA}_5[j-1]) > 0 \;\land\;
         \frac{\sigma(\text{SMA}_5[j] - \text{SMA}_{20}[j])}{\text{ATR}_{14}[j]} > -0.10$$
  3. Causal Micro-Pullback Swing Stop (`resolve_midtrend_stop`):
     Anchored at the causal `S1 -> S2` deceleration onset $i_{\max}[j]$ bounded to the local pause window
     $j_0 = \min\big(j - 1,\; \max(0,\; j - 7,\; i_{\max}[j])\big)$:
     $$\text{SL}^{(+1)} = \min_{k \in [j_0, j]} L_k - \text{tick}, \qquad
       \text{SL}^{(-1)} = \max_{k \in [j_0, j]} H_k + \text{tick}, \qquad
       R_0 = |C_j - \text{SL}| \in [8\,\text{tick},\; 3.5\,\text{ATR}_{14}(j)]$$
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S4_TURN_CONFIRM,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-midtrend-fast-s-gk"

TRIG_SMA5_GK = "SMA5_GK"
TRIG_SMA10_SYNC_GK = "SMA10_SYNC_GK"

ENTRY_VARIANTS: Tuple[str, ...] = (
    " SMA5_GK_Only".strip(),
    "SMA10_Sync_GK_Only",
    "Union_SMA5_SMA10_Sync_GK",
)


def precompute_midtrend_fast_s_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    shared_sfsm_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute drift-free p0-shifted fast S-turn + Good-K masks for `p in (5, 10)`."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    if n < 25:
        empty_b = np.zeros(n, dtype=bool)
        empty_f = np.full(n, np.nan, dtype=np.float64)
        return {
            "version": VERSION,
            "n": n,
            "atr14": empty_f,
            "by_side": {
                1: {"sma5_gk": empty_b.copy(), "sma10_sync_gk": empty_b.copy()},
                -1: {"sma5_gk": empty_b.copy(), "sma10_sync_gk": empty_b.copy()},
            },
        }

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr14 = compute_atr14(h0, l0, c0, period=14)
    ma5 = compute_sma(c0, 5)
    ma10 = compute_sma(c0, 10)
    ma20 = compute_sma(c0, 20)
    d_ma5 = np.r_[np.nan, ma5[1:] - ma5[:-1]]

    if shared_sfsm_ctx is None or not ({5, 10} <= set(shared_sfsm_ctx.get("periods", ()))):
        sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(5, 10))
    else:
        sfsm_ctx = shared_sfsm_ctx

    s5 = scan_single_ma_s_fsm(sfsm_ctx, 5)
    s10 = scan_single_ma_s_fsm(sfsm_ctx, 10)

    valid = np.isfinite(atr14) & (atr14 > 0.0) & np.isfinite(ma5) & np.isfinite(ma10) & np.isfinite(ma20) & np.isfinite(d_ma5)
    atr_safe = np.where(valid, atr14, np.nan)
    rng = np.maximum(h0 - l0, 1e-12)

    by_side: Dict[int, Dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        sf = float(sgn)
        body_atr = sf * (c0 - o0) / atr_safe
        fwd_wick = (h0 - c0) if sgn == 1 else (c0 - l0)
        wick_ratio = fwd_wick / rng

        gk_base = valid & (body_atr >= 0.30) & (wick_ratio <= 0.25)
        gk_5 = gk_base & ((sf * (c0 - ma5)) > 0.0)

        g5_20 = sf * (ma5 - ma20) / atr_safe
        u5_pos = (sf * d_ma5) > 0.0

        st5 = s5[sgn]["state"]
        st10 = s10[sgn]["state"]
        turn5 = (st5 == STATE_S4_TURN_CONFIRM) & (np.r_[0, st5[:-1]] != STATE_S4_TURN_CONFIRM)
        turn10 = (st10 == STATE_S4_TURN_CONFIRM) & (np.r_[0, st10[:-1]] != STATE_S4_TURN_CONFIRM)

        m_sma5 = turn5 & gk_5 & (g5_20 > -0.10)
        m_sma10_sync = turn10 & gk_5 & u5_pos & (g5_20 > -0.10)

        by_side[sgn] = {
            "sma5_gk": m_sma5,
            "sma10_sync_gk": m_sma10_sync,
            "imax5": s5[sgn]["imax_idx"],
            "imax10": s10[sgn]["imax_idx"],
        }

    return {
        "version": VERSION,
        "n": n,
        "atr14": atr14,
        "by_side": by_side,
    }


def resolve_midtrend_stop(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr14: np.ndarray,
    j: int,
    side: int,
    carrier_p: int,
    tick: float,
    *,
    imax_j: int = -1,
    min_stop_ticks: float = 8.0,
    max_risk_atr: float = 3.5,
) -> Tuple[float, float, bool]:
    """Compute strictly causal pullback-extreme initial SL anchored at `S1->S2` pause onset."""
    _ = carrier_p
    n = len(c)
    if j < 5 or j >= n or tick <= 0.0 or side not in (1, -1):
        return (math.nan, math.nan, False)
    atr_j = float(atr14[j])
    if not (math.isfinite(atr_j) and atr_j > 0.0):
        return (math.nan, math.nan, False)

    j0 = max(0, j - 7)
    if 0 <= int(imax_j) <= j - 1:
        j0 = max(j0, int(imax_j))
    c_j = float(c[j])
    if side == 1:
        ext_low = float(np.min(l[j0 : j + 1]))
        sl_p = ext_low - tick
        rk = c_j - sl_p
    else:
        ext_high = float(np.max(h[j0 : j + 1]))
        sl_p = ext_high + tick
        rk = sl_p - c_j

    if not (math.isfinite(sl_p) and sl_p > 0.0 and math.isfinite(rk) and rk > 0.0):
        return (math.nan, math.nan, False)
    if (rk / tick) < min_stop_ticks - 1e-9:
        return (sl_p, rk, False)
    if rk > max_risk_atr * atr_j + 1e-12:
        return (sl_p, rk, False)
    return (sl_p, rk, True)


def scan_midtrend_fast_s_entries(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    tick: float,
    *,
    min_j: int = 25,
    min_stop_ticks: float = 8.0,
    max_risk_atr: float = 3.5,
    shared_sfsm_ctx: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Scan causal mid-trend `S_MA5+GK` and `S_MA10(u5>0)+GK` events (deduplicated per `(j, side)`)."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    ctx = precompute_midtrend_fast_s_context(o_arr, h_arr, l_arr, c_arr, shared_sfsm_ctx=shared_sfsm_ctx)
    atr14 = ctx["atr14"]
    n = ctx["n"]
    lo = max(20, int(min_j))

    events: List[Dict[str, Any]] = []
    for sgn in (1, -1):
        m5 = ctx["by_side"][sgn]["sma5_gk"]
        m10 = ctx["by_side"][sgn]["sma10_sync_gk"]
        im5 = ctx["by_side"][sgn].get("imax5")
        im10 = ctx["by_side"][sgn].get("imax10")
        union_idx = np.flatnonzero((m5 | m10)[lo:]) + lo
        for j_raw in union_idx:
            j = int(j_raw)
            has5 = bool(m5[j])
            has10 = bool(m10[j])

            chosen_p: Optional[int] = None
            sl_val, rk_val = math.nan, math.nan
            if has5:
                sl5, rk5, ok5 = resolve_midtrend_stop(
                    h_arr, l_arr, c_arr, atr14, j, sgn, 5, tick,
                    imax_j=int(im5[j]) if im5 is not None else -1,
                    min_stop_ticks=min_stop_ticks, max_risk_atr=max_risk_atr,
                )
                if ok5:
                    chosen_p, sl_val, rk_val = 5, sl5, rk5
            if chosen_p is None and has10:
                sl10, rk10, ok10 = resolve_midtrend_stop(
                    h_arr, l_arr, c_arr, atr14, j, sgn, 10, tick,
                    imax_j=int(im10[j]) if im10 is not None else -1,
                    min_stop_ticks=min_stop_ticks, max_risk_atr=max_risk_atr,
                )
                if ok10:
                    chosen_p, sl_val, rk_val = 10, sl10, rk10

            if chosen_p is None:
                continue

            events.append({
                "j": j,
                "side": int(sgn),
                "has_sma5_gk": has5,
                "has_sma10_sync_gk": has10,
                "carrier_p": int(chosen_p),
                "trig_kind": TRIG_SMA5_GK if (has5 and chosen_p == 5) else TRIG_SMA10_SYNC_GK,
                "scale_f": 5 if chosen_p == 5 else 10,
                "scale_m": 10 if chosen_p == 5 else 20,
                "sl_price": float(sl_val),
                "risk_denom": float(rk_val),
                "atr14": float(atr14[j]),
            })

    events.sort(key=lambda d: (d["j"], -d["side"]))
    return events


__all__ = [
    "ENTRY_VARIANTS",
    "TRIG_SMA10_SYNC_GK",
    "TRIG_SMA5_GK",
    "VERSION",
    "precompute_midtrend_fast_s_context",
    "resolve_midtrend_stop",
    "scan_midtrend_fast_s_entries",
]
