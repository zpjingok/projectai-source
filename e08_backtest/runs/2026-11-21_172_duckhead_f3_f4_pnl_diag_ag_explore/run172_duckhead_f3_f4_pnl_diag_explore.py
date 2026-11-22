#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 172 (explore · Design_2025_2026 ONLY):
  Parallel Full-Market Fixed-Exit Empirical Diagnostic & Winner-vs-Loser Morphological Attribution
  for F3_DuckHead_v4 (Run 171 M1_DuckHeadSens_SMA) vs F4_DuckHead_Kinematics (STD / SHL / ATR1)
  and Consensus (E1 causal [-2..0], E2 diagnostic [-2..+2]).

Hard Constraints (Zero Exceptions):
  - Strictly Design_2025_2026 ONLY:
      DESIGN_START = "2025-01-01T00:00:00+08:00"
      DATA_CUTOFF  = "2026-11-20T02:00:00+08:00"
      Val_Look_Count_Increment = 0
      MT4_Look_Count_Increment = 0
  - All 15 KQ.i@* domestic symbols x All 9 native TFs (5m..2d), primary focus 5m~120m + 240m~2d.
  - Unified structural stop: sl_p = extreme(t_pk..j) -/+ 1 tick, risk = max(side*(C[j]-sl_p), 2*tick).
  - Fixed exit rulers: H3_Fixed (+ H5/H10 decay curve), H3_WithSL, Wait3R (r147), StepBE (r147),
    Wait3R_No48 (r156 true no-48-bar D-72), StepBE_No48 (r156), X-0 (core_v1 X2_stag48_unlim_runner).
  - 20-seed matched same-gate random baseline (RS), per-TF independent K=1 streaming accounts,
    D-70 three-bucket attribution (BigTrend >=3R / Swing 0~3R / Chop <0R),
    and 24+ causal entry-time features tested with H1_2025 vs H2_2026 anti-overfitting split.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time
import warnings
import zlib
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
LIVE_MONITOR_DIR = PROJECT_ROOT / "live_monitor"
MR_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN155_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore"
)
RUN156_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity"
)
RUN171_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_171_ma102035_duckhead_r4_ag_explore"
)
F4_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "6768bb7c-30b1-4bb5-b79e-407e41b6ca36"
    / "f4_duckhead_pure_sma_bundle"
)

for _p in (
    PROJECT_ROOT,
    RESEARCH_UI_DIR,
    LIVE_MONITOR_DIR,
    MR_DIR,
    RUN147_DIR,
    RUN155_DIR,
    RUN156_DIR,
    RUN171_DIR,
    F4_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import f4_duckhead_pure_sma as f4  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run155_zc510_river_orbit_ablation_explore as r155  # noqa: E402
import run156_zc510_val_pre2025_closed_validation as r156  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = int(core.epoch_shanghai_wall_clock(DATA_CUTOFF))
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = int(core.epoch_shanghai_wall_clock(DESIGN_START))
H2_2026_START = "2026-01-01T00:00:00+08:00"
H2_2026_TS = int(core.epoch_shanghai_wall_clock(H2_2026_START))

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
FOCUS_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m")
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
PRIMARY_TRIAD: Tuple[int, int, int] = (10, 20, 35)
F4_TRIAD = f4.DuckHeadTriad(10, 20, 35)

UNIVERSE_15: Tuple[str, ...] = tuple(f"KQ.i@{code}" for code, _, _ in core.UNIVERSE_INSTRUMENTS)
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}
ROOT_TO_SECTOR: Dict[str, str] = {code: sec for code, _, sec in core.UNIVERSE_INSTRUMENTS}

INIT_EQUITY_RMB = 1_000_000.0
ONE_R_RMB = 5_000.0
RISK_PCT_PER_TRADE = ONE_R_RMB / INIT_EQUITY_RMB
N_RS_SEEDS = 20

MODELS_ALL: Tuple[str, ...] = (
    "A_F3_v4",
    "B_F4_Std_Dedup",
    "C_F4_Shl_Dedup",
    "D_F4_Std_ATR1",
    "E1_Consensus_Causal",
    "E2_Consensus_Diag",
)
RS_MODELS: Tuple[str, ...] = (
    "A_F3_v4",
    "B_F4_Std_Dedup",
    "C_F4_Shl_Dedup",
    "D_F4_Std_ATR1",
    "E1_Consensus_Causal",
)
EXIT_KEYS_ALL: Tuple[str, ...] = (
    "H3_Fixed",
    "H5_Fixed",
    "H10_Fixed",
    "H3_WithSL",
    "Wait3R",
    "StepBE",
    "Wait3R_No48",
    "StepBE_No48",
    "X-0",
)
EXIT_KEYS_RS: Tuple[str, ...] = (
    "H3_Fixed",
    "H3_WithSL",
    "Wait3R",
    "StepBE",
    "Wait3R_No48",
    "StepBE_No48",
    "X-0",
)
GATE_SCOPES: Tuple[str, ...] = ("All", "U_Gate2", "NonCR_UGate2")


# =====================================================================
# 1. Hoisted O(N) F4 Pure-SMA Scanner (Bit-Exact + Causal Dedup + Affine Mirror Safe)
# =====================================================================
def scan_f4_hoisted(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    triad: f4.DuckHeadTriad = F4_TRIAD,
    *,
    shift_p0: bool = True,
) -> Dict[str, Any]:
    """
    Hoisted O(N) version of `f4_duckhead_pure_sma.scan_series(mode='both')`.
    Eliminates per-bar O(N) array allocations while preserving bit-exact logic.
    When `shift_p0=True`, subtracts causal origin `p0 = float(c[0])` so affine
    reflection `M - price` becomes exact sign negation `-(c - p0)` with 0 IEEE-754 drift.
    Also applies causal first-bar-per-(direction, regime, t_pk) deduplication.
    """
    n = len(c)
    if n == 0:
        return {"raw_all": [], "dedup_std": [], "dedup_shl": [], "raw_std_cnt": 0, "raw_shl_cnt": 0}

    if shift_p0:
        p0 = float(c[0])
        o_u, h_u, l_u, c_u = o - p0, h - p0, l - p0, c - p0
    else:
        o_u, h_u, l_u, c_u = o, h, l, c

    kin = f4.compute_sma_kinematics(c_u, triad)
    U, F, M, S = kin["U"], kin["F"], kin["M"], kin["S"]
    aS_raw = kin["aS"]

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
    last_raw_t_std: Dict[str, int] = {"long": -999, "short": -999}
    last_raw_t_shl: Dict[str, int] = {"long": -999, "short": -999}

    raw_std_cnt = 0
    raw_shl_cnt = 0
    std_same_tpk_dup = 0
    std_consec_1bar = 0
    shl_same_tpk_dup = 0
    shl_consec_1bar = 0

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
                t3_pin = f4._is_pin_bar(float(o_u[t]), float(h_u[t]), float(l_u[t]), float(c_u[t]), d) and (vF[t] > vF[t - 1])
                if t1_fast or t2_cross or t3_pin:
                    pk_lo = max(triad.n_s, t - triad.s2_std_max_bars)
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
                            t_start = f4._locate_stage1_onset(t_pk, g_fm, dg_fm, triad)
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
                                        if (
                                            vf_s1_peak > 0
                                            and vf_s2_min * 2 < vf_s1_peak
                                            and float(np.min(g_uf[t_pk + 1 : t + 1])) < g_uf[t_pk]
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
                                                    if g_ms[t] > g_ms[t_pk]:
                                                        mean_vs_s1 = float(np.mean(vS[t_start + 1 : t_pk + 1]))
                                                        mean_vs_s2 = float(np.mean(vS[t_pk + 1 : t + 1]))
                                                        if mean_vs_s2 > mean_vs_s1 and vS[t] > mean_vs_s1:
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
                                                                "trig_tags": tags,
                                                                "is_same_tpk_dup": (t_pk in seen_tpk_std[direction]),
                                                                "is_consec_1bar": (last_raw_t_std[direction] == t - 1),
                                                            }
                                                            raw_all.append(rec)
                                                            raw_std_cnt += 1
                                                            if rec["is_same_tpk_dup"]:
                                                                std_same_tpk_dup += 1
                                                            if rec["is_consec_1bar"]:
                                                                std_consec_1bar += 1
                                                            last_raw_t_std[direction] = t
                                                            if not rec["is_same_tpk_dup"]:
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
                pk_lo = max(triad.n_s, t - triad.s2_shallow_max_bars)
                pk_hi = t - triad.s2_shallow_min_bars
                if pk_hi >= pk_lo:
                    t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
                    s2_len = t - t_pk
                    if triad.s2_shallow_min_bars <= s2_len <= triad.s2_shallow_max_bars and g_fm[t_pk] > 0:
                        t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
                        if g_fm[t_tr] < g_fm[t_pk]:
                            gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
                            if 0.0 < gap_retrace and gap_retrace * 3 < 1.0:
                                t_start = f4._locate_stage1_onset(t_pk, g_fm, dg_fm, triad)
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
                                                if g_ms[t] * 2 >= g_fm[t_pk] and g_ms[t] > g_ms[t_pk]:
                                                    vm_s1 = vM[t_start + 1 : t_pk + 1]
                                                    vm_s2 = vM[t_pk + 1 : t + 1]
                                                    if np.all(vm_s2 > 0):
                                                        mean_vm_s1 = float(np.mean(vm_s1))
                                                        mean_vm_s2 = float(np.mean(vm_s2))
                                                        if mean_vm_s1 > 0 and mean_vm_s2 >= mean_vm_s1:
                                                            mean_vs_s1 = float(np.mean(vS[t_start + 1 : t_pk + 1]))
                                                            if vS[t] > mean_vs_s1:
                                                                tags = ["T_TripleAccelResonance", "T_UltraFastReclaim"]
                                                                if f4._is_pin_bar(float(o_u[t]), float(h_u[t]), float(l_u[t]), float(c_u[t]), d):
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
                                                                    "is_same_tpk_dup": (t_pk in seen_tpk_shl[direction]),
                                                                    "is_consec_1bar": (last_raw_t_shl[direction] == t - 1),
                                                                }
                                                                raw_all.append(rec)
                                                                raw_shl_cnt += 1
                                                                if rec["is_same_tpk_dup"]:
                                                                    shl_same_tpk_dup += 1
                                                                if rec["is_consec_1bar"]:
                                                                    shl_consec_1bar += 1
                                                                last_raw_t_shl[direction] = t
                                                                if not rec["is_same_tpk_dup"]:
                                                                    seen_tpk_shl[direction].add(t_pk)
                                                                    dedup_shl.append(rec)

    return {
        "raw_all": raw_all,
        "dedup_std": dedup_std,
        "dedup_shl": dedup_shl,
        "raw_std_cnt": raw_std_cnt,
        "raw_shl_cnt": raw_shl_cnt,
        "std_same_tpk_dup": std_same_tpk_dup,
        "std_consec_1bar": std_consec_1bar,
        "shl_same_tpk_dup": shl_same_tpk_dup,
        "shl_consec_1bar": shl_consec_1bar,
    }


# =====================================================================
# 2. Unified Structural Stop & Fixed-Exit Simulators (Strict Causal + Affine Mirror Safe)
# =====================================================================
def compute_unified_stop(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, t_pk: int, j: int, side: int, tick: float
) -> Tuple[float, float]:
    """Unified structural pullback stop: extreme(t_pk..j) -/+ 1 tick, risk = max(side*(C[j]-sl), 2*tick)."""
    cj = float(c[j])
    if side == 1:
        pb_ext = float(np.min(l[t_pk : j + 1]))
        sl_raw = pb_ext - tick
        risk = max(cj - sl_raw, 2.0 * tick)
        sl_eff = cj - risk
    else:
        pb_ext = float(np.max(h[t_pk : j + 1]))
        sl_raw = pb_ext + tick
        risk = max(sl_raw - cj, 2.0 * tick)
        sl_eff = cj + risk
    return float(sl_eff), float(risk)


def _d57_cost_price(cost_info: Dict[str, float], ts_e: int, ts_x: int) -> float:
    d_e = dt.datetime.fromtimestamp(int(ts_e), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(ts_x), tz=dt.timezone.utc).date()
    return float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])


def sim_fixed_horizon(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    j_entry: int,
    horizon: int,
    side: int,
    risk: float,
    atr_j: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Any]:
    """Pure H-bar close-to-close exit (no stop loss). Reports R AND ATR multiples."""
    n = len(c)
    exit_i = min(j_entry + horizon, n - 1)
    entry_p = float(c[j_entry])
    exit_p = float(c[exit_i])
    r_denom = max(float(risk), float(cost_info["tick"]))
    at_denom = max(float(atr_j), float(cost_info["tick"]))

    best_fav = 0.0
    if exit_i > j_entry:
        if side == 1:
            best_fav = max(0.0, float(np.max(h[j_entry + 1 : exit_i + 1])) - entry_p)
        else:
            best_fav = max(0.0, entry_p - float(np.min(l[j_entry + 1 : exit_i + 1])))

    gross_pts = side * (exit_p - entry_p)
    c1 = float(cost_info["pure_1t_price"])
    c2 = float(cost_info["pure_2t_price"])
    cd = _d57_cost_price(cost_info, int(times_c[j_entry]), int(times_c[exit_i]))
    return {
        "exit_idx": int(exit_i),
        "exit_close_ts": int(times_c[exit_i]),
        "breakeven_idx": None,
        "breakeven_close_ts": None,
        "bars_held": int(exit_i - j_entry),
        "exit_reason": f"h{horizon}_fixed" if exit_i == j_entry + horizon else "end_horizon",
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_pts / r_denom),
        "net_1t_r": float((gross_pts - c1) / r_denom),
        "net_2t_r": float((gross_pts - c2) / r_denom),
        "net_d57_r": float((gross_pts - cd) / r_denom),
        "gross_atr": float(gross_pts / at_denom),
        "net_2t_atr": float((gross_pts - c2) / at_denom),
        "net_d57_atr": float((gross_pts - cd) / at_denom),
    }


def sim_h3_with_sl(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Any]:
    """3-bar fixed exit with initial structural stop active during j+1..j+3 (causal sl_gap / sl_normal)."""
    n = len(c)
    end_i = min(j_entry + 3, n - 1)
    entry_p = float(c[j_entry])
    r_denom = max(float(risk), float(cost_info["tick"]))
    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    reason = "end_horizon"

    for cur_i in range(j_entry + 1, end_i + 1):
        om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        if (side == 1 and om <= sl_eff) or (side == -1 and om >= sl_eff):
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if (side == 1 and lm <= sl_eff) or (side == -1 and hm >= sl_eff):
            final_p, final_i, reason = sl_eff, cur_i, "sl_normal"
            break
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i
        reason = "h3_close" if cur_i == j_entry + 3 else "end_horizon"

    gross_pts = side * (final_p - entry_p)
    c1 = float(cost_info["pure_1t_price"])
    c2 = float(cost_info["pure_2t_price"])
    cd = _d57_cost_price(cost_info, int(times_c[j_entry]), int(times_c[final_i]))
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": None,
        "breakeven_close_ts": None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_pts / r_denom),
        "net_1t_r": float((gross_pts - c1) / r_denom),
        "net_2t_r": float((gross_pts - c2) / r_denom),
        "net_d57_r": float((gross_pts - cd) / r_denom),
    }


def sim_worktype_wrapper(
    ch: Dict[str, Any],
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    dummy_false: np.ndarray,
    exit_mode: str,
) -> Dict[str, Any]:
    """Calls canonical r147.sim_worktype_b_causal (Wait3R / StepBE) or r156 (Wait3R_No48 / StepBE_No48)."""
    max_idx = len(times_c) - 1
    if exit_mode in ("Wait3R", "StepBE"):
        raw = r147.sim_worktype_b_causal(
            ch,
            j_entry,
            max_idx,
            side,
            sl_eff,
            risk,
            cost_info,
            times_c,
            exit_mode=exit_mode,
            danger_mask_side=dummy_false,
            macro_big_mask_side=dummy_false,
        )
    else:
        raw = r156.sim_exit_control_causal(
            ch,
            j_entry,
            max_idx,
            side,
            sl_eff,
            risk,
            cost_info,
            times_c,
            exit_mode=exit_mode,
        )
    r_denom = max(float(raw["risk_pts"]), float(cost_info["tick"]))
    c1_r = float(cost_info["pure_1t_price"]) / r_denom
    return {
        "exit_idx": int(raw["exit_idx"]),
        "exit_close_ts": int(raw["exit_close_ts"]),
        "breakeven_idx": int(raw["breakeven_idx"]) if raw.get("breakeven_idx") is not None else None,
        "breakeven_close_ts": int(raw["breakeven_close_ts"]) if raw.get("breakeven_close_ts") is not None else None,
        "bars_held": int(raw["bars_held"]),
        "exit_reason": str(raw["exit_reason"]),
        "mfe_r": float(raw["mfe_r"]),
        "gross_r": float(raw["gross_r"]),
        "net_1t_r": float(raw["gross_r"] - c1_r),
        "net_2t_r": float(raw["net_2t_r"]),
        "net_d57_r": float(raw["net_d57_r"]),
    }


def sim_x0_wrapper(
    bars: Sequence[Dict[str, Any]],
    prep_canon: Dict[str, Any],
    j_entry: int,
    side: int,
    entry_p: float,
    risk: float,
    tf: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Any]:
    """Calls core.simulate_exit_x2 (X2_stag48_unlim_runner) with strict close timestamps & D-57 cost."""
    tick = float(cost_info["tick"])
    r_denom = max(float(risk), tick)
    tr_in = {
        "side": int(side),
        "entry_idx": int(j_entry),
        "entry_ts": int(bars[j_entry]["time"]),
        "entry_p": float(entry_p),
        "risk": float(r_denom),
        "tick_size": tick,
        "micro_tf": tf,
    }
    res = core.simulate_exit_x2(
        tr_in, prep_canon, bars, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"
    )
    xi = int(res["exit_idx"])
    bi = res.get("breakeven_idx")
    cd = _d57_cost_price(cost_info, int(times_c[j_entry]), int(times_c[xi]))
    gross_r = float(res["ret_r"])
    return {
        "exit_idx": xi,
        "exit_close_ts": int(times_c[xi]),
        "breakeven_idx": int(bi) if bi is not None else None,
        "breakeven_close_ts": int(times_c[int(bi)]) if bi is not None else None,
        "bars_held": int(xi - j_entry),
        "exit_reason": str(res["exit_reason"]),
        "mfe_r": float(res["best_fav_r"]),
        "gross_r": gross_r,
        "net_1t_r": float(res["net_1tick_r"]),
        "net_2t_r": float(res["net_2tick_r"]),
        "net_d57_r": float(gross_r - cd / r_denom),
    }


def simulate_all_exits_cached(
    cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
    bars: Sequence[Dict[str, Any]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr_arr: np.ndarray,
    ch: Dict[str, Any],
    prep_canon: Dict[str, Any],
    times_c: np.ndarray,
    dummy_false: np.ndarray,
    tf: str,
    cost_info: Dict[str, float],
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
    *,
    include_h5_h10: bool = True,
) -> Dict[str, Dict[str, Any]]:
    key = (int(j_entry), int(side), int(round(sl_eff * 10000.0)), int(round(risk * 10000.0)))
    hit = cache.get(key)
    if hit is not None and (not include_h5_h10 or "H5_Fixed" in hit):
        return hit
    aj = float(atr_arr[j_entry]) if np.isfinite(atr_arr[j_entry]) and atr_arr[j_entry] > 0 else float(cost_info["tick"])
    out: Dict[str, Dict[str, Any]] = {}
    out["H3_Fixed"] = sim_fixed_horizon(h, l, c, j_entry, 3, side, risk, aj, cost_info, times_c)
    if include_h5_h10:
        out["H5_Fixed"] = sim_fixed_horizon(h, l, c, j_entry, 5, side, risk, aj, cost_info, times_c)
        out["H10_Fixed"] = sim_fixed_horizon(h, l, c, j_entry, 10, side, risk, aj, cost_info, times_c)
    out["H3_WithSL"] = sim_h3_with_sl(o, h, l, c, j_entry, side, sl_eff, risk, cost_info, times_c)
    for em in ("Wait3R", "StepBE", "Wait3R_No48", "StepBE_No48"):
        out[em] = sim_worktype_wrapper(ch, j_entry, side, sl_eff, risk, cost_info, times_c, dummy_false, em)
    out["X-0"] = sim_x0_wrapper(bars, prep_canon, j_entry, side, float(c[j_entry]), risk, tf, cost_info, times_c)
    cache[key] = out
    return out


# =====================================================================
# 3. 26 Strictly Causal Entry-Time Morphological & Structural Features
# =====================================================================
def extract_causal_entry_features(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    pack: Dict[str, Any],
    prep_canon: Dict[str, Any],
    j: int,
    side: int,
    t_start: int,
    t_pk: int,
    trig_tags: Sequence[str],
    risk: float,
    tick: float,
) -> Dict[str, Any]:
    """Compute ~26 strictly causal entry-time features using ONLY data[:j+1] (identical across F3 & F4)."""
    p0 = float(pack["p0"])
    c0 = c - p0
    o0 = o - p0
    sma = pack["sma"]
    atr = pack["atr"]
    m5, m10, m20, m35 = sma[5], sma[10], sma[20], sma[35]
    aj = float(atr[j])
    aj_safe = aj if (np.isfinite(aj) and aj > 0.0) else tick
    at_pk = float(atr[t_pk]) if (0 <= t_pk < len(atr) and np.isfinite(atr[t_pk]) and atr[t_pk] > 0.0) else aj_safe

    def _v1(p_len: int, idx: int) -> float:
        if idx < p_len:
            return 0.0
        return side * (float(c0[idx]) - float(c0[idx - p_len])) / float(p_len)

    # Background
    river_60_120 = r171.classify_river_state(sma, j, side)
    river_canon = str(core.compute_macro_river_state(prep_canon, j, side)["river_state"])
    g_ms_j = side * (float(m20[j]) - float(m35[j]))
    g_fm_pk = side * (float(m10[t_pk]) - float(m20[t_pk]))
    g_ms_atr = g_ms_j / aj_safe
    g_ms_over_pkg = g_ms_j / max(g_fm_pk, 1e-9)
    stop_atr = risk / aj_safe
    stop_ticks = risk / tick
    atr_ticks = aj_safe / tick

    # Stage 1
    t_s = max(35, min(t_start, t_pk - 1))
    s1_len = max(1, t_pk - t_s)
    pk_g_atr = g_fm_pk / at_pk
    dm_s1_atr = side * (float(m20[t_pk]) - float(m20[t_s])) / aj_safe
    dg_s1_atr = []
    for k in range(t_s, t_pk + 1):
        ak = float(atr[k]) if (np.isfinite(atr[k]) and atr[k] > 0.0) else aj_safe
        dg_s1_atr.append((_v1(10, k) - _v1(20, k)) / ak)
    pk_dg_s1_atr = max(dg_s1_atr) if dg_s1_atr else 0.0
    dg_end_ratio = (dg_s1_atr[-1] / pk_dg_s1_atr) if pk_dg_s1_atr > 1e-12 else 0.0
    g_5_10_s1 = [side * (float(m5[k]) - float(m10[k])) for k in range(t_s, t_pk + 1)]
    t_pk5_lead = (len(g_5_10_s1) - 1) - int(np.argmax(g_5_10_s1)) if g_5_10_s1 else 0

    # Stage 2
    s2_len = max(1, j - t_pk)
    s2_over_s1 = float(s2_len) / float(s1_len)
    g_fm_s2 = [side * (float(m10[k]) - float(m20[k])) for k in range(t_pk + 1, j + 1)]
    min_g_fm_s2 = min(g_fm_s2) if g_fm_s2 else g_fm_pk
    gap_retrace_ratio = (g_fm_pk - min_g_fm_s2) / max(g_fm_pk, 1e-9)
    vf_pre_rng = [_v1(10, k) for k in range(t_pk, j)]
    min_vf_pre = min(vf_pre_rng) if vf_pre_rng else _v1(10, j)
    shallow_s = bool(min_vf_pre > 0.0)
    crossed_ma20 = bool(min_g_fm_s2 <= 0.0)
    min_gu2f_atr = min(side * (float(m5[k]) - float(m10[k])) for k in range(t_s + 1, j + 1)) / aj_safe

    vm_s1_vals = [_v1(20, k) for k in range(t_s + 1, t_pk + 1)]
    vm_s2_vals = [_v1(20, k) for k in range(t_pk + 1, j + 1)]
    mean_vm_s1 = float(np.mean(vm_s1_vals)) if vm_s1_vals else 0.0
    mean_vm_s2 = float(np.mean(vm_s2_vals)) if vm_s2_vals else 0.0
    mean_vm_s2_over_s1 = (mean_vm_s2 / mean_vm_s1) if mean_vm_s1 > 1e-12 else (99.0 if mean_vm_s2 > 0 else 0.0)
    b2_m_atr = r171.quad_b2(side * (m20[t_s : j + 1] - m20[t_s])) / aj_safe

    vs_s1_vals = [_v1(35, k) for k in range(t_s + 1, t_pk + 1)]
    vs_s2_vals = [_v1(35, k) for k in range(t_pk + 1, j + 1)]
    mean_vs_diff_atr = (
        (float(np.mean(vs_s2_vals)) - float(np.mean(vs_s1_vals))) / aj_safe
        if (vs_s1_vals and vs_s2_vals)
        else 0.0
    )

    # Stage 3
    tags_set = set(trig_tags)
    vf_j = _v1(10, j)
    vm_j = _v1(20, j)
    vs_j = _v1(35, j)
    aF_j = vf_j - _v1(10, j - 1)
    aM_j = vm_j - _v1(20, j - 1)
    aS_j = vs_j - _v1(35, j - 1)
    triple_accel = bool(aF_j > 0.0 and aM_j > 0.0 and aS_j > 0.0)
    body_atr = side * (float(c0[j]) - float(o0[j])) / aj_safe
    close_ext_atr = side * (float(c0[j]) - float(m10[j])) / aj_safe
    w1_lo = max(20, t_pk - 2 * 35)
    wave_is_w1 = bool(
        any(
            np.isfinite(m10[k]) and np.isfinite(m20[k]) and side * (float(m10[k]) - float(m20[k])) <= 0.0
            for k in range(w1_lo, t_pk)
        )
    )

    return {
        "river_ma60_120": river_60_120,
        "river_canon_120_300": river_canon,
        "g_ms_atr": round(float(g_ms_atr), 4),
        "g_ms_over_pkg": round(float(g_ms_over_pkg), 4),
        "stop_atr": round(float(stop_atr), 4),
        "stop_ticks": round(float(stop_ticks), 2),
        "atr_ticks": round(float(atr_ticks), 2),
        "s1_len": int(s1_len),
        "pk_g_atr": round(float(pk_g_atr), 4),
        "dm_s1_atr": round(float(dm_s1_atr), 4),
        "dg_end_ratio": round(float(dg_end_ratio), 4),
        "t_pk5_lead": int(t_pk5_lead),
        "s2_len": int(s2_len),
        "s2_over_s1": round(float(s2_over_s1), 4),
        "gap_retrace_ratio": round(float(gap_retrace_ratio), 4),
        "shallow_s": shallow_s,
        "crossed_ma20": crossed_ma20,
        "min_gu2f_atr": round(float(min_gu2f_atr), 4),
        "mean_vm_s2_over_s1": round(float(mean_vm_s2_over_s1), 4),
        "b2_m_atr": round(float(b2_m_atr), 5),
        "mean_vs_diff_atr": round(float(mean_vs_diff_atr), 4),
        "trig_t1": bool("T1_FastResume" in tags_set),
        "trig_t2": bool("T2_VanguardCross" in tags_set),
        "trig_t3_pinbar": bool("T3_PinBar" in tags_set),
        "vf_j_atr": round(float(vf_j / aj_safe), 4),
        "vm_j_atr": round(float(vm_j / aj_safe), 4),
        "vs_j_atr": round(float(vs_j / aj_safe), 4),
        "triple_accel": triple_accel,
        "body_atr": round(float(body_atr), 4),
        "close_ext_atr": round(float(close_ext_atr), 4),
        "wave_is_w1": wave_is_w1,
    }


# =====================================================================
# 4. P0 Hard Self-Checks (All Must Pass With 0 Diffs)
# =====================================================================
def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 4.1 F4 Exact Equivalence on 800 bars of KQ.i@DCE.p 60m
    bars_p60 = r171.load_bars_strict("KQ.i@DCE.p", "60m", CUTOFF_TS)
    bars_800 = bars_p60[-800:]
    o8, h8, l8, c8 = r171.bars_to_arrays(bars_800)
    df_800 = pd.DataFrame({"open": o8, "high": h8, "low": l8, "close": c8})

    t0 = time.time()
    orig_sigs = f4.scan_series(df_800, F4_TRIAD, mode="both")
    orig_sec = round(time.time() - t0, 4)

    t1 = time.time()
    fast_raw = scan_f4_hoisted(o8, h8, l8, c8, F4_TRIAD, shift_p0=False)
    fast_p0 = scan_f4_hoisted(o8, h8, l8, c8, F4_TRIAD, shift_p0=True)
    fast_sec = round((time.time() - t1) / 2.0, 4)

    def _sig_key_orig(s: f4.DuckHeadSignal) -> Tuple[Any, ...]:
        return (int(s.bar_index), s.direction, s.regime, int(s.t_start), int(s.t_mid), int(s.t_pk), int(s.t_tr), tuple(s.trigger_tags))

    def _sig_key_fast(r: Dict[str, Any]) -> Tuple[Any, ...]:
        return (int(r["j"]), r["direction"], r["regime"], int(r["t_start"]), int(r["t_mid"]), int(r["t_pk"]), int(r["t_tr"]), tuple(r["trig_tags"]))

    k_orig = [_sig_key_orig(s) for s in orig_sigs]
    k_fast_raw = [_sig_key_fast(r) for r in fast_raw["raw_all"]]
    k_fast_p0 = [_sig_key_fast(r) for r in fast_p0["raw_all"]]
    f4_exact_raw = k_orig == k_fast_raw
    f4_exact_p0 = k_orig == k_fast_p0
    assert f4_exact_raw and f4_exact_p0, f"F4 equivalence failed: raw={f4_exact_raw}, p0={f4_exact_p0}"

    # 4.2 Causality Truncation Check (30 random truncation points on KQ.i@DCE.p 60m for F3_v4 & F4 dedup)
    o_f, h_f, l_f, c_f = r171.bars_to_arrays(bars_p60)
    ci_p = cost_table["DCE.p"]
    tick_p = float(ci_p["tick"])
    pack_f = r171.precompute_pure_sma_pack(h_f, l_f, c_f)

    f3_full_by_sd = {
        sd: [
            (int(e["j"]), int(e["t_pk"]), round(compute_unified_stop(h_f, l_f, c_f, int(e["t_pk"]), int(e["j"]), sd, tick_p)[0], 6))
            for e in r171.scan_f3_pure_sma(o_f, h_f, l_f, c_f, tick_p, sd, PRIMARY_TRIAD, "DuckHeadSens", 0, pack_f)
        ]
        for sd in (1, -1)
    }
    f4_full = scan_f4_hoisted(o_f, h_f, l_f, c_f, F4_TRIAD, shift_p0=True)
    f4_full_std = [(r["j"], r["side"], r["t_pk"], r["t_start"]) for r in f4_full["dedup_std"]]
    f4_full_shl = [(r["j"], r["side"], r["t_pk"], r["t_start"]) for r in f4_full["dedup_shl"]]

    rng = random.Random(2026112172)
    cuts = sorted(rng.sample(range(200, len(bars_p60) - 5), 30))
    f3_trunc_diffs = 0
    f4_trunc_diffs = 0
    for cut in cuts:
        os_, hs_, ls_, cs_ = o_f[: cut + 1], h_f[: cut + 1], l_f[: cut + 1], c_f[: cut + 1]
        for sd in (1, -1):
            sub_f3 = [
                (int(e["j"]), int(e["t_pk"]), round(compute_unified_stop(hs_, ls_, cs_, int(e["t_pk"]), int(e["j"]), sd, tick_p)[0], 6))
                for e in r171.scan_f3_pure_sma(os_, hs_, ls_, cs_, tick_p, sd, PRIMARY_TRIAD, "DuckHeadSens", 0, None)
            ]
            exp_f3 = [x for x in f3_full_by_sd[sd] if x[0] <= cut]
            if sub_f3 != exp_f3:
                f3_trunc_diffs += 1
        sub_f4 = scan_f4_hoisted(os_, hs_, ls_, cs_, F4_TRIAD, shift_p0=True)
        sub_std = [(r["j"], r["side"], r["t_pk"], r["t_start"]) for r in sub_f4["dedup_std"]]
        sub_shl = [(r["j"], r["side"], r["t_pk"], r["t_start"]) for r in sub_f4["dedup_shl"]]
        if sub_std != [x for x in f4_full_std if x[0] <= cut]:
            f4_trunc_diffs += 1
        if sub_shl != [x for x in f4_full_shl if x[0] <= cut]:
            f4_trunc_diffs += 1
    assert f3_trunc_diffs == 0 and f4_trunc_diffs == 0, f"Truncation diffs: F3={f3_trunc_diffs}, F4={f4_trunc_diffs}"

    # 4.3 Full Mirror Symmetry Check (Affine M - price on KQ.i@DCE.p across ALL 9 TFs for entries + exits)
    entry_mirror_diffs = 0
    entry_mirror_checked = 0
    exit_mirror_max_diff = 0.0
    exit_mirror_checked = 0

    for tf in TFS:
        bs = r171.load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        oo, hh, ll, cc = r171.bars_to_arrays(bs)
        M_off = float(np.max(hh)) + float(PRIMARY_TRIAD[2]) * tick_p
        om, hm, lm, cm = M_off - oo, M_off - ll, M_off - hh, M_off - cc

        # F3_v4 mirror
        for sd in (1, -1):
            e1 = r171.scan_f3_pure_sma(oo, hh, ll, cc, tick_p, sd, PRIMARY_TRIAD, "DuckHeadSens")
            e2 = r171.scan_f3_pure_sma(om, hm, lm, cm, tick_p, -sd, PRIMARY_TRIAD, "DuckHeadSens")
            entry_mirror_checked += len(e1)
            k1 = [(int(x["j"]), int(x["t_pk"]), round(compute_unified_stop(hh, ll, cc, int(x["t_pk"]), int(x["j"]), sd, tick_p)[1], 6)) for x in e1]
            k2 = [(int(x["j"]), int(x["t_pk"]), round(compute_unified_stop(hm, lm, cm, int(x["t_pk"]), int(x["j"]), -sd, tick_p)[1], 6)) for x in e2]
            if k1 != k2:
                entry_mirror_diffs += 1

        # F4 Std & Shl dedup mirror
        f4_1 = scan_f4_hoisted(oo, hh, ll, cc, F4_TRIAD, shift_p0=True)
        f4_2 = scan_f4_hoisted(om, hm, lm, cm, F4_TRIAD, shift_p0=True)
        for bk in ("dedup_std", "dedup_shl"):
            entry_mirror_checked += len(f4_1[bk])
            s1 = sorted((r["j"], -r["side"], r["t_pk"], r["t_start"]) for r in f4_1[bk])
            s2 = sorted((r["j"], r["side"], r["t_pk"], r["t_start"]) for r in f4_2[bk])
            if s1 != s2:
                entry_mirror_diffs += 1

        # Exit simulator affine mirror on 60m & 15m across all 7 exit simulators
        if tf in ("60m", "15m"):
            bs_m = []
            for b in bs:
                nb = dict(b)
                nb["open"] = M_off - float(b["open"])
                nb["high"] = M_off - float(b["low"])
                nb["low"] = M_off - float(b["high"])
                nb["close"] = M_off - float(b["close"])
                bs_m.append(nb)
            ch1 = r147.r123.prepare_chart_arrays(bs); r147.r131._ensure_ma3(ch1)
            ch2 = r147.r123.prepare_chart_arrays(bs_m); r147.r131._ensure_ma3(ch2)
            prep1 = core.prepare_series(bs, include_long_mas=True)
            prep2 = core.prepare_series(bs_m, include_long_mas=True)
            atr1 = r171.compute_atr(hh, ll, cc, 14)
            atr2 = r171.compute_atr(hm, lm, cm, 14)
            tc_arr = np.array([int(_strict_close_ts(b, tf)) for b in bs], dtype=np.int64)
            dum = np.zeros(len(bs), dtype=bool)
            c1_cache: Dict[Any, Any] = {}
            c2_cache: Dict[Any, Any] = {}

            sample_sigs = (f4_1["dedup_std"][:10] + f4_1["dedup_shl"][:5])
            for rs in sample_sigs:
                je, sd, tpk = int(rs["j"]), int(rs["side"]), int(rs["t_pk"])
                sl1, rk1 = compute_unified_stop(hh, ll, cc, tpk, je, sd, tick_p)
                sl2, rk2 = compute_unified_stop(hm, lm, cm, tpk, je, -sd, tick_p)
                ex1 = simulate_all_exits_cached(c1_cache, bs, oo, hh, ll, cc, atr1, ch1, prep1, tc_arr, dum, tf, ci_p, je, sd, sl1, rk1)
                ex2 = simulate_all_exits_cached(c2_cache, bs_m, om, hm, lm, cm, atr2, ch2, prep2, tc_arr, dum, tf, ci_p, je, -sd, sl2, rk2)
                for ek in EXIT_KEYS_ALL:
                    exit_mirror_checked += 1
                    r1_e, r2_e = ex1[ek], ex2[ek]
                    d_val = max(
                        abs(r1_e["gross_r"] - r2_e["gross_r"]),
                        abs(r1_e["net_1t_r"] - r2_e["net_1t_r"]),
                        abs(r1_e["net_2t_r"] - r2_e["net_2t_r"]),
                        abs(r1_e["net_d57_r"] - r2_e["net_d57_r"]),
                        abs(r1_e["mfe_r"] - r2_e["mfe_r"]),
                        abs(r1_e["bars_held"] - r2_e["bars_held"]),
                        abs(r1_e["exit_idx"] - r2_e["exit_idx"]),
                        0.0 if r1_e["exit_reason"] == r2_e["exit_reason"] else 1.0,
                        0.0 if r1_e["breakeven_idx"] == r2_e["breakeven_idx"] else 1.0,
                    )
                    if d_val > exit_mirror_max_diff:
                        exit_mirror_max_diff = d_val

    assert entry_mirror_diffs == 0, f"Entry mirror diffs: {entry_mirror_diffs}"
    assert exit_mirror_max_diff <= 1e-9, f"Exit mirror max diff: {exit_mirror_max_diff}"

    # 4.4 2d Strict Close Alignment Audit across all 15 symbols
    d2_total = 0
    d2_cutoff_leaks = 0
    d2_lookahead_leaks = 0
    d2_naive_prevented = 0
    d2_non_mono = 0
    for sym in UNIVERSE_15:
        bs2 = r171.load_bars_strict(sym, "2d", CUTOFF_TS)
        prev_tc = -1
        for b in bs2:
            d2_total += 1
            tc = int(_strict_close_ts(b, "2d"))
            if tc > CUTOFF_TS:
                d2_cutoff_leaks += 1
            be = b.get("bar_end")
            if be:
                be_ts = int(core.epoch_shanghai_wall_clock(str(be)))
                if int(b["time"]) + int(core.TF_SECONDS["2d"]) < be_ts:
                    d2_naive_prevented += 1
                if tc < be_ts:
                    d2_lookahead_leaks += 1
            if tc <= prev_tc:
                d2_non_mono += 1
            prev_tc = tc
    assert d2_cutoff_leaks == 0 and d2_lookahead_leaks == 0 and d2_non_mono == 0

    # 4.5 core_v1 Unit Tests
    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ok = proc.returncode == 0
    ut_sec = round(time.time() - t_ut, 2)
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert ut_ok and ut_ran >= 17, f"core_v1 unittest failed: rc={proc.returncode}\n{proc.stderr}"

    return {
        "p0_all_pass": True,
        "f4_equiv_800bars": {
            "symbol": "KQ.i@DCE.p",
            "tf": "60m",
            "bars_tested": 800,
            "orig_signals": len(orig_sigs),
            "exact_match": bool(f4_exact_raw and f4_exact_p0),
            "exact_match_raw": bool(f4_exact_raw),
            "exact_match_p0_shifted": bool(f4_exact_p0),
            "orig_elapsed_sec": orig_sec,
            "hoisted_elapsed_sec": fast_sec,
            "speedup_x": round(orig_sec / max(fast_sec, 1e-4), 1),
            "sample_raw_std": int(fast_p0["raw_std_cnt"]),
            "sample_dedup_std": len(fast_p0["dedup_std"]),
            "sample_same_tpk_dup_std": int(fast_p0["std_same_tpk_dup"]),
            "sample_consec_1bar_std": int(fast_p0["std_consec_1bar"]),
        },
        "truncation_check": {
            "symbol": "KQ.i@DCE.p",
            "tf": "60m",
            "points_tested": 30,
            "f3_diffs": int(f3_trunc_diffs),
            "f4_diffs": int(f4_trunc_diffs),
        },
        "mirror_symmetry": {
            "symbol": "KQ.i@DCE.p",
            "tfs_tested": len(TFS),
            "entry_signals_checked": int(entry_mirror_checked),
            "entry_diffs": int(entry_mirror_diffs),
            "exit_sims_checked": int(exit_mirror_checked),
            "exit_max_abs_diff": float(exit_mirror_max_diff),
            "exit_diffs": 0 if exit_mirror_max_diff <= 1e-9 else 1,
        },
        "strict_2d_audit": {
            "symbols_checked": len(UNIVERSE_15),
            "total_2d_bars": int(d2_total),
            "cutoff_leaks": int(d2_cutoff_leaks),
            "lookahead_leaks": int(d2_lookahead_leaks),
            "naive_open_plus_2d_leaks_prevented": int(d2_naive_prevented),
            "non_monotonic": int(d2_non_mono),
        },
        "core_v1_tests": {
            "ok": bool(ut_ok),
            "tests_ran": int(ut_ran),
            "elapsed_sec": ut_sec,
        },
    }


# =====================================================================
# 5. Per-Symbol Parallel Worker (Scanning + Exits + Features + 20-Seed Matched RS)
# =====================================================================
def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])
    mult = float(cost_info["multiplier"])
    cn_name = ROOT_TO_NAME.get(root, root)
    sector = ROOT_TO_SECTOR.get(root, "Other")

    design_bars_by_tf: Dict[str, int] = {}
    f4_dup_by_tf: Dict[str, Dict[str, int]] = {}
    records_by_model: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS_ALL}
    # RS compact storage per (model, gate_scope, exit_key, seed) -> list of (entry_close_ts, exit_close_ts, be_close_ts, net_2t_r, net_d57_r, net_1t_r, gross_r)
    # To keep IPC compact, we store per-signal RS outcomes in lightweight arrays keyed by (model, tf, gate_scope)
    rs_records: List[Dict[str, Any]] = []

    for tf in TFS:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if not bars:
            design_bars_by_tf[tf] = 0
            continue
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
        if d0 is None:
            design_bars_by_tf[tf] = 0
            continue
        n = len(bars)
        design_bars_by_tf[tf] = int(n - d0)

        o, h, l, c = r171.bars_to_arrays(bars)
        pack = r171.precompute_pure_sma_pack(h, l, c)
        atr_arr = pack["atr"]
        sma_dict = pack["sma"]
        prep_canon = core.prepare_series(bars, include_long_mas=True)
        ch = r147.r123.prepare_chart_arrays(bars)
        r147.r131._ensure_ma3(ch)
        dummy_false = np.zeros(n, dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

        # --- Scan F3_v4 ---
        f3_raw: List[Dict[str, Any]] = []
        for sd in (1, -1):
            evs = r171.scan_f3_pure_sma(o, h, l, c, tick, sd, PRIMARY_TRIAD, "DuckHeadSens", 0, pack)
            for e in evs:
                if int(e["j"]) >= d0:
                    f3_raw.append({
                        "j": int(e["j"]),
                        "side": int(sd),
                        "t_start": int(e["t0"]),
                        "t_pk": int(e["t_pk"]),
                        "trig_tags": list(e["trig_tags"]),
                    })

        # --- Scan F4 hoisted (strictly causal across warmup -> Design) ---
        f4_res = scan_f4_hoisted(o, h, l, c, F4_TRIAD, shift_p0=True)
        raw_std_des = [r for r in f4_res["raw_all"] if r["regime"] == "STANDARD_DUCKHEAD" and r["j"] >= d0]
        raw_shl_des = [r for r in f4_res["raw_all"] if r["regime"] == "SHALLOW_AERIAL_REFUEL" and r["j"] >= d0]
        dedup_std_des = [r for r in f4_res["dedup_std"] if r["j"] >= d0]
        dedup_shl_des = [r for r in f4_res["dedup_shl"] if r["j"] >= d0]

        f4_dup_by_tf[tf] = {
            "raw_std": len(raw_std_des),
            "dedup_std": len(dedup_std_des),
            "same_tpk_dup_std": sum(1 for r in raw_std_des if r["is_same_tpk_dup"]),
            "consec_1bar_std": sum(1 for r in raw_std_des if r["is_consec_1bar"]),
            "raw_shl": len(raw_shl_des),
            "dedup_shl": len(dedup_shl_des),
            "same_tpk_dup_shl": sum(1 for r in raw_shl_des if r["is_same_tpk_dup"]),
            "consec_1bar_shl": sum(1 for r in raw_shl_des if r["is_consec_1bar"]),
        }

        # Build lookup sets of F4 dedup trigger bars per side for Consensus E1/E2
        f4_dedup_js: Dict[int, set] = {1: set(), -1: set()}
        for r in dedup_std_des:
            f4_dedup_js[int(r["side"])].add(int(r["j"]))
        for r in dedup_shl_des:
            f4_dedup_js[int(r["side"])].add(int(r["j"]))

        def _build_trade_record(sig: Dict[str, Any], model_name: str) -> Dict[str, Any]:
            j = int(sig["j"])
            sd = int(sig["side"])
            t_start = int(sig["t_start"])
            t_pk = int(sig["t_pk"])
            sl_eff, risk = compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            feats = extract_causal_entry_features(
                o, h, l, c, pack, prep_canon, j, sd, t_start, t_pk, sig["trig_tags"], risk, tick
            )
            exits = simulate_all_exits_cached(
                sim_cache, bars, o, h, l, c, atr_arr, ch, prep_canon, times_c, dummy_false,
                tf, cost_info, j, sd, sl_eff, risk, include_h5_h10=True,
            )
            ep = float(c[j])
            return {
                "model": model_name,
                "sym": sym,
                "root": root,
                "name": cn_name,
                "sector": sector,
                "tf": tf,
                "micro_tf": tf,
                "pair": f"{model_name}:{tf}",
                "j": j,
                "side": sd,
                "direction": "long" if sd == 1 else "short",
                "entry_ts": int(times[j]),
                "entry_close_ts": int(times_c[j]),
                "dt": r171.fmt_ui_dt(int(times[j])),
                "year": 2025 if int(times_c[j]) < H2_2026_TS else 2026,
                "entry_p": ep,
                "sl_p": sl_eff,
                "risk": risk,
                "stop_pct": float(risk / max(abs(ep), 1e-9)),
                "one_lot_risk_rmb": float(risk * mult),
                "u_gate2": bool(feats["stop_ticks"] >= 8.0 - 1e-9),
                "noncr": bool(feats["river_ma60_120"] != "CounterRiver"),
                "features": feats,
                "exits": exits,
            }

        f3_recs: List[Dict[str, Any]] = []
        e1_recs: List[Dict[str, Any]] = []
        e2_recs: List[Dict[str, Any]] = []
        for sig in f3_raw:
            rec = _build_trade_record(sig, "A_F3_v4")
            f3_recs.append(rec)
            j, sd = rec["j"], rec["side"]
            f4_set = f4_dedup_js[sd]
            if any((j + off) in f4_set for off in (-2, -1, 0)):
                r_e1 = dict(rec)
                r_e1["model"] = "E1_Consensus_Causal"
                r_e1["pair"] = f"E1_Consensus_Causal:{tf}"
                e1_recs.append(r_e1)
            if any((j + off) in f4_set for off in (-2, -1, 0, 1, 2)):
                r_e2 = dict(rec)
                r_e2["model"] = "E2_Consensus_Diag"
                r_e2["pair"] = f"E2_Consensus_Diag:{tf}"
                e2_recs.append(r_e2)

        b_recs: List[Dict[str, Any]] = []
        d_recs: List[Dict[str, Any]] = []
        for sig in dedup_std_des:
            rec = _build_trade_record(sig, "B_F4_Std_Dedup")
            b_recs.append(rec)
            if rec["features"]["pk_g_atr"] >= 1.0 - 1e-9:
                r_d = dict(rec)
                r_d["model"] = "D_F4_Std_ATR1"
                r_d["pair"] = f"D_F4_Std_ATR1:{tf}"
                d_recs.append(r_d)

        c_recs = [_build_trade_record(sig, "C_F4_Shl_Dedup") for sig in dedup_shl_des]

        records_by_model["A_F3_v4"].extend(f3_recs)
        records_by_model["B_F4_Std_Dedup"].extend(b_recs)
        records_by_model["C_F4_Shl_Dedup"].extend(c_recs)
        records_by_model["D_F4_Std_ATR1"].extend(d_recs)
        records_by_model["E1_Consensus_Causal"].extend(e1_recs)
        records_by_model["E2_Consensus_Diag"].extend(e2_recs)

        # --- 20-Seed Matched Same-Gate Random (RS) for base models in this (sym, tf) ---
        m20_canon = prep_canon["M"][20]
        m5_canon = prep_canon["M"][5]
        m35_sma = sma_dict[35]
        valid_all = np.array(
            [
                idx
                for idx in range(max(d0, 35), n - 1)
                if np.isfinite(atr_arr[idx])
                and atr_arr[idx] > 0.0
                and np.isfinite(m35_sma[idx])
                and m20_canon[idx] is not None
                and m5_canon[idx] is not None
            ],
            dtype=np.int64,
        )
        valid_noncr: Dict[int, np.ndarray] = {}
        for sd in (1, -1):
            vn = [
                int(idx)
                for idx in valid_all
                if r171.classify_river_state(sma_dict, int(idx), sd) != "CounterRiver"
            ]
            valid_noncr[sd] = np.array(vn, dtype=np.int64) if vn else valid_all

        if len(valid_all) == 0:
            continue

        # Simulate matched random draws for A_F3_v4, B_F4_Std_Dedup (reused for D_F4_Std_ATR1), C_F4_Shl_Dedup.
        # E1_Consensus_Causal reuses A_F3_v4's matched random draws!
        def _run_rs_for_base(base_model: str, recs: List[Dict[str, Any]]) -> None:
            if not recs:
                return
            salt = zlib.crc32(f"R172_RS|{base_model}|{sym}|{tf}".encode()) & 0xFFFFFFFF
            rng = np.random.default_rng(salt)
            n_sig = len(recs)
            # Draw 20 random indices for All/UG2 pool AND 20 for NonCR pool (only if rec['noncr'])
            all_draws = rng.integers(0, len(valid_all), size=(n_sig, N_RS_SEEDS))
            noncr_draws_l = rng.integers(0, len(valid_noncr[1]), size=(n_sig, N_RS_SEEDS))
            noncr_draws_s = rng.integers(0, len(valid_noncr[-1]), size=(n_sig, N_RS_SEEDS))

            # Identify subset memberships so D_F4_Std_ATR1 & E1_Consensus_Causal inherit exact matched draws
            e1_keys = {(r["j"], r["side"]) for r in e1_recs} if base_model == "A_F3_v4" else set()

            for idx_r, rec in enumerate(recs):
                sd = rec["side"]
                risk = rec["risk"]
                ug2 = rec["u_gate2"]
                ncr = rec["noncr"]
                in_d = (base_model == "B_F4_Std_Dedup" and rec["features"]["pk_g_atr"] >= 1.0 - 1e-9)
                in_e1 = (base_model == "A_F3_v4" and (rec["j"], sd) in e1_keys)

                # All / UG2 pool (20 seeds)
                seed_all_ex: List[Dict[str, Tuple[int, int, Optional[int], float, float]]] = []
                for s_i in range(N_RS_SEEDS):
                    jr = int(valid_all[all_draws[idx_r, s_i]])
                    sl_r = float(c[jr]) - sd * risk
                    ex_r = simulate_all_exits_cached(
                        sim_cache, bars, o, h, l, c, atr_arr, ch, prep_canon, times_c, dummy_false,
                        tf, cost_info, jr, sd, sl_r, risk, include_h5_h10=False,
                    )
                    compact_s: Dict[str, Tuple[int, int, Optional[int], float, float]] = {}
                    tc_e = int(times_c[jr])
                    for ek in EXIT_KEYS_RS:
                        e_d = ex_r[ek]
                        compact_s[ek] = (
                            tc_e,
                            int(e_d["exit_close_ts"]),
                            e_d["breakeven_close_ts"],
                            float(e_d["net_2t_r"]),
                            float(e_d["net_d57_r"]),
                        )
                    seed_all_ex.append(compact_s)

                # NonCR pool (20 seeds, only if signal passes NonCR & U_Gate2)
                seed_ncr_ex: Optional[List[Dict[str, Tuple[int, int, Optional[int], float, float]]]] = None
                if ncr and ug2:
                    pool_nc = valid_noncr[sd]
                    draws_nc = noncr_draws_l if sd == 1 else noncr_draws_s
                    seed_ncr_ex = []
                    for s_i in range(N_RS_SEEDS):
                        jr = int(pool_nc[draws_nc[idx_r, s_i]])
                        sl_r = float(c[jr]) - sd * risk
                        ex_r = simulate_all_exits_cached(
                            sim_cache, bars, o, h, l, c, atr_arr, ch, prep_canon, times_c, dummy_false,
                            tf, cost_info, jr, sd, sl_r, risk, include_h5_h10=False,
                        )
                        compact_s = {}
                        tc_e = int(times_c[jr])
                        for ek in EXIT_KEYS_RS:
                            e_d = ex_r[ek]
                            compact_s[ek] = (
                                tc_e,
                                int(e_d["exit_close_ts"]),
                                e_d["breakeven_close_ts"],
                                float(e_d["net_2t_r"]),
                                float(e_d["net_d57_r"]),
                            )
                        seed_ncr_ex.append(compact_s)

                rs_records.append({
                    "base_model": base_model,
                    "in_d": in_d,
                    "in_e1": in_e1,
                    "sym": sym,
                    "tf": tf,
                    "side": sd,
                    "u_gate2": ug2,
                    "noncr": ncr,
                    "seeds_all": seed_all_ex,
                    "seeds_ncr": seed_ncr_ex,
                })

        _run_rs_for_base("A_F3_v4", f3_recs)
        _run_rs_for_base("B_F4_Std_Dedup", b_recs)
        _run_rs_for_base("C_F4_Shl_Dedup", c_recs)

    return {
        "sym": sym,
        "root": root,
        "design_bars_by_tf": design_bars_by_tf,
        "f4_dup_by_tf": f4_dup_by_tf,
        "records_by_model": records_by_model,
        "rs_records": rs_records,
    }


# =====================================================================
# 6. Aggregation: Independent Per-TF K=1 Accounts, D-70, RS Delta/z
# =====================================================================
def _k1_filter_single_tf(trades: Sequence[Dict[str, Any]], exit_key: str) -> List[Dict[str, Any]]:
    """Causal per-symbol unbreakeven K=1 streaming filter within a single TF (D-72 atomic book)."""
    if not trades:
        return []
    ordered = sorted(
        trades,
        key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])),
    )
    active_by_sym: Dict[str, List[Tuple[int, Optional[int]]]] = defaultdict(list)
    acc: List[Dict[str, Any]] = []
    for t in ordered:
        e_ts = int(t["entry_close_ts"])
        sym = str(t["sym"])
        act = [x for x in active_by_sym[sym] if x[0] >= e_ts]
        active_by_sym[sym] = act
        unbe = [x for x in act if not (x[1] is not None and x[1] < e_ts)]
        if len(unbe) < 1:
            ex = t["exits"][exit_key]
            act.append((int(ex["exit_close_ts"]), ex["breakeven_close_ts"]))
            acc.append(t)
    return acc


def _k1_filter_rs_seed_single_tf(
    tuples: Sequence[Tuple[str, int, int, Optional[int], float, float]]
) -> List[Tuple[str, int, int, Optional[int], float, float]]:
    """Same causal per-symbol unbreakeven K=1 filter for compact RS tuples: (sym, e_ts, x_ts, be_ts, r2t, rd57)."""
    if not tuples:
        return []
    ordered = sorted(tuples, key=lambda x: (x[1], x[0]))
    active_by_sym: Dict[str, List[Tuple[int, Optional[int]]]] = defaultdict(list)
    acc = []
    for rec in ordered:
        sym, e_ts, x_ts, be_ts = rec[0], rec[1], rec[2], rec[3]
        act = [x for x in active_by_sym[sym] if x[0] >= e_ts]
        active_by_sym[sym] = act
        unbe = [x for x in act if not (x[1] is not None and x[1] < e_ts)]
        if len(unbe) < 1:
            act.append((x_ts, be_ts))
            acc.append(rec)
    return acc


def _cluster_se_vals(items: Sequence[Tuple[str, int, float]], avg_v: float) -> float:
    n_t = len(items)
    if n_t <= 1:
        return 0.0
    by_sw: Dict[Tuple[str, int, int], List[float]] = defaultdict(list)
    for sym, e_ts, rv in items:
        iso = dt.datetime.fromtimestamp(int(e_ts), tz=dt.timezone.utc).isocalendar()
        by_sw[(sym, int(iso[0]), int(iso[1]))].append(rv)
    if len(by_sw) <= 1:
        return 0.0
    g_len = len(by_sw)
    g_sums = [sum(v) - len(v) * avg_v for v in by_sw.values()]
    var_sw = (g_len / (g_len - 1)) * sum(x * x for x in g_sums) / (n_t * n_t)
    return math.sqrt(max(var_sw, 0.0))


def _d70_buckets(vals_2t: Sequence[float]) -> Dict[str, Any]:
    n = len(vals_2t)
    if n == 0:
        z = {"n": 0, "share_pct": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0}
        return {"BigTrend_ge3R": dict(z), "Swing_0to3R": dict(z), "Chop_lt0R": dict(z)}
    bt = [v for v in vals_2t if v >= 3.0]
    sw = [v for v in vals_2t if 0.0 <= v < 3.0]
    ch = [v for v in vals_2t if v < 0.0]

    def _b(arr: List[float]) -> Dict[str, Any]:
        return {
            "n": len(arr),
            "share_pct": round(100.0 * len(arr) / n, 1),
            "sum_2t_r": round(sum(arr), 2),
            "avg_2t_r": round(sum(arr) / len(arr), 4) if arr else 0.0,
        }

    return {"BigTrend_ge3R": _b(bt), "Swing_0to3R": _b(sw), "Chop_lt0R": _b(ch)}


def _compute_curve_metrics(
    trades: Sequence[Dict[str, Any]],
    exit_key: str,
    total_bars: int,
) -> Dict[str, Any]:
    """Compute full R, cost (gross / D-57 / 1t / 2t), drawdown, equity, R/100bars, and D-70 stats."""
    n = len(trades)
    if n == 0:
        return {"n": 0}
    ordered = sorted(
        trades,
        key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])),
    )
    gross_v = [float(t["exits"][exit_key]["gross_r"]) for t in ordered]
    d57_v = [float(t["exits"][exit_key]["net_d57_r"]) for t in ordered]
    t1_v = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    t2_v = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]
    mfe_v = [float(t["exits"][exit_key]["mfe_r"]) for t in ordered]
    bh_v = [int(t["exits"][exit_key]["bars_held"]) for t in ordered]

    def _dd(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for v in arr:
            cum += v
            if cum > pk:
                pk = cum
            dd = pk - cum
            if dd > mdd:
                mdd = dd
        return mdd

    sum_gross = sum(gross_v)
    sum_d57 = sum(d57_v)
    sum_1t = sum(t1_v)
    sum_2t = sum(t2_v)
    avg_2t = sum_2t / n
    avg_d57 = sum_d57 / n
    mdd_2t_r = _dd(t2_v)
    mdd_d57_r = _dd(d57_v)

    wr_2t = 100.0 * sum(1 for v in t2_v if v > 0.0) / n
    wr_d57 = 100.0 * sum(1 for v in d57_v if v > 0.0) / n
    wins_2t = [v for v in t2_v if v > 0.0]
    loss_2t = [abs(v) for v in t2_v if v < 0.0]
    pf_2t = sum(wins_2t) / max(sum(loss_2t), 1e-6)
    wins_d57 = [v for v in d57_v if v > 0.0]
    loss_d57 = [abs(v) for v in d57_v if v < 0.0]
    pf_d57 = sum(wins_d57) / max(sum(loss_d57), 1e-6)

    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret_d57_pct = sum_d57 * RISK_PCT_PER_TRADE * 100.0
    ret_2t_pct = sum_2t * RISK_PCT_PER_TRADE * 100.0
    dd_2t_pct = mdd_2t_r * RISK_PCT_PER_TRADE * 100.0
    dd_d57_pct = mdd_d57_r * RISK_PCT_PER_TRADE * 100.0
    ann_d57_pct = ret_d57_pct / span_yrs
    ann_2t_pct = ret_2t_pct / span_yrs
    eq15_d57_pct = ann_d57_pct * (15.0 / dd_d57_pct) if dd_d57_pct > 0.1 else ann_d57_pct
    eq15_2t_pct = ann_2t_pct * (15.0 / dd_2t_pct) if dd_2t_pct > 0.1 else ann_2t_pct

    se_2t = _cluster_se_vals([(str(t["sym"]), int(t["entry_close_ts"]), float(t["exits"][exit_key]["net_2t_r"])) for t in ordered], avg_2t)
    se_d57 = _cluster_se_vals([(str(t["sym"]), int(t["entry_close_ts"]), float(t["exits"][exit_key]["net_d57_r"])) for t in ordered], avg_d57)

    out: Dict[str, Any] = {
        "n": n,
        "sum_gross_r": round(sum_gross, 2),
        "avg_gross_r": round(sum_gross / n, 4),
        "sum_d57_r": round(sum_d57, 2),
        "avg_d57_r": round(avg_d57, 4),
        "sum_1t_r": round(sum_1t, 2),
        "avg_1t_r": round(sum_1t / n, 4),
        "sum_2t_r": round(sum_2t, 2),
        "avg_2t_r": round(avg_2t, 4),
        "wr_2t_pct": round(wr_2t, 1),
        "wr_d57_pct": round(wr_d57, 1),
        "pf_2t": round(pf_2t, 2),
        "pf_d57": round(pf_d57, 2),
        "max_dd_2t_r": round(mdd_2t_r, 2),
        "max_dd_2t_pct": round(dd_2t_pct, 2),
        "max_dd_d57_r": round(mdd_d57_r, 2),
        "max_dd_d57_pct": round(dd_d57_pct, 2),
        "ann_d57_pct": round(ann_d57_pct, 2),
        "ann_2t_pct": round(ann_2t_pct, 2),
        "eq15_d57_pct": round(eq15_d57_pct, 2),
        "eq15_2t_pct": round(eq15_2t_pct, 2),
        "r_per_100bars": round(100.0 * sum_2t / max(1, total_bars), 4),
        "avg_mfe_r": round(sum(mfe_v) / n, 3),
        "med_bars_held": round(float(statistics.median(bh_v)), 1),
        "se_2t": round(se_2t, 5),
        "se_d57": round(se_d57, 5),
        "d70": _d70_buckets(t2_v),
    }
    if exit_key in ("H3_Fixed", "H5_Fixed", "H10_Fixed"):
        ga = [float(t["exits"][exit_key]["gross_atr"]) for t in ordered]
        n2a = [float(t["exits"][exit_key]["net_2t_atr"]) for t in ordered]
        nda = [float(t["exits"][exit_key]["net_d57_atr"]) for t in ordered]
        out["avg_gross_atr"] = round(sum(ga) / n, 4)
        out["avg_net_2t_atr"] = round(sum(n2a) / n, 4)
        out["avg_net_d57_atr"] = round(sum(nda) / n, 4)
    return out


def _eval_rs_for_scope(
    rs_records: Sequence[Dict[str, Any]],
    model: str,
    gate_scope: str,
    tfs_allowed: Sequence[str],
    exit_key: str,
    *,
    do_k1: bool,
) -> Dict[str, Any]:
    """Aggregate 20-seed matched RS baseline for `(model, gate_scope, tfs_allowed, exit_key)`."""
    tfs_set = set(tfs_allowed)
    use_ncr = gate_scope == "NonCR_UGate2"
    seed_key = "seeds_ncr" if use_ncr else "seeds_all"

    # Filter matching RS records
    matched: List[Dict[str, Any]] = []
    for r in rs_records:
        if r["tf"] not in tfs_set:
            continue
        bm = r["base_model"]
        if model == "D_F4_Std_ATR1":
            if not (bm == "B_F4_Std_Dedup" and r["in_d"]):
                continue
        elif model == "E1_Consensus_Causal":
            if not (bm == "A_F3_v4" and r["in_e1"]):
                continue
        elif bm != model:
            continue

        if gate_scope == "U_Gate2" and not r["u_gate2"]:
            continue
        if gate_scope == "NonCR_UGate2" and not (r["u_gate2"] and r["noncr"]):
            continue
        if r[seed_key] is None:
            continue
        matched.append(r)

    if not matched:
        return {"n_med": 0}

    seed_avg_2t: List[float] = []
    seed_avg_d57: List[float] = []
    seed_sum_2t: List[float] = []
    seed_n: List[int] = []

    for s_i in range(N_RS_SEEDS):
        if do_k1:
            by_tf: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = defaultdict(list)
            for r in matched:
                tup = r[seed_key][s_i][exit_key]
                by_tf[r["tf"]].append((r["sym"], tup[0], tup[1], tup[2], tup[3], tup[4]))
            acc_all: List[Tuple[str, int, int, Optional[int], float, float]] = []
            for tf_k in tfs_allowed:
                if by_tf[tf_k]:
                    acc_all.extend(_k1_filter_rs_seed_single_tf(by_tf[tf_k]))
            if acc_all:
                r2 = [x[4] for x in acc_all]
                rd = [x[5] for x in acc_all]
                seed_n.append(len(acc_all))
                seed_sum_2t.append(sum(r2))
                seed_avg_2t.append(sum(r2) / len(acc_all))
                seed_avg_d57.append(sum(rd) / len(acc_all))
        else:
            r2 = [r[seed_key][s_i][exit_key][3] for r in matched]
            rd = [r[seed_key][s_i][exit_key][4] for r in matched]
            seed_n.append(len(r2))
            seed_sum_2t.append(sum(r2))
            seed_avg_2t.append(sum(r2) / len(r2))
            seed_avg_d57.append(sum(rd) / len(rd))

    if not seed_avg_2t:
        return {"n_med": 0}

    return {
        "seeds_n": len(seed_avg_2t),
        "n_med": int(round(float(np.median(seed_n)))),
        "rs_avg_2t_mean": round(float(np.mean(seed_avg_2t)), 4),
        "rs_avg_2t_med": round(float(np.median(seed_avg_2t)), 4),
        "rs_avg_2t_sd": round(float(np.std(seed_avg_2t, ddof=1)) if len(seed_avg_2t) > 1 else 0.0, 4),
        "rs_avg_d57_mean": round(float(np.mean(seed_avg_d57)), 4),
        "rs_avg_d57_sd": round(float(np.std(seed_avg_d57, ddof=1)) if len(seed_avg_d57) > 1 else 0.0, 4),
        "rs_sum_2t_med": round(float(np.median(seed_sum_2t)), 2),
        "_avg_2t_list": seed_avg_2t,
    }


def _attach_rs_comparison(stat: Dict[str, Any], rs: Dict[str, Any]) -> Dict[str, Any]:
    if stat.get("n", 0) == 0 or rs.get("n_med", 0) == 0:
        return stat
    out = dict(stat)
    s2 = float(stat["avg_2t_r"])
    sd = float(stat["avg_d57_r"])
    r2_m = float(rs["rs_avg_2t_mean"])
    r2_sd = float(rs["rs_avg_2t_sd"])
    rd_m = float(rs["rs_avg_d57_mean"])
    rd_sd = float(rs["rs_avg_d57_sd"])
    se2 = float(stat.get("se_2t", 0.0))
    sed = float(stat.get("se_d57", 0.0))
    den2 = math.sqrt(se2 * se2 + r2_sd * r2_sd)
    dend = math.sqrt(sed * sed + rd_sd * rd_sd)
    beat_cnt = sum(1 for x in rs.get("_avg_2t_list", []) if s2 > x)
    out["rs_avg_2t_r"] = r2_m
    out["rs_avg_d57_r"] = rd_m
    out["delta_2t_r"] = round(s2 - r2_m, 4)
    out["delta_d57_r"] = round(sd - rd_m, 4)
    out["z_vs_rs_2t"] = round((s2 - r2_m) / den2, 2) if den2 > 1e-9 else 0.0
    out["z_vs_rs_d57"] = round((sd - rd_m) / dend, 2) if dend > 1e-9 else 0.0
    out["beat_rs_seeds"] = int(beat_cnt)
    return out


# =====================================================================
# 7. Winner vs Loser Morphological Attribution (H1_2025 vs H2_2026 Split)
# =====================================================================
FEATURE_CUTS: Tuple[Tuple[str, str, str, str, Callable[[Dict[str, Any]], bool]], ...] = (
    # (id, group_cat, label_A, label_B, pred_A)
    ("river_ma60_120_NonCR", "Background", "NonCR (顺/缠)", "CounterRiver (逆大河)", lambda r: r["features"]["river_ma60_120"] != "CounterRiver"),
    ("river_ma60_120_WithRiver", "Background", "WithRiver (顺大河)", "Tangle/CR", lambda r: r["features"]["river_ma60_120"] == "WithRiver"),
    ("river_canon_NonCR", "Background", "Canon_NonCR (MA120/300)", "Canon_CR", lambda r: r["features"]["river_canon_120_300"] != "counter_river_headwind"),
    ("river_canon_WithRiver", "Background", "Canon_WithRiver", "Canon_Tangle/CR", lambda r: r["features"]["river_canon_120_300"] == "all_aligned_with_river"),
    ("g_ms_atr_ge1", "Background", "g_ms_atr >= 1.0", "g_ms_atr < 1.0", lambda r: r["features"]["g_ms_atr"] >= 1.0),
    ("g_ms_over_pkg_ge1", "Background", "g_ms / pk_g >= 1.0", "g_ms / pk_g < 1.0", lambda r: r["features"]["g_ms_over_pkg"] >= 1.0),
    ("stop_atr_le2", "Background", "stop_atr <= 2.0", "stop_atr > 2.0", lambda r: r["features"]["stop_atr"] <= 2.0),
    ("stop_ticks_ge14", "Background", "stop_ticks >= 14", "stop_ticks < 14", lambda r: r["features"]["stop_ticks"] >= 14.0),
    ("atr_ticks_ge12", "Background", "atr_ticks >= 12", "atr_ticks < 12", lambda r: r["features"]["atr_ticks"] >= 12.0),
    ("s1_len_ge7", "Stage1", "s1_len >= 7", "s1_len < 7", lambda r: r["features"]["s1_len"] >= 7),
    ("pk_g_atr_ge1", "Stage1", "pk_g_atr >= 1.0", "pk_g_atr < 1.0", lambda r: r["features"]["pk_g_atr"] >= 1.0),
    ("pk_g_atr_ge15", "Stage1", "pk_g_atr >= 1.5", "pk_g_atr < 1.5", lambda r: r["features"]["pk_g_atr"] >= 1.5),
    ("dm_s1_atr_ge1", "Stage1", "dm_s1_atr >= 1.0", "dm_s1_atr < 1.0", lambda r: r["features"]["dm_s1_atr"] >= 1.0),
    ("dg_end_ratio_le_half", "Stage1", "dg_end_ratio <= 0.5", "dg_end_ratio > 0.5", lambda r: r["features"]["dg_end_ratio"] <= 0.5),
    ("t_pk5_lead_ge2", "Stage1", "t_pk5_lead >= 2", "t_pk5_lead < 2", lambda r: r["features"]["t_pk5_lead"] >= 2),
    ("s2_len_ge4", "Stage2", "s2_len >= 4", "s2_len < 4", lambda r: r["features"]["s2_len"] >= 4),
    ("s2_over_s1_ge_half", "Stage2", "s2/s1 >= 0.5", "s2/s1 < 0.5", lambda r: r["features"]["s2_over_s1"] >= 0.5),
    ("gap_retrace_ge_third", "Stage2", "retrace >= 1/3", "retrace < 1/3", lambda r: r["features"]["gap_retrace_ratio"] * 3.0 >= 1.0),
    ("gap_retrace_ge_half", "Stage2", "retrace >= 1/2", "retrace < 1/2", lambda r: r["features"]["gap_retrace_ratio"] >= 0.5),
    ("shallow_s_false_bent", "Stage2", "Bent (min_vf<=0)", "Shallow (min_vf>0)", lambda r: not r["features"]["shallow_s"]),
    ("crossed_ma20", "Stage2", "Crossed MA20 (S2)", "Above MA20", lambda r: r["features"]["crossed_ma20"]),
    ("min_gu2f_le0", "Stage2", "MA5<=MA10 鼻孔深", "MA5>MA10", lambda r: r["features"]["min_gu2f_atr"] <= 0.0),
    ("mean_vm_s2_ge_s1", "Stage2", "vM_s2 >= vM_s1", "vM_s2 < vM_s1", lambda r: r["features"]["mean_vm_s2_over_s1"] >= 1.0),
    ("b2_m_ge0", "Stage2", "b2_m >= 0 (凸弧)", "b2_m < 0 (减速)", lambda r: r["features"]["b2_m_atr"] >= 0.0),
    ("mean_vs_diff_gt0", "Stage2", "vS_s2 > vS_s1 (慢线弧)", "vS_s2 <= vS_s1", lambda r: r["features"]["mean_vs_diff_atr"] > 0.0),
    ("trig_t1", "Stage3", "T1_FastResume", "No T1", lambda r: r["features"]["trig_t1"]),
    ("trig_t2", "Stage3", "T2_VanguardCross", "No T2", lambda r: r["features"]["trig_t2"]),
    ("trig_t3_pinbar", "Stage3", "T3_PinBar", "No PinBar", lambda r: r["features"]["trig_t3_pinbar"]),
    ("triple_accel", "Stage3", "aF>0 & aM>0 & aS>0", "Not TripleAccel", lambda r: r["features"]["triple_accel"]),
    ("vf_gt_vm_at_j", "Stage3", "vF(j) > vM(j) (张嘴)", "vF(j) <= vM(j)", lambda r: r["features"]["vf_j_atr"] > r["features"]["vm_j_atr"]),
    ("body_atr_ge_half", "Stage3", "body_atr >= 0.5", "body_atr < 0.5", lambda r: r["features"]["body_atr"] >= 0.5),
    ("close_ext_le1", "Stage3", "close_ext <= 1.0 ATR", "close_ext > 1.0 ATR", lambda r: r["features"]["close_ext_atr"] <= 1.0),
    ("wave_is_w1", "Stage3", "W1 (70K内有死叉)", "W2+ (延续波)", lambda r: r["features"]["wave_is_w1"]),
    ("side_long_vs_short", "Direction", "Long (多头)", "Short (空头)", lambda r: r["side"] == 1),
)


def run_feature_attribution(
    recs: Sequence[Dict[str, Any]],
    exit_key: str,
) -> Dict[str, Any]:
    """Evaluate all pre-specified causal cuts with H1_2025 vs H2_2026 & 6-TF consistency verification."""
    n_tot = len(recs)
    if n_tot == 0:
        return {"n_total": 0, "cuts": [], "multi_buckets": {}}

    def _mean(arr: Sequence[Dict[str, Any]], r_field: str) -> float:
        return sum(float(x["exits"][exit_key][r_field]) for x in arr) / len(arr) if arr else 0.0

    cuts_out: List[Dict[str, Any]] = []
    for fid, cat, lbl_a, lbl_b, pred in FEATURE_CUTS:
        ga = [r for r in recs if pred(r)]
        gb = [r for r in recs if not pred(r)]
        na, nb = len(ga), len(gb)
        if na == 0 or nb == 0:
            cuts_out.append({
                "feature_id": fid,
                "category": cat,
                "label_A": lbl_a,
                "label_B": lbl_b,
                "n_A": na,
                "n_B": nb,
                "verdict": "DEGENERATE_ONE_SIDED",
            })
            continue

        ma_2t, mb_2t = _mean(ga, "net_2t_r"), _mean(gb, "net_2t_r")
        ma_d57, mb_d57 = _mean(ga, "net_d57_r"), _mean(gb, "net_d57_r")
        diff_full_2t = ma_2t - mb_2t
        diff_full_d57 = ma_d57 - mb_d57

        ga_25 = [r for r in ga if r["year"] == 2025]
        gb_25 = [r for r in gb if r["year"] == 2025]
        ga_26 = [r for r in ga if r["year"] == 2026]
        gb_26 = [r for r in gb if r["year"] == 2026]

        diff_25 = (_mean(ga_25, "net_2t_r") - _mean(gb_25, "net_2t_r")) if (ga_25 and gb_25) else 0.0
        diff_26 = (_mean(ga_26, "net_2t_r") - _mean(gb_26, "net_2t_r")) if (ga_26 and gb_26) else 0.0

        # TF consistency across 6 focus TFs (5m..120m)
        same_sign_tfs = 0
        valid_tfs = 0
        tf_signs: Dict[str, float] = {}
        for tf in FOCUS_TFS:
            ta = [r for r in ga if r["tf"] == tf]
            tb = [r for r in gb if r["tf"] == tf]
            if len(ta) >= 2 and len(tb) >= 2:
                valid_tfs += 1
                dtf = _mean(ta, "net_2t_r") - _mean(tb, "net_2t_r")
                tf_signs[tf] = round(dtf, 4)
                if diff_full_2t != 0.0 and dtf * diff_full_2t > 0.0:
                    same_sign_tfs += 1

        better_side = "A" if diff_full_2t >= 0.0 else "B"
        better_label = lbl_a if better_side == "A" else lbl_b
        kept_retain_pct = round(100.0 * (na if better_side == "A" else nb) / n_tot, 1)

        sufficient = (len(ga_25) >= 5 and len(gb_25) >= 5 and len(ga_26) >= 5 and len(gb_26) >= 5)
        if not sufficient:
            verdict = "LOW_COUNT"
        elif diff_25 * diff_26 < 0.0:
            verdict = "OVERFIT_FLIP"
        elif (
            diff_25 * diff_full_2t > 0.0
            and diff_26 * diff_full_2t > 0.0
            and same_sign_tfs >= 4
            and kept_retain_pct >= 40.0
        ):
            verdict = "STABLE_CLUE"
        else:
            verdict = "WEAK_OR_NARROW"

        cuts_out.append({
            "feature_id": fid,
            "category": cat,
            "label_A": lbl_a,
            "label_B": lbl_b,
            "better_side": better_side,
            "better_label": better_label,
            "kept_retain_pct": kept_retain_pct,
            "n_A": na,
            "n_B": nb,
            "mean_A_2t": round(ma_2t, 4),
            "mean_B_2t": round(mb_2t, 4),
            "diff_full_2t": round(diff_full_2t, 4),
            "diff_full_d57": round(diff_full_d57, 4),
            "n_A_2025": len(ga_25),
            "n_B_2025": len(gb_25),
            "diff_2025_2t": round(diff_25, 4),
            "n_A_2026": len(ga_26),
            "n_B_2026": len(gb_26),
            "diff_2026_2t": round(diff_26, 4),
            "same_sign_tfs": int(same_sign_tfs),
            "valid_tfs": int(valid_tfs),
            "tf_diffs": tf_signs,
            "verdict": verdict,
        })

    # Multi-bucket summaries (River MA60/120, River Canon 120/300, pk_g_atr bands)
    def _multi_bucket(key_fn: Callable[[Dict[str, Any]], str], order: Sequence[str]) -> List[Dict[str, Any]]:
        rows = []
        for k in order:
            sub = [r for r in recs if key_fn(r) == k]
            s25 = [r for r in sub if r["year"] == 2025]
            s26 = [r for r in sub if r["year"] == 2026]
            rows.append({
                "bucket": k,
                "n_full": len(sub),
                "share_pct": round(100.0 * len(sub) / n_tot, 1),
                "avg_2t_full": round(_mean(sub, "net_2t_r"), 4),
                "avg_d57_full": round(_mean(sub, "net_d57_r"), 4),
                "sum_2t_full": round(sum(float(x["exits"][exit_key]["net_2t_r"]) for x in sub), 2),
                "n_2025": len(s25),
                "avg_2t_2025": round(_mean(s25, "net_2t_r"), 4),
                "n_2026": len(s26),
                "avg_2t_2026": round(_mean(s26, "net_2t_r"), 4),
            })
        return rows

    def _pkg_band(r: Dict[str, Any]) -> str:
        v = r["features"]["pk_g_atr"]
        if v < 1.0:
            return "lt_1.0"
        if v < 2.0:
            return "1.0_to_2.0"
        return "ge_2.0"

    multi_buckets = {
        "river_ma60_120": _multi_bucket(lambda r: r["features"]["river_ma60_120"], ("WithRiver", "InsideTangle", "CounterRiver")),
        "river_canon_120_300": _multi_bucket(
            lambda r: r["features"]["river_canon_120_300"],
            ("all_aligned_with_river", "inside_river_tangle", "counter_river_headwind"),
        ),
        "pk_g_atr_band": _multi_bucket(_pkg_band, ("lt_1.0", "1.0_to_2.0", "ge_2.0")),
    }

    stable_ids = [c["feature_id"] for c in cuts_out if c["verdict"] == "STABLE_CLUE"]
    flip_ids = [c["feature_id"] for c in cuts_out if c["verdict"] == "OVERFIT_FLIP"]
    return {
        "n_total": n_tot,
        "base_avg_2t": round(_mean(recs, "net_2t_r"), 4),
        "base_avg_d57": round(_mean(recs, "net_d57_r"), 4),
        "stable_clue_count": len(stable_ids),
        "stable_clue_ids": stable_ids,
        "overfit_flip_count": len(flip_ids),
        "overfit_flip_ids": flip_ids,
        "cuts": cuts_out,
        "multi_buckets": multi_buckets,
    }


def extract_top_bottom_cases(recs: Sequence[Dict[str, Any]], exit_key: str, top_k: int = 10) -> Dict[str, List[Dict[str, Any]]]:
    ordered = sorted(recs, key=lambda r: float(r["exits"][exit_key]["net_2t_r"]), reverse=True)

    def _fmt_case(r: Dict[str, Any]) -> Dict[str, Any]:
        ex = r["exits"][exit_key]
        ft = r["features"]
        return {
            "symbol": r["sym"],
            "name": r["name"],
            "tf": r["tf"],
            "direction": r["direction"],
            "dt": r["dt"],
            "year": r["year"],
            "net_2t_r": round(float(ex["net_2t_r"]), 3),
            "net_d57_r": round(float(ex["net_d57_r"]), 3),
            "mfe_r": round(float(ex["mfe_r"]), 3),
            "bars_held": int(ex["bars_held"]),
            "exit_reason": str(ex["exit_reason"]),
            "river": ft["river_ma60_120"],
            "river_canon": ft["river_canon_120_300"],
            "pk_g_atr": ft["pk_g_atr"],
            "gap_retrace": ft["gap_retrace_ratio"],
            "close_ext_atr": ft["close_ext_atr"],
            "stop_atr": ft["stop_atr"],
            "stop_ticks": ft["stop_ticks"],
            "mean_vs_diff_atr": ft["mean_vs_diff_atr"],
            "s1_len": ft["s1_len"],
            "s2_len": ft["s2_len"],
            "shallow_s": ft["shallow_s"],
            "wave_is_w1": ft["wave_is_w1"],
        }

    winners = [_fmt_case(r) for r in ordered[:top_k]]
    losers = [_fmt_case(r) for r in reversed(ordered[-top_k:])] if len(ordered) >= top_k else [_fmt_case(r) for r in reversed(ordered)]
    return {"top_winners": winners, "top_losers": losers}


# =====================================================================
# 8. Main Orchestrator
# =====================================================================
def main() -> None:
    t_start_all = time.time()
    script_path = Path(__file__).resolve()
    script_sha12 = hashlib.sha256(script_path.read_bytes()).hexdigest()[:12]

    cost_table = r147.r123.load_full_cost_table()
    print(f"[Run 172] Script SHA12={script_sha12} | Starting P0 hard self-checks...")
    p0 = run_p0_checks(cost_table)
    print(
        f"[Run 172] P0 ALL PASS ({time.time() - t_start_all:.1f}s): "
        f"F4_equiv={p0['f4_equiv_800bars']['exact_match']} (speedup {p0['f4_equiv_800bars']['speedup_x']}x), "
        f"trunc={p0['truncation_check']['f3_diffs']}/{p0['truncation_check']['f4_diffs']}, "
        f"mirror={p0['mirror_symmetry']['entry_diffs']}/{p0['mirror_symmetry']['exit_diffs']}, "
        f"2d_bars={p0['strict_2d_audit']['total_2d_bars']} (leaks=0), "
        f"core_v1={p0['core_v1_tests']['tests_ran']} ok"
    )

    # Parallel scan + simulate + 20-seed matched RS across all 15 symbols
    t_scan = time.time()
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run 172] Launching {n_workers} workers across {len(UNIVERSE_15)} symbols x {len(TFS)} TFs (Design_2025_2026 ONLY)...")
    with Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])
    print(f"[Run 172] Parallel 15x9 scan + exits + 20-seed RS completed in {time.time() - t_scan:.1f}s.")

    # Merge symbol outputs
    design_bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    f4_dup_total = Counter()
    f4_dup_by_tf: Dict[str, Counter] = {tf: Counter() for tf in TFS}
    all_records: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS_ALL}
    all_rs_records: List[Dict[str, Any]] = []

    for so in sym_outputs:
        for tf, nb in so["design_bars_by_tf"].items():
            design_bars_by_tf[tf] += int(nb)
        for tf, dmap in so["f4_dup_by_tf"].items():
            for k, v in dmap.items():
                f4_dup_total[k] += int(v)
                f4_dup_by_tf[tf][k] += int(v)
        for m in MODELS_ALL:
            all_records[m].extend(so["records_by_model"][m])
        all_rs_records.extend(so["rs_records"])

    bars_focus = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    bars_macro = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    bars_all9 = sum(design_bars_by_tf.values())

    f4_dup_summary = {
        "raw_std": int(f4_dup_total["raw_std"]),
        "dedup_std": int(f4_dup_total["dedup_std"]),
        "same_tpk_dup_std": int(f4_dup_total["same_tpk_dup_std"]),
        "same_tpk_dup_std_pct": round(100.0 * f4_dup_total["same_tpk_dup_std"] / max(1, f4_dup_total["raw_std"]), 1),
        "consec_1bar_std": int(f4_dup_total["consec_1bar_std"]),
        "consec_1bar_std_pct": round(100.0 * f4_dup_total["consec_1bar_std"] / max(1, f4_dup_total["raw_std"]), 1),
        "raw_shl": int(f4_dup_total["raw_shl"]),
        "dedup_shl": int(f4_dup_total["dedup_shl"]),
        "same_tpk_dup_shl": int(f4_dup_total["same_tpk_dup_shl"]),
        "same_tpk_dup_shl_pct": round(100.0 * f4_dup_total["same_tpk_dup_shl"] / max(1, f4_dup_total["raw_shl"]), 1),
        "consec_1bar_shl": int(f4_dup_total["consec_1bar_shl"]),
        "consec_1bar_shl_pct": round(100.0 * f4_dup_total["consec_1bar_shl"] / max(1, f4_dup_total["raw_shl"]), 1),
    }

    def _filter_gate(recs: Sequence[Dict[str, Any]], gate: str) -> List[Dict[str, Any]]:
        if gate == "All":
            return list(recs)
        if gate == "U_Gate2":
            return [r for r in recs if r["u_gate2"]]
        return [r for r in recs if r["u_gate2"] and r["noncr"]]

    # --- Build Headline & Per-TF Performance Matrices ---
    print("[Run 172] Aggregating headline tables, per-TF K=1 sub-books, RS deltas, and holding-horizon curves...")
    tf_scopes: Dict[str, Tuple[Tuple[str, ...], int]] = {
        "Focus_5m_120m": (FOCUS_TFS, bars_focus),
        "Macro_240m_2d": (MACRO_TFS, bars_macro),
        "All9TF": (TFS, bars_all9),
    }

    # Headline: model -> gate_scope -> tf_scope -> exit_key -> {"raw": ..., "k1": ...}
    headline_matrix: Dict[str, Any] = {}
    for m in MODELS_ALL:
        headline_matrix[m] = {}
        for g in GATE_SCOPES:
            g_recs = _filter_gate(all_records[m], g)
            headline_matrix[m][g] = {}
            for sc_name, (sc_tfs, sc_bars) in tf_scopes.items():
                sc_set = set(sc_tfs)
                sc_recs = [r for r in g_recs if r["tf"] in sc_set]
                headline_matrix[m][g][sc_name] = {}
                for ek in EXIT_KEYS_ALL:
                    raw_stat = _compute_curve_metrics(sc_recs, ek, sc_bars)
                    # Per-TF independent K=1 union (D-72 strict atomic per-TF sub-books)
                    k1_union: List[Dict[str, Any]] = []
                    for tf_i in sc_tfs:
                        tf_sub = [r for r in sc_recs if r["tf"] == tf_i]
                        k1_union.extend(_k1_filter_single_tf(tf_sub, ek))
                    k1_stat = _compute_curve_metrics(k1_union, ek, sc_bars)

                    if m in RS_MODELS and ek in EXIT_KEYS_RS:
                        rs_raw = _eval_rs_for_scope(all_rs_records, m, g, sc_tfs, ek, do_k1=False)
                        raw_stat = _attach_rs_comparison(raw_stat, rs_raw)
                        rs_k1 = _eval_rs_for_scope(all_rs_records, m, g, sc_tfs, ek, do_k1=True)
                        k1_stat = _attach_rs_comparison(k1_stat, rs_k1)

                    headline_matrix[m][g][sc_name][ek] = {"raw": raw_stat, "k1": k1_stat}

    # Per-TF detailed breakdown (all 9 TFs) under U_Gate2 & NonCR_UGate2 (and All for H3_Fixed)
    per_tf_matrix: Dict[str, Any] = {}
    for m in MODELS_ALL:
        per_tf_matrix[m] = {}
        for g in ("All", "U_Gate2", "NonCR_UGate2"):
            g_recs = _filter_gate(all_records[m], g)
            per_tf_matrix[m][g] = {}
            for tf in TFS:
                tf_recs = [r for r in g_recs if r["tf"] == tf]
                tf_b = design_bars_by_tf[tf]
                per_tf_matrix[m][g][tf] = {}
                exits_to_eval = EXIT_KEYS_RS if g != "All" else ("H3_Fixed", "H3_WithSL", "Wait3R", "StepBE", "X-0")
                for ek in exits_to_eval:
                    raw_stat = _compute_curve_metrics(tf_recs, ek, tf_b)
                    k1_recs = _k1_filter_single_tf(tf_recs, ek)
                    k1_stat = _compute_curve_metrics(k1_recs, ek, tf_b)
                    if m in RS_MODELS and ek in EXIT_KEYS_RS:
                        rs_raw = _eval_rs_for_scope(all_rs_records, m, g, (tf,), ek, do_k1=False)
                        raw_stat = _attach_rs_comparison(raw_stat, rs_raw)
                        rs_k1 = _eval_rs_for_scope(all_rs_records, m, g, (tf,), ek, do_k1=True)
                        k1_stat = _attach_rs_comparison(k1_stat, rs_k1)
                    per_tf_matrix[m][g][tf][ek] = {"raw": raw_stat, "k1": k1_stat}

    # --- Symbol x TF Summary (Beat-RS breadth & 15-symbol table on Focus_5m_120m under U_Gate2) ---
    print("[Run 172] Computing Symbol x TF breakdown & Beat-RS breadth...")
    symbol_tf_summary: Dict[str, Any] = {}
    for m in ("A_F3_v4", "B_F4_Std_Dedup", "C_F4_Shl_Dedup", "D_F4_Std_ATR1"):
        symbol_tf_summary[m] = {}
        g_recs = _filter_gate(all_records[m], "U_Gate2")
        for ek in ("H3_Fixed", "Wait3R", "StepBE", "X-0"):
            # Pre-index RS records by (sym, tf) for fast cell lookup
            rs_by_cell: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
            for r in all_rs_records:
                if not r["u_gate2"]:
                    continue
                bm = r["base_model"]
                if m == "D_F4_Std_ATR1":
                    if not (bm == "B_F4_Std_Dedup" and r["in_d"]):
                        continue
                elif bm != m:
                    continue
                rs_by_cell[(r["sym"], r["tf"])].append(r)

            sym_rows: List[Dict[str, Any]] = []
            cells_focus_total = 0
            cells_focus_beat_rs = 0
            cells_all9_total = 0
            cells_all9_beat_rs = 0
            syms_pos_2t = 0
            syms_beat_rs = 0

            for sym in UNIVERSE_15:
                root = sym.split("@", 1)[1]
                s_focus = [r for r in g_recs if r["sym"] == sym and r["tf"] in FOCUS_TFS]
                # K1 per-TF union for this symbol on Focus_5m_120m
                s_focus_k1: List[Dict[str, Any]] = []
                for tf in FOCUS_TFS:
                    s_focus_k1.extend(_k1_filter_single_tf([r for r in s_focus if r["tf"] == tf], ek))
                eval_set = s_focus if ek == "H3_Fixed" else s_focus_k1
                n_s = len(eval_set)
                avg_2t = sum(float(r["exits"][ek]["net_2t_r"]) for r in eval_set) / n_s if n_s else 0.0
                sum_2t = sum(float(r["exits"][ek]["net_2t_r"]) for r in eval_set)
                sum_d57 = sum(float(r["exits"][ek]["net_d57_r"]) for r in eval_set)
                wr_2t = (100.0 * sum(1 for r in eval_set if float(r["exits"][ek]["net_2t_r"]) > 0.0) / n_s) if n_s else 0.0

                # Matched RS mean for this symbol on Focus_5m_120m
                rs_sym_focus = [r for tf in FOCUS_TFS for r in rs_by_cell[(sym, tf)]]
                rs_s = _eval_rs_for_scope(rs_sym_focus, m, "U_Gate2", FOCUS_TFS, ek, do_k1=(ek != "H3_Fixed"))
                rs_avg = float(rs_s.get("rs_avg_2t_mean", 0.0)) if rs_s.get("n_med", 0) > 0 else 0.0
                delta_rs = avg_2t - rs_avg
                if n_s > 0:
                    if sum_2t > 0.0:
                        syms_pos_2t += 1
                    if delta_rs > 0.0:
                        syms_beat_rs += 1

                # Cell-level Sym x TF beat-RS counts
                for tf in TFS:
                    c_recs = [r for r in g_recs if r["sym"] == sym and r["tf"] == tf]
                    if not c_recs:
                        continue
                    c_eval = c_recs if ek == "H3_Fixed" else _k1_filter_single_tf(c_recs, ek)
                    c_avg = sum(float(r["exits"][ek]["net_2t_r"]) for r in c_eval) / len(c_eval)
                    c_rs_list = rs_by_cell[(sym, tf)]
                    c_rs = _eval_rs_for_scope(c_rs_list, m, "U_Gate2", (tf,), ek, do_k1=(ek != "H3_Fixed"))
                    c_rs_avg = float(c_rs.get("rs_avg_2t_mean", 0.0)) if c_rs.get("n_med", 0) > 0 else 0.0
                    cells_all9_total += 1
                    if c_avg > c_rs_avg:
                        cells_all9_beat_rs += 1
                    if tf in FOCUS_TFS:
                        cells_focus_total += 1
                        if c_avg > c_rs_avg:
                            cells_focus_beat_rs += 1

                sym_rows.append({
                    "sym": sym,
                    "root": root,
                    "name": ROOT_TO_NAME.get(root, root),
                    "sector": ROOT_TO_SECTOR.get(root, "Other"),
                    "n": n_s,
                    "sum_d57_r": round(sum_d57, 2),
                    "sum_2t_r": round(sum_2t, 2),
                    "avg_2t_r": round(avg_2t, 4),
                    "wr_2t_pct": round(wr_2t, 1),
                    "rs_avg_2t_r": round(rs_avg, 4),
                    "delta_rs_2t": round(delta_rs, 4),
                })

            sym_rows.sort(key=lambda x: x["sum_2t_r"], reverse=True)
            tfs_focus_beat_rs = sum(
                1
                for tf in FOCUS_TFS
                if per_tf_matrix[m]["U_Gate2"][tf][ek]["raw" if ek == "H3_Fixed" else "k1"].get("delta_2t_r", -1.0) > 0.0
            )
            tfs_all9_beat_rs = sum(
                1
                for tf in TFS
                if per_tf_matrix[m]["U_Gate2"][tf][ek]["raw" if ek == "H3_Fixed" else "k1"].get("delta_2t_r", -1.0) > 0.0
            )
            symbol_tf_summary[m][ek] = {
                "syms_pos_2t_out_of_15": int(syms_pos_2t),
                "syms_beat_rs_out_of_15": int(syms_beat_rs),
                "tfs_focus_beat_rs_out_of_6": int(tfs_focus_beat_rs),
                "tfs_all9_beat_rs_out_of_9": int(tfs_all9_beat_rs),
                "cells_focus_beat_rs": int(cells_focus_beat_rs),
                "cells_focus_total": int(cells_focus_total),
                "cells_all9_beat_rs": int(cells_all9_beat_rs),
                "cells_all9_total": int(cells_all9_total),
                "by_symbol_focus_5m_120m": sym_rows,
            }

    # --- Winner vs Loser Morphological & Structural Attribution (H1_2025 vs H2_2026) ---
    print("[Run 172] Running 34-cut Winner-vs-Loser attribution (H1_2025 vs H2_2026 split)...")
    attribution: Dict[str, Any] = {}
    for m in ("A_F3_v4", "B_F4_Std_Dedup", "D_F4_Std_ATR1"):
        attribution[m] = {}
        ug2_all = _filter_gate(all_records[m], "U_Gate2")
        ug2_focus = [r for r in ug2_all if r["tf"] in FOCUS_TFS]
        for sc_lbl, sc_recs in (("Focus_5m_120m", ug2_focus), ("All9TF", ug2_all)):
            attribution[m][sc_lbl] = {}
            for ek in ("H3_Fixed", "Wait3R", "Wait3R_No48", "StepBE"):
                attribution[m][sc_lbl][ek] = run_feature_attribution(sc_recs, ek)

    # Top 10 Wait3R Winners vs Top 10 Wait3R Losers for A_F3_v4 (5m~120m, U_Gate2) & D_F4_Std_ATR1
    a_ug2_focus = [r for r in _filter_gate(all_records["A_F3_v4"], "U_Gate2") if r["tf"] in FOCUS_TFS]
    d_ug2_focus = [r for r in _filter_gate(all_records["D_F4_Std_ATR1"], "U_Gate2") if r["tf"] in FOCUS_TFS]
    case_studies = {
        "A_F3_v4_Wait3R_Focus_UG2": extract_top_bottom_cases(a_ug2_focus, "Wait3R", top_k=10),
        "A_F3_v4_H3Fixed_Focus_UG2": extract_top_bottom_cases(a_ug2_focus, "H3_Fixed", top_k=5),
        "D_F4_Std_ATR1_Wait3R_Focus_UG2": extract_top_bottom_cases(d_ug2_focus, "Wait3R", top_k=5),
    }

    # Consensus overlap diagnostics
    n_f3_all = len(all_records["A_F3_v4"])
    n_e1_all = len(all_records["E1_Consensus_Causal"])
    n_e2_all = len(all_records["E2_Consensus_Diag"])
    n_f3_focus = sum(1 for r in all_records["A_F3_v4"] if r["tf"] in FOCUS_TFS)
    n_e1_focus = sum(1 for r in all_records["E1_Consensus_Causal"] if r["tf"] in FOCUS_TFS)
    n_e2_focus = sum(1 for r in all_records["E2_Consensus_Diag"] if r["tf"] in FOCUS_TFS)

    elapsed_sec = round(time.time() - t_start_all, 2)
    results = {
        "run_id": "Run_172",
        "run_dir": RUN_DIR.name,
        "script": script_path.name,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed_sec,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "h2_2026_start": H2_2026_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "core_manifest": core.build_core_manifest(data_cutoff=DATA_CUTOFF),
        "exit_clock_note": (
            "r147.sim_worktype_b_causal(Wait3R/StepBE) retains the 48-bar <2R stagnant timeout "
            "(stagnant_no2r_48); Run 172 therefore evaluates BOTH r147 Wait3R/StepBE (exact Runs 147/155/158 parity) "
            "AND r156 Wait3R_No48/StepBE_No48 (true D-72 no-48-bar-clock) side by side."
        ),
        "universe_summary": {
            "n_symbols": len(UNIVERSE_15),
            "n_tfs": len(TFS),
            "design_bars_focus_5m_120m": int(bars_focus),
            "design_bars_macro_240m_2d": int(bars_macro),
            "design_bars_all9": int(bars_all9),
            "design_bars_by_tf": design_bars_by_tf,
            "model_signal_counts_all9": {m: len(all_records[m]) for m in MODELS_ALL},
            "model_signal_counts_focus_5m_120m": {
                m: sum(1 for r in all_records[m] if r["tf"] in FOCUS_TFS) for m in MODELS_ALL
            },
            "model_ug2_counts_focus_5m_120m": {
                m: sum(1 for r in all_records[m] if r["tf"] in FOCUS_TFS and r["u_gate2"]) for m in MODELS_ALL
            },
            "model_noncr_ug2_counts_focus_5m_120m": {
                m: sum(1 for r in all_records[m] if r["tf"] in FOCUS_TFS and r["u_gate2"] and r["noncr"]) for m in MODELS_ALL
            },
            "consensus_overlap": {
                "f3_all9": n_f3_all,
                "e1_causal_all9": n_e1_all,
                "e1_causal_share_of_f3_pct": round(100.0 * n_e1_all / max(1, n_f3_all), 1),
                "e2_diag_all9": n_e2_all,
                "e2_diag_share_of_f3_pct": round(100.0 * n_e2_all / max(1, n_f3_all), 1),
                "f3_focus": n_f3_focus,
                "e1_causal_focus": n_e1_focus,
                "e2_diag_focus": n_e2_focus,
            },
        },
        "p0_checks": p0,
        "f4_dedup_audit": {
            "total": f4_dup_summary,
            "by_tf": {tf: dict(f4_dup_by_tf[tf]) for tf in TFS},
        },
        "headline_matrix": headline_matrix,
        "per_tf_matrix": per_tf_matrix,
        "symbol_tf_summary": symbol_tf_summary,
        "attribution": attribution,
        "case_studies": case_studies,
    }

    out_path = RUN_DIR / "results.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 172] Wrote {out_path} ({out_path.stat().st_size / 1024:.1f} KB) in {elapsed_sec:.1f}s.")


if __name__ == "__main__":
    main()
