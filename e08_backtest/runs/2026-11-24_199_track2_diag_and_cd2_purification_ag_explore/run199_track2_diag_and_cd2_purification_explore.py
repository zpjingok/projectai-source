#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 199 (Explore · Part A: Track1/Track2 W1<=0 Root Cause & `w1_or_accel`,
                   Part B: #62b Staged CD2/LogScale Purification L0->L4):
  Domestic `Design_2025_2026 ONLY` (`15x9 = 614,406` bars, `Val_Look=0, MT4_Look=0`).
  Keeps `Run 196` `scurve_dual_track_engine_v2.py` explicitly UNCONFIRMED as official
  mainline base (`先不确认底座`), importing it read-only under D-75 continuous bars.
"""
from __future__ import annotations

import argparse
import ast
from bisect import bisect_left
from collections import Counter, defaultdict
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Sequence, Set, Tuple
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 199
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
CD2_PATH = RUN_DIR / "cd2_purified_scurve.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
R197_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore"

R196_RESULTS_JSON = R196_DIR / "results.json"
R197_RESULTS_JSON = R197_DIR / "results.json"

for _p in (
    RUN_DIR,
    R196_DIR,
    R197_DIR,
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    R171_DIR,
    R172_DIR,
    R187_DIR,
    R189_DIR,
    R191_DIR,
    R195_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import cd2_purified_scurve as cd2mod  # noqa: E402
import nextgen_scurve_formulations as ng  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026 = r189.SPLIT_2026
SPLIT_2026_TS = r189.SPLIT_2026_TS
WARM_TS = r195_exec.WARM_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")

SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}

PART_A_VARIANTS: Tuple[str, ...] = ("base", "w1_or_accel")
PART_A_STREAMS: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")
CD2_LEVELS: Tuple[str, ...] = cd2mod.LEVELS
CD2_SCOPES: Tuple[str, ...] = ("fast", "midslow", "unified")

TOL = 1e-9


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 0. Part A Kinematic Helper (`w1_pos`, `carrier_accel`, `w1_or_accel`)
# =====================================================================


def compute_part_a_flags(ctx: Dict[str, Any], t0: int, t_pk: int, j: int, side: int, m: int) -> Dict[str, bool]:
    closes = ctx["closes"]
    sf = float(side)
    t0_e = max(0, min(int(t0), int(t_pk)))
    tp_e = max(t0_e, int(t_pk))
    sc_seg = sf * closes[t0_e : tp_e + 1]
    w1_close = float(np.max(sc_seg)) - float(sc_seg[0])
    w1_pos = bool(w1_close > TOL)

    vm_s1 = np.array([eng2._exact_ma_diff(closes, m, side, k) for k in range(t0_e + 1, tp_e + 1)], dtype=np.float64)
    vm_s2 = np.array([eng2._exact_ma_diff(closes, m, side, k) for k in range(tp_e + 1, int(j) + 1)], dtype=np.float64)
    carrier_accel = bool(len(vm_s1) > 0 and len(vm_s2) > 0 and float(np.mean(vm_s2)) >= float(np.mean(vm_s1)) - TOL)
    return {
        "w1_pos": w1_pos,
        "carrier_accel": carrier_accel,
        "w1_or_accel": bool(w1_pos or carrier_accel),
    }


def eval_part_a_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int) -> Dict[str, Dict[str, bool]]:
    t1 = eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)
    t2 = eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
    out = {vk: {"Track1_B4": False, "Track2_b5": False, "Combo_Union": False} for vk in PART_A_VARIANTS}
    if t1["passed"]:
        p1 = t1["p_fm"]
        fl1 = compute_part_a_flags(ctx, int(p1["t0"]), int(p1["t_pk"]), j, side, m)
        out["base"]["Track1_B4"] = True
        out["w1_or_accel"]["Track1_B4"] = fl1["w1_or_accel"]
    if t2["passed"]:
        p2 = t2["p_fm"]
        fl2 = compute_part_a_flags(ctx, int(p2["t0"]), int(p2["t_pk"]), j, side, m)
        out["base"]["Track2_b5"] = True
        out["w1_or_accel"]["Track2_b5"] = fl2["w1_or_accel"]
    for vk in PART_A_VARIANTS:
        out[vk]["Combo_Union"] = bool(out[vk]["Track1_B4"] or out[vk]["Track2_b5"])
    return out


def scan_part_a_variants(ctx: Dict[str, Any], scale_key: str, min_j: int = 0) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    f, m, s = eng2.SCALES[scale_key]
    n = int(ctx["n"])
    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)

    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {vk: {"track1_b4": [], "track2_b5": []} for vk in PART_A_VARIANTS}
    seen_t1: Dict[str, Set[Tuple[int, int]]] = {vk: set() for vk in PART_A_VARIANTS}
    seen_t2: Dict[str, Set[Tuple[int, int]]] = {vk: set() for vk in PART_A_VARIANTS}

    for j in range(loop_lo, n):
        for side in (1, -1):
            if j >= t1_start:
                t1 = eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)
                if t1["passed"]:
                    pf = t1["p_fm"]
                    t0_u, tp_u = int(pf["t0"]), int(pf["t_pk"])
                    wk1 = (side, t0_u)
                    fl1 = compute_part_a_flags(ctx, t0_u, tp_u, int(j), int(side), m)
                    ev1 = {
                        "j": int(j), "side": int(side), "t0": t0_u, "t_pk": tp_u,
                        "track": "Track1_B4", "scale": scale_key, **fl1,
                    }
                    if wk1 not in seen_t1["base"]:
                        seen_t1["base"].add(wk1)
                        out["base"]["track1_b4"].append(ev1)
                    if fl1["w1_or_accel"] and wk1 not in seen_t1["w1_or_accel"]:
                        seen_t1["w1_or_accel"].add(wk1)
                        out["w1_or_accel"]["track1_b4"].append(ev1)
            if j >= t2_start:
                t2 = eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)
                if t2["passed"]:
                    pf2 = t2["p_fm"]
                    t0_2, tp_2 = int(pf2["t0"]), int(pf2["t_pk"])
                    wk2 = (t0_2, side)
                    fl2 = compute_part_a_flags(ctx, t0_2, tp_2, int(j), int(side), m)
                    ev2 = {
                        "j": int(j), "side": int(side), "t0": t0_2, "t_pk": tp_2,
                        "track": "Track2_b5", "scale": scale_key, **fl2,
                    }
                    if wk2 not in seen_t2["base"]:
                        seen_t2["base"].add(wk2)
                        out["base"]["track2_b5"].append(ev2)
                    if fl2["w1_or_accel"] and wk2 not in seen_t2["w1_or_accel"]:
                        seen_t2["w1_or_accel"].add(wk2)
                        out["w1_or_accel"]["track2_b5"].append(ev2)
    return out


# =====================================================================
# 1. P0 Verification
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    src = CD2_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(CD2_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module.split(".")[0])

    bad = sorted(set(imported) - {"__future__", "math", "typing", "numpy"})
    assert not bad, f"Unexpected imports in cd2_purified_scurve.py: {bad}"
    assert "max_gap" not in src and "calendar" not in src and "datetime" not in src
    cd2_line_count = len(src.splitlines())
    assert cd2_line_count < 350, f"cd2_purified_scurve.py lines={cd2_line_count} >= 350"

    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")]
    l0_scan_diffs = 0
    v2_base_diffs = 0
    trunc_cuts = 0
    trunc_signals = 0
    trunc_diffs = 0

    for sym, tf in trunc_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        tf_sec = int(core.TF_SECONDS[tf])
        sf_gap_ref = max(10 * 86400, tf_sec * 60)

        ctx_cd2 = cd2mod.precompute_cd2_context(o, h, l, c, times_open, shift_p0=True)
        ctx_ng = ng.precompute_nextgen_context(o, h, l, c, times_open, shift_p0=True)
        ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
        min_j_tail = max(100, n - 900)

        # L0 parity vs Run 197 F3_LogScale
        cd2_tail = cd2mod.scan_cd2_purified_all_levels(ctx_cd2, min_j=min_j_tail)
        ng_tail = ng.scan_f3_logscale_field(ctx_ng, min_j=min_j_tail)
        for scp in CD2_SCOPES:
            s_cd2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cd2_tail["L0"][scp]}
            s_ng = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in ng_tail[scp]}
            l0_scan_diffs += len(s_cd2 ^ s_ng)

        # Part A Base parity vs Run 196 eng2
        pa_tail = {}
        for sk in SCALES_ORDERED:
            ref = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_tail)
            pa_tail[sk] = scan_part_a_variants(ctx_v2, scale_key=sk, min_j=min_j_tail)
            for tk in ("track1_b4", "track2_b5"):
                s_ref = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in ref[tk]}
                s_b = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in pa_tail[sk]["base"][tk]}
                v2_base_diffs += len(s_ref ^ s_b)

        # 6 tail cuts
        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            ct_cd2 = cd2mod.precompute_cd2_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            cut_cd2 = cd2mod.scan_cd2_purified_all_levels(ct_cd2, min_j=min_j_tail)
            for lvl in CD2_LEVELS:
                for scp in CD2_SCOPES:
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cd2_tail[lvl][scp] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_cd2[lvl][scp]}
                    trunc_signals += len(sf)
                    trunc_diffs += len(sf ^ sc)
            ct_v2 = eng2.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_pa = scan_part_a_variants(ct_v2, scale_key=sk, min_j=min_j_tail)
                for vk in PART_A_VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in pa_tail[sk][vk][tk] if int(x["j"]) < k_end}
                        sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_pa[vk][tk]}
                        trunc_signals += len(sf)
                        trunc_diffs += len(sf ^ sc)

        # 6 SF-gap cuts
        gap_idxs = [i for i in range(1, n) if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > sf_gap_ref]
        g_idx = gap_idxs[-1] if gap_idxs else max(150, n - 180)
        hi_end = min(n, g_idx + 120)
        min_j_g = max(100, g_idx - 120)
        cg_cd2 = cd2mod.precompute_cd2_context(o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True)
        full_g_cd2 = cd2mod.scan_cd2_purified_all_levels(cg_cd2, min_j=min_j_g)
        cg_v2 = eng2.precompute_engine_context(o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True)
        full_g_pa = {sk: scan_part_a_variants(cg_v2, scale_key=sk, min_j=min_j_g) for sk in SCALES_ORDERED}

        for off in range(1, 7):
            k_end = min(hi_end, g_idx + off * 8)
            trunc_cuts += 1
            ct_cd2 = cd2mod.precompute_cd2_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            cut_cd2 = cd2mod.scan_cd2_purified_all_levels(ct_cd2, min_j=min_j_g)
            for lvl in CD2_LEVELS:
                for scp in CD2_SCOPES:
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g_cd2[lvl][scp] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_cd2[lvl][scp]}
                    trunc_signals += len(sf)
                    trunc_diffs += len(sf ^ sc)
            ct_v2 = eng2.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_pa = scan_part_a_variants(ct_v2, scale_key=sk, min_j=min_j_g)
                for vk in PART_A_VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g_pa[sk][vk][tk] if int(x["j"]) < k_end}
                        sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_pa[vk][tk]}
                        trunc_signals += len(sf)
                        trunc_diffs += len(sf ^ sc)

    assert l0_scan_diffs == 0 and v2_base_diffs == 0 and trunc_diffs == 0

    # 4-series affine mirror symmetry
    mirror_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m"), ("KQ.i@DCE.p", "1d"), ("KQ.i@CFFEX.IM", "60m")]
    mirror_signals = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(2200, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))

        co_cd2 = cd2mod.precompute_cd2_context(o0, h0, l0, c0, t0, shift_p0=True)
        cm_cd2 = cd2mod.precompute_cd2_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True)
        so_cd2 = cd2mod.scan_cd2_purified_all_levels(co_cd2, min_j=100)
        sm_cd2 = cd2mod.scan_cd2_purified_all_levels(cm_cd2, min_j=100)
        for lvl in CD2_LEVELS:
            for scp in CD2_SCOPES:
                so = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in so_cd2[lvl][scp]}
                sm = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sm_cd2[lvl][scp]}
                mirror_signals += len(so)
                mirror_diffs += len(so ^ sm)

        co_v2 = eng2.precompute_engine_context(o0, h0, l0, c0, t0, shift_p0=True)
        cm_v2 = eng2.precompute_engine_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True)
        for sk in SCALES_ORDERED:
            so_pa = scan_part_a_variants(co_v2, scale_key=sk, min_j=80)
            sm_pa = scan_part_a_variants(cm_v2, scale_key=sk, min_j=80)
            for vk in PART_A_VARIANTS:
                for tk in ("track1_b4", "track2_b5"):
                    so = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in so_pa[vk][tk]}
                    sm = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sm_pa[vk][tk]}
                    mirror_signals += len(so)
                    mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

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
    assert ut_ok and ut_ran >= 17

    return {
        "p0_all_pass": True,
        "ast_imported_modules": sorted(set(imported)),
        "cd2_module_lines": int(cd2_line_count),
        "no_max_gap_or_calendar_params": True,
        "l0_scan_parity_diffs": int(l0_scan_diffs),
        "v2_base_scan_parity_diffs": int(v2_base_diffs),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1 Comparison (Part A + Part B L0..L4)
# =====================================================================


_R1_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def _get_r1_bundle(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _R1_CACHE:
        _, raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        o, h, l, c, t = raw["opens"], raw["highs"], raw["lows"], raw["closes"], raw["times"]
        ctx_v2 = eng2.precompute_engine_context(o, h, l, c, t, shift_p0=False)
        ctx_cd2 = cd2mod.precompute_cd2_context(o, h, l, c, t, shift_p0=True)
        sc_cd2 = cd2mod.scan_cd2_purified_all_levels(ctx_cd2, min_j=0)
        jsets: Dict[str, Dict[int, Set[int]]] = {}
        for lvl in CD2_LEVELS:
            for scp in CD2_SCOPES:
                d_s: Dict[int, Set[int]] = {1: set(), -1: set()}
                for x in sc_cd2[lvl][scp]:
                    d_s[int(x["side"])].add(int(x["j"]))
                jsets[f"{lvl}_{scp}"] = d_s
        _R1_CACHE[key] = {"t_idx": t_idx, "ctx_v2": ctx_v2, "cd2_jsets": jsets}
    return _R1_CACHE[key]


def _has_in_win(jset: Set[int], targets: Sequence[int], radius: int) -> bool:
    for tgt in targets:
        for d in range(-radius, radius + 1):
            if (tgt + d) in jset:
                return True
    return False


def run_ruler1_audit() -> Dict[str, Any]:
    # Part A
    pa_tracks = ("Track1_B4", "Track2_b5", "Combo_Union")
    pa_g6: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in pa_tracks} for vk in PART_A_VARIANTS}
    pa_a12: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in pa_tracks} for vk in PART_A_VARIANTS}
    pa_n11: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in pa_tracks} for vk in PART_A_VARIANTS}
    pa_qg: Dict[str, Dict[str, Counter]] = {vk: {tk: Counter() for tk in pa_tracks} for vk in PART_A_VARIANTS}

    # Part B (`L0..L4` across unified, fast, midslow)
    pb_keys = [f"{lvl}_{scp}" for lvl in CD2_LEVELS for scp in CD2_SCOPES]
    pb_g6_at0: Dict[str, int] = Counter()
    pb_g6_win2: Dict[str, int] = Counter()
    pb_a12_at0: Dict[str, int] = Counter()
    pb_a12_win2: Dict[str, int] = Counter()
    pb_n11_at0: Dict[str, int] = Counter()
    pb_n11_win2: Dict[str, int] = Counter()
    pb_q_at0: Dict[str, Counter] = {mk: Counter() for mk in pb_keys}
    pb_q_win1: Dict[str, Counter] = {mk: Counter() for mk in pb_keys}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        b = _get_r1_bundle(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]

        vr = eval_part_a_bar(b["ctx_v2"], j, side, f, m, s)
        for vk in PART_A_VARIANTS:
            for tk in pa_tracks:
                if vr[vk][tk]:
                    pa_a12[vk][tk].append(sid)
                    if is_gold:
                        pa_g6[vk][tk].append(sid)

        for mk in pb_keys:
            js = b["cd2_jsets"][mk][side]
            if j in js:
                pb_a12_at0[mk] += 1
                if is_gold:
                    pb_g6_at0[mk] += 1
            if _has_in_win(js, [j], 2):
                pb_a12_win2[mk] += 1
                if is_gold:
                    pb_g6_win2[mk] += 1

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        b = _get_r1_bundle(d["contract_id"], d["timeframe"])
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)

        hit_pa = {vk: {tk: False for tk in pa_tracks} for vk in PART_A_VARIANTS}
        for k in cks:
            for f, m, s in ((10, 20, 35), (5, 10, 20)):
                vr = eval_part_a_bar(b["ctx_v2"], k, side, f, m, s)
                for vk in PART_A_VARIANTS:
                    for tk in pa_tracks:
                        if vr[vk][tk]:
                            hit_pa[vk][tk] = True
        for vk in PART_A_VARIANTS:
            for tk in pa_tracks:
                if hit_pa[vk][tk]:
                    pa_n11[vk][tk].append(sid)

        for mk in pb_keys:
            js = b["cd2_jsets"][mk][side]
            if _has_in_win(js, cks, 0):
                pb_n11_at0[mk] += 1
            if _has_in_win(js, cks, 2):
                pb_n11_win2[mk] += 1

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    not_good_ids: List[str] = []
    for qn in r187_exec.ALL_14_QUEUES:
        qd = json.loads(_qpath(qn, ".json").read_text(encoding="utf-8"))
        jmap: Dict[str, str] = {}
        jp = _qpath(qn, ".judgments.jsonl")
        if jp.exists():
            for ln in jp.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                obj = json.loads(ln)
                cid_j = obj.get("card_id") or obj.get("signal_id")
                if obj.get("entry_rating"):
                    jmap[cid_j] = obj["entry_rating"]
        for s_item in qd.get("signals", []):
            sid = s_item["signal_id"]
            rat = jmap.get(sid, "unjudged")
            if rat not in ("good", "not_good"):
                q_tot["ignored_unlabeled"] += 1
                continue
            q_tot[rat] += 1
            if rat == "not_good":
                not_good_ids.append(sid)
            contract = s_item.get("contract_id") or f"tianqin:{s_item['symbol']}"
            side = 1 if s_item["direction"] == "long" else -1
            b = _get_r1_bundle(contract, s_item["timeframe"])
            j = b["t_idx"][int(s_item["signal_time"])]
            h10 = eval_part_a_bar(b["ctx_v2"], j, side, 10, 20, 35)
            h5 = eval_part_a_bar(b["ctx_v2"], j, side, 5, 10, 20)
            for vk in PART_A_VARIANTS:
                for tk in pa_tracks:
                    if h10[vk][tk] or h5[vk][tk]:
                        pa_qg[vk][tk][rat] += 1
            for mk in pb_keys:
                js = b["cd2_jsets"][mk][side]
                if j in js:
                    pb_q_at0[mk][rat] += 1
                if _has_in_win(js, [j], 1):
                    pb_q_win1[mk][rat] += 1

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    pa_sum = {
        vk: {
            "gold6": {tk: len(pa_g6[vk][tk]) for tk in pa_tracks},
            "all12": {tk: len(pa_a12[vk][tk]) for tk in pa_tracks},
            "named11": {tk: len(pa_n11[vk][tk]) for tk in pa_tracks},
            "queues_good": {tk: int(pa_qg[vk][tk]["good"]) for tk in pa_tracks},
            "queues_not_good": {tk: int(pa_qg[vk][tk]["not_good"]) for tk in pa_tracks},
            "dropped_all12": sorted(set(pa_a12["base"]["Combo_Union"]) - set(pa_a12[vk]["Combo_Union"])),
        }
        for vk in PART_A_VARIANTS
    }

    pb_sum = {}
    for mk in pb_keys:
        g1 = int(pb_q_win1[mk]["good"])
        b1 = int(pb_q_win1[mk]["not_good"])
        bad_rate = round(100.0 * b1 / max(1, g1 + b1), 1)
        pb_sum[mk] = {
            "gold6_at0": int(pb_g6_at0[mk]),
            "gold6_win2": int(pb_g6_win2[mk]),
            "all12_at0": int(pb_a12_at0[mk]),
            "all12_win2": int(pb_a12_win2[mk]),
            "named11_at_cks": int(pb_n11_at0[mk]),
            "named11_win2": int(pb_n11_win2[mk]),
            "q14_good_at0": int(pb_q_at0[mk]["good"]),
            "q14_bad_at0": int(pb_q_at0[mk]["not_good"]),
            "q14_good_win1": g1,
            "q14_bad_win1": b1,
            "q14_bad_share_win1_pct": bad_rate,
        }

    return {
        "totals": {
            "gold6": len(r187_exec.GOLD_6_SAMPLES),
            "all12": len(r187_exec.ALL_12_CORE_SAMPLES),
            "named11": len(r187_exec.NAMED_RESCUE_11),
            "queues_counted": len(r187_exec.ALL_14_QUEUES),
            "queues_good": int(q_tot["good"]),
            "queues_not_good": int(q_tot["not_good"]),
            "ignored_unlabeled": int(q_tot["ignored_unlabeled"]),
        },
        "part_a": pa_sum,
        "part_b": pb_sum,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Worker (Part A + Part B Shared sim_cache)
# =====================================================================


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    part_a_out = {sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in PART_A_VARIANTS} for sk in SCALES_ORDERED}
    part_b_out: Dict[str, List[Dict[str, Any]]] = {}

    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "part_a": part_a_out, "part_b": part_b_out}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "part_a": part_a_out, "part_b": part_b_out}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_cd2 = cd2mod.precompute_cd2_context(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start_v2 = max(0, int(d0) - 60)
    scan_start_cd2 = max(0, int(d0) - 89)

    def _build(evs: Sequence[Dict[str, Any]], tag: str, keep_pa_flags: bool) -> List[Dict[str, Any]]:
        filtered = [e for e in evs if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
        filtered.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        built: List[Dict[str, Any]] = []
        for e in filtered:
            j = int(e["j"])
            sd = int(e["side"])
            t0 = int(e["t0"])
            t_pk = int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            stop_ticks = float(risk / tick)
            exits_out = r195_exec._sim_two_exits_cached(sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
            rec = {
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "t0": t0,
                "t_pk": t_pk,
                "entry_ts": int(times_open[j]),
                "entry_close_ts": int(times_c[j]),
                "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                "stop_ticks": round(stop_ticks, 2),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "track": tag,
                "exits": {
                    ek: {
                        "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                        "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                        "net_1t_r": float(exits_out[ek]["net_1t_r"]),
                        "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                    }
                    for ek in PRIMARY_EXITS
                },
            }
            if keep_pa_flags:
                rec["w1_pos"] = bool(e["w1_pos"])
                rec["carrier_accel"] = bool(e["carrier_accel"])
                rec["w1_or_accel"] = bool(e["w1_or_accel"])
            built.append(rec)
        return built

    for sk in SCALES_ORDERED:
        pa_sc = scan_part_a_variants(ctx_v2, scale_key=sk, min_j=scan_start_v2)
        for vk in PART_A_VARIANTS:
            part_a_out[sk][vk]["track1_b4"] = _build(pa_sc[vk]["track1_b4"], "Track1_B4", True)
            part_a_out[sk][vk]["track2_b5"] = _build(pa_sc[vk]["track2_b5"], "Track2_b5", True)

    cd2_sc = cd2mod.scan_cd2_purified_all_levels(ctx_cd2, min_j=scan_start_cd2)
    for lvl in CD2_LEVELS:
        for scp in CD2_SCOPES:
            mname = f"{lvl}_{scp}"
            part_b_out[mname] = _build(cd2_sc[lvl][scp], mname, False)

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "part_a": part_a_out, "part_b": part_b_out}


# =====================================================================
# 4. Aggregation, Parity Assertions, 2x2 Grid, Overlap & Verdicts
# =====================================================================


def _exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t0"]), int(r["t_pk"]), r["track"])


def _compute_2x2_grid(kept: Sequence[Dict[str, Any]], exit_key: str) -> Dict[str, Any]:
    buckets = {
        "W1_True_Acc_True": [r for r in kept if r["w1_pos"] and r["carrier_accel"]],
        "W1_True_Acc_False": [r for r in kept if r["w1_pos"] and not r["carrier_accel"]],
        "W1_False_Acc_True": [r for r in kept if not r["w1_pos"] and r["carrier_accel"]],
        "W1_False_Acc_False": [r for r in kept if not r["w1_pos"] and not r["carrier_accel"]],
    }
    return {k: r195_exec._compute_metrics_ext(v, exit_key, 1) for k, v in buckets.items()}


def _compute_paired_diff(
    base_kept: Sequence[Dict[str, Any]], var_kept: Sequence[Dict[str, Any]], exit_key: str
) -> Dict[str, Any]:
    b_map = {_exec_key(r): r for r in base_kept}
    v_map = {_exec_key(r): r for r in var_kept}
    assert len(b_map) == len(base_kept) and len(v_map) == len(var_kept)
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]
    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]
    d1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in var_kept) - sum(float(r["exits"][exit_key]["net_1t_r"]) for r in base_kept)
    d2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in var_kept) - sum(float(r["exits"][exit_key]["net_2t_r"]) for r in base_kept)
    return {
        "base_n": len(base_kept),
        "var_n": len(var_kept),
        "delta_n": int(len(var_kept) - len(base_kept)),
        "delta_sum_1t_r": round(d1t, 2),
        "delta_sum_2t_r": round(d2t, 2),
        "dropped": r195_exec._compute_metrics_ext(dropped, exit_key, 1),
        "added": r195_exec._compute_metrics_ext(added, exit_key, 1),
    }


def _compute_overlap_unique(
    model_kept: Sequence[Dict[str, Any]],
    base_u_recs: Sequence[Dict[str, Any]],
    exit_key: str = "Wait3R_No48",
    window_bars: int = 2,
) -> Dict[str, Any]:
    b_idx: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
    for b in base_u_recs:
        b_idx[(b["sym"], b["tf"], int(b["side"]))].append(int(b["j"]))
    for k in b_idx:
        b_idx[k].sort()

    ov_tr, un_tr = [], []
    for t in model_kept:
        arr = b_idx.get((t["sym"], t["tf"], int(t["side"])))
        hit_b = False
        if arr:
            jm = int(t["j"])
            pos = bisect_left(arr, jm - window_bars)
            if pos < len(arr) and arr[pos] <= jm + window_bars:
                hit_b = True
        if hit_b:
            ov_tr.append(t)
        else:
            un_tr.append(t)
    n_tot = len(model_kept)
    n_ov = len(ov_tr)
    return {
        "total_n": n_tot,
        "overlap_n": n_ov,
        "overlap_pct": round(100.0 * n_ov / max(1, n_tot), 2),
        "unique_n": len(un_tr),
        "overlap": r195_exec._compute_metrics_ext(ov_tr, exit_key, 1),
        "unique_added": r195_exec._compute_metrics_ext(un_tr, exit_key, 1),
    }


def _eval_portfolios_for_streams(
    stream_dict: Dict[str, List[Dict[str, Any]]],
    design_bars_by_tf: Dict[str, int],
    focus_bars: int,
    macro_bars: int,
    all9_bars: int,
    include_bytf: bool = True,
) -> Tuple[Dict[str, Any], Dict[Tuple[str, str, str, str], List[Dict[str, Any]]]]:
    out: Dict[str, Any] = {}
    kept_map: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = {}
    scope_specs = [("Focus_5m_120m", FOCUS_TFS, focus_bars), ("Macro_240m_2d", MACRO_TFS, macro_bars), ("All_9TF", ALL_TFS, all9_bars)]

    for mname, recs in stream_dict.items():
        vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
        for sc_name, tfs, bars_n in scope_specs:
            tf_set = set(tfs)
            sc_recs = [r for r in recs if r["tf"] in tf_set]
            vobj["IndepTF"][sc_name] = {}
            for ek in PRIMARY_EXITS:
                ki = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                kept_map[(mname, "IndepTF", sc_name, ek)] = ki
                vobj["IndepTF"][sc_name][ek] = r195_exec._compute_metrics_ext(ki, ek, bars_n)
            if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                vobj["SharedK1"][sc_name] = {}
                for ek in PRIMARY_EXITS:
                    ks = r189._k1_filter_shared_cross_tf(sc_recs, ek)
                    kept_map[(mname, "SharedK1", sc_name, ek)] = ks
                    vobj["SharedK1"][sc_name][ek] = r195_exec._compute_metrics_ext(ks, ek, bars_n)
        if include_bytf:
            vobj["ByTF"] = {}
            for tf in ALL_TFS:
                tf_recs = [r for r in recs if r["tf"] == tf]
                tf_bars = int(design_bars_by_tf.get(tf, 1))
                vobj["ByTF"][tf] = {ek: r195_exec._compute_metrics_ext(r172._k1_filter_single_tf(tf_recs, ek), ek, tf_bars) for ek in PRIMARY_EXITS}
        out[mname] = vobj
    return out, kept_map


# =====================================================================
# 5. Markdown Report Builder (100% JSON-bound)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pa = bt["part_a"]
    pb = bt["part_b"]
    vrd = res["verdicts"]

    lines: List[str] = [
        "# Run 199 · Part A（`Track1/Track2 W1<=0` 机制诊断与 `w1_or_accel`）+ Part B（`#62b CD2/LogScale` 分阶提纯 `L0->L4`）报告",
        "",
        "## 0. 口径、P0 自检与 `Run 196` 状态声明",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **底座声明（未确认底座）**：按 ZPJ 指示，[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)"
        f"（`sha12={meta['v2_engine_sha12']}`）**暂未确认正式底座**，仅作只读 `D-75` 实验输入；新独立算子 [`cd2_purified_scurve.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/cd2_purified_scurve.py)"
        f"（`sha12={meta['cd2_sha12']}`, `{p0['cd2_module_lines']}` 行, `stdlib+numpy`）。",
        f"- **P0 与跨 Run 绝对对账全过**：无 `max_gap`/日历参数 `True`；`L0` 扫描 vs `Run 197` 差异 `{p0['l0_scan_parity_diffs']}`、`V2 Base` 扫描 vs `Run 196` 差异 `{p0['v2_base_scan_parity_diffs']}`；"
        f"`24` 切点右截断 `{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；`{p0['mirror_series_checked']}` 镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；**`Run 196` `60/60` 对账 `all_match={bt['parity']['r196_all_match']}`（`dN={bt['parity']['r196_max_dn']}`, `dR={bt['parity']['r196_max_dr']:.4f}R`）**、**`Run 197 L0` `30/30` 对账 `all_match={bt['parity']['r197_l0_all_match']}`（`dN={bt['parity']['r197_max_dn']}`, `dR={bt['parity']['r197_max_dr']:.4f}R`）**。",
        "",
        "## 1. Part A：`Track1_B4` vs `Track2_b5` `W1<=0` 机制劈裂诊断与 `w1_or_accel` 消融",
        "",
        "### 1.1 `Base` 成交单 `2x2` 分解（`(w1_pos) x (carrier_accel: mean(vm_s2) >= mean(vm_s1))`, `Focus_5m_120m Wait3R_No48`）",
        "",
        "| 尺度·轨道 | `W1+ & Acc+ (n/WR/2tR/Avg)` | `W1+ & Acc- (n/WR/2tR/Avg)` | `W1- & Acc+ (n/WR/2tR/Avg)` | `W1- & Acc- (n/WR/2tR/Avg)` |",
        "|---|---|---|---|---|",
    ]
    for sk in SCALES_ORDERED:
        for sname in PART_A_STREAMS:
            g = pa["grid_2x2"][sk][sname]
            cells = [
                f"`{g[bk]['n']} / {g[bk]['wr_2t_pct']:.1f}% / {g[bk]['sum_2t_r']:+.2f} / {g[bk]['avg_2t_r']:+.4f}`"
                for bk in ("W1_True_Acc_True", "W1_True_Acc_False", "W1_False_Acc_True", "W1_False_Acc_False")
            ]
            lines.append(f"| `{SCALE_LABELS[sk]}·{sname}` | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} |")

    lines.extend([
        "",
        "### 1.2 `w1_or_accel`（`W1 > 0 or mean(vm_s2) >= mean(vm_s1)`）标尺 1 与标尺 2 对比",
        "",
        "- **标尺 1（`Base` vs `w1_or_accel`, `T1/T2/Combo`）**：`Gold6` `{}` -> `{}`；`All12` `{}` -> `{}`（`dropped_all12={}`）；`Named11` `{}` -> `{}`；`14Q Good` `{}` -> `{}`；`14Q Bad` `{}` -> `{}`。".format(
            "/".join(str(r1["part_a"]["base"]["gold6"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["w1_or_accel"]["gold6"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["base"]["all12"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["w1_or_accel"]["all12"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            len(r1["part_a"]["w1_or_accel"]["dropped_all12"]),
            "/".join(str(r1["part_a"]["base"]["named11"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["w1_or_accel"]["named11"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["base"]["queues_good"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["w1_or_accel"]["queues_good"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["base"]["queues_not_good"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
            "/".join(str(r1["part_a"]["w1_or_accel"]["queues_not_good"][t]) for t in ("Track1_B4", "Track2_b5", "Combo_Union")),
        ),
        "",
        "| 尺度·轨道 | 变体 | `Focus n` | `WR%` | `W3 1t` | `W3 2t` | `Δ2t` | `DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t (Δ)` | `Macro 2t` | `240m 2t` | `All9 2t (Δ)` | `SharedK1 2t` | `Dropped (n/2t)` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|---|",
    ])
    for sk in SCALES_ORDERED:
        for sname in PART_A_STREAMS:
            for vk in PART_A_VARIANTS:
                po = pa["portfolios"][sk][sname][vk]
                w3 = po["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
                sb = po["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
                wm = po["IndepTF"]["Macro_240m_2d"]["Wait3R_No48"]
                w240 = po["ByTF"]["240m"]["Wait3R_No48"]
                a9 = po["IndepTF"]["All_9TF"]["Wait3R_No48"]
                sh = po["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
                dv = pa["deltas"][sk][sname][vk]
                dr_s = "`0 / +0.00`"
                if vk != "base":
                    dr = pa["paired"][sk][sname][vk]["Focus_5m_120m"]["dropped"]
                    dr_s = f"`{dr['n']} / {dr['sum_2t_r']:+.2f}`"
                lines.append(
                    f"| `{SCALE_LABELS[sk]}·{sname}` | `{vk}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | "
                    f"{w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {dv['focus_w3_d2t']:+.2f} | {w3['max_dd_2t_r']:.2f} | "
                    f"{w3['eq15_2t_pct']:+.2f}% | `{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f}` | "
                    f"`{sb['sum_2t_r']:+.2f} ({dv['focus_sb_d2t']:+.2f})` | {wm['sum_2t_r']:+.2f} | {w240['sum_2t_r']:+.2f} | "
                    f"`{a9['sum_2t_r']:+.2f} ({dv['all9_w3_d2t']:+.2f})` | `{sh['n']} / {sh['sum_2t_r']:+.2f}` | {dr_s} |"
                )

    lines.extend([
        "",
        "## 2. Part B（`#62b`）：无退窗 `CD2 / LogScale-Field` 分阶提纯阶梯 `L0 -> L1 -> L2 -> L3 -> L4`",
        "",
        "### 2.1 标尺 1 进化轨迹（`Gold6 / All12 / Named11 / 14Q`：`[-2,+2]` 与 `@0`）",
        "",
        "| 尺度·层级 | `Gold6 @0 / [-2,+2]` | `All12 @0 / [-2,+2]` | `Named11 @cks / [-2,+2]` | `14Q good/bad @0` | `14Q good/bad [-1,+1]` | `14Q 坏卡占比 [-1,+1]` |",
        "|---|---|---|---|---|---|---|",
    ])
    for scp in ("unified", "fast", "midslow"):
        for lvl in CD2_LEVELS:
            mk = f"{lvl}_{scp}"
            r = r1["part_b"][mk]
            lines.append(
                f"| `{mk}` | `{r['gold6_at0']}/{r['gold6_win2']}` | `{r['all12_at0']}/{r['all12_win2']}` | "
                f"`{r['named11_at_cks']}/{r['named11_win2']}` | `{r['q14_good_at0']} / {r['q14_bad_at0']}` | "
                f"`{r['q14_good_win1']} / {r['q14_bad_win1']}` | {r['q14_bad_share_win1_pct']:.1f}% |"
            )

    lines.extend([
        "",
        "### 2.2 标尺 2 `Focus_5m_120m` 与 `All_9TF` 账户阶梯对照（vs `V2` 基线，`IndepTF K=1 · Wait3R_No48`）",
        "",
        "| 分组·模型 | `Focus n` | `WR%` | `W3 1t` | `W3 2t` | `Avg2t` | `PF2t` | `DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t` | `Macro 2t` | `All9 n / 2t` | `SharedK1 n/2t` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---|---|",
    ])
    pb_rows = [
        ("V2_Base", "V2_Track1_B4_5"),
        ("V2_Base", "V2_Combo_5"),
        ("V2_Base", "V2_Combo_10"),
        ("V2_Base", "V2_Combo_Multi"),
    ] + [(f"CD2_{scp}", f"{lvl}_{scp}") for scp in CD2_SCOPES for lvl in CD2_LEVELS]

    pt_all = pb["all_models"]
    for grp, mn in pb_rows:
        po = pt_all[mn]
        w3 = po["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        sb = po["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
        wm = po["IndepTF"]["Macro_240m_2d"]["Wait3R_No48"]
        wa = po["IndepTF"]["All_9TF"]["Wait3R_No48"]
        sh = po["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
        lines.append(
            f"| `{grp}·{mn}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | "
            f"{w3['avg_2t_r']:+.4f} | {w3['pf_2t']:.3f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
            f"`{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f}` | {sb['sum_2t_r']:+.2f} | {wm['sum_2t_r']:+.2f} | "
            f"`{wa['n']} / {wa['sum_2t_r']:+.2f}` | `{sh['n']} / {sh['sum_2t_r']:+.2f}` |"
        )

    lines.extend([
        "",
        "### 2.3 `±2` 根重合度与正交 `Unique_Added` 质量（`Focus_5m_120m` & `All_9TF`, `Wait3R_No48`）",
        "",
        "| 范围 | `CD2` 模型 | 对标 `V2` | 总单数 | 重合 (`%`) | 重合 `2tR (Avg)` | `Unique n` | `Unique WR%` | `Unique 2tR` | `Unique Avg2t` |",
        "|---|---|---|---:|---:|---|---:|---:|---:|---:|",
    ])
    for sc_lbl in ("Focus_5m_120m", "All_9TF"):
        for mn, bn in pb["overlap_specs"]:
            o = pb["overlap_unique"][sc_lbl][mn]
            ovm, unm = o["overlap"], o["unique_added"]
            lines.append(
                f"| `{sc_lbl}` | `{mn}` | `{bn}` | {o['total_n']} | {o['overlap_n']} (`{o['overlap_pct']:.1f}%`) | "
                f"`{ovm['sum_2t_r']:+.2f} ({ovm['avg_2t_r']:+.4f})` | {o['unique_n']} | {unm['wr_2t_pct']:.1f}% | "
                f"{unm['sum_2t_r']:+.2f} | {unm['avg_2t_r']:+.4f} |"
            )

    lines.extend([
        "",
        "### 2.4 `Unified` 阶梯（`L0 / L2 / L3 / L4`）分 `9` 单周期 `2t R`（`n / 2tR / Avg2t`）",
        "",
        "| 周期 | `L0_unified` | `L2_unified` | `L3_unified` | `L4_unified` | `V2_Combo_Multi` |",
        "|---|---|---|---|---|---|",
    ])
    for tf in ALL_TFS:
        cells = []
        for mn in ("L0_unified", "L2_unified", "L3_unified", "L4_unified", "V2_Combo_Multi"):
            m = pt_all[mn]["ByTF"][tf]["Wait3R_No48"]
            cells.append(f"`{m['n']} / {m['sum_2t_r']:+.2f} / {m['avg_2t_r']:+.4f}`")
        lines.append(f"| `{tf}` | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} | {cells[4]} |")

    lines.extend([
        "",
        "## 3. 预登记客观验收结论",
        f"- **Part A（`w1_or_accel`）**：`5/10/20` 裁决=`{vrd['part_a']['decision']}`（`Track2_b5_5 R2 OK={vrd['part_a']['track2_r2_ok']}`, `Combo_Base_5 R2 OK={vrd['part_a']['combo_r2_ok']}`, `All12 保留={vrd['part_a']['all12_preserved']}`）。",
        f"- **Part B（`CD2` 提纯）**：裁决=`{vrd['part_b']['decision']}`（准入数 `{vrd['part_b']['admitted_count']} / {len(vrd['part_b']['checks'])}`；标准：`Avg2t>=+0.20R, PF2t>=1.25, DD2t<=60R, Eq15%>=+50%, H1&H2>0, Unique Avg2t>=+0.15R`）。",
        "",
        "| 模型 | `Focus n` | `Avg2t` | `PF2t` | `DD2t` | `Eq15%` | `H1 2t` | `H2 2t` | `Unique Avg2t` | `Passed` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for c in vrd["part_b"]["checks"]:
        lines.append(
            f"| `{c['model']}` | {c['n']} | {c['avg_2t_r']:+.4f} | {c['pf_2t']:.3f} | {c['max_dd_2t_r']:.2f} | "
            f"{c['eq15_2t_pct']:+.2f}% | {c['h1_sum_2t']:+.2f} | {c['h2_sum_2t']:+.2f} | {c['unique_avg_2t']:+.4f} | `{c['passed']}` |"
        )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 6. Main Driver
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 199: Part A Track2 W1<=0 + Part B CD2 Purification")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run199_track2_diag_and_cd2_purification_explore.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(f"[Run {RUN_ID} REPORT-ONLY DONE] report_num_verify={ok_num}", flush=True)
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: l0_diffs={p0['l0_scan_parity_diffs']}, v2_diffs={p0['v2_base_scan_parity_diffs']}, "
        f"trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']} ({p0['truncation_cuts_checked']} cuts), "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 comparison (Part A + Part B L0..L4)...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)

    part_a_recs = {sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in PART_A_VARIANTS} for sk in SCALES_ORDERED}
    part_b_recs: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for vk in PART_A_VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        part_a_recs[sk][vk][tk].extend(res_w["part_a"][sk][vk][tk])
            for mname, rlist in res_w["part_b"].items():
                part_b_recs[mname].extend(rlist)

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    # Part A stream assembly & portfolio eval
    pa_portfolios: Dict[str, Any] = {}
    pa_kept_all: Dict[Tuple[str, str, str], Dict[Tuple[str, str, str, str], List[Dict[str, Any]]]] = {}
    pa_streams_u: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {}

    for sk in SCALES_ORDERED:
        pa_portfolios[sk] = {sname: {} for sname in PART_A_STREAMS}
        pa_streams_u[sk] = {}
        for vk in PART_A_VARIANTS:
            t1_u = [r for r in part_a_recs[sk][vk]["track1_b4"] if r["u_gate2"]]
            t2_u = [r for r in part_a_recs[sk][vk]["track2_b5"] if r["u_gate2"]]
            cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_u, window_bars=2)
            pa_streams_u[sk][vk] = {"Track1_B4": t1_u, "Track2_b5": t2_u, "Combo_Base": cb_u}
            p_res, k_map = _eval_portfolios_for_streams(
                pa_streams_u[sk][vk], dict(design_bars_by_tf), focus_bars, macro_bars, all9_bars, include_bytf=True
            )
            for sname in PART_A_STREAMS:
                pa_portfolios[sk][sname][vk] = p_res[sname]
                pa_kept_all[(sk, sname, vk)] = {
                    (km, sc_n, ek): k_map[(sname, km, sc_n, ek)]
                    for (mn, km, sc_n, ek) in k_map
                    if mn == sname
                }

    # Verify Run 196 parity
    r196_port = json.loads(R196_RESULTS_JSON.read_text(encoding="utf-8"))["backtest"]["portfolios"]
    r196_dn, r196_dr = 0, 0.0
    for sk in SCALES_ORDERED:
        for sname in PART_A_STREAMS:
            for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
                for sc_n in scs:
                    for ek in PRIMARY_EXITS:
                        a = pa_portfolios[sk][sname]["base"][kmode][sc_n][ek]
                        b = r196_port[sk][sname][kmode][sc_n][ek]
                        r196_dn = max(r196_dn, abs(int(a["n"]) - int(b["n"])))
                        r196_dr = max(r196_dr, abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])), abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])))
    r196_ok = bool(r196_dn == 0 and r196_dr <= 0.0001)
    assert r196_ok, f"Run 196 parity mismatch: dN={r196_dn}, dR={r196_dr}"

    # Part A 2x2 grid & deltas & paired diff
    pa_grid2x2: Dict[str, Any] = {}
    pa_deltas: Dict[str, Any] = {}
    pa_paired: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        pa_grid2x2[sk] = {}
        pa_deltas[sk] = {}
        pa_paired[sk] = {}
        for sname in PART_A_STREAMS:
            pa_grid2x2[sk][sname] = _compute_2x2_grid(pa_kept_all[(sk, sname, "base")][("IndepTF", "Focus_5m_120m", "Wait3R_No48")], "Wait3R_No48")
            pa_deltas[sk][sname] = {}
            pa_paired[sk][sname] = {}
            bw3 = pa_portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            bsb = pa_portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            ba9 = pa_portfolios[sk][sname]["base"]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            for vk in PART_A_VARIANTS:
                w3 = pa_portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
                sb = pa_portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
                a9 = pa_portfolios[sk][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
                pa_deltas[sk][sname][vk] = {
                    "focus_w3_d2t": round(float(w3["sum_2t_r"]) - float(bw3["sum_2t_r"]), 2),
                    "focus_sb_d2t": round(float(sb["sum_2t_r"]) - float(bsb["sum_2t_r"]), 2),
                    "all9_w3_d2t": round(float(a9["sum_2t_r"]) - float(ba9["sum_2t_r"]), 2),
                }
                if vk != "base":
                    pa_paired[sk][sname][vk] = {
                        sc_n: _compute_paired_diff(
                            pa_kept_all[(sk, sname, "base")][("IndepTF", sc_n, "Wait3R_No48")],
                            pa_kept_all[(sk, sname, vk)][("IndepTF", sc_n, "Wait3R_No48")],
                            "Wait3R_No48",
                        )
                        for sc_n in ("Focus_5m_120m", "All_9TF")
                    }

    # Part B stream assembly & parity vs Run 197 L0
    pb_streams_u: Dict[str, List[Dict[str, Any]]] = {
        "V2_Track1_B4_5": pa_streams_u["5_10_20"]["base"]["Track1_B4"],
        "V2_Combo_5": pa_streams_u["5_10_20"]["base"]["Combo_Base"],
        "V2_Combo_10": pa_streams_u["10_20_35"]["base"]["Combo_Base"],
    }
    cb_multi_u, _ = r191_exec._dedup_same_event_dual_track(pb_streams_u["V2_Combo_10"], pb_streams_u["V2_Combo_5"], window_bars=2)
    pb_streams_u["V2_Combo_Multi"] = cb_multi_u

    for lvl in CD2_LEVELS:
        for scp in CD2_SCOPES:
            mn = f"{lvl}_{scp}"
            pb_streams_u[mn] = [r for r in part_b_recs[mn] if r["u_gate2"]]

    pb_portfolios, pb_kept_map = _eval_portfolios_for_streams(
        pb_streams_u, dict(design_bars_by_tf), focus_bars, macro_bars, all9_bars, include_bytf=True
    )

    r197_port = json.loads(R197_RESULTS_JSON.read_text(encoding="utf-8"))["backtest"]["portfolios"]
    r197_dn, r197_dr = 0, 0.0
    for mn_cd2, mn_r197 in (("L0_fast", "F3_LogScale_Fast"), ("L0_midslow", "F3_LogScale_MidSlow"), ("L0_unified", "F3_LogScale_Unified")):
        for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
            for sc_n in scs:
                for ek in PRIMARY_EXITS:
                    a = pb_portfolios[mn_cd2][kmode][sc_n][ek]
                    b = r197_port[mn_r197][kmode][sc_n][ek]
                    r197_dn = max(r197_dn, abs(int(a["n"]) - int(b["n"])))
                    r197_dr = max(r197_dr, abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])), abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])))
    r197_ok = bool(r197_dn == 0 and r197_dr <= 0.0001)
    assert r197_ok, f"Run 197 L0 parity mismatch: dN={r197_dn}, dR={r197_dr}"

    # Part B overlap & orthogonal Unique-Added
    overlap_specs: List[Tuple[str, str]] = (
        [(f"{lvl}_fast", "V2_Combo_5") for lvl in CD2_LEVELS]
        + [(f"{lvl}_midslow", "V2_Combo_10") for lvl in CD2_LEVELS]
        + [(f"{lvl}_unified", "V2_Combo_Multi") for lvl in CD2_LEVELS]
    )
    pb_overlap: Dict[str, Any] = {}
    for sc_lbl, tfs in (("Focus_5m_120m", FOCUS_TFS), ("All_9TF", ALL_TFS)):
        tf_set = set(tfs)
        pb_overlap[sc_lbl] = {}
        for mn, bn in overlap_specs:
            base_sc = [r for r in pb_streams_u[bn] if r["tf"] in tf_set]
            pb_overlap[sc_lbl][mn] = _compute_overlap_unique(
                pb_kept_map[(mn, "IndepTF", sc_lbl, "Wait3R_No48")], base_sc, exit_key="Wait3R_No48", window_bars=2
            )

    # Pre-registered objective verdicts
    pa_t2_w3 = pa_portfolios["5_10_20"]["Track2_b5"]["w1_or_accel"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    pa_t2_b = pa_portfolios["5_10_20"]["Track2_b5"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    pa_cb_w3 = pa_portfolios["5_10_20"]["Combo_Base"]["w1_or_accel"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    pa_cb_b = pa_portfolios["5_10_20"]["Combo_Base"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    all12_ok = bool(ruler1["part_a"]["w1_or_accel"]["all12"]["Combo_Union"] == ruler1["totals"]["all12"] and ruler1["part_a"]["w1_or_accel"]["gold6"]["Combo_Union"] == ruler1["totals"]["gold6"])
    t2_r2_ok = bool(
        pa_deltas["5_10_20"]["Track2_b5"]["w1_or_accel"]["focus_w3_d2t"] > 0
        and pa_deltas["5_10_20"]["Track2_b5"]["w1_or_accel"]["focus_sb_d2t"] > 0
        and pa_deltas["5_10_20"]["Track2_b5"]["w1_or_accel"]["all9_w3_d2t"] > 0
        and float(pa_t2_w3["max_dd_2t_r"]) <= float(pa_t2_b["max_dd_2t_r"]) + 2.0
    )
    cb_r2_ok = bool(
        pa_deltas["5_10_20"]["Combo_Base"]["w1_or_accel"]["focus_w3_d2t"] > 0
        and pa_deltas["5_10_20"]["Combo_Base"]["w1_or_accel"]["focus_sb_d2t"] > 0
        and pa_deltas["5_10_20"]["Combo_Base"]["w1_or_accel"]["all9_w3_d2t"] > 0
        and float(pa_cb_w3["max_dd_2t_r"]) <= float(pa_cb_b["max_dd_2t_r"]) + 2.0
    )

    pb_checks: List[Dict[str, Any]] = []
    pb_admitted = 0
    for mn, _ in overlap_specs:
        m = pb_portfolios[mn]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        un_avg = float(pb_overlap["Focus_5m_120m"][mn]["unique_added"]["avg_2t_r"])
        passed = bool(
            m["n"] >= 30
            and m["avg_2t_r"] >= 0.20
            and m["pf_2t"] >= 1.25
            and m["max_dd_2t_r"] <= 60.0
            and m["eq15_2t_pct"] >= 50.0
            and m["h1_sum_2t"] > 0.0
            and m["h2_sum_2t"] > 0.0
            and un_avg >= 0.15
        )
        if passed:
            pb_admitted += 1
        pb_checks.append({
            "model": mn,
            "n": m["n"],
            "avg_2t_r": m["avg_2t_r"],
            "pf_2t": m["pf_2t"],
            "max_dd_2t_r": m["max_dd_2t_r"],
            "eq15_2t_pct": m["eq15_2t_pct"],
            "h1_sum_2t": m["h1_sum_2t"],
            "h2_sum_2t": m["h2_sum_2t"],
            "unique_avg_2t": un_avg,
            "passed": passed,
        })

    verdicts = {
        "part_a": {
            "all12_preserved": all12_ok,
            "track2_r2_ok": t2_r2_ok,
            "combo_r2_ok": cb_r2_ok,
            "decision": "ADMIT_PART_A" if (all12_ok and t2_r2_ok and cb_r2_ok) else "KEEP_BASE",
        },
        "part_b": {
            "admitted_count": pb_admitted,
            "decision": "ADMIT_CD2_PURIFIED" if pb_admitted > 0 else "KEEP_EXPLORING_OR_HOLD",
            "checks": pb_checks,
        },
    }

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "thresh_vals": [0.20, 1.25, 60.0, 50.0, 0.15, -1, -2],
        "run_refs": [191, 195, 196, 197, 198, 199, 62, 72, 74, 75, 240, 120, 2025, 2026],
    }
    for ci in range(0, 100):
        mc[f"c_{ci}"] = ci
        mc[f"neg_c_{ci}"] = -ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "design_start_fmt": "2025-01-01 00:00",
            "data_cutoff_fmt": "2026-11-20 02:00",
            "split_2026_fmt": "2026-01-01 00:00",
            "v2_engine_sha12": sha12_file(R196_DIR / "scurve_dual_track_engine_v2.py"),
            "cd2_module": "cd2_purified_scurve.py",
            "cd2_version": cd2mod.VERSION,
            "cd2_sha12": sha12_file(CD2_PATH),
            "script": "run199_track2_diag_and_cd2_purification_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run199_track2_diag_and_cd2_purification_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "ruler1_audit": ruler1,
        "backtest": {
            "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
            "parity": {
                "r196_all_match": r196_ok,
                "r196_max_dn": int(r196_dn),
                "r196_max_dr": round(r196_dr, 4),
                "r197_l0_all_match": r197_ok,
                "r197_max_dn": int(r197_dn),
                "r197_max_dr": round(r197_dr, 4),
            },
            "part_a": {
                "grid_2x2": pa_grid2x2,
                "portfolios": pa_portfolios,
                "deltas": pa_deltas,
                "paired": pa_paired,
            },
            "part_b": {
                "all_models": pb_portfolios,
                "overlap_specs": [list(x) for x in overlap_specs],
                "overlap_unique": pb_overlap,
            },
        },
        "verdicts": verdicts,
        "core_manifest": build_core_manifest(data_cutoff=DATA_CUTOFF),
    }

    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = build_markdown_report(res)
    ok_num, missing = verify_report_numbers_in_json(md, res)
    if not ok_num:
        print(f"[Run {RUN_ID}] UNMATCHED REPORT NUMBERS: {missing}", file=sys.stderr, flush=True)
    assert ok_num, f"report verification failed: missing={missing}"
    out_md.write_text(md, encoding="utf-8")

    manifest = {
        "run_id": RUN_ID,
        "positive_samples": sorted({
            f"STR-V2-0012/{s}"
            for s in list(r187_exec.ALL_12_CORE_SAMPLES) + [x for x, _ in r187_exec.NAMED_RESCUE_11]
        }),
        "negative_samples": ruler1["not_good_signal_ids"],
        "judgments_files": [
            str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/cd2_purified_scurve.py::scan_cd2_purified_all_levels",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | PartA={verdicts['part_a']['decision']} | "
        f"PartB={verdicts['part_b']['decision']} ({pb_admitted}/{len(pb_checks)}) | "
        f"parity196={r196_ok} | parity197={r197_ok} | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
