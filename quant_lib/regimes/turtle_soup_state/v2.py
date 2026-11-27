"""Turtle Soup v2: Long No-S-Wave Vacuum + Multi-Bar Sweep-Reclaim State Machine (`D-72 / D-75 / D-77 / D-78`).

Research origin:
  ZPJ's 2026-11-27 SSE.000852 (`15m / 60m / 120m`) multi-bar Turtle Soup case study
  where `v1.py` (`age_low >= 3` & single-bar pierce-reclaim) missed 100% of multi-bar bottom
  probes (`4~6` bars below prior swing low before sharp 2-day 67%~75% V-retracement), and
  ZPJ's structural hypothesis:
    "Prior wave persisted for a long duration with NO intermediate S-curve fluctuation,
     followed by a Turtle Soup trap that eats back most of the prior wave's space."

Mathematical Formulations (pure continuous OHLC + numpy, zero calendar params, strictly causal,
exact affine mirror `P' = K - P` & scale `P' = alpha * P` invariant via origin shift `p0 = c[0]`):
  Let `d_prior = -side` (`side in {+1, -1}` reversal polarity; `fav_ext = h0` / `-l0`,
  `adv_ext = l0` / `-h0`, `sc = side * c0`, `so = side * o0`).
  1. Prior-trend persistence `k_persist[t] = max(k20[t], k35[t])` where `kP[t]` counts
     consecutive bars ending at `t` with `d_prior * (maP[j] - maP[j - 3]) > 0`.
  2. Kinematic prior-trend S-relay mask `kin_s_relay[m]` (direction `d_prior`, `m >= 40`):
     - `d_prior * (ma20[m-5:m+1] - ma35[m-5:m+1]) > 0.10 * atr[m-5:m+1]`
     - `d_prior * (ma20[m] - ma20[m-3]) > 0.15 * atr[m]`
     - `all(d_prior * (c0[m-6:m+1] - ma35[m-6:m+1]) > 0)`
     - `all(d_prior * (ma10[m-8:m+1] - ma20[m-8:m+1]) >= -0.20 * atr[m-8:m+1])`
     - `any_{u in [m-10, m-5]} (d_prior * (ma10[u] - ma10[u-3]) > 0.10 * atr[u])`
     - `min_{u in [m-6, m-2]} (d_prior * (ma10[u] - ma10[u-3]) / atr[u]) <= 0.10`
     - `d_prior * (ma10[m] - ma10[m-2]) >= 0.30 * atr[m]` and `d_prior * (ma10[m] - ma20[m]) > 0`
     (Optional `external_s_mask` may replace `kin_s_relay` for exact `SC_evo2` ablation.)
  3. Causal 5-bar swing pivot anchor `k in [t - lookback, t - 3]` (`lookback = 45`):
     `adv_ext[k] <= min(adv_ext[k-2], adv_ext[k-1], adv_ext[k+1], adv_ext[k+2])`, `A = adv_ext[k]`.
     In `[probe_start, t]` (`probe_start = max(k + 2, t - max_probe_bars + 1)`, `max_probe_bars = 8`):
     - Intact pre-probe shelf: `min(sc[k+1:probe_start]) >= A - 0.15 * atr[t]`
     - Multi-bar undercut: `e_probe = min(adv_ext[probe_start:t+1])`, `1e-9 < (A - e_probe)/atr[t] <= 2.50`
     - Causal reclaim candle at `t`: `sc[t] > A`, `sc[t] > so[t]`, and (`sc[t-1] <= A` or `adv_ext[t] < A`),
       6-bar same-side cooldown.
  4. Three zero-patch formulations (`V2_FORMULATIONS`):
     - `F3_MultiBarSweep_Ctrl`: valid pivot anchor with `leg1_atr >= 2.50` (unrestricted S-history).
     - `F1_NoS_VacuumSweep`: `F3` with `leg1_atr >= 4.00`, `k_persist[t-1] >= 20`, AND **zero** `d_prior`
       S-relays inside `[max(0, t - k_persist[t-1]), probe_start - 1]`.
     - `F2_TwoLeg_NonSTrap`: `F1` where intermediate bounce `b_mid = max(fav_ext[k+1:t]) - A` satisfies
       `b_mid >= 1.80 * atr[t]`, `b_mid >= 0.20 * leg1_amp`, and `(A - e_probe) <= 0.70 * b_mid`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "2.0.0-tsoup-v2"

V2_FORMULATIONS: Tuple[str, ...] = (
    "F1_NoS_VacuumSweep",
    "F2_TwoLeg_NonSTrap",
    "F3_MultiBarSweep_Ctrl",
)

TURTLE_SOUP_CLASSES: Tuple[str, ...] = (
    "TS_Against",
    "TS_With",
    "TS_Both",
    "TS_Neutral",
)

_EPS = 1e-11


def _compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def _compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(
            h[1:] - l[1:],
            np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)),
        )
    return _compute_sma(tr, 14)


def _compute_kinematic_s_mask(
    c0: np.ndarray,
    ma10: np.ndarray,
    ma20: np.ndarray,
    ma35: np.ndarray,
    atr: np.ndarray,
    d_prior: int,
) -> np.ndarray:
    """Detect clean kinematic S-curve relays along `d_prior in {+1, -1}`."""
    n = len(c0)
    mask = np.zeros(n, dtype=bool)
    if n <= 40:
        return mask
    dp = float(d_prior)
    for m in range(40, n):
        am = float(atr[m])
        if not np.isfinite(am) or am <= 0.0:
            continue
        if not np.all(np.isfinite(atr[m - 8 : m + 1])) or not np.all(atr[m - 8 : m + 1] > 0.0):
            continue
        if not np.all(dp * (ma20[m - 5 : m + 1] - ma35[m - 5 : m + 1]) > 0.10 * atr[m - 5 : m + 1]):
            continue
        if dp * (ma20[m] - ma20[m - 3]) <= 0.15 * am:
            continue
        if not np.all(dp * (c0[m - 6 : m + 1] - ma35[m - 6 : m + 1]) > 0.0):
            continue
        if not np.all(dp * (ma10[m - 8 : m + 1] - ma20[m - 8 : m + 1]) >= -0.20 * atr[m - 8 : m + 1]):
            continue
        if not any(dp * (ma10[u] - ma10[u - 3]) > 0.10 * atr[u] for u in range(m - 10, m - 4)):
            continue
        min_dip = min(float(dp * (ma10[u] - ma10[u - 3]) / atr[u]) for u in range(m - 6, m - 1))
        if min_dip > 0.10:
            continue
        if dp * (ma10[m] - ma10[m - 2]) >= 0.30 * am and dp * (ma10[m] - ma20[m]) > 0.0:
            mask[m] = True
    return mask


def _compute_persist_lengths(ma20: np.ndarray, ma35: np.ndarray, d_prior: int) -> np.ndarray:
    """Consecutive bars with `d_prior * (MA[j] - MA[j-3]) > 0` for `max(MA20, MA35)`."""
    n = len(ma20)
    k20 = np.zeros(n, dtype=np.int32)
    k35 = np.zeros(n, dtype=np.int32)
    dp = float(d_prior)
    for j in range(23, n):
        if np.isfinite(ma20[j]) and np.isfinite(ma20[j - 3]) and dp * (ma20[j] - ma20[j - 3]) > _EPS:
            k20[j] = k20[j - 1] + 1
    for j in range(38, n):
        if np.isfinite(ma35[j]) and np.isfinite(ma35[j - 3]) and dp * (ma35[j] - ma35[j - 3]) > _EPS:
            k35[j] = k35[j - 1] + 1
    return np.maximum(k20, k35)


def precompute_turtle_soup_v2(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    lookback: int = 45,
    max_probe_bars: int = 8,
    hold_bars: int = 12,
    cooldown_bars: int = 6,
    external_s_mask: Optional[Dict[int, np.ndarray]] = None,
) -> Dict[str, Any]:
    """Precompute causal, affine-mirror & scale-invariant Turtle Soup v2 masks and events."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    empty_mode = {
        mode: {
            "bull_sweep": np.zeros(n, dtype=bool),
            "bear_sweep": np.zeros(n, dtype=bool),
            "bull_active": np.zeros(n, dtype=bool),
            "bear_active": np.zeros(n, dtype=bool),
            "events": [],
        }
        for mode in V2_FORMULATIONS
    }
    if n <= 55:
        return {"n": int(n), "modes": empty_mode}

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr = _compute_atr14(h0, l0, c0)
    ma10 = _compute_sma(c0, 10)
    ma20 = _compute_sma(c0, 20)
    ma35 = _compute_sma(c0, 35)

    for side in (1, -1):
        d_prior = -side
        s_f = float(side)
        so = s_f * o0
        sc = s_f * c0
        fav_ext = h0 if side == 1 else -l0
        adv_ext = l0 if side == 1 else -h0

        k_persist = _compute_persist_lengths(ma20, ma35, d_prior)
        if external_s_mask is not None and d_prior in external_s_mask:
            s_mask = np.asarray(external_s_mask[d_prior], dtype=bool)
        else:
            s_mask = _compute_kinematic_s_mask(c0, ma10, ma20, ma35, atr, d_prior)
        s_cumsum = np.cumsum(s_mask.astype(np.int32))

        is_piv = np.zeros(n, dtype=bool)
        for k in range(5, n - 2):
            ak = adv_ext[k]
            if (
                ak <= adv_ext[k - 2] + _EPS
                and ak <= adv_ext[k - 1] + _EPS
                and ak <= adv_ext[k + 1] + _EPS
                and ak <= adv_ext[k + 2] + _EPS
            ):
                is_piv[k] = True

        sweep_key = "bull_sweep" if side == 1 else "bear_sweep"
        active_key = "bull_active" if side == 1 else "bear_active"
        last_fire: Dict[str, int] = {m: -1000 for m in V2_FORMULATIONS}
        last_act_t: Dict[str, int] = {m: -1 for m in V2_FORMULATIONS}
        last_act_ext: Dict[str, float] = {m: 0.0 for m in V2_FORMULATIONS}

        for t in range(50, n):
            at = float(atr[t])
            if np.isfinite(at) and at > 0.0 and (sc[t] - so[t] > _EPS):
                k_lo = max(5, t - lookback)
                k_hi = t - 3  # inclusive, so k + 2 <= t - 1 < t (strictly causal)
                best_by_mode: Dict[str, Tuple[int, float, int, float, float, float, float]] = {}

                prior_45_peak = float(np.max(fav_ext[max(0, t - 45) : t + 1]))

                for k in range(k_hi, k_lo - 1, -1):
                    if not is_piv[k]:
                        continue
                    anchor = float(adv_ext[k])
                    if not (sc[t] > anchor + _EPS):
                        continue
                    if not (sc[t - 1] <= anchor + _EPS or adv_ext[t] < anchor - _EPS):
                        continue

                    probe_start = max(k + 2, t - max_probe_bars + 1)
                    if probe_start > k + 1:
                        if float(np.min(sc[k + 1 : probe_start])) < anchor - 0.15 * at:
                            continue

                    e_probe = float(np.min(adv_ext[probe_start : t + 1]))
                    undercut_atr = (anchor - e_probe) / at
                    if undercut_atr <= 1e-6 or undercut_atr > 2.50:
                        continue

                    orig_start = max(0, k - 35)
                    prior_peak = float(np.max(fav_ext[orig_start : k + 1]))
                    leg1_amp = prior_peak - anchor
                    leg1_atr = leg1_amp / at
                    if leg1_atr < 2.50:
                        continue

                    span_45 = max(prior_45_peak - e_probe, 1e-12)
                    kp_prev = int(k_persist[t - 1])
                    win_s_start = max(0, t - kp_prev)
                    if probe_start > win_s_start:
                        lo_s = int(s_cumsum[win_s_start - 1]) if win_s_start > 0 else 0
                        n_s_relays = int(s_cumsum[probe_start - 1]) - lo_s
                    else:
                        n_s_relays = 0

                    cand_tuple = (
                        k,
                        leg1_atr,
                        kp_prev,
                        undercut_atr,
                        span_45,
                        e_probe,
                        anchor,
                    )

                    if "F3_MultiBarSweep_Ctrl" not in best_by_mode:
                        best_by_mode["F3_MultiBarSweep_Ctrl"] = cand_tuple

                    is_f1 = (leg1_atr >= 4.00) and (kp_prev >= 20) and (n_s_relays == 0)
                    if is_f1 and "F1_NoS_VacuumSweep" not in best_by_mode:
                        best_by_mode["F1_NoS_VacuumSweep"] = cand_tuple

                    if is_f1:
                        b_mid = float(np.max(fav_ext[k + 1 : t])) - anchor
                        if (
                            b_mid >= 1.80 * at
                            and b_mid >= 0.20 * leg1_amp
                            and (anchor - e_probe) <= 0.70 * b_mid
                        ):
                            if "F2_TwoLeg_NonSTrap" not in best_by_mode:
                                best_by_mode["F2_TwoLeg_NonSTrap"] = cand_tuple

                for mode, (k_idx, l1_atr, kp_val, u_atr, span45, e_prb, anc) in best_by_mode.items():
                    if t - last_fire[mode] >= cooldown_bars:
                        md = empty_mode[mode]
                        md[sweep_key][t] = True
                        md["events"].append(
                            {
                                "j": int(t),
                                "side": int(side),
                                "anchor_idx": int(k_idx),
                                "anchor_level_0": round(float(s_f * anc), 6),
                                "sweep_extreme_0": round(float(s_f * e_prb), 6),
                                "leg1_atr": round(float(l1_atr), 4),
                                "k_persist": int(kp_val),
                                "undercut_atr": round(float(u_atr), 4),
                                "prior_45b_span": float(span45),
                                "atr_t": float(at),
                            }
                        )
                        last_fire[mode] = t
                        last_act_t[mode] = t
                        last_act_ext[mode] = float(e_prb)

            # Update causal active state per mode (invalidated immediately if broken)
            for mode in V2_FORMULATIONS:
                if last_act_t[mode] >= 0:
                    if (t - last_act_t[mode] <= hold_bars) and (sc[t] >= last_act_ext[mode] - _EPS):
                        empty_mode[mode][active_key][t] = True
                    else:
                        last_act_t[mode] = -1

    for mode in V2_FORMULATIONS:
        empty_mode[mode]["events"].sort(key=lambda e: (e["j"], -e["side"]))
    return {"n": int(n), "modes": empty_mode}


def classify_turtle_soup_v2_for_side(
    ts_v2_ctx: Dict[str, Any],
    mode: str,
    j: int,
    side: int,
) -> str:
    """Return directional Turtle Soup v2 active state relative to candidate `side` at bar `j`."""
    n = int(ts_v2_ctx["n"])
    if side not in (1, -1) or not (0 <= j < n) or mode not in ts_v2_ctx["modes"]:
        return "TS_Neutral"
    md = ts_v2_ctx["modes"][mode]
    b_act = bool(md["bull_active"][j])
    s_act = bool(md["bear_active"][j])
    with_act = b_act if side == 1 else s_act
    against_act = s_act if side == 1 else b_act
    if with_act and against_act:
        return "TS_Both"
    if against_act:
        return "TS_Against"
    if with_act:
        return "TS_With"
    return "TS_Neutral"
