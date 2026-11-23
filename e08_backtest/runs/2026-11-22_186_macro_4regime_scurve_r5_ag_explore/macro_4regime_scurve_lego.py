#!/usr/bin/env python3
"""
Run 186: 4-Regime Macro Background + Non-Climax Slow-Line Carrier + Latest Blind-Review Fixes
==============================================================================================
Strict D-59 zero-P&L pattern-recognition module. Pure OHLC + drift-free causal SMA
+ causal ATR(14) noise floor only. Never imports or reuses sealed Run 178 or mutates
hashed files in Run 179..185.

Design (Step 2 of ZPJ's two-step instruction: "救回,,,再考虑大环境"):
  1. Immediate Slow-Line Carrier `MA_s` (`20` for `5/10`, `35` for `10/20`, `60` for `20/35`)
     + Non-Climax Onset Guard (`gms(t0) <= 0.85 ATR` on B4, blocking climax late waves such as
     `R183_STDACC1020_16`) + Carrier Slope Floor (blocking dead/negative carriers such as
     `R185_LCRES_01` and `R185_STUN_12`).
  2. Four Macro Background Regimes (fixed `atr[j]` normalized for exact affine mirror symmetry):
     - `Regime_Squeeze`: prior `(5,10,20,35)` squeeze `<= 0.88 ATR` followed by `>= 1.75x` expansion.
     - `Regime_River_Arc`: aligned `(20,35,60)` river OR `MA35/50/60` actively curving/arcing.
     - `Regime_Fractal_S3`: macro `(35,60)` in Stage-3 widening acceleration.
     - `Regime_OversoldImpulse`: fresh cross (`gms(t0) <= 0.25`) + strong first-wave impulse & turning carrier.
  3. Exact Local/Scale Fixes from ZPJ's latest blind reviews (`R183`, `R185_LCRES`, `R185_STUN`):
     - Unrounded Stage-1 pre-trough velocity rebound veto (blocks `R183 #04`, `#16`, `R185_LCRES #01`;
       preserves rounded `Gold6 STR-V2-0012/S-0060`).
     - Premature shallow-turn veto & decelerating-at-`j` veto (blocks `R183 #11` premature `13:45` bar
       in both `B3` & `B4` and shifts trigger to `2025-10-24 14:30`; blocks `R185_STUN #11/#12` tails).
     - `MA5/10` discipline: disallow `HighSpeedCruise`, require `pk_g_atr >= 0.95` unless strong negative hook
       (keeps `R185_LCRES #11 good`), restrict `MA5/10 StrongImpulseShallowDip` to `vr <= 0.10`
       (`STR-V2-0012/S-0607`) or fresh reversal with strictly rising `vm_s2` (`STR-V2-0012/S-0587`),
       eliminating `R185_LCRES #01, #03, #06, #07`.
  4. Slow-Timeframe (`8d`) Macro-Dimensionless Midline & Micro-Vmax Rescue inside
     `Regime_River_Arc U Regime_Squeeze`, rescuing `STR-V2-0012/S-0668` (`DCE.p 8d long`, `j=262`).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN183_DIR = ROOT / "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore"
RUN185_DIR = ROOT / "e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore"
for _d in (RUN183_DIR, RUN185_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import local_scurve_rescue_lego as lsr  # noqa: E402
import steady_accel_scurve_lego as sal  # noqa: E402

_exact_ma_diff = sal._exact_ma_diff


def precompute_ma_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120),
) -> Dict[str, Any]:
    """Causal MA context with drift-free sliding-window SMAs across micro and macro periods."""
    return sal.precompute_ma_context(opens, highs, lows, closes, times, tf_sec=tf_sec, periods=periods)


def _compute_4macro_diagnostics(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    t0: int,
    pk_g_atr: float,
    retrace_ratio: float,
    tier: str,
) -> Dict[str, Any]:
    """
    Compute immediate slow carrier (`MA_s`) and 4 macro background regime flags,
    all normalized solely by fixed `atr[j]` for exact affine mirror invariance.
    """
    atr_j = float(ctx["atr"][j])
    smas, closes, seg_lens = ctx["smas"], ctx["closes"], ctx["seg_lens"]
    s_p = 20 if f == 5 else (60 if f == 20 else 35)
    has_s = s_p in smas and j > s_p and int(seg_lens[j]) > s_p and math.isfinite(float(smas[s_p][j]))
    if not has_s:
        return {
            "carrier_ok": False,
            "carrier_reason": "missing_carrier_s",
            "river": False,
            "any_regime": False,
            "regimes": [],
            "s_period": s_p,
        }

    vs_j = _exact_ma_diff(closes, s_p, side, j) / atr_j
    vs_prev3 = _exact_ma_diff(closes, s_p, side, j - 3) / atr_j if (j - 3 > s_p and int(seg_lens[j - 3]) > s_p) else vs_j
    dv_s = vs_j - vs_prev3
    gms_j = float(side) * (float(smas[m][j]) - float(smas[s_p][j])) / atr_j
    has_s_t0 = t0 >= s_p and int(seg_lens[t0]) >= s_p and math.isfinite(float(smas[s_p][t0]))
    gms_t0 = float(side) * (float(smas[m][t0]) - float(smas[s_p][t0])) / atr_j if has_s_t0 else float("nan")

    carrier_ok = True
    carrier_reason = "ok"
    if tier == "gold6":
        min_vs = 0.042 if f == 5 else 0.022
        if vs_j < min_vs:
            carrier_ok, carrier_reason = False, f"carrier_vs_weak({vs_j:.3f}<{min_vs})"
    else:
        min_vs_b3 = 0.035 if f == 5 else -0.008
        if vs_j < min_vs_b3 or (vs_j < 0.015 and not (dv_s >= 0.015 and gms_j >= 0.35)):
            carrier_ok, carrier_reason = False, f"carrier_vs_weak_b3({vs_j:.3f})"

    max_gms_t0 = 0.85 if tier == "gold6" else 0.95
    if carrier_ok and math.isfinite(gms_t0) and gms_t0 > max_gms_t0:
        carrier_ok, carrier_reason = False, f"climax_late_wave_gms_t0({gms_t0:.2f})"
    min_gms_j = 0.16 if tier == "gold6" else 0.12
    if carrier_ok and gms_j < min_gms_j:
        carrier_ok, carrier_reason = False, f"carrier_gms_j_narrow({gms_j:.2f})"
    if carrier_ok and math.isfinite(gms_t0) and gms_j < gms_t0 - 0.05:
        carrier_ok, carrier_reason = False, f"carrier_shrinking({gms_t0:.2f}->{gms_j:.2f})"

    has60 = 60 in smas and j > 60 and int(seg_lens[j]) > 60 and math.isfinite(float(smas[60][j]))
    has50 = 50 in smas and j > 50 and int(seg_lens[j]) > 50 and math.isfinite(float(smas[50][j]))
    has35 = 35 in smas and j > 35 and int(seg_lens[j]) > 35 and math.isfinite(float(smas[35][j]))

    g20_35 = float(side) * (float(smas[20][j]) - float(smas[35][j])) / atr_j if has35 else float("nan")
    g35_60 = float(side) * (float(smas[35][j]) - float(smas[60][j])) / atr_j if (has35 and has60) else float("nan")
    v35 = _exact_ma_diff(closes, 35, side, j) / atr_j if (has35 and j > 35 and int(seg_lens[j]) > 35) else float("nan")
    v50 = _exact_ma_diff(closes, 50, side, j) / atr_j if (has50 and j > 50 and int(seg_lens[j]) > 50) else float("nan")
    v60 = _exact_ma_diff(closes, 60, side, j) / atr_j if (has60 and j > 60 and int(seg_lens[j]) > 60) else float("nan")
    dv35 = (
        (_exact_ma_diff(closes, 35, side, j) - _exact_ma_diff(closes, 35, side, j - 3)) / atr_j
        if (has35 and j - 3 > 35 and int(seg_lens[j - 3]) > 35)
        else float("nan")
    )
    dv50 = (
        (_exact_ma_diff(closes, 50, side, j) - _exact_ma_diff(closes, 50, side, j - 3)) / atr_j
        if (has50 and j - 3 > 50 and int(seg_lens[j - 3]) > 50)
        else float("nan")
    )
    dv60 = (
        (_exact_ma_diff(closes, 60, side, j) - _exact_ma_diff(closes, 60, side, j - 3)) / atr_j
        if (has60 and j - 3 > 60 and int(seg_lens[j - 3]) > 60)
        else float("nan")
    )

    sq_vals = []
    if has35:
        for k in range(max(35, j - 35), max(35, j - 4)):
            if int(seg_lens[k]) >= 35 and math.isfinite(float(smas[35][k])):
                band = [float(smas[p][k]) for p in (5, 10, 20, 35)]
                sq_vals.append((max(band) - min(band)) / atr_j)
    min_sq35 = min(sq_vals) if sq_vals else 99.0
    now_sp35 = (
        (max(float(smas[p][j]) for p in (5, 10, 20, 35)) - min(float(smas[p][j]) for p in (5, 10, 20, 35))) / atr_j
        if has35
        else 0.0
    )

    r_squeeze = bool(has35 and min_sq35 <= 0.88 and now_sp35 >= max(1.05, min_sq35 * 1.75))
    river = bool(has35 and has60 and g20_35 > 0.05 and g35_60 > 0.0 and v35 > 0.015 and v60 > -0.015)
    big_arc = bool(
        (math.isfinite(v35) and math.isfinite(dv35) and v35 > 0.010 and dv35 > 0.010)
        or (math.isfinite(v50) and math.isfinite(dv50) and v50 > 0.005 and dv50 > 0.008)
        or (math.isfinite(v60) and math.isfinite(dv60) and v60 > -0.005 and dv60 > 0.008)
        or (not has60 and has35 and math.isfinite(v35) and v35 > 0.035)
    )
    r_river_arc = river or big_arc
    r_fractal_s3 = bool(has35 and has60 and g35_60 > 0.15 and v35 > 0.025 and (v35 - v60) > 0.012)
    fresh_onset = (not math.isfinite(gms_t0)) or (gms_t0 <= 0.25)
    r_oversold_impulse = bool(
        fresh_onset
        and vs_j >= (0.048 if tier == "gold6" else -0.008)
        and dv_s >= 0.012
        and ((pk_g_atr >= 1.15 and retrace_ratio <= 0.56) or (f == 5 and pk_g_atr >= 0.64 and gms_j >= 0.30))
    )

    regimes: List[str] = []
    if r_squeeze:
        regimes.append("Regime_Squeeze")
    if r_river_arc:
        regimes.append("Regime_River_Arc")
    if r_fractal_s3:
        regimes.append("Regime_Fractal_S3")
    if r_oversold_impulse:
        regimes.append("Regime_OversoldImpulse")

    return {
        "carrier_ok": carrier_ok,
        "carrier_reason": carrier_reason,
        "river": river,
        "any_regime": bool(regimes),
        "regimes": regimes,
        "s_period": s_p,
        "vs_j": round(vs_j, 4),
        "dv_s": round(dv_s, 4),
        "gms_t0": round(gms_t0, 3) if math.isfinite(gms_t0) else None,
        "gms_j": round(gms_j, 3),
        "min_sq35": round(min_sq35, 3) if math.isfinite(min_sq35) else None,
    }


def eval_macro_carrier_4regimes(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    t0: int,
    tpk: int,
    pk_g_atr: float,
    retrace_ratio: float,
    tier: str,
    strict_river_only: bool = False,
) -> Dict[str, Any]:
    """Gate macro background: Formulation M1 uses Carrier + 4-Regime Union; M3 uses StrictRiverOnly."""
    diag = _compute_4macro_diagnostics(ctx, j, side, f, m, t0, pk_g_atr, retrace_ratio, tier)
    if not diag["carrier_ok"]:
        return {**diag, "passed": False, "reason": diag["carrier_reason"]}
    if strict_river_only:
        if not diag["river"]:
            return {**diag, "passed": False, "reason": "not_strict_river_20_35_60"}
        return {**diag, "passed": True, "reason": "ok"}
    if not diag["any_regime"]:
        return {**diag, "passed": False, "reason": "no_macro_regime"}
    return {**diag, "passed": True, "reason": "ok"}


def evaluate_macro_scurve_single_scale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    mode: str = "M1",
) -> Dict[str, Any]:
    """
    Evaluate Run 186 S-curve recognizer at bar `j` on scale `(f, m)`:
      - mode="M1": 4-Regime Macro + Non-Climax Carrier + Local/Scale Fixes + `8d` Dimensionless Rescue.
      - mode="M2": Pure Local Refined (`use_macro=False`) ablation control.
      - mode="M3": Strict `MA20>MA35>MA60` River-Only ablation control.
    """
    use_macro = mode in ("M1", "M3")
    strict_river_only = mode == "M3"
    s_p = 20 if f == 5 else (60 if f == 20 else 35)
    out: Dict[str, Any] = {
        "b3_all12_macro": False,
        "b4_main_macro": False,
        "b5_clean_macro": False,
        "scale_fm": (f, m),
        "carrier_s": s_p,
        "rescue_mode": None,
        "macro_regimes": [],
        "failed_at": "INIT",
    }

    atr_j = float(ctx["atr"][j])
    closes, seg_lens = ctx["closes"], ctx["seg_lens"]
    if not math.isfinite(atr_j) or atr_j <= 0.0 or j < m + f + 2 or int(seg_lens[j]) < m + f + 2:
        out["failed_at"] = "WARMUP"
        return out

    pfm = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier="all12")
    is_shallow_impulse = False
    if not pfm["passed"]:
        pfm_sh = lsr.eval_shallow_impulse_corridor(ctx, j, side, f=f, m=m)
        if pfm_sh["passed"]:
            pfm = pfm_sh
            is_shallow_impulse = True
    if not pfm["passed"]:
        out["failed_at"] = f"Corridor:{pfm['reason']}"
        return out

    t0, tpk = int(pfm["t0"]), int(pfm["t_pk"])
    s1_cnt = tpk - t0
    vm_raw = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    vf_raw = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    if len(vf_raw) <= s1_cnt or s1_cnt < 2 or not (np.all(np.isfinite(vm_raw)) and np.all(np.isfinite(vf_raw))):
        out["failed_at"] = "SHORT_OR_NAN_SEG"
        return out

    vf_s1, vf_s2 = vf_raw[:s1_cnt], vf_raw[s1_cnt:]
    vm_s1, vm_s2 = vm_raw[:s1_cnt], vm_raw[s1_cnt:]
    vf_pk = float(np.max(vf_s1))
    if vf_pk <= 0.0:
        out["failed_at"] = "NONPOS_VF"
        return out

    vf_pre_s2 = vf_s2[:-1] if len(vf_s2) >= 2 else vf_s2
    idx_vmin = int(np.argmin(vf_pre_s2))
    vf_min = float(vf_pre_s2[idx_vmin])
    idx_vmin_full = int(np.argmin(vf_s2))
    vf_min_full = float(vf_s2[idx_vmin_full])

    # Local Fix 1 (blocks R183 #04, R183 #16, R185_LCRES #01 while keeping Gold6 S-0060):
    # Pre-trough velocity bounce when Stage-1 crown remained unrounded (< 0.55) or extreme climax rebound.
    crown_ratio = float(vf_s1[-1]) / vf_pk
    if idx_vmin >= 1:
        pre_trough = vf_pre_s2[: idx_vmin + 1]
        run_min = float(pre_trough[0])
        for v_cur in pre_trough[1:]:
            reb = float(v_cur) - run_min
            if reb > max(0.032 * atr_j, 0.095 * vf_pk) and (float(v_cur) - vf_min) > 0.12 * vf_pk:
                if crown_ratio < 0.55 or reb >= 0.42 * vf_pk:
                    out["failed_at"] = "Fastline:s2_unrounded_pre_trough_bounce"
                    return out
            run_min = min(run_min, float(v_cur))

    def _eval_tier(tier_name: str) -> Tuple[bool, str, Dict[str, Any]]:
        if is_shallow_impulse:
            p_t = pfm
        else:
            p_t = sal.eval_pair_raw_corridor(ctx, j, side, f=f, m=m, tier=tier_name)
            if not p_t["passed"] and tier_name == "gold6":
                if (
                    p_t["reason"] == "retrace_depth_invalid"
                    and pfm.get("retrace_ratio", 0.0) >= 0.14
                    and lsr.eval_shallow_impulse_corridor(ctx, j, side, f=f, m=m)["passed"]
                ):
                    p_t = pfm
                elif p_t["reason"] == "non_unimodal_raw_gap" and pfm["passed"] and len(vf_s2) >= 3:
                    post_cl = vf_s2[idx_vmin_full:]
                    if (
                        2 <= len(post_cl) <= 5
                        and bool(np.all(np.diff(post_cl) > 0))
                        and pfm.get("retrace_ratio", 0.0) >= 0.33
                    ):
                        p_t = pfm
        if not p_t["passed"]:
            return False, f"Corridor_{tier_name}:{p_t['reason']}", {}

        # Local Fix 2 (blocks R183 #11 premature 13:45 in B3 & B4 -> shifts cleanly to 2025-10-24 14:30;
        # also blocks R185_STUN #11/#12 decelerating tails while keeping S-0623 B3 negative trough).
        vf_now_atr = float(vf_s2[-1]) / atr_j
        ret_val = float(p_t.get("retrace_ratio", pfm.get("retrace_ratio", 0.5)))
        if tier_name == "gold6":
            if len(vf_s2) >= 2 and float(vf_s2[-1]) <= float(vf_s2[-2]):
                return False, "Fastline:not_accelerating_at_j", {}
            if ret_val < 0.40 and (vf_now_atr < 0.055 or float(vf_s2[-1]) < 0.14 * vf_pk):
                return False, f"Fastline:premature_shallow_turn({vf_now_atr:.3f})", {}
        else:
            if 0.0 < vf_now_atr < 0.045 and ret_val < 0.36 and (vf_now_atr < 0.12 * (vf_pk / atr_j)):
                return False, f"Fastline:premature_pos_shallow_turn({vf_now_atr:.3f})", {}

        # Scale Fix 3: MA(5, 10) strictness across B3 & B4 (blocks R185_LCRES #01, #03, #06, #07; keeps #11 good & S-0587/S-0607)
        if f == 5 and float(p_t.get("pk_g_atr", 0.0)) < 0.95:
            s2_accel_ratio = float(vm_s2[-1]) / max(float(vm_s2[0]), 1e-12)
            if is_shallow_impulse or (vf_min / vf_pk) > -0.03 or s2_accel_ratio < 2.2:
                return False, f"Corridor:f5_weak_pkg({p_t.get('pk_g_atr')})", {}

        diag_mac = _compute_4macro_diagnostics(
            ctx, j, side, f, m, int(p_t["t0"]), float(p_t.get("pk_g_atr", pfm.get("pk_g_atr", 1.0))), ret_val, tier_name
        )
        if use_macro:
            mac_res = eval_macro_carrier_4regimes(
                ctx,
                j,
                side,
                f,
                m,
                int(p_t["t0"]),
                int(p_t["t_pk"]),
                float(p_t.get("pk_g_atr", pfm.get("pk_g_atr", 1.0))),
                ret_val,
                tier_name,
                strict_river_only=strict_river_only,
            )
            if not mac_res["passed"]:
                return False, f"Macro:{mac_res['reason']}", {}
        else:
            mac_res = {**diag_mac, "passed": True, "reason": "disabled_m2"}

        rm_res = lsr._check_midline_rescue(
            ctx, j, side, f, m, int(p_t["t0"]), int(p_t["t_pk"]), tier_name, is_shallow_impulse
        )
        if f == 5 and rm_res.get("subtype") == "high_speed_cruise":
            if tier_name == "gold6" or float(vm_s2[-1]) < float(vm_s2[0]):
                rm_res = {"passed": False, "reason": "f5_no_cruise_midline"}

        # Step 4: Macro-Backed Slow-Timeframe Dimensionless Midline Rescue (`STR-V2-0012/S-0668` 8d)
        if not rm_res["passed"] and not is_shallow_impulse and use_macro and mac_res["passed"]:
            if any(r in mac_res["regimes"] for r in ("Regime_River_Arc", "Regime_Squeeze")):
                st_len = lsr._steady_len_raw(ctx, m, side, j, atr_j)
                pk_w = float(np.max(vm_raw))
                idx_pk_m = int(np.argmax(vm_raw))
                raw_keep = float(np.min(vm_raw[idx_pk_m:])) / max(pk_w, 1e-12)
                vm_t0_atr = _exact_ma_diff(closes, m, side, int(p_t["t0"])) / atr_j
                pos_tail = 0
                for v_x in reversed(vm_raw):
                    if v_x / atr_j >= 0.020:
                        pos_tail += 1
                    else:
                        break
                s1_pos_mean = float(np.mean(np.maximum(vm_s1, 0.0)))
                s2_mean = float(np.mean(vm_s2))
                if (
                    8 <= st_len <= 20
                    and pos_tail >= 8
                    and raw_keep >= 0.70
                    and vm_t0_atr <= 0.060
                    and float(np.min(vm_s2)) / atr_j >= 0.035
                    and float(vm_s2[-1]) / atr_j >= 0.085
                    and len(vm_s2) >= 3
                    and bool(np.all(np.diff(vm_s2[-3:]) > 0))
                    and s2_mean >= 1.35 * max(s1_pos_mean, 1e-12)
                ):
                    rm_res = {
                        "passed": True,
                        "reason": "ok",
                        "subtype": "macro_dimensionless_steady_accel",
                        "steady_len": st_len,
                        "s2_over_s1_raw": round(s2_mean / max(s1_pos_mean, 1e-12), 4),
                        "convex_ratio": 0.35,
                    }

        if not rm_res["passed"]:
            return False, f"Midline:{rm_res['reason']}", {}

        rf_res = lsr._check_fastline_rescue(
            ctx, j, side, f, m, int(p_t["t0"]), int(p_t["t_pk"]), tier_name, vm_raw, is_shallow_impulse
        )
        if not rf_res["passed"] and not is_shallow_impulse:
            rsn_f = str(rf_res.get("reason", ""))
            post_cl = vf_s2[idx_vmin_full:]
            if rsn_f.startswith("s2_early_bottom_rally") and 2 <= len(post_cl) <= 5 and bool(np.all(np.diff(post_cl) > 0)):
                if (
                    -0.50 <= (vf_min_full / vf_pk) <= -0.02
                    and float(post_cl[-1]) >= 0.22 * vf_pk
                    and float(vm_s2[-1]) >= 0.80 * float(np.max(vm_raw))
                ):
                    rf_res = {
                        "passed": True,
                        "reason": "ok",
                        "subtype": "crisp_monotonic_post_trough_climb",
                        "vel_ratio": round(vf_min_full / vf_pk, 4),
                        "eta_vf": 0.78,
                    }
            elif rsn_f.startswith("micro_noise_vmax") and rm_res.get("subtype") == "macro_dimensionless_steady_accel":
                vr_raw = vf_min_full / vf_pk
                if (
                    vf_pk / atr_j >= 0.145
                    and -0.52 <= vr_raw <= -0.15
                    and float(vf_s2[-1]) >= 0.65 * vf_pk
                    and 2 <= len(post_cl) <= 5
                    and bool(np.all(np.diff(post_cl) > 0))
                ):
                    rf_res = {
                        "passed": True,
                        "reason": "ok",
                        "subtype": "macro_dimensionless_smooth",
                        "vel_ratio": round(vr_raw, 4),
                        "eta_vf": 0.75,
                    }

        if not rf_res["passed"]:
            return False, f"Fastline:{rf_res['reason']}", {}

        if f == 5 and rf_res.get("subtype") == "strong_impulse_shallow_dip":
            vr_v = float(rf_res.get("vel_ratio", 1.0))
            gms_t0_v = diag_mac.get("gms_t0")
            gms_j_v = diag_mac.get("gms_j")
            strict_rising_vm_s2 = len(vm_s2) >= 2 and bool(np.all(np.diff(vm_s2) > 0))
            near_zero_bend = vr_v <= 0.10
            fresh_reversal_surge = (
                gms_t0_v is not None
                and gms_t0_v <= 0.0
                and strict_rising_vm_s2
                and (gms_j_v is None or float(gms_j_v) <= 1.30)
            )
            if not (near_zero_bend or fresh_reversal_surge):
                return False, f"Fastline:f5_runaway_stick(vr={vr_v:.3f},gms0={gms_t0_v})", {}

        use_mid_tri = (not is_shallow_impulse) and (
            rm_res.get("subtype") in ("r183_steady", "macro_dimensionless_steady_accel")
        )
        rc_w = sal.eval_pure_oeq_and_kappa_v2(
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
            return False, f"OeqKap:{rc_w['reason']}", {}
        if tier_name == "gold6" and float(rc_w["kappa_ratio"]) > 0.72:
            return False, f"Kappa_high({rc_w['kappa_ratio']}>0.72)", {}

        return True, "ok", {"p_fm": p_t, "mac": mac_res, "rm": rm_res, "rf": rf_res, "rc": rc_w}

    ok3, rsn3, d3 = _eval_tier("all12")
    if not ok3:
        out["failed_at"] = rsn3
        return out

    out["b3_all12_macro"] = True
    out["p_fm"] = d3["p_fm"]
    out["mac"] = d3["mac"]
    out["rm"] = d3["rm"]
    out["rf"] = d3["rf"]
    out["rc"] = d3["rc"]
    out["macro_regimes"] = list(d3["mac"].get("regimes", []))

    ok4, rsn4, d4 = _eval_tier("gold6")
    if ok4:
        out["b4_main_macro"] = True
        out["p_fm"] = d4["p_fm"]
        out["mac"] = d4["mac"]
        out["rm"] = d4["rm"]
        out["rf"] = d4["rf"]
        out["rc"] = d4["rc"]
        out["macro_regimes"] = list(d4["mac"].get("regimes", []))

        sub_m = d4["rm"].get("subtype", "r183_steady")
        sub_f = d4["rf"].get("subtype", "r183_smooth")
        rescue_mode = (
            "StrongImpulseShallowDip"
            if (is_shallow_impulse or sub_f == "strong_impulse_shallow_dip")
            else (
                "Macro8dDimless"
                if sub_m == "macro_dimensionless_steady_accel"
                else (
                    "HighSpeedCruise"
                    if sub_m == "high_speed_cruise"
                    else (
                        "CrispPostTroughClimb"
                        if sub_f == "crisp_monotonic_post_trough_climb"
                        else ("ShallowHoldOrDent" if sub_f != "r183_smooth" else "R183_Clean")
                    )
                )
            )
        )
        out["rescue_mode"] = rescue_mode

        if rescue_mode == "R183_Clean":
            if (
                out["p_fm"].get("strict_monotonic_s1", True)
                and float(d4["rf"].get("s1_body_dent", 1.0)) <= 0.13
                and float(d4["rf"].get("s1_mid_dent", 1.0)) <= 0.24
                and float(d4["rf"].get("handoff_drop", 0.0)) > 0.0
                and float(d4["rf"].get("eta_vf", 0.0)) >= 0.685
            ):
                out["b5_clean_macro"] = True
        else:
            vf_now = _exact_ma_diff(closes, f, side, j)
            s2_s1_val = float(d4["rm"].get("s2_over_s1_raw", d4["rm"].get("s2_over_s1", 1.0)))
            s2_s1_ok = s2_s1_val >= (0.985 if sub_m == "high_speed_cruise" else 1.03)
            if (
                (out["p_fm"].get("strict_monotonic_s1", True) or sub_m == "macro_dimensionless_steady_accel")
                and float(vm_raw[-1]) >= float(vm_raw[-2]) * 0.99
                and vf_now >= 0.16 * max(vf_pk, 1e-12)
                and s2_s1_ok
                and float(d4["rf"].get("eta_vf", 0.70)) >= 0.65
            ):
                out["b5_clean_macro"] = True
    else:
        sub_m3 = d3["rm"].get("subtype", "r183_steady")
        sub_f3 = d3["rf"].get("subtype", "r183_smooth")
        out["rescue_mode"] = (
            "StrongImpulseShallowDip"
            if (is_shallow_impulse or sub_f3 == "strong_impulse_shallow_dip")
            else ("HighSpeedCruise" if sub_m3 == "high_speed_cruise" else ("ShallowHoldOrDent" if sub_f3 != "r183_smooth" else "R183_B3"))
        )
        out["b4_reject_reason"] = rsn4

    out["failed_at"] = "PASS_MAIN" if out["b4_main_macro"] else "PASS_ALL12"
    return out


def evaluate_macro_scurve_multiscale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    mode: str = "M1",
) -> Dict[str, Any]:
    """
    Evaluate `(10, 20) U (5, 10)` union at bar `j` with carrier `[35] / [20]`,
    preferring `(10, 20)` on ties.
    """
    best_b4: Optional[Dict[str, Any]] = None
    best_b3: Optional[Dict[str, Any]] = None
    last_res: Optional[Dict[str, Any]] = None

    for f, m in scales:
        res = evaluate_macro_scurve_single_scale(ctx, j, side, f=f, m=m, mode=mode)
        last_res = res
        if res["b4_main_macro"] and best_b4 is None:
            best_b4 = res
            break
        if res["b3_all12_macro"] and best_b3 is None:
            best_b3 = res

    chosen = best_b4 or best_b3 or last_res
    assert chosen is not None
    return {
        **chosen,
        "matched_scale": chosen["scale_fm"],
        "triad_fms": (chosen["scale_fm"][0], chosen["scale_fm"][1], chosen["carrier_s"]),
        "any_b3": bool(best_b4 or best_b3),
        "any_b4": bool(best_b4),
        "any_b5": bool(best_b4 and best_b4["b5_clean_macro"]),
    }


def scan_series_macro_scurve(
    ctx: Dict[str, Any],
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    mode: str = "M1",
    min_j: int = 0,
    dedup_bars: int = 10,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Strictly causal scan over `[start_j, n)` across `scales`, deduplicating causally
    by first-trigger within `dedup_bars` AND `(tier, side, t0)` per wave (0 future lookahead).
    """
    n = ctx["n"]
    keys = ("B3_All12_Macro", "B4_Main_Macro", "B5_Clean_Macro")
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    last_j: Dict[Tuple[str, int], int] = {}
    seen_t0: set[Tuple[str, int, int, int, int]] = set()

    max_m = max(m for _, m in scales)
    max_f = max(f for f, _ in scales)
    start_j = max(max_m + max_f + 4, int(min_j))

    for j in range(start_j, n):
        for side in (1, -1):
            res = evaluate_macro_scurve_multiscale(ctx, j, side, scales=scales, mode=mode)
            if not res["any_b3"]:
                continue

            f_m, m_m = res["matched_scale"]
            t0_w = int(res.get("p_fm", {}).get("t0", j))
            stages = (
                ("B3_All12_Macro", res["any_b3"]),
                ("B4_Main_Macro", res["any_b4"]),
                ("B5_Clean_Macro", res["any_b5"]),
            )
            for k_name, flag in stages:
                if not flag:
                    continue
                prev = last_j.get((k_name, side), -999999)
                wave_key = (k_name, side, f_m, m_m, t0_w)
                if (dedup_bars <= 0 or (j - prev) > dedup_bars) and wave_key not in seen_t0:
                    last_j[(k_name, side)] = j
                    seen_t0.add(wave_key)
                    out[k_name].append({"j": int(j), "side": int(side), **res})
    return out
