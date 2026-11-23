from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

_RUNS_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"))
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_180_smooth_scurve_relvel_damping_ag_explore"))
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore"))

import pure_ma1020_foundation as pmf
import smooth_scurve_relvel_lego as ssr
import four_beat_ma_relay_lego as fbr

_TIER_CFG = pmf._TIER_CFG
_SMOOTH_CFG = ssr._SMOOTH_CFG
_BEAT_CFG = fbr._BEAT_CFG

_CARRIER_CFG: Dict[str, Dict[str, float]] = {
    "gold6": {
        "max_gms_t0": 0.45,
        "min_gms_j": 0.18,
        "min_dg_ms_s2": 0.10,
        "min_vs_s2": -0.005,
        "min_vs_end": 0.035,
    },
    "all12": {
        "max_gms_t0": 0.65,
        "min_gms_j": 0.18,
        "min_dg_ms_s2": 0.08,
        "min_vs_s2": -0.005,
        "min_vs_end": 0.035,
    },
}

_GOLD6_UNCONDITIONAL_S2_VS_EARLY_MIN = 1.15


def compute_multi_scale_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Causal drift-free MA context supporting multi-scale (f, m, s) triads up to MA168."""
    return ssr.compute_drift_free_context(
        opens, highs, lows, closes, times, tf_sec=tf_sec, periods=periods
    )


def _exact_ma_diff_h(
    closes: np.ndarray, period: int, side: int, k: int, h: int = 1
) -> float:
    """Exact drift-free h-bar average step slope of SMA(period) in `side` direction."""
    if k - period - h + 1 < 0:
        return 0.0
    if h <= 1:
        return ssr._exact_ma_diff(closes, period, side, k)
    diff_sum = float(np.sum(closes[k - h + 1 : k + 1] - closes[k - period - h + 1 : k - period + 1]))
    return float(side) * diff_sum / (float(period) * float(h))


def _exact_gap_atr(
    closes: np.ndarray, pa: int, pb: int, side: int, k: int, atr_k: float
) -> float:
    """Drift-free gap (MA_a - MA_b)/ATR at bar k, exact under affine mirror P' = K - P."""
    if k < pb - 1 or atr_k <= 1e-12:
        return float("nan")
    ref = float(closes[k])
    ma_a = float(np.mean(closes[k - pa + 1 : k + 1] - ref))
    ma_b = float(np.mean(closes[k - pb + 1 : k + 1] - ref))
    return float(side) * (ma_a - ma_b) / float(atr_k)


def _compute_h_scaled_vm_metrics(
    ctx: Dict[str, Any], t0: int, tpk: int, j: int, side: int, m: int, h: int
) -> Dict[str, Any]:
    """Compute Beat-0/1/2/3/4 medium-MA velocity metrics using causal atr[j] and h-step scaling."""
    closes = ctx["closes"]
    atr = ctx["atr"]
    seg = ctx["seg_lens"]
    scale_m = float(m) / 20.0
    atr_j = max(float(atr[j]), 1e-9)

    def vm_at(k: int) -> float:
        if k < m + h or seg[k] < m + h:
            return 0.0
        return _exact_ma_diff_h(closes, m, side, k, h) * scale_m / atr_j

    pre_len = max(5, m // 2)
    pre_start = max(int(m) + h, t0 - pre_len + 1)
    vm_pre = [vm_at(k) for k in range(pre_start, t0 + 1)]
    vm_pre_mean = float(np.mean(vm_pre)) if vm_pre else 0.0

    vm_s1 = np.array([vm_at(k) for k in range(t0 + 1, tpk + 1)], dtype=np.float64)
    vm_s2 = np.array([vm_at(k) for k in range(tpk + 1, j + 1)], dtype=np.float64)
    vm_w = np.concatenate([vm_s1, vm_s2])

    early_n = min(max(3, 3 * h), len(vm_s1))
    vm_early = float(np.mean(vm_s1[:early_n]))
    vm_s1_mean = float(np.mean(vm_s1))
    vm_s2_mean = float(np.mean(vm_s2))
    vm_end = float(vm_s2[-1])

    vm_tv = float(np.sum(np.abs(np.diff(vm_w))))
    vm_net = float(np.max(vm_w) - np.min(vm_w))
    eta_vm = vm_net / max(vm_tv, 1e-6)

    vm_s2_vs_early = vm_s2_mean / max(vm_early, 0.01) if vm_early > 0 else 9.99
    vm_s2_vs_s1 = vm_s2_mean / max(vm_s1_mean, 0.01) if vm_s1_mean > 0 else 9.99
    end_ratio = vm_end / max(vm_s2_mean, 1e-9)

    return {
        "vm_pre_mean": round(vm_pre_mean, 4),
        "vm_early": round(vm_early, 4),
        "vm_s1_mean": round(vm_s1_mean, 4),
        "vm_s2_mean": round(vm_s2_mean, 4),
        "vm_end": round(vm_end, 4),
        "vm_s2_vs_early": round(vm_s2_vs_early, 2),
        "vm_s2_vs_s1": round(vm_s2_vs_s1, 2),
        "eta_vm": round(eta_vm, 3),
        "end_ratio": round(end_ratio, 3),
    }


def eval_four_beat_dynamic_relay_v2(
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
    h: int = 1,
) -> Dict[str, Any]:
    """Upgraded Run 182 4-beat dynamic relay check with unconditional gold6 S2-expansion fix (#07) and h-step scaling."""
    bcfg = _BEAT_CFG[tier]
    if h <= 1 and f <= 20:
        rb = fbr.eval_four_beat_dynamic_relay(
            ctx, t0, tpk, j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=rf
        )
        if not rb.get("passed", False):
            return rb
        if tier == "gold6":
            rto = float(rb.get("vm_s2_vs_early", 0.0))
            if rto < _GOLD6_UNCONDITIONAL_S2_VS_EARLY_MIN:
                out = dict(rb)
                out["passed"] = False
                out["reason"] = f"b3_s2_not_expanding_vs_early({rto:.2f})"
                return out
        return rb

    m_stats = _compute_h_scaled_vm_metrics(ctx, t0, tpk, j, side, m, h)
    vm_pre_mean = m_stats["vm_pre_mean"]
    vm_early = m_stats["vm_early"]
    vm_s1_mean = m_stats["vm_s1_mean"]
    vm_s2_mean = m_stats["vm_s2_mean"]
    vm_s2_vs_early = m_stats["vm_s2_vs_early"]
    vm_s2_vs_s1 = m_stats["vm_s2_vs_s1"]
    eta_vm = m_stats["eta_vm"]
    end_ratio = m_stats["end_ratio"]

    if vm_pre_mean > bcfg["max_vm_pre"]:
        return {**m_stats, "passed": False, "reason": f"4beat:pre_started_vm({vm_pre_mean:.3f})"}
    if vm_early >= bcfg["early_vm_thresh"] and vm_s2_vs_early < bcfg["min_s2_vs_early"]:
        return {**m_stats, "passed": False, "reason": f"4beat:beat2_early_m_spike({vm_early:.3f},{vm_s2_vs_early:.2f})"}
    if tier == "gold6" and vm_s2_vs_early < _GOLD6_UNCONDITIONAL_S2_VS_EARLY_MIN:
        return {**m_stats, "passed": False, "reason": f"4beat:b3_s2_not_expanding_vs_early({vm_s2_vs_early:.2f})"}
    retr = float(p_fm.get("retrace_ratio", 0.5)) if p_fm else 0.5
    if retr >= 0.85 and eta_vm < bcfg["min_eta_vm_tri"]:
        return {**m_stats, "passed": False, "reason": f"4beat:beat2_triangle_s_osc_vm({eta_vm:.2f})"}
    if end_ratio < bcfg["min_end_ratio"]:
        return {**m_stats, "passed": False, "reason": f"4beat:beat3_vm_fading({end_ratio:.2f})"}
    if vm_s2_vs_s1 < 0.70:
        return {**m_stats, "passed": False, "reason": f"4beat:beat23_no_relay({vm_s2_vs_s1:.2f})"}
    return {**m_stats, "passed": True, "reason": "ok"}


def eval_mid_slow_dynamic_carrier(
    ctx: Dict[str, Any],
    t0: int,
    tpk: int,
    j: int,
    side: int,
    m: int = 20,
    s: int = 35,
    tier: str = "gold6",
) -> Dict[str, Any]:
    """3-beat carrier gate ensuring slow MA(s) smoothly supports medium MA(m) during S2."""
    cfg = _CARRIER_CFG[tier]
    closes = ctx["closes"]
    atr = ctx["atr"]
    seg = ctx["seg_lens"]
    scale_s = float(s) / 35.0
    h_s = max(1, int(round(float(s) / 35.0)))

    def gms(k: int) -> float:
        if k < s - 1 or seg[k] < s or atr[k] <= 1e-12:
            return float("nan")
        return _exact_gap_atr(closes, m, s, side, k, atr[k])

    def vs(k: int) -> float:
        if k < s + h_s or seg[k] < s + h_s or atr[k] <= 1e-12:
            return float("nan")
        return _exact_ma_diff_h(closes, s, side, k, h_s) * scale_s / float(atr[k])

    g_t0 = gms(t0)
    g_tpk = gms(tpk)
    g_j = gms(j)

    vs_s2_vals = [vs(k) for k in range(tpk, j + 1)]
    vs_s2_valid = [v for v in vs_s2_vals if math.isfinite(v)]
    vs_end = vs(j)
    vs_s2 = float(np.mean(vs_s2_valid)) if vs_s2_valid else float("nan")
    dg_s2 = (g_j - g_tpk) if (math.isfinite(g_j) and math.isfinite(g_tpk)) else float("nan")

    metrics = {
        "pair_ms": f"MA{m}-MA{s}",
        "gms_t0": None if not math.isfinite(g_t0) else round(g_t0, 3),
        "gms_tpk": None if not math.isfinite(g_tpk) else round(g_tpk, 3),
        "gms_j": None if not math.isfinite(g_j) else round(g_j, 3),
        "dg_ms_s2": None if not math.isfinite(dg_s2) else round(dg_s2, 3),
        "vs_s2": None if not math.isfinite(vs_s2) else round(vs_s2, 4),
        "vs_end": None if not math.isfinite(vs_end) else round(vs_end, 4),
    }

    if math.isfinite(g_t0) and g_t0 > cfg["max_gms_t0"]:
        return {**metrics, "passed": False, "reason": f"carrier:ms_overextended_t0({g_t0:.2f})"}
    if not math.isfinite(g_j) or g_j < cfg["min_gms_j"]:
        return {**metrics, "passed": False, "reason": f"carrier:ms_gap_low_j({g_j:.2f})"}
    if math.isfinite(dg_s2) and dg_s2 < cfg["min_dg_ms_s2"]:
        return {**metrics, "passed": False, "reason": f"carrier:ms_corridor_shrunk_s2({dg_s2:.2f})"}
    if not math.isfinite(vs_s2) or vs_s2 < cfg["min_vs_s2"]:
        return {**metrics, "passed": False, "reason": f"carrier:slow_counter_s2({vs_s2:.3f})"}
    if not math.isfinite(vs_end) or vs_end < cfg["min_vs_end"]:
        return {**metrics, "passed": False, "reason": f"carrier:slow_not_curving_end({vs_end:.3f})"}

    return {**metrics, "passed": True, "reason": "ok"}


def _eval_large_scale_fm_tier(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    """Scale-normalized causal window evaluator for large macro triads (f >= 35)."""
    cfg = _TIER_CFG[tier]
    scfg = _SMOOTH_CFG[tier]
    closes = ctx["closes"]
    atr = ctx["atr"]
    seg = ctx["seg_lens"]

    h = max(1, int(round(float(f) / 10.0)))
    scale_f = float(f) / 10.0
    scale_m = float(m) / 20.0
    scale_t_hi = scale_f
    scale_t_lo = math.sqrt(scale_f)
    gap_scale = math.sqrt(max(0.25, float(m - f) / 10.0))

    min_s1 = max(2, int(round(cfg["min_s1_unit"] * scale_t_lo)))
    max_s1 = int(round(cfg["max_s1_unit"] * scale_t_hi))
    min_s2 = max(2, int(round(cfg["min_s2_unit"] * scale_t_lo)))
    max_s2 = int(round(cfg["max_s2_unit"] * scale_t_hi))
    min_tot = max(4, int(round(cfg["min_tot_unit"] * scale_t_lo)))
    max_tot = int(round(cfg["max_tot_unit"] * scale_t_hi))

    start_k = max(int(m) + h, j - max_tot - 2)
    if j - start_k + int(m) + h > seg[j]:
        return {"passed": False, "reason": "short_seg"}
    if atr[j] <= 1e-12:
        return {"passed": False, "reason": "bad_atr"}

    # Check scaled steady progression of MA_m over the recent local steady horizon
    lb_m = max(6, int(round(8.0 * scale_t_lo)))
    if j - lb_m < int(m) + h:
        return {"passed": False, "reason": "short_seg"}
    vm_rec = np.array(
        [_exact_ma_diff_h(closes, m, side, k, h) * scale_m / float(atr[k]) if atr[k] > 1e-12 else 0.0 for k in range(j - lb_m + 1, j + 1)],
        dtype=np.float64,
    )
    vm_now = float(vm_rec[-1])
    if vm_now < cfg["min_vm_j"] or float(np.mean(vm_rec[-4:])) < 0.075 or float(np.min(vm_rec[-4:])) < -0.005:
        return {"passed": False, "reason": f"not_steady_advancing({vm_now:.3f})"}

    g_map: Dict[int, float] = {}
    for k in range(start_k, j + 1):
        if atr[k] <= 1e-12:
            return {"passed": False, "reason": "bad_atr"}
        g_map[k] = _exact_gap_atr(closes, f, m, side, k, atr[k])

    g_now = g_map[j]
    if g_now <= 0.0:
        return {"passed": False, "reason": "f_not_ahead"}

    # Adjust velocity ratio tolerance cleanly when m/f < 2.0 (e.g. MA35-MA50 has m/f=1.43)
    ratio_comp = max(0.0, 2.0 - float(m) / float(f))
    max_vr_eff = scfg["max_vr"] + 0.30 * ratio_comp
    atr_j = float(atr[j])
    rf_m = max(1.0, 2.0 * float(f) / float(m))
    lag_diff = 0.5 * float(m - f)

    # Precompute h-step normalized and raw velocities across [start_k..j]
    vf_arr = {
        k: (_exact_ma_diff_h(closes, f, side, k, h) * scale_f / atr_j)
        for k in range(start_k, j + 1)
    }
    vf_raw_arr = {
        k: _exact_ma_diff_h(closes, f, side, k, h)
        for k in range(start_k, j + 1)
    }
    vm_raw_arr = {
        k: _exact_ma_diff_h(closes, m, side, k, h)
        for k in range(start_k, j + 1)
    }

    best_fail = "no_valid_window"
    for t0 in range(j - min_tot, max(start_k, j - max_tot) - 1, -1):
        g_t0 = g_map[t0]
        if g_t0 < -0.25 * gap_scale or g_t0 > 0.85 * gap_scale:
            continue
        tpk_lo = t0 + min_s1
        tpk_hi = min(j - min_s2, t0 + max_s1)
        if tpk_lo > tpk_hi:
            continue
        tpk_arg = max(range(tpk_lo, tpk_hi + 1), key=lambda k: g_map[k])
        tpk_cands = sorted(
            [
                k for k in range(max(tpk_lo, tpk_arg - h), min(tpk_hi, tpk_arg + h) + 1)
                if g_map[k] >= 0.94 * g_map[tpk_arg]
            ],
            key=lambda k: (0 if k <= tpk_arg else 1, k),
        )
        for tpk in tpk_cands:
            s1_len = tpk - t0
            s2_len = j - tpk
            tot_len = j - t0
            if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
                continue
            pk_g = g_map[tpk]
            pk_g_scaled = pk_g / gap_scale
            if pk_g_scaled > cfg["max_pk_g"] or pk_g < g_now + 0.15:
                best_fail = "pk_gap_out"
                continue
            retrace = (pk_g - g_now) / max(1e-9, pk_g - max(0.0, g_t0))
            if retrace < cfg["min_retrace"]:
                best_fail = "retrace_low"
                continue
            min_g_s2 = min(g_map[k] for k in range(tpk, j + 1))
            if min_g_s2 < cfg["min_g_s2"] * gap_scale:
                best_fail = "gap_s2_deep_cross"
                continue
            if g_now / max(1e-9, pk_g) > cfg["max_g_now_ratio"]:
                best_fail = "g_now_too_high"
                continue

            # Smooth S-curve on MA_f (h-step normalized by atr_j)
            vf_s1 = np.array([vf_arr[k] for k in range(t0 + 1, tpk + 1)], dtype=np.float64)
            vf_s2 = np.array([vf_arr[k] for k in range(tpk + 1, j + 1)], dtype=np.float64)
            v_max = float(np.max(vf_s1))
            v_min = float(np.min(vf_s2))
            if v_max < 0.24:
                best_fail = "micro_noise_vmax"
                continue
            vel_ratio = v_min / v_max
            if vel_ratio < scfg["min_vr"] or vel_ratio > max_vr_eff:
                best_fail = f"f_invalid_vel_ratio({vel_ratio:.3f})"
                continue
            vf_s1_dec = vf_s1[::h] if len(vf_s1[::h]) >= 4 else vf_s1
            mid_d, body_d, _ = ssr._compute_s1_dent_depths(vf_s1_dec, float(np.max(vf_s1_dec)))
            crown_depth = max(mid_d, body_d)
            if crown_depth > scfg["max_crown"]:
                best_fail = f"f_s1_not_smooth_crown({crown_depth:.2f})"
                continue
            eta_vf = ssr._compute_eta_vf(vf_s2, v_max, v_min)
            vf_now = float(vf_s2[-1])
            if vf_now < cfg["min_vf_j"]:
                best_fail = f"vf_now_low({vf_now:.3f})"
                continue

            # Run 180 ATR-free overshoot & second-order damping on h-step raw differences
            vf_raw = np.array([vf_raw_arr[k] for k in range(t0 + 1, j + 1)], dtype=np.float64)
            vm_raw = np.array([vm_raw_arr[k] for k in range(t0 + 1, j + 1)], dtype=np.float64)
            if len(vf_raw) < 4 or s1_len < 2:
                continue
            vm_mean = float(np.mean(vm_raw))
            v_max_raw = float(np.max(vf_raw[:s1_len]))
            if v_max_raw <= 0.0 or vm_mean <= 0.0:
                best_fail = "rel:vm_nonpos"
                continue
            rel_s1 = (float(np.mean(vf_raw[:s1_len])) / vm_mean) * rf_m
            rel_max = (v_max_raw / vm_mean) * rf_m
            ref_tpk = float(closes[tpk])
            gap_tpk = float(side) * (
                float(np.mean(closes[tpk - f + 1 : tpk + 1] - ref_tpk))
                - float(np.mean(closes[tpk - m + 1 : tpk + 1] - ref_tpk))
            )
            o_eq = gap_tpk / max(lag_diff * vm_mean, 1e-12)
            std_af = float(np.std(np.diff(vf_raw)))
            if std_af <= 1e-15:
                best_fail = "flat_af"
                continue
            kappa = (float(np.std(np.diff(vm_raw))) / std_af) / rf_m
            vf_drop = (v_max_raw - float(np.min(vf_raw[s1_len:]))) * rf_m
            vm_drop = float(np.max(vm_raw[s1_len:]) - np.min(vm_raw[s1_len:]))
            role_drop = vm_drop / max(vf_drop, 1e-12)

            if role_drop > scfg["max_role_drop_ratio"]:
                best_fail = f"rel_damp:role_lock({role_drop:.3f})"
                continue
            if rel_s1 < scfg["min_rel_s1"] or rel_max < scfg["min_rel_max"] or o_eq < scfg["min_o_eq"]:
                best_fail = f"rel:weak_overshoot(rel={rel_s1:.2f},o_eq={o_eq:.2f})"
                continue
            if kappa > scfg["max_kappa"]:
                best_fail = f"rel_damp:high_kappa({kappa:.3f})"
                continue

            p_fm = {
                "passed": True,
                "reason": "ok",
                "pair": f"MA{f}-MA{m}",
                "t0": t0,
                "t_pk": tpk,
                "j": j,
                "s1_len": s1_len,
                "s2_len": s2_len,
                "tot_len": tot_len,
                "pk_g": round(pk_g, 3),
                "pk_g_scaled": round(pk_g_scaled, 3),
                "min_g_s2": round(min_g_s2, 3),
                "g_now": round(g_now, 3),
                "retrace_ratio": round(retrace, 3),
            }
            rf = {
                "passed": True,
                "reason": "ok",
                "p": f,
                "v_max_atr": round(v_max, 3),
                "v_min_atr": round(v_min, 3),
                "v_now_atr": round(vf_now, 3),
                "vel_ratio": round(vel_ratio, 3),
                "crown_depth": round(crown_depth, 3),
                "eta_vf": round(eta_vf, 3),
            }
            rc = {
                "passed": True,
                "reason": "ok",
                "rel_s1_mean": round(rel_s1, 3),
                "rel_vmax": round(rel_max, 3),
                "o_eq": round(o_eq, 3),
                "kappa_ratio": round(kappa, 3),
                "role_drop_ratio": round(role_drop, 3),
            }
            rb = eval_four_beat_dynamic_relay_v2(
                ctx, t0, tpk, j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=rf, h=h
            )
            if not rb.get("passed", False):
                best_fail = rb.get("reason", "4beat_failed")
                continue
            rm = {
                "passed": True,
                "reason": "ok",
                "p": m,
                "v_now": round(vm_now, 3),
                "v_mean_recent": round(float(np.mean(vm_rec)), 3),
            }
            return {
                "passed": True,
                "reason": "ok",
                "p_fm": p_fm,
                "rm": rm,
                "rf": rf,
                "rc": rc,
                "rb": rb,
            }

    return {"passed": False, "reason": best_fail}


def _wrap_small_scale_tier(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    """Run Run 180 window search + Run 184 upgraded 4-beat dynamic relay check for f <= 20."""
    res_w = fbr._check_windowed_4beat_tier(ctx, j, side, f=f, m=m, tier=tier)
    if not res_w.get("passed", False):
        # If failed inside rb and we are gold6, check whether v2 rule applies too (stricter only)
        return res_w
    p_fm = res_w["p_fm"]
    rb_v2 = eval_four_beat_dynamic_relay_v2(
        ctx, p_fm["t0"], p_fm["t_pk"], j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=res_w["rf"], h=1
    )
    if not rb_v2.get("passed", False):
        return {**res_w, "passed": False, "reason": rb_v2["reason"], "rb": rb_v2}
    return {**res_w, "rb": rb_v2}


def evaluate_multi_scale_fm_ms_relay(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35
) -> Dict[str, Any]:
    """Unified multi-scale 3-MA (f, m, s) evaluator bundling 4-beat (f, m) relay and (m, s) carrier."""
    if f <= 20:
        rm_single = pmf.eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
        rf_single = ssr.eval_single_ma_smooth_scurve(ctx, j, side, p=f, tier="all12")
        b1 = bool(rm_single.get("passed", False))
        b2 = bool(b1 and rf_single.get("passed", False))
        all12_res = _wrap_small_scale_tier(ctx, j, side, f=f, m=m, tier="all12") if b2 else {"passed": False, "reason": rm_single.get("reason") if not b1 else rf_single.get("reason")}
        gold6_res = _wrap_small_scale_tier(ctx, j, side, f=f, m=m, tier="gold6") if all12_res.get("passed", False) else {"passed": False, "reason": all12_res.get("reason")}
    else:
        all12_res = _eval_large_scale_fm_tier(ctx, j, side, f=f, m=m, tier="all12")
        b1 = all12_res.get("passed", False) or ("not_steady_advancing" not in str(all12_res.get("reason", "")) and "short_seg" not in str(all12_res.get("reason", "")))
        b2 = bool(all12_res.get("passed", False))
        gold6_res = _eval_large_scale_fm_tier(ctx, j, side, f=f, m=m, tier="gold6") if all12_res.get("passed", False) else {"passed": False, "reason": all12_res.get("reason")}
        rm_single = all12_res.get("rm", {"passed": b1, "reason": all12_res.get("reason")})
        rf_single = all12_res.get("rf", {"passed": b2, "reason": all12_res.get("reason")})

    b3 = bool(all12_res.get("passed", False))
    b4 = bool(gold6_res.get("passed", False))

    carrier_all12: Dict[str, Any] = {"passed": False, "reason": all12_res.get("reason", "b3_failed")}
    carrier_gold6: Dict[str, Any] = {"passed": False, "reason": gold6_res.get("reason", "b4_failed")}

    if b3:
        p_fm_a = all12_res["p_fm"]
        carrier_all12 = eval_mid_slow_dynamic_carrier(
            ctx, p_fm_a["t0"], p_fm_a["t_pk"], j, side, m=m, s=s, tier="all12"
        )
    if b4:
        p_fm_g = gold6_res["p_fm"]
        carrier_gold6 = eval_mid_slow_dynamic_carrier(
            ctx, p_fm_g["t0"], p_fm_g["t_pk"], j, side, m=m, s=s, tier="gold6"
        )

    b5 = bool(b3 and carrier_all12.get("passed", False))
    b6 = bool(b4 and carrier_gold6.get("passed", False))

    if b6:
        failed_at = "PASS_B6_GOLD6_FMS"
    elif b5:
        failed_at = "PASS_B5_ALL12_FMS"
    elif b4:
        failed_at = f"CARRIER_G6:{carrier_gold6.get('reason')}"
    elif b3:
        failed_at = f"CARRIER_A12:{carrier_all12.get('reason')}"
    elif b2:
        failed_at = f"B3_A12:{all12_res.get('reason')}"
    elif b1:
        failed_at = f"B2_SC:{rf_single.get('reason')}"
    else:
        failed_at = f"B1_STEADY:{rm_single.get('reason')}"

    return {
        "b1_steady_m": b1,
        "b2_smooth_scurve_f": b2,
        "b3_all12_fm_4beat": b3,
        "b4_gold6_fm_4beat": b4,
        "b5_all12_fms_carrier": b5,
        "b6_gold6_fms_carrier": b6,
        "scale_fms": (f, m, s),
        "rm_single": rm_single,
        "rf_single": rf_single,
        "all12_res": all12_res,
        "gold6_res": gold6_res,
        "carrier_all12": carrier_all12,
        "carrier_gold6": carrier_gold6,
        "failed_at": failed_at,
    }


def scan_series_multi_scale_relay(
    ctx: Dict[str, Any],
    f: int = 10,
    m: int = 20,
    s: int = 35,
    min_j: int = 0,
    dedup_waves: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """Scan both long and short sides causally across a series and deduplicate by onset t0."""
    n = int(ctx["n"])
    hits: Dict[str, List[Dict[str, Any]]] = {
        "b3_all12_fm_4beat": [],
        "b4_gold6_fm_4beat": [],
        "b5_all12_fms_carrier": [],
        "b6_gold6_fms_carrier": [],
    }
    seen_t0: Dict[str, Dict[int, set]] = {
        k: {1: set(), -1: set()} for k in hits
    }
    start_j = max(min_j, int(s) + 12)
    for j in range(start_j, n):
        for side in (1, -1):
            ev = evaluate_multi_scale_fm_ms_relay(ctx, j, side, f=f, m=m, s=s)
            for key in ("b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier"):
                if not ev[key]:
                    continue
                is_g6 = key in ("b4_gold6_fm_4beat", "b6_gold6_fms_carrier")
                sub = ev["gold6_res"] if is_g6 else ev["all12_res"]
                p_fm = sub["p_fm"]
                t0 = int(p_fm["t0"])
                if dedup_waves and t0 in seen_t0[key][side]:
                    continue
                seen_t0[key][side].add(t0)
                carrier = ev["carrier_gold6"] if is_g6 else ev["carrier_all12"]
                hits[key].append({
                    "j": j,
                    "side": side,
                    "t0": t0,
                    "tpk": int(p_fm["t_pk"]),
                    "rb": sub["rb"],
                    "rc": sub["rc"],
                    "rf": sub["rf"],
                    "p_fm": p_fm,
                    "carrier": carrier,
                })
    return hits
