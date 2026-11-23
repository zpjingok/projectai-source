#!/usr/bin/env python3
"""
Direct Curve-Template Matching Module for Classic `MA10-20` Onset S-Curves (Run 178 · Strict D-59 Zero-P&L).

Compares candidate `[t0, j]` dual-MA normalized trajectories directly against the 10 benchmark classic
samples (`ModeA_SCurve_Bent` from Run 176):
  STR-V2-0012 / S-0584, S-0622, S-0628, S-0623, S-0476, S-0388, S-0060, S-0393, S-0654, S-0659.

Properties:
  1. Strictly causal: uses only bars `<= j`.
  2. Affine mirror-invariant: `P' = K - P, side' = -side` yields identical normalized curves & distances.
  3. Scale-invariant & time-normalized: resamples `[t0, j]` onto `N=16` uniform phase grid `[0, 1]`,
     normalizing price displacement by `H = max(y_f)` and velocities by their trajectory peak magnitude.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

R176_DIR = Path(__file__).resolve().parent.parent / "2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore"
if str(R176_DIR) not in sys.path:
    sys.path.insert(0, str(R176_DIR))

import lego_ma_blocks as lmb  # noqa: E402

DIST_WEIGHTS: Tuple[Tuple[str, str, float], ...] = (
    ("y_f_n", "d_yf", 1.0),
    ("y_m_n", "d_ym", 1.0),
    ("g_n", "d_g", 1.5),
    ("v_f_n", "d_vf", 0.5),
    ("v_m_n", "d_vm", 0.8),
)


def extract_dual_ma_curve(
    ctx: Dict[str, Any],
    t0: int,
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    n_pts: int = 16,
) -> Optional[Dict[str, Any]]:
    """
    Extract normalized dual-MA (`f`, `m`) trajectory on `[t0, j]`.
    Uses only causal values up to `j` anchored at `MA_m[t0]` and scaled by `ATR14[t0]`.
    """
    t0 = int(t0)
    j = int(j)
    if j <= t0 + 1 or t0 < 0 or j >= ctx["n"]:
        return None

    ma_f = ctx["smas"][int(f)]
    ma_m = ctx["smas"][int(m)]
    atr = ctx["atr"]
    closes = ctx.get("closes")
    idx = np.arange(t0, j + 1)
    if not (np.all(np.isfinite(ma_f[idx])) and np.all(np.isfinite(ma_m[idx])) and np.isfinite(atr[t0])):
        return None

    scale = max(float(atr[t0]), 1e-9)
    s = float(side)
    # Use p0-shifted exact window mean when closes is available to eliminate IEEE-754 cumsum cancellation under P' = K - P mirror
    if closes is not None and t0 - int(m) + 1 >= 0:
        p0 = float(closes[t0])
        base = float(np.mean(closes[t0 - int(m) + 1 : t0 + 1] - p0))
        yf_rel = np.array([float(np.mean(closes[k - int(f) + 1 : k + 1] - p0)) for k in idx], dtype=np.float64)
        ym_rel = np.array([float(np.mean(closes[k - int(m) + 1 : k + 1] - p0)) for k in idx], dtype=np.float64)
        y_f = s * (yf_rel - base) / scale
        y_m = s * (ym_rel - base) / scale
    else:
        base = float(ma_m[t0])
        y_f = s * (ma_f[idx] - base) / scale
        y_m = s * (ma_m[idx] - base) / scale
    g = y_f - y_m
    v_f = np.diff(y_f)
    v_m = np.diff(y_m)
    if len(v_f) < 2:
        return None

    height = max(float(np.max(y_f)), 1e-6)
    x_old = np.linspace(0.0, 1.0, len(idx))
    x_new = np.linspace(0.0, 1.0, int(n_pts))
    xv_old = np.linspace(0.0, 1.0, len(v_f))

    vf_scale = max(float(np.max(np.abs(v_f))), 1e-6)
    vm_scale = max(float(np.max(np.abs(v_m))), 1e-6)

    y_f_n = np.interp(x_new, x_old, y_f / height)
    y_m_n = np.interp(x_new, x_old, y_m / height)
    g_n = np.interp(x_new, x_old, g / height)
    v_f_n = np.interp(x_new, xv_old, v_f / vf_scale)
    v_m_n = np.interp(x_new, xv_old, v_m / vm_scale)

    pk_idx = int(np.argmax(g))
    pk_g = float(g[pk_idx])
    seg_len = int(j - t0)
    aspect = pk_g / max(seg_len, 1)

    v_m_max = float(np.max(v_m))
    v_m_pk_i = int(np.argmax(v_m))
    v_m_after_pk_min = float(np.min(v_m[v_m_pk_i:]))
    v_m_dd = (v_m_max - v_m_after_pk_min) / max(v_m_max, 1e-6)

    return {
        "y_f_n": y_f_n,
        "y_m_n": y_m_n,
        "g_n": g_n,
        "v_f_n": v_f_n,
        "v_m_n": v_m_n,
        "seg_len": seg_len,
        "s1": pk_idx,
        "s2": seg_len - pk_idx,
        "pk_g": round(pk_g, 4),
        "aspect": round(aspect, 4),
        "v_m_dd": round(v_m_dd, 4),
    }


def serialize_curve(curve: Dict[str, Any]) -> Dict[str, Any]:
    """Convert normalized numpy arrays in a curve dict into JSON-serializable lists."""
    out = dict(curve)
    for k, _, _ in DIST_WEIGHTS:
        out[k] = [float(x) for x in curve[k]]
    return out


def deserialize_templates(raw_templates: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Convert JSON template dicts back to numpy arrays for fast evaluation."""
    out: Dict[str, Dict[str, Any]] = {}
    for sid, tpl in raw_templates.items():
        conv = dict(tpl)
        for k, _, _ in DIST_WEIGHTS:
            conv[k] = np.asarray(tpl[k], dtype=np.float64)
        out[sid] = conv
    return out


def load_templates_file(path: Path) -> Dict[str, Dict[str, Any]]:
    """Load frozen curve templates JSON file from disk."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = data.get("templates", data)
    return deserialize_templates(raw)


def curve_distance(c1: Dict[str, Any], c2: Dict[str, Any]) -> Tuple[float, Dict[str, float]]:
    """Compute weighted RMSE curve distance across `(y_f, y_m, g, v_f, v_m)` normalized channels."""
    total = 0.0
    comps: Dict[str, float] = {}
    for arr_key, comp_key, w in DIST_WEIGHTS:
        a = np.asarray(c1[arr_key], dtype=np.float64)
        b = np.asarray(c2[arr_key], dtype=np.float64)
        rmse = float(np.sqrt(np.mean((a - b) ** 2)))
        comps[comp_key] = round(rmse, 4)
        total += w * rmse
    return total, comps


def match_templates(curve: Dict[str, Any], templates: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Compare one normalized curve against all templates and return nearest & runner-up matches."""
    if not templates:
        raise ValueError("templates dictionary cannot be empty")
    scored: List[Tuple[float, str, Dict[str, float]]] = []
    for sid, tpl in templates.items():
        dist, comps = curve_distance(curve, tpl)
        scored.append((dist, sid, comps))
    scored.sort(key=lambda item: (item[0], item[1]))
    best_dist, best_sid, best_comps = scored[0]
    second_dist, second_sid, _ = scored[1] if len(scored) > 1 else (best_dist, best_sid, best_comps)
    return {
        "min_dist": round(best_dist, 4),
        "min_dist_raw": float(best_dist),
        "sim_pct": round(100.0 / (1.0 + best_dist), 1),
        "best_template_id": best_sid,
        "components": best_comps,
        "second_template_id": second_sid,
        "second_dist": round(second_dist, 4),
    }


def evaluate_template_match_at(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    templates: Dict[str, Dict[str, Any]],
    dist_max: float = 0.450,
    f: int = 10,
    m: int = 20,
    u: int = 5,
    s: int = 35,
    include_b234: bool = True,
    require_b23: bool = False,
) -> Dict[str, Any]:
    """
    Evaluate Block 1 (`ModeA_SCurve_Bent`) + direct 10-template curve matching at index `j`.
    Also optionally computes Block 2/3/4 metadata (`pass_b12`, `pass_b123`, `b4`).
    """
    b1 = lmb.eval_block1_fast_slow_scurve(ctx, j, side, f=f, m=m, u=u)
    if b1 is None or b1["mode"] != "ModeA_SCurve_Bent":
        return {"pass_block1_modeA": False, "pass_template": False, "pass_b123_template": False}

    curve = extract_dual_ma_curve(ctx, b1["t0"], j, side, f=f, m=m)
    if curve is None:
        return {"pass_block1_modeA": False, "pass_template": False, "pass_b123_template": False}

    match = match_templates(curve, templates)
    pass_tpl = bool(match["min_dist_raw"] <= dist_max + 1e-12)

    b2 = None
    b3 = None
    b4 = None
    pass_b12 = False
    pass_b123 = False
    if include_b234:
        b2 = lmb.eval_block2_mid_slow_onset_carrier(ctx, b1, side, m=m, s=s)
        pass_b12 = b2 is not None
        if pass_b12:
            b3 = lmb.eval_block3_ultrafast_lead_and_resonance(ctx, b1, side, u=u, f=f, m=m, s=s)
            b4 = lmb.eval_block4_macro_corridor(ctx, j, side, s=s, p50=50, p60=60)
            pass_b123 = b3 is not None

    pass_final = pass_tpl and (pass_b123 if require_b23 else True)
    return {
        "pass_block1_modeA": True,
        "pass_template": pass_tpl,
        "pass_b12": pass_b12,
        "pass_b123": pass_b123,
        "pass_b123_template": bool(pass_tpl and pass_b123),
        "pass_final": pass_final,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "b4": b4,
        "curve": curve,
        "match": match,
    }


def scan_series_template_matched(
    ctx: Dict[str, Any],
    templates: Dict[str, Dict[str, Any]],
    dist_max: float = 0.450,
    f: int = 10,
    m: int = 20,
    u: int = 5,
    s: int = 35,
    dedup_by_tpk: bool = True,
    include_b234: bool = True,
    require_b23: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Causal scan of full bar series for `MA(f, m)` ModeA S-Curves matched against benchmark templates.
    Returns both `B1_ModeA_All`, `TemplateMatched_B1`, and `TemplateMatched_B123` (first-hit dedup per `t0`).
    """
    n = ctx["n"]
    out: Dict[str, List[Dict[str, Any]]] = {
        "B1_ModeA_All": [],
        "TemplateMatched_B1": [],
        "TemplateMatched_B123": [],
    }
    seen_wave: Dict[str, set] = {k: set() for k in out}
    start_j = m + f + 2
    scale = (u, f, m, s)

    for j in range(start_j, n):
        for side in (1, -1):
            ev = evaluate_template_match_at(
                ctx,
                j,
                side,
                templates=templates,
                dist_max=dist_max,
                f=f,
                m=m,
                u=u,
                s=s,
                include_b234=include_b234,
                require_b23=require_b23,
            )
            if not ev["pass_block1_modeA"]:
                continue

            b1 = ev["b1"]
            wave_key = (side, int(b1["t0"]))

            if not dedup_by_tpk or wave_key not in seen_wave["B1_ModeA_All"]:
                seen_wave["B1_ModeA_All"].add(wave_key)
                out["B1_ModeA_All"].append({"j": j, "side": side, "scale": scale, **ev})

            if ev["pass_template"]:
                if not dedup_by_tpk or wave_key not in seen_wave["TemplateMatched_B1"]:
                    seen_wave["TemplateMatched_B1"].add(wave_key)
                    out["TemplateMatched_B1"].append({"j": j, "side": side, "scale": scale, **ev})

            if ev["pass_b123_template"]:
                if not dedup_by_tpk or wave_key not in seen_wave["TemplateMatched_B123"]:
                    seen_wave["TemplateMatched_B123"].add(wave_key)
                    out["TemplateMatched_B123"].append({"j": j, "side": side, "scale": scale, **ev})

    return out
