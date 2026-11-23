#!/usr/bin/env python3
"""
Modular Lego MA Blocks for Onset S-Curve Pattern Recognition (Run 176 · Strict D-59 Zero-P&L).

Core Philosophy (from ZPJ 2026-11-22 architectural reset):
  1. The essence of the onset pattern is: Fast line (f) walks an S-curve while Midline (m)
     advances steadily without wavering.
  2. Time-Scale Invariance & First-Stage Duration Law:
     - Because scaling timeframes (e.g. GFEX.lc s60m S-0584 vs 240m S-0005) scales MA periods
       proportionally, all time durations are expressed purely in units of (f, m, s) periods:
       * Stage 1 expansion duration: s1_len = t_pk - t0 <= f + 2 (around [0.4*f, 1.2*f]).
         If Stage 1 runs too long, it does NOT mean there is no trend — it simply belongs to a
         different strategy (e.g., Parallel Orbit / Late Wave Continuation), NOT this onset strategy!
       * Stage 2 pullback duration: s2_len = j - t_pk <= f + 1.
       * Total onset duration from f×m cross: total_len = j - t0 <= m + 2 (~1 midline period).
  3. Step-by-Step Composable Lego Blocks (do not cram everything into an opaque monolith):
     - Block 1 (`eval_block1_fast_slow_scurve(f, m)`):
         Pure 2-line dynamic S-curve of fast line `MA_f` relative to steady midline `MA_m`
         within the bounded onset duration window `[t0, j]`.
     - Block 2 (`eval_block2_mid_slow_onset_carrier(m, s)`):
         Layers the `MA_m × MA_s` relationship on top of Block 1: verifies that at `t0`, `MA_m`
         had NOT already been cruising far above `MA_s` (`g_{m,s}(t0) <= 0.25 ATR` — true Wave 1 onset),
         and by `j`, `MA_m` has crossed/expanded onto the trend side of `MA_s` while `MA_s` supports.
     - Block 3 (`eval_block3_ultrafast_lead_and_resonance(u, f, m, s)`):
         Layers ultra-fast `MA_u` (e.g. `MA5` for `10-20-35`): verifies `MA_u` crossed `MA_f`
         ahead of `t0` to pull `MA_f` into Stage 1, dipped during Stage 2 pullback, and re-aligned
         at Stage 3 (`u-f-m-s` 4-line resonance as in `live_monitor/dynamic_blocks/v4_engine.py`).
     - Block 4 (`eval_block4_macro_corridor(s, macro_p1, macro_p2)`):
         Classifies outer macro corridor context (`MA35-50-60`) into `TierA_WideCorridor` vs
         `TierB_FreshReversal` (diagnostic & weighting block).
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
    """Strictly causal RMA/SMA ATR(14) with early-segment causal fallback (for short 2d series like S-0476)."""
    n = len(closes)
    tr = np.zeros(n, dtype=np.float64)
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
            # exact causal 14-bar simple moving average of TR within current segment
            w_sum = float(np.sum(tr[i - period + 1 : i + 1]))
            atr[i] = max(w_sum / float(period), 1e-9)
    return atr


def compute_segment_lengths(times: np.ndarray, tf_sec: int) -> np.ndarray:
    """Compute continuous bar count since start or big session gap (matches v3/v4_engine _segment_lengths)."""
    n = len(times)
    seg_lens = np.ones(n, dtype=np.int32)
    # match v3_engine gap rule: > 10 days gap resets segment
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


def eval_block1_fast_slow_scurve(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    u: int = 5,
) -> Optional[Dict[str, Any]]:
    """
    Block 1 (Core Dynamic 2-Line S-Curve): Fast line `MA_f` (e.g. MA10) vs Slow/Mid line `MA_m` (e.g. MA20).

    Strictly enforces:
      1. Bounded Onset Time Law (scaled to f and m):
         - Find most recent f×m cross `t0` before peak `t_pk` of `g_{f,m}`.
         - Stage 1 expansion duration: `s1_len = t_pk - t0` in `[max(2, f//2 - 1), f + 2]`
           (for 10-20: `[4, 12]` bars; rejects prolonged Stage 1 trends that belong to other strategies).
         - Stage 2 pullback duration: `s2_len = j - t_pk` in `[1, f + 1]` (for 10-20: `[1, 11]` bars).
         - Total onset duration: `tot_len = j - t0` in `[max(3, f//2), m + 2]` (for 10-20: `[5, 22]` bars).
      2. Stage 1 Real Expansion:
         - Peak gap `pk_g_fm >= 0.98 ATR` (or `>= 0.85 ATR` for small scale `f=5`).
         - Peak fast-line velocity during Stage 1 `max_vf_s1 >= 0.22 ATR/bar`.
      3. Stage 2 S-Curve Morphology (Two clean sub-modes):
         - Mode A (`S_Bent_Crown`, classic rounded crown — 10/11 core samples):
             `s2_len >= 2`, fast line genuinely bends/decelerates (`min_vf_s2 <= 0.03 ATR/bar` and
             `min_vf_s2 <= 0.15 * max_vf_s1`), gap contracts (`g_fm(j) <= 0.85 * pk_g_fm`), and
             valley stays above or slightly kissing `MA_m` (`min_g_fm_s2 >= -0.25 ATR`).
         - Mode B (`Tight_Flag_U_Pullback`, unrounded strong impulse with `MA_u` pullback — e.g. S-0005):
             `s2_len <= 3`, `MA_f` keeps advancing (`min_vf_s2 > 0.03`), while ultra-fast `MA_u`
             underwent a clear deceleration/pullback (`min_vu <= 0.02` and `g_{u,f}` contracted by `>= 0.25 ATR`)
             and re-accelerates at `j`.
      4. Midline `MA_m` Steady Advance & Role Lock:
         - During Stage 2 `[t_pk, j]`, midline never reverses (`min_vm_s2 >= -0.005 ATR/bar`),
           and at trigger `j`, `vm(j) >= 0.08 ATR/bar` and `vm(j) >= 0.70 * mean_vm_s1`.
         - Role-lock curvature contrast: midline velocity drop in Stage 2 is much smaller than fast line
           velocity drop (`(max_vm - min_vm_s2) <= 0.65 * (max_vf_s1 - min_vf_s2)` for Mode A).
      5. Stage 3 Turn / Resume Trigger at `j`:
         - Fast line is turning up (`vf(j) > vf(j-1)` and `vf(j) >= -0.025 ATR/bar`), AND ultra-fast `MA_u`
           is strongly advancing (`vu(j) > 0.05 ATR/bar` and `vu(j) > vf(j)` or `vf(j) >= 0.08 ATR/bar`).
    """
    smas = ctx["smas"]
    atr = ctx["atr"]
    seg_lens = ctx["seg_lens"]
    if j < m + f + 2 or int(seg_lens[j]) < m + 2:
        return None

    ma_f = smas[f]
    ma_m = smas[m]
    ma_u = smas[u]
    if not (math.isfinite(ma_f[j]) and math.isfinite(ma_m[j]) and math.isfinite(ma_u[j]) and math.isfinite(atr[j])):
        return None

    # Helper for causal ATR-normalized gap and 1-bar velocity
    def g_fm_at(k: int) -> float:
        return float(side * (ma_f[k] - ma_m[k]) / max(atr[k], 1e-9))

    def g_uf_at(k: int) -> float:
        return float(side * (ma_u[k] - ma_f[k]) / max(atr[k], 1e-9))

    def v_p_at(arr: np.ndarray, k: int) -> float:
        return float(side * (arr[k] - arr[k - 1]) / max(atr[k], 1e-9))

    # Scan window for onset peak t_pk: bounded by max total duration (m + 2)
    max_tot = m + 2
    w_start = max(m + 1, j - max_tot)
    if not (math.isfinite(ma_f[w_start - 1]) and math.isfinite(ma_m[w_start - 1])):
        return None

    g_fm_win = [g_fm_at(k) for k in range(w_start, j + 1)]
    # Find peak of g_fm before j (or at j-1 for 1-bar flag like S-0005)
    if len(g_fm_win) < 3:
        return None
    rel_pk = int(np.argmax(g_fm_win[:-1]))
    t_pk = w_start + rel_pk
    pk_g_fm = g_fm_win[rel_pk]

    min_pk_req = 0.85 if f <= 5 else 0.98
    if pk_g_fm < min_pk_req:
        return None

    # Trace back from t_pk to find t0 (where g_fm crossed > 0, or local valley near 0 <= 0.15 ATR)
    t0 = t_pk
    max_back = max(2, j - (m + 4))
    while t0 > max_back and g_fm_at(t0 - 1) > 0.0:
        t0 -= 1

    # If g_fm was already > 0 before max_back, check if there was a near-zero reset (<= 0.12 ATR); otherwise reject as old wave!
    if g_fm_at(t0 - 1) > 0.0:
        # Look for a near-zero touch <= 0.12 ATR within [max_back, t_pk - 3]
        candidates = [k for k in range(max_back, t_pk - 2) if g_fm_at(k) <= 0.12]
        if candidates:
            t0 = candidates[-1]
        else:
            return None

    s1_len = t_pk - t0
    s2_len = j - t_pk
    tot_len = j - t0

    min_s1 = max(2, f // 2 - 1)
    max_s1 = f + 2
    max_s2 = f
    min_tot = max(3, f // 2 + 1)
    if not (min_s1 <= s1_len <= max_s1 and 1 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return None

    # Velocities across [t0, j]
    vf_s1 = [v_p_at(ma_f, k) for k in range(t0, t_pk + 1)]
    vf_s2 = [v_p_at(ma_f, k) for k in range(t_pk + 1, j + 1)]
    vm_s1 = [v_p_at(ma_m, k) for k in range(t0, t_pk + 1)]
    vm_s2 = [v_p_at(ma_m, k) for k in range(t_pk, j + 1)]
    g_fm_s2 = [g_fm_at(k) for k in range(t_pk, j + 1)]

    max_vf_s1 = max(vf_s1)
    mean_vf_s1 = float(np.mean(vf_s1))
    if max_vf_s1 < 0.22 or mean_vf_s1 < 0.16:
        return None
    # Reject Stage 1 that immediately decayed at t0 and drifted parallel for a long time (e.g. R175_#02)
    if s1_len >= 6 and int(np.argmax(vf_s1)) == 0 and float(np.mean(vf_s1[2:])) < 0.50 * max_vf_s1:
        return None
    # Reject Stage 1 with a reverse/negative dip in the middle of expansion (e.g. R176_#03, #08, #15)
    if len(vf_s1) >= 4 and min(vf_s1[1:-1]) < 0.0:
        return None

    min_vf_s2 = min(vf_s2) if vf_s2 else vf_s1[-1]
    min_g_fm_s2 = min(g_fm_s2)
    g_fm_j = g_fm_at(j)
    g_fm_prev = g_fm_at(j - 1)
    vf_j = v_p_at(ma_f, j)
    vf_prev = v_p_at(ma_f, j - 1)
    vm_j = v_p_at(ma_m, j)
    vm_prev = v_p_at(ma_m, j - 1)
    vu_j = v_p_at(ma_u, j)
    vu_prev = v_p_at(ma_u, j - 1)

    # Midline steady advance check
    min_vm_s2 = min(vm_s2)
    min_vm_s1_all = min(vm_s1) if vm_s1 else 0.0
    mean_vm_s1 = float(np.mean(vm_s1))
    mean_vm_s2 = float(np.mean(vm_s2))
    neg_vm_all = sum(1 for k in range(t0, j + 1) if v_p_at(ma_m, k) < -0.005)
    # Reject severe midline dip during S1 (< -0.05 ATR/bar, e.g. R176_#15 -0.076, #16 -0.091) or any dip in S2
    if min_vm_s2 < -0.005 or min_vm_s1_all < -0.05 or vm_j < 0.08 or neg_vm_all > 2:
        return None
    if mean_vm_s2 < 0.65 * mean_vm_s1 and vm_j < mean_vm_s1:
        return None

    # Check Mode A (Classic Rounded S-Curve) vs Mode B (Unrounded Tight Flag Pullback on MA_u)
    # Also ensure peak gap is not an already-exhausted blowoff > 2.80 ATR (e.g. R176_#05 pk=3.41 ATR)
    # and Stage 2 does not re-expand gap before j (max_dg_s2_pre <= 0.025)
    dg_fm_s2 = np.diff(g_fm_s2)
    max_dg_s2_pre = float(np.max(dg_fm_s2[:-1])) if len(dg_fm_s2) > 1 else 0.0
    min_vf_dist_j = (len(vf_s2) - int(np.argmin(vf_s2))) if vf_s2 else 1

    is_mode_a = (
        s2_len >= 2
        and pk_g_fm <= 2.80
        and min_vf_s2 <= 0.03
        and min_vf_s2 <= 0.18 * max_vf_s1
        and min_g_fm_s2 >= -0.25
        and g_fm_j <= 0.88 * pk_g_fm
        and max_dg_s2_pre <= 0.025
        and min_vf_dist_j <= 5
    )

    # Role lock for Mode A: midline velocity fluctuation in S2 must be much smaller than fast line drop
    if is_mode_a:
        vf_drop = max_vf_s1 - min_vf_s2
        vm_drop = max(vm_s2) - min_vm_s2
        if vm_drop > 0.65 * vf_drop:
            return None

    # Mode B: S-0005 style tight flag (s2_len in 1..3, MA_f stays strong >= 0.20, MA_u dipped <= 0 and re-accelerates)
    g_uf_win = [g_uf_at(k) for k in range(t0, j + 1)]
    pk_g_uf = max(g_uf_win[:-1]) if len(g_uf_win) > 1 else 0.0
    vu_recent = [v_p_at(ma_u, k) for k in range(max(t0, j - 3), j)]
    min_vu_recent = min(vu_recent) if vu_recent else 1.0
    is_mode_b = (
        not is_mode_a
        and 1 <= s2_len <= 3
        and min_vf_s2 >= 0.18
        and min_g_fm_s2 >= 0.60
        and min_vu_recent <= 0.01
        and pk_g_uf >= 1.00
        and (pk_g_uf - min(g_uf_at(j - 1), g_uf_at(j))) >= 0.35
        and vu_j >= 0.10
        and vu_j > vu_prev
        and vf_j >= vf_prev
    )

    if not (is_mode_a or is_mode_b):
        return None

    # Stage 3 Turn / Resume Trigger at j for Mode A
    if is_mode_a:
        # At bar j, fast line must be turning back up from its Stage 2 trough
        # Either vf_j > 0 and accelerating (vf_j > vf_prev), or vf_j is just crossing 0 (-0.025..0.02) while MA_u surges (vu_j >= 0.15)
        turn_ok = (
            (vf_j > 0.005 and vf_j > vf_prev and (vu_j > 0.02 or vf_j >= 0.08))
            or (vf_j >= -0.025 and vf_j > vf_prev + 0.04 and vu_j >= 0.18 and vu_j > vu_prev)
        )
        if not turn_ok:
            return None
        # Ensure we are at the bottom/turn of the pullback, not 4 bars after it already re-expanded past peak
        if g_fm_j > 0.92 * pk_g_fm:
            return None

    return {
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "mode": "ModeA_SCurve_Bent" if is_mode_a else "ModeB_TightFlag_MA5",
        "pk_g_fm": round(pk_g_fm, 3),
        "min_g_fm_s2": round(min_g_fm_s2, 3),
        "g_fm_j": round(g_fm_j, 3),
        "max_vf_s1": round(max_vf_s1, 3),
        "min_vf_s2": round(min_vf_s2, 3),
        "vf_j": round(vf_j, 3),
        "min_vm_s2": round(min_vm_s2, 3),
        "vm_j": round(vm_j, 3),
        "vu_j": round(vu_j, 3),
    }


def eval_block2_mid_slow_onset_carrier(
    ctx: Dict[str, Any],
    b1: Dict[str, Any],
    side: int,
    m: int = 20,
    s: int = 35,
) -> Optional[Dict[str, Any]]:
    """
    Block 2 (Mid-Slow `MA_m × MA_s` Onset Carrier Relationship, e.g. MA20 × MA35).

    Why this block is critical:
      In all 11 benchmark samples, at `t0` (when `MA10` crossed `MA20`), `g_{20,35}(t0)` was between
      `-1.69 ATR` and `+0.00 ATR`! By bar `j`, `g_{20,35}(j)` expanded to `+0.20 .. +2.68 ATR`,
      and `v35(j)` was positive (`+0.05 .. +0.21 ATR/bar`).
      By contrast, late-wave continuation traps have `g_{20,35}(t0) >> 0.5 ATR` or `v35(j) <= 0`.

    Conditions:
      1. True Onset Wave-1 Origin (`g_{m,s}(t0) <= 0.35 ATR`):
         At `t0`, `MA_m` was either still below `MA_s` (`g_{m,s}(t0) <= 0`) or had just freshly crossed `MA_s`
         (`<= 0.35 ATR`).
      2. Progressive Opening (`g_{m,s}(j) >= 0.18 ATR` and `Δg_{m,s} = g_{m,s}(j) - g_{m,s}(t0) >= 0.22 ATR`):
         During `[t0, j]`, `MA_m` steadily pulls away from `MA_s` onto the trend side.
      3. Slow Carrier `MA_s` Active Support at `j`:
         `v_s(j) >= 0.035 ATR/bar` and `g_{m,s}(j) >= g_{m,s}(j-1) - 0.02` (corridor is expanding or holding steady).
    """
    smas = ctx["smas"]
    atr = ctx["atr"]
    seg_lens = ctx["seg_lens"]
    j = int(b1["j"])
    t0 = int(b1["t0"])
    if j < s + 2 or int(seg_lens[j]) < s + 1:
        return None

    ma_m = smas[m]
    ma_s = smas[s]
    if not (math.isfinite(ma_m[j]) and math.isfinite(ma_s[j]) and math.isfinite(ma_s[j - 1])):
        return None

    def g_ms_at(k: int) -> float:
        if not (math.isfinite(ma_m[k]) and math.isfinite(ma_s[k])):
            return 0.0
        return float(side * (ma_m[k] - ma_s[k]) / max(atr[k], 1e-9))

    def v_s_at(k: int) -> float:
        if not (math.isfinite(ma_s[k]) and math.isfinite(ma_s[k - 1])):
            return 0.0
        return float(side * (ma_s[k] - ma_s[k - 1]) / max(atr[k], 1e-9))

    g_ms_t0 = g_ms_at(t0)
    g_ms_j = g_ms_at(j)
    g_ms_prev = g_ms_at(j - 1)
    dg_ms = g_ms_j - g_ms_t0
    vs_j = v_s_at(j)
    vs_prev = v_s_at(j - 1)

    # 1. Onset Wave-1 check: at t0, m-s gap was not already wide open
    if g_ms_t0 > 0.35:
        return None
    # 2. By trigger j, m is on the trend side of s and has opened significantly since t0
    if g_ms_j < 0.18 or dg_ms < 0.22:
        return None
    # 3. Slow line MA_s is advancing in trend direction at j
    if vs_j < 0.035:
        return None
    # m-s gap must not be collapsing at j
    if g_ms_j < g_ms_prev - 0.02 and vs_j < vs_prev:
        return None

    return {
        "g_ms_t0": round(g_ms_t0, 3),
        "g_ms_j": round(g_ms_j, 3),
        "dg_ms": round(dg_ms, 3),
        "vs_j": round(vs_j, 3),
    }


def eval_block3_ultrafast_lead_and_resonance(
    ctx: Dict[str, Any],
    b1: Dict[str, Any],
    side: int,
    u: int = 5,
    f: int = 10,
    m: int = 20,
    s: int = 35,
) -> Optional[Dict[str, Any]]:
    """
    Block 3 (Ultra-Fast `MA_u` Lead & 4-Line `u-f-m-s` Resonance, e.g. MA5 × MA10 / MA35).

    Captures the user's observation:
      "往往是 ma5 先穿 ma10 然后拉起来，然后 ma10 快线和 ma20 拉开进入第一阶段，
       然后再出圆头回调，然后第三阶段结束" + 4-line `5-10-20-35` resonance.

    Conditions:
      1. Stage 1 Ultra-Fast Lead (`t_u_cross` leads `t0`):
         Trace back `g_{u,f} > 0` before `t_pk`: `MA_u` crossed `MA_f` at or before `t0`
         (`lead_bars = t0 - t_u_cross` in `[0, f]`) and reached a Stage 1 expansion `pk_g_uf >= 0.55 ATR`.
      2. Stage 2 Ultra-Fast Pullback / Nostrils (`min_g_uf_s2 <= 0.25 * pk_g_uf` and `min_vu_s2 <= 0.01`):
         During Stage 2, `MA_u` decelerated (`min_vu_s2 <= 0.01`) and closed its gap with `MA_f`
         (either dipping below `MA_f` into the `f-m` corridor or pinching close), while staying above `MA_s`
         (`min_g_us_s2 > 0`).
      3. Stage 3 Re-Expansion / 4-Line Resonance:
         At `j`, `g_{u,f}(j) > g_{u,f}(j-1)` (or `vu(j) > 0` with `MA3` leading `MA5`), and all carrier
         lines `MA_m, MA_s` are advancing in trend direction.
    """
    smas = ctx["smas"]
    atr = ctx["atr"]
    j = int(b1["j"])
    t0 = int(b1["t0"])
    t_pk = int(b1["t_pk"])

    ma_3 = smas.get(3)
    ma_u = smas[u]
    ma_f = smas[f]
    ma_s = smas[s]

    def g_pair(a: np.ndarray, b: np.ndarray, k: int) -> float:
        return float(side * (a[k] - b[k]) / max(atr[k], 1e-9))

    def v_at(a: np.ndarray, k: int) -> float:
        return float(side * (a[k] - a[k - 1]) / max(atr[k], 1e-9))

    # Find when MA_u crossed MA_f before t_pk
    t_u_cross = t0
    while t_u_cross > max(2, t0 - f - 2) and g_pair(ma_u, ma_f, t_u_cross - 1) > 0.0:
        t_u_cross -= 1
    lead_bars = t0 - t_u_cross

    g_uf_s1 = [g_pair(ma_u, ma_f, k) for k in range(t_u_cross, t_pk + 1)]
    pk_g_uf = max(g_uf_s1) if g_uf_s1 else 0.0
    if pk_g_uf < 0.55:
        return None

    # Peak of MA_u-MA_f should occur at or before t_pk (fast line leads slow line)
    t_pk_uf = t_u_cross + int(np.argmax(g_uf_s1))
    if t_pk_uf > t_pk + 1:
        return None

    # Stage 2 pullback of MA_u
    s2_start = min(t_pk_uf + 1, t_pk)
    vu_s2 = [v_at(ma_u, k) for k in range(s2_start, j + 1)]
    g_uf_s2 = [g_pair(ma_u, ma_f, k) for k in range(s2_start, j + 1)]
    g_us_s2 = [g_pair(ma_u, ma_s, k) for k in range(t_pk, j + 1) if math.isfinite(ma_s[k])]

    min_vu_s2 = min(vu_s2) if vu_s2 else 0.0
    min_g_uf_s2 = min(g_uf_s2) if g_uf_s2 else 0.0
    min_g_us_s2 = min(g_us_s2) if g_us_s2 else 0.0

    if min_vu_s2 > 0.01:
        return None
    if min_g_uf_s2 > 0.55 * pk_g_uf:
        return None
    # MA_u must not collapse deeply below MA_s during Stage 2
    if min_g_us_s2 < -0.15:
        return None

    # Stage 3 re-acceleration at j
    g_uf_j = g_pair(ma_u, ma_f, j)
    g_uf_prev = g_pair(ma_u, ma_f, j - 1)
    vu_j = v_at(ma_u, j)
    v3_j = v_at(ma_3, j) if ma_3 is not None and math.isfinite(ma_3[j]) else vu_j

    if not (g_uf_j > g_uf_prev - 0.02 or (v3_j > 0.08 and vu_j > 0.0)):
        return None

    # Check if 4-line (u-f-m-s) slopes are all positive at j
    four_line_slopes_pos = (
        v3_j > 0.0
        and vu_j > 0.0
        and float(b1["vf_j"]) > 0.0
        and float(b1["vm_j"]) > 0.0
    )

    return {
        "lead_bars_u_vs_f": int(lead_bars),
        "pk_g_uf": round(pk_g_uf, 3),
        "min_g_uf_s2": round(min_g_uf_s2, 3),
        "min_vu_s2": round(min_vu_s2, 3),
        "g_uf_j": round(g_uf_j, 3),
        "four_line_resonance": bool(four_line_slopes_pos),
    }


def eval_block4_macro_corridor(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    s: int = 35,
    p50: int = 50,
    p60: int = 60,
) -> Dict[str, Any]:
    """
    Block 4 (Macro Outer Corridor Context `MA35 × MA50 × MA60`).
    Classifies whether the `10-20-35` onset occurs inside an aligned expanding `MA35-60` corridor
    (`TierA_MacroAligned`) or as a fresh reversal wave (`TierB_FreshReversal`).
    """
    smas = ctx["smas"]
    atr = ctx["atr"]
    ma_s = smas.get(s)
    ma_50 = smas.get(p50)
    ma_60 = smas.get(p60)
    if ma_s is None or ma_60 is None or j < p60 + 2 or not (math.isfinite(ma_s[j]) and math.isfinite(ma_60[j])):
        return {"tier": "TierB_NoMacroData", "g_35_60": 0.0, "v60_j": 0.0, "wide_corridor_35_60": False}

    a = max(float(atr[j]), 1e-9)
    g_35_60 = float(side * (ma_s[j] - ma_60[j]) / a)
    g_35_60_prev = float(side * (ma_s[j - 1] - ma_60[j - 1]) / max(float(atr[j - 1]), 1e-9)) if math.isfinite(ma_60[j - 1]) else g_35_60
    v60_j = float(side * (ma_60[j] - ma_60[j - 1]) / a) if math.isfinite(ma_60[j - 1]) else 0.0
    g_35_50 = float(side * (ma_s[j] - ma_50[j]) / a) if (ma_50 is not None and math.isfinite(ma_50[j])) else 0.0

    is_wide_35_60 = g_35_60 >= 0.35 and (g_35_60 >= g_35_60_prev - 0.02 or v60_j > 0.0)
    if g_35_60 > 0.0 and v60_j >= -0.01:
        tier = "TierA_MacroAligned_35_60"
    else:
        tier = "TierB_FreshReversal_10_20_35"

    return {
        "tier": tier,
        "g_35_50": round(g_35_50, 3),
        "g_35_60": round(g_35_60, 3),
        "v60_j": round(v60_j, 3),
        "wide_corridor_35_60": bool(is_wide_35_60),
    }


def evaluate_lego_pipeline_at(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    scale: Tuple[int, int, int, int] = (5, 10, 20, 35),
) -> Dict[str, Any]:
    """
    Evaluate all 4 progressive Lego blocks at index `j` for direction `side` and scale `(u, f, m, s)`.
    Default scale is `(5, 10, 20, 35)`; can also be scaled proportionally (e.g. `(3, 5, 10, 20)` or `(10, 20, 35, 60)`).
    """
    u, f, m, s = scale
    b1 = eval_block1_fast_slow_scurve(ctx, j, side, f=f, m=m, u=u)
    if b1 is None:
        return {"pass_b1": False, "pass_b12": False, "pass_b123": False, "pass_b123_tierA": False}

    b2 = eval_block2_mid_slow_onset_carrier(ctx, b1, side, m=m, s=s)
    if b2 is None:
        return {
            "pass_b1": True,
            "pass_b12": False,
            "pass_b123": False,
            "pass_b123_tierA": False,
            "b1": b1,
        }

    b3 = eval_block3_ultrafast_lead_and_resonance(ctx, b1, side, u=u, f=f, m=m, s=s)
    b4 = eval_block4_macro_corridor(ctx, j, side, s=s, p50=50, p60=60)
    pass_b123 = b3 is not None
    pass_b123_tierA = pass_b123 and (b4["tier"] == "TierA_MacroAligned_35_60")

    return {
        "pass_b1": True,
        "pass_b12": True,
        "pass_b123": pass_b123,
        "pass_b123_tierA": pass_b123_tierA,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "b4": b4,
    }


def scan_series_lego(
    ctx: Dict[str, Any],
    scale: Tuple[int, int, int, int] = (5, 10, 20, 35),
    dedup_by_tpk: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Scan full bar series and return lists of hits for:
      - `B1_MA10_20_Only`
      - `B12_Plus_MA20_35`
      - `B123_Plus_MA5_4Line`
      - `B1234_TierA_MacroAligned`
    With causal per-wave (`t_pk`) deduplication (keeps first trigger bar `j` per `(side, t_pk)`).
    """
    u, f, m, s = scale
    n = ctx["n"]
    out: Dict[str, List[Dict[str, Any]]] = {
        "B1_MA10_20_Only": [],
        "B12_Plus_MA20_35": [],
        "B123_Plus_MA5_4Line": [],
        "B1234_TierA_MacroAligned": [],
    }
    seen_tpk: Dict[str, set] = {k: set() for k in out}

    start_j = m + f + 2
    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_lego_pipeline_at(ctx, j, side, scale=scale)
            if not res["pass_b1"]:
                continue
            b1 = res["b1"]
            wave_key = (side, int(b1["t0"]))

            if res["pass_b1"]:
                if not dedup_by_tpk or wave_key not in seen_tpk["B1_MA10_20_Only"]:
                    seen_tpk["B1_MA10_20_Only"].add(wave_key)
                    out["B1_MA10_20_Only"].append({"j": j, "side": side, "scale": scale, **res})

            if res["pass_b12"]:
                if not dedup_by_tpk or wave_key not in seen_tpk["B12_Plus_MA20_35"]:
                    seen_tpk["B12_Plus_MA20_35"].add(wave_key)
                    out["B12_Plus_MA20_35"].append({"j": j, "side": side, "scale": scale, **res})

            if res["pass_b123"]:
                if not dedup_by_tpk or wave_key not in seen_tpk["B123_Plus_MA5_4Line"]:
                    seen_tpk["B123_Plus_MA5_4Line"].add(wave_key)
                    out["B123_Plus_MA5_4Line"].append({"j": j, "side": side, "scale": scale, **res})

            if res["pass_b123_tierA"]:
                if not dedup_by_tpk or wave_key not in seen_tpk["B1234_TierA_MacroAligned"]:
                    seen_tpk["B1234_TierA_MacroAligned"].add(wave_key)
                    out["B1234_TierA_MacroAligned"].append({"j": j, "side": side, "scale": scale, **res})

    return out
