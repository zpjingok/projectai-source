#!/usr/bin/env python3
"""
Standalone Zero-Magic-Number Pure-SMA DuckHead Detector (Run 174).

Hard Axioms:
  1. Pure OHLC + Pure SMA (exact algebraic differences, h=1), zero EMA, zero volume/OI.
  2. ZERO bar-count caps or floors (no s1_min/max, no s2_max, no age_max).
  3. ZERO ratio multipliers or ATR thresholds (no 1.5x, no 1/3, no 3/4, no 1.0*ATR).
  4. Wave life/death governed strictly by midline health (any vM < 0 after t_pk kills wave).
  5. Strictly causal (bar j uses only data[:j+1]) and exact affine mirror symmetric (M - price).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Tuple

import numpy as np

VariantType = Literal[
    "M1_ZeroMagic_MidlineLife",
    "M2_ZeroMagic_WaveCont",
    "M3_ZeroMagic_ShallowInclude",
    "M4_ZeroMagic_ShallowConvex",
    "M5_ZeroMagic_ConvexAntiRound",
    "M6a_ZeroMagic_AreaConvex",
]


@dataclass(frozen=True)
class ScaleTriad:
    f: int = 10
    m: int = 20
    s: int = 35

    @property
    def u(self) -> int:
        # Scale-down ultra-fast period paired with standard ladder
        return {5: 3, 10: 5, 20: 10, 35: 20, 60: 30}.get(self.f, max(3, self.f // 2))


def _sma(arr: np.ndarray, p: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        cs = np.cumsum(np.r_[0.0, arr])
        out[p - 1 :] = (cs[p:] - cs[:-p]) / float(p)
    return out


def _vel_exact(arr: np.ndarray, p: int, side: int) -> np.ndarray:
    """Exact algebraic SMA_p(k) - SMA_p(k-1) == (c[k] - c[k-p]) / p (zero floating drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n > p:
        out[p:] = float(side) * (arr[p:] - arr[:-p]) / float(p)
    return out


def scan_duckhead_zero_magic(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
    variant: VariantType = "M1_ZeroMagic_MidlineLife",
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """
    Strictly causal, zero-magic-number pure-SMA DuckHead detector.
    Uses ONLY sign comparisons (>0 / <=0 / <0) and same-dimension direct comparisons.
    """
    n = len(c)
    tr = ScaleTriad(*triad)
    f, m, s, u = tr.f, tr.m, tr.s, tr.u
    if n <= s:
        return []

    # Causal origin shift makes affine reflection (M - price) exact negation -(c - p0)
    p0 = float(c[0])
    cu = c - p0
    lu = l - p0
    hu = h - p0

    U = _sma(cu, u)
    F = _sma(cu, f)
    M = _sma(cu, m)
    S = _sma(cu, s)

    vU = _vel_exact(cu, u, side)
    vF = _vel_exact(cu, f, side)
    vM = _vel_exact(cu, m, side)
    vS = _vel_exact(cu, s, side)

    d = float(side)
    g_uf = d * (U - F)
    g_fm = d * (F - M)
    g_ms = d * (M - S)
    g_cf = d * (cu - F)
    # Signed bar pullback extreme relative to fast line F: <= 0 means wick/body touched or pierced F
    ext_vs_f = (lu - F) if side == 1 else (F - hu)
    dg_fm = vF - vM

    out: List[Dict[str, Any]] = []
    t0 = -1
    fired_for_t0 = False
    seen_tpk: set[int] = set()

    for j in range(m + 1, n):
        if np.isnan(M[j]) or np.isnan(g_fm[j - 1]):
            continue

        # Wave birth: fresh F/M cross into trend territory
        if g_fm[j] > 0.0 and g_fm[j - 1] <= 0.0:
            t0 = j
            fired_for_t0 = False
            continue

        # M2_ZeroMagic_WaveCont: allow 2nd-wave continuation birth at local trough while F > M and midline healthy
        if variant == "M2_ZeroMagic_WaveCont" and (t0 < 0 or fired_for_t0):
            if g_fm[j] > 0.0 and dg_fm[j] > 0.0 and dg_fm[j - 1] <= 0.0 and vM[j] > 0.0:
                t0 = j
                fired_for_t0 = False
                continue

        if t0 < 0 or fired_for_t0 or j <= t0 + 1:
            continue
        if np.isnan(S[j]) or np.isnan(vS[j]) or np.isnan(vS[j - 1]):
            continue

        # True peak of Stage 1 gap since wave birth t0
        t_pk = t0 + int(np.argmax(g_fm[t0:j]))
        if t_pk == t0 or t_pk in seen_tpk:
            continue
        pk_g = float(g_fm[t_pk])
        if pk_g <= 0.0 or not (g_fm[j] < pk_g):
            continue

        # --- STAGE 1 PURE PHYSICS (NO BAR-COUNT CAPS) ---
        # Midline advanced during Stage 1
        if not (d * (M[t_pk] - M[t0]) > 0.0):
            continue
        # Lead-lag wave conduction: U-F peaked strictly before F-M peaked
        t_pk_u = t0 + int(np.argmax(g_uf[t0 : t_pk + 1]))
        if not (t_pk_u < t_pk):
            continue
        # Stage 1 decelerated into peak (two-beat expansion)
        dg_s1 = dg_fm[t0 + 1 : t_pk + 1]
        if len(dg_s1) < 2 or not (dg_fm[t_pk] < float(np.max(dg_s1))):
            continue

        # --- STAGE 2 MIDLINE LIFE / DEATH LAW (ZERO TIME LIMITS) ---
        # ZPJ core principle: if midline ever reverses (vM < 0) during pullback, wave is DEAD
        vm_s2 = vM[t_pk + 1 : j + 1]
        if np.any(vm_s2 < 0.0):
            continue
        if not (vM[j] > 0.0 and (vM[j] > float(np.min(vm_s2)) or vM[j] > vM[j - 1])):
            continue

        # --- STAGE 2 FAST-LINE PULLBACK TOPOLOGY ---
        vf_s2 = vF[t_pk + 1 : j + 1]
        min_vf_s2 = float(np.min(vf_s2))
        min_ext_f = float(np.min(ext_vs_f[t_pk + 1 : j + 1]))

        # Count negative velocity runs of fast line (single valley = 1; W-double-dip >= 2)
        neg_runs = 0
        prev_neg = False
        for vv in vf_s2:
            cn = bool(vv <= 0.0)
            if cn and not prev_neg:
                neg_runs += 1
            prev_neg = cn

        is_shallow = False
        if variant in ("M1_ZeroMagic_MidlineLife", "M2_ZeroMagic_WaveCont"):
            # Genuine single-valley fast-line bend + price touched/pierced fast line
            if not (min_vf_s2 <= 0.0 and min_ext_f <= 0.0 and neg_runs == 1):
                continue
        elif variant == "M3_ZeroMagic_ShallowInclude":
            # Raw shallow baseline
            is_bent = (min_vf_s2 <= 0.0 and min_ext_f <= 0.0 and neg_runs == 1)
            is_shallow = (not is_bent) and (min_vf_s2 < vM[j]) and (
                min_ext_f <= 0.0 or float(np.min(g_uf[t_pk + 1 : j + 1])) <= 0.0
            )
            if not (is_bent or is_shallow):
                continue
        else:
            # M4_ZeroMagic_ShallowConvex / M5_ZeroMagic_ConvexAntiRound / M6a_ZeroMagic_AreaConvex
            is_bent = (min_vf_s2 <= 0.0 and min_ext_f <= 0.0 and neg_runs == 1)
            is_shallow = False
            if not is_bent:
                base_sh = (min_vf_s2 < vM[j]) and (
                    min_ext_f <= 0.0 or float(np.min(g_uf[t_pk + 1 : j + 1])) <= 0.0
                )
                if base_sh:
                    s1 = t_pk - t0
                    s2 = j - t_pk

                    # 1. Midline smooth convex acceleration:
                    # M4/M5: pointwise chord convexity; M6a: integral area chord convexity (allows minor local jitter)
                    ks_all = np.arange(1, j - t0, dtype=np.float64)
                    diff_all = d * M[t0 + 1 : j] - d * (M[t0] + (M[j] - M[t0]) * ks_all / float(j - t0))
                    if variant == "M6a_ZeroMagic_AreaConvex":
                        jen_all = bool(np.sum(diff_all) < 0.0)
                    else:
                        jen_all = bool(np.all(diff_all <= 0.0))

                    if s2 >= 2:
                        ks_s2 = np.arange(1, s2, dtype=np.float64)
                        diff_s2 = d * M[t_pk + 1 : j] - d * (M[t_pk] + (M[j] - M[t_pk]) * ks_s2 / float(s2))
                        if variant == "M6a_ZeroMagic_AreaConvex":
                            jen_s2 = bool(np.sum(diff_s2) <= 0.0)
                        else:
                            jen_s2 = bool(np.all(diff_s2 <= 0.0))
                    else:
                        jen_s2 = True
                    vm_bar1 = d * (M[t_pk] - M[t0]) / float(s1)
                    vm_bar2 = d * (M[j] - M[t_pk]) / float(s2)
                    vm_chain = (vM[j] > vm_bar2) and (vm_bar2 > vm_bar1)

                    # 2. Orderly fast-mid spread: monotone S1 expansion + remaining gap > retraced gap
                    s1_mono = bool(np.all(dg_s1 > 0.0))
                    gap_ret = g_fm[j] > (pk_g - g_fm[j])

                    # 3. Genuine shallow resume: aF[j] > aS[j] + ultra-fast & close reclaimed above fast
                    af_gt_as = (vF[j] - vF[j - 1]) > (vS[j] - vS[j - 1])
                    reclaim_ok = (g_uf[j] > 0.0) and (g_cf[j] > 0.0)

                    anti_round = True if (variant == "M4_ZeroMagic_ShallowConvex" or s2 < 3) else (vF[j] > vF[j - 2])
                    is_shallow = (
                        jen_all and jen_s2 and vm_chain
                        and s1_mono and gap_ret
                        and af_gt_as and reclaim_ok and anti_round
                    )
            if not (is_bent or is_shallow):
                continue

        # --- STAGE 3 SLOW-LINE CONVEX ARC & FAST-LINE RESUME (PURE SIGNS) ---
        if not (g_ms[j] > 0.0 and vS[j] > 0.0):
            continue
        if np.isfinite(g_ms[t_pk]) and not (g_ms[j] > g_ms[t_pk]):
            continue
        vs_arc = (
            (np.isfinite(vS[t_pk]) and vS[j] > vS[t_pk])
            or (np.isfinite(vS[j - 2]) and vS[j] > vS[j - 1] and vS[j] > vS[j - 2])
        )
        if not vs_arc:
            continue

        # Fast line turning back up / accelerating
        if not (vF[j] > vF[j - 1] and vF[j] > min_vf_s2):
            continue
        # Require fast velocity > 0 OR ultra-fast strongly leading (>= vM) with close reclaimed above F
        fast_ok = (vF[j] > 0.0) or (vU[j] > 0.0 and vU[j] > vU[j - 1] and g_cf[j] > 0.0)
        if not fast_ok:
            continue
        # If F crossed below M, require F itself already turned positive
        if g_fm[j] <= 0.0 and not (vF[j] > 0.0):
            continue
        # Nostril must be closing (not widening negatively)
        if g_uf[j] < 0.0 and not (vU[j] >= vF[j]):
            continue
        # Anti-late-chase (duck mouth already wider than F-M gap for 2+ bars)
        if g_fm[j] > 0.0 and g_uf[j] > g_fm[j] and g_uf[j - 2] > 0.0:
            continue

        fired_for_t0 = True
        seen_tpk.add(t_pk)
        if j < min_j:
            continue
        is_round_crown = bool((t_pk - t0 >= 2) and (vF[t_pk + 1] < vF[t_pk]) and (vF[t_pk] < vF[t_pk - 1]))
        slow_net_pos = bool(np.isfinite(S[t0]) and (d * (S[j] - S[t0]) > 0.0))
        out.append({
            "j": int(j),
            "side": int(side),
            "triad": f"{f}-{m}-{s}",
            "t0": int(t0),
            "t_pk": int(t_pk),
            "s1_len": int(t_pk - t0),
            "s2_len": int(j - t_pk),
            "pk_g": float(pk_g),
            "g_ms": float(g_ms[j]),
            "g_ms_lt_pkg": bool(g_ms[j] < pk_g),
            "min_vf_s2": float(min_vf_s2),
            "min_guf_s2": float(np.min(g_uf[t_pk + 1 : j + 1])),
            "crossed_m": bool(g_fm[j] <= 0.0),
            "is_shallow": bool(is_shallow),
            "is_round_crown": is_round_crown,
            "crown_grade": "A_round" if is_round_crown else "B_sharp",
            "slow_net_pos": slow_net_pos,
        })

    return out
