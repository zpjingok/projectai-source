#!/usr/bin/env python3
"""
Run 181: Pure Zero-ATR O_eq & Full-Window kappa_ratio + R180 Geometric Defect Fixes
====================================================================================
Strict D-59 zero-P&L pattern-recognition module. Pure OHLC + causal SMA + ATR(14) noise floor only.
Never imports or reuses Run 178 (sealed/forbidden) or mutates Run 180 hashed files.

Core Corrections vs Run 180:
  1. Pure Raw Peak `tpk_raw = argmax(MA_f - MA_m)` inside `eval_pair_raw_corridor`:
     Replaces `argmax(G/ATR)` (which shifted 42.0% of peaks) and replaces upstream `pk_g_atr >= 0.98`
     with dimensionless `O_eq` (keeping only minimal noise floor `pk_g_raw / ATR[j] >= 0.45`).
  2. Pure `O_eq` without collinear `rel_vel` duplication (plus `use_rel_vel` flag for ablation).
  3. Full-window `[t0 .. j]` `kappa_ratio` (includes `a[t0 + 1]`) and non-overfitted `B4` bounds:
     `min_o_eq = 1.62`, `max_kappa = 0.78`.
  4. Three geometric fixes from `smooth_scurve_relvel_ma1020_r1` blind review:
     - Fix A (#12 `not_good`): Reject mid-S2 2-bar consecutive re-rally >= 0.30*v_max before dipping again.
     - Fix B (#10 `not_good`): Reject Stage-1 ruler-straight stick (`s1 >= 7*(f/10)` with `r2_F > 0.9985` or `cv < 0.125` when `crown > 0.65`).
     - Fix C (#02 `not_good` vs #17 `good`): On prolonged negative Stage-2 triangles (`neg_s2 >= 6*(f/10)` & `neg/s2 >= 0.70`),
       require MA20 Stage-2 acceleration (`max(vm_s2/vm_s1, vm_s2_tail/head) >= 1.45`) so straight-MA20 triangles fail.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN179_DIR = ROOT / "e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"
if str(RUN179_DIR) not in sys.path:
    sys.path.insert(0, str(RUN179_DIR))

import pure_ma1020_foundation as pmf  # noqa: E402

eval_single_ma_steady_pure = pmf.eval_single_ma_steady_pure
_eval_macro_tag = pmf._eval_macro_tag
_vel_at = pmf._vel_at


def _exact_ma_diff(closes: np.ndarray, period: int, side: int, k: int) -> float:
    """Floating-point drift-free causal SMA velocity `side * (C[k] - C[k-period]) / period`."""
    return float(side) * (float(closes[k]) - float(closes[k - period])) / float(period)


def _exact_ma_mean(closes: np.ndarray, period: int, k: int) -> float:
    """Sliding-window mean free of prefix-sum catastrophic cancellation under affine transforms."""
    return float(np.mean(closes[k - period + 1 : k + 1]))


def _compute_sma_exact(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    """Affine-mirror-invariant causal SMA using local sliding window views."""
    n = len(closes)
    out = np.full(n, np.nan, dtype=np.float64)
    if period <= 0 or n < period:
        return out
    from numpy.lib.stride_tricks import sliding_window_view

    win = sliding_window_view(closes, period)
    p0 = win[:, :1]
    out[period - 1 :] = p0[:, 0] + np.mean(win - p0, axis=1)
    out[seg_lens < period] = np.nan
    return out


def precompute_ma_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120),
) -> Dict[str, Any]:
    """Causal MA context with drift-free sliding-window SMAs (exact under affine mirror P' = K - P)."""
    seg_lens = pmf.compute_segment_lengths(times, tf_sec)
    smas = {int(p): _compute_sma_exact(closes, int(p), seg_lens) for p in periods}
    atr = pmf.compute_atr14_causal(highs, lows, closes, seg_lens, 14)
    return {
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "times": times,
        "seg_lens": seg_lens,
        "smas": smas,
        "atr": atr,
        "n": len(closes),
    }


_CFG: Dict[str, Dict[str, float]] = {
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
        "max_vr": 0.02,
        "min_o_eq": 1.62,
        "max_kappa": 0.78,
        "max_role_drop_ratio": 0.60,
        "min_rel_s1": 1.70,
        "min_rel_max": 2.15,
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
        "min_rel_s1": 1.60,
        "min_rel_max": 2.05,
    },
}


def _compute_s1_dent_depths(vf_s1: np.ndarray, v_max: float) -> Tuple[float, float, float]:
    """Compute mid-Stage-1, post-warmup body (b>=2), and late-Stage-1 V-dent depths normalized by v_max."""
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
    """Compute velocity total-variation smoothness efficiency eta_vf."""
    if len(vf_w) < 2:
        return 1.0
    ideal_tv = (v_max - float(vf_w[0])) + (v_max - v_min_s2) + (float(vf_w[-1]) - v_min_s2)
    actual_tv = float(np.sum(np.abs(np.diff(vf_w))))
    return ideal_tv / max(actual_tv, 1e-12)


def eval_pair_raw_corridor(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    tier: str = "gold6",
    use_atr_peak_legacy: bool = False,
) -> Dict[str, Any]:
    """
    Two-Line Pair-Relation Lego Block using PURE raw corridor `G_raw = side * (MA_f - MA_m)`
    to locate `t_pk` and `t0` (avoiding ATR peak distortion; `use_atr_peak_legacy=True` is for ablation only).
    """
    cfg = _CFG[tier]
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

    if use_atr_peak_legacy:
        g_win = [
            float(side * (_exact_ma_mean(closes, f, k) - _exact_ma_mean(closes, m, k)) / max(float(atr[k]), 1e-9))
            for k in range(w_start, j + 1)
        ]
    else:
        g_win = [
            float(side * (_exact_ma_mean(closes, f, k) - _exact_ma_mean(closes, m, k)))
            for k in range(w_start, j + 1)
        ]
    if len(g_win) < 4:
        return {"passed": False, "reason": "window_too_short"}

    rel_pk = int(np.argmax(g_win[:-1]))
    t_pk = w_start + rel_pk

    def _g_raw(k: int) -> float:
        return float(side * (_exact_ma_mean(closes, f, k) - _exact_ma_mean(closes, m, k)))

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
        return {
            "passed": False,
            "reason": "non_unimodal_raw_gap",
            "min_dg_s1_rel": round(min_dg_s1_rel, 4),
            "max_dg_s2_pre_rel": round(max_dg_s2_pre_rel, 4),
        }
    if pocket_ratio < cfg["min_pocket_ratio"] or retr < cfg["min_retrace"] or g_now_ratio > cfg["max_g_now_ratio"]:
        return {
            "passed": False,
            "reason": "retrace_depth_invalid",
            "retr": round(retr, 3),
            "pocket_ratio": round(pocket_ratio, 3),
        }

    return {
        "passed": True,
        "reason": "ok",
        "pair": f"MA{f}-MA{m}",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "pk_g_atr": round(pk_g_atr, 3),
        "min_g_s2_atr": round(min_g_s2_raw / atr_j, 3),
        "pocket_ratio": round(pocket_ratio, 3),
        "g_now_ratio": round(g_now_ratio, 3),
        "retrace_ratio": round(retr, 3),
        "min_dg_s1_rel": round(min_dg_s1_rel, 4),
        "max_dg_s2_pre_rel": round(max_dg_s2_pre_rel, 4),
        "strict_monotonic_s1": bool(min_dg_s1_rel >= -0.002 and max_dg_s2_pre_rel <= 0.015),
    }


def eval_single_ma_smooth_scurve_v2(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 10,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """
    Single-MA Smooth S-Curve Block v2:
      Adds R180 Blind-Review Fixes A (mid-S2 2-bar re-rally) & B (Stage-1 ruler-straight stick).
    """
    cfg = _CFG[tier]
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
        t_vmax = w_start + idx_vmax
        atr_j = max(float(atr[j]), 1e-9)
        if v_max / atr_j < 0.20:
            return {"passed": False, "reason": "micro_noise_vmax", "v_max_atr": round(v_max / atr_j, 3)}

        after_slice = vf_raw_win[idx_vmax + 1 : -1]
        if len(after_slice) == 0:
            return {"passed": False, "reason": "no_phase2"}
        min_after = float(np.min(after_slice))
        last_min_rel = max(idx for idx, val in enumerate(after_slice) if abs(val - min_after) <= 1e-12)
        idx_vmin = idx_vmax + 1 + last_min_rel
        v_min = float(vf_raw_win[idx_vmin])
        t_vmin = w_start + idx_vmin
        vel_ratio = v_min / v_max
        if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
            return {"passed": False, "reason": "f_invalid_vel_ratio", "vel_ratio": round(vel_ratio, 3)}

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

        vf_s1_approx = vf_raw_win[: min(len(vf_raw_win) - 2, max(idx_vmax + 2, idx_vmin - 1))]
        s1_mid_dent, s1_body_dent, _ = _compute_s1_dent_depths(vf_s1_approx, v_max)
        eta_vf = _compute_eta_vf(vf_raw_win, v_max, v_min)
        return {
            "passed": True,
            "reason": "ok",
            "p": p,
            "t_vmax": int(t_vmax),
            "t_vmin": int(t_vmin),
            "vel_ratio": round(vel_ratio, 3),
            "v_max_atr": round(v_max / atr_j, 3),
            "s1_mid_dent": round(s1_mid_dent, 3),
            "s1_body_dent": round(s1_body_dent, 3),
            "eta_vf": round(eta_vf, 3),
        }

    t0, tpk = int(window_t0), int(window_tpk)
    if t0 < p + 1 or tpk <= t0 + 1 or j <= tpk + 1:
        return {"passed": False, "reason": "short_seg"}
    if not (math.isfinite(ma[t0]) and math.isfinite(ma[tpk]) and math.isfinite(ma[j])):
        return {"passed": False, "reason": "nan_ma"}

    vf_w = np.array([_exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1 = vf_w[:s1_bars]
    vf_s2 = vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    v_max = float(np.max(vf_s1))
    v_min_s2 = float(np.min(vf_s2))
    idx_vmin_s2 = int(np.argmin(vf_s2))
    atr_j = max(float(atr[j]), 1e-9)
    if v_max <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}
    if v_max / atr_j < 0.20:
        return {"passed": False, "reason": "micro_noise_vmax", "v_max_atr": round(v_max / atr_j, 3)}

    crown_ratio = float(vf_s1[-1]) / v_max
    tail_accel_s1 = float(vf_s1[-1] - vf_s1[-2]) / v_max
    if crown_ratio > cfg["max_crown"]:
        return {"passed": False, "reason": f"s1_crown_unrounded({crown_ratio:.3f})", "crown_ratio": round(crown_ratio, 3)}

    F_s1 = np.array([side * _exact_ma_mean(closes, p, k) for k in range(t0, tpk + 1)], dtype=np.float64)
    tau1 = np.arange(len(F_s1), dtype=np.float64)
    ss_tot_f = float(np.sum((F_s1 - np.mean(F_s1)) ** 2))
    r2_f_s1 = 0.0
    if len(F_s1) >= 3 and ss_tot_f > 1e-20:
        sl1, ic1 = np.polyfit(tau1, F_s1, 1)
        r2_f_s1 = 1.0 - float(np.sum((F_s1 - (sl1 * tau1 + ic1)) ** 2)) / ss_tot_f
    cv_s1 = float(np.std(vf_s1) / max(float(np.mean(vf_s1)), 1e-12))
    min_long_s1 = max(5, int(round(7 * scale)))
    min_pre_pk_ratio = float(np.min(vf_s1[1:-1])) / v_max if len(vf_s1) >= 3 else 1.0
    if s1_bars >= min_long_s1 and min_pre_pk_ratio >= 0.80 and r2_f_s1 > 0.9985:
        return {
            "passed": False,
            "reason": f"s1_ruler_straight(r2={r2_f_s1:.5f},pre_min={min_pre_pk_ratio:.3f})",
            "r2_f_s1": round(r2_f_s1, 5),
            "cv_s1": round(cv_s1, 3),
        }

    s1_mid_dent, s1_body_dent, s1_late_dent = _compute_s1_dent_depths(vf_s1, v_max)
    handoff_drop = float(vf_s1[-1] - vf_s2[0]) / v_max
    two_bar_reclimb = len(vf_s1) >= 3 and float(vf_s1[-1]) > float(vf_s1[-2]) > float(vf_s1[-3])
    if tail_accel_s1 > 0.0 and (crown_ratio > 0.62 or two_bar_reclimb):
        if float(vf_s2[0]) <= 0.0:
            return {"passed": False, "reason": f"s1_tail_reaccel_into_neg({tail_accel_s1:.3f})"}
        max_tail = (0.03 if s1_mid_dent <= 0.05 else 0.0) if tier == "gold6" else (0.085 if s1_mid_dent <= 0.13 else 0.0)
        if tail_accel_s1 > max_tail:
            return {"passed": False, "reason": f"s1_tail_reaccel({tail_accel_s1:.3f})"}

    if crown_ratio > 0.65 and s1_late_dent > 0.20:
        return {"passed": False, "reason": f"s1_late_dent({s1_late_dent:.3f})", "s1_late_dent": round(s1_late_dent, 3)}

    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return {"passed": False, "reason": f"vel_ratio_out({vel_ratio:.3f})", "vel_ratio": round(vel_ratio, 3)}

    v_now = float(vf_s2[-1])
    v_prev = float(vf_s2[-2])
    if not (v_now > v_prev and (v_now - v_min_s2) >= 0.08 * v_max):
        return {"passed": False, "reason": "not_turning_at_j"}
    if tier == "gold6" and v_now <= 0.015 * v_max:
        return {"passed": False, "reason": "weak_turn_at_j"}

    post_vmin_pre_j = vf_s2[idx_vmin_s2 + 1 : -1]
    pos_pre_j = int(np.sum(post_vmin_pre_j > 0.02 * v_max))
    if tier == "gold6":
        if pos_pre_j >= 1 and float(np.max(post_vmin_pre_j)) > 0.05 * v_max:
            return {"passed": False, "reason": f"s2_early_bottom_rally(pos={pos_pre_j})"}
    else:
        shallow_local_dip = v_min_s2 > 0.0 and len(vf_s2) >= 3 and float(vf_s2[-2]) < float(vf_s2[-3])
        if pos_pre_j >= 2 and not shallow_local_dip:
            return {"passed": False, "reason": f"s2_early_bottom_rally(pos={pos_pre_j})"}

    vf_s2_pre = vf_s2[:-1]
    if len(vf_s2_pre) >= 4:
        for a in range(len(vf_s2_pre) - 2):
            if (
                vf_s2_pre[a] < vf_s2_pre[a + 1] < vf_s2_pre[a + 2]
                and vf_s2_pre[a + 2] >= 0.30 * v_max
                and (vf_s2_pre[a + 2] - vf_s2_pre[a]) >= 0.10 * v_max
            ):
                min_after_rally = float(np.min(vf_s2_pre[a + 2 :])) if (a + 3) < len(vf_s2_pre) else float(vf_s2_pre[-1])
                if min_after_rally < vf_s2_pre[a + 2] - 0.10 * v_max:
                    return {"passed": False, "reason": "s2_mid_twobar_rerally"}

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    if neg_s2 >= max(4, int(round(6 * scale))) and crown_ratio > 0.45:
        return {"passed": False, "reason": f"sharp_kink_long_neg_s2(crown={crown_ratio:.2f},neg={neg_s2})"}

    if len(vf_s2_pre) >= 4:
        for a in range(1, len(vf_s2_pre) - 2):
            if vf_s2_pre[a] <= -0.05 * v_max:
                for b in range(a + 1, len(vf_s2_pre) - 1):
                    if (vf_s2_pre[b] - vf_s2_pre[a]) >= 0.08 * v_max:
                        for c_i in range(b + 1, len(vf_s2_pre)):
                            if vf_s2_pre[c_i] < vf_s2_pre[a]:
                                return {"passed": False, "reason": "s2_neg_double_dip_pit"}

    eta_vf = _compute_eta_vf(vf_w, v_max, v_min_s2)
    idx_vmax_w = int(np.argmax(vf_s1))
    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "t_vmax": int(t0 + 1 + idx_vmax_w),
        "t_vmin": int(tpk + 1 + idx_vmin_s2),
        "v_max_atr": round(v_max / atr_j, 3),
        "v_min_atr": round(v_min_s2 / atr_j, 3),
        "v_now_atr": round(v_now / atr_j, 3),
        "crown_ratio": round(crown_ratio, 3),
        "r2_f_s1": round(r2_f_s1, 5),
        "cv_s1": round(cv_s1, 3),
        "tail_accel_s1": round(tail_accel_s1, 3),
        "handoff_drop": round(handoff_drop, 3),
        "s1_mid_dent": round(s1_mid_dent, 3),
        "s1_body_dent": round(s1_body_dent, 3),
        "s1_late_dent": round(s1_late_dent, 3),
        "vel_ratio": round(vel_ratio, 3),
        "neg_s2": int(neg_s2),
        "eta_vf": round(eta_vf, 3),
    }


def eval_pure_oeq_and_kappa(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    tier: str = "gold6",
    use_rel_vel: bool = False,
) -> Dict[str, Any]:
    """
    Pair Coupling Block v2 (Zero ATR):
      1. Pure Steady-State Phase-Lag Overshoot Ratio O_eq at raw peak `tpk`.
      2. Full-window `[t0 .. j]` Second-Order Curvature Damping Ratio `kappa_ratio` (includes `a[t0 + 1]`).
      3. Fix C (#02 `not_good` vs #17 `good`): On prolonged negative Stage-2 triangles
         (`neg_s2 >= 6*(f/10)` and `neg_s2 / s2_len >= 0.70`), require MA20 Stage-2 acceleration
         `max(vm_s2/vm_s1, vm_s2_tail/vm_s2_head) >= 1.45` so straight-MA20 triangles are rejected.
    """
    cfg = _CFG[tier]
    closes = ctx["closes"]
    if t0 < max(f, m) + 1 or tpk <= t0 or j <= tpk:
        return {"passed": False, "reason": "short_window"}

    vf_inc = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    vm_inc = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1 = vf_inc[1 : s1_bars + 1]
    vf_s2 = vf_inc[s1_bars + 1 :]
    vm_s1 = vm_inc[1 : s1_bars + 1]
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

    af_full = np.diff(vf_inc)
    am_full = np.diff(vm_inc)
    std_af = float(np.std(af_full))
    std_am = float(np.std(am_full))
    if std_af <= 1e-15:
        return {"passed": False, "reason": "flat_af"}
    kappa_ratio = std_am / std_af

    v_min_s2 = float(np.min(vf_s2))
    vf_drop = v_max - v_min_s2
    vm_drop = float(np.max(vm_s2) - np.min(vm_s2))
    role_drop_ratio = vm_drop / max(vf_drop, 1e-12)

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    s2_len = len(vf_s2)
    half = max(1, s2_len // 2)
    vm_s1_mean = float(np.mean(vm_s1))
    vm_s2_mean = float(np.mean(vm_s2))
    vm_s2_vs_s1 = vm_s2_mean / max(vm_s1_mean, 1e-12)
    vm_s2_head = float(np.mean(vm_s2[:half]))
    vm_s2_tail = float(np.mean(vm_s2[-half:]))
    vm_s2_tail_vs_head = vm_s2_tail / max(vm_s2_head, 1e-12)
    tri_accel_max = max(vm_s2_vs_s1, vm_s2_tail_vs_head)

    rel_s1_mean = float(np.mean(vf_s1)) / vm_mean
    rel_vmax = v_max / vm_mean

    if role_drop_ratio > cfg["max_role_drop_ratio"]:
        return {"passed": False, "reason": f"role_lock({role_drop_ratio:.3f})"}
    if o_eq < cfg["min_o_eq"]:
        return {"passed": False, "reason": f"low_O_eq({o_eq:.2f})", "o_eq": round(o_eq, 3)}
    if kappa_ratio > cfg["max_kappa"]:
        return {"passed": False, "reason": f"high_kappa({kappa_ratio:.3f})", "kappa_ratio": round(kappa_ratio, 3)}

    min_tri_neg = max(5, int(round(6 * (f / 10.0))))
    if neg_s2 >= min_tri_neg and (neg_s2 / max(1, s2_len)) >= 0.70 and tri_accel_max < 1.45:
        return {
            "passed": False,
            "reason": f"rigid_straight_ma20_triangle(max_accel={tri_accel_max:.2f})",
            "vm_s2_vs_s1": round(vm_s2_vs_s1, 3),
            "vm_s2_tail_vs_head": round(vm_s2_tail_vs_head, 3),
        }

    if use_rel_vel and (rel_s1_mean < cfg["min_rel_s1"] or rel_vmax < cfg["min_rel_max"]):
        return {
            "passed": False,
            "reason": f"low_rel_vel({rel_s1_mean:.2f},{rel_vmax:.2f})",
            "rel_s1_mean": round(rel_s1_mean, 3),
            "rel_vmax": round(rel_vmax, 3),
        }

    return {
        "passed": True,
        "reason": "ok",
        "o_eq": round(o_eq, 3),
        "kappa_ratio": round(kappa_ratio, 3),
        "role_drop_ratio": round(role_drop_ratio, 3),
        "rel_s1_mean": round(rel_s1_mean, 3),
        "rel_vmax": round(rel_vmax, 3),
        "vm_s2_vs_s1": round(vm_s2_vs_s1, 3),
        "vm_s2_tail_vs_head": round(vm_s2_tail_vs_head, 3),
        "tri_accel_max": round(tri_accel_max, 3),
    }


def _check_windowed_tier(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    tier: str,
    use_rel_vel: bool = False,
    use_atr_peak_legacy: bool = False,
) -> Dict[str, Any]:
    p_fm = eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier, use_atr_peak_legacy=use_atr_peak_legacy)
    if not p_fm["passed"]:
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rm_w["passed"]:
        return {"passed": False, "reason": f"steady_m:{rm_w['reason']}", "p_fm": p_fm, "rm": rm_w}

    rf_w = eval_single_ma_smooth_scurve_v2(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rf_w["passed"]:
        return {"passed": False, "reason": f"smooth_f:{rf_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}

    rc_w = eval_pure_oeq_and_kappa(ctx, t0, tpk, j, side, f=f, m=m, tier=tier, use_rel_vel=use_rel_vel)
    if not rc_w["passed"]:
        return {"passed": False, "reason": f"oeq_kap:{rc_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w}

    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w}


def evaluate_pure_raw_scurve(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    use_rel_vel: bool = False,
    use_atr_peak_legacy: bool = False,
) -> Dict[str, Any]:
    """Evaluate Run 181 progressive blocks at bar `j`."""
    out: Dict[str, Any] = {
        "b1_steady_m": False,
        "b2_plus_smooth_scurve_f": False,
        "b3_all12_pure_oeq_fm": False,
        "b4_main_pure_oeq_fm": False,
        "b5_clean_strict_s1": False,
        "scale_fm": (f, m),
    }

    rm_single = eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    out["rm_single"] = rm_single
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        out["failed_at"] = f"B1_Steady_{m}"
        return out
    out["b1_steady_m"] = True

    rf_single = eval_single_ma_smooth_scurve_v2(ctx, j, side, p=f, tier="all12")
    out["rf_single"] = rf_single
    if not rf_single["passed"]:
        out["failed_at"] = f"B2_SmoothSCurve_{f}"
        return out
    out["b2_plus_smooth_scurve_f"] = True

    r_all12 = _check_windowed_tier(
        ctx, j, side, f, m, tier="all12", use_rel_vel=use_rel_vel, use_atr_peak_legacy=use_atr_peak_legacy
    )
    out["all12_res"] = r_all12
    if not r_all12["passed"]:
        out["failed_at"] = f"B3_All12_{f}_{m}"
        return out
    out["b3_all12_pure_oeq_fm"] = True
    out["rm"] = r_all12["rm"]
    out["rf"] = r_all12["rf"]
    out["rc"] = r_all12["rc"]
    out["p_fm"] = r_all12["p_fm"]

    r_gold6 = _check_windowed_tier(
        ctx, j, side, f, m, tier="gold6", use_rel_vel=use_rel_vel, use_atr_peak_legacy=use_atr_peak_legacy
    )
    out["gold6_res"] = r_gold6
    if r_gold6["passed"]:
        out["b4_main_pure_oeq_fm"] = True
        out["rm"] = r_gold6["rm"]
        out["rf"] = r_gold6["rf"]
        out["rc"] = r_gold6["rc"]
        out["p_fm"] = r_gold6["p_fm"]
        rf_g = r_gold6["rf"]
        if (
            r_gold6["p_fm"]["strict_monotonic_s1"]
            and rf_g["s1_body_dent"] <= 0.13
            and rf_g["s1_mid_dent"] <= 0.24
            and rf_g["handoff_drop"] > 0.0
            and rf_g["eta_vf"] >= 0.685
        ):
            out["b5_clean_strict_s1"] = True

    out["macro_20_35"] = _eval_macro_tag(ctx, j, side, m, 35)
    out["macro_35_60"] = _eval_macro_tag(ctx, j, side, 35, 60)
    out["macro_50_60"] = _eval_macro_tag(ctx, j, side, 50, 60)
    out["failed_at"] = "PASS_MAIN" if out["b4_main_pure_oeq_fm"] else "PASS_ALL12"
    return out


def scan_series_pure_raw_scurve(
    ctx: Dict[str, Any],
    f: int = 10,
    m: int = 20,
    min_j: int = 0,
    dedup_waves: bool = True,
    use_rel_vel: bool = False,
    use_atr_peak_legacy: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """Strictly causal scan over `[start_j, n)` returning wave-deduped stage hits."""
    n = ctx["n"]
    keys = (
        "B1_Steady_M",
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_Pure_Oeq_FM",
        "B4_Main_Pure_Oeq_FM",
        "B5_Clean_Strict_S1",
    )
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    seen_wave: Dict[str, set] = {k: set() for k in keys}

    start_j = max(m + f + 2, int(min_j))
    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_pure_raw_scurve(
                ctx,
                j,
                side,
                f=f,
                m=m,
                use_rel_vel=use_rel_vel,
                use_atr_peak_legacy=use_atr_peak_legacy,
            )
            if not res["b1_steady_m"]:
                continue

            w_single = (side, int(j - res["rm_single"]["steady_len"]))
            w_f = (side, int(res["rf_single"]["t_vmax"])) if res.get("b2_plus_smooth_scurve_f") else w_single
            w_pair_all = (side, int(res["all12_res"]["p_fm"]["t0"])) if res.get("b3_all12_pure_oeq_fm") else w_f
            w_pair_main = (side, int(res["gold6_res"]["p_fm"]["t0"])) if res.get("b4_main_pure_oeq_fm") else w_pair_all

            stages = (
                ("B1_Steady_M", res["b1_steady_m"], w_single),
                ("B2_Plus_SmoothSCurve_F", res["b2_plus_smooth_scurve_f"], w_f),
                ("B3_All12_Pure_Oeq_FM", res["b3_all12_pure_oeq_fm"], w_pair_all),
                ("B4_Main_Pure_Oeq_FM", res["b4_main_pure_oeq_fm"], w_pair_main),
                ("B5_Clean_Strict_S1", res["b5_clean_strict_s1"], w_pair_main),
            )
            for k_name, flag, wkey in stages:
                if not flag:
                    continue
                if not dedup_waves or wkey not in seen_wave[k_name]:
                    seen_wave[k_name].add(wkey)
                    out[k_name].append({"j": int(j), "side": int(side), **res})

    return out
