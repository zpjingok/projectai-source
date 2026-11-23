#!/usr/bin/env python3
"""
Run 179: Pure Two-Line Foundation Lego Block (`SingleSteady(m) + SingleSCurve(f) + Pair(f, m)`)
=================================================================================================
Strict D-59 zero-P&L pattern-recognition module. Pure OHLC + causal SMA + ATR(14) only.

Decouples the foundational `(f, m)` onset pattern (default `(10, 20)`, swappable to `(5, 10)`,
`(20, 35)`, etc.) from optional `MA5` lead hooks and optional `MA20-35` carrier gates so that
clean setups where slow lines already aligned (`STR-V2-0012/S-0494`) or `MA5` turns 1 bar later
are preserved without distortion.

Two explicit foundation quality tiers (shared code path via `_TIER_CFG`):
  - `"all12"`  (`B3_All12_Pure_FM`): accommodates both classic rounded crowns and compact/late-decel
    variants (`S-0628`, `S-0005`, `S-0659`, `S-0476`, `S-0623`), plus `S-0494`.
  - `"gold6"`  (`B4_Gold6_Crown_FM`): tightens around the 6 prototype `MA10-20` S-curve benchmarks
    (`S-0584, S-0622, S-0060, S-0393, S-0654, S-0494`) with unimodal Stage 2 contraction,
    genuine negative dip (`vel_ratio <= -0.025`), and uninterrupted `MA20` advance.
  - `B5_Gold6_StrictMonotonicS1`: further requires `min_dg_s1 >= -0.002` and `max_dg_s2_pre <= 0.022`
    for high-purity review queue export.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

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


def compute_sma_causal(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    """Strictly causal SMA with gap reset (NaN when seg_lens[i] < period)."""
    n = len(closes)
    out = np.full(n, np.nan, dtype=np.float64)
    if period <= 0 or n < period:
        return out
    csum = np.cumsum(closes, dtype=np.float64)
    out[period - 1 :] = (csum[period - 1 :] - np.concatenate(([0.0], csum[: n - period]))) / float(period)
    out[seg_lens < period] = np.nan
    return out


def compute_atr14_causal(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, seg_lens: np.ndarray, period: int = 14
) -> np.ndarray:
    """Strictly causal ATR(14) with early-segment causal mean fallback (no future lookahead)."""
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


def compute_segment_lengths(times: np.ndarray, tf_sec: int) -> np.ndarray:
    """Compute continuous bar count since start or large gap (> 10 days)."""
    n = len(times)
    seg_lens = np.ones(n, dtype=np.int32)
    max_gap = max(10 * 86400, tf_sec * 60)
    for i in range(1, n):
        dt = int(times[i]) - int(times[i - 1])
        seg_lens[i] = 1 if (dt <= 0 or dt > max_gap) else (seg_lens[i - 1] + 1)
    return seg_lens


def precompute_ma_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120),
) -> Dict[str, Any]:
    """Precompute strictly causal SMAs and ATR(14) arrays."""
    seg_lens = compute_segment_lengths(times, tf_sec)
    smas = {int(p): compute_sma_causal(closes, int(p), seg_lens) for p in periods}
    atr = compute_atr14_causal(highs, lows, closes, seg_lens, 14)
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


def _vel_at(arr: np.ndarray, atr: np.ndarray, side: int, k: int) -> float:
    return float(side * (arr[k] - arr[k - 1]) / max(atr[k], 1e-9))


def _gap_at(arr_a: np.ndarray, arr_b: np.ndarray, atr: np.ndarray, side: int, k: int) -> float:
    return float(side * (arr_a[k] - arr_b[k]) / max(atr[k], 1e-9))


def eval_single_ma_steady_pure(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 20,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """
    Atomic Single-MA Steady Advance Block: reads ONLY `smas[p]` and `atr14`.
    Parameter `p` can be swapped freely across {10, 20, 35, 60, 120}.
    """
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


def eval_single_ma_scurve_pure(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 10,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """
    Atomic Single-MA S-Curve Block: reads ONLY `smas[p]` and `atr14`.
    Parameter `p` can be swapped freely across {5, 10, 20, 35, 60}.
    """
    cfg = _TIER_CFG[tier]
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 10.0
    max_lb = max(7, int(round(18 * scale)))
    if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
        return {"passed": False, "reason": "warmup"}

    w_start = max(2, window_t0 + 1) if window_t0 is not None else max(2, j - max_lb)
    if (j - w_start) < 4:
        w_start = max(2, j - max_lb)

    v_win = [_vel_at(ma, atr, side, k) for k in range(w_start, j + 1)]
    if len(v_win) <= 4:
        return {"passed": False, "reason": "window_too_short"}

    idx_vmax = int(np.argmax(v_win[:-2]))
    v_max = v_win[idx_vmax]
    t_vmax = w_start + idx_vmax
    if v_max < 0.23:
        return {"passed": False, "reason": "weak_phase1_climb", "v_max": round(v_max, 3)}

    after_slice = v_win[idx_vmax + 1 : -1]
    if not after_slice:
        return {"passed": False, "reason": "no_phase2"}
    idx_vmin = idx_vmax + 1 + int(np.argmin(after_slice))
    v_min = v_win[idx_vmin]
    t_vmin = w_start + idx_vmin
    vel_ratio = v_min / max(v_max, 1e-6)

    if not (cfg["min_vel_ratio"] <= vel_ratio <= cfg["max_vel_ratio"]):
        return {"passed": False, "reason": "f_invalid_vel_ratio", "vel_ratio": round(vel_ratio, 3)}

    # Anti 3-ripple thin strip (threshold matches atomic_ma_lego.py)
    peaks_cnt = 0
    in_high = False
    for val in v_win[:-1]:
        if not in_high and val >= 0.19:
            peaks_cnt += 1
            in_high = True
        elif in_high and val <= 0.145:
            in_high = False
    if peaks_cnt >= 3:
        return {"passed": False, "reason": "f_3ripples_thin_strip"}

    # Anti Stage-2 double-wave oscillation (from atomic_ma_lego.py)
    p2_vals = v_win[idx_vmax + 1 : -1]
    if len(p2_vals) >= 4:
        for a in range(len(p2_vals) - 2):
            if p2_vals[a] <= 0.085:
                for b in range(a + 1, len(p2_vals) - 1):
                    if p2_vals[b] >= 0.16 and min(p2_vals[b + 1 :]) <= 0.02:
                        return {"passed": False, "reason": "f_s2_double_wave"}

    max_v_lag = max(3, int(round(4 * scale)))
    if (j - t_vmin) > max_v_lag:
        return {"passed": False, "reason": "f_valley_too_old"}

    v_now, v_prev, v_prev2 = v_win[-1], v_win[-2], v_win[-3]
    if not (v_now > v_prev and v_now >= cfg["min_vf_j"] and (v_now - v_min) >= 0.035):
        return {"passed": False, "reason": "f_not_turning_at_j"}
    if min(v_prev, v_prev2) > 0.125 or (v_prev > 0.09 and v_prev2 > 0.01 and v_prev > v_prev2):
        return {"passed": False, "reason": "f_already_resumed"}

    if window_t0 is not None and window_tpk is not None:
        vf_s1 = [_vel_at(ma, atr, side, x) for x in range(window_t0 + 1, window_tpk + 1)]
        vf_s2 = [_vel_at(ma, atr, side, x) for x in range(window_tpk + 1, j + 1)]
        if not vf_s1 or not vf_s2:
            return {"passed": False, "reason": "empty_segments"}
        min_vf_s1_mid = min(vf_s1[1:-1]) if len(vf_s1) > 2 else min(vf_s1)
        if (
            max(vf_s1) < cfg["min_vf_s1_max"]
            or float(np.mean(vf_s1)) < cfg["min_vf_s1_mean"]
            or min_vf_s1_mid < cfg["min_vf_s1_mid"]
        ):
            return {"passed": False, "reason": "vf_s1_mid_dip_or_weak"}
        if min(vf_s2) > cfg["max_vf_s2_min"]:
            return {"passed": False, "reason": "vf_s2_no_crown"}

    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "t_vmax": int(t_vmax),
        "t_vmin": int(t_vmin),
        "v_max": round(v_max, 3),
        "v_min": round(v_min, 3),
        "vel_ratio": round(vel_ratio, 3),
        "v_now": round(v_now, 3),
    }


def eval_pair_fast_mid_pure(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """
    Two-Line Pair-Relation Lego Block: pure `Pair(f, m)` onset timing & unimodal bell check.
    """
    cfg = _TIER_CFG[tier]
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
        return {"passed": False, "reason": f"onset_time_out({s1_len},{s2_len},{tot_len})"}

    min_pk = 0.85 if f <= 5 else 0.98
    if not (min_pk <= pk_g <= cfg["max_pk_g"]):
        return {"passed": False, "reason": "pk_gap_out", "pk_g": round(pk_g, 3)}

    g_s1 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t0, t_pk + 1)]
    g_s2 = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(t_pk, j + 1)]
    min_dg_s1 = float(np.min(np.diff(g_s1))) if len(g_s1) > 1 else 0.0
    max_dg_s2_pre = float(np.max(np.diff(g_s2)[:-1])) if len(g_s2) > 2 else 0.0
    min_g_s2 = min(g_s2)
    g_now = g_s2[-1]
    retr = (pk_g - min_g_s2) / max(pk_g, 1e-6)

    if min_dg_s1 < cfg["min_dg_s1"] or max_dg_s2_pre > cfg["max_dg_s2_pre"]:
        return {"passed": False, "reason": "non_unimodal_gap", "min_dg_s1": round(min_dg_s1, 3), "max_dg_s2_pre": round(max_dg_s2_pre, 3)}
    if min_g_s2 < cfg["min_g_s2"] or retr < cfg["min_retrace"] or g_now > cfg["max_g_now_ratio"] * pk_g:
        return {"passed": False, "reason": "retrace_depth_invalid", "retr": round(retr, 3)}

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
        "pk_g": round(pk_g, 3),
        "min_g_s2": round(min_g_s2, 3),
        "g_now": round(g_now, 3),
        "retrace_ratio": round(retr, 3),
        "min_dg_s1": round(min_dg_s1, 3),
        "max_dg_s2_pre": round(max_dg_s2_pre, 3),
        "strict_monotonic_s1": bool(min_dg_s1 >= -0.002 and max_dg_s2_pre <= 0.022),
    }


def _eval_macro_tag(ctx: Dict[str, Any], j: int, side: int, p_in: int, p_out: int) -> str:
    """Descriptive macro corridor regime tag ONLY (never rejects candidates)."""
    smas, seg_lens = ctx["smas"], ctx["seg_lens"]
    if p_in not in smas or p_out not in smas or int(seg_lens[j]) < p_out + 2:
        return "InsufficientHistory"
    a, b = smas[p_in], smas[p_out]
    if not (math.isfinite(a[j]) and math.isfinite(b[j]) and math.isfinite(b[j - 1])):
        return "InsufficientHistory"
    gap_io = side * (a[j] - b[j])
    v_out = side * (b[j] - b[j - 1])
    if gap_io > 0.0 and v_out >= 0.0:
        return "MacroAligned"
    if gap_io > 0.0:
        return "MacroTurning"
    return "CounterMacroReversal"


def _check_windowed_tier(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str) -> Dict[str, Any]:
    p_fm = eval_pair_fast_mid_pure(ctx, j, side, f=f, m=m, tier=tier)
    if not p_fm["passed"]:
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, t_pk = p_fm["t0"], p_fm["t_pk"]
    rm_w = eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=t_pk, tier=tier)
    if not rm_w["passed"]:
        return {"passed": False, "reason": f"steady_m:{rm_w['reason']}", "p_fm": p_fm, "rm": rm_w}
    rf_w = eval_single_ma_scurve_pure(ctx, j, side, p=f, window_t0=t0, window_tpk=t_pk, tier=tier)
    if not rf_w["passed"]:
        return {"passed": False, "reason": f"scurve_f:{rf_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}

    ma_f, ma_m, atr = ctx["smas"][f], ctx["smas"][m], ctx["atr"]
    vf_s1 = [_vel_at(ma_f, atr, side, x) for x in range(t0 + 1, t_pk + 1)]
    vf_s2 = [_vel_at(ma_f, atr, side, x) for x in range(t_pk + 1, j + 1)]
    vm_s2 = [_vel_at(ma_m, atr, side, x) for x in range(t_pk + 1, j + 1)]
    vf_drop = max(vf_s1) - min(vf_s2)
    vm_drop = max(vm_s2) - min(vm_s2)
    if vm_drop > _TIER_CFG[tier]["max_role_drop_ratio"] * vf_drop:
        return {"passed": False, "reason": "role_lock", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}
    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}


def evaluate_pure_ma_foundation(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
) -> Dict[str, Any]:
    """
    Evaluate pure 2-line foundation pipeline progressively at bar `j`:
      - `b1_steady_m`: SingleSteady(m)
      - `b2_plus_scurve_f`: + SingleSCurve(f)
      - `b3_all12_pure_fm`: + window-exact All12 tier Pair(f, m)
      - `b4_gold6_crown_fm`: + Gold6_Crown tier Pair(f, m)
      - `b5_gold6_strict_s1`: + strict monotonic Stage 1 & smooth Stage 2 (`min_dg_s1 >= -0.002`, `max_dg_s2_pre <= 0.022`)
    """
    out: Dict[str, Any] = {
        "b1_steady_m": False,
        "b2_plus_scurve_f": False,
        "b3_all12_pure_fm": False,
        "b4_gold6_crown_fm": False,
        "b5_gold6_strict_s1": False,
        "scale_fm": (f, m),
    }

    rm_single = eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    out["rm_single"] = rm_single
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        out["failed_at"] = f"B1_Steady_{m}"
        return out
    out["b1_steady_m"] = True

    rf_single = eval_single_ma_scurve_pure(ctx, j, side, p=f, tier="all12")
    out["rf_single"] = rf_single
    if not rf_single["passed"]:
        out["failed_at"] = f"B2_SCurve_{f}"
        return out
    out["b2_plus_scurve_f"] = True

    r_all12 = _check_windowed_tier(ctx, j, side, f, m, tier="all12")
    out["all12_res"] = r_all12
    if not r_all12["passed"]:
        out["failed_at"] = f"B3_All12_{f}_{m}"
        return out
    out["b3_all12_pure_fm"] = True
    out["rm"] = r_all12["rm"]
    out["rf"] = r_all12["rf"]
    out["p_fm"] = r_all12["p_fm"]

    r_gold6 = _check_windowed_tier(ctx, j, side, f, m, tier="gold6")
    out["gold6_res"] = r_gold6
    if r_gold6["passed"]:
        out["b4_gold6_crown_fm"] = True
        out["rm"] = r_gold6["rm"]
        out["rf"] = r_gold6["rf"]
        out["p_fm"] = r_gold6["p_fm"]
        if r_gold6["p_fm"]["strict_monotonic_s1"]:
            out["b5_gold6_strict_s1"] = True

    out["macro_20_35"] = _eval_macro_tag(ctx, j, side, m, 35)
    out["macro_35_60"] = _eval_macro_tag(ctx, j, side, 35, 60)
    out["macro_50_60"] = _eval_macro_tag(ctx, j, side, 50, 60)
    out["failed_at"] = "PASS_GOLD6" if out["b4_gold6_crown_fm"] else "PASS_ALL12"
    return out


def scan_series_pure_foundation(
    ctx: Dict[str, Any],
    f: int = 10,
    m: int = 20,
    min_j: int = 0,
    dedup_waves: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """Strictly causal scan over `[start_j, n)` returning wave-deduped stage hits."""
    n = ctx["n"]
    keys = (
        "B1_Steady_M",
        "B2_Plus_SCurve_F",
        "B3_All12_Pure_FM",
        "B4_Gold6_Crown_FM",
        "B5_Gold6_StrictMonotonicS1",
    )
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    seen_wave: Dict[str, set] = {k: set() for k in keys}

    start_j = max(m + f + 2, int(min_j))
    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_pure_ma_foundation(ctx, j, side, f=f, m=m)
            if not res["b1_steady_m"]:
                continue

            w_single = (side, int(j - res["rm_single"]["steady_len"]))
            w_f = (side, int(res["rf_single"]["t_vmax"])) if res.get("b2_plus_scurve_f") else w_single
            w_pair_all = (side, int(res["all12_res"]["p_fm"]["t0"])) if res.get("b3_all12_pure_fm") else w_f
            w_pair_gold = (side, int(res["gold6_res"]["p_fm"]["t0"])) if res.get("b4_gold6_crown_fm") else w_pair_all

            stages = (
                ("B1_Steady_M", res["b1_steady_m"], w_single),
                ("B2_Plus_SCurve_F", res["b2_plus_scurve_f"], w_f),
                ("B3_All12_Pure_FM", res["b3_all12_pure_fm"], w_pair_all),
                ("B4_Gold6_Crown_FM", res["b4_gold6_crown_fm"], w_pair_gold),
                ("B5_Gold6_StrictMonotonicS1", res["b5_gold6_strict_s1"], w_pair_gold),
            )
            for k_name, flag, wkey in stages:
                if not flag:
                    continue
                if not dedup_waves or wkey not in seen_wave[k_name]:
                    seen_wave[k_name].add(wkey)
                    out[k_name].append({"j": int(j), "side": int(side), **res})

    return out
