from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_RUNS_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore"))
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_180_smooth_scurve_relvel_damping_ag_explore"))
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_182_ma1020_4beat_dynamic_relay_ag_explore"))
sys.path.insert(0, str(_RUNS_ROOT / "2026-11-22_184_multi_scale_fm_ms_dynamic_relay_ag_explore"))

import pure_ma1020_foundation as pmf
import smooth_scurve_relvel_lego as ssr
import four_beat_ma_relay_lego as fbr
import multi_scale_fm_ms_relay_lego as msr

_TIER_CFG = msr._TIER_CFG
_SMOOTH_CFG = msr._SMOOTH_CFG
_BEAT_CFG = msr._BEAT_CFG
_CARRIER_CFG = msr._CARRIER_CFG

_QUALITY_CFG: Dict[str, Any] = {
    "premature_min_retr": 0.30,
    "premature_min_vf_atr": 0.05,
    "f20_max_vr_all12": -0.015,
    "gold6_max_vr": -0.035,
    "gold6_f5_min_s1": 4,
    "gold6_f5_min_s2": 3,
    "gold6_f5_min_tot": 7,
    "gold6_f5_min_pkg": 0.88,
    "gold6_vm_vpit_peak": 0.15,
    "gold6_vm_vpit_floor_ratio": 0.42,
    "gold6_s1_arch_min_len": 7,
    "gold6_s1_arch_min_ratio": 0.95,
    "mono_climb_max_bars_unit": 3,
    "mono_climb_max_vf_ratio": 0.35,
}


def compute_multi_scale_context(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    tf_sec: int = 3600,
    periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Causal drift-free MA context supporting multi-scale (f, m, s) triads."""
    return msr.compute_multi_scale_context(
        opens, highs, lows, closes, times, tf_sec=tf_sec, periods=periods
    )


def _is_monotonic_post_trough_climb(
    vf_slice_from_vmin: np.ndarray, v_max: float, f: int
) -> bool:
    """True when fast MA is executing a crisp monotonic recovery climb right out of its Stage-2 trough."""
    max_bars = max(3, int(round(_QUALITY_CFG["mono_climb_max_bars_unit"] * max(1.0, float(f) / 10.0))))
    pre_bars = len(vf_slice_from_vmin) - 2
    if pre_bars < 1 or pre_bars > max_bars:
        return False
    if float(vf_slice_from_vmin[-1]) <= float(vf_slice_from_vmin[-2]):
        return False
    if float(np.max(vf_slice_from_vmin[:-1])) > _QUALITY_CFG["mono_climb_max_vf_ratio"] * v_max:
        return False
    diffs = np.diff(vf_slice_from_vmin)
    return bool(np.all(diffs >= -0.015 * v_max))


def _eval_small_scale_pair_allow_climb(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    """Run Run 179 pair check, allowing gap re-expansion strictly during a monotonic post-trough fast-MA climb."""
    p_fm = pmf.eval_pair_fast_mid_pure(ctx, j, side, f=f, m=m, tier=tier)
    if p_fm.get("passed", False):
        return p_fm
    if p_fm.get("reason") != "non_unimodal_gap":
        return p_fm

    # Re-evaluate candidate window cleanly when the only rejection was gap expansion during recovery climb
    cfg = _TIER_CFG[tier]
    smas, atr, seg_lens, closes = ctx["smas"], ctx["atr"], ctx["seg_lens"], ctx["closes"]
    if f not in smas or m not in smas:
        return p_fm
    ma_f, ma_m = smas[f], smas[m]
    scale_f, scale_m = f / 10.0, m / 20.0
    max_search_win = max(6, int(round(22 * scale_m)))
    w_start = max(m + 1, j - max_search_win)
    if j < m + f + 2 or int(seg_lens[j]) < m + 3:
        return p_fm

    g_win = [pmf._gap_at(ma_f, ma_m, atr, side, k) for k in range(w_start, j + 1)]
    rel_pk = int(np.argmax(g_win[:-1]))
    t_pk = w_start + rel_pk
    pk_g = g_win[rel_pk]
    t0 = t_pk
    max_back = max(2, j - (m + 4))
    while t0 > max_back and pmf._gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        t0 -= 1
    if pmf._gap_at(ma_f, ma_m, atr, side, t0 - 1) > 0.0:
        cands = [k for k in range(max_back, t_pk - 2) if pmf._gap_at(ma_f, ma_m, atr, side, k) <= 0.12]
        if not cands:
            return p_fm
        t0 = cands[-1]

    s1_len, s2_len, tot_len = t_pk - t0, j - t_pk, j - t0
    min_s1 = max(2, int(round(cfg["min_s1_unit"] * scale_f)))
    max_s1 = max(min_s1 + 1, int(round(cfg["max_s1_unit"] * scale_f)))
    min_s2 = max(2, int(round(cfg["min_s2_unit"] * scale_f)))
    max_s2 = max(min_s2 + 1, int(round(cfg["max_s2_unit"] * scale_f)))
    min_tot = max(5, int(round(cfg["min_tot_unit"] * scale_m)))
    max_tot = max(min_tot + 1, int(round(cfg["max_tot_unit"] * scale_m)))
    if not (min_s1 <= s1_len <= max_s1 and min_s2 <= s2_len <= max_s2 and min_tot <= tot_len <= max_tot):
        return p_fm

    min_pk = 0.85 if f <= 5 else 0.98
    if not (min_pk <= pk_g <= cfg["max_pk_g"]):
        return p_fm

    g_s1 = [pmf._gap_at(ma_f, ma_m, atr, side, k) for k in range(t0, t_pk + 1)]
    g_s2 = [pmf._gap_at(ma_f, ma_m, atr, side, k) for k in range(t_pk, j + 1)]
    min_dg_s1 = float(np.min(np.diff(g_s1))) if len(g_s1) > 1 else 0.0
    if min_dg_s1 < cfg["min_dg_s1"]:
        return p_fm
    min_g_s2 = min(g_s2)
    g_now = g_s2[-1]
    retr = (pk_g - min_g_s2) / max(pk_g, 1e-6)
    if min_g_s2 < cfg["min_g_s2"] or retr < cfg["min_retrace"] or g_now > cfg["max_g_now_ratio"] * pk_g or retr < _QUALITY_CFG["premature_min_retr"]:
        return p_fm

    # Check Stage-2 fast MA monotonic recovery climb
    vf_s1 = np.array([ssr._exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vf_s2 = np.array([ssr._exact_ma_diff(closes, f, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return p_fm
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0:
        return p_fm
    idx_vmin = int(np.argmin(vf_s2))
    # Any non-monotone bump strictly BEFORE t_vmin is still forbidden
    if idx_vmin > 0 and len(g_s2) > 2:
        dg_s2 = np.diff(g_s2)
        if np.max(dg_s2[:idx_vmin]) > cfg["max_dg_s2_pre"]:
            return p_fm
    if not _is_monotonic_post_trough_climb(vf_s2[idx_vmin:], v_max, f):
        return p_fm

    return {
        "passed": True,
        "reason": "ok",
        "pair": f"MA{f}-MA{m}",
        "t0": int(t0),
        "t_pk": int(t_pk),
        "j": int(j),
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "tot_len": int(tot_len),
        "pk_g": round(pk_g, 3),
        "min_g_s2": round(min_g_s2, 3),
        "g_now": round(g_now, 3),
        "retrace_ratio": round(retr, 3),
        "min_dg_s1": round(min_dg_s1, 3),
        "max_dg_s2_pre": round(float(np.max(np.diff(g_s2)[:-1])) if len(g_s2) > 2 else 0.0, 3),
        "strict_monotonic_s1": bool(min_dg_s1 >= -0.002),
        "climb_recovered": True,
    }


def _eval_smooth_scurve_allow_climb(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    p: int,
    window_t0: Optional[int],
    window_tpk: Optional[int],
    tier: str,
    retr_hint: float = 1.0,
) -> Dict[str, Any]:
    """Run Run 180 smooth S-curve check, upgrading monotonic post-trough recovery climbs cleanly."""
    rf = ssr.eval_single_ma_smooth_scurve(
        ctx, j, side, p=p, window_t0=window_t0, window_tpk=window_tpk, tier=tier
    )
    if rf.get("passed", False):
        return rf

    reason = str(rf.get("reason", ""))
    is_rally_fail = ("f_valley_too_old" in reason) or ("s2_early_bottom_rally" in reason)
    if not is_rally_fail:
        return rf

    cfg = _SMOOTH_CFG[tier]
    closes, atr, seg_lens = ctx["closes"], ctx["atr"], ctx["seg_lens"]
    atr_j = max(float(atr[j]), 1e-9)

    if window_t0 is None or window_tpk is None:
        max_lb = max(7, int(round(18 * (p / 10.0))))
        if j < p + max_lb + 2 or int(seg_lens[j]) < p + max_lb + 2:
            return rf
        w_start = max(p + 1, j - max_lb)
        vf_raw_win = np.array([ssr._exact_ma_diff(closes, p, side, k) for k in range(w_start, j + 1)], dtype=np.float64)
        if len(vf_raw_win) <= 4:
            return rf
        idx_vmax = int(np.argmax(vf_raw_win[:-2]))
        v_max = float(vf_raw_win[idx_vmax])
        if v_max / atr_j < 0.20:
            return rf
        after_slice = vf_raw_win[idx_vmax + 1 : -1]
        if len(after_slice) == 0:
            return rf
        min_after = float(np.min(after_slice))
        last_min_rel = max(idx for idx, val in enumerate(after_slice) if abs(val - min_after) <= 1e-12)
        idx_vmin = idx_vmax + 1 + last_min_rel
        v_min = float(vf_raw_win[idx_vmin])
        vel_ratio = v_min / v_max
        if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
            return rf
        if not _is_monotonic_post_trough_climb(vf_raw_win[idx_vmin:], v_max, p):
            return rf
        v_now = float(vf_raw_win[-1])
        if (v_now * (p / 10.0) / atr_j) < _QUALITY_CFG["premature_min_vf_atr"]:
            return rf
        if tier == "gold6" and v_now <= 0.02 * v_max:
            return rf
        vf_s1_approx = vf_raw_win[: min(len(vf_raw_win) - 2, max(idx_vmax + 2, idx_vmin - 1))]
        s1_mid_dent, s1_body_dent, _ = ssr._compute_s1_dent_depths(vf_s1_approx, v_max)
        eta_vf = ssr._compute_eta_vf(vf_raw_win, v_max, v_min)
        return {
            "passed": True,
            "reason": "ok",
            "p": p,
            "t_vmax": int(w_start + idx_vmax),
            "t_vmin": int(w_start + idx_vmin),
            "vel_ratio": round(vel_ratio, 3),
            "v_max_atr": round(v_max / atr_j, 3),
            "s1_mid_dent": round(s1_mid_dent, 3),
            "s1_body_dent": round(s1_body_dent, 3),
            "eta_vf": round(eta_vf, 3),
        }

    # Windowed mode
    t0, tpk = int(window_t0), int(window_tpk)
    vf_w = np.array([ssr._exact_ma_diff(closes, p, side, k) for k in range(t0 + 1, j + 1)], dtype=np.float64)
    s1_bars = tpk - t0
    vf_s1, vf_s2 = vf_w[:s1_bars], vf_w[s1_bars:]
    if len(vf_s1) < 2 or len(vf_s2) < 2:
        return rf
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0 or v_max / atr_j < 0.20:
        return rf
    crown_ratio = float(vf_s1[-1]) / v_max
    tail_accel_s1 = float(vf_s1[-1] - vf_s1[-2]) / v_max
    if crown_ratio > cfg["max_crown"]:
        return rf
    s1_mid_dent, s1_body_dent, s1_late_dent = ssr._compute_s1_dent_depths(vf_s1, v_max)
    if tail_accel_s1 > 0.0:
        if float(vf_s2[0]) <= 0.0:
            return rf
        max_tail = (0.03 if s1_mid_dent <= 0.05 else 0.0) if tier == "gold6" else (0.085 if s1_mid_dent <= 0.13 else 0.0)
        if tail_accel_s1 > max_tail:
            return rf
    if crown_ratio > 0.65 and s1_late_dent > 0.20:
        return rf
    v_min_s2 = float(np.min(vf_s2))
    idx_vmin_s2 = int(np.argmin(vf_s2))
    vel_ratio = v_min_s2 / v_max
    if not (cfg["min_vr"] <= vel_ratio <= cfg["max_vr"]):
        return rf
    if retr_hint < _QUALITY_CFG["premature_min_retr"]:
        return rf
    if not _is_monotonic_post_trough_climb(vf_s2[idx_vmin_s2:], v_max, p):
        return rf
    v_now = float(vf_s2[-1])
    if (v_now * (p / 10.0) / atr_j) < _QUALITY_CFG["premature_min_vf_atr"]:
        return rf
    if tier == "gold6" and v_now <= 0.02 * v_max:
        return rf

    neg_s2 = int(np.sum(vf_s2 <= 0.0))
    if neg_s2 >= 6 and crown_ratio > 0.45:
        return rf
    eta_vf = ssr._compute_eta_vf(vf_w, v_max, v_min_s2)
    return {
        "passed": True,
        "reason": "ok",
        "p": p,
        "t_vmax": int(t0 + 1 + int(np.argmax(vf_s1))),
        "t_vmin": int(tpk + 1 + idx_vmin_s2),
        "v_max_atr": round(v_max / atr_j, 3),
        "v_min_atr": round(v_min_s2 / atr_j, 3),
        "v_now_atr": round(v_now / atr_j, 3),
        "crown_ratio": round(crown_ratio, 3),
        "tail_accel_s1": round(tail_accel_s1, 3),
        "handoff_drop": round(float(vf_s1[-1] - vf_s2[0]) / v_max, 3),
        "s1_mid_dent": round(s1_mid_dent, 3),
        "s1_body_dent": round(s1_body_dent, 3),
        "s1_late_dent": round(s1_late_dent, 3),
        "vel_ratio": round(vel_ratio, 3),
        "neg_s2": int(neg_s2),
        "eta_vf": round(eta_vf, 3),
    }


def eval_turn_and_quality_gates(
    ctx: Dict[str, Any],
    p_fm: Dict[str, Any],
    rf: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    tier: str,
) -> Dict[str, Any]:
    """Stage-2 turn confirmation and strict gold6 visual geometry gates across all scales."""
    closes, atr = ctx["closes"], ctx["atr"]
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])
    h = max(1, int(round(float(f) / 10.0))) if f >= 20 else 1
    scale_f, scale_m = float(f) / 10.0, float(m) / 20.0
    atr_j = max(float(atr[j]), 1e-9)

    vf_now = msr._exact_ma_diff_h(closes, f, side, j, h) * scale_f / atr_j
    retr = float(p_fm["retrace_ratio"])
    vr = float(rf["vel_ratio"])

    if retr < _QUALITY_CFG["premature_min_retr"] and vf_now < _QUALITY_CFG["premature_min_vf_atr"]:
        return {"passed": False, "reason": f"premature_shallow_turn(retr={retr:.2f},vf={vf_now:.3f})"}

    if f >= 20 and (float(m) / float(f)) >= 1.65 and vr > _QUALITY_CFG["f20_max_vr_all12"]:
        return {"passed": False, "reason": f"f20_no_negative_dip(vr={vr:.3f})"}

    if tier == "gold6":
        if f == 5 and (
            int(p_fm["s1_len"]) < _QUALITY_CFG["gold6_f5_min_s1"]
            or int(p_fm["s2_len"]) < _QUALITY_CFG["gold6_f5_min_s2"]
            or int(p_fm["tot_len"]) < _QUALITY_CFG["gold6_f5_min_tot"]
            or float(p_fm["pk_g"]) < _QUALITY_CFG["gold6_f5_min_pkg"]
        ):
            return {"passed": False, "reason": f"f5_too_short_blip({p_fm['s1_len']},{p_fm['s2_len']},pk={p_fm['pk_g']})"}

        if vr > _QUALITY_CFG["gold6_max_vr"]:
            return {"passed": False, "reason": f"gold6_vr_too_shallow({vr:.3f})"}

        vf_s1 = np.array(
            [msr._exact_ma_diff_h(closes, f, side, k, h) * scale_f / max(float(atr[k]), 1e-9) for k in range(t0 + 1, tpk + 1)],
            dtype=np.float64,
        )
        if len(vf_s1) >= _QUALITY_CFG["gold6_s1_arch_min_len"]:
            if int(np.argmax(vf_s1)) < 1 or float(np.max(vf_s1[1:])) < _QUALITY_CFG["gold6_s1_arch_min_ratio"] * float(vf_s1[0]):
                return {"passed": False, "reason": "s1_no_rising_arch"}

        vm_s1 = np.array(
            [msr._exact_ma_diff_h(closes, m, side, k, h) * scale_m / max(float(atr[k]), 1e-9) for k in range(t0 + 1, tpk + 1)],
            dtype=np.float64,
        )
        vm_s2 = np.array(
            [msr._exact_ma_diff_h(closes, m, side, k, h) * scale_m / max(float(atr[k]), 1e-9) for k in range(tpk + 1, j + 1)],
            dtype=np.float64,
        )
        vm_all = np.concatenate([vm_s1, vm_s2])
        for k in range(len(vm_s1), len(vm_all) - 1):
            prev_pk = float(np.max(vm_all[:k]))
            if prev_pk >= _QUALITY_CFG["gold6_vm_vpit_peak"] and float(vm_all[k]) < _QUALITY_CFG["gold6_vm_vpit_floor_ratio"] * prev_pk:
                return {"passed": False, "reason": f"gold6_vm_s2_v_pit({vm_all[k]:.3f}<0.42*{prev_pk:.3f})"}

    return {"passed": True, "reason": "ok"}


def _wrap_small_scale_tier_v2(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    """Run Run 182 small-scale pipeline with monotonic post-trough climb support and quality gates."""
    p_fm = _eval_small_scale_pair_allow_climb(ctx, j, side, f=f, m=m, tier=tier)
    if not p_fm.get("passed", False):
        return {"passed": False, "reason": p_fm["reason"], "p_fm": p_fm}
    t0, tpk = int(p_fm["t0"]), int(p_fm["t_pk"])

    rm_w = pmf.eval_single_ma_steady_pure(ctx, j, side, p=m, window_t0=t0, window_tpk=tpk, tier=tier)
    if not rm_w.get("passed", False):
        return {"passed": False, "reason": f"steady_m:{rm_w['reason']}", "p_fm": p_fm, "rm": rm_w}

    rf_w = _eval_smooth_scurve_allow_climb(
        ctx, j, side, p=f, window_t0=t0, window_tpk=tpk, tier=tier, retr_hint=float(p_fm["retrace_ratio"])
    )
    if not rf_w.get("passed", False):
        return {"passed": False, "reason": f"smooth_f:{rf_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w}

    rc_w = ssr.eval_relvel_overshoot_damping(ctx, t0, tpk, j, side, f=f, m=m, tier=tier)
    if not rc_w.get("passed", False):
        return {"passed": False, "reason": f"rel_damp:{rc_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w}

    rb_w = msr.eval_four_beat_dynamic_relay_v2(
        ctx, t0, tpk, j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=rf_w, h=1
    )
    if not rb_w.get("passed", False):
        return {"passed": False, "reason": f"4beat:{rb_w['reason']}", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w, "rb": rb_w}

    rq = eval_turn_and_quality_gates(ctx, p_fm, rf_w, j, side, f=f, m=m, tier=tier)
    if not rq.get("passed", False):
        return {"passed": False, "reason": rq["reason"], "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w, "rb": rb_w}

    return {"passed": True, "reason": "ok", "p_fm": p_fm, "rm": rm_w, "rf": rf_w, "rc": rc_w, "rb": rb_w}


def _eval_large_scale_fm_tier_v2(
    ctx: Dict[str, Any], j: int, side: int, f: int, m: int, tier: str
) -> Dict[str, Any]:
    """Scale-normalized causal evaluator for f >= 20 with O(1) pre-gate, S-curve eta_vf on vf_w, and quality gates."""
    cfg = _TIER_CFG[tier]
    scfg = _SMOOTH_CFG[tier]
    closes, atr, seg = ctx["closes"], ctx["atr"], ctx["seg_lens"]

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
    if j < int(m) + h + 2 or (j - start_k + int(m) + h) > seg[j]:
        return {"passed": False, "reason": "short_seg"}
    atr_j = float(atr[j])
    if atr_j <= 1e-12:
        return {"passed": False, "reason": "bad_atr"}

    # Fast O(1) causal pre-gate at evaluation bar j before building [start_k..j] arrays
    vf_now_pre = msr._exact_ma_diff_h(closes, f, side, j, h) * scale_f / atr_j
    vf_now_fmt = 0.0 if abs(vf_now_pre) < 1e-9 else vf_now_pre
    if vf_now_pre < cfg["min_vf_j"]:
        return {"passed": False, "reason": f"vf_now_low({vf_now_fmt:.3f})"}
    vm_now_pre = msr._exact_ma_diff_h(closes, m, side, j, h) * scale_m / atr_j
    vm_now_fmt = 0.0 if abs(vm_now_pre) < 1e-9 else vm_now_pre
    if vm_now_pre < cfg["min_vm_j"]:
        return {"passed": False, "reason": f"not_steady_advancing({vm_now_fmt:.3f})"}
    g_now_pre = msr._exact_gap_atr(closes, f, m, side, j, atr_j)
    if not math.isfinite(g_now_pre) or g_now_pre <= 0.0:
        return {"passed": False, "reason": "f_not_ahead"}
    vf_prev_pre = msr._exact_ma_diff_h(closes, f, side, j - 1, h) * scale_f / atr_j
    d1_atr = (msr._exact_ma_diff_h(closes, f, side, j, 1) - msr._exact_ma_diff_h(closes, f, side, j - 1, 1)) / atr_j
    turned_1bar = d1_atr > 1e-9
    if (vf_now_pre - vf_prev_pre) <= 1e-9 and not (f >= 35 and turned_1bar):
        return {"passed": False, "reason": "not_turning_at_j"}

    lb_m = max(6, int(round(8.0 * scale_t_lo)))
    if j - lb_m < int(m) + h:
        return {"passed": False, "reason": "short_seg"}
    vm_rec = np.array(
        [
            msr._exact_ma_diff_h(closes, m, side, k, h) * scale_m / float(atr[k])
            if atr[k] > 1e-12
            else 0.0
            for k in range(j - lb_m + 1, j + 1)
        ],
        dtype=np.float64,
    )
    vm_now = float(vm_rec[-1])
    vm_now_out = 0.0 if abs(vm_now) < 1e-9 else vm_now
    if vm_now < cfg["min_vm_j"] or float(np.mean(vm_rec[-4:])) < 0.075 or float(np.min(vm_rec[-4:])) < -0.005:
        return {"passed": False, "reason": f"not_steady_advancing({vm_now_out:.3f})"}

    g_map: Dict[int, float] = {}
    for k in range(start_k, j + 1):
        if atr[k] <= 1e-12:
            return {"passed": False, "reason": "bad_atr"}
        g_map[k] = msr._exact_gap_atr(closes, f, m, side, k, atr[k])
    g_now = g_map[j]

    ratio_comp = max(0.0, 1.65 - float(m) / float(f))
    max_vr_eff = scfg["max_vr"] + 1.0 * ratio_comp
    rf_m = max(1.0, 2.0 * float(f) / float(m))
    lag_diff = 0.5 * float(m - f)

    vf_arr = {k: (msr._exact_ma_diff_h(closes, f, side, k, h) * scale_f / atr_j) for k in range(start_k, j + 1)}
    vf_raw_arr = {k: msr._exact_ma_diff_h(closes, f, side, k, h) for k in range(start_k, j + 1)}
    vm_raw_arr = {k: msr._exact_ma_diff_h(closes, m, side, k, h) for k in range(start_k, j + 1)}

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
                k
                for k in range(max(tpk_lo, tpk_arg - h), min(tpk_hi, tpk_arg + h) + 1)
                if g_map[k] >= 0.94 * g_map[tpk_arg]
            ],
            key=lambda k: (0 if k <= tpk_arg else 1, k),
        )
        for tpk in tpk_cands:
            s1_len, s2_len, tot_len = tpk - t0, j - tpk, j - t0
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

            vf_s1 = np.array([vf_arr[k] for k in range(t0 + 1, tpk + 1)], dtype=np.float64)
            vf_s2 = np.array([vf_arr[k] for k in range(tpk + 1, j + 1)], dtype=np.float64)
            vf_w = np.concatenate([vf_s1, vf_s2])
            if len(vf_s1) < 2 or len(vf_s2) < 2:
                continue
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
            eta_vf = ssr._compute_eta_vf(vf_w, v_max, v_min)
            vf_now = float(vf_s2[-1])
            if vf_now < cfg["min_vf_j"]:
                best_fail = f"vf_now_low({vf_now:.3f})"
                continue

            vf_raw = np.array([vf_raw_arr[k] for k in range(t0 + 1, j + 1)], dtype=np.float64)
            vm_raw = np.array([vm_raw_arr[k] for k in range(t0 + 1, j + 1)], dtype=np.float64)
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
            rb = msr.eval_four_beat_dynamic_relay_v2(
                ctx, t0, tpk, j, side, f=f, m=m, tier=tier, p_fm=p_fm, rf=rf, h=h
            )
            if not rb.get("passed", False):
                best_fail = rb.get("reason", "4beat_failed")
                continue

            rq = eval_turn_and_quality_gates(ctx, p_fm, rf, j, side, f=f, m=m, tier=tier)
            if not rq.get("passed", False):
                best_fail = rq["reason"]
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


def evaluate_stunning_fms_turn_confirm(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35
) -> Dict[str, Any]:
    """Run 185 unified multi-scale 3-MA evaluator with Stage-2 turn confirmation and Gold6 quality gates."""
    if f <= 10:
        rm_single = pmf.eval_single_ma_steady_pure(ctx, j, side, p=m, tier="all12")
        rf_single = _eval_smooth_scurve_allow_climb(ctx, j, side, p=f, window_t0=None, window_tpk=None, tier="all12")
        b1 = bool(rm_single.get("passed", False))
        b2 = bool(b1 and rf_single.get("passed", False))
        all12_res = _wrap_small_scale_tier_v2(ctx, j, side, f=f, m=m, tier="all12") if b2 else {
            "passed": False,
            "reason": rm_single.get("reason") if not b1 else rf_single.get("reason"),
        }
        gold6_res = _wrap_small_scale_tier_v2(ctx, j, side, f=f, m=m, tier="gold6") if all12_res.get("passed", False) else {
            "passed": False,
            "reason": all12_res.get("reason"),
        }
    else:
        all12_res = _eval_large_scale_fm_tier_v2(ctx, j, side, f=f, m=m, tier="all12")
        reason_a = str(all12_res.get("reason", ""))
        b1 = all12_res.get("passed", False) or ("not_steady_advancing" not in reason_a and "short_seg" not in reason_a and "bad_atr" not in reason_a)
        b2 = bool(all12_res.get("passed", False))
        gold6_res = _eval_large_scale_fm_tier_v2(ctx, j, side, f=f, m=m, tier="gold6") if all12_res.get("passed", False) else {
            "passed": False,
            "reason": all12_res.get("reason"),
        }
        rm_single = all12_res.get("rm", {"passed": b1, "reason": reason_a})
        rf_single = all12_res.get("rf", {"passed": b2, "reason": reason_a})

    b3 = bool(all12_res.get("passed", False))
    b4 = bool(gold6_res.get("passed", False))

    carrier_all12: Dict[str, Any] = {"passed": False, "reason": all12_res.get("reason", "b3_failed")}
    carrier_gold6: Dict[str, Any] = {"passed": False, "reason": gold6_res.get("reason", "b4_failed")}

    if b3:
        p_fm_a = all12_res["p_fm"]
        carrier_all12 = msr.eval_mid_slow_dynamic_carrier(
            ctx, p_fm_a["t0"], p_fm_a["t_pk"], j, side, m=m, s=s, tier="all12"
        )
    if b4:
        p_fm_g = gold6_res["p_fm"]
        carrier_gold6 = msr.eval_mid_slow_dynamic_carrier(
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


def scan_series_stunning_relay(
    ctx: Dict[str, Any],
    f: int = 10,
    m: int = 20,
    s: int = 35,
    min_j: int = 0,
    dedup_waves: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """Scan both sides and select the clear Stage-2 turn-confirmed bar j* per (t0, side) wave."""
    n = int(ctx["n"])
    hits: Dict[str, List[Dict[str, Any]]] = {
        "b3_all12_fm_4beat": [],
        "b4_gold6_fm_4beat": [],
        "b5_all12_fms_carrier": [],
        "b6_gold6_fms_carrier": [],
    }
    best_idx_map: Dict[str, Dict[Tuple[int, int], int]] = {k: {} for k in hits}
    upgrade_win = max(3, f // 4)
    start_j = max(min_j, int(s) + 12)

    for j in range(start_j, n):
        for side in (1, -1):
            ev = evaluate_stunning_fms_turn_confirm(ctx, j, side, f=f, m=m, s=s)
            for key in ("b3_all12_fm_4beat", "b4_gold6_fm_4beat", "b5_all12_fms_carrier", "b6_gold6_fms_carrier"):
                if not ev[key]:
                    continue
                is_g6 = key in ("b4_gold6_fm_4beat", "b6_gold6_fms_carrier")
                sub = ev["gold6_res"] if is_g6 else ev["all12_res"]
                p_fm = sub["p_fm"]
                rf = sub["rf"]
                t0 = int(p_fm["t0"])
                carrier = ev["carrier_gold6"] if is_g6 else ev["carrier_all12"]
                rec = {
                    "j": j,
                    "side": side,
                    "t0": t0,
                    "tpk": int(p_fm["t_pk"]),
                    "rb": sub["rb"],
                    "rc": sub["rc"],
                    "rf": rf,
                    "p_fm": p_fm,
                    "carrier": carrier,
                }
                wkey = (t0, side)
                if dedup_waves and wkey in best_idx_map[key]:
                    prev_pos = best_idx_map[key][wkey]
                    prev_hit = hits[key][prev_pos]
                    prev_v = float(prev_hit["rf"].get("v_now_atr", 0.0))
                    curr_v = float(rf.get("v_now_atr", 0.0))
                    if (j - int(prev_hit["j"])) <= upgrade_win and curr_v > prev_v and curr_v <= 0.35:
                        hits[key][prev_pos] = rec
                    continue
                best_idx_map[key][wkey] = len(hits[key])
                hits[key].append(rec)

    return hits
