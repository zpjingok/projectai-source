#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 193 · Read-Only S2 Pre-Valley Fake Rebound Ablation Engine
================================================================
Strict read-only wrapper around Run 191 (`scurve_dual_track_engine.py`) testing:
  `rebound_pre_vmin >= thr and (broke_s1_close_reb is False)`

Strictly causal, zero-future-leak, affine-mirror-invariant (`1e-9` float tie-guard),
and never mutates Run 191 or any live_monitor config.
"""
from __future__ import annotations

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
    "f1_fake_08",
    "f1_fake_10",
    "f1_fake_12",
    "f2_raw_10",
    "f3_fake_any",
)

VAR_LABELS: Dict[str, str] = {
    "base": "Base",
    "f1_fake_08": "F1_FakeReb08",
    "f1_fake_10": "F1_FakeReb10",
    "f1_fake_12": "F1_FakeReb12",
    "f2_raw_10": "F2_RawReb10",
    "f3_fake_any": "F3_FakeRebAny",
}


def compute_s2_rebound_diag(
    closes: np.ndarray,
    t0: int,
    t_pk: int,
    j: int,
    side: int,
    f_period: int,
) -> Dict[str, Any]:
    """
    Causal S2 pre-valley rebound diagnostic using only `[t0..j]`:
      - `rebound_pre_vmin`: max_{1 <= b < idx_vmin_s2} (vf_s2[b] - min(vf_s2[:b])) / v_max
      - `broke_s1_close_reb`: whether `max(side * close[t_pk+1 .. t_pk+1+b_star]) > max(side * close[t0 .. t_pk])`
    Invariant under affine reflection `c -> k_ref - c, side -> -side`.
    """
    vf_w = np.array(
        [eng191._exact_ma_diff(closes, f_period, side, k) for k in range(t0 + 1, j + 1)],
        dtype=np.float64,
    )
    s1_bars = t_pk - t0
    vf_s1 = vf_w[:s1_bars]
    vf_s2 = vf_w[s1_bars:]
    if len(vf_s1) == 0 or len(vf_s2) < 2:
        return {
            "rebound_pre_vmin": 0.0,
            "rebound_peak_ratio": None,
            "best_b": None,
            "idx_vmin_s2": 0,
            "broke_s1_close_reb": None,
        }
    v_max = float(np.max(vf_s1))
    if v_max <= 0.0:
        return {
            "rebound_pre_vmin": 0.0,
            "rebound_peak_ratio": None,
            "best_b": None,
            "idx_vmin_s2": 0,
            "broke_s1_close_reb": None,
        }

    idx_vmin_s2 = int(np.argmin(vf_s2))
    best_reb = 0.0
    best_peak: Optional[float] = None
    best_b: Optional[int] = None
    for b in range(1, idx_vmin_s2):
        pre_min = float(np.min(vf_s2[:b]))
        reb = float(vf_s2[b] - pre_min) / v_max
        if reb > best_reb + 1e-12:
            best_reb = reb
            best_peak = float(vf_s2[b] / v_max)
            best_b = b

    if best_b is None:
        return {
            "rebound_pre_vmin": 0.0,
            "rebound_peak_ratio": None,
            "best_b": None,
            "idx_vmin_s2": idx_vmin_s2,
            "broke_s1_close_reb": None,
        }

    s1_max_close = max(float(side * closes[k]) for k in range(t0, t_pk + 1))
    k_reb = t_pk + 1 + best_b
    reb_max_close = max(float(side * closes[k]) for k in range(t_pk + 1, k_reb + 1))
    broke_s1 = bool(reb_max_close > s1_max_close + 1e-9)

    return {
        "rebound_pre_vmin": float(best_reb),
        "rebound_peak_ratio": best_peak,
        "best_b": int(best_b),
        "idx_vmin_s2": idx_vmin_s2,
        "broke_s1_close_reb": broke_s1,
    }


def passes_variant_filter(diag: Dict[str, Any], var_key: str) -> bool:
    """Return True if signal is ALLOWED by `var_key`."""
    if var_key == "base":
        return True
    reb = float(diag["rebound_pre_vmin"])
    brk = diag["broke_s1_close_reb"]
    if var_key == "f1_fake_08":
        return not (reb >= 0.08 - 1e-12 and brk is False)
    if var_key == "f1_fake_10":
        return not (reb >= 0.10 - 1e-12 and brk is False)
    if var_key == "f1_fake_12":
        return not (reb >= 0.12 - 1e-12 and brk is False)
    if var_key == "f2_raw_10":
        return not (reb >= 0.10 - 1e-12)
    if var_key == "f3_fake_any":
        return not (reb > 1e-9 and brk is False)
    raise ValueError(f"Unknown var_key={var_key}")


def evaluate_track1_b4_var(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, var_key: str = "base"
) -> Dict[str, Any]:
    ev = eng191.evaluate_track1_b4(ctx, j, side, f=f, m=m)
    if not ev["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    p_fm = ev["p_fm"]
    diag = compute_s2_rebound_diag(ctx["closes"], int(p_fm["t0"]), int(p_fm["t_pk"]), j, side, f)
    ok = passes_variant_filter(diag, var_key)
    return {"passed": bool(ok), "p_fm": p_fm if ok else None, "diag": diag}


def evaluate_track2_b5_var(
    ctx: Dict[str, Any], j: int, side: int, f: int = 10, m: int = 20, s: int = 35, var_key: str = "base"
) -> Dict[str, Any]:
    ev = eng191.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
    if not ev["passed"]:
        return {"passed": False, "p_fm": None, "diag": None}
    p_fm = ev["p_fm"]
    diag = compute_s2_rebound_diag(ctx["closes"], int(p_fm["t0"]), int(p_fm["t_pk"]), j, side, f)
    ok = passes_variant_filter(diag, var_key)
    return {"passed": bool(ok), "p_fm": p_fm if ok else None, "diag": diag}


def scan_series_s2_rebound_ablation(
    ctx: Dict[str, Any], scale_key: str, min_j: int = 0
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Strictly causal single-pass ascending scan for all 6 variants (`base` + 5 filters).
    Because every variant is a pure bar-level subset of `base`, Run 191 base evaluation
    runs once per `(j, side)`, and each variant maintains an independent wave dedup set.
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
            if j >= t1_start:
                t1 = eng191.evaluate_track1_b4(ctx, j, side, f=f, m=m)
                if t1["passed"]:
                    p_fm = t1["p_fm"]
                    t0_u, tp_u = int(p_fm["t0"]), int(p_fm["t_pk"])
                    diag = compute_s2_rebound_diag(closes, t0_u, tp_u, j, side, f)
                    wk1 = (int(side), t0_u)
                    for vk in VARIANTS:
                        if wk1 in seen_t1[vk]:
                            continue
                        if passes_variant_filter(diag, vk):
                            seen_t1[vk].add(wk1)
                            out[vk]["track1_b4"].append({
                                "j": int(j),
                                "side": int(side),
                                "t0": t0_u,
                                "t_pk": tp_u,
                                "track": "Track1_B4",
                                "scale": scale_key,
                                "reb": float(diag["rebound_pre_vmin"]),
                                "brk_s1": diag["broke_s1_close_reb"],
                            })

            if j >= t2_start:
                t2 = eng191.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
                if t2["passed"]:
                    p_fm2 = t2["p_fm"]
                    t0_2, tp_2 = int(p_fm2["t0"]), int(p_fm2["t_pk"])
                    diag2 = compute_s2_rebound_diag(closes, t0_2, tp_2, j, side, f)
                    wk2 = (t0_2, int(side))
                    for vk in VARIANTS:
                        if wk2 in seen_t2[vk]:
                            continue
                        if passes_variant_filter(diag2, vk):
                            seen_t2[vk].add(wk2)
                            out[vk]["track2_b5"].append({
                                "j": int(j),
                                "side": int(side),
                                "t0": t0_2,
                                "t_pk": tp_2,
                                "track": "Track2_b5",
                                "scale": scale_key,
                                "reb": float(diag2["rebound_pre_vmin"]),
                                "brk_s1": diag2["broke_s1_close_reb"],
                            })
    return out
