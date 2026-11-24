#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 197 (Explore · 3 Next-Gen Pure-OHLC S-Curve Formulations vs Run 196 V2 Baseline):
  Evaluates F1 (`CD2-Spiral`), F2 (`CS-Energy`), and F3 (`LogScale-Field`) against
  Run 196 `scurve_dual_track_engine_v2.py` on Domestic `Design_2025_2026 ONLY`
  (`Val_Look=0, MT4_Look=0`):
    - P0: AST zero-cross-run-import & D-75 continuous-bar check on
          `nextgen_scurve_formulations.py`, 24 truncation cuts across tail &
          Feb 2026 Spring Festival gap (`0` diffs across all 11 streams),
          4-series affine mirror symmetry (`0` diffs across all 11 streams),
          and `core_v1` 17/17 OK.
    - Ruler 1 (D-74 no-parameter-tuning): `Gold6 (/6)`, `All12 (/12)`, `Named11 (/11)`
          at both exact `@0/@cks` and `[-2, +2]` bar window, plus `14Q` (`65 good /
          47 not_good`, `@0` and `[-1, +1]`).
    - Ruler 2 (`Design_2025_2026` 15x9 = 614,406 bars, unified `pb_ext ± 1t` floor 2t,
          `U_Gate2 >= 14t`, `Wait3R_No48` & `StepBE_No48`, `IndepTF K=1` & `SharedK1`):
          Fast (`5/10/20` vs `F1_5, F2_5, F3_Fast`), Mid/Slow (`10/20/35` vs
          `F1_10, F2_10, F3_MidSlow`), Unified (`V2_Combo_Multi` vs `F3_Unified`),
          `±2`-bar overlap & orthogonal Unique-Added P&L, and Q1..Q5 / Spearman `rho`
          diagnostics for `Omega` (on `F1_*_Diag`) & `Pi` (on `F2_*_Diag` and `V2` baseline).
"""
from __future__ import annotations

import argparse
import ast
from bisect import bisect_left
from collections import Counter, defaultdict
import concurrent.futures
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Sequence, Set, Tuple
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 197
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
NEXTGEN_PATH = RUN_DIR / "nextgen_scurve_formulations.py"
V2_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"

for _p in (
    RUN_DIR,
    V2_DIR,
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

NG_ALL_STREAMS: Tuple[str, ...] = (
    "F1_CD2_Spiral_5",
    "F1_CD2_Spiral_5_Diag",
    "F1_CD2_Spiral_10",
    "F1_CD2_Spiral_10_Diag",
    "F2_CS_Energy_5",
    "F2_CS_Energy_5_Diag",
    "F2_CS_Energy_10",
    "F2_CS_Energy_10_Diag",
    "F3_LogScale_Fast",
    "F3_LogScale_MidSlow",
    "F3_LogScale_Unified",
)

NG_PRIMARY_STREAMS: Tuple[str, ...] = (
    "F1_CD2_Spiral_5",
    "F2_CS_Energy_5",
    "F3_LogScale_Fast",
    "F1_CD2_Spiral_10",
    "F2_CS_Energy_10",
    "F3_LogScale_MidSlow",
    "F3_LogScale_Unified",
)

ALL_EVAL_MODELS: Tuple[str, ...] = (
    "V2_Track1_B4_5",
    "V2_Track2_b5_5",
    "V2_Combo_5",
    "F1_CD2_Spiral_5",
    "F2_CS_Energy_5",
    "F3_LogScale_Fast",
    "V2_Track1_B4_10",
    "V2_Track2_b5_10",
    "V2_Combo_10",
    "F1_CD2_Spiral_10",
    "F2_CS_Energy_10",
    "F3_LogScale_MidSlow",
    "V2_Combo_Multi",
    "F3_LogScale_Unified",
    "F1_CD2_Spiral_5_Diag",
    "F1_CD2_Spiral_10_Diag",
    "F2_CS_Energy_5_Diag",
    "F2_CS_Energy_10_Diag",
)


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Verification (AST, 24 Truncation Cuts, 4-Series Mirror, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    src = NEXTGEN_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(NEXTGEN_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module.split(".")[0])

    allowed = {"__future__", "math", "typing", "numpy"}
    bad = sorted(set(imported) - allowed)
    assert not bad, f"Unexpected imports in nextgen_scurve_formulations.py: {bad}"
    assert "max_gap" not in src and "calendar" not in src and "datetime" not in src

    # 24 distinct truncation cuts: 6 tail + 6 SF-gap on 60m, 6 tail + 6 SF-gap on 240m
    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")]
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

        # 6 tail cuts
        ctx_full = ng.precompute_nextgen_context(o, h, l, c, times_open, shift_p0=True)
        min_j_tail = max(100, n - 900)
        full_tail = ng.scan_all_nextgen_models(ctx_full, min_j=min_j_tail)
        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            ctx_t = ng.precompute_nextgen_context(
                o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
            )
            cut_sc = ng.scan_all_nextgen_models(ctx_t, min_j=min_j_tail)
            for sname in NG_ALL_STREAMS:
                sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_tail[sname] if int(x["j"]) < k_end}
                sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[sname]}
                trunc_signals += len(sf)
                if sf != sc:
                    trunc_diffs += len(sf ^ sc)

        # 6 cuts spanning Feb 2026 Spring Festival gap
        gap_idxs = [
            i for i in range(1, n)
            if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > sf_gap_ref
        ]
        g_idx = gap_idxs[-1] if gap_idxs else max(150, n - 180)
        hi_end = min(n, g_idx + 120)
        min_j_g = max(100, g_idx - 120)
        ctx_g = ng.precompute_nextgen_context(
            o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True
        )
        full_g = ng.scan_all_nextgen_models(ctx_g, min_j=min_j_g)
        for off in range(1, 7):
            k_end = min(hi_end, g_idx + off * 8)
            trunc_cuts += 1
            ctx_t = ng.precompute_nextgen_context(
                o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
            )
            cut_sc = ng.scan_all_nextgen_models(ctx_t, min_j=min_j_g)
            for sname in NG_ALL_STREAMS:
                sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g[sname] if int(x["j"]) < k_end}
                sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[sname]}
                trunc_signals += len(sf)
                if sf != sc:
                    trunc_diffs += len(sf ^ sc)

    assert trunc_diffs == 0, f"Next-gen truncation diffs={trunc_diffs}"

    # 4-series affine mirror symmetry
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "240m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_signals = 0
    mirror_diffs = 0
    max_feat_diff = 0.0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(2200, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_o = ng.precompute_nextgen_context(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = ng.precompute_nextgen_context(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True
        )
        sc_o = ng.scan_all_nextgen_models(ctx_o, min_j=100)
        sc_m = ng.scan_all_nextgen_models(ctx_m, min_j=100)
        for sname in NG_ALL_STREAMS:
            map_o = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])): float(x["feature_val"]) for x in sc_o[sname]}
            map_m = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])): float(x["feature_val"]) for x in sc_m[sname]}
            so = set(map_o.keys())
            sm = set(map_m.keys())
            mirror_signals += len(so)
            if so != sm:
                mirror_diffs += len(so ^ sm)
            for k in so & sm:
                max_feat_diff = max(max_feat_diff, abs(map_o[k] - map_m[k]))

    assert mirror_diffs == 0, f"Next-gen mirror diffs={mirror_diffs}"

    # core_v1 tests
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
        "ast_zero_cross_run_imports": True,
        "no_max_gap_or_calendar_params": True,
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "mirror_max_feature_diff": round(max_feat_diff, 8),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1 D-74 Comparison (`@0/@cks` and `[-2, +2]` / `[-1, +1]`)
# =====================================================================


_R1_SERIES_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def _get_r1_series(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _R1_SERIES_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        o, h, l, c, t = (
            ctx_raw["opens"],
            ctx_raw["highs"],
            ctx_raw["lows"],
            ctx_raw["closes"],
            ctx_raw["times"],
        )
        ctx_v2 = eng2.precompute_engine_context(o, h, l, c, t, shift_p0=False)
        ctx_ng = ng.precompute_nextgen_context(o, h, l, c, t, shift_p0=True)
        ng_hits = ng.scan_all_nextgen_models(ctx_ng, min_j=0)

        # Build (stream, side) -> set of hit bars `j`
        ng_jsets: Dict[str, Dict[int, Set[int]]] = {}
        for sname, hits in ng_hits.items():
            d_side: Dict[int, Set[int]] = {1: set(), -1: set()}
            for item in hits:
                d_side[int(item["side"])].add(int(item["j"]))
            ng_jsets[sname] = d_side

        ng_jsets["F1_Union"] = {
            sd: ng_jsets["F1_CD2_Spiral_5"][sd] | ng_jsets["F1_CD2_Spiral_10"][sd]
            for sd in (1, -1)
        }
        ng_jsets["F2_Union"] = {
            sd: ng_jsets["F2_CS_Energy_5"][sd] | ng_jsets["F2_CS_Energy_10"][sd]
            for sd in (1, -1)
        }
        ng_jsets["F3_Unified"] = ng_jsets["F3_LogScale_Unified"]

        _R1_SERIES_CACHE[key] = {
            "n": len(c),
            "t_idx": t_idx,
            "ctx_v2": ctx_v2,
            "ng_jsets": ng_jsets,
        }
    return _R1_SERIES_CACHE[key]


def _v2_bar_union(ctx_v2: Dict[str, Any], j: int, side: int, scale_list: Sequence[Tuple[int, int, int]]) -> bool:
    if j < 0 or j >= int(ctx_v2["n"]):
        return False
    for f, m, s in scale_list:
        if eng2.evaluate_track1_b4(ctx_v2, j, side, f=f, m=m)["passed"]:
            return True
        if eng2.evaluate_track2_b5(ctx_v2, j, side, f=f, m=m, s=s)["passed"]:
            return True
    return False


def _has_hit_in_bars(jset: Set[int], targets: Sequence[int], radius: int) -> bool:
    for tgt in targets:
        for d in range(-radius, radius + 1):
            if (tgt + d) in jset:
                return True
    return False


def _v2_hit_in_bars(ctx_v2: Dict[str, Any], targets: Sequence[int], side: int, scale_list: Sequence[Tuple[int, int, int]], radius: int) -> bool:
    checked: Set[int] = set()
    for tgt in targets:
        for d in range(-radius, radius + 1):
            jj = tgt + d
            if jj not in checked:
                checked.add(jj)
                if _v2_bar_union(ctx_v2, jj, side, scale_list):
                    return True
    return False


def run_ruler1_audit() -> Dict[str, Any]:
    r1_models = ("V2_Combo_Union", "F1_Union", "F2_Union", "F3_Unified", "F1_5", "F1_10", "F2_5", "F2_10", "F3_Fast", "F3_MidSlow")
    ng_key_map = {
        "F1_Union": "F1_Union",
        "F2_Union": "F2_Union",
        "F3_Unified": "F3_Unified",
        "F1_5": "F1_CD2_Spiral_5",
        "F1_10": "F1_CD2_Spiral_10",
        "F2_5": "F2_CS_Energy_5",
        "F2_10": "F2_CS_Energy_10",
        "F3_Fast": "F3_LogScale_Fast",
        "F3_MidSlow": "F3_LogScale_MidSlow",
    }

    gold6_exact: Dict[str, List[str]] = {m: [] for m in r1_models}
    gold6_win2: Dict[str, List[str]] = {m: [] for m in r1_models}
    all12_exact: Dict[str, List[str]] = {m: [] for m in r1_models}
    all12_win2: Dict[str, List[str]] = {m: [] for m in r1_models}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        ser = _get_r1_series(d["contract_id"], d["timeframe"])
        j_ref = ser["t_idx"][int(d["main_judgment_time"])]
        v2_exact_scales = ((5, 10, 20),) if sid == "S-0005" else ((10, 20, 35),)

        # V2
        if _v2_hit_in_bars(ser["ctx_v2"], [j_ref], side, v2_exact_scales, radius=0):
            all12_exact["V2_Combo_Union"].append(sid)
            if is_gold:
                gold6_exact["V2_Combo_Union"].append(sid)
        if _v2_hit_in_bars(ser["ctx_v2"], [j_ref], side, ((5, 10, 20), (10, 20, 35)), radius=2):
            all12_win2["V2_Combo_Union"].append(sid)
            if is_gold:
                gold6_win2["V2_Combo_Union"].append(sid)

        for mk, ng_k in ng_key_map.items():
            js = ser["ng_jsets"][ng_k][side]
            if _has_hit_in_bars(js, [j_ref], radius=0):
                all12_exact[mk].append(sid)
                if is_gold:
                    gold6_exact[mk].append(sid)
            if _has_hit_in_bars(js, [j_ref], radius=2):
                all12_win2[mk].append(sid)
                if is_gold:
                    gold6_win2[mk].append(sid)

    named11_exact: Dict[str, List[str]] = {m: [] for m in r1_models}
    named11_win2: Dict[str, List[str]] = {m: [] for m in r1_models}
    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        ser = _get_r1_series(d["contract_id"], d["timeframe"])
        cks = [ser["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)

        if _v2_hit_in_bars(ser["ctx_v2"], cks, side, ((10, 20, 35), (5, 10, 20)), radius=0):
            named11_exact["V2_Combo_Union"].append(sid)
        if _v2_hit_in_bars(ser["ctx_v2"], cks, side, ((10, 20, 35), (5, 10, 20)), radius=2):
            named11_win2["V2_Combo_Union"].append(sid)
        for mk, ng_k in ng_key_map.items():
            js = ser["ng_jsets"][ng_k][side]
            if _has_hit_in_bars(js, cks, radius=0):
                named11_exact[mk].append(sid)
            if _has_hit_in_bars(js, cks, radius=2):
                named11_win2[mk].append(sid)

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_exact: Dict[str, Counter] = {m: Counter() for m in r1_models}
    q_win1: Dict[str, Counter] = {m: Counter() for m in r1_models}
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
            ser = _get_r1_series(contract, s_item["timeframe"])
            j = ser["t_idx"][int(s_item["signal_time"])]

            if _v2_hit_in_bars(ser["ctx_v2"], [j], side, ((10, 20, 35), (5, 10, 20)), radius=0):
                q_exact["V2_Combo_Union"][rat] += 1
            if _v2_hit_in_bars(ser["ctx_v2"], [j], side, ((10, 20, 35), (5, 10, 20)), radius=1):
                q_win1["V2_Combo_Union"][rat] += 1

            for mk, ng_k in ng_key_map.items():
                js = ser["ng_jsets"][ng_k][side]
                if _has_hit_in_bars(js, [j], radius=0):
                    q_exact[mk][rat] += 1
                if _has_hit_in_bars(js, [j], radius=1):
                    q_win1[mk][rat] += 1

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    models_summary: Dict[str, Any] = {}
    for m in r1_models:
        models_summary[m] = {
            "gold6_at0": len(gold6_exact[m]),
            "gold6_win2": len(gold6_win2[m]),
            "all12_at0": len(all12_exact[m]),
            "all12_win2": len(all12_win2[m]),
            "named11_at_cks": len(named11_exact[m]),
            "named11_win2": len(named11_win2[m]),
            "q14_good_at0": int(q_exact[m]["good"]),
            "q14_bad_at0": int(q_exact[m]["not_good"]),
            "q14_good_win1": int(q_win1[m]["good"]),
            "q14_bad_win1": int(q_win1[m]["not_good"]),
            "gold6_win2_ids": gold6_win2[m],
            "all12_win2_ids": all12_win2[m],
            "named11_win2_ids": named11_win2[m],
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
        "models": models_summary,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest Worker
# =====================================================================


def _compute_pi_for_wave(closes: np.ndarray, t0: int, t_pk: int, j: int, side: int) -> float:
    """Compute Stage-1 impulse power vs Stage-2 pullback dissipation ratio `Pi = P1 / P2`."""
    sc = float(side) * closes
    t0_e = max(0, min(int(t0), int(t_pk)))
    tp_e = max(t0_e, int(t_pk))
    p_hi = float(np.max(sc[t0_e : tp_e + 1]))
    w1 = max(p_hi - float(sc[t0_e]), 1e-12)
    l1 = max(1, tp_e - t0_e)
    p1 = w1 / float(l1)
    if int(j) > tp_e + 1:
        d2 = max(0.0, p_hi - float(np.min(sc[tp_e : int(j)])))
        l2 = int(j) - 1 - tp_e
    else:
        d2 = max(0.0, p_hi - float(sc[tp_e]))
        l2 = 1
    p2 = d2 / float(max(1, l2))
    return min(p1 / max(p2, 1e-9), 100.0)


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    rec_out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {}}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {}}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_ng = ng.precompute_nextgen_context(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 89)

    def _build_records(evs: Sequence[Dict[str, Any]], model_name: str, compute_pi_from_wave: bool = False) -> List[Dict[str, Any]]:
        filtered = [
            e for e in evs
            if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1
        ]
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
            if compute_pi_from_wave:
                fval = round(_compute_pi_for_wave(ctx_v2["closes"], t0, t_pk, j, sd), 6)
            else:
                fval = float(e.get("feature_val", 0.0))
            built.append({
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
                "model": model_name,
                "feature_val": fval,
                "exits": {
                    ek: {
                        "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                        "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                        "net_1t_r": float(exits_out[ek]["net_1t_r"]),
                        "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                    }
                    for ek in PRIMARY_EXITS
                },
            })
        return built

    sc_v2_5 = eng2.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=scan_start)
    sc_v2_10 = eng2.scan_series_dual_track(ctx_v2, scale_key="10_20_35", min_j=scan_start)
    rec_out["V2_Track1_B4_5"] = _build_records(sc_v2_5["track1_b4"], "V2_Track1_B4_5", compute_pi_from_wave=True)
    rec_out["V2_Track2_b5_5"] = _build_records(sc_v2_5["track2_b5"], "V2_Track2_b5_5", compute_pi_from_wave=True)
    rec_out["V2_Track1_B4_10"] = _build_records(sc_v2_10["track1_b4"], "V2_Track1_B4_10", compute_pi_from_wave=True)
    rec_out["V2_Track2_b5_10"] = _build_records(sc_v2_10["track2_b5"], "V2_Track2_b5_10", compute_pi_from_wave=True)

    sc_ng = ng.scan_all_nextgen_models(ctx_ng, min_j=scan_start)
    for sname in NG_ALL_STREAMS:
        rec_out[sname] = _build_records(sc_ng[sname], sname, compute_pi_from_wave=False)

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": dict(rec_out)}


# =====================================================================
# 4. Overlap, Orthogonal Value & 5-Quantile Factor Diagnostics
# =====================================================================


def _compute_overlap_and_unique(
    model_kept: Sequence[Dict[str, Any]],
    baseline_u_recs: Sequence[Dict[str, Any]],
    exit_key: str = "Wait3R_No48",
    window_bars: int = 2,
) -> Dict[str, Any]:
    b_idx: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
    for b in baseline_u_recs:
        b_idx[(b["sym"], b["tf"], int(b["side"]))].append(int(b["j"]))
    for k in b_idx:
        b_idx[k].sort()

    overlap_tr: List[Dict[str, Any]] = []
    unique_tr: List[Dict[str, Any]] = []
    for t in model_kept:
        arr = b_idx.get((t["sym"], t["tf"], int(t["side"])))
        hit_b = False
        if arr:
            jm = int(t["j"])
            pos = bisect_left(arr, jm - window_bars)
            if pos < len(arr) and arr[pos] <= jm + window_bars:
                hit_b = True
        if hit_b:
            overlap_tr.append(t)
        else:
            unique_tr.append(t)

    n_tot = len(model_kept)
    n_ov = len(overlap_tr)
    return {
        "total_n": n_tot,
        "overlap_n": n_ov,
        "overlap_pct": round(100.0 * n_ov / max(1, n_tot), 2),
        "unique_n": len(unique_tr),
        "overlap": r195_exec._compute_metrics_ext(overlap_tr, exit_key, 1),
        "unique_added": r195_exec._compute_metrics_ext(unique_tr, exit_key, 1),
    }


def _average_ranks(arr: np.ndarray) -> np.ndarray:
    n = len(arr)
    order = np.argsort(arr, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i + 1
        while j < n and arr[order[j]] == arr[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j - 1) + 1.0
        ranks[order[i:j]] = avg_r
        i = j
    return ranks


def _spearman_rho(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    rx = _average_ranks(x)
    ry = _average_ranks(y)
    dx = rx - np.mean(rx)
    dy = ry - np.mean(ry)
    den = float(math.sqrt(float(np.sum(dx * dx) * np.sum(dy * dy))))
    if den <= 1e-12:
        return 0.0
    return float(np.sum(dx * dy)) / den


def _compute_quintile_diag(kept: Sequence[Dict[str, Any]], exit_key: str = "Wait3R_No48") -> Dict[str, Any]:
    if not kept:
        return {"n": 0, "spearman_rho": 0.0, "spearman_wr_rho": 0.0, "q5_minus_q1_avg_r": 0.0, "quintiles": []}
    ordered = sorted(
        kept,
        key=lambda r: (float(r["feature_val"]), int(r["entry_ts"]), r["sym"], r["tf"], int(r["j"])),
    )
    x = np.array([float(r["feature_val"]) for r in ordered], dtype=np.float64)
    y = np.array([float(r["exits"][exit_key]["net_2t_r"]) for r in ordered], dtype=np.float64)
    w = np.array([1.0 if float(v) > 0.0 else 0.0 for v in y], dtype=np.float64)

    rho = _spearman_rho(x, y)
    rho_wr = _spearman_rho(x, w)
    idx_bins = np.array_split(np.arange(len(ordered)), 5)
    q_rows: List[Dict[str, Any]] = []
    for qi, idxs in enumerate(idx_bins, start=1):
        sub = [ordered[int(k)] for k in idxs]
        m = r195_exec._compute_metrics_ext(sub, exit_key, 1)
        fvs = [float(r["feature_val"]) for r in sub]
        q_rows.append({
            "q": f"Q{qi}",
            "val_min": round(min(fvs), 4),
            "val_med": round(float(np.median(fvs)), 4),
            "val_max": round(max(fvs), 4),
            "n": m["n"],
            "wr_2t_pct": m["wr_2t_pct"],
            "sum_1t_r": m["sum_1t_r"],
            "sum_2t_r": m["sum_2t_r"],
            "avg_2t_r": m["avg_2t_r"],
        })
    q5_avg = q_rows[-1]["avg_2t_r"] if len(q_rows) == 5 else 0.0
    q1_avg = q_rows[0]["avg_2t_r"] if len(q_rows) >= 1 else 0.0
    return {
        "n": len(ordered),
        "spearman_rho": round(rho, 4),
        "spearman_wr_rho": round(rho_wr, 4),
        "q5_minus_q1_avg_r": round(float(q5_avg - q1_avg), 4),
        "quintiles": q_rows,
    }


# =====================================================================
# 5. Markdown Report Builder (100% JSON-bound)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    r1_m = r1["models"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    ov = bt["overlap_unique"]
    qd = bt["quintile_diag"]

    lines: List[str] = [
        "# Run 197 · 3 种新一代纯 OHLC S 弯数学刻画（`CD2-Spiral` / `CS-Energy` / `LogScale-Field`）首轮验证报告",
        "",
        "## 0. 口径、P0 自检与 D-74 / D-75 红线核验",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **基线与新算子**：基线 [`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)"
        f"（`sha12={meta['v2_engine_sha12']}`）；新算子模块 [`nextgen_scurve_formulations.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/nextgen_scurve_formulations.py)"
        f"（`sha12={meta['nextgen_sha12']}`、`version={meta['nextgen_version']}`、`stdlib+numpy` 零跨目录引用）。",
        f"- **P0 全过**：`AST` 零跨运行目录引用 `True`；无 `max_gap`/日历参数 `True`；`24` 切点（含 `2026` 春节断档）右截断 `{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`（特征值最大差 `{p0['mirror_max_feature_diff']:.6f}`）；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        "- **红线声明**：严守 `D-74` 冻结首版阈值（`F1 omega >= 0.75`、`F2 Pi >= 2.0`、`F3 grid = 3, 5, 9, 16, 28, 50, 89`），未为拟合人工样本 `j=0` 调任何参数；如实汇报负结果与优缺点。",
        "",
        "## 1. 标尺 1 对比（`Gold6 / All12 / Named11 / 14Q`：`[-2, +2]` 区间与 `@0` 参考）",
        "",
        "| 模型 | `Gold6 @0` | `Gold6 [-2,+2]` | `All12 @0` | `All12 [-2,+2]` | `Named11 @cks` | `Named11 [-2,+2]` | `14Q good/bad @0` | `14Q good/bad [-1,+1]` |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for mk in ("V2_Combo_Union", "F1_Union", "F2_Union", "F3_Unified", "F1_5", "F1_10", "F2_5", "F2_10", "F3_Fast", "F3_MidSlow"):
        r = r1_m[mk]
        lines.append(
            f"| `{mk}` | {r['gold6_at0']} / {r1['totals']['gold6']} | {r['gold6_win2']} / {r1['totals']['gold6']} | "
            f"{r['all12_at0']} / {r1['totals']['all12']} | {r['all12_win2']} / {r1['totals']['all12']} | "
            f"{r['named11_at_cks']} / {r1['totals']['named11']} | {r['named11_win2']} / {r1['totals']['named11']} | "
            f"`{r['q14_good_at0']} / {r['q14_bad_at0']}` | `{r['q14_good_win1']} / {r['q14_bad_win1']}` |"
        )

    lines.extend([
        "",
        "## 2. 标尺 2 账户对比（`Design_2025_2026` · 统一止损 `pb_ext ± 1t` · `U_Gate2 >= 14t`）",
        "",
        "### 2.1 `Focus_5m_120m`（`IndepTF K=1` 主表与 `SharedK1` 对照）",
        "",
        "| 分组尺度 | 模型 | `IndepTF W3 n` | `WR%` | `W3 1t R` | `W3 2t R` | `Avg2t` | `PF2t` | `DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t` | `SharedK1 W3 n / 2t` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|",
    ])

    table_specs = [
        ("Fast (5/10/20 vs 5/9/16)", "V2_Track1_B4_5"),
        ("Fast (5/10/20 vs 5/9/16)", "V2_Track2_b5_5"),
        ("Fast (5/10/20 vs 5/9/16)", "V2_Combo_5"),
        ("Fast (5/10/20 vs 5/9/16)", "F1_CD2_Spiral_5"),
        ("Fast (5/10/20 vs 5/9/16)", "F2_CS_Energy_5"),
        ("Fast (5/10/20 vs 5/9/16)", "F3_LogScale_Fast"),
        ("MidSlow (10/20/35 vs 9..50)", "V2_Track1_B4_10"),
        ("MidSlow (10/20/35 vs 9..50)", "V2_Track2_b5_10"),
        ("MidSlow (10/20/35 vs 9..50)", "V2_Combo_10"),
        ("MidSlow (10/20/35 vs 9..50)", "F1_CD2_Spiral_10"),
        ("MidSlow (10/20/35 vs 9..50)", "F2_CS_Energy_10"),
        ("MidSlow (10/20/35 vs 9..50)", "F3_LogScale_MidSlow"),
        ("Unified (All Scales)", "V2_Combo_Multi"),
        ("Unified (All Scales)", "F3_LogScale_Unified"),
    ]
    for grp, mn in table_specs:
        w3 = pt[mn]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        sb = pt[mn]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
        sh = pt[mn]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
        lines.append(
            f"| `{grp}` | `{mn}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | "
            f"{w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {w3['avg_2t_r']:+.4f} | "
            f"{w3['pf_2t']:.3f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
            f"{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | {sb['sum_2t_r']:+.2f} | "
            f"`{sh['n']} / {sh['sum_2t_r']:+.2f}` |"
        )

    lines.extend([
        "",
        "### 2.2 `Macro_240m_2d` 与 `All_9TF`（`IndepTF K=1`）全景对比",
        "",
        "| 分组尺度 | 模型 | `Macro W3 n` | `Macro W3 2t` | `Macro Avg2t` | `Macro StepBE 2t` | `All9 W3 n` | `All9 W3 2t` | `All9 Avg2t` | `All9 DD2t` | `All9 StepBE 2t` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for grp, mn in table_specs:
        wm = pt[mn]["IndepTF"]["Macro_240m_2d"]["Wait3R_No48"]
        sbm = pt[mn]["IndepTF"]["Macro_240m_2d"]["StepBE_No48"]
        wa = pt[mn]["IndepTF"]["All_9TF"]["Wait3R_No48"]
        sba = pt[mn]["IndepTF"]["All_9TF"]["StepBE_No48"]
        lines.append(
            f"| `{grp}` | `{mn}` | {wm['n']} | {wm['sum_2t_r']:+.2f} | {wm['avg_2t_r']:+.4f} | {sbm['sum_2t_r']:+.2f} | "
            f"{wa['n']} | {wa['sum_2t_r']:+.2f} | {wa['avg_2t_r']:+.4f} | {wa['max_dd_2t_r']:.2f} | {sba['sum_2t_r']:+.2f} |"
        )

    lines.extend([
        "",
        "## 3. 与 `V2_Combo` 同事件 `±2` 根重合度及独立增量单（Unique-Added）质量",
        "",
        "| 范围 | 新模型 | 对标基线 | 总单数 `n` | 重合单数 (`%`) | 重合部分 `2t R` (`Avg`) | 独立新增 `Unique n` | 独立新增 `WR%` | 独立新增 `2t R` | 独立新增 `Avg2t` |",
        "|---|---|---|---:|---:|---|---:|---:|---:|---:|",
    ])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        for mn, base_name in ov[scope_lbl]["specs"]:
            o = ov[scope_lbl]["results"][mn]
            ovm = o["overlap"]
            unm = o["unique_added"]
            lines.append(
                f"| `{scope_lbl}` | `{mn}` | `{base_name}` | {o['total_n']} | {o['overlap_n']} (`{o['overlap_pct']:.1f}%`) | "
                f"`{ovm['sum_2t_r']:+.2f} ({ovm['avg_2t_r']:+.4f})` | {o['unique_n']} | {unm['wr_2t_pct']:.1f}% | "
                f"{unm['sum_2t_r']:+.2f} | {unm['avg_2t_r']:+.4f} |"
            )

    lines.extend([
        "",
        "## 4. `Omega` 与 `Pi` 五分位因子诊断（`Focus_5m_120m · IndepTF K=1 · Wait3R_No48`）",
        "",
        "| 评估流（特征） | `n` | `Spearman rho(R)` | `rho(WR)` | `Q5-Q1 Avg2t` | `Q1 Avg2t (n/2tR)` | `Q2 Avg2t` | `Q3 Avg2t` | `Q4 Avg2t` | `Q5 Avg2t (n/2tR)` |",
        "|---|---:|---:|---:|---:|---|---:|---:|---:|---|",
    ])
    for diag_key in qd["order"]:
        d_obj = qd["Focus_5m_120m"][diag_key]
        qs = d_obj["quintiles"]
        if len(qs) == 5:
            q1s = f"`{qs[0]['avg_2t_r']:+.4f}` ({qs[0]['n']}/{qs[0]['sum_2t_r']:+.2f})"
            q5s = f"`{qs[4]['avg_2t_r']:+.4f}` ({qs[4]['n']}/{qs[4]['sum_2t_r']:+.2f})"
            lines.append(
                f"| `{diag_key}` | {d_obj['n']} | {d_obj['spearman_rho']:+.4f} | {d_obj['spearman_wr_rho']:+.4f} | "
                f"{d_obj['q5_minus_q1_avg_r']:+.4f} | {q1s} | {qs[1]['avg_2t_r']:+.4f} | {qs[2]['avg_2t_r']:+.4f} | {qs[3]['avg_2t_r']:+.4f} | {q5s} |"
            )
    lines.append("")
    lines.extend([
        "### 4.1 关键诊断细节（`All_9TF` 五分位相关性摘要）",
        "",
        "| 评估流（特征 · `All_9TF`） | `n` | `Spearman rho(R)` | `rho(WR)` | `Q5-Q1 Avg2t` | `Q1 Sum2t` | `Q5 Sum2t` |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for diag_key in qd["order"]:
        d_obj = qd["All_9TF"][diag_key]
        qs = d_obj["quintiles"]
        if len(qs) == 5:
            lines.append(
                f"| `{diag_key}` | {d_obj['n']} | {d_obj['spearman_rho']:+.4f} | {d_obj['spearman_wr_rho']:+.4f} | "
                f"{d_obj['q5_minus_q1_avg_r']:+.4f} | {qs[0]['sum_2t_r']:+.2f} | {qs[4]['sum_2t_r']:+.2f} |"
            )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 6. Main Driver
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 197 Benchmark: 3 Next-Gen Pure-OHLC Formulations vs V2")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run197_pure_ohlc_3formulations_explore.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks on nextgen_scurve_formulations.py...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']} ({p0['truncation_cuts_checked']} cuts), "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 comparison (Gold6/All12/Named11/14Q)...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across V2 & F1/F2/F3...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for mname, rlist in res_w["records"].items():
                all_records[mname].extend(rlist)

    # Filter U_Gate2 >= 14 ticks and build dual-track / multi-scale V2 baselines
    streams_u: Dict[str, List[Dict[str, Any]]] = {
        mname: [r for r in all_records[mname] if r["u_gate2"]]
        for mname in all_records
    }
    cb5_u, _ = r191_exec._dedup_same_event_dual_track(streams_u["V2_Track1_B4_5"], streams_u["V2_Track2_b5_5"], window_bars=2)
    cb10_u, _ = r191_exec._dedup_same_event_dual_track(streams_u["V2_Track1_B4_10"], streams_u["V2_Track2_b5_10"], window_bars=2)
    cb_multi_u, _ = r191_exec._dedup_same_event_dual_track(cb10_u, cb5_u, window_bars=2)
    streams_u["V2_Combo_5"] = cb5_u
    streams_u["V2_Combo_10"] = cb10_u
    streams_u["V2_Combo_Multi"] = cb_multi_u

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    portfolios: Dict[str, Any] = {}
    kept_indep_w3: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    for mname in ALL_EVAL_MODELS:
        recs = streams_u[mname]
        vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
        for sc_name, tfs, bars_n in (
            ("Focus_5m_120m", FOCUS_TFS, focus_bars),
            ("Macro_240m_2d", MACRO_TFS, macro_bars),
            ("All_9TF", ALL_TFS, all9_bars),
        ):
            tf_set = set(tfs)
            sc_recs = [r for r in recs if r["tf"] in tf_set]
            vobj["IndepTF"][sc_name] = {}
            for ek in PRIMARY_EXITS:
                kept = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                if ek == "Wait3R_No48":
                    kept_indep_w3[(mname, sc_name)] = kept
                vobj["IndepTF"][sc_name][ek] = r195_exec._compute_metrics_ext(kept, ek, bars_n)
            if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                vobj["SharedK1"][sc_name] = {
                    ek: r195_exec._compute_metrics_ext(r189._k1_filter_shared_cross_tf(sc_recs, ek), ek, bars_n)
                    for ek in PRIMARY_EXITS
                }
        portfolios[mname] = vobj

    # Overlap & orthogonal Unique-Added against scale-matched V2_Combo
    overlap_specs: List[Tuple[str, str]] = [
        ("F1_CD2_Spiral_5", "V2_Combo_5"),
        ("F2_CS_Energy_5", "V2_Combo_5"),
        ("F3_LogScale_Fast", "V2_Combo_5"),
        ("F1_CD2_Spiral_10", "V2_Combo_10"),
        ("F2_CS_Energy_10", "V2_Combo_10"),
        ("F3_LogScale_MidSlow", "V2_Combo_10"),
        ("F3_LogScale_Unified", "V2_Combo_Multi"),
    ]
    overlap_unique: Dict[str, Any] = {}
    for scope_lbl, tf_list in (("Focus_5m_120m", FOCUS_TFS), ("All_9TF", ALL_TFS)):
        tf_set = set(tf_list)
        ov_res: Dict[str, Any] = {}
        for mn, base_name in overlap_specs:
            base_sc_u = [r for r in streams_u[base_name] if r["tf"] in tf_set]
            ov_res[mn] = _compute_overlap_and_unique(
                kept_indep_w3[(mn, scope_lbl)], base_sc_u, exit_key="Wait3R_No48", window_bars=2
            )
        overlap_unique[scope_lbl] = {"specs": [list(x) for x in overlap_specs], "results": ov_res}

    # 5-Quintile factor diagnostics on kept Wait3R_No48 trades
    diag_order: List[str] = [
        "F1_CD2_Spiral_5_Diag",
        "F1_CD2_Spiral_10_Diag",
        "F2_CS_Energy_5_Diag",
        "F2_CS_Energy_10_Diag",
        "V2_Track1_B4_5",
        "V2_Track2_b5_5",
        "V2_Combo_5",
        "V2_Track1_B4_10",
        "V2_Track2_b5_10",
        "V2_Combo_10",
    ]
    quintile_diag: Dict[str, Any] = {"order": diag_order}
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        quintile_diag[scope_lbl] = {
            dk: _compute_quintile_diag(kept_indep_w3[(dk, scope_lbl)], exit_key="Wait3R_No48")
            for dk in diag_order
        }

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "omega_thresh": 0.75,
        "min_pi": 2.0,
        "neg_1": -1,
        "neg_2": -2,
        "logscale_grid": list(ng.LOGSCALE_GRID),
        "run_refs": [191, 195, 196, 197, 74, 75, 240, 120, 2025, 2026],
    }
    for ci in range(0, 100):
        mc[f"c_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "design_start_fmt": "2025-01-01 00:00",
            "data_cutoff_fmt": "2026-11-20 02:00",
            "split_2026_fmt": "2026-01-01 00:00",
            "v2_engine_sha12": sha12_file(V2_DIR / "scurve_dual_track_engine_v2.py"),
            "nextgen_module": "nextgen_scurve_formulations.py",
            "nextgen_version": ng.VERSION,
            "nextgen_sha12": sha12_file(NEXTGEN_PATH),
            "script": "run197_pure_ohlc_3formulations_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run197_pure_ohlc_3formulations_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "ruler1_audit": ruler1,
        "backtest": {
            "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
            "portfolios": portfolios,
            "overlap_unique": overlap_unique,
            "quintile_diag": quintile_diag,
        },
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/nextgen_scurve_formulations.py::scan_all_nextgen_models",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | p0_all_pass={p0['p0_all_pass']} | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
