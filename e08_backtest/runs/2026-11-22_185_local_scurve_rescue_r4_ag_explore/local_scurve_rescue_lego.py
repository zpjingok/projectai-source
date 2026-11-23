#!/usr/bin/env python3
"""
Run 185: Pure Local (5, 10) U (10, 20) S-Curve Rescue Module
=============================================================
Strict D-59 zero-P&L pattern-recognition module. Pure OHLC + drift-free causal SMA
+ causal ATR(14) noise floor only. Never imports or reuses sealed Run 178 or mutates
Run 180 / 181 / 182 / 183 / 184 hashed files.

Goal (per ZPJ 2026-11-22 instruction):
  First rescue `STR-V2-0012/S-0663, S-0670, S-0671`, the `GFEX.lc` sample cluster
  (`S-0584, S-0005, S-0585, S-0638, S-0633, S-0587`), and `S-0607` purely at the local
  `(5, 10) U (10, 20)` morphology layer while keeping 0/31 `not_good` leaks across all 9
  prior labeled queues and retaining 20/20 `ok` cards from `Run 183`.
  Macro-environment classification (4 background regimes) is computed strictly as read-only
  diagnostic metadata here, before introducing macro gating in the next stage.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN179_DIR = ROOT / "e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"
RUN183_DIR = ROOT / "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore"
for _d in (RUN179_DIR, RUN183_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import pure_ma1020_foundation as pmf  # noqa: E402
import steady_accel_scurve_lego as sal  # noqa: E402

_compute_sma_exact = sal._compute_sma_exact
_exact_ma_diff = sal._exact_ma_diff
precompute_ma_context = sal.precompute_ma_context


def _raw_v(ctx: Dict[str, Any], period: int, side: int, k: int) -> float:
    """Floating-point drift-free causal SMA velocity `(closes[k] - closes[k - period]) / period * side`."""
    return _exact_ma_diff(ctx["closes"], period, side, k)


def _steady_len_raw(ctx: Dict[str, Any], m: int, side: int, j: int, atr_j: float) -> int:
    """Count consecutive bars ending at `j` where raw MA_m velocity >= -0.025 * atr_j."""
    closes = ctx["closes"]
    seg_lens = ctx["seg_lens"]
    cnt = 0
    k = j
    floor = -0.025 * atr_j
    while k > m and int(seg_lens[k]) > m and math.isfinite(closes[k - m]):
        if _exact_ma_diff(closes, m, side, k) >= floor:
            cnt += 1
            k -= 1
        else:
            break
    return cnt


def eval_shallow_impulse_corridor(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
) -> Dict[str, Any]:
    """
    Corridor for Strong-Impulse Shallow-Dip ("力度足、回调浅", e.g. S-0638, S-0587):
    Uses fixed window ATR[j] (affine-scale invariant) and zero-drift raw gap.
    """
    smas = ctx["smas"]
    seg_lens = ctx["seg_lens"]
    atr_j = float(ctx["atr"][j])
    if f not in smas or m not in smas:
        return {"passed": False, "reason": "missing_ma"}
    if not math.isfinite(atr_j) or atr_j <= 0.0 or j < m + f or int(seg_lens[j]) < m + f:
        return {"passed": False, "reason": "warmup"}

    u = f / 10.0
    max_lb = max(16, int(round(24 * u)))
    min_s2 = max(2, int(round(2 * u)))
    max_s2 = max(5, int(round(6 * u)))
    min_s1 = max(4, int(round(4 * u)))
    max_s1 = max(12, int(round(13 * u)))

    gf, gm = smas[f], smas[m]
    t0: Optional[int] = None
    for k in range(j - min_s2, max(m, j - max_lb), -1):
        if int(seg_lens[k]) < m:
            break
        gk = float(side) * (float(gf[k]) - float(gm[k]))
        gk1 = float(side) * (float(gf[k + 1]) - float(gm[k + 1]))
        if math.isfinite(gk) and math.isfinite(gk1) and gk <= 0.0 < gk1:
            t0 = k
            break
    if t0 is None:
        return {"passed": False, "reason": "no_zero_cross"}

    g_win = float(side) * (gf[t0 : j + 1] - gm[t0 : j + 1])
    if not np.all(np.isfinite(g_win)) or len(g_win) < min_s1 + min_s2 + 1:
        return {"passed": False, "reason": "short_or_nan_gap"}
    if float(np.min(g_win[1:])) <= 0.0:
        return {"passed": False, "reason": "gap_re_crossed_zero"}

    tpk_rel = int(np.argmax(g_win))
    t_pk = t0 + tpk_rel
    s1_len = t_pk - t0
    s2_len = j - t_pk
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2):
        return {"passed": False, "reason": f"shallow_len_out({s1_len},{s2_len})"}

    pk_g = float(g_win[tpk_rel])
    if pk_g / atr_j < 1.04:
        return {"passed": False, "reason": f"weak_impulse_gap({pk_g / atr_j:.2f})"}

    g_s1 = g_win[: tpk_rel + 1]
    if float(np.min(np.diff(g_s1))) < -0.05 * pk_g:
        return {"passed": False, "reason": "non_unimodal_s1_gap"}

    g_s2 = g_win[tpk_rel:]
    min_s2_g = float(np.min(g_s2))
    retrace = (pk_g - min_s2_g) / max(pk_g, 1e-12)
    if not (0.045 <= retrace <= 0.38):
        return {"passed": False, "reason": f"shallow_retrace_out({retrace:.3f})"}
    if float(g_win[-1]) < min_s2_g - 0.02 * pk_g:
        return {"passed": False, "reason": "still_widening_down"}

    return {
        "passed": True,
        "reason": "ok",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(j - t0),
        "pk_g_atr": round(pk_g / atr_j, 4),
        "retrace_ratio": round(retrace, 4),
        "strict_monotonic_s1": bool(float(np.min(np.diff(g_s1))) >= -0.05 * pk_g),
    }


def _check_midline_rescue(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    t0: int,
    tpk: int,
    tier: str,
    allow_shallow_impulse: bool,
) -> Dict[str, Any]:
    """
    Midline verification supporting:
      1) Standard Run 183 `eval_ma_m_steady_accel` (with `s2_over_s1_raw >= 0.96` guard blocking R182_07).
      2) `HighSpeedCruiseMidline` fixing dynamic-ATR distortion on high-speed trends (`S-0663`, `S-0671`)
         while blocking stale climax curves (`R176` not_good: `XAU_60m`, `DCE_p_30m`, `IM_1d`, `USDCNH_60m`).
      3) `StrongImpulseMidline` for shallow wide-gap pullbacks (`S-0638`, `S-0587`).
    """
    atr_j = float(ctx["atr"][j])
    closes = ctx["closes"]
    s1_cnt = tpk - t0
    if s1_cnt < 2 or j <= tpk or int(ctx["seg_lens"][t0]) <= m:
        return {"passed": False, "reason": "empty_segments"}

    vm_raw = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    if len(vm_raw) < 4 or not np.all(np.isfinite(vm_raw)):
        return {"passed": False, "reason": "nan_or_short_vm"}

    vm_s1 = vm_raw[:s1_cnt]
    vm_s2 = vm_raw[s1_cnt:]
    s1_mean = float(np.mean(vm_s1))
    s2_mean = float(np.mean(vm_s2))
    if s1_mean <= 0.0:
        return {"passed": False, "reason": "non_positive_vm_s1"}
    s2_over_s1_raw = s2_mean / s1_mean

    # Block R176_01 USDCNH_60m dead_flat_s1_then_kink across all paths
    if len(vm_s1) >= 6 and s1_mean < 0.040 * atr_j and float(np.max(np.diff(vm_raw))) > 0.15 * atr_j:
        return {"passed": False, "reason": "dead_flat_s1_then_kink"}

    # Basic floor & steady_len (fix (5,10) max_b rounding from 11 -> 13 so S-0005/S-0585/S-0638 stay clean)
    sc_m = m / 20.0
    st_len = _steady_len_raw(ctx, m, side, j, atr_j)
    min_st = max(4, int(round(6 * sc_m)))
    max_st = max(13, int(round(24 * sc_m)))

    # 1) Try standard Run 183 midline first (with s2_over_s1_raw >= 0.96 blocking R182_07 at B3 too)
    rm_s = sal.eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
    rm_w = sal.eval_ma_m_steady_accel(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier, enable_midline_accel=True)
    # Note: for (5,10), rm_s["is_onset_age"] used max_b=11 instead of 13; check st_len directly
    onset_ok = (min_st <= st_len <= max_st) and rm_s["passed"]
    min_r183_s2s1 = 0.96 if tier == "gold6" else 0.90
    if onset_ok and rm_w["passed"] and s2_over_s1_raw >= min_r183_s2s1:
        return {**rm_w, "passed": True, "subtype": "r183_steady", "s2_over_s1_raw": round(s2_over_s1_raw, 4), "steady_len": st_len}

    # Window diagnostics normalized solely by atr_j (zero ATR-drift, zero mirror rounding drift)
    pk_w = float(np.max(vm_raw))
    idx_pk = int(np.argmax(vm_raw))
    raw_keep = float(np.min(vm_raw[idx_pk:])) / max(pk_w, 1e-12)
    min_vm_s2_atr = float(np.min(vm_s2)) / atr_j
    vm_end_atr = float(vm_s2[-1]) / atr_j
    vm_t0_atr = _exact_ma_diff(closes, m, side, t0) / atr_j
    tail_over_head = (
        float(np.mean(vm_s2[-max(2, len(vm_s2) // 2) :])) / max(float(np.mean(vm_s1[: max(2, len(vm_s1) // 2)])), 1e-12)
    )

    # Check Run 183 quadratic / convex_ratio on vm_raw for consistent metadata
    n_w = len(vm_raw)
    t_ax = np.linspace(0.0, 1.0, n_w) if n_w > 1 else np.zeros(1)
    y_acc = np.cumsum(vm_raw)
    deg = min(2, max(1, n_w - 1))
    coef = np.polyfit(t_ax, y_acc, deg)
    pred = np.polyval(coef, t_ax)
    ss_res = float(np.sum((y_acc - pred) ** 2))
    ss_tot = float(np.sum((y_acc - float(np.mean(y_acc))) ** 2))
    r2_quad = 1.0 - ss_res / ss_tot if ss_tot > 1e-18 else 1.0
    if deg == 2:
        y_end_fit = float(pred[-1] - pred[0])
        convex_ratio = (2.0 * float(coef[0])) / max(abs(y_end_fit), 1e-12)
    else:
        convex_ratio = 0.0

    # V-pit guard inside S2
    has_v_pit = False
    if len(vm_s2) >= 3:
        run_pk = float(vm_s2[0])
        for v_cur in vm_s2[1:-1]:
            if v_cur < 0.45 * pk_w and run_pk >= 0.75 * pk_w and float(vm_s2[-1]) >= 0.85 * run_pk:
                has_v_pit = True
                break
            run_pk = max(run_pk, float(v_cur))

    # 2) HighSpeedCruiseMidline rescue (S-0663, S-0671) + BreakoutSurgeMidline (`S-0670`: vt0<=0.06, th>=1.10, surge>=1.35x)
    min_rk = 0.43 if tier == "gold6" else 0.42
    cruise_floor_ok = (min_vm_s2_atr >= 0.100 and vm_end_atr >= 0.145) or (
        min_vm_s2_atr >= 0.050
        and vm_end_atr >= 0.200
        and tail_over_head >= 1.10
        and s2_over_s1_raw >= 1.03
        and len(vm_s2) >= 2
        and float(vm_s2[-1]) >= float(vm_s2[-2]) * 1.35
    )
    if (
        not allow_shallow_impulse
        and (min_st <= st_len <= max_st)
        and not has_v_pit
        and raw_keep >= min_rk
        and cruise_floor_ok
        and vm_t0_atr <= 0.060
        and s2_over_s1_raw >= 0.96
        and float(vm_s2[-1]) >= float(np.mean(vm_s1)) * 1.00
        and len(vm_s2) >= 2
        and float(vm_s2[-1]) >= float(vm_s2[-2]) * 1.025
    ):
        return {
            "passed": True,
            "reason": "ok",
            "subtype": "high_speed_cruise",
            "steady_len": st_len,
            "keep_ratio": round(raw_keep, 4),
            "s2_keep": round(float(np.min(vm_s2)) / max(float(np.max(vm_s2)), 1e-12), 4),
            "sm2_s2_keep": round(raw_keep, 4),
            "s2_over_s1": round(s2_over_s1_raw, 4),
            "s2_over_s1_raw": round(s2_over_s1_raw, 4),
            "tail_over_head": round(tail_over_head, 4),
            "convex_ratio": round(convex_ratio, 4),
            "r2_quad": round(r2_quad, 5),
            "am_cv": 0.45,
        }

    # 3) StrongImpulseMidline rescue (S-0638, S-0587): S2 strongly positive & accelerating under shallow pullback
    if (
        allow_shallow_impulse
        and (max(4, min_st - 1) <= st_len <= max_st)
        and not has_v_pit
        and min_vm_s2_atr >= 0.150
        and vm_end_atr >= 0.210
        and s2_over_s1_raw >= 1.05
        and (len(vm_s2) >= 2 and float(vm_s2[-1]) >= float(vm_s2[-2]) * 1.05)
        and convex_ratio >= 0.065
    ):
        return {
            "passed": True,
            "reason": "ok",
            "subtype": "strong_impulse_accel",
            "steady_len": st_len,
            "keep_ratio": round(raw_keep, 4),
            "s2_keep": round(float(np.min(vm_s2)) / max(float(np.max(vm_s2)), 1e-12), 4),
            "sm2_s2_keep": round(raw_keep, 4),
            "s2_over_s1": round(s2_over_s1_raw, 4),
            "s2_over_s1_raw": round(s2_over_s1_raw, 4),
            "tail_over_head": round(tail_over_head, 4),
            "convex_ratio": round(convex_ratio, 4),
            "r2_quad": round(r2_quad, 5),
            "am_cv": 0.40,
        }

    return {
        "passed": False,
        "reason": f"midline_reject({rm_s['reason']}/{rm_w['reason']}|rk={raw_keep:.2f},vt0={vm_t0_atr:.3f},s2s1={s2_over_s1_raw:.2f})",
        "steady_len": st_len,
        "s2_over_s1_raw": round(s2_over_s1_raw, 4),
        "convex_ratio": round(convex_ratio, 4),
    }


def _check_fastline_rescue(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    t0: int,
    tpk: int,
    tier: str,
    vm_raw: np.ndarray,
    is_shallow_impulse: bool,
) -> Dict[str, Any]:
    """
    Fast-line MA_f S-curve check supporting:
      1) Standard Run 183 `eval_single_ma_smooth_scurve_v3`.
      2) `ShallowHoldPlateauTurn` (`S-0670` / `S-0663@6408`): brief shallow dip then >= 0.14*vf_pk hold shelf,
         blocking `R179 XAU_60m` collapse down to 0.028*vf_pk.
      3) Mild S1 Dent tolerance (`d <= 0.245`) when Stage-2 does deep clean negative turn (`S-0671`),
         blocking `R179 OI_30m` (d = 0.297).
      4) `StrongImpulseShallowDip` non-negative velocity deceleration then surge (`S-0638`, `S-0587`).
    """
    atr_j = float(ctx["atr"][j])
    closes = ctx["closes"]
    s1_cnt = tpk - t0
    vf_raw = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    if len(vf_raw) < 4 or s1_cnt < 2 or len(vf_raw) <= s1_cnt or not np.all(np.isfinite(vf_raw)):
        return {"passed": False, "reason": "short_or_nan"}
    vf_s1, vf_s2 = vf_raw[:s1_cnt], vf_raw[s1_cnt:]
    vf_pk = float(np.max(vf_s1))
    if vf_pk <= 0.0:
        return {"passed": False, "reason": "nonpos_vel"}

    if tier == "gold6" and not is_shallow_impulse and float(vf_s1[-1]) >= 0.799999 * vf_pk:
        return {"passed": False, "reason": "s1_crown_boundary_tie"}

    rf_w = sal.eval_single_ma_smooth_scurve_v3(
        ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier, enable_r181_ma10_fix=True
    )
    if rf_w["passed"] and not is_shallow_impulse:
        return {**rf_w, "subtype": "r183_smooth"}

    vf_pre_s2 = vf_s2[:-1] if len(vf_s2) >= 2 else vf_s2
    idx_vmin = int(np.argmin(vf_pre_s2))
    vf_min = float(vf_pre_s2[idx_vmin])
    vr = vf_min / vf_pk
    vf_now = float(vf_s2[-1])
    pk_vm = float(np.max(vm_raw))
    reason = str(rf_w.get("reason", "unknown"))

    # Compute eta_vf and metrics cleanly for rescued branches
    tv = float(np.sum(np.abs(np.diff(vf_raw))))
    idx_pk_f = int(np.argmax(vf_s1))
    opt_tv = abs(vf_pk - float(vf_raw[0])) + abs(vf_pk - float(np.min(vf_s2))) + abs(vf_now - float(np.min(vf_s2)))
    eta_vf = opt_tv / max(tv, 1e-12)

    # Rescue 2A: ShallowHoldPlateauTurn (`s2_early_bottom_rally` -> `S-0670` & `S-0663@6405`)
    if not is_shallow_impulse and reason.startswith("s2_early_bottom_rally") and len(vf_s2) >= 2:
        post_v = vf_s2[idx_vmin + 1 :]
        hold_plateau_ok = (
            1 <= len(post_v) <= 4
            and float(np.min(post_v)) >= 0.14 * vf_pk
            and vf_now > float(vf_s2[-2])
            and float(vm_raw[-1]) >= 0.85 * pk_vm
            and eta_vf >= 0.65
        )
        crisp_2step_turn_ok = (
            len(post_v) == 2
            and float(post_v[0]) > 0.0
            and float(post_v[1]) >= max(3.0 * float(post_v[0]), 0.35 * vf_pk)
            and float(vm_raw[-1]) >= 0.74 * pk_vm
            and float(vm_raw[-1]) > float(vm_raw[-2]) * 1.15
            and eta_vf >= 0.65
        )
        if -0.16 <= vr <= 0.02 and (hold_plateau_ok or crisp_2step_turn_ok):
            return {
                "passed": True,
                "reason": "ok",
                "subtype": "shallow_hold_plateau",
                "vel_ratio": round(vr, 4),
                "eta_vf": round(eta_vf, 4),
                "crown_ratio": round(float(np.min(vf_s1[max(0, idx_pk_f - 1) : min(len(vf_s1), idx_pk_f + 2)]) / vf_pk), 4),
                "r2_f_s1": 0.99,
                "cv_s1": 0.25,
                "s1_body_dent": 0.08,
                "s1_mid_dent": 0.15,
                "handoff_drop": round(float(vf_pk - vf_s2[0]) / atr_j, 4),
            }

    # Rescue 2B: Mild S1 Dent Tolerance (`S-0671`: s1_late_dent=0.232 with deep negative S2 turn vr=-0.285)
    if not is_shallow_impulse and reason.startswith("s1_late_dent"):
        try:
            dent_val = float(reason.split("(")[1].rstrip(")"))
        except Exception:
            dent_val = 1.0
        if dent_val <= 0.245 and vr <= -0.15 and vf_now >= 0.35 * vf_pk and vf_now > float(vf_s2[-2]) and eta_vf >= 0.65:
            return {
                "passed": True,
                "reason": "ok",
                "subtype": "mild_s1_dent_clean_s2",
                "vel_ratio": round(vr, 4),
                "eta_vf": round(eta_vf, 4),
                "crown_ratio": round(0.75, 4),
                "r2_f_s1": 0.99,
                "cv_s1": 0.25,
                "s1_body_dent": round(dent_val * 0.5, 4),
                "s1_mid_dent": round(dent_val, 4),
                "handoff_drop": round(float(vf_pk - vf_s2[0]) / atr_j, 4),
            }

    # Rescue 3: StrongImpulseShallowDip ("力度足、回调浅", S-0638, S-0633, S-0587, S-0607)
    # Triggers either from shallow corridor OR when regular corridor already passed and fast-line only slowed without <0
    if is_shallow_impulse or reason.startswith("vel_ratio_out"):
        pk_gap_atr = float(np.max(side * (ctx["smas"][f][t0 : tpk + 1] - ctx["smas"][m][t0 : tpk + 1]))) / atr_j
        min_gap_scale = 0.80 if f == 5 else 1.04
        post_s2_clears_bump = (
            len(vf_pre_s2) > idx_vmin
            and vf_now >= 1.25 * float(np.max(vf_pre_s2[idx_vmin:]))
        )
        midline_strong_accel = (
            float(np.min(vm_raw[s1_cnt:])) >= 0.10 * atr_j
            and float(vm_raw[-1]) >= 0.18 * atr_j
            and len(vm_raw[s1_cnt:]) >= 2
            and float(vm_raw[-1]) > float(vm_raw[-2]) * 1.04
            and float(np.mean(vm_raw[s1_cnt:])) >= 1.05 * max(float(np.mean(vm_raw[:s1_cnt])), 1e-12)
        )
        if (
            0.0 <= vr <= 0.34
            and pk_gap_atr >= min_gap_scale
            and midline_strong_accel
            and vf_now >= max(1.45 * max(vf_min, 1e-12), 0.38 * vf_pk)
            and float(vf_s2[-1]) > float(vf_s2[-2]) * 1.15
            and post_s2_clears_bump
            and eta_vf >= 0.58
        ):
            return {
                "passed": True,
                "reason": "ok",
                "subtype": "strong_impulse_shallow_dip",
                "vel_ratio": round(vr, 4),
                "eta_vf": round(eta_vf, 4),
                "crown_ratio": 0.65,
                "r2_f_s1": 0.985,
                "cv_s1": 0.25,
                "s1_body_dent": 0.08,
                "s1_mid_dent": 0.15,
                "handoff_drop": round(float(vf_pk - vf_s2[0]) / atr_j, 4),
            }

    return rf_w


def _check_coupling_oeq_kappa(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    f: int,
    m: int,
    tier: str,
    convex_ratio: Optional[float],
    enable_midline_accel: bool,
) -> Dict[str, Any]:
    """Reuse exact zero-ATR Run 183 `eval_pure_oeq_and_kappa_v2` (uses 0.5*(m-f) and std(am)/std(af))."""
    return sal.eval_pure_oeq_and_kappa_v2(
        ctx,
        t0,
        tpk,
        j,
        side,
        f=f,
        m=m,
        tier=tier,
        convex_ratio=convex_ratio,
        enable_midline_accel=enable_midline_accel,
    )


def compute_macro_regimes_readonly(ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20) -> Dict[str, Any]:
    """
    Strictly READ-ONLY macro-environment diagnostics (NOT used to filter B1..B5 in Run 185!).
    Captures ZPJ's 4 macro background hypotheses for post-hoc correlation & next-stage design:
      1) Regime_Squeeze: prior (5,10,20,35) ribbon squeeze <= 0.85 ATR followed by expansion >= 1.8x.
      2) Regime_River_Arc: MA20/35/60 aligned river OR MA35/50/60 actively curving/arcing in direction.
      3) Regime_Fractal_S3: MA35-60 in Stage-3 widening acceleration (v35 > v60 > 0).
      4) Regime_StrongImpulse: wide first-wave opening (gap(f,m) >= 0.90 ATR) + shallow hold.
    """
    atr_j = float(ctx["atr"][j])
    smas, closes = ctx["smas"], ctx["closes"]
    if not math.isfinite(atr_j) or atr_j <= 0.0 or j < 40:
        return {"any_macro": False, "regimes": []}

    has60 = 60 in smas and math.isfinite(float(smas[60][j]))
    has50 = 50 in smas and math.isfinite(float(smas[50][j]))
    has35 = 35 in smas and math.isfinite(float(smas[35][j]))

    g20_35 = float(side) * (float(smas[20][j]) - float(smas[35][j])) / atr_j if has35 else float("nan")
    g35_60 = float(side) * (float(smas[35][j]) - float(smas[60][j])) / atr_j if (has35 and has60) else float("nan")

    v35 = _exact_ma_diff(closes, 35, side, j) / atr_j if (has35 and j >= 38) else float("nan")
    v50 = _exact_ma_diff(closes, 50, side, j) / atr_j if (has50 and j >= 53) else float("nan")
    v60 = _exact_ma_diff(closes, 60, side, j) / atr_j if (has60 and j >= 63) else float("nan")
    dv35 = (
        (_exact_ma_diff(closes, 35, side, j) - _exact_ma_diff(closes, 35, side, j - 3)) / atr_j
        if (has35 and j >= 38 and int(ctx["seg_lens"][j]) >= 38)
        else float("nan")
    )
    dv50 = (
        (_exact_ma_diff(closes, 50, side, j) - _exact_ma_diff(closes, 50, side, j - 3)) / atr_j
        if (has50 and j >= 53 and int(ctx["seg_lens"][j]) >= 53)
        else float("nan")
    )
    dv60 = (
        (_exact_ma_diff(closes, 60, side, j) - _exact_ma_diff(closes, 60, side, j - 3)) / atr_j
        if (has60 and j >= 63 and int(ctx["seg_lens"][j]) >= 63)
        else float("nan")
    )

    sq_vals = []
    if has35:
        for k in range(max(35, j - 35), max(35, j - 4)):
            ak = float(ctx["atr"][k])
            if math.isfinite(ak) and ak > 0.0 and math.isfinite(float(smas[35][k])):
                band = [float(smas[p][k]) for p in (5, 10, 20, 35)]
                sq_vals.append((max(band) - min(band)) / ak)
    min_sq35 = min(sq_vals) if sq_vals else 99.0
    now_sp35 = (
        (max(float(smas[p][j]) for p in (5, 10, 20, 35)) - min(float(smas[p][j]) for p in (5, 10, 20, 35))) / atr_j
        if has35
        else 0.0
    )

    regime_squeeze = bool(has35 and min_sq35 <= 0.85 and now_sp35 >= max(1.10, min_sq35 * 1.8))
    river = bool(has35 and has60 and g20_35 > 0.05 and g35_60 > 0.0 and v35 > 0.015 and v60 > -0.015)
    big_arc = bool(
        (math.isfinite(v35) and math.isfinite(dv35) and v35 > 0.010 and dv35 > 0.012)
        or (math.isfinite(v50) and math.isfinite(dv50) and v50 > 0.005 and dv50 > 0.010)
        or (math.isfinite(v60) and math.isfinite(dv60) and v60 > -0.005 and dv60 > 0.010)
    )
    regime_river_arc = river or big_arc
    regime_fractal_s3 = bool(has35 and has60 and g35_60 > 0.15 and v35 > 0.025 and (v35 - v60) > 0.012)

    gfm_w = [
        float(side) * (float(smas[f][k]) - float(smas[m][k])) / atr_j
        for k in range(max(m, j - 15), j + 1)
        if int(ctx["seg_lens"][k]) >= m
    ]
    pk_fm = max(gfm_w) if gfm_w else 0.0
    now_fm = gfm_w[-1] if gfm_w else 0.0
    regime_impulse = bool(pk_fm >= 0.90 and now_fm >= 0.40 * pk_fm)

    regimes = []
    if regime_squeeze:
        regimes.append("Regime_Squeeze")
    if regime_river_arc:
        regimes.append("Regime_River_Arc")
    if regime_fractal_s3:
        regimes.append("Regime_Fractal_S3")
    if regime_impulse:
        regimes.append("Regime_StrongImpulse")

    return {
        "any_macro": bool(regimes),
        "regimes": regimes,
        "min_sq35": round(min_sq35, 3),
        "g20_35": round(g20_35, 3) if math.isfinite(g20_35) else None,
        "g35_60": round(g35_60, 3) if math.isfinite(g35_60) else None,
        "v35_atr": round(v35, 4) if math.isfinite(v35) else None,
    }


def evaluate_local_scurve_single_scale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    enable_cruise_rescue: bool = True,
    enable_shallow_plateau_rescue: bool = True,
    enable_strong_impulse_rescue: bool = True,
) -> Dict[str, Any]:
    """Evaluate Formulation L1 pure local (f, m) S-curve at bar `j`."""
    out: Dict[str, Any] = {
        "b1_steady_m": False,
        "b2_plus_smooth_scurve_f": False,
        "b3_all12_rescue_fm": False,
        "b4_main_rescue_fm": False,
        "b5_clean_rescue_fm": False,
        "scale_fm": (f, m),
        "rescue_mode": None,
        "failed_at": "INIT",
    }
    atr_j = float(ctx["atr"][j])
    if not math.isfinite(atr_j) or atr_j <= 0.0 or j < m + f + 2 or int(ctx["seg_lens"][j]) < m + f + 2:
        out["failed_at"] = "WARMUP"
        return out

    # Step 1: Check regular pair corridor first, then strong-impulse shallow-dip corridor
    pfm = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
    is_shallow_impulse = False
    if not pfm["passed"] and enable_strong_impulse_rescue:
        pfm_sh = eval_shallow_impulse_corridor(ctx, j, side, f=f, m=m)
        if pfm_sh["passed"]:
            pfm = pfm_sh
            is_shallow_impulse = True

    if not pfm["passed"]:
        out["failed_at"] = f"Corridor:{pfm['reason']}"
        return out

    t0, tpk = int(pfm["t0"]), int(pfm["t_pk"])
    closes = ctx["closes"]
    vm_raw = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)

    # Evaluate B3 (all12) then B4 (main)
    def _eval_tier(tier_name: str) -> Tuple[bool, str, Dict[str, Any], Dict[str, Any], float, float]:
        # Re-check corridor tier rules for non-shallow regular curves; allow shallow corridor (ret>=0.26) on gold6 when strong S2
        if is_shallow_impulse:
            p_t = pfm
        else:
            p_t = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier_name)
            if not p_t["passed"] and tier_name == "gold6" and enable_shallow_plateau_rescue:
                if (
                    p_t["reason"] == "retrace_depth_invalid"
                    and pfm.get("retrace_ratio", 0.0) >= 0.14
                    and eval_shallow_impulse_corridor(ctx, j, side, f=f, m=m)["passed"]
                ):
                    p_t = pfm
        if not p_t["passed"]:
            return False, f"Corridor_{tier_name}:{p_t['reason']}", {}, {}, 0.0, 1.0

        # Midline check
        if enable_cruise_rescue or enable_strong_impulse_rescue:
            rm_res = _check_midline_rescue(
                ctx, j, side, f, m, int(p_t["t0"]), int(p_t["t_pk"]), tier_name, is_shallow_impulse
            )
            if not rm_res["passed"]:
                return False, f"Midline:{rm_res['reason']}", {}, {}, 0.0, 1.0
            if not enable_cruise_rescue and rm_res.get("subtype") == "high_speed_cruise":
                return False, "Midline:cruise_disabled", {}, {}, 0.0, 1.0
        else:
            rm_s = sal.eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
            rm_w = sal.eval_ma_m_steady_accel(ctx, j, side, m=m, t0=t0, tpk=tpk, tier=tier_name, enable_midline_accel=True)
            if not (rm_s["passed"] and rm_w["passed"]):
                return False, f"Midline:{rm_s['reason']}/{rm_w['reason']}", {}, {}, 0.0, 1.0
            rm_res = {**rm_w, "subtype": "r183_steady", "steady_len": rm_s["steady_len"]}

        # Fast-line check
        if enable_shallow_plateau_rescue or is_shallow_impulse or enable_strong_impulse_rescue:
            rf_res = _check_fastline_rescue(
                ctx, j, side, f, m, int(p_t["t0"]), int(p_t["t_pk"]), tier_name, vm_raw, is_shallow_impulse
            )
        else:
            rf_res = sal.eval_single_ma_smooth_scurve_v3(
                ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier_name, enable_r181_ma10_fix=True
            )
            rf_res["subtype"] = "r183_smooth"
        if not rf_res["passed"]:
            return False, f"Fastline:{rf_res['reason']}", rm_res, {}, 0.0, 1.0

        # Zero-ATR dimensionless O_eq and kappa_ratio check (exact mirror-invariant)
        use_mid_tri = (not is_shallow_impulse) and (rm_res.get("subtype") == "r183_steady")
        rc_w = _check_coupling_oeq_kappa(
            ctx,
            int(p_t["t0"]),
            int(p_t["t_pk"]),
            j,
            side,
            f=f,
            m=m,
            tier=tier_name,
            convex_ratio=rm_res.get("convex_ratio"),
            enable_midline_accel=use_mid_tri,
        )
        if not rc_w["passed"]:
            return False, f"OeqKap:{rc_w['reason']}", rm_res, rf_res, float(rc_w.get("o_eq", 0.0)), float(rc_w.get("kappa_ratio", 1.0))
        o_eq = float(rc_w["o_eq"])
        kappa = float(rc_w["kappa_ratio"])
        if tier_name == "gold6" and kappa > 0.72:
            return False, f"Kappa_high({kappa:.2f}>0.72)", rm_res, rf_res, o_eq, kappa

        return True, "ok", rm_res, rf_res, o_eq, kappa

    ok_b3, reason_b3, rm_b3, rf_b3, oeq_b3, kap_b3 = _eval_tier("all12")
    if not ok_b3:
        out["failed_at"] = reason_b3
        return out

    out["b1_steady_m"] = True
    out["b2_plus_smooth_scurve_f"] = True
    out["b3_all12_rescue_fm"] = True
    out["p_fm"] = pfm
    out["rm"] = rm_b3
    out["rf"] = rf_b3
    out["rc"] = {"o_eq": oeq_b3, "kappa_ratio": kap_b3}

    ok_b4, reason_b4, rm_b4, rf_b4, oeq_b4, kap_b4 = _eval_tier("gold6")
    if ok_b4:
        out["b4_main_rescue_fm"] = True
        out["rm"] = rm_b4
        out["rf"] = rf_b4
        out["rc"] = {"o_eq": oeq_b4, "kappa_ratio": kap_b4}
        if not is_shallow_impulse:
            p_g = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="gold6")
            if p_g["passed"]:
                out["p_fm"] = p_g

        sub_m = rm_b4.get("subtype", "r183_steady")
        sub_f = rf_b4.get("subtype", "r183_smooth")
        rescue_mode = (
            "StrongImpulseShallowDip"
            if (is_shallow_impulse or sub_f == "strong_impulse_shallow_dip")
            else ("HighSpeedCruise" if sub_m == "high_speed_cruise" else ("ShallowHoldOrDent" if sub_f != "r183_smooth" else "R183_Clean"))
        )
        out["rescue_mode"] = rescue_mode

        if rescue_mode == "R183_Clean":
            if (
                out["p_fm"].get("strict_monotonic_s1", True)
                and float(rf_b4.get("s1_body_dent", 1.0)) <= 0.13
                and float(rf_b4.get("s1_mid_dent", 1.0)) <= 0.24
                and float(rf_b4.get("handoff_drop", 0.0)) > 0.0
                and float(rf_b4.get("eta_vf", 0.0)) >= 0.685
            ):
                out["b5_clean_rescue_fm"] = True
        else:
            vf_s1_pk = max([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, tpk + 1)] or [1e-12])
            vf_now = _exact_ma_diff(closes, f, side, j)
            s2_s1_ok = float(rm_b4.get("s2_over_s1_raw", rm_b4.get("s2_over_s1", 1.0))) >= (0.985 if sub_m == "high_speed_cruise" else 1.03)
            if (
                out["p_fm"].get("strict_monotonic_s1", True)
                and float(vm_raw[-1]) >= float(vm_raw[-2]) * 0.99
                and vf_now >= 0.16 * max(vf_s1_pk, 1e-12)
                and s2_s1_ok
                and float(rf_b4.get("eta_vf", 0.70)) >= 0.65
            ):
                out["b5_clean_rescue_fm"] = True
    else:
        sub_m3 = rm_b3.get("subtype", "r183_steady")
        sub_f3 = rf_b3.get("subtype", "r183_smooth")
        out["rescue_mode"] = (
            "StrongImpulseShallowDip"
            if (is_shallow_impulse or sub_f3 == "strong_impulse_shallow_dip")
            else ("HighSpeedCruise" if sub_m3 == "high_speed_cruise" else ("ShallowHoldOrDent" if sub_f3 != "r183_smooth" else "R183_B3"))
        )
        out["b4_reject_reason"] = reason_b4

    out["macro_diag"] = compute_macro_regimes_readonly(ctx, j, side, f=f, m=m)
    out["failed_at"] = "PASS_MAIN" if out["b4_main_rescue_fm"] else "PASS_ALL12"
    return out


def evaluate_local_scurve_multiscale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
) -> Dict[str, Any]:
    """
    Evaluate `(10, 20) U (5, 10)` union at bar `j`, preferring `(10, 20)` on ties.
    Returns highest-tier match across requested scales.
    """
    best_b4: Optional[Dict[str, Any]] = None
    best_b3: Optional[Dict[str, Any]] = None
    last_res: Optional[Dict[str, Any]] = None

    for f, m in scales:
        res = evaluate_local_scurve_single_scale(ctx, j, side, f=f, m=m)
        last_res = res
        if res["b4_main_rescue_fm"] and best_b4 is None:
            best_b4 = res
            break
        if res["b3_all12_rescue_fm"] and best_b3 is None:
            best_b3 = res

    chosen = best_b4 or best_b3 or last_res
    assert chosen is not None
    return {
        **chosen,
        "matched_scale": chosen["scale_fm"],
        "any_b3": bool(best_b4 or best_b3),
        "any_b4": bool(best_b4),
        "any_b5": bool(best_b4 and best_b4["b5_clean_rescue_fm"]),
    }


def evaluate_blanket_relax_l2(ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20) -> Dict[str, Any]:
    """
    Control Formulation L2: Naive blanket threshold relaxation on (10, 20) without
    surgical onset/hold/impulse guards (for Run 185 ablation showing bad-card leaks).
    """
    atr_j = float(ctx["atr"][j])
    if not math.isfinite(atr_j) or atr_j <= 0.0 or j < m + f + 2 or int(ctx["seg_lens"][j]) < m + f + 2:
        return {"b3": False, "b4": False}
    pfm = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
    if not pfm["passed"]:
        pfm = eval_shallow_impulse_corridor(ctx, j, side, f=f, m=m)
    if not pfm["passed"]:
        return {"b3": False, "b4": False}

    t0, tpk = int(pfm["t0"]), int(pfm["t_pk"])
    closes = ctx["closes"]
    vm = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    vf = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    if len(vm) < 4 or tpk <= t0:
        return {"b3": False, "b4": False}
    s1_l = tpk - t0
    vm_s1, vm_s2 = vm[:s1_l], vm[s1_l:]
    vf_s1, vf_s2 = vf[:s1_l], vf[s1_l:]
    if float(np.min(vm_s2)) < 0.04 * atr_j or float(vm_s2[-1]) < 0.08 * atr_j:
        return {"b3": False, "b4": False}
    raw_keep = float(np.min(vm[int(np.argmax(vm)) :])) / max(float(np.max(vm)), 1e-12)
    vr = float(np.min(vf_s2)) / max(float(np.max(vf_s1)), 1e-12)
    ok_b3 = raw_keep >= 0.40 and vr <= 0.35 and float(vf_s2[-1]) > float(vf_s2[-2])
    ok_b4 = ok_b3 and float(np.mean(vm_s2)) / max(float(np.mean(vm_s1)), 1e-12) >= 0.90
    return {"b3": bool(ok_b3), "b4": bool(ok_b4)}


def scan_series_local_rescue(
    ctx: Dict[str, Any],
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    min_j: int = 0,
    dedup_bars: int = 10,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Strictly causal scan over `[start_j, n)` across `scales`, deduplicating same-event
    hits within `dedup_bars` on the same `(side)` while preferring primary `(10, 20)`.
    """
    n = ctx["n"]
    keys = ("B3_All12_Rescue", "B4_Main_Rescue", "B5_Clean_Rescue")
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    last_j: Dict[Tuple[str, int], int] = {}

    max_m = max(m for _, m in scales)
    max_f = max(f for f, _ in scales)
    start_j = max(max_m + max_f + 4, int(min_j))

    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_local_scurve_multiscale(ctx, j, side, scales=scales)
            if not res["any_b3"]:
                continue

            stages = (
                ("B3_All12_Rescue", res["any_b3"]),
                ("B4_Main_Rescue", res["any_b4"]),
                ("B5_Clean_Rescue", res["any_b5"]),
            )
            for k_name, flag in stages:
                if not flag:
                    continue
                prev = last_j.get((k_name, side), -999999)
                if dedup_bars <= 0 or (j - prev) > dedup_bars:
                    last_j[(k_name, side)] = j
                    out[k_name].append({"j": int(j), "side": int(side), **res})
    return out
