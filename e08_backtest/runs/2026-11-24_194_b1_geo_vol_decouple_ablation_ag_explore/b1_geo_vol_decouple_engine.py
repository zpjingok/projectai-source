#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 194 · Decoupled B1 Zero-ATR Pure Geometry vs Explicit Volatility Gate Engine
================================================================================
Strict read-only wrapper around Run 191 (`scurve_dual_track_engine.py`):
  - Decouples B1 `_eval_single_ma_steady_pure` slope retention into:
      1) `keep_geo = min(dMA_raw[pk_raw:]) / max(dMA_raw[pk_raw], 1e-12)` (zero-ATR)
      2) Explicit volatility contraction / no-expansion ratios:
         - `v1_atr_j_vs_pk`: atr[j] / atr[t_start + idx_pk_raw]
         - `v2_s2_vs_s1_atr`: mean(atr[t_pk..j]) / mean(atr[t0..t_pk])
         - `v3_j_vs_tpk_atr`: atr[j] / atr[t_pk]
  - Preserves Base `smooth_decel_ok`, `drop_after >= 0.075`, and `dead_flat` on `v_dyn`
    so Run 192's atr[j] distortion on absolute speed floors never occurs.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
if str(R191_DIR) not in sys.path:
    sys.path.insert(0, str(R191_DIR))

import scurve_dual_track_engine as eng191  # noqa: E402

SCALES: Dict[str, Tuple[int, int, int]] = {
    "5_10_20": (5, 10, 20),
    "10_20_35": (10, 20, 35),
}

VARIANTS: Tuple[str, ...] = (
    "base",
    "g0_pure_geo",
    "g0_v1_115",
    "g0_v1_105",
    "g0_v2_110",
    "g1_relax42",
    "g1_relax42_v1_105",
    "g1_relax42_v1_115",
    "g1_relax42_v2_105",
    "base_v2_110",
)

VAR_LABELS: Dict[str, str] = {
    "base": "Base",
    "g0_pure_geo": "G0_PureGeo",
    "g0_v1_115": "G0_V1_115",
    "g0_v1_105": "G0_V1_105",
    "g0_v2_110": "G0_V2_110",
    "g1_relax42": "G1_Rel42",
    "g1_relax42_v1_105": "G1_Rel42_V1_105",
    "g1_relax42_v1_115": "G1_Rel42_V1_115",
    "g1_relax42_v2_105": "G1_Rel42_V2_105",
    "base_v2_110": "Base_V2_110",
}


def _eval_single_ma_steady_decoupled_bundle(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 20,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """
    Evaluate all B1 rules simultaneously across every `VARIANTS` item cleanly without redundant ATR/SMA work.
    Applies `keep` and `v1` gating inside B1; `v2` is checked separately once `(t0, t_pk)` is resolved.
    """
    def _fail(reason: str) -> Dict[str, Any]:
        return {
            "early_fail": True,
            "pass_by_v": {vk: False for vk in VARIANTS},
            "is_onset_age": False,
            "steady_len": 0,
            "keep_dyn": 1.0,
            "keep_geo": 1.0,
            "v1_atr_j_vs_pk": 1.0,
            "reason": reason,
        }

    cfg = eng191._TIER_CFG[tier]
    smas, atr, seg_lens = ctx["smas"], ctx["atr"], ctx["seg_lens"]
    if p not in smas:
        return _fail(f"missing_ma_{p}")
    ma = smas[p]
    scale = p / 20.0
    min_b = max(4, int(round(cfg["min_steady_unit"] * scale)))
    max_b = max(11, int(round(cfg["max_steady_unit"] * scale)))
    win_8 = max(4, int(round(8 * scale)))
    last_n = max(2, int(round(4 * scale)))

    if j < p + 3 or int(seg_lens[j]) < p + 3 or not math.isfinite(ma[max(1, j - win_8)]):
        return _fail("warmup")

    steady_len = 0
    k = j
    while (
        k > 1
        and int(seg_lens[k - 1]) >= p
        and math.isfinite(ma[k - 1])
        and eng191._vel_at(ma, atr, side, k) >= -0.025
    ):
        steady_len += 1
        k -= 1

    v_rec = [eng191._vel_at(ma, atr, side, x) for x in range(max(2, j - win_8 + 1), j + 1)]
    v_last4 = [eng191._vel_at(ma, atr, side, x) for x in range(max(2, j - last_n), j + 1)]
    v_now = eng191._vel_at(ma, atr, side, j)
    if v_now < 0.08 or float(np.mean(v_rec)) < 0.075 or min(v_last4) < -0.005:
        return _fail("not_steady_advancing")

    t_start = (
        window_t0 + 1
        if window_t0 is not None
        else max(p + 1, j - min(max(steady_len - 1, win_8), max(12, int(round(23 * scale)))))
    )
    v_all = np.array([eng191._vel_at(ma, atr, side, x) for x in range(t_start, j + 1)], dtype=np.float64)

    # First check segments/window floors that are identical across all variants
    if window_t0 is not None and window_tpk is not None:
        if not (min_b <= steady_len <= max_b):
            return _fail(f"steady_len_out({steady_len})")
        vm_s1 = [eng191._vel_at(ma, atr, side, x) for x in range(window_t0 + 1, window_tpk + 1)]
        vm_s2 = [eng191._vel_at(ma, atr, side, x) for x in range(window_tpk + 1, j + 1)]
        if not vm_s1 or not vm_s2:
            return _fail("empty_segments")
        if (
            min(vm_s1) < cfg["min_vm_s1"]
            or min(vm_s2) < cfg["min_vm_s2"]
            or vm_s2[-1] < cfg["min_vm_j"]
            or (cfg["min_vm_ratio_j_vs_s1"] > 0.0 and vm_s2[-1] < cfg["min_vm_ratio_j_vs_s1"] * float(np.mean(vm_s1)))
        ):
            return _fail("vm_segment_floor")

    keep_dyn = 1.0
    keep_geo = 1.0
    v1_atr_j_vs_pk = 1.0
    drop_after_dyn = 0.0
    smooth_decel_ok_dyn = False

    if len(v_all) >= 4:
        idx_pk = int(np.argmax(v_all))
        v_max = float(v_all[idx_pk])
        v_min_after = float(np.min(v_all[idx_pk:]))
        drop_after_dyn = v_max - v_min_after
        keep_dyn = v_min_after / max(v_max, 1e-6)

        half_len = max(3, len(v_all) // 2)
        if window_tpk is not None and window_tpk >= t_start:
            v_s1 = np.array([eng191._vel_at(ma, atr, side, x) for x in range(t_start, window_tpk + 1)], dtype=np.float64)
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

        idx_min_after = idx_pk + int(np.argmin(v_all[idx_pk:]))
        pre_pk_keep = 1.0
        if idx_pk >= 2:
            run_m = 0.0
            for val in v_all[: idx_pk + 1]:
                run_m = max(run_m, float(val))
                if run_m > 0.08:
                    pre_pk_keep = min(pre_pk_keep, float(val) / run_m)
        tail_allow = max(4, int(round(5 * scale)))
        smooth_decel_ok_dyn = bool(
            bool(cfg["allow_smooth_decel"])
            and pre_pk_keep >= 0.73
            and float(np.mean(v_all[: max(idx_pk + 1, half_len)])) >= 0.18
            and v_min_after >= 0.060
            and min_v3_after >= 0.090
            and idx_min_after >= len(v_all) - tail_allow
        )

        # Pure zero-ATR geometry on the exact same [t_start..j] window
        d_raw = np.array([float(side * (ma[x] - ma[x - 1])) for x in range(t_start, j + 1)], dtype=np.float64)
        max_raw_val = float(np.max(d_raw))
        if not math.isfinite(max_raw_val):
            idx_pk_raw = int(np.argmax(d_raw))
        else:
            tol_raw = 1e-12 * max(abs(max_raw_val), 1.0)
            idx_pk_raw = next(idx for idx, val in enumerate(d_raw) if float(val) >= max_raw_val - tol_raw)
        v_max_raw = float(d_raw[idx_pk_raw])
        v_min_after_raw = float(np.min(d_raw[idx_pk_raw:]))
        keep_geo = v_min_after_raw / max(v_max_raw, 1e-12)
        v1_atr_j_vs_pk = float(atr[j]) / max(float(atr[t_start + idx_pk_raw]), 1e-9)

        max_dv = float(np.max(np.diff(v_all))) if len(v_all) > 1 else 0.0
        dead_flat_base = (keep_dyn < 0.95 and len(v_s1) >= 6 and s1_mean < 0.035 and max_dv > 0.16)
        dead_flat_geo = (keep_geo < 0.95 and len(v_s1) >= 6 and s1_mean < 0.035 and max_dv > 0.16)
    else:
        dead_flat_base = False
        dead_flat_geo = False

    is_onset_age = bool(min_b <= steady_len <= max_b)

    pass_by_v: Dict[str, bool] = {}
    for vk in VARIANTS:
        if vk in ("base", "base_v2_110"):
            kr, min_kr, df_flag = keep_dyn, cfg["min_keep_ratio"], dead_flat_base
        elif vk.startswith("g0_"):
            kr, min_kr, df_flag = keep_geo, cfg["min_keep_ratio"], dead_flat_geo
        else:
            kr, min_kr, df_flag = keep_geo, 0.42, dead_flat_geo

        if len(v_all) >= 4:
            if kr < min_kr and (tier == "gold6" or drop_after_dyn >= 0.075):
                if not smooth_decel_ok_dyn:
                    pass_by_v[vk] = False
                    continue
            if df_flag:
                pass_by_v[vk] = False
                continue

        if vk in ("g0_v1_115", "g1_relax42_v1_115") and v1_atr_j_vs_pk > 1.15:
            pass_by_v[vk] = False
            continue
        if vk in ("g0_v1_105", "g1_relax42_v1_105") and v1_atr_j_vs_pk > 1.05:
            pass_by_v[vk] = False
            continue
        pass_by_v[vk] = True

    return {
        "early_fail": False,
        "pass_by_v": pass_by_v,
        "is_onset_age": is_onset_age,
        "steady_len": int(steady_len),
        "keep_dyn": float(keep_dyn),
        "keep_geo": float(keep_geo),
        "v1_atr_j_vs_pk": float(v1_atr_j_vs_pk),
    }


def _compute_wave_vol_metrics(ctx: Dict[str, Any], t0: int, t_pk: int, j: int) -> Tuple[float, float]:
    atr = ctx["atr"]
    s1_mean_atr = float(np.mean(atr[t0 : t_pk + 1]))
    s2_mean_atr = float(np.mean(atr[t_pk : j + 1]))
    v2_s2_vs_s1 = s2_mean_atr / max(s1_mean_atr, 1e-9)
    v3_j_vs_tpk = float(atr[j]) / max(float(atr[t_pk]), 1e-9)
    return float(v2_s2_vs_s1), float(v3_j_vs_tpk)


def _passes_wave_v2(v2_s2_vs_s1: float, vk: str) -> bool:
    if vk in ("g0_v2_110", "base_v2_110"):
        return bool(v2_s2_vs_s1 <= 1.10)
    if vk == "g1_relax42_v2_105":
        return bool(v2_s2_vs_s1 <= 1.05)
    return True


def evaluate_track1_b4_var(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, var_key: str = "base"
) -> Dict[str, Any]:
    if var_key == "base":
        ev = eng191.evaluate_track1_b4(ctx, j, side, f=f, m=m)
        if not ev["passed"]:
            return {"passed": False, "p_fm": None, "diag": None}
        bd = _eval_single_ma_steady_decoupled_bundle(
            ctx, j, side, p=m, window_t0=int(ev["p_fm"]["t0"]), window_tpk=int(ev["p_fm"]["t_pk"]), tier="gold6"
        )
        v2, v3 = _compute_wave_vol_metrics(ctx, int(ev["p_fm"]["t0"]), int(ev["p_fm"]["t_pk"]), j)
        return {
            "passed": True,
            "p_fm": ev["p_fm"],
            "diag": {
                "keep_dyn": bd["keep_dyn"],
                "keep_geo": bd["keep_geo"],
                "v1": bd["v1_atr_j_vs_pk"],
                "v2": v2,
                "v3": v3,
            },
        }

    rm1 = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, tier="all12")
    if not rm1["pass_by_v"][var_key] or not rm1["is_onset_age"]:
        return {"passed": False, "p_fm": None, "diag": None}
    rf1 = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
    if not rf1["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}

    p_a = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
    if not p_a["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    t0_a, tp_a = int(p_a["t0"]), int(p_a["t_pk"])
    rf_a = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0_a, window_tpk=tp_a, tier="all12")
    if not rf_a["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    rm_a = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0_a, window_tpk=tp_a, tier="all12")
    if not rm_a["pass_by_v"][var_key]:
        return {"passed": False, "p_fm": None, "diag": None}
    m_res_a = _check_price_only_ma_m_accel(ctx["closes"], j, side, m=m, t0=t0_a, tpk=tp_a, tier="all12")
    if not m_res_a["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    rc_a = eng191._eval_t1_pure_oeq_and_kappa_v2(
        ctx, t0_a, tp_a, j, side, f=f, m=m, tier="all12", convex_ratio=m_res_a["convex_ratio"]
    )
    if not rc_a["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}

    p_g = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="gold6")
    if not p_g["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    t0_g, tp_g = int(p_g["t0"]), int(p_g["t_pk"])
    rf_g = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0_g, window_tpk=tp_g, tier="gold6")
    if not rf_g["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    rm_g = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0_g, window_tpk=tp_g, tier="gold6")
    if not rm_g["pass_by_v"][var_key]:
        return {"passed": False, "p_fm": None, "diag": None}
    m_res_g = _check_price_only_ma_m_accel(ctx["closes"], j, side, m=m, t0=t0_g, tpk=tp_g, tier="gold6")
    if not m_res_g["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    rc_g = eng191._eval_t1_pure_oeq_and_kappa_v2(
        ctx, t0_g, tp_g, j, side, f=f, m=m, tier="gold6", convex_ratio=m_res_g["convex_ratio"]
    )
    if not rc_g["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}

    v2, v3 = _compute_wave_vol_metrics(ctx, t0_g, tp_g, j)
    if not _passes_wave_v2(v2, var_key):
        return {"passed": False, "p_fm": None, "diag": None}

    return {
        "passed": True,
        "p_fm": p_g,
        "diag": {
            "keep_dyn": rm_g["keep_dyn"],
            "keep_geo": rm_g["keep_geo"],
            "v1": rm_g["v1_atr_j_vs_pk"],
            "v2": v2,
            "v3": v3,
        },
    }


def _check_price_only_ma_m_accel(
    closes: np.ndarray, j: int, side: int, m: int, t0: int, tpk: int, tier: str
) -> Dict[str, Any]:
    """Exact copy of Run 191 `_eval_t1_ma_m_steady_accel` lines 618-697 (pure zero-ATR mid-MA geometry)."""
    vm = np.array([eng191._exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    M = np.concatenate(([0.0], np.cumsum(vm)))
    s1 = int(tpk - t0)
    L = len(vm)
    if s1 < 2 or L - s1 < 2 or float(M[-1]) <= 1e-12:
        return {"passed": False}

    vm_mean = float(np.mean(vm))
    if vm_mean <= 1e-12:
        return {"passed": False}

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
            return {"passed": False}
    else:
        if min_vm_rel < -0.08:
            return {"passed": False}
        if s2_v_pit or s2_keep < 0.46 or sm2_s2_keep < 0.56:
            return {"passed": False}
        if am_cv > 0.68 or r2_quad < 0.958:
            return {"passed": False}
        if s2_over_s1 < 1.06 or tail_over_head < 1.06 or convex_ratio < 0.065:
            return {"passed": False}
        if s2_over_s1 > 7.20 or convex_ratio > 1.46:
            return {"passed": False}

    return {"passed": True, "convex_ratio": round(convex_ratio, 3)}


def evaluate_track2_b5_var(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35, var_key: str = "base"
) -> Dict[str, Any]:
    if var_key == "base":
        ev = eng191.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
        if not ev["passed"]:
            return {"passed": False, "p_fm": None, "diag": None}
        t0, tp = int(ev["p_fm"]["t0"]), int(ev["p_fm"]["t_pk"])
        bd = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0, window_tpk=tp, tier="all12")
        v2, v3 = _compute_wave_vol_metrics(ctx, t0, tp, j)
        return {
            "passed": True,
            "p_fm": ev["p_fm"],
            "diag": {"keep_dyn": bd["keep_dyn"], "keep_geo": bd["keep_geo"], "v1": bd["v1_atr_j_vs_pk"], "v2": v2, "v3": v3},
        }

    rm1 = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, tier="all12")
    if not rm1["pass_by_v"][var_key]:
        return {"passed": False, "p_fm": None, "diag": None}
    rf1 = eng191._t2_eval_smooth_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None)
    if not rf1.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}

    p_fm = eng191._t2_eval_pair_allow_climb(ctx, j, side, f=f, m=m)
    if not p_fm.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}
    t0, tp = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0, window_tpk=tp, tier="all12")
    if not rm_w["pass_by_v"][var_key]:
        return {"passed": False, "p_fm": None, "diag": None}
    rf_w = eng191._t2_eval_smooth_allow_climb(
        ctx, j, side, p=f, window_t0=t0, window_tpk=tp, retr_hint=float(p_fm["retrace_ratio"])
    )
    if not rf_w.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}
    rc_w = eng191._t2_eval_relvel_damping(ctx, t0, tp, j, side, f=f, m=m)
    if not rc_w.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}
    rb_w = eng191._t2_eval_four_beat(ctx, t0, tp, j, side, f=f, m=m, p_fm=p_fm, rf=rf_w)
    if not rb_w.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}

    vf_now = (
        eng191._exact_ma_diff_h(ctx["closes"], f, side, j, 1)
        * (float(f) / 10.0)
        / max(float(ctx["atr"][j]), 1e-9)
    )
    if (
        float(p_fm["retrace_ratio"]) < eng191._T2_QUALITY_CFG["premature_min_retr"]
        and vf_now < eng191._T2_QUALITY_CFG["premature_min_vf_atr"]
    ):
        return {"passed": False, "p_fm": None, "diag": None}

    car = eng191._t2_eval_mid_slow_carrier(ctx, t0, tp, j, side, m=m, s=s)
    if not car.get("passed", False):
        return {"passed": False, "p_fm": None, "diag": None}

    v2, v3 = _compute_wave_vol_metrics(ctx, t0, tp, j)
    if not _passes_wave_v2(v2, var_key):
        return {"passed": False, "p_fm": None, "diag": None}

    return {
        "passed": True,
        "p_fm": p_fm,
        "diag": {"keep_dyn": rm_w["keep_dyn"], "keep_geo": rm_w["keep_geo"], "v1": rm_w["v1_atr_j_vs_pk"], "v2": v2, "v3": v3},
    }


def scan_series_geo_vol_ablation(
    ctx: Dict[str, Any], scale_key: str, min_j: int = 0
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Strictly causal single-pass scan across all 10 decoupled geometry/volatility variants.
    Shares all ATR-independent downstream geometry across variants per bar.
    """
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key}")
    f, m, s = SCALES[scale_key]
    n = int(ctx["n"])

    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)

    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS
    }
    seen_t1: Dict[str, set[Tuple[int, int]]] = {vk: set() for vk in VARIANTS}
    seen_t2: Dict[str, set[Tuple[int, int]]] = {vk: set() for vk in VARIANTS}

    closes = ctx["closes"]
    for j in range(loop_lo, n):
        for side in (1, -1):
            # --- Track 1 ---
            if j >= t1_start:
                rm1 = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, tier="all12")
                if rm1["is_onset_age"]:
                    pass1 = [vk for vk in VARIANTS if rm1["pass_by_v"][vk]]
                    if pass1:
                        rf1 = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
                        if rf1["passed"]:
                            p_a = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
                            if p_a["passed"]:
                                t0_a, tp_a = int(p_a["t0"]), int(p_a["t_pk"])
                                rf_a = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0_a, window_tpk=tp_a, tier="all12")
                                if rf_a["passed"]:
                                    m_res_a = _check_price_only_ma_m_accel(closes, j, side, m=m, t0=t0_a, tpk=tp_a, tier="all12")
                                    if m_res_a["passed"]:
                                        rc_a = eng191._eval_t1_pure_oeq_and_kappa_v2(
                                            ctx, t0_a, tp_a, j, side, f=f, m=m, tier="all12", convex_ratio=m_res_a["convex_ratio"]
                                        )
                                        if rc_a["passed"]:
                                            rm_a = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0_a, window_tpk=tp_a, tier="all12")
                                            pass_a = [vk for vk in pass1 if rm_a["pass_by_v"][vk]]
                                            if pass_a:
                                                p_g = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="gold6")
                                                if p_g["passed"]:
                                                    t0_g, tp_g = int(p_g["t0"]), int(p_g["t_pk"])
                                                    rf_g = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0_g, window_tpk=tp_g, tier="gold6")
                                                    if rf_g["passed"]:
                                                        m_res_g = _check_price_only_ma_m_accel(closes, j, side, m=m, t0=t0_g, tpk=tp_g, tier="gold6")
                                                        if m_res_g["passed"]:
                                                            rc_g = eng191._eval_t1_pure_oeq_and_kappa_v2(
                                                                ctx, t0_g, tp_g, j, side, f=f, m=m, tier="gold6", convex_ratio=m_res_g["convex_ratio"]
                                                            )
                                                            if rc_g["passed"]:
                                                                rm_g = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, window_t0=t0_g, window_tpk=tp_g, tier="gold6")
                                                                v2, v3 = _compute_wave_vol_metrics(ctx, t0_g, tp_g, j)
                                                                wk1 = (int(side), t0_g)
                                                                for vk in pass_a:
                                                                    if wk1 in seen_t1[vk]:
                                                                        continue
                                                                    if rm_g["pass_by_v"][vk] and _passes_wave_v2(v2, vk):
                                                                        seen_t1[vk].add(wk1)
                                                                        out[vk]["track1_b4"].append({
                                                                            "j": int(j),
                                                                            "side": int(side),
                                                                            "t0": t0_g,
                                                                            "t_pk": tp_g,
                                                                            "track": "Track1_B4",
                                                                            "scale": scale_key,
                                                                            "keep_dyn": rm_g["keep_dyn"],
                                                                            "keep_geo": rm_g["keep_geo"],
                                                                            "v1": rm_g["v1_atr_j_vs_pk"],
                                                                            "v2": v2,
                                                                            "v3": v3,
                                                                        })

            # --- Track 2 ---
            if j >= t2_start:
                rm2_1 = _eval_single_ma_steady_decoupled_bundle(ctx, j, side, p=m, tier="all12")
                pass2_1 = [vk for vk in VARIANTS if rm2_1["pass_by_v"][vk]]
                if pass2_1:
                    rf2_1 = eng191._t2_eval_smooth_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None)
                    if rf2_1.get("passed", False):
                        p2 = eng191._t2_eval_pair_allow_climb(ctx, j, side, f=f, m=m)
                        if p2.get("passed", False):
                            t0_2, tp_2 = int(p2["t0"]), int(p2["t_pk"])
                            rf2_w = eng191._t2_eval_smooth_allow_climb(
                                ctx, j, side, p=f, window_t0=t0_2, window_tpk=tp_2, retr_hint=float(p2["retrace_ratio"])
                            )
                            if rf2_w.get("passed", False):
                                rc2_w = eng191._t2_eval_relvel_damping(ctx, t0_2, tp_2, j, side, f=f, m=m)
                                if rc2_w.get("passed", False):
                                    rb2_w = eng191._t2_eval_four_beat(ctx, t0_2, tp_2, j, side, f=f, m=m, p_fm=p2, rf=rf2_w)
                                    if rb2_w.get("passed", False):
                                        vf_now = (
                                            eng191._exact_ma_diff_h(closes, f, side, j, 1)
                                            * (float(f) / 10.0)
                                            / max(float(ctx["atr"][j]), 1e-9)
                                        )
                                        if not (
                                            float(p2["retrace_ratio"]) < eng191._T2_QUALITY_CFG["premature_min_retr"]
                                            and vf_now < eng191._T2_QUALITY_CFG["premature_min_vf_atr"]
                                        ):
                                            car2 = eng191._t2_eval_mid_slow_carrier(ctx, t0_2, tp_2, j, side, m=m, s=s)
                                            if car2.get("passed", False):
                                                rm2_w = _eval_single_ma_steady_decoupled_bundle(
                                                    ctx, j, side, p=m, window_t0=t0_2, window_tpk=tp_2, tier="all12"
                                                )
                                                v2, v3 = _compute_wave_vol_metrics(ctx, t0_2, tp_2, j)
                                                wk2 = (t0_2, int(side))
                                                for vk in pass2_1:
                                                    if wk2 in seen_t2[vk]:
                                                        continue
                                                    if rm2_w["pass_by_v"][vk] and _passes_wave_v2(v2, vk):
                                                        seen_t2[vk].add(wk2)
                                                        out[vk]["track2_b5"].append({
                                                            "j": int(j),
                                                            "side": int(side),
                                                            "t0": t0_2,
                                                            "t_pk": tp_2,
                                                            "track": "Track2_b5",
                                                            "scale": scale_key,
                                                            "keep_dyn": rm2_w["keep_dyn"],
                                                            "keep_geo": rm2_w["keep_geo"],
                                                            "v1": rm2_w["v1_atr_j_vs_pk"],
                                                            "v2": v2,
                                                            "v3": v3,
                                                        })
    return out
