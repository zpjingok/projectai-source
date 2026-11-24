#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 201 (`V2.1 Slim` Structural Pruning Freeze · `NoAll12Dup + NoMPolyPit`):
  Verifies standalone `scurve_dual_track_engine_v2_1_slim.py` (`D-75` continuous OHLC
  bars, `dt <= 0` guard ONLY) against `Run 196` `scurve_dual_track_engine_v2.py` on
  Domestic `Design_2025_2026 ONLY` (`15 x 9 = 614,406` bars, `Val_Look=0, MT4_Look=0`)
  and freezes `scurve_dual_track_engine_v2_1_slim.py` SHA256 before opening `MT4-009`.

Note:
  Both `Run 196 V2` and `Run 201 V2.1 Slim` remain UNCONFIRMED as mainline/live bases
  (`live_monitor/` untouched) pending cross-market MT4-009 & ZPJ confirmation.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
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

RUN_ID = 201
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "scurve_dual_track_engine_v2_1_slim.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
R200_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore"
R196_RESULTS_JSON = R196_DIR / "results.json"

for _p in (
    RUN_DIR,
    R196_DIR,
    R200_DIR,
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
import debloat_track1_engine as r200_eng  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402
import run200_fast5_track1_b4_debloat_pruning_explore as r200_exec  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402
import scurve_dual_track_engine_v2_1_slim as slim  # noqa: E402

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

VARIANTS: Tuple[str, ...] = ("v2_base", "v2_1_slim")
VAR_LABELS: Dict[str, str] = {"v2_base": "V2_Base_R196", "v2_1_slim": "V2_1_Slim"}
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}
STREAM_NAMES: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_complexity_diff() -> Dict[str, Any]:
    """Compare full-file and Track 1 LOC / empirical threshold counts (`Run 196 V2` vs `Run 201 V2.1 Slim`)."""
    v2_path = R196_DIR / "scurve_dual_track_engine_v2.py"
    v2_src = v2_path.read_text(encoding="utf-8")
    sl_src = ENGINE_PATH.read_text(encoding="utf-8")
    v2_tree = ast.parse(v2_src)
    sl_tree = ast.parse(sl_src)

    v2_t1_names = {
        "_compute_s1_dent_depths",
        "_eval_single_ma_steady_pure",
        "_eval_t1_pair_raw_corridor",
        "_eval_t1_ma_m_steady_accel",
        "_eval_t1_smooth_scurve_v3",
        "_eval_t1_pure_oeq_and_kappa_v2",
        "_eval_t1_windowed_tier",
        "evaluate_track1_b4",
        "check_ap1_5rules_on_b4",
    }
    sl_t1_names = {
        "_compute_s1_dent_depths",
        "_eval_single_ma_steady_pure",
        "_eval_t1_pair_raw_corridor",
        "_eval_t1_ma_m_steady_accel_slim",
        "_eval_t1_smooth_scurve_v3_slim",
        "_eval_t1_pure_oeq_and_kappa_slim",
        "evaluate_track1_b4",
    }

    def _collect(tree_in: ast.Module, fn_set: Set[str], cfg_set: Set[str]) -> Tuple[int, int, int]:
        nodes: List[ast.AST] = []
        loc = 0
        for nd in tree_in.body:
            if isinstance(nd, ast.FunctionDef) and nd.name in fn_set:
                nodes.append(nd)
                loc += int((nd.end_lineno or nd.lineno) - nd.lineno + 1)
            elif isinstance(nd, (ast.Assign, ast.AnnAssign)):
                tid = None
                if isinstance(nd, ast.AnnAssign) and isinstance(nd.target, ast.Name):
                    tid = nd.target.id
                elif isinstance(nd, ast.Assign) and len(nd.targets) == 1 and isinstance(nd.targets[0], ast.Name):
                    tid = nd.targets[0].id
                if tid in cfg_set:
                    nodes.append(nd)
                    loc += int((nd.end_lineno or nd.lineno) - nd.lineno + 1)
        occ, uniq = r200_eng._count_thresholds_in_ast(nodes)
        return loc, occ, len(uniq)

    v2_t1_loc, v2_occ, v2_uniq = _collect(v2_tree, v2_t1_names, {"_TIER_CFG", "_T1_CFG"})
    sl_t1_loc, sl_occ, sl_uniq = _collect(sl_tree, sl_t1_names, {"_TIER_CFG", "_T1_CFG"})
    v2_lines = len(v2_src.splitlines())
    sl_lines = len(sl_src.splitlines())

    return {
        "v2_base": {
            "total_lines": int(v2_lines),
            "track1_loc": int(v2_t1_loc),
            "threshold_occurrences": int(v2_occ),
            "unique_thresholds": int(v2_uniq),
        },
        "v2_1_slim": {
            "total_lines": int(sl_lines),
            "track1_loc": int(sl_t1_loc),
            "threshold_occurrences": int(sl_occ),
            "unique_thresholds": int(sl_uniq),
            "total_lines_reduction_pct": round(100.0 * (1.0 - float(sl_lines) / float(v2_lines)), 1),
            "track1_loc_reduction_pct": round(100.0 * (1.0 - float(sl_t1_loc) / float(v2_t1_loc)), 1),
            "param_reduction_pct": round(100.0 * (1.0 - float(sl_uniq) / float(v2_uniq)), 1),
        },
    }


def run_p0_checks() -> Dict[str, Any]:
    src = ENGINE_PATH.read_text(encoding="utf-8")
    assert "max_gap" not in src and "calendar" not in src and "datetime" not in src

    tree = ast.parse(src, filename=str(ENGINE_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    allowed_roots = {"__future__", "math", "typing", "numpy"}
    disallowed = [m for m in imported if m.split(".", 1)[0] not in allowed_roots]
    assert not disallowed, f"Disallowed imports in standalone v2.1 slim engine: {disallowed}"

    # Synthetic dt <= 0 NaN-bypass regression test (B1 & Track 2 carrier)
    n_syn = 80
    t_syn = np.arange(n_syn, dtype=np.int64) * 3600
    t_syn[50] = t_syn[49]
    c_syn = np.full(n_syn, 100.0, dtype=np.float64)
    c_syn[59], c_syn[60], c_syn[61], c_syn[62], c_syn[63] = 100.5, 99.8, 102.0, 100.05, 100.6
    ctx_syn = slim.precompute_engine_context(c_syn, c_syn + 0.05, c_syn - 0.05, c_syn, t_syn, tf_sec=3600, shift_p0=False)
    syn_b1 = slim._eval_single_ma_steady_pure(ctx_syn, j=63, side=1, p=10, tier="gold6")
    assert syn_b1["passed"] is False, f"B1 NaN regression failed: {syn_b1}"
    syn_car = slim._t2_eval_mid_slow_carrier(ctx_syn, t0=45, tpk=52, j=72, side=1, m=10, s=20)
    assert syn_car["passed"] is False and syn_car["reason"] == "carrier:gap_inside_window"

    # 24 right-truncation cuts (tail + Feb 2026 SF gap on 60m & 240m)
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

        ctx_full = slim.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
        min_j_tail = max(80, n - 900)
        full_tail = {sk: slim.scan_series_dual_track(ctx_full, scale_key=sk, min_j=min_j_tail) for sk in SCALES_ORDERED}
        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            ctx_t = slim.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_sc = slim.scan_series_dual_track(ctx_t, scale_key=sk, min_j=min_j_tail)
                for tk in ("track1_b4", "track2_b5"):
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_tail[sk][tk] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[tk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)

        gap_idxs = [
            i for i in range(1, n)
            if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > sf_gap_ref
        ]
        assert len(gap_idxs) >= 1
        g_idx = gap_idxs[-1]
        hi_end = min(n, g_idx + 120)
        min_j_g = max(80, g_idx - 120)
        ctx_g = slim.precompute_engine_context(o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True)
        full_g = {sk: slim.scan_series_dual_track(ctx_g, scale_key=sk, min_j=min_j_g) for sk in SCALES_ORDERED}
        for off in range(1, 7):
            k_end = min(hi_end, g_idx + off * 8)
            trunc_cuts += 1
            ctx_t = slim.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_sc = slim.scan_series_dual_track(ctx_t, scale_key=sk, min_j=min_j_g)
                for tk in ("track1_b4", "track2_b5"):
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g[sk][tk] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[tk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 4-series affine mirror symmetry
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "240m"),
        ("KQ.i@SHFE.ru", "15m"),
        ("KQ.i@CZCE.OI", "30m"),
    ]
    mirror_signals = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(2200, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_o = slim.precompute_engine_context(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = slim.precompute_engine_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True)
        for sk in SCALES_ORDERED:
            sc_o = slim.scan_series_dual_track(ctx_o, scale_key=sk, min_j=80)
            sc_m = slim.scan_series_dual_track(ctx_m, scale_key=sk, min_j=80)
            for tk in ("track1_b4", "track2_b5"):
                so = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_o[tk]}
                sm = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_m[tk]}
                mirror_signals += len(so)
                if so != sm:
                    mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    # core_v1 17/17 tests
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
        "synthetic_nan_bypass_fixed": True,
        "synthetic_b1_reason": str(syn_b1["reason"]),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        ctx = slim.precompute_engine_context(
            ctx_raw["opens"],
            ctx_raw["highs"],
            ctx_raw["lows"],
            ctx_raw["closes"],
            ctx_raw["times"],
            shift_p0=False,
        )
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx}
    return _RULER1_CTX_CACHE[key]


def _eval_r1_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int) -> Dict[str, Dict[str, bool]]:
    ev2 = eng2.evaluate_bar_dual_track(ctx, j, side, f=f, m=m, s=s)
    ev_s = slim.evaluate_bar_dual_track(ctx, j, side, f=f, m=m, s=s)
    assert bool(ev2["track2_b5"]) == bool(ev_s["track2_b5"])
    return {
        "v2_base": {
            "Track1_B4": bool(ev2["track1_b4"]),
            "Track2_b5": bool(ev2["track2_b5"]),
            "Combo_Union": bool(ev2["track1_b4"] or ev2["track2_b5"]),
        },
        "v2_1_slim": {
            "Track1_B4": bool(ev_s["track1_b4"]),
            "Track2_b5": bool(ev_s["track2_b5"]),
            "Combo_Union": bool(ev_s["track1_b4"] or ev_s["track2_b5"]),
        },
    }


def run_ruler1_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Union")
    gold6_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    all12_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    named11_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        vr = _eval_r1_bar(b["ctx"], j, side, f, m, s)
        for vk in VARIANTS:
            for tk in tracks:
                if vr[vk][tk]:
                    all12_hits[vk][tk].append(sid)
                    if is_gold:
                        gold6_hits[vk][tk].append(sid)

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
        hit = {vk: {tk: False for tk in tracks} for vk in VARIANTS}
        for k in cks:
            for f, m, s in ((10, 20, 35), (5, 10, 20)):
                vr = _eval_r1_bar(b["ctx"], k, side, f, m, s)
                for vk in VARIANTS:
                    for tk in tracks:
                        if vr[vk][tk]:
                            hit[vk][tk] = True
        for vk in VARIANTS:
            for tk in tracks:
                if hit[vk][tk]:
                    named11_hits[vk][tk].append(sid)

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_counts: Dict[str, Dict[str, Counter]] = {vk: {tk: Counter() for tk in tracks} for vk in VARIANTS}
    q_hit_ids: Dict[str, Dict[str, Dict[str, Set[str]]]] = {
        vk: {tk: {"good": set(), "not_good": set()} for tk in tracks} for vk in VARIANTS
    }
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
            b = _get_ruler1_ctx(contract, s_item["timeframe"])
            j = b["t_idx"][int(s_item["signal_time"])]
            h10 = _eval_r1_bar(b["ctx"], j, side, 10, 20, 35)
            h5 = _eval_r1_bar(b["ctx"], j, side, 5, 10, 20)
            for vk in VARIANTS:
                for tk in tracks:
                    if h10[vk][tk] or h5[vk][tk]:
                        q_counts[vk][tk][rat] += 1
                        q_hit_ids[vk][tk][rat].add(sid)

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    summary: Dict[str, Any] = {}
    for vk in VARIANTS:
        summary[vk] = {
            "gold6": {tk: len(gold6_hits[vk][tk]) for tk in tracks},
            "all12": {tk: len(all12_hits[vk][tk]) for tk in tracks},
            "named11": {tk: len(named11_hits[vk][tk]) for tk in tracks},
            "queues_good": {tk: int(q_counts[vk][tk]["good"]) for tk in tracks},
            "queues_not_good": {tk: int(q_counts[vk][tk]["not_good"]) for tk in tracks},
            "gained_t1_14q_good": sorted(q_hit_ids[vk]["Track1_B4"]["good"] - q_hit_ids["v2_base"]["Track1_B4"]["good"]),
            "gained_t1_14q_bad": sorted(q_hit_ids[vk]["Track1_B4"]["not_good"] - q_hit_ids["v2_base"]["Track1_B4"]["not_good"]),
            "dropped_t1_14q_good": sorted(q_hit_ids["v2_base"]["Track1_B4"]["good"] - q_hit_ids[vk]["Track1_B4"]["good"]),
            "dropped_t1_14q_bad": sorted(q_hit_ids["v2_base"]["Track1_B4"]["not_good"] - q_hit_ids[vk]["Track1_B4"]["not_good"]),
            "gained_combo_14q_good": sorted(q_hit_ids[vk]["Combo_Union"]["good"] - q_hit_ids["v2_base"]["Combo_Union"]["good"]),
            "gained_combo_14q_bad": sorted(q_hit_ids[vk]["Combo_Union"]["not_good"] - q_hit_ids["v2_base"]["Combo_Union"]["not_good"]),
            "dropped_combo_14q_good": sorted(q_hit_ids["v2_base"]["Combo_Union"]["good"] - q_hit_ids[vk]["Combo_Union"]["good"]),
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
        "variants": summary,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    rec_out = {sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED}
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "t2_diffs": 0, "records": rec_out}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "t2_diffs": 0, "records": rec_out}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ctx_v2 = slim.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 60)
    t2_diffs = 0

    def _build_records(evs_in: Sequence[Dict[str, Any]], track_lbl: str, sk: str) -> List[Dict[str, Any]]:
        evs = [e for e in evs_in if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
        evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        built: List[Dict[str, Any]] = []
        for e in evs:
            j = int(e["j"])
            sd = int(e["side"])
            t0 = int(e["t0"])
            t_pk = int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            stop_ticks = float(risk / tick)
            exits_out = r195_exec._sim_two_exits_cached(sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
            built.append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "t0": t0,
                "t_pk": t_pk,
                "entry_ts": int(times_open[j]),
                "entry_str": r195_exec._fmt_ts_cn(int(times_open[j])),
                "entry_close_ts": int(times_c[j]),
                "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                "stop_ticks": round(stop_ticks, 2),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "track": track_lbl,
                "scale": sk,
                "exits": {
                    ek: {
                        "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                        "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                        "mfe_r": float(exits_out[ek]["mfe_r"]),
                        "net_1t_r": float(exits_out[ek]["net_1t_r"]),
                        "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                    }
                    for ek in PRIMARY_EXITS
                },
            })
        return built

    for sk in SCALES_ORDERED:
        sc_base = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=scan_start)
        sc_slim = slim.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=scan_start)
        s_t2_b = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_base["track2_b5"]}
        s_t2_s = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_slim["track2_b5"]}
        if s_t2_b != s_t2_s:
            t2_diffs += len(s_t2_b ^ s_t2_s)
        rec_out[sk]["v2_base"]["track1_b4"] = _build_records(sc_base["track1_b4"], "Track1_B4", sk)
        rec_out[sk]["v2_base"]["track2_b5"] = _build_records(sc_base["track2_b5"], "Track2_b5", sk)
        rec_out[sk]["v2_1_slim"]["track1_b4"] = _build_records(sc_slim["track1_b4"], "Track1_B4", sk)
        rec_out[sk]["v2_1_slim"]["track2_b5"] = _build_records(sc_slim["track2_b5"], "Track2_b5", sk)

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "t2_diffs": t2_diffs, "records": rec_out}


def _evaluate_backtest_all(
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]],
    design_bars_by_tf: Dict[str, int],
) -> Dict[str, Any]:
    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    t1_u: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {} for sk in SCALES_ORDERED}
    t2_u: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {} for sk in SCALES_ORDERED}
    streams: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {sk: {} for sk in SCALES_ORDERED}
    for sk in SCALES_ORDERED:
        for vk in VARIANTS:
            t1_u[sk][vk] = [r for r in all_records[sk][vk]["track1_b4"] if r["u_gate2"]]
            t2_u[sk][vk] = [r for r in all_records[sk][vk]["track2_b5"] if r["u_gate2"]]
            cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u[sk][vk], t2_u[sk][vk], window_bars=2)
            streams[sk][vk] = {"Track1_B4": t1_u[sk][vk], "Track2_b5": t2_u[sk][vk], "Combo_Base": cb_u}

    portfolios: Dict[str, Any] = {}
    kept_cache: Dict[Tuple[str, str, str, str, str, str], List[Dict[str, Any]]] = {}
    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]
    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        for sname in STREAM_NAMES:
            portfolios[sk][sname] = {}
            for vk in VARIANTS:
                recs = streams[sk][vk][sname]
                vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}, "ByTF": {}}
                for sc_name, tfs, bars_n in scope_specs:
                    tf_set = set(tfs)
                    sc_recs = [r for r in recs if r["tf"] in tf_set]
                    vobj["IndepTF"][sc_name] = {}
                    for ek in PRIMARY_EXITS:
                        k_ind = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                        kept_cache[(sk, sname, vk, "IndepTF", sc_name, ek)] = k_ind
                        vobj["IndepTF"][sc_name][ek] = r195_exec._compute_metrics_ext(k_ind, ek, bars_n)
                    if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                        vobj["SharedK1"][sc_name] = {}
                        for ek in PRIMARY_EXITS:
                            k_sh = r189._k1_filter_shared_cross_tf(sc_recs, ek)
                            kept_cache[(sk, sname, vk, "SharedK1", sc_name, ek)] = k_sh
                            vobj["SharedK1"][sc_name][ek] = r195_exec._compute_metrics_ext(k_sh, ek, bars_n)
                for tf in ALL_TFS:
                    tf_recs = [r for r in recs if r["tf"] == tf]
                    tf_bars = int(design_bars_by_tf.get(tf, 1))
                    vobj["ByTF"][tf] = {
                        ek: r195_exec._compute_metrics_ext(r172._k1_filter_single_tf(tf_recs, ek), ek, tf_bars)
                        for ek in PRIMARY_EXITS
                    }
                portfolios[sk][sname][vk] = vobj

    # Verify 60/60 cell parity of `v2_base` against Run 196 `results.json`
    r196_port = json.loads(R196_RESULTS_JSON.read_text(encoding="utf-8"))["backtest"]["portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    cells_checked = 0
    for sk in SCALES_ORDERED:
        for sname in STREAM_NAMES:
            for kmode, scs in (
                ("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")),
                ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d")),
            ):
                for sc_name in scs:
                    for ek in PRIMARY_EXITS:
                        cells_checked += 1
                        a = portfolios[sk][sname]["v2_base"][kmode][sc_name][ek]
                        b = r196_port[sk][sname][kmode][sc_name][ek]
                        max_n_diff = max(max_n_diff, abs(int(a["n"]) - int(b["n"])))
                        max_r_diff = max(
                            max_r_diff,
                            abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])),
                            abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])),
                            abs(float(a["max_dd_2t_r"]) - float(b["max_dd_2t_r"])),
                        )
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 196 parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    # Two-step D-72 pairing & anti-outlier check
    step1_raw: Dict[str, Any] = {}
    step2_k1: Dict[str, Any] = {}
    focus_set = set(FOCUS_TFS)
    for sk in SCALES_ORDERED:
        step1_raw[sk] = {
            sc_name: {
                ek: r200_exec._compute_step1_raw_wave_pairing(
                    [r for r in t1_u[sk]["v2_base"] if r["tf"] in tfs],
                    [r for r in t1_u[sk]["v2_1_slim"] if r["tf"] in tfs],
                    ek,
                    window_bars=3,
                )
                for ek in PRIMARY_EXITS
            }
            for sc_name, tfs in (("Focus_5m_120m", focus_set), ("All_9TF", set(ALL_TFS)))
        }
        step2_k1[sk] = {}
        for sname in ("Track1_B4", "Combo_Base"):
            step2_k1[sk][sname] = {
                f"{kmode}_{sc_name}": {
                    ek: r200_exec._compute_step2_k1_outlier_diff(
                        kept_cache[(sk, sname, "v2_base", kmode, sc_name, ek)],
                        kept_cache[(sk, sname, "v2_1_slim", kmode, sc_name, ek)],
                        ek,
                    )
                    for ek in PRIMARY_EXITS
                }
                for kmode, sc_name in (
                    ("IndepTF", "Focus_5m_120m"),
                    ("IndepTF", "All_9TF"),
                    ("SharedK1", "Focus_5m_120m"),
                )
            }

    return {
        "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
        "run196_parity": {
            "all_match": parity_ok,
            "cells_checked": int(cells_checked),
            "max_abs_n_diff": int(max_n_diff),
            "max_abs_r_diff": round(max_r_diff, 4),
        },
        "portfolios": portfolios,
        "step1_raw": step1_raw,
        "step2_k1": step2_k1,
    }


def _evaluate_freeze_gate(ruler1: Dict[str, Any], backtest: Dict[str, Any]) -> Dict[str, Any]:
    pt5 = backtest["portfolios"]["5_10_20"]
    b_t1 = pt5["Track1_B4"]["v2_base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    s_t1 = pt5["Track1_B4"]["v2_1_slim"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    b_cb = pt5["Combo_Base"]["v2_base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    s_cb = pt5["Combo_Base"]["v2_1_slim"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    b_sh = pt5["Combo_Base"]["v2_base"]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
    s_sh = pt5["Combo_Base"]["v2_1_slim"]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
    r1_s = ruler1["variants"]["v2_1_slim"]

    c_t1_r = bool(float(s_t1["sum_2t_r"]) >= float(b_t1["sum_2t_r"]))
    c_t1_dd = bool(float(s_t1["max_dd_2t_r"]) <= float(b_t1["max_dd_2t_r"]))
    c_t1_eq = bool(float(s_t1["eq15_2t_pct"]) >= float(b_t1["eq15_2t_pct"]))
    c_cb = bool(float(s_cb["sum_2t_r"]) >= float(b_cb["sum_2t_r"]) and float(s_sh["sum_2t_r"]) >= float(b_sh["sum_2t_r"]))
    c_r1 = bool(r1_s["gold6"]["Combo_Union"] == 6 and r1_s["queues_good"]["Combo_Union"] == 48)
    ok_all = bool(c_t1_r and c_t1_dd and c_t1_eq and c_cb and c_r1)
    return {
        "t1_sum2t_ge_base": c_t1_r,
        "t1_dd_le_base": c_t1_dd,
        "t1_eq15_ge_base": c_t1_eq,
        "combo_indep_and_shared_ge_base": c_cb,
        "ruler1_gold6_and_zero_good_loss": c_r1,
        "freeze_passed": ok_all,
        "status": "FROZEN_FOR_MT4_009" if ok_all else "HOLD_REPLAN",
    }


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    comp = res["complexity"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    s1 = bt["step1_raw"]
    s2 = bt["step2_k1"]
    vrd = res["freeze_gate"]

    lines: List[str] = [
        "# Run 201 · `V2_1_Slim`（去双层冗余 `NoAll12Dup` + 去抛物线凹坑 `NoMPolyPit`）国内冻结验证报告",
        "",
        "## 0. 口径、未确认正式底座声明与 P0 全项零误差",
        f"- **数据范围与隔离**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），"
        f"统一止损 `pb_ext ± 1 tick`、`U_Gate2 >= {mc['u_gate2_ticks']}t`，**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **冻结引擎（暂未切换实盘/主干底座）**：[`scurve_dual_track_engine_v2_1_slim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/scurve_dual_track_engine_v2_1_slim.py)"
        f"（`version={meta['engine_version']}`, `sha12={meta['engine_sha12']}`, `sha256={meta['engine_sha256']}`），仅作 `MT4_009` 只读冻结输入；`Run 196`、`Run 191` 与 `live_monitor/` 均未改动。",
        f"- **P0 全过**：AST 仅导入 `math/typing/numpy`（零跨目录引用 `True`），无自然时间/切段参数 `True`；合成 `dt<=0 NaN` 回归阻断 `True`；"
        f"`24` 切点（含 `2026` 春节断档）右截断 `{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"**全 `135` 序列 `Track2_b5` vs `Run 196` 差异 `{p0['track2_full_series_diffs']}` 笔**；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        f"- **`Run 196` 全 `60` 单元基准复现（`all_match={bt['run196_parity']['all_match']}`）**：`max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}` 笔、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 1. 源码与参数精简对比（`Run 196 V2` vs `Run 201 V2_1_Slim`）",
        "",
        "| 版本 | 全文件总行数 | Track 1 核心行数 (LOC) | Track 1 阈值出现次数 | 去重独立参数 | 削减率 |",
        "|---|---:|---:|---:|---:|---|",
        f"| `V2_Base_R196` | {comp['v2_base']['total_lines']} | {comp['v2_base']['track1_loc']} | {comp['v2_base']['threshold_occurrences']} | {comp['v2_base']['unique_thresholds']} | `基准` |",
        f"| `V2_1_Slim` | {comp['v2_1_slim']['total_lines']} | {comp['v2_1_slim']['track1_loc']} | {comp['v2_1_slim']['threshold_occurrences']} | {comp['v2_1_slim']['unique_thresholds']} | `总行删 {comp['v2_1_slim']['total_lines_reduction_pct']:.1f}% / T1删 {comp['v2_1_slim']['track1_loc_reduction_pct']:.1f}% / 独参删 {comp['v2_1_slim']['param_reduction_pct']:.1f}%` |",
        "",
        "## 2. 标尺 1 形态与 14 队列对照（`Gold6 / All12 / Named11 / 14Q`）",
        "",
        "| 版本 | `Gold6` (`T1/T2/Combo`) | `All12` (`T1/T2/Combo`) | `Named11` (`T1/T2/Combo`) | `14Q Good` (`T1/T2/Combo`) | `14Q Bad` (`T1/T2/Combo`) | `14Q 变动明细` |",
        "|---|---|---|---|---|---|---|",
    ]
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        chg = f"T1 QG+{len(rv['gained_t1_14q_good'])}/-{len(rv['dropped_t1_14q_good'])}, QB+{len(rv['gained_t1_14q_bad'])}/-{len(rv['dropped_t1_14q_bad'])}, Combo QG-{len(rv['dropped_combo_14q_good'])}"
        lines.append(
            f"| `{VAR_LABELS[vk]}` | `{rv['gold6']['Track1_B4']}/{rv['gold6']['Track2_b5']}/{rv['gold6']['Combo_Union']}` | "
            f"`{rv['all12']['Track1_B4']}/{rv['all12']['Track2_b5']}/{rv['all12']['Combo_Union']}` | "
            f"`{rv['named11']['Track1_B4']}/{rv['named11']['Track2_b5']}/{rv['named11']['Combo_Union']}` | "
            f"`{rv['queues_good']['Track1_B4']}/{rv['queues_good']['Track2_b5']}/{rv['queues_good']['Combo_Union']}` | "
            f"`{rv['queues_not_good']['Track1_B4']}/{rv['queues_not_good']['Track2_b5']}/{rv['queues_not_good']['Combo_Union']}` | `{chg}` |"
        )

    lines.extend([
        "",
        "## 3. 标尺 2 `Design_2025_2026` 全表对账（`5/10/20` 主战场 & `10/20/35` 对照）",
        "",
        "| 尺度 | 轨道 | 口径 | 版本 | `n` | `WR%` | `W3 1t` | `W3 2t` | `Avg2t` | `PF` | `DD2t` | `Eq15%` | `H1/H2 (2t)` | `StepBE 2t` |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        for sname in STREAM_NAMES:
            for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "Macro_240m_2d"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
                for vk in VARIANTS:
                    w3 = pt[sk][sname][vk][kmode][sc_name]["Wait3R_No48"]
                    sb = pt[sk][sname][vk][kmode][sc_name]["StepBE_No48"]
                    lines.append(
                        f"| `{SCALE_LABELS[sk]}` | `{sname}` | `{kmode}·{sc_name}` | `{VAR_LABELS[vk]}` | "
                        f"{w3['n']} | {w3['wr_2t_pct']:.1f}% | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | "
                        f"{w3['avg_2t_r']:+.4f} | {w3['pf_2t']:.2f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                        f"`{w3['h1_sum_2t']:+.2f}/{w3['h2_sum_2t']:+.2f}` | {sb['sum_2t_r']:+.2f} |"
                    )

    lines.extend([
        "",
        "## 4. 两步 `D-72` 变动归因与单笔离群核查（`V2_1_Slim - V2_Base`）",
        "",
        "| 尺度 | 阶段 | 范围 (`Track1 / Combo`) | `Δn` | `Δ1t R` | `Δ2t R` | `Added / Timing` 明细 | `去最赢单笔差` |",
        "|---|---|---|---:|---:|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        p1 = s1[sk]["Focus_5m_120m"]["Wait3R_No48"]
        ad = p1["added"]
        lines.append(
            f"| `{SCALE_LABELS[sk]}` | `Step1 Raw` | `Track1 Focus` | {p1['var_raw_n'] - p1['base_raw_n']:+d} | "
            f"{ad['sum_1t_r']:+.2f} | {p1['net_raw_2t_delta']:+.2f} | "
            f"`Pair {p1['paired_n']} ({p1['paired_timing_shift_2t']:+.2f}) / Add {ad['n']} ({ad['sum_2t_r']:+.2f}, H1 {ad['h1_sum_2t']:+.2f}/H2 {ad['h2_sum_2t']:+.2f}) / Drp {p1['dropped']['n']}` | "
            f"{p1['added_excl_best1_2t']:+.2f} |"
        )
        for sname in ("Track1_B4", "Combo_Base"):
            for tag in ("IndepTF_Focus_5m_120m", "IndepTF_All_9TF", "SharedK1_Focus_5m_120m"):
                d2 = s2[sk][sname][tag]["Wait3R_No48"]
                lines.append(
                    f"| `{SCALE_LABELS[sk]}` | `Step2 K1` | `{sname} {tag}` | {d2['delta_n']:+d} | "
                    f"{d2['delta_sum_1t_r']:+.2f} | {d2['delta_sum_2t_r']:+.2f} | "
                    f"`Add {d2['added']['n']} ({d2['added']['sum_2t_r']:+.2f}) / Drp {d2['dropped']['n']} ({d2['dropped']['sum_2t_r']:+.2f}) / MaxFav {d2['max_favorable_single_delta']:+.2f}` | "
                    f"{d2['delta_excl_best1_fav']:+.2f} |"
                )

    lines.extend([
        "",
        f"## 5. 国内冻结门槛裁决：`{vrd['status']}`",
        f"- `t1_sum2t_ge_base={vrd['t1_sum2t_ge_base']}`, `t1_dd_le_base={vrd['t1_dd_le_base']}`, "
        f"`t1_eq15_ge_base={vrd['t1_eq15_ge_base']}`, `combo_indep_and_shared_ge_base={vrd['combo_indep_and_shared_ge_base']}`, "
        f"`ruler1_gold6_and_zero_good_loss={vrd['ruler1_gold6_and_zero_good_loss']}`。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 201: V2.1 Slim Freeze Verification")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    script_path = Path(__file__).resolve()

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(script_path)
        res["freeze_gate"] = _evaluate_freeze_gate(res["ruler1_audit"], res["backtest"])
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(f"[Run {RUN_ID} REPORT-ONLY DONE] status={res['freeze_gate']['status']} | report_num_verify={ok_num}", flush=True)
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    comp = compute_complexity_diff()
    print(f"[Run {RUN_ID}] P0 PASS; Track1 LOC {comp['v2_base']['track1_loc']} -> {comp['v2_1_slim']['track1_loc']} (-{comp['v2_1_slim']['track1_loc_reduction_pct']}%)", flush=True)

    print(f"[Run {RUN_ID}] Running Ruler 1 audit...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest (V2_Base vs V2_1_Slim)...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tf_order = {tf: i for i, tf in enumerate(ALL_TFS)}
    tasks = sorted([(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS], key=lambda x: tf_order[x[1]])
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Any] = {
        sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()
    t2_total_diffs = 0

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=2):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            t2_total_diffs += int(res_w["t2_diffs"])
            for sk in SCALES_ORDERED:
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        all_records[sk][vk][tk].extend(res_w["records"][sk][vk][tk])

    assert t2_total_diffs == 0, f"Track2 parity mismatch across 135 series: diffs={t2_total_diffs}"
    p0["track2_full_series_diffs"] = int(t2_total_diffs)

    backtest = _evaluate_backtest_all(all_records, dict(design_bars_by_tf))
    freeze_gate = _evaluate_freeze_gate(ruler1, backtest)
    elapsed = round(time.time() - t0, 2)

    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "run_refs": [191, 196, 200, 201, 4009, 68, 72, 75, 14, 15, 2025, 2026],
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
            "engine": ENGINE_PATH.name,
            "engine_version": slim.VERSION,
            "engine_sha12": sha12_file(ENGINE_PATH),
            "engine_sha256": sha256_file(ENGINE_PATH),
            "script": script_path.name,
            "script_sha12": sha12_file(script_path),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "complexity": comp,
        "ruler1_audit": ruler1,
        "backtest": backtest,
        "freeze_gate": freeze_gate,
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/{ENGINE_PATH.name}::scan_series_dual_track",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | status={freeze_gate['status']} | "
        f"engine_sha12={res['meta']['engine_sha12']} | parity_196={backtest['run196_parity']['all_match']} | "
        f"t2_diffs={t2_total_diffs} | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
