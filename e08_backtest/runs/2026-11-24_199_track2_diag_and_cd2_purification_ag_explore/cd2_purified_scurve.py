#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 199 · Purified Zero-Ringing CD2 LogScale-Field (`cd2_purified_scurve.py`)
===============================================================================
Standalone zero-cross-run-import module (`stdlib + numpy` ONLY).
Implements the staged cumulative purification ladder `L0 -> L1 -> L2 -> L3 -> L4`
across `LOGSCALE_GRID = (3, 5, 9, 16, 28, 50, 89)` (`Fast: 5/9/16`, `MidSlow:
9/16/28 U 16/28/50`, `Unified: k* in {2,3,4}`) with D-75 continuous-bar `dt <= 0`
guard ONLY and structural constants strictly in `{0, 0.25, 0.5, 1}`:
  - `L0`: Exact Run 197 `F3_LogScale_Field` baseline (`0` diff parity).
  - `L1`: `L0` + S-pocket (`retr >= 0.25`, `g_now < g_pk`) + monotonic `v_f`
          valley turn + candle body breakout above `max(O[i-1], C[i-1])`.
  - `L2`: `L1` + fresh carrier onset (`g_ms[t0] <= 0.5`) & pre-wave acceleration
          (`mean(v_m[t0+1:i+1]) > mean(v_m[t0-n_m+1:t0+1])`).
  - `L3`: `L2` + carrier-vs-fast jerk separation (`std(dv_m) <= 0.5 * std(dv_f)`).
  - `L4`: `L3` + explicit fast-velocity sign dip (`min(v_f[t_pk+1:i]) <= 0`).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

VERSION = "1.0.0-cd2-purified"
LOGSCALE_GRID: Tuple[int, ...] = (3, 5, 9, 16, 28, 50, 89)
LEVELS: Tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4")
EPS = 1e-12
TOL = 1e-9


def _compute_segment_lengths_continuous(times: np.ndarray) -> np.ndarray:
    """D-75 continuous OHLC bar sequence: reset ONLY on `dt <= 0` timestamp anomaly."""
    n = len(times)
    seg_lens = np.ones(n, dtype=np.int32)
    for i in range(1, n):
        if int(times[i]) - int(times[i - 1]) <= 0:
            seg_lens[i] = 1
        else:
            seg_lens[i] = seg_lens[i - 1] + 1
    return seg_lens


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
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))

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
            atr[i] = max(float(np.sum(tr[i - period + 1 : i + 1])) / float(period), 1e-9)
    return atr


def _compute_cd2(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    """2nd-order critically-damped IIR cascade with DC group delay (p-1)/2."""
    n = len(closes)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    alpha = 4.0 / float(period + 3)
    one_m = 1.0 - alpha
    u_prev = float(closes[0])
    f_prev = u_prev
    out[0] = f_prev
    for i in range(1, n):
        ci = float(closes[i])
        if seg_lens[i] <= 1:
            u_prev = ci
            f_prev = ci
        else:
            u_prev = one_m * u_prev + alpha * ci
            f_prev = one_m * f_prev + alpha * u_prev
        out[i] = f_prev
    return out


def precompute_cd2_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    *,
    shift_p0: bool = True,
) -> Dict[str, Any]:
    """Precompute causal, drift-free, D-75 continuous OHLC context for LOGSCALE_GRID."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    t = np.asarray(times, dtype=np.int64)
    if shift_p0 and len(c) > 0:
        p0 = float(c[0])
        o, h, l, c = o - p0, h - p0, l - p0, c - p0

    seg_lens = _compute_segment_lengths_continuous(t)
    atr = _compute_atr14_causal(h, l, c, seg_lens, 14)
    cd2 = {int(p): _compute_cd2(c, int(p), seg_lens) for p in LOGSCALE_GRID}
    return {
        "opens": o,
        "highs": h,
        "lows": l,
        "closes": c,
        "times": t,
        "seg_lens": seg_lens,
        "atr": atr,
        "cd2": cd2,
        "n": int(len(c)),
    }


def _causal_dedup_kstar(hits: List[Dict[str, Any]], window_bars: int = 2) -> List[Dict[str, Any]]:
    """Causal `[j - window_bars, j]` per-side dedup preferring deeper `k_star` on ties."""
    ordered = sorted(hits, key=lambda x: (int(x["j"]), -int(x["k_star"]), int(x["side"])))
    last_j: Dict[int, int] = {1: -999999, -1: -999999}
    kept: List[Dict[str, Any]] = []
    for h in ordered:
        j = int(h["j"])
        sd = int(h["side"])
        if j - last_j[sd] <= window_bars:
            continue
        last_j[sd] = j
        kept.append(h)
    return kept


def scan_cd2_purified_all_levels(
    ctx: Dict[str, Any],
    min_j: int = 0,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Single-pass causal scan evaluating `L0 -> L1 -> L2 -> L3 -> L4` simultaneously.
    Each level maintains an independent `fired[lvl]` flag inside the shared wave tracker
    so `L0` matches Run 197 `F3_LogScale_Field` identically.
    """
    n = int(ctx["n"])
    o, c, atr, seg = ctx["opens"], ctx["closes"], ctx["atr"], ctx["seg_lens"]
    cd2 = ctx["cd2"]
    k_count = len(LOGSCALE_GRID)

    raw_by_lvl_k: Dict[str, Dict[int, List[Dict[str, Any]]]] = {
        lvl: {2: [], 3: [], 4: []} for lvl in LEVELS
    }

    for side in (1, -1):
        sf = float(side)
        V: List[np.ndarray] = []
        for nk in LOGSCALE_GRID:
            fk = cd2[nk]
            arr = np.zeros(n, dtype=np.float64)
            arr[1:] = math.sqrt(float(nk)) * sf * (fk[1:] - fk[:-1]) / atr[1:]
            V.append(arr)

        G: List[np.ndarray] = []
        for idx_k in range(k_count - 1):
            n_lo = LOGSCALE_GRID[idx_k]
            n_hi = LOGSCALE_GRID[idx_k + 1]
            arr = sf * (cd2[n_lo] - cd2[n_hi]) / (math.sqrt(float(n_hi - n_lo)) * atr)
            G.append(arr)

        for k_star in (2, 3, 4):
            n_f = LOGSCALE_GRID[k_star - 1]
            n_m = LOGSCALE_GRID[k_star]
            n_s = LOGSCALE_GRID[k_star + 1]
            n_outer = LOGSCALE_GRID[k_star + 2]
            min_warm = n_outer + 5

            F_f = cd2[n_f]
            F_s = cd2[n_s]
            g_fm = G[k_star - 1]
            g_ms = G[k_star]
            g_outer = G[k_star + 1]
            v_f = V[k_star - 1]
            v_m = V[k_star]
            v_outer = V[k_star + 2]
            v_0 = V[0]
            v_1 = V[1]
            scale_lbl = f"{n_f}/{n_m}/{n_s}"

            active = False
            in_pb = False
            saw_vel_inv = False
            min_vm_pb = 0.0
            fired: Dict[str, bool] = {lvl: False for lvl in LEVELS}
            t0 = 0
            t_pk = 0
            g_pk = 0.0
            pb_min_idx = 0
            pb_min_g = 0.0

            for i in range(2, n):
                if int(seg[i]) < min_warm:
                    active = False
                    in_pb = False
                    continue

                gi = float(g_fm[i])
                dgi = gi - float(g_fm[i - 1])

                if not active:
                    if gi > EPS and dgi > EPS:
                        dgi_prev = float(g_fm[i - 1]) - float(g_fm[i - 2])
                        if float(g_fm[i - 1]) <= EPS or dgi_prev <= EPS:
                            active = True
                            in_pb = False
                            for lvl in LEVELS:
                                fired[lvl] = False
                            t0 = i - 1
                            t_pk = i
                            g_pk = gi
                    continue

                if not in_pb:
                    if gi <= EPS:
                        active = False
                        continue
                    if gi >= g_pk:
                        t_pk = i
                        g_pk = gi
                    if dgi < -EPS:
                        if (t_pk - t0) >= 2 and g_pk >= 0.20:
                            in_pb = True
                            saw_vel_inv = float(v_f[i] - v_m[i]) < -EPS
                            min_vm_pb = float(v_m[i])
                            pb_min_idx = i
                            pb_min_g = gi
                        elif gi <= EPS:
                            active = False
                    continue

                vmi = float(v_m[i])
                if vmi < min_vm_pb:
                    min_vm_pb = vmi
                if gi < pb_min_g:
                    pb_min_g = gi
                    pb_min_idx = i

                if vmi <= EPS or sf * float(F_f[i] - F_s[i]) <= EPS or (i - t_pk) > n_m:
                    active = False
                    in_pb = False
                    continue

                if 2 <= (i - t_pk) <= n_m and i >= min_j and not all(fired.values()):
                    outer_counter = float(g_outer[i]) < -0.25 and float(v_outer[i]) < -EPS
                    l0_ok = (
                        saw_vel_inv
                        and min_vm_pb > EPS
                        and float(g_ms[i]) > max(EPS, float(g_ms[t_pk]))
                        and not outer_counter
                        and float(v_0[i]) > float(v_1[i]) > EPS
                        and float(v_f[i]) > EPS
                        and float(v_f[i] - v_f[i - 1]) > EPS
                        and sf * float(c[i] - o[i]) > EPS
                        and sf * float(c[i] - F_f[i]) > EPS
                    )

                    l1_ok = False
                    if l0_ok:
                        retr_fm = (g_pk - float(np.min(g_fm[t_pk : i + 1]))) / max(g_pk, EPS)
                        vf_s2 = v_f[t_pk + 1 : i + 1]
                        v_min_pre = float(np.min(vf_s2[:-1]))
                        idx_matches = np.where(np.abs(vf_s2[:-1] - v_min_pre) <= TOL)[0]
                        idx_min = int(idx_matches[-1]) if len(idx_matches) > 0 else 0
                        mono_turn = bool(len(vf_s2[idx_min:]) >= 2 and np.all(np.diff(vf_s2[idx_min:]) > TOL))
                        prev_top = max(sf * float(o[i - 1]), sf * float(c[i - 1]))
                        l1_ok = (
                            retr_fm >= 0.25 - TOL
                            and gi < g_pk - TOL
                            and mono_turn
                            and sf * float(c[i]) > prev_top + TOL
                        )

                    l2_ok = False
                    if l1_ok and t0 >= n_m + 1 and int(seg[i]) - int(seg[t0 - n_m]) == (i - (t0 - n_m)):
                        vm_wave = float(np.mean(v_m[t0 + 1 : i + 1]))
                        vm_pre = float(np.mean(v_m[t0 - n_m + 1 : t0 + 1]))
                        l2_ok = vm_wave > vm_pre + TOL and float(g_ms[t0]) <= 0.5 + TOL

                    l3_ok = False
                    if l2_ok and (i - t0) >= 4:
                        std_am = float(np.std(np.diff(v_m[t0 + 1 : i + 1])))
                        std_af = float(np.std(np.diff(v_f[t0 + 1 : i + 1])))
                        l3_ok = std_am <= 0.5 * std_af + TOL

                    l4_ok = bool(l3_ok and float(np.min(v_f[t_pk + 1 : i])) <= TOL)

                    for lvl, ok in (
                        ("L0", l0_ok),
                        ("L1", l1_ok),
                        ("L2", l2_ok),
                        ("L3", l3_ok),
                        ("L4", l4_ok),
                    ):
                        if ok and not fired[lvl]:
                            raw_by_lvl_k[lvl][k_star].append({
                                "j": int(i),
                                "side": int(side),
                                "t0": int(t0),
                                "t_pk": int(t_pk),
                                "k_star": int(k_star),
                                "level": lvl,
                                "model": f"{lvl}_k{k_star}",
                                "scale": scale_lbl,
                                "feature_val": float(n_m),
                            })
                            fired[lvl] = True

                saw_vel_inv = saw_vel_inv or (float(v_f[i] - v_m[i]) < -EPS)

                if dgi > EPS and i > t_pk + 1:
                    t0 = min(pb_min_idx, i - 1)
                    t_pk = i
                    g_pk = gi
                    in_pb = False
                    for lvl in LEVELS:
                        fired[lvl] = False

    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for lvl in LEVELS:
        rk = raw_by_lvl_k[lvl]
        out[lvl] = {
            "fast": sorted(rk[2], key=lambda x: (int(x["j"]), int(x["side"]))),
            "midslow": _causal_dedup_kstar(rk[3] + rk[4], window_bars=2),
            "unified": _causal_dedup_kstar(rk[2] + rk[3] + rk[4], window_bars=2),
        }
    return out
