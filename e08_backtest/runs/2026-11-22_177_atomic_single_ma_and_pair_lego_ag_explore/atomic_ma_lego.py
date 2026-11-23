#!/usr/bin/env python3
"""
Run 177: Parameterized Atomic Single-MA Strategies + Composable Pair-Relation Lego Blocks
========================================================================================
Strict D-59 zero-P&L pattern-recognition architecture.

Core Architecture (per ZPJ 2026-11-22 decomposition insight):
  Layer 1 — Atomic Single-MA Strategies (each reads ONLY 1 moving average + ATR14):
    1. `eval_single_ma_steady(ctx, j, side, p=20, ...)`
       Detects whether single MA(p) is in a steady, uninterrupted trend advance
       without post-peak stalls, mid-wave wobbles, or dead-flat kinks.
       Parameter `p` can be swapped freely across {10, 20, 35, 60, 120}.
    2. `eval_single_ma_scurve(ctx, j, side, p=10, role="fast", ...)`
       Detects whether single MA(p) forms a clean S-curve:
       Stage 1 single-peak climb -> Stage 2 smooth deceleration (rounded or flat S-bend,
       no 3-ripple thin strip or double-wave oscillation) -> Stage 3 first turn at `j`
       (or leading early hook for `role="ultrafast"`).
       Parameter `p` can be swapped freely across {3, 5, 10, 20, 35, 60}.

  Layer 2 — Triple Single-MA Sequential Resonance:
    `eval_triple_single_ma_resonance(ctx, j, side, u=5, f=10, m=20, ...)`
    Combines three pure single-MA strategies firing in sequence:
      `SingleSCurve(u, "ultrafast")` -> `SingleSCurve(f, "fast")` -> `SingleSteady(m)`.

  Layer 3 — Pluggable Two-MA Pair-Relation Lego Blocks:
    `eval_pair_relation(ctx, j, side, p1, p2, mode=..., **kwargs)`
    Supports composable pair-relation blocks:
      - `mode="fast_mid_scurve"`: `Pair(f, m)` bounded onset duration & tension/convergence.
      - `mode="mid_slow_onset"`: `Pair(m, s)` Wave-1 onset identity (`g_{m,s}(t0) <= 0.05 ATR` -> `>= 0.18 ATR`).
      - `mode="ultrafast_slow_pocket"`: `Pair(u, s)` elastic pocket floor (`min_s2 g_{u,s} >= 0.10 ATR`).
      - `mode="macro_backdrop"`: `Pair(p_inner, p_outer)` macro classification (`MacroAligned` / `MacroTurning` / `CounterMacroReversal`).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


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
    """Strictly causal ATR(14) with early-segment causal mean fallback (no backward fill)."""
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
        if dt <= 0 or dt > max_gap:
            seg_lens[i] = 1
        else:
            seg_lens[i] = seg_lens[i - 1] + 1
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


def eval_single_ma_steady(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 20,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Atomic Single-MA Strategy 1: Steady advancing trajectory of single MA(p).
    Reads ONLY `smas[p]` and `atr14`; `p` can be swapped across {10, 20, 35, 60, 120}.
    """
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 20.0
    min_b = max(4, int(round(7 * scale)))
    max_b = max(12, int(round(23 * scale)))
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
        return {
            "passed": False,
            "reason": "not_steady_advancing",
            "steady_len": steady_len,
            "v_now": round(v_now, 3),
        }

    t_start = (
        window_t0 + 1
        if window_t0 is not None
        else max(p + 1, j - min(max(steady_len - 1, win_8), max_b))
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
            v_s1 = np.array(
                [_vel_at(ma, atr, side, x) for x in range(t_start, window_tpk + 1)],
                dtype=np.float64,
            )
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

        if drop_after >= 0.075 and keep_ratio < 0.575:
            idx_min_after = idx_pk + int(np.argmin(v_all[idx_pk:]))
            pre_pk_keep = 1.0
            if idx_pk >= 2:
                run_m = 0.0
                for val in v_all[: idx_pk + 1]:
                    run_m = max(run_m, float(val))
                    if run_m > 0.08:
                        pre_pk_keep = min(pre_pk_keep, float(val) / run_m)
            # Smooth-deceleration exception (e.g. S-0659, LEGO_10):
            # rock-steady S1 rise, post-peak floor stays >= 0.060 (3-bar chord >= 0.090),
            # and trough occurs only in final pullback window (not mid-wave).
            tail_allow = max(4, int(round(5 * scale)))
            smooth_decel_ok = (
                pre_pk_keep >= 0.73
                and float(np.mean(v_all[: max(idx_pk + 1, half_len)])) >= 0.18
                and v_min_after >= 0.060
                and min_v3_after >= 0.090
                and idx_min_after >= len(v_all) - tail_allow
            )
            if not smooth_decel_ok:
                return {
                    "passed": False,
                    "reason": f"stall_after_peak(keep={keep_ratio:.2f})",
                    "steady_len": steady_len,
                    "keep_ratio": round(keep_ratio, 3),
                }

        max_dv = float(np.max(np.diff(v_all))) if len(v_all) > 1 else 0.0
        if keep_ratio < 0.95 and len(v_s1) >= 6 and s1_mean < 0.035 and max_dv > 0.16:
            return {
                "passed": False,
                "reason": "dead_flat_s1_then_kink",
                "steady_len": steady_len,
                "keep_ratio": round(keep_ratio, 3),
            }

    is_onset_age = min_b <= steady_len <= max_b
    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "is_onset_age": bool(is_onset_age),
        "steady_len": int(steady_len),
        "keep_ratio": round(keep_ratio, 3),
        "v_now": round(v_now, 3),
        "v_mean_recent": round(float(np.mean(v_rec)), 3),
    }


def eval_single_ma_scurve(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 10,
    role: str = "fast",
    window_t0: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Atomic Single-MA Strategy 2: Single MA(p) S-curve shape.
    Reads ONLY `smas[p]` and `atr14`; `p` can be swapped across {3, 5, 10, 20, 35, 60}.
    `role="fast"` expects first turn at bar `j`; `role="ultrafast"` allows early lead hook.
    """
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p not in smas:
        return {"passed": False, "reason": f"missing_ma_{p}"}
    ma = smas[p]
    scale = p / 10.0
    max_lb = max(7, int(round(18 * scale))) if role == "fast" else max(7, int(round(16 * (p / 5.0))))
    if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
        return {"passed": False, "reason": "warmup"}

    w_start = max(2, window_t0 + 1) if window_t0 is not None else max(2, j - max_lb)
    if (j - w_start) < 4:
        w_start = max(2, j - max_lb)

    v_win = [_vel_at(ma, atr, side, k) for k in range(w_start, j + 1)]
    min_pk_lag = 2
    if len(v_win) <= min_pk_lag + 2:
        return {"passed": False, "reason": "window_too_short"}

    idx_vmax = int(np.argmax(v_win[:-min_pk_lag]))
    v_max = v_win[idx_vmax]
    t_vmax = w_start + idx_vmax

    if v_max < (0.14 if role == "ultrafast" else 0.23):
        return {"passed": False, "reason": "weak_phase1_climb", "v_max": round(v_max, 3)}

    after_slice = v_win[idx_vmax + 1 : -1]
    if not after_slice:
        return {"passed": False, "reason": "no_phase2"}
    idx_vmin = idx_vmax + 1 + int(np.argmin(after_slice))
    v_min = v_win[idx_vmin]
    t_vmin = w_start + idx_vmin
    vel_ratio = v_min / max(v_max, 1e-6)

    if role == "ultrafast":
        if v_min > 0.01:
            return {"passed": False, "reason": "u_no_dip", "v_min": round(v_min, 3)}
        if not (1 <= (j - t_vmin) <= max(6, int(round(9 * (p / 5.0))))):
            return {"passed": False, "reason": "u_valley_lag"}
        if v_win[-1] <= 0.02:
            return {"passed": False, "reason": "u_not_rising_at_j"}
    else:
        if not (-0.50 <= vel_ratio <= 0.08):
            return {"passed": False, "reason": "f_invalid_vel_ratio", "vel_ratio": round(vel_ratio, 3)}

        # Anti 3-ripple thin strip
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

        # Anti Stage-2 double-wave oscillation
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
        if not (v_now > v_prev and v_now >= -0.02 and (v_now - v_min) >= 0.035):
            return {"passed": False, "reason": "f_not_turning_at_j"}
        if min(v_prev, v_prev2) > 0.125 or (v_prev > 0.09 and v_prev2 > 0.01 and v_prev > v_prev2):
            return {"passed": False, "reason": "f_already_resumed"}

    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "role": role,
        "t_vmax": int(t_vmax),
        "t_vmin": int(t_vmin),
        "v_max": round(v_max, 3),
        "v_min": round(v_min, 3),
        "vel_ratio": round(vel_ratio, 3),
        "v_now": round(v_win[-1], 3),
    }


def eval_triple_single_ma_resonance(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    u: int = 5,
    f: int = 10,
    m: int = 20,
    require_onset_age: bool = True,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Layer 2 — Sequential Resonance of Three Independent Single-MA Atomic Strategies:
      1) `SingleSteady(m)` -> mid line steady advance (and onset age check)
      2) `SingleSCurve(f, "fast")` -> fast line clean S-curve turning at `j`
      3) `SingleSCurve(u, "ultrafast")` -> ultra-fast line dipped & turned ahead of or with `f`
    """
    rm = eval_single_ma_steady(ctx, j, side, p=m, window_t0=window_t0, window_tpk=window_tpk)
    if not rm["passed"] or (require_onset_age and not rm["is_onset_age"]):
        return {
            "passed": False,
            "failed_at": f"MA{m}_Steady",
            "reason": rm.get("reason", "age_out_of_onset"),
            "rm": rm,
        }
    rf = eval_single_ma_scurve(ctx, j, side, p=f, role="fast", window_t0=window_t0)
    if not rf["passed"]:
        return {"passed": False, "failed_at": f"MA{f}_SCurve", "reason": rf["reason"], "rm": rm, "rf": rf}

    ru = eval_single_ma_scurve(ctx, j, side, p=u, role="ultrafast", window_t0=window_t0)
    if not ru["passed"]:
        return {
            "passed": False,
            "failed_at": f"MA{u}_SCurve",
            "reason": ru["reason"],
            "rm": rm,
            "rf": rf,
            "ru": ru,
        }

    # Sequential turn constraint: ultra-fast valley precedes or aligns (+1 bar) with fast valley
    if ru["t_vmin"] > rf["t_vmin"] + 1:
        return {
            "passed": False,
            "failed_at": "Triple_Sequential_Order",
            "reason": "u_turned_after_f",
            "rm": rm,
            "rf": rf,
            "ru": ru,
        }

    return {"passed": True, "reason": "ok", "rm": rm, "rf": rf, "ru": ru}


def _eval_pair_fast_mid_scurve(ctx: Dict[str, Any], j: int, side: int, f: int, m: int) -> Dict[str, Any]:
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if f not in smas or m not in smas:
        return {"passed": False, "reason": "missing_columns"}
    ma_f, ma_m = smas[f], smas[m]
    max_tot = m + 2
    w_start = max(m + 1, j - max_tot)
    if j < m + 3 or int(seg_lens[j]) < m + 3 or not math.isfinite(ma_m[w_start - 1]):
        return {"passed": False, "reason": "warmup"}

    g_fm_win = [_gap_at(ma_f, ma_m, atr, side, k) for k in range(w_start, j + 1)]
    rel_pk = int(np.argmax(g_fm_win[:-1]))
    t_pk = w_start + rel_pk
    pk_g = g_fm_win[rel_pk]

    t0 = t_pk
    max_back = max(2, j - (m + 4))
    while t0 > max_back and _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        t0 -= 1
    if _gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        return {"passed": False, "reason": "old_wave_no_cross"}

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1, max_s1, max_s2, min_tot = max(2, f // 2 - 1), f + 2, f + 1, max(3, f // 2 + 1)
    if not (min_s1 <= s1_len <= max_s1 and 1 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return {"passed": False, "reason": "onset_time_out_of_bounds", "s1_len": s1_len, "s2_len": s2_len}

    min_pk = 0.85 if f <= 5 else 0.98
    min_g_s2 = min(_gap_at(ma_f, ma_m, atr, side, k) for k in range(t_pk, j + 1))
    g_now = _gap_at(ma_f, ma_m, atr, side, j)
    if pk_g < min_pk or min_g_s2 < -0.25 or g_now > 0.92 * pk_g:
        return {"passed": False, "reason": "gap_tension_or_retrace_invalid"}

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
    }


def _eval_pair_mid_slow_onset(
    ctx: Dict[str, Any], j: int, side: int, m: int, s: int, t0: int
) -> Dict[str, Any]:
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if m not in smas or s not in smas:
        return {"passed": False, "reason": "missing_columns"}
    ma_m, ma_s = smas[m], smas[s]
    if int(seg_lens[j]) < s + 1 or not math.isfinite(ma_s[j]) or not math.isfinite(ma_s[j - 1]):
        return {"passed": False, "reason": "insufficient_history"}

    g_ms_t0 = (
        _gap_at(ma_m, ma_s, atr, side, t0)
        if int(seg_lens[t0]) >= s and math.isfinite(ma_s[t0])
        else np.nan
    )
    g_ms_j = _gap_at(ma_m, ma_s, atr, side, j)
    v_s_j = _vel_at(ma_s, atr, side, j)

    if math.isnan(g_ms_t0):
        if g_ms_j > 0.85:
            return {"passed": False, "reason": "nan_t0_corridor_already_wide", "g_ms_j": round(g_ms_j, 3)}
    elif g_ms_t0 > 0.05:
        return {"passed": False, "reason": "not_wave1_onset", "g_ms_t0": round(g_ms_t0, 3)}

    dg_ms = g_ms_j - (g_ms_t0 if not math.isnan(g_ms_t0) else 0.0)
    if g_ms_j < 0.18 or dg_ms < 0.22 or v_s_j < 0.035:
        return {"passed": False, "reason": "corridor_not_expanding", "g_ms_j": round(g_ms_j, 3), "v_s_j": round(v_s_j, 3)}

    return {
        "passed": True,
        "reason": "ok",
        "pair": f"MA{m}-MA{s}",
        "g_ms_t0": None if math.isnan(g_ms_t0) else round(g_ms_t0, 3),
        "g_ms_j": round(g_ms_j, 3),
        "dg_ms": round(dg_ms, 3),
        "v_s_j": round(v_s_j, 3),
    }


def _eval_pair_ultrafast_slow_pocket(
    ctx: Dict[str, Any], j: int, side: int, u: int, s: int, t_pk: int
) -> Dict[str, Any]:
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if u not in smas or s not in smas:
        return {"passed": False, "reason": "missing_columns"}
    ma_u, ma_s = smas[u], smas[s]
    if int(seg_lens[j]) < s + 1 or not math.isfinite(ma_s[j]):
        return {"passed": False, "reason": "insufficient_history"}

    g_us_s2 = [_gap_at(ma_u, ma_s, atr, side, k) for k in range(t_pk, j + 1) if math.isfinite(ma_s[k])]
    if not g_us_s2:
        return {"passed": False, "reason": "no_corridor_overlap"}
    min_g = min(g_us_s2)
    now_g = _gap_at(ma_u, ma_s, atr, side, j)
    if min_g < 0.10 or now_g < 0.25:
        return {"passed": False, "reason": "pocket_breached", "min_g": round(min_g, 3), "now_g": round(now_g, 3)}

    return {"passed": True, "reason": "ok", "pair": f"MA{u}-MA{s}", "min_g_s2": round(min_g, 3), "now_g": round(now_g, 3)}


def _eval_pair_macro_backdrop(
    ctx: Dict[str, Any], j: int, side: int, p_inner: int, p_outer: int, filter_mode: str = "classify_all"
) -> Dict[str, Any]:
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p_inner not in smas or p_outer not in smas or int(seg_lens[j]) < p_outer + 2 or not math.isfinite(smas[p_outer][j]):
        passed = filter_mode != "strict_aligned"
        return {
            "passed": passed,
            "pair": f"MA{p_inner}-MA{p_outer}",
            "regime": "InsufficientHistory",
            "gap_atr": None,
            "v_outer": None,
        }

    ma_in, ma_out = smas[p_inner], smas[p_outer]
    gap_io = _gap_at(ma_in, ma_out, atr, side, j)
    v_out = _vel_at(ma_out, atr, side, j)

    if gap_io > 0.0 and v_out >= 0.0:
        regime = "MacroAligned"
    elif gap_io > 0.0:
        regime = "MacroTurning"
    else:
        regime = "CounterMacroReversal"

    if filter_mode == "strict_aligned":
        passed = regime == "MacroAligned"
    elif filter_mode == "require_above_outer":
        passed = gap_io > 0.0
    else:
        passed = True

    return {
        "passed": bool(passed),
        "pair": f"MA{p_inner}-MA{p_outer}",
        "regime": regime,
        "gap_atr": round(gap_io, 3),
        "v_outer": round(v_out, 3),
    }


def eval_pair_relation(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p1: int,
    p2: int,
    mode: str,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Layer 3 — Unified Two-MA Pair-Relation Lego Block Dispatcher.
    Modes:
      - "fast_mid_scurve": e.g. Pair(10, 20)
      - "mid_slow_onset": e.g. Pair(20, 35) (requires `t0`)
      - "ultrafast_slow_pocket": e.g. Pair(5, 35) (requires `t_pk`)
      - "macro_backdrop": e.g. Pair(20, 60), Pair(35, 60), Pair(50, 60)
    """
    if mode == "fast_mid_scurve":
        return _eval_pair_fast_mid_scurve(ctx, j, side, f=p1, m=p2)
    if mode == "mid_slow_onset":
        return _eval_pair_mid_slow_onset(ctx, j, side, m=p1, s=p2, t0=int(kwargs["t0"]))
    if mode == "ultrafast_slow_pocket":
        return _eval_pair_ultrafast_slow_pocket(ctx, j, side, u=p1, s=p2, t_pk=int(kwargs["t_pk"]))
    if mode == "macro_backdrop":
        return _eval_pair_macro_backdrop(
            ctx, j, side, p_inner=p1, p_outer=p2, filter_mode=str(kwargs.get("filter_mode", "classify_all"))
        )
    raise ValueError(f"Unknown pair relation mode: {mode}")


def evaluate_atomic_lego_pipeline(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    scale: Tuple[int, int, int, int] = (5, 10, 20, 35),
) -> Dict[str, Any]:
    """
    Evaluate progressive stages of the Atomic Single-MA + Pair-Relation Lego pipeline at bar `j`.
    Returns granular pass flags for funnel & ablation analysis:
      - `l1_steady_m`: SingleSteady(m)
      - `l2_plus_scurve_f`: + SingleSCurve(f)
      - `l3_triple_single_ma`: + SingleSCurve(u) + sequential order
      - `l4_plus_pair_fm`: + Pair(f, m) bounded onset & window-exact SingleSteady/SingleSCurve
      - `l5_plus_pair_ms_us`: + Pair(m, s) Wave-1 onset & Pair(u, s) elastic pocket
      - `l6_macro_aligned`: + Pair(s, 60) & Pair(50, 60) macro aligned
    """
    u, f, m, s = scale
    out: Dict[str, Any] = {
        "l1_steady_m": False,
        "l2_plus_scurve_f": False,
        "l3_triple_single_ma": False,
        "l4_plus_pair_fm": False,
        "l5_plus_pair_ms_us": False,
        "l6_macro_aligned": False,
        "scale": scale,
    }

    rm = eval_single_ma_steady(ctx, j, side, p=m)
    out["rm"] = rm
    if not rm["passed"] or not rm["is_onset_age"]:
        out["failed_at"] = f"L1_Steady_{m}"
        return out
    out["l1_steady_m"] = True

    rf = eval_single_ma_scurve(ctx, j, side, p=f, role="fast")
    out["rf"] = rf
    if not rf["passed"]:
        out["failed_at"] = f"L2_SCurve_{f}"
        return out
    out["l2_plus_scurve_f"] = True

    ru = eval_single_ma_scurve(ctx, j, side, p=u, role="ultrafast")
    out["ru"] = ru
    if not ru["passed"] or ru["t_vmin"] > rf["t_vmin"] + 1:
        out["failed_at"] = f"L3_Triple_{u}_{f}_{m}"
        return out
    out["l3_triple_single_ma"] = True

    p_fm = eval_pair_relation(ctx, j, side, f, m, mode="fast_mid_scurve")
    out["p_fm"] = p_fm
    if not p_fm["passed"]:
        out["failed_at"] = f"L4_Pair_{f}_{m}"
        return out

    t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
    rm_win = eval_single_ma_steady(ctx, j, side, p=m, window_t0=t0, window_tpk=t_pk)
    rf_win = eval_single_ma_scurve(ctx, j, side, p=f, role="fast", window_t0=t0)
    out["rm_win"] = rm_win
    out["rf_win"] = rf_win
    if not rm_win["passed"] or not rf_win["passed"]:
        out["failed_at"] = "L4_WindowStrict"
        return out
    out["l4_plus_pair_fm"] = True

    # Layer 5: Pair(m, s) + Pair(u, s) (graceful if s is not yet warmed up at j, e.g. new 2d listing)
    p_ms = eval_pair_relation(ctx, j, side, m, s, mode="mid_slow_onset", t0=t0)
    p_us = eval_pair_relation(ctx, j, side, u, s, mode="ultrafast_slow_pocket", t_pk=t_pk)
    out["p_ms"] = p_ms
    out["p_us"] = p_us

    s_available = int(ctx["seg_lens"][j]) >= s + 1 and math.isfinite(ctx["smas"][s][j])
    if s_available and (not p_ms["passed"] or not p_us["passed"]):
        out["failed_at"] = f"L5_Pair_{m}_{s}_or_{u}_{s}"
        return out
    out["l5_plus_pair_ms_us"] = True

    # Layer 6: Macro backdrop tags Pair(20,60), Pair(35,60), Pair(50,60)
    p_20_60 = eval_pair_relation(ctx, j, side, m, 60, mode="macro_backdrop")
    p_35_60 = eval_pair_relation(ctx, j, side, s, 60, mode="macro_backdrop")
    p_50_60 = eval_pair_relation(ctx, j, side, 50, 60, mode="macro_backdrop")
    out["p_20_60"] = p_20_60
    out["p_35_60"] = p_35_60
    out["p_50_60"] = p_50_60
    out["l6_macro_aligned"] = bool(
        p_35_60["regime"] == "MacroAligned" and p_50_60["regime"] in ("MacroAligned", "MacroTurning")
    )
    out["failed_at"] = "PASS"
    return out


def scan_series_atomic_lego(
    ctx: Dict[str, Any],
    scale: Tuple[int, int, int, int] = (5, 10, 20, 35),
    min_j: int = 0,
    dedup_waves: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Strictly causal scan over bars `[start_j, n)` tracking progressive funnel hits.
    """
    u, f, m, s = scale
    n = ctx["n"]
    keys = (
        "L1_Steady_M",
        "L2_Plus_SCurve_F",
        "L3_Triple_SingleMA",
        "L4_Plus_Pair_FM",
        "L5_Plus_Pair_MS_US",
        "L6_MacroAligned",
    )
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    seen_wave: Dict[str, set] = {k: set() for k in keys}

    start_j = max(m + f + 2, int(min_j))
    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_atomic_lego_pipeline(ctx, j, side, scale=scale)
            if not res["l1_steady_m"]:
                continue

            # Wave key per stage: use t0 for Pair stages, or t_vmax_f / steady start for single-line stages
            w_single = (side, int(j - res["rm"]["steady_len"]))
            w_pair = (side, int(res["p_fm"]["t0"])) if res.get("p_fm", {}).get("passed") else w_single

            stages = (
                ("L1_Steady_M", res["l1_steady_m"], w_single),
                ("L2_Plus_SCurve_F", res["l2_plus_scurve_f"], (side, int(res.get("rf", {}).get("t_vmax", j)))),
                ("L3_Triple_SingleMA", res["l3_triple_single_ma"], (side, int(res.get("rf", {}).get("t_vmax", j)))),
                ("L4_Plus_Pair_FM", res["l4_plus_pair_fm"], w_pair),
                ("L5_Plus_Pair_MS_US", res["l5_plus_pair_ms_us"], w_pair),
                ("L6_MacroAligned", res["l6_macro_aligned"], w_pair),
            )
            for k_name, flag, wkey in stages:
                if not flag:
                    continue
                if not dedup_waves or wkey not in seen_wave[k_name]:
                    seen_wave[k_name].add(wkey)
                    out[k_name].append({"j": int(j), "side": int(side), **res})

    return out
