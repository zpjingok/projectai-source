#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 197 · Next-Gen Pure-OHLC S-Curve Formulations (`nextgen_scurve_formulations.py`)
===================================================================================
Standalone zero-cross-run-import module (`stdlib + numpy` ONLY).
Implements three first-principles pure-OHLC / D-75 continuous-bar S-curve operators:
  1. `CD2-Spiral` (`scan_f1_cd2_spiral`): 2nd-order critically-damped cascade filter
     (zero drop-off ringing) + diffusive-scale phase-portrait clockwise angular
     efficiency `Omega`.
  2. `CS-Energy` (`scan_f2_cs_energy`): Zero-decimal-magic `{0, 1, 2}` EMA carrier-spring
     + Stage-1 impulse vs Stage-2 dissipation power asymmetry `Pi = P1 / P2 >= 2` +
     candle breakout ignition.
  3. `LogScale-Field` (`scan_f3_logscale_field`): Scale-continuous geometric diffusion
     penetration boundary `k* in {2, 3, 4}` (`N* in {9, 16, 28}`) across grid
     `(3, 5, 9, 16, 28, 50, 89)` with outer macro guard and wavefront re-alignment.

All operators are strictly causal (`Decision_Bar <= j`), continuous-bar (`dt <= 0` guard
ONLY), `shift_p0=True` drift-free, and exact affine-mirror invariant (`P' = K - P`).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

VERSION = "1.0.0-nextgen"

LOGSCALE_GRID: Tuple[int, ...] = (3, 5, 9, 16, 28, 50, 89)
CD2_PERIODS: Tuple[int, ...] = (3, 5, 9, 10, 16, 20, 28, 35, 50, 89)
EMA_PERIODS: Tuple[int, ...] = (5, 10, 20, 35)
EPS = 1e-12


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


def _compute_cd2(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    """2nd-order critically-damped IIR cascade with DC group delay (p-1)/2: alpha = 4/(p+3)."""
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


def _compute_ema(closes: np.ndarray, period: int, seg_lens: np.ndarray) -> np.ndarray:
    """1-pole causal EMA: alpha = 2/(p+1)."""
    n = len(closes)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / float(period + 1)
    one_m = 1.0 - alpha
    e_prev = float(closes[0])
    out[0] = e_prev
    for i in range(1, n):
        ci = float(closes[i])
        if seg_lens[i] <= 1:
            e_prev = ci
        else:
            e_prev = one_m * e_prev + alpha * ci
        out[i] = e_prev
    return out


def precompute_nextgen_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    *,
    shift_p0: bool = True,
) -> Dict[str, Any]:
    """Precompute causal, drift-free, D-75 continuous OHLC context for all 3 formulations."""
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
    cd2 = {int(p): _compute_cd2(c, int(p), seg_lens) for p in CD2_PERIODS}
    ema = {int(p): _compute_ema(c, int(p), seg_lens) for p in EMA_PERIODS}
    return {
        "opens": o,
        "highs": h,
        "lows": l,
        "closes": c,
        "times": t,
        "seg_lens": seg_lens,
        "atr": atr,
        "cd2": cd2,
        "ema": ema,
        "n": int(len(c)),
    }


# =====================================================================
# Formulation 1: CD2-Spiral (2nd-Order Critically-Damped Phase-Portrait)
# =====================================================================


def scan_f1_cd2_spiral(
    ctx: Dict[str, Any],
    triad: Tuple[int, int, int] = (10, 20, 35),
    min_j: int = 0,
    omega_thresh: float = 0.75,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Causal O(N) scan for CD2-Spiral on `triad = (f, m, s)`.
    Returns:
      - `primary`: clockwise angular efficiency Omega >= omega_thresh (0.75)
      - `diag`:    all waves passing phase inflection + candle thrust (Omega >= 0.0)
    """
    f, m, s = triad
    scale_label = f"{f}/{m}/{s}"
    n = int(ctx["n"])
    o, c, atr, seg = ctx["opens"], ctx["closes"], ctx["atr"], ctx["seg_lens"]
    F_f, F_m, F_s = ctx["cd2"][f], ctx["cd2"][m], ctx["cd2"][s]
    inv_sqrt_gap = 1.0 / math.sqrt(float(m - f))
    sqrt_m = math.sqrt(float(m))
    min_warm = s + 5

    primary_hits: List[Dict[str, Any]] = []
    diag_hits: List[Dict[str, Any]] = []

    for side in (1, -1):
        sf = float(side)
        vf = np.zeros(n, dtype=np.float64)
        vm = np.zeros(n, dtype=np.float64)
        vs = np.zeros(n, dtype=np.float64)
        vf[1:] = sf * (F_f[1:] - F_f[:-1])
        vm[1:] = sf * (F_m[1:] - F_m[:-1])
        vs[1:] = sf * (F_s[1:] - F_s[:-1])
        x_raw = sf * (F_f - F_m)
        x_ms = sf * (F_m - F_s)
        x_fs = sf * (F_f - F_s)
        X = x_raw * inv_sqrt_gap / atr
        Y = sqrt_m * (vf - vm) / atr

        active = False
        in_pb = False
        fired_diag = False
        fired_prim = False
        t0 = 0
        t_pk = 0
        x_pk = 0.0
        x_raw_pk = 0.0
        pb_min_idx = 0
        pb_min_x_raw = 0.0

        for i in range(2, n):
            if int(seg[i]) < min_warm:
                active = False
                in_pb = False
                continue

            xi, yi, vmi = float(X[i]), float(Y[i]), float(vm[i])
            xri = float(x_raw[i])

            if not active:
                if xi > EPS and yi > EPS and vmi > EPS:
                    if float(X[i - 1]) <= EPS or float(Y[i - 1]) <= EPS:
                        active = True
                        in_pb = False
                        fired_diag = False
                        fired_prim = False
                        t0 = i - 1
                        t_pk = i
                        x_pk = xi
                        x_raw_pk = xri
                continue

            if not in_pb:
                if xi <= EPS or vmi <= -0.02 * float(atr[i]) / sqrt_m:
                    active = False
                    continue
                if xri >= x_raw_pk:
                    t_pk = i
                    x_raw_pk = xri
                    if xi > x_pk:
                        x_pk = xi
                if yi < -EPS:
                    if (t_pk - t0) >= 3 and x_pk >= 0.20:
                        in_pb = True
                        pb_min_idx = i
                        pb_min_x_raw = xri
                    elif xi <= 0.05:
                        active = False
                continue

            # Pullback state (`in_pb == True`)
            if xri < pb_min_x_raw:
                pb_min_x_raw = xri
                pb_min_idx = i

            if vmi <= EPS or float(x_fs[i]) <= EPS or (i - t_pk) > m:
                active = False
                in_pb = False
                continue

            if (i - t_pk) >= 2 and i >= min_j and (not fired_diag or not fired_prim):
                if (
                    float(vs[i]) > EPS
                    and float(x_ms[i]) > EPS
                    and xri < 0.90 * x_raw_pk
                    and float(vf[i]) > EPS
                    and float(vf[i] - vf[i - 1]) > EPS
                    and float(Y[i] - Y[i - 1]) > EPS
                    and sf * float(c[i] - o[i]) > EPS
                    and sf * float(c[i] - F_f[i]) > EPS
                ):
                    z1 = X[t0 : i + 1] - 0.5 * (float(X[t0]) + float(X[t_pk]))
                    z2 = Y[t0 : i + 1]
                    theta = np.arctan2(z2, z1)
                    raw_d = np.diff(theta)
                    dtheta = np.arctan2(np.sin(raw_d), np.cos(raw_d))
                    denom = max(float(np.sum(np.abs(dtheta))), EPS)
                    omega = float(np.sum(np.maximum(0.0, -dtheta))) / denom

                    if not fired_diag:
                        diag_hits.append({
                            "j": int(i),
                            "side": int(side),
                            "t0": int(t0),
                            "t_pk": int(t_pk),
                            "model": "F1_CD2_Spiral_Diag",
                            "scale": scale_label,
                            "feature_val": round(omega, 6),
                        })
                        fired_diag = True
                    if not fired_prim and omega >= omega_thresh:
                        primary_hits.append({
                            "j": int(i),
                            "side": int(side),
                            "t0": int(t0),
                            "t_pk": int(t_pk),
                            "model": "F1_CD2_Spiral",
                            "scale": scale_label,
                            "feature_val": round(omega, 6),
                        })
                        fired_prim = True

            # Transition to next 1->N wave once expansion phase resumes cleanly
            if yi > EPS:
                if (i - t_pk) >= 2:
                    t0 = min(pb_min_idx, i - 1)
                    t_pk = i
                    x_raw_pk = xri
                    x_pk = xi
                    in_pb = False
                    fired_diag = False
                    fired_prim = False
                else:
                    in_pb = False

    primary_hits.sort(key=lambda x: (int(x["j"]), int(x["side"])))
    diag_hits.sort(key=lambda x: (int(x["j"]), int(x["side"])))
    return {"primary": primary_hits, "diag": diag_hits}


# =====================================================================
# Formulation 2: CS-Energy (Zero-Decimal-Magic {0, 1, 2} Power Ratio)
# =====================================================================


def scan_f2_cs_energy(
    ctx: Dict[str, Any],
    triad: Tuple[int, int, int] = (10, 20, 35),
    min_j: int = 0,
    min_pi: float = 2.0,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Causal O(N) scan for CS-Energy on `triad = (f, m, s)` with constants strictly in {0, 1, 2}.
    Returns:
      - `primary`: Pi = P_impulse / P_dissipation >= min_pi (2.0)
      - `diag`:    all waves passing Carrier Elasticity + OHLC Breakout (Pi > 0.0)
    """
    f, m, s = triad
    scale_label = f"{f}/{m}/{s}"
    n = int(ctx["n"])
    o, c, atr, seg = ctx["opens"], ctx["closes"], ctx["atr"], ctx["seg_lens"]
    E_f, E_m, E_s = ctx["ema"][f], ctx["ema"][m], ctx["ema"][s]
    min_warm = s + 5

    primary_hits: List[Dict[str, Any]] = []
    diag_hits: List[Dict[str, Any]] = []

    for side in (1, -1):
        sf = float(side)
        sc = sf * c
        so = sf * o
        vef = np.zeros(n, dtype=np.float64)
        vem = np.zeros(n, dtype=np.float64)
        ves = np.zeros(n, dtype=np.float64)
        vef[1:] = sf * (E_f[1:] - E_f[:-1])
        vem[1:] = sf * (E_m[1:] - E_m[:-1])
        ves[1:] = sf * (E_s[1:] - E_s[:-1])

        g_fm = sf * (E_f - E_m)
        dg_fm = np.zeros(n, dtype=np.float64)
        dg_fm[1:] = g_fm[1:] - g_fm[:-1]
        g_ms = sf * (E_m - E_s)
        g_fs = sf * (E_f - E_s)

        active = False
        in_pb = False
        fired_diag = False
        fired_prim = False
        t0 = 0
        t_pk = 0
        g_pk = 0.0
        p_hi = 0.0
        w1 = 0.0
        l1 = 0
        pb_min_g_idx = 0
        pb_min_g = 0.0

        for i in range(2, n):
            if int(seg[i]) < min_warm:
                active = False
                in_pb = False
                continue

            gi = float(g_fm[i])
            dgi = float(dg_fm[i])

            if not active:
                if gi > EPS and dgi > EPS:
                    if float(g_fm[i - 1]) <= EPS or float(dg_fm[i - 1]) <= EPS:
                        active = True
                        in_pb = False
                        fired_diag = False
                        fired_prim = False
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
                    p_hi_cand = float(np.max(sc[t0 : t_pk + 1]))
                    w1_cand = p_hi_cand - float(sc[t0])
                    l1_cand = t_pk - t0
                    if l1_cand >= 2 and w1_cand >= float(atr[t_pk]):
                        in_pb = True
                        p_hi = p_hi_cand
                        w1 = w1_cand
                        l1 = l1_cand
                        pb_min_g_idx = i
                        pb_min_g = gi
                continue

            # Pullback state (`in_pb == True`)
            if gi < pb_min_g:
                pb_min_g = gi
                pb_min_g_idx = i

            if float(ves[i]) <= EPS or float(g_fs[i]) <= EPS or (i - t_pk) > m:
                active = False
                in_pb = False
                continue

            if (i - t_pk) >= 2 and i >= min_j and (not fired_diag or not fired_prim):
                l2 = i - 1 - t_pk
                if l2 >= 1:
                    d2 = max(0.0, p_hi - float(np.min(sc[t_pk:i])))
                    if d2 < w1:
                        p1 = w1 / float(l1)
                        p2 = d2 / float(l2)
                        pi_ratio = min(p1 / max(p2, 1e-9), 100.0)
                        carrier_ok = (
                            float(vem[i]) > EPS
                            and float(ves[i]) > EPS
                            and float(np.mean(vem[t_pk + 1 : i + 1])) > EPS
                            and float(g_ms[i]) > max(EPS, float(g_ms[t_pk]))
                        )
                        candle_ok = (
                            float(sc[i] - so[i]) > EPS
                            and float(sc[i] - sf * E_f[i]) > EPS
                            and float(sc[i]) > max(float(so[i - 1]), float(sc[i - 1])) + EPS
                            and float(vef[i]) > EPS
                            and float(vef[i] - vef[i - 1]) > EPS
                        )
                        if carrier_ok and candle_ok:
                            if not fired_diag:
                                diag_hits.append({
                                    "j": int(i),
                                    "side": int(side),
                                    "t0": int(t0),
                                    "t_pk": int(t_pk),
                                    "model": "F2_CS_Energy_Diag",
                                    "scale": scale_label,
                                    "feature_val": round(pi_ratio, 6),
                                })
                                fired_diag = True
                            if not fired_prim and p1 >= min_pi * p2:
                                primary_hits.append({
                                    "j": int(i),
                                    "side": int(side),
                                    "t0": int(t0),
                                    "t_pk": int(t_pk),
                                    "model": "F2_CS_Energy",
                                    "scale": scale_label,
                                    "feature_val": round(pi_ratio, 6),
                                })
                                fired_prim = True

            # Re-seed next 1->N wave once spread turns positive again
            if dgi > EPS and i > t_pk + 1:
                t0 = min(pb_min_g_idx, i - 1)
                t_pk = i
                g_pk = gi
                in_pb = False
                fired_diag = False
                fired_prim = False

    primary_hits.sort(key=lambda x: (int(x["j"]), int(x["side"])))
    diag_hits.sort(key=lambda x: (int(x["j"]), int(x["side"])))
    return {"primary": primary_hits, "diag": diag_hits}


# =====================================================================
# Formulation 3: LogScale-Field (Continuous Penetration Boundary N*)
# =====================================================================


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


def scan_f3_logscale_field(
    ctx: Dict[str, Any],
    min_j: int = 0,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Scale-continuous diffusion penetration field across `LOGSCALE_GRID = (3, 5, 9, 16, 28, 50, 89)`.
    Dynamically detects carrier boundary `k* in {2, 3, 4}` (`N* in {9, 16, 28}`):
      - `fast`:    `k* == 2` -> `(5, 9, 16)`
      - `midslow`: `k* in {3, 4}` -> `(9, 16, 28) union (16, 28, 50)` (deeper `k*` preferred)
      - `unified`: `k* in {2, 3, 4}` (deeper `k*` preferred on `[j-2, j]` tie)
    """
    n = int(ctx["n"])
    o, c, atr, seg = ctx["opens"], ctx["closes"], ctx["atr"], ctx["seg_lens"]
    cd2 = ctx["cd2"]
    k_count = len(LOGSCALE_GRID)

    raw_by_kstar: Dict[int, List[Dict[str, Any]]] = {2: [], 3: [], 4: []}

    for side in (1, -1):
        sf = float(side)
        V: List[np.ndarray] = []
        for idx_k, nk in enumerate(LOGSCALE_GRID):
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
            fired = False
            saw_vel_inv = False
            t0 = 0
            t_pk = 0
            g_pk = 0.0
            min_vm_pb = 0.0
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
                            fired = False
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

                # Pullback state (`in_pb == True`)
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

                if not fired and 2 <= (i - t_pk) <= n_m and i >= min_j:
                    outer_counter = float(g_outer[i]) < -0.25 and float(v_outer[i]) < -EPS
                    if (
                        saw_vel_inv
                        and min_vm_pb > EPS
                        and float(g_ms[i]) > max(EPS, float(g_ms[t_pk]))
                        and not outer_counter
                        and float(v_0[i]) > float(v_1[i]) > EPS
                        and float(v_f[i]) > EPS
                        and float(v_f[i] - v_f[i - 1]) > EPS
                        and sf * float(c[i] - o[i]) > EPS
                        and sf * float(c[i] - F_f[i]) > EPS
                    ):
                        raw_by_kstar[k_star].append({
                            "j": int(i),
                            "side": int(side),
                            "t0": int(t0),
                            "t_pk": int(t_pk),
                            "k_star": int(k_star),
                            "model": f"F3_LogScale_k{k_star}",
                            "scale": scale_lbl,
                            "feature_val": float(n_m),
                        })
                        fired = True

                saw_vel_inv = saw_vel_inv or (float(v_f[i] - v_m[i]) < -EPS)

                if dgi > EPS and i > t_pk + 1:
                    t0 = min(pb_min_idx, i - 1)
                    t_pk = i
                    g_pk = gi
                    in_pb = False
                    fired = False

    fast_hits = sorted(raw_by_kstar[2], key=lambda x: (int(x["j"]), int(x["side"])))
    midslow_hits = _causal_dedup_kstar(raw_by_kstar[3] + raw_by_kstar[4], window_bars=2)
    unified_hits = _causal_dedup_kstar(raw_by_kstar[2] + raw_by_kstar[3] + raw_by_kstar[4], window_bars=2)
    return {
        "fast": fast_hits,
        "midslow": midslow_hits,
        "unified": unified_hits,
    }


def scan_all_nextgen_models(ctx: Dict[str, Any], min_j: int = 0) -> Dict[str, List[Dict[str, Any]]]:
    """Convenience runner returning all primary & diagnostic streams."""
    f1_5 = scan_f1_cd2_spiral(ctx, triad=(5, 10, 20), min_j=min_j)
    f1_10 = scan_f1_cd2_spiral(ctx, triad=(10, 20, 35), min_j=min_j)
    f2_5 = scan_f2_cs_energy(ctx, triad=(5, 10, 20), min_j=min_j)
    f2_10 = scan_f2_cs_energy(ctx, triad=(10, 20, 35), min_j=min_j)
    f3 = scan_f3_logscale_field(ctx, min_j=min_j)
    return {
        "F1_CD2_Spiral_5": f1_5["primary"],
        "F1_CD2_Spiral_5_Diag": f1_5["diag"],
        "F1_CD2_Spiral_10": f1_10["primary"],
        "F1_CD2_Spiral_10_Diag": f1_10["diag"],
        "F2_CS_Energy_5": f2_5["primary"],
        "F2_CS_Energy_5_Diag": f2_5["diag"],
        "F2_CS_Energy_10": f2_10["primary"],
        "F2_CS_Energy_10_Diag": f2_10["diag"],
        "F3_LogScale_Fast": f3["fast"],
        "F3_LogScale_MidSlow": f3["midslow"],
        "F3_LogScale_Unified": f3["unified"],
    }
