#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 198 · Idea Pool #62a (`V2 5/10/20` Stage-1 `Pi == 0` / `W1 <= 0` Ablation Engine)
====================================================================================
Read-only wrapper over `Run 196` `scurve_dual_track_engine_v2.py` (D-75 continuous bar
sequence, `dt <= 0` guard ONLY; `Run 196` stays unconfirmed as official mainline base
per ZPJ 2026-11-24 instruction).

Single-variable boolean / zero-decimal-magic Stage-1 wave progression filters tested:
  - `base`:         Exact `scurve_dual_track_engine_v2` baseline.
  - `w1_inscan`:    Stage-1 closing progression `max_{k in [t0..t_pk]}(side*C_k) > side*C_{t0}`
                    (`W1 > 0` / `Pi > 0`), checked in-scan before wave lock.
  - `w1_post`:      Same `W1 > 0` filter applied post-wave-lock on `base` emitted waves.
  - `w1_hl_inscan`: Stage-1 intrabar extremum progression `max_{k in [t0+1..t_pk]}(ext_k) > ext_{t0}`,
                    checked in-scan before wave lock (`highs` for long, `-lows` for short).
  - `pi_ge1_inscan`: Integer `{1}` power asymmetry `W1 > 0` and `P1 >= P2` (`Pi >= 1.0`),
                    checked in-scan before wave lock (`w1 * l2 >= d2 * l1 - 1e-9`).
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
R196_DIR = RUN_DIR.parent / "2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
if str(R196_DIR) not in sys.path:
    sys.path.insert(0, str(R196_DIR))

import scurve_dual_track_engine_v2 as eng2  # noqa: E402

VERSION = "1.0.0-run198-w1-ablation"
W1_EPS = 1e-9

VARIANTS: Tuple[str, ...] = (
    "base",
    "w1_inscan",
    "w1_post",
    "w1_hl_inscan",
    "pi_ge1_inscan",
)

VAR_LABELS: Dict[str, str] = {
    "base": "Base",
    "w1_inscan": "W1_Close_InScan",
    "w1_post": "W1_Close_WavePost",
    "w1_hl_inscan": "W1_HighLow_InScan",
    "pi_ge1_inscan": "Pi_Ge1_InScan",
}

SCALES = eng2.SCALES
DEFAULT_PERIODS = eng2.DEFAULT_PERIODS
precompute_engine_context = eng2.precompute_engine_context


def compute_wave_w1_metrics(
    ctx: Dict[str, Any],
    t0: int,
    t_pk: int,
    j: int,
    side: int,
) -> Dict[str, Any]:
    """Compute causal mirror-invariant Stage-1 closing/extremum excursion and `Pi = P1/P2`."""
    closes = ctx["closes"]
    highs = ctx["highs"]
    lows = ctx["lows"]
    sf = float(side)

    t0_e = max(0, min(int(t0), int(t_pk)))
    tp_e = max(t0_e, int(t_pk))
    sc_seg = sf * closes[t0_e : tp_e + 1]
    p_hi = float(np.max(sc_seg))
    w1_close = p_hi - float(sc_seg[0])

    ext_arr = highs if int(side) == 1 else -lows
    if tp_e > t0_e:
        w1_hl = float(np.max(ext_arr[t0_e + 1 : tp_e + 1])) - float(ext_arr[t0_e])
    else:
        w1_hl = 0.0

    l1 = max(1, tp_e - t0_e)
    if int(j) > tp_e + 1:
        sc_pb = sf * closes[tp_e : int(j)]
        d2 = max(0.0, p_hi - float(np.min(sc_pb)))
        l2 = int(j) - 1 - tp_e
    else:
        d2 = max(0.0, p_hi - float(sf * closes[tp_e]))
        l2 = 1

    w1_pos = bool(w1_close > W1_EPS)
    w1_hl_pos = bool(w1_hl > W1_EPS)
    pi_ge1 = bool(w1_pos and (w1_close * float(l2) >= d2 * float(l1) - W1_EPS))
    if w1_pos:
        p1 = w1_close / float(l1)
        p2 = d2 / float(l2)
        pi_val = min(p1 / max(p2, 1e-9), 100.0)
    else:
        pi_val = 0.0

    return {
        "w1_close": float(w1_close),
        "w1_hl": float(w1_hl),
        "w1_pos": w1_pos,
        "w1_hl_pos": w1_hl_pos,
        "pi_ge1": pi_ge1,
        "pi_val": float(pi_val),
    }


def eval_bar_all_variants(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 5,
    m: int = 10,
    s: int = 20,
) -> Dict[str, Dict[str, bool]]:
    """Single-bar evaluation across all 5 variants (`w1_inscan == w1_post` at single bar)."""
    t1 = eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)
    t2 = eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)

    out: Dict[str, Dict[str, bool]] = {}
    for vk in VARIANTS:
        out[vk] = {"Track1_B4": False, "Track2_b5": False, "Combo_Union": False}

    if t1["passed"]:
        p1 = t1["p_fm"]
        m1 = compute_wave_w1_metrics(ctx, int(p1["t0"]), int(p1["t_pk"]), int(j), int(side))
        out["base"]["Track1_B4"] = True
        if m1["w1_pos"]:
            out["w1_inscan"]["Track1_B4"] = True
            out["w1_post"]["Track1_B4"] = True
        if m1["w1_hl_pos"]:
            out["w1_hl_inscan"]["Track1_B4"] = True
        if m1["pi_ge1"]:
            out["pi_ge1_inscan"]["Track1_B4"] = True

    if t2["passed"]:
        p2 = t2["p_fm"]
        m2 = compute_wave_w1_metrics(ctx, int(p2["t0"]), int(p2["t_pk"]), int(j), int(side))
        out["base"]["Track2_b5"] = True
        if m2["w1_pos"]:
            out["w1_inscan"]["Track2_b5"] = True
            out["w1_post"]["Track2_b5"] = True
        if m2["w1_hl_pos"]:
            out["w1_hl_inscan"]["Track2_b5"] = True
        if m2["pi_ge1"]:
            out["pi_ge1_inscan"]["Track2_b5"] = True

    for vk in VARIANTS:
        out[vk]["Combo_Union"] = bool(out[vk]["Track1_B4"] or out[vk]["Track2_b5"])
    return out


def scan_series_all_variants(
    ctx: Dict[str, Any],
    scale_key: str = "5_10_20",
    min_j: int = 0,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Single-pass strictly causal scan evaluating `eng2` once per `(j, side)` and emitting
    independently wave-deduped Track1/Track2 lists for all 5 variants (`base` .. `pi_ge1_inscan`).
    """
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key}; expected one of {tuple(SCALES.keys())}")
    f, m, s = SCALES[scale_key]
    n = int(ctx["n"])

    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)

    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS
    }
    seen_t1: Dict[str, set[Tuple[int, int]]] = {vk: set() for vk in VARIANTS if vk != "w1_post"}
    seen_t2: Dict[str, set[Tuple[int, int]]] = {vk: set() for vk in VARIANTS if vk != "w1_post"}

    for j in range(loop_lo, n):
        for side in (1, -1):
            if j >= t1_start:
                t1 = eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)
                if t1["passed"]:
                    p_fm = t1["p_fm"]
                    t0_u = int(p_fm["t0"])
                    tp_u = int(p_fm["t_pk"])
                    wk1 = (side, t0_u)
                    m1 = compute_wave_w1_metrics(ctx, t0_u, tp_u, int(j), int(side))
                    ev1 = {
                        "j": int(j),
                        "side": int(side),
                        "t0": t0_u,
                        "t_pk": tp_u,
                        "track": "Track1_B4",
                        "scale": scale_key,
                        "w1_pos": m1["w1_pos"],
                        "w1_hl_pos": m1["w1_hl_pos"],
                        "pi_ge1": m1["pi_ge1"],
                        "pi_val": round(m1["pi_val"], 6),
                        "w1_close": float(m1["w1_close"]),
                    }

                    if wk1 not in seen_t1["base"]:
                        seen_t1["base"].add(wk1)
                        out["base"]["track1_b4"].append(ev1)
                        if m1["w1_pos"]:
                            out["w1_post"]["track1_b4"].append(ev1)

                    for vk, flag_key in (
                        ("w1_inscan", "w1_pos"),
                        ("w1_hl_inscan", "w1_hl_pos"),
                        ("pi_ge1_inscan", "pi_ge1"),
                    ):
                        if m1[flag_key] and wk1 not in seen_t1[vk]:
                            seen_t1[vk].add(wk1)
                            out[vk]["track1_b4"].append(ev1)

            if j >= t2_start:
                t2 = eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
                if t2["passed"]:
                    p_fm2 = t2["p_fm"]
                    t0_2 = int(p_fm2["t0"])
                    tp_2 = int(p_fm2["t_pk"])
                    wk2 = (t0_2, side)
                    m2 = compute_wave_w1_metrics(ctx, t0_2, tp_2, int(j), int(side))
                    ev2 = {
                        "j": int(j),
                        "side": int(side),
                        "t0": t0_2,
                        "t_pk": tp_2,
                        "track": "Track2_b5",
                        "scale": scale_key,
                        "w1_pos": m2["w1_pos"],
                        "w1_hl_pos": m2["w1_hl_pos"],
                        "pi_ge1": m2["pi_ge1"],
                        "pi_val": round(m2["pi_val"], 6),
                        "w1_close": float(m2["w1_close"]),
                    }

                    if wk2 not in seen_t2["base"]:
                        seen_t2["base"].add(wk2)
                        out["base"]["track2_b5"].append(ev2)
                        if m2["w1_pos"]:
                            out["w1_post"]["track2_b5"].append(ev2)

                    for vk, flag_key in (
                        ("w1_inscan", "w1_pos"),
                        ("w1_hl_inscan", "w1_hl_pos"),
                        ("pi_ge1_inscan", "pi_ge1"),
                    ):
                        if m2[flag_key] and wk2 not in seen_t2[vk]:
                            seen_t2[vk].add(wk2)
                            out[vk]["track2_b5"].append(ev2)

    return out
