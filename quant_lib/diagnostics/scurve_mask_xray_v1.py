r"""Read-Only Scale-Covariant `3x3` S-Curve Mask & Coupled Operator X-Ray (`scurve_mask_xray_v1`).

Design & Mathematical Specification (`D-68 / D-72 / D-75 / D-78 / D-80`):
  Purely read-only diagnostic & structural-tagging module (`zero` exit logic, `zero` calendar-time
  parameters, `zero` volume/OI inputs, `p0 = closes[0]` origin shift for exact affine mirror `P' = K - P`
  and positive scale `P'' = alpha * P` invariance). Keeps `auto_xray_abcd_v1.py` (`34e33cb19fa1`)
  100% untouched.

  Fixes the four cross-scale mathematical defects identified in `gemini_10-20/coupled_mask_registration.py`
  so `(f, m)` pairs `(5, 10)`, `(10, 20)`, `(20, 35)` (and arbitrary `3 <= f < m`) share a single
  dimensionally balanced coordinate system:

  1. **Origin-Shifted Causal Kinematics (`p0 = C[0]`, Fixed `ATR_14` Ruler)**:
     Let $c_0(t) = C_t - C_0$, $A_t = \max(\text{ATR}_{14}(t), 10^{-9})$, polarity $\sigma \in \{+1, -1\}$:
     - Raw 1-bar SMA velocity: $v_p(t) = \sigma \frac{\text{SMA}_p(t) - \text{SMA}_p(t-1)}{A_t}$
     - Brownian scale-invariant velocity ($\operatorname{Std}(\tilde{u}_p) \sim O(1)$):
       $$\tilde{u}_p(t) = \sqrt{p}\,v_p(t)$$
     - Brownian scale-invariant acceleration ($\operatorname{Std}(\tilde{a}_p) \sim O(1)$):
       $$\tilde{a}_p(t) = p\,\bigl(v_p(t) - v_p(t-1)\bigr)$$
     - Exact Brownian / drift corridor width scale factor ($\tau_{\text{corr}}(10,20) = 1.000$):
       $$\tau_{\text{corr}}(f, m) = \frac{m - f}{10}\sqrt{\frac{20}{m}}, \qquad \tilde{G}_{f,m}(t) = \frac{\sigma\bigl(\text{SMA}_f(t) - \text{SMA}_m(t)\bigr)}{A_t \cdot \tau_{\text{corr}}(f, m)}$$

  2. **Scale-Linear Windows (`f = 10 -> W_waist = 6, W_var = 12, W_wave = 16, W_echo = 5`)**:
     $$n_u = 3, \quad n_v = \max(3, \lfloor f / 2 \rfloor), \quad W_{\text{waist}} = \max(3, \text{round}(0.60 f)), \quad W_{\text{var}} = \max(6, \text{round}(1.20 f)), \quad W_{\text{wave}} = \max(8, \text{round}(1.60 f)), \quad W_e = \max(3, \text{round}(0.50 f))$$

  3. **Independent `3 x 3` Mask Taxonomy (`F_mask x M_mask`)**:
     - Fast Mask (`F_mask`) from waist minimum $\tilde{u}_{f,\min} = \min_{k \in [0, W_{\text{waist}}-1]} \tilde{u}_f(j - k)$:
       * `F1_DeepArc`: $\tilde{u}_{f,\min} \le -0.25$
       * `F2_StdArc`: $-0.25 < \tilde{u}_{f,\min} < 0.0$
       * `F3_FlatFlag`: $\tilde{u}_{f,\min} \ge 0.0$
     - Mid Mask (`M_mask`) from waist minimum $\tilde{u}_{m,\min}$ and retention ratio
       $r_M = \bar{\tilde{u}}_{m,\text{late}} / \max(\bar{\tilde{u}}_{m,\text{early}}^+, 10^{-6})$:
       * `M2_AccelArch`: $\tilde{u}_{m,\min} \ge 0.0 \land r_M > 1.15$
       * `M1_RigidLine`: $\tilde{u}_{m,\min} \ge 0.0 \land 0.90 \le r_M \le 1.15$
       * `M3_DecelDip`: $r_M < 0.90 \lor \tilde{u}_{m,\min} < 0.0$ (sub-flagged `is_m3_neg_spoon` when $\tilde{u}_{m,\min} < 0$)

  4. **Three Dimensionally Balanced Pure-2MA Coupled Operators (Zero `SMA35` Lock)**:
     Shared envelope `env_ok`: $\max_{k \in [0, f-1]} \tilde{G}_{f,m}(j-k) \ge 0.90$,
     $-0.25 < \tilde{G}_{f,m}(j) < \max_{k \in [0, f-1]} \tilde{G}_{f,m}(j-k)$,
     $-0.50 \le \tilde{u}_{f,\min} / \max(\tilde{u}_{f,\max}, 10^{-6}) \le +0.15$, and $\tilde{u}_{m,\min} \ge 0 \land \tilde{u}_m(j) > 0$.
     - **`SC_C1` (Exact Arbitrary-Ratio FIR Echo-Impulse Dominance)**:
       Uses exact identity $m\,v_m(t) \equiv f\,v_f(t) + (m - f)\,v_{m-f}(t - f)$ with $\tilde{u}_{\text{echo}}(t) = \sqrt{m - f}\,v_{m-f}(t - f)$:
       $$\sum_{k=0}^{W_e - 1} \max\bigl(0,\, \tilde{u}_{\text{echo}}(j - k)\bigr) \ge \sqrt{\frac{m}{f}} \sum_{k=0}^{W_e - 1} \bigl|\min\bigl(0,\, \tilde{u}_f(j - k)\bigr)\bigr|$$
     - **`SC_C2` (Dimensionally Balanced Downside Semi-Variance Decoupling)**:
       Algebraically identical to Gemini `gamma^4 = 16` at `(10, 20)` (`16 * 10 / 400 = 0.40`), now $O(1)$ vs $O(1)$ across all scales:
       $$\operatorname{Var}_{W_{\text{var}}}(\tilde{u}_f) \ge 0.40 \cdot \frac{1}{W_{\text{var}}}\sum_{k=0}^{W_{\text{var}}-1} \min\bigl(0,\, \tilde{a}_m(j - k)\bigr)^2 \;\land\; \sum_{k=1}^{W_{\text{waist}}} \mathbb{I}\bigl(v_f(j-k) < v_m(j-k)\bigr) \ge 2$$
     - **`SC_C3` (Parallelism-Preserving Scissor-Axis Synchronous Inflection)**:
       Scales both velocities equally by $\sqrt{f/10}$ so parallel lines satisfy $\Psi = 0$ while noise amplitude stays constant:
       $$\Psi_t = \arctan\Bigl(\sqrt{\tfrac{f}{10}}v_f(t)\Bigr) - \arctan\Bigl(\sqrt{\tfrac{f}{10}}v_m(t)\Bigr), \qquad \Theta_t = \frac{1}{2}\left[\arctan\Bigl(\sqrt{\tfrac{f}{10}}v_f(t)\Bigr) + \arctan\Bigl(\sqrt{\tfrac{f}{10}}v_m(t)\Bigr)\right]$$
       $$\max_{W_{\text{var}}} \Psi > 0.15 \cdot \frac{2(m - f)}{m} \;\land\; \min_{k \in [1, W_{\text{waist}}]} \Psi_{j-k} \le 0 \;\land\; \Delta\Psi_j > 0 \;\land\; \Delta\Theta_j > 0$$
     - **`Micro_Raw` vs `Micro_GoodK`**:
       * `micro_raw_ok`: $\sigma(C_j - O_j) > 0 \land \sigma(C_j - \text{SMA}_f(j)) > 0 \land \sigma(C_j - \text{SMA}_{n_v}(j)) > 0 \land \tilde{u}_3(j) > 0 \land \tilde{a}_f(j) > 0 \land \tilde{u}_f(j) > -0.32$
       * `micro_goodk_ok`: `micro_raw_ok` $\land$ $\text{body\_atr}_j \ge 0.25 \land \text{fwd\_wick\_ratio}_j \le 0.30 \land |O_j - C_{j-1}| / A_j < 1.50$
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.diagnostics.auto_xray_abcd_v1 import (
    BUCKET_ORDER,
    is_excluded_precious_symbol,
)

VERSION = "1.0.0-scurve-mask-xray"

FAST_MASKS: Tuple[str, ...] = ("F1_DeepArc", "F2_StdArc", "F3_FlatFlag")
MID_MASKS: Tuple[str, ...] = ("M2_AccelArch", "M1_RigidLine", "M3_DecelDip")
CELL_3X3_ORDER: Tuple[str, ...] = tuple(f"{fm}_x_{mm}" for fm in FAST_MASKS for mm in MID_MASKS)

DEFAULT_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35))


def _sma_causal(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    p = int(period)
    if p <= 0 or n < p:
        return out
    if p == 1:
        out[:] = arr
        return out
    win = sliding_window_view(arr, p)
    ref = win[:, :1]
    out[p - 1 :] = ref[:, 0] + np.mean(win - ref, axis=1)
    return out


def _atr14_causal(h_rel: np.ndarray, l_rel: np.ndarray, c_rel: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(c_rel)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    tr = np.zeros(n, dtype=np.float64)
    tr[0] = max(float(h_rel[0] - l_rel[0]), 0.0)
    if n > 1:
        hl = np.maximum(h_rel[1:] - l_rel[1:], 0.0)
        hc = np.abs(h_rel[1:] - c_rel[:-1])
        lc = np.abs(l_rel[1:] - c_rel[:-1])
        tr[1:] = np.maximum(hl, np.maximum(hc, lc))

    atr = np.empty(n, dtype=np.float64)
    csum = np.cumsum(tr, dtype=np.float64)
    for i in range(n):
        if i < period:
            val = csum[i] / float(i + 1)
        else:
            val = (csum[i] - csum[i - period]) / float(period)
        atr[i] = max(float(val), 1e-9)
    return atr


def _rolling_max_1d(arr: np.ndarray, win: int, min_periods: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    w = max(1, int(win))
    mp = max(1, min(int(min_periods), w))
    for i in range(n):
        lo = max(0, i - w + 1)
        seg = arr[lo : i + 1]
        valid = seg[np.isfinite(seg)]
        if len(valid) >= mp:
            out[i] = float(np.max(valid))
    return out


def _rolling_min_1d(arr: np.ndarray, win: int, min_periods: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    w = max(1, int(win))
    mp = max(1, min(int(min_periods), w))
    for i in range(n):
        lo = max(0, i - w + 1)
        seg = arr[lo : i + 1]
        valid = seg[np.isfinite(seg)]
        if len(valid) >= mp:
            out[i] = float(np.min(valid))
    return out


def _rolling_sum_1d(arr: np.ndarray, win: int, min_periods: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    w = max(1, int(win))
    mp = max(1, min(int(min_periods), w))
    for i in range(n):
        lo = max(0, i - w + 1)
        seg = arr[lo : i + 1]
        valid = seg[np.isfinite(seg)]
        if len(valid) >= mp:
            out[i] = float(np.sum(valid))
    return out


def _rolling_mean_1d(arr: np.ndarray, win: int, min_periods: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    w = max(1, int(win))
    mp = max(1, min(int(min_periods), w))
    for i in range(n):
        lo = max(0, i - w + 1)
        seg = arr[lo : i + 1]
        valid = seg[np.isfinite(seg)]
        if len(valid) >= mp:
            out[i] = float(np.mean(valid))
    return out


def _rolling_var_1d(arr: np.ndarray, win: int, min_periods: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    w = max(1, int(win))
    mp = max(2, min(int(min_periods), w))
    for i in range(n):
        lo = max(0, i - w + 1)
        seg = arr[lo : i + 1]
        valid = seg[np.isfinite(seg)]
        if len(valid) >= mp:
            mu = float(np.mean(valid))
            out[i] = float(np.mean((valid - mu) ** 2))
    return out


def corridor_scale_factor(f: int, m: int) -> float:
    """Exact Brownian / normalized-drift corridor scale factor (`1.000` at `(10, 20)`)."""
    if f <= 0 or m <= f:
        raise ValueError(f"Expected 0 < f < m, got ({f}, {m})")
    return (float(m - f) / 10.0) * math.sqrt(20.0 / float(m))


def precompute_scurve_mask_xray_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    pairs: Sequence[Tuple[int, int]] = DEFAULT_PAIRS,
) -> Dict[str, Any]:
    """Precompute strictly causal `p0`-shifted arrays for `3x3` masks and `SC_C1/C2/C3` across `(f, m)` pairs."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {"n": 0, "pairs": {}}

    p0 = float(c[0])
    o_rel = o - p0
    h_rel = h - p0
    l_rel = l - p0
    c_rel = c - p0
    atr = _atr14_causal(h_rel, l_rel, c_rel, period=14)

    needed_periods = {3}
    for f_p, m_p in pairs:
        if f_p < 3 or m_p <= f_p:
            raise ValueError(f"Invalid pair ({f_p}, {m_p}); require 3 <= f < m")
        needed_periods.add(int(f_p))
        needed_periods.add(int(m_p))
        needed_periods.add(max(3, int(f_p) // 2))
        needed_periods.add(int(m_p - f_p))

    ma_map: Dict[int, np.ndarray] = {}
    vel_raw_map: Dict[int, np.ndarray] = {}
    acc_raw_map: Dict[int, np.ndarray] = {}
    for p in sorted(needed_periods):
        ma_p = _sma_causal(c_rel, p)
        v_p = np.full(n, np.nan, dtype=np.float64)
        a_p = np.full(n, np.nan, dtype=np.float64)
        if n > 1:
            v_p[1:] = (ma_p[1:] - ma_p[:-1]) / atr[1:]
        if n > 2:
            dv = np.full(n, np.nan, dtype=np.float64)
            dv[1:] = ma_p[1:] - ma_p[:-1]
            a_p[2:] = (dv[2:] - dv[1:-1]) / atr[2:]
        ma_map[p] = ma_p
        vel_raw_map[p] = v_p
        acc_raw_map[p] = a_p

    # Precompute 1-bar opening gap ratio |O_j - C_{j-1}| / ATR_j
    gap_1b_atr = np.zeros(n, dtype=np.float64)
    if n > 1:
        gap_1b_atr[1:] = np.abs(o_rel[1:] - c_rel[:-1]) / atr[1:]

    pair_data: Dict[Tuple[int, int], Dict[int, Dict[str, np.ndarray]]] = {}
    for f_p, m_p in pairs:
        f_i, m_i = int(f_p), int(m_p)
        d_i = m_i - f_i
        n_v = max(3, f_i // 2)
        w_waist = max(3, int(round(0.60 * float(f_i))))
        w_var = max(6, int(round(1.20 * float(f_i))))
        w_wave = max(8, int(round(1.60 * float(f_i))))
        w_echo = max(3, int(round(0.50 * float(f_i))))
        tau_c = corridor_scale_factor(f_i, m_i)
        sqrt_f = math.sqrt(float(f_i))
        sqrt_m = math.sqrt(float(m_i))
        sqrt_d = math.sqrt(float(d_i))
        sqrt_f10 = math.sqrt(float(f_i) / 10.0)
        psi_pk_thr = 0.15 * (2.0 * float(m_i - f_i) / float(m_i))
        echo_ratio_thr = math.sqrt(float(m_i) / float(f_i))

        ma_f = ma_map[f_i]
        ma_m = ma_map[m_i]
        ma_v = ma_map[n_v]
        v3_raw = vel_raw_map[3]
        vf_raw = vel_raw_map[f_i]
        vm_raw = vel_raw_map[m_i]
        vd_raw = vel_raw_map[d_i]
        af_raw = acc_raw_map[f_i]
        am_raw = acc_raw_map[m_i]

        by_side: Dict[int, Dict[str, np.ndarray]] = {}
        for sd in (1, -1):
            sgn = float(sd)
            u3 = sgn * math.sqrt(3.0) * v3_raw
            uf = sgn * sqrt_f * vf_raw
            um = sgn * sqrt_m * vm_raw
            af_t = sgn * float(f_i) * af_raw
            am_t = sgn * float(m_i) * am_raw
            g_corr = sgn * (ma_f - ma_m) / (atr * tau_c)

            # Lagged exact echo velocity: SMA_{m-f}(t - f)
            u_echo = np.full(n, np.nan, dtype=np.float64)
            if n > f_i:
                u_echo[f_i:] = sgn * sqrt_d * vd_raw[:-f_i]

            g_max = _rolling_max_1d(g_corr, f_i, max(3, f_i // 2))
            uf_max = _rolling_max_1d(uf, w_wave, max(4, f_i // 2))
            uf_min = _rolling_min_1d(uf, w_waist, 2)
            um_min = _rolling_min_1d(um, w_waist, 2)

            corridor_env = (
                np.isfinite(g_max)
                & np.isfinite(g_corr)
                & (g_max >= 0.90)
                & (g_corr < g_max)
                & (g_corr > -0.25)
            )
            waist_unload = (
                np.isfinite(uf_min)
                & np.isfinite(uf_max)
                & (uf_max > 1e-6)
                & (uf_min <= 0.15 * uf_max)
                & (uf_min >= -0.50 * uf_max)
            )
            rail_non_neg = np.isfinite(um_min) & np.isfinite(um) & (um_min >= 0.0) & (um > 0.0)
            env_ok = corridor_env & waist_unload & rail_non_neg

            # SC_C1: Exact arbitrary-ratio FIR echo impulse dominance
            echo_pos = np.where(np.isfinite(u_echo), np.maximum(0.0, u_echo), np.nan)
            drag_neg = np.where(np.isfinite(uf), np.abs(np.minimum(0.0, uf)), np.nan)
            echo_imp = _rolling_sum_1d(echo_pos, w_echo, max(2, w_echo // 2))
            pull_drag = _rolling_sum_1d(drag_neg, w_echo, max(2, w_echo // 2))
            c1_ratio_ok = np.isfinite(echo_imp) & np.isfinite(pull_drag) & (echo_imp >= echo_ratio_thr * pull_drag)
            sc_c1 = env_ok & c1_ratio_ok

            # SC_C2: Dimensionally balanced downside semi-variance decoupling
            fast_var = _rolling_var_1d(uf, w_var, max(4, f_i // 2))
            am_down_sq = np.where(np.isfinite(am_t), np.minimum(0.0, am_t) ** 2, np.nan)
            mid_down_semi = _rolling_mean_1d(am_down_sq, w_var, max(4, f_i // 2))
            vf_lt_vm = np.where(
                np.isfinite(vf_raw) & np.isfinite(vm_raw),
                ((sgn * vf_raw) < (sgn * vm_raw)).astype(np.float64),
                np.nan,
            )
            vf_lt_vm_prev = np.full(n, np.nan, dtype=np.float64)
            if n > 1:
                vf_lt_vm_prev[1:] = vf_lt_vm[:-1]
            pinch_cnt = _rolling_sum_1d(vf_lt_vm_prev, w_waist, 2)
            c2_semivar_ok = (
                np.isfinite(fast_var)
                & np.isfinite(mid_down_semi)
                & np.isfinite(pinch_cnt)
                & (fast_var >= 0.40 * np.maximum(mid_down_semi, 1e-8))
                & (pinch_cnt >= 2.0)
            )
            sc_c2 = env_ok & c2_semivar_ok

            # SC_C3: Parallelism-preserving scissor-axis synchronous inflection
            th_f = np.arctan(sgn * sqrt_f10 * vf_raw)
            th_m = np.arctan(sgn * sqrt_f10 * vm_raw)
            psi = th_f - th_m
            axis = 0.5 * (th_f + th_m)
            d_psi = np.full(n, np.nan, dtype=np.float64)
            d_axis = np.full(n, np.nan, dtype=np.float64)
            psi_prev = np.full(n, np.nan, dtype=np.float64)
            if n > 1:
                d_psi[1:] = psi[1:] - psi[:-1]
                d_axis[1:] = axis[1:] - axis[:-1]
                psi_prev[1:] = psi[:-1]
            psi_max = _rolling_max_1d(psi, w_var, max(4, f_i // 2))
            psi_min_prev = _rolling_min_1d(psi_prev, w_waist, 2)
            c3_inflect_ok = (
                np.isfinite(psi_max)
                & np.isfinite(psi_min_prev)
                & np.isfinite(d_psi)
                & np.isfinite(d_axis)
                & (psi_max > psi_pk_thr)
                & (psi_min_prev <= 0.0)
                & (d_psi > 0.0)
                & (d_axis > 0.0)
            )
            sc_c3 = corridor_env & rail_non_neg & c3_inflect_ok

            # Micro ignition: Raw vs Local Strict GoodK
            body = sgn * (c_rel - o_rel)
            body_atr = body / atr
            rng = np.maximum(h_rel - l_rel, 0.0)
            if sd == 1:
                fwd_wick = h_rel - np.maximum(o_rel, c_rel)
            else:
                fwd_wick = np.minimum(o_rel, c_rel) - l_rel
            fwd_wick_ratio = np.where(rng > 1e-12, fwd_wick / np.maximum(rng, 1e-12), 0.0)

            micro_raw = (
                (body > 0.0)
                & np.isfinite(ma_f)
                & np.isfinite(ma_v)
                & (sgn * (c_rel - ma_f) > 0.0)
                & (sgn * (c_rel - ma_v) > 0.0)
                & np.isfinite(u3)
                & (u3 > 0.0)
                & np.isfinite(af_t)
                & (af_t > 0.0)
                & np.isfinite(uf)
                & (uf > -0.32)
            )
            micro_goodk = (
                micro_raw
                & (body_atr >= 0.25)
                & (fwd_wick_ratio <= 0.30)
                & (gap_1b_atr < 1.50)
            )

            # Midline early-vs-late velocity ratio for M1/M2/M3 classification
            um_pos = np.where(np.isfinite(um), np.maximum(0.0, um), np.nan)
            um_pos_lag = np.full(n, np.nan, dtype=np.float64)
            if n > w_waist:
                um_pos_lag[w_waist:] = um_pos[:-w_waist]
            um_early = _rolling_mean_1d(um_pos_lag, w_waist, 2)
            um_late = _rolling_mean_1d(um, w_waist, 2)

            by_side[sd] = {
                "uf": uf,
                "um": um,
                "uf_min": uf_min,
                "uf_max": uf_max,
                "um_min": um_min,
                "um_early": um_early,
                "um_late": um_late,
                "g_corr": g_corr,
                "g_max": g_max,
                "env_ok": env_ok,
                "c1_ratio_ok": c1_ratio_ok,
                "c2_semivar_ok": c2_semivar_ok,
                "c3_inflect_ok": c3_inflect_ok,
                "sc_c1": sc_c1,
                "sc_c2": sc_c2,
                "sc_c3": sc_c3,
                "sc_tri": sc_c1 & sc_c2 & sc_c3,
                "micro_raw": micro_raw,
                "micro_goodk": micro_goodk,
                "body_atr": body_atr,
                "fwd_wick_ratio": fwd_wick_ratio,
                "gap_1b_atr": gap_1b_atr,
            }
        pair_data[(f_i, m_i)] = by_side

    return {
        "n": n,
        "atr": atr,
        "pairs": pair_data,
    }


def tag_bar_scurve_mask_and_coupled(
    mctx: Dict[str, Any],
    j: int,
    side: int,
    *,
    scale_f: int = 10,
    scale_m: int = 20,
    lookback_relax: int = 2,
) -> Dict[str, Any]:
    """Read-only `3x3` mask and `SC_C1/C2/C3` tagger at bar `j` (with causal `[j-lookback_relax .. j]` window tag)."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    pair_key = (int(scale_f), int(scale_m))
    n = int(mctx.get("n", 0))
    if n == 0 or not (0 <= j < n) or pair_key not in mctx["pairs"]:
        return {
            "pair": f"{scale_f}_{scale_m}",
            "f_mask": "UNAVAILABLE",
            "m_mask": "UNAVAILABLE",
            "cell_3x3": "UNAVAILABLE",
            "is_golden_4cell": False,
            "is_m3_neg_spoon": False,
            "env_ok_j": False,
            "sc_c1_j": False,
            "sc_c2_j": False,
            "sc_c3_j": False,
            "sc_tri_j": False,
            "sc_tri_win": False,
            "micro_raw_j": False,
            "micro_goodk_j": False,
            "sc_tri_goodk_j": False,
            "sc_tri_goodk_win": False,
        }

    d = mctx["pairs"][pair_key][int(side)]
    uf_min_j = float(d["uf_min"][j]) if np.isfinite(d["uf_min"][j]) else 0.0
    um_min_j = float(d["um_min"][j]) if np.isfinite(d["um_min"][j]) else 0.0
    um_e = float(d["um_early"][j]) if np.isfinite(d["um_early"][j]) else 0.0
    um_l = float(d["um_late"][j]) if np.isfinite(d["um_late"][j]) else 0.0

    if uf_min_j <= -0.25:
        f_mask = "F1_DeepArc"
    elif uf_min_j < 0.0:
        f_mask = "F2_StdArc"
    else:
        f_mask = "F3_FlatFlag"

    r_m = um_l / max(um_e, 1e-6) if um_e > 1e-6 else (1.0 if um_l > 0.0 else 0.0)
    if um_min_j < 0.0 or r_m < 0.90:
        m_mask = "M3_DecelDip"
    elif r_m > 1.15:
        m_mask = "M2_AccelArch"
    else:
        m_mask = "M1_RigidLine"

    cell = f"{f_mask}_x_{m_mask}"
    is_gold4 = (f_mask in ("F1_DeepArc", "F2_StdArc")) and (m_mask in ("M2_AccelArch", "M1_RigidLine"))
    is_neg_spoon = bool(um_min_j < 0.0)

    lo_w = max(0, int(j) - max(0, int(lookback_relax)))
    tri_arr = d["sc_tri"]
    gk_arr = d["micro_goodk"]
    tri_win = bool(np.any(tri_arr[lo_w : j + 1]))
    tri_gk_j = bool(tri_arr[j] and gk_arr[j])
    tri_gk_win = bool(np.any((tri_arr & gk_arr)[lo_w : j + 1]))

    return {
        "pair": f"{scale_f}_{scale_m}",
        "f_mask": f_mask,
        "m_mask": m_mask,
        "cell_3x3": cell,
        "is_golden_4cell": bool(is_gold4),
        "is_m3_neg_spoon": is_neg_spoon,
        "uf_min_waist": round(uf_min_j, 4),
        "um_min_waist": round(um_min_j, 4),
        "um_retain_ratio": round(float(r_m), 4),
        "env_ok_j": bool(d["env_ok"][j]),
        "c1_ratio_ok_j": bool(d["c1_ratio_ok"][j]),
        "c2_semivar_ok_j": bool(d["c2_semivar_ok"][j]),
        "c3_inflect_ok_j": bool(d["c3_inflect_ok"][j]),
        "sc_c1_j": bool(d["sc_c1"][j]),
        "sc_c2_j": bool(d["sc_c2"][j]),
        "sc_c3_j": bool(d["sc_c3"][j]),
        "sc_tri_j": bool(tri_arr[j]),
        "sc_tri_win": tri_win,
        "micro_raw_j": bool(d["micro_raw"][j]),
        "micro_goodk_j": bool(gk_arr[j]),
        "sc_tri_goodk_j": tri_gk_j,
        "sc_tri_goodk_win": tri_gk_win,
    }


def scan_scale_covariant_coupled_signals(
    mctx: Dict[str, Any],
    scale_f: int,
    scale_m: int,
    side: int,
    *,
    mode: str = "sc_tri",
    micro_mode: str = "raw",
    cooldown: Optional[int] = None,
    min_j: int = 0,
) -> List[int]:
    """Scan causal trigger bar indices for `mode` in `{'sc_c1', 'sc_c2', 'sc_c3', 'sc_tri'}` with cooldown dedup."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    if mode not in ("sc_c1", "sc_c2", "sc_c3", "sc_tri"):
        raise ValueError(f"Unsupported mode={mode!r}")
    if micro_mode not in ("none", "raw", "goodk"):
        raise ValueError(f"Unsupported micro_mode={micro_mode!r}")

    pair_key = (int(scale_f), int(scale_m))
    n = int(mctx.get("n", 0))
    if n == 0 or pair_key not in mctx["pairs"]:
        return []

    d = mctx["pairs"][pair_key][int(side)]
    mask = d[mode].copy()
    if micro_mode == "raw":
        mask &= d["micro_raw"]
    elif micro_mode == "goodk":
        mask &= d["micro_goodk"]

    cd = max(2, int(round(0.80 * float(scale_f)))) if cooldown is None else max(1, int(cooldown))
    raw_idxs = np.flatnonzero(mask)
    kept: List[int] = []
    last_i = -10**9
    for idx in raw_idxs:
        iv = int(idx)
        if iv < int(min_j):
            continue
        if iv - last_i >= cd:
            kept.append(iv)
            last_i = iv
    return kept


def build_mask_3x3_crosstab_report(
    classified_trades: Iterable[Dict[str, Any]],
    *,
    tag_field: str = "mask_xray_tags",
) -> Dict[str, Any]:
    """Build exact-closure `0.00R` cross-tabs by `F_mask`, `M_mask`, `cell_3x3`, and `SC_C1/C2/C3/GoodK` subsets."""
    clean = [dict(r) for r in classified_trades if not is_excluded_precious_symbol(str(r.get("sym", "")))]
    tot_n = len(clean)
    tot_w_r = sum(float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for r in clean)

    def _agg_subset(sub: List[Dict[str, Any]]) -> Dict[str, Any]:
        ns = len(sub)
        if ns == 0:
            return {
                "n": 0,
                "sum_2t_r": 0.0,
                "avg_2t_r": 0.0,
                "wr_pct": 0.0,
                "h1_2t_r": 0.0,
                "h2_2t_r": 0.0,
                "bucket_a_pct": 0.0,
                "bucket_d_n": 0,
                "bucket_d_sum_r": 0.0,
                "buckets_n": {b: 0 for b in BUCKET_ORDER},
            }
        w_rs = [float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for r in sub]
        raw_rs = [float(r["net_2t_r"]) for r in sub]
        wins = sum(1 for x in raw_rs if x > 0.0)
        h1 = sum(w for r, w in zip(sub, w_rs) if str(r.get("year_bucket", "")) == "H1_2025")
        h2 = sum(w for r, w in zip(sub, w_rs) if str(r.get("year_bucket", "")) == "H2_2026")
        b_cnt = {b: 0 for b in BUCKET_ORDER}
        d_sum = 0.0
        for r, w in zip(sub, w_rs):
            bk = str(r.get("bucket") or r.get("abcd_bucket") or "Bucket_N_Normal")
            if bk in b_cnt:
                b_cnt[bk] += 1
            if bk == "Bucket_D_FatTail":
                d_sum += w
        s_w = sum(w_rs)
        return {
            "n": ns,
            "sum_2t_r": round(s_w, 4),
            "avg_2t_r": round(s_w / float(ns), 4),
            "wr_pct": round(100.0 * float(wins) / float(ns), 2),
            "h1_2t_r": round(h1, 4),
            "h2_2t_r": round(h2, 4),
            "bucket_a_pct": round(100.0 * float(b_cnt["Bucket_A_InstantStop"]) / float(ns), 2),
            "bucket_d_n": int(b_cnt["Bucket_D_FatTail"]),
            "bucket_d_sum_r": round(d_sum, 4),
            "buckets_n": b_cnt,
        }

    def _group_by_key(kname: str) -> Dict[str, Any]:
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for r in clean:
            tg = r.get(tag_field) or {}
            kv = str(tg.get(kname, "UNAVAILABLE"))
            groups.setdefault(kv, []).append(r)
        out = {kv: _agg_subset(sub) for kv, sub in sorted(groups.items())}
        sum_check = sum(float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for sub in groups.values() for r in sub)
        assert sum(len(sub) for sub in groups.values()) == tot_n
        assert abs(sum_check - tot_w_r) <= 1e-9
        return out

    # Non-mutually-exclusive operator filter diagnostics (each paired with its complement!)
    filter_defs = {
        "Golden_4Cell_(F1F2_x_M1M2)": lambda tg: bool(tg.get("is_golden_4cell", False)),
        "M3_NegSpoon_(um_min<0)": lambda tg: bool(tg.get("is_m3_neg_spoon", False)),
        "C1_EchoRatio_OK_j": lambda tg: bool(tg.get("c1_ratio_ok_j", False)),
        "C2_DownSemiVar_OK_j": lambda tg: bool(tg.get("c2_semivar_ok_j", False)),
        "C3_ScissorInflect_OK_j": lambda tg: bool(tg.get("c3_inflect_ok_j", False)),
        "SC_Tri_j": lambda tg: bool(tg.get("sc_tri_j", False)),
        "SC_Tri_Win3b": lambda tg: bool(tg.get("sc_tri_win", False)),
        "Micro_GoodK_j": lambda tg: bool(tg.get("micro_goodk_j", False)),
        "SC_Tri_And_GoodK_j": lambda tg: bool(tg.get("sc_tri_goodk_j", False)),
        "SC_Tri_And_GoodK_Win3b": lambda tg: bool(tg.get("sc_tri_goodk_win", False)),
    }
    base_d_sum = sum(
        float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))
        for r in clean
        if str(r.get("bucket") or r.get("abcd_bucket") or "") == "Bucket_D_FatTail"
    )
    operator_splits: Dict[str, Any] = {}
    for fname, pred in filter_defs.items():
        yes_sub = [r for r in clean if pred(r.get(tag_field) or {})]
        no_sub = [r for r in clean if not pred(r.get(tag_field) or {})]
        agg_yes = _agg_subset(yes_sub)
        agg_no = _agg_subset(no_sub)
        d_ret_pct = (
            100.0 * float(agg_yes["bucket_d_sum_r"]) / max(base_d_sum, 1e-9)
            if base_d_sum > 1e-9
            else 100.0
        )
        operator_splits[fname] = {
            "pass": agg_yes,
            "fail": agg_no,
            "bucket_d_r_retention_pct": round(d_ret_pct, 2),
        }

    return {
        "n_trades": tot_n,
        "total_weighted_2t_r": round(tot_w_r, 4),
        "by_f_mask": _group_by_key("f_mask"),
        "by_m_mask": _group_by_key("m_mask"),
        "by_cell_3x3": _group_by_key("cell_3x3"),
        "operator_splits": operator_splits,
    }


__all__ = [
    "VERSION",
    "FAST_MASKS",
    "MID_MASKS",
    "CELL_3X3_ORDER",
    "DEFAULT_PAIRS",
    "corridor_scale_factor",
    "precompute_scurve_mask_xray_context",
    "tag_bar_scurve_mask_and_coupled",
    "scan_scale_covariant_coupled_signals",
    "build_mask_3x3_crosstab_report",
]
