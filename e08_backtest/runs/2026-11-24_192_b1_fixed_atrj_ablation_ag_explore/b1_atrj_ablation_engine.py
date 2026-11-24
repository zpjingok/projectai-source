#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 192 · Parameterized Shared B1 Fixed-ATR[j] Ablation Engine
==============================================================
Read-only wrapper around Run 191 (`scurve_dual_track_engine.py`) and Run 185b (`f>=20`)
supporting exact single-variable comparison in `_eval_single_ma_steady_mode`:
  - `base`:            Run 191 exact behavior (dynamic `atr[x]` everywhere in B1).
  - `keep_fixed_atrj`: Variant A -- ONLY `v_all`, `v_s1` (windowed), and `v3_after`
                       denominators switched from dynamic `atr[x]` to fixed `atr[j]`.
  - `all_fixed_atrj`:  Variant B -- ALL velocity items inside B1 switched to fixed `atr[j]`.

Strictly read-only with respect to Run 191 and Run 185b.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R185B_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore"

for _p in (R191_DIR, R185B_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import scurve_dual_track_engine as eng191  # noqa: E402
import stunning_fms_turn_confirm_lego as r185b  # noqa: E402

SCALES: Dict[str, Tuple[int, int, int]] = {
    "5_10_20": (5, 10, 20),
    "10_20_35": (10, 20, 35),
    "20_35_50": (20, 35, 50),
}
MODES: Tuple[str, ...] = ("base", "keep_fixed_atrj", "all_fixed_atrj")
MODE_LABELS: Dict[str, str] = {
    "base": "Base",
    "keep_fixed_atrj": "A_KeepFixedAtrJ",
    "all_fixed_atrj": "B_AllFixedAtrJ",
}


def _vel_fixed(ma: np.ndarray, atr_j: float, side: int, k: int) -> float:
    return float(side * (ma[k] - ma[k - 1]) / atr_j)


def _eval_single_ma_steady_mode(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int = 20,
    window_t0: Optional[int] = None,
    window_tpk: Optional[int] = None,
    tier: str = "gold6",
    b1_mode: str = "base",
) -> Dict[str, Any]:
    """Parameterized B1 Single-MA Steady block for `base` vs `keep_fixed_atrj` (A) vs `all_fixed_atrj` (B)."""
    if b1_mode not in MODES:
        raise ValueError(f"Unknown b1_mode={b1_mode}")
    if b1_mode == "base":
        return eng191._eval_single_ma_steady_pure(
            ctx, j, side, p=p, window_t0=window_t0, window_tpk=window_tpk, tier=tier
        )

    cfg = eng191._TIER_CFG[tier]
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

    atr_j = max(float(atr[j]), 1e-9)
    use_all_fix = (b1_mode == "all_fixed_atrj")

    def vel_early(k: int) -> float:
        return _vel_fixed(ma, atr_j, side, k) if use_all_fix else eng191._vel_at(ma, atr, side, k)

    steady_len = 0
    k = j
    while (
        k > 1
        and int(seg_lens[k - 1]) >= p
        and math.isfinite(ma[k - 1])
        and vel_early(k) >= -0.025
    ):
        steady_len += 1
        k -= 1

    v_rec = [vel_early(x) for x in range(max(2, j - win_8 + 1), j + 1)]
    v_last4 = [vel_early(x) for x in range(max(2, j - last_n), j + 1)]
    v_now = vel_early(j)
    if v_now < 0.08 or float(np.mean(v_rec)) < 0.075 or min(v_last4) < -0.005:
        return {"passed": False, "reason": "not_steady_advancing", "steady_len": steady_len, "v_now": round(v_now, 3)}

    t_start = (
        window_t0 + 1
        if window_t0 is not None
        else max(p + 1, j - min(max(steady_len - 1, win_8), max(12, int(round(23 * scale)))))
    )
    # In BOTH A (keep_fixed_atrj) and B (all_fixed_atrj), keep-related block uses fixed atr_j!
    v_all = np.array([_vel_fixed(ma, atr_j, side, x) for x in range(t_start, j + 1)], dtype=np.float64)

    keep_ratio = 1.0
    if len(v_all) >= 4:
        idx_pk = int(np.argmax(v_all))
        v_max = float(v_all[idx_pk])
        v_min_after = float(np.min(v_all[idx_pk:]))
        drop_after = v_max - v_min_after
        keep_ratio = v_min_after / max(v_max, 1e-6)

        half_len = max(3, len(v_all) // 2)
        if window_tpk is not None and window_tpk >= t_start:
            v_s1 = np.array([_vel_fixed(ma, atr_j, side, x) for x in range(t_start, window_tpk + 1)], dtype=np.float64)
        else:
            v_s1 = v_all[:half_len]
        s1_mean = float(np.mean(v_s1)) if len(v_s1) > 0 else float(np.mean(v_all))

        v3_after = np.array(
            [
                float(side * (ma[x] - ma[x - 3]) / (3.0 * atr_j))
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
        vm_s1 = [vel_early(x) for x in range(window_t0 + 1, window_tpk + 1)]
        vm_s2 = [vel_early(x) for x in range(window_tpk + 1, j + 1)]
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


def _eval_t1_ma_m_steady_accel_mode(
    ctx: Dict[str, Any], j: int, side: int, m: int, t0: int, tpk: int, tier: str, b1_mode: str
) -> Dict[str, Any]:
    rm0 = _eval_single_ma_steady_mode(
        ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier, b1_mode=b1_mode
    )
    if not rm0["passed"]:
        return rm0

    closes = ctx["closes"]
    vm = np.array([eng191._exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    M = np.concatenate(([0.0], np.cumsum(vm)))
    s1 = int(tpk - t0)
    L = len(vm)
    if s1 < 2 or L - s1 < 2 or float(M[-1]) <= 1e-12:
        return {"passed": False, "reason": "short_or_flat_m"}

    vm_mean = float(np.mean(vm))
    if vm_mean <= 1e-12:
        return {"passed": False, "reason": "nonpos_vm_mean"}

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
            return {"passed": False, "reason": "m_all12_instab"}
    else:
        if min_vm_rel < -0.08:
            return {"passed": False, "reason": "m_neg_dip"}
        if s2_v_pit or s2_keep < 0.46 or sm2_s2_keep < 0.56:
            return {"passed": False, "reason": "m_s2_mid_stall"}
        if am_cv > 0.68 or r2_quad < 0.958:
            return {"passed": False, "reason": "m_jerky_unstable"}
        if s2_over_s1 < 1.06 or tail_over_head < 1.06 or convex_ratio < 0.065:
            return {"passed": False, "reason": "m_not_slow_accel"}
        if s2_over_s1 > 7.20 or convex_ratio > 1.46:
            return {"passed": False, "reason": "m_kink_over_accel"}

    return {**rm0, "passed": True, "convex_ratio": round(convex_ratio, 3)}


def _eval_t1_windowed_tier_mode(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str, b1_mode: str
) -> Dict[str, Any]:
    p_fm = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier)
    if not p_fm["passed"]:
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = _eval_t1_ma_m_steady_accel_mode(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier, b1_mode=b1_mode)
    if not rm_w["passed"]:
        return {"passed": False, "reason": rm_w["reason"], "p_fm": p_fm}

    rf_w = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rf_w["passed"]:
        return {"passed": False, "reason": rf_w["reason"], "p_fm": p_fm}

    rc_w = eng191._eval_t1_pure_oeq_and_kappa_v2(
        ctx, t0, tpk, j, side, f=f, m=m, tier=tier, convex_ratio=rm_w.get("convex_ratio")
    )
    if not rc_w["passed"]:
        return {"passed": False, "reason": rc_w["reason"], "p_fm": p_fm}

    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}


def evaluate_track1_b4_mode(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, b1_mode: str = "base"
) -> Dict[str, Any]:
    if b1_mode == "base":
        return eng191.evaluate_track1_b4(ctx, j, side, f=f, m=m)
    rm_single = _eval_single_ma_steady_mode(ctx, j, side, p=m, tier="all12", b1_mode=b1_mode)
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        return {"passed": False, "p_fm": None, "rm_single": rm_single}
    rf_single = eng191._eval_t1_smooth_scurve_v3(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
    if not rf_single["passed"]:
        return {"passed": False, "p_fm": None, "rm_single": rm_single}
    r_all12 = _eval_t1_windowed_tier_mode(ctx, j, side, f, m, tier="all12", b1_mode=b1_mode)
    if not r_all12["passed"]:
        return {"passed": False, "p_fm": None, "rm_single": rm_single}
    r_gold6 = _eval_t1_windowed_tier_mode(ctx, j, side, f, m, tier="gold6", b1_mode=b1_mode)
    if not r_gold6["passed"]:
        return {"passed": False, "p_fm": None, "rm_single": rm_single}
    return {"passed": True, "p_fm": r_gold6["p_fm"], "rf": r_gold6["rf"], "gold6_res": r_gold6, "rm_single": rm_single}


def evaluate_track2_b5_mode(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35, b1_mode: str = "base"
) -> Dict[str, Any]:
    if f > 10:
        ev = r185b.evaluate_stunning_fms_turn_confirm(ctx, j, side, f=f, m=m, s=s)
        ok = bool(ev.get("b5_all12_fms_carrier"))
        p_fm = ev.get("all12_res", {}).get("p_fm") if ok else None
        return {"passed": ok, "p_fm": p_fm}
    if b1_mode == "base":
        return eng191.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)

    rm_single = _eval_single_ma_steady_mode(ctx, j, side, p=m, tier="all12", b1_mode=b1_mode)
    if not rm_single.get("passed", False):
        return {"passed": False, "p_fm": None}
    rf_single = eng191._t2_eval_smooth_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None)
    if not rf_single.get("passed", False):
        return {"passed": False, "p_fm": None}

    p_fm = eng191._t2_eval_pair_allow_climb(ctx, j, side, f=f, m=m)
    if not p_fm.get("passed", False):
        return {"passed": False, "p_fm": None}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = _eval_single_ma_steady_mode(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier="all12", b1_mode=b1_mode)
    if not rm_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rf_w = eng191._t2_eval_smooth_allow_climb(
        ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, retr_hint=float(p_fm["retrace_ratio"])
    )
    if not rf_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rc_w = eng191._t2_eval_relvel_damping(ctx, t0, tpk, j, side, f=f, m=m)
    if not rc_w.get("passed", False):
        return {"passed": False, "p_fm": None}
    rb_w = eng191._t2_eval_four_beat(ctx, t0, tpk, j, side, f=f, m=m, p_fm=p_fm, rf=rf_w)
    if not rb_w.get("passed", False):
        return {"passed": False, "p_fm": None}

    vf_now = (
        eng191._exact_ma_diff_h(ctx["closes"], f, side, j, 1)
        * (float(f) / 10.0)
        / max(float(ctx["atr"][j]), 1e-9)
    )
    if (
        float(p_fm["retrace_ratio"]) < eng191._T2_QUALITY_CFG["premature_min_retr"]
        and vf_now < eng191._T2_QUALITY_CFG["premature_min_vf_atr"]
    ):
        return {"passed": False, "p_fm": None}

    carrier = eng191._t2_eval_mid_slow_carrier(ctx, t0, tpk, j, side, m=m, s=s)
    if not carrier.get("passed", False):
        return {"passed": False, "p_fm": None}

    return {"passed": True, "p_fm": p_fm}


def scan_series_b1_ablation(
    ctx: Dict[str, Any], scale_key: str, min_j: int = 0
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Causal ascending scan across all 3 B1 modes (`base`, `keep_fixed_atrj`, `all_fixed_atrj`),
    caching mode-invariant downstream geometry per bar so runtime stays low with exact parity.
    """
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key}")
    f, m, s = SCALES[scale_key]
    n = int(ctx["n"])

    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)

    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        md: {"track1_b4": [], "track2_b5": []} for md in MODES
    }
    seen_t1: Dict[str, set[Tuple[int, int]]] = {md: set() for md in MODES}
    seen_t2: Dict[str, set[Tuple[int, int]]] = {md: set() for md in MODES}

    for j in range(loop_lo, n):
        for side in (1, -1):
            # --- Track 1 (all 3 modes share identical ATR-independent rf_single & corridor) ---
            if j >= t1_start:
                rm1_by_m = {
                    md: _eval_single_ma_steady_mode(ctx, j, side, p=m, tier="all12", b1_mode=md)
                    for md in MODES
                }
                pass_m_1 = [md for md in MODES if rm1_by_m[md]["passed"] and rm1_by_m[md]["is_onset_age"]]
                if pass_m_1:
                    rf_single = eng191._eval_t1_smooth_scurve_v3(
                        ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12"
                    )
                    if rf_single["passed"]:
                        p_a = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
                        if p_a["passed"]:
                            t0_a, tp_a = int(p_a["t0"]), int(p_a["t_pk"])
                            rf_a = eng191._eval_t1_smooth_scurve_v3(
                                ctx, j, side, p=f, window_t0=t0_a, window_tpk=tp_a, tier="all12"
                            )
                            if rf_a["passed"]:
                                pass_m_a: List[str] = []
                                for md in pass_m_1:
                                    rm_a = _eval_t1_ma_m_steady_accel_mode(
                                        ctx, j, side, m=m, t0=t0_a, tpk=tp_a, tier="all12", b1_mode=md
                                    )
                                    if rm_a["passed"]:
                                        rc_a = eng191._eval_t1_pure_oeq_and_kappa_v2(
                                            ctx, t0_a, tp_a, j, side, f=f, m=m, tier="all12",
                                            convex_ratio=rm_a.get("convex_ratio"),
                                        )
                                        if rc_a["passed"]:
                                            pass_m_a.append(md)
                                if pass_m_a:
                                    p_g = eng191._eval_t1_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="gold6")
                                    if p_g["passed"]:
                                        t0_g, tp_g = int(p_g["t0"]), int(p_g["t_pk"])
                                        rf_g = eng191._eval_t1_smooth_scurve_v3(
                                            ctx, j, side, p=f, window_t0=t0_g, window_tpk=tp_g, tier="gold6"
                                        )
                                        if rf_g["passed"]:
                                            for md in pass_m_a:
                                                rm_g = _eval_t1_ma_m_steady_accel_mode(
                                                    ctx, j, side, m=m, t0=t0_g, tpk=tp_g, tier="gold6", b1_mode=md
                                                )
                                                if not rm_g["passed"]:
                                                    continue
                                                rc_g = eng191._eval_t1_pure_oeq_and_kappa_v2(
                                                    ctx, t0_g, tp_g, j, side, f=f, m=m, tier="gold6",
                                                    convex_ratio=rm_g.get("convex_ratio"),
                                                )
                                                if rc_g["passed"]:
                                                    wk1 = (side, t0_g)
                                                    if wk1 not in seen_t1[md]:
                                                        seen_t1[md].add(wk1)
                                                        out[md]["track1_b4"].append({
                                                            "j": int(j),
                                                            "side": int(side),
                                                            "t0": t0_g,
                                                            "t_pk": tp_g,
                                                            "track": "Track1_B4",
                                                            "scale": scale_key,
                                                        })

            # --- Track 2 ---
            if j >= t2_start:
                if f > 10:
                    t2 = evaluate_track2_b5_mode(ctx, j, side, f=f, m=m, s=s, b1_mode="base")
                    if t2["passed"]:
                        p_fm2 = t2["p_fm"]
                        t0_2, tp_2 = int(p_fm2["t0"]), int(p_fm2["t_pk"])
                        wk2 = (t0_2, side)
                        for md in MODES:
                            if wk2 not in seen_t2[md]:
                                seen_t2[md].add(wk2)
                                out[md]["track2_b5"].append({
                                    "j": int(j),
                                    "side": int(side),
                                    "t0": t0_2,
                                    "t_pk": tp_2,
                                    "track": "Track2_b5",
                                    "scale": scale_key,
                                })
                else:
                    rm2_by_m = {
                        md: _eval_single_ma_steady_mode(ctx, j, side, p=m, tier="all12", b1_mode=md)
                        for md in MODES
                    }
                    pass2_m1 = [md for md in MODES if rm2_by_m[md].get("passed", False)]
                    if pass2_m1:
                        rf2_s = eng191._t2_eval_smooth_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None)
                        if rf2_s.get("passed", False):
                            p2_fm = eng191._t2_eval_pair_allow_climb(ctx, j, side, f=f, m=m)
                            if p2_fm.get("passed", False):
                                t0_2, tp_2 = int(p2_fm["t0"]), int(p2_fm["t_pk"])
                                # Fast shared checks independent of rm_w: rf_w, rc_w, rb_w, vf_now, carrier
                                rf2_w = eng191._t2_eval_smooth_allow_climb(
                                    ctx, j, side, p=f, window_t0=t0_2, window_tpk=tp_2,
                                    retr_hint=float(p2_fm["retrace_ratio"]),
                                )
                                if rf2_w.get("passed", False):
                                    rc2_w = eng191._t2_eval_relvel_damping(ctx, t0_2, tp_2, j, side, f=f, m=m)
                                    if rc2_w.get("passed", False):
                                        rb2_w = eng191._t2_eval_four_beat(
                                            ctx, t0_2, tp_2, j, side, f=f, m=m, p_fm=p2_fm, rf=rf2_w
                                        )
                                        if rb2_w.get("passed", False):
                                            vf_now = (
                                                eng191._exact_ma_diff_h(ctx["closes"], f, side, j, 1)
                                                * (float(f) / 10.0)
                                                / max(float(ctx["atr"][j]), 1e-9)
                                            )
                                            if not (
                                                float(p2_fm["retrace_ratio"]) < eng191._T2_QUALITY_CFG["premature_min_retr"]
                                                and vf_now < eng191._T2_QUALITY_CFG["premature_min_vf_atr"]
                                            ):
                                                car2 = eng191._t2_eval_mid_slow_carrier(
                                                    ctx, t0_2, tp_2, j, side, m=m, s=s
                                                )
                                                if car2.get("passed", False):
                                                    for md in pass2_m1:
                                                        rm2_w = _eval_single_ma_steady_mode(
                                                            ctx, j, side, p=m, window_t0=t0_2, window_tpk=tp_2,
                                                            tier="all12", b1_mode=md,
                                                        )
                                                        if rm2_w.get("passed", False):
                                                            wk2 = (t0_2, side)
                                                            if wk2 not in seen_t2[md]:
                                                                seen_t2[md].add(wk2)
                                                                out[md]["track2_b5"].append({
                                                                    "j": int(j),
                                                                    "side": int(side),
                                                                    "t0": t0_2,
                                                                    "t_pk": tp_2,
                                                                    "track": "Track2_b5",
                                                                    "scale": scale_key,
                                                                })

    return out
