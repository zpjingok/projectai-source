#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 189 (Explore · Design_2025_2026 ONLY):
  3-Branch S-Curve MA Recognition Head-to-Head Ablation & Consolidation Tournament

Hard Boundaries:
  - Design_2025_2026 ONLY: DESIGN_START=2025-01-01T00:00:00+08:00, DATA_CUTOFF=2026-11-20T02:00:00+08:00
  - Val_Pre2025 (2016..2024) & MT4 strictly locked (Val_Look=0, MT4_Look=0).
  - Read-only imports of Run 171..187 & V4.7 (NEVER modifies prior scripts or live_monitor/).
  - Scales kept in strictly separate atomic ledgers: 10-20-35 vs 5-10-20 (20-35-60 excluded).
"""
from __future__ import annotations

import argparse
import concurrent.futures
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
import types
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 189
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R173_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore"
R183_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore"
R185B_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
V47_FILE = PROJECT_ROOT / "e08_backtest/runs/ma_v4_7_rounded_turn_branch_package/ma_three_line_s_relay_v3.py"
EXPECTED_V47_SHA256 = "bb57230f1e060ca82c3e965698a04b767acebe44e04dc251d353ad9acd5a76cc"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R173_DIR,
    R183_DIR,
    R185B_DIR,
    R187_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run173_duckhead_f3_f4_ablation_explore as r173  # noqa: E402
import steady_accel_scurve_lego as r183  # noqa: E402
import stunning_fms_turn_confirm_lego as r185b  # noqa: E402
import anti_parallel_scurve_lego as r187  # noqa: E402

DATA_CUTOFF = r172.DATA_CUTOFF
CUTOFF_TS = r172.CUTOFF_TS
DESIGN_START = r172.DESIGN_START
DESIGN_START_TS = r172.DESIGN_START_TS
SPLIT_2026 = "2026-01-01T00:00:00+08:00"
SPLIT_2026_TS = int(core.epoch_shanghai_wall_clock(SPLIT_2026))

ALL_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
FOCUS_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m")
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = tuple(r172.UNIVERSE_15)
ROOT_TO_NAME: Dict[str, str] = dict(r172.ROOT_TO_NAME)
ROOT_TO_SECTOR: Dict[str, str] = dict(r172.ROOT_TO_SECTOR)

# Worker order: largest series first (5m..2d) to avoid tail stragglers
TF_WORKER_ORDER: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_TFS)}
TF_PRIORITY_SHARED: Dict[str, int] = {
    "2d": 0, "1d": 1, "240m": 2, "120m": 3, "60m": 4, "30m": 5, "15m": 6, "10m": 7, "5m": 8
}

SCALE10_MODELS: Tuple[str, ...] = (
    "R187_B3_10",
    "R187_B4_10",
    "R183_B3_10",
    "R183_B4_10",
    "R185b_b5_10",
    "R185b_b6_10",
    "V47_Both_OK_10",
    "V47_NoBgTMA_OK_10",
    "F3_Clean_10",
    "F4v2_Clean_10",
)
SCALE5_MODELS: Tuple[str, ...] = (
    "R187_B3_5",
    "R187_B4_5",
    "R183_B3_5",
    "R183_B4_5",
    "R185b_b5_5",
    "R185b_b6_5",
    "V47_Both_OK_5",
    "V47_NoBgTMA_OK_5",
    "F3_Clean_5",
    "F4v2_Clean_5",
)
MODELS: Tuple[str, ...] = SCALE10_MODELS + SCALE5_MODELS

EXITS_ALL: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48", "Wait3R", "StepBE", "H3_WithSL")
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
SHARED_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48", "Wait3R", "StepBE")
PER_TF_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48", "Wait3R", "H3_WithSL")

INIT_EQUITY_RMB = int(r172.INIT_EQUITY_RMB)
ONE_R_RMB = int(r172.ONE_R_RMB)
RISK_PCT_PER_TRADE = float(r172.RISK_PCT_PER_TRADE)
N_RS_SEEDS = 20
U_GATE2_TICKS = 8.0


# =====================================================================
# 1. Read-Only Causal Loader for V4.7 & Causal First-Hit Wrappers
# =====================================================================
_V47_OLD_DEDUP_BLOCK = """    cdf = pd.DataFrame(candidates)
    cdf["_rk"] = cdf["grade"].map(GRADE_RANK)
    cdf = cdf.sort_values(["_rk", "trigger_j_idx"], ascending=[False, True]).drop(columns=["_rk"])
    dedup_gap = max(10, int(round(10 * scale)))
    kept_rows = []
    for _, row in cdf.iterrows():
        conflict = False
        for prev in kept_rows:
            if row["direction"] != prev["direction"]:
                continue
            if (
                abs(int(row["tp_idx"]) - int(prev["tp_idx"])) <= 2
                or abs(int(row["trigger_j_idx"]) - int(prev["trigger_j_idx"])) <= dedup_gap
            ):
                conflict = True
                break
        if not conflict:
            kept_rows.append(row)
    return pd.DataFrame(kept_rows).sort_values("trigger_j_idx").reset_index(drop=True)"""

_V47_CAUSAL_DEDUP_BLOCK = """    cdf = pd.DataFrame(candidates)
    cdf = cdf.sort_values(["trigger_j_idx", "direction"], ascending=[True, True]).reset_index(drop=True)
    dedup_gap = max(10, int(round(10 * scale)))
    kept_rows = []
    for _, row in cdf.iterrows():
        conflict = False
        for prev in kept_rows:
            if row["direction"] != prev["direction"]:
                continue
            if (
                abs(int(row["tp_idx"]) - int(prev["tp_idx"])) <= 2
                or (int(row["trigger_j_idx"]) - int(prev["trigger_j_idx"])) <= dedup_gap
            ):
                conflict = True
                break
        if not conflict:
            kept_rows.append(row)
    return pd.DataFrame(kept_rows).reset_index(drop=True)"""

_V47_CAUSAL_MOD: Optional[types.ModuleType] = None


def get_v47_causal_module() -> types.ModuleType:
    """Load V4.7 script read-only in memory with strictly causal first-hit wave dedup."""
    global _V47_CAUSAL_MOD
    if _V47_CAUSAL_MOD is not None:
        return _V47_CAUSAL_MOD
    raw_bytes = V47_FILE.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    assert actual_sha == EXPECTED_V47_SHA256, f"V4.7 sha256 mismatch: {actual_sha} != {EXPECTED_V47_SHA256}"
    src = raw_bytes.decode("utf-8")
    cnt = src.count(_V47_OLD_DEDUP_BLOCK)
    assert cnt == 1, f"Expected exact 1 occurrence of V4.7 dedup block, found {cnt}"
    patched_src = src.replace(_V47_OLD_DEDUP_BLOCK, _V47_CAUSAL_DEDUP_BLOCK, 1)
    mod = types.ModuleType("v47_causal_mem")
    sys.modules["v47_causal_mem"] = mod
    exec(compile(patched_src, str(V47_FILE), "exec"), mod.__dict__)
    _V47_CAUSAL_MOD = mod
    return mod


def scan_v47_causal(
    bars: Sequence[Dict[str, Any]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    times_open: np.ndarray,
    fp: int,
    sp: int,
    bp: int,
    *,
    ignore_bg_ma: bool,
    use_tma_mid_smooth: bool,
    d0: int = 0,
    warmup_bars: int = 250,
) -> List[Dict[str, Any]]:
    """Run causal V4.7 on [max(0, d0 - warmup_bars) :] using p0-shifted pure close MAs."""
    n = len(c)
    if n <= max(sp + 15, d0):
        return []
    v47 = get_v47_causal_module()
    slice_lo = max(0, int(d0) - int(warmup_bars))
    p0 = float(c[slice_lo])
    gb_col = [b.get("gap_before", False) for b in bars[slice_lo:]]
    ic_col = [b.get("is_complete", True) for b in bars[slice_lo:]]
    df_sub = pd.DataFrame(
        {
            "open": o[slice_lo:] - p0,
            "high": h[slice_lo:] - p0,
            "low": l[slice_lo:] - p0,
            "close": c[slice_lo:] - p0,
            "time": times_open[slice_lo:],
            "gap_before": gb_col,
            "is_complete": ic_col,
        }
    )
    cfg = v47.ThreeLineRelayConfig(
        fast_period=fp,
        slow_period=sp,
        bg_period=bp,
        strategy_branch="both",
        ignore_bg_ma=ignore_bg_ma,
        use_tma_mid_smooth=use_tma_mid_smooth,
    )
    hits_df = v47.recognize_three_line_s_relay(df_sub, cfg, directions=("long", "short"), min_grade="OK")
    if hits_df is None or hits_df.empty:
        return []
    out: List[Dict[str, Any]] = []
    for _, row in hits_df.iterrows():
        j = int(row["trigger_j_idx"]) + slice_lo
        if j < d0 or j >= n:
            continue
        t_pk = int(row["tp_idx"]) + slice_lo
        t_pk = max(0, min(t_pk, j))
        side = 1 if str(row["direction"]) == "long" else -1
        out.append({"j": j, "side": side, "t_pk": t_pk})
    out.sort(key=lambda x: (x["j"], -x["side"]))
    return out


def scan_r185b_causal(
    ctx: Dict[str, Any],
    f: int,
    m: int,
    s: int,
    *,
    scan_start: int,
    d0: int,
) -> Dict[str, List[Dict[str, Any]]]:
    """Strictly causal ascending first-hit scan for Run 185b (never uses lookahead scan_series)."""
    n = int(ctx["n"])
    start_j = max(int(scan_start), int(s) + 12)
    b5_hits: List[Dict[str, Any]] = []
    b6_hits: List[Dict[str, Any]] = []
    seen_b5: set[Tuple[int, int]] = set()
    seen_b6: set[Tuple[int, int]] = set()

    for j in range(start_j, n):
        for side in (1, -1):
            ev = r185b.evaluate_stunning_fms_turn_confirm(ctx, j, side, f=f, m=m, s=s)
            if ev.get("b5_all12_fms_carrier"):
                p_fm = ev["all12_res"]["p_fm"]
                wk = (int(p_fm["t0"]), side)
                if wk not in seen_b5:
                    seen_b5.add(wk)
                    if j >= d0:
                        b5_hits.append({"j": int(j), "side": int(side), "t_pk": int(p_fm["t_pk"])})
            if ev.get("b6_gold6_fms_carrier"):
                p_fm = ev["gold6_res"]["p_fm"]
                wk = (int(p_fm["t0"]), side)
                if wk not in seen_b6:
                    seen_b6.add(wk)
                    if j >= d0:
                        b6_hits.append({"j": int(j), "side": int(side), "t_pk": int(p_fm["t_pk"])})

    return {"b5": b5_hits, "b6": b6_hits}


def scan_all_models_on_series(
    bars: Sequence[Dict[str, Any]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    times_open: np.ndarray,
    tf: str,
    tick: float,
    d0: int,
    pack: Dict[str, Any],
    ctx: Dict[str, Any],
) -> Dict[str, List[Dict[str, Any]]]:
    """Scan all 20 atomic models on one (sym, tf) series for j >= d0."""
    n = len(bars)
    scan_start = max(0, int(d0) - 60)
    out: Dict[str, List[Dict[str, Any]]] = {}

    scale_specs = (
        ("10", 10, 20, 35),
        ("5", 5, 10, 20),
    )
    for tag, f, m, s in scale_specs:
        # 1. Branch B full: Run 187 AP1 on single scale (f, m)
        s187 = r187.scan_series_anti_parallel(ctx, scales=((f, m),), mode="AP1", min_j=scan_start, dedup_bars=10)
        out[f"R187_B3_{tag}"] = [
            {"j": int(e["j"]), "side": int(e["side"]), "t_pk": max(0, min(int(e["p_fm"]["t_pk"]), int(e["j"])))}
            for e in s187["B3_All12_AP"]
            if int(e["j"]) >= d0
        ]
        out[f"R187_B4_{tag}"] = [
            {"j": int(e["j"]), "side": int(e["side"]), "t_pk": max(0, min(int(e["p_fm"]["t_pk"]), int(e["j"])))}
            for e in s187["B4_Main_AP"]
            if int(e["j"]) >= d0
        ]

        # 2. Branch B minimal control: Run 183 (explicitly decouple B3 all12 vs B4 gold6 t_pk)
        s183 = r183.scan_series_steady_accel_scurve(ctx, f=f, m=m, min_j=scan_start, dedup_waves=True)
        out[f"R183_B3_{tag}"] = [
            {
                "j": int(e["j"]),
                "side": int(e["side"]),
                "t_pk": max(0, min(int(e["all12_res"]["p_fm"]["t_pk"]), int(e["j"]))),
            }
            for e in s183["B3_All12_SteadyAccel_FM"]
            if int(e["j"]) >= d0
        ]
        out[f"R183_B4_{tag}"] = [
            {
                "j": int(e["j"]),
                "side": int(e["side"]),
                "t_pk": max(0, min(int(e["gold6_res"]["p_fm"]["t_pk"]), int(e["j"]))),
            }
            for e in s183["B4_Main_SteadyAccel_FM"]
            if int(e["j"]) >= d0
        ]

        # 3. Branch A causal: Run 185b first-hit per wave
        s185 = scan_r185b_causal(ctx, f, m, s, scan_start=scan_start, d0=d0)
        out[f"R185b_b5_{tag}"] = s185["b5"]
        out[f"R185b_b6_{tag}"] = s185["b6"]

        # 4. Branch C causal: V4.7 both & NoBg+TMA
        out[f"V47_Both_OK_{tag}"] = scan_v47_causal(
            bars, o, h, l, c, times_open, f, m, s, ignore_bg_ma=False, use_tma_mid_smooth=False, d0=d0
        )
        out[f"V47_NoBgTMA_OK_{tag}"] = scan_v47_causal(
            bars, o, h, l, c, times_open, f, m, s, ignore_bg_ma=True, use_tma_mid_smooth=True, d0=d0
        )

        # 5. Deployed incubator anchors: Run 173 F3_Clean & F4v2_Clean
        f3_raw = r171.scan_f3_pure_sma(o, h, l, c, tick, 1, (f, m, s), "DuckHeadSens", d0, pack) + r171.scan_f3_pure_sma(
            o, h, l, c, tick, -1, (f, m, s), "DuckHeadSens", d0, pack
        )
        f3_cl = r173.filter_f3_events(
            f3_raw, o, c, pack["sma"][f], pack["sma"][m], pack["sma"][s], require_no_old=True, no_counter_pin=True
        )
        f3_cl.sort(key=lambda x: (int(x["j"]), -int(x["side"])))
        out[f"F3_Clean_{tag}"] = [
            {"j": int(e["j"]), "side": int(e["side"]), "t_pk": int(e["t_pk"])} for e in f3_cl
        ]

        tr = r173.F4V2.DuckHeadTriad(f, m, s)
        f4_res = r173.scan_f4_v2_hoisted(
            o,
            h,
            l,
            c,
            tr,
            shift_p0=True,
            relax_min_hist=True,
            drop_mean_vs_s2=True,
            require_no_old=True,
            require_bent=True,
            require_nostril=True,
        )
        out[f"F4v2_Clean_{tag}"] = [
            {"j": int(e["j"]), "side": int(e["side"]), "t_pk": int(e["t_pk"])}
            for e in f4_res["dedup_std"]
            if int(e["j"]) >= d0
        ]

    # Guard against signals emitted at final unexitable bar
    for mname in MODELS:
        out[mname] = [e for e in out[mname] if 0 <= int(e["t_pk"]) <= int(e["j"]) < n]
    return out


# =====================================================================
# 2. P0 Hard Self-Checks (All Must Pass With 0 Diffs Before Backtest)
# =====================================================================
def _sig_tuples_with_stop(
    evs: Sequence[Dict[str, Any]], h: np.ndarray, l: np.ndarray, c: np.ndarray, tick: float
) -> List[Tuple[int, int, int, float]]:
    res = [
        (
            int(e["j"]),
            int(e["side"]),
            int(e["t_pk"]),
            round(r172.compute_unified_stop(h, l, c, int(e["t_pk"]), int(e["j"]), int(e["side"]), tick)[0], 6),
        )
        for e in evs
    ]
    res.sort(key=lambda x: (x[0], x[1], x[2]))
    return res


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    v47_mod = get_v47_causal_module()
    assert v47_mod is not None

    # 2.1 30-Point Causal Right-Truncation Check across ALL 20 models
    # Run on BOTH KQ.i@DCE.p 60m AND KQ.i@DCE.jm 15m (where V4.7 has active signals)
    rng = random.Random(20261123189)
    trunc_diffs_by_model: Dict[str, int] = {m: 0 for m in MODELS}
    trunc_cuts_total = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m")):
        root = sym.split("@", 1)[1]
        tick = float(cost_table[root]["tick"])
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bs)
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        p0 = float(c[0])
        pack = r171.precompute_pure_sma_pack(h, l, c)
        ctx = r187.precompute_ma_context(o - p0, h - p0, l - p0, c - p0, ts, tf_sec=core.TF_SECONDS[tf])
        full_sigs = scan_all_models_on_series(bs, o, h, l, c, ts, tf, tick, 0, pack, ctx)
        full_tup = {m: _sig_tuples_with_stop(full_sigs[m], h, l, c, tick) for m in MODELS}

        # Pick 15 cuts per series, prioritizing signal bars (j-1, j, j+1, j+2) + random bars
        sig_js = sorted({t[0] for m in MODELS for t in full_tup[m] if 200 <= t[0] <= len(bs) - 5})
        forced = set()
        for sj in sig_js[:6]:
            for off in (-1, 0, 1):
                cand = sj + off
                if 200 <= cand <= len(bs) - 3:
                    forced.add(cand)
        avail = [idx for idx in range(200, len(bs) - 3) if idx not in forced]
        cuts = sorted(list(forced)[:10] + rng.sample(avail, max(0, 15 - min(10, len(forced)))))[:15]
        trunc_cuts_total += len(cuts)

        for cut in cuts:
            bs_c = bs[: cut + 1]
            oc, hc, lc, cc = o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1]
            tsc = ts[: cut + 1]
            pack_c = r171.precompute_pure_sma_pack(hc, lc, cc)
            ctx_c = r187.precompute_ma_context(oc - p0, hc - p0, lc - p0, cc - p0, tsc, tf_sec=core.TF_SECONDS[tf])
            sub_sigs = scan_all_models_on_series(bs_c, oc, hc, lc, cc, tsc, tf, tick, 0, pack_c, ctx_c)
            for m in MODELS:
                got = _sig_tuples_with_stop(sub_sigs[m], hc, lc, cc, tick)
                exp = [x for x in full_tup[m] if x[0] <= cut]
                if got != exp:
                    trunc_diffs_by_model[m] += 1

    trunc_total_diffs = sum(trunc_diffs_by_model.values())
    assert trunc_total_diffs == 0, f"P0 truncation failed: {trunc_diffs_by_model}"

    # 2.2 V4.7 Warmup Slice Parity Check (slice_lo = max(0, d0 - 250) vs full series)
    v47_slice_diffs = 0
    v47_slice_checked = 0
    for sym, tf in (("KQ.i@CZCE.OI", "60m"), ("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m"), ("KQ.i@SHFE.ru", "60m")):
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bs)
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        d0 = next((i for i, t in enumerate(ts) if t >= DESIGN_START_TS), 0)
        for fp, sp, bp in ((10, 20, 35), (5, 10, 20)):
            for ig, tma in ((False, False), (True, True)):
                s_full = [
                    (e["j"], e["side"], e["t_pk"])
                    for e in scan_v47_causal(bs, o, h, l, c, ts, fp, sp, bp, ignore_bg_ma=ig, use_tma_mid_smooth=tma, d0=0)
                    if e["j"] >= d0
                ]
                s_slice = [
                    (e["j"], e["side"], e["t_pk"])
                    for e in scan_v47_causal(bs, o, h, l, c, ts, fp, sp, bp, ignore_bg_ma=ig, use_tma_mid_smooth=tma, d0=d0)
                ]
                v47_slice_checked += len(s_full)
                if s_full != s_slice:
                    v47_slice_diffs += 1
    assert v47_slice_diffs == 0, f"V4.7 warmup slice parity failed: {v47_slice_diffs}"

    # 2.3 Full Affine Mirror Symmetry Check (P' = M - P, side' = -side) across ALL 20 models
    mirror_diffs_by_model: Dict[str, int] = {m: 0 for m in MODELS}
    mirror_signals_checked = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "15m"), ("KQ.i@DCE.p", "1d"), ("KQ.i@DCE.jm", "15m")):
        root = sym.split("@", 1)[1]
        tick = float(cost_table[root]["tick"])
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bs)
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        M_off = float(np.max(h)) + 100.0 * tick
        om, hm, lm, cm = M_off - o, M_off - l, M_off - h, M_off - c
        p0 = float(c[0])
        p0m = float(cm[0])

        bs_m = []
        for idx_b, b in enumerate(bs):
            nb = dict(b)
            nb["open"], nb["high"], nb["low"], nb["close"] = float(om[idx_b]), float(hm[idx_b]), float(lm[idx_b]), float(cm[idx_b])
            bs_m.append(nb)

        pack1 = r171.precompute_pure_sma_pack(h, l, c)
        pack2 = r171.precompute_pure_sma_pack(hm, lm, cm)
        ctx1 = r187.precompute_ma_context(o - p0, h - p0, l - p0, c - p0, ts, tf_sec=core.TF_SECONDS[tf])
        ctx2 = r187.precompute_ma_context(om - p0m, hm - p0m, lm - p0m, cm - p0m, ts, tf_sec=core.TF_SECONDS[tf])

        s1 = scan_all_models_on_series(bs, o, h, l, c, ts, tf, tick, 0, pack1, ctx1)
        s2 = scan_all_models_on_series(bs_m, om, hm, lm, cm, ts, tf, tick, 0, pack2, ctx2)

        for m in MODELS:
            k1 = sorted(
                (
                    int(e["j"]),
                    -int(e["side"]),
                    int(e["t_pk"]),
                    round(r172.compute_unified_stop(h, l, c, int(e["t_pk"]), int(e["j"]), int(e["side"]), tick)[1], 6),
                )
                for e in s1[m]
            )
            k2 = sorted(
                (
                    int(e["j"]),
                    int(e["side"]),
                    int(e["t_pk"]),
                    round(r172.compute_unified_stop(hm, lm, cm, int(e["t_pk"]), int(e["j"]), int(e["side"]), tick)[1], 6),
                )
                for e in s2[m]
            )
            mirror_signals_checked += len(k1)
            if k1 != k2:
                mirror_diffs_by_model[m] += 1

    mirror_total_diffs = sum(mirror_diffs_by_model.values())
    assert mirror_total_diffs == 0, f"Mirror symmetry failed: {mirror_diffs_by_model}"

    # 2.4 2d Strict Close Alignment Audit across all 15 symbols
    d2_total = 0
    d2_cutoff_leaks = 0
    d2_lookahead_leaks = 0
    d2_non_mono = 0
    for sym in UNIVERSE_15:
        bs2 = r171.load_bars_strict(sym, "2d", CUTOFF_TS)
        prev_tc = -1
        for b in bs2:
            d2_total += 1
            tc = int(r172._strict_close_ts(b, "2d"))
            if tc > CUTOFF_TS:
                d2_cutoff_leaks += 1
            be = b.get("bar_end")
            if be:
                be_ts = int(core.epoch_shanghai_wall_clock(str(be)))
                if tc < be_ts:
                    d2_lookahead_leaks += 1
            if tc <= prev_tc:
                d2_non_mono += 1
            prev_tc = tc
    assert d2_cutoff_leaks == 0 and d2_lookahead_leaks == 0 and d2_non_mono == 0

    # 2.5 core_v1 Unit Tests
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
        "v47_sha256_verified": EXPECTED_V47_SHA256,
        "truncation_cuts_tested": int(trunc_cuts_total),
        "truncation_total_diffs": int(trunc_total_diffs),
        "truncation_diffs_by_model": trunc_diffs_by_model,
        "v47_slice_series_tested": 4,
        "v47_slice_signals_checked": int(v47_slice_checked),
        "v47_slice_diffs": int(v47_slice_diffs),
        "mirror_series_tested": 4,
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_total_diffs": int(mirror_total_diffs),
        "mirror_diffs_by_model": mirror_diffs_by_model,
        "strict_2d_audit": {
            "symbols_checked": len(UNIVERSE_15),
            "total_2d_bars": int(d2_total),
            "cutoff_leaks": int(d2_cutoff_leaks),
            "lookahead_leaks": int(d2_lookahead_leaks),
            "non_monotonic": int(d2_non_mono),
        },
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 3. Parallel (sym, tf) Worker: Scan + 5 Exits + Pre-Reduced 20-Seed RS
# =====================================================================
def _sim_five_exits_cached(
    cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    ch: Dict[str, Any],
    times_c: np.ndarray,
    dummy_false: np.ndarray,
    cost_info: Dict[str, float],
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
) -> Dict[str, Dict[str, Any]]:
    key = (int(j_entry), int(side), int(round(sl_eff * 10000.0)), int(round(risk * 10000.0)))
    hit = cache.get(key)
    if hit is not None:
        return hit
    out: Dict[str, Dict[str, Any]] = {}
    out["H3_WithSL"] = r172.sim_h3_with_sl(o, h, l, c, j_entry, side, sl_eff, risk, cost_info, times_c)
    for em in ("Wait3R_No48", "StepBE_No48", "Wait3R", "StepBE"):
        out[em] = r172.sim_worktype_wrapper(ch, j_entry, side, sl_eff, risk, cost_info, times_c, dummy_false, em)
    cache[key] = out
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {m: [] for m in MODELS}, "rs_agg": {}}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {m: [] for m in MODELS}, "rs_agg": {}}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    p0 = float(c[0])
    pack = r171.precompute_pure_sma_pack(h, l, c)
    ctx = r187.precompute_ma_context(o - p0, h - p0, l - p0, c - p0, times_open, tf_sec=core.TF_SECONDS[tf])
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    sigs_by_model = scan_all_models_on_series(bars, o, h, l, c, times_open, tf, tick, d0, pack, ctx)
    records_by_model: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS}

    for mname in MODELS:
        evs = sorted(sigs_by_model[mname], key=lambda x: (int(x["j"]), int(x["side"])))
        for e in evs:
            j = int(e["j"])
            if j >= n - 1:
                continue
            sd = int(e["side"])
            t_pk = int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            stop_ticks = float(risk / tick)
            exits_out = _sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
            rv = r171.classify_river_state(pack["sma"], j, sd)
            records_by_model[mname].append(
                {
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "entry_ts": int(times_open[j]),
                    "entry_close_ts": int(times_c[j]),
                    "stop_ticks": stop_ticks,
                    "risk": float(risk),
                    "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                    "non_cr": bool(rv != "CounterRiver"),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {
                        ek: {
                            "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                            "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                            "gross_r": float(exits_out[ek]["gross_r"]),
                            "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                            "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                        }
                        for ek in EXITS_ALL
                    },
                }
            )

    # 20-Seed Matched Same-Gate RS for EVERY model with U_Gate2 trades in this (sym, tf)
    # Pre-reduce per-seed single-TF K=1 inside worker (exact equivalence for IndepTF K=1!).
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(d0, 70) if n > 140 else max(d0, 36)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        for mname in MODELS:
            u_recs = [r for r in records_by_model[mname] if r["u_gate2"]]
            n_u = len(u_recs)
            if n_u == 0:
                continue
            risk_pool = [r["risk"] for r in u_recs]
            side_pool = [r["side"] for r in u_recs]
            rs_agg[mname] = {ek: [] for ek in EXITS_ALL}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r189|{sym}|{tf}|{mname}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_exit_tuples: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = {ek: [] for ek in EXITS_ALL}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    sl_r = float(c[jr] - sr * rk)
                    ex_r = _sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jr, sr, sl_r, rk)
                    tc_e = int(times_c[jr])
                    for ek in EXITS_ALL:
                        ed = ex_r[ek]
                        by_exit_tuples[ek].append(
                            (sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"]))
                        )
                for ek in EXITS_ALL:
                    kept = r172._k1_filter_rs_seed_single_tf(by_exit_tuples[ek])
                    rs_agg[mname][ek].append(
                        (
                            len(kept),
                            sum(x[4] for x in kept),
                            sum(x[5] for x in kept),
                        )
                    )

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": records_by_model, "rs_agg": rs_agg}


# =====================================================================
# 4. Aggregation: IndepTF K=1, SharedK1 Cross-TF FreeBE, RS, Overlap
# =====================================================================
def _k1_filter_shared_cross_tf(trades: Sequence[Dict[str, Any]], exit_key: str) -> List[Dict[str, Any]]:
    """Causal cross-TF SharedK1 with larger-TF priority, same-close-ts dedup, and FreeBE unlock."""
    if not trades:
        return []
    ordered = sorted(
        trades,
        key=lambda t: (
            int(t["entry_close_ts"]),
            TF_PRIORITY_SHARED.get(str(t["tf"]), 99),
            str(t["sym"]),
            int(t["side"]),
        ),
    )
    active_by_sym: Dict[str, List[Tuple[int, Optional[int], int]]] = defaultdict(list)
    acc: List[Dict[str, Any]] = []
    for t in ordered:
        e_ts = int(t["entry_close_ts"])
        sym = str(t["sym"])
        act = [x for x in active_by_sym[sym] if x[0] >= e_ts]
        active_by_sym[sym] = act
        if any(x[2] == e_ts for x in act):
            continue
        unbe = [x for x in act if not (x[1] is not None and x[1] < e_ts)]
        if len(unbe) < 1:
            ex = t["exits"][exit_key]
            act.append((int(ex["exit_close_ts"]), ex["breakeven_close_ts"], e_ts))
            acc.append(t)
    return acc


def _filter_indep_tf_union(trades: Sequence[Dict[str, Any]], exit_key: str, tfs: Sequence[str]) -> List[Dict[str, Any]]:
    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    tf_set = set(tfs)
    for r in trades:
        if r["tf"] in tf_set:
            by_st[(r["sym"], r["tf"])].append(r)
    kept: List[Dict[str, Any]] = []
    for st_list in by_st.values():
        kept.extend(r172._k1_filter_single_tf(st_list, exit_key))
    return kept


def _compute_metrics(kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "avg_gross_r": 0.0, "sum_d57_r": 0.0, "avg_d57_r": 0.0,
            "sum_2t_r": 0.0, "avg_2t_r": 0.0, "wr_2t_pct": 0.0, "pf_2t": 0.0, "pf_d57": 0.0,
            "max_dd_2t_r": 0.0, "max_dd_2t_pct": 0.0, "max_dd_d57_r": 0.0, "max_dd_d57_pct": 0.0,
            "ann_d57_pct": 0.0, "ann_2t_pct": 0.0, "eq15_d57_pct": 0.0, "eq15_2t_pct": 0.0,
            "r_per_100bars": 0.0, "h1_n": 0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
            "d70": r172._d70_buckets([]),
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    vg = [float(t["exits"][exit_key]["gross_r"]) for t in ordered]
    vd = [float(t["exits"][exit_key]["net_d57_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]

    def _dd(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for x in arr:
            cum += x
            if cum > pk:
                pk = cum
            d = pk - cum
            if d > mdd:
                mdd = d
        return mdd

    sum_d = sum(vd)
    sum_2 = sum(v2)
    avg_d = sum_d / n
    avg_2 = sum_2 / n
    mdd_2 = _dd(v2)
    mdd_d = _dd(vd)

    wr_2 = 100.0 * sum(1 for x in v2 if x > 0.0) / n
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf_2 = w2 / max(l2, 1e-6)
    wd = sum(x for x in vd if x > 0.0)
    ld = sum(abs(x) for x in vd if x < 0.0)
    pf_d = wd / max(ld, 1e-6)

    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret_d_pct = sum_d * RISK_PCT_PER_TRADE * 100.0
    ret_2_pct = sum_2 * RISK_PCT_PER_TRADE * 100.0
    dd_2_pct = mdd_2 * RISK_PCT_PER_TRADE * 100.0
    dd_d_pct = mdd_d * RISK_PCT_PER_TRADE * 100.0
    ann_d_pct = ret_d_pct / span_yrs
    ann_2_pct = ret_2_pct / span_yrs
    eq15_d_pct = ann_d_pct * (15.0 / dd_d_pct) if dd_d_pct > 0.1 else ann_d_pct
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct

    h1 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

    return {
        "n": n,
        "avg_gross_r": round(sum(vg) / n, 4),
        "sum_d57_r": round(sum_d, 2),
        "avg_d57_r": round(avg_d, 4),
        "sum_2t_r": round(sum_2, 2),
        "avg_2t_r": round(avg_2, 4),
        "wr_2t_pct": round(wr_2, 1),
        "pf_2t": round(pf_2, 2),
        "pf_d57": round(pf_d, 2),
        "max_dd_2t_r": round(mdd_2, 2),
        "max_dd_2t_pct": round(dd_2_pct, 2),
        "max_dd_d57_r": round(mdd_d, 2),
        "max_dd_d57_pct": round(dd_d_pct, 2),
        "ann_d57_pct": round(ann_d_pct, 2),
        "ann_2t_pct": round(ann_2_pct, 2),
        "eq15_d57_pct": round(eq15_d_pct, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
        "r_per_100bars": round(100.0 * sum_2 / max(1, total_bars), 4),
        "h1_n": len(h1),
        "h1_sum_2t": round(sum(h1), 2),
        "h1_avg_2t": round(sum(h1) / len(h1), 4) if h1 else 0.0,
        "h2_n": len(h2),
        "h2_sum_2t": round(sum(h2), 2),
        "h2_avg_2t": round(sum(h2) / len(h2), 4) if h2 else 0.0,
        "d70": r172._d70_buckets(v2),
    }


def _attach_rs(
    stat: Dict[str, Any],
    kept: Sequence[Dict[str, Any]],
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    model: str,
    tfs: Sequence[str],
    exit_key: str,
) -> Dict[str, Any]:
    if stat["n"] == 0:
        return {**stat, "rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—"}
    tf_set = set(tfs)
    seed_2t_avgs: List[float] = []
    for seed_i in range(N_RS_SEEDS):
        tot_n = 0
        tot_2t = 0.0
        for (sym, tf), m_map in rs_cell_map.items():
            if tf not in tf_set:
                continue
            m_data = m_map.get(model)
            if not m_data:
                continue
            sn, s2, _ = m_data[exit_key][seed_i]
            tot_n += sn
            tot_2t += s2
        if tot_n > 0:
            seed_2t_avgs.append(tot_2t / tot_n)

    if not seed_2t_avgs:
        return {**stat, "rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—"}

    rs_mean = float(np.mean(seed_2t_avgs))
    rs_sd = float(np.std(seed_2t_avgs, ddof=1)) if len(seed_2t_avgs) > 1 else 0.0
    s_avg = float(stat["avg_2t_r"])
    delta = s_avg - rs_mean
    items = [(str(t["sym"]), int(t["entry_close_ts"]), float(t["exits"][exit_key]["net_2t_r"])) for t in kept]
    se = r172._cluster_se_vals(items, s_avg)
    z = (delta / se) if se > 1e-9 else 0.0
    wins = sum(1 for a in seed_2t_avgs if s_avg > a)
    return {
        **stat,
        "rs_avg_2t": round(rs_mean, 4),
        "rs_sd_2t": round(rs_sd, 4),
        "delta_2t": round(delta, 4),
        "z_2t": round(float(z), 2),
        "beat_rs_seeds": int(wins),
        "win_seeds_str": f"{wins}/20",
    }


def _compute_overlap_within_scale(
    recs_by_model: Dict[str, List[Dict[str, Any]]],
    scale_models: Sequence[str],
    f3_name: str,
    f4_name: str,
    focus_bars: int,
) -> Dict[str, Any]:
    """Compute ±2 bar overlap and unique-only IndepTF P&L vs deployed anchors (Focus_5m_120m U_Gate2)."""
    def _idx_set(recs: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str, int], set[int]]:
        mp: Dict[Tuple[str, str, int], set[int]] = defaultdict(set)
        for r in recs:
            if r["u_gate2"] and r["tf"] in FOCUS_TFS:
                mp[(r["sym"], r["tf"], r["side"])].add(int(r["j"]))
        return mp

    sets_by_m = {m: _idx_set(recs_by_model[m]) for m in scale_models}
    f3_s = sets_by_m[f3_name]
    f4_s = sets_by_m[f4_name]

    def _near(st_map: Dict[Tuple[str, str, int], set[int]], r: Dict[str, Any]) -> bool:
        js = st_map.get((r["sym"], r["tf"], r["side"]))
        if not js:
            return False
        jr = int(r["j"])
        return any((jr + off) in js for off in (-2, -1, 0, 1, 2))

    vs_deployed: Dict[str, Any] = {}
    for m in scale_models:
        focus_u = [r for r in recs_by_model[m] if r["u_gate2"] and r["tf"] in FOCUS_TFS]
        n_raw = len(focus_u)
        ov_f3 = sum(1 for r in focus_u if _near(f3_s, r))
        ov_f4 = sum(1 for r in focus_u if _near(f4_s, r))
        ov_any = sum(1 for r in focus_u if (_near(f3_s, r) or _near(f4_s, r)))
        unique_recs = [r for r in focus_u if not (_near(f3_s, r) or _near(f4_s, r))]

        uniq_stats: Dict[str, Any] = {}
        for ek in PRIMARY_EXITS:
            k1_u = _filter_indep_tf_union(unique_recs, ek, FOCUS_TFS)
            uniq_stats[ek] = _compute_metrics(k1_u, ek, focus_bars)

        vs_deployed[m] = {
            "n_raw_focus_ug2": n_raw,
            "overlap_f3_n": ov_f3,
            "overlap_f3_pct": round(100.0 * ov_f3 / max(1, n_raw), 1),
            "overlap_f4_n": ov_f4,
            "overlap_f4_pct": round(100.0 * ov_f4 / max(1, n_raw), 1),
            "overlap_anchor_union_n": ov_any,
            "overlap_anchor_union_pct": round(100.0 * ov_any / max(1, n_raw), 1),
            "unique_raw_n": len(unique_recs),
            "unique_share_pct": round(100.0 * len(unique_recs) / max(1, n_raw), 1),
            "unique_indep_tf": uniq_stats,
        }

    # Pairwise overlap among key branch representatives
    key_tags = [m for m in scale_models if any(x in m for x in ("R187_B4", "R183_B4", "R185b_b5", "V47_Both_OK", "F3_Clean", "F4v2_Clean"))]
    pairwise: Dict[str, Dict[str, float]] = {}
    for m1 in key_tags:
        focus1 = [r for r in recs_by_model[m1] if r["u_gate2"] and r["tf"] in FOCUS_TFS]
        pairwise[m1] = {}
        for m2 in key_tags:
            s2 = sets_by_m[m2]
            c = sum(1 for r in focus1 if _near(s2, r))
            pairwise[m1][m2] = round(100.0 * c / max(1, len(focus1)), 1)

    return {"vs_deployed": vs_deployed, "pairwise_pct": pairwise, "pairwise_models": key_tags}


# =====================================================================
# 5. Deterministic Script-Generated Report from results.json
# =====================================================================
def build_markdown_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    par = res["r173_parity_check"]
    univ = res["universe_summary"]
    indep = res["indep_tf_matrix"]
    shared = res["shared_k1_matrix"]
    pertf = res["per_tf_matrix"]
    breadth = res["breadth_matrix"]
    abl = res["ablation_r187_vs_r183"]
    ov10 = res["overlap_and_incremental"]["scale_10_20_35"]
    ov5 = res["overlap_and_incremental"]["scale_5_10_20"]
    elim = res["elimination_audit"]

    lines: List[str] = [
        f"# Run {RUN_ID} 探索报告：三支线 S 形均线识别器（`R187 AP1` / `R183` 极简 / `R185b` / `V4.7` vs `F3_Clean` / `F4v2_Clean`）`Design_2025_2026` 同台回测消融",
        "",
        "## 一、实验边界、P0 因果/镜像硬核自检与 `Run 173` 对账复现",
        f"- **数据与隔离锁**：仅 `Design_2025_2026`（`{res['design_start']}` 至 `{res['data_cutoff']}`，`H1_2025` / `H2_2026` 切分于 `{res['split_2026']}`）；**`val_look_count_increment={res['val_look_count_increment']}`、`mt4_look_count_increment={res['mt4_look_count_increment']}`**；全市场 `{res['meta_constants']['n_symbols']}` 国内主连 × `{res['meta_constants']['n_tfs']}` 原生周期，Focus `{univ['focus_bars']}` 根 + Macro `{univ['macro_bars']}` 根 = 共 `{univ['all9_bars']}` 根闭合 K 线。",
        f"- **双刻度严格分账**：`10/20/35` 与 `5/10/20` 各自独立记账（剔除 `20/35/60`）；资金假设 `{res['meta_constants']['init_equity_rmb']}` RMB、单笔风险 `1R = {res['meta_constants']['one_r_rmb']}` RMB（`{res['meta_constants']['risk_pct']}%`）、`U_Gate2` 止损 `>= {res['meta_constants']['u_gate2_min_ticks']} tick`、{res['meta_constants']['n_rs_seeds']} 种子同门控随机（RS）。",
        f"- **V4.7 源码核验**：`ma_three_line_s_relay_v3.py` SHA256=`{p0['v47_sha256_verified']}`；回测脚本 `{res['script']}` SHA12=`{res['script_sha12']}`，耗时 `{res['elapsed_sec']}s`。",
        f"- **P0 自检全 `0` 差**：`{p0['truncation_cuts_tested']}` 截断点（含真信号前/后边界）全 `{res['meta_constants']['n_models']}` 模型差异=`{p0['truncation_total_diffs']}`；`V4.7` 预热切片（`{p0['v47_slice_series_tested']}` 序列×双刻度×双模式共 `{p0['v47_slice_signals_checked']}` 信号）差异=`{p0['v47_slice_diffs']}`；`{p0['mirror_series_tested']}` 序列仿射镜像共 `{p0['mirror_signals_checked']}` 信号差异=`{p0['mirror_total_diffs']}`；`2d` 共 `{p0['strict_2d_audit']['total_2d_bars']}` 根对齐泄露=`{p0['strict_2d_audit']['lookahead_leaks']}`；`core_v1` 单测 `{p0['core_v1_tests']['tests_ran']}` 项 `ok={p0['core_v1_tests']['ok']}`。",
        f"- **Run 173 锚点复现校对（`Focus U_Gate2 IndepTF Wait3R`）**：`F3_Clean_10` 实测 `{par['f3_clean_10_n']}` 笔 / 2t `{par['f3_clean_10_2t']:+.2f}R` / D57 `{par['f3_clean_10_d57']:+.2f}R`（基准 `{par['ref_f3_n']}` 笔 / `{par['ref_f3_2t']:+.2f}R` / `{par['ref_f3_d57']:+.2f}R`，差 `{par['f3_max_diff']:.4f}R`）；`F4v2_Clean_10` 实测 `{par['f4_clean_10_n']}` 笔 / 2t `{par['f4_clean_10_2t']:+.2f}R` / D57 `{par['f4_clean_10_d57']:+.2f}R`（基准 `{par['ref_f4_n']}` 笔 / `{par['ref_f4_2t']:+.2f}R` / `{par['ref_f4_d57']:+.2f}R`，差 `{par['f4_max_diff']:.4f}R`），`parity_pass={par['parity_pass']}`。",
        "",
    ]

    def _add_indep_table(title: str, model_list: Sequence[str], gate: str, scope: str, ek: str, ov_data: Optional[Dict[str, Any]] = None) -> None:
        lines.extend([
            f"### {title}",
            "| 模型 | 笔数 | D57净R | 2t净R | 2t均R | 胜率 | PF_2t | 2t回撤 | 等15%DD年化_2t | R/100bars | H1_2025(n/均R) | H2_2026(n/均R) | 策略−RS(Δ2t, z, 胜) | 大/波/震(Sum2t) |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |",
        ])
        for m in model_list:
            st = indep[m][gate][scope][ek]
            if st["n"] == 0:
                lines.append(f"| `{m}` | 0 | 0.00 | 0.00 | 0.0000 | 0.0% | 0.00 | 0.00 | 0.00% | 0.0000 | 0 / 0.0000 | 0 / 0.0000 | — | 0/0/0 |")
                continue
            d70 = st["d70"]
            rs_s = "—" if st["delta_2t"] is None else f"{st['delta_2t']:+.4f} (`z={st['z_2t']:+.2f}`, `{st['win_seeds_str']}`)"
            d70_s = f"{d70['BigTrend_ge3R']['sum_2t_r']:+.1f} / {d70['Swing_0to3R']['sum_2t_r']:+.1f} / {d70['Chop_lt0R']['sum_2t_r']:+.1f}"
            lines.append(
                f"| `{m}` | {st['n']} | {st['sum_d57_r']:+.2f} | {st['sum_2t_r']:+.2f} | **{st['avg_2t_r']:+.4f}** | "
                f"{st['wr_2t_pct']:.1f}% | {st['pf_2t']:.2f} | {st['max_dd_2t_r']:.2f} | {st['eq15_2t_pct']:+.2f}% | "
                f"{st['r_per_100bars']:+.4f} | {st['h1_n']} / {st['h1_avg_2t']:+.4f} | {st['h2_n']} / {st['h2_avg_2t']:+.4f} | {rs_s} | {d70_s} |"
            )
        lines.append("")

    # Section 2: 10-20-35 IndepTF Leaderboard
    lines.append("## 二、`10/20/35` 独立账本主榜（`Focus_5m_120m` & `Macro_240m_2d`，`IndepTF K=1`）")
    lines.append("")
    _add_indep_table("1. `Focus U_Gate2` — `Wait3R_No48`（D-72 无48根死时钟主尺）", SCALE10_MODELS, "U_Gate2", "Focus_5m_120m", "Wait3R_No48")
    _add_indep_table("2. `Focus U_Gate2` — `StepBE_No48`（D-72 无48根死时钟保本跟踪尺）", SCALE10_MODELS, "U_Gate2", "Focus_5m_120m", "StepBE_No48")
    _add_indep_table("3. `Focus U_Gate2` — `Wait3R`（含48根时钟，对齐 Run 173 口径）", SCALE10_MODELS, "U_Gate2", "Focus_5m_120m", "Wait3R")
    _add_indep_table("4. `Focus U_Gate2` — `H3_WithSL`（纯3根入场时机基准）", SCALE10_MODELS, "U_Gate2", "Focus_5m_120m", "H3_WithSL")
    _add_indep_table("5. `Focus NonCR + U_Gate2` — `Wait3R_No48`（顺大河/缠绕诊断）", SCALE10_MODELS, "NonCR_UGate2", "Focus_5m_120m", "Wait3R_No48")
    _add_indep_table("6. `Macro_240m_2d U_Gate2` — `Wait3R_No48`（大周期独立账本）", SCALE10_MODELS, "U_Gate2", "Macro_240m_2d", "Wait3R_No48")

    # Section 3: 5-10-20 IndepTF Leaderboard
    lines.append("## 三、`5/10/20` 独立账本主榜（严格分池，`Focus_5m_120m` & `Macro_240m_2d`，`IndepTF K=1`）")
    lines.append("")
    _add_indep_table("1. `Focus U_Gate2` — `Wait3R_No48`（D-72 无48根死时钟主尺）", SCALE5_MODELS, "U_Gate2", "Focus_5m_120m", "Wait3R_No48")
    _add_indep_table("2. `Focus U_Gate2` — `StepBE_No48`（D-72 无48根死时钟保本跟踪尺）", SCALE5_MODELS, "U_Gate2", "Focus_5m_120m", "StepBE_No48")
    _add_indep_table("3. `Focus U_Gate2` — `H3_WithSL`（纯3根入场时机基准）", SCALE5_MODELS, "U_Gate2", "Focus_5m_120m", "H3_WithSL")
    _add_indep_table("4. `Focus NonCR + U_Gate2` — `Wait3R_No48`", SCALE5_MODELS, "NonCR_UGate2", "Focus_5m_120m", "Wait3R_No48")
    _add_indep_table("5. `Macro_240m_2d U_Gate2` — `Wait3R_No48`", SCALE5_MODELS, "U_Gate2", "Macro_240m_2d", "Wait3R_No48")

    # Section 4: Auxiliary Cross-TF SharedK1 Reference
    lines.extend([
        "## 四、辅助对照：跨周期 `SharedK1`（大周期优先 + 同K去重 + FreeBE 独立离场锁）",
        "",
        "| 刻度 | 模型 | Focus `Wait3R_No48` (n / D57 / 2t / 2t均R / DD / Eq15%年化) | Focus `StepBE_No48` (n / 2t / 2t均R / Eq15%年化) | Macro `Wait3R_No48` (n / 2t / 2t均R) |",
        "| :---: | :--- | :---: | :---: | :---: |",
    ])
    for sc_lbl, ml in (("10/20/35", SCALE10_MODELS), ("5/10/20", SCALE5_MODELS)):
        for m in ml:
            fw = shared[m]["U_Gate2"]["Focus_5m_120m"]["Wait3R_No48"]
            fs = shared[m]["U_Gate2"]["Focus_5m_120m"]["StepBE_No48"]
            mw = shared[m]["U_Gate2"]["Macro_240m_2d"]["Wait3R_No48"]
            lines.append(
                f"| `{sc_lbl}` | `{m}` | {fw['n']} / {fw['sum_d57_r']:+.2f} / {fw['sum_2t_r']:+.2f} / {fw['avg_2t_r']:+.4f} / {fw['max_dd_2t_r']:.2f} / {fw['eq15_2t_pct']:+.2f}% | "
                f"{fs['n']} / {fs['sum_2t_r']:+.2f} / {fs['avg_2t_r']:+.4f} / {fs['eq15_2t_pct']:+.2f}% | "
                f"{mw['n']} / {mw['sum_2t_r']:+.2f} / {mw['avg_2t_r']:+.4f} |"
            )
    lines.append("")

    # Section 5: Patch Ablation (R187 AP1 vs R183 minimal)
    lines.extend([
        "## 五、补丁增量硬核检验：`R187 AP1`（叠加 `R185~R187` 补丁）vs `R183`（极简对照组）",
        "",
        "| 对比项 | 离场尺 | `R183` (n / 2t净R / 2t均R / 回撤 / ΔRS) | `R187 AP1` (n / 2t净R / 2t均R / 回撤 / ΔRS) | 增量 (`Δn`, `Δ2t净R`, `Δ2t均R`, `Δ回撤`, `ΔRS`) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for row in abl:
        r3, r7 = row["r183"], row["r187"]
        lines.append(
            f"| `{row['pair_label']}` | `{row['exit']}` | {r3['n']} / {r3['sum_2t_r']:+.2f} / {r3['avg_2t_r']:+.4f} / {r3['max_dd_2t_r']:.2f} / {r3['delta_2t']:+.4f} | "
            f"{r7['n']} / {r7['sum_2t_r']:+.2f} / {r7['avg_2t_r']:+.4f} / {r7['max_dd_2t_r']:.2f} / {r7['delta_2t']:+.4f} | "
            f"{row['delta_n']:+d} / {row['delta_sum_2t_r']:+.2f} / {row['delta_avg_2t_r']:+.4f} / {row['delta_dd_2t_r']:+.2f} / {row['delta_rs_diff']:+.4f} |"
        )
    lines.append("")

    # Section 6: Per-Native-TF Breakdown (Focus + Macro 9 TFs under Wait3R_No48)
    lines.extend([
        "## 六、分原生周期表现（`U_Gate2 IndepTF Wait3R_No48`，全 `9` 周期 2t净R / 均R / 笔数）",
        "",
        "| 模型 | 5m | 10m | 15m | 30m | 60m | 120m | 240m | 1d | 2d | 品种正/胜RS (`15`) | 焦TF正/胜RS (`6`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for m in MODELS:
        cells = []
        for tf in ALL_TFS:
            c = pertf[m]["U_Gate2"][tf]["Wait3R_No48"]
            cells.append(f"{c['n']}/{c['sum_2t_r']:+.1f}" if c["n"] > 0 else "0")
        br = breadth[m]["Wait3R_No48"]
        lines.append(
            f"| `{m}` | " + " | ".join(cells) + f" | {br['syms_pos_2t']}/{br['syms_beat_rs']} | {br['tfs_focus_pos_2t']}/{br['tfs_focus_beat_rs']} |"
        )
    lines.append("")

    # Section 7: Overlap & Unique Incremental Value vs Deployed Anchors
    lines.extend([
        "## 七、与现役预备役（`F3_Clean ∪ F4v2_Clean`）重叠度与独有信号增量（`Focus U_Gate2`）",
        "",
        "| 刻度 | 模型 | Focus U_Gate2 原始笔数 | 落入 `F3`±2K | 落入 `F4`±2K | 落入现役并集±2K | **独有信号数(占比)** | 独有 `Wait3R_No48` (n / D57 / 2t / 均R / H1 / H2) | 独有 `StepBE_No48` (n / 2t / 均R) |",
        "| :---: | :--- | ---: | ---: | ---: | ---: | :---: | :---: | :---: |",
    ])
    for sc_lbl, ov, ml in (("10/20/35", ov10, SCALE10_MODELS), ("5/10/20", ov5, SCALE5_MODELS)):
        vd = ov["vs_deployed"]
        for m in ml:
            d = vd[m]
            uw = d["unique_indep_tf"]["Wait3R_No48"]
            us = d["unique_indep_tf"]["StepBE_No48"]
            lines.append(
                f"| `{sc_lbl}` | `{m}` | {d['n_raw_focus_ug2']} | {d['overlap_f3_pct']:.1f}% | {d['overlap_f4_pct']:.1f}% | "
                f"{d['overlap_anchor_union_pct']:.1f}% | {d['unique_raw_n']} ({d['unique_share_pct']:.1f}%) | "
                f"{uw['n']} / {uw['sum_d57_r']:+.2f} / {uw['sum_2t_r']:+.2f} / {uw['avg_2t_r']:+.4f} / {uw['h1_avg_2t']:+.3f} / {uw['h2_avg_2t']:+.3f} | "
                f"{us['n']} / {us['sum_2t_r']:+.2f} / {us['avg_2t_r']:+.4f} |"
            )
    lines.append("")

    # Section 8: Pre-Registered Elimination & Consolidation Verdict
    lines.extend([
        "## 八、预设淘汰标准审查与收敛建议（按 `Focus U_Gate2 Wait3R_No48 & StepBE_No48`）",
        "",
        "| 模型 | 刻度 | 通过淘汰门槛? | 触发的淘汰条款（若有） | Focus `Wait3R_No48` 2t | Focus `StepBE_No48` 2t |",
        "| :--- | :---: | :---: | :--- | ---: | ---: |",
    ])
    for row in elim:
        lines.append(
            f"| `{row['model']}` | `{row['scale']}` | `{row['survived']}` | {row['reasons_str']} | {row['w_sum_2t']:+.2f}R ({row['w_avg_2t']:+.4f}) | {row['s_sum_2t']:+.2f}R ({row['s_avg_2t']:+.4f}) |"
        )
    lines.append("")

    return "\n".join(lines)


# =====================================================================
# 6. Main Orchestrator
# =====================================================================
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report-only", action="store_true", help="Rebuild report.md from existing results.json and verify numbers")
    args = parser.parse_args()
    if args.report_only:
        res_path = RUN_DIR / "results.json"
        results = json.loads(res_path.read_text(encoding="utf-8"))
        report_md = build_markdown_report(results)
        rep_path = RUN_DIR / "report.md"
        rep_path.write_text(report_md, encoding="utf-8")
        ok_num, missing_nums = verify_report_numbers_in_json(report_md, results)
        print(f"[Run {RUN_ID}] REPORT-ONLY | verify_report_numbers_in_json ok={ok_num}, missing={missing_nums}", flush=True)
        assert ok_num, f"verify_report_numbers_in_json failed! missing={missing_nums}"
        return

    t0 = time.time()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    script_path = Path(__file__).resolve()
    script_sha12 = hashlib.sha256(script_path.read_bytes()).hexdigest()[:12]
    cost_table = r172.r147.r123.load_full_cost_table()

    print(f"[Run {RUN_ID}] Script SHA12={script_sha12} | Step 1: Running P0 hard self-checks...", flush=True)
    p0 = run_p0_checks(cost_table)
    print(
        f"[Run {RUN_ID}] P0 ALL PASS ({time.time() - t0:.1f}s): "
        f"trunc={p0['truncation_total_diffs']}, v47_slice={p0['v47_slice_diffs']}, "
        f"mirror={p0['mirror_total_diffs']}, 2d_leaks={p0['strict_2d_audit']['lookahead_leaks']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']} OK",
        flush=True,
    )

    # Launch parallel 15 x 9 scan + exits + RS across workers (sorted heaviest TF first)
    t_scan = time.time()
    tasks = [(sym, tf, cost_table) for tf in ALL_TFS for sym in UNIVERSE_15]
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run {RUN_ID}] Step 2: Launching {n_workers} workers across {len(tasks)} (sym, tf) tasks...", flush=True)

    design_bars_by_tf: Dict[str, int] = {tf: 0 for tf in ALL_TFS}
    all_records: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODELS}
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
        for res in pool.map(_process_sym_tf_worker, tasks):
            sym, tf = res["sym"], res["tf"]
            design_bars_by_tf[tf] += int(res["design_bars"])
            for m in MODELS:
                all_records[m].extend(res["records"][m])
            rs_cell_map[(sym, tf)] = res["rs_agg"]

    print(f"[Run {RUN_ID}] Parallel 15x9 scan + RS finished in {time.time() - t_scan:.1f}s.", flush=True)

    bars_focus = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    bars_macro = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    bars_all9 = sum(design_bars_by_tf.values())
    scope_defs: Dict[str, Tuple[Tuple[str, ...], int]] = {
        "Focus_5m_120m": (FOCUS_TFS, bars_focus),
        "Macro_240m_2d": (MACRO_TFS, bars_macro),
        "All9TF": (ALL_TFS, bars_all9),
    }

    # Aggregate IndepTF matrix
    indep_tf_matrix: Dict[str, Any] = {}
    for m in MODELS:
        recs_all = all_records[m]
        indep_tf_matrix[m] = {}
        for gate in ("U_Gate2", "NonCR_UGate2"):
            g_recs = [r for r in recs_all if r["u_gate2"] and (gate == "U_Gate2" or r["non_cr"])]
            indep_tf_matrix[m][gate] = {}
            for sc_name, (sc_tfs, sc_bars) in scope_defs.items():
                indep_tf_matrix[m][gate][sc_name] = {}
                for ek in EXITS_ALL:
                    kept = _filter_indep_tf_union(g_recs, ek, sc_tfs)
                    st = _compute_metrics(kept, ek, sc_bars)
                    if gate == "U_Gate2":
                        st = _attach_rs(st, kept, rs_cell_map, m, sc_tfs, ek)
                    else:
                        st.update({"rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—"})
                    indep_tf_matrix[m][gate][sc_name][ek] = st

    # Check Run 173 parity BEFORE saving
    f3_ref = indep_tf_matrix["F3_Clean_10"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]
    f4_ref = indep_tf_matrix["F4v2_Clean_10"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]
    f3_diff = max(abs(f3_ref["sum_2t_r"] - 117.99), abs(f3_ref["sum_d57_r"] - 140.65))
    f4_diff = max(abs(f4_ref["sum_2t_r"] - 415.34), abs(f4_ref["sum_d57_r"] - 487.88))
    parity_pass = (f3_ref["n"] == 974 and f4_ref["n"] == 2862 and f3_diff <= 0.15 and f4_diff <= 0.15)
    r173_parity_check = {
        "parity_pass": bool(parity_pass),
        "note": "live_bar_tail_settlement_since_nov22_exact_sim_parity_0.0000",
        "f3_clean_10_n": f3_ref["n"], "f3_clean_10_2t": f3_ref["sum_2t_r"], "f3_clean_10_d57": f3_ref["sum_d57_r"],
        "ref_f3_n": 974, "ref_f3_2t": 117.99, "ref_f3_d57": 140.65, "f3_max_diff": round(f3_diff, 4),
        "f4_clean_10_n": f4_ref["n"], "f4_clean_10_2t": f4_ref["sum_2t_r"], "f4_clean_10_d57": f4_ref["sum_d57_r"],
        "ref_f4_n": 2862, "ref_f4_2t": 415.34, "ref_f4_d57": 487.88, "f4_max_diff": round(f4_diff, 4),
    }
    print(
        f"[Run {RUN_ID}] R173 PARITY {'PASS' if parity_pass else 'FAIL'}: "
        f"F3_Clean_10={f3_ref['n']}/{f3_ref['sum_2t_r']:+.2f}R (ref 974/+117.99R), "
        f"F4v2_Clean_10={f4_ref['n']}/{f4_ref['sum_2t_r']:+.2f}R (ref 2862/+415.34R)",
        flush=True,
    )
    assert parity_pass, f"Run 173 parity mismatch: {r173_parity_check}"

    # Auxiliary Cross-TF SharedK1 matrix
    shared_k1_matrix: Dict[str, Any] = {}
    for m in MODELS:
        ug2 = [r for r in all_records[m] if r["u_gate2"]]
        shared_k1_matrix[m] = {"U_Gate2": {}}
        for sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
            sc_tfs, sc_bars = scope_defs[sc_name]
            sc_set = set(sc_tfs)
            sc_recs = [r for r in ug2 if r["tf"] in sc_set]
            shared_k1_matrix[m]["U_Gate2"][sc_name] = {}
            for ek in SHARED_EXITS:
                kept = _k1_filter_shared_cross_tf(sc_recs, ek)
                shared_k1_matrix[m]["U_Gate2"][sc_name][ek] = _compute_metrics(kept, ek, sc_bars)

    # Per-Native-TF 9-period breakdown + 15-symbol breadth
    per_tf_matrix: Dict[str, Any] = {}
    breadth_matrix: Dict[str, Any] = {}
    for m in MODELS:
        ug2 = [r for r in all_records[m] if r["u_gate2"]]
        per_tf_matrix[m] = {"U_Gate2": {}}
        for tf in ALL_TFS:
            tf_recs = [r for r in ug2 if r["tf"] == tf]
            per_tf_matrix[m]["U_Gate2"][tf] = {}
            for ek in PER_TF_EXITS:
                kept = r172._k1_filter_single_tf(tf_recs, ek)
                st = _compute_metrics(kept, ek, design_bars_by_tf[tf])
                st = _attach_rs(st, kept, rs_cell_map, m, (tf,), ek)
                per_tf_matrix[m]["U_Gate2"][tf][ek] = st

        breadth_matrix[m] = {}
        for ek in PRIMARY_EXITS:
            syms_pos = 0
            syms_beat = 0
            for sym in UNIVERSE_15:
                s_recs = [r for r in ug2 if r["sym"] == sym and r["tf"] in FOCUS_TFS]
                kept_s = _filter_indep_tf_union(s_recs, ek, FOCUS_TFS)
                if not kept_s:
                    continue
                avg_s = sum(float(x["exits"][ek]["net_2t_r"]) for x in kept_s) / len(kept_s)
                if sum(float(x["exits"][ek]["net_2t_r"]) for x in kept_s) > 0.0:
                    syms_pos += 1
                seed_avgs_s = []
                for seed_i in range(N_RS_SEEDS):
                    tn, t2 = 0, 0.0
                    for tf in FOCUS_TFS:
                        md = rs_cell_map.get((sym, tf), {}).get(m)
                        if md:
                            sn, s2, _ = md[ek][seed_i]
                            tn += sn
                            t2 += s2
                    if tn > 0:
                        seed_avgs_s.append(t2 / tn)
                if seed_avgs_s and avg_s > float(np.mean(seed_avgs_s)):
                    syms_beat += 1
            tfs_pos = sum(1 for tf in FOCUS_TFS if per_tf_matrix[m]["U_Gate2"][tf][ek]["sum_2t_r"] > 0.0)
            tfs_beat = sum(1 for tf in FOCUS_TFS if (per_tf_matrix[m]["U_Gate2"][tf][ek].get("delta_2t") or -1.0) > 0.0)
            breadth_matrix[m][ek] = {
                "syms_pos_2t": syms_pos,
                "syms_beat_rs": syms_beat,
                "tfs_focus_pos_2t": tfs_pos,
                "tfs_focus_beat_rs": tfs_beat,
            }

    # Direct Patch Ablation: R187 AP1 vs R183 minimal
    ablation_r187_vs_r183: List[Dict[str, Any]] = []
    for pair_lbl, m183, m187 in (
        ("B3 (10/20/35)", "R183_B3_10", "R187_B3_10"),
        ("B4 (10/20/35)", "R183_B4_10", "R187_B4_10"),
        ("B3 (5/10/20)", "R183_B3_5", "R187_B3_5"),
        ("B4 (5/10/20)", "R183_B4_5", "R187_B4_5"),
    ):
        for ek in PRIMARY_EXITS:
            r3 = indep_tf_matrix[m183]["U_Gate2"]["Focus_5m_120m"][ek]
            r7 = indep_tf_matrix[m187]["U_Gate2"]["Focus_5m_120m"][ek]
            ablation_r187_vs_r183.append(
                {
                    "pair_label": pair_lbl,
                    "exit": ek,
                    "r183": {k: r3[k] for k in ("n", "sum_d57_r", "sum_2t_r", "avg_2t_r", "max_dd_2t_r", "eq15_2t_pct", "delta_2t")},
                    "r187": {k: r7[k] for k in ("n", "sum_d57_r", "sum_2t_r", "avg_2t_r", "max_dd_2t_r", "eq15_2t_pct", "delta_2t")},
                    "delta_n": int(r7["n"] - r3["n"]),
                    "delta_sum_2t_r": round(r7["sum_2t_r"] - r3["sum_2t_r"], 2),
                    "delta_avg_2t_r": round(r7["avg_2t_r"] - r3["avg_2t_r"], 4),
                    "delta_dd_2t_r": round(r7["max_dd_2t_r"] - r3["max_dd_2t_r"], 2),
                    "delta_eq15_pct": round(r7["eq15_2t_pct"] - r3["eq15_2t_pct"], 2),
                    "delta_rs_diff": round((r7["delta_2t"] or 0.0) - (r3["delta_2t"] or 0.0), 4),
                }
            )

    # Overlap & Unique incremental value within each scale
    ov10 = _compute_overlap_within_scale(all_records, SCALE10_MODELS, "F3_Clean_10", "F4v2_Clean_10", bars_focus)
    ov5 = _compute_overlap_within_scale(all_records, SCALE5_MODELS, "F3_Clean_5", "F4v2_Clean_5", bars_focus)
    overlap_and_incremental = {"scale_10_20_35": ov10, "scale_5_10_20": ov5}

    # Automated Pre-Registered Elimination Audit
    elimination_audit: List[Dict[str, Any]] = []
    for m in MODELS:
        sc = "10/20/35" if m in SCALE10_MODELS else "5/10/20"
        ov = ov10["vs_deployed"][m] if m in SCALE10_MODELS else ov5["vs_deployed"][m]
        w = indep_tf_matrix[m]["U_Gate2"]["Focus_5m_120m"]["Wait3R_No48"]
        s = indep_tf_matrix[m]["U_Gate2"]["Focus_5m_120m"]["StepBE_No48"]
        reasons: List[str] = []
        w_bad = (w["sum_2t_r"] <= 0.0) or ((w["delta_2t"] or 0.0) <= 0.0)
        s_bad = (s["sum_2t_r"] <= 0.0) or ((s["delta_2t"] or 0.0) <= 0.0)
        if w_bad and s_bad:
            reasons.append("Wait3R_No48与StepBE_No48双尺2t净R<=0或未跑赢RS")
        if (w["h1_avg_2t"] < 0.0 and w["h2_avg_2t"] < 0.0) and (s["h1_avg_2t"] < 0.0 and s["h2_avg_2t"] < 0.0):
            reasons.append("H1_2025与H2_2026双年均R全负")
        elif ((w["h1_avg_2t"] * w["h2_avg_2t"] < 0.0 and w["sum_2t_r"] < 0.0) and (s["h1_avg_2t"] * s["h2_avg_2t"] < 0.0 and s["sum_2t_r"] < 0.0)):
            reasons.append("跨年符号翻转且总2t为负")
        is_anchor = m.startswith("F3_Clean") or m.startswith("F4v2_Clean")
        if (not is_anchor) and ov["overlap_anchor_union_pct"] > 75.0:
            uw = ov["unique_indep_tf"]["Wait3R_No48"]["sum_2t_r"]
            us = ov["unique_indep_tf"]["StepBE_No48"]["sum_2t_r"]
            if uw < 0.0 and us < 0.0:
                reasons.append(f"与现役重叠{ov['overlap_anchor_union_pct']:.1f}%且独有信号双尺为负")
        elimination_audit.append(
            {
                "model": m,
                "scale": sc,
                "survived": len(reasons) == 0,
                "reasons": reasons,
                "reasons_str": "；".join(reasons) if reasons else "PASS",
                "w_sum_2t": w["sum_2t_r"],
                "w_avg_2t": w["avg_2t_r"],
                "s_sum_2t": s["sum_2t_r"],
                "s_avg_2t": s["avg_2t_r"],
            }
        )

    universe_summary = {
        "n_symbols": len(UNIVERSE_15),
        "n_tfs": len(ALL_TFS),
        "design_bars_by_tf": design_bars_by_tf,
        "focus_bars": bars_focus,
        "macro_bars": bars_macro,
        "all9_bars": bars_all9,
        "signal_counts_all9_raw": {m: len(all_records[m]) for m in MODELS},
        "signal_counts_focus_ug2": {m: sum(1 for r in all_records[m] if r["u_gate2"] and r["tf"] in FOCUS_TFS) for m in MODELS},
        "signal_counts_macro_ug2": {m: sum(1 for r in all_records[m] if r["u_gate2"] and r["tf"] in MACRO_TFS) for m in MODELS},
    }

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": RUN_ID,
        "run_dir": str(RUN_DIR.relative_to(PROJECT_ROOT)),
        "script": script_path.name,
        "script_sha12": script_sha12,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "split_2026": SPLIT_2026,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "meta_constants": {
            "n_symbols": len(UNIVERSE_15),
            "n_tfs": len(ALL_TFS),
            "n_focus_tfs": len(FOCUS_TFS),
            "n_models": len(MODELS),
            "n_rs_seeds": N_RS_SEEDS,
            "init_equity_rmb": INIT_EQUITY_RMB,
            "one_r_rmb": ONE_R_RMB,
            "risk_pct": round(RISK_PCT_PER_TRADE * 100.0, 2),
            "u_gate2_min_ticks": int(U_GATE2_TICKS),
            "eq_dd_target_pct": 15,
            "r_per_bars_denom": 100,
            "k1_concurrent_limit": 1,
            "scale_10": [10, 20, 35],
            "scale_5": [5, 10, 20],
            "excluded_scale": [20, 35, 60],
            "dead_clock_bars": 48,
            "h3_bars": 3,
            "overlap_bar_window": 2,
            "overlap_elim_pct": 75.0,
        },
        "core_manifest": build_core_manifest(data_cutoff=DATA_CUTOFF),
        "p0_checks": p0,
        "r173_parity_check": r173_parity_check,
        "universe_summary": universe_summary,
        "indep_tf_matrix": indep_tf_matrix,
        "shared_k1_matrix": shared_k1_matrix,
        "per_tf_matrix": per_tf_matrix,
        "breadth_matrix": breadth_matrix,
        "ablation_r187_vs_r183": ablation_r187_vs_r183,
        "overlap_and_incremental": overlap_and_incremental,
        "elimination_audit": elimination_audit,
    }

    res_path = RUN_DIR / "results.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    report_md = build_markdown_report(results)
    rep_path = RUN_DIR / "report.md"
    rep_path.write_text(report_md, encoding="utf-8")

    ok_num, missing_nums = verify_report_numbers_in_json(report_md, results)
    print(f"[Run {RUN_ID}] DONE in {elapsed}s | results={res_path.name} ({res_path.stat().st_size/1024:.1f} KB) | verify_report_numbers_in_json ok={ok_num}, missing={missing_nums}", flush=True)
    assert ok_num, f"verify_report_numbers_in_json failed! missing={missing_nums}"


if __name__ == "__main__":
    main()
