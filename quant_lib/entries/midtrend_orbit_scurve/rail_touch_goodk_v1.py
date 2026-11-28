r"""Decoupled Lightweight Rail-Touch & Two-Bar Pause-Reclaim Good-K Entry Module
(`rail_touch_goodk_v1`, `D-68 / D-72 / D-75 / D-77 / D-78 / D-80`).

Preserves `midtrend_fast_s_v1.py` (`SHA12 = 4931fa2e463d`) untouched per `AGENTS.md` Rule 6.

Physical Problem Solved:
  In `Run 250`, `ma_cascade_v2` state lamps generated `+192.87R ~ +278.67R` under `20`-seed Same-Gate Random +
  `ORX6`, yet `midtrend_fast_s_v1` captured only `+142.83R` (`ΔSameGate = -0.0354R ~ -0.0811R`) and missed
  `GFEX.lc 15m 2025-10-16 14:45`, `SHFE.sn2612P350000 3m 22:51~23:12`, `MO2612-C-6000 3m 10:30/10:48`, and
  `SSE.000852 1m 09:32/09:44`.
  Root cause: `midtrend_fast_s_v1` requires `single_ma_s_fsm(5 or 10)` to complete a multi-bar `S1->S2->S3->S4`
  inflection cycle (`d_ma <= 0` then `> 0`). In real Wave-1 / early-orbit trends, price pauses or dips for only
  `1~3` bars toward `[MA20, MA10, MA5]` while `MA5` and `MA10` keep rising monotonically; waiting for `MA5` to
  bend negative delays entry by `5~12` bars or misses the entire move until the final top (`SN_P 3m 00:03`).

Three Competing Zero-Patch Mathematical Formulations (`RTG_FORMULATIONS`, pure continuous OHLC, `p_0 = C_0`
origin-shifted, bit-exact mirror & positive-scale invariant, zero regime/exit/calendar imports `D-75`):
  Let polarity $\sigma \in \{+1, -1\}$, $\text{ATR}_{14} = \text{SMA}_{14}(\text{TR})$, range $R_j = \max(H_j - L_j, 10^{-12})$,
  directional close lock $P_{\text{dir}}(j, +1) = (C_j - L_j)/R_j$, $P_{\text{dir}}(j, -1) = (H_j - C_j)/R_j$,
  and directional adverse extreme $E_k^{(+1)} = L_k,\; E_k^{(-1)} = H_k$:

  1. `F1_RailPocket_Reclaim_GoodK` (贴轨口袋回踩重夺好 K，抗 `j-10` 峰值退窗回声 `F-14`):
     - Carrier alignment: $\sigma \Delta \text{SMA}_{20}[j] > 0 \land \sigma \Delta \text{SMA}_{35}[j] > 0 \land (\sigma \Delta \text{SMA}_5[j] > 0 \lor \sigma \Delta \text{SMA}_{10}[j] > 0) \land \sigma(\text{SMA}_{10}[j] - \text{SMA}_{20}[j]) > 0$;
     - 3-bar rail-pocket touch & outer-rail hold ($k \in \{j-2, j-1, j\}$):
       $$\min_{k \in [j-2, j]} \frac{\sigma(E_k^{(\sigma)} - \text{SMA}_{10}[k])}{\text{ATR}_{14}[j]} \le 0.35
         \quad \land \quad
         \min_{k \in [j-2, j]} \frac{\sigma(E_k^{(\sigma)} - \text{SMA}_{35}[k])}{\text{ATR}_{14}[j]} \ge -0.35$$
     - Prior 2-bar pause/sweep + Good-K reclaim above `MA5 & MA10` without nosebleed chase:
       $$\Big(\min_{m \in \{1, 2\}} \frac{\sigma(C_{j-m} - O_{j-m})}{\text{ATR}_{14}[j]} \le 0.10 \;\lor\; \sigma(E_j^{(\sigma)} - E_{j-1}^{(\sigma)}) < 0\Big)$$
       $$\land\; \frac{\sigma(C_j - O_j)}{\text{ATR}_{14}[j]} \ge 0.30 \;\land\; P_{\text{dir}}(j, \sigma) \ge 0.75
         \;\land\; \sigma(C_j - \text{SMA}_5[j]) > 0 \;\land\; \sigma(C_j - \text{SMA}_{10}[j]) > 0
         \;\land\; \frac{\sigma(C_j - \text{SMA}_{20}[j])}{\text{ATR}_{14}[j]} \le 2.50$$

  2. `F2_TwoBar_PauseReclaim_OnRail` (双 K 停顿反包 / 刺破前低深收回好 K，抗 `F-14` 回声):
     - Carrier alignment: $\sigma \Delta \text{SMA}_{20}[j] > 0 \land \sigma \Delta \text{SMA}_{35}[j] > 0 \land (\sigma \Delta \text{SMA}_5[j] > 0 \lor \sigma \Delta \text{SMA}_{10}[j] > 0) \land (\sigma(\text{SMA}_5[j] - \text{SMA}_{20}[j]) > 0 \lor \sigma(\text{SMA}_{10}[j] - \text{SMA}_{20}[j]) > 0)$;
     - Two-bar rest-engulf OR adverse-sweep thrust:
       $$\text{RestEngulf}_j = \Big(\frac{\sigma(C_{j-1} - O_{j-1})}{\text{ATR}_{14}[j]} \le 0.08\Big)
         \land \Big(\sigma\big(C_j - \text{BodyTop}_{j-1}^{(\sigma)}\big) > 0\Big)$$
       $$\text{SweepGo}_j = \Big(\sigma(E_j^{(\sigma)} - E_{j-1}^{(\sigma)}) < 0\Big)
         \land \Big(\frac{\sigma(C_j - C_{j-1})}{\text{ATR}_{14}[j]} \ge 0.35\Big)$$
       where $\text{BodyTop}_{j-1}^{(+1)} = \max(O_{j-1}, C_{j-1})$ and $\text{BodyTop}_{j-1}^{(-1)} = \min(O_{j-1}, C_{j-1})$;
     - Rail floor support & 2-bar box close lock ($P_{\text{box}}(j-1, j, \sigma) \ge 2/3$, consistent with `two_bar_k`):
       $$(\text{RestEngulf}_j \lor \text{SweepGo}_j)
         \;\land\; \min_{k \in [j-2, j]} \frac{\sigma(E_k^{(\sigma)} - \text{SMA}_{20}[k])}{\text{ATR}_{14}[j]} \ge -0.25
         \;\land\; \frac{\sigma(C_j - O_j)}{\text{ATR}_{14}[j]} \ge 0.25
         \;\land\; P_{\text{box}}(j-1, j, \sigma) \ge \frac{2}{3}
         \;\land\; \frac{w_{\text{fwd}}^{(\sigma)}[j]}{R_j} \le 0.35$$
       $$\land\; \sigma(C_j - \text{SMA}_5[j]) > 0 \;\land\; \sigma(C_j - \text{SMA}_{10}[j]) > 0
         \;\land\; \sigma(C_j - \text{SMA}_{20}[j]) > 0$$

  3. `F3_RibbonOnset_Or_RailPocket` (四线初齐首棒突破 $\cup$ `F1` 贴轨口袋好 K):
     - Combines `F1_RailPocket_Reclaim_GoodK` with fresh 4-MA ribbon alignment onset (`MA5 > MA10 > MA20 > MA35`
       and all four 1-bar slopes $> 0$ turning true within `[j-1, j]` after being false at `j-2`), accompanied by
       a clean thrust bar ($\sigma(C_j - O_j)/\text{ATR}_{14}[j] \ge 0.30 \land P_{\text{dir}}(j, \sigma) \ge 0.75 \land d_{20}[j] \le 2.60$).

  4. Causal Pattern-Matched Micro-Pullback Initial Stop (`resolve_rail_touch_stop`):
     Matches exact pattern span ($w = 2$ bars $[j-1, j]$ for 2-bar `F2`, $w = 3$ bars $[j-2, j]$ for 3-bar `F1/F3`):
     $$\text{SL}^{(+1)} = \min_{k \in [\max(0, j-w+1), j]} L_k - \text{tick}, \qquad
       \text{SL}^{(-1)} = \max_{k \in [\max(0, j-w+1), j]} H_k + \text{tick}, \qquad
       R_0 = |C_j - \text{SL}| \in [8\,\text{tick},\; 3.5\,\text{ATR}_{14}(j)]$$
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-rail-touch-goodk"

RTG_F1_RAIL_POCKET = "F1_RailPocket_Reclaim_GoodK"
RTG_F2_TWOBAR_PAUSE = "F2_TwoBar_PauseReclaim_OnRail"
RTG_F3_ONSET_OR_POCKET = "F3_RibbonOnset_Or_RailPocket"

RTG_FORMULATIONS: Tuple[str, ...] = (
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    RTG_F3_ONSET_OR_POCKET,
)


def _rolling_min_3(arr: np.ndarray) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < 3:
        return out
    out[2:] = np.min(sliding_window_view(arr, 3), axis=-1)
    return out


def precompute_rail_touch_goodk_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
) -> Dict[str, Any]:
    """Precompute all 3 competing rail-touch / 2-bar pause-reclaim entry masks for both sides."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    if n < 40:
        empty_b = np.zeros(n, dtype=bool)
        empty_f = np.full(n, np.nan, dtype=np.float64)
        return {
            "version": VERSION,
            "n": n,
            "atr14": empty_f,
            "by_form": {fm: {1: empty_b.copy(), -1: empty_b.copy()} for fm in RTG_FORMULATIONS},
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
    ma35 = compute_sma(c0, 35)

    d_ma5 = np.r_[np.nan, ma5[1:] - ma5[:-1]]
    d_ma10 = np.r_[np.nan, ma10[1:] - ma10[:-1]]
    d_ma20 = np.r_[np.nan, ma20[1:] - ma20[:-1]]
    d_ma35 = np.r_[np.nan, ma35[1:] - ma35[:-1]]

    valid = (
        np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(ma5)
        & np.isfinite(ma10)
        & np.isfinite(ma20)
        & np.isfinite(ma35)
        & np.isfinite(d_ma5)
        & np.isfinite(d_ma10)
        & np.isfinite(d_ma20)
        & np.isfinite(d_ma35)
    )
    atr_safe = np.where(valid, atr14, np.nan)
    rng = np.maximum(h0 - l0, 1e-12)

    by_form: Dict[str, Dict[int, np.ndarray]] = {fm: {} for fm in RTG_FORMULATIONS}

    for sgn in (1, -1):
        sf = float(sgn)
        adv_ext = l0 if sgn == 1 else h0
        p_dir = ((c0 - l0) / rng) if sgn == 1 else ((h0 - c0) / rng)
        body_atr = sf * (c0 - o0) / atr_safe

        prev_body_atr = np.r_[np.nan, sf * (c0[:-1] - o0[:-1])] / atr_safe
        prev2_body_atr = np.r_[np.nan, np.nan, sf * (c0[:-2] - o0[:-2])] / atr_safe
        had_pause_2b = (prev_body_atr <= 0.10) | (prev2_body_atr <= 0.10)

        u5_pos = (sf * d_ma5) > 0.0
        u10_pos = (sf * d_ma10) > 0.0
        u20_pos = (sf * d_ma20) > 0.0
        u35_pos = (sf * d_ma35) > 0.0
        m10_gt_20 = (sf * (ma10 - ma20)) > 0.0
        m5_gt_20 = (sf * (ma5 - ma20)) > 0.0
        carrier_echo_free = u20_pos & u35_pos & (u5_pos | u10_pos)

        prev_body_top = np.maximum(o0[:-1], c0[:-1]) if sgn == 1 else np.minimum(o0[:-1], c0[:-1])
        reclaim_prev_top = np.r_[False, (sf * (c0[1:] - prev_body_top)) > 0.0]
        swept_prev_ext = np.r_[False, (sf * (adv_ext[1:] - adv_ext[:-1])) < 0.0]
        jump_over_prev_c = np.r_[np.nan, sf * (c0[1:] - c0[:-1])] / atr_safe

        dist_ext_10 = sf * (adv_ext - ma10)
        dist_ext_20 = sf * (adv_ext - ma20)
        dist_ext_35 = sf * (adv_ext - ma35)

        min3_ext_10_atr = _rolling_min_3(dist_ext_10) / atr_safe
        min3_ext_20_atr = _rolling_min_3(dist_ext_20) / atr_safe
        min3_ext_35_atr = _rolling_min_3(dist_ext_35) / atr_safe

        c_above_5 = (sf * (c0 - ma5)) > 0.0
        c_above_10 = (sf * (c0 - ma10)) > 0.0
        d20_atr = sf * (c0 - ma20) / atr_safe

        # F1: 3-bar rail-pocket touch (`<= 0.35 ATR` above MA10, `>= -0.35 ATR` above MA35) + pause/sweep + GoodK
        f1 = (
            valid
            & carrier_echo_free
            & m10_gt_20
            & (min3_ext_10_atr <= 0.35)
            & (min3_ext_35_atr >= -0.35)
            & (had_pause_2b | swept_prev_ext)
            & (body_atr >= 0.30)
            & (p_dir >= 0.75)
            & c_above_5
            & c_above_10
            & (d20_atr > 0.0)
            & (d20_atr <= 2.50)
        )

        # F2: Two-bar counter/doji rest engulf OR adverse-low sweep thrust supported by MA20
        box2_lo = np.r_[np.nan, np.minimum(l0[:-1], l0[1:])]
        box2_hi = np.r_[np.nan, np.maximum(h0[:-1], h0[1:])]
        box2_rng = np.maximum(box2_hi - box2_lo, 1e-12)
        p_box2 = ((c0 - box2_lo) / box2_rng) if sgn == 1 else ((box2_hi - c0) / box2_rng)
        fwd_wick_ratio = ((h0 - c0) / rng) if sgn == 1 else ((c0 - l0) / rng)

        rest_engulf = (prev_body_atr <= 0.08) & reclaim_prev_top
        sweep_go = swept_prev_ext & (jump_over_prev_c >= 0.35)
        f2 = (
            valid
            & carrier_echo_free
            & (m5_gt_20 | m10_gt_20)
            & (rest_engulf | sweep_go)
            & (min3_ext_20_atr >= -0.25)
            & (body_atr >= 0.25)
            & (p_box2 >= (2.0 / 3.0))
            & (fwd_wick_ratio <= 0.35)
            & c_above_5
            & c_above_10
            & (d20_atr > 0.0)
        )

        # F3: Fresh 4-MA full alignment onset (`MA5 > MA10 > MA20 > MA35`, all slopes > 0) OR F1 rail pocket
        full_rib = (
            valid
            & ((sf * (ma5 - ma10)) > 0.0)
            & m10_gt_20
            & ((sf * (ma20 - ma35)) > 0.0)
            & u5_pos
            & u10_pos
            & u20_pos
            & u35_pos
        )
        rib_prev2 = np.r_[False, False, full_rib[:-2]]
        fresh_rib_onset = (
            full_rib
            & (~rib_prev2)
            & (body_atr >= 0.30)
            & (p_dir >= 0.75)
            & c_above_5
            & (d20_atr > 0.0)
            & (d20_atr <= 2.60)
        )
        f3 = f1 | fresh_rib_onset

        by_form[RTG_F1_RAIL_POCKET][sgn] = f1
        by_form[RTG_F2_TWOBAR_PAUSE][sgn] = f2
        by_form[RTG_F3_ONSET_OR_POCKET][sgn] = f3

    return {
        "version": VERSION,
        "n": n,
        "atr14": atr14,
        "by_form": by_form,
    }


def resolve_rail_touch_stop(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr14: np.ndarray,
    j: int,
    side: int,
    tick: float,
    *,
    lookback_bars: int = 4,
    min_stop_ticks: float = 8.0,
    max_risk_atr: float = 3.5,
) -> Tuple[float, float, bool]:
    """Strictly causal 4-bar micro-pullback extreme stop `+- 1 tick`."""
    n = len(c)
    if j < 5 or j >= n or tick <= 0.0 or side not in (1, -1):
        return (math.nan, math.nan, False)
    atr_j = float(atr14[j])
    if not (math.isfinite(atr_j) and atr_j > 0.0):
        return (math.nan, math.nan, False)

    j0 = max(0, j - (max(1, int(lookback_bars)) - 1))
    c_j = float(c[j])
    if side == 1:
        sl_p = float(np.min(l[j0 : j + 1])) - tick
        rk = c_j - sl_p
    else:
        sl_p = float(np.max(h[j0 : j + 1])) + tick
        rk = sl_p - c_j

    if not (math.isfinite(sl_p) and sl_p > 0.0 and math.isfinite(rk) and rk > 0.0):
        return (math.nan, math.nan, False)
    if (rk / tick) < min_stop_ticks - 1e-9:
        return (sl_p, rk, False)
    if rk > max_risk_atr * atr_j + 1e-12:
        return (sl_p, rk, False)
    return (sl_p, rk, True)


def scan_rail_touch_goodk_entries(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    tick: float,
    *,
    formulation: str = RTG_F2_TWOBAR_PAUSE,
    min_j: int = 36,
    cooldown_bars: int = 3,
    min_stop_ticks: float = 8.0,
    max_risk_atr: float = 3.5,
    shared_rtg_ctx: Dict[str, Any] | None = None,
) -> List[Dict[str, Any]]:
    """Scan causal rail-touch / 2-bar pause-reclaim entries for a chosen formulation (`F1/F2/F3`)."""
    if formulation not in RTG_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}; expected one of {RTG_FORMULATIONS}")

    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    ctx = (
        shared_rtg_ctx
        if shared_rtg_ctx is not None
        else precompute_rail_touch_goodk_context(o_arr, h_arr, l_arr, c_arr)
    )
    atr14 = ctx["atr14"]
    lo = max(35, int(min_j))
    cd = max(1, int(cooldown_bars))
    stop_lb = 2 if formulation == RTG_F2_TWOBAR_PAUSE else 3

    events: List[Dict[str, Any]] = []
    for sgn in (1, -1):
        mask = ctx["by_form"][formulation][sgn]
        cand_idx = np.flatnonzero(mask[lo:]) + lo
        last_kept_j = -999999
        for j_raw in cand_idx:
            j = int(j_raw)
            if j - last_kept_j < cd:
                continue
            sl_val, rk_val, ok = resolve_rail_touch_stop(
                h_arr, l_arr, c_arr, atr14, j, sgn, tick,
                lookback_bars=stop_lb, min_stop_ticks=min_stop_ticks, max_risk_atr=max_risk_atr,
            )
            if not ok:
                continue
            last_kept_j = j
            events.append({
                "j": j,
                "side": int(sgn),
                "formulation": formulation,
                "trig_kind": formulation,
                "scale_f": 10,
                "scale_m": 20,
                "sl_price": float(sl_val),
                "risk_denom": float(rk_val),
                "atr14": float(atr14[j]),
            })

    events.sort(key=lambda d: (d["j"], -d["side"]))
    return events


__all__ = [
    "RTG_F1_RAIL_POCKET",
    "RTG_F2_TWOBAR_PAUSE",
    "RTG_F3_ONSET_OR_POCKET",
    "RTG_FORMULATIONS",
    "VERSION",
    "precompute_rail_touch_goodk_context",
    "resolve_rail_touch_stop",
    "scan_rail_touch_goodk_entries",
]
