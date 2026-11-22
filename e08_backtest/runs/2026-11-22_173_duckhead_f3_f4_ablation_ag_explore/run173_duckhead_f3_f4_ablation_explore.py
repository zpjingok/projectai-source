#!/usr/bin/env python3
"""
Run 173 (Explore): Clean Ablation of F3_v4 & F4_v2 Cross-Year Physical Laws,
Three-Scale Parallel Baseline (5-10-20 / 10-20-35 / 20-35-60), and D-73 Incubator Admission.

Strict Design_2025_2026 only (Val_Pre2025 and MT4 strictly locked: Val_Look=0, MT4_Look=0).
Pure OHLC + Pure SMA, zero EMA, zero magic floats, h=1 exact differences.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time
import types
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

ROOT = pathlib.Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore"
R171_DIR = ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
F4_V2_ZIP = ROOT / "e08_backtest/runs/6768bb7c-30b1-4bb5-b79e-407e41b6ca36/f4_duckhead_pure_sma_v2_bundle.zip"
PKG_5_10_20 = ROOT / "e08_backtest/runs/6768bb7c-30b1-4bb5-b79e-407e41b6ca36/codex_packages_5-10-20/2026-11-21_ma5_10_20_samples"

for p in (ROOT, ROOT / "research-ui", ROOT / "strategy-research-v2/MR-模型复盘", R171_DIR, R172_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import sample_intake as si  # noqa: E402

DATA_CUTOFF = r172.DATA_CUTOFF
CUTOFF_TS = r172.CUTOFF_TS
DESIGN_START = r172.DESIGN_START
DESIGN_START_TS = r172.DESIGN_START_TS
SPLIT_2026_TS = int(core.epoch_shanghai_wall_clock("2026-01-01T00:00:00+08:00"))

ALL_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
FOCUS_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m")
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
EXITS: Tuple[str, ...] = ("H3_WithSL", "Wait3R", "Wait3R_No48", "StepBE", "StepBE_No48", "X-0")

MODELS: Tuple[str, ...] = (
    # P1: F3 10-20-35 ablation
    "F3_Base",
    "F3_NoOld",
    "F3_NoCounterPin",
    "F3_Clean",
    # P2: F4v2 10-20-35 ablation + Shl + E1
    "F4v2_Base",
    "F4v2_NoOld",
    "F4v2_Bent",
    "F4v2_Nostril",
    "F4v2_Clean",
    "F4v2_Shl",
    "E1_Orig",
    "E1_Clean",
    # P3: Three-scale parallel baseline (5-10-20 & 20-35-60)
    "F3_5_10_20_Base",
    "F3_5_10_20_Clean",
    "F3_20_35_60_Base",
    "F3_20_35_60_Clean",
)


def _load_f4_v2_module() -> types.ModuleType:
    with zipfile.ZipFile(F4_V2_ZIP) as zf:
        code = zf.read("f4_duckhead_pure_sma.py").decode("utf-8")
    mod = types.ModuleType("f4_v2_zip")
    sys.modules["f4_v2_zip"] = mod
    exec(compile(code, "f4_v2_zip.py", "exec"), mod.__dict__)
    return mod


F4V2 = _load_f4_v2_module()


# =====================================================================
# 1. Hoisted F4_v2 Pure-SMA Scanner (Supports Ablation Flags & Fixes)
# =====================================================================
def _locate_stage1_onset_v2(
    t_pk: int,
    g_fm: np.ndarray,
    dg_fm: np.ndarray,
    triad: Any,
) -> int:
    """Exact copy of F4_v2 _locate_stage1_onset (stops when g_fm <= 0)."""
    start_lo = max(triad.n_s, t_pk - triad.s1_max_bars)
    t_start = t_pk
    for k in range(t_pk, start_lo, -1):
        if g_fm[k] <= 0:
            break
        if dg_fm[k] > 0:
            t_start = k - 1
        else:
            if k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                t_start = k - 1
            else:
                break
    return t_start


def scan_f4_v2_hoisted(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    triad: Any,
    *,
    shift_p0: bool = True,
    relax_min_hist: bool = True,
    drop_mean_vs_s2: bool = True,
    require_no_old: bool = False,
    require_bent: bool = False,
    require_nostril: bool = False,
) -> Dict[str, Any]:
    """
    Hoisted O(N) version of F4_v2 with optional clean fixes & physical-law ablations.
    When relax_min_hist=False, drop_mean_vs_s2=False, and all require_*=False,
    matches `f4_duckhead_pure_sma_v2_bundle.zip` bit-for-bit.
    """
    n = len(c)
    if n == 0:
        return {"raw_all": [], "dedup_std": [], "dedup_shl": []}

    if shift_p0:
        p0 = float(c[0])
        o_u, h_u, l_u, c_u = o - p0, h - p0, l - p0, c - p0
    else:
        o_u, h_u, l_u, c_u = o, h, l, c

    kin = F4V2.compute_sma_kinematics(c_u, triad)
    U, F, M, S = kin["U"], kin["F"], kin["M"], kin["S"]
    aS_raw = kin["aS"]

    if relax_min_hist:
        min_std = triad.n_s + 2
        min_shl = triad.n_s + 2
    else:
        min_std = triad.n_s + triad.s1_max_bars + triad.s2_std_max_bars
        min_shl = triad.n_s + triad.s1_max_bars + triad.s2_shallow_max_bars
    start_t = min(min_std, min_shl)

    dir_pack: Dict[str, Tuple[Any, ...]] = {}
    for direction in ("long", "short"):
        d = 1.0 if direction == "long" else -1.0
        vU = d * kin["vU"]
        vF = d * kin["vF"]
        vM = d * kin["vM"]
        vS = d * kin["vS"]
        aF = d * kin["aF"]
        aM = d * kin["aM"]
        aS = d * kin["aS"]
        g_uf = d * (U - F)
        g_fm = d * (F - M)
        g_ms = d * (M - S)
        dg_fm = np.empty_like(g_fm)
        dg_fm[0] = np.nan
        dg_fm[1:] = g_fm[1:] - g_fm[:-1]
        dir_pack[direction] = (d, vU, vF, vM, vS, aF, aM, aS, g_uf, g_fm, g_ms, dg_fm)

    raw_all: List[Dict[str, Any]] = []
    dedup_std: List[Dict[str, Any]] = []
    dedup_shl: List[Dict[str, Any]] = []
    seen_tpk_std: Dict[str, set] = {"long": set(), "short": set()}
    seen_tpk_shl: Dict[str, set] = {"long": set(), "short": set()}

    for t in range(start_t, n):
        if np.isnan(S[t]) or np.isnan(aS_raw[t]) or np.isnan(U[t]):
            continue
        for direction in ("long", "short"):
            d, vU, vF, vM, vS, aF, aM, aS, g_uf, g_fm, g_ms, dg_fm = dir_pack[direction]
            side = 1 if direction == "long" else -1

            # --- Branch 1: STANDARD_DUCKHEAD ---
            got_std = False
            if (
                t >= min_std
                and g_ms[t] > 0
                and vM[t] > 0
                and vS[t] > 0
                and not ((aM[t] < 0) and (aS[t] < 0))
            ):
                t1_fast = (vF[t] > 0) and (aF[t] > 0)
                t2_cross = (g_uf[t] > 0) and (g_uf[t - 1] <= 0) and (vU[t] > 0)
                t3_pin = F4V2._is_pin_bar(float(o_u[t]), float(h_u[t]), float(l_u[t]), float(c_u[t]), d) and (vF[t] > vF[t - 1])
                if t1_fast or t2_cross or t3_pin:
                    pk_lo = max(triad.n_s, t - triad.s2_std_max_bars) if not relax_min_hist else max(triad.n_m, t - triad.s2_std_max_bars)
                    pk_hi = t - triad.s2_std_min_bars
                    if pk_hi >= pk_lo:
                        t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
                        s2_len = t - t_pk
                        if (
                            triad.s2_std_min_bars <= s2_len <= triad.s2_std_max_bars
                            and g_fm[t_pk] > 0
                            and g_fm[t_pk] > g_fm[t]
                        ):
                            t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
                            if relax_min_hist:
                                start_lo = max(triad.n_m, t_pk - triad.s1_max_bars)
                                t_start = t_pk
                                for k in range(t_pk, start_lo, -1):
                                    if g_fm[k] <= 0:
                                        break
                                    if dg_fm[k] > 0:
                                        t_start = k - 1
                                    else:
                                        if k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                                            t_start = k - 1
                                        else:
                                            break
                            else:
                                t_start = _locate_stage1_onset_v2(t_pk, g_fm, dg_fm, triad)
                            s1_len = t_pk - t_start
                            if (
                                triad.s1_min_bars <= s1_len <= triad.s1_max_bars
                                and s2_len * 3 >= s1_len
                                and s2_len <= s1_len
                            ):
                                dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
                                t_mid = t_start + 1 + int(np.argmax(dg_s1))
                                if t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]:
                                    gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
                                    if gap_retrace * 3 >= 1.0:
                                        vf_s1_peak = float(np.max(vF[t_start + 1 : t_pk + 1]))
                                        vf_s2_min = float(np.min(vF[t_pk + 1 : t + 1]))
                                        min_guf_s2 = float(np.min(g_uf[t_pk : t + 1]))
                                        max_guf_s1 = float(np.max(g_uf[t_start + 1 : t_pk + 1]))
                                        if (
                                            vf_s1_peak > 0
                                            and vf_s2_min * 2 < vf_s1_peak
                                            and min_guf_s2 < max_guf_s1
                                        ):
                                            vm_s1 = vM[t_start + 1 : t_pk + 1]
                                            vm_s2 = vM[t_pk + 1 : t + 1]
                                            if np.all(vm_s2 > 0):
                                                mean_vm_s1 = float(np.mean(vm_s1))
                                                mean_vm_s2 = float(np.mean(vm_s2))
                                                if (
                                                    mean_vm_s1 > 0
                                                    and not (mean_vm_s2 * 4 < mean_vm_s1 * 3)
                                                    and not (vM[t] * 2 < mean_vm_s2)
                                                ):
                                                    # Slow-line check (require finite vS in S1/S2)
                                                    vs_s1 = vS[t_start + 1 : t_pk + 1]
                                                    vs_s2 = vS[t_pk + 1 : t + 1]
                                                    if (
                                                        np.isfinite(g_ms[t_pk])
                                                        and g_ms[t] > g_ms[t_pk]
                                                        and np.all(np.isfinite(vs_s1))
                                                        and np.all(np.isfinite(vs_s2))
                                                    ):
                                                        mean_vs_s1 = float(np.mean(vs_s1))
                                                        mean_vs_s2 = float(np.mean(vs_s2))
                                                        vs_ok = (vS[t] > mean_vs_s1) and (drop_mean_vs_s2 or (mean_vs_s2 > mean_vs_s1))
                                                        if vs_ok:
                                                            # Optional cross-year physical laws
                                                            no_old_ok = (not require_no_old) or (g_ms[t] < g_fm[t_pk])
                                                            bent_ok = (not require_bent) or (vf_s2_min <= 0.0)
                                                            nostril_ok = (not require_nostril) or (min_guf_s2 <= 0.0)
                                                            if no_old_ok and bent_ok and nostril_ok:
                                                                tags = []
                                                                if t1_fast:
                                                                    tags.append("T1_FastResume")
                                                                if t2_cross:
                                                                    tags.append("T2_VanguardCross")
                                                                if t3_pin:
                                                                    tags.append("T3_PinBar")
                                                                rec = {
                                                                    "j": int(t),
                                                                    "side": side,
                                                                    "direction": direction,
                                                                    "regime": "STANDARD_DUCKHEAD",
                                                                    "t_start": int(t_start),
                                                                    "t_mid": int(t_mid),
                                                                    "t_pk": int(t_pk),
                                                                    "t_tr": int(t_tr),
                                                                    "s1_len": int(s1_len),
                                                                    "s2_len": int(s2_len),
                                                                    "gap_retrace_ratio": float(gap_retrace),
                                                                    "g_ms_over_pkg": float(g_ms[t] / g_fm[t_pk]),
                                                                    "vf_s2_min": float(vf_s2_min),
                                                                    "min_guf_s2": float(min_guf_s2),
                                                                    "trig_tags": tags,
                                                                }
                                                                raw_all.append(rec)
                                                                if t_pk not in seen_tpk_std[direction]:
                                                                    seen_tpk_std[direction].add(t_pk)
                                                                    dedup_std.append(rec)
                                                                got_std = True
            if got_std:
                continue

            # --- Branch 2: SHALLOW_AERIAL_REFUEL ---
            if (
                t >= min_shl
                and vF[t] > 0
                and vM[t] > 0
                and vS[t] > 0
                and aF[t] > 0
                and aM[t] > 0
                and aS[t] > 0
                and g_uf[t] > 0
                and vU[t] > 0
                and g_fm[t] > 0
                and g_ms[t] > 0
            ):
                pk_lo = max(triad.n_s, t - triad.s2_shallow_max_bars) if not relax_min_hist else max(triad.n_m, t - triad.s2_shallow_max_bars)
                pk_hi = t - triad.s2_shallow_min_bars
                if pk_hi >= pk_lo:
                    t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
                    s2_len = t - t_pk
                    if triad.s2_shallow_min_bars <= s2_len <= triad.s2_shallow_max_bars and g_fm[t_pk] > 0:
                        t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
                        if g_fm[t_tr] < g_fm[t_pk]:
                            gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
                            if 0.0 < gap_retrace and gap_retrace * 3 < 1.0:
                                if relax_min_hist:
                                    start_lo = max(triad.n_m, t_pk - triad.s1_max_bars)
                                    t_start = t_pk
                                    for k in range(t_pk, start_lo, -1):
                                        if g_fm[k] <= 0:
                                            break
                                        if dg_fm[k] > 0:
                                            t_start = k - 1
                                        else:
                                            if k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                                                t_start = k - 1
                                            else:
                                                break
                                else:
                                    t_start = _locate_stage1_onset_v2(t_pk, g_fm, dg_fm, triad)
                                s1_len = t_pk - t_start
                                if triad.s1_min_bars <= s1_len <= triad.s1_max_bars:
                                    dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
                                    t_mid = t_start + 1 + int(np.argmax(dg_s1))
                                    if t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]:
                                        if float(np.min(g_uf[t_pk:t])) <= 0:
                                            vf_s1_peak = float(np.max(vF[t_start + 1 : t_pk + 1]))
                                            vf_s2_slice = vF[t_pk + 1 : t + 1]
                                            if (
                                                vf_s1_peak > 0
                                                and np.all(vf_s2_slice > 0)
                                                and float(np.min(vf_s2_slice)) * 2 < vf_s1_peak
                                            ):
                                                vs_s1 = vS[t_start + 1 : t_pk + 1]
                                                if (
                                                    np.isfinite(g_ms[t_pk])
                                                    and g_ms[t] * 2 >= g_fm[t_pk]
                                                    and g_ms[t] > g_ms[t_pk]
                                                    and np.all(np.isfinite(vs_s1))
                                                ):
                                                    vm_s1 = vM[t_start + 1 : t_pk + 1]
                                                    vm_s2 = vM[t_pk + 1 : t + 1]
                                                    if np.all(vm_s2 > 0):
                                                        mean_vm_s1 = float(np.mean(vm_s1))
                                                        mean_vm_s2 = float(np.mean(vm_s2))
                                                        if mean_vm_s1 > 0 and mean_vm_s2 >= mean_vm_s1:
                                                            mean_vs_s1 = float(np.mean(vs_s1))
                                                            if vS[t] > mean_vs_s1:
                                                                tags = ["T_TripleAccelResonance", "T_UltraFastReclaim"]
                                                                if F4V2._is_pin_bar(float(o_u[t]), float(h_u[t]), float(l_u[t]), float(c_u[t]), d):
                                                                    tags.append("T3_PinBar")
                                                                rec = {
                                                                    "j": int(t),
                                                                    "side": side,
                                                                    "direction": direction,
                                                                    "regime": "SHALLOW_AERIAL_REFUEL",
                                                                    "t_start": int(t_start),
                                                                    "t_mid": int(t_mid),
                                                                    "t_pk": int(t_pk),
                                                                    "t_tr": int(t_tr),
                                                                    "s1_len": int(s1_len),
                                                                    "s2_len": int(s2_len),
                                                                    "gap_retrace_ratio": float(gap_retrace),
                                                                    "trig_tags": tags,
                                                                }
                                                                raw_all.append(rec)
                                                                if t_pk not in seen_tpk_shl[direction]:
                                                                    seen_tpk_shl[direction].add(t_pk)
                                                                    dedup_shl.append(rec)

    return {"raw_all": raw_all, "dedup_std": dedup_std, "dedup_shl": dedup_shl}


def filter_f3_events(
    evs: Sequence[Dict[str, Any]],
    o: np.ndarray,
    c: np.ndarray,
    sma_f: np.ndarray,
    sma_m: np.ndarray,
    sma_s: np.ndarray,
    *,
    require_no_old: bool = False,
    no_counter_pin: bool = False,
) -> List[Dict[str, Any]]:
    """Strictly causal post-trigger ablation gates for F3_v4 (affine-mirror exact)."""
    out: List[Dict[str, Any]] = []
    for e in evs:
        j = int(e["j"])
        side = int(e["side"])
        t_pk = int(e["t_pk"])
        if require_no_old:
            g_ms = side * (float(sma_m[j]) - float(sma_s[j]))
            pk_g = side * (float(sma_f[t_pk]) - float(sma_m[t_pk]))
            if not (pk_g > 0.0 and g_ms < pk_g):
                continue
        if no_counter_pin:
            tags = e.get("trig_tags", [])
            if tags == ["T3_PinBar"] and side * (float(c[j]) - float(o[j])) < 0.0:
                continue
        out.append(e)
    return out


def build_causal_consensus(
    f3_evs: Sequence[Dict[str, Any]],
    f4_std_evs: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Zero-lookahead E1_Consensus_Causal: F3 bar j confirmed by F4_Std within [j-2..j]."""
    f4_by_side: Dict[int, set] = {1: set(), -1: set()}
    for e in f4_std_evs:
        f4_by_side[int(e["side"])].add(int(e["j"]))
    out: List[Dict[str, Any]] = []
    for e in f3_evs:
        j = int(e["j"])
        s = int(e["side"])
        fs = f4_by_side[s]
        if (j in fs) or ((j - 1) in fs) or ((j - 2) in fs):
            out.append(e)
    return out


# =====================================================================
# 2. P0 Self-Checks (Bit-Exact, Causal Truncation, Affine Mirror, 2d, core_v1)
# =====================================================================
def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    bars_p60 = r171.load_bars_strict("KQ.i@DCE.p", "60m", CUTOFF_TS)
    sub800 = bars_p60[-800:]
    o8, h8, l8, c8 = r171.bars_to_arrays(sub800)
    df8 = pd.DataFrame({"open": o8, "high": h8, "low": l8, "close": c8})
    tr10 = F4V2.DuckHeadTriad(10, 20, 35)

    t0 = time.time()
    orig_sigs = F4V2.scan_series(df8, triad=tr10, mode="both")
    t_orig = time.time() - t0

    t1 = time.time()
    hoist_raw = scan_f4_v2_hoisted(
        o8, h8, l8, c8, tr10, shift_p0=False, relax_min_hist=False, drop_mean_vs_s2=False
    )["raw_all"]
    t_hoist = time.time() - t1

    orig_keys = [(s.bar_index, s.direction, s.regime, s.t_start, s.t_pk) for s in orig_sigs]
    hoist_keys = [(e["j"], e["direction"], e["regime"], e["t_start"], e["t_pk"]) for e in hoist_raw]
    f4_bit_exact = (orig_keys == hoist_keys)
    assert f4_bit_exact, f"F4_v2 hoisted mismatch: orig={len(orig_keys)} vs hoist={len(hoist_keys)}"

    # Causal truncation 30 points on KQ.i@DCE.p 60m
    o, h, l, c = r171.bars_to_arrays(bars_p60)
    tick = r171.tick_for_symbol(cost_table, "tianqin:KQ.i@DCE.p")
    pack = r171.precompute_pure_sma_pack(h, l, c)
    full_f3_10 = filter_f3_events(
        r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (10, 20, 35), "DuckHeadSens", 0, pack)
        + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (10, 20, 35), "DuckHeadSens", 0, pack),
        o, c, pack["sma"][10], pack["sma"][20], pack["sma"][35],
        require_no_old=True, no_counter_pin=True,
    )
    full_f4_clean = scan_f4_v2_hoisted(
        o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True,
        require_no_old=True, require_bent=True, require_nostril=True,
    )
    full_f3_5 = filter_f3_events(
        r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (5, 10, 20), "DuckHeadSens", 0, pack)
        + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (5, 10, 20), "DuckHeadSens", 0, pack),
        o, c, pack["sma"][5], pack["sma"][10], pack["sma"][20],
        require_no_old=True, no_counter_pin=True,
    )
    full_f3_20 = filter_f3_events(
        r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (20, 35, 60), "DuckHeadSens", 0, pack)
        + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (20, 35, 60), "DuckHeadSens", 0, pack),
        o, c, pack["sma"][20], pack["sma"][35], pack["sma"][60],
        require_no_old=True, no_counter_pin=True,
    )

    rng = np.random.default_rng(173)
    cut_pts = sorted(int(x) for x in rng.choice(np.arange(260, len(bars_p60) - 5), size=30, replace=False))
    trunc_diffs = {"F3_Clean": 0, "F4v2_Clean": 0, "F4v2_Shl": 0, "F3_5_10_20_Clean": 0, "F3_20_35_60_Clean": 0}
    for cp in cut_pts:
        oc, hc, lc, cc = o[:cp], h[:cp], l[:cp], c[:cp]
        pkc = r171.precompute_pure_sma_pack(hc, lc, cc)
        c_f3_10 = filter_f3_events(
            r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, 1, (10, 20, 35), "DuckHeadSens", 0, pkc)
            + r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, -1, (10, 20, 35), "DuckHeadSens", 0, pkc),
            oc, cc, pkc["sma"][10], pkc["sma"][20], pkc["sma"][35],
            require_no_old=True, no_counter_pin=True,
        )
        c_f4 = scan_f4_v2_hoisted(
            oc, hc, lc, cc, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True,
            require_no_old=True, require_bent=True, require_nostril=True,
        )
        c_f3_5 = filter_f3_events(
            r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, 1, (5, 10, 20), "DuckHeadSens", 0, pkc)
            + r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, -1, (5, 10, 20), "DuckHeadSens", 0, pkc),
            oc, cc, pkc["sma"][5], pkc["sma"][10], pkc["sma"][20],
            require_no_old=True, no_counter_pin=True,
        )
        c_f3_20 = filter_f3_events(
            r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, 1, (20, 35, 60), "DuckHeadSens", 0, pkc)
            + r171.scan_f3_pure_sma(oc, hc, lc, cc, tick, -1, (20, 35, 60), "DuckHeadSens", 0, pkc),
            oc, cc, pkc["sma"][20], pkc["sma"][35], pkc["sma"][60],
            require_no_old=True, no_counter_pin=True,
        )
        if {(e["j"], e["side"]) for e in c_f3_10} != {(e["j"], e["side"]) for e in full_f3_10 if e["j"] < cp}:
            trunc_diffs["F3_Clean"] += 1
        if {(e["j"], e["side"]) for e in c_f4["dedup_std"]} != {(e["j"], e["side"]) for e in full_f4_clean["dedup_std"] if e["j"] < cp}:
            trunc_diffs["F4v2_Clean"] += 1
        if {(e["j"], e["side"]) for e in c_f4["dedup_shl"]} != {(e["j"], e["side"]) for e in full_f4_clean["dedup_shl"] if e["j"] < cp}:
            trunc_diffs["F4v2_Shl"] += 1
        if {(e["j"], e["side"]) for e in c_f3_5} != {(e["j"], e["side"]) for e in full_f3_5 if e["j"] < cp}:
            trunc_diffs["F3_5_10_20_Clean"] += 1
        if {(e["j"], e["side"]) for e in c_f3_20} != {(e["j"], e["side"]) for e in full_f3_20 if e["j"] < cp}:
            trunc_diffs["F3_20_35_60_Clean"] += 1
    assert all(v == 0 for v in trunc_diffs.values()), f"Truncation diffs: {trunc_diffs}"

    # Affine mirror symmetry on KQ.i@DCE.p across all 9 TFs
    mirror_checked = 0
    mirror_diffs = 0
    for tf in ALL_TFS:
        bs = r171.load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        o1, h1, l1, c1 = r171.bars_to_arrays(bs)
        M_const = float(np.max(h1) + np.min(l1) + 1000.0)
        o2, h2, l2, c2 = M_const - o1, M_const - l1, M_const - h1, M_const - c1
        pk1 = r171.precompute_pure_sma_pack(h1, l1, c1)
        pk2 = r171.precompute_pure_sma_pack(h2, l2, c2)
        for tr_tuple in ((10, 20, 35), (5, 10, 20), (20, 35, 60)):
            f, m, s = tr_tuple
            e1 = filter_f3_events(
                r171.scan_f3_pure_sma(o1, h1, l1, c1, tick, 1, tr_tuple, "DuckHeadSens", 0, pk1)
                + r171.scan_f3_pure_sma(o1, h1, l1, c1, tick, -1, tr_tuple, "DuckHeadSens", 0, pk1),
                o1, c1, pk1["sma"][f], pk1["sma"][m], pk1["sma"][s],
                require_no_old=True, no_counter_pin=True,
            )
            e2 = filter_f3_events(
                r171.scan_f3_pure_sma(o2, h2, l2, c2, tick, 1, tr_tuple, "DuckHeadSens", 0, pk2)
                + r171.scan_f3_pure_sma(o2, h2, l2, c2, tick, -1, tr_tuple, "DuckHeadSens", 0, pk2),
                o2, c2, pk2["sma"][f], pk2["sma"][m], pk2["sma"][s],
                require_no_old=True, no_counter_pin=True,
            )
            s1 = {(e["j"], e["side"]) for e in e1}
            s2 = {(e["j"], -e["side"]) for e in e2}
            mirror_checked += len(s1)
            if s1 != s2:
                mirror_diffs += len(s1 ^ s2)
        f4_1 = scan_f4_v2_hoisted(
            o1, h1, l1, c1, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True,
            require_no_old=True, require_bent=True, require_nostril=True,
        )
        f4_2 = scan_f4_v2_hoisted(
            o2, h2, l2, c2, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True,
            require_no_old=True, require_bent=True, require_nostril=True,
        )
        for bk in ("dedup_std", "dedup_shl"):
            s1 = {(e["j"], e["side"]) for e in f4_1[bk]}
            s2 = {(e["j"], -e["side"]) for e in f4_2[bk]}
            mirror_checked += len(s1)
            if s1 != s2:
                mirror_diffs += len(s1 ^ s2)
    assert mirror_diffs == 0, f"Mirror diffs: {mirror_diffs}"

    # 2d strict close alignment
    syms = list(r172.UNIVERSE_15)
    d2_bars = 0
    d2_leaks = 0
    for sym in syms:
        bs2 = r171.load_bars_strict(sym, "2d", CUTOFF_TS)
        d2_bars += len(bs2)
        for b in bs2:
            if r172._strict_close_ts(b, "2d") > CUTOFF_TS:
                d2_leaks += 1
    assert d2_leaks == 0, f"2d leaks: {d2_leaks}"

    # core_v1 tests
    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "e08_backtest/core_v1/tests"), "-p", "test_*.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_sec = round(time.time() - t_ut, 2)
    assert proc.returncode == 0, f"core_v1 tests failed:\n{proc.stderr}"

    return {
        "f4_v2_bit_exact": f4_bit_exact,
        "f4_v2_signals_800": len(orig_keys),
        "f4_v2_speedup_x": round(t_orig / max(t_hoist, 1e-6), 1),
        "truncation_points": len(cut_pts),
        "truncation_diffs": trunc_diffs,
        "mirror_signals_checked": mirror_checked,
        "mirror_diffs": mirror_diffs,
        "d2_bars_checked": d2_bars,
        "d2_leaks": d2_leaks,
        "core_v1_tests_ok": proc.returncode == 0,
        "core_v1_tests_sec": ut_sec,
    }


# =====================================================================
# 3. P1 Golden Samples (17 total) & 72 Reviewed Cards Audit
# =====================================================================
def run_samples_and_cards_audit(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # Build unified 17 golden sample list
    golden_specs: List[Tuple[str, Tuple[int, int, int], Optional[int], str]] = []
    for full_id, ov_jt, desc in r171.TARGET_9_SAMPLES:
        golden_specs.append((full_id, (10, 20, 35), ov_jt, "core_10_20_35"))
    for full_id, triad_t, ov_jt, desc in r171.CROSS_SCALE_SAMPLES:
        golden_specs.append((full_id, triad_t, ov_jt, f"cross_{triad_t[0]}_{triad_t[1]}_{triad_t[2]}"))
    # Add S-0585, S-0613 (5-10-20) and S-0086 (20-35-60)
    golden_specs.append(("STR-V2-0012/S-0585", (5, 10, 20), None, "new_5_10_20"))
    golden_specs.append(("STR-V2-0012/S-0613", (5, 10, 20), None, "new_5_10_20"))
    golden_specs.append(("STR-V2-0012/S-0086", (20, 35, 60), None, "new_20_35_60"))

    pkg_manifest = json.loads((PKG_5_10_20 / "manifest.json").read_text(encoding="utf-8"))
    pkg_csv_map = {x["sample_id"]: x for x in pkg_manifest["samples"]}

    golden_rows: List[Dict[str, Any]] = []
    for full_id, triad_t, ov_jt, grp in golden_specs:
        f, m, s = triad_t
        tr_f4 = F4V2.DuckHeadTriad(f, m, s, 10 if triad_t == (20, 35, 60) else None)
        if full_id in pkg_csv_map and full_id in ("STR-V2-0012/S-0585", "STR-V2-0012/S-0613"):
            item = pkg_csv_map[full_id]
            df_csv = pd.read_csv(PKG_5_10_20 / item["csv_file"])
            bars = [{"open": r.open, "high": r.high, "low": r.low, "close": r.close, "time": int(r.time)} for r in df_csv.itertuples()]
            cid = item["contract_id"]
            tf = item["timeframe"]
            direction = item["direction"]
            side = 1 if direction == "long" else -1
            j_idx: Optional[int] = int(df_csv.index[df_csv["is_anchor"] == True][0])
            tick = 0.01 if cid.startswith("mt4:") else r171.tick_for_symbol(cost_table, cid)
            seg_range = None
        else:
            _, _, path = si.resolve_sample_path(full_id)
            d = json.loads(path.read_text(encoding="utf-8"))
            bars = si.load_sample_bars(d, path)
            cid = str(d.get("contract_id"))
            tf = str(d.get("timeframe"))
            direction = str(d.get("direction"))
            side = 1 if direction == "long" else -1
            tick = r171.tick_for_symbol(cost_table, cid)
            times = [int(b["time"]) for b in bars]
            jt = d.get("main_judgment_time") or ov_jt
            if jt is not None:
                j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
                seg_range = None
            else:
                segs = d.get("ma_segments") or []
                ts_lo = min(int(sg["start_time"]) for sg in segs)
                ts_hi = max(int(sg["end_time"]) for sg in segs)
                seg_range = (
                    min(range(len(times)), key=lambda i: abs(times[i] - ts_lo)),
                    min(range(len(times)), key=lambda i: abs(times[i] - ts_hi)),
                )
                j_idx = None

        o, h, l, c = r171.bars_to_arrays(bars)
        pack = r171.precompute_pure_sma_pack(h, l, c)
        f3_raw = r171.scan_f3_pure_sma(o, h, l, c, tick, side, triad_t, "DuckHeadSens", 0, pack)
        f3_variants = {
            "F3_Base": f3_raw,
            "F3_NoOld": filter_f3_events(f3_raw, o, c, pack["sma"][f], pack["sma"][m], pack["sma"][s], require_no_old=True),
            "F3_NoCounterPin": filter_f3_events(f3_raw, o, c, pack["sma"][f], pack["sma"][m], pack["sma"][s], no_counter_pin=True),
            "F3_Clean": filter_f3_events(f3_raw, o, c, pack["sma"][f], pack["sma"][m], pack["sma"][s], require_no_old=True, no_counter_pin=True),
        }
        f4_raw_vs = scan_f4_v2_hoisted(o, h, l, c, tr_f4, shift_p0=True, relax_min_hist=False, drop_mean_vs_s2=False)
        f4_base = scan_f4_v2_hoisted(o, h, l, c, tr_f4, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True)
        f4_clean = scan_f4_v2_hoisted(
            o, h, l, c, tr_f4, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True,
            require_no_old=True, require_bent=True, require_nostril=True,
        )
        f4_variants = {
            "F4v2_RawVS": [e for e in f4_raw_vs["raw_all"] if e["side"] == side],
            "F4v2_Base": [e for e in f4_base["dedup_std"] + f4_base["dedup_shl"] if e["side"] == side],
            "F4v2_Clean": [e for e in f4_clean["dedup_std"] + f4_clean["dedup_shl"] if e["side"] == side],
        }

        row: Dict[str, Any] = {
            "sample_id": full_id,
            "group": grp,
            "triad": f"{f}-{m}-{s}",
            "tf": tf,
            "direction": direction,
            "hits_j0": {},
            "hits_w2": {},
        }
        for name, evs in {**f3_variants, **f4_variants}.items():
            if j_idx is not None:
                offs = [int(e["j"]) - j_idx for e in evs if abs(int(e["j"]) - j_idx) <= 2]
                row["hits_j0"][name] = (0 in offs)
                row["hits_w2"][name] = (len(offs) > 0)
            else:
                i_lo, i_hi = seg_range
                in_seg = [e for e in evs if i_lo <= int(e["j"]) <= i_hi]
                row["hits_j0"][name] = (len(in_seg) > 0)
                row["hits_w2"][name] = (len(in_seg) > 0)
        golden_rows.append(row)

    # Summarize golden sample counts
    golden_summary: Dict[str, Dict[str, Any]] = {}
    for name in ("F3_Base", "F3_NoOld", "F3_NoCounterPin", "F3_Clean", "F4v2_RawVS", "F4v2_Base", "F4v2_Clean"):
        core9 = sum(1 for r in golden_rows if r["group"] == "core_10_20_35" and r["hits_j0"][name])
        all17 = sum(1 for r in golden_rows if r["hits_j0"][name])
        all17_w2 = sum(1 for r in golden_rows if r["hits_w2"][name])
        missed = [r["sample_id"] for r in golden_rows if not r["hits_j0"][name]]
        golden_summary[name] = {"core9_j0": core9, "all17_j0": all17, "all17_w2": all17_w2, "missed_j0": missed}

    # Audit 72 reviewed cards (R3_170 + R2_169 + R1_166 + R165_OOS)
    with open(R171_DIR / "results.json", encoding="utf-8") as fp:
        res171 = json.load(fp)
    p1 = res171["p1_anatomy_and_recall"]
    tr10 = F4V2.DuckHeadTriad(10, 20, 35)
    audit_models = (
        "F3_Base", "F3_NoOld", "F3_NoCounterPin", "F3_Clean",
        "F4v2_RawVS", "F4v2_Base", "F4v2_NoOld", "F4v2_Bent", "F4v2_Nostril", "F4v2_Clean", "F4v2_Shl",
        "E1_Orig", "E1_Clean",
    )
    cards_totals: Dict[str, Dict[str, int]] = {
        m: {"good_j0": 0, "ng_j0": 0, "ns_j0": 0, "good_w2": 0, "ng_w2": 0, "ns_w2": 0}
        for m in audit_models
    }
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int]]] = {}
    total_by_rating = {"good": 0, "not_good": 0, "not_sure": 0}

    for key in ("r170_round3_20_audit", "r169_round2_20_audit", "r166_round1_20_audit", "r165_blind_audit"):
        rows = p1[key]["rows"] if isinstance(p1[key], dict) else p1[key]
        for row in rows:
            rating = row.get("rating")
            if rating not in total_by_rating:
                continue
            total_by_rating[rating] += 1
            sym = row["symbol"].replace("tianqin:", "")
            tf = row["tf"]
            direction = row["direction"]
            side = 1 if direction == "long" else -1
            m_ts = re.search(r"_(\d{9,11})_(long|short)$", row["card_id"])
            ts = int(m_ts.group(1))
            ck = (sym, tf)
            if ck not in bars_cache:
                bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
                bars_cache[ck] = (bs, [int(b["time"]) for b in bs])
            bs, times = bars_cache[ck]
            j_idx = min(range(len(times)), key=lambda i: abs(times[i] - ts))
            s0 = max(0, j_idx - 220)
            s1 = min(len(bs), j_idx + 4)
            sub = bs[s0:s1]
            sub_j = j_idx - s0
            o, h, l, c = r171.bars_to_arrays(sub)
            tick = r171.tick_for_symbol(cost_table, f"tianqin:{sym}")
            pk = r171.precompute_pure_sma_pack(h, l, c)
            f3_b = r171.scan_f3_pure_sma(o, h, l, c, tick, side, (10, 20, 35), "DuckHeadSens", 0, pk)
            f3_no = filter_f3_events(f3_b, o, c, pk["sma"][10], pk["sma"][20], pk["sma"][35], require_no_old=True)
            f3_np = filter_f3_events(f3_b, o, c, pk["sma"][10], pk["sma"][20], pk["sma"][35], no_counter_pin=True)
            f3_cl = filter_f3_events(f3_b, o, c, pk["sma"][10], pk["sma"][20], pk["sma"][35], require_no_old=True, no_counter_pin=True)

            f4_raw = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=False, drop_mean_vs_s2=False)
            f4_b = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True)
            f4_no = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True)
            f4_bt = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_bent=True)
            f4_ns = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_nostril=True)
            f4_cl = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True)

            m_map = {
                "F3_Base": f3_b,
                "F3_NoOld": f3_no,
                "F3_NoCounterPin": f3_np,
                "F3_Clean": f3_cl,
                "F4v2_RawVS": [e for e in f4_raw["raw_all"] if e["side"] == side],
                "F4v2_Base": [e for e in f4_b["dedup_std"] if e["side"] == side],
                "F4v2_NoOld": [e for e in f4_no["dedup_std"] if e["side"] == side],
                "F4v2_Bent": [e for e in f4_bt["dedup_std"] if e["side"] == side],
                "F4v2_Nostril": [e for e in f4_ns["dedup_std"] if e["side"] == side],
                "F4v2_Clean": [e for e in f4_cl["dedup_std"] if e["side"] == side],
                "F4v2_Shl": [e for e in f4_b["dedup_shl"] if e["side"] == side],
                "E1_Orig": build_causal_consensus(f3_b, [e for e in f4_b["dedup_std"] if e["side"] == side]),
                "E1_Clean": build_causal_consensus(f3_cl, [e for e in f4_cl["dedup_std"] if e["side"] == side]),
            }
            rk = "good" if rating == "good" else ("ng" if rating == "not_good" else "ns")
            for mn, evs in m_map.items():
                js = {int(e["j"]) for e in evs}
                if sub_j in js:
                    cards_totals[mn][f"{rk}_j0"] += 1
                if any((sub_j + off) in js for off in (-2, -1, 0, 1, 2)):
                    cards_totals[mn][f"{rk}_w2"] += 1

    return {
        "golden_summary": golden_summary,
        "golden_rows": golden_rows,
        "cards_total_by_rating": total_by_rating,
        "cards_audit": cards_totals,
    }


# =====================================================================
# 4. Parallel Design_2025_2026 Full-Market Backtest (15 x 9)
# =====================================================================
def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    root = sym.split("@")[-1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])
    tr10 = F4V2.DuckHeadTriad(10, 20, 35)

    records_by_model: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS}
    rs_by_model_tf: Dict[str, Dict[str, Dict[int, List[Dict[str, Any]]]]] = {
        m: {} for m in MODELS
    }
    bars_by_tf_cnt: Dict[str, int] = {}
    resonance_stats = {"n_5": 0, "n_10": 0, "n_20": 0, "ov_5_10": 0, "ov_10_20": 0, "ov_5_20": 0, "ov_all3": 0}

    for tf in ALL_TFS:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bars) < 120:
            bars_by_tf_cnt[tf] = 0
            continue
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
        if d0 is None:
            bars_by_tf_cnt[tf] = 0
            continue
        bars_by_tf_cnt[tf] = int(len(bars) - d0)

        o, h, l, c = r171.bars_to_arrays(bars)
        pack = r171.precompute_pure_sma_pack(h, l, c)
        atr_arr = pack["atr"]
        prep_canon = core.prepare_series(bars, include_long_mas=True)
        ch = r172.r147.r123.prepare_chart_arrays(bars)
        r172.r147.r131._ensure_ma3(ch)
        dummy_false = np.zeros(len(bars), dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

        # Scan F3 across 3 scales
        f3_10_b = r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (10, 20, 35), "DuckHeadSens", d0, pack) + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (10, 20, 35), "DuckHeadSens", d0, pack)
        f3_10_no = filter_f3_events(f3_10_b, o, c, pack["sma"][10], pack["sma"][20], pack["sma"][35], require_no_old=True)
        f3_10_np = filter_f3_events(f3_10_b, o, c, pack["sma"][10], pack["sma"][20], pack["sma"][35], no_counter_pin=True)
        f3_10_cl = filter_f3_events(f3_10_b, o, c, pack["sma"][10], pack["sma"][20], pack["sma"][35], require_no_old=True, no_counter_pin=True)

        f3_5_b = r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (5, 10, 20), "DuckHeadSens", d0, pack) + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (5, 10, 20), "DuckHeadSens", d0, pack)
        f3_5_cl = filter_f3_events(f3_5_b, o, c, pack["sma"][5], pack["sma"][10], pack["sma"][20], require_no_old=True, no_counter_pin=True)

        f3_20_b = r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (20, 35, 60), "DuckHeadSens", d0, pack) + r171.scan_f3_pure_sma(o, h, l, c, tick, -1, (20, 35, 60), "DuckHeadSens", d0, pack)
        f3_20_cl = filter_f3_events(f3_20_b, o, c, pack["sma"][20], pack["sma"][35], pack["sma"][60], require_no_old=True, no_counter_pin=True)

        # Multi-triad resonance overlap count (on Focus TFs)
        if tf in FOCUS_TFS:
            s5 = {(int(e["j"]), int(e["side"])) for e in f3_5_b}
            s10 = {(int(e["j"]), int(e["side"])) for e in f3_10_b}
            s20 = {(int(e["j"]), int(e["side"])) for e in f3_20_b}
            resonance_stats["n_5"] += len(s5)
            resonance_stats["n_10"] += len(s10)
            resonance_stats["n_20"] += len(s20)
            for j, sd in s10:
                h5 = any((j + off, sd) in s5 for off in (-2, -1, 0, 1, 2))
                h20 = any((j + off, sd) in s20 for off in (-2, -1, 0, 1, 2))
                if h5:
                    resonance_stats["ov_5_10"] += 1
                if h20:
                    resonance_stats["ov_10_20"] += 1
                if h5 and h20:
                    resonance_stats["ov_all3"] += 1
            for j, sd in s5:
                if any((j + off, sd) in s20 for off in (-2, -1, 0, 1, 2)):
                    resonance_stats["ov_5_20"] += 1

        # Scan F4_v2 variants on (10, 20, 35)
        f4_b_all = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True)
        f4_no_all = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True)
        f4_bt_all = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_bent=True)
        f4_ns_all = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_nostril=True)
        f4_cl_all = scan_f4_v2_hoisted(o, h, l, c, tr10, shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True)

        f4_b = [e for e in f4_b_all["dedup_std"] if int(e["j"]) >= d0]
        f4_no = [e for e in f4_no_all["dedup_std"] if int(e["j"]) >= d0]
        f4_bt = [e for e in f4_bt_all["dedup_std"] if int(e["j"]) >= d0]
        f4_ns = [e for e in f4_ns_all["dedup_std"] if int(e["j"]) >= d0]
        f4_cl = [e for e in f4_cl_all["dedup_std"] if int(e["j"]) >= d0]
        f4_shl = [e for e in f4_b_all["dedup_shl"] if int(e["j"]) >= d0]

        # Note: for consensus, pass full f4 std (including j >= d0-2)
        e1_orig = build_causal_consensus(f3_10_b, f4_b_all["dedup_std"])
        e1_clean = build_causal_consensus(f3_10_cl, f4_cl_all["dedup_std"])

        evs_map: Dict[str, List[Dict[str, Any]]] = {
            "F3_Base": f3_10_b,
            "F3_NoOld": f3_10_no,
            "F3_NoCounterPin": f3_10_np,
            "F3_Clean": f3_10_cl,
            "F4v2_Base": f4_b,
            "F4v2_NoOld": f4_no,
            "F4v2_Bent": f4_bt,
            "F4v2_Nostril": f4_ns,
            "F4v2_Clean": f4_cl,
            "F4v2_Shl": f4_shl,
            "E1_Orig": e1_orig,
            "E1_Clean": e1_clean,
            "F3_5_10_20_Base": f3_5_b,
            "F3_5_10_20_Clean": f3_5_cl,
            "F3_20_35_60_Base": f3_20_b,
            "F3_20_35_60_Clean": f3_20_cl,
        }

        # Simulate all model signals
        for mname, evs in evs_map.items():
            evs_sorted = sorted(evs, key=lambda x: (int(x["j"]), int(x["side"])))
            for e in evs_sorted:
                j = int(e["j"])
                if j >= len(bars) - 1:
                    continue
                side = int(e["side"])
                t_pk = int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, side, tick)
                stop_ticks = risk / tick
                exits_out = r172.simulate_all_exits_cached(
                    sim_cache, bars, o, h, l, c, atr_arr, ch, prep_canon,
                    times_c, dummy_false, tf, cost_info, j, side, sl_eff, risk,
                    include_h5_h10=False,
                )
                rv = r171.classify_river_state(pack["sma"], j, side)
                records_by_model[mname].append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": side,
                    "entry_ts": int(times_open[j]),
                    "entry_close_ts": int(times_c[j]),
                    "stop_ticks": float(stop_ticks),
                    "non_cr": (rv != "CounterRiver"),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {ek: exits_out[ek] for ek in EXITS},
                })

        # 20-seed matched random RS for key models (only for Focus TFs to keep runtime crisp & fast)
        if tf in FOCUS_TFS:
            valid_lo = max(d0, 70)
            valid_hi = len(bars) - 2
            if valid_hi > valid_lo:
                for mname in ("F3_Base", "F3_Clean", "F4v2_Base", "F4v2_Clean", "F4v2_Shl", "E1_Orig", "E1_Clean", "F3_5_10_20_Base", "F3_5_10_20_Clean", "F3_20_35_60_Base", "F3_20_35_60_Clean"):
                    u_recs = [r for r in records_by_model[mname] if r["tf"] == tf and r["stop_ticks"] >= 8.0]
                    n_u = len(u_recs)
                    if n_u == 0:
                        continue
                    risk_pool = [r["stop_ticks"] * tick for r in u_recs]
                    side_pool = [r["side"] for r in u_recs]
                    rs_by_model_tf[mname][tf] = {}
                    for seed_i in range(20):
                        h_seed = int(hashlib.md5(f"r173|{sym}|{tf}|{mname}|{seed_i}".encode()).hexdigest()[:8], 16)
                        rng = np.random.default_rng(h_seed)
                        js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                        r_list = []
                        for k_i, jr in enumerate(js):
                            sr = side_pool[k_i]
                            rk = risk_pool[k_i]
                            sl_r = float(c[jr] - rk) if sr == 1 else float(c[jr] + rk)
                            ex_r = r172.simulate_all_exits_cached(
                                sim_cache, bars, o, h, l, c, atr_arr, ch, prep_canon,
                                times_c, dummy_false, tf, cost_info, jr, sr, sl_r, rk,
                                include_h5_h10=False,
                            )
                            r_list.append({
                                "sym": sym,
                                "tf": tf,
                                "j": jr,
                                "side": sr,
                                "entry_ts": int(times_open[jr]),
                                "entry_close_ts": int(times_c[jr]),
                                "exits": {ek: ex_r[ek] for ek in EXITS},
                            })
                        rs_by_model_tf[mname][tf][seed_i] = r_list

    return {
        "sym": sym,
        "bars_by_tf_cnt": bars_by_tf_cnt,
        "records_by_model": records_by_model,
        "rs_by_model_tf": rs_by_model_tf,
        "resonance_stats": resonance_stats,
    }


def _summarize_trades(
    trades: Sequence[Dict[str, Any]],
    exit_key: str,
    total_bars: int,
) -> Dict[str, Any]:
    # Per-(sym, tf) streaming K=1
    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in trades:
        by_st.setdefault((r["sym"], r["tf"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for st_list in by_st.values():
        st_list.sort(key=lambda x: (x["entry_close_ts"], x["side"]))
        kept.extend(r172._k1_filter_single_tf(st_list, exit_key))
    kept.sort(key=lambda x: (x["entry_close_ts"], x["sym"], x["tf"]))
    n = len(kept)
    if n == 0:
        return {"n": 0, "gross_avg": 0.0, "d57_sum": 0.0, "t2_sum": 0.0, "t2_avg": 0.0, "win_rate": 0.0, "dd_2t": 0.0, "h1_n": 0, "h1_avg": 0.0, "h2_n": 0, "h2_avg": 0.0}
    v_g = [float(r["exits"][exit_key]["gross_r"]) for r in kept]
    v_d = [float(r["exits"][exit_key]["net_d57_r"]) for r in kept]
    v_2 = [float(r["exits"][exit_key]["net_2t_r"]) for r in kept]
    eq = 0.0
    pk = 0.0
    dd = 0.0
    for x in v_2:
        eq += x
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    h1 = [float(r["exits"][exit_key]["net_2t_r"]) for r in kept if r["year_bucket"] == "H1_2025"]
    h2 = [float(r["exits"][exit_key]["net_2t_r"]) for r in kept if r["year_bucket"] == "H2_2026"]
    return {
        "n": n,
        "gross_avg": round(float(np.mean(v_g)), 4),
        "d57_sum": round(float(np.sum(v_d)), 2),
        "d57_avg": round(float(np.mean(v_d)), 4),
        "t2_sum": round(float(np.sum(v_2)), 2),
        "t2_avg": round(float(np.mean(v_2)), 4),
        "win_rate": round(100.0 * sum(1 for x in v_2 if x > 0) / n, 1),
        "dd_2t": round(float(dd), 2),
        "r_per_100b": round(100.0 * float(np.sum(v_2)) / max(total_bars, 1), 4),
        "h1_n": len(h1),
        "h1_avg": round(float(np.mean(h1)), 4) if h1 else 0.0,
        "h2_n": len(h2),
        "h2_avg": round(float(np.mean(h2)), 4) if h2 else 0.0,
        "kept_2t_items": [(r["sym"], int(r["entry_close_ts"] // 86400), float(r["exits"][exit_key]["net_2t_r"])) for r in kept],
    }


def _summarize_rs(
    rs_all: Dict[Tuple[str, str], Dict[int, List[Dict[str, Any]]]],
    exit_key: str,
    strat_avg_2t: float,
    strat_items: Sequence[Tuple[str, int, float]],
) -> Dict[str, Any]:
    if not rs_all:
        return {"rs_avg_2t": None, "delta_2t": None, "z": None, "win_seeds": None}
    seed_avgs = []
    for seed_i in range(20):
        vals = []
        for (sym, tf), sd in rs_all.items():
            lst = sd.get(seed_i, [])
            if not lst:
                continue
            kept = r172._k1_filter_single_tf(lst, exit_key)
            vals.extend(float(r["exits"][exit_key]["net_2t_r"]) for r in kept)
        seed_avgs.append(float(np.mean(vals)) if vals else 0.0)
    rs_mean = float(np.mean(seed_avgs))
    delta = strat_avg_2t - rs_mean
    se = r172._cluster_se_vals(strat_items, strat_avg_2t) if strat_items else 0.0
    z = (delta / se) if se > 1e-9 else 0.0
    wins = sum(1 for a in seed_avgs if strat_avg_2t > a)
    return {
        "rs_avg_2t": round(rs_mean, 4),
        "delta_2t": round(delta, 4),
        "z": round(float(z), 2),
        "win_seeds": f"{wins}/20",
    }


def main() -> None:
    t_start = time.time()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    cost_table = r172.r147.r123.load_full_cost_table()

    print("[Run 173] Step 1: Running P0 checks...", flush=True)
    p0 = run_p0_checks(cost_table)
    print(f"[Run 173] P0 PASS: bit_exact={p0['f4_v2_bit_exact']}, mirror_checked={p0['mirror_signals_checked']}, core_v1_ok={p0['core_v1_tests_ok']}", flush=True)

    print("[Run 173] Step 2: Running 17 golden samples & 72 reviewed cards audit...", flush=True)
    p1_audit = run_samples_and_cards_audit(cost_table)
    for k, v in p1_audit["golden_summary"].items():
        print(f"   Golden {k:16s}: core9={v['core9_j0']}/9, all17={v['all17_j0']}/17 (w2={v['all17_w2']}/17)", flush=True)

    print("[Run 173] Step 3: Parallel Design_2025_2026 scan across 15 symbols x 9 TFs...", flush=True)
    syms = list(r172.UNIVERSE_15)
    all_recs: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS}
    all_rs: Dict[str, Dict[Tuple[str, str], Dict[int, List[Dict[str, Any]]]]] = {m: {} for m in MODELS}
    tf_bars_total: Dict[str, int] = {tf: 0 for tf in ALL_TFS}
    res_total = {"n_5": 0, "n_10": 0, "n_20": 0, "ov_5_10": 0, "ov_10_20": 0, "ov_5_20": 0, "ov_all3": 0}

    max_workers = min(8, os.cpu_count() or 4)
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as ex:
        for res in ex.map(_process_symbol_worker, [(s, cost_table) for s in syms]):
            sym = res["sym"]
            for tf, cnt in res["bars_by_tf_cnt"].items():
                tf_bars_total[tf] += cnt
            for m in MODELS:
                all_recs[m].extend(res["records_by_model"][m])
                for tf, sd in res["rs_by_model_tf"][m].items():
                    all_rs[m][(sym, tf)] = sd
            for rk in res_total:
                res_total[rk] += res["resonance_stats"][rk]

    focus_bars = sum(tf_bars_total[tf] for tf in FOCUS_TFS)
    macro_bars = sum(tf_bars_total[tf] for tf in MACRO_TFS)

    # Aggregate scopes
    summary_focus_ug2: Dict[str, Dict[str, Any]] = {}
    summary_focus_noncr: Dict[str, Dict[str, Any]] = {}
    summary_macro_ug2: Dict[str, Dict[str, Any]] = {}

    for m in MODELS:
        recs = all_recs[m]
        f_ug2 = [r for r in recs if r["tf"] in FOCUS_TFS and r["stop_ticks"] >= 8.0]
        f_ncr = [r for r in f_ug2 if r["non_cr"]]
        mac_ug2 = [r for r in recs if r["tf"] in MACRO_TFS and r["stop_ticks"] >= 8.0]

        summary_focus_ug2[m] = {}
        summary_focus_noncr[m] = {}
        summary_macro_ug2[m] = {}

        for ek in EXITS:
            s_f = _summarize_trades(f_ug2, ek, focus_bars)
            rs_stat = _summarize_rs(all_rs[m], ek, s_f["t2_avg"], s_f.pop("kept_2t_items", []))
            s_f.update(rs_stat)
            summary_focus_ug2[m][ek] = s_f

            s_n = _summarize_trades(f_ncr, ek, focus_bars)
            s_n.pop("kept_2t_items", None)
            summary_focus_noncr[m][ek] = s_n

            s_m = _summarize_trades(mac_ug2, ek, macro_bars)
            s_m.pop("kept_2t_items", None)
            summary_macro_ug2[m][ek] = s_m

    script_sha12 = hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()[:12]
    elapsed = round(time.time() - t_start, 2)
    out = {
        "run_id": 173,
        "run_dir": str(RUN_DIR.relative_to(ROOT)),
        "script": pathlib.Path(__file__).name,
        "script_sha12": script_sha12,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "total_bars_by_tf": tf_bars_total,
        "focus_bars": focus_bars,
        "macro_bars": macro_bars,
        "p0_checks": p0,
        "p1_samples_and_cards": p1_audit,
        "multi_triad_resonance": res_total,
        "focus_ug2": summary_focus_ug2,
        "focus_noncr_ug2": summary_focus_noncr,
        "macro_ug2": summary_macro_ug2,
    }
    res_path = RUN_DIR / "results.json"
    res_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 173] DONE in {elapsed}s -> {res_path}", flush=True)


if __name__ == "__main__":
    main()
