#!/usr/bin/env python3
"""
Run 175: Three Distinct Pure-SMA Dynamic Geometric Formulations for Multi-Scale DuckHead
  - Scales: (5, 10, 20), (10, 20, 35), (20, 35, 60)
  - Pure OHLC + Pure SMA (exact algebraic differences, sliding_window_view mean, zero EMA, zero volume/OI)
  - Strictly causal (bar j reads only [:j+1]) and exact affine mirror symmetric (M - price)

Formulations:
  1. G1_KinematicLife (AST zero-magic floats {0.0, 1.0} only):
     Pure sign kinematics: midline unbroken life + slow-line arc + single-valley fast-line bend +
     nostril closing + anti-late-chase.
  2. G2_CurvatureContrast (Dual-Mode Arch + Midline Role Lock):
     Separates Bent-valley and guarded Arched-Shallow modes; enforces midline chord smoothness
     (anti-wave-hump / anti-role-swap) + river-bed role lock + slow-line arc.
  3. G3_PhaseAngle (ATR-Normalized Phase-Space Turning Angle & Curvature Contrast Ratio):
     Converts velocities to scale-invariant phase angles theta = arctan(v / ATR) and enforces
     fast-vs-mid angular sweep contrast (dtheta_F >= 1.5 * dtheta_M) + bounded midline angular drift.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

FormulationType = Literal[
    "G1_KinematicLife",
    "G2_CurvatureContrast",
    "G3_PhaseAngle",
]

ALL_FORMULATIONS: Tuple[FormulationType, ...] = (
    "G1_KinematicLife",
    "G2_CurvatureContrast",
    "G3_PhaseAngle",
)


@dataclass(frozen=True)
class ScaleTriad:
    f: int = 10
    m: int = 20
    s: int = 35

    @property
    def u(self) -> int:
        return {5: 3, 10: 5, 20: 10, 35: 20, 60: 30}.get(self.f, max(3, self.f // 2))


def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via sliding_window_view (zero cumsum drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p and p >= 1:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_vel_exact(arr: np.ndarray, p: int, side: int) -> np.ndarray:
    """Exact algebraic SMA_p(k) - SMA_p(k-1) == side * (c[k] - c[k-p]) / p."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n > p and p >= 1:
        out[p:] = float(side) * (arr[p:] - arr[:-p]) / float(p)
    return out


def compute_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, p: int = 14) -> np.ndarray:
    """Strictly causal Wilder ATR(14)."""
    n = len(c)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = float(h[0] - l[0])
    for i in range(1, n):
        tr[i] = max(float(h[i] - l[i]), abs(float(h[i] - c[i - 1])), abs(float(l[i] - c[i - 1])))
    atr = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        atr[p - 1] = float(np.mean(tr[:p]))
        for i in range(p, n):
            atr[i] = (atr[i - 1] * float(p - 1) + tr[i]) / float(p)
    return atr


def _eval_g1_kinematic_life(
    j: int,
    t_pk: int,
    vM: np.ndarray,
    vS: np.ndarray,
    vF: np.ndarray,
    vU: np.ndarray,
    g_ms: np.ndarray,
    g_fm: np.ndarray,
    g_uf: np.ndarray,
    dg_fm: np.ndarray,
    dg_ms: np.ndarray,
    vm_s2: np.ndarray,
    min_vf_s2: float,
    min_ext_f: float,
    raw_nr: int,
    bend_runs: int,
) -> bool:
    """G1_KinematicLife: AST-pure zero-magic sign kinematics (only floats 0.0, 1.0)."""
    vm_ok = (vM[j] > float(np.min(vm_s2))) or (vM[j] > vM[j - 1])
    if not (vm_ok and g_ms[j] > 0.0 and vS[j] > 0.0):
        return False
    river_ok = (g_ms[j] > float(g_ms[t_pk])) if np.isfinite(g_ms[t_pk]) else True
    river_ok = river_ok or (dg_ms[j] > dg_ms[j - 1] and vM[j] > vM[j - 1])
    if not river_ok:
        return False
    vs_arc = (
        (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
        or (vS[j] > vS[j - 1] and vS[j] > vS[j - 2] and vS[j - 1] > 0.0)
    )
    if not vs_arc:
        return False
    no_early = (dg_fm[j] >= 0.0) or (vM[j] > vS[j]) or (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
    single_bend = (raw_nr == 1) or (bend_runs == 1 and dg_fm[j] > 0.0)
    if not (no_early and min_vf_s2 <= 0.0 and min_ext_f <= 0.0 and single_bend):
        return False
    if not (vF[j] > 0.0 and vF[j] > vF[j - 1] and dg_fm[j] > dg_fm[j - 1]):
        return False
    if g_uf[j] < 0.0 and vU[j] < vF[j]:
        return False
    if g_fm[j] > 0.0 and g_uf[j] > g_fm[j] and g_uf[j - 2] > 0.0:
        return False
    return True


def _eval_g2_curvature_contrast(
    j: int,
    t0: int,
    t_pk: int,
    d: float,
    M: np.ndarray,
    vM: np.ndarray,
    vS: np.ndarray,
    vF: np.ndarray,
    vU: np.ndarray,
    g_ms: np.ndarray,
    g_fm: np.ndarray,
    g_uf: np.ndarray,
    g_cf: np.ndarray,
    dg_fm: np.ndarray,
    dg_ms: np.ndarray,
    atr: np.ndarray,
    vm_s2: np.ndarray,
    pk_g: float,
    min_g_pb: float,
    min_vf_s2: float,
    min_ext_f: float,
    raw_nr: int,
    bend_runs: int,
) -> Optional[str]:
    """G2_CurvatureContrast: dual-mode Bent + guarded Arched-Shallow with midline role lock."""
    aj = float(atr[j])
    at_pk = float(atr[t_pk]) if np.isfinite(atr[t_pk]) and atr[t_pk] > 0.0 else aj
    if pk_g < 0.5 * at_pk:
        return None
    wave_m = d * M[t0 : j + 1]
    lw = len(wave_m)
    if lw >= 3:
        kw = np.arange(lw, dtype=np.float64)
        chord = wave_m[0] + (wave_m[-1] - wave_m[0]) * kw / float(lw - 1)
        if float(np.max(wave_m - chord)) > 0.25 * aj:
            return None
    if not (g_ms[j] > 0.0 and vS[j] > 0.0):
        return None
    vm_ok = (vM[j] > vS[j]) or (vM[j] > vM[j - 1] and dg_ms[j] > dg_ms[j - 1])
    vm_not_collapse = not (
        vM[j] <= float(np.min(vm_s2))
        and vM[j] < vM[j - 1]
        and (dg_ms[j] <= dg_ms[j - 1] or dg_fm[j] < 0.0)
    )
    vs_arc = (
        (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
        or (vS[j] > vS[j - 1] and vS[j] > vS[j - 2] and vS[j - 1] > 0.0)
    )
    if not (vm_ok and vm_not_collapse and vs_arc):
        return None
    if g_uf[j] < 0.0 and vU[j] < vF[j]:
        return None
    if g_fm[j] > 0.0 and g_uf[j] > g_fm[j] and g_uf[j - 2] > 0.0:
        return None

    single_bend = (raw_nr == 1) or (bend_runs == 1 and dg_fm[j] > 0.0)
    if min_vf_s2 <= 0.0 and single_bend and min_ext_f <= 0.0:
        no_early = (dg_fm[j] >= 0.0) or (vM[j] > vS[j]) or (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
        if (
            no_early
            and vF[j] > 0.0
            and vF[j] > vF[j - 1]
            and (dg_fm[j] >= 0.0 or (vF[j - 1] <= 0.0 and vM[j] >= vM[j - 1]) or dg_fm[j] > dg_fm[j - 1])
        ):
            if not (dg_fm[j] < 0.0 and vF[j] < 0.15 * vM[j] and g_cf[j] <= 0.0):
                return "Bent"
    elif raw_nr == 0 and np.isfinite(g_ms[t_pk]):
        dg_neg_cnt = int(np.sum(dg_fm[t_pk + 1 : j] < 0.0))
        retrace = (pk_g - min_g_pb) / pk_g
        if (
            dg_neg_cnt >= 2
            and g_ms[t_pk] > 0.0
            and bool(np.all(dg_ms[t_pk : j + 1] > 0.0))
            and vS[j - 1] > 0.0
            and (min_ext_f <= 0.0 or retrace >= 0.30)
            and dg_fm[j] > 0.0
            and vF[j] > vF[j - 1]
        ):
            return "Shallow"
    return None


def _eval_g3_phase_angle(
    j: int,
    t0: int,
    t_pk: int,
    vM: np.ndarray,
    vS: np.ndarray,
    vF: np.ndarray,
    vU: np.ndarray,
    g_ms: np.ndarray,
    g_fm: np.ndarray,
    g_uf: np.ndarray,
    g_cf: np.ndarray,
    dg_fm: np.ndarray,
    dg_ms: np.ndarray,
    atr: np.ndarray,
    vm_s2: np.ndarray,
    pk_g: float,
    min_g_pb: float,
    min_vf_s2: float,
    min_ext_f: float,
    raw_nr: int,
    bend_runs: int,
) -> Optional[str]:
    """G3_PhaseAngle: ATR-normalized phase-space turning angle & curvature contrast ratio."""
    aj = float(atr[j])
    th_f = np.arctan(vF[t0 : j + 1] / aj)
    th_m = np.arctan(vM[t0 : j + 1] / aj)
    s1_len = t_pk - t0
    dth_f = float(np.max(th_f[: s1_len + 1]) - np.min(th_f[s1_len:]))
    dth_m = float(np.max(th_m) - np.min(th_m))
    if dth_f < 1.5 * max(dth_m, 1e-6) or dth_m > 0.32:
        return None
    if not (g_ms[j] > 0.0 and vS[j] > 0.0):
        return None
    vm_ok = (vM[j] > vS[j]) or (vM[j] > vM[j - 1] and dg_ms[j] > dg_ms[j - 1])
    vm_not_collapse = not (
        vM[j] <= float(np.min(vm_s2))
        and vM[j] < vM[j - 1]
        and (dg_ms[j] <= dg_ms[j - 1] or dg_fm[j] < 0.0)
    )
    vs_arc = (
        (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
        or (vS[j] > vS[j - 1] and vS[j] > vS[j - 2] and vS[j - 1] > 0.0)
    )
    if not (vm_ok and vm_not_collapse and vs_arc):
        return None
    if g_uf[j] < 0.0 and vU[j] < vF[j]:
        return None
    if g_fm[j] > 0.0 and g_uf[j] > g_fm[j] and g_uf[j - 2] > 0.0:
        return None

    single_bend = (raw_nr == 1) or (bend_runs == 1 and dg_fm[j] > 0.0)
    if raw_nr == 0 and np.isfinite(g_ms[t_pk]):
        retrace = (pk_g - min_g_pb) / pk_g
        if (
            g_ms[t_pk] > 0.0
            and bool(np.all(dg_ms[t_pk : j + 1] > 0.0))
            and vS[j - 1] > 0.0
            and (min_ext_f <= 0.0 or retrace >= 0.30)
            and dg_fm[j] > 0.0
            and vF[j] > vF[j - 1]
        ):
            return "Shallow"
    elif single_bend and min_vf_s2 <= 0.0 and min_ext_f <= 0.0:
        no_early = (dg_fm[j] >= 0.0) or (vM[j] > vS[j]) or (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
        if (
            no_early
            and vF[j] > vF[j - 1]
            and vF[j] > 0.0
            and (dg_fm[j] >= 0.0 or (vF[j - 1] <= 0.0 and vM[j] >= vM[j - 1]) or dg_fm[j] > dg_fm[j - 1])
        ):
            if not (dg_fm[j] < 0.0 and vF[j] < 0.15 * vM[j] and g_cf[j] <= 0.0):
                return "Bent"
    return None


def prepare_series(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray) -> Dict[str, Any]:
    """Precompute shifted arrays, SMAs (3,5,10,20,35,60), and ATR(14) once per symbol+tf."""
    p0 = float(c[0])
    cu = c - p0
    hu = h - p0
    lu = l - p0
    periods = (3, 5, 10, 20, 35, 60)
    sma = {p: compute_sma(cu, p) for p in periods}
    atr = compute_atr(hu, lu, cu, 14)
    return {"p0": p0, "cu": cu, "hu": hu, "lu": lu, "sma": sma, "atr": atr, "n": len(c)}


def scan_duckhead_geo_v2(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
    formulation: FormulationType = "G2_CurvatureContrast",
    min_j: int = 0,
    pack: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Strictly causal, affine-mirror-symmetric multi-scale DuckHead scanner."""
    n = len(c)
    tr = ScaleTriad(*triad)
    f, m, s, u = tr.f, tr.m, tr.s, tr.u
    if n <= s + 2:
        return []

    if pack is None:
        pack = prepare_series(o, h, l, c)
    cu = pack["cu"]
    hu = pack["hu"]
    lu = pack["lu"]
    atr = pack["atr"]
    U = pack["sma"][u]
    F = pack["sma"][f]
    M = pack["sma"][m]
    S = pack["sma"][s]

    vU = compute_vel_exact(cu, u, side)
    vF = compute_vel_exact(cu, f, side)
    vM = compute_vel_exact(cu, m, side)
    vS = compute_vel_exact(cu, s, side)

    d = float(side)
    g_uf = d * (U - F)
    g_fm = d * (F - M)
    g_ms = d * (M - S)
    g_cf = d * (cu - F)
    dg_fm = vF - vM
    dg_ms = vM - vS
    ext_f = (lu - F) if side == 1 else (F - hu)

    out: List[Dict[str, Any]] = []
    t0 = -1
    fired_t0 = False
    seen_tpk: set[int] = set()

    for j in range(m + 1, n):
        if np.isnan(M[j]) or np.isnan(g_fm[j - 1]) or np.isnan(vM[j]):
            continue

        wave_alive = False
        tpk_cand = -1
        if t0 >= 0 and not fired_t0 and j > t0 + 1:
            tpk_cand = t0 + int(np.argmax(g_fm[t0:j]))
            if tpk_cand > t0 and bool(np.all(vM[tpk_cand : j + 1] >= 0.0)):
                wave_alive = True

        triggered = False
        if (
            t0 >= 0
            and not fired_t0
            and j > t0 + 1
            and j >= s + 1
            and np.isfinite(S[j])
            and np.isfinite(vS[j])
            and np.isfinite(vS[j - 1])
            and np.isfinite(atr[j])
            and atr[j] > 0.0
        ):
            t_pk = tpk_cand
            if t_pk > t0 and t_pk not in seen_tpk:
                pk_g = float(g_fm[t_pk])
                if pk_g > 0.0 and g_fm[j] < pk_g and d * (M[t_pk] - M[t0]) > 0.0:
                    t_pk_u = t0 + int(np.argmax(g_uf[t0 : t_pk + 1]))
                    dg_s1 = dg_fm[t0 + 1 : t_pk + 1]
                    if t_pk_u < t_pk and len(dg_s1) >= 2 and dg_fm[t_pk] < float(np.max(dg_s1)):
                        vm_s2 = vM[t_pk + 1 : j + 1]
                        if not bool(np.any(vm_s2 < 0.0)) and vM[j] > 0.0:
                            vf_s2_in = vF[t_pk + 1 : j] if j > t_pk + 1 else vF[t_pk + 1 : j + 1]
                            min_vf_s2 = float(np.min(vf_s2_in))
                            min_ext_f = float(np.min(ext_f[t_pk + 1 : j + 1]))
                            min_g_pb = float(np.min(g_fm[t_pk + 1 : j + 1]))

                            raw_nr = 0
                            prev_n = False
                            for vv in vf_s2_in:
                                cn = bool(vv <= 0.0)
                                if cn and not prev_n:
                                    raw_nr += 1
                                prev_n = cn

                            bend_runs = 0
                            in_b = False
                            for kk in range(t_pk + 1, j):
                                if vF[kk] <= 0.0:
                                    if not in_b:
                                        bend_runs += 1
                                        in_b = True
                                elif dg_fm[kk] > 0.0:
                                    in_b = False

                            shape_mode: Optional[str] = None
                            if formulation == "G1_KinematicLife":
                                if _eval_g1_kinematic_life(
                                    j, t_pk, vM, vS, vF, vU, g_ms, g_fm, g_uf, dg_fm, dg_ms,
                                    vm_s2, min_vf_s2, min_ext_f, raw_nr, bend_runs,
                                ):
                                    shape_mode = "Bent"
                            elif formulation == "G2_CurvatureContrast":
                                shape_mode = _eval_g2_curvature_contrast(
                                    j, t0, t_pk, d, M, vM, vS, vF, vU, g_ms, g_fm, g_uf, g_cf,
                                    dg_fm, dg_ms, atr, vm_s2, pk_g, min_g_pb, min_vf_s2, min_ext_f,
                                    raw_nr, bend_runs,
                                )
                            elif formulation == "G3_PhaseAngle":
                                shape_mode = _eval_g3_phase_angle(
                                    j, t0, t_pk, vM, vS, vF, vU, g_ms, g_fm, g_uf, g_cf,
                                    dg_fm, dg_ms, atr, vm_s2, pk_g, min_g_pb, min_vf_s2, min_ext_f,
                                    raw_nr, bend_runs,
                                )
                            else:
                                raise ValueError(f"Unknown formulation: {formulation}")

                            if shape_mode is not None:
                                fired_t0 = True
                                seen_tpk.add(t_pk)
                                triggered = True
                                if j >= min_j:
                                    aj = float(atr[j])
                                    out.append({
                                        "j": int(j),
                                        "side": int(side),
                                        "triad": f"{f}-{m}-{s}",
                                        "triad_tuple": [f, m, s],
                                        "t0": int(t0),
                                        "t_pk": int(t_pk),
                                        "s1_len": int(t_pk - t0),
                                        "s2_len": int(j - t_pk),
                                        "shape_mode": shape_mode,
                                        "pk_g_atr": round(pk_g / max(float(atr[t_pk]), 1e-12), 2),
                                        "tr_g_atr": round(min_g_pb / aj, 2),
                                        "g_fm_atr": round(float(g_fm[j]) / aj, 2),
                                        "g_ms_atr": round(float(g_ms[j]) / aj, 2),
                                        "vf_atr": round(float(vF[j]) / aj, 3),
                                        "vm_atr": round(float(vM[j]) / aj, 3),
                                        "vs_atr": round(float(vS[j]) / aj, 3),
                                    })

        if not triggered:
            if g_fm[j] > 0.0 and g_fm[j - 1] <= 0.0 and not wave_alive:
                t0 = j
                fired_t0 = False
            elif g_fm[j] > 0.0 and vM[j] > 0.0:
                if (t0 < 0 or fired_t0) and dg_fm[j] > 0.0 and dg_fm[j - 1] <= 0.0:
                    t0 = j
                    fired_t0 = False
                elif (
                    j >= m + 3
                    and dg_fm[j] > 0.0
                    and dg_fm[j - 1] > 0.0
                    and dg_fm[j - 2] <= 0.0
                    and tpk_cand > t0
                    and tpk_cand + 1 < j - 1
                    and float(np.min(vF[tpk_cand + 1 : j - 1])) <= 0.0
                ):
                    t0 = j - 2
                    fired_t0 = False

    return out
