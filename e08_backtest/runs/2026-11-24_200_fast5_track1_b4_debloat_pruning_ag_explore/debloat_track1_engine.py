#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 200 · Track 1 (`SteadyAccel B4`) Structural De-Bloating & Pruning Engine
=============================================================================
Read-only exploration engine built over `Run 196` `scurve_dual_track_engine_v2.py`
(`D-75` continuous bar sequence, `dt <= 0` guard ONLY; `Run 196` stays explicitly
unconfirmed as an official mainline base per ZPJ 2026-11-24 instruction).

Evaluates 9 single-variable variants of Track 1 (`SteadyAccel B4`) alongside
the unchanged `Track2_b5` reference:
  Part 0 · Baseline:
    - `base`: Exact `eng2.evaluate_track1_b4` (full `~575` LOC + dual-tier patches).
  Part 1 · Leave-One-Bundle-Out (`LOBO`) Structural X-Ray:
    - `lobo_no_all12_dup`:   Skip redundant unwindowed `rf_single` + `all12` windowed pass.
    - `lobo_no_unwin_m`:     Strip unwindowed `ma_m` `keep_ratio / smooth_decel / dead_flat`
                             from `rm_single` (keep onset `steady_len` & `v_now >= 0.08`).
    - `lobo_no_f_patches`:   Strip 7 local `MA_f` micro-patches (`crown`, `ruler_straight`,
                             `tail_reaccel / dent`, `late_dent`, `early_bottom_rally`,
                             `twobar_rerally_v2`, `sharp_kink_long_neg_s2`, `double_dip_pit`).
    - `lobo_no_m_poly`:      Strip `MA_m` quadratic `polyfit` (`r2_quad`, `convex_ratio`),
                             `am_cv`, `sm2_s2_keep`, and `s2_v_pit` nested loops.
    - `lobo_no_oeq_kappa`:   Skip `_eval_t1_pure_oeq_and_kappa_v2` (`o_eq`, `kappa`, `role_drop`).
  Part 2 · Self-Contained Minimal Clean Cores (`MinCore`):
    - `core_4laws`:            Pure 4 plain-language laws (Onset Age + Unimodal Corridor +
                               Carrier Shelf Accel + Fast Dip & Turn), single pass.
    - `core_4laws_coupl`:      `core_4laws` + 3 linear fast/mid coupling ratios (`role_drop`,
                               `o_eq`, `kappa_ratio`).
    - `core_4laws_coupl_turn`: `core_4laws_coupl` + 2 loop-free turn/crown boundary guards
                               (`crown_ratio <= 0.80` + first post-valley turn).
"""
from __future__ import annotations

import ast
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
R196_DIR = RUN_DIR.parent / "2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
if str(R196_DIR) not in sys.path:
    sys.path.insert(0, str(R196_DIR))

import scurve_dual_track_engine_v2 as eng2  # noqa: E402

VERSION = "1.0.0-run200-debloat"

VARIANTS: Tuple[str, ...] = (
    "base",
    "lobo_no_all12_dup",
    "lobo_no_unwin_m",
    "lobo_no_f_patches",
    "lobo_no_m_poly",
    "lobo_no_oeq_kappa",
    "core_4laws",
    "core_4laws_coupl",
    "core_4laws_coupl_turn",
)

LOBO_VARIANTS: Tuple[str, ...] = (
    "lobo_no_all12_dup",
    "lobo_no_unwin_m",
    "lobo_no_f_patches",
    "lobo_no_m_poly",
    "lobo_no_oeq_kappa",
)

MINCORE_VARIANTS: Tuple[str, ...] = (
    "core_4laws",
    "core_4laws_coupl",
    "core_4laws_coupl_turn",
)

VAR_LABELS: Dict[str, str] = {
    "base": "B0_Full_V2",
    "lobo_no_all12_dup": "LOBO_NoAll12Dup",
    "lobo_no_unwin_m": "LOBO_NoUnwinM",
    "lobo_no_f_patches": "LOBO_NoFPatches",
    "lobo_no_m_poly": "LOBO_NoMPolyPit",
    "lobo_no_oeq_kappa": "LOBO_NoOeqKappa",
    "core_4laws": "Core_4Laws",
    "core_4laws_coupl": "Core_4LawsCoupl",
    "core_4laws_coupl_turn": "Core_4LawsCouplTurn",
}

SCALES = eng2.SCALES
DEFAULT_PERIODS = eng2.DEFAULT_PERIODS
precompute_engine_context = eng2.precompute_engine_context


# =====================================================================
# 1. LOBO Ablation Evaluators (Exact Single-Bundle Removals from `base`)
# =====================================================================


def _eval_lobo_m_onset_only(
    ctx: Dict[str, Any], j: int, side: int, m: int
) -> bool:
    """Onset-age + `v_now >= 0.08` ONLY (drops unwindowed `keep_ratio/smooth_decel/dead_flat`)."""
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if m not in smas:
        return False
    ma = smas[m]
    scale = m / 20.0
    min_b = max(4, int(round(eng2._TIER_CFG["all12"]["min_steady_unit"] * scale)))
    max_b = max(11, int(round(eng2._TIER_CFG["all12"]["max_steady_unit"] * scale)))
    win_8 = max(4, int(round(8 * scale)))
    if j < m + 3 or int(seg_lens[j]) < m + 3 or not math.isfinite(ma[max(1, j - win_8)]):
        return False
    if eng2._vel_at(ma, atr, side, j) < 0.08:
        return False
    steady_len = 0
    k = j
    while (
        k > 1
        and int(seg_lens[k - 1]) >= m
        and math.isfinite(ma[k - 1])
        and eng2._vel_at(ma, atr, side, k) >= -0.025
    ):
        steady_len += 1
        k -= 1
    return bool(min_b <= steady_len <= max_b)


def _eval_lobo_f_core_only(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int,
    window_t0: Optional[int],
    window_tpk: Optional[int],
    tier: str,
) -> Dict[str, Any]:
    """`eng2._eval_t1_smooth_scurve_v3` with ALL 7 fast micro-patches removed."""
    cfg = eng2._T1_CFG[tier]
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
        vf_raw_win = np.array(
            [eng2._exact_ma_diff(closes, p, side, k) for k in range(w_start, j + 1)],
            dtype=np.float64,
        )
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

    vf_w = np.array([eng2._exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_w[:s1_bars], vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    v_max = float(np.max(vf_s1))
    v_min_s2 = float(np.min(vf_s2))
    atr_j = max(float(atr[j]), 1e-9)
    if v_max <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}
    if v_max / atr_j < 0.20:
        return {"passed": False, "reason": "micro_noise_vmax"}

    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return {"passed": False, "reason": "vel_ratio_out"}

    v_now, v_prev = float(vf_s2[-1]), float(vf_s2[-2])
    if not (v_now > v_prev and (v_now - v_min_s2) >= 0.08 * v_max):
        return {"passed": False, "reason": "not_turning_at_j"}
    if tier == "gold6" and v_now <= 0.015 * v_max:
        return {"passed": False, "reason": "weak_turn_at_j"}
    return {"passed": True, "reason": "ok", "vel_ratio": round(vel_ratio, 3)}


def _eval_lobo_m_no_poly_pit(
    ctx: Dict[str, Any], j: int, side: int, m: int, t0: int, tpk: int, tier: str
) -> Dict[str, Any]:
    """`eng2._eval_t1_ma_m_steady_accel` with `polyfit`, `am_cv`, `sm2_s2_keep`, and `s2_v_pit` removed."""
    rm0 = eng2._eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rm0["passed"]:
        return rm0

    closes = ctx["closes"]
    vm = np.array([eng2._exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    M_sum = float(np.sum(vm))
    s1 = int(tpk - t0)
    L = len(vm)
    if s1 < 2 or L - s1 < 2 or M_sum <= 1e-12:
        return {"passed": False, "reason": "short_or_flat_m"}

    vm_mean = float(np.mean(vm))
    if vm_mean <= 1e-12:
        return {"passed": False, "reason": "nonpos_vm_mean"}

    vm_s1, vm_s2 = vm[:s1], vm[s1:]
    vmax_s2 = float(np.max(vm_s2))
    rmax_s2 = np.maximum.accumulate(vm_s2)
    mask_s2 = rmax_s2 >= 0.35 * max(vmax_s2, 1e-12)
    s2_keep = float(np.min(vm_s2[mask_s2] / rmax_s2[mask_s2])) if np.any(mask_s2) else 1.0

    s2_over_s1 = float(np.mean(vm_s2)) / max(float(np.mean(vm_s1)), 1e-12)
    k3 = max(2, L // 3)
    tail_over_head = float(np.mean(vm[-k3:])) / max(float(np.mean(vm[:k3])), 1e-12)
    min_vm_rel = float(np.min(vm)) / vm_mean

    if tier == "all12":
        if s2_keep < 0.20:
            return {"passed": False, "reason": "m_all12_instab"}
    else:
        if min_vm_rel < -0.08:
            return {"passed": False, "reason": "m_neg_dip"}
        if s2_keep < 0.46:
            return {"passed": False, "reason": "m_s2_mid_stall"}
        if s2_over_s1 < 1.06 or tail_over_head < 1.06:
            return {"passed": False, "reason": "m_not_slow_accel"}
        if s2_over_s1 > 7.20:
            return {"passed": False, "reason": "m_kink_over_accel"}

    return {**rm0, "passed": True, "convex_ratio": 0.10}


def evaluate_lobo_variant(
    variant: str, ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20
) -> Dict[str, Any]:
    """Evaluate one of the 5 Leave-One-Bundle-Out (`LOBO`) ablations of `Track1_B4`."""
    if variant == "lobo_no_all12_dup":
        rm_single = eng2._eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
        if not rm_single["passed"] or not rm_single["is_onset_age"]:
            return {"passed": False, "p_fm": None}
        r_gold6 = eng2._eval_t1_windowed_tier(ctx, j, side, f, m, tier="gold6")
        if not r_gold6["passed"]:
            return {"passed": False, "p_fm": None}
        return {"passed": True, "p_fm": r_gold6["p_fm"]}

    if variant == "lobo_no_unwin_m":
        if not _eval_lobo_m_onset_only(ctx, j, side, m=m):
            return {"passed": False, "p_fm": None}
        rf_single = eng2._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
        if not rf_single["passed"]:
            return {"passed": False, "p_fm": None}
        r_all12 = eng2._eval_t1_windowed_tier(ctx, j, side, f, m, tier="all12")
        if not r_all12["passed"]:
            return {"passed": False, "p_fm": None}
        r_gold6 = eng2._eval_t1_windowed_tier(ctx, j, side, f, m, tier="gold6")
        if not r_gold6["passed"]:
            return {"passed": False, "p_fm": None}
        return {"passed": True, "p_fm": r_gold6["p_fm"]}

    # Shared unwindowed carrier steady check for remaining 3 LOBO variants
    rm_single = eng2._eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        return {"passed": False, "p_fm": None}

    if variant == "lobo_no_f_patches":
        rf_single = _eval_lobo_f_core_only(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
        if not rf_single["passed"]:
            return {"passed": False, "p_fm": None}
        for tier in ("all12", "gold6"):
            p_fm = eng2._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier)
            if not p_fm["passed"]:
                return {"passed": False, "p_fm": None}
            t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])
            rm_w = eng2._eval_t1_ma_m_steady_accel(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier)
            if not rm_w["passed"]:
                return {"passed": False, "p_fm": None}
            rf_w = _eval_lobo_f_core_only(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
            if not rf_w["passed"]:
                return {"passed": False, "p_fm": None}
            rc_w = eng2._eval_t1_pure_oeq_and_kappa_v2(
                ctx, t0, tpk, j, side, f=f, m=m, tier=tier, convex_ratio=rm_w.get("convex_ratio")
            )
            if not rc_w["passed"]:
                return {"passed": False, "p_fm": None}
        return {"passed": True, "p_fm": p_fm}

    # Unwindowed fast precheck retained for lobo_no_m_poly & lobo_no_oeq_kappa
    rf_single = eng2._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
    if not rf_single["passed"]:
        return {"passed": False, "p_fm": None}

    if variant == "lobo_no_m_poly":
        p_fm_final: Optional[Dict[str, Any]] = None
        for tier in ("all12", "gold6"):
            p_fm = eng2._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier)
            if not p_fm["passed"]:
                return {"passed": False, "p_fm": None}
            t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])
            rm_w = _eval_lobo_m_no_poly_pit(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier)
            if not rm_w["passed"]:
                return {"passed": False, "p_fm": None}
            rf_w = eng2._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
            if not rf_w["passed"]:
                return {"passed": False, "p_fm": None}
            rc_w = eng2._eval_t1_pure_oeq_and_kappa_v2(
                ctx, t0, tpk, j, side, f=f, m=m, tier=tier, convex_ratio=0.10
            )
            if not rc_w["passed"]:
                return {"passed": False, "p_fm": None}
            p_fm_final = p_fm
        return {"passed": True, "p_fm": p_fm_final}

    if variant == "lobo_no_oeq_kappa":
        p_fm_final = None
        for tier in ("all12", "gold6"):
            p_fm = eng2._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier)
            if not p_fm["passed"]:
                return {"passed": False, "p_fm": None}
            t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])
            rm_w = eng2._eval_t1_ma_m_steady_accel(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier)
            if not rm_w["passed"]:
                return {"passed": False, "p_fm": None}
            rf_w = eng2._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
            if not rf_w["passed"]:
                return {"passed": False, "p_fm": None}
            p_fm_final = p_fm
        return {"passed": True, "p_fm": p_fm_final}

    raise ValueError(f"Unknown LOBO variant={variant}")


# =====================================================================
# 2. Self-Contained Minimal Clean Cores (`MinCore` · Zero Duplicate Tiers)
# =====================================================================


def _eval_corridor_gold6(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int
) -> Dict[str, Any]:
    """Self-contained Law 2: Unimodal (`MA_f - MA_m`) wave expansion + clean pullback corridor."""
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if f not in smas or m not in smas:
        return {"passed": False}
    ma_f, ma_m = smas[f], smas[m]
    scale_f, scale_m = float(f) / 10.0, float(m) / 20.0
    max_search_win = max(6, int(round(22.0 * scale_m)))
    w_start = max(m + 1, j - max_search_win)
    if (
        j < m + f + 2
        or int(seg_lens[j]) < m + 3
        or not (math.isfinite(ma_f[w_start - 1]) and math.isfinite(ma_m[w_start - 1]))
    ):
        return {"passed": False}

    def _g_raw(k: int) -> float:
        return float(side * (eng2._exact_ma_mean(closes, f, k) - eng2._exact_ma_mean(closes, m, k)))

    g_win = [_g_raw(k) for k in range(w_start, j + 1)]
    if len(g_win) < 4:
        return {"passed": False}
    t_pk = w_start + int(np.argmax(g_win[:-1]))

    t0 = t_pk
    max_back = max(m + 1, j - int(round(24.0 * scale_m)))
    while t0 > max_back and _g_raw(t0 - 1) > 0.0:
        t0 -= 1
    if _g_raw(t0 - 1) > 0.0:
        cands = [k for k in range(max_back, t_pk - 2) if _g_raw(k) <= 0.12 * float(atr[k])]
        if not cands:
            return {"passed": False}
        t0 = cands[-1]

    if int(seg_lens[t0]) < m + 1 or int(seg_lens[j]) - int(seg_lens[t0]) != (j - t0):
        return {"passed": False}

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1 = max(2, int(round(5.0 * scale_f)))
    max_s1 = max(min_s1 + 1, int(round(12.0 * scale_f)))
    min_s2 = max(2, int(round(4.0 * scale_f)))
    max_s2 = max(min_s2 + 1, int(round(10.0 * scale_f)))
    min_tot = max(5, int(round(10.0 * scale_m)))
    max_tot = max(min_tot + 1, int(round(19.0 * scale_m)))
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return {"passed": False}

    g_s1 = np.array([_g_raw(k) for k in range(t0, t_pk + 1)], dtype=np.float64)
    g_s2 = np.array([_g_raw(k) for k in range(t_pk, j + 1)], dtype=np.float64)
    pk_g_raw = float(g_s1[-1])
    if pk_g_raw <= 1e-12:
        return {"passed": False}
    min_noise_atr = 0.35 if f <= 5 else 0.45
    if pk_g_raw / max(float(atr[j]), 1e-9) < min_noise_atr:
        return {"passed": False}

    min_dg_s1_rel = float(np.min(np.diff(g_s1)) / pk_g_raw) if len(g_s1) > 1 else 0.0
    max_dg_s2_pre_rel = float(np.max(np.diff(g_s2)[:-1]) / pk_g_raw) if len(g_s2) > 2 else 0.0
    min_g_s2_raw = float(np.min(g_s2))
    if min_dg_s1_rel < -0.05 or max_dg_s2_pre_rel > 0.020:
        return {"passed": False}
    if (
        (min_g_s2_raw / pk_g_raw) < -0.18
        or ((pk_g_raw - min_g_s2_raw) / pk_g_raw) < 0.28
        or (float(g_s2[-1]) / pk_g_raw) > 0.88
    ):
        return {"passed": False}

    return {"passed": True, "t0": int(t0), "t_pk": int(t_pk), "j": int(j), "pk_g_raw": pk_g_raw}


def evaluate_mincore_all_tiers(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20
) -> Dict[str, Dict[str, Any]]:
    """
    Evaluate the 3 progressive minimal clean cores in one nested pass:
      - `core_4laws`:            Law 1 + Law 2 + Law 3 + Law 4
      - `core_4laws_coupl`:      `core_4laws` + 3 linear fast/mid coupling ratios
      - `core_4laws_coupl_turn`: `core_4laws_coupl` + 2 loop-free turn/crown guards
    """
    fail = {vk: {"passed": False, "p_fm": None} for vk in MINCORE_VARIANTS}
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if f not in smas or m not in smas:
        return fail
    ma_m = smas[m]
    if j < m + f + 2 or int(seg_lens[j]) < m + 3:
        return fail

    # Law 1: Midline onset age (steady advance length without pre-t0 history patches)
    if eng2._vel_at(ma_m, atr, side, j) < 0.12:
        return fail
    scale_m = float(m) / 20.0
    min_b = max(4, int(round(11.0 * scale_m)))
    max_b = max(11, int(round(22.0 * scale_m)))
    steady_len = 0
    k = j
    while (
        k > 1
        and int(seg_lens[k - 1]) >= m
        and math.isfinite(ma_m[k - 1])
        and eng2._vel_at(ma_m, atr, side, k) >= -0.025
    ):
        steady_len += 1
        k -= 1
    if not (min_b <= steady_len <= max_b):
        return fail

    # Law 2: Unimodal (MA_f - MA_m) corridor
    p_fm = _eval_corridor_gold6(ctx, j, side, f=f, m=m)
    if not p_fm["passed"]:
        return fail
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])
    s1_bars = tpk - t0

    # Law 3: Steady carrier shelf acceleration in (t0..j]
    vm_atr = np.array([eng2._vel_at(ma_m, atr, side, x) for x in range(t0 + 1, j + 1)], dtype=np.float64)
    if not np.all(np.isfinite(vm_atr)):
        return fail
    vm_atr_s1, vm_atr_s2 = vm_atr[:s1_bars], vm_atr[s1_bars:]
    if len(vm_atr_s1) < 2 or len(vm_atr_s2) < 2:
        return fail
    if float(np.min(vm_atr_s1)) < -0.025 or float(np.min(vm_atr_s2)) < -0.002:
        return fail
    idx_pk_m = int(np.argmax(vm_atr))
    keep_ratio = float(np.min(vm_atr[idx_pk_m:])) / max(float(vm_atr[idx_pk_m]), 1e-6)
    if keep_ratio < 0.58:
        return fail

    vm_raw = np.array([eng2._exact_ma_diff(closes, m, side, x) for x in range(t0 + 1, j + 1)], dtype=np.float64)
    vm_mean = float(np.mean(vm_raw))
    if vm_mean <= 1e-12:
        return fail
    vm_raw_s1, vm_raw_s2 = vm_raw[:s1_bars], vm_raw[s1_bars:]
    s2_over_s1 = float(np.mean(vm_raw_s2)) / max(float(np.mean(vm_raw_s1)), 1e-12)
    if not (1.06 <= s2_over_s1 <= 7.20):
        return fail

    # Law 4: Fast MA real dip into/near pullback zero and upward turn at j
    vf_raw = np.array([eng2._exact_ma_diff(closes, f, side, x) for x in range(t0 + 1, j + 1)], dtype=np.float64)
    vf_s1, vf_s2 = vf_raw[:s1_bars], vf_raw[s1_bars:]
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0 or (v_max / max(float(atr[j]), 1e-9)) < 0.20:
        return fail
    v_min_s2 = float(np.min(vf_s2))
    vel_ratio = v_min_s2 / v_max
    if not (-0.50 <= vel_ratio <= -0.012):
        return fail
    v_now, v_prev = float(vf_s2[-1]), float(vf_s2[-2])
    if not (v_now > v_prev and (v_now - v_min_s2) >= 0.08 * v_max and v_now > 0.015 * v_max):
        return fail

    p_fm_out = {"passed": True, "t0": t0, "t_pk": tpk, "j": int(j)}
    out = dict(fail)
    out["core_4laws"] = {"passed": True, "p_fm": p_fm_out}

    # Tier +1 (`core_4laws_coupl`): 3 linear fast/mid coupling ratios
    vf_inc = np.array([eng2._exact_ma_diff(closes, f, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    vm_inc = np.array([eng2._exact_ma_diff(closes, m, side, k) for k in range(t0, j + 1)], dtype=np.float64)
    std_af = float(np.std(np.diff(vf_inc)))
    std_am = float(np.std(np.diff(vm_inc)))
    if std_af <= 1e-15:
        return out
    kappa_ratio = std_am / std_af
    role_drop_ratio = float(np.max(vm_raw_s2) - np.min(vm_raw_s2)) / max(v_max - v_min_s2, 1e-12)
    o_eq = float(p_fm["pk_g_raw"]) / max(0.5 * float(m - f) * vm_mean, 1e-12)
    if role_drop_ratio > 0.60 or o_eq < 1.62 or kappa_ratio > 0.78:
        return out
    out["core_4laws_coupl"] = {"passed": True, "p_fm": p_fm_out}

    # Tier +2 (`core_4laws_coupl_turn`): 2 loop-free crown/first-turn guards
    crown_ratio = float(vf_s1[-1]) / v_max
    idx_vmin = int(np.argmin(vf_s2))
    post_vmin_pre_j = vf_s2[idx_vmin + 1 : -1]
    if crown_ratio > 0.80 or (len(post_vmin_pre_j) > 0 and float(np.max(post_vmin_pre_j)) > 0.05 * v_max):
        return out
    out["core_4laws_coupl_turn"] = {"passed": True, "p_fm": p_fm_out}
    return out


# =====================================================================
# 3. Unified Bar Evaluator & Single-Pass Causal Scanner
# =====================================================================


def eval_bar_all_variants(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35
) -> Dict[str, Dict[str, bool]]:
    """Single-bar evaluation across all 9 Track 1 variants, Track 2 reference, and Combo unions."""
    t1_base = bool(eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)["passed"])
    t2_ref = bool(eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)["passed"])

    t1_map: Dict[str, bool] = {"base": t1_base}
    for vk in LOBO_VARIANTS:
        t1_map[vk] = bool(evaluate_lobo_variant(vk, ctx, j, side, f=f, m=m)["passed"])
    mc_res = evaluate_mincore_all_tiers(ctx, j, side, f=f, m=m)
    for vk in MINCORE_VARIANTS:
        t1_map[vk] = bool(mc_res[vk]["passed"])

    out: Dict[str, Dict[str, bool]] = {}
    for vk in VARIANTS:
        t1_ok = t1_map[vk]
        out[vk] = {
            "Track1_B4": t1_ok,
            "Track2_b5": t2_ref,
            "Combo_Union": bool(t1_ok or t2_ref),
        }
    return out


def scan_series_all_variants(
    ctx: Dict[str, Any],
    scale_key: str = "5_10_20",
    min_j: int = 0,
    use_fast_prefilter: bool = True,
) -> Dict[str, Any]:
    """
    Causal ascending scan returning:
      - `track1_by_variant[vk]`: independently wave-deduped `Track1_B4` signals for all 9 variants
      - `track2_b5`:             unchanged reference `Track2_b5` signal list
    """
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key}; expected one of {tuple(SCALES.keys())}")
    f, m, s = SCALES[scale_key]
    n = int(ctx["n"])

    # Scan base + Track2_b5 once via Run 196 reference scanner
    ref_scan = eng2.scan_series_dual_track(ctx, scale_key=scale_key, min_j=min_j)
    track1_by_var: Dict[str, List[Dict[str, Any]]] = {vk: [] for vk in VARIANTS}
    track1_by_var["base"] = list(ref_scan["track1_b4"])

    non_base_vars = tuple(vk for vk in VARIANTS if vk != "base")
    seen_t1: Dict[str, set[Tuple[int, int]]] = {vk: set() for vk in non_base_vars}

    t1_start = max(m + f + 2, int(min_j))
    seg_lens = ctx["seg_lens"]
    ma_m = ctx["smas"][m]
    atr = ctx["atr"]

    # Lossless velocity prefilter (`v_m >= 0.08` is strictly required by every variant; 0.0799 guards rounding)
    atr_safe = np.maximum(atr, 1e-9)
    vm_long = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        vm_long[1:] = (ma_m[1:] - ma_m[:-1]) / atr_safe[1:]

    for j in range(t1_start, n):
        if use_fast_prefilter and int(seg_lens[j]) < m + 3:
            continue
        for side in (1, -1):
            if use_fast_prefilter:
                v_approx = float(vm_long[j]) if side == 1 else float(-vm_long[j])
                if not (math.isfinite(v_approx) and v_approx >= 0.0799):
                    continue

            for vk in LOBO_VARIANTS:
                r_lobo = evaluate_lobo_variant(vk, ctx, j, side, f=f, m=m)
                if r_lobo["passed"]:
                    p_fm = r_lobo["p_fm"]
                    t0_u, tp_u = int(p_fm["t0"]), int(p_fm["t_pk"])
                    wk = (int(side), t0_u)
                    if wk not in seen_t1[vk]:
                        seen_t1[vk].add(wk)
                        track1_by_var[vk].append({
                            "j": int(j),
                            "side": int(side),
                            "t0": t0_u,
                            "t_pk": tp_u,
                            "track": "Track1_B4",
                            "scale": scale_key,
                        })

            mc_res = evaluate_mincore_all_tiers(ctx, j, side, f=f, m=m)
            for vk in MINCORE_VARIANTS:
                if mc_res[vk]["passed"]:
                    p_fm = mc_res[vk]["p_fm"]
                    t0_u, tp_u = int(p_fm["t0"]), int(p_fm["t_pk"])
                    wk = (int(side), t0_u)
                    if wk not in seen_t1[vk]:
                        seen_t1[vk].add(wk)
                        track1_by_var[vk].append({
                            "j": int(j),
                            "side": int(side),
                            "t0": t0_u,
                            "t_pk": tp_u,
                            "track": "Track1_B4",
                            "scale": scale_key,
                        })

    return {
        "track1_by_variant": track1_by_var,
        "track2_b5": list(ref_scan["track2_b5"]),
    }


# =====================================================================
# 4. Objective AST Complexity & Parameter Counter (`Base` vs `MinCore`)
# =====================================================================


def _extract_signed_number(node: ast.AST) -> Optional[float]:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _extract_signed_number(node.operand)
        return -inner if inner is not None else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _extract_signed_number(node.operand)
    return None


def _count_thresholds_in_ast(nodes: Sequence[ast.AST]) -> Tuple[int, List[float]]:
    """
    Count empirical numeric thresholds/constants using an identical deterministic rule:
    ignore tiny integers/structural multipliers {-1, 0, 1, 2, 3, 4, 10, 20},
    numerical epsilons (`<= 1e-6`), and trailing `round(..., 3)` precision arguments.
    """
    ignore_vals = {-1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 10.0, 20.0}
    raw_vals: List[float] = []

    class _Visitor(ast.NodeVisitor):
        def visit_Call(self, node: ast.Call) -> None:
            if isinstance(node.func, ast.Name) and node.func.id == "round":
                for arg in node.args[:1]:
                    self.visit(arg)
                return
            self.generic_visit(node)

        def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
            v = _extract_signed_number(node)
            if v is not None:
                if abs(v) > 1e-6 and v not in ignore_vals:
                    raw_vals.append(v)
                return
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant) -> None:
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                v = float(node.value)
                if abs(v) > 1e-6 and v not in ignore_vals:
                    raw_vals.append(v)

    vis = _Visitor()
    for nd in nodes:
        vis.visit(nd)
    uniq = sorted({round(v, 6) for v in raw_vals})
    return len(raw_vals), uniq


def compute_complexity_comparison() -> Dict[str, Any]:
    """Compare LOC and empirical threshold counts between V2 `Track1_B4` and `MinCore`."""
    v2_path = R196_DIR / "scurve_dual_track_engine_v2.py"
    v2_tree = ast.parse(v2_path.read_text(encoding="utf-8"))
    v2_fn_names = {
        "_compute_s1_dent_depths",
        "_eval_single_ma_steady_pure",
        "_eval_t1_pair_raw_corridor",
        "_eval_t1_ma_m_steady_accel",
        "_eval_t1_smooth_scurve_v3",
        "_eval_t1_pure_oeq_and_kappa_v2",
        "_eval_t1_windowed_tier",
        "evaluate_track1_b4",
    }
    v2_nodes: List[ast.AST] = []
    v2_loc = 0
    for node in v2_tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in v2_fn_names:
            v2_nodes.append(node)
            v2_loc += int((node.end_lineno or node.lineno) - node.lineno + 1)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target_id = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target_id = node.target.id
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                target_id = node.targets[0].id
            if target_id in ("_TIER_CFG", "_T1_CFG"):
                v2_nodes.append(node)
                v2_loc += int((node.end_lineno or node.lineno) - node.lineno + 1)

    v2_raw_n, v2_uniq = _count_thresholds_in_ast(v2_nodes)

    self_tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    fn_by_name = {
        node.name: node for node in self_tree.body if isinstance(node, ast.FunctionDef)
    }
    corridor_fn = fn_by_name["_eval_corridor_gold6"]
    mincore_fn = fn_by_name["evaluate_mincore_all_tiers"]
    corridor_lines = Path(__file__).read_text(encoding="utf-8").splitlines()

    # Exact active block line splits inside `evaluate_mincore_all_tiers`
    tier1_line = next(
        node.lineno for node in ast.walk(mincore_fn)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Subscript)
        and isinstance(node.targets[0].slice, ast.Constant)
        and node.targets[0].slice.value == "core_4laws_coupl"
    )
    tier2_line = next(
        node.lineno for node in ast.walk(mincore_fn)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Subscript)
        and isinstance(node.targets[0].slice, ast.Constant)
        and node.targets[0].slice.value == "core_4laws_coupl_turn"
    )
    # Use clean statement ranges around tier splits for transparent line counts
    mincore_start = mincore_fn.lineno
    mincore_end = mincore_fn.end_lineno or mincore_start

    # Locate comment anchors cleanly
    idx_t1_comment = next(i + 1 for i, ln in enumerate(corridor_lines) if "# Tier +1 (`core_4laws_coupl`)" in ln)
    idx_t2_comment = next(i + 1 for i, ln in enumerate(corridor_lines) if "# Tier +2 (`core_4laws_coupl_turn`)" in ln)
    assert mincore_start < idx_t1_comment < tier1_line < idx_t2_comment < tier2_line <= mincore_end

    corridor_loc = int((corridor_fn.end_lineno or corridor_fn.lineno) - corridor_fn.lineno + 1)
    core_4laws_loc = corridor_loc + (idx_t1_comment - mincore_start)
    core_coupl_loc = corridor_loc + (idx_t2_comment - mincore_start)
    core_turn_loc = corridor_loc + (mincore_end - mincore_start + 1)

    c_raw_corridor, c_uniq_corridor = _count_thresholds_in_ast([corridor_fn])
    mc_body_4laws = [st for st in mincore_fn.body if st.lineno < idx_t1_comment]
    mc_body_coupl = [st for st in mincore_fn.body if st.lineno < idx_t2_comment]
    mc_body_turn = list(mincore_fn.body)

    out_stats: Dict[str, Any] = {
        "base": {
            "loc": int(v2_loc),
            "threshold_occurrences": int(v2_raw_n),
            "unique_thresholds": len(v2_uniq),
            "loc_reduction_pct": 0.0,
            "param_reduction_pct": 0.0,
        }
    }
    for vk, loc_v, body_nodes in (
        ("core_4laws", core_4laws_loc, mc_body_4laws),
        ("core_4laws_coupl", core_coupl_loc, mc_body_coupl),
        ("core_4laws_coupl_turn", core_turn_loc, mc_body_turn),
    ):
        rn_mc, uq_mc = _count_thresholds_in_ast(body_nodes)
        all_uq = sorted(set(c_uniq_corridor) | set(uq_mc))
        occ_tot = int(c_raw_corridor + rn_mc)
        loc_red = 100.0 * (1.0 - float(loc_v) / float(v2_loc))
        par_red = 100.0 * (1.0 - float(len(all_uq)) / float(len(v2_uniq)))
        out_stats[vk] = {
            "loc": int(loc_v),
            "threshold_occurrences": int(occ_tot),
            "unique_thresholds": len(all_uq),
            "unique_values": all_uq,
            "loc_reduction_pct": round(loc_red, 1),
            "param_reduction_pct": round(par_red, 1),
        }
    return out_stats
