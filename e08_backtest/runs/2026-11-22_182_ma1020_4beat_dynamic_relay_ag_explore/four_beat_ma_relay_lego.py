#!/usr/bin/env python3
"""
Run 182: 4-Beat Two-Line Dynamic Relay Operator (`MA(f, m)`)
=============================================================
Strict D-59 zero-P&L pattern-recognition module. Pure OHLC + causal SMA + ATR(14) floor only.

Encodes the 4-beat sequential coordination between fast MA(f) and slow/mid MA(m):
  - Beat 0 (Pre-onset `[t0 - pre_len .. t0]`): prior consolidation or slow MA rounding out
    of reversal (rejects late-trend continuation where slow MA is already running fast).
  - Beat 1 (Stage 1 `[t0+1 .. t_pk]`): fast MA pulls away smoothly and pre-rounds at peak;
    rejects cases where slow MA is immediately dragged into a steep parallel straight line
    without Stage-2 relay acceleration.
  - Beat 2 (Stage 2 `[t_pk+1 .. j]`): fast MA pulls back in ONE smooth unimodal dip (rejects
    mid-pullback secondary rally before final dip), while slow MA maintains/accelerates its
    relay curve (rejects stiff oscillating triangle-S where slow MA lacks directional arc).
  - Beat 3 (Turn bar `j`): fast MA resumes upward/downward turn while slow MA velocity
    remains near its Stage-2 high (zero midline stall).

Never imports or reuses Run 178 (sealed/forbidden).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN179_DIR = ROOT / "e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"
RUN180_DIR = ROOT / "e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore"
for _d in (RUN179_DIR, RUN180_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import pure_ma1020_foundation as pmf  # noqa: E402
import smooth_scurve_relvel_lego as ssr  # noqa: E402

_compute_sma_exact = ssr._compute_sma_exact
_exact_ma_diff = ssr._exact_ma_diff
compute_drift_free_context = ssr.compute_drift_free_context
precompute_ma_context = ssr.compute_drift_free_context
eval_single_ma_steady_pure = pmf.eval_single_ma_steady_pure
eval_pair_fast_mid_pure = pmf.eval_pair_fast_mid_pure
eval_single_ma_smooth_scurve = ssr.eval_single_ma_smooth_scurve
eval_relvel_overshoot_damping = ssr.eval_relvel_overshoot_damping
_eval_macro_tag = ssr._eval_macro_tag

_BEAT_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "max_vm_pre": 0.14,
        "early_vm_thresh": 0.15,
        "min_s2_vs_early": 1.35,
        "min_eta_vm_tri": 0.35,
        "min_s2_vs_s1_tri": 1.35,
        "min_end_ratio": 0.80,
    },
    "all12": {
        "max_vm_pre": 0.18,
        "early_vm_thresh": 0.16,
        "min_s2_vs_early": 1.25,
        "min_crown_early": 0.65,
        "min_eta_vm_tri": 0.25,
        "min_end_ratio": 0.72,
    },
}


def eval_four_beat_dynamic_relay(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    tier: str = "gold6",
    p_fm: Optional[Dict[str, Any]] = None,
    rf: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluate the 4-beat dynamic coordination between MA(f) and MA(m) over `[t0 - pre_len .. j]`.
    All velocity thresholds scale with `f/10` and `m/20` so `(f, m)` periods are swappable.
    """
    cfg = _BEAT_CFG[tier]
    closes, atr, seg_lens = ctx["closes"], ctx["atr"], ctx["seg_lens"]
    ma_f, ma_m = ctx["smas"][f], ctx["smas"][m]
    if t0 < m + 1 or tpk <= t0 or j <= tpk:
        return {"passed": False, "reason": "short_window"}

    scale_f = float(f) / 10.0
    scale_m = float(m) / 20.0

    vf_w = np.array([_exact_ma_diff(closes, f, side, k) * scale_f / max(float(atr[k]), 1e-9) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    vm_w = np.array([_exact_ma_diff(closes, m, side, k) * scale_m / max(float(atr[k]), 1e-9) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1 = int(tpk - t0)
    vf_s1, vf_s2 = vf_w[:s1], vf_w[s1:]
    vm_s1, vm_s2 = vm_w[:s1], vm_w[s1:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return {"passed": False, "reason": "short_seg"}

    # Beat 0: Pre-t0 consolidation or gentle arc (reject already-fast runaway trend)
    pre_len = max(5, m // 2)
    pre_k_list = [
        k for k in range(max(m + 1, t0 - pre_len + 1), t0 + 1)
        if int(seg_lens[k]) >= m + 1 and math.isfinite(float(ma_m[k - 1]))
    ]
    vm_pre = np.array(
        [_exact_ma_diff(closes, m, side, k) * scale_m / max(float(atr[k]), 1e-9) for k in pre_k_list],
        dtype=np.float64,
    )
    vm_pre_mean = float(np.mean(vm_pre)) if len(vm_pre) > 0 else 0.0
    g_pre_vals = [
        float(side) * (float(ma_f[k]) - float(ma_m[k])) / max(float(atr[k]), 1e-9)
        for k in range(max(m, t0 - pre_len), t0)
        if int(seg_lens[k]) >= m and math.isfinite(float(ma_f[k])) and math.isfinite(float(ma_m[k]))
    ]
    g_pre_min = float(min(g_pre_vals)) if g_pre_vals else 0.0
    if vm_pre_mean > cfg["max_vm_pre"]:
        return {
            "passed": False,
            "reason": f"beat0_pre_already_fast({vm_pre_mean:.3f})",
            "vm_pre_mean": round(vm_pre_mean, 3),
        }

    # Beat 1 -> Beat 2: Slow MA should not be dragged into a fast straight line early without Stage-2 relay
    vm_early = float(np.mean(vm_s1[: min(3, len(vm_s1))]))
    vm_s1_mean = float(np.mean(vm_s1))
    vm_s2_mean = float(np.mean(vm_s2))
    vm_s2_vs_early = vm_s2_mean / max(vm_early, 0.01)
    vm_s2_vs_s1 = vm_s2_mean / max(vm_s1_mean, 0.01)

    crown = float(rf["crown_ratio"]) if (rf and "crown_ratio" in rf) else float(vf_s1[-1] / max(float(np.max(vf_s1)), 1e-9))
    if tier == "gold6":
        if vm_early >= cfg["early_vm_thresh"] and vm_s2_vs_early < cfg["min_s2_vs_early"]:
            return {
                "passed": False,
                "reason": f"beat1_vm_pulled_early_no_relay({vm_early:.3f},{vm_s2_vs_early:.2f}x)",
                "vm_early": round(vm_early, 3),
                "vm_s2_vs_early": round(vm_s2_vs_early, 2),
            }
    else:
        if vm_early >= cfg["early_vm_thresh"] and vm_s2_vs_early < cfg["min_s2_vs_early"] and crown >= cfg["min_crown_early"]:
            return {
                "passed": False,
                "reason": f"beat1_straight_s1_early_vm({crown:.2f},{vm_s2_vs_early:.2f}x)",
                "vm_early": round(vm_early, 3),
                "vm_s2_vs_early": round(vm_s2_vs_early, 2),
            }

    # Beat 2A: Anti mid-pullback secondary rally before final dip (unimodal fast pullback)
    idx_vmin_s2 = int(np.argmin(vf_s2[:-1])) if len(vf_s2) > 1 else 0
    s2_pre_max_gain = 0.0
    if idx_vmin_s2 >= 3 and vf_s2[idx_vmin_s2] < 0.0:
        pre_dip = vf_s2[:idx_vmin_s2]
        for a in range(len(pre_dip) - 1):
            for b in range(a + 1, len(pre_dip)):
                gain = float(pre_dip[b] - pre_dip[a])
                if gain > s2_pre_max_gain:
                    s2_pre_max_gain = gain
                if gain >= 0.085 and pre_dip[b] >= 0.14 and (b - a >= 2 or a >= 1):
                    return {
                        "passed": False,
                        "reason": f"beat2_mid_pullback_rally({pre_dip[a]:.3f}->{pre_dip[b]:.3f})",
                        "s2_pre_max_gain": round(gain, 3),
                    }

    # Beat 2B: Anti stiff/oscillating triangle-S without slow-MA arc relay
    vm_tv = float(np.sum(np.abs(np.diff(vm_w))))
    vm_net = float(np.max(vm_w) - np.min(vm_w))
    eta_vm = vm_net / max(vm_tv, 1e-6)
    retr = float(p_fm["retrace_ratio"]) if (p_fm and "retrace_ratio" in p_fm) else 0.5
    neg_s2 = int(np.sum(vf_s2 <= 0.0))

    if tier == "gold6":
        if (retr >= 0.85 or neg_s2 >= 6) and (eta_vm < cfg["min_eta_vm_tri"] or vm_s2_vs_s1 < cfg["min_s2_vs_s1_tri"]):
            return {
                "passed": False,
                "reason": f"beat2_triangle_s_weak_vm_arc({retr:.2f},{eta_vm:.2f},{vm_s2_vs_s1:.2f}x)",
                "eta_vm": round(eta_vm, 3),
                "vm_s2_vs_s1": round(vm_s2_vs_s1, 2),
            }
    else:
        if (retr >= 0.85 or neg_s2 >= 6) and eta_vm < cfg["min_eta_vm_tri"]:
            return {
                "passed": False,
                "reason": f"beat2_triangle_s_osc_vm({eta_vm:.2f})",
                "eta_vm": round(eta_vm, 3),
            }

    # Beat 3: Slow MA must not stall when fast MA turns at bar j
    vm_end = float(vm_s2[-1])
    if vm_end < cfg["min_end_ratio"] * vm_s2_mean:
        return {
            "passed": False,
            "reason": f"beat3_vm_stall_at_turn({vm_end:.3f}<{cfg['min_end_ratio'] * vm_s2_mean:.3f})",
            "vm_end": round(vm_end, 3),
        }

    return {
        "passed": True,
        "reason": "ok",
        "vm_pre_mean": round(vm_pre_mean, 3),
        "g_pre_min": round(g_pre_min, 2),
        "vm_early": round(vm_early, 3),
        "vm_s1_mean": round(vm_s1_mean, 3),
        "vm_s2_mean": round(vm_s2_mean, 3),
        "vm_end": round(vm_end, 3),
        "vm_s2_vs_early": round(vm_s2_vs_early, 2),
        "vm_s2_vs_s1": round(vm_s2_vs_s1, 2),
        "eta_vm": round(eta_vm, 3),
        "s2_pre_max_gain": round(s2_pre_max_gain, 3),
    }


def _check_windowed_4beat_tier(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str) -> Dict[str, Any]:
    p_fm = eval_pair_fast_mid_pure(ctx, j, side, f=f, m=m, tier=tier)
    if not p_fm["passed"]:
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rm_w["passed"]:
        return {"passed": False, "reason": f"steady_m:{rm_w['reason']}", "p_fm": p_fm, "rm": rm_w}

    rf_w = eval_single_ma_smooth_scurve(ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rf_w["passed"]:
        return {"passed": False, "reason": f"smooth_f:{rf_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}

    rc_w = eval_relvel_overshoot_damping(ctx, t0, tpk, j, side, f=f, m=m, tier=tier)
    if not rc_w["passed"]:
        return {"passed": False, "reason": f"rel_damp:{rc_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w}

    rb_w = eval_four_beat_dynamic_relay(ctx, t0, tpk, j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=rf_w)
    if not rb_w["passed"]:
        return {"passed": False, "reason": f"4beat:{rb_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w, "rb": rb_w}

    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w, "rb": rb_w}


def evaluate_four_beat_ma_relay(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
) -> Dict[str, Any]:
    """
    Progressive evaluation of Run 182 4-Beat Dynamic Relay operator at bar `j`:
      - `b1_steady_m`: SingleSteady(m)
      - `b2_plus_smooth_scurve_f`: + SingleSCurve_Smooth(f)
      - `b3_all12_4beat_relay`: + Windowed All12 Smooth S + RelVel/O_eq/kappa + 4-Beat Relay
      - `b4_gold6_4beat_relay`: + Windowed Gold6 Smooth S + RelVel/O_eq/kappa + 4-Beat Relay
      - `b5_gold6_strict_4beat`: + strict monotonic Stage 1 + S1 dents + eta_vf >= 0.685
    """
    out: Dict[str, Any] = {
        "b1_steady_m": False,
        "b2_plus_smooth_scurve_f": False,
        "b3_all12_4beat_relay": False,
        "b4_gold6_4beat_relay": False,
        "b5_gold6_strict_4beat": False,
        "scale_fm": (f, m),
    }

    rm_single = eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    out["rm_single"] = rm_single
    if not rm_single["passed"] or not rm_single["is_onset_age"]:
        out["failed_at"] = f"B1_Steady_{m}"
        return out
    out["b1_steady_m"] = True

    rf_single = eval_single_ma_smooth_scurve(ctx, j, side, p=f, tier="all12")
    out["rf_single"] = rf_single
    if not rf_single["passed"]:
        out["failed_at"] = f"B2_SmoothSCurve_{f}"
        return out
    out["b2_plus_smooth_scurve_f"] = True

    r_all12 = _check_windowed_4beat_tier(ctx, j, side, f, m, tier="all12")
    out["all12_res"] = r_all12
    if not r_all12["passed"]:
        out["failed_at"] = f"B3_All12_{f}_{m}"
        return out
    out["b3_all12_4beat_relay"] = True
    out["rm"] = r_all12["rm"]
    out["rf"] = r_all12["rf"]
    out["rc"] = r_all12["rc"]
    out["rb"] = r_all12["rb"]
    out["p_fm"] = r_all12["p_fm"]

    r_gold6 = _check_windowed_4beat_tier(ctx, j, side, f, m, tier="gold6")
    out["gold6_res"] = r_gold6
    if r_gold6["passed"]:
        out["b4_gold6_4beat_relay"] = True
        out["rm"] = r_gold6["rm"]
        out["rf"] = r_gold6["rf"]
        out["rc"] = r_gold6["rc"]
        out["rb"] = r_gold6["rb"]
        out["p_fm"] = r_gold6["p_fm"]
        rf_g = r_gold6["rf"]
        if (
            r_gold6["p_fm"]["strict_monotonic_s1"]
            and rf_g["s1_body_dent"] <= 0.13
            and rf_g["s1_mid_dent"] <= 0.24
            and rf_g["handoff_drop"] > 0.0
            and rf_g["eta_vf"] >= 0.685
        ):
            out["b5_gold6_strict_4beat"] = True

    out["macro_20_35"] = _eval_macro_tag(ctx, j, side, m, 35)
    out["macro_35_60"] = _eval_macro_tag(ctx, j, side, 35, 60)
    out["macro_50_60"] = _eval_macro_tag(ctx, j, side, 50, 60)
    out["failed_at"] = "PASS_GOLD6" if out["b4_gold6_4beat_relay"] else "PASS_ALL12"
    return out


def scan_series_four_beat_relay(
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
        "B2_Plus_SmoothSCurve_F",
        "B3_All12_4BeatRelay",
        "B4_Gold6_4BeatRelay",
        "B5_Gold6_Strict4Beat",
    )
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    seen_wave: Dict[str, set] = {k: set() for k in keys}

    start_j = max(m + f + 2, int(min_j))
    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_four_beat_ma_relay(ctx, j, side, f=f, m=m)
            if not res["b1_steady_m"]:
                continue

            w_single = (side, int(j - res["rm_single"]["steady_len"]))
            w_f = (side, int(res["rf_single"]["t_vmax"])) if res.get("b2_plus_smooth_scurve_f") else w_single
            w_pair_all = (side, int(res["all12_res"]["p_fm"]["t0"])) if res.get("b3_all12_4beat_relay") else w_f
            w_pair_gold = (side, int(res["gold6_res"]["p_fm"]["t0"])) if res.get("b4_gold6_4beat_relay") else w_pair_all

            stages = (
                ("B1_Steady_M", res["b1_steady_m"], w_single),
                ("B2_Plus_SmoothSCurve_F", res["b2_plus_smooth_scurve_f"], w_f),
                ("B3_All12_4BeatRelay", res["b3_all12_4beat_relay"], w_pair_all),
                ("B4_Gold6_4BeatRelay", res["b4_gold6_4beat_relay"], w_pair_gold),
                ("B5_Gold6_Strict4Beat", res["b5_gold6_strict_4beat"], w_pair_gold),
            )
            for k_name, flag, wkey in stages:
                if not flag:
                    continue
                if not dedup_waves or wkey not in seen_wave[k_name]:
                    seen_wave[k_name].add(wkey)
                    out[k_name].append({"j": int(j), "side": int(side), **res})

    return out


def eval_cross_scale_s0604(
    ctx: Dict[str, Any],
    f: int,
    m: int,
    t0: int,
    tpk: int,
    j: int,
    side: int = -1,
) -> Dict[str, Any]:
    """
    Scale-normalized 4-beat dynamic relay verification for large MA pairs (e.g. MA60-120 / MA60-168
    on STR-V2-0012/S-0604) using natural smoothing step `h = max(1, round(f / 10))`.
    Normalizes by `atr[j]` so intra-window volatility contractions do not distort raw MA trajectory ratios.
    """
    atr = ctx["atr"]
    ma_f, ma_m = ctx["smas"][f], ctx["smas"][m]
    h = max(1, int(round(float(f) / 10.0)))
    scale_f = float(f) / 10.0
    scale_m = float(m) / 20.0
    atr_j = max(float(atr[j]), 1e-9)

    def _vh(ma_arr: np.ndarray, scale: float, k: int) -> float:
        return float(side) * (float(ma_arr[k]) - float(ma_arr[k - h])) / float(h) * scale / atr_j

    pre_len = max(5, m // 2)
    vm_pre = np.array([_vh(ma_m, scale_m, k) for k in range(max(m + h, t0 - pre_len + 1), t0 + 1)], dtype=np.float64)
    vf_s1 = np.array([_vh(ma_f, scale_f, k) for k in range(t0 + 1, tpk + 1)], dtype=np.float64)
    vf_s2 = np.array([_vh(ma_f, scale_f, k) for k in range(tpk + 1, j + 1)], dtype=np.float64)
    vm_s1 = np.array([_vh(ma_m, scale_m, k) for k in range(t0 + 1, tpk + 1)], dtype=np.float64)
    vm_s2 = np.array([_vh(ma_m, scale_m, k) for k in range(tpk + 1, j + 1)], dtype=np.float64)
    vm_w = np.concatenate([vm_s1, vm_s2])
    vf_w = np.concatenate([vf_s1, vf_s2])

    vm_pre_mean = float(np.mean(vm_pre)) if len(vm_pre) > 0 else 0.0
    vm_early = float(np.mean(vm_s1[: min(max(3, 3 * h), len(vm_s1))]))
    vm_s1_mean = float(np.mean(vm_s1))
    vm_s2_mean = float(np.mean(vm_s2))
    vm_end = float(vm_s2[-1])
    vm_tv = float(np.sum(np.abs(np.diff(vm_w))))
    vm_net = float(np.max(vm_w) - np.min(vm_w))
    eta_vm = vm_net / max(vm_tv, 1e-6)
    vel_ratio_f = float(np.min(vf_s2)) / max(float(np.max(vf_s1)), 1e-9)
    rel_vmax = float(np.max(vf_s1)) / max(float(np.mean(vm_w)), 1e-9) * (scale_m / scale_f)
    std_af = float(np.std(np.diff(vf_w)))
    std_am = float(np.std(np.diff(vm_w)))
    kappa_h = (std_am / scale_m) / max(std_af / scale_f, 1e-12)
    vm_s2_vs_early = vm_s2_mean / max(vm_early, 0.01) if vm_early > 0 else 9.99

    passed = (
        vm_pre_mean <= 0.14
        and (vm_early < 0.15 or vm_s2_vs_early >= 1.35)
        and vm_s2_mean >= 0.98 * vm_s1_mean
        and vm_end >= 0.80 * vm_s2_mean
        and vel_ratio_f <= -0.025
        and kappa_h <= 0.78
    )
    return {
        "pair": f"MA{f}-MA{m}",
        "h": h,
        "t0": t0,
        "tpk": tpk,
        "j": j,
        "s1_len": int(tpk - t0),
        "s2_len": int(j - tpk),
        "vm_pre_mean": round(vm_pre_mean, 3),
        "vm_early": round(vm_early, 3),
        "vm_s1_mean": round(vm_s1_mean, 3),
        "vm_s2_mean": round(vm_s2_mean, 3),
        "vm_end": round(vm_end, 3),
        "vm_s2_vs_early": round(vm_s2_vs_early, 2),
        "vm_s2_vs_s1": round(vm_s2_mean / max(vm_s1_mean, 0.01), 2),
        "eta_vm": round(eta_vm, 3),
        "vel_ratio_f": round(vel_ratio_f, 3),
        "rel_vmax": round(rel_vmax, 2),
        "kappa_h": round(kappa_h, 3),
        "passed": bool(passed),
    }
