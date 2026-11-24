#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 191 · Consolidated Standalone Dual-Track S-Curve Engine (`scurve_dual_track_engine.py`)
=============================================================================================
Zero cross-run imports (pure Python stdlib + numpy only). Excludes V4.7 legacy and
eliminated Run 190 primitives (`P1/P2/P4-5m`).

Contains two strictly independent causal tracks on `10/20/35` and `5/10/20`:
  - Track 1 (`Track1_SteadyAccel_B4`): Run 183 `B4_Main_SteadyAccel_FM` core, plus
    single-variable optional filter `check_ap1_5rules_on_b4` (Run 187 AP1 Laws 1..5).
  - Track 2 (`Track2_FMS_Carrier_b5`): Run 185b `b5_all12_fms_carrier` dynamic 3-MA
    relay + slow-line carrier (`f <= 10`).

Strictly causal (Decision_Bar <= j), affine-mirror exact (`P' = K - P`), and ascending
first-hit per wave (`(t0, side)`) with zero lookahead rewrite.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

SCALES: Dict[str, Tuple[int, int, int]] = {
    "10_20_35": (10, 20, 35),
    "5_10_20": (5, 10, 20),
}
DEFAULT_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)

# Foundational steady-MA / 4-beat base configs (R179 / R180 / R182 / R184)
_TIER_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "min_s1_unit": 5.0,
        "max_s1_unit": 12.0,
        "min_s2_unit": 4.0,
        "max_s2_unit": 10.0,
        "min_tot_unit": 10.0,
        "max_tot_unit": 19.0,
        "min_steady_unit": 11.0,
        "max_steady_unit": 22.0,
        "min_keep_ratio": 0.58,
        "allow_smooth_decel": 0.0,
        "min_vm_s1": -0.025,
        "min_vm_s2": -0.002,
        "min_vm_j": 0.12,
        "min_vm_ratio_j_vs_s1": 0.80,
        "min_vf_s1_max": 0.24,
        "min_vf_s1_mean": 0.18,
        "min_vf_s1_mid": 0.12,
        "max_vf_s2_min": -0.012,
        "min_vel_ratio": -0.50,
        "max_vel_ratio": -0.025,
        "min_vf_j": 0.008,
        "max_pk_g": 2.60,
        "min_dg_s1": -0.055,
        "max_dg_s2_pre": 0.025,
        "min_retrace": 0.31,
        "min_g_s2": -0.20,
        "max_g_now_ratio": 0.88,
        "max_role_drop_ratio": 0.60,
    },
    "all12": {
        "min_s1_unit": 4.0,
        "max_s1_unit": 12.0,
        "min_s2_unit": 3.0,
        "max_s2_unit": 10.0,
        "min_tot_unit": 8.0,
        "max_tot_unit": 21.0,
        "min_steady_unit": 9.0,
        "max_steady_unit": 22.0,
        "min_keep_ratio": 0.575,
        "allow_smooth_decel": 1.0,
        "min_vm_s1": -0.04,
        "min_vm_s2": -0.005,
        "min_vm_j": 0.10,
        "min_vm_ratio_j_vs_s1": 0.0,
        "min_vf_s1_max": 0.24,
        "min_vf_s1_mean": 0.14,
        "min_vf_s1_mid": 0.0,
        "max_vf_s2_min": 99.0,
        "min_vel_ratio": -0.50,
        "max_vel_ratio": 0.08,
        "min_vf_j": -0.02,
        "max_pk_g": 2.80,
        "min_dg_s1": -0.08,
        "max_dg_s2_pre": 0.025,
        "min_retrace": 0.21,
        "min_g_s2": -0.25,
        "max_g_now_ratio": 0.90,
        "max_role_drop_ratio": 0.65,
    },
}

_SMOOTH_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "max_crown": 0.80,
        "min_vr": -0.50,
        "max_vr": -0.025,
        "min_rel_s1": 1.70,
        "min_rel_max": 2.15,
        "min_o_eq": 1.75,
        "max_kappa": 0.625,
        "max_role_drop_ratio": 0.60,
    },
    "all12": {
        "max_crown": 0.81,
        "min_vr": -0.55,
        "max_vr": 0.095,
        "min_rel_s1": 1.60,
        "min_rel_max": 2.05,
        "min_o_eq": 1.58,
        "max_kappa": 0.78,
        "max_role_drop_ratio": 0.65,
    },
}

# Track 1 SteadyAccel config (R183)
_T1_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "min_s1_unit": 5.0,
        "max_s1_unit": 12.0,
        "min_s2_unit": 4.0,
        "max_s2_unit": 10.0,
        "min_tot_unit": 10.0,
        "max_tot_unit": 19.0,
        "min_pk_g_atr_noise": 0.45,
        "min_dg_s1_rel": -0.05,
        "max_dg_s2_pre_rel": 0.020,
        "min_retrace": 0.28,
        "min_pocket_ratio": -0.18,
        "max_g_now_ratio": 0.88,
        "max_crown": 0.80,
        "min_vr": -0.50,
        "max_vr": -0.012,
        "min_o_eq": 1.62,
        "max_kappa": 0.78,
        "max_role_drop_ratio": 0.60,
    },
    "all12": {
        "min_s1_unit": 4.0,
        "max_s1_unit": 12.0,
        "min_s2_unit": 3.0,
        "max_s2_unit": 10.0,
        "min_tot_unit": 8.0,
        "max_tot_unit": 21.0,
        "min_pk_g_atr_noise": 0.45,
        "min_dg_s1_rel": -0.08,
        "max_dg_s2_pre_rel": 0.025,
        "min_retrace": 0.08,
        "min_pocket_ratio": -0.25,
        "max_g_now_ratio": 0.92,
        "max_crown": 0.81,
        "min_vr": -0.55,
        "max_vr": 0.095,
        "min_o_eq": 1.55,
        "max_kappa": 0.78,
        "max_role_drop_ratio": 0.65,
    },
}

# Track 2 FMS Carrier configs (R182 / R184 / R185b)
_BEAT_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "max_vm_pre": 0.14,
        "early_vm_thresh": 0.15,
        "min_s2_vs_early": 1.35,
        "min_eta_vm_tri": 0.35,
        "min_s2_vs_s1_tri": 1.35,
        "min_end_ratio": 0.80,
    },
    "all12": {
        "max_vm_pre": 0.18,
        "early_vm_thresh": 0.16,
        "min_s2_vs_early": 1.25,
        "min_crown_early": 0.65,
        "min_eta_vm_tri": 0.25,
        "min_end_ratio": 0.72,
    },
}

_CARRIER_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "max_gms_t0": 0.45,
        "min_gms_j": 0.18,
        "min_dg_ms_s2": 0.10,
        "min_vs_s2": -0.005,
        "min_vs_end": 0.035,
    },
    "all12": {
        "max_gms_t0": 0.65,
        "min_gms_j": 0.18,
        "min_dg_ms_s2": 0.08,
        "min_vs_s2": -0.005,
        "min_vs_end": 0.035,
    },
}

_T2_QUALITY_CFG: Dict[str, Any] = {
    "premature_min_retr": 0.30,
    "premature_min_vf_atr": 0.05,
    "f20_max_vr_all12": -0.015,
    "mono_climb_max_bars_unit": 3,
    "mono_climb_max_vf_ratio": 0.35,
}
_GOLD6_UNCONDITIONAL_S2_VS_EARLY_MIN = 1.15


# =====================================================================
# 1. Causal Precomputation & Exact Floating-Point Primitives
# =====================================================================


def _exact_ma_diff(closes: np.ndarray, period: int, side: int, k: int) -> float:
    return float(side) * (float(closes[k]) - float(closes[k - period])) / float(period)


def _exact_ma_mean(closes: np.ndarray, period: int, k: int) -> float:
    win = closes[k - period + 1 : k + 1]
    p0 = float(win[0])
    return p0 + float(np.mean(win - p0))


def _exact_ma_diff_h(closes: np.ndarray, period: int, side: int, k: int, h: int = 1) -> float:
    if k - period - h + 1 < 0:
        return 0.0
    if h <= 1:
        return _exact_ma_diff(closes, period, side, k)
    diff_sum = float(np.sum(closes[k - h + 1 : k + 1] - closes[k - period - h + 1 : k - period + 1]))
    return float(side) * diff_sum / (float(period) * float(h))


def _exact_gap_atr(closes: np.ndarray, pa: int, pb: int, side: int, k: int, atr_k: float) -> float:
    if k < pb - 1 or atr_k <= 1e-12:
        return float("nan")
    ref = float(closes[k])
    ma_a = float(np.mean(closes[k - pa + 1 : k + 1] - ref))
    ma_b = float(np.mean(closes[k - pb + 1 : k + 1] - ref))
    return float(side) * (ma_a - ma_b) / float(atr_k)


def _vel_at(arr: np.ndarray, atr: np.ndarray, side: int, k: int) -> float:
    return float(side * (arr[k] - arr[k - 1]) / max(atr[k], 1e-9))


def _gap_at(arr_a: np.ndarray, arr_b: np.ndarray, atr: np.ndarray, side: int, k: int) -> float:
    return float(side * (arr_a[k] - arr_b[k]) / max(atr[k], 1e-9))


def _compute_segment_lengths(times: np.ndarray, tf_sec: int) -> np.ndarray:
    n = len(times)
    seg_lens = np.ones(n, dtype=np.int32)
    max_gap = max(10 * 86400, tf_sec * 60)
    for i in range(1, n):
        dt = int(times[i]) - int(times[i - 1])
        seg_lens[i] = 1 if (dt <= 0 or dt > max_gap) else (seg_lens[i - 1] + 1)
    return seg_lens


def _compute_sma_exact(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    n = len(closes)
    out = np.full(n, np.nan, dtype=np.float64)
    if period <= 0 or n < period:
        return out
    win = sliding_window_view(closes, period)
    p0 = win[:, :1]
    out[period - 1 :] = p0[:, 0] + np.mean(win - p0, axis=1)
    out[seg_lens < period] = np.nan
    return out


def _compute_atr14_causal(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, seg_lens: np.ndarray, period: int = 14
) -> np.ndarray:
    n = len(closes)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = max(highs[0] - lows[0], 0.0)
    for i in range(1, n):
        if seg_lens[i] <= 1:
            tr[i] = max(highs[i] - lows[i], 0.0)
        else:
            hl = highs[i] - lows[i]
            hc = abs(highs[i] - closes[i - 1])
            lc = abs(lows[i] - closes[i - 1])
            tr[i] = max(hl, hc, lc)

    atr = np.full(n, np.nan, dtype=np.float64)
    run_sum = 0.0
    for i in range(n):
        sl = int(seg_lens[i])
        if sl == 1:
            run_sum = tr[i]
            atr[i] = max(tr[i], 1e-9)
        elif sl <= period:
            run_sum += tr[i]
            atr[i] = max(run_sum / float(sl), 1e-9)
        else:
            w_sum = float(np.sum(tr[i - period + 1 : i + 1]))
            atr[i] = max(w_sum / float(period), 1e-9)
    return atr


def precompute_engine_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    *,
    shift_p0: bool = True,
    periods: Tuple[int, ...] = DEFAULT_PERIODS,
) -> Dict[str, Any]:
    """Causal, drift-free MA/ATR context (set `shift_p0=True` for exact Run 189 mirror invariance)."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    t = np.asarray(times, dtype=np.int64)
    if shift_p0 and len(c) > 0:
        p0 = float(c[0])
        o, h, l, c = o - p0, h - p0, l - p0, c - p0

    seg_lens = _compute_segment_lengths(t, int(tf_sec))
    smas = {int(p): _compute_sma_exact(c, int(p), seg_lens) for p in periods}
    atr = _compute_atr14_causal(h, l, c, seg_lens, 14)
    return {
        "opens": o,
        "highs": h,
        "lows": l,
        "closes": c,
        "times": t,
        "seg_lens": seg_lens,
        "smas": smas,
        "atr": atr,
        "n": int(len(c)),
    }


def _compute_s1_dent_depths(vf_s1: np.ndarray, v_max: float) -> Tuple[float, float, float]:
    L1 = len(vf_s1)
    s1_mid_dent = 0.0
    s1_body_dent = 0.0
    s1_late_dent = 0.0
    if L1 < 3 or v_max <= 0.0:
        return 0.0, 0.0, 0.0
    late_start = max(0, L1 - 2)
    for a in range(L1 - 2):
        for b in range(max(1, a + 1), L1 - 1):
            drop = float(vf_s1[a] - vf_s1[b])
            if drop <= 0.0:
                continue
            for c_i in range(max(b + 1, 3), L1):
                reb = float(vf_s1[c_i] - vf_s1[b])
                if reb > 0.0:
                    val = min(drop, reb) / v_max
                    if val > s1_mid_dent:
                        s1_mid_dent = val
            if b >= 2:
                for c_i in range(b + 1, L1):
                    reb = float(vf_s1[c_i] - vf_s1[b])
                    if reb > 0.0:
                        val = min(drop, reb) / v_max
                        if val > s1_body_dent:
                            s1_body_dent = val
            for c_i in range(max(b + 1, late_start), L1):
                reb = float(vf_s1[c_i] - vf_s1[b])
                if reb > 0.0:
                    val = min(drop, reb) / v_max
                    if val > s1_late_dent:
                        s1_late_dent = val
    return s1_mid_dent, s1_body_dent, s1_late_dent


def _compute_eta_vf(vf_w: np.ndarray, v_max: float, v_min_s2: float) -> float:
    if len(vf_w) < 2:
        return 1.0
    ideal_tv = (v_max - float(vf_w[0])) + (v_max - v_min_s2) + (float(vf_w[-1]) - v_min_s2)
    actual_tv = float(np.sum(np.abs(np.diff(vf_w))))
    return ideal_tv / max(actual_tv, 1e-12)


# =====================================================================
# 2. Shared Single-MA Steady Block (Used by Track 1 & Track 2)
# =====================================================================


def _eval_single_ma_steady_pure(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 20,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
) -> Dict[str, Any]:
    cfg = _TIER_CFG[tier]
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 20.0
    min_b = max(4, int(round(cfg["min_steady_unit"] * scale)))
    max_b = max(11, int(round(cfg["max_steady_unit"] * scale)))
    win_8 = max(4, int(round(8 * scale)))
    last_n = max(2, int(round(4 * scale)))

    if j < p + 3 or int(seg_lens[j]) < p + 3 or not math.isfinite(ma[max(1, j - win_8)]):
        return {"passed": False, "reason": "warmup"}

    steady_len = 0
    k = j
    while (
        k > 1
        and int(seg_lens[k - 1]) >= p
        and math.isfinite(ma[k - 1])
        and _vel_at(ma, atr, side, k) >= -0.025
    ):
        steady_len += 1
        k -= 1

    v_rec = [_vel_at(ma, atr, side, x) for x in range(max(2, j - win_8 + 1), j + 1)]
    v_last4 = [_vel_at(ma, atr, side, x) for x in range(max(2, j - last_n), j + 1)]
    v_now = _vel_at(ma, atr, side, j)
    if v_now < 0.08 or float(np.mean(v_rec)) < 0.075 or min(v_last4) < -0.005:
        return {"passed": False, "reason": "not_steady_advancing", "steady_len": steady_len, "v_now": round(v_now, 3)}

    t_start = (
        window_t0 + 1
        if window_t0 is not None
        else max(p + 1, j - min(max(steady_len - 1, win_8), max(12, int(round(23 * scale)))))
    )
    v_all = np.array([_vel_at(ma, atr, side, x) for x in range(t_start, j + 1)], dtype=np.float64)

    keep_ratio = 1.0
    if len(v_all) >= 4:
        idx_pk = int(np.argmax(v_all))
        v_max = float(v_all[idx_pk])
        v_min_after = float(np.min(v_all[idx_pk:]))
        drop_after = v_max - v_min_after
        keep_ratio = v_min_after / max(v_max, 1e-6)

        half_len = max(3, len(v_all) // 2)
        if window_tpk is not None and window_tpk >= t_start:
            v_s1 = np.array([_vel_at(ma, atr, side, x) for x in range(t_start, window_tpk + 1)], dtype=np.float64)
        else:
            v_s1 = v_all[:half_len]
        s1_mean = float(np.mean(v_s1)) if len(v_s1) > 0 else float(np.mean(v_all))

        v3_after = np.array(
            [
                float(side * (ma[x] - ma[x - 3]) / (3.0 * max(atr[x], 1e-9)))
                for x in range(max(3, t_start + idx_pk), j + 1)
            ],
            dtype=np.float64,
        )
        min_v3_after = float(np.min(v3_after)) if len(v3_after) > 0 else 0.0

        if keep_ratio < cfg["min_keep_ratio"] and (tier == "gold6" or drop_after >= 0.075):
            idx_min_after = idx_pk + int(np.argmin(v_all[idx_pk:]))
            pre_pk_keep = 1.0
            if idx_pk >= 2:
                run_m = 0.0
                for val in v_all[: idx_pk + 1]:
                    run_m = max(run_m, float(val))
                    if run_m > 0.08:
                        pre_pk_keep = min(pre_pk_keep, float(val) / run_m)
            tail_allow = max(4, int(round(5 * scale)))
            smooth_decel_ok = (
                bool(cfg["allow_smooth_decel"])
                and pre_pk_keep >= 0.73
                and float(np.mean(v_all[: max(idx_pk + 1, half_len)])) >= 0.18
                and v_min_after >= 0.060
                and min_v3_after >= 0.090
                and idx_min_after >= len(v_all) - tail_allow
            )
            if not smooth_decel_ok:
                return {
                    "passed": False,
                    "reason": f"stall_after_peak(keep={keep_ratio:.2f})",
                    "steady_len": int(steady_len),
                    "keep_ratio": round(keep_ratio, 3),
                }

        max_dv = float(np.max(np.diff(v_all))) if len(v_all) > 1 else 0.0
        if keep_ratio < 0.95 and len(v_s1) >= 6 and s1_mean < 0.035 and max_dv > 0.16:
            return {
                "passed": False,
                "reason": "dead_flat_s1_then_kink",
                "steady_len": int(steady_len),
                "keep_ratio": round(keep_ratio, 3),
            }

    if window_t0 is not None and window_tpk is not None:
        if not (min_b <= steady_len <= max_b):
            return {
                "passed": False,
                "reason": f"steady_len_out({steady_len})",
                "steady_len": int(steady_len),
                "keep_ratio": round(keep_ratio, 3),
            }
        vm_s1 = [_vel_at(ma, atr, side, x) for x in range(window_t0 + 1, window_tpk + 1)]
        vm_s2 = [_vel_at(ma, atr, side, x) for x in range(window_tpk + 1, j + 1)]
        if not vm_s1 or not vm_s2:
            return {"passed": False, "reason": "empty_segments"}
        if (
            min(vm_s1) < cfg["min_vm_s1"]
            or min(vm_s2) < cfg["min_vm_s2"]
            or vm_s2[-1] < cfg["min_vm_j"]
            or (cfg["min_vm_ratio_j_vs_s1"] > 0.0 and vm_s2[-1] < cfg["min_vm_ratio_j_vs_s1"] * float(np.mean(vm_s1)))
        ):
            return {
                "passed": False,
                "reason": "vm_segment_floor",
                "steady_len": int(steady_len),
                "keep_ratio": round(keep_ratio, 3),
            }

    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "is_onset_age": bool(min_b <= steady_len <= max_b),
        "steady_len": int(steady_len),
        "keep_ratio": round(keep_ratio, 3),
        "v_now": round(v_now, 3),
        "v_mean_recent": round(float(np.mean(v_rec)), 3),
    }


# =====================================================================
# 3. Track 1: SteadyAccel B4 Core (Run 183) + AP1 5-Rules Filter (Run 187)
# =====================================================================


def _eval_t1_pair_raw_corridor(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    cfg = _T1_CFG[tier]
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if f not in smas or m not in smas:
        return {"passed": False, "reason": "missing_columns"}
    ma_f, ma_m = smas[f], smas[m]
    scale_f, scale_m = f / 10.0, m / 20.0
    max_search_win = max(6, int(round(22 * scale_m)))
    w_start = max(m + 1, j - max_search_win)
    if (
        j < m + f + 2
        or int(seg_lens[j]) < m + 3
        or not (math.isfinite(ma_f[w_start - 1]) and math.isfinite(ma_m[w_start - 1]))
    ):
        return {"passed": False, "reason": "warmup"}

    def _g_raw(k: int) -> float:
        return float(side * (_exact_ma_mean(closes, f, k) - _exact_ma_mean(closes, m, k)))

    g_win = [_g_raw(k) for k in range(w_start, j + 1)]
    if len(g_win) < 4:
        return {"passed": False, "reason": "window_too_short"}

    rel_pk = int(np.argmax(g_win[:-1]))
    t_pk = w_start + rel_pk

    t0 = t_pk
    max_back = max(m + 1, j - int(round(24 * scale_m)))
    while t0 > max_back and _g_raw(t0 - 1) > 0.0:
        t0 -= 1
    if _g_raw(t0 - 1) > 0.0:
        cands = [k for k in range(max_back, t_pk - 2) if _g_raw(k) <= 0.12 * float(atr[k])]
        if cands:
            t0 = cands[-1]
        else:
            return {"passed": False, "reason": "old_wave_no_cross"}

    if int(seg_lens[t0]) < m + 1 or int(seg_lens[j]) - int(seg_lens[t0]) != (j - t0):
        return {"passed": False, "reason": "gap_inside_window"}

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1 = max(2, int(round(cfg["min_s1_unit"] * scale_f)))
    max_s1 = max(min_s1 + 1, int(round(cfg["max_s1_unit"] * scale_f)))
    min_s2 = max(2, int(round(cfg["min_s2_unit"] * scale_f)))
    max_s2 = max(min_s2 + 1, int(round(cfg["max_s2_unit"] * scale_f)))
    min_tot = max(5, int(round(cfg["min_tot_unit"] * scale_m)))
    max_tot = max(min_tot + 1, int(round(cfg["max_tot_unit"] * scale_m)))
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return {"passed": False, "reason": f"onset_time_out({s1_len},{s2_len},{tot_len})"}

    g_s1 = np.array([_g_raw(k) for k in range(t0, t_pk + 1)], dtype=np.float64)
    g_s2 = np.array([_g_raw(k) for k in range(t_pk, j + 1)], dtype=np.float64)
    pk_g_raw = float(g_s1[-1])
    if pk_g_raw <= 1e-12:
        return {"passed": False, "reason": "nonpos_pk_gap"}

    atr_j = max(float(atr[j]), 1e-9)
    pk_g_atr = pk_g_raw / atr_j
    min_noise_atr = 0.35 if f <= 5 else cfg["min_pk_g_atr_noise"]
    if pk_g_atr < min_noise_atr:
        return {"passed": False, "reason": "pk_gap_micro_noise", "pk_g_atr": round(pk_g_atr, 3)}

    min_dg_s1_rel = float(np.min(np.diff(g_s1)) / pk_g_raw) if len(g_s1) > 1 else 0.0
    max_dg_s2_pre_rel = float(np.max(np.diff(g_s2)[:-1]) / pk_g_raw) if len(g_s2) > 2 else 0.0
    min_g_s2_raw = float(np.min(g_s2))
    pocket_ratio = min_g_s2_raw / pk_g_raw
    g_now_ratio = float(g_s2[-1]) / pk_g_raw
    retr = (pk_g_raw - min_g_s2_raw) / pk_g_raw

    if min_dg_s1_rel < cfg["min_dg_s1_rel"] or max_dg_s2_pre_rel > cfg["max_dg_s2_pre_rel"]:
        return {"passed": False, "reason": "non_unimodal_raw_gap"}
    if pocket_ratio < cfg["min_pocket_ratio"] or retr < cfg["min_retrace"] or g_now_ratio > cfg["max_g_now_ratio"]:
        return {"passed": False, "reason": "retrace_depth_invalid"}

    return {
        "passed": True,
        "reason": "ok",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "retrace_ratio": round(retr, 3),
    }


def _eval_t1_ma_m_steady_accel(
    ctx: Dict[str, Any], j: int, side: int, m: int, t0: int, tpk: int, tier: str
) -> Dict[str, Any]:
    rm0 = _eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rm0["passed"]:
        return rm0

    closes = ctx["closes"]
    vm = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    M = np.concatenate(([0.0], np.cumsum(vm)))
    s1 = int(tpk - t0)
    L = len(vm)
    if s1 < 2 or L - s1 < 2 or float(M[-1]) <= 1e-12:
        return {"passed": False, "reason": "short_or_flat_m"}

    vm_mean = float(np.mean(vm))
    if vm_mean <= 1e-12:
        return {"passed": False, "reason": "nonpos_vm_mean"}

    vm_s1, vm_s2 = vm[:s1], vm[s1:]
    vmax_s2 = float(np.max(vm_s2))

    rmax_s2 = np.maximum.accumulate(vm_s2)
    mask_s2 = rmax_s2 >= 0.35 * max(vmax_s2, 1e-12)
    s2_keep = float(np.min(vm_s2[mask_s2] / rmax_s2[mask_s2])) if np.any(mask_s2) else 1.0

    vm_s2_sm2 = 0.5 * (vm_s2[:-1] + vm_s2[1:]) if len(vm_s2) >= 2 else vm_s2
    rmax_sm2 = np.maximum.accumulate(vm_s2_sm2)
    mask_sm2 = rmax_sm2 >= 0.35 * max(float(np.max(vm_s2_sm2)), 1e-12)
    sm2_s2_keep = float(np.min(vm_s2_sm2[mask_sm2] / rmax_sm2[mask_sm2])) if np.any(mask_sm2) else 1.0

    s2_v_pit = False
    for a in range(len(vm_s2) - 2):
        if vm_s2[a] >= 0.75 * vmax_s2:
            for b in range(a + 1, len(vm_s2) - 1):
                if vm_s2[b] <= 0.45 * vm_s2[a] and float(np.max(vm_s2[b + 1 :])) >= 0.85 * vm_s2[a]:
                    s2_v_pit = True
                    break
        if s2_v_pit:
            break

    tau = np.linspace(0.0, 1.0, len(M))
    c2, c1, c0 = np.polyfit(tau, M, 2)
    m_quad = c2 * tau**2 + c1 * tau + c0
    ss_tot = max(float(np.sum((M - np.mean(M)) ** 2)), 1e-12)
    r2_quad = 1.0 - float(np.sum((M - m_quad) ** 2)) / ss_tot
    convex_ratio = float(c2 / float(M[-1]))
    am_cv = float(np.std(np.diff(vm)) / vm_mean)

    s2_over_s1 = float(np.mean(vm_s2)) / max(float(np.mean(vm_s1)), 1e-12)
    k3 = max(2, L // 3)
    tail_over_head = float(np.mean(vm[-k3:])) / max(float(np.mean(vm[:k3])), 1e-12)
    min_vm_rel = float(np.min(vm)) / vm_mean

    if tier == "all12":
        if s2_v_pit or convex_ratio < -0.20 or s2_keep < 0.20:
            return {"passed": False, "reason": "m_all12_instab"}
    else:
        if min_vm_rel < -0.08:
            return {"passed": False, "reason": "m_neg_dip"}
        if s2_v_pit or s2_keep < 0.46 or sm2_s2_keep < 0.56:
            return {"passed": False, "reason": "m_s2_mid_stall"}
        if am_cv > 0.68 or r2_quad < 0.958:
            return {"passed": False, "reason": "m_jerky_unstable"}
        if s2_over_s1 < 1.06 or tail_over_head < 1.06 or convex_ratio < 0.065:
            return {"passed": False, "reason": "m_not_slow_accel"}
        if s2_over_s1 > 7.20 or convex_ratio > 1.46:
            return {"passed": False, "reason": "m_kink_over_accel"}

    return {**rm0, "passed": True, "convex_ratio": round(convex_ratio, 3)}


def _eval_t1_smooth_scurve_v3(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int,
    window_t0: Optional[int],
    window_tpk: Optional[int],
    tier: str,
) -> Dict[str, Any]:
    cfg = _T1_CFG[tier]
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 10.0
    max_lb = max(7, int(round(18 * scale)))
    if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
        return {"passed": False, "reason": "warmup"}

    if window_t0 is None or window_tpk is None:
        w_start = max(p + 1, j - max_lb)
        vf_raw_win = np.array([_exact_ma_diff(closes, p, side, k) for k in range(w_start, j + 1)], dtype=np.float64)
        if len(vf_raw_win) <= 4:
            return {"passed": False, "reason": "window_too_short"}
        idx_vmax = int(np.argmax(vf_raw_win[:-2]))
        v_max = float(vf_raw_win[idx_vmax])
        atr_j = max(float(atr[j]), 1e-9)
        if v_max / atr_j < 0.20:
            return {"passed": False, "reason": "micro_noise_vmax"}

        after_slice = vf_raw_win[idx_vmax + 1 : -1]
        if len(after_slice) == 0:
            return {"passed": False, "reason": "no_phase2"}
        min_after = float(np.min(after_slice))
        last_min_rel = max(idx for idx, val in enumerate(after_slice) if abs(val - min_after) <= 1e-12)
        idx_vmin = idx_vmax + 1 + last_min_rel
        v_min = float(vf_raw_win[idx_vmin])
        vel_ratio = v_min / v_max
        if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
            return {"passed": False, "reason": "f_invalid_vel_ratio"}

        post_vmin_pre_j = vf_raw_win[idx_vmin + 1 : -1]
        pos_pre_j = int(np.sum(post_vmin_pre_j > 0.02 * v_max))
        shallow_local_dip = v_min > 0.0 and len(vf_raw_win) >= 3 and float(vf_raw_win[-2]) < float(vf_raw_win[-3])
        if pos_pre_j >= 2 and not shallow_local_dip:
            return {"passed": False, "reason": "f_valley_too_old"}

        v_now, v_prev = float(vf_raw_win[-1]), float(vf_raw_win[-2])
        if not (v_now > v_prev and (v_now - v_min) >= 0.08 * v_max):
            return {"passed": False, "reason": "not_turning_at_j"}
        if tier == "gold6" and v_now <= 0.015 * v_max:
            return {"passed": False, "reason": "weak_turn_at_j"}
        return {"passed": True, "reason": "ok", "vel_ratio": round(vel_ratio, 3)}

    t0, tpk = int(window_t0), int(window_tpk)
    if t0 < p + 1 or tpk <= t0 + 1 or j <= tpk + 1:
        return {"passed": False, "reason": "short_seg"}
    if not (math.isfinite(ma[t0]) and math.isfinite(ma[tpk]) and math.isfinite(ma[j])):
        return {"passed": False, "reason": "nan_ma"}

    vf_w = np.array([_exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_w[:s1_bars], vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    v_max = float(np.max(vf_s1))
    v_min_s2 = float(np.min(vf_s2))
    idx_vmin_s2 = int(np.argmin(vf_s2))
    atr_j = max(float(atr[j]), 1e-9)
    if v_max <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}
    if v_max / atr_j < 0.20:
        return {"passed": False, "reason": "micro_noise_vmax"}

    crown_ratio = float(vf_s1[-1]) / v_max
    tail_accel_s1 = float(vf_s1[-1] - vf_s1[-2]) / v_max
    if crown_ratio > cfg["max_crown"]:
        return {"passed": False, "reason": "s1_crown_unrounded"}

    F_s1 = np.concatenate(([0.0], np.cumsum(vf_s1)))
    tau1 = np.arange(len(F_s1), dtype=np.float64)
    ss_tot_f = float(np.sum((F_s1 - np.mean(F_s1)) ** 2))
    r2_f_s1 = 0.0
    if len(F_s1) >= 3 and ss_tot_f > 1e-20:
        sl1, ic1 = np.polyfit(tau1, F_s1, 1)
        r2_f_s1 = 1.0 - float(np.sum((F_s1 - (sl1 * tau1 + ic1)) ** 2)) / ss_tot_f
    min_long_s1 = max(5, int(round(7 * scale)))
    min_pre_pk_ratio = float(np.min(vf_s1[1:-1])) / v_max if len(vf_s1) >= 3 else 1.0
    if s1_bars >= min_long_s1 and min_pre_pk_ratio >= 0.80 and r2_f_s1 > 0.9985:
        return {"passed": False, "reason": "s1_ruler_straight"}

    s1_mid_dent, _, s1_late_dent = _compute_s1_dent_depths(vf_s1, v_max)
    two_bar_reclimb = len(vf_s1) >= 3 and float(vf_s1[-1]) > float(vf_s1[-2]) > float(vf_s1[-3])
    if tail_accel_s1 > 0.0 and (crown_ratio > 0.62 or two_bar_reclimb):
        if float(vf_s2[0]) <= 0.0:
            return {"passed": False, "reason": "s1_tail_reaccel_into_neg"}
        max_tail = (0.03 if s1_mid_dent <= 0.05 else 0.0) if tier == "gold6" else (0.085 if s1_mid_dent <= 0.13 else 0.0)
        if tail_accel_s1 > max_tail:
            return {"passed": False, "reason": "s1_tail_reaccel"}

    if crown_ratio > 0.65 and s1_late_dent > 0.20:
        return {"passed": False, "reason": "s1_late_dent"}

    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return {"passed": False, "reason": "vel_ratio_out"}

    v_now, v_prev = float(vf_s2[-1]), float(vf_s2[-2])
    if not (v_now > v_prev and (v_now - v_min_s2) >= 0.08 * v_max):
        return {"passed": False, "reason": "not_turning_at_j"}
    if tier == "gold6" and v_now <= 0.015 * v_max:
        return {"passed": False, "reason": "weak_turn_at_j"}

    post_vmin_pre_j = vf_s2[idx_vmin_s2 + 1 : -1]
    pos_pre_j = int(np.sum(post_vmin_pre_j > 0.02 * v_max))
    if tier == "gold6":
        if pos_pre_j >= 1 and float(np.max(post_vmin_pre_j)) > 0.05 * v_max:
            return {"passed": False, "reason": "s2_early_bottom_rally"}
    else:
        shallow_local_dip = v_min_s2 > 0.0 and len(vf_s2) >= 3 and float(vf_s2[-2]) < float(vf_s2[-3])
        if pos_pre_j >= 2 and not shallow_local_dip:
            return {"passed": False, "reason": "s2_early_bottom_rally"}

    vf_s2_pre = vf_s2[:-1]
    if len(vf_s2_pre) >= 4:
        for a in range(len(vf_s2_pre) - 2):
            if vf_s2_pre[a] < vf_s2_pre[a + 1] < vf_s2_pre[a + 2] and vf_s2_pre[a + 2] >= 0.25 * v_max:
                if float(np.min(vf_s2_pre[a + 2 :])) < vf_s2_pre[a + 2] - 0.12 * v_max:
                    return {"passed": False, "reason": "s2_mid_twobar_rerally_v2"}

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    if neg_s2 >= max(4, int(round(6 * scale))) and crown_ratio > 0.45:
        return {"passed": False, "reason": "sharp_kink_long_neg_s2"}

    if len(vf_s2_pre) >= 4:
        for a in range(1, len(vf_s2_pre) - 2):
            if vf_s2_pre[a] <= -0.05 * v_max:
                for b in range(a + 1, len(vf_s2_pre) - 1):
                    if (vf_s2_pre[b] - vf_s2_pre[a]) >= 0.08 * v_max:
                        for c_i in range(b + 1, len(vf_s2_pre)):
                            if vf_s2_pre[c_i] < vf_s2_pre[a]:
                                return {"passed": False, "reason": "s2_neg_double_dip_pit"}

    return {"passed": True, "reason": "ok", "vel_ratio": round(vel_ratio, 3)}


def _eval_t1_pure_oeq_and_kappa_v2(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    f: int,
    m: int,
    tier: str,
    convex_ratio: Optional[float],
) -> Dict[str, Any]:
    cfg = _T1_CFG[tier]
    closes = ctx["closes"]
    if t0 < max(f, m) + 1 or tpk <= t0 or j <= tpk:
        return {"passed": False, "reason": "short_window"}

    vf_inc = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    vm_inc = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_inc[1 : s1_bars + 1], vf_inc[s1_bars + 1 :]
    vm_s2 = vm_inc[s1_bars + 1 :]
    if len(vf_s1) < 2 or len(vf_s2) < 2 or len(vf_inc) < 5:
        return {"passed": False, "reason": "short_window"}

    v_max = float(np.max(vf_s1))
    vm_mean = float(np.mean(vm_inc[1:]))
    if v_max <= 0.0 or vm_mean <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}

    lag_diff = 0.5 * float(m - f)
    gap_tpk = float(side) * (_exact_ma_mean(closes, f, tpk) - _exact_ma_mean(closes, m, tpk))
    o_eq = gap_tpk / max(lag_diff * vm_mean, 1e-12)

    std_af = float(np.std(np.diff(vf_inc)))
    std_am = float(np.std(np.diff(vm_inc)))
    if std_af <= 1e-15:
        return {"passed": False, "reason": "flat_af"}
    kappa_ratio = std_am / std_af

    v_min_s2 = float(np.min(vf_s2))
    role_drop_ratio = float(np.max(vm_s2) - np.min(vm_s2)) / max(v_max - v_min_s2, 1e-12)

    if role_drop_ratio > cfg["max_role_drop_ratio"]:
        return {"passed": False, "reason": "role_lock"}
    if o_eq < cfg["min_o_eq"]:
        return {"passed": False, "reason": "low_O_eq"}
    if kappa_ratio > cfg["max_kappa"]:
        return {"passed": False, "reason": "high_kappa"}

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    min_tri_neg = max(5, int(round(6 * (f / 10.0))))
    if neg_s2 >= min_tri_neg and (neg_s2 / max(1, len(vf_s2))) >= 0.70:
        if tier == "all12" and (convex_ratio is None or convex_ratio < 0.065):
            return {"passed": False, "reason": "all12_triangle_straight_ma20"}

    return {"passed": True, "reason": "ok"}


def _eval_t1_windowed_tier(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    p_fm = _eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier)
    if not p_fm["passed"]:
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = _eval_t1_ma_m_steady_accel(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier)
    if not rm_w["passed"]:
        return {"passed": False, "reason": rm_w["reason"], "p_fm": p_fm}

    rf_w = _eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rf_w["passed"]:
        return {"passed": False, "reason": rf_w["reason"], "p_fm": p_fm}

    rc_w = _eval_t1_pure_oeq_and_kappa_v2(
        ctx, t0, tpk, j, side, f=f, m=m, tier=tier, convex_ratio=rm_w.get("convex_ratio")
    )
    if not rc_w["passed"]:
        return {"passed": False, "reason": rc_w["reason"], "p_fm": p_fm}

    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}


def evaluate_track1_b4(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20
) -> Dict[str, Any]:
    """Exact Run 183 `B4_Main_SteadyAccel_FM` evaluation at `(j, side, f, m)`."""
    rm_single = _eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        return {"passed": False, "p_fm": None, "rf": None}
    rf_single = _eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
    if not rf_single["passed"]:
        return {"passed": False, "p_fm": None, "rf": None}
    r_all12 = _eval_t1_windowed_tier(ctx, j, side, f, m, tier="all12")
    if not r_all12["passed"]:
        return {"passed": False, "p_fm": None, "rf": None}
    r_gold6 = _eval_t1_windowed_tier(ctx, j, side, f, m, tier="gold6")
    if not r_gold6["passed"]:
        return {"passed": False, "p_fm": None, "rf": None}
    return {"passed": True, "p_fm": r_gold6["p_fm"], "rf": r_gold6["rf"], "gold6_res": r_gold6}


def check_ap1_5rules_on_b4(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, gold6_res: Dict[str, Any]
) -> Tuple[bool, List[str]]:
    """
    Single-variable AP1 Laws 1..5 filter (Run 187) applied purely on `Track1_B4` `gold6_res`.
    No R185_LCRES / R186 rescue patches attached.
    """
    p = gold6_res["p_fm"]
    t0, t_pk = int(p["t0"]), int(p["t_pk"])
    closes = ctx["closes"]
    atr_j = float(ctx["atr"][j])

    vf_s1 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vm_s1 = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vf_s2 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)
    vm_s2 = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)

    s1_cnt = int(len(vf_s1))
    s2_cnt = int(len(vf_s2))
    vf_pk = float(np.max(vf_s1)) if s1_cnt > 0 else 0.0
    vf_pk_safe = max(vf_pk, 1e-12)

    s1_pk_pos = float(np.argmax(vf_s1)) / float(max(s1_cnt - 1, 1))
    dg_s1 = (vf_s1 - vm_s1) / atr_j
    mean_dg_s1 = float(np.mean(dg_s1))
    max_dg_s1 = float(np.max(dg_s1))

    vf_pre_s2 = vf_s2[:-1] if s2_cnt >= 2 else vf_s2
    vr = float(gold6_res.get("rf", {}).get("vel_ratio", float(np.min(vf_pre_s2)) / vf_pk_safe))
    vfn = float(vf_s2[-1]) / vf_pk_safe
    n_high_pre = int(np.sum(vf_pre_s2 > 0.22 * vf_pk))
    vm_s2_rising = bool(float(vm_s2[-1]) > float(vm_s2[0]))

    reasons: List[str] = []
    if s1_cnt >= 8 and s1_pk_pos >= 0.78:
        reasons.append(f"AP1:s1_late_crown({s1_pk_pos:.3f})")
    if s1_cnt >= 8 and (mean_dg_s1 < 0.120 or max_dg_s1 < 0.200):
        reasons.append(f"AP1:s1_weak_dg(mean={mean_dg_s1:.3f},max={max_dg_s1:.3f})")
    if vr > 0.0 and vfn < 0.55:
        reasons.append(f"AP1:pos_vr_faded_tail(vr={vr:+.3f},vfn={vfn:.3f})")
    if n_high_pre >= 4:
        reasons.append(f"AP1:s2_parallel_glide({n_high_pre})")
    if f == 5 and s2_cnt <= 2 and (vfn < 0.20 or not vm_s2_rising):
        reasons.append(f"AP1:f5_s2le2_weak(vfn={vfn:.3f},vm_up={vm_s2_rising})")

    return (len(reasons) == 0), reasons


# =====================================================================
# 4. Track 2: Dynamic 3-MA FMS Carrier `b5` (Run 185b)
# =====================================================================


def _t2_eval_pair_fast_mid_pure(ctx: Dict[str, Any], j: int, side: int, f: int, m: int) -> Dict[str, Any]:
    cfg = _TIER_CFG["all12"]
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if f not in smas or m not in smas:
        return {"passed": False, "reason": "missing_columns"}
    ma_f, ma_m = smas[f], smas[m]
    scale_f, scale_m = f / 10.0, m / 20.0
    max_search_win = max(6, int(round(22 * scale_m)))
    w_start = max(m + 1, j - max_search_win)
    if j < m + f + 2 or int(seg_lens[j]) < m + 3 or not (math.isfinite(ma_f[w_start - 1]) and math.isfinite(ma_m[w_start - 1])):
        return {"passed": False, "reason": "warmup"}

    g_win = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(w_start, j + 1)]
    if len(g_win) < 4:
        return {"passed": False, "reason": "window_too_short"}
    rel_pk = int(np.argmax(g_win[:-1]))
    t_pk = w_start + rel_pk
    pk_g = g_win[rel_pk]

    t0 = t_pk
    max_back = max(2, j - (m + 4))
    while t0 > max_back and _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        t0 -= 1
    if _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        cands = [k for k in range(max_back, t_pk - 2) if _gap_at(ma_f, ma_m, atr, side, k) <= 0.12]
        if cands:
            t0 = cands[-1]
        else:
            return {"passed": False, "reason": "old_wave_no_cross"}

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1 = max(2, int(round(cfg["min_s1_unit"] * scale_f)))
    max_s1 = max(min_s1 + 1, int(round(cfg["max_s1_unit"] * scale_f)))
    min_s2 = max(2, int(round(cfg["min_s2_unit"] * scale_f)))
    max_s2 = max(min_s2 + 1, int(round(cfg["max_s2_unit"] * scale_f)))
    min_tot = max(5, int(round(cfg["min_tot_unit"] * scale_m)))
    max_tot = max(min_tot + 1, int(round(cfg["max_tot_unit"] * scale_m)))
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return {"passed": False, "reason": "onset_time_out"}

    min_pk = 0.85 if f <= 5 else 0.98
    if not (min_pk <= pk_g <= cfg["max_pk_g"]):
        return {"passed": False, "reason": "pk_gap_out"}

    g_s1 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t0, t_pk + 1)]
    g_s2 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t_pk, j + 1)]
    min_dg_s1 = float(np.min(np.diff(g_s1))) if len(g_s1) > 1 else 0.0
    max_dg_s2_pre = float(np.max(np.diff(g_s2)[:-1])) if len(g_s2) > 2 else 0.0
    min_g_s2 = min(g_s2)
    g_now = g_s2[-1]
    retr = (pk_g - min_g_s2) / max(pk_g, 1e-6)

    if min_dg_s1 < cfg["min_dg_s1"] or max_dg_s2_pre > cfg["max_dg_s2_pre"]:
        return {"passed": False, "reason": "non_unimodal_gap"}
    if min_g_s2 < cfg["min_g_s2"] or retr < cfg["min_retrace"] or g_now > cfg["max_g_now_ratio"] * pk_g:
        return {"passed": False, "reason": "retrace_depth_invalid"}

    return {
        "passed": True,
        "reason": "ok",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "pk_g": round(pk_g, 3),
        "retrace_ratio": round(retr, 3),
    }


def _t2_is_monotonic_climb(vf_slice_from_vmin: np.ndarray, v_max: float, f: int) -> bool:
    max_bars = max(3, int(round(_T2_QUALITY_CFG["mono_climb_max_bars_unit"] * max(1.0, float(f) / 10.0))))
    pre_bars = len(vf_slice_from_vmin) - 2
    if pre_bars < 1 or pre_bars > max_bars:
        return False
    if float(vf_slice_from_vmin[-1]) <= float(vf_slice_from_vmin[-2]):
        return False
    if float(np.max(vf_slice_from_vmin[:-1])) > _T2_QUALITY_CFG["mono_climb_max_vf_ratio"] * v_max:
        return False
    return bool(np.all(np.diff(vf_slice_from_vmin) >= -0.015 * v_max))


def _t2_eval_pair_allow_climb(ctx: Dict[str, Any], j: int, side: int, f: int, m: int) -> Dict[str, Any]:
    p_fm = _t2_eval_pair_fast_mid_pure(ctx, j, side, f=f, m=m)
    if p_fm.get("passed", False) or p_fm.get("reason") != "non_unimodal_gap":
        return p_fm

    cfg = _TIER_CFG["all12"]
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    ma_f, ma_m = smas[f], smas[m]
    scale_f, scale_m = f / 10.0, m / 20.0
    max_search_win = max(6, int(round(22 * scale_m)))
    w_start = max(m + 1, j - max_search_win)
    if j < m + f + 2 or int(seg_lens[j]) < m + 3:
        return p_fm

    g_win = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(w_start, j + 1)]
    rel_pk = int(np.argmax(g_win[:-1]))
    t_pk = w_start + rel_pk
    pk_g = g_win[rel_pk]

    t0 = t_pk
    max_back = max(2, j - (m + 4))
    while t0 > max_back and _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        t0 -= 1
    if _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        cands = [k for k in range(max_back, t_pk - 2) if _gap_at(ma_f, ma_m, atr, side, k) <= 0.12]
        if not cands:
            return p_fm
        t0 = cands[-1]

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1 = max(2, int(round(cfg["min_s1_unit"] * scale_f)))
    max_s1 = max(min_s1 + 1, int(round(cfg["max_s1_unit"] * scale_f)))
    min_s2 = max(2, int(round(cfg["min_s2_unit"] * scale_f)))
    max_s2 = max(min_s2 + 1, int(round(cfg["max_s2_unit"] * scale_f)))
    min_tot = max(5, int(round(cfg["min_tot_unit"] * scale_m)))
    max_tot = max(min_tot + 1, int(round(cfg["max_tot_unit"] * scale_m)))
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return p_fm

    min_pk = 0.85 if f <= 5 else 0.98
    if not (min_pk <= pk_g <= cfg["max_pk_g"]):
        return p_fm

    g_s1 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t0, t_pk + 1)]
    g_s2 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t_pk, j + 1)]
    if float(np.min(np.diff(g_s1))) < cfg["min_dg_s1"]:
        return p_fm
    min_g_s2 = min(g_s2)
    g_now = g_s2[-1]
    retr = (pk_g - min_g_s2) / max(pk_g, 1e-6)
    if (
        min_g_s2 < cfg["min_g_s2"]
        or retr < cfg["min_retrace"]
        or g_now > cfg["max_g_now_ratio"] * pk_g
        or retr < _T2_QUALITY_CFG["premature_min_retr"]
    ):
        return p_fm

    vf_s1 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vf_s2 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return p_fm
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0:
        return p_fm
    idx_vmin = int(np.argmin(vf_s2))
    if idx_vmin > 0 and len(g_s2) > 2:
        if float(np.max(np.diff(g_s2)[:idx_vmin])) > cfg["max_dg_s2_pre"]:
            return p_fm
    if not _t2_is_monotonic_climb(vf_s2[idx_vmin:], v_max, f):
        return p_fm

    return {
        "passed": True,
        "reason": "ok",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "pk_g": round(pk_g, 3),
        "retrace_ratio": round(retr, 3),
    }


def _t2_eval_smooth_base(
    ctx: Dict[str, Any], j: int, side: int, p: int, window_t0: Optional[int], window_tpk: Optional[int]
) -> Dict[str, Any]:
    cfg = _SMOOTH_CFG["all12"]
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 10.0
    max_lb = max(7, int(round(18 * scale)))
    if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
        return {"passed": False, "reason": "warmup"}

    if window_t0 is None or window_tpk is None:
        w_start = max(p + 1, j - max_lb)
        vf_raw_win = np.array([_exact_ma_diff(closes, p, side, k) for k in range(w_start, j + 1)], dtype=np.float64)
        if len(vf_raw_win) <= 4:
            return {"passed": False, "reason": "window_too_short"}
        idx_vmax = int(np.argmax(vf_raw_win[:-2]))
        v_max = float(vf_raw_win[idx_vmax])
        atr_j = max(float(atr[j]), 1e-9)
        if v_max / atr_j < 0.20:
            return {"passed": False, "reason": "micro_noise_vmax"}

        after_slice = vf_raw_win[idx_vmax + 1 : -1]
        if len(after_slice) == 0:
            return {"passed": False, "reason": "no_phase2"}
        min_after = float(np.min(after_slice))
        last_min_rel = max(idx for idx, val in enumerate(after_slice) if abs(val - min_after) <= 1e-12)
        idx_vmin = idx_vmax + 1 + last_min_rel
        v_min = float(vf_raw_win[idx_vmin])
        vel_ratio = v_min / v_max
        if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
            return {"passed": False, "reason": "f_invalid_vel_ratio"}

        post_vmin_pre_j = vf_raw_win[idx_vmin + 1 : -1]
        pos_pre_j = int(np.sum(post_vmin_pre_j > 0.02 * v_max))
        shallow_local_dip = v_min > 0.0 and len(vf_raw_win) >= 3 and float(vf_raw_win[-2]) < float(vf_raw_win[-3])
        if pos_pre_j >= 2 and not shallow_local_dip:
            return {"passed": False, "reason": "f_valley_too_old"}

        v_now, v_prev = float(vf_raw_win[-1]), float(vf_raw_win[-2])
        if not (v_now > v_prev and (v_now - v_min) >= 0.08 * v_max):
            return {"passed": False, "reason": "not_turning_at_j"}
        return {"passed": True, "reason": "ok", "vel_ratio": round(vel_ratio, 3)}

    t0, tpk = int(window_t0), int(window_tpk)
    if t0 < p + 1 or tpk <= t0 + 1 or j <= tpk + 1:
        return {"passed": False, "reason": "short_seg"}
    if not (math.isfinite(ma[t0]) and math.isfinite(ma[tpk]) and math.isfinite(ma[j])):
        return {"passed": False, "reason": "nan_ma"}

    vf_w = np.array([_exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_w[:s1_bars], vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    v_max = float(np.max(vf_s1))
    v_min_s2 = float(np.min(vf_s2))
    idx_vmin_s2 = int(np.argmin(vf_s2))
    atr_j = max(float(atr[j]), 1e-9)
    if v_max <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}
    if v_max / atr_j < 0.20:
        return {"passed": False, "reason": "micro_noise_vmax"}

    crown_ratio = float(vf_s1[-1]) / v_max
    tail_accel_s1 = float(vf_s1[-1] - vf_s1[-2]) / v_max
    if crown_ratio > cfg["max_crown"]:
        return {"passed": False, "reason": "s1_crown_unrounded"}

    s1_mid_dent, _, s1_late_dent = _compute_s1_dent_depths(vf_s1, v_max)
    if tail_accel_s1 > 0.0:
        if float(vf_s2[0]) <= 0.0:
            return {"passed": False, "reason": "s1_tail_reaccel_into_neg"}
        max_tail = 0.085 if s1_mid_dent <= 0.13 else 0.0
        if tail_accel_s1 > max_tail:
            return {"passed": False, "reason": "s1_tail_reaccel"}
    if crown_ratio > 0.65 and s1_late_dent > 0.20:
        return {"passed": False, "reason": "s1_late_dent"}

    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return {"passed": False, "reason": "vel_ratio_out"}

    v_now, v_prev = float(vf_s2[-1]), float(vf_s2[-2])
    if not (v_now > v_prev and (v_now - v_min_s2) >= 0.08 * v_max):
        return {"passed": False, "reason": "not_turning_at_j"}

    post_vmin_pre_j = vf_s2[idx_vmin_s2 + 1 : -1]
    pos_pre_j = int(np.sum(post_vmin_pre_j > 0.02 * v_max))
    shallow_local_dip = v_min_s2 > 0.0 and len(vf_s2) >= 3 and float(vf_s2[-2]) < float(vf_s2[-3])
    if pos_pre_j >= 2 and not shallow_local_dip:
        return {"passed": False, "reason": f"s2_early_bottom_rally(pos={pos_pre_j})"}

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    if neg_s2 >= 6 and crown_ratio > 0.45:
        return {"passed": False, "reason": "sharp_kink_long_neg_s2"}

    vf_s2_pre = vf_s2[:-1]
    if len(vf_s2_pre) >= 4:
        for a in range(1, len(vf_s2_pre) - 2):
            if vf_s2_pre[a] <= -0.05 * v_max:
                for b in range(a + 1, len(vf_s2_pre) - 1):
                    if (vf_s2_pre[b] - vf_s2_pre[a]) >= 0.08 * v_max:
                        for c_i in range(b + 1, len(vf_s2_pre)):
                            if vf_s2_pre[c_i] < vf_s2_pre[a]:
                                return {"passed": False, "reason": "s2_neg_double_dip_pit"}

    return {"passed": True, "reason": "ok", "crown_ratio": round(crown_ratio, 3), "vel_ratio": round(vel_ratio, 3)}


def _t2_eval_smooth_allow_climb(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int,
    window_t0: Optional[int],
    window_tpk: Optional[int],
    retr_hint: float = 1.0,
) -> Dict[str, Any]:
    rf = _t2_eval_smooth_base(ctx, j, side, p=p, window_t0=window_t0, window_tpk=window_tpk)
    if rf.get("passed", False):
        return rf
    reason = str(rf.get("reason", ""))
    if ("f_valley_too_old" not in reason) and ("s2_early_bottom_rally" not in reason):
        return rf

    cfg = _SMOOTH_CFG["all12"]
    closes, atr, seg_lens = ctx["closes"], ctx["atr"], ctx["seg_lens"]
    atr_j = max(float(atr[j]), 1e-9)

    if window_t0 is None or window_tpk is None:
        max_lb = max(7, int(round(18 * (p / 10.0))))
        if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
            return rf
        w_start = max(p + 1, j - max_lb)
        vf_raw_win = np.array([_exact_ma_diff(closes, p, side, k) for k in range(w_start, j + 1)], dtype=np.float64)
        if len(vf_raw_win) <= 4:
            return rf
        idx_vmax = int(np.argmax(vf_raw_win[:-2]))
        v_max = float(vf_raw_win[idx_vmax])
        if v_max / atr_j < 0.20:
            return rf
        after_slice = vf_raw_win[idx_vmax + 1 : -1]
        if len(after_slice) == 0:
            return rf
        min_after = float(np.min(after_slice))
        last_min_rel = max(idx for idx, val in enumerate(after_slice) if abs(val - min_after) <= 1e-12)
        idx_vmin = idx_vmax + 1 + last_min_rel
        vel_ratio = float(vf_raw_win[idx_vmin]) / v_max
        if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
            return rf
        if not _t2_is_monotonic_climb(vf_raw_win[idx_vmin:], v_max, p):
            return rf
        v_now = float(vf_raw_win[-1])
        if (v_now * (p / 10.0) / atr_j) < _T2_QUALITY_CFG["premature_min_vf_atr"]:
            return rf
        return {"passed": True, "reason": "ok", "vel_ratio": round(vel_ratio, 3)}

    t0, tpk = int(window_t0), int(window_tpk)
    vf_w = np.array([_exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_w[:s1_bars], vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return rf
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0 or v_max / atr_j < 0.20:
        return rf
    crown_ratio = float(vf_s1[-1]) / v_max
    tail_accel_s1 = float(vf_s1[-1] - vf_s1[-2]) / v_max
    if crown_ratio > cfg["max_crown"]:
        return rf
    s1_mid_dent, _, s1_late_dent = _compute_s1_dent_depths(vf_s1, v_max)
    if tail_accel_s1 > 0.0:
        if float(vf_s2[0]) <= 0.0:
            return rf
        max_tail = 0.085 if s1_mid_dent <= 0.13 else 0.0
        if tail_accel_s1 > max_tail:
            return rf
    if crown_ratio > 0.65 and s1_late_dent > 0.20:
        return rf
    v_min_s2 = float(np.min(vf_s2))
    idx_vmin_s2 = int(np.argmin(vf_s2))
    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return rf
    if retr_hint < _T2_QUALITY_CFG["premature_min_retr"]:
        return rf
    if not _t2_is_monotonic_climb(vf_s2[idx_vmin_s2:], v_max, p):
        return rf
    v_now = float(vf_s2[-1])
    if (v_now * (p / 10.0) / atr_j) < _T2_QUALITY_CFG["premature_min_vf_atr"]:
        return rf
    if int(np.sum(vf_s2 <= 0.0)) >= 6 and crown_ratio > 0.45:
        return rf
    return {"passed": True, "reason": "ok", "crown_ratio": round(crown_ratio, 3), "vel_ratio": round(vel_ratio, 3)}


def _t2_eval_relvel_damping(
    ctx: Dict[str, Any], t0: int, tpk: int, j: int, side: int, f: int, m: int
) -> Dict[str, Any]:
    cfg = _SMOOTH_CFG["all12"]
    closes = ctx["closes"]
    if t0 < max(f, m) + 1:
        return {"passed": False, "reason": "short_window"}
    vf_w = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    vm_w = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1 = vf_w[:s1_bars]
    if len(vf_s1) < 2 or len(vf_w) < 4:
        return {"passed": False, "reason": "short_window"}

    v_max = float(np.max(vf_s1))
    vm_mean = float(np.mean(vm_w))
    if v_max <= 0.0 or vm_mean <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}

    rel_s1_mean = float(np.mean(vf_s1)) / vm_mean
    rel_vmax = v_max / vm_mean
    lag_diff = 0.5 * float(m - f)
    gap_tpk = float(side) * (_exact_ma_mean(closes, f, tpk) - _exact_ma_mean(closes, m, tpk))
    o_eq = gap_tpk / max(lag_diff * vm_mean, 1e-12)

    std_af = float(np.std(np.diff(vf_w)))
    std_am = float(np.std(np.diff(vm_w)))
    if std_af <= 1e-15:
        return {"passed": False, "reason": "flat_af"}
    kappa_ratio = std_am / std_af

    v_min_s2 = float(np.min(vf_w[s1_bars:]))
    vm_s2 = vm_w[s1_bars:]
    role_drop_ratio = float(np.max(vm_s2) - np.min(vm_s2)) / max(v_max - v_min_s2, 1e-12)
    if role_drop_ratio > cfg["max_role_drop_ratio"]:
        return {"passed": False, "reason": "role_lock"}
    if rel_s1_mean < cfg["min_rel_s1"] or rel_vmax < cfg["min_rel_max"]:
        return {"passed": False, "reason": "low_rel_vel"}
    if o_eq < cfg["min_o_eq"]:
        return {"passed": False, "reason": "low_O_eq"}
    if kappa_ratio > cfg["max_kappa"]:
        return {"passed": False, "reason": "high_kappa"}
    return {"passed": True, "reason": "ok"}


def _t2_eval_four_beat(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    f: int,
    m: int,
    p_fm: Dict[str, Any],
    rf: Dict[str, Any],
) -> Dict[str, Any]:
    cfg = _BEAT_CFG["all12"]
    closes, atr, seg_lens = ctx["closes"], ctx["atr"], ctx["seg_lens"]
    ma_m = ctx["smas"][m]
    if t0 < m + 1 or tpk <= t0 or j <= tpk:
        return {"passed": False, "reason": "short_window"}

    scale_f = float(f) / 10.0
    scale_m = float(m) / 20.0
    vf_w = np.array([_exact_ma_diff(closes, f, side, k) * scale_f / max(float(atr[k]), 1e-9) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    vm_w = np.array([_exact_ma_diff(closes, m, side, k) * scale_m / max(float(atr[k]), 1e-9) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1 = int(tpk - t0)
    vf_s1, vf_s2 = vf_w[:s1], vf_w[s1:]
    vm_s1, vm_s2 = vm_w[:s1], vm_w[s1:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    pre_len = max(5, m // 2)
    pre_k_list = [
        k for k in range(max(m + 1, t0 - pre_len + 1), t0 + 1)
        if int(seg_lens[k]) >= m + 1 and math.isfinite(float(ma_m[k - 1]))
    ]
    vm_pre = np.array(
        [_exact_ma_diff(closes, m, side, k) * scale_m / max(float(atr[k]), 1e-9) for k in pre_k_list],
        dtype=np.float64,
    )
    vm_pre_mean = float(np.mean(vm_pre)) if len(vm_pre) > 0 else 0.0
    if vm_pre_mean > cfg["max_vm_pre"]:
        return {"passed": False, "reason": "beat0_pre_already_fast"}

    vm_early = float(np.mean(vm_s1[: min(3, len(vm_s1))]))
    vm_s2_mean = float(np.mean(vm_s2))
    vm_s2_vs_early = vm_s2_mean / max(vm_early, 0.01)
    crown = float(rf["crown_ratio"]) if ("crown_ratio" in rf) else float(vf_s1[-1] / max(float(np.max(vf_s1)), 1e-9))
    if vm_early >= cfg["early_vm_thresh"] and vm_s2_vs_early < cfg["min_s2_vs_early"] and crown >= cfg["min_crown_early"]:
        return {"passed": False, "reason": "beat1_straight_s1_early_vm"}

    idx_vmin_s2 = int(np.argmin(vf_s2[:-1])) if len(vf_s2) > 1 else 0
    if idx_vmin_s2 >= 3 and vf_s2[idx_vmin_s2] < 0.0:
        pre_dip = vf_s2[:idx_vmin_s2]
        for a in range(len(pre_dip) - 1):
            for b in range(a + 1, len(pre_dip)):
                gain = float(pre_dip[b] - pre_dip[a])
                if gain >= 0.085 and pre_dip[b] >= 0.14 and (b - a >= 2 or a >= 1):
                    return {"passed": False, "reason": "beat2_mid_pullback_rally"}

    vm_tv = float(np.sum(np.abs(np.diff(vm_w))))
    vm_net = float(np.max(vm_w) - np.min(vm_w))
    eta_vm = vm_net / max(vm_tv, 1e-6)
    retr = float(p_fm.get("retrace_ratio", 0.5))
    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    if (retr >= 0.85 or neg_s2 >= 6) and eta_vm < cfg["min_eta_vm_tri"]:
        return {"passed": False, "reason": "beat2_triangle_s_osc_vm"}

    if float(vm_s2[-1]) < cfg["min_end_ratio"] * vm_s2_mean:
        return {"passed": False, "reason": "beat3_vm_stall_at_turn"}

    return {"passed": True, "reason": "ok"}


def _t2_eval_mid_slow_carrier(
    ctx: Dict[str, Any], t0: int, tpk: int, j: int, side: int, m: int, s: int
) -> Dict[str, Any]:
    cfg = _CARRIER_CFG["all12"]
    closes, atr, seg = ctx["closes"], ctx["atr"], ctx["seg_lens"]
    scale_s = float(s) / 35.0
    h_s = max(1, int(round(float(s) / 35.0)))

    def gms(k: int) -> float:
        if k < s - 1 or seg[k] < s or atr[k] <= 1e-12:
            return float("nan")
        return _exact_gap_atr(closes, m, s, side, k, atr[k])

    def vs(k: int) -> float:
        if k < s + h_s or seg[k] < s + h_s or atr[k] <= 1e-12:
            return float("nan")
        return _exact_ma_diff_h(closes, s, side, k, h_s) * scale_s / float(atr[k])

    g_t0 = gms(t0)
    g_tpk = gms(tpk)
    g_j = gms(j)

    vs_s2_valid = [vs(k) for k in range(tpk, j + 1) if math.isfinite(vs(k))]
    vs_end = vs(j)
    vs_s2 = float(np.mean(vs_s2_valid)) if vs_s2_valid else float("nan")
    dg_s2 = (g_j - g_tpk) if (math.isfinite(g_j) and math.isfinite(g_tpk)) else float("nan")

    if math.isfinite(g_t0) and g_t0 > cfg["max_gms_t0"]:
        return {"passed": False, "reason": "carrier:ms_overextended_t0"}
    if not math.isfinite(g_j) or g_j < cfg["min_gms_j"]:
        return {"passed": False, "reason": "carrier:ms_gap_low_j"}
    if math.isfinite(dg_s2) and dg_s2 < cfg["min_dg_ms_s2"]:
        return {"passed": False, "reason": "carrier:ms_corridor_shrunk_s2"}
    if not math.isfinite(vs_s2) or vs_s2 < cfg["min_vs_s2"]:
        return {"passed": False, "reason": "carrier:slow_counter_s2"}
    if not math.isfinite(vs_end) or vs_end < cfg["min_vs_end"]:
        return {"passed": False, "reason": "carrier:slow_not_curving_end"}
    return {"passed": True, "reason": "ok"}


def evaluate_track2_b5(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35
) -> Dict[str, Any]:
    """Exact Run 185b `b5_all12_fms_carrier` evaluation for `(10, 20, 35)` and `(5, 10, 20)`."""
    if f > 10:
        raise ValueError(f"Track2 engine supports small/standard scales f<=10 (got f={f})")

    rm_single = _eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    if not rm_single.get("passed", False):
        return {"passed": False, "p_fm": None}
    rf_single = _t2_eval_smooth_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None)
    if not rf_single.get("passed", False):
        return {"passed": False, "p_fm": None}

    p_fm = _t2_eval_pair_allow_climb(ctx, j, side, f=f, m=m)
    if not p_fm.get("passed", False):
        return {"passed": False, "p_fm": None}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = _eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier="all12")
    if not rm_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rf_w = _t2_eval_smooth_allow_climb(
        ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, retr_hint=float(p_fm["retrace_ratio"])
    )
    if not rf_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rc_w = _t2_eval_relvel_damping(ctx, t0, tpk, j, side, f=f, m=m)
    if not rc_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rb_w = _t2_eval_four_beat(ctx, t0, tpk, j, side, f=f, m=m, p_fm=p_fm, rf=rf_w)
    if not rb_w.get("passed", False):
        return {"passed": False, "p_fm": None}

    # Turn quality floor (Run 185b)
    vf_now = _exact_ma_diff_h(ctx["closes"], f, side, j, 1) * (float(f) / 10.0) / max(float(ctx["atr"][j]), 1e-9)
    if float(p_fm["retrace_ratio"]) < _T2_QUALITY_CFG["premature_min_retr"] and vf_now < _T2_QUALITY_CFG["premature_min_vf_atr"]:
        return {"passed": False, "p_fm": None}

    carrier = _t2_eval_mid_slow_carrier(ctx, t0, tpk, j, side, m=m, s=s)
    if not carrier.get("passed", False):
        return {"passed": False, "p_fm": None}

    return {"passed": True, "p_fm": p_fm}


# =====================================================================
# 5. Public Unified API: Bar-Level Evaluator & Causal Dual-Track Scan
# =====================================================================


def evaluate_bar_dual_track(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35
) -> Dict[str, Any]:
    """Evaluate Track 1 (B4 + optional AP1 5-rules) and Track 2 (b5) at bar `(j, side)`."""
    t1 = evaluate_track1_b4(ctx, j, side, f=f, m=m)
    t1_ok = bool(t1["passed"])
    t1_ap1_ok = False
    ap1_rejects: List[str] = []
    if t1_ok:
        t1_ap1_ok, ap1_rejects = check_ap1_5rules_on_b4(ctx, j, side, f, m, t1["gold6_res"])

    t2 = evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
    t2_ok = bool(t2["passed"])

    return {
        "track1_b4": t1_ok,
        "track1_b4_ap1": t1_ap1_ok,
        "track1_p_fm": t1["p_fm"],
        "track2_b5": t2_ok,
        "track2_p_fm": t2["p_fm"],
        "ap1_rejects": ap1_rejects,
    }


def scan_series_dual_track(
    ctx: Dict[str, Any],
    scale_key: str = "10_20_35",
    min_j: int = 0,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Strictly causal ascending scan returning independent wave-deduped hit lists for:
      - `track1_b4`:     Track 1 SteadyAccel B4
      - `track1_b4_ap1`: Track 1 SteadyAccel B4 + AP1 5-rules (independent first-hit dedup)
      - `track2_b5`:     Track 2 FMS Carrier b5 (exact ascending first-hit per `(t0, side)`)
    """
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key}; expected one of {tuple(SCALES.keys())}")
    f, m, s = SCALES[scale_key]
    n = int(ctx["n"])

    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)

    out: Dict[str, List[Dict[str, Any]]] = {
        "track1_b4": [],
        "track1_b4_ap1": [],
        "track2_b5": [],
    }
    seen_t1: set[Tuple[int, int]] = set()
    seen_t1_ap1: set[Tuple[int, int]] = set()
    seen_t2: set[Tuple[int, int]] = set()

    for j in range(loop_lo, n):
        for side in (1, -1):
            if j >= t1_start:
                t1 = evaluate_track1_b4(ctx, j, side, f=f, m=m)
                if t1["passed"]:
                    p_fm = t1["p_fm"]
                    t0_u = int(p_fm["t0"])
                    tp_u = int(p_fm["t_pk"])
                    wk1 = (side, t0_u)
                    if wk1 not in seen_t1:
                        seen_t1.add(wk1)
                        out["track1_b4"].append({
                            "j": int(j),
                            "side": int(side),
                            "t0": t0_u,
                            "t_pk": tp_u,
                            "track": "Track1_B4",
                            "scale": scale_key,
                        })
                    ap1_ok, _ = check_ap1_5rules_on_b4(ctx, j, side, f, m, t1["gold6_res"])
                    if ap1_ok and wk1 not in seen_t1_ap1:
                        seen_t1_ap1.add(wk1)
                        out["track1_b4_ap1"].append({
                            "j": int(j),
                            "side": int(side),
                            "t0": t0_u,
                            "t_pk": tp_u,
                            "track": "Track1_B4_AP1",
                            "scale": scale_key,
                        })

            if j >= t2_start:
                t2 = evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
                if t2["passed"]:
                    p_fm2 = t2["p_fm"]
                    t0_2 = int(p_fm2["t0"])
                    tp_2 = int(p_fm2["t_pk"])
                    wk2 = (t0_2, side)
                    if wk2 not in seen_t2:
                        seen_t2.add(wk2)
                        out["track2_b5"].append({
                            "j": int(j),
                            "side": int(side),
                            "t0": t0_2,
                            "t_pk": tp_2,
                            "track": "Track2_b5",
                            "scale": scale_key,
                        })

    return out
